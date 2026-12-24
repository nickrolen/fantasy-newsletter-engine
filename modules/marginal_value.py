"""
marginal_value.py -- C1, the valuation primitive.

    marginal_value(ctx, manager, adds, drops) -> MVResult

Expected fantasy points a roster change adds over a named window, for one
manager. Every advice surface is a caller:

    waivers (C2)    +free agent  -drop          on my roster
    trades  (C3)    -mine +theirs, both sides    on both rosters
    keepers (C4)    my roster with and without a player
    schedule luck   (C6)

WHY ROSTER-RELATIVE
-------------------
Lineups are daily and capped at ten. A player's value to a roster is the
points he adds to its OPTIMAL DAILY FILLS: nothing on a night the roster
already fields ten better players, his full projection on a night it has a
hole he fits. Measured on full rosters, the same free agent's rank moves a
median of 16 places across the four managers (handoff 7.2).

THE ESTIMATOR
-------------
For each simulation s and each day d in the window:
  1. availability -- every player is drawn available or not (sampler below);
  2. fill -- lineup_fill.exact_fill on the available players whose NBA team
     plays on d. Exact, because MV is a DIFFERENCE of two fills and a fill
     error lands in it whole;
  3. score -- the starters' EXPECTED FPPG. Game-score noise is not sampled:
     start/sit is decided before tip-off and the noise is independent of it,
     so sampling it adds variance and no information.
MV is the mean over s of total(changed) - total(current).

COMMON RANDOM NUMBERS, KEYED
----------------------------
A player's availability in simulation s is a pure function of the seed, the
player and s (modules/crn.py): no shared stream, so adding or dropping one
player cannot shift anyone else's draws, and the same question twice gives
exactly the same answer.

AVAILABILITY -- one model, the simulators'
-------------------------------------------
  1. INJURY_OVERRIDES out_weeks, or out_from (on and after a date within its
     week): unavailable.
  2. return_date in a return week: unavailable before it.
  3. a live Q/D/O tag: modules/absence.py (A2). One draw of k games missed
     per simulation, keyed by (seed, player, anchor) -- the anchor is the
     window's first day, the week the tags were fetched for -- and his
     first k team games from the anchor are out. Blocks, not coin flips.
     An override entry touching that week suppresses the tag.
     TA1 (12-07): with the line's chain (MVContext.tag_chain) each tag
     starts at the anchor the live line gave it instead, and the games the
     logs resolved before the chain's as_of condition it -- the same blocks
     simulator_betting.tag_blocks draws for the line and the season pass.
     A partial return without a date (return_games of total_week_games) is
     pro-rated per game, keyed ("avail", player, date), as the simulator does.
  4. an OFS tag: out for season, applied as projected GP 0 so the hazard
     below charges every remaining game (absence.effective_projected_gp).
  5. every other game: the baseline hazard, absence.BaselineBlocks -- his
     season of untagged absences, in blocks, at (82 - his PRE-SEASON
     projected GP) / 82 a game, keyed (seed, "baseline", season, player). Not
     on a game the tag covers, and not in a week an override governs. The
     durability comes from the context's DurabilityPrior, the same pre-season
     snapshot the week engine reads -- NOT from the live PLAYERLIST, whose GP
     column changes meaning in season
     (claude/HANDOFF_DURABILITY_PRIOR_2026-10-22.md). For one seed and n the
     two engines return identical availability
     (tests/test_baseline_hazard.py).
`availability()` is steps 1 and 2; `tag_missed()` is step 3; `_draws`
combines all four.
  AS THE LINE (B11, 12-23; build_context(as_line=True), Team value and Value to
  you): also his rest entry (decided "rest": a b2b's second nights, or 1 in N)
  and his return ramp's back-to-back chance, on the games no tag, report or
  injury entry decides, with the line's own draws (simulator_betting.
  entry_available's order: a rest night, then the baseline); and on a game his
  minutes limit or ramp covers his FPPG is scaled by its factor
  (PlayerProjection.minutes_factors, projections.game_fp_params' rule). Off
  (Advice's first screen: RR1's decision 9): none of these is read.

SPEED
-----
Per day, each simulation's available set is encoded as a bitmask (numpy,
vectorised over simulations); only DISTINCT masks are filled, and the fill's
answer (does this lineup seat one more player of these positions?) is asked of
exact_fill once and remembered (_seat). Per-day results are cached by the tuple of
roster players with a game that day, so a counterfactual only pays for the
days on which an added or dropped player's team plays.

NO FIXED PATHS
--------------
Nothing here opens a file. build_context() takes projections, rosters,
schedules and statuses as arguments (RETRO_SIM_REQUIREMENTS R2).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Iterable, Optional, Sequence

import numpy as np

from .data_loader import (PlayerIndex, CURRENT_SEASON, MARGINAL_VALUE_SIMS,
                          MARGINAL_VALUE_SHORTLIST_SIMS, stage_weeks)
from .lineup_fill import NUM_SEATS, exact_fill
from . import absence, crn

DEFAULT_SIMS = MARGINAL_VALUE_SIMS   # config simulations.marginal_value_sims (was 400)
SHORTLIST_SIMS = MARGINAL_VALUE_SHORTLIST_SIMS   # config simulations.marginal_value_shortlist_sims (was 40)

# Show the Cup-seeding column for a manager once his regular-season finish is
# this settled: one finishing place holds at least this probability in the
# title-odds simulation. A condition, not a week number -- it is right in a
# year somebody clinches by week 8 and in one that goes to the last night.
CUP_COLUMN_SETTLED = 0.90


# =============================================================================
# Windows
# =============================================================================

WINDOWS = ("this_week", "regular_season", "cup_seeding")


def window_weeks(window: str, current_week: int, season: str = None) -> list[int]:
    """Fantasy weeks a window covers, after `current_week` (just completed).

    this_week       the next matchup
    regular_season  through the last regular-season week -> record, $180,
                    next year's draft order
    cup_seeding     through the last week before the Cup -> total points,
                    Cup seeding, the sixth keeper
    Bounds come from league_config's season structure, never a literal.
    """
    season = season or CURRENT_SEASON
    nxt = current_week + 1
    if window == "this_week":
        return [nxt]
    if window == "regular_season":
        span = stage_weeks(season, "regular_season")
        last = span[1] if span else 0
    elif window == "cup_seeding":
        cup = stage_weeks(season, "cup")
        last = (cup[0] - 1) if cup else 0
    else:
        raise ValueError(f"unknown window {window!r}; one of {WINDOWS}")
    return list(range(nxt, last + 1))


def title_eliminated(records: dict, remaining_pairs: list, manager: str) -> bool:
    """Exact: can `manager` no longer finish first?

    records is {manager: Record}; remaining_pairs is every regular-season
    game left, [(a, b)] -- the season pass's SeasonPass.remaining_pairs. The
    decision is season_sim.regular_season_exact's, the one clinch rule
    (HANDOFF_ONE_CLINCH_RULE, 10-28): a max-flow over the actual pairings,
    so rivals who play each other cannot all win. A reachable tie counts as
    alive -- the tiebreaker could still go his way. A T is half a win.

    It used to take a COUNT of games left and compare against the leader
    only, which called a manager alive when the rivals ahead of him played
    each other. A count cannot carry who plays whom, so the argument changed.
    """
    from .season_sim import regular_season_exact
    return regular_season_exact(records, list(remaining_pairs))[manager]["title"] == "eliminated"


def cup_column_live(
    finish_distribution: dict,
    managers: Iterable[str],
    records: Optional[dict] = None,
    remaining_pairs: Optional[list] = None,
) -> bool:
    """Should a trade involving `managers` show the Cup-seeding column?

    Fires at BOTH ends of the regular-season race, for either manager:

      settled   one finishing place holds >= CUP_COLUMN_SETTLED in the
                title-odds simulation -- the runaway leader, or a team locked
                into last;
      out       exactly eliminated from first place (title_eliminated). No
                title path left: he is playing for Cup seeding and the sixth
                keeper. In a four-team league this is the commoner case and
                it comes earlier.

    COUPLING: "settled" reads simulator_title_odds' finish distribution,
    which since 10-21 comes from the betting lines' keyed week engine
    (legal lineups, the NBA schedule, tags) over the remaining weeks. "out"
    uses standings only.

    finish_distribution may be probabilities or percentages.
    """
    for m in managers:
        dist = (finish_distribution or {}).get(m) or {}
        vals = [float(v) for v in dist.values()]
        if vals:
            scale = 100.0 if sum(vals) > 1.5 else 1.0
            if max(vals) / scale >= CUP_COLUMN_SETTLED:
                return True
        if records and remaining_pairs is not None and m in records:
            if title_eliminated(records, remaining_pairs, m):
                return True
    return False


# =============================================================================
# Context
# =============================================================================

@dataclass(frozen=True)
class MVPlayer:
    name: str
    team: str
    positions: frozenset
    fppg: float
    projected_gp: Optional[float]       # remaining-games GP; None if unprojected
    out_weeks: frozenset = frozenset()
    return_week: Optional[int] = None
    return_date: Optional[date] = None
    status: str = "HEALTHY"
    projected: bool = True              # False: not in PLAYERLIST
    out_from: Optional[date] = None     # INJURY_OVERRIDES out_from (A2)
    return_games: Optional[int] = None  # INJURY_OVERRIDES partial return, no date
    total_week_games: Optional[int] = None
    projected_fppg: Optional[float] = None  # Yahoo's projected FPPG (PLAYERLIST, refreshed each fetch), no blend with actuals
    # B11 (as_line only): {date: factor} of his minutes limit and return ramp; {date: extra chance he sits} of the ramp
    factors: Optional[dict] = None
    ramp_nights: Optional[dict] = None

    def fppg_on(self, d: date) -> float:
        k = self.factors.get(d) if self.factors else None
        return self.fppg if k is None else self.fppg * k


@dataclass
class MVContext:
    players: PlayerIndex                # name -> MVPlayer
    rosters: dict                       # manager -> [names]
    window: str
    weeks: list
    days: list                          # [(date, week, frozenset(teams))]
    sims: int
    seed: int
    unprojected: list = field(default_factory=list)
    season: str = None
    durability_prior: object = None                  # data_loader.DurabilityPrior
    team_dates: dict = field(default_factory=dict)   # team -> season game dates
    week_dates: dict = field(default_factory=dict)   # every schedule week -> its dates
    # The date the tags were fetched (advice v2's chat moves). None: the
    # window's first day, the default for every caller before V2. When it is
    # earlier than the window, a tag's games are his team's first games from
    # THIS date (the full NBA schedule, not the window), exactly as
    # simulator_betting.tag_blocks counts them with tag_anchor -- so a Tuesday
    # O tag spends its games this week and a window starting next Monday sees
    # only what is left. The baseline's rate is taken from it too
    # (simulator_betting.hazard_anchor).
    tag_anchor: Optional[date] = None
    # S3 (IA1's verdicts on the advice screen): absence.decided_index of the
    # NBA report's verdicts (rostered AND free agents) and Nick's live plays
    # entries, or None. A player with either has his games decided by
    # absence.plan_games, the one function the lines price with (tag_missed);
    # everyone else exactly as before.
    decided: Optional[tuple] = None
    # TA1 (HANDOFF_TA1_TAG_ANCHORS_2026-12-07; AB1 s.1.6): the live line's ONE chain per
    # tag, simulator_betting.TagChain, or None (everything exactly as before). With it,
    # a chain tag's games start at HIS anchor in tag_chain.anchors -- where the week's
    # live line anchored it (title_odds_run.line_anchors), not the fetch date -- the
    # games the logs resolved before tag_chain.as_of condition the chain
    # (tag_chain.observed), and the tag week is tag_chain.week_info: exactly the
    # blocks simulator_betting.tag_blocks draws with a chain (the line's, the season
    # pass's). Every chain-tagged player must have an anchor there (_chain_games
    # RAISES): advice_v2.with_fetch_anchors gives the ones the line never priced (a
    # free agent, a pending claim) the fetch date. baseline_anchor: required with a
    # chain -- the baseline hazard's rate anchor, simulator_betting.hazard_anchor of
    # the same world; the baseline then starts at tag_chain.as_of, as
    # simulate_week_matrix's does with a chain (chain_start_for).
    tag_chain: Optional[object] = None
    baseline_anchor: Optional[date] = None
    rest: Optional[object] = None                    # B11: absence.rest_index of the live rest entries (as_line only)
    _rest: dict = field(default_factory=dict, repr=False)
    _chain_idx: tuple = field(default=None, repr=False)
    _baseline: dict = field(default_factory=dict, repr=False)
    _avail: dict = field(default_factory=dict, repr=False)
    _fill: dict = field(default_factory=dict, repr=False)      # unused since EN1 (_SEATED); hub_v2/team_value clears it
    _day: dict = field(default_factory=dict, repr=False)
    _totals: dict = field(default_factory=dict, repr=False)
    _plain: dict = field(default_factory=dict, repr=False)
    _missed: dict = field(default_factory=dict, repr=False)

    def player(self, canonical_name: str):
        """Plain-dict lookup for a name already resolved (canonical).

        The inner loops below ran every lookup through PlayerIndex, about
        23 million resolutions for one premise check; names are resolved
        once in roster_totals instead.
        """
        if not self._plain:
            self._plain.update(dict.items(self.players))
        return self._plain[canonical_name]


def _week_dates(schedule_weeks: Sequence[dict]) -> dict:
    out = {}
    for w in schedule_weeks:
        d0 = date.fromisoformat(str(w["start_date"])[:10])
        d1 = date.fromisoformat(str(w["end_date"])[:10])
        out[int(w["week"])] = [d0 + timedelta(days=k) for k in range((d1 - d0).days + 1)]
    return out


def _teams_by_date(nba_schedule: dict) -> dict:
    out: dict = {}
    for g in (nba_schedule or {}).get("games", []):
        h, a = g.get("home"), g.get("away")
        if not h or not a:
            continue
        try:
            d = datetime.fromisoformat(str(g.get("date", "")).replace("Z", "+00:00")).date()
        except ValueError:
            continue
        out.setdefault(d, set()).update((h, a))
    return out


def mv_player(name: str, p, status: str = "HEALTHY", as_line: bool = False) -> MVPlayer:
    """The context's player for projections.PlayerProjection `p`: the one
    constructor (build_context and add_players). as_line (B11): with his
    minutes factors and his return ramp's back-to-back chances."""
    ramp = getattr(p, "ramp", None) if as_line else None
    fppg = p.effective_fppg if (p.effective_fppg or 0) > 0 else p.projected_fppg
    return MVPlayer(
        name=name, team=str(p.nba_team).upper(),
        positions=frozenset(p.positions or []), fppg=float(fppg or 0.0),
        projected_gp=float(p.projected_gp or 0.0), out_weeks=frozenset(p.out_weeks or []),
        return_week=p.return_week,
        return_date=absence.parse_return_date(p.return_date, name),
        status=str(status or "HEALTHY").upper(),
        out_from=absence.parse_out_from(getattr(p, "out_from", None)),
        return_games=getattr(p, "return_games", None),
        total_week_games=getattr(p, "total_week_games", None),
        projected_fppg=None if p.projected_fppg is None else float(p.projected_fppg),
        factors=(dict(getattr(p, "minutes_factors", None) or {}) or None) if as_line else None,
        ramp_nights=(dict(ramp.b2b) or None) if ramp is not None else None)


def add_players(ctx: "MVContext", projections: dict) -> list:
    """Add players to a built context (advice v2's title term: the roster
    plan's replacement-level stand-ins, made after the context was built).
    roster_totals SKIPS a name the context lacks, so a stand-in must be added
    before any roster holding him is totalled. A name already in the context
    must be the same player (team, positions, FPPG, GP) or this RAISES. No
    tags: a stand-in has none. Returns the names added."""
    added = []
    for name, p in projections.items():
        new = mv_player(name, p)
        old = dict.get(ctx.players, name)           # exact: a stand-in's level is in his name
        if old is not None:
            if (old.team, old.positions, old.fppg, old.projected_gp) != \
                    (new.team, new.positions, new.fppg, new.projected_gp):
                raise ValueError(f"{name} is already in the context as a different player")
            continue
        ctx.players[name] = new
        if ctx._plain:
            ctx._plain[name] = new
        added.append(name)
    return added


def build_context(
    projections: dict,
    rosters: dict,
    nba_schedule: dict,
    schedule_weeks: Sequence[dict],
    window: str,
    current_week: int,
    injury_statuses: Optional[dict] = None,
    extra_players: Iterable[str] = (),
    fallback_info: Optional[dict] = None,
    durability_prior=None,
    sims: int = DEFAULT_SIMS,
    seed: int = 20261006,
    season: str = None,
    tag_anchor: Optional[date] = None,
    decided: Optional[dict] = None,
    tag_chain=None,
    baseline_anchor: Optional[date] = None,
    as_line: bool = False,
) -> MVContext:
    """Everything marginal_value needs, passed in -- no files are read.

    projections:     name -> projections.PlayerProjection (PLAYERLIST, with
                     INJURY_OVERRIDES applied by load_player_projections)
    rosters:         manager -> [names], as of the decision
    extra_players:   candidates not on a roster (free agents) to include
    fallback_info:   name -> (nba_team, positions) for rostered players
                     PLAYERLIST lacks (from LINEUPS); valued at 0.0 and
                     listed in ctx.unprojected
    durability_prior: data_loader.DurabilityPrior for the baseline hazard --
                     a PRE-SEASON snapshot, passed IN (nothing here opens a
                     file). None means each player's own projected_gp is his
                     prior, which is right for a pre-season or point-in-time
                     file and wrong for a live in-season one; the live advice
                     path passes data.durability_prior (advice_runner).
    decided:         S3: {"nba_report": {player: {YYYY-MM-DD: verdict}},
                     "plays": {player: YYYY-MM-DD}} (absence.decided_checked's
                     shape; a "rest" part is read only with as_line) -- the report's
                     verdicts and the live plays entries; None or empty: Yahoo's
                     tags only, exactly as before.
    as_line:         B11: price every player as the line does -- decided's
                     "rest" entries, return ramps and minutes limits too (the
                     module docstring, AS THE LINE).
    tag_chain, baseline_anchor: TA1, the line's chain and the baseline's
                     rate anchor (MVContext); both or neither, else RAISES.
    """
    check_chain(tag_chain, baseline_anchor)
    proj_idx = PlayerIndex(projections)
    statuses = PlayerIndex(injury_statuses or {})
    fallback = PlayerIndex(fallback_info or {})

    rostered = [n for ps in rosters.values() for n in ps]

    players, unprojected = PlayerIndex(), []
    for name in list(dict.fromkeys(list(rostered) + list(extra_players))):
        p = proj_idx.get(name)
        if p is None:
            team, pos = fallback.get(name, ("", ""))
            positions = frozenset(x.strip() for x in str(pos or "").split(",") if x.strip())
            players[name] = MVPlayer(name, str(team or ""), positions, 0.0,
                                     None, projected=False)
            unprojected.append(name)
            continue
        players[name] = mv_player(name, p, statuses.get(name, "HEALTHY"), as_line)
    # An unmodelled tag on anyone simulated raises here, once, naming them all.
    absence.check_tags({n: pl.status for n, pl in dict.items(players)}, dict.keys(players))

    weeks = window_weeks(window, current_week, season)
    by_week = _week_dates(schedule_weeks)
    teams = _teams_by_date(nba_schedule)
    team_dates: dict = {}
    for d in sorted(teams):
        for t in teams[d]:
            team_dates.setdefault(str(t).upper(), []).append(d)
    days = [(d, w, frozenset(teams.get(d, ()))) for w in weeks for d in by_week.get(w, [])]
    return MVContext(players=players, rosters={m: list(v) for m, v in rosters.items()},
                     window=window, weeks=weeks, days=days, sims=sims, seed=seed,
                     unprojected=unprojected, season=season or CURRENT_SEASON,
                     durability_prior=durability_prior,
                     team_dates=team_dates, week_dates=by_week, tag_anchor=tag_anchor,
                     decided=_decided_index(decided), tag_chain=tag_chain,
                     baseline_anchor=baseline_anchor,
                     rest=absence.rest_index(absence.decided_checked(decided)) if as_line else None)


def check_chain(tag_chain, baseline_anchor) -> None:
    """TA1: a chain needs the baseline's rate anchor and the rate anchor a chain
    (MVContext); a chain must be simulator_betting.TagChain's shape."""
    if (tag_chain is None) != (baseline_anchor is None):
        raise ValueError("tag_chain and baseline_anchor go together (the baseline's rate anchor is "
                         "simulator_betting.hazard_anchor of the chain's world): pass both or neither")
    if tag_chain is not None:
        for f in ("anchors", "week_info", "observed", "as_of"):
            if not hasattr(tag_chain, f):
                raise TypeError(f"tag_chain has no {f!r}: pass a simulator_betting.TagChain")


def _decided_index(decided) -> Optional[tuple]:
    """absence.decided_index of the checked blob's verdicts and plays entries, or None."""
    d = absence.decided_checked(decided)
    if not d.get("nba_report") and not d.get("plays"):
        return None
    return absence.decided_index(d)


# =============================================================================
# Availability and fills
# =============================================================================

def _dates_of_week(ctx: MVContext, week: int) -> list:
    return [dd for dd, w, _t in ctx.days if w == week]


def anchor_of(ctx: MVContext) -> Optional[date]:
    """The tags' anchor: ctx.tag_anchor, else the window's first day.
    A tag anchor AFTER the window's first day raises: tags cannot be dated
    after the games they are applied to."""
    if not ctx.days:
        return ctx.tag_anchor
    first = ctx.days[0][0]
    if ctx.tag_anchor is None:
        return first
    if ctx.tag_anchor > first:
        raise ValueError(f"the tags' anchor {ctx.tag_anchor} is after the window's first day {first}")
    return ctx.tag_anchor


def _tag_week(ctx: MVContext) -> tuple:
    """(week, its dates) the tags belong to: the window's first week when the
    anchor is its first day (unchanged), else the schedule week holding the
    anchor (None, [anchor] when no week holds it), as simulator_betting's
    _tagged_players resolves it. With the line's chain (TA1): its week_info,
    for every player, as tag_blocks reads it with a chain."""
    if ctx.tag_chain is not None:
        w, ds = ctx.tag_chain.week_info
        return w, list(ds)
    if ctx.tag_anchor is None or ctx.tag_anchor == ctx.days[0][0]:
        first = ctx.weeks[0]
        return first, _dates_of_week(ctx, first)
    for w, ds in ctx.week_dates.items():
        if ctx.tag_anchor in ds:
            return w, list(ds)
    return None, [ctx.tag_anchor]


def _chain_games(ctx: MVContext, p: MVPlayer) -> tuple:
    """TA1: (his anchor, his team's first MAX_TAG_GAMES games from it, the
    logs' outcomes for those before the chain's as_of) under ctx.tag_chain --
    simulator_betting.tag_blocks' reading, step for step: the anchor is the
    line's (tag_chain.anchors, through PlayerIndex); the resolved games are
    the ones before as_of; if the logs (tag_chain.observed) have every one of
    them the chain is conditioned on them, else he is not observed and the
    block is unconditional (observed empty). A chain-tagged player with no
    anchor RAISES (advice_v2.with_fetch_anchors gives every tag one)."""
    ch = ctx.tag_chain
    if ctx._chain_idx is None:
        ctx._chain_idx = (PlayerIndex(dict(ch.anchors)), PlayerIndex(dict(ch.observed or {})))
    anchors, observed = ctx._chain_idx
    anchor = anchors.get(p.name)
    if anchor is None:
        raise ValueError(f"{p.name} is tagged {p.status} but the line's chain has no anchor for him "
                         "(advice_v2.with_fetch_anchors anchors every tag)")
    games = absence.team_games_from(anchor, ctx.team_dates.get(p.team, []))[:absence.MAX_TAG_GAMES]
    resolved = [g for g in games if g < ch.as_of]
    log = observed.get(p.name) or {}
    obs = tuple(bool(log[g]) for g in resolved) if resolved and all(g in log for g in resolved) else ()
    return anchor, games, obs


def availability(ctx: MVContext, p: MVPlayer, d: date, week: int) -> float:
    """1.0 or 0.0: whether INJURY_OVERRIDES (steps 1 and 2) allow p on d.
    Everything random -- the pro-rate, the tag, the baseline -- is a realised
    mask in _draws."""
    if week in p.out_weeks:
        return 0.0
    if p.out_from is not None:
        wd = _dates_of_week(ctx, week)
        if wd and absence.out_from_applies(d, wd[0], p.out_from):
            return 0.0
    if p.return_date is not None and week == p.return_week and d < p.return_date:
        return 0.0
    return 1.0


def baseline(ctx: MVContext, p: MVPlayer):
    """absence.BaselineBlocks for p, or None (unprojected: valued at 0.0 and
    given no hazard). Anchored at the window's first day -- the week the
    projections were fetched for, the week engine's anchor too. The durability
    comes from ctx.durability_prior (a pre-season snapshot) and an OFS tag
    zeroes it, exactly as in the week engine. The chain starts at the same
    anchor, healthy for a player with no tag and no override (absence.py,
    WHERE THE CHAIN STARTS), as the week engine's does."""
    if p.projected_gp is None or not ctx.days:
        return None
    hit = ctx._baseline.get(p.name)
    if hit is None:
        # TA1: with the line's chain, simulate_week_matrix's own pair -- the rate from
        # hazard_anchor (baseline_anchor), the chain from the chain's as_of
        if ctx.tag_chain is not None:
            anchor, start = ctx.baseline_anchor, ctx.tag_chain.as_of
        else:
            anchor = start = anchor_of(ctx)
        team_dates = ctx.team_dates.get(p.team, [])
        absence.check_season_out_override(p.name, p.status, p.return_week, p.return_date,
                                          p.return_games)
        override = absence.override_absence(
            ctx.week_dates, team_dates, anchor, p.out_weeks, p.return_week, p.return_date,
            p.out_from, p.return_games, p.total_week_games, player=p.name)
        rest = (0, 0.0)
        spec = absence.rest_for(ctx.rest, p.name) if ctx.rest is not None else None
        if spec and absence.rest_config()["baseline"] == "net":      # IA2, as simulator_betting.baseline_blocks
            rest = absence.rest_absence(spec, team_dates, anchor,
                                        absence.remaining_team_games(team_dates, anchor, _baseline_params()))
        prior = ctx.durability_prior
        prior_gp = (prior.gp_for(p.name, p.projected_gp)[0] if prior is not None
                    else p.projected_gp)
        hit = ctx._baseline[p.name] = absence.BaselineBlocks(
            ctx.seed, ctx.season, p.name, team_dates, anchor,
            absence.durability_miss_rate(
                absence.effective_projected_gp(p.status, prior_gp), _baseline_params()),
            ctx.sims, _baseline_params(), override, absence.season_out(p.status),
            start=start, tagged=absence.tagged(p.status), rest=rest)
    return hit


def rest_missed(ctx: MVContext, p: MVPlayer, d: date):
    """B11: bool over simulations -- his rest entry or his return ramp sits him
    on d -- or None when neither says anything about d. The line's own draws
    (simulator_betting.TagBlock.rest_missed: keyed "rest" / "ramp", player,
    date); the caller asks only on a game no tag, report or entry decides."""
    out = None
    spec = absence.rest_for(ctx.rest, p.name) if ctx.rest is not None else None
    if spec:
        chance = ctx._rest.get(p.name)
        if chance is None:
            plan = absence.plan_games(None, [], (), date.min, {}, None, spec, ctx.team_dates.get(p.team, []))
            chance = ctx._rest[p.name] = ({x: 1.0 for x in plan.rest}, dict(plan.rest_nights), plan.rest_p)
        sure, nights, every = chance
        if d in sure:
            out = np.ones(ctx.sims, dtype=bool)
        elif nights.get(d) or every:
            out = crn.keyed_uniforms(ctx.seed, "rest", p.name, d, n=ctx.sims) < (nights.get(d) or every)
    q = (p.ramp_nights or {}).get(d)
    if q:
        r = crn.keyed_uniforms(ctx.seed, "ramp", p.name, d, n=ctx.sims) < q
        out = r if out is None else (out | r)
    return out


_PARAMS = []


def _baseline_params():
    if not _PARAMS:
        _PARAMS.append(absence.baseline_params())
    return _PARAMS[0]


def tag_missed(ctx: MVContext, p: MVPlayer) -> dict:
    """date -> bool over simulations: p is out on that date because of his
    tag (A2). Empty when he has no chain tag or an override governs it.
    Keyed by (seed, player, anchor), so no other question can move it."""
    hit = ctx._missed.get(p.name)
    if hit is not None:
        return hit
    if ctx.decided is not None:
        verdicts, plays_from = absence.decided_for(None, p.name, index=ctx.decided)
        if verdicts or plays_from is not None:
            out = ctx._missed[p.name] = _decided_missed(ctx, p, verdicts, plays_from)
            return out
    out: dict = {}
    tag = absence.chain_tag(p.status)
    if tag is not None and ctx.days and ctx.weeks:
        t_week, t_dates = _tag_week(ctx)
        if (ctx.tag_chain is not None
                and not absence.tag_suppressed(t_week, t_dates, p.out_weeks, p.return_week, p.out_from)):
            # TA1: the line's chain -- his anchor, conditioned on what the logs saw
            # (simulator_betting.TagBlock: k MORE games from the first open one)
            anchor, games, obs = _chain_games(ctx, p)
            k = absence.missed_from_uniform(
                absence.keyed_uniforms(ctx.seed, p.name, anchor, ctx.sims), tag, obs)
            for i, dd in enumerate(games):
                if i >= len(obs):
                    out[dd] = k > (i - len(obs))
        elif not absence.tag_suppressed(t_week, t_dates, p.out_weeks,
                                        p.return_week, p.out_from):
            anchor = anchor_of(ctx)
            k = absence.missed_from_uniform(
                absence.keyed_uniforms(ctx.seed, p.name, anchor, ctx.sims), tag)
            if anchor == ctx.days[0][0]:
                games = [dd for dd, _w, teams in ctx.days if p.team in teams and dd >= anchor]
            else:
                # the chain runs from the fetch date over his team's real
                # schedule; games before the window are spent there
                games = absence.team_games_from(anchor, ctx.team_dates.get(p.team, []))
            for i, dd in enumerate(games[:absence.MAX_TAG_GAMES]):
                out[dd] = k > i
    ctx._missed[p.name] = out
    return out


def _decided_missed(ctx: MVContext, p: MVPlayer, verdicts: dict, plays_from) -> dict:
    """S3: tag_missed for a player the NBA report or a plays entry decides,
    through absence.plan_games (the one function; simulator_betting.
    _decided_block reads it the same way): Yahoo's chain (its games and keyed
    draw exactly as tag_missed's) as the verdicts and the entry reshape it, a
    chain the report starts (keyed "absence_report", player, its first game,
    as the lines' draws), a reported Out missed for certain and a reported
    "plays" played for certain (no tag, no baseline: _draws skips the baseline
    on any date here). An injury entry still comes first (availability())."""
    tag = absence.chain_tag(p.status)
    anchor = anchor_of(ctx)
    games: list = []
    obs, open_from = (), anchor
    if ctx.tag_chain is not None:
        # TA1: simulator_betting._decided_block's reading -- the line's anchor and the
        # logs' outcomes, and the first open day is the chain's as_of
        open_from = ctx.tag_chain.as_of
    if tag is not None and ctx.days and ctx.weeks:
        t_week, t_dates = _tag_week(ctx)
        if absence.tag_suppressed(t_week, t_dates, p.out_weeks, p.return_week, p.out_from):
            tag = None
        elif ctx.tag_chain is not None:
            anchor, games, obs = _chain_games(ctx, p)
        elif anchor == ctx.days[0][0]:
            games = [dd for dd, _w, teams in ctx.days if p.team in teams and dd >= anchor]
        else:
            games = absence.team_games_from(anchor, ctx.team_dates.get(p.team, []))
    else:
        tag = None
    plan = absence.plan_games(tag, games[:absence.MAX_TAG_GAMES], obs, open_from, verdicts, plays_from)
    n, out = ctx.sims, {}
    for run in plan.runs:
        start = 0
        if run.source == "tag":
            u = absence.keyed_uniforms(ctx.seed, p.name, anchor, n)
            k = (absence.missed_from_uniform(u, tag, run.observed) if not run.custom
                 else absence.missed_from_steps(u, run.probs, run.observed))
            start = len(run.observed)        # () without the line's chain: as before
        else:
            u = crn.keyed_uniforms(ctx.seed, "absence_report", p.name, run.games[0], n=n)
            k = absence.missed_from_steps(u, run.probs)
        k = np.asarray(k)
        for i, dd in enumerate(run.games):
            if i >= start:
                out[dd] = k > (i - start)
    for dd in plan.plays:
        out[dd] = np.zeros(n, dtype=bool)
    for dd in plan.out:
        out[dd] = np.ones(n, dtype=bool)
    return out


def _draws(ctx: MVContext, p: MVPlayer, d: date, week: int) -> np.ndarray:
    """Bool over simulations: is p available on d. Keyed, cached."""
    key = (p.name, d)
    hit = ctx._avail.get(key)
    if hit is not None:
        return hit
    a = availability(ctx, p, d, week)
    b0 = baseline(ctx, p)
    if a <= 0.0 or (b0 is not None and b0.season_out):
        out = np.zeros(ctx.sims, dtype=bool)        # OFS: every remaining game
    else:
        # the same precedence as simulator_betting.entry_available
        out = np.ones(ctx.sims, dtype=bool)
        if (p.return_week == week and p.return_date is None
                and p.return_games and p.total_week_games):
            u = crn.keyed_uniforms(ctx.seed, "avail", p.name, d, n=ctx.sims)
            out &= u <= p.return_games / p.total_week_games
        blocked = tag_missed(ctx, p).get(d)
        if blocked is not None:
            out &= ~blocked
        elif absence.baseline_applies(week, d, _dates_of_week(ctx, week), p.out_weeks,
                                      p.return_week, p.return_date, p.out_from, player=p.name):
            # RB5 (Nick 12-09): per game -- his return week's games after the return date too
            sits = rest_missed(ctx, p, d)
            if sits is not None:
                out &= ~sits
            b = b0
            m = b.missed(d) if b is not None else None
            if m is not None:
                out &= ~m
    ctx._avail[key] = out
    return out


class _Seated:
    """Players already seated in a day's lineup, as far as the fill can tell
    them apart: their position sets (H53 F1, EN1 12-17). next: {a position
    set: the lineup with that player seated too, or None when he is benched},
    filled as it is asked."""
    __slots__ = ("group", "next")

    def __init__(self, group: tuple):
        self.group, self.next = group, {}


_NOBODY = _Seated(())
_SEATED = {(): _NOBODY}                  # every lineup shape met, by its position sets in sorted order


def _seat(lineup: _Seated, positions: frozenset) -> Optional[_Seated]:
    """The lineup after exact_fill offers it one more player: with him, or None
    (benched). The fill is the matroid greedy (modules/lineup_fill): it takes
    players by projection and keeps each one an augmenting path can seat, and
    whether one exists depends only on the position sets seated so far and his
    own, never on which seats they hold or on anyone's projection. So the
    answer is asked of exact_fill once per pair and remembered."""
    group = lineup.group + (positions,)
    out = None                                   # every seat taken: nobody else can start
    if len(group) <= NUM_SEATS and len(exact_fill([(i, pos, len(group) - i)
                                                   for i, pos in enumerate(group)])[0]) == len(group):
        shape = tuple(sorted(group, key=lambda pos: tuple(sorted(pos))))
        out = _SEATED.get(shape)
        if out is None:
            out = _SEATED[shape] = _Seated(shape)
    lineup.next[positions] = out
    return out


def _day_totals(ctx: MVContext, di: int, playing: tuple) -> tuple[np.ndarray, np.ndarray]:
    """Per-simulation (points, starters) on day di for these players: the
    optimal lineup (lineup_fill.exact_fill's) of whoever of them plays, once per
    distinct set of them."""
    key = (di, playing)
    hit = ctx._day.get(key)
    if hit is not None:
        return hit
    d, week, _teams = ctx.days[di]
    pts = np.zeros(ctx.sims)
    starts = np.zeros(ctx.sims)
    if playing:
        ps = [ctx.player(n) for n in playing]
        masks = np.zeros(ctx.sims, dtype=np.int64)
        for bit, p in enumerate(ps):
            masks |= _draws(ctx, p, d, week).astype(np.int64) << bit
        uniq, inverse = np.unique(masks, return_inverse=True)
        vals = np.empty((len(uniq), 2))
        # exact_fill's own order: by projection, best first, ties by the order given
        level = [p.fppg_on(d) for p in ps]                       # B11: a minutes limit or ramp scales the game
        order = [(1 << bit, ps[bit].positions, level[bit])
                 for bit in sorted(range(len(ps)), key=lambda i: -level[i])]
        for i, m in enumerate(uniq.tolist()):
            lineup, started = _NOBODY, []
            for bit, positions, fppg in order:
                if m & bit:
                    then = lineup.next[positions] if positions in lineup.next else _seat(lineup, positions)
                    if then is not None:
                        lineup = then
                        started.append(fppg)
            vals[i] = sum(started), len(started)
        pts, starts = vals[inverse, 0], vals[inverse, 1]
    ctx._day[key] = (pts, starts)
    return pts, starts


def release_caches(ctx: MVContext) -> None:
    """Drop the per-roster and per-day result caches (availability, fills and
    absences are kept: they are bounded by players x dates). A sweep over
    thousands of distinct rosters -- the premise check's 2,700 swaps -- holds
    one [sims] array per roster per day otherwise, gigabytes at 3,000 sims."""
    ctx._day.clear()
    ctx._totals.clear()


def roster_week_totals(ctx: MVContext, roster: Sequence[str], weeks: Sequence[int]) -> tuple[dict, np.ndarray]:
    """({week: per-simulation points}, per-simulation starters) over `weeks`
    only: roster_totals' own day totals (_day_totals, cached per day and
    playing set) summed per week over those weeks' days, in day order, so each
    week's array is exactly roster_totals' by_week[week] (AR1, 11-30: a goal
    for week 12 screened every day from the horizon's first through week 12,
    9 weeks of days for 1 week's number -- roster_plan.LongRun.draws'
    technique). Cached per roster and weeks. Callers must not mutate what is
    returned."""
    names = tuple(sorted({c for c in (ctx.players.canonical(n) for n in roster) if c is not None}))
    want = tuple(sorted({int(w) for w in weeks}))
    key = ("weeks", names, want)
    hit = ctx._totals.get(key)
    if hit is not None:
        return hit
    have = {wk for _d, wk, _t in ctx.days}
    missing = [w for w in want if w not in have]
    if missing:
        raise KeyError(f"week(s) {missing} are not in the valuation context")
    starts = np.zeros(ctx.sims)
    by_week: dict = {}
    ws = set(want)
    for di, (_d, week, teams) in enumerate(ctx.days):
        if week not in ws:
            continue
        playing = tuple(n for n in names if ctx.player(n).team in teams)
        p, s = _day_totals(ctx, di, playing)
        starts += s
        by_week[week] = by_week.get(week, 0.0) + p
    starts.flags.writeable = False
    ctx._totals[key] = (by_week, starts)
    return by_week, starts


def roster_totals(ctx: MVContext, roster: Sequence[str]) -> tuple[np.ndarray, np.ndarray, dict]:
    """Per-simulation (points, starters) over the window, and points by week.

    Names are resolved to the context's spelling once, here; the result is
    cached per roster, because the premise check asks for the same baseline
    roster 3,160 times. Callers must not mutate what is returned.
    """
    roster = tuple(sorted({c for c in (ctx.players.canonical(n) for n in roster)
                           if c is not None}))
    hit = ctx._totals.get(roster)
    if hit is not None:
        return hit
    pts = np.zeros(ctx.sims)
    starts = np.zeros(ctx.sims)
    by_week: dict = {}
    for di, (_d, week, teams) in enumerate(ctx.days):
        playing = tuple(n for n in roster if ctx.player(n).team in teams)
        p, s = _day_totals(ctx, di, playing)
        pts += p
        starts += s
        by_week[week] = by_week.get(week, 0.0) + p
    pts.flags.writeable = False
    starts.flags.writeable = False
    ctx._totals[roster] = (pts, starts, by_week)
    return pts, starts, by_week


# =============================================================================
# The primitive
# =============================================================================

@dataclass
class MVResult:
    manager: str
    adds: tuple
    drops: tuple
    window: str
    points: float          # mean added points over the window
    se: float              # Monte Carlo standard error of `points`
    starts: float          # mean added started games
    by_week: dict          # week -> mean added points
    sims: int
    days: int
    unprojected: tuple     # players in the change valued at 0.0 (no projection)


def marginal_value(
    ctx: MVContext,
    manager: str,
    adds: Sequence[str] = (),
    drops: Sequence[str] = (),
) -> MVResult:
    """Expected points `adds`/`drops` add to `manager` over ctx's window.

    Players are matched through PlayerIndex. A drop that is not on the
    roster, or an add that is unknown to the context, raises -- a silent
    no-op would read as "worth nothing".
    """
    current = list(ctx.rosters[manager])
    on_roster = PlayerIndex({n: n for n in current})
    known = ctx.players               # already a PlayerIndex; no rebuild per call
    drop_keys, add_keys = set(), []
    for n in drops:
        if n not in on_roster:
            raise KeyError(f"{n!r} is not on {manager}'s roster")
        drop_keys.add(on_roster[n])
    for n in adds:
        if n not in known:
            raise KeyError(f"{n!r} is not in the context; pass it in extra_players")
        add_keys.append(known.canonical(n))
    changed = [n for n in current if n not in drop_keys] + add_keys

    p0, s0, w0 = roster_totals(ctx, current)
    p1, s1, w1 = roster_totals(ctx, changed)
    diff = p1 - p0
    se = float(diff.std(ddof=1) / np.sqrt(ctx.sims)) if ctx.sims > 1 else 0.0
    return MVResult(
        manager=manager, adds=tuple(add_keys), drops=tuple(sorted(drop_keys)),
        window=ctx.window, points=round(float(diff.mean()), 2), se=round(se, 2),
        starts=round(float((s1 - s0).mean()), 3),
        by_week={w: round(float((w1.get(w, 0.0) - w0.get(w, 0.0)).mean()), 2)
                 for w in sorted(set(w0) | set(w1))},
        sims=ctx.sims, days=len(ctx.days),
        unprojected=tuple(n for n in list(add_keys) + list(drop_keys)
                          if not ctx.players[n].projected))
