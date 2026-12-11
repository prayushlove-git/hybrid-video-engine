import sys as _sys
from pathlib import Path as _Path
_R = _Path(__file__).resolve()
for _p in _R.parents:
    if (_p / "core" / "paths.py").is_file():
        if str(_p) not in _sys.path: _sys.path.insert(0, str(_p))
        break
from core import paths as _vph_paths
#!/usr/bin/env python3
"""Chunked Orchestrator for Massive Cliffside Gothic Citadel (Rust 3D + Three.js GLSL + ManimGX RGBA + NVENC)."""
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


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    p = subprocess.run([str(c) for c in cmd], cwd=str(cwd) if cwd else None, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"Command failed (rc={p.returncode}): {' '.join(str(c) for c in cmd)}\nSTDOUT:\n{p.stdout[-1200:]}\nSTDERR:\n{p.stderr[-1200:]}")


def build_massive(proxy: bool = True, stills_only: bool = False) -> dict:
    t_start = time.perf_counter()
    base = Path(__file__).resolve().parent
    fps = 24
    w, h = (960, 540) if proxy else (1920, 1080)
    mode = "proxy" if proxy else "final"
    work = base / "build" / mode
    dist = base / "dist"
    assets_dir = base / "assets"
    web_dir = base / "web"
    work.mkdir(parents=True, exist_ok=True)
    dist.mkdir(parents=True, exist_ok=True)

    store = cache.ChunkCache(base / "build" / "cache")
    hw = adaptive_tuner.detect_hardware_tier()
    status, timings = {}, {}

    def _cached(cid: str, params: dict, inputs: list[Path], outputs: list[Path], fn) -> None:
        key = store.compute_key(cid, params, inputs)
        t0 = time.perf_counter()
        if store.is_hit(cid, key, outputs):
            status[cid] = "CACHED"
            timings[cid] = round(time.perf_counter() - t0, 3)
            return
        fn()
        dt = round(time.perf_counter() - t0, 3)
        store.record(cid, key, outputs, {"wall_s": dt})
        status[cid] = "BUILT"
        timings[cid] = dt

    # 1. Rust 3D Sculta GLB (shared with web/assets/)
    sculta_src = base / "massive_citadel.sculta"
    glb_out = assets_dir / "massive_citadel.glb"
    web_glb = web_dir / "assets" / "massive_citadel.glb"

    def _build_glb() -> None:
        assets_dir.mkdir(parents=True, exist_ok=True)
        web_glb.parent.mkdir(parents=True, exist_ok=True)
        _run([str(SCULTA), "eval", "--scene", "--strict", "--out", str(glb_out), str(sculta_src)])
        shutil.copy2(glb_out, web_glb)

    _cached("asset:sculta_massive", {"strict": True}, [sculta_src], [glb_out, web_glb], _build_glb)

    # Fast 6-stills check across all 9.0s (216f)
    if stills_only:
        st_dir = base / "stills_check"
        st_dir.mkdir(parents=True, exist_ok=True)
        _run([
            str(VPH_PIPE),
            "--html", str(web_dir / "index.html"),
            "--root", str(web_dir),
            "--dur", "9.0", "--fps", str(fps), "--width", str(w), "--height", str(h),
            "--stills", "0,42,86,130,172,215",
            "--out-dir", str(st_dir),
            "--audit-out", str(st_dir / "audit.json"),
        ])
        return {"status": "STILLS_OK", "stills_dir": str(st_dir), "audit": json.loads((st_dir / "audit.json").read_text(encoding="utf-8"))}

    # 2. 3 Modular Three.js + GLSL WebGL2 Chunks (`0..3s`, `3..6s`, `6..9s` = 216f)
    beats = [
        ("web_b1", 0.0, 3.0),
        ("web_b2", 3.0, 3.0),
        ("web_b3", 6.0, 3.0),
    ]
    web_inputs = [web_dir / "index.html", web_dir / "../../../shaders/cinema_shader_pack.js", web_glb]
    beat_mp4s: list[Path] = []
    for bid, t_off, dur_s in beats:
        bmp = work / f"{bid}.mp4"
        params_json = json.dumps({"tOffset": t_off, "totalDur": 9.0}, separators=(",", ":"))
        _cached(
            f"beat:{bid}:{mode}",
            {"w": w, "h": h, "fps": fps, "tOffset": t_off, "dur": dur_s, "cq": 16 if not proxy else 18},
            web_inputs,
            [bmp],
            lambda bm=bmp, pj=params_json, ds=dur_s: _run([
                str(VPH_PIPE),
                "--html", str(web_dir / "index.html"),
                "--root", str(web_dir),
                "--dur", str(ds), "--fps", str(fps), "--width", str(w), "--height", str(h),
                "--cq", "16" if not proxy else "18",
                "--params-json", pj,
                "--out", str(bm),
            ]),
        )
        beat_mp4s.append(bmp)

    # Concatenate the 3 Three.js camera beats cleanly into base 9.0s master
    base_cat = work / "web_concat.mp4"
    enc_flags = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "16", "-pix_fmt", "yuv420p"] if hw.get("use_cuda") else ["-c:v", "libx264", "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p"]
    _cached(
        f"concat:{mode}",
        {"w": w, "h": h, "fps": fps},
        beat_mp4s,
        [base_cat],
        lambda: _run([
            FFMPEG, "-y", "-v", "error",
            "-i", str(beat_mp4s[0]), "-i", str(beat_mp4s[1]), "-i", str(beat_mp4s[2]),
            "-filter_complex", "[0:v]setsar=1[v0];[1:v]setsar=1[v1];[2:v]setsar=1[v2];[v0][v1][v2]concat=n=3:v=1:a=0[v]",
            "-map", "[v]", "-r", str(fps), *enc_flags, str(base_cat),
        ]),
    )

    # 3. ManimGX GPU RGBA Vector Physics Overlay (`216 frames` = `9.0s`)
    hud_script = base / "massive_hud.py"
    hud_mov = work / "hud_rgba.mov"
    _cached(
        f"overlay:manimgx:{mode}",
        {"w": w, "h": h, "frames": 216, "fps": fps},
        [hud_script],
        [hud_mov],
        lambda: manimgx_bridge.render_manimgx_rgba_overlay(
            hud_script, hud_mov, scene_class="MassiveCitadelHUD", width=w, height=h, fps=fps, total_frames=216,
        ),
    )

    # 4. Audio Spine (`9.0s`, `-14.0 LUFS`, `48000 Hz` AAC)
    audio_m4a = work / "audio_spine.m4a"
    events = [
        {"t": 0.05, "freq": 55.0, "amp": 0.52},
        {"t": 2.20, "freq": 82.41, "amp": 0.42},
        {"t": 4.50, "freq": 110.0, "amp": 0.48},
        {"t": 6.80, "freq": 146.83, "amp": 0.50},
    ]
    _cached(
        f"audio:spine:{mode}",
        {"dur": 9.0, "events": events},
        [],
        [audio_m4a],
        lambda: audio_spine.build_clean_audio(events, audio_m4a, duration_s=9.0),
    )

    # 5. Final Overlay + Audio Mux (`NVENC`) + Fail-Closed QA
    out_mp4 = dist / f"massive_citadel_{mode}.mp4"
    sheet_png = dist / f"massive_citadel_{mode}_sheet.png"
    _cached(
        f"stitch:master:{mode}",
        {"w": w, "h": h, "fps": fps},
        [base_cat, hud_mov, audio_m4a],
        [out_mp4],
        lambda: _run([
            FFMPEG, "-y", "-v", "error",
            "-i", str(base_cat), "-i", str(hud_mov), "-i", str(audio_m4a),
            "-filter_complex", "[0:v][1:v]overlay=shortest=1:format=auto[v]",
            "-map", "[v]", "-map", "2:a", "-r", str(fps), *enc_flags, "-c:a", "copy", "-shortest", str(out_mp4),
        ]),
    )

    qa = self_check.verify_video(out_mp4, expected_frames=216, expected_w=w, expected_h=h, expected_fps=float(fps), contact_sheet_path=sheet_png, tiles=6)
    res = {
        "mode": mode,
        "video": str(out_mp4),
        "total_wall_s": round(time.perf_counter() - t_start, 3),
        "chunk_status": status,
        "chunk_timings_s": timings,
        "cache_hits": sum(1 for v in status.values() if v == "CACHED"),
        "qa": qa,
    }
    (dist / f"massive_citadel_{mode}_receipt.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    return res


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--proxy", action="store_true")
    parser.add_argument("--stills-only", action="store_true")
    args = parser.parse_args()
    out = build_massive(proxy=args.proxy, stills_only=args.stills_only)
    print(json.dumps(out, indent=2))
    return 0 if out.get("status") == "STILLS_OK" or out.get("qa", {}).get("verdict") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
