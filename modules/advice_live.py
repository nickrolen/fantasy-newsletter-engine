"""
advice_live.py -- advice v2 on the live inputs, every run that prices (V2).

claude/HANDOFF_ADVICE_V2_2026-11-11.md is the brief; claude/ADVICE_V2_DESIGN.md
the decisions. modules/advice_v2 is the engine and reads nothing; this module
is the ONLY place advice reads a file or writes one.

    build(base, now)              -> (MondayInputs, Horizon, meta) from the live files
    run_step(base, now, ...)      the nightly run's step "advice": build, advise_all,
                                  write both outputs; never stops the run (below)
    read_latest(base)             output/advice_latest.json, checked
    hub_view(latest, power_rows)  the hub's advice view (strings only)

THE INPUTS (V2 s.3), each from one place:
  - the clock: the fantasy week holding `now` and its Monday window close
    (price_lock.window_close) -> advice_v2.horizon_for: the Monday move before
    the close, the chat move after (rule 7);
  - rosters and IL slots: Yahoo's (config/ROSTERS.json, data/IL_SLOTS.json, as
    synced), with the move ledger's pending moves applied for the horizon
    weeks they affect (move_ledger.rosters_after, the checklist's order): a
    pending claim is on its manager's roster from its window (rule 10), a
    pending chat drop off his;
  - the pool: PLAYERLIST minus every roster as it will stand in the horizon's
    first week, minus every pending claim of any window (rule 10: reserved at
    once). A pending chat drop is in it when his window is the horizon's first
    week (rule 11); on a Monday, a drop effective NEXT Monday is still on his
    team this week, so he is not;
  - adds left: move_ledger.adds_used for the move's budget week -- the week
    the move is MADE in (a Monday move: this week; a chat claim: this week too,
    rule 7). It is transaction_rulings.adds_by_budget_week (the one counter,
    invariant 10a) plus the week's pending claims not yet in Yahoo; never a
    second count (a source test pins it);
  - tags: the latest tag record (output/tag_records.jsonl) with step 3b's
    nba_outs, anchored at its fetch date (its league day);
  - TA1, the line's chain (line_chain): mid-week, with a week in progress,
    each rostered player's chain tag is anchored where the week's live line
    anchored it (title_odds_run.line_anchors, the season pass's reader) and
    conditioned on the games the logs resolved -- the season pass's own chain
    (season_sim._tag_chain on the pass's week state), so advice and the pass
    draw the same games for every tag. A tag the line's record does not have
    yet (a refresh during the lock prices no line) is anchored at the fetch
    date, the line's own rule for a new tag (week_state.reconcile_tags), and
    listed in the meta; a free agent's or a pending claim's at the fetch date,
    as before (advice_v2.with_fetch_anchors);
  - injury entries: through the projections (load_player_projections applies
    INJURY_OVERRIDES); a chat move's IL eligibility is the plan's own rule on
    them (roster_plan.out_all_week, 44b s.5);
  - projections: the season pass's own -- the roster plan's player index
    (roster_plan.for_run: PLAYERLIST with INJURY_OVERRIDES, season-to-date
    actuals blended in by populate_actual_stats, the rostered players' objects
    from load_all_team_projections), so effective_fppg is the line's and the
    pass's. (V2 read load_player_projections alone: projection only, no
    actuals; HANDOFF_ADVICE_TITLE_TERM's check found it.)
  - the roster plan: the season pass's (roster_plan.for_run on the same data,
    team projections and tags, its known moves the ledger's), as
    advice_v2.PlanSpec: the horizon's baseline and the title term's later
    weeks are read off it, and a move is priced by rebuilding it with the move
    as known moves. Its lazily read inputs (the stakes, the keeper watch) are
    read here, so the engine reads no file;
  - keep chances: the keeper watch (drop_inputs.keep_chances, K = 5: the
    roster plan's and 18b's), for the top-4 protection (decision 3a) -- read
    through the plan's own DropContext when the plan starts this week (44a:
    one read, and the plan's activation rule and advice protect from the
    same numbers);
  - stakes: the latest priced run's, through drop_inputs.read_stakes (their one
    reader), in 18b's units;
  - opponents: SCHEDULE.json for regular-season weeks; for bracket and Cup
    weeks the bracket's pairing once it is set (bracket_opponents), else no
    matchup (no win-chance term) -- the points tie-break then ranks;
  - each team's weekly standard deviation: the team projections' (the same
    load_all_team_projections the line and the season pass read), so the
    engine's win chances carry the same team noise as the line's;
  - banked points: none. No horizon starts mid-week: a Monday move starts
    today, the window's first day, and a chat move next Monday.

THE ACTIVATION STEP (44a): when the plan activates an IL occupant at the
advised window (advice_v2.activation_step: a chat move's next Monday), each
output carries it per manager -- "activation" in advice_latest.json and the
history row, a "Step:" line in advice_show.py, the hub card's first line, and
the summary's ADVICE line -- before the pick: "Haliburton is back for week 6:
activate him and drop X. It costs no add." Nobody returning: no field, no
line (null). The drop is the plan's one activation rule's
(roster_plan.activation_drops); the pick is priced on the roster after it.

THE ACTIVATION, PRICED (4c3): the step is priced like a move against doing
nothing (advice_v2.price_activation: the returners held in IL through the
horizon, no drop, no other move -- LEAGUE_RULES rule 3). "activation" gains
"step": 0, its numbers (dwp, wp_base, dpts, dstarts, the title terms,
title_odds) and "texts" ({"numbers": "+x% vs Opp ...", "reason", "v2"}); the
history row carries them; the summary's Step line and advice_show print the
numbers; the hub card's activation line gains its numbers line (step_numbers)
and nothing else. "plan_total" is then measured against doing nothing too, so
it includes the activation (plan_total.includes_activation), and each step's
"cumulative" starts from the activation. A file from before 4c3 has no
numbers on "activation": every reader shows the step as before.

KEEPING HIM IN IL ONE WEEK (H54, advice_v2.price_hold / choose_il): for a
manager with a returner, "hold" is option B -- the returners kept in IL at
this window, activated by the plan's rule at the next -- priced against doing
nothing like the activation, with "vs_activate" (B minus A: A is the plan's
total when it has steps, else the activation) and its texts (the hold
sentence, "numbers" against activating now, "reason", "v2"); null when there
is no returner, and {"offered": false, "why_not"} when B is not offered.
"il_choice" says which won ({"choice": "activate"|"hold", the two scores,
the margin, the bar}). When A wins nothing else changes. When B wins the plan
is the hold: "move", "plan", "plan_total" and "backup" are empty (a hold
blocks every move this window), "plan_stop" is {"code": "hold"}, and A's
steps and total move to "activate_plan" / "activate_total" (advice_show and
the history row keep them). "activation" keeps A's step and numbers either
way. A file from before 54 has none of these keys: every reader shows it as
before.

AB1 (claude/HANDOFF_AB1_ADVICE_BATCH_2026-12-07.md), all additive:
  "keep"   the fourth option (H55: keep the returners in IL, still tagged
           IL-eligible today on a Monday move, and still make the steps), as
           "hold" is written: its numbers against doing nothing, "vs_activate",
           "chosen", the texts; {"offered": false, "why_not"} when not offered.
           "il_choice" adds keep_offered / keep_why_not / keep_score /
           keep_margin. When K wins, "plan" and "move" stand, "plan_total" is
           K's (the steps included, no activation) and A's moves to
           "activate_total". "hold" gains "blocks" (false: the hold blocks no
           move, a Q/D returner on a Monday).
  "early"  each mid-week returner the plan keeps in IL at this window,
           activated now instead (advice_v2.price_early): numbers against the
           plan as it stands, "score", "recommended" (above hold_bar), texts.
  goals    a goal step's "reason" and "v2.why" speak of the goal's own weeks
           (goal_why, goal_reason; v2 "weeks" are the goal's for a wins goal);
           the Semifinals, Finals and Cup goals when in reach
           (advice_goals.in_reach), "postseason_public" beside far_public.

THE NEW HUB'S STRINGS (4c3, the Market tab's Advice view): every move, the
activation carry text.v2 (the activation texts.v2) -- "weeks" ([{"label":
"Wk 6", "value": "+4.6%", "dir"}] per horizon week), "tiles" (Starts, Points
and, when shown, Title odds) and "why" (one sentence); plan_total.text.v2 adds
"label" ("Both moves", "All three": the activation counts) and "title" in
plan_total.v2 (plan_total.text stays the string every reader uses); each
manager gets "v2_empty", the one-sentence state ("Standing pat is best this
week." / "No adds left. Resets Monday.").

THE PLAN (H53, claude/HANDOFF_53_ADVICE_PLAN_2026-11-18.md): each manager's
advice is a plan of up to his adds left (advice_v2.plan_for), capped by
league_config advice.plan_steps_max (required). Per manager "plan" is the
ordered steps -- each carrying everything a move carries, plus "step", its own
"also_wanted_by" (another manager's shown advice adds him, in any goal or option: mark_also_wanted, E1) and "cumulative"
(the steps so far, summed) -- and "plan_total" is the whole plan priced
directly against no move. "move" IS plan[0] (every reader before 53 works
unchanged) and "backup" stays, for step 1 only. Each step's pricing time is
in "seconds" (and so in the run log's advice block).

THE OUTPUTS (state, config/STATE_MANIFEST.json):
  output/advice_latest.json     the latest run's advice: per manager his plan
                                (move = its first step) and backup with every
                                number, the reason, the
                                horizon, "also wanted by", the title-odds change,
                                the run id and its cause, and the display strings
  output/advice_history.jsonl   append-only, one row per run (V4's scorecard
                                reads it): each manager's top move and backup,
                                predicted gains, horizon, as-of; Monday's 12:01
                                nightly row is "published": true
write() is the one writer of both (a source test pins it).

ONE MANAGER'S FAILURE IS HIS ALONE (AF1, 12-16: two nights of Garrett's step
blanked all four pages). Balanced is made per manager (advice_v2.advise_all's
errors); a manager whose advice cannot be made gets failed_entry: no move, the
"could not be updated" line and his "error"; "failed" ({manager: error}) and
"failed_traceback" name him in both outputs, the run's block carries "failed",
and the summary prints "ADVICE FAILED for <manager>: ...". His goals are not
priced. What is everyone's (the inputs, the plan build), or every manager
failing, still fails the step:

A FAILURE NEVER STOPS THE RUN: advice is not a price and prices nothing; a
failed step must not keep the hub from publishing. It is loud instead: the
error is written to both outputs (the hub's view, when on, says the advice
could not be updated, and shows no stale pick), the run's "advice" block
carries it, and the run summary prints ADVICE FAILED.
"""

from __future__ import annotations

from .hub_v2.text import signed1, printed1     # DEC1: one decimal on Advice's points
import json
import time
import traceback
from dataclasses import replace as _dc_replace
from datetime import date, datetime
from pathlib import Path
from typing import Optional

LATEST_FILE = Path("output") / "advice_latest.json"
HISTORY_FILE = Path("output") / "advice_history.jsonl"
SCHEMA = 1
SWITCH_VALUES = ("off", "on")


class AdviceInputError(RuntimeError):
    """An input the advice needs is missing or contradicts another."""


# =============================================================================
# the hub switch (config advice.hub, required)
# =============================================================================

def hub_switch(cfg: dict = None) -> str:
    """league_config.json advice.hub: "off" or "on", required. Missing or
    anything else raises (UnspecifiedRule / AdviceInputError)."""
    if cfg is None:
        from .data_loader import league_rule
        v = league_rule("advice", "hub")
    else:
        if "advice" not in cfg or "hub" not in (cfg["advice"] or {}):
            from .data_loader import UnspecifiedRule
            raise UnspecifiedRule("league_config.json has no advice.hub")
        v = cfg["advice"]["hub"]
    if v not in SWITCH_VALUES:
        raise AdviceInputError(f"league_config.json advice.hub is {v!r}; it must be one of {SWITCH_VALUES}")
    return v


def plan_steps_max(cfg: dict = None) -> int:
    """league_config.json advice.plan_steps_max (H53): the most steps a plan
    shows, an integer from 1 to the add budget, required. Missing raises
    UnspecifiedRule; anything else raises AdviceInputError."""
    if cfg is None:
        from .data_loader import league_rule
        v = league_rule("advice", "plan_steps_max")
    else:
        if "advice" not in cfg or "plan_steps_max" not in (cfg["advice"] or {}):
            from .data_loader import UnspecifiedRule
            raise UnspecifiedRule("league_config.json has no advice.plan_steps_max")
        v = cfg["advice"]["plan_steps_max"]
    from . import move_ledger as ml
    budget = ml.roster_shape()[2]
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= int(budget):
        raise AdviceInputError(f"league_config.json advice.plan_steps_max is {v!r}; it must be an integer "
                               f"from 1 to the add budget ({budget})")
    return v


def options_n(cfg: dict = None) -> int:
    """league_config.json advice.options_n (AR1 s.1a): how many first moves each
    goal (and Balanced) lists, best first, from the ranking the plan's step 1
    is chosen from. An integer from 1 to 5, required. Missing raises
    UnspecifiedRule; anything else raises AdviceInputError."""
    if cfg is None:
        from .data_loader import league_rule
        v = league_rule("advice", "options_n")
    else:
        if "advice" not in cfg or "options_n" not in (cfg["advice"] or {}):
            from .data_loader import UnspecifiedRule
            raise UnspecifiedRule("league_config.json has no advice.options_n")
        v = cfg["advice"]["options_n"]
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 5:
        raise AdviceInputError(f"league_config.json advice.options_n is {v!r}; it must be an integer from 1 to 5")
    return v


def show_title_odds(cfg: dict = None) -> bool:
    """league_config.json advice.show_title_odds: true or false, required.
    Missing raises UnspecifiedRule; anything but a JSON boolean raises."""
    if cfg is None:
        from .data_loader import league_rule
        v = league_rule("advice", "show_title_odds")
    else:
        if "advice" not in cfg or "show_title_odds" not in (cfg["advice"] or {}):
            from .data_loader import UnspecifiedRule
            raise UnspecifiedRule("league_config.json has no advice.show_title_odds")
        v = cfg["advice"]["show_title_odds"]
    if not isinstance(v, bool):
        raise AdviceInputError(f"league_config.json advice.show_title_odds is {v!r}; it must be true or false")
    return v


# =============================================================================
# the ledger's part: rosters per horizon week, the pool, the adds left
# =============================================================================

def ledger_view(world, rows: list, states: list, weeks: tuple, playerlist) -> dict:
    """The rosters as they will stand in each horizon week (the ledger's
    pending moves applied, move_ledger.rosters_after), the players reserved by
    a pending claim (rule 10), and the pool (rules 10-11).
    {"rosters": [{m: (active, il)}, {m: (active, il)} or None],
     "reserved": set, "pool": [names], "notes": [...]}"""
    from . import move_ledger as ml
    from .data_loader import roster_index
    w1, w2 = weeks
    out = []
    notes = []
    for w in (w1, w2):
        if w is None:
            out.append(None)
            continue
        ra = ml.rosters_after(world, rows, states, w)
        notes += ra["notes"]
        out.append({m: (tuple(n for n in v if n not in set(ra["il"].get(m, []))), tuple(ra["il"].get(m, [])))
                    for m, v in ra["rosters"].items()})
    live = ml.live(world, ml.entries(rows), states)
    reserved = {c["player"] for c in ml.budget_claims(live) if ml.reserved_by(live, c["player"]) is not None}
    first = out[0]
    on_roster = roster_index({m: list(a) + list(i) for m, (a, i) in first.items()})
    res_idx = roster_index({"reserved": sorted(reserved)})
    pool = [n for n in playerlist if n not in on_roster and n not in res_idx]
    return {"rosters": out, "reserved": reserved, "pool": pool, "notes": list(dict.fromkeys(notes))}


def adds_left(world, rows: list, states: list, budget_week: int, budget: int, managers) -> dict:
    """{manager: adds left in budget week `budget_week`}: the ledger's counter
    (move_ledger.adds_used: transaction_rulings.adds_by_budget_week, the one
    counter, plus the week's pending claims not yet in Yahoo). Never a second
    count."""
    from . import move_ledger as ml
    used = ml.adds_used(world, ml.entries(rows), states, int(budget_week))
    return {m: int(budget) - len(used.get(m, [])) for m in managers}


# =============================================================================
# bracket and Cup weeks: the pairing once it is set
# =============================================================================

def pairing_map(pairs, seeds: dict) -> dict:
    """{manager: (opponent, tie value)} for seeded pairs: a tied week goes to
    the higher seed (tiebreaker_rules series_week / cup_game, higher_seed)."""
    out = {}
    for a, b in pairs:
        if a not in seeds or b not in seeds:
            raise AdviceInputError(f"no seed for {a} or {b}")
        hi = a if int(seeds[a]) < int(seeds[b]) else b
        out[a] = (b, 1.0 if hi == a else 0.0)
        out[b] = (a, 1.0 if hi == b else 0.0)
    return out


def series_results(pairs, scores_by_week: dict, seeds: dict) -> list:
    """[(winner, loser)] of each best-of series over the weeks given (every
    week played; a tied week to the higher seed)."""
    out = []
    for a, b in pairs:
        wins = {a: 0, b: 0}
        for w in sorted(scores_by_week):
            s = scores_by_week[w]
            if a not in s or b not in s:
                raise AdviceInputError(f"week {w} has no score for {a} or {b}")
            if float(s[a]) == float(s[b]):
                win = a if int(seeds[a]) < int(seeds[b]) else b
            else:
                win = a if float(s[a]) > float(s[b]) else b
            wins[win] += 1
        winner = a if wins[a] > wins[b] else b
        out.append((winner, b if winner == a else a))
    return out


def bracket_opponents(data, week: int) -> dict:
    """{manager: (opponent, tie value)} for bracket or Cup week `week` once
    its pairing is set, {} before (no matchup yet: no win-chance term): the
    one function the engine's own bracket uses (season_outcomes.postseason_of,
    12-23: it reads the finished weeks from the logs, so the round's first
    night has its matchups). A tie rule other than higher_seed raises."""
    from .data_loader import league_rule
    for k in ("series_week", "cup_game"):
        if league_rule("tiebreaker_rules", k) != "higher_seed":
            raise AdviceInputError(f"tiebreaker_rules.{k} is {league_rule('tiebreaker_rules', k)!r}: "
                                   "advice models higher_seed only")
    from .season_outcomes import postseason_of
    got = postseason_of(data).get(int(week))
    return pairing_map(got["pairs"], got["seeds"]) if got else {}


def phase_of(week: int) -> str:
    """"regular_season", "playoffs" or "cup" for a fantasy week."""
    from .data_loader import CURRENT_SEASON, regular_season_weeks_for
    from .simulator_playoff_odds import bracket_weeks
    if int(week) <= int(regular_season_weeks_for(CURRENT_SEASON)):
        return "regular_season"
    if int(week) in bracket_weeks():
        return "playoffs"
    return "cup"


def opponents_for(data, weeks, managers) -> tuple:
    """({manager: {week: opponent or None}}, {(manager, week): tie value}).
    Regular season: SCHEDULE.json (a manager with no matchup raises); a tied
    week is half a win (tiebreaker_rules.tie_win_value). Bracket and Cup:
    bracket_opponents."""
    from .data_loader import league_rule
    opp = {m: {} for m in managers}
    ties = {}
    half = float(league_rule("tiebreaker_rules", "tie_win_value"))
    for w in weeks:
        if w is None:
            continue
        if phase_of(w) == "regular_season":
            entry = next((x for x in data.schedule.get("weeks", []) if int(x["week"]) == int(w)), None)
            if entry is None:
                raise AdviceInputError(f"SCHEDULE.json has no week {w}")
            for mu in entry.get("matchups") or []:
                a, b = mu["manager_a"], mu["manager_b"]
                opp[a][w], opp[b][w] = b, a
                ties[(a, w)] = ties[(b, w)] = half
            missing = [m for m in managers if w not in opp[m]]
            if missing:
                raise AdviceInputError(f"SCHEDULE.json week {w} has no matchup for {', '.join(missing)}")
        else:
            bo = bracket_opponents(data, w)
            for m in managers:
                if m in bo:
                    opp[m][w] = bo[m][0]
                    ties[(m, w)] = bo[m][1]
                else:
                    opp[m][w] = None
    return opp, ties


# =============================================================================
# the inputs, from the live files
# =============================================================================

def line_chain(base, data, tps: dict, run, tags, fetch_day: date) -> tuple:
    """TA1: (simulator_betting.TagChain or None, meta) -- THE SEASON PASS'S
    CHAIN for the week in progress, so advice draws every chain tag's games
    as the live line and the pass do (claude/HANDOFF_TA1_TAG_ANCHORS_2026-12-07).

    The pass's own pieces, in its own order (season_sim.run_season): the weeks
    in progress (weeks_in_progress: bracket and Cup weeks too), and their states from the pass's one
    week-state function, season_sim.in_progress_states (DS1: each week's as-of,
    _as_of_for, and played state, week_state.week_state on the plan's rosters
    for that week: roster_plan.week_rosters of this run's plan, the plan the
    pass plays),
    the week's live-line tag record (title_odds_run.line_anchors), and the
    chain built by season_sim._tag_chain -- which refuses a second week in
    progress. No week in progress with days to play (a Monday window run),
    or no chain tag on a roster: None, and every tag is anchored at the fetch
    date as before.

    A rostered chain tag the line's record lacks, or holds under another tag,
    is not the pass's case (the pass refuses it, TagAnchorsMissing): it is a
    tag fetched after the line last priced -- a refresh during the lock, which
    prices no line. It is anchored at the fetch date, the line's own rule for
    a new or changed tag (week_state.reconcile_tags: at the run's as_of, its
    league day), and named in the meta ("fetch_anchored"). The record itself
    must exist: a missing file raises (line_anchors)."""
    from . import absence, season_sim as ss
    from .data_loader import PlayerIndex
    from .title_odds_run import line_anchors
    # DS1: the pass's own week-state loop (season_sim.in_progress_states), never a copy
    states = ss.in_progress_states(data, run, tps,
                                   ss.weeks_in_progress(data))
    live = sorted(w for w, st in states.items() if st[3].remaining)
    if not live:
        return None, {"note": "no week in progress: every tag anchored at the fetch date"}
    tidx = PlayerIndex(dict(tags))
    read = line_anchors(base)
    rec = None
    merged, fresh = {}, []
    for tp in tps.values():
        for n in tp.players:
            raw = tidx.get(n)
            tag = absence.chain_tag(raw) if raw is not None else None
            if tag is None:
                continue
            if rec is None:
                rec = PlayerIndex(dict(read(live[-1])))     # a second live week: _tag_chain refuses
            r = rec.get(n)
            if r is not None and absence.chain_tag(r[0]) == tag:
                merged[n] = r
            else:
                merged[n] = (raw, fetch_day)
                fresh.append(n)
    entries = {int(e["week"]): e for e in data.schedule.get("weeks", [])}
    chain, anchors = ss._tag_chain(states, entries, tags, tps, merged)
    if chain is None:
        return None, {"note": "no chain tag on a roster: every tag anchored at the fetch date"}
    return chain, {"week": int(chain.week_info[0]), "as_of": chain.as_of.isoformat(),
                   "anchors": {n: a.isoformat() for n, a in sorted(anchors.items())},
                   "fetch_anchored": sorted(fresh)}


def build(base_path, now: datetime, data=None):
    """(MondayInputs, Horizon, meta) as of `now` (the league clock), or
    (None, None, meta) when no window is left this season. Reads only."""
    from . import advice_v2 as av, drop_inputs as di, injured_drop, move_ledger as ml, price_lock
    from . import tag_records, week_state as ws
    from .data_loader import (CURRENT_SEASON, MANAGERS, PlayerIndex, load_all_data,
                              regular_season_weeks_for)
    from . import roster_plan
    from .hub_state import free_agent_tags
    from .projections import load_all_team_projections
    from .simulator_betting import schedule_week_dates
    from .simulator_playoff_odds import bracket_weeks
    base = Path(base_path)
    if now.tzinfo is None:
        raise AdviceInputError("advice runs on the league clock (an aware datetime)")
    data = data or load_all_data(base, current_week=None)
    today = now.date()
    week = ws.week_for_date(data, today)
    wk_dates = {int(w): list(v) for w, v in schedule_week_dates(data).items()}
    close = price_lock.window_close(wk_dates[week][0], data.nba_schedule)
    hz = av.horizon_for(now, week, wk_dates, close)
    meta = {"week": week, "week_first_day": wk_dates[week][0].isoformat(),
            "closes": close.isoformat(timespec="minutes")}
    if hz is None:
        meta["note"] = "no window is left this season"
        return None, None, meta
    managers = list(MANAGERS)
    # --- the ledger: rosters per horizon week, the pool, adds left
    world = ml.World.from_base(base, now=now, data=data)
    rows, states = ml.read_rows(base), ml.read_states(base)
    pl_names = [str(n) for n in data.playerlist["player_name"]]
    lv = ledger_view(world, rows, states, hz.weeks, pl_names)
    first, second = lv["rosters"]
    active_cap, il_cap, budget = ml.roster_shape()
    left = adds_left(world, rows, states, hz.budget_week, budget, managers)
    # --- the season pass's roster plan, and its projections (actuals blended)
    tag_row = tag_records.latest(base)
    tags = tag_records.as_tags(tag_row)
    tps = load_all_team_projections(data)
    run = roster_plan.for_run(data, tps, tags, today=today, now=now)   # 44b s.2: the run's clock
    drops = run.args["drops"]
    if drops is not None and drops.note() is None:      # read now: the engine reads no file
        for m in managers:
            drops.keep(m)
    pidx = run.args["players"]
    named = set()
    for ro in (first, second):
        for m, (a, i) in (ro or {}).items():
            named.update(a)
            named.update(i)
    proj, unprojected = {}, []
    for n in sorted(named):
        p = pidx.get(n)
        if p is None:
            raise AdviceInputError(f"{n} (on a roster in the horizon) is not in data/PLAYERLIST.xlsx: "
                                   "no projection to price him")
        proj[n] = p
    pool = []
    for n in lv["pool"]:
        p = pidx.get(n)
        if p is None:
            unprojected.append(n)
            continue
        proj[n] = p
        pool.append(n)
    # --- the tags, anchored at their fetch date
    anchor = date.fromisoformat(tag_row["league_day"])
    yahoo_rostered = [n for v in data.get_current_rosters().values() for n in v]
    statuses = dict(tag_records.hub_tags(tag_row, yahoo_rostered))
    others = [n for n in sorted(named) if n not in set(yahoo_rostered)] + pool
    statuses.update({n: t for n, t in free_agent_tags(tag_row, others).items()
                     if t not in (None, "HEALTHY")})
    nba_outs = dict((tag_row.get("tags") or {}).get("nba_outs") or {})
    decided = dict((tag_row.get("tags") or {}).get("decided") or {})      # IA1
    fa_decided = dict((tag_row.get("tags") or {}).get("free_agent_decided") or {})   # S3: the screen only
    # --- TA1: the season pass's chain for the week in progress (None on a Monday window run)
    chain, chain_meta = line_chain(base, data, tps, run, tags, anchor)
    # --- keep chances (decision 3a): the keeper watch; a player joining by a
    # pending claim has none yet, a player traded in carries his. Through the
    # plan's DropContext when the plan starts this week (the same call, week - 1):
    # one read, and the activation rule and advice protect from the same numbers
    if drops is not None and int(run.start_week) == int(week):
        keep_all = {m: dict(drops.keep(m)) for m in managers}
    else:
        keep_all = di.keep_chances(data, base, week - 1)
    by_player = {}
    for m, d in keep_all.items():
        for n, c in d.items():
            by_player[n] = c
    kidx = PlayerIndex(by_player)
    keep, joining = {}, {}
    for m in managers:
        names = set(first[m][0]) | set(first[m][1])
        if second is not None:
            names |= set(second[m][0]) | set(second[m][1])
        keep[m], joining[m] = {}, set()
        for n in sorted(names):
            c = kidx.get(n)
            if c is None:
                joining[m].add(n)
            else:
                keep[m][n] = float(c)
        on_yahoo = set(data.get_current_rosters().get(m, []))
        stray = [n for n in joining[m] if n in on_yahoo]
        if stray:
            raise AdviceInputError(f"the keeper watch has no keep chance for {', '.join(stray)} ({m}'s "
                                   "roster): protection (decision 3a) cannot be decided")
    # --- IL eligibility at the horizon's window (rule 2)
    actives = [n for m in managers for n in first[m][0]]
    if hz.kind == av.MONDAY:
        il_ok = av.monday_il_eligible(actives, statuses)
    else:
        # 44b s.5: the plan's rule (roster_plan.out_all_week) on the plan's own projections
        il_ok = av.chat_il_eligible(actives, proj, hz.weeks[0])
    # --- stakes and opponents
    blob, note = di.read_stakes(base)
    if blob is None:
        raise AdviceInputError(f"no usable stakes: {note}")
    last_reg = int(regular_season_weeks_for(CURRENT_SEASON))
    stakes = {m: di.team_stakes(blob, m, hz.weeks[0], last_regular=last_reg, bracket=bracket_weeks(),
                                path=str(di.stakes_path(base)))
              for m in managers}
    opponents, ties = opponents_for(data, hz.weeks, managers)
    missing_sd = [m for m in managers if m not in tps]
    if missing_sd:
        raise AdviceInputError(f"no team projection (weekly std dev) for {', '.join(missing_sd)}")
    weekly_sd = {m: float(tps[m].weekly_std_dev) for m in managers}
    later = {}
    if second is not None:
        for m in managers:
            if (set(second[m][0]), set(second[m][1])) != (set(first[m][0]), set(first[m][1])):
                later[m] = second[m]
    inp = av.assemble(horizon=hz, season=CURRENT_SEASON, nba_schedule=data.nba_schedule,
                      schedule_weeks=data.schedule["weeks"], durability_prior=data.durability_prior,
                      anchor=anchor, projections=proj, statuses=statuses, rosters=first,
                      shape=(active_cap, il_cap), adds_left=left, keep=keep, opponents=opponents,
                      pool=pool, il_eligible=il_ok, later=later, joining=joining,
                      reserved=frozenset(lv["reserved"]), stakes=stakes,
                      drop_config=injured_drop.from_rules(), tie_value=ties, nba_outs=nba_outs,
                      weekly_sd=weekly_sd, plan=av.PlanSpec(dict(run.args)), decided=decided,
                      fa_decided=fa_decided, tag_chain=chain)
    # AB1: the postseason goals' stakes (drop_inputs maps the file, as it does every stake)
    inp.bracket_stakes = di.bracket_stakes(blob, managers, path=str(di.stakes_path(base)))
    # V5: each manager's own team status (config/TEAM_STATUS.json): a rule only for win-now or rebuild
    # (league_config advice.team_status, required); Balanced or not set is today's Advice, bit for bit
    from . import team_status as tsm
    inp.team_status = tsm.status_rules(base, managers=managers)
    # AP1 (config real_plans "on"): nobody's open spot is filled through the last week advice reports
    # (the grid's); off: unchanged
    from .advice_goals import GRID_WEEKS
    inp = av.with_open(inp, int(hz.weeks[0]) + GRID_WEEKS - 1)
    meta["team_status"] = {m: r.status for m, r in sorted(inp.team_status.items())}
    meta.update({"anchor": anchor.isoformat(), "tag_chain": chain_meta, "tags_taken_at": tag_row["taken_at"],
                 "tags_run": tag_row["run_id"], "pool": len(pool), "unprojected_free_agents": len(unprojected),
                 "reserved": sorted(lv["reserved"]), "ledger_notes": lv["notes"],
                 "stakes_as_of": blob.get("as_of"), "stakes_run": blob.get("run_id"),
                 "joining": {m: sorted(v) for m, v in joining.items() if v},
                 "later": sorted(later), "budget": budget,
                 "plan": {"start_week": run.start_week, "known": run.args.get("known") or {},
                          "notes": list(run.notes)},
                 "weekly_sd": {m: round(v, 1) for m, v in weekly_sd.items()}})
    return inp, hz, meta


# =============================================================================
# what is written
# =============================================================================

def _move_dict(p, score, inputs, hz, cfg) -> dict:
    regular = phase_of(hz.weeks[0]) == "regular_season"
    no_stakes = phase_of(hz.weeks[0]) == "cup"
    t = None if no_stakes else p.title_odds(cfg, regular)
    mo = p.move
    return {"kind": mo.kind, "add": mo.add, "drop": mo.drop, "to_il": mo.to_il,
            "followup_drop": p.followup_drop, "followup_standin": bool(p.followup_standin),
            "describe": mo.describe(),
            "score": round(float(score), 6), "flat": bool(p.flat()),
            "dwp": [round(x, 6) for x in p.dwp],
            "wp_base": [None if x is None else round(x, 6) for x in p.wp_base],
            "dpts": [round(x, 3) for x in p.dpts], "dstarts": [round(x, 3) for x in p.dstarts],
            "dT_horizon": round(p.dT_horizon, 6), "dT_later": round(p.dT_later, 6),
            "dT_rs": round(p.dT_rs, 6), "dT_po": round(p.dT_po, 6),
            "dpts_later": round(p.dpts_later, 3),
            # DS1 (V4 decision 6): the engine's own stake scale, unrounded -- the score's later
            # term is dT_later / lbar (advice_v2.Weighting.score); the re-check reads it
            "lbar": float(p.lbar),
            "title_odds": None if t is None else round(t, 6),
            "title_label": None if no_stakes else ("title odds" if regular else "playoff title odds"),
            "reason": p.reason(),
            # AR3: a stash's return week (the plan activates him), and the week a drop-paired
            # stash's plan stand-in joins (it uses that week's add); None otherwise
            "back_week": getattr(p, "back_week", None), "standin_week": getattr(p, "standin_week", None)}


def _pct(x: float) -> str:
    return f"{100.0 * x:+.1f}%".replace("-", "\u2212")


def _md(d: date) -> str:
    return f"{d:%a} {d:%m-%d}"


def move_text(m: dict) -> str:
    """'Add X, drop Y' or the IL step, in words."""
    k = m["kind"]
    if k == "add_drop":
        return f"Add {m['add']}, drop {m['drop']}"
    if k == "add_open":
        return f"Add {m['add']} (open roster spot)"
    if k == "il_add":
        return f"Move {m['to_il']} to an open IL slot, add {m['add']}"
    if k == "il_swap":
        return f"Drop {m['drop']} from the IL slot, move {m['to_il']} into it, add {m['add']}"
    if k == "il_stash":                                  # AR3
        return f"Add {m['add']} straight into an open IL slot (no drop)"
    raise AdviceInputError(f"unknown move kind {k!r}")


def numbers_text(m: dict, horizon: dict, opponents: dict, *, show_title: bool) -> str:
    """'+6.0% vs Hayden this week, +2.0% vs Benton next week \u00b7 title odds +0.4%'.
    show_title (advice.show_title_odds): False leaves the title-odds part out
    entirely -- the hub shows no number; advice_show.py says "hidden"."""
    names = ("this week", "next week") if horizon["kind"] == "monday" else ("next week", "the week after")
    bits = []
    for k, w in enumerate(horizon["weeks"]):
        if w is None:
            bits.append(f"no week {horizon['weeks'][0] + 1} this season")
            continue
        o = opponents.get(str(w))
        if o is None:
            bits.append(f"no matchup set {names[k]} (week {w})")
        else:
            bits.append(f"{_pct(m['dwp'][k])} vs {o} {names[k]}")
    s = ", ".join(bits)
    if not show_title:
        return s
    if m["title_label"] is None:
        s += " \u00b7 no title odds at stake in the Cup"
    else:
        s += f" \u00b7 {m['title_label']} {_pct(m['title_odds'] or 0.0)}"
    return s


def reason_text(m: dict, horizon: dict) -> str:
    """The reason line in the league's terms, from Priced.reason()'s pieces:
    startable games, then points when the matchups are decided."""
    names = ("this week", "next week") if horizon["kind"] == "monday" else ("next week", "the week after")
    st = m["dstarts"]
    tot = st[0] + st[1]
    word = "start" if abs(round(tot, 1)) == 1.0 else "starts"
    parts = [f"{tot:+.1f} {word} ({names[0]} {st[0]:+.1f}, {names[1]} {st[1]:+.1f})".replace("-", "\u2212")]
    pts = m["dpts"][0] + m["dpts"][1]
    parts.append(f"{signed1(pts)} pts".replace("-", "\u2212"))
    if m["flat"]:
        parts.append("the matchups are as good as decided, so it is ranked on points")
    return "; ".join(parts)


def step_move_text(m: dict, k: int, n: int) -> str:
    """A plan step's move line (H53): "1. Add X, drop Y", "2. Then add Z,
    drop W" -- "then", so nobody reads step 2 as an alternative to step 1.
    A one-step plan has no number."""
    t = move_text(m)
    if n <= 1:
        return t
    if k == 1:
        return f"1. {t}"
    return f"{k}. Then {t[0].lower()}{t[1:]}"


def plan_text(total: dict, horizon: dict, opponents: dict, *, show_title: bool) -> str:
    """'Plan: +9.0% vs Hayden next week, +4.1% vs Benton the week after'."""
    return "Plan: " + numbers_text(total, horizon, opponents, show_title=show_title)


STOP_TEXT = {"adds": "uses every add left", "cap": "stops at advice.plan_steps_max",
             "pat": "stops: no further move beats standing pat",
             "bar": "stops: the next add would be the last, and no move clears the last add's bar"}


def followup_text(m: dict, horizon: dict) -> str:
    if not m.get("followup_drop"):
        return ""
    w2 = horizon["weeks"][1]
    who = m.get("to_il") or m["add"]                     # AR3: a stash's IL player is his add
    if m["followup_drop"] == who:                        # AF1: the plan drops him there for another returner
        return f"Then, in week {w2}'s window: drop {who} from IL."
    if m.get("followup_standin"):
        return (f"Then, in week {w2}'s window: when {who} returns, drop the replacement-level "
                f"pickup the plan assumes by then ({m['followup_drop']}).")
    return f"Then, in week {w2}'s window: drop {m['followup_drop']} when {who} returns."


def _and(names) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _day(iso: str) -> str:
    d = date.fromisoformat(str(iso))
    return f"{d.strftime('%A')} {d.strftime('%m-%d')}"


def step_text(step: dict) -> str:
    """The activation step in words (44a): "Haliburton is back for week 6:
    activate him and drop X. It costs no add." A returner activated before
    his return date (a mid-week returner the plan activates early, 44b s.4)
    is named with the day (44c): "Haliburton is back Saturday 11-21, for
    week 5: activate him and drop X." A returner the same step drops (AF1) is
    never "activated" in the text: "Knueppel is back Friday 12-25, for week 9:
    activate him, drop Dosunmu and drop VanVleet from IL." """
    from .advice_v2 import step_il_drops, step_places, step_stays
    il_drops = list(step_il_drops(step))
    back, drops = list(step_stays(step)), [n for n in step["drops"] if n not in il_drops]
    early = {n: step["returns"][n] for n in back if n in step["returns"]}
    one = len(back) == 1
    s = f"{_and(back)} {'is' if one else 'are'} back"
    if early and len(set(early.values())) == 1 and len(early) == len(back):
        s += f" {_day(next(iter(early.values())))}, for week {step['week']}"
    else:
        s += f" for week {step['week']}"
        if early:
            s += " (" + ", ".join(f"{n} from {_day(d)}" for n, d in early.items()) + ")"
    s += f": activate {'him' if one else 'them'}"
    place = list(step_places(step))
    if place:
        s += f", move {_and(place)} to IL" if drops or il_drops else f" and move {_and(place)} to IL"
    if il_drops:
        s += (f", drop {_and(drops)}" if drops else "") + f" and drop {_and(il_drops)} from IL"
    else:
        s += f" and drop {_and(drops)}" if drops else "" if place else " (there is room: nobody goes)"
    return s + ("" if s.endswith(".") else ".") + " It costs no add."


def drops_text(drops, il) -> str:
    """"X and Y", a drop who is one of `il` (a returner held in IL until that
    window, AF1) named with his slot: "X and Y from IL"."""
    return _and([f"{n} from IL" if n in set(il) else n for n in drops])


FIRST_TEXT = "Needed before any add: while a healthy player sits in IL, you can't make moves."
EMPTY_V2 = {"adds": "No adds left. Resets Monday.", "pat": "Standing pat is best this week.",
            "bar": "Standing pat is best this week: no move is worth your last add."}
PLAN_LABELS = {2: "Both moves", 3: "All three", 4: "All four", 5: "All five"}


def _dir(x: float, digits: int = 1, scale: float = 100.0) -> str:
    v = round(scale * float(x), digits)
    return "up" if v > 0 else "down" if v < 0 else "flat"


def v2_weeks(m: dict, horizon: dict, opponents: dict) -> list:
    """The Advice view's two columns: [{"label": "Wk 6", "value": "+4.6%",
    "dir"}] per horizon week; a week with no matchup or past the season is a
    dash."""
    out = []
    for k, w in enumerate(horizon["weeks"]):
        if w is None:
            out.append({"label": f"Wk {horizon['weeks'][0] + 1}", "value": "\u2014", "dir": "flat"})
        elif opponents.get(str(w)) is None:
            out.append({"label": f"Wk {w}", "value": "\u2014", "dir": "flat"})
        else:
            out.append({"label": f"Wk {w}", "value": _pct(m["dwp"][k]), "dir": _dir(m["dwp"][k])})
    return out


def v2_tiles(m: dict, *, show_title: bool) -> list:
    """The tap-open tiles, POINTS FIRST (Part B, 5F_NOTES item 7; Nick, 11-23):
    Points, Starts, then (advice.show_title_odds) Title odds. The Starts tile
    here is the simulated mean ("Exp. starts", decimals); the hub replaces it
    with the exact count on today's tags and names the days (hub_v2.market,
    ranges.move_starts: Team > Schedule's own fill), keeping this mean in the
    tile's InfoTip ("sim")."""
    st = m["dstarts"][0] + m["dstarts"][1]
    pts = m["dpts"][0] + m["dpts"][1]
    out = [{"label": "Points", "value": f"{signed1(pts)}".replace("-", "\u2212"), "dir": _dir(pts, 0, 1.0)},
           {"label": "Exp. starts", "value": f"{st:+.1f}".replace("-", "\u2212"), "dir": _dir(st, 1, 1.0),
            "sim": round(st, 3), "kind": "starts"}]
    if show_title:
        t = m.get("title_odds")
        out.append({"label": "Title odds" if m.get("title_label") != "playoff title odds" else "Playoff odds",
                    "value": "\u2014" if t is None else _pct(t), "dir": "flat" if t is None else _dir(t)})
    return out


STARTS_DISAGREE = ("The simulation's average goes the other way: it also counts injury chances, which "
                   "today's tags leave out.")


def _day_list(days, limit: int = 3) -> str:
    ds = [f"{d:%a} {d:%m-%d}" for d in sorted(days)]
    return ", ".join(ds[:limit]) + (f", +{len(ds) - limit} more" if len(ds) > limit else "")


def starts_tile(sim: float, exact: dict) -> dict:
    """Part B: the Starts tile from the exact fill (ranges.move_starts): the
    count, the days under it (up to 3, then "+N more"), and the InfoTip --
    infotips "advice_starts", the simulated mean, and one sentence when the two
    disagree in sign."""
    from .hub_v2 import infotips
    n = int(exact["delta"])
    days = exact["gained"] if n > 0 else exact["lost"] if n < 0 else []
    sub = _day_list(days) if days else ("same days" if not exact["gained"] and not exact["lost"]
                                        else "gains and losses cancel")
    tip = infotips.tip("advice_starts")[1] + f" Simulated: {sim:+.1f} starts.".replace("-", "\u2212")
    if (n > 0 and sim < 0) or (n < 0 and sim > 0):
        tip += " " + STARTS_DISAGREE
    return {"label": "Starts", "value": (f"{n:+d}" if n else "0").replace("-", "\u2212"),
            "dir": "up" if n > 0 else "down" if n < 0 else "flat", "sub": sub, "tip": tip, "kind": "starts"}


# =============================================================================
# AC1: the Advice card around days (claude/ADVICE_CARD_DAYS_MOCK_2026-11-25.md,
# claude/HANDOFF_AC1_ADVICE_CARD_DAYS_2026-11-26.md). Every string the card
# prints; the numbers are hub_v2.ranges.move_days' (Team > Schedule's own fill,
# the sure players) and the move's own (dwp, title odds). The renderer prints.
# =============================================================================

DAY_MARK = {"up": "+", "down": "\u2212", "full": "full", "same": "="}
DAY_HINT = "Tap a day: who plays, and what the move does that day."
DAYS_MISSING = "His days can\u2019t be counted here: he isn\u2019t in tonight\u2019s free-agent schedule."
DEPTH_TEXT = "Most of this is depth: he fills in when someone sits."
FLAT_TEXT = "The matchups are as good as decided, so it is ranked on points."
CHIPS_HINT = "Tap a week for its days."
# The depth rule (AC1 s.5, proposed; Nick to confirm the thresholds): a move is
# "mostly depth" when the schedule barely moves (|net starts| <= DEPTH_MAX_NET
# and |proj points| <= DEPTH_MAX_PTS over the strip's days) yet its verdict is
# a real gain: the win-% changes over the card's weeks sum to DEPTH_MIN_WIN or
# more (Rest of season, which has no win %: title odds DEPTH_MIN_TITLE or more).
# The gain then comes from the simulation's fill-ins (injuries, rest), which the
# strip, counting today's sure players only, cannot show.
DEPTH_MAX_NET = 1
DEPTH_MAX_PTS = 20.0
DEPTH_MIN_WIN = 0.010
DEPTH_MIN_TITLE = 0.005
DOW1 = "MTWTFSS"


def _signed(n: int) -> str:
    return (f"{n:+d}" if n else "0").replace("-", "\u2212")


def day_kind(x: dict) -> str:
    """up (a start gained), down (lost), full (10 or more of his already play and
    the move's player plays: no room), same (both play or neither does), off
    (no NBA games: neither plays)."""
    if x["delta"] > 0:
        return "up"
    if x["delta"] < 0:
        return "down"
    if x["full"]:
        return "full"
    return "off" if not x["nba"] else "same"


def day_line(x: dict) -> str:
    """The one line a tapped day opens: who plays, and what the move does."""
    head = _md(x["d"])
    if not x["nba"]:
        return f"{head} \u00b7 no NBA games."
    n = int(x["n"])
    head += f" \u00b7 {n} of yours {'plays' if n == 1 else 'play'}"
    on = set(x["ins"]) | set(x["outs"])
    ins, drops = list(x["in_names"]), list(x["drop_names"])
    shown = ins + drops
    if len(shown) == 2 and all(p in on for p in shown):
        who = "both play"
    elif len(shown) == 2 and not any(p in on for p in shown):
        who = "neither plays"
    else:                                   # the added (or activated) player first, then the dropped one
        bits, prev = [], None
        for p in shown:
            plays = p in on
            if prev is None:
                bits.append(p + (" plays" if plays else " doesn\u2019t play"))
            else:
                bits.append(p + ((" does" if plays else " doesn\u2019t") if plays != prev else
                                 (" plays" if plays else " doesn\u2019t play")))
            prev = plays
        who = ", ".join(bits)
    k = day_kind(x)
    d = int(x["delta"])
    if k == "up":
        what = f"{_signed(d)} {'start' if abs(d) == 1 else 'starts'}"
    elif k == "down":
        what = f"{_signed(d)} {'start' if abs(d) == 1 else 'starts'}"
    elif k == "full":
        what = f"no room: {n} already play, so no extra start"
    else:
        what = "the same starts"
    pts = float(x["pts"])
    if round(pts, 1) != 0:
        what += f" ({pts:+.1f} pts)".replace("-", "\u2212")
    return f"{head} \u00b7 {who}: {what}."


def games_text(gained: int, lost: int) -> str:
    """'+1 \u00b7 4 gained, 3 lost' (starts, Team > Schedule's count)."""
    if not gained and not lost:
        return "0 \u00b7 no day changes"
    return f"{_signed(gained - lost)} \u00b7 {gained} gained, {lost} lost"


def _gl(xs) -> tuple:
    return (sum(x["delta"] for x in xs if x["delta"] > 0), -sum(x["delta"] for x in xs if x["delta"] < 0))


def week_block(w: int, xs: list) -> dict:
    """One week's boxes: {"week", "label", "sub", "line", "net", "days": [{"k",
    "mark", "n", "dow", "d", "line", "col"}]} (col: the first box's weekday,
    0 = Monday, so a block lines up under M T W T F S S)."""
    g, l = _gl(xs)
    long = len(xs) > 7
    lab = f"Wk {w}"
    days = []
    for i, x in enumerate(xs):
        k = day_kind(x)
        days.append({"k": k, "mark": DAY_MARK["same" if k == "off" else k], "n": str(int(x["n"])),
                     "dow": DOW1[x["d"].weekday()], "d": str(x["d"].day), "line": day_line(x),
                     "col": x["d"].weekday() if i == 0 else None})
    return {"week": int(w), "label": lab, "sub": f"{len(xs)} days" if long else "",
            "line": f"{lab}{' (' + str(len(xs)) + ' days)' if long else ''}: {games_text(g, l)}",
            "net": g - l, "days": days}


def strip_view(by_week: dict, *, chips: bool = False, between: Optional[str] = None) -> dict:
    """The card's Games block. by_week {week: move_days' days}. chips (Rest of
    season): no strip, a chip per week with its net games, its days on tap."""
    allx = [x for w in sorted(by_week) for x in by_week[w]]
    g, l = _gl(allx)
    blocks = [week_block(w, by_week[w]) for w in sorted(by_week)]
    out = {"label": "Games", "total": games_text(g, l), "net": g - l, "between": between,
           "hint": CHIPS_HINT if chips else DAY_HINT, "weeks": [] if chips else blocks, "chips": None,
           "per_week": len(blocks) > 1 and not chips}
    if chips:
        out["chips"] = [{"week": b["week"], "label": b["label"], "value": _signed(b["net"]),
                         "dir": "up" if b["net"] > 0 else "down" if b["net"] < 0 else "flat",
                         "aria": b["line"], "block": b} for b in blocks]
    return out


def between_text(effective: date, weeks: list, net: int) -> str:
    """A far goal's line above its strip: 'Joins Mon 11-30. Weeks 7\u201310: +2 games'."""
    span = f"Week {weeks[0]}" if len(weeks) == 1 else f"Weeks {weeks[0]}\u2013{weeks[-1]}"
    what = (f"{_signed(net)} {'game' if abs(net) == 1 else 'games'}" if net else "no change in games")
    return f"Joins {_md(effective)}. {span}: {what}"


def proj_points(xs: list) -> float:
    """The Proj points tile's number: every strip day's change in the starters'
    projected points (Team > Schedule's fill: a gained day adds his projection,
    a lost day takes the dropped player's off, a day both play counts the
    difference; AC1 decision 1)."""
    return round(sum(float(x["pts"]) for x in xs), 3)


def day_tiles(pts: Optional[float], win: Optional[list], title: Optional[dict]) -> list:
    """Proj points \u00b7 Win % \u00b7 Title odds. win: [(label, change)] per week the
    strip covers (None: no Win % tile, Rest of season); a change of None is a
    week the engine does not price per week ("\u2014"). title: v2_tiles' title tile
    (None when advice.show_title_odds is off)."""
    out = []
    if pts is not None:
        out.append({"label": "Proj points", "value": signed1(pts) if printed1(pts) else "0.0",
                    "dir": "up" if round(pts) > 0 else "down" if round(pts) < 0 else "flat"})
    if win:
        out.append({"label": "Win %", "value": "", "dir": "flat",
                    "rows": [{"label": lab, "value": "\u2014" if v is None else _pct(v),
                              "dir": "flat" if v is None else _dir(v)} for lab, v in win]})
    if title is not None:
        out.append(dict(title))
    return out


def goal_win(d: dict, weeks, horizon_weeks) -> list:
    """[(label, change)] for a goal step's Win % tile, one row per goal week
    (day_tiles' `win`). S2 (AC1 decision 5): the goal's own change in each of
    its weeks against standing pat (advice_goals.entry's dwp_weeks, priced on
    the goal's own draws), so the rows add up to the step's target and a
    three-week goal's third week has its number. A week with no matchup is
    None (a dash). An entry priced before S2 carries no dwp_weeks: Balanced's
    weeks then come from the step's dwp, and any other week is None until the
    next run prices it."""
    gw = d.get("dwp_weeks")
    if gw:
        missing = [int(w) for w in weeks if str(w) not in gw]
        if missing:
            raise AdviceInputError(f"a goal step for weeks {list(weeks)} carries no change for week(s) {missing} "
                                   "(advice_goals.entry's dwp_weeks)")
        return [(f"Wk {w}", gw[str(w)]) for w in weeks]
    hw = [w for w in horizon_weeks if w is not None]
    return [(f"Wk {w}", d["dwp"][hw.index(w)] if w in hw else None) for w in weeks]


def is_depth(net: int, pts: float, win_gain: Optional[float], title_gain: Optional[float]) -> bool:
    """The depth exception (constants above)."""
    if abs(int(net)) > DEPTH_MAX_NET or abs(float(pts)) > DEPTH_MAX_PTS:
        return False
    if win_gain is not None:
        return float(win_gain) >= DEPTH_MIN_WIN
    return title_gain is not None and float(title_gain) >= DEPTH_MIN_TITLE


def join_text(horizon: dict) -> Optional[str]:
    """'Joins Mon 11-30 (chat claim)' for a chat move; None for a window move."""
    if horizon.get("kind") != "chat":
        return None
    return f"Joins {_md(date.fromisoformat(str(horizon['effective'])[:10]))} (chat claim)"


def adds_text(left: int) -> str:
    """'Uses 1 of your 2 adds left this week' (the budget week's adds left
    before this step)."""
    left = int(left)
    if left <= 0:
        raise AdviceInputError("a step with an add, and no adds left before it")
    return "Uses your last add this week" if left == 1 else f"Uses 1 of your {left} adds left this week"


def keep_text(name: str, keep: str) -> str:
    """The dropped player's keep chance, as his Players row shows it."""
    return f"{name}\u2019s keep chance: {keep}"


# Part B: below one extra start (simulated), the gain is a better player in the same slots
POINTS_FIRST_STARTS = 1.0


def v2_why(m: dict, horizon: dict) -> str:
    """One plain sentence. Part B: it LEADS WITH POINTS when most of the gain
    is a better player in the same slots (under POINTS_FIRST_STARTS expected
    extra starts); otherwise with the lineup starts it adds, by week, named as
    the view's columns name them ("in week 6"), and their points."""
    ws = horizon["weeks"]
    st = m["dstarts"]
    tot = st[0] + st[1]
    pts = (m["dpts"][0] + m["dpts"][1]) if m.get("dpts") else None
    span = [w for w in ws if w is not None]
    wtxt = f"week {span[0]}" if len(span) == 1 else f"weeks {span[0]}\u2013{span[-1]}"
    if pts is not None and pts > 0 and abs(tot) < POINTS_FIRST_STARTS:
        s = f"{signed1(pts)} points over {wtxt}, mostly a better player in the same slots."
    else:
        word = "start" if abs(round(tot, 1)) == 1.0 else "starts"
        by = ", ".join(f"{st[k]:+.1f} in week {w}" for k, w in enumerate(ws) if w is not None)
        s = f"{tot:+.1f} expected lineup {word}: {by}"
        s += f", worth {signed1(pts)} points." if pts is not None else "."
    s = s.replace("-", "\u2212")
    if m.get("flat"):
        s += " The matchups are as good as decided, so it is ranked on points."
    return s


def v2_texts(m: dict, horizon: dict, opponents: dict, *, show_title: bool) -> dict:
    return {"weeks": v2_weeks(m, horizon, opponents), "tiles": v2_tiles(m, show_title=show_title),
            "why": v2_why(m, horizon)}


def activation_dict(step, priced, *, inputs, hz, cfg, horizon: dict, opponents: dict, show_title: bool,
                    steps_after: int) -> Optional[dict]:
    """advice_latest.json's "activation" (44a), with its pricing (4c3) when
    the step was priced: "step" 0, the numbers against doing nothing, and
    "texts". steps_after: the plan's steps after it (the "needed before any
    add" sentence is its reason only then)."""
    d = step_dict(step)
    if d is None or priced is None:
        return d
    regular = phase_of(hz.weeks[0]) == "regular_season"
    no_stakes = phase_of(hz.weeks[0]) == "cup"
    t = None if no_stakes else priced.title_odds(cfg, regular)
    d.update({"step": 0, "kind": "activate", "baseline": "hold",
              "dwp": [round(x, 6) for x in priced.dwp],
              "wp_base": [None if x is None else round(x, 6) for x in priced.wp_base],
              "dpts": [round(x, 3) for x in priced.dpts], "dstarts": [round(x, 3) for x in priced.dstarts],
              "dT_horizon": round(priced.dT_horizon, 6), "dT_later": round(priced.dT_later, 6),
              "dT_rs": round(priced.dT_rs, 6), "dT_po": round(priced.dT_po, 6),
              "dpts_later": round(priced.dpts_later, 3), "flat": False,
              "title_odds": None if t is None else round(t, 6),
              "title_label": None if no_stakes else ("title odds" if regular else "playoff title odds")})
    v2 = v2_texts(d, horizon, opponents, show_title=show_title)
    if steps_after:
        v2["why"] = FIRST_TEXT
    d["texts"] = {"numbers": numbers_text(d, horizon, opponents, show_title=show_title),
                  "reason": reason_text(d, horizon), "v2": v2}
    return d


HOLD_LABEL_NOTE = "against activating now"


def hold_text(h: dict) -> str:
    """Option B in words (H54): "Keep Trey Murphy III in IL for week 6 and
    activate him at week 7's window (Mon 11-30). It blocks your moves this
    window." """
    back = list(h["back"])
    one = len(back) == 1
    tail = ("It blocks your moves this window." if h.get("blocks", True)
            else "You make no other move this window.")          # H55: a Q/D returner blocks nothing
    return (f"Keep {_and(back)} in IL for week {h['week']} and activate {'him' if one else 'them'} at "
            f"week {h['next_week']}'s window ({_md(date.fromisoformat(h['next_day']))}). " + tail)


def hold_numbers_text(vs: dict, horizon: dict, opponents: dict, *, show_title: bool) -> str:
    """"+1.1% vs Hayden next week, -0.4% vs Nick the week after, against
    activating now" (and the title odds after it when shown)."""
    bare = numbers_text(vs, horizon, opponents, show_title=False)
    full = numbers_text(vs, horizon, opponents, show_title=show_title)
    return f"{bare}, {HOLD_LABEL_NOTE}{full[len(bare):]}"


def hold_why(h: dict, horizon: dict) -> str:
    """The hold row's tap-open sentence: its numbers are against activating
    now, the starts by week, and what happens at the next window."""
    vs, ws = h["vs_activate"], horizon["weeks"]
    st = vs["dstarts"]
    tot = st[0] + st[1]
    word = "start" if abs(round(tot, 1)) == 1.0 else "starts"
    by = ", ".join(f"{st[k]:+.1f} in week {w}" for k, w in enumerate(ws) if w is not None)
    him = "him" if len(h["back"]) == 1 else "them"
    s = f"Against activating {him} now: {tot:+.1f} lineup {word} ({by}).".replace("-", "\u2212")
    nxt = f"week {h['next_week']}\u2019s window ({_md(date.fromisoformat(h['next_day']))})"
    who = "he comes" if len(h["back"]) == 1 else "they come"
    if h["next_drops"]:
        return s + f" At {nxt} {who} back and the plan drops {drops_text(h['next_drops'], h['back'])}."
    return s + f" At {nxt} {who} back, with room: nobody goes."


def _vs_activate(hp, a, cfg, hz) -> dict:
    """B minus A (both against doing nothing, the same base): exact."""
    d = {"dwp": [round(x - y, 6) for x, y in zip(hp.dwp, a.dwp)],
         "dpts": [round(x - y, 3) for x, y in zip(hp.dpts, a.dpts)],
         "dstarts": [round(x - y, 3) for x, y in zip(hp.dstarts, a.dstarts)],
         **{k: round(getattr(hp, k) - getattr(a, k), 6) for k in ("dT_horizon", "dT_later", "dT_rs", "dT_po")},
         "dpts_later": round(hp.dpts_later - a.dpts_later, 3), "flat": False}
    no_stakes = phase_of(hz.weeks[0]) == "cup"
    regular = phase_of(hz.weeks[0]) == "regular_season"
    d["title_odds"] = _cum_title(d, None, hz, cfg)
    d["title_label"] = None if no_stakes else ("title odds" if regular else "playoff title odds")
    return d


def hold_dict(il, a, *, hz, cfg, horizon: dict, opponents: dict, show_title: bool) -> Optional[dict]:
    """advice_latest.json's "hold" (H54): option B priced against doing
    nothing, "vs_activate" (B minus A), "chosen", and the texts. il: the
    plan's ILChoice; a: A's option (the plan total, else the activation)."""
    if il is None:
        return None
    if il.hold is None:
        return {"offered": False, "why_not": il.why_not}
    hp = il.hold
    regular = phase_of(hz.weeks[0]) == "regular_season"
    no_stakes = phase_of(hz.weeks[0]) == "cup"
    t = None if no_stakes else hp.title_odds(cfg, regular)
    d = {"offered": True, "kind": "hold", "baseline": "hold", "week": int(hp.step["week"]),
         "back": list(hp.step["back"]), "next_week": int(hp.next_week), "next_day": hp.next_day.isoformat(),
         "next_drops": list(hp.next_drops), "next_standins": list(hp.next_standins),
         "dwp": [round(x, 6) for x in hp.dwp],
         "wp_base": [None if x is None else round(x, 6) for x in hp.wp_base],
         "dpts": [round(x, 3) for x in hp.dpts], "dstarts": [round(x, 3) for x in hp.dstarts],
         "dT_horizon": round(hp.dT_horizon, 6), "dT_later": round(hp.dT_later, 6),
         "dT_rs": round(hp.dT_rs, 6), "dT_po": round(hp.dT_po, 6), "dpts_later": round(hp.dpts_later, 3),
         "flat": False, "title_odds": None if t is None else round(t, 6),
         "title_label": None if no_stakes else ("title odds" if regular else "playoff title odds"),
         "score": round(float(il.b_score), 6), "chosen": il.choice == "hold",
         "blocks": bool(getattr(hp, "blocks", True))}
    d["vs_activate"] = _vs_activate(hp, a, cfg, hz)
    return with_hold_texts(d, horizon, opponents, show_title=show_title)


# =============================================================================
# H55 (AB1 s.1): the fourth option -- keep him in IL, the window still open
# =============================================================================

KEEP_LABEL = "Keep in IL \u00b7 moves still open"


def il_keep_text(k: dict) -> str:
    """The fourth option in words: "Keep Trey Murphy III in IL for week 6
    (still tagged Q, so your moves stay open) and activate him at week 7's
    window (Mon 11-30)." """
    back = list(k["back"])
    one = len(back) == 1
    tags = sorted({str(t) for t in (k.get("tags") or {}).values()})
    tagged = f"still tagged {'/'.join(tags)}" if tags else "still IL-eligible"
    s = f"Keep {_and(back)} in IL for week {k['week']} ({tagged}, so your moves stay open)"
    if k.get("next_week") is not None and k.get("next_day"):
        s += (f" and activate {'him' if one else 'them'} at week {k['next_week']}'s window "
              f"({_md(date.fromisoformat(k['next_day']))})")
    return s + "."


def keep_why(k: dict, horizon: dict) -> str:
    """The keep row's tap-open sentence: its numbers are against activating
    now (the same steps either way), and what happens at the next window."""
    vs, ws = k["vs_activate"], horizon["weeks"]
    st = vs["dstarts"]
    tot = st[0] + st[1]
    word = "start" if abs(round(tot, 1)) == 1.0 else "starts"
    by = ", ".join(f"{st[j]:+.1f} in week {w}" for j, w in enumerate(ws) if w is not None)
    him = "him" if len(k["back"]) == 1 else "them"
    how = "each with its own best moves" if k.get("own_moves") else "with the same moves"
    s = f"Against activating {him} now, {how}: {tot:+.1f} lineup {word} ({by}).".replace("-", "\u2212")
    if k.get("next_week") is None:
        return s
    nxt = f"week {k['next_week']}\u2019s window ({_md(date.fromisoformat(k['next_day']))})"
    who = "he comes" if len(k["back"]) == 1 else "they come"
    if k.get("next_drops"):
        return s + f" At {nxt} {who} back and the plan drops {drops_text(k['next_drops'], k['back'])}."
    return s + f" At {nxt} {who} back, with room: nobody goes."


def keep_dict(il, a, *, hz, cfg, horizon: dict, opponents: dict, show_title: bool,
              own_moves: bool = False) -> Optional[dict]:
    """advice_latest.json's "keep" (H55): the fourth option priced against
    doing nothing (C), "vs_activate" (K minus A, the same steps), "chosen"
    and the texts; {"offered": false, "why_not"} when not offered. own_moves
    (AP1): its steps are the held start's own, not the activation's."""
    if il is None:
        return None
    kp = getattr(il, "keep", None)
    if kp is None:
        return {"offered": False, "why_not": getattr(il, "keep_why_not", "")}
    regular = phase_of(hz.weeks[0]) == "regular_season"
    no_stakes = phase_of(hz.weeks[0]) == "cup"
    t = None if no_stakes else kp.title_odds(cfg, regular)
    d = {"offered": True, "kind": "keep", "baseline": "hold", "week": int(kp.step["week"]),
         "back": list(kp.step["back"]), "tags": dict(kp.tags), "steps": [mo.describe() for mo in kp.steps],
         "next_week": kp.next_week, "next_day": None if kp.next_day is None else kp.next_day.isoformat(),
         "next_drops": list(kp.next_drops), "next_standins": list(kp.next_standins),
         "dwp": [round(x, 6) for x in kp.dwp],
         "wp_base": [None if x is None else round(x, 6) for x in kp.wp_base],
         "dpts": [round(x, 3) for x in kp.dpts], "dstarts": [round(x, 3) for x in kp.dstarts],
         "dT_horizon": round(kp.dT_horizon, 6), "dT_later": round(kp.dT_later, 6),
         "dT_rs": round(kp.dT_rs, 6), "dT_po": round(kp.dT_po, 6), "dpts_later": round(kp.dpts_later, 3),
         "flat": False, "title_odds": None if t is None else round(t, 6),
         "title_label": None if no_stakes else ("title odds" if regular else "playoff title odds"),
         "score": round(float(il.k_score), 6), "chosen": il.choice == "keep",
         **({"own_moves": True} if own_moves else {})}
    d["vs_activate"] = _vs_activate(kp, a, cfg, hz)
    vs = d["vs_activate"]
    d["text"] = il_keep_text(d)
    d["texts"] = {"label": KEEP_LABEL,
                  "numbers": hold_numbers_text(vs, horizon, opponents, show_title=show_title),
                  "own_numbers": numbers_text(d, horizon, opponents, show_title=show_title),
                  "reason": "Against activating now: " + reason_text(vs, horizon),
                  "v2": {"weeks": v2_weeks(vs, horizon, opponents), "tiles": v2_tiles(vs, show_title=show_title),
                         "why": keep_why(d, horizon), "sub": KEEP_LABEL}}
    return d


# =============================================================================
# H55 (AB1 s.2): early activation, its own priced step
# =============================================================================

EARLY_NOTE = "against keeping him in IL to the next window"


def early_text(x: dict) -> str:
    """'Activate Paolo Banchero now (no add), dropping Pascal Siakam.'"""
    s = f"Activate {x['player']} now (no add)"
    if x.get("drops"):
        s += f", dropping {drops_text(x['drops'], x.get('il_drops') or ())}"
    return s + "."


def early_dict(ep, *, hz, cfg, horizon: dict, opponents: dict, show_title: bool) -> dict:
    """advice_latest.json's "early" item (H55): a mid-week returner the plan
    keeps in IL at this window, activated now instead, priced against the
    plan as it stands (he waits): its numbers, score, recommended (above
    hold_bar) and the texts."""
    regular = phase_of(hz.weeks[0]) == "regular_season"
    no_stakes = phase_of(hz.weeks[0]) == "cup"
    t = None if no_stakes else ep.title_odds(cfg, regular)
    d = {"kind": "early", "baseline": "plan", "player": ep.player, "week": int(ep.week),
         "return_date": ep.return_date, "drops": list(ep.drops), "standins": list(ep.standins),
         "dwp": [round(x, 6) for x in ep.dwp], "wp_base": [None if x is None else round(x, 6) for x in ep.wp_base],
         "dpts": [round(x, 3) for x in ep.dpts], "dstarts": [round(x, 3) for x in ep.dstarts],
         "dT_horizon": round(ep.dT_horizon, 6), "dT_later": round(ep.dT_later, 6),
         "dT_rs": round(ep.dT_rs, 6), "dT_po": round(ep.dT_po, 6), "dpts_later": round(ep.dpts_later, 3),
         "flat": False, "title_odds": None if t is None else round(t, 6),
         "title_label": None if no_stakes else ("title odds" if regular else "playoff title odds"),
         "score": round(float(ep.score), 6), "recommended": bool(ep.recommended),
         **({"il_drops": list(ep.il_drops)} if getattr(ep, "il_drops", ()) else {})}      # AF1
    bare = numbers_text(d, horizon, opponents, show_title=False)
    full = numbers_text(d, horizon, opponents, show_title=show_title)
    d["text"] = early_text(d)
    d["texts"] = {"numbers": f"{bare}, {EARLY_NOTE}{full[len(bare):]}", "reason": reason_text(d, horizon),
                  "v2": v2_texts(d, horizon, opponents, show_title=show_title)}
    return d


SWAP_NOTE = "against the plan as it stands"


def il_swap_text(x: dict) -> str:
    """GD1 s.4: "Swap Franz Wagner and Jalen Johnson in your IL slots: Wagner onto the active roster, Johnson
    into IL (no add, no drop)." """
    a, p = x["activate"], x["place"]
    return (f"Swap {a} and {p} in your IL slots: {a.split(' ')[-1]} onto the active roster, {p.split(' ')[-1]} "
            "into IL (no add, no drop).")


def il_swap_why(x: dict) -> str:
    """Its reason in a line: who is back when, and what an early return does in each place."""
    a, p = x["activate"].split(" ")[-1], x["place"].split(" ")[-1]
    return (f"{p} is due back later ({_day(x['place_back'])}) than {a} ({_day(x['activate_back'])}), so {a} can "
            "play an early return.")


def il_swap_dict(sp, *, hz, cfg, horizon: dict, opponents: dict, show_title: bool) -> dict:
    """advice_latest.json's "il_swap" (GD1 s.4): the swap (advice_v2.il_swap_offer), whether the roster plan
    took it, its numbers against the plan as it stands when it did (advice_v2.price_il_swap: H55's scale), the
    real players the plan as it stands drops at the next window and the swap doesn't, recommended, and the
    texts. The engine has no early returns: its price is the plan's later windows only (the reason says
    the rest)."""
    o = sp.offer
    d = {"kind": "il_swap", "baseline": "plan", "week": int(o["week"]), "activate": o["activate"],
         "place": o["place"], "activate_back": o["activate_back"], "place_back": o["place_back"],
         "taken": bool(sp.taken), "why_not": sp.why or None, "recommended": bool(sp.recommended)}
    d["text"] = il_swap_text(d)
    d["why"] = il_swap_why(d)
    if not sp.taken:
        return d
    regular = phase_of(hz.weeks[0]) == "regular_season"
    no_stakes = phase_of(hz.weeks[0]) == "cup"
    t = None if no_stakes else sp.title_odds(cfg, regular)
    d.update({"dwp": [round(x, 6) for x in sp.dwp], "wp_base": [None if x is None else round(x, 6) for x in sp.wp_base],
              "dpts": [round(x, 3) for x in sp.dpts], "dstarts": [round(x, 3) for x in sp.dstarts],
              "dT_horizon": round(sp.dT_horizon, 6), "dT_later": round(sp.dT_later, 6), "dT_rs": round(sp.dT_rs, 6),
              "dT_po": round(sp.dT_po, 6), "dpts_later": round(sp.dpts_later, 3), "flat": False,
              "title_odds": None if t is None else round(t, 6),
              "title_label": None if no_stakes else ("title odds" if regular else "playoff title odds"),
              "score": round(float(sp.score), 6), "drops_base": list(sp.drops_base)})
    bare = numbers_text(d, horizon, opponents, show_title=False)
    full = numbers_text(d, horizon, opponents, show_title=show_title)
    d["texts"] = {"numbers": f"{bare}, {SWAP_NOTE}{full[len(bare):]}"}
    return d


def with_hold_texts(d: dict, horizon: dict, opponents: dict, *, show_title: bool) -> dict:
    """The hold's "text" and "texts" from its numbers (and vs_activate)."""
    vs = d["vs_activate"]
    d["text"] = hold_text(d)
    d["texts"] = {"numbers": hold_numbers_text(vs, horizon, opponents, show_title=show_title),
                  "own_numbers": numbers_text(d, horizon, opponents, show_title=show_title),
                  "reason": "Against activating now: " + reason_text(vs, horizon),
                  "v2": {"weeks": v2_weeks(vs, horizon, opponents), "tiles": v2_tiles(vs, show_title=show_title),
                         "why": hold_why(d, horizon), "sub": f"activate at week {d['next_week']}\u2019s window"}}
    return d


def il_choice_dict(il, against: str) -> Optional[dict]:
    """advice_latest.json's "il_choice" (H54)."""
    if il is None:
        return None
    k = getattr(il, "k_score", None)
    return {"choice": il.choice, "offered": il.hold is not None, "why_not": il.why_not, "against": against,
            "activate_score": round(float(il.a_score), 6),
            "hold_score": None if il.b_score is None else round(float(il.b_score), 6),
            "margin": None if il.margin is None else round(float(il.margin), 6), "bar": il.bar,
            # H55: the fourth option
            "keep_offered": getattr(il, "keep", None) is not None, "keep_why_not": getattr(il, "keep_why_not", ""),
            "keep_score": None if k is None else round(float(k), 6),
            "keep_margin": None if k is None else round(float(k) - float(il.a_score), 6)}


def step_dict(step) -> Optional[dict]:
    """advice_latest.json's "activation" for one manager, or None."""
    if not step:
        return None
    if step.get("standins"):
        # the advised window is the plan's first: no stand-in exists before it
        raise AdviceInputError(f"the activation step drops a plan stand-in {step['standins']}: the advised "
                               "window must be the plan's first")
    from .advice_v2 import step_il_drops, step_places
    place = list(step_places(step))                       # 12-31: the key only on a swap
    il_drops = list(step_il_drops(step))                  # AF1: the key only when a returner is dropped
    return {"week": int(step["week"]), "back": list(step["back"]), "drops": list(step["drops"]),
            **({"il_drops": il_drops} if il_drops else {}), **({"place": place} if place else {}),
            "returns": dict(step["returns"]), "text": step_text(step)}


def cause_text(mode: str, cause: Optional[str]) -> str:
    if mode == "nightly":
        return "the nightly run"
    if mode == "pretip":
        return "Monday's pre-tip run"
    c = str(cause or "").strip()
    for pre in ("Monday move: ", "Monday moves: "):
        if c.startswith(pre):
            c = c[len(pre):]
    return c or mode


def _clock(dt: datetime) -> str:
    h = dt.strftime("%I").lstrip("0") or "12"
    return f"{h}:{dt.strftime('%M')} {dt.strftime('%p')}"


def latest_payload(*, run_id: str, mode: str, cause: Optional[str], now: datetime, inputs, hz, meta: dict,
                   advice: dict, weighting: str, settings, seconds: dict, errors: Optional[dict] = None) -> dict:
    """advice_latest.json. errors (AF1): {manager: exception} from advise_all; a
    manager whose entry cannot be made is added to it. Each gets failed_entry,
    and "failed" / "failed_traceback" name them. None: any failure raises."""
    from . import injured_drop
    cfg = inputs.drop_config or injured_drop.from_rules()
    horizon = {"kind": hz.kind, "label": hz.label(), "weeks": list(hz.weeks),
               "effective": hz.effective.isoformat(), "budget_week": hz.budget_week,
               "closes": hz.closes.isoformat(timespec="minutes")}
    show = show_title_odds()
    mans = {}

    def one(m, a) -> dict:
        st = inputs.managers[m]
        opps = {str(w): st.opponents.get(w) for w in hz.weeks if w is not None}
        pl = a.plan
        steps = list(getattr(pl, "out_steps", pl.steps)) if pl is not None else []     # AP1: K's own steps when it won
        a_steps = list(pl.steps) if pl is not None else []
        act_p = getattr(pl, "activation", None) if pl is not None else None
        if act_p is not None and act_p.step != a.step:
            raise AdviceInputError(f"{m}: the priced activation {act_p.step} is not the advised step {a.step}")
        act = activation_dict(a.step, act_p, inputs=inputs, hz=hz, cfg=cfg, horizon=horizon, opponents=opps,
                              show_title=show, steps_after=len(steps))
        rule = (getattr(inputs, "team_status", None) or {}).get(m)          # V5: what it was priced under
        e = {"adds_left": st.adds_left, "opponents": opps, "also_wanted_by": list(a.also_wanted_by),
             "team_status": status_dict(rule),
             "activation": act,
             "move": None, "backup": None, "note": a.rec.note, "bar": a.rec.bar if a.rec.bar != float("inf") else None,
             "plan": [], "plan_total": None, "plan_stop": None}
        held = bool(pl is not None and getattr(pl, "held", False))
        if pl is not None and steps and not held and steps[0].priced is not a.top:
            raise AdviceInputError(f"{m}: the plan's first step is not the top move")
        if held and (a.top is not None or a.backup is not None):
            raise AdviceInputError(f"{m}: the plan keeps him in IL, yet advice has a move this window")
        # 4c3: the steps' running sums start from the priced activation (the total includes it)
        cum = _cumulate(None, act) if act is not None and "dwp" in act else None
        il_keep = getattr(pl, "il", None) if pl is not None else None
        for k, ps in enumerate(steps, 1):
            d = _move_dict(ps.priced, ps.score, inputs, hz, cfg)
            d["step"] = k
            d["also_wanted_by"] = list(av_also_wanted(advice, m, ps.priced.move.add))
            cum = _cumulate(cum, d)
            d["cumulative"] = {**cum, "title_odds": _cum_title(cum, inputs, hz, cfg)}
            d["text"] = {"move": move_text(d), "step": step_move_text(d, k, len(steps)),
                         "numbers": numbers_text(d, horizon, opps, show_title=show),
                         "reason": reason_text(d, horizon), "followup": followup_text(d, horizon),
                         "v2": v2_texts(d, horizon, opps, show_title=show)}
            e["plan"].append(d)
        if e["plan"]:
            e["move"] = e["plan"][0]
            e["plan_stop"] = {"code": pl.stop, "text": STOP_TEXT.get(pl.stop, pl.stop)}
            t = _total_dict(pl.total if pl.total is not None else il_keep.keep, inputs, hz, cfg)
            t["includes_activation"] = act is not None and "dwp" in act
            t["text"] = plan_text(t, horizon, opps, show_title=show)
            rows = len(steps) + (1 if t["includes_activation"] else 0)
            title = None
            if show and t["title_label"] is not None:
                title = f"{t['title_label']} {_pct(t['title_odds'] or 0.0)}"
            # the new hub's plan line (4c3): its own key, beside the string "text" every reader uses
            t["v2"] = {"weeks": v2_weeks(t, horizon, opps), "label": PLAN_LABELS.get(rows, f"All {rows}") if rows >= 2 else "",
                       "rows": rows, "title": title}
            e["plan_total"] = t
        il = getattr(pl, "il", None) if pl is not None else None
        if il is not None:                                  # H54: option B and the choice
            if act is None or "dwp" not in act:
                raise AdviceInputError(f"{m}: option B is priced, but the activation is not")
            a_obj = pl.total if a_steps else pl.activation
            e["hold"] = hold_dict(il, a_obj, hz=hz, cfg=cfg, horizon=horizon, opponents=opps, show_title=show)
            e["keep"] = keep_dict(il, a_obj, hz=hz, cfg=cfg, horizon=horizon, opponents=opps, show_title=show,
                                  own_moves=getattr(pl, "held_inputs", None) is not None)
            e["il_choice"] = il_choice_dict(il, "plan_total" if a_steps else "activation")
        else:
            e["hold"], e["il_choice"], e["keep"] = None, None, None
        if il is not None and il.choice == "keep":
            # H55: the plan keeps him in IL and still makes its steps: the plan's line is K's own
            # (K against doing nothing, the steps included); A's total kept beside it
            e["activate_total"] = e["plan_total"] if pl.total is not None else None
            if steps:
                t = _total_dict(il.keep, inputs, hz, cfg)
                t["includes_activation"], t["includes_keep"] = False, True
                t["text"] = plan_text(t, horizon, opps, show_title=show)
                title = None
                if show and t["title_label"] is not None:
                    title = f"{t['title_label']} {_pct(t['title_odds'] or 0.0)}"
                rows = len(steps) + 1
                t["v2"] = {"weeks": v2_weeks(t, horizon, opps), "label": PLAN_LABELS.get(rows, f"All {rows}"),
                           "rows": rows, "title": title}
                e["plan_total"] = t
        # H55: each mid-week returner the plan keeps in IL, activated now instead
        e["early"] = [early_dict(x, hz=hz, cfg=cfg, horizon=horizon, opponents=opps, show_title=show)
                      for x in (getattr(pl, "early", ()) if pl is not None else ())]
        # GD1 s.4: the IL swap (an earlier returner onto the active roster, a later one into his slot)
        sw = getattr(pl, "il_swap", None) if pl is not None else None
        if sw is not None:
            e["il_swap"] = il_swap_dict(sw, hz=hz, cfg=cfg, horizon=horizon, opponents=opps, show_title=show)
        if held:
            # the plan is the hold: no move this window; A's steps and total kept beside it
            e["activate_plan"], e["activate_total"] = e["plan"], e["plan_total"]
            e["plan"], e["move"], e["plan_total"] = [], None, None
            e["plan_stop"] = {"code": "hold", "text": "keeps him in IL this window, so no other move"}
        if a.backup is not None:
            d = _move_dict(a.backup, a.backup_score, inputs, hz, cfg)
            d["text"] = {"move": move_text(d), "numbers": numbers_text(d, horizon, opps, show_title=show),
                         "reason": reason_text(d, horizon), "followup": followup_text(d, horizon),
                         "v2": v2_texts(d, horizon, opps, show_title=show)}
            e["backup"] = d
        no_adds = no_adds_text(hz.budget_week, _world_first_day(inputs))      # MN1: from the calendar
        if held:
            e["empty"] = ("No adds left this week (week {}'s budget)".format(hz.budget_week)
                          if st.adds_left <= 0 else "Keeping him in IL blocks every move this window")
            e["v2_empty"] = no_adds if st.adds_left <= 0 else ""
        elif a.top is None:
            e["empty"] = ("No adds left this week (week {}'s budget)".format(hz.budget_week)
                          if st.adds_left <= 0 else
                          "No move clears the last add's bar" if a.rec.note.startswith("nothing clears")
                          else "No move beats standing pat")
            e["v2_empty"] = no_adds if st.adds_left <= 0 else EMPTY_V2[
                "bar" if a.rec.note.startswith("nothing clears") else "pat"]
        return e
    for m, a in sorted(advice.items()):
        try:
            mans[m] = one(m, a)
        except Exception as ex:                  # noqa: BLE001 -- AF1: his entry alone, when the caller records it
            if errors is None:
                raise
            errors[m] = ex
    if errors:
        if not mans:
            raise errors[sorted(errors)[0]]      # nobody's entry could be made: the step's failure
        for m in errors:
            mans[m] = failed_entry(inputs, hz, m, errors[m])
        mans = {m: mans[m] for m in sorted(mans)}
    return {"schema": SCHEMA, "run_id": run_id, "mode": mode, "cause": cause,
            "cause_text": cause_text(mode, cause), "as_of": now.isoformat(timespec="seconds"),
            "updated_text": f"Updated {_clock(now)} after {cause_text(mode, cause)}.",
            "league_day": now.date().isoformat(), "horizon": horizon, "weighting": weighting,
            "settings": dict(settings.__dict__), "inputs": meta, "seconds": seconds,
            "show_title_odds": show, "managers": mans, "error": None,
            **({"failed": {m: err_text(errors[m]) for m in sorted(errors)},
                "failed_traceback": {m: traceback.format_exception(type(errors[m]), errors[m],
                                                                   errors[m].__traceback__)[-6:]
                                     for m in sorted(errors)}} if errors else {})}


# AF1: a manager whose advice failed this run (the hub's line for him; Market > Advice adds that the
# last pick is not shown: hub_v2/advice_page.FAILED_TEXT)
MANAGER_FAILED = "Advice could not be updated."


def err_text(e) -> str:
    return f"{type(e).__name__}: {e}"


def failed_entry(inputs, hz, m: str, e) -> dict:
    """AF1: the entry of a manager whose advice failed: every key a reader of
    "managers" reads, with no move, and "error"."""
    st = inputs.managers[m]
    return {"error": err_text(e), "adds_left": st.adds_left,
            "opponents": {str(w): st.opponents.get(w) for w in hz.weeks if w is not None},
            "also_wanted_by": [], "team_status": status_dict((getattr(inputs, "team_status", None) or {}).get(m)),
            "activation": None, "move": None, "backup": None, "note": MANAGER_FAILED, "bar": None,
            "plan": [], "plan_total": None, "plan_stop": None, "hold": None, "il_choice": None, "keep": None,
            "early": [], "empty": MANAGER_FAILED, "v2_empty": MANAGER_FAILED}


def _world_first_day(inputs):
    """week_first_day for no_adds_text from the run's world (None off the schedule)."""
    world = getattr(inputs, "world", None)
    weeks = getattr(world, "_weeks", None) or {}

    def f(w):
        if int(w) not in weeks:
            return None
        ds = list(world.dates(int(w)))
        return ds[0] if ds else None
    return f


def status_dict(rule) -> dict:
    """V5: the team status his Advice was priced under: {"status", "label", "weighting", "protection",
    "priced_for"}; Balanced (or not set) is {"status": "balanced", ..., "priced_for": None}."""
    from . import team_status as tsm
    if rule is None:
        return {"status": "balanced", "label": tsm.LABEL["balanced"], "weighting": None, "protection": "plan",
                "priced_for": None}
    return {"status": rule.status, "label": tsm.LABEL[rule.status], "weighting": rule.weighting.name,
            "protection": rule.protection, "priced_for": tsm.priced_for(rule.status)}


def failure_payload(*, run_id: str, mode: str, cause: Optional[str], now: datetime, error: str,
                    seconds: dict, meta: dict = None) -> dict:
    return {"schema": SCHEMA, "run_id": run_id, "mode": mode, "cause": cause,
            "cause_text": cause_text(mode, cause), "as_of": now.isoformat(timespec="seconds"),
            "updated_text": f"Advice could not be updated at {_clock(now)} ({cause_text(mode, cause)}).",
            "league_day": now.date().isoformat(), "horizon": None, "weighting": None, "settings": None,
            "inputs": meta or {}, "seconds": seconds, "managers": {}, "error": error}


def no_window_payload(*, run_id, mode, cause, now, meta, seconds) -> dict:
    p = failure_payload(run_id=run_id, mode=mode, cause=cause, now=now, error=None, seconds=seconds, meta=meta)
    p["updated_text"] = f"Updated {_clock(now)} after {cause_text(mode, cause)}."
    p["season_over"] = "No window is left this season: no pickup joins a roster again."
    return p


def _cumulate(cum: Optional[dict], d: dict) -> dict:
    """The steps so far, summed (H53): two-week lists element by element."""
    keys2 = ("dwp", "dpts", "dstarts")
    keys1 = ("dT_horizon", "dT_later", "dT_rs", "dT_po", "dpts_later")
    if cum is None:
        return {**{k: list(d[k]) for k in keys2}, **{k: d[k] for k in keys1}}
    return {**{k: [round(a + b, 6) for a, b in zip(cum[k], d[k])] for k in keys2},
            **{k: round(cum[k] + d[k], 6) for k in keys1}}


def _cum_title(cum: dict, inputs, hz, cfg) -> Optional[float]:
    if phase_of(hz.weeks[0]) == "cup":
        return None
    regular = phase_of(hz.weeks[0]) == "regular_season"
    w = cfg.rs_weight if regular else cfg.playoff_weight
    return round((cum["dT_rs"] if regular else cum["dT_po"]) / w, 6) if w else None


def _total_dict(t, inputs, hz, cfg) -> dict:
    """The plan priced directly against no move (advice_v2.PlanTotal)."""
    regular = phase_of(hz.weeks[0]) == "regular_season"
    no_stakes = phase_of(hz.weeks[0]) == "cup"
    to = None if no_stakes else t.title_odds(cfg, regular)
    return {"dwp": [round(x, 6) for x in t.dwp], "wp_base": [None if x is None else round(x, 6) for x in t.wp_base],
            "dpts": [round(x, 3) for x in t.dpts], "dstarts": [round(x, 3) for x in t.dstarts],
            "dT_horizon": round(t.dT_horizon, 6), "dT_later": round(t.dT_later, 6),
            "dT_rs": round(t.dT_rs, 6), "dT_po": round(t.dT_po, 6), "dpts_later": round(t.dpts_later, 3),
            "title_odds": None if to is None else round(to, 6),
            "title_label": None if no_stakes else ("title odds" if regular else "playoff title odds")}


def advised_adds(payload: dict) -> dict:
    """E1 (12-23): {manager: PlayerIndex {player: [where, ...]}} -- everyone each manager's shown advice adds:
    Balanced's plan and options, and every shown goal's (the picker's "public") plan, options and packages, by
    the goal's chip. A goal waiting to be priced, or that failed, adds nobody. The closest move under a "no
    move" line is not advice."""
    from .data_loader import PlayerIndex
    out = {m: PlayerIndex() for m in payload.get("managers") or {}}

    def add(m, d, where):
        n = (d or {}).get("add")
        if n and where not in out.setdefault(m, PlayerIndex()).setdefault(n, []):
            out[m][n].append(where)

    def entry(m, e, where):
        for d in list(e.get("plan") or []) + list(e.get("options") or []):
            add(m, d, where)
        for pks in ((e.get("packages") or {}).get("by_k") or {}).values():
            for d in [d for pk in pks for d in pk["moves"]]:
                add(m, d, where)
    g = payload.get("goals") or {}
    chip = {x["key"]: x.get("chip") or x["key"] for x in g.get("goals") or [] if x.get("public")}
    for m, e in (payload.get("managers") or {}).items():
        entry(m, e, "Balanced")
    for m, e in (g.get("balanced") or {}).items():
        entry(m, e, "Balanced")
    for m, es in (g.get("managers") or {}).items():
        for k, e in es.items():
            if k in chip:
                entry(m, e, chip[k])
    return out


def also_advised(payload: dict, manager: str, add: str, adds: dict = None) -> list:
    """E1: [(other manager, [where, ...])] whose shown advice adds `add` (advised_adds). THE ONE LIST: the
    Advice page's line, the GM's pricing."""
    adds = advised_adds(payload) if adds is None else adds
    return [(o, list(ix[add])) for o, ix in sorted(adds.items()) if o != manager and add in ix]


def mark_also_wanted(payload: dict) -> None:
    """E1: every shown move's "also_wanted_by" from the whole payload (also_advised), once Balanced and the goals
    are both in it. Before 12-23 it was the other managers' Balanced plans alone, and "nobody else's advice adds
    him" was said of players two other teams were being told to add."""
    adds = advised_adds(payload)

    def mark(m, d):
        if (d or {}).get("add"):
            d["also_wanted_by"] = [o for o, _w in also_advised(payload, m, d["add"], adds)]

    def entry(m, e):
        for d in list(e.get("plan") or []) + list(e.get("activate_plan") or []) + list(e.get("options") or []) \
                + [e.get("closest")]:
            mark(m, d)
        for pks in ((e.get("packages") or {}).get("by_k") or {}).values():
            for d in [d for pk in pks for d in pk["moves"]]:
                mark(m, d)
    g = payload.get("goals") or {}
    for m, e in (payload.get("managers") or {}).items():
        entry(m, e)
        if e.get("move"):
            mark(m, e["move"])
            e["also_wanted_by"] = list(e["move"]["also_wanted_by"])
    for m, e in (g.get("balanced") or {}).items():
        entry(m, e)
    for m, es in (g.get("managers") or {}).items():
        for e in es.values():
            entry(m, e)


def av_also_wanted(advice: dict, manager: str, add: str) -> tuple:
    from .advice_v2 import also_wanted
    return also_wanted(advice, manager, add)


def _hist_move(d: Optional[dict]) -> Optional[dict]:
    if d is None:
        return None
    keep = ("kind", "add", "drop", "to_il", "followup_drop", "score", "flat", "dwp", "wp_base", "dpts",
            "dstarts", "dT_horizon", "dT_later", "dT_rs", "dT_po", "dpts_later", "title_odds")
    # DS1: "lbar" (the engine's stake scale; _move_dict's) when the move has it. Rows written
    # before DS1 have none: the re-check falls back on title_odds and says so per row.
    return {**{k: d[k] for k in keep}, "followup_standin": bool(d.get("followup_standin")),
            **({"lbar": d["lbar"]} if "lbar" in d else {})}


def _hist_activation(a: Optional[dict]) -> Optional[dict]:
    """The activation as the history row keeps it: the step (44a) and, when
    priced (4c3), its numbers (V4 scores step 0) -- not the display texts."""
    if not a:
        return a
    return {k: v for k, v in a.items() if k != "texts"}


def _hist_hold(e: dict) -> dict:
    """The history row's H54 keys: only when the latest file has them."""
    if "il_choice" not in e:
        return {}
    h = e.get("hold")
    out = {"hold": None if h is None else {k: v for k, v in h.items() if k not in ("texts", "text")},
           "il_choice": e["il_choice"]}
    if "keep" in e:                                       # H55: the fourth option
        k = e.get("keep")
        out["keep"] = None if k is None else {x: v for x, v in k.items() if x not in ("texts", "text")}
    if "activate_plan" in e:
        out["activate_plan"] = [{**_hist_move(d), "step": d["step"], "also_wanted_by": d["also_wanted_by"]}
                                for d in e["activate_plan"]]
        t = e.get("activate_total")
        out["activate_total"] = None if not t else {k: t[k] for k in (
            "dwp", "wp_base", "dpts", "dstarts", "dT_horizon", "dT_later", "dT_rs", "dT_po", "dpts_later",
            "title_odds", "includes_activation")}
    return out


def history_row(payload: dict, *, published: bool) -> dict:
    """One row per run (V4's scorecard): enough to score later -- the move,
    its predicted gains, the horizon, the as-of, the opponents."""
    return {"schema": SCHEMA, "run_id": payload["run_id"], "mode": payload["mode"],
            "cause": payload["cause"], "as_of": payload["as_of"], "league_day": payload["league_day"],
            "published": bool(published), "horizon": payload["horizon"],
            "anchor": (payload.get("inputs") or {}).get("anchor"),
            "managers": {m: {"adds_left": e["adds_left"], "opponents": e["opponents"],
                             "also_wanted_by": e["also_wanted_by"], "note": e["note"],
                             "activation": _hist_activation(e.get("activation")),
                             "top": _hist_move(e["move"]), "backup": _hist_move(e["backup"]),
                             # AF1: his advice failed this run (the scorecard then reads his next run)
                             **({"error": e["error"]} if e.get("error") else {}),
                             # H53: the plan, each step's own predicted gains (V4 scores step 2+)
                             "plan": [{**_hist_move(d), "step": d["step"], "also_wanted_by": d["also_wanted_by"]}
                                      for d in e.get("plan") or []],
                             "plan_total": None if not e.get("plan_total") else
                             {**{k: e["plan_total"][k] for k in ("dwp", "wp_base", "dpts", "dstarts", "dT_horizon",
                                                                "dT_later", "dT_rs", "dT_po", "dpts_later",
                                                                "title_odds")},
                              # 4c3: measured against doing nothing when there is a priced activation
                              "includes_activation": bool(e["plan_total"].get("includes_activation"))},
                             "plan_stop": (e.get("plan_stop") or {}).get("code"),
                             # H54: option B's numbers (V4 scores it) and the choice; A's plan when B won
                             **_hist_hold(e),
                             # H55: early activation's numbers (V4 can score it)
                             **({"early": [{k: v for k, v in x.items() if k not in ("texts", "text")}
                                           for x in e["early"]]} if e.get("early") else {})}
                         for m, e in payload["managers"].items()},
            # AR1: each chip's options (Balanced and every goal priced), for a later replay of how
            # the runners-up did: the move, the goal's number, the grid weeks' changes
            "options": _hist_options(payload.get("goals")),
            "error": payload["error"]}


def _hist_options(goals: Optional[dict]) -> Optional[dict]:
    """{manager: {chip key: [option]}} from the goals block (AR1), or None."""
    if not goals or goals.get("error"):
        return None
    keep = ("rank", "kind", "add", "drop", "to_il", "followup_drop", "target", "target_pts", "noise", "dwp",
            "title_odds", "dwp_grid", "dpts_grid", "back_week", "standin_week")    # S7: points by week too
    out = {}
    for m, by in (goals.get("managers") or {}).items():
        row = {}
        b = (goals.get("balanced") or {}).get(m) or {}
        if b.get("options"):
            row["balanced"] = [{k: d.get(k) for k in keep if k in d} for d in b["options"]]
        for key, e in by.items():
            if e.get("options") and "pending" not in e:
                row[key] = [{k: d.get(k) for k in keep if k in d} for d in e["options"]]
        out[m] = row
    return out


def write(base_path, payload: dict, row: dict) -> None:
    """THE ONE WRITER of output/advice_latest.json and output/advice_history.jsonl."""
    from .data_loader import atomic_write_json
    from .jsonl_log import append_rows
    base = Path(base_path)
    atomic_write_json(base / LATEST_FILE, payload, indent=1)
    append_rows(base / HISTORY_FILE, [row])


def read_latest(base_path=".") -> dict:
    p = Path(base_path) / LATEST_FILE
    if not p.is_file():
        raise AdviceInputError(f"{LATEST_FILE.as_posix()} is missing: the advice step has not run yet "
                               "(python scripts\\state.py pull, or the next nightly run)")
    blob = json.loads(p.read_text(encoding="utf-8"))
    if blob.get("schema") != SCHEMA:
        raise AdviceInputError(f"{LATEST_FILE.as_posix()} has schema {blob.get('schema')!r}, not {SCHEMA}")
    for k in ("run_id", "as_of", "managers", "error", "updated_text"):
        if k not in blob:
            raise AdviceInputError(f"{LATEST_FILE.as_posix()} has no {k!r}")
    return blob


def read_history(base_path=".") -> list:
    from .jsonl_log import read_rows
    return read_rows(Path(base_path) / HISTORY_FILE, HISTORY_FILE.as_posix())


# =============================================================================
# Advice goals (claude/HANDOFF_ADVICE_GOALS_2026-11-24.md Part C; modules/advice_goals)
# =============================================================================

GOALS_SAME = "Same move as Balanced."
GOALS_NOISE = "No move beats standing pat for this goal by more than the noise. Balanced’s advice stands."
GOALS_HOLD = "Keeping him in IL blocks every move this window, whatever the goal."
GOALS_HIDDEN = "No matchup in this goal’s weeks."
GOALS_PENDING = "Priced in the next nightly run (12:01 AM)."
GOALS_CAVEAT = "This far out, it rests mostly on schedule, health and OVR."


# MN1 (Nick, 12-10: "if a guy is out of moves, he doesnt get moves advised to him at all"):
# no adds left in the move's budget week -> no add/drop advice on any chip; this line instead,
# its next window from the calendar (never guessed). IL decisions still show (they use no add).
def no_adds_text(budget_week: int, week_first_day) -> str:
    """'No adds left this week · your next adds come with Mon 12-14’s window'.
    week_first_day(w) -> week w's first day, or None when the schedule has no
    week w (then: no window is left this season)."""
    nxt = week_first_day(int(budget_week) + 1)
    if nxt is None:
        return "No adds left this week · no window is left this season"
    return f"No adds left this week · your next adds come with {_md(nxt)}’s window"


def first_day_of(wk) -> "callable":
    """week_first_day for no_adds_text from {week: [days]} (or a World's dates)."""
    def f(w):
        ds = (wk.get(int(w)) if isinstance(wk, dict) else None)
        return ds[0] if ds else None
    return f


BRACKET_RACE_TEXT = {"semifinal": "your chance to win your semifinal series",
                     "playoff_title": "your chance to win the Playoff Championship",
                     "cup": "your chance to win the Cup"}


def _is_bracket(goal) -> bool:
    from .advice_goals import is_bracket
    return is_bracket(goal)


def bracket_intro(goal, wk: dict, first: int) -> str:
    """AB1: the line above a postseason goal's cards. MN1: always the moves
    made now. 'Playing for the Semifinals (weeks 16-18): the move you can make
    now that most raises your chance to win your semifinal series.'"""
    span = _weeks_text(goal.weeks)
    race = BRACKET_RACE_TEXT[goal.target]
    return f"Playing for the {goal.chip} ({span}): the move you can make now that most raises {race}."


def goals_on(cfg: dict = None) -> bool:
    """config advice.goals.on (required, true or false)."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    g = ((cfg or {}).get("advice") or {}).get("goals")
    if not isinstance(g, dict) or not isinstance(g.get("on"), bool):
        raise AdviceInputError("config advice.goals.on is missing or not true/false")
    return g["on"]


def _weeks_text(weeks) -> str:
    ws = list(weeks)
    return f"week {ws[0]}" if len(ws) == 1 else f"weeks {ws[0]}–{ws[-1]}"


def goal_intro(goal, as_of_text: Optional[str]) -> str:
    """The line above the cards for a goal (an engine string); None for
    Balanced (the Advice view's own intro)."""
    if goal.target == "balanced":
        return None
    import re as _re
    long = ""
    if goal.long_weeks:                                   # ranges' own sub says how long (week 7: 14 days)
        one = _re.search(r"\((\d+) days\)", goal.sub)
        many = _re.findall(r"wk (\d+) is (\d+) days", goal.sub)
        long = (f" ({one.group(1)} days)" if one and len(goal.weeks) == 1
                else "".join(f" (week {w} is {n} days)" for w, n in many))
    if goal.target == "wins" and goal.near and len(goal.weeks) == 1:
        s = (f"Playing for week {goal.weeks[0]} only{long}: the move that most raises your chance to win it. "
             "Its cost is shown against Balanced’s advice.")
    elif goal.target == "wins" and goal.near:
        s = (f"Playing for {_weeks_text(goal.weeks)}{long}: the moves that most raise the matchups you expect "
             "to win. Their cost is shown against Balanced’s advice.")
    elif goal.target == "wins":
        s = (f"Playing for week {goal.weeks[0]}{long}: the move that most raises your chance to win it, against "
             "its scheduled opponent. A pickup now stays on your roster until then.")
    elif goal.target == "rs_title":
        s = ("Playing for the League Championship alone: the move that most raises your title odds, "
             "whatever it costs the next few weeks.")
    else:
        s = f"Playing for the {goal.chip}."
    if not goal.near and as_of_text:
        s += f" {as_of_text}"
    return s


def goal_cost_lines(e: dict, goal) -> list:
    """'What it costs', against Balanced's advice: [{"label", "value", "dir", "strip"}] (engine strings)."""
    c = e.get("cost")
    if not c:
        return []
    out = []
    first_goal = min(int(w) for w in goal.weeks)
    between = [w for w in c["weeks"] if not w["in_goal"] and w["dwp"] is not None]
    inside = [w for w in c["weeks"] if w["in_goal"] and w["dwp"] is not None]
    if goal.near:
        for w in c["weeks"]:
            if w["dwp"] is None:
                continue
            lab = f"Week {w['week']} win chance" + (" (14 days)" if w["days"] > 7 else "")
            out.append({"label": lab, "value": _pct(w["dwp"]) + (" more" if w["in_goal"] and w["dwp"] > 0 else ""),
                        "dir": "up" if w["dwp"] > 0 else "down" if w["dwp"] < 0 else "flat", "strip": None})
    else:
        if between:
            lo = min(w["dwp"] for w in between)
            hi = max(w["dwp"] for w in between)
            ws = [w["week"] for w in between]
            val = (_pct(lo) + " a week") if lo == hi else f"{_pct(hi)} to {_pct(lo)} a week"
            out.append({"label": f"Weeks {ws[0]}–{ws[-1]}" if len(ws) > 1 else f"Week {ws[0]}",
                        "value": val, "dir": "down" if hi <= 0 else "up" if lo >= 0 else "flat",
                        "strip": [{"week": w["week"], "value": _pct(w["dwp"]),
                                   "sub": "14 days" if w["days"] > 7 else "",
                                   "dir": "up" if w["dwp"] > 0 else "down" if w["dwp"] < 0 else "flat"}
                                  for w in between]})
    if c.get("title_odds") is not None:
        out.append({"label": "Title odds", "value": _pct(c["title_odds"]),
                    "dir": "up" if c["title_odds"] > 0 else "down" if c["title_odds"] < 0 else "flat", "strip": None})
    out.append({"label": "Adds", "value": f"{c['adds']} (Balanced uses {c['adds_balanced']})", "dir": "flat",
                "strip": None})
    if c.get("holds_weeks"):
        out.append({"label": "Roster spot", "value": f"held until week {first_goal}", "dir": "flat", "strip": None})
    return out


def _goal_span(weeks) -> str:
    ws = [int(w) for w in weeks]
    return f"week {ws[0]}" if len(ws) == 1 else f"weeks {ws[0]}\u2013{ws[-1]}"


def _goal_starts(goal, d: dict, hz_d: dict) -> Optional[list]:
    """[(week, the step's expected starts change)] for every goal week: the
    step's own horizon weeks (hz_d), else (MN1) the goal week's own simulated
    starts (dstarts_weeks: advice_goals.option_dict, the same draws as its
    win chance); None when a goal week has neither."""
    hw = list(hz_d["weeks"])
    gw = d.get("dstarts_weeks") or {}
    out = []
    for w in goal.weeks:
        if int(w) in hw:
            out.append((int(w), float(d["dstarts"][hw.index(int(w))])))
        elif gw.get(str(int(w))) is not None:
            out.append((int(w), float(gw[str(int(w))])))
        else:
            return None
    return out


def goal_why(goal, d: dict, hz_d: dict) -> str:
    """AB1 s.3 (ADVICE_GOALS_DECISIONS_2026-11-25, "Small follow-up"): a goal
    step's one sentence, about THE GOAL'S OWN WEEKS only (Balanced's sentence
    spoke of the move's horizon -- "+29 points over weeks 10-11" on a week-10
    goal). A wins goal: its weeks' starts (when simulated) and its points
    (target_pts, the goal weeks'); a far one adds that the pickup stays until
    then. Rest of season: the points over the rest of the season."""
    pts = d.get("target_pts")
    if goal.target == "rs_title":
        if pts is None:
            raise AdviceInputError(f"the {goal.key} goal's step has no target_pts")
        return f"{signed1(pts)} points over the rest of the season.".replace("-", "\u2212")
    if goal.target not in ("wins",) + tuple(_bracket_targets()):
        raise AdviceInputError(f"no sentence for a goal of target {goal.target!r}")
    if pts is None:
        raise AdviceInputError(f"the {goal.key} goal's step has no target_pts")
    span = _goal_span(goal.weeks)
    st = _goal_starts(goal, d, hz_d)
    if st is not None and abs(sum(x for _w, x in st)) >= POINTS_FIRST_STARTS:
        tot = sum(x for _w, x in st)
        word = "start" if abs(round(tot, 1)) == 1.0 else "starts"
        by = ", ".join(f"{x:+.1f} in week {w}" for w, x in st)
        s = (f"{tot:+.1f} expected lineup {word}: {by}" if len(st) > 1
             else f"{tot:+.1f} expected lineup {word} in {span}") + f", worth {signed1(pts)} points."
    else:
        s = f"{signed1(pts)} points in {span}."
    s = s.replace("-", "\u2212")
    if not goal.near and goal.target == "wins":
        s += " Against the scheduled opponent; he stays on your roster until then." if len(goal.weeks) == 1 else \
            " Against the scheduled opponents."
    return s


def goal_reason(goal, d: dict, hz_d: dict) -> str:
    """The engine's reason line for a goal step, its own weeks only (AB1 s.3)."""
    pts = d.get("target_pts")
    if pts is None:
        raise AdviceInputError(f"the {goal.key} goal's step has no target_pts")
    if goal.target == "rs_title":
        return f"{signed1(pts)} pts over the rest of the season".replace("-", "\u2212")
    st = _goal_starts(goal, d, hz_d)
    parts = []
    if st is not None:
        tot = sum(x for _w, x in st)
        word = "start" if abs(round(tot, 1)) == 1.0 else "starts"
        parts.append(f"{tot:+.1f} {word} ({', '.join(f'week {w} {x:+.1f}' for w, x in st)})")
    parts.append(f"{signed1(pts)} pts in {_goal_span(goal.weeks)}")
    return "; ".join(parts).replace("-", "\u2212")


def goal_weeks_v2(goal, d: dict) -> list:
    """A wins goal step's win-chance columns, its own weeks only
    ([{"label": "Wk 10", "value", "dir"}], from dwp_weeks); [] otherwise."""
    if goal.target != "wins":
        return []
    dw = d.get("dwp_weeks") or {}
    out = []
    for w in goal.weeks:
        v = dw.get(str(int(w)))
        out.append({"label": f"Wk {int(w)}", "value": "\u2014" if v is None else _pct(v),
                    "dir": "flat" if v is None else _dir(v)})
    return out


def _bracket_targets() -> tuple:
    from .advice_goals import BRACKET_TARGETS
    return tuple(BRACKET_TARGETS.values())


def goal_texts(e: dict, goal, no_adds: Optional[str] = None) -> dict:
    """Every string a goal's card shows (Part D: engine strings only). no_adds:
    the out-of-adds line (no_adds_text; MN1), else EMPTY_V2's."""
    vs = e.get("vs_balanced")
    line = {"same": GOALS_SAME, "noise": GOALS_NOISE, "hold": GOALS_HOLD, "hidden": GOALS_HIDDEN,
            "no_adds": no_adds or EMPTY_V2["adds"]}.get(vs)
    head = None
    if vs == "different" and e.get("plan"):
        w = e["plan"][0].get("weeks") or {}
        if goal.target == "wins" and len(goal.weeks) == 1:
            head = {"label": f"Wk {goal.weeks[0]}", "value": _pct(e["plan"][0]["target"] or 0.0)}
        elif goal.target == "wins":
            head = {"label": f"Wks {goal.weeks[0]}–{goal.weeks[-1]}",
                    "value": f"{(e['plan'][0]['target'] or 0.0):+.2f} wins".replace("-", "−")}
        elif goal.target == "rs_title":
            head = {"label": "Title odds", "value": _pct(e["plan"][0]["target"] or 0.0)}
        elif _is_bracket(goal):                           # AB1
            head = {"label": goal.chip, "value": _pct(e["plan"][0]["target"] or 0.0)}
    return {"line": line, "head": head, "costs": goal_cost_lines(e, goal) if vs == "different" else [],
            "caveat": GOALS_CAVEAT if (vs == "different" and not goal.near) else None}


def player_marks(names, inputs) -> dict:
    """AP1 (BUG_HUNT_NOTES 12-21 item 16): {player: what his price rests on today}: his tag, his injury
    entry (out weeks, return date) and whose he is ("fa", "claimed" or the manager). A carried option whose
    mark changed no longer stands."""
    owner = {n: m for m, st in inputs.managers.items() for n in st.all_names()}
    pool = set(inputs.pool)
    out = {}
    for n in sorted({x for x in names if x}):
        try:
            p = inputs.projection(n)
        except KeyError:
            p = None
        out[n] = [str(inputs.status(n)), sorted(int(w) for w in (getattr(p, "out_weeks", None) or [])),
                  None if p is None or p.return_date is None else str(p.return_date),
                  owner.get(n) or ("claimed" if n in inputs.reserved else "fa" if n in pool else "gone")]
    return out


def _named(d: dict) -> list:
    """Every player an option (or a package) names."""
    parts = d["moves"] if d.get("moves") is not None else [d]
    return [x for p in parts for x in (p.get("add"), p.get("drop"), p.get("to_il"), p.get("followup_drop")) if x] \
        + list(d.get("held") or []) + list((d.get("next") or {}).get("drops") or [])


def entry_marks(e: dict, inputs) -> dict:
    """player_marks of every player a goal's entry names."""
    ds = list(e.get("options") or []) + list(e.get("plan") or []) + ([e["closest"]] if e.get("closest") else [])
    return player_marks([n for d in ds for n in _named(d)], inputs)


def drop_stale_options(e: dict, m: str, inputs) -> Optional[dict]:
    """AP1: a far goal carried from the last nightly, without the options that no longer stand: an add who is
    rostered or claimed, a drop who is gone, or any named player whose tag or entry changed since it was priced
    (entry_marks against today's). None (the goal is pending) when its first option is one of them -- the
    ranking's top is gone -- or when it was priced before the marks were kept."""
    if any(k in e for k in ("error", "pending", "not_priced")):
        return e
    was = e.get("marks")
    if was is None:
        return None
    now = player_marks(list(was), inputs)
    ok = lambda d: all(now.get(n) == was.get(n) for n in _named(d))                       # noqa: E731
    opts = e.get("options") or []
    if (opts and not ok(opts[0])) or not all(ok(d) for d in e.get("plan") or []):
        return None
    if e.get("closest") and not ok(e["closest"]):
        return None
    kept = [d for d in opts if ok(d)]
    if len(kept) == len(opts):
        return e
    return {**e, "options": [dict(d, rank=i) for i, d in enumerate(kept, 1)],
            "dropped_options": len(opts) - len(kept)}


def _carried_stale(e: dict, adds_left: int) -> bool:
    """A far goal carried forward from the last nightly is stale when the
    manager's adds left (in the move's budget week) are not what it was priced
    on -- a chat claim since then used one (Nick's NAW claim, 11-29: Rest of
    season still planned an add he no longer had, and the hub refused to
    publish). Stale -> pending until the next nightly. An entry priced before
    adds_left_priced was recorded is stale only when its plan needs more adds
    than are left. Entries without a plan (error, pending, not_priced) are
    never stale here."""
    if any(k in e for k in ("error", "pending", "not_priced")):
        return False
    pa = e.get("adds_left_priced")
    if pa is not None:
        return int(pa) != int(adds_left)
    return sum(1 for d in e.get("plan") or [] if d.get("add")) > int(adds_left)


def grid_goals(goal) -> bool:
    """AR1 s.1b: whether a goal's steps and options are priced in the grid's
    three weeks. Every goal the hub can show."""
    return True


def goals_payload(base_path, now: datetime, *, mode: str, inputs, hz, advice: dict, settings, data=None,
                  failed=(), reprice_goals: bool = False) -> dict:
    """advice_latest.json's "goals" (Part C.1): the picker's goals, and per manager
    each goal's plan, vs_balanced, target gain / SE / bar, cost and texts.
    MN1 (Nick, 12-10): every goal ranks the moves made NOW (this horizon, this
    week's adds); the grid's weeks start at the horizon's first week (the
    first week a move made now can change). REFRESH (C.2): the near goals in
    every run that prices advice; the far goals (Wk N+1 and later, Rest of
    season, the rounds) only in the nightly run -- any other run carries the
    last nightly's far goals forward unchanged (with their as_of) when the
    move's first week is the same and the manager's adds left are what they
    were priced on, else marks them pending. One goal failing for one manager
    is recorded on that entry; anything failing here raises to run_step, which
    records it (ADVICE GOALS FAILED) and publishes Balanced as ever (C.7).
    reprice_goals (AP1): price the far goals too, as the nightly does (a window
    day's refresh). With real plans on, a carried goal loses the options that no
    longer stand (drop_stale_options).
    GG1: "do_nothing" ({"nothing", "only", "errors", "seconds"}: modules/do_nothing.py) is what the grid, Win % by
    week, Proj points and the starts read; every other key is as it was.
    failed (AF1): the managers whose Balanced failed this run: no goals for
    them ({}), and Balanced's entry says so; the run names them already."""
    from . import advice_goals as ag
    from .data_loader import MANAGERS, load_all_data
    cfg = inputs.drop_config
    first = int(hz.weeks[0])
    wk = {int(w): list(inputs.world.dates(w)) for w in inputs.world._weeks}
    # AB1: the Semifinals, Finals and Cup goals while their first week is one of the grid's weeks
    goals = [x for x in (ag.in_reach(g, first) for g in ag.goals_for(first, wk)) if x is not None]
    rules = ag.NoiseRules.from_config()
    public_far = ag.far_public()
    nightly_run = mode == "nightly" or bool(reprice_goals)
    real = av_real_on(inputs)
    as_of = now.isoformat(timespec="seconds")
    priced = [g for g in goals if g.key != "balanced" and (g.near or nightly_run)]
    data = data or load_all_data(Path(base_path), current_week=None)
    grid = ag.grid_weeks(first, wk)                       # MN1: from the first week a move made now changes
    weeks = sorted({int(w) for g in priced for w in g.weeks} | {int(w) for w in inputs.weeks()}
                   | set(range(first, max([first] + [int(w) for g in priced for w in g.weeks]) + 1))
                   | set(grid))
    opp, ties = opponents_for(data, weeks, list(MANAGERS))
    show = show_title_odds()
    md = lambda p: _move_dict(p, 0.0, inputs, hz, cfg)
    n_opt = options_n()
    pk_rules = ag.PackageRules.from_config()              # AR4: "adds to use"
    failed = set(failed)
    if failed:
        # price_all goes over every manager: a failed one's goals are tried without a Balanced plan
        # (each failure is recorded on its goal there) and left out below
        from types import SimpleNamespace
        advice = {**{m: a for m, a in advice.items() if m not in failed},
                  **{m: SimpleNamespace(plan=None, rec=None) for m in failed}}
    res = ag.price_all(inputs, advice, priced, settings, opp, ties, rules, md, max_steps=plan_steps_max(),
                       grid=grid, options_n=n_opt, grid_goals=grid_goals, packages=pk_rules)
    # AR1: Balanced's options and its steps' grid weeks (the same pricing as the goals')
    bal = {}
    for m in sorted(inputs.managers):
        if m in failed:
            bal[m] = {"error": MANAGER_FAILED, "options": [], "steps": [], "closest": None}
            continue
        tv = {w: float(ties.get((m, w), 0.5)) for w in opp[m]}
        try:
            bal[m] = (ag.balanced_options if real else ag.balanced_entry)(
                inputs, m, advice[m], grid, n_opt, settings, dict(opp[m]), tv, md)
        except Exception as ex:                    # noqa: BLE001 -- soft, like every goal
            bal[m] = {"error": f"{type(ex).__name__}: {ex}", "options": [], "steps": [], "closest": None}
        bp = ((res.get(m) or {}).get("balanced") or {}).get("packages")
        if bp is not None:
            bal[m]["packages"] = bp                     # AR4: Balanced's packages (price_all's last pass)
    # GD1 (12-21): standing pat's roster plan on the grid's weeks, per manager -- the base every option's
    # "plan_grid" diff is against (advice_goals.base_grid_plan), so the hub's grid applies the same
    # returns and activation drops the win % prices. Its signature marks every entry priced on it: a
    # goal carried from an earlier run on another base is drawn the old way (never against this base)
    plan_grid, plan_sig = {}, {}
    for m in sorted(inputs.managers):
        if m in failed:
            continue
        try:
            plan_grid[m] = {str(w): v for w, v in ag.base_grid_plan(inputs, m, grid).items()}
            plan_sig[m] = plan_grid_sig(plan_grid[m])
        except Exception as ex:                    # noqa: BLE001 -- soft: the hub then draws the old way
            plan_grid[m] = {"error": f"{type(ex).__name__}: {ex}"}
    for m, b in bal.items():
        if m in plan_sig and not b.get("error"):
            b["plan_base"] = plan_sig[m]
    prev = None
    if not nightly_run:
        try:
            prev = (read_latest(base_path).get("goals") or None)
        except AdviceInputError:
            prev = None
        if prev and (prev.get("error") or prev.get("first_week") != first):
            prev = None
    as_of_text = f"As of {_clock(now)}."
    horizon = {"kind": hz.kind, "label": hz.label(), "weeks": list(hz.weeks), "effective": hz.effective.isoformat(),
               "budget_week": hz.budget_week, "closes": hz.closes.isoformat(timespec="minutes")}
    no_adds = no_adds_text(hz.budget_week, first_day_of(wk))
    mans = {}
    for m in sorted(inputs.managers):
        mans[m] = {}
        for g in goals:
            if g.key == "balanced" or m in failed:
                continue
            if g in priced:
                e = dict(res[m][g.key])
                e["as_of"], e["refresh"] = as_of, ("move" if g.near else "nightly")
                if m in plan_sig:
                    e["plan_base"] = plan_sig[m]             # GD1: its options' plan_grid diffs are against it
                e["adds_left_priced"] = int(inputs.managers[m].adds_left)
                if real and not g.near:
                    e["marks"] = entry_marks(e, inputs)      # AP1: what a later run checks before carrying it
            elif prev and (prev.get("managers") or {}).get(m, {}).get(g.key) and \
                    "claim" not in prev["managers"][m][g.key]:
                # (MN1: an entry priced as an AG3a chat claim is not a move made now: not carried)
                e = dict(prev["managers"][m][g.key])        # carried forward: the last nightly's
                if _carried_stale(e, int(inputs.managers[m].adds_left)):
                    e = {"key": g.key, "pending": GOALS_PENDING, "refresh": "nightly"}
                elif real:
                    e = drop_stale_options(e, m, inputs) or {"key": g.key, "pending": GOALS_PENDING,
                                                             "refresh": "nightly"}
            else:
                e = {"key": g.key, "pending": GOALS_PENDING, "refresh": "nightly"}
            if "error" not in e and "pending" not in e and "not_priced" not in e:
                if g.key == "ros" and e.get("target") not in (None, g.target):
                    g = _dc_replace(g, target=e["target"])   # 12-31: his own yardstick (advice_goals.yardstick)
                opps_h = {str(w): opp[m].get(w) for w in hz.weeks if w is not None}
                for d in e.get("plan") or []:
                    if "text" not in d:                  # (a carried-forward entry has its texts)
                        # AB1 s.3: the reason and the sentence speak of the goal's own weeks
                        v2 = v2_texts(d, horizon, opps_h, show_title=show)
                        v2["why"] = goal_why(g, d, horizon)
                        if g.target == "wins":
                            v2["weeks"] = goal_weeks_v2(g, d)
                        d["text"] = {"move": move_text(d), "reason": goal_reason(g, d, horizon), "v2": v2}
                e["texts"] = goal_texts(e, g, no_adds=no_adds)
                if not g.near:
                    e["texts"]["as_of"] = ("As of " + _clock(datetime.fromisoformat(e["as_of"])) + "."
                                           if e.get("as_of") else None)
                    e["opponent"] = opp[m].get(int(g.weeks[0])) if g.target == "wins" and len(g.weeks) == 1 else None
            mans[m][g.key] = e
    # AR1: every option's "also wanted by" (another team's Balanced plan adds him), as a step's;
    # AR4: each package move's the same (another team's Balanced plan adds him: its greedy steps)
    for m in mans:
        for e in list(mans[m].values()) + [bal.get(m) or {}]:
            for d in (e.get("options") or []) + ([e["closest"]] if e.get("closest") else []):
                if "also_wanted_by" not in d and d.get("add"):
                    d["also_wanted_by"] = list(av_also_wanted(advice, m, d["add"]))
            for ps in ((e.get("packages") or {}).get("by_k") or {}).values():
                for pk in ps:
                    for d in pk["moves"]:
                        if "also_wanted_by" not in d:
                            d["also_wanted_by"] = list(av_also_wanted(advice, m, d["add"]))
    # GG1 (12-30): the grid's two rosters and their numbers -- do nothing per manager, and only this move (with every
    # returner's choices) for each option a public chip lists, a carried far goal's included (its moves still stand; do
    # nothing is today's). Beside the realistic plan's keys, which the ranking, the title odds and the history keep
    from . import do_nothing as dn
    t_only = time.perf_counter()
    shown = {g.key for g in goals if ag.public(g)}         # a chip the hub hides draws no grid
    only = dn.advice_pass(inputs, {m: [e for k, e in mans[m].items() if k in shown] + [bal.get(m) or {}]
                                   for m in mans if m not in failed}, grid, settings, opp, ties)
    only["seconds"] = round(time.perf_counter() - t_only, 2)
    picker = [{"key": g.key, "chip": g.chip, "sub": g.sub, "weeks": list(g.weeks), "near": g.near,
               "refresh": g.refresh, "target": g.target, "long_weeks": list(g.long_weeks),
               "public": ag.public(g), "in_grid": g.in_grid,
               "packages": pk_rules.wants(g, first),       # AR4: the chip's "adds to use" selector
               "intro": (bracket_intro(g, wk, first) + f" {as_of_text}" if ag.is_bracket(g) else
                         goal_intro(g, None if g.near else as_of_text))}
              for g in goals]
    return {"as_of": as_of, "mode": mode, "first_week": first, "error": None, "far_public": public_far,
            "ros_public": ag.ros_public(), "postseason_public": ag.postseason_public(),
            "goals": picker, "managers": mans, "carried": bool(prev),
            "grid_weeks": list(grid), "options_n": n_opt, "balanced": bal, "no_adds": no_adds,
            "packages_on": bool(pk_rules.on), "add_budget": int(_add_budget()),
            **({"real_plans": True} if real else {}),
            "plan_grid": plan_grid, "plan_grid_sig": plan_sig, "do_nothing": only}


def plan_grid_sig(rosters: dict) -> str:
    """GD1: a short signature of a manager's base plan on the grid (goals
    "plan_grid"): an entry whose "plan_base" differs was priced on another
    base, and its options' diffs must not be drawn against this one."""
    import hashlib
    return hashlib.sha256(json.dumps(rosters, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def _add_budget() -> int:
    """The league's adds per fantasy week (move_ledger.roster_shape's: config
    weekly_add_budget): the "adds to use" selector's buttons, 1 .. this."""
    from .move_ledger import roster_shape
    return int(roster_shape()[2])


def goals_block(goals: Optional[dict], seconds: Optional[float]) -> dict:
    """The run row's "goals" (C.7): the error, the time, and each failed goal."""
    if goals is None:
        return {"error": None, "seconds": seconds, "off": True}
    failed = [f"{m} {k}: {e['error']}" for m, by in (goals.get("managers") or {}).items()
              for k, e in by.items() if e.get("error")]
    # AR4: a chip's packages failing (soft: its single moves still show)
    pk = [(m, k, e.get("packages") or {}) for m, by in (goals.get("managers") or {}).items() for k, e in by.items()]
    pk += [(m, "balanced", b.get("packages") or {}) for m, b in (goals.get("balanced") or {}).items()]
    failed += [f"{m} {k} packages: {p['error']}" for m, k, p in pk if p.get("error")]
    verdicts = {m: {k: e.get("vs_balanced") or ("pending" if e.get("pending") else "failed" if e.get("error")
                                                else "not_priced") for k, e in by.items()}
                for m, by in (goals.get("managers") or {}).items()}
    pk_s = round(sum(float(p.get("seconds") or 0.0) for _m, _k, p in pk), 2)
    dn_ = goals.get("do_nothing") or {}
    failed += [f"do-nothing grid: {x}" for x in dn_.get("errors") or []]       # GG1: soft, that move keeps its old grid
    return {"error": goals.get("error"), "seconds": seconds, "failed": failed, "verdicts": verdicts,
            "packages_seconds": pk_s, **({"do_nothing_seconds": dn_["seconds"]} if "seconds" in dn_ else {})}


def goals_lines(block: dict) -> list:
    if block.get("off"):
        return []
    if block.get("error"):
        return [f"ADVICE GOALS FAILED: {block['error'].splitlines()[0]}"]
    if block.get("failed"):
        return [f"ADVICE GOALS FAILED: {len(block['failed'])} goal(s): " + "; ".join(x.splitlines()[0][:160]
                                                                               for x in block["failed"][:4])]
    return []


# =============================================================================
# the run's step
# =============================================================================

def is_published(mode: str, now: datetime, hz, week_first_day: Optional[date]) -> bool:
    """Monday's 12:01 run: the nightly run on a window day (decision 4)."""
    return (mode == "nightly" and hz is not None and hz.kind == "monday"
            and week_first_day is not None and now.date() == week_first_day)


def summary_lines(payload: dict) -> list:
    """One line per manager: his top move (the run summary)."""
    if payload.get("error"):
        return [f"ADVICE FAILED: {payload['error'].splitlines()[0]}"]
    if payload.get("season_over"):
        return [f"ADVICE: {payload['season_over']}"]
    hz = payload["horizon"]
    out = []
    for m, e in payload["managers"].items():
        st = e.get("activation")
        if (e.get("il_choice") or {}).get("choice") == "hold":       # H54: the plan keeps him in IL
            st = e["hold"]
        sn = ((st or {}).get("texts") or {}).get("numbers")           # 4c3: the step, priced
        head = f"ADVICE {m} ({hz['label']}): " + (f"Step: {st['text']}" + (f" ({sn})" if sn else "")
                                                  + " Then: " if st else "")
        if e.get("error"):                       # AF1: his alone
            out.append(f"ADVICE FAILED for {m}: {e['error'].splitlines()[0]}")
            continue
        if e["move"] is None:
            out.append(head + f"{e.get('empty', 'no move')}")
            continue
        plan = e.get("plan") or [e["move"]]
        if len(plan) == 1:
            mv = e["move"]
            line = head + f"{mv['text']['move']} -- {mv['text']['numbers']}"
            if e["also_wanted_by"]:
                line += f" [also wanted by {', '.join(e['also_wanted_by'])}]"
        else:
            bits = []
            for d in plan:
                b = f"{d['step']}) {d['text']['move']}"
                if d.get("also_wanted_by"):
                    b += f" [also wanted by {', '.join(d['also_wanted_by'])}]"
                bits.append(b)
            line = head + " ".join(bits) + f" -- {e['plan_total']['text']}"
        out.append(line)
    return out


def av_real_on(inputs) -> bool:
    from . import advice_v2 as av
    return av.real_on(inputs)


def run_step(base_path, now: datetime, *, run_id: str, mode: str, cause: Optional[str], data=None,
             settings=None, echo=print, reprice_goals: bool = False) -> dict:
    """Build, advise, write. Returns {"block": the run record's "advice"
    block, "detail": the step's line, "lines": the run summary's lines}. Any
    error is recorded (both outputs, the block) and the run goes on. AF1: one
    manager's error is his entry's alone ("failed"), and the others publish.
    reprice_goals (AP1): price every goal again, the far ones included, in a run
    that isn't the nightly (goals_payload); False: they are carried."""
    from . import advice_v2 as av
    settings = settings or av.Settings()
    t0 = time.perf_counter()
    seconds = {}
    meta = {}
    published = False
    try:
        inp, hz, meta = build(base_path, now, data=data)
        seconds["inputs"] = round(time.perf_counter() - t0, 2)
        if inp is None:
            payload = no_window_payload(run_id=run_id, mode=mode, cause=cause, now=now, meta=meta,
                                        seconds=seconds)
        else:
            t1 = time.perf_counter()
            timings = {}
            errors = {}                                    # AF1: {manager: his failure}
            advice = av.advise_all(inp, settings, av.RECOMMENDED, max_steps=plan_steps_max(),
                                   timings=timings, errors=errors)
            seconds["engine"] = round(time.perf_counter() - t1, 2)
            # Nick, 11-18 (H53): each step's pricing seconds per manager, in the run log
            seconds["steps"] = {m: v["steps"] for m, v in timings.items()}
            seconds["plan_totals"] = {m: v["total"] for m, v in timings.items()}
            # 4c3: the activation step's own pricing (one more per manager with a returner)
            seconds["activation"] = {m: v.get("activation") for m, v in timings.items()
                                     if v.get("activation") is not None}
            # H54: option B's own pricing (one more per manager with a returner, when offered)
            seconds["hold"] = {m: v.get("hold") for m, v in timings.items() if v.get("hold") is not None}
            # H55: early activation's pricing (one per mid-week returner the plan keeps)
            seconds["early"] = {m: v.get("early") for m, v in timings.items() if v.get("early") is not None}
            payload = latest_payload(run_id=run_id, mode=mode, cause=cause, now=now, inputs=inp, hz=hz,
                                     meta=meta, advice=advice, weighting=av.RECOMMENDED.name,
                                     settings=settings, seconds=seconds, errors=errors)
            published = is_published(mode, now, hz, date.fromisoformat(meta["week_first_day"]))
            # Advice goals (Part C.7): SOFT. Balanced above is final; a failure here is recorded
            # ("ADVICE GOALS FAILED") and never changes it, the outputs or the run's outcome.
            t2 = time.perf_counter()
            goals = None
            try:
                if goals_on():
                    goals = goals_payload(base_path, now, mode=mode, inputs=inp, hz=hz, advice=advice,
                                          settings=settings, data=data, **({"failed": sorted(errors)} if errors
                                                                           else {}),
                                          **({"reprice_goals": True} if reprice_goals else {}))
            except Exception as ge:              # noqa: BLE001 -- soft: Balanced publishes as ever
                goals = {"as_of": now.isoformat(timespec="seconds"), "mode": mode, "error":
                         f"{type(ge).__name__}: {ge}", "goals": [], "managers": {}}
            seconds["goals"] = round(time.perf_counter() - t2, 2)
            if goals is not None:
                payload["goals"] = goals
                if not goals.get("error"):
                    mark_also_wanted(payload)    # E1: every goal and option, not only Balanced's plans
    except Exception as e:                       # noqa: BLE001 -- recorded loudly, never stops the run
        err = f"{type(e).__name__}: {e}"
        seconds["failed_after"] = round(time.perf_counter() - t0, 2)
        payload = failure_payload(run_id=run_id, mode=mode, cause=cause, now=now, error=err,
                                  seconds=seconds, meta=meta)
        payload["traceback"] = traceback.format_exc().splitlines()[-12:]
    seconds["total"] = round(time.perf_counter() - t0, 2)
    payload["seconds"] = seconds
    payload["published"] = published
    write(base_path, payload, history_row(payload, published=published))
    lines = summary_lines(payload)
    gb = goals_block(payload.get("goals"), seconds.get("goals")) if "goals" in seconds else None
    if gb is not None:
        lines = list(lines) + goals_lines(gb)
    block = {"error": payload["error"], "published": published, "seconds": seconds,
             "horizon": (payload.get("horizon") or {}).get("label"),
             "top": {m: (e["move"] or {}).get("describe") for m, e in payload["managers"].items()}}
    if payload.get("failed"):                              # AF1: named in the run's block, never only on his page
        block["failed"] = dict(payload["failed"])
    if gb is not None:
        block["goals"] = gb
    if payload["error"]:
        detail = f"FAILED (recorded; the run goes on): {payload['error']}"
    elif payload.get("season_over"):
        detail = payload["season_over"]
    else:
        act_s = seconds.get("activation") or {}
        hold_s = seconds.get("hold") or {}
        per = "; ".join(f"{m} " + (f"act {act_s[m]:g}+" if m in act_s else "")
                        + (f"hold {hold_s[m]:g}+" if m in hold_s else "")
                        + "+".join(f"{x:g}" for x in v if x is not None)
                        for m, v in (seconds.get("steps") or {}).items() if any(v) or m in act_s)
        detail = (f"{payload['horizon']['label']}, weeks {payload['horizon']['weeks']}, "
                  f"{seconds.get('total')} s" + (f" (each step's pricing, s: {per})" if per else "") + ": "
                  + "; ".join(f"{m} " + (f"FAILED (recorded; the others publish): {e['error']}" if e.get("error")
                                         else str((e["move"] or {}).get("describe") or e.get("empty")))
                              for m, e in payload["managers"].items()))
    return {"block": block, "detail": detail, "lines": lines, "payload": payload}


# =============================================================================
# the hub's view (strings only: the page computes nothing)
# =============================================================================

def _move_players(m: dict, fields) -> list:
    """The players a move's text names, in field order (hub_cards, task 40)."""
    return [m[f] for f in fields if m.get(f)]


def hub_view(latest: dict, power_rows: list) -> dict:
    """One card per manager in power-rankings order: the heading (Monday move /
    chat move), the move and its follow-up, the numbers, the reason, "also
    wanted by", the backup, or "No move beats standing pat"; under it the
    update line. A failed run's view says so and shows no pick."""
    cards = []
    hz = latest.get("horizon") or {}
    for r in power_rows:
        m = r["manager"]
        card = {"manager": m, "team": r["team"], "heading": hz.get("label") or "", "step": "", "move": "",
                "followup": "",
                "numbers": "", "reason": "", "also": "", "backup": "", "empty": "",
                "steps": [], "plan": "",   # H53: steps 2+ ({move, followup, numbers, reason, also, players})
                "players": {}}         # task 40: the players each text names (hub_cards makes them tappable)
        if latest.get("error"):
            card["empty"] = "Advice could not be updated."
        elif latest.get("season_over"):
            card["empty"] = latest["season_over"]
        else:
            e = latest["managers"].get(m)
            if e is None:
                raise AdviceInputError(f"{LATEST_FILE.as_posix()} has no advice for {m}")
            st = e.get("activation")
            if (e.get("il_choice") or {}).get("choice") in ("hold", "keep"):
                st = e[e["il_choice"]["choice"]]   # H54 / H55: keep him in IL this week, priced against activating
                card["step"] = st["text"]
                card["step_numbers"] = st["texts"]["numbers"]
                card["players"]["step"] = list(st["back"])
            elif st:
                card["step"] = st["text"]
                if (st.get("texts") or {}).get("numbers"):
                    # 4c3: the activation's "+x% vs Opp" line, only when priced (an older file: no key)
                    card["step_numbers"] = st["texts"]["numbers"]
                card["players"]["step"] = list(dict.fromkeys(list(st["back"]) + list(st["drops"])
                                                               + list(st.get("place") or [])))
            if e["move"] is None:
                card["empty"] = e.get("empty") or "No move beats standing pat"
            else:
                t = e["move"]["text"]
                plan = e.get("plan") or [e["move"]]          # a file from before H53 has no plan
                card.update(move=t.get("step") or t["move"], followup=t["followup"], numbers=t["numbers"],
                            reason=t["reason"])
                for d in plan[1:]:                          # H53: "2. Then add ..."
                    ts = d["text"]
                    sc = {"move": ts["step"], "followup": ts["followup"], "numbers": ts["numbers"],
                          "reason": ts["reason"], "also": "", "players": {}}
                    sc["players"]["move"] = _move_players(d, ("add", "drop", "to_il"))
                    if ts["followup"]:
                        sc["players"]["followup"] = _move_players(
                            d, ("to_il",) if d.get("followup_standin") else ("followup_drop", "to_il"))
                    if d.get("also_wanted_by"):
                        sc["also"] = "Also wanted by " + " and ".join(d["also_wanted_by"])
                    card["steps"].append(sc)
                if len(plan) > 1:
                    card["plan"] = e["plan_total"]["text"]
                card["players"]["move"] = _move_players(e["move"], ("add", "drop", "to_il"))
                if t["followup"]:
                    card["players"]["followup"] = _move_players(
                        e["move"], ("to_il",) if e["move"].get("followup_standin") else ("followup_drop", "to_il"))
                if e["also_wanted_by"]:
                    card["also"] = "Also wanted by " + " and ".join(e["also_wanted_by"])
                if e["backup"] is not None:
                    b = e["backup"]["text"]
                    who = "he's" if len(e.get("plan") or [None]) <= 1 else f"{e['move']['add']} is"
                    card["backup"] = f"If {who} gone: {b['move']} ({b['numbers']})"
                    card["players"]["backup"] = _move_players(e["backup"], ("add", "drop", "to_il"))
        cards.append(card)
    foot = latest["updated_text"]
    if latest.get("error"):
        foot += " The last pick is not shown: it may no longer stand."
    return {"title": "Advice", "link": "Advice", "cards": cards, "foot": foot,
            "note": ("The engine's plan for each team, up to its adds left: each move is priced after "
                     "the one before it, so step 2 is a second move, not an alternative to step 1. "
                     "Win chance this week and next for a Monday move, "
                     "next week and the week after for a chat move, plus the change in title odds. "
                     "A move that costs title odds is held back; one that gains them gets no credit "
                     "for it. Advice, not a rule.")}
