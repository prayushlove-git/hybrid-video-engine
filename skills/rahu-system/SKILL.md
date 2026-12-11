---
name: rahu-system
description: >-
  Use when enforcing RAHU RTX-2050 VRAM thresholds, GPU thermal cutoffs, 15GB disk space gates, faster-whisper offline alignment, concurrency-1 render locks, or Two-Failure Stop halts.
metadata:
  publisher: prayush-verma
  environment: "Acer Aspire 5 | NVIDIA RTX 2050 (4GB) | 512GB SSD"
---

# RAHU System Skill (Resilient Architecture for Hardware & Utility)

The RAHU System is the operational operating protocol for the Acer Aspire 5 AI Video Engine. It bridges high-level agent reasoning with low-level hardware protection, ensuring 100% fail-closed execution, 0 VRAM crashes, 0 SSD full lockups, and 0 hallucinated verification claims.

---

## 1. The 12 Core RAHU Invariants (Distilled from 106 Concepts)

Of the 106 general system design keywords, SaaS/Web multi-tenant concepts (Passkeys, SSO, OAuth, CSRF, XSS, CDNs, RLS) are strictly discarded as irrelevant overhead. The remaining 12 concepts are hardened into non-negotiable runtime guards:

1. **Memory Leaks & VRAM Gate**: 
   - Never launch a local PyTorch, faster-whisper, or LLM model if free VRAM < 2.6 GB (checked via `nvidia-smi`).
   - Two-stage faster-whisper execution: Transcribe -> unload model (`del model; torch.cuda.empty_cache()`) -> Load Wav2Vec2 alignment -> Align -> unload.
2. **Concurrency Lock**:
   - Strict single-threaded rendering: Remotion Studio runs with `--concurrency=1 --gl=angle`. Never run parallel video renders.
3. **Timeouts & Deadlock Prevention**:
   - Every subprocess call (ffmpeg, remotion, python) must have an explicit timeout (e.g. 120s max for prototype clips).
4. **Fail-Closed Error Handling & 2-Failure Stop Rule**:
   - If an API returns an error or a script fails twice consecutively, STOP immediately. Report the exact error and await user guidance.
5. **Cache Invalidation & Auto-Purge**:
   - Intermediate uncompressed frame sequences in `work/` must be auto-purged immediately once the composite `.mp4` is verified.
6. **Idempotency & State Ledger**:
   - All batch operations update `PROJECT_STATE.md`. Resuming an interrupted workflow continues from the last incomplete beat without re-running finished beats.
7. **Secrets Vault Isolation**:
   - API keys and tokens are isolated in `${VPH_ROOT}\config\api_keys_vault.json` and `account_matrix.json`. Never output raw tokens or keys to terminal logs or transcripts.
8. **7-Slot Zero-Downtime Secret Rotation**:
   - Seamlessly cycle through Slots A through G (ports 9221–9226 + slot 7) to prevent 429 quota exhaustion during long video generations.
9. **Cost & Token Monitoring**:
   - All LLM calls log token consumption into `usage_data.json` via `token_logger.py`.
10. **Pre-flight Health Checks**:
    - Run `python ${VPH_ROOT}\scripts\rahu_guard.py check-all` before any rendering or model execution.
11. **Graceful Shutdown & Signal Handling**:
    - On stop or cancellation, release all CUDA memory allocations and background daemon processes cleanly.
12. **Mirage, Whistle, Decision 1 & Anti-Slop Verification (Evidence Before Assertions)**:
    - Never claim a render is "Flawless" or "Done" without programmatic evidence from **ALL 3 mandatory primary AI QA gates**: `cactus.Mirage` (visual/OCR collision & 3–5s frame evolution), `cactus.Whistle` (16kHz STT clarity), and `gemini-decision-1` (`gemini_decisions_gatekeeper.py`).
    - `ffmpeg` / `ffprobe` are **strictly limited** to raw frame/WAV extraction, geometry/FPS metadata, `-14.0 LUFS` loudness, `silencedetect`, `blackdetect`, `freezedetect`, and synthetic pure-sine FFT rejection — **NEVER** sufficient alone for visual approval.
    - **Banned Audio & 429 Clarification**: `edge_tts` (`en-US-ChristopherNeural` etc.) and **ALL synthetic pure-sine-wave SFX tones/beeps/clicks/chimes at any frequency or duration** (no 880 Hz chimes, no 3100 Hz pings, transient or sustained; `>1 kHz` & `>= 500 Hz` caught) are strictly PROHIBITED. On HTTP 429 in Gemini TTS/API: rotate `Slots A–G` only when using the authorized 7-slot AI Studio matrix; if using a single Paid endpoint without fallback OR after 2 consecutive 429/script failures, log `CONFUSED`, release GPU memory, and STOP immediately (never fall back to `edge_tts`).
    - **Sentinel Pre-Write & Anti-Aggression Lock**: Run `sentinel_safeguard.backup_file_before_write()` before editing any existing file (`check-sentinel`), never delete user files without explicit approval, require `>= 30` non-comment LOC/sec across TSX + imports, and enforce `Q1 Hook -> Retention Answer -> Next-Q -> Payoff` standalone 30s/60s arcs + `3.0–5.0s` dynamic pacing across all 13 engines (`hybrid-video-director`).

---

## 2. Before vs After System Matrix

| Parameter | Before RAHU System | After RAHU System |
| :--- | :--- | :--- |
| **GPU VRAM Safety** | Manual terminal checks; risk of 4GB VRAM overflow and DWM crashes when models overlap. | `rahu_guard.py check-vram` blocks execution if free VRAM < 2.6 GB; faster-whisper two-stage memory split enforced. |
| **SSD Storage** | Render frames accumulate in `work/`, exhausting 512GB SSD. | Automatic `rahu_guard.py purge-work` removes uncompressed frames; guaranteed >= 15GB free disk gate. |
| **Remotion Rendering** | Inconsistent concurrency flags causing GPU thread thrashing. | Locked to `--concurrency=1 --gl=angle` in `remotion.config.ts`. |
| **API Matrix** | Manual key rotation; 429 quota errors halt production. | Automated 7-slot matrix rotation (Slots A–G) with token logging. |
| **Agent Reasoning** | Confusion from 106 web/cloud concepts; hallucination risks. | 106 keywords distilled: 87 SaaS concepts discarded, 12 core guards locked; fail-closed execution. |

---

## 3. CLI Command Reference (`rahu_guard.py`)

Always execute via the shared GPU virtual environment: `python`.

```powershell
# 1. Full Pre-Flight System Audit (Exit code 0 = PASS, 1 = FAIL)
python ${VPH_ROOT}\scripts\rahu_guard.py check-all

# 2. Check Free VRAM and GPU Temperature
python ${VPH_ROOT}\scripts\rahu_guard.py check-vram

# 3. Check Free Disk Space (C: >= 15 GB)
python ${VPH_ROOT}\scripts\rahu_guard.py check-disk

# 4. Check 7-Slot AI Studio Matrix
python ${VPH_ROOT}\scripts\rahu_guard.py check-slots

# 5. Check Remotion Studio Concurrency & Renderer Flags
python ${VPH_ROOT}\scripts\rahu_guard.py check-remotion

# 6. Verify Cactus Mirage & Whistle Runtime Readiness
python ${VPH_ROOT}\scripts\rahu_guard.py check-cactus

# 7. Verify Sentinel Safeguard & Two-Failure Stop Lock (with optional pre-write backup)
python ${VPH_ROOT}\scripts\rahu_guard.py check-sentinel --target ${VPH_ROOT}\PROJECT_STATE.md

# 8. Auto-Purge Intermediate PNG Frames
python ${VPH_ROOT}\scripts\rahu_guard.py purge-work
```

---

## 4. Operational Checklist for AI Agents

When executing any video generation, audio transcription, or heavy computation task:

- [ ] **Step 1: Pre-flight Audit**: Run `rahu_guard.py check-all`. If exit code is not 0, resolve the blocked gate before proceeding.
- [ ] **Step 2: Shared Venv**: Ensure all Python commands run strictly via `python`.
- [ ] **Step 3: Index-Locked Romanization**: When generating Hinglish captions from Devanagari, iterate by `(i, word)` so timestamps cannot drift.
- [ ] **Step 4: Prototype First**: Always render a 10-second prototype clip before rendering a full episode.
- [ ] **Step 5: Post-Render Purge**: Immediately run `rahu_guard.py purge-work` once the final `.mp4` is confirmed valid.
