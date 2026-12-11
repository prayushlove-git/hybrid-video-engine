#!/usr/bin/env python3
"""Fail-closed post-render video QA gate & visual contact sheet generator."""
from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from PIL import Image, ImageDraw

from core import paths

FFMPEG = paths.ffmpeg_bin()
FFPROBE = paths.ffprobe_bin()


def _parse_fps(rate_str: str) -> float:
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        return float(num) / max(float(den), 1.0)
    return float(rate_str or 0.0)


def verify_video(
    video_path: Path,
    *,
    mode: str = "master",
    expected_frames: Optional[int] = None,
    expected_w: int = 1920,
    expected_h: int = 1080,
    expected_fps: float = 24.0,
    contact_sheet_path: Optional[Path] = None,
    tiles: int = 6,
) -> Dict[str, Any]:
    """Audit stream headers, pixel format, 48 kHz audio (required in `master` mode), luma/freeze frames, and emit PNG sheet."""
    if mode not in ("chunk", "master"):
        raise ValueError(f"Unsupported self_check mode={mode!r}; expected 'chunk' or 'master'")
    vp = Path(video_path)
    issues: List[str] = []
    if not vp.is_file() or vp.stat().st_size == 0:
        return {"verdict": "FAIL", "issues": [f"missing_or_empty:{vp}"], "metrics": {}, "video_path": str(vp)}

    probe = subprocess.run(
        [FFPROBE, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(vp)],
        capture_output=True, text=True, check=True,
    )
    info = json.loads(probe.stdout)
    streams = info.get("streams", [])
    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]

    if not v_streams:
        return {"verdict": "FAIL", "issues": ["no_video_stream"], "metrics": {}, "video_path": str(vp)}

    vs = v_streams[0]
    w, h = int(vs.get("width", 0)), int(vs.get("height", 0))
    pix_fmt = str(vs.get("pix_fmt", ""))
    fps = _parse_fps(str(vs.get("r_frame_rate", "0/1")))
    nb_frames_raw = vs.get("nb_frames")
    nb_frames = int(nb_frames_raw) if nb_frames_raw and str(nb_frames_raw).isdigit() else 0

    if (w, h) != (expected_w, expected_h):
        issues.append(f"resolution_mismatch:{w}x{h}!={expected_w}x{expected_h}")
    if pix_fmt != "yuv420p":
        issues.append(f"non_standard_pix_fmt:{pix_fmt}")
    if abs(fps - expected_fps) > 0.5:
        issues.append(f"fps_mismatch:{fps:.2f}!={expected_fps:.2f}")
    if expected_frames is not None and nb_frames and nb_frames != expected_frames:
        issues.append(f"frame_count_mismatch:{nb_frames}!={expected_frames}")

    audio_sr = None
    if a_streams:
        ast = a_streams[0]
        audio_sr = int(ast.get("sample_rate", 0))
        if audio_sr != 48000:
            issues.append(f"bad_audio_sample_rate:{audio_sr}!=48000")
    elif mode == "master":
        issues.append("missing_audio_stream_in_master")

    # Decode compact 320x180 frames to inspect black/static defects fast
    sw, sh = 320, 180
    raw_proc = subprocess.run(
        [FFMPEG, "-v", "error", "-i", str(vp), "-vf", f"scale={sw}:{sh}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True,
    )
    frame_bytes = sw * sh * 3
    total_decoded = len(raw_proc.stdout) // frame_bytes
    if total_decoded == 0:
        issues.append("zero_decoded_frames")
        return {"verdict": "FAIL", "issues": issues, "metrics": {}, "video_path": str(vp)}

    arr = np.frombuffer(raw_proc.stdout[: total_decoded * frame_bytes], dtype=np.uint8).reshape(total_decoded, sh, sw, 3)
    if expected_frames is not None and nb_frames == 0 and total_decoded != expected_frames:
        issues.append(f"frame_count_mismatch:{total_decoded}!={expected_frames}")

    lumas = arr.mean(axis=(1, 2, 3))
    black_count = int(np.sum(lumas < 8.0))
    if black_count > max(1, int(0.05 * total_decoded)):
        issues.append(f"black_frames:{black_count}/{total_decoded}")

    static_pct = 0.0
    if total_decoded >= 3:
        diffs = np.abs(arr[1:].astype(np.float32) - arr[:-1].astype(np.float32)).mean(axis=(1, 2, 3))
        static_count = int(np.sum(diffs < 0.25))
        static_pct = round(100.0 * static_count / len(diffs), 2)
        if static_pct > 55.0:
            issues.append(f"excess_static_frames_pct:{static_pct}")

    sheet_out = None
    if contact_sheet_path is not None:
        sheet_out = _render_contact_sheet(vp, total_decoded, tiles, Path(contact_sheet_path))

    metrics = {
        "width": w,
        "height": h,
        "pix_fmt": pix_fmt,
        "fps": round(fps, 3),
        "frames": nb_frames or total_decoded,
        "audio_sample_rate": audio_sr,
        "mean_luma": round(float(lumas.mean()), 2),
        "black_frames": black_count,
        "static_pct": static_pct,
        "size_kb": round(vp.stat().st_size / 1024.0, 2),
    }
    return {
        "verdict": "PASS" if not issues else "FAIL",
        "mode": mode,
        "issues": issues,
        "metrics": metrics,
        "contact_sheet": str(sheet_out) if sheet_out else None,
        "video_path": str(vp),
    }


def _render_contact_sheet(video_path: Path, total_frames: int, tiles: int, out_path: Path) -> Path:
    n_tiles = max(2, min(tiles, total_frames))
    indices = [int(round(i * (total_frames - 1) / max(n_tiles - 1, 1))) for i in range(n_tiles)]
    tw, th = 640, 360
    cols = 3
    rows = math.ceil(n_tiles / cols)
    sheet = Image.new("RGB", (tw * cols, th * rows), (12, 13, 18))
    draw = ImageDraw.Draw(sheet)

    for slot, fidx in enumerate(indices):
        raw = subprocess.run(
            [
                FFMPEG, "-v", "error", "-i", str(video_path),
                "-vf", f"select=eq(n\\,{fidx}),scale={tw}:{th}",
                "-vframes", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
            ],
            capture_output=True, check=True,
        ).stdout
        if len(raw) >= tw * th * 3:
            tile_im = Image.frombytes("RGB", (tw, th), raw[: tw * th * 3])
            r, c = divmod(slot, cols)
            x0, y0 = c * tw, r * th
            sheet.paste(tile_im, (x0, y0))
            draw.rectangle([x0 + 8, y0 + 8, x0 + 185, y0 + 34], fill=(10, 12, 16))
            draw.text((x0 + 16, y0 + 14), f"f={fidx} ({fidx/24.0:.2f}s)", fill=(245, 210, 110))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    return out_path


def main(argv: Optional[List[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="hybrid_engine check", description="Verify rendered video QA gates")
    parser.add_argument("video", help="Path to MP4/MOV video file")
    parser.add_argument("--frames", type=int, default=None)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--fps", type=float, default=24.0)
    parser.add_argument("--mode", choices=("chunk", "master"), default="master", help="QA mode: chunk allows silent beat renders; master requires 48 kHz audio")
    parser.add_argument("--sheet", default=None, help="Optional contact sheet PNG output path")
    args = parser.parse_args(argv)

    res = verify_video(
        Path(args.video),
        mode=args.mode,
        expected_frames=args.frames,
        expected_w=args.width,
        expected_h=args.height,
        expected_fps=args.fps,
        contact_sheet_path=Path(args.sheet) if args.sheet else None,
    )
    print(json.dumps(res, indent=2))
    return 0 if res["verdict"] == "PASS" else 1
