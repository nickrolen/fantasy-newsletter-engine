"""
advice_goals.py -- Advice goals: what the manager is playing for
(claude/HANDOFF_ADVICE_GOALS_2026-11-24.md; Nick's 5D_NOTES item 15).

STATUS (2026-11-25, the builder's pause for Nick's mock answers): the engine
pieces below are built and checked on the synthetic league; NOTHING CALLS
THIS MODULE YET. It is not in the nightly, not in advice_live.run_step and not
in the hub, so a run today is exactly as before. Wiring (the "goals" key of
advice_latest.json, the lazy hub parts, the run row's soft failure) comes
after Nick's answers (handoff Part C.1, C.6, C.7 and Part D).

PURE, like advice_v2: nothing here opens a file. The caller passes the
MondayInputs (advice_live.build), every week's opponent and tie value, and the
league config.

THE GOALS (each one's definition in code is its `target`):
    balanced   advice_v2.RECOMMENDED, unchanged (the default). Its plan is
               advice_v2.plan_for's; this module never re-ranks it.
    next       "Wk N": sum of the win-chance change in the move's first week
               (target "wins" over (N,)).
    next2/3    "Wks N-M": the expected matchups won over 2 / 3 weeks from the
               move's first week: the sum of the weeks' win-chance changes.
    ros        "Rest of season": the League Championship alone: the change in
               P(League Champion), advice_v2's dT_rs / rs_weight (target
               "rs_title"). Hidden after week 15 (ranges hides it).
    semis      the Semifinals (weeks 16-18): P(he wins his semifinal series);
    finals     the Finals (19-21): P(Playoff Champion); cup the Cup (22-23):
    cup        P(Cup winner). AB1 (claude/HANDOFF_AB1_ADVICE_BATCH_2026-12-07.md
               s.4); MN1 (Nick, 12-10: "the same rule everywhere"): each ranks
               the MOVES MADE NOW (this horizon, this week's adds) by the round's
               own number. Shown while the round's first week K is one of the
               grid's weeks (the move's first week through + 2: in_reach);
               further ahead it is absent, not blank. Its target: sum over the goal's weeks of the
               points change in week w x that week's price of a point for the
               race -- the stakes file's causal leverage of the race (title_odds_
               run.stakes: "semifinal", the bracket's "playoffs", "cup") x the
               margin's density at zero (injured_drop.WeekStake.density, the one
               price of a point) -- the bracket opponent is not known that far
               out, so no week's win chance is used. A stakes file without the
               race RAISES GoalNotPriced -- never a stand-in number. Shown with
               advice.goals.postseason_public.
    week:K     "Wk K": the win-chance change in week K against its scheduled
               opponent (target "wins" over (K,)); K from the move's first
               week + 1 through the last regular-season week. A MOVE MADE NOW
               (MN1, Nick 12-10: "We could just ONLY suggest moves for whatever
               the current week and move budget is"): this horizon's move on
               this week's adds, ranked by week K's win chance; it sits on the
               roster in the weeks before K (compare's cost). Wk N+1 and Wk
               N+2 (the grid's other weeks: Goal.in_grid) are public like the
               near goals; later weeks stay behind far_public. Advice never
               suggests a future claim (AG3a's claim weeks are retired; the
               GM still prices one: claim_inputs, gm_price).
The weeks are counted from the MOVE'S FIRST WEEK (advice_v2.horizon_for),
never the calendar, and the range goals' weeks and hiding come from
hub_v2.ranges.ranges() -- the same ranges Market uses, never a second
definition.

HOW A GOAL IS PRICED. The same candidates' machinery, the same roster plan,
seed and common random numbers as Balanced:
  screen   advice_v2.candidate_moves with screen_weeks = the goal's weeks
           (a goal for week 12 screens week 12's points), finalists as ever;
  price    each finalist's plan is the season pass's plan rebuilt with the
           move (advice_v2.known_for, its follow-up and the activation step:
           price()'s own encoding). Each goal week w: the manager's score
           draws on the plan's roster for w and on the baseline's
           (advice_v2._scores: simulate_week_matrix, KeyedDraws -- an unchanged
           player's draws never move), against his opponent's on the plan
           without his own steps; the per-draw win indicator difference is
           kept, so every comparison carries its own paired standard error.
           A week whose opponent is None (no matchup) adds nothing; a goal
           whose every week has none is HIDDEN for that manager.
  rank     (target, the goal weeks' points) like advice_v2.rank_key: a target
           under advice_v2.FLAT_WIN is noise and ranks on points; standing
           pat is (0, 0); advice_v2.qualifies with the last add's bar.
  plan     up to his adds left (and advice.plan_steps_max), each step priced
           after the one before it (advice_v2.apply_step) -- the rules bind
           every goal: the same add budget, windows, IL rules and last-add bar.
           When Balanced's plan keeps a returner in IL this week (H54, a hold
           blocks every move), no goal may move either.

REST OF SEASON (AR2, claude/HANDOFF_AR2_TITLE_ODDS_SCREEN_2026-11-30.md; Nick,
11-30: Rest of season "should show, quite simply, the moves that have the
biggest possible positive impact on my title odds %"). Ranked by the League
Championship odds, as before; what changed is which moves are priced and how
precisely the top is told apart:
  screen    advice_v2.candidate_moves(per_point=advice_v2.title_point_values):
            every regular-season week from the move's first, each point worth
            title_leverage x the week's margin density (the price's own value
            of a point) -- not Balanced's two weeks' points, which cut the
            Durant move (it cost 19 points in week 7 and won week 9 against the
            title rival). The drops and adds the screen keeps are ranked by the
            same value (TitleScreen.drops / adds);
  finalists the top TitleScreen.finalists by that value (and the best of each
            kind), PLUS every move another goal or Balanced lists for the
            manager in this run (their options: price_all's union), so a move
            another chip shows is always priced here too;
  re-price  the first pass's top TitleScreen.reprice_top are priced again at
            TitleScreen.reprice_sims (common random numbers: keyed draws) and
            ranked on that; the rest keep their first-pass order below them;
  the mark  an option whose title odds are within noise_z paired standard
            errors of option 1's is marked near_top ("within the noise of #1").
            The near goals carry the same mark on their own number.
The near goals (Wk N, Wks N-N+1/N+2) are priced again with the union when it
holds a move they did not price (price_all's second pass), so one move cannot
show under one chip and vanish from another's ranking without a reason.

THE NOISE BAR (Part C.3). A goal shows a move different from Balanced's only
when its gain over BALANCED'S PLAN on the goal's own target clears
    bar = max(z x SE, floor + per_week x h)
SE is the comparison's own paired standard error at price_sims (each goal
week's per-draw win difference between the two plans, the weeks' variances
summed); h is the weeks from the move's first week to the goal's first week
(0 for the near goals). Below the bar: "same" (Balanced's plan stands) when
Balanced moves, "noise" (the standing-pat line) when it doesn't. The numbers
are config advice.goals (required; proposed in the mock doc, for Nick).

A CLAIM WEEK'S PRICING (AG3a; since MN1 the GM's only: gm_price's "claim week
N". Advice no longer prices claims). claim_inputs builds the chat move's inputs for
week K as advice_v2 builds them for next Monday:
  baseline  the season pass's roster plan with BALANCED'S PLAN applied as
            Balanced plans it (its steps as known moves at its own window,
            or its hold) -- what the manager's roster is on week K's Monday
            if he follows the default advice and makes no claim. Why: the
            claim is made after Balanced's window, on the roster Balanced
            leaves; pricing it on today's roster would count Balanced's
            gain twice or drop a player who is already gone.
  roster    the plan's roster through week K-1 (stand-ins in open spots
            included: an open spot's claim replaces its stand-in);
  horizon   (K, K+1), a CHAT move (advice_v2.CHAT): IL eligibility is the
            plan's rule for week K (advice_v2.chat_il_eligible), the
            activation step is the plan's at week K's window;
  adds      week K-1's adds left as things stand (the ledger's count, less
            Balanced's own adds when Balanced spends the same week's): given
            by the caller (advice_live reads the ledger). None left: no plan,
            and the card says so ("no_adds").
  price     the GM's pricer on those inputs: the same candidates' machinery,
            seed and common random numbers. A claim is a known move at week
            K's window, so every week before K is the baseline's, draw for
            draw.

THE COST (Part C.4): the goal's plan minus Balanced's plan, in the card's
units, every week from the move's first week through the goal's last (the
in-between weeks included), the League Championship odds (always shown),
the adds each plan uses, and for a goal past the horizon the weeks a pickup
holds a roster spot before the goal's first week.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Mapping, Optional, Sequence

import numpy as np

from . import advice_v2 as av

NEAR, NIGHTLY = "move", "nightly"
BRACKET_TARGETS = {"semis": "semifinal", "finals": "playoff_title", "cup": "cup"}
# The GM's "claim week N" (gm_price): a claim for the move's first week + 1 or + 2. Advice
# itself no longer prices claims (MN1, Nick 12-10: "Advising a move to be made in 2 weeks is
# dumb anyway"); every Advice goal ranks the moves made now.
CLAIM_WEEKS = 2


class GoalError(RuntimeError):
    """A goal's input is missing or inconsistent; the input is named."""


class GoalNotPriced(GoalError):
    """The goal's target needs a number the engine does not price yet."""


# =============================================================================
# the goals
# =============================================================================

@dataclass(frozen=True)
class Goal:
    key: str              # balanced | next | next2 | next3 | ros | semis | finals | cup | week:K
    chip: str             # "Balanced", "Wk 7", "Wks 7-8", "Rest of season", "Wk 12"
    sub: str              # ranges' sub: "Week 7 (14 days)", "Weeks 16-18"
    weeks: tuple          # the weeks the target counts (the horizon for balanced)
    refresh: str          # NEAR (after every Monday move) | NIGHTLY
    target: str           # balanced | wins | rs_title | semifinal | playoff_title | cup
    long_weeks: tuple = ()  # weeks of more than 7 days among `weeks` (week 7: 14 days)
    in_grid: bool = False   # MN1: week:K with K one of the grid's later weeks (Wk N+1, Wk N+2): public

    @property
    def near(self) -> bool:
        return self.refresh == NEAR


def _chip_weeks(a: int, b: int) -> str:
    return f"Wk {a}" if a == b else f"Wks {a}\u2013{b}"


def goals_for(first_week: int, wk_dates: Mapping[int, Sequence], league_config: dict = None,
              join_day=None) -> list:
    """Every goal a move made now can play for, in the picker's order:
    Balanced, the seven ranges that are not passed (hub_v2.ranges.ranges, the
    same as Market's), then one week goal per week from first_week + 1
    through the last regular-season week -- every one a lens on the moves made
    now (MN1). first_week: the move's first week
    (advice_v2.Horizon.weeks[0]); wk_dates: {week: [its days]} (config/
    SCHEDULE.json); join_day: the first day counted (default: that week's
    first day)."""
    from .hub_v2 import ranges as rg
    wk = {int(w): list(v) for w, v in wk_dates.items()}
    first = int(first_week)
    if first not in wk:
        raise GoalError(f"the move's first week {first} is not in the schedule")
    long_of = lambda ws: tuple(w for w in ws if len(wk.get(w) or ()) > 7)
    hz = tuple(w for w in (first, first + 1) if w in wk)
    out = [Goal("balanced", "Balanced", rg._sub(list(hz), wk, False), hz, NEAR, "balanced", long_of(hz))]
    for r in rg.ranges(join_day or wk[first][0], first, wk, league_config):
        if r.key in ("next", "next2", "next3"):
            chip, refresh, target = _chip_weeks(r.weeks[0], r.weeks[-1]), NEAR, "wins"
        elif r.key == "ros":
            chip, refresh, target = r.label, NIGHTLY, "rs_title"
        else:
            chip, refresh, target = r.label, NIGHTLY, BRACKET_TARGETS[r.key]
        out.append(Goal(r.key, chip, r.sub, tuple(r.weeks), refresh, target, long_of(r.weeks)))
    last_reg = rg.stage_weeks_cfg(league_config)["ros"][1]
    for k in range(first + 1, last_reg + 1):
        if k not in wk:
            raise GoalError(f"week {k} (a regular-season week) is not in the schedule")
        out.append(Goal(f"week:{k}", f"Wk {k}", rg._sub([k], wk, False), (k,), NIGHTLY, "wins", long_of((k,)),
                        in_grid=(k - first) < GRID_WEEKS))
    return out


@dataclass(frozen=True)
class NoiseRules:
    z: float              # standard errors a gain must clear
    floor: float          # the near goals' minimum bar, in the target's units
    per_week: float       # added per week between the move's first week and the goal's
    title_floor: float    # rs_title's minimum bar (a probability)

    @staticmethod
    def from_config(cfg: dict = None) -> "NoiseRules":
        """config advice.goals (every key required; missing or not a number >= 0 raises)."""
        if cfg is None:
            from .data_loader import _LEAGUE_CONFIG as cfg
        g = ((cfg or {}).get("advice") or {}).get("goals")
        if not isinstance(g, dict):
            raise GoalError("config advice.goals is missing: the goals' noise bar cannot be read")
        vals = {}
        for k in ("noise_z", "noise_floor", "noise_per_week", "noise_title_floor"):
            v = g.get(k)
            if not (isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0):
                raise GoalError(f"config advice.goals.{k} must be a number >= 0, not {v!r}")
            vals[k] = float(v)
        return NoiseRules(vals["noise_z"], vals["noise_floor"], vals["noise_per_week"], vals["noise_title_floor"])

    def bar(self, goal: Goal, first_week: int, se: float) -> float:
        h = 0 if goal.near else max(0, int(min(goal.weeks)) - int(first_week))
        floor = self.title_floor if goal.target in PROB_TARGETS else self.floor     # AB1: probabilities
        return max(self.z * float(se), floor + self.per_week * h)


def far_public(cfg: dict = None) -> bool:
    """config advice.goals.far_public (required, true or false): whether the FAR
    goals' chips are shown on the hub, Rest of season apart (ros_public, 11-26). While false they are priced and kept in
    output/advice_latest.json and the run row, but hidden (Nick, 11-25: a week
    of real outputs is read first). The near goals are public either way."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    g = ((cfg or {}).get("advice") or {}).get("goals")
    if not isinstance(g, dict) or "far_public" not in g:
        raise GoalError("config advice.goals.far_public is missing (true or false)")
    v = g["far_public"]
    if not isinstance(v, bool):
        raise GoalError(f"config advice.goals.far_public must be true or false, not {v!r}")
    return v


@dataclass(frozen=True)
class TitleScreen:
    """config advice.title_screen (AR2; every key required, a positive integer):
    Rest of season's screen and its re-pricing (module docstring)."""
    finalists: int        # moves priced in full by the title screen's value (and the best of each kind)
    drops: int            # drops the screen keeps, cheapest by title value
    adds: int             # free agents the screen keeps, best by title value
    reprice_top: int      # the first pass's top N priced again at reprice_sims (the first step's)
    reprice_sims: int     # simulations for that second pass (the horizon weeks' matchups)
    reprice_long_sims: int  # ... and the later weeks' long-run draws (advice_v2.Settings.long_sims)
    stash: int            # free agents out at the window valued through the plan (best by projected FPPG)

    KEYS = ("finalists", "drops", "adds", "reprice_top", "reprice_sims", "reprice_long_sims", "stash")

    @staticmethod
    def from_config(cfg: dict = None) -> "TitleScreen":
        if cfg is None:
            from .data_loader import _LEAGUE_CONFIG as cfg
        g = ((cfg or {}).get("advice") or {}).get("title_screen")
        if not isinstance(g, dict):
            raise GoalError("config advice.title_screen is missing: Rest of season's screen cannot be read")
        vals = {}
        for k in TitleScreen.KEYS:
            v = g.get(k)
            if not (isinstance(v, int) and not isinstance(v, bool) and v >= 1):
                raise GoalError(f"config advice.title_screen.{k} must be an integer >= 1, not {v!r}")
            vals[k] = v
        return TitleScreen(**vals)


def ros_public(cfg: dict = None) -> bool:
    """config advice.goals.ros_public (required, true or false): whether Rest
    of season's chip is shown (Nick, 11-26: on, while the single weeks stay
    behind far_public; claude/ADVICE_GOALS_FAR_DECISION_2026-11-26.md)."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    g = ((cfg or {}).get("advice") or {}).get("goals")
    if not isinstance(g, dict) or "ros_public" not in g:
        raise GoalError("config advice.goals.ros_public is missing (true or false)")
    v = g["ros_public"]
    if not isinstance(v, bool):
        raise GoalError(f"config advice.goals.ros_public must be true or false, not {v!r}")
    return v


def public(goal: "Goal", cfg: dict = None) -> bool:
    """Whether the hub shows the goal's chip: Balanced, the near goals and the
    single weeks among the grid's weeks (Wk N+1, Wk N+2: Goal.in_grid; MN1,
    Nick 12-10: "Wk N / Wk N+1 / Wk N+2") always; Rest of season with
    ros_public; Semifinals, Finals and Cup with postseason_public; every other
    far goal (the later single weeks) with far_public."""
    if goal.near or goal.in_grid:
        return True
    if is_bracket(goal):
        return postseason_public(cfg)
    return ros_public(cfg) if goal.key == "ros" else far_public(cfg)


def postseason_public(cfg: dict = None) -> bool:
    """config advice.goals.postseason_public (required, true or false; AB1):
    whether the Semifinals, Finals and Cup chips are shown when in reach.
    While false they are priced (when in reach) and kept in
    output/advice_latest.json, but hidden."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    g = ((cfg or {}).get("advice") or {}).get("goals")
    if not isinstance(g, dict) or "postseason_public" not in g:
        raise GoalError("config advice.goals.postseason_public is missing (true or false)")
    v = g["postseason_public"]
    if not isinstance(v, bool):
        raise GoalError(f"config advice.goals.postseason_public must be true or false, not {v!r}")
    return v


# =============================================================================
# pricing a plan on any weeks
# =============================================================================

_win_draws = av._win_draws      # per draw: 1 a win, `tie` a tie, 0 a loss (the one definition)


@dataclass
class WeekDraws:
    """One plan in one week: the per-draw win indicator (None: no matchup) and
    the mean score."""
    week: int
    wins: Optional[np.ndarray]
    pts: float
    scores: Optional[np.ndarray] = None     # AB1: the score draws (a bracket goal's per-draw target)
    starts: Optional[float] = None          # the mean started games in the week's unplayed days (the GM's card, 12-09)


def plan_weeks(inputs: av.MondayInputs, manager: str, P: dict, weeks: Sequence[int],
               settings: av.Settings, opponents: Mapping[int, Optional[str]],
               ties: Mapping[int, float]) -> dict:
    """{week: WeekDraws} for plan P (roster_plan.build's dict) over `weeks`,
    against each week's opponent on the plan WITHOUT the manager's own steps
    (advice_v2._price_base's rule), with the price's seed and draws."""
    Popp = av.opponents_plan(inputs)
    out = {}
    for w in weeks:
        w = int(w)
        players, il = av.plan_roster(P, manager, w)
        sc, games = av._scores(inputs, manager, players, il, w, settings)
        if w not in opponents:
            raise GoalError(f"{manager}: no opponent given for week {w} (None means no matchup)")
        o = opponents[w]
        wins = None
        if o is not None:
            osc = av._scores(inputs, o, *av.plan_roster(Popp, o, w), w, settings)[0]
            wins = _win_draws(sc, osc, float(ties.get(w, 0.5)))
        out[w] = WeekDraws(w, wins, float(np.mean(sc)), np.asarray(sc, float), float(np.mean(games)))
    return out


def gain(a: dict, b: dict, weeks: Sequence[int]) -> tuple:
    """(sum of win-chance changes a - b over `weeks`, its paired SE, the points
    change): the weeks with a matchup only."""
    g, var, pts, n = 0.0, 0.0, 0.0, 0
    for w in weeks:
        x, y = a[int(w)], b[int(w)]
        pts += x.pts - y.pts
        if x.wins is None or y.wins is None:
            continue
        d = x.wins - y.wins
        g += float(d.mean())
        n = len(d)
        var += float(d.var(ddof=1)) / len(d) if len(d) > 1 else 0.0
    return g, math.sqrt(var), pts


def matched(goal: Goal, opponents: Mapping[int, Optional[str]]) -> bool:
    """False when the goal has no matchup in any of its weeks (hidden for him)."""
    if goal.target != "wins":
        return True
    return any(opponents.get(int(w)) is not None for w in goal.weeks)


# =============================================================================
# AB1: the Semifinals, Finals and Cup goals
# =============================================================================

PROB_TARGETS = ("rs_title",) + tuple(BRACKET_TARGETS.values())


def is_bracket(goal: "Goal") -> bool:
    return goal.target in BRACKET_TARGETS.values()


def in_reach(goal: "Goal", first_week: int) -> Optional["Goal"]:
    """A postseason goal when this run prices it, or None (absent, not blank):
    its first week K is one of the grid's weeks (the move's first week through
    + 2: grid_weeks). Priced as the moves made now (MN1), ranked by the round's
    number. Any other goal: itself."""
    if not is_bracket(goal):
        return goal
    k = int(min(goal.weeks)) - int(first_week)
    if k < 0 or k >= GRID_WEEKS:
        return None
    return goal


def bracket_values(inputs: av.MondayInputs, manager: str, goal: "Goal") -> dict:
    """{week: the race's value of one expected point in that week} over the
    goal's weeks: the stakes' causal leverage (None: worth 0) x the margin's
    density at zero (injured_drop.WeekStake.density: the one price of a
    point). RAISES GoalNotPriced when the stakes do not carry the race or a
    goal week (a stakes file from before AB1, a pass not through the Cup)."""
    from .injured_drop import race_point_value
    rows = ((inputs.bracket_stakes or {}).get(manager) or {}).get(goal.target)
    if not rows:
        raise GoalNotPriced(f"the {goal.key} goal ({goal.target}) is not priced: the stakes file carries no "
                            f"{goal.target} leverage yet (the next nightly's season pass writes it)")
    out = {}
    for w in goal.weeks:
        r = rows.get(int(w))
        if r is None:
            raise GoalNotPriced(f"the {goal.key} goal: the stakes have no {goal.target} row for week {w}")
        out[int(w)] = race_point_value(int(w), *r)
    return out


def bracket_target(values: Mapping[int, float], wk: dict, base: dict) -> tuple:
    """(the race's probability change, the goal weeks' points change, its
    per-draw array): sum over the goal's weeks of value_w x (the plan's mean
    score - standing pat's) -- the same draws (keyed common random numbers)."""
    t, pts, per = 0.0, 0.0, None
    for w, v in sorted(values.items()):
        x, y = wk[int(w)], base[int(w)]
        d = x.pts - y.pts
        pts += d
        t += v * d
        if x.scores is not None and y.scores is not None:
            dd = v * (x.scores - y.scores)
            per = dd if per is None else per + dd
    return t, pts, per


def _se(per) -> Optional[float]:
    if per is None or len(per) < 2:
        return None
    return math.sqrt(float(np.var(per, ddof=1)) / len(per))


# =============================================================================
# a goal's recommendation and plan
# =============================================================================

@dataclass(frozen=True)
class GoalPriced:
    priced: av.Priced          # advice_v2's own numbers for the move (horizon, title)
    target: float              # the goal's target change (its units)
    pts: float                 # the goal weeks' points change
    weeks: dict = field(default_factory=dict)   # {week: WeekDraws} of the move's plan
    base: dict = field(default_factory=dict)    # {week: WeekDraws} standing pat at this step (S2)
    grid: dict = field(default_factory=dict)    # AR1 s.1b: {grid week: win-chance change, None: no matchup}
    grid_pts: dict = field(default_factory=dict)  # {grid week: the points change, same draws} (Nick, 11-30)
    grid_starts: dict = field(default_factory=dict)  # MN1: {grid week: the expected starts change, same draws}
    union: bool = False         # AR2: priced only because another goal or Balanced lists it (price_all)
    first: Optional[float] = None   # AR2: Rest of season's first-pass target, when re-priced at more sims
    # AB1: a postseason goal's target per draw against standing pat (its paired SE)
    draws: Optional[np.ndarray] = field(default=None, compare=False, repr=False)
    plan_grid: dict = field(default_factory=dict)   # GD1: the move's plan on the grid's weeks (grid_plan_diff)
    facts: dict = field(default_factory=dict)       # AP1: advice_v2.plan_facts of the move's plan (real plans)


def week_changes(gp: GoalPriced) -> dict:
    """{week: the move's win-chance change against standing pat in that week}
    for every week the goal priced (S2, AC1 decision 5): the same per-draw
    difference `gain` sums into the step's target, so over the goal's weeks
    these add up to it. None: no matchup that week. Standing pat is the
    roster as the step found it (after the plan's earlier steps), as every
    step is priced. Empty for a goal with no per-week draws (Rest of season)."""
    out = {}
    for w, x in sorted(gp.weeks.items()):
        y = gp.base.get(w)
        if y is None:
            raise GoalError(f"week {w} of the move's plan has no standing-pat draws to compare with")
        out[int(w)] = None if x.wins is None or y.wins is None else float((x.wins - y.wins).mean())
    return out


def _target(goal: Goal, inputs: av.MondayInputs, p: av.Priced, wk: dict, base: dict) -> tuple:
    if goal.target == "wins":
        g, _se, pts = gain(wk, base, goal.weeks)
        return g, pts
    if goal.target == "rs_title":
        cfg = inputs.drop_config
        if cfg is None or not cfg.rs_weight:
            raise GoalError("Rest of season needs the stakes (drop_config.rs_weight)")
        return p.dT_rs / cfg.rs_weight, sum(p.dpts) + p.dpts_later
    if is_bracket(goal):                                  # AB1: the postseason goals
        t, pts, _per = bracket_target(bracket_values(inputs, p.move.manager, goal), wk, base)
        return t, pts
    raise GoalNotPriced(f"the {goal.key} goal ({goal.target}) is not priced yet: the season pass's "
                        "stakes carry no leverage for it")


def move_id(mo: av.Move) -> tuple:
    """A move's identity across screens (Move equality also compares its screen value)."""
    return (mo.manager, mo.kind, mo.add, mo.drop, mo.to_il)


def yardstick(goal: Goal, inputs: av.MondayInputs, manager: str) -> Goal:
    """The goal as THIS manager's moves are ranked (Nick, 12-31). Rest of season is his League Championship odds
    while the title is in play for him; once it isn't, no move can change them, so it counts the matchups he
    expects to win over the same weeks (the regular season's, never the playoffs or the Cup). Not in play: his odds
    under injured_drop.rs_little_left ("little left to play for", Nick 11-03: one floor, not two), or no week left
    that moves them (the race is settled, either way). Without stakes the goal stands, and raises as before."""
    if goal.target != "rs_title":
        return goal
    ts, cfg = inputs.stakes.get(manager), inputs.drop_config
    if ts is None or cfg is None or not cfg.rs_weight or not ts.regular_season:
        return goal
    if float(ts.rs_title) < cfg.rs_little_left or not av.title_point_values(inputs, manager):
        return replace(goal, target="wins")
    return goal


def title_out(inputs: av.MondayInputs, manager: str) -> dict:
    """Why his Rest of season counts wins (yardstick): {"under": the floor} or {"settled": True}."""
    low = float(inputs.stakes[manager].rs_title) < inputs.drop_config.rs_little_left
    return {"under": float(inputs.drop_config.rs_little_left)} if low else {"settled": True}


def title_finalists(inputs: av.MondayInputs, manager: str, settings: av.Settings,
                    title: "TitleScreen") -> list:
    """Rest of season's finalists (AR2 s.1-2): the title screen (advice_v2.
    candidate_moves with title_point_values), its top title.finalists and the
    best move of each kind. RAISES without stakes."""
    pv = av.title_point_values(inputs, manager)
    if not pv:
        raise GoalError("Rest of season needs the stakes (no week has a League Championship value)")
    moves = av.candidate_moves(inputs, manager, settings, per_point=pv, drops_n=title.drops, adds_n=title.adds,
                               stash_n=title.stash)
    return av.finalists(moves, settings, n=title.finalists)


def _with_extra(inputs: av.MondayInputs, manager: str, moves: Sequence[av.Move], extra) -> tuple:
    """(moves + the extra moves not among them, how many were added). An extra
    move must be the manager's and add a free agent of these inputs: the union
    is built from moves priced on the same inputs, so anything else RAISES."""
    have = {move_id(mo) for mo in moves}
    pool = set(inputs.pool)
    out, n = list(moves), 0
    for mo in extra or ():
        if mo.manager != manager or mo.add not in pool:
            raise GoalError(f"{manager}: the union's move {mo.describe()} is not a move of these inputs")
        if move_id(mo) in have:
            continue
        have.add(move_id(mo))
        out.append(mo)
        n += 1
    return out, n


def price_goal(inputs: av.MondayInputs, manager: str, goal: Goal, settings: av.Settings,
               opponents: Mapping[int, Optional[str]], ties: Mapping[int, float], *,
               extra: Sequence[av.Move] = (), title: Optional["TitleScreen"] = None) -> list:
    """Every finalist for `goal`, priced: [GoalPriced], screen order (the union's
    extra moves last, marked union). Rest of season screens by title value
    (title_finalists; title: config advice.title_screen when None)."""
    if is_bracket(goal):
        bracket_values(inputs, manager, goal)             # raises GoalNotPriced before any pricing
    if goal.target == "rs_title":
        own = title_finalists(inputs, manager, settings, title or TitleScreen.from_config())
    else:
        own = av.finalists(av.candidate_moves(inputs, manager, settings, screen_weeks=goal.weeks), settings)
    # AR3 follow-up: a stash-able add is priced as "+X to IL" in every goal and in the union
    own = av.honest_stash(inputs, manager, own)
    moves, _n = _with_extra(inputs, manager, own, extra)
    moves = av.honest_stash(inputs, manager, moves)
    own_ids = {move_id(mo) for mo in own}
    priced = av.price(inputs, manager, moves, settings)
    w1, w2 = inputs.horizon
    step = av.activation_step(inputs, manager)
    weekly = goal.target == "wins" or is_bracket(goal)
    base = plan_weeks(inputs, manager, av.pat_plan(inputs), goal.weeks, settings, opponents, ties) \
        if weekly else {}
    out = []
    for p in priced:
        wk = {}
        if weekly:
            P = av._plan(inputs, av.known_for(p.move, w1, p.followup_drop, w2, step=step))
            wk = plan_weeks(inputs, manager, P, goal.weeks, settings, opponents, ties)
        per = None
        if is_bracket(goal):
            t, pts, per = bracket_target(bracket_values(inputs, manager, goal), wk, base)
        else:
            t, pts = _target(goal, inputs, p, wk, base)
        out.append(GoalPriced(p, t, pts, wk, base if wk else {}, union=move_id(p.move) not in own_ids,
                              draws=per))
    return out


def goal_key(gp: GoalPriced) -> tuple:
    """(target, points): a target under FLAT_WIN is noise, ranked on points
    (advice_v2.rank_key's tie-break, on the goal's own weeks)."""
    t = gp.target if abs(gp.target) >= av.FLAT_WIN else 0.0
    return (t, gp.pts)


def _last_add_bar(goal: Goal, inputs: av.MondayInputs, manager: str, settings: av.Settings) -> float:
    """The last add's bar in the goal's units: settings.last_add_bar is in
    win-chance units; for rs_title it is converted at the manager's mean
    regular-season stake per win over the horizon (advice_v2's leverage)."""
    if goal.target == "wins":
        return settings.last_add_bar
    if is_bracket(goal):                                  # AB1: at the race's mean leverage per win
        rows = ((inputs.bracket_stakes or {}).get(manager) or {}).get(goal.target) or {}
        levs = [float(rows[int(w)][0] or 0.0) for w in goal.weeks if int(w) in rows]
        return settings.last_add_bar * (float(np.mean(levs)) if levs else 0.0)
    parts = [av._leverage_parts(inputs, manager, w)[0] for w in inputs.weeks()]
    cfg = inputs.drop_config
    lev = float(np.mean(parts)) / cfg.rs_weight if parts and cfg and cfg.rs_weight else 0.0
    return settings.last_add_bar * lev


def _order(gps) -> list:
    return sorted(gps, key=lambda g: (-goal_key(g)[0], -goal_key(g)[1], g.priced.move.kind,
                                      g.priced.move.add, g.priced.move.drop or ""))


def reprice_top(inputs: av.MondayInputs, manager: str, goal: Goal, ranked: Sequence[GoalPriced],
                settings: av.Settings, title: "TitleScreen") -> list:
    """AR2 s.4: Rest of season's first-pass top title.reprice_top priced again
    at title.reprice_sims simulations for the horizon weeks and
    title.reprice_long_sims long-run draws for the later weeks (advice_v2.price,
    the same encoding and the same estimators with more draws: its follow-up
    drop is the plan's and must come out the same) and ranked on that; the rest
    follow in their first-pass order. Both draws matter: on 12-01's state the
    later weeks' term at 200 long-run draws was most of a title number's noise,
    which more horizon simulations alone cannot reduce. Each re-priced entry
    keeps its first-pass target (GoalPriced.first)."""
    from dataclasses import replace as _replace
    if goal.target != "rs_title":
        raise GoalError("only Rest of season is re-priced at more simulations")
    top, rest = list(ranked[:title.reprice_top]), list(ranked[title.reprice_top:])
    if not top:
        return list(ranked)
    s2 = _replace(settings, price_sims=int(title.reprice_sims), long_sims=int(title.reprice_long_sims))
    again = av.price(inputs, manager, [g.priced.move for g in top], s2)
    out = []
    for g, p in zip(top, again):
        if p.followup_drop != g.priced.followup_drop:
            raise AssertionError(f"{manager}: {p.move.describe()}'s follow-up drop changed with the simulations")
        t, pts = _target(goal, inputs, p, {}, {})
        out.append(GoalPriced(p, t, pts, {}, {}, union=g.union, first=g.target))
    return _order(out) + rest


def rank_goal(inputs: av.MondayInputs, manager: str, goal: Goal, settings: av.Settings,
              opponents, ties, *, extra: Sequence[av.Move] = (),
              title: Optional["TitleScreen"] = None, reprice: bool = True) -> tuple:
    """(every priced finalist, best first by goal_key; the last add's bar):
    the ranking recommend_goal picks from (AR1 s.1a: the options are its top
    qualifying entries). extra: the union's moves (price_all). Rest of season
    (AR2): its top re-priced at more simulations (reprice_top) unless reprice
    is False (a plan's later steps: the options are the first step's)."""
    st = inputs.managers[manager]
    if goal.target == "rs_title" and title is None:
        title = TitleScreen.from_config()
    gps = price_goal(inputs, manager, goal, settings, opponents, ties, extra=extra, title=title)
    lock = inputs.locked.get(manager, frozenset())
    gps = [g for g in gps if g.priced.followup_drop not in lock]
    ranked = _order(gps)
    if goal.target == "rs_title" and reprice:
        ranked = reprice_top(inputs, manager, goal, ranked, settings, title)
    bar = max(0.0, _last_add_bar(goal, inputs, manager, settings)) if st.adds_left == 1 else 0.0
    return tuple(ranked), bar


def recommend_goal(inputs: av.MondayInputs, manager: str, goal: Goal, settings: av.Settings,
                   opponents, ties) -> Optional[GoalPriced]:
    """The goal's best move, or None (standing pat; or the last add's bar)."""
    if inputs.managers[manager].adds_left <= 0:
        return None
    ranked, bar = rank_goal(inputs, manager, goal, settings, opponents, ties)
    if ranked and av.qualifies(goal_key(ranked[0]), bar):
        return ranked[0]
    return None


# =============================================================================
# AR1: the grid's three weeks, and every move's win chance in each
# =============================================================================

GRID_WEEKS = 3


def grid_weeks(first_week: int, schedule_weeks) -> tuple:
    """THE GRID'S WEEKS (AR1 s.3; MN1, Nick 12-10: "on monday last week (the
    first day of week 7), while the window was open, it should have shown week
    7, 8, and 9, but then when the window closed ... week 8, 9 and 10"): the
    first week a move made now can change -- the horizon's first week
    (advice_v2.horizon_for: the open Monday window's own week, else the next
    Monday's) -- and the next two, those the schedule has. A 14-day week counts
    once. The same for every goal: a goal is a lens on the moves, never on the
    weeks shown. schedule_weeks: the weeks config/SCHEDULE.json has."""
    have = {int(w) for w in schedule_weeks}
    w0 = int(first_week)
    if w0 not in have:
        raise GoalError(f"the move's first week {w0} is not in the schedule")
    return tuple(w for w in range(w0, w0 + GRID_WEEKS) if w in have)


def week_of_day(d, wk_dates: Mapping[int, Sequence]) -> int:
    """The fantasy week whose days include d ({week: [its days]}); RAISES outside every week."""
    for w, ds in sorted(wk_dates.items()):
        if ds and ds[0] <= d <= ds[-1]:
            return int(w)
    raise GoalError(f"{d} is in no fantasy week of the schedule")


def grid_changes(inputs: av.MondayInputs, manager: str, p: av.Priced, weeks: Sequence[int],
                 settings: av.Settings, opponents: Mapping[int, Optional[str]],
                 ties: Mapping[int, float]) -> dict:
    """AR1 s.1b: {week: the move's win-chance change against standing pat in
    that week} for each of the grid's weeks, whatever the goal's own weeks.
    THE SAME PRICING as the goal's weeks (plan_weeks, week_changes' per-draw
    difference): the move's plan is price_goal's (known_for with the same
    follow-up and activation step), standing pat the plan as `inputs` find it
    (the earlier steps applied), the opponents' plan without his steps, the
    run's seed and draws. advice_v2._scores memoises every (manager, roster,
    IL, week) in the run, so a move priced under several goals simulates each
    week once and its number is the same under every chip. None: no matchup
    that week. A week before the move joins (a claim's, a chat move's) is the
    same roster both ways: 0.0 by construction, priced on the same path."""
    return grid_both(inputs, manager, p, weeks, settings, opponents, ties)[0]


def grid_both(inputs: av.MondayInputs, manager: str, p: av.Priced, weeks: Sequence[int],
              settings: av.Settings, opponents: Mapping[int, Optional[str]],
              ties: Mapping[int, float]) -> tuple:
    """(win-chance changes, points changes) per grid week: grid_all's first two."""
    return grid_all(inputs, manager, p, weeks, settings, opponents, ties)[:2]


def grid_all(inputs: av.MondayInputs, manager: str, p: av.Priced, weeks: Sequence[int],
             settings: av.Settings, opponents: Mapping[int, Optional[str]],
             ties: Mapping[int, float]) -> tuple:
    """(grid_changes' win-chance changes, {week: the move's points change in
    that week}) from the same two plan_weeks calls: the same draws, so the
    hub's Proj points agree with its Win % (Nick, 11-30: the hub's tile summed
    Yahoo's projections and said -25 beside +1.0/+0.3/+2.7%). The points are
    WeekDraws.pts, the mean of the starters' simulated points, as the goals'
    target_pts and price's per-week points. Third, MN1: {week: the expected
    lineup starts change} (WeekDraws.starts, the same draws), so a why line can
    never say "same starts" when the engine's starts differ."""
    if not weeks:
        return {}, {}, {}
    P = move_plan(inputs, manager, p)
    mine = plan_weeks(inputs, manager, P, weeks, settings, opponents, ties)
    base = plan_weeks(inputs, manager, av.pat_plan(inputs), weeks, settings, opponents, ties)
    out, pts, starts = {}, {}, {}
    for w in weeks:
        x, y = mine[int(w)], base[int(w)]
        out[int(w)] = None if x.wins is None or y.wins is None else float((x.wins - y.wins).mean())
        pts[int(w)] = float(x.pts - y.pts)
        starts[int(w)] = _dstarts(x, y)
    return out, pts, starts


def move_plan(inputs: av.MondayInputs, manager: str, p: av.Priced) -> dict:
    """The roster plan a priced move's grid weeks are priced on (grid_all's):
    known_for with its follow-up drop and the activation step, on `inputs`."""
    w1, w2 = inputs.horizon
    step = av.activation_step(inputs, manager)
    return av._plan(inputs, av.known_for(p.move, w1, p.followup_drop, w2, step=step))


def base_grid_plan(inputs: av.MondayInputs, manager: str, weeks: Sequence[int]) -> dict:
    """GD1: standing pat's roster on the grid's weeks -- the plan the win %
    compares every move with (advice_v2._plan, without the manager's own plan
    steps: the same base on every stage) -- as advice_v2.grid_rosters'
    {week: [active, il]}. advice_latest.json carries it per manager
    (goals "plan_grid"); each option carries its own plan as a diff to it."""
    return av.grid_rosters(av._plan(inputs, prior=False), manager, weeks)


def grid_plan_diff(inputs: av.MondayInputs, manager: str, P: dict, weeks: Sequence[int]) -> dict:
    """GD1 (Nick 12-21: the grid and the win % "must come from the same plan"):
    plan P's roster on the grid's weeks against base_grid_plan's, as
    advice_v2.roster_diff's {str(week): {"a+", "a-", "i+", "i-"}}: what the
    hub's grid applies for this move, every return and activation drop at
    every window included (the 12-21 case: a returner kept in his IL slot on
    the grid through a week the win % had him back)."""
    if not weeks:
        return {}
    return av.roster_diff(base_grid_plan(inputs, manager, weeks), av.grid_rosters(P, manager, weeks))


def _dstarts(x: "WeekDraws", y: "WeekDraws") -> Optional[float]:
    """The expected lineup starts change in one week (None: not simulated)."""
    return None if x.starts is None or y.starts is None else float(x.starts - y.starts)


def with_grid(gp: GoalPriced, inputs: av.MondayInputs, manager: str, grid: Sequence[int], settings,
              opponents, ties) -> GoalPriced:
    from dataclasses import replace as _replace
    if not grid:
        return gp
    g, gpts, gst = grid_all(inputs, manager, gp.priced, grid, settings, opponents, ties)
    P = move_plan(inputs, manager, gp.priced)
    pg = grid_plan_diff(inputs, manager, P, grid)
    facts = av.plan_facts(inputs, manager, P, (gp.priced.followup_drop,)) if av.real_on(inputs) else {}
    return _replace(gp, grid=g, grid_pts=gpts, grid_starts=gst, plan_grid=pg, facts=facts)


def noise(gp: GoalPriced) -> bool:
    """A move within the noise of standing pat on the goal's own number: its
    target is under advice_v2.FLAT_WIN, so goal_key ranks it on points
    (the plan's own FLAT rule). It may still qualify (on points) and be listed."""
    return abs(gp.target) < av.FLAT_WIN


def pair_se(a: GoalPriced, b: GoalPriced, goal: Goal) -> Optional[float]:
    """AR2 s.4: the standard error of a.target - b.target, two moves priced on
    the same inputs with the same draws (keyed common random numbers), so the
    difference is paired draw by draw. Rest of season: the title change's
    per-draw arrays (advice_v2.Priced.rs_draws: the horizon weeks' draws and
    the later weeks' long-run draws, their variances summed); a wins goal:
    each goal week's per-draw win difference, the weeks' variances summed (as
    gain() does). None when the draws are not there."""
    var = 0.0
    if goal.target == "rs_title":
        ra, rb = a.priced.rs_draws, b.priced.rs_draws
        if ra is None or rb is None:
            return None
        for x, y in zip(ra, rb):
            if len(x) == len(y):
                d = np.asarray(x) - np.asarray(y)
                var += float(d.var(ddof=1)) / len(d) if len(d) > 1 else 0.0
            else:                       # (different simulation counts: not paired)
                var += float(np.var(x, ddof=1)) / len(x) + float(np.var(y, ddof=1)) / len(y)
        return math.sqrt(var)
    if goal.target == "wins":
        n = 0
        for w in goal.weeks:
            x, y = a.weeks.get(int(w)), b.weeks.get(int(w))
            if x is None or y is None or x.wins is None or y.wins is None:
                continue
            d = x.wins - y.wins
            var += float(d.var(ddof=1)) / len(d) if len(d) > 1 else 0.0
            n += 1
        return math.sqrt(var) if n else None
    if is_bracket(goal):                                  # AB1: the per-draw target, paired
        if a.draws is None or b.draws is None or len(a.draws) != len(b.draws):
            return None
        return _se(np.asarray(a.draws) - np.asarray(b.draws))
    return None


def near_top(options: Sequence[GoalPriced], goal: Goal, z: float) -> list:
    """AR2 s.4, "within the noise of #1": for each option, whether its target
    is within z paired standard errors (pair_se) of option 1's. Option 1 is
    never marked; an option with no paired draws is not marked."""
    out = []
    for k, g in enumerate(options):
        if k == 0:
            out.append(False)
            continue
        se = pair_se(options[0], g, goal)
        out.append(se is not None and (options[0].target - g.target) <= float(z) * se)
    return out


@dataclass(frozen=True)
class GoalPlan:
    goal: Goal
    manager: str
    steps: tuple               # GoalPriced, in order
    stop: str                  # adds | cap | pat | hold | no_adds | hidden
    note: str = ""
    # AR1 s.1a: the first step's top qualifying moves (GoalPriced, best first; options[0] is
    # steps[0]); closest: the ranking's top when nothing qualifies (the stop line's "closest
    # move"), else None
    options: tuple = ()
    closest: Optional[GoalPriced] = None
    # AR2: every move the first step priced (move_id), so price_all's union knows what is missing,
    # and those it priced only because the union listed them
    priced_ids: frozenset = frozenset()
    union_ids: frozenset = frozenset()
    # AR4: the first step's whole ranking (GoalPriced, best first): the packages' seeds
    ranked: tuple = field(default=(), compare=False, repr=False)


def plan_goal(inputs: av.MondayInputs, manager: str, goal: Goal, settings: av.Settings,
              opponents, ties, max_steps: Optional[int] = None, balanced: Optional[av.Plan] = None,
              grid: Sequence[int] = (), options_n: int = 0, extra: Sequence[av.Move] = (),
              title: Optional["TitleScreen"] = None) -> GoalPlan:
    """The goal's plan: steps like advice_v2.plan_for (each after the one before).
    In order (11-25): a hold blocks every move ("hold"); then no adds left this
    week ("no_adds": the card shows Balanced's own "No adds left" line, never
    the noise line); then a goal with no matchup ("hidden"); then the steps.
    AR1: options_n > 0 keeps the first step's top options_n QUALIFYING moves
    from the same ranking (the same key, lock and last-add bar; options[0] is
    step 1), and grid (the grid's weeks) gives every step and option its
    win-chance change in each (grid_changes, on the inputs it was priced on)."""
    if balanced is not None and balanced.held:
        return GoalPlan(goal, manager, (), "hold", "a returner kept in IL this week blocks every move")
    if inputs.managers[manager].adds_left <= 0:
        return GoalPlan(goal, manager, (), "no_adds", "no adds left this week")
    if not matched(goal, opponents):
        return GoalPlan(goal, manager, (), "hidden", "no matchup in the goal's weeks")
    st = inputs.managers[manager]
    limit = st.adds_left if max_steps is None else min(st.adds_left, int(max_steps))
    cur, steps, stop = inputs, [], "pat"
    options, closest, ids, uids, ranked0 = (), None, frozenset(), frozenset(), ()
    while len(steps) < limit:
        # AR2: the union's moves are the first step's (moves of these inputs); later steps screen alone
        ranked, bar = rank_goal(cur, manager, goal, settings, opponents, ties,
                                extra=(extra if not steps else ()), title=title, reprice=not steps)
        top = ranked[0] if ranked and av.qualifies(goal_key(ranked[0]), bar) else None
        if not steps:
            ranked0 = tuple(ranked)
            ids = frozenset(move_id(g.priced.move) for g in ranked)
            uids = frozenset(move_id(g.priced.move) for g in ranked if g.union)
            qual = [g for g in ranked if av.qualifies(goal_key(g), bar)][:max(0, int(options_n))]
            if top is not None and qual and qual[0] is not top:
                raise AssertionError(f"{manager} {goal.key}: option 1 is not the plan's step 1")
            options = tuple(with_grid(g, cur, manager, grid, settings, opponents, ties) for g in qual)
            if top is None and ranked:
                closest = with_grid(ranked[0], cur, manager, grid, settings, opponents, ties)
        if top is None:
            stop = "pat"
            break
        steps.append(options[0] if (not steps and options) else
                     with_grid(top, cur, manager, grid, settings, opponents, ties))
        if len(steps) >= limit:
            stop = "adds" if len(steps) >= st.adds_left else "cap"
            break
        cur = av.apply_step(cur, manager, top.priced, first=len(steps) == 1)
    return GoalPlan(goal, manager, tuple(steps), stop, options=options, closest=closest, priced_ids=ids,
                    union_ids=uids, ranked=ranked0)


# =============================================================================
# against Balanced: the noise bar and the cost
# =============================================================================

def plan_known(inputs: av.MondayInputs, manager: str, moves: Sequence[av.Priced]) -> dict:
    """A plan's steps as known moves (advice_v2.plan_total's encoding)."""
    w1, w2 = inputs.horizon
    step = av.activation_step(inputs, manager)
    return av.merge_known(*[av.known_for(p.move, w1, p.followup_drop, w2, step=step if k == 0 else None)
                            for k, p in enumerate(moves)])


def _adds(moves) -> list:
    return [p.move.add for p in moves]


def compare(inputs: av.MondayInputs, manager: str, gplan: GoalPlan, balanced: av.Plan,
            settings: av.Settings, opponents, ties, rules: NoiseRules, first_only: bool = False) -> dict:
    """The goal's plan against Balanced's: vs_balanced ("same" | "different" |
    "noise" | "hidden" | "hold"), the target gain over Balanced with its SE
    and the bar, and the cost (goal - Balanced) week by week, in title odds,
    adds, and roster weeks held. first_only (AP1): one step against one step, each
    from its own start: `inputs` is the goal's (a held start's carries its origin)
    and Balanced's the one its first step was chosen on."""
    goal = gplan.goal
    if gplan.stop in ("hidden", "hold", "no_adds"):
        return {"vs_balanced": gplan.stop, "note": gplan.note}
    first = int(inputs.horizon[0])
    g_moves = [s.priced for s in gplan.steps]
    b_moves = [] if balanced is None or balanced.held else [s.priced for s in balanced.steps]
    b_inputs = inputs
    if first_only:
        b_moves = [] if balanced is None or balanced.held else [s.priced for s in balanced.out_steps[:1]]
        b_inputs = inputs.origin or inputs
        if balanced is not None and balanced.kept and balanced.held_inputs is not None:
            b_inputs = balanced.held_inputs
    if (b_inputs.origin is None) == (inputs.origin is None) and [(p.move.kind, p.move.add, p.move.drop, p.move.to_il) for p in g_moves] == \
            [(p.move.kind, p.move.add, p.move.drop, p.move.to_il) for p in b_moves]:
        return {"vs_balanced": "same" if b_moves else "noise", "gain": 0.0, "se": 0.0,
                "bar": None, "cost": None}
    Pg = av._plan(inputs, plan_known(inputs, manager, g_moves)) if g_moves else av.pat_plan(inputs)
    Pb = av._plan(b_inputs, plan_known(b_inputs, manager, b_moves)) if b_moves else av.pat_plan(inputs)
    # every week from the move's first through the goal's last, and Balanced's horizon
    # (a Week N goal still shows what it costs week N + 1)
    last = max([int(w) for w in goal.weeks] + [int(w) for w in inputs.weeks()])
    span = list(range(first, last + 1))
    missing = [w for w in span if w not in inputs.world._weeks]
    if missing:
        raise GoalError(f"the goal's weeks {missing} are not in the world's schedule")
    gw = plan_weeks(inputs, manager, Pg, span, settings, opponents, ties)
    bw = plan_weeks(inputs, manager, Pb, span, settings, opponents, ties)
    b0 = av._price_base(inputs, manager, settings)
    mg, mb = av._measure(inputs, manager, settings, b0, Pg), av._measure(inputs, manager, settings, b0, Pb)
    cfg = inputs.drop_config
    title = None if cfg is None or not cfg.rs_weight else (mg["dT_rs"] - mb["dT_rs"]) / cfg.rs_weight
    if goal.target == "wins":
        g, se, _pts = gain(gw, bw, goal.weeks)
    elif goal.target == "rs_title":
        if title is None:
            raise GoalError("Rest of season needs the stakes (drop_config.rs_weight)")
        # the horizon weeks' paired sim noise, at the regular-season stake per win
        _g, se_h, _p = gain(gw, bw, [w for w in inputs.weeks() if w in gw])
        lev = [av._leverage_parts(inputs, manager, w)[0] / cfg.rs_weight for w in inputs.weeks()]
        g, se = title, se_h * (max(lev) if lev else 0.0)
    elif is_bracket(goal):                                # AB1: the race's change, goal against Balanced
        g, _pts, per = bracket_target(bracket_values(inputs, manager, goal), gw, bw)
        se = _se(per) or 0.0
    else:
        raise GoalNotPriced(goal.key)
    bar = rules.bar(goal, first, se)
    weeks_cost = []
    for w in span:
        x, y = gw[w], bw[w]
        d = None if x.wins is None or y.wins is None else float((x.wins - y.wins).mean())
        weeks_cost.append({"week": w, "dwp": d, "dpts": round(x.pts - y.pts, 2),
                           "in_goal": w in goal.weeks, "days": len(inputs.world.dates(w))})
    held = None
    if not goal.near and g_moves:
        held = max(0, int(min(goal.weeks)) - first)
    cost = {"weeks": weeks_cost, "title_odds": title, "adds": len(g_moves), "adds_balanced": len(b_moves),
            "holds_weeks": held}
    if g > bar:
        verdict = "different"
    else:
        verdict = "same" if b_moves else "noise"
    return {"vs_balanced": verdict, "gain": g, "se": se, "bar": bar, "cost": cost}


# =============================================================================
# AG3a's chat-claim inputs: the GM's "claim week N" (gm_price). MN1: Advice no
# longer prices claims (plan_claim and compare_claim retired with its claim weeks)
# =============================================================================

def balanced_known(inputs: av.MondayInputs, manager: str, balanced: Optional[av.Plan]) -> dict:
    """Balanced's plan for the manager as known moves, as Balanced priced it:
    its steps at its own window (plan_known), or its hold (H54: the returners
    kept in IL at this window only), each with the base mid-week decision held
    (advice_v2._hold_midweek, as every priced plan carries it). {} when
    Balanced stands pat: the plan as it stands is then the baseline."""
    if balanced is None:
        return {}
    if balanced.held:
        step = av.activation_step(inputs, manager)
        if step is None:
            raise GoalError(f"{manager}: Balanced keeps a returner in IL and the plan has no activation step")
        known = av.hold_one_known(inputs, manager, step)
    else:
        moves = [s.priced for s in balanced.steps]
        known = plan_known(inputs, manager, moves) if moves else {}
    return av._hold_midweek(inputs, known) if known else {}


def claim_inputs(inputs: av.MondayInputs, manager: str, balanced: Optional[av.Plan], week: int, adds_left: int,
                 opponents: Mapping[str, Mapping[int, Optional[str]]], ties: Mapping) -> av.MondayInputs:
    """The chat move's inputs pointed at week `week` (K) for `manager`: the
    module docstring's "A CLAIM WEEK'S PRICING". opponents: {manager: {week:
    opponent or None}} for every manager over (K, K+1); ties: {(manager,
    week): tie value}; adds_left: his adds left in week K-1 as things stand.
    The simulation cache and the stand-ins are the run's own (the same roster
    in the same week is the same draws); the valuation contexts are this
    call's (its rosters differ). RAISES (GoalError) on a week at or before the
    move's first, a week off the schedule, or a ledger move of his already
    known at week K's window or later."""
    from dataclasses import replace
    K, w1 = int(week), int(inputs.horizon[0])
    if K <= w1:
        raise GoalError(f"a claim week ({K}) is after the move's first week ({w1})")
    if K not in inputs.world._weeks:
        raise GoalError(f"week {K} is not in the world's schedule")
    if manager in inputs.prior:
        raise GoalError(f"{manager}: claim_inputs starts from the run's inputs, not a plan step's")
    base_known = inputs.plan.args.get("known") or {}
    late = sorted(int(w) for w, by in base_known.items() if int(w) >= K and manager in by)
    if late:
        raise GoalError(f"{manager}: the ledger already has a move of his at week {late[0]}'s window; a week-{K} "
                        "claim cannot be priced on top of it")
    kb = balanced_known(inputs, manager, balanced)
    spec = av.PlanSpec({**inputs.plan.args, "known": av.merge_known(base_known, kb)})
    Pb = spec.plan()
    if K not in Pb or (K - 1) not in Pb:
        raise GoalError(f"the roster plan has no week {K - 1} or {K}: a week-{K} claim has no window")
    stand = av.PlanSpec.standins(Pb)
    hz = (K, K + 1 if (K + 1) in inputs.world._weeks and (K + 1) in Pb else None)
    weeks = [w for w in hz if w is not None]
    states, projections = {}, dict(inputs.projections)
    for m, st0 in inputs.managers.items():
        v = Pb[K - 1][m]
        active, il = list(v["active"]), list(v["il"])
        if m == manager:
            # Balanced's own follow-up at week K's window (an IL move's returner comes back and
            # its follow-up drop goes), applied to the roster the window opens on, as the plan does
            e = (kb.get(K) or {}).get(m) or {}
            for n in e.get("il_place") or []:
                active.remove(n)
                il.append(n)
            for n in e.get("drop") or []:
                (il if n in il else active).remove(n)
            active += [n for n in e.get("add") or []]
            for n in e.get("il_activate") or []:
                il.remove(n)
                active.append(n)
            il += [n for n in e.get("add_il") or []]          # AR3: a stash joins in an IL slot
        names = active + il
        for n in names:
            if n in stand:
                projections[n] = stand[n]
        missing = [n for n in names if n not in projections]
        if missing:
            # a pending claim's add can be spelled two ways: the ledger's ("Nickeil
            # Alexander-Walker", the run's projections) and Yahoo's in the plan ("N.
            # Alexander-Walker"). Resolve through PlayerIndex before refusing (11-29).
            from .data_loader import PlayerIndex
            pidx = PlayerIndex(dict(projections))
            for n in missing:
                v = pidx.get(n)
                if v is not None:
                    projections[n] = v
            missing = [n for n in names if n not in projections]
        if missing:
            raise GoalError(f"{m}'s week-{K - 1} roster in the plan has no projection for {missing}")
        joined = {n for n in names if n not in st0.keep and (n in stand or n in st0.joining
                                                             or n not in st0.all_names())}
        if m not in opponents or any(w not in opponents[m] for w in weeks):
            raise GoalError(f"{m}: no opponent given for weeks {weeks} (None means no matchup)")
        states[m] = av.ManagerState(m, tuple(active), tuple(il), st0.active_capacity, st0.il_capacity,
                                    int(adds_left) if m == manager else 0,
                                    {n: c for n, c in st0.keep.items() if n in names},
                                    {w: opponents[m][w] for w in weeks}, None, frozenset(joined))
    rostered = {n for st in states.values() for n in st.roster()}
    pool = tuple(n for n in inputs.pool if n not in rostered)
    actives = [n for st in states.values() for n in st.active]
    tie_value = dict(inputs.tie_value)
    for m in states:
        for w in weeks:
            if (m, w) in ties:
                tie_value[(m, w)] = float(ties[(m, w)])
    out = replace(inputs, horizon=hz, kind=av.CHAT, managers=states, projections=projections, pool=pool,
                  il_eligible=av.chat_il_eligible(actives, projections, K), tie_value=tie_value, plan=spec,
                  prior={}, locked={}, far=True, _ctx={})
    out.check()
    return out


# =============================================================================
# AR1: Balanced's options and its steps' grid weeks
# =============================================================================

def balanced_entry(inputs: av.MondayInputs, manager: str, adv: "av.Advice", grid: Sequence[int],
                   options_n: int, settings: av.Settings, opponents: Mapping[int, Optional[str]],
                   ties: Mapping[int, float], move_dict) -> dict:
    """Balanced's chip (AR1 s.1a/s.1b), numbers only: "options" -- step 1's
    ranking's top options_n qualifying moves (advice_v2.Recommendation.
    qualifying: the same key, lock and last-add bar; option 1 is the plan's
    step 1, asserted), "steps" -- each plan step's grid weeks (on the inputs
    it was chosen on, Plan.stages), and "closest" (the ranking's top when no
    move qualifies). Each with dwp_grid, its win-chance change in each grid
    week (grid_changes: the goals' own pricing, so a move's week reads the
    same under every chip) and noise (Priced.flat(): within the noise of
    standing pat). A plan that holds a returner in IL (H54) or has no adds
    left lists no options (the page shows the plan's own state)."""
    pl = adv.plan
    out = {"options": [], "steps": [], "closest": None}
    if pl is None or pl.held or inputs.managers[manager].adds_left <= 0:
        return out
    rec = pl.steps[0].rec if pl.steps else adv.rec
    stage0 = pl.stages[0] if pl.stages else inputs

    def one(p, inp, rank=None):
        d = move_dict(p)
        g, gpts, gst = grid_all(inp, manager, p, grid, settings, opponents, ties)
        d["plan_grid"] = grid_plan_diff(inp, manager, move_plan(inp, manager, p), grid)     # GD1
        d.update({"noise": bool(p.flat()),
                  "dwp_grid": {str(w): _r(v) for w, v in sorted(g.items())},
                  "dpts_grid": {str(w): _r(v, 3) for w, v in sorted(gpts.items())},
                  "dstarts_grid": {str(w): _r(v, 3) for w, v in sorted(gst.items())}})
        if rank is not None:
            d["rank"] = rank
        return d
    qual = [p for _s, p in rec.qualifying()][:max(0, int(options_n))]
    if pl.steps and qual and qual[0] is not pl.steps[0].priced:
        raise AssertionError(f"{manager} balanced: option 1 is not the plan's step 1")
    out["options"] = [one(p, stage0, i) for i, p in enumerate(qual, 1)]
    for k, s_ in enumerate(pl.steps):
        src = out["options"][0] if k == 0 and out["options"] else one(s_.priced, pl.stages[k])
        out["steps"].append({"step": k + 1, "dwp_grid": src["dwp_grid"], "dpts_grid": src["dpts_grid"],
                             "dstarts_grid": src["dstarts_grid"]})
    if not qual and rec.ranked:
        out["closest"] = one(rec.ranked[0][1], stage0)
    return out


# =============================================================================
# AR4: packages -- "adds to use" (claude/HANDOFF_AR4_ADDS_TO_USE_2026-12-08.md)
# =============================================================================
#
# Nick, 12-08: "What if, you as the manager, could tell advice how many of your
# adds you want to use, then it gives you different recommendations based off
# that?" For Balanced and the near goals (PackageRules.goals), for k = 2 up to
# the adds left in the goal's budget week, the top options_n PACKAGES of k
# moves, each PRICED AS ONE: the roster plan rebuilt with all k moves at the
# window (the activation step with the first, as a plan's step 1 carries it;
# each IL move's follow-up drop chosen on the roster after the moves before it,
# as a plan's later step is priced), against standing pat -- so two adds filling
# the same open day are counted once. k = 1 is the goal's own options, unchanged.
#
# THE SEARCH (screen, then price, as a single move is chosen):
#   pool    the goal's own priced moves (its ranking: finalists and AR2's union),
#           best first, then the screen's best single moves (candidate_moves on
#           the horizon), PackageRules.pool in all. The handoff's "best ~8 single
#           moves" alone found no legal pair on 12-08's state: every one of
#           Hayden's top 8 dropped the same player (AR4_RESULT s.2).
#   screen  every pair of the pool that is legal at a glance (distinct adds and
#           drops, the roster and IL slots) by its static roster's points on the
#           goal's screen (advice_v2.screen_total: the screen candidate_moves
#           ranks single moves by); k = 3: the best PackageRules.extend pairs,
#           each extended by every single;
#   complements  the moves that go WITH a move are often not the best on their
#           own (12-08: the plan's step 2, "+Braun -Acuff", re-screened after
#           "+Sharpe -Thompson", beat every pair of a 24-single pool): for each of
#           the goal's two best k = 1 options -- and for k = 3 the best pair --
#           the screen is run again on the roster after it (apply_step, then
#           candidate_moves) and its best PackageRules.complements next moves
#           make packages with it, as the plan's own later steps are found;
#   price   every legal combination of the goal's k = 1 options, the
#           complements' packages (and the plan's steps when there are k), then
#           the screen's best, until PackageRules.priced more are priced in full;
#   rank    by the goal's own number (its key: a target under FLAT_WIN ranks on
#           points); a package must beat standing pat; AR2's noise mark (near_top)
#           on the wins goals, as their k = 1 options carry it.
# LEGAL TOGETHER (package_chain): the plan's own rules, step by step -- each move
# applied with advice_v2.apply_step (the roster and IL slots, a stash's open slot)
# after the checks recommend makes on a later step (no move undoes an earlier one:
# a drop, IL placement or follow-up of a player an earlier move added, placed or
# locked; no claimed player), and the roster plan must accept the whole set.
# THE WEAK LAST ADD: a package of k whose number beats the best package of k - 1
# by less than the last add's bar (advice_v2.Settings.last_add_bar, in the goal's
# units: _last_add_bar) is flagged with that gain ("worth keeping it?").

# MN1: "week:1" / "week:2" are Wk N+1 / Wk N+2 (moves made now; AG3a's "claim:1" / "claim:2" retired)
PACKAGE_GOAL_KEYS = ("balanced", "next", "next2", "next3", "week:1", "week:2")


@dataclass(frozen=True)
class PackageRules:
    """config advice.packages (AR4; every key required)."""
    on: bool
    goals: tuple          # chips with the selector (PACKAGE_GOAL_KEYS)
    pool: int             # single moves the package screen combines
    extend: int           # k >= 3: the screen's best (k-1)-packages extended by each single
    priced: int           # packages priced in full per k (best by the screen)
    complements: int      # per top option (and best package): the screen's best next moves after it

    @staticmethod
    def from_config(cfg: dict = None) -> "PackageRules":
        if cfg is None:
            from .data_loader import _LEAGUE_CONFIG as cfg
        g = ((cfg or {}).get("advice") or {}).get("packages")
        if not isinstance(g, dict):
            raise GoalError("config advice.packages is missing: the \"adds to use\" packages cannot be read")
        if not isinstance(g.get("on"), bool):
            raise GoalError(f"config advice.packages.on must be true or false, not {g.get('on')!r}")
        goals = g.get("goals")
        if not isinstance(goals, list) or not goals or any(x not in PACKAGE_GOAL_KEYS for x in goals) \
                or len(set(goals)) != len(goals):
            raise GoalError(f"config advice.packages.goals must be a list of distinct keys from "
                            f"{list(PACKAGE_GOAL_KEYS)}, not {goals!r}")
        vals = {}
        for k in ("pool", "extend", "priced", "complements"):
            v = g.get(k)
            if not (isinstance(v, int) and not isinstance(v, bool) and v >= 1):
                raise GoalError(f"config advice.packages.{k} must be an integer >= 1, not {v!r}")
            vals[k] = v
        return PackageRules(g["on"], tuple(goals), vals["pool"], vals["extend"], vals["priced"], vals["complements"])

    def wants(self, goal: "Goal", first_week: int) -> bool:
        """Whether the goal's chip gets packages (the near goals' own keys; Wk
        N+1 / Wk N+2 as week:1 / week:2, their weeks after the move's first)."""
        if not self.on:
            return False
        if goal.key == "balanced":
            return "balanced" in self.goals
        if goal.in_grid:
            return f"week:{int(goal.weeks[0]) - int(first_week)}" in self.goals
        return goal.near and goal.key in self.goals


@dataclass(frozen=True)
class Package:
    """k moves priced as one (AR4)."""
    moves: tuple                    # advice_v2.Move, in the order they are applied
    followups: tuple                # each move's follow-up drop (None: none), on the roster before it
    target: float                   # the goal's number (Balanced: RECOMMENDED's score)
    pts: float                      # the goal weeks' points change (Balanced: the horizon's)
    key: tuple                      # the ranking key
    screen: float = 0.0             # the static roster's screen points (the search's order)
    weeks: dict = field(default_factory=dict)       # {week: WeekDraws} (a wins goal's weeks)
    base: dict = field(default_factory=dict)
    grid: dict = field(default_factory=dict)
    grid_pts: dict = field(default_factory=dict)
    priced: Optional[av.Priced] = field(default=None, compare=False, repr=False)  # Balanced: measured as one
    stash: tuple = ()               # per move (back_week, standin_week): advice_v2.stash_weeks on the package's plan
    grid_starts: dict = field(default_factory=dict)  # MN1: {grid week: the expected starts change}
    plan_grid: dict = field(default_factory=dict)    # GD1: the package's plan on the grid's weeks (grid_plan_diff)
    facts: dict = field(default_factory=dict)        # AP1: advice_v2.plan_facts of the package's plan (real plans)

    @property
    def ids(self) -> tuple:
        return tuple(move_id(mo) for mo in self.moves)


def _static_roster(R: Sequence[str], moves: Sequence[av.Move]) -> list:
    """The active roster after the moves, as the screen counts it (a stash's
    add sits in IL and scores nothing; an IL swap's drop is the IL occupant)."""
    r = list(R)
    for mo in moves:
        for x in (mo.drop, mo.to_il):
            if x and x in r:
                r.remove(x)
        if mo.kind != "il_stash":
            r.append(mo.add)
    return r


def _glance(moves: Sequence[av.Move], st: av.ManagerState, R: Sequence[str], IL: Sequence[str]) -> bool:
    """Legal at a glance: distinct adds, nobody out twice, no add also out, and
    the active and IL slots hold (package_chain decides)."""
    adds = [mo.add for mo in moves]
    outs = [x for mo in moves for x in (mo.drop, mo.to_il) if x]
    if len(set(adds)) != len(adds) or len(set(outs)) != len(outs) or set(adds) & set(outs):
        return False
    active = len(R) + sum(1 for mo in moves if mo.kind != "il_stash") - sum(1 for x in outs if x in R)
    il = len(IL) + sum(1 for mo in moves if av.il_player(mo)) - sum(1 for mo in moves if mo.drop and mo.drop in IL)
    return active <= st.active_capacity and il <= st.il_capacity


def package_chain(inputs: av.MondayInputs, manager: str, moves: Sequence[av.Move],
                  settings: av.Settings) -> Optional[tuple]:
    """THE LEGALITY OF A PACKAGE: (each move's follow-up drop) when the moves
    are legal together, else None. Each move is applied in turn with
    advice_v2.apply_step (the plan's own step: the activation step with the
    first; the roster and IL slots; a stash's open slot; one add each), after
    the checks advice_v2.recommend makes on a later step: no move drops or
    places in IL a player an earlier one added, placed or locked, none adds a
    player already gone or claimed in the chat, and an IL move's follow-up drop
    (chosen on the roster before it, advice_v2._followup) is neither locked nor
    a protected keeper."""
    st0 = inputs.managers[manager]
    if len(moves) > st0.adds_left:
        return None
    prot = av.protected_for(inputs, manager, settings)
    step = av.activation_step(inputs, manager)
    cur, fus, gone = inputs, [], set()
    for i, mo in enumerate(moves):
        lock = cur.locked.get(manager, frozenset())
        if mo.manager != manager or mo.add not in cur.pool or mo.add in inputs.reserved or mo.add in gone:
            return None
        if (mo.drop and (mo.drop in lock or mo.drop in prot)) or (mo.to_il and mo.to_il in lock):
            return None
        if i == 0 and step and (mo.drop in step["back"] or mo.drop in step["drops"]
                                or mo.add in step["drops"] or mo.to_il in step["back"]):
            return None
        fu = None
        if av.il_player(mo):
            try:
                fu, _fs = av._followup(cur, manager, mo)
            except (ValueError, KeyError, AssertionError):
                return None
        if fu is not None and (fu in lock or fu in prot):
            return None
        stub = av.Priced(mo, (0.0, 0.0), (None, None), (0.0, 0.0), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, fu)
        try:
            cur = av.apply_step(cur, manager, stub, first=i == 0)
        except (AssertionError, ValueError, KeyError):
            return None
        fus.append(fu)
        if mo.drop:
            gone.add(mo.drop)
    return tuple(fus)


def package_known(inputs: av.MondayInputs, manager: str, moves: Sequence[av.Move], followups: Sequence) -> dict:
    """The package as the roster plan's known moves: plan_known's encoding (the
    activation step with the first move; each follow-up at the next window)."""
    w1, w2 = inputs.horizon
    step = av.activation_step(inputs, manager)
    return av.merge_known(*[av.known_for(mo, w1, fu, w2, step=step if k == 0 else None)
                            for k, (mo, fu) in enumerate(zip(moves, followups))])


def price_package(inputs: av.MondayInputs, manager: str, goal: "Goal", moves: Sequence[av.Move],
                  followups: Sequence, settings: av.Settings, opponents: Mapping[int, Optional[str]],
                  ties: Mapping[int, float], grid: Sequence[int] = (), memo: Optional[dict] = None,
                  screen: float = 0.0) -> Optional[Package]:
    """The package priced as one against standing pat (the plan as it stands),
    on the goal's own number: a wins goal's win-chance change over its weeks
    (plan_weeks and gain, as price_goal prices a move); Balanced's RECOMMENDED
    score, the package measured as one (advice_v2._measure against
    advice_v2._price_base, as advice_v2.price measures a move). With grid, each
    grid week's win-chance and points change (grid_both's pricing). One move is
    exactly that move as its goal prices it. None when the roster plan refuses
    the set (it is not legal together)."""
    memo = {} if memo is None else memo
    try:
        P = av._plan(inputs, package_known(inputs, manager, moves, followups))
    except (ValueError, KeyError, AssertionError):
        return None
    w1 = int(inputs.horizon[0])
    stash = tuple(av.stash_weeks(P, manager, mo, w1) for mo in moves)
    bk = ("plan0", id(inputs), manager)
    if bk not in memo:
        memo[bk] = av.pat_plan(inputs)
    P0 = memo[bk]

    def base_weeks(ws):
        out = {}
        for w in ws:
            k = ("base", id(inputs), manager, int(w))
            if k not in memo:
                memo[k] = plan_weeks(inputs, manager, P0, [int(w)], settings, opponents, ties)[int(w)]
            out[int(w)] = memo[k]
        return out
    pp, wk, base = None, {}, {}
    if goal.target == "balanced":
        pk = ("price_base", id(inputs), manager)
        if pk not in memo:
            memo[pk] = av._price_base(inputs, manager, settings)
        b = memo[pk]
        r = av._measure(inputs, manager, settings, b, P)
        # (AP1: a held start with no add is a plan of no move; it is measured the same way)
        mo0 = moves[0] if moves else av.Move(manager, "hold", "")
        pp = av.Priced(mo0, r["dwp"], b["wp_base"], r["dpts"], r["dstarts"], r["dT_horizon"], r["dT_later"],
                       r["dpts_later"], b["lbar"], followups[0] if followups else None, r["by_week"], r["dT_rs"],
                       r["dT_po"], rs_draws=r["rs_draws"])
        w = av.weighting_for(inputs, manager, av.RECOMMENDED)      # V5: his team status, if he set one
        target, pts = w.score(pp), float(sum(pp.dpts))
        key = av.rank_key(w, pp)
    elif goal.target == "wins":
        wk = plan_weeks(inputs, manager, P, goal.weeks, settings, opponents, ties)
        base = base_weeks(goal.weeks)
        target, _se, pts = gain(wk, base, goal.weeks)
        key = (target if abs(target) >= av.FLAT_WIN else 0.0, pts)
    else:
        raise GoalError(f"the {goal.key} goal has no packages (single moves only)")
    g, gpts, gst, pg = {}, {}, {}, {}
    if grid:
        pg = grid_plan_diff(inputs, manager, P, grid)                  # GD1: the package's plan on the grid
        mine = plan_weeks(inputs, manager, P, grid, settings, opponents, ties)
        bw = base_weeks(grid)
        for w in grid:
            x, y = mine[int(w)], bw[int(w)]
            g[int(w)] = None if x.wins is None or y.wins is None else float((x.wins - y.wins).mean())
            gpts[int(w)] = float(x.pts - y.pts)
            gst[int(w)] = _dstarts(x, y)
    return Package(tuple(moves), tuple(followups), float(target), float(pts), key, float(screen), wk, base,
                   g, gpts, pp, stash, grid_starts=gst, plan_grid=pg,
                   facts=av.plan_facts(inputs, manager, P, followups) if av.real_on(inputs) else {})


def _out_key(mo: av.Move) -> tuple:
    """How a move makes room: its drop and IL placement (an open spot or a
    stash: its kind)."""
    return (mo.drop, mo.to_il, None if (mo.drop or mo.to_il) else mo.kind)


def package_pool(seeds: Sequence[av.Move], screened: Sequence[av.Move], n: int) -> list:
    """The singles the search combines, n in all, each once: the goal's own
    priced moves first (seeds, best first; up to half the pool), then, in turn,
    the next best move of each way of making room (a drop, an IL placement, an
    open spot), seeds before the screen's -- a package needs a different drop
    for each add, and the screen's best singles mostly share the cheapest
    drop (12-08: every one of Hayden's top 8 dropped the same player)."""
    out, seen = [], set()

    def push(mo):
        if len(out) < int(n) and move_id(mo) not in seen:
            seen.add(move_id(mo))
            out.append(mo)
    for mo in list(seeds)[:max(1, int(n) // 2)]:
        push(mo)
    groups: dict = {}
    for mo in list(seeds) + list(screened):
        groups.setdefault(_out_key(mo), []).append(mo)
    i, longest = 0, max((len(v) for v in groups.values()), default=0)
    while len(out) < int(n) and i < longest:
        for v in groups.values():
            if i < len(v):
                push(v[i])
        i += 1
    return out


def package_sig(moves: Sequence[av.Move]) -> tuple:
    """What a package does to the roster: who comes in (to the roster, or
    straight to IL), who goes out, who goes to IL. Two packages with the same
    signature are the same package (+A -X, +B -Y is +A -Y, +B -X): the search
    keeps the first."""
    return (tuple(sorted(mo.add for mo in moves if mo.kind != "il_stash")),
            tuple(sorted(mo.add for mo in moves if mo.kind == "il_stash")),
            tuple(sorted(mo.drop for mo in moves if mo.drop)),
            tuple(sorted(mo.to_il for mo in moves if mo.to_il)))


def _order_moves(moves, rank: Mapping[tuple, int]) -> tuple:
    """A package's moves in pool order (best single first): the activation step
    rides with the first, each follow-up is chosen after the ones before."""
    return tuple(sorted(moves, key=lambda mo: rank[move_id(mo)]))


def complements(inputs: av.MondayInputs, manager: str, moves: Sequence[av.Move], settings: av.Settings, n: int,
                memo: dict) -> list:
    """The screen's best n next moves after `moves` (applied with
    package_chain's steps): candidate_moves on the roster after them, as a
    plan's later step is screened (the horizon's screen). [] when the moves
    are not legal together or no add is left."""
    key = ("comp", id(inputs), manager, tuple(move_id(m_) for m_ in moves), int(n))
    if key in memo:
        return memo[key]
    out = []
    fus = package_chain(inputs, manager, moves, settings)
    if fus is not None and inputs.managers[manager].adds_left > len(moves):
        cur = inputs
        for i, (mo, fu) in enumerate(zip(moves, fus)):
            stub = av.Priced(mo, (0.0, 0.0), (None, None), (0.0, 0.0), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, fu)
            cur = av.apply_step(cur, manager, stub, first=i == 0)
        have = {move_id(m_) for m_ in moves}
        out = [mo for mo in av.honest_stash(cur, manager, av.candidate_moves(cur, manager, settings))
               if move_id(mo) not in have][:int(n)]
    memo[key] = out
    return out


def search_packages(inputs: av.MondayInputs, manager: str, goal: "Goal", settings: av.Settings,
                    opponents: Mapping[int, Optional[str]], ties: Mapping[int, float], rules: PackageRules, *,
                    k_max: int, seeds: Sequence[av.Move], anchors: Sequence[Sequence[av.Move]] = (),
                    grid: Sequence[int] = (), n: int = 3, memo: Optional[dict] = None,
                    stats: Optional[dict] = None) -> dict:
    """{k: [Package, best first, at most n]} for k = 2 .. k_max (the module
    section's SEARCH). seeds: the goal's own ranking's moves, best first;
    anchors: move lists always priced when legal (the goal's plan steps)."""
    from itertools import combinations
    memo = {} if memo is None else memo
    out = {}
    if k_max < 2:
        return out
    st = inputs.managers[manager]
    R, IL, _back = av.after_step(st, av.activation_step(inputs, manager))
    ck = ("screened", id(inputs), manager)
    if ck not in memo:
        memo[ck] = av.honest_stash(inputs, manager, av.candidate_moves(inputs, manager, settings))
    pool = package_pool(seeds, memo[ck], rules.pool)
    rank = {move_id(mo): i for i, mo in enumerate(pool)}
    for mo in [m_ for a in anchors for m_ in a]:
        if move_id(mo) not in rank:
            rank[move_id(mo)] = len(rank)
    sw = None if goal.target == "balanced" else [int(w) for w in goal.weeks]
    base_pts = av.screen_total(inputs, settings, R, sw)[0]

    def scr(moves):
        k = ("screen", id(inputs), manager, None if sw is None else tuple(sw),
             tuple(sorted(move_id(m_) for m_ in moves)))
        if k not in memo:
            memo[k] = av.screen_total(inputs, settings, _static_roster(R, moves), sw)[0] - base_pts
        return memo[k]
    opts = [mo for mo in seeds[:3]]
    prev, best_prev = None, []
    for k in range(2, int(k_max) + 1):
        if k == 2:
            combos = [c for c in combinations(pool, 2) if _glance(c, st, R, IL)]
        else:
            ext = sorted(prev, key=lambda c: -scr(c))[:rules.extend]
            seen, combos = set(), []
            for c in ext:
                for mo in pool:
                    cc = tuple(c) + (mo,)
                    sig = tuple(sorted(move_id(m_) for m_ in cc))
                    if move_id(mo) in {move_id(x) for x in c} or sig in seen or not _glance(cc, st, R, IL):
                        continue
                    seen.add(sig)
                    combos.append(cc)
        prev = combos
        heads = [(a,) for a in opts[:2]] if k == 2 else [tuple(p.moves) for p in best_prev[:1]]
        import time as _time
        t0 = _time.perf_counter()
        comp = [h + (b,) for h in heads for b in complements(inputs, manager, h, settings, rules.complements, memo)]
        if stats is not None:
            stats["complements_s"] = round(stats.get("complements_s", 0.0) + _time.perf_counter() - t0, 2)
        for c in comp:
            for mo in c:
                if move_id(mo) not in rank:
                    rank[move_id(mo)] = len(rank)
        # AP1: on a held start the best sets that drop nobody are always priced (nobody_dropped)
        free = [] if inputs.origin is None else sorted(
            (c for c in combos if not any(mo.drop for mo in c)), key=lambda c: -scr(c))[:2]
        must = free + [c for c in combinations(opts, k) if _glance(c, st, R, IL)] + \
               [tuple(a) for a in anchors if len(a) == k and _glance(a, st, R, IL)] + \
               [c for c in comp if len(c) == k and _glance(c, st, R, IL)]
        order = must + sorted(combos, key=lambda c: (-scr(c), tuple(sorted(move_id(m_) for m_ in c))))
        priced, seen, n_must = [], set(), len(must)
        for i, c in enumerate(order):
            if i >= n_must and sum(1 for p in priced if not p[1]) >= rules.priced:
                break
            mv_ = _order_moves(c, rank)
            sig = package_sig(mv_)
            if sig in seen:
                continue
            seen.add(sig)
            pk_ = ("pkg", id(inputs), manager, goal.key, tuple(move_id(m_) for m_ in mv_))
            if pk_ not in memo:
                fus = package_chain(inputs, manager, mv_, settings)
                memo[pk_] = None if fus is None else price_package(
                    inputs, manager, goal, mv_, fus, settings, opponents, ties, grid, memo, screen=scr(mv_))
            if memo[pk_] is not None:
                priced.append((memo[pk_], i < n_must))
            if stats is not None:
                stats["tried"] = stats.get("tried", 0) + 1
        good = [p for p, _m in priced if av.qualifies(p.key, 0.0)]
        good.sort(key=lambda p: (-p.key[0], -p.key[1], p.ids))
        best_prev = good
        out[k] = good[:max(0, int(n))]
        if inputs.origin is not None and not any(nobody_dropped("hold", p.moves) for p in out[k]):
            out[k] += [p for p in good if nobody_dropped("hold", p.moves)][:1]
        if stats is not None:
            stats.setdefault("priced", {})[k] = len(priced)
            stats.setdefault("screened", {})[k] = len(combos)
    return out


def weak_adds(packs: Mapping[int, Sequence[Package]], k1_best: Optional[float], bar: float) -> dict:
    """{k: [the gain over the best package of k - 1 when it is under the bar,
    else None] per package} -- the weak last add. k1_best: the goal's option
    1's number (None: no option, nothing to compare with)."""
    out, best = {}, {1: k1_best}
    for k in sorted(packs):
        best[k] = packs[k][0].target if packs[k] else None
    for k in sorted(packs):
        b = best.get(k - 1)
        out[k] = [None if b is None or (p.target - b) >= bar else float(p.target - b) for p in packs[k]]
    return out


def package_dict(pk: Package, rank: int, *, near: bool, weak: Optional[float], bar: float,
                 title_odds=None) -> dict:
    """One package as advice_latest.json carries it (numbers only): each move
    (its kind, players, follow-up drop, a stash's weeks), the goal's number
    (target, target_pts), noise, near_top, the grid weeks' changes and the weak
    last add."""
    moves = []
    for mo, fu, (bw, sw) in zip(pk.moves, pk.followups, pk.stash or [(None, None)] * len(pk.moves)):
        moves.append({"kind": mo.kind, "add": mo.add, "drop": mo.drop, "to_il": mo.to_il, "followup_drop": fu,
                      "describe": mo.describe(), "back_week": bw, "standin_week": sw})
    d = {"k": len(pk.moves), "rank": int(rank), "moves": moves, "target": _r(pk.target),
         "target_pts": _r(pk.pts, 3), "noise": abs(pk.target) < av.FLAT_WIN if pk.priced is None
         else bool(pk.priced.flat()), "near_top": bool(near),
         "dwp_grid": {str(w): _r(v) for w, v in sorted(pk.grid.items())},
         "dpts_grid": {str(w): _r(v, 3) for w, v in sorted(pk.grid_pts.items())},
         "dstarts_grid": {str(w): _r(v, 3) for w, v in sorted(pk.grid_starts.items())},
         "dstarts_weeks": {str(w): _r(_dstarts(x, pk.base[w]), 3) for w, x in sorted(pk.weeks.items())
                           if w in pk.base},
         "screen": _r(pk.screen, 3),
         "weak": None if weak is None else {"gain": _r(weak), "bar": _r(bar)}}
    if pk.grid:
        d["plan_grid"] = pk.plan_grid          # GD1
    if pk.facts:
        d.update(pk.facts)                     # AP1: start, held, open, next
    if pk.priced is not None:
        d["score"] = _r(pk.target)
        d["title_odds"] = None if title_odds is None else _r(title_odds(pk.priced))
        d["dwp"] = [_r(x) for x in pk.priced.dwp]
    return d


def packages_entry(inputs: av.MondayInputs, manager: str, goal: "Goal", settings: av.Settings,
                   opponents, ties, rules: PackageRules, *, k_max: int, seeds: Sequence[av.Move],
                   anchors=(), k1_best: Optional[float], grid: Sequence[int] = (), n: int = 3,
                   z: Optional[float] = None, memo: Optional[dict] = None, title_odds=None) -> dict:
    """A chip's packages (AR4): {"k_max", "by_k": {"2": [package dict], ...},
    "stats", "seconds"}. k_max: the adds left in the goal's budget week (< 2:
    no packages; the selector shows 1 alone, or nothing with none left)."""
    import time as _time
    t0 = _time.perf_counter()
    stats = {}
    packs = search_packages(inputs, manager, goal, settings, opponents, ties, rules, k_max=k_max, seeds=seeds,
                            anchors=anchors, grid=grid, n=n, memo=memo, stats=stats)
    bar = max(0.0, _last_add_bar(goal, inputs, manager, settings)) if goal.target == "wins" \
        else max(0.0, settings.last_add_bar)
    weak = weak_adds(packs, k1_best, bar)
    by_k = {}
    for k, ps in sorted(packs.items()):
        marks = near_top(ps, goal, z) if (z is not None and goal.target == "wins") else [False] * len(ps)
        by_k[str(k)] = [{**package_dict(p, i, near=mk, weak=w, bar=bar, title_odds=title_odds), **faint(goal, p.weeks, p.base, z)}
                        for i, (p, mk, w) in enumerate(zip(ps, marks, weak[k]), 1)]
    return {"k_max": int(max(0, k_max)), "by_k": by_k, "stats": stats,
            "seconds": round(_time.perf_counter() - t0, 2)}


# =============================================================================
# every goal for every manager (the run's goals pass; advice_live calls it)
# =============================================================================

def _r(x, k=6):
    return None if x is None else round(float(x), k)


def faint(goal: Goal, weeks: Mapping, base: Mapping, z: Optional[float]) -> dict:
    """{"faint": True} when a wins goal's number is within z paired standard errors of standing pat's: the hub greys it
    (Nick, 12-31: two decimals, without looking surer than it is). {} otherwise, and for every other goal."""
    if z is None or goal.target != "wins" or not weeks:
        return {}
    g, se, _pts = gain(weeks, base, goal.weeks)
    return {"faint": True} if abs(g) < float(z) * se else {}


def cost_dict(cost: Optional[dict]) -> Optional[dict]:
    if cost is None:
        return None
    return {"weeks": [{**w, "dwp": _r(w["dwp"])} for w in cost["weeks"]], "title_odds": _r(cost["title_odds"]),
            "adds": cost["adds"], "adds_balanced": cost["adds_balanced"], "holds_weeks": cost["holds_weeks"]}


def option_dict(gp: GoalPriced, move_dict, rank: Optional[int] = None, near: bool = False) -> dict:
    """One option (AR1 s.1a) or plan step's numbers: the move's dict, the goal's
    number (target, target_pts), noise (within the noise of standing pat),
    near_top (AR2: within the noise of option 1) and the grid weeks'
    win-chance changes (dwp_grid; AR1 s.1b)."""
    d = move_dict(gp.priced)
    d.update({"target": _r(gp.target), "target_pts": _r(gp.pts, 3), "noise": noise(gp),
              "near_top": bool(near),
              "dwp_grid": {str(w): _r(v) for w, v in sorted(gp.grid.items())},
              "dpts_grid": {str(w): _r(v, 3) for w, v in sorted(gp.grid_pts.items())},
              # MN1: the expected starts change, the grid's weeks and the goal's own (same draws)
              "dstarts_grid": {str(w): _r(v, 3) for w, v in sorted(gp.grid_starts.items())},
              "dstarts_weeks": {str(w): _r(_dstarts(x, gp.base[w]), 3) for w, x in sorted(gp.weeks.items())
                                if w in gp.base}})
    if gp.grid:
        d["plan_grid"] = gp.plan_grid          # GD1: the move's plan on the grid (base_grid_plan + this)
    if gp.facts:
        d.update(gp.facts)                     # AP1: start, held, open, next
    if rank is not None:
        d["rank"] = rank
    return d


def entry(goal: Goal, gplan: GoalPlan, cmp: dict, move_dict, z: Optional[float] = None) -> dict:
    """One manager's goal, as advice_latest.json's goals carry it: numbers only
    (advice_live adds the strings). move_dict(priced) -> the move's dict
    (advice_live._move_dict's), so a goal's step reads like Balanced's.
    AR1: "options" (the first step's top moves, option 1 = step 1), each
    step's and option's "dwp_grid", and "closest" (the stop line's move).
    AR2: z (config advice.goals.noise_z) marks the options within the noise of
    option 1 (near_top); "screen" says how many moves the first step priced
    and how many of them only the union brought."""
    steps = []
    for k, s in enumerate(gplan.steps, 1):
        d = option_dict(s, move_dict)
        d.update({"step": k,
                  "weeks": {str(w): _r(None if x.wins is None else float(x.wins.mean()), 6)
                            for w, x in sorted(s.weeks.items())},
                  # S2: each goal week's change against standing pat (the card's Win % rows);
                  # "weeks" above is the plan's win chance itself, not a change
                  "dwp_weeks": {str(w): _r(v) for w, v in week_changes(s).items()}})
        steps.append(d)
    marks = near_top(gplan.options, goal, z) if z is not None else [False] * len(gplan.options)
    options = [{**option_dict(g, move_dict, i, near=mk), **faint(goal, g.weeks, g.base, z)}
               for i, (g, mk) in enumerate(zip(gplan.options, marks), 1)]
    return {"key": goal.key, "target": goal.target, "vs_balanced": cmp["vs_balanced"],
            "plan": steps, "stop": gplan.stop, "note": gplan.note or cmp.get("note") or "",
            "gain": _r(cmp.get("gain")), "se": _r(cmp.get("se")), "bar": _r(cmp.get("bar")),
            "cost": cost_dict(cmp.get("cost")), "options": options,
            "closest": None if gplan.closest is None else option_dict(gplan.closest, move_dict),
            "screen": {"priced": len(gplan.priced_ids), "union": len(gplan.union_ids),
                       "union_in_options": sum(1 for g in gplan.options if g.union)}}


def balanced_moves(adv: Optional["av.Advice"], inputs: av.MondayInputs, manager: str, options_n: int) -> list:
    """The moves Balanced lists for the manager (AR1's options: step 1's
    ranking's top options_n qualifying), for price_all's union. [] when it
    holds, has no adds or no plan."""
    pl = None if adv is None else adv.plan
    if pl is None or pl.held or inputs.managers[manager].adds_left <= 0:
        return []
    rec = pl.steps[0].rec if pl.steps else adv.rec
    return [p.move for _s, p in rec.qualifying()][:max(0, int(options_n))]


def price_all(inputs: av.MondayInputs, balanced: Mapping[str, "av.Advice"], goals: Sequence[Goal],
              settings: av.Settings, opponents: Mapping[str, Mapping[int, Optional[str]]],
              ties: Mapping, rules: NoiseRules, move_dict, max_steps: Optional[int] = None,
              grid: Sequence[int] = (), options_n: int = 0, grid_goals=None,
              title: Optional["TitleScreen"] = None, union: bool = True,
              packages: Optional["PackageRules"] = None) -> dict:
    """{manager: {goal key: entry, or {"error": ...}}} for every goal except
    Balanced (its plan is the top level). ONE goal failing for ONE manager is
    recorded there and the rest go on (the goals are soft: Balanced never
    depends on them). A goal not priced yet (GoalNotPriced) is recorded as
    {"not_priced": reason}. ties: {(manager, week): tie value}.
    MN1 (Nick, 12-10): every goal is a lens on the SAME moves, made now on
    this horizon with this week's adds -- one inputs, one simulation cache
    (advice_v2._scores memoises every (manager, roster, IL, week)), so a move
    two chips list is simulated once and reads the same under both. No claim
    weeks (AG3a's retired).
    AR1: options_n (config advice.options_n) options per goal; grid (the grid's
    weeks) priced for every step and option of the goals grid_goals(goal) says
    (None: every goal). A goal without its grid weeks shows dashes there.
    AR2, THE UNION (union=True): per manager, Rest of season is priced LAST,
    with every move Balanced's options and every other goal lists as options
    in this run added to its finalists; then each near goal is priced again
    with that union and Rest of season's options when they hold a move it did
    not price. title: config advice.title_screen (read when None and Rest of
    season is priced). Every entry's options carry near_top (rules.z).
    AR4, packages (config advice.packages, PackageRules; None or off: none):
    each chip PackageRules.wants gets "packages" (packages_entry: k = 2 up to
    the run's adds left), after the union pass; Balanced's are out[manager]
    ["balanced"]["packages"] (price_all makes no other Balanced entry). One
    chip's packages failing is recorded there ({"error"}) and the rest go on."""
    import time as _time
    out = {}
    if title is None and any(g.target == "rs_title" for g in goals):
        title = TitleScreen.from_config()
    if av.real_on(inputs):                       # AP1: both starts, the cap, one step a goal
        return price_all_real(inputs, balanced, goals, settings, opponents, ties, rules, move_dict, grid=grid,
                              options_n=options_n, grid_goals=grid_goals, title=title, union=union,
                              packages=packages)
    for m in sorted(inputs.managers):
        bal = balanced[m].plan
        o = dict(opponents[m])
        tv = {w: float(ties.get((m, w), 0.5)) for w in o}
        out[m] = {}
        plans = {}

        def one(g, extra=()):
            t0 = _time.perf_counter()
            gp = None
            try:
                g0, g = g, yardstick(g, inputs, m)
                gg = grid if (grid_goals is None or grid_goals(g)) else ()
                gp = plan_goal(inputs, m, g, settings, o, tv, max_steps=max_steps, balanced=bal, grid=gg,
                               options_n=options_n, extra=extra, title=title)
                c = compare(inputs, m, gp, bal, settings, o, tv, rules)
                e = entry(g, gp, c, move_dict, z=rules.z)
                if g.target != g0.target:
                    e["title_out"] = title_out(inputs, m)
            except GoalNotPriced as ex:
                e = {"key": g.key, "not_priced": str(ex)}
            except Exception as ex:                     # noqa: BLE001 -- recorded, never stops the run
                e = {"key": g.key, "error": f"{type(ex).__name__}: {ex}"}
            e["seconds"] = round(_time.perf_counter() - t0, 2)
            return e, gp

        todo = [g for g in goals if g.key != "balanced"]
        ros = [g for g in todo if g.target == "rs_title"] if union else []
        for g in [g for g in todo if g not in ros]:
            out[m][g.key], plans[g.key] = one(g)
        if not union:
            if packages is not None and packages.on:
                _packages_pass(inputs, m, goals, balanced[m], plans, out[m], packages, settings, o, tv, rules,
                               move_dict, grid, grid_goals, options_n)
            continue
        # AR2 s.2: the union -- Balanced's options and every other goal's
        seen, U = set(), []
        made_now = [balanced_moves(balanced[m], inputs, m, options_n)] + [
            [x.priced.move for x in plans[g.key].options] for g in todo
            if g not in ros and plans.get(g.key) is not None]
        for mv_list in made_now:
            for mo in mv_list:
                if move_id(mo) not in seen:
                    seen.add(move_id(mo))
                    U.append(mo)
        for g in ros:
            out[m][g.key], plans[g.key] = one(g, extra=tuple(U))
            if plans[g.key] is not None:
                for x in plans[g.key].options:
                    if move_id(x.priced.move) not in seen:
                        seen.add(move_id(x.priced.move))
                        U.append(x.priced.move)
        # the near goals again, when the union holds a move they did not price
        for g in [g for g in todo if g.near and plans.get(g.key) is not None]:
            gp = plans[g.key]
            if gp.stop in ("hidden", "hold", "no_adds") or all(move_id(mo) in gp.priced_ids for mo in U):
                continue
            s0 = out[m][g.key].get("seconds") or 0.0
            out[m][g.key], plans[g.key] = one(g, extra=tuple(U))
            out[m][g.key]["seconds"] = round(s0 + (out[m][g.key].get("seconds") or 0.0), 2)
            out[m][g.key]["union_pass"] = True
        if packages is not None and packages.on:
            _packages_pass(inputs, m, goals, balanced[m], plans, out[m], packages, settings, o, tv, rules,
                           move_dict, grid, grid_goals, options_n)
    return out


def _packages_pass(inputs: av.MondayInputs, m: str, goals: Sequence[Goal], adv, plans: dict,
                   out_m: dict, rules_p: PackageRules, settings: av.Settings, o, tv, rules: NoiseRules,
                   move_dict, grid, grid_goals, options_n: int) -> None:
    """AR4: every wanted chip's packages for manager m (price_all's last pass),
    sharing one memo (a package listed under Balanced, Wk N and Wks N-N+1 is
    planned and simulated once). Every chip's packages spend the run's adds
    left (MN1: moves made now only)."""
    first = int(inputs.horizon[0])
    memo = {}
    gg_of = lambda g: grid if (grid_goals is None or grid_goals(g)) else ()       # noqa: E731
    title = lambda pp: move_dict(pp).get("title_odds")                           # noqa: E731
    bal_goal = Goal("balanced", "Balanced", "", tuple(w for w in inputs.horizon if w is not None), NEAR,
                    "balanced")
    left = int(inputs.managers[m].adds_left)
    if rules_p.wants(bal_goal, first):
        pl = None if adv is None else adv.plan
        e = {"k_max": 0, "by_k": {}}
        try:
            if pl is not None and not pl.held and left > 0:
                rec = pl.steps[0].rec if pl.steps else adv.rec
                qual = rec.qualifying()
                e = packages_entry(inputs, m, bal_goal, settings, o, tv, rules_p, k_max=left,
                                   seeds=[p.move for _s, p in rec.ranked],
                                   anchors=[[s_.priced.move for s_ in pl.steps]] if len(pl.steps) >= 2 else [],
                                   k1_best=float(qual[0][0]) if qual else None, grid=gg_of(bal_goal),
                                   n=options_n, z=None, memo=memo, title_odds=title)
        except Exception as ex:                          # noqa: BLE001 -- soft, like every goal
            e = {"k_max": 0, "by_k": {}, "error": f"{type(ex).__name__}: {ex}"}
        out_m["balanced"] = {"packages": e}
    for g in goals:
        if g.key == "balanced" or not rules_p.wants(g, first) or g.key not in out_m:
            continue
        ent, gp = out_m[g.key], plans.get(g.key)
        e = {"k_max": 0, "by_k": {}}
        try:
            if gp is not None and gp.stop not in ("hidden", "hold", "no_adds") and "error" not in ent:
                if left > 0:
                    e = packages_entry(inputs, m, g, settings, o, tv, rules_p, k_max=left,
                                       seeds=[x.priced.move for x in gp.ranked],
                                       anchors=[[s_.priced.move for s_ in gp.steps]] if len(gp.steps) >= 2 else [],
                                       k1_best=float(gp.options[0].target) if gp.options else None,
                                       grid=gg_of(g), n=options_n, z=rules.z, memo=memo, title_odds=title)
                else:
                    e = {"k_max": left, "by_k": {}}
        except Exception as ex:                          # noqa: BLE001 -- soft
            e = {"k_max": 0, "by_k": {}, "error": f"{type(ex).__name__}: {ex}"}
        ent["packages"] = e


# =============================================================================
# AP1: real plans -- both starts, "adds to use" as the cap (config real_plans "on")
# =============================================================================
#
# Nick, 12-21 (claude/ADVICE_REAL_PLANS_2026-12-21.md): "advice should tell you what to do" -- a complete
# plan with real names. For every goal the hub can show, the same search runs from each START
# (advice_v2.held_start): the returner activated now, and the returner held in IL to the next window (only
# when keep_offer allows it). Everything is measured against standing pat's plan (the plain activation),
# so the two compare directly, and the best wins, whichever start it came from.
#   options   the goal's single moves, both starts' in one ranking; when a start that has a qualifying move
#             is not in the top options_n, its best is listed after them (he sees both compared);
#   "adds to use": the list under 1 holds the held start with no add and the single moves; under 2 or 3 the
#             plans of EXACTLY that many (Nick 12-25: "No point in repeating the same suggestions"; until
#             then a cap, so 2 repeated 1's). A smaller plan that ranks above the list's best is named in
#             "fewer", never listed again. Holds, activations, IL placements and
#             swaps cost no add. A plan says how many active spots it leaves open (advice_v2.plan_facts).
# THE TIME: a goal prices one step per start (its second step fed nothing the page shows), and the hidden
# far weeks price the first start only; a manager with nobody to hold pays for one start.

STARTS = ("now", "hold")


def _start_ranks(order) -> list:
    """[(start, x)] sorted best first by each x's key; level plans keep the plain activation first."""
    return sorted(order, key=lambda t: (-t[2][0], -t[2][1], STARTS.index(t[0]), t[3]))


def cap_list(rows: Sequence[tuple], n: int, also: Sequence = ()) -> list:
    """The best n of rows [(start, x, key, id)], then the best of each start with none among them, and the
    best row each of `also` (a test on a row) accepts when none listed passes it: the plans the best were
    compared with, in rank order."""
    order = _start_ranks(rows)
    out = order[:max(0, int(n))]
    for want in [lambda t, s_=s_: t[0] == s_ for s_ in STARTS] + list(also):
        if out and not any(want(t) for t in out):
            other = next((t for t in order if want(t)), None)
            if other is not None:
                out.append(other)
    return [(t[0], t[1]) for t in _start_ranks(out)]


def nobody_dropped(start: str, moves: Sequence[av.Move]) -> bool:
    """Nick's plan of 12-21: the returner held, two adds or more, nobody dropped at this window (the players
    out go into the free IL slots)."""
    return start == "hold" and len(moves) >= 2 and not any(mo.drop for mo in moves)


def merge_goal(goal: "Goal", plans: Mapping[str, "GoalPlan"], n: int) -> tuple:
    """(the goal's one GoalPlan, the start its first step comes from)."""
    from dataclasses import replace as _replace
    rows = [(s_, x, goal_key(x), move_id(x.priced.move)) for s_, gp in plans.items() for x in gp.options]
    if not rows:
        best = max(plans, key=lambda s_: (goal_key(plans[s_].closest) if plans[s_].closest else (-math.inf, 0.0),
                                          s_ == "now"))
        return plans[best], best
    best = _start_ranks(rows)[0][0]
    gp = plans[best]
    return _replace(gp, options=tuple(x for _s, x in cap_list(rows, n)),
                    priced_ids=frozenset().union(*[p.priced_ids for p in plans.values()]),
                    union_ids=frozenset().union(*[p.union_ids for p in plans.values()])), best


def capped_entry(starts: Mapping[str, av.MondayInputs], manager: str, goal: "Goal", settings: av.Settings,
                 opponents, ties, rules: PackageRules, *, k_max: int, seeds: Mapping[str, Sequence[av.Move]],
                 anchors: Mapping[str, Sequence] = None, grid: Sequence[int] = (), n: int = 3,
                 z: Optional[float] = None, memo: Optional[dict] = None, title_odds=None) -> dict:
    """packages_entry from every start (cap_list): by_k["1"] the best plans of at most one add, by_k["2"] ..
    by_k[k_max] the best of exactly k (Nick 12-25). "fewer": {k: the adds of the best smaller plan} where
    that plan ranks above everything listed under k, or nothing is. A plan of k adds that beats the best
    smaller one by less than the last add's bar is flagged as before."""
    import time as _time
    t0 = _time.perf_counter()
    stats, memo = {}, {} if memo is None else memo
    bar = max(0.0, _last_add_bar(goal, starts["now"], manager, settings)) if goal.target == "wins" \
        else max(0.0, settings.last_add_bar)
    found = []                                              # (start, Package)
    for s_, inp in starts.items():
        one = {}
        if s_ == "hold":
            none = price_package(inp, manager, goal, (), (), settings, opponents, ties, grid, memo)
            if none is not None and none.key[0] > settings.hold_bar:
                found.append((s_, none))
        for mo in list(seeds.get(s_) or ())[:max(1, int(n))]:
            fus = package_chain(inp, manager, (mo,), settings)
            p = None if fus is None else price_package(inp, manager, goal, (mo,), fus, settings, opponents, ties,
                                                       grid, memo)
            # with one add left it must clear the last add's bar, as the single options do
            if p is not None and av.qualifies(p.key, bar if int(k_max) == 1 else 0.0):
                one[p.ids] = p
        found += [(s_, p) for p in one.values()]
        packs = search_packages(inp, manager, goal, settings, opponents, ties, rules, k_max=k_max,
                                seeds=seeds.get(s_) or (), anchors=(anchors or {}).get(s_) or (), grid=grid,
                                n=max(1, int(n)), memo=memo, stats=stats)
        found += [(s_, p) for ps in packs.values() for p in ps]
    by_k, fewer = {}, {}
    for k in range(1, int(k_max) + 1):
        rows = [(s_, p, p.key, p.ids) for s_, p in found
                if (len(p.moves) == k if k > 1 else len(p.moves) <= 1)]
        if k > 1:
            small = [(s_, p, p.key, p.ids) for s_, p in found if len(p.moves) < k]
            top = _start_ranks(rows + small)[:1]
            if top and len(top[0][1].moves) < k:
                fewer[str(k)] = len(top[0][1].moves)
        shown = cap_list(rows, n, also=(lambda t: nobody_dropped(t[0], t[1].moves),))
        ps = [p for _s, p in shown]
        # the last add's worth is against the best smaller plan of the SAME start
        less = {s_: max((p.target for x, p in found if x == s_ and len(p.moves) < k), default=None) for s_ in starts}
        marks = near_top(ps, goal, z) if (z is not None and goal.target == "wins") else [False] * len(ps)
        by_k[str(k)] = []
        for i, ((s_, p), mk) in enumerate(zip(shown, marks), 1):
            weak = (float(p.target - less[s_]) if len(p.moves) == k and k > 1 and less[s_] is not None
                    and (p.target - less[s_]) < bar else None)
            d = package_dict(p, i, near=mk, weak=weak, bar=bar, title_odds=title_odds)
            if faint(goal, p.weeks, p.base, z):
                d["faint"] = True
            by_k[str(k)].append(d)
    return {"k_max": int(max(0, k_max)), "by_k": by_k, "fewer": fewer, "stats": stats, "cap": True,
            "starts": list(starts), "seconds": round(_time.perf_counter() - t0, 2)}


def balanced_options(inputs: av.MondayInputs, manager: str, adv: "av.Advice", grid: Sequence[int], options_n: int,
                     settings: av.Settings, opponents, ties, move_dict) -> dict:
    """balanced_entry with both starts (AP1): the single moves of the run's own ranking and the held
    start's, in one ranking by RECOMMENDED's key."""
    out = {"options": [], "steps": [], "closest": None}
    pl = adv.plan
    if pl is None or pl.held or inputs.managers[manager].adds_left <= 0:
        return out
    recs = balanced_recs(inputs, adv)

    def one(p, inp, rank=None):
        d = move_dict(p)
        g, gpts, gst = grid_all(inp, manager, p, grid, settings, opponents, ties)
        P = move_plan(inp, manager, p)
        d["plan_grid"] = grid_plan_diff(inp, manager, P, grid)
        d.update({"noise": bool(p.flat()), "dwp_grid": {str(w): _r(v) for w, v in sorted(g.items())},
                  "dpts_grid": {str(w): _r(v, 3) for w, v in sorted(gpts.items())},
                  "dstarts_grid": {str(w): _r(v, 3) for w, v in sorted(gst.items())}})
        d.update(av.plan_facts(inp, manager, P, (p.followup_drop,)))
        if rank is not None:
            d["rank"] = rank
        return d
    wt = av.weighting_for(inputs, manager, av.RECOMMENDED)
    rows = [(s_, (p, inp), av.rank_key(wt, p), move_id(p.move)) for s_, (inp, rec) in recs.items()
            for _sc, p in rec.qualifying()]
    out["options"] = [one(p, inp, i) for i, (_s, (p, inp)) in enumerate(cap_list(rows, options_n), 1)]
    for k, s_ in enumerate(pl.out_steps):
        inp = (pl.held_stages if pl.kept and pl.held_inputs is not None else pl.stages)[k]
        src = one(s_.priced, inp)
        out["steps"].append({"step": k + 1, **{x: src[x] for x in ("dwp_grid", "dpts_grid", "dstarts_grid")}})
    if not rows:
        near = [(s_, (rec.ranked[0][1], inp), av.rank_key(wt, rec.ranked[0][1]), move_id(rec.ranked[0][1].move))
                for s_, (inp, rec) in recs.items() if rec.ranked]
        if near:
            p, inp = _start_ranks(near)[0][1]
            out["closest"] = one(p, inp)
    return out


def balanced_recs(inputs: av.MondayInputs, adv: "av.Advice") -> dict:
    """{start: (its inputs, its first ranking)} of a manager's Balanced plan."""
    pl = adv.plan
    now = pl.steps[0].rec if pl.steps else (adv.rec if adv.rec is not pl.held_rec else None)
    out = {} if now is None else {"now": (inputs, now)}
    if pl.held_inputs is not None and pl.held_rec is not None:
        out["hold"] = (pl.held_inputs, pl.held_rec)
    return out


def price_all_real(inputs: av.MondayInputs, balanced: Mapping[str, "av.Advice"], goals: Sequence[Goal],
                   settings: av.Settings, opponents, ties: Mapping, rules: NoiseRules, move_dict, *,
                   grid: Sequence[int] = (), options_n: int = 0, grid_goals=None,
                   title: Optional["TitleScreen"] = None, union: bool = True,
                   packages: Optional["PackageRules"] = None) -> dict:
    """price_all with real plans on (the section's docstring): the same result shape, the union per start,
    the same soft failures."""
    import time as _time
    out = {}
    first = int(inputs.horizon[0])
    for m in sorted(inputs.managers):
        adv = balanced[m]
        bal = adv.plan
        o = dict(opponents[m])
        tv = {w: float(ties.get((m, w), 0.5)) for w in o}
        held = None if bal is None else bal.held_inputs
        both = {"now": inputs, **({"hold": held} if held is not None else {})}
        out[m], plans = {}, {}
        far = lambda g: not (g.near or g.in_grid or g.target != "wins")               # noqa: E731

        def one(g, U):
            t0 = _time.perf_counter()
            gps = {}
            try:
                gg = grid if (grid_goals is None or grid_goals(g)) else ()
                starts = {"now": inputs} if far(g) else both
                g0, g = g, yardstick(g, inputs, m)       # (Rest of season keeps both starts either way)
                for s_, inp in starts.items():
                    gps[s_] = plan_goal(inp, m, g, settings, o, tv, max_steps=1, balanced=bal, grid=gg,
                                        options_n=options_n, extra=tuple(U.get(s_) or ()), title=title)
                gp, best = merge_goal(g, gps, options_n)
                c = compare(starts[best], m, gp, bal, settings, o, tv, rules, first_only=True)
                e = entry(g, gp, c, move_dict, z=rules.z)
                if g.target != g0.target:
                    e["title_out"] = title_out(inputs, m)
            except GoalNotPriced as ex:
                e, gps = {"key": g.key, "not_priced": str(ex)}, None
            except Exception as ex:                     # noqa: BLE001 -- recorded, never stops the run
                e, gps = {"key": g.key, "error": f"{type(ex).__name__}: {ex}"}, None
            e["seconds"] = round(_time.perf_counter() - t0, 2)
            return e, gps

        todo = [g for g in goals if g.key != "balanced"]
        ros = [g for g in todo if g.target == "rs_title"] if union else []
        for g in [g for g in todo if g not in ros]:
            out[m][g.key], plans[g.key] = one(g, {})
        if union:
            U, seen = {s_: [] for s_ in both}, set()

            def add(s_, mo):
                if (s_, move_id(mo)) not in seen:
                    seen.add((s_, move_id(mo)))
                    U[s_].append(mo)
            if bal is not None and not bal.held and int(inputs.managers[m].adds_left) > 0:
                for s_, (_i, rec) in balanced_recs(inputs, adv).items():
                    for _sc, p in rec.qualifying()[:max(0, int(options_n))]:
                        add(s_, p.move)
            for g in todo:
                for s_, gp in (plans.get(g.key) or {}).items() if g not in ros else ():
                    for x in gp.options:
                        add(s_, x.priced.move)
            for g in ros:
                out[m][g.key], plans[g.key] = one(g, U)
                for s_, gp in (plans[g.key] or {}).items():
                    for x in gp.options:
                        add(s_, x.priced.move)
            for g in [g for g in todo if g.near and plans.get(g.key)]:
                gps = plans[g.key]
                if any(gp.stop in ("hidden", "hold", "no_adds") for gp in gps.values()) or \
                        all(move_id(mo) in gps[s_].priced_ids for s_ in gps for mo in U[s_]):
                    continue
                s0 = out[m][g.key].get("seconds") or 0.0
                out[m][g.key], plans[g.key] = one(g, U)
                out[m][g.key]["seconds"] = round(s0 + (out[m][g.key].get("seconds") or 0.0), 2)
                out[m][g.key]["union_pass"] = True
        if packages is None or not packages.on:
            continue
        # "adds to use": every wanted chip's capped lists, one memo (a plan two chips list is simulated once)
        memo, left = {}, int(inputs.managers[m].adds_left)
        gg_of = lambda g: grid if (grid_goals is None or grid_goals(g)) else ()       # noqa: E731
        title_of = lambda pp: move_dict(pp).get("title_odds")                        # noqa: E731
        bg = Goal("balanced", "Balanced", "", tuple(w for w in inputs.horizon if w is not None), NEAR, "balanced")
        # Balanced's own plan of each start is always one of the sets priced, on every chip
        anc = {} if bal is None else {s_: [[x.priced.move for x in st_]] for s_, st_ in
                                      (("now", bal.steps), ("hold", bal.held_steps)) if len(st_) >= 2}

        def packs(g, seeds, z):
            try:
                return capped_entry({s_: both[s_] for s_ in seeds}, m, g, settings, o, tv, packages, k_max=left,
                                    seeds=seeds, anchors=anc, grid=gg_of(g), n=options_n, z=z, memo=memo,
                                    title_odds=title_of)
            except Exception as ex:                      # noqa: BLE001 -- soft, like every goal
                return {"k_max": 0, "by_k": {}, "error": f"{type(ex).__name__}: {ex}"}
        if packages.wants(bg, first):
            e = {"k_max": 0, "by_k": {}}
            if bal is not None and not bal.held and left > 0:
                e = packs(bg, {s_: [p.move for _s, p in rec.ranked]
                               for s_, (_i, rec) in balanced_recs(inputs, adv).items()}, None)
            out[m]["balanced"] = {"packages": e}
        for g in goals:
            if g.key == "balanced" or not packages.wants(g, first) or g.key not in out[m]:
                continue
            gps, e = plans.get(g.key), {"k_max": 0, "by_k": {}}
            if gps and left > 0 and "error" not in out[m][g.key] and \
                    not any(gp.stop in ("hidden", "hold", "no_adds") for gp in gps.values()):
                e = packs(g, {s_: [x.priced.move for x in gp.ranked] for s_, gp in gps.items()}, rules.z)
            out[m][g.key]["packages"] = e
    return out
