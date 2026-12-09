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
weighting as it ran: its "top").

THE TITLE TERM, per row (DS1, 12-09; V4 decision 6):
  lbar        the engine's own later term, dT_later / lbar (advice_v2.
              Weighting.score's, either sign): a row written from DS1 on keeps
              the manager's stake scale "lbar" beside dT_later (0 when nothing
              is at stake: the term is then 0, as in the engine).
  title_odds  a row from before DS1 has no lbar: the shown "title_odds" (the
              change in the top prize's odds Advice showed) stands in.
Both moves of an event come from one history row, so they use the same term.
The report counts the rows on each term, and --rows names it per row.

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


def term_source(r: dict) -> str:
    """"lbar" when the row keeps the engine's stake scale (DS1 on), else
    "title_odds" (a row from before DS1, or a fixture without it)."""
    return "lbar" if r.get("lbar") is not None else "title_odds"


def title_term(r: dict):
    """(the row's title term, its source) -- the module docstring. None when
    the row lacks the number its source needs."""
    if term_source(r) == "lbar":
        lb, dt = float(r["lbar"]), r.get("dT_later")
        if dt is None:
            return None, "lbar"
        return (float(dt) / lb if lb else 0.0), "lbar"
    t = r.get("title_odds")
    return (None if t is None else float(t)), "title_odds"


def score(r: dict, lam: float):
    """Win-chance change over the two weeks + lam x the title term; None
    when the row lacks a number the score needs."""
    dwp = r.get("dwp") or []
    if len(dwp) < 2 or any(x is None for x in dwp[:2]):
        return None
    t, _src = title_term(r)
    if lam and t is None:
        return None
    return float(dwp[0]) + float(dwp[1]) + (lam * t if lam else 0.0)


def report(rows: list) -> dict:
    """{"events": n, "advice": points, "by_lambda": {lam: {"points", "differs", "skipped"}}}."""
    ev = events(rows)
    out = {"events": len(ev), "advice": round(sum(t["real"] for _k, t, _b in ev), 2), "by_lambda": {},
           # DS1: the rows of the events on each title term (lbar, or the shown title odds)
           "terms": {src: sum(term_source(r) == src for _k, t, b in ev for r in (t, b))
                     for src in ("lbar", "title_odds")}}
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
        print(f"Title term: the engine's dT_later / lbar on {rep['terms']['lbar']} row(s); the shown title odds "
              f"on {rep['terms']['title_odds']} (rows from before lbar was kept).")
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
                  f"dwp {r['dwp']}, title term {title_term(r)[0]} ({term_source(r)}), {r['status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
