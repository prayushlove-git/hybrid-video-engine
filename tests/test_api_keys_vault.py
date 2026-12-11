"""
Test Suite for 7-Slot API Key Vault & Vault Manager (v2.0.0)
File: tests/test_api_keys_vault.py
"""

import os
import sys

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPTS_DIR = os.path.join(ROOT_DIR, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from core.vault_manager import DEFAULT_SLOTS_DEF, KeyVaultManager  # noqa: E402


def test_vault_structure_and_slots(tmp_path):
    """Verify v2.0.0 vault schema contains all 7 configured slots and service/health blocks."""
    vm = KeyVaultManager(vault_path=str(tmp_path / "default_vault.json"))
    vault = vm.initialize_default_vault()

    assert vault.get("schema_version") == "2.0.0"
    assert "slots" in vault
    assert len(vault["slots"]) == 7

    for idx in range(1, 8):
        slot_id = f"slot_{idx}"
        assert slot_id in vault["slots"]
        assert slot_id in DEFAULT_SLOTS_DEF
        slot_data = vault["slots"][slot_id]
        assert "services" in slot_data
        assert "gemini" in slot_data["services"]
        assert "health" in slot_data
        assert "status" in slot_data["health"]
        assert "cooldown_until" in slot_data["health"]


def test_add_and_retrieve_key(tmp_path):
    """Test adding a Gemini key to a slot and verifying active health status."""
    vm = KeyVaultManager(vault_path=str(tmp_path / "test_vault.json"))
    vm.initialize_default_vault()

    test_key = "TEST_SYNTHETIC_PRIMARY_KEY_SLOT_1"
    slot_data = vm.add_key_to_slot("slot_1", "gemini", test_key, gcp_project_id="test-proj-1")

    assert slot_data["services"]["gemini"] == test_key
    assert slot_data["services"]["gcp_project_id"] == "test-proj-1"
    assert slot_data["health"]["status"] == "ACTIVE"


def test_get_next_available_key(tmp_path):
    """Test failover when slot_1 is marked EXHAUSTED/COOLDOWN."""
    vm = KeyVaultManager(vault_path=str(tmp_path / "test_vault.json"))
    vm.initialize_default_vault()

    vm.add_key_to_slot("slot_1", "gemini", "TEST_SYNTHETIC_KEY_SLOT_1", gcp_project_id="proj-a")
    vm.add_key_to_slot("slot_2", "gemini", "TEST_SYNTHETIC_KEY_SLOT_2", gcp_project_id="proj-b")

    slot, key = vm.get_next_slot_for_service("gemini")
    assert slot == "slot_1"
    assert key == "TEST_SYNTHETIC_KEY_SLOT_1"

    vm.mark_exhausted(slot_id="slot_1", cooldown_seconds=3600)

    next_slot, next_key = vm.get_next_slot_for_service("gemini")
    assert next_slot == "slot_2"
    assert next_key == "TEST_SYNTHETIC_KEY_SLOT_2"
