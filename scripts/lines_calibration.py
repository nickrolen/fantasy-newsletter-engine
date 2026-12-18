#!/usr/bin/env python3
"""
lines_calibration.py -- the lines' calibration report (modules/lines_calibration.py; BT1 s.2.5, the
gate before bets go on). READ-ONLY; numbers only (no names, no scores).

    python scripts\\lines_calibration.py                         print it
    python scripts\\lines_calibration.py --out _to_delete\\bt1\\LINES_CALIBRATION.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="How the lines have done (the calibration report).")
    ap.add_argument("--out", default=None, help="write the Markdown here")
    ap.add_argument("--season", default=None, help="a season key like 2026-27 (default: this season)")
    ap.add_argument("--base-path", default=str(ROOT))
    a = ap.parse_args(argv)
    from modules import lines_calibration as lc
    t = lc.text(lc.report(a.base_path, a.season))
    if a.out:
        p = Path(a.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(t, encoding="utf-8", newline="\n")
        print(f"written: {p}")
    else:
        print(t)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
