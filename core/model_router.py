#!/usr/bin/env python3
"""
Unified Model & 7-Slot Failover API Router (Single Source of Truth)

Enforces:
- Strict v1beta HttpOptions on all google-genai clients.
- Automatic in-memory 7-slot failover across api_keys_vault.json on 429/5xx (never mutates vault on disk).
- Isolation from GOOGLE_APPLICATION_CREDENTIALS ADC during AI Studio calls.
- video_policy.json blocked_models / free_tier_skip_models enforcement per slot billing_tier.
- Per-(slot, model) cooldowns (10m on transient 429/503/504/timeout, 24h on Free-Tier 429 limit:0).
- Thinking-starvation retry (doubled max_output_tokens on HTTP 200 empty text + MAX_TOKENS).
- Zero offline mock fallback (fail-closed ModelRouterExhaustedError).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from google import genai
from google.genai import types

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core import paths  # noqa: E402

VAULT_PATH = paths.config_dir() / "api_keys_vault.json"
ROTATOR_POLICY_PATH = paths.config_dir() / "rotator_policy.json"
VIDEO_POLICY_PATH = paths.config_dir() / "video_policy.json"
DOTENV_PATH = paths.engine_root() / ".env"

# Legacy global model cooldown map + per-(slot, model) cooldown map
_COOLDOWNS: Dict[str, float] = {}
_SLOT_COOLDOWNS: Dict[Tuple[str, str], float] = {}
_RR_OFFSET: int = 0


class ModelRouterError(RuntimeError):
    """Base fail-closed error for model_router."""


class ModelPolicyViolation(ModelRouterError):
    """Raised when a blocked model or active KILL_SWITCH is encountered."""


class ModelRouterExhaustedError(ModelRouterError):
    """Raised when every non-skipped (slot, model) candidate fails."""


def clear_cooldowns() -> None:
    """Clear all in-process model, per-slot cooldowns, and round-robin offset."""
    global _RR_OFFSET
    _COOLDOWNS.clear()
    _SLOT_COOLDOWNS.clear()
    _RR_OFFSET = 0


def get_cooldowns() -> Dict[str, float]:
    """Return remaining cooldown seconds for currently cooled models and slot:model pairs."""
    now = time.monotonic()
    out = {m: round(exp - now, 1) for m, exp in _COOLDOWNS.items() if exp > now}
    for (slot, m), exp in _SLOT_COOLDOWNS.items():
        if exp > now:
            out[f"{slot}:{m}"] = round(exp - now, 1)
    return out


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_video_policy() -> Dict[str, Any]:
    return _read_json(VIDEO_POLICY_PATH)


def load_rotator_policy() -> Dict[str, Any]:
    if ROTATOR_POLICY_PATH.exists():
        return _read_json(ROTATOR_POLICY_PATH)
    example_p = paths.config_dir() / "rotator_policy.example.json"
    return _read_json(example_p)


def _check_kill_switch(policy: Dict[str, Any]) -> None:
    raw = str(policy.get("kill_switch_path", "") or "").strip()
    if raw and "AI_Video_Engine" not in raw:
        p = Path(raw)
        ks = p if p.is_absolute() else (paths.engine_root() / p)
    else:
        ks = paths.work_dir() / "KILL_SWITCH"
    if ks.exists():
        raise ModelPolicyViolation(f"KILL_SWITCH active at {ks}")


def _read_dotenv_key(name: str = "GEMINI_API_KEY") -> str:
    if not DOTENV_PATH.exists():
        return ""
    for line in DOTENV_PATH.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == name:
            return v.strip().strip('"').strip("'")
    return ""


def get_ordered_slot_pool(service: str = "gemini", deprioritize_reserved: bool = False) -> List[Dict[str, str]]:
    """Return all valid vault slots in round-robin order starting from anchor/active_slot (read-only on disk)."""
    global _RR_OFFSET
    vault = _read_json(VAULT_PATH)
    rotator = load_rotator_policy()
    slots = vault.get("slots", {}) if isinstance(vault.get("slots"), dict) else {}

    anchor = rotator.get("anchor_slot")
    primary_name = vault.get("active_slot", "slot_3") if (not anchor or anchor == "active_from_vault") else str(anchor)

    raw_pool: List[Dict[str, str]] = []
    ordered_names = sorted(slots.keys())
    if primary_name in ordered_names:
        idx = ordered_names.index(primary_name)
        ordered_names = ordered_names[idx:] + ordered_names[:idx]

    for sname in ordered_names:
        sobj = slots.get(sname)
        if not isinstance(sobj, dict):
            continue
        tier = "paid" if str(sobj.get("billing_tier", "")).lower() == "paid" else "free"
        svcs = sobj.get("services", {}) if isinstance(sobj.get("services"), dict) else {}
        k = (svcs.get(service) or svcs.get("gemini") or svcs.get("decision_1") or "").strip()
        if k:
            raw_pool.append({"slot": sname, "tier": tier, "key": k})

    if not raw_pool:
        fallback_key = os.environ.get("GEMINI_API_KEY", "").strip() or _read_dotenv_key("GEMINI_API_KEY")
        if not fallback_key:
            raise ModelRouterError(f"No Gemini API key found in vault slots or .env")
        return [{"slot": "env_default", "tier": "free", "key": fallback_key}]

    if len(raw_pool) > 1 and _RR_OFFSET > 0:
        shift = _RR_OFFSET % len(raw_pool)
        raw_pool = raw_pool[shift:] + raw_pool[:shift]

    if deprioritize_reserved and len(raw_pool) > 1:
        reserved_names = set(rotator.get("reserved_production_slots") or [])
        front = [s for s in raw_pool if s["slot"] not in reserved_names]
        back = [s for s in raw_pool if s["slot"] in reserved_names]
        if front:
            raw_pool = front + back
    return raw_pool


def _resolve_magpie_gateway(rotator: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Resolve opt-in Magpie local gateway config (loopback HTTP or HTTPS only)."""
    env_url = os.environ.get("MAGPIE_GATEWAY_URL", "").strip()
    mg = rotator.get("magpie_gateway") if isinstance(rotator.get("magpie_gateway"), dict) else {}
    if not env_url and not mg.get("enabled", False):
        return None
    raw_url = (env_url or str(mg.get("base_url") or "http://127.0.0.1:3425")).strip().rstrip("/")
    parsed = urllib.parse.urlparse(raw_url)
    # shortcut: loopback-only while sharing 1 laptop, allow Tailscale 100.x + bearer token when 2nd laptop arrives
    if parsed.scheme == "http" and (parsed.hostname or "").lower() not in ("127.0.0.1", "localhost", "::1"):
        raise ModelPolicyViolation(f"Non-loopback HTTP Magpie gateway rejected: {raw_url}")
    if parsed.scheme not in ("http", "https"):
        raise ModelPolicyViolation(f"Invalid Magpie gateway URL scheme: {raw_url}")
    key_env = str(mg.get("api_key_env") or "MAGPIE_API_KEY")
    key = os.environ.get(key_env, "").strip() or "magpie"
    roles = set(mg.get("roles") or ["text_json", "vision_qa"])
    tier = "paid" if str(mg.get("tier") or "free").lower() == "paid" else "free"
    return {"slot": "magpie_gateway", "tier": tier, "key": key, "base_url": raw_url, "roles": roles}


def get_active_slot_info() -> Dict[str, str]:
    """Resolve current primary slot, key (in-memory only), and billing tier without logging secrets."""
    return get_ordered_slot_pool()[0]


def get_active_key_and_tier() -> Tuple[str, str]:
    """Return (api_key, billing_tier) for the primary active slot."""
    info = get_active_slot_info()
    return info["key"], info["tier"]


def get_client(timeout_ms: int = 30_000, api_key: Optional[str] = None, base_url: Optional[str] = None) -> genai.Client:
    """Create a v1beta google-genai Client isolated from GCP ADC credentials."""
    key = api_key.strip() if api_key else get_active_key_and_tier()[0]
    saved_env: Dict[str, Optional[str]] = {}
    isolate_vars = ("GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_CLOUD_PROJECT")
    for var in isolate_vars:
        saved_env[var] = os.environ.pop(var, None)
    try:
        http_kwargs: Dict[str, Any] = {"api_version": "v1beta", "timeout": timeout_ms}
        if base_url:
            http_kwargs["base_url"] = base_url
        return genai.Client(
            api_key=key,
            vertexai=False,
            http_options=types.HttpOptions(**http_kwargs),
        )
    finally:
        for var, val in saved_env.items():
            if val is not None:
                os.environ[var] = val


def _mark_slot_cooldown(slot_name: str, model: str, exc: Exception, free_tier_skip: Iterable[str]) -> Optional[int]:
    global _RR_OFFSET
    msg = str(exc)
    upper = msg.upper()
    if "429" in msg or "RESOURCE_EXHAUSTED" in upper:
        _RR_OFFSET += 1
        dur = 86_400 if ("LIMIT: 0" in upper or model in set(free_tier_skip)) else 600
        _SLOT_COOLDOWNS[(slot_name, model)] = time.monotonic() + dur
        return dur
    if isinstance(exc, (ConnectionError, OSError)) or any(
        tok in upper for tok in ("503", "504", "UNAVAILABLE", "READTIMEOUT", "TIMED OUT", "TIMEOUT", "CONNECTION REFUSED", "CONNECTERROR")
    ):
        _RR_OFFSET += 1
        exp = time.monotonic() + 600
        _SLOT_COOLDOWNS[(slot_name, model)] = exp
        if slot_name == "magpie_gateway":
            _SLOT_COOLDOWNS[(slot_name, "*")] = exp
        return 600
    if slot_name == "magpie_gateway":
        _SLOT_COOLDOWNS[(slot_name, model)] = time.monotonic() + 600
        return 600
    return None


def _strip_json_fences(raw_text: str) -> str:
    txt = raw_text.strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.DOTALL).strip()
    return txt


def _extract_finish_reason(resp: Any) -> str:
    cands = getattr(resp, "candidates", None) or []
    if not cands:
        return ""
    fr = getattr(cands[0], "finish_reason", None)
    return str(getattr(fr, "name", fr) or "")


def _is_blocked_or_allowed(model: str, policy: Dict[str, Any]) -> None:
    blocked = set(policy.get("blocked_models", []))
    if model in blocked:
        raise ModelPolicyViolation(f"Blocked/retired model rejected by policy: '{model}'")


def _build_slot_model_plan(
    role_or_model: str, policy: Dict[str, Any], pool: List[Dict[str, str]]
) -> Tuple[List[Tuple[Dict[str, str], str]], List[str]]:
    """Build ordered (slot_info, model) pairs: for each model in ladder, try all non-cooled slots first."""
    ladders = policy.get("fallback_ladders", {})
    if role_or_model in ladders:
        raw_models = list(ladders[role_or_model])
    else:
        _is_blocked_or_allowed(role_or_model, policy)
        raw_models = [role_or_model]

    blocked = set(policy.get("blocked_models", []))
    free_skip = set(policy.get("free_tier_skip_models", []))
    now = time.monotonic()

    plan: List[Tuple[Dict[str, str], str]] = []
    skipped_notes: List[str] = []
    for m in raw_models:
        if m in blocked:
            skipped_notes.append(f"{m}: skipped (blocked_models)")
            continue
        if _COOLDOWNS.get(m, 0.0) > now:
            skipped_notes.append(f"{m}: skipped (global cooldown)")
            continue
        for sinfo in pool:
            sname = sinfo["slot"]
            stier = sinfo["tier"]
            if stier != "paid" and m in free_skip:
                skipped_notes.append(f"{sname}/{m}: skipped (free_tier_skip_models)")
                continue
            exp = _SLOT_COOLDOWNS.get((sname, m), 0.0)
            if exp > now:
                skipped_notes.append(f"{sname}/{m}: skipped (slot cooldown {int(exp - now)}s)")
                continue
            plan.append((sinfo, m))
    return plan, skipped_notes


def _enforce_request_guards(
    policy: Dict[str, Any],
    reflex_state: Optional[str] = None,
    subject_sha256: Optional[str] = None,
) -> None:
    """Fail closed before client creation on kill-switch, reflex HARD_STOP, or quarantined SHA-256."""
    _check_kill_switch(policy)
    if reflex_state == "HARD_STOP":
        raise ModelPolicyViolation("Reflex HARD_STOP active (0 API tokens burned)")
    if subject_sha256:
        try:
            from core import media_vault  # type: ignore
        except ImportError:
            import media_vault  # type: ignore
        if media_vault.is_quarantined(subject_sha256, Path("")):
            raise ModelPolicyViolation(
                f"Quarantined subject_sha256={subject_sha256[:16]} blocked (0 API tokens burned)"
            )
        rag_db = Path(os.environ.get("STORY_RAG_DB", str(media_vault.DEFAULT_RAG_DB)))
        if rag_db.is_file():
            import sqlite3

            try:
                with sqlite3.connect(f"{rag_db.resolve().as_uri()}?mode=ro", uri=True, timeout=2.0) as _conn:
                    if _conn.execute(
                        "SELECT 1 FROM media_assets WHERE sha256 = ? AND is_quarantined = 1 LIMIT 1",
                        (subject_sha256.lower(),),
                    ).fetchone():
                        raise ModelPolicyViolation(
                            f"DB-quarantined subject_sha256={subject_sha256[:16]} blocked (0 API tokens burned)"
                        )
            except sqlite3.OperationalError:
                pass


def generate_structured_with_meta(
    role: str,
    contents: Any,
    response_schema: Any = None,
    max_output_tokens: int = 4096,
    thinking_budget: Optional[int] = 1024,
    temperature: float = 0.2,
    system_instruction: Optional[str] = None,
    timeout_ms: int = 30_000,
    reflex_state: Optional[str] = None,
    subject_sha256: Optional[str] = None,
) -> Tuple[Any, Dict[str, Any]]:
    """Run generate_content across policy ladder + 7-slot failover and return (parsed_data, metadata)."""
    policy = load_video_policy()
    _enforce_request_guards(policy, reflex_state=reflex_state, subject_sha256=subject_sha256)
    rotator = load_rotator_policy()
    pool = get_ordered_slot_pool("gemini", deprioritize_reserved=True)
    mg_cfg = _resolve_magpie_gateway(rotator)
    if mg_cfg and (role in mg_cfg["roles"] or role not in policy.get("fallback_ladders", {})):
        if _SLOT_COOLDOWNS.get(("magpie_gateway", "*"), 0.0) <= time.monotonic():
            pool = [
                {"slot": mg_cfg["slot"], "tier": mg_cfg["tier"], "key": mg_cfg["key"], "base_url": mg_cfg["base_url"]},
                *pool,
            ]
    free_skip = set(policy.get("free_tier_skip_models", []))

    plan, traces = _build_slot_model_plan(role, policy, pool)
    if not plan:
        raise ModelRouterExhaustedError(f"No eligible models for '{role}': {traces}")

    for sinfo, model in plan:
        sname, stier, skey = sinfo["slot"], sinfo["tier"], sinfo["key"]
        if _SLOT_COOLDOWNS.get((sname, "*"), 0.0) > time.monotonic():
            continue
        client = get_client(timeout_ms=timeout_ms, api_key=skey, base_url=sinfo.get("base_url"))
        token_cap = max_output_tokens
        tb = thinking_budget
        for attempt in range(2):
            cfg_kwargs: Dict[str, Any] = {
                "max_output_tokens": token_cap,
                "temperature": temperature,
            }
            if system_instruction:
                cfg_kwargs["system_instruction"] = system_instruction
            if response_schema is not None:
                cfg_kwargs["response_mime_type"] = "application/json"
                cfg_kwargs["response_schema"] = response_schema
            if tb is not None:
                cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=tb)

            t0 = time.perf_counter()
            try:
                resp = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=types.GenerateContentConfig(**cfg_kwargs),
                )
                latency_ms = round((time.perf_counter() - t0) * 1000, 1)
                raw_text = getattr(resp, "text", None) or ""
                finish_reason = _extract_finish_reason(resp)

                if not raw_text.strip() and "MAX_TOKENS" in finish_reason.upper() and attempt == 0:
                    token_cap *= 2
                    traces.append(f"{sname}/{model}: empty text + MAX_TOKENS -> max_output_tokens={token_cap}")
                    continue

                if not raw_text.strip():
                    traces.append(f"{sname}/{model}: empty response text (finish_reason={finish_reason})")
                    break

                parsed: Any = raw_text
                if response_schema is not None:
                    if getattr(resp, "parsed", None) is not None:
                        parsed_obj = resp.parsed
                        parsed = parsed_obj.model_dump() if hasattr(parsed_obj, "model_dump") else parsed_obj
                    else:
                        cleaned = _strip_json_fences(raw_text)
                        parsed_json = json.loads(cleaned)
                        if hasattr(response_schema, "model_validate"):
                            parsed = response_schema.model_validate(parsed_json).model_dump()
                        else:
                            parsed = parsed_json

                usage = getattr(resp, "usage_metadata", None)
                meta = {
                    "slot": sname,
                    "model": model,
                    "tier": stier,
                    "api_version": "v1beta",
                    "latency_ms": latency_ms,
                    "finish_reason": finish_reason,
                    "prompt_tokens": getattr(usage, "prompt_token_count", None) if usage else None,
                    "output_tokens": getattr(usage, "candidates_token_count", None) if usage else None,
                    "traces": traces,
                }
                return parsed, meta
            except Exception as exc:
                msg = str(exc)
                if attempt == 0 and tb is not None and ("400" in msg or "INVALID" in msg.upper()):
                    tb = None
                    traces.append(f"{sname}/{model}: retrying without thinking_config")
                    continue
                cd = _mark_slot_cooldown(sname, model, exc, free_skip)
                cd_note = f" (slot_cooldown {cd}s)" if cd else ""
                traces.append(f"{sname}/{model}: {type(exc).__name__}: {msg[:180]}{cd_note}")
                break

    raise ModelRouterExhaustedError(f"All (slot, model) candidates failed for role='{role}': {traces[:12]}")


def generate_structured(
    role: str,
    contents: Any,
    response_schema: Any = None,
    max_output_tokens: int = 4096,
    thinking_budget: Optional[int] = 1024,
    temperature: float = 0.2,
    system_instruction: Optional[str] = None,
    timeout_ms: int = 30_000,
    reflex_state: Optional[str] = None,
    subject_sha256: Optional[str] = None,
) -> Any:
    """Convenience wrapper returning parsed JSON/text (raises ModelRouterExhaustedError on failure)."""
    parsed, _meta = generate_structured_with_meta(
        role=role,
        contents=contents,
        response_schema=response_schema,
        max_output_tokens=max_output_tokens,
        thinking_budget=thinking_budget,
        temperature=temperature,
        system_instruction=system_instruction,
        timeout_ms=timeout_ms,
        reflex_state=reflex_state,
        subject_sha256=subject_sha256,
    )
    return parsed


def _normalize_decision_questions(instructions: Union[str, Dict[str, Any]]) -> Dict[str, Any]:
    if isinstance(instructions, str):
        return {"check": {"type": "noul", "instructions": instructions}}
    norm: Dict[str, Any] = {}
    for qid, qspec in instructions.items():
        if isinstance(qspec, str):
            norm[qid] = {"type": "noul", "instructions": qspec}
            continue
        qtype = qspec.get("type", "noul")
        instr = qspec.get("instructions") or qspec.get("question") or ""
        if not instr:
            raise ValueError(f"Decision question '{qid}' missing 'instructions'")
        if qtype == "noul":
            norm[qid] = {"type": "noul", "instructions": instr}
        elif qtype == "choice":
            crit = qspec.get("criteria") or qspec.get("choices") or {"yes": "Yes", "no": "No"}
            if isinstance(crit, list):
                crit = {str(x): str(x) for x in crit}
            norm[qid] = {"type": "choice", "instructions": instr, "criteria": crit}
        elif qtype == "score":
            crit = qspec.get("criteria")
            if not isinstance(crit, list) or len(crit) < 2:
                crit = [
                    "0: Non-compliant / failed",
                    "1: Partially compliant",
                    "2: Fully compliant",
                ]
            norm[qid] = {"type": "score", "instructions": instr, "criteria": crit}
        else:
            raise ValueError(f"Unsupported decision question type '{qtype}' for '{qid}'")
    return norm


def decide_noul(
    instructions: Union[str, Dict[str, Any]],
    input_parts: Any = None,
    timeout_ms: int = 30_000,
    reflex_state: Optional[str] = None,
    subject_sha256: Optional[str] = None,
) -> Dict[str, Any]:
    """Evaluate closed-ended decisions via v1beta client.decisions.create across all 7 vault slots first."""
    policy = load_video_policy()
    _enforce_request_guards(policy, reflex_state=reflex_state, subject_sha256=subject_sha256)
    pool = get_ordered_slot_pool("decision_1")
    free_skip = set(policy.get("free_tier_skip_models", []))
    questions = _normalize_decision_questions(instructions)
    plan, traces = _build_slot_model_plan("decision", policy, pool)
    if not plan:
        raise ModelRouterExhaustedError(f"No eligible models for 'decision': {traces}")

    if input_parts is None:
        dec_input: Any = "Evaluate the question instructions directly."
    elif isinstance(input_parts, list):
        converted_parts: List[Any] = []
        for item in input_parts:
            if isinstance(item, str):
                converted_parts.append({"type": "text", "text": item})
            elif isinstance(item, dict):
                converted_parts.append(item)
            elif getattr(item, "inline_data", None) is not None:
                inl = item.inline_data
                raw_d = getattr(inl, "data", b"")
                b64_d = raw_d if isinstance(raw_d, str) else base64.b64encode(bytes(raw_d)).decode("ascii")
                mime = getattr(inl, "mime_type", "image/jpeg") or "image/jpeg"
                converted_parts.append({"type": "image", "data": b64_d, "mime_type": mime})
            elif getattr(item, "text", None) is not None:
                converted_parts.append({"type": "text", "text": str(item.text)})
            else:
                converted_parts.append(item)
        dec_input = converted_parts
    else:
        dec_input = input_parts

    for sinfo, model in plan:
        sname, skey = sinfo["slot"], sinfo["key"]
        t0 = time.perf_counter()
        if model == "gemini-decision-1":
            client = get_client(timeout_ms=timeout_ms, api_key=skey)
            try:
                res = client.decisions.create(model=model, input=dec_input, questions=questions)
                latency_ms = round((time.perf_counter() - t0) * 1000, 1)
                answers_out: Dict[str, Any] = {}
                raw_answers = getattr(res, "answers", {}) or {}
                for qid, ans in raw_answers.items():
                    if hasattr(ans, "model_dump"):
                        answers_out[qid] = ans.model_dump()
                    else:
                        answers_out[qid] = {
                            "type": getattr(ans, "type", "noul"),
                            "noul": getattr(ans, "noul", None),
                            "choice": getattr(ans, "choice", None),
                            "score": getattr(ans, "score", None),
                            "confidence": getattr(ans, "confidence", None),
                        }
                return {
                    "slot": sname,
                    "model": model,
                    "api_version": "v1beta",
                    "latency_ms": latency_ms,
                    "answers": answers_out,
                    "traces": traces,
                }
            except Exception as exc:
                cd = _mark_slot_cooldown(sname, model, exc, free_skip)
                traces.append(f"{sname}/{model}: {type(exc).__name__}: {str(exc)[:180]} (cooldown={cd})")
                continue
        else:
            schema = {
                "type": "object",
                "properties": {
                    qid: {
                        "type": "object",
                        "properties": {"noul": {"type": "number"}, "confidence": {"type": "number"}},
                        "required": ["noul", "confidence"],
                    }
                    for qid in questions
                },
                "required": list(questions.keys()),
            }
            prompt = (
                "Fallback decision evaluation for each question key. Return probability noul in [0.01,0.99] "
                f"and confidence in [0.5,0.99]. Questions JSON: {json.dumps(questions)}"
            )
            contents = list(dec_input) + [prompt] if isinstance(dec_input, list) else [dec_input, prompt]
            fallback_contents: List[Any] = []
            for item in contents:
                if isinstance(item, dict) and item.get("type") == "image" and item.get("data"):
                    raw_bytes = base64.b64decode(item["data"]) if isinstance(item["data"], str) else bytes(item["data"])
                    fallback_contents.append(types.Part.from_bytes(data=raw_bytes, mime_type=item.get("mime_type", "image/jpeg")))
                elif isinstance(item, dict) and item.get("type") == "text":
                    fallback_contents.append(item.get("text", ""))
                else:
                    fallback_contents.append(item)
            parsed, meta = generate_structured_with_meta(
                role=model,
                contents=fallback_contents,
                response_schema=schema,
                max_output_tokens=1024,
                thinking_budget=None,
                timeout_ms=timeout_ms,
                reflex_state=reflex_state,
                subject_sha256=subject_sha256,
            )
            return {
                "slot": meta.get("slot", sname),
                "model": meta["model"],
                "fallback": True,
                "api_version": "v1beta",
                "latency_ms": meta["latency_ms"],
                "answers": parsed,
                "traces": traces + meta.get("traces", []),
            }

    raise ModelRouterExhaustedError(f"All decision (slot, model) candidates failed: {traces[:12]}")


def synthesize_tts(
    text: str,
    voice: str = "Charon",
    min_bytes: int = 10_000,
    timeout_ms: int = 45_000,
    reflex_state: Optional[str] = None,
    subject_sha256: Optional[str] = None,
) -> Tuple[bytes, Dict[str, Any]]:
    """Synthesize speech using v1beta TTS models across all 7 vault slots and return (audio_bytes, metadata)."""
    policy = load_video_policy()
    _enforce_request_guards(policy, reflex_state=reflex_state, subject_sha256=subject_sha256)
    pool = get_ordered_slot_pool("gemini")
    free_skip = set(policy.get("free_tier_skip_models", []))
    plan, traces = _build_slot_model_plan("tts", policy, pool)
    if not plan:
        raise ModelRouterExhaustedError(f"No eligible TTS models: {traces}")

    for sinfo, model in plan:
        sname, skey = sinfo["slot"], sinfo["key"]
        client = get_client(timeout_ms=timeout_ms, api_key=skey)
        t0 = time.perf_counter()
        try:
            resp = client.models.generate_content(
                model=model,
                contents=text,
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
                        )
                    ),
                ),
            )
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            audio_chunks: List[bytes] = []
            mime_type = "audio/wav"
            for cand in getattr(resp, "candidates", None) or []:
                content = getattr(cand, "content", None)
                for part in getattr(content, "parts", None) or []:
                    inline = getattr(part, "inline_data", None)
                    if inline and getattr(inline, "data", None):
                        raw = inline.data
                        audio_bytes_part = base64.b64decode(raw) if isinstance(raw, str) else bytes(raw)
                        audio_chunks.append(audio_bytes_part)
                        if getattr(inline, "mime_type", None):
                            mime_type = inline.mime_type
            full_audio = b"".join(audio_chunks)
            if len(full_audio) <= min_bytes:
                traces.append(f"{sname}/{model}: audio payload too small ({len(full_audio)} bytes <= {min_bytes})")
                continue
            return full_audio, {
                "slot": sname,
                "model": model,
                "voice": voice,
                "api_version": "v1beta",
                "mime_type": mime_type,
                "bytes": len(full_audio),
                "latency_ms": latency_ms,
                "traces": traces,
            }
        except Exception as exc:
            cd = _mark_slot_cooldown(sname, model, exc, free_skip)
            traces.append(f"{sname}/{model}: {type(exc).__name__}: {str(exc)[:180]} (cooldown={cd})")

    raise ModelRouterExhaustedError(f"All TTS (slot, model) candidates failed: {traces[:12]}")


def generate_image(
    prompt: str,
    role: str = "image",
    timeout_ms: int = 45_000,
    reflex_state: Optional[str] = None,
    subject_sha256: Optional[str] = None,
) -> Tuple[bytes, Dict[str, Any]]:
    """Generate an image via v1beta IMAGE modality across eligible vault slots."""
    policy = load_video_policy()
    _enforce_request_guards(policy, reflex_state=reflex_state, subject_sha256=subject_sha256)
    pool = get_ordered_slot_pool("gemini")
    free_skip = set(policy.get("free_tier_skip_models", []))
    plan, traces = _build_slot_model_plan(role, policy, pool)
    if not plan:
        raise ModelRouterExhaustedError(f"No eligible image models for '{role}': {traces}")

    for sinfo, model in plan:
        sname, skey = sinfo["slot"], sinfo["key"]
        client = get_client(timeout_ms=timeout_ms, api_key=skey)
        t0 = time.perf_counter()
        try:
            resp = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(response_modalities=["IMAGE"]),
            )
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            for cand in getattr(resp, "candidates", None) or []:
                content = getattr(cand, "content", None)
                for part in getattr(content, "parts", None) or []:
                    inline = getattr(part, "inline_data", None)
                    if inline and getattr(inline, "data", None):
                        raw = inline.data
                        img_bytes = base64.b64decode(raw) if isinstance(raw, str) else bytes(raw)
                        if len(img_bytes) > 1024:
                            return img_bytes, {
                                "slot": sname,
                                "model": model,
                                "api_version": "v1beta",
                                "mime_type": getattr(inline, "mime_type", "image/png"),
                                "bytes": len(img_bytes),
                                "latency_ms": latency_ms,
                                "traces": traces,
                            }
            traces.append(f"{sname}/{model}: no valid inline image data returned")
        except Exception as exc:
            cd = _mark_slot_cooldown(sname, model, exc, free_skip)
            traces.append(f"{sname}/{model}: {type(exc).__name__}: {str(exc)[:180]} (cooldown={cd})")

    raise ModelRouterExhaustedError(f"All image (slot, model) candidates failed: {traces[:12]}")


def run_selftest() -> int:
    """Offline 0-token selftest proving 7-slot discovery & per-slot 429 failover without blocking the model."""
    clear_cooldowns()
    pool = get_ordered_slot_pool("gemini")
    policy = load_video_policy()
    plan_before, _ = _build_slot_model_plan("tts", policy, pool)
    first_slot, first_model = plan_before[0][0]["slot"], plan_before[0][1]

    # Simulate 429 on first_slot ONLY
    _mark_slot_cooldown(first_slot, first_model, RuntimeError("429 RESOURCE_EXHAUSTED"), policy.get("free_tier_skip_models", []))
    plan_after, _ = _build_slot_model_plan("tts", policy, pool)
    next_slots_for_same_model = [s["slot"] for s, m in plan_after if m == first_model]
    failover_ok = len(pool) > 1 and (first_slot not in next_slots_for_same_model) and len(next_slots_for_same_model) == len(pool) - 1
    clear_cooldowns()

    report = {
        "status": "PASS" if (len(pool) >= 2 and failover_ok) else "FAIL",
        "slot_count": len(pool),
        "slot_names": [s["slot"] for s in pool],
        "simulated_429_slot": first_slot,
        "remaining_healthy_slots_for_same_model": next_slots_for_same_model,
        "failover_without_model_blackout": failover_ok,
    }
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Unified Model & 7-Slot Failover Router")
    ap.add_argument("--selftest", action="store_true", help="Run offline 7-slot failover self-test")
    args = ap.parse_args()
    if args.selftest:
        raise SystemExit(run_selftest())
    ap.print_help()
