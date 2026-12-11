# ENGINE_DESIGN.md — Phase C Hybrid Video Engine Architecture

Every component in this design is restricted strictly to tools marked **`VERIFIED`** (or **`PARTIAL`** using the exact fixes tested and verified in Phase B Passes 1–6). Zero unverified or missing tools (`Blender`, `Glaxnimate CLI`, `WhisperX`, standard `Manim CE`) sit in the active runtime path.

---

## 1. Single Source of Truth: `film.scene.json`

Every video is completely defined by **one deterministic JSON manifest** (`film.scene.json`). No hidden state lives in agent chat history or scattered scripts.

### What `film.scene.json` Contains
```json
{
  "schema_version": "1.0.0",
  "slug": "gravity-bends-light-30s",
  "seed": 20261211,
  "format": { "width": 1920, "height": 1080, "fps": 24, "duration_sec": 30.0, "total_frames": 720 },
  "look": {
    "style_id": "dark-documentary",
    "palette_oklch": { "bg_deep": "#090E1A", "bg_lift": "#142038", "accent": "#F59E0B", "ink": "#F8FAFC" },
    "shader_pass": { "tone_map": "agx", "exposure": 1.12, "halation": 0.35, "grain_strength": 0.022, "vignette": 1.35 }
  },
  "audio": {
    "narration_lines": [
      { "id": "vo_01", "t_start": 0.30, "text": "Massive stars curve the geometry of spacetime itself." }
    ],
    "music": { "bpm": 84, "source": "vault://cc0/dark_pulse_84bpm.wav", "duck_db": -12.0 },
    "foley_events": [
      { "t_sec": 0.30, "sfx": "vault://sfx/low_sub_swell.wav", "gain_db": -6.0 }
    ],
    "silence_windows": [[13.8, 14.6], [24.2, 25.0]],
    "target_lufs": -14.0,
    "sample_rate_hz": 48000
  },
  "beats": [
    {
      "id": "beat_01",
      "frame_start": 0,
      "frame_end": 144,
      "intent": "3d_mechanism_with_math",
      "quality_tier": "cinematic_3d",
      "camera": { "move": "orbit_push_c1", "fov_deg": [46, 41], "azimuth_deg": [-28, 14], "elevation_deg": [18, 24] },
      "layers": [
        { "role": "stage_3d", "engine": "sculta_jolteon", "spec": "stages/curved_grid_well.sculta" },
        { "role": "shader_grade", "engine": "webgl_shader_pipe", "preset": "cinema_agx_grain" },
        { "role": "math_overlay", "engine": "manimgx_rgba", "latex": "\\Delta \\phi = \\frac{4GM}{c^2 b}" }
      ],
      "caption": { "text": "Gravity curves spacetime geometry", "t_in": 0.35, "t_out": 3.95 },
      "transition_out": { "type": "luma_wipe", "frames": 12, "j_cut_audio_lead_sec": 0.25 }
    }
  ]
}
```
Derived machine-generated lockfiles (written next to `film.scene.json`, keyed by SHA-256 of inputs):
- `build/audio_cues.json` (`Librosa` 24fps `rms`, `onset`, `beat_frames` + `faster-whisper` word timings)
- `build/receipt.json` (`ffprobe`, loudness, frame hashes, contact-sheet paths, QA pass/fail verdict)

---

## 2. Pipeline Stages (Inputs & Outputs of Each Stage)

```
[1. Spec & Grammar Lint]  film.scene.json ──► validated.scene.json (or hard Schema/Grammar Error)
         │
         ▼
[2. Audio & Cue Spine]    narration + CC0 stems ──► master_48k.wav (-14 LUFS) + audio_cues.json (Librosa 24fps)
         │
         ▼
[3. Light Asset Prep]     .clipen / .sculta / .caulk / .bd ──► watertight .glb + 2D .svg/.png (< 0.3s/asset)
         │
         ▼
[4. Preview Gate (5-8f)]  1 keyframe per beat rendered at full 1080p ──► preview_contact_sheet.png + self_check
         │
         ▼
[5. Beat Segment Render]  Per-beat routed engine (ManimGX / WebGL Shader / EffectCraft / Jolteon) ──► beat_XX.mp4
         │
         ▼
[6. Shader & RGBA Pass]   cinema_shader_pack.js (AgX + grain + luma wipe) + ManimGX RGBA pipe ──► graded_XX.mp4
         │
         ▼
[7. FFmpeg NVENC Master]  graded_01..N.mp4 + master_48k.wav (filter_complex + aresample=48000) ──► master.mp4
         │
         ▼
[8. Fail-Closed QA Gate]  ffprobe + pixel scan + mirage_qa.exe + 12-frame contact sheet ──► receipt.json (PASS/FAIL)
```

| Stage | Input | Tool Executed | Output |
|---|---|---|---|
| **1. Spec & Grammar Lint** | `film.scene.json` | Python `scene_linter.py` (pure CPU, `<50 ms`) | `validated.scene.json` (checks frame math, reading holds, safezones, camera move variety, license/tool availability). |
| **2. Audio & Cue Spine** | `validated.scene.json` | `model_router.py` (`v1beta` TTS) + `faster-whisper` + `librosa 0.11.0` + `ffmpeg loudnorm,aresample=48000` | `build/master_48k.wav` (`48 kHz`, `-14.0 +- 1.0 LUFS`, `TP <= -1.0 dBFS`) + `build/audio_cues.json` (`24fps` `rms`, `onset`, `beat_frames`). |
| **3. Light Asset Prep** | `.clipen`, `.sculta`, `.hull`, `.bd`, `.caulk` | `clipen.exe`, `sculta.exe --scene --strict`, `hullyeah.exe`, `bonedry.exe`, `caulker.exe` (`70–260 ms` each) | Watertight, UV-packed `.glb` meshes and crisp `.png`/`.svg` schematics. |
| **4. Cheap Preview Gate** | `validated.scene.json` + `.glb` + `audio_cues.json` | `manimgx inspect`, `jolteon --mode fast --strict` (1 frame/beat), `vph-pipe.exe --stills` | `build/preview_sheet.png` + `build/preview_audit.json` in **`4–8 seconds`**. |
| **5 & 6. Beat Render + Shader/RGBA Handoff** | Validated beat spec + `.glb` + `audio_cues.json` | Routed per beat (Section 3 below) + `shaders/cinema_shader_pack.js` + `ManimGX` raw `FrameSink` RGBA pipe | Per-beat `build/segments/beat_XX.mp4` (`1920x1080`, `24/1` CFR, `yuv420p`, exact `frame_end - frame_start` frames). |
| **7. Master Assembly** | `beat_01..N.mp4` + `master_48k.wav` | `ffmpeg` (`filter_complex` luma transitions/concat + `-c:v h264_nvenc -preset p4 -cq 16 -bf 0 -fps_mode cfr -c:a aac -ar 48000`) | `dist/<slug>.mp4` + `dist/<slug>.subtitles_en.srt` (`~3s` for 30s; `<4m` for 10m). |
| **8. Automatic Quality & Visual Self-Check** | `dist/<slug>.mp4` | `self_check_gate.py` (`ffprobe` + OpenCV frame metrics + `mirage_qa.exe` + 12-tile contact sheet) | `dist/receipt.json` + `dist/contact_sheet.png`. Promotion blocked unless `verdict == "PASS"`. |

---

## 3. Light-to-Heavy Routing & Escalation Rules

First check `rahu_guard.py` (`VRAM_free >= 2600 MiB`, `GPU_temp <= 80°C`, `disk_free >= 15 GB`). Every beat is routed to the **lowest-cost verified tier** capable of rendering its `intent`:

| Tier | Cost Class (Measured RTX 2050 Speed) | Tools Used | Selected When Beat Needs... | Escalation Trigger to Next Tier |
|---|---|---|---|---|
| **Tier 0 (Pure NVENC Assembly/Grade)** | **Ultra-Light** (`40–106 FPS`, `~0.02s/frame`) | `FFmpeg 9.0.1 h264_nvenc` + archival Track-A plates (`>=4%` Ken Burns transform) | Archival photo/video plates, kinetic cuts, audio ducking, subtitles, luma wipes. | Needs animated vector equations, data charts, shaders, or 3D geometry. |
| **Tier 1 (GPU Vector / Math / VFX)** | **Light-GPU** (`4–22 FPS`, `0.05–0.24s/frame`) | `ManimGX` (`FrameSink` RGBA → `h264_nvenc`), `Clipen` (`0.25s`), `EffectCraft --gpu` (`4.15 FPS`) | Mathematical equations, technical diagrams, graphs, vector morphs, volumetric rays/particles. | Needs interactive DOM typography, multi-plane parallax, or 3D camera perspective. |
| **Tier 2 (WebGL2 / Three.js + Cinema Shaders)** | **Medium-GPU** (`1.2–3.0 FPS` PNG; faster with JPEG-95 pipe) | `vph-pipe.exe` + Three.js / Canvas2D + `cinema_shader_pack.js` + `Lemo-Opuscar` style tokens | Stylized 2.5D/3D explainers, custom GLSL visualizers, `Tiny-NeDO` WebGPU cloth/soft-body. | Needs watertight CAD booleans, multi-bounce PBR area lighting, raytraced shadows, or articulated character skinning. |
| **Tier 3 (Native Rust 3D + Vulkan PBR)** | **Heavy-Local** (`3.8 FPS` resident BVH / `1.04 FPS` per-frame reload) | `Sculta` + `HullYeah` + `BoneDry` + `Caulker` → `Jolteon` Vulkan GPU (`realtime` / `pt`) | Mechanical cutaways, sealed architectural fly-throughs, PBR metal/dielectric optics, rigged characters. | Needs full Cycles caustics, fluid/smoke VDBs, or >2M-poly sculpts exceeding 4 GB VRAM. |
| **Tier 4 (External Blender / Cloud Offload)** | **Heavy-External** (Off-machine only) | Remote Colab T4 (`BLENDER_COLAB_FREE_T4_RENDER.ipynb`) or GitHub Actions (`2,000` free min/mo) | Explicit user request for Blender Cycles/fluid simulations or heavy React/Remotion batches. | **Hard Local Guard:** Because `blender.exe` is `BROKEN` (not installed locally), local Tier-4 escalation halts cleanly and either offers Tier-3 `Jolteon` fallback or emits a Colab job bundle. |

---

## 4. Cheap Preview vs. Final Render

1. **Cheap Preview (`4–8 seconds`, Zero MP4 Encoding Tax):**
   - Before rendering any video segment, the engine computes **1 representative midpoint frame per beat** (plus transition boundary frames):
     - `ManimGX`: `manimgx inspect` (`3.0s`, outputs annotated multi-panel PNG + automated 2D text-overlap/clipping layout check).
     - `WebGL2 / HTML`: `vph-pipe.exe --stills 0,60,120,...` (`~4.5s` for 5 stills, running DOM safezone + WebGL shader compile + PNG luma audit).
     - `Rust 3D`: `jolteon.exe render --mode fast --strict` (`~0.9s/still`, outputting photometric exposure, shadow coverage, and object screen-fill % in ~95 tokens of text).
   - Tiles those stills into `build/preview_sheet.png` for immediate agent + user inspection.
2. **Two-Stage Final Render (`10s` Prototype → Full Master):**
   - For any video `> 15s`, render the hardest `10s` (`240` frames) slice first via `h264_nvenc`, run Stage 8 QA, and only then render remaining beats.
   - Because each beat renders to an independent SHA-256-cached `build/segments/beat_XX.mp4`, editing one beat's caption or shader re-renders **only that 3–5s beat** and re-stitches the full master in FFmpeg NVENC in **`< 3 seconds`**.

---

## 5. Fail-Closed Error Surfacing (Why Failure Can Never Masquerade as Success)

1. **No Implicit Success:** The CLI returns exit code `0` **if and only if** `dist/receipt.json` exists, its `input_scene_sha256` matches `film.scene.json`, its `output_video_sha256` matches `dist/<slug>.mp4`, and `receipt["verdict"] == "PASS"`.
2. **Subprocess & CDP Fail-Fast:**
   - Any non-zero exit code from `sculta`, `jolteon`, `effectcraft-cli`, `manimgx`, `vph-pipe`, or `ffmpeg` aborts the pipeline immediately and writes `verdict: "FAIL"` with the exact command, exit code, and `stderr` into `build/receipt.json`.
   - `vph-pipe.exe` intercepts `Runtime.consoleAPICalled(error)`, `Runtime.exceptionThrown`, `gl.getError() != 0`, and unlinked WebGL programs (`badPrograms > 0`), failing closed on Frame 0 instead of recording blank canvases.
3. **Quarantine-on-Fail:** Any rendered MP4 that fails Stage 8 QA stays in `build/failed/` and is never copied to `dist/` or `Final_Masters\`.
4. **Monotonic Two-Failure Circuit Breaker:** If two consecutive automated repair attempts fail (even with different error tags), execution halts and surfaces both exact errors to the developer.

---

## 6. Automatic Quality Scoring (`0–100` Composite + Hard Boolean Gates)

A render must pass **all 6 hard boolean gates** (`PASS/FAIL`); only passing renders receive a `0–100` craft score:

### Hard Boolean Gates (Any Fail → `verdict = "FAIL"`)
1. **Container & Stream Gate (`ffprobe`):** `width == 1920`, `height == 1080`, `r_frame_rate == "24/1"`, `pix_fmt == "yuv420p"` (rejects `yuvj420p`), `nb_frames == exact total_frames` (rejects `+1` fencepost), audio `codec_name == "aac"`, `sample_rate == "48000"`, `channels == 2`, `|video_dur - audio_dur| <= 0.08s`.
2. **Exposure & Integrity Gate (Full-Frame OpenCV/RGB Scan):** `0` black frames (`mean_luma < 8.0`), `0` blown frames (`mean_luma > 220.0`), `0` NaN/corrupt decode frames.
3. **Motion & Freeze Gate:** `0` freeze spans (`frame-to-frame MAE < 1.2` lasting `>= 0.5s` outside declared `silence_windows`), overall `static_frames_pct < 20%`.
4. **Audio Mastering Gate (`ffmpeg ebur128` + FFT):** Integrated loudness in `[-15.0, -13.0] LUFS`, True Peak `<= -1.0 dBFS`, pure-sine tone `>= 500 Hz` lasting `>= 0.15s` == `False`.
5. **Safezone & Readability Gate:** `0` text bounding boxes outside `[96..1824, 36..1015]`, `0` empty HUD boxes, all caption holds `>= max(1.8s, chars/15 + 1.5s)`, `<= 8` simultaneous OCR fragments.
6. **Visual Contact-Sheet + Semantic Gate (`mirage_qa.exe` + Agent Multimodal Read):** 12-frame equidistant contact sheet generated (`dist/contact_sheet.png`), scanned by `mirage_qa.exe` (`libcactus.dll` anomaly/bbox check), and opened by the agent via `read_file` before reporting completion.

### Numeric Quality Score (`0–100` Across 5 Equal 20-Point Pillars)
- **P1 Technical & Bitstream Purity (`20 pts`):** Exact frame cadence, BT.709 `yuv420p`, `42+ dB` pipe fidelity, banding index (`flat_adjacent_px_pct < 35%` on shaded gradients).
- **P2 Audio-Visual Beat Lock (`20 pts`):** Mean millisecond offset between visual cuts/accents and `Librosa` `onset_strength` peaks (`0 ms` = 20 pts; `>120 ms` = 0 pts).
- **P3 Lighting, AgX Dynamic Range & Contrast (`20 pts`):** Luma spread `std in [38, 72]`, WCAG `>= 4.5:1` caption contrast, non-void background (`dark_sky` lifted to slate).
- **P4 Camera & Motion Craft (`20 pts`):** Variety of `C¹`-continuous camera moves (`>= 4` moves/60s), subject screen occupancy (`30%–65%` height).
- **P5 Semantic Grounding (`20 pts`):** Mirage VLM object recognition confidence on required topic entities (`0` drift/uncanny tags).

---

## 7. Smallest Working Day-1 MVP (`<= 450` Lines of Python + Existing Binaries)

We can build and end-to-end test the complete working core in **one day** using **4 focused files** (reusing our already-compiled `vph-pipe.exe`, `sculta.exe`, `jolteon.exe`, `manimgx.exe`, `mirage_qa.exe`, `ffmpeg.exe`, and `shaders/cinema_shader_pack.js`):

1. `core/schema.py` (`~90 LOC`): Validates `film.scene.json` + checks the 5 cinematic grammar rules (reading hold, safezones, frame counts, tool health).
2. `core/audio_spine.py` (`~90 LOC`): Synthesizes/loads narration + CC0 foley, extracts `Librosa` 24fps `audio_cues.json`, and masters `48 kHz` `-14 LUFS` WAV (`loudnorm,aresample=48000`).
3. `core/render_router.py` (`~160 LOC`): Routes each beat across Tier 0 (`FFmpeg NVENC`), Tier 1 (`ManimGX` raw RGBA `FrameSink`), Tier 2 (`vph-pipe.exe` + `cinema_shader_pack.js`), and Tier 3 (`Sculta` + `Jolteon` Vulkan), caches `beat_XX.mp4` by SHA-256, and stitches `dist/<slug>.mp4`.
4. `core/self_check.py` (`~110 LOC`): Runs the 6 hard boolean gates (`ffprobe`, luma/freeze/banding scan, EBU R128 check, `mirage_qa.exe`, and 12-tile `contact_sheet.png` builder) and writes `dist/receipt.json`.

**Day-1 Acceptance Test:** Run one command (`python -m hybrid_engine build examples/gravity_30s.scene.json`) that produces a `4-frame` preview sheet in `< 6s`, renders a `10s` (`240f`) multi-tier clip (Jolteon 3D + AgX/grain WebGL shader + transparent ManimGX equation + Librosa beat-synced `-14 LUFS` audio) in `< 90s`, and passes all 6 automated checks in `receipt.json`.
