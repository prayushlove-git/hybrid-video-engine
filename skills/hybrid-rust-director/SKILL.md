---
name: hybrid-rust-director
description: Routes chunked low-VRAM/zero-GPU video rendering, vph-brain-mcp memory/quarantine loops, vph-cut NLE verbs, and rust-anything parity gates without legacy bloat.
---

# Hybrid Rust Video Director (Self-Evolving Core)

## 1. Turn-1 Lookup Order (Zero Bloat)
1. **Check Memory First:** Call `vph-brain-mcp:rag_search` (`exclude_quarantined=true`) before planning or generating assets.
2. **Reuse Verified Chunks:** Call `vph-brain-mcp:cache_lookup` with `(recipe_hash, encoder_key, hw_tier)`. Only render dirty `5s` (`120f`) chunks.
3. **Never Load Legacy Stacks:** Do NOT invoke Remotion, HyperFrames, Glaxnimate CLI, WhisperX, Blender local, or `edge_tts`. Do NOT mount `rust-anything` MCP in global video sessions (use CLI only during code-migration tasks).

## 2. Hardware & Concurrency Guardrails (Hard Floors)
- **GPU Gate (RTX 2050 4 GB VRAM):** Strictly `--concurrency=1`, free VRAM `>= 2,600 MiB`, GPU temp `<= 78°C`, free SSD `>= 15 GB`.
- **Dynamic RAM Cap:** Compute `min(70% available_ram, total_ram - 4 GB, 20 GB)`—never hard-push `14 GB` on a `16 GB` host.
- **Tier Routing (Light -> Heavy):**
  - `tier0_2d` (4 GB RAM / 0 GPU): `clipen` + `ffmpeg libx264` (`< 500 MB` RAM).
  - `tier0_cpu_3d` (8 GB RAM / 0 GPU): `vph-pipe --gl-backend swiftshader-cpu --enable-unsafe-swiftshader` at `540p/720p`, baked sky, `8s/frame` watchdog.
  - `tier2_gpu` (4 GB VRAM+): `exr_deep` CUDA / `jolteon` Vulkan / `effectcraft --gpu` / `manimgx` RGBA `FrameSink` / `vph-pipe` ANGLE D3D11 + `h264_nvenc`.

## 3. Closed-GOP Editing & Audio Invariants (`vph-cut`)
- **Single Spec:** Mutate `film.scene.json` strictly through `vph-cut` (`plan` / `build`). Never hand-craft raw multi-clip `ffmpeg -filter_complex` strings.
- **Stream-Copy Safety:** Every chunk producer must output the active canonical profile (`-profile:v high -level:v 4.1 -pix_fmt yuv420p -r 24 -g 24 -keyint_min 24 -sc_threshold 0 -bf 0 -color_range tv -video_track_timescale 12288`).
- **Transitions & J/L-Cuts:** Place non-hard transitions in exact GOP-aligned bridge chunks; mux `48000 Hz` two-pass linear `loudnorm` (`-14.0 +/- 0.5 LUFS`, `aresample=48000` AFTER `loudnorm`) on the master bus after video concat.
- **Determinism:** Game-world chunks (`window.__VPH_SEEK_FRAME(n)`) must use closed-form math (no unseeded `Math.random()` or recursive springs) and await `window.__VPH_READY`.

## 4. Fail-Closed QA, Quarantine & Circuit Breaker
- Run `vph-brain-mcp:qa_verify_and_record` (`mode="chunk"` for video-only slices; `mode="master"` for final muxed MP4).
- **Zero Soft-Success Lies:** Any failed check returns MCP `isError=true` with `{error_code, failure_class, retryable, remediation_hint}`.
- **Quarantine Discipline:**
  - `INFRA_TRANSIENT` (VRAM/temp/OOM/disk/killed) -> Delete `.tmp`, log capsule, **NEVER quarantine** good assets or cache keys.
  - `ARTIFACT_DEFECT` (black/freeze/96 kHz/`yuvj420p`/wrong `nb_frames`/sine `>= 500 Hz`) -> Quarantine output SHA with mandatory `reason_code` in `quarantine_events`.
- **Two-Failure Stop:** If `circuit_breaker_state.tripped == 1` (`2` consecutive failures on same `(scope_key, error_code)`), HALT immediately and surface both exact receipts to the user.
- **Disk Hygiene:** Call `vph-brain-mcp:cache_prune` when cache exceeds quota (evicts `QUARANTINED` first, respects `pinned=1` and `15m` grace window via two-phase tombstones).

## 5. `rust-anything` Migration Policy (Dev-Time CLI Only)
- **Port ONLY CPU-hot pure kernels** (`media_vault` SHA-256 + DCT `pHash`/`dHash` via `vph-py-ext` with `abi3-py311`, `extension-module` off by default, `&[u8]`/path boundaries—no raw `numpy` pointer ABI).
- **Keep Python:** `model_router`, `reference_ingest`, `stock_sources`, `seo_keyword_hub`, `open_access_archives`, `brain_pack`, `manimgx_bridge`, `bootstrap`.
- **Mandatory Sequence:** `rust-anything record` (`>=100` golden + negative fixtures) -> implement -> `diff` (`0` drift + bidirectional HMAC test) -> `fuzz` (`>=10k` runs, `0` panics) -> `bench` (`>=3x` speedup) -> cross-OS CI (`Windows MSVC` + `Linux`) -> `enable`.
