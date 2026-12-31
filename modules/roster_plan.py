"""
roster_plan.py -- the simulator plays the league's IL rules.

    build(...)      the pure plan: {week: {manager: {active, il, added, dropped}}}
    for_run(data, team_projections, statuses)
                    the plan for one run, from data/IL_SLOTS.json, cached
    week_rosters(run, team_projections, week)
                    (that week's team projections, {manager: IL names})

The rules are LEAGUE_RULES.md "The 2026-27 IL and transaction rules" (Nick,
10-28), rules 1-9. The ones the plan plays:

  - 15 active spots plus 2 IL slots (league_structure).
  - ONE move window per fantasy week, its first day (rules 4, 7, 9). Windows
    follow the FANTASY WEEKS, never the calendar: week 7 runs 11-30 -> 12-13
    and has one window, 11-30; 12-07 is not one. Every move takes effect from
    the window day, for the whole fantasy week.
  - IL slots are fixed for the week, both directions (rule 5): an IL
    occupant scores nothing that week, healthy or not, and a player who
    returns midweek from IL sits out the rest of it and is activated at the
    next window.
  - IL-eligible: roster_moves.il_eligible_tags (O, OFS, Q and D since 11-16,
    Yahoo's "Additional IL-eligible statuses"; rule 2). A player
    with a live INJURY_OVERRIDES entry is treated as O -- any future tag is
    unknowable. CHECKED against the season's record (44a s.4.1, 11-12): every
    player whose entry, at any time in the week before a window, had him out
    for that whole week, against his tag at the window -- the week's line tag
    log (its opening tags, rostered players) for Mon 11-02 and Mon 11-09, and
    the 11-09 tag record (free agents too). 27 player-windows: 11 had a tag at
    the window and all 11 were O (Edwards, Banchero, Haliburton both windows;
    Holmgren; and free agents Ingram, Duren, Jackson Jr., Leonard on 11-09);
    none was tagged anything else; the other 16 had no tag to check (free
    agents before the 11-03 tag records, and entries for players in no
    PLAYERLIST). It held every time, so it stands. Two windows is a small
    record: re-check when more exist (_to_delete/44a/bin/entry_as_o.py).
  - Every pickup costs one of weekly_add_budget adds (rule 6); no waivers
    (rule 8).

THE PLAN, at each window after the current week, for every manager alike
(the order they are taken in cannot matter):
  1. ACTIVATE every IL occupant available from the window day (no override,
     or its return_date on or before the day). Over 15 active, THE ONE
     ACTIVATION RULE (44a, activation_drops -- advice's step and its IL
     follow-up drop are read off it, so the plan and the advice answer "who
     goes" one way): drop the player whose loss costs the least LONG-RUN
     VALUE (LongRun: his team's expected startable points, marginal_value,
     from this window through the last week the stakes cover -- the window
     alone without usable stakes; advice's IL follow-up measure since V2),
     never a protected player (the top injured_drop protected_keepers by keep
     chance, injured_drop.keep_rank, as advice protects) and never a returner
     himself; an exact tie (players who never start cost nothing) goes to the
     lower projection, then the name. A stand-in is valued at his replacement level like anyone else
     and has no keep chance, so he is never protected: he is usually the
     cheapest loss, which is why the old rule ("the lowest-projected, usually
     the replacement who covered him") mostly agreed. Every candidate
     protected RAISES (ActivationError; 15 active and 4 protected cannot).
     A NEAR-TIE (44d, Nick 11-13): a long-run decision -- an activation drop
     (the tied-set pick included) or a mid-week returner's activate-or-wait
     -- whose closest deciding comparison sits within
     roster_moves.longrun_escalate_margin SEs of the tie band's edge
     (band_margin) is re-valued on those comparisons at
     roster_moves.longrun_escalated_sims (a second LongRun, one per run, the
     same seed and keying: DropContext.longrun_escalated), and THAT answer
     stands; its record says escalated, with both measurements.
  2. PLACE ON IL every active player whose override has him out for the whole
     week, into the open slots. When the injured outnumber the IL slots --
     the IL occupants still out plus the active players out all week -- the
     team DECIDES (task 18b, INJURED_DROP_DESIGN s.3.5-3.6; modules/
     injured_drop): the slots go to those worth most after their return
     (injured_drop.value_after_return, keeper term included; ties by the
     longer absence), which can move an IL occupant back to an active spot;
     each of the rest is held (active, scoring nothing) or DROPPED as
     injured_drop.decide says. A drop uses one of the week's adds for a
     stand-in ("Replacement for dropped <name> (level)"); with no add left
     he is held, re-decided at the next window. The decision's inputs come
     from a DropContext (for_run: modules/drop_inputs, read only when a
     decision is needed). With no usable stakes file yet (the bootstrap,
     drop_inputs) the plan places as before -- longest return first, the
     rest held -- and says so (take_notes). When the KEEPER WATCH FAILS
     (44d, Nick 11-13) every injured player beyond the slots is HELD for
     that run (no drops: there are no keep chances to protect a keeper by),
     the slots going by value without the keeper term, loudly (FALLBACK_NOTE).
  3. FILL every empty active spot up to 15 with stand-ins, at most
     weekly_add_budget per fantasy week (Nick 10-28: everyone keeps all 15
     filled). A spot the budget cannot reach waits for the next window.
The current week (the IL file's) is locked: IL as the file says, its
occupants masked out for the week, no moves. Weeks before it are untouched.

Only overrides move anyone: tag-chain and hazard absences are short and
differ by iteration, and one plan is shared by every iteration, the season
pass and every betting line. "Projected" is the projection (effective_fppg),
never the persistent-error multiplier m. Real pickups and trades arrive
through the roster sync, as before.

REAL PLANS (AP1, claude/ADVICE_REAL_PLANS_2026-12-21.md; config real_plans,
real_plans() below; apply "off": everything above, bit for bit). With it on:
  - OPEN SPOTS STAY OPEN where a pricing reports (build's open_through:
    {manager: the last week}): at every window through that week the manager
    gets no stand-in, and an injured player beyond the slots is held, never
    dropped for one ("open" in his week's entry: his empty active spots).
    Step 3 fills them from the next window on, the same on both sides of a
    comparison. Only advice and the pricers pass it; the lines and the title
    odds fill every window as ever.
  - THE LATER RETURNER GETS THE SLOT: when the injured outnumber the IL slots
    they go by return (_return_order), not by value: a slot is fixed until the
    next window (rule 5), so the sooner returner belongs where he can play.
  - PLACED BEFORE A DROP: over 15 after an activation, a player out all week
    goes into the slot the returner frees before anyone is dropped for him
    (_place_first; _midweek for an early activation).
  - The stand-in's level is real_plans.replacement_rank, measured on the
    league's own pickups (claude/AP1_RESULT_2026-12-21.md s.2).

REPLACEMENT LEVEL: the PLAYERLIST players on nobody's roster as the window
opens (before its drops), with no override covering the week and not OFS
(and not tagged O at the first window after the tags were read), ranked by
effective_fppg; the level is the roster_moves.replacement_rank-th (4:
"something like the 3rd-5th best", Nick 10-28). A pickup is a STAND-IN at
that level, never a named free agent (option B, Nick 10-28): it takes the
positions and NBA team of the injured player it covers, or for an open spot
of the rank-th free agent; the durability prior's median GP; tau at zero
games. Its name ("Replacement for Anthony Edwards (35.2)", "Replacement for
open spot 1, Hayden (35.2)") is its draw key. When the real pickup syncs,
the real player replaces him: the plan is rebuilt from ROSTERS.json.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional


def _league_now():
    from .league_clock import league_now
    return league_now()


def _league_today():
    from .league_clock import league_today
    return league_today()


IL_FILE = Path("data") / "IL_SLOTS.json"


class ILSlotsError(RuntimeError):
    """The IL file is missing, stale or names someone who is not rostered."""


class UntaggedPoolPlayer(RuntimeError):
    """A free agent who could set the stand-in level has no Yahoo tag."""


# =============================================================================
# the rules, read -- never defaulted
# =============================================================================

def rules() -> dict:
    from .data_loader import LEAGUE_STRUCTURE, league_rule
    tags = league_rule("roster_moves", "il_eligible_tags")
    rank = int(league_rule("roster_moves", "replacement_rank"))
    if rank < 1:
        raise ValueError(f"roster_moves.replacement_rank must be >= 1, not {rank}")
    return {"active_spots": int(LEAGUE_STRUCTURE["starters"]) + int(LEAGUE_STRUCTURE["bench"]),
            "il_slots": int(LEAGUE_STRUCTURE["il_slots"]),
            "add_budget": int(LEAGUE_STRUCTURE["weekly_add_budget"]),
            "il_eligible_tags": {str(t).upper() for t in tags},
            "replacement_rank": rank}


def real_plans(cfg: dict = None) -> Optional[dict]:
    """AP1: config real_plans (required; every key: missing or malformed
    raises): None with apply "off" (today's plan, bit for bit), else
    {"replacement_rank": int}."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    g = (cfg or {}).get("real_plans")
    if not isinstance(g, dict):
        raise ValueError("config real_plans is missing (apply, replacement_rank)")
    if g.get("apply") not in ("off", "on"):
        raise ValueError(f"config real_plans.apply must be \"off\" or \"on\", not {g.get('apply')!r}")
    rank = g.get("replacement_rank")
    if isinstance(rank, bool) or not isinstance(rank, int) or rank < 1:
        raise ValueError(f"config real_plans.replacement_rank must be a whole number >= 1, not {rank!r}")
    return None if g["apply"] == "off" else {"replacement_rank": int(rank)}


# The order managers are handed to build(). It cannot change the plan: every
# manager in a window sees the same pre-drop pool and a stand-in takes nobody
# from it. A test reverses it and asserts the plan and the title odds are
# bit-identical.
def pick_order() -> list:
    from .data_loader import MANAGERS
    return list(MANAGERS)


# =============================================================================
# the input: who is in an IL slot now
# =============================================================================

def write_il_slots(base_path, slots: dict, fantasy_week: int, fetched_at: datetime = None) -> Path:
    """Written by the roster sync (sync_transactions.py) from Yahoo's live
    selected_position. Gitignored, like ROSTERS.json."""
    from .data_loader import atomic_write_json
    path = Path(base_path) / IL_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, {
        "fetched_at": (fetched_at or _league_now()).isoformat(timespec="seconds"),
        "fantasy_week": int(fantasy_week),
        "slots": {m: sorted(v) for m, v in sorted(slots.items())},
        "_comment": "Who sits in an IL slot, from Yahoo's live roster (selected_position). "
                    "Written by scripts/sync_transactions.py; read by modules/roster_plan.py, "
                    "which refuses a file from an earlier fantasy week.",
    })
    return path


def fantasy_week_on(schedule: dict, day: date) -> int:
    for w in schedule.get("weeks", []):
        if (date.fromisoformat(str(w["start_date"])[:10]) <= day
                <= date.fromisoformat(str(w["end_date"])[:10])):
            return int(w["week"])
    raise ILSlotsError(f"{day} is in no fantasy week; there is no IL state to record")


def season_over(schedule: dict, day: date) -> bool:
    """`day` is after the last fantasy week: the season's last night is banked
    then, by a run whose own day is in no week (12-23, bug hunt A6)."""
    ends = [date.fromisoformat(str(w["end_date"])[:10]) for w in schedule.get("weeks", [])]
    return bool(ends) and day > max(ends)


def roster_week_on(schedule: dict, day: date) -> int:
    """fantasy_week_on, and the last week once the season is over: its rosters
    and IL slots stand."""
    if season_over(schedule, day):
        return max(int(w["week"]) for w in schedule["weeks"])
    return fantasy_week_on(schedule, day)


def load_il_slots(base_path, data, today: date = None) -> dict:
    """The IL file, checked. Raises when it is missing, from an earlier
    fantasy week than today's, or names a player not on that manager's
    ROSTERS.json list (which also catches a stale ROSTERS.json). Never falls
    back to LINEUPS: on 10-26 that fallback reported nobody on IL hours after
    three players had gone there (HANDOFF_STALE_GATES)."""
    from .week_state import week_for_date
    path = Path(base_path) / IL_FILE
    if not path.is_file():
        raise ILSlotsError(f"{IL_FILE} is missing: run the roster sync "
                           "(py scripts\\sync_transactions.py --week N --apply, or --il-only)")
    blob = json.loads(path.read_text(encoding="utf-8"))
    today = today or _league_today()
    now_week = (roster_week_on(data.schedule, today) if season_over(data.schedule, today)
                else week_for_date(data, today))
    if int(blob["fantasy_week"]) < now_week:
        raise ILSlotsError(f"{IL_FILE} is from fantasy week {blob['fantasy_week']} "
                           f"(fetched {blob.get('fetched_at')}) and today is in week {now_week}: "
                           "re-run the roster sync")
    return blob


def check_against_rosters(il: dict, rosters: dict) -> None:
    from .data_loader import PlayerIndex
    for manager, names in (il.get("slots") or {}).items():
        if manager not in rosters:
            raise ILSlotsError(f"{IL_FILE} names a manager {manager!r} who has no roster")
        idx = PlayerIndex({n: n for n in rosters[manager]})
        for n in names:
            if idx.get(n) is None:
                raise ILSlotsError(f"{IL_FILE}: {n} is in {manager}'s IL slot but not on his "
                                   "ROSTERS.json list -- one of the two files is stale")


def no_il(fantasy_week: int) -> dict:
    """An explicit IL state with nobody in a slot, for a world built in
    memory (tests). Production reads the file."""
    return {"fantasy_week": int(fantasy_week), "slots": {}, "fetched_at": None}


# =============================================================================
# the injured-drop decision's inputs (task 18b)
# =============================================================================

@dataclass
class DropContext:
    """What build() needs when a team has more injured players than IL slots.
    Every field but config is a callable, called only then:
        note()                  None when the stakes can be used, else the
                                bootstrap note (the plan then places as before)
        stakes(manager, window) injured_drop.TeamStakes
        keep(manager)           {name: keep chance} for his real players
        games(team, week, from_day=None)  his NBA team's games that week
        availability(projection)          the share of games he plays
        longrun(roster, weeks, resolve)   the roster's LONG-RUN VALUE over
                                          `weeks` (LongRun.points): the one
                                          activation rule's measure (44a)
        longrun_last                      the last week it sums (an int: the
                                          season's last bracket week), or None:
                                          the stakes' last week when usable,
                                          else the window alone
        longrun_escalated(roster, weeks, resolve)  the same value at
                                          longrun_escalated_sims: what a
                                          NEAR-TIE is re-decided on (44d)
    keep and longrun are also what an IL return over 15 active needs
    (activation_drops), with or without usable stakes.
    modules/drop_inputs.context builds the real one; a test builds its own."""
    config: object
    note: object
    stakes: object
    keep: object
    games: object
    availability: object
    longrun: object = None
    longrun_last: object = None
    # longrun_escalated(roster, weeks, resolve): the same long-run value at
    # roster_moves.longrun_escalated_sims (44d): a NEAR-TIE is re-decided on it.
    # Left None, a near-tie RAISES (ActivationError); a deterministic valuer (a
    # float: no spread) never has one, so such a world needs none
    longrun_escalated: object = None
    # little_left(manager, window) -> True/False, or None without usable stakes
    # (44b s.6: protection widens to the keeper candidates). Left None, the one
    # activation rule RAISES (44c): a world states it, even as "no stakes"
    little_left: object = None

    @classmethod
    def unavailable(cls, note: str):
        """A context that always takes the bootstrap path with `note`."""
        def never(*a, **k):
            raise AssertionError("an unavailable DropContext was asked for an input")
        return cls(config=None, note=lambda: note, stakes=never, keep=never, games=never,
                   availability=never)


# Notes a plan makes (the bootstrap), for the run that made it to report:
# nightly.Run appends them to its step's detail and prints them. Process-wide
# on purpose -- the plan is built deep inside the line and the season pass.
_NOTES: list = []


def take_notes() -> list:
    """The notes recorded since the last call, each once, and clear them."""
    out = list(dict.fromkeys(_NOTES))
    _NOTES.clear()
    return out


def _candidate(name, p, stakes, day_of, level, gp, drops):
    """injured_drop.Candidate for `p` from this window through the stakes'
    last week: his expected points if he stays (0 while out, his part of a
    midweek-return week), a stand-in's at `level` on his NBA team."""
    from .injured_drop import Candidate
    sub = standin(f"Replacement for {name} ({level:.1f})", p, level, gp)
    a_him, a_sub = float(drops.availability(p)), float(drops.availability(sub))
    rd = _return_date(p)
    pts, spts, back = {}, {}, None
    for w in range(int(stakes.window_week), int(stakes.last_week) + 1):
        day = day_of.get(w)
        if day is None:
            raise KeyError(f"week {w} has no window day: the schedule ends before the stakes do")
        full = drops.games(p.nba_team, w)
        spts[w] = float(level) * full * a_sub
        if _out_for_week(p, w):
            pts[w] = 0.0
        elif rd is not None and rd > day:
            pts[w] = _proj(p) * drops.games(p.nba_team, w, rd) * a_him
        else:
            pts[w] = _proj(p) * full * a_him
        if back is None and _available_from(p, w, day):
            back = w
    return Candidate(name, back, pts, spts)


# =============================================================================
# THE ONE ACTIVATION RULE (44a): who goes when an IL return takes a team over 15
# =============================================================================

class KeeperWatchFailed(RuntimeError):
    """The keeper watch could not give keep chances (drop_inputs). The plan
    then falls back for that run, LOUDLY: the activation rule to HEAD's
    lowest-projection rule (44b s.3, Nick 11-12), and 18b HOLDS every
    injured player beyond the IL slots -- no drops, the slots by value
    without the keeper term (44d, Nick 11-13; 44c's decide() without the
    keeper term could drop a top keeper, with nothing to rank him by). Both
    say FALLBACK_NOTE. Advice does not fall back."""


FALLBACK_NOTE = ("KEEPER WATCH FAILED: {err} -- the plan fell back this run: the lowest-projection "
                 "rule for its activation drops (no keeper protection), and 18b HELD every injured "
                 "player beyond the IL slots (no drops; the slots by value without the keeper term)")


def _fallback_note(err) -> str:
    note = FALLBACK_NOTE.format(err=err)
    if note not in _NOTES:
        print(f"  roster plan: {note}")
    _NOTES.append(note)
    return note


class ActivationError(RuntimeError):
    """An IL return takes a team over its active spots and the one rule
    cannot choose who goes: no inputs for it, or every candidate protected."""


def longrun_weeks(window: int, stakes=None, last_week: int = None) -> list:
    """The weeks a roster's long-run value sums (44a): the window through the
    last week the stakes cover (injured_drop.TeamStakes) -- advice's IL
    follow-up measure (V2), the one measure. last_week: that week stated
    directly (the production plan: the season's last bracket week, which is
    what every stakes file's last_week is, drop_inputs.team_stakes), so an
    activation reads no stakes file. Neither: the window alone (advice's
    measure without stakes)."""
    w = int(window)
    if last_week is not None:
        return [w] + list(range(w + 1, int(last_week) + 1))
    if stakes is None:
        return [w]
    return [w] + [x for x in range(w + 1, int(stakes.last_week) + 1) if x in stakes.weeks]


def longrun_rules() -> dict:
    """roster_moves.longrun_sims and roster_moves.activation_tie_band, both
    required (44b, Nick 11-12): the long-run value's simulations and the tie
    band, in standard errors of a paired difference."""
    from .data_loader import league_rule
    sims = league_rule("roster_moves", "longrun_sims")
    band = league_rule("roster_moves", "activation_tie_band")
    if isinstance(sims, bool) or not isinstance(sims, int) or sims < 2:
        raise ValueError(f"roster_moves.longrun_sims must be a whole number >= 2, not {sims!r}")
    if isinstance(band, bool) or not isinstance(band, (int, float)) or band < 0:
        raise ValueError(f"roster_moves.activation_tie_band must be a number >= 0, not {band!r}")
    return {"sims": int(sims), "band": float(band)}


def escalation_rules() -> dict:
    """roster_moves.longrun_escalate_margin and roster_moves.longrun_escalated_sims,
    both required (44d, Nick 11-13): a long-run decision whose closest deciding
    comparison sits within `margin` SEs of the tie band's edge (band_margin) is
    re-decided on those comparisons at `sims` simulations (more than
    longrun_sims: 800 = 4x), the same seed and keying."""
    from .data_loader import league_rule
    margin = league_rule("roster_moves", "longrun_escalate_margin")
    sims = league_rule("roster_moves", "longrun_escalated_sims")
    if isinstance(margin, bool) or not isinstance(margin, (int, float)) or margin < 0:
        raise ValueError(f"roster_moves.longrun_escalate_margin must be a number >= 0, not {margin!r}")
    if isinstance(sims, bool) or not isinstance(sims, int):
        raise ValueError(f"roster_moves.longrun_escalated_sims must be a whole number, not {sims!r}")
    base = longrun_rules()["sims"]
    if sims <= base:
        raise ValueError(f"roster_moves.longrun_escalated_sims ({sims}) must exceed longrun_sims ({base}): "
                         "a near-tie is re-decided at MORE simulations")
    return {"margin": float(margin), "sims": int(sims)}


def _near(margin, escalate_margin) -> bool:
    """A decision is a NEAR-TIE (44d) when a comparison deciding it can move
    (margin not None) and sits within escalate_margin SEs of the band's edge.
    escalate_margin None: the caller states it does not escalate."""
    return escalate_margin is not None and margin is not None and margin <= float(escalate_margin)


def _draws(v):
    """A valuation as per-simulation draws (a deterministic valuer's float is one draw)."""
    import numpy as np
    return np.atleast_1d(np.asarray(v, dtype=float))


def paired_se(diff) -> float:
    """The standard error of the mean of a paired difference (the same draws
    for both rosters): its sample standard deviation over sqrt(sims). One
    draw (a deterministic valuer): 0."""
    import numpy as np
    d = _draws(diff)
    return float(np.std(d, ddof=1) / np.sqrt(len(d))) if len(d) > 1 else 0.0


def within_band(diff, band: float) -> bool:
    """A paired difference (worse minus best, >= 0 in the mean) is a TIE when
    its mean is at most `band` standard errors (44b s.1). An exact zero with
    no spread is a tie."""
    import numpy as np
    d = _draws(diff)
    return float(np.mean(d)) <= float(band) * paired_se(d) + 1e-12


def band_margin(diff, band: float):
    """How far a paired difference sits from the tie band's edge, in its own
    standard errors: |mean / SE - band| (44c). The band decides "tied" at
    mean <= band x SE, so this is how many SEs the mean would have to move
    (another seed, more sims) to change that answer. None when there is no
    spread (one draw, or every draw equal): nothing can move it."""
    import numpy as np
    d = _draws(diff)
    se = paired_se(d)
    if se <= 0:
        return None
    return abs(float(np.mean(d)) / se - float(band))


def _closest(margins):
    """The smallest margin of a decision's comparisons; None if none can move."""
    vals = [m for m in margins if m is not None]
    return min(vals) if vals else None


def out_all_week(p, week) -> bool:
    """THE ENTRY RULE (44b s.5): his injury entry has him out for the whole of
    `week`. The plan places such a player on IL (entry-as-O, checked 11/11 in
    44a s.4.1) and advice's chat move takes him as IL-eligible at that
    week's window: one function."""
    return _out_for_week(p, week)


def protected_players(roster, chance, n: int) -> frozenset:
    """The top `n` of `roster` by keep chance (injured_drop.keep_rank, ties by
    name): advice_v2.protected's rule. chance(name) -> his keep chance, or
    None for a player with none (a stand-in, a known pickup joining): never
    protected and not ranked."""
    from .injured_drop import keep_rank
    keep = {}
    for x in roster:
        c = chance(x)
        if c is not None:
            keep[x] = float(c)
    return frozenset(x for x in keep if keep_rank(x, keep)[0] <= int(n))


def _pick(loss: dict, proj, band: float) -> dict:
    """One measurement's answer among the candidates' losses (paired draws):
    the cheapest, the tied set (the band), the pick (the lowest projection in
    it, then the name) and its margin (44c: the closest to the band's edge of
    the comparisons that decide the pick -- the pick's own place in the band,
    unless he is the cheapest, and every lower-projection candidate's place
    outside it)."""
    import numpy as np
    mean = {x: float(np.mean(v)) for x, v in loss.items()}
    best = min(loss, key=lambda x: (mean[x], x))
    tied = sorted(x for x in loss if within_band(loss[x] - loss[best], band))
    pick = min(tied, key=lambda x: (float(proj(x)), x))
    rank = (float(proj(pick)), pick)
    deciding = ([pick] if pick != best else []) + \
        [x for x in loss if x not in (pick, best) and (float(proj(x)), x) < rank]
    margin = _closest(band_margin(loss[x] - loss[best], band) for x in deciding)
    return {"mean": mean, "cheapest": best, "tied": tied, "player": pick, "deciding": deciding,
            "margin": margin}


def _measured(r: dict, sims: int) -> dict:
    """A measurement as the detail records it."""
    return {"sims": int(sims), "player": r["player"], "loss": round(r["mean"][r["player"]], 3),
            "cheapest": r["cheapest"], "tied": r["tied"],
            "margin": None if r["margin"] is None else round(r["margin"], 2)}


def activation_drops(*, manager: str, week: int, active, il, back, n: int, chance,
                     protected_n: int, value, proj, band: float, escalate, escalate_margin) -> tuple:
    """(drops, detail): the `n` players to drop when the IL returns `back`
    take `manager`'s active roster `active` (returners included) over its
    active spots at `week`'s window. THE ONE RULE -- the roster plan's step 1
    calls it and advice reads the plan, so they cannot answer differently.

    Candidates: the active players who are neither protected (the top
    protected_n by keep chance among the real players on the roster, active
    and IL: protected_players) nor a returner (he is why the team activates).
    Each drop is the candidate whose loss costs the least long-run value,
    value(roster) - value(roster without him), on the roster as it stands
    after the drops before it (greedy). THE TIE BAND (44b s.1): every
    candidate whose loss exceeds the least loss by at most `band` standard
    errors of the paired difference (value(roster without the cheapest) -
    value(roster without him), per simulation: the same draws for both, so
    the noise common to them cancels) is TIED with it, and a tie goes to the
    lower projection, proj(name) (effective FPPG: HEAD's old answer, where
    the measure cannot tell them apart), then the name. An exact tie (players
    who never start, overflow on crowded days) is the band's zero case.
    value(roster): the long-run value, per-simulation draws (LongRun.draws
    over longrun_weeks); a float is one draw (no spread: only exact ties).
    Fewer candidates than n RAISES ActivationError. Each detail row's margin
    (44c): the closest to the band's edge, in SEs (band_margin), of the
    comparisons that decide the pick -- the pick's own (unless he is the
    cheapest) and each lower-projection candidate's; None when none can
    move. A deterministic rule on noisy draws always has boundary cases: the
    margin says which picks another seed could change.

    A NEAR-TIE (44d): a pick whose margin is at most `escalate_margin` is
    re-decided on its deciding comparisons -- the cheapest, the tied set
    (any of them can be the cheapest at more sims, which moves the band's
    base), the pick and every lower-projection candidate; a higher-projection
    candidate outside the band can be neither the pick nor, past the band,
    plausibly the cheapest -- measured by `escalate` (the same long-run value
    at roster_moves.longrun_escalated_sims, the same seed and keying), and
    that answer stands, whatever its own margin. The row then says
    escalated: true, with both measurements; its loss, cheapest, tied and
    margin are the deciding (escalated) measurement's, "next" the first's
    (every candidate). A near-tie with no `escalate` RAISES. escalate_margin
    None: the caller states it does not escalate (a primitive's test)."""
    if n <= 0:
        return [], []
    roster = list(dict.fromkeys(list(active) + list(il)))
    prot = protected_players(roster, chance, protected_n)
    cands = sorted(x for x in active if x not in prot and x not in set(back))
    if len(cands) < n:
        raise ActivationError(
            f"week {week}: {manager} activates {', '.join(back)} and must drop {n} of {len(active)} "
            f"active, but only {len(cands)} are neither protected ({', '.join(sorted(prot))}) nor "
            "returning: the one activation rule cannot choose")
    cur, drops, detail = list(active), [], []
    for _ in range(int(n)):
        base = _draws(value(cur))
        loss = {x: base - _draws(value([y for y in cur if y != x])) for x in cands if x not in drops}
        first = _pick(loss, proj, band)
        r, row = first, {"escalated": False, "sims": len(base)}
        if _near(first["margin"], escalate_margin):
            if escalate is None:
                raise ActivationError(
                    f"week {week}: {manager}'s activation drop is a near-tie ({first['player']}, "
                    f"{first['margin']:.2f} SE from the band's edge) and the one activation rule has no "
                    "escalated long-run value to re-decide it on (DropContext.longrun_escalated)")
            group = sorted({first["cheapest"], first["player"], *first["tied"], *first["deciding"]})
            base_e = _draws(escalate(cur))
            loss_e = {x: base_e - _draws(escalate([y for y in cur if y != x])) for x in group}
            r = _pick(loss_e, proj, band)
            row = {"escalated": True, "sims": len(base_e),
                   "measurements": [_measured(first, len(base)), _measured(r, len(base_e))]}
        pick = r["player"]
        drops.append(pick)
        cur.remove(pick)
        detail.append({"player": pick, "loss": round(r["mean"][pick], 3), "cheapest": r["cheapest"],
                       "tied": r["tied"], "band": band,
                       "margin": None if r["margin"] is None else round(r["margin"], 2),
                       "next": sorted(((round(v, 3), k) for k, v in first["mean"].items()
                                       if k != pick))[:2], **row})
    return drops, detail


class LongRun:
    """THE LONG-RUN VALUE of a roster (44a): its expected startable points
    (marginal_value.roster_totals: the exact daily fill, absences drawn by
    the absence model, keyed so a player's draws never depend on who else is
    valued) summed over `weeks` -- advice's IL follow-up measure since V2, at
    advice's long_sims and seed. The roster plan's activation rule values
    with it (DropContext.longrun); advice reads the plan, so there is no
    second measure.

    One context per run, built on first use and spanning first_week ..
    last_week; players join it as they are first valued (resolve(name) ->
    PlayerProjection, a stand-in's included), tagged from `statuses` (a
    stand-in has no tag). Tags are anchored at `anchor` (the run's league day:
    MVContext.tag_anchor; never after the span's first day). Values are
    cached by roster and weeks. sims: roster_moves.longrun_sims (200, 44b
    s.1; advice's Settings.long_sims reads the same key, so the measure stays
    one). draws() is per simulation, for the tie band; points() their mean."""

    def __init__(self, *, nba_schedule: dict, schedule_weeks, durability_prior, season: str,
                 statuses: dict, anchor, first_week: int, last_week: int, sims: int = None,
                 seed: int = None):
        if sims is None:
            sims = longrun_rules()["sims"]
        if seed is None:
            from .advice_v2 import Settings
            seed = Settings.seed
        self.nba_schedule, self.schedule_weeks = nba_schedule, list(schedule_weeks)
        self.durability_prior, self.season = durability_prior, season
        from .data_loader import PlayerIndex
        self.statuses = PlayerIndex({str(k): str(v).upper() for k, v in (statuses or {}).items()})
        self.anchor, self.first_week, self.last_week = anchor, int(first_week), int(last_week)
        self.sims, self.seed = int(sims), int(seed)
        self._ctx = None
        self._cache = {}

    def context(self):
        if self._ctx is None:
            from . import marginal_value as mv
            if not (self.nba_schedule or {}).get("games") or not self.schedule_weeks:
                raise ActivationError("the long-run value needs the NBA schedule and the fantasy weeks, "
                                      "and this world has none: it cannot value a roster")
            ctx = mv.build_context({}, {}, self.nba_schedule, self.schedule_weeks, "this_week",
                                   self.first_week - 1, injury_statuses={},
                                   durability_prior=self.durability_prior, sims=self.sims,
                                   seed=self.seed, season=self.season)
            span = [w for w in range(self.first_week, self.last_week + 1) if w in ctx.week_dates]
            teams = {}                    # advice_v2.World's keying: the date's first ten characters
            for g in (self.nba_schedule or {}).get("games", []):
                if g.get("home") and g.get("away"):
                    teams.setdefault(date.fromisoformat(str(g["date"])[:10]), set()).update(
                        (g["home"], g["away"]))
            ctx.weeks = span
            ctx.days = [(d, w, frozenset(teams.get(d, ()))) for w in span for d in ctx.week_dates[w]]
            if ctx.days and self.anchor is not None:
                ctx.tag_anchor = min(self.anchor, ctx.days[0][0])
            self._ctx = ctx
        return self._ctx

    def _join(self, names, resolve) -> None:
        from . import absence
        from . import marginal_value as mv
        ctx = self.context()
        new = {}
        for n in names:
            if dict.get(ctx.players, n) is not None:
                continue
            p = resolve(n)
            if p is None:
                raise KeyError(f"no projection for {n}: the long-run value cannot price him")
            st = "HEALTHY" if getattr(p, "standin", False) else self.statuses.get(n, "HEALTHY")
            new[n] = mv.mv_player(n, p, st)
        if new:
            absence.check_tags({n: x.status for n, x in new.items()}, list(new))
            for n, x in new.items():
                ctx.players[n] = x
                if ctx._plain:
                    ctx._plain[n] = x

    def draws(self, roster, weeks, resolve):
        """Per-simulation expected startable points over `weeks` (read-only)."""
        from . import marginal_value as mv
        import numpy as np
        key = (frozenset(roster), tuple(int(w) for w in weeks))
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        self._join(list(roster), resolve)
        ctx = self.context()
        missing = [w for w in key[1] if w not in ctx.weeks]
        if missing:
            raise KeyError(f"week(s) {missing} not in the long-run context ({self.first_week}-{self.last_week})")
        # roster_totals' own day totals (marginal_value._day_totals, cached per day and
        # playing set, so rosters that differ by one player share most days), summed over
        # the asked weeks' days only: the same numbers as roster_totals' by_week
        names = tuple(sorted({c for c in (ctx.players.canonical(n) for n in roster) if c is not None}))
        want = set(key[1])
        out = np.zeros(self.sims)
        for di, (_d, wk, teams) in enumerate(ctx.days):
            if wk in want:
                playing = tuple(n for n in names if ctx.player(n).team in teams)
                out = out + mv._day_totals(ctx, di, playing)[0]
        out.flags.writeable = False
        self._cache[key] = out
        return out

    def points(self, roster, weeks, resolve) -> float:
        import numpy as np
        return float(np.mean(self.draws(roster, weeks, resolve)))


# =============================================================================
# the plan -- pure
# =============================================================================

def _out_for_week(p, week) -> bool:
    return int(week) in [int(w) for w in (getattr(p, "out_weeks", None) or [])]


def _return_date(p):
    from .absence import parse_return_date
    return parse_return_date(getattr(p, "return_date", None), getattr(p, "player_name", None))


def _available_from(p, week, day) -> bool:
    """On every game from the window day of `week`: not out for the week and
    no return date still to come."""
    if p is None:
        return True
    if _out_for_week(p, week):
        return False
    rd = _return_date(p)
    return rd is None or rd <= day


def _covered(p, week, day) -> bool:
    """An override covers the week: out for it, or back only after its window."""
    return not _available_from(p, week, day)


def _return_order(p):
    rd = _return_date(p)
    last_out = max([int(w) for w in (getattr(p, "out_weeks", None) or [])] or [0])
    return (rd or date.max, last_out)


def _proj(p) -> float:
    return float(p.effective_fppg) if p is not None else 0.0


def _canonical(managers) -> list:
    """Managers in league order (then any others by name): the plan's output
    order never depends on the order they were handed in."""
    from .data_loader import MANAGERS
    known = [m for m in MANAGERS if m in managers]
    return known + sorted(m for m in managers if m not in known)


def standin(name: str, like, level: float, gp: float):
    """A replacement-level stand-in: no named free agent, so no pickup ever
    takes a player another manager could have had, and the pickup order
    cannot matter (Nick, 10-28: option B).

    level: the replacement_rank-th effective_fppg of the pool as the window
           opens. positions and NBA team (so the schedule): `like`'s -- the
           injured player he covers, or for an open spot the rank-th free
           agent himself. gp: the durability prior's median_gp, stated, so
           his miss rate is the league median and he is never a 'fallback'.
    No games yet, so the persistent error is tau at zero games; no override,
    no tag. His name is his draw key."""
    from .projections import PlayerProjection
    return PlayerProjection(player_name=name, nba_team=like.nba_team,
                            positions=list(like.positions or []), projected_fppg=float(level),
                            projected_gp=float(gp), standin=True)


def _pool_at_open(rostered, players, week, day, first_window, tag_idx, assume_healthy) -> list:
    """[(-effective_fppg, name)] best first: the free agents AS THE WINDOW
    OPENS, before any of its drops.

    The league has no waivers -- free agents are first come, first served at
    all times (rule 8), so a player dropped in a window really is back in
    the pool at once. The pool is read before the window's drops anyway,
    because that makes the managers' order irrelevant: every manager in a
    window sees the same pool and nobody's drop reaches anybody else's
    pickup. What it costs is negligible: a window's drops are each roster's
    cheapest players long-run (44a; before, its lowest-projected), which almost never rank inside the top few
    free agents (10-28: the best of them, Randle at 33.2, against a 35.2
    stand-in level)."""
    pool, untagged = [], []
    for name, p in players.items():
        if rostered.get(name) is not None:
            continue
        if _covered(p, week, day):
            continue
        if p.projected_fppg <= 0:
            continue
        tag = tag_idx.get(name)
        if tag is None and not assume_healthy:
            # Raise, don't default (Nick, 10-28): an untagged free agent is
            # not a healthy one -- he may be out for the season.
            untagged.append(name)
            continue
        if tag == "OFS" or (tag == "O" and week == first_window):
            continue
        pool.append((-_proj(p), name))
    if untagged:
        raise UntaggedPoolPlayer(
            f"week {week}: no Yahoo tag for {len(untagged)} free agent(s) in the stand-in pool "
            f"({', '.join(sorted(untagged)[:8])}{' ...' if len(untagged) > 8 else ''}). "
            "The tags must come from fetch_injury_statuses, which covers every PLAYERLIST free "
            "agent (Tags.free_agents); a plain dict or a pre-10-28 statuses file carries "
            "rostered players only. A run priced without tags passes Tags.none().")
    return sorted(pool)


def _decide_window(m, week, s, out, P, drops, day_of, level_now, standin_gp, rules, no_standins,
                   budget=None, later_first=False):
    """One team's window when its injured outnumber its IL slots (s.3.5-3.6).
    later_first (AP1): the slots go to the later returners (_return_order).
    (placed: active -> IL, displaced: IL -> active, decisions, to_drop)."""
    from . import injured_drop as idr
    from .data_loader import PlayerIndex
    cfg = drops.config
    level, _rank_name = level_now()
    stakes = drops.stakes(m, week)
    try:
        known = PlayerIndex(dict(drops.keep(m)))
    except KeeperWatchFailed as e:
        # 44d (Nick, 11-13; 44c s.2.4's safer option): no keep chances, so nothing can be
        # protected -- HOLD every injured player beyond the slots this run (no drops), the
        # slots by value without the keeper term, loudly; the run goes on
        _fallback_note(e)
        known, failed = None, f"fallback: {e}"
    else:
        failed = None
    keep = {}
    for n in (s["active"] + s["il"]) if known is not None else ():
        if n in s["standins"] or (n in s.get("joined", ()) and known.get(n) is None):
            continue                     # a stand-in, or a known pickup joining: no keep chance yet
        c = known.get(n)
        if c is None:
            raise KeyError(f"week {week}: no keep chance for {n} ({m}); the decision needs every "
                           "real player's")
        keep[n] = float(c)
    contested = list(s["il"]) + list(out)
    cand = {n: _candidate(n, P(n), stakes, day_of, level, standin_gp, drops) for n in contested}
    # 11-25: a known pickup joining (no keep chance yet) is valued with no keeper term and never
    # protected -- the rule the activation rule (chance -> None) and advice already follow
    joining = {n for n in contested if known is not None and n in s.get("joined", ()) and known.get(n) is None}
    if failed is None:
        value = {n: idr.value_after_return(cand[n], stakes, keep, cfg, n in joining) for n in contested}
    else:
        value = {n: idr.value_after_return_without_keepers(cand[n], stakes, cfg) for n in contested}
    order = sorted(sorted(contested), key=lambda n: _return_order(P(n)), reverse=True)
    if not later_first:
        order = sorted(order, key=lambda n: -value[n])      # stable: ties by the longer absence
    slots = order[:rules["il_slots"]]
    excess = order[rules["il_slots"]:]
    placed = [n for n in out if n in slots]
    displaced = [n for n in s["il"] if n not in slots]
    decisions, wants = [], []
    for n in excess:
        if failed is not None:
            decisions.append({"player": n, "action": idr.HOLD,
                              "reason": f"held: the keeper watch failed ({failed[len('fallback: '):]}), so "
                                        "every injured player beyond the IL slots is held this run (no drops)",
                              "cost_hold": None, "cost_drop": None, "keeper_term": None, "keep_rank": None,
                              "keep_chance": None, "little_left": None, "carried_out": True, "rule": failed})
            continue
        d = idr.decide(m, cand[n], stakes, keep, cfg, n in joining)
        decisions.append({"player": n, "action": d.action, "reason": d.reason,
                          "cost_hold": round(d.cost_hold, 6), "cost_drop": round(d.cost_drop, 6),
                          "keeper_term": round(d.keeper_term, 6), "keep_rank": d.keep_rank,
                          "keep_chance": d.keep_chance, "little_left": d.little_left,
                          "carried_out": d.action == idr.HOLD})
        if d.action == idr.DROP:
            wants.append((-(d.cost_hold - d.cost_drop), n))
    # a drop needs an add for his stand-in, after the placements and open spots
    left = (rules["add_budget"] if budget is None else budget) - (rules["active_spots"] - (len(s["active"]) - len(placed)
                                                           + len(displaced)))
    to_drop = []
    for _edge, n in sorted(wants):
        row = next(r for r in decisions if r["player"] == n)
        if no_standins:
            row["carried_out"], row["reason"] = False, row["reason"] + "; held: no stand-ins in this plan"
        elif left > 0:
            to_drop.append(n)
            row["carried_out"] = True
            left -= 1
        else:
            row["carried_out"], row["reason"] = False, row["reason"] + "; held: no add left this week"
    return placed, displaced, decisions, to_drop


def window_adds(rules: dict, week: int, start_week: int, start_adds_used: dict, manager: str) -> int:
    """The adds `manager` has at `week`'s window for the plan's stand-ins: weekly_add_budget, less, at
    an OPEN start window only (44b s.2), the adds already counted in the start week (start_adds_used).
    THE ONE BUDGET RULE: build's step 3 reads it, and so does a trade's fill (G2b, gm_trade_choice:
    the free agent the engine adds in place of an open spot's stand-in uses one of these)."""
    return max(0, int(rules["add_budget"]) - (int((start_adds_used or {}).get(manager, 0))
                                              if int(week) == int(start_week) else 0))


class WindowMemo:
    """THE ROSTER PLAN, CACHED BY ITS REAL INPUTS (H53 F1, EN1 12-17). Advice
    rebuilds the plan for every priced move; a move changes one team, so most of
    a rebuild's windows are ones an earlier build already played. build() asks
    here before it plays (week, manager) and reuses the stored window only when
    EVERYTHING that window reads is the same:
      - the arguments fixed for the run, by object (players, statuses, rules,
        windows, drops) or by value (start_week, open_day, standin_gp,
        assume_healthy, no_standins, start_adds_used, the managers): table();
      - the manager as the window opens: his active and IL players in order, his
        stand-ins (each one's projection, not only his name), his open-spot
        count and the players who joined by a known move;
      - his known entry at the window, and the note of a claim carried into it;
      - the replacement level, when the window read it (the pool as the window
        opens is everyone's rosters, so this is the one way another team's move
        reaches him).
    The stored window is what the code below computed, so a plan is the same
    with a memo or without one (tests/test_en1_engine_cleanups.py). Never
    stored: a window with an il_hold (it can carry claims to a later window),
    and one whose evaluation raised or recorded a fallback note (a later build
    raises, or says so, again)."""

    def __init__(self):
        self._tables = {}
        self.hits = self.misses = 0

    def table(self, **fixed) -> "_WindowTable":
        """The store for these fixed arguments. The objects are kept alive with
        the table, so an id here is never another object's."""
        by_id = ("players", "statuses", "rules", "windows", "drops")
        key = tuple(id(fixed[k]) for k in by_id) + (
            json.dumps({str(m): int(n) for m, n in (fixed["start_adds_used"] or {}).items()}, sort_keys=True),
            int(fixed["start_week"]), fixed["open_day"], fixed["standin_gp"], bool(fixed["assume_healthy"]),
            frozenset(fixed["no_standins"]), tuple(fixed["managers"]), bool(fixed.get("real")))
        hit = self._tables.get(key)
        if hit is None:
            hit = self._tables[key] = _WindowTable(self, [fixed[k] for k in by_id])
        return hit


class _WindowTable:
    """WindowMemo's store for one set of fixed arguments."""

    def __init__(self, memo: WindowMemo, held: list):
        self._memo, self._held = memo, held
        self._windows, self._pools, self._tags = {}, {}, None

    def tags(self, make):
        """The tag index (the statuses are one of the table's fixed arguments)."""
        if self._tags is None:
            self._tags = make()
        return self._tags

    def pool(self, week: int, rostered: frozenset, make) -> list:
        """_pool_at_open's answer, by the week and who is rostered as it opens."""
        key = (int(week), rostered)
        if key not in self._pools:
            self._pools[key] = make()
        return self._pools[key]

    @staticmethod
    def key(week, manager, s: dict, entry, carried, extra: dict, stays_open: bool = False):
        """What the window reads of the manager; None when it is never stored."""
        if entry and entry.get("il_hold"):
            return None
        sig = tuple((n, p.nba_team, tuple(p.positions), p.projected_fppg, p.projected_gp)
                    for n, p in ((n, extra.get(n)) for n in s["active"] + s["il"]) if p is not None)
        return (int(week), manager, tuple(s["active"]), tuple(s["il"]), frozenset(s["standins"]), sig,
                int(s["open_count"]), frozenset(s["joined"]), json.dumps(entry, sort_keys=True),
                json.dumps(carried, sort_keys=True), bool(stays_open))

    def get(self, key, level_now):
        """(the manager's state after the window, its plan entry, the stand-ins
        made), or None. level_now is asked only when the stored window asked it."""
        by_level = self._windows.get(key) if key is not None else None
        if by_level is not None:
            hit = by_level.get(None)
            if hit is None:
                hit = by_level.get(level_now())
            if hit is not None:
                self._memo.hits += 1
                return hit
        self._memo.misses += 1
        return None

    def put(self, key, level, s: dict, entry: dict) -> None:
        if key is not None:
            self._windows.setdefault(key, {})[level] = (_copy_state(s), _copy_entry(entry))


def _copy_state(s: dict) -> dict:
    return {"active": list(s["active"]), "il": list(s["il"]), "standins": set(s["standins"]),
            "open_count": int(s["open_count"]), "joined": set(s["joined"])}


def _copy_entry(v: dict) -> dict:
    """A plan entry no other plan shares a list or a record with."""
    one = lambda x: dict(x) if isinstance(x, dict) else x                       # noqa: E731
    return {k: ([one(x) for x in y] if isinstance(y, list) else one(y)) for k, y in v.items()}


def build(*, start_week: int, il_slots: dict, rosters: dict, windows: list, players,
          statuses: dict, rules: dict, standin_gp: float, order: list = None,
          assume_healthy: bool = False, no_standins=frozenset(), drops: DropContext = None,
          known: dict = None, open_day: date = None, start_adds_used: dict = None,
          memo: WindowMemo = None, real: dict = None, open_through: dict = None) -> dict:
    """{week: {manager: {"active", "il", "added", "dropped", "waiting", "standins",
    "decisions"}}}
    from start_week (the IL file's week, locked) through the last window.

    rosters:    {manager: [names]} -- ROSTERS.json, the spelling the roster uses
    windows:    [(week, window day)] for every week after start_week, in order
    players:    a PlayerIndex {name: PlayerProjection} over every rostered and
                PLAYERLIST player (override fields, effective_fppg)
    statuses:   {name: Yahoo tag} as of the run, for every player who can be in
                the pool: rostered players (a drop rejoins it) AND free agents.
                A pool player with no tag RAISES (UntaggedPoolPlayer) unless
                assume_healthy -- a run explicitly priced without tags.
    standin_gp: a stand-in's projected GP (the durability prior's median_gp)
    no_standins: managers who add NO stand-ins -- their open spots stay empty.
                Never the build's plan: the counterfactual the money section
                states ("without his replacement-level pickups"). Default
                empty, so every plan the engine plays is unchanged.
    order:      ignored by the result -- kept so a test can hand in any order
                and show the plan does not move
    drops:      the injured-drop decision's inputs (DropContext), used only when
                a team's injured outnumber its IL slots; None then RAISES.
    known:      the move ledger's pending moves (step 2, "on" mode only;
                move_ledger.known_moves): {window week: {manager: {"il_place",
                "drop", "add", "il_activate"}}}. Each is a KNOWN pickup: applied at
                its window before the plan's own moves (IL placements, drops,
                adds, then drops of a player who joins in that window -- rule 12 --
                then activations, then "add_il": a free agent added straight into
                an open IL slot, no drop -- AR3), the added player by name, never a stand-in,
                and using none of that window's stand-in budget (the claim used
                its claim week's, rule 7). A window at or before start_week (the
                Monday's own window, still open) is applied to the start. A part
                that cannot apply (a player not where it says) RAISES: the ledger
                checked it, so the rosters moved under it. None: no known moves
                (shadow mode, and every plan before step 2) -- the plan is
                unchanged. 4c3: an entry may also carry "il_hold": [names],
                IL occupants the manager keeps in their slots at that window
                (rule 3: legal, and the team then makes no move there at all:
                nothing is activated, dropped, placed or added for him). Only
                advice's do-nothing pricing of the activation step uses it; the
                ledger never writes it. "held" in the week's entry records it.
                Advice goals (11-25): an entry may also carry "il_keep": [names],
                mid-week returners whose 44b s.4 decision (activate now or keep
                in IL to the next window) was made ONCE, on the plan as it
                stands, as "keep": a move advice prices holds that decision
                fixed instead of re-deciding it on the roster after the move
                (a move must not flip it and add an activation drop no step
                priced or shows). Each must be in an IL slot there, a mid-week
                returner the window would otherwise measure; anything else
                RAISES. Only advice writes it; the ledger never does. The
                week's "midweek" record marks each as {"activate": false,
                "kept": true}.
                H55 (claude/HANDOFF_AB1_ADVICE_BATCH_2026-12-07.md s.1):
                an "il_hold" BLOCKS the window (rule 3) only when a held
                player is healthy there: at the open start window, tagged
                outside roster_moves.il_eligible_tags today (Yahoo enforces
                today's tag); at a later window, available on its day by the
                plan (roster_plan._available_from: back). A held player still
                IL-eligible there (a Q/D returner at the open window; one out
                on a later window's day) blocks nothing. At a BLOCKING hold
                the manager's other known moves at that window (the ledger's
                pending claims) are NOT applied: they carry to the plan's
                next window (LEAGUE_RULES rule 16, S6), where they apply
                first like any known move ("carried" in both weeks' entries;
                "carried_off" when no window is left). At a hold that
                blocks nothing they apply as before. Either way nothing
                else is done for him at a held window (do nothing).
                "il_stay": [names] (H55, the fourth option): IL occupants
                kept in their slots at the OPEN start window only, each
                tagged IL-eligible today, so the window is not blocked: the
                rest of the window runs as ever (known moves, other
                activations, placements, stand-ins); only these stay in IL.
                Anything else RAISES. "stayed" records it.
                "il_early": [names] (H55, early activation): mid-week
                returners activated AT this window instead of measured (44b
                s.4's decision forced to "activate"), the one activation
                rule dropping for them. Each must be a mid-week returner in
                an IL slot there; otherwise RAISES. The "midweek" record
                marks each {"activate": true, "forced": true}. Only advice
                writes il_stay and il_early.
    open_day:   44b s.2 -- the start week's window day when that window is
                still OPEN (the window day itself, before price_lock.window_close;
                for_run decides). The start week is then a window like any later
                one: the ledger's known moves for it first, then steps 1-3, its
                stand-ins within the week's remaining adds (budget minus
                start_adds_used[manager]: the adds already counted in the start week).
                IL placement there needs the tag now (rule 2: Yahoo enforces
                today's tag, which is known), not entry-as-O; and an IL
                occupant with no injury entry tagged O/OFS today stays in IL
                there (44c), where a later window would bring him back. None: the start
                week is locked as the IL file says (every run after the close).
    real:       AP1 (real_plans(); the module's REAL PLANS): not None plays its two
                window rules. None (apply "off", and every caller that doesn't
                say): the plan as ever.
    open_through: AP1: {manager: week} -- no stand-in for him at any window through
                that week; "open" in his entry there is his empty active spots.
                Needs `real`.
    memo:       a WindowMemo (H53 F1): windows an earlier build of this run already
                played on the same inputs are reused. The plan is the same with it
                or without it; None plays every window.
    "added" is the stand-ins added that week, "standins" their projections,
    "waiting" the open spots the add budget left for the next window,
    "decisions" each injured-drop decision that week (player, action, why,
    the costs, whether a drop was carried out), or the bootstrap note.
    Raises rather than guess: an over-full start, a pool too small for
    replacement_rank, two stand-ins with one name."""
    from .data_loader import PlayerIndex
    managers = _canonical(list(order or rosters))
    open_through = {str(m): int(w) for m, w in (open_through or {}).items()}
    if open_through and real is None:
        raise ValueError("open_through needs real plans (config real_plans.apply \"on\")")
    extra = {}                                  # every stand-in made so far

    def P(name):
        return extra.get(name) or players.get(name)

    table = None if memo is None else memo.table(
        players=players, statuses=statuses, rules=rules, windows=windows, drops=drops, start_week=start_week,
        open_day=open_day, standin_gp=standin_gp, assume_healthy=assume_healthy, no_standins=no_standins,
        start_adds_used=start_adds_used, managers=managers, real=real)

    def index_tags():
        return PlayerIndex({str(n): str(t).upper() for n, t in (statuses or {}).items()})
    tag_idx = index_tags() if table is None else table.tags(index_tags)

    state = {}
    for m in managers:
        il = list((il_slots or {}).get(m, []))
        roster_idx = PlayerIndex({n: n for n in rosters.get(m, [])})
        il = [roster_idx.get(n) for n in il]
        active = [n for n in rosters.get(m, []) if n not in il]
        if len(active) > rules["active_spots"]:
            raise ValueError(f"{m} has {len(active)} active players at week {start_week}, "
                             f"more than {rules['active_spots']}: ROSTERS.json and the IL file disagree")
        if len(il) > rules["il_slots"]:
            raise ValueError(f"{m} has {len(il)} players in IL slots, more than {rules['il_slots']}")
        state[m] = {"active": active, "il": il, "standins": set(), "open_count": 0, "joined": set()}
    known = {int(w): v for w, v in (known or {}).items()}
    carried_note = {}                           # H55: (week, manager) -> where a carried claim came from
    start_known = {}
    # an open start window applies its own known moves inside the loop (step 0)
    upto = int(start_week) - 1 if open_day is not None else int(start_week)
    for w in sorted(w for w in known if w <= upto):
        for m, mv in known[w].items():
            if mv.get("il_hold") or mv.get("il_keep") or mv.get("il_stay") or mv.get("il_early"):
                raise ValueError(f"week {w}: il_hold/il_keep/il_stay/il_early for {m} at a locked window (at or "
                                 f"before the start week {start_week}): nothing can be held or activated there")
            start_known.setdefault(m, []).extend(_apply_known(state, m, mv, w, players, rules))
    plan = {int(start_week): {m: {"active": sorted(state[m]["active"]), "il": sorted(state[m]["il"]),
                                   "added": [], "dropped": [], "waiting": 0, "standins": {},
                                   "decisions": [], **({"known": start_known[m]} if m in start_known else {})}
                              for m in managers}}
    windows = ([(int(start_week), open_day)] if open_day is not None else []) + \
        [(int(w), d) for w, d in windows if int(w) > int(start_week)]
    day_of = {int(w): d for w, d in windows}
    first_window = windows[0][0] if windows else None

    def week_end(w):
        nxt = day_of.get(int(w) + 1)
        return nxt - timedelta(days=1) if nxt is not None else day_of[int(w)] + timedelta(days=6)

    for week, day in windows:
        week = int(week)
        tag_now = week == int(start_week)              # the open window: today's tag is known
        # The pool as the window opens -- its rostered set snapshot before any
        # manager moves; read only if somebody needs a stand-in (then it must
        # be deep enough, and every player in it tagged).
        at_open = [n for s in state.values() for n in s["active"] + s["il"] if n not in s["standins"]]
        k = rules["replacement_rank"]
        cache = {}

        def level_now(at_open=at_open, week=week, day=day, cache=cache):
            if "pool" not in cache:
                def make():
                    return _pool_at_open(PlayerIndex({n: n for n in at_open}), players, week, day,
                                         first_window, tag_idx, assume_healthy)
                cache["pool"] = make() if table is None else table.pool(week, frozenset(at_open), make)
            pool = cache["pool"]
            if len(pool) < k:
                raise ValueError(f"week {week}: only {len(pool)} free agents in the pool, "
                                 f"fewer than replacement_rank {k}")
            return -pool[k - 1][0], pool[k - 1][1]
        out_week = {}
        for m in managers:
            s = state[m]
            stays_open = m in open_through and week <= open_through[m]        # AP1: no stand-in here
            unfilled = m in no_standins or stays_open
            # H53 F1: a window an earlier build played on these very inputs (WindowMemo)
            key = None if table is None else table.key(week, m, s, known.get(week, {}).get(m),
                                                       carried_note.get((week, m)), extra, stays_open)
            hit = None if table is None else table.get(key, level_now)
            if hit is not None:
                state[m], out_week[m] = _copy_state(hit[0]), _copy_entry(hit[1])
                carried_note.pop((week, m), None)
                for nm, p in out_week[m]["standins"].items():
                    if nm in extra:
                        raise ValueError(f"week {week}: two stand-ins named {nm!r}")
                    extra[nm] = p
                continue
            asked, notes_before = [], len(_NOTES)

            def level_asked(level_now=level_now, asked=asked):
                asked[:] = [level_now()]
                return asked[0]
            added, dropped, made = [], [], {}
            # the week's adds left (44b s.2: an open start window counts what is used)
            budget = window_adds(rules, week, start_week, start_adds_used, m)
            # 4c3: "il_hold" -- the manager leaves these IL occupants in their slots at this
            # window and makes no move of his own. Advice's do-nothing alternative to the
            # activation step: nobody is activated, dropped, placed or added here.
            # H55: it BLOCKS the window (rule 3) only when a held player is healthy here
            # (_hold_blocks); then the ledger's known moves carry to the next window (rule 16)
            entry = known.get(week, {}).get(m) or {}
            hold = list(entry.get("il_hold") or [])
            blocking = []
            if hold:
                gone = [n for n in hold if n not in s["il"]]
                if gone:
                    raise ValueError(f"week {week}: il_hold {gone} for {m}, who is not in an IL slot "
                                     f"(IL {sorted(s['il'])})")
                if entry.get("il_stay") or entry.get("il_early"):
                    raise ValueError(f"week {week}: il_hold with il_stay/il_early for {m}: one IL decision")
                blocking = [n for n in hold if _hold_blocks(P(n), tag_idx.get(n), week, day, tag_now, rules)]
            carried_in = carried_note.pop((week, m), None)
            if blocking and _ledger_parts(entry):
                nxt = next((int(w) for w, _d in windows if int(w) > week), None)
                parts = _ledger_parts(entry)
                note = {"from_week": week, "blocked_by": sorted(blocking), "parts": parts}
                if nxt is None:
                    note["carried_off"] = True             # no window left this season
                else:
                    tgt = dict(known.get(nxt, {}))
                    tgt[m] = _merge_parts(tgt.get(m), parts)
                    known[nxt] = tgt                       # a copy: the caller's dicts are never touched
                    carried_note[(nxt, m)] = {"from_week": week, "blocked_by": sorted(blocking)}
                known_here = None
            else:
                note = None
                # 0. the ledger's known moves for this window (on mode only)
                known_here = (_apply_known(state, m, entry, week, players, rules)
                              if m in known.get(week, {}) else None)
            if hold:
                out_week[m] = {"active": sorted(s["active"]), "il": sorted(s["il"]), "added": [],
                               "dropped": [], "waiting": max(0, rules["active_spots"] - len(s["active"])),
                               "standins": {}, "decisions": [], "activated": [], "activation_drops": [],
                               "activation_detail": [], "held": sorted(hold), "blocks": bool(blocking)}
                if known_here is not None:
                    out_week[m]["known"] = known_here
                if note is not None:
                    out_week[m]["carried"] = note
                if carried_in is not None:
                    out_week[m]["carried_in"] = carried_in
                if stays_open:
                    out_week[m]["open"] = max(0, rules["active_spots"] - len(s["active"]))
                continue
            # H55, the fourth option: "il_stay" keeps these IL-eligible occupants in IL at the
            # OPEN window; the window is not blocked, so everything else below runs
            stay = list(entry.get("il_stay") or [])
            for n in stay:
                if not tag_now:
                    raise ValueError(f"week {week}: il_stay {n} for {m} at a later window: only the open "
                                     "window's tag is known")
                if n not in s["il"]:
                    raise ValueError(f"week {week}: il_stay {n} for {m}, who is not in an IL slot "
                                     f"(IL {sorted(s['il'])})")
                if not _tag_ok(tag_idx.get(n), rules):
                    raise ValueError(f"week {week}: il_stay {n} for {m}, tagged {tag_idx.get(n)!r}: not "
                                     "IL-eligible today, so keeping him blocks the window (rule 3)")
            early_force = list(entry.get("il_early") or [])
            # 1. activate; over 15, THE ONE ACTIVATION RULE (44a): least
            # long-run value, never a protected player, never a returner.
            # Then (44b s.4) each IL occupant back MID-WEEK this week: activate
            # him now, or keep him in IL until the next window, by the same
            # measure; a tie keeps him in IL. Step 1 runs before steps 2-3, so
            # a slot freed here is open to step 2's placements this window.
            # never undo a known move: a player the ledger (or advice's move) puts in IL at
            # this window stays there this week (rule 5), whatever the plan's availability says
            just_placed = {d[3:] for d in (known_here or []) if d.startswith("IL+")}
            # 44c: at the OPEN window today's tag is known, so an occupant tagged O/OFS today
            # with no injury entry stays in IL (Yahoo allows it); the no-entry rule ("back at
            # the next window") is for later windows, whose tags are not known yet
            held = {n for n in s["il"] if tag_now and _held_by_tag(P(n), tag_idx.get(n), rules)}
            held |= set(stay)                               # H55: kept in IL, the window still open
            back = [n for n in s["il"] if n not in just_placed and n not in held
                    and _available_from(P(n), week, day)]
            for n in back:
                s["il"].remove(n)
                s["active"].append(n)
            act_drops, act_detail, rule, swapped = [], [], None, []
            if real is not None and len(s["active"]) > rules["active_spots"]:
                # AP1: a player out all week takes a freed slot before anyone is dropped
                swapped += _place_first(s, P, tag_idx, week, tag_now, rules, back)
            over = len(s["active"]) - rules["active_spots"]
            if over > 0:
                act_drops, act_detail, rule = _activation(m, week, s, back, over, P, drops, managers)
                for n in act_drops:
                    s["active"].remove(n)
                    dropped.append(n)
            early = []
            keep = list((known.get(week, {}).get(m) or {}).get("il_keep") or [])
            for n in keep:
                if n not in s["il"] or n in just_placed or not _back_midweek(P(n), week, day, week_end(week)):
                    raise ValueError(f"week {week}: il_keep {n} for {m}, who is not a mid-week returner in "
                                     f"an IL slot there (IL {sorted(s['il'])})")
                early.append({"player": n, "activate": False, "kept": True,
                              "why": "kept in IL: the decision made on the plan as it stands (il_keep)"})
            for n in early_force:
                if (n not in s["il"] or n in just_placed or n in keep or n in stay
                        or not _back_midweek(P(n), week, day, week_end(week))):
                    raise ValueError(f"week {week}: il_early {n} for {m}, who is not a mid-week returner in "
                                     f"an IL slot there (IL {sorted(s['il'])})")
            for n in sorted((x for x in s["il"] if x not in just_placed and x not in keep and x not in stay
                             and _back_midweek(P(x), week, day, week_end(week))),
                            key=lambda x: (_return_date(P(x)), x)):
                into = None
                if real is not None and len(s["active"]) >= rules["active_spots"]:
                    # AP1: his freed slot takes a player out all week before anyone is dropped for him
                    into = next(iter(_out_for_il(s, P, tag_idx, week, tag_now, rules, back)), None)
                go, why, d_drops, d_detail, stats = _midweek(m, week, s, n, P, drops, managers, day_of,
                                                             rules, force=n in early_force, into=into)
                early.append({"player": n, "activate": go, "why": why, **stats})
                if go:
                    s["il"].remove(n)
                    s["active"].append(n)
                    back.append(n)
                    if into is not None:
                        s["active"].remove(into)
                        s["il"].append(into)
                        swapped.append(into)
                    act_drops += d_drops
                    act_detail += d_detail
                    for x in d_drops:
                        s["active"].remove(x)
                        dropped.append(x)
            # 2. place on IL: an override that has him out all week makes him O
            displaced, decisions, to_drop = [], [], []
            if "O" not in rules["il_eligible_tags"]:
                placed = []
            else:
                out = _out_for_il(s, P, tag_idx, week, tag_now, rules)
                contested = list(s["il"]) + out
                note = None
                if len(contested) > rules["il_slots"]:
                    if drops is None:
                        raise ValueError(
                            f"week {week}: {m} has {len(contested)} injured players for "
                            f"{rules['il_slots']} IL slots ({', '.join(contested)}): a hold-or-drop "
                            "decision is needed and the plan was given no DropContext")
                    note = drops.note()
                    if note is not None:
                        decisions.append({"bootstrap": note, "players": sorted(contested)})
                if len(contested) <= rules["il_slots"] or note is not None:
                    placed = out[:max(0, rules["il_slots"] - len(s["il"]))]
                else:
                    placed, displaced, decisions, to_drop = _decide_window(
                        m, week, s, out, P, drops, day_of, level_asked, standin_gp, rules,
                        unfilled, budget, later_first=real is not None)
            for n in placed:
                s["active"].remove(n)
                s["il"].append(n)
            for n in displaced:
                s["il"].remove(n)
                s["active"].append(n)
            for n in to_drop:
                s["active"].remove(n)
                dropped.append(n)
            # 3. fill every empty active spot, up to the add budget: first a
            # stand-in for each IL placement (his positions and team) that
            # opened a spot, then one for each injured player dropped, then
            # one per remaining open spot (the rank-th free agent's). Spots
            # the budget cannot reach wait for the next window -- the
            # league's rule, not an error. (A drop is made only when an add
            # is left for his stand-in: _decide_window.)
            need = 0 if unfilled else rules["active_spots"] - len(s["active"])
            # With no add left this week nothing can be added: his open spots
            # wait (the league's rule) and the pool is not read.
            unreached = need if budget <= 0 else 0
            need -= unreached
            if need:
                level, rank_name = level_asked()
                if standin_gp is None:
                    raise ValueError(f"week {week}: {m} needs a stand-in and there is no "
                                     "median GP to give him")
            covers = list(placed)[:min(need, max(0, len(placed) - len(displaced)))]
            names = []
            for n in covers:
                names.append((f"Replacement for {n} ({level:.1f})", P(n)))
            for n in to_drop[:max(0, need - len(covers))]:
                names.append((f"Replacement for dropped {n} ({level:.1f})", P(n)))
            for _ in range(need - len(names)):
                s["open_count"] += 1
                names.append((f"Replacement for open spot {s['open_count']}, {m} ({level:.1f})",
                              players.get(rank_name)))
            take = names[:budget]
            if len(take) < len(names):
                s["open_count"] -= sum(1 for nm, _ in names[len(take):] if "open spot" in nm)
            for nm, like in take:
                if nm in extra:
                    raise ValueError(f"week {week}: two stand-ins named {nm!r}")
                extra[nm] = made[nm] = standin(nm, like, level, standin_gp)
                s["active"].append(nm)
                s["standins"].add(nm)
                added.append(nm)
            assert len(s["active"]) <= rules["active_spots"] and len(s["il"]) <= rules["il_slots"]
            out_week[m] = {"active": sorted(s["active"]), "il": sorted(s["il"]), "added": added,
                           "dropped": dropped, "waiting": len(names) - len(take) + unreached, "standins": made,
                           "decisions": decisions, "activated": sorted(back),
                           "activation_drops": act_drops, "activation_detail": act_detail}
            if swapped:
                # the hurt players in a returner's slot (advice_v2.activation_step's "place"), not step 2's
                out_week[m]["swapped"] = swapped
            if stays_open:
                out_week[m]["open"] = max(0, rules["active_spots"] - len(s["active"]))
            if early:
                out_week[m]["midweek"] = early
            if rule is not None:
                out_week[m]["activation_rule"] = rule
            if known_here is not None:
                out_week[m]["known"] = known_here
            if stay:
                out_week[m]["stayed"] = sorted(stay)
            if carried_in is not None:
                out_week[m]["carried_in"] = carried_in
            if table is not None and len(_NOTES) == notes_before:
                table.put(key, asked[0] if asked else None, s, out_week[m])
        plan[week] = out_week
    return plan


def _out_for_il(s, P, tag_idx, week, tag_now: bool, rules, but=()) -> list:
    """The active players step 2 places on IL at `week`'s window: out for the
    whole week by their entry, and at the open window tagged IL-eligible today
    (rule 2). The later return first, ties by name. but: names never placed."""
    return sorted(sorted(n for n in s["active"] if n not in set(but) and out_all_week(P(n), week)
                         and (not tag_now or _tag_ok(tag_idx.get(n), rules))),
                  key=lambda n: _return_order(P(n)), reverse=True)


def _place_first(s, P, tag_idx, week, tag_now: bool, rules, back) -> list:
    """AP1 (GD1 s.5.3): the players out all week go into the IL slots open after
    the activations, the later returner first -- what step 2 would do, before
    step 1 drops anyone. No more than the slots hold (step 2 decides the rest).
    Returns who went in."""
    if "O" not in rules["il_eligible_tags"]:
        return []
    put = _out_for_il(s, P, tag_idx, week, tag_now, rules, back)[:max(0, rules["il_slots"] - len(s["il"]))]
    for n in put:
        s["active"].remove(n)
        s["il"].append(n)
    return put


def _activation(m, week, s, back, over, P, drops, managers) -> tuple:
    """(drops, detail, rule): step 1's drops through the one rule
    (activation_drops), its inputs from the DropContext: the keep chances
    (protection), the long-run value over longrun_weeks (the season's last
    bracket week in production), the protected count (injured_drop.
    protected_count: the top protected_keepers, the keeper_candidates when the
    team has little left to play for, 44b s.6), the tie band (config), and
    the near-tie escalation (44d: escalation_rules, DropContext.
    longrun_escalated). A
    player's keep chance is his manager's, else another manager's (a player
    traded in carries his, as advice reads them); a player joining by a known
    move has none (never protected, as advice's `joining`); any other real
    player without one RAISES, as advice does. A stand-in has none.
    rule: None for the one rule; "fallback: ..." when the keeper watch failed
    (44b s.3): HEAD's lowest-projection rule for this run, loudly."""
    from .data_loader import PlayerIndex
    from .injured_drop import protected_count
    if drops is None or drops.longrun is None or drops.config is None:
        raise ActivationError(
            f"week {week}: {m} activates {', '.join(back) or 'nobody'} and is {over} over the active "
            "spots; the one activation rule needs a DropContext with config, keep chances and the "
            "long-run value, and the plan was given none")
    try:
        mine = PlayerIndex(dict(drops.keep(m)))
    except KeeperWatchFailed as e:
        _fallback_note(e)
        return _lowest_projected(s["active"], over, P), [], f"fallback: {e}"
    weeks = _longrun_weeks_for(m, week, drops)
    cache = {}

    def anyone():
        if "all" not in cache:
            allk = {}
            for o in managers:
                if o != m:
                    allk.update(dict(drops.keep(o)))
            cache["all"] = PlayerIndex(allk)
        return cache["all"]

    def chance(x):
        if x in s["standins"]:
            return None
        c = mine.get(x)
        if c is None:
            c = anyone().get(x)
        if c is None:
            if x in s["joined"]:
                return None
            raise KeyError(f"week {week}: no keep chance for {x} ({m}); the one activation rule "
                           "protects by keep chance and needs every real player's")
        return float(c)

    if drops.little_left is None:
        # 44c (Nick, 11-13, 44b Q8): raise, don't default to the top 4. Production's
        # DropContext (drop_inputs.context) always has the check; a world built by hand
        # states it (its stakes, or lambda m, w: None for a world that has none)
        raise ActivationError(
            f"week {week}: {m} activates {', '.join(back) or 'nobody'} and the one activation rule "
            "needs the little-left check (DropContext.little_left, 44b s.6: how many keepers are "
            "protected), and the plan was given none")
    little = drops.little_left(m, week)
    n_prot = protected_count(little, drops.config)
    esc = drops.longrun_escalated
    d, det = activation_drops(manager=m, week=week, active=list(s["active"]), il=list(s["il"]),
                              back=list(back), n=over, chance=chance, protected_n=n_prot,
                              value=lambda r: drops.longrun(r, weeks, P), proj=lambda x: _proj(P(x)),
                              band=longrun_rules()["band"],
                              escalate=None if esc is None else (lambda r: esc(r, weeks, P)),
                              escalate_margin=escalation_rules()["margin"])
    for row in det:
        row["protected_n"] = n_prot
    return d, det, None


def _longrun_weeks_for(m, week, drops) -> list:
    if drops.longrun_last is not None:
        return longrun_weeks(week, last_week=int(drops.longrun_last))
    return longrun_weeks(week, drops.stakes(m, week) if drops.note() is None else None)


def _lowest_projected(active, n, P) -> list:
    """HEAD's rule (before 44a), the keeper-watch fallback only: the
    lowest-projected active players, stand-ins included, no protection."""
    act, out = list(active), []
    for _ in range(int(n)):
        low = min(act, key=lambda x: (_proj(P(x)), x))
        act.remove(low)
        out.append(low)
    return out


def _tag_ok(tag, rules) -> bool:
    """Rule 2 at an open window, where today's tag is the window's tag."""
    from .move_ledger import tag_il_eligible
    return tag is not None and tag_il_eligible(tag, rules["il_eligible_tags"])


def _has_entry(p) -> bool:
    """He has an injury entry (INJURY_OVERRIDES) the plan reads: out weeks, a
    return date or week, or an out-from day on his projection."""
    return bool(getattr(p, "out_weeks", None)) or any(
        getattr(p, k, None) is not None for k in ("return_date", "return_week", "out_from"))


def _held_by_tag(p, tag, rules) -> bool:
    """44c (Nick, 11-13, 44b Q3): at the OPEN start window an IL occupant with
    no injury entry, tagged IL-eligible (O/OFS) today, stays in IL there:
    today's tag is known and Yahoo keeps him. With an entry, the entry
    decides, as at every window; Q/D/healthy (or untagged) is activated as
    before."""
    return p is not None and not _has_entry(p) and _tag_ok(tag, rules)


def _back_midweek(p, week, day, end) -> bool:
    """An IL occupant whose return date falls inside this week, after its
    window day (44b s.4): out at the window, back before the next one."""
    if p is None or _out_for_week(p, week):
        return False
    rd = _return_date(p)
    return rd is not None and day < rd <= end


def _midweek(m, week, s, n, P, drops, managers, day_of, rules, force: bool = False, into=None) -> tuple:
    """(activate?, why, drops, detail) for IL occupant `n`, back mid-week
    (44b s.4). A: activate him at this window (he misses the games before his
    return; the one rule drops for him), valued over the long-run weeks from
    this one. B: keep him in IL this week -- this week on the roster as it
    stands -- and activate him at the next window (the one rule dropping for
    him there), valued over A's own horizon from the next week on (the same
    weeks as A; a horizon of this week alone compares this week alone; the
    rule's drop there uses its own measure). A wins only by more than
    the tie band (paired draws); a tie keeps him in IL. A is chosen on the
    active roster's value: what his freed slot is worth to step 2 is not in
    it (step 2 then uses whatever slots are free). With no next window, A is
    valued against B's this week alone. stats (44c): the paired difference's
    gain and SE and its band_margin (how many SEs from the band's edge), for
    the plan's midweek record. A NEAR-TIE (44d: a margin within
    escalation_rules' margin) is re-valued -- A against B on the same rosters
    -- by DropContext.longrun_escalated, and that answer stands: stats then
    say escalated, with both measurements (gain, SE and margin are the
    deciding one's). A near-tie with no escalated measure RAISES."""
    import numpy as np
    if drops is None or drops.longrun is None or drops.config is None:
        raise ActivationError(f"week {week}: {m}'s {n} is back mid-week and the plan has no "
                              "DropContext to value activating him now against waiting")
    act_a = list(s["active"]) + [n]
    over = over_b = max(0, len(act_a) - int(rules["active_spots"]))
    probe = {"active": act_a, "il": [x for x in s["il"] if x != n], "standins": s["standins"],
             "joined": s["joined"]}
    probe_a = probe
    if into is not None:
        # AP1: `into` (out all week) takes the slot n frees, so A drops one fewer. He stays on the
        # roster A is valued on: he plays nothing while out and comes back at a later window
        over = max(0, over - 1)
        probe_a = {**probe, "active": [x for x in act_a if x != into], "il": probe["il"] + [into]}
    d_a, det_a, rule = _activation(m, week, probe_a, [n], over, P, drops, managers) if over else ([], [], None)
    if force:
        # H55: advice's early-activation step (il_early): the decision is given, not measured;
        # the one rule still decides the drop
        if rule is not None:
            raise ActivationError(f"week {week}: {m}'s early activation of {n} needs a drop and the keeper "
                                  "watch failed (no valuation for the one rule)")
        return True, "activated now: advice's early-activation step (il_early)", d_a, det_a, {"forced": True}
    weeks = _longrun_weeks_for(m, week, drops)
    if rule is not None:                                  # the keeper watch failed: HEAD kept him in IL
        return False, "kept in IL (keeper watch failed: no valuation)", [], [], {}
    roster_a = [x for x in act_a if x not in d_a]
    nxt = int(week) + 1
    later = [w for w in weeks if w > int(week)]          # the same horizon as A's
    roster_b_later = None
    if later and nxt in day_of:
        d_b, _det, _r = _activation(m, nxt, probe, [n], over_b, P, drops, managers) if over_b else ([], [], None)
        roster_b_later = [x for x in act_a if x not in d_b]

    def now_minus_wait(valuer):
        va = _draws(valuer(roster_a, weeks, P))
        vb = _draws(valuer(list(s["active"]), [week], P))
        if roster_b_later is not None:
            vb = vb + _draws(valuer(roster_b_later, later, P))
        return va - vb
    band = longrun_rules()["band"]

    def measure(diff):
        gain, margin = float(np.mean(diff)), band_margin(diff, band)
        return {"gain": round(gain, 3), "se": round(paired_se(diff), 3),
                "margin": None if margin is None else round(margin, 2),
                "activate": gain > 0 and not within_band(diff, band), "sims": len(diff)}
    diff = now_minus_wait(drops.longrun)
    first = measure(diff)
    r, extra = first, {"escalated": False}
    if _near(band_margin(diff, band), escalation_rules()["margin"]):
        if drops.longrun_escalated is None:
            raise ActivationError(
                f"week {week}: {m}'s mid-week returner {n} is a near-tie ({first['margin']} SE from the "
                "band's edge) and the plan has no escalated long-run value to re-decide it on "
                "(DropContext.longrun_escalated)")
        diff = now_minus_wait(drops.longrun_escalated)
        r = measure(diff)
        extra = {"escalated": True, "measurements": [first, r]}
    go = r["activate"]
    why = (f"{'activated now' if go else 'kept in IL'}: now minus wait {r['gain']:+.1f} pts "
           f"(SE {r['se']:.1f}, band {band:g}"
           + (f"; a near-tie at {first['sims']} sims ({first['gain']:+.1f}, SE {first['se']:.1f}), "
              f"decided at {r['sims']}" if extra["escalated"] else "") + ")")
    stats = {"gain": r["gain"], "se": r["se"], "margin": r["margin"], **extra}
    return go, why, (d_a if go else []), (det_a if go else []), stats


LEDGER_PARTS = ("il_place", "drop", "add", "il_activate", "add_il")


def _ledger_parts(entry: dict) -> dict:
    """A known entry's ledger parts (what _apply_known applies), without
    advice's IL keys (il_hold, il_keep, il_stay, il_early); {} when none."""
    return {k: list(entry.get(k) or []) for k in LEDGER_PARTS if entry.get(k)}


def _merge_parts(e: Optional[dict], parts: dict) -> dict:
    """e (a known entry, or None) with `parts` appended: a new dict."""
    out = {k: list(v) if isinstance(v, list) else v for k, v in (e or {}).items()}
    for k in ("il_place", "drop", "add", "il_activate"):
        out.setdefault(k, [])
    for k, v in parts.items():
        out[k] = list(out.get(k) or []) + list(v)
    return out


def _hold_blocks(p, tag, week, day, tag_now: bool, rules: dict) -> bool:
    """H55, rule 3: whether keeping this IL occupant in his slot at the window
    blocks the team's moves there -- he is healthy there. At the open start
    window Yahoo enforces TODAY's tag: blocks unless it is IL-eligible
    (roster_moves.il_eligible_tags: O, OFS, Q, D). At a later window the tag
    is not known: he blocks when the plan has him available on the window's
    day (_available_from: back), and not while an entry still has him out."""
    if tag_now:
        return not _tag_ok(tag, rules)
    return _available_from(p, week, day)


def _apply_known(state: dict, m: str, mv: dict, week: int, players, rules: dict) -> list:
    """Apply one manager's known ledger moves at a window (build's `known`),
    in the checklist's order. Returns what was done, for the plan's record."""
    from .data_loader import PlayerIndex
    if m not in state:
        raise ValueError(f"week {week}: the ledger has moves for {m!r}, who has no roster")
    s = state[m]
    done = []

    def where(n):
        for lst in ("active", "il"):
            hit = PlayerIndex({x: x for x in s[lst]}).get(n)
            if hit is not None:
                return lst, hit
        return None, None

    adds = [a for a in mv.get("add") or []]
    for n in mv.get("il_place") or []:
        lst, hit = where(n)
        if lst != "active":
            raise ValueError(f"week {week}: ledger IL+{n} for {m}, who is not in his active roster")
        s["active"].remove(hit); s["il"].append(hit); done.append(f"IL+{hit}")
    later = []
    for n in mv.get("drop") or []:
        lst, hit = where(n)
        if lst is None:
            if PlayerIndex({a: a for a in adds}).get(n) is not None:
                later.append(n)                       # rule 12: he joins first, then leaves
                continue
            raise ValueError(f"week {week}: ledger -{n} for {m}, who is not on his roster")
        s[lst].remove(hit); done.append(f"-{hit}")
    for n in adds:
        p = players.get(n)
        if p is None:
            raise ValueError(f"week {week}: ledger +{n} for {m} has no projection (not in PLAYERLIST)")
        key = players.canonical(n) or n
        if where(key)[0] is not None:
            raise ValueError(f"week {week}: ledger +{n} for {m}, who already has him")
        s["active"].append(key); s.setdefault("joined", set()).add(key); done.append(f"+{key}")
    for n in later:
        lst, hit = where(n)
        s[lst].remove(hit); done.append(f"-{hit} (joined and dropped, rule 12)")
    for n in mv.get("il_activate") or []:
        lst, hit = where(n)
        if lst != "il":
            raise ValueError(f"week {week}: ledger IL-{n} for {m}, who is not in an IL slot")
        s["il"].remove(hit); s["active"].append(hit); done.append(f"IL-{hit}")
    # AR3 (12-01): an injured free agent added STRAIGHT INTO an open IL slot, no drop (rule 2;
    # rule 15's open-slot claim with the add himself going in). After the activations, so a slot
    # a returner frees is open to him. Recorded as "+X" then "IL+X": build's just_placed keeps him
    # in IL at this window (rule 5) whatever his availability there.
    for n in mv.get("add_il") or []:
        p = players.get(n)
        if p is None:
            raise ValueError(f"week {week}: ledger +{n} (to IL) for {m} has no projection (not in PLAYERLIST)")
        key = players.canonical(n) or n
        if where(key)[0] is not None:
            raise ValueError(f"week {week}: ledger +{n} (to IL) for {m}, who already has him")
        s["il"].append(key); s.setdefault("joined", set()).add(key)
        done.append(f"+{key}"); done.append(f"IL+{key}")
    if len(s["il"]) > rules["il_slots"]:
        raise ValueError(f"week {week}: the ledger leaves {m} with {len(s['il'])} in IL slots")
    return done


# =============================================================================
# one run
# =============================================================================

@dataclass
class Run:
    start_week: int
    plan: dict
    players: object = field(repr=False)
    _weeks: dict = field(default_factory=dict, repr=False)
    standins: dict = field(default_factory=dict, repr=False)
    standin_gp: float = None
    notes: list = field(default_factory=list)
    # build()'s keyword arguments, exactly as for_run passed them: advice v2's
    # title term rebuilds THIS plan with a move added to `known`
    # (advice_v2.PlanSpec), so the advice and the season pass play one plan
    args: dict = field(default_factory=dict, repr=False)
    open_day: date = None          # 44b s.2: the start week's window was open (its day), else None

    def projection(self, name):
        """The projection the plan uses for `name`: a stand-in by exact name,
        else the player index."""
        return self.standins.get(name) or self.players.get(name)

    def il_for(self, week) -> dict:
        w = self.plan.get(int(week))
        return {m: set(v["il"]) for m, v in w.items()} if w else {}


def windows_for(data, start_week: int) -> list:
    """[(week, its first day)] for every fantasy week after start_week. One per
    FANTASY week -- a 14-day week has one window."""
    out = []
    for w in data.schedule.get("weeks", []):
        if int(w["week"]) > int(start_week):
            out.append((int(w["week"]), date.fromisoformat(str(w["start_date"])[:10])))
    return sorted(out)


def standin_gp(data, team_projections) -> float:
    """A stand-in's projected GP: the durability prior's median_gp (Nick
    10-28), so his miss rate is the league median. A world with no snapshot
    (source "") uses each player's own projected GP as his prior; there the
    stand-in takes the median of the rostered players' projected GP, the same
    quantity over the only population that world has."""
    import statistics
    prior = getattr(data, "durability_prior", None)
    if prior is not None and prior.source and prior.median_gp is not None:
        return float(prior.median_gp)
    gps = [float(p.projected_gp) for tp in team_projections.values() for p in tp.players.values()]
    # None: no rostered player to take it from -- build() raises if a
    # stand-in is ever needed, and a world with no rosters never needs one.
    return float(statistics.median(gps)) if gps else None


def window_open(data, start_week: int, now: datetime):
    """The start week's window day when its window is still OPEN at `now`
    (44b s.2): the league day is the week's first day and it is before
    price_lock.window_close -- the close the ledger and the closing line use.
    Else None: the week is locked."""
    from . import price_lock
    wk = next((w for w in (getattr(data, "schedule", None) or {}).get("weeks", [])
               if int(w["week"]) == int(start_week)), None)
    if wk is None:
        return None
    day = date.fromisoformat(str(wk["start_date"])[:10])
    now = price_lock._league(now)
    if now.date() != day:
        return None
    return day if now < price_lock.window_close(day, data.nba_schedule) else None


def start_adds_used(data, base_path, now: datetime, week: int) -> dict:
    """{manager: adds counted in budget week `week` so far}: the ledger's one
    counter (move_ledger.adds_used: Yahoo's adds by their budget week plus the
    week's pending chat claims), as advice reads it. Only for an open window."""
    from . import move_ledger as ml
    world = ml.World.from_base(base_path, now=now, data=data)
    used = ml.adds_used(world, ml.entries(ml.read_rows(base_path)), ml.read_states(base_path), int(week))
    return {m: len(v) for m, v in used.items()}


def for_run(data, team_projections: dict, statuses: dict = None, today: date = None,
            no_standins=frozenset(), now: datetime = None) -> Run:
    """The plan for this run, computed once and cached on `data`. The IL
    state is data.il_slots when the caller set it (a world built in memory),
    else data/IL_SLOTS.json under data.base_path, checked (load_il_slots).
    now: the run's clock (44b s.2: whether the start week's window is still
    open); else data.plan_now (set by the run's pricing entry points), else
    the league clock. An open window plays the start week as a window
    (build's open_day), its stand-ins within the adds the week has left
    (data.start_adds_used when a test world sets it, else the ledger's
    counter)."""
    from .crn import key_string
    from .projections import load_player_projections, populate_actual_stats
    from .data_loader import PlayerIndex
    now = now or getattr(data, "plan_now", None) or _league_now()
    today = today or now.date()
    fa = getattr(statuses, "free_agents", None)
    assume = bool(getattr(statuses, "free_agents_assumed_healthy", False))
    known = getattr(data, "known_moves", None)
    if known is None:
        from . import move_ledger
        # shadow mode: nothing is priced from a pending move (Nick, 11-04)
        known = (move_ledger.known_moves(getattr(data, "base_path", "."))
                 if move_ledger.mode() == "on" else {})
    # AP1: real plans (config; a test world sets data.real_plans), and the pricing that leaves open
    # spots open (gm_trade sets data.open_through; {} for every line and every title pass)
    real = data.__dict__["real_plans"] if "real_plans" in data.__dict__ else real_plans()
    through = dict(getattr(data, "open_through", None) or {})
    fp = key_string(id(team_projections), id(getattr(data, "drop_context", None)),
                    "real", json.dumps(real, sort_keys=True), json.dumps(through, sort_keys=True),
                    "known", json.dumps(known, sort_keys=True),
                    *sorted(f"{k}={v}" for k, v in (statuses or {}).items()),
                    "free_agents", *sorted(f"{k}={v}" for k, v in (fa or {}).items()),
                    f"assumed={assume}", f"fa_fetched={fa is not None}",
                    "no_standins", *sorted(no_standins), "now", now.isoformat())
    cache = data.__dict__.setdefault("_roster_plans", {})
    hit = cache.get(fp)
    if hit is not None and hit[0] is team_projections:
        return hit[1]
    il = getattr(data, "il_slots", None)
    if il is None:
        il = load_il_slots(getattr(data, "base_path", "."), data, today)
    rosters = {m: list(tp.players) for m, tp in team_projections.items()}
    check_against_rosters(il, rosters)
    everyone = {}
    if getattr(data, "playerlist", None) is not None and len(data.playerlist):
        everyone = dict(load_player_projections(data))
        populate_actual_stats(everyone, data)
    for tp in team_projections.values():
        everyone.update(tp.players)            # the rostered objects the run already uses
    players = PlayerIndex(everyone)
    start = int(il["fantasy_week"])
    open_day = window_open(data, start, now)
    used = {}
    if open_day is not None:
        used = getattr(data, "start_adds_used", None)
        if used is None:
            used = start_adds_used(data, getattr(data, "base_path", "."), now, start)
    gp = standin_gp(data, team_projections)
    drops = getattr(data, "drop_context", None)
    if drops is None:
        from .drop_inputs import context
        drops = context(data, getattr(data, "base_path", "."), keep_week=start - 1)
    wins = windows_for(data, start)
    tags = {**dict(fa or {}), **dict(statuses or {})}
    if drops.longrun is None:
        # the one activation rule's measure (44a), one context for the run: the season pass
        # and every advice rebuild of this plan (advice_v2.PlanSpec shares these args) value
        # rosters with it, and share its cache
        from dataclasses import replace
        from .data_loader import CURRENT_SEASON
        span = dict(nba_schedule=getattr(data, "nba_schedule", None),
                    schedule_weeks=(getattr(data, "schedule", None) or {}).get("weeks", []),
                    durability_prior=getattr(data, "durability_prior", None),
                    season=getattr(data, "season", None) or CURRENT_SEASON, statuses=tags,
                    anchor=today, first_week=start if open_day is not None else start + 1,
                    last_week=max([w for w, _d in wins] or [start + 1]))
        lr = LongRun(**span)
        # 44d: the near-tie measure, one context per run beside it -- the same seed and
        # keying at escalated sims; lazy, so a run with no near-tie never builds it
        esc = LongRun(**span, sims=escalation_rules()["sims"], seed=lr.seed)
        drops = replace(drops, longrun=lr.draws, longrun_escalated=esc.draws)
    rl = rules() if real is None else {**rules(), "replacement_rank": int(real["replacement_rank"])}
    args = dict(start_week=start, il_slots=il.get("slots") or {}, rosters=rosters,
                windows=wins, players=players,
                statuses=tags, assume_healthy=assume,
                rules=rl, standin_gp=gp, order=[m for m in pick_order() if m in rosters],
                no_standins=frozenset(no_standins), drops=drops, known=known, open_day=open_day,
                start_adds_used=used, memo=WindowMemo())
    if real is not None:
        args.update(real=real, open_through=through)
    plan = build(**args)
    made = {n: p for w in plan.values() for v in w.values() for n, p in v["standins"].items()}
    notes = list(dict.fromkeys(d["bootstrap"] for w in plan.values() for v in w.values()
                               for d in v["decisions"] if "bootstrap" in d))
    for n in notes:
        if n not in _NOTES:
            print(f"  roster plan: {n}")
        _NOTES.append(n)
    run = Run(start_week=start, plan=plan, players=players, standins=made, standin_gp=gp,
              notes=notes, args=args, open_day=open_day)
    cache[fp] = (team_projections, run)
    return run


def week_rosters(run: Run, team_projections: dict, week: int):
    """(team projections for `week`, {manager: IL names}) -- or the projections
    as given and no mask for a week before the plan starts."""
    from .projections import TeamProjections
    w = run.plan.get(int(week))
    if w is None:
        return team_projections, None
    hit = run._weeks.get(int(week))
    if hit is not None and hit[0] is team_projections:
        return hit[1]
    out = {}
    for m, tp in team_projections.items():
        if m not in w:
            out[m] = tp
            continue
        names = w[m]["active"] + w[m]["il"]
        players = {}
        for n in names:
            p = tp.players.get(n) if n in tp.players else run.projection(n)
            if p is None:
                raise KeyError(f"no projection for {n} ({m}, week {week})")
            players[n] = p
        if set(players) == set(tp.players):
            out[m] = tp                         # unchanged: the same object, the same caches
        else:
            out[m] = TeamProjections(m, players, weekly_std_dev=tp.weekly_std_dev,
                                     weekly_scores=list(tp.weekly_scores or []))
    res = (out, {m: set(v["il"]) for m, v in w.items() if v["il"]})
    run._weeks[int(week)] = (team_projections, res)
    return res


def format_plan(plan: dict) -> list:
    """Short lines, one per change, for a person to read."""
    lines = []
    for week in sorted(plan):
        for m, v in plan[week].items():
            bits = ["IL " + (", ".join(v["il"]) if v["il"] else "empty")]
            if v["added"]:
                bits.append("adds " + ", ".join(v["added"]))
            if v.get("activated"):
                bits.append("activates " + ", ".join(v["activated"])
                            + ("" if not v.get("activation_drops") else
                               " (drops " + ", ".join(v["activation_drops"]) + ")"))
            other = [n for n in v["dropped"] if n not in (v.get("activation_drops") or [])]
            if other:
                bits.append("drops " + ", ".join(other))
            if v.get("waiting"):
                bits.append(f"{v['waiting']} open spot(s) wait for the next window (add budget)")
            for d in v.get("decisions") or []:
                if "bootstrap" in d:
                    bits.append(f"{', '.join(d['players'])}: {d['bootstrap']}")
                else:
                    bits.append(f"{d['player']}: {d['action']}"
                                + ("" if d["carried_out"] else " (held)") + f" -- {d['reason']}")
            prev = plan.get(week - 1, {}).get(m)
            changed = (v["added"] or v["dropped"] or v.get("waiting") or v.get("decisions")
                       or v.get("activated")
                       or (prev is not None and prev["il"] != v["il"]))
            if week == min(plan) or changed:
                lines.append(f"week {week:2d}  {m:8s} " + "; ".join(bits))
    return lines
