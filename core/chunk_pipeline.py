#!/usr/bin/env python3
"""DAG Chunked Hybrid Pipeline orchestrator with SHA-256 caching and fail-closed QA."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from core import adaptive_tuner, audio_spine, cache, exr_deep, manimgx_bridge, paths, self_check

FFMPEG = paths.ffmpeg_bin()


def _select_enc(use_cuda: bool) -> List[str]:
    if use_cuda:
        p = subprocess.run([FFMPEG, "-hide_banner", "-encoders"], capture_output=True, text=True)
        if "h264_nvenc" in p.stdout:
            return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "17", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p"]


def _run_cmd(cmd: List[str], cwd: Optional[Path] = None) -> None:
    proc = subprocess.run(
        [str(c) for c in cmd],
        cwd=str(cwd) if cwd else None,
        stdin=subprocess.DEVNULL,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Command failed (rc={proc.returncode}): {' '.join(str(c) for c in cmd)}\n"
            f"STDOUT:\n{proc.stdout[-1200:]}\nSTDERR:\n{proc.stderr[-1200:]}"
        )


def _run_jolteon_worker_sequence(
    script_paths: List[Path],
    out_mp4: Path,
    fps: int,
    width: int,
    height: int,
    use_cuda: bool,
    strict: bool = False,
) -> None:
    """Keep one Vulkan device warm via `jolteon eval-worker` across all camera-keyframe frames."""
    jolteon = paths.tool_bin("jolteon")
    png_dir = out_mp4.with_suffix("")
    png_dir.mkdir(parents=True, exist_ok=True)
    png_paths: List[Path] = []

    cmd = [str(jolteon), "eval-worker", "--backend", "gpu"]
    if not strict:
        cmd.append("--no-strict")
    worker = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    assert worker.stdin is not None and worker.stdout is not None

    def _read_until_nul() -> str:
        buf = bytearray()
        while True:
            ch = worker.stdout.read(1)
            if not ch or ch == b"\x00":
                break
            buf.extend(ch)
        return buf.decode("utf-8", errors="replace")

    try:
        ready = _read_until_nul()
        if not ready.startswith("READY"):
            raise RuntimeError(f"jolteon eval-worker failed READY handshake: {ready!r}")
        for idx, sp in enumerate(script_paths):
            png = png_dir / f"f_{idx:04d}.png"
            png_paths.append(png)
            msg = f"{sp.resolve()}\x00{png.resolve()}\x00".encode("utf-8")
            worker.stdin.write(msg)
            worker.stdin.flush()
            reply = _read_until_nul()
            if not reply.startswith("OK"):
                raise RuntimeError(f"jolteon eval-worker frame {idx} failed: {reply}")
    finally:
        worker.stdin.close()
        worker.wait(timeout=15)

    enc = _select_enc(use_cuda)
    _run_cmd([
        FFMPEG, "-y", "-v", "error", "-framerate", str(fps),
        "-i", str(png_dir / "f_%04d.png"),
        "-s", f"{width}x{height}", *enc, str(out_mp4),
    ])


def run_scene_manifest(
    manifest_path: Path,
    *,
    proxy: bool = False,
    force_rebuild: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Execute decomposed scene chunks with SHA-256 caching and fail-closed QA."""
    t_total = time.perf_counter()
    mp = Path(manifest_path).resolve()
    base = mp.parent
    scene = json.loads(mp.read_text(encoding="utf-8"))

    fps = int(scene.get("fps", 24))
    w, h = [int(v) for v in (scene.get("proxy_res", [960, 540]) if proxy else scene.get("final_res", [1920, 1080]))]
    mode_tag = "proxy" if proxy else "final"
    work = base / "build" / mode_tag
    shared_work = base / "build" / "assets"
    dist = base / "dist"
    work.mkdir(parents=True, exist_ok=True)
    shared_work.mkdir(parents=True, exist_ok=True)
    dist.mkdir(parents=True, exist_ok=True)

    store = cache.ChunkCache(base / "build" / "cache")
    forced = set(force_rebuild or [])
    hw = adaptive_tuner.detect_hardware_tier()
    use_cuda = bool(hw.get("use_cuda", False))

    status: Dict[str, str] = {}
    timings: Dict[str, float] = {}
    resolved_assets: Dict[str, Path] = {}

    def _exec_cached(cid: str, params: dict, inputs: List[Path], outputs: List[Path], fn) -> None:
        key = store.compute_key(cid, params, inputs)
        t0 = time.perf_counter()
        if cid not in forced and store.is_hit(cid, key, outputs):
            status[cid] = "CACHED"
            timings[cid] = round(time.perf_counter() - t0, 3)
            return
        fn()
        dt = round(time.perf_counter() - t0, 3)
        store.record(cid, key, outputs, {"wall_s": dt})
        status[cid] = "BUILT"
        timings[cid] = dt

    # Stage 1: Resolution-independent 3D/2D assets (`sculta`, `caulker`, `bonedry`, `jolteon_transparent`)
    for asset in scene.get("assets", []):
        aid = asset["id"]
        kind = asset["kind"]
        src = (base / asset["src"]).resolve()
        out_path = (shared_work / asset["out"]).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if kind == "sculta":
            turn_preview = shared_work / f"{aid}_quad.png"
            _exec_cached(
                f"asset:{aid}",
                {"kind": kind, "strict": True},
                [src],
                [out_path, turn_preview],
                lambda s=src, o=out_path, q=turn_preview: _run_cmd([
                    str(paths.tool_bin("sculta")), "eval", "--scene", "--strict",
                    "--out", str(o), "--render", str(q), "--view", "quad", "--size", "768", str(s),
                ]),
            )
            resolved_assets[aid] = out_path
        elif kind == "caulker":
            render_p = shared_work / f"{aid}_caulk.png"
            _exec_cached(
                f"asset:{aid}",
                {"kind": kind, "strict": True},
                [src],
                [out_path, render_p],
                lambda s=src, o=out_path, r=render_p: _run_cmd([
                    str(paths.tool_bin("caulker")), "eval", "--strict", "--glb", str(o), "--render", str(r), str(s),
                ]),
            )
            resolved_assets[aid] = out_path
        elif kind == "bonedry":
            _exec_cached(
                f"asset:{aid}",
                {"kind": kind, "strict": True},
                [src],
                [out_path],
                lambda s=src, o=out_path: _run_cmd([
                    str(paths.tool_bin("bonedry")), "eval", "--strict", "--out", str(o), str(s),
                ]),
            )
            resolved_assets[aid] = out_path
        elif kind == "jolteon_transparent":
            _exec_cached(
                f"asset:{aid}",
                {"kind": kind, "res": asset.get("res", "960x1080")},
                [src],
                [out_path],
                lambda s=src, o=out_path, res_s=asset.get("res", "960x1080"): _run_cmd([
                    str(paths.tool_bin("jolteon")), "render", str(s), "--backend", "gpu", "--mode", "fast",
                    "--res", res_s, "--transparent", "--tone", "agx_punchy", "--out", str(o),
                ]),
            )
            resolved_assets[aid] = out_path
        elif kind == "jolteon_turn6":
            _exec_cached(
                f"asset:{aid}",
                {"kind": kind},
                [src],
                [out_path],
                lambda s=src, o=out_path: _run_cmd([
                    str(paths.tool_bin("jolteon")), "render", str(s), "--backend", "gpu", "--mode", "realtime",
                    "--res", "1920x1080", "--sheet", "turn6", "--out", str(o),
                ]),
            )
            resolved_assets[aid] = out_path

    # Stage 2: Modular video beats (`deep_exr`, `jolteon_realtime`, `effectcraft_screen`, `python_beat`, etc.)
    beat_clips: List[Path] = []
    total_frames = 0

    for beat in scene.get("beats", []):
        bid = beat["id"]
        btype = beat["type"]
        frames = int(beat["frames"])
        is_bg_only = bool(beat.get("background_only", False))
        if not is_bg_only:
            total_frames += frames
        beat_mp4 = work / f"beat_{bid}.mp4"

        if btype == "deep_exr":
            exr_deep.validate_exr_parallax_budget(float(beat.get("max_pan_x", 0.008)))
            jolt_tmpl = (base / beat["jolt_template"]).read_text(encoding="utf-8")
            # Render EXR anchor once at final 1080p (cached across both proxy and final modes!)
            anchor_exr = shared_work / f"anchor_{bid}.exr"
            anchor_png = shared_work / f"anchor_{bid}.png"
            anchor_jolt = shared_work / f"anchor_{bid}.jolt"
            spp = int(beat.get("pt_spp", hw.get("pt_spp", 8)))
            jolt_rendered = jolt_tmpl.format(ASSET_DIR=shared_work.as_posix(), SPP=spp)
            exr_inputs = [resolved_assets[a] for a in beat.get("asset_deps", []) if a in resolved_assets]
            exr_inputs.append((base / beat["jolt_template"]).resolve())

            def _build_exr(aj=anchor_jolt, jr=jolt_rendered, ex=anchor_exr, pn=anchor_png) -> None:
                aj.write_text(jr, encoding="utf-8")
                _run_cmd([str(paths.tool_bin("jolteon")), "eval", str(aj), "--backend", "gpu", "--exr", str(ex), "--out", str(pn)])

            _exec_cached(
                f"exr:{bid}",
                {"spp": spp, "jolt": jolt_rendered},
                exr_inputs,
                [anchor_exr, anchor_png],
                _build_exr,
            )

            overlays_spec = []
            ov_inputs = [anchor_exr]
            for ov in beat.get("rgba_cutouts", []):
                ov_p = resolved_assets.get(ov["asset"], base / ov["asset"])
                ov_inputs.append(Path(ov_p))
                overlays_spec.append({**ov, "path": str(ov_p)})

            _exec_cached(
                f"beat:{bid}",
                {"mode": mode_tag, "w": w, "h": h, "frames": frames, "zoom_end": beat.get("zoom_end", 1.12), "max_pan_x": beat.get("max_pan_x", 0.008), "center_xy": beat.get("center_xy", [0.0, -0.02]), "exposure": beat.get("exposure", 1.25), "overlays": overlays_spec},
                ov_inputs,
                [beat_mp4],
                lambda ex=anchor_exr, out=beat_mp4, ovs=overlays_spec, b=beat, nf=frames: exr_deep.render_deep_exr_shot(
                    ex, out, total_frames=nf, fps=fps,
                    zoom_end=float(b.get("zoom_end", 1.12)),
                    max_pan_x=float(b.get("max_pan_x", 0.008)),
                    center_xy=tuple(b.get("center_xy", [0.0, -0.02])),
                    exposure=float(b.get("exposure", 1.25)),
                    out_w=w, out_h=h,
                    overlay_rgba_pngs=ovs,
                ),
            )

        elif btype == "jolteon_realtime":
            jolt_tmpl = (base / beat["jolt_template"]).read_text(encoding="utf-8")
            j_dir = work / f"jolt_{bid}"
            j_dir.mkdir(parents=True, exist_ok=True)
            az0, az1 = [float(v) for v in beat.get("az_range", [-20.0, 20.0])]
            el0, el1 = [float(v) for v in beat.get("el_range", [16.0, 20.0])]
            dist0, dist1 = [float(v) for v in beat.get("dist_range", [26.0, 24.0])]
            engine = "realtime" if proxy else beat.get("engine", "realtime")
            scripts: List[Path] = []
            for f in range(frames):
                p = f / max(frames - 1, 1)
                ease = p * p * (3.0 - 2.0 * p)
                az_rad = (az0 + (az1 - az0) * ease) * 3.1415926535 / 180.0
                el_rad = (el0 + (el1 - el0) * ease) * 3.1415926535 / 180.0
                d = dist0 + (dist1 - dist0) * ease
                import math
                cx = d * math.sin(az_rad) * math.cos(el_rad)
                cy = -d * math.cos(az_rad) * math.cos(el_rad)
                cz = 5.0 + d * math.sin(el_rad)
                sp = j_dir / f"f_{f:04d}.jolt"
                sp.write_text(
                    jolt_tmpl.format(ASSET_DIR=shared_work.as_posix(), W=w, H=h, ENGINE=engine, CAM_X=round(cx, 3), CAM_Y=round(cy, 3), CAM_Z=round(cz, 3)),
                    encoding="utf-8",
                )
                scripts.append(sp)
            deps = [resolved_assets[a] for a in beat.get("asset_deps", []) if a in resolved_assets] + [(base / beat["jolt_template"]).resolve()]
            _exec_cached(
                f"beat:{bid}",
                {"mode": mode_tag, "w": w, "h": h, "frames": frames, "az": [az0, az1], "el": [el0, el1], "dist": [dist0, dist1], "engine": engine, "strict": bool(beat.get("strict", False))},
                deps,
                [beat_mp4],
                lambda scs=scripts, out=beat_mp4, st=bool(beat.get("strict", False)): _run_jolteon_worker_sequence(scs, out, fps, w, h, use_cuda, strict=st),
            )

        elif btype == "effectcraft_screen":
            ecproj = (base / beat["ecproj"]).resolve()
            bg_ref = beat.get("bg_beat")
            comp_name = beat.get("comp", "TorchSparks")
            raw_ec = work / f"ec_raw_{bid}.mp4"
            ec_cli = paths.tool_bin("effectcraft-cli")
            end_sec = f"{frames / float(fps):.4f}"
            ec_res_flag = "half" if proxy else "full"

            def _build_ec(ecp=ecproj, comp=comp_name, es=end_sec, rf=ec_res_flag, rec=raw_ec, bmp=beat_mp4, bgr=bg_ref) -> None:
                _run_cmd([
                    str(ec_cli), "--project", str(ecp), "--gpu", "render",
                    "--comp", comp, "--format", "h264", "--start", "0", "--end", es,
                    "--fps", str(fps), "--resolution", rf, "--out", str(rec),
                ])
                if bgr:
                    bg_p = work / f"beat_{bgr}.mp4"
                    enc = _select_enc(use_cuda)
                    _run_cmd([
                        FFMPEG, "-y", "-v", "error", "-i", str(bg_p), "-i", str(rec),
                        "-filter_complex", f"[0:v]format=gbrp[bg];[1:v]scale={w}:{h}:flags=bilinear,format=gbrp[vfx];[bg][vfx]blend=all_mode=screen:shortest=1,format=yuv420p[v]",
                        "-map", "[v]", "-r", str(fps), *enc, str(bmp),
                    ])
                else:
                    shutil.copy2(rec, bmp)

            ec_deps = [ecproj] + ([work / f"beat_{bg_ref}.mp4"] if bg_ref else [])
            _exec_cached(f"beat:{bid}", {"mode": mode_tag, "w": w, "h": h, "frames": frames, "comp": comp_name, "bg": bg_ref}, ec_deps, [beat_mp4], _build_ec)

        elif btype == "python_beat":
            script = (base / beat["script"]).resolve()
            params = beat.get("params", {})
            _exec_cached(
                f"beat:{bid}",
                {"mode": mode_tag, "w": w, "h": h, "frames": frames, "params": params},
                [script],
                [beat_mp4],
                lambda sc=script, out=beat_mp4, nf=frames, pr=params: _run_cmd([
                    sys.executable, str(sc), str(out), str(w), str(h), str(nf), json.dumps(pr),
                ]),
            )
        else:
            raise ValueError(f"Unsupported beat type: {btype}")

        # Optional transparent ManimGX GPU RGBA overlay onto this beat
        ov = beat.get("manimgx_overlay")
        if ov:
            ov_script = (base / ov["script"]).resolve()
            ov_mov = work / f"overlay_{bid}.mov"
            ov_params = ov.get("params", {})
            _exec_cached(
                f"overlay:{bid}",
                {"mode": mode_tag, "w": w, "h": h, "frames": frames, "scene_class": ov.get("scene_class"), "params": ov_params},
                [ov_script],
                [ov_mov],
                lambda sc=ov_script, om=ov_mov, cls=ov.get("scene_class"), nf=frames, pr=ov_params: manimgx_bridge.render_manimgx_rgba_overlay(
                    sc, om, scene_class=cls, width=w, height=h, fps=fps, total_frames=nf, env_params=pr,
                ),
            )
            composited = work / f"beat_{bid}_comp.mp4"
            enc = _select_enc(use_cuda)
            _exec_cached(
                f"comp:{bid}",
                {"mode": mode_tag, "w": w, "h": h, "frames": frames},
                [beat_mp4, ov_mov],
                [composited],
                lambda b=beat_mp4, o=ov_mov, out=composited: _run_cmd([
                    FFMPEG, "-y", "-v", "error", "-i", str(b), "-i", str(o),
                    "-filter_complex", "[0:v][1:v]overlay=shortest=1:format=auto[v]",
                    "-map", "[v]", "-r", str(fps), *enc, str(composited),
                ]),
            )
            if not is_bg_only:
                beat_clips.append(composited)
        else:
            if not is_bg_only:
                beat_clips.append(beat_mp4)

    # Stage 3: Audio Spine (`-14 LUFS`, strictly 48 kHz AAC)
    audio_cfg = scene.get("audio", {})
    audio_m4a = work / "audio_spine.m4a"
    dur_s = total_frames / float(fps)
    aud_wav = (base / audio_cfg["wav"]) if audio_cfg.get("wav") else None
    _exec_cached(
        "audio:spine",
        {"dur": dur_s, "events": audio_cfg.get("events", [])},
        [aud_wav] if aud_wav else [],
        [audio_m4a],
        lambda: audio_spine.build_clean_audio(audio_cfg.get("events", []), audio_m4a, duration_s=dur_s, wav_path=aud_wav),
    )

    # Stage 4: Final Stitch + Audio Mux -> Verification Receipt
    name = scene.get("name", "master")
    out_name = f"{name}_{mode_tag}.mp4"
    out_video = dist / out_name
    sheet_path = dist / f"{name}_{mode_tag}_sheet.png"

    def _stitch() -> None:
        inputs = []
        filter_parts = []
        for idx, clip in enumerate(beat_clips):
            inputs.extend(["-i", str(clip)])
            filter_parts.append(f"[{idx}:v]setsar=1[v{idx}]")
        concat_in = "".join(f"[v{i}]" for i in range(len(beat_clips)))
        filter_str = ";".join(filter_parts) + f";{concat_in}concat=n={len(beat_clips)}:v=1:a=0[vcat]"
        enc = _select_enc(use_cuda)
        _run_cmd([
            FFMPEG, "-y", "-v", "error", *inputs, "-i", str(audio_m4a),
            "-filter_complex", filter_str,
            "-map", "[vcat]", "-map", f"{len(beat_clips)}:a",
            "-r", str(fps), *enc, "-c:a", "copy", "-shortest", str(out_video),
        ])

    _exec_cached(
        "stitch:master",
        {"mode": mode_tag, "w": w, "h": h, "fps": fps, "clips": [c.name for c in beat_clips]},
        [*beat_clips, audio_m4a],
        [out_video],
        _stitch,
    )

    qa = self_check.verify_video(
        out_video, expected_frames=total_frames, expected_w=w, expected_h=h, expected_fps=fps, contact_sheet_path=sheet_path,
    )
    hits = sum(1 for v in status.values() if v == "CACHED")
    summary = {
        "name": name,
        "mode": mode_tag,
        "video": str(out_video),
        "total_wall_s": round(time.perf_counter() - t_total, 3),
        "chunk_status": status,
        "chunk_timings_s": timings,
        "cache_stats": {"hits": hits, "total_chunks": len(status)},
        "qa": qa,
    }
    (dist / f"{name}_{mode_tag}_receipt.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main(argv: Optional[List[str]] = None, *, force_proxy: Optional[bool] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="hybrid_engine build/preview")
    parser.add_argument("manifest", help="Path to scene.json")
    parser.add_argument("--proxy", action="store_true", help="Render fast 960x540 proxy")
    parser.add_argument("--force", nargs="*", help="Force rebuild specific chunk IDs")
    args = parser.parse_args(argv)
    use_proxy = force_proxy if force_proxy is not None else args.proxy
    res = run_scene_manifest(Path(args.manifest), proxy=use_proxy, force_rebuild=args.force)
    print(json.dumps(res, indent=2))
    return 0 if res["qa"]["verdict"] == "PASS" else 1
