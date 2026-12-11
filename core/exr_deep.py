#!/usr/bin/env python3
"""Uncompressed OpenEXR 2.0 reader & PyTorch CUDA/CPU 2-layer sky-peel Deep-EXR compositor."""
from __future__ import annotations

import shutil
import struct
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image
from core import paths

try:
    import torch
    import torch.nn.functional as F
except ImportError:  # pragma: no cover - optional [gpu] extra
    torch = None  # type: ignore[assignment]
    F = None  # type: ignore[assignment]

MAX_SAFE_PAN_X = 0.012
FFMPEG = paths.ffmpeg_bin()


def validate_exr_parallax_budget(max_pan_x: float) -> None:
    """Enforce empirically verified silhouette-safe horizontal parallax limit."""
    if abs(max_pan_x) > MAX_SAFE_PAN_X:
        raise ValueError(
            f"max_pan_x={max_pan_x} exceeds safe single-anchor silhouette limit ({MAX_SAFE_PAN_X}); "
            "escalate shot strategy to jolteon_realtime to avoid disocclusion streaks."
        )


def read_jolteon_exr(exr_path: Path) -> Tuple[int, int, Dict[str, np.ndarray]]:
    """Decode uncompressed OpenEXR 2.0 scanline buffers emitted by Jolteon."""
    data = Path(exr_path).read_bytes()
    if data[:4] != b"\x76\x2f\x31\x01":
        raise ValueError(f"Not an OpenEXR file: {exr_path}")
    version = struct.unpack_from("<I", data, 4)[0]
    if version != 2:
        raise ValueError(f"Expected OpenEXR version 2 scanline format, got {version}")

    pos = 8
    channels: List[Tuple[str, int]] = []
    data_window = (0, 0, 0, 0)

    def _cstr(buf: bytes, offset: int) -> Tuple[str, int]:
        end = buf.index(b"\x00", offset)
        return buf[offset:end].decode("ascii"), end + 1

    while pos < len(data):
        if data[pos] == 0:
            pos += 1
            break
        aname, pos = _cstr(data, pos)
        _atype, pos = _cstr(data, pos)
        asize = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        aval = data[pos : pos + asize]
        pos += asize
        if aname == "channels":
            cpos = 0
            while cpos < len(aval) and aval[cpos] != 0:
                cname, cpos = _cstr(aval, cpos)
                ptype = struct.unpack_from("<i", aval, cpos)[0]
                cpos += 16
                channels.append((cname, ptype))
        elif aname == "dataWindow":
            data_window = struct.unpack_from("<4i", aval, 0)
        elif aname == "compression" and aval[0] != 0:
            raise ValueError(f"Compressed EXR unsupported in zero-dep reader (compression={aval[0]})")

    width = data_window[2] - data_window[0] + 1
    height = data_window[3] - data_window[1] + 1
    offsets = struct.unpack_from(f"<{height}Q", data, pos)
    out = {cname: np.empty((height, width), dtype=np.float32) for cname, _ in channels}

    for off in offsets:
        y, _scan_bytes = struct.unpack_from("<iI", data, off)
        spos = off + 8
        for cname, ptype in channels:
            if ptype == 1:
                arr = np.frombuffer(data, dtype="<f2", count=width, offset=spos).astype(np.float32)
                spos += width * 2
            elif ptype == 2:
                arr = np.frombuffer(data, dtype="<f4", count=width, offset=spos).copy()
                spos += width * 4
            else:
                raise ValueError(f"Unsupported EXR pixel type {ptype} for channel {cname}")
            out[cname][y] = arr
    return width, height, out


def agx_tonemap_torch(linear_srgb: torch.Tensor, exposure: float = 1.0) -> torch.Tensor:
    """Rec.2020 AgX tone mapping matching shaders/cinema_shader_pack.js column-major convention."""
    c = torch.clamp(linear_srgb, min=0.0) * exposure
    srgb_to_2020 = c.new_tensor([
        [0.6274, 0.0691, 0.0164],
        [0.3293, 0.9195, 0.0880],
        [0.0433, 0.0113, 0.8956],
    ])
    inset = c.new_tensor([
        [0.85662715, 0.13731897, 0.11189821],
        [0.09512124, 0.76124199, 0.07679942],
        [0.04825161, 0.10143904, 0.81130237],
    ])
    outset = c.new_tensor([
        [1.19687901, -0.05289685, -0.05297164],
        [-0.05289102, 1.19688515, -0.05297042],
        [-0.05289369, -0.05296850, 1.19687835],
    ])
    rec2020_to_srgb = c.new_tensor([
        [1.6605, -0.1246, -0.0182],
        [-0.5876, 1.1329, -0.1006],
        [-0.0728, -0.0083, 1.1187],
    ])
    hwc = c.permute(0, 2, 3, 1)
    hwc = torch.matmul(hwc, srgb_to_2020)
    hwc = torch.matmul(hwc, inset)
    x = torch.clamp((torch.log2(torch.clamp(hwc, min=1e-6)) - (-12.47393119)) / 16.5, 0.0, 1.0)
    x2 = x * x
    x4 = x2 * x2
    x = 15.5 * x4 * x2 - 40.14 * x4 * x + 31.96 * x4 - 6.868 * x2 * x + 0.4298 * x2 + 0.1191 * x - 0.00232
    hwc = torch.matmul(x, outset)
    hwc = torch.pow(torch.clamp(hwc, min=0.0), 2.2)
    hwc = torch.matmul(hwc, rec2020_to_srgb)
    srgb = torch.clamp(torch.pow(torch.clamp(hwc, min=0.0), 1.0 / 2.2), 0.0, 1.0)
    return srgb.permute(0, 3, 1, 2)


def _select_video_encoder(use_cuda: bool) -> List[str]:
    if use_cuda:
        probe = subprocess.run([FFMPEG, "-hide_banner", "-encoders"], capture_output=True, text=True)
        if "h264_nvenc" in probe.stdout:
            return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "17", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p"]


def render_deep_exr_shot(
    exr_path: Path,
    out_mp4: Path,
    *,
    duration_s: Optional[float] = None,
    total_frames: Optional[int] = None,
    fps: int = 24,
    zoom_end: float = 1.12,
    max_pan_x: float = 0.008,
    center_xy: Tuple[float, float] = (0.0, -0.02),
    exposure: float = 1.25,
    out_w: Optional[int] = None,
    out_h: Optional[int] = None,
    overlay_rgba_pngs: Optional[List[Dict[str, Any]]] = None,
    force_cpu: bool = False,
) -> Dict[str, Any]:
    """Synthesize smooth dolly/relight animation from a single EXR anchor via 2-layer sky-peel."""
    if torch is None or F is None:
        raise RuntimeError("PyTorch is required for render_deep_exr_shot (install with `pip install -e '.[gpu]'`)")
    validate_exr_parallax_budget(max_pan_x)
    n_frames = total_frames if total_frames is not None else max(1, int(round((duration_s or 2.0) * fps)))
    t0 = time.perf_counter()

    use_cuda = (not force_cpu) and torch.cuda.is_available()
    device = torch.device("cuda" if use_cuda else "cpu")
    w, h, ch = read_jolteon_exr(exr_path)
    target_w = (out_w or w) & ~1
    target_h = (out_h or h) & ~1

    hdr_np = np.nan_to_num(np.stack([ch["R"], ch["G"], ch["B"]], axis=0).astype(np.float32), nan=0.0, posinf=16.0, neginf=0.0)
    z_np = np.nan_to_num(ch.get("Z", np.full((h, w), 25.0, dtype=np.float32)), nan=120.0, posinf=120.0, neginf=0.0).astype(np.float32)
    fg = np.clip(ch["A"], 0.0, 1.0).astype(np.float32) if "A" in ch else (z_np < 110.0).astype(np.float32)
    valid = z_np[fg > 0.05]
    z_min = max(0.5, float(np.percentile(valid, 0.5))) if valid.size else 5.0
    z_max = max(z_min + 1.0, float(np.percentile(valid, 99.5))) if valid.size else 80.0
    z_safe = np.maximum(z_np, 0.05)
    inv_min, inv_max = 1.0 / z_max, 1.0 / z_min
    disp_np = np.where(fg > 0.05, np.clip((1.0 / z_safe - inv_min) / max(inv_max - inv_min, 1e-6), 0.0, 1.0), 0.0).astype(np.float32)

    hdr_t = torch.from_numpy(hdr_np).unsqueeze(0).to(device)
    disp_t = torch.from_numpy(disp_np).unsqueeze(0).unsqueeze(0).to(device)

    # Multi-scale dilated sky backdrop so foreground zoom/pan exposes zero edge streaks
    sky_mask = (disp_t < 0.015).float()
    m_cur = sky_mask.clone()
    h_cur = hdr_t * sky_mask
    for _ in range(7):
        h_blur = F.avg_pool2d(h_cur, kernel_size=11, stride=1, padding=5)
        m_blur = F.avg_pool2d(m_cur, kernel_size=11, stride=1, padding=5)
        fill = (m_blur > 0.01) & (m_cur < 0.5)
        h_cur = torch.where(fill, h_blur / torch.clamp(m_blur, min=1e-4), h_cur)
        m_cur = torch.where(fill, torch.ones_like(m_cur), m_cur)
    sky_hdr_clean = h_cur
    fg_only = (disp_t >= 0.015).float()
    disp_fg = disp_t * fg_only

    overlays = []
    for ov in (overlay_rgba_pngs or []):
        rgba = np.array(Image.open(ov["path"]).convert("RGBA"), dtype=np.float32) / 255.0
        overlays.append({
            "tensor": torch.from_numpy(rgba).permute(2, 0, 1).unsqueeze(0).to(device),
            "h0": rgba.shape[0],
            "w0": rgba.shape[1],
            "spec": ov,
        })

    ys = torch.linspace(-1.0, 1.0, h, device=device)
    xs = torch.linspace(-1.0, 1.0, w, device=device)
    gy, gx = torch.meshgrid(ys, xs, indexing="ij")
    dist2 = (gx * (w / max(h, 1)) * 0.5) ** 2 + (gy * 0.5) ** 2
    vig = torch.exp(-0.30 * dist2).unsqueeze(0).unsqueeze(0)

    Path(out_mp4).parent.mkdir(parents=True, exist_ok=True)
    enc_flags = _select_video_encoder(use_cuda)
    proc = subprocess.Popen(
        [
            FFMPEG, "-y", "-v", "error",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{target_w}x{target_h}", "-r", str(fps), "-i", "-",
            *enc_flags, str(out_mp4),
        ],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    assert proc.stdin is not None

    gen = torch.Generator(device=device)
    gen.manual_seed(1337)
    cx, cy = center_xy

    for f in range(n_frames):
        p = f / max(n_frames - 1, 1)
        ease = p * p * (3.0 - 2.0 * p)
        zoom = 1.0 + (zoom_end - 1.0) * ease
        pan_x = np.sin(ease * np.pi * 0.5) * max_pan_x * 2.0
        push_y = -0.010 * ease

        bg_zoom = 1.0 + 0.35 * (zoom - 1.0)
        bg_grid = torch.stack([(gx - cx) / bg_zoom + cx - pan_x * 0.20, (gy - cy) / bg_zoom + cy], dim=-1).unsqueeze(0)
        bg_hdr = F.grid_sample(sky_hdr_clean, bg_grid, mode="bilinear", padding_mode="border", align_corners=False)

        fg_grid = torch.stack([(gx - cx) / zoom + cx - pan_x * 0.85, (gy - cy) / zoom + cy - push_y * 0.85], dim=-1).unsqueeze(0)
        fg_hdr = F.grid_sample(hdr_t, fg_grid, mode="bilinear", padding_mode="border", align_corners=False)
        fg_alpha = F.grid_sample(fg_only, fg_grid, mode="bilinear", padding_mode="border", align_corners=False)
        disp_w = F.grid_sample(disp_fg, fg_grid, mode="nearest", padding_mode="border", align_corners=False)

        hdr = bg_hdr * (1.0 - fg_alpha) + fg_hdr * fg_alpha
        luma = hdr[:, 0:1] * 0.2126 + hdr[:, 1:2] * 0.7152 + hdr[:, 2:3] * 0.0722
        bright = torch.clamp(luma - 1.0, min=0.0)
        glow = F.avg_pool2d(bright, kernel_size=25, stride=1, padding=12)
        hdr = hdr + glow * hdr.new_tensor([1.0, 0.65, 0.28]).view(1, 3, 1, 1) * 0.45

        far_ground = fg_alpha * torch.clamp((0.24 - disp_w) / 0.24, 0.0, 1.0) * 0.026
        hdr = hdr + far_ground * hdr.new_tensor([0.55, 0.40, 0.28]).view(1, 3, 1, 1)
        hdr = hdr * vig + (1.0 - vig) * hdr.new_tensor([0.005, 0.007, 0.012]).view(1, 3, 1, 1)

        srgb = agx_tonemap_torch(hdr, exposure=exposure)
        if (target_w, target_h) != (w, h):
            srgb = F.interpolate(srgb, size=(target_h, target_w), mode="bilinear", align_corners=False)

        for ov in overlays:
            sp = ov["spec"]
            s_scale = (float(sp.get("scale_h_frac", 0.34)) + float(sp.get("zoom_boost", 0.06)) * ease) * target_h / ov["h0"]
            dw, dh = max(1, int(round(ov["w0"] * s_scale))), max(1, int(round(ov["h0"] * s_scale)))
            x0 = int(round(target_w * float(sp.get("x_frac", 0.21)) - pan_x * target_w * 0.28 + ease * float(sp.get("dx_px", 28.0))))
            y0 = int(round(target_h * float(sp.get("y_frac", 0.53)) - np.sin(p * 2.0 * np.pi) * float(sp.get("bob_px", 5.0)) + ease * float(sp.get("dy_px", 12.0))))
            resized = F.interpolate(ov["tensor"], size=(dh, dw), mode="bilinear", align_corners=False)
            sx0, sy0 = max(0, x0), max(0, y0)
            sx1, sy1 = min(target_w, x0 + dw), min(target_h, y0 + dh)
            if sx1 > sx0 and sy1 > sy0:
                roi = resized[:, :, sy0 - y0 : sy1 - y0, sx0 - x0 : sx1 - x0]
                alpha = roi[:, 3:4]
                srgb[:, :, sy0:sy1, sx0:sx1] = srgb[:, :, sy0:sy1, sx0:sx1] * (1.0 - alpha) + roi[:, :3] * alpha

        r1 = torch.rand((1, 1, target_h, target_w), generator=gen, device=device)
        r2 = torch.rand((1, 1, target_h, target_w), generator=gen, device=device)
        grain = ((r1 + r2) - 1.0) * 0.013
        frame_u8 = torch.clamp((srgb + grain) * 255.0, 0.0, 255.0).to(torch.uint8)[0].permute(1, 2, 0).contiguous().cpu().numpy()
        proc.stdin.write(frame_u8.tobytes())

    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        err = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        raise RuntimeError(f"FFmpeg encode failed rc={rc}: {err}")
    return {
        "frames": n_frames,
        "resolution": [target_w, target_h],
        "device": str(device),
        "wall_s": round(time.perf_counter() - t0, 3),
        "out_mp4": str(out_mp4),
    }
