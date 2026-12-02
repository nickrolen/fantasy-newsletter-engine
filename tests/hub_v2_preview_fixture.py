"""BX2: the day preview for the made-up league (Marcus, Tyler, Dana, Jordan;
tests/hub_v2_box_fixture.py's rosters). No real name anywhere: the NBA teams
are invented three-letter codes.

inputs() -> (preview_parts.Inputs, Availability) over the REAL Availability
    (hub_state) and the REAL range source (hub_v2/ranges.Source): the box
    fixture's rosters (an IL slot each), eight made-up NBA teams on a fixed
    pattern of days with tip times (the last game of each day late), a Q
    (Marcus Big), a D (Tyler Wing), a b2b rest entry (Dana Point), a rest
    flag (Jordan Shooter), the Players tab's form and minutes, and a live line
    whose "swing" covers this week's remaining days.
add_previews(p) -> p with the box score's previews (preview_parts.add_to_box,
    the real assembly): week 9's nights from Thu 12-03 (today), and weeks 10
    and 11 upcoming.
"""
from __future__ import annotations

from datetime import date, timedelta
from zoneinfo import ZoneInfo

import hub_v2_box_fixture as BF

TODAY = date(2026, 12, 3)
WEEK = 9
WK = {9: date(2026, 11, 30), 10: date(2026, 12, 7), 11: date(2026, 12, 14)}
UPCOMING = [(10, "Week 10 · Dec 7–13", [("Marcus", "Dana"), ("Tyler", "Jordan")]),
            (11, "Week 11 · Dec 14–20", [("Marcus", "Jordan"), ("Tyler", "Dana")])]
NBA = ("HAR", "OWL", "FOX", "ELK", "BAY", "SUN", "ICE", "RAM")
Q_PLAYER, D_PLAYER, REST_ENTRY, REST_FLAG = "Marcus Big", "Tyler Wing", "Dana Point", "Jordan Shooter"
TZ = ZoneInfo("America/Los_Angeles")


def wk_dates() -> dict:
    return {w: [d0 + timedelta(days=i) for i in range(7)] for w, d0 in WK.items()}


def days() -> list:
    return [d for ds in wk_dates().values() for d in ds]


def team_dates() -> dict:
    """Team t plays day k unless (t + k) % 4 == 0: six of eight teams, three
    games a day; every team has back-to-backs."""
    out = {t: [] for t in NBA}
    for k, d in enumerate(days()):
        for i, t in enumerate(NBA):
            if (i + k) % 4:
                out[t].append(d)
    return out


def schedule() -> dict:
    """Three games a day: the playing teams paired in order; tips at 4:00,
    5:30 and 7:30 PM Pacific (00:00, 01:30, 03:30 UTC the next day)."""
    td = team_dates()
    games = []
    for d in days():
        on = [t for t in NBA if d in td[t]]
        for g in range(len(on) // 2):
            nxt = d + timedelta(days=1)
            tip = ("00:00", "01:30", "03:30")[g % 3]
            games.append({"date": f"{d.isoformat()}T00:00:00Z", "away": on[2 * g], "home": on[2 * g + 1],
                          "tip_utc": f"{nxt.isoformat()}T{tip}:00Z"})
    return {"games": games}


def rosters() -> dict:
    out = {}
    for m in BF.MGRS:
        out[m] = [n for n, _s, _p in BF._roster(m)]
    return out


def info() -> dict:
    out = {}
    for mi, m in enumerate(BF.MGRS):
        for j, (n, _slot, pos) in enumerate(BF._roster(m)):
            out[n] = {"nba_team": NBA[(j + 3 * mi) % len(NBA)], "positions": set(pos.split(",")),
                      "proj_fppg": 20.0 + (j * 7 + mi * 3) % 19}
    return out


def availability():
    from modules.hub_state import Availability
    ros = rosters()
    weeks = {w: (ds[0], ds[-1]) for w, ds in wk_dates().items()}
    return Availability(ros, {m: [f"{m} Hurt"] for m in BF.MGRS}, {Q_PLAYER: "Q", D_PLAYER: "D"},
                        {"players": []}, WEEK, info(), team_dates(), weeks, TODAY,
                        decided={"rest": {REST_ENTRY: {"kind": "b2b"}}})


def players_rows() -> list:
    out = []
    for n in info():
        k = len(n) % 3
        out.append({"name": n, "l14_ctx": ("▲ 3.1 vs season", "▼ 2.4 vs season", "Level with his season")[k],
                    "l14_dir": ("up", "down", "")[k], "min": "31.0", "mind": ("+1.2", "−0.8", "no earlier games")[k]})
    return out


def rest_scan() -> dict:
    flag = [(d.isoformat(), True) for d in (date(2026, 11, 8), date(2026, 11, 15), date(2026, 11, 22))] + \
           [(date(2026, 11, 29).isoformat(), False)]
    return {"players": {REST_FLAG: {"after_played": 4, "sat": 3, "recent": [[d, s] for d, s in flag]}}}


def line() -> dict:
    """A live line with this week's swing (refresh_lines.swing_payload's shape)."""
    rem = [d for d in wk_dates()[WEEK] if d >= TODAY]
    out = []
    for a, b, now in (("Marcus", "Tyler", 64.0), ("Dana", "Jordan", 41.0)):
        sw = {"quarter": 25, "a": {}, "b": {}}
        for i, d in enumerate(rem):
            g = 4.0 + 3 * i
            sw["a"][d.isoformat()] = [now - g, now, now + g]
            sw["b"][d.isoformat()] = [100 - now - g, 100 - now, 100 - now + g]
        sw["night_a"] = sw["night_b"] = rem[-1].isoformat()
        out.append({"manager_a": a, "manager_b": b, "win_prob_a": now, "win_prob_b": 100 - now, "swing": sw})
    return {"lines": out}


def source(av=None):
    from modules.hub_v2 import ranges
    av = av or availability()
    return ranges.Source(av, av, WEEK, wk_dates(), 4, {})


def inputs(card_of=None, with_line: bool = True):
    from modules.hub_v2 import preview_parts as pp
    from modules.hub_v2.data import monograms
    av = availability()
    I = pp.gather(source(av), today=TODAY, team_of=BF.TEAMS, card_of=card_of or (lambda n: None),
                  nba_schedule=schedule(), tz=TZ, hub_cfg={"preview": {"late_tip": "19:00"}},
                  players_rows=players_rows(), rest_scan=rest_scan(), rest_cfg={"last_second_nights": 4,
                                                                                "sat_at_least": 2},
                  line=line() if with_line else None, mono=monograms(BF.TEAMS))
    return I, av


def add_previews(p: dict) -> dict:
    from modules.hub_v2 import preview_parts as pp
    reg = (p.get("cards") or {}).get("players") or {}
    key_of = {v["name"]: k for k, v in reg.items()}
    I, _av = inputs(key_of.get)
    box = p["v2"]["box"]
    box["preview_error"] = None
    nights = pp.add_to_box(box, I, WEEK, UPCOMING)
    box["preview"] = {"nights": nights, "seconds": 0.1, "swing": "line"}
    return p
