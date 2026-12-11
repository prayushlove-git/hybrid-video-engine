"""Integration & E2E tests for vph-cut DAG planner, encoder cache, GOP crossfade bridges & 60s stress slicing."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from core import paths

ROOT = paths.engine_root()
VPH_CUT = paths.tool_bin("vph-cut")
VPH_PIPE = paths.tool_bin("vph-pipe")


def _has_chrome() -> bool:
    cands = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    ]
    return any(p.is_file() for p in cands) or bool(shutil.which("google-chrome") or shutil.which("chromium"))


def _write_two_beat_project(base: Path, *, encoder: str = "libx264", dur: float = 2.0, xfade_frames: int = 12) -> Path:
    base.mkdir(parents=True, exist_ok=True)
    (base / "beat1.html").write_text(
        """<!doctype html><html><body style="margin:0;background:#0f172a">
        <canvas id="c" width="640" height="360"></canvas>
        <script>
        const ctx = document.getElementById('c').getContext('2d');
        window.renderFrame = (frame, env) => {
          ctx.fillStyle = '#0f172a'; ctx.fillRect(0, 0, 640, 360);
          ctx.fillStyle = '#38bdf8'; ctx.fillRect(20 + (frame * 5) % 440, 90, 140, 120);
        };
        window.renderFrame(0, {});
        </script></body></html>""",
        encoding="utf-8",
    )
    (base / "beat2.html").write_text(
        """<!doctype html><html><body style="margin:0;background:#1e1b4b">
        <canvas id="c" width="640" height="360"></canvas>
        <script>
        const ctx = document.getElementById('c').getContext('2d');
        window.renderFrame = (frame, env) => {
          ctx.fillStyle = '#1e1b4b'; ctx.fillRect(0, 0, 640, 360);
          ctx.fillStyle = '#f59e0b'; ctx.fillRect(460 - (frame * 5) % 420, 110, 140, 120);
        };
        window.renderFrame(0, {});
        </script></body></html>""",
        encoding="utf-8",
    )
    scene_p = base / "film.scene.json"
    scene_p.write_text(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "title": "VPH Cut Bridge E2E",
                "fps": 24,
                "width": 640,
                "height": 360,
                "gl_backend": "swiftshader-cpu",
                "encoder": encoder,
                "cq": 20,
                "audio": {
                    "events": [{"t": 0.25, "freq": 120.0, "amp": 0.45}, {"t": 1.25, "freq": 220.0, "amp": 0.35}]
                },
                "scenes": [
                    {
                        "id": "intro",
                        "html": "beat1.html",
                        "duration_sec": dur,
                        "transition_out": {"kind": "crossfade", "frames": xfade_frames},
                    },
                    {
                        "id": "outro",
                        "html": "beat2.html",
                        "duration_sec": dur,
                        "transition_out": {"kind": "cut", "frames": 0},
                    },
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return scene_p


@pytest.mark.skipif(not VPH_CUT.is_file(), reason="Optional compiled vph-cut binary not built in clean-room")
def test_vph_cut_plan_and_encoder_invalidation(tmp_path: Path) -> None:
    scene_p = _write_two_beat_project(tmp_path, encoder="libx264")
    cdir = tmp_path / "cache"
    p1 = subprocess.run([str(VPH_CUT), "plan", "--scene", str(scene_p), "--cache-dir", str(cdir)], capture_output=True, text=True, check=True)
    d1 = json.loads(p1.stdout)
    assert len(d1["tasks"]) == 3
    assert d1["total_output_frames"] == 84

    # Switching encoder config must change every chunk's encoder_key
    cfg = json.loads(scene_p.read_text(encoding="utf-8"))
    cfg["encoder"] = "h264_nvenc"
    scene_p.write_text(json.dumps(cfg), encoding="utf-8")
    p2 = subprocess.run([str(VPH_CUT), "plan", "--scene", str(scene_p), "--cache-dir", str(cdir)], capture_output=True, text=True, check=True)
    d2 = json.loads(p2.stdout)
    assert [t["encoder_key"] for t in d1["tasks"]] != [t["encoder_key"] for t in d2["tasks"]]


@pytest.mark.skipif(
    not (VPH_CUT.is_file() and VPH_PIPE.is_file() and _has_chrome()),
    reason="Requires compiled vph-cut, vph-pipe, and Chromium/Edge",
)
def test_vph_cut_e2e_bridge_concat_cache_hit_and_dual_qa(tmp_path: Path) -> None:
    scene_p = _write_two_beat_project(tmp_path, encoder="libx264", dur=2.0, xfade_frames=12)
    cdir = tmp_path / "cache"
    out_mp4 = tmp_path / "master.mp4"

    res1 = subprocess.run(
        [
            str(VPH_CUT), "build",
            "--scene", str(scene_p),
            "--out", str(out_mp4),
            "--cache-dir", str(cdir),
            "--vph-pipe", str(VPH_PIPE),
            "--ffmpeg", paths.ffmpeg_bin(),
            "--python", sys.executable,
            "--engine-root", str(ROOT),
        ],
        capture_output=True, text=True, timeout=180,
    )
    assert res1.returncode == 0, res1.stderr + res1.stdout
    rec1 = json.loads(res1.stdout)
    assert rec1["status"] == "PASS"
    assert rec1["total_frames"] == 84
    assert rec1["cache_misses"] == 3
    assert rec1["cache_hits"] == 0
    assert out_mp4.is_file()

    # Exact ffprobe stream contract verification on stitched master
    probe = subprocess.run(
        [paths.ffprobe_bin(), "-v", "error", "-show_streams", "-of", "json", str(out_mp4)],
        capture_output=True, text=True, check=True,
    )
    streams = json.loads(probe.stdout)["streams"]
    v = next(s for s in streams if s["codec_type"] == "video")
    a = next(s for s in streams if s["codec_type"] == "audio")
    assert int(v["nb_frames"]) == 84
    assert v["pix_fmt"] == "yuv420p"
    assert int(a["sample_rate"]) == 48000

    # Immediate rerun must score 100% cache hits (3/3)
    res2 = subprocess.run(
        [
            str(VPH_CUT), "build",
            "--scene", str(scene_p),
            "--out", str(out_mp4),
            "--cache-dir", str(cdir),
            "--vph-pipe", str(VPH_PIPE),
            "--ffmpeg", paths.ffmpeg_bin(),
            "--python", sys.executable,
            "--engine-root", str(ROOT),
        ],
        capture_output=True, text=True, timeout=60,
    )
    assert res2.returncode == 0, res2.stderr + res2.stdout
    rec2 = json.loads(res2.stdout)
    assert rec2["cache_hits"] == 3 and rec2["cache_misses"] == 0


@pytest.mark.skipif(
    not (VPH_CUT.is_file() and VPH_PIPE.is_file() and _has_chrome()),
    reason="Requires compiled vph-cut, vph-pipe, and Chromium/Edge",
)
def test_vph_cut_60s_multi_bridge_stress(tmp_path: Path) -> None:
    """Stress test 60.0s (1440 frames @ 24fps) across 3 scenes + 2 GOP crossfade bridges."""
    for idx, color in enumerate(["#0284c7", "#16a34a", "#ea580c"], 1):
        (tmp_path / f"s{idx}.html").write_text(
            f"""<!doctype html><html><body style="margin:0;background:#090d16">
            <canvas id="c" width="320" height="180"></canvas>
            <script>
            const ctx = document.getElementById('c').getContext('2d');
            window.renderFrame = (frame, env) => {{
              ctx.fillStyle = '#090d16'; ctx.fillRect(0, 0, 320, 180);
              ctx.fillStyle = '{color}';
              ctx.fillRect(10 + (frame * 3) % 210, 30, 80, 90);
            }};
            window.renderFrame(0, {{}});
            </script></body></html>""",
            encoding="utf-8",
        )
    # 3 x 20.5s (492 frames each) - 2 x 12-frame crossfades = 1476 - 24 = 1452 frames;
    # exact 60.0s (1440f): 480 + 492 + 492 - 24 = 1440 frames!
    scene_p = tmp_path / "film.scene.json"
    scene_p.write_text(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "title": "60s 1440-Frame Stress Film",
                "fps": 24,
                "width": 320,
                "height": 180,
                "gl_backend": "swiftshader-cpu",
                "encoder": "libx264",
                "cq": 22,
                "audio": {"events": [{"t": 0.5, "freq": 110.0, "amp": 0.4}, {"t": 30.0, "freq": 165.0, "amp": 0.35}]},
                "scenes": [
                    {"id": "act1", "html": "s1.html", "duration_sec": 20.0, "transition_out": {"kind": "crossfade", "frames": 12}},
                    {"id": "act2", "html": "s2.html", "duration_sec": 20.5, "transition_out": {"kind": "crossfade", "frames": 12}},
                    {"id": "act3", "html": "s3.html", "duration_sec": 20.5, "transition_out": {"kind": "cut", "frames": 0}},
                ],
            }
        ),
        encoding="utf-8",
    )
    out_mp4 = tmp_path / "stress_60s.mp4"
    res = subprocess.run(
        [
            str(VPH_CUT), "build",
            "--scene", str(scene_p),
            "--out", str(out_mp4),
            "--cache-dir", str(tmp_path / "cache"),
            "--vph-pipe", str(VPH_PIPE),
            "--ffmpeg", paths.ffmpeg_bin(),
            "--python", sys.executable,
            "--engine-root", str(ROOT),
        ],
        capture_output=True, text=True, timeout=240,
    )
    assert res.returncode == 0, res.stderr + res.stdout
    rec = json.loads(res.stdout)
    assert rec["status"] == "PASS"
    assert rec["total_frames"] == 1440
    assert rec["chunk_count"] == 5
