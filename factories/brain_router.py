"""Deterministic <50ms Master Brain Router for the 5 Video Manufacturing Factories."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

REGISTRY_FILE = Path(__file__).resolve().parent / "FACTORY_REGISTRY.json"


def load_registry() -> dict[str, Any]:
    return json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))


def route_video_request(prompt: str) -> dict[str, Any]:
    reg = load_registry()
    tokens = set(re.findall(r"[a-z0-9_.-]+", prompt.lower()))
    lower = prompt.lower()

    best_factory = reg["factories"][0]
    best_score = -1
    scores: dict[str, int] = {}

    for fac in reg["factories"]:
        score = 0
        for kw in fac["keywords"]:
            if kw in tokens:
                score += 3
            elif kw in lower:
                score += 1
        scores[fac["id"]] = score
        if score > best_score:
            best_score = score
            best_factory = fac

    return {
        "primary_factory": best_factory["id"],
        "factory_dir": best_factory["dir"],
        "skill": best_factory["skill"],
        "machines": best_factory["machines"],
        "parts_shelves": best_factory["parts_shelves"],
        "finishing_factory": "F5_NVENC_Post_Audio_QA",
        "lookup_order": [s["name"] for s in reg["brain_lookup_order"]],
        "community_roles": [r["id"] for r in reg["community_roles"]],
        "scores": scores,
    }


if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) or "Zoom from space through clouds into castle room"
    print(json.dumps(route_video_request(query), indent=2))
