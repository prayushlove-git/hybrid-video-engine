---
name: deep-aov-shader-compositor
description: Use when driving post-render camera motion, AgX color grading, halation, grain, or WebGL2/CUDA compositing from OpenEXR AOV buffers or cinema_shader_pack.js.
---

# Deep-AOV & Shader Compositor Guide

Turn ONE `Jolteon` Cycles-Lite `.exr` render (`~2.6–4.2s`) into smooth `1080p 24fps` cinema motion at `~12.6 FPS` using `core/exr_deep.py` without Chrome CDP stalls or silhouette tearing.

## Critical Physical & Mathematical Rules

### 1. Parallax vs Orbit Escalation Boundary
- **Safe Single-Anchor Budget (`max_pan_x <= 0.010` / `<= 1.0%`):** Axial camera push/dolly (`zoom 1.0 -> 1.14`) and slight lateral drift (`<= 1.0%`) work cleanly ONLY when separating geometry from distant sky via **2-layer Sky-Peel** (multi-scale dilated `disp < 0.015` backdrop + `nearest` disparity matte lookup).
- **Never bilinear-relief march steep cliffs:** Multi-step backward relief sampling with `mode="bilinear"` disparity creates diagonal rubber-sheet stripes behind spires and towers.
- **Automatic Escalation (`pan > 1.2%` or `orbit > 1.5 deg`):** Escalate the shot to `jolteon_realtime` (`jolteon eval-worker --backend gpu`) — never force wide 3D parallax onto a single 2D/EXR plate.
- **Top Safezone Guard:** When zooming `1.12x–1.18x` on tall spires or towers, anchor `center_xy` above geometric horizon and leave `>= 15%` sky headroom in the initial camera framing.

### 2. Exact Rec.2020 AgX Matrix Ordering (`cinema_shader_pack.js` vs PyTorch)
- `shaders/cinema_shader_pack.js` uses GLSL ES 3.00 `mat3(vec3(...), vec3(...), vec3(...))` (**column-major**, `M * v`).
- In PyTorch (`core/exr_deep.py:agx_tonemap_torch`), placing those exact 3-tuples as rows means you MUST post-multiply `torch.matmul(hwc, M)` **WITHOUT `.T`**. Transposing turns navy sky magenta/lavender!
- Keep ambient haze/vignette dark (`lift <= 0.012` linear, horizon-only aerial tint `<= 0.03`) so shadows remain crisp and non-washed.

### 3. `cinema_shader_pack.js` & `vph-pipe.exe` Exact Contracts (HTML Cards Only)
- `cinema_shader_pack.js` exports ES module `CINEMA_GLSL_COMMON` starting directly with `#version 300 es\nprecision highp float;`. Load HTML callers with `<script type="module">` and prepend `${CINEMA_GLSL_COMMON}` at line 1 of the fragment shader.
- Exact signatures:
  - `agxToneMap(vec3 linearSrgb, float exposure)` (2 args)
  - `softHalation(vec3 baseLinear, float peakMask, vec3 tint, float amount)` (4 args)
  - `opticalDepthVignette(vec3 linearCol, vec2 uv, vec3 liftTint, float falloff)` (4 args)
  - `filmGrainDither(vec3 srgb, vec2 fragCoord, uint frameIndex, uint seed, float strength)` (5 args, integer PCG hash + triangular dither!)
- Exact `vph-pipe.exe` flags: `--html index.html --out out.mp4` or `--stills 0,1 --out-dir stills` (`--work-dir` and `--crf` do not exist; use `--cq` and `<img style="display:none">` + synchronous `ensureInit()` so Frame 0 never renders blank).
