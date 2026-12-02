"""PC1: the player card's Schedule tab on the synthetic payload
(tests/test_hub_v2.py's), by the REAL engine path (modules/hub_v2/pcard.
schedule) over the made-up league of tests/hub_5d2_world.py on the payload's
own day (Wed 12-02, week 7, after Monday's close: a pickup joins Mon 12-14).
Each payload row is stood in for by a world player of the same fantasy team
(the free agent by a world free agent). Made-up names and teams only."""

from datetime import date

import hub_5d2_world as W

DAY = date(2026, 12, 2)


def opponents(team_dates: dict) -> dict:
    """{team: {iso: opp}}: the invented schedule's teams paired up each day,
    the first of a pair at home (players.schedule_opponents' notation)."""
    by_day = {}
    for t, ds in team_dates.items():
        for d in ds:
            by_day.setdefault(d, []).append(t)
    out = {}
    for d, ts in by_day.items():
        ts = sorted(ts)
        for a, b in zip(ts[0::2], ts[1::2]):
            out.setdefault(a, {})[d.isoformat()] = b
            out.setdefault(b, {})[d.isoformat()] = "@" + a
    return out


def stand_ins(p: dict, w: dict) -> list:
    """pcard.schedule's entries: each payload row's key with a world player."""
    used = {m: 0 for m in W.MGRS}
    fa_i = 0
    out = []
    for z in p["v2"]["players"]["rows"]:
        if not z.get("key"):
            continue
        if z["kind"] == "rostered":
            n = w["rosters"][z["m"]][used[z["m"]]]
            used[z["m"]] += 1
            out.append({"key": z["key"], "name": n, "kind": "rostered", "m": z["m"], "nba": w["info"][n]["nba_team"]})
        else:
            n = w["fa"][fa_i]
            fa_i += 1
            out.append({"key": z["key"], "name": n, "kind": "fa", "m": "", "nba": w["info"][n]["nba_team"]})
    return out


def card_sched(p: dict) -> dict:
    from modules.hub_v2 import pcard
    w = W.world(today=DAY)
    src = w["src"]
    join = w["wk_dates"][w["week"] + 1][0]
    weeks = pcard.card_weeks(src.week, src.wk_dates)
    cards = pcard.schedule(src, w["fa_av"], stand_ins(p, w), list(W.MGRS), DAY, join,
                           opponents(w["team_dates"]), weeks)
    return {"weeks": weeks, "today": DAY.isoformat(), "join": join.isoformat(), "cards": cards, "error": None,
            "seconds": 0.0}


def add_card_sched(p: dict) -> dict:
    p["v2"]["players"]["card_sched"] = card_sched(p)
    return p
