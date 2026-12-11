# Integrated Tool Guide (`tools/manifest.json`)

Every external binary is isolated in `tools/manifest.json` with a known license, fallback, and live health check (`python -m hybrid_engine doctor`).

## 1. 3D Asset & Level Tools (Sub-second builds)
- **`sculta` (`v0.4.6`):** Headless polyhedral CAD/architecture builder (`sculta eval --scene --strict --out out.glb --render quad.png`).
  - Use `inst(proto, at=[...])` for towers/columns/battlements (`O(1)` memory) and prefix helper meshes with `_`.
  - List comprehensions support `for i in range(...)` only (use explicit point lists for grids).
- **`caulker` (`v0.2.0`):** Watertight room/courtyard builder + navmesh & leak verifier (`caulker eval --strict --glb out.glb`).
- **`bonedry` (`v0.2.0`):** Procedural skeleton, skinning, and walk/action animator (`bonedry eval --strict --out sentinel.glb`).

## 2. Vulkan Renderer (`jolteon v0.1.0`)
- **`jolteon render <file.glb>`:** Accepts CLI `--mode realtime|fast|pt`, `--res WxH`, `--fog FLOAT`, `--transparent`, `--sheet turn6|4view`, `--turntable-bench N`, `--exr out.exr`.
- **`jolteon eval <script.jolt>`:** Takes `--backend gpu`, `--out`, `--exr`, `--sheet`, `--strict|--no-strict`; configure `res=(W,H)`, `engine=...`, and `spp=...` inside `render(...)` in `.jolt`. Passing a positional stdin omit causes wait — always pass script filename.

## 3. 2D Vector / Shader / VFX Layers
- **`manimgx` (`v0.1.1`, Python 3.14 venv):** Always bypass its CPU `x264` MP4 exporter (`+1` trailing frame bug); stream transparent GPU `RGBA` directly via `Scene.render(video=None, frames=sink)` (`core/manimgx_bridge.py`).
- **`vph-pipe.exe`:** Headless Chromium WebGL2/HTML capture (`--html index.html --out out.mp4` or `--stills 0,1 --out-dir ...`). Best for crisp HTML typography/diagram cards; use `core/exr_deep.py` for high-FPS 1080p relighting.
- **`effectcraft-cli` (`v0.25.1`):** Render additive particles/rays on `#000000` in fast H.264 and screen-blend in FFmpeg (`--channels rgba` outputs opaque 3-channel YUV420p).

## 4. Audio & Verification
- **`librosa` (`0.11.0`) + `FFmpeg NVENC`:** Extract beat transients (`core/audio_spine.py`) and normalize loudness with `loudnorm=I=-14.0:TP=-1.5:LRA=7.0,aresample=48000` + `-ar 48000` to prevent FFmpeg's `96 kHz` AAC bug.
