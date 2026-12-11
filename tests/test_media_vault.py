from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

SCRIPTS_DIR = (Path(__import__("os").environ.get("VPH_ROOT", str(Path(__file__).resolve().parents[1]))) / "core")
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core import media_vault as mv


def _make_gradient_img(path: Path, size: tuple[int, int] = (320, 180), seed: int = 7) -> Path:
    rng = np.random.default_rng(seed)
    xs = np.linspace(0, 6.0 * np.pi, size[0], dtype=np.float32)[None, :]
    ys = np.linspace(0, 4.0 * np.pi, size[1], dtype=np.float32)[:, None]
    phase = float(rng.uniform(0, 2.0 * np.pi))
    freq_x = float(rng.uniform(1.0, 2.5))
    freq_y = float(rng.uniform(1.0, 2.5))
    pat = 127.0 + 90.0 * np.sin(freq_x * xs + phase) * np.cos(freq_y * ys + phase * 0.5)
    grid = (pat + rng.normal(0, 15, (size[1], size[0]))).clip(0, 255).astype(np.uint8)
    rgb = np.stack([grid, np.flip(grid, axis=1), np.roll(grid, 20, axis=0)], axis=-1)
    Image.fromarray(rgb, mode="RGB").save(path, format="JPEG", quality=90)
    return path


def test_perceptual_hashes_entropy_guard_and_hex_storage(tmp_path: Path) -> None:
    dark = tmp_path / "dark_fade.png"
    Image.new("RGB", (160, 90), (4, 4, 6)).save(dark)
    dark_h = mv.compute_perceptual_hashes(dark)
    assert dark_h["low_entropy"] == 1
    assert dark_h["dhash_hex"] is None
    assert dark_h["phash_hex"] is None

    corrupt = tmp_path / "broken.jpg"
    corrupt.write_bytes(b"not an image")
    bad_h = mv.compute_perceptual_hashes(corrupt)
    assert bad_h["dhash_hex"] is None

    orig = _make_gradient_img(tmp_path / "orig.jpg", (320, 180), seed=42)
    resized = tmp_path / "resized.jpg"
    with Image.open(orig) as im:
        im.resize((160, 90), Image.Resampling.LANCZOS).save(resized, format="JPEG", quality=80)
    unrelated = _make_gradient_img(tmp_path / "other.jpg", (320, 180), seed=999)

    h_orig = mv.compute_perceptual_hashes(orig)
    h_res = mv.compute_perceptual_hashes(resized)
    h_oth = mv.compute_perceptual_hashes(unrelated)
    assert h_orig["low_entropy"] == 0
    assert len(h_orig["dhash_hex"]) == 16 and len(h_orig["phash_hex"]) == 16
    assert mv.hamming_hex64(h_orig["dhash_hex"], h_res["dhash_hex"]) <= 6
    assert mv.hamming_hex64(h_orig["dhash_hex"], h_oth["dhash_hex"]) >= 4


def test_classifier_regex_prevents_1960s_misclassification() -> None:
    assert mv.classify_video_bucket(Path(r"D:\Downloads\1960s_archival_footage.mp4"), "downloads")[0] == "Downloaded_&_Reference"
    assert mv.classify_video_bucket((Path.home() / "Desktop") / "MY_FILM_60S_MASTER.mp4", "desktop")[0] == "Final_Masters"
    assert mv.classify_video_bucket((Path(__import__("os").environ.get("VPH_ROOT", str(Path(__file__).resolve().parents[1]))) / "work" / "x" / "proto_10s.mp4"), "ai_video_engine")[0] == "Prototypes"
    assert mv.classify_video_bucket(Path(r"D:\Downloads\gemini_generated_clip.mp4"), "downloads")[0] == "AI_Generated"


def test_wal_schema_quarantine_and_four_gate_query(tmp_path: Path) -> None:
    db = tmp_path / "story_rag.db"
    mv.ensure_schema(db)

    # Confirm WAL mode and isolated tables
    with mv.open_db(db) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"

        good_img = _make_gradient_img(tmp_path / "roman_coin.jpg", (320, 180), seed=11)
        bad_rank_img = _make_gradient_img(tmp_path / "roman_blurry.jpg", (320, 180), seed=12)
        q_img = _make_gradient_img(tmp_path / "quarantined_coin.jpg", (320, 180), seed=13)

        for p, rank, qflag, tags in [
            (good_img, 9.2, 0, "ancient roman gold coin british museum"),
            (bad_rank_img, 4.5, 0, "ancient roman gold coin blurry"),
            (q_img, 9.5, 1, "ancient roman gold coin quarantined"),
        ]:
            sha = mv.compute_sha256(p)
            ph = mv.compute_perceptual_hashes(p)
            mv.upsert_media_asset(
                conn,
                {
                    "sha256": sha,
                    "partial_hash": mv.fast_partial_hash(p),
                    "kind": "image_plate",
                    "bucket": "Plate_Pool",
                    "canonical_path": str(p),
                    "size_bytes": p.stat().st_size,
                    "width": ph["width"],
                    "height": ph["height"],
                    "aspect_ratio": ph["aspect_ratio"],
                    "dhash_hex": ph["dhash_hex"],
                    "phash_hex": ph["phash_hex"],
                    "low_entropy": ph["low_entropy"],
                    "vision_rank": rank,
                    "query_tags": tags,
                    "is_quarantined": qflag,
                },
            )

    hits = mv.query_media_cache(
        "ancient roman gold coin",
        kind="image_plate",
        min_rank=7.5,
        min_token_overlap=0.6,
        aspect="16:9",
        db_path=db,
    )
    assert len(hits) == 1
    assert Path(hits[0]["canonical_path"]).name == "roman_coin.jpg"

    # Non-matching semantic query must not false-hit
    miss = mv.query_media_cache(
        "quantum neutrino detector antarctica",
        kind="image_plate",
        min_rank=7.5,
        min_token_overlap=0.6,
        db_path=db,
    )
    assert miss == []


def test_qa_evidence_persistence_and_lockfile(tmp_path: Path) -> None:
    db = tmp_path / "story_rag.db"
    vid = tmp_path / "demo_master.mp4"
    vid.write_bytes(b"FAKE_MP4_HEADER_BYTES_1234567890" * 100)
    kf_path = _make_gradient_img(tmp_path / "kf0.jpg", (320, 180), seed=5)
    kf_bytes = kf_path.read_bytes()

    ev_root = tmp_path / "QA_Evidence"
    rec = mv.save_qa_evidence(
        video_path=vid,
        verifier_ver="v2.0",
        project_slug="christmas_5m",
        keyframe_jpegs=[(0, 0.0, kf_bytes), (24, 1.0, kf_bytes)],
        passed=True,
        ocr_tokens=["BETHLEHEM", "LUKE 2:12"],
        objects=["cathedral", "star"],
        violations=[],
        db_path=db,
        evidence_root=ev_root,
    )
    assert Path(rec["contact_sheet"]).is_file()

    found = mv.lookup_qa_evidence(vid, verifier_ver="v2.0", db_path=db)
    assert found is not None
    assert found["passed"] is True
    assert "BETHLEHEM" in found["ocr_tokens"]

    # Cross-process non-blocking lock test
    lock_p = tmp_path / "vault_ops.lock"
    with mv.vault_lock(lock_p, blocking=False) as got1:
        assert got1 is True
        with mv.vault_lock(lock_p, blocking=False) as got2:
            assert got2 is False
