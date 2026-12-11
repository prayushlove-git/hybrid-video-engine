import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

TOOLS_DIR = (Path(__import__("os").environ.get("VPH_ROOT", str(Path(__file__).resolve().parents[1]))) / "tools" / "open_access_archives")
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import archive_tool

EXPECTED_IDS = {
    "wikimedia",
    "europeana",
    "internet_archive",
    "loc",
    "smithsonian",
    "rijksmuseum",
    "met",
    "nypl",
    "nasa",
    "nga",
}


def test_catalog_contains_all_10_archives():
    sources = archive_tool.list_sources()
    assert len(sources) == 10
    assert {s["id"] for s in sources} == EXPECTED_IDS


def test_build_search_request_handles_no_key_and_optional_key(monkeypatch):
    url, params, headers = archive_tool.build_search_request("met", "sunflower", limit=3)
    assert "collectionapi.metmuseum.org" in url
    assert params["q"] == "sunflower"
    assert "User-Agent" in headers

    monkeypatch.delenv("NYPL_API_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="NYPL_API_TOKEN"):
        archive_tool.build_search_request("nypl", "manhattan", limit=2)

    monkeypatch.setenv("NYPL_API_TOKEN", "test-token-123")
    url2, params2, headers2 = archive_tool.build_search_request("nypl", "manhattan", limit=2)
    assert "api.repo.nypl.org" in url2
    assert headers2["Authorization"] == "Token token=test-token-123"


def test_search_source_returns_json_payload():
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {"collection": {"items": [{"data": [{"title": "Apollo 11"}]}]}}
    fake_resp.raise_for_status.return_value = None

    with patch.object(archive_tool.requests, "get", return_value=fake_resp) as mock_get:
        res = archive_tool.search_source("nasa", "apollo 11", limit=1)

    assert res["source_id"] == "nasa"
    assert res["data"]["collection"]["items"][0]["data"][0]["title"] == "Apollo 11"
    mock_get.assert_called_once()
