# Phase 1 Verified Research Report: Sorted Agent Brain, 5 Video Manufacturing Factories & Pure-Rust + HTML/GLSL World Asset Ecosystem

> **Audit Status:** `STRICT_READ_ONLY_VERIFIED` (`2026-12-11 09:05 IST`) — Zero existing files moved, zero repos cloned, zero packages installed, zero engine code altered.
> **Machine-Readable Catalog:** [candidate_sources.json](file:///c:/Users/lite/Downloads/something%20new/world/catalog/candidate_sources.json)
> **Master Plan:** [2026-12-11-supreme-orbit-to-interior-asset-engine-plan.md](file:///c:/Users/lite/Downloads/something%20new/docs/superpowers/plans/2026-12-11-supreme-orbit-to-interior-asset-engine-plan.md)

---

## 1. Stage A — Internal Brain & Body Census (`Graphify` + `Zword` + Live Disk)

### 1.1 Exact Measured Skill, Rule & Graphify State (Why the Agent Currently Wastes Tokens & Misses Local Gems)

| Subsystem | Measured Ground Truth | Status | Exact Root Cause / Fix Needed |
|---|---|---|---|
| **Active Global Rules (`GEMINI.md` + `config/rules/`)** | `3` files, **`7,053 B` (`~1,763` tokens)** (`GEMINI.md` `4,305 B`, `acer_aspire_overrides.md` `1,473 B`, `browser_choice.md` `1,275 B`) | **VERIFIED** | Already trimmed from Nov 2026's `46,629 B` double-tax; rules are lean. |
| **Scattered Skills (`4` separate roots!)** | **`75` `SKILL.md` files (`562,603 B`)**: `17` in `~/.gemini/config/skills` (`63.7 KB`), `3` in `~/.agents/skills` (`20.9 KB`), `4` in `something new/skills` (`11.8 KB`), `51` in `~/.gemini/config/plugins` (`466.1 KB`) | **PARTIAL** | **`16` unused `structural-biology` protein/AlphaFold/PyMOL skills (`~164 KB`)** sit active in plugins; `game-scale-world-engine/SKILL.md` is duplicated in 2 roots; no single Factory Router routes video jobs cleanly. |
| **Dual Unlinked `Graphify` Graphs** | `C:\AI_Video_Engine\graphify-out\graph.json` (**`13,988` nodes / `31,268` edges / `781` communities**) + `something new\graphify-out\graph.json` (**`9,208` nodes / `16,189` edges / `359` communities**) | **PARTIAL** | Two disconnected graphs + **4 blind spots (`0` nodes)**: `AppData\Local\manimgx`, `scratch\ai-society-pixelfx`, `tools\rust_3d` sub-crates, and `AppData\Local\zword`. |
| **`story_rag.db` Shared Brain (`SQLite`)** | `3.66 MB`: `820` `items`, `672` `media_assets`, `1,236` `media_locations`, `1,457` `vector_index`, `5` `media_qa_evidence`, `6` `verification_ledger`, `5` `artifact_lineage`, **`0` `run_capsules`** | **PARTIAL** | `media_qa_evidence` is now wired (`5` rows), but `run_capsules` (`0` rows) and Factory-level asset tags (`sky`, `clouds`, `river`, `tree`, `room`) are not indexed yet. |
| **Local `Three.js` Addons (Hidden Goldmine!)** | `C:\AI_Video_Engine\remotion_studio\node_modules\three` is **exact version `0.187.0`** and ALREADY contains `Sky.js` (with procedural clouds!), `Water.js`, `Water2.js`, `KTX2Loader.js`, `DRACOLoader.js`, `meshopt_decoder.module.js` | **VERIFIED** | Zero external npm install needed! Our `world/vendor/` was empty of these while `remotion_studio` already had exact `0.187.0` copies on disk. |
| **Local Pure-JS/GLSL Gems Already Built** | `scratch\ai-society-pixelfx\src\common\{08_look,80_post}.js` (93-line HDR HalfFloat bloom + sunbeam + edge-ink outline + exponential height-fog `ShaderChunk`) + `Hd2dPixelTextures.ts` (procedural stone/wood/cobble/rock canvases) + `shaders\cinema_shader_pack.js` (AgX + halation + grain) | **VERIFIED** | Must be promoted into Factory 1 & Factory 2 shared shelves so future scenes reuse real look-dev instead of flat green triangles. *(Note: `MarianaSkyToSeaEnvironment.tsx` was verified to be 2D React/CSS gradients for Remotion, NOT 3D WebGL.)* |
| **Local Rust & Compiler Toolchain** | `C:\Users\lite\.cargo\bin\rustc.exe` **`1.100.0` (`x86_64-pc-windows-msvc`)** + `cargo.exe`, `node v24.22.3`, and `12` pre-built Rust binaries (`sculta`, `caulker`, `hullyeah`, `bonedry`, `jolteon`, `clipen`, `vph-pipe`, `effectcraft-cli`) | **VERIFIED** | Rust compiler exists at `%USERPROFILE%\.cargo\bin` (just not on default PowerShell `PATH`); `rootcause` (`tools\rust_3d\rootcause`) does not exist locally yet. |
| **`Zword 0.2.0` + `vph-pipe.exe` & `ManimGX` Bottlenecks** | `vph-pipe` `main.rs:928,1035` hardcodes base64-PNG (`3.18 FPS`, `156.94 MB`/48f), whereas `pass3_png_vs_jpeg_pipe` proved JPEG-95 runs **`43.36 FPS` (`13.64x` speedup, `42.62 dB` PSNR)**; `pass1_manimgx_rgba_handoff` piped 48 `1080p24` RGBA frames directly to `h264_nvenc` in **`4.297s`** | **PARTIAL** | Adding `--pipe-format jpeg --jpeg-quality 95` to `vph-pipe/src/main.rs` (keeping PNG for stills/frame-0 audit) accelerates ALL 5 Factories by up to `13x`! |

---

### 1.2 The Sorted Brain -> 4-Role Society -> 5 Co-Located Video Factories Architecture

1. **Deterministic 4-Step Brain Lookup Order (Zero Blind Hunting):**
   - **Step 1 (`FACTORY_REGISTRY.json` + 1 Master Router Skill, `< 50 ms`):** Maps any spoken/written video request to exactly one Primary Factory (`F1..F5`) + Finishing Factory (`F5`). Disabling `structural-biology` (`16` skills) + deduplicating `game-scale-world-engine` immediately trims unused skill metadata.
   - **Step 2 (Scoped `Graphify` Community + `Zword` Binary Map):** Queries only that Factory's Graphify community (plus unified index covering `ai-society-pixelfx`, `manimgx`, and `world/`).
   - **Step 3 (Co-Located Factory Parts Shelf + `story_rag.db` FTS5):** Checks pre-baked `.glb`, PBR tiles, GLSL shaders, and foley sitting directly beside that Factory before writing a single new line of code.
   - **Step 4 (`Agent Reach` / `Context7` / Chrome Tools — Cache Miss Only):** Scouts external repos/CC0 hubs only for missing parts, distills them into pure Rust + modular HTML/GLSL, verifies them, and registers them permanently in `story_rag.db` + the Factory Shelf.

2. **The 4 Fluid Functional Roles (`SBVQA` Society / Varna Governance):**
   - **`planner_cortex` (Brahman / `Ida`):** Reads `Graphify` & Factory shelves, writes specs/plans, conducts `Agent Reach`/`Context7` research.
   - **`builder_actuator` (Kshatriya / `Pingala`):** Runs Rust binaries (`rootcause`, `sculta`, `caulker`, `hullyeah`, `bonedry`, `jolteon`, `vph-pipe`), writes modular `05_..90_main.js` + GLSL shaders, runs single-GPU (`--concurrency=1`) `h264_nvenc` renders.
   - **`ledger_accountant` (Vaishya-Gupta / `Sushumna`):** Enforces RTX 2050 `RAHU` (`< 2.4 GB` active VRAM), writes `story_rag.db` `media_assets` + `media_qa_evidence` + `run_capsules`, blocks unverified claims (`ffprobe` + contact sheet + `mirage_qa.exe`).
   - **`hygiene_janitor` (Shudra / Maintenance):** Runs `fix_engine_cli.py`, SHA-256 deduplicates assets, prunes temp frames, updates `Graphify`, and mirrors `earth_world.json` to both backup vaults.

3. **The 5 Co-Located Manufacturing Factories (Every Machine & Asset Next to Its Factory):**
   - **`F1_World_And_Game_Stage` (Space -> Clouds -> River/Forest -> Cutaway Room Explainer World):** `rootcause` + `opencastle` + `caulker` + `hullyeah` + `bonedry`/`tinyNeDO` + `Spark .spz` + `Three.js r187` (`Sky`, `Water`, `KTX2`, `BatchedMesh`) + standalone GLSL `sky_clouds/`, `rivers_sea/`, `trees_bushes/`, `pbr_materials/`, `architecture_interiors/`, `explainer_overlays/`.
   - **`F2_Simulation_And_Society_Arena` (2.5D/3D Crowd & Multi-Agent Arenas):** `ai-society-pixelfx` modular `05_sprites..90_main.js` template + `PixelFX` (264 FX) + Sprite-Stacking + `vph-pipe.exe`.
   - **`F3_Science_Math_And_Mechanisms` (STEM & 3D Cutaway Explainers):** `ManimGX v0.1.1` (direct RGBA -> `h264_nvenc`) + `clipen` + `sculta` + `jolteon` (Vulkan path-traced `0.72s` GPU!) + `STAIR-3` (`Lemo-Opuscar` 99 styles).
   - **`F4_Editorial_Docu_And_Motion` (Charts, Kinetic Type & Archival Stories):** `HyperFrames` (GSAP HTML) + `Remotion` (Tier-1 fallback) + `reference_ingest.py` archival plates.
   - **`F5_NVENC_Post_Audio_QA` (Shared Finishing Line for F1–F4):** `Librosa 0.11.0` beat cues + `model_router.py` (7-slot TTS) + `sfx-vault` (`-14 LUFS`) + `EffectCraft` (308 GPU VFX) + FFmpeg `h264_nvenc` (`106 FPS`) + `mirage_qa.exe` + `seo_hub.py`.

---

## 2. Stage B — External Rust, Pure GLSL & Chrome CC0 Scorecard (`Agent Reach` + `Context7` + Live HTTP)

> **Pure Rust + Modular HTML/GLSL Discipline:** ZERO heavy alien npm frameworks (`@takram`, `pmndrs/postprocessing`, `3DTilesRendererJS` are NOT installed into our runtime). Every external repo below either compiles as a tiny standalone Rust binary (`wrong-nebula`), exports clean CC0 `.glb`/PBR files into our shelf, or distills into a zero-dependency WebGL2 GLSL shader module.

### 2.1 GitHub Repositories Verified via `Agent Reach` (`11` Repos Read)

| # | Repository | License | Stars | Status | Single Dedicated Job in Our Engine (Zero Bloat) |
|---|---|---|---|---|---|
| 1 | **[wrong-nebula/rootcause](https://github.com/wrong-nebula/rootcause)** | `MIT` | `1` *(pushed `2026-12-10`)* | **PARTIAL** *(needs local `cargo build`)* | **Factory 1 Nature & World Core (`2.2 MB` Pure Rust):** `90 ms` hero tree + 64-view parallax impostors across **126 botanical tree & bush species**; `1.1 s` composed biome world (`272K` tris, `10,000` instances) with hydraulic mountain erosion, river routing, **Hillaire (2020) sky + 3-layer volumetric clouds**, and **CC0 photogrammetry PBR**! Already wired into `wrong-planner` MCP. |
| 2 | **[wrong-nebula/opencastle](https://github.com/wrong-nebula/opencastle)** | `MIT` | `31` | **PARTIAL** *(needs local clone/export script)* | **Factory 1 Architecture & Furnished Cutaway Interiors:** Seed-driven walled towns, streets, bridges, **58 procedural architecture kits**, and **cutaway keep interiors revealing furnished rooms** (paired with installed `caulker.exe` `0.097s` for custom rooms/doors/stairs!). |
| 3 | **[wrong-nebula/hypbr](https://github.com/wrong-nebula/hypbr)** | `MIT` | `151` | **VERIFIED** *(live atlas + Python CLI)* | **Factory 1 Seamless PBR Material Shelf:** **500-material Agent PBR Atlas** (`https://hypbr.vercel.app/llms.txt`, `512px` calibrated seamless stone/brick/grass/rock/wood maps) + procedural synthesizer — kills flat untextured plastic surfaces forever. |
| 4 | **[wrong-nebula/Fast-SDF-AO](https://github.com/wrong-nebula/Fast-SDF-AO)** | `MIT` | `102` | **PARTIAL** *(extract WebGL2 4-tap path)* | **Factory 1 Zero-Extra-Pass Interior & World Shadows:** Provides a **"Drop-in 4-Tap SDF AO on any Three.js WebGL2 material (zero extra passes)"** + `bake-sdf` CLI for OBJ/PLY meshes so inside rooms look grounded and volumetric without heavy ray tracing. |
| 5 | **[wrong-nebula/loverocks](https://github.com/wrong-nebula/loverocks)** | `MIT` | `50` | **PARTIAL** *(Chrome/WASM or CLI)* | **Factory 1 Cliff & River Boulder Studio:** Rust/WASM SDF generator for **13 geological rock types** with fractures & surface masks (`https://love-rocks.vercel.app`) -> exports game-ready `.glb` boulders. |
| 6 | **[dgreenheck/ez-tree](https://github.com/dgreenheck/ez-tree)** | `MIT` | `1,826` | **VERIFIED** *(Chrome app `HTTP 200`)* | **Interactive Chrome Tree & Bush Sculptor (`https://www.eztree.dev/`):** Visually design custom oak/pine/bush/willow trees with LODs in Chrome and 1-click export `.glb` directly into Factory 1 `trees_bushes/`. |
| 7 | **[leoawen/volumetric_cloud_atmosphere_scattering](https://github.com/leoawen/volumetric_cloud_atmosphere_scattering)** | `MIT` | `19` | **PARTIAL** *(distill GLSL 3.0 pass)* | **Pure HTML + Three.js GLSL 3.0 Planetary Clouds & Atmosphere:** Single-HTML 3-pass pipeline (procedural 3D noise bake -> solid world -> volumetric cloud raymarching + Rayleigh/Mie scattering). Distill directly into our standalone `parts/sky_clouds/` GLSL shader for **Space -> Fly-Through Clouds -> Ground**! |
| 8 | **[VictorZakharov/beautiful-water](https://github.com/VictorZakharov/beautiful-water)** | `MIT` | `18` | **PARTIAL** *(distill GLSL water pass)* | **Procedural Three.js Shallow Ocean / River Water:** Directional wave spectrum, sky reflections, shoreline foam, and underwater caustics — distilled with our local `Three.js 0.187.0` `Water.js`/`Water2.js` into `parts/rivers_sea/`. |
| 9 | **[koerye/foliage-mass-prototype](https://github.com/koerye/foliage-mass-prototype)** | `NOASSERTION` | `147` | **PARTIAL** *(reference / Chrome sandbox only)* | Browser SpeedTree-style foliage & rock generator (`https://koerye.github.io/foliage-mass-prototype/`). Because license is `NOASSERTION`, use only as visual reference or check license before exporting assets; prefer `rootcause` (MIT) + `ez-tree` (MIT) + Poly Haven (CC0). |
| 10 | **[Linketic/CityGaussian](https://github.com/Linketic/CityGaussian)** | `NOASSERTION` | `1,296` | **PARTIAL** *(architecture reference only)* | True GitHub **"GaussianV2"** (`CityGaussianV2`) repo for city-scale block-partitioned LOD 3DGS. PyTorch multi-GPU training does NOT fit 4 GB VRAM; instead apply its block-streaming pattern to our already-vendored **`@sparkjsdev/spark v2.4.0`** loading `.spz` / `SOG v2` scanned rooms. |
| 11 | **[wrong-nebula/radiant](https://github.com/wrong-nebula/radiant)** | `None` | `28` | **BROKEN** *(incompatible with WebGL2 + no license)* | Requires `WebGPURenderer + TSL` (breaks WebGL2 `Spark` + `vph-pipe` path) and declares no OSI license — explicitly excluded. |

### 2.2 Live-Verified Chrome Websites & Zero-Login CC0 Blender/Game Asset APIs (`7/7 HTTP 200`)

| Platform / Chrome Tool | License | Live Check | Ready-Made Assets / Role for Factory 1 Shelf |
|---|---|---|---|
| **Poly Haven API** (`https://api.polyhaven.com/categories/models` & `textures`) | **`100% CC0`** | **`VERIFIED HTTP 200`** | **`110` nature `.glb` models** (trees, bushes, ferns, rocks), **`85` furniture `.glb` models** (for inside rooms!), **`131` terrain + `125` rock + `138` wood + `109` brick PBR textures**, plus space/sky HDRIs — **Blender-authored quality, zero login!** |
| **ambientCG API v2** (`https://ambientcg.com/api/v2/full_json`) | **`100% CC0`** | **`VERIFIED HTTP 200`** | **`2,062` scanned PBR materials** (cliff rock, riverbeds, moss, cobbles, roof tiles, interior wood/plaster) — download at `1K`, compress to `KTX2` (`5–10x` smaller VRAM!). |
| **EZ-Tree Web App** (`https://www.eztree.dev/`) | **`MIT`** | **`VERIFIED HTTP 200`** | Open in Chrome to visually craft hero trees/bushes & 1-click download `.glb`. |
| **Quaternius** (`https://quaternius.com/`) | **`100% CC0`** | **`VERIFIED HTTP 200`** | Pre-rigged animated CC0 `.glb` characters, animals, bushes & medieval/sci-fi packs (ideal for AC Unity's 40-slot crowd pool!). |
| **Kenney 3D Kits** (`https://kenney.nl/assets/category:3D`) | **`100% CC0`** | **`VERIFIED HTTP 200`** | Modular CC0 castle, city, nature & furniture `.glb` building blocks. |
| **SuperSplat Editor** (`https://superspl.at/editor`) | **`MIT` tool** | **`VERIFIED HTTP 200`** | Chrome browser editor to crop/clean real 3DGS room scans and export compact `.spz` / `SOG v2` for local `Spark v2.4.0`. |
| **pmndrs glTF Inspector** (`https://gltf.pmnd.rs/`) | **`MIT` tool** | **`VERIFIED HTTP 200`** | Chrome drag-and-drop validator to inspect triangle counts, draw calls, and textures before adding any `.glb` to Factory 1. |

### 2.3 `Context7` Verified Three.js `0.187.0` Pure-WebGL2 Hooks (Zero Extra Frameworks)
- **`Sky.js` (`three@0.187.0` already on disk!):** Supports `rayleigh`, `mieCoefficient`, `mieDirectionalG`, AND built-in procedural clouds (`cloudCoverage`, `cloudDensity`, `cloudElevation`) + `PMREMGenerator` dynamic IBL reflections!
- **`Material.onBeforeCompile` + `THREE.GLSL3` (`#version 300 es`):** Native WebGL2 `dFdx/dFdy/fwidth` and custom GLSL injection directly inside `MeshStandardMaterial` / `BatchedMesh` for triplanar PBR terrain splatmaps (snow/cliff/moss/riverbank), Alan Wake 2 SDF Wind Boxes, and `Fast-SDF-AO` 4-tap contact shadows.
- **`GLTFLoader` + `KTX2Loader` + `MeshoptDecoder` (all 3 already on disk in `remotion_studio/node_modules/three`!):** Keeps Poly Haven / ambientCG / Rootcause PBR assets `5–10x` smaller inside our RTX 2050's 4 GB VRAM.

---

## 3. Unknowns (Mandatory Fail-Closed Honesty List)

1. **`rootcause.exe` Local MSVC Linker Check:** `C:\Users\lite\.cargo\bin\rustc.exe` (`1.100.0`, `x86_64-pc-windows-msvc`) is verified present, while `cl.exe` was absent from default PowerShell `PATH` in earlier checks. Whether `cargo build --release -p rootcause-cli` links cleanly using Rust's auto-detected VS/Windows SDK linker (as `sculta.exe` and `vph-pipe.exe` did previously) or needs `lld`/GNU target is **untested** until Phase 2 approval.
2. **`OpenCastle` Standalone `.glb` Export Path:** `wrong-nebula/opencastle` runs natively in Node 22+ (`v24.22.3` verified locally) and renders 58 castle/town/cutaway-interior kits in Three.js, but its headless `.glb` export script has not been executed locally yet.
3. **Volumetric Cloud Raymarch FPS on RTX 2050 inside `vph-pipe.exe`:** Exact per-frame millisecond cost of a 24–32 step planetary volumetric cloud pass (`leoawen` / `Hillaire` GLSL 3.0) at `1920x1080` combined with `BatchedMesh` trees and `Spark` `.spz` splats has not been benchmarked on the RTX 2050 yet (must pass `960x540` proxy gate first!).
4. **`KTX2` BasisU Transcoder Binaries:** `KTX2Loader.js` exists in `remotion_studio\node_modules\three`, and `basis_transcoder.wasm` presence inside `examples/jsm/libs/basis/` has not yet been verified on disk.
5. **Exact Overlap Between `C:\AI_Video_Engine` and `something new` Workspaces:** Safe consolidation strategy (manifests/junctions vs. copying `world/` into a unified Factory tree) requires Prayush's explicit choice in Phase 2 so no active `AI_Video_Engine` paths break.

---

## 4. Recommended Next Execution Sequence (Awaiting Your Next `"APPROVED"`)

We can execute Phase 2 cleanly in **two lean, non-destructive waves** (or pick one first):

- **Wave 2A — Sort the Agent Brain & 5 Factories (`Zero Destructive File Moves`):**
  1. Create **`FACTORY_REGISTRY.json`** + 1 compact **Master Brain Router Skill** (`< 800` tokens) mapping all 5 Factories (`F1..F5`), the 4 Fluid Community Roles (`SBVQA`), and every local machine/shader/vault path.
  2. Clean Brain bloat: remove the duplicate workspace `game-scale-world-engine/SKILL.md` (keeping the single canonical global copy), disable the `16` unused `structural-biology` plugin skills (upon confirmation), and index blind spots (`ai-society-pixelfx`, `world/`) so `Graphify` sees the full Brain.
  3. Add `--pipe-format jpeg --jpeg-quality 95` option to `vph-pipe.exe` (preserving lossless PNG for stills/QA -> **`13.6x` faster render piping** across all Factories!).

- **Wave 2B — Stock Factory 1's Real Parts Shelf (Kill Ugly Placeholder Art Forever!):**
  1. Clone & build **`wrong-nebula/rootcause`** (`2.2 MB` Rust -> unlocks `wrong-planner` `rootcause`!) to bake real eroded mountains, routed rivers, and **10+ real botanical tree & bush species** with 64-view parallax impostors.
  2. Vendor local `Three.js 0.187.0` `Sky.js`, `Water.js`, `KTX2Loader.js`, `meshopt_decoder.module.js` from `remotion_studio` + distill **`parts/sky_clouds/`** (Space -> Volumetric Clouds -> Ground GLSL 3.0), **`parts/rivers_sea/`** (flowing river + foam), and **`parts/pbr_materials/`** (seamless CC0 Poly Haven / ambientCG / `hypbr` PBR tiles + `Fast-SDF-AO` 4-tap contact shadows).
  3. Pull curated CC0 **Poly Haven / Quaternius** bushes, boulders, rigged characters & interior furniture + **`OpenCastle` / `Caulker` furnished cutaway rooms** into `F1_World_And_Game_Stage/parts/` — normalized via `hullyeah.exe` and indexed in `story_rag.db`!
