#!/usr/bin/env python3
"""
Unified Media Vault Core Engine (SQLite WAL + FTS5 + 3-Tier Hash + pHash/dHash + CAS Pool)
Module: core/core\\media_vault.py

Zero new third-party dependencies (stdlib + PIL + numpy + sqlite3 + ffprobe).
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

try:
    import msvcrt
except ImportError:  # pragma: no cover
    msvcrt = None  # type: ignore

try:
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore

try:
    import numpy as np
    from PIL import Image

    HAS_PIL_NUMPY = True
except Exception:  # pragma: no cover
    HAS_PIL_NUMPY = False

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core import paths  # noqa: E402

ENGINE_ROOT = paths.engine_root()
DEFAULT_VAULT_DIR = paths.vault_dir()
DEFAULT_RAG_DB = paths.story_rag_db()
DEFAULT_SORTED_CACHE_DB = paths.sorted_cache_db()
DEFAULT_LOCK_PATH = DEFAULT_VAULT_DIR / "vault_ops.lock"
DEFAULT_PLATE_POOL_DIR = ENGINE_ROOT / "assets" / "media_pool" / "plates"
DEFAULT_QA_EVIDENCE_DIR = Path(
    os.environ.get(
        "VPH_QA_EVIDENCE_DIR",
        str(paths.desktop_delivery_dir().parent / "05_Images_&_Design" / "QA_Evidence"),
    )
)
NEGATIVE_BENCHMARKS_PATH = paths.config_dir() / "negative_benchmarks.json"

PARTIAL_CHUNK_BYTES = 65_536
QUARANTINE_PATH_MARKERS = (
    "\\quarantine_negative\\",
    "\\remotion_studio\\build\\public\\",
    "\\_archive_2026_12\\",
    "\\_rollback",
)
CLOUD_PLACEHOLDER_MASK = 0x00001000 | 0x00040000 | 0x00400000
INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF

STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in",
    "is", "it", "of", "on", "or", "that", "the", "to", "with", "photo", "image",
})

_MASTER_RE = re.compile(r"(?:^|[_\-\s])(master|final|showcase|1080p|4k|60s|120s|100s|300s|30s)(?:$|[_\-\s.])", re.I)
_PROTO_RE = re.compile(r"(?:^|[_\-\s])(proto|prototype|test|sample|raw|draft|act\d+|wip|smoke|preview|pass)(?:$|[_\-\s.])", re.I)
_AI_GEN_RE = re.compile(r"(?:^|[_\-\s])(flow|veo|gemini|kling|runway|sora|pika|hailuo|minimax|luma|saveclip|ai_gen|generated)(?:$|[_\-\s.])", re.I)
_YEAR_ARCHIVE_RE = re.compile(r"\b(19\d0s|20\d0s)\b", re.I)


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def win_long_path(path: Path | str) -> str:
    s = str(path)
    if os.name == "nt" and len(s) >= 248 and not s.startswith("\\\\?\\"):
        if s.startswith("\\\\"):
            return "\\\\?\\UNC\\" + s[2:]
        return "\\\\?\\" + s
    return s


def is_cloud_placeholder(path: Path) -> bool:
    """Detect OneDrive / GoogleDriveFS cloud-only stubs without triggering downloads."""
    if os.name != "nt":
        return False
    low = str(path).lower()
    if low.startswith("g:\\"):
        return True
    try:
        attrs = ctypes.windll.kernel32.GetFileAttributesW(win_long_path(path))
        if attrs == INVALID_FILE_ATTRIBUTES:
            return False
        return bool(attrs & CLOUD_PLACEHOLDER_MASK)
    except Exception:
        return False


def open_db(db_path: Path = DEFAULT_RAG_DB) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 15000;")
    return conn


def ensure_schema(db_path: Path = DEFAULT_RAG_DB) -> None:
    """Create isolated media_* tables and trigger-synced media_fts inside story_rag.db."""
    with open_db(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS media_assets (
                sha256          TEXT PRIMARY KEY,
                partial_hash    TEXT NOT NULL,
                kind            TEXT NOT NULL CHECK (kind IN ('video', 'image_plate', 'qa_screenshot', 'audio_sfx', 'tts_cache')),
                bucket          TEXT,
                engine          TEXT,
                project_slug    TEXT,
                canonical_path  TEXT NOT NULL,
                size_bytes      INTEGER NOT NULL,
                mtime_utc       TEXT NOT NULL,
                duration_sec    REAL,
                width           INTEGER,
                height          INTEGER,
                aspect_ratio    REAL,
                vcodec          TEXT,
                has_audio       INTEGER,
                dhash_hex       TEXT,
                phash_hex       TEXT,
                low_entropy     INTEGER DEFAULT 0,
                vision_rank     REAL,
                license         TEXT,
                source_url      TEXT,
                query_tags      TEXT DEFAULT '',
                is_quarantined  INTEGER DEFAULT 0,
                updated_at_utc  TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS media_locations (
                path            TEXT PRIMARY KEY,
                root_name       TEXT NOT NULL,
                sha256          TEXT REFERENCES media_assets(sha256) ON DELETE CASCADE,
                size_bytes      INTEGER NOT NULL,
                mtime_ns        INTEGER NOT NULL,
                is_cloud_stub   INTEGER DEFAULT 0,
                status          TEXT DEFAULT 'ok',
                last_seen_utc   TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS media_qa_evidence (
                video_sha256    TEXT NOT NULL REFERENCES media_assets(sha256) ON DELETE CASCADE,
                verifier_ver    TEXT NOT NULL,
                evidence_dir    TEXT NOT NULL,
                contact_sheet   TEXT,
                passed          INTEGER NOT NULL,
                ocr_tokens_json TEXT NOT NULL,
                objects_json    TEXT NOT NULL,
                violations_json TEXT NOT NULL,
                created_at_utc  TEXT NOT NULL,
                PRIMARY KEY (video_sha256, verifier_ver)
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS media_fts USING fts5(
                sha256 UNINDEXED,
                kind,
                bucket,
                engine,
                project_slug,
                canonical_path,
                query_tags,
                content='media_assets',
                content_rowid='rowid',
                tokenize='porter unicode61'
            );

            CREATE TRIGGER IF NOT EXISTS media_assets_ai AFTER INSERT ON media_assets BEGIN
                INSERT INTO media_fts(rowid, sha256, kind, bucket, engine, project_slug, canonical_path, query_tags)
                VALUES (new.rowid, new.sha256, new.kind, new.bucket, new.engine, new.project_slug, new.canonical_path, new.query_tags);
            END;

            CREATE TRIGGER IF NOT EXISTS media_assets_ad AFTER DELETE ON media_assets BEGIN
                INSERT INTO media_fts(media_fts, rowid, sha256, kind, bucket, engine, project_slug, canonical_path, query_tags)
                VALUES ('delete', old.rowid, old.sha256, old.kind, old.bucket, old.engine, old.project_slug, old.canonical_path, old.query_tags);
            END;

            CREATE TRIGGER IF NOT EXISTS media_assets_au AFTER UPDATE ON media_assets BEGIN
                INSERT INTO media_fts(media_fts, rowid, sha256, kind, bucket, engine, project_slug, canonical_path, query_tags)
                VALUES ('delete', old.rowid, old.sha256, old.kind, old.bucket, old.engine, old.project_slug, old.canonical_path, old.query_tags);
                INSERT INTO media_fts(rowid, sha256, kind, bucket, engine, project_slug, canonical_path, query_tags)
                VALUES (new.rowid, new.sha256, new.kind, new.bucket, new.engine, new.project_slug, new.canonical_path, new.query_tags);
            END;

            CREATE INDEX IF NOT EXISTS idx_media_kind_quarantine ON media_assets(kind, is_quarantined, vision_rank);
            CREATE INDEX IF NOT EXISTS idx_media_loc_sha ON media_locations(sha256);
            """
        )


@contextlib.contextmanager
def vault_lock(lock_path: Path = DEFAULT_LOCK_PATH, blocking: bool = False) -> Iterator[bool]:
    """Acquire an OS-level non-blocking or blocking lockfile (msvcrt on Windows, flock on POSIX)."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "a+b")
    acquired = False
    try:
        fh.seek(0)
        if fh.tell() == 0:
            fh.write(b"0")
            fh.flush()
        fh.seek(0)
        if msvcrt is not None:
            mode = msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK
            try:
                msvcrt.locking(fh.fileno(), mode, 1)
                acquired = True
            except OSError:
                acquired = False
        elif fcntl is not None:
            flags = fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB)
            try:
                fcntl.flock(fh.fileno(), flags)
                acquired = True
            except OSError:
                acquired = False
        else:
            acquired = True
        yield acquired
    finally:
        if acquired:
            try:
                if msvcrt is not None:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                elif fcntl is not None:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        fh.close()


def fast_partial_hash(path: Path, size: Optional[int] = None) -> str:
    lp = win_long_path(path)
    sz = size if size is not None else os.stat(lp).st_size
    h = hashlib.blake2b(digest_size=16)
    h.update(str(sz).encode("ascii"))
    with open(lp, "rb") as fh:
        if sz <= PARTIAL_CHUNK_BYTES * 3:
            h.update(fh.read())
        else:
            h.update(fh.read(PARTIAL_CHUNK_BYTES))
            fh.seek(sz // 2 - PARTIAL_CHUNK_BYTES // 2)
            h.update(fh.read(PARTIAL_CHUNK_BYTES))
            fh.seek(max(0, sz - PARTIAL_CHUNK_BYTES))
            h.update(fh.read(PARTIAL_CHUNK_BYTES))
    return h.hexdigest()


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(win_long_path(path), "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def hash_file_cascade(path: Path, conn: Optional[sqlite3.Connection] = None) -> Tuple[str, str, int, int]:
    """3-tier hash cascade: stat-cache -> partial BLAKE2b -> full SHA-256."""
    st = os.stat(win_long_path(path))
    sz = int(st.st_size)
    mtime_ns = int(st.st_mtime_ns)
    p_str = str(path)
    if conn is not None:
        row = conn.execute(
            """
            SELECT l.sha256, a.partial_hash
            FROM media_locations l
            JOIN media_assets a ON a.sha256 = l.sha256
            WHERE l.path = ? AND l.size_bytes = ? AND l.mtime_ns = ?
            """,
            (p_str, sz, mtime_ns),
        ).fetchone()
        if row and row["sha256"] and row["partial_hash"]:
            return str(row["sha256"]), str(row["partial_hash"]), sz, mtime_ns
    ph = fast_partial_hash(path, sz)
    sha = compute_sha256(path)
    return sha, ph, sz, mtime_ns


def _dct2_32x32(arr: "np.ndarray") -> "np.ndarray":
    """Pure-numpy 2D Type-II DCT on a 32x32 float32 block (zero scipy/imagehash dependency)."""
    n = arr.shape[0]
    k = np.arange(n, dtype=np.float32)[:, None]
    i = np.arange(n, dtype=np.float32)[None, :]
    basis = np.cos(np.pi * (2.0 * i + 1.0) * k / (2.0 * n))
    basis[0, :] *= 1.0 / np.sqrt(2.0)
    basis *= np.sqrt(2.0 / n)
    return basis @ arr @ basis.T


def compute_perceptual_hashes(image_path: Path) -> Dict[str, Any]:
    """Compute 64-bit dHash + 2D-DCT pHash as 16-char hex TEXT with dark-frame entropy guard."""
    if not HAS_PIL_NUMPY or image_path.suffix.lower() == ".svg":
        return {"dhash_hex": None, "phash_hex": None, "low_entropy": 0, "width": None, "height": None, "aspect_ratio": None}
    try:
        with Image.open(win_long_path(image_path)) as im:
            w, h = im.size
            if w <= 0 or h <= 0:
                return {"dhash_hex": None, "phash_hex": None, "low_entropy": 1, "width": w, "height": h, "aspect_ratio": None}
            gray = im.convert("L")
            arr32 = np.asarray(gray.resize((32, 32), Image.Resampling.LANCZOS), dtype=np.float32)
            std_dev = float(np.std(arr32))

            # 9x8 dHash
            small = np.asarray(gray.resize((9, 8), Image.Resampling.LANCZOS), dtype=np.int16)
            dbits = (small[:, 1:] > small[:, :-1]).flatten()
            dval = 0
            for b in dbits:
                dval = (dval << 1) | int(b)
            pop = int(dbits.sum())

            # 32x32 -> top-left 8x8 DCT pHash (excluding DC [0,0])
            dct = _dct2_32x32(arr32)[:8, :8]
            flat_ac = dct.flatten()[1:]
            med = float(np.median(flat_ac))
            pbits = (dct.flatten() > med)
            pval = 0
            for b in pbits:
                pval = (pval << 1) | int(b)

            low_entropy = int(std_dev < 12.0 or pop < 8 or pop > 56)
            return {
                "dhash_hex": None if low_entropy else f"{dval:016x}",
                "phash_hex": None if low_entropy else f"{pval:016x}",
                "low_entropy": low_entropy,
                "width": int(w),
                "height": int(h),
                "aspect_ratio": round(w / max(1, h), 4),
            }
    except Exception:
        return {"dhash_hex": None, "phash_hex": None, "low_entropy": 0, "width": None, "height": None, "aspect_ratio": None}


def hamming_hex64(a_hex: Optional[str], b_hex: Optional[str]) -> int:
    if not a_hex or not b_hex:
        return 64
    return (int(a_hex, 16) ^ int(b_hex, 16)).bit_count()


def load_blocked_sha256(neg_path: Path = NEGATIVE_BENCHMARKS_PATH) -> set[str]:
    if not neg_path.is_file():
        return set()
    try:
        data = json.loads(neg_path.read_text(encoding="utf-8"))
        blocked = data.get("blocked_sha256") or {}
        return {str(k).lower() for k in blocked.keys()}
    except Exception:
        return set()


def is_quarantined(sha256: Optional[str], path: Path, blocked_set: Optional[set[str]] = None) -> bool:
    norm = "\\" + str(path).lower().replace("/", "\\").strip("\\") + "\\"
    if any(m in norm for m in QUARANTINE_PATH_MARKERS):
        return True
    if sha256:
        bset = blocked_set if blocked_set is not None else load_blocked_sha256()
        if sha256.lower() in bset:
            return True
    return False


def classify_video_bucket(path: Path, root_name: str = "") -> Tuple[str, str]:
    """Classify a video into (bucket, engine) using word-boundary rules (never matches '1960s')."""
    name = path.name
    low_full = str(path).lower().replace("/", "\\")

    # Engine detection
    if "remotion_studio" in low_full or "remotion" in low_full:
        engine = "Remotion"
    elif "stair3" in low_full or "_3d" in low_full or "tearide" in low_full:
        engine = "STAIR-3"
    elif "hyperframes" in low_full:
        engine = "HyperFrames"
    elif "blender" in low_full or "3d_passes" in low_full:
        engine = "Blender"
    elif "flow_clips" in low_full or "\\flow\\" in low_full or "veo" in low_full or "thebox_flow" in low_full:
        engine = "Flow_Veo"
    elif "gemini" in low_full:
        engine = "Gemini"
    elif any(tok in low_full for tok in ("reference_downloads", "whatsapp", "\\downloads\\", "saveclip", "archive_org", "ig_reels")):
        engine = "Downloaded"
    else:
        engine = "Unknown"

    # Bucket classification
    if "\\final_masters\\" in low_full:
        return "Final_Masters", engine
    if "\\prototypes\\" in low_full or "\\3d_passes\\" in low_full or "\\segments\\" in low_full:
        return "Prototypes", engine
    if "\\ai_generated\\" in low_full or "\\flow_clips\\" in low_full or "\\flow\\" in low_full or "thebox_flow" in low_full:
        return "AI_Generated", engine
    if any(tok in low_full for tok in ("reference_downloads", "\\references\\", "whatsapp", "ig_reels", "videos animation idea")):
        return "Downloaded_&_Reference", engine

    if _AI_GEN_RE.search(name):
        return "AI_Generated", engine if engine != "Unknown" else "Flow_Veo"
    if _PROTO_RE.search(name):
        return "Prototypes", engine
    if _MASTER_RE.search(name) and not _YEAR_ARCHIVE_RE.search(name):
        return "Final_Masters", engine
    if root_name in ("downloads", "documents") or "reference" in low_full:
        return "Downloaded_&_Reference", engine
    return "Downloaded_&_Reference", engine


def _ensure_sorted_cache(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sorted_cache (
            cache_key TEXT PRIMARY KEY,
            namespace TEXT NOT NULL,
            value_json TEXT NOT NULL,
            created_at REAL NOT NULL,
            expires_at REAL NOT NULL,
            hit_count INTEGER NOT NULL DEFAULT 0
        )
        """
    )


def probe_video_cached(
    video_path: Path,
    sha256: Optional[str] = None,
    cache_db: Path = DEFAULT_SORTED_CACHE_DB,
    timeout_sec: int = 15,
) -> Dict[str, Any]:
    """Probe video via ffprobe and cache result in sorted_cache.db (ns='ffprobe_v1')."""
    cache_key = f"ffprobe_v1:{sha256}" if sha256 else None
    if cache_key:
        try:
            with open_db(cache_db) as cconn:
                _ensure_sorted_cache(cconn)
                row = cconn.execute(
                    "SELECT value_json FROM sorted_cache WHERE cache_key = ? AND namespace = 'ffprobe_v1'",
                    (cache_key,),
                ).fetchone()
                if row:
                    cconn.execute("UPDATE sorted_cache SET hit_count = hit_count + 1 WHERE cache_key = ?", (cache_key,))
                    return json.loads(row["value_json"])
        except sqlite3.Error:
            pass

    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration,size",
        "-show_entries", "stream=codec_type,codec_name,width,height,r_frame_rate,channels",
        "-of", "json",
        win_long_path(video_path),
    ]
    kwargs: Dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "stdin": subprocess.DEVNULL,
        "timeout": timeout_sec,
        "check": False,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(cmd, **kwargs)
        if proc.returncode != 0 or not proc.stdout.strip():
            return {"ok": False, "error": (proc.stderr or "ffprobe_failed").strip()[:180]}
        data = json.loads(proc.stdout)
        streams = data.get("streams") or []
        vstreams = [s for s in streams if s.get("codec_type") == "video"]
        astreams = [s for s in streams if s.get("codec_type") == "audio"]
        fmt = data.get("format") or {}
        if not vstreams:
            return {"ok": False, "error": "no_video_stream"}
        vs = vstreams[0]
        w = int(vs.get("width") or 0)
        h = int(vs.get("height") or 0)
        res: Dict[str, Any] = {
            "ok": True,
            "duration_sec": round(float(fmt.get("duration") or 0.0), 3),
            "width": w,
            "height": h,
            "aspect_ratio": round(w / max(1, h), 4) if w and h else None,
            "vcodec": vs.get("codec_name"),
            "has_audio": 1 if astreams else 0,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:180]}

    if cache_key and res.get("ok"):
        try:
            now_ts = time.time()
            with open_db(cache_db) as cconn:
                _ensure_sorted_cache(cconn)
                cconn.execute(
                    """
                    INSERT OR REPLACE INTO sorted_cache (cache_key, namespace, value_json, created_at, expires_at, hit_count)
                    VALUES (?, 'ffprobe_v1', ?, ?, ?, 0)
                    """,
                    (cache_key, json.dumps(res), now_ts, now_ts + 365 * 86400),
                )
        except sqlite3.Error:
            pass
    return res


def store_plate_cas(src_path: Path, pool_dir: Path = DEFAULT_PLATE_POOL_DIR) -> Tuple[Path, str]:
    """Store a verified reference plate in the immutable CAS pool (<pool>/<sha2>/<sha256><ext>)."""
    sha = compute_sha256(src_path)
    ext = src_path.suffix.lower() or ".jpg"
    dest_dir = pool_dir / sha[:2]
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{sha}{ext}"
    if not dest.exists():
        tmp = dest_dir / f".{sha}.{os.getpid()}.tmp"
        shutil.copy2(win_long_path(src_path), win_long_path(tmp))
        os.replace(win_long_path(tmp), win_long_path(dest))
    return dest, sha


def link_or_copy(src: Path, dst: Path) -> Path:
    """Link on same NTFS volume (fallback: atomic copy) without clobbering existing valid file."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        return dst
    try:
        os.link(win_long_path(src), win_long_path(dst))
        return dst
    except OSError:
        tmp = dst.with_name(f".{dst.name}.{os.getpid()}.part")
        shutil.copy2(win_long_path(src), win_long_path(tmp))
        os.replace(win_long_path(tmp), win_long_path(dst))
        return dst


def upsert_media_asset(conn: sqlite3.Connection, rec: Dict[str, Any]) -> None:
    now = _now_utc()
    conn.execute(
        """
        INSERT INTO media_assets (
            sha256, partial_hash, kind, bucket, engine, project_slug, canonical_path,
            size_bytes, mtime_utc, duration_sec, width, height, aspect_ratio, vcodec,
            has_audio, dhash_hex, phash_hex, low_entropy, vision_rank, license,
            source_url, query_tags, is_quarantined, updated_at_utc
        ) VALUES (
            :sha256, :partial_hash, :kind, :bucket, :engine, :project_slug, :canonical_path,
            :size_bytes, :mtime_utc, :duration_sec, :width, :height, :aspect_ratio, :vcodec,
            :has_audio, :dhash_hex, :phash_hex, :low_entropy, :vision_rank, :license,
            :source_url, :query_tags, :is_quarantined, :updated_at_utc
        )
        ON CONFLICT(sha256) DO UPDATE SET
            bucket = COALESCE(excluded.bucket, media_assets.bucket),
            engine = COALESCE(excluded.engine, media_assets.engine),
            project_slug = COALESCE(excluded.project_slug, media_assets.project_slug),
            canonical_path = CASE
                WHEN excluded.canonical_path LIKE '%\\01_Videos\\%' OR excluded.canonical_path LIKE '%\\media_pool\\%'
                THEN excluded.canonical_path ELSE media_assets.canonical_path END,
            duration_sec = COALESCE(excluded.duration_sec, media_assets.duration_sec),
            width = COALESCE(excluded.width, media_assets.width),
            height = COALESCE(excluded.height, media_assets.height),
            aspect_ratio = COALESCE(excluded.aspect_ratio, media_assets.aspect_ratio),
            vcodec = COALESCE(excluded.vcodec, media_assets.vcodec),
            has_audio = COALESCE(excluded.has_audio, media_assets.has_audio),
            dhash_hex = COALESCE(excluded.dhash_hex, media_assets.dhash_hex),
            phash_hex = COALESCE(excluded.phash_hex, media_assets.phash_hex),
            low_entropy = COALESCE(excluded.low_entropy, media_assets.low_entropy),
            vision_rank = MAX(COALESCE(media_assets.vision_rank, -1.0), COALESCE(excluded.vision_rank, -1.0)),
            license = COALESCE(excluded.license, media_assets.license),
            source_url = COALESCE(excluded.source_url, media_assets.source_url),
            query_tags = CASE
                WHEN length(excluded.query_tags) > length(media_assets.query_tags) THEN excluded.query_tags
                ELSE media_assets.query_tags END,
            is_quarantined = MAX(media_assets.is_quarantined, excluded.is_quarantined),
            updated_at_utc = excluded.updated_at_utc
        """,
        {
            "sha256": rec["sha256"],
            "partial_hash": rec.get("partial_hash") or rec["sha256"][:32],
            "kind": rec["kind"],
            "bucket": rec.get("bucket"),
            "engine": rec.get("engine"),
            "project_slug": rec.get("project_slug"),
            "canonical_path": str(rec["canonical_path"]),
            "size_bytes": int(rec.get("size_bytes") or 0),
            "mtime_utc": rec.get("mtime_utc") or now,
            "duration_sec": rec.get("duration_sec"),
            "width": rec.get("width"),
            "height": rec.get("height"),
            "aspect_ratio": rec.get("aspect_ratio"),
            "vcodec": rec.get("vcodec"),
            "has_audio": rec.get("has_audio"),
            "dhash_hex": rec.get("dhash_hex"),
            "phash_hex": rec.get("phash_hex"),
            "low_entropy": int(rec.get("low_entropy") or 0),
            "vision_rank": rec.get("vision_rank"),
            "license": rec.get("license"),
            "source_url": rec.get("source_url"),
            "query_tags": str(rec.get("query_tags") or ""),
            "is_quarantined": int(rec.get("is_quarantined") or 0),
            "updated_at_utc": now,
        },
    )


def upsert_media_location(
    conn: sqlite3.Connection,
    path: Path,
    root_name: str,
    sha256: Optional[str],
    size_bytes: int,
    mtime_ns: int,
    is_cloud_stub: bool = False,
    status: str = "ok",
) -> None:
    conn.execute(
        """
        INSERT INTO media_locations (path, root_name, sha256, size_bytes, mtime_ns, is_cloud_stub, status, last_seen_utc)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(path) DO UPDATE SET
            root_name = excluded.root_name,
            sha256 = COALESCE(excluded.sha256, media_locations.sha256),
            size_bytes = excluded.size_bytes,
            mtime_ns = excluded.mtime_ns,
            is_cloud_stub = excluded.is_cloud_stub,
            status = excluded.status,
            last_seen_utc = excluded.last_seen_utc
        """,
        (str(path), root_name, sha256, int(size_bytes), int(mtime_ns), int(is_cloud_stub), status, _now_utc()),
    )


def save_qa_evidence(
    video_path: Path,
    verifier_ver: str,
    project_slug: str,
    keyframe_jpegs: List[Tuple[int, float, bytes]],
    passed: bool,
    ocr_tokens: List[str],
    objects: List[str],
    violations: List[Dict[str, Any]],
    db_path: Path = DEFAULT_RAG_DB,
    evidence_root: Path = DEFAULT_QA_EVIDENCE_DIR,
) -> Dict[str, Any]:
    """Persist Mirage/FFmpeg QA keyframes + contact sheet + SQLite receipt keyed by (video_sha256, verifier_ver)."""
    ensure_schema(db_path)
    sha = compute_sha256(video_path)
    st = os.stat(win_long_path(video_path))
    safe_proj = re.sub(r"[^a-zA-Z0-9_\-]+", "_", project_slug or "general").strip("_") or "general"
    ev_dir = evidence_root / safe_proj / sha[:12]
    ev_dir.mkdir(parents=True, exist_ok=True)

    saved_frames: List[Path] = []
    for idx_k, (fidx, sec, jpg_bytes) in enumerate(keyframe_jpegs):
        fp = ev_dir / f"kf_{idx_k:02d}_f{fidx}_{sec:.1f}s.jpg"
        fp.write_bytes(jpg_bytes)
        saved_frames.append(fp)

    contact_sheet_path: Optional[Path] = None
    if HAS_PIL_NUMPY and saved_frames:
        try:
            thumbs = []
            for fp in saved_frames[:8]:
                with Image.open(fp) as im:
                    thumbs.append(im.convert("RGB").resize((320, 180), Image.Resampling.LANCZOS))
            cols = min(4, len(thumbs))
            rows = (len(thumbs) + cols - 1) // cols
            sheet = Image.new("RGB", (cols * 320, rows * 180), (16, 18, 24))
            for i, th in enumerate(thumbs):
                sheet.paste(th, ((i % cols) * 320, (i // cols) * 180))
            contact_sheet_path = ev_dir / "contact_sheet.jpg"
            sheet.save(contact_sheet_path, format="JPEG", quality=82)
        except Exception:
            contact_sheet_path = None

    receipt = {
        "video_sha256": sha,
        "video_path": str(video_path),
        "verifier_ver": verifier_ver,
        "project_slug": safe_proj,
        "passed": bool(passed),
        "ocr_tokens": ocr_tokens,
        "objects": objects,
        "violations": violations,
        "contact_sheet": str(contact_sheet_path) if contact_sheet_path else None,
        "saved_frames": [str(p) for p in saved_frames],
        "created_at_utc": _now_utc(),
    }
    (ev_dir / "qa_receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    with open_db(db_path) as conn:
        bucket, engine = classify_video_bucket(video_path)
        upsert_media_asset(
            conn,
            {
                "sha256": sha,
                "partial_hash": fast_partial_hash(video_path, st.st_size),
                "kind": "video",
                "bucket": bucket,
                "engine": engine,
                "project_slug": safe_proj,
                "canonical_path": str(video_path),
                "size_bytes": st.st_size,
                "mtime_utc": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "query_tags": " ".join(sorted(set(ocr_tokens + objects + [safe_proj, video_path.stem])))[:1500],
                "is_quarantined": int(is_quarantined(sha, video_path)),
            },
        )
        conn.execute(
            """
            INSERT INTO media_qa_evidence (
                video_sha256, verifier_ver, evidence_dir, contact_sheet, passed,
                ocr_tokens_json, objects_json, violations_json, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(video_sha256, verifier_ver) DO UPDATE SET
                evidence_dir = excluded.evidence_dir,
                contact_sheet = excluded.contact_sheet,
                passed = excluded.passed,
                ocr_tokens_json = excluded.ocr_tokens_json,
                objects_json = excluded.objects_json,
                violations_json = excluded.violations_json,
                created_at_utc = excluded.created_at_utc
            """,
            (
                sha,
                verifier_ver,
                str(ev_dir),
                str(contact_sheet_path) if contact_sheet_path else None,
                int(bool(passed)),
                json.dumps(ocr_tokens),
                json.dumps(objects),
                json.dumps(violations),
                receipt["created_at_utc"],
            ),
        )
        if contact_sheet_path and contact_sheet_path.is_file():
            cs_sha = compute_sha256(contact_sheet_path)
            cs_ph = compute_perceptual_hashes(contact_sheet_path)
            upsert_media_asset(
                conn,
                {
                    "sha256": cs_sha,
                    "partial_hash": fast_partial_hash(contact_sheet_path),
                    "kind": "qa_screenshot",
                    "bucket": "QA_Evidence",
                    "engine": engine,
                    "project_slug": safe_proj,
                    "canonical_path": str(contact_sheet_path),
                    "size_bytes": contact_sheet_path.stat().st_size,
                    "mtime_utc": receipt["created_at_utc"],
                    "width": cs_ph.get("width"),
                    "height": cs_ph.get("height"),
                    "aspect_ratio": cs_ph.get("aspect_ratio"),
                    "dhash_hex": cs_ph.get("dhash_hex"),
                    "phash_hex": cs_ph.get("phash_hex"),
                    "low_entropy": cs_ph.get("low_entropy", 0),
                    "query_tags": f"qa contact sheet {safe_proj} {video_path.stem} " + " ".join(ocr_tokens[:12]),
                    "is_quarantined": 0,
                },
            )
    return receipt


def lookup_qa_evidence(
    video_path: Path,
    verifier_ver: Optional[str] = None,
    db_path: Path = DEFAULT_RAG_DB,
) -> Optional[Dict[str, Any]]:
    """Return persisted Mirage/FFmpeg QA receipt if (video_sha256, verifier_ver) is cached."""
    if not db_path.is_file() or not video_path.is_file():
        return None
    ensure_schema(db_path)
    sha = compute_sha256(video_path)
    with open_db(db_path) as conn:
        if verifier_ver:
            row = conn.execute(
                "SELECT * FROM media_qa_evidence WHERE video_sha256 = ? AND verifier_ver = ?",
                (sha, verifier_ver),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM media_qa_evidence WHERE video_sha256 = ? ORDER BY created_at_utc DESC LIMIT 1",
                (sha,),
            ).fetchone()
        if not row:
            return None
        return {
            "video_sha256": row["video_sha256"],
            "verifier_ver": row["verifier_ver"],
            "evidence_dir": row["evidence_dir"],
            "contact_sheet": row["contact_sheet"],
            "passed": bool(row["passed"]),
            "ocr_tokens": json.loads(row["ocr_tokens_json"]),
            "objects": json.loads(row["objects_json"]),
            "violations": json.loads(row["violations_json"]),
            "created_at_utc": row["created_at_utc"],
        }


def _query_tokens(text: str) -> List[str]:
    toks = [t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) >= 2 and t not in STOPWORDS]
    return toks


def _parse_aspect(aspect: Optional[str]) -> Optional[float]:
    if not aspect:
        return None
    if ":" in aspect:
        a, b = aspect.split(":", 1)
        try:
            return float(a) / max(1e-6, float(b))
        except ValueError:
            return None
    try:
        return float(aspect)
    except ValueError:
        return None


def query_media_cache(
    query: str,
    kind: Optional[str] = None,
    min_rank: Optional[float] = None,
    min_token_overlap: float = 0.0,
    aspect: Optional[str] = None,
    limit: int = 8,
    require_exists: bool = True,
    db_path: Path = DEFAULT_RAG_DB,
) -> List[Dict[str, Any]]:
    """4-gate zero-token hybrid FTS5 lookup (quarantine-filtered, existence/rank/overlap/aspect gated)."""
    if not db_path.is_file():
        return []
    ensure_schema(db_path)
    q_toks = _query_tokens(query)
    if not q_toks:
        return []
    fts_expr = " OR ".join(f'"{t}"*' for t in q_toks[:12])
    target_ar = _parse_aspect(aspect)

    sql = """
        SELECT a.*, bm25(media_fts) AS bm25_score
        FROM media_fts
        JOIN media_assets a ON a.rowid = media_fts.rowid
        WHERE media_fts MATCH ? AND a.is_quarantined = 0
    """
    params: List[Any] = [fts_expr]
    if kind:
        sql += " AND a.kind = ?"
        params.append(kind)
    if min_rank is not None:
        sql += " AND COALESCE(a.vision_rank, -1.0) >= ?"
        params.append(float(min_rank))
    sql += " ORDER BY bm25_score ASC LIMIT ?"
    params.append(max(limit * 5, 30))

    hits: List[Dict[str, Any]] = []
    q_set = set(q_toks)
    with open_db(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
        for r in rows:
            cpath = Path(r["canonical_path"])
            if require_exists and not cpath.is_file():
                continue
            hay = " ".join(
                str(r[k] or "") for k in ("query_tags", "project_slug", "canonical_path", "bucket", "engine")
            ).lower()
            hay_toks = set(re.findall(r"[a-z0-9]+", hay))
            overlap = len(q_set & hay_toks) / max(1, len(q_set))
            if overlap < min_token_overlap:
                continue
            if target_ar is not None and r["aspect_ratio"]:
                if abs(float(r["aspect_ratio"]) - target_ar) > 0.25:
                    continue
            item = dict(r)
            item["token_overlap"] = round(overlap, 3)
            hits.append(item)
            if len(hits) >= limit:
                break
    hits.sort(key=lambda x: (-x["token_overlap"], float(x.get("bm25_score") or 0.0)))
    return hits[:limit]


def find_similar_images(
    image_path: Path,
    max_hamming: int = 6,
    db_path: Path = DEFAULT_RAG_DB,
) -> List[Dict[str, Any]]:
    """Find perceptual near-duplicates (dHash + pHash, aspect-compatible, ignoring low-entropy frames)."""
    if not db_path.is_file():
        return []
    ph = compute_perceptual_hashes(image_path)
    if ph.get("low_entropy") or not ph.get("dhash_hex"):
        return []
    q_d, q_p, q_ar = ph["dhash_hex"], ph["phash_hex"], ph["aspect_ratio"]
    matches: List[Dict[str, Any]] = []
    with open_db(db_path) as conn:
        rows = conn.execute(
            """
            SELECT sha256, canonical_path, dhash_hex, phash_hex, aspect_ratio, vision_rank
            FROM media_assets
            WHERE kind IN ('image_plate', 'qa_screenshot')
              AND is_quarantined = 0 AND low_entropy = 0 AND dhash_hex IS NOT NULL
            """
        ).fetchall()
        for r in rows:
            if q_ar and r["aspect_ratio"] and abs(float(r["aspect_ratio"]) - float(q_ar)) > 0.20:
                continue
            dd = hamming_hex64(q_d, r["dhash_hex"])
            dp = hamming_hex64(q_p, r["phash_hex"]) if (q_p and r["phash_hex"]) else dd
            if dd <= max_hamming and dp <= max_hamming + 4:
                matches.append({
                    "sha256": r["sha256"],
                    "canonical_path": r["canonical_path"],
                    "dhash_dist": dd,
                    "phash_dist": dp,
                    "vision_rank": r["vision_rank"],
                })
    matches.sort(key=lambda m: (m["dhash_dist"], m["phash_dist"]))
    return matches


def main() -> int:
    parser = argparse.ArgumentParser(description="Unified Media Vault CLI (Zero-Token Local Cache & Lookup)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init-schema", help="Initialize isolated WAL media_* tables in story_rag.db")
    p_init.add_argument("--db", type=Path, default=DEFAULT_RAG_DB)

    p_q = sub.add_parser("query", help="Zero-token hybrid FTS5 lookup across cached media")
    p_q.add_argument("--query", required=True)
    p_q.add_argument("--kind", default=None, choices=["video", "image_plate", "qa_screenshot", "audio_sfx", "tts_cache"])
    p_q.add_argument("--min-rank", type=float, default=None)
    p_q.add_argument("--min-overlap", type=float, default=0.0)
    p_q.add_argument("--aspect", default=None)
    p_q.add_argument("--limit", type=int, default=8)
    p_q.add_argument("--db", type=Path, default=DEFAULT_RAG_DB)

    p_qa = sub.add_parser("qa-lookup", help="Look up persisted Mirage/FFmpeg QA evidence for a video")
    p_qa.add_argument("--video", type=Path, required=True)
    p_qa.add_argument("--verifier-ver", default=None)
    p_qa.add_argument("--db", type=Path, default=DEFAULT_RAG_DB)

    args = parser.parse_args()
    if args.cmd == "init-schema":
        ensure_schema(args.db)
        print(json.dumps({"status": "ok", "db": str(args.db)}, indent=2))
        return 0
    if args.cmd == "query":
        hits = query_media_cache(
            query=args.query,
            kind=args.kind,
            min_rank=args.min_rank,
            min_token_overlap=args.min_overlap,
            aspect=args.aspect,
            limit=args.limit,
            db_path=args.db,
        )
        print(json.dumps({"count": len(hits), "hits": hits}, indent=2))
        return 0
    if args.cmd == "qa-lookup":
        rec = lookup_qa_evidence(args.video, verifier_ver=args.verifier_ver, db_path=args.db)
        print(json.dumps({"hit": rec is not None, "evidence": rec}, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
