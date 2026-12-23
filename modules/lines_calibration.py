"""
lines_calibration.py -- how the lines have done (BT1 s.2.5: THE GATE before Nick turns bets on).

    report(base) -> dict        every settled published line this season, two views:
                                  closing   the closing line (the newsletter's official line,
                                            priced once after Monday's window closes)
                                  opening   each matchup-week's EARLIEST live line (the nearest
                                            thing to a pre-week forecast the live refreshes keep)
    summary(base) -> dict       the hub's "How the lines have done" card (closing lines): the
                                favorites' record, the spread's and the overs, as counts:
                                the season, and since the current engine's first week
    text(rep) -> str            the report as Markdown (numbers only: no names, no scores)

Reads data/calibration/published_lines.json through calibration_log (the one reader; its settled
lines carry RECORDS.json's finals), and every statistic is backtest_metrics' (brier_score,
brier_skill_score): no second implementation. READ-ONLY.

What it can and can't show: about two matchups a week, so the season's regular weeks give ~30
closing lines. A win rate on n lines has a standard error of about sqrt(p(1-p)/n) (about 9 points at
n = 30), so a bucket of 5-10 lines can't tell a well-calibrated line from one that is 15 points off.
The report says so beside every number.
"""

from __future__ import annotations

from math import sqrt
from typing import Dict, List, Optional, Sequence

BUCKETS = ((50.0, 60.0, "50\u201360%"), (60.0, 75.0, "60\u201375%"), (75.0, 100.01, "75%+"))


# TB1 (12-19): the first week the engine now pricing the lines closed. Weeks 4-6 of 2026-27 were priced by engines task
# 32 replaced on 11-25, and ran 7-9% low: pooled with the weeks since, their overs read as today's. A season not
# here has no "since" row.
ENGINE_SINCE = {"2026-27": 7}


def _season(base) -> str:
    from .data_loader import CURRENT_SEASON
    return CURRENT_SEASON


def lines(base, season: Optional[str] = None) -> Dict[str, List[dict]]:
    """{"closing": [...], "opening": [...]}: the season's settled lines, one per matchup-week each."""
    from . import calibration_log as cl
    season = season or _season(base)
    rows = [r for r in cl.settled(cl.load_log(base)["lines"]) if str(r.get("season")) == season]
    closing = [r for r in rows if r.get("source") == "closing"]
    closing, _ = cl.latest_per_matchup_week(closing)
    live = [(i, r) for i, r in enumerate(rows) if r.get("source") == "live_refresh"]
    first: Dict[tuple, tuple] = {}
    for i, r in live:
        k = (int(r["week"]), r.get("matchup_id"))
        key = cl._as_of_key(r, i)
        if k not in first or key < first[k][0]:
            first[k] = (key, r)
    opening = [v[1] for k, v in sorted(first.items(), key=lambda kv: (kv[0][0], kv[0][1] or ""))]
    return {"closing": closing, "opening": opening}


def _fav(r: dict) -> tuple:
    """(favorite's chance 0-100, did the favorite win (None: a tie), did he cover (None: a push))."""
    wa = float(r["win_prob_a"])
    wa = wa * 100.0 if wa <= 1.0 else wa
    aa, ab = float(r["actual_a"]), float(r["actual_b"])
    a_fav = wa >= 50.0
    p = wa if a_fav else 100.0 - wa
    won = None if aa == ab else ((aa > ab) == a_fav)
    sp = float(r["spread_a"])
    cover_a = round(aa + sp - ab, 2)
    covered = None if cover_a == 0 else ((cover_a > 0) == a_fav)
    return p, won, covered


def view(rows: Sequence[dict]) -> dict:
    """The numbers for one set of lines (counts, rates, Brier)."""
    from .backtest_metrics import brier_score, brier_skill_score
    n = len(rows)
    out = {"n": n}
    if not n:
        return out
    favs = [_fav(r) for r in rows]
    decided = [(p, w) for p, w, _c in favs if w is not None]
    out["favorites"] = {"won": sum(1 for _p, w in decided if w), "of": len(decided), "ties": n - len(decided)}
    out["buckets"] = []
    for lo, hi, label in BUCKETS:
        b = [(p, w) for p, w in decided if lo <= p < hi]
        if b:
            out["buckets"].append({"label": label, "n": len(b), "predicted": round(sum(p for p, _w in b) / len(b), 1),
                                   "actual": round(100.0 * sum(1 for _p, w in b if w) / len(b), 1)})
        else:
            out["buckets"].append({"label": label, "n": 0, "predicted": None, "actual": None})
    probs = [p / 100.0 for p, _w in decided]
    outs = [1 if w else 0 for _p, w in decided]
    if probs:
        out["brier"] = round(brier_score(probs, outs), 4)
        out["brier_coin"] = 0.25
        out["skill_vs_coin"] = round(brier_skill_score(probs, outs, 0.25), 3)
        rate = sum(outs) / len(outs)
        out["se_points"] = round(100.0 * sqrt(max(rate * (1 - rate), 0.0625) / len(outs)), 1)
    cov = [c for _p, _w, c in favs]
    out["spread"] = {"covered": sum(1 for c in cov if c is True), "not": sum(1 for c in cov if c is False),
                     "push": sum(1 for c in cov if c is None)}
    over = under = push = 0
    for r in rows:
        t = round(float(r["actual_a"]) + float(r["actual_b"]), 2)
        ln = float(r["total"])
        if t > ln:
            over += 1
        elif t < ln:
            under += 1
        else:
            push += 1
    out["total"] = {"over": over, "under": under, "push": push}
    out["engines"] = len({str(r.get("engine_commit")) for r in rows})
    return out


def report(base, season: Optional[str] = None) -> dict:
    ls = lines(base, season)
    rep = {"season": season or _season(base), "closing": view(ls["closing"]), "opening": view(ls["opening"])}
    c, o = rep["closing"], rep["opening"]
    if c.get("brier") is not None and o.get("brier") is not None:
        rep["closing_vs_opening"] = round(o["brier"] - c["brier"], 4)
    return rep


def _counts(rows: Sequence[dict]) -> dict:
    """One row of the hub's card: {"n", "fav": "10 of 14", "cover": "8 of 14", "over": "9 of 14"}. "of" leaves out
    ties and pushes; {"n": 0} with no line."""
    v = view(rows)
    if not v["n"]:
        return {"n": 0}
    f, s, t = v["favorites"], v["spread"], v["total"]
    return {"n": v["n"], "fav": f"{f['won']} of {f['of']}", "cover": f"{s['covered']} of {s['covered'] + s['not']}",
            "over": f"{t['over']} of {t['over'] + t['under']}"}


def summary(base, season: Optional[str] = None) -> dict:
    """The hub card's numbers (closing lines): the season's counts (_counts), and "since": the same counts from the
    current engine's first week (ENGINE_SINCE) with its "week", or None when the season has none on file or no line
    since has settled."""
    season = season or _season(base)
    rows = lines(base, season)["closing"]
    out = _counts(rows)
    if not out["n"]:
        return out
    wk = ENGINE_SINCE.get(season)
    since = {"n": 0} if wk is None else _counts([r for r in rows if int(r["week"]) >= wk])
    out["since"] = dict(since, week=wk) if since["n"] else None
    return out


def text(rep: dict) -> str:
    """The report as Markdown: counts, rates and Brier scores only."""
    o = [f"# How the lines have done, {rep['season']} (BT1 calibration report)", "",
         "Every settled line this season, from data/calibration/published_lines.json (settled on RECORDS.json). "
         "Numbers only: no names, no scores.", ""]
    for key, title in (("closing", "Closing lines (the newsletter's official line)"),
                       ("opening", "Week-opening lines (each matchup-week's earliest live line)")):
        v = rep[key]
        o += [f"## {title}", "", f"- Lines: **{v['n']}**" + (f" (from {v['engines']} engine versions)" if v.get("n") else "")]
        if not v.get("n"):
            o += ["- Nothing settled yet.", ""]
            continue
        f = v["favorites"]
        o.append(f"- Favorites won **{f['won']} of {f['of']}**" + (f" ({f['ties']} tie)" if f["ties"] else ""))
        o += ["", "| Favorite's chance | Lines | Predicted (mean) | Won |", "|---|---|---|---|"]
        for b in v["buckets"]:
            o.append(f"| {b['label']} | {b['n']} | {'' if b['predicted'] is None else str(b['predicted']) + '%'} | "
                     f"{'' if b['actual'] is None else str(b['actual']) + '%'} |")
        o.append("")
        if v.get("brier") is not None:
            o.append(f"- Brier score **{v['brier']}** (a coin flip scores 0.25; lower is better); skill vs the coin "
                     f"**{v['skill_vs_coin']:+}** (0 = no better than 50/50).")
            o.append(f"- A win rate on {f['of']} lines has a standard error of about **{v['se_points']} points**.")
        s, t = v["spread"], v["total"]
        o.append(f"- Spread: the favorite covered **{s['covered']}**, didn't **{s['not']}**, push {s['push']}.")
        o.append(f"- Total: over **{t['over']}**, under **{t['under']}**, push {t['push']}.")
        o.append("")
    if "closing_vs_opening" in rep:
        o.append(f"Closing vs opening: the closing line's Brier is {rep['closing_vs_opening']:+} better than the "
                 "week-opening line's (positive: the closing line was sharper; it knows Monday's moves and tags).")
        o.append("")
    o += ["## What this can and can't show", "",
          "- Two matchups a week: about 30 closing lines by the regular season's end. With so few, a bucket's "
          "win rate is noisy (5-10 lines can't tell a calibrated line from one 15 points off). The favorites' "
          "record and the Brier score against a coin flip are the readable signals now.",
          "- Lines from different engine versions are pooled here (the engine changes most weeks); "
          "calibration_log.curve keeps them apart for the engine's own back-test.",
          "- Past seasons: no replay through the current engine. The inputs a past week's line needs "
          "(the tags, rosters and projections as they stood) aren't kept for 2025-26 and earlier; only "
          "2025-26's 12 published lines exist (data/backtest/, a different engine).", ""]
    return "\n".join(o)
