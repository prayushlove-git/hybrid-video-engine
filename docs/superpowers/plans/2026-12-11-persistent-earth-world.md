# Persistent Orbit-to-Room Earth World Architecture Plan

> **Status:** Brainstorming & Architecture Blueprint (No code built yet, per user direction). Verified via `agent-reach` (`Exa` + `Jina Reader`), `search_web`, and local `core/` + `tools/manifest.json` audits.

**Goal:** Build a single deterministic, saveable virtual planet (`seed` + coordinate project anchors) where a skydiver/camera can drop from space down to grass, forests, cities, or inside an interior room—creating and saving new video/explainer projects at distinct coordinates on the same Earth with tiny disk/RAM/token overhead.

---

## 1. Real-World Game Engineering Secrets Found (Zero-Bloat Stack)

| Problem on Planet Scale | How PS5 / Open-World & Verified Web Engines Solve It | How We Apply It Locally (4 GB RTX 2050) |
|---|---|---|
| **Float32 Shaking Near Surface** (`6,000 km` from center causes vertex jitter) | **Floating Origin:** Move the *world* opposite to the player so camera & active patch stay near `(0, 0, 0)`. Patch vertices are stored relative to `chunkOrigin = dir * (R + alt)`. | Proven in `Allakazan/threejs-planet-terrain`, `merpnderp/webglquadtreeplanet` (`629 audits, 0 holes`), and `threejs-biomes` (`terrain.setOrigin(controls.origin)`). |
| **Too Many Triangles From Orbit to 1 cm** | **Cube-Sphere Quadtree LOD + Distance Hysteresis + Skirts:** Split patches in Web Workers when `d < nodeArc * SPLIT_FACTOR`; keep crack-hiding skirts between LOD borders; skip tiny noise octaves at orbit. | Only ~400–700 active terrain chunks live in VRAM regardless of planet radius; zero CPU freeze. |
| **Save File Size Explosion** | **Seed + Delta JSON (Never Save Raw Terrain Meshes):** Terrain, mountains, rivers, grass, and 29 tree species regenerate deterministically from `seed`. Only save **what YOU placed** as coordinate anchors. | Entire multi-project Earth saves as **1 small `earth.world.json` (~5–50 KB)** + compressed `.glb` prefabs (`hullyeah --quantize` / `Meshopt`). |
| **Thousands of Trees/Grass/Buildings Lagging** | **Instanced / Batched Rendering + Impostors + HLOD:** `InstancedMesh` / `BatchedMesh` draws thousands of rocks/trees/buildings in 1–2 draw calls; far zones swap to flat impostors (same core idea used in Insomniac/AAA streaming). | Reuse `kit/assets/` quantized `.glb` prefabs (`BatchedMesh`) + `threejs-scatter` / `threejs-grass` (`4 LODs`). |
| **Room Interiors + Doorways Inside Planet** | **Coordinate `LocalFrame` + Level Partitioning:** Flatten a landing pad (`modifiers`) at `(lat, lon)` -> load heavy `caulker`/`sculta` interior + explainer stage ONLY when `alt < 300m`. Unload when zooming back to space. | Lets you enter a room for a ManimGX science explainer without holding city/planet geometry in VRAM at the same time. |

---

## 2. Real Open-Source Engines Found via `Agent Reach`

1. **`AskAlice/threejs-worldgen` (`Apache-2.0`, Monorepo for `Three.js ^0.186.1`):**
   - `threejs-biomes` (`20` blended biomes, cube-sphere planet `1 cm` to `orbit`, `LocalFrame`, live terrain flattening `modifiers`)
   - `threejs-sky` (clouds, Milky Way, atmosphere from ground to orbit) + `threejs-water` (one-draw-call oceans & rivers)
   - `threejs-scatter`, `threejs-trees` (`29` species), `threejs-grass` (`12` presets, `4 LODs`)
   - `threejs-character`, `threejs-ragdoll`, `threejs-crowd`, `threejs-city`, `threejs-props`, `threejs-vehicles`
   - *Verified Hardware Signal:* Probed live inside headless Chrome ANGLE (`vph-pipe.exe` on RTX 2050): `navigator.gpu` + `requestAdapter()` + `requestDevice()` passed with zero errors (`0.77s`), and `tinyNeDO` rendered live `hair_rods` via WebGPU. Only installing the `threejs-worldgen` npm packages + bundling for offline playback remains untested.
2. **`Allakazan/threejs-planet-terrain` & `merpnderp/webglquadtreeplanet`:**
   - Pure WebGL2-compatible TypeScript cube-sphere quadtrees (`Float32Array` Transferable Web Worker chunk builders) — guaranteed fallback if WebGPU TSL fails in headless `vph-pipe`.
3. **`NASA-AMMOS/3DTilesRendererJS`:**
   - Real Earth/photogrammetry 3D Tiles streaming with `LRUCache` (requires external map/tile endpoints or pre-baked local tilesets; optional plugin).

---

## 3. Three Architectural Approaches (Brainstorming Trade-Offs)

| Approach | How It Works | Pros | Trade-Offs / Risks |
|---|---|---|---|
| **A. Pure WebGL2 Quadtree + `kit/` Anchors (Safest Local-First)** | Pure WebGL2 cube-sphere quadtree (`Float32` worker chunks + floating origin) + `three.js` `BatchedMesh`/`InstancedMesh` + `cinema_shader_pack.js` + `caulker`/`sculta` room pockets at `(lat, lon)`. | Works 100% offline inside `vph-pipe.exe` today; low 4 GB VRAM footprint; interactive browser OR `24fps` MP4 export from one file. | We author the 20-biome/grass presets ourselves (or cherry-pick WebGL-safe logic from `threejs-worldgen`). |
| **B. Direct `threejs-worldgen` Stack (`Apache-2.0`)** *(Recommended — WebGPU Adapter Verified on RTX 2050)* | Clone/install `threejs-worldgen` monorepo (`biomes` + `sky` + `water` + `grass` + `trees` + `ragdoll` skydiver) + thin JSON `earth_world.json` overlay for Prayush's anchored Studios across States/Countries. | Gives skydiver ragdoll, 20 biomes, clouds, oceans, grass, trees, city props out-of-the-box in plain JSON. | Installing npm packages + testing `three/webgpu` TSL shaders in a bundled scene still needs 1 spike (`WebGPU` device itself is verified passing on Chrome ANGLE). |
| **C. Hybrid "Orbital Fake-Transition" (Fastest Proxy Video Only)** | Separate 2D/3D Earth globe (`0..3s` zoom) cross-dissolving through cloud card into a flat `LocalFrame` project tile (`3..9s`) instead of true continuous planet LOD. | Fastest to render right now (~100 lines JS). | Fake cloud transition breaks free interactive exploration/skydiving anywhere on Earth. |

## 4. The Game-First -> Video-Out Studio Loop (How Every Video Comes Out of the Same Game)

1. **You Always Open ONE Playable Earth Game (`world/index.html` + `earth_world.json`):**
   - Start in orbit -> drop/skydive (`threejs-ragdoll` / `SurfaceControls`) to any State, Mountain, Forest, or City -> build a Studio / Castle / Room step-by-step using `kit/assets/` (`hullyeah --quantize` / `BatchedMesh`) and `caulker` walkable doorways -> click **Save Location** (writes only a few KB of coordinates + prefab IDs into `earth_world.json`, never heavy gigabytes).
2. **Shooting ANY Video Inside That Living Game:**
   - **Camera Rig Bookmarking:** Place camera rails (`orbit_zoom_out -> continent_fly -> dive_into_studio_door`), pick an audio bed from `kit/sound/` (`sfx-vault` + `audio_spine.py`), attach an optional `ManimGX` HUD formula layer (`kit/hud/`), and run **`vph-pipe.exe` with `?capture=1`** -> produces a 24fps 1080p/4K MP4 directly out of your saved game state!
3. **Agent Tool Roles (Who Does What at Minimal Token Cost):**
   - **`Graphify`** (`graphify-out/graph.json`, rebuilt via `graphify update .`): Instant dependency & duplicate map so agents never re-read 500-line files or generate duplicate code.
   - **`Context7`**: Live official docs for `three.js` (`BatchedMesh`, `WebGPURenderer`, `MeshoptDecoder`), `wgpu`, `manim`, and `Tone.js` (`Tone.Offline`).
   - **`Agent Reach v1.6.1`**: Fetch updated open-source worldgen/shader repos & libraries via `web`/`github` channels before coding from scratch.
   - **`SFX-Vault MCP`**: Supply 500+ 48kHz sound effects on call (`sfx_generate_wav`) instead of synthetic audio loops.
   - **`Zword` Binary Analyzer** *(optional security/flag check)*: Audits compiled binaries staged inside `AppData\Local\zword\samples`.
   - **`Superpowers` (`brainstorming` -> `writing-plans` -> `test-driven-development` -> `verification-before-completion`)**: Forces preview/fail-closed `self_check.py` gates (`0` frame fencepost slop, `<=5%` black frames, visual contact sheet inspection) before claiming done.

```json
{
  "planet": { "seed": "prayush-earth-01", "radius_m": 60000 },
  "studios": [
    { "id": "in_himachal_citadel", "region": "India / Himalaya", "lat": 32.24, "lon": 77.18, "pad_m": 180, "prefabs": ["kit/assets/arch_citadel"] },
    { "id": "in_delhi_science_studio", "region": "India / Delhi", "lat": 28.61, "lon": 77.20, "pad_m": 25, "interior_caulk": "kit/assets/rooms/studio.caulk" }
  ],
  "camera_shots": [
    { "id": "shot_orbit_to_citadel", "from_alt_m": 45000, "to_studio": "in_himachal_citadel", "fps": 24, "dur_s": 12.0 }
  ]
}
```

---

## 5. Ubisoft AC Unity (AI Recycling / Pooling / 128m Chunks) + Insomniac SSD Strategy

Verified against **Context7** (`/mrdoob/three.js`), **Agent Reach** (`agargaro/instanced-mesh` & WebGPU VAT), **Graphify** (`graphify-out/graph.json`, `9,207` nodes), and **Zword** (`list_store`):

| Game Engineering Pattern | Exact Implementation in Our Engine | Tool Verification |
|---|---|---|
| **3-Tier Crowd / AI LOD (`>40m` vs `12–40m` vs `<12m`)** | Background crowds (`>40m`) use low-poly VAT / 2k-poly `InstancedMesh2` with `addLOD` + `addShadowLOD`; mid-ring (`12–40m`) enables high-res mesh without full AI (`updateBones(skipBones)` "Puppet" state); inner `<12m` activates full `bonedry` / Havok-style physics & AI. | Agent Reach (`InstancedMesh2`, WebGPU VAT) + Context7 (`SkeletonUtils.clone`, `InstancedMesh`) |
| **Object Pooling (`10,000` visuals / `40` active brains)** | Pre-allocate ONE fixed ring buffer (`pool = 40` active `SkinnedMesh` + physics solvers) in RAM. As the player/camera moves, claim/release brain slots from the pool while updating `InstancedMesh` matrices in place + calling `computeBoundingBox()` / `computeBoundingSphere()`—zero GC churn. | Context7 (`InstancedMesh` bounding updates) + `PLAN-webgpu-engine.md` (`32..48` slot pool) |
| **`128m` Spatial World Streaming (`chunkKey = (latCell, lonCell)`)** | Partition the Earth surface around `studios` into **`128m x 128m` active streaming cells** mapped cleanly to `earth_world.json` anchors. Only cells inside active view load trees/buildings/crowds into scene; distant cells stay unloaded. | Graphify (`ChunkCache` in `core/cache.py`, `world/build_prefabs.py`) |
| **SSD Zero-Duplication Rule (Reversing Insomniac's 1 GB -> 11 GB HDD Trade-Off)** | Unlike mechanical PS4 HDDs that copied 56,000 objects (`11x` size bloat), NVMe SSD random reads let every `128m` cell reference **1 shared quantized `.glb`** in `world/assets/` + shared `/examples/.../vendor/three.module.js` (zero copied vendor bundles, proven by Graphify). | Graphify (`massive_citadel_v2` vs `world/` deduplication) + `world/build_prefabs.py` |
| **Binary Safety / Flag Verification** | Keep `caulker`/`sculta`/`vph-pipe` audited via CLI `--strict` (`LEAKS=0`). `zword` remains sandboxed to `AppData\Local\zword\samples` (`agy.exe`, `hostname.exe`). | Zword (`list_store` live verification) |

---

## 6. Rockstar RAGE (GTA 6), Shadow of the Colossus, Alan Wake 2, Plague Tale & Foliage Integration

Verified against local **`Three.js r187`** (`examples/massive_citadel_v2/web/vendor/three.core.js`), **`bonedry.exe` `0.2.0`**, **`hullyeah.exe` `0.4.0`**, **`jolteon.exe` `v0.1.0`**, and **`shaders/cinema_shader_pack.js`**:

| AAA Game Pattern | Exact Implementation in Our Engine | Local Verification |
|---|---|---|
| **RAGE Terrain Streaming + Tessellation + Frustum + Occlusion** | Replace split `planetMesh` + floating `polarBaseGeo` with **one unified Cube-Sphere Quadtree LOD** (with crack-hiding skirts & bounded LRU tile cache) + **`THREE.BatchedMesh`** (`perObjectFrustumCulled = true`, `sortObjects = true` front-to-back Early-Z) + `reversedDepthBuffer: true`. | `three.core.js` `r187` (`BatchedMesh`, `LinearMipmapLinearFilter`); eliminates `f=57` seam gap |
| **Shadow of the Colossus Pseudo-HDR, Blur, Shells & IK** | Dynamic altitude/luminance exposure feeding `agxToneMap` + `softHalation`; frame accumulation via `AfterimagePass` / `bonedry` `shutter(subframes=3)` / `jolteon --taa`; shell-stacked fur/moss layers; `bonedry` `ik_track` + `secondary_chain` + `hullyeah decompose(max_hulls=8)`. | `cinema_shader_pack.js`, `bonedry spec --core/--gamedev`, `hullyeah spec` |
| **Alan Wake 2 GPU Wind + SDF Wind Boxes + Ground Particles** | Vertex-shader vegetation sway (`onBeforeCompile` / `boneTexture` / `tree_rig("oak")`) gated by **3D SDF Wind Boxes** (`wind = 0.0` inside `caulker` rooms) + biome-aware ground particle emitters. | `bonedry spec --core`, GLSL injection |
| **Plague Tale (`300k` Swarm) + Foliage LOD / Impostors** | `hullyeah` `lod(0.5, 0.25)` QEM auto-LODs (`--quantize`) + `batch --jobs N` multithreading; `Web Worker` / `WebGPU` Flow-Field boids (`>40m` light-avoidant swarm); octahedral impostors (`jolteon --sheet turn6` / atlas shader) for dense horizon forests. | `hullyeah --help`/`spec`, `jolteon --help`, `search_web` (`agargaro/octahedral-impostor`) |

---

## 7. Execution Sequence (`Step 1` Skill -> `Step 2A` Terrain/BatchedMesh -> `Step 2B` Crowd/1080p)

- **Step 1 (Done on approval):** Create reusable skill `skills/game-scale-world-engine/SKILL.md` (synced to `~/.gemini/config/skills/game-scale-world-engine/SKILL.md`).
- **Step 2A (`world/`):** Unify terrain into Cube-Sphere Quadtree LOD (`f=57` seam fix), switch foliage/skyline batching to `THREE.BatchedMesh` (`perObjectFrustumCulled`, `sortObjects`, LOD swap), add SDF Wind Box + Pseudo-HDR exposure + `tests/test_earth_world.py`, and inspect new `960x540` proxy contact sheet.
- **Step 2B (`world/`):** Wire `40`-slot AI/SkinnedMesh crowd pool, `bonedry` rigged skydiver, `128m` async chunk streamer, `earth_world.json` auto-save endpoint, and final `1920x1080` 24fps render.
