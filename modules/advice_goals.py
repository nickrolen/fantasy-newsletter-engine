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
    semis      the semifinal series; finals the Playoff Championship (needs
    finals     the semi); cup the Cup. NOT PRICED YET: they need per-week
    cup        leverage on P(win the semifinal), P(Playoff Champion) and
               P(Cup winner) from the season pass (title_odds_run.stakes),
               which carries only the League Championship's and P(champion)'s
               today, and nothing for the Cup weeks. Their Goal is listed
               (target "semifinal" / "playoff_title" / "cup") and pricing one
               RAISES GoalNotPriced -- never a stand-in number.
    week:K     "Wk K": the win-chance change in week K against its scheduled
               opponent (target "wins" over (K,)); K from the move's first
               week + 1 through the last regular-season week.
    week:K, K = the move's first week + 1 or + 2 (AG3a, Nick 11-28): A CHAT-
               CLAIM PLAN, not a move made now (Goal.claim). A move for week K
               alone is a group-chat claim posted during week K-1: it joins
               the roster on week K's Monday (LEAGUE_RULES: a midweek claim
               takes effect the following Monday), so it costs nothing in the
               weeks before, and it uses one of week K-1's adds. Priced by the
               chat move's own pricer pointed at week K (claim_inputs, below):
               never a second pricer. Later single weeks stay "made now".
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

THE NOISE BAR (Part C.3). A goal shows a move different from Balanced's only
when its gain over BALANCED'S PLAN on the goal's own target clears
    bar = max(z x SE, floor + per_week x h)
SE is the comparison's own paired standard error at price_sims (each goal
week's per-draw win difference between the two plans, the weeks' variances
summed); h is the weeks from the move's first week to the goal's first week
(0 for the near goals). Below the bar: "same" (Balanced's plan stands) when
Balanced moves, "noise" (the standing-pat line) when it doesn't. The numbers
are config advice.goals (required; proposed in the mock doc, for Nick).

A CLAIM WEEK'S PRICING (AG3a). claim_inputs builds the chat move's inputs for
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
  price     plan_goal on those inputs with the goal's own target (week K's
            win chance): the same candidates, screen, finalists, plan rebuild,
            seed and common random numbers. A claim is a known move at week
            K's window, so every week before K is the baseline's, draw for
            draw (tests/test_ag3a_claim_weeks.py).
  noise     the plan's gain in week K over the baseline must clear the same
            bar (NoiseRules.bar, h = K - the move's first week): "claim" when
            it does, "noise" when not.
A claim plan may drop a player Balanced adds (a one-week pickup, then the
next): the baseline holds him in week K, so the claim's gain already nets him
out.

THE COST (Part C.4): the goal's plan minus Balanced's plan, in the card's
units, every week from the move's first week through the goal's last (the
in-between weeks included), the League Championship odds (always shown),
the adds each plan uses, and for a goal past the horizon the weeks a pickup
holds a roster spot before the goal's first week.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Mapping, Optional, Sequence

import numpy as np

from . import advice_v2 as av

NEAR, NIGHTLY = "move", "nightly"
BRACKET_TARGETS = {"semis": "semifinal", "finals": "playoff_title", "cup": "cup"}
# AG3a (Nick, 11-28: "I should be able to select for JUST week 8, or JUST week 9"): the
# single weeks right after the move's first week that are chat-claim plans. Later weeks
# stay "made now" (and hidden: advice.goals.far_public).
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
    claim: bool = False     # AG3a: week:K as a chat claim posted during week K-1 (joins K's Monday)

    @property
    def near(self) -> bool:
        return self.refresh == NEAR

    @property
    def claim_week(self) -> Optional[int]:
        """The week a claim goal's move joins (its one week); None otherwise."""
        return int(self.weeks[0]) if self.claim else None


def _chip_weeks(a: int, b: int) -> str:
    return f"Wk {a}" if a == b else f"Wks {a}\u2013{b}"


def goals_for(first_week: int, wk_dates: Mapping[int, Sequence], league_config: dict = None,
              join_day=None) -> list:
    """Every goal a move made now can play for, in the picker's order:
    Balanced, the seven ranges that are not passed (hub_v2.ranges.ranges, the
    same as Market's), then one week goal per week from first_week + 1
    through the last regular-season week. first_week: the move's first week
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
                        claim=(k - first) <= CLAIM_WEEKS))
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
        floor = self.title_floor if goal.target == "rs_title" else self.floor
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


def claim_weeks_public(cfg: dict = None) -> bool:
    """config advice.goals.claim_weeks_public (required, true or false): whether
    the chat-claim weeks' chips (the two single weeks after the move's first
    week; AG3a, Nick 11-28) are shown. Apart from far_public, which still
    hides the later single weeks."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    g = ((cfg or {}).get("advice") or {}).get("goals")
    if not isinstance(g, dict) or "claim_weeks_public" not in g:
        raise GoalError("config advice.goals.claim_weeks_public is missing (true or false)")
    v = g["claim_weeks_public"]
    if not isinstance(v, bool):
        raise GoalError(f"config advice.goals.claim_weeks_public must be true or false, not {v!r}")
    return v


def public(goal: "Goal", cfg: dict = None) -> bool:
    """Whether the hub shows the goal's chip: Balanced and the near goals
    always; Rest of season with ros_public; a chat-claim week with
    claim_weeks_public (AG3a); every other far goal (the later single weeks;
    Semifinals, Finals and Cup once priced) with far_public."""
    if goal.near:
        return True
    if goal.claim:
        return claim_weeks_public(cfg)
    return ros_public(cfg) if goal.key == "ros" else far_public(cfg)


# =============================================================================
# pricing a plan on any weeks
# =============================================================================

def _win_draws(mine: np.ndarray, theirs: np.ndarray, tie: float) -> np.ndarray:
    """Per draw: 1 a win, `tie` a tie, 0 a loss (advice_v2._win, unaveraged)."""
    return (mine > theirs).astype(float) + float(tie) * (mine == theirs)


@dataclass
class WeekDraws:
    """One plan in one week: the per-draw win indicator (None: no matchup) and
    the mean score."""
    week: int
    wins: Optional[np.ndarray]
    pts: float


def plan_weeks(inputs: av.MondayInputs, manager: str, P: dict, weeks: Sequence[int],
               settings: av.Settings, opponents: Mapping[int, Optional[str]],
               ties: Mapping[int, float]) -> dict:
    """{week: WeekDraws} for plan P (roster_plan.build's dict) over `weeks`,
    against each week's opponent on the plan WITHOUT the manager's own steps
    (advice_v2._price_base's rule), with the price's seed and draws."""
    Popp = av._plan(inputs, prior=False)
    out = {}
    for w in weeks:
        w = int(w)
        players, il = av.plan_roster(P, manager, w)
        sc, _games = av._scores(inputs, manager, players, il, w, settings)
        if w not in opponents:
            raise GoalError(f"{manager}: no opponent given for week {w} (None means no matchup)")
        o = opponents[w]
        wins = None
        if o is not None:
            osc = av._scores(inputs, o, *av.plan_roster(Popp, o, w), w, settings)[0]
            wins = _win_draws(sc, osc, float(ties.get(w, 0.5)))
        out[w] = WeekDraws(w, wins, float(np.mean(sc)))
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
    raise GoalNotPriced(f"the {goal.key} goal ({goal.target}) is not priced yet: the season pass's "
                        "stakes carry no leverage for it")


def price_goal(inputs: av.MondayInputs, manager: str, goal: Goal, settings: av.Settings,
               opponents: Mapping[int, Optional[str]], ties: Mapping[int, float]) -> list:
    """Every finalist for `goal`, priced: [GoalPriced], screen order."""
    if goal.target in BRACKET_TARGETS.values():
        raise GoalNotPriced(f"the {goal.key} goal is not priced yet")
    screen = None if goal.target == "rs_title" else goal.weeks
    moves = av.finalists(av.candidate_moves(inputs, manager, settings, screen_weeks=screen), settings)
    priced = av.price(inputs, manager, moves, settings)
    w1, w2 = inputs.horizon
    step = av.activation_step(inputs, manager)
    base = plan_weeks(inputs, manager, av._plan(inputs), goal.weeks, settings, opponents, ties) \
        if goal.target == "wins" else {}
    out = []
    for p in priced:
        wk = {}
        if goal.target == "wins":
            P = av._plan(inputs, av.known_for(p.move, w1, p.followup_drop, w2, step=step))
            wk = plan_weeks(inputs, manager, P, goal.weeks, settings, opponents, ties)
        t, pts = _target(goal, inputs, p, wk, base)
        out.append(GoalPriced(p, t, pts, wk, base if wk else {}))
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
    parts = [av._leverage_parts(inputs, manager, w)[0] for w in inputs.weeks()]
    cfg = inputs.drop_config
    lev = float(np.mean(parts)) / cfg.rs_weight if parts and cfg and cfg.rs_weight else 0.0
    return settings.last_add_bar * lev


def rank_goal(inputs: av.MondayInputs, manager: str, goal: Goal, settings: av.Settings,
              opponents, ties) -> tuple:
    """(every priced finalist, best first by goal_key; the last add's bar):
    the ranking recommend_goal picks from (AR1 s.1a: the options are its top
    qualifying entries, never re-priced)."""
    st = inputs.managers[manager]
    gps = price_goal(inputs, manager, goal, settings, opponents, ties)
    lock = inputs.locked.get(manager, frozenset())
    gps = [g for g in gps if g.priced.followup_drop not in lock]
    ranked = sorted(gps, key=lambda g: (-goal_key(g)[0], -goal_key(g)[1], g.priced.move.kind,
                                        g.priced.move.add, g.priced.move.drop or ""))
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


def grid_weeks(current_week: int, schedule_weeks) -> tuple:
    """THE GRID'S WEEKS (AR1 s.3; Nick 11-29: "the grid always covers the next
    3 weeks"): the current fantasy week, however long (week 7 is 14 days), and
    the next two, those the schedule has. The same for every goal: a goal is a
    lens on the moves, never on the weeks shown. schedule_weeks: the weeks
    config/SCHEDULE.json has (any iterable of ints)."""
    have = {int(w) for w in schedule_weeks}
    w0 = int(current_week)
    if w0 not in have:
        raise GoalError(f"the current week {w0} is not in the schedule")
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
    """(grid_changes' win-chance changes, {week: the move's points change in
    that week}) from the same two plan_weeks calls: the same draws, so the
    hub's Proj points agree with its Win % (Nick, 11-30: the hub's tile summed
    Yahoo's projections and said -25 beside +1.0/+0.3/+2.7%). The points are
    WeekDraws.pts, the mean of the starters' simulated points, as the goals'
    target_pts and price's per-week points."""
    if not weeks:
        return {}, {}
    w1, w2 = inputs.horizon
    step = av.activation_step(inputs, manager)
    P = av._plan(inputs, av.known_for(p.move, w1, p.followup_drop, w2, step=step))
    mine = plan_weeks(inputs, manager, P, weeks, settings, opponents, ties)
    base = plan_weeks(inputs, manager, av._plan(inputs), weeks, settings, opponents, ties)
    out, pts = {}, {}
    for w in weeks:
        x, y = mine[int(w)], base[int(w)]
        out[int(w)] = None if x.wins is None or y.wins is None else float((x.wins - y.wins).mean())
        pts[int(w)] = float(x.pts - y.pts)
    return out, pts


def with_grid(gp: GoalPriced, inputs: av.MondayInputs, manager: str, grid: Sequence[int], settings,
              opponents, ties) -> GoalPriced:
    from dataclasses import replace as _replace
    if not grid:
        return gp
    g, gpts = grid_both(inputs, manager, gp.priced, grid, settings, opponents, ties)
    return _replace(gp, grid=g, grid_pts=gpts)


def noise(gp: GoalPriced) -> bool:
    """A move within the noise of standing pat on the goal's own number: its
    target is under advice_v2.FLAT_WIN, so goal_key ranks it on points
    (the plan's own FLAT rule). It may still qualify (on points) and be listed."""
    return abs(gp.target) < av.FLAT_WIN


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


def plan_goal(inputs: av.MondayInputs, manager: str, goal: Goal, settings: av.Settings,
              opponents, ties, max_steps: Optional[int] = None, balanced: Optional[av.Plan] = None,
              grid: Sequence[int] = (), options_n: int = 0) -> GoalPlan:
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
    options, closest = (), None
    while len(steps) < limit:
        ranked, bar = rank_goal(cur, manager, goal, settings, opponents, ties)
        top = ranked[0] if ranked and av.qualifies(goal_key(ranked[0]), bar) else None
        if not steps:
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
    return GoalPlan(goal, manager, tuple(steps), stop, options=options, closest=closest)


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
            settings: av.Settings, opponents, ties, rules: NoiseRules) -> dict:
    """The goal's plan against Balanced's: vs_balanced ("same" | "different" |
    "noise" | "hidden" | "hold"), the target gain over Balanced with its SE
    and the bar, and the cost (goal - Balanced) week by week, in title odds,
    adds, and roster weeks held."""
    goal = gplan.goal
    if gplan.stop in ("hidden", "hold", "no_adds"):
        return {"vs_balanced": gplan.stop, "note": gplan.note}
    first = int(inputs.horizon[0])
    g_moves = [s.priced for s in gplan.steps]
    b_moves = [] if balanced is None or balanced.held else [s.priced for s in balanced.steps]
    if [(p.move.kind, p.move.add, p.move.drop, p.move.to_il) for p in g_moves] == \
            [(p.move.kind, p.move.add, p.move.drop, p.move.to_il) for p in b_moves]:
        return {"vs_balanced": "same" if b_moves else "noise", "gain": 0.0, "se": 0.0,
                "bar": None, "cost": None}
    Pg = av._plan(inputs, plan_known(inputs, manager, g_moves)) if g_moves else av._plan(inputs)
    Pb = av._plan(inputs, plan_known(inputs, manager, b_moves)) if b_moves else av._plan(inputs)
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
# AG3a: a single later week as a chat-claim plan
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


def plan_claim(ci: av.MondayInputs, manager: str, goal: Goal, settings: av.Settings,
               opponents: Mapping[int, Optional[str]], ties: Mapping[int, float],
               max_steps: Optional[int] = None, grid: Sequence[int] = (), options_n: int = 0) -> GoalPlan:
    """The claim week's plan on its own inputs (claim_inputs): plan_goal, the
    one planner -- up to his week K-1 adds left (and max_steps), each step
    priced after the one before, the last add's bar as ever."""
    if not goal.claim:
        raise GoalError(f"{goal.key} is not a claim week")
    if int(ci.horizon[0]) != int(goal.weeks[0]):
        raise GoalError(f"the claim inputs are week {ci.horizon[0]}'s, the goal week {goal.weeks[0]}'s")
    return plan_goal(ci, manager, goal, settings, opponents, ties, max_steps=max_steps, balanced=None,
                     grid=grid, options_n=options_n)


def compare_claim(ci: av.MondayInputs, manager: str, gplan: GoalPlan, settings: av.Settings,
                  opponents: Mapping[int, Optional[str]], ties: Mapping[int, float], rules: NoiseRules,
                  first_week: int) -> dict:
    """The claim plan against making no claim (the baseline: Balanced applied):
    vs_balanced "claim" (the plan clears the noise bar) | "noise" | "no_adds"
    | "hidden", the week's gain with its paired SE and the bar, and the whole
    plan's title-odds change. No cost: nothing changes before week K."""
    goal = gplan.goal
    K = int(goal.weeks[0])
    if gplan.stop in ("hidden", "no_adds"):
        return {"vs_balanced": gplan.stop, "note": gplan.note}
    moves = [s.priced for s in gplan.steps]
    if not moves:
        return {"vs_balanced": "noise", "gain": 0.0, "se": 0.0, "bar": None, "cost": None, "title_odds": None}
    Pb = av._plan(ci)
    Pg = av._plan(ci, plan_known(ci, manager, moves))
    gw = plan_weeks(ci, manager, Pg, (K,), settings, opponents, ties)
    bw = plan_weeks(ci, manager, Pb, (K,), settings, opponents, ties)
    g, se, _pts = gain(gw, bw, (K,))
    bar = rules.bar(goal, int(first_week), se)
    cfg = ci.drop_config
    title = None
    if cfg is not None and cfg.rs_weight:
        title = av._measure(ci, manager, settings, av._price_base(ci, manager, settings), Pg)["dT_rs"] / cfg.rs_weight
    return {"vs_balanced": "claim" if g > bar else "noise", "gain": g, "se": se, "bar": bar, "cost": None,
            "title_odds": title}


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
        g, gpts = grid_both(inp, manager, p, grid, settings, opponents, ties)
        d.update({"noise": bool(p.flat()),
                  "dwp_grid": {str(w): _r(v) for w, v in sorted(g.items())},
                  "dpts_grid": {str(w): _r(v, 3) for w, v in sorted(gpts.items())}})
        if rank is not None:
            d["rank"] = rank
        return d
    qual = [p for _s, p in rec.qualifying()][:max(0, int(options_n))]
    if pl.steps and qual and qual[0] is not pl.steps[0].priced:
        raise AssertionError(f"{manager} balanced: option 1 is not the plan's step 1")
    out["options"] = [one(p, stage0, i) for i, p in enumerate(qual, 1)]
    for k, s_ in enumerate(pl.steps):
        src = out["options"][0] if k == 0 and out["options"] else one(s_.priced, pl.stages[k])
        out["steps"].append({"step": k + 1, "dwp_grid": src["dwp_grid"], "dpts_grid": src["dpts_grid"]})
    if not qual and rec.ranked:
        out["closest"] = one(rec.ranked[0][1], stage0)
    return out


# =============================================================================
# every goal for every manager (the run's goals pass; advice_live calls it)
# =============================================================================

def _r(x, k=6):
    return None if x is None else round(float(x), k)


def cost_dict(cost: Optional[dict]) -> Optional[dict]:
    if cost is None:
        return None
    return {"weeks": [{**w, "dwp": _r(w["dwp"])} for w in cost["weeks"]], "title_odds": _r(cost["title_odds"]),
            "adds": cost["adds"], "adds_balanced": cost["adds_balanced"], "holds_weeks": cost["holds_weeks"]}


def option_dict(gp: GoalPriced, move_dict, rank: Optional[int] = None) -> dict:
    """One option (AR1 s.1a) or plan step's numbers: the move's dict, the goal's
    number (target, target_pts), noise (within the noise of standing pat) and
    the grid weeks' win-chance changes (dwp_grid; AR1 s.1b)."""
    d = move_dict(gp.priced)
    d.update({"target": _r(gp.target), "target_pts": _r(gp.pts, 3), "noise": noise(gp),
              "dwp_grid": {str(w): _r(v) for w, v in sorted(gp.grid.items())},
              "dpts_grid": {str(w): _r(v, 3) for w, v in sorted(gp.grid_pts.items())}})
    if rank is not None:
        d["rank"] = rank
    return d


def entry(goal: Goal, gplan: GoalPlan, cmp: dict, move_dict) -> dict:
    """One manager's goal, as advice_latest.json's goals carry it: numbers only
    (advice_live adds the strings). move_dict(priced) -> the move's dict
    (advice_live._move_dict's), so a goal's step reads like Balanced's.
    AR1: "options" (the first step's top moves, option 1 = step 1), each
    step's and option's "dwp_grid", and "closest" (the stop line's move)."""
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
    options = [option_dict(g, move_dict, i) for i, g in enumerate(gplan.options, 1)]
    return {"key": goal.key, "target": goal.target, "vs_balanced": cmp["vs_balanced"],
            "plan": steps, "stop": gplan.stop, "note": gplan.note or cmp.get("note") or "",
            "gain": _r(cmp.get("gain")), "se": _r(cmp.get("se")), "bar": _r(cmp.get("bar")),
            "cost": cost_dict(cmp.get("cost")), "options": options,
            "closest": None if gplan.closest is None else option_dict(gplan.closest, move_dict)}


def price_all(inputs: av.MondayInputs, balanced: Mapping[str, "av.Advice"], goals: Sequence[Goal],
              settings: av.Settings, opponents: Mapping[str, Mapping[int, Optional[str]]],
              ties: Mapping, rules: NoiseRules, move_dict, max_steps: Optional[int] = None,
              claim_adds: Optional[Mapping[int, Mapping[str, int]]] = None, claim_move_dict=None,
              grid: Sequence[int] = (), options_n: int = 0, grid_goals=None) -> dict:
    """{manager: {goal key: entry, or {"error": ...}}} for every goal except
    Balanced (its plan is the top level). ONE goal failing for ONE manager is
    recorded there and the rest go on (the goals are soft: Balanced never
    depends on them). A goal not priced yet (GoalNotPriced) is recorded as
    {"not_priced": reason}. ties: {(manager, week): tie value}.
    AG3a, a claim week (Goal.claim): claim_adds {K: {manager: his adds left in
    week K-1 as things stand}} and claim_move_dict(K) -> the move's dict for a
    week-K claim are REQUIRED for it (missing: that goal's error, named); its
    entry carries "claim": {"week", "budget_week", "adds_left"}.
    AR1: options_n (config advice.options_n) options per goal; grid (the grid's
    weeks) priced for every step and option of the goals grid_goals(goal) says
    (None: every goal). A goal without its grid weeks shows dashes there."""
    import time as _time
    out = {}
    first = int(inputs.horizon[0])
    for m in sorted(inputs.managers):
        bal = balanced[m].plan
        o = dict(opponents[m])
        tv = {w: float(ties.get((m, w), 0.5)) for w in o}
        out[m] = {}
        for g in goals:
            if g.key == "balanced":
                continue
            t0 = _time.perf_counter()
            try:
                if g.claim:
                    K = int(g.weeks[0])
                    if claim_adds is None or K not in claim_adds or m not in claim_adds[K]:
                        raise GoalError(f"{m}: no count of his week-{K - 1} adds left was given for a week-{K} claim")
                    if claim_move_dict is None:
                        raise GoalError("a claim week needs claim_move_dict (the move's dict at its own week)")
                    left = int(claim_adds[K][m])
                    ci = claim_inputs(inputs, m, bal, K, max(0, left), opponents, ties)
                    gg = grid if (grid_goals is None or grid_goals(g)) else ()
                    gp = plan_claim(ci, m, g, settings, o, tv, max_steps=max_steps, grid=gg,
                                    options_n=options_n)
                    c = compare_claim(ci, m, gp, settings, o, tv, rules, first)
                    e = entry(g, gp, c, claim_move_dict(K))
                    e["claim"] = {"week": K, "budget_week": K - 1, "adds_left": left,
                                  "balanced_adds": [] if bal is None else list(bal.adds),
                                  "title_odds": _r(c.get("title_odds"))}
                    e["seconds"] = round(_time.perf_counter() - t0, 2)
                    out[m][g.key] = e
                    continue
                gg = grid if (grid_goals is None or grid_goals(g)) else ()
                gp = plan_goal(inputs, m, g, settings, o, tv, max_steps=max_steps, balanced=bal, grid=gg,
                               options_n=options_n)
                c = compare(inputs, m, gp, bal, settings, o, tv, rules)
                e = entry(g, gp, c, move_dict)
            except GoalNotPriced as ex:
                e = {"key": g.key, "not_priced": str(ex)}
            except Exception as ex:                     # noqa: BLE001 -- recorded, never stops the run
                e = {"key": g.key, "error": f"{type(ex).__name__}: {ex}"}
            e["seconds"] = round(_time.perf_counter() - t0, 2)
            out[m][g.key] = e
    return out
