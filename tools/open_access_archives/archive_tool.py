#!/usr/bin/env python3
"""
Unified 10 Open-Access Archives & Museum Libraries Tool
Module: tools/open_access_archives\\archive_tool.py
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Tuple

import requests

SOURCES_PATH = Path(__file__).resolve().parent / "sources.json"
DEFAULT_HEADERS = {
    "User-Agent": "AIVideoEngineOpenAccessTool/1.0",
    "Accept": "application/json",
}


def list_sources() -> List[Dict[str, Any]]:
    data = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    return list(data.get("sources") or [])


def get_source(source_id: str) -> Dict[str, Any]:
    key = source_id.strip().lower()
    for src in list_sources():
        if src["id"] == key:
            return src
    valid = ", ".join(s["id"] for s in list_sources())
    raise KeyError(f"Unknown archive source '{source_id}'. Valid: {valid}")


def build_search_request(source_id: str, query: str, limit: int = 5) -> Tuple[str, Dict[str, Any], Dict[str, str]]:
    src = get_source(source_id)
    params: Dict[str, Any] = dict(src.get("static_params") or {})
    params[src["query_param"]] = query
    if src.get("limit_param"):
        params[src["limit_param"]] = limit

    headers = dict(DEFAULT_HEADERS)
    auth_type = src.get("auth_type", "none")
    env_var = src.get("env_var")
    if auth_type != "none" and env_var:
        token = os.environ.get(env_var, "").strip()
        if not token:
            raise RuntimeError(f"Missing required environment variable '{env_var}' for {src['name']}.")
        if auth_type == "query_key":
            params[src["auth_param"]] = token
        elif auth_type == "header_token":
            headers["Authorization"] = f"{src.get('auth_prefix', 'Bearer ')}{token}"

    return src["search_endpoint"], params, headers


def search_source(source_id: str, query: str, limit: int = 5, timeout_sec: int = 20) -> Dict[str, Any]:
    url, params, headers = build_search_request(source_id, query, limit=limit)
    resp = requests.get(url, params=params, headers=headers, timeout=timeout_sec)
    resp.raise_for_status()
    return {"source_id": source_id, "url": url, "data": resp.json()}


def main() -> int:
    ap = argparse.ArgumentParser(description="10 Open-Access Archives & Museum Libraries Tool")
    ap.add_argument("--list", action="store_true", help="List all 10 configured open-access archives")
    ap.add_argument("--source", type=str, default=None, help="Archive ID (e.g. wikimedia, nasa, met, loc)")
    ap.add_argument("--query", type=str, default=None, help="Search query")
    ap.add_argument("--limit", type=int, default=5, help="Max results")
    args = ap.parse_args()

    if args.list or not args.source:
        for idx, s in enumerate(list_sources(), start=1):
            auth = "No Key" if s["auth_type"] == "none" else f"Env: {s['env_var']}"
            print(f"{idx:2d}. {s['id']:<18} | {s['name']:<42} | {auth:<24} | {s['base_url']}")
        return 0

    if not args.query:
        raise SystemExit("ERROR: --query is required when --source is specified.")

    out = search_source(args.source, args.query, limit=args.limit)
    print(json.dumps(out, indent=2)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
