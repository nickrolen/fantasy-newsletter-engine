#!/usr/bin/env python3
"""
scout.py -- a manager's situation, before talking to him (G1;
modules/gm_scout.py says where each number comes from). READ-ONLY.

    python scripts\\scout.py Hayden
    python scripts\\scout.py Garrett --json out.json

Prints the short text (the same text a "Scout:" issue's comment carries);
--json FILE also writes the full result.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="A manager's situation (read-only).")
    ap.add_argument("manager")
    ap.add_argument("--json", default=None, help="also write the full result here")
    ap.add_argument("--base-path", default=str(ROOT))
    a = ap.parse_args(argv)
    from modules import gm_scout
    try:
        res = gm_scout.scout_live(a.base_path, a.manager)
    except ValueError as e:
        print(f"REFUSED: {e}")
        return 1
    print(gm_scout.summary_text(res))
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1, default=str, ensure_ascii=False), encoding="utf-8")
        print(f"\nWrote {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
