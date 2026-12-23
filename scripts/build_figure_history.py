#!/usr/bin/env python3
"""
build_figure_history.py -- the newsletter figures' "top 5% ever" (NL1B s.2).

    python scripts\\build_figure_history.py            write data\\historical\\FIGURE_HISTORY.json
    python scripts\\build_figure_history.py --check    build and compare, write nothing

Reads past seasons only (data/historical/HISTORICAL_PLAYERLOG.json,
all_matchups.json, NBA_SEASONS.json), by modules/nl_history. The file holds
counts and thresholds, no league result, and is committed. Run it again after
a season rolls into history, or when a figure's measure changes (a changed
trigger needs no rebuild). About a minute.

It also prints how often each measure reached today's trigger in the past, so
a trigger that would fire every week, or never, shows.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# the config key each measure's trigger is (nl_figures.KEYS)
TRIGGER = {("game_flow", "lead_changes"): "lead_changes_min", ("game_flow", "winner_max_deficit"): "comeback_min",
           ("daily_margins", "loser_day_share"): "loser_day_share_min",
           ("starts_vs_rate", "starts_gap"): "starts_gap_min",
           ("injury_cost", "points_lost_to_margin"): "cost_to_margin_min",
           ("one_swap", "gain_to_margin"): "gain_to_margin_min", ("potw_nights", "best_night"): "night_min",
           ("standout_day", "above_pct"): "above_min_pct", ("luck", "rank_gap"): "rank_gap_min",
           ("position_mix", "share_pct"): "share_min_pct"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="build and compare with the file; write nothing")
    a = ap.parse_args(argv)
    from modules import nl_figures as nf, nl_history as nh
    t0 = time.time()
    got = nh.values(ROOT, echo=print)
    blob = nh.build(ROOT, got)
    lib = nf.config()["library"]
    print(f"{'figure':16s}{'measure':24s}{'weeks':>7s}{'top 5% from':>13s}{'share':>8s}{'at trigger':>12s}")
    for (f, n), vs in got[0].items():
        e = blob["measures"][f][n]
        trig = lib[f][TRIGGER[(f, n)]] if (f, n) in TRIGGER else 1.0
        at = sum(1 for v in vs if v >= trig - 1e-9) / len(vs)
        print(f"{f:16s}{n:24s}{e['n']:7d}{'none' if e['top5'] is None else format(e['top5'], '.1f'):>13s}"
              f"{'' if e['share'] is None else format(100 * e['share'], '.1f') + '%':>8s}{100 * at:11.1f}%")
    print(f"{len(got[1]['seasons'])} seasons; {got[1]['left_out']} matchup-weeks left out of the day-by-day measures "
          f"(their days are more than {nh.DAYS_OFF_MAX:.0f} points off the score). {time.time() - t0:.0f} s.")
    text = json.dumps(blob, indent=1, ensure_ascii=False) + "\n"
    p = ROOT / nh.FILE
    if a.check:
        same = p.is_file() and json.loads(p.read_text(encoding="utf-8")) == blob
        print("SAME as the committed file." if same else f"DIFFERENT from {nh.FILE.as_posix()} (nothing written).")
        return 0 if same else 1
    p.write_bytes(text.encode("utf-8"))
    print(f"Wrote {nh.FILE.as_posix()}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
