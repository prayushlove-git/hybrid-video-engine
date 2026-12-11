"""Verification tests for Persistent Earth Game schema and Rust Caulker/Sculta prefabs."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
import pytest

from core import paths

ROOT = paths.engine_root()
WORLD_DIR = ROOT / "world"


def test_earth_world_json_contract() -> None:
    cfg = json.loads((WORLD_DIR / "earth_world.json").read_text(encoding="utf-8"))
    assert cfg["planet"]["radius_m"] > 10000.0
    assert len(cfg["studios"]) >= 3
    ids = {s["id"] for s in cfg["studios"]}
    assert cfg["director_shot"]["target_studio_id"] in ids


@pytest.mark.skipif(
    not (paths.tool_bin("caulker").is_file() and paths.tool_bin("sculta").is_file()),
    reason="Optional compiled Rust 3D tools (caulker/sculta) not built in clean-room",
)
def test_rust_caulker_and_sculta_prefabs_build_cleanly() -> None:
    proc = subprocess.run(
        [sys.executable, str(WORLD_DIR / "build_prefabs.py")],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    for name in ("studio_room.glb", "hero_cedar.glb", "mega_sanctuary.glb", "skyline_tower.glb"):
        assert (WORLD_DIR / "assets" / name).stat().st_size > 1024


def test_step2a_quadtree_batched_mesh_and_skill_present() -> None:
    html = (WORLD_DIR / "index.html").read_text(encoding="utf-8")
    for marker in (
        "updateCubeSphereQuadtree",
        "THREE.BatchedMesh",
        "perObjectFrustumCulled",
        "sdWindBox",
        "uExposure",
    ):
        assert marker in html, f"Missing Step 2A marker in world/index.html: {marker}"

    canonical_skill = ROOT / "skills" / "game-scale-world-engine" / "SKILL.md"
    skill = canonical_skill.read_text(encoding="utf-8")
    assert "Cube-Sphere Quadtree" in skill and "BatchedMesh" in skill


def test_multi_pin_registry_and_3_tier_portals() -> None:
    cfg = json.loads((WORLD_DIR / "earth_world.json").read_text(encoding="utf-8"))
    assert len(cfg["studios"]) >= 8
    html = (WORLD_DIR / "index.html").read_text(encoding="utf-8")
    for hook in ("_ensureHub", "VideoTexture", "portalOverlay", "/api/save_world"):
        assert hook in html, f"Missing 3-tier hook: {hook}"

    from world import world_server

    for s in cfg["studios"]:
        assert s.get("prefab_glb"), f"Missing prefab_glb field in studio {s.get('id')}"
        glb = ROOT / s["prefab_glb"].lstrip("/")
        if glb.is_file():
            assert glb.read_bytes()[:4] == b"glTF"
        for field in ("video_url", "portal_url"):
            url = s[field]
            assert isinstance(url, str) and len(url) > 0
            if not any(url.startswith(p) for p in world_server.MEDIA_ROOTS):
                cand = ROOT / url.lstrip("/")
                if url.startswith("/world/") and url.endswith((".html", ".md")):
                    assert cand.is_file(), f"Missing workspace asset: {url}"


def test_world_server_range_traversal_and_dual_vault_sync(tmp_path: Path, monkeypatch) -> None:
    import threading
    import urllib.request
    from world import world_server

    # Serve isolated synthetic media fixture inside tmp_path (zero host Desktop coupling)
    sample_media = tmp_path / "fixture.bin"
    sample_media.write_bytes(bytes(range(256)))
    monkeypatch.setitem(world_server.MEDIA_ROOTS, "/media/desktop/", tmp_path)

    # Path traversal guard
    base = world_server.MEDIA_ROOTS["/media/desktop/"]
    assert world_server._safe_resolve(base, "../../Windows/win.ini") is None

    # Vault sync test in isolated tmp_path
    cfg = json.loads((WORLD_DIR / "earth_world.json").read_text(encoding="utf-8"))
    primary = tmp_path / "earth_world.json"
    v1, v2 = tmp_path / "v1", tmp_path / "v2"
    saved = world_server.sync_world_and_vaults(cfg, primary_path=primary, vaults=(v1, v2))
    assert len(saved) == 3
    assert (v1 / "projects_catalog.json").is_file() and (v2 / "earth_world.json").is_file()

    # Live HTTP server check (port=0) for index + Range 206 media
    srv = world_server.ThreadingServer(("127.0.0.1", 0), world_server.EarthStudioHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/world/index.html", timeout=5) as r:
            assert r.status == 200 and b"portalOverlay" in r.read()
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/media/desktop/fixture.bin",
            headers={"Range": "bytes=0-63"},
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            assert r.status == 206 and len(r.read()) == 64
    finally:
        srv.shutdown()
        srv.server_close()


def test_spark_gaussian_splat_integration_present() -> None:
    ply = WORLD_DIR / "assets" / "sanctuary_nebula.ply"
    if ply.is_file():
        assert ply.stat().st_size > 80_000
    assert (WORLD_DIR / "vendor" / "Pass.js").is_file()
    html = (WORLD_DIR / "index.html").read_text(encoding="utf-8")
    for tok in ("@sparkjsdev/spark", "SparkRenderer", "SplatMesh", "splat_url"):
        assert tok in html, f"Missing Spark 3DGS token: {tok}"
    assert "sanctuary_nebula.ply" in (WORLD_DIR / "earth_world.json").read_text(encoding="utf-8")


def test_factory1_real_world_and_cutaway_interior_assembly() -> None:
    html = (WORLD_DIR / "index.html").read_text(encoding="utf-8")
    for tok in (
        "PLANET_SKY_CLOUDS_GLSL",
        "SPLINE_RIVER_WATER_GLSL",
        "FAST_SDF_AO_AND_TRIPLANAR_GLSL",
        "createAcUnityCrowdRings",
        "createSdfWindBoxGizmo",
        "scots_pine.glb",
        "alpine_shrub.glb",
        "Grass004_1K-JPG_Color.jpg",
        "Rock030_1K-JPG_Color.jpg",
        "PavingStones138_1K-JPG_Color.jpg",
        "cutaway_roof",
    ):
        assert tok in html, f"Missing Factory 1 world assembly integration: {tok}"

    # Ensure zoom-in never auto-hijacks the 3D scene with an iframe popup
    assert "state.autoEnteredId !== sn.st.id" not in html, "Old auto-iframe hijack still present on zoom-in!"

    render_py = (WORLD_DIR / "render_earth_shot.py").read_text(encoding="utf-8")
    assert "--pipe-format" in render_py and "jpeg" in render_py

    cfg = json.loads((WORLD_DIR / "earth_world.json").read_text(encoding="utf-8"))
    delhi = cfg["studios"][0]
    assert "cutaway_castle_keep_furnished.glb" in delhi["prefab_glb"]
    assert "opencastle_keep_interior.glb" in delhi.get("opencastle_keep_glb", "")
    assert "caulker_sealed_explainer_hall.glb" in delhi.get("caulker_hall_glb", "")
