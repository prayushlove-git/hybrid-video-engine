"""Clean-room portability, zero-bloat (<2MB), SHA-40 manifest, and audit patch checks."""
from __future__ import annotations

import json
import re
from pathlib import Path

from core import model_router, paths

ROOT = paths.engine_root()
SHA40_RE = re.compile(r"^[0-9a-f]{40}$")


def test_no_file_over_2mb_in_repo_sources() -> None:
    import subprocess
    if (ROOT / ".git").exists():
        raw = subprocess.check_output(["git", "-C", str(ROOT), "ls-files", "-z"])
        candidates = [ROOT / p.decode("utf-8") for p in raw.split(b"\0") if p]
    else:
        skip_dirs = {
            ".git", ".venv", "venv", "envs", ".cargo_target", "target",
            "build", "dist", "work", "vault", "graphify-out", "node_modules", "__pycache__", ".pytest_cache",
        }
        candidates = []
        for p in ROOT.rglob("*"):
            rel_parts = p.relative_to(ROOT).parts
            if p.is_file() and not any(part in skip_dirs or part.endswith(".egg-info") for part in rel_parts):
                if len(rel_parts) >= 2 and rel_parts[0] == "tools" and rel_parts[1] in {"bin", "external", "cargo_target"}:
                    continue
                candidates.append(p)
    oversized = [(p.relative_to(ROOT).as_posix(), p.stat().st_size) for p in candidates if p.is_file() and p.stat().st_size > 2 * 1024 * 1024]
    assert not oversized, f"Tracked/source files exceed 2 MB limit: {oversized}"


def test_single_cinema_shader_pack_and_clean_registry() -> None:
    copies = [p.relative_to(ROOT).as_posix() for p in ROOT.rglob("cinema_shader_pack.js") if "vendor" not in p.parts]
    assert copies == ["shaders/cinema_shader_pack.js"]

    reg = json.loads((ROOT / "factories" / "FACTORY_REGISTRY.json").read_text(encoding="utf-8"))
    f4 = next(f for f in reg["factories"] if f["id"] == "F4_Editorial_Docu_And_Motion")
    assert "hyperframes" not in json.dumps(f4).lower()


def test_manifest_40char_shas_tokenized_paths_and_nc_isolation() -> None:
    data = json.loads((ROOT / "tools" / "manifest.json").read_text(encoding="utf-8"))
    assert data["schema_version"] == "1.1.0"
    git_pinned = 0
    for entry in data["tools"]:
        if "git_url" in entry or "git_sha" in entry:
            assert SHA40_RE.match(entry["git_sha"]), f"Non-40-char git_sha for {entry['id']}: {entry.get('git_sha')}"
            git_pinned += 1
        for tok in entry["cmd"]:
            assert "C:\\" not in tok and "/home/" not in tok, f"Hardcoded path in {entry['id']}: {tok}"
    assert git_pinned >= 14
    nc = next(t for t in data["tools"] if t["id"] == "lemo-opuscar-nc")
    assert nc["nc_restricted"] is True
    assert nc["profiles"] == []


def test_no_live_rotator_policy_or_host_paths_committed() -> None:
    assert not (ROOT / "config" / "rotator_policy.json").exists()
    assert not (ROOT / "config" / "api_keys_vault.json").exists()
    assert (ROOT / "config" / "rotator_policy.example.json").is_file()
    pol = model_router.load_rotator_policy()
    assert isinstance(pol, dict) and pol

    for sub in ("core", "world", "factories", "brain_pack", "shaders", "skills", "tools"):
        base = ROOT / sub
        if not base.exists():
            continue
        for f in base.rglob("*"):
            if not f.is_file() or f.suffix not in {".py", ".js", ".md", ".json", ".yaml", ".toml"}:
                continue
            if any(part in {".cargo_target", "target", "build", "dist", "__pycache__"} for part in f.parts):
                continue
            txt = f.read_text(encoding="utf-8", errors="replace")
            assert "C:\\AI_Video_Engine" not in txt, f"Host engine path leaked in {f.relative_to(ROOT)}"
            assert "C:\\Users\\lite" not in txt, f"Host user path leaked in {f.relative_to(ROOT)}"
