"""
vs_proj.py -- "vs proj", the matchup card's pill (MC1, 12-02;
claude/HANDOFF_MC1_MATCHUP_CARD_2026-12-02.md s.2).

Nick, 12-02: "it would be cool if maybe the current score values were colored
or had a small colored sub-line near showing team performance (actual vs
projected) to this point in the matchup" -- against the start-of-week
projection, "but you shouldn't be punished for injuries".

THE ONE DEFINITION. A team's points so far this week minus what its
start-of-week projections expected from the same games:
    the games     every game a player STARTED this week, banked nights only:
                  box_score.view's Starters (BX1; team_stats' rows: a game he
                  played in a starting seat). Their points add to the team's
                  score (box_score's identity).
    a game's      his projected fantasy points per game in the PLAYERLIST as
    projection    at the week's first tip (closing_line.playerlist_at_tip,
                  the closing line's own input), resolved through PlayerIndex
                  (FantasyData.get_player_projection, the one resolver).
                  config/PROJECTION_OVERRIDES.json is already in that file
                  (fetch_playerlist applies it before writing).
    vs proj       sum over the started games of (points - projection).
A game missed (injury, rest, DNP) is not a started game and adds nothing; an
empty seat adds nothing. The number says how the games that were played went,
not how many were played.

A STARTER WITH NO PROJECTION at the first tip (not in that PLAYERLIST, or
projected 0 there) is left out, with his games, and named (`left_out`). His
projection is never invented. Rosters change only in the Monday window
(LEAGUE_RULES rule 4), so this is rare: a player added in the window after
the first tip whom the at-tip PLAYERLIST doesn't carry.

Numbers here; the strings (whole points on the pill, one decimal in its tap
text) are pill()'s.

ONE FUNCTION, TWO PLACES (HL1, 12-17; MC1 decision 4). box_score.view calls
team() once per team and view and keeps it ("vsp"): the Box score's +/- and
grades and its team total are that sum's own rows, and hub_v2/data.vsp_soft
makes the cards' pills (this week's and every finished week's) from the same
object, so the two always match. week_projections() is the projection both use:
the week's first-tip one. A week with no PLAYERLIST from before its first tip
on file (the copies began in week 6) has no pill; its Box score keeps the
projection it always had there (weekly_stats.projection_baseline: today's),
and the Box's InfoTip names those weeks.
"""

from __future__ import annotations

import copy
import math
from datetime import date
from pathlib import Path
from typing import Callable, Optional

UP, DOWN, MINUS, DOT = "\u25b2", "\u25bc", "\u2212", "\u00b7"


def tip_projection(base, data, week: int) -> tuple:
    """(projection, source) for `week`: projection(name) -> his projected
    FPPG in the PLAYERLIST as at the week's first tip, or None; source
    {"file", "fetched_at", "first_tip"}. RAISES (closing_line.ClosingRefused,
    KeyError) when the week has no first tip or no PLAYERLIST from before it:
    the caller leaves the pill out, softly."""
    from . import closing_line, price_lock
    from .data_loader import load_playerlist
    from .week_state import week_entry
    monday = date.fromisoformat(str(week_entry(data, week)["start_date"])[:10])
    first = price_lock.first_tip(monday, data.nba_schedule)
    if first is None:
        raise closing_line.ClosingRefused(f"week {week} opens {monday}, a day with no NBA games: no first tip")
    pl = closing_line.playerlist_at_tip(Path(base), week, first)
    at_tip = copy.copy(data)                         # the one resolver, on the at-tip rows
    at_tip.playerlist = load_playerlist(pl["path"])
    at_tip._projection_index = None
    return at_tip.get_player_projection, {"file": pl["rel"], "fetched_at": pl["fetched_at"].isoformat(),
                                          "first_tip": first.isoformat()}


def week_projections(base, data, baseline: Callable[[str], Optional[float]]) -> Callable[[int], dict]:
    """week -> {"of": projection(name), "tip": True, "why": ""} on the week's
    first-tip projections (tip_projection), read once per week; when they can't
    be read, {"of": baseline, "tip": False, "why": the reason}."""
    memo: dict = {}

    def of(week: int) -> dict:
        w = int(week)
        if w not in memo:
            try:
                memo[w] = {"of": tip_projection(base, data, w)[0], "tip": True, "why": ""}
            except Exception as e:                       # noqa: BLE001 -- no pill that week; the caller names why
                memo[w] = {"of": baseline, "tip": False,
                           "why": f"{type(e).__name__}: {e}".splitlines()[0][:400]}
        return memo[w]
    return of


def team(T: dict, projection: Callable[[str], Optional[float]]) -> dict:
    """vs proj for one team over one box_score view (T: view()["teams"][m]).
        {"diff", "points", "proj", "starts": counted starts,
         "rows": [{"name", "starts", "points", "proj" (per game), "diff"}],
         "left_out": [{"name", "starts", "points"}]}"""
    rows, left = [], []
    for p in T["players"].values():
        st = p["start"]
        g = int(st["g"])
        if g <= 0:
            continue
        pts = float(st["fpts"])
        pr = projection(p["name"])
        if pr is None or not float(pr) > 0:
            left.append({"name": p["name"], "starts": g, "points": pts})
            continue
        pr = float(pr)
        rows.append({"name": p["name"], "starts": g, "points": pts, "proj": pr, "diff": pts - pr * g})
    return {"diff": math.fsum(r["diff"] for r in rows), "points": math.fsum(r["points"] for r in rows),
            "proj": math.fsum(r["proj"] * r["starts"] for r in rows), "starts": sum(r["starts"] for r in rows),
            "rows": rows, "left_out": left}


def _whole(x: float) -> int:
    """Half away from zero (Python's round() is banker's)."""
    return int(math.floor(abs(x) + 0.5)) * (1 if x >= 0 else -1)


def _num(x: float, nd: int) -> str:
    return f"{abs(x):,.{nd}f}"


def pill(v: dict, team_name: str) -> dict:
    """The card's strings for team(): {"dir": "up" | "down" | "even", "text",
    "tip": {"h", "b", "f"}}. DEC1: one decimal on the pill as in the tap text
    ("even with proj" when that rounds to 0.0)."""
    from .hub_v2.text import printed1
    n = printed1(v["diff"])
    d = "up" if n > 0 else "down" if n < 0 else "even"
    text = (f"{UP} {_num(n, 1)} vs proj" if d == "up" else f"{DOWN} {_num(n, 1)} vs proj" if d == "down"
            else "even with proj")
    sign = "+" if n > 0 else MINUS if n < 0 else ""                 # DEC1: no sign on a printed 0.0
    s = v["starts"]
    body = (f"{sign}{_num(v['diff'], 1)}: {_num(v['points'], 1)} points in {s} start{'' if s == 1 else 's'}, "
            f"projected {_num(v['proj'], 1)}" if s else "No starts yet this week")
    foot = ""
    if v["left_out"]:
        foot = "Not counted (no projection at the first tip): " + ", ".join(
            f"{x['name']} ({x['starts']} start{'' if x['starts'] == 1 else 's'})" for x in v["left_out"])
    return {"dir": d, "text": text, "tip": {"h": f"{team_name} {DOT} vs proj", "b": body, "f": foot}}
