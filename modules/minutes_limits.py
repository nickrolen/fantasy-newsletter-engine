"""
minutes_limits.py -- IS1 (claude/HANDOFF_IS1_INJURY_LEDGER_MINUTES_REST_2026-12-17.md; Nick 12-17: "say he's on a minutes
restriction, Yahoo knows that"): A PLAYER BACK ON A MINUTES LIMIT.

WHERE IT LIVES: its own entry, config/INJURY_OVERRIDES.json's "minutes" list, beside "plays" and "rest" -- NOT on his
injury entry, because the limit starts the day that entry ends (Jalen Duren, 12-16: back on a 17-minute limit, his
entry's card was "Remove entry").
    {"player_name", "nba_team", "limit": 17 | null (a limit with no number), "from": YYYY-MM-DD (the first game it covers),
     "games": 3 | null, "until": YYYY-MM-DD | null (one of the two), "usual": 28.5 | null, "usual_from": words,
     "set_at", "set_by"}
written by scripts/overrides.py only (minutes_change; the phone grammar's "minutes 17 for 3 games", after an injury
entry or on its own as "Minutes: <player> ...").

THE NEWS CHECK READS IT (check): the number, or a limit with no number, and how long in the source's words; each from
the quoted words of a trusted outlet, or dropped. The ENGINE turns the words into games or a day (span_of): the model
never does. Nothing said: minutes_limits.default_games.

THE SCALING (factor): limit / his usual minutes, between factor_floor and factor_cap; no number, or no usual minutes
known: unknown_factor. "usual" is fixed when the entry is made: the MEDIAN of his last window_games games before "from"
(the median, so the short game he was hurt in doesn't count for much), this season's first, then last season's.
WHERE A GAME'S PROJECTION IS MADE: projections.game_fp_params, (mean, sd) of one simulated game, the one definition.
projections.load_player_projections gives each limited player his {date: factor} (PlayerProjection.minutes_factors) and
game_fp_params multiplies both by it on those dates. NOT scaled: effective_fppg itself (a season-long number: Value,
Advice's screen, the hub's projections).

minutes_limits.apply "off" (as shipped): limits are recorded and shown, and nothing is scaled: the projections get no
factors, so every number is the one before IS1, bit for bit.

THE DAYS IT COVERS (limited_days): his team's first "games" games from "from", or every one through "until". While he still
has an injury entry with a later return date, it starts on that date.

WHEN THEY ARE PLAYED the GM asks once: "Is his limit lifted?" (flag_cards "limit-check").
"""

from __future__ import annotations

import re
import statistics
from datetime import date, timedelta
from typing import Iterable, Optional

KEYS = ("player_name", "nba_team", "limit", "from", "games", "until", "usual", "usual_from", "set_at", "set_by")
REQUIRED = ("apply", "unknown_factor", "factor_floor", "factor_cap", "window_games", "default_games")
MAX_LIMIT, MAX_GAMES = 47, 30
NUMBERS = {"one": 1, "two": 2, "couple": 2, "three": 3, "few": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10}
LIMIT_RE = re.compile(r"\bminute|\brestrict|\blimit", re.I)


class MinutesConfigError(ValueError):
    """A key under minutes_limits is missing or malformed (never defaulted)."""


def config(cfg: dict = None) -> dict:
    """league_config.minutes_limits, checked. Every key required."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    c = cfg.get("minutes_limits")
    if not isinstance(c, dict):
        raise MinutesConfigError("config/league_config.json has no minutes_limits (IS1; never defaulted)")
    missing = [k for k in REQUIRED if k not in c]
    if missing:
        raise MinutesConfigError(f"config/league_config.json: minutes_limits.{missing[0]} is required (IS1; never defaulted)")
    if c["apply"] not in ("on", "off"):
        raise MinutesConfigError(f"minutes_limits.apply must be \"on\" or \"off\", not {c['apply']!r}")
    for k in ("unknown_factor", "factor_floor", "factor_cap"):
        v = c[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v <= 1:
            raise MinutesConfigError(f"minutes_limits.{k} must be a number over 0, at most 1, not {v!r}")
    if not c["factor_floor"] <= c["unknown_factor"] <= c["factor_cap"]:
        raise MinutesConfigError("minutes_limits: factor_floor <= unknown_factor <= factor_cap")
    for k, hi in (("window_games", 82), ("default_games", MAX_GAMES)):
        v = c[k]
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= hi:
            raise MinutesConfigError(f"minutes_limits.{k} must be a whole number 1-{hi}, not {v!r}")
    return {k: c[k] for k in REQUIRED}


# =============================================================================
# the news
# =============================================================================

def _numbers(text: str) -> set:
    t = str(text or "").lower()
    return {int(n) for n in re.findall(r"\d+", t)} | {v for w, v in NUMBERS.items() if re.search(rf"\b{w}\b", t)}


def check(claim: Optional[dict], quote, source: dict) -> tuple:
    """({"limit", "for", "quote", "url", "outlet", "date"} or None, [why something was dropped]). claim: the model's
    "minutes"; quote: its words, cut as every quote is; source: its counted, trusted source (the caller's check)."""
    if not isinstance(claim, dict):
        return None, []
    q = str(quote or "")
    if not LIMIT_RE.search(q):
        return None, ["the minutes limit: not in the quote"]
    dropped, limit, said = [], claim.get("limit"), claim.get("for")
    if limit is not None:
        if isinstance(limit, bool) or not isinstance(limit, (int, float)) or limit != int(limit) or not 1 <= limit <= MAX_LIMIT:
            dropped.append(f"the minutes limit {limit!r}: not a number of minutes")
            limit = None
        elif int(limit) not in {int(n) for n in re.findall(r"\d+", q)}:
            dropped.append(f"the minutes limit {limit!r}: not in the quote")
            limit = None
        else:
            limit = int(limit)
    if said is not None:
        said = re.sub(r"\s+", " ", str(said)).strip()[:80]
        if not said or said.lower() not in re.sub(r"\s+", " ", q).lower():
            dropped.append("how long the limit lasts: not in the quote")
            said = None
    return {"limit": limit, "for": said, "quote": q, "url": source.get("url"), "outlet": source.get("outlet"),
            "date": source.get("date")}, dropped


def span_of(said: Optional[str], on: date, default_games: int) -> dict:
    """{"games": n, "until": None} or {"games": None, "until": date}: how long a limit lasts, from the source's words
    ("for his first few games", "through the weekend", "for two weeks") and the source's day. Nothing read: the default."""
    t = str(said or "").lower()
    if re.search(r"\bgames?\b", t):
        m = re.search(r"\b(\d+|" + "|".join(NUMBERS) + r")(?:\W+\w+){0,2}?\W+games?\b", t)
        n = (int(m[1]) if m[1].isdigit() else NUMBERS[m[1]]) if m else 1 if re.search(r"\bgame\b", t) else default_games
        return {"games": n if 1 <= n <= MAX_GAMES else default_games, "until": None}
    if "weekend" in t:
        return {"games": None, "until": on + timedelta(days=6 - on.weekday())}
    if re.search(r"\bweeks?\b", t):
        n = sorted(x for x in _numbers(t) if 1 <= x <= 8)
        if n:
            return {"games": None, "until": on + timedelta(days=7 * n[-1])}
        if re.search(r"\b(?:a|the|this|one) week\b", t):
            return {"games": None, "until": on + timedelta(days=6 - on.weekday()) if "this week" in t or "the week" in t
                    else on + timedelta(days=7)}
    return {"games": default_games, "until": None}


# =============================================================================
# the entry
# =============================================================================

def text(limit: Optional[int]) -> str:
    """"17-minute limit" / "minutes limit"."""
    return f"{limit}-minute limit" if limit else "minutes limit"


def spec(limit: Optional[int], span: dict) -> dict:
    """The phone grammar's form of one (phone_entries.limit_text prints it)."""
    u = span.get("until")
    return {"limit": limit, "games": span.get("games"), "until": (u.month, u.day) if u else None}


def usual_minutes(base, name: str, before: date, window: int) -> tuple:
    """(the median minutes of his last `window` games before `before`, words for where it's from), or (None, why)."""
    from . import player_actuals as pa
    from .move_ledger import _fold
    f, now = _fold(name), []
    for rec in ((pa.load(base, required=False) or {}).get("players") or {}).values():
        if _fold(rec.get("name")) == f:
            days, mins = rec.get("days") or {}, rec.get("min_days") or {}
            now = [(d[:10], mins[d]) for d, v in days.items() if len(v) > 1 and (v[1] or 0) >= 1 and mins.get(d)
                   and date.fromisoformat(d[:10]) < before]
    now = [m for _d, m in sorted(now)][-window:]
    old = last_season_minutes(base, name, window - len(now)) if len(now) < window else []
    got = old + now
    if not got:
        return None, "no games on file before it"
    parts = [f"{len(now)} this season"] * bool(now) + [f"{len(old)} last season"] * bool(old)
    return round(float(statistics.median(got)), 1), f"median of his last {len(got)} games before it ({', '.join(parts)})"


def last_season_minutes(base, name: str, n: int) -> list:
    """His last n games' minutes of the newest past season in data/historical/NBA_GAMELOGS.json, oldest first."""
    from . import nba_gamelogs as ng
    from .data_loader import PlayerIndex
    blob = ng.load(base) if n > 0 else None
    if blob is None:
        return []
    rec = PlayerIndex({r["name"]: r for r in blob["players"].values()}).get(name)
    rows = ((rec or {}).get("seasons") or {}).get(blob["seasons"][-1]) or []
    return [r[4] for r in sorted(rows) if r[4]][-n:]


def factor(entry: dict, c: dict) -> float:
    """What his projection is multiplied by in a limited game."""
    if entry.get("limit") is None or not entry.get("usual"):
        return float(c["unknown_factor"])
    return min(float(c["factor_cap"]), max(float(c["factor_floor"]), float(entry["limit"]) / float(entry["usual"])))


def limited_days(entry: dict, team_dates: Iterable[date], return_date: Optional[date] = None) -> list:
    """The games the limit covers, in order. return_date: his injury entry's, when he still has one."""
    start = date.fromisoformat(entry["from"])
    if return_date is not None and return_date > start:
        start = return_date
    ahead = sorted(d for d in set(team_dates) if d >= start)
    if entry.get("until"):
        return [d for d in ahead if d <= date.fromisoformat(entry["until"])]
    return ahead[:int(entry["games"])]


def factors(overrides: dict, dates_of: dict, c: dict = None) -> dict:
    """{player: {date: factor}} for every live limit: {} with apply "off". overrides: INJURY_OVERRIDES as loaded;
    dates_of: {NBA team: its game dates}."""
    from .absence import parse_return_date
    from .data_loader import PlayerIndex
    rows = (overrides or {}).get("minutes") or []
    if not rows:
        return {}
    c = c or config()
    if c["apply"] != "on":
        return {}
    inj = PlayerIndex({str(e.get("player_name")): e for e in (overrides or {}).get("players") or []})
    out = {}
    for e in rows:
        mine = inj.get(str(e["player_name"])) or {}
        rd = parse_return_date(mine.get("return_date"), e["player_name"])
        k = factor(e, c)
        days = limited_days(e, dates_of.get(str(e.get("nba_team") or "").upper()) or (), rd)
        if days and k != 1.0:
            out[str(e["player_name"])] = {d: k for d in days}
    return out
