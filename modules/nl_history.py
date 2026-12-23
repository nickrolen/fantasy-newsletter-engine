"""
nl_history.py -- what "extreme" means for the newsletter's figures (NL1B s.2,
claude/HANDOFF_NL1B_EIGHT_FIGURES_2026-12-22.md).

A figure that ran in the last issue runs again only when its week was extreme.
Nick's mock said "top 5% ever". This is that number, for every measure past
seasons can give, computed once and committed:

    python scripts\\build_figure_history.py        writes data/historical/FIGURE_HISTORY.json

    load(path=None) -> dict          the file, checked (missing or malformed RAISES)
    top5(values) -> (value, share)   the lowest value at or above which at most
                                     5% of `values` lie; (None, None) when even
                                     the highest value is more common than that
    build(root) -> dict              every measure over every past season

THE FILE HOLDS ONLY AGGREGATES: per measure, how many past weeks were counted
and the value the top 5% starts at. No manager, team, player, week or score.

WHAT HAS HISTORY (2017-18 on; modules/team_stats' past rows and matchups, by
the same functions nl_figures uses on this season):
    matchup-weeks  game_flow (lead changes; the winner's deepest deficit),
                   daily_margins (the loser's share of days won),
                   starts_vs_rate (the starts gap),
                   injury_cost (the loser's points lost / the margin),
                   bench_points and one_swap (the loser's gain / the margin)
    team-weeks     potw_nights (a team's best started night of the week),
                   position_mix (a team's largest share from one position)
    league-weeks   standout_day (the best weekday over the others),
                   luck (the largest gap between record and points rank, after
                   each regular-season week)
WHAT HAS NONE, and keeps "double the trigger" (repeat_if_strength):
    win_pct_path, title_odds_path   no odds were priced before this season
    potw_nights' streak             Player of the Week history starts in 2025-26
    record_falls                    a count of records, not a weekly measure
    next_week_games, trade_fit      no past projections or start-of-week rosters
    waiver_pickups                  no past add dates

A past 0.0 game and a missed game are the same row before 2026-27
(team_stats, SOURCES), so a past start that scored exactly 0.0 counts as missed.
Yahoo's later stat corrections moved many past scores a few points off the
logged days. That can't be drawn, but it doesn't change how rare a week was: a
matchup-week counts in the day-by-day measures when both teams' days are within
DAYS_OFF_MAX points of their scores and name the same winner; the rest are left
out (counted in "left_out").
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
FILE = Path("data") / "historical" / "FIGURE_HISTORY.json"
VERSION = 1
TOP_SHARE = 0.05
DAYS_OFF_MAX = 5.0
MEASURES = {
    "game_flow": ("lead_changes", "winner_max_deficit"),
    "daily_margins": ("loser_day_share",),
    "starts_vs_rate": ("starts_gap",),
    "injury_cost": ("points_lost_to_margin",),
    "bench_points": ("gain_to_margin",),
    "one_swap": ("gain_to_margin",),
    "potw_nights": ("best_night",),
    "standout_day": ("above_pct",),
    "luck": ("rank_gap",),
    "position_mix": ("share_pct",),
}
NO_HISTORY = {
    "win_pct_path": "no win chance was priced before 2026-27",
    "title_odds_path": "no title odds were priced before 2026-27",
    "record_falls": "a count of records, not a weekly measure",
    "next_week_games": "no past projections or start-of-week rosters",
    "waiver_pickups": "no past add dates",
    "trade_fit": "no past projections or start-of-week rosters",
}


class FigureHistoryError(ValueError):
    """data/historical/FIGURE_HISTORY.json is missing or not what this module writes."""


def load(path=None) -> dict:
    p = Path(path) if path is not None else ROOT / FILE
    if not p.is_file():
        raise FigureHistoryError(f"{FILE.as_posix()} is missing: run python scripts\\build_figure_history.py")
    return check(json.loads(p.read_text(encoding="utf-8")))


def check(blob: dict) -> dict:
    if not isinstance(blob, dict) or blob.get("version") != VERSION or not isinstance(blob.get("measures"), dict):
        raise FigureHistoryError(f"{FILE.as_posix()} is not version {VERSION} of the figure history")
    if set(blob["measures"]) != set(MEASURES):
        raise FigureHistoryError(f"{FILE.as_posix()} has {sorted(blob['measures'])}, not {sorted(MEASURES)}")
    for fid, names in MEASURES.items():
        got = blob["measures"][fid]
        if set(got) != set(names):
            raise FigureHistoryError(f"{FILE.as_posix()} {fid} has {sorted(got)}, not {sorted(names)}")
        for n in names:
            e = got[n]
            if not isinstance(e.get("n"), int) or e["n"] < 1 or "top5" not in e \
                    or not (e["top5"] is None or isinstance(e["top5"], (int, float))):
                raise FigureHistoryError(f"{FILE.as_posix()} {fid}.{n} needs n and top5, not {e!r}")
    return blob


def top5(values: list) -> tuple:
    vs = sorted(values, reverse=True)
    n, best = len(vs), (None, None)
    for i, v in enumerate(vs):
        if i + 1 < n and vs[i + 1] == v:
            continue
        if (i + 1) / n > TOP_SHARE + 1e-12:
            break
        best = (v, (i + 1) / n)
    return best


def season_values(S) -> dict:
    """{(figure, measure): [values]} and "left_out" of one team_stats.Season
    (values on), regular season and playoffs alike; luck after each
    regular-season week."""
    from . import nl_figures as nf, team_stats as ts, what_if_analyzer as wi
    from .data_loader import Record, classify_position_group, week_outcome
    out = {(f, n): [] for f, ns in MEASURES.items() for n in ns}
    left_out = 0
    C = ts.counts(S, starts_lost=True, swaps=True)
    by_week = {}
    for r in S.rows:
        by_week.setdefault(r.week, []).append(r)
    recs, total = {}, {}
    for wk in sorted(S.weeks):
        W = S.weeks[wk]
        if not W.finished:
            continue
        rows = by_week.get(wk) or []
        a0, b0 = date.fromisoformat(W.start), date.fromisoformat(W.end)
        days = [(a0 + timedelta(i)).isoformat() for i in range((b0 - a0).days + 1)]
        daily, groups, night = {}, {}, {}
        for r in rows:
            if r.starter and r.appeared:
                x = daily.setdefault(r.manager, {})
                x[r.date] = x.get(r.date, 0.0) + r.fp
                g = groups.setdefault(r.manager, {k: 0.0 for k in nf.GROUPS})
                g[classify_position_group(r.pos_str)] += r.fp
                night[r.manager] = max(night.get(r.manager, r.fp), r.fp)
        out[("potw_nights", "best_night")] += list(night.values())
        out[("position_mix", "share_pct")] += [max(nf.shares(g).values()) for g in groups.values()
                                               if sum(g.values()) > 0]
        top = nf.standout(nf.by_weekday(rows), nf.config()["library"]["standout_day"]["starts_min"])
        if top is not None:
            out[("standout_day", "above_pct")].append(100 * top["above"])
        for a, b in W.pairs:
            sa, sb = W.scores[a], W.scores[b]
            res = week_outcome(sa, sb)
            if W.regular:
                for m, s, mine in ((a, sa, "a"), (b, sb, "b")):
                    recs[m] = recs.get(m, Record()).add("tie" if res == "tie" else "win" if res == mine else "loss")
                    total[m] = total.get(m, 0.0) + s
            if res == "tie":
                continue
            w, lo = (a, b) if sa > sb else (b, a)
            sw, sl = max(sa, sb), min(sa, sb)
            margin = sw - sl
            dw = [daily.get(w, {}).get(d, 0.0) for d in days]
            dl = [daily.get(lo, {}).get(d, 0.0) for d in days]
            if max(abs(sum(dw) - sw), abs(sum(dl) - sl)) > DAYS_OFF_MAX or sum(dw) <= sum(dl):
                left_out += 1
            else:
                cw = [sum(dw[:i + 1]) for i in range(len(dw))]
                cl = [sum(dl[:i + 1]) for i in range(len(dl))]
                out[("game_flow", "lead_changes")].append(nf.lead_changes(cw, cl))
                out[("game_flow", "winner_max_deficit")].append(nf.winner_deficit(cw, cl))
                lw, played = nf.loser_days(dl, dw)
                out[("daily_margins", "loser_day_share")].append(lw / played)
            x, y = C[lo]["weeks"][wk], C[w]["weeks"][wk]
            out[("starts_vs_rate", "starts_gap")].append(abs(x.starts - y.starts))
            out[("injury_cost", "points_lost_to_margin")].append(x.points_lost / margin)
            out[("bench_points", "gain_to_margin")].append(x.potential_gain / margin)
            byd = {}
            for r in rows:
                if r.manager == lo:
                    byd.setdefault(r.date, []).append(r)
            out[("one_swap", "gain_to_margin")].append(max([wi.best_swap_gain(v) for v in byd.values()] or [0])
                                                      / margin)
        if W.regular and recs:
            by_rec = nf.rank_spans({m: float(r.win_pct) for m, r in recs.items()})
            by_pts = nf.rank_spans(total)
            out[("luck", "rank_gap")].append(max(nf.rank_gap(by_rec[m], by_pts[m]) for m in recs))
    out["left_out"] = left_out
    return out


def values(root=ROOT, echo=lambda *_a: None) -> tuple:
    """({(figure, measure): [every past value]}, {"seasons", "left_out"})."""
    from . import team_stats as ts
    from .data_loader import CURRENT_SEASON
    al = {(f, n): [] for f, ns in MEASURES.items() for n in ns}
    seasons, left = [], 0
    for s in ts.past_seasons(root):
        if s == CURRENT_SEASON:
            continue
        got = season_values(ts.load_season(s, root))
        left += got.pop("left_out")
        for k, v in got.items():
            al[k] += v
        seasons.append(s)
        echo(f"  {s} done")
    return al, {"seasons": seasons, "left_out": left}


def build(root=ROOT, got: Optional[tuple] = None) -> dict:
    al, meta = got if got is not None else values(root)
    ms = {}
    for (f, n), vs in al.items():
        v, share = top5(vs)
        ms.setdefault(f, {})[n] = {"n": len(vs), "top5": None if v is None else round(float(v), 4),
                                   "share": None if share is None else round(share, 4)}
    return check({"version": VERSION,
                  "_comment": "NL1B: the value the top 5% of every past team-week or matchup-week starts at, per "
                              "measure (modules/nl_history; written by scripts/build_figure_history.py). A figure "
                              "that ran in the last issue runs again only at or above it. Aggregates only.",
                  "seasons": [meta["seasons"][0], meta["seasons"][-1]], "left_out": meta["left_out"],
                  "measures": ms})
