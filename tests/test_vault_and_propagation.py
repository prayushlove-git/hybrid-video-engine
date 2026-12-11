"""
Unit Tests for 6-Slot Key Vault, Weighted Rotary Governor, and Live Propagation
Test: tests/test_vault_and_propagation.py
"""

from pathlib import Path
import os
import sys
import json
import time
import unittest
import tempfile
import shutil

# Ensure scripts dir is on sys.path
SCRIPTS_DIR = str(Path(__import__("os").environ.get("VPH_ROOT", str(Path(__file__).resolve().parents[1]))) / "core")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from core.vault_manager import KeyVaultManager, compute_fingerprint, mask_key
from core.gemini_decisions_gatekeeper import GeminiDecisionsGatekeeper

class TestVaultAndPropagation(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.test_vault_path = os.path.join(self.test_dir, "test_vault.json")
        self.vm = KeyVaultManager(vault_path=self.test_vault_path)
        self.vm.initialize_default_vault()

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_1_duplicate_key_fingerprint_rejected(self):
        """Proves duplicate key across two slots is rejected with ValueError."""
        dummy_key = "AIzaSyFakeKeyForTest1234567890abcdef"
        
        # Add to slot_1
        self.vm.add_key_to_slot("a", "gemini", dummy_key)
        
        # Attempt to add exact same key to slot_2 -> MUST RAISE ValueError
        with self.assertRaises(ValueError) as ctx:
            self.vm.add_key_to_slot("b", "gemini", dummy_key)
        
        self.assertIn("Duplicate key detected", str(ctx.exception))
        print("\n✔ TEST 1 PASSED: Duplicate key fingerprint was cleanly rejected!")

    def test_2_weighted_ratio_selection_and_cooldown_skip(self):
        """Proves weighted ratio distributes requests and skips 429 cooldown slot."""
        key_a = "AIzaSyKeySlotA_UniqueFingerprint11111"
        key_b = "AIzaSyKeySlotB_UniqueFingerprint22222"
        key_c = "AIzaSyKeySlotC_UniqueFingerprint33333"

        # Configure 3 slots with weights: A=1.0, B=2.0, C=1.0
        self.vm.add_key_to_slot("a", "gemini", key_a, weight_ratio=1.0)
        self.vm.add_key_to_slot("b", "gemini", key_b, weight_ratio=2.0)
        self.vm.add_key_to_slot("c", "gemini", key_c, weight_ratio=1.0)

        # Mark Slot A in COOLDOWN (simulated 429)
        self.vm.mark_exhausted("slot_1", cooldown_seconds=3600)

        # Run 10 simulated requests
        selected_slots = []
        for _ in range(10):
            slot_id, _ = self.vm.get_next_slot_for_service("gemini")
            selected_slots.append(slot_id)

        # Slot A MUST NEVER be selected (it is in cooldown)
        self.assertNotIn("slot_1", selected_slots, "Cooldown slot_1 was incorrectly selected!")

        # Slot B (weight=2.0) should receive approximately 2x traffic of Slot C (weight=1.0)
        count_b = selected_slots.count("slot_2")
        count_c = selected_slots.count("slot_3")
        self.assertGreater(count_b, count_c, f"Slot B ({count_b}) did not receive more requests than Slot C ({count_c})")
        print(f"\n✔ TEST 2 PASSED: 10 requests distributed as Slot B={count_b}, Slot C={count_c}, Slot A(cooldown)=0")

    def test_3_propagation_priority_over_stale_os_environ(self):
        """Proves GeminiDecisionsGatekeeper resolves from Vault even when stale GEMINI_API_KEY is in os.environ."""
        stale_env_key = "STALE_OS_ENV_KEY_OLD_DO_NOT_USE"
        os.environ["GEMINI_API_KEY"] = stale_env_key

        # Set unique key in active slot in test vault
        vault_real_key = "AIzaSyVaultActiveFreshKey9999999"
        self.vm.add_key_to_slot("e", "gemini", vault_real_key)
        self.vm.set_active_slot("e")

        # Temporarily point default vault path to our isolated test vault
        from core import vault_manager as _vm_mod
        original_vault_path = _vm_mod.VAULT_PATH
        try:
            _vm_mod.VAULT_PATH = self.test_vault_path
            # Instantiate Gatekeeper with zero args
            gk = GeminiDecisionsGatekeeper(cache_path=os.path.join(self.test_dir, "cache.json"))

            # The gatekeeper should resolve to the active vault key, NOT the stale env key
            self.assertNotEqual(gk.api_key, stale_env_key, "Gatekeeper incorrectly used stale os.environ key!")
            self.assertEqual(gk.api_key, vault_real_key, "Gatekeeper did not resolve test vault active key")
            self.assertTrue(len(gk.api_key) > 10, "Gatekeeper resolved key is too short or empty")
            print(f"\n✔ TEST 3 PASSED: Gatekeeper resolved live key '{mask_key(gk.api_key)}' (Slot: {gk.active_slot}) over stale OS env var!")
        finally:
            _vm_mod.VAULT_PATH = original_vault_path
            if "GEMINI_API_KEY" in os.environ:
                del os.environ["GEMINI_API_KEY"]

if __name__ == "__main__":
    unittest.main()
