from __future__ import annotations

import ast
import hashlib
import io
import sqlite3
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

ROOT = Path(__import__("os").environ.get("VPH_ROOT", str(Path(__file__).resolve().parents[1])))
SCRIPTS_DIR = ROOT / "core"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _seed_mem_db() -> sqlite3.Connection:
    from core import media_vault, story_ledger

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE items (
            item_uid TEXT PRIMARY KEY, kind TEXT NOT NULL, id TEXT NOT NULL,
            title TEXT NOT NULL, tags TEXT NOT NULL, summary TEXT NOT NULL,
            path TEXT NOT NULL, status TEXT NOT NULL, sha256 TEXT NOT NULL,
            meta_json TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE VIRTUAL TABLE items_fts USING fts5(item_uid UNINDEXED, kind, id, title, tags, summary);
        CREATE TABLE media_assets (
            sha256 TEXT PRIMARY KEY, partial_hash TEXT NOT NULL, kind TEXT NOT NULL,
            bucket TEXT, engine TEXT, project_slug TEXT, canonical_path TEXT NOT NULL,
            size_bytes INTEGER NOT NULL, mtime_utc TEXT NOT NULL, duration_sec REAL,
            width INTEGER, height INTEGER, aspect_ratio REAL, vcodec TEXT, has_audio INTEGER,
            dhash_hex TEXT, phash_hex TEXT, low_entropy INTEGER DEFAULT 0, vision_rank REAL,
            license TEXT, source_url TEXT, query_tags TEXT DEFAULT '', is_quarantined INTEGER DEFAULT 0,
            updated_at_utc TEXT NOT NULL
        );
        CREATE VIRTUAL TABLE media_fts USING fts5(
            sha256 UNINDEXED, kind, bucket, engine, project_slug, canonical_path, query_tags,
            content='media_assets', content_rowid='rowid', tokenize='porter unicode61'
        );
        CREATE TRIGGER media_assets_ai AFTER INSERT ON media_assets BEGIN
            INSERT INTO media_fts(rowid, sha256, kind, bucket, engine, project_slug, canonical_path, query_tags)
            VALUES (new.rowid, new.sha256, new.kind, new.bucket, new.engine, new.project_slug, new.canonical_path, new.query_tags);
        END;
        """
    )
    docs = [
        ("u1", "remotion_components", "k1", "Kinesin Motor Protein", "kinesin molecular transport", "Remotion 24fps 3D animation"),
        ("u2", "skills_library", "r1", "RAHU VRAM Guard", "rtx2050 vram thermal gate", "Hardware threshold guard for 4GB GPU"),
        ("u3", "opuscar", "o1", "Opuscar Lighting", "rim lighting glsl shader", "Editorial camera lighting preset"),
        ("u4", "shotcraft", "s1", "Split Panel Layout", "typography safezone ocr", "Clean two-column explainer layout"),
        ("u5", "pixelfx", "p1", "Particle Wavefield", "quantum wavefield interference", "Shader particle displacement effect"),
        ("u6", "engines", "e1", "NVENC Render Pipeline", "ffmpeg h264 nvenc 24fps", "Hardware accelerated video encoding"),
        ("u7", "antigravity_skills", "a1", "Audio Loudness Gate", "ebu r128 lufs lra", "Broadcast audio normalization gate"),
        ("u8", "assets", "m1", "Archival Coin Plate", "roman gold museum plate", "High resolution historical reference"),
        ("u9", "flow_clips", "f1", "Solar Fusion Loop", "solar core plasma loop", "Smooth looping backdrop clip"),
        ("u10", "vendor_pipelines", "v1", "Mirage VLM Stage", "cactus mirage ocr vision", "Offline keyframe verification stage"),
        ("u11", "skills_library", "s2", "Media Vault Deduper", "sha256 phash dhash cache", "Zero-token perceptual media cache"),
        ("u12", "engines", "e2", "Story RAG Indexer", "sqlite fts5 hybrid search", "Local FTS5 knowledge retriever"),
    ]
    for uid, kind, iid, title, tags, summ in docs:
        sha = hashlib.sha256(uid.encode()).hexdigest()
        conn.execute(
            "INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (uid, kind, iid, title, tags, summ, f"/repo/{uid}", "active", sha, "{}", "2026-12-07T00:00:00Z"),
        )
        conn.execute("INSERT INTO items_fts VALUES (?,?,?,?,?,?)", (uid, kind, iid, title, tags, summ))
    story_ledger.ensure_ledger_schema(conn)
    assert media_vault.PARTIAL_CHUNK_BYTES > 0
    return conn


def test_lucca_chain_blocks_all_5_tamper_attacks() -> None:
    from core import story_ledger

    key = b"lucca-test-secret"

    def _build():
        c = _seed_mem_db()
        e1 = story_ledger.record_claim_mem1(c, "a" * 64, "video_qa", "chat_a", "builder_actuator", "RENDER_GPU", key)
        e2 = story_ledger.record_claim_mem1(c, "b" * 64, "pytest", "chat_a", "builder_actuator", "PREP_LOW_VRAM", key)
        e3 = story_ledger.promote_claim_gnd1(c, e1, exit_code=0, receipt="pass_receipt", hmac_key=key)
        assert e3 > e2
        assert story_ledger.verify_ledger_chain(c, key)[0] is True
        return c, e1, e2, e3

    # 1. Self-promotion UPDATE gnd_verified=1
    c1, _, e2, _ = _build()
    c1.execute("UPDATE verification_ledger SET gnd_verified=1 WHERE entry_id=?", (e2,))
    assert story_ledger.verify_ledger_chain(c1, key)[0] is False

    # 2. Tamper exit_code=0
    c2, _, e2, _ = _build()
    c2.execute("UPDATE verification_ledger SET exit_code=0 WHERE entry_id=?", (e2,))
    assert story_ledger.verify_ledger_chain(c2, key)[0] is False

    # 3. Delete middle row
    c3, _, e2, _ = _build()
    c3.execute("DELETE FROM verification_ledger WHERE entry_id=?", (e2,))
    assert story_ledger.verify_ledger_chain(c3, key)[0] is False

    # 4. Insert forged prev_hash
    c4, _, _, _ = _build()
    c4.execute(
        """INSERT INTO verification_ledger (prev_hash,subject_sha256,claim_type,chat_id,role_code,
           nadi_state,mem_stored,gnd_verified,exit_code,deception_flag,receipt_sha256,hmac_hex,created_at_utc)
           VALUES ('badprev', ?, 'pytest','chat_a','builder_actuator','PREP_LOW_VRAM',1,1,0,0,'NONE','deadbeef','2026-12-07T00:00:00Z')""",
        ("c" * 64,),
    )
    assert story_ledger.verify_ledger_chain(c4, key)[0] is False

    # 5. Insert with wrong HMAC key
    c5, _, _, _ = _build()
    story_ledger.record_claim_mem1(c5, "d" * 64, "pytest", "chat_a", "planner_cortex", "PREP_LOW_VRAM", b"wrong-key")
    assert story_ledger.verify_ledger_chain(c5, key)[0] is False


def test_run_capsule_150t_limit_and_fluid_4role_scorecard() -> None:
    from core import story_ledger

    c = _seed_mem_db()
    key = b"capsule-key"
    with pytest.raises(sqlite3.IntegrityError):
        story_ledger.save_run_capsule(
            c, "chat_x", "lin_1", "planner_cortex", "PREP_LOW_VRAM", "CLEAN_EXIT_0", 100, "tok " * 155
        )

    e_mem = story_ledger.record_claim_mem1(c, "1" * 64, "pytest", "chat_fluid", "builder_actuator", "RENDER_GPU", key)
    e_gnd = story_ledger.promote_claim_gnd1(c, e_mem, exit_code=0, receipt="ok", hmac_key=key)

    roles = [
        ("planner_cortex", "PREP_LOW_VRAM", None),
        ("builder_actuator", "RENDER_GPU", e_gnd),
        ("ledger_accountant", "SWITCH_COOLDOWN", e_mem),
        ("hygiene_janitor", "PREP_LOW_VRAM", None),
    ]
    for role, nadi, lid in roles:
        story_ledger.save_run_capsule(
            c, "chat_fluid", "lin_fluid", role, nadi, "CLEAN_EXIT_0", 500, f"capsule for {role}", ledger_entry_id=lid
        )

    board = story_ledger.get_community_scorecard(c, limit=10)
    by_role = {r["role_code"]: r for r in board if r["chat_id"] == "chat_fluid"}
    assert set(by_role.keys()) == {"planner_cortex", "builder_actuator", "ledger_accountant", "hygiene_janitor"}
    assert by_role["builder_actuator"]["verified_pass_runs"] == 1
    assert by_role["ledger_accountant"]["verified_pass_runs"] == 0
    assert by_role["planner_cortex"]["verified_pass_runs"] == 0


def test_hybrid_search_zero_ood_and_in_distribution_recall() -> None:
    from core import story_ledger, story_search

    # Enforce strict LOC and zero-ML import budgets
    ledger_src = (ROOT / "core" / "story_ledger.py").read_text(encoding="utf-8")
    search_src = (ROOT / "core" / "story_search.py").read_text(encoding="utf-8")
    assert len(ledger_src.splitlines()) <= 250
    assert len(search_src.splitlines()) <= 130
    for banned in ("sklearn", "scipy", "numpy", "pickle"):
        assert banned not in ledger_src, f"Unexpected ML/pickle import {banned} in story_ledger.py"

    c = _seed_mem_db()
    story_search.ensure_search_index(c)
    # Trigger auto-sync + Porter stemming check on live INSERT into items
    c.execute(
        "INSERT INTO items(item_uid,kind,id,title,tags,summary,path,status,sha256,meta_json,updated_at)"
        " VALUES ('u_live','flow_clips','kinesin_walk','Kinesin Walking','kinesin transport','Microtubule stepping','p','ok','s','{}','now')"
    )
    assert any(h["row_key"] == "u_live" for h in story_search.hybrid_search(c, "kinesin stepped", top_k=5))
    # Tier-2 IDF-gated OR fallback when secondary term is absent from corpus
    assert any(h["row_key"] in {"u1", "u_live"} for h in story_search.hybrid_search(c, "kinesin actuator", top_k=5))

    ood_probes = [
        "postgresql btree vacuum wal checkpoint",
        "kubernetes helm ingress nginx tls cert",
        "shopify graphql checkout webhook hmac",
        "pytorch flashattention kv cache quantization",
        "terraform aws eks vpc subnet nat",
        "rust tokio async mutex deadlock",
        "react server components hydration mismatch",
        "solidity reentrancy foundry fuzzing",
        "stripe idempotency invoice webhook",
        "graphql apollo federation subgraph",
        "linux ebpf xdp packet drop",
        "duckdb parquet arrow zero copy",
    ]
    ood_hits = sum(1 for q in ood_probes if story_search.hybrid_search(c, q, top_k=5))
    assert ood_hits == 0

    in_dist = [
        ("kinesin molecular transport", "u1"),
        ("rtx2050 vram thermal gate", "u2"),
        ("rim lighting glsl shader", "u3"),
        ("typography safezone ocr", "u4"),
        ("quantum wavefield interference", "u5"),
        ("ffmpeg h264 nvenc 24fps", "u6"),
        ("ebu r128 lufs lra", "u7"),
    ]
    recalled = sum(1 for q, uid in in_dist if any(h["row_key"] == uid for h in story_search.hybrid_search(c, q, top_k=5)))
    assert recalled / len(in_dist) >= 0.85


def test_model_router_guard_blocks_hard_stop_and_quarantine() -> None:
    from core import media_vault, model_router

    calls = 0

    def _boom(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError("get_client must not be called")

    q_sha = "0c69a5210d946ea45ad39780a111195a47ce8fa1b3fe4b7837083c9bccba0c8f"
    with patch.object(model_router, "get_client", side_effect=_boom), \
         patch.object(media_vault, "is_quarantined", side_effect=lambda sha, _p: sha == q_sha):
        for fn, args in (
            (model_router.generate_structured_with_meta, ("text_json", "ping")),
            (model_router.generate_structured, ("text_json", "ping")),
            (model_router.decide_noul, ("is this valid?",)),
            (model_router.synthesize_tts, ("hello world",)),
            (model_router.generate_image, ("test prompt",)),
        ):
            with pytest.raises(model_router.ModelPolicyViolation):
                fn(*args, reflex_state="HARD_STOP")
            with pytest.raises(model_router.ModelPolicyViolation):
                fn(*args, subject_sha256=q_sha)
    assert calls == 0
