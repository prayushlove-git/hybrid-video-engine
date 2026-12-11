# Changelog

All notable changes to this project are documented here. Follows semantic versioning (`MAJOR.MINOR.PATCH`).

## [0.1.0] — 2026-12-11
### Added
- `hybrid_engine.py`, `bootstrap.py`, `core/doctor.py`, and `tools/manifest.json` with 3-label diagnostics (`VERIFIED` / `PARTIAL` / `BROKEN`) and hardware VRAM/disk gates.
- `core/cache.py` & `core/adaptive_tuner.py` for SHA-256 content-addressed chunk caching and automatic `4 GB VRAM` escalation (`deep_exr_cuda` vs `jolteon_realtime`).
- `core/exr_deep.py` pure-Python uncompressed OpenEXR 2.0 reader + PyTorch CUDA `float32` 2-layer sky-peel parallax + Rec.2020 AgX tone mapping (`12.62 FPS` @ `1920x1080`, `16.5x` faster than Chrome CDP pixel transfer).
- `core/manimgx_bridge.py` (`Scene.render(video=None, frames=sink)` GPU RGBA pipe) & `core/audio_spine.py` (`librosa` beat extraction + post-`loudnorm` `aresample=48000` `-14.0 LUFS` AAC).
- `core/self_check.py` & `core/chunk_pipeline.py` fail-closed QA gate (`yuv420p`, `24fps`, `48 kHz`, zero freeze spans, contact sheets).
- `skills/` (`chunked-hybrid-director`, `rust3d-castle-and-rig`, `deep-aov-shader-compositor`) and `examples/citadel_showcase/` end-to-end prototype.
