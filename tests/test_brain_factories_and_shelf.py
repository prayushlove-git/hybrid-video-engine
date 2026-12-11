import json
import subprocess
from pathlib import Path
import pytest

from core import paths

ROOT = paths.engine_root()
FACTORIES_DIR = ROOT / "factories"
REGISTRY_PATH = FACTORIES_DIR / "FACTORY_REGISTRY.json"
ROUTER_SKILL = ROOT / "skills" / "video-factory-router" / "SKILL.md"
VPH_PIPE = paths.tool_bin("vph-pipe")
ROOTCAUSE_EXE = paths.tool_bin("rootcause")


def test_factory_registry_and_router_skill():
    assert REGISTRY_PATH.exists(), "FACTORY_REGISTRY.json missing"
    data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    factory_ids = [f["id"] for f in data["factories"]]
    assert factory_ids == [
        "F1_World_And_Game_Stage",
        "F2_Simulation_And_Society_Arena",
        "F3_Science_Math_And_Mechanisms",
        "F4_Editorial_Docu_And_Motion",
        "F5_NVENC_Post_Audio_QA",
    ]
    role_ids = [r["id"] for r in data["community_roles"]]
    assert role_ids == [
        "planner_cortex",
        "builder_actuator",
        "ledger_accountant",
        "hygiene_janitor",
    ]
    assert len(data["brain_lookup_order"]) == 4

    assert ROUTER_SKILL.exists(), "Local video-factory-router SKILL.md missing"
    assert ROUTER_SKILL.stat().st_size <= 4000, "Router skill exceeds compact token budget"

    from factories.brain_router import route_video_request

    assert route_video_request("Zoom from space orbit through volumetric clouds into castle room")["primary_factory"] == "F1_World_And_Game_Stage"
    assert route_video_request("2.5D PixelFX multi-agent crowd survival arena simulation")["primary_factory"] == "F2_Simulation_And_Society_Arena"
    assert route_video_request("ManimGX differential equation and planetary gear cutaway")["primary_factory"] == "F3_Science_Math_And_Mechanisms"
    assert route_video_request("GSAP revenue chart and archival documentary")["primary_factory"] == "F4_Editorial_Docu_And_Motion"
    assert route_video_request("Librosa beat sync -14 LUFS audio remux and FFmpeg NVENC concat")["primary_factory"] == "F5_NVENC_Post_Audio_QA"


@pytest.mark.skipif(not VPH_PIPE.is_file(), reason="Optional compiled Rust binary vph-pipe not built in clean-room")
def test_vph_pipe_jpeg_fast_mode(tmp_path: Path):
    help_res = subprocess.run([str(VPH_PIPE), "--help"], capture_output=True, text=True, timeout=15)
    assert help_res.returncode == 0
    assert "--pipe-format" in help_res.stdout
    assert "--jpeg-quality" in help_res.stdout

    html = tmp_path / "mini.html"
    html.write_text(
        """<!doctype html><html><body style="margin:0;background:#0b132b">
        <canvas id="c" width="640" height="360"></canvas>
        <script>
        const ctx = document.getElementById('c').getContext('2d');
        window.renderAt = (t) => {
          ctx.fillStyle = '#142038'; ctx.fillRect(0,0,640,360);
          ctx.fillStyle = '#f59e0b'; ctx.fillRect(40 + t*120, 120, 140, 90);
        };
        window.renderAt(0);
        </script></body></html>""",
        encoding="utf-8",
    )
    out_mp4 = tmp_path / "fast_jpeg.mp4"
    audit_json = tmp_path / "audit.json"
    res = subprocess.run(
        [
            str(VPH_PIPE),
            "--html", str(html),
            "--dur", "1.0",
            "--fps", "24",
            "--width", "640",
            "--height", "360",
            "--pipe-format", "jpeg",
            "--jpeg-quality", "95",
            "--out", str(out_mp4),
            "--audit-out", str(audit_json),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert res.returncode == 0, f"vph-pipe jpeg failed: {res.stderr}"
    assert out_mp4.exists() and out_mp4.stat().st_size > 2000
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=codec_name,pix_fmt,width,height,r_frame_rate,nb_frames",
            "-of", "json", str(out_mp4),
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert probe.returncode == 0
    stream = json.loads(probe.stdout)["streams"][0]
    assert stream["codec_name"] == "h264"
    assert stream["pix_fmt"] == "yuv420p"
    assert stream["width"] == 640 and stream["height"] == 360
    assert stream["r_frame_rate"] == "24/1"
    assert int(stream["nb_frames"]) == 24


def test_factory1_co_located_shelf_and_rootcause():
    if ROOTCAUSE_EXE.is_file():
        rc_help = subprocess.run([str(ROOTCAUSE_EXE), "spec"], capture_output=True, text=True, timeout=15)
        assert rc_help.returncode == 0 and "Rootcause v0.1.0" in rc_help.stdout

    f1_parts = FACTORIES_DIR / "F1_World_And_Game_Stage" / "parts"
    for sub in (
        "sky_clouds",
        "rivers_sea",
        "trees_bushes",
        "pbr_materials",
        "architecture_interiors",
        "explainer_overlays",
    ):
        assert (f1_parts / sub).is_dir(), f"Missing F1 shelf folder: {sub}"

    manifest_path = FACTORIES_DIR / "F1_World_And_Game_Stage" / "SHELF_MANIFEST.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest["foliage_species"]) >= 5
    assert len(manifest["pbr_materials"]) >= 4
    assert len(manifest["architecture_kits"]) >= 2

    # Baked .glb binaries are built on demand via bake_factory1_shelf.py (not committed to Git)
    for item in manifest["foliage_species"] + manifest["architecture_kits"]:
        glb = ROOT / item["path"]
        if glb.is_file():
            assert glb.read_bytes()[:4] == b"glTF", f"Invalid GLB header: {glb}"

    for sh_rel in (
        "factories/F1_World_And_Game_Stage/parts/sky_clouds/planet_sky_clouds.glsl.js",
        "factories/F1_World_And_Game_Stage/parts/rivers_sea/spline_river_water.glsl.js",
        "factories/F1_World_And_Game_Stage/parts/pbr_materials/fast_sdf_ao_and_triplanar.glsl.js",
    ):
        sh_file = ROOT / sh_rel
        assert sh_file.exists(), f"Missing shader module: {sh_rel}"
        src = sh_file.read_text(encoding="utf-8")
        assert "Date.now" not in src and "Math.random" not in src
        assert "uTime" in src or "ao4TapSDF" in src

    vendor = ROOT / "world" / "vendor"
    for vfile in ("Sky.js", "Water.js", "KTX2Loader.js", "meshopt_decoder.module.js"):
        assert (vendor / vfile).exists(), f"Missing vendored Three r187 module: {vfile}"
