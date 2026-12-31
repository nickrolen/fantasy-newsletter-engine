"""
gm_trade.py -- a trade, priced on demand for both teams (G2; claude/HANDOFF_G2_TRADE_PRICING_2026-12-08.md,
Nick's answers claude/G2_TRADE_PRICING_DECISIONS_2026-12-08.md).

    parse(text, managers) -> TradeRequest      the grammar below (refuses with the reason)
    format_request(req) -> str                 parse(format_request(r)) == r (names as typed)
    seen_by(req, manager) -> TradeRequest      the same trade from his side (the job's manager first)
    check(req, tw) -> Trade                    PURE: every rule, on a TradeWorld (refuses with the rule's words)
    price(data, trade, ...) -> dict            the two season passes (no trade / the trade), common random numbers
    pick_slots(sp, pick, ...) / slot_history(lines, rnd, slot)   the picks' (a) and (b)
    price_live(base, text, manager, now=None)  the files -> check -> price -> the result
    public(res) -> dict                        the card's strings (the Worker formats nothing); T2: also from the
                                               other side (card_partner), for the offer his trade partner sees
    check_live(base, text, manager) -> dict    T2: an offer's Accept re-check (check() on today's files; no pricing)
    summary_text(res) -> str                   the plain text (the GM's read, a log, a desk check)

THE QUESTION: what does this trade do to BOTH teams, from the Monday it takes effect (rule 13: a trade
agreed midweek joins the following Monday; agreed while a Monday window is open, that window), against
no trade. READ-ONLY: nothing is written anywhere.

THE GRAMMAR (one line; the manager whose GM asks first):

    Nick trade Benton: gives Pascal Siakam, 2027 1st; gets 2027 1st (Benton)
    Nick trade Benton: gives Siakam; gets Jalen Duren, Ausar Thompson; Nick drops Kevin Love
    Nick trade Benton: gives Siakam, Kevin Love; gets Jalen Duren; Nick adds Ayo Dosunmu
    Nick trade Hayden: gives 2027 2nd (Nick), 2028 1st; gets 2027 1st (Garrett), 2028 1st (Hayden)

  - "gives" and "gets" are his side and the other side; both are required, each a comma list.
  - A player is named as typed (resolved by move_ledger.resolve_name: PlayerIndex, then a unique last
    name; never plain equality). A pick is "<draft year> <round> [(<original owner>)]": "2027 1st",
    "2027 3rd (Hayden)"; without an owner it is the giving side's own pick.
  - "; <Manager> drops <player>[, ...]": a drop a roster over its active spots after the trade makes.
    Optional (G2b, Nick 12-08): a drop not named is CHOSEN by the engine (gm_trade_choice: the one that
    costs that team least on its own Balanced value, on its roster after the trade). A named drop is
    honoured, a protected keeper included (the card says so).
  - "; <Manager> adds <player>[, ...]" (G2b): a free agent added into an open active spot the trade
    leaves. Optional: an open spot the trade opens and no add names is FILLED by the engine with that
    team's best free agent on its Balanced value (gm_trade_choice), within the window's adds
    (roster_plan.window_adds); with none left the spot waits for the next window, as the plan's rule.
  - "trades" for "trade" and "round" after the ordinal are accepted; format_request writes neither.

THE CHECKS (refused with the rule's words, nothing priced), all in check():
  a manager who doesn't exist; the same manager both sides; (the job's manager on neither side: seen_by);
  a player not on that side's roster as of the window (move_ledger.simulate's coming rosters, the
  ledger's own view: Yahoo now plus every pending entry), or ambiguous; a player in an IL slot (the
  ledger's own rule: "trading an IL player is not modelled"); the same player or pick twice;
  picks not equal in number each way within each draft, or a pick added to a player-only trade (LEAGUE_RULES "Traded
  draft picks": pick for pick, in equal numbers each way; players may ride along); a keeper-round
  pick (round past the draft's live rounds: draft_history.live_rounds); a pick the side doesn't own
  (gm_snapshot.draft_picks: config/TRADES.json's tracker); a draft the tracker doesn't hold, or one
  already made; past the trade deadline (yahoo_settings.trade_deadline: move_ledger.trade_deadline);
  a drop named for a team that needs none, or more drops than it needs; an add that is not a free agent
  at the window (on a roster, or claimed in the chat), named twice, or for a team with no open active
  spot after the trade, or more adds than open spots (the adds left at the window: gm_trade_choice, which
  reads the plan's budget). A team over its active spots with too few drops named is NOT refused (G2b):
  Trade.need_drops says how many the engine chooses; Trade.fill_spots, how many open spots it fills.

HOW IT IS PRICED (one definition each; nothing recounted):
  - two season passes, season_sim.run_season through the Cup, exactly the nightly's call (title_odds_run.
    run_pass's arguments: the tag record, the week's live-line seed, title_odds_run.line_anchors, the
    plan's clock): the BASELINE with the ledger's known moves (move_ledger.known_moves), the TRADE with
    the trade added as known moves at its window (advice_v2.merge_known; the ledger's own trade encoding:
    a drop for the giver, an add for the getter -- move_ledger.known_moves -- plus the drops and adds,
    named or chosen: G2b's choices are made first, ONE pass on advice's inputs, gm_trade_choice). The
    draws are keyed by player, date and week (crn.py), so the two passes share every draw: a manager the
    trade does not touch scores bit-identically, a traded player carries his draws with him, and the
    changes are paired (common random numbers);
  - WITHOUT THE TRADE (B4, Nick 12-23: a trade idea "must beat the best add that team could make without the
    trade"): a side whose trade includes a free agent is measured against the season in which he keeps his team
    and makes his own best add (best_add: Advice's Balanced pick, any move that beats standing pat), one more pass
    on the same draws (without_trade) -- so the trade isn't credited with a pickup he could make anyway. The card
    says so in a line. The other side, and a trade with no add, keep the plain baseline;
  - title odds = P(League Champion) per pass (title_result: the nightly's readout);
  - expected money, both pots = League > Money's own computation: title_odds_run.readouts (ledger_block)
    shaped as a title-odds run and read by hub_v2.money_view.build (its "check" expected nets) -- the
    same payouts and pots, never re-derived;
  - win % for the trade's first THREE weeks (GD1, Nick 12-19: "the next 3 (so in this case, 9, 10, and 11)... So it
    matches the moves advice format?" -- "Yes"): the trade's week and the next two, Advice's window rule; the
    pass's week_results, which every season pass already simulates (no extra time; a regular-season T is half a
    win). "near_weeks" keeps the first two: trade ideas' "next 2 weeks" lines (their screen stays at two);
  - THE GRID (GD1, price_live): for BOTH teams, each day of those weeks from the window, before and after, on the
    roster plans the passes play (advice's plan with the ledger's known moves, and with the trade added:
    advice_v2.grid_rosters), drawn as Advice's grid (gm_price.plan_grid: one definition with the move card);
  - GG1 (12-30, price_live): THE CARD'S WEEKS AND GRIDS are doing nothing, then only this trade, for both teams
    (modules/do_nothing.py; do_nothing_weeks): the win % rows and both grids, with the choices when a player comes back
    from IL. A week the two sides meet uses each side's own rosters, so their chances add to 100. The season passes'
    weekly win % ("teams"[m]["weeks"]) stays as it was, and trade_ideas reads it (its screen, filter and rank); the
    title odds, the money and the picks are the passes' as ever;
  - each traded (and dropped) player's keep chance: advice's ManagerState.keep (keepability v3, the
    R0 keep chances advice and GP1 show);
  - THE NOISE: each change's paired standard error over the iterations (title: the champion indicator;
    money: the net dollars; win %: the week's result), and "within the noise" when |change| <= the goals'
    bar (advice_goals.NoiseRules: z x SE, at least title_floor for a probability; z x SE for dollars).

THE PICKS (Nick 12-08: (a) + (b); never folded into the odds or the money -- the card says so):
  (a) each traded pick's slot odds in its round from THIS pricing's after-trade pass: the draft order is
      the reverse of the regular-season finish (4th picks first), the same every round. A round that
      holds fewer picks than teams (2027-28's 10th: draft_history.picks_in_round) loses the Cup winner's
      pick (his 6th keeper takes it), so its slot odds come off the same iterations' Cup winner, with
      "no pick" as an outcome. A draft after the next has no odds (its order is a later season's finish).
  (b) per slot, what it brought back in the keeper era's trusted drafts (draft_history: order trusted,
      keeper era): the player taken there and his first-season FPPG over his drafter's regular-season
      starts (draft_values.pick_game, the round values' one game set; DRAFT_ROUND_VALUES.json's lines for
      the finished drafts, this season's log "so far"), with how many drafts back it.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Mapping, Optional, Sequence

from .gm_price import PriceRefused, REPORT_WEEKS

GRAMMAR = ("<Manager> trade <Manager>: gives <player or pick>[, ...]; gets <player or pick>[, ...]"
           "[; <Manager> drops <player>[, ...]][; <Manager> adds <player>[, ...]]")
FORMS = (
    "Nick trade Benton: gives <player>, 2027 1st; gets 2027 1st (Benton)",
    "Nick trade Benton: gives <player>; gets <player>, <player>; Nick drops <player>   (optional: a roster "
    "over its active spots that names no drop has it chosen by the engine)",
    "Nick trade Benton: gives <player>, <player>; gets <player>; Nick adds <player>   (optional: an open "
    "spot the trade leaves that names no add is filled with the engine's best free agent)",
    "Nick trade Hayden: gives 2027 2nd, 2028 1st; gets 2027 1st (Garrett), 2028 1st   (picks: <draft year> "
    "<round> [(<original owner>)]; without an owner, the giving side's own)",
)
NAME = r"[A-Za-z][A-Za-z .'-]*?"
HEAD_RE = re.compile(rf"^\s*(?P<mgr>{NAME})\s+trades?\s+(?P<other>{NAME})\s*:\s*(?P<rest>.*)$", re.I)
SIDE_RE = re.compile(r"^(?P<kind>gives|gets)\s+(?P<items>\S.*)$", re.I)
DROPS_RE = re.compile(rf"^(?P<mgr>{NAME})\s+drops?\s+(?P<names>\S.*)$", re.I)
ADDS_RE = re.compile(rf"^(?P<mgr>{NAME})\s+adds?\s+(?P<names>\S.*)$", re.I)
PICK_RE = re.compile(r"^(?P<y>\d{4})\s+(?P<r>\d{1,2})(?P<suf>st|nd|rd|th)(?:\s+round)?"
                     rf"(?:\s*\(\s*(?P<o>{NAME})\s*\))?$", re.I)
HAS_TRADE_RE = re.compile(rf"^\s*{NAME}\s+trades?\s+{NAME}\s*:", re.I)
MINUS = "−"
ARROW = "→"


class TradeRefused(PriceRefused):
    """The trade cannot be priced; the message says why (the rule's words)."""


def forms_text() -> str:
    return "Accepted forms:\n" + "\n".join(f"- `{f}`" for f in FORMS)


def _refuse(why: str, forms: bool = False) -> TradeRefused:
    return TradeRefused(why + (f"\n\n{forms_text()}" if forms else ""))


def ordinal(n: int) -> str:
    n = int(n)
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def is_trade(text) -> bool:
    """A trade request (`<Manager> trade <Manager>: ...`), as opposed to gm_price's moves."""
    return isinstance(text, str) and HAS_TRADE_RE.match(text) is not None


# =============================================================================
# the grammar
# =============================================================================

@dataclass(frozen=True)
class Pick:
    year: int
    round: int
    owner: Optional[str] = None       # the ORIGINAL owner as typed (canonical manager); None: the giver's own

    def text(self) -> str:
        return f"{self.year} {ordinal(self.round)}" + (f" ({self.owner})" if self.owner else "")


@dataclass(frozen=True)
class TradeRequest:
    manager: str                      # whose GM asks (his side first)
    other: str
    gives: tuple                      # items: str (a player as typed) or Pick
    gets: tuple
    drops: tuple = ()                 # ((manager, (names as typed)), ...) in the order typed
    text: str = field(default="", compare=False)
    adds: tuple = ()                  # G2b: ((manager, (names as typed)), ...) in the order typed


def _manager(typed: str, managers) -> str:
    hit = [m for m in managers if m.casefold() == typed.strip().casefold()]
    if not hit:
        raise _refuse(f"{typed.strip()!r} is not a manager ({', '.join(managers)}).", forms=True)
    return hit[0]


def _item(s: str, managers):
    p = PICK_RE.match(s)
    if p is None:
        if re.match(r"^\d{4}\b", s):
            raise _refuse(f"{s!r} is not a pick: write `<draft year> <round> [(<original owner>)]`, "
                          "e.g. `2027 1st` or `2027 2nd (Hayden)`.", forms=True)
        return s
    r = int(p["r"])
    if r < 1 or ordinal(r)[-2:].lower() != p["suf"].lower():
        raise _refuse(f"{s!r}: {p['r']}{p['suf']} is not a round (write {ordinal(max(r, 1))}).", forms=True)
    return Pick(int(p["y"]), r, _manager(p["o"], managers) if p["o"] else None)


def parse(text: str, managers) -> TradeRequest:
    """The request's parsed form, names AS TYPED. Raises TradeRefused."""
    if not isinstance(text, str) or not text.strip():
        raise _refuse("An empty request.", forms=True)
    if "\n" in text.strip():
        raise _refuse("One trade, on one line.", forms=True)
    h = HEAD_RE.match(text)
    if not h:
        raise _refuse(f"{text.strip()!r}: start with `<Manager> trade <Manager>:`.", forms=True)
    mgr, other = _manager(h["mgr"], managers), _manager(h["other"], managers)
    if mgr == other:
        raise _refuse(f"A trade needs two different managers, not {mgr} twice.")
    sides, drops, adds = {}, [], []
    for seg in [x.strip() for x in h["rest"].split(";")]:
        if not seg:
            raise _refuse(f"{text.strip()!r}: an empty part between semicolons.", forms=True)
        s = SIDE_RE.match(seg)
        if s:
            k = s["kind"].lower()
            if k in sides:
                raise _refuse(f"`{k}` is given twice: list every item in one `{k}`, separated by commas.",
                              forms=True)
            if drops or adds:
                raise _refuse("Put the drops and adds after `gives` and `gets`.", forms=True)
            items = [x.strip() for x in s["items"].split(",")]
            if any(not x for x in items):
                raise _refuse(f"{seg!r}: an empty item between commas.", forms=True)
            sides[k] = tuple(_item(x, managers) for x in items)
            continue
        d = DROPS_RE.match(seg)
        if d:
            who = _manager(d["mgr"], managers)
            if who not in (mgr, other):
                raise _refuse(f"{who} is not in this trade: only {mgr} or {other} can have a drop here.")
            names = tuple(x.strip() for x in d["names"].split(","))
            if any(not x for x in names) or any(PICK_RE.match(x) for x in names):
                raise _refuse(f"{seg!r}: a drop names players.", forms=True)
            if any(w == who for w, _ in drops):
                raise _refuse(f"{who}'s drops are given twice: list them in one part.", forms=True)
            drops.append((who, names))
            continue
        d = ADDS_RE.match(seg)
        if d:
            who = _manager(d["mgr"], managers)
            if who not in (mgr, other):
                raise _refuse(f"{who} is not in this trade: only {mgr} or {other} can have an add here.")
            names = tuple(x.strip() for x in d["names"].split(","))
            if any(not x for x in names) or any(PICK_RE.match(x) for x in names):
                raise _refuse(f"{seg!r}: an add names players.", forms=True)
            if any(w == who for w, _ in adds):
                raise _refuse(f"{who}'s adds are given twice: list them in one part.", forms=True)
            adds.append((who, names))
            continue
        raise _refuse(f"{seg!r} is not `gives ...`, `gets ...`, `<Manager> drops ...` or `<Manager> adds ...`.",
                      forms=True)
    for k in ("gives", "gets"):
        if k not in sides:
            raise _refuse(f"Name what {mgr if k == 'gives' else other} gives: both `gives` and `gets` are "
                          "required.", forms=True)
    return TradeRequest(mgr, other, sides["gives"], sides["gets"], tuple(drops), text.strip(), tuple(adds))


def format_request(req: TradeRequest) -> str:
    """The canonical text (parse(format_request(r)) == r, names as typed)."""
    it = lambda xs: ", ".join(x.text() if isinstance(x, Pick) else x for x in xs)
    parts = [f"gives {it(req.gives)}", f"gets {it(req.gets)}"]
    parts += [f"{m} drops {', '.join(ns)}" for m, ns in req.drops]
    parts += [f"{m} adds {', '.join(ns)}" for m, ns in req.adds]
    return f"{req.manager} trade {req.other}: " + "; ".join(parts)


def seen_by(req: TradeRequest, manager: str) -> TradeRequest:
    """The same trade from `manager`'s side (each manager's GM prices trades involving his own team
    only: G2 decision 3). Refused when he is on neither side."""
    if req.manager == manager:
        return req
    if req.other != manager:
        raise _refuse(f"Only trades involving {manager}'s own team are priced here ({req.manager} and "
                      f"{req.other} are named).")
    flip = lambda xs: tuple(Pick(x.year, x.round, x.owner or req.other) if isinstance(x, Pick) else x for x in xs)
    gets = tuple(Pick(x.year, x.round, x.owner or req.manager) if isinstance(x, Pick) else x for x in req.gives)
    gives = flip(req.gets)
    return TradeRequest(manager, req.manager, gives, gets, req.drops, req.text, req.adds)


# =============================================================================
# the checks (pure, on a TradeWorld)
# =============================================================================

@dataclass
class TradeWorld:
    """What check() reads. rosters: {manager: (active, il)} as of the trade's window (the ledger's
    coming rosters); universe: every name a typed player may resolve among (to say whose he is);
    owners: {(year, round, original owner): current owner} for the picks that changed hands (every other
    pick is its original team's); drafts: the draft years the tracker holds (the next draft first);
    live_rounds(year) -> int and picks_in_round(year, round) -> int (draft_history's);
    deadline, today (the league clock's date); active_spots, il_slots (league_structure); window_week,
    window_day: the trade's Monday (rule 13); free_agents (G2b): the players a named add may be, the
    free agents at the window (advice's pool: on nobody's roster, not claimed in the chat)."""
    managers: Sequence[str]
    rosters: Mapping[str, tuple]
    universe: Sequence[str]
    owners: Mapping[tuple, str]
    drafts: Sequence[int]
    live_rounds: Callable
    picks_in_round: Callable
    deadline: date
    today: date
    active_spots: int
    il_slots: int
    window_week: int
    window_day: date
    free_agents: Sequence[str] = ()


@dataclass
class Trade:
    """A checked trade: full names; each side's players and picks (picks with their original owner);
    the drops; the window."""
    a: str
    b: str
    a_gets: tuple                     # players b gives a
    b_gets: tuple
    a_picks: tuple                    # picks a GETS (Pick with owner = the original owner)
    b_picks: tuple
    drops: Mapping[str, tuple]
    window_week: int
    window_day: date
    request: str
    adds: Mapping[str, tuple] = field(default_factory=dict)     # G2b: each side's adds (named, then chosen)
    need_drops: Mapping[str, int] = field(default_factory=dict)  # G2b: drops still to choose (check())
    fill_spots: Mapping[str, int] = field(default_factory=dict)  # G2b: open spots the trade opens, no add named
    chosen: Mapping = field(default_factory=dict)                # G2b: gm_trade_choice.choose's record

    def known(self) -> dict:
        """The trade as the roster plan's known moves at its window: a drop for the giver, an add for the
        getter (move_ledger.known_moves' own encoding of a trade), plus each side's drops and adds (named,
        or chosen by the engine: G2b). An add uses none of the window's stand-in budget (the plan's rule
        for a known pickup): gm_trade_choice adds only as many as roster_plan.window_adds leaves."""
        out = {}
        for m, gets, gives in ((self.a, self.a_gets, self.b_gets), (self.b, self.b_gets, self.a_gets)):
            out[m] = {"il_place": [], "drop": list(gives) + list(self.drops.get(m, ())),
                      "add": list(gets) + list(self.adds.get(m, ())), "il_activate": []}
        return {int(self.window_week): out}

    def unresolved(self) -> dict:
        """{manager: drops still needed}: a side over its active spots whose drops are neither named nor
        chosen yet. price() refuses such a trade (the plan's own activation rule would choose, on another
        measure: never silently)."""
        out = {}
        for m, n in (self.need_drops or {}).items():
            have = len((self.chosen.get(m) or {}).get("drops", {}).get("players", []))
            if have < int(n):
                out[m] = int(n) - have
        return out


def _res(typed: str, names, where: str) -> str:
    from . import move_ledger as ml
    try:
        return ml.resolve_name(typed, names, where)
    except ml.EntryRefused as e:
        raise _refuse(str(e) + ".") from None


def _same(a: str, b: str) -> bool:
    from .data_loader import PlayerIndex
    return PlayerIndex({a: a}).canonical(b) is not None


def _in(name: str, names) -> Optional[str]:
    from .data_loader import PlayerIndex
    return PlayerIndex({n: n for n in names}).canonical(name)


def _players_of(m: str, typed: Sequence[str], tw: TradeWorld) -> list:
    """Each typed player, resolved on m's roster as of the window; whose he is when he isn't."""
    act, il = tw.rosters[m]
    out = []
    for t in typed:
        try:
            n = _res(t, list(act) + list(il), f"({m}'s roster as of the {tw.window_day:%m-%d} window)")
        except TradeRefused:
            who = _res(t, tw.universe, "")
            own = next((o for o in tw.managers if _in(who, list(tw.rosters[o][0]) + list(tw.rosters[o][1]))), None)
            raise _refuse(f"{who} is not on {m}'s roster as of the {tw.window_day:%a %m-%d} window"
                          + (f" (he is {own}'s)." if own else " (he is not on any roster).")) from None
        if _in(n, il) is not None:
            raise _refuse(f"{n} is in {m}'s IL slot: trading an IL player is not modelled (the ledger's rule). "
                          "Price it after he is activated, or ask Nick.")
        out.append(n)
    return out


def _free_agent(typed: str, m: str, tw: TradeWorld) -> str:
    """A named add (G2b), resolved among the free agents at the window; whose he is when he isn't one."""
    try:
        return _res(typed, list(tw.free_agents), f"(the free agents at the {tw.window_day:%m-%d} window)")
    except TradeRefused:
        who = _res(typed, tw.universe, "")
        own = next((o for o in tw.managers if _in(who, list(tw.rosters[o][0]) + list(tw.rosters[o][1]))), None)
        raise _refuse(f"{who} is not a free agent at the {tw.window_day:%a %m-%d} window"
                      + (f" (he is {own}'s): {m} can add only a free agent." if own else
                         ": claimed in the chat (rule 10), or not in Yahoo's player list.")) from None


def _picks_of(giver: str, picks: Sequence, tw: TradeWorld) -> list:
    out = []
    for p in picks:
        orig = p.owner or giver
        if p.year not in tw.drafts:
            if tw.drafts and p.year < min(tw.drafts):
                raise _refuse(f"The {p.year} draft is already made: its picks can't be traded.")
            raise _refuse(f"The league's pick tracker holds the {', '.join(map(str, tw.drafts))} drafts, not "
                          f"{p.year}: a pick for it can't be checked (picks beyond the next draft are agreed in "
                          "the chat and recorded in config/TRADES.json).")
        live = int(tw.live_rounds(p.year))
        if not 1 <= p.round <= live:
            raise _refuse(f"Keeper rounds can't be traded (LEAGUE_RULES): the {p.year} draft has {live} live "
                          f"rounds, and round {p.round} holds keepers.")
        holder = tw.owners.get((p.year, p.round, orig), orig)
        if holder != giver:
            raise _refuse(f"{giver} doesn't own {orig}'s {p.year} {ordinal(p.round)}: {holder} holds it.")
        out.append(Pick(p.year, p.round, orig))
    return out


def check(req: TradeRequest, tw: TradeWorld) -> Trade:
    """Every rule (the module's THE CHECKS). Raises TradeRefused with the rule's words."""
    a, b = req.manager, req.other
    for m in (a, b):
        if m not in tw.managers:
            raise _refuse(f"{m} is not a manager ({', '.join(tw.managers)}).")
    if tw.today > tw.deadline:
        raise _refuse(f"The trade deadline was {tw.deadline:%Y-%m-%d} (rule 13): no trade is priced after it.")
    pl = lambda xs: [x for x in xs if not isinstance(x, Pick)]
    pk = lambda xs: [x for x in xs if isinstance(x, Pick)]
    a_gives, b_gives = _players_of(a, pl(req.gives), tw), _players_of(b, pl(req.gets), tw)
    names = a_gives + b_gives
    if any(_same(x, y) for i, x in enumerate(names) for y in names[i + 1:]):
        raise _refuse("The same player is named twice in the trade.")
    na, nb = len(pk(req.gives)), len(pk(req.gets))
    if na != nb:
        if min(na, nb) == 0:
            raise _refuse("A pick is never added to a player-only trade on its own (LEAGUE_RULES \"Traded draft "
                          f"picks\": a pick is traded only for a pick, in equal numbers each way). "
                          f"{a if na else b} gives {max(na, nb)} pick{'s' if max(na, nb) > 1 else ''} and gets none: "
                          "a pick sweetener is a swap of a better pick for a worse one.")
        raise _refuse(f"A pick is traded only for a pick, in equal numbers each way (LEAGUE_RULES \"Traded draft "
                      f"picks\"): {a} gives {na} and gets {nb}. Two picks for one is not allowed.")
    from .trade_picks import uneven_picks                # C12 (Nick, 12-23): the one rule, draft by draft
    why = uneven_picks({a: [x.year for x in pk(req.gets)], b: [x.year for x in pk(req.gives)]})
    if why:
        raise _refuse(why[:1].upper() + why[1:] + ".")
    a_picks_given = _picks_of(a, pk(req.gives), tw)
    b_picks_given = _picks_of(b, pk(req.gets), tw)
    allp = a_picks_given + b_picks_given
    if len(set(allp)) != len(allp):
        raise _refuse("The same pick is named twice in the trade.")
    drops, adds, need, fill = {}, {}, {}, {}
    for m, gets, gives in ((a, b_gives, a_gives), (b, a_gives, b_gives)):
        act, il = tw.rosters[m]
        after = [n for n in act if not any(_same(n, g) for g in gives)] + list(gets)
        typed = next((ns for w, ns in req.drops if w == m), ())
        dd = []
        for t in typed:
            n = _res(t, after, f"({m}'s roster after the trade)")
            if any(_same(n, x) for x in dd):
                raise _refuse(f"{n} is named twice in {m}'s drops.")
            dd.append(n)
        over = len(after) - int(tw.active_spots)
        if len(dd) > max(over, 0):
            raise _refuse(f"{m} needs {'no drop' if over <= 0 else f'{over} drop' + ('s' if over > 1 else '')} after "
                          f"the trade ({len(after)} for {tw.active_spots} active spots): "
                          f"{'leave his drops out' if over <= 0 else 'name only that many'}.")
        typed_a = next((ns for w, ns in req.adds if w == m), ())
        aa = []
        for t in typed_a:
            n = _free_agent(t, m, tw)
            if any(_same(n, x) for x in aa):
                raise _refuse(f"{n} is named twice in {m}'s adds.")
            aa.append(n)
        held = len(after) - len(dd)
        open_ = int(tw.active_spots) - held
        if aa and open_ <= 0:
            raise _refuse(f"{m} has no open active spot after the trade ({held} for {tw.active_spots} active "
                          "spots): an add needs one. Leave his adds out.")
        if len(aa) > max(open_, 0):
            raise _refuse(f"{m} has {open_} open active spot{'s' if open_ > 1 else ''} after the trade ({held} for "
                          f"{tw.active_spots}): name at most that many adds.")
        if dd:
            drops[m] = tuple(dd)
        if aa:
            adds[m] = tuple(aa)
        if over > len(dd):
            need[m] = over - len(dd)                 # G2b: the engine chooses them (gm_trade_choice)
        # G2b: the open spots THIS TRADE opens (he sends more players than he gets), less his named adds,
        # are filled with the engine's best free agent; a spot open before the trade is the plan's, as ever
        k = max(0, min(open_ - len(aa), len(gives) - len(gets) - len(aa)))
        if k:
            fill[m] = k
    return Trade(a=a, b=b, a_gets=tuple(b_gives), b_gets=tuple(a_gives),
                 a_picks=tuple(b_picks_given), b_picks=tuple(a_picks_given), drops=drops,
                 window_week=int(tw.window_week), window_day=tw.window_day, request=format_request(req),
                 adds=adds, need_drops=need, fill_spots=fill)


def with_choices(trade: Trade, chosen: Mapping) -> Trade:
    """The trade with the engine's choices (gm_trade_choice.choose) put in: each side's drops (named, then
    chosen) and adds (named, then chosen), and the record (Trade.chosen) the card reads."""
    drops = {m: tuple(v) for m, v in trade.drops.items()}
    adds = {m: tuple(v) for m, v in trade.adds.items()}
    for m, e in (chosen or {}).items():
        if e.get("drops"):
            drops[m] = tuple(drops.get(m, ())) + tuple(e["drops"]["players"])
        if e.get("adds"):
            adds[m] = tuple(adds.get(m, ())) + tuple(e["adds"]["players"])
    return replace(trade, drops=drops, adds=adds, chosen=dict(chosen or {}))


# =============================================================================
# the pricing (two season passes, common random numbers)
# =============================================================================

def _r(x, k=6):
    return None if x is None else round(float(x), k)


def _paired(after: "np.ndarray", base: "np.ndarray") -> tuple:
    """(change, its paired SE) over the iterations with a value in both (NaN: no game)."""
    import numpy as np
    a, b = np.asarray(after, float), np.asarray(base, float)
    ok = ~(np.isnan(a) | np.isnan(b))
    if not ok.any():
        return None, None
    d = a[ok] - b[ok]
    se = float(d.std(ddof=1) / np.sqrt(d.size)) if d.size > 1 else None
    return float(d.mean()), se


def money_expected(sp, *, as_of: datetime, kind: str = "gm-trade") -> dict:
    """{manager: expected net, both pots} as League > Money computes it: the pass's readouts (title_odds_run.
    readouts: ledger_block) shaped as a title-odds run, read by hub_v2.money_view.build ("check").
    RAISES TradeRefused when the pass gives no money (a pass not through the Cup, or a ledger that fails
    its checks): the money is never approximated."""
    from . import title_odds_run as tor
    from .hub_v2 import money_view as mv
    ro = tor.readouts(sp)
    latest = {**ro, "as_of": as_of.isoformat(timespec="seconds"), "kind": kind,
              "num_simulations": int(sp.num_simulations), "through": sp.through}
    try:
        money = mv.build(latest, list(sp.managers))
    except mv.MoneyViewError as e:
        raise _refuse(f"The money can't be priced on this pass: {e}") from None
    if not money.get("check"):
        raise _refuse(f"The money can't be priced on this pass: {money.get('why') or 'no ledger'}")
    return {m: float(v) for m, v in money["check"]["expected"].items()}, ro


def run_passes(data, trade: Trade, *, seed: int, sims: int, statuses, tag_anchors, known_base: dict,
               team_projections=None, base_pass=None) -> tuple:
    """(baseline pass, trade pass): season_sim.run_season through the Cup, the nightly's call, with the
    ledger's known moves and with the trade added (advice_v2.merge_known). Same seed, sims, tags and
    anchors: common random numbers. data.known_moves is restored after.
    base_pass (V3, 12-11): the baseline pass already run on the SAME data, seed, sims, tags, anchors and
    known_base (trade_ideas prices several trades against one baseline: run_season is deterministic in
    those, so it is the pass this call would run; tests/test_v3_trade_ideas.py pins it bit for bit). It is
    checked against the call's sims and through; None (every other caller): both passes run, as before."""
    from . import advice_v2 as av
    from .projections import load_all_team_projections
    from .season_sim import run_season
    tps = team_projections if team_projections is not None else load_all_team_projections(data)
    had = "known_moves" in data.__dict__
    prev = data.__dict__.get("known_moves")
    # AP1 (config real_plans "on"): both passes leave every open spot open through the weeks the card reports
    # (roster_plan.for_run reads data.open_through); after them the same generic fill on both sides
    from . import roster_plan
    real = data.__dict__["real_plans"] if "real_plans" in data.__dict__ else roster_plan.real_plans()
    through = {} if real is None else {m: int(trade.window_week) + REPORT_WEEKS - 1 for m in tps}
    out = []
    knowns = (av.merge_known(known_base), av.merge_known(known_base, trade.known()))
    if base_pass is not None:
        if int(base_pass.num_simulations) != int(sims) or base_pass.through != "cup":
            raise _refuse(f"the baseline pass given ({base_pass.num_simulations} sims through "
                          f"{base_pass.through}) is not this pricing's ({int(sims)} through the Cup)")
        if (getattr(base_pass, "open_through", None) or {}) != through:
            raise _refuse("the baseline pass given fills open spots by another rule than this pricing's")
        out.append(base_pass)
        knowns = knowns[1:]
    had_open, prev_open = "open_through" in data.__dict__, data.__dict__.get("open_through")
    try:
        if through:
            data.open_through = through
        for known in knowns:
            data.known_moves = {int(w): v for w, v in known.items()}
            sp = run_season(data, num_simulations=int(sims), seed=int(seed), injury_statuses=statuses,
                            team_projections=tps, through="cup", tag_anchors=tag_anchors)
            if through:
                sp.open_through = dict(through)
            out.append(sp)
    finally:
        if through:
            if had_open:
                data.open_through = prev_open
            else:
                data.__dict__.pop("open_through", None)
        if had:
            data.known_moves = prev
        else:
            data.__dict__.pop("known_moves", None)
    return out[0], out[1]


def best_add(inputs, m: str, settings=None):
    """B4: (advice_v2.Priced, its known moves) of the best add m could make at the window with no trade -- Advice's
    own ranking for him (advice_v2.recommend: Balanced, his team status) -- or None: none beats standing pat.
    Asked only when the trade gives him a free agent, so he has an add at that window (gm_trade_choice.adds_left:
    the window's own budget, even with this week's spent); the last add's bar is left out, as the trade spends it too."""
    from . import advice_v2 as av
    st = inputs.managers[m]
    if st.adds_left < 1:
        inputs = replace(inputs, managers={**inputs.managers, m: replace(st, adds_left=1)})
    rec = av.recommend(inputs, m, settings or av.Settings())
    if not rec.ranked or not av.qualifies(rec.keys[0], 0.0):
        return None
    p = rec.ranked[0][1]
    w1, w2 = list(inputs.horizon)
    return p, av.known_for(p.move, int(w1), p.followup_drop, w2, step=av.activation_step(inputs, m))


def without_trade(ctx, trade: Trade, *, args: Mapping, sims: int, now: datetime, base_pass=None, cache: dict = None) -> tuple:
    """B4: ({side: {"add", "drop", "to_il", "pass"}}, baseline pass) for each side whose trade includes a free agent: the
    season in which he makes best_add and no trade. cache ({manager: record or None}) is shared by the trades priced
    against one baseline (trade_ideas): one add and one pass a manager."""
    from types import SimpleNamespace
    cache = {} if cache is None else cache
    out = {}
    for m in (trade.a, trade.b):
        if not (trade.adds or {}).get(m):
            continue
        if m not in cache:
            hit = best_add(ctx.inputs, m)
            if hit is None:
                cache[m] = None
            else:
                p, known = hit
                ctx.data.plan_now = now
                base_pass, sp = run_passes(ctx.data, SimpleNamespace(window_week=trade.window_week, known=lambda: known),
                                           seed=args["seed"], sims=sims, statuses=args["statuses"],
                                           tag_anchors=args["tag_anchors"], known_base=args["known_base"],
                                           base_pass=base_pass)
                cache[m] = {"add": p.move.add, "drop": p.move.drop, "to_il": p.move.to_il, "pass": sp}
        if cache[m] is not None:
            out[m] = cache[m]
    return out, base_pass


def _place_of(sp) -> "np.ndarray":
    """[n, managers]: each manager's regular-season place, 1-based."""
    import numpy as np
    n, k = sp.reg_finish.shape
    pos = np.zeros((n, k), dtype=int)
    for p in range(k):
        pos[np.arange(n), sp.reg_finish[:, p]] = p + 1
    return pos


def pick_slots(sp, pick: Pick, picks_in_round: int) -> dict:
    """{"slots": [P(pick 1), ..., P(pick N)], "none": P(no pick)} for a NEXT-draft pick from the pass's
    regular-season finish: the reverse order (the last place picks first). A round with fewer picks than
    teams loses the Cup winner's pick (2027-28's 10th: his 6th keeper takes it): read off the same
    iterations' Cup winner (cup_finish[:, 0])."""
    import numpy as np
    k = len(sp.managers)
    j = sp.managers.index(pick.owner)
    pos = _place_of(sp)
    if int(picks_in_round) >= k:
        slot = k + 1 - pos[:, j]
        none = np.zeros(slot.shape, bool)
    else:
        if k - int(picks_in_round) != 1:
            raise _refuse(f"a round of {picks_in_round} picks for {k} teams: only the Cup winner's pick is "
                          "known to leave a round")
        if sp.through != "cup" or (sp.cup_finish[:, 0] < 0).any():
            raise _refuse("the pass did not play the Cup: the 10th round's order can't be priced")
        cw = sp.cup_finish[:, 0]
        none = cw == j
        below = (pos > pos[:, [j]]) & (np.arange(k)[None, :] != cw[:, None])
        slot = 1 + below.sum(axis=1)
    n = slot.size
    out = [float(((slot == s) & ~none).sum()) / n for s in range(1, int(picks_in_round) + 1)]
    return {"slots": [_r(x) for x in out], "none": _r(float(none.sum()) / n)}


def slot_history(lines: Sequence[dict], rnd: int, slot: int, min_gp: int) -> dict:
    """(b): every keeper-era trusted draft's pick at round `rnd`, slot `slot` (its place in the round, by pick
    number), with the player and his first-season FPPG over his drafter's regular-season starts. lines:
    [{season, round, pick_number, player, starts, fp, so_far}] (live picks only). {"picks": [...], "drafts": N}."""
    by = {}
    for x in lines:
        if int(x["round"]) == int(rnd):
            by.setdefault(x["season"], []).append(x)
    out = []
    for s in sorted(by):
        ps = sorted(by[s], key=lambda x: int(x["pick_number"]))
        if len(ps) >= slot:
            x = ps[slot - 1]
            st = int(x["starts"])
            out.append({"season": s, "player": x["player"], "starts": st, "so_far": bool(x.get("so_far")),
                        "fppg": _r(float(x["fp"]) / st, 1) if st >= int(min_gp) else None})
    return {"picks": out, "drafts": len(out)}


def history_lines(base, inputs=None) -> list:
    """lines for slot_history: DRAFT_ROUND_VALUES.json's (the finished trusted drafts, draft_values' one game
    set) plus this season's draft "so far" (draft_values.pick_game over this season's live log, drafter's
    starts). keeper_history.live_inputs is the season's log as the rollup will file it."""
    from . import draft_history as DH, draft_values as dv, keeper_history as kh
    from .data_loader import CURRENT_SEASON
    table = dv.load(base)
    lines = [{**x, "so_far": False} for x in table["lines"]]
    done = {x["season"] for x in lines}
    if CURRENT_SEASON not in done and DH.order_trusted(CURRENT_SEASON) and DH.keeper_era(CURRENT_SEASON):
        if inputs is None:
            inputs, _s = kh.live_inputs(base)
        rows = inputs.log.get(CURRENT_SEASON, [])
        reg = dv.regular_through(CURRENT_SEASON)
        names = kh.Names(rows)
        starts = {}
        for r in rows:
            if dv.pick_game(r, reg):
                starts.setdefault((r["player_name"], r["manager"]), []).append(r)
        live = DH.live_rounds(CURRENT_SEASON)
        for p in DH.order(CURRENT_SEASON, inputs.picks.get(CURRENT_SEASON, [])):
            if p.get("is_keeper") or int(p["round"]) > live:
                continue
            n = names.canon(p["player_name"], p.get("player_key")) or p["player_name"]
            g = starts.get((n, p["manager"]), [])
            lines.append({"season": CURRENT_SEASON, "round": int(p["round"]), "pick_number": int(p["pick_number"]),
                          "manager": p["manager"], "player": p["player_name"], "starts": len(g),
                          "fp": round(sum(float(r["fantasy_points"]) for r in g), 3), "so_far": True})
    return lines


def price(data, trade: Trade, *, seed: int, sims: int, statuses, tag_anchors, known_base: dict, now: datetime,
          keep: Mapping[str, Mapping[str, float]], lines: Sequence[dict], picks_in_round: Callable,
          next_draft: int, rules=None, team_projections=None, min_gp: int = None, base_pass=None,
          without: Mapping[str, Mapping] = None) -> dict:
    """The trade priced for BOTH teams (JSON-able numbers; public() makes the strings). keep: {manager:
    {player: keep chance}} (advice's ManagerState.keep); lines: history_lines'. RAISES TradeRefused when
    the money can't be priced. base_pass (V3): run_passes'. without (B4): without_trade's -- that side's
    "before" is the season with his own best add and no trade; None: the plain baseline for both."""
    import numpy as np
    from . import draft_values as dv
    left = trade.unresolved()
    if left:
        raise _refuse("The drops a side over its active spots must make aren't chosen ("
                      + ", ".join(f"{m}: {n}" for m, n in left.items()) + "): name them, or let the engine "
                      "choose them (gm_trade_choice).")
    t0 = time.perf_counter()
    data.plan_now = now
    base, aft = run_passes(data, trade, seed=seed, sims=sims, statuses=statuses, tag_anchors=tag_anchors,
                           known_base=known_base, team_projections=team_projections, base_pass=base_pass)
    t_pass = time.perf_counter() - t0
    without = {m: x for m, x in (without or {}).items() if x}
    before_of = {m: (without[m]["pass"] if m in without else base) for m in (trade.a, trade.b)}
    ma, ro_a = money_expected(aft, as_of=now)
    ta = aft.title_result().title_odds
    z = rules.z if rules is not None else None
    pfloor = rules.title_floor if rules is not None else 0.0

    def bar(se, prob):
        if z is None or se is None:
            return None
        return max(z * se, pfloor) if prob else z * se

    want = [int(trade.window_week) + k for k in range(REPORT_WEEKS)]
    weeks = [w for w in want if w in base.week_results]
    if weeks != [w for w in want if w <= max(base.week_results)]:
        raise _refuse(f"weeks {[w for w in want if w not in base.week_results]} are not in the season pass's "
                      "draws: the trade's weeks are reported from the pass, never simulated again")
    teams, readout = {}, {}
    for m in (trade.a, trade.b):
        ref = before_of[m]
        if id(ref) not in readout:
            readout[id(ref)] = (money_expected(ref, as_of=now)[0], ref.title_result().title_odds)
        mb, tb = readout[id(ref)]
        j = base.managers.index(m)
        rows = {}
        # title odds: the readout's numbers (percent in title_result); the SE from the champion indicator
        d, se = _paired((aft.reg_finish[:, 0] == j).astype(float), (ref.reg_finish[:, 0] == j).astype(float))
        before, after = float(tb[m]) / 100.0, float(ta[m]) / 100.0
        rows["title"] = {"before": _r(before), "after": _r(after), "change": _r(after - before), "se": _r(se),
                         "bar": _r(bar(se, True))}
        d, se = _paired(aft.dollars[:, j], ref.dollars[:, j])
        rows["money"] = {"before": _r(mb[m], 2), "after": _r(ma[m], 2), "change": _r(ma[m] - mb[m], 2),
                         "se": _r(se, 2), "bar": _r(bar(se, False), 2)}
        wk = []
        for w in weeks:
            xb, xa = ref.week_results[w][:, j], aft.week_results[w][:, j]
            d, se = _paired(xa, xb)
            opp = _opponent(base, w, m)
            wk.append({"week": int(w), "opponent": opp,
                       "before": None if np.isnan(xb).all() else _r(np.nanmean(xb)),
                       "after": None if np.isnan(xa).all() else _r(np.nanmean(xa)),
                       "change": _r(d), "se": _r(se), "bar": _r(bar(se, True))})
        rows["weeks"] = wk
        for k in ("title", "money"):
            x = rows[k]
            x["within"] = None if x["bar"] is None or x["change"] is None else bool(abs(x["change"]) <= x["bar"])
        for x in wk:
            x["within"] = None if x["bar"] is None or x["change"] is None else bool(abs(x["change"]) <= x["bar"])
        teams[m] = rows
    players = []
    for frm, to, names in ((trade.a, trade.b, trade.b_gets), (trade.b, trade.a, trade.a_gets)):
        for n in names:
            players.append({"player": n, "from": frm, "to": to, "keep": _keep(keep, frm, n)})
    for m, ns in trade.drops.items():
        for n in ns:
            src = m if _keep(keep, m, n) is not None else next((o for o in keep if _keep(keep, o, n) is not None), m)
            players.append({"player": n, "from": m, "to": None, "dropped": True, "keep": _keep(keep, src, n)})
    for m, ns in (trade.adds or {}).items():
        for n in ns:                              # G2b: a free agent has no keep chance yet (the keeper watch's)
            players.append({"player": n, "from": None, "to": m, "added": True, "keep": _keep(keep, m, n)})
    min_gp = dv.MIN_GP if min_gp is None else min_gp
    picks = []
    for to, frm, ps in ((trade.a, trade.b, trade.a_picks), (trade.b, trade.a, trade.b_picks)):
        for p in ps:
            n_in = int(picks_in_round(p.year, p.round))
            odds = pick_slots(aft, p, n_in) if p.year == int(next_draft) else None
            picks.append({"pick": {"year": p.year, "round": p.round, "owner": p.owner}, "from": frm, "to": to,
                          "picks_in_round": n_in, "odds": odds,
                          "odds_source": "after" if odds is not None else None,
                          "history": [slot_history(lines, p.round, s, min_gp) for s in range(1, n_in + 1)]})
    return {"kind": "trade", "request": trade.request, "a": trade.a, "b": trade.b,
            "window": {"week": int(trade.window_week), "day": trade.window_day.isoformat()},
            "gets": {trade.a: {"players": list(trade.a_gets), "picks": [p.text() for p in trade.a_picks]},
                     trade.b: {"players": list(trade.b_gets), "picks": [p.text() for p in trade.b_picks]}},
            "drops": {m: list(v) for m, v in trade.drops.items()},
            "adds": {m: list(v) for m, v in (trade.adds or {}).items()},
            "chosen": _chosen_public(trade.chosen),
            **({"without": {m: {k: x[k] for k in ("add", "drop", "to_il")} for m, x in without.items()}} if without
               else {}),
            "teams": teams, "players": players, "picks": picks, "weeks": weeks, "near_weeks": weeks[:2],
            "sims": int(sims), "seed": int(seed),
            "noise": {"z": z, "title_floor": pfloor if rules is not None else None},
            "seconds": {"passes": round(t_pass, 2), "total": round(time.perf_counter() - t0, 2)},
            "_passes": (base, aft)}


def _chosen_public(chosen) -> dict:
    from .gm_trade_choice import public as _pub
    return _pub(chosen)


def _opponent(sp, w: int, m: str) -> Optional[str]:
    wd = next((x for x in (sp.data.schedule or {}).get("weeks", []) if int(x["week"]) == int(w)), None) \
        if getattr(sp, "data", None) is not None else None
    for mu in (wd or {}).get("matchups", []):
        if mu["manager_a"] == m:
            return mu["manager_b"]
        if mu["manager_b"] == m:
            return mu["manager_a"]
    return None


def _keep(keep: Mapping, m: str, n: str) -> Optional[float]:
    from .data_loader import PlayerIndex
    k = (keep or {}).get(m) or {}
    hit = PlayerIndex({x: x for x in k}).canonical(n)
    return None if hit is None or k.get(hit) is None else _r(k[hit], 4)


# =============================================================================
# the live path
# =============================================================================

def trade_world(ctx, window_week: int, window_day: date) -> TradeWorld:
    """The TradeWorld on today's files: the ledger's coming rosters at the window (move_ledger.simulate on
    the live entries, as a Trade: entry is checked), the tracker's pick ownership (gm_snapshot.draft_picks),
    draft_history's live rounds, the deadline and the roster shape (move_ledger's readers)."""
    from . import draft_history as DH, gm_snapshot, move_ledger as ml
    from .data_loader import CURRENT_SEASON, NUM_TEAMS
    teams = ml.simulate(ctx.world, ctx.live_entries(), int(window_week), strict=set())["teams"]
    rosters = {m: (tuple(t.active), tuple(t.il)) for m, t in teams.items()}
    dp = gm_snapshot.draft_picks(ctx.base, ctx.managers, CURRENT_SEASON)
    owners = {}
    for y, d in dp["drafts"].items():
        for x in d["changed_hands"]:
            owners[(int(y), int(x["round"]), x["from"])] = x["owner"]
    season = lambda y: f"{int(y)}-{str(int(y) + 1)[2:]}"
    spots, il, _budget = ml.roster_shape()
    return TradeWorld(managers=list(ctx.managers), rosters=rosters, universe=list(ctx.world.universe), owners=owners,
                      drafts=sorted(int(y) for y in dp["drafts"]),
                      live_rounds=lambda y: DH.live_rounds(season(y)),
                      picks_in_round=lambda y, r: DH.picks_in_round(season(y), int(r), NUM_TEAMS),
                      deadline=ml.trade_deadline(), today=ctx.now.date(), active_spots=int(spots),
                      il_slots=int(il), window_week=int(window_week), window_day=window_day,
                      free_agents=list(ctx.inputs.pool))


def window_of(ctx) -> tuple:
    """(week, Monday) the trade takes effect: the window advice's horizon names (rule 13: the following
    Monday for a trade agreed midweek; the open window while a Monday window is open)."""
    hz = ctx.hz
    return int(hz.weeks[0]), hz.effective.date() if hasattr(hz.effective, "date") else hz.effective


def season_seed(base, week: int) -> int:
    """The week's live-line seed: the nightly's title odds are priced at it (nightly.step_title_odds)."""
    p = Path(base) / "output" / f"live_lines_week{int(week)}.state.json"
    if not p.is_file():
        raise _refuse(f"{p.relative_to(Path(base)).as_posix()} is missing: a trade is priced at the week's seed "
                      "(price the week's line first)")
    return int(json.loads(p.read_text(encoding="utf-8"))["seed"])


def trade_sims(cfg: dict = None) -> int:
    """config simulations.trade_sims (Nick, 12-08: 20,000 -- two passes at the nightly's 50,000 took ~3 min of
    engine time; at 20,000 the paired noise is ~0.2 pts of title odds and ~$0.50 of expected money). Missing or
    not a positive integer RAISES: never defaulted."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    v = ((cfg or {}).get("simulations") or {}).get("trade_sims")
    if not isinstance(v, int) or isinstance(v, bool) or v < 1:
        raise _refuse(f"config simulations.trade_sims must be a positive whole number, not {v!r}: the trade "
                      "pricing's sims are never defaulted")
    return int(v)


def trade_grids(ctx, trade: Trade, weeks) -> dict:
    """GD1 (Nick 12-19: "Not being able to see my game grid seems pretty lame, yeah?"): {manager: grid} for
    both sides -- gm_price.plan_grid on the roster plans the two season passes play: advice's plan with the
    ledger's known moves (ctx.inputs' PlanSpec: roster_plan.for_run's) and the same with the trade added at its
    window (Trade.known: the season pass's own encoding), every return and activation drop at every window
    included, so the grid and the win % read one plan. Each day of `weeks` from the window (or today)."""
    from . import advice_v2 as av
    from .gm_price import plan_grid
    g = ctx.grid()
    P0 = av._plan(ctx.inputs, prior=False)
    P1 = av._plan(ctx.inputs, trade.known(), prior=False)
    first_day = max(g.today, trade.window_day)
    out = {}
    for m in (trade.a, trade.b):
        b, a = av.grid_rosters(P0, m, weeks), av.grid_rosters(P1, m, weeks)
        out[m] = plan_grid(g, m, weeks, b.get, a.get, first_day)
    return out


def do_nothing_weeks(inputs, trade: Trade, weeks, opponents: Mapping, ties: Mapping, rules=None,
                     settings=None) -> tuple:
    """GG1: ({"weeks": {m: rows as "teams"[m]["weeks"]}, "states": {m: [[{"week", "after"}] per choice]}}, {m: what
    only_grid draws}) for both sides: doing nothing, then only this trade (its named, forced or engine-chosen drops and
    adds). When the rosters can't be made: ({"error"}, {}): the card keeps the season passes' weeks and grids."""
    from . import advice_v2 as av, do_nothing as dn
    settings = settings or av.Settings()
    weeks = [int(w) for w in weeks]
    inputs = av.with_open(dn.origin(inputs), max(weeks))
    known = trade.known()
    try:
        P = av._plan(inputs, known, prior=False)
        lay = {m: dn.lay_out(inputs, m, known, weeks, P=P) for m in (trade.a, trade.b)}
        rows, sts, draw = {}, {}, {}
        for m, o in ((trade.a, trade.b), (trade.b, trade.a)):
            opp = {w: opponents[m][w] for w in weeks}
            pr = dn.price(inputs, lay[m], settings, opp, {w: float(ties.get((m, w), 0.5)) for w in weeks},
                          theirs=lay[o])
            rows[m] = []
            for w in weeks:
                x, y = pr.states[0][w].wins, pr.base[w].wins
                d, se = (None, None) if x is None else _paired(x, y)
                bar = None if rules is None or se is None else max(rules.z * se, rules.title_floor)
                rows[m].append({"week": w, "opponent": opp[w], "before": None if y is None else _r(y.mean()),
                                "after": None if x is None else _r(x.mean()), "change": _r(d), "se": _r(se),
                                "bar": _r(bar), "within": None if bar is None else bool(abs(d) <= bar)})
            sts[m] = [[{"week": w, "after": None if s[w].wins is None else _r(s[w].wins.mean())} for w in weeks]
                      for s in pr.states]
            gets = (trade.a_gets if m == trade.a else trade.b_gets)
            draw[m] = {"nothing": dn.pack_nothing(lay[m].base, pr.base, dn.today(inputs, m)),
                       "pack": dn.pack(pr, lambda w: av.window_day(inputs.plan, int(w))),
                       "adds": list(gets) + list((trade.adds or {}).get(m, ()))}
    except (dn.Illegal, dn.NothingError) as e:
        return {"error": str(e)}, {}
    return {"weeks": rows, "states": sts}, draw


def price_live(base_path=".", text: str = "", manager: str = None, now: datetime = None, ctx=None,
               sims: int = None, with_grid: bool = True) -> dict:
    """The trade on today's files, seen by `manager` (default: the request's first). Returns the result with
    "as_of", the run the tags came from, and the seconds."""
    from . import advice_goals as ag, gm_context
    sims = int(sims) if sims is not None else trade_sims()
    t0 = time.perf_counter()
    if ctx is None:
        ctx = gm_context.load(base_path, now)
    t_ctx = round(time.perf_counter() - t0, 2)
    req = parse(text, ctx.managers)
    if manager is not None:
        req = seen_by(req, manager)
    ww, wday = window_of(ctx)
    tw = trade_world(ctx, ww, wday)
    trade = check(req, tw)
    try:
        rules = ag.NoiseRules.from_config()
    except ag.GoalError:
        rules = None
    t_c = time.perf_counter()
    if trade.need_drops or trade.fill_spots or trade.adds or trade.drops:
        # G2b: the drops and fills the trade leaves to the engine, ONE pass on advice's inputs
        # (gm_trade_choice), then the two season passes price the trade with them
        from . import gm_trade_choice as gc
        trade = with_choices(trade, gc.choose(ctx.inputs, trade, rules=rules))
    t_choice = round(time.perf_counter() - t_c, 2)
    args = pricing_args(ctx, tw)
    without, base = without_trade(ctx, trade, args=args, sims=sims, now=ctx.now)             # B4
    res = price(ctx.data, trade, sims=sims, now=ctx.now, rules=rules, base_pass=base, without=without, **args)
    t_g = time.perf_counter()
    res["only"], draw = do_nothing_weeks(ctx.inputs, trade, res["weeks"], *ctx.opponents(res["weeks"]), rules=rules)
    if with_grid and draw:                                   # GG1
        from .gm_price import only_grid
        g = ctx.grid()
        first_day = max(g.today, trade.window_day)
        res["grid"] = {m: only_grid(g, m, res["weeks"], x["nothing"], x["pack"], x["adds"], first_day)
                       for m, x in draw.items()}
    elif with_grid:
        res["grid"] = trade_grids(ctx, trade, res["weeks"])
    from . import advice_v2 as av
    if av.real_on(ctx.inputs):                     # AP1 rule 3: the active spots the trade leaves open, said plainly
        P1 = av._plan(ctx.inputs, trade.known(), prior=False)
        res["open"] = {m: int(P1[int(trade.window_week)][m].get("open") or 0) for m in (trade.a, trade.b)}
    res["seconds"]["grid"] = round(time.perf_counter() - t_g, 2) if with_grid else None
    res["seconds"]["context"] = t_ctx
    res["seconds"]["checks"] = round(t_c - t0 - t_ctx, 2)
    res["seconds"]["choices"] = t_choice
    res["seconds"]["total"] = round(time.perf_counter() - t0, 2)
    res.update(live_extras(ctx, trade))
    return res


def pricing_tags(ctx) -> tuple:
    """(the tags the season passes price on, None or {"first_tip", "changed"}). While the day's games are on, the
    week's live line stays as it was before the first tip, and the season pass refuses tags the line wasn't priced
    on (season_sim._tag_chain): a trade couldn't be priced once one rostered tag had changed (Nick, 12-26 at
    night). So during the lock it's the day's tag record the line was priced on: the newest one whose rostered
    tags are the line's. "changed": the rostered players whose tag is different now, for the card. Before the
    first tip, the latest record, as always. RAISES TradeRefused when no record of the day matches the line."""
    from . import absence, price_lock, tag_records
    from .data_loader import PlayerIndex
    from .title_odds_run import line_anchors
    from .week_state import week_for_date
    latest = tag_records.as_tags(tag_records.latest(ctx.base))
    st = price_lock.status(ctx.now, ctx.data.nba_schedule)
    if not st["locked"]:
        return latest, None
    names = sorted({n for v in ctx.data.get_current_rosters().values() for n in v})
    chain = lambda x: absence.chain_tag(x) if x is not None else None                       # noqa: E731
    line = PlayerIndex({n: t for n, (t, _a) in
                        line_anchors(ctx.base)(week_for_date(ctx.data, ctx.now.date())).items()})
    rows = sorted((r for r in tag_records.read(ctx.base) if r["league_day"] == st["league_day"]),
                  key=lambda r: datetime.fromisoformat(r["taken_at"]), reverse=True)
    for r in rows:
        tags = tag_records.as_tags(r)
        if all(chain(tags.get(n)) == chain(line.get(n)) for n in names):
            shown = lambda x: str(x or "HEALTHY").upper()                                      # noqa: E731
            return tags, {"first_tip": st["first_tip"],
                          "changed": [n for n in names if shown(tags.get(n)) != shown(latest.get(n))]}
    raise _refuse("Games are on, and today's locked odds don't match any injury tags on file, so this trade can't be "
                  "priced until tonight's run (after 12:15 AM Pacific)")


def pricing_args(ctx, tw: TradeWorld) -> dict:
    """price()'s inputs on today's files (price_live's own; V3's trade ideas price with exactly these): the
    week's live-line seed, the latest tag record, the line's anchors, the ledger's known moves, advice's keep
    chances, the slot history's lines, the picks per round and the next draft. A pure extraction (12-11):
    price_live's numbers are unchanged."""
    from . import move_ledger as ml
    from .data_loader import CURRENT_SEASON
    from .title_odds_run import line_anchors
    statuses, _locked = pricing_tags(ctx)
    return {"seed": season_seed(ctx.base, int(ctx.data.current_week)), "statuses": statuses,
            "tag_anchors": line_anchors(ctx.base),
            "known_base": ml.known_moves(ctx.base, now=ctx.now) if ml.mode() == "on" else {},
            "keep": {m: dict(st.keep) for m, st in ctx.inputs.managers.items()},
            "lines": history_lines(ctx.base), "picks_in_round": tw.picks_in_round,
            "next_draft": int(CURRENT_SEASON[:4]) + 1}


def live_extras(ctx, trade: Trade) -> dict:
    """The live result's "as_of", "sources" and (V5) each side's "team_status" (price_live's own)."""
    # V5: each side's team status (it moves only the protection an engine-chosen drop respects, G2b's
    # advice_v2.protected_for; the season passes and every number above never read it)
    from . import advice_live as al
    rules = getattr(ctx.inputs, "team_status", None) or {}
    return {"as_of": ctx.now.isoformat(timespec="seconds"), "locked": pricing_tags(ctx)[1],
            "sources": {"tags_run": ctx.meta.get("tags_run"), "tags_taken_at": ctx.meta.get("tags_taken_at"),
                        "horizon": ctx.hz.label()},
            "team_status": {m: al.status_dict(rules.get(m)) for m in (trade.a, trade.b)}}


def check_live(base_path=".", text: str = "", manager: str = None, now: datetime = None, ctx=None) -> dict:
    """T2 (12-10): the trade offer's Accept re-check -- check() alone, on today's files (the ledger's coming
    rosters at the window, the tracker's pick ownership, the deadline), seen by `manager` (the one accepting).
    Nothing is priced and nothing is written. Returns {"ok": True, "request", "window": {"week", "day"},
    "as_of", "sources"}; RAISES TradeRefused with the rule's words (a player no longer on his team, a pick no
    longer owned, the deadline passed, ...). Engine-chosen drops and fills aren't chosen here: they are a
    pricing's, and Accept is a record only (Nick, 12-10)."""
    from . import gm_context
    if ctx is None:
        ctx = gm_context.load(base_path, now)
    req = parse(text, ctx.managers)
    if manager is not None:
        req = seen_by(req, manager)
    ww, wday = window_of(ctx)
    trade = check(req, trade_world(ctx, ww, wday))
    return {"ok": True, "request": trade.request, "window": {"week": int(ww), "day": wday.isoformat()},
            "as_of": ctx.now.isoformat(timespec="seconds"),
            "sources": {"tags_run": ctx.meta.get("tags_run"), "horizon": ctx.hz.label()}}


def public(res: dict) -> dict:
    """The result without the internal keys, plus "card": every string the result card shows. T2 (12-10): plus
    "card_partner" and "summary_partner", the same card and text from the OTHER side (his column first): what
    the trade partner's GM page shows when this pricing is sent to him as an offer (the same numbers, reordered
    here; the Worker and the page format nothing)."""
    out = {k: v for k, v in res.items() if not k.startswith("_")}
    out["card"] = card(out)
    out["card_partner"] = card(out, first=out["b"])
    out["summary_partner"] = summary_text(out, c=out["card_partner"])
    return out


# =============================================================================
# the text (the card's strings, and the plain summary)
# =============================================================================

def _pct(x, signed=False, k=1) -> str:
    """A chance, its change, a keep chance (0-1): DEC1's one decimal everywhere (k=1)."""
    if x is None:
        return "—"
    v = 100.0 * float(x)
    s = f"{v:+.{k}f}%" if signed else f"{v:.{k}f}%"
    return s.replace("-", MINUS)


def _usd(x, signed=True) -> str:
    if x is None:
        return "—"
    v = int(round(float(x)))
    if v == 0:
        return "$0"
    s = f"${abs(v):,}"
    return (("+" if v > 0 else MINUS) + s) if signed else s


def slot_pct(p) -> str:
    """A chance on the hub's rule (hub_v2.money_view.pct, League > Money's): one decimal (Nick 12-16), "<0.1%" and ">99.9%",
    never a 0% or 100% that the sample doesn't make exactly."""
    from .hub_v2.money_view import pct
    return pct(float(p))


def printed_change(before, after, chance: bool) -> float:
    """The change beside a before and an after is the difference of the two PRINTED numbers (Nick 12-16 for the hub,
    12-24 for the GM's cards: 53.5% -> 61.3% said +7.7%). chance: 0-1, printed to a tenth of a percent; else dollars."""
    if chance:
        return round(round(100.0 * float(after), 1) - round(100.0 * float(before), 1), 1) / 100.0
    return float(int(round(float(after))) - int(round(float(before))))


def _dir(x) -> str:
    return "" if x is None or abs(float(x)) < 1e-12 else ("up" if x > 0 else "down")


def _md(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%a} {d:%m-%d}"


def _pick_name(p: dict) -> str:
    return f"{p['owner']}'s {p['year']} {ordinal(p['round'])}"


def _gets_line(m: str, g: dict, picks: list) -> str:
    items = [_pick_name(p["pick"]) for p in picks if p["to"] == m] + list(g["players"])
    return f"{m} gets " + (" + ".join(items) if items else "nothing")


def move_lines(res: dict, first: str = None) -> list:
    """G2b: each side's drops and adds as the card says them -- a named one plainly (a protected keeper's
    noted), the engine's with why ("the drop that costs him least (Balanced)", "his best free agent
    (Balanced)") and its runner-up when that is within the noise ("≈ X: 0.4% behind, within the noise"), and
    an open spot left for the next window ("waits for Mon 12-21 (no week-8 add left)")."""
    out = []
    ch = res.get("chosen") or {}
    for m in _order(res, first):
        e = ch.get(m) or {}
        for kind, verb in (("drops", "drops"), ("adds", "adds")):
            every = list((res.get(kind) or {}).get(m) or [])
            picked = list((e.get(kind) or {}).get("players") or [])
            named = [n for n in every if n not in picked]
            if named:
                prot = set(e.get("protected_named") or []) if kind == "drops" else set()
                out.append(f"{m} {verb} " + ", ".join(n + (" (a protected keeper)" if n in prot else "")
                                                      for n in named))
            if picked:
                one = len(picked) == 1
                why = (("the drop that costs him least" if one else "the drops that cost him least")
                       if kind == "drops" else ("his best free agent" if one else "his best free agents"))
                out.append(f"{m} {verb} {', '.join(picked)}: {why} (Balanced)")
                ru = e[kind].get("runner_up") or {}
                if ru.get("within"):
                    out.append(f"≈ {', '.join(ru['players'])}: {_pct(ru['gap'])} behind, within the noise")
        alone = (res.get("without") or {}).get(m)
        if alone:                                # B4: what his "before" is
            what = " title odds and money" if (res.get("only") or {}).get("weeks") else ""      # GG1: not the weeks
            out.append(f"{m}{chr(8217)}s{what} before: no trade, and he adds {alone['add']}"
                       + (f" for {alone['drop']}" if alone.get("drop") else ""))
        wt = e.get("waits")
        if wt:
            n = int(wt["spots"])
            when = f"for {_md(wt['until'])}" if wt.get("until") else "(no window left this season)"
            out.append(f"{m}'s open spot{'s' if n > 1 else ''} wait{'' if n > 1 else 's'} {when} "
                       f"(no week-{wt['week']} add left)")
        elif (res.get("open") or {}).get(m):
            from .gm_price import open_text
            out.append(f"{m}: {open_text(res['open'][m])}")
    return out


def _order(res: dict, first: str = None) -> list:
    """The two sides, `first`'s first (T2: the trade partner's view of an offer); the pricing's own order
    (its job's manager first) when first is None. Another name raises."""
    a, b = res["a"], res["b"]
    if first is None or first == a:
        return [a, b]
    if first == b:
        return [b, a]
    raise ValueError(f"{first!r} is on neither side of this trade ({a}, {b})")


def card(res: dict, first: str = None) -> dict:
    """The result card's strings (the mock, 12-08): the head, the window, the two sides, the two-column table
    (title odds, expected money both pots, win % for the three weeks, each traded player's keep chance), the
    picks' "where it lands" bars with each slot's history, and the footer lines. Numbers formatted here only.
    first (T2): the side whose column, side line and move lines come first (default: the pricing's manager)."""
    cols = _order(res, first)
    sides = [_gets_line(m, res["gets"][m], res["picks"]) for m in cols]
    drops = move_lines(res, first)
    rows = []

    def cell(x, fmt, chg, chance=False):
        if x is None or x.get("before") is None:
            return {"v": "—", "d": "", "dir": "", "noise": ""}
        change = printed_change(x["before"], x["after"], chance)
        c = {"v": f"{fmt(x['before'])} {ARROW} {fmt(x['after'])}", "d": chg(change), "dir": _dir(change),
             "noise": "within" if x.get("within") else ""}
        if chance:                       # R4a: the hub rounds a chance once, from the engine's own number
            c["raw"] = [round(float(x[k]), 6) for k in ("before", "after", "change")]
        return c

    rows.append({"k": "title", "label": "Title odds", "cells": [cell(res["teams"][m]["title"], _pct,
                                                                    lambda c: _pct(c, True), True) for m in cols]})
    rows.append({"k": "money", "label": "Expected money, both pots",
                 "cells": [cell(res["teams"][m]["money"], lambda v: _usd(v), lambda c: _usd(c)) for m in cols]})
    for i, w in enumerate(res["weeks"]):
        cells = []
        for m in cols:
            x = next((y for y in ((res.get("only") or {}).get("weeks") or {}).get(m)
                      or res["teams"][m]["weeks"] if y["week"] == w), None)          # GG1: do nothing -> only this trade
            c = cell(x, lambda v: _pct(v), lambda c: _pct(c, True), True)
            if x is not None and x.get("opponent"):
                c["sub"] = f"vs {x['opponent']}"
            cells.append(c)
        rows.append({"k": f"wk{w}", "label": f"Win % wk {w}", "cells": cells})
    for p in res["players"]:
        if p.get("added") and p["keep"] is None:
            continue                     # a free agent has no keep chance: no row (Nick 12-09, G2b d1)
        cells = [{"v": "", "d": "", "dir": "", "noise": ""} for _ in cols]
        cells[cols.index(p["from"] if p.get("from") is not None else p["to"])] = {
            "v": _pct(p["keep"]) if p["keep"] is not None else "—", "d": "", "dir": "", "noise": ""}
        lab = f"Keep chance: {p['player']}" + (" (dropped)" if p.get("dropped") else "") + \
            (" (added)" if p.get("added") else "")
        rows.append({"k": "keep", "label": lab, "cells": cells})
    noisy = [r["label"] for r in rows if any(c.get("noise") for c in r["cells"])]
    picks = []
    for p in res["picks"]:
        bars, hist = [], []
        n = p["picks_in_round"]
        odds = p["odds"]
        top = max((odds["slots"] + [odds["none"]]) if odds else [0]) or 1.0
        for s in range(1, n + 1):
            h = p["history"][s - 1]
            seen = [f"{x['player']} {('%.1f' % x['fppg']) if x['fppg'] is not None else str(x['starts']) + ' starts'}"
                    f"{' so far' if x['so_far'] else ''} ({x['season'][2:]})" for x in h["picks"]]
            nd = h["drafts"]
            tail = ("no keeper-era draft had this pick" if nd == 0 else
                    f"{nd} draft{'s' if nd > 1 else ''}" + (": rough" if nd < 3 else ""))
            line = f"{p['pick']['round']}.{s:02d}: " + ("; ".join(seen) + " · " if seen else "") + tail
            bar = {"k": f"Pick {s}", "h": line}
            if odds:
                v = odds["slots"][s - 1]
                bar.update(p=slot_pct(v), w=f"{(v / top) * 100.0:.1f}%")
            bars.append(bar)
        if odds and odds["none"]:
            bars.append({"k": "No pick", "p": slot_pct(odds["none"]), "w": f"{(odds['none'] / top) * 100.0:.1f}%",
                         "h": f"if {p['pick']['owner']} wins the Cup, his 10th-round pick is his 6th keeper"})
        head = f"{_pick_name(p['pick'])} → {p['to']}"
        sub = ("where it lands, after the trade" if odds else
               f"{p['pick']['year']} order: the {p['pick']['year'] - 1}-{str(p['pick']['year'])[2:]} finish, not "
               "priced yet")
        picks.append({"h": head, "sub": sub, "bars": bars})
    sims = f"{res['sims']:,} sims"
    from . import gm_issue
    run = gm_issue.run_label((res.get("sources") or {}).get("tags_run"))
    foot = [("Priced on " + run if run else "Priced") + f" · {sims}"]
    lk = res.get("locked")
    if lk:                                                  # Nick, 12-27: a trade priced while games are on
        tip = datetime.fromisoformat(lk["first_tip"])
        foot.append(f"Games are on: the season odds use the tags from before the {tip:%I:%M %p} Pacific first tip.".replace("the 0", "the "))
        if lk["changed"]:
            foot.append("Tag changed since, not counted: " + ", ".join(lk["changed"]) + ".")
    tsd = res.get("team_status") or {}
    set_ = [f"{m} {v['label']}" for m, v in tsd.items() if v.get("priced_for")]
    if set_:                                                # V5: an engine-chosen drop respects the status's keepers
        foot.append("Team status: " + ", ".join(set_) + " (only an engine-chosen drop follows it).")
    only = res.get("only") or {}
    if only.get("weeks"):                                   # GG1
        foot.append("Win % by week and the grids: making no moves, then only this trade. Title odds and money assume "
                    "injured players come back and are activated.")
        if any(len(x) > 1 for x in only["states"].values()):
            foot.append("A choice in a grid redraws that grid only; the win % rows are the grids as they open.")
    elif only.get("error"):
        foot.append("Win % by week and the grids count injured players as activated when they are back.")
    if res["picks"]:
        foot.append("Picks aren't in the odds above.")
    if noisy:
        foot.append("Within the noise: " + ", ".join(noisy) + ".")
    grids = []
    for m in cols:                                          # GD1: his team first, as the columns
        v = ((res.get("grid") or {}).get(m) or {}).get("view")
        if v:
            grids.append({"m": m, "head": f"{m}{chr(8217)}s games grid {chr(183)} with the trade",
                          "weeks": v["weeks"], "notes": v.get("notes") or [],
                          **({"more": v["more"], "states": v["states"]} if v.get("states") else {})})
    return {"head": "Trade priced", "from": f"from {_md(res['window']['day'])}", "sides": sides, "drops": drops,
            "cols": cols, "rows": rows, "picks": picks, "foot": foot, "grids": grids}


def summary_text(res: dict, c: dict = None) -> str:
    """The plain text: what the GM reads (and a desk check prints). The card's strings, in lines. c (T2): the
    card to write out (default: the pricing's own; card_partner for the trade partner's GM)."""
    c = c or res.get("card") or card(res)
    out = [f"Trade priced, {c['from']}: {res['request']}"]
    out += [f"- {s}" for s in c["sides"] + c["drops"]]
    out.append(f"{'':28s} {c['cols'][0]:>24s} | {c['cols'][1]}")
    for r in c["rows"]:
        cl = [(x["v"] + (f" ({x['d']})" if x["d"] else "") + (" [noise]" if x.get("noise") else "")
               + (f" {x['sub']}" if x.get("sub") else "")) for x in r["cells"]]
        out.append(f"{r['label'][:28]:28s} {cl[0]:>24s} | {cl[1]}")
    for p in c["picks"]:
        out.append(f"{p['h']} ({p['sub']}):")
        for bar in p["bars"]:
            out.append(f"  {bar['k']}" + (f" {bar['p']}" if bar.get("p") else "") + f" -- {bar['h']}")
    for m in c["cols"]:                                     # GD1: each team's starts, the card's grid weeks
        gr = (res.get("grid") or {}).get(m)
        if not gr:
            continue
        parts = []
        for w in gr["weeks"]:
            b, a = w["starts"]
            dd = a - b
            ds = f"+{dd}" if dd > 0 else (MINUS + str(-dd) if dd < 0 else "0")
            parts.append(f"wk {w['week']} {b} {ARROW} {a} ({ds})")
        out.append(f"{m}'s starts (the games grid): " + "; ".join(parts))
    out += c["foot"]
    return "\n".join(out)
