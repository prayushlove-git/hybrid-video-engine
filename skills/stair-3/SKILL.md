---
name: stair-3
description: Use when directing, scaffolding, editing, piping, or gating standalone offline WebGL/HTML 24fps explainer videos via stair3_cli.py and vph-pipe.
---

# STAIR 3 (Offline WebGL, HTML-Pipe & Lemo-Opuscar Engine)

Unified scaffolder and zero-disk-PNG headless Chrome -> NVENC pipe (`vph-pipe`) for offline Three.js (`TIER_2_OFFLINE_WEBGL_MASTER`), Anidoodle, Modular HTML/Canvas/SVG, GSAP, and `renderAt` HTML bundles at `24fps 1920x1080`.

All CLI calls run via `python` calling `skills/stair-3/scripts/stair3_cli.py` and write structured JSON to `--output <json>`.

## 1. Directing, Audio & Typography Locks
- **Craft Priority (`lemo-opuscar/DIRECTOR.md`):** Judge every beat in order: **Sound → Rhythm → Camera (`C¹` continuous) → Directing**. Load `${VPH_ROOT}\tools\lemo-opuscar\styles\<slug>\STYLE.md` on demand.
- **Audio & Model Override:** Route all TTS/SFX via `${VPH_ROOT}\scripts\core\model_router.py` (`v1beta` 7-slot Gemini TTS + CC0 Foley, `-14.0 ± 1.0 LUFS`, `TP <= -1.0 dBFS`, `10s LRA >= 3.5`, `60s LRA >= 5.0`, `speech <= 88%`, zero `edge_tts`, zero pure-sine `>= 500 Hz`).
- **Shader & Safezone Locks:** Use 1-line `GLSL_CLAMP` (`clampPeak`); keep `showCube === false` outside math beats, `Box3` clearance (`minY >= 165`, `maxY <= 885`), `darkSkyPct >= 20%`, and `depthWrite: false` on additive-cone occluders.
- **OCR & HUD Legibility (`stair3-cosmos`):** Keep `#tele` `20–22px` tabular sans (`teleBottom <= 185`), `#caps` `<= 42` chars at `40–44px` inside `min(1120px, calc(100vw - 240px))` (`capsTop >= 880`), `<= 4` non-caption text nodes, and ASCII-safe equations (avoid `∇`, `ψ`, `ħ`, `|` pipes that Mirage OCR misreads).

## 2. `vph-pipe` Timeline Adapters (Priority Order)
Direct binary: `${VPH_ROOT}\tools\rust_3d\bin\vph-pipe` (via `stair3_cli.py fast-pipe`):

| Priority | Adapter | HTML Contract Awaited / Invoked Per Frame |
|---|---|---|
| 1 | `anidoodle_film` | `await window.FILM.ready` -> `FILM.mount(1)` -> `FILM.seek(frame)` |
| 2 | `stair3` | `Main.size()` once -> `await Main.frameAt(tSec)` |
| 3 | `chunked-hybrid-director` | `await Promise.all(Object.values(window.__hf.buildReady))` -> `window.__hf.seek(t)` |
| 4 | `hf_seek_event` | `window.addEventListener('hf-seek', ev)` (`ev.detail.time`, `waitUntil`) |
| 5 | `gsap_timelines` | `window.__timelines` array/map -> `tl.pause().time(t)` |
| 6 | `renderAt` / `render` / `renderFrame` / `drawFrame` | Canvas/DOM mutation **or** returned `data:image/...` URL mounted to `#__vph_render_img` |
| 7 | `gsap_global` | `window.gsap.globalTimeline.pause().time(t)` |

Use `--audit-profile stair3-cosmos` (or `stair3-neutrino`) for STAIR 3 builds and `--audit-profile generic` for standalone HTML/Anidoodle/Modular HTML/Canvas/SVG bundles.

## 3. Reusable CLI Workflows
1. **Browse Styles & Benchmarks:**
   `python skills/stair-3/scripts/stair3_cli.py list-styles --output ${VPH_ROOT}\work\stair3_styles.json`
2. **Scaffold Project (`init-project`):**
   `python skills/stair-3/scripts/stair3_cli.py init-project --slug my-film-60s --title "My Science Film" --beats 6 --style dark-documentary --fast-pipe --dest {USER_HOME}\.gemini\antigravity\scratch\my-film-60s --output ${VPH_ROOT}\work\stair3_init.json`
3. **5-Still Fast Capture + Mirage Gate (~15s Before Any MP4):**
   - `python skills/stair-3/scripts/stair3_cli.py fast-pipe --html dist\index.html --dur 10 --fps 24 --stills 0,60,120,180,239 --out-dir qa\stills --audit-profile stair3-cosmos --output qa\fast_pipe_stills.json`
   - `python ${VPH_ROOT}/antigravity_skills\one-shot-ponytail-video\scripts\stills_qa_gate.py audit-stills --frames 0,60,120,180,239 --fps 24 --stills-dir qa\stills --layout-profile fullscreen_3d --with-mirage --output qa\stills_precheck.json` *(add `--skip-cloud` for local-only checks; omit for Cloud Decision-1 `G10 >= 0.50`)*
4. **Zero-PNG Piped 10s Proto -> 60s Master:**
   - Run `${VPH_ROOT}\scripts\rahu_guard.py check-all` first, then `fast-pipe --html dist\index.html --dur 10 --fps 24 --out dist\proto_10s.mp4 --audio assets\audio\proto_10s.wav --output qa\fast_pipe_render.json`.
   - Gate via `${VPH_ROOT}\scripts\core\verify_master_video.py --min-lra 3.5 --layout-profile fullscreen_3d --with-mirage` before `60s` (`1440f`, `--min-lra 5.0`) and `${VPH_ROOT}/antigravity_skills\benchmark-tier-one\scripts\benchmark_cli.py upsert`.
5. **Offline Self-Test (0 API Spend):**
   `python skills/stair-3/scripts/stair3_cli.py selftest --output ${VPH_ROOT}\work\stair3_selftest.json`
