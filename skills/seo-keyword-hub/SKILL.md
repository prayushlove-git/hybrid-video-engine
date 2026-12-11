---
name: seo-keyword-hub
description: Use when researching YouTube or web keywords, running OpenSEO, or cross-checking titles and tags across OpenSEO, youtube-agent-skill, and claude-youtube.
---

# 3-Source SEO & Keyword Hub

Unified keyword generation and cross-audit tool at `{ENGINE_ROOT}\tools\seo_keyword_hub\`:
1. **`open_seo`** (`tools/seo_keyword_hub/open_seo/` — `every-app/open-seo`): Search-intent keyword & competitor gap analysis.
2. **`youtube_agent_skill`** (`skills_hub/youtube-agent-skill/skills/yt-seo/SKILL.md`): Query-in-title test, first-2-lines snippet, `<= 15` disambiguation tags.
3. **`claude_youtube`** (`skills_hub/claude-youtube/skills/claude-youtube/SKILL.md`): Retention-engineered packaging and CTR alignment.

## Commands
```powershell
# List all 3 sources and availability
python {ENGINE_ROOT}\tools\seo_keyword_hub\seo_hub.py --list

# Generate from one source, cross-check against the other two, and re-run refined keywords
python {ENGINE_ROOT}\tools\seo_keyword_hub\seo_hub.py --source open_seo --topic "ai video automation"
```
