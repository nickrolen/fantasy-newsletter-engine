#!/usr/bin/env python3
"""
refresh_lines.py -- B2, the as-of betting line (manual refresh).

    py scripts\\refresh_lines.py [--week N] [--as-of YYYY-MM-DD]

Writes output/live_lines_weekN.json: for each matchup, banked points (from
the local logs, every game before as_of), the simulated remainder, and the
line on banked + remainder. Defaults: as_of = today, week = the fantasy
week containing as_of.

It also keeps output/live_lines_weekN.state.json -- the week's SEED and the
TAG RECORD -- because a live line must only move for a reason:
  - one seed per week, chosen at the first refresh and reused after;
  - a Yahoo tag that is unchanged since the last refresh keeps its original
    anchor (re-anchoring would charge games he already sat twice); a new or
    changed tag is re-anchored at as_of; the output lists which happened.

Refuses (raises) rather than guess:
  - a completed game day missing from the logs   (--allow-missing-days)
  - mid-week with no tag record for the week      (--assume-tags-since-week-start)
  - a different --seed from the week's recorded one (--reseed)
  - a Yahoo fetch that fails                      (--statuses FILE or --no-tags)
  - an OFS tag the overrides file returns          (--allow-season-out-conflict)
Every override used is written into the output's "assumptions".

Each refresh also appends its tag events to output/live_lines_weekN.tag_log.jsonl
(B3): the state file drops a cleared tag and the line's tag_events are
overwritten, so the log is what explains a line's movement afterwards.
The scheduled nightly run is scripts/refresh_service.py, built on prepare()
and price() below.

Starters are legal lineups (A4): PG SG G SF PF F C C UTIL UTIL.
"""

from __future__ import annotations

import argparse
import json
import secrets
import sys
from types import SimpleNamespace
from datetime import date, datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent))

from modules.data_loader import load_all_data, atomic_write_json          # noqa: E402
from modules.league_clock import league_now, league_today                 # noqa: E402
from modules.projections import load_all_team_projections                 # noqa: E402
from modules import simulator_betting as sb                               # noqa: E402
from modules import week_state as ws                                      # noqa: E402
from modules import roster_plan                                           # noqa: E402

CAVEATS = [
    "Team-level noise on the remainder is scaled by sqrt(share of the week's NBA game-days "
    "still to come).",
    "Untagged absences are simulated (the baseline hazard, modules/absence.py) on the "
    "remainder only; banked points already happened.",
]


class PricesLocked(RuntimeError):
    """Games are on (modules/price_lock): nothing was priced or written."""


def waiting_changes(p, key) -> list:
    """What the line on disk lacks: the cache-key parts that differ from the
    line's own key, or why there is nothing to compare. What a locked run
    reports as "N changes waiting"."""
    path = p.out_dir / f"live_lines_week{p.week}.json"
    on_disk = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if on_disk is None:
        return ["no line on disk"]
    if not key["cacheable"]:
        return [key["why_not"] or "the key is not cacheable"]
    parts = (on_disk.get("cache") or {}).get("parts")
    if not parts:
        return ["the line on disk has no cache key (a manual refresh)"]
    # a part only some keys carry (nba_outs, step 3b) counts when it appears or goes
    return ([k for k, v in key["parts"].items() if parts.get(k) != v]
            + [k for k in parts if k not in key["parts"]])


def lock_check(p, key, now=None) -> None:
    """Refuse to price while games are on (modules/price_lock, the one
    place it is decided): raises PricesLocked with the hub's message, or
    TipTimeMissing on a day whose tip times are not all known."""
    from modules import price_lock
    st = price_lock.status(now, p.data.nba_schedule)
    if st["locked"]:
        waiting = waiting_changes(p, key)
        raise PricesLocked(price_lock.lock_message(len(waiting))
                           + f" (first tip {st['first_tip']}; waiting: {', '.join(waiting)})")


class SeedChanged(RuntimeError):
    pass


def _fetch_statuses(base: Path) -> dict:
    try:
        from modules.fetch_injury_statuses import fetch_injury_statuses
    except ImportError as e:
        raise RuntimeError(f"cannot fetch Yahoo tags ({e}); pass --statuses FILE or --no-tags")
    from modules.fetch_injury_statuses import InjuryFetchError
    try:
        statuses = fetch_injury_statuses(oauth_file=str(base / "oauth2.json"), verbose=False)
    except InjuryFetchError as e:
        raise RuntimeError(f"Yahoo injury fetch failed ({e}); pass --statuses FILE or --no-tags")
    if not statuses:
        raise RuntimeError("Yahoo returned no injury statuses; pass --statuses FILE or --no-tags")
    # TO1: an unconfirmed O stands as the cloud's last record has it (unconfirmed_o)
    from modules import unconfirmed_o
    unconfirmed_o.carry_latest(base, statuses)
    return statuses          # a Tags: the free agents ride along for the roster plan


class Prepared(SimpleNamespace):
    """Everything a line is priced from, gathered and checked, nothing written:
    base, data, week, entry, as_of, seed, out_dir, state_path, live, anchors,
    events, assumptions, teams (that week's, under the roster plan), state,
    il_mask, nba_outs, decided (IA1). B3's scheduled service computes its
    cache key from this before deciding whether to price at all.

    A namespace, not a dataclass: this script is also loaded by file path
    (spec_from_file_location, as tests/test_yahoo_tags.py does), and a
    dataclass under `from __future__ import annotations` needs its module in
    sys.modules to resolve its fields."""


def prepare(base_path=".", week=None, as_of=None, seed=None, statuses=None, no_tags=False,
            allow_missing_days=False, assume_tags_since_week_start=False, reseed=False,
            dry_run=False, data=None, allow_season_out_conflict=False,
            fresh_tags=False) -> Prepared:
    """The checks and inputs of a refresh, in the order refresh() has always
    run them; raises exactly where it did. Writes nothing.

    fresh_tags: ignore the week's stored tag record and anchor the given tags
    as a week-opening baseline (the closing line, modules/closing_line: its
    tags are Monday's before the first tip, and a record written later in the
    week must not lend them an anchor). Every other caller leaves it False."""
    base = Path(base_path)
    as_of = as_of or league_today()
    data = data or load_all_data(base, current_week=None)
    week = week or ws.week_for_date(data, as_of)
    entry = ws.week_entry(data, week)
    week_start = date.fromisoformat(str(entry["start_date"])[:10])
    out_dir = base / "output"
    state_path = out_dir / f"live_lines_week{week}.state.json"
    stored = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else None
    assumptions = []

    # --- the week's seed
    if stored is not None and seed is not None and int(seed) != int(stored["seed"]) and not reseed:
        raise SeedChanged(f"week {week} has been priced with seed {stored['seed']}; a new seed moves "
                          "the line for no reason. --reseed to do it anyway.")
    if seed is None:
        seed = int(stored["seed"]) if stored else secrets.randbits(62)
    if stored is not None and int(seed) != int(stored["seed"]):
        assumptions.append(f"RESEEDED: week {week} seed {stored['seed']} -> {seed} (--reseed).")
    if stored is not None and as_of.isoformat() < stored.get("as_of", "") and not dry_run:
        raise RuntimeError(f"the week {week} record is already at {stored['as_of']}, after as_of "
                           f"{as_of}; use --dry-run to price an earlier date")

    # --- tags
    teams = load_all_team_projections(data)
    from modules.fetch_injury_statuses import Tags
    nba_outs = {}
    decided = {}
    confirmed_at = {}               # TO1: a missed-game confirmation's anchor (unconfirmed_o)
    if no_tags:
        live = {}
        plan_tags = Tags.none()
        assumptions.append("NO TAGS: priced without Yahoo injury tags (--no-tags).")
    else:
        live = statuses if statuses is not None else _fetch_statuses(base)
        if not isinstance(live, Tags):
            live = Tags.from_json(live)
        from modules import unconfirmed_o
        confirmed_at = unconfirmed_o.anchor_at(live)
        free_agents = live.free_agents
        # step 3b: the NBA report's Outs ride on the tags (Tags.nba_outs); the
        # dict below keeps only the rostered tags, so they are kept apart here
        nba_outs = dict(live.nba_outs)
        # IA1: the report's verdicts and the live plays entries ride on the tags too
        decided = dict(getattr(live, "decided", None) or {})
        # every tag must land on a rostered player -- never silently dropped
        from modules import absence
        live, _unmatched, _missing = absence.resolve_tags(
            live, [n for tp in teams.values() for n in tp.players])
        # an OFS tag the overrides file returns: refuse, or let the override
        # win and say so in the assumptions (the same escape the weekly build
        # has as --allow-season-out-conflict)
        live, _conflicts = absence.resolve_season_out_conflicts(
            live, {n: p for tp in teams.values() for n, p in tp.players.items()},
            allow_season_out_conflict)
        for c in _conflicts:
            assumptions.append(f"SEASON-OUT OVERRIDDEN: {c['line']} -- {c['resolution']} "
                               "(--allow-season-out-conflict).")
        live = dict(live)
        # The roster plan reads the free agents' tags apart (stand-in level).
        plan_tags = Tags(live, free_agents)
    previous = stored.get("tags") if stored and not fresh_tags else None
    anchors, events, tag_assumptions = ws.reconcile_tags(
        previous, live, as_of, week_start, assume_tags_since_week_start, anchor_at=confirmed_at)
    assumptions += tag_assumptions

    # --- the week's rosters under the league's IL rules (roster_plan): the plan
    # the season pass and the weekly build read, so a live line is that week
    teams, il_mask = roster_plan.week_rosters(roster_plan.for_run(data, teams, plan_tags),
                                              teams, week)

    # --- the played state
    state = ws.week_state(data, week, as_of, teams, allow_missing_days=allow_missing_days)
    assumptions += list(state.assumptions)
    return Prepared(base=base, data=data, week=week, entry=entry, as_of=as_of, seed=int(seed),
                    out_dir=out_dir, state_path=state_path, live=live, anchors=anchors,
                    events=events, assumptions=assumptions, teams=teams, state=state,
                    il_mask=il_mask or {}, nba_outs=nba_outs, decided=decided)


def cache_key(p: Prepared, sims: int) -> dict:
    """B3's cache key for the line `p` would price (week_state.line_cache_key):
    the played state AND every other input -- tags, projections, governing
    overrides, schedule, assumptions, seed, simulation count, engine."""
    from modules import calibration_log as _cal
    return ws.line_cache_key(
        state_hash=p.state.state_hash,
        tags=ws.tags_fingerprint(p.live, p.anchors),
        projections=ws.projections_fingerprint(p.teams),
        overrides=ws.governing_overrides(p.data, p.week, sb.get_dates_in_week(p.entry), p.teams),
        schedule=ws.schedule_fingerprint(p.data, p.entry),
        assumptions=p.assumptions, seed=p.seed, num_simulations=sims,
        engine=_cal.engine_version(p.base),
        il={m: sorted(v) for m, v in sorted((p.il_mask or {}).items())},
        nba_outs=getattr(p, "nba_outs", None) or {},
        decided=getattr(p, "decided", None) or {})


def price(p: Prepared, sims=sb.DEFAULT_NUM_SIMULATIONS, dry_run=False,
          produced_by: str = "refresh_lines (manual)", extra: dict = None,
          key: dict = None) -> dict:
    """Simulate the remainder and, unless dry_run, write the line, the week's
    state, the calibration records and the tag log. `extra` is merged into
    the payload before it is written (B3: the run that produced it, the
    cache key). `key` is cache_key(p, sims) if the caller already has it; it
    is also each calibration record's identity."""
    key = key or cache_key(p, sims)
    res, payload = compute(p, sims, extra, swing=True)
    if not dry_run:
        _write(p, res, payload, sims, key, produced_by)
    return payload


def compute(p: Prepared, sims=sb.DEFAULT_NUM_SIMULATIONS, extra: dict = None, swing: bool = False) -> tuple:
    """(the simulation result, the line's payload): price() without writing.
    The closing line (modules/closing_line) prices through this too.

    swing (BX2, the live line only: price() passes it; the closing line
    doesn't, so its bytes never change): each line also carries "swing",
    night_swing's numbers for both sides from this same run (swing_payload)."""
    data, week, entry, as_of, seed = p.data, p.week, p.entry, p.as_of, p.seed
    live, anchors, events, assumptions = p.live, p.anchors, p.events, list(p.assumptions)
    teams, state, base, out_dir = p.teams, p.state, p.base, p.out_dir
    nba_outs = getattr(p, "nba_outs", None) or {}
    decided = getattr(p, "decided", None) or {}
    res = sb.simulate_week_remainder(data, teams, entry, state, seed, sims, live or None, anchors,
                                     il_mask=p.il_mask or None, nba_outs=nba_outs, decided=decided,
                                     keep_nights=swing)
    basis = {n: b.basis for n, b in res.tag_blocks.items()}
    for e in events:
        if e["anchor"] is None:
            continue
        e["basis"] = basis.get(e["player"], "suppressed: an INJURY_OVERRIDES entry governs this week")

    flow = daily_flow(res, state)
    lines = []
    for ln in res.lines:
        fa, fb = flow[ln.manager_a], flow[ln.manager_b]
        lines.append({
            "matchup": f"{ln.manager_a} vs {ln.manager_b}",
            "manager_a": ln.manager_a, "manager_b": ln.manager_b,
            "team_name_a": ln.team_name_a, "team_name_b": ln.team_name_b,
            "spread_a": ln.spread_a, "spread_b": ln.spread_b, "over_under": ln.over_under,
            "win_prob_a": round(ln.win_prob_a, 2), "win_prob_b": round(ln.win_prob_b, 2),
            "moneyline_a": ln.moneyline_a, "moneyline_b": ln.moneyline_b,
            "banked_a": round(ln.banked_a, 2), "banked_b": round(ln.banked_b, 2),
            "remaining_mean_a": round(ln.remaining_mean_a, 2),
            "remaining_mean_b": round(ln.remaining_mean_b, 2),
            "projected_final_a": round(ln.projected_final_a, 2),
            "projected_final_b": round(ln.projected_final_b, 2),
            "display_a": f"{ln.banked_a:.0f} \u2192 {ln.projected_final_a:.0f}",
            "display_b": f"{ln.banked_b:.0f} \u2192 {ln.projected_final_b:.0f}",
            "std_dev_a": round(ln.std_dev_a, 2), "std_dev_b": round(ln.std_dev_b, 2),
            # hub polish 3 (48a/48c): the same run, by league day -- display only
            "daily_banked_a": fa["banked"], "daily_banked_b": fb["banked"],
            "daily_expected_a": fa["expected"], "daily_expected_b": fb["expected"],
            "games_left_a": fa["games_left"], "games_left_b": fb["games_left"],
            "top_day_a": fa["top_day"], "top_day_b": fb["top_day"],
        })
        if swing:
            lines[-1]["swing"] = swing_payload(res, state, ln.manager_a, ln.manager_b)
    # Which engine produced these numbers. ONE definition, shared with E1's
    # calibration log (modules/calibration_log.engine_version / engine_key):
    # a payload from a retired engine carries retired caveats, and the page
    # refuses to render it (modules/live_lines_page.py).
    from modules import calibration_log as _cal
    _engine = _cal.engine_version(base)
    payload = {
        "week": week, "as_of": as_of.isoformat(),
        "engine": {"commit": _engine["commit"], "dirty": _engine["dirty"],
                   "key": _cal.engine_key({"engine_commit": _engine["commit"],
                                           "engine_dirty": _engine["dirty"]})},
        "generated_at": league_now().isoformat(timespec="seconds"),
        "seed": seed, "num_simulations": sims, "state_hash": state.state_hash,
        "completed_dates": [d.isoformat() for d in state.completed],
        "remaining_dates": [d.isoformat() for d in state.remaining],
        "assumptions": assumptions, "tag_events": events, "caveats": CAVEATS,
        "lines": lines,
    }
    if nba_outs:                    # step 3b: the NBA report's Outs this line priced
        payload["nba_outs"] = dict(sorted(nba_outs.items()))
    if decided:                     # IA1: the report's verdicts and the plays entries it priced
        payload["decided"] = decided
    payload.update(extra or {})
    return res, payload


def swing_payload(res, state, a: str, b: str) -> dict:
    """BX2: a line's "swing" -- for each side, each remaining night's week win
    chance after a bad night, now and after a good night (simulator_betting.
    night_swing, the one definition, on this run's own draws), and its swing
    night (the largest gap; None when no night has one). Percent, 2 decimals.
        {"quarter": 25, "a": {iso: [bad, now, good]}, "b": {...},
         "night_a": iso or None, "night_b": iso or None}"""
    banked = {a: state.banked[a], b: state.banked[b]}
    nights = res.day_scores or {}
    draws = sb.KeyedDraws(res.seed, res.num_simulations)
    out = {"quarter": int(round(100 * sb.NIGHT_QUARTER))}
    for side, m, o in (("a", a, b), ("b", b, a)):
        mine = {d: v for d, v in (nights.get(m) or {}).items() if d in set(state.remaining)}
        for d in state.remaining:                  # a night he has no player on: all zeros
            mine.setdefault(d, np.zeros(res.num_simulations))
        sw = sb.night_swing(m, o, res.remaining, mine, draws, res.week, banked)
        out[side] = {d.isoformat(): [round(x["bad"], 2), round(x["now"], 2), round(x["good"], 2)]
                     for d, x in sorted(sw.items())}
        night = sb.swing_night(sw)
        out["night_" + side] = night.isoformat() if night is not None else None
    return out


def daily_flow(res, state) -> dict:
    """Per manager, the line's own numbers by league day (hub polish 3,
    48a/48c), from the run that priced it -- no new model, no new draw:

      banked     {date: points} on the completed days (week_state's banked,
                 split by day: they sum to banked_*)
      expected   {date: points} on the remaining days: each day's mean
                 started points in the simulation (simulate_week_matrix's
                 day_means), scaled by remaining_mean / their sum so that
                 the team-level noise term (mean about zero, then floored)
                 is spread over the days in proportion and the days add up
                 to remaining_mean exactly. Never a straight line from now
                 to projected_final.
      games_left the simulation's mean started games left, 1 decimal
                 (the count the line priced with)
      top_day    the last banked day's top started scorer:
                 {"date", "player", "points"}, or None before any day banks
    Rounded to 2 decimals like the payload's other points."""
    out = {}
    means = res.day_means or {}
    for m, arr in res.remaining.items():
        rem = float(arr["score"].mean())
        dm = {d: float(v) for d, v in (means.get(m) or {}).items()}
        tot = sum(dm.values())
        days = [d for d in state.remaining]
        if tot > 0:
            exp = {d.isoformat(): round(dm.get(d, 0.0) * rem / tot, 2) for d in days}
        else:                       # no started points anywhere: the (zero) mean spread evenly
            exp = {d.isoformat(): round(rem / len(days), 2) for d in days} if days else {}
        bb = (state.banked_by_day or {}).get(m) or {}
        banked = {d.isoformat(): round(float(bb.get(d, 0.0)), 2) for d in state.completed}
        top = None
        if state.completed:
            last = state.completed[-1]
            per = ((state.by_day_player or {}).get(m) or {}).get(last) or {}
            if per:
                name = sorted(per, key=lambda n: (-per[n], n))[0]
                top = {"date": last.isoformat(), "player": name, "points": round(float(per[name]), 2)}
            else:
                top = {"date": last.isoformat(), "player": None, "points": 0.0}
        out[m] = {"banked": banked, "expected": exp, "games_left": round(float(arr["games"].mean()), 1),
                  "top_day": top}
    return out


def calibration_records(p: Prepared, res, sims: int, key: dict, *, source: str, as_of: str) -> list:
    """The calibration records of a priced line (E1): one per matchup."""
    from modules import calibration_log as cal
    data, week, entry = p.data, p.week, p.entry
    rosters = {m: list(v) for m, v in (data.get_current_rosters() or {}).items() if v}
    governing = cal.overrides_governing(
        week, sb.get_dates_in_week(entry), rosters,
        (data.injury_overrides or {}).get("players") or [])
    engine = cal.engine_version(p.base)
    return [cal.line_record(ln, week=week, seed=p.seed, num_simulations=sims,
                            engine=engine, line_key=key["key"], as_of=as_of,
                            state_hash=p.state.state_hash, source=source, tags=p.live or {},
                            overrides_governing=governing)
            for ln in res.lines]


def _write(p: Prepared, res, payload: dict, sims: int, key: dict, produced_by: str) -> None:
    """A priced live line's writes: the calibration records, the line, the
    week's state, the tag log."""
    # E1: a re-issued line is a NEW calibration record with its own as-of
    # timestamp and state hash, never an edit of the pre-week one -- the
    # log says what was on the page when (modules/calibration_log.py).
    from modules import calibration_log as cal
    week, out_dir = p.week, p.out_dir
    stamp = league_now().isoformat(timespec="seconds")
    logged = cal.append(calibration_records(p, res, sims, key, source=cal.LIVE_REFRESH,
                                            as_of=stamp), p.base)
    payload["calibration_logged"] = logged["added"]
    atomic_write_json(out_dir / f"live_lines_week{week}.json", payload)
    # hub polish 3 (48b): one win-% row per priced line, append-only
    from modules import winprob_history
    winprob_history.append(p.base, winprob_history.row_from_line(payload))
    atomic_write_json(p.state_path, {"week": week, "seed": p.seed, "as_of": p.as_of.isoformat(),
                                     "tags": ws.tag_record(p.anchors, p.live)})
    # B3: the tag events accumulate; the line's own copy is overwritten
    ws.append_tag_log(out_dir, week, as_of=p.as_of, generated_at=payload["generated_at"],
                      produced_by=produced_by, seed=p.seed, state_hash=p.state.state_hash,
                      events=p.events)


def refresh(base_path=".", week=None, as_of=None, sims=sb.DEFAULT_NUM_SIMULATIONS, seed=None,
            statuses=None, no_tags=False, allow_missing_days=False,
            assume_tags_since_week_start=False, reseed=False, dry_run=False, data=None,
            allow_season_out_conflict=False, now=None) -> dict:
    p = prepare(base_path, week, as_of, seed, statuses, no_tags, allow_missing_days,
                assume_tags_since_week_start, reseed, dry_run, data, allow_season_out_conflict)
    if not dry_run:
        lock_check(p, cache_key(p, sims), now)     # a dry run writes nothing, so prints
    return price(p, sims, dry_run)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--week", type=int)
    ap.add_argument("--as-of", type=lambda s: date.fromisoformat(s))
    ap.add_argument("--sims", type=int, default=sb.DEFAULT_NUM_SIMULATIONS)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--reseed", action="store_true")
    ap.add_argument("--statuses", help="JSON instead of fetching Yahoo: {\"rostered\": {player: tag}, "
                                       "\"free_agents\": {player: tag}} (fetch_injury_statuses "
                                       "--output writes it); a flat {player: tag} file has no "
                                       "free agents, and the roster plan refuses it")
    ap.add_argument("--no-tags", action="store_true")
    ap.add_argument("--allow-missing-days", action="store_true")
    ap.add_argument("--assume-tags-since-week-start", action="store_true")
    ap.add_argument("--allow-season-out-conflict", action="store_true",
                    help="a player tagged OFS whom INJURY_OVERRIDES returns: the override "
                         "wins, the tag is dropped, and the line's assumptions say so")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--base-path", default=".")
    a = ap.parse_args(argv)
    st = json.loads(Path(a.statuses).read_text(encoding="utf-8")) if a.statuses else None
    try:
        p = refresh(a.base_path, a.week, a.as_of, a.sims, a.seed, st, a.no_tags,
                    a.allow_missing_days, a.assume_tags_since_week_start, a.reseed, a.dry_run,
                    allow_season_out_conflict=a.allow_season_out_conflict)
    except PricesLocked as e:
        print(f"{e}\nNothing was priced or written. The 12:01 AM run prices it.")
        return 0
    print(f"Week {p['week']} as of {p['as_of']}  seed {p['seed']}  state {p['state_hash']}")
    for ln in p["lines"]:
        print(f"  {ln['matchup']:22s} {ln['manager_a']} {ln['spread_a']:+.1f}  "
              f"win {ln['win_prob_a']:.1f}/{ln['win_prob_b']:.1f}  "
              f"{ln['banked_a']:.0f}->{ln['projected_final_a']:.0f} vs "
              f"{ln['banked_b']:.0f}->{ln['projected_final_b']:.0f}")
    for e in p["tag_events"]:
        print(f"  tag {e['player']}: {e['tag']} {e['event']}" + (f" ({e['basis']})" if e.get("basis") else ""))
    for s in p["assumptions"]:
        print(f"  ! {s}")


if __name__ == "__main__":
    main()
