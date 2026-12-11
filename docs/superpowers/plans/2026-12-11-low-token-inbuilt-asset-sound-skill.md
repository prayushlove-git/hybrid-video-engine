# Low-Token Inbuilt Asset, Sound & One-Shot Benchmark Skill Plan

> **For agentic workers:** Planning-only deliverable prepared with `superpowers:brainstorming`, `superpowers:writing-plans`, `superpowers:writing-skills`, **Graphify**, **Context7**, **Zword**, and **SFX-Vault** inspection. Do NOT scaffold `kit/` runtime files until Prayush explicitly approves execution.

**Goal:** Cut per-video token burn by ~80–90% and achieve first-shot benchmark renders on 4 GB VRAM hardware by replacing ad-hoc 500-line code generation with an inbuilt compressed asset/shader/SFX/HUD kit (`kit/`), declarative `scene.json` recipes, and a single <=90-line TDD-verified master skill (`skills/hybrid-prefab-director/SKILL.md`).

**Architecture:** Extract repeating Three.js/GLSL/ManimGX/audio patterns from `examples/massive_citadel_v2` and `examples/massive_citadel_swarm` into cached parameterized modules under `kit/` (compressed `.glb` + 24-slice sprite stacks via `sculta`/`hullyeah`/`Meshopt`, `BatchedMesh`/`InstancedMesh` WebGL2 loaders, safezone-clamped `ManimGX` HUD components, and `sfx-vault` + `Tone.Offline` + `audio_spine.py` audio presets), routed by a single Complexity-to-Engine Matrix (`Tier 0..3`).

**Tech Stack:** `sculta 0.4.6`, `caulker 0.2.0`, `bonedry 0.2.0`, `clipen 0.6.0`, `hullyeah 0.4.0`, `jolteon 0.1.0`, `vph-pipe 0.1.0`, `ManimGX 0.1.1`, `Three.js` (`InstancedMesh` / `BatchedMesh` / `MeshoptDecoder` / `KTX2Loader`), `shaders/cinema_shader_pack.js`, `sfx-vault` MCP (500 SFX variants), `Tone.Offline` / `librosa 0.11.0`, `FFmpeg 9.0.1` (`h264_nvenc`).

---

## 1. Evidence Audit: Why Tokens Are Currently Wasted

1. **Graphify (`C:/AI_Video_Engine/graphify-out/graph.json`: 13,988 nodes, 31,268 edges, 781 communities) + `audit/SKILLS_FORENSIC_REPORT.md`:**
   - **Instruction & Duplicate Bloat:** 388+ `SKILL.md` files on disk, 86 active prompt skills, 21 duplicate paths (`data-agent-kit-plugin`), and 5 competing director skills (`master-director-skill`, `cinematic-directors`, `wolverine-director`, `art-of-composition`, `video-studio-director`) inject narrative adjectives without supplying reusable prefabs.
   - **No Shared Prefab Layer:** Every new video re-generates 500–650 lines of sky, terrain, water, camera curves, instanced geometry, ManimGX text coordinates, and sine-wave audio from scratch (~8K–15K output tokens + clipping retries).
   - **Existing Assets Disconnected:** `C:\AI_Video_Engine` has `media_vault.py`, `story_rag.db`, `remotion_studio` (`palette-assets.ts`, `shaders.ts`), and `benchmark-tier-one` (`config/positive_benchmarks.json`), while `sfx-vault` MCP already serves **500 royalty-free SFX variants across 10 categories**—yet none are wired into `c:\Users\lite\Downloads\something new\core\`.
2. **Context7 Research (`/mrdoob/three.js`, `/tonejs/tonejs.github.io`, `/websites/rs_wgpu_wgpu`):**
   - `THREE.BatchedMesh` renders heterogeneous prefab `.glb` geometries in **1 WebGL draw call** (`WEBGL_multi_draw`) with `perObjectFrustumCulled` + radix depth sorting; `MeshoptDecoder` (`gltfpack -cc -tc`) + `hullyeah --quantize` shrink geometry packs to small binary footprints so full worlds stay tiny (just like 1 GB games).
   - `Tone.Offline(cb, duration, ch, sr)` renders synthesized risers/ambients faster than real time into PCM buffers, pairing with `sfx-vault` (`sfx_generate_wav`) + `core/audio_spine.py` (`loudnorm=I=-14.0,aresample=48000`).
   - `wgpu` (`copy_texture_to_buffer` + `draw_indexed`) lets Rust/ManimGX render instanced geometry & overlays offscreen without browser overhead when DOM/HTML is unnecessary.
3. **Zword Binary Inspection (`C:\Users\lite\AppData\Local\zword\samples`):**
   - `zword` is healthy and indexed `agy.exe` (246.6 MB) and `hostname.exe` (40 KB), but its sandboxed import root prevents reading `C:\AI_Video_Engine\tools\rust_3d\bin\*.exe` (`sculta.exe`, `vph-pipe.exe`, `jolteon.exe`, etc.) in place.
   - Staging tool binaries inside `samples/` (only if needed for security/CLI verification) enables Zword symbol/string audits on third-party binaries before promoting them into verified core skills.

---

## 2. Target Inbuilt Library & Skill Architecture (`c:\Users\lite\Downloads\something new`)

```text
something new/
├── kit/
│   ├── assets/
│   │   ├── catalog.json          # Inbuilt registry: IDs, poly counts, bounds, licenses, SHA-256
│   │   ├── arch_citadel/         # Quantized .glb + .sculta + .caulk + 24-slice sprite strips
│   │   ├── creatures/            # Verlet 2-circle climber + crawler rig + tentacle solver
│   │   └── environments/         # Terrain/gorge/interior room modules with verified doorways
│   ├── webgl/
│   │   ├── prefab_stage.js       # Reusable Three.js scene bootstrap + BatchedMesh/InstancedMesh
│   │   ├── biome_shaders.js      # Parameterized sky, water, rock, volumetric cones + cinema_shader_pack
│   │   └── swarm_physics.js      # Deterministic seeded crawler + Verlet tentacle climber runtime
│   ├── hud/
│   │   └── safezone_huds.py      # Pre-calibrated ManimGX templates (max_width=5.8 clamp, 0 edge clips)
│   ├── sound/
│   │   ├── sound_bank.py         # Preset mixer: sfx-vault MCP cache + procedural foley -> audio_spine.py
│   │   └── presets.json          # Named beds ("siege_dark", "science_clean", "arcade_pulse")
│   ├── recipes/
│   │   ├── explainer_diagram.recipe.json   # Tier 1 (<150 tokens to customize)
│   │   ├── citadel_swarm.recipe.json       # Tier 2 (<250 tokens: 1,500+ swarm + sprite stack)
│   │   └── walkable_world.recipe.json      # Tier 3 (Caulker doorways + Jolteon + interactive HTML)
│   └── scene_builder.py          # Compiles tiny recipe JSON -> cached build via core/cache.py + self_check.py
└── skills/
    └── hybrid-prefab-director/
        └── SKILL.md              # <= 90 lines: Complexity Matrix + Kit Index + 1-shot QA Gate
```

---

## 3. Complexity-to-Code Budget Matrix (Built Into `SKILL.md`)

| User Request Class | Tier & Tools | LLM Writes | Expected Wall Time (RTX 2050) | Automatic Benchmark Gate |
|---|---|---|---|---|
| **Explainer / Math / Chart** | Tier 0–1 (`ManimGX` + `clipen` + `sfx-vault`) | 15–25 line `recipe.json` | 2s proxy / 8s 1080p | `safezone_huds.py` auto-fit + `self_check` `PASS` |
| **Massive Stylized 3D / Swarm / Shaders** | Tier 2 (`kit/webgl` + `InstancedMesh`/`BatchedMesh` + `vph-pipe` + `cinema_shader_pack`) | 30–60 line `recipe.json` (`kit` IDs + camera waypoints) | ~20–150s proxy / ~3m 1080p | `render_win` WebGL + `proxy` contact-sheet check before 1080p |
| **Walkable Interiors / CAD / PBR / Rigs** | Tier 3 (`caulker` reach/leak gate + `sculta` + `bonedry` + `jolteon` Vulkan + `core/exr_deep.py`) | 40–70 line `.sculta`/`.caulk` delta + `recipe.json` | <1s mesh build + 3.8 FPS GPU | `caulker verify-map --reach` + `jolteon` 6-view turnsheet |
| **Dual Mode: Playable World + 24fps Film** | Tier 2/3 hybrid (`kit/webgl` standalone `.html` + `window.renderAt(t)` export) | World manifest saved ONCE; infinite camera shots via JSON | Instant interactive browser / 3m render | Same `.glb` + `Meshopt` bundle serves both game and video |

---

## 4. Implementation Tasks (Bite-Sized Execution Roadmap After Approval)

### Task 1: Asset Catalog & Compressed Prefab Pack (`kit/assets/`)
- **Files:** `kit/assets/catalog.json`, `kit/assets/arch_citadel/`, `kit/assets/creatures/`
- **Work:** Quantize existing `massive_citadel.glb` and `gargoyle.glb` (`hullyeah.exe eval --quantize`), relocate `gargoyle_stack.png` (24x64x64 sprite sheet) into `kit/assets/`, and add a `caulker` interior doorway module (`walkable_hall.caulk`) verified with `leaks == 0` and `reachable`.
- **Test (`tests/test_kit_assets.py`):** Assert every entry in `catalog.json` resolves on disk, passes `sculta/hullyeah inspect --json`, and has valid bounds metadata.

### Task 2: Composable WebGL2 Prefab Runtime & Safezone ManimGX HUDs (`kit/webgl/`, `kit/hud/`)
- **Files:** `kit/webgl/prefab_stage.js`, `kit/webgl/biome_shaders.js`, `kit/webgl/swarm_physics.js`, `kit/hud/safezone_huds.py`
- **Work:** Extract verified `massive_citadel_swarm/web/index.html` terrain/water/sky/Verlet/InstancedMesh logic into parameterized modules supporting `BatchedMesh` + `MeshoptDecoder`; clamp ManimGX formula/footer templates (`x >= -6.2`, dark pill backing) so zero edge clipping occurs.
- **Test:** `node --test` determinism check (`frame(t)` invariance) + 4-frame `vph-pipe --stills` (`glErr=0`) + 12-frame ManimGX RGBA safezone border-pixel assertion (`border_nonempty == 0`).

### Task 3: Built-In Sound Rack (`kit/sound/`)
- **Files:** `kit/sound/sound_bank.py`, `kit/sound/presets.json`
- **Work:** Build local WAV cache populated cleanly via `sfx-vault` (`sfx_generate_wav`) mapped to cinematic roles (`sub_drop`, `riser`, `foley_step`, `ui_pop`, `whoosh`) + procedural ambient bed synthesis fed through `core/audio_spine.py` (`48000 Hz`, `-14.0 LUFS`, `>= 500 Hz` sine guard).
- **Test:** Assert offline preset mix produces valid `48 kHz` stereo `.m4a` with target LUFS `-14.0 +- 1.5` and zero missing cached WAVs.

### Task 4: Declarative Recipe Compiler & One-Shot Benchmarker (`kit/scene_builder.py`, `kit/recipes/`)
- **Files:** `kit/scene_builder.py`, `kit/recipes/*.recipe.json`
- **Work:** Compile compact JSON recipes (asset IDs, biome preset, HUD lines, audio preset, camera curve) via `core/cache.py` into `proxy` (`540p`) -> automatic edge-clip/black-frame/luma check -> `final` (`1080p`), appending verified results + draw-call metrics to `kit/benchmarks.jsonl` (only on `verdict == "PASS"`).
- **Test:** Run minimal 2-second recipe compile end-to-end (`<= 250` bytes input recipe -> `verdict == "PASS"`).

### Task 5: TDD-Tested Master Skill (`skills/hybrid-prefab-director/SKILL.md`)
- **Files:** `skills/hybrid-prefab-director/SKILL.md`
- **Work (per `superpowers:writing-skills`):**
  1. Run baseline pressure test (subagent builds a 3s swarm/castle scene *without* the new skill) and measure token output + defects.
  2. Write `SKILL.md` (`<= 90` lines: Complexity Matrix + Kit Lookup + Mandatory Proxy-First Gate).
  3. Re-run same prompt *with* `SKILL.md` and verify >=70% output token reduction + 0 structural/clipping defects + instant `PASS` receipt.

### Review Focus (Edge Cases Built Into Plan Tests)
1. **Unbounded text overflow in ManimGX HUDs:** Enforce automatic `width <= 5.8` downscaling so long equations never clip `-7.11` frame edges.
2. **Cache poisoning from failed edits:** Only call `cache.record` and `benchmarks.jsonl` append after `self_check.verify_video == "PASS"`.
3. **Silent SFX-Vault cache misses offline:** `sound_bank.py` pre-caches core WAV stems locally inside `kit/sound/wavs/` with `audio_spine.py` fallback when offline.
4. **Concurrent GPU lock violation (`RTX 2050 4 GB`):** Enforce sequential execution (`manimgx` -> `vph-pipe` -> `ffmpeg`) with `adaptive_tuner` VRAM check (`>= 2600 MiB`).
5. **Skill instruction bloat regression:** CI assertion failing if `skills/hybrid-prefab-director/SKILL.md` exceeds 95 lines or re-pastes implementation code.
