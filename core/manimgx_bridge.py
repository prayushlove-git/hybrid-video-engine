#!/usr/bin/env python3
"""ManimGX GPU transparent RGBA bridge bypassing ManimGX's CPU x264 +1-frame MP4 exporter."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Optional
from core import paths

FFMPEG = paths.ffmpeg_bin()


def render_manimgx_rgba_overlay(
    script_path: Path,
    out_mov: Path,
    *,
    scene_class: Optional[str] = None,
    width: int = 1920,
    height: int = 1080,
    fps: int = 24,
    total_frames: int = 48,
    env_params: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Stream exact `total_frames` of transparent RGBA from ManimGX GPU Scene -> lossless RGBA .mov."""
    mgx_py = paths.manimgx_python()
    if not mgx_py.is_file():
        raise FileNotFoundError(f"Optional ManimGX Python 3.14 venv missing at {mgx_py}")

    t0 = time.perf_counter()
    out_mov.parent.mkdir(parents=True, exist_ok=True)

    runner = f"""
import importlib.util, json, os, subprocess, sys
from manimgx import Scene, config
from manimgx.rendering.film import Cut

script = r'''{Path(script_path).resolve()}'''
spec = importlib.util.spec_from_file_location("user_manimgx_scene", script)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

cls_name = {repr(scene_class)}
scene_cls = getattr(mod, cls_name) if cls_name else next(
    v for v in vars(mod).values() if isinstance(v, type) and issubclass(v, Scene) and v is not Scene
)

W, H, FPS, N = {int(width)}, {int(height)}, {int(fps)}, {int(total_frames)}
config.pixel_width = W
config.pixel_height = H
config.frame_rate = FPS
config.background_opacity = 0.0

proc = subprocess.Popen(
    [r'''{FFMPEG}''', "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
     "-s", f"{{W}}x{{H}}", "-r", str(FPS), "-i", "-",
     "-c:v", "png", "-compression_level", "1", "-pix_fmt", "rgba", r'''{out_mov.resolve()}'''],
    stdin=subprocess.PIPE, stderr=subprocess.PIPE,
)
written = 0
draws = 0

def sink(frame):
    global written, draws
    draws += 1
    raw = bytes(frame.pixels())
    for _ in range(frame.repeat):
        if written >= N:
            raise Cut()
        proc.stdin.write(raw)
        written += 1
    if written >= N:
        raise Cut()

try:
    scene_cls().render(video=None, frames=sink)
except Cut:
    pass

# Pad holding last empty/transparent frame if animation ended slightly before N
if 0 < written < N:
    empty = bytes(W * H * 4)
    while written < N:
        proc.stdin.write(empty)
        written += 1

proc.stdin.close()
rc = proc.wait()
if rc != 0:
    raise RuntimeError(proc.stderr.read().decode("utf-8", errors="replace"))
print(json.dumps({{"frames_written": written, "unique_gpu_draws": draws}}))
"""
    env = os.environ.copy()
    if env_params:
        env["HYBRID_SCENE_PARAMS"] = json.dumps(env_params)

    with tempfile.NamedTemporaryFile("w", suffix="_mgx_runner.py", delete=False, encoding="utf-8") as tf:
        tf.write(runner)
        runner_path = Path(tf.name)

    try:
        proc = subprocess.run(
            [str(mgx_py), str(runner_path)],
            cwd=str(Path(script_path).parent),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        info = json.loads(proc.stdout.strip().splitlines()[-1])
    finally:
        runner_path.unlink(missing_ok=True)

    return {
        "frames_written": int(info["frames_written"]),
        "unique_gpu_draws": int(info["unique_gpu_draws"]),
        "wall_s": round(time.perf_counter() - t0, 3),
        "out_mov": str(out_mov),
    }
