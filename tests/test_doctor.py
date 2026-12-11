"""Unit and live-contract tests for core.doctor and tools/manifest.json."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from core import doctor
import hybrid_engine

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = REPO_ROOT / "tools" / "manifest.json"


def test_manifest_schema_has_required_fields() -> None:
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert data["schema_version"] == "1.1.0"
    tools = data["tools"]
    assert len(tools) >= 12
    required_keys = {"id", "name", "tier", "required_core", "version", "profiles", "license", "install_cmd", "fallback", "cmd"}
    ids = set()
    for entry in tools:
        assert required_keys.issubset(entry.keys()), f"Missing keys in {entry.get('id')}"
        assert entry["id"] not in ids
        ids.add(entry["id"])
        assert isinstance(entry["cmd"], list) and len(entry["cmd"]) >= 1


def test_three_labels_and_fail_closed_core_gate(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        doctor,
        "check_hardware",
        lambda _th, _root, **_kw: {"passed": True, "free_disk_gb": 50.0, "min_disk_gb": 15.0, "gpu": {"ok": True, "name": "MockGPU", "free_mib": 3500.0, "total_mib": 4096.0, "temp_c": 55.0}},
    )
    py = sys.executable
    manifest_file = tmp_path / "manifest.json"

    # Case 1: required_core VERIFIED + optional PARTIAL + optional BROKEN -> ready=True (exit 0)
    manifest_file.write_text(
        json.dumps(
            {
                "tools": [
                    {"id": "ok-core", "name": "OK Core", "tier": 0, "required_core": True, "cmd": [py, "-c", "print('ok')"]},
                    {
                        "id": "warn-opt", "name": "Warn Opt", "tier": 1, "required_core": False,
                        "cmd": [py, "-c", "print('ok')"],
                        "partial_cmd": [py, "-c", "assert False, 'cpu fallback only'"],
                    },
                    {"id": "missing-bin", "name": "Missing", "tier": 4, "required_core": False, "cmd": [str(tmp_path / "nope.exe"), "--version"]},
                ]
            }
        ),
        encoding="utf-8",
    )
    rep = doctor.run_doctor(manifest_path=manifest_file)
    by_id = {t["id"]: t for t in rep["tools"]}
    assert by_id["ok-core"]["label"] == "VERIFIED"
    assert by_id["warn-opt"]["label"] == "PARTIAL"
    assert "cpu fallback only" in by_id["warn-opt"]["detail"]
    assert by_id["missing-bin"]["label"] == "BROKEN"
    assert "FileNotFoundError" in by_id["missing-bin"]["detail"]
    assert rep["ready"] is True
    assert hybrid_engine.main(["doctor", "--manifest", str(manifest_file)]) == 0

    # Case 2: required_core PARTIAL -> ready=False (fail-closed exit 1)
    manifest_file.write_text(
        json.dumps(
            {
                "tools": [
                    {
                        "id": "partial-core", "name": "Partial Core", "tier": 0, "required_core": True,
                        "cmd": [py, "-c", "print('ok')"],
                        "partial_cmd": [py, "-c", "assert False, 'core degraded'"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert hybrid_engine.main(["doctor", "--manifest", str(manifest_file)]) == 1
