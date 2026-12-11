#!/usr/bin/env python3
"""Pure-Python/NumPy glTF 2.0 `.glb` Z-slice voxelizer -> outlined Sprite-Stack PNG strip + JSON."""
from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Tuple

import numpy as np
from PIL import Image
from scipy.ndimage import binary_fill_holes


def load_glb_triangles(glb_path: Path) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Read raw vertices, triangle indices, and per-face colors from Sculta `.glb` (`+Y-up` -> `+Z-up`)."""
    raw = glb_path.read_bytes()
    if raw[:4] != b"glTF":
        raise ValueError(f"Invalid GLB: {glb_path}")
    pos = 12
    json_chunk = bin_chunk = b""
    while pos < len(raw):
        clen, ctype = struct.unpack_from("<II", raw, pos)
        pos += 8
        cdata = raw[pos : pos + clen]
        pos += clen
        if ctype == 0x4E4F534A:
            json_chunk = cdata
        elif ctype == 0x004E4942:
            bin_chunk = cdata
    doc = json.loads(json_chunk.decode("utf-8"))
    bvs = doc["bufferViews"]
    accs = doc["accessors"]
    mats = doc.get("materials", [])

    def _read_acc(idx: int) -> np.ndarray:
        ac = accs[idx]
        bv = bvs[ac["bufferView"]]
        off = bv.get("byteOffset", 0) + ac.get("byteOffset", 0)
        ct = ac["componentType"]
        dt = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[ct]
        cols = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[ac["type"]]
        arr = np.frombuffer(bin_chunk, dtype=dt, count=ac["count"] * cols, offset=off)
        return arr.reshape(ac["count"], cols) if cols > 1 else arr

    def _mat4(node: dict) -> np.ndarray:
        m = np.eye(4, dtype=np.float32)
        if "matrix" in node:
            m = np.array(node["matrix"], dtype=np.float32).reshape(4, 4).T
        else:
            if "scale" in node:
                s = node["scale"]
                m = m @ np.diag([s[0], s[1], s[2], 1.0]).astype(np.float32)
            if "rotation" in node:
                qx, qy, qz, qw = node["rotation"]
                R = np.array([
                    [1 - 2*(qy*qy + qz*qz), 2*(qx*qy - qz*qw), 2*(qx*qz + qy*qw), 0],
                    [2*(qx*qy + qz*qw), 1 - 2*(qx*qx + qz*qz), 2*(qy*qz - qx*qw), 0],
                    [2*(qx*qz - qy*qw), 2*(qy*qz + qx*qw), 1 - 2*(qx*qx + qy*qy), 0],
                    [0, 0, 0, 1],
                ], dtype=np.float32)
                m = R @ m
            if "translation" in node:
                tx, ty, tz = node["translation"]
                T = np.eye(4, dtype=np.float32)
                T[:3, 3] = [tx, ty, tz]
                m = T @ m
        return m

    all_tris = []
    all_cols = []

    def _walk(node_idx: int, parent_m: np.ndarray) -> None:
        node = doc["nodes"][node_idx]
        cur_m = parent_m @ _mat4(node)
        if "mesh" in node:
            mesh = doc["meshes"][node["mesh"]]
            for prim in mesh["primitives"]:
                verts = _read_acc(prim["attributes"]["POSITION"]).astype(np.float32)
                vh = np.concatenate([verts, np.ones((len(verts), 1), dtype=np.float32)], axis=1)
                w = (vh @ cur_m.T)[:, :3]
                # glTF Y-up -> Z-up (x, -z, y)
                vz = np.stack([w[:, 0], -w[:, 2], w[:, 1]], axis=1)
                idx = _read_acc(prim["indices"]).astype(np.int64).reshape(-1, 3)
                tri = vz[idx]
                mat_idx = prim.get("material")
                rgb = np.array([0.55, 0.58, 0.65], dtype=np.float32)
                if mat_idx is not None and mat_idx < len(mats):
                    pbr = mats[mat_idx].get("pbrMetallicRoughness", {})
                    bc = pbr.get("baseColorFactor", [0.55, 0.58, 0.65, 1.0])
                    em = mats[mat_idx].get("emissiveFactor", [0.0, 0.0, 0.0])
                    rgb = np.clip(np.array(bc[:3], dtype=np.float32) + np.array(em, dtype=np.float32) * 0.8, 0.0, 1.0)
                all_tris.append(tri)
                all_cols.append(np.repeat(rgb[None, :], len(tri), axis=0))
        for ch in node.get("children", []):
            _walk(ch, cur_m)

    scene = doc["scenes"][doc.get("scene", 0)]
    for root_node in scene["nodes"]:
        _walk(root_node, np.eye(4, dtype=np.float32))

    tris = np.concatenate(all_tris, axis=0)
    cols = np.concatenate(all_cols, axis=0)
    # Compute face normals for 4-band studio shading
    e1 = tris[:, 1] - tris[:, 0]
    e2 = tris[:, 2] - tris[:, 0]
    nrm = np.cross(e1, e2)
    nlen = np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-8
    return tris, cols, nrm / nlen


def slice_to_sprite_sheet(
    glb_path: Path,
    out_png: Path,
    out_json: Path,
    tile_size: int = 64,
    layers: int = 24,
) -> dict:
    """Slice 3D mesh into N horizontal Z layers with 1px ink outline + 4-band shading."""
    tris, cols, nrms = load_glb_triangles(glb_path)
    pmin = tris.reshape(-1, 3).min(axis=0)
    pmax = tris.reshape(-1, 3).max(axis=0)
    span_xy = max(float(pmax[0] - pmin[0]), float(pmax[1] - pmin[1]), 1e-3) * 1.14
    cx, cy = (pmin[0] + pmax[0]) * 0.5, (pmin[1] + pmax[1]) * 0.5

    # Horizontal pixel grid in world XY
    lin = np.linspace(-0.5 * span_xy, 0.5 * span_xy, tile_size, dtype=np.float32)
    gx, gy = np.meshgrid(lin + cx, lin + cy)
    tri_zmin = tris[:, :, 2].min(axis=1)
    tri_zmax = tris[:, :, 2].max(axis=1)

    light_dir = np.array([-0.45, -0.55, 0.70], dtype=np.float32)
    light_dir /= np.linalg.norm(light_dir)

    strip = np.zeros((tile_size, tile_size * layers, 4), dtype=np.uint8)
    z_levels = np.linspace(pmin[2] + 0.04, pmax[2] - 0.04, layers, dtype=np.float32)
    slab_half = max((pmax[2] - pmin[2]) / layers * 0.75, 0.04)

    for li, z0 in enumerate(z_levels):
        # Exact triangle-plane intersection segments at z = z0 (watertight even on vertical cones/walls!)
        mask_t = (tri_zmax >= z0 - slab_half) & (tri_zmin <= z0 + slab_half)
        if not np.any(mask_t):
            continue
        sub_t = tris[mask_t]
        sub_c = cols[mask_t]
        sub_n = nrms[mask_t]

        from PIL import ImageDraw
        edge_img = Image.new("L", (tile_size, tile_size), 0)
        edge_draw = ImageDraw.Draw(edge_img)
        col_buf = np.zeros((tile_size, tile_size, 3), dtype=np.float32)
        occ = np.zeros((tile_size, tile_size), dtype=bool)
        best_dist = np.full((tile_size, tile_size), 1e9, dtype=np.float32)

        def _world_to_px(wx: float, wy: float) -> Tuple[float, float]:
            px = (wx - (cx - 0.5 * span_xy)) / span_xy * (tile_size - 1)
            py = (wy - (cy - 0.5 * span_xy)) / span_xy * (tile_size - 1)
            return float(np.clip(px, 0, tile_size - 1)), float(np.clip(py, 0, tile_size - 1))

        # First intersect every crossing triangle edge with horizontal plane z0 and rasterize boundary segments
        for ti in range(len(sub_t)):
            ndotl = max(0.0, float(np.dot(sub_n[ti], light_dir)))
            band = 0.58 + 0.54 * round(ndotl * 3.0) / 3.0
            c_lit = np.clip(sub_c[ti] * band, 0.0, 1.0)
            pts_2d = []
            tri_v = sub_t[ti]
            for a_i, b_i in ((0, 1), (1, 2), (2, 0)):
                p0, p1 = tri_v[a_i], tri_v[b_i]
                if (p0[2] - z0) * (p1[2] - z0) <= 0.0 and abs(p1[2] - p0[2]) > 1e-6:
                    t = (z0 - p0[2]) / (p1[2] - p0[2])
                    ix, iy = _world_to_px(p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t)
                    pts_2d.append((ix, iy))
            if len(pts_2d) >= 2:
                edge_draw.line([pts_2d[0], pts_2d[1]], fill=255, width=2)
                mx = int(np.clip(round((pts_2d[0][0] + pts_2d[1][0]) * 0.5), 0, tile_size - 1))
                my = int(np.clip(round((pts_2d[0][1] + pts_2d[1][1]) * 0.5), 0, tile_size - 1))
                col_buf[my, mx] = c_lit
                occ[my, mx] = True

        # Also rasterize near-horizontal caps inside this slab
        ax, ay = sub_t[:, 0, 0], sub_t[:, 0, 1]
        bx, by = sub_t[:, 1, 0], sub_t[:, 1, 1]
        cx_t, cy_t = sub_t[:, 2, 0], sub_t[:, 2, 1]
        az, bz, cz = sub_t[:, 0, 2], sub_t[:, 1, 2], sub_t[:, 2, 2]
        for ti in range(len(sub_t)):
            denom = (by[ti] - cy_t[ti]) * (ax[ti] - cx_t[ti]) + (cx_t[ti] - bx[ti]) * (ay[ti] - cy_t[ti])
            if abs(denom) < 1e-6:
                continue
            w1 = ((by[ti] - cy_t[ti]) * (gx - cx_t[ti]) + (cx_t[ti] - bx[ti]) * (gy - cy_t[ti])) / denom
            w2 = ((cy_t[ti] - ay[ti]) * (gx - cx_t[ti]) + (ax[ti] - cx_t[ti]) * (gy - cy_t[ti])) / denom
            w3 = 1.0 - w1 - w2
            inside = (w1 >= -0.02) & (w2 >= -0.02) & (w3 >= -0.02)
            if not np.any(inside):
                continue
            z_interp = w1 * az[ti] + w2 * bz[ti] + w3 * cz[ti]
            dz = np.abs(z_interp - z0)
            hit = inside & (dz <= slab_half * 1.15) & (dz < best_dist)
            if np.any(hit):
                ndotl = max(0.0, float(np.dot(sub_n[ti], light_dir)))
                band = 0.58 + 0.54 * round(ndotl * 3.0) / 3.0
                col_buf[hit] = np.clip(sub_c[ti] * band, 0.0, 1.0)
                best_dist[hit] = dz[hit]
                occ[hit] = True

        edge_mask = np.array(edge_img) > 0
        occ |= edge_mask
        filled = binary_fill_holes(occ)
        hollow = filled & (~occ)
        if np.any(hollow) or np.any(edge_mask):
            mean_c = col_buf[occ].mean(axis=0) if np.any(occ) else np.array([0.30, 0.32, 0.40], dtype=np.float32)
            col_buf[edge_mask & (col_buf.sum(axis=-1) == 0)] = mean_c
            col_buf[hollow] = mean_c * 0.85
            occ = filled

        # Crisp 1px dark rim outline along occupied silhouette
        dil = np.zeros_like(occ)
        for dy, dx in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            shifted = np.roll(np.roll(occ, dy, axis=0), dx, axis=1)
            dil |= shifted
        outline = dil & (~occ)

        tile = np.zeros((tile_size, tile_size, 4), dtype=np.uint8)
        tile[occ, :3] = np.round(col_buf[occ] * 255.0).astype(np.uint8)
        tile[occ, 3] = 255
        tile[outline, :3] = [18, 18, 28]
        tile[outline, 3] = 255
        strip[:, li * tile_size : (li + 1) * tile_size] = tile

    out_png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(strip, mode="RGBA").save(out_png)
    meta = {
        "tile_size": tile_size,
        "layers": layers,
        "height_m": round(float(pmax[2] - pmin[2]), 3),
        "span_xy_m": round(span_xy, 3),
        "sheet": out_png.name,
    }
    out_json.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


if __name__ == "__main__":
    base = Path(__file__).resolve().parent
    meta = slice_to_sprite_sheet(
        base / "assets" / "gargoyle.glb",
        base / "web" / "assets" / "gargoyle_stack.png",
        base / "web" / "assets" / "gargoyle_stack.json",
    )
    print(json.dumps(meta, indent=2))
