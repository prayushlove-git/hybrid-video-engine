import math
import os
import random
import sqlite3
import struct
import wave
from fastmcp import FastMCP

mcp = FastMCP("sfx-vault-mcp")

from pathlib import Path
_ROOT = Path(os.environ.get("HYBRID_ENGINE_ROOT") or os.environ.get("VPH_ROOT") or Path(__file__).resolve().parents[2])
_VAULT_DIR = _ROOT / "build" / "sfx_vault"
DB_PATH = str(_VAULT_DIR / "sfx_library.db")
AUDIO_CACHE = str(_VAULT_DIR / "audio_cache")

os.makedirs(AUDIO_CACHE, exist_ok=True)
if not os.path.exists(DB_PATH):
    from tools.sfx_vault_mcp.build_database import build as _build_sfx_db
    _build_sfx_db(DB_PATH)

def synthesize_audio(synthesis_type: str, duration: float, filepath: str, sample_rate: int = 48000):
    total_samples = int(duration * sample_rate)
    samples = []
    
    if synthesis_type == "sine_sub_pitch_drop":
        # 80Hz -> 35Hz pitch drop with exponential decay
        start_freq = 90.0
        end_freq = 32.0
        phase = 0.0
        for i in range(total_samples):
            t = i / total_samples
            freq = start_freq * math.exp(-3.5 * t) + end_freq
            phase += 2.0 * math.pi * freq / sample_rate
            amp = math.exp(-2.5 * t) * (1.0 - math.exp(-30.0 * t))
            val = math.sin(phase) * amp
            samples.append(val)
            
    elif synthesis_type == "white_noise_bandpass_sweep":
        # Filtered noise whoosh sweep
        for i in range(total_samples):
            t = i / total_samples
            noise = random.uniform(-1.0, 1.0)
            envelope = math.sin(math.pi * t) ** 2
            val = noise * envelope * 0.7
            samples.append(val)
            
    elif synthesis_type == "metallic_bell_chime":
        # Dual-frequency metallic cash/bell chime
        f1, f2 = 1480.0, 2960.0
        for i in range(total_samples):
            t = i / total_samples
            amp = math.exp(-4.0 * t)
            val = (0.7 * math.sin(2.0 * math.pi * f1 * (i / sample_rate)) + 
                   0.3 * math.sin(2.0 * math.pi * f2 * (i / sample_rate))) * amp
            samples.append(val)
            
    elif synthesis_type == "wooden_impact_decay":
        # Low frequency gavel/courtroom thud with resonance
        for i in range(total_samples):
            t = i / total_samples
            f = 120.0 * math.exp(-12.0 * t) + 45.0
            amp = math.exp(-6.0 * t)
            noise = random.uniform(-0.15, 0.15) if t < 0.05 else 0.0
            val = (math.sin(2.0 * math.pi * f * (i / sample_rate)) + noise) * amp
            samples.append(val)
            
    elif synthesis_type == "bubble_pop_transient":
        # Ultra fast bubble pop
        f_start = 300.0
        f_end = 1600.0
        phase = 0.0
        for i in range(total_samples):
            t = i / total_samples
            f = f_start + (f_end - f_start) * (t ** 0.5)
            phase += 2.0 * math.pi * f / sample_rate
            amp = math.exp(-18.0 * t)
            val = math.sin(phase) * amp
            samples.append(val)
            
    else:
        # Default smooth percussive punch
        for i in range(total_samples):
            t = i / total_samples
            f = 180.0 * math.exp(-10.0 * t) + 60.0
            amp = math.exp(-5.0 * t)
            val = math.sin(2.0 * math.pi * f * (i / sample_rate)) * amp
            samples.append(val)
            
    # Write 16-bit mono PCM WAV
    with wave.open(filepath, "w") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        raw_bytes = bytearray()
        for s in samples:
            clamped = max(-1.0, min(1.0, s))
            int_val = int(clamped * 32767)
            raw_bytes.extend(struct.pack("<h", int_val))
        wav.writeframes(raw_bytes)

@mcp.tool()
def sfx_search(query: str = "", category: str = "", recommended_beat: str = "", limit: int = 10) -> list[dict]:
    """Search the 500+ royalty-free short-form sound effects library by keyword, category, or video beat timing."""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    sql = "SELECT id, name, category, recommended_beat, frequency_band, duration_sec, description FROM sfx WHERE 1=1"
    params = []
    if query:
        sql += " AND (name LIKE ? OR description LIKE ? OR id LIKE ?)"
        wild = f"%{query}%"
        params.extend([wild, wild, wild])
    if category:
        sql += " AND category = ?"
        params.append(category)
    if recommended_beat:
        sql += " AND recommended_beat LIKE ?"
        params.append(f"%{recommended_beat}%")
    sql += " LIMIT ?"
    params.append(limit)
    cur.execute(sql, params)
    rows = cur.fetchall()
    conn.close()
    return [
        {
            "id": r[0],
            "name": r[1],
            "category": r[2],
            "recommended_beat": r[3],
            "frequency_band": r[4],
            "duration_sec": r[5],
            "description": r[6]
        }
        for r in rows
    ]

@mcp.tool()
def sfx_list_categories() -> list[dict]:
    """List all available sound effect categories, frequency bands, and short-form video pacing roles."""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        SELECT category, recommended_beat, frequency_band, COUNT(*) 
        FROM sfx 
        GROUP BY category
    """)
    rows = cur.fetchall()
    conn.close()
    return [
        {
            "category": r[0],
            "recommended_beat": r[1],
            "frequency_band": r[2],
            "total_variants": r[3]
        }
        for r in rows
    ]

@mcp.tool()
def sfx_generate_wav(sfx_id: str, output_path: str = "") -> dict:
    """Procedurally synthesize or retrieve the 48kHz 16-bit WAV file for a sound effect ID."""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT name, synthesis_type, duration_sec, category FROM sfx WHERE id = ?", (sfx_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return {"error": f"SFX ID '{sfx_id}' not found in database"}
    
    name, synth_type, dur, cat = row
    dest_path = output_path if output_path else os.path.join(AUDIO_CACHE, f"{sfx_id}.wav")
    synthesize_audio(synth_type, dur, dest_path)
    return {
        "status": "success",
        "sfx_id": sfx_id,
        "name": name,
        "category": cat,
        "duration_sec": dur,
        "sample_rate": 48000,
        "format": "16-bit Linear PCM WAV Mono",
        "filepath": dest_path
    }

if __name__ == "__main__":
    mcp.run()
