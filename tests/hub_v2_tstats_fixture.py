"""TS2: a synthetic Team > Stats for the made-up league (Marcus, Tyler, Dana,
Jordan; tests/test_hub_v2.py's teams). No real name anywhere.

season_stats(season, current) -> one season in team_stats.season_stats's
    shape, every stat in team_stats.STATS with a made-up value (a past
    season marks the stats it can't support, with team_stats' own reasons)
add_tstats(p) -> p with v2.tstats as data.tstats_soft makes it (as
    attach_players puts the side file back), by the real
    team_stats_parts.build, and History > Records' "Team seasons" group
"""
from __future__ import annotations

MGRS = ["Marcus", "Tyler", "Dana", "Jordan"]
CUR, PAST = "2026-27", "2025-26"
PLAYERS = {"Marcus": ["Ari Vance", "Bo Tull"], "Tyler": ["Cy Moreno", "Dax Penn"],
           "Dana": ["Eli Strand", "Fin Oakes"], "Jordan": ["Gus Hale", "Hal Ivory"]}


def _rec(w, l, t=0):
    return {"w": w, "l": l, "t": t, "wins": w + 0.5 * t}


def season_stats(season: str, current: bool) -> dict:
    from modules import team_stats as ts
    weeks = [1, 2, 3, 4, 5, 6] if current else list(range(1, 22))
    fin = weeks[:-1] if current else weeks
    values, detail, weekly = {}, {}, {}
    for i, m in enumerate(MGRS):
        k = i + 1
        v = {}
        for s in ts.STATS:
            if s.unit == "record":
                v[s.key] = _rec(3 + (k % 3), 2 - (k % 3) if k % 3 < 3 else 0, 0 if k != 2 else 1)
            elif s.unit in ("rate", "signed"):
                v[s.key] = 0.05 * k + (0.6 if s.unit == "rate" else -0.1)
            elif s.unit in ("wins", "wins_signed"):
                v[s.key] = (k - 2.5) / 3.0
            elif s.unit == "n":
                v[s.key] = 10 * k + 3
            else:
                v[s.key] = 1000.0 + 137.5 * k + (0.25 if s.unit == "pts_signed" else 0.0)
        v["bench_games"], v["blunders"], v["overflow"] = 20 + k, k, 20
        v["luck"] = [0.67, -0.33, 0.33, -0.67][i]
        values[m] = v
        a, b = PLAYERS[m]
        opp = MGRS[(i + 1) % 4]
        detail[m] = {
            "best_week": 1, "worst_week": 2, "lineup_cost_losses": [(2, 12.5 + k, 40.0)] if k % 2 else [],
            "who_it_cost": [{"player": a, "missed": 6, "starts_lost": 5, "points": 180.5 + k, "il_games": 0},
                            {"player": b, "missed": 9, "starts_lost": 0, "points": 0.0, "il_games": 9}],
            "longest_absence": {"player": a, "games": 6, "from": "2026-11-02", "to": "2026-11-14"},
            "positions": {"C": {"points": 900.0, "starts": 30, "points_per_start": 30.0, "share": 0.3},
                          "F": {"points": 1100.0, "starts": 32, "points_per_start": 34.4, "share": 0.36},
                          "G": {"points": 1000.0, "starts": 31, "points_per_start": 32.3, "share": 0.34}},
            "categories": ({"PTS": {"points": 1500.0, "share": 0.5}, "REB": {"points": 900.0, "share": 0.3},
                            "AST": {"points": 600.0, "share": 0.2}} if current else None),
            "by_weekday": {"Mon": 160.0, "Tue": 150.5, "Wed": 170.25, "Thu": 140.0, "Fri": 165.0, "Sat": 120.0,
                           "Sun": 155.75},
            "top_points": [{"player": a, "points": 420.5}, {"player": b, "points": 300.0}],
            "most_starts": [{"player": a, "starts": 20}, {"player": b, "starts": 18}],
            "best_game": {"player": a, "points": 71.5, "date": "2026-11-09"},
            "opponents": [{"week": w, "opp": opp, "score": 1300.0 + 10 * w, "vs_avg": 12.5 - w}
                          for w in fin[:5]],
            "lines": ({"upset_won": (3, 0.31, opp), "upset_lost": None, "comeback": (4, 0.12, "2026-11-13T23:04:00-08:00"),
                       "collapse": (2, 0.81, "2026-10-29T22:10:00-07:00")} if current else None),
            "unvalued_missed": 0}
        weekly[m] = [{"week": w, "points": 1250.0 + 40.0 * ((w + k) % 5), "partial": current and w == weeks[-1],
                      "starts": 40 + (w + k) % 4} for w in weeks]
    support = {}
    for s in ts.STATS:
        support[s.key] = None if (current or s.scope == "all") else (s.why_not or "this season only")
    support["by_category"] = None if current else ts.NO_CATS
    support["drama"] = None if current else ts.NO_WINPROB
    if not current:
        for s in ts.STATS:
            if support[s.key]:
                for m in MGRS:
                    values[m][s.key] = None
    notes = ["points lost: made-up values (the synthetic league)"]
    return {"season": season, "current": current, "managers": list(MGRS), "values": values, "detail": detail,
            "support": support, "notes": notes, "weekly": weekly, "finished_weeks": fin,
            "last_day": None, "weeks_logged": weeks,
            # RK1: the counts by week (they add up to the season's) and the season's last week
            "by_week": {m: {w: {k: values[m][k] / len(weeks) for k in ts.WEEK_COUNTS} for w in weeks} for m in MGRS},
            "last_week": 23, "regular_weeks": len([w for w in fin if w <= 21])}


def title_odds() -> dict:
    v = {"Marcus": 22.1, "Tyler": 51.4, "Dana": 18.0, "Jordan": 8.5}
    from modules.hub_v2.text import chance1                    # Nick 12-16: title odds, one decimal everywhere
    return {m: {"pct": chance1(x), "v": x, "spark": s, "spark_t": [chance1(y) for y in s]}
            for m, x in v.items() for s in [[x - 4, x - 1, x + 2, x - 3, x]]}


def add_tstats(p: dict) -> dict:
    from modules.hub_v2 import team_stats_parts as tp
    A = {PAST: season_stats(PAST, False), CUR: season_stats(CUR, True)}
    rows = (p["v2"].get("players") or {}).get("rows") or []
    roster = tp.roster_today(rows, list(MGRS)) if rows else {"error": "no Players rows"}
    parts = tp.build(A, title_odds(), roster)
    p["v2"]["tstats"] = {"seasons": [CUR, PAST], "current": CUR, "parts": tp.to_payload(parts), "error": None,
                         "seconds": 0.1}
    h = p["v2"].get("league_history")
    if h is not None:
        tp.add_history_group(h["records"], parts["records"])
    return p
