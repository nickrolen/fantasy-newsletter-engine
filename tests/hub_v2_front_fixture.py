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


DEADLINE = date(2027, 3, 4)
# R2a: the made-up pick tracker (changed hands only): Dana holds Jordan's 2027 1st
PICKS = {"drafts": {"2027": {"changed_hands": [{"round": 1, "pick": "Jordan's 2027 1st", "from": "Jordan",
                                                "owner": "Dana"}]},
                    "2028": {"changed_hands": []}}}


def tc_inputs(p: dict) -> dict:
    """R2a: the Trade Center's inputs (trade_center.gather's shape) from the synthetic payload."""
    v2 = p["v2"]
    sched = (v2.get("sched") or {}).get("teams") or {}
    return {"block": p["trade_block"], "deadline": DEADLINE,
            "status": {m: p["team_status"]["teams"][m]["label"] for m in MGRS},
            "fit": {m: (sched.get(m) or {}).get("fit") for m in MGRS},
            "picks": PICKS, "premium": 2,
            "adds_left": {m: str(v2["teams"][m]["adds_left"]) for m in MGRS}}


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
           "trades": {m: trades(m) for m in MGRS},
           # R2a: League > Money's nets (the Where you stand tile) and the Trade Center
           "money": {"Marcus": "+$151", "Tyler": "+$40", "Dana": "−$90", "Jordan": "−$101"},
           "tc": tc_inputs(p)}
    inp.update(over)
    return inp


def _priced(a: str, b: str, a_gets: list, b_gets: list, picks: list = (), drops: dict = None, adds: dict = None,
            n: int = 0) -> dict:
    """R2a: a made-up priced trade through G2's own card() (gm_trade.public), as V3's test builds one."""
    from modules import gm_trade as gt
    req = f"{a} trade {b}: gives {', '.join(b_gets)}; gets {', '.join(a_gets)}"
    res = {"kind": "trade", "request": req, "a": a, "b": b, "window": {"week": 8, "day": "2026-12-14"},
           "gets": {a: {"players": list(a_gets), "picks": []}, b: {"players": list(b_gets), "picks": []}},
           "drops": drops or {}, "adds": adds or {}, "chosen": {}, "weeks": [8, 9], "sims": 20000, "seed": 1,
           "noise": {}, "players": [{"player": x, "from": b, "to": a, "keep": 0.71 - 0.1 * n} for x in a_gets]
           + [{"player": x, "from": a, "to": b, "keep": 0.12 + 0.05 * n} for x in b_gets],
           "picks": list(picks), "sources": {"tags_run": None}, "team_status": {}, "seconds": {}}
    cell = lambda x, y, w=False: {"before": x, "after": y, "change": y - x, "se": 0.001, "bar": 0.005, "within": w}
    res["teams"] = {a: {"title": cell(0.40, 0.432 - 0.01 * n), "money": cell(151.0, 158.0),
                        "weeks": [dict(cell(0.55, 0.61), week=8, opponent=ROT[1][a]),
                                  dict(cell(0.48, 0.47, True), week=9, opponent=ROT[2][a])]},
                    b: {"title": cell(0.02, 0.021, True), "money": cell(-90.0, -89.0, True),
                        "weeks": [dict(cell(0.40, 0.41, True), week=8, opponent=ROT[1][b]),
                                  dict(cell(0.52, 0.545), week=9, opponent=ROT[2][b])]}}
    return gt.public(res)


def ideas_cur() -> dict:
    """R2a: trade_ideas.current's shape for the made-up league: Marcus has two ideas (with Dana, a 2-for-1 with
    the engine's drop and add; with Jordan, a 1-for-1), Dana and Jordan one each, Tyler none."""
    t1 = _priced("Marcus", "Dana", ["Dana Guard"], ["Marcus Bench", "Marcus Hurt"],
                 drops={"Dana": ["Dana Wing"]}, adds={"Marcus": ["Free Guy"]})
    t2 = _priced("Marcus", "Jordan", ["Jordan Bench"], ["Marcus Big"], n=1)
    rec = lambda tid, pub, a, b, wa, wb, fit: {
        "id": tid, "a": a, "b": b, "request": pub["request"], "cards": {a: pub["card"], b: pub["card_partner"]},
        "why": {a: wa, b: wb}, "lines": {a: {"status": "balanced"}, b: {"status": "rebuild" if b == "Dana" else "balanced"}},
        "schedule_fit": fit}
    i1 = rec("t1", t1, "Marcus", "Dana", "Helps Marcus: title odds, win % wk 8", "Helps Dana: win % wk 9", True)
    i2 = rec("t2", t2, "Marcus", "Jordan", "Helps Marcus: win % wk 8", "Helps Jordan: win % wk 9", False)
    return {"teams": {"Marcus": {"ideas": [i1, i2], "note": None}, "Dana": {"ideas": [i1], "note": None},
                      "Jordan": {"ideas": [i2], "note": None},
                      "Tyler": {"ideas": [], "note": "No trade helps both sides today."}}, "error": None}


def add_ideas(p: dict) -> dict:
    """R2a: V3's ideas on the synthetic Market > Advice (advice_page puts trade_ideas.team_view there)."""
    from modules import trade_ideas as ti
    adv = (p["v2"].get("market") or {}).get("advice") or {}
    cur = ideas_cur()
    for m, t in (adv.get("teams") or {}).items():
        t["ideas"] = ti.team_view(cur, m)
    return p


def add_front(p: dict, ideas: bool = True, **over) -> dict:
    from modules.hub_v2 import front_office as fo
    if ideas:
        add_ideas(p)
    out = fo.compose(inputs(p, **over))
    out["error"], out["seconds"] = None, 0.1
    p["v2"]["front"] = out
    return p
