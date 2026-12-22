"""
keeper_skill.py -- the scoring level behind a keep chance is his OVR's own
estimate (KC1; Nick, 12-22).

WHY. Until 12-22 the level counted only games a player played on one of this
league's rosters. With none (Jared McCain) or one (Dylan Harper), it was the
average of everyone rostered (36.0 FPPG), so a bench pickup looked like a star:
Harper 53.0% to be kept, McCain 17.3%. Both have NBA records that say otherwise.

THE LEVEL is modules/skill.py's estimate with OVR's weights, the number his OVR
is a map of: every NBA game of his last three seasons, on a roster here or not,
recent seasons counting more; a short record pulled toward the typical player of
his experience; a rookie from what his NBA draft pick usually produces; this
season blended in, its share growing with his games. One definition with OVR,
with one difference: this season's games come from his daily lines whether or not
the league log has reached him yet (a player claimed today).

HELD OUT on the six past keeper decisions (claude/KEEP_CHANCE_LEVEL_2026-12-22.md):
log-likelihood against the old level -0.1 at week 2, -2.5 at midseason, +5.6
[+2.7, +8.7] at season's end; hits 93 / 111 / 121 against 96 / 110 / 119. A tie
early and a gain late: it ships because it removes a made-up number.

A name the NBA history cannot place is estimated as an undrafted rookie with his
games so far (never the league's average), and says so.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Callable, Optional

NO_RECORD = "no NBA record found"


def _level(c, season: str, history, sx: dict, g: int, f: Optional[float]) -> dict:
    from . import skill as SK
    pid, how = history.index.resolve(c.player)
    entry = history.blob["players"].get(pid) if pid else None
    d = (history.drafts.get("players") or {}).get(pid) if pid else None
    pick = None if d is None else int(d["pick"])
    e = SK.estimate(entry, season, c.age, int(g or 0), f, history.values, sx["sco"], sx["base"], sx["rc"], pick)
    return {"level": float(e["E"]), "before": float(e["P"]), "share": float(e["share"]), "pick": pick,
            "kind": NO_RECORD if how == "unmatched" else e["kind"], "rookie": not e["hist"]["experience"],
            "seasons": [[s, gp, fp] for s, gp, fp, _a, _w in e["hist"]["used"]],
            "games": int(g or 0), "fppg": None if not g else float(f)}


def attach(snap, season: str, history, sx: dict, games: Callable) -> None:
    """Every candidate's skill (the dict) and skill_level. games(c) -> (games, FPPG or None) this season."""
    for c in snap.candidates:
        g, f = games(c)
        c.skill = _level(c, season, history, sx, g, f)
        c.skill_level = c.skill["level"]


def live_games(actuals: dict, as_of: str) -> Callable:
    """This season through as_of: every NBA game he played (data/player_actuals.json); his league-log
    games when his daily lines do not cover every day."""
    from . import player_actuals as pa
    days_iso = [d.isoformat() for d in pa.days_between(date.fromisoformat(actuals["first_day"]),
                                                       date.fromisoformat(as_of))]

    def f(c):
        days = pa.find_days(actuals, c.player)
        if days is None or any(d not in days for d in days_iso):
            return int(c.games or 0), c.fppg
        s = [float(days[d][0]) for d in days_iso if int(days[d][1]) == 1]
        return len(s), (sum(s) / len(s) if s else None)
    return f


def attach_live(snap, inputs, season: str, root) -> None:
    """Today's rosters: the same history and weights the live ratings use."""
    from . import player_actuals as pa, ratings
    actuals = pa.load(Path(root))
    hist = ratings.load_history(root, inputs.log.get(season, []), actuals)
    attach(snap, season, hist, ratings._skill_ctx(hist, season, ratings.config()), live_games(actuals, snap.as_of))
