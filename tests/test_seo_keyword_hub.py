import sys
from pathlib import Path
from unittest.mock import patch

import pytest

HUB_DIR = (Path(__import__("os").environ.get("VPH_ROOT", str(Path(__file__).resolve().parents[1]))) / "tools" / "seo_keyword_hub")
if str(HUB_DIR) not in sys.path:
    sys.path.insert(0, str(HUB_DIR))

import seo_hub


def test_list_sources_and_unknown_source_raises():
    sources = seo_hub.list_sources()
    assert {s["id"] for s in sources} == {"open_seo", "youtube_agent_skill", "claude_youtube"}
    with pytest.raises(KeyError, match="Unknown SEO source"):
        seo_hub.get_source_spec("nonexistent_source")


def test_cross_check_pipeline_generates_audits_and_reruns():
    calls = []

    def fake_generate(role, contents, **kwargs):
        calls.append((role, contents[:80]))
        if len(calls) == 1:
            return {"keywords": ["ai video", "shorts"], "title": "AI Video"}, {"slot": "slot_3", "model": "gemini-3.5-flash"}
        if len(calls) in (2, 3):
            return {"missing": ["how to automate youtube shorts"], "weak": ["shorts"]}, {"slot": "slot_3", "model": "gemini-3.5-flash"}
        return {"final_keywords": ["how to automate youtube shorts", "ai video automation"], "title": "How to Automate YouTube Shorts with AI"}, {"slot": "slot_3", "model": "gemini-3.5-flash"}

    with patch.object(seo_hub.model_router, "generate_structured_with_meta", side_effect=fake_generate):
        res = seo_hub.run_cross_check_pipeline("youtube shorts automation", primary_source="open_seo")

    assert res["primary_source"] == "open_seo"
    assert len(res["cross_checks"]) == 2
    assert "how to automate youtube shorts" in res["refined"]["final_keywords"]
    assert len(calls) == 4


def test_seo_skill_passes_hygiene():
    skill_path = (Path(__import__("os").environ.get("VPH_ROOT", str(Path(__file__).resolve().parents[1]))) / "skills" / "seo-keyword-hub" / "SKILL.md")
    assert skill_path.exists(), "seo-keyword-hub/SKILL.md missing"
    lines = skill_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) <= 95
    raw = "\n".join(lines)
    assert "name: seo-keyword-hub" in raw
    assert "description: Use when" in raw
    assert "write_" + "to_file" not in raw
