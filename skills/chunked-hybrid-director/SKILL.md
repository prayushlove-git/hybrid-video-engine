---
name: chunked-hybrid-director
description: Use when planning, building, or debugging multi-beat 24fps 3D/2D hybrid videos on constrained 4 GB VRAM laptops before running renders or stitching masters.
---

# Chunked Hybrid Video Director

Decompose scenes into SHA-256 cached chunks (`core/chunk_pipeline.py`), iterate in `960x540` proxy mode first, and lock `concurrency=1` across GPU binaries (`RTX 2050 4 GB VRAM`).

## Non-Negotiable Pipeline Rules

| Anti-Pattern (Never Do) | Required Engine Pattern |
|---|---|
| Render full `1920x1080` cold on first run | Run `python -m hybrid_engine preview <scene.json>` (`960x540`, `65.6 ms/f`) + visual inspection first |
| Launch `jolteon`, `effectcraft`, `vph-pipe`, or `ffmpeg` in parallel | Run every GPU tool sequentially (`concurrency=1`, free VRAM `>= 2600 MiB`, temp `<= 80 C`) |
| Dump 288 full-frame PNGs for 3D dolly shots or HTML composites | Route `pan <= 1.0%` shots through `core/exr_deep.py` CUDA Deep-EXR (`12.6 FPS`); pipe `ManimGX` raw RGBA directly |
| Call `manimgx render` / `manimgx_cli.py render` to MP4 | Use `core/manimgx_bridge.py` (`Scene.render(video=None, frames=sink)` + `Cut()`) to avoid `x264` & `+1` frame fencepost bug |
| Call `effectcraft-cli render --format webm --channels rgba` | Render VFX on `#000000` in H.264 and composite via FFmpeg `format=gbrp` before `blend=all_mode=screen:shortest=1` (prevents `yuv420p` chroma magenta) |
| Run `loudnorm` without sample-rate reset | Always chain `loudnorm=I=-14.0:TP=-1.5:LRA=7.0,aresample=48000` and `-ar 48000` (prevents 96 kHz AAC bug) |
| Run Chroma `vph-pipe.exe` for 1080p pixel warps (`2.3s/f`) | Reserve `vph-pipe.exe` for HTML typography/diagram cards; use `core/exr_deep.py` for 3D grading/parallax |

## Execution Workflow

1. **Bootstrap & Calibrate:** Run `python -m hybrid_engine bootstrap --non-interactive` and `python -m hybrid_engine tune` to lock `low_vram_4gb` limits (`build/hardware_profile.json`).
2. **Declare Decomposed `scene.json`:** Split `assets` (`sculta`, `caulker`, `bonedry`, `jolteon_turn6`), `beats` (`deep_exr`, `jolteon_realtime`, `effectcraft_screen`), `manimgx_overlay`, and `audio` (`events` / `wav`).
3. **Preview Pass (`< 20s`):** Run `python -m hybrid_engine preview <scene.json>` and inspect `dist/*_proxy_sheet.png` via image viewer before high-res passes.
4. **Final Master (`1920x1080 24fps`):** Run `python -m hybrid_engine build <scene.json>`. Only modified chunks rebuild via `core/cache.py`.
5. **Fail-Closed Verification:** Never report success unless `core/self_check.py` returns `verdict == "PASS"`, `pix_fmt == "yuv420p"`, `audio_sample_rate == 48000`, `issues == []`, and you visually inspected the rendered contact sheet.
