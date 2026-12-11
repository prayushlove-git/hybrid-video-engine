---
name: rust3d-castle-and-rig
description: Use when authoring multi-part 3D geometry, architectural courtyards, kinematic rigs, or lighting scripts with Sculta, Caulker, BoneDry, and Jolteon.
---

# Rust 3D Assembly & Rigging Discipline

Build watertight modular 3D geometry in `< 0.5s` total using `sculta`, `caulker`, and `bonedry`, then inspect in `jolteon` before committing to camera trajectories.

## Tool-Specific Rules & Traps

### 1. Sculta (`sculta.exe eval --scene --strict --critique`)
- **Mandatory `--scene` flag:** Without `--scene`, `sculta` exports ONLY the last-modified variable.
- **Hide helpers with `_`:** Prefix boolean cutters and temporary shapes (`_door_void = ...`, `_tower_proto = ...`) with `_` so they stay out of `scene` exports.
- **Instancing (`O(1)` memory):** Build repeated towers, pillars, and merlons via `inst(_proto, at=[...], group="...", name="...")`.
- **List comprehension limit:** `sculta` ONLY supports single-loop `for i in range(N)`; nested tuple loops `[... for x in (-1, 1)]` fail parse. Use arithmetic `[x0 + i*step for i in range(N)]` or explicit tuple lists.
- **Zero-intersection clearances:** Keep `>= 0.01m` clearance between adjacent walls and towers (`--critique` verifies `clean` contacts).

### 2. Caulker (`caulker.exe eval --strict`)
- **`z0` bottom anchor:** `platform(..., at=(x, y, z0))` and `ramp(at=(x, y, z0), dir=..., rise=..., run=...)` anchor at bottom `z0`. Bridge height jumps cleanly (`<= max_step=0.25m` or chained ramps) so `assert leaks == 0` and `assert reachable("a", "b")` pass without rollback.

### 3. BoneDry (`bonedry.exe eval --strict`)
- Test walk cycles / hinges with `lint(swept_collision=false, ldlj=true, foot_slide=true, skin_collapse=true)` when self-sweep on procedural bipeds over-constrains arm swing, and export directly to `.glb`.
- For foreground character cutouts over Deep-EXR plates, render one/keyframed transparent frames: `jolteon render sentinel.glb --backend gpu --mode fast --transparent --tone agx_punchy`.

### 4. Jolteon (`eval` vs `render` CLI Split & Exterior Backgrounds)
- **`jolteon eval` reads ONLY 6 CLI flags** (`--backend`, `--strict|--no-strict`, `--out`, `--exr`, `--sheet`, `--dump-aov`). Putting `--res`, `--mode`, or `--spp` on `jolteon eval` can misparse arguments (`os error 2`) or silently get ignored! Put `camera(...)`, `area_light(...)`, and `render(engine="pt", res=(1920,1080), spp=8, ...)` inside `.jolt` scripts, OR use `jolteon render <glb>` when passing `--fog` or CLI flags (`jolteon spec` has no `.jolt` `fog(...)` DSL function).
- **Never hang on stdin:** Always pass `<script.jolt>` explicitly to `jolteon eval`.
- **Exterior vs Studio backdrop:** Never use `studio_cyclorama(size=60)` on outdoor architectural shots (its curved box edges photobomb corners). Use `plane(size=180.0)` + `env("golden_hour_sky", ...)` cleanly.
- **Mandatory 6-View Gate:** Run `jolteon render <glb> --backend gpu --mode realtime --res 1920x1080 --sheet turn6 --out turn6.png` and inspect it before rendering sequences.
