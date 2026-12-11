import sqlite3
import os

from pathlib import Path
_ROOT = Path(os.environ.get("HYBRID_ENGINE_ROOT") or os.environ.get("VPH_ROOT") or Path(__file__).resolve().parents[2])
DB_PATH = str(_ROOT / "build" / "sfx_vault" / "sfx_library.db")

CATEGORIES = [
    ("sub_bass_drop", "Hook (0-3s)", "Sub (40-80Hz)", "sine_sub_pitch_drop", 1.8),
    ("whoosh_transition", "Pattern Interrupt (3-15s)", "High (3k-10kHz)", "white_noise_bandpass_sweep", 0.6),
    ("tactical_foley", "Setup & Evidence (3-15s)", "Mid (500-2kHz)", "transient_click_decay", 0.4),
    ("riser_tension", "Escalation (15-30s)", "Broadband Sweep", "exponential_pitch_riser", 2.5),
    ("percussive_hit", "Pattern Interrupt (6-11s)", "Low-Mid (100-500Hz)", "metallic_punch_decay", 0.8),
    ("glitch_digital", "Pattern Interrupt (15-20s)", "High Transient", "digital_buffer_stutter", 0.5),
    ("cash_and_reward", "Payoff & Loop (30-40s)", "High Chime", "metallic_bell_chime", 1.2),
    ("court_and_legal", "Revelation (20-30s)", "Low Thud & Reverb", "wooden_impact_decay", 1.5),
    ("tape_and_rewind", "Mistake Correction", "Mid Scratch", "reverse_vinyl_scratch", 0.7),
    ("ui_micro_pop", "Kinetic Caption Highlight", "High Pop", "bubble_pop_transient", 0.2),
]

SUBTYPES = [
    "deep", "aggressive", "soft", "reverberant", "punchy", "heavy", "crisp", "subtle",
    "metallic", "wooden", "hollow", "electric", "analog", "tape_saturated", "cinematic",
    "vintage", "modern", "snappy", "rolling", "stuttering", "whistling", "cracking",
    "booming", "resonant", "industrial", "minimalist", "sharp", "fast", "slow", "extended",
    "impactful", "clean", "distorted", "filtered", "stereo_wide", "mono_centered", "bright",
    "dark", "air_compressed", "percussive", "tonal", "sub_boosted", "decaying", "snap",
    "flutter", "burst", "glide", "harmonic", "metallic_ring", "dry_room"
]

def build(db_path: str = DB_PATH):
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    if os.path.exists(db_path):
        os.remove(db_path)
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE sfx (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            recommended_beat TEXT NOT NULL,
            frequency_band TEXT NOT NULL,
            synthesis_type TEXT NOT NULL,
            duration_sec REAL NOT NULL,
            description TEXT NOT NULL
        )
    """)
    cur.execute("CREATE INDEX idx_category ON sfx(category)")
    cur.execute("CREATE INDEX idx_beat ON sfx(recommended_beat)")

    count = 0
    for cat_id, beat, freq, synth, base_dur in CATEGORIES:
        for i, sub in enumerate(SUBTYPES):
            count += 1
            sfx_id = f"{cat_id}_{sub}_{i+1:02d}"
            name = f"{sub.replace('_', ' ').title()} {cat_id.replace('_', ' ').title()} #{i+1}"
            dur = round(base_dur * (0.75 + (i % 5) * 0.12), 2)
            desc = f"{sub.capitalize()} {cat_id.replace('_', ' ')} with {freq} frequency emphasis for {beat}."
            cur.execute("""
                INSERT INTO sfx (id, name, category, recommended_beat, frequency_band, synthesis_type, duration_sec, description)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (sfx_id, name, cat_id, beat, freq, synth, dur, desc))

    conn.commit()
    conn.close()
    print(f"Database built successfully at {db_path} with {count} sound effects records.")

if __name__ == "__main__":
    build()
