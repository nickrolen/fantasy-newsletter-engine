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

and, with a move open (BN1, Nick 12-04: "Priority one is that ALL THE NUMBERS
ARE ACCURATE"), every day's cell WITH THE MOVE: the same cell (day_cell) built
from the move's own after-fill (move_days' day_after), never the base cell
and never "before -> after" text; a border says what the move changed that
day (move_border: "up" a start gained, "dn" a start lost, "bn" only the bench
changed); each week's total with the move and its net change; and the one-line
explanation of each positional day the move changes. Numbers come from ranges
(day_fill, move_days); every string is made here; the page prints.

    days_of(weeks)              the grid's weeks: [{"w", "label", "sub", "days"}]
    week_view(src, m, wk, ...)  one team's weeks, cells and totals
    moved_view(base, xs, ...)   the same weeks with a move applied (move_days)
    day_cell(x, today, dd)      ONE day's cell from its Day (the base grid's and
                                the with-the-move grid's, one definition)
    bench_count(x)              the "+N": players with a game left on the bench
    move_border(a, b)           "up" / "dn" / "bn" / "": what a move changed on a day

GG1 (12-30, modules/do_nothing.py; Nick: "what my lineup looks like over the next 3 weeks if I did nothing and made no
moves, and then what it would look like if I made ONLY this one move"): the grid on those two rosters, on Advice and on
the GM's cards alike. Two short lines a week: the starts and their change, and who comes and goes beside the win chance.

    nothing_view(src, m, ...)   the grid with no move: do nothing
    only_view(src, m, ...)      the grid with only this move, every returner's choices and what each redraws
    who_line / win_line         a week's second line
    choice_cards(cards, ...)    the returners' cards in words
"""

from __future__ import annotations

from datetime import date
from typing import Callable, Dict, List, Optional, Sequence

from .ranges import rng, SEATS
from .text import chance1, day_text as dmd, span_text as _span, signed1, printed1  # R4 (rule A.10): "Mon Dec 14", "Nov 30–Dec 13"

DOT = "·"
MINUS = "−"
DOW = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class GridError(RuntimeError):
    """A grid input is missing or inconsistent; named."""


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


def bench_count(x) -> int:
    """THE "+N" (Nick, 11-30): players with a game who sit -- the high end of
    the Day's idle (ranges.Day.idle). One definition: the cell's mark, the move
    grid's bench border and the GM's bench_before / bench_after read it."""
    return int(x.idle[1])


def mark_text(x) -> str:
    """The small mark under a day's starts: a positional day's "11 play . C
    empty", else the bench's "+N", else "" (and "" on a day without NBA games)."""
    if not x.nba:
        return ""
    if x.lost:
        return f"{rng(*x.count)} play {DOT} {seat_names(x.seats)} empty"
    return f"+{bench_count(x)}" if bench_count(x) else ""


def cell(src, m: str, d: date, today: date, dd: dict = None) -> dict:
    """One day's cell (the base grid): day_cell on the range source's Day."""
    return day_cell(src.day(m, d), today, dd)


def day_cell(x, today: date, dd: dict = None) -> dict:
    """One day's cell from its Day (ranges.day_fill's): its starts and marks;
    dd: the tap's detail ({"head", "lines"}: Team > Schedule's own strip_day
    lines), with who plays and the empty seats added. BN1: the with-the-move
    grid builds its cells here too, from the move's after-fill."""
    d = x.d
    c = {"iso": d.isoformat(), "dow": DOW[d.weekday()][0], "d": str(d.day), "today": d == today,
         "off": not x.nba, "kind": x.kind, "hole": bool(x.lost), "n": "", "em": "", "lo": x.starts[0]}
    if x.nba:
        c["n"] = rng(*x.starts)
        c["em"] = mark_text(x)
    aria = (f"{dmd(d)}: no NBA games" if not x.nba else
            f"{dmd(d)}: {c['n']} start"
            + ((f", {bench_count(x)} more with a game on the bench" if c["em"].startswith("+") else f", {c['em']}")
               if c["em"] else "")
            + (", light day" if x.light else ""))
    c["aria"] = aria
    lines = list((dd or {}).get("lines") or [])
    if x.nba:
        plays = list(x.sure) + [f"{p} (Q)" for p in x.maybe]
        extra = [["Play", rng(*x.count), ", ".join(plays) or "—"]]
        if not dd:
            extra += x.start_lines()
        sit = list(x.benched)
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
    # AR4: a package brings in several; name the ones who can play the seat (all of them if none
    # can), and the verb agrees ("A and B fill it")
    ins = [n for n in ins if set(positions(n)) & elig] or ins
    by = ins[0] if len(ins) == 1 else ("the move" if not ins else " and ".join(ins))
    s0, s1 = int(x["s"]), int(x["s"]) + int(x["delta"])
    verb = "fill" if len(ins) > 1 else "fills"
    return f"{x['n']} play, but {who} can fill a {seat} seat, so {s0} start. {by} {verb} it: {s1}."


def explain(x: dict, positions: Callable[[str], Sequence[str]]) -> str:
    """The one-line explanation of a positional day the move changes (AR1 s.2):
    "Mon Dec 14: 11 play, but only Towns can fill a C seat, so 9 start. Duren
    fills it: 10." From the fill's own seats; "" when the day isn't one."""
    r = _explain_reason(x, positions)
    return f"{dmd(x['d'])}: {r}" if r else ""


def merged_notes(xs: Sequence[dict], positions: Callable[[str], Sequence[str]]) -> List[str]:
    """explain()'s lines for a move's changed days, one line per REASON (K15,
    HC1 decision 4, folded into AR2): days whose explanation is the same after
    the day share one line, their days joined in order ("Mon Dec 14 and Sun
    Dec 27: 11 play, but only Towns can fill a C seat, so 9 start. Duren fills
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


BORDER_ARIA = {"up": "start gained", "dn": "start lost", "bn": "bench changed"}


def move_border(a, b) -> str:
    """BN1: what a move changed on one day, from the two Days (move_days'
    day_before and day_after), as the cell's one border:
        "up"  starts gained (the after starts above the before; a Q range
              compares its low end, then its high end)
        "dn"  starts lost
        "bn"  starts equal, but the bench changed: the cell's mark differs
              (the "+N" count, or a positional day's "N play . C empty")
        ""    nothing the cell shows changed.
    Starts and bench both changed: the start's colour."""
    sa, sb = tuple(a.starts), tuple(b.starts)
    if sa != sb:
        if sb[0] != sa[0]:
            return "up" if sb[0] > sa[0] else "dn"
        return "up" if sb[1] > sa[1] else "dn"
    if mark_text(a) != mark_text(b):
        return "bn"
    return ""


def moved_view(base: Sequence[dict], by_week: Dict[int, list], positions: Callable,
               base_day: Optional[Callable] = None, earlier_label=None) -> dict:
    """The base grid with a move applied: by_week {week: move_days rows for
    that week's grid days} (the same days, in order; each row carries its
    day_after Day). Returns {"weeks": [{"w", "label", "lead", "total",
    "change", "dir", "cells"}], "notes": [the explanation lines], "delta":
    {week: net starts}, "lo": {week: the sure starts with the move}}.

    Nick 12-10 ("Name it, split the totals"): earlier_label names the steps the
    move is priced after (a claim week's "Balanced's move", "the activation").
    Given with base_day, a week whose change against the roster as it is differs
    from the move's own net says both: "+1 starts (Balanced's move +1, this move
    +0)", so the grid's total and the card's own "same starts" never look like a
    contradiction. GD1: earlier_label may be a function of the week (the plan's
    own change differs week by week: "Wagner's return" from his window).

    BN1 (Nick, 12-04): EVERY cell is the with-the-move cell, day_cell on the
    row's day_after (its starts, its "+N", its fill, its hole): the base cell
    is never reused for a day the move reaches, and no cell shows before ->
    after. "mv" is move_border's ("up" / "dn" / "bn" / ""). A cell's tap
    detail is the with-the-move one; when it is the base cell's own, it is
    left out (the page shows the base grid's: one copy). The week's total is
    the with-the-move starts.

    BN1 decision 1 (Nick, 12-04): base_day(d) -> the base grid's own Day (the
    roster as it is: what "no move" shows). Given, every border and the week's
    change compare against it, so every cell that differs from the base grid
    is bordered and the change is exactly the with-the-move total minus the
    base total (a plan's activation included). Not given: against the row's
    day_before (the earlier steps). "delta" is always the move's own net
    starts (move_days' delta, against the earlier steps): the compare table's."""
    weeks, changed, delta, lo = [], [], {}, {}
    for wk in base:
        xs = by_week.get(int(wk["w"]))
        if xs is None or len(xs) != len(wk["cells"]):
            raise GridError(f"week {wk['w']}: the move's days do not match the grid's")
        cells, net, s0, s1, r0 = [], 0, 0, 0, 0
        for c, x in zip(wk["cells"], xs):
            if x["d"].isoformat() != c["iso"]:
                raise GridError(f"week {wk['w']}: the move's day {x['d']} is not the grid's {c['iso']}")
            a, b = x.get("day_before"), x.get("day_after")
            if a is None or b is None:
                raise GridError(f"week {wk['w']}: the move's day {x['d']} carries no day_before / day_after "
                                "(ranges.move_days'): its cell cannot be counted")
            if b.d != x["d"] or a.d != x["d"]:
                raise GridError(f"week {wk['w']}: the move's day {x['d']} carries another day's fill")
            ref = base_day(x["d"]) if base_day is not None else a
            if ref.d != x["d"]:
                raise GridError(f"week {wk['w']}: the base day for {x['d']} is another day's fill")
            dl = int(x["delta"])
            if dl != b.starts[0] - a.starts[0]:
                raise GridError(f"week {wk['w']}: the move's day {x['d']}: delta {dl} is not its fills' "
                                f"{b.starts[0] - a.starts[0]}")
            net += dl
            s0, s1, r0 = s0 + b.starts[0], s1 + b.starts[1], r0 + ref.starts[0]
            n = day_cell(b, None)
            n["today"] = bool(c.get("today"))         # the base cell's own today
            mv = move_border(ref, b)
            if mv:
                n["mv"] = mv
                n["aria"] = f"{n['aria']} ({BORDER_ARIA[mv]})"
            if n.get("dd") == c.get("dd"):
                n.pop("dd", None)               # the base grid's own detail (one copy in the page)
            elif n.get("dd"):
                n["dd"]["head"] = f"{n['dd']['head']} {DOT} with the move"
            cells.append(n)
            if dl:
                changed.append(x)
        delta[int(wk["w"])] = net
        lo[int(wk["w"])] = s0
        if base_day is not None and "lo" in wk and r0 != int(wk["lo"]):
            raise GridError(f"week {wk['w']}: the base days' starts {r0} are not the base grid's {wk['lo']}")
        ch = s0 - r0 if base_day is not None else net     # decision 1: against the grid shown
        chg = f"{_signed(ch)} " + ("start" if abs(ch) == 1 else "starts")
        lab = earlier_label(int(wk["w"])) if callable(earlier_label) else earlier_label    # GD1: per week
        if base_day is not None and lab and ch != net:     # Nick 12-10: the split
            chg += f" ({lab} {_signed(ch - net)}, this move {_signed(net)})"
        weeks.append({"w": wk["w"], "label": wk["label"], "lead": wk["lead"],
                      "total": f"{rng(s0, s1)} starts", "change": chg,
                      "dir": "up" if ch > 0 else "down" if ch < 0 else "", "cells": cells})
    return {"weeks": weeks, "notes": merged_notes(changed, positions), "delta": delta, "lo": lo}


def why_line(xs: Sequence[dict], *, noise: bool, pts: Optional[float] = None,
             starts: Optional[float] = None, counted: bool = True) -> str:
    """AR1 s.2, an option's one line of why, from the move's own days over the
    goal's weeks (move_days rows): within the noise of standing pat (the
    goal's own number is under advice_v2.FLAT_WIN) first; else the seat it
    fills on positional days and how many ("fills the empty C seat 2 times");
    else the net starts and the first day gained ("+1 start Thu Dec 17", "+3
    starts from Wed Dec 2"); else the starters' projected points ("same
    starts, +12 proj points"); else "". pts: the engine's points change over
    the same weeks (the move's dpts_grid or the goal's target_pts), used for the
    points clause when given, so the line agrees with the tiles (Nick, 11-30);
    else the fill's projected points, as before.
    MN1 (Nick's week-10 question, 12-10): starts, the engine's expected lineup
    starts change over the same weeks (None: not known), and counted, whether
    xs covers them (False: a week the grid doesn't show). "Same starts" is
    said only when the days counted it AND the engine agrees (its change
    rounds to 0.0); where the engine's starts differ, its expected starts are
    said instead; uncounted and unknown, the points alone."""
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
    ppts = f"{signed1(pts)} proj points" if printed1(pts) != 0 else ""        # DEC1: one decimal
    if starts is not None and round(float(starts), 1) != 0:
        s = round(float(starts), 1)
        est = f"{s:+.1f}".replace("-", MINUS) + " expected " + ("start" if abs(s) == 1.0 else "starts")
        return est + (f", {ppts}" if ppts else "")
    if not ppts:
        return ""
    return f"same starts, {ppts}" if (counted or starts is not None) else ppts


# =============================================================================
# GD1: two roster plans on the grid (the GM's move and trade cards; Advice's move rows read
# ranges.plan_days the same way)
# =============================================================================

def plan_weeks_of(wk_dates: Dict[int, Sequence[date]], weeks: Sequence[int], first_day: date) -> List[dict]:
    """The grid's weeks for a pricing card: [{"w", "label", "days"}] for each of
    `weeks`, its days from first_day (a week under way shows its rest, as
    days_of labels it: "Wk 9 . Dec 21-27 . rest"). A week with no day left is
    left out."""
    out = []
    for w in weeks:
        allds = list(wk_dates.get(int(w)) or [])
        ds = [d for d in allds if d >= first_day]
        if not ds:
            continue
        lab = f"Wk {int(w)} {DOT} {_span(allds[0], allds[-1])}" + (f" {DOT} rest" if ds[0] != allds[0] else "")
        out.append({"w": int(w), "label": lab, "days": ds})
    return out


def plan_view(src, m: str, weeks: Sequence[dict], before: Callable, after: Callable, today: date,
              positions: Callable, others: Sequence = (), memo: dict = None) -> dict:
    """THE CARD'S GRID (GD1; Nick 12-21: "I sure would like to see my games grid
    here"): team m over `weeks` (plan_weeks_of's), every cell the with-the-move
    cell on the AFTER plan's roster (day_cell, BN1), bordered where it differs
    from the BEFORE plan's (move_border), each week's total and its change: the
    look of Advice's "Your next 3 weeks . with the move" (moved_view itself).
    before / after: week -> (active, il) of a roster plan (ranges.plan_days).
    Every tap detail is kept on its cell (a card has no base grid to share one
    with). Returns {"weeks": [view weeks], "notes": the explanation lines,
    "delta": {week: net starts}, "rows": {week: plan_days rows}}."""
    from .ranges import plan_days
    base, by = [], {}
    for wk in weeks:
        rows = plan_days(src, m, before, after, wk["days"], others, memo)
        lo = sum(x["day_before"].starts[0] for x in rows)
        hi = sum(x["day_before"].starts[1] for x in rows)
        base.append({"w": wk["w"], "label": wk["label"], "lead": _lead(wk["days"]),
                     "total": f"{rng(lo, hi)} starts", "lo": lo,
                     "cells": [day_cell(x["day_before"], today) for x in rows]})
        by[int(wk["w"])] = rows
    a_of = {x["d"]: x["day_before"] for rows in by.values() for x in rows}
    mv = moved_view(base, by, positions, base_day=lambda d: a_of[d])
    for bw, w in zip(base, mv["weeks"]):
        for bc, c in zip(bw["cells"], w["cells"]):
            if "dd" not in c and bc.get("dd"):
                c["dd"] = bc["dd"]                 # the same players either way: the card keeps its own copy
    return {"weeks": mv["weeks"], "notes": mv["notes"], "delta": mv["delta"], "rows": by}


# =============================================================================
# GG1: do nothing, then only this move (modules/do_nothing.py's rosters and numbers)
# =============================================================================

NO_CHANGES = "No roster changes"
NO_MATCHUP = "No matchup"
LEAVE, DEFAULT, PICK = "Leave him in IL", "Default", "The engine\u2019s pick"
BLOCKED = "You can make no other moves until he is activated."
_NUM = {1: "one", 2: "two", 3: "three", 4: "four"}


def short_names(names) -> Dict[str, str]:
    """{name: his last name, or the whole name when two of them share it} (week_ahead.shorts, the hub's one rule)."""
    from .week_ahead import shorts
    return shorts(sorted(set(names)))


def who_line(before, after, short: Dict[str, str]) -> str:
    """Who comes and goes between two rosters (active, il): "Nurkic in \u00b7 Harper out"; a player put in an IL slot is
    "Wagner to IL"; "No roster changes" when nobody moves."""
    a0, i0, a1, i1 = set(before[0]), set(before[1]), set(after[0]), set(after[1])
    s = lambda ns: ", ".join(short.get(n, n) for n in sorted(ns, key=lambda n: short.get(n, n)))   # noqa: E731
    ins, to_il = a1 - a0, i1 - i0
    outs = (a0 | i0) - (a1 | i1)
    parts = [f"{s(x)} {w}" for x, w in ((ins, "in"), (outs, "out"), (to_il, "to IL")) if x]
    return f" {DOT} ".join(parts) or NO_CHANGES


def win_line(before: Optional[float], after: Optional[float] = None, *, one: bool = False) -> str:
    """"Win 43.8% \u2192 47.4%" (chances 0-1, one decimal); one: do nothing's own, "Win 43.8%"."""
    if before is None or (not one and after is None):
        return NO_MATCHUP
    pc = lambda x: chance1(round(100.0 * x, 9))           # the float drift off first, as win_change's printed1    # noqa: E731
    return f"Win {pc(before)}" + ("" if one else f" \u2192 {pc(after)}")


def win_change(before: Optional[float], after: Optional[float]) -> Optional[float]:
    """A win chance's change as printed beside the two (Nick 12-16: after minus before AS PRINTED), 0-1."""
    if before is None or after is None:
        return None
    return round(printed1(100.0 * after) - printed1(100.0 * before), 1) / 100.0


def _at(rosters: dict, w: int) -> tuple:
    v = rosters.get(str(int(w)))
    if v is None:
        v = rosters.get(int(w))
    if v is None:
        raise GridError(f"week {w} has no do-nothing roster")
    return tuple(v[0]), tuple(v[1])


def nothing_view(src, m: str, weeks: Sequence[dict], nothing: dict, today: date, others: Sequence = (),
                 memo: dict = None) -> List[dict]:
    """The grid with no move (do_nothing.pack_nothing's rosters and numbers): week_view's weeks, each with "who" (the
    posted moves that land that week) and "win"."""
    from .ranges import plan_days
    D = nothing["roster"]
    short = short_names([n for v in list(D.values()) + [nothing["now"]] for ns in v for n in ns])
    prev, out = tuple(tuple(x) for x in nothing["now"]), []
    for wk in weeks:
        w = int(wk["w"])
        d0 = _at(D, w)
        at = lambda _w, d0=d0: d0                                    # noqa: E731
        days = [x["day_before"] for x in plan_days(src, m, at, at, wk["days"], others, memo)]
        lo, hi = sum(x.starts[0] for x in days), sum(x.starts[1] for x in days)
        out.append({"w": wk["w"], "label": wk["label"], "lead": _lead(wk["days"]), "total": f"{rng(lo, hi)} starts",
                    "lo": lo, "cells": [day_cell(x, today) for x in days], "who": who_line(prev, d0, short),
                    "win": win_line(nothing["weeks"][str(w)]["wp"], one=True)})
        prev = d0
    return out


def only_rosters(nothing: dict, state: dict, weeks: Sequence[int]) -> Dict[int, tuple]:
    """{week: (active, il)} of one state (do_nothing.states): do nothing's rosters with its changes."""
    from ..advice_v2 import apply_diff
    return {w: (tuple(v[0]), tuple(v[1])) for w, v in apply_diff(nothing["roster"], state["r"], weeks).items()}


def only_view(src, m: str, weeks: Sequence[dict], nothing: dict, states: Sequence[dict], base: Sequence[dict],
              positions: Callable, adds: Sequence[str] = (), others: Sequence = (), memo: dict = None,
              capped: bool = False, own_detail: bool = False) -> dict:
    """THE GRID WITH ONLY THIS MOVE, compared with doing nothing: {"weeks": the default's weeks, "more": the weeks the
    other choices redraw (each once, _redraw), "states": [{"w": [per week, its place in weeks + more], "cards", "notes", "delta": {week: net
    starts}, "rows": {week: plan_days rows}}]}. states: do_nothing.states' (the first is the default); base:
    nothing_view's weeks; adds: the players the option brings in; own_detail: every cell keeps its tap's detail (a GM
    card has no base grid to share one with). Every cell, border and total is moved_view's own
    against the do-nothing day."""
    from .ranges import plan_days
    ws = [int(w["w"]) for w in weeks]
    names = [n for v in nothing["roster"].values() for ns in v for n in ns] + list(adds)
    names += [n for s in states for e in s["r"].values() for ns in e.values() for n in ns]
    short = short_names(names)
    pool, at, out = [], {}, []
    for s in states:
        rost = only_rosters(nothing, s, ws)
        places, by, notes, delta = [], {}, [], {}
        for wk, b in zip(weeks, base):
            w = int(wk["w"])
            d0, d1 = _at(nothing["roster"], w), rost[w]
            rows = plan_days(src, m, lambda _w, d0=d0: d0, lambda _w, d1=d1: d1, wk["days"], others, memo)
            by[w] = rows
            ref = {x["d"]: x["day_before"] for x in rows}
            mv = moved_view([b], {w: rows}, positions, base_day=lambda d, ref=ref: ref[d])
            notes += [n for n in mv["notes"] if n not in notes]
            delta[w] = mv["delta"][w]
            key = (w, d1)
            if key not in at:
                n0, n1 = nothing["weeks"][str(w)], s["weeks"][str(w)]
                v = dict(mv["weeks"][0], change=_signed(delta[w]), who=who_line(d0, d1, short),
                         win=win_line(n0["wp"], n1["wp"]))
                if own_detail:
                    for bc, c in zip(b["cells"], v["cells"]):
                        c.setdefault("dd", bc["dd"])
                at[key] = len(pool)
                pool.append(v)
            places.append(at[key])
        out.append({"w": places, "cards": choice_cards(s["cards"], adds, short, capped), "notes": notes,
                    "delta": delta, "rows": by})
    n = len(weeks)
    if out[0]["w"] != list(range(n)):
        raise GridError("the default's weeks are not the first drawn")
    return {"weeks": pool[:n], "more": [_redraw(pool[:n], w) for w in pool[n:]], "states": out}


def _redraw(weeks: Sequence[dict], w: dict) -> dict:
    """A week another choice redraws, as what it changes on the default's same week: {"of": its place, "total",
    "change", "dir", "who", "win", "cells": {place: the cell}} (only the days that differ: the choices ride in a lazy
    part and on a GM card, and most days are the same)."""
    k = next(i for i, x in enumerate(weeks) if x["w"] == w["w"])
    return {"of": k, **{f: w[f] for f in ("total", "change", "dir", "who", "win")},
            "cells": {str(i): c for i, (c, d) in enumerate(zip(w["cells"], weeks[k]["cells"])) if c != d}}


def pickup_len(days: int) -> str:
    """"2-week": how long a new player stays (14 days)."""
    return f"{max(1, round(int(days) / 7))}-week"


def pickup_tag(rental: Sequence, adds: Sequence[str]) -> str:
    """The short tag on a move's own row when the realistic plan cuts the new player inside the grid: "2-week pickup";
    with several players coming in, who: "Nurkic: 2-week pickup"."""
    short = short_names(adds)
    return ", ".join((f"{short.get(n, n)}: " if len(adds) > 1 else "") + f"{pickup_len(k)} pickup" for n, k in rental)


def _choice_words(c: dict, card: dict, adds: Sequence[str], short: Dict[str, str]) -> tuple:
    """(the button's line, its small line)."""
    first = card["choices"][0] is c
    lead = [DEFAULT] if first else []
    if c["kind"] == "leave":
        return LEAVE, DEFAULT if first else ""
    if c.get("pick"):
        lead.append(PICK if not lead else PICK[0].lower() + PICK[1:])
    if c["kind"] == "open":
        return "Activate him, nobody dropped", f" {DOT} ".join(lead)
    if c["kind"] == "swap":
        return f"Activate him, put {c['cut']} in IL", f" {DOT} ".join(lead)
    if not c.get("pick"):
        more = c.get("more")
        lead.append("Next closest" if more is None else
                    "About the same the rest of the season" if c.get("tied") or printed1(more) <= 0 else
                    f"Costs {printed1(more):,.1f} more points the rest of the season")
    who = short.get(c["cut"], c["cut"]) if c["cut"] in adds else c["cut"]
    return f"Activate him, cut {who}", f" {DOT} ".join(x for x in lead if x)


def choice_cards(cards: Sequence[dict], adds: Sequence[str], short: Dict[str, str], capped: bool = False) -> List[dict]:
    """One card per returner in the grid's weeks: {"title", "why" (why he can't be left in IL), "choices": [{"t", "s",
    "to", "on"}], "note"}: "Jalen Johnson can come off IL Mon Jan 18", then the choices as buttons."""
    out = []
    for c in cards:
        when = dmd(date.fromisoformat(c["day"]))
        why = ("" if not c["forced"] else
               "He is healthy by then, and a healthy player in IL blocks every other move, so this move needs him activated."
               if c["forced"] == "healthy" else "This move needs his IL slot.")
        on = c["choices"][c["on"]]
        note = ""
        if on["kind"] == "leave":
            note = BLOCKED if c["blocks"] else \
                f"He is tagged {c['tag']}, so your other moves stay open this week."
        elif on.get("days"):
            k = max(1, round(int(on["days"]) / 7))
            note = f"{short.get(on['cut'], on['cut'])} would be a {_NUM.get(k, str(k))}-week pickup."
        if capped:
            note = f"{note} Each choice is priced with your other returning players at their defaults.".strip()
        ch = []
        for i, x in enumerate(c["choices"]):
            t, s = _choice_words(x, c, adds, short)
            ch.append({"t": t, "s": s, "to": int(x["to"]), "on": i == c["on"]})
        out.append({"title": f"{c['player']} {'has to' if c['forced'] else 'can'} come off IL {when}", "why": why,
                    "choices": ch, "note": note})
    return out


def under_line(n_adds: int, joins: Optional[date], today: date) -> str:
    """Under the move: "1 add \u00b7 joins Mon Jan 4 \u00b7 compared with making no moves"."""
    uses = "No add" if n_adds == 0 else _plural(n_adds, "add")
    j = f" {DOT} joins {dmd(joins)}" if joins is not None and joins > today and n_adds else ""
    return f"{uses}{j} {DOT} compared with making no moves"
