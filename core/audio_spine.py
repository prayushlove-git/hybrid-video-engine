#!/usr/bin/env python3
"""Librosa beat detection & EBU R128 (-14 LUFS) 48 kHz AAC audio spine builder."""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

import librosa
import numpy as np

from core import paths

FFMPEG = paths.ffmpeg_bin()
FFPROBE = paths.ffprobe_bin()


def measure_loudnorm_stats(
    src_args: List[str],
    *,
    filter_prefix: str = "",
    map_label: Optional[str] = None,
    integrated: float = -14.0,
    true_peak: float = -1.5,
    lra: float = 7.0,
) -> Optional[Dict[str, str]]:
    """Run Pass-1 loudnorm analysis (`print_format=json`) and return measured metrics."""
    ln_filter = f"loudnorm=I={integrated}:TP={true_peak}:LRA={lra}:print_format=json"
    cmd = [FFMPEG, "-y", "-v", "info", *src_args]
    if filter_prefix:
        out_pad = map_label or "[ln_in]"
        cmd += ["-filter_complex", f"{filter_prefix},{ln_filter}[ln_out]", "-map", "[ln_out]"]
    else:
        cmd += ["-af", ln_filter]
    cmd += ["-f", "null", "-"]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", res.stderr, re.S)
    if not m:
        return None
    data = json.loads(m.group(0))
    for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset"):
        v = str(data.get(k, "")).strip().lower()
        if not v or "inf" in v or v == "nan":
            return None
    return {k: str(data[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")}


def build_two_pass_loudnorm_filter(
    src_args: List[str],
    *,
    filter_prefix: str = "",
    integrated: float = -14.0,
    true_peak: float = -1.5,
    lra: float = 7.0,
) -> tuple[str, str]:
    """Return `(af_filter_chain, mode_label)` ending in `aresample=48000`."""
    stats = measure_loudnorm_stats(
        src_args, filter_prefix=filter_prefix, integrated=integrated, true_peak=true_peak, lra=lra
    )
    if stats is None:
        return (f"loudnorm=I={integrated}:TP={true_peak}:LRA={lra},aresample=48000", "single_pass_fallback")
    chain = (
        f"loudnorm=I={integrated}:TP={true_peak}:LRA={lra}:"
        f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
        f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
        f"offset={stats['target_offset']}:linear=true:print_format=summary,aresample=48000"
    )
    return (chain, "two_pass_linear")


def compute_librosa_beats(audio_path: Path) -> Dict[str, Any]:
    """Extract beat timestamps and tempo in BPM from a WAV/MP3/M4A file."""
    y, sr = librosa.load(str(audio_path), sr=22050, mono=True)
    tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
    tempo_val = float(np.asarray(tempo).reshape(-1)[0])
    times = [round(float(t), 4) for t in librosa.frames_to_time(beat_frames, sr=sr)]
    return {"tempo_bpm": round(tempo_val, 2), "beat_times": times}


def _synthesize_cinematic_bed(
    duration_s: float,
    events: List[Dict[str, Any]],
    wav_path: Path,
    sr: int = 48000,
) -> None:
    """Synthesize low-frequency sub-bass drone + filtered brown noise wind + warm chord pulses (zero pure high sines)."""
    n = max(1, int(round(duration_s * sr)))
    t = np.linspace(0.0, duration_s, n, endpoint=False, dtype=np.float64)

    # Warm harmonic sub-bass & soft fifth pad (<= 165 Hz, gently modulated)
    drone = (
        0.18 * np.sin(2.0 * np.pi * 55.0 * t)
        + 0.10 * np.sin(2.0 * np.pi * 82.41 * t + 0.4)
        + 0.06 * np.sin(2.0 * np.pi * 110.0 * t + 1.1)
    ) * (0.65 + 0.35 * np.sin(2.0 * np.pi * 0.25 * t))

    # Deterministic brown-ish low-pass ambient wind
    rng = np.random.default_rng(42)
    white = rng.standard_normal(n)
    brown = np.cumsum(white * 0.02)
    brown -= np.mean(brown)
    kernel = np.ones(128, dtype=np.float64) / 128.0
    wind = np.convolve(brown, kernel, mode="same")
    wind = wind / (np.max(np.abs(wind)) + 1e-6) * 0.09

    mix = drone + wind
    for ev in events:
        t0 = float(ev.get("t", 0.0))
        freq = min(float(ev.get("freq", 110.0)), 330.0)
        amp = float(ev.get("amp", 0.35))
        idx0 = max(0, int(round(t0 * sr)))
        len_ev = min(int(round(0.85 * sr)), n - idx0)
        if len_ev <= 0:
            continue
        te = np.arange(len_ev, dtype=np.float64) / sr
        env = np.exp(-5.5 * te) * (1.0 - np.exp(-60.0 * te))
        pulse = (0.7 * np.sin(2.0 * np.pi * freq * te) + 0.3 * np.sin(2.0 * np.pi * (freq * 1.5) * te)) * env * amp
        mix[idx0 : idx0 + len_ev] += pulse

    # Gentle fade in/out to prevent clicks at boundaries
    fade = min(int(0.08 * sr), n // 6)
    if fade > 0:
        mix[:fade] *= np.linspace(0.0, 1.0, fade)
        mix[-fade:] *= np.linspace(1.0, 0.0, fade)

    stereo = np.stack([mix * 0.98, np.roll(mix, 36) * 0.98], axis=1)
    pcm16 = np.clip(stereo * 32767.0, -32768, 32767).astype("<i2")
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())


def build_clean_audio(
    audio_events: Optional[List[Dict[str, Any]]],
    out_m4a: Path,
    *,
    duration_s: float,
    wav_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Produce -14 LUFS, strictly 48000 Hz stereo AAC (`aresample=48000` after `loudnorm`)."""
    out_m4a.parent.mkdir(parents=True, exist_ok=True)
    tmp_wav: Optional[Path] = None
    src_wav = wav_path
    if src_wav is None or not Path(src_wav).is_file():
        tf = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tf.close()
        tmp_wav = Path(tf.name)
        _synthesize_cinematic_bed(duration_s, audio_events or [], tmp_wav)
        src_wav = tmp_wav

    loudnorm_mode = "two_pass_linear"
    try:
        src_args = ["-i", str(src_wav), "-t", f"{duration_s:.4f}"]
        af_chain, loudnorm_mode = build_two_pass_loudnorm_filter(src_args)
        subprocess.run(
            [
                FFMPEG, "-y", "-v", "error", *src_args,
                "-af", af_chain,
                "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k",
                str(out_m4a),
            ],
            check=True, capture_output=True, text=True,
        )
    finally:
        if tmp_wav and tmp_wav.exists():
            tmp_wav.unlink(missing_ok=True)

    probe = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate,channels,codec_name,duration", "-of", "json", str(out_m4a)],
        capture_output=True, text=True, check=True,
    )
    st = json.loads(probe.stdout)["streams"][0]
    return {
        "out_m4a": str(out_m4a),
        "sample_rate": int(st["sample_rate"]),
        "channels": int(st["channels"]),
        "codec": st["codec_name"],
        "duration_s": round(float(st.get("duration", duration_s)), 3),
        "loudnorm_mode": loudnorm_mode,
    }
