#!/usr/bin/env python3
"""Hardware-adaptive strategy router and live GPU micro-benchmarker."""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Optional

import bootstrap
from core import doctor, paths

REPO_ROOT = paths.engine_root()



def detect_hardware_tier() -> Dict[str, Any]:
    """Detect GPU VRAM, RAM, CUDA availability, and free disk space."""
    hw = doctor.check_hardware({"min_free_vram_mib": 2600, "max_gpu_temp_c": 80, "min_free_disk_gb": 15.0}, REPO_ROOT)
    gpu = hw.get("gpu", {})
    vram_free = float(gpu.get("free_mib", 0.0)) if "free_mib" in gpu else 0.0
    ram_gb, has_cuda = bootstrap._detect_ram_and_cuda()
    profile = bootstrap.classify_hardware_profile(vram_free, ram_gb, has_cuda)
    profile["free_vram_mib"] = vram_free
    profile["ram_gb"] = ram_gb
    profile["free_disk_gb"] = hw["free_disk_gb"]
    profile["gpu_temp_c"] = float(gpu.get("temp_c", 0.0))
    return profile


def select_strategy(shot_spec: Dict[str, Any], profile: Dict[str, Any]) -> Dict[str, Any]:
    """Pick cheapest engine able to satisfy shot motion without parallax streaks."""
    max_pan = abs(float(shot_spec.get("max_pan_x", 0.0)))
    orbit_deg = abs(float(shot_spec.get("orbit_deg", 0.0)))
    dynamic_geo = bool(shot_spec.get("dynamic_geometry", False))
    pan_limit = float(profile.get("max_exr_pan_x", 0.010))

    if dynamic_geo or orbit_deg > 1.5 or max_pan > pan_limit:
        return {
            "engine": "jolteon_realtime",
            "reason": "orbit_or_dynamic_geometry_exceeds_single_exr_parallax",
            "proxy_res": profile.get("proxy_res", [960, 540]),
            "final_res": profile.get("final_res", [1920, 1080]),
        }
    return {
        "engine": "deep_exr_cuda",
        "reason": "static_dolly_within_1pct_sky_peel_budget",
        "pt_spp": int(profile.get("pt_spp", 8)),
        "use_cuda": bool(profile.get("use_cuda", False)),
    }


def benchmark_render_ladder(
    sample_glb: Optional[Path] = None,
    out_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run a quick 6-frame 540p Vulkan probe to calibrate real GPU frame rate."""
    profile = detect_hardware_tier()
    jolteon = paths.tool_bin("jolteon")
    sculta = paths.tool_bin("sculta")
    if not jolteon.is_file():
        return {"hardware": profile, "bench": {"skipped": "jolteon.exe missing"}}

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(out_dir) if out_dir else Path(td)
        tmp.mkdir(parents=True, exist_ok=True)
        glb = sample_glb
        if glb is None or not glb.is_file():
            sc_path = tmp / "probe.sculta"
            sc_path.write_text('body = sphere(1.2, segs=24, z0=0.0) | mat("steel", color=(0.5,0.6,0.75), metallic=0.8, roughness=0.25)\n', encoding="utf-8")
            glb = tmp / "probe.glb"
            subprocess.run([str(sculta), "eval", "--scene", "--strict", "--out", str(glb), str(sc_path)], check=True, stdin=subprocess.DEVNULL, capture_output=True)

        t0 = time.perf_counter()
        proc = subprocess.run(
            [str(jolteon), "render", str(glb), "--backend", "gpu", "--mode", "realtime", "--res", "960x540", "--turntable-bench", "6", "--out", str(tmp / "probe_540p.png")],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True,
        )
        wall = round(time.perf_counter() - t0, 3)
        m = re.search(r"mean=([0-9.]+)ms", proc.stdout)
        mean_ms = float(m.group(1)) if m else round((wall * 1000.0) / 6.0, 2)
        return {
            "hardware": profile,
            "bench": {
                "probe_540p_6f_wall_s": wall,
                "measured_mean_ms_per_frame_540p": mean_ms,
                "stdout": proc.stdout.strip(),
            },
        }


def main(argv: Optional[list[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="hybrid_engine tune")
    parser.add_argument("--probe", action="store_true", help="Run live 6-frame GPU calibration probe")
    args = parser.parse_args(argv)
    out = benchmark_render_ladder() if args.probe else {"hardware": detect_hardware_tier()}
    print(json.dumps(out, indent=2))
    return 0
