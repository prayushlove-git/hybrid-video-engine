# Secret Rotation Checklist (Before Onboarding Laptop 2)

> **Rule:** Laptop 1 recorded 21 `gitleaks` secret hits on disk (and earlier LLM prompt exposure of `models/agent_memory_vault/`), plus a Windows Defender `Trojan:Win32/Commando.A!ml` block and cracked `CapCut VIP 9.4.0`. Treat all Laptop 1 credentials as compromised and rotate them BEFORE pasting into Laptop 2's `.env` or `mcp_config.json`.

| # | Credential / Secret Type | Where Exposed on Laptop 1 | Required Action |
| :- | :--- | :--- | :--- |
| 1 | **Gemini API Keys (Slots A–G)** | `C:\AI_Video_Engine\.env`, `usage_data.json` (`****f9NgBwXw`), `models/agent_memory_vault/*` (earlier LLM context) | Revoke old AI Studio keys in Google Cloud / AI Studio Console and generate fresh restricted keys for Laptop 2 (`config/api_keys_vault.json`). |
| 2 | **StitchMCP Google API Key (`X-Goog-Api-Key`)** | `C:\Users\lite\.gemini\config\mcp_config.json` (+ `.bak*` backups) & `models/agent_memory_vault/` | Regenerate key in GCP Console and delete old `.bak*` config backups on Laptop 1. |
| 3 | **Context7 / Upstash Key** | `C:\Users\lite\.gemini\config\mcp_config.json` (+ `.bak*` backups) | Rotate API key in Context7/Upstash dashboard. |
| 4 | **OpenChatCut / E2B Tokens** | `plugins/openchatcut/` (`vite.config.ts`, `client-connect.verify.ts`, `settingsMediaProviders.ts`, etc.) | Rotate E2B / provider tokens if active; do not install unverified/vulnerable OpenChatCut plugin on Laptop 2. |
| 5 | **PostHog / IndexNow / WebSocket Client Keys** | `media-use/telemetry.mjs`, `archify/website/scripts/indexnow.mjs`, `superpowers/.../ws-protocol.test.js` | Rotate any live PostHog / IndexNow project keys. |
| 6 | **YouTube OAuth Client Secret & Token** | `C:\AI_Video_Engine\config\youtube_client_secret.json`, `youtube_token.json` | Revoke & re-authorize OAuth consent cleanly on Laptop 2 if YouTube upload automation is enabled. |
| 7 | **Host SSH & OS Account Hardening (Laptop 1)** | `sshd.exe` on `0.0.0.0:22`, passwordless `lite` account | Disable OpenSSH server or restrict to Tailscale/key-only auth; set Windows account password on Laptop 1 & Laptop 2. |
