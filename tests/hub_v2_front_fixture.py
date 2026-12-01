"""FO1: a synthetic Front office for the made-up league (Marcus, Tyler, Dana,
Jordan; tests/test_hub_v2.py's teams). No real name anywhere.

inputs(p) -> front_office.compose()'s inputs: the payload's own keys where
    the Front office reads the payload (the standings, History's head to
    head, Market > Advice, Team > Stats, the roster blocks, the power rows),
    made-up engine numbers for the rest (odds, stakes, the grid, trades)
add_front(p) -> p with v2.front as data.front_soft makes it
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

MGRS = ["Marcus", "Tyler", "Dana", "Jordan"]
SEASON = "2026-27"
WEEK = 7
TODAY = date(2026, 12, 2)
# each week's opponents (a 4-team rotation, weeks 7..15)
ROT = [{"Marcus": "Tyler", "Tyler": "Marcus", "Dana": "Jordan", "Jordan": "Dana"},
       {"Marcus": "Dana", "Dana": "Marcus", "Tyler": "Jordan", "Jordan": "Tyler"},
       {"Marcus": "Jordan", "Jordan": "Marcus", "Tyler": "Dana", "Dana": "Tyler"}]


def opponents(weeks) -> dict:
    return {m: {w: ROT[(w - WEEK) % 3][m] for w in weeks} for m in MGRS}


def stakes(lev: dict = None) -> dict:
    """{m: {w: {"lev", "win"}}}: Marcus's three weeks against Tyler (7, 10,
    13) worth more than twice any other; week 15 null (left out)."""
    out = {}
    for i, m in enumerate(MGRS):
        out[m] = {}
        for w in range(WEEK, 16):
            opp = ROT[(w - WEEK) % 3][m]
            base = 0.21 if {m, opp} == {"Marcus", "Tyler"} else 0.08
            out[m][w] = {"lev": None if w == 15 else round(base + 0.002 * (w % 3) + 0.001 * i, 4),
                         "win": 0.35 + 0.05 * ((w + i) % 6)}
    if lev is not None:
        for m, ws in lev.items():
            for w, v in ws.items():
                out[m][w]["lev"] = v
    return out


def odds(i: int) -> dict:
    t = [40.0, 32.0, 16.0, 12.0][i]
    by_week = [{"as_of": f"2026-11-{2 + 7 * k:02d}T01:00:00-08:00", "week": 2 + k,
                "title": t + 6 - k, "playoff": 30.0 + k, "cup": 25.0 - k} for k in range(6)]
    return {"run_id": "r1", "as_of": "2026-12-02T00:05:00-08:00", "record": "5-3", "title": t,
            "playoff": [41.5, 30.25, 18.0, 10.25][i], "cup": [30.0, 28.0, 22.0, 20.0][i],
            "change": {"title": [-5.5, 2.0, 0.0, None][i], "playoff": [1.2, -1.9, 0.0, None][i],
                       "cup": [0.3, 0.0, -2.2, None][i]},
            "by_week": by_week, "trend": by_week, "units": "percent"}


def grid(i: int) -> list:
    return [{"week": WEEK + k, "days": 7, "nba_days": 7, "games": [50 + k, 52 + k], "starts": [40 + i + k, 41 + i + k],
             "idle": [0, 0], "empty": [2, 3], "pts": [1500.0, 1600.0], "light_days": k + 1, "over_days": 2 - k % 2,
             "light": [], "over": [], "empty_days": [],
             "empty_seats": ({"G": 2, "C": 1} if k == 0 else {"F": 3} if k == 1 else {})} for k in range(3)]


def trades(m: str) -> dict:
    p = {o: {"trades": n, "seasons": ["2025-26"], "players_in": n, "players_out": n, "picks_in": 0, "picks_out": 0,
             "last": f"2025-{1 + n:02d}-15"}
         for o, n in zip([x for x in MGRS if x != m], (5, 7, 3))}
    return {"count": 15, "partners": p, "recent": [], "source": "synthetic"}


def inputs(p: dict, **over) -> dict:
    from modules.hub_v2 import front_office as fo
    v2 = p["v2"]
    pairs = ((v2.get("league_history") or {}).get("h2h") or {}).get("pairs") or {}
    ts, ts_err = fo.tstats_from(v2.get("tstats") or {}, MGRS)
    inp = {"managers": list(MGRS), "season": SEASON, "week": WEEK, "today": TODAY,
           "team_of": {m: v2["teams"][m]["team"] for m in MGRS},
           "standings": v2["league"]["standings"]["rows"],
           "series": fo.series_from(pairs, MGRS, SEASON) if pairs else None,
           "odds": {m: odds(i) for i, m in enumerate(MGRS)},
           "seeds": {r["manager"]: r.get("seed") for r in p["power"]["rows"]},
           "stakes": stakes(), "stakes_note": None,
           "opponents": opponents(range(WEEK, 16)),
           "grid": {m: grid(i) for i, m in enumerate(MGRS)},
           "week_first": {WEEK: date(2026, 11, 30), WEEK + 1: date(2026, 12, 14), WEEK + 2: date(2026, 12, 21)},
           "advice": (v2.get("market") or {}).get("advice"),
           "rosters": {m: p["rosters"][m] for m in MGRS},
           "keep_w": {m: list(v2["teams"][m]["roster"]["keep_w"]) for m in MGRS},
           "keep_line": {m: int(v2["teams"][m]["roster"]["keep_line"]) for m in MGRS},
           "keeper_rule": {"season": "2027-28", "base": int(v2["teams"]["Marcus"]["roster"]["keep_line"]),
                           "bonus": 1, "winner": None},
           "tstats": ts, "tstats_error": ts_err,
           "trades": {m: trades(m) for m in MGRS}}
    inp.update(over)
    return inp


def add_front(p: dict, **over) -> dict:
    from modules.hub_v2 import front_office as fo
    out = fo.compose(inputs(p, **over))
    out["error"], out["seconds"] = None, 0.1
    p["v2"]["front"] = out
    return p
