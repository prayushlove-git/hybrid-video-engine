# REPO_PLAN.md — Phase E Public Repository Design, Tool Manifest & 10-Task Roadmap

---

## 1. Clean Public Repository Layout

```
hybrid-video-engine/
├── core/                         # MIT/Apache-2.0 Python + Rust core engine (~450 LOC MVP)
│   ├── schema.py                 # film.scene.json validator + checkable cinematic grammar rules
│   ├── audio_spine.py            # TTS/Kokoro + faster-whisper + Librosa 24fps cues + 48kHz loudnorm
│   ├── render_router.py          # Light-to-heavy Tier 0–4 beat router + SHA-256 segment cache
│   ├── manimgx_rgba_bridge.py    # Zero-PNG ManimGX FrameSink RGBA -> FFmpeg h264_nvenc pipe
│   ├── self_check.py             # 6 hard boolean QA gates + 12-tile contact sheet + receipt.json
│   └── doctor.py                 # Environment & smoke-probe verifier (VERIFIED / PARTIAL / BROKEN)
├── tools/                        # Isolated external/native tool adapters & manifest
│   ├── manifest.json             # Machine-readable version, SPDX license, install & selftest specs
│   └── vph_pipe/                 # Pure-Rust Chrome ANGLE -> FFmpeg NVENC/libx264 frame pipe crate
├── shaders/                      # Verified deterministic WebGL2 shader library + 1080p previews
│   ├── cinema_shader_pack.js     # AgX Rec.2020, soft halation, seeded triangular grain, luma wipe
│   └── previews/                 # Committed 1080p reference PNGs (preview_01..05_*.png)
├── skills/                       # Agent skill packages (each <=120 lines, self-tested)
│   ├── hybrid-director/SKILL.md
│   └── spoken-intent/SKILL.md
├── examples/                     # Minimal reproducible end-to-end scene manifests
│   ├── gravity_2s.scene.json
│   └── planetary_gear_10s.scene.json
├── tests/                        # Offline unit tests + tiny 1–2s deterministic regression renders
│   ├── test_schema_and_grammar.py
│   ├── test_router_escalation.py
│   └── regression/
│       └── test_tiny_renders.py
├── docs/
│   ├── GETTING_STARTED.md
│   ├── SCENE_FORMAT.md
│   └── PLUGIN_CONTRACT.md
├── CHANGELOG.md
├── LICENSE                       # Dual MIT OR Apache-2.0 for core repository code
└── pyproject.toml
```

> **Clean-Room Extraction Rule:** The ~200 one-off Nov 2026 browser scratch scripts in `C:\AI_Video_Engine\scripts\`, the `3.9 GB` `remotion_studio\public\` asset dump, `.env` / `api_keys_vault.json`, and `work/` drafts are **never** migrated into the public repository.

---

## 2. Integrated Tool Manifest (`tools/manifest.json` Reference Table)

Every license below was verified directly from each tool's `LICENSE` or `Cargo.toml` file during Phase A/B. **GPL-3.0 binaries (`ffmpeg`, `sculta`) are invoked strictly out-of-process via CLI/stdin-stdout pipes** (never statically linked), and **`Lemo-Opuscar` CC BY-NC 4.0 Markdown docs/prompts are excluded from commercial builds** so the core repository remains cleanly dual-licensed `MIT OR Apache-2.0`.

| Tool | Verified Version | Verified License | Install Command | Self-Test Command (`<10s`) |
|---|---|---|---|---|
| **FFmpeg / FFprobe** | `9.0.1-essentials` | `GPL-3.0-or-later` *(out-of-process CLI)* | `winget install Gyan.FFmpeg.Essentials` | `ffmpeg -f lavfi -i testsrc=d=1:s=320x180:r=24 -c:v libx264 -f null -` |
| **`vph-pipe`** | `0.1.0` (`rustc 1.100.0`) | `MIT OR Apache-2.0` | `cargo build --release --manifest-path tools/vph_pipe/Cargo.toml` | `vph-pipe.exe --html shaders/gallery.html --stills 0 --out-dir build/dr` |
| **`manimgx`** | `0.1.1` (Python `3.14.8`) | `MIT` (Academa, Inc.) | `pip install manimgx` (in isolated Python 3.14 venv) | `manimgx --version` + 24-frame `FrameSink` RGBA smoke draw |
| **`clipen`** | `0.6.0` | `MIT OR Apache-2.0` | Prebuilt release binary or `cargo build --release` | `clipen.exe eval --strict -e "artboard(w=320,h=180)" --png build/dr/c.png` |
| **`sculta`** | `0.4.6` | `GPL-3.0-only` *(out-of-process CLI)* | Prebuilt release binary or `cargo build --release` | `sculta.exe eval --scene --strict --out build/dr/s.glb examples/gear.sculta` |
| **`hullyeah`** | `0.4.0` | `MIT OR Apache-2.0` | Prebuilt release binary or `cargo build --release` | `hullyeah.exe inspect --json build/dr/s.glb` |
| **`bonedry`** | `0.2.0` | `MIT` | Prebuilt release binary or `cargo build --release` | `bonedry.exe spec --core` |
| **`caulker`** | `0.2.0` (`0.3.0` workspace) | `MIT OR Apache-2.0` | Prebuilt release binary or `cargo build --release` | `caulker.exe eval --strict --glb build/dr/r.glb examples/room.caulk` |
| **`jolteon`** | `0.1.0` | `MIT` | `cargo build --release --features gpu` | `jolteon.exe render build/dr/s.glb --backend auto --res 320x180 --out build/dr/j.png` |
| **`tinyNeDO`** | `0.1.0` | `Apache-2.0` | Bundled static ES module (`26.8 KB`) | `vph-pipe.exe --html tools/tinynedo/smoke.html --stills 0 --out-dir build/dr` |
| **`effectcraft-cli`** | `0.25.1` | `MIT OR Apache-2.0` | `cargo build --release` (`storytold/effectcraft`) | `effectcraft-cli.exe --empty info --json` |
| **`librosa`** | `0.11.0` | `ISC` | `pip install librosa==0.11.0 soundfile==0.14.0` | `python -c "import librosa, numpy as np; librosa.beat.beat_track(y=np.zeros(24000), sr=24000)"` |
| **`faster-whisper`** | `1.2.1` | `MIT` | `pip install faster-whisper==1.2.1` | `python -c "import faster_whisper; print(faster_whisper.__version__)"` |
| **`anidoodle`** *(optional)* | `2026.11` | `Apache-2.0` | Git submodule / optional skill pack | `node skills/anidoodle/engine/tools/gate.mjs --help` |
| **`lemo-opuscar` code** *(optional)* | `2026.11` | Code: `MIT`; Docs/Prompts: **`CC-BY-NC-4.0`** | Optional non-commercial style pack (`--with-nc-styles`) | `node core/render/readcheck.mjs --help` |
| **`remotion`** *(optional legacy)* | `4.0.545` | **Remotion License** *(free <=3 employees; paid >3)* | Optional plugin (`npm i remotion@4.0.545`) | `npx remotion --version` |
| **`blender`** *(optional Tier-4)* | `>= 4.2 / 5.2` | `GPL-3.0-or-later` *(out-of-process CLI)* | `winget install BlenderFoundation.Blender` | `blender --background --version` |

---

## 3. The `doctor` Command (`python -m hybrid_engine doctor`)

Running `python -m hybrid_engine doctor` (or `--json`) reads `tools/manifest.json`, runs each tool's version check + micro self-test sequentially, checks GPU VRAM/driver/disk headroom, and prints strictly one of **`VERIFIED`**, **`PARTIAL`**, or **`BROKEN`** per row:

```text
HYBRID VIDEO ENGINE DOCTOR — 2026-12-11
Hardware: NVIDIA GeForce RTX 2050 (3965 MiB free / 4096 MiB, 57C) | Disk: 87.1 GB free
---------------------------------------------------------------------------------------
Component            Label      Detail / Actionable Fix
---------------------------------------------------------------------------------------
ffmpeg-nvenc         VERIFIED   9.0.1-essentials | h264_nvenc encode 24f OK (0.18s)
chrome-webgl2-pipe   VERIFIED   vph-pipe 0.1.0 + Chrome 158.0.8127.108 | glErr=0
cinema-shader-pack   VERIFIED   5/5 GLSL ES 3.0 passes deterministic (max_diff=0)
manimgx-rgba-pipe    VERIFIED   manimgx 0.1.1 | FrameSink RGBA -> NVENC 48f OK
rust3d-cad-jolteon   VERIFIED   sculta 0.4.6 + caulker 0.2.0 + jolteon 0.1.0 Vulkan OK
effectcraft-wgpu     VERIFIED   effectcraft-cli 0.25.1 | Vulkan compute OK (0.000% diff)
librosa-audio-spine  VERIFIED   librosa 0.11.0 + faster-whisper 1.2.1 + 48kHz loudnorm OK
remotion-legacy      PARTIAL    remotion 4.0.545 | 3.9 GB public/ copy tax + yuvj420p
blender-tier4        BROKEN     FileNotFoundError: blender.exe not installed (Tier-3 Jolteon active)
glaxnimate-cli       BROKEN     Exit 0xC0000409 missing Python stdlib (disabled in router)
---------------------------------------------------------------------------------------
Summary: 7 VERIFIED, 1 PARTIAL, 2 BROKEN (auto-routed around). Core pipeline: READY.
```
Exit code: `0` when all **required core** tools (`ffmpeg`, `vph-pipe`, `cinema-shader-pack`, `librosa`) are `VERIFIED`; `1` if any required core tool is `BROKEN`.

---

## 4. Versioning, Changelog, Regression Suite & Plugin Rule

1. **Versioning & Changelog Policy (SemVer 2.0 + Schema Lock):**
   - `0.y.z` during pre-1.0 hardening; `1.0.0` once `film.scene.json` v1 schema freezes.
   - Any breaking change to `film.scene.json` increments MAJOR version and ships an automated `migrate_scene.py` upgrader.
   - Every release updates `CHANGELOG.md` under four exact headings: `Added`, `Changed`, `Fixed`, `Removed`—citing the regression test ID that proves each item.
2. **Pre-Release Regression Suite (`pytest tests/regression/`):**
   - Must complete in **`< 90 seconds`** on a 4 GB VRAM laptop before any tag/release:
     - `R01_determinism`: Two cold renders of `shaders/cinema_shader_pack.js` frames `0, 12, 23` assert `max_pixel_diff == 0` and matching SHA-256.
     - `R02_manimgx_rgba_48f`: `2.0s` `ManimGX` RGBA overlay over `Jolteon` 3D asserts `nb_frames == 48` (no `49`-frame fencepost), `alpha min=0/max=255`, `0` black frames.
     - `R03_audio_48khz_lufs`: `2.0s` assembly asserts `sample_rate == "48000"` (no `96000 Hz` `loudnorm` bug) and loudness in `[-15.0, -13.0] LUFS`.
     - `R04_negative_gates`: Deliberately feeds a 1-black-frame clip, a `49`-frame clip, and a `yuvj420p` clip into `self_check.py` and asserts all three return `verdict == "FAIL"`.
3. **Strict Plugin Acceptance Rule:**
   - No new renderer, shader, or skill is merged unless its directory contains:
     1. `plugin.json` declaring exact version, **SPDX license** (rejecting incompatible proprietary/copyleft static links), and hardware/VRAM floor;
     2. `selftest` command executing a real output check in `< 10s` and returning `VERIFIED` / `PARTIAL` / `BROKEN`;
     3. One minimal `examples/<plugin>_2s.scene.json` covered by `tests/regression/`.

---

## 5. Prioritised Roadmap: Next 10 Tasks

| Priority | Task | Why First / Impact | Effort |
|---|---|---|---|
| **1** | **Implement `core/doctor.py` + `tools/manifest.json`** | Stops agents from ever calling broken tools (`glaxnimate.exe`, uninstalled `blender.exe`, missing `whisperx`/`manim`) and exposes exact machine truth in `<10s`. | 3 h |
| **2** | **Ship `core/manimgx_rgba_bridge.py` (`FrameSink` RGBA → NVENC)** | Productionizes Phase B Pass 1: fixes the `49`-frame fencepost bug, eliminates CPU `x264`, and enables zero-PNG transparent math over 3D/shaders. | 3 h |
| **3** | **Add `--capture-format jpeg --jpeg-quality 95` to `vph-pipe` (`main.rs`)** | Productionizes Phase B Pass 3 (`13.64x` faster frame piping, `6.56x` smaller payload at `42.62 dB` PSNR) for all opaque WebGL/HTML renders. | 3 h |
| **4** | **Build `core/self_check.py` + 12-Frame Contact-Sheet Gate** | Enforces all 6 hard boolean gates (`48 kHz` audio, `yuv420p`, exact frame count, `0` black/blown/empty-HUD frames, `mirage_qa.exe` tiling fix) so broken videos can never reach `Final_Masters\`. | 4 h |
| **5** | **Implement `core/schema.py` (`film.scene.json` + 5 Cinematic Grammar Checks)** | Enforces reading-hold math (`chars/15 + 1.5s`), safezones, zero-empty-caption-box rule, non-void slate backgrounds, and `>=4` `C¹` camera moves before a single GPU frame renders. | 4 h |
| **6** | **Implement `core/audio_spine.py` (`Librosa` 24fps Cues + Post-`loudnorm` `48 kHz`)** | Fixes the `96 kHz` `loudnorm` upsample defect permanently and binds `Kokoro` ($0 offline TTS) + `model_router.py` (`v1beta` Gemini TTS) + `faster-whisper` word timings into one deterministic cue JSON. | 4 h |
| **7** | **Add Multi-Frame Camera Trajectory Batching to `Jolteon` Bridge** | Productionizes Phase B Pass 2 (`3.64x` Vulkan speedup, `958 ms` → `263 ms/frame`) by keeping `.glb` BVH/IBL resident across a whole beat's camera curve instead of reloading per frame, plus dark-slate Caulker room defaults. | 5 h |
| **8** | **Implement `core/render_router.py` (Tier 0–3 Light-to-Heavy Router + SHA-256 Cache)** | Connects `film.scene.json`, `cinema_shader_pack.js`, `ManimGX` RGBA, `EffectCraft --gpu` screen-blend, `Jolteon`, and `FFmpeg h264_nvenc` master stitching (`<3s` re-stitch on single-beat edits). | 6 h |
| **9** | **Build Spoken Intent Compiler (`create/edit/export/undo`) + `.history/` Snapshots** | Delivers the Phase D iPhone-simple spoken UX: 1-still-per-beat `preview_sheet.png` in `~6s`, plain-language 3-line summary, and `<1s` one-step `undo`. | 5 h |
| **10** | **Reconcile `C:\AI_Video_Engine` Quarantine & Prune Legacy Bloat** | Un-contradict `positive_benchmarks.json` vs. `story_rag.db` (`NeutrinoMaster30s`), move failing `AI_Civilization_Survival_Fest` out of `Final_Masters\` until its 4 QA gates pass, fix `hyperframes_studio` `proof_sample_layer1.html`, and split `remotion_studio\public\` (`3.9 GB`). | 4 h |
