# SUMMARY.md — Executive One-Page Summary

## 1. What Actually Works (`VERIFIED` End-to-End Today)
- **Hardware & Encoding Spine:** RTX 2050 (`3,965 MiB` free VRAM, `57°C`), `rahu_guard.py`, and **FFmpeg 9.0.1 `h264_nvenc`** (`2.0s` multi-clip + audio stitch in `0.40s–3.00s`).
- **Headless WebGL2 & Deterministic Shaders (`vph-pipe.exe` + `shaders/cinema_shader_pack.js`):** Renders 1080p @ 24fps WebGL2 directly to NVENC with zero disk PNGs, bit-exact across cold runs (`max_pixel_diff = 0`). Our tested Rec.2020 AgX + seeded triangular grain shader cut 8-bit gradient banding from `84.6%` flat pixels down to `12.0%`.
- **Pure-Rust 3D & Vulkan Stack:** `Clipen` (`0.25s`), `Sculta` (`0.09s`), `HullYeah` (`0.12s`), `BoneDry` (`0.26s`), `Caulker` (`0.07s`), and **`Jolteon` Vulkan GPU** (`263 ms/frame` = `3.8 FPS` at 1080p when keeping BVH resident; `958 ms/frame` when reloading per frame).
- **Pure-Rust GPU VFX (`effectcraft-cli.exe --gpu`):** Renders 1080p 24fps volumetric rays/noise to H.264 at `4.15 FPS` (`15.9x` faster cold GPU vs CPU, `0.000%` GPU/CPU drift)—previously reported unverified, now proven working.
- **WebGPU Physics, Sub-Engines & Audio:** `Tiny-NeDO` cloth/soft-body (`vph-pipe.exe`), `STAIR-3` scaffolder, `Motionity` CLI, `PixelFX` (`12/12 pass`), and `Librosa 0.11.0` + `faster-whisper 1.2.1`.

## 2. What Is Broken or Partially Working (`BROKEN` / `PARTIAL`)
- **`BROKEN` (Fails Outright):**
  1. **Blender (`blender.exe`):** Not installed anywhere on this machine (`FileNotFoundError`).
  2. **Standard `manim` / `manimgl` & `whisperx`:** Not installed in `core_gpu` despite repeated claims in repo docs.
  3. **`Glaxnimate CLI` (`glaxnimate.exe`):** Crashes with `0xC0000409` (missing bundled Python stdlib); existing repo scripts faked `"Glaxnimate"` by writing Lottie JSON dicts in Python.
  4. **`hyperframes_studio`:** Fails `npx hyperframes check` (`root_missing_composition_id`) and fails `vph-pipe` Frame-0 blank check (`std = 0.00`).
  5. **`scripts/system_audit.py`:** Exits `rc=1` (`CRITICAL=2, WARN=3`) on IDE `TURBO/EAGER` config and an 824-line third-party skill doc.
- **`PARTIAL` (Works With Named Defects — Fixes Tested in Phase B):**
  1. **`ManimGX 0.1.1` CLI:** Fast (`1.1s` GPU draw), but outputs `49` frames for a `2.0s` clip (`+1` closing frame), starts black on `FadeIn`, and encodes on CPU `x264`. *(Fixed in Phase B Pass 1 via `FrameSink` raw transparent RGBA → `h264_nvenc` in `4.3s`, exact `48` frames.)*
  2. **FFmpeg `loudnorm` Ordering:** Pre-`loudnorm` `aresample` silently outputs `96 kHz` AAC. *(Fixed by placing `aresample=48000` after `loudnorm`.)*
  3. **Remotion Studio:** Copies `3.9 GB` of `public/` on every render (`~38s` dead wait for a `2s` clip) and outputs `yuvj420p`.
  4. **`Lemo-Opuscar` Raw Demos & `mirage_qa.exe`:** Raw Lemo demos fail in `vph-pipe` until local `.ttf` fonts and `voices/dur.json` exist; `mirage_qa.exe` runs `libcactus.dll` cleanly (`3.7s`) but writes a 1-frame `contact_sheet.jpg`.
  5. **Visual & Ledger Integrity Defects Found in Existing Masters:** `NeutrinoMaster30s` is simultaneously marked `ALL_PASS` in `positive_benchmarks.json` and `is_quarantined=1` in `story_rag.db`; `AI_Civilization_Survival_Fest` sits in `Final_Masters\` despite failing 4 QA gates (top-left Jumbotron visibly sliced in half); `HipHop_NeDO_30s` has severe shirt-mesh vertex explosion; `mad_honey_v2_act1` pastes 2D cartoon bees + debug frame counters (`F0057`) over real bee video.

## 3. What to Build First (Highest-ROI Sequence)
1. **`doctor.py` + `self_check.py` (`1 day`):** Lock the fail-closed floor first so broken tools are auto-bypassed and no defective video (`49` frames, `96 kHz` audio, clipped HUD, empty caption box, cloth blowup) can ever pass QA.
2. **The Day-1 Hybrid Core (`film.scene.json` → `Jolteon` resident Vulkan / WebGL2 `cinema_shader_pack.js` → `ManimGX` transparent RGBA `FrameSink` → `FFmpeg h264_nvenc`):** Combine our three proven speed breakthroughs—resident-BVH `Jolteon` (`3.64x` faster), JPEG-95 `vph-pipe` (`13.64x` faster pipe at `42.6 dB` PSNR), and FFmpeg NVENC assembly (dropping Remotion's `38s` `3.9 GB` copy tax).
3. **Spoken Intent + `6s` Contact-Sheet Preview + `<1s` Undo:** Layer the 7-intent spoken UX on top of `film.scene.json`.

## 4. What Could Not Be Determined (`Unknowns`)
- Internal compiled symbols of `manimgx\_engine.pyd`, `libcactus.dll`, and `glaxnimate.exe` inside `zword` (blocked by `zword-mcp`'s `AppData\Local\zword\samples` import-root boundary, which we did not bypass).
- Runtime behavior of the 24 older Oct-2026 `skills_library` Python recipes not individually smoke-tested today.
- Today's live cloud API quota/rate-limit behavior for Gemini TTS, Decision-1, Veo 3.1, and `lyria-realtime-exp` on Free-Tier keys (no paid/quota-consuming cloud calls were fired).
- Sustained `300s` GPU thermal throttling curve on this RTX 2050 laptop (all GPU tests were capped at `2.0s` / `48` frames, `57°C`), and the exact session command that set `is_quarantined=1` on `NeutrinoMaster30s` on Dec 10.
