"""
gm_price.py -- any moves, priced on demand: the GM agent's first tool
(claude/HANDOFF_G1_GM_ENGINE_TOOLS_2026-11-30.md s.1; GM_AGENT_BRAINSTORM s.3).

    parse(text, managers) -> Request          the grammar below (refuses with the reason)
    price_request(inputs, req, ...)           PURE: the numbers, on MondayInputs
    price_live(base, text, now=None)          the files -> price_request -> the grid
    summary_text(result)                      the short text (an issue comment, a chat)

The question it answers: for one manager, what does this set of moves do,
against standing pat, from the roster as it stands now (the ledger's pending
chat claims applied at their windows, as the nightly does). READ-ONLY: it
writes nothing anywhere.

THE GRAMMAR (one line; steps separated by ";", priced in order):

    Nick: +Immanuel Quickley -Pascal Siakam
    Nick: +Okongwu -Garland; +Quickley -Siakam           step 2 priced after step 1
    Nick: +Jalen Smith -Miles Bridges claim              a chat claim: joins next Monday,
                                                         uses this week's add (rule 7)
    Nick: +Jalen Smith -Miles Bridges claim week 9       LC1: a chat claim joining a later Monday
                                                         (week 9's), posted during week 8: uses a
                                                         week-8 add. N = the move's first week + 1
                                                         or + 2 (Advice's claim weeks); `claim wk 9`
                                                         too. Every claim in a request joins one
                                                         Monday, and the later claims come last.
    Nick: +Bane IL+Edwards                               Edwards into an open IL slot, add Bane
    Nick: +Bane -Edwards IL+Haliburton                   drop the IL occupant, Haliburton into his slot
    Nick: +Chet Holmgren to IL                           AR3: an injured free agent straight into an
                                                         IL slot open at the window, no drop
    Nick: +Chet Holmgren to IL claim                     the same as a chat claim (eligible on the
                                                         joining Monday: rule 2)
    Nick: hold Banchero                                  keep a returner in IL at this window
    Nick: hold Banchero week 9; +da Silva -Siakam claim week 9
                                                         S8: keep him in IL at week 9's window (the
                                                         request's later claim week), the claim priced
                                                         on that; only with a claim joining that week
    Nick: +Quickley -Siakam; weeks 7-9                   the weeks to report (default: the next 3)
    Nick: IL-Jalen Johnson -Franz Wagner                 GM6: an activation with the drop he names, against
                                                         the plan's own; on its own (one step, no claim)
    Nick: +Bane -Edwards claim; without entry 3          GM6: priced as if his ledger entry 3 (a plan that
                                                         no longer holds) weren't there; nothing is written

A step's parts are the move ledger's (+add, -drop, IL+player), parsed by
move_ledger.parse itself; an IL- without a named drop is not a step (the
activation is the plan's own: "hold" keeps a returner in IL instead). Names resolve through the ledger's
resolver (move_ledger.resolve_name: PlayerIndex, then a unique last name),
never plain string equality.

THE CHECKS (refused with the reason, nothing priced): an unknown or
ambiguous name; a stash ("+X to IL") with no IL slot open at the window
after the plan's activation step, or whose add is not IL-eligible there
(rule 2: his Yahoo tag now for a Monday move; for a claim the plan's rule
on the joining Monday, an injury entry out that whole week); an add who is not a free agent for the window (on a roster,
reserved by anyone's chat claim -- rule 10 --, added or dropped by an earlier
step, or not priceable: not in PLAYERLIST); a drop not on his roster as of
the window; no adds left in the budget week the move uses (rules 6-7: the
ledger's counter, move_ledger.adds_used via advice_live.build); an IL
placement for a player not IL-eligible at that window (rule 2: his Yahoo tag
for a Monday move, the plan's own rule for a chat move -- advice's); an IL
slot or an active spot over capacity (rules 1 and 15); a Monday move while a
player who is not IL-eligible sits in an IL slot (rule 3); a later step that
undoes an earlier one (advice's "never undo"). The same functions the ledger
and advice use; none is copied.

HOW IT IS PRICED (one definition each; nothing recounted):
  a Monday move   advice_v2.price on the run's inputs (the horizon's two
                  weeks: win chance, title odds by race, points), then
                  advice_v2.apply_step for the next step -- exactly how
                  Advice's plan prices its steps, so a step's numbers equal
                  Advice's for the same move on the same state;
  every reported week   advice_goals.plan_weeks on the plan with the step
                  against the plan without it (the same draws, seed and
                  common random numbers: the goals' per-week numbers);
  a chat claim    advice_goals.claim_inputs pointed at next Monday's week,
                  with the Monday steps before it as its baseline (AG3a's
                  claim pricing: the claim joins at its window and costs
                  nothing before it), then the same pricer;
  a later claim   (LC1, `claim week N`) the same branch pointed at week N:
                  claim_inputs with the moves made now as its baseline (on
                  a chat horizon too), its adds week N-1's as the ledger
                  counts them (advice_live.adds_left, pending claims
                  included; Checks.adds_left) -- or, when week N-1 is the
                  week the moves made now spend, the adds left after them;
  hold            the roster plan rebuilt with the returner kept in IL at
                  this window ("il_keep" for a mid-week returner, which allows
                  other moves; "il_hold" for one back at the window, which the
                  engine prices as no move at all there), measured like a move
                  (advice_v2._price_base / _measure);
  a later hold    (S8, `hold X week K` with a claim joining week K) the same
                  _hold_step on the claim's inputs (claim_inputs pointed at
                  week K, whose first window IS week K's): "il_keep" for a
                  returner still out at week K's Monday (back mid-week K; the
                  claims are then priced on that roster, its activation drop
                  gone). One back by week K's window is refused: a healthy
                  player left in an IL slot blocks every move of his there
                  (rule 3), so the week-K claims could not be applied and would
                  carry to the next window (rule 16);
  the whole plan  every step's known moves at once, against standing pat:
                  the steps' per-week changes sum to it (telescoping, H53).
                  With a claim joining a later Monday, its title and Playoff
                  Champion odds are the steps' sum (steps_odds; S8 job 3, 12-04),
                  each step by its own pricer; the run-horizon measure stays as
                  total.odds_run_horizon.
  THE NOISE: the nightly's rules, both reported, never a gain inside them:
  advice_v2.FLAT_WIN (the horizon's two weeks' |change| under 0.5%: Advice
  ranks it on points) and the goals' bar (advice_goals.NoiseRules: z x the
  paired SE, at least the floor, + per_week for a later week).
  THE ODDS: title odds = P(League Champion) change (Priced.title_odds);
  Playoff Champion odds = dT_po / playoff_weight (only the bracket weeks'
  points move it: the stakes carry no regular-season seeding term); the Cup
  is not priced (advice_goals: GoalNotPriced).

THE GRID (live only): Team > Schedule's day (hub_v2.ranges.day_fill on
ranges.Moved views of the hub's Availability) before and after, per reported
day from the move's first day: starts, light and overflow days, and the
empty seats by the seat's name (schedule_strength.fill_daily_lineup_detail's
open capacity, the same exact fill). A claim changes only the days from its
window.
"""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Mapping, Optional, Sequence

GRAMMAR = ("<Manager>: +<add> [-<drop>] [IL+<player>] [claim [week N]] | +<add> to IL [claim [week N]]; "
           "<next step>; ... "
           "[; hold <player> [week N]] [; weeks N-M]")
FORMS = (
    "Nick: +<add> -<drop>",
    "Nick: +<add> -<drop>; +<add> -<drop>   (steps, in order)",
    "Nick: +<add> -<drop> claim   (a chat claim: joins next Monday, uses this week's add)",
    "Nick: +<add> -<drop> claim week 9   (a chat claim joining week 9's Monday, posted during week 8: a week-8 "
    "add; the move's first week + 1 or + 2; last in the request)",
    "Nick: +<add> IL+<player>   (into an open IL slot)",
    "Nick: +<add> -<IL occupant> IL+<player>",
    "Nick: +<add> to IL   (an injured free agent straight into an open IL slot, no drop; add `claim` for a chat claim)",
    "Nick: hold <player>   (keep a returner in IL at this window; first)",
    "Nick: hold <player> week 9; +<add> -<drop> claim week 9   (keep a returner in IL at the later claim's "
    "window, the claim priced on that; first, and only with a claim joining that week)",
    "Nick: IL-<player> -<drop>   (an activation with the drop you name, on its own)",
    "Nick: <steps>; without entry 3   (as if your ledger entry 3 weren't there)",
    "Nick: <steps>; weeks 7-9   (the weeks to report; default the next 3)",
)
HEAD_RE = re.compile(r"^\s*(?P<mgr>[A-Za-z][A-Za-z .'-]*?)\s*:\s*(?P<rest>.*)$")
WEEKS_RE = re.compile(r"^weeks?\s+(?P<a>\d{1,2})(?:\s*[-\u2013]\s*(?P<b>\d{1,2}))?$", re.I)
WITHOUT_RE = re.compile(r"^without\s+entry\s+(?P<n>[1-9]\d{0,3})$", re.I)            # GM6
HOLD_RE = re.compile(r"^hold\s+(?P<names>\S.*?)(?:\s+(?:week|wk)\s*(?P<wk>\d{1,2}))?$", re.I)   # S8: hold X week N
CLAIM_RE = re.compile(r"^(?P<body>.*?\S)\s+claim(?:\s+(?:week|wk)\s*(?P<wk>\d{1,2}))?$", re.I)   # LC1: claim week N
from .move_ledger import TO_IL_RE                     # AR3: "+X to IL" (S5: the ledger's one pattern)
SELF_IL_RE = re.compile(r"^\+\s*(?P<a>\S.*?)\s+IL\+\s*(?P<b>\S.*?)$", re.I)
REPORT_WEEKS = 3                  # the default: the next 3 weeks, AR1's grid


class PriceRefused(ValueError):
    """The request cannot be priced; the message says why (and the forms when
    it is the grammar)."""


def forms_text() -> str:
    return "Accepted forms:\n" + "\n".join(f"- `{f}`" for f in FORMS)


def _refuse(why: str, forms: bool = False) -> PriceRefused:
    return PriceRefused(why + (f"\n\n{forms_text()}" if forms else ""))


# =============================================================================
# the grammar
# =============================================================================

@dataclass(frozen=True)
class StepSpec:
    kind: str                     # "move" | "hold" | "activate" (GM6: hold = (the player,), drop = the drop)
    add: Optional[str] = None     # names AS TYPED
    drop: Optional[str] = None
    to_il: Optional[str] = None
    claim: bool = False
    hold: tuple = ()
    text: str = ""
    stash: bool = False           # AR3: "+X to IL" (add X straight into an open IL slot, no drop)
    claim_week: Optional[int] = None  # LC1: "claim week N" (joins week N's Monday); None: plain claim or none
    hold_week: Optional[int] = None   # S8: "hold X week N" (in IL at the later claim week N's window); None: this window


@dataclass(frozen=True)
class Request:
    manager: str
    steps: tuple                  # StepSpec, in order
    weeks: Optional[tuple]        # (first, last) as typed, or None (the default)
    text: str
    without: Optional[int] = None  # GM6: "without entry N"


def _manager(typed: str, managers) -> str:
    hit = [m for m in managers if m.casefold() == typed.strip().casefold()]
    if not hit:
        raise _refuse(f"{typed.strip()!r} is not a manager ({', '.join(managers)}).", forms=True)
    return hit[0]


def parse(text: str, managers) -> Request:
    """The request's parsed form, names AS TYPED. Raises PriceRefused."""
    from . import move_ledger as ml
    if not isinstance(text, str) or not text.strip():
        raise _refuse("An empty request.", forms=True)
    if "\n" in text.strip():
        raise _refuse("One request, on one line.", forms=True)
    m = HEAD_RE.match(text)
    if not m:
        raise _refuse(f"{text.strip()!r}: start with the manager and a colon.", forms=True)
    mgr = _manager(m["mgr"], managers)
    steps, weeks, without = [], None, None
    for seg in [s.strip() for s in m["rest"].split(";")]:
        if not seg:
            raise _refuse(f"{text.strip()!r}: an empty step between semicolons.", forms=True)
        w = WEEKS_RE.match(seg)
        if w:
            if weeks is not None:
                raise _refuse("The weeks are given twice.", forms=True)
            a = int(w["a"])
            b = int(w["b"]) if w["b"] else a
            if b < a:
                raise _refuse(f"weeks {a}-{b}: the last week is before the first.", forms=True)
            weeks = (a, b)
            continue
        wo = WITHOUT_RE.match(seg)                      # GM6
        if wo:
            if without is not None:
                raise _refuse("One entry can be left out, once.", forms=True)
            without = int(wo["n"])
            continue
        h = HOLD_RE.match(seg)
        if h:
            names = tuple(x.strip() for x in h["names"].split(",") if x.strip())
            if not names:
                raise _refuse(f"{seg!r} names no player.", forms=True)
            steps.append(StepSpec("hold", hold=names, text=seg,
                                  hold_week=int(h["wk"]) if h["wk"] else None))
            continue
        c = CLAIM_RE.match(seg)
        body, claim = (c["body"], True) if c else (seg, False)
        cw = int(c["wk"]) if c and c["wk"] else None    # LC1
        t = TO_IL_RE.match(body.strip())
        if t:                                           # AR3: the honest stash
            steps.append(StepSpec("move", add=t["add"].strip(), claim=claim, text=seg, stash=True, claim_week=cw))
            continue
        try:
            p = ml.parse(f"{mgr} move: {body}", managers)
        except ml.EntryRefused as e:
            s2 = SELF_IL_RE.match(body.strip())
            if s2 and s2["a"].strip().casefold() == s2["b"].strip().casefold() and "to IL`" not in str(e):
                raise _refuse(f"{seg!r}: {e}. To put an added free agent straight into an open IL slot (no "
                              f"drop), write `+{s2['a'].strip()} to IL`.", forms=True) from None
            raise _refuse(f"{seg!r}: {e}", forms=True) from None
        if p["il_activate"] and p["drop"] and not p["add"] and not p["il_place"] and not claim:   # GM6
            steps.append(StepSpec("activate", hold=(p["il_activate"][0],), drop=p["drop"][0], text=seg))
            continue
        if p["il_activate"]:
            raise _refuse(f"{seg!r}: IL- is not a step here. The plan activates a returner itself; to keep "
                          "him in IL this week write `hold <player>`.", forms=True)
        if not p["add"]:
            raise _refuse(f"{seg!r}: every step adds a player (the engine prices adds; a drop or an IL "
                          "placement alone is not priced).", forms=True)
        steps.append(StepSpec("move", add=p["add"][0], drop=(p["drop"] or [None])[0],
                              to_il=(p["il_place"] or [None])[0], claim=claim, text=seg, claim_week=cw))
    if not steps:
        raise _refuse(f"{text.strip()!r}: nothing to price (no move and no hold).", forms=True)
    if len(steps) > 1 and any(s.kind == "activate" for s in steps):       # GM6
        raise _refuse("An activation with a named drop is priced on its own.", forms=True)
    holds = [k for k, s in enumerate(steps) if s.kind == "hold"]
    if len(holds) > 1:
        raise _refuse("One hold per request (name every returner in it: `hold A, B`).", forms=True)
    if holds and holds[0] != 0:
        raise _refuse("A hold is decided at the window before any move: put it first.", forms=True)
    hw = steps[holds[0]].hold_week if holds else None
    if hw is not None:                                  # S8: a hold at a later claim's window
        if not any(s.kind == "move" and s.claim for s in steps):
            raise _refuse(f"A hold at week {hw}'s window is priced with a claim for that week "
                          f"(`hold <player> week {hw}; +<add> -<drop> claim week {hw}`); for this window write "
                          "`hold <player>`.", forms=True)
        other = sorted({int(s.claim_week) for s in steps if s.kind == "move" and s.claim_week is not None} - {hw})
        if other:
            raise _refuse(f"The hold is at week {hw}'s window and the claim joins week {other[0]}: a hold is "
                          f"priced at its claim's window (`hold <player> week {other[0]}`).", forms=True)
    seen_claim = seen_week = False
    named = set()
    for s in steps:
        if s.kind != "move":
            continue
        if s.claim_week is not None:
            seen_week = True
            named.add(int(s.claim_week))
        elif seen_week:
            raise _refuse("A claim for a later Monday (`claim week N`) comes last: put the moves made now, and "
                          "any plain `claim`, before it.", forms=True)
        if s.claim:
            seen_claim = True
        elif seen_claim:
            raise _refuse("A Monday move cannot follow a claim (the claim joins next Monday): put the Monday "
                          "moves first.", forms=True)
    if len(named) > 1:
        raise _refuse(f"Every claim in one request joins the same Monday (weeks {', '.join(map(str, sorted(named)))} "
                      "named): price them separately.", forms=True)
    return Request(mgr, tuple(steps), weeks, text.strip(), without)


def format_request(req: Request) -> str:
    """The canonical text (parse(format_request(r)) == r, names as typed)."""
    parts = []
    for s in req.steps:
        if s.kind == "hold":
            parts.append("hold " + ", ".join(s.hold) + (f" week {s.hold_week}" if s.hold_week is not None else ""))
            continue
        if s.kind == "activate":
            parts.append(f"IL-{s.hold[0]} -{s.drop}")
            continue
        cl = (" claim" + (f" week {s.claim_week}" if s.claim_week is not None else "")) if s.claim else ""
        if s.stash:
            parts.append(f"+{s.add} to IL" + cl)
            continue
        x = [f"+{s.add}"] + ([f"-{s.drop}"] if s.drop else []) + ([f"IL+{s.to_il}"] if s.to_il else [])
        parts.append(" ".join(x) + cl)
    if req.without is not None:
        parts.append(f"without entry {req.without}")
    if req.weeks:
        a, b = req.weeks
        parts.append(f"weeks {a}" if a == b else f"weeks {a}-{b}")
    return f"{req.manager}: " + "; ".join(parts)


# =============================================================================
# resolving a step against the inputs (the checks)
# =============================================================================

@dataclass
class Checks:
    """What the live layer knows beyond the inputs (all optional; the fixture
    league passes none): universe -- every NBA player name the ledger
    resolves adds among (move_ledger.World.universe); why_not(name) -> the
    reason a resolved name is not in the pool (reserved by whose claim, whose
    roster, not in PLAYERLIST), or None; used(week) -> {manager: [players]}
    for the budget week (move_ledger.adds_used); also_wanted(manager, add) ->
    [(manager, where)] from the latest Advice; adds_left(week) -> {manager:
    adds left in budget week `week` as things stand} (LC1: the ledger's one
    counter, advice_live.adds_left, pending claims included) -- needed for a
    later claim whose budget week is not the week the moves made now spend."""
    universe: Optional[Sequence[str]] = None
    why_not: Optional[Callable] = None
    used: Optional[Callable] = None
    also_wanted: Optional[Callable] = None
    adds_left: Optional[Callable] = None


def _resolve(typed: str, names, where: str) -> str:
    from . import move_ledger as ml
    try:
        return ml.resolve_name(typed, names, where)
    except ml.EntryRefused as e:
        raise _refuse(str(e) + ".") from None


def _who(typed: str, inputs, checks: Checks, where: str) -> str:
    names = list(checks.universe) if checks.universe else list(dict.fromkeys(
        list(inputs.projections) + list(inputs.pool)))
    return _resolve(typed, names, where)


def _hit(name: str, names) -> Optional[str]:
    from .data_loader import PlayerIndex
    return PlayerIndex({n: n for n in names}).canonical(name)


def _owner(inputs, name: str) -> Optional[str]:
    for m, st in inputs.managers.items():
        if _hit(name, st.roster()) is not None:
            return m
    return None


def resolve_move(cur, manager: str, spec: StepSpec, done: Sequence[dict], checks: Checks,
                 *, budget_week: int, window: str, chat: bool, settings) -> tuple:
    """(advice_v2.Move, notes) for one step on `cur` (the inputs after the
    earlier steps), every check passed, or PriceRefused. done: the earlier
    steps' {"add", "drop", "to_il", "step"} (full names)."""
    from . import advice_v2 as av
    st = cur.managers[manager]
    notes = []
    # -- the add: a free agent for the window
    add = _who(spec.add, cur, checks, "(+add)")
    pool_hit = _hit(add, cur.pool)
    if pool_hit is None:
        for d in done:
            if d.get("add") and _hit(add, [d["add"]]):
                raise _refuse(f"{add}: step {d['step']} already adds him.")
            if d.get("drop") and _hit(add, [d["drop"]]):
                raise _refuse(f"{add}: step {d['step']} drops him; a step never re-adds a player an earlier "
                              "step dropped (advice's rule: never undo a step).")
        if _hit(add, cur.reserved) is not None:
            why = checks.why_not(add) if checks.why_not else None
            raise _refuse(why or f"{add} is reserved by a chat claim (rule 10): not a free agent.")
        own = _owner(cur, add)
        if own is not None:
            raise _refuse(f"{add} is on {own}'s roster as of the {window} window.")
        why = checks.why_not(add) if checks.why_not else None
        raise _refuse(why or f"{add} is not a free agent the engine can price for the {window} window.")
    add = pool_hit
    # -- the budget (rules 6-7: the week the move is made in)
    if st.adds_left <= 0:
        used = (checks.used(budget_week) or {}).get(manager, []) if checks.used else []
        extra = [d["add"] for d in done if d.get("add")]
        names = ", ".join(list(used) + extra)
        raise _refuse(f"{manager} has no adds left in week {budget_week}"
                      + (f" ({names})" if names else "") + ": the league's limit is 3 a week, counted in "
                      "the week a move is made (rules 6-7).")
    step = av.activation_step(cur, manager)
    R, IL, back = av.after_step(st, step)
    if spec.stash:
        return _resolve_stash(cur, manager, add, R, IL, step, window=window, chat=chat), notes
    # -- the drop: on his roster as of the window
    drop = None
    if spec.drop:
        try:
            drop = _resolve(spec.drop, list(R) + list(IL) + list((step or {}).get("drops") or []),
                            f"(-drop, {manager}'s roster)")
        except PriceRefused:
            who = _who(spec.drop, cur, checks, "(-drop)")
            raise _refuse(f"{who} is not on {manager}'s roster as of the {window} window.") from None
        if step and drop in step["drops"]:
            raise _refuse(f"{drop}: the plan's activation step drops him at this window already "
                          f"({', '.join(av.step_stays(step))} back).")
        if drop in back:
            raise _refuse(f"{drop} is back at this window (the plan activates him); dropping him there is not "
                          "priced. Hold him (`hold {drop}`) or drop someone else.")
        for d in done:
            if d.get("add") == drop or d.get("to_il") == drop:
                raise _refuse(f"{drop}: step {d['step']} adds or places him; a later step never undoes an "
                              "earlier one.")
        if drop in cur.locked.get(manager, frozenset()):
            raise _refuse(f"{drop} is locked by an earlier step (a returner it activates, or its IL "
                          "follow-up).")
    # -- the IL placement (rule 2)
    to_il = None
    if spec.to_il:
        try:
            to_il = _resolve(spec.to_il, list(R), f"(IL+, {manager}'s active roster)")
        except PriceRefused:
            who = _who(spec.to_il, cur, checks, "(IL+)")
            raise _refuse(f"{who} is not on {manager}'s active roster as of the {window} window.") from None
        if to_il == drop:
            raise _refuse(f"{to_il} is both dropped and placed in IL.")
        if not (cur.il_ok(to_il) or chat and _tagged(cur, to_il)):
            raise _refuse(f"{to_il} is not IL-eligible at the {window} window (tag {cur.status(to_il)}; rule 2: "
                          f"{_rule2(chat)}).")
    # -- capacity (rules 1 and 15) and the move's kind
    active_after = len(R) + 1 - (1 if drop in R else 0) - (1 if to_il else 0)
    il_after = len(IL) + (1 if to_il else 0) - (1 if drop in IL else 0)
    if active_after > st.active_capacity:
        raise _refuse(f"{manager} would have {active_after} active players ({st.active_capacity} allowed; "
                      "rules 1 and 15): drop an active player or name an IL placement.")
    if il_after > st.il_capacity:
        raise _refuse(f"{manager} would have {il_after} in IL slots ({st.il_capacity} allowed).")
    if to_il and drop and drop in R:
        raise _refuse("An IL placement with an active drop is two moves: write them as two steps.")
    kind = ("il_swap" if to_il and drop else "il_add" if to_il else "add_drop" if drop else "add_open")
    # -- rule 3: a Monday move while a healthy player sits in an IL slot
    if not chat:
        from .move_ledger import tag_il_eligible        # rule 2's one definition (Yahoo's tag now)
        healthy = [n for n in IL if n != drop and not tag_il_eligible(cur.statuses.get(n, "HEALTHY"))]
        if healthy:
            raise _refuse(f"{', '.join(healthy)} sits in an IL slot and is not IL-eligible in Yahoo now "
                          f"(tag {', '.join(cur.status(n) for n in healthy)}): while he does, no roster move "
                          "can be made at all (rule 3).")
    if drop is not None and drop in av.protected_for(cur, manager, settings):
        notes.append(f"{drop} is one of {manager}'s protected keepers by keep chance: Advice never drops him.")
    return av.Move(manager, kind, add, drop=drop, to_il=to_il), notes


def _tagged(cur, name: str) -> bool:
    """IL2 (Nick, 2027-01-01): an IL-eligible tag now is enough for a claim the manager asks for, a roster player's or a
    free agent's. What Advice suggests by itself stays stricter (av.stash_eligible, av.chat_il_eligible: still out then)."""
    from .move_ledger import tag_il_eligible
    return tag_il_eligible(cur.statuses.get(name, "HEALTHY"))


def _rule2(chat: bool) -> str:
    return "he needs an O, OFS, Q or D tag now" + (", or an injury entry out for that whole week" if chat else "")


def _resolve_stash(cur, manager: str, add: str, R, IL, step, *, window: str, chat: bool):
    """AR3: "+X to IL" -- the add straight into an IL slot open at the window
    (after the plan's activation step), no drop. Refused when no slot is open,
    when he is not IL-eligible (rule 2, IL2: his tag now; for a claim an injury
    entry out for the whole joining week does too, as the ledger takes it), and
    for a Monday move while a healthy player sits in an IL slot (rule 3)."""
    from . import advice_v2 as av
    st = cur.managers[manager]
    if len(IL) >= st.il_capacity:
        back = list((step or {}).get("back") or [])
        raise _refuse(f"{manager} has no IL slot open at the {window} window (IL: {', '.join(IL) or 'none'}"
                      + (f"; after {', '.join(back)} come back" if back else "") + f"; {st.il_capacity} slots): "
                      f"a stash with no drop needs an open slot. Write `+{add} -<drop>` instead.")
    if not (av.stash_eligible(cur, add) or chat and _tagged(cur, add)):
        raise _refuse(f"{add} is not IL-eligible at the {window} window (tag {cur.status(add)}; rule 2: {_rule2(chat)}), "
                      "so he cannot go straight into an IL slot.")
    if not chat:
        from .move_ledger import tag_il_eligible
        healthy = [n for n in IL if not tag_il_eligible(cur.statuses.get(n, "HEALTHY"))]
        if healthy:
            raise _refuse(f"{', '.join(healthy)} sits in an IL slot and is not IL-eligible in Yahoo now "
                          f"(tag {', '.join(cur.status(n) for n in healthy)}): while he does, no roster move "
                          "can be made at all (rule 3).")
    return av.Move(manager, "il_stash", add)


# =============================================================================
# pricing
# =============================================================================

def _r(x, k=6):
    return None if x is None else round(float(x), k)


def report_weeks(first_week: int, typed: Optional[tuple], world_weeks, claim_week: Optional[int] = None) -> list:
    """The weeks to report: typed (each from the move's first week on, in the
    schedule), else the next REPORT_WEEKS from the move's first week. LC1:
    claim_week K (a request that is only claims joining week K, named with
    `claim week K`: report_from) reports from K instead."""
    have = {int(w) for w in world_weeks}
    start = int(claim_week) if claim_week is not None else int(first_week)
    if typed is None:
        return [w for w in range(start, start + REPORT_WEEKS) if w in have]
    a, b = typed
    if a < start:
        if claim_week is not None:
            raise _refuse(f"weeks {a}-{b}: a week-{start} claim plays from week {start}; the weeks before it "
                          "cannot change.")
        raise _refuse(f"weeks {a}-{b}: a move made now plays from week {first_week}; the weeks before it "
                      "cannot change.")
    missing = [w for w in range(a, b + 1) if w not in have]
    if missing:
        raise _refuse(f"weeks {missing} are not in the schedule.")
    return list(range(a, b + 1))


def join_week(spec: StepSpec, first: int, chat: bool) -> Optional[int]:
    """The week a step's player joins (None for a hold): `claim week N` joins
    week N; a plain `claim` on a Monday horizon joins next Monday (first + 1);
    every other move -- and every move without a week on a chat horizon,
    where a move now IS a claim -- joins `first`."""
    if spec.kind != "move":
        return None
    if spec.claim_week is not None:
        return int(spec.claim_week)
    return int(first) + 1 if spec.claim and not chat else int(first)


def last_regular_week(league_config: dict = None) -> int:
    """The last regular-season week (config postseason_format.stages: the
    ranges' own reader, as advice_goals.goals_for limits its claim weeks)."""
    from .hub_v2 import ranges as rg
    return int(rg.stage_weeks_cfg(league_config)["ros"][1])


def _monday(world, w: int) -> Optional[str]:
    """Week w's first day (its Monday), ISO; None when w is not in the schedule."""
    if int(w) not in {int(x) for x in world._weeks}:
        return None
    return world.dates(int(w))[0].isoformat()


def _window_of(world, w: int) -> str:
    d = _monday(world, w)
    return f"week {w}" + (f" ({_md(d)})" if d else "")


def claim_week_of(req: Request, first: int, chat: bool, world, league_config: dict = None) -> Optional[int]:
    """LC1: the one later Monday the request's claims join (a week after
    `first`), or None when every move joins `first`. Each `claim week N` is
    checked against Advice's claim weeks (advice_goals.goals_for: first + 1
    through first + advice_goals.CLAIM_WEEKS, in the schedule, in the regular
    season). RAISES PriceRefused with the reason."""
    from . import advice_goals as ag
    have = {int(x) for x in world._weeks}
    first = int(first)
    last_reg = None
    for s in req.steps:
        if s.kind != "move" or s.claim_week is None:
            continue
        n = int(s.claim_week)
        if n <= first:
            if chat:
                why = f"a claim posted now joins week {first} \u2014 write `claim` (no week)."
            elif n == first:
                why = f"a week-{first} move is made in Yahoo now (this week's window) \u2014 drop `claim`."
            else:
                why = (f"week {n}'s window has passed: a move made now plays from week {first}, and a plain "
                       f"`claim` joins week {first + 1}.")
            raise _refuse(f"{s.text!r}: {why}")
        if n not in have:
            raise _refuse(f"{s.text!r}: week {n} is not in the schedule.")
        if last_reg is None:
            last_reg = last_regular_week(league_config)
        if n > last_reg:
            raise _refuse(f"{s.text!r}: claims are priced through the regular season (week {last_reg}), as "
                          f"Advice's claim weeks are; week {n} is past it.")
        if n > first + ag.CLAIM_WEEKS:
            # week n is first + 1 or + 2 once the move's first week is n - 2: once week n - 3's window closes
            k = n - ag.CLAIM_WEEKS - 1
            d = _monday(world, k)
            raise _refuse(f"{s.text!r}: the engine prices claims up to week {first + ag.CLAIM_WEEKS}; week {n} "
                          f"can be priced once week {k}'s window closes" + (f" ({_md(d)})" if d else "") + ".")
    later = sorted({j for j in (join_week(s, first, chat) for s in req.steps) if j is not None and j > first})
    if len(later) > 1:
        raise _refuse(f"Every claim in one request joins the same Monday (here weeks {', '.join(map(str, later))}; "
                      f"a plain `claim` joins week {first + 1} while this week's window is open): price them "
                      "separately.")
    return later[0] if later else None


def report_from(req: Request, first: int, chat: bool, claim_week: Optional[int]) -> Optional[int]:
    """The claim week the default report starts from (report_weeks'
    claim_week): K when the request is only moves joining week K and at least
    one names it (`claim week K`); else None (from the move's first week, as
    before LC1: a plain claim keeps its report weeks)."""
    if claim_week is None:
        return None
    if any((s.kind != "move" and not later_hold(s)) or (s.kind == "move" and join_week(s, first, chat) != claim_week)
           for s in req.steps):
        return None
    return int(claim_week) if any(s.claim_week is not None for s in req.steps) else None


def later_hold(spec: StepSpec) -> bool:
    """S8: a hold at a later claim's window (`hold X week N`)."""
    return spec.kind == "hold" and spec.hold_week is not None


def hold_week_of(req: Request, first: int, claim_week: Optional[int]) -> Optional[int]:
    """S8: the week of the request's later hold (`hold X week N`), checked:
    N must be the request's later claim week (claim_week_of's K). None
    without one. RAISES PriceRefused with the reason."""
    h = next((s for s in req.steps if later_hold(s)), None)
    if h is None:
        return None
    n, names = int(h.hold_week), ", ".join(h.hold)
    if claim_week is None:
        raise _refuse(f"{h.text!r}: a hold at week {n}'s window is priced with a claim for that week "
                      f"(`hold {names} week {n}; +<add> -<drop> claim week {n}`), and this request has no claim "
                      f"joining a later Monday. For this window write `hold {names}`.")
    if n != int(claim_week):
        why = (f"week {first}'s window is this one: write `hold {names}`" if n == first else
               f"its claims join week {claim_week}: a hold is priced at its claim's window "
               f"(`hold {names} week {claim_week}`)")
        raise _refuse(f"{h.text!r}: {why}.")
    return n


def _odds(inputs, r: dict, regular_season: bool) -> dict:
    """{title, playoff}: P(League Champion) and P(Playoff Champion) changes
    (probabilities). title is the phase's prize as Priced.title_odds gives it;
    None without stakes."""
    cfg = inputs.drop_config
    if cfg is None:
        return {"title": None, "playoff": None}
    title = (r["dT_rs"] / cfg.rs_weight if cfg.rs_weight else None) if regular_season else None
    po = r["dT_po"] / cfg.playoff_weight if cfg.playoff_weight else None
    return {"title": _r(title), "playoff": _r(po)}


def steps_odds(steps: Sequence[dict]) -> dict:
    """{title, playoff}: the sum of the steps' own odds changes (they telescope: each step is
    priced after the one before). A hold that changes nothing (odds None: the plan already keeps
    him) adds nothing. None for a prize any other step has no number for."""
    out = {}
    moving = [s for s in steps if not (s.get("kind") == "hold" and s.get("odds") is None)]
    for k in ("title", "playoff"):
        vals = [(s.get("odds") or {}).get(k) for s in moving]
        out[k] = _r(sum(vals)) if vals and all(v is not None for v in vals) else None
    return out


def _weeks_block(inputs, manager, after: dict, base: dict, opps: Mapping, kinds: Mapping) -> list:
    out = []
    for w in sorted(after):
        x, y = after[w], base[w]
        wp_b = None if y.wins is None else float(y.wins.mean())
        wp_a = None if x.wins is None else float(x.wins.mean())
        d = None if x.wins is None or y.wins is None else float((x.wins - y.wins).mean())
        out.append({"week": int(w), "opponent": opps.get(int(w)), "days": len(inputs.world.dates(w)),
                    "wp_before": _r(wp_b), "wp_after": _r(wp_a), "dwp": _r(d),
                    "pts_before": _r(y.pts, 2), "pts_after": _r(x.pts, 2), "dpts": _r(x.pts - y.pts, 2),
                    # Nick 12-09: the week's net starts (the same simulation's started games, as Advice's dstarts)
                    "dstarts": (None if x.starts is None or y.starts is None else _r(x.starts - y.starts, 2)),
                    "changes": kinds.get(int(w), True)})
    return out


def _noise(rules, first_week: int, weeks: Sequence[int], after: dict, base: dict, near: bool) -> dict:
    """The goals' bar on the reported weeks' total change (advice_goals.gain's
    paired SE; NoiseRules.bar, h = 0 for a move made now, the weeks to the
    claim's week for a claim)."""
    from . import advice_goals as ag
    g, se, _p = ag.gain(after, base, weeks)
    goal = ag.Goal("gm", "GM", "", tuple(int(w) for w in weeks), ag.NEAR if near else ag.NIGHTLY, "wins")
    bar = rules.bar(goal, int(first_week), se) if rules is not None else None
    return {"gain": _r(g), "se": _r(se), "bar": _r(bar),
            "within": None if bar is None else bool(abs(g) <= bar)}


def _plan_obj(manager: str, priced: Sequence):
    """Advice's Plan shape for a list of priced Monday steps (what
    advice_goals.claim_inputs takes as the baseline a claim is made on)."""
    from . import advice_v2 as av
    steps = tuple(av.PlanStep(k + 1, p, 0.0, None) for k, p in enumerate(priced))
    return av.Plan(manager, steps, (), "gm", None, None, None)


def ramp_notes(inputs, manager: str, req: Request) -> list:
    """RR1: one line, once, for each player on his roster or added by the request whose return ramp still has
    games to come (return_ramp.note): "Kon Knueppel: back from 7 weeks out: projected limited for his first 5
    games". None with return_ramp.apply "off" (no projection carries a ramp)."""
    from .data_loader import PlayerIndex
    from . import return_ramp as rr
    st = (getattr(inputs, "managers", None) or {}).get(manager)
    names = list(st.active) + list(st.il) if st is not None else []
    names += [s.add for s in req.steps if s.kind == "move" and s.add]
    idx, out, seen = PlayerIndex(dict(getattr(inputs, "projections", None) or {})), [], set()
    for n in names:
        p = idx.get(n)
        r = getattr(p, "ramp", None)
        if r is None or p.player_name in seen:
            continue
        if max(list(r.factors) + list(r.b2b) + [r.return_game]) < inputs.anchor:
            continue                                   # its games are behind us
        seen.add(p.player_name)
        note = rr.note(r, inputs.anchor)               # B14: only what is still ahead of him
        if not note:
            continue
        out.append(f"{p.player_name}: {note[0].lower()}{note[1:]}.")
    return out


def price_request(inputs, req: Request, *, settings=None, opponents: Mapping, ties: Mapping,
                  rules=None, checks: Checks = None, regular_season: bool = True,
                  window_label: str = None, league_config: dict = None) -> dict:
    """The request priced on `inputs` (advice_live.build's, or a fixture's).
    opponents: {manager: {week: opponent or None}} and ties {(manager, week):
    tie value} over every reported week and the claim weeks (advice_live.
    opponents_for). rules: advice_goals.NoiseRules (None: the bar is not
    reported). Returns the JSON-able result (numbers only; summary_text makes
    the text). league_config: only for a later claim's regular-season limit
    (default the loaded config). Raises PriceRefused."""
    from . import advice_goals as ag, advice_v2 as av
    settings = settings or av.Settings()
    checks = checks or Checks()
    m = req.manager
    if m not in inputs.managers:
        raise _refuse(f"{m} is not in the inputs.")
    w1, w2 = inputs.horizon
    chat = inputs.kind == av.CHAT
    first = int(w1)
    K_req = claim_week_of(req, first, chat, inputs.world, league_config)      # LC1
    H_req = hold_week_of(req, first, K_req)                                     # S8
    weeks = report_weeks(first, req.weeks, inputs.world._weeks, report_from(req, first, chat, K_req))
    if not weeks:
        raise _refuse("No week left to report.")
    # AP1 (config real_plans "on"): the moves as written -- no made-up pickup in a spot the request opens
    # or leaves open, through every week reported (and a later claim's); off: unchanged
    inputs = av.with_open(inputs, max([int(w) for w in weeks] + ([int(K_req) + 1] if K_req else [])))
    opp_m = {int(w): opponents[m][int(w)] for w in weeks}
    tie_m = {int(w): float(ties.get((m, int(w)), 0.5)) for w in weeks}
    label = window_label or f"week {first}"
    notes = []
    if chat and any(s.kind == "move" and s.claim and s.claim_week is None for s in req.steps):
        notes.append(f"The window has closed: every move now is a chat claim joining week {first}'s Monday "
                     "(\"claim\" changes nothing).")
    notes += ramp_notes(inputs, m, req)                                         # RR1
    base0 = ag.plan_weeks(inputs, m, av._plan(inputs), weeks, settings, opp_m, tie_m)
    cur, done, out_steps, monday_priced = inputs, [], [], []
    t0 = time.perf_counter()
    later = lambda s: s.kind == "move" and join_week(s, first, chat) > first      # a claim joining a later Monday
    claims = [s for s in req.steps if later(s)]
    hold_k = next((s for s in req.steps if later_hold(s)), None)                # S8: priced with the claims
    for k, spec in enumerate([s for s in req.steps if not later(s) and not later_hold(s)], 1):
        ts = time.perf_counter()
        if spec.kind == "activate":                                             # GM6
            out_steps.append(_activate_step(cur, m, spec, weeks, settings, opp_m, tie_m, rules, regular_season,
                                            checks))
            cur = replace(cur, prior={**cur.prior, m: av.merge_known(cur.prior.get(m) or {},
                                                                     out_steps[-1]["known"])})
            out_steps[-1]["seconds"] = round(time.perf_counter() - ts, 2)
            continue
        if spec.kind == "hold":
            out_steps.append(_hold_step(cur, m, spec, weeks, settings, opp_m, tie_m, rules, regular_season,
                                        has_moves=any(s.kind == "move" and not later(s) for s in req.steps),
                                        has_claims=bool(claims)))
            if out_steps[-1]["known"] is not None:
                cur = replace(cur, prior={**cur.prior, m: av.merge_known(cur.prior.get(m) or {},
                                                                         out_steps[-1]["known"])})
            out_steps[-1]["seconds"] = round(time.perf_counter() - ts, 2)
            continue
        mo, n = resolve_move(cur, m, spec, done, checks, budget_week=int(inputs.horizon[0]) - (1 if chat else 0),
                             window=label, chat=chat, settings=settings)
        p = av.price(cur, m, [mo], settings)[0]
        step = av.activation_step(cur, m)
        P = av._plan(cur, av.known_for(mo, w1, p.followup_drop, w2, step=step))
        after = ag.plan_weeks(cur, m, P, weeks, settings, opp_m, tie_m)
        base = ag.plan_weeks(cur, m, av._plan(cur), weeks, settings, opp_m, tie_m)
        r = {"dT_rs": p.dT_rs, "dT_po": p.dT_po}
        st = cur.managers[m]
        out_steps.append({
            "step": len(out_steps) + 1, "kind": "chat" if chat else "monday", "text": spec.text,
            "move": {"kind": mo.kind, "add": mo.add, "drop": mo.drop, "to_il": mo.to_il,
                     "describe": mo.describe()},
            "activation": step, "followup_drop": p.followup_drop, "followup_standin": bool(p.followup_standin),
            **_open(P, w1, m),
            "budget_week": int(w1) - (1 if chat else 0), "joins_week": first,
            "joins": _monday(inputs.world, first),
            "adds_left_before": int(st.adds_left), "adds_left_after": int(st.adds_left) - 1,
            "horizon": {"weeks": [w1, w2], "dwp": [_r(x) for x in p.dwp],
                        "wp_base": [_r(x) for x in p.wp_base], "dpts": [_r(x, 3) for x in p.dpts],
                        "dstarts": [_r(x, 3) for x in p.dstarts], "flat": bool(p.flat()),
                        "dpts_later": _r(p.dpts_later, 3)},
            "weeks": _weeks_block(cur, m, after, base, opp_m, {}),
            "noise": _noise(rules, first, weeks, after, base, near=True),
            "odds": _odds(cur, r, regular_season),
            "drop_keep": None if mo.drop is None else _r(st.keep.get(mo.drop), 4),
            "also_wanted_by": (checks.also_wanted(m, mo.add) if checks.also_wanted else []),
            "back_week": p.back_week, "standin_week": p.standin_week,
            "notes": n, "seconds": None})
        done.append({"step": out_steps[-1]["step"], "add": mo.add, "drop": mo.drop, "to_il": mo.to_il})
        monday_priced.append(p)
        cur = av.apply_step(cur, m, p, first=not cur.prior.get(m))
        out_steps[-1]["seconds"] = round(time.perf_counter() - ts, 2)
    monday_known = dict(cur.prior.get(m) or {})
    claim_known = {}
    claim_week = None
    if claims:
        if any(s["kind"] == "hold" and s.get("known") is not None for s in out_steps):
            raise _refuse("A hold and a claim in one request are not priced yet (the claim's baseline is "
                          "Advice's plan shape, which carries a hold only as Advice decides it). Price them "
                          "separately.")
        K = int(K_req)                                  # first + 1 for a plain claim; LC1: `claim week K`
        if K not in inputs.world._weeks:
            raise _refuse(f"A claim now would join week {K}, which is not in the schedule.")
        claim_week = K
        if K - 1 == first - (1 if chat else 0):
            # the week the moves made now spend: his adds left after them (the inputs' own count)
            left, spent = int(cur.managers[m].adds_left), [d["add"] for d in done if d.get("add")]
        else:
            # LC1: a later budget week -- the ledger's one counter, as Advice's claim weeks read it
            if checks.adds_left is None:
                raise _refuse(f"A week-{K} claim uses a week-{K - 1} add, and the ledger's count of week "
                              f"{K - 1}'s adds is not given here.")
            counts = checks.adds_left(K - 1) or {}
            if m not in counts:
                raise _refuse(f"The ledger's count of week {K - 1}'s adds has no row for {m}.")
            left, spent = int(counts[m]), []
        if left <= 0:
            used = (checks.used(K - 1) or {}).get(m, []) if checks.used else []
            names = list(used) + spent
            raise _refuse(f"{m} has no adds left in week {K - 1} for a week-{K} claim"
                          + (f" ({', '.join(names)})" if names else "")
                          + f": a claim posted during week {K - 1} counts in that week's budget (rule 7).")
        cw = sorted({K, K + 1} & set(inputs.world._weeks))
        missing = [mm for mm in inputs.managers if any(w not in (opponents.get(mm) or {}) for w in cw)]
        if missing:
            raise _refuse(f"no opponents given for weeks {cw} ({', '.join(missing)})")
        try:
            ci = ag.claim_inputs(inputs, m, _plan_obj(m, monday_priced) if monday_priced else None, K, left,
                                 opponents, ties)
        except ag.GoalError as e:
            raise _refuse(f"The claim cannot be priced: {e}") from None
        ccur = ci
        if hold_k is not None:
            # S8: the hold at week K's window -- _hold_step on the claim's inputs, whose first window is
            # week K's (the same function as this window's hold; il_keep only: rule 3, in _hold_step)
            ts = time.perf_counter()
            hs = _hold_step(ci, m, hold_k, weeks, settings, opp_m, tie_m, rules, regular_season,
                            has_moves=False, has_claims=True, later_week=K, report_first=first)
            hs["step"] = len(out_steps) + 1
            if hs["known"] is not None:
                ccur = replace(ci, prior={**ci.prior, m: av.merge_known(ci.prior.get(m) or {}, hs["known"])})
                still = list(((av._plan(ccur).get(K) or {}).get(m) or {}).get("activated") or [])
                if still:
                    raise _refuse(f"With {', '.join(hs['hold'])} held, the plan still brings back "
                                  f"{', '.join(still)} at week {K}'s window: hold them together "
                                  f"(`hold {', '.join(list(hs['hold']) + still)} week {K}`).")
            hs["seconds"] = round(time.perf_counter() - ts, 2)
            out_steps.append(hs)
        for spec in claims:
            ts = time.perf_counter()
            mo, n = resolve_move(ccur, m, spec, done, checks, budget_week=K - 1,
                                 window=_window_of(inputs.world, K), chat=True, settings=settings)
            p = av.price(ccur, m, [mo], settings)[0]
            step = av.activation_step(ccur, m)
            P = av._plan(ccur, av.known_for(mo, K, p.followup_drop, ccur.horizon[1], step=step))
            after = ag.plan_weeks(ccur, m, P, weeks, settings, opp_m, tie_m)
            base = ag.plan_weeks(ccur, m, av._plan(ccur), weeks, settings, opp_m, tie_m)
            st = ccur.managers[m]
            out_steps.append({
                "step": len(out_steps) + 1, "kind": "claim", "text": spec.text,
                "move": {"kind": mo.kind, "add": mo.add, "drop": mo.drop, "to_il": mo.to_il,
                         "describe": mo.describe()},
                "activation": step, "followup_drop": p.followup_drop, "followup_standin": bool(p.followup_standin),
                **_open(P, K, m),
                "budget_week": K - 1, "joins_week": K, "joins": _monday(inputs.world, K),
                "adds_left_before": int(st.adds_left), "adds_left_after": int(st.adds_left) - 1,
                "horizon": {"weeks": list(ccur.horizon), "dwp": [_r(x) for x in p.dwp],
                            "wp_base": [_r(x) for x in p.wp_base], "dpts": [_r(x, 3) for x in p.dpts],
                            "dstarts": [_r(x, 3) for x in p.dstarts], "flat": bool(p.flat()),
                            "dpts_later": _r(p.dpts_later, 3)},
                "weeks": _weeks_block(ccur, m, after, base, opp_m, {w: w >= K for w in weeks}),
                "noise": _noise(rules, first, [w for w in weeks if w >= K] or weeks, after, base, near=False),
                "odds": _odds(ccur, {"dT_rs": p.dT_rs, "dT_po": p.dT_po}, regular_season),
                "drop_keep": None if mo.drop is None else _r(st.keep.get(mo.drop), 4),
                "also_wanted_by": (checks.also_wanted(m, mo.add) if checks.also_wanted else []),
                "back_week": p.back_week, "standin_week": p.standin_week,
                "notes": n, "seconds": None})
            done.append({"step": out_steps[-1]["step"], "add": mo.add, "drop": mo.drop, "to_il": mo.to_il})
            ccur = av.apply_step(ccur, m, p, first=not ccur.prior.get(m))
            out_steps[-1]["seconds"] = round(time.perf_counter() - ts, 2)
        claim_known = dict(ccur.prior.get(m) or {})
    # -- the whole plan against standing pat, priced directly
    extra = av.merge_known(monday_known, claim_known)
    P_all = av._plan(inputs, extra) if extra else av._plan(inputs)
    after_all = ag.plan_weeks(inputs, m, P_all, weeks, settings, opp_m, tie_m)
    meas = av._measure(inputs, m, settings, av._price_base(inputs, m, settings), P_all)
    total = {"weeks": _weeks_block(inputs, m, after_all, base0, opp_m, {}),
             "noise": _noise(rules, first, weeks, after_all, base0, near=not claims),
             "odds": _odds(inputs, meas, regular_season),
             "horizon_dwp": [_r(x) for x in meas["dwp"]], "dpts_later": _r(meas["dpts_later"], 3)}
    if claims:
        # S8 job 3 (12-04, Nick: yes): with a claim joining a later Monday, the whole plan's odds are
        # the sum of its steps' -- each step priced by its own pricer (moves now on the run's inputs;
        # a later claim and its hold on the claim's inputs, which simulate the claim's weeks, as
        # Advice's claim goals do: advice_goals.compare_claim). The run-horizon measure values those
        # weeks by a linear point value past its horizon and can disagree; it stays as a diagnostic.
        total["odds_run_horizon"] = total["odds"]
        total["odds"] = steps_odds(out_steps)
    sums = {}
    for s in out_steps:
        for x in s.get("weeks") or []:
            if x["dwp"] is not None:
                sums[x["week"]] = sums.get(x["week"], 0.0) + x["dwp"]
    total["steps_sum_dwp"] = {str(w): _r(v) for w, v in sorted(sums.items())}
    # the activation at this window, as the plan has it before and after (the grid's base: a hold
    # takes a returner out of it)
    acts = []
    P0 = av._plan(inputs)
    for P in (P0, P_all):
        v = (P.get(int(w1)) or {}).get(m) or {}
        acts.append({"back": list(v.get("activated") or []), "drops": list(v.get("activation_drops") or [])})
    # GD1 (12-21): the grid reads the SAME two plans the numbers do -- standing pat (P0) and the whole
    # request (P_all) -- week by week, every return and activation drop at every window included
    pgrid = {"before": av.grid_rosters(P0, m, weeks), "after": av.grid_rosters(P_all, m, weeks)}
    # GG1 (12-30): the card's weeks, points, starts and grid -- doing nothing, then only this request
    only, only_ = _only(inputs, m, out_steps, first, weeks, settings, opp_m, tie_m, rules, P_all, near=not claims)
    opened = _open(P_all, claim_week if claim_week else w1, m)                  # AP1: said once, for the whole request
    if opened.get("open"):
        notes.append(open_text(opened["open"]))
    return {"manager": m, "request": format_request(req), **opened, "horizon": {
                "kind": "chat" if chat else "monday", "weeks": [w1, w2], "first_week": first,
                "budget_week": first - (1 if chat else 0), "claim_week": claim_week,
                "claim_joins": _monday(inputs.world, claim_week) if claim_week else None},
            "report_weeks": weeks, "steps": [{k: v for k, v in s.items() if k != "known"} for s in out_steps],
            "total": total, "only": only, "notes": notes, "pricing_seconds": round(time.perf_counter() - t0, 2),
            "settings": {"seed": settings.seed, "price_sims": settings.price_sims,
                         "screen_sims": settings.screen_sims, "long_sims": settings.long_sims},
            "flat_win": av.FLAT_WIN, "_known": {"monday": monday_known, "claim": claim_known,
                                                 "claim_week": claim_week, "act_before": acts[0],
                                                 "act_after": acts[1], "plan_grid": pgrid, "only": only_}}


TITLE_NOTE = "Title odds assume your injured players come back and are activated."


def _only(inputs, m: str, steps: Sequence[dict], first: int, weeks, settings, opp_m, tie_m, rules, P_all: dict, *,
          near: bool) -> tuple:
    """GG1: (the result's "only", what the grid draws it from): the reported weeks doing nothing and with only this
    request (modules/do_nothing.py), and every choice of who goes when a player comes back from IL: {"weeks":
    _weeks_block's rows for the default, "noise", "states": [the rows per choice], "title_note"}. "total" and each step
    stay the realistic plan's. When the two rosters can't be made: {"error"}, said in the text, and the card keeps the
    grid it had."""
    from . import advice_v2 as av, do_nothing as dn
    parts, held, follow, adds, acts = [], {}, {}, [], []
    for s in steps:
        w = int(s.get("joins_week") or s.get("hold_week") or first)
        if s["kind"] == "hold":
            held.update({n: w for n in s["hold"]})
        elif s["kind"] == "activate":
            parts.append({w: {m: {"il_place": [], "drop": [s["drop"]], "add": [], "il_activate": [s["activate"]]}}})
        else:
            mo = s["move"]
            parts.append(av.known_for(av.Move(m, mo["kind"], mo["add"], mo["drop"], mo["to_il"]), w))
            adds.append(mo["add"])
            acts.append(s.get("activation"))
            if s.get("followup_drop"):
                follow.setdefault(w + 1, []).append(s["followup_drop"])
    try:
        lay = dn.lay_out(inputs, m, av.merge_known(*parts), weeks, P=P_all, held=held, followups=follow, steps=acts)
        pr = dn.price(inputs, lay, settings, opp_m, tie_m)
    except (dn.Illegal, dn.NothingError) as e:
        return {"error": str(e)}, None
    rows = [_weeks_block(inputs, m, x, pr.base, opp_m, {}) for x in pr.states]
    return ({"weeks": rows[0], "noise": _noise(rules, first, weeks, pr.states[0], pr.base, near=near),
             "states": rows, "title_note": TITLE_NOTE},
            {"nothing": dn.pack_nothing(lay.base, pr.base, dn.today(inputs, m)), "adds": adds,
             "pack": dn.pack(pr, lambda w: av.window_day(inputs.plan, int(w)))})


def _open(P: dict, week: int, m: str) -> dict:
    """AP1: {"open": the active spots plan P leaves empty at the week's window}; {} with real plans off."""
    n = ((P.get(int(week)) or {}).get(m) or {}).get("open")
    return {} if n is None else {"open": int(n)}


def open_text(n: int) -> str:
    """AP1 rule 3: "1 spot left open." """
    return f"{int(n)} spot{'' if int(n) == 1 else 's'} left open."


def _hold_step(cur, m: str, spec: StepSpec, weeks, settings, opp_m, tie_m, rules, regular_season: bool,
               *, has_moves: bool, has_claims: bool, later_week: Optional[int] = None,
               report_first: Optional[int] = None) -> dict:
    """A hold: the returners kept in IL at this window, against the plan as it
    stands. "known" is None when the plan already keeps them (nothing changes).
    S8: later_week K -- `cur` is the claim's inputs (advice_goals.claim_inputs
    pointed at week K: their first window is week K's), and report_first the
    request's first week; the week-K claims are made at that window, so a
    returner back by it (il_hold: rule 3 blocks every move there) is refused."""
    from . import advice_goals as ag, advice_v2 as av
    st = cur.managers[m]
    w1 = int(cur.horizon[0])
    if later_week is not None and int(later_week) != w1:
        raise ValueError(f"a hold at week {later_week}'s window on inputs whose first window is week {w1}'s")
    where = f"(hold, {m}'s IL slots" + (f" at week {w1}'s window)" if later_week is not None else ")")
    names = [_resolve(n, list(st.il), where) for n in spec.hold]
    kept = set(av.midweek_kept(cur, m))
    base_step = {"step": 1, "kind": "hold", "text": spec.text, "hold": names, "known": None,
                 "weeks": None, "noise": None, "odds": None, "notes": [], "seconds": None}
    if later_week is not None:
        base_step.update({"hold_week": w1, "joins": _monday(cur.world, w1)})
    if all(n in kept for n in names):
        base_step["notes"].append(f"The plan as it stands already keeps {', '.join(names)} in IL at week {w1}'s "
                                  "window: holding changes nothing (no numbers to show).")
        return base_step
    P0 = av._plan(cur)
    v = (P0.get(w1) or {}).get(m) or {}
    early = {e["player"] for e in v.get("midweek") or [] if e.get("activate")}
    act = av.activation_step(cur, m)
    back = list((act or {}).get("back") or [])
    not_back = [n for n in names if n not in back and n not in kept]
    if not_back:
        raise _refuse(f"{', '.join(not_back)}: the plan does not activate him at week {w1}'s window, so there "
                      "is nothing to hold.")
    if (later_week is None and av.real_on(cur) and set(names) == set(back)
            and not av.keep_offer(cur, m, act)):
        # AP1: every returner still tagged IL-eligible, the window open: held, and his moves stay open (H55's K)
        known = av.keep_known(cur, m, act, ())
        how = "il_stay"
    elif all(n in early or n in kept for n in names):
        known = {w1: {m: {"il_place": [], "drop": [], "add": [], "il_activate": [],
                          "il_keep": [n for n in names if n not in kept]}}}
        how = "il_keep"
    elif later_week is not None:
        # S8: back by week K's window -- held there, a healthy player sits in an IL slot and no move of his
        # can be made at that window (rule 3); the week-K claims would wait for the next one (rule 16)
        bk = [n for n in names if n not in early and n not in kept]
        drops = list((act or {}).get("drops") or [])
        raise _refuse(f"{', '.join(bk)}: back by week {w1}'s window ({_md(_monday(cur.world, w1))}) as the plan "
                      f"has it, so held there he is a healthy player in an IL slot, and while he sits there {m} "
                      f"can make no roster move at all (rule 3): the week-{w1} claim could not be applied at "
                      f"that window and would carry to the next one (rule 16). Price the claim without the hold: "
                      f"the plan activates him there" + (f", dropping {', '.join(drops)}, so the claim needs "
                                                         f"another drop" if drops else "") + ".")
    else:
        if set(names) != set(back):
            raise _refuse(f"The plan brings back {', '.join(back)} at week {w1}'s window; the engine holds them "
                          f"together (a hold makes no move there): write `hold {', '.join(back)}`.")
        if has_moves or has_claims:
            raise _refuse(f"Holding {', '.join(names)} (back at the window) is priced as making no move at all "
                          "there (the engine's hold, rule 3's case): price it alone, or the moves alone.")
        known = av.hold_one_known(cur, m, act)
        how = "il_hold"
    P = av._plan(cur, known)
    after = ag.plan_weeks(cur, m, P, weeks, settings, opp_m, tie_m)
    base = ag.plan_weeks(cur, m, P0, weeks, settings, opp_m, tie_m)
    r = av._measure(cur, m, settings, av._price_base(cur, m, settings), P)
    kinds = {w: int(w) >= w1 for w in weeks} if later_week is not None else {}
    nw = ([w for w in weeks if int(w) >= w1] or list(weeks)) if later_week is not None else weeks
    base_step.update({"known": known, "how": how, "activation": act, **_open(P, w1, m),
                      "horizon": {"weeks": list(cur.horizon), "dwp": [_r(x) for x in r["dwp"]],
                                  "dpts": [_r(x, 3) for x in r["dpts"]],
                                  "flat": bool(abs(r["dwp"][0]) + abs(r["dwp"][1]) < av.FLAT_WIN),
                                  "dpts_later": _r(r["dpts_later"], 3)},
                      "weeks": _weeks_block(cur, m, after, base, opp_m, kinds),
                      "noise": _noise(rules, int(report_first) if later_week is not None else w1, nw, after,
                                      base, near=later_week is None),
                      "odds": _odds(cur, r, regular_season)})
    return base_step


def _activate_step(cur, m: str, spec: StepSpec, weeks, settings, opp_m, tie_m, rules, regular_season: bool,
                   checks: Checks) -> dict:
    """GM6: an activation with the drop he names ("IL-Y -X"): Y out of his IL slot onto the active roster at
    this window and X dropped there, against the plan as it stands (which activates a returner itself, with its
    own drop). Measured like a hold. Refused when Y isn't in his IL slots, X isn't on his roster, or it
    leaves more than the active spots."""
    from . import advice_goals as ag, advice_v2 as av
    st = cur.managers[m]
    w1 = int(cur.horizon[0])
    y = _resolve(spec.hold[0], list(st.il), f"(IL-, {m}'s IL slots)")
    try:
        x = _resolve(spec.drop, list(st.roster()), f"(-drop, {m}'s roster)")
    except PriceRefused:
        who = _who(spec.drop, cur, checks, "(-drop)")
        raise _refuse(f"{who} is not on {m}'s roster as of the week {w1} window.") from None
    after_n = len(st.active) + 1 - (1 if x in st.active else 0)
    if after_n > st.active_capacity:
        raise _refuse(f"{m} would have {after_n} active players ({st.active_capacity} allowed; rules 1 and 15): "
                      f"bringing {y} back needs an active player's drop.")
    known = {w1: {m: {"il_place": [], "drop": [x], "add": [], "il_activate": [y]}}}
    P0 = av._plan(cur)
    try:
        P = av._plan(cur, known)
    except ValueError as e:
        raise _refuse(f"The plan can't make that activation: {e}.") from None
    after = ag.plan_weeks(cur, m, P, weeks, settings, opp_m, tie_m)
    base = ag.plan_weeks(cur, m, P0, weeks, settings, opp_m, tie_m)
    r = av._measure(cur, m, settings, av._price_base(cur, m, settings), P)
    notes = []
    if x in av.protected_for(cur, m, settings):
        notes.append(f"{x} is one of {m}'s protected keepers by keep chance: Advice never drops him.")
    return {"step": 1, "kind": "activate", "text": spec.text, "activate": y, "drop": x, "known": known,
            "joins_week": w1, "joins": _monday(cur.world, w1), "drop_keep": _r(st.keep.get(x), 4),
            **_open(P, w1, m),
            "horizon": {"weeks": list(cur.horizon), "dwp": [_r(v) for v in r["dwp"]],
                        "dpts": [_r(v, 3) for v in r["dpts"]],
                        "flat": bool(abs(r["dwp"][0]) + abs(r["dwp"][1]) < av.FLAT_WIN),
                        "dpts_later": _r(r["dpts_later"], 3)},
            "weeks": _weeks_block(cur, m, after, base, opp_m, {}),
            "noise": _noise(rules, w1, weeks, after, base, near=True),
            "odds": _odds(cur, r, regular_season), "notes": notes, "seconds": None}


# =============================================================================
# the grid: Team > Schedule's day before and after
# =============================================================================

def _empty_seats(view, m: str, d: date, day) -> dict:
    """{seat name: open seats} of the day's exact fill on the sure players
    (schedule_strength.fill_daily_lineup_detail's open capacity: the same
    fill as day_fill's lo end). {} on a day with no NBA game."""
    from .schedule_strength import fill_daily_lineup_detail
    if not day.nba:
        return {}
    rows = [(p, set(view.info[p]["positions"]), float(view.info[p].get("proj_fppg", 0.0))) for p in day.sure]
    rem = fill_daily_lineup_detail(rows)[2]
    return {k: int(v) for k, v in rem.items() if v}


def _view(src, fa_av, m: str, d: date, steps: Sequence[dict]):
    from .hub_v2 import ranges
    av = src.av_on(d)
    return ranges.Moved(av, fa_av, m, list(steps)) if steps else av


def _fill(src, fa_av, m, d, steps):
    from .hub_v2 import ranges
    v = _view(src, fa_av, m, d, steps)
    day = ranges.day_fill(v, m, d, src.light_max, src.standins, src.nba(d))
    return day, _empty_seats(v, m, d, day)


def _act_steps(a: Optional[dict]) -> list:
    """The plan's activation at the window as ranges.Moved steps (market's
    encoding: the returners out of IL, the plan's drops off)."""
    if not a or not a.get("back"):
        return []
    return ([{"activate": list(a["back"])}] + [{"drop": n} for n in a.get("drops") or []]
            + [{"to_il": n} for n in a.get("place") or []])


def grid(g, manager: str, result: dict) -> dict:
    """The grid for a priced result: per reported week, each day from the
    move's first day, Team > Schedule's fill before and after. GD1 (12-21):
    "before" is standing pat's roster plan and "after" the plan with the whole
    request (price_request's "plan_grid": advice_v2.grid_rosters of the two
    plans the numbers are priced on), week by week -- every return and its
    activation drop at every window, a hold, a claim from its window -- so the
    grid and the win % read one plan (the 12-21 case: a returner kept in his
    IL slot on the grid through a week the price had him back). A result from
    before GD1 (no "plan_grid") draws the old way: the plan's activation at
    this window and the steps. g: gm_context.Grid. Each day row carries the
    starts and (BN1) the bench both ways -- the hub cell's "+N" -- and
    "changed": starts or bench differ. "view" (GD1 s.1): the card's grid, the
    hub's own cells and week totals (hub_v2.grid.plan_view: Advice's "with the
    move" look), strings only. GG1: "before" is doing nothing and "after" only this request (_only), and the view
    carries every choice of who goes when a player comes back from IL."""
    from .hub_v2 import grid as gd
    kw = result["_known"]
    if kw.get("only"):
        o = kw["only"]
        return only_grid(g, manager, result["report_weeks"], o["nothing"], o["pack"], o["adds"],
                         max(g.today, g.wk_dates[result["horizon"]["first_week"]][0]))
    pg = kw.get("plan_grid")
    if not pg:
        return _grid_old(g, manager, result)
    first_day = max(g.today, g.wk_dates[result["horizon"]["first_week"]][0])
    bef = {int(w): v for w, v in pg["before"].items()}
    aft = {int(w): v for w, v in pg["after"].items()}
    return plan_grid(g, manager, result["report_weeks"], bef.get, aft.get, first_day)


def _positions(g):
    info = getattr(g.src.av, "info", {}) or {}
    fa = getattr(g.fa_av, "info", {}) if g.fa_av is not None else {}
    return lambda n: list(((info.get(n) or fa.get(n) or {}).get("positions")) or [])


def only_grid(g, manager: str, weeks, nothing: dict, pack: dict, adds: Sequence[str], first_day: date) -> dict:
    """GG1: the card's grid on do_nothing's two rosters: plan_grid's rows for the default, and the "view" with every
    choice (hub_v2.grid.only_view's strings: {"weeks", "more", "states": [{"w", "cards", "notes", "delta"}], "notes"}). One
    definition for the move card and both teams of the trade card."""
    from . import do_nothing as dn
    from .hub_v2 import grid as gd
    sts = dn.states(pack)
    ws = [int(w) for w in weeks]
    D, M = gd.only_rosters(nothing, {"r": {}}, ws), gd.only_rosters(nothing, sts[0], ws)
    out = plan_grid(g, manager, ws, D.get, M.get, first_day)
    shown = gd.plan_weeks_of(g.wk_dates, ws, first_day)
    memo, others = {}, (g.fa_av, g.src.next_av, g.src.av)    # (av: doing nothing keeps whom next week's rosters dropped)
    base = gd.nothing_view(g.src, manager, shown, nothing, g.today, others, memo)
    v = gd.only_view(g.src, manager, shown, nothing, sts, base, _positions(g), adds, others, memo,
                     bool(pack.get("capped")), own_detail=True)
    out["plans"] = "doing nothing, then only this move (a player back from IL is left there unless the card says so)"
    out["view"] = {"weeks": v["weeks"], "more": v["more"], "notes": v["states"][0]["notes"],
                   "states": [{**{k: s[k] for k in ("w", "cards", "notes")},
                               "delta": {str(w): int(n) for w, n in s["delta"].items()}} for s in v["states"]]}
    return out


def plan_grid(g, manager: str, weeks, before, after, first_day: date) -> dict:
    """GD1: the grid of two roster plans for `manager` (before / after: week ->
    (active, il), advice_v2.grid_roster's), each day of `weeks` from first_day:
    the rows (numbers: summary_text's) and the card's "view" (hub_v2.grid.
    plan_view's strings). One definition for the move card and both teams of
    the trade card."""
    from collections import Counter
    from .hub_v2 import grid as gd
    shown = gd.plan_weeks_of(g.wk_dates, [int(w) for w in weeks], first_day)
    others = (g.fa_av, g.src.next_av, g.src.av)
    view = gd.plan_view(g.src, manager, shown, before, after, g.today, _positions(g), others=others,
                        memo={})
    out = []
    for wk in shown:
        rows, tot = [], {"starts": [0, 0], "light": [0, 0], "over": [0, 0], "empty": [{}, {}]}
        for x in view["rows"][wk["w"]]:
            a, b = x["day_before"], x["day_after"]
            ea = dict(Counter(a.open_s[0])) if a.nba else {}
            eb = dict(Counter(b.open_s[0])) if b.nba else {}
            for i, (y, e) in enumerate(((a, ea), (b, eb))):
                tot["starts"][i] += y.starts[0]
                tot["light"][i] += int(y.light)
                tot["over"][i] += int(y.over)
                for k, v in e.items():
                    tot["empty"][i][k] = tot["empty"][i].get(k, 0) + v
            bb, ba = gd.bench_count(a), gd.bench_count(b)
            rows.append({"d": x["d"].isoformat(), "nba": a.nba, "before": a.starts[0], "after": b.starts[0],
                         "delta": b.starts[0] - a.starts[0], "kind_before": a.kind, "kind_after": b.kind,
                         "empty_before": ea, "empty_after": eb, "maybe": [len(a.maybe), len(b.maybe)],
                         "bench_before": bb, "bench_after": ba,
                         "changed": bool(b.starts[0] != a.starts[0] or bb != ba)})
        out.append({"week": int(wk["w"]), "days": rows, "starts": tot["starts"], "light_days": tot["light"],
                    "over_days": tot["over"], "empty_seats": tot["empty"]})
    return {"weeks": out, "counts": "Team > Schedule's: the sure players' exact fill (a Q's game not counted)",
            "plans": "the roster plans the numbers are priced on, week by week (returns at each window)",
            "view": {"weeks": view["weeks"], "notes": view["notes"]}}


def _grid_old(g, manager: str, result: dict) -> dict:
    """The grid before GD1 (a result priced without "plan_grid"): the plan's
    activation at this window and the request's steps on the rosters as they
    stand."""
    from .hub_v2 import grid as gd
    src, fa_av = g.src, g.fa_av
    kw = result["_known"]
    base = _act_steps(kw.get("act_before"))
    base_after = _act_steps(kw.get("act_after"))
    K = kw.get("claim_week")
    K_day = g.wk_dates[K][0] if K else None
    monday = [s for s in result["steps"] if s["kind"] in ("monday", "chat")]
    claim = [s for s in result["steps"] if s["kind"] == "claim"]
    first_day = max(g.today, g.wk_dates[result["horizon"]["first_week"]][0])

    def mv(s):
        to_il = s["move"]["add"] if s["move"]["kind"] == "il_stash" else s["move"]["to_il"]   # AR3: in, to IL
        return {"add": s["move"]["add"], "drop": s["move"]["drop"], "to_il": to_il}
    weeks = []
    for w in result["report_weeks"]:
        days = [d for d in g.wk_dates[int(w)] if d >= first_day]
        rows, tot = [], {"starts": [0, 0], "light": [0, 0], "over": [0, 0], "empty": [{}, {}]}
        for d in days:
            after_steps = list(base_after) + [mv(s) for s in monday] + \
                ([mv(s) for s in claim] if K_day and d >= K_day else [])
            a, ea = _fill(src, fa_av, manager, d, base)
            b, eb = _fill(src, fa_av, manager, d, after_steps)
            for i, (x, e) in enumerate(((a, ea), (b, eb))):
                tot["starts"][i] += x.starts[0]
                tot["light"][i] += int(x.light)
                tot["over"][i] += int(x.over)
                for k, v in e.items():
                    tot["empty"][i][k] = tot["empty"][i].get(k, 0) + v
            # BN1: the bench both ways, the hub cell's own "+N" (grid.bench_count, one definition)
            bb, ba = gd.bench_count(a), gd.bench_count(b)
            rows.append({"d": d.isoformat(), "nba": a.nba, "before": a.starts[0], "after": b.starts[0],
                         "delta": b.starts[0] - a.starts[0], "kind_before": a.kind, "kind_after": b.kind,
                         "empty_before": ea, "empty_after": eb, "maybe": [len(a.maybe), len(b.maybe)],
                         "bench_before": bb, "bench_after": ba,
                         "changed": bool(b.starts[0] != a.starts[0] or bb != ba)})
        weeks.append({"week": int(w), "days": rows, "starts": tot["starts"], "light_days": tot["light"],
                      "over_days": tot["over"], "empty_seats": tot["empty"]})
    return {"weeks": weeks, "counts": "Team > Schedule's: the sure players' exact fill (a Q's game not counted)"}


# =============================================================================
# the live path
# =============================================================================

def _why_not_fn(ctx):
    """The ledger's reasons a name is not a free agent (move_ledger's own
    pool / reserved_by / the rosters / PLAYERLIST, in make_entry's order)."""
    from . import move_ledger as ml
    from .data_loader import roster_index
    lv = ctx.live_entries()
    rostered = roster_index(ctx.world.rosters)

    def why(name):
        r = ml.reserved_by(lv, name)
        if r is not None:
            return (f"{name} is reserved: {r['parsed']['manager']} claimed him in the chat (ledger entry "
                    f"{r['id']}, {r['claimed_at'][:16].replace('T', ' ')} Pacific; rule 10).")
        own = rostered.get(name)
        if own is not None:
            return f"{name} is on {own}'s roster."
        if ml._in(name, ctx.world.playerlist) is None:
            return (f"{name} is not in data/PLAYERLIST.xlsx (Yahoo's player list): the engine cannot place or "
                    "price him.")
        return None
    return why


def _also_wanted_fn(latest: Optional[dict]):
    """[[manager, [where, ...]]] for an add in another manager's latest Advice: every goal and option he is shown
    (advice_live.also_advised, the Advice page's own list: E1, 12-23)."""
    from .advice_live import advised_adds, also_advised
    adds = advised_adds(latest) if latest else {}
    return lambda manager, add: [[o, ws] for o, ws in also_advised(latest or {}, manager, add, adds)]


def check_without(ctx, req: Request) -> None:
    """GM6: "without entry N" is his own live ledger entry, and ctx was built without it."""
    from . import move_ledger as ml
    e = next((x for x in ml.entries(ctx.rows, ctx.states) if x["id"] == req.without), None)
    mine = e is not None and (req.manager == e["parsed"].get("manager") if e["kind"] == "move" else
                              any(s["manager"] == req.manager for s in e["parsed"]["sides"]))
    if not mine:
        raise _refuse(f"There is no entry {req.without} of {req.manager}'s in the ledger.")
    if not e["voided"]:
        raise RuntimeError(f"entry {req.without} is still in the inputs (move_ledger.without_entry)")
    if ml.state_of({**e, "voided": None}, ctx.states) != "pending" or not ml.is_open(ctx.world, e):
        raise _refuse(f"Entry {req.without} isn't waiting for a window any more: price the moves without it.")


def price_live(base_path=".", text: str = "", now: datetime = None, ctx=None, with_grid: bool = True) -> dict:
    """The request on today's files: the context (gm_context.load), the
    checks, the pricing, the grid. Returns the result with "as_of", the run
    the tags and stakes came from, and the seconds."""
    from . import advice_goals as ag, advice_live as al
    from . import gm_context
    from . import move_ledger as ml
    t0 = time.perf_counter()
    if ctx is None:
        from .data_loader import MANAGERS
        with ml.without_entry(parse(text, list(MANAGERS)).without):
            return price_live(base_path, text, now, gm_context.load(base_path, now), with_grid)
    t_ctx = round(time.perf_counter() - t0, 2)
    req = parse(text, ctx.managers)
    if req.without is not None:                          # GM6: the caller loaded ctx inside without_entry
        check_without(ctx, req)
    inp, hz = ctx.inputs, ctx.hz
    first = int(hz.weeks[0])
    chat = getattr(hz, "kind", None) == "chat"
    K = claim_week_of(req, first, chat, inp.world)                         # LC1 (refused here, before loading more)
    hold_week_of(req, first, K)                                             # S8: likewise
    weeks = report_weeks(first, req.weeks, inp.world._weeks, report_from(req, first, chat, K))
    sched = {int(w) for w in inp.world._weeks}
    ow = sorted(set(weeks) | ({first + 1, first + 2} & sched) | ({K, K + 1} & sched if K else set()))
    opp, ties = ctx.opponents(ow)
    latest = ctx.advice_latest()
    from . import move_ledger as ml
    budget = ml.roster_shape()[2]
    checks = Checks(universe=list(ctx.world.universe), why_not=_why_not_fn(ctx), used=ctx.adds_used,
                    also_wanted=_also_wanted_fn(latest),
                    adds_left=lambda w: al.adds_left(ctx.world, ctx.rows, ctx.states, int(w), budget, ctx.managers))
    regular = al.phase_of(first) == "regular_season"
    try:
        rules = ag.NoiseRules.from_config()
    except ag.GoalError:
        rules = None
    label = (f"{hz.effective:%a %m-%d}" + (" (open now)" if hz.kind == "monday" else ""))
    res = price_request(inp, req, opponents=opp, ties=ties, rules=rules, checks=checks, regular_season=regular,
                        window_label=label)
    t_g = time.perf_counter()
    if with_grid:
        res["grid"] = grid(ctx.grid(), req.manager, res)
    res["seconds"] = {"context": t_ctx, "pricing": res.pop("pricing_seconds"),
                      "grid": round(time.perf_counter() - t_g, 2) if with_grid else None,
                      "total": round(time.perf_counter() - t0, 2)}
    res["as_of"] = ctx.now.isoformat(timespec="seconds")
    res["sources"] = {"tags_run": ctx.meta.get("tags_run"), "tags_taken_at": ctx.meta.get("tags_taken_at"),
                      "stakes_run": ctx.meta.get("stakes_run"), "anchor": ctx.meta.get("anchor"),
                      "advice_run": (latest or {}).get("run_id"), "horizon": hz.label(),
                      "window_closes": hz.closes.isoformat(timespec="minutes")}
    res["opponents"] = {str(w): opp[req.manager].get(w) for w in weeks}
    # V5: the team status it was priced under (it moves only which of his keepers Advice protects: the note
    # above a protected drop; never these numbers)
    res["team_status"] = al.status_dict((getattr(inp, "team_status", None) or {}).get(req.manager))
    return res


def public(res: dict) -> dict:
    """The result without the internal keys (for JSON output). T2 / V5 decision 13 (Nick 12-10): plus
    "status_line", the team status line the GM page's pricing card draws (only when his status was set)."""
    out = {k: v for k, v in res.items() if not k.startswith("_")}
    line = status_line(res.get("team_status"), you=True)
    if line:
        out["status_line"] = line
    return out


def status_line(tsd, you: bool = False):
    """V5: the one sentence saying his team status was set (Win-now or Rebuild) and what it changes -- the GM's
    summary (his) and the page's card (you=True: "your"). None when Balanced or not set."""
    tsd = tsd or {}
    if not tsd.get("priced_for"):
        return None
    return (f"Team status: {tsd['label']} (it changes Advice's picks and which of {'your' if you else 'his'} keepers "
            "Advice protects; not these numbers).")


# =============================================================================
# the text
# =============================================================================

def _pct(x, signed=True) -> str:
    if x is None:
        return "\u2014"
    v = round(100.0 * float(x), 9)                       # the float drift first: 0.6275 prints 62.8, as the card does
    return (f"{v:+.1f}%" if signed else f"{v:.1f}%").replace("-", "\u2212")


def _pts(x) -> str:
    return "\u2014" if x is None else f"{float(x):+.1f}".replace("-", "\u2212")


def _seats(e: dict) -> str:
    return ", ".join(f"{k}\u00d7{v}" for k, v in sorted(e.items())) or "none"


def _md(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%a} {d:%m-%d}"


def _joins(iso: Optional[str], week: int) -> str:
    """"Mon 12-21 (week 9)", or "week 9's Monday" without a date."""
    return f"{_md(iso)} (week {week})" if iso else f"week {week}'s Monday"


def _week_lines(xs: list) -> list:
    out = []
    for x in xs:
        if x["dwp"] is None:
            wp = "no matchup"
        else:
            from .gm_trade import printed_change             # the change as printed (Nick 12-24)
            wp = (f"vs {x['opponent']} {_pct(x['wp_before'], False)} \u2192 {_pct(x['wp_after'], False)} "
                  f"({_pct(printed_change(x['wp_before'], x['wp_after'], True))})")
        long = f" ({x['days']} days)" if x["days"] > 7 else ""
        tail = "" if x.get("changes", True) else " (before the claim joins: unchanged)"
        # E16: the simulation's average (a player may miss a game), named so: the grid below counts the plan's own starts
        st = f"; average starts {_pts(x['dstarts'])}" if x.get("dstarts") is not None else ""
        out.append(f"  Wk {x['week']}{long}: {wp}; points {_pts(x['dpts'])}{st}{tail}")
    return out


def _noise_line(n: Optional[dict]) -> Optional[str]:
    if not n or n.get("bar") is None:
        return None
    if n["within"]:
        return (f"  Within the noise: the reported weeks' change ({_pct(n['gain'])}) is inside the nightly's "
                f"bar (\u00b1{_pct(n['bar'], False)}). Not a gain.")
    return f"  Clears the noise bar (\u00b1{_pct(n['bar'], False)})."


def _odds_line(o: Optional[dict]) -> Optional[str]:
    if not o or o.get("title") is None:
        return None
    s = f"  Title odds (League Champion) {_pct(o['title'])}"
    if o.get("playoff") is not None:
        s += f"; Playoff Champion {_pct(o['playoff'])} (from the bracket weeks' points only)"
    return s


def _day_changed(d: dict) -> bool:
    """A grid day the text lists (BN1): its starts or its bench changed. A row
    from before BN1 (no bench) counts its starts only."""
    if "changed" in d:
        return bool(d["changed"])
    return bool(d["delta"])


def day_change_text(d: dict) -> str:
    """BN1: one changed day. "Tue 12-15: +1 start (1 \u2192 2)"; "Wed 12-16:
    10 starts; bench 1 \u2192 0" (the starts didn't move); "Thu 12-17: +1 start
    (9 \u2192 10); bench 1 \u2192 0"."""
    head = f"{_md(d['d'])}: "
    dl = int(d["delta"])
    if dl:
        sign = "+" if dl > 0 else "\u2212"
        s = f"{head}{sign}{abs(dl)} start{'' if abs(dl) == 1 else 's'} ({d['before']} \u2192 {d['after']})"
    else:
        s = f"{head}{d['after']} start{'' if int(d['after']) == 1 else 's'}"
    bb, ba = d.get("bench_before"), d.get("bench_after")
    if bb is not None and ba is not None and bb != ba:
        s += f"; bench {bb} \u2192 {ba}"
    return s


def _choice_lines(res: dict) -> list:
    """GG1: the players who can come back from IL in these weeks, and what each choice does to the win chances, as the
    card's buttons say them (the default is what the weeks above show)."""
    view = ((res.get("grid") or {}).get("view")) or {}
    sts, rows = view.get("states") or [], (res.get("only") or {}).get("states") or []
    out = []
    for c in sts[0]["cards"] if sts else []:
        out.append(f"  {c['title']}. " + (c["why"] + " " if c["why"] else "") + "His card's choices:")
        for x in c["choices"]:
            wk = "; ".join(f"wk {r['week']} {_pct(r['wp_after'], False)}" for r in rows[x["to"]]
                           if r["wp_after"] is not None)
            out.append(f"    {x['t']}" + (f" ({x['s']})" if x["s"] else "") + (f": {wk}" if wk else ""))
        if c["note"]:
            out.append(f"    {c['note']}")
    return out


WITHOUT_TAIL_RE = re.compile(r";\s*without\s+entry\s+(?P<n>\d+)\b", re.I)      # GM6


def summary_text(res: dict, *, max_days: int = 12) -> str:
    """The short text: what each step does, the whole plan, the grid's
    changed days, the noise, the sources. Plain text (an issue comment)."""
    h = res["horizon"]
    L = []
    kind = ("Monday move (this week's window)" if h["kind"] == "monday"
            else f"chat claim (joins week {h['first_week']}'s Monday)")
    src = res.get("sources") or {}
    L.append(f"**Price:** `{res['request']}`")
    now = any(s["kind"] in ("monday", "chat") or (s["kind"] == "hold" and not s.get("hold_week"))
              for s in res["steps"])
    K = h.get("claim_week")
    head = f"{kind}; adds count in week {h['budget_week']}." if now else ""
    if K:                                                   # LC1: the claim's Monday and add, said once
        head += (" " if head else "") + f"Chat claim \u00b7 joins {_joins(h.get('claim_joins'), K)} \u00b7 uses a week-{K - 1} add."
    if any(s["kind"] == "activate" for s in res["steps"]):       # GM6
        head = f"At {_joins(res['steps'][0].get('joins'), res['steps'][0]['joins_week'])}'s window; no add used."
    wo = WITHOUT_TAIL_RE.search(res["request"])
    if wo:
        L.append(f"Priced as if his ledger entry {wo['n']} (the plan that no longer holds) weren't there.")
    L.append(f"{head} Priced {res.get('as_of', '')[:16].replace('T', ' ')} "
             f"Pacific on the tags and stakes of run {src.get('tags_run', '?')}.")
    for n in res.get("notes") or []:
        L.append(n)
    line = status_line(res.get("team_status"))              # V5: his status, when he set Win-now or Rebuild
    if line:
        L.append(line)
    only = res.get("only") or {}
    if only.get("error"):
        L.append(f"(The do-nothing grid couldn't be made: {only['error']} The weeks below count the plan with his injured "
                 "players activated.)")
    new = bool(only.get("weeks"))                            # GG1: the weeks are said once, for the whole request
    wk_ = lambda s: [] if new else _week_lines(s["weeks"])                                 # noqa: E731
    nz_ = lambda s: None if new else _noise_line(s.get("noise"))                           # noqa: E731
    for s in res["steps"]:
        L.append("")
        if s["kind"] == "hold":
            at = (f"at {_joins(s.get('joins'), s['hold_week'])}" if s.get("hold_week") else "at this window")
            L.append(f"Step {s['step']}: hold {', '.join(s['hold'])} in IL {at}")
            for n in s.get("notes") or []:
                L.append(f"  {n}")
            if s.get("weeks"):
                L += wk_(s)
                for x in (nz_(s), _odds_line(s.get("odds"))):
                    if x:
                        L.append(x)
            continue
        if s["kind"] == "activate":                         # GM6
            L.append(f"Step {s['step']}: {s['activate']} out of his IL slot, {s['drop']} dropped")
            L += wk_(s)
            for x in (nz_(s), _odds_line(s.get("odds"))):
                if x:
                    L.append(x)
            if s.get("drop_keep") is not None:
                k = s["drop_keep"]
                L.append(f"  {s['drop']}'s keep chance: " + ("under 0.1%" if 0 < k < 0.0005 else f"{100 * k:.1f}%"))
            L += [f"  {n}" for n in s.get("notes") or []]
            continue
        mo = s["move"]
        what = f"Step {s['step']}: {mo['describe']}"
        if s["kind"] == "claim":
            what += (f" (chat claim \u00b7 joins {_joins(s.get('joins'), s['joins_week'])} \u00b7 uses a "
                     f"week-{s['budget_week']} add)")
        L.append(what + f"; week {s['budget_week']} adds left {s['adds_left_before']} \u2192 {s['adds_left_after']}")
        if s.get("activation"):
            from .advice_v2 import step_il_drops, step_stays
            a = s["activation"]                          # AF1: a returner the step drops goes from his IL slot
            gone = [f"{n} from IL" if n in step_il_drops(a) else n for n in a.get("drops") or []]
            L.append(f"  (with the plan's activation step: {', '.join(step_stays(a))} back"
                     + (f", {', '.join(a['place'])} to IL" if a.get("place") else "")
                     + (f", dropping {', '.join(gone)}" if gone else "") + ")")
        L += wk_(s)
        if s["horizon"]["flat"] and not new:
            L.append("  Flat: the two horizon weeks' win chance moves under 0.5% (Advice ranks it on points).")
        for x in (nz_(s), _odds_line(s.get("odds"))):
            if x:
                L.append(x)
        if mo.get("drop"):
            k = s.get("drop_keep")
            kt = "\u2014" if k is None else ("under 0.1%" if 0 < k < 0.0005 else f"{100 * k:.1f}%")   # DEC1
            L.append(f"  {mo['drop']}'s keep chance: {kt}")
        if mo.get("kind") == "il_stash":
            L.append("  To IL \u00b7 no drop" + (f" \u00b7 back week {s['back_week']}" if s.get("back_week") else
                                                " \u00b7 not back in the plan's weeks"))
        elif s.get("standin_week") and mo.get("drop"):
            L.append(f"  Drops {mo['drop']}; his spot is filled by a replacement-level pickup (week "
                     f"{s['standin_week']}, uses an add): the plan's stand-in, priced at that level.")
        if s.get("followup_drop"):
            who = mo["to_il"] or mo["add"]
            L.append(f"  Next window the plan drops {s['followup_drop']} when {who} returns."
                     if s["followup_drop"] != who else f"  Next window the plan drops {who} from IL.")
        if s.get("also_wanted_by"):
            L.append("  Also in " + "; ".join(f"{o}'s advice ({', '.join(w)})" for o, w in s["also_wanted_by"])
                     + ": another team may take him first.")
        for n in s.get("notes") or []:
            L.append(f"  {n}")
    several = len([s for s in res["steps"] if s.get("weeks")]) > 1
    if new:
        L.append("")
        L.append("The weeks, doing nothing \u2192 only this " + ("request" if len(res["steps"]) > 1 else "move")
                 + " (what his card and its grid show; no other move is made):")
        L += _week_lines(only["weeks"])
        for x in (_noise_line(only.get("noise")), _odds_line(res["total"].get("odds")) if several else None):
            if x:
                L.append(x)
        L += _choice_lines(res)
        L.append(f"  {TITLE_NOTE}")
    elif several:
        t = res["total"]
        L.append("")
        L.append("The whole plan, against standing pat:")
        L += _week_lines(t["weeks"])
        for x in (_noise_line(t.get("noise")), _odds_line(t.get("odds"))):
            if x:
                L.append(x)
    gr = res.get("grid")
    if gr:
        L.append("")
        L.append("Starts and bench by day (Team \u203a Schedule's count, before \u2192 after; "
                 "bench: players with a game left on the bench). These are his card's starts; the average starts above "
                 "allow for games a player may miss:")
        shown = 0
        for w in gr["weeks"]:
            b, a = w["starts"]
            dd = a - b
            ds = f"+{dd}" if dd > 0 else ("\u2212" + str(-dd) if dd < 0 else "0")
            L.append(f"  Wk {w['week']}: {b} \u2192 {a} ({ds}); light days "
                     f"{w['light_days'][0]} \u2192 {w['light_days'][1]}; overflow days {w['over_days'][0]} \u2192 "
                     f"{w['over_days'][1]}; empty seat-days {_seats(w['empty_seats'][0])} \u2192 "
                     f"{_seats(w['empty_seats'][1])}")
            for d in w["days"]:
                if _day_changed(d) and shown < max_days:
                    L.append(f"    {day_change_text(d)}")
                    shown += 1
        more = sum(1 for w in gr["weeks"] for d in w["days"] if _day_changed(d)) - shown
        if more > 0:
            L.append(f"    (and {more} more changed days in the JSON)")
    sec = res.get("seconds") or {}
    if sec:
        L.append("")
        L.append(f"Seconds: {sec.get('total')} (inputs {sec.get('context')}, pricing {sec.get('pricing')}, "
                 f"grid {sec.get('grid')}).")
    return "\n".join(L)
