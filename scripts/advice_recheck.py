#!/usr/bin/env python3
"""
advice_recheck.py -- V4 s.5: the title-weighting re-check (ADVICE_V2_DESIGN
decision 1: "re-check live from the scorecard ... If a small positive weight
would have done better on real projections, loosen it"). REPORT ONLY: it
changes nothing in Advice's ranking and writes no file.

    python scripts\\advice_recheck.py              the report
    python scripts\\advice_recheck.py --rows       also every finished pick's row

Over every finished, scored pick event (a manager's Monday or chat pick of a
week whose top AND backup were both scored on a finished horizon: the two
moves Advice ranked first and second, each with its realized points from
modules/advice_scorecard, the one definition), it ranks the two under

    score(lambda) = win-chance change, week 1 + week 2 + lambda x title term

for lambda in 0, 0.1, 0.25, 0.5 (a small POSITIVE weight: the title term
counted either sign), and prints, for each, the realized points of the move
it would have put first, summed, beside Advice's own order (the veto
weighting as it ran: its "top"). The title term is the history row's
"title_odds" (the change in the top prize's odds Advice showed): the row
does not keep the per-manager stake scale (lbar) the engine's own score
divides the later term by, so this is the shown number, not the engine's
internal term (V4 result: store lbar to re-check the exact term).

Read-only: hash_state.py --compare before and after shows nothing changed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

LAMBDAS = (0.0, 0.1, 0.25, 0.5)


def events(rows: list) -> list:
    """[(key, top row, backup row)] where both are finished and scored."""
    by = {}
    for r in rows:
        by.setdefault((r["week"], r["kind"], r["manager"]), {})[r["role"]] = r
    return [(k, v["top"], v["backup"]) for k, v in sorted(by.items()) if "top" in v and "backup" in v]


def score(r: dict, lam: float):
    """Win-chance change over the two weeks + lam x the title term; None
    when the row lacks a number the score needs."""
    dwp = r.get("dwp") or []
    if len(dwp) < 2 or any(x is None for x in dwp[:2]):
        return None
    t = r.get("title_odds")
    if lam and t is None:
        return None
    return float(dwp[0]) + float(dwp[1]) + (lam * float(t) if lam else 0.0)


def report(rows: list) -> dict:
    """{"events": n, "advice": points, "by_lambda": {lam: {"points", "differs", "skipped"}}}."""
    ev = events(rows)
    out = {"events": len(ev), "advice": round(sum(t["real"] for _k, t, _b in ev), 2), "by_lambda": {}}
    for lam in LAMBDAS:
        pts, differs, skipped = 0.0, 0, 0
        for _k, t, b in ev:
            st, sb = score(t, lam), score(b, lam)
            if st is None or sb is None:
                skipped += 1
                continue
            first = t if st >= sb else b
            differs += int(first is b)
            pts += first["real"]
        out["by_lambda"][lam] = {"points": round(pts, 2), "differs": differs, "skipped": skipped}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The title-weighting re-check (report only; writes nothing).")
    ap.add_argument("--rows", action="store_true", help="also print every finished pick's row")
    a = ap.parse_args(argv)
    from modules import advice_scorecard as sc
    card = sc.compute(ROOT)
    rows = sc.recheck_rows(card)
    rep = report(rows)
    print(f"Advice re-check (report only). Logged through {card.last_day}; weeks with picks: "
          f"{card.weeks_covered}.")
    print(f"Finished, scored picks: {len(rows)}; events with top and backup both scored: {rep['events']}.")
    if rep["events"] == 0:
        print("Nothing to compare yet: no week has a finished horizon with both moves scored.")
    else:
        print(f"Advice's own order (the veto, as it ran): {rep['advice']:+.1f} real points from its first move.")
        for lam, x in rep["by_lambda"].items():
            print(f"  lambda {lam:<4}: {x['points']:+.1f} real points; puts the backup first in {x['differs']} "
                  f"of {rep['events']}" + (f" ({x['skipped']} skipped: a number missing)" if x["skipped"] else ""))
        if rep["events"] < 20:
            print(f"Only {rep['events']} event{'s' if rep['events'] != 1 else ''}: too few to change a "
                  "weighting on.")
    if a.rows:
        for r in rows:
            print(f"  wk {r['week']} {r['kind']:<6} {r['manager']:<8} {r['role']:<6} +{r['add']} -{r['drop']}: "
                  f"real {r['real']:+.1f}, pred pts {sum(x for x in r['dpts'] if x is not None):+.1f}, "
                  f"dwp {r['dwp']}, title {r['title_odds']}, {r['status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
