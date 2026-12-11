---
name: magpie-family-router
description: Use when any sibling or agent hits HTTP 429 quota limits, rotates or onboards keys across the 7 family accounts (Slot A-G), pools free-tier Gemini/Copilot/OpenRouter/Groq access in Magpie (:3425), runs Antigravity SDK via Magpie, or offloads 24fps renders to cloud.
---

# Magpie 7-Sibling Free-Tier Pool & Cloud Render Skill

Shared runbook for all 7 family accounts (`Slot A`–`Slot G` / `slot_1`–`slot_7`) on this laptop (`127.0.0.1:3425`). Keeps coding, TTS, QA, and `1920x1080 @ 24fps` rendering running continuously at **$0 cost** without exposing secrets or starving master video gates.

## 1. Account Roles & Reserve Rule
- **`slot_1` (`Slot A` — Reserve)**: Protected in `config/rotator_policy.json` (`"reserved_production_slots": ["slot_1"]`). Used last for general `text_json` so `decide_noul`, `synthesize_tts`, `generate_image`, and YouTube OAuth stay unblocked.
- **`slot_2`–`slot_7` (`Slot B`–`Slot G` — Sibling Pool)**: Absorb daily `v1beta` API rotation alongside the shared `yetone/magpie` gateway on `http://127.0.0.1:3425`.
- **Pipeline Routing**: Toggle `"magpie_gateway": {"enabled": true}` in `config/rotator_policy.json` (or set `MAGPIE_GATEWAY_URL=http://127.0.0.1:3425`) to try Magpie first for `text_json`/`vision_qa` with automatic 7-slot `v1beta` vault fallback if `:3425` is offline. `decide_noul`, `tts`, and `image` always stay on direct `v1beta` vault slots.

## 2. Core Commands (Zero Secret Exposure)
1. **Check 7-Sibling Pool Matrix (masked)**:
   ```powershell
   python {ENGINE_ROOT}\scripts\onboard_family_pool.py --matrix
   ```
2. **Add/Refresh a Sibling's Free AI Studio `v1beta` Key** *(each sibling MUST create their key in a **unique GCP Project** — duplicate projects share one quota bucket and are rejected)*:
   ```powershell
   python {ENGINE_ROOT}\scripts\onboard_family_pool.py --onboard-slot b --project <unique-gcp-project-id>
   ```
3. **Run Coding CLI (`gemini`, `claude`, `codex`) Through Magpie** *(verifies `:3425` first; never edits `.env`)*:
   ```powershell
   powershell -ExecutionPolicy Bypass -File {ENGINE_ROOT}\scripts\magpie_shell.ps1 -- gemini
   ```
4. **Run Antigravity SDK Orchestrator via Magpie (`LocalOpenAIAgentConfig` `:3425/v1`)**:
   ```powershell
   python {ENGINE_ROOT}\scripts\core\agy_orchestrator.py --magpie --prompt "Build 10s 24fps scene brief"
   ```

## 3. Pooling All Free-Tier Subscriptions in Magpie (`magpie`)
Start the gateway via `magpie-windows-amd64` (tray/UI) or `magpie tui`:

| Free-Tier Source (x7 Siblings) | What It Unlocks | Exact Command |
|---|---|---|
| **Antigravity + Gemini CLI OAuth** | Separate free OAuth lane per Google account + auto-switch when low | `magpie accounts add antigravity` ; `magpie accounts add gemini` ; `magpie accounts switch-only agy-cli on` ; `magpie accounts auto-switch agy-cli on` |
| **GitHub Copilot Free** | Real **free Claude & GPT** coding chat/completions per GitHub account | `magpie accounts add copilot` |
| **OpenRouter `:free` / Groq / NVIDIA** | Free OSS & reasoning models with auto-failover | `magpie provider add openrouter <key>` ; `magpie provider add groq <key>` ; `magpie provider add nvidia <key>` |
| **Unified Free Routing Group** | Picks free/available accounts first and rotates automatically | `magpie group add family-free models="openrouter/*:free,copilot/*" routing=free-cheap` |
| **Check Live Remaining Quota** | Shows remaining windows across all pooled accounts | `magpie quota` |

- **Protect `slot_1` in Magpie**: `magpie gateway-key accounts <id> all google/!<slot_1_email>`.
- **Honest Free-Tier Rule**: Consumer `claude.ai` and `chatgpt.com` free web accounts do **not** issue API keys (`magpie accounts add claude|codex` requires paid Pro/Plus). Never scrape or paste browser cookies; use **Copilot Free + OpenRouter `:free` + Groq** for $0 Claude/GPT/OSS access.

## 4. Free Cloud Rendering Offload (`24fps`) & Future 2nd Laptop
- **GitHub Actions Cloud Render** (`2,000` free min/month per sibling GitHub account when the 4 GB RTX 2050 is busy/hot; render `0-239` 10s prototype first, then run `verify_master_video.py` locally before `Final_Masters`):
  ```powershell
  python {ENGINE_ROOT}\scripts\cloud_render_dispatch.py --repo <owner/repo> --comp <CompId> --frames 0-239 --dispatch
  ```
- **When Laptop #2 Arrives**: Link to this gateway via `magpie provider add remote-magpie <gateway-key>` or sync encrypted config via `magpie github on github://<owner>/<repo>`.

## 5. Hard Guardrails
- Never print, log, or paste raw API keys in chat; always use `onboard_family_pool.py` hidden prompt or Magpie UI.
- Wait for explicit `APPROVED` before editing shared `config/*.json` or launching full multi-scene renders; stop after 2 consecutive failures (`Two-Failure Stop`).
