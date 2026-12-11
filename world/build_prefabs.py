import sys as _sys
from pathlib import Path as _Path
_R = _Path(__file__).resolve()
for _p in _R.parents:
    if (_p / "core" / "paths.py").is_file():
        if str(_p) not in _sys.path: _sys.path.insert(0, str(_p))
        break
from core import paths as _vph_paths
"""Build rich, organic & monumental Rust (Caulker + Sculta) prefabs for the Persistent Earth Game."""
from __future__ import annotations

import math
import shutil
import struct
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORLD_DIR = Path(__file__).resolve().parent
ASSETS = WORLD_DIR / "assets"
SFX_DIR = ASSETS / "sfx"
BIN = _vph_paths.tools_bin_dir()
CAULKER = BIN / "caulker.exe"
SCULTA = BIN / "sculta.exe"

# Navigable watertight interior room (for close-up interior explainer scenes)
STUDIO_CAULK = """# Two-Bay Navigable Explainer Lab (watertight LEAKS=0, verified doorway)
nav(capsule_r=0.38, capsule_h=1.8, max_step=0.32, eye_h=1.6, voxel=0.25)
atrium = room(14, 14, 7.0, wall=0.45, at=(0, 0), z0=0, mat=stone)
studio = attach(atrium, north, w=12, d=12, h=6.0, wall=0.40, door_w=3.8, door_h=4.0, arch_segs=8)
desk = box(3.6, 1.2, 0.95, at=(0, 14.5, 0.48), mat=brass)
spawn("p1", at=(0, -3.5, 0.2), angle=90, team=1)
goal("studio_desk", at=(0, 12.2, 0.2))
light("l_atrium", at=(0, 0, 5.8), light=360)
light("l_studio", at=(0, 13.0, 5.0), light=420)
assert leaks == 0
assert reachable("p1", "studio_desk")
"""

# Organic multi-crown cedar tree with exposed trunk + limbs (zero cone look!)
HERO_CEDAR_SCULTA = """# Organic Sculpted Mountain Cedar (exposed gnarled trunk + 7 asymmetric boughs)
trunk = cone(r0=0.48, r1=0.14, h=5.4, segs=8, z0=0.0) | mat("bark_cedar", color=(0.28, 0.18, 0.12), roughness=0.92)
limb1 = cone(r0=0.22, r1=0.06, h=2.6, segs=6, z0=0.0) | rot(0, 52, 20) | move(0.0, 0.0, 2.5) | mat("bark_cedar", color=(0.28, 0.18, 0.12), roughness=0.92)
limb2 = cone(r0=0.20, r1=0.06, h=2.4, segs=6, z0=0.0) | rot(48, 0, -30) | move(0.0, 0.0, 3.0) | mat("bark_cedar", color=(0.28, 0.18, 0.12), roughness=0.92)
b1 = sphere(2.05, segs=8, at=(-0.9, 0.4, 3.8)) | scale(1.15, 0.95, 0.58) | mat("pine_deep", color=(0.08, 0.24, 0.13), roughness=0.86)
b2 = sphere(1.90, segs=8, at=(1.05, -0.5, 4.2)) | scale(1.10, 1.05, 0.55) | mat("pine_deep", color=(0.08, 0.24, 0.13), roughness=0.86)
b3 = sphere(1.75, segs=8, at=(0.2, 1.1, 4.9)) | scale(1.0, 1.15, 0.56) | mat("pine_mid", color=(0.12, 0.32, 0.16), roughness=0.82)
b4 = sphere(1.65, segs=8, at=(-0.7, -0.8, 5.5)) | scale(1.12, 0.96, 0.58) | mat("pine_mid", color=(0.12, 0.32, 0.16), roughness=0.82)
b5 = sphere(1.45, segs=8, at=(0.6, 0.5, 6.2)) | scale(0.95, 1.08, 0.62) | mat("pine_sun", color=(0.17, 0.40, 0.19), roughness=0.78)
b6 = sphere(1.15, segs=7, at=(-0.2, -0.1, 7.1)) | scale(0.92, 0.92, 0.72) | mat("pine_sun", color=(0.17, 0.40, 0.19), roughness=0.78)
"""

# Massive cliffside bridge + Observatory Sanctuary + District Towers (AAA verticality & depth!)
MEGA_SANCTUARY_SCULTA = """# Monumental Valley Sanctuary Bridge + Twin Spires + Arch Pavilion + Cliff Terrace
_terrace_lo = cyl(36.0, 5.0, segs=16, z0=-4.5) | mat("granite", color=(0.14, 0.16, 0.20), roughness=0.88)
_terrace_hi = cyl(27.0, 2.2, segs=16, z0=0.0) | mat("slate_deck", color=(0.20, 0.22, 0.28), roughness=0.74)
terrace = _terrace_lo | add(_terrace_hi) | group("sanctuary/base")

# Great 5-span viaduct approach south -> north across the gorge
_pier = box(2.4, 2.4, 24.0, z0=-22.0) | mat("granite", color=(0.13, 0.14, 0.19), roughness=0.86)
viaduct_piers_l = inst(_pier, at=[(-4.2, -26.0 - i * 11.0, 0.0) for i in range(5)], group="sanctuary/viaduct", name="vp_l")
viaduct_piers_r = inst(_pier, at=[(4.2, -26.0 - i * 11.0, 0.0) for i in range(5)], group="sanctuary/viaduct", name="vp_r")
_road_seg = box(9.8, 11.4, 1.6, z0=0.6) | mat("slate_deck", color=(0.22, 0.24, 0.30), roughness=0.72)
_lamp = sphere(0.36, segs=10, z0=2.8) | mat("lantern_amber", color=(1.0, 0.76, 0.32), emissive=(4.0, 2.1, 0.55), roughness=0.2)
viaduct_deck = inst(_road_seg, at=[(0.0, -26.0 - i * 11.0, 0.0) for i in range(5)], group="sanctuary/viaduct", name="vdeck")
lamps_l = inst(_lamp, at=[(-4.3, -26.0 - i * 11.0, 0.0) for i in range(5)], group="sanctuary/viaduct", name="vlamp_l")
lamps_r = inst(_lamp, at=[(4.3, -26.0 - i * 11.0, 0.0) for i in range(5)], group="sanctuary/viaduct", name="vlamp_r")

# Grand Vaulted Observatory Hall + Twin 34m Spires flanking the Terrace
_hall = box(24.0, 18.0, 11.0, z0=2.2) | mat("stone_arch", color=(0.26, 0.28, 0.35), roughness=0.68)
_void = box(19.6, 20.0, 8.6, at=(0.0, -0.5, 6.4))
_arch = cyl(6.4, 22.0, segs=22, axis=y, at=(0.0, -7.0, 7.2))
hall_shell = _hall | cut(_void | add(_arch)) | group("sanctuary/hall")
_col = cyl(r=0.58, h=9.6, segs=14, z0=2.2) | mat("gold_trim", color=(0.86, 0.68, 0.30), metallic=0.78, roughness=0.28)
hall_cols_l = inst(_col, at=[(-8.4, -7.2 + i * 4.8, 0.0) for i in range(4)], group="sanctuary/hall", name="hcol_l")
hall_cols_r = inst(_col, at=[(8.4, -7.2 + i * 4.8, 0.0) for i in range(4)], group="sanctuary/hall", name="hcol_r")

# Towering Flanking Sanctuary Spires (38m total height -> massive vertical silhouette!)
_tower_body = cyl(r=3.4, h=22.0, segs=12, z0=2.0) | mat("stone_arch", color=(0.23, 0.25, 0.32), roughness=0.70)
_tower_cap = cone(r0=3.8, r1=0.15, h=14.0, segs=12, z0=24.0) | mat("slate_roof", color=(0.15, 0.20, 0.30), metallic=0.32, roughness=0.42)
_tower_proto = _tower_body | add(_tower_cap)
spires = inst(_tower_proto, at=[(-15.5, 4.0, 0.0), (15.5, 4.0, 0.0), (-14.5, -12.0, 0.0), (14.5, -12.0, 0.0)], group="sanctuary/spires", name="spire")

# Central Astrolabe Crown Ring high above the hall
halo_outer = torus(R=7.2, r=0.35, major=40, minor=14) | rot(66, 0, 0) | move(0, 2.0, 29.0) | mat("gold_trim", color=(0.98, 0.74, 0.24), metallic=0.90, roughness=0.20)
halo_core = sphere(1.4, segs=18, at=(0.0, 2.0, 29.0)) | mat("lantern_amber", color=(1.0, 0.78, 0.34), emissive=(4.6, 2.4, 0.7), roughness=0.16)
"""

# Background Metropolis Skyline Cluster (scattered across distant ridges for mega-world feel)
SKYLINE_TOWER_SCULTA = """# High-Density Sci-Fi/Monolith Skyscraper Cluster
_base = box(10.0, 10.0, 28.0, z0=0.0) | mat("tower_steel", color=(0.16, 0.20, 0.28), metallic=0.45, roughness=0.45)
_mid = box(7.6, 7.6, 18.0, z0=28.0) | mat("tower_steel", color=(0.18, 0.22, 0.32), metallic=0.50, roughness=0.40)
_crown = cone(r0=4.2, r1=0.2, h=12.0, segs=8, z0=46.0) | mat("gold_trim", color=(0.88, 0.68, 0.30), metallic=0.80, roughness=0.28)
_win1 = box(10.2, 6.0, 1.4, at=(0.0, 0.0, 18.0)) | mat("win_glow", color=(1.0, 0.78, 0.42), emissive=(2.8, 1.7, 0.6), roughness=0.2)
_win2 = box(7.8, 4.4, 1.2, at=(0.0, 0.0, 38.0)) | mat("win_glow", color=(0.35, 0.80, 1.0), emissive=(0.6, 1.9, 2.8), roughness=0.2)
tower = _base | add(_mid) | add(_crown) | add(_win1) | add(_win2)
"""


def build_all() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    SFX_DIR.mkdir(parents=True, exist_ok=True)

    caulk_src = WORLD_DIR / "studio_room.caulk"
    caulk_glb = ASSETS / "studio_room.glb"
    caulk_src.write_text(STUDIO_CAULK, encoding="utf-8")
    subprocess.run([str(CAULKER), "eval", "--strict", "--glb", str(caulk_glb), str(caulk_src)], check=True)

    for name, src_text in [
        ("hero_cedar", HERO_CEDAR_SCULTA),
        ("mega_sanctuary", MEGA_SANCTUARY_SCULTA),
        ("skyline_tower", SKYLINE_TOWER_SCULTA),
    ]:
        sc = WORLD_DIR / f"{name}.sculta"
        glb = ASSETS / f"{name}.glb"
        sc.write_text(src_text, encoding="utf-8")
        subprocess.run([str(SCULTA), "eval", "--scene", "--strict", "--pivot", "base", "--out", str(glb), str(sc)], check=True)

    cit_src = ROOT / "examples" / "massive_citadel_v2" / "web" / "assets" / "massive_citadel.glb"
    if cit_src.is_file():
        shutil.copy2(cit_src, ASSETS / "massive_citadel.glb")

    build_sanctuary_nebula_ply(ASSETS / "sanctuary_nebula.ply")


def build_sanctuary_nebula_ply(out_path: Path, count: int = 1400) -> None:
    """Write a deterministic binary 3DGS PLY nebula crown (SparkRenderer / 3DGRUT .ply compatible)."""
    SH_C0 = 0.28209479177387814
    header = (
        "ply\nformat binary_little_endian 1.0\n"
        f"element vertex {count}\n"
        "property float x\nproperty float y\nproperty float z\n"
        "property float nx\nproperty float ny\nproperty float nz\n"
        "property float f_dc_0\nproperty float f_dc_1\nproperty float f_dc_2\n"
        "property float opacity\n"
        "property float scale_0\nproperty float scale_1\nproperty float scale_2\n"
        "property float rot_0\nproperty float rot_1\nproperty float rot_2\nproperty float rot_3\n"
        "end_header\n"
    ).encode("ascii")

    buf = bytearray(header)
    for i in range(count):
        t = (i / count) * math.tau * 3.0
        strand = i % 2
        rad = 10.6 + 2.8 * math.sin(t * 2.0 + strand * math.pi) + ((i * 37) % 19) * 0.14
        x = math.cos(t + strand * math.pi) * rad
        y = 29.0 + math.sin(t * 1.5 + strand) * 2.4 + (((i * 13) % 11) - 5) * 0.18
        z = 2.0 + math.sin(t + strand * math.pi) * rad * 0.65
        if strand == 0:
            r, g, b = 1.0, 0.72, 0.24  # warm gold inner nebula
        else:
            r, g, b = 0.22, 0.78, 1.0  # crisp cyan outer aurora
        fdc0, fdc1, fdc2 = (r - 0.5) / SH_C0, (g - 0.5) / SH_C0, (b - 0.5) / SH_C0
        alpha = 0.34 if (i % 5) else 0.62
        opac = math.log(alpha / (1.0 - alpha))
        sc0 = math.log(0.26 + ((i * 7) % 10) * 0.035)
        sc1 = math.log(0.11 + ((i * 5) % 7) * 0.02)
        sc2 = math.log(0.11 + ((i * 3) % 7) * 0.02)
        ang = t * 0.5
        qw, qx, qy, qz = math.cos(ang), 0.0, math.sin(ang), 0.0
        buf.extend(struct.pack("<17f", x, y, z, 0.0, 1.0, 0.0, fdc0, fdc1, fdc2, opac, sc0, sc1, sc2, qw, qx, qy, qz))
    out_path.write_bytes(buf)


if __name__ == "__main__":
    build_all()
    print("MEGA_RUST_PREFABS_BUILT_OK")
