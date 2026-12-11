# Chunked Hybrid Code-to-3D/2D Video Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a GitHub-ready, modular, hardware-adaptive Code-to-3D/2D Video Pipeline that combines Rust 3D engines (`Sculta`, `Caulker`, `BoneDry`, `Jolteon`), PyTorch CUDA Deep-EXR post-relighting (`12.6 FPS` @ `1080p`), direct `ManimGX` GPU RGBA overlays, selective HTML/WebGL2 cards (`vph-pipe.exe`), and FFmpeg NVENC stitching with SHA-256 intermediate chunk caching and automated fail-closed QA gates.

**Architecture:**
Scenes decompose into independent DAG chunks tracked by content-addressed SHA-256 manifests (`core/cache.py`):
1. **Asset Construction (`0.3s`):** `Sculta` `inst()` CAD/architectural `.glb`, `Caulker` sealed architectural `.glb`, `BoneDry` rigged `.glb`, `Clipen` vector `.svg`.
2. **Fast Inner Loop (`~1.4s–3.7s`):** `Jolteon --sheet turn6` + `960x540 realtime` proxy (`65.6 ms/frame` resident) and hardware-adaptive probe (`core/adaptive_tuner.py`).
3. **Heavy Final Layer A (`pt --exr` -> CUDA Deep-EXR):** For shots with lateral camera shift `<= 1.0%` (`pan <= 0.010`), render ONE `Jolteon pt --exr` anchor (`~2.6–4.2s`) and synthesize smooth `1080p` motion via 2-layer sky-peel CUDA float32 AgX + highlight halation + temporal triangular grain directly into `FFmpeg h264_nvenc` (`~4–7s` per `48 frames`, avoiding `vph-pipe.exe`'s `110s` Chrome CDP IPC bottleneck and avoiding single-layer bilinear silhouette streaks).
4. **Dynamic Layer B (`Jolteon realtime/transparent`):** Escalate automatically when lateral orbit exceeds `1.0%` (`jolteon --mode realtime`, `267 ms/f` resident) or when rendering isolated articulated heroes (`jolteon --transparent`).
5. **Vector Overlay & Audio Spine:** `ManimGX Scene.render(video=None, frames=sink)` RGBA over `NVENC`, plus synthesized/music audio processed strictly via `loudnorm=I=-14.0:TP=-1.5:LRA=7.0,aresample=48000` (`-ar 48000`).
6. **Fail-Closed Verification (`core/self_check.py`):** 6 deterministic checks + 6/12-tile contact sheet written to `dist/receipt.json` before any video can be marked `PASS`.

**Tech Stack:** Python 3.11 (`C:\AI_Video_Engine\envs\core_gpu`), Python 3.14 (`manimgx 0.1.1`), PyTorch CUDA, NumPy, Pillow, FFmpeg NVENC (`h264_nvenc`), Rust 3D CLIs (`sculta`, `caulker`, `bonedry`, `clipen`, `hullyeah`, `jolteon`), `vph-pipe.exe` (HTML vector cards), `pytest`.

**Spec:** [ENGINE_DESIGN.md](../../../ENGINE_DESIGN.md), [RESEARCH_LOG.md](../../../RESEARCH_LOG.md) (Passes 1–11), [REPO_PLAN.md](../../../REPO_PLAN.md).

**Global Constraints:**
- Standard output stream: `1920x1080`, `24 fps`, `yuv420p`, `48000 Hz` stereo AAC at `-14.0 +- 1.0 LUFS` (proxy mode: `960x540`, `24 fps`).
- Hardware RTX 2050 safety: sequential GPU execution (`concurrency=1`), pre-flight checks (`free_vram >= 1500 MiB` warning / `>= 2600 MiB` heavy PT, `temp <= 82 C`, `free_disk >= 15 GB` warn). Fallback cleanly to CPU when CUDA is unavailable (cross-machine accessibility).
- Truthfulness & ponytail discipline: minimal single-purpose modules, zero invented APIs or fake hashes, reuse `core/doctor.py`, `tools/manifest.json`, and `shaders/cinema_shader_pack.js`.

**Review Focus:**
- Cache keys in `core/cache.py` must hash upstream artifacts + CLI parameters + script source so stale `.glb`/`.exr`/`.mp4` chunks never falsely hit.
- `core/exr_deep.py` must handle missing channels gracefully, enforce column-major Rec.2020 AgX transforms, clamp lateral pan (`<= 0.010` or raise/escalate), and fall back to PyTorch CPU cleanly if no CUDA GPU exists.
- `skills/*/SKILL.md` must be authored using TDD (`superpowers:writing-skills` RED baseline test -> write -> GREEN verification -> refactor).

---

### Task 1: Environment Doctor & Tool Manifest (Completed Baseline)
**Files:**
- Done: `tools/manifest.json`, `core/__init__.py`, `core/doctor.py`, `hybrid_engine.py`, `tests/test_doctor.py`

- [x] Verified `pytest tests/test_doctor.py -v` (`2 passed`) and `python -m hybrid_engine doctor` (`7 VERIFIED, 3 PARTIAL, 4 BROKEN | Core Pipeline: READY`).

---

### Task 2: GitHub Bootstrapper, Onboarding Docs, and Repo Metadata
**Files:**
- Create: `bootstrap.py`
- Create: `README.md`, `CHANGELOG.md`, `LICENSE`, `pyproject.toml`
- Create: `docs/QUICKSTART_LOWSPEC.md`, `docs/QUICKSTART_TOOLS.md`
- Modify: `hybrid_engine.py` (add `bootstrap` subcommand)
- Test: `tests/test_bootstrap.py`

**Interfaces:**
- `bootstrap.run_bootstrap(non_interactive: bool = False, check_only: bool = False) -> dict` returning `{ready, tier, checks, setup_steps, missing_required, missing_optional}`.
- CLI: `python -m hybrid_engine bootstrap [--non-interactive] [--check-only] [--json]`.

**Steps:**
- [ ] **RED:** Write `tests/test_bootstrap.py` testing:
  1. `run_bootstrap(non_interactive=True, check_only=True)` returns valid structure, hardware tier (`low`/`medium`/`high` based on VRAM & cores), and actionable install commands for any missing tool.
  2. `classify_hardware_profile(vram_free_mb, ram_gb)` maps `4 GB RTX 2050` -> `"low_vram_4gb"` (`proxy_res=(960,540)`, `final_res=(1920,1080)`, `pt_spp=8`, `concurrency=1`) and `<= 2 GB`/no-GPU -> `"cpu_only"` without crashing.
- [ ] Run `pytest tests/test_bootstrap.py -v` and verify it fails (`ImportError` / missing module).
- [ ] **GREEN:** Implement `bootstrap.py`, wire `bootstrap` into `hybrid_engine.py`, and author concise `README.md` (with folder diagram + pipeline diagram + bootstrap command), `CHANGELOG.md` (`v0.1.0`), `LICENSE` (`MIT` wrapper + clear third-party GPL-3.0/Apache-2.0/MIT attribution notice per `tools/manifest.json`), `pyproject.toml`, `docs/QUICKSTART_LOWSPEC.md`, and `docs/QUICKSTART_TOOLS.md`.
- [ ] Run `pytest tests/test_bootstrap.py -v` and `python -m hybrid_engine bootstrap --non-interactive --check-only` -> verify `rc=0`.

---

### Task 3: Content-Addressed Chunk Cache & Hardware-Adaptive Tuner
**Files:**
- Create: `core/cache.py`
- Create: `core/adaptive_tuner.py`
- Test: `tests/test_cache_and_tuner.py`

**Interfaces:**
- `core/cache.ChunkCache(cache_dir: Path)`
  - `compute_key(chunk_id: str, params: dict, input_files: list[Path] | None = None) -> str`
  - `is_hit(chunk_id: str, key: str, expected_outputs: list[Path]) -> bool`
  - `record(chunk_id: str, key: str, outputs: list[Path], meta: dict) -> Path`
- `core/adaptive_tuner.detect_hardware_tier() -> dict` and `benchmark_render_ladder(sample_glb: Path | None = None, out_dir: Path | None = None) -> dict` returning recommended profile (`proxy_res`, `final_res`, `pt_spp`, `max_exr_pan`, `escalate_realtime_threshold_pan`, `measured_ms_per_frame`).

**Steps:**
- [ ] **RED:** Write `tests/test_cache_and_tuner.py` testing:
  1. `ChunkCache` cache miss before build -> cache hit after `record()` -> cache miss immediately when an upstream file byte OR parameter OR output file changes/disappears -> corruption resilience (corrupt JSON receipt triggers miss cleanly, never crash).
  2. `adaptive_tuner.select_strategy(shot_spec, hardware_profile)` routes `pan_x <= 0.010` + static background -> `"deep_exr_cuda"`, and `pan_x > 0.010` or `dynamic_camera=True` -> `"jolteon_realtime"`.
- [ ] Run `pytest tests/test_cache_and_tuner.py -v` -> confirm FAIL cleanly.
- [ ] **GREEN:** Implement `core/cache.py` and `core/adaptive_tuner.py` cleanly.
- [ ] Run `pytest tests/test_cache_and_tuner.py -v` -> confirm PASS.

---

### Task 4: OpenEXR 2.0 Reader & Sky-Peel Deep-EXR Push Compositor
**Files:**
- Create: `core/exr_deep.py`
- Test: `tests/test_exr_deep.py`

**Interfaces:**
- `read_jolteon_exr(exr_path: Path) -> tuple[int, int, dict[str, np.ndarray]]`
- `validate_exr_parallax_budget(max_pan_x: float) -> None` (enforces `abs(max_pan_x) <= 0.012` unless overridden, preventing silhouette streaks proven in Pass 11).
- `render_deep_exr_shot(exr_path: Path, out_mp4: Path, *, duration_s: float, fps: int = 24, zoom_end: float = 1.12, max_pan_x: float = 0.008, center_xy: tuple[float, float] = (0.0, -0.02), exposure: float = 1.25, overlay_rgba_pngs: list[dict] | None = None, force_cpu: bool = False) -> dict`

**Steps:**
- [ ] **RED:** Write `tests/test_exr_deep.py` synthesizing a real minimal uncompressed OpenEXR 2.0 binary file in memory (`R/G/B/A/Z` scanlines) + testing:
  1. `read_jolteon_exr` decodes exact dimensions and float32 channel arrays; rejects non-EXR/compressed files cleanly.
  2. `validate_exr_parallax_budget(0.05)` raises `ValueError` recommending `jolteon_realtime`.
  3. End-to-end 4-frame CPU render (`64x64`, `force_cpu=True`) produces playable MP4 via FFmpeg (`libx264` fallback or `nvenc`) with exact frame count `4`.
- [ ] Run `pytest tests/test_exr_deep.py -v` -> confirm FAIL.
- [ ] **GREEN:** Promote & refine verified Pass 11 logic (`agx_tonemap_torch` with exact column-major Rec.2020 transforms, 2-layer sky peel + nearest-neighbor disparity matte, multi-overlay alpha composite, seeded temporal grain, NVENC/libx264 pipe) into `core/exr_deep.py`.
- [ ] Run `pytest tests/test_exr_deep.py -v` -> confirm PASS.

---

### Task 5: ManimGX GPU RGBA Bridge & Audio Loudnorm-48k Muxer
**Files:**
- Create: `core/manimgx_bridge.py`
- Create: `core/audio_spine.py`
- Test: `tests/test_manimgx_and_audio.py`

**Interfaces:**
- `render_manimgx_rgba_overlay(script_path: Path, out_mov_or_mp4: Path, *, width: int = 1920, height: int = 1080, fps: int = 24, total_frames: int) -> dict` (writes a compact wrapper calling `manimgx`'s Python 3.14 venv `Scene.render(video=None, frames=sink)` + `Cut()` at exact `total_frames`, outputting lossless/clean `qtrle`/`png` RGBA `.mov` or streaming composite directly).
- `build_clean_audio(audio_events: list[dict] | None, out_m4a: Path, *, duration_s: float, wav_path: Path | None = None) -> dict` (synthesizes subtle filtered ambient bed / impacts with `scipy`/`numpy` + `-14 LUFS` `loudnorm,aresample=48000` -> verified `48000 Hz` stereo AAC).
- `compute_librosa_beats(audio_path: Path) -> dict` (reuses `librosa` cleanly to extract beat timestamps & tempo for beat-locked cuts).

**Steps:**
- [ ] **RED:** Write `tests/test_manimgx_and_audio.py` testing:
  1. `build_clean_audio(..., duration_s=1.0)` creates `48000 Hz` AAC `.m4a` (`ffprobe` verified, zero `96000 Hz` upsample bug, mean volume within `[-16.5, -12.0]` dBFS).
  2. `compute_librosa_beats()` detects periodic click transients within `+-50 ms` on a synthetic `120 BPM` WAV.
- [ ] Run `pytest tests/test_manimgx_and_audio.py -v` -> confirm FAIL.
- [ ] **GREEN:** Implement `core/manimgx_bridge.py` and `core/audio_spine.py`.
- [ ] Run `pytest tests/test_manimgx_and_audio.py -v` -> confirm PASS.

---

### Task 6: Fail-Closed QA Gate (`self_check.py`) & Chunked Pipeline Runner (`chunk_pipeline.py`)
**Files:**
- Create: `core/self_check.py`
- Create: `core/chunk_pipeline.py`
- Modify: `hybrid_engine.py` (add `build`, `preview`, `check`, `tune` subcommands)
- Test: `tests/test_chunk_pipeline.py`

**Interfaces:**
- `verify_video(video_path: Path, *, expected_frames: int | None = None, expected_w: int = 1920, expected_h: int = 1080, expected_fps: float = 24.0, contact_sheet_path: Path | None = None, tiles: int = 6) -> dict` (verifies `pix_fmt=yuv420p`, resolution, exact frame count `+-0` or `+-1`, `48000 Hz` audio if present, black/static freeze span checks via `ffprobe` + pixel deltas, writes PNG contact sheet).
- `run_scene_manifest(manifest_path: Path, *, proxy: bool = False, force_rebuild: list[str] | None = None) -> dict` executes the chunk graph sequentially (`sculta`/`caulker`/`bonedry` -> `jolteon turn6` -> `deep_exr` / `realtime` beats -> `manimgx_rgba` overlays -> `audio_spine` -> `ffmpeg nvenc stitch` -> `verify_video` receipt) with SHA-256 skip logic and per-chunk timing report.

**Steps:**
- [ ] **RED:** Write `tests/test_chunk_pipeline.py` testing:
  1. `verify_video()` catches synthetic wrong-sample-rate (`96000 Hz`) or frozen frames (`verdict == "FAIL"`) and passes a compliant synthetic clip (`verdict == "PASS"`).
  2. Two-chunk synthetic manifest executes end-to-end on cold run (`cache_hits == 0`) -> second run skips all unchanged chunks (`cache_hits == total_chunks`) -> editing 1 overlay param invalidates ONLY overlay + final stitch while keeping upstream geometry/3D cache hits (`>= 50%` cached).
- [ ] Run `pytest tests/test_chunk_pipeline.py -v` -> confirm FAIL.
- [ ] **GREEN:** Implement `core/self_check.py`, `core/chunk_pipeline.py`, and `hybrid_engine.py` CLI subcommands.
- [ ] Run `pytest tests/test_chunk_pipeline.py -v` -> confirm PASS.

---

### Task 7: TDD-Verified Modular Skills (`superpowers:writing-skills`) & End-to-End Obsidian Citadel Showcase
**Files:**
- Create: `skills/chunked-hybrid-director/SKILL.md`
- Create: `skills/rust3d-castle-and-rig/SKILL.md`
- Create: `skills/deep-aov-shader-compositor/SKILL.md`
- Create: `examples/citadel_showcase/scene.json`, `examples/citadel_showcase/castle.sculta`, `examples/citadel_showcase/courtyard.caulk`, `examples/citadel_showcase/sentinel.bd`, `examples/citadel_showcase/hero_beacon_math.py`, `examples/citadel_showcase/run_showcase.py`

**Steps:**
- [ ] **Skill RED Phase (`writing-skills` Iron Law):** Invoke fresh subagent prompts WITHOUT the skills on realistic heavy-video tasks (building a castle+character scene on 4 GB VRAM, adding Deep-EXR push-in + ManimGX math HUD + audio stitch) and record exact baseline failures/rationalizations (monolithic `vph-pipe` or uncached rebuilds, missing `turn6` inspect, unsafe `pan > 1.2%` silhouette streak, `sculta` tuple comprehension bug, `loudnorm 96 kHz` bug, `--concurrent` GPU crash risk).
- [ ] **Skill GREEN Phase:** Write minimal, high-signal, Search-Optimized (`Use when...`, `<= 120` lines) `SKILL.md` files addressing ONLY the observed failures cleanly.
- [ ] **Skill Verification & Refactor:** Re-run subagent tasks WITH the skills loaded -> verify zero baseline rationalizations remain.
- [ ] **End-to-End Prototype Showcase (`examples/citadel_showcase/`):**
  - Build a `10.0s` (`240 frames`, `1920x1080 @ 24fps`) multi-beat showcase:
    - Beat 1 (`4.0s`): Exterior Citadel golden-hour push-in (`Sculta inst()` Castle + `Jolteon pt --exr` -> `CUDA Deep-EXR AgX + Halation` + `BoneDry` rigged sentinel patrol cutout + `ManimGX` transparent GPU architectural vector telemetry overlay).
    - Beat 2 (`3.0s`): True 3D `Jolteon realtime` turntable orbit sweep around Citadel + courtyard (`Caulker` geometry) scaled cleanly via resident BVH.
    - Beat 3 (`3.0s`): Dramatic close-up illuminated gatehouse beat with `EffectCraft` glowing torch sparks (screen-blended `#000000` H.264) + `ManimGX` dynamic kinetic geometry math curve + beat-synced `Librosa` audio (`-14 LUFS`, `48 kHz`).
  - Run proxy preview mode (`960x540`, `preview_sheet.png`) -> inspect visually!
  - Run full cold `1080p` build -> measure exact wall-clock runtime (`< 60–90s` target!).
  - Modify ONLY the `ManimGX` math overlay text/beat parameter -> re-run incremental build -> prove upstream 3D `.glb` + `Jolteon PT EXR` + `realtime` orbit + `EffectCraft` chunks HIT SHA-256 cache (`> 70%` time saved!).
  - Inspect `dist/contact_sheet.png` and `dist/receipt.json` + run full `pytest -v` + `python -m hybrid_engine doctor`.

---

## Plan Self-Review Check (Per `superpowers:writing-plans`)
1. **Spec/Goal Coverage:** Covers GitHub bootstrap (`Task 2`), chunked SHA-256 cache + adaptive tuner (`Task 3`), Deep-EXR CUDA sky-peel (`Task 4`), ManimGX RGBA + Librosa/48k audio (`Task 5`), fail-closed QA gate + CLI runner (`Task 6`), TDD skills + full multi-beat Citadel prototype (`Task 7`).
2. **Placeholder Scan:** Zero "TBD" / "implement logic here"; exact module paths, CLI flags, function names, and measured constraints locked from `RESEARCH_LOG.md`.
3. **Type & API Consistency:** All modules expose JSON-serializable `dict` returns wired identically to `hybrid_engine.py` and `core/chunk_pipeline.py`.
4. **Ordering:** Bootstrap/docs (`Task 2`) -> foundational cache/tuner (`Task 3`) -> renderers (`Tasks 4–5`) -> orchestrator & QA (`Task 6`) -> TDD skills & showcase (`Task 7`).
5. **Ponytail Minimalism:** 8 focused `core/` files reusing verified `core/doctor.py`, `tools/manifest.json`, and `shaders/cinema_shader_pack.js`, zero external SaaS or bloated wrappers.
