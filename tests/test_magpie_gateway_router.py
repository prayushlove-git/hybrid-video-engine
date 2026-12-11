import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

SCRIPTS_DIR = (Path(__import__("os").environ.get("VPH_ROOT", str(Path(__file__).resolve().parents[1]))) / "core")
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core import model_router


def test_magpie_disabled_by_default(monkeypatch):
    monkeypatch.delenv("MAGPIE_GATEWAY_URL", raising=False)
    res = model_router._resolve_magpie_gateway(
        {"magpie_gateway": {"enabled": False, "base_url": "http://127.0.0.1:3425"}}
    )
    assert res is None


def test_non_loopback_http_rejected_and_key_not_leaked(monkeypatch):
    monkeypatch.delenv("MAGPIE_GATEWAY_URL", raising=False)
    monkeypatch.setenv("MAGPIE_API_KEY", "secret-local-token")
    with pytest.raises(model_router.ModelPolicyViolation):
        model_router._resolve_magpie_gateway(
            {"magpie_gateway": {"enabled": True, "base_url": "http://example.com:3425"}}
        )
    cfg = model_router._resolve_magpie_gateway(
        {"magpie_gateway": {"enabled": True, "base_url": "http://127.0.0.1:3425", "roles": ["text_json"]}}
    )
    assert cfg is not None
    assert cfg["base_url"] == "http://127.0.0.1:3425"
    assert cfg["slot"] == "magpie_gateway"


def test_magpie_connection_failure_falls_back_to_vault_slots(monkeypatch):
    model_router.clear_cooldowns()
    monkeypatch.setenv("MAGPIE_GATEWAY_URL", "http://127.0.0.1:3425")
    monkeypatch.setenv("MAGPIE_API_KEY", "secret-local-token")
    fake_resp = MagicMock()
    fake_resp.text = '{"ok": true}'
    fake_resp.parsed = None
    fake_resp.candidates = []
    fake_resp.usage_metadata = None

    calls = []

    def fake_get_client(timeout_ms=30_000, api_key=None, base_url=None):
        c = MagicMock()

        def gen_content(**kwargs):
            calls.append((base_url, kwargs["model"]))
            if base_url:
                raise ConnectionError("Connection refused 127.0.0.1:3425")
            return fake_resp

        c.models.generate_content.side_effect = gen_content
        return c

    with patch.object(model_router, "get_client", side_effect=fake_get_client):
        parsed, meta = model_router.generate_structured_with_meta("text_json", "ping")

    assert parsed == '{"ok": true}'
    assert meta["slot"] != "magpie_gateway"
    assert meta["api_version"] == "v1beta"
    assert calls[0][0] == "http://127.0.0.1:3425"
    assert sum(1 for b, _ in calls if b is not None) == 1
    assert calls[1][0] is None
    assert "secret-local-token" not in str(meta)


def test_reserved_production_slot_used_last_for_general_text(tmp_path):
    model_router.clear_cooldowns()
    fake_vault = tmp_path / "vault.json"
    fake_vault.write_text(
        '{"active_slot": "slot_1", "slots": {'
        '"slot_1": {"billing_tier": "free", "services": {"gemini": "DUMMY_KEY_1"}},'
        '"slot_2": {"billing_tier": "free", "services": {"gemini": "DUMMY_KEY_2"}},'
        '"slot_3": {"billing_tier": "free", "services": {"gemini": "DUMMY_KEY_3"}}'
        '}}',
        encoding="utf-8",
    )
    with patch.object(model_router, "VAULT_PATH", fake_vault), patch.object(
        model_router,
        "load_rotator_policy",
        return_value={"anchor_slot": "slot_1", "reserved_production_slots": ["slot_1"]},
    ):
        normal_pool = model_router.get_ordered_slot_pool("gemini", deprioritize_reserved=False)
        sibling_pool = model_router.get_ordered_slot_pool("gemini", deprioritize_reserved=True)

    assert normal_pool[0]["slot"] == "slot_1"
    assert sibling_pool[-1]["slot"] == "slot_1"
    assert sibling_pool[0]["slot"] != "slot_1"


def test_native_endpoints_bypass_magpie_by_default(monkeypatch):
    monkeypatch.setenv("MAGPIE_GATEWAY_URL", "http://127.0.0.1:3425")
    seen_base_urls = []

    def fake_get_client(timeout_ms=30_000, api_key=None, base_url=None):
        seen_base_urls.append(base_url)
        c = MagicMock()
        c.models.generate_content.side_effect = RuntimeError("stop-after-first-client")
        return c

    with patch.object(
        model_router,
        "get_ordered_slot_pool",
        return_value=[{"slot": "slot_2", "tier": "free", "key": "DUMMY_TEST_KEY"}],
    ):
        with patch.object(model_router, "get_client", side_effect=fake_get_client):
            with pytest.raises(model_router.ModelRouterExhaustedError):
                model_router.synthesize_tts("hello world")
    assert len(seen_base_urls) >= 1
    assert all(u is None for u in seen_base_urls)


def test_kill_switch_and_blocked_model_enforced_with_magpie(monkeypatch, tmp_path):
    ks = tmp_path / "KILL_SWITCH"
    ks.write_text("1", encoding="utf-8")
    monkeypatch.setenv("MAGPIE_GATEWAY_URL", "http://127.0.0.1:3425")
    with patch.object(
        model_router,
        "load_video_policy",
        return_value={"kill_switch_path": str(ks), "blocked_models": ["gemini-2.0-flash"]},
    ):
        with pytest.raises(model_router.ModelPolicyViolation):
            model_router.generate_structured_with_meta("text_json", "ping")



@pytest.mark.skipif(
    not (shutil.which("powershell") or shutil.which("pwsh")),
    reason="PowerShell not available on this OS/PATH",
)
def test_magpie_shell_script_checks_port_and_preserves_dotenv():
    ps_bin = shutil.which("powershell") or shutil.which("pwsh")
    assert ps_bin is not None
    script = (Path(__import__("os").environ.get("VPH_ROOT", str(Path(__file__).resolve().parents[1]))) / "tools" / "magpie_shell.ps1")
    assert script.exists(), "magpie_shell.ps1 missing"
    dotenv = (Path(__import__("os").environ.get("VPH_ROOT", str(Path(__file__).resolve().parents[1]))) / ".env")
    before = dotenv.read_bytes() if dotenv.exists() else None
    res = subprocess.run(
        [ps_bin, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Port", "59999"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    after = dotenv.read_bytes() if dotenv.exists() else None
    assert before == after
    assert res.returncode != 0
    assert "not listening" in (res.stdout + res.stderr).lower()
