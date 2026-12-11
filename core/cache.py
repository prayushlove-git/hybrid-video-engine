#!/usr/bin/env python3
"""SHA-256 content-addressed intermediate artifact cache for chunked video builds."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


class ChunkCache:
    """Stores per-chunk input+param hashes and output manifests under `cache_dir`."""

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = Path(cache_dir)

    def _receipt_path(self, chunk_id: str) -> Path:
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", chunk_id)
        return self.cache_dir / f"{safe}.json"

    def compute_key(
        self,
        chunk_id: str,
        params: Dict[str, Any],
        input_files: Optional[List[Path]] = None,
    ) -> str:
        payload: Dict[str, Any] = {
            "chunk_id": chunk_id,
            "params": params,
            "inputs": [],
        }
        for p in sorted((Path(x) for x in (input_files or [])), key=lambda x: str(x)):
            if p.is_file():
                payload["inputs"].append({"name": p.name, "sha256": _sha256_file(p)})
            else:
                payload["inputs"].append({"name": p.name, "sha256": "MISSING"})
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def is_hit(self, chunk_id: str, key: str, expected_outputs: List[Path]) -> bool:
        receipt = self._receipt_path(chunk_id)
        if not receipt.is_file():
            return False
        try:
            data = json.loads(receipt.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        if not isinstance(data, dict) or data.get("key") != key:
            return False
        for out in expected_outputs:
            p = Path(out)
            if not p.is_file() or p.stat().st_size == 0:
                return False
        return True

    def record(
        self,
        chunk_id: str,
        key: str,
        outputs: List[Path],
        meta: Optional[Dict[str, Any]] = None,
    ) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        receipt = self._receipt_path(chunk_id)
        data = {
            "chunk_id": chunk_id,
            "key": key,
            "outputs": [str(Path(p)) for p in outputs],
            "meta": meta or {},
        }
        receipt.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return receipt
