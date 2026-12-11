"""RED/GREEN tests for content-addressed SHA-256 ChunkCache and AdaptiveTuner."""
from __future__ import annotations

from pathlib import Path

from core import adaptive_tuner, cache


def test_chunk_cache_invalidation_and_corrupt_receipt(tmp_path: Path) -> None:
    cdir = tmp_path / "cache"
    store = cache.ChunkCache(cdir)
    src = tmp_path / "castle.sculta"
    out = tmp_path / "castle.glb"
    src.write_text("box(1,1,1)", encoding="utf-8")
    out.write_bytes(b"glb-v1")

    k1 = store.compute_key("geo", {"strict": True}, [src])
    assert not store.is_hit("geo", k1, [out])

    store.record("geo", k1, [out], {"wall_s": 0.07})
    assert store.is_hit("geo", k1, [out])

    # Modify upstream input -> key changes -> cache miss
    src.write_text("box(2,2,2)", encoding="utf-8")
    k2 = store.compute_key("geo", {"strict": True}, [src])
    assert k2 != k1
    assert not store.is_hit("geo", k2, [out])

    # Output missing -> cache miss even with matching key
    out.unlink()
    assert not store.is_hit("geo", k1, [out])

    # Corrupt receipt JSON -> graceful miss without crashing
    out.write_bytes(b"glb-v1")
    (cdir / "geo.json").write_text("{corrupt", encoding="utf-8")
    assert not store.is_hit("geo", k1, [out])


def test_adaptive_tuner_strategy_escalation() -> None:
    profile = {"tier": "low_vram_4gb", "max_exr_pan_x": 0.010, "use_cuda": True, "pt_spp": 8}

    push_shot = {"type": "3d_shot", "max_pan_x": 0.008, "orbit_deg": 0.0, "dynamic_geometry": False}
    orbit_shot = {"type": "3d_shot", "max_pan_x": 0.035, "orbit_deg": 45.0, "dynamic_geometry": False}
    dyn_shot = {"type": "3d_shot", "max_pan_x": 0.0, "orbit_deg": 0.0, "dynamic_geometry": True}

    assert adaptive_tuner.select_strategy(push_shot, profile)["engine"] == "deep_exr_cuda"
    assert adaptive_tuner.select_strategy(orbit_shot, profile)["engine"] == "jolteon_realtime"
    assert adaptive_tuner.select_strategy(dyn_shot, profile)["engine"] == "jolteon_realtime"
