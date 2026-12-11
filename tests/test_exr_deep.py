"""TDD tests for pure-Python OpenEXR 2.0 reader & Sky-Peel Deep-EXR compositor."""
from __future__ import annotations

import json
import struct
import subprocess
from pathlib import Path

import numpy as np
import pytest

from core import exr_deep


def _write_minimal_exr(path: Path, width: int, height: int) -> None:
    """Write a valid uncompressed scanline OpenEXR 2.0 matching Jolteon channel schema."""
    channels = ["A", "B", "CryptoObject00.R", "G", "R", "Z", "normal.Z"]
    ch_bytes = bytearray()
    for name in channels:
        ch_bytes.extend(name.encode("ascii") + b"\x00")
        ptype = 2 if name in ("Z", "CryptoObject00.R") else 1  # f32 vs f16
        ch_bytes.extend(struct.pack("<iB3xii", ptype, 0, 1, 1))
    ch_bytes.extend(b"\x00")

    def _attr(name: str, atype: str, val: bytes) -> bytes:
        return name.encode("ascii") + b"\x00" + atype.encode("ascii") + b"\x00" + struct.pack("<I", len(val)) + val

    header = bytearray(b"\x76\x2f\x31\x01")
    header.extend(struct.pack("<I", 2))
    header.extend(_attr("channels", "chlist", bytes(ch_bytes)))
    header.extend(_attr("compression", "compression", b"\x00"))
    dw = struct.pack("<4i", 0, 0, width - 1, height - 1)
    header.extend(_attr("dataWindow", "box2i", dw))
    header.extend(_attr("displayWindow", "box2i", dw))
    header.extend(_attr("lineOrder", "lineOrder", b"\x00"))
    header.extend(b"\x00")

    offsets_pos = len(header)
    header.extend(b"\x00" * (8 * height))
    body = bytearray()
    offsets = []

    yy, xx = np.mgrid[0:height, 0:width]
    castle_mask = ((xx >= width // 4) & (xx < 3 * width // 4) & (yy >= height // 4)).astype(np.float32)

    for y in range(height):
        offsets.append(offsets_pos + len(header[offsets_pos:]) + len(body))
        row_data = bytearray()
        for name in channels:
            if name == "R":
                arr = np.where(castle_mask[y] > 0, 0.35, 0.08).astype("<f2")
            elif name == "G":
                arr = np.where(castle_mask[y] > 0, 0.25, 0.16).astype("<f2")
            elif name == "B":
                arr = np.where(castle_mask[y] > 0, 0.20, 0.42).astype("<f2")
            elif name == "A":
                arr = castle_mask[y].astype("<f2")
            elif name == "normal.Z":
                arr = np.ones(width, dtype="<f2")
            elif name == "Z":
                arr = np.where(castle_mask[y] > 0, 18.0, 250.0).astype("<f4")
            else:
                arr = castle_mask[y].astype("<f4")
            row_data.extend(arr.tobytes())
        body.extend(struct.pack("<iI", y, len(row_data)))
        body.extend(row_data)

    buf = bytearray(header) + body
    for idx, off in enumerate(offsets):
        struct.pack_into("<Q", buf, offsets_pos + idx * 8, off)
    path.write_bytes(bytes(buf))


def test_exr_reader_and_parallax_budget(tmp_path: Path) -> None:
    exr_path = tmp_path / "tiny.exr"
    _write_minimal_exr(exr_path, 32, 32)
    w, h, ch = exr_deep.read_jolteon_exr(exr_path)
    assert (w, h) == (32, 32)
    assert ch["Z"].shape == (32, 32)
    assert float(ch["Z"][16, 16]) == pytest.approx(18.0, rel=1e-3)

    exr_deep.validate_exr_parallax_budget(0.010)
    with pytest.raises(ValueError, match="jolteon_realtime"):
        exr_deep.validate_exr_parallax_budget(0.035)


@pytest.mark.skipif(exr_deep.torch is None, reason="Optional [gpu] PyTorch extra not installed")
def test_render_deep_exr_shot_cpu_exact_frames(tmp_path: Path) -> None:
    exr_path = tmp_path / "shot.exr"
    _write_minimal_exr(exr_path, 64, 64)
    out_mp4 = tmp_path / "shot.mp4"
    res = exr_deep.render_deep_exr_shot(
        exr_path,
        out_mp4,
        total_frames=4,
        fps=24,
        zoom_end=1.10,
        max_pan_x=0.006,
        force_cpu=True,
    )
    assert res["frames"] == 4
    assert out_mp4.is_file()
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,nb_frames,pix_fmt", "-of", "json", str(out_mp4)],
        capture_output=True, text=True, check=True,
    )
    s = json.loads(probe.stdout)["streams"][0]
    assert (s["width"], s["height"]) == (64, 64)
    assert int(s["nb_frames"]) == 4
    assert s["pix_fmt"] == "yuv420p"
