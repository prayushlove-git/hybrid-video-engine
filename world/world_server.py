"""Local Earth Studio server: HTTP Range media streaming + dual-location vault auto-save."""
from __future__ import annotations

import argparse
import http.server
import json
import mimetypes
import os
import socketserver
from pathlib import Path
from typing import Any

from core import paths
ROOT = paths.engine_root()
WORLD_JSON = Path(__file__).resolve().parent / "earth_world.json"

MEDIA_ROOTS: dict[str, Path] = {
    "/media/desktop/": Path(os.environ.get("HYBRID_FINAL_MASTERS_DIR", str(paths.work_dir() / "Final_Masters"))),
    "/media/engine_work/": paths.work_dir(),
}

BACKUP_VAULTS: tuple[Path, ...] = (
    paths.vault_dir() / "earth_studio_vault",
    paths.work_dir() / "earth_world_backup",
)


def _safe_resolve(base: Path, rel_path: str) -> Path | None:
    clean = rel_path.lstrip("/").replace("\\", "/")
    candidate = (base / clean).resolve()
    try:
        candidate.relative_to(base.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def sync_world_and_vaults(world_data: dict[str, Any], primary_path: Path = WORLD_JSON, vaults: tuple[Path, ...] = BACKUP_VAULTS) -> list[str]:
    """Write primary earth_world.json and mirror portable registry into external backup vaults."""
    payload = json.dumps(world_data, indent=2, ensure_ascii=False)
    primary_path.parent.mkdir(parents=True, exist_ok=True)
    primary_path.write_text(payload, encoding="utf-8")

    saved_paths = [str(primary_path)]
    catalog = {
        "schema_version": world_data.get("schema_version", "1.1.0"),
        "planet": world_data.get("planet", {}),
        "studio_count": len(world_data.get("studios", [])),
        "studios": [
            {
                "id": s.get("id"),
                "name": s.get("name"),
                "region": s.get("region"),
                "lat": s.get("lat"),
                "lon": s.get("lon"),
                "prefab_glb": s.get("prefab_glb"),
                "video_url": s.get("video_url"),
                "portal_url": s.get("portal_url"),
            }
            for s in world_data.get("studios", [])
        ],
    }
    catalog_txt = json.dumps(catalog, indent=2, ensure_ascii=False)
    for vault in vaults:
        vault.mkdir(parents=True, exist_ok=True)
        w_out = vault / "earth_world.json"
        c_out = vault / "projects_catalog.json"
        w_out.write_text(payload, encoding="utf-8")
        c_out.write_text(catalog_txt, encoding="utf-8")
        saved_paths.append(str(w_out))
    return saved_paths


class EarthStudioHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self) -> None:
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _serve_range_file(self, target: Path) -> None:
        size = target.stat().st_size
        ctype, _ = mimetypes.guess_type(str(target))
        ctype = ctype or "application/octet-stream"
        range_hdr = self.headers.get("Range")
        start, end = 0, size - 1
        status = 200
        if range_hdr and range_hdr.startswith("bytes="):
            parts = range_hdr[6:].split("-", 1)
            start = int(parts[0]) if parts[0] else 0
            end = int(parts[1]) if len(parts) > 1 and parts[1] else size - 1
            start = max(0, min(start, size - 1))
            end = max(start, min(end, size - 1))
            status = 206

        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with target.open("rb") as f:
            f.seek(start)
            remaining = length
            while remaining > 0:
                chunk = f.read(min(65536, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def do_GET(self) -> None:  # noqa: N802
        req_path = self.path.split("?", 1)[0]
        for prefix, base in MEDIA_ROOTS.items():
            if req_path.startswith(prefix):
                target = _safe_resolve(base, req_path[len(prefix):])
                if target is None:
                    self.send_error(404, "Media not found or forbidden")
                    return
                self._serve_range_file(target)
                return
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        if self.path.split("?", 1)[0] != "/api/save_world":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 2_000_000:
            self.send_error(400, "Invalid payload size")
            return
        raw = self.rfile.read(length).decode("utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict) or "studios" not in data:
            self.send_error(400, "Missing studios")
            return
        saved = sync_world_and_vaults(data)
        body = json.dumps({"ok": True, "saved": saved}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class ThreadingServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--sync-only", action="store_true")
    args = p.parse_args()

    data = json.loads(WORLD_JSON.read_text(encoding="utf-8"))
    paths = sync_world_and_vaults(data)
    if args.sync_only:
        print(json.dumps({"synced": paths}, indent=2))
        return

    with ThreadingServer(("127.0.0.1", args.port), EarthStudioHandler) as srv:
        print(f"EARTH_STUDIO_SERVER http://127.0.0.1:{args.port}/world/index.html")
        srv.serve_forever()


if __name__ == "__main__":
    main()
