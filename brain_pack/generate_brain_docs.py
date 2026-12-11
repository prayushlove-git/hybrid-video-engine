#!/usr/bin/env python3
"""Generate thin, zero-duplication GEMINI.md and CLAUDE.md from brain_pack/core_rules.yaml."""
from __future__ import annotations

import yaml
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULES_YAML = ROOT / "brain_pack" / "core_rules.yaml"


def render_docs(rules_path: Path = RULES_YAML) -> tuple[str, str]:
    cfg = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    rs = cfg["runtime_standards"]
    laws = cfg["permanent_laws"]
    law_lines = "\n".join(f"- **{l['id']} ({l['title']}):** {l['rule']}" for l in laws)
    banned = ", ".join(rs["banned"])

    gemini_md = f"""# Hybrid Video Engine — Antigravity Brain Directive (Auto-Generated)

Follow workspace contract in `CLAUDE.md` and resolve paths via `core/paths.py` (`HYBRID_ENGINE_ROOT`).
Active memory lives in `vault/story_rag.db` (FTS5), `graphify-out/graph.json`, and `factories/FACTORY_REGISTRY.json`.

## Core Permanent Laws
{law_lines}
"""

    claude_md = f"""# Hybrid Video Engine — Portable Workspace Contract (Auto-Generated)

## Runtime Standards
- **Paths & CLI:** `python -m hybrid_engine <bootstrap|doctor|tune|preview|build|check>` | `core/paths.py`
- **Model Router:** `core/model_router.py` (`api_version="{rs['api_version']}"`, `config/model_matrix.json`, 7-slot + Magpie failover)
- **Video / Audio:** `{rs['resolution']}` @ `{rs['video_fps']}fps`, `{rs['pixel_format']}`, `{rs['audio_sample_rate_hz']} Hz`, `{rs['audio_lufs']}`, True Peak `<= {rs['audio_true_peak_dbtp']} dBTP`
- **Hardware & Repo Guard:** VRAM `>= {rs['vram_free_mb_min']} MiB` (or automatic `cpu_fallback`), Disk `>= {rs['disk_free_gb_min']} GB`, GPU halt `{rs['gpu_temp_halt_c']}C`, Max tracked file `<= {rs['max_repo_file_mb']} MB`
- **Banned:** {banned}

## Verification & Memory Commands
- Bootstrap & Brain Init: `python -m hybrid_engine bootstrap --profile core --init-brain`
- Doctor & Health: `python -m hybrid_engine doctor --strict`
- Video QA Gate: `python -m hybrid_engine check <video.mp4> --mode master` (`chunk` for silent video slices)
- Factory & Memory Lookup: `python factories/brain_router.py "<prompt>"` & `python core/story_search.py --query "<query>"`
"""
    return gemini_md, claude_md


def main() -> int:
    gemini_md, claude_md = render_docs()
    (ROOT / "brain_pack" / "GEMINI.md.template").write_text(gemini_md, encoding="utf-8")
    (ROOT / "CLAUDE.md").write_text(claude_md, encoding="utf-8")
    (ROOT / "brain_pack" / "CLAUDE.md").write_text(claude_md, encoding="utf-8")
    total_chars = len(gemini_md) + len(claude_md)
    est_tokens = total_chars // 4
    print(f"GENERATED GEMINI.md.template + CLAUDE.md ({total_chars} chars, ~{est_tokens} tokens)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
