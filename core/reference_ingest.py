#!/usr/bin/env python3
"""
Zero-Key Real-World Reference Ingest & Cloud Vision Ranking
Module: core/core\\reference_ingest.py
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from google.genai import types

from core import paths  # noqa: E402

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
CORE_DIR = Path(__file__).resolve().parent
YTDLP_RUN = paths.engine_root() / "skills_library" / "ytdlp_media_ingest" / "run.py"
WORK_ROOT = paths.work_dir()

for p in (str(SCRIPTS_DIR), str(CORE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from core import media_vault, model_router  # noqa: E402
from core.stock_sources.archive_org import ArchiveOrgSource  # noqa: E402
from core.stock_sources.base import Candidate, SearchFilters  # noqa: E402
from core.stock_sources.loc import LibraryOfCongressSource  # noqa: E402
from core.stock_sources.wikimedia import WikimediaSource  # noqa: E402

_BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Accept": "application/json,image/*,video/*,*/*;q=0.8",
}


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return s[:48] or "query"


def _ffprobe_info(path: Path) -> Dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration,size",
        "-show_entries",
        "stream=codec_type,codec_name,width,height,r_frame_rate,nb_frames",
        "-of",
        "json",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=20)
    if proc.returncode != 0 or not proc.stdout.strip():
        return {"valid": False, "error": proc.stderr.strip()[:200]}
    data = json.loads(proc.stdout)
    streams = data.get("streams") or []
    vstreams = [s for s in streams if s.get("codec_type") == "video"]
    if not vstreams:
        return {"valid": False, "error": "no video/image stream"}
    vs = vstreams[0]
    fmt = data.get("format") or {}
    return {
        "valid": True,
        "width": int(vs.get("width") or 0),
        "height": int(vs.get("height") or 0),
        "codec": vs.get("codec_name"),
        "duration_sec": float(fmt.get("duration") or 0.0),
        "size_bytes": path.stat().st_size,
    }


def _safe_search_loc(query: str, filters: SearchFilters) -> List[Candidate]:
    """Resilient Library of Congress search wrapper handling 403 without aborting."""
    src = LibraryOfCongressSource()
    try:
        return src.search(query, filters)
    except Exception:
        pass
    try:
        params = {
            "q": query,
            "fo": "json",
            "c": min(filters.per_page, 10),
            "fa": "original-format:photo, print, drawing" if filters.kind == "image" else "original-format:film/video",
        }
        resp = requests.get("https://www.loc.gov/search/", params=params, headers=_BROWSER_HEADERS, timeout=20)
        if resp.status_code != 200:
            return []
        items = resp.json().get("results", []) or []
        out: List[Candidate] = []
        for item in items:
            out.extend(src._extract_candidates(item, filters.kind or "image", filters))
        return out
    except Exception:
        return []


def _pick_image_extension(cand: Candidate) -> str:
    url = cand.download_url.split("?")[0].lower()
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".webm", ".ogv"):
        if url.endswith(ext):
            return ext
    mime = str(cand.extra.get("mime", "")).lower()
    if "png" in mime:
        return ".png"
    if "webp" in mime:
        return ".webp"
    if "video" in mime or cand.kind == "video":
        return ".mp4"
    return ".jpg"


def _download_candidate(cand: Candidate, out_path: Path) -> bool:
    url = cand.download_url
    if not url:
        return False
    out_path.parent.mkdir(parents=True, exist_ok=True)
    headers = {
        "User-Agent": "OpenMontageBot/0.1 (https://github.com/calesthio/OpenMontage)",
        "Accept": "*/*",
    }
    try:
        with requests.get(url, stream=True, timeout=60, headers=headers) as resp:
            if resp.status_code != 200:
                return False
            with open(out_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1 << 16):
                    if chunk:
                        f.write(chunk)
        return out_path.exists() and out_path.stat().st_size > 10_240
    except Exception:
        return False


def rank_candidates_with_vision(
    query: str, items: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Use Gemini Vision (via model_router) following ViMax selection rules to score candidates."""
    img_items = [it for it in items if it.get("kind") == "image" and it.get("probe", {}).get("valid")][:5]
    if not img_items:
        return items

    contents: List[Any] = [
        f"You are selecting the best documentary editorial reference photograph for query: '{query}'.\n"
        "Rank each candidate 0..10 for authenticity, sharpness, recognizable landmark/subject, and zero watermark/collage clutter.\n"
        "Return strict JSON: {\"rankings\": [{\"index\": 0, \"score\": 9.0, \"subject_verified\": true, \"reason\": \"...\"}]}.\n"
    ]
    for idx, it in enumerate(img_items):
        p = Path(it["local_path"])
        raw = p.read_bytes()
        if len(raw) > 4_000_000:
            # Downscale oversized Commons originals in memory for fast API ranking
            import io
            from PIL import Image

            with Image.open(io.BytesIO(raw)) as im:
                im = im.convert("RGB")
                im.thumbnail((1280, 1280))
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=85)
                raw = buf.getvalue()
            mime = "image/jpeg"
        else:
            mime = mimetypes.guess_type(str(p))[0] or "image/jpeg"
            if mime not in ("image/jpeg", "image/png", "image/webp"):
                mime = "image/jpeg"
        contents.append(f"Candidate {idx}: source={it['source']}, title={it.get('title','')}, width={it['probe'].get('width')}, height={it['probe'].get('height')}")
        contents.append(types.Part.from_bytes(data=raw, mime_type=mime))

    schema = {
        "type": "object",
        "properties": {
            "rankings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "index": {"type": "integer"},
                        "score": {"type": "number"},
                        "subject_verified": {"type": "boolean"},
                        "reason": {"type": "string"},
                    },
                    "required": ["index", "score", "subject_verified", "reason"],
                },
            }
        },
        "required": ["rankings"],
    }
    try:
        res, meta = model_router.generate_structured_with_meta(
            "vision_qa",
            contents,
            response_schema=schema,
            max_output_tokens=1024,
            thinking_budget=None,
            timeout_ms=60_000,
        )
        score_map = {int(r["index"]): r for r in (res.get("rankings") or [])}
        for idx, it in enumerate(img_items):
            if idx in score_map:
                it["vision_rank"] = score_map[idx]
                it["vision_model"] = meta["model"]
    except Exception as exc:
        for it in img_items:
            it["vision_rank_error"] = str(exc)[:180]

    items.sort(
        key=lambda x: (
            1 if x.get("vision_rank", {}).get("subject_verified") else 0,
            float(x.get("vision_rank", {}).get("score", 0.0)),
            int(x.get("probe", {}).get("width", 0)),
        ),
        reverse=True,
    )
    return items


def ingest_references(
    project: str,
    queries: List[str],
    kind: str = "image",
    max_per_query: int = 3,
    min_width: int = 800,
    rank_with_vision: bool = True,
    use_cache: bool = True,
    aspect: Optional[str] = "16:9",
) -> Dict[str, Any]:
    """Search local CAS cache first (0 tokens); fall back to Wikimedia/Archive.org/LOC and register into CAS."""
    ref_dir = WORK_ROOT / project / "references"
    ref_dir.mkdir(parents=True, exist_ok=True)
    wiki = WikimediaSource()
    arch = ArchiveOrgSource()
    media_vault.ensure_schema()

    results_by_query: Dict[str, List[Dict[str, Any]]] = {}
    all_assets: List[Dict[str, Any]] = []
    source_status: Dict[str, str] = {"local_cache": "enabled" if use_cache else "disabled", "wikimedia": "ok", "archive_org": "ok", "loc": "not_run"}

    for q in queries:
        slug = _slugify(q)
        downloaded_for_q: List[Dict[str, Any]] = []

        # 4-gate zero-token local CAS cache lookup before any network/Vision spend
        if use_cache:
            cache_kind = "image_plate" if kind == "image" else ("video" if kind == "video" else None)
            cached_hits = media_vault.query_media_cache(
                query=q,
                kind=cache_kind,
                min_rank=7.5,
                min_token_overlap=0.6,
                aspect=aspect if kind == "image" else None,
                limit=max_per_query,
            )
            for idx_c, hit in enumerate(cached_hits):
                src_p = Path(hit["canonical_path"])
                if not src_p.is_file():
                    continue
                dst_p = ref_dir / f"{slug}_cache_{idx_c + 1:02d}{src_p.suffix.lower() or '.jpg'}"
                media_vault.link_or_copy(src_p, dst_p)
                downloaded_for_q.append({
                    "query": q,
                    "source": "local_cache",
                    "clip_id": f"cas_{hit['sha256'][:12]}",
                    "kind": "image" if hit["kind"] == "image_plate" else "video",
                    "title": hit.get("query_tags", "")[:160],
                    "license": hit.get("license"),
                    "creator": "cached_pool",
                    "source_url": hit.get("source_url"),
                    "download_url": None,
                    "local_path": str(dst_p),
                    "cas_path": str(src_p),
                    "probe": {
                        "valid": True,
                        "width": hit.get("width") or 0,
                        "height": hit.get("height") or 0,
                        "size_bytes": hit.get("size_bytes") or 0,
                    },
                    "vision_rank": {"score": hit.get("vision_rank"), "subject_verified": True, "cached": True},
                })
            if len(downloaded_for_q) >= max_per_query:
                results_by_query[q] = downloaded_for_q[:max_per_query]
                all_assets.extend(results_by_query[q])
                continue

        cands: List[Candidate] = []
        try:
            w_filters = SearchFilters(kind=kind, orientation="landscape", min_width=min_width, per_page=10)
            cands.extend(wiki.search(q, w_filters))
        except Exception as exc:
            source_status["wikimedia"] = f"error: {str(exc)[:120]}"

        if kind == "video" or len(cands) < max_per_query:
            try:
                a_filters = SearchFilters(kind="video", per_page=6, max_duration=60.0)
                cands.extend(arch.search(q, a_filters))
            except Exception as exc:
                source_status["archive_org"] = f"error: {str(exc)[:120]}"

        loc_cands = _safe_search_loc(q, SearchFilters(kind=kind, per_page=4))
        source_status["loc"] = f"returned_{len(loc_cands)}_candidates" if loc_cands else "skipped_403_or_empty"
        cands.extend(loc_cands)

        seen_urls = set()
        fresh_downloads: List[Dict[str, Any]] = []
        for idx, c in enumerate(cands):
            if len(downloaded_for_q) + len(fresh_downloads) >= max_per_query:
                break
            if not c.download_url or c.download_url in seen_urls:
                continue
            ext = _pick_image_extension(c)
            if kind == "image" and ext not in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".webm"):
                continue
            seen_urls.add(c.download_url)
            fname = f"{slug}_{idx + 1:02d}_{c.source}{ext}"
            out_path = ref_dir / fname
            if _download_candidate(c, out_path):
                probe = _ffprobe_info(out_path)
                if probe.get("valid"):
                    rec = {
                        "query": q,
                        "source": c.source,
                        "clip_id": c.clip_id,
                        "kind": c.kind,
                        "title": c.source_tags[:160],
                        "license": c.license,
                        "creator": c.creator,
                        "source_url": c.source_url,
                        "download_url": c.download_url,
                        "local_path": str(out_path),
                        "probe": probe,
                    }
                    fresh_downloads.append(rec)
                else:
                    rej_dir = ref_dir / "_rejected"
                    rej_dir.mkdir(exist_ok=True)
                    out_path.replace(rej_dir / out_path.name)

        if rank_with_vision and fresh_downloads:
            fresh_downloads = rank_candidates_with_vision(q, fresh_downloads)

        # Register freshly verified plates into immutable CAS pool + story_rag.db
        if fresh_downloads:
            with media_vault.open_db() as conn:
                for it in fresh_downloads:
                    lp = Path(it["local_path"])
                    if not lp.is_file():
                        continue
                    vscore = (it.get("vision_rank") or {}).get("score")
                    is_img = lp.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
                    if is_img:
                        cas_path, sha = media_vault.store_plate_cas(lp)
                        ph = media_vault.compute_perceptual_hashes(cas_path)
                        it["cas_path"] = str(cas_path)
                        media_vault.upsert_media_asset(
                            conn,
                            {
                                "sha256": sha,
                                "partial_hash": media_vault.fast_partial_hash(cas_path),
                                "kind": "image_plate",
                                "bucket": "Plate_Pool",
                                "engine": "Downloaded",
                                "project_slug": project,
                                "canonical_path": str(cas_path),
                                "size_bytes": cas_path.stat().st_size,
                                "width": ph.get("width") or it["probe"].get("width"),
                                "height": ph.get("height") or it["probe"].get("height"),
                                "aspect_ratio": ph.get("aspect_ratio"),
                                "dhash_hex": ph.get("dhash_hex"),
                                "phash_hex": ph.get("phash_hex"),
                                "low_entropy": ph.get("low_entropy", 0),
                                "vision_rank": float(vscore) if vscore is not None else None,
                                "license": it.get("license"),
                                "source_url": it.get("source_url"),
                                "query_tags": f"{q} {it.get('title', '')} {project}"[:1200],
                                "is_quarantined": 0,
                            },
                        )

        downloaded_for_q.extend(fresh_downloads)
        results_by_query[q] = downloaded_for_q
        all_assets.extend(downloaded_for_q)

    manifest = {
        "project": project,
        "reference_dir": str(ref_dir),
        "source_status": source_status,
        "total_verified": len(all_assets),
        "queries": results_by_query,
    }
    manifest_path = ref_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def ingest_youtube_reference(url: str, project: str, slug: Optional[str] = None, mode: str = "video") -> Dict[str, Any]:
    """Optional URL ingest via workspace ytdlp_media_ingest into work/<project>/references/."""
    out_dir = WORK_ROOT / project / "references"
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        paths.resolve_python(),
        str(YTDLP_RUN),
        "--url",
        url,
        "--out-dir",
        str(out_dir),
        "--mode",
        mode,
    ]
    if slug:
        cmd.extend(["--slug", slug])
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=240)
    return {"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}


def main() -> int:
    ap = argparse.ArgumentParser(description="Download and verify real-world stock reference media")
    ap.add_argument("--project", required=True)
    ap.add_argument("--queries", nargs="+", required=True)
    ap.add_argument("--kind", choices=["image", "video", "any"], default="image")
    ap.add_argument("--max-per-query", type=int, default=3)
    ap.add_argument("--min-width", type=int, default=800)
    ap.add_argument("--no-vision-rank", action="store_true")
    ap.add_argument("--no-cache", action="store_true", help="Bypass local CAS media_vault cache")
    ap.add_argument("--aspect", default="16:9", help="Preferred aspect ratio for cached plates (e.g. 16:9, 9:16)")
    args = ap.parse_args()

    manifest = ingest_references(
        project=args.project,
        queries=args.queries,
        kind=args.kind,
        max_per_query=args.max_per_query,
        min_width=args.min_width,
        rank_with_vision=not args.no_vision_rank,
        use_cache=not args.no_cache,
        aspect=args.aspect,
    )
    print(json.dumps({"total_verified": manifest["total_verified"], "manifest": str(Path(manifest["reference_dir"]) / "manifest.json"), "source_status": manifest["source_status"]}, indent=2))
    return 0 if manifest["total_verified"] >= len(args.queries) else 1


if __name__ == "__main__":
    raise SystemExit(main())
