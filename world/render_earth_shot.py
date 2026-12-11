#!/usr/bin/env python3
"""Render a continuous Orbit-to-Studio-Doorway 24fps film shot directly from the Persistent Earth Game."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import adaptive_tuner, cache, paths, self_check  # noqa: E402

WORLD_DIR = Path(__file__).resolve().parent
VPH_PIPE = paths.tool_bin("vph-pipe")
FFMPEG = paths.ffmpeg_bin()


def _run(cmd: list[str]) -> None:
    p = subprocess.run([str(c) for c in cmd], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"Failed (rc={p.returncode}): {' '.join(map(str, cmd))}\n{p.stderr[-1200:]}")


def run_director_shot(*, proxy: bool = True, stills_only: bool = False) -> dict:
    t0 = time.perf_counter()
    cfg = json.loads((WORLD_DIR / "earth_world.json").read_text(encoding="utf-8"))
    shot = cfg["director_shot"]
    dur_s = float(shot.get("duration_sec", 6.0))
    fps = int(shot.get("fps", 24))
    frames = int(round(dur_s * fps))
    w, h = (960, 540) if proxy else (1920, 1080)
    mode = "proxy" if proxy else "final"

    # Stage 1: Rust Prefabs verified via build_prefabs.py
    _run([sys.executable, str(WORLD_DIR / "build_prefabs.py")])

    if stills_only:
        stills_dir = WORLD_DIR / "build" / "stills"
        audit_json = WORLD_DIR / "build" / "stills_audit.json"
        _run([
            str(VPH_PIPE),
            "--html", str(WORLD_DIR / "index.html"),
            "--root", str(ROOT),
            "--dur", str(dur_s),
            "--fps", str(fps),
            "--width", str(w),
            "--height", str(h),
            "--stills", f"0,{frames // 3},{(2 * frames) // 3},{frames - 1}",
            "--out-dir", str(stills_dir),
            "--audit-out", str(audit_json),
            "--params-json", '{"capture":1}',
        ])
        return json.loads(audit_json.read_text(encoding="utf-8"))

    # Stage 2: Mix SFX-Vault stems via two-pass linear loudnorm -> 48kHz AAC
    from core import audio_spine

    dist = WORLD_DIR / "dist"
    work = WORLD_DIR / "build" / mode
    dist.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)

    riser = WORLD_DIR / "assets" / "sfx" / "orbit_riser.wav"
    impact = WORLD_DIR / "assets" / "sfx" / "ground_impact.wav"
    mixed_m4a = work / "earth_audio_48k.m4a"
    mix_src_args = ["-i", str(riser), "-i", str(impact)]
    mix_prefix = (
        f"[0:a]adelay=200|200,apad=whole_dur={dur_s:.3f}[a0];"
        f"[1:a]adelay=3600|3600,apad=whole_dur={dur_s:.3f}[a1];"
        "[a0][a1]amix=inputs=2:normalize=0"
    )
    ln_chain, _ = audio_spine.build_two_pass_loudnorm_filter(mix_src_args, filter_prefix=mix_prefix)
    _run([
        FFMPEG, "-y", "-v", "error",
        *mix_src_args,
        "-filter_complex", f"{mix_prefix},{ln_chain}[outa]",
        "-map", "[outa]", "-t", f"{dur_s:.3f}", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k", str(mixed_m4a),
    ])

    # Stage 3: Render Continuous Space-to-Studio-Room Shot via vph-pipe.exe
    raw_mp4 = work / f"raw_{mode}.mp4"
    out_mp4 = dist / f"earth_shot_{mode}.mp4"
    sheet_png = dist / f"earth_shot_{mode}_sheet.png"

    store = cache.ChunkCache(WORLD_DIR / "build" / "cache")
    inputs = [
        WORLD_DIR / "index.html",
        WORLD_DIR / "earth_world.json",
        ROOT / "factories" / "F1_World_And_Game_Stage" / "SHELF_MANIFEST.json",
        ROOT / "factories" / "F1_World_And_Game_Stage" / "parts" / "sky_clouds" / "planet_sky_clouds.glsl.js",
        ROOT / "factories" / "F1_World_And_Game_Stage" / "parts" / "rivers_sea" / "spline_river_water.glsl.js",
        ROOT / "factories" / "F1_World_And_Game_Stage" / "parts" / "pbr_materials" / "fast_sdf_ao_and_triplanar.glsl.js",
        WORLD_DIR / "assets" / "skyline_tower.glb",
        ROOT / "shaders" / "cinema_shader_pack.js",
    ]
    key = store.compute_key(f"earth_shot:{mode}", {"w": w, "h": h, "fps": fps, "dur": dur_s, "pipe": "jpeg95"}, inputs)
    if not store.is_hit(f"earth_shot:{mode}", key, [raw_mp4]):
        _run([
            str(VPH_PIPE),
            "--html", str(WORLD_DIR / "index.html"),
            "--root", str(ROOT),
            "--dur", str(dur_s),
            "--fps", str(fps),
            "--width", str(w),
            "--height", str(h),
            "--pipe-format", "jpeg",
            "--jpeg-quality", "95",
            "--cq", "18" if proxy else "16",
            "--params-json", '{"capture":1}',
            "--out", str(raw_mp4),
        ])
        store.record(f"earth_shot:{mode}", key, [raw_mp4], {"w": w, "h": h})

    hw = adaptive_tuner.detect_hardware_tier()
    enc = ["-c:v", "copy"]
    _run([
        FFMPEG, "-y", "-v", "error",
        "-i", str(raw_mp4), "-i", str(mixed_m4a),
        *enc, "-c:a", "copy", "-shortest", str(out_mp4),
    ])
    qa = self_check.verify_video(out_mp4, expected_frames=frames, expected_w=w, expected_h=h, expected_fps=float(fps), contact_sheet_path=sheet_png, tiles=6)
    res = {"mode": mode, "video": str(out_mp4), "wall_s": round(time.perf_counter() - t0, 3), "qa": qa}
    (dist / f"earth_shot_{mode}_receipt.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    return res


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--final", action="store_true")
    p.add_argument("--stills", action="store_true")
    args = p.parse_args()
    out = run_director_shot(proxy=not args.final, stills_only=args.stills)
    print(json.dumps(out, indent=2))
    status = out.get("status") if args.stills else out["qa"]["verdict"]
    raise SystemExit(0 if status == "PASS" else 1)
