#!/usr/bin/env python3
"""Deterministic Zero-ML 2-Tier Porter FTS5 Search for SBVQA story_rag.db."""
from __future__ import annotations

import argparse, json, math, os, re, sqlite3, sys, time
from pathlib import Path
from typing import Any, Dict, List, Tuple

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
from core import paths  # noqa: E402
DEFAULT_DB_PATH = paths.story_rag_db()
_STOP = frozenset({"a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how", "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "what", "with"})
_ITEMS_FTS_DDL = """
DROP TRIGGER IF EXISTS items_ai; DROP TRIGGER IF EXISTS items_ad; DROP TRIGGER IF EXISTS items_au;
DROP TABLE IF EXISTS items_fts;
CREATE VIRTUAL TABLE items_fts USING fts5(item_uid UNINDEXED, kind, id, title, tags, summary, tokenize='porter unicode61');
CREATE TRIGGER items_ai AFTER INSERT ON items BEGIN
    INSERT INTO items_fts(item_uid,kind,id,title,tags,summary) VALUES (new.item_uid,COALESCE(new.kind,''),COALESCE(new.id,''),COALESCE(new.title,''),COALESCE(new.tags,''),COALESCE(new.summary,''));
END;
CREATE TRIGGER items_ad AFTER DELETE ON items BEGIN DELETE FROM items_fts WHERE item_uid=old.item_uid; END;
CREATE TRIGGER items_au AFTER UPDATE ON items BEGIN
    DELETE FROM items_fts WHERE item_uid=old.item_uid;
    INSERT INTO items_fts(item_uid,kind,id,title,tags,summary) VALUES (new.item_uid,COALESCE(new.kind,''),COALESCE(new.id,''),COALESCE(new.title,''),COALESCE(new.tags,''),COALESCE(new.summary,''));
END;
INSERT INTO items_fts(item_uid,kind,id,title,tags,summary) SELECT item_uid,COALESCE(kind,''),COALESCE(id,''),COALESCE(title,''),COALESCE(tags,''),COALESCE(summary,'') FROM items;
"""
def ensure_search_index(conn: sqlite3.Connection) -> Dict[str, int]:
    """Ensure items_fts uses tokenize='porter unicode61' with auto-sync triggers."""
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='items_fts'").fetchone()
    trigs = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='items'").fetchall()}
    has_i = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='items'").fetchone() is not None
    if has_i and (not row or "porter" not in str(row[0]).lower() or not {"items_ai", "items_ad", "items_au"}.issubset(trigs)):
        conn.executescript(_ITEMS_FTS_DDL)
    has_m = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='media_assets'").fetchone() is not None
    return {
        "items": int(conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]) if has_i else 0,
        "media": int(conn.execute("SELECT COUNT(*) FROM media_assets WHERE is_quarantined=0").fetchone()[0]) if has_m else 0,
    }


def _query_fts(conn: sqlite3.Connection, tables: set[str], expr: str, limit: int, tier: str, primary_only: bool = False) -> List[Dict[str, Any]]:
    hits: List[Dict[str, Any]] = []
    i_expr = f"{{id title tags}} : ({expr})" if primary_only else expr
    if "items_fts" in tables:
        for uid, title, kind, bm in conn.execute("SELECT item_uid,title,kind,bm25(items_fts) FROM items_fts WHERE items_fts MATCH ? ORDER BY bm25(items_fts) LIMIT ?", (i_expr, limit)):
            hits.append({"source_table": "items", "row_key": str(uid), "title": str(title), "kind": str(kind), "score": round(-float(bm), 4), "tier": tier})
    if "media_fts" in tables and "media_assets" in tables:
        for sha, slug, kind, bm in conn.execute(
            "SELECT m.sha256,COALESCE(NULLIF(m.project_slug,''),m.canonical_path),COALESCE(m.kind,'media'),bm25(media_fts)"
            " FROM media_fts JOIN media_assets m ON m.sha256=media_fts.sha256 WHERE media_fts MATCH ? AND m.is_quarantined=0 ORDER BY bm25(media_fts) LIMIT ?",
            (expr, limit),
        ):
            hits.append({"source_table": "media_assets", "row_key": str(sha), "title": str(slug), "kind": str(kind), "score": round(-float(bm), 4), "tier": tier})
    hits.sort(key=lambda h: h["score"], reverse=True)
    return hits[:limit]
def hybrid_search(conn: sqlite3.Connection, query: str, top_k: int = 8, min_idf: float = 2.6) -> List[Dict[str, Any]]:
    """2-tier deterministic FTS5 search: strict Porter AND -> coverage+IDF-gated OR fallback."""
    tokens = list(dict.fromkeys(t for t in re.findall(r"[a-z0-9_]+", query.lower()) if len(t) >= 2 and t not in _STOP))
    if not tokens:
        return []
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    hits = _query_fts(conn, tables, " ".join(f'"{t}"' for t in tokens), top_k, "fts_and")
    if hits or len(tokens) < 2:
        return hits
    n_i = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] if "items" in tables else 0
    n_m = conn.execute("SELECT COUNT(*) FROM media_assets WHERE is_quarantined=0").fetchone()[0] if "media_assets" in tables else 0
    total_n, present, rare = max(1, int(n_i) + int(n_m)), 0, []
    eff_min_idf = min(min_idf, max(0.7, 0.55 * math.log(total_n + 1.0)))
    for tok in tokens:
        df = (int(conn.execute("SELECT COUNT(*) FROM items_fts WHERE items_fts MATCH ?", (f'{{id title tags}} : "{tok}"',)).fetchone()[0]) if "items_fts" in tables else 0)
        if "media_fts" in tables and "media_assets" in tables:
            df += int(conn.execute("SELECT COUNT(*) FROM media_fts f JOIN media_assets m ON m.sha256=f.sha256 WHERE f.media_fts MATCH ? AND m.is_quarantined=0", (f'"{tok}"',)).fetchone()[0])
        if df > 0:
            present += 1
            idf = math.log((total_n + 1.0) / (df + 1.0))
            if idf >= eff_min_idf:
                rare.append((idf, tok))
    if not rare or (present * 2) < len(tokens):
        return []
    rare.sort(reverse=True)
    return _query_fts(conn, tables, " OR ".join(f'"{t}"' for _, t in rare[:3]), top_k, "fts_idf_or", primary_only=True)


_IN_DIST = (
    "kinesin motor", "animated bar chart", "film grain lut", "vrindavan anime", "kintsugi golden",
    "neutrino cosmos", "quantum spin", "christmas bible", "coffee counter", "glitch flash shake",
    "ken burns parallax", "beat sync cuts", "lower third title", "capcut draft export", "audio ducking loudnorm",
    "blender kinetic text", "dark documentary", "whip pan transition", "halal truth", "neuralink brain",
    "titanium quantum", "shotcraft camera", "pixelfx glow", "remotion captions", "alphafold protein",
)
_OOD = (
    "pineapple lasagna", "skateboard carburetor", "medieval taxidermy alpaca", "sourdough focaccia fermentation",
    "origami flamingo knitting", "parquetry mahogany dovetail", "badminton shuttlecock stringing", "hydroponic basil fertilizer",
    "pelican estuary ornithology", "casserole zucchini parmesan", "trampoline gymnast vaulting", "crochet cardigan sleeves",
    "accordion polka sheetmusic", "beekeeping apiary hive", "kayaking fjord paddle", "embroidery thimble bobbin",
    "pomegranate chutney tamarind", "snorkel reef barnacle", "ukulele fretboard capo", "macrame hammock knots",
    "viola rosin bowhair", "bonsai juniper pruning", "checkers backgammon dice", "tiramisu mascarpone custard", "pottery stoneware kiln",
)


def run_eval(db_path: Path = DEFAULT_DB_PATH) -> int:
    with sqlite3.connect(str(db_path), timeout=10.0) as conn:
        counts = ensure_search_index(conn)
        lat_ms, in_hits, ood_fp, misses = [], 0, [], []
        for q in _IN_DIST:
            t0 = time.perf_counter(); res = hybrid_search(conn, q, top_k=5); lat_ms.append((time.perf_counter() - t0) * 1000.0)
            in_hits += int(bool(res)); (misses.append(q) if not res else None)
        for q in _OOD:
            t0 = time.perf_counter(); res = hybrid_search(conn, q, top_k=5); lat_ms.append((time.perf_counter() - t0) * 1000.0)
            ood_fp.append({"query": q, "top": res[0]}) if res else None
    lat_ms.sort()
    p95, recall = round(lat_ms[int(0.95 * (len(lat_ms) - 1))], 3), round(in_hits / len(_IN_DIST), 4)
    ok = recall >= 0.90 and len(ood_fp) == 0 and p95 < 5.0 and "kinesin motor" not in misses
    print(json.dumps({"pass": ok, "corpus": counts, "in_dist_recall": recall, "in_dist_hits": f"{in_hits}/{len(_IN_DIST)}", "misses": misses, "ood_false_positives": len(ood_fp), "p95_ms": p95}, indent=2))
    return 0 if ok else 1

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="SBVQA Deterministic Porter FTS5 Search")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB_PATH); ap.add_argument("--eval", action="store_true"); ap.add_argument("--query", type=str, default=None)
    args = ap.parse_args()
    if args.eval: raise SystemExit(run_eval(args.db))
    if args.query:
        with sqlite3.connect(str(args.db)) as c:
            ensure_search_index(c); print(json.dumps(hybrid_search(c, args.query), indent=2))
    raise SystemExit(0)
