"""TDD tests for GitHub bootstrapper and hardware tier classification."""
from __future__ import annotations

import bootstrap


def test_classify_hardware_profile_tiers() -> None:
    low_4gb = bootstrap.classify_hardware_profile(vram_free_mb=3600, ram_gb=16.0, has_cuda=True)
    assert low_4gb["tier"] == "low_vram_4gb"
    assert low_4gb["concurrency"] == 1
    assert low_4gb["proxy_res"] == [960, 540]
    assert low_4gb["final_res"] == [1920, 1080]
    assert low_4gb["pt_spp"] == 8

    mid_8gb = bootstrap.classify_hardware_profile(vram_free_mb=7200, ram_gb=32.0, has_cuda=True)
    assert mid_8gb["tier"] == "mid_vram_8gb"
    assert mid_8gb["pt_spp"] >= 16

    cpu_only = bootstrap.classify_hardware_profile(vram_free_mb=0, ram_gb=8.0, has_cuda=False)
    assert cpu_only["tier"] == "cpu_fallback"
    assert cpu_only["use_cuda"] is False


def test_run_bootstrap_check_only_structure(tmp_path) -> None:
    res = bootstrap.run_bootstrap(
        non_interactive=True,
        check_only=True,
        only_ids=["ffmpeg-nvenc", "cinema-shader-pack"],
        profile_out=tmp_path / "hardware_profile.json",
    )
    assert set(["ready", "tier", "hardware_profile", "checks", "setup_steps", "missing_required", "missing_optional"]).issubset(res.keys())
    assert len(res["checks"]) == 2
    assert (tmp_path / "hardware_profile.json").exists()
