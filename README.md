# Hybrid Video Engine (`VPH`)

Clean-room, portable, pure-Rust + headless Chromium + FFmpeg/Python hybrid 2D/3D video manufacturing engine designed for both CPU laptops and low-VRAM (4 GB RTX 2050) Windows/Linux machines.

## What Works Out of the Box

- **Unified CLI (`hybrid-engine` / `python -m hybrid_engine`):** `bootstrap`, `doctor`, `tune`, `preview`, `build`, `check`.
- **Two-Pass EBU R128 Audio Spine (`core/audio_spine.py`):** Librosa beat tracking + two-pass linear `loudnorm` (`-14 LUFS`, `TP=-1.5`) ending cleanly in `aresample=48000` stereo AAC.
- **Fail-Closed QA (`core/self_check.py`):** `--mode chunk|master` stream validation (`ffprobe`, `yuv420p`, `48000 Hz` enforced in `master`, black/freeze detection, contact sheet).
- **First-Party Rust Crates (`tools/vph_pipe`, `tools/vph_cut`, `tools/mirage_qa`):**
  - `vph-pipe`: Deterministic frame-accurate Chrome ANGLE/SwiftShader/WARP pipe (`--gl-backend`, `--enable-unsafe-swiftshader`, `--start-frame`, `--frame-count`, closed-GOP `-g 24 -sc_threshold 0 -bf 0 -color_range tv`, `window.__VPH_SEEK_FRAME` / `window.__VPH_READY`).
  - `vph-cut`: Pure-Rust DAG chunk planner (`film.scene.json`), encoder-hashed chunk cache keys, $O(1)$ slice dispatch, GOP-aligned `xfade` transition bridges, zero-reencode streaming concat, two-pass audio mux, and Dual QA (`chunk` + `master`).
  - `mirage_qa`: Frame-exact contact-sheet generation + motion/freeze telemetry.
- **Portable Agent Brain & Media Infrastructure (`core/`, `brain_pack/`, `factories/`):**
  - Token-budgeted factory router (`factories/brain_router.py`), 4-role society, SHA-256 scene cache (`core/scene_cache.py`), append-only HMAC-verified verification ledger (`core/story_ledger.py`), zero-ML Porter FTS5 search (`core/story_search.py`), perceptual media vault (`core/media_vault.py`), and `v1beta` model router (`core/model_router.py`).
  - Open-access historical/museum archive adapters (`tools/open_access_archives/`) and SFX database builder (`tools/sfx_vault_mcp/`).

## Quickstart (Fresh Laptop)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |   Linux/macOS: source .venv/bin/activate
pip install -e ".[audio,dev]"

# 1. Initialize portable brain, RAG FTS5 DB, and SFX SQLite catalog
hybrid-engine bootstrap --profile core --init-brain --non-interactive

# Optional profiles:
#   hybrid-engine bootstrap --profile rust3d --fetch-tools --build-rust
#   hybrid-engine bootstrap --profile full --fetch-tools --build-rust
# Non-commercial CC-BY-NC-4.0 presets are opt-in only:
#   hybrid-engine bootstrap --profile core --with-nc-styles

# 2. Verify environment & Turn-1 instruction budget
hybrid-engine doctor --strict

# 3. Verify a rendered video (master requires 48 kHz audio; chunk allows silent video)
hybrid-engine check path/to/master.mp4 --mode master --frames 24 --sheet sheet.png
hybrid-engine check path/to/beat.mp4 --mode chunk --frames 24

# 4. Run automated verification
pytest -v
```

## Configuration & Secrets

- Copy `.env.template` to `.env` (gitignored) and set `SBVQA_LEDGER_HMAC_KEY` + any API keys.
- Copy `config/rotator_policy.example.json` or `config/api_keys_vault.example.json` if customizing multi-slot routing; live secret/policy overrides stay untracked.
- Optional third-party runtimes (ManimGX Python 3.14, local `libcactus.dll` VLM weights) degrade cleanly without breaking `core` or `offline-audio` profiles.

## Repository Layout

- `core/` — Portable paths, doctor, two-pass audio spine, chunk DAG runner, self-check QA, ledger, FTS5 search, media vault, model router, stock sources.
- `tools/` — `vph_pipe` & `mirage_qa` Rust crates, `manifest.json` (40-char SHA pinned), `open_access_archives`, `seo_keyword_hub`, `sfx_vault_mcp`, `magpie_shell.ps1`.
- `factories/` — `FACTORY_REGISTRY.json`, `brain_router.py`, procedural `F1..F5` configs/shaders/recipes.
- `world/` — Cube-sphere quadtree planet stage, procedural prefab builder, HTTP Range server.
- `shaders/` — Single deduplicated `cinema_shader_pack.js`.
- `brain_pack/` — Token-budgeted `GEMINI.md.template`, `CLAUDE.md`, `rag_seed_manifest.json` + `.sha256`.
- `tests/` — Unit, portability, manifest, audio, pipeline, ledger, and vault tests.
