#!/usr/bin/env python3
"""
score_injury_file.py -- IJ2: how the injury file's return dates have done against the real returns (modules/injury_score).

    python scripts\\score_injury_file.py            READ ONLY: the score as of today, printed
    python scripts\\score_injury_file.py --history   READ ONLY: how long injuries have lasted, by body part and type
                                                     (modules/injury_history), and what the reports cover

The monthly record (output/injury_score.json) is written by the nightly's injury step, never from here. Exit 0.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-path", default=str(ROOT))
    ap.add_argument("--history", action="store_true", help="how long injuries have lasted, by body part and type")
    a = ap.parse_args(argv)
    if a.history:
        from modules import injury_history
        print("\n".join(injury_history.report(injury_history.load(a.base_path))))
        return 0
    from modules import injury_score
    from modules.league_clock import league_now
    print("\n".join(injury_score.render(injury_score.of_state(a.base_path, league_now().date()))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
