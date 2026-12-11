---
name: game-scale-world-engine
description: Use when building massive 3D/planet worlds, crowds, dense forests, or seamless orbit-to-interior video renders on constrained GPUs (4 GB VRAM) using Rust assets, Cube-Sphere Quadtree LOD, BatchedMesh, and WebGL2/WebGPU shaders.
---

# Game-Scale World & Video Engine (9 AAA Low-Token Rules)

Build ONE persistent, seed-driven 3D world and export deterministic 24fps 1080p/4K shots from it via `vph-pipe`.

## 1. World & Terrain (Cube-Sphere + Floating Origin + Streaming)
- **Floating Origin (`worldGroup.position = -camAbs`, camera fixed at `(0,0,0)`):** Eliminate Float32 vertex jitter from `100 km` orbit down to `1 m` room interiors (`reversedDepthBuffer: true` for Early-Z).
- **Unified Cube-Sphere Quadtree Terrain LOD (`RAGE` pattern):** Never stack a separate local patch disc over a smooth planet sphere. Build all 6 cube faces (`normalize(pCube) * (R + unifiedElevation(dir))`) with crack-hiding skirts and bounded LRU chunk cache so one elevation math drives orbit -> valley -> pad with zero seams.
- **Spatial Streaming & Insomniac SSD Rule:** Partition surface around studio anchors into `128m x 128m` cells loaded/unloaded dynamically, referencing **1 shared `.glb`** in `world/assets/` + 1 shared `vendor/three.module.js` (zero asset/vendor duplication).
- **Seed + Delta JSON:** Save worlds as tiny `< 50 KB` JSON anchors (`earth_world.json`), never raw meshes.

## 2. Visibility, Culling & LOD (`Load != Render`)
- **`THREE.BatchedMesh` (`r187+`) over raw `InstancedMesh`:** Enable `perObjectFrustumCulled = true` and `sortObjects = true` (front-to-back opaque draw order maximizes GPU Early-Z pixel rejection). Call `computeBoundingBox()` / `computeBoundingSphere()` after matrix updates.
- **Rust Auto-LOD & Collision Hulls (`hullyeah`):** Generate QEM LODs via `lod(0.5, 0.25)` + `--quantize`, `bake_maps(...)`, `decompose(max_hulls=8)`, and `batch --jobs N`.
- **Distant Canopy (`Octahedral Impostors` / `Shell Stacking`):** Bake distant trees (`>180m`) or fur/moss shells into stacked alpha layers or multi-angle impostor cards; mount heavy `caulker` rooms (`LEAKS=0`) only inside `alt < 300m` portal zones.

## 3. Crowds, Rigging, Wind & Post-FX
- **AC Unity + Plague Tale Pooling:** Cap active AI/`bonedry` (`ik_track`, `secondary_chain`, `ragdoll_death`) rigs to a fixed `~40`-slot ring buffer (`<12m` full sim, `12–40m` puppet/VAT, `>40m` GPU/Worker Flow Field `boids`).
- **Alan Wake 2 GPU Vegetation + SDF Wind Boxes:** Animate `hero_cedar`/`tree_rig` foliage inside the vertex shader (`boneTexture` / world-space sway) multiplied by an **SDF Box mask** that sets `wind = 0.0` inside enclosed studios.
- **Shadow of the Colossus Pseudo-HDR + `cinema_shader_pack.js`:** Drive `agxToneMap(col, exposure)` with dynamic exposure adaptation, dual-tap `softHalation` bloom, `AfterimagePass`/`shutter` motion accumulation, and triangular grain (`filmGrainDither`).

## 4. Verify Before Claiming Done
- Always render `960x540` proxy first (`render_earth_shot.py`), check `ffprobe` + receipt, and inspect `*_sheet.png` visually for terrain seams, frustum holes, or dark crushing.
