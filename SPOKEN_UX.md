# SPOKEN_UX.md — Phase D Spoken Interface & Zero-Budget Developer Guide

Design principle: **Simple on the surface, deterministic underneath.** The developer speaks plain intent; the agent compiles speech into `film.scene.json` patches, renders a `4–8s` visual preview first, and never regenerates unchanged beats.

---

## 1. Spoken Intent Vocabulary (7 Core Intents)

Every utterance maps to one (or an ordered sequence) of seven atomic operations on `film.scene.json`:

| Intent | Example Spoken Phrases | Exact Mutation on `film.scene.json` & Pipeline Action |
|---|---|---|
| **`create`** | *"Make a 30-second explainer on how gravity bends light, dark cinematic look, slow camera."* | Generates `film.scene.json` (`duration_sec=30`, `style_id="dark-documentary"`, `camera.pace="slow"`), synthesizes audio cues, and renders the **6-beat preview contact sheet** (`4–8s`). |
| **`change_look`** | *"Make it warmer with heavier film grain"*, *"Switch to blueprint engineering style."* | Updates `look.style_id` / `look.shader_pass` (`exposure`, `halation`, `grain_strength`, `palette_oklch`). Re-runs only Stage 6 WebGL2 shader pass + preview sheet (`< 5s`). |
| **`change_pace`** | *"Slow down the opening shot"*, *"Cut faster on the drum beats."* | Adjusts `beats[i].frame_end`, `camera.move` velocity, or snaps cut boundaries to `audio_cues.json` `beat_frames`. Re-renders only affected beats. |
| **`add_text`** | *"Show Einstein's deflection formula in the second shot"*, *"Change the title to Bent Starlight."* | Inserts/updates a `manimgx_rgba` equation layer or `caption` entry; validates reading-hold rule (`>= max(1.8s, chars/15 + 1.5s)`) and `<= 42`-char line cap automatically. |
| **`add_music`** | *"Add a low pulsing synth at 84 BPM and duck it under the voice."* | Sets `audio.music` (`bpm`, `source`, `duck_db=-12.0`), re-extracts `Librosa` 24fps cues, and remuxes `master_48k.wav` (`-14 LUFS`, `48 kHz`) in **`< 3s`** (zero 3D re-render unless beat-snap is requested). |
| **`export`** | *"Looks good—render the final 1080p video"*, *"Export vertical 9:16 too."* | Renders all cached/dirty beat segments, runs FFmpeg NVENC master stitch, executes all 6 Stage-8 QA gates (`ffprobe` + pixel scan + `mirage_qa.exe`), and delivers `dist/<slug>.mp4` + `.srt`. |
| **`undo`** | *"Undo that"*, *"Go back two steps before the blueprint change."* | Restores `.history/rev_<N-1>.scene.json` (each edit snapshots `film.scene.json` before mutating) and relinks existing SHA-256-cached `beat_XX.mp4` segments in **`< 1 second`**. |

---

## 2. The One-Question Rule & Sensible Defaults

### When to Proceed Immediately (0 Questions)
If the user specifies a **topic** (e.g., *"how gravity bends light"*), the agent **never interrogates them** about frame rate, resolution, codecs, shaders, or engines. Missing parameters resolve to verified defaults:

| Omitted Parameter | Sensible Default | Why |
|---|---|---|
| Duration | `30 seconds` (`6` beats × `5s`) | Fast to preview (`~6s`) and render (`~60–90s` on RTX 2050) while telling a complete setup → turn → payoff arc. |
| Format & Frame Rate | `1920x1080` (`16:9`) @ `24 fps` | Cinema standard; matches all safezone and `h264_nvenc` locks. |
| Visual Look | `dark-documentary` (`#090E1A` slate + AgX + `0.022` triangular grain) | Eliminates `#000000` void and 8-bit banding; high contrast for equations and 3D metals. |
| Camera Pace | `C¹` smooth orbit/push (`4` distinct moves per `60s`) | Prevents dead-static slides and jarring linear lerps. |
| Audio & Captions | US English voiceover + burned-in bottom captions + `-14.0 LUFS` `48 kHz` AAC + `.srt` | Immediately watchable with or without sound. |

### When to Ask (At Most ONE Question, Single Sentence)
Ask **one single-sentence plain-language question** before rendering **only** when:
1. **A user-named asset cannot be found** (*"You mentioned overlaying your logo—which image file should I use, or should I use a clean text title instead?"*), **or**
2. **Two instructions directly conflict** (*"You asked for a 10-second clip with five detailed equations, which won't stay on screen long enough to read—should I make it 25 seconds or keep only the main two equations?"*), **or**
3. **A requested tool is `BROKEN` locally** (*"Blender isn't installed on this machine—should I render the 3D cutaway locally in our Rust Vulkan renderer (`Jolteon`) instead?"*).

Never stack sub-questions or menus of technical options. If the user replies *"you pick"* or *"go ahead"*, take the recommended default and record it in the summary.

---

## 3. What the User Always Sees (Every Turn)

Every agent response after an action displays the exact same 3-part card—nothing hidden, no walls of logs:

1. **The Visual Preview:**
   - During creation/editing: the freshly rendered **`preview_sheet.png`** (one 1080p keyframe per beat, tiled cleanly with timestamps).
   - After `export`: the playable **`dist/<slug>.mp4`** link plus its 12-frame **`dist/contact_sheet.png`**.
2. **Plain-Language Summary (Max 3 Lines):**
   - What was built or changed in plain English (*"Built a 6-shot, 30-second explainer: curved 3D spacetime grid in Jolteon Vulkan, Einstein's deflection formula overlaid via ManimGX, graded with AgX film grain and synced to an 84 BPM pulse at -14 LUFS."*).
   - Verified numbers from `receipt.json` (*"Verified: 1920×1080 @ 24 fps, 720 frames, 0 black/frozen frames, rendered in 74s."* — or the exact error if a check failed).
3. **One-Step Undo Footer:**
   - Single line: `Revision #04 saved · Say "undo" to revert to Revision #03 (<1s).`

---

## 4. One-Page Getting-Started Guide ($0 Budget, Zero Paid Tools)

### Prerequisites (100% Free & Local)
You do not need Adobe After Effects, paid cloud render farms, or paid TTS subscriptions. On Windows 11 (8–16 GB RAM, any DirectX 12 / Vulkan GPU with `>= 4 GB` VRAM):

1. **Install Free System Runtimes:**
   ```powershell
   winget install Gyan.FFmpeg.Essentials OpenJS.NodeJS.LTS Python.Python.3.11 Rustlang.Rustup Google.Chrome
   ```
2. **Clone & Set Up the Free Local Python / Audio / Math Stack:**
   ```powershell
   git clone https://github.com/<org>/hybrid-video-engine.git
   cd hybrid-video-engine
   python -m venv .venv
   .\.venv\Scripts\pip install numpy scipy librosa soundfile faster-whisper opencv-python-headless pillow pytest
   # Optional free offline neural English voice (Kokoro ONNX, $0 API cost, Apache-2.0):
   .\.venv\Scripts\pip install kokoro-onnx
   ```
3. **Verify Your Machine with `doctor` (`10 seconds`):**
   ```powershell
   .\.venv\Scripts\python -m hybrid_engine doctor
   ```
   You will see `VERIFIED`, `PARTIAL`, or `BROKEN` next to every detected renderer (`FFmpeg`, `Chrome/WebGL2`, `ManimGX`, `Sculta`, `Jolteon`). Any missing optional tool (such as `Blender`) is automatically routed around.

### Make Your First Video in 3 Commands (or 3 Spoken Sentences)

1. **Draft & Preview (`~6 seconds`, $0):**
   ```powershell
   .\.venv\Scripts\python -m hybrid_engine preview "Make a 20-second dark cinematic explainer on how a lens focuses light, with the thin-lens equation."
   ```
   Open `projects/lens-focus-20s/build/preview_sheet.png` to inspect all 4 beat keyframes.

2. **Tweak Anything in Plain Words (`~4 seconds`):**
   ```powershell
   .\.venv\Scripts\python -m hybrid_engine edit projects/lens-focus-20s "Add warmer highlight glow and slow down the final camera pull-back."
   ```
   Changed your mind? Run `python -m hybrid_engine undo projects/lens-focus-20s`.

3. **Render & Self-Verify Final 1080p MP4 (`~45 seconds`):**
   ```powershell
   .\.venv\Scripts\python -m hybrid_engine export projects/lens-focus-20s
   ```
   Your verified video (`dist/lens-focus-20s.mp4`), subtitle file (`dist/lens-focus-20s.subtitles_en.srt`), 12-frame proof sheet (`dist/contact_sheet.png`), and QA receipt (`dist/receipt.json`) are ready. If any frame is black, frozen, out-of-sync, or wrong-rate, `export` exits non-zero and tells you the exact beat and reason instead of handing you a broken file.
