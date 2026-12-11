#!/usr/bin/env python3
"""Cross-platform Environment & Tool Manifest Doctor (VERIFIED / PARTIAL / BROKEN)."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from core import paths

REPO_ROOT = paths.engine_root()
DEFAULT_MANIFEST = REPO_ROOT / "tools" / "manifest.json"
VALID_LABELS = ("VERIFIED", "PARTIAL", "BROKEN")


@dataclass
class ToolStatus:
    id: str
    name: str
    tier: int
    required_core: bool
    label: str
    elapsed_sec: float
    detail: str
    fallback: str
    license: str
    cmd: str


def check_hardware(thresholds: Dict[str, Any], root: Path, *, require_gpu: bool = False) -> Dict[str, Any]:
    """Probe GPU VRAM/temp when nvidia-smi exists; cleanly permit CPU fallback otherwise."""
    min_vram = float(thresholds.get("min_free_vram_mib", 2600))
    max_temp = float(thresholds.get("max_gpu_temp_c", 80))
    min_disk = float(thresholds.get("min_free_disk_gb", 15.0))

    probe_root = root if root.exists() else Path.cwd()
    free_gb = round(shutil.disk_usage(probe_root).free / (1024 ** 3), 2)
    disk_ok = free_gb >= min_disk

    gpu_info: Dict[str, Any] = {"ok": False, "mode": "cpu_fallback", "error": "nvidia-smi not found"}
    nv_smi = shutil.which("nvidia-smi")
    if nv_smi:
        try:
            r = subprocess.run(
                [nv_smi, "--query-gpu=name,memory.free,memory.total,temperature.gpu", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=8,
            )
            if r.returncode == 0 and r.stdout.strip():
                parts = [p.strip() for p in r.stdout.strip().splitlines()[0].split(",")]
                name, free_mib, total_mib, temp_c = parts[0], float(parts[1]), float(parts[2]), float(parts[3])
                vram_ok = free_mib >= min_vram and temp_c <= max_temp
                gpu_info = {
                    "ok": vram_ok,
                    "mode": "nvidia_gpu",
                    "name": name,
                    "free_mib": free_mib,
                    "total_mib": total_mib,
                    "temp_c": temp_c,
                }
            else:
                gpu_info["error"] = (r.stderr or r.stdout).strip() or f"rc={r.returncode}"
        except Exception as exc:
            gpu_info["error"] = str(exc)

    if gpu_info.get("mode") == "nvidia_gpu":
        hw_passed = bool(disk_ok and gpu_info.get("ok"))
    else:
        hw_passed = bool(disk_ok and not require_gpu)

    return {
        "passed": hw_passed,
        "free_disk_gb": free_gb,
        "min_disk_gb": min_disk,
        "gpu": gpu_info,
    }


def _expand_cmd(cmd: List[str], root: Path) -> List[str]:
    return [paths.expand_token(str(tok), root=root) for tok in cmd]


def _run_probe(cmd: List[str], cwd: Optional[str], timeout_sec: int, root: Path) -> tuple[int, str, float]:
    t0 = time.perf_counter()
    expanded = _expand_cmd(cmd, root)
    work_dir = Path(paths.expand_token(cwd, root=root)) if cwd else root
    try:
        r = subprocess.run(
            expanded, cwd=str(work_dir), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout_sec,
        )
        msg = (r.stdout.strip() or r.stderr.strip() or f"rc={r.returncode}")
        lines = [line.strip() for line in msg.splitlines() if line.strip()]
        if r.returncode != 0:
            err_idx = next(
                (i for i, ln in enumerate(lines) if ln.startswith(("AssertionError:", "ModuleNotFoundError:", "FileNotFoundError:", "SyntaxError:", "Error:"))),
                None,
            )
            one_line = " | ".join(lines[err_idx:]) if err_idx is not None else " | ".join(lines)
        else:
            one_line = " | ".join(lines)
        return r.returncode, one_line[:220], round(time.perf_counter() - t0, 3)
    except FileNotFoundError as exc:
        return 127, f"FileNotFoundError: {exc.filename or expanded[0]}", round(time.perf_counter() - t0, 3)
    except subprocess.TimeoutExpired:
        return 124, f"Timeout after {timeout_sec}s", round(time.perf_counter() - t0, 3)


def evaluate_tool(entry: Dict[str, Any], root: Path, full: bool = False) -> ToolStatus:
    """Run primary check and optional partial_cmd check, returning strict 3-label status."""
    raw_cmd = entry.get("full_cmd") if (full and entry.get("full_cmd")) else entry["cmd"]
    timeout_sec = int(entry.get("timeout_sec", 15))
    rc, detail, elapsed = _run_probe(raw_cmd, entry.get("cwd"), timeout_sec, root)

    if rc != 0:
        label = "BROKEN"
    elif "partial_cmd" in entry:
        p_rc, p_detail, p_elapsed = _run_probe(entry["partial_cmd"], entry.get("cwd"), timeout_sec, root)
        elapsed = round(elapsed + p_elapsed, 3)
        if p_rc == 0:
            label = "VERIFIED"
        else:
            label = "PARTIAL"
            detail = p_detail.removeprefix("AssertionError:").strip() or p_detail
    else:
        label = "VERIFIED"

    assert label in VALID_LABELS
    return ToolStatus(
        id=entry["id"],
        name=entry["name"],
        tier=int(entry["tier"]),
        required_core=bool(entry.get("required_core", False)),
        label=label,
        elapsed_sec=elapsed,
        detail=detail,
        fallback=entry.get("fallback", ""),
        license=entry.get("license", ""),
        cmd=" ".join(_expand_cmd(raw_cmd, root)),
    )


def run_doctor(
    manifest_path: Path | None = None,
    only_ids: Optional[List[str]] = None,
    full: bool = False,
    require_gpu: bool = False,
) -> Dict[str, Any]:
    """Execute hardware and manifest probes and compute fail-closed readiness."""
    mp = Path(manifest_path) if manifest_path else (paths.engine_root() / "tools" / "manifest.json")
    manifest = json.loads(mp.read_text(encoding="utf-8"))
    root = mp.parent.parent
    hw = check_hardware(manifest.get("hardware_thresholds", {}), root, require_gpu=require_gpu)

    tools_cfg = manifest.get("tools", [])
    if only_ids:
        wanted = set(only_ids)
        tools_cfg = [t for t in tools_cfg if t["id"] in wanted]

    results = [evaluate_tool(entry, root, full=full) for entry in tools_cfg]
    counts = {lbl: sum(1 for r in results if r.label == lbl) for lbl in VALID_LABELS}
    core_ok = all(r.label == "VERIFIED" for r in results if r.required_core)
    ready = bool(hw["passed"] and core_ok)

    return {
        "ready": ready,
        "hardware": hw,
        "counts": counts,
        "tools": [asdict(r) for r in results],
    }


def format_report(report: Dict[str, Any]) -> str:
    hw = report["hardware"]
    gpu = hw["gpu"]
    gpu_str = (
        f"{gpu.get('name', 'GPU')} ({gpu.get('free_mib', 0):.0f}/{gpu.get('total_mib', 0):.0f} MiB, {gpu.get('temp_c', 0):.0f}C)"
        if "free_mib" in gpu
        else f"CPU_FALLBACK ({gpu.get('error', 'no nvidia-smi')})"
    )
    lines = [
        "HYBRID VIDEO ENGINE DOCTOR",
        f"Hardware: {gpu_str} | Disk: {hw['free_disk_gb']} GB free | HW Gate: {'PASS' if hw['passed'] else 'FAIL'}",
        "-" * 108,
        f"{'ID':<22} {'Core':<5} {'Label':<9} {'Time':>6}  {'Detail'}",
        "-" * 108,
    ]
    for t in report["tools"]:
        core_flag = "CORE" if t["required_core"] else "-"
        lines.append(f"{t['id']:<22} {core_flag:<5} {t['label']:<9} {t['elapsed_sec']:>5.2f}s  {t['detail']}")
    lines.append("-" * 108)
    c = report["counts"]
    lines.append(
        f"Summary: VERIFIED={c['VERIFIED']} | PARTIAL={c['PARTIAL']} | BROKEN={c['BROKEN']} | READY={'YES' if report['ready'] else 'NO'}"
    )
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="hybrid_engine doctor", description="Run fail-closed environment & tool probes")
    parser.add_argument("--manifest", type=Path, default=None, help="Override tools/manifest.json path")
    parser.add_argument("--only", nargs="*", help="Only inspect specific tool IDs")
    parser.add_argument("--full", action="store_true", help="Run extended smoke probes")
    parser.add_argument("--strict", action="store_true", help="Fail closed if required core or Turn-1 brain budget fails")
    parser.add_argument("--require-gpu", action="store_true", help="Fail hardware gate when NVIDIA GPU is absent")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    rep = run_doctor(manifest_path=args.manifest, only_ids=args.only, full=args.full, require_gpu=args.require_gpu)
    if args.strict:
        claude_md = paths.engine_root() / "CLAUDE.md"
        est_tokens = len(claude_md.read_text(encoding="utf-8")) // 4 if claude_md.is_file() else 0
        rep["turn1_est_tokens"] = est_tokens
        rep["turn1_budget_ok"] = est_tokens <= 1800
        rep["ready"] = bool(rep["ready"] and rep["turn1_budget_ok"])

    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(format_report(rep))
    return 0 if rep["ready"] else 1
