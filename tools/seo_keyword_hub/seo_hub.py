#!/usr/bin/env python3
"""
3-Source SEO & Keyword Hub (OpenSEO + youtube-agent-skill + claude-youtube)
Module: tools/seo_keyword_hub\\seo_hub.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

ENGINE_ROOT = Path(os.environ.get("HYBRID_ENGINE_ROOT", str(Path(__file__).resolve().parents[2])))
SCRIPTS_DIR = ENGINE_ROOT
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core import model_router  # noqa: E402

HUB_ROOT = Path(__file__).resolve().parent
SKILLS_HUB = ENGINE_ROOT / "skills_hub"

SOURCES: List[Dict[str, Any]] = [
    {
        "id": "open_seo",
        "name": "OpenSEO (every-app/open-seo)",
        "path": HUB_ROOT / "open_seo" / "README.md",
        "focus": "Search-intent keyword research, competitor gap analysis, and rank/SERP terms.",
    },
    {
        "id": "youtube_agent_skill",
        "name": "YouTube Agent Skill (yt-seo)",
        "path": SKILLS_HUB / "youtube-agent-skill" / "skills" / "yt-seo" / "SKILL.md",
        "focus": "Real human search queries, first-2-lines snippet, <=15 disambiguation tags, and query-in-title test.",
    },
    {
        "id": "claude_youtube",
        "name": "Claude YouTube (AgriciDaniel)",
        "path": SKILLS_HUB / "claude-youtube" / "skills" / "claude-youtube" / "SKILL.md",
        "focus": "Retention-engineered packaging, CTR title alignment, and high-intent YouTube SEO.",
    },
]


def list_sources() -> List[Dict[str, Any]]:
    return [
        {
            "id": s["id"],
            "name": s["name"],
            "path": str(s["path"]),
            "available": s["path"].exists(),
            "focus": s["focus"],
        }
        for s in SOURCES
    ]


def get_source_spec(source_id: str) -> Dict[str, Any]:
    key = source_id.strip().lower()
    for s in SOURCES:
        if s["id"] == key:
            return s
    valid = ", ".join(s["id"] for s in SOURCES)
    raise KeyError(f"Unknown SEO source '{source_id}'. Valid: {valid}")


def _load_rubric(source_id: str) -> str:
    spec = get_source_spec(source_id)
    p = spec["path"]
    if p.exists():
        return p.read_text(encoding="utf-8", errors="replace")[:2500]
    return spec["focus"]


def run_cross_check_pipeline(topic: str, primary_source: str = "open_seo") -> Dict[str, Any]:
    """Generate keywords from primary_source, cross-check against the other 2, and re-run a refined pass."""
    primary = get_source_spec(primary_source)["id"]
    others = [s["id"] for s in SOURCES if s["id"] != primary]

    gen_prompt = (
        f"Topic: {topic}\nPrimary Source: {primary}\nRubric:\n{_load_rubric(primary)}\n"
        "Return JSON with keys: title, keywords (list of 10-15), description_hook."
    )
    draft, draft_meta = model_router.generate_structured_with_meta("text_json", gen_prompt)

    cross_checks = []
    for reviewer_id in others:
        audit_prompt = (
            f"Audit these draft keywords/title for '{topic}' using {reviewer_id} rubric:\n"
            f"Draft: {json.dumps(draft)}\nRubric:\n{_load_rubric(reviewer_id)}\n"
            "Return JSON with keys: missing (list), weak (list), fixes (list)."
        )
        audit_res, _ = model_router.generate_structured_with_meta("text_json", audit_prompt)
        cross_checks.append({"reviewer": reviewer_id, "audit": audit_res})

    rerun_prompt = (
        f"Re-run and refine the final YouTube/SEO keyword package for '{topic}'.\n"
        f"Original Draft: {json.dumps(draft)}\nCross-Check Audits: {json.dumps(cross_checks)}\n"
        "Return JSON with keys: title, final_keywords (list of 10-15), description_hook, why_improved."
    )
    refined, refined_meta = model_router.generate_structured_with_meta("text_json", rerun_prompt)

    return {
        "topic": topic,
        "primary_source": primary,
        "draft": draft,
        "cross_checks": cross_checks,
        "refined": refined,
        "meta": {"draft_slot": draft_meta.get("slot"), "refined_slot": refined_meta.get("slot")},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="3-Source SEO & Keyword Hub")
    ap.add_argument("--list", action="store_true", help="List all 3 SEO/keyword sources")
    ap.add_argument("--source", default="open_seo", help="Primary source: open_seo | youtube_agent_skill | claude_youtube")
    ap.add_argument("--topic", default=None, help="Video/page topic for Generate -> Cross-Check -> Re-Run")
    args = ap.parse_args()

    if args.list or not args.topic:
        for idx, s in enumerate(list_sources(), start=1):
            print(f"{idx}. {s['id']:<20} | available={s['available']} | {s['name']}")
        return 0

    out = run_cross_check_pipeline(args.topic, primary_source=args.source)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
