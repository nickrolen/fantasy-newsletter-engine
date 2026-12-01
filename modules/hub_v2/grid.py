"""
hub_v2/grid.py -- AR1 s.3: THE GRID, one component in two places (Market >
Advice and Team > Schedule's "Day by day"): each day's STARTS for a team over
the current fantasy week (its rest, as Team > Schedule has always shown it:
today on) and the next two, with

    light     4 or fewer of his players play (Day.light, hub.light_night_max)
    +N        N more with a game sit on the bench (Day.idle's high end, Team >
              Schedule's strip label; Nick, 11-30: tell a day of exactly 10
              from one with games left on the bench; it replaced "full")
    a seat empty by position
              starts < min(players who play, 10) (Day.lost, the positional-fit
              measure, ranges.positional_days): "11 play . C empty", the
              seat the exact fill left open (Day.seats), never guessed
    the Q     a questionable player's game that would change the starts:
              "9-10", the low end first; the tap says who
    off       no NBA games: blank

and, with a move open, each changed day's before -> after ("9->10"), its tag
("+1 fills C", "-1"), each week's total and change, and the one-line
explanation of each positional day the move changes. Numbers come from
ranges (day_fill, move_days); every string is made here; the page prints.

    days_of(weeks)              the grid's weeks: [{"w", "label", "sub", "days"}]
    week_view(src, m, wk, ...)  one team's weeks, cells and totals
    moved_view(base, xs, ...)   the same weeks with a move applied (move_days)
"""

from __future__ import annotations

from datetime import date
from typing import Callable, Dict, List, Optional, Sequence

from .ranges import rng, SEATS

DOT = "·"
ARROW = "→"
MINUS = "−"
DOW = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class GridError(RuntimeError):
    """A grid input is missing or inconsistent; named."""


def dmd(d: date) -> str:
    return f"{DOW[d.weekday()]} {d.month:02d}-{d.day:02d}"


def _span(a: date, b: date) -> str:
    if a.month == b.month:
        return f"{MON[a.month - 1]} {a.day}–{b.day}"
    return f"{MON[a.month - 1]} {a.day}–{MON[b.month - 1]} {b.day}"


def _signed(n: int) -> str:
    return f"+{n}" if n > 0 else (f"{MINUS}{abs(n)}" if n < 0 else "+0")


def _plural(n, one: str, many: str = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def seat_names(seats: Sequence[str]) -> str:
    """"C", "C, F": the distinct empty seats, in seat order."""
    out = []
    for s in seats:
        if s not in out:
            out.append(s)
    return ", ".join(out)


def seat_eligible(seat: str) -> frozenset:
    from ..schedule_strength import SLOT_DEFINITIONS
    for name, elig, _cap in SLOT_DEFINITIONS:
        if name == seat:
            return frozenset(elig)
    raise GridError(f"no seat named {seat!r} in schedule_strength.SLOT_DEFINITIONS")


# =============================================================================
# the weeks
# =============================================================================

def days_of(shown: Sequence[dict]) -> List[dict]:
    """The grid's weeks from schedule.shown_weeks (the rest of this week, the
    next two): [{"w", "label" ("Wk 7 . Nov 30-Dec 13"), "days": [date]}]."""
    out = []
    for x in shown:
        ds = list(x["_days"])
        lab = f"Wk {x['w']} {DOT} {_span(ds[0], ds[-1])}" + (f" {DOT} rest" if x["label"].endswith("rest") else "")
        out.append({"w": int(x["w"]), "label": lab, "days": ds})
    return out


def _lead(ds: Sequence[date]) -> int:
    """Blank cells before the first day, so each column is a weekday."""
    return ds[0].weekday() if ds else 0


def cell(src, m: str, d: date, today: date, dd: dict = None) -> dict:
    """One day's cell (the base grid): its starts and marks; dd: the tap's
    detail ({"head", "lines"}: Team > Schedule's own strip_day lines), with
    who plays and the empty seats added."""
    x = src.day(m, d)
    c = {"iso": d.isoformat(), "dow": DOW[d.weekday()][0], "d": str(d.day), "today": d == today,
         "off": not x.nba, "kind": x.kind, "hole": bool(x.lost), "n": "", "em": "", "lo": x.starts[0]}
    if x.nba:
        c["n"] = rng(*x.starts)
        if x.lost:
            c["em"] = f"{rng(*x.count)} play {DOT} {seat_names(x.seats)} empty"
        elif x.idle[1]:
            c["em"] = f"+{x.idle[1]}"
    aria = (f"{dmd(d)}: no NBA games" if not x.nba else
            f"{dmd(d)}: {c['n']} start"
            + ((f", {x.idle[1]} more with a game on the bench" if c["em"].startswith("+") else f", {c['em']}")
               if c["em"] else "")
            + (", light day" if x.light else ""))
    c["aria"] = aria
    lines = list((dd or {}).get("lines") or [])
    if x.nba:
        q = [p for p in x.started if p not in set(x.sure_started)]
        plays = list(x.sure) + [f"{p} (Q)" for p in x.maybe]
        extra = [["Play", rng(*x.count), ", ".join(plays) or "—"]]
        if not dd:
            extra.append(["Start", f"{len(x.sure_started)}" + (f"+{len(q)}" if q else ""),
                          ", ".join(list(x.sure_started) + [f"{p} (Q)" for p in q]) or "—"])
        sit = list(x.sitting)
        if sit:
            why = "no seat for his position" if x.lost else "over the 10"
            extra.append([f"Sit ({why})", str(len(sit)), ", ".join(sit)])
        if x.lost:
            extra.append(["Empty seats", str(len(x.seats)), seat_names(x.seats)])
        # Team > Schedule's own lines keep their order after who plays; its Idle line is the "Sit" above
        lines = extra + [ln for ln in lines if ln[0] not in ("Idle",)]
    c["dd"] = {"head": (dd or {}).get("head") or (f"{dmd(d)} {DOT} " + (_plural(x.nba, "NBA game") if x.nba
                                                                           else "no NBA games")),
               "lines": lines}
    return c


def week_view(src, m: str, weeks: Sequence[dict], today: date, dd_of: Callable = None) -> List[dict]:
    """One team's grid: per week {"w", "label", "lead", "total" ("43 starts"),
    "lo" (the sure total), "cells"}. dd_of(d) -> Team > Schedule's strip_day
    detail for that day, or None."""
    out = []
    for wk in weeks:
        cells = [cell(src, m, d, today, dd_of(d) if dd_of else None) for d in wk["days"]]
        lo = sum(src.day(m, d).starts[0] for d in wk["days"])
        hi = sum(src.day(m, d).starts[1] for d in wk["days"])
        out.append({"w": wk["w"], "label": wk["label"], "lead": _lead(wk["days"]), "total": f"{rng(lo, hi)} starts",
                    "lo": lo, "cells": cells})
    return out


# =============================================================================
# a move on the grid
# =============================================================================

def filled_seats(x: dict) -> List[str]:
    """The empty seats the move filled on day x (move_days' row): the seats
    open before and not after (multiset difference, seat order)."""
    after = list(x.get("seats_after") or [])
    out = []
    for s in x.get("seats") or []:
        if s in after:
            after.remove(s)
        else:
            out.append(s)
    return out


def moved_tag(x: dict) -> str:
    """"+1 fills C", "+1", "-1", "": a changed day's tag."""
    dl = int(x["delta"])
    if not dl:
        return ""
    f = filled_seats(x) if dl > 0 else []
    return _signed(dl) + (f" fills {seat_names(f)}" if f else "")


def _and(xs: Sequence[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _explain_reason(x: dict, positions: Callable[[str], Sequence[str]]) -> str:
    """The reason part of explain()'s line (everything after the day), or ""."""
    f = filled_seats(x) if int(x["delta"]) > 0 else []
    if not (x.get("lost") and f):
        return ""
    seat = f[0]
    elig = seat_eligible(seat)
    can = [n for n in x.get("plays") or [] if set(positions(n)) & elig]
    who = ("nobody" if not can else "only " + _and(can))
    ins = [n for n in x.get("ins") or []]
    by = ins[0] if len(ins) == 1 else ("the move" if not ins else " and ".join(ins))
    s0, s1 = int(x["s"]), int(x["s"]) + int(x["delta"])
    return f"{x['n']} play, but {who} can fill a {seat} seat, so {s0} start. {by} fills it: {s1}."


def explain(x: dict, positions: Callable[[str], Sequence[str]]) -> str:
    """The one-line explanation of a positional day the move changes (AR1 s.2):
    "Mon 12-14: 11 play, but only Towns can fill a C seat, so 9 start. Duren
    fills it: 10." From the fill's own seats; "" when the day isn't one."""
    r = _explain_reason(x, positions)
    return f"{dmd(x['d'])}: {r}" if r else ""


def merged_notes(xs: Sequence[dict], positions: Callable[[str], Sequence[str]]) -> List[str]:
    """explain()'s lines for a move's changed days, one line per REASON (K15,
    HC1 decision 4, folded into AR2): days whose explanation is the same after
    the day share one line, their days joined in order ("Mon 12-14 and Sun
    12-27: 11 play, but only Towns can fill a C seat, so 9 start. Duren fills
    it: 10."); a reason on one day reads exactly as explain()."""
    order, days = [], {}
    for x in xs:
        r = _explain_reason(x, positions)
        if not r:
            continue
        if r not in days:
            order.append(r)
            days[r] = []
        days[r].append(dmd(x["d"]))
    return [f"{_and(days[r])}: {r}" for r in order]


def moved_view(base: Sequence[dict], by_week: Dict[int, list], positions: Callable) -> dict:
    """The base grid with a move applied: by_week {week: move_days rows for
    that week's grid days} (the same days, in order). Returns {"weeks": [{"w",
    "label", "lead", "total", "change", "dir", "cells"}], "notes": [the
    explanation lines], "delta": {week: net starts}, "lo": {week: total after}}.
    A day the move doesn't change keeps the base cell; a changed one shows
    before -> after and its tag, "up" or "dn"."""
    weeks, changed, delta, lo = [], [], {}, {}
    for wk in base:
        xs = by_week.get(int(wk["w"]))
        if xs is None or len(xs) != len(wk["cells"]):
            raise GridError(f"week {wk['w']}: the move's days do not match the grid's")
        cells, net = [], 0
        for c, x in zip(wk["cells"], xs):
            if x["d"].isoformat() != c["iso"]:
                raise GridError(f"week {wk['w']}: the move's day {x['d']} is not the grid's {c['iso']}")
            dl = int(x["delta"])
            net += dl
            if not dl:
                # an unchanged day: the base cell, its detail left to the base grid's (one copy)
                cells.append({k: v for k, v in c.items() if k != "dd"})
                continue
            s0 = int(x["s"])
            n = dict(c)
            n.update({"n": f"{s0}{ARROW}{s0 + dl}", "em": moved_tag(x), "mv": "up" if dl > 0 else "dn",
                      "aria": f"{dmd(x['d'])}: {s0} to {s0 + dl} starts ({moved_tag(x)})"})
            lines = [["Start before", str(s0), ", ".join(x.get("started") or []) or "\u2014"],
                     ["Start with the move", str(s0 + dl), ", ".join(x.get("started_after") or []) or "\u2014"]]
            if x.get("lost_after"):
                lines.append(["Empty seats after", str(len(x.get("seats_after") or [])),
                              seat_names(x.get("seats_after") or [])])
            n["dd"] = {"head": (c.get("dd") or {}).get("head") or dmd(x["d"]), "lines": lines}
            cells.append(n)
            changed.append(x)
        delta[int(wk["w"])] = net
        lo[int(wk["w"])] = int(wk["lo"]) + net
        weeks.append({"w": wk["w"], "label": wk["label"], "lead": wk["lead"],
                      "total": f"{wk['lo'] + net} starts", "change": f"{_signed(net)} starts",
                      "dir": "up" if net > 0 else "down" if net < 0 else "", "cells": cells})
    return {"weeks": weeks, "notes": merged_notes(changed, positions), "delta": delta, "lo": lo}


def why_line(xs: Sequence[dict], *, noise: bool, pts: Optional[float] = None) -> str:
    """AR1 s.2, an option's one line of why, from the move's own days over the
    goal's weeks (move_days rows): within the noise of standing pat (the
    goal's own number is under advice_v2.FLAT_WIN) first; else the seat it
    fills on positional days and how many ("fills the empty C seat 2 times");
    else the net starts and the first day gained ("+1 start Thu 12-17", "+3
    starts from Wed 12-02"); else the starters' projected points ("same
    starts, +12 proj points"); else "". pts: the engine's points change over
    the same weeks (the move's dpts_grid or the goal's target_pts), used for the
    points clause when given, so the line agrees with the tiles (Nick, 11-30);
    else the fill's projected points, as before."""
    if noise:
        return "no clear gain over standing pat"                  # HC1 K12
    fills: Dict[str, int] = {}
    for x in xs:
        if int(x["delta"]) > 0 and x.get("lost"):
            for s in filled_seats(x):
                fills[s] = fills.get(s, 0) + 1
    if fills:
        seat, k = max(fills.items(), key=lambda kv: (kv[1], kv[0]))
        return f"fills an empty {seat} seat " + ("once" if k == 1 else f"{k} times")
    net = sum(int(x["delta"]) for x in xs)
    gained = [x["d"] for x in xs if int(x["delta"]) > 0]
    if net > 0 and gained:
        if net == 1 and len(gained) == 1:
            return f"+1 start {dmd(gained[0])}"
        return f"{_signed(net)} " + ("start" if abs(net) == 1 else "starts") + f" from {dmd(gained[0])}"
    if net:
        return f"{_signed(net)} " + ("start" if abs(net) == 1 else "starts")
    if pts is None:
        pts = sum(float(x.get("pts") or 0.0) for x in xs)
    if round(pts) != 0:
        return f"same starts, {_signed(int(round(pts)))} proj points"
    return ""
