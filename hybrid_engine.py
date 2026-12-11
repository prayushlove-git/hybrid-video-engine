#!/usr/bin/env python3
"""Minimal CLI dispatcher for Hybrid Video Engine (`python -m hybrid_engine <cmd>`)."""
from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print("Usage: python -m hybrid_engine <bootstrap|doctor|tune|preview|build|check> [options]")
        return 0
    cmd, rest = args[0], args[1:]
    if cmd == "bootstrap":
        import bootstrap
        return bootstrap.main(rest)
    if cmd == "doctor":
        from core import doctor
        return doctor.main(rest)
    if cmd == "tune":
        from core import adaptive_tuner
        return adaptive_tuner.main(rest)
    if cmd == "preview":
        from core import chunk_pipeline
        return chunk_pipeline.main(rest, force_proxy=True)
    if cmd == "build":
        from core import chunk_pipeline
        return chunk_pipeline.main(rest)
    if cmd == "check":
        from core import self_check
        return self_check.main(rest)
    print(f"Unknown subcommand: {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
