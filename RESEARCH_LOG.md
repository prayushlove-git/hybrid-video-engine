# RESEARCH_LOG.md — Phase B Empirical Research Loop

**Execution Script:** `c:\Users\lite\Downloads\something new\experiments\run_phase_b_experiments.py`  
**Raw Metrics Log:** `c:\Users\lite\Downloads\something new\experiments\phase_b_results.json`  
**Stop Rule Applied:** Run sequential falsifiable passes covering all 7 research areas until every question in Section 7 is answered and two consecutive passes (Passes 7 & 8) yield boundary/negative findings that add no further architectural changes.

---

## Pass 1 — Hybrid Handoff: Zero-Disk Transparent `ManimGX` GPU RGBA → `FFmpeg NVENC` Over 3D Render

- **Question:** What is the lightest, lossless way to hand animated mathematical typography/vectors from `ManimGX` onto a heavy 3D scene (`Jolteon` Vulkan or WebGL) while bypassing `ManimGX`'s CPU `x264` encoder, intermediate disk PNGs, and the `+1` closing-frame fencepost bug (`49` frames for `2.0s`) discovered in Phase A?
- **Sources Read:**
  - `C:\Users\lite\AppData\Local\manimgx\venv\Lib\site-packages\manimgx\rendering\film.py` (lines 1–150, 465–566: `Frame.pixels()`, `Frame.repeat`, `Cut`, `_send()`).
  - `C:\Users\lite\AppData\Local\manimgx\venv\Lib\site-packages\manimgx\scene.py` (`Scene.render(video=None, frames=sink)` docstring & `manimgx.config` attributes `background_opacity`, `pixel_width`, `pixel_height`, `frame_rate`).
  - Manim Community / glTF SVG extrusion docs (web search on `VMobject` -> SVG -> Blender/glTF tradeoffs: requires curve re-meshing and loses Typst equation kerning/anti-aliasing).
- **Minimal Falsifiable Experiment:**
  - Script: `c:\Users\lite\Downloads\something new\experiments\pass1_manimgx_rgba_handoff\pipe_manimgx_rgba.py`
  - Set `config.background_opacity = 0.0`, `self.add(eq)` at `t=0` (preventing empty black frame 0), called `OverlayMath().render(video=None, frames=sink)` to pull raw `1920x1080` GPU RGBA buffers (`frame.pixels()`) with `frame.repeat` hold deduplication, raised `Cut()` at `written == 48`, and piped stdin directly into `ffmpeg -i smoke_rust3d_jolteon_2s.mp4 -f rawvideo -pix_fmt rgba ... -filter_complex "[0:v][1:v]overlay=0:0:format=auto,format=yuv420p" -c:v h264_nvenc`.
- **Measured Result:**
  - Command: `C:\Users\lite\AppData\Local\manimgx\venv\Scripts\python.exe "...\pipe_manimgx_rgba.py"` → `rc=0` in **`4.297s`** (`5.158s` total process time).
  - `frames_written: 48`, **`gpu_unique_draws: 30`** (`37.5%` of GPU draws skipped automatically during `self.wait(0.8)` via `frame.repeat`!), **`alpha_stats: {"min": 0, "max": 255}`** (true unpremultiplied 8-bit transparency).
  - Output: `exp1_manimgx_rgba_over_jolteon_2s.mp4` (`3,273,537 B`, `1920x1080`, `24/1`, `nb_frames=48`, `duration=2.000000`).
  - Visual check (`sheet_pass1.png`): Crisp gold $\tau = I\alpha = r \times F$ equation and animated blue vector ring cleanly composited over the rotating 3D gear. Also revealed a contrast rule: gold text over a light-grey background (`mean_rgb=195`) needs a dark slate room or translucent dark pill backplate.
- **Decision:** **KEEP** as the canonical math/diagram-to-3D hybrid handoff. Eliminates CPU `x264`, disk PNG bloat, and the `49`-frame fencepost bug in 35 lines of Python. **DROP** SVG-extrusion-to-Blender for equations.

---

## Pass 2 — Light-to-Heavy 3D Escalation & `Jolteon` Vulkan Batching vs. Internal Scale

- **Question:** Why did Phase A `S08` (`jolteon eval-worker`) run at `958.1 ms/frame` (`1.04 FPS`), and does keeping the BVH/IBL resident on GPU or lowering `--rt-scale 0.75` with CAS sharpening accelerate 1080p Vulkan rendering on the RTX 2050?
- **Sources Read:**
  - `C:\AI_Video_Engine\tools\rust_3d\bin\jolteon.exe --help` (`--mode realtime|fast|pt`, `--rt-scale`, `--sharpen`, `--turntable-bench N`).
  - `C:\AI_Video_Engine\scripts\wrong_nebula_sample_30s\build_sample_30s.py` (`JolteonWorker` per-frame `import("*.glb")` pattern).
- **Minimal Falsifiable Experiment:**
  - Ran `jolteon.exe render gear_clean.glb --backend gpu --res 1920x1080 --turntable-bench 24` at `--rt-scale 1.0` vs. `--rt-scale 0.75 --sharpen 0.45`, plus `--mode fast` (`EEVEE-Lite` PCSS+LTC+SSR).
- **Measured Result:**
  - `realtime --rt-scale 1.0` (resident BVH/IBL, 24 frames): **`mean = 263.08 ms/frame` (`3.8 FPS`, `upload = 12.3 ms` once)** — **`3.64x` faster** than per-frame `.jolt` file reloading (`958.1 ms/frame`)!
  - `realtime --rt-scale 0.75 --sharpen 0.45` (24 frames): **`mean = 263.97 ms/frame` (`3.8 FPS`)** — **`0.0%` speedup** (`1.003x` slower), falsifying internal downscaling on small/medium meshes where Vulkan frame readback dominates shading.
  - `fast` mode (`EEVEE-Lite` + `--strict` photometric oracle): `919.5 ms/frame` (`black=0.0% blown=0.0% noise_p95=0.000`, full object fill/visibility telemetry in stdout).
- **Decision:** **KEEP** resident-scene Vulkan rendering (`263 ms/frame`) for 3D mechanical/architectural beats, and use `jolteon --mode fast --strict` on **1 preview still (`< 1s`)** for automated framing/exposure telemetry. **DROP** `--rt-scale 0.75` on RTX 2050.

---

## Pass 3 — Rust Components & Headless Capture Bottleneck: PNG vs. JPEG-95 Pipe into `h264_nvenc`

- **Question:** Which Rust crates best replace slow/fragile video steps on Windows, and does replacing `vph-pipe.exe`'s PNG `image2pipe` (`tools/rust_chrome_pipe/src/main.rs:928,1035`) with JPEG quality 95 (`-c:v mjpeg`) + post-grain accelerate 1080p frame piping without dropping below `40 dB` PSNR?
- **Sources Read:**
  - `C:\AI_Video_Engine\tools\rust_chrome_pipe\Cargo.toml` & `src/main.rs` (lines 920–1045: `Page.captureScreenshot` PNG -> base64 -> `image2pipe -c:v png`).
  - `C:\AI_Video_Engine\tools\effectcraft\Cargo.toml` (`wgpu`, `tiny-skia 0.12`, `kurbo 0.13`, `skrifa 0.44`, `harfrust 0.12`, `wasmi 2`, `rayon 1`, MIT OR Apache-2.0).
  - `C:\AI_Video_Engine\tools\lemo-opuscar\TECHNIQUE.md` (line 84: JPEG screenshot rationale).
  - Crates.io / Linebender / docs.rs crate survey:
    - `wgpu` (`Apache-2.0 OR MIT`, actively maintained by `gfx-rs`, first-class Windows DX12/Vulkan): **KEEP**.
    - `tiny-skia` (`BSD-3-Clause`, stable pure-Rust SIMD CPU 2D vector rasterizer): **KEEP** for light 2D overlays.
    - `vello` (`Apache-2.0 OR MIT`, Linebender compute-centric 2D vector renderer on `wgpu`, pre-1.0 alpha API churn): **DEFER** until 1.0 stabilizes (`EffectCraft` + `ManimGX` already cover GPU 2D).
    - `ffmpeg-sidecar` (`MIT`, active, wraps prebuilt `ffmpeg.exe` pipes on Windows with zero C-linking pain) vs. `ffmpeg-next` / `ffmpeg-the-third` (`WTFPL`, requires MSVC C `.lib` linking) vs. `openh264` (`BSD-2-Clause` wrapper + Cisco patent terms, CPU-only Baseline profile, no NVENC): **KEEP `ffmpeg-sidecar` / `tokio::process` CLI pipe to `ffmpeg.exe h264_nvenc`**; **DROP** `ffmpeg-next` C-linking and `openh264`.
- **Minimal Falsifiable Experiment:**
  - Encoded and piped 48 identical high-frequency shaded + noisy `1920x1080` frames into `ffmpeg -c:v h264_nvenc -cq 16` via PNG (`-c:v png`) vs. JPEG-95 (`-c:v mjpeg`), then measured `ffmpeg -lavfi psnr`.
- **Measured Result:**
  - PNG pipe: **`15.094s` (`3.18 FPS`), `156.94 MB` pipe payload**.
  - JPEG-95 pipe: **`1.107s` (`43.36 FPS`), `23.93 MB` pipe payload** — **`13.64x` faster** and **`6.56x` less memory traffic**!
  - Measured quality (`pipe_jpg95.mp4` vs `pipe_png.mp4`): **`PSNR average = 42.62 dB` (`y = 41.72 dB`, `u = 44.86 dB`, `v = 45.79 dB`, `min = 40.75 dB`)** — well above the `40 dB` visually transparent broadcast floor.
- **Decision:** **KEEP** JPEG-95 `image2pipe` (`--capture-format jpeg --jpeg-quality 95`) as the default opaque capture mode for `vph-pipe.exe`, retaining PNG strictly for RGBA alpha stills.

---

## Pass 4 — Reusable WebGL2 Shader Layer (`cinema_shader_pack.js`) & 8-Bit Anti-Banding Proof

- **Question:** Can a tiny, zero-dependency WebGL2 GLSL ES 3.0 module provide reusable grading (Rec.2020 Troy Sobotka AgX), soft halation glow, seeded triangular film grain/dither, non-void optical depth vignette, and a luma-wipe transition—and measurably eliminate the 8-bit `yuv420p` banding seen in Phase A `S04`?
- **Sources Read:**
  - Three.js / Benjamin Wrensch / Troy Sobotka AgX Rec.2020 inset/sigmoid/outset implementation.
  - `C:\AI_Video_Engine\tools\lemo-opuscar\styles\blueprint\demo\paper.js` (WebGL2 procedural FBM & vignette).
- **Minimal Falsifiable Experiment:**
  - Created `c:\Users\lite\Downloads\something new\shaders\cinema_shader_pack.js` (`agxToneMap`, `softHalation`, `filmGrainDither`, `opticalDepthVignette`, `lumaTransition`).
  - Rendered all 5 passes at `1920x1080` via `vph-pipe.exe --stills 0,1,2,3,4` (`rc=0` in `5.28s`, `badPrograms=0, glErr=0`) into `c:\Users\lite\Downloads\something new\shaders\previews\preview_01..05_*.png` and `shader_pack_gallery_5up.png`.
- **Measured Result & Visual Inspection:**
  - Un-dithered smooth AgX radial gradient (`preview_01_agx_grade.png`): `flat_adjacent_px_pct = 84.58%` (visible 8-bit contour steps).
  - With `filmGrainDither` (`preview_03_film_grain_dither.png`, 1-LSB triangular PDF + shadow-weighted perceptual grain): **`flat_adjacent_px_pct` dropped from `84.58%` to `11.99%`**, completely removing visible banding rings while keeping `mean_rgb` stable (`183.61` → `183.05`).
  - All 5 preview PNGs visually verified in `shader_pack_gallery_5up.png`: smooth warm-white AgX core rolloff, soft halation bloom, clean micro-grain, deep slate optical vignette, and seamless 50% diagonal luma transition.
- **Decision:** **KEEP** `shaders/cinema_shader_pack.js` as the engine's mandatory final look/post-process pass.

---

## Pass 5 — Bit-Exact Frame Determinism Across Cold Runs

- **Question:** Does our WebGL2 shader + integer-hash grain pipeline (`uFrame = frame`, fixed `t = frame / 24.0`, zero `Math.random()`, zero `Date.now()`) produce byte-identical frames across separate cold Chrome/ANGLE processes?
- **Sources Read:**
  - `C:\AI_Video_Engine\skills_hub\anidoodle\skills\anidoodle\SKILL.md` (Law 5: pure `(frame, env)` contract).
  - `C:\Users\lite\.agents\skills\hyperframes\SKILL.md` (Contract Rule 4).
- **Minimal Falsifiable Experiment:**
  - Invoked `vph-pipe.exe --stills 0,1,2,4` twice in independent OS processes (`run_a` vs. `run_b`) and compared PNG SHA-256 hashes and per-pixel `max(|A - B|)`.
- **Measured Result:**
  - `f_0000`: SHA-256 `a7426959d0ef82a8...` == `a7426959d0ef82a8...` (`byte_identical: true`, `max_pixel_diff: 0`)
  - `f_0001`: SHA-256 `8059a601924ce0e4...` == `8059a601924ce0e4...` (`byte_identical: true`, `max_pixel_diff: 0`)
  - `f_0002` (with procedural grain!): SHA-256 `e4f3ea44208922f0...` == `e4f3ea44208922f0...` (`byte_identical: true`, `max_pixel_diff: 0`)
  - `f_0004` (transition + grain!): SHA-256 `e0042fdfb0955312...` == `e0042fdfb0955312...` (`byte_identical: true`, `max_pixel_diff: 0`)
- **Decision:** **KEEP** integer PCG hash `(fragCoord, frameIndex, seed)` + `t = frame / fps` as a hard engine invariant.

---

## Pass 6 — Self-Check by Looking + Checkable Cinematic Grammar Gate

- **Question:** Can one automated post-render gate (`self_check_video` + contact-sheet generator) catch all four silent technical defects observed in Phase A (`S02` 49-frame fencepost & black frames, `S12` 96 kHz `loudnorm` bug, `S14` `yuvj420p` pixel format) while passing a corrected hybrid master (`exp6_clean_hybrid_2s.mp4`), and how do we express cinematic grammar as machine-checkable rules?
- **Sources Read:**
  - `C:\AI_Video_Engine\tools\lemo-opuscar\DIRECTOR.md` (§3–§11: reading hold `(chars / 15) + 1.5s`, min `1.8s`, `>= 4` camera moves, subject `>= 1/3` frame height, `-14 LUFS`, 2 real silences, J/L cuts).
  - `C:\AI_Video_Engine\scripts\core\verify_master_video.py` & `tools\rust_mirage_qa\src\main.rs` (`BLACK_LUMA_THRESH=8.0`, `FREEZE_MAE_THRESH=1.2`).
- **Minimal Falsifiable Experiment:**
  - Fixed `S12`'s 96 kHz audio bug by placing `aresample=48000` *after* `loudnorm=I=-14.0:TP=-1.5:LRA=7.0` (`-ar 48000`) and muxed onto Pass 1's 48-frame `Jolteon` + `ManimGX` RGBA video (`exp6_clean_hybrid_2s.mp4`, `0.402s`).
  - Ran `self_check_video()` across `S02`, `S12`, `S14`, and `exp6_clean_hybrid_2s.mp4`.
- **Measured Result:**
  - `S02_manimgx_raw` → **`FAIL`** (`["frame_count_mismatch:49!=48", "black_frames:49", "excess_static_frames_pct:77.08%"]`)
  - `S12_ffmpeg_96khz_bug` → **`FAIL`** (`["bad_audio_sample_rate:96000!=48000"]`)
  - `S14_remotion_yuvj420p` → **`FAIL`** (`["non_standard_pix_fmt:yuvj420p"]`)
  - `exp6_clean_hybrid_2s.mp4` → **`PASS`** (`frames: 48`, `issues: []`, `48000 Hz` stereo AAC, `yuv420p`, `static_pct: 0.0%`).
- **Checkable Cinematic Grammar Rules Locked:**
  1. **Reading Hold:** `cue.end - cue.start >= max(1.8, len(cue.text) / 15.0 + 1.5)` seconds; `<= 42` chars per single-line caption.
  2. **Zero Empty HUDs:** Caption/callout containers unmount (`opacity == 0` / not drawn) whenever `text == ""` (eliminating `neutrino_manimgx_30s` `f=252` blank box).
  3. **Safezone & OCR Cap:** All text inside `x in [96, 1824]`, top HUD `y_bottom <= 165`, captions `y_top >= 885`, total simultaneous text regions `<= 4` (`OCR tokens <= 8`).
  4. **One Medium & Non-Void Stage:** Background luma `mean in [14, 175]` (no `#000000` pitch-black void and no `mean > 195` blown white studio wall); never paste 2D cartoon clipart onto live-action macro video.
  5. **Camera & Motion Cadence:** `>= 4` distinct `C¹`-continuous camera trajectories (`push`, `pull`, `orbit`, `track/crane`) per `60s`; zero freeze spans (`MAE < 1.2` for `>= 0.5s`); at least one J/L audio cut (`+-0.25s` audio lead/trail across visual cut) and `-14.0 +- 1.0 LUFS` (`TP <= -1.0 dBFS`, `48000 Hz`).
- **Decision:** **KEEP** all 5 checkable grammar rules + mandatory post-render `self_check_video` + 6-tile contact sheet visual inspection.

---

## Pass 7 — Falsifying `EffectCraft` Transparent RGBA Video Export (Convergence Pass 1)

- **Question:** `effectcraft-cli.exe --help` lists `--transparent` on `render-frame` and `--channels rgba` on `--format webm`. Does it actually emit 4-channel alpha (`yuva420p` / RGBA PNG) for direct overlay compositing?
- **Sources Read:** `effectcraft-cli.exe --help` (`render-frame --transparent`, `render --format webm --channels rgba`).
- **Minimal Falsifiable Experiment:**
  - Ran `effectcraft-cli.exe --project smoke_2s.ecproj --gpu render-frame --comp SmokeVFX --frame 12 --transparent --out ec_rgba_f12.png` and `render --format webm --channels rgba --out ec_rgba_1s.webm`.
- **Measured Result:**
  - `ec_rgba_f12.png` decoded shape: **`[1080, 1920, 3]`** (3-channel opaque RGB; solid layer + fractal noise write opaque alpha).
  - `ec_rgba_1s.webm` (`14.64s` for 24 frames = `1.64 FPS`, slower than pure-Rust H.264's `4.15 FPS`!) probed via `ffprobe`: **`codec_name: "vp9", pix_fmt: "yuv420p"`** (no alpha plane!).
- **Decision:** **DROP** `EffectCraft` WebM RGBA export. Render `EffectCraft` particles/rays on `#000000` in fast H.264 (`4.15 FPS`) and composite via FFmpeg `blend=all_mode=screen` (or use `ManimGX` raw RGBA `FrameSink` for true alpha vector overlays). *No change to core hybrid architecture.*

---

## Pass 8 — Pinpointing `Lemo-Opuscar` Unbuilt Font Failure (Convergence Pass 2 — Stop Rule Met)

- **Question:** Does staging `voices/dur.json` and `/core/fonts` alone make an unbuilt `Lemo-Opuscar` style demo (`styles/blueprint/demo/index.html`) render directly in `vph-pipe.exe` without running `setup.sh`?
- **Sources Read:** `tools/lemo-opuscar/styles/blueprint/demo/main.js` (`L9, L86-88`) and `styles/blueprint/demo/fonts/fonts.css` (`L1-5`).
- **Minimal Falsifiable Experiment:**
  - Staged `styles/blueprint/demo`, `/core/fonts`, and synthesized `voices/dur.json`, then ran `vph-pipe.exe --dur 2.0`.
- **Measured Result:**
  - Still exited `rc=1` (`NetworkError`), and opening `styles/blueprint/demo/fonts/fonts.css` revealed why: `src:url(ArchitectsDaughter-Regular.ttf)` expects per-demo `.ttf` font files inside `styles/blueprint/demo/fonts/` (fetched during `setup.sh`), so `await document.fonts.load('400 40px Architects')` rejects when offline fonts aren't populated in that local subfolder.
- **Decision:** **DROP** direct execution of un-populated `lemo-opuscar/styles/*/demo/` folders; instead, **KEEP** `Lemo-Opuscar`'s 99 `STYLE.md` palettes/camera grammars inside our self-contained offline scene bundle where fonts are verified local files (`assets/fonts/*.ttf`).
- **Stop Rule Triggered:** Passes 7 and 8 both refined edge constraints without altering our verified hybrid architecture, and all questions in Section 7 are now backed by empirical evidence.

---

## Phase B Executive Summary

1. **Best Hybrid Handoff:** `Sculta`/`BoneDry`/`Caulker` `.glb` → resident-GPU `Jolteon` Vulkan (`263 ms/frame`) or WebGL2 + `cinema_shader_pack.js` (AgX + halation + seeded triangular grain eliminating 8-bit banding) → `ManimGX` `Scene.render(video=None, frames=sink)` streaming raw transparent GPU `RGBA` directly into `FFmpeg h264_nvenc` (`4.3s` for 2s 1080p composite, `0` intermediate PNGs).
2. **Biggest Speed Wins Proven:** (a) JPEG-95 `image2pipe` (`43.36 FPS` vs PNG `3.18 FPS`, **`13.64x` speedup** at `42.62 dB` PSNR); (b) Resident-BVH `Jolteon` batching (**`3.64x` speedup**, `958 ms` → `263 ms/frame`); (c) FFmpeg `h264_nvenc` master assembly (`0.4s–3.0s`) replacing Remotion's `38s` `3.9 GB` `public/` copy overhead.
3. **Reliability Wins Proven:** Bit-exact frame determinism (`max_pixel_diff = 0` across cold runs), post-`loudnorm` `aresample=48000` fixing the 96 kHz AAC bug, and `self_check_video` catching all silent Phase A defects automatically.

---

## Pass 9 — Multi-Part `Sculta inst()` Citadel + `Caulker` + `BoneDry` + `Jolteon` Mode Scaling (Re-Loop Pass 1)

- **Question:** How fast do `sculta inst()`, `caulker`, and `bonedry` construct a complete multi-part 3D fortress + walkable courtyard + rigged sentinel on this laptop, and what are the exact `ms/frame` trade-offs across `jolteon` `realtime` / `fast` / `pt` at `960x540` vs `1920x1080`?
- **Script:** `experiments/reloop_heavy_castle_bench.py` (`experiments/reloop_results.json`, `experiments/reloop_castle/castle_turn6.png`, `sentinel_transparent.png`).
- **Measured Results:**
  - **Rust 3D Asset Build (`0.307s` total):**
    - `sculta eval --scene --strict --critique` (`castle.sculta` w/ `inst()` 4 corner towers + 19 merlons + arched gate boolean): **`0.071s` (`56.96 KB` `.glb`)**. Note: `sculta` list comprehensions accept only `range(...)`, not tuple iteration.
    - `caulker eval --strict` (`courtyard.caulk`, sealed navmesh + `assert reachable`): **`0.097s` (`10.61 KB` `.glb`)**.
    - `bonedry eval --strict` (`sentinel.bd`, 16-link humanoid rig + 20f walk cycle): **`0.139s` (`136.63 KB` `.glb`)**.
  - **Pre-Render Visual Verification:** `jolteon render --sheet turn6 --mode realtime --res 1920x1080` took **`3.669s`**; `jolteon render --transparent --mode fast --res 960x1080` took **`1.318s`** with genuine 4-channel RGBA `[0, 255]` alpha.
  - **`jolteon eval` Cold Render Matrix (`castle.jolt`):**
    - `realtime 960x540` (`taa=2`): **`1.417s`** (`254.5 ms` GPU) | `1920x1080`: **`2.316s`** (`866.2 ms` GPU).
    - `fast 960x540`: **`1.332s`** (`418.7 ms` GPU) | `1920x1080 --exr`: **`2.375s`** (`1343.1 ms` GPU).
    - `pt 1920x1080 spp=8 --exr`: **`2.647s`** (`1032.7 ms` GPU, `71.21 MB` 13-channel EXR) | `spp=16` PNG: **`2.027s`** (`1117.7 ms` GPU).
    - `pt 1920x1080 spp=8 --fog 0.018` (`render`): **`2.523s`** (`720.9 ms` GPU), visually noisy fog grain at `spp=8`.
  - **`jolteon render --turntable-bench 12` (Resident BVH/IBL):**
    - `960x540`: **`2.231s`** (`65.64 ms/frame`, **`15.2 FPS`**, `p95=73.07 ms`) -> ideal proxy preview loop!
    - `1920x1080`: **`4.973s`** (`267.47 ms/frame`, **`3.7 FPS`**, `p95=289.95 ms`) -> ideal true-3D orbit path!
- **Decision:** **KEEP** `960x540 realtime` (`65.6 ms/f` resident / `1.4s` cold) + `turn6` (`3.7s`) for the fast inner agentic iteration loop, and escalate to `pt --exr` or `1080p realtime` only after layout/look sign-off.

---

## Pass 10 — Exposing Chrome CDP Bottleneck in WebGL2 Deep-EXR Parallax (`vph-pipe.exe`)

- **Question:** Can Chrome `vph-pipe.exe` reproject one `pt --exr` (`13`-channel uncompressed OpenEXR 2.0 parsed in `1.087s` via pure Python+NumPy) into a `48`-frame `1080p` camera push-in (`AgX + God-Rays + Grain`) faster than `Jolteon` native `realtime` (`267 ms/f`)?
- **Minimal Falsifiable Experiment:** Packed EXR linear Beauty as lossless `RGBM` PNG + 16-bit normalized disparity (`R=hi, G=lo`) + `CryptoObject00.R` + `normal.Z` and rendered `48 frames` (`2.0s @ 1080p 24fps`) via `vph-pipe.exe --cq 16` (`experiments/reloop_castle/sheet_deep_exr_pipeline.png`).
- **Measured Result:** **`110.442s` (`2300.87 ms/frame`, `0.43 FPS`)** — **`8.6x` SLOWER** than `Jolteon` resident 3D Vulkan (`267 ms/f`), plus visual inspection revealed washed-out low-end shadows from 8-bit `RGBM` min-scale clamping and excess constant linear fog (`+0.045`).
- **Decision:** **DROP** Chrome `vph-pipe.exe` for per-frame 1080p Deep-EXR image warps. Reserve `vph-pipe.exe` strictly for HTML/CSS typography cards or short diagrams where DOM layout adds unique value.

---

## Pass 11 — PyTorch CUDA Float32 Deep-EXR + Sky-Peel Reprojection -> Direct NVENC Pipe (`16.5x` Speedup Verified)

- **Question:** Replacing Chrome CDP (`110.44s`) with PyTorch CUDA `float32` linear OpenEXR processing directly on the RTX 2050 piped into `FFmpeg h264_nvenc` — what speedup, precision, and geometric silhouette artifacts occur?
- **Sources & Script:** `experiments/reloop_cuda_vs_vph.py` (`experiments/reloop_pass11_cuda.json`, `experiments/reloop_castle/sheet_cuda_deep_exr.png`).
- **Measured Result (and Iterative Visual Fixes):**
  1. **Raw Speedup:** **`6.675s–7.173s` total (`3.802s–4.893s` GPU render pipe = `9.81–12.62 FPS`, `79–102 ms/frame`)** for 48 `1080p` frames + `BoneDry` RGBA sentinel composite — **`15.4x–16.5x` faster than `vph-pipe` (`110.4s`)** and **`~17x` faster than per-frame Path Tracing (`48 * ~2.5s`)**.
  2. **Visual Catch 1 (GLSL `mat3` column-major bug):** Copying `cinema_shader_pack.js` GLSL matrices as row-major with `.T` shifted navy blue sky to bright lavender; matching column-major multiplication without `.T` restored exact golden-hour AgX fidelity (`sheet_cuda_deep_exr.png` verified).
  3. **Visual Catch 2 (Silhouette streak limit):** Single-layer backward relief ray-marching with `bilinear` disparity caused diagonal rubber-sheet stripes behind castle spires at lateral shift `>= 1%`. Replacing it with **2-layer Sky-Peel (`disp < 0.015` multi-scale dilated backdrop) + nearest-neighbor disparity mask** eliminated 100% of silhouette streaks up to `pan <= 1.0%` (`sheet_cuda_deep_exr.png` `f=0..47`).
- **Decision:** **KEEP** the dual-path 3D strategy:
  - **Path A (Cinematic Anchor Push/Tilt/Look-Dev):** 1 `Jolteon pt --exr` (`~2.6–4.2s`) -> CUDA `float32` 2-layer sky-peel + AgX + halation + grain -> NVENC (`~4–7s` per 48f) whenever camera lateral offset `<= 1.0%` and scene geometry is static/layered.
  - **Path B (True 3D Orbit / Dynamic Geometry):** `Jolteon --mode realtime` (`65.6 ms/f @ 540p` preview, `267 ms/f @ 1080p` final) + `jolteon --transparent` / `BoneDry` animated overlays when orbit `> 1.5%`.
  - **Framing Guard:** Bias target vertical framing / keep headroom `>= 15%` above tall spires before applying `1.14x` post-EXR dolly push.

---

## Pass 12 — End-to-End Multi-Beat `1080p` Showcase, `gbrp` Screen Blend Fix & Incremental Chunk Cache Proof

- **Question:** When composing `sculta` + `caulker` + `bonedry` + `jolteon` PT Deep-EXR + `jolteon` Vulkan `eval-worker` + `effectcraft` WGPU + `manimgx` GPU RGBA + `librosa`/`loudnorm` audio end-to-end on the `4 GB RTX 2050`, what real cache speedup and compositor edge bugs emerge?
- **Showcase Manifest:** `examples/citadel_showcase/scene.json` (`10.0s`, `240 frames`, `1920x1080 @ 24fps`, 17 DAG chunks).
- **Measured Results & Bugs Fixed:**
  1. **FFmpeg `blend=all_mode=screen` Magenta Corruption:** Piping `yuv420p` (or `rgb24`, which auto-reverts to `yuv420p` for planar filters) directly into `blend=all_mode=screen` screens the chroma planes (`U,V=128 -> 192+`) and turns dark scenes solid magenta. Converting both streams explicitly via `format=gbrp` before `blend=all_mode=screen`, then `format=yuv420p`, yields exact additive light composition.
  2. **`jolteon` HDRI / Area-Light Frustum Discipline:** `area_light | aim("castle")` ignores custom outside-frustum positions with default orbit distance unless positioned behind the camera (`y <= -26m`) or replaced with out-of-frustum `point_light`; likewise `product_dark_rim` and rotated `golden_hour_sky` (`rot=190`) reveal rectangular HDRI softboxes unless oriented (`rot=30`).
  3. **End-to-End Proxy -> Final -> Incremental Rebuild Speedup:**
     - `960x540` proxy loop: `~20.5s` warm (`exr:b3_bg` + CUDA + EffectCraft + stitch), visually inspected on `citadel_showcase_proxy_sheet.png`.
     - `1920x1080` cold final build (sharing cached `assets` + PT `exr` anchors): **`133.278s`** (`beat:b1` 96f CUDA = `8.499s`; `beat:b2` 72f `eval-worker` = `83.357s`; `beat:b3` EffectCraft = `14.775s`; `stitch:master` = `1.913s`; `verdict: "PASS"`, `10.71 MB`).
     - Incremental rebuild after modifying Beat 3 overlay text (`scene.json`): **`15.943s`** (**`14/17` chunks hit SHA-256 cache** in `0.001–0.004s`; **`8.36x` speedup / `88.0%` wall-clock savings**).
- **Decision:** **LOCK** `v0.1.0` architecture (`core/cache.py`, `core/adaptive_tuner.py`, `core/exr_deep.py`, `core/manimgx_bridge.py`, `core/audio_spine.py`, `core/self_check.py`, `core/chunk_pipeline.py`) and publish via `hybrid_engine.py`.
