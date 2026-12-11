"""TDD tests for ManimGX GPU RGBA pipe and Librosa/48kHz Loudnorm audio spine."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
import pytest

import numpy as np
import soundfile as sf

from core import audio_spine, manimgx_bridge, paths


def test_audio_spine_48khz_and_librosa_beats(tmp_path: Path) -> None:
    m4a = tmp_path / "spine.m4a"
    stats = audio_spine.build_clean_audio(
        audio_events=[{"t": 0.25, "freq": 110.0, "amp": 0.4}, {"t": 0.75, "freq": 220.0, "amp": 0.35}],
        out_m4a=m4a,
        duration_s=1.0,
    )
    assert m4a.is_file()
    assert stats["sample_rate"] == 48000
    assert stats["channels"] == 2
    assert stats["loudnorm_mode"] == "two_pass_linear"

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate,channels,codec_name", "-of", "json", str(m4a)],
        capture_output=True, text=True, check=True,
    )
    stream = json.loads(probe.stdout)["streams"][0]
    assert stream["sample_rate"] == "48000"
    assert int(stream["channels"]) == 2
    assert stream["codec_name"] == "aac"

    # Synthetic 120 BPM click track -> librosa beat detection check
    sr = 22050
    sig = np.zeros(sr * 4, dtype=np.float32)
    for beat_sec in np.arange(0.0, 4.0, 0.5):
        idx = int(beat_sec * sr)
        n = min(600, len(sig) - idx)
        t = np.arange(n) / sr
        sig[idx : idx + n] += np.sin(2 * np.pi * 880 * t) * np.exp(-30.0 * t) * 0.8
    click_wav = tmp_path / "clicks_120bpm.wav"
    sf.write(click_wav, sig, sr)
    beats = audio_spine.compute_librosa_beats(click_wav)
    assert 108.0 <= beats["tempo_bpm"] <= 132.0
    assert len(beats["beat_times"]) >= 4


@pytest.mark.skipif(not paths.manimgx_python().is_file(), reason="Optional ManimGX Py3.14 venv not installed")
def test_manimgx_rgba_bridge_exact_frames_and_alpha(tmp_path: Path) -> None:
    scene_py = tmp_path / "tiny_overlay.py"
    scene_py.write_text(
        '''from manimgx import *

class TinyOverlay(Scene):
    def construct(self):
        dot = Dot(color=GOLD).scale(2.0)
        self.add(dot)
        self.play(dot.animate.shift(RIGHT * 2), run_time=1.0)
''',
        encoding="utf-8",
    )
    out_mov = tmp_path / "overlay_rgba.mov"
    res = manimgx_bridge.render_manimgx_rgba_overlay(
        scene_py,
        out_mov,
        scene_class="TinyOverlay",
        width=320,
        height=180,
        fps=24,
        total_frames=24,
    )
    assert res["frames_written"] == 24
    assert out_mov.is_file()
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,nb_frames,pix_fmt", "-of", "json", str(out_mov)],
        capture_output=True, text=True, check=True,
    )
    s = json.loads(probe.stdout)["streams"][0]
    assert int(s["nb_frames"]) == 24
    assert "a" in s["pix_fmt"].lower()
