#!/usr/bin/env python3
"""Guided GitHub-repo bootstrapper, profile installer, Brain seeder & hardware tier classifier."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from core import doctor, paths

VALID_PROFILES = ("core", "rust3d", "full", "offline-audio")


def classify_hardware_profile(
    vram_free_mb: float,
    ram_gb: float,
    has_cuda: bool,
) -> Dict[str, Any]:
    """Map real machine VRAM/RAM limits to concrete render defaults and concurrency locks."""
    if not has_cuda or vram_free_mb < 1500:
        return {
            "tier": "cpu_fallback",
            "use_cuda": False,
            "concurrency": 1,
            "proxy_res": [960, 540],
            "final_res": [1920, 1080],
            "pt_spp": 4,
            "video_codec": "libx264",
            "max_exr_pan_x": 0.010,
            "default_chunk_sec": 5.0,
        }
    if vram_free_mb < 6000:
        return {
            "tier": "low_vram_4gb",
            "use_cuda": True,
            "concurrency": 1,
            "proxy_res": [960, 540],
            "final_res": [1920, 1080],
            "pt_spp": 8,
            "video_codec": "h264_nvenc",
            "max_exr_pan_x": 0.010,
            "default_chunk_sec": 10.0,
        }
    return {
        "tier": "mid_vram_8gb" if vram_free_mb < 12000 else "high_vram",
        "use_cuda": True,
        "concurrency": 1 if vram_free_mb < 8000 else 2,
        "proxy_res": [960, 540],
        "final_res": [1920, 1080],
        "pt_spp": 16 if vram_free_mb < 12000 else 32,
        "video_codec": "h264_nvenc",
        "max_exr_pan_x": 0.010,
        "default_chunk_sec": 15.0,
    }


def _detect_ram_and_cuda() -> tuple[float, bool]:
    ram_gb = 16.0
    try:
        import psutil
        ram_gb = round(psutil.virtual_memory().total / (1024 ** 3), 2)
    except Exception:
        pass
    has_cuda = False
    try:
        import torch
        has_cuda = bool(torch.cuda.is_available())
    except Exception:
        has_cuda = False
    return ram_gb, has_cuda


def check_msvc_toolchain() -> Dict[str, Any]:
    """Verify C/C++ linker prerequisites on Windows before invoking Cargo builds."""
    if os.name != "nt":
        cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
        return {"ok": bool(cc), "compiler": cc or "missing", "remediation": "sudo apt-get install build-essential"}
    cl = shutil.which("cl.exe")
    if cl:
        return {"ok": True, "compiler": cl, "remediation": ""}
    vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if vswhere.is_file():
        r = subprocess.run(
            [str(vswhere), "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
            capture_output=True, text=True,
        )
        if r.returncode == 0 and r.stdout.strip():
            return {"ok": True, "compiler": r.stdout.strip(), "remediation": ""}
    return {
        "ok": False,
        "compiler": "missing",
        "remediation": "winget install Microsoft.VisualStudio.2022.BuildTools --override \"--quiet --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended\"",
    }


def _fetch_and_build_profile_tools(
    manifest: Dict[str, Any],
    root: Path,
    *,
    profile: str,
    fetch_tools: bool,
    build_rust: bool,
    cargo_clean: bool,
    with_nc_styles: bool,
) -> Dict[str, Any]:
    ext_dir = root / "tools" / "external"
    bin_dir = root / "tools" / "bin"
    shared_target = root / "tools" / "cargo_target"
    fetched: List[str] = []
    built: List[str] = []
    skipped_nc: List[str] = []
    errors: List[str] = []

    selected = []
    for t in manifest.get("tools", []):
        if t.get("nc_restricted"):
            if not with_nc_styles:
                skipped_nc.append(t["id"])
                continue
            selected.append(t)
        elif profile in t.get("profiles", []):
            selected.append(t)

    if fetch_tools:
        ext_dir.mkdir(parents=True, exist_ok=True)
        for t in selected:
            git_url = t.get("git_url")
            git_sha = t.get("git_sha")
            if not git_url or not git_sha:
                continue
            dest = ext_dir / t["id"]
            try:
                if not (dest / ".git").exists():
                    subprocess.run(["git", "clone", "--no-checkout", git_url, str(dest)], check=True, capture_output=True, text=True)
                subprocess.run(["git", "-C", str(dest), "fetch", "--depth", "1", "origin", git_sha], capture_output=True, text=True)
                subprocess.run(["git", "-C", str(dest), "checkout", "--force", git_sha], check=True, capture_output=True, text=True)
                fetched.append(f"{t['id']}@{git_sha[:12]}")
            except Exception as exc:
                errors.append(f"fetch:{t['id']}:{exc}")

    msvc_info = check_msvc_toolchain()
    if build_rust:
        cargo = shutil.which("cargo")
        if not cargo:
            errors.append("cargo_missing: install Rust via https://rustup.rs")
        elif not msvc_info["ok"]:
            errors.append(f"c_toolchain_missing: {msvc_info['remediation']}")
        else:
            bin_dir.mkdir(parents=True, exist_ok=True)
            shared_target.mkdir(parents=True, exist_ok=True)
            env = os.environ.copy()
            env["CARGO_TARGET_DIR"] = str(shared_target)
            for t in selected:
                crate_dir: Optional[Path] = None
                if t.get("local_crate"):
                    crate_dir = root / t["local_crate"]
                elif t.get("git_url") and t.get("binary_stem"):
                    crate_dir = ext_dir / t["id"]
                if not crate_dir or not (crate_dir / "Cargo.toml").is_file():
                    continue
                cmd = [cargo, "build", "--release", "--manifest-path", str(crate_dir / "Cargo.toml")]
                if t.get("cargo_features"):
                    cmd.extend(["--features", ",".join(t["cargo_features"])])
                r = subprocess.run(cmd, env=env, capture_output=True, text=True)
                if r.returncode != 0:
                    errors.append(f"build:{t['id']}:{r.stderr.strip()[-200:]}")
                    continue
                stems = [t["binary_stem"], *t.get("extra_binaries", [])]
                for stem in stems:
                    ename = paths.exe_name(stem)
                    built_bin = shared_target / "release" / ename
                    if built_bin.is_file():
                        shutil.copy2(built_bin, bin_dir / ename)
                        built.append(ename)
            if cargo_clean and shared_target.exists():
                shutil.rmtree(shared_target, ignore_errors=True)

    return {
        "profile": profile,
        "msvc_toolchain": msvc_info,
        "fetched": fetched,
        "built": built,
        "skipped_nc": skipped_nc,
        "errors": errors,
    }


def init_laptop_brain(root: Path) -> Dict[str, Any]:
    """Provision .env HMAC, seed FTS5 story_rag.db, build SFX DB, and render MCP/GEMINI templates."""
    from core import story_ledger, story_search
    from tools.sfx_vault_mcp import build_database as sfx_builder

    # 1. Provision .env from .env.template with unique 64-hex SBVQA_HMAC_KEY
    env_p = root / ".env"
    tmpl_p = root / ".env.template"
    hmac_generated = False
    if not env_p.is_file() and tmpl_p.is_file():
        txt = tmpl_p.read_text(encoding="utf-8")
        fresh_hmac = secrets.token_hex(32)
        txt = txt.replace("REPLACE_WITH_64_HEX_RANDOM_SECRET", fresh_hmac)
        txt = txt.replace("SBVQA_HMAC_KEY=", f"SBVQA_HMAC_KEY={fresh_hmac}")
        env_p.write_text(txt, encoding="utf-8")
        hmac_generated = True

    # 2. Seed SQLite FTS5 story_rag.db from brain_pack/rag_seed_manifest.json (zero ghost media_assets!)
    seed_p = root / "brain_pack" / "rag_seed_manifest.json"
    sha_p = root / "brain_pack" / "rag_seed_manifest.sha256"
    db_p = paths.story_rag_db()
    inserted = 0
    manifest_sha = ""
    if seed_p.is_file():
        raw_bytes = seed_p.read_bytes()
        manifest_sha = hashlib.sha256(raw_bytes).hexdigest()
        if sha_p.is_file():
            expected_sha = sha_p.read_text(encoding="utf-8").strip().split()[0]
            if expected_sha != manifest_sha:
                raise ValueError(f"rag_seed_manifest.json SHA-256 mismatch: {manifest_sha} != {expected_sha}")
        seed_data = json.loads(raw_bytes.decode("utf-8"))
        items = seed_data.get("items", [])
        db_p.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(str(db_p)) as conn:
            story_ledger.ensure_ledger_schema(conn)
            conn.execute(
                "CREATE TABLE IF NOT EXISTS items ("
                "item_uid TEXT PRIMARY KEY, kind TEXT, id TEXT, title TEXT, tags TEXT, "
                "summary TEXT, path TEXT, status TEXT, sha256 TEXT, meta_json TEXT, updated_at TEXT)"
            )
            conn.executemany(
                "INSERT OR REPLACE INTO items(item_uid,kind,id,title,tags,summary,path,status,sha256,meta_json,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                [
                    (
                        it.get("item_uid", ""), it.get("kind", ""), it.get("id", ""),
                        it.get("title", ""), it.get("tags", ""), it.get("summary", ""),
                        it.get("path", ""), it.get("status", "ok"), it.get("sha256", ""),
                        it.get("meta_json", "{}"), it.get("updated_at", ""),
                    )
                    for it in items
                ],
            )
            fts_counts = story_search.ensure_search_index(conn)
            inserted = int(fts_counts["items"])

    # 3. Build deterministic 500-entry SFX library DB under build/sfx_vault/
    sfx_db = root / "build" / "sfx_vault" / "sfx_library.db"
    sfx_builder.build(str(sfx_db))

    # 4. Render GEMINI.md + mcp_config.json inside GEMINI_HOME
    gem_home = paths.gemini_home()
    (gem_home / "config" / "skills").mkdir(parents=True, exist_ok=True)
    gen_script = root / "brain_pack" / "generate_brain_docs.py"
    if gen_script.is_file():
        subprocess.run([sys.executable, str(gen_script)], cwd=str(root), check=True, capture_output=True)
    gem_tmpl = root / "brain_pack" / "GEMINI.md.template"
    if gem_tmpl.is_file():
        rendered_gem = paths.expand_token(gem_tmpl.read_text(encoding="utf-8"), root=root)
        (gem_home / "GEMINI.md").write_text(rendered_gem, encoding="utf-8")

    mcp_tmpl = root / "brain_pack" / "mcp_config.template.json"
    mcp_out = gem_home / "config" / "mcp_config.json"
    if mcp_tmpl.is_file():
        raw_mcp = mcp_tmpl.read_text(encoding="utf-8")
        rendered_mcp = (
            raw_mcp.replace("${VPH_ROOT}", root.as_posix())
            .replace("{ENGINE_ROOT}", root.as_posix())
            .replace("{PYTHON_EXE}", Path(sys.executable).as_posix())
            .replace("{TOOLS_BIN}", (root / "tools" / "bin").as_posix())
            .replace("{EXE}", ".exe" if os.name == "nt" else "")
        )
        mcp_out.write_text(rendered_mcp, encoding="utf-8")

    # 5. Link/sync skills/ into GEMINI_HOME/config/skills
    linked = 0
    src_skills = root / "skills"
    if src_skills.is_dir():
        for sk in sorted(src_skills.iterdir()):
            if not (sk / "SKILL.md").is_file():
                continue
            target = gem_home / "config" / "skills" / sk.name
            if not target.exists():
                try:
                    if os.name == "nt":
                        subprocess.run(["cmd", "/c", "mklink", "/J", str(target), str(sk)], check=True, capture_output=True)
                    else:
                        target.symlink_to(sk, target_is_directory=True)
                except Exception:
                    shutil.copytree(sk, target, dirs_exist_ok=True)
            linked += 1

    return {
        "env_created": env_p.is_file(),
        "hmac_generated": hmac_generated,
        "rag_seeded_items": inserted,
        "rag_manifest_sha256": manifest_sha,
        "sfx_db_built": sfx_db.is_file(),
        "mcp_config": str(mcp_out),
        "skills_linked": linked,
    }


def run_bootstrap(
    *,
    non_interactive: bool = False,
    check_only: bool = False,
    only_ids: Optional[List[str]] = None,
    manifest_path: Path | None = None,
    profile_out: Path | None = None,
    profile: str = "core",
    fetch_tools: bool = False,
    build_rust: bool = False,
    cargo_clean: bool = False,
    with_nc_styles: bool = False,
    init_brain: bool = False,
) -> Dict[str, Any]:
    """Run hardware detection, optional tool fetch/build, brain init, and doctor probes."""
    root = paths.engine_root()
    mp = Path(manifest_path) if manifest_path else (root / "tools" / "manifest.json")
    p_out = Path(profile_out) if profile_out else (root / "build" / "hardware_profile.json")
    manifest = json.loads(mp.read_text(encoding="utf-8"))

    toolchain_actions = None
    if fetch_tools or build_rust or profile != "core" or with_nc_styles:
        toolchain_actions = _fetch_and_build_profile_tools(
            manifest, root,
            profile=profile, fetch_tools=fetch_tools,
            build_rust=build_rust, cargo_clean=cargo_clean,
            with_nc_styles=with_nc_styles,
        )

    brain_status = init_laptop_brain(root) if init_brain else None

    install_map = {t["id"]: paths.expand_token(t.get("install_cmd", ""), root=root) for t in manifest.get("tools", [])}
    report = doctor.run_doctor(manifest_path=mp, only_ids=only_ids, full=False)

    gpu = report["hardware"]["gpu"]
    vram_free = float(gpu.get("free_mib", 0.0)) if "free_mib" in gpu else 0.0
    ram_gb, has_cuda = _detect_ram_and_cuda()
    hw_profile = classify_hardware_profile(vram_free, ram_gb, has_cuda)
    hw_profile["free_vram_mib"] = vram_free
    hw_profile["ram_gb"] = ram_gb
    hw_profile["free_disk_gb"] = report["hardware"]["free_disk_gb"]
    hw_profile["selected_profile"] = profile

    setup_steps: List[Dict[str, Any]] = []
    missing_required: List[str] = []
    missing_optional: List[str] = []

    for tool in report["tools"]:
        if tool["label"] == "VERIFIED":
            continue
        item = {
            "id": tool["id"],
            "name": tool["name"],
            "status": tool["label"],
            "required_core": tool["required_core"],
            "reason": tool["detail"],
            "install_cmd": install_map.get(tool["id"], ""),
            "fallback": tool["fallback"],
        }
        setup_steps.append(item)
        if tool["required_core"] and tool["label"] == "BROKEN":
            missing_required.append(tool["id"])
        else:
            missing_optional.append(tool["id"])

    if not check_only and not non_interactive and setup_steps:
        print("\nSome tools need attention or use workarounds on this machine:")
        for idx, s in enumerate(setup_steps, 1):
            req = "REQUIRED" if s["required_core"] else "OPTIONAL"
            print(f"  {idx}. [{req} | {s['status']}] {s['name']}: {s['reason']}")
            if s["install_cmd"]:
                print(f"     Install/Fix: {s['install_cmd']}")
            if s["fallback"]:
                print(f"     Fallback:    {s['fallback']}")

    p_out.parent.mkdir(parents=True, exist_ok=True)
    p_out.write_text(json.dumps(hw_profile, indent=2), encoding="utf-8")

    return {
        "ready": bool(report["ready"] and not missing_required),
        "profile": profile,
        "tier": hw_profile["tier"],
        "hardware_profile": hw_profile,
        "toolchain_actions": toolchain_actions,
        "brain": brain_status,
        "checks": report["tools"],
        "setup_steps": setup_steps,
        "missing_required": missing_required,
        "missing_optional": missing_optional,
        "profile_path": str(p_out),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="hybrid_engine bootstrap", description="Verify tools, build profiles & init Agent Brain")
    parser.add_argument("--profile", choices=VALID_PROFILES, default="core", help="Installation profile (core|rust3d|full|offline-audio)")
    parser.add_argument("--fetch-tools", action="store_true", help="Clone pinned 40-char SHA external tool repos for profile")
    parser.add_argument("--build-rust", action="store_true", help="Compile Rust crates using shared CARGO_TARGET_DIR")
    parser.add_argument("--cargo-clean", action="store_true", help="Purge shared CARGO_TARGET_DIR after copying release binaries")
    parser.add_argument("--with-nc-styles", action="store_true", help="Opt-in to non-commercial CC-BY-NC-4.0 Lemo-Opuscar pack")
    parser.add_argument("--init-brain", action="store_true", help="Provision .env HMAC, seed FTS5 story_rag.db, SFX DB & MCP config")
    parser.add_argument("--non-interactive", action="store_true", help="Do not print interactive setup wizard")
    parser.add_argument("--check-only", action="store_true", help="Write hardware profile and exit without prompts")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--only", nargs="*", help="Only inspect specific tool IDs")
    args = parser.parse_args(argv)

    res = run_bootstrap(
        non_interactive=args.non_interactive or args.json,
        check_only=args.check_only,
        only_ids=args.only,
        profile=args.profile,
        fetch_tools=args.fetch_tools,
        build_rust=args.build_rust,
        cargo_clean=args.cargo_clean,
        with_nc_styles=args.with_nc_styles,
        init_brain=args.init_brain,
    )
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        hp = res["hardware_profile"]
        print(f"Bootstrap [{res['profile']}] Tier: {res['tier']} | CUDA={hp['use_cuda']} | VRAM={hp['free_vram_mib']:.0f} MiB | RAM={hp['ram_gb']} GB | Disk={hp['free_disk_gb']} GB")
        print(f"Profile saved: {res['profile_path']}")
        print(f"Missing required: {res['missing_required']} | Notes/Optional: {len(res['missing_optional'])}")
    return 0 if res["ready"] else 1
