"""
return_ramp.py -- RR1 (claude/HANDOFF_RR1_RETURN_RAMP_2026-12-21.md; Nick 12-21: "once an absence stretches past idk, 2
or 3 weeks, its safe to assume that WHEN a player does return, he'll a) be on a minutes restriction and b) won't play 1
night of b2bs for at least a week or so"): A PLAYER BACK FROM A LONG ABSENCE IS PROJECTED LIMITED, AND SITS MORE
BACK-TO-BACKS.

THE RULE (every number in config return_ramp; none in code; every key required, never defaulted)
    A return from an absence of min_days+ days -- days from his last game played to his return game -- is ramped:
      1. his team's first `games` games from the return game (G1 = the return game) are scaled by his bucket's
         factors[n] (each <= 1.0): projections.game_fp_params multiplies the game's (mean, sd), IS1's hook
         (PlayerProjection.minutes_factors). A news-stated minutes limit (IS1) WINS on the games it covers: never both.
      2. his team's back-to-back second nights (absence.b2b_second_nights, the one definition) 1 .. b2b_days-1 days
         after the return game carry an EXTRA chance he sits, q = b2b_chance(bucket b2b_rate, b2b_base_rate), drawn
         keyed ("ramp", player, date) and OR'd with everything else (simulator_betting.TagBlock.rest_missed). So a
         ramp night's miss chance is 1 - (1 - his own chance)(1 - q): the bucket's rate for a player whose own chance
         is the league's normal second-night rate, never below his own, and a b2b rest entry's sit stays certain.
    The buckets: the highest from_days <= his days out. Under min_days: no ramp.

WHERE THE NUMBERS COME FROM: claude/RR1_RESULT_2026-12-21.md (fitted on 2017-18..2023-24 returns in
data/historical/NBA_GAMELOGS.json; tested out of sample on 2024-25 and 2025-26). Refresh them at the season reset.

WHICH RETURN (plans)
    - His injury entry's return date (INJURY_OVERRIDES "players"): the return game is his team's first game on or
      after it; his last game played is the last day data/player_actuals.json has him playing before it.
    - Or, once he has played, his actual return in the logs: the latest game played after a stretch of min_days+ days
      without one. A return whose ramp is behind us changes nothing (those games are banked).
    The later of the two that qualifies. No game played this season: his team's first game of the season stands in
    for his last game (a lower bound on the absence). No record in the actuals at all: no ramp (nothing known).

apply "off" (as shipped): plans() returns {} -- no factor, no chance: every number is the one before RR1, bit for bit.

NOT ramped: effective_fppg and everything season-long (Value, Advice's first screen, the hub's projections), as IS1.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterable, Optional

REQUIRED = ("apply", "min_days", "games", "b2b_days", "b2b_base_rate", "buckets")
BUCKET_KEYS = ("from_days", "factors", "b2b_rate")


class RampConfigError(ValueError):
    """A key under return_ramp is missing or malformed (never defaulted)."""


def _num(v, what, lo=0.0, hi=1.0, lo_open=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v > hi or v < lo or (lo_open and v == lo):
        raise RampConfigError(f"return_ramp.{what} must be a number in {'(' if lo_open else '['}{lo}, {hi}], not {v!r}")
    return float(v)


def config(cfg: dict = None) -> dict:
    """league_config.return_ramp, checked. Every key required."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    c = cfg.get("return_ramp")
    if not isinstance(c, dict):
        raise RampConfigError("config/league_config.json has no return_ramp (RR1; never defaulted)")
    missing = [k for k in REQUIRED if k not in c]
    if missing:
        raise RampConfigError(f"config/league_config.json: return_ramp.{missing[0]} is required (RR1; never defaulted)")
    if c["apply"] not in ("on", "off"):
        raise RampConfigError(f"return_ramp.apply must be \"on\" or \"off\", not {c['apply']!r}")
    for k, hi in (("min_days", 365), ("games", 20), ("b2b_days", 60)):
        v = c[k]
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= hi:
            raise RampConfigError(f"return_ramp.{k} must be a whole number 1-{hi}, not {v!r}")
    base = _num(c["b2b_base_rate"], "b2b_base_rate", hi=0.99)
    bs = c["buckets"]
    if not isinstance(bs, list) or not bs:
        raise RampConfigError("return_ramp.buckets must be a non-empty list")
    out, last = [], None
    for i, b in enumerate(bs):
        if not isinstance(b, dict):
            raise RampConfigError(f"return_ramp.buckets[{i}] must be a mapping")
        miss = [k for k in BUCKET_KEYS if k not in b]
        if miss:
            raise RampConfigError(f"return_ramp.buckets[{i}].{miss[0]} is required (never defaulted)")
        fd = b["from_days"]
        if isinstance(fd, bool) or not isinstance(fd, int) or fd < c["min_days"]:
            raise RampConfigError(f"return_ramp.buckets[{i}].from_days must be a whole number >= min_days, not {fd!r}")
        if last is not None and fd <= last:
            raise RampConfigError("return_ramp.buckets must be in increasing from_days")
        last = fd
        f = b["factors"]
        if not isinstance(f, list) or len(f) != c["games"]:
            raise RampConfigError(f"return_ramp.buckets[{i}].factors must list exactly `games` ({c['games']}) numbers")
        fs = [_num(x, f"buckets[{i}].factors", lo=0.0, hi=1.0, lo_open=True) for x in f]
        out.append({"from_days": fd, "factors": fs, "b2b_rate": _num(b["b2b_rate"], f"buckets[{i}].b2b_rate")})
    if out[0]["from_days"] != c["min_days"]:
        raise RampConfigError("return_ramp: the first bucket's from_days must be min_days")
    return {"apply": c["apply"], "min_days": c["min_days"], "games": c["games"], "b2b_days": c["b2b_days"],
            "b2b_base_rate": base, "buckets": out}


def bucket_for(days_out: int, c: dict) -> Optional[dict]:
    """The bucket of an absence this many days long, or None (under min_days)."""
    hit = None
    for b in c["buckets"]:
        if days_out >= b["from_days"]:
            hit = b
    return hit


def b2b_chance(rate: float, base: float) -> float:
    """THE extra chance he sits a ramp night: the bucket's second-night rate over the league's normal one,
    (rate - base) / (1 - base), never below 0."""
    return max(0.0, (float(rate) - float(base)) / (1.0 - float(base)))


@dataclass(frozen=True)
class Ramp:
    """One player's ramp: days_out from last_played to return_game; factors {date: f} on G1..G<games>; b2b {date: q}
    on his team's second nights in his first b2b_days days back; source "entry" or "logs"."""
    player: str
    last_played: date
    return_game: date
    days_out: int
    source: str
    factors: dict = field(default_factory=dict)
    b2b: dict = field(default_factory=dict)


def ramp_of(player: str, last_played: date, return_game: date, team_dates: Iterable[date], c: dict,
            source: str) -> Optional[Ramp]:
    """The ramp for one return, or None under min_days."""
    from .absence import b2b_second_nights
    days_out = (return_game - last_played).days
    b = bucket_for(days_out, c)
    if b is None:
        return None
    ds = sorted(set(team_dates))
    ahead = [d for d in ds if d >= return_game][:c["games"]]
    factors = {d: f for d, f in zip(ahead, b["factors"]) if f != 1.0}
    q = b2b_chance(b["b2b_rate"], c["b2b_base_rate"])
    last = return_game + timedelta(days=c["b2b_days"] - 1)
    nights = {d: q for d in b2b_second_nights(ds) if return_game < d <= last} if q > 0 else {}
    return Ramp(player, last_played, return_game, days_out, source, factors, nights)


def played_days(actuals: Optional[dict]) -> dict:
    """{name: sorted dates he played} from data/player_actuals.json as loaded (a day with games >= 1)."""
    out = {}
    for rec in ((actuals or {}).get("players") or {}).values():
        days = rec.get("days") or {}
        out[str(rec.get("name"))] = sorted(date.fromisoformat(d[:10]) for d, v in days.items()
                                           if isinstance(v, (list, tuple)) and len(v) > 1
                                           and isinstance(v[1], (int, float)) and v[1] >= 1)
    return out


def logged_return(played: list, season_first: Optional[date], min_days: int) -> Optional[tuple]:
    """(last played, return game) of his latest return in the logs: a game played min_days+ days after the one before
    it (his first game of the season counts from season_first). None if there is none."""
    prev = season_first
    hit = None
    for d in played:
        if prev is not None and (d - prev).days >= min_days:
            hit = (prev, d)
        prev = d
    return hit


def plans(entries: list, played: dict, team_of: dict, dates_of: dict, c: dict = None) -> dict:
    """{player: Ramp} for every live ramp: {} with apply "off".

    entries: INJURY_OVERRIDES "players" (their return_date); played: played_days(); team_of: {player: NBA team}
    (PLAYERLIST); dates_of: {NBA team: its game dates this season}. Names are matched through PlayerIndex."""
    from .absence import parse_return_date
    from .data_loader import PlayerIndex
    c = c or config()
    if c["apply"] != "on":
        return {}
    pidx, tidx = PlayerIndex(played or {}), PlayerIndex(team_of or {})
    ent = PlayerIndex({str(e.get("player_name")): e for e in entries or [] if e.get("return_date")})
    names = {str(n) for n in (team_of or {})}
    out = {}
    for name in sorted(names):
        team = str(tidx.get(name) or "").upper()
        dates = sorted(dates_of.get(team) or ())
        days = pidx.get(name)
        if not dates or days is None:
            continue                                   # no schedule, or nothing known of his games
        first = dates[0]
        cands = []
        lr = logged_return(days, first, c["min_days"])
        if lr is not None:
            cands.append(ramp_of(name, lr[0], lr[1], dates, c, "logs"))
        e = ent.get(name)
        if e is not None:
            rd = parse_return_date(e.get("return_date"), name)
            rg = next((d for d in dates if d >= rd), None) if rd else None
            if rg is not None:
                before = [d for d in days if d < rg]
                last = before[-1] if before else first
                cands.append(ramp_of(name, last, rg, dates, c, "entry"))
        cands = [r for r in cands if r is not None]
        if cands:
            out[name] = max(cands, key=lambda r: r.return_game)
    return out


def note(r: Ramp, today: Optional[date] = None) -> str:
    """The one line a person reads (the card, the GM's pricing): "Back from 7 weeks out: projected limited for his
    first 5 games". Under 4 weeks it counts days. today (B14, 12-23): once those games are behind him his points are
    no longer scaled, so only what is left is said ("may sit a back-to-back through Sun 01-03"); "" with nothing left."""
    w = r.days_out // 7
    out = f"{w} weeks" if r.days_out >= 28 else f"{r.days_out} days"
    if today is not None and not any(d >= today for d in list(r.factors) + [r.return_game]):
        left = [d for d in r.b2b if d >= today]
        return f"Back from {out} out: may sit a back-to-back through {max(left):%a %m-%d}" if left else ""
    return f"Back from {out} out: projected limited for his first {len(r.factors) or 'few'} games"
