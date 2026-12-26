"""
hub_v2/team_value.py -- ENGINE SIDE of the roster table's Value group (4c2,
claude/HANDOFF_4C2_TEAMS_MATCHUPS_2026-11-18.md s.1): Team value and Title
delta, per rostered player, built inside hub_state.build.

TEAM VALUE: the points a player adds to his manager's optimal daily lineups
over the next two fantasy weeks, against the best available free agent:

    TV(P) = total(R) - max_F total(R - P + F)

  R        the manager's ACTIVE roster as it will stand in the window's weeks:
           the ledger's pending moves applied (B3, 12-23: coming_rosters, the
           rosters Advice prices), so a claim waiting for Monday is in it and
           the player it drops is not. His IL slots are not in it (an IL
           occupant gets no Team value, his row says why); a player who leaves
           before the window gets none either ("leaving"). When a pending move
           joins only in the window's second week, each week is priced on its
           own roster and only players in both can be the drop;
  total    marginal_value.roster_totals: per day, the exact daily fill of the
           players who will be available (the absence model: tags anchored at
           their fetch day, the NBA report, injury and plays entries, rest
           entries, return ramps and the baseline hazard: marginal_value's
           as_line, B11), the starters'
           expected FPPG, summed over the window, averaged over SIMS keyed
           simulations (common random numbers: an unchanged player's draws
           never move);
  window   advice's horizon (advice_v2.horizon_for): before Monday's window
           closes, this week and next; after it, next week and the week after
           (a move made now joins at the next window, rule 7). The two weeks
           advice prices a move over, so the two speak of the same weeks;
  F        the free agents (the hub's own pool: PLAYERLIST free agents minus
           the chat's claims, plus the chat's drops), screened to the
           SHORTLIST best by projected FPPG x his team's games in the window,
           then each tried exactly in P's place; the best one is the
           replacement.

  Positive: he is worth more to this lineup than any free agent would be.

TITLE DELTA: TV x the causal price of a point (injured_drop.point_value_parts,
the stakes file's near-tie leverage x the margin density: the one price advice
uses), as title-odds POINTS of the phase's top prize (the regular-season title
through week 15, the championship after, as advice shows it). One price per
manager, the mean of the window's two weekly prices, so TITLE DELTA HAS TEAM
VALUE'S SIGN BY CONSTRUCTION (a price below zero RAISES). This is the
linearised twin of advice's horizon term for the move "drop him, add the best
free agent": advice prices that move's win-chance change x the leverage;
d(win) ~ density x d(points) for a small change, so the two agree to first
order, and exactly in sign.

VALUE TO YOU BY RANGE (VTY1, Nick 12-09: "value to you should follow the
range"): each free agent F for each manager's active roster R, over Market's
seven ranges (hub_v2.ranges) and Advice's two weeks, from ONE pricing a night:

    V_r(F) = max_P total_r(R - P + F) - total_r(R)

  the span    every day from Advice's first week through the last week any
              range shows (the Cup's, today): ONE context, the same draws
              (common random numbers: keyed by player and day, so a day's
              draws never depend on how many days the context holds);
  P           each active player, or no one while R has an open spot;
  total_r     roster_totals' own sum over the range's days (each day's
              simulated best lineup, summed in day order, then the mean):
              Advice's two weeks are summed exactly as Team value's window,
              so that value is TODAY'S Value to you to the bit;
  the drop    per range: the drop that maximises THAT range's total (over two
              weeks the cheapest loss may be a hurt player; over the rest of
              the season someone else). Ties by name, as before.
  by week     each (F, P) pair's points by week are kept too (rounded), so a
              later run can re-derive a range whose weeks moved (the Monday
              close moves the join week) without pricing again.

NIGHTLY ONLY: span_price runs in the nightly's hub build (hub_state.build's
fa_value_out); every other build reuses that night's record
(output/fa_value_ranges.json, read_ranges) through reuse():
  - the record must be this league day's, schema RANGES_SCHEMA; else every
    value is a dash and the reason is named (fa_stale["all"]);
  - per manager: his roster (B3: with his pending moves) must be the one priced; else his values
    are dashes until the next nightly (fa_stale["managers"][m]);
  - a free agent the record lacks (new to a list since) is a dash;
  - a range whose days are the record's is the record's number exactly; one
    whose weeks moved (after the close) is re-derived from the by-week
    values: the sum over its weeks, its own best drop.

WR1 (Nick, 12-21: "we should fix it for the future"): A CHANGED ROSTER IS PRICED
AGAIN BY THE NEXT RUN, his alone. With reprice (every run but the nightly; never
a desk build), compute() runs span_price for the managers reuse() found changed
and keeps each one's own small record inside the night's ("repriced" {manager:
a record of him alone, its own priced_at}). reuse() then reads each manager from
his own record, so the others' numbers don't move by a bit. A failure leaves him
at the dash, named.

VTY2 (12-25, claude/VALUE_TO_YOU_EVERYWHERE_2026-12-25.md): EVERY PLAYER, NOT ONLY
FREE AGENTS. The same span and the same draws also price each rostered player
(his own team's, the other teams' and anyone on an IL slot) for every manager.
The definitions, the pieces the record keeps ("worth", schema 2) and the noise
are hub_v2/worth.py's; the free agents' own numbers did not move by a bit. The
pages read that record: Team value and Title delta above are no longer what the
roster table shows (compute() still returns them).

RAISES (TeamValueError) on a missing input. A missing stakes file (the
bootstrap) is not raised: Title delta then shows a dash and says why.
"""

from __future__ import annotations

import json
import time
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence

SIMS = 400           # B12 (12-23): was 48, whose spread was 7-9 points a number; 400 is about 3 (the page says "a few
                     # points either way"), for about 45 s more a night
SEED = 20261118
SHORTLIST = 8        # free agents tried in each player's place
RANGES_RELPATH = Path("output") / "fa_value_ranges.json"   # VTY1: the nightly's record (state)
RANGES_SCHEMA = 2    # VTY2: "worth", every rostered player too (hub_v2/worth.py)
HORIZON = "_h"       # the span's own key for Advice's two weeks (Players' Value to you, Team value's window)
WEEK_DP = 4          # the record's by-week values: rounded (re-derivation only; a priced range is exact)


class TeamValueError(RuntimeError):
    """An input Team value needs is missing or inconsistent; named."""


def horizon(now: datetime, week: int, wk_dates: dict, nba_schedule) -> tuple:
    """(kind, (w1, w2 or None)) -- advice's horizon at `now`."""
    from .. import price_lock
    from ..advice_v2 import horizon_for
    wk = {int(w): list(v) for w, v in wk_dates.items()}
    close = price_lock.window_close(wk[int(week)][0], nba_schedule)
    hz = horizon_for(now, int(week), wk, close)
    if hz is None:
        return None, ()
    return hz.kind, tuple(w for w in hz.weeks if w is not None)


def coming_rosters(base, now: datetime, week: int, wk_dates: dict, data, il_out: Optional[list] = None) -> Optional[list]:
    """B3: [{manager: [active]} for the window's first week, the same for its second (None: no second week)]
    with the ledger's pending moves applied -- advice_live.ledger_view, the rosters Advice prices. None when
    no window is left. compute()'s `coming`. il_out (VTY2): a list that gets the same weeks' IL slots, compute()'s
    `il`."""
    from .. import advice_live as al, move_ledger as ml
    _kind, weeks = horizon(now, week, wk_dates, data.nba_schedule)
    if not weeks:
        return None
    world = ml.World.from_base(Path(base), now=now, data=data)
    view = al.ledger_view(world, ml.read_rows(Path(base)), ml.read_states(Path(base)),
                          (weeks[0], weeks[1] if len(weeks) > 1 else None),
                          [str(n) for n in data.playerlist["player_name"]])
    if il_out is not None:
        il_out += [None if ro is None else {m: list(i) for m, (_a, i) in ro.items()} for ro in view["rosters"]]
    return [None if ro is None else {m: list(a) for m, (a, _il) in ro.items()} for ro in view["rosters"]]


def line_decided(data, tag_row: dict, statuses: dict) -> dict:
    """B11: what decides games besides the tags, for rostered players and free agents: the NBA report's
    verdicts and the plays entries (advice_v2.screen_decided, as Advice's screen reads them) and the live rest
    entries -- the run's own ("rest": rostered players) plus the entries on file for free agents, which the run
    leaves inert. An entry for a player out for the season is left out, as the run leaves it."""
    from types import SimpleNamespace
    from .. import absence
    from ..advice_v2 import screen_decided
    from ..data_loader import PlayerIndex
    t = tag_row.get("tags") or {}
    dec = absence.decided_checked(t.get("decided"))
    out = screen_decided(SimpleNamespace(decided=dec, fa_decided=t.get("free_agent_decided")))
    rest, st = PlayerIndex(dict(dec.get("rest") or {})), PlayerIndex(statuses)
    for e in (getattr(data, "injury_overrides", None) or {}).get("rest") or []:
        n = str(e.get("player_name"))
        if n not in rest and not absence.season_out(st.get(n)):
            rest[n] = absence.rest_spec({k: e[k] for k in ("kind", "n") if k in e})
    if rest:
        out["rest"] = dict(rest)
    return out


def compute(*, data, now: datetime, week: int, wk_dates: dict, active: Dict[str, List[str]],
            pool: List[str], tag_row: dict, tags: dict, sims: int = SIMS, seed: int = SEED,
            shortlist: int = SHORTLIST, fa: Optional[List[str]] = None, ranges: Optional[Sequence] = None,
            mode: Optional[str] = None, prior: Optional[dict] = None, prior_note: Optional[str] = None,
            reprice: bool = False, coming: Optional[Sequence[Optional[dict]]] = None,
            il: Optional[Sequence[Optional[dict]]] = None) -> dict:
    """{"weeks": [w...], "kind", "seconds", "sims", "values": {manager: {name:
    {"pts", "by_week": {w: pts}, "repl"}}}} or, with no window left this
    season, {"weeks": [], ...} and no values. tags: the hub's rostered tags
    (tag_records.hub_tags over every rostered player, IL slots included).
    fa (5e, "Value to you"): free agents to price for EVERY roster, into
    "fa_values" {manager: {name: {"pts", "by_week", "drop"}}}: the points he
    adds to that manager's best daily lineups over the same window, swapped
    for the active player whose loss costs least (no drop when the active
    roster has an open spot), the mirror of Team value; "fa_error" says why
    when it fails (soft: Team value stands), "fa_seconds" what it cost.

    VTY1: ranges (hub_v2.ranges.Range list, Market's) with mode "price" (the
    nightly) prices Value to you over every range from one span
    (span_price), or with mode "reuse" (every other build) reads `prior`
    (read_ranges' record, None when unusable: prior_note says why) through
    reuse(). Then also "fa_ranges" {range key: {manager: {name: {"pts",
    "drop"}}}}, "fa_stale" {"all": why or None, "managers": {manager: why}},
    "fa_source" ("priced" | "reused"), "fa_span" (the span's weeks) and, when
    priced, "fa_record" (write_ranges' record). "fa_values" is then Advice's
    two weeks from the same pricing (today's number, to the bit). WR1: reprice,
    with mode "reuse", prices each manager whose roster changed since `prior`
    priced him (reprice_changed): then "fa_record" is the updated record and
    "fa_repriced" names them; "fa_priced_by" {manager: his own time}. ranges
    None: Advice's two weeks only, as before VTY1.

    B3: active is today's; coming (coming_rosters) is what is priced: the rosters
    as they will stand, per week. "leaving" {manager: [players on his active
    roster today and not in the window]}: they have no value. None: active, in
    every week (a caller with no ledger).

    VTY2: il (coming_rosters' il_out), with ranges: "worth" {"ranges": {range key:
    {manager: {player: his numbers}}}, "noise", "stale", "owner" {player:
    manager}, "error"} for every rostered player and every priced free agent
    (hub_v2/worth.derive), priced in the same pass or read from the record,
    on the rosters as they are now. None: free agents only, as before."""
    from .. import marginal_value as mv
    from ..hub_state import free_agent_tags
    from ..data_loader import PlayerIndex
    from ..projections import load_player_projections, populate_actual_stats
    t0 = time.perf_counter()
    kind, weeks = horizon(now, week, wk_dates, data.nba_schedule)
    if not weeks:
        return {"weeks": [], "kind": None, "seconds": 0.0, "sims": sims, "values": {}, "fa_values": {},
                "fa_error": None, "fa_seconds": 0.0}
    projs = load_player_projections(data)
    populate_actual_stats(projs, data)
    today_active, later = active, {}
    if coming is not None:
        active, second = coming[0], (coming[1] if len(coming) > 1 else None)
        later = {m: list(v) for m, v in (second or {}).items() if set(v) != set(active[m])}
    index = lambda names: PlayerIndex({n: n for n in names})        # the ledger's names, Yahoo's and the hub's lists
    leaving = {m: sorted(n for n in v if n not in index(list(active[m]) + list(later.get(m) or []))) for m, v in
               today_active.items()}
    rostered = list(dict.fromkeys([n for v in active.values() for n in v] + [n for v in later.values() for n in v]))
    missing = [n for n in rostered if n not in projs]
    if missing:
        raise TeamValueError(f"no projection for {', '.join(missing)} (data/PLAYERLIST.xlsx): no Team value")
    on = index(rostered)
    stored = list(dict.fromkeys(n for wk_il in (il or ()) for v in (wk_il or {}).values() for n in v
                                if n in projs and n not in on))      # VTY2: IL slots
    held = index(rostered + stored)
    pool = [n for n in pool if n in projs and n not in held]
    statuses = {held.canonical(n): t for n, t in tags.items() if n in held}   # hub_tags: the hub's own
    known = index(tags)
    others = [n for n in rostered + stored if n not in known]        # joining by a pending move: a free agent's tag
    statuses.update({n: t for n, t in free_agent_tags(tag_row, pool + others).items() if t not in (None, "HEALTHY")})
    anchor = date.fromisoformat(str(tag_row["league_day"])[:10])
    names = rostered + stored + pool
    owner = {}                                       # VTY2: whose he is in these weeks (the second week's, when they differ)
    for act, ils in (() if il is None else ((active, il[0]), (later and dict(active, **later), il[1] if len(il) > 1 else None))):
        for m in active:
            owner.update({n: m for n in list((act or {}).get(m) or []) + [held.canonical(x) for x in
                                                                          (ils or {}).get(m) or [] if x in held]})
    ctx = mv.build_context({n: projs[n] for n in names}, {m: list(v) for m, v in active.items()},
                           data.nba_schedule, data.schedule["weeks"], "this_week", weeks[0] - 1,
                           injury_statuses=statuses, extra_players=names,     # a second week's joiner too
                           durability_prior=getattr(data, "durability_prior", None), sims=sims, seed=seed,
                           tag_anchor=anchor, decided=line_decided(data, tag_row, statuses), as_line=True)
    by_week = mv._week_dates(data.schedule["weeks"])
    teams = mv._teams_by_date(data.nba_schedule)
    ctx.weeks = list(weeks)
    ctx.days = [(d, w, frozenset(teams.get(d, ()))) for w in weeks for d in by_week[w]]
    if anchor > ctx.days[0][0]:
        raise TeamValueError(f"the tags' fetch day {anchor} is after the window's first day {ctx.days[0][0]}")

    # the shortlist: projected FPPG x his team's games in the window
    games = {}
    for d, _w, ts in ctx.days:
        for t in ts:
            games[str(t).upper()] = games.get(str(t).upper(), 0) + 1

    def screen(n):
        p = ctx.players[n]
        return p.fppg * games.get(p.team, 0)
    short = sorted(pool, key=lambda n: (-screen(n), n))[:shortlist]
    if not short:
        raise TeamValueError("no free agent with a projection: Team value has nothing to compare against")

    def tot(roster, second=None):
        """(points, by week) of a roster over the window; second: the roster from the window's second week on."""
        pts, _s, bw = mv.roster_totals(ctx, list(roster))
        if second is not None:
            _p, _s, bw2 = mv.roster_totals(ctx, list(second))
            bw = {w: (bw if w == weeks[0] else bw2).get(w, 0.0) for w in weeks}
            pts = sum(bw.values())
        return float(pts.mean()), {w: float(bw.get(w, 0.0).mean()) if hasattr(bw.get(w, 0.0), "mean")
                                   else float(bw.get(w, 0.0)) for w in weeks}

    def swap(roster, out, add):
        """The roster with `add` in `out`'s place, where `out` is on it (else unchanged)."""
        return None if roster is None else [x for x in roster if x != out] + ([add] if out in roster else [])

    values, bases = {}, {}
    for m, R in active.items():
        R2 = later.get(m)
        base, base_w = tot(R, R2)
        bases[m] = (base, base_w)
        out = {}
        for n in list(dict.fromkeys(list(R) + list(R2 or []))):
            best = None
            for f in short:
                v, vw = tot(swap(R, n, f), swap(R2, n, f))
                if best is None or v > best[0] or (v == best[0] and f < best[2]):
                    best = (v, vw, f)
            out[n] = {"pts": base - best[0], "by_week": {w: base_w[w] - best[1][w] for w in weeks},
                      "repl": best[2]}
        values[m] = out
    secs = round(time.perf_counter() - t0, 2)
    fa_values, fa_error, t1 = {}, None, time.perf_counter()
    extra = {}
    if ranges is not None and mode not in ("price", "reuse"):
        raise TeamValueError(f"Value to you by range needs mode 'price' or 'reuse', not {mode!r}")
    if fa:
        fa_n = [n for n in fa if n not in on]
        try:
            if ranges is None:
                fa_values = _fa_values(ctx, tot, active, bases, fa_n, weeks, later)
            elif mode == "price":
                mv.release_caches(ctx)              # the span changes ctx.days: day-indexed caches go
                res = span_price(ctx, active, fa_n, ranges, weeks, by_week, teams, later,
                                 **_worth_kw(owner, kind, ranges, weeks, by_week))
                fa_values, extra = res["horizon"], {
                    "fa_ranges": res["ranges"], "fa_stale": {"all": None, "managers": {}, "ranges": {}},
                    "fa_source": "priced", "fa_span": res["span"],
                    "fa_record": record(res, now=now, kind=kind, horizon=weeks, active=active, sims=sims,
                                        seed=seed, ranges=ranges, later=later)}
                if owner:
                    extra["worth"] = _worth_view(json.loads(json.dumps(extra["fa_record"])), list(active), owner, ranges)
            else:
                kw = dict(now=now, horizon=weeks, active=active, fa=fa_n, ranges=ranges, wk_dates=wk_dates, later=later)
                res, again, err = reuse(prior, prior_note, **kw), {}, None
                todo = sorted(res["stale"]["managers"])
                if reprice and todo:
                    try:
                        prior = reprice_changed(ctx, prior, {m: active[m] for m in todo}, fa_n, ranges, weeks,
                                                by_week, teams, now=now, kind=kind, sims=sims, seed=seed, later=later,
                                                owner=owner)
                        res = reuse(prior, prior_note, **kw)
                        again = {"fa_record": prior, "fa_repriced": todo}
                    except Exception as e:           # noqa: BLE001 -- his dash stays, and the run row says why
                        err = f"{', '.join(todo)}: {type(e).__name__}: {e}".splitlines()[0][:300]
                        res["stale"]["reprice_error"] = err
                fa_values, extra = res["horizon"], dict({
                    "fa_ranges": res["ranges"], "fa_stale": res["stale"], "fa_source": "reused",
                    "fa_span": res["span"], "fa_priced_at": res["priced_at"],
                    "fa_priced_by": res["priced_by"]}, **again)
                if owner:
                    extra["worth"] = _worth_view(None if prior is None else json.loads(json.dumps(prior)),
                                                 [m for m in active if m not in res["stale"]["managers"]], owner,
                                                 ranges, res["stale"]["all"])
        except Exception as e:                       # noqa: BLE001 -- "Value to you" is soft (5e)
            fa_error = f"{type(e).__name__}: {e}".splitlines()[0][:300]
            fa_values, extra = {}, {}
    mv.release_caches(ctx)
    return dict({"weeks": list(weeks), "kind": kind, "seconds": secs, "sims": sims, "values": values,
                 "leaving": leaving,
                 "fa_values": fa_values, "fa_error": fa_error,
                 "fa_seconds": round(time.perf_counter() - t1, 2)}, **extra)


def _worth_kw(owner: dict, kind, ranges: Sequence, horizon: Sequence[int], week_dates: dict) -> dict:
    """VTY2: span_price's worth arguments ({} without IL slots given): whose everyone is, and on a window
    Monday's night the ranges as they will be after the close."""
    from ..advice_v2 import MONDAY
    return {} if not owner else {"owner": owner, "after": after_close(ranges, horizon, week_dates) if kind == MONDAY else ()}


def _worth_view(rec: Optional[dict], managers: List[str], owner: dict, ranges: Sequence, why: Optional[str] = None) -> dict:
    """compute()'s "worth" off a record as read from its file (the nightly's own number takes the same road, so
    a later run prints the same string). why: the whole record is stale, named."""
    from . import worth
    if why is None and (rec is None or not rec.get("worth")):
        why = "the record holds free agents only"
    if why is not None:
        return {"ranges": {r.key: {} for r in ranges}, "noise": {}, "stale": {}, "owner": dict(owner), "error": why}
    return dict(worth.derive(rec, managers, owner, ranges), owner=dict(owner), error=None)


def _drops(R: Sequence[str], R2: Optional[Sequence[str]], spots: int) -> list:
    """Who a free agent can replace: a player on the roster in every week of the window (R2: its roster from the
    second week, when that differs), or no one (None) while every week has an open spot."""
    return [n for n in R if R2 is None or n in R2] + ([None] if len(R) < spots and (R2 is None or len(R2) < spots)
                                                      else [])


def _fa_values(ctx, tot, active: Dict[str, List[str]], bases: dict, fa: List[str], weeks, later=None) -> dict:
    """5e: each free agent's value to each roster (compute's docstring)."""
    from ..data_loader import LEAGUE_STRUCTURE
    spots = int(LEAGUE_STRUCTURE["starters"]) + int(LEAGUE_STRUCTURE["bench"])
    miss = [n for n in fa if n not in ctx.players]
    if miss:
        raise TeamValueError(f"no projection for the free agents {', '.join(miss)}: no Value to you")
    out = {}
    for m, R in active.items():
        base, base_w = bases[m]
        R2 = (later or {}).get(m)
        drops = _drops(R, R2, spots)
        vals = {}
        for f in fa:
            best = None
            for p in drops:
                mine = [x for x in R if x != p] + [f]
                v, vw = tot(mine) if R2 is None else tot(mine, [x for x in R2 if x != p] + [f])
                if best is None or v > best[0] or (v == best[0] and str(p) < str(best[2])):
                    best = (v, vw, p)
            vals[f] = {"pts": best[0] - base, "by_week": {w: best[1][w] - base_w[w] for w in weeks},
                       "drop": best[2]}
        out[m] = vals
    return out


# =============================================================================
# VTY1: Value to you by range, one span a night
# =============================================================================

def span_weeks(ranges: Sequence, horizon: Sequence[int]) -> List[int]:
    """The span: Advice's first week through the last week any range shows
    (every week between, so the context's days run unbroken from the window's
    first day, as Team value's do). RAISES on a range before the horizon (the
    ranges start at the join week, the horizon's first)."""
    hz = [int(w) for w in horizon]
    ws = hz + [int(w) for r in ranges for w in r.weeks]
    if not hz:
        raise TeamValueError("no horizon: Value to you has no window to price")
    if min(ws) < hz[0]:
        raise TeamValueError(f"a range starts at week {min(ws)}, before Advice's first week {hz[0]}")
    return list(range(hz[0], max(ws) + 1))


def _names(ctx, roster) -> tuple:
    """roster_totals' own spelling and order (canonical, sorted): the same day
    keys, so the same cached day totals and the same sums."""
    return tuple(sorted({c for c in (ctx.players.canonical(n) for n in roster) if c is not None}))


def _day_keys(ctx, names: tuple, second: Optional[tuple] = None) -> list:
    """Per ctx day, the (day index, playing) key roster_totals uses. second: the names from the context's second
    week on (B3: a pending move that joins a week later)."""
    w0 = ctx.days[0][1]
    return [(di, tuple(n for n in (names if second is None or w == w0 else second) if ctx.player(n).team in teams))
            for di, (_d, w, teams) in enumerate(ctx.days)]


def _sum(arrs, idx):
    """roster_totals' sum: zeros, then each day in order (bit for bit)."""
    import numpy as np
    out = None
    for i in idx:
        out = (np.zeros(arrs[i].shape) if out is None else out)
        out += arrs[i]
    return out


def span_price(ctx, active: Dict[str, List[str]], fa: List[str], ranges: Sequence, horizon: Sequence[int],
               week_dates: dict, teams_by_date: dict, later: Optional[Dict[str, List[str]]] = None, *,
               owner: Optional[Dict[str, str]] = None, after: Sequence = ()) -> dict:
    """Every (free agent, drop) pair over the span, each range's sum and its
    own best drop (the module docstring). {"span": [w], "horizon": {manager:
    {name: {"pts", "by_week", "drop"}}} (Advice's two weeks, today's shape),
    "ranges": {key: {manager: {name: {"pts", "drop"}}}}, "by_week": {manager:
    {name: {drop or "": [pts per span week]}}}, "days": {key: [first, last,
    n]}, "seconds"}. week_dates / teams_by_date: Team value's own
    (marginal_value._week_dates of config SCHEDULE.json, _teams_by_date).
    Mutates ctx.days/ctx.weeks to the span (the caller released the day
    caches).

    VTY2: with owner ({player: manager} of everyone rostered in these weeks, IL
    slots included) also "worth" (hub_v2/worth.py): the pieces of every rostered
    player's value to each manager, from the same pairs and the same draws.
    after: the ranges as they will stand after Monday's close (after_close). The
    free agents' numbers are the same with or without it, to the bit."""
    from .. import marginal_value as mv
    from ..data_loader import LEAGUE_STRUCTURE
    t0 = time.perf_counter()
    spots = int(LEAGUE_STRUCTURE["starters"]) + int(LEAGUE_STRUCTURE["bench"])
    miss = [n for n in fa if n not in ctx.players]
    if miss:
        raise TeamValueError(f"no projection for the free agents {', '.join(miss)}: no Value to you")
    span = span_weeks(ranges, horizon)
    wk = {int(w): list(v) for w, v in week_dates.items()}    # Team value's own (config SCHEDULE.json)
    gone = [w for w in span if w not in wk]
    if gone:
        raise TeamValueError(f"the span's weeks {gone} are not in the schedule")
    first_day = ctx.days[0][0]
    # the span's days, in week then day order, as Team value's window builds them (compute)
    ctx.days = [(d, w, frozenset(teams_by_date.get(d, ()))) for w in span for d in wk[w]]
    ctx.weeks = list(span)
    if ctx.days[0][0] != first_day:
        raise TeamValueError(f"the span starts {ctx.days[0][0]}, not the window's first day {first_day}")
    ctx._missed.clear()                              # tag chains read ctx.days: rebuilt over the span
    ctx._avail.clear()
    pos = {d: i for i, (d, _w, _t) in enumerate(ctx.days)}
    hz_days = [d for w in horizon for d in wk[int(w)]]
    sets = {HORIZON: [pos[d] for d in hz_days]}
    for r in ranges:
        bad = [d for d in r.days if d not in pos]
        if bad:
            raise TeamValueError(f"the range {r.key} has days outside the span: {bad[:3]}")
        sets[r.key] = [pos[d] for d in r.days]
    widx = {w: [i for i, (_d, ww, _t) in enumerate(ctx.days) if ww == w] for w in span}
    W = None
    if owner is not None:                            # VTY2
        from .worth import Pricer
        wsets = {r.key: sets[r.key] for r in ranges}
        wsets.update({r.key + "+": [pos[d] for d in r.days] for r in after if all(d in pos for d in r.days)
                      and [pos[d] for d in r.days] != sets.get(r.key)})
        W = Pricer(ctx, wsets, fa, list(owner))

    def arrays(keys):
        return [mv._day_totals(ctx, di, pl)[0] for di, pl in keys]

    out_r = {k: {} for k in sets}
    out_w = {}
    for m, R in active.items():
        R2 = (later or {}).get(m)

        def names_without(p, add=()):
            """R (and the second week's) with add in p's place, in the weeks p is on it."""
            put = lambda S: [x for x in S if x != p] + (list(add) if p is None or p in S else [])
            return _names(ctx, put(R)), None if R2 is None else _names(ctx, put(R2))
        w0 = ctx.days[0][1]
        base = arrays(_day_keys(ctx, _names(ctx, R), None if R2 is None else _names(ctx, R2)))
        b_set = {k: float(_sum(base, ix).mean()) for k, ix in sets.items()}
        b_wk = {w: float(_sum(base, ix).mean()) for w, ix in widx.items()}
        drops = _drops(R, R2, spots)
        rest_keys = {p: _day_keys(ctx, *names_without(p)) for p in drops}
        rest_arr = {p: arrays(k) for p, k in rest_keys.items()}      # cached: shared by every free agent
        res_r = {k: {} for k in sets}
        res_w = {}

        def pair(p, f):
            """(the day arrays of the roster with f in p's place, the day keys that are his alone)."""
            team = ctx.player(ctx.players.canonical(f)).team
            names, names2 = names_without(p, [f])
            arrs, added = [], []
            for di, pl_rest in rest_keys[p]:
                if team not in ctx.days[di][2]:
                    arrs.append(rest_arr[p][di])
                else:
                    on = names if names2 is None or ctx.days[di][1] == w0 else names2
                    key = tuple(n for n in on if ctx.player(n).team in ctx.days[di][2])
                    arrs.append(mv._day_totals(ctx, di, key)[0])
                    if key != pl_rest:
                        added.append((di, key))
            return arrs, added
        if W is not None:
            own = list(dict.fromkeys(list(R) + list(R2 or [])))
            part = [n for n in own if n not in drops]            # on the roster in some of the weeks only
            for p in part:
                rest_keys[p] = _day_keys(ctx, *names_without(p))
                rest_arr[p] = arrays(rest_keys[p])
            W.new(m)
            W.add(None, None, base)
            for p, a in rest_arr.items():
                if p is not None:
                    W.add(p, None, a)
            if None in rest_arr:
                W.rest_open()
            others = [n for n in W.rostered if n not in set(own)]
            for p, x in [(p, x) for x in others for p in drops] + [(p, f) for f in fa for p in part]:
                arrs, added = pair(p, x)
                W.add(p, x, arrs)
                for key in added:
                    ctx._day.pop(key, None)
        for f in fa:
            best = {k: None for k in sets}
            wrow = {}
            for p in drops:
                arrs, added = pair(p, f)
                if W is not None:
                    W.add(p, f, arrs)
                for k, ix in sets.items():
                    v = float(_sum(arrs, ix).mean())
                    b = best[k]
                    if b is None or v > b[0] or (v == b[0] and str(p) < str(b[1])):
                        best[k] = (v, p)
                wrow["" if p is None else p] = [round(float(_sum(arrs, widx[w]).mean()) - b_wk[w], WEEK_DP)
                                                for w in span]
                for key in added:                    # this free agent's days: never asked for again
                    ctx._day.pop(key, None)
            for k in sets:
                v, p = best[k]
                res_r[k][f] = {"pts": v - b_set[k], "drop": p}
            res_w[f] = wrow
        for k in sets:
            out_r[k][m] = res_r[k]
        out_w[m] = res_w
        if W is not None:
            W.done(m, drops, own, {k: {f: x["drop"] for f, x in res_r[k].items()} for k in sets if k != HORIZON})
        ctx._fill.clear()                            # fills are keyed by who plays: no manager shares them
    hz = {}
    for m, d in out_r[HORIZON].items():
        hz[m] = {f: {"pts": x["pts"], "drop": x["drop"],
                     "by_week": {int(w): out_w[m][f]["" if x["drop"] is None else x["drop"]][span.index(int(w))]
                                 for w in horizon}}
                 for f, x in d.items()}
    return dict({"span": span, "horizon": hz, "ranges": {k: v for k, v in out_r.items() if k != HORIZON},
                 "by_week": out_w, "days": {k: _days_sig([ctx.days[i][0] for i in ix]) for k, ix in sets.items()},
                 "seconds": round(time.perf_counter() - t0, 2)}, **({} if W is None else {"worth": W.pack(owner)}))


def after_close(ranges: Sequence, horizon: Sequence[int], wk: dict) -> list:
    """VTY2: Market's ranges as they will be once this Monday's window closes and the join week moves on
    (hub_v2.ranges, from the horizon's second week): the night prices them too, so an evening's build
    has its number for every rostered player. [] when no week follows."""
    from . import ranges as rg
    wk = {int(w): list(v) for w, v in wk.items()}
    if len(horizon) < 2 or int(horizon[1]) not in wk:
        return []
    keys = {r.key for r in ranges}
    return [r for r in rg.ranges(wk[int(horizon[1])][0], int(horizon[1]), wk) if r.key in keys]


def _days_sig(ds) -> list:
    """[first, last, n] of a range's days (ISO), the record's check."""
    return [ds[0].isoformat(), ds[-1].isoformat(), len(ds)] if ds else [None, None, 0]


def _sig(R: Sequence[str], R2: Optional[Sequence[str]]) -> list:
    """The roster a manager was priced on, as the record holds it: sorted; a second week's own roster after it."""
    return sorted(R) + (["> " + n for n in sorted(R2)] if R2 is not None else [])


def record(res: dict, *, now: datetime, kind, horizon, active: Dict[str, List[str]], sims: int, seed: int,
           ranges: Sequence = (), later: Optional[Dict[str, List[str]]] = None) -> dict:
    """The nightly's record (output/fa_value_ranges.json): what reuse() needs
    to show tonight's numbers all day. Each range's values exactly (json
    round-trips a float) with its drop. By-week values (WEEK_DP) only in a
    record priced BEFORE Monday's close (kind "monday", the 12:01 AM window
    night): the close moves the join week a week on, and the relative ranges
    (and Advice's two weeks) are then re-derived from them, so only the weeks
    those ranges can reach are kept (the week after the horizon's first
    through the later of three weeks on and the Rest of season's last). Any
    other night the join week stays put until the next nightly."""
    from ..advice_v2 import MONDAY

    def rng(d):
        return {m: {f: [x["pts"], x["drop"]] for f, x in sorted(xs.items())} for m, xs in d.items()}
    bw = None
    if kind == MONDAY:
        h0 = int(horizon[0])
        ros = [int(w) for r in ranges if r.key == "ros" for w in r.weeks]
        keep = [w for w in res["span"] if h0 + 1 <= w <= max([h0 + 3] + ros)]
        col = {w: i for i, w in enumerate(res["span"])}
        bw = {"weeks": keep,
              "values": {m: {f: {p: [ws[col[w]] for w in keep] for p, ws in rows.items()} for f, rows in d.items()}
                         for m, d in res["by_week"].items()}}
    return {"schema": RANGES_SCHEMA, "league_day": now.date().isoformat(), "priced_at": now.isoformat(),
            "kind": kind, "horizon": [int(w) for w in horizon], "span": list(res["span"]), "sims": int(sims),
            "seed": int(seed), "rosters": {m: _sig(v, (later or {}).get(m)) for m, v in active.items()},
            "days": res["days"],
            "ranges": dict({HORIZON: rng(res["horizon"])}, **{k: rng(v) for k, v in res["ranges"].items()}),
            "by_week": bw, "worth": res.get("worth")}


def reprice_changed(ctx, rec: dict, active: Dict[str, List[str]], fa: List[str], ranges: Sequence, horizon,
                    week_dates: dict, teams_by_date: dict, *, now: datetime, kind, sims: int, seed: int,
                    later: Optional[Dict[str, List[str]]] = None, owner: Optional[Dict[str, str]] = None) -> dict:
    """WR1: `rec` with each of these managers priced again, alone: "repriced" {manager: his own
    record}. Nothing else in `rec` changes. The same span, draws and free agents as span_price's
    nightly pricing, on his roster as it is now."""
    from .. import marginal_value as mv
    out = dict(rec, repriced=dict(rec.get("repriced") or {}))
    mv.release_caches(ctx)                           # the span changes ctx.days, as in compute
    res = span_price(ctx, active, fa, ranges, horizon, week_dates, teams_by_date, later,
                     **_worth_kw(owner, kind, ranges, horizon, week_dates))
    for m, R in active.items():
        one = dict(res, horizon={m: res["horizon"][m]}, by_week={m: res["by_week"][m]},
                   ranges={k: {m: v[m]} for k, v in res["ranges"].items()})
        if "worth" in res:                           # VTY2: his own pieces
            one["worth"] = dict(res["worth"], g={m: res["worth"]["g"][m]}, r={m: res["worth"]["r"][m]})
        out["repriced"][m] = record(one, now=now, kind=kind, horizon=horizon, active={m: R}, sims=sims, seed=seed,
                                    ranges=ranges, later=later)
    return out


def write_ranges(base, rec: dict) -> Path:
    """A run writes the record (after the hub is written): LF, compact."""
    p = Path(base) / RANGES_RELPATH
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(rec, separators=(",", ":"), ensure_ascii=False) + "\n")
    return p


def read_ranges(base) -> tuple:
    """(record, None) or (None, why): the file's absence or a wrong shape is
    named, never raised (Value to you is soft) and never silently used."""
    p = Path(base) / RANGES_RELPATH
    if not p.exists():
        return None, f"{RANGES_RELPATH.as_posix()} is missing (the nightly writes it)"
    try:
        rec = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, f"{RANGES_RELPATH.as_posix()} can't be read ({type(e).__name__})"
    if not isinstance(rec, dict) or rec.get("schema") != RANGES_SCHEMA:
        return None, f"{RANGES_RELPATH.as_posix()} is schema {rec.get('schema') if isinstance(rec, dict) else None!r}, " \
                     f"not {RANGES_SCHEMA}"
    for k in ("league_day", "priced_at", "horizon", "span", "rosters", "days", "ranges", "by_week"):
        if k not in rec:
            return None, f"{RANGES_RELPATH.as_posix()} has no {k!r}"
    return rec, None


def _best(rows: dict, idx: List[int]) -> tuple:
    """(points, drop) from by-week values: the sum over idx, its own best drop
    (ties by name, as span_price's; "" is the open spot)."""
    best = None
    for p, ws in rows.items():
        v = sum(ws[i] for i in idx)
        key = "None" if p == "" else p
        if best is None or v > best[0] or (v == best[0] and key < best[2]):
            best = (v, None if p == "" else p, key)
    return best[0], best[1]


def reuse(rec: Optional[dict], note: Optional[str], *, now: datetime, horizon, active: Dict[str, List[str]],
          fa: List[str], ranges: Sequence, wk_dates: dict, later: Optional[Dict[str, List[str]]] = None) -> dict:
    """_reuse_one, with each manager priced again since the nightly (WR1: rec["repriced"]) read from
    his own record and the rest from the night's. "priced_by" {manager: his own time}."""
    kw = dict(now=now, horizon=horizon, fa=fa, ranges=ranges, wk_dates=wk_dates, later=later)
    own = {m: r for m, r in ((rec or {}).get("repriced") or {}).items()
           if m in active and r["league_day"] == rec["league_day"]}
    out = _reuse_one(rec, note, active={m: v for m, v in active.items() if m not in own}, **kw)
    out["priced_by"] = {}
    if out["stale"]["all"]:
        return out
    if len(own) == len(active):                      # nobody reads the night's record: its ranges can't be stale
        out["stale"]["ranges"] = {}
        out["stale"].pop("horizon", None)
    for m, r in own.items():
        got = _reuse_one(r, None, active={m: active[m]}, **kw)
        out["priced_by"][m] = r["priced_at"]
        out["stale"]["managers"].update(got["stale"]["managers"])
        if got["stale"]["ranges"] or got["stale"].get("horizon"):       # his weeks moved: his alone, a dash
            out["stale"]["managers"].setdefault(
                m, f"his weeks moved since he was priced ({str(r['priced_at'])[:16]}): the next run reprices him")
        out["horizon"].update(got["horizon"])
        for k, by in got["ranges"].items():
            out["ranges"].setdefault(k, {}).update(by)
    return out


def _reuse_one(rec: Optional[dict], note: Optional[str], *, now: datetime, horizon, active: Dict[str, List[str]],
               fa: List[str], ranges: Sequence, wk_dates: dict,
               later: Optional[Dict[str, List[str]]] = None) -> dict:
    """Tonight's numbers on a build that doesn't price (the module docstring's
    rule). {"horizon": {manager: {name: {"pts", "by_week", "drop"}}},
    "ranges": {key: {manager: {name: {"pts", "drop"}}}}, "stale": {"all",
    "managers", "ranges"}, "span", "priced_at"}. A value it can't stand
    behind is left out (the page's dash) and the reason is in "stale"."""
    empty = {"horizon": {}, "ranges": {r.key: {} for r in ranges},
             "stale": {"all": None, "managers": {}, "ranges": {}}, "span": [], "priced_at": None}
    if rec is None:
        empty["stale"]["all"] = note or "no record of tonight's pricing"
        return empty
    today = now.date().isoformat()
    empty["priced_at"] = rec.get("priced_at")
    if rec["league_day"] != today:
        empty["stale"]["all"] = (f"last priced for {rec['league_day']}, not today ({today}): the nightly "
                                 "prices Value to you")
        return empty
    wk = {int(w): list(v) for w, v in wk_dates.items()}
    bw = rec.get("by_week") or {}
    col = {int(w): i for i, w in enumerate(bw.get("weeks") or [])}
    want = {HORIZON: ([int(w) for w in horizon], [d for w in horizon for d in wk[int(w)]])}
    for r in ranges:
        want[r.key] = (list(r.weeks), list(r.days))
    stale_m, stale_r = {}, {}
    when = f"the nightly priced it ({str(rec.get('priced_at'))[:16]})"
    for m, R in active.items():
        if _sig(R, (later or {}).get(m)) != list(rec["rosters"].get(m) or []):
            stale_m[m] = f"his roster changed since {when}: the next nightly reprices it"
    out = {k: {} for k in want}
    for k, (weeks, days) in want.items():
        same = rec["ranges"].get(k) is not None and rec["days"].get(k) == _days_sig(days)
        derive = (not same and bool(col) and all(w in col for w in weeks)
                  and days == [d for w in weeks for d in wk[w]])          # whole weeks: derivable by week
        if not same and not derive:
            stale_r[k] = f"its weeks moved since {when}: the next nightly prices them"
            continue
        for m in active:
            if m in stale_m:
                continue
            got = {}
            for f in fa:
                if same:
                    x = (rec["ranges"][k].get(m) or {}).get(f)
                    if x is not None:
                        got[f] = {"pts": float(x[0]), "drop": x[1]}
                else:
                    rows = (bw["values"].get(m) or {}).get(f)
                    if rows:
                        pts, drop = _best(rows, [col[w] for w in weeks])
                        got[f] = {"pts": float(pts), "drop": drop}
            out[k][m] = got
    hz = {}
    for m, d in out[HORIZON].items():
        hz[m] = {}
        for f, x in d.items():
            rows = ((bw.get("values") or {}).get(m) or {}).get(f) or {}
            ws = rows.get("" if x["drop"] is None else x["drop"])
            hz[m][f] = dict(x, by_week={int(w): ws[col[int(w)]] for w in horizon if ws and int(w) in col})
    return {"horizon": hz, "ranges": {k: v for k, v in out.items() if k != HORIZON},
            "stale": {"all": None, "managers": stale_m, "ranges": {k: v for k, v in stale_r.items() if k != HORIZON},
                      **({"horizon": stale_r[HORIZON]} if HORIZON in stale_r else {})},
            "span": [int(w) for w in rec["span"]], "priced_at": rec.get("priced_at")}


def title_prices(base, managers, weeks: List[int]) -> tuple:
    """({manager: title-odds points per point}, phase, note): one price per
    manager, the mean of the window's weekly prices of the phase's top prize
    (injured_drop.point_value_parts / its weight, x 100). ({}, phase, why)
    when the stakes file cannot be used (the bootstrap). A negative price
    RAISES: Title delta must carry Team value's sign."""
    from .. import drop_inputs as di, injured_drop
    from ..data_loader import CURRENT_SEASON, regular_season_weeks_for
    from ..simulator_playoff_odds import bracket_weeks
    last_reg = int(regular_season_weeks_for(CURRENT_SEASON))
    phase = "title" if weeks and int(weeks[0]) <= last_reg else "champion"
    blob, note = di.read_stakes(base)
    if blob is None:
        return {}, phase, note
    cfg = injured_drop.from_rules()
    weight = cfg.rs_weight if phase == "title" else cfg.playoff_weight
    if not weight:
        raise TeamValueError(f"injured_drop's {phase} weight is 0: no title-odds price")
    out = {}
    for m in managers:
        ts = di.team_stakes(blob, m, int(weeks[0]), last_regular=last_reg, bracket=bracket_weeks(),
                            path=str(di.stakes_path(base)))
        ps = []
        for w in weeks:
            ws = ts.weeks.get(int(w))
            if ws is None:
                raise TeamValueError(f"the stakes file has no week {w} for {m}")
            rs, po = injured_drop.point_value_parts(ws, cfg)
            ps.append((rs if phase == "title" else po) / weight)
        p = 100.0 * sum(ps) / len(ps)
        if p < 0:
            raise TeamValueError(f"{m}'s price of a point is negative ({p:.6f}): Title delta would "
                                 "contradict Team value")
        out[m] = p
    return out, phase, None


def week_prices(base, managers) -> tuple:
    """VTY2: ({manager: {week: (race, title-odds points per point)}}, note): each week's own price of a point in
    its own race, as title_prices reads one -- the League Champion through the regular season ("title"), the
    Playoff Champion in the bracket's weeks ("champion"). The Cup's weeks have none (its prize is a keeper).
    ({}, why) when the stakes file can't be used."""
    from .. import drop_inputs as di, injured_drop
    from ..data_loader import CURRENT_SEASON, regular_season_weeks_for
    from ..simulator_playoff_odds import bracket_weeks
    last_reg = int(regular_season_weeks_for(CURRENT_SEASON))
    blob, note = di.read_stakes(base)
    if blob is None:
        return {}, note
    cfg = injured_drop.from_rules()
    if not cfg.rs_weight or not cfg.playoff_weight:
        raise TeamValueError("an injured_drop weight is 0: no title-odds price")
    out = {}
    for m in managers:
        ts = di.team_stakes(blob, m, int(blob["week"]), last_regular=last_reg, bracket=bracket_weeks(),
                            path=str(di.stakes_path(base)))
        out[m] = {}
        for w, ws in ts.weeks.items():
            rs, po = injured_drop.point_value_parts(ws, cfg)
            race, p = ("title", rs / cfg.rs_weight) if int(w) <= last_reg else ("champion", po / cfg.playoff_weight)
            if p < 0:
                raise TeamValueError(f"{m}'s price of a point in week {w} is negative ({p:.6f})")
            out[m][int(w)] = (race, 100.0 * p)
    return out, None
