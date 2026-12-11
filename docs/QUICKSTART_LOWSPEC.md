# Low-Spec Laptop Quickstart (16 GB RAM / 4 GB RTX 2050 / CPU Fallback)

This pipeline is tuned to avoid out-of-memory crashes and multi-minute wasted renders on modest hardware.

## Golden Rules for 4 GB VRAM
1. **Run GPU work sequentially (`concurrency=1`):** Never invoke `jolteon`, `effectcraft-cli`, `vph-pipe`, and `manimgx` simultaneously.
2. **Iterate at `960x540` first:**
   - `jolteon render ... --mode realtime --res 960x540` finishes single frames in `~1.4s` (`65.6 ms/frame` resident).
   - Check `jolteon render ... --sheet turn6` (`~3.7s`) for clipping/backface errors before heavy path tracing.
3. **Prefer Deep-EXR CUDA over Chrome CDP for push/tilt camera shots:**
   - When lateral camera shift is `<= 1.0%` (`max_pan_x <= 0.010`), render ONE `jolteon pt --spp 8 --exr` anchor (`~2.6–4.2s`) and synthesize smooth motion at `~12.6 FPS` (`1080p`) via `core/exr_deep.py`, rather than slow Chrome PNG transfers (`0.43 FPS`).
4. **Escalate to Native `Jolteon realtime` (`267 ms/f`) for orbits `> 1.0%`:**
   - Beyond `1.0%` lateral pan, single-anchor depth reprojection reveals background silhouettes; switch the beat engine to `jolteon_realtime`.
5. **Use CPU fallback cleanly if no NVIDIA GPU exists:**
   - `bootstrap.py` automatically selects `tier="cpu_fallback"` (`libx264`, PyTorch CPU float32, lower `pt_spp=4`).
