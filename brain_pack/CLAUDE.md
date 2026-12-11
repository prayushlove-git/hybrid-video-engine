# Hybrid Video Engine — Portable Workspace Contract (Auto-Generated)

## Runtime Standards
- **Paths & CLI:** `python -m hybrid_engine <bootstrap|doctor|tune|preview|build|check>` | `core/paths.py`
- **Model Router:** `core/model_router.py` (`api_version="v1beta"`, `config/model_matrix.json`, 7-slot + Magpie failover)
- **Video / Audio:** `1920x1080` @ `24fps`, `yuv420p`, `48000 Hz`, `-14.0 +/- 0.5 LUFS (two-pass linear loudnorm -> aresample=48000)`, True Peak `<= -1.0 dBTP`
- **Hardware & Repo Guard:** VRAM `>= 2600 MiB` (or automatic `cpu_fallback`), Disk `>= 15 GB`, GPU halt `80C`, Max tracked file `<= 2 MB`
- **Banned:** edge-tts, atempo on TTS, pre-loudnorm 96kHz upsampling, synthetic pure-sine >= 500 Hz, broken hyperframes / glaxnimate / uninstalled whisperx or manim-ce claims, raw #000000 / #FFFFFF cycloramas, hardcoded host or user home paths

## Verification & Memory Commands
- Bootstrap & Brain Init: `python -m hybrid_engine bootstrap --profile core --init-brain`
- Doctor & Health: `python -m hybrid_engine doctor --strict`
- Video QA Gate: `python -m hybrid_engine check <video.mp4> --mode master` (`chunk` for silent video slices)
- Factory & Memory Lookup: `python factories/brain_router.py "<prompt>"` & `python core/story_search.py --query "<query>"`
