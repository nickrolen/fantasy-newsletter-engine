"""
hub_v2/fit.py -- PF1: positional fit ahead, the engine side of Team > Roster's
line (claude/HANDOFF_PF1_POSITIONAL_FIT_2026-12-07.md s.1-2; the measure:
claude/POSITIONAL_FIT_BRAINSTORM_2026-11-29.md s.1). Nick, 11-29: "if my team
is light at one position, and its costing me real starts, I should know about
it." His decisions: shown any time it costs a start; the next 3 weeks.

THE NUMBERS ARE THE GRID'S. Every count here is ranges.positional_days over
the grid's own days (Team > Schedule's three weeks, grid.days_of): the line's
count is the sum of its "lost", and its dates are exactly the days the grid
marks "N play . C empty" (the cell's "hole": Day.lost > 0). Nothing is
recounted here (a source test pins it); the strings are made here.

    team_fit(src, m, days, *, route, market) -> dict or None

        {"line": "Light at C: 4 starts lost over the next 3 weeks (Mon Dec 14,
                  Thu Dec 17, Sat Dec 19, ...)",
         "lost": 4, "seats": [["C", 4]], "days": [iso, ...],
         "href": Team > Schedule on the first such day, its tap open,
         "fix": {"pos": ["C"], "n": 4, "text": "A C-eligible player would win
                 back all 4", "link": "Free agents at C", "href": Market >
                 Available filtered to that position}}
        None when nothing is lost (Nick: nothing when it costs nothing).

WHICH SEAT. A day's lost starts belong to its empty seats (Day.seats, the
fill's own open seats). On a day with more than 10 sure players, or exactly
as many empty seats as lost starts, each empty seat is one lost start. On a
day with fewer than 10 sure players and more seats open than starts lost (a
player sits, and some seat would be empty anyway), the lost starts go to the
open seats in the fill's seat order (PG, SG, SF, PF, C, G, F): the split only
names seats, the total is unchanged. The seat that costs the most comes
first; a tie in seat order.

WHAT WOULD FIX IT. For each position Market's filter offers (PG, SG, SF, PF,
C): a stand-in eligible at that position only (so at its seats and Util), who
plays every day the team plays, added by the same day_fill
(ranges.standin_days). Counted on the line's days: the starts he wins back.
The position that wins back the most is named (ties: every tied position,
"A PG- or SG-eligible player"), with Market > Available filtered to it.
"""

from __future__ import annotations

from datetime import date
from typing import List, Optional, Sequence
from urllib.parse import quote

from . import ranges
from .grid import dmd

ELLIPSIS = "…"
DOT = "·"
FIX_POSITIONS = ("PG", "SG", "SF", "PF", "C")       # Market's position filter (market.POSITIONS)
MAX_DATES = 3


class FitError(RuntimeError):
    """A positional-fit input is missing or inconsistent; named."""


def _seat_order() -> List[str]:
    from ..schedule_strength import SLOT_DEFINITIONS
    return [n for n, _e, _c in SLOT_DEFINITIONS]


def seat_split(rows: Sequence[dict]) -> List[list]:
    """[[seat, lost starts], ...] from positional_days' rows (lost > 0): the
    module docstring's rule; most first, then seat order. The counts sum to
    the rows' lost."""
    order = _seat_order()
    by: dict = {}
    for r in rows:
        k = int(r["lost"])
        seats = list(r["seats"])
        if k <= 0:
            continue
        if len(seats) < k:
            raise FitError(f"{r['d']}: {k} starts lost but only {len(seats)} empty seats {seats}")
        for s in sorted(seats, key=order.index)[:k]:
            by[s] = by.get(s, 0) + 1
    return [[s, n] for s, n in sorted(by.items(), key=lambda kv: (-kv[1], order.index(kv[0])))]


def _starts(n: int) -> str:
    return f"{n} start" + ("" if n == 1 else "s")


def line_text(split: Sequence[list], days: Sequence[date]) -> str:
    """"Light at C: 4 starts lost over the next 3 weeks (Mon Dec 14, Thu Dec 17,
    Sat Dec 19, ...)"; several seats: "Light at C: 3 starts lost and F: 1 over
    the next 3 weeks (...)"."""
    if not split:
        raise FitError("no seat to name")
    head = f"Light at {split[0][0]}: {_starts(split[0][1])} lost"
    rest = [f"{s}: {n}" for s, n in split[1:]]
    if rest:
        head += " and " + (", ".join(rest[:-1]) + " and " + rest[-1] if len(rest) > 1 else rest[0])
    ds = [dmd(d) for d in days[:MAX_DATES]] + ([ELLIPSIS] if len(days) > MAX_DATES else [])
    return f"{head} over the next 3 weeks ({', '.join(ds)})"


def _who(pos: Sequence[str]) -> str:
    """"A C-eligible player", "An SG-eligible player" (said "es-gee"), "A PG- or
    SG-eligible player"."""
    art = "An" if pos[0].startswith("S") else "A"
    if len(pos) == 1:
        return f"{art} {pos[0]}-eligible player"
    return f"{art} " + ", ".join(f"{p}-" for p in pos[:-1]) + f" or {pos[-1]}-eligible player"


def fix_text(pos: Sequence[str], n: int, total: int) -> str:
    """"A C-eligible player would win it back" (1 of 1), "... win back both"
    (2 of 2), "... win back all 4", "... win back 3 of them"."""
    who = _who(pos)
    if total == 1 and n == 1:
        return f"{who} would win it back"
    if n == total:
        return f"{who} would win back " + ("both" if n == 2 else f"all {n}")
    return f"{who} would win back {n} of them"


def best_fix(src, m: str, days: Sequence[date]) -> dict:
    """{"pos": [the positions that win back the most], "n": how many, "by":
    {position: starts won back}} over `days` (the line's days)."""
    by = {p: sum(x["gain"] for x in ranges.standin_days(src, m, p, days)) for p in FIX_POSITIONS}
    n = max(by.values())
    return {"pos": [p for p in FIX_POSITIONS if by[p] == n], "n": n, "by": by}


def market_href(pos: Sequence[str], range_key: Optional[str]) -> str:
    q = ([f"r={range_key}"] if range_key else []) + [f"pos={','.join(pos)}"]
    return "#/market?" + "&".join(q)


def team_fit(src, m: str, days: Sequence[date], *, market_range: Optional[str] = "next3") -> Optional[dict]:
    """The Roster line for team m over the grid's days (module docstring).
    market_range: the Market range the fix's link opens (None: Market's own
    default), only a range Market has."""
    rows = ranges.positional_days(src, m, days)
    hit = [r for r in rows if r["lost"]]
    if not hit:
        return None
    total = sum(int(r["lost"]) for r in hit)
    split = seat_split(hit)
    if sum(n for _s, n in split) != total:
        raise FitError(f"{m}: the seats' split {split} does not sum to {total}")
    ds = [r["d"] for r in hit]
    fx = best_fix(src, m, ds)
    if fx["n"] <= 0:
        raise FitError(f"{m}: {total} starts lost to positions, and no position wins any back")
    return {"line": line_text(split, ds), "lost": total, "seats": split, "days": [d.isoformat() for d in ds],
            "href": f"#/teams/{quote(m, safe='')}/schedule/{ds[0].isoformat()}",
            "fix": {"pos": list(fx["pos"]), "n": fx["n"], "text": fix_text(fx["pos"], fx["n"], total),
                    "link": "Free agents at " + " or ".join(fx["pos"]),
                    "href": market_href(fx["pos"], market_range)}}
