#!/usr/bin/env python3
"""
calibration_level.py -- is the team total at the right level, engine by engine?

A REPORT ONLY (S2, 11-27; T1 raised it): it reads the calibration log
(data/calibration/published_lines.json) and prints, for each engine version
and source (the closing line, the weekly build, the live refresh), the settled
team-weeks' actual points against the line's projected total: the mean, its
standard error and the count. It writes nothing and changes no price.

Two parts, never mixed (modules/calibration_log.level):
  full   lines priced before the team had banked a point: the whole week
  rest   lines priced after: what was still to come (actual - banked against
         projected - banked)
POSITIVE = the engine projected too low.

USAGE
    python scripts/calibration_level.py
    python scripts/calibration_level.py --pool-from 2026-11-25
    python scripts/calibration_level.py --json

--pool-from DAY also pools every engine's lines priced before DAY and on or
after it (league clock), per source: for "before and after task 32" while each
engine has only a few team-weeks. It pools engine versions and says so.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The calibration log's level, by engine version and source "
                                             "(a report; writes nothing).")
    ap.add_argument("--pool-from", metavar="YYYY-MM-DD",
                    help="also pool every engine's lines priced before this day and from it, per source")
    ap.add_argument("--json", action="store_true", help="the result as JSON instead of the table")
    a = ap.parse_args(argv)
    from modules import calibration_log as cal
    result = cal.level(ROOT, pool_from=a.pool_from)
    if a.json:
        print(json.dumps(result, indent=1))
    else:
        for line in cal.format_level(result):
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
