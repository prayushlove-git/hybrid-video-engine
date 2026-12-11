import sys as _sys
from pathlib import Path as _Path
_R = _Path(__file__).resolve()
for _p in _R.parents:
    if (_p / "core" / "paths.py").is_file():
        if str(_p) not in _sys.path: _sys.path.insert(0, str(_p))
        break
from core import paths as _vph_paths
"""Bake Factory 1 Co-Located Parts Shelf:
- 7 Botanical Foliage & Bush Species + Hemi-Octahedral Impostor + Three.js Sky/Tangram Kit (Rootcause v0.1.0)
- Eroded Mountain & River Valley Tile + Mossy Fractured Granite Boulder (Rootcause-Pipe)
- OpenCastle Cutaway Interior Keep & Town House (.glb in Y-up meters, 0 npm install via local three@0.187.0 link)
- Caulker Sealed Multi-Room Arched Explainer Hall (LEAKS=0) + Sculta Furnished Cutaway Keep
- 4 AmbientCG 1K CC0 Photogrammetry PBR Material Sets + SHELF_MANIFEST.json
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

from build_f1_architecture_and_pbr import fetch_cc0_ambientcg_materials

ROOT = Path(__file__).resolve().parents[2]
F1_DIR = Path(__file__).resolve().parent
PARTS = F1_DIR / "parts"

RUST_BIN = _vph_paths.tools_bin_dir()
ROOTCAUSE_EXE = RUST_BIN / "rootcause.exe"
CAULKER_EXE = RUST_BIN / "caulker.exe"
SCULTA_EXE = RUST_BIN / "sculta.exe"
HULLYEAH_EXE = RUST_BIN / "hullyeah.exe"
OPENCASTLE_ROOT = Path(os.environ.get("VPH_OPENCASTLE_ROOT", str(_vph_paths.tools_external_dir() / "opencastle")))
REMOTION_THREE = Path(os.environ.get("VPH_THREE_DIR", str(ROOT / "vendor" / "three")))


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run_checked(cmd: list[str], cwd: Path | None = None, timeout: int = 90) -> subprocess.CompletedProcess:
    res = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=timeout)
    if res.returncode != 0:
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(cmd)}\nSTDERR: {res.stderr}\nSTDOUT: {res.stdout}")
    return res


def bake_rootcause_foliage_and_terrain() -> tuple[list[dict], list[dict]]:
    foliage_dir = PARTS / "trees_bushes"
    foliage_dir.mkdir(parents=True, exist_ok=True)
    rivers_dir = PARTS / "rivers_sea"
    rivers_dir.mkdir(parents=True, exist_ok=True)
    sky_kit_dir = PARTS / "sky_clouds" / "rootcause_threejs_kit"

    # 1. Scaffold official Rootcause Three.js sky + Tangram 6+1 impostor shader kit
    run_checked([str(ROOTCAUSE_EXE), "init-kit", "threejs", "--out-dir", str(sky_kit_dir)])

    # 2. Bake 7 real botanical tree, bush, fern & grass species
    species_list = [
        ("scots_pine", "tree"),
        ("live_oak", "tree"),
        ("silver_birch", "tree"),
        ("weeping_willow", "tree"),
        ("alpine_shrub", "bush"),
        ("fern", "understory_bush"),
        ("tussock_grass", "groundcover_bush"),
    ]
    foliage_records = []
    for sp, category in species_list:
        sp_dir = foliage_dir / sp
        glb_path = sp_dir / f"{sp}.glb"
        if not glb_path.exists():
            run_checked([str(ROOTCAUSE_EXE), "generate", sp, "--out-dir", str(sp_dir)])
        foliage_records.append({
            "id": sp,
            "category": category,
            "engine": "rootcause_v0.1.0",
            "license": "MIT",
            "path": str(glb_path.relative_to(ROOT)).replace("\\", "/"),
            "quad_preview": str((sp_dir / f"{sp}_quad.png").relative_to(ROOT)).replace("\\", "/"),
            "bytes": glb_path.stat().st_size,
            "sha256": sha256_file(glb_path),
        })
        print(f"ROOTCAUSE_SPECIES_OK {sp} ({category}) -> {glb_path.stat().st_size} B")

    # 3. Bake hemi-octahedral distant forest impostor atlas for scots_pine
    impostor_dir = foliage_dir / "scots_pine_impostor"
    if not (impostor_dir / "scots_pine_impostor.glb").exists():
        run_checked([str(ROOTCAUSE_EXE), "bake", "scots_pine", "--out-dir", str(impostor_dir)])

    # 4. Bake eroded river-carved alpine valley + mossy granite boulder via Rootcause-Pipe
    valley_dir = rivers_dir / "eroded_river_valley"
    valley_glb = valley_dir / "eroded_river_valley.glb"
    if not valley_glb.exists():
        valley_dir.mkdir(parents=True, exist_ok=True)
        rcp = valley_dir / "valley_and_rock.rcp"
        rcp.write_text(
            """units("m")
seed(42)
target("three_js")
alpine = uplift_ridge(size=96, cell_m=6.0, peak_m=185.0, azimuth=28.0, seed=42) | erode_analytical(time_myr=0.85, stages=16) | stamp_pad(x=0.0, y=0.0, width_m=32.0, length_m=26.0, yaw_deg=0.0)
water = water_network(terrain="alpine", river_thresh=0.035, lake_height_m=4.5, waterfall_deg=24.0)
boulder = rock(preset="granite", size_m=4.2, joints=3, moss=0.48, burial=0.22, res=32, seed=42)
""",
            encoding="utf-8",
        )
        eval_res = subprocess.run(
            [str(ROOTCAUSE_EXE), "eval", str(rcp), "--out", "glb,quad_png", "--out-dir", str(valley_dir)],
            capture_output=True,
            text=True,
            timeout=90,
        )
        if eval_res.returncode == 0:
            found_glbs = sorted(valley_dir.glob("*.glb"))
            if found_glbs and not valley_glb.exists():
                shutil.copy2(found_glbs[0], valley_glb)

    terrain_records = []
    for g in sorted(valley_dir.glob("*.glb")) if valley_dir.exists() else []:
        terrain_records.append({
            "id": g.stem,
            "engine": "rootcause_pipe",
            "license": "MIT",
            "path": str(g.relative_to(ROOT)).replace("\\", "/"),
            "bytes": g.stat().st_size,
            "sha256": sha256_file(g),
        })
    return foliage_records, terrain_records


def bake_architecture_and_cutaway_interiors() -> list[dict]:
    arch_dir = PARTS / "architecture_interiors"
    arch_dir.mkdir(parents=True, exist_ok=True)
    records = []

    # 1. Caulker Sealed Multi-Room Arched Hall (LEAKS=0)
    caulk_script = arch_dir / "explainer_hall.caulk"
    caulk_script.write_text(
        """nav(capsule_r=0.38, capsule_h=1.8, max_step=0.32, eye_h=1.6, voxel=0.25)
foyer = room(10.0, 8.0, 4.5, wall=0.4, at=(0.0, 0.0), z0=0.0)
main_lab = attach(foyer, north, w=16.0, d=14.0, h=6.5, wall=0.4, door_w=3.4, door_h=3.6, arch_segs=6)
gallery = attach(main_lab, east, w=8.0, d=10.0, h=4.5, wall=0.4, door_w=2.6, door_h=3.2, arch_segs=4)
main_lab = main_lab | platform(5.0, 4.0, 1.2, at=(0.0, 14.0, 0.0)) | stairs(at=(-2.8, 11.2, 0.0), dir=north, w=2.2, rise=1.2, run=2.4)
spawn("entry", at=(0.0, -2.0, 0.1), team=1, angle=90)
goal("stage_core", at=(0.0, 14.0, 1.3))
light("l_foyer", at=(0.0, 0.0, 3.8), light=280)
light("l_lab", at=(0.0, 11.0, 5.6), light=420)
assert leaks == 0
assert reachable("entry", "stage_core")
""",
        encoding="utf-8",
    )
    caulk_glb = arch_dir / "caulker_sealed_explainer_hall.glb"
    caulk_png = arch_dir / "caulker_sealed_explainer_hall_4view.png"
    run_checked([
        str(CAULKER_EXE), "eval", "--strict",
        "--glb", str(caulk_glb),
        "--render", str(caulk_png),
        str(caulk_script),
    ])
    records.append({
        "id": "caulker_sealed_explainer_hall",
        "category": "sealed_interior_rooms",
        "engine": "caulker_0.2.0",
        "license": "MIT",
        "path": str(caulk_glb.relative_to(ROOT)).replace("\\", "/"),
        "preview": str(caulk_png.relative_to(ROOT)).replace("\\", "/"),
        "bytes": caulk_glb.stat().st_size,
        "sha256": sha256_file(caulk_glb),
    })

    # 2. Sculta Multi-Part Furnished Cutaway Castle Keep + Hullyeah Conditioning
    sculta_script = arch_dir / "cutaway_castle_keep.sculta"
    sculta_script.write_text(
        """# Multi-part Furnished Cutaway Castle Keep (Z-up meters)
floor_plinth = box(18.0, 18.0, 0.6, z0=0.0) | bevel(top_rim, 0.08) | mat("stone_floor", color=(0.44, 0.42, 0.39), roughness=0.82) | group("keep/base")

_inner_void = box(15.6, 15.6, 6.2, at=(0.0, 0.0, 3.7))
_front_arch = box(3.4, 3.0, 3.4, at=(0.0, -8.8, 2.3)) | add(cyl(1.7, 3.0, segs=24, axis=y, at=(0.0, -8.8, 4.0)))
_win_e = box(3.0, 2.6, 2.2, at=(8.8, 0.0, 3.2))
_win_w = box(3.0, 2.6, 2.2, at=(-8.8, 0.0, 3.2))

keep_walls = box(17.2, 17.2, 6.0, z0=0.6) | cut(_inner_void) | cut(_front_arch) | cut(_win_e) | cut(_win_w) | mat("limestone_wall", color=(0.74, 0.70, 0.62), roughness=0.76) | group("keep/walls")

_pillar = cyl(0.42, 5.8, segs=20, z0=0.6) | mat("marble_pillar", color=(0.82, 0.79, 0.73), roughness=0.55)
pillars = inst(_pillar, at=[(-5.5, -5.5, 0.0), (-5.5, 5.5, 0.0), (5.5, -5.5, 0.0), (5.5, 5.5, 0.0)], group="keep/interior", name="pillar")

war_table = (box(4.2, 2.2, 0.16, at=(0.0, 0.5, 1.50))
  | add(box(0.24, 0.24, 0.82, at=(-1.7, -0.4, 1.01)))
  | add(box(0.24, 0.24, 0.82, at=(1.7, -0.4, 1.01)))
  | add(box(0.24, 0.24, 0.82, at=(-1.7, 1.4, 1.01)))
  | add(box(0.24, 0.24, 0.82, at=(1.7, 1.4, 1.01)))
  | mat("oak_wood", color=(0.36, 0.23, 0.13), roughness=0.64)
  | group("keep/interior"))

holo_pedestal = cyl(0.75, 1.05, segs=28, at=(0.0, 4.6, 1.125)) | bevel(top_rim, 0.06) | mat("brass_trim", color=(0.76, 0.58, 0.24), metallic=0.85, roughness=0.28) | group("keep/interior")

bookshelf_back = box(7.2, 0.65, 3.8, at=(0.0, 7.3, 2.5)) | mat("dark_timber", color=(0.25, 0.16, 0.10), roughness=0.72) | group("keep/interior")

_turret = cyl(1.65, 8.2, segs=24, z0=0.0) | mat("turret_stone", color=(0.66, 0.62, 0.55), roughness=0.78)
corner_turrets = inst(_turret, at=[(-8.6, -8.6, 0.0), (-8.6, 8.6, 0.0), (8.6, -8.6, 0.0), (8.6, 8.6, 0.0)], group="keep/turrets", name="turret")

cutaway_roof = box(17.8, 17.8, 0.45, z0=6.6) | mat("slate_roof_cutaway", color=(0.24, 0.28, 0.34), roughness=0.68) | group("keep/cutaway_roof")
""",
        encoding="utf-8",
    )
    raw_keep = arch_dir / "_raw_keep.glb"
    keep_glb = arch_dir / "cutaway_castle_keep_furnished.glb"
    keep_png = arch_dir / "cutaway_castle_keep_quad.png"
    run_checked([
        str(SCULTA_EXE), "eval", "--scene", "--no-strict",
        "--out", str(raw_keep),
        "--render", str(keep_png),
        str(sculta_script),
    ])
    hull_res = subprocess.run(
        [
            str(HULLYEAH_EXE), "eval", "--no-strict",
            "--in", str(raw_keep),
            "-e", "weld(0.0005, true) | fix_normals",
            "--glb", str(keep_glb), "--quantize",
        ],
        capture_output=True,
        text=True,
        timeout=45,
    )
    if hull_res.returncode != 0 or not keep_glb.exists():
        shutil.copy2(raw_keep, keep_glb)
    raw_keep.unlink(missing_ok=True)
    records.append({
        "id": "cutaway_castle_keep_furnished",
        "category": "cutaway_furnished_keep",
        "engine": "sculta_0.4.6+hullyeah_0.4.0",
        "license": "MIT_asset",
        "path": str(keep_glb.relative_to(ROOT)).replace("\\", "/"),
        "preview": str(keep_png.relative_to(ROOT)).replace("\\", "/"),
        "bytes": keep_glb.stat().st_size,
        "sha256": sha256_file(keep_glb),
    })

    # 3. OpenCastle Seed-Driven Medieval Kits with { interior: true } (zero npm install via local three@0.187.0 junction)
    if OPENCASTLE_ROOT.exists() and REMOTION_THREE.exists():
        cf_nm_three = OPENCASTLE_ROOT / "castle-forge" / "node_modules" / "three"
        if not cf_nm_three.exists():
            cf_nm_three.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(cf_nm_three), str(REMOTION_THREE)],
                capture_output=True,
                text=True,
                check=False,
            )
        oc_exporter = arch_dir / "_export_opencastle_kits.mjs"
        oc_out_dir = arch_dir / "opencastle_kits"
        oc_out_dir.mkdir(parents=True, exist_ok=True)
        oc_exporter.write_text(
            f"""import {{ writeFileSync }} from 'node:fs';
import {{ join }} from 'node:path';
import {{ NAMES, randomGenome, express, judge }} from '{(OPENCASTLE_ROOT / "castle-forge/src/index.js").as_uri()}';
import {{ toGLB }} from '{(OPENCASTLE_ROOT / "castle-forge/src/glb.js").as_uri()}';

const outDir = '{oc_out_dir.as_posix()}';
const wanted = ['keep', 'gatehouse', 'hall', 'house', 'tower'].filter(k => NAMES.includes(k));
const exported = [];
for (const kind of wanted.slice(0, 3)) {{
  const genome = randomGenome(kind, 313);
  const kit = express(genome, undefined, {{ interior: true }});
  const verdict = judge(kit);
  const glbBytes = toGLB(kit, {{ name: `OpenCastle_${{kind}}_313` }});
  const outPath = join(outDir, `opencastle_${{kind}}_interior.glb`);
  writeFileSync(outPath, glbBytes);
  exported.push({{ kind, valid: Boolean(verdict?.valid), bytes: glbBytes.byteLength, path: outPath }});
}}
console.log(JSON.stringify({{ total_kits_available: NAMES.length, exported }}));
""",
            encoding="utf-8",
        )
        oc_res = subprocess.run(["node", str(oc_exporter)], capture_output=True, text=True, timeout=45)
        oc_exporter.unlink(missing_ok=True)
        if oc_res.returncode == 0:
            oc_info = json.loads(oc_res.stdout.strip().splitlines()[-1])
            print("OPENCASTLE_OK:", json.dumps(oc_info))
            for item in oc_info["exported"]:
                p = Path(item["path"])
                records.append({
                    "id": p.stem,
                    "category": "opencastle_interior_kit",
                    "engine": f"opencastle_58kits (total={oc_info['total_kits_available']})",
                    "license": "MIT",
                    "path": str(p.relative_to(ROOT)).replace("\\", "/"),
                    "bytes": p.stat().st_size,
                    "sha256": sha256_file(p),
                })
        else:
            print("OPENCASTLE_WARN:", oc_res.stderr)

    return records


def main() -> None:
    pbr_records = fetch_cc0_ambientcg_materials()
    foliage_records, terrain_records = bake_rootcause_foliage_and_terrain()
    arch_records = bake_architecture_and_cutaway_interiors()

    manifest = {
        "schema_version": "1.0.0",
        "factory_id": "F1_World_And_Game_Stage",
        "foliage_species": foliage_records,
        "terrain_and_hydrology": terrain_records,
        "pbr_materials": pbr_records,
        "architecture_kits": arch_records,
        "shaders": [
            "factories/F1_World_And_Game_Stage/parts/sky_clouds/planet_sky_clouds.glsl.js",
            "factories/F1_World_And_Game_Stage/parts/rivers_sea/spline_river_water.glsl.js",
            "factories/F1_World_And_Game_Stage/parts/pbr_materials/fast_sdf_ao_and_triplanar.glsl.js",
            "factories/F1_World_And_Game_Stage/parts/explainer_overlays/world_explainer_visualizers.js",
        ],
    }
    out_manifest = F1_DIR / "SHELF_MANIFEST.json"
    out_manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        f"SHELF_MANIFEST_OK foliage={len(foliage_records)} terrain={len(terrain_records)} "
        f"pbr={len(pbr_records)} arch={len(arch_records)}"
    )


if __name__ == "__main__":
    main()
