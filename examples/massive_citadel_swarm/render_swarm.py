import sys as _sys
from pathlib import Path as _Path
_R = _Path(__file__).resolve()
for _p in _R.parents:
    if (_p / "core" / "paths.py").is_file():
        if str(_p) not in _sys.path: _sys.path.insert(0, str(_p))
        break
from core import paths as _vph_paths
#!/usr/bin/env python3
"""Chunked Swarm + Sprite-Stacking + Rain World Tentacle Climber Citadel Video Runner."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import adaptive_tuner, audio_spine, cache, manimgx_bridge, self_check  # noqa: E402

BIN_DIR = _vph_paths.tools_bin_dir()
SCULTA = BIN_DIR / "sculta.exe"
VPH_PIPE = BIN_DIR / "vph-pipe.exe"
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


def _run(cmd: list[str]) -> None:
    p = subprocess.run([str(c) for c in cmd], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"Command failed (rc={p.returncode}): {' '.join(str(c) for c in cmd)}\nSTDERR:\n{p.stderr[-1200:]}")


def build_swarm(proxy: bool = True) -> dict:
    t0 = time.perf_counter()
    base = Path(__file__).resolve().parent
    fps = 24
    w, h = (960, 540) if proxy else (1920, 1080)
    mode = "proxy" if proxy else "final"
    work = base / "build" / mode
    dist = base / "dist"
    web_dir = base / "web"
    work.mkdir(parents=True, exist_ok=True)
    dist.mkdir(parents=True, exist_ok=True)

    store = cache.ChunkCache(base / "build" / "cache")
    hw = adaptive_tuner.detect_hardware_tier()
    status, timings = {}, {}

    def _cached(cid: str, params: dict, inputs: list[Path], outputs: list[Path], fn) -> None:
        key = store.compute_key(cid, params, inputs)
        t1 = time.perf_counter()
        if store.is_hit(cid, key, outputs):
            status[cid] = "CACHED"
            timings[cid] = round(time.perf_counter() - t1, 3)
            return
        fn()
        dt = round(time.perf_counter() - t1, 3)
        store.record(cid, key, outputs, {"wall_s": dt})
        status[cid] = "BUILT"
        timings[cid] = dt

    # 1. Gargoyle GLB + 24-slice Sprite Stack Sheet
    g_src = base / "gargoyle.sculta"
    g_glb = base / "assets" / "gargoyle.glb"
    g_png = web_dir / "assets" / "gargoyle_stack.png"
    g_json = web_dir / "assets" / "gargoyle_stack.json"
    _cached(
        "asset:gargoyle_stack",
        {"layers": 24, "tile": 64},
        [g_src, base / "slice_sprite_stack.py"],
        [g_glb, g_png, g_json],
        lambda: (
            _run([str(SCULTA), "eval", "--scene", "--strict", "--out", str(g_glb), str(g_src)]),
            _run([sys.executable, str(base / "slice_sprite_stack.py")]),
        ),
    )

    # 2. Three WebGL2 + Verlet + Swarm Chunks (`0..3s`, `3..6s`, `6..9s`)
    web_inputs = [web_dir / "index.html", web_dir / "../../../shaders/cinema_shader_pack.js", web_dir / "assets" / "massive_citadel.glb", g_png]
    beat_mp4s: list[Path] = []
    for bid, t_off, dur_s in [("web_b1", 0.0, 3.0), ("web_b2", 3.0, 3.0), ("web_b3", 6.0, 3.0)]:
        bmp = work / f"{bid}.mp4"
        pj = json.dumps({"tOffset": t_off, "totalDur": 9.0}, separators=(",", ":"))
        _cached(
            f"beat:{bid}:{mode}",
            {"w": w, "h": h, "fps": fps, "tOffset": t_off, "dur": dur_s},
            web_inputs,
            [bmp],
            lambda b=bmp, p=pj, d=dur_s: _run([
                str(VPH_PIPE), "--html", str(web_dir / "index.html"), "--root", str(web_dir),
                "--dur", str(d), "--fps", str(fps), "--width", str(w), "--height", str(h),
                "--cq", "18" if proxy else "16", "--params-json", p, "--out", str(b),
            ]),
        )
        beat_mp4s.append(bmp)

    enc = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "17", "-pix_fmt", "yuv420p"] if hw.get("use_cuda") else ["-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p"]
    base_cat = work / "web_concat.mp4"
    _cached(
        f"concat:{mode}",
        {"w": w, "h": h, "fps": fps},
        beat_mp4s,
        [base_cat],
        lambda: _run([
            FFMPEG, "-y", "-v", "error", "-i", str(beat_mp4s[0]), "-i", str(beat_mp4s[1]), "-i", str(beat_mp4s[2]),
            "-filter_complex", "[0:v]setsar=1[v0];[1:v]setsar=1[v1];[2:v]setsar=1[v2];[v0][v1][v2]concat=n=3:v=1:a=0[v]",
            "-map", "[v]", "-r", str(fps), *enc, str(base_cat),
        ]),
    )

    # 3. ManimGX Physics Overlay (`216 frames`)
    hud_script = base / "swarm_physics_hud.py"
    hud_mov = work / "swarm_hud_rgba.mov"
    _cached(
        f"overlay:manimgx:{mode}",
        {"w": w, "h": h, "frames": 216, "fps": fps},
        [hud_script],
        [hud_mov],
        lambda: manimgx_bridge.render_manimgx_rgba_overlay(hud_script, hud_mov, scene_class="SwarmPhysicsHUD", width=w, height=h, fps=fps, total_frames=216),
    )

    # 4. Audio Spine (`9.0s`, `-14.0 LUFS`, `48000 Hz` AAC)
    audio_m4a = work / "audio_spine.m4a"
    events = [{"t": 0.05, "freq": 55.0, "amp": 0.50}, {"t": 3.0, "freq": 82.41, "amp": 0.45}, {"t": 6.0, "freq": 110.0, "amp": 0.52}]
    _cached(
        f"audio:spine:{mode}",
        {"dur": 9.0, "events": events},
        [],
        [audio_m4a],
        lambda: audio_spine.build_clean_audio(events, audio_m4a, duration_s=9.0),
    )

    # 5. Final Stitch + QA
    out_mp4 = dist / f"citadel_swarm_{mode}.mp4"
    sheet_png = dist / f"citadel_swarm_{mode}_sheet.png"
    _cached(
        f"stitch:master:{mode}",
        {"w": w, "h": h, "fps": fps},
        [base_cat, hud_mov, audio_m4a],
        [out_mp4],
        lambda: _run([
            FFMPEG, "-y", "-v", "error", "-i", str(base_cat), "-i", str(hud_mov), "-i", str(audio_m4a),
            "-filter_complex", "[0:v][1:v]overlay=shortest=1:format=auto[v]",
            "-map", "[v]", "-map", "2:a", "-r", str(fps), *enc, "-c:a", "copy", "-shortest", str(out_mp4),
        ]),
    )
    qa = self_check.verify_video(out_mp4, expected_frames=216, expected_w=w, expected_h=h, expected_fps=float(fps), contact_sheet_path=sheet_png, tiles=6)
    res = {"mode": mode, "video": str(out_mp4), "total_wall_s": round(time.perf_counter() - t0, 3), "chunk_status": status, "chunk_timings_s": timings, "qa": qa}
    (dist / f"citadel_swarm_{mode}_receipt.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    return res


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--proxy", action="store_true")
    args = p.parse_args()
    out = build_swarm(proxy=args.proxy)
    print(json.dumps(out, indent=2))
    raise SystemExit(0 if out["qa"]["verdict"] == "PASS" else 1)
