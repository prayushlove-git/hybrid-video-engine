"""TDD tests for Self-Check QA Gate and Chunked DAG Pipeline Runner."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from core import chunk_pipeline, self_check


def _make_clip(path: Path, *, pix_fmt: str = "yuv420p", sample_rate: int = 48000, frozen: bool = False, dur: float = 1.0) -> None:
    vsrc = f"color=c=0x1e2840:s=640x360:r=24:d={dur}" if frozen else f"testsrc2=s=640x360:r=24:d={dur}"
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", vsrc,
        "-f", "lavfi", "-i", f"sine=f=140:r={sample_rate}:d={dur}",
        "-c:v", "libx264", "-pix_fmt", pix_fmt,
        "-c:a", "aac", "-ar", str(sample_rate), "-ac", "2",
        str(path),
    ]
    subprocess.run(cmd, check=True)


def test_self_check_catches_defects_and_passes_clean(tmp_path: Path) -> None:
    bad_audio = tmp_path / "bad_96k.mp4"
    bad_frozen = tmp_path / "bad_frozen.mp4"
    bad_fencepost = tmp_path / "bad_25f.mp4"
    bad_black = tmp_path / "bad_black.mp4"
    good_clip = tmp_path / "good.mp4"

    _make_clip(bad_audio, sample_rate=96000)
    _make_clip(bad_frozen, frozen=True)
    _make_clip(bad_fencepost, dur=25 / 24.0)
    _make_clip(good_clip)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x000000:s=640x360:r=24:d=1.0", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(bad_black)],
        check=True,
    )

    r_aud = self_check.verify_video(bad_audio, expected_frames=24, expected_w=640, expected_h=360)
    assert r_aud["verdict"] == "FAIL"
    assert any("sample_rate" in issue for issue in r_aud["issues"])

    r_frz = self_check.verify_video(bad_frozen, expected_frames=24, expected_w=640, expected_h=360)
    assert r_frz["verdict"] == "FAIL"
    assert any("static" in issue or "black" in issue for issue in r_frz["issues"])

    r_fp = self_check.verify_video(bad_fencepost, expected_frames=24, expected_w=640, expected_h=360)
    assert r_fp["verdict"] == "FAIL"
    assert any("frame_count_mismatch" in issue for issue in r_fp["issues"])

    r_blk = self_check.verify_video(bad_black, expected_frames=24, expected_w=640, expected_h=360)
    assert r_blk["verdict"] == "FAIL"
    assert any("black_frames" in issue for issue in r_blk["issues"])

    sheet = tmp_path / "sheet.png"
    r_ok = self_check.verify_video(good_clip, expected_frames=24, expected_w=640, expected_h=360, contact_sheet_path=sheet)
    assert r_ok["verdict"] == "PASS"
    assert r_ok["mode"] == "master"
    assert sheet.is_file()

    # Silent video-only chunk fails master mode but passes chunk mode
    silent_chunk = tmp_path / "silent_chunk.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=24:d=1.0", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(silent_chunk)],
        check=True,
    )
    r_silent_master = self_check.verify_video(silent_chunk, mode="master", expected_frames=24, expected_w=640, expected_h=360)
    assert r_silent_master["verdict"] == "FAIL"
    assert "missing_audio_stream_in_master" in r_silent_master["issues"]

    r_silent_chunk = self_check.verify_video(silent_chunk, mode="chunk", expected_frames=24, expected_w=640, expected_h=360)
    assert r_silent_chunk["verdict"] == "PASS"
    assert r_silent_chunk["mode"] == "chunk"


def test_chunk_pipeline_incremental_cache_hits(tmp_path: Path) -> None:
    # Minimal 2-chunk manifest with custom python beat + audio spine + final stitch
    beat_py = tmp_path / "gen_beat.py"
    beat_py.write_text(
        '''import json, sys, subprocess
out = sys.argv[1]
w, h, frames = sys.argv[2], sys.argv[3], int(sys.argv[4])
params = json.loads(sys.argv[5]) if len(sys.argv) > 5 else {}
dur = f"{frames / 24.0:.4f}"
vf = ["-vf", "hue=h=120"] if params.get("tone") == "gold" else []
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={w}x{h}:r=24:d={dur}", *vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", out], check=True)
''',
        encoding="utf-8",
    )
    scene_manifest = tmp_path / "scene.json"
    scene_data = {
        "name": "mini_cache_test",
        "fps": 24,
        "proxy_res": [640, 360],
        "final_res": [640, 360],
        "assets": [],
        "beats": [
            {
                "id": "b1",
                "type": "python_beat",
                "script": "gen_beat.py",
                "frames": 24,
                "params": {"tone": "warm"},
            },
            {
                "id": "b2",
                "type": "python_beat",
                "script": "gen_beat.py",
                "frames": 24,
                "params": {"tone": "cool"},
            },
        ],
        "audio": {"events": [{"t": 0.2, "freq": 140.0, "amp": 0.4}, {"t": 1.1, "freq": 180.0, "amp": 0.4}]},
    }
    scene_manifest.write_text(json.dumps(scene_data, indent=2), encoding="utf-8")

    # Cold run
    r1 = chunk_pipeline.run_scene_manifest(scene_manifest, proxy=True)
    assert r1["qa"]["verdict"] == "PASS"
    assert r1["cache_stats"]["hits"] == 0

    # Warm re-run (everything cached!)
    r2 = chunk_pipeline.run_scene_manifest(scene_manifest, proxy=True)
    assert r2["qa"]["verdict"] == "PASS"
    assert r2["cache_stats"]["hits"] == r2["cache_stats"]["total_chunks"]

    # Edit only beat b2 param -> beat b1 & audio STAY CACHED, only b2 + stitch rebuild!
    scene_data["beats"][1]["params"]["tone"] = "gold"
    scene_manifest.write_text(json.dumps(scene_data, indent=2), encoding="utf-8")
    r3 = chunk_pipeline.run_scene_manifest(scene_manifest, proxy=True)
    assert r3["qa"]["verdict"] == "PASS"
    assert r3["chunk_status"]["beat:b1"] == "CACHED"
    assert r3["chunk_status"]["audio:spine"] == "CACHED"
    assert r3["chunk_status"]["beat:b2"] == "BUILT"
    assert r3["chunk_status"]["stitch:master"] == "BUILT"
