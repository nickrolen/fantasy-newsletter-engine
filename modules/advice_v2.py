"""
advice_v2.py -- advice v2's engine: adds and drops, as Monday moves and chat moves.

claude/ADVICE_V2_DESIGN.md decisions 1-4 and 7; V1 (the calibration) is
claude/ADVICE_V1_RESULT_2026-11-05.md, V2 (live, on the ledger) is
claude/HANDOFF_ADVICE_V2_2026-11-11.md. The live inputs are built by
modules/advice_live.py, which is the only caller that reads files.

    horizon_for(now, week, week_dates, close) -> Horizon (Monday move | chat move)
    recommend(inputs, manager, settings, weighting) -> Recommendation
    plan_for(inputs, manager, settings, weighting, max_steps) -> Plan  (H53: up to his adds left)
    advise_all(inputs, settings, weighting, max_steps) -> {manager: Advice}  (plans, contested, backups)

PURE. Nothing here opens a file (RETRO_SIM_REQUIREMENTS R2; a source test pins
it): the caller passes the world, the rosters, the projections, the tags and
the stakes. The 2025-26 replay (modules/advice_replay.py) and the live
2026-27 path build the same MondayInputs from different sources.

THE TWO HORIZONS (V2 s.2), decided by the build's clock against this week's
Monday window close (price_lock.window_close), never by weekday name -- the
same switch as hub_state.free_agent_columns:
    before the close   the MONDAY MOVE: a Yahoo move in today's window, valued
                       this week and next;
    from the close     the CHAT MOVE: a group-chat claim, effective next Monday
                       (rule 7), counted against THIS week's add budget,
                       valued next week and the week after.
Week 7 (14 days) is one matchup. A horizon week past the season's last week
is absent (None): it adds nothing.

THE MOVES (decision 2):
    add_drop   add a free agent, drop an unprotected active player
    add_open   add into an open ACTIVE spot (an open IL slot is never one)
    il_add     an IL-eligible active player into an open IL slot, then add
    il_swap    drop an unprotected IL occupant, an IL-eligible active player
               into his slot, then add
    il_stash   AR3: add an injured free agent STRAIGHT INTO an IL slot open at
               the window (after the activation step), no drop: the active
               15 are untouched (rule 2; rule 15's open-slot claim). Only the
               title screen generates it (docstring 1b), for a free agent out
               at the window and IL-eligible there (stash_eligible); a
               drop-paired stash is kept only when no slot is open.
IL eligibility (rule 2) is the caller's: MondayInputs.il_eligible. For a
Monday move it is the tag now (O or OFS); for a chat move the IL change
happens in next Monday's window, so the live path admits only a player who
will still be O or OFS then (advice_live says how).

THE TAGS' ANCHOR (V2 s.2): the tags are anchored at their fetch date,
MondayInputs.anchor. A chat move's horizon starts later; marginal_value
(MVContext.tag_anchor) and the week engine (tag_anchor) both count a tag's
games from the anchor over the NBA schedule, so the games before next Monday
spend the chain and the horizon sees only what is left. An anchor AFTER the
horizon starts raises; so does one more than a week before it.

THE LINE'S CHAIN (TA1, claude/HANDOFF_TA1_TAG_ANCHORS_2026-12-07.md; AB1 s.1.6):
mid-week, with a week in progress, the live line and the season pass anchor
each chain tag where the line first saw it (week_state.reconcile_tags: an
unchanged tag keeps its anchor, often the week's first day) and condition the
chain on the games the logs resolved -- one chain per tag for the whole pass
(simulator_betting.TagChain). Anchoring at the fetch date instead restarted
the chain there and could charge a horizon game the line had already spent
(12-07: 9 of 11 tags anchored before the fetch date). So MondayInputs.tag_chain
carries the pass's chain (advice_live.line_chain builds it from the same
reader, title_odds_run.line_anchors, and season_sim's own constructor) and
both draw sites read it: the prices (_scores: simulate_week_matrix(tag_chain=))
and marginal_value (MVContext.tag_chain: the screen and the later weeks). A
tag the line never priced -- a free agent's, a pending claim's -- is anchored
at the fetch date (with_fetch_anchors), as before. The world's current week is
then the chain's week, so the baseline hazard's rate anchor is the pass's own
(simulator_betting.hazard_anchor). None (a Monday before the week's first
log, a fixture): everything exactly as before. A chain is at most
absence.MAX_TAG_GAMES games, so a far week (a claim week, a far goal) normally
sees none of it: its games are spent before that week starts either way.

THE UNIT (decision 2.4): startable games under the exact daily fill
(lineup_fill via marginal_value and simulator_betting), O days removed by the
absence model, an overflow game (an 11th healthy player with a game that day,
or no seat his positions fit) worth nothing.

HOW A MOVE IS PRICED (decision 7: screen, then price the finalists):
  1. SCREEN, marginal_value over the two horizon weeks at screen_sims:
     each unprotected drop's points lost; every free agent against the
     roster minus the cheapest drop; the best adds x the cheapest drops.
  2. PRICE the finalists:
     - dwp[k]: the change in the manager's win chance in horizon week k
       against his ACTUAL opponent, simulator_betting.simulate_week_matrix
       with keyed common random numbers (one KeyedDraws per call: the same
       seed and inputs give the same numbers, and an unchanged player's
       draws never move). A 14-day week is one matchup. A tied week is worth
       MondayInputs.tie_value (0.5 in the regular season, where a T is half
       a win; 1 or 0 in a bracket week, where the higher seed takes it).
       A week with no matchup (an opponent of None: a bracket pairing not
       set yet, or a team idle) has no win-chance term.
     - dT_horizon: sum_k leverage_k x dwp[k], in injured_drop's stake units
       (rs_weight x P(regular-season title) + playoff_weight x P(champion));
       leverage_k is injured_drop.win_value_parts -- the stakes file's CAUSAL
       (near-tie) leverage, the same one point_value prices a point with.
     - dT_later: the title-odds change from the weeks after the horizon,
       sum_w injured_drop.point_value(stake_w) x dpts_w -- the per-manager
       sensitivity of decision 7, read off the stakes the season pass
       already writes. dpts_w is what the season pass measures
       (HANDOFF_ADVICE_TITLE_TERM s.2): the manager's expected startable
       points that week (marginal_value) on the roster the pass's own roster
       plan gives him WITH the move minus WITHOUT it -- a static roster, its
       stand-ins, IL returns and 18b drops included, no replacement cap.
   THE ROSTERS ARE THE SEASON PASS'S: MondayInputs.plan (PlanSpec) is the
   roster plan the pass plays (roster_plan.build's own arguments); the "no
   move" baseline of both horizon weeks is that plan (an IL occupant back at
   the next window, a stand-in in an open spot), and a move is that plan
   rebuilt with the move as known moves at its window (known_for) -- the
   encoding the check against season_sim (scripts/advice_title_check.py)
   runs the pass with.
     - dT_rs / dT_po: the same title change split by race, so the display
       can show the phase's top prize (Priced.title_odds).
  1b. THE TITLE SCREEN (AR2, claude/HANDOFF_AR2_TITLE_ODDS_SCREEN_2026-11-30.md;
     Nick, 11-30: Rest of season "should show, quite simply, the moves that
     have the biggest possible positive impact on my title odds"): the
     Rest of season goal (advice_goals, target rs_title) screens with
     candidate_moves(per_point=title_point_values(...)) instead of the two
     horizon weeks' points: a roster's screen value is
         sum_w title_point_values[w] x its expected startable points in week w
     over every regular-season week from the horizon's first (marginal_value's
     by_week at screen_sims), where title_point_values[w] = L_w x density_w
     (title_leverage below, and the stakes' margin density): exactly how the
     price's later-weeks term prices a point, applied to every week. So the
     screen ranks a move by a linear estimate of the very number the goal is
     ranked by, and a move that loses points this week but wins a week that
     matters more for the League Championship (the Durant case, 11-30: week 9
     against the title rival) reaches the finalists. The drops and adds kept
     by that screen are ranked by the same value (drops_n / adds_n).
     The best stash_n free agents OUT at the move's window (an O or OFS tag,
     or the window's week among his out weeks; best by projected FPPG) are
     valued through THE PLAN instead (_plan_title_value): the season pass puts
     such a pickup in an open IL slot and fills the active spot with a
     replacement-level stand-in, which the price counts and a static roster
     cannot see (AR2's recall test, 12-01: every manager's true top 3 added
     the one such star, and neither screen kept him). One plan build each,
     against the cheapest drop; his move with another drop differs by the two
     drops' screen costs.
     THE HONEST STASH (AR3, claude/HANDOFF_AR3_STASH_PRICING_2026-12-01.md;
     Nick 12-01, "price a stash as what it really is"): when an IL slot is
     open at the window after the activation step and the free agent is
     IL-eligible there (stash_eligible: his tag now for a Monday move, the
     plan's entry-as-O rule for a chat move), the screen makes "+X to IL"
     (il_stash, no drop) INSTEAD of the drop-paired moves: no active player
     leaves, so no stand-in fills a hole the move made. With no slot open (or
     not eligible) the drop-paired moves stay, and their price still counts
     the plan's stand-in for him (Nick 10-28: everyone keeps 15 filled);
     Priced.standin_week says when, so the row can say so.
  3. RANK by a Weighting; RECOMMENDED (decision 1, amended 11-05) is wins
     this week + next + 0.5 x the title term only when it is NEGATIVE: a veto.
     THE POINTS TIE-BREAK (V2 s.6.2, V1 s.7.6): a move whose |dwp| summed
     over the two weeks is under FLAT_WIN (0.5%) cannot be told apart by win
     chance -- the matchups are decided, or have no opponent -- so its win
     part is treated as zero and moves are ordered by expected startable
     points (dpts summed). It beats standing pat only on points.
  4. THE LAST ADD: with one add left, a move must clear settings.last_add_bar
     (its insurance value); a flat move never does.

THE PLAN (H53, claude/HANDOFF_53_ADVICE_PLAN_2026-11-18.md): advice is a
plan of up to the manager's adds left, each move priced after the one before
it (C2's "a plan, not a list"). plan_for:
  step 1  recommend() as above: the same candidates, screen, pricing,
          weighting and bar, so step 1 IS the single top move;
  apply   apply_step(): the manager's roster after the step (the activation
          step first, then the move; an IL move's follow-up drop at the next
          window), as known moves for the plan (MondayInputs.prior), one add
          fewer, the add out of the pool and joining his roster (no keep chance);
  step k  recommend() again on that roster, against the same opponents (the
          plan without his earlier steps: MondayInputs.prior is never read for
          an opponent), horizon, seed and CRN. Its gain is measured against
          the roster after the earlier steps, so the steps telescope: their
          gains sum to the whole plan's against no move (plan_total, priced
          directly).
  stop    at his adds left (and max_steps, league_config advice.plan_steps_max),
          or when nothing beats standing pat, or -- the step that would spend
          his LAST add -- nothing clears settings.last_add_bar.
  never undo  a later step never drops (nor IL-swaps out, nor follow-up drops)
          a player an earlier step added, put in IL or activated, nor the
          follow-up drop an earlier step scheduled (MondayInputs.locked); a
          dropped player is gone from his pool for good; protected players
          are never dropped in any step.
The activation step (44a) costs no add and comes before step 1; the plan is
built on the roster after it.

THE ACTIVATION, PRICED (4c3, claude/HANDOFF_4C3_MARKET_ADVICE_2026-11-18.md
s.2.2): price_activation measures the step like a move -- the plan as it
stands (the step and its drops, the plan's own) against DOING NOTHING: the
returners stay in their IL slots through the horizon, nobody is dropped and
no other move is made (hold_known; LEAGUE_RULES rule 3: a healthy player may
stay in IL, and while he does the team can make no roster move at all). Same
opponents, horizon, seed and CRN as the steps. The steps' own numbers do not
change (each is still measured after the step), and plan_total measures the
whole plan against doing nothing, so the activation's gains plus the steps'
sum to it (telescoping, as H53). A negative activation is reported as it is:
holding him through the horizon then beats activating him; whether to hold him
for this window only is option B (H54, below).

HOLDING HIM ONE WEEK (H54, claude/HANDOFF_54_HOLD_IN_IL_2026-11-19.md): a
third option beside "activate now" (A: the activation step and the plan's
steps) and "do nothing" (C: held through the horizon, 4c3's baseline): B,
keep the returners in IL at this window only (hold_one_known) and let the
plan's own rule activate them -- and drop whom it drops -- at the horizon's
second window. B makes no move at this window (rule 3: holding any healthy
returner blocks every move, so B holds them all). price_hold measures B
against C like the activation (same opponents, stakes, seed, CRN); A's
total is the activation plus the steps (both against C), so A and B are on
one scale, and B against A is B's numbers minus A's (exact: the same base).
choose_il ranks the two with recommend()'s own key (option_key); B is the
plan only when it beats A by more than settings.hold_bar. B is not offered
with no second horizon week, when the plan has no window there, when the
manager has a known (ledger) move at this window (a held healthy player
would block his own claim), or when the plan would not activate every held
returner at the next window.

THE HOLD THAT BLOCKS NOTHING, AND EARLY ACTIVATION (H55, AB1;
claude/HANDOFF_AB1_ADVICE_BATCH_2026-12-07.md s.1-2):
  C's fix   a hold BLOCKS a window only when a held returner is healthy there
            (roster_plan._hold_blocks: at the open window, today's tag is not
            IL-eligible; at a later window, the plan has him back). At a
            blocking hold the manager's pending ledger claims are not applied:
            they carry to the next window (rule 16), so C no longer adds a
            claimed player while the returner sits in IL (H54 decision 5).
  K         the fourth option, beside A, B and C: on a MONDAY move, when every
            returner is still tagged IL-eligible today (O, OFS, Q, D), keep
            him in IL and STILL make the plan's steps (keep_known: il_stay +
            the steps' moves, no activation). Priced against C like B
            (price_keep); choose_il takes K or B only above hold_bar over A,
            the higher score when both clear it. B's "blocks" is False then
            too (it makes no move by choice, not by rule).
  early     a mid-week returner the plan keeps in IL at the advised window
            (44b s.4, held fixed since 11-25) is offered activated NOW instead
            (price_early: roster_plan's il_early, the one rule's drop), priced
            against the plan as it stands on the step scale (option_key);
            recommended only above hold_bar. It costs no add.

REAL PLANS (AP1, claude/ADVICE_REAL_PLANS_2026-12-21.md; config real_plans,
roster_plan.real_plans; "off": nothing below happens):
  as written   no stand-in fills an open spot of anybody advised, on either
               side of a comparison, through the last week reported
               (PlanSpec's open_through, with_open). The opponents' rosters
               stay the season pass's (PlanSpec.season).
  two starts   the plan's activation now, or every returner held in IL to the
               next window (held_start), offered exactly when keep_offer allows
               it. Held inputs carry `origin`, the run's own inputs: whatever is
               priced on them is measured against origin's plan as it stands
               (pat_plan), so both starts are on one scale.
  K's steps    the fourth option's steps are the held start's own (Plan.
               keep_steps), not the activation's; B is not a separate choice
               when K is offered (it is K with no step).

CONTESTED PLAYERS (decision 4): advise_all prices every manager's plan, then
marks "also wanted by" on every step's add (another manager whose PLAN adds
the same player, in any step) and picks each manager's BACKUP for step 1: his
best qualifying first move whose add is in nobody's plan -- not his own (a
backup that is already his step 2 says nothing new) and not anybody else's
(so "nobody else's target" is true of every step, not only of their tops).
Free agents are never split between managers.

PROTECTION (decision 3a): the manager's top `protected` by keep chance are
never a suggested drop (injured_drop.keep_rank orders them, ties by name).
Everyone else is priced, IL occupants included. A player joining by a
pending claim has no keep chance yet (ManagerState.joining): he is not
protected, and every OTHER player without a keep chance raises.

IL PLACEMENT IS NOT FREE (decision 2): a player put into an IL slot scores
nothing for the rest of that week (simulator_betting's il_mask). If the plan
activates him at the next window, the follow-up drop is THE PLAN'S
(roster_plan.activation_drops, the one activation rule, 44a: the least
long-run value, never a protected player) -- a two-step plan, shown.

THE ACTIVATION STEP (44a): when the plan activates an IL occupant at the
window advice is advising on (activation_step: the horizon's first week, when
it is one of the plan's windows -- a chat move's next Monday), the manager
must decide who goes whether or not he adds anyone. That step is the plan's
own (who comes back, who the one rule drops; it costs no add) and is shown
BEFORE the pick. The pick is a move from the roster AFTER the step: the
returners are active and never a pick's drop, the step's drops are gone, and
the step is encoded with the move (known_for(step=...)) so the plan prices
the pick on exactly that roster. A STEP MAY DROP ITS OWN RETURNER (AF1,
12-16: Garrett, VanVleet and Knueppel): the plan activates one returner at
the window, then activates a mid-week returner early and drops the first one
for him. He is dropped straight from his IL slot and is on no roster after
the step: active = (active - drops) + (back - drops), IL = IL - back
(step_stays, step_il_drops, after_step: the one reading of a step). So the
pick cannot drop the player just
activated, and the step cannot drop the player the pick adds. A Monday
move is before the window's close, where the plan's start week is an OPEN
window (44b s.2, roster_plan.window_open): its activation is shown there too.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Mapping, Optional, Sequence

import numpy as np

from . import absence, injured_drop, roster_plan
from . import marginal_value as mv
from . import simulator_betting as sb
from .data_loader import PlayerIndex
from .projections import DEFAULT_WEEKLY_STD_DEV, PlayerProjection, TeamProjections

# "Out" (a Yahoo O or OFS tag): the pool filter's meaning (_healthy_pool),
# NOT IL eligibility. Since 11-16 Yahoo's IL takes O, OFS, Q and D (Nick
# turned on the "Additional IL-eligible statuses" setting), so the two sets
# differ: IL eligibility is move_ledger.tag_il_eligible (league_config
# roster_moves.il_eligible_tags), read in MondayInputs.il_ok and
# monday_il_eligible (H51).
OUT_TAGS = frozenset({"O", "OFS"})
KINDS = ("add_drop", "add_open", "il_add", "il_swap", "il_stash")
MONDAY, CHAT = "monday", "chat"
# The points tie-break (V2 s.6.2): |dwp| summed over the two weeks under this
# is a decided (or unmatched) horizon, ranked by expected startable points.
FLAT_WIN = 0.005


# =============================================================================
# The horizon: a Monday move or a chat move, by the clock
# =============================================================================

@dataclass(frozen=True)
class Horizon:
    kind: str                  # MONDAY | CHAT
    weeks: tuple               # (first, second); second None past the season's last week
    budget_week: int           # the week whose adds the move uses (rule 7: the week it is made in)
    effective: date            # the Monday the move takes effect
    closes: datetime           # this week's Monday window close

    def label(self) -> str:
        if self.kind == MONDAY:
            return "Monday move"
        return f"Chat move (effective {self.effective:%a} {self.effective:%m-%d})"


def horizon_for(now: datetime, week: int, week_dates: Mapping[int, Sequence[date]],
                close: datetime) -> Optional[Horizon]:
    """The move a manager can make now (V2 s.2). `week` is the fantasy week
    holding `now` (the league clock), `close` its Monday window close
    (price_lock.window_close). Before the close: the Monday move, this week
    and next. From the close: the chat move, next week and the week after
    (rule 7), still on this week's add budget. None when no window is left
    this season (the effective week is past the last week)."""
    if now.tzinfo is None or close.tzinfo is None:
        raise ValueError("the horizon is decided on the league clock (aware datetimes)")
    week = int(week)
    if week not in week_dates:
        raise KeyError(f"week {week} is not in the schedule")
    kind, first = (MONDAY, week) if now < close else (CHAT, week + 1)
    if first not in week_dates:
        return None
    second = first + 1 if (first + 1) in week_dates else None
    return Horizon(kind, (first, second), week, list(week_dates[first])[0], close)


# =============================================================================
# The world: what simulator_betting reads off `data`, passed in explicitly
# =============================================================================

class World:
    """A FantasyData stand-in built from explicit inputs (R2).

    simulator_betting reads exactly these off `data`: nba_schedule ({"games":
    [{date, home, away}]}), schedule ({"weeks": [{week, start_date,
    end_date}]}), get_nba_games_for_date, current_week, durability_prior,
    and it caches on __dict__. Nothing else.

    current_week: the week BEFORE the one holding the tags' anchor, so
    simulator_betting.tag_week (current_week + 1) is the tags' own week."""

    def __init__(self, nba_schedule: dict, schedule_weeks: Sequence[dict], current_week: int,
                 durability_prior=None):
        games = [dict(g) for g in (nba_schedule or {}).get("games", [])
                 if g.get("home") and g.get("away")]
        self.nba_schedule = {"games": games}
        self.schedule = {"weeks": [dict(w) for w in schedule_weeks]}
        self.current_week = int(current_week)
        self.durability_prior = durability_prior
        self._by_date: dict = {}
        for g in games:
            self._by_date.setdefault(str(g["date"])[:10], []).append(g)
        self._weeks = {int(w["week"]): dict(w) for w in schedule_weeks}

    def get_nba_games_for_date(self, d: date) -> list:
        ds = d.strftime("%Y-%m-%d")
        return [{"date": ds, "home_team": g["home"], "away_team": g["away"]}
                for g in self._by_date.get(ds, [])]

    def week(self, w: int) -> dict:
        if int(w) not in self._weeks:
            raise KeyError(f"week {w} is not in the world's schedule")
        out = dict(self._weeks[int(w)])
        out.pop("matchups", None)
        out["week"] = int(w)
        return out

    def dates(self, w: int) -> list:
        wd = self.week(w)
        d0 = date.fromisoformat(str(wd["start_date"])[:10])
        d1 = date.fromisoformat(str(wd["end_date"])[:10])
        return [d0 + timedelta(days=k) for k in range((d1 - d0).days + 1)]

    def week_of(self, d: date) -> Optional[int]:
        for w in self._weeks:
            ds = self.dates(w)
            if ds and ds[0] <= d <= ds[-1]:
                return w
        return None

    def teams_on(self, d: date) -> frozenset:
        return frozenset(t for g in self._by_date.get(d.isoformat(), [])
                         for t in (g["home"], g["away"]))


# =============================================================================
# Inputs
# =============================================================================

@dataclass(frozen=True)
class Settings:
    seed: int = 20261105
    screen_sims: int = 48       # marginal_value, the screen
    price_sims: int = 1000      # simulate_week_matrix, the finalists
    # marginal_value over the weeks after the horizon: roster_moves.longrun_sims (44b s.1,
    # 200), the roster plan's LongRun's own -- one long-run measure (44a's parity)
    long_sims: int = field(default_factory=lambda: roster_plan.longrun_rules()["sims"])
    adds_screen: int = 25       # free agents kept by the add screen
    drops_screen: int = 6       # cheapest drops kept by the drop screen
    finalists: int = 12         # moves priced in full, per manager
    protected: int = 4          # decision 3a
    # The insurance value of a last add, in score units (win chance summed over
    # the two weeks), from the 2025-26 replay (V1 result s.4): P(a roster player
    # is newly O by next Monday) 0.575 x the median one-week gain of a top pick
    # 0.056 x a 1-in-4 chance that claiming his replacement early in the chat
    # beats Monday's race (four managers, a deep pool) = 0.008, rounded up.
    # It withheld no Monday pick in the replay; it binds on chat moves (V2 s.6.3).
    last_add_bar: float = 0.01
    # H54: holding a returner in IL for one window (option B) is recommended only when its
    # score beats activating now (option A: the activation and the plan's steps) by more than
    # this, in the same score units. Activation is the default action, and a hold has a cost
    # the pricing leaves out, the same kind as the last add's: while a healthy player sits in
    # IL the team can make no move at all (rule 3), so a teammate newly O by the window can't
    # go to IL or be replaced there. The same estimate as last_add_bar, so the same number.
    hold_bar: float = 0.01


@dataclass(frozen=True)
class Weighting:
    """How the two weekly gains and the title-odds term combine (decision 1).

    mode "wins":  w1 x dwp[0] + w2 x dwp[1] + lam x dT_later / lbar
                  (lbar: the manager's mean stake per win over the horizon,
                  so lam = 1 values a stake unit after the horizon like one
                  inside it);
    mode "title": dT_horizon + lam x dT_later (lam = 1: the title-odds
                  change alone, every week by its leverage);
    mode "wins_penalty": as "wins", but the title term counts only when it is
                  NEGATIVE: it can stop a move that costs long-run value (a
                  keeper cut for games, an injured star dropped before his
                  return) but never buys a "gem" on projection alone. The
                  2025-26 replay's recommendation (V1 result s.3): with the full
                  term, more title weight made both the two-week and the
                  rest-of-season outcomes WORSE, because long-run value is the
                  projection's level times many weeks, and the projection's
                  level error (breakouts, rookies, decline) dominates it."""
    name: str
    mode: str = "wins"
    w1: float = 1.0
    w2: float = 1.0
    lam: float = 0.0

    def score(self, p: "Priced") -> float:
        if self.mode == "title":
            return p.dT_horizon + self.lam * p.dT_later
        if self.mode not in ("wins", "wins_penalty"):
            raise ValueError(f"unknown weighting mode {self.mode!r}")
        t = min(0.0, p.dT_later) if self.mode == "wins_penalty" else p.dT_later
        later = (self.lam * t / p.lbar) if (self.lam and p.lbar) else 0.0
        return self.w1 * p.dwp[0] + self.w2 * p.dwp[1] + later


RECOMMENDED = Weighting("wins + 0.5 title penalty", "wins_penalty", 1, 1, 0.5)

WEIGHTINGS = (
    RECOMMENDED,
    Weighting("wins only", "wins", 1, 1, 0.0),
    Weighting("wins + 0.5 title", "wins", 1, 1, 0.5),
    Weighting("wins + 1 title", "wins", 1, 1, 1.0),
    Weighting("wins + 2 title", "wins", 1, 1, 2.0),
    Weighting("this week only", "wins", 1, 0, 0.0),
    Weighting("title odds only", "title", lam=1.0),
)


@dataclass(frozen=True)
class StatusRule:
    """V5 (claude/HANDOFF_V5_TEAM_STATUS_2026-12-10.md; Nick 12-08): a manager's own team status,
    as Advice applies it (modules/team_status.status_rules builds it from league_config
    advice.team_status; a manager who set Balanced, or none, has NO rule and his Advice is exactly
    today's). Only existing knobs move:
      weighting   replaces RECOMMENDED for HIS plan (Balanced and its options; goals with their own
                  target are untouched): one of WEIGHTINGS, the engine's own table;
      protection  "plan"       today's: the top settings.protected, his keeper candidates when he
                               has little left to play for (protected_for);
                  "top"        the top settings.protected always (never the little-left escalation);
                  "candidates" his keeper candidates (injured_drop keeper_candidates) always.
    The roster plan (the season pass: every line and title odds) never reads it."""
    status: str               # "win_now" | "rebuild"
    weighting: Weighting
    protection: str           # "plan" | "top" | "candidates"

    def __post_init__(self):
        if self.status not in ("win_now", "rebuild"):
            raise ValueError(f"a status rule is win_now's or rebuild's, not {self.status!r}")
        if self.protection not in ("plan", "top", "candidates"):
            raise ValueError(f"unknown protection {self.protection!r}")


def weighting_for(inputs: "MondayInputs", manager: str, weighting: "Weighting") -> "Weighting":
    """V5: the weighting his plan is ranked by. Only RECOMMENDED (Balanced, the default) is replaced,
    and only for a manager with a status rule; any other weighting asked for (the replay's, a test's)
    is used as given."""
    rule = (inputs.team_status or {}).get(manager)
    if rule is None or weighting is not RECOMMENDED:
        return weighting
    return rule.weighting


@dataclass(frozen=True)
class ManagerState:
    manager: str
    active: tuple                 # on the 15 (13 before 2025-26 week 16) active spots
    il: tuple                     # in IL slots, fixed for the week
    active_capacity: int
    il_capacity: int
    adds_left: int                # in the move's budget week (V2 s.3: the one counter)
    keep: Mapping[str, float]     # keep chance for every real player on the roster
    opponents: Mapping[int, Optional[str]]  # horizon week -> opponent; None: no matchup
    # V2 s.3: the roster in the SECOND horizon week before any move, when the
    # ledger's pending moves for that window change it ((active, il)); None:
    # the same as the first week's
    later: Optional[tuple] = None
    # players joining by a pending claim: no keep chance yet, never protected
    joining: frozenset = frozenset()

    def roster(self) -> tuple:
        return tuple(self.active) + tuple(self.il)

    def all_names(self) -> tuple:
        extra = () if self.later is None else tuple(self.later[0]) + tuple(self.later[1])
        return tuple(dict.fromkeys(self.roster() + extra))


@dataclass
class PlanSpec:
    """The roster plan the season pass plays: roster_plan.build's keyword
    arguments (the live path takes them from roster_plan.for_run, Run.args;
    a fixture or the replay builds its own). The horizon baseline and the
    title term read every week's rosters off it (HANDOFF_ADVICE_TITLE_TERM
    s.2): plan() is the plan as it stands (args["known"], the ledger's known
    moves), plan(known_for(move, ...)) the plan with the move. One plan --
    roster_plan.build itself -- never a second copy of its rules."""
    args: dict
    _plans: dict = field(default_factory=dict, repr=False)
    _season: Optional["PlanSpec"] = field(default=None, repr=False)

    def __post_init__(self):
        if "known" not in self.args:
            raise KeyError("PlanSpec.args needs 'known' (the ledger's known moves; {} for none)")
        # H53 F1 (EN1): the windows this run's plans already played (roster_plan.WindowMemo). In args, so
        # a spec made from this one's ({**spec.args, "known": ...}) reads the same store; a spec with
        # another argument changed has its own table there
        self.args = {**self.args, "memo": self.args.get("memo") or roster_plan.WindowMemo()}

    def plan(self, extra: Optional[dict] = None) -> dict:
        known = merge_known(self.args.get("known") or {}, extra or {})
        key = json.dumps({str(w): v for w, v in sorted(known.items())}, sort_keys=True)
        hit = self._plans.get(key)
        if hit is None:
            hit = self._plans[key] = roster_plan.build(**{**self.args, "known": known})
        return hit

    def season(self) -> "PlanSpec":
        """AP1: the season pass's own plan: this one without open_through (itself
        when it has none). What an opponent's roster is read off."""
        if not self.args.get("open_through"):
            return self
        if self._season is None:
            self._season = PlanSpec({**self.args, "open_through": {}})
        return self._season

    @staticmethod
    def standins(plan: dict) -> dict:
        """{name: PlayerProjection} of every stand-in the plan made."""
        return {n: p for w in plan.values() for v in w.values() for n, p in v["standins"].items()}


@dataclass
class MondayInputs:
    season: str
    horizon: tuple                     # (effective week, the week after or None)
    world: World
    projections: dict                  # name -> PlayerProjection: rostered and pool
    statuses: dict                     # name -> tag (O, OFS, Q, D, ...); absent = HEALTHY
    managers: dict                     # manager -> ManagerState
    pool: tuple                        # free agents, in a stable order
    anchor: date                       # the tags' anchor: their fetch date (V2 s.2)
    stakes: dict = field(default_factory=dict)   # manager -> injured_drop.TeamStakes
    drop_config: Optional[injured_drop.Config] = None
    banked: dict = field(default_factory=dict)   # (manager, week) -> points already scored
    weekly_sd: dict = field(default_factory=dict)  # manager -> weekly std dev
    kind: str = MONDAY                 # MONDAY | CHAT
    # names that may go into an IL slot at the horizon's window (rule 2).
    # None: the tag now (a Monday move only; a chat move must pass it)
    il_eligible: Optional[frozenset] = None
    # (manager, week) -> what a tied week is worth to him; absent: 0.5 (a
    # regular-season T, tie_win_value). The live path fills every bracket week
    tie_value: dict = field(default_factory=dict)
    nba_outs: dict = field(default_factory=dict)   # step 3b: {player: date} out tonight
    decided: dict = field(default_factory=dict)    # IA1: the report's verdicts, live plays entries
    # S3: the free agents' verdicts (Tags.free_agent_decided): the SCREEN only (_mv_ctx), never priced
    fa_decided: dict = field(default_factory=dict)
    reserved: frozenset = frozenset()  # players claimed (pending) by anyone: never in the pool
    # the season pass's roster plan (PlanSpec): REQUIRED -- the horizon's
    # baseline and the later weeks are read off it (HANDOFF_ADVICE_TITLE_TERM)
    plan: Optional[PlanSpec] = None
    # H53, the plan's later steps: {manager: known moves of his earlier steps}
    # (known_for encoding), applied to HIS pricing only -- never to an
    # opponent's roster -- and {manager: names a later step may not drop}
    prior: dict = field(default_factory=dict)
    locked: dict = field(default_factory=dict)
    # AG3a: a horizon more than a week past the tags' anchor, ON PURPOSE: a chat claim for a
    # later week, priced today (advice_goals.claim_inputs). The tags are still anchored at
    # their fetch date and their games counted from it, as the far goals' weeks always were;
    # check() then skips only its "tags too old" rule. False for every live horizon.
    far: bool = False
    # AB1 (the Semifinals, Finals and Cup goals): {manager: {target: {week: (causal leverage
    # or None, margin_mean, margin_sd)}}} for "semifinal" (P(he wins his semifinal series)),
    # "playoff_title" (P(Playoff Champion), the bracket's weeks) and "cup" (P(Cup winner)), read
    # off the stakes file (drop_inputs.bracket_stakes); {} when not given
    bracket_stakes: dict = field(default_factory=dict)
    # TA1: the live line's chain (simulator_betting.TagChain, every tag anchored:
    # with_fetch_anchors), or None. Exclusive with anchoring at `anchor` in the draws.
    tag_chain: Optional[sb.TagChain] = None
    # V5: {manager: StatusRule} for each manager who set win-now or rebuild (team_status.status_rules);
    # absent (Balanced, or not set): today's Advice for him, bit for bit
    team_status: dict = field(default_factory=dict)
    # AP1: held_start's inputs only: the inputs they were made from; what they price is measured
    # against ITS plan as it stands (pat_plan). None: against their own
    origin: Optional["MondayInputs"] = field(default=None, repr=False)
    _standins: dict = field(default_factory=dict, repr=False)
    _sims: dict = field(default_factory=dict, repr=False)
    _ctx: dict = field(default_factory=dict, repr=False)

    def status(self, name: str) -> str:
        return absence.normalised_tag(self.statuses.get(name, "HEALTHY"))

    def projection(self, name: str) -> PlayerProjection:
        """A player's projection, or a plan stand-in's (made by _plan). RAISES
        on a name it has neither for: never a silent zero."""
        p = self.projections.get(name)
        if p is None:
            p = self._standins.get(name)
        if p is None:
            p = PlayerIndex(self.projections).get(name)
        if p is None:
            raise KeyError(f"no projection for {name}")
        return p

    def weeks(self) -> list:
        """The horizon's weeks that exist (the second is None past the season)."""
        return [w for w in self.horizon if w is not None]

    def il_ok(self, name: str) -> bool:
        if self.il_eligible is not None:
            return name in self.il_eligible
        if self.kind != MONDAY:
            raise ValueError("a chat move's IL eligibility is next Monday's: pass il_eligible")
        from .move_ledger import tag_il_eligible        # rule 2, the one definition
        return tag_il_eligible(self.statuses.get(name, "HEALTHY"))

    def check(self) -> None:
        """Raise on inputs that would make a silent wrong answer."""
        if len(self.horizon) != 2 or self.horizon[0] is None:
            raise ValueError("the horizon is two matchups (the second None past the season)")
        if self.horizon[1] is not None and int(self.horizon[1]) != int(self.horizon[0]) + 1:
            raise ValueError(f"the horizon {self.horizon} is not two consecutive weeks")
        if self.kind not in (MONDAY, CHAT):
            raise ValueError(f"kind must be {MONDAY!r} or {CHAT!r}, not {self.kind!r}")
        if self.kind == CHAT and self.il_eligible is None:
            raise ValueError("a chat move's IL eligibility is next Monday's: pass il_eligible")
        if self.plan is None:
            raise ValueError("no roster plan (PlanSpec): the horizon's baseline and the title term "
                             "are the season pass's plan's (HANDOFF_ADVICE_TITLE_TERM s.2)")
        for w in self.weeks():
            if int(w) < int(self.plan.args["start_week"]):
                raise ValueError(f"horizon week {w} is before the plan's start week "
                                 f"{self.plan.args['start_week']}")
        first = self.world.dates(self.horizon[0])[0]
        if self.anchor > first:
            raise ValueError(f"the tags' anchor {self.anchor} is after the horizon's first day {first}")
        aw = self.world.week_of(self.anchor)
        if aw is None or (aw < int(self.horizon[0]) - 1 and not self.far):
            raise ValueError(f"the tags' anchor {self.anchor} is more than a week before the horizon "
                             f"(week {self.horizon[0]}): the tags are too old to price it")
        if self.tag_chain is not None:
            check_chain(self.tag_chain, self.statuses, self.anchor, self.world, first)
        seen = {}
        for m, st in self.managers.items():
            if len(st.active) > st.active_capacity:
                raise ValueError(f"{m}: {len(st.active)} active players over {st.active_capacity}")
            if len(st.il) > st.il_capacity:
                raise ValueError(f"{m}: {len(st.il)} in IL slots over {st.il_capacity}")
            for n in st.roster():
                if n in seen:
                    raise ValueError(f"{n} is on {seen[n]}'s and {m}'s rosters")
                seen[n] = m
            for n in st.all_names():
                if n not in self.projections:
                    raise KeyError(f"{m}'s {n} has no projection")
            for w in self.weeks():
                if w not in st.opponents:
                    raise KeyError(f"{m} has no opponent entry in week {w} (None: no matchup)")
        for n in self.pool:
            if n in seen:
                raise ValueError(f"free agent {n} is on {seen[n]}'s roster")
            if n not in self.projections:
                raise KeyError(f"free agent {n} has no projection")
            if n in self.reserved:
                raise ValueError(f"free agent {n} is claimed in the chat (rule 10): not in the pool")


# =============================================================================
# Assembly: the one way MondayInputs are built (live path and fixtures)
# =============================================================================

def monday_il_eligible(names, statuses: Mapping[str, str]) -> frozenset:
    """A Monday move's IL eligibility (rule 2): tagged IL-eligible now
    (move_ledger.tag_il_eligible: roster_moves.il_eligible_tags, O, OFS, Q
    and D since 11-16)."""
    from .move_ledger import tag_il_eligible
    return frozenset(n for n in names if tag_il_eligible(statuses.get(n, "HEALTHY")))


def chat_il_eligible(names, projections: Mapping[str, PlayerProjection], week: int) -> frozenset:
    """A chat move's IL eligibility (44b s.5): THE PLAN'S RULE,
    roster_plan.out_all_week -- an active player whose injury entry has him
    out for the whole of the chat move's week is IL-eligible at its window
    (entry-as-O, held 11 of 11 in 44a s.4.1), with or without an O/OFS tag
    today. The same function the plan's step 2 places by, so the two cannot
    differ. (An OFS tag with no entry is eligible for neither: 44a case 4.)"""
    return frozenset(n for n in names if roster_plan.out_all_week(projections[n], week))


def with_fetch_anchors(chain: sb.TagChain, statuses: Mapping[str, str], anchor: date) -> sb.TagChain:
    """TA1: the line's chain with every OTHER chain-tagged player in `statuses`
    anchored at the fetch date `anchor` -- a free agent's or a pending claim's
    tag, which no line has priced, keeps the anchor advice always gave it (a
    line anchors a tag it first sees at its own as_of, the run's league day:
    week_state.reconcile_tags). The line's anchors are kept as they are."""
    have = PlayerIndex(dict(chain.anchors))
    extra = {n: anchor for n, t in statuses.items()
             if absence.chain_tag(t) is not None and have.get(n) is None}
    return replace(chain, anchors={**extra, **dict(chain.anchors)})


def check_chain(chain: sb.TagChain, statuses: Mapping[str, str], anchor: date, world: "World",
                first: date) -> None:
    """TA1: refuse a chain the draws would misread -- one not of the fetch
    date's week, a world whose current week is not the chain's (the baseline's
    rate anchor, hazard_anchor, reads it), an as_of or an anchor after the
    horizon's first day, or a chain-tagged player with no anchor (tag_blocks
    would anchor him at the week's first day without a word)."""
    w, ds = chain.week_info
    if world.week_of(anchor) != int(w):
        raise ValueError(f"the line's chain is week {w}'s but the tags were fetched {anchor} "
                         f"(week {world.week_of(anchor)})")
    if int(world.current_week) != int(w):
        raise ValueError(f"the world's current week is {world.current_week}, not the chain's week {w}: "
                         "the baseline's rate anchor would not be the pass's")
    if chain.as_of > first:
        raise ValueError(f"the line's chain is as of {chain.as_of}, after the horizon's first day {first}")
    late = sorted(n for n, a in chain.anchors.items() if a > first)
    if late:
        raise ValueError(f"the line's chain anchors {late} after the horizon's first day {first}")
    have = PlayerIndex(dict(chain.anchors))
    bare = sorted(n for n, t in statuses.items() if absence.chain_tag(t) is not None and have.get(n) is None)
    if bare:
        raise ValueError(f"{bare} carry chain tags the line's chain does not anchor (with_fetch_anchors)")


def assemble(*, horizon: "Horizon", season: str, nba_schedule: dict, schedule_weeks: Sequence[dict],
             durability_prior, anchor: date, projections: Mapping[str, PlayerProjection],
             statuses: Mapping[str, str], rosters: Mapping[str, tuple], shape: tuple,
             adds_left: Mapping[str, int], keep: Mapping[str, Mapping[str, float]],
             opponents: Mapping[str, Mapping[int, Optional[str]]], pool: Sequence[str],
             il_eligible: frozenset, later: Mapping[str, tuple] = None,
             joining: Mapping[str, frozenset] = None, reserved: frozenset = frozenset(),
             stakes: Mapping = None, drop_config: Optional[injured_drop.Config] = None,
             tie_value: Mapping = None, nba_outs: Mapping = None,
             weekly_sd: Mapping = None, plan: Optional[PlanSpec] = None,
             decided: Mapping = None, fa_decided: Mapping = None,
             tag_chain: Optional[sb.TagChain] = None) -> MondayInputs:
    """MondayInputs from explicit parts, checked. rosters: {manager:
    (active, il)} in the horizon's first week, the ledger's pending moves
    applied; later: the same for the second week where it differs. The World's
    current week is the one before the anchor's, so the week engine reads the
    tags as the anchor's week's (simulator_betting.tag_week).

    tag_chain (TA1): the live line's chain for the week in progress
    (advice_live.line_chain), or None. With it the World's current week is the
    chain's week -- the season pass's data.current_week mid-week, so
    simulator_betting.hazard_anchor gives the baseline the pass's rate anchor --
    and every other chain tag is anchored at `anchor` (with_fetch_anchors)."""
    probe = World(nba_schedule, schedule_weeks, 0, durability_prior)
    aw = probe.week_of(anchor)
    if aw is None:
        raise ValueError(f"the tags' anchor {anchor} is in no fantasy week")
    if tag_chain is not None:
        if int(tag_chain.week_info[0]) != int(aw):
            raise ValueError(f"the line's chain is week {tag_chain.week_info[0]}'s but the tags were fetched "
                             f"{anchor} (week {aw})")
        tag_chain = with_fetch_anchors(tag_chain, statuses, anchor)
    world = World(nba_schedule, schedule_weeks, aw if tag_chain is not None else aw - 1, durability_prior)
    later = dict(later or {})
    joining = dict(joining or {})
    weeks = [w for w in horizon.weeks if w is not None]
    states = {}
    for m, (act, il) in rosters.items():
        if m not in adds_left or m not in keep or m not in opponents:
            raise KeyError(f"{m}: adds left, keep chances and opponents are all required")
        states[m] = ManagerState(m, tuple(act), tuple(il), int(shape[0]), int(shape[1]), int(adds_left[m]),
                                 dict(keep[m]), {w: opponents[m][w] for w in weeks},
                                 later.get(m), frozenset(joining.get(m, ())))
    inp = MondayInputs(season=season, horizon=tuple(horizon.weeks), world=world,
                       projections=dict(projections), statuses=dict(statuses), managers=states,
                       pool=tuple(pool), anchor=anchor, stakes=dict(stakes or {}), drop_config=drop_config,
                       kind=horizon.kind, il_eligible=frozenset(il_eligible),
                       tie_value=dict(tie_value or {}), nba_outs=dict(nba_outs or {}),
                       decided=dict(decided or {}), reserved=frozenset(reserved), weekly_sd=dict(weekly_sd or {}), plan=plan,
                       fa_decided=dict(fa_decided or {}), tag_chain=tag_chain)
    inp.check()
    return inp


# =============================================================================
# Moves and their prices
# =============================================================================

@dataclass(frozen=True)
class Move:
    manager: str
    kind: str
    add: str
    drop: Optional[str] = None
    to_il: Optional[str] = None
    screen_points: float = 0.0
    screen_starts: float = 0.0

    def describe(self) -> str:
        if self.kind == "il_stash":
            return f"add {self.add} to IL (no drop)"
        parts = [f"add {self.add}"]
        if self.drop:
            parts.append(f"drop {self.drop}")
        if self.to_il:
            parts.append(f"{self.to_il} to IL")
        return ", ".join(parts)


def il_player(move: "Move") -> Optional[str]:
    """Who the move puts in an IL slot at its window: an IL move's active
    player (to_il), or a stash's add himself (AR3); None for any other move."""
    if move.kind == "il_stash":
        return move.add
    return move.to_il


def known_for(move: "Move", window: int, followup: Optional[str] = None,
              next_window: Optional[int] = None, step: Optional[dict] = None) -> dict:
    """The move as the roster plan's KNOWN moves (roster_plan.build's `known`):
    {window week: {manager: {"il_place", "drop", "add", "il_activate"}}}.
    THE ONE ENCODING: the title term prices a move by rebuilding the plan with
    it, and the check against season_sim (scripts/advice_title_check.py) runs
    the pass with the same dict, so the two price the same thing.
    window: the horizon's first week (the move's window); the follow-up drop
    of an IL move happens at next_window (the horizon's second week).
    step: the plan's activation at the window (activation_step), applied
    with the move so the move is priced on the roster after it (44a)."""
    e = {"il_place": [], "drop": [], "add": [] if move.kind == "il_stash" else [move.add], "il_activate": []}
    if move.kind == "il_stash":
        if move.drop or move.to_il:
            raise ValueError(f"{move.describe()}: a stash names no drop and no other IL placement")
        e["add_il"] = [move.add]               # AR3: straight into the open slot (roster_plan._apply_known)
    if step:
        if int(step["week"]) != int(window):
            raise ValueError(f"the activation step is week {step['week']}'s, the move's window {window}")
        e["drop"].extend(step["drops"])              # AF1: a returner among them goes from his IL slot
        e["il_activate"].extend(step_stays(step))
        # the step's swap: the hurt player goes to IL, unless this move takes him off the roster
        e["il_place"].extend(n for n in step_places(step) if n != move.drop)
    if move.to_il:
        e["il_place"].append(move.to_il)
    if move.drop:
        e["drop"].append(move.drop)
    out = {int(window): {move.manager: e}}
    if followup:
        if next_window is None:
            raise ValueError(f"{move.describe()}: a follow-up drop needs the next window")
        out[int(next_window)] = {move.manager: {"il_place": [], "drop": [followup], "add": [],
                                                "il_activate": []}}
    return out


def merge_known(*parts) -> dict:
    """Known-move dicts merged per window and manager (lists concatenated). A player a later part drops isn't
    activated by an earlier one (move_ledger._net's rule; one part that does both still raises in the plan): Advice weighing a drop of the player a posted swap brings
    up used to drop him and then look for him in the IL slot (12-26, issue 174). The rest of the swap stands."""
    out: dict = {}
    for k in parts:
        for w, by_m in (k or {}).items():
            for m, e in by_m.items():
                t = out.setdefault(int(w), {}).setdefault(m, {"il_place": [], "drop": [], "add": [],
                                                              "il_activate": []})
                if t["il_activate"] and e.get("drop"):
                    gone = PlayerIndex({n: True for n in e["drop"]})
                    t["il_activate"] = [n for n in t["il_activate"] if gone.get(n) is None]
                for key in ("il_place", "drop", "add", "il_activate"):
                    t[key] = list(t[key]) + list(e.get(key) or [])
                if e.get("il_hold"):                       # 4c3: the do-nothing alternative only
                    t["il_hold"] = list(t.get("il_hold") or []) + list(e["il_hold"])
                if e.get("il_keep"):                       # 11-25: a mid-week decision held fixed
                    t["il_keep"] = list(dict.fromkeys(list(t.get("il_keep") or []) + list(e["il_keep"])))
                if e.get("add_il"):                        # AR3: a stash, straight into an open IL slot
                    t["add_il"] = list(t.get("add_il") or []) + list(e["add_il"])
                for key in ("il_stay", "il_early"):        # H55: the fourth option; early activation
                    if e.get(key):
                        t[key] = list(dict.fromkeys(list(t.get(key) or []) + list(e[key])))
    return out


def hold_known(inputs: "MondayInputs", manager: str, step: dict) -> dict:
    """The DO-NOTHING alternative to the activation step (4c3; LEAGUE_RULES
    rule 3) as known moves: at every horizon window the step's returners stay
    in their IL slots and the manager makes no move at all (roster_plan's
    "il_hold"). Raises if the step is not the horizon's first week's."""
    w1 = int(inputs.horizon[0])
    if int(step["week"]) != w1:
        raise ValueError(f"{manager}: the activation step is week {step['week']}'s, the horizon starts at {w1}")
    return {int(w): {manager: {"il_place": [], "drop": [], "add": [], "il_activate": [],
                               "il_hold": list(step["back"])}}
            for w in inputs.horizon if w is not None}


@dataclass(frozen=True)
class Priced:
    move: Move
    dwp: tuple              # win-chance change, horizon week 1 and 2 (0.0 with no matchup)
    wp_base: tuple          # the manager's win chance with no move (None with no matchup)
    dpts: tuple             # mean points change, horizon weeks
    dstarts: tuple          # mean started-games change, horizon weeks
    dT_horizon: float       # stake units
    dT_later: float         # stake units
    dpts_later: float       # his points after the horizon, the plan's rosters with - without
    lbar: float             # mean stake per win over the horizon (0: no stakes)
    followup_drop: Optional[str] = None
    dpts_later_by_week: tuple = ()    # ((week, points with - without the move), ...)
    dT_rs: float = 0.0      # the title change from regular-season weeks (stake units)
    dT_po: float = 0.0      # ... from bracket weeks (stake units)
    followup_standin: bool = False    # the follow-up drop is a plan stand-in (a placeholder pickup)
    # AR2 s.4: the title-odds change (dT_rs / rs_weight) per draw, (horizon weeks' draws at
    # price_sims, the later weeks' at long_sims) -- their means sum to it; each comparison
    # between two moves priced on the same inputs and sims is paired (common random numbers).
    # None without stakes. Never compared or printed.
    rs_draws: Optional[tuple] = field(default=None, compare=False, repr=False)
    # AR3: the week the plan activates the player this move puts in IL (a stash's add: "back
    # week N"), or None; and, for a move whose add the plan itself places in IL (a drop-paired
    # stash), the week the plan's replacement-level stand-in for him joins (it uses an add), or None
    back_week: Optional[int] = None
    standin_week: Optional[int] = None

    def flat(self) -> bool:
        """The points tie-break applies: the win chances cannot tell it apart."""
        return abs(self.dwp[0]) + abs(self.dwp[1]) < FLAT_WIN

    def title_odds(self, config: Optional[injured_drop.Config], regular_season: bool) -> Optional[float]:
        """The change in the phase's top prize as a probability (V2 s.6.1): the
        regular-season title through the regular season, the playoff title
        (champion) from the playoffs on. None without stakes."""
        if config is None or not self.lbar and not (self.dT_rs or self.dT_po):
            return None
        if regular_season:
            return self.dT_rs / config.rs_weight if config.rs_weight else None
        return self.dT_po / config.playoff_weight if config.playoff_weight else None

    def reason(self) -> str:
        s = f"{self.dstarts[0] + self.dstarts[1]:+.1f} starts"
        s += f"; win chance {100 * self.dwp[0]:+.1f}% this week, {100 * self.dwp[1]:+.1f}% next"
        if self.lbar:
            s += f"; title {self.dT_horizon + self.dT_later:+.4f}"
        if self.flat():
            s += f"; matchups decided: ranked on points ({self.dpts[0] + self.dpts[1]:+.1f})"
        if self.followup_drop:
            s += f"; next week drop {self.followup_drop} when {il_player(self.move)} returns"
        return s


@dataclass(frozen=True)
class Recommendation:
    manager: str
    top: Optional[Priced]          # None: no move clears the bar
    ranked: tuple                  # (score, Priced), best first (by key)
    weighting: str
    bar: float
    note: str = ""
    keys: tuple = ()               # the ranking keys, aligned with ranked

    def qualifying(self) -> list:
        """(score, Priced) of every move that beats standing pat (and the bar)."""
        return [sp for sp, k in zip(self.ranked, self.keys) if qualifies(k, self.bar)]


@dataclass(frozen=True)
class Advice:
    """One manager's advice after the contest is read (decision 4)."""
    manager: str
    rec: Recommendation
    top: Optional[Priced]
    top_score: Optional[float]
    also_wanted_by: tuple          # managers whose top move adds the same player
    backup: Optional[Priced]       # his best qualifying move whose add is nobody else's top
    backup_score: Optional[float]
    step: Optional[dict] = None    # the plan's activation at the advised window (activation_step)
    plan: Optional["Plan"] = None  # H53: the steps (plan.steps[0].priced is top), each step's also-wanted


# =============================================================================
# helpers
# =============================================================================

def protected(state: ManagerState, n: int) -> frozenset:
    """The top n by keep chance (decision 3a): roster_plan.protected_players,
    THE ONE PROTECTION FUNCTION (the plan's activation rule ranks with it too).
    A roster player with no keep chance RAISES, unless he joins by a pending
    claim (state.joining: no keep chance yet, never protected)."""
    keep = dict(state.keep)

    def chance(name):
        if name in keep:
            return keep[name]
        if name in state.joining:
            return None
        raise KeyError(f"no keep chance for {name}: the decision needs his team's keep chances")
    return roster_plan.protected_players(state.all_names(), chance, n)


def protected_for(inputs: "MondayInputs", manager: str, settings: "Settings") -> frozenset:
    """The manager's protected players (44b s.6): the top settings.protected;
    his keeper candidates (injured_drop keeper_candidates) when his team has
    little left to play for (injured_drop.little_left on his stakes at the
    horizon). The count is injured_drop.protected_count, the plan's own. A
    manager missing from inputs.stakes RAISES (44c); a world with no stakes
    states him as None (the top settings.protected).

    V5: a manager with a status rule (inputs.team_status) is protected by its
    protection instead: "top" the top settings.protected always, "candidates"
    his keeper candidates always ("plan": as above). The plan's own steps are
    the season pass's and never read the status: a player the plan's
    activation step drops at this window is gone whatever Advice protects, so
    he is not counted protected here (plan_protected is the plan's set)."""
    rule = (inputs.team_status or {}).get(manager)
    if rule is None or rule.protection == "plan":
        return plan_protected(inputs, manager, settings)
    st = inputs.managers[manager]
    cfg = inputs.drop_config
    if cfg is None:
        raise KeyError(f"{manager}'s team status protects by the keeper rules (injured_drop), and "
                       "these inputs carry no drop_config")
    n = int(settings.protected) if rule.protection == "top" else int(cfg.keeper_candidates)
    prot = protected(st, n)
    step = activation_step(inputs, manager)
    if step:
        prot = prot - frozenset(step["drops"])
    return frozenset(prot)


def plan_protected(inputs: "MondayInputs", manager: str, settings: "Settings") -> frozenset:
    """The protection the plan's own rules use (protected_for before V5): the
    top settings.protected, or his keeper candidates when he has little left."""
    st = inputs.managers[manager]
    cfg = inputs.drop_config
    if cfg is None:
        return protected(st, settings.protected)
    if manager not in inputs.stakes:
        # 44c: raise, don't default to the top 4 (the live path always has every manager's
        # stakes; a world without them states {manager: None})
        raise KeyError(f"no stakes for {manager}: the little-left check (44b s.6) needs his "
                       "team's TeamStakes to know how many keepers are protected")
    ts = inputs.stakes[manager]
    little = injured_drop.little_left(ts, cfg) if ts is not None else None
    return protected(st, injured_drop.protected_count(little, replace(cfg, protected_keepers=settings.protected)))


def back_next_week(inputs: MondayInputs, name: str, week: Optional[int]) -> bool:
    """Expected available from `week`'s window: no OFS, no override covering it."""
    if week is None:
        return False
    p = inputs.projections[name]
    if absence.season_out(inputs.status(name)):
        return False
    if week in (p.out_weeks or []):
        return False
    if p.return_week is not None and p.return_week > week:
        return False
    return True


def activation_step(inputs: MondayInputs, manager: str) -> Optional[dict]:
    """The plan's activation at the window advice is advising on (44a s.3):
    {"week", "back": [returners], "drops": [who the one rule drops],
    "place": [the hurt active players the plan puts in IL there: a swap] (the key only then),
    "standins": [drops that are plan stand-ins], "returns": {returner: his
    return date (ISO), for each activated before it, i.e. a mid-week returner
    the plan activates early (44c: the step text names the day)}} -- a drop
    may be one of "back" (AF1: step_il_drops) -- or None when the plan
    activates nobody of his there. The window is the horizon's first week:
    a chat move's next Monday, or a Monday move's own window, open until its
    close (44b s.2). A return needs no injury entry: the plan's own
    availability (roster_plan._available_from) decides, and a mid-week
    returner it chooses to activate early (44b s.4) is shown the same way."""
    w1 = int(inputs.horizon[0])
    P0 = _plan(inputs)
    v = (P0.get(w1) or {}).get(manager)
    if manager in inputs.prior:
        # H53: a later step's roster is after step 1, which carried the activation
        if v is not None and v.get("activated"):
            raise ValueError(f"{manager}: the plan activates {v['activated']} at week {w1} after the "
                             "earlier steps, which already carry the activation step")
        return None
    if v is None or not v.get("activated"):
        return None
    st = inputs.managers[manager]
    back, drops = list(v["activated"]), list(v.get("activation_drops") or [])
    stand = PlanSpec.standins(P0)
    # AF1: a drop is an active player, a plan stand-in, or a returner this step activates (the plan
    # drops him for a mid-week returner it activates at the same window): he goes from his IL slot
    if any(n not in st.il for n in back) or any(n not in st.active and n not in stand and n not in back
                                               for n in drops):
        raise ValueError(f"{manager}: the plan's week-{w1} activation ({back}, dropping {drops}) is not on "
                         f"the roster advice reads (active {sorted(st.active)}, IL {sorted(st.il)}): the "
                         "plan and the ledger's view disagree")
    day = window_day(inputs.plan, w1)
    returns = {}
    for n in back:
        rd = roster_plan._return_date(inputs.plan.args["players"].get(n))
        if rd is not None and rd > day:
            returns[n] = rd.isoformat()                  # 44c: activated before his return
    # 12-31: a SWAP -- the hurt active players the plan puts in the returners' slots (AP1; the plan's own record: who
    # else its step 2 moves in or out of IL is not the step's). Unsaid, the step left 16 active and no advice
    place = [n for n in v.get("swapped") or [] if n in st.active and n not in drops]
    return {"week": w1, "back": back, "drops": drops, "standins": [n for n in drops if n in stand],
            "returns": returns, **({"place": place} if place else {})}


def window_day(plan: "PlanSpec", week: int) -> date:
    """The plan's window day for `week`: the open start window's day (44b
    s.2, build's open_day), else that week's in its windows. Raises if the
    plan has no window for it."""
    a = plan.args
    if a.get("open_day") is not None and int(week) == int(a["start_week"]):
        return a["open_day"]
    for w, d in a.get("windows") or []:
        if int(w) == int(week):
            return d
    raise KeyError(f"the roster plan has no window for week {week}")


def step_stays(step: Optional[dict]) -> tuple:
    """The step's returners who are on the active roster after it: "back"
    without the ones the same step drops (AF1)."""
    return () if not step else tuple(n for n in step["back"] if n not in step["drops"])


def step_il_drops(step: Optional[dict]) -> tuple:
    """The step's returners the same step drops (AF1): straight from IL."""
    return () if not step else tuple(n for n in step["drops"] if n in step["back"])


def step_places(step: Optional[dict]) -> tuple:
    """The hurt active players the step puts in IL (12-31: a returner's slot, swapped)."""
    return () if not step else tuple(step.get("place") or ())


def after_step(st: ManagerState, step: Optional[dict]) -> tuple:
    """(active, IL, returners): the manager's roster after the activation
    step -- what the pick is a move from. Active: (active - drops) + (back -
    drops) - the players it puts in IL; IL: IL - back + those players; the
    returners: those who stay (AF1: a returner the step drops is on no roster)."""
    if not step:
        return tuple(st.active), tuple(st.il), ()
    back = step_stays(step)
    place = step_places(step)
    out = set(step["drops"]) | set(place)
    active = tuple(n for n in st.active if n not in out) + tuple(n for n in back if n not in st.active)
    return active, tuple(n for n in st.il if n not in step["back"]) + place, back


def _mv_ctx(inputs: MondayInputs, weeks: Sequence[int], sims: int, seed: int):
    """A marginal_value context from the horizon's first week through the last
    of `weeks`, every relevant player in it. It always STARTS at the horizon;
    the tags are anchored at inputs.anchor (their fetch date, on or before the
    horizon's first day: MVContext.tag_anchor), so a chat move's horizon sees
    only what is left of a tag's games. Callers read the weeks they want off
    roster_totals' by_week. TA1: with the line's chain (inputs.tag_chain) the
    tags are its, and the baseline's rate anchor is simulator_betting.
    hazard_anchor of the same world -- exactly what _scores' week engine draws."""
    last = max([int(w) for w in weeks] + [int(w) for w in inputs.weeks()])
    span = list(range(int(inputs.horizon[0]), last + 1))
    ck = (tuple(span), sims, seed)
    hit = inputs._ctx.get(ck)
    if hit is not None:
        return hit
    names = list(dict.fromkeys([n for st in inputs.managers.values() for n in st.all_names()]
                               + list(inputs.pool)))
    rosters = {m: list(st.active) for m, st in inputs.managers.items()}
    first = inputs.world.dates(span[0])[0]
    if inputs.anchor > first:
        raise ValueError(f"the tags' anchor {inputs.anchor} is after the horizon's first day {first}")
    ctx = mv.build_context({n: inputs.projections[n] for n in names}, rosters,
                           inputs.world.nba_schedule, inputs.world.schedule["weeks"],
                           "this_week", span[0] - 1, injury_statuses=inputs.statuses,
                           extra_players=names, durability_prior=inputs.world.durability_prior,
                           sims=sims, seed=seed, season=inputs.season, tag_anchor=inputs.anchor,
                           decided=screen_decided(inputs), **chain_kw(inputs))
    ctx.weeks = span
    ctx.days = [(d, w, inputs.world.teams_on(d)) for w in span for d in inputs.world.dates(w)]
    inputs._ctx[ck] = ctx
    return ctx


def chain_kw(inputs: MondayInputs) -> dict:
    """TA1: marginal_value.build_context's chain arguments -- the line's chain
    and the baseline's rate anchor simulate_week_matrix takes with it
    (hazard_anchor of the same world) -- or none."""
    if inputs.tag_chain is None:
        return {}
    return {"tag_chain": inputs.tag_chain, "baseline_anchor": sb.hazard_anchor(inputs.world)}


def screen_decided(inputs: MondayInputs) -> dict:
    """S3: what decides games on the screen (marginal_value): the report's
    verdicts on rostered players and free agents, and the live plays entries
    -- the same verdicts the prices read for rostered players (inputs.decided),
    plus the free agents' (inputs.fa_decided), which nothing prices."""
    rep = {**dict((inputs.fa_decided or {}).get("nba_report") or {}),
           **dict((inputs.decided or {}).get("nba_report") or {})}
    out = {}
    if rep:
        out["nba_report"] = rep
    # IJ2: the plays entries and the next game after each rest night (absence.plays_dates), rostered over free agents
    plays = {n: str(d) for blob in (inputs.fa_decided, inputs.decided) for n, d in absence.plays_dates(blob).items()}
    if plays:
        out["plays"] = plays
    return out


def _totals(ctx, roster) -> tuple:
    pts, starts, by_week = mv.roster_totals(ctx, list(roster))
    return float(pts.mean()), float(starts.mean()), {w: float(np.mean(v)) for w, v in by_week.items()}


# =============================================================================
# 1. The screen
# =============================================================================

def _screen_tot(ctx, roster, screen_weeks: Optional[Sequence[int]]) -> tuple:
    """(points, starts) of a static roster on the screen's context: the whole
    span (screen_weeks None: the horizon) or only `screen_weeks`' days. THE ONE
    SCREEN VALUE of a roster: candidate_moves ranks single moves by it and
    screen_total (AR4) ranks packages of moves by it."""
    if screen_weeks is None:
        p, s, _bw = _totals(ctx, roster)
        return p, s
    # AR1 (11-30): only the screen's weeks' days are summed (marginal_value.
    # roster_week_totals: the same day totals, so the same points as by_week's);
    # the starts are those weeks' too (screen_starts; nothing ranks on them)
    bw, starts = mv.roster_week_totals(ctx, list(roster), [int(w) for w in screen_weeks])
    return sum(float(np.mean(bw[int(w)])) for w in screen_weeks), float(starts.mean())


def screen_total(inputs: "MondayInputs", settings: "Settings", roster: Sequence[str],
                 screen_weeks: Optional[Sequence[int]] = None) -> tuple:
    """AR4: (points, starts) of a static roster on the screen candidate_moves
    uses for the same weeks (the same context, sims and seed: _screen_tot)."""
    ctx = _mv_ctx(inputs, inputs.weeks() if screen_weeks is None else [int(w) for w in screen_weeks],
                  settings.screen_sims, settings.seed)
    return _screen_tot(ctx, list(roster), None if screen_weeks is None else [int(w) for w in screen_weeks])


def candidate_moves(inputs: MondayInputs, manager: str, settings: Settings,
                    screen_weeks: Optional[Sequence[int]] = None,
                    per_point: Optional[Mapping[int, float]] = None,
                    drops_n: Optional[int] = None, adds_n: Optional[int] = None,
                    stash_n: int = 0) -> list:
    """Every move worth pricing, best screen value first.

    screen_weeks (Advice goals, modules/advice_goals): screen on the points in
    THESE weeks (marginal_value's by_week, the context spanning the horizon's
    first week through the last of them) instead of the horizon's -- a goal
    for week 12 screens week 12. None (every caller before the goals): the
    horizon, exactly as before.
    per_point (AR2, the title screen): {week: value of one point that week}
    (title_point_values); the screen value is sum_w per_point[w] x the week's
    expected points over those weeks, and the drops, adds and moves are ranked
    by it (Move.screen_points then carries that value, title-odds units).
    drops_n / adds_n: how many drops and adds the screen keeps (default
    settings.drops_screen / adds_screen). stash_n (with per_point): how many
    free agents out at the window are valued through the plan (docstring 1b)."""
    if per_point is not None and screen_weeks is not None:
        raise ValueError("candidate_moves: screen_weeks or per_point, not both")
    if per_point is not None and not per_point:
        raise ValueError("candidate_moves: per_point has no week")
    st = inputs.managers[manager]
    prot = protected_for(inputs, manager, settings)
    if per_point is not None:
        pp = {int(w): float(v) for w, v in per_point.items()}
        screen_weeks = sorted(pp)
    ctx = _mv_ctx(inputs, inputs.weeks() if screen_weeks is None else [int(w) for w in screen_weeks],
                  settings.screen_sims, settings.seed)
    R, IL, back = after_step(st, activation_step(inputs, manager))     # 44a: a move after the step
    n_drops = settings.drops_screen if drops_n is None else int(drops_n)
    n_adds = settings.adds_screen if adds_n is None else int(adds_n)

    def _tot(roster):
        if per_point is not None:
            bw, starts = mv.roster_week_totals(ctx, list(roster), screen_weeks)
            return sum(pp[w] * float(np.mean(bw[w])) for w in screen_weeks), float(starts.mean())
        return _screen_tot(ctx, roster, screen_weeks)

    base_p, base_s = _tot(R)

    def gain(roster):
        p, s = _tot(roster)
        return p - base_p, s - base_s

    moves: list = []
    lock = inputs.locked.get(manager, frozenset())      # H53: an earlier step's, never undone
    droppable = [n for n in R if n not in prot and n not in back and n not in lock]
    dcost = {d: -gain([n for n in R if n != d])[0] for d in droppable}
    drops = sorted(droppable, key=lambda d: (dcost[d], d))[:n_drops]
    pool = [n for n in inputs.pool]

    def best_adds(against):
        bp, _bs = _tot(against)
        vals = {}
        for f in pool:
            p, s = _tot(list(against) + [f])
            vals[f] = (p - bp, s)
        return sorted(pool, key=lambda f: (-vals[f][0], f))[:n_adds]

    # AR2: the title screen values an add who is out at the window through the plan (docstring 1b)
    stash = []
    if per_point is not None and stash_n > 0:
        outs = [f for f in pool if _out_at_window(inputs, f)]
        stash = sorted(outs, key=lambda f: (-float(inputs.projection(f).projected_fppg), f))[:int(stash_n)]
        pool = [f for f in pool if f not in set(outs)]       # a static roster cannot value them
    # AR3, THE HONEST STASH: an IL slot open at the window (after the activation step) and the
    # add IL-eligible there -> "+X to IL", no drop, and no drop-paired version of him
    il_open = len(IL) < st.il_capacity
    into = [f for f in stash if il_open and stash_eligible(inputs, f)]
    stash = [f for f in stash if f not in set(into)]
    for f in into:
        mo = Move(manager, "il_stash", f)
        moves.append(replace(mo, screen_points=_plan_title_value(inputs, manager, mo, ctx, pp)))
    sv: dict = {}                       # a stash add's plan value against the cheapest drop
    if drops:
        d0 = drops[0]
        adds = best_adds([n for n in R if n != d0])
        for d in drops:
            rest = [n for n in R if n != d]
            for f in adds:
                p, s = gain(rest + [f])
                moves.append(Move(manager, "add_drop", f, drop=d, screen_points=p, screen_starts=s))
            for f in stash:
                if f not in sv:
                    sv[f] = _plan_title_value(inputs, manager, Move(manager, "add_drop", f, drop=d0), ctx, pp)
                moves.append(Move(manager, "add_drop", f, drop=d, screen_points=sv[f] + dcost[d0] - dcost[d]))
    if len(R) < st.active_capacity:                      # an open ACTIVE spot only
        for f in best_adds(list(R)):
            p, s = gain(list(R) + [f])
            moves.append(Move(manager, "add_open", f, screen_points=p, screen_starts=s))
        for f in stash:
            mo = Move(manager, "add_open", f)
            moves.append(replace(mo, screen_points=_plan_title_value(inputs, manager, mo, ctx, pp)))
    newly_out = [n for n in R if n not in back and n not in lock and inputs.il_ok(n)]
    if newly_out and (len(R) >= st.active_capacity or (real_on(inputs) and len(IL) < st.il_capacity)):
        for pl in newly_out:
            rest = [n for n in R if n != pl]
            adds = best_adds(rest)
            if len(IL) < st.il_capacity:
                for f in adds:
                    p, s = gain(rest + [f])
                    moves.append(Move(manager, "il_add", f, to_il=pl, screen_points=p, screen_starts=s))
            else:
                for x in IL:
                    if x in prot or x in lock:
                        continue
                    for f in adds:
                        p, s = gain(rest + [f])
                        moves.append(Move(manager, "il_swap", f, drop=x, to_il=pl,
                                          screen_points=p, screen_starts=s))
    moves.sort(key=lambda mo: (-mo.screen_points, mo.kind, mo.add, mo.drop or "", mo.to_il or ""))
    return moves


def stash_eligible(inputs: MondayInputs, name: str) -> bool:
    """AR3: may this free agent go straight into an IL slot at the move's
    window (rule 2; a claim must be eligible on the joining Monday)? A Monday
    move: his Yahoo tag now (move_ledger.tag_il_eligible, the one definition:
    Yahoo enforces only its own tag). A chat move: the plan's rule for that
    Monday (roster_plan.out_all_week: an injury entry out for that whole week,
    entry-as-O), the rule chat_il_eligible gives rostered players."""
    if inputs.kind == MONDAY:
        from .move_ledger import tag_il_eligible
        return tag_il_eligible(inputs.statuses.get(name, "HEALTHY"))
    return roster_plan.out_all_week(inputs.projection(name), int(inputs.horizon[0]))


def honest_stash(inputs: MondayInputs, manager: str, moves: Sequence["Move"]) -> list:
    """AR3 follow-up (12-01, the first nightly on AR3): the honest stash for
    EVERY goal's list, not only Rest of season's screen. AR2's union brought
    the Wk 13-15 goals' drop-paired moves of a stash-able free agent ("+Chet
    -Okongwu": the plan's free stand-in fills the hole) back into Rest of
    season, where they outranked "+Chet to IL". When an IL slot is open at the
    window (il_open_at_window), every move adding a free agent who is out for
    the WHOLE window week (roster_plan.out_all_week: the plan would put him in
    IL there anyway; a short O tag is not enough) and IL-eligible there
    (stash_eligible) becomes that free agent's one il_stash, at the first such
    move's place; the rest are kept as they are. No slot open: the moves
    unchanged."""
    moves = list(moves)
    if not moves or not il_open_at_window(inputs, manager):
        return moves
    ok: dict = {}
    seen: set = set()
    out = []
    for mo in moves:
        x = mo.add
        if mo.kind != "il_stash":
            if x not in ok:
                ok[x] = (roster_plan.out_all_week(inputs.projection(x), int(inputs.horizon[0]))
                         and stash_eligible(inputs, x))
            if not ok[x]:
                out.append(mo)
                continue
        if x in seen:
            continue
        seen.add(x)
        out.append(mo if mo.kind == "il_stash" else Move(manager, "il_stash", x))
    return out


def il_open_at_window(inputs: MondayInputs, manager: str) -> bool:
    """AR3: an IL slot open at the advised window, after the plan's activation
    step (the step's returners out of IL) and the manager's earlier plan steps."""
    st = inputs.managers[manager]
    _R, IL, _back = after_step(st, activation_step(inputs, manager))
    return len(IL) < st.il_capacity


def _out_at_window(inputs: MondayInputs, name: str) -> bool:
    """A free agent the title screen values through the plan: out at the move's
    window -- an O or OFS tag now, or the window's week among his projection's
    out weeks. Only which adds take a plan build; the plan decides the rest."""
    if inputs.status(name) in OUT_TAGS:
        return True
    p = inputs.projections.get(name)
    return p is not None and int(inputs.horizon[0]) in {int(w) for w in (p.out_weeks or [])}


def _plan_title_value(inputs: MondayInputs, manager: str, mo: Move, ctx, per_point: Mapping[int, float]) -> float:
    """The title screen's value of a move through the plan (AR2): the season
    pass's plan rebuilt with the move (known_for at the move's window, the
    activation step, the plan's own follow-up for an IL move) against the plan
    as it stands, each week's ACTIVE roster valued on the screen's context
    (the plans' stand-ins added, as _later_ctx does) at per_point -- the
    price's later-weeks term on every screened week, at screen_sims."""
    w1, w2 = inputs.horizon
    fu = _followup(inputs, manager, mo)[0] if il_player(mo) else None
    P = _plan(inputs, known_for(mo, w1, fu, w2, step=activation_step(inputs, manager)))
    P0 = pat_plan(inputs)
    for Q in (P0, P):
        mv.add_players(ctx, PlanSpec.standins(Q))
    v = 0.0
    for w, x in per_point.items():
        a, b = P[int(w)][manager]["active"], P0[int(w)][manager]["active"]
        if sorted(a) == sorted(b):
            continue
        pa = mv.roster_week_totals(ctx, list(a), [int(w)])[0][int(w)]
        pb = mv.roster_week_totals(ctx, list(b), [int(w)])[0][int(w)]
        v += float(x) * float(np.mean(pa) - np.mean(pb))
    return v


def finalists(moves: Sequence[Move], settings: Settings, n: Optional[int] = None) -> list:
    """The best `finalists` (or n) by screen value, plus the best move of every
    kind (so an IL move is always priced when one exists)."""
    out = list(moves[:settings.finalists if n is None else int(n)])
    for k in KINDS:
        best = next((mo for mo in moves if mo.kind == k), None)
        if best is not None and best not in out:
            out.append(best)
    return out


# =============================================================================
# 2. Pricing
# =============================================================================

def week_roster(inputs: MondayInputs, st: ManagerState, move: Optional[Move], k: int,
                followup: Optional[str]) -> tuple:
    """(players on the roster, players in IL slots) in horizon week k: the
    first week's roster, or the second week's when the ledger's pending moves
    for that window change it (ManagerState.later), with the move applied."""
    if k == 1 and st.later is not None:
        players = set(st.later[0]) | set(st.later[1])
        il = set(st.later[1])
    else:
        players = set(st.roster())
        il = set(st.il)
    if move is not None:
        players.add(move.add)
        if move.drop:
            players.discard(move.drop)
            il.discard(move.drop)
        ip = il_player(move)
        if ip and ip in players:
            il.add(ip)
        if k == 1 and ip and followup is not None:
            il.discard(ip)
            players.discard(followup)
    return frozenset(players), frozenset(il)


def _scores(inputs: MondayInputs, manager: str, players: frozenset, il: frozenset, week: int,
            settings: Settings) -> tuple:
    key = (manager, players, il, week, settings.price_sims)
    hit = inputs._sims.get(key)
    if hit is not None:
        return hit
    tp = {manager: TeamProjections(manager, {n: inputs.projection(n) for n in sorted(players)},
                                   weekly_std_dev=float(inputs.weekly_sd.get(manager,
                                                                             DEFAULT_WEEKLY_STD_DEV)))}
    draws = sb.KeyedDraws(settings.seed, settings.price_sims)
    extra = {"nba_outs": dict(inputs.nba_outs)} if inputs.nba_outs else {}
    if inputs.decided:                                 # IA1, as nba_outs
        extra["decided"] = dict(inputs.decided)
    nights = (inputs.fa_decided or {}).get("rest_out")  # IJ2: an added free agent's rest night costs one game too
    if nights:
        extra["decided"] = {**extra.get("decided", {}),
                            "rest_out": {**nights, **((inputs.decided or {}).get("rest_out") or {})}}
    # TA1: the line's chain when there is one (the season pass's own call), else the fetch date
    tags = {"tag_chain": inputs.tag_chain} if inputs.tag_chain is not None else {"tag_anchor": inputs.anchor}
    res = sb.simulate_week_matrix(inputs.world, tp, inputs.world.week(week), inputs.statuses, draws,
                                  managers=[manager], il_mask={manager: set(il)}, **tags, **extra)[manager]
    out = (res["score"] + float(inputs.banked.get((manager, week), 0.0)), res["games"])
    inputs._sims[key] = out
    return out


def _win(mine: np.ndarray, theirs: np.ndarray, tie: float = 0.5) -> float:
    """P(mine wins): a tied week counts `tie` (0.5 a regular-season T; 1 or 0
    in a bracket week, where the higher seed takes it)."""
    return float(np.mean(mine > theirs) + float(tie) * np.mean(mine == theirs))


def _win_draws(mine: np.ndarray, theirs: np.ndarray, tie: float = 0.5) -> np.ndarray:
    """Per draw: 1 a win, `tie` a tie, 0 a loss (_win, unaveraged; the one
    per-draw win indicator, advice_goals uses it)."""
    return (mine > theirs).astype(float) + float(tie) * (mine == theirs)


def title_leverage(inputs: MondayInputs, manager: str, week: Optional[int]) -> float:
    """L_w, THE TITLE LEVERAGE (AR2 s.1): how much the manager's League
    Championship odds move with week w's matchup,
        P(League Champion | wins week w) - P(League Champion | loses week w),
    in probability units. It is NOT computed here: it is the stakes file's
    causal (near-tie) leverage, which title_odds_run.stakes reads off the
    title-odds run's own iterations (rs_leverage_causal: among iterations
    whose week-w margin is within the near-tie band; a T is in neither group;
    a week never won or never lost in the band is null, worth 0), mapped by
    drop_inputs to WeekStake.rs_leverage and priced by
    injured_drop.win_value_parts -- the one price of a win. This is that
    price's regular-season part over rs_weight. 0 without stakes."""
    cfg = inputs.drop_config
    if cfg is None or not cfg.rs_weight:
        return 0.0
    return _leverage_parts(inputs, manager, week)[0] / cfg.rs_weight


def title_point_values(inputs: MondayInputs, manager: str) -> dict:
    """{week: the League Championship odds one expected point is worth that
    week} for every week from the horizon's first that the stakes price for
    the regular-season title: injured_drop.point_value_parts' regular-season
    part over rs_weight, i.e. title_leverage x the week's margin density (the
    one price of a point, as price()'s later-weeks term uses). Weeks with no
    value (a bracket week, a null leverage) are left out. {} without stakes."""
    ts = inputs.stakes.get(manager)
    cfg = inputs.drop_config
    if ts is None or cfg is None or not cfg.rs_weight:
        return {}
    first = int(inputs.horizon[0])
    out = {}
    for w in sorted(ts.weeks):
        if int(w) < first:
            continue
        v = injured_drop.point_value_parts(ts.weeks[w], cfg)[0] / cfg.rs_weight
        if v:
            out[int(w)] = v
    return out


def _leverage_parts(inputs: MondayInputs, manager: str, week: Optional[int]) -> tuple:
    """(rs part, playoff part) of the stake per win in `week`, stake units."""
    ts = inputs.stakes.get(manager)
    if week is None or ts is None or inputs.drop_config is None:
        return 0.0, 0.0
    ws = ts.weeks.get(week)
    if ws is None:
        return 0.0, 0.0
    return injured_drop.win_value_parts(ws, inputs.drop_config)     # the one price (causal leverage)


def _leverage(inputs: MondayInputs, manager: str, week: Optional[int]) -> float:
    return sum(_leverage_parts(inputs, manager, week))


def _plan(inputs: MondayInputs, extra: Optional[dict] = None, *, prior: bool = True,
          season: bool = False) -> dict:
    """The season pass's roster plan, with `extra` known moves (a move,
    known_for) or as it stands; its stand-ins registered so their projections
    resolve (MondayInputs.projection). prior (H53): with the plan's earlier
    steps (MondayInputs.prior) -- False for an opponent's roster. season (AP1):
    the season pass's own plan, open spots filled (an opponent's roster)."""
    if inputs.plan is None:
        raise ValueError("no roster plan (PlanSpec) on the inputs")
    earlier = getattr(inputs, "prior", None) if prior else None
    if earlier:
        extra = merge_known(*[earlier[m] for m in sorted(earlier)], extra or {})
    if extra and isinstance(extra, dict) and getattr(inputs, "horizon", None) is not None:
        extra = _hold_midweek(inputs, extra)       # (a stub with no horizon -- a unit test -- passes through)
    P = (inputs.plan.season() if season else inputs.plan).plan(extra)
    sig = lambda x: (x.nba_team, list(x.positions), x.projected_fppg, x.projected_gp)
    clash = {n: p for n, p in PlanSpec.standins(P).items()
             if n in inputs._standins and sig(inputs._standins[n]) != sig(p)}
    if clash:
        # A stand-in's name carries its level to 0.1 (roster_plan), his projection the exact
        # level; a move changes the pool, so the move's plan can make a stand-in whose level
        # differs only past the first decimal. In ONE plan the name is unique (the season pass
        # is never confused); advice values two plans side by side, so the newcomer gets a
        # name of his own here -- in a copy of the plan, never the cached one.
        P = _renamed(P, {n: f"{n} [{p.projected_fppg:.6f}]" for n, p in clash.items()})
    for n, p in PlanSpec.standins(P).items():
        old = inputs._standins.get(n)
        if old is not None and sig(old) != sig(p):
            raise ValueError(f"two different stand-ins named {n!r}")
        inputs._standins[n] = p
    return P


def opponents_plan(inputs: MondayInputs) -> dict:
    """The plan an opponent's roster is read off: without the manager's own
    earlier steps (H53) and as the season pass plays it (AP1)."""
    return _plan(inputs, prior=False, season=True)


def pat_plan(inputs: MondayInputs) -> dict:
    """What a move is measured against: the plan as these inputs find it, or,
    for a held start's (AP1), the plan of the inputs it was made from."""
    return _plan(inputs if inputs.origin is None else inputs.origin)


def real_on(inputs: MondayInputs) -> bool:
    """AP1: real plans are on for these inputs (their roster plan's `real`)."""
    plan = getattr(inputs, "plan", None)
    return plan is not None and plan.args.get("real") is not None


def with_open(inputs: MondayInputs, through: int) -> MondayInputs:
    """AP1: the inputs with every manager's open spots left open through week
    `through` (roster_plan.build's open_through). Unchanged with real plans off."""
    if not real_on(inputs):
        return inputs
    want = {m: int(through) for m in inputs.managers}
    if (inputs.plan.args.get("open_through") or {}) == want:
        return inputs
    return replace(inputs, plan=PlanSpec({**inputs.plan.args, "open_through": want}))


def held_start(inputs: MondayInputs, manager: str) -> Optional[MondayInputs]:
    """AP1: the second starting point: every returner of the activation step
    stays in IL at this window (roster_plan's "il_stay") and comes back at the
    next, the window still open for moves. None when real plans are off, with
    no returner, for a later plan step, or when keep_offer refuses (the one
    rule: a Monday window open today, each returner still tagged IL-eligible)."""
    if not real_on(inputs) or inputs.prior.get(manager):
        return None
    step = activation_step(inputs, manager)
    if keep_offer(inputs, manager, step):
        return None
    prior = dict(inputs.prior)
    prior[manager] = keep_known(inputs, manager, step, ())
    locked = dict(inputs.locked)
    locked[manager] = frozenset(locked.get(manager, ())) | frozenset(step["back"])
    return replace(inputs, prior=prior, locked=locked, origin=inputs)


def plan_facts(inputs: MondayInputs, manager: str, P: dict, followups: Sequence[Optional[str]] = ()) -> dict:
    """AP1: what a plan P says in words: "start" ("hold" on a held start, else
    "now"), "held" (who stays in IL), "open" (active spots P leaves empty at the
    move's window) and "next": the next window's returners and the real players
    P drops there that standing pat's plan doesn't, the moves' own follow-up
    drops left out (their line says them); None when nothing new is dropped and
    nobody was held."""
    w1, w2 = inputs.horizon
    held = [] if inputs.origin is None else list(activation_step(inputs.origin, manager)["back"])
    out = {"start": "hold" if held else "now", "held": held,
           "open": int((P[int(w1)][manager]).get("open") or 0), "next": None}
    if w2 is not None and int(w2) in P:
        v, v0 = P[int(w2)][manager], pat_plan(inputs)[int(w2)][manager]
        stand = PlanSpec.standins(P)
        drops = [n for n in v.get("activation_drops") or [] if n not in stand
                 and n not in (v0.get("activation_drops") or []) and n not in set(followups)]
        back = list(v.get("activated") or [])        # everyone back that day: a drop is never said without who for
        if drops or held:
            out["next"] = {"week": int(w2), "day": window_day(inputs.plan, int(w2)).isoformat(),
                           "back": back, "drops": drops}
    return out


def midweek_kept(inputs: MondayInputs, manager: str) -> list:
    """The mid-week returners the plan AS IT STANDS keeps in IL at the advised
    window (44b s.4: the window measures "activate now or keep him to the next
    window", and chose keep). Read off the plan with the ledger's known moves
    only -- no move, no plan step -- so the decision is made ONCE, on the base
    roster (11-25, Nick's real-data failure in the goals: a move re-decided it,
    flipped it to "activate now" and added an activation drop no step priced
    or showed). A "activate now" decision needs no holding: activation_step
    carries it (the step's il_activate) with every move."""
    w1 = int(inputs.horizon[0])
    v = (inputs.plan.plan(None).get(w1) or {}).get(manager) or {}
    return sorted(e["player"] for e in v.get("midweek") or [] if not e.get("activate"))


def _hold_midweek(inputs: MondayInputs, extra: dict) -> dict:
    """extra (known moves: a move, a plan's steps, a hold) with each moving
    manager's base mid-week decision held at the advised window: "il_keep"
    for every returner midweek_kept names, unless the moves themselves drop or
    activate him there. A move never re-decides it; if activating him early
    becomes worth it after a move, that is a step of its own, not a silent
    consequence (roster_plan's il_keep)."""
    w1 = int(inputs.horizon[0])
    movers = sorted({m for by_m in extra.values() for m in by_m})
    add = {}
    for m in movers:
        kept = midweek_kept(inputs, m)
        if not kept:
            continue
        e = (extra.get(w1) or {}).get(m) or {}
        gone = set(e.get("drop") or []) | set(e.get("il_activate") or []) | set(e.get("il_early") or [])
        keep = [n for n in kept if n not in gone]
        if keep:
            add.setdefault(w1, {})[m] = {"il_place": [], "drop": [], "add": [], "il_activate": [],
                                         "il_keep": keep}
    return merge_known(extra, add) if add else extra


def _renamed(P: dict, names: Mapping) -> dict:
    """Plan P with stand-ins renamed (names: old -> new), every week and list."""
    from copy import copy as _copy
    f = lambda n: names.get(n, n)
    out = {}
    for w, wk in P.items():
        out[w] = {}
        for m, v in wk.items():
            v2 = dict(v)
            for k in ("active", "il", "added", "dropped"):
                if k in v2 and isinstance(v2[k], list):
                    v2[k] = [f(x) if isinstance(x, str) else x for x in v2[k]]
            st = {}
            for n, pr in v.get("standins", {}).items():
                if n in names:
                    pr = _copy(pr)
                    pr.player_name = names[n]
                st[f(n)] = pr
            v2["standins"] = st
            out[w][m] = v2
    return out


def plan_roster(P: dict, manager: str, week: int) -> tuple:
    """(players on the roster, players in IL slots) in `week`, as plan P has them."""
    wk = P.get(int(week))
    if wk is None or manager not in wk:
        raise KeyError(f"the roster plan has no week {week} for {manager}")
    v = wk[manager]
    return frozenset(v["active"]) | frozenset(v["il"]), frozenset(v["il"])


def grid_roster(P: dict, manager: str, week: int) -> tuple:
    """GD1: (active, il) in `week` as plan P has them, REAL players only (sorted
    lists; the plan's stand-ins are not players, so the grid never draws them):
    the roster the games grid counts a plan's week on (hub_v2.ranges.PlanRoster),
    so a grid and the win % priced on P read one plan (12-21: Franz Wagner's
    return at the next window). RAISES like plan_roster for a week P lacks."""
    wk = P.get(int(week))
    if wk is None or manager not in wk:
        raise KeyError(f"the roster plan has no week {week} for {manager}")
    v = wk[manager]
    stand = set(PlanSpec.standins(P))
    return (sorted(n for n in v["active"] if n not in stand), sorted(n for n in v["il"] if n not in stand))


def grid_rosters(P: dict, manager: str, weeks: Sequence[int]) -> dict:
    """{week: [active, il]} (grid_roster) for each of `weeks` P has: JSON-able."""
    out = {}
    for w in weeks:
        if int(w) in P and manager in P[int(w)]:
            a, i = grid_roster(P, manager, int(w))
            out[int(w)] = [a, i]
    return out


def roster_diff(base: Mapping, other: Mapping) -> dict:
    """GD1: {str(week): {"a+", "a-", "i+", "i-"}} -- what grid_rosters `other`
    changes against `base` in each week (players into / out of the active
    roster, into / out of the IL slots; empty keys and unchanged weeks left
    out): the compact form advice_latest.json carries per option."""
    out = {}
    for w in sorted({int(x) for x in other}):
        a1, i1 = other.get(w) or other.get(str(w))
        b = base.get(w) or base.get(str(w))
        if b is None:
            raise KeyError(f"week {w}: no base roster to compare with")
        a0, i0 = b
        e = {"a+": sorted(set(a1) - set(a0)), "a-": sorted(set(a0) - set(a1)),
             "i+": sorted(set(i1) - set(i0)), "i-": sorted(set(i0) - set(i1))}
        e = {k: v for k, v in e.items() if v}
        if e:
            out[str(w)] = e
    return out


def apply_diff(base: Mapping, diff: Mapping, weeks: Sequence[int]) -> dict:
    """roster_diff's inverse: {week: [active, il]} for each of `weeks` (base's,
    with diff's changes applied). RAISES when base lacks a week."""
    out = {}
    for w in weeks:
        b = base.get(int(w)) or base.get(str(w))
        if b is None:
            raise KeyError(f"week {w}: no base roster")
        e = diff.get(str(w)) or diff.get(int(w)) or {}
        a = [n for n in b[0] if n not in set(e.get("a-") or [])] + list(e.get("a+") or [])
        i = [n for n in b[1] if n not in set(e.get("i-") or [])] + list(e.get("i+") or [])
        out[int(w)] = [sorted(a), sorted(i)]
    return out


def _week_points(ctx, roster: Sequence[str], week: int) -> float:
    """Mean startable points of `roster` (active players) in `week`, by
    marginal_value. Every name must be in the context: roster_totals would
    skip a missing one silently."""
    missing = [n for n in roster if ctx.players.canonical(n) is None]
    if missing:
        raise KeyError(f"not in the valuation context: {missing}")
    bw = mv.roster_totals(ctx, list(roster))[2]
    if int(week) not in bw:
        raise KeyError(f"week {week} is not in the valuation context's span")
    return float(np.mean(bw[int(week)]))


def _later_weeks(inputs: MondayInputs, manager: str) -> list:
    ts = inputs.stakes.get(manager)
    if ts is None:
        return []
    last_h = max(inputs.weeks())
    return [w for w in range(last_h + 1, int(ts.last_week) + 1) if w in ts.weeks]


def _later_ctx(inputs: MondayInputs, weeks: Sequence[int], sims: int, seed: int, plans: Sequence[dict]):
    """The valuation context over the horizon and `weeks`, with every stand-in
    of `plans` added (marginal_value.add_players)."""
    ctx = _mv_ctx(inputs, weeks, sims, seed)
    for P in plans:
        mv.add_players(ctx, PlanSpec.standins(P))
    return ctx


def followup_drop(inputs: MondayInputs, manager: str, move: Move, settings: Settings) -> Optional[str]:
    """Next week's drop when the IL'd player returns: THE PLAN'S (44a). The
    plan is rebuilt with the move (and the activation step) at its window; he
    is in IL there only if the plan keeps him (an injury entry out on the
    window day: roster_plan._available_from; otherwise the plan activates him
    at once), and if the plan activates him at next week's window, the
    follow-up is the player the one activation rule drops there
    (roster_plan.activation_drops: the least long-run value, never protected,
    never the returner; a stand-in valued at his level). None if he is not
    back next week, there is no next week, or the team has room for him."""
    return _followup(inputs, manager, move)[0]


def _followup(inputs: MondayInputs, manager: str, move: Move) -> tuple:
    """(the follow-up drop or None, whether he is a plan stand-in). AF1: the
    follow-up can be the IL'd player himself (the plan activates him at the
    next window with room, then drops him there for a mid-week returner): he
    goes from his IL slot, and the texts say so."""
    ip = il_player(move)
    if not ip or inputs.horizon[1] is None:
        return None, False
    w1, w2 = inputs.horizon
    P = _plan(inputs, known_for(move, w1, step=activation_step(inputs, manager)))
    if ip not in plan_roster(P, manager, w1)[1]:
        return None, False                       # the plan never held him in IL: activated at once
    v = P[int(w2)][manager]
    if ip not in (v.get("activated") or []):
        return None, False                       # the plan keeps him in IL: not back
    drops = list(v.get("activation_drops") or [])
    if not drops:
        return None, False                       # room for him: nobody goes
    return drops[0], drops[0] in PlanSpec.standins(P)


def _price_base(inputs: MondayInputs, manager: str, settings: Settings, base_plan: Optional[dict] = None) -> dict:
    """What every move of the manager is priced against: the plan as it stands
    (his earlier steps included, H53), his opponents' rosters in the plan
    WITHOUT his earlier steps (the same opponents for every step, so the
    steps' win-chance gains telescope), the stakes. base_plan (4c3): another
    plan for HIS rosters -- the do-nothing plan the activation step and the
    whole plan are measured against; the opponents are unchanged."""
    st = inputs.managers[manager]
    hz = list(inputs.horizon)
    P0 = pat_plan(inputs) if base_plan is None else base_plan
    Popp = opponents_plan(inputs)
    base = [None if w is None else plan_roster(P0, manager, w) for w in hz]
    base_sc, opp_sc, ties = [None, None], [None, None], [0.5, 0.5]
    for k, w in enumerate(hz):
        if w is None:
            continue
        base_sc[k] = _scores(inputs, manager, *base[k], w, settings)
        o = st.opponents[w]
        if o is not None:
            opp_sc[k] = _scores(inputs, o, *plan_roster(Popp, o, w), w, settings)[0]
            ties[k] = float(inputs.tie_value.get((manager, w), 0.5))
    wp_base = tuple(None if opp_sc[k] is None else _win(base_sc[k][0], opp_sc[k], ties[k])
                    for k in (0, 1))
    parts = [_leverage_parts(inputs, manager, w) for w in hz]
    levs = [a + b for a, b in parts]
    return {"hz": hz, "P0": P0, "base_sc": base_sc, "opp_sc": opp_sc, "ties": ties, "wp_base": wp_base,
            "parts": parts, "levs": levs, "lbar": float(np.mean(levs)) if any(levs) else 0.0,
            "later": _later_weeks(inputs, manager), "ts": inputs.stakes.get(manager)}


def _measure(inputs: MondayInputs, manager: str, settings: Settings, b: dict, P: dict) -> dict:
    """Plan P against the base b: the two weeks' win-chance, points and starts
    changes, the title term (horizon, later weeks, by race)."""
    hz, P0 = b["hz"], b["P0"]
    dwp, dpts, dst = [0.0, 0.0], [0.0, 0.0], [0.0, 0.0]
    cfg = inputs.drop_config
    rsw = float(cfg.rs_weight) if cfg is not None and cfg.rs_weight else 0.0
    h_draws = np.zeros(settings.price_sims) if rsw else None     # AR2 s.4: the title change per draw
    for k, w in enumerate(hz):
        if w is None:
            continue
        players, il = plan_roster(P, manager, w)
        sc, games = _scores(inputs, manager, players, il, w, settings)
        if b["opp_sc"][k] is not None:
            dwp[k] = _win(sc, b["opp_sc"][k], b["ties"][k]) - b["wp_base"][k]
            if h_draws is not None and b["parts"][k][0]:
                h_draws = h_draws + (b["parts"][k][0] / rsw) * (
                    _win_draws(sc, b["opp_sc"][k], b["ties"][k])
                    - _win_draws(b["base_sc"][k][0], b["opp_sc"][k], b["ties"][k]))
        dpts[k] = float(np.mean(sc - b["base_sc"][k][0]))
        dst[k] = float(np.mean(games - b["base_sc"][k][1]))
    levs, parts = b["levs"], b["parts"]
    l_draws = None
    dT_h = sum(levs[k] * dwp[k] for k in (0, 1))
    dT_rs = sum(parts[k][0] * dwp[k] for k in (0, 1))
    dT_po = sum(parts[k][1] * dwp[k] for k in (0, 1))
    dT_l, dpl, by_w = 0.0, 0.0, []
    if b["later"]:
        lctx = _later_ctx(inputs, b["later"], settings.long_sims, settings.seed, [P0, P])
        for w in b["later"]:
            a = P[int(w)][manager]["active"]
            bb = P0[int(w)][manager]["active"]
            d = 0.0 if sorted(a) == sorted(bb) else _week_points(lctx, a, w) - _week_points(lctx, bb, w)
            dpl += d
            by_w.append((w, round(d, 3)))
            pv_rs, pv_po = injured_drop.point_value_parts(b["ts"].weeks[w], inputs.drop_config)
            dT_l += (pv_rs + pv_po) * d
            dT_rs += pv_rs * d
            dT_po += pv_po * d
            if rsw and pv_rs and d:
                per = (mv.roster_totals(lctx, list(a))[2][int(w)] - mv.roster_totals(lctx, list(bb))[2][int(w)])
                l_draws = (pv_rs / rsw) * per if l_draws is None else l_draws + (pv_rs / rsw) * per
    rs_draws = None
    if rsw:
        rs_draws = (h_draws, l_draws if l_draws is not None else np.zeros(int(settings.long_sims)))
    return {"dwp": tuple(dwp), "dpts": tuple(dpts), "dstarts": tuple(dst), "dT_horizon": dT_h,
            "dT_later": dT_l, "dpts_later": dpl, "by_week": tuple(by_w), "dT_rs": dT_rs, "dT_po": dT_po,
            "rs_draws": rs_draws}


def price(inputs: MondayInputs, manager: str, moves: Sequence[Move], settings: Settings,
          followups: Optional[Mapping] = None) -> list:
    """Each move's two weekly win-chance changes and its title-odds change.

    THE ROSTERS ARE THE SEASON PASS'S (HANDOFF_ADVICE_TITLE_TERM s.2): the
    roster plan as it stands (PlanSpec.plan()) is the "no move" baseline, and
    the plan rebuilt with the move as known moves at its window (known_for;
    an IL move's follow-up drop at the next window) is the move. So the
    horizon weeks see what the pass sees -- an IL occupant back at the next
    window, a stand-in in an open spot, an 18b drop -- and the weeks after the
    horizon are a STATIC roster: dpts_w = his expected startable points in
    week w on the plan's roster with the move minus without it
    (marginal_value), however far below replacement that is. No replacement
    cap (C2's streaming assumption is gone: the pass does not stream).
    dT_later = sum_w injured_drop.point_value(stake_w) x dpts_w. The opponent's
    roster in the horizon is the baseline plan's (without the manager's own
    earlier plan steps, H53).
    followups: {move: follow-up drop} to price a given follow-up (the check
    against season_sim prices the list's); else followup_drop chooses it."""
    w1, w2 = list(inputs.horizon)
    b = _price_base(inputs, manager, settings)
    step = activation_step(inputs, manager)
    out = []
    for mo in moves:
        fs = False
        if followups is not None and mo in followups:
            fu = followups[mo]
        else:
            fu, fs = _followup(inputs, manager, mo) if il_player(mo) else (None, False)
        P = _plan(inputs, known_for(mo, w1, fu, w2, step=step))
        r = _measure(inputs, manager, settings, b, P)
        bw, sw = stash_weeks(P, manager, mo, int(w1))
        out.append(Priced(mo, r["dwp"], b["wp_base"], r["dpts"], r["dstarts"], r["dT_horizon"], r["dT_later"],
                          r["dpts_later"], b["lbar"], fu, r["by_week"], r["dT_rs"], r["dT_po"], fs,
                          rs_draws=r["rs_draws"], back_week=bw, standin_week=sw))
    return out


def stash_weeks(P: dict, manager: str, mo: Move, w1: int) -> tuple:
    """AR3: (back_week, standin_week) of a move, read off plan P (the plan WITH
    the move). back_week: the first week after the window in which the player
    the move puts in IL (il_player; for any other move, the add when the plan
    places him in IL at the window) is active again; None if never in the
    plan's weeks or not in IL. standin_week: for a move whose add the PLAN
    places in IL (the drop-paired stash: the move does not name the IL
    placement), the first week the plan's replacement-level stand-in for him
    joins ("Replacement for <add> (level)": it uses that week's add)."""
    weeks = sorted(int(w) for w in P if int(w) >= int(w1) and manager in P[w])
    ip = il_player(mo)
    placed_by_plan = False
    if not ip and weeks and mo.add in P[weeks[0]][manager]["il"]:
        ip, placed_by_plan = mo.add, True
    back = None
    if ip and weeks and ip in P[weeks[0]][manager]["il"]:
        back = next((w for w in weeks[1:] if ip in P[w][manager]["active"]), None)
    sw = None
    if placed_by_plan:
        tag = f"Replacement for {mo.add} ("
        sw = next((w for w in weeks if any(str(n).startswith(tag) for n in P[w][manager].get("added") or [])),
                  None)
    return back, sw


# =============================================================================
# 3. Ranking
# =============================================================================

def rank_key(weighting: Weighting, p: Priced) -> tuple:
    """(effective score, expected startable points). A flat move's win part is
    noise (V2 s.6.2): it is scored without it (only a title penalty is left)
    and ordered by points; standing pat is (0, 0)."""
    pts = p.dpts[0] + p.dpts[1]
    if p.flat():
        return (weighting.score(replace(p, dwp=(0.0, 0.0), dT_horizon=0.0)), pts)
    return (weighting.score(p), pts)


def qualifies(key: tuple, bar: float) -> bool:
    """Beats standing pat, and the last add's bar when it binds: above the
    bar, or (no bar) level with standing pat and ahead of it on points."""
    s, pts = key
    if s > bar:
        return True
    return bar <= 0.0 and s == 0.0 and pts > 0.0


def recommend(inputs: MondayInputs, manager: str, settings: Settings = Settings(),
              weighting: Weighting = RECOMMENDED, priced: Optional[Sequence[Priced]] = None
              ) -> Recommendation:
    """The manager's best move under `weighting`, or none.

    A move must beat standing pat; with one add left it must also clear
    settings.last_add_bar (decision 2: the last add's insurance value), which
    a flat move (the points tie-break) never does. Pass `priced` to re-rank
    without re-pricing."""
    st = inputs.managers[manager]
    weighting = weighting_for(inputs, manager, weighting)          # V5: his team status, if he set one
    if st.adds_left <= 0:
        return Recommendation(manager, None, (), weighting.name, math.inf, "no adds left")
    if priced is None:
        priced = price(inputs, manager, finalists(candidate_moves(inputs, manager, settings), settings),
                       settings)
    prot = protected_for(inputs, manager, settings)
    lock = inputs.locked.get(manager, frozenset())
    if lock:
        # H53: the plan's own follow-up rule may name an earlier step's add, IL'd player or
        # returner as a later IL move's follow-up drop; that undoes the earlier step, so the
        # move is not one of his (never priced into the ranking)
        priced = [p for p in priced if p.followup_drop not in lock]
    if (inputs.team_status or {}).get(manager) is not None:
        # V5: his status protects players the plan's own follow-up rule doesn't (rebuild: his keeper
        # candidates); an IL move whose follow-up drop is one of them is not one of his moves
        extra = prot - plan_protected(inputs, manager, settings)
        if extra:
            priced = [p for p in priced if p.followup_drop not in extra]
    gone = set((inputs.prior.get(manager) and _prior_drops(inputs.prior[manager])) or ())
    step = activation_step(inputs, manager)
    if step and set(step["drops"]) & prot:
        raise AssertionError(f"{manager}: the activation step drops a protected keeper "
                             f"({sorted(set(step['drops']) & prot)}): the plan and advice protect differently")
    for p in priced:
        if p.move.drop in prot or p.followup_drop in prot:
            raise AssertionError(f"{p.move.describe()}: drops a protected keeper")
        if p.move.drop in lock or (p.move.to_il in lock) or p.move.add in gone:
            raise AssertionError(f"{p.move.describe()}: undoes an earlier step of the plan "
                                 f"(locked {sorted(lock)}, dropped {sorted(gone)})")
        if step and (p.move.drop in step["back"] or p.move.drop in step["drops"]
                     or p.move.add in step["drops"] or p.move.to_il in step["back"]):
            raise AssertionError(f"{p.move.describe()}: conflicts with the activation step {step}")
        if p.move.add in inputs.reserved:
            raise AssertionError(f"{p.move.describe()}: adds a player claimed in the chat (rule 10)")
    keyed = sorted(((rank_key(weighting, p), weighting.score(p), p) for p in priced),
                   key=lambda t: (-t[0][0], -t[0][1], t[2].move.kind, t[2].move.add, t[2].move.drop or ""))
    ranked = tuple((s, p) for _k, s, p in keyed)
    keys = tuple(k for k, _s, _p in keyed)
    bar = max(0.0, settings.last_add_bar) if st.adds_left == 1 else 0.0
    top = ranked[0][1] if ranked and qualifies(keys[0], bar) else None
    note = "" if top is not None else ("nothing clears the last add's bar" if st.adds_left == 1
                                       else "standing pat beats every move")
    return Recommendation(manager, top, ranked, weighting.name, bar, note, keys)


def _prior_drops(known: dict) -> list:
    return [n for by_m in known.values() for e in by_m.values() for n in e.get("drop") or []]


def apply_step(inputs: MondayInputs, manager: str, p: Priced, *, first: bool) -> MondayInputs:
    """The inputs for the manager's NEXT plan step (H53): his roster after
    step p (and, for step 1, the activation step before it), as known moves
    for the plan (MondayInputs.prior), one add fewer, the add out of the pool
    and joining his roster (no keep chance: never protected), and every name
    a later step may not undo locked. Everything else -- the world, the
    opponents, the horizon, the seed, the caches -- is shared, so a later
    step is priced with the same CRN. Other managers' entries are unchanged
    (each manager's plan is his own)."""
    st = inputs.managers[manager]
    if st.adds_left <= 0:
        raise ValueError(f"{manager}: no add left to apply a step with")
    w1, w2 = inputs.horizon
    mo = p.move
    step = activation_step(inputs, manager) if first else None
    known = known_for(mo, w1, p.followup_drop, w2, step=step)
    R, IL, back = after_step(st, step)

    def moved(active, il, *, later):
        act, ilst = list(active), list(il)
        if later and step:
            act = [n for n in act if n not in step["drops"] and n not in step_places(step)]
            act += [n for n in back if n not in act]
            ilst = [n for n in ilst if n not in step["back"]]       # AF1: back is step_stays, after_step's
            ilst += [n for n in step_places(step) if n not in ilst]
        if mo.to_il:
            act.remove(mo.to_il)
            ilst.append(mo.to_il)
        if mo.drop:
            (ilst if mo.drop in ilst else act).remove(mo.drop)
        (ilst if mo.kind == "il_stash" else act).append(mo.add)     # AR3: a stash joins in IL
        ip = il_player(mo)
        if later and p.followup_drop:
            if ip in ilst:
                ilst.remove(ip)
                act.append(ip)
            if p.followup_drop in act:
                act.remove(p.followup_drop)
        return tuple(act), tuple(ilst)

    active, il = moved(R, IL, later=False)
    src2 = st.later if st.later is not None else (st.active, st.il)
    later = moved(*src2, later=True) if w2 is not None else None
    if len(active) > st.active_capacity or len(il) > st.il_capacity:
        raise AssertionError(f"{manager}: {mo.describe()} leaves {len(active)} active / {len(il)} IL")
    lock = set(inputs.locked.get(manager, ())) | {mo.add} | set(back)
    lock |= {x for x in (mo.to_il, p.followup_drop) if x}
    nst = replace(st, active=active, il=il, adds_left=st.adds_left - 1, later=later,
                  joining=frozenset(st.joining) | {mo.add})
    prior = dict(inputs.prior)
    prior[manager] = merge_known(prior.get(manager) or {}, known)
    locked = dict(inputs.locked)
    locked[manager] = frozenset(lock)
    out = replace(inputs, managers={**inputs.managers, manager: nst},
                  pool=tuple(n for n in inputs.pool if n != mo.add), prior=prior, locked=locked, origin=None)
    out.check()
    return out


@dataclass(frozen=True)
class ActivationPriced:
    """The activation step priced (4c3): the plan as it stands (the step and
    its drops) against doing nothing (hold_known). Plan step 0."""
    step: dict                     # activation_step's dict
    dwp: tuple
    wp_base: tuple                 # the manager's win chance doing nothing
    dpts: tuple
    dstarts: tuple
    dT_horizon: float
    dT_later: float
    dpts_later: float
    lbar: float
    dT_rs: float = 0.0
    dT_po: float = 0.0
    dpts_later_by_week: tuple = ()

    def title_odds(self, config, regular_season: bool):
        return Priced.title_odds(self, config, regular_season)


def _hold_plan(inputs: MondayInputs, manager: str, step: dict) -> dict:
    """The season pass's plan with the manager doing nothing at the horizon's
    windows (hold_known), his earlier plan steps not applied (the activation
    is priced at the plan's first stage only)."""
    if inputs.prior.get(manager):
        raise ValueError(f"{manager}: the activation is priced before the plan's steps, not after them")
    return _plan(inputs, hold_known(inputs, manager, step))


def price_activation(inputs: MondayInputs, manager: str, settings: Settings) -> Optional[ActivationPriced]:
    """The activation step (activation_step) priced like a move (4c3): the
    plan as it stands, where the plan's own rule activates the returners and
    drops whom it drops, against doing nothing (the returners held in IL
    through the horizon, nobody dropped, no other move: rule 3). The same
    opponents, stakes, seed and CRN as every step. None without a step."""
    step = activation_step(inputs, manager)
    if step is None:
        return None
    b = _price_base(inputs, manager, settings, base_plan=_hold_plan(inputs, manager, step))
    r = _measure(inputs, manager, settings, b, _plan(inputs))
    return ActivationPriced(step, r["dwp"], b["wp_base"], r["dpts"], r["dstarts"], r["dT_horizon"],
                            r["dT_later"], r["dpts_later"], b["lbar"], r["dT_rs"], r["dT_po"], r["by_week"])


def hold_one_known(inputs: MondayInputs, manager: str, step: dict) -> dict:
    """Option B (H54) as known moves: the step's returners stay in their IL
    slots at the horizon's FIRST window only (roster_plan's "il_hold": the
    manager makes no move there, rule 3); the plan decides the next window as
    it always does. Raises if the step is not the horizon's first week's."""
    w1 = int(inputs.horizon[0])
    if int(step["week"]) != w1:
        raise ValueError(f"{manager}: the activation step is week {step['week']}'s, the horizon starts at {w1}")
    return {w1: {manager: {"il_place": [], "drop": [], "add": [], "il_activate": [],
                           "il_hold": list(step["back"])}}}


@dataclass(frozen=True)
class HoldPriced:
    """Option B priced (H54): the returners kept in IL at this window and
    activated by the plan's own rule at the next one, against doing nothing
    (C, hold_known). next_drops: whom the plan drops for them there."""
    step: dict                     # activation_step's dict (the returners: step["back"])
    next_week: int                 # the horizon's second week: where the plan activates them
    next_day: date                 # its window day
    next_drops: tuple              # the plan's activation drops there (its own rule)
    dwp: tuple
    wp_base: tuple                 # the manager's win chance doing nothing (C)
    dpts: tuple
    dstarts: tuple
    dT_horizon: float
    dT_later: float
    dpts_later: float
    lbar: float
    dT_rs: float = 0.0
    dT_po: float = 0.0
    dpts_later_by_week: tuple = ()
    next_standins: tuple = ()      # next_drops that are plan stand-ins
    # H55: whether keeping them blocks his moves this window (rule 3): False when every
    # returner is still IL-eligible today (a Monday move), roster_plan's "blocks"
    blocks: bool = True

    def title_odds(self, config, regular_season: bool):
        return Priced.title_odds(self, config, regular_season)


def hold_offer(inputs: MondayInputs, manager: str, step: Optional[dict]) -> str:
    """Why option B is NOT offered, or "" when it is (H54)."""
    if not step:
        return "no returner at this window"
    w2 = inputs.horizon[1]
    if w2 is None:
        return "no next window in the horizon"
    try:
        window_day(inputs.plan, int(w2))
    except KeyError:
        return f"the roster plan has no window for week {w2}"
    k = (inputs.plan.args.get("known") or {}).get(int(inputs.horizon[0])) or {}
    if manager in k:
        return (f"a known move of his at week {inputs.horizon[0]}'s window: a healthy player held in IL "
                "would block it")
    return ""


def price_hold(inputs: MondayInputs, manager: str, settings: Settings) -> tuple:
    """(HoldPriced or None, why not): option B against doing nothing (C),
    the same opponents, stakes, seed and CRN as the activation and every
    step. None with the reason when it is not offered (hold_offer), or when
    the plan would not activate every held returner at the next window."""
    step = activation_step(inputs, manager)
    why = hold_offer(inputs, manager, step)
    if why:
        return None, why
    w2 = int(inputs.horizon[1])
    P = _plan(inputs, hold_one_known(inputs, manager, step))
    v = P[w2][manager]
    missing = [n for n in step["back"] if n not in (v.get("activated") or [])]
    if missing:
        return None, f"the plan does not activate {missing} at week {w2}'s window"
    drops = tuple(v.get("activation_drops") or ())
    stand = PlanSpec.standins(P)
    b = _price_base(inputs, manager, settings, base_plan=_hold_plan(inputs, manager, step))
    r = _measure(inputs, manager, settings, b, P)
    blocks = bool((P.get(int(inputs.horizon[0])) or {}).get(manager, {}).get("blocks", True))
    return HoldPriced(step, w2, window_day(inputs.plan, w2), drops, r["dwp"], b["wp_base"], r["dpts"],
                      r["dstarts"], r["dT_horizon"], r["dT_later"], r["dpts_later"], b["lbar"], r["dT_rs"],
                      r["dT_po"], r["by_week"], tuple(n for n in drops if n in stand), blocks), ""


# =============================================================================
# H55: the fourth option (keep him in IL, the window still open) and early activation
# =============================================================================

def il_eligible_today(inputs: MondayInputs, name: str) -> bool:
    """Rule 2 on today's tag (move_ledger.tag_il_eligible, the one definition,
    with the roster plan's own il_eligible_tags -- the set roster_plan.build
    checks il_stay against): keeping him in an IL slot at an OPEN Monday
    window blocks nothing."""
    from .move_ledger import tag_il_eligible
    return tag_il_eligible(inputs.statuses.get(name, "HEALTHY"), inputs.plan.args["rules"]["il_eligible_tags"])


def keep_offer(inputs: MondayInputs, manager: str, step: Optional[dict]) -> str:
    """Why the fourth option (K) is NOT offered, or "" when it is (H55): a
    Monday move only (the window's tag is today's, known); every returner
    still tagged IL-eligible today (rule 2: O, OFS, Q or D), so keeping him
    blocks no move (rule 3)."""
    if not step:
        return "no returner at this window"
    if inputs.kind != MONDAY:
        return "a chat move: the window's tags are not known yet"
    w1 = int(inputs.horizon[0])
    if inputs.plan.args.get("open_day") is None or int(inputs.plan.args.get("start_week")) != w1:
        return "the window is not open today"
    healthy = [n for n in step["back"] if not il_eligible_today(inputs, n)]
    if healthy:
        tags = ", ".join(f"{n} ({inputs.statuses.get(n, 'healthy')})" for n in healthy)
        return f"not IL-eligible today: {tags}; keeping him blocks every move (rule 3)"
    return ""


def keep_known(inputs: MondayInputs, manager: str, step: dict, plan_steps: Sequence["PlanStep"]) -> dict:
    """K as known moves: the returners stay in IL at the horizon's first
    window (roster_plan's "il_stay"), and the plan's steps are made there as
    A makes them (their moves and follow-up drops), without the activation."""
    w1, w2 = inputs.horizon
    if int(step["week"]) != int(w1):
        raise ValueError(f"{manager}: the activation step is week {step['week']}'s, the horizon starts at {w1}")
    stay = {int(w1): {manager: {"il_place": [], "drop": [], "add": [], "il_activate": [],
                                "il_stay": list(step["back"])}}}
    return merge_known(stay, *[known_for(s.priced.move, w1, s.priced.followup_drop, w2) for s in plan_steps])


@dataclass(frozen=True)
class KeepPriced:
    """K priced (H55): the returners kept in IL at this window (IL-eligible
    today, so the window stays open) and the plan's steps made, against doing
    nothing (C). next_*: the plan's own activation of them at the next window."""
    step: dict
    tags: dict                     # {returner: today's tag}
    steps: tuple                   # the moves made with it (A's steps' Move)
    next_week: Optional[int]
    next_day: Optional[date]
    next_drops: tuple
    dwp: tuple
    wp_base: tuple
    dpts: tuple
    dstarts: tuple
    dT_horizon: float
    dT_later: float
    dpts_later: float
    lbar: float
    dT_rs: float = 0.0
    dT_po: float = 0.0
    dpts_later_by_week: tuple = ()
    next_standins: tuple = ()

    def title_odds(self, config, regular_season: bool):
        return Priced.title_odds(self, config, regular_season)


def price_keep(inputs: MondayInputs, manager: str, settings: Settings,
               plan_steps: Sequence["PlanStep"]) -> tuple:
    """(KeepPriced or None, why not): K against doing nothing (C), the same
    opponents, stakes, seed and CRN as A and B. Not offered (keep_offer), or
    when a step would put a player in an IL slot the kept returner fills."""
    step = activation_step(inputs, manager)
    why = keep_offer(inputs, manager, step)
    if why:
        return None, why
    st = inputs.managers[manager]
    placing = sum(1 for s in plan_steps if il_player(s.priced.move))
    if len(st.il) + placing > st.il_capacity:
        return None, "a step puts a player in the IL slot the returner would keep"
    P = _plan(inputs, keep_known(inputs, manager, step, plan_steps))
    w1, w2 = inputs.horizon
    if w2 is not None and int(w2) in P and manager in P[int(w2)]:
        v = P[int(w2)][manager]
        drops = tuple(v.get("activation_drops") or ()) if any(n in (v.get("activated") or [])
                                                             for n in step["back"]) else ()
        nday = window_day(inputs.plan, int(w2))
    else:
        drops, nday = (), None
    stand = PlanSpec.standins(P)
    b = _price_base(inputs, manager, settings, base_plan=_hold_plan(inputs, manager, step))
    r = _measure(inputs, manager, settings, b, P)
    return KeepPriced(step, {n: inputs.statuses.get(n, "HEALTHY") for n in step["back"]},
                      tuple(s.priced.move for s in plan_steps), None if w2 is None else int(w2), nday, drops,
                      r["dwp"], b["wp_base"], r["dpts"], r["dstarts"], r["dT_horizon"], r["dT_later"],
                      r["dpts_later"], b["lbar"], r["dT_rs"], r["dT_po"], r["by_week"],
                      tuple(n for n in drops if n in stand)), ""


@dataclass(frozen=True)
class EarlyPriced:
    """Early activation priced (H55; ADVICE_GOALS_RESULT_2026-11-25 decision
    2): a mid-week returner the plan keeps in IL at the advised window (44b
    s.4), activated at it instead -- the one activation rule dropping for him
    -- against the plan as it stands (he waits to the next window). It costs
    no add. Scored like a step (option_key); recommended only above hold_bar
    (the plan's own keep is the default action)."""
    player: str
    week: int
    return_date: Optional[str]
    drops: tuple                   # whom the one rule drops for him now (not the step's own drops: AF1)
    score: float
    recommended: bool
    dwp: tuple
    wp_base: tuple
    dpts: tuple
    dstarts: tuple
    dT_horizon: float
    dT_later: float
    dpts_later: float
    lbar: float
    dT_rs: float = 0.0
    dT_po: float = 0.0
    dpts_later_by_week: tuple = ()
    standins: tuple = ()
    il_drops: tuple = ()           # AF1: drops who are returners the plan activates at this window

    def title_odds(self, config, regular_season: bool):
        return Priced.title_odds(self, config, regular_season)


def early_known(inputs: MondayInputs, manager: str, name: str) -> dict:
    """Early activation as known moves: roster_plan's "il_early" at the
    horizon's first window."""
    return {int(inputs.horizon[0]): {manager: {"il_place": [], "drop": [], "add": [], "il_activate": [],
                                               "il_early": [name]}}}


def price_early(inputs: MondayInputs, manager: str, settings: Settings,
                weighting: Weighting = None) -> tuple:
    """Each mid-week returner the plan keeps in IL at the advised window
    (midweek_kept), activated now instead, priced against the plan as it
    stands (no step of the plan applied: the step-0 scale). () with none, and
    for a later plan step (the plan's earlier steps already carry its roster)."""
    if inputs.prior.get(manager):
        return ()
    weighting = weighting or RECOMMENDED
    w1 = int(inputs.horizon[0])
    kept = midweek_kept(inputs, manager)
    if not kept:
        return ()
    b = _price_base(inputs, manager, settings)
    v0 = (_plan(inputs).get(w1) or {}).get(manager) or {}       # AF1: the step's own drops go either way
    step_drops = set(v0.get("activation_drops") or ())
    out = []
    for n in kept:
        P = _plan(inputs, early_known(inputs, manager, n))
        v = P[w1][manager]
        if n not in (v.get("activated") or []):
            raise ValueError(f"{manager}: the early activation of {n} did not activate him at week {w1}")
        drops = tuple(d for d in (v.get("activation_drops") or ()) if d not in step_drops)
        r = _measure(inputs, manager, settings, b, P)
        rd = roster_plan._return_date(inputs.plan.args["players"].get(n))
        x = EarlyPriced(n, w1, None if rd is None else rd.isoformat(), drops, 0.0, False, r["dwp"], b["wp_base"],
                        r["dpts"], r["dstarts"], r["dT_horizon"], r["dT_later"], r["dpts_later"], b["lbar"],
                        r["dT_rs"], r["dT_po"], r["by_week"], tuple(d for d in drops if d in PlanSpec.standins(P)),
                        tuple(d for d in drops if d in (v.get("activated") or ())))
        sc = option_key(weighting, x)[0]
        out.append(replace(x, score=sc, recommended=sc > settings.hold_bar))
    return tuple(out)


# =============================================================================
# GD1 s.4: the IL choice values an early return (BUG_HUNT_NOTES 12-21 item 4)
# =============================================================================
#
# Nick, 12-21: Franz Wagner (due 12-28) and Jalen Johnson (due 01-04) both out all week, one IL slot: "Franz
# belongs on the active roster so an early return can play". IL slots are fixed until the next window (rule 5):
# a player in IL who comes back early sits until it; one on the active roster plays the day he's back. Both out
# all week, the week's numbers are the same either way (neither plays: the entry rule, roster_plan.out_all_week);
# what differs is (a) an early return -- which the engine's absence model never draws (a return date is a fact
# to it), so no price can show it -- and (b) the later windows as the roster plan plays them. So the offer is a
# RULE (il_swap_offer), and its price (price_il_swap) is the plan with the swap against the plan as it stands,
# on the step scale like H55's early activation: shown with the rule's reason, recommended when the plan takes
# the swap and the price loses nothing beyond the noise.

def il_swap_offer(inputs: MondayInputs, manager: str) -> Optional[dict]:
    """The swap at the horizon's first window, or None: in the plan as it
    stands, X sits in an IL slot and Y on the active roster there, BOTH out for
    the whole week (roster_plan.out_all_week), Y IL-eligible at the window
    (MondayInputs.il_ok: today's tag for a Monday move, the entry rule for a
    chat move), and X's return date before Y's (roster_plan._return_date; a
    player with no date is "unknown", never swapped). With several pairs, the
    soonest X and the latest Y. {"week", "activate": X, "place": Y,
    "activate_back", "place_back"} (ISO dates). A later plan step: None."""
    if inputs.prior.get(manager):
        return None
    w1 = int(inputs.horizon[0])
    P0 = _plan(inputs)
    v = (P0.get(w1) or {}).get(manager)
    if v is None:
        return None
    stand = set(PlanSpec.standins(P0))
    players = inputs.plan.args["players"]

    def back(n):
        return roster_plan._return_date(players.get(n))

    def out_week(n):
        return roster_plan.out_all_week(players.get(n), w1)
    def eligible(n):
        try:
            return inputs.il_ok(n)
        except ValueError:
            return False               # a chat move's eligibility unknown (no il_eligible given): never offered
    act, ils = v["active"], v["il"]
    if real_on(inputs):
        # AP1: the plan itself now puts the later returner in the slot, so the offer is read off the
        # roster as it is (after the activation step): what he has to do in Yahoo
        act, ils, _b = after_step(inputs.managers[manager], activation_step(inputs, manager))
    xs = [n for n in ils if n not in stand and out_week(n) and back(n) is not None]
    ys = [n for n in act if n not in stand and out_week(n) and back(n) is not None and eligible(n)]
    pairs = [(x, y) for x in xs for y in ys if back(x) < back(y)]
    if not pairs:
        return None
    x, y = min(pairs, key=lambda p: (back(p[0]), -back(p[1]).toordinal(), p[0], p[1]))
    return {"week": w1, "activate": x, "place": y, "activate_back": back(x).isoformat(),
            "place_back": back(y).isoformat()}


def swap_known(inputs: MondayInputs, manager: str, offer: dict) -> dict:
    """The swap as known moves at its window: Y into the slot (IL+Y), X out of
    it onto the active roster (IL-X); no add, no drop (the ledger's own order:
    placements, then activations -- roster_plan._apply_known)."""
    return {int(offer["week"]): {manager: {"il_place": [offer["place"]], "drop": [], "add": [],
                                           "il_activate": [offer["activate"]]}}}


@dataclass(frozen=True)
class SwapPriced:
    """GD1 s.4: the IL swap priced against the plan as it stands (H55's early
    activation's scale and numbers). taken: the plan kept the swap at the
    window (X active, Y in IL); False -- its own IL rule re-decided the slots
    -- means no numbers (why says so). recommended: taken and no loss beyond
    the noise (score >= -hold_bar): its early-return value is outside the
    model, so a swap the plan prices level is the better side of it."""
    offer: dict
    taken: bool
    why: str
    score: float = 0.0
    recommended: bool = False
    dwp: tuple = ()
    wp_base: tuple = ()
    dpts: tuple = ()
    dstarts: tuple = ()
    dT_horizon: float = 0.0
    dT_later: float = 0.0
    dpts_later: float = 0.0
    lbar: float = 0.0
    dT_rs: float = 0.0
    dT_po: float = 0.0
    dpts_later_by_week: tuple = ()
    drops_base: tuple = ()          # real players the plan as it stands drops at the next window, and the swap doesn't

    def title_odds(self, config, regular_season: bool):
        return Priced.title_odds(self, config, regular_season)


def price_il_swap(inputs: MondayInputs, manager: str, settings: Settings,
                  weighting: Weighting = None) -> Optional[SwapPriced]:
    """il_swap_offer's swap priced (SwapPriced), or None with no offer. The plan
    refusing it (a part it can't apply) or re-deciding the slots is "not taken",
    never an error: the offer still stands on its rule."""
    offer = il_swap_offer(inputs, manager)
    if offer is None:
        return None
    weighting = weighting or RECOMMENDED
    w1 = int(offer["week"])
    try:
        P = _plan(inputs, swap_known(inputs, manager, offer))
    except (ValueError, KeyError, AssertionError) as e:
        return SwapPriced(offer, False, f"the roster plan can't apply it: {e}")
    v = P[w1][manager]
    if offer["activate"] not in v["active"] or offer["place"] not in v["il"]:
        return SwapPriced(offer, False, "the roster plan's own IL rule re-decided the slots at the window")
    b = _price_base(inputs, manager, settings)
    r = _measure(inputs, manager, settings, b, P)
    P0 = _plan(inputs)
    stand = set(PlanSpec.standins(P0)) | set(PlanSpec.standins(P))
    nxt = w1 + 1
    d0 = [n for n in ((P0.get(nxt) or {}).get(manager) or {}).get("dropped") or [] if n not in stand]
    d1 = set(((P.get(nxt) or {}).get(manager) or {}).get("dropped") or [])
    x = SwapPriced(offer, True, "", 0.0, False, r["dwp"], b["wp_base"], r["dpts"], r["dstarts"], r["dT_horizon"],
                   r["dT_later"], r["dpts_later"], b["lbar"], r["dT_rs"], r["dT_po"], r["by_week"],
                   tuple(n for n in d0 if n not in d1))
    sc = option_key(weighting, x)[0]
    return replace(x, score=sc, recommended=sc >= -settings.hold_bar)


def option_key(weighting: Weighting, x) -> tuple:
    """rank_key for a whole option (H54: A's plan total or activation, B's
    hold), anything with Priced's numbers: the flat rule and the score are
    recommend()'s own."""
    pts = x.dpts[0] + x.dpts[1]
    if abs(x.dwp[0]) + abs(x.dwp[1]) < FLAT_WIN:
        return (weighting.score(replace(x, dwp=(0.0, 0.0), dT_horizon=0.0)), pts)
    return (weighting.score(x), pts)


@dataclass(frozen=True)
class ILChoice:
    """Activate now (A), keep him in IL one week making no move (B, H54), or
    -- H55, when keeping him blocks nothing -- keep him in IL and still make
    the plan's steps (K, the fourth option)."""
    choice: str                    # "activate" | "hold" | "keep"
    hold: Optional[HoldPriced]     # B, priced; None when not offered
    why_not: str                   # why B is not offered ("" when it is)
    a_score: float                 # option_key's score: A (activation + steps) against C
    b_score: Optional[float]       # B against C
    bar: float                     # settings.hold_bar
    keep: Optional["KeepPriced"] = None   # H55: K, priced; None when not offered
    keep_why_not: str = ""         # why K is not offered ("" when it is)
    k_score: Optional[float] = None       # K against C

    @property
    def margin(self) -> Optional[float]:
        """B's score minus A's (positive: holding scores higher)."""
        return None if self.b_score is None else self.b_score - self.a_score

    @property
    def keep_margin(self) -> Optional[float]:
        """K's score minus A's (H55)."""
        return None if self.k_score is None else self.k_score - self.a_score


def choose_il(a, hold: Optional[HoldPriced], why_not: str, settings: Settings,
              weighting: Weighting, keep: Optional["KeepPriced"] = None, keep_why_not: str = "",
              keep_covers_hold: bool = False) -> ILChoice:
    """B (or K) is the plan only when its score beats A's by more than
    hold_bar (activation is the default action); when both do, the higher
    score wins (a tie: B, the H54 option). a: A's whole option against C --
    the plan's total when it has steps, else the activation. keep_covers_hold
    (AP1): with K offered, B is K with no step, never a choice of its own (it
    would say the window is blocked)."""
    a_key = option_key(weighting, a)
    b_score = None if hold is None else option_key(weighting, hold)[0]
    k_score = None if keep is None else option_key(weighting, keep)[0]
    cands = [(sc, name) for sc, name in ((b_score, "hold"), (k_score, "keep"))
             if sc is not None and sc - a_key[0] > settings.hold_bar
             and not (name == "hold" and keep_covers_hold and keep is not None)]
    pick = "activate"
    if cands:
        best = max(sc for sc, _n in cands)
        pick = next(n for sc, n in cands if sc == best)
    return ILChoice(pick, hold, "" if hold is not None else why_not, a_key[0], b_score, settings.hold_bar,
                    keep, "" if keep is not None else keep_why_not, k_score)


@dataclass(frozen=True)
class PlanStep:
    step: int                      # 1, 2, ...
    priced: Priced                 # its own gain, given the earlier steps
    score: float
    rec: Recommendation            # the ranking it was chosen from (the roster after the earlier steps)


@dataclass(frozen=True)
class PlanTotal:
    """The whole plan against no move, priced DIRECTLY (one plan with every
    step as known moves): the steps' own gains must sum to it (H53 s.5)."""
    dwp: tuple
    wp_base: tuple
    dpts: tuple
    dstarts: tuple
    dT_horizon: float
    dT_later: float
    dpts_later: float
    lbar: float
    dT_rs: float = 0.0
    dT_po: float = 0.0

    def title_odds(self, config, regular_season: bool):
        return Priced.title_odds(self, config, regular_season)


@dataclass(frozen=True)
class Plan:
    manager: str
    steps: tuple                   # PlanStep, in order
    # the MondayInputs each step was chosen on (stages[0] is the run's); one more than the steps
    # when the plan stopped on the roster after its last step (nothing beat standing pat there)
    stages: tuple
    stop: str                      # why it ends: adds | cap | pat | bar | none
    total: Optional[PlanTotal] = None
    # 4c3: the activation step priced (step 0), or None. With it, total is measured against
    # doing nothing, so the activation's gains plus the steps' sum to it.
    activation: Optional[ActivationPriced] = None
    # H54: activate now (A) or keep him in IL one week (B); None without a returner. When
    # il.choice is "hold" the plan makes no move this window: steps and total stay A's (the
    # option B beat, for the history and advice_show), and adds/held say it.
    il: Optional[ILChoice] = None
    # H55: each mid-week returner the plan keeps in IL, activated now instead (EarlyPriced), ()
    early: tuple = ()
    # GD1 s.4: the IL swap (an earlier returner out of the slot, a later one into it), priced, or None
    il_swap: Optional["SwapPriced"] = None
    # AP1 (real plans, K offered): the held start's inputs, its first ranking (step 1's candidates,
    # each measured against the plain activation) and its own greedy steps; None / () otherwise
    held_inputs: Optional[MondayInputs] = field(default=None, repr=False)
    held_rec: Optional[Recommendation] = field(default=None, repr=False)
    held_steps: tuple = ()
    held_stages: tuple = field(default=(), repr=False)

    @property
    def out_steps(self) -> tuple:
        """The steps he makes this window: the held start's own when K won on them (AP1)."""
        return self.held_steps if self.kept and self.held_inputs is not None else self.steps

    @property
    def held(self) -> bool:
        return self.il is not None and self.il.choice == "hold"

    @property
    def kept(self) -> bool:
        """H55: the fourth option won: the returners stay in IL, the steps are still made."""
        return self.il is not None and self.il.choice == "keep"

    @property
    def adds(self) -> list:
        """The players the plan adds this window: none when it holds him in IL."""
        return [] if self.held else [s.priced.move.add for s in self.out_steps]


def plan_total(inputs: MondayInputs, plan_steps: Sequence["PlanStep"], manager: str,
               settings: Settings) -> Optional[PlanTotal]:
    """The plan priced directly: the plan rebuilt with every step as known
    moves (step 1 carrying the activation step), against no move -- or, when
    there is an activation step (4c3), against DOING NOTHING (hold_known), so
    the total includes the activation and the activation's gains plus the
    steps' sum to it."""
    if not plan_steps:
        return None
    w1, w2 = inputs.horizon
    step = activation_step(inputs, manager)
    known = merge_known(*[known_for(s.priced.move, w1, s.priced.followup_drop, w2,
                                    step=step if k == 0 else None)
                          for k, s in enumerate(plan_steps)])
    b = _price_base(inputs, manager, settings,
                    base_plan=None if step is None else _hold_plan(inputs, manager, step))
    r = _measure(inputs, manager, settings, b, _plan(inputs, known))
    return PlanTotal(r["dwp"], b["wp_base"], r["dpts"], r["dstarts"], r["dT_horizon"], r["dT_later"],
                     r["dpts_later"], b["lbar"], r["dT_rs"], r["dT_po"])


def _greedy_steps(inputs: MondayInputs, manager: str, settings: Settings, weighting: Weighting,
                  limit: int) -> tuple:
    """AP1: (step 1's Recommendation, the PlanSteps, each step's inputs) of a
    start's own greedy plan: plan_for's loop, on held_start's inputs."""
    rec0 = rec = recommend(inputs, manager, settings, weighting)
    cur, steps, stages = inputs, [], [inputs]
    while rec.top is not None:
        score = next(sc for sc, p in rec.ranked if p is rec.top)
        steps.append(PlanStep(len(steps) + 1, rec.top, score, rec))
        if len(steps) >= limit:
            break
        cur = apply_step(cur, manager, rec.top, first=len(steps) == 1)
        stages.append(cur)
        rec = recommend(cur, manager, settings, weighting)
    return rec0, tuple(steps), tuple(stages)


def plan_for(inputs: MondayInputs, manager: str, settings: Settings = Settings(),
             weighting: Weighting = RECOMMENDED, max_steps: Optional[int] = None,
             rec: Optional[Recommendation] = None, timings: Optional[list] = None) -> Plan:
    """The manager's plan (H53): step 1 is recommend()'s top move; each later
    step is recommend() on the roster after the earlier ones (apply_step),
    until his adds left (or max_steps) are used, or nothing beats standing
    pat, or the step that would spend his last add does not clear the bar
    (recommend applies it whenever one add is left). rec: step 1's
    Recommendation, already computed. timings: a list the seconds of each
    later step's pricing (the apply and the recommend) are appended to, then
    the direct total's (Nick, 11-18: the run log shows each step's cost)."""
    import time as _time
    if max_steps is not None and int(max_steps) < 1:
        raise ValueError(f"max_steps must be at least 1, not {max_steps}")
    st = inputs.managers[manager]
    weighting = weighting_for(inputs, manager, weighting)          # V5: his team status, if he set one
    limit = st.adds_left if max_steps is None else min(st.adds_left, int(max_steps))
    cur = inputs
    rec = rec if rec is not None else recommend(inputs, manager, settings, weighting)
    t0 = _time.perf_counter()
    act = price_activation(inputs, manager, settings)          # 4c3: step 0, priced
    act_s = round(_time.perf_counter() - t0, 2) if act is not None else None
    steps, stages = [], [inputs]
    stop = "none"
    while True:
        if rec.top is None:
            stop = ("adds" if not steps and st.adds_left <= 0
                    else "bar" if rec.note.startswith("nothing clears") else "pat")
            break
        score = next(sc for sc, p in rec.ranked if p is rec.top)
        steps.append(PlanStep(len(steps) + 1, rec.top, score, rec))
        if len(steps) >= limit:
            stop = "adds" if len(steps) >= st.adds_left else "cap"
            break
        t0 = _time.perf_counter()
        cur = apply_step(cur, manager, rec.top, first=len(steps) == 1)
        stages.append(cur)
        rec = recommend(cur, manager, settings, weighting)
        if timings is not None:
            timings.append(round(_time.perf_counter() - t0, 2))
    t0 = _time.perf_counter()
    total = plan_total(inputs, steps, manager, settings) if steps else None
    if timings is not None and steps:
        timings.append(round(_time.perf_counter() - t0, 2))
    if timings is not None and act_s is not None:
        timings.append(("activation", act_s))          # 4c3: read off by advise_all
    il = None
    h_inp, h_rec, h_steps, h_stages = None, None, (), ()
    if act is not None:                                 # H54: option B, and the choice
        t0 = _time.perf_counter()
        hold, why = price_hold(inputs, manager, settings)
        h_inp = held_start(inputs, manager) if st.adds_left > 0 else None
        if h_inp is not None:
            h_rec, h_steps, h_stages = _greedy_steps(h_inp, manager, settings, weighting, limit)     # AP1
        keep, kwhy = price_keep(inputs, manager, settings, steps if h_inp is None else h_steps)      # H55
        il = choose_il(total if total is not None else act, hold, why, settings, weighting, keep, kwhy,
                       keep_covers_hold=real_on(inputs))
        if timings is not None:
            timings.append(("hold", round(_time.perf_counter() - t0, 2)
                            if (hold is not None or keep is not None) else None))
    t0 = _time.perf_counter()
    early = price_early(inputs, manager, settings, weighting)          # H55: early activation
    if timings is not None and early:
        timings.append(("early", round(_time.perf_counter() - t0, 2)))
    t0 = _time.perf_counter()
    swap = price_il_swap(inputs, manager, settings, weighting)         # GD1 s.4: the IL choice
    if timings is not None and swap is not None:
        timings.append(("il_swap", round(_time.perf_counter() - t0, 2)))
    return Plan(manager, tuple(steps), tuple(stages), stop, total, act, il, early, swap,
                h_inp, h_rec, tuple(h_steps), tuple(h_stages))


def advise_all(inputs: MondayInputs, settings: Settings = Settings(),
               weighting: Weighting = RECOMMENDED, recs: Optional[dict] = None,
               max_steps: Optional[int] = None, timings: Optional[dict] = None,
               errors: Optional[dict] = None) -> dict:
    """{manager: Advice}: every manager's plan (H53; step 1 is his top move),
    then the contest (decision 4). "Also wanted by", for every step's add:
    another manager whose PLAN adds the same player, in any step. The backup
    (step 1 only): his best qualifying first move whose add is in nobody's
    plan, his own included. Free agents are never split. A plan that keeps a
    returner in IL (H54, Plan.held) makes no move this window: no top, no
    backup, and its adds are nobody's ("also wanted by" reads the chosen
    plans). timings: a dict filled with {manager: {"steps": [seconds of step
    1's pricing, step 2's, ...], "total": seconds of the direct total,
    "activation", "hold": seconds of option B's pricing}} (the run log).
    errors (AF1, 12-16): a dict, filled with {manager: the exception} for a
    manager whose advice cannot be made -- the others' is made without him
    (he is in no result, and his adds are nobody's). What is everyone's still
    raises: the plan build, or every manager failing. None: any failure
    raises (every caller but the run's step)."""
    import time as _time
    t = {}
    if errors is not None:
        _plan(inputs)                                  # the plan is everyone's: its failure is the step's
    asked = sorted(recs or inputs.managers)

    def soft(m, e):
        if errors is None:
            raise e
        errors[m] = e
        if all(x in errors for x in asked):
            raise errors[asked[0]]                     # nobody's advice could be made: the step's failure
    if not recs:
        recs = {}
        for m in sorted(inputs.managers):
            t0 = _time.perf_counter()
            try:
                recs[m] = recommend(inputs, m, settings, weighting)
            except Exception as e:                     # noqa: BLE001 -- recorded by the caller, loudly
                soft(m, e)
                continue
            t[m] = [round(_time.perf_counter() - t0, 2)]
    plans = {}
    for m in sorted(recs):
        tl = []
        try:
            plans[m] = plan_for(inputs, m, settings, weighting, max_steps, rec=recs[m], timings=tl)
        except Exception as e:                         # noqa: BLE001 -- recorded by the caller, loudly
            soft(m, e)
            continue
        if timings is not None:
            act_s = next((x[1] for x in tl if isinstance(x, tuple) and x[0] == "activation"), None)
            hold_s = next((x[1] for x in tl if isinstance(x, tuple) and x[0] == "hold"), None)
            early_s = next((x[1] for x in tl if isinstance(x, tuple) and x[0] == "early"), None)
            swap_s = next((x[1] for x in tl if isinstance(x, tuple) and x[0] == "il_swap"), None)   # GD1 s.4
            tl = [x for x in tl if not isinstance(x, tuple)]
            n = len(plans[m].steps)
            later = tl[:-1] if n else tl
            timings[m] = {"steps": (t.get(m) or [None]) + later, "total": tl[-1] if n else None,
                          "activation": act_s, "hold": hold_s}
            if early_s is not None:
                timings[m]["early"] = early_s
            if swap_s is not None:
                timings[m]["il_swap"] = swap_s                  # GD1 s.4
    adds = {m: set(pl.adds) for m, pl in plans.items()}
    out = {}
    for m in sorted(plans):
        r, pl = recs[m], plans[m]
        if pl.kept and pl.held_rec is not None:
            r = pl.held_rec                            # AP1: the held start's own ranking
        step = activation_step(inputs, m)
        if r.top is None or pl.held:
            # H54: a plan that keeps him in IL makes no move this window: no top, no backup
            out[m] = Advice(m, r, None, None, (), None, None, step, pl)
            continue
        wanted = tuple(sorted(o for o in adds if o != m and r.top.move.add in adds[o]))
        anyone = set().union(*adds.values())
        top_score = pl.out_steps[0].score
        backup = next(((s, p) for s, p in r.qualifying()
                       if p.move.add not in anyone), None)
        out[m] = Advice(m, r, r.top, top_score, wanted,
                        backup[1] if backup else None, backup[0] if backup else None, step, pl)
    return out


def also_wanted(advice: Mapping[str, "Advice"], manager: str, add: str) -> tuple:
    """Managers other than `manager` whose plan adds `add`, in any step."""
    return tuple(sorted(o for o, a in advice.items()
                        if o != manager and a.plan is not None and add in a.plan.adds))


# =============================================================================
# The simple rules the replay compares against (decision 6)
# =============================================================================

def _healthy_pool(inputs: MondayInputs) -> list:
    # "healthy" here means not out (O/OFS), not "not IL-eligible": a Q free
    # agent stays in the pool though Yahoo's IL would take him (H51)
    return [n for n in inputs.pool if inputs.status(n) not in OUT_TAGS]


def most_games(inputs: MondayInputs, manager: str, settings: Settings,
               drop: Optional[str] = None) -> Optional[Move]:
    """'Add the most games': the free agent with the most startable games
    this week and next (ties: higher projection); the drop is the unprotected
    active player with the fewest (ties: lower projection) unless `drop` is
    given. No move unless it gains startable games."""
    st = inputs.managers[manager]
    prot = protected_for(inputs, manager, settings)
    ctx = _mv_ctx(inputs, inputs.weeks(), settings.screen_sims, settings.seed)
    R = list(st.active)
    _bp, bs, _ = _totals(ctx, R)
    open_spot = len(R) < st.active_capacity
    if drop is None and not open_spot:
        lock = inputs.locked.get(manager, frozenset())
        cands = [n for n in R if n not in prot and n not in lock]
        if not cands:
            return None
        lost = {d: bs - _totals(ctx, [n for n in R if n != d])[1] for d in cands}
        drop = min(cands, key=lambda d: (round(lost[d], 6), inputs.projections[d].effective_fppg, d))
    rest = [n for n in R if n != drop] if drop else R
    _rp, rs, _ = _totals(ctx, rest)
    best, best_key = None, None
    for f in _healthy_pool(inputs):
        s = _totals(ctx, rest + [f])[1] - rs
        k = (round(s, 6), inputs.projections[f].effective_fppg)
        if best_key is None or k > best_key or (k == best_key and f < best):
            best, best_key = f, k
    if best is None:
        return None
    p, s, _ = _totals(ctx, rest + [best])
    if s - bs <= 0:
        return None
    return Move(manager, "add_drop" if drop else "add_open", best, drop=drop,
                screen_points=p - _bp, screen_starts=s - bs)


def highest_projection(inputs: MondayInputs, manager: str, settings: Settings,
                       drop: Optional[str] = None) -> Optional[Move]:
    """'Add the highest projection': the healthy free agent with the highest
    point-in-time projection; the drop is the unprotected active player with
    the lowest, unless `drop` is given. No move unless the add projects higher."""
    st = inputs.managers[manager]
    prot = protected_for(inputs, manager, settings)
    R = list(st.active)
    open_spot = len(R) < st.active_capacity
    proj = lambda n: inputs.projections[n].effective_fppg
    if drop is None and not open_spot:
        cands = [n for n in R if n not in prot]
        if not cands:
            return None
        drop = min(cands, key=lambda d: (proj(d), d))
    pool = _healthy_pool(inputs)
    if not pool:
        return None
    add = max(pool, key=lambda f: (proj(f), [-ord(c) for c in f]))
    if drop and proj(add) <= proj(drop):
        return None
    ctx = _mv_ctx(inputs, inputs.weeks(), settings.screen_sims, settings.seed)
    bp, bs, _ = _totals(ctx, R)
    rest = [n for n in R if n != drop] if drop else R
    p, s, _ = _totals(ctx, rest + [add])
    return Move(manager, "add_drop" if drop else "add_open", add, drop=drop,
                screen_points=p - bp, screen_starts=s - bs)


def engine_drop(rec: Recommendation, moves: Sequence[Move]) -> Optional[str]:
    """The drop the common-drop variant gives the simple rules: the engine's
    own add/drop drop, else its cheapest screened drop."""
    if rec.top is not None and rec.top.move.kind == "add_drop":
        return rec.top.move.drop
    for _s, p in rec.ranked:
        if p.move.kind == "add_drop":
            return p.move.drop
    return next((mo.drop for mo in moves if mo.kind == "add_drop"), None)
