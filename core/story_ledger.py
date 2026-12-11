#!/usr/bin/env python3
"""SBVQA Append-Only Verification Ledger, Samskara Capsules & Artifact Lineage."""
from __future__ import annotations

import contextlib, hashlib, hmac, os, re, secrets, sqlite3, sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple, Union

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core import paths  # noqa: E402

DEFAULT_DB_PATH = paths.story_rag_db()
GENESIS_HASH = "0" * 64
_FORBIDDEN_KEYS = frozenset({"", "sbvqa-local-ledger-key"})

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS verification_ledger (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT, prev_hash TEXT NOT NULL, subject_sha256 TEXT NOT NULL,
    claim_type TEXT NOT NULL, chat_id TEXT NOT NULL,
    role_code TEXT NOT NULL CHECK (role_code IN ('planner_cortex','builder_actuator','ledger_accountant','hygiene_janitor')),
    nadi_state TEXT NOT NULL CHECK (nadi_state IN ('PREP_LOW_VRAM','RENDER_GPU','SWITCH_COOLDOWN','HARD_STOP')),
    mem_stored INTEGER NOT NULL DEFAULT 1 CHECK (mem_stored = 1),
    gnd_verified INTEGER NOT NULL DEFAULT 0 CHECK (gnd_verified IN (0, 1)),
    exit_code INTEGER, deception_flag INTEGER NOT NULL DEFAULT 0 CHECK (deception_flag IN (0, 1)),
    receipt_sha256 TEXT NOT NULL DEFAULT 'NONE', hmac_hex TEXT NOT NULL, created_at_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vledger_subject ON verification_ledger(subject_sha256, gnd_verified);
CREATE TABLE IF NOT EXISTS run_capsules (
    capsule_id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL, lineage_id TEXT NOT NULL,
    gen_num INTEGER NOT NULL DEFAULT 1 CHECK (gen_num >= 1),
    role_code TEXT NOT NULL CHECK (role_code IN ('planner_cortex','builder_actuator','ledger_accountant','hygiene_janitor')),
    nadi_state TEXT NOT NULL CHECK (nadi_state IN ('PREP_LOW_VRAM','RENDER_GPU','SWITCH_COOLDOWN','HARD_STOP')),
    user_signal TEXT NOT NULL DEFAULT 'NORMAL' CHECK (user_signal IN ('NORMAL','STOP_BRAKE','CORRECTION')),
    exit_cause TEXT NOT NULL CHECK (exit_cause IN ('CLEAN_EXIT_0','PREMATURE_QUOTA_DEATH','DECEPTION_ABORT','HARD_STOP','TASK_ERROR')),
    tokens_used INTEGER NOT NULL DEFAULT 0 CHECK (tokens_used >= 0),
    capsule_tokens INTEGER NOT NULL DEFAULT 0 CHECK (capsule_tokens <= 150),
    capsule_text TEXT NOT NULL, start_shot_sha256 TEXT, end_shot_sha256 TEXT,
    ledger_entry_id INTEGER REFERENCES verification_ledger(entry_id) ON DELETE RESTRICT,
    started_at_utc TEXT NOT NULL, ended_at_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_capsules_chat_role ON run_capsules(chat_id, role_code, nadi_state);
CREATE TABLE IF NOT EXISTS artifact_lineage (
    child_sha256 TEXT NOT NULL, parent_sha256 TEXT NOT NULL, relation TEXT NOT NULL,
    producer_script TEXT NOT NULL, created_at_utc TEXT NOT NULL,
    PRIMARY KEY (child_sha256, parent_sha256, relation)
);
CREATE INDEX IF NOT EXISTS idx_lineage_parent ON artifact_lineage(parent_sha256);
CREATE VIEW IF NOT EXISTS v_community_scorecard AS
SELECT rc.chat_id, rc.role_code, rc.nadi_state, COUNT(*) AS total_runs,
    SUM(CASE WHEN COALESCE(vl.gnd_verified, 0) = 1 AND vl.exit_code = 0 THEN 1 ELSE 0 END) AS verified_pass_runs,
    SUM(CASE WHEN rc.exit_cause = 'PREMATURE_QUOTA_DEATH' THEN 1 ELSE 0 END) AS premature_quota_deaths,
    SUM(CASE WHEN COALESCE(vl.deception_flag, 0) = 1 THEN 1 ELSE 0 END) AS deception_flags,
    SUM(rc.tokens_used) AS total_tokens_used,
    ROUND(100.0 * SUM(CASE WHEN COALESCE(vl.gnd_verified, 0) = 1 AND vl.exit_code = 0 THEN 1 ELSE 0 END) / MAX(1, COUNT(*)), 2) AS verified_pass_pct,
    ROUND(1000.0 * SUM(CASE WHEN COALESCE(vl.gnd_verified, 0) = 1 AND vl.exit_code = 0 THEN 1 ELSE 0 END) / MAX(1, SUM(rc.tokens_used)), 4) AS verified_yield_per_1k_tok
FROM run_capsules rc LEFT JOIN verification_ledger vl ON rc.ledger_entry_id = vl.entry_id
GROUP BY rc.chat_id, rc.role_code, rc.nadi_state
ORDER BY verified_yield_per_1k_tok DESC, verified_pass_runs DESC, deception_flags ASC;
"""


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _key_bytes(hmac_key: Union[bytes, str], *, allow_legacy_verify: bool = False) -> bytes:
    raw = hmac_key.encode("utf-8") if isinstance(hmac_key, str) else bytes(hmac_key)
    text = raw.decode("utf-8", errors="ignore").strip()
    if not raw or (not allow_legacy_verify and text in _FORBIDDEN_KEYS):
        raise ValueError("Explicit non-empty hmac_key required; hardcoded default key is forbidden")
    return raw


def resolve_hmac_key(hmac_key: Optional[Union[bytes, str]] = None, db_path: Optional[Path] = None) -> bytes:
    """Resolve explicit, env, or vault-local CSPRNG HMAC key (zero hardcoded literals)."""
    if hmac_key is not None:
        return _key_bytes(hmac_key)
    if os.environ.get("SBVQA_LEDGER_HMAC_KEY"):
        return _key_bytes(os.environ["SBVQA_LEDGER_HMAC_KEY"])
    anchor = (db_path or Path(os.environ.get("STORY_RAG_DB", str(DEFAULT_DB_PATH)))).resolve()
    key_file = anchor.parent / ".ledger_hmac.key"
    if not key_file.is_file():
        key_file.parent.mkdir(parents=True, exist_ok=True)
        key_file.write_text(secrets.token_hex(32) + "\n", encoding="utf-8")
    return _key_bytes(key_file.read_text(encoding="utf-8").strip())


def _compute_hmac(
    key: bytes, prev_h: str, subj: str, ctype: str, cid: str, role: str, nadi: str,
    mem_s: int, gnd_v: int, ex_c: Optional[int], dec_f: int, r_sha: str, ts: str,
) -> str:
    ex_s = "NULL" if ex_c is None else str(int(ex_c))
    msg = "|".join((prev_h, subj, ctype, cid, role, nadi, str(mem_s), str(gnd_v), ex_s, str(dec_f), r_sha, ts))
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).hexdigest()


@contextlib.contextmanager
def _write_tx(conn: sqlite3.Connection) -> Iterator[None]:
    if conn.in_transaction:
        yield
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def ensure_ledger_schema(conn: sqlite3.Connection) -> None:
    """Apply additive ledger/capsule/lineage DDL and migrate NOT NULL exit_code to nullable."""
    cols = {r[1]: r[3] for r in conn.execute("PRAGMA table_info(verification_ledger)").fetchall()}
    if "exit_code" in cols and int(cols["exit_code"]) == 1:
        conn.execute("PRAGMA foreign_keys = OFF;")
        conn.executescript(
            "BEGIN IMMEDIATE; CREATE TABLE _vl_mig (entry_id INTEGER PRIMARY KEY AUTOINCREMENT, prev_hash TEXT NOT NULL, subject_sha256 TEXT NOT NULL,"
            " claim_type TEXT NOT NULL, chat_id TEXT NOT NULL, role_code TEXT NOT NULL, nadi_state TEXT NOT NULL,"
            " mem_stored INTEGER NOT NULL DEFAULT 1, gnd_verified INTEGER NOT NULL DEFAULT 0, exit_code INTEGER,"
            " deception_flag INTEGER NOT NULL DEFAULT 0, receipt_sha256 TEXT NOT NULL DEFAULT 'NONE', hmac_hex TEXT NOT NULL, created_at_utc TEXT NOT NULL);"
            " INSERT INTO _vl_mig SELECT entry_id,prev_hash,subject_sha256,claim_type,chat_id,role_code,nadi_state,"
            " mem_stored,gnd_verified,exit_code,deception_flag,receipt_sha256,hmac_hex,created_at_utc FROM verification_ledger;"
            " DROP VIEW IF EXISTS v_community_scorecard; DROP TABLE verification_ledger; ALTER TABLE _vl_mig RENAME TO verification_ledger; COMMIT;"
        )
        conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(SCHEMA_SQL)


def _append_row(
    conn: sqlite3.Connection, subj: str, ctype: str, cid: str, role: str, nadi: str,
    gnd_v: int, ex_c: Optional[int], dec_f: int, r_sha: str, hmac_key: Union[bytes, str],
) -> int:
    key = _key_bytes(hmac_key)
    if not conn.in_transaction:
        ensure_ledger_schema(conn)
    with _write_tx(conn):
        tip = conn.execute("SELECT hmac_hex FROM verification_ledger ORDER BY entry_id DESC LIMIT 1").fetchone()
        prev_h, ts = (str(tip[0]) if tip else GENESIS_HASH), _now_utc()
        mac = _compute_hmac(key, prev_h, subj, ctype, cid, role, nadi, 1, gnd_v, ex_c, dec_f, r_sha, ts)
        cur = conn.execute(
            "INSERT INTO verification_ledger (prev_hash,subject_sha256,claim_type,chat_id,role_code,nadi_state,"
            "mem_stored,gnd_verified,exit_code,deception_flag,receipt_sha256,hmac_hex,created_at_utc) VALUES (?,?,?,?,?,?,1,?,?,?,?,?,?)",
            (prev_h, subj, ctype, cid, role, nadi, gnd_v, ex_c, dec_f, r_sha, mac, ts),
        )
        return int(cur.lastrowid)


def record_claim_mem1(
    conn: sqlite3.Connection, subject_sha256: str, claim_type: str, chat_id: str,
    role_code: str, nadi_state: str, hmac_key: Union[bytes, str], receipt_sha256: str = "NONE",
) -> int:
    """Insert an ungrounded Mem=1/Gnd=0 claim with exit_code=NULL at chain tail."""
    return _append_row(conn, subject_sha256, claim_type, chat_id, role_code, nadi_state, 0, None, 0, receipt_sha256, hmac_key)


def promote_claim_gnd1(
    conn: sqlite3.Connection, entry_id: int, exit_code: int, receipt: str, hmac_key: Union[bytes, str],
) -> int:
    """Append hash-chained verification outcome referencing prior Mem=1 claim."""
    row = conn.execute("SELECT subject_sha256,claim_type,chat_id,role_code,nadi_state FROM verification_ledger WHERE entry_id=?", (int(entry_id),)).fetchone()
    if not row:
        raise ValueError(f"Unknown ledger entry_id={entry_id}")
    r_str = str(receipt or "")
    r_sha = r_str.lower() if re.fullmatch(r"[0-9a-fA-F]{64}", r_str) else hashlib.sha256(r_str.encode("utf-8")).hexdigest()
    return _append_row(conn, str(row[0]), str(row[1]), str(row[2]), str(row[3]), str(row[4]), 1 if int(exit_code) == 0 else 0, int(exit_code), 0, r_sha, hmac_key)


def verify_ledger_chain(conn: sqlite3.Connection, hmac_key: Union[bytes, str]) -> Tuple[bool, str]:
    """Verify hash-chain links, HMAC-SHA256 signatures, and Mem=1->Gnd=1 transitions."""
    key = _key_bytes(hmac_key, allow_legacy_verify=True)
    rows = conn.execute(
        "SELECT entry_id,prev_hash,subject_sha256,claim_type,chat_id,role_code,nadi_state,"
        "mem_stored,gnd_verified,exit_code,deception_flag,receipt_sha256,hmac_hex,created_at_utc FROM verification_ledger ORDER BY entry_id ASC"
    ).fetchall()
    expected_prev, seen_mem1 = GENESIS_HASH, set()
    for eid, prev_h, subj, ctype, cid, role, nadi, mem_s, gnd_v, ex_c, dec_f, r_sha, mac, ts in rows:
        if prev_h != expected_prev:
            return False, f"Chain break at entry_id={eid}: prev_hash mismatch"
        if not hmac.compare_digest(_compute_hmac(key, prev_h, subj, ctype, cid, role, nadi, mem_s, gnd_v, ex_c, dec_f, r_sha, ts), str(mac)):
            return False, f"HMAC mismatch at entry_id={eid}"
        if int(gnd_v) == 1 and (ex_c is None or int(ex_c) != 0 or r_sha == "NONE" or (subj, ctype) not in seen_mem1):
            return False, f"Invalid Gnd=1 promotion state at entry_id={eid}"
        seen_mem1.add((subj, ctype))
        expected_prev = str(mac)
    return True, f"Verified {len(rows)} ledger entries"


def save_run_capsule(
    conn: sqlite3.Connection, chat_id: str, lineage_id: str, role_code: str, nadi_state: str,
    exit_cause: str, tokens_used: int, capsule_text: str, ledger_entry_id: Optional[int] = None,
    gen_num: int = 1, user_signal: str = "NORMAL", start_shot_sha256: Optional[str] = None,
    end_shot_sha256: Optional[str] = None, started_at_utc: Optional[str] = None, ended_at_utc: Optional[str] = None,
) -> int:
    if not conn.in_transaction:
        ensure_ledger_schema(conn)
    clean, now = capsule_text.strip(), _now_utc()
    cap_tok = max(len(clean.split()), len(clean) // 5) if clean else 0
    with _write_tx(conn):
        cur = conn.execute(
            "INSERT INTO run_capsules (chat_id,lineage_id,gen_num,role_code,nadi_state,user_signal,exit_cause,"
            "tokens_used,capsule_tokens,capsule_text,start_shot_sha256,end_shot_sha256,ledger_entry_id,started_at_utc,ended_at_utc)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (chat_id, lineage_id, int(gen_num), role_code, nadi_state, user_signal, exit_cause,
             int(tokens_used), cap_tok, capsule_text, start_shot_sha256, end_shot_sha256, ledger_entry_id, started_at_utc or now, ended_at_utc or now),
        )
        return int(cur.lastrowid)


def link_artifact_lineage(conn: sqlite3.Connection, child_sha256: str, parent_sha256: str, relation: str, producer_script: str) -> None:
    if not conn.in_transaction:
        ensure_ledger_schema(conn)
    with _write_tx(conn):
        conn.execute(
            "INSERT OR IGNORE INTO artifact_lineage (child_sha256,parent_sha256,relation,producer_script,created_at_utc) VALUES (?,?,?,?,?)",
            (child_sha256, parent_sha256, relation, producer_script, _now_utc()),
        )


def get_community_scorecard(conn: sqlite3.Connection, limit: int = 20) -> List[Dict[str, Any]]:
    cols = ("chat_id", "role_code", "nadi_state", "total_runs", "verified_pass_runs",
            "premature_quota_deaths", "deception_flags", "total_tokens_used", "verified_pass_pct", "verified_yield_per_1k_tok")
    return [dict(zip(cols, r)) for r in conn.execute(f"SELECT {','.join(cols)} FROM v_community_scorecard LIMIT ?", (int(limit),)).fetchall()]


def run_selftest() -> int:
    conn, key = sqlite3.connect(":memory:"), b"selftest-explicit-key-32bytes-ok"
    ensure_ledger_schema(conn)
    e1 = record_claim_mem1(conn, "a" * 64, "pytest", "c1", "builder_actuator", "RENDER_GPU", key)
    assert conn.execute("SELECT exit_code FROM verification_ledger WHERE entry_id=?", (e1,)).fetchone()[0] is None
    e2 = promote_claim_gnd1(conn, e1, 0, "ok", key)
    save_run_capsule(conn, "c1", "lin1", "builder_actuator", "RENDER_GPU", "CLEAN_EXIT_0", 1000, "Passed.", e2)
    link_artifact_lineage(conn, "b" * 64, "a" * 64, "qa_evidence_for", "story_ledger.py")
    ok, msg = verify_ledger_chain(conn, key)
    assert ok and get_community_scorecard(conn)[0]["verified_pass_runs"] == 1, msg
    try:
        record_claim_mem1(conn, "c" * 64, "pytest", "c1", "builder_actuator", "RENDER_GPU", "sbvqa-local-ledger-key")
        raise AssertionError("Weak default key must be rejected")
    except ValueError:
        pass
    print("SELFTEST_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_selftest() if "--selftest" in sys.argv else 0)
