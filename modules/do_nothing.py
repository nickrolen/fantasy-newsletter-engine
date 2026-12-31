"""
do_nothing.py -- GG1: THE GAMES GRID'S TWO ROSTERS (claude/HANDOFF_GG1_GAMES_GRID_DO_NOTHING_2026-12-30.md s.1).

Nick, 12-30: "the games grid shows me what my lineup looks like over the next 3 weeks if I did nothing and made no
moves, and then what it would look like if I made ONLY this one move and no other moves, which to me is the function
of the games grid." And on a player back from IL: "there should also be an option to just leave the guy in IL and do
nothing. And honestly I think that should be the default setting."

THE ONE DEFINITION, for manager m over the grid's weeks. The grid's cells, borders and totals, the starts change, Win %
by week and Proj points read it, on Market > Advice, the GM's move card and both teams of its trade card:

    D  do nothing      (nothing)  his roster as it stands (active and IL) plus the moves already posted in the ledger,
                       each from its own window. Nothing else: a returner stays in his IL slot and scores nothing,
                       nobody is placed on IL, nobody is dropped, no stand-ins.
    M  only this move  (lay_out)  D plus the option's own moves from the window they join.
    C  a returner's choice        for each player in IL who can be activated at a window inside the grid: from that
                       window, M with him active and one player dropped. In order: leave him in IL (the default); the
                       engine's pick; the next two closest by the plan's own measure (roster_plan's activation_detail).
                       With an open active spot, "nobody dropped" replaces the drops. Where the plan puts a hurt player
                       in the slot the returner leaves, that swap is the pick. Never a protected keeper, never a
                       returner (the one activation rule's own candidates).

EVERY CHANGE IS AGAINST D; D itself never activates anyone, whatever is picked.

RULE 3. When a returner is healthy at a window the option's own moves are made in, the league allows no move there until
he is activated: "leave him in IL" is then not offered and the engine's pick is the default. The check is
roster_plan._hold_blocks, the plan's own (at the open window today's tag: Q, D, O and OFS may stay). "Leave him" is also
not offered when the move needs his IL slot.

WHAT IT DOES NOT TOUCH: title odds, the ranking, every score, Balanced's plan, the goals and the opponents stay on the
realistic roster plan (advice_v2._plan: returners activated). Nick, 12-30: "it is ok for title odds and the move ranking
to keep assuming you bring your stars back from IL." In a trade, a week the two sides meet uses each side's own D or M
for both, so their chances add to 100 (theirs=).

The draws are the pricing's own (advice_v2._scores: the run's seed and simulations, memoised by roster and week), so D
and M share every draw, and D is free after its first use. The windows are walked with roster_plan._apply_known (the one
way a known move is applied) and the drops come from the one activation rule: no second copy of either.

    nothing(inputs, m, weeks) -> {week: Stand}
    lay_out(inputs, m, moves, weeks, P=...) -> Layout      every pairing of choices, legal ones only (no simulation)
    price(inputs, layout, ...) -> Priced                   each pairing's weeks, against D
    pack(priced) -> dict, states(packed) -> list           numbers only, for advice_latest.json; read back in full
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Mapping, Optional, Sequence

from . import advice_v2 as av, roster_plan as rp

MAX_STATES = 16          # one move's pairings: two returners, four choices each. More are trimmed (trim)
TEAM_STATES = 200        # a manager's listed moves together (the run's time, and his Advice page's one lazy part)
NEXT_CHOICES = 2         # "the next two closest"


class NothingError(RuntimeError):
    """An input D or M needs is missing or inconsistent; it is named. Never defaulted."""


class Illegal(ValueError):
    """The slots or the rosters do not allow this set of moves (that pairing is not offered)."""


@dataclass(frozen=True)
class Stand:
    """One week's roster: who can start, who sits in an IL slot (scores nothing)."""
    active: tuple
    il: tuple
    placed: frozenset = frozenset()       # put in IL at this week's own window: there all week
    joined: frozenset = frozenset()       # added by a posted or an own move: no keep chance yet

    def names(self) -> frozenset:
        return frozenset(self.active) | frozenset(self.il)


def origin(inputs):
    """The run's own inputs: a held start's (AP1) carry an earlier choice, which D and M never read."""
    while inputs.origin is not None:
        inputs = inputs.origin
    return inputs


def walk(inputs, manager: str, extra: Optional[dict], weeks: Sequence[int], *, strict: bool = True) -> dict:
    """{week: Stand}: the roster as it stands, the ledger's posted moves and `extra` (known moves, advice_v2.known_for's
    encoding), each from its own window. strict: RAISES Illegal when the slots do not hold it; False: a step on the way
    to a pairing, whose slots are checked once it is whole."""
    from .data_loader import PlayerIndex
    a = origin(inputs).plan.args
    if manager not in a["rosters"]:
        raise NothingError(f"{manager} has no roster in the plan")
    rules = a["rules"]
    use = rules if strict else {**rules, "il_slots": 10 ** 6}
    known = av.merge_known(a.get("known") or {}, extra or {})
    names = list(a["rosters"][manager])
    idx = PlayerIndex({n: n for n in names})
    il = [idx.get(n) for n in (a.get("il_slots") or {}).get(manager, [])]
    if any(n is None for n in il):
        raise NothingError(f"{manager}'s IL slots name a player who is not on his roster")
    s = {"active": [n for n in names if n not in il], "il": il, "joined": set()}
    state = {manager: s}
    todo = sorted(int(w) for w, by in known.items() if manager in by)
    out = {}
    for w in sorted(int(x) for x in weeks):
        if w < int(a["start_week"]):
            raise NothingError(f"week {w} is before the plan's first week {a['start_week']}")
        placed = set()
        while todo and todo[0] <= w:
            k = todo.pop(0)
            try:
                done = rp._apply_known(state, manager, known[k][manager], k, a["players"], use)
            except ValueError as e:
                raise Illegal(str(e)) from None
            if k == w:
                placed = {x[3:] for x in done if x.startswith("IL+")}
            if strict and len(s["active"]) > int(rules["active_spots"]):
                raise Illegal(f"week {k}: {manager} would have {len(s['active'])} active players "
                              f"({rules['active_spots']} spots)")
        out[w] = Stand(tuple(sorted(s["active"])), tuple(sorted(s["il"])), frozenset(placed), frozenset(s["joined"]))
    return out


def nothing(inputs, manager: str, weeks: Sequence[int]) -> dict:
    """D: {week: Stand}."""
    return walk(inputs, manager, None, weeks)


def own_moves(moves: Sequence, window: int) -> dict:
    """An option's own moves as known moves at their window: no activation step and no follow-up drop (those are the
    realistic plan's)."""
    return av.merge_known(*[av.known_for(mo, int(window)) for mo in moves])


# =============================================================================
# the choices
# =============================================================================

@dataclass(frozen=True)
class Choice:
    kind: str                     # leave | cut | open | swap
    cut: Optional[str] = None     # who goes (swap: who takes the IL slot, nobody dropped)
    pick: bool = False            # the engine's pick
    more: Optional[float] = None  # the long-run points his loss costs over the pick's (None: not measured)
    tied: bool = False            # the plan's measure cannot tell him from the pick
    days: Optional[int] = None    # cuts a player this move added: the days he would have been here

    @property
    def action(self) -> tuple:
        return (self.kind, self.cut)


@dataclass(frozen=True)
class Returner:
    player: str
    week: int
    forced: str = ""              # why "leave him in IL" is not offered: healthy | slot | ""
    blocks: bool = True           # left in IL, he blocks every other move (rule 3)
    tag: str = ""                 # today's tag, when that is what lets him stay


@dataclass
class State:
    """One pairing of choices and its rosters."""
    picks: tuple                  # the chosen Choice per returner
    stands: dict

    @property
    def actions(self) -> tuple:
        return tuple(c.action for c in self.picks)


@dataclass
class Layout:
    manager: str
    weeks: tuple
    base: dict                    # D
    states: list                  # State; [0] is the default
    rental: list                  # [(player, days)]: a new player the realistic plan cuts inside the grid
    returners: list = field(default_factory=list)      # Returner, by window
    tree: dict = field(default_factory=dict)           # {the picks so far (actions): the next returner's [Choice]}
    capped: bool = False          # too many pairings: each returner's choices with the others at their default


class _World:
    """The plan's own readings for one manager: windows, tags, availability, the one activation rule."""

    def __init__(self, inputs, manager: str, memo: Optional[dict]):
        from .data_loader import PlayerIndex
        self.inputs, self.m = origin(inputs), manager
        a = self.a = self.inputs.plan.args
        self.rules, self.players = a["rules"], a["players"]
        self.tags = PlayerIndex({str(n): str(t).upper() for n, t in (a.get("statuses") or {}).items()})
        self.memo = {} if memo is None else memo

    def day(self, w: int):
        return av.window_day(self.inputs.plan, int(w))

    def tag_now(self, w: int) -> bool:
        return self.a.get("open_day") is not None and int(w) == int(self.a["start_week"])

    def back(self, n: str, w: int) -> bool:
        """The plan's own rule for who can be activated at the window (roster_plan.build, step 1)."""
        p = self.players.get(n)
        if self.tag_now(w) and rp._held_by_tag(p, self.tags.get(n), self.rules):
            return False
        return rp._available_from(p, int(w), self.day(w))

    def blocks(self, n: str, w: int) -> bool:
        return rp._hold_blocks(self.players.get(n), self.tags.get(n), int(w), self.day(w), self.tag_now(w), self.rules)

    def rule(self, stand: Stand, w: int, n: str, back: Sequence[str]) -> tuple:
        """(the pick or None, its detail row or None): THE ONE ACTIVATION RULE (roster_plan._activation) for bringing n
        back at w's window on this roster, one player over."""
        active = [x for x in stand.active if x != n] + [n]
        il = [x for x in stand.il if x != n]
        key = ("gg1rule", self.m, int(w), tuple(sorted(active)), tuple(sorted(il)), n, tuple(sorted(back)))
        if key not in self.memo:
            s = {"active": active, "il": il, "standins": set(), "joined": set(stand.joined)}
            try:
                d, det, _r = rp._activation(self.m, int(w), s, list(dict.fromkeys([n, *back])), 1, self.players.get,
                                            self.a.get("drops"), list(self.a["rosters"]))
            except rp.ActivationError:
                d, det = [], []                     # nobody he may drop: no drop is offered
            self.memo[key] = (d[0] if d else None, det[0] if det else None)
        return self.memo[key]


def _losses(row: Optional[dict], pick: str) -> list:
    """[(name, more, tied)] of a detail row's next closest, `more` against the pick's own loss."""
    if not row:
        return []
    first = (row.get("measurements") or [None])[0]
    base = first["loss"] if first and first["player"] == pick else row["loss"]
    return [(n, round(float(v) - float(base), 3), n in (row.get("tied") or [])) for v, n in row.get("next") or []]


def _plan_row(world: _World, P: dict, w: int, n: str, stand: Stand, followups: Sequence[str], gone: frozenset,
              step: Optional[dict]) -> tuple:
    """(the realistic plan's own drop for n at w, its detail row) when the plan had this very roster there; else
    (None, None) and the one rule is asked on the roster shown. step: the activation step the option's plan was priced
    after (advice_v2.activation_step at w), whose drops were chosen before the option's moves: they are the pick."""
    if step and n in step["back"]:
        return next((x for x in step["drops"] if x in stand.active and x not in step["back"]), None), None
    v = (P.get(int(w)) or {}).get(world.m) or {}
    acts = list(v.get("activated") or [])
    if n not in acts:
        return None, None
    drops, fus = list(v.get("activation_drops") or []), [x for x in followups if x]
    there = (set(v["active"]) | set(drops) | set(fus)) - gone - {x for x in acts if x != n and x in stand.il}
    if there != set(stand.active) | {n}:
        return None, None
    pick = next((x for x in fus + drops if x in stand.active and x not in acts), None)
    row = next((d for d in v.get("activation_detail") or [] if d["player"] == pick), None)
    return pick, row


def _swap(world: _World, P: dict, w: int, n: str, stand: Stand) -> Optional[str]:
    """The hurt player the realistic plan has in IL at w where it brings n back with nobody left to drop: he takes n's
    slot. None: no swap."""
    v = (P.get(int(w)) or {}).get(world.m) or {}
    if n not in (v.get("activated") or []) or any(x in stand.active for x in v.get("activation_drops") or []):
        return None
    return next((x for x in stand.active if x in v["il"]), None)


def _choices(world: _World, P: dict, r: Returner, stand: Stand, followups: Sequence[str], gone: frozenset,
             back: Sequence[str], adds: Mapping[str, int], step: Optional[dict] = None) -> list:
    """r's choices on the roster at his window (he is in IL there), in Nick's order."""
    n, w = r.player, r.week
    out = [] if r.forced else [Choice("leave")]
    if len(stand.active) + 1 <= int(world.rules["active_spots"]):
        return out + [Choice("open", pick=True)]
    swap = _swap(world, P, w, n, stand)
    pick, row = (None, None) if swap else _plan_row(world, P, w, n, stand, followups, gone, step)
    near = [x for x in _losses(row, pick) if x[0] in stand.active and x[0] not in back]
    if pick is None or len(near) < NEXT_CHOICES:
        p2, row2 = world.rule(stand, w, n, back)
        if pick is None:
            pick, near = p2, _losses(row2, p2)
        elif p2 is not None:
            have = {pick} | {x[0] for x in near}
            # (against another player's loss: no gap to the pick is known)
            near += [(x, None, False) for x in [p2] + [y[0] for y in _losses(row2, p2)] if x not in have]

    def days(x):
        j = adds.get(x)
        return None if j is None else (world.day(w) - world.day(j)).days
    if swap:                                             # (nothing is lost by it, so no drop's gap to it is said)
        names = [x for x in ([] if pick is None else [pick]) + [y[0] for y in near] if x != swap]
        return out + [Choice("swap", swap, True)] + [Choice("cut", x, days=days(x)) for x in names[:NEXT_CHOICES]]
    if pick is None:
        return out
    out.append(Choice("cut", pick, True, days=days(pick)))
    return out + [Choice("cut", x, False, more, tied, days(x)) for x, more, tied in near[:NEXT_CHOICES]]


def _known_choice(m: str, r: Returner, c: Choice) -> dict:
    if c.kind == "leave":
        return {}
    swap = c.kind == "swap"
    return {r.week: {m: {"il_place": [c.cut] if swap else [], "drop": [c.cut] if c.cut and not swap else [], "add": [],
                         "il_activate": [r.player]}}}


def lay_out(inputs, manager: str, moves: Optional[dict], weeks: Sequence[int], *, P: dict,
            held: Optional[Mapping[str, int]] = None, followups: Optional[Mapping[int, Sequence[str]]] = None,
            steps: Sequence[Optional[dict]] = (), memo: Optional[dict] = None) -> Layout:
    """D, and M with every pairing of its returners' choices. moves: the option's own known moves (own_moves; a trade's
    Trade.known()); P: the realistic roster plan with the option (what the engine's pick is read off); held: {player:
    the last week the option itself keeps him in IL}; followups: {week: the plan's drops for the move's own IL
    placement}; steps: the activation steps P was built with (advice_v2.activation_step). RAISES Illegal when no
    pairing is legal."""
    at_step = {int(s["week"]): s for s in steps if s}
    weeks = tuple(sorted(int(w) for w in weeks))
    world = _World(inputs, manager, memo)
    moves = moves or {}
    held = dict(held or {})
    mine = {int(w): by[manager] for w, by in moves.items() if manager in by}
    own = sorted(w for w, e in mine.items() if any(e.get(k) for k in rp.LEDGER_PARTS))
    base = nothing(inputs, manager, weeks)
    m0 = walk(inputs, manager, moves, weeks, strict=False)
    canon = lambda n: world.players.canonical(n) or n                                      # noqa: E731
    adds = {canon(n): w for w, e in mine.items() for n in list(e.get("add") or []) + list(e.get("add_il") or [])}
    posted = {n for by in (world.a.get("known") or {}).values() for n in (by.get(manager) or {}).get("il_activate") or []}
    windows = []
    for w in weeks:
        try:
            world.day(w)
            windows.append(w)
        except KeyError:                                # the locked week under way: no window in it
            continue
    found = []
    for w in windows:
        acts = set(((P.get(w) or {}).get(manager) or {}).get("activated") or [])
        for n in m0[w].il:
            if n in {r.player for r in found} or n in m0[w].placed or n in posted or int(held.get(n, -1)) >= w:
                continue
            if world.back(n, w) or n in acts:
                forced = any(v >= w and world.blocks(n, v) for v in own)
                blocks = world.blocks(n, w)
                found.append(Returner(n, w, "healthy" if forced else "", blocks,
                                      "" if blocks or not world.tag_now(w) else str(world.tags.get(n) or "")))
    tree, leaves = {}, []

    def grow(i: int, picks: tuple):
        if i == len(found):
            known = av.merge_known(moves, *[_known_choice(manager, r, c) for r, c in zip(found, picks)])
            try:
                leaves.append(State(picks, walk(inputs, manager, known, weeks)))
            except Illegal:
                pass
            return
        r = found[i]
        known = av.merge_known(moves, *[_known_choice(manager, x, c) for x, c in zip(found, picks)])
        try:
            stand = walk(inputs, manager, known, weeks, strict=False)[r.week]
        except Illegal:
            return
        back = [x.player for x, c in zip(found, picks) if c.kind != "leave"]
        gone = frozenset(c.cut for c in picks if c.cut and c.kind == "cut")
        cs = _choices(world, P, r, stand, (followups or {}).get(r.week) or (), gone, back, adds,
                      at_step.get(r.week))
        tree[tuple(c.action for c in picks)] = cs
        for c in cs:
            grow(i + 1, picks + (c,))
    grow(0, ())
    if not leaves:
        walk(inputs, manager, moves, weeks)              # its own reason, when the move alone does not fit
        raise Illegal(f"{manager}: no way to bring {', '.join(r.player for r in found)} back fits the slots")
    rental = []
    for n, j in adds.items():
        for w in [w for w in windows if w > j]:
            v = (P.get(w) or {}).get(manager)
            if v is not None and n not in v["active"] and n not in v["il"]:
                rental.append((n, (world.day(w) - world.day(j)).days))
                break
    # leaves[0], the first legal pairing in Nick's order, is the default
    lay = Layout(manager, weeks, base, leaves, rental, found, tree)
    return trim(lay, 1) if len(leaves) > MAX_STATES else lay


def trim(lay: Layout, level: int) -> Layout:
    """Fewer pairings, when every one does not fit. 1: each returner's choices with the others at their defaults (the
    card says so); 2: of those, only the default and the engine's pick."""
    first = lay.states[0].actions
    keep = [s for s in lay.states if sum(a != d for a, d in zip(s.actions, first)) <= 1]
    if level >= 2:
        keep = [s for s in keep if all(c.pick or c.action == d for c, d in zip(s.picks, first))]
    return replace(lay, states=keep, capped=lay.capped or len(keep) < len(lay.states) and len(lay.returners) > 1)


# =============================================================================
# the numbers
# =============================================================================

def draws(inputs, manager: str, stands: Mapping[int, Stand], weeks: Sequence[int], settings, opponents: Mapping,
          ties: Mapping[int, float], theirs: Optional[Mapping[int, Stand]] = None, partner: Optional[str] = None) -> dict:
    """{week: advice_goals.WeekDraws} of these rosters: advice_goals.plan_weeks' own pricing (the run's draws, the
    opponent on the realistic plan). theirs: a trade partner's rosters, used in the weeks he is the opponent."""
    import numpy as np
    from . import advice_goals as ag
    base = origin(inputs)
    Popp, out = None, {}
    for w in weeks:
        w = int(w)
        if w not in opponents:
            raise NothingError(f"{manager}: no opponent given for week {w} (None means no matchup)")
        st = stands[w]
        sc, games = av._scores(base, manager, st.names(), frozenset(st.il), w, settings)
        o, wins = opponents[w], None
        if o is not None:
            if theirs is not None and o == partner:
                them = (theirs[w].names(), frozenset(theirs[w].il))
            else:
                Popp = av.opponents_plan(base) if Popp is None else Popp
                them = av.plan_roster(Popp, o, w)
            wins = av._win_draws(sc, av._scores(base, o, *them, w, settings)[0], float(ties.get(w, 0.5)))
        out[w] = ag.WeekDraws(w, wins, float(np.mean(sc)), np.asarray(sc, float), float(np.mean(games)))
    return out


@dataclass
class Priced:
    layout: Layout
    base: dict                    # D's {week: WeekDraws}
    states: list                  # each state's {week: WeekDraws}, the layout's order


def price(inputs, layout: Layout, settings, opponents: Mapping, ties: Mapping[int, float], *,
          theirs: Optional["Layout"] = None) -> Priced:
    """Every state's weeks and D's. theirs: a trade partner's layout (his D against D, his default M against M)."""
    m, ws = layout.manager, layout.weeks
    kw = lambda st: {} if theirs is None else {"theirs": st, "partner": theirs.manager}     # noqa: E731
    base = draws(inputs, m, layout.base, ws, settings, opponents, ties, **kw(theirs and theirs.base))
    after = kw(theirs and theirs.states[0].stands)
    return Priced(layout, base, [draws(inputs, m, s.stands, ws, settings, opponents, ties, **after)
                                 for s in layout.states])


def _r(x, k=6):
    return None if x is None else round(float(x), k)


def week_numbers(d: Mapping) -> dict:
    """{str(week): {"wp": win chance (None: no matchup), "pts", "st"}}."""
    return {str(w): {"wp": None if x.wins is None else _r(x.wins.mean()), "pts": _r(x.pts, 3), "st": _r(x.starts, 3)}
            for w, x in sorted(d.items())}


def roster_of(stands: Mapping[int, Stand]) -> dict:
    """{str(week): [active, il]}: advice_v2.grid_rosters' shape."""
    return {str(w): [list(s.active), list(s.il)] for w, s in sorted(stands.items())}


def pack_nothing(stands: Mapping[int, Stand], d: Mapping, now: Stand) -> dict:
    """D for advice_latest.json: its rosters, its numbers, and the roster as it is today ("now": what the posted moves
    change is said against it)."""
    return {"roster": roster_of(stands), "weeks": week_numbers(d), "now": [list(now.active), list(now.il)]}


def pack(p: Priced, day_of) -> dict:
    """M and its choices for advice_latest.json and the GM's result, numbers and names only (hub_v2.grid makes the
    words). Compact: a pairing's choices repeat across states, so they are kept once ("tree": the picks so far ->
    the next returner's choices) and a state holds only the weeks that differ from the default's. states() reads it.
        {"returners": [{"player", "week", "day", "forced", "blocks", "tag"}], "tree": {"": [choice], "0": [...]},
         "states": [{"p": [the choice's place per returner], "r": the roster changes against D
         (advice_v2.roster_diff), "weeks"}], "rental": [[player, days]], "capped"}
    states[0] is the default. day_of(week) -> its window day."""
    lay = p.layout
    base = {int(w): v for w, v in roster_of(lay.base).items()}
    at = {(): ()}                                        # the actions so far -> their places
    tree = {}
    for acts, cs in lay.tree.items():
        for j, c in enumerate(cs):
            at[acts + (c.action,)] = (acts, j)

    def place(acts: tuple) -> list:
        out = []
        while acts:
            prev, j = at[acts]
            out.insert(0, j)
            acts = prev
        return out
    for acts, cs in lay.tree.items():
        tree[".".join(str(j) for j in place(acts))] = [
            {k: v for k, v in (("kind", c.kind), ("cut", c.cut), ("pick", c.pick), ("more", c.more), ("tied", c.tied),
                               ("days", c.days)) if v is not None and v is not False} for c in cs]
    out, first = [], None
    for s, d in zip(lay.states, p.states):
        ws = {str(w) for w in lay.weeks if first is None or (s.stands[w].active, s.stands[w].il)
              != (first[w].active, first[w].il)}
        first = first or s.stands
        diff = av.roster_diff(base, {int(w): v for w, v in roster_of(s.stands).items()})
        out.append({"p": place(s.actions), "r": {w: diff.get(w, {}) for w in sorted(ws, key=int)},
                    "weeks": {w: x for w, x in week_numbers(d).items() if w in ws}})
    return {"returners": [{"player": r.player, "week": r.week, "day": day_of(r.week).isoformat(), "forced": r.forced,
                           "blocks": bool(r.blocks), "tag": r.tag} for r in lay.returners],
            "tree": tree, "states": out, "rental": [[n, int(k)] for n, k in lay.rental],
            **({"capped": True} if lay.capped else {})}


def states(only: Mapping) -> list:
    """pack()'s states in full: [{"r", "weeks", "cards": [{player, week, day, forced ("" | healthy | slot), blocks, tag,
    "on": the choice picked, "choices": [{..., "to": the state a tap leads to}]}]}]. A tap keeps the later returners'
    choices as they are where it can, else their defaults."""
    raw, tree, rets = only["states"], only["tree"], only["returners"]
    act = lambda c: (c["kind"], c.get("cut"))                                              # noqa: E731
    node = lambda p: tree[".".join(str(j) for j in p)]                                     # noqa: E731
    acts = [tuple(act(node(x["p"][:i])[j]) for i, j in enumerate(x["p"])) for x in raw]

    def lead(prefix: tuple, rest: tuple) -> Optional[int]:
        best = None
        for k, a in enumerate(acts):
            if a[:len(prefix)] == prefix:
                n = sum(x == y for x, y in zip(a[len(prefix):], rest))
                if best is None or n > best[0]:
                    best = (n, k)
        return None if best is None else best[1]
    out = []
    for x, a in zip(raw, acts):
        cards = []
        for i, r in enumerate(rets):
            opts = [dict(c, to=lead(a[:i] + (act(c),), a[i + 1:])) for c in node(x["p"][:i])]
            opts = [c for c in opts if c["to"] is not None]
            forced = r["forced"] or ("" if any(c["kind"] == "leave" for c in opts) else "slot")
            cards.append(dict(r, forced=forced, on=next(k for k, c in enumerate(opts) if act(c) == a[i]), choices=opts))
        out.append({"r": {**raw[0]["r"], **x["r"]}, "weeks": {**raw[0]["weeks"], **x["weeks"]}, "cards": cards})
    return out


def today(inputs, manager: str) -> Stand:
    """The roster as it is now, before any posted move."""
    from .data_loader import PlayerIndex
    a = origin(inputs).plan.args
    idx = PlayerIndex({n: n for n in a["rosters"][manager]})
    il = [idx.get(n) for n in (a.get("il_slots") or {}).get(manager, [])]
    return Stand(tuple(sorted(n for n in a["rosters"][manager] if n not in il)), tuple(sorted(il)))


# =============================================================================
# Advice's listed moves (advice_live.goals_payload's last pass)
# =============================================================================

def listed(entry: Mapping) -> list:
    """Every option an entry lists on the page: its options, the closest move and its packages."""
    out = list(entry.get("options") or []) + ([entry["closest"]] if entry.get("closest") else [])
    for ps in ((entry.get("packages") or {}).get("by_k") or {}).values():
        out += list(ps)
    return out


def _moves_of(d: Mapping, manager: str) -> tuple:
    parts = d["moves"] if d.get("moves") is not None else [d]
    return (tuple(av.Move(manager, x["kind"], x["add"], x.get("drop"), x.get("to_il")) for x in parts),
            tuple(x.get("followup_drop") for x in parts))


def advice_pass(inputs, entries: Mapping[str, Sequence[dict]], weeks: Sequence[int], settings, opponents: Mapping,
                ties: Mapping) -> dict:
    """GG1 on the run's advice: {"nothing": {manager: pack_nothing}, "only": {manager: {id: pack}}, "errors": [...]}, and
    each listed option gets "only": its id. Only LISTED moves are priced, each distinct one once, on today's inputs (a
    far goal carried from the nightly included: its moves still stand). Past TEAM_STATES his pairings are trimmed
    ("trimmed": {manager: [trim's level, for packages of at least this many moves]}). One failing is recorded and that option keeps
    its earlier grid; a manager without D keeps all of his."""
    from . import advice_goals as ag
    inputs = origin(inputs)
    w1, w2 = inputs.horizon
    out = {"nothing": {}, "only": {}, "errors": [], "trimmed": {}}
    memo = {}

    def failed(moves, ex):
        what = "; ".join(mo.describe() for mo in moves) or "no add"
        out["errors"].append(f"{m} {what}: {type(ex).__name__}: {ex}")
    for m in sorted(entries):
        for e in entries[m]:
            for d in listed(e):
                d.pop("only", None)                      # (a carried entry's, from another run)
        ids, mine, hold = {}, {}, None
        try:
            opp = {int(w): opponents[m][int(w)] for w in weeks}
            tv = {int(w): float(ties.get((m, int(w)), 0.5)) for w in weeks}
            D = nothing(inputs, m, weeks)
            out["nothing"][m] = pack_nothing(D, draws(inputs, m, D, weeks, settings, opp, tv), today(inputs, m))
        except Exception as ex:                          # noqa: BLE001 -- soft, like every goal; named in the run
            out["errors"].append(f"{m} do nothing: {type(ex).__name__}: {ex}")
            continue
        lays = {}
        for d in [d for e in entries[m] for d in listed(e)]:
            moves, fus = _moves_of(d, m)
            start = d.get("start") or "now"
            sig = (start, tuple(sorted((*(str(x or "") for x in ag.move_id(mo)), fu or "")
                                       for mo, fu in zip(moves, fus))))
            if sig in ids:
                ids[sig].append(d)
                continue
            ids[sig] = [d]
            try:
                inp = inputs
                if start == "hold":
                    hold = av.held_start(inputs, m) if hold is None else hold
                    if hold is None:
                        raise NothingError("the held start is not open any more")
                    inp = hold
                P = av._plan(inp, ag.package_known(inp, m, moves, fus))
                lays[sig] = lay_out(inputs, m, own_moves(moves, w1), weeks, P=P,
                                    held={n: int(w1) for n in d.get("held") or []},
                                    followups={} if w2 is None else {int(w2): [f for f in fus if f]},
                                    steps=[av.activation_step(inp, m)] if moves else (), memo=memo)
            except Exception as ex:                      # noqa: BLE001 -- soft; named in the run
                failed(moves, ex)
        # past the room: every move's pairings first, then the next two closest, from the biggest packages down
        for level, adds in ((1, 0), (2, 3), (2, 2), (2, 0)):
            if sum(len(x.states) for x in lays.values()) <= TEAM_STATES:
                break
            lays = {k: trim(x, level) if len(k[1]) >= adds else x for k, x in lays.items()}
            out["trimmed"][m] = [level, adds]
        for sig, lay in lays.items():
            try:
                k = f"o{len(mine) + 1}"
                mine[k] = pack(price(inputs, lay, settings, opp, tv), lambda w: av.window_day(inputs.plan, int(w)))
                for d in ids[sig]:
                    d["only"] = k
            except Exception as ex:                      # noqa: BLE001 -- soft; named in the run
                failed(_moves_of(ids[sig][0], m)[0], ex)
        out["only"][m] = mine
    return out
