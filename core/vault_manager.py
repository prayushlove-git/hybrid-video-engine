"""
KeyVaultManager: 7-Slot Matrix Multi-Service API Key Vault & Weighted Rotary Governor
Module: core/vault_manager.py
Schema Version: 2.1.0
Includes: Gemini LLM, Decision 1, DeepSeek Harness, and YouTube Data API v3 OAuth Matrix
"""

from pathlib import Path
import os
import sys
import json
import time
import hashlib
import urllib.request
import urllib.error
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from typing import Dict, Any, Tuple, Optional, List

from core import paths as _paths
_ENGINE_ROOT = _paths.engine_root()
_GEMINI_HOME = Path(os.environ.get("GEMINI_HOME", str(Path.home() / ".gemini")))
VAULT_PATH = str(_ENGINE_ROOT / "config" / "api_keys_vault.json")
ACCOUNT_MATRIX_PATH = str(_GEMINI_HOME / "config" / "account_matrix.json")
ACTIVE_ACCOUNT_TXT = os.path.expanduser(r"~/.agent-memory/active_account.txt")
DSH_CREDENTIALS_PATH = str(Path.home() / ".dsh" / ".credentials.yaml")
DSH_PATCH_PATH = str(Path.home() / ".dsh" / "profiles" / "desktop" / "cordis.patch.yml")

DEFAULT_SLOTS_DEF = {
    "slot_1": {"slot_letter": "a", "name": "Slot A (Primary)", "email": "slot_a@example.com", "cdp_port": 9221},
    "slot_2": {"slot_letter": "b", "name": "Slot B", "email": "slot_b@example.com", "cdp_port": 9222},
    "slot_3": {"slot_letter": "c", "name": "Slot C", "email": "slot_c@example.com", "cdp_port": 9223},
    "slot_4": {"slot_letter": "d", "name": "Slot D", "email": "slot_d@example.com", "cdp_port": 9224},
    "slot_5": {"slot_letter": "e", "name": "Slot E", "email": "slot_e@example.com", "cdp_port": 9225},
    "slot_6": {"slot_letter": "f", "name": "Slot F", "email": "slot_f@example.com", "cdp_port": 9226},
    "slot_7": {"slot_letter": "g", "name": "Slot G", "email": "slot_g@example.com", "cdp_port": 9227}
}

LETTER_TO_SLOT = {v["slot_letter"]: k for k, v in DEFAULT_SLOTS_DEF.items()}
SLOT_TO_LETTER = {k: v["slot_letter"] for k, v in DEFAULT_SLOTS_DEF.items()}

def compute_fingerprint(key: str) -> Optional[str]:
    if not key or not key.strip():
        return None
    return hashlib.sha256(key.strip().encode("utf-8")).hexdigest()

def mask_key(key: str) -> str:
    if not key:
        return "MISSING"
    k = key.strip()
    if len(k) <= 8:
        return f"***(len={len(k)})"
    return f"{k[:4]}...{k[-4:]} (len={len(k)})"

def seconds_until_midnight_pt() -> int:
    try:
        now_pt = datetime.now(ZoneInfo("America/Los_Angeles"))
        tomorrow_pt = (now_pt + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return max(60, int((tomorrow_pt - now_pt).total_seconds()))
    except Exception:
        return 86400

class KeyVaultManager:
    def __init__(self, vault_path: Optional[str] = None):
        self.vault_path = vault_path or VAULT_PATH

    def load_vault(self) -> Dict[str, Any]:
        if os.path.exists(self.vault_path):
            try:
                with open(self.vault_path, "r", encoding="utf-8") as f:
                    vault = json.load(f)
                    if vault.get("schema_version") == "2.0.0" and "slots" in vault:
                        self._check_midnight_reset(vault)
                        self._check_midnight_pt_reset(vault)
                        return vault
                    return self._upgrade_from_v1(vault)
            except Exception as e:
                print(f"[WARN] Failed to load vault ({e}), initializing default v2.0.0", file=sys.stderr)
        return self.initialize_default_vault()

    def _check_midnight_reset(self, vault: Dict[str, Any]):
        today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        modified = False
        for slot_info in vault.get("slots", {}).values():
            ration = slot_info.get("ration", {})
            last_reset = ration.get("last_reset_utc", "")[:10]
            if last_reset != today_utc:
                ration["requests_today"] = 0
                ration["tokens_today"] = 0
                ration["last_reset_utc"] = datetime.now(timezone.utc).isoformat()
                modified = True
        if modified:
            self.save_vault(vault)

    def _check_midnight_pt_reset(self, vault: Dict[str, Any]):
        """Midnight Pacific Time daily reset and automatic cooldown recovery for YouTube slots."""
        try:
            today_pt = datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")
        except Exception:
            today_pt = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            
        now_ts = time.time()
        modified = False
        
        for slot_info in vault.get("slots", {}).values():
            yt = slot_info.get("youtube")
            if yt and isinstance(yt, dict):
                q = yt.get("quota", {})
                last_pt = q.get("last_reset_pt", "")[:10]
                if last_pt != today_pt:
                    q["units_used_today"] = 0
                    q["uploads_today"] = 0
                    try:
                        q["last_reset_pt"] = datetime.now(ZoneInfo("America/Los_Angeles")).isoformat()
                    except Exception:
                        q["last_reset_pt"] = datetime.now(timezone.utc).isoformat()
                    modified = True
                
                # Automatic cooldown recovery when cooldown_until expires
                hlth = yt.get("health", {})
                if hlth.get("status") == "COOLDOWN" and hlth.get("cooldown_until", 0) <= now_ts:
                    hlth["status"] = "ACTIVE"
                    hlth["cooldown_until"] = 0
                    hlth["consecutive_403"] = 0
                    modified = True
                    
        if modified:
            self.save_vault(vault)

    def _upgrade_from_v1(self, old_vault: Dict[str, Any]) -> Dict[str, Any]:
        """Upgrade v1.0.0 vault to v2.0.0 cleanly preserving all existing keys and YouTube blocks."""
        new_slots = {}
        old_slots = old_vault.get("slots", {})
        today_iso = datetime.now(timezone.utc).isoformat()

        for slot_id, info in DEFAULT_SLOTS_DEF.items():
            old_slot = old_slots.get(slot_id, {})
            primary_key = old_slot.get("primary_key", "")
            spare_keys = old_slot.get("spare_keys", [])
            cd = old_slot.get("cooldown_until", 0)
            
            status = "ACTIVE" if primary_key else "UNCONFIGURED"
            if cd > time.time() and primary_key:
                status = "COOLDOWN"

            new_slots[slot_id] = {
                "slot_letter": info["slot_letter"],
                "name": info["name"],
                "email": info["email"],
                "cdp_port": info["cdp_port"],
                "services": {
                    "gemini": primary_key,
                    "decision_1": "",
                    "elevenlabs": "",
                    "anthropic": "",
                    "openai": "",
                    "gcp_project_id": "",
                    "backup_keys": spare_keys
                },
                "youtube": old_slot.get("youtube"),
                "ration": {
                    "weight_ratio": 1.0,
                    "rpm_limit": 15,
                    "rpd_limit": 1500,
                    "tpm_limit": 1000000,
                    "requests_today": old_slot.get("total_requests", 0),
                    "tokens_today": 0,
                    "last_reset_utc": today_iso
                },
                "health": {
                    "status": status,
                    "cooldown_until": cd,
                    "consecutive_429": 0,
                    "key_fingerprint": compute_fingerprint(primary_key),
                    "last_error": None,
                    "last_verified": old_slot.get("last_verified")
                }
            }

        v2_vault = {
            "schema_version": "2.0.0",
            "last_updated": datetime.now(timezone.utc).isoformat(),
            "active_slot": old_vault.get("active_slot", "slot_1"),
            "extra_keys": {
                "elevenlabs": "",
                "anthropic": "",
                "openai": "",
                "decision_1_fallback": "",
                "spare_gemini_keys": []
            },
            "slots": new_slots
        }
        self.save_vault(v2_vault)
        return v2_vault

    def initialize_default_vault(self) -> Dict[str, Any]:
        new_slots = {}
        today_iso = datetime.now(timezone.utc).isoformat()
        for slot_id, info in DEFAULT_SLOTS_DEF.items():
            new_slots[slot_id] = {
                "slot_letter": info["slot_letter"],
                "name": info["name"],
                "email": info["email"],
                "cdp_port": info["cdp_port"],
                "services": {
                    "gemini": "",
                    "decision_1": "",
                    "elevenlabs": "",
                    "anthropic": "",
                    "openai": "",
                    "gcp_project_id": "",
                    "backup_keys": []
                },
                "youtube": None,
                "ration": {
                    "weight_ratio": 1.0,
                    "rpm_limit": 15,
                    "rpd_limit": 1500,
                    "tpm_limit": 1000000,
                    "requests_today": 0,
                    "tokens_today": 0,
                    "last_reset_utc": today_iso
                },
                "health": {
                    "status": "UNCONFIGURED",
                    "cooldown_until": 0,
                    "consecutive_429": 0,
                    "key_fingerprint": None,
                    "last_error": None,
                    "last_verified": None
                }
            }
        data = {
            "schema_version": "2.0.0",
            "last_updated": today_iso,
            "active_slot": "slot_1",
            "extra_keys": {
                "elevenlabs": "",
                "anthropic": "",
                "openai": "",
                "decision_1_fallback": "",
                "spare_gemini_keys": []
            },
            "slots": new_slots
        }
        self.save_vault(data)
        return data

    def save_vault(self, data: Dict[str, Any]):
        os.makedirs(os.path.dirname(self.vault_path), exist_ok=True)
        data["last_updated"] = datetime.now(timezone.utc).isoformat()
        tmp_path = f"{self.vault_path}.tmp.{os.getpid()}"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        for _ in range(5):
            try:
                os.replace(tmp_path, self.vault_path)
                return
            except OSError:
                time.sleep(0.05)
        try:
            with open(self.vault_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception as e:
            print(f"[WARN] Failed to write vault: {e}", file=sys.stderr)

    def resolve_slot_id(self, slot_query: str) -> str:
        q = slot_query.strip().lower()
        if q in DEFAULT_SLOTS_DEF:
            return q
        if q in LETTER_TO_SLOT:
            return LETTER_TO_SLOT[q]
        if q.isdigit() and f"slot_{q}" in DEFAULT_SLOTS_DEF:
            return f"slot_{q}"
        raise ValueError(f"Unknown slot query: '{slot_query}'. Valid: a-g or slot_1-slot_7")

    def add_key_to_slot(self, slot_query: str, service: str, key: str, 
                        gcp_project_id: Optional[str] = None, 
                        weight_ratio: Optional[float] = None) -> Dict[str, Any]:
        slot_id = self.resolve_slot_id(slot_query)
        if not key or not key.strip():
            raise ValueError("Key cannot be empty.")
        clean_key = key.strip()
        fp = compute_fingerprint(clean_key)
        vault = self.load_vault()

        # Deduplication check across all slots
        for s_id, s_data in vault["slots"].items():
            if s_id == slot_id:
                continue
            for srv_name, existing_key in s_data.get("services", {}).items():
                if isinstance(existing_key, str) and existing_key.strip():
                    if compute_fingerprint(existing_key) == fp:
                        raise ValueError(
                            f"Duplicate key detected! This key is already registered in {s_id} "
                            f"({s_data.get('email')}) under '{srv_name}'. "
                            f"Google rate limits apply per project/key pool."
                        )
            if gcp_project_id and gcp_project_id.strip():
                existing_proj = s_data.get("services", {}).get("gcp_project_id", "")
                if existing_proj and existing_proj.strip().lower() == gcp_project_id.strip().lower():
                    raise ValueError(
                        f"Duplicate GCP Project ID detected! Project '{gcp_project_id}' is already "
                        f"registered in {s_id} ({s_data.get('email')}). "
                        f"Google enforces RPM/RPD at the project level."
                    )

        slot = vault["slots"][slot_id]
        if "services" not in slot:
            slot["services"] = {}
        slot["services"][service] = clean_key
        if gcp_project_id:
            slot["services"]["gcp_project_id"] = gcp_project_id.strip()

        if weight_ratio is not None and weight_ratio > 0:
            if "ration" not in slot:
                slot["ration"] = {}
            slot["ration"]["weight_ratio"] = float(weight_ratio)

        if service == "gemini":
            slot["health"]["key_fingerprint"] = fp
            slot["health"]["status"] = "ACTIVE"
            slot["health"]["cooldown_until"] = 0
            slot["health"]["consecutive_429"] = 0

        self.save_vault(vault)
        return slot

    def set_extra_key(self, service: str, key: str):
        vault = self.load_vault()
        clean_key = key.strip()
        if service not in vault.get("extra_keys", {}):
            vault["extra_keys"][service] = clean_key
        else:
            if isinstance(vault["extra_keys"][service], list):
                if clean_key not in vault["extra_keys"][service]:
                    vault["extra_keys"][service].append(clean_key)
            else:
                vault["extra_keys"][service] = clean_key
        self.save_vault(vault)

    def set_active_slot(self, slot_query: str) -> Dict[str, Any]:
        slot_id = self.resolve_slot_id(slot_query)
        vault = self.load_vault()
        vault["active_slot"] = slot_id
        slot_data = vault["slots"][slot_id]
        self.save_vault(vault)

        letter = slot_data["slot_letter"]
        email = slot_data["email"]

        if os.path.exists(ACCOUNT_MATRIX_PATH):
            try:
                with open(ACCOUNT_MATRIX_PATH, "r", encoding="utf-8-sig") as f:
                    matrix = json.load(f)
                matrix["active"] = letter
                matrix["active_slot"] = letter
                matrix["active_letter"] = letter
                matrix["current_slot"] = letter
                matrix["active_slot_id"] = slot_id
                matrix["active_email"] = email
                tmp_matrix = ACCOUNT_MATRIX_PATH + ".tmp"
                with open(tmp_matrix, "w", encoding="utf-8") as f:
                    json.dump(matrix, f, indent=4)
                os.replace(tmp_matrix, ACCOUNT_MATRIX_PATH)
            except Exception as e:
                print(f"[WARN] Failed to harmonize account_matrix.json: {e}", file=sys.stderr)

        try:
            os.makedirs(os.path.dirname(ACTIVE_ACCOUNT_TXT), exist_ok=True)
            with open(ACTIVE_ACCOUNT_TXT, "w", encoding="utf-8") as f:
                f.write(letter)
        except Exception:
            pass

        gemini_active_slot = str(_GEMINI_HOME / "config" / "active_slot")
        try:
            os.makedirs(os.path.dirname(gemini_active_slot), exist_ok=True)
            with open(gemini_active_slot, "w", encoding="utf-8") as f:
                f.write(slot_id)
        except Exception:
            pass

        gemini_key = slot_data.get("services", {}).get("gemini")
        if gemini_key:
            self.sync_to_harness(gemini_key)

        return slot_data

    def get_next_slot_for_service(self, service: str = "gemini") -> Tuple[Optional[str], Optional[str]]:
        vault = self.load_vault()
        now = time.time()
        candidates = []

        for s_id, s in vault["slots"].items():
            srv = s.get("services", {})
            key = srv.get(service)
            if not key and service == "decision_1":
                key = srv.get("gemini")

            if not key or not key.strip():
                continue

            health = s.get("health", {})
            status = health.get("status", "UNCONFIGURED")
            cd = health.get("cooldown_until", 0)

            if status == "DISABLED":
                continue
            if cd > now:
                continue

            ration = s.get("ration", {})
            weight = max(0.01, float(ration.get("weight_ratio", 1.0)))
            req_today = int(ration.get("requests_today", 0))
            score = req_today / weight

            candidates.append({
                "slot_id": s_id,
                "key": key.strip(),
                "score": score,
                "requests_today": req_today,
                "weight": weight
            })

        if not candidates:
            extras = vault.get("extra_keys", {})
            extra_key = extras.get(service) or (extras.get("gemini") if service == "decision_1" else None)
            if not extra_key and extras.get("spare_gemini_keys"):
                extra_key = extras["spare_gemini_keys"][0]
            if extra_key:
                return "extra_keys", extra_key
            return None, None

        candidates.sort(key=lambda x: (x["score"], x["requests_today"]))
        chosen = candidates[0]
        chosen_id = chosen["slot_id"]

        vault["slots"][chosen_id]["ration"]["requests_today"] += 1
        vault["active_slot"] = chosen_id
        self.save_vault(vault)

        return chosen_id, chosen["key"]

    # ==========================================================
    # YOUTUBE DATA API V3 OAUTH MATRIX INTEGRATION
    # ==========================================================
    def update_youtube_slot(self, slot_query: str, channel_id: str, channel_title: str,
                            client_secret_path: str, token_path: str) -> Dict[str, Any]:
        """Atomically populates YouTube identity and credentials into a matrix slot."""
        slot_id = self.resolve_slot_id(slot_query)
        vault = self.load_vault()
        slot = vault["slots"][slot_id]
        
        try:
            now_pt_iso = datetime.now(ZoneInfo("America/Los_Angeles")).isoformat()
        except Exception:
            now_pt_iso = datetime.now(timezone.utc).isoformat()
            
        slot["youtube"] = {
            "channel_id": channel_id.strip(),
            "channel_title": channel_title.strip(),
            "client_secret_path": client_secret_path.strip(),
            "token_path": token_path.strip(),
            "quota": {
                "units_used_today": 0,
                "uploads_today": 0,
                "max_units_day": 10000,
                "max_uploads_day": 100,
                "last_reset_pt": now_pt_iso
            },
            "health": {
                "status": "ACTIVE",
                "cooldown_until": 0,
                "consecutive_403": 0
            }
        }
        self.save_vault(vault)
        return slot

    def get_next_slot_for_youtube_upload(self) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
        """
        Selects the optimal slot for YouTube video upload using weighted deficit round-robin.
        Enforces accurate 1,650 unit headroom (1,600 upload + 50 thumb) and automatically
        recovers expired COOLDOWN slots.
        """
        vault = self.load_vault()
        self._check_midnight_pt_reset(vault)
        now_ts = time.time()
        candidates = []

        for s_id, s in vault["slots"].items():
            yt = s.get("youtube")
            if not yt or not isinstance(yt, dict):
                continue

            hlth = yt.get("health", {})
            st = hlth.get("status", "UNCONFIGURED")
            cd = hlth.get("cooldown_until", 0)

            # Automatic cooldown recovery
            if st == "COOLDOWN":
                if now_ts >= cd:
                    hlth["status"] = "ACTIVE"
                    hlth["cooldown_until"] = 0
                    hlth["consecutive_403"] = 0
                    st = "ACTIVE"
                else:
                    continue
            elif st != "ACTIVE":
                continue

            token_path = yt.get("token_path", "")
            if not token_path or not os.path.exists(token_path):
                continue

            q = yt.get("quota", {})
            used_units = q.get("units_used_today", 0)
            uploads_done = q.get("uploads_today", 0)
            max_units = q.get("max_units_day", 10000)
            max_uploads = q.get("max_uploads_day", 100)

            # Quota enforcement: Require 1,650 units headroom AND uploads_done < max_uploads
            if (used_units + 1650) > max_units:
                continue
            if uploads_done >= max_uploads:
                continue

            ratio = max(0.01, float(s.get("ration", {}).get("weight_ratio", 1.0)))
            score = uploads_done / ratio
            candidates.append((score, s_id, yt))

        if not candidates:
            return None, None

        candidates.sort(key=lambda x: x[0])
        chosen_id, chosen_yt = candidates[0][1], candidates[0][2]
        return chosen_id, chosen_yt

    def record_youtube_usage(self, slot_id: str, units: int = 1650, uploads: int = 1):
        """Records actual YouTube API quota consumption."""
        vault = self.load_vault()
        if slot_id in vault["slots"] and "youtube" in vault["slots"][slot_id]:
            q = vault["slots"][slot_id]["youtube"]["quota"]
            q["units_used_today"] = q.get("units_used_today", 0) + units
            q["uploads_today"] = q.get("uploads_today", 0) + uploads
            self.save_vault(vault)

    def mark_youtube_exhausted(self, slot_id: str, cooldown_seconds: Optional[int] = None):
        """Marks YouTube slot in COOLDOWN until midnight PT or specified duration."""
        if cooldown_seconds is None:
            cooldown_seconds = seconds_until_midnight_pt()
        vault = self.load_vault()
        if slot_id in vault["slots"] and "youtube" in vault["slots"][slot_id]:
            hlth = vault["slots"][slot_id]["youtube"]["health"]
            hlth["status"] = "COOLDOWN"
            hlth["cooldown_until"] = time.time() + cooldown_seconds
            hlth["consecutive_403"] = hlth.get("consecutive_403", 0) + 1
            self.save_vault(vault)
            print(f"[VAULT] YouTube slot {slot_id} marked COOLDOWN for {cooldown_seconds}s (until midnight PT).")

    def mark_exhausted(self, slot_id: str, cooldown_seconds: int = 3600, service: str = "gemini"):
        vault = self.load_vault()
        if slot_id in vault["slots"]:
            slot = vault["slots"][slot_id]
            slot["health"]["status"] = "COOLDOWN"
            slot["health"]["cooldown_until"] = time.time() + cooldown_seconds
            slot["health"]["consecutive_429"] = slot["health"].get("consecutive_429", 0) + 1
            slot["health"]["last_error"] = f"HTTP 429 on {service} at {datetime.now(timezone.utc).isoformat()}"
            self.save_vault(vault)

    def reset_cooldown(self, slot_query: Optional[str] = None):
        vault = self.load_vault()
        if slot_query:
            slot_id = self.resolve_slot_id(slot_query)
            if slot_id in vault["slots"]:
                s = vault["slots"][slot_id]
                s["health"]["cooldown_until"] = 0
                s["health"]["consecutive_429"] = 0
                s["health"]["status"] = "ACTIVE" if s.get("services", {}).get("gemini") else "UNCONFIGURED"
                if s.get("youtube"):
                    s["youtube"]["health"]["cooldown_until"] = 0
                    s["youtube"]["health"]["status"] = "ACTIVE"
        else:
            for s in vault["slots"].values():
                s["health"]["cooldown_until"] = 0
                s["health"]["consecutive_429"] = 0
                s["health"]["status"] = "ACTIVE" if s.get("services", {}).get("gemini") else "UNCONFIGURED"
                if s.get("youtube"):
                    s["youtube"]["health"]["cooldown_until"] = 0
                    s["youtube"]["health"]["status"] = "ACTIVE"
        self.save_vault(vault)
        print("[VAULT] Cooldown reset successfully.")

    def verify_key(self, key: str) -> Tuple[bool, str]:
        if not key or not key.strip():
            return False, "Key is empty"
        url = "https://generativelanguage.googleapis.com/v1beta/models"
        try:
            req = urllib.request.Request(url, headers={"x-goog-api-key": key.strip()})
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    return True, "Key verified successfully (HTTP 200 OK)"
        except urllib.error.HTTPError as e:
            return False, f"HTTP {e.code}: {e.reason}"
        except Exception as e:
            return False, str(e)
        return False, "Unknown error"

    def sync_to_harness(self, active_key: str, active_model: str = "gemini-3.5-flash"):
        if os.path.exists(DSH_CREDENTIALS_PATH):
            try:
                with open(DSH_CREDENTIALS_PATH, "r", encoding="utf-8") as f:
                    lines = f.readlines()
                new_lines = []
                replaced = False
                for line in lines:
                    if line.strip().startswith("CUSTOMGEMINI_API_KEY:"):
                        new_lines.append(f"  CUSTOMGEMINI_API_KEY: {active_key}\n")
                        replaced = True
                    else:
                        new_lines.append(line)
                if not replaced:
                    new_lines.append(f"  CUSTOMGEMINI_API_KEY: {active_key}\n")
                
                tmp_cred = DSH_CREDENTIALS_PATH + ".tmp"
                with open(tmp_cred, "w", encoding="utf-8") as f:
                    f.writelines(new_lines)
                os.replace(tmp_cred, DSH_CREDENTIALS_PATH)
            except Exception as e:
                print(f"[WARN] Failed to patch Harness credentials: {e}", file=sys.stderr)

        if os.path.exists(DSH_PATCH_PATH):
            try:
                with open(DSH_PATCH_PATH, "r", encoding="utf-8") as f:
                    content = f.read()
                import re
                content = re.sub(r'model:\s*gemini-[^\s]+', f'model: {active_model}', content)
                tmp_patch = DSH_PATCH_PATH + ".tmp"
                with open(tmp_patch, "w", encoding="utf-8") as f:
                    f.write(content)
                os.replace(tmp_patch, DSH_PATCH_PATH)
            except Exception as e:
                print(f"[WARN] Failed to patch cordis.patch.yml: {e}", file=sys.stderr)

    def print_status(self):
        vault = self.load_vault()
        now = time.time()
        print("\n" + "=" * 105)
        print(f"  7-SLOT MATRIX API KEY & YOUTUBE OAUTH VAULT (v{vault.get('schema_version', '2.1.0')})")
        print(f"  Active Slot: {vault.get('active_slot')} | Updated: {vault.get('last_updated')}")
        print("=" * 105)
        header = f"{'Slot':<8} {'Email':<28} {'Gemini Key':<20} {'YouTube Channel':<22} {'YT Quota':<13} {'Status':<10}"
        print(header)
        print("-" * 105)

        for s_id, s in sorted(vault["slots"].items()):
            srv = s.get("services", {})
            g_key = mask_key(srv.get("gemini", ""))
            
            yt = s.get("youtube")
            if yt and isinstance(yt, dict):
                yt_name = (yt.get("channel_title") or yt.get("channel_id") or "LINKED")[:20]
                q = yt.get("quota", {})
                yt_quota_str = f"{q.get('units_used_today', 0)}u/{q.get('uploads_today', 0)}up"
                hlth = yt.get("health", {})
                cd = int(max(0, hlth.get("cooldown_until", 0) - now))
                yt_status = f"CD({cd}s)" if cd > 0 else hlth.get("status", "ACTIVE")
            else:
                yt_name = "UNCONFIGURED"
                yt_quota_str = "0u/0up"
                yt_status = "NONE"

            health = s.get("health", {})
            cd_g = int(max(0, health.get("cooldown_until", 0) - now))
            gemini_status = f"CD({cd_g}s)" if cd_g > 0 else health.get("status", "UNCONFIGURED")

            combined_status = f"G:{gemini_status}|YT:{yt_status}"
            print(f"{s_id:<8} {s.get('email', ''):<28} {g_key:<20} {yt_name:<22} {yt_quota_str:<13} {combined_status:<10}")

        print("-" * 105)
        extras = vault.get("extra_keys", {})
        print(f"Global Extra Keys: ElevenLabs={'SET' if extras.get('elevenlabs') else 'NONE'} | "
              f"Anthropic={'SET' if extras.get('anthropic') else 'NONE'} | "
              f"OpenAI={'SET' if extras.get('openai') else 'NONE'} | "
              f"SpareGemini={len(extras.get('spare_gemini_keys', []))}")
        print("=" * 105 + "\n")

def main():
    import argparse
    parser = argparse.ArgumentParser(description="6-Slot API Key & YouTube OAuth Vault Manager v2.0")
    parser.add_argument("--status", action="store_true", help="Print table of slots and keys")
    parser.add_argument("--reset-cooldown", action="store_true", help="Reset cooldown on all slots")
    
    subparsers = parser.add_subparsers(dest="command")

    # Add Gemini key
    add_parser = subparsers.add_parser("add", help="Add or update a slot key")
    add_parser.add_argument("--slot", required=True, help="Slot ID or letter (e.g. a, b, slot_1)")
    add_parser.add_argument("--service", default="gemini", help="Service name (gemini, decision_1, elevenlabs)")
    add_parser.add_argument("--key", required=True, help="API Key value")
    add_parser.add_argument("--project", default=None, help="GCP Project ID (for Gemini keys)")
    add_parser.add_argument("--weight", type=float, default=None, help="Weight ratio for deficit round-robin")

    # Set active
    swap_parser = subparsers.add_parser("set-active", help="Set active slot and synchronize matrix")
    swap_parser.add_argument("--slot", required=True, help="Slot ID or letter (e.g. a, b, slot_1)")

    # Status subcommand
    subparsers.add_parser("status", help="Print table of slots and keys")

    # Verify subcommand
    subparsers.add_parser("verify", help="Verify keys against Google API")

    # Sync harness subcommand
    subparsers.add_parser("sync-harness", help="Sync active key directly to DeepSeek Harness")

    args = parser.parse_args()
    vm = KeyVaultManager()

    if args.status or args.command == "status":
        vm.print_status()
        return

    if args.reset_cooldown:
        vm.reset_cooldown()
        vm.print_status()
        return

    if args.command == "add":
        try:
            slot = vm.add_key_to_slot(args.slot, args.service, args.key, gcp_project_id=args.project, weight_ratio=args.weight)
            print(f"[OK] Added '{args.service}' key to {slot['slot_letter'].upper()} ({slot['email']})")
            vm.print_status()
        except ValueError as ve:
            print(f"[ERROR] {ve}", file=sys.stderr)
            sys.exit(1)

    elif args.command == "set-active":
        slot = vm.set_active_slot(args.slot)
        print(f"[OK] Active slot set to {slot['slot_letter'].upper()} ({slot['email']}) across Vault and Matrix.")

    elif args.command == "verify":
        vault = vm.load_vault()
        print("\nVerifying configured Gemini keys against Google Generative Language API...")
        for s_id, s in sorted(vault["slots"].items()):
            key = s.get("services", {}).get("gemini")
            if key:
                ok, msg = vm.verify_key(key)
                status_icon = "PASS" if ok else "FAIL"
                print(f"[{status_icon}] {s_id} ({s.get('email')}): {msg}")
            else:
                print(f"[SKIP] {s_id} ({s.get('email')}): No key configured")

    elif args.command == "sync-harness":
        slot, key = vm.get_next_slot_for_service("gemini")
        if key:
            vm.sync_to_harness(key)
            print(f"[OK] Synced {slot} key to DeepSeek Harness (.credentials.yaml & cordis.patch.yml)")
        else:
            print("[WARN] No active key found in vault to sync.")

    else:
        vm.print_status()

if __name__ == "__main__":
    main()
