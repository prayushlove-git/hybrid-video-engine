#!/usr/bin/env python3
"""Cross-platform path and token resolver for Hybrid Video Engine."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def engine_root() -> Path:
    env_root = os.environ.get("HYBRID_ENGINE_ROOT") or os.environ.get("VPH_ROOT")
    if env_root:
        return Path(env_root).resolve()
    return Path(__file__).resolve().parent.parent


def gemini_home() -> Path:
    env_gem = os.environ.get("GEMINI_HOME")
    if env_gem:
        return Path(env_gem).resolve()
    return (Path.home() / ".gemini").resolve()


def config_dir() -> Path:
    return engine_root() / "config"


def build_dir() -> Path:
    d = engine_root() / "build"
    d.mkdir(parents=True, exist_ok=True)
    return d


def work_dir() -> Path:
    d = engine_root() / "work"
    d.mkdir(parents=True, exist_ok=True)
    return d


def vault_dir() -> Path:
    d = engine_root() / "vault"
    d.mkdir(parents=True, exist_ok=True)
    return d


def story_rag_db() -> Path:
    env_db = os.environ.get("STORY_RAG_DB_PATH")
    if env_db:
        return Path(env_db).resolve()
    return vault_dir() / "story_rag.db"


def sorted_cache_db() -> Path:
    env_db = os.environ.get("SORTED_CACHE_DB_PATH")
    if env_db:
        return Path(env_db).resolve()
    return vault_dir() / "sorted_cache.db"


def desktop_delivery_dir() -> Path:
    env_dir = os.environ.get("VPH_DESKTOP_DELIVERY_DIR")
    if env_dir:
        return Path(env_dir).resolve()
    return (Path.home() / "Desktop" / "01_Videos" / "Final_Masters").resolve()


def tools_bin_dir() -> Path:
    env_bin = os.environ.get("HYBRID_TOOLS_BIN")
    if env_bin:
        return Path(env_bin).resolve()
    return engine_root() / "tools" / "bin"


def tools_external_dir() -> Path:
    env_ext = os.environ.get("HYBRID_TOOLS_EXTERNAL")
    if env_ext:
        return Path(env_ext).resolve()
    return engine_root() / "tools" / "external"


def resolve_python() -> str:
    return sys.executable


def skills_dir() -> Path:
    return engine_root() / "skills"


def antigravity_skills_dir() -> Path:
    return skills_dir()


def exe_name(stem: str) -> str:
    if os.name == "nt" and not stem.lower().endswith(".exe"):
        return f"{stem}.exe"
    return stem


def tool_bin(stem: str) -> Path:
    """Resolve a compiled tool binary across tools/bin, crate release targets, or PATH."""
    ename = exe_name(stem)
    cand = tools_bin_dir() / ename
    if cand.is_file():
        return cand
    # Check local first-party or fetched crate release outputs
    root = engine_root()
    local_cands = [
        root / "tools" / stem.replace("-", "_") / "target" / "release" / ename,
        root / "tools" / "cargo_target" / "release" / ename,
        root / "tools" / "external" / stem / "target" / "release" / ename,
    ]
    for lc in local_cands:
        if lc.is_file():
            return lc
    found = shutil.which(stem) or shutil.which(ename)
    if found:
        return Path(found)
    return cand


def ffmpeg_bin() -> str:
    env_ff = os.environ.get("FFMPEG_BIN")
    if env_ff and Path(env_ff).is_file():
        return env_ff
    local_ff = tools_bin_dir() / exe_name("ffmpeg")
    if local_ff.is_file():
        return str(local_ff)
    return shutil.which("ffmpeg") or "ffmpeg"


def ffprobe_bin() -> str:
    env_fp = os.environ.get("FFPROBE_BIN")
    if env_fp and Path(env_fp).is_file():
        return env_fp
    local_fp = tools_bin_dir() / exe_name("ffprobe")
    if local_fp.is_file():
        return str(local_fp)
    return shutil.which("ffprobe") or "ffprobe"


def manimgx_python() -> Path:
    env_py = os.environ.get("MANIMGX_PYTHON")
    if env_py:
        return Path(env_py)
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            p = Path(local_app) / "manimgx" / "venv" / "Scripts" / "python.exe"
            if p.is_file():
                return p
    else:
        p = Path.home() / ".local" / "share" / "manimgx" / "venv" / "bin" / "python"
        if p.is_file():
            return p
    return Path(shutil.which("manimgx-python") or "manimgx-python-not-installed")


def expand_token(val: str, root: Path | None = None) -> str:
    r = (root or engine_root()).resolve()
    tbin = (r / "tools" / "bin")
    ext = ".exe" if os.name == "nt" else ""
    mapping = {
        "{ENGINE_ROOT}": str(r),
        "{TOOLS_BIN}": str(tbin),
        "{TOOLS_EXTERNAL}": str(r / "tools" / "external"),
        "{PYTHON_EXE}": sys.executable,
        "{FFMPEG_BIN}": ffmpeg_bin(),
        "{FFPROBE_BIN}": ffprobe_bin(),
        "{MANIMGX_PYTHON}": str(manimgx_python()),
        "{EXE}": ext,
    }
    out = val
    for tok, repl in mapping.items():
        out = out.replace(tok, repl)
    return out
