#!/usr/bin/env python3
"""
generate_stats_report.py

Main entry point for weekly newsletter stats report generation.

Usage:
    python generate_stats_report.py --week 11
    python generate_stats_report.py --week 11 --fast  # Skip simulations
    python generate_stats_report.py --week 11 --title-sims 10000 --betting-sims 5000
"""

# Suppress pandas FutureWarnings and other noisy warnings
import warnings
warnings.filterwarnings('ignore', category=FutureWarning)
warnings.filterwarnings('ignore', category=DeprecationWarning)
warnings.filterwarnings('ignore', message='Could not infer format')

import argparse
import secrets
import sys
import json
import shutil
from pathlib import Path
from datetime import datetime

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from modules.data_loader import load_all_data, save_records
from modules.weekly_stats import load_waiver_adds
from modules.report_builder import build_stats_report, save_stats_report


def run_seed(requested=None) -> tuple[int, str]:
    """(the seed this run uses, where it came from). One per run: every
    simulator gets it, none picks its own. --seed overrides."""
    if requested is not None:
        return int(requested), "--seed"
    return secrets.randbits(62), "chosen for this run"


def closing_inputs(base_path: Path, line_source: dict, nba_schedule: dict) -> dict:
    """Everything the closing run priced week N+1 on, for an issue that prints
    its line: {"data", "tags", "seed", "tags_from"}.

    The build used to fetch the live Yahoo tags and nothing else, so its title
    odds and money left out the rest entries, the "plays" entries and the NBA
    report the closing run had priced half an hour earlier, and the two
    disagreed (issue 8: Garrett 57.5% against the closing run's 52.0%; bug hunt
    B2). Now both read the same record, projections, injury entries, IL slots,
    stakes, clock and seed, through modules/closing_line's own functions, as a
    missed week's build always has (modules/missed_week). Raises what those
    raise when one is missing."""
    from datetime import date
    from modules import closing_line as cl, price_lock, tag_records
    nxt = int(line_source["week"])
    close = datetime.fromisoformat(line_source["close"])
    monday = date.fromisoformat(line_source["close"][:10])
    first = price_lock.first_tip(monday, nba_schedule)
    row = tag_records.for_close(base_path, monday, first)
    rosters = json.loads((base_path / "config" / "ROSTERS.json").read_text(encoding="utf-8"))["rosters"]
    tags, _left, _joined = cl.align_to_close(tag_records.as_tags(row), [n for v in rosters.values() for n in v])
    pl = cl.playerlist_at_tip(base_path, nxt, first)
    data = cl.pre_close_data(base_path, monday,
                             load_all_data(base_path, current_week=None, paths={"playerlist": pl["rel"]}))
    data.injury_overrides = cl.overrides_at(base_path, data, first)
    data.plan_now = close
    data.il_slots = json.loads(json.dumps(cl.il_at_close(base_path, nxt, close)["blob"]))
    data.stakes_file = cl.stakes_at_tip(base_path, nxt, first)["path"]
    return {"data": data, "tags": tags, "seed": int(line_source["payload"]["seed"]),
            "tags_from": f"{row['run_id']}, taken {row['taken_at']}"}


def carry_verdicts(base_path: Path, statuses, rostered) -> str:
    """For a build that prices its own line on live Yahoo tags: the rest and
    "plays" entries and the NBA report's verdicts of the cloud's latest tag
    record, put on `statuses` (a live fetch has none of them; bug hunt B2).
    Returns the line to print."""
    from modules import closing_line as cl, tag_records
    try:
        row = tag_records.latest(base_path)
    except tag_records.TagRecordError as e:
        return f"WARNING: no rest entries, \"plays\" entries or NBA report in these odds: {e}"
    tags, _left, _joined = cl.align_to_close(tag_records.as_tags(row), rostered)
    statuses.decided, statuses.nba_outs = tags.decided, tags.nba_outs
    n = sum(len(v) for v in (tags.decided or {}).values())
    return (f"  Rest and \"plays\" entries and the NBA report: {n} from the run of {row['taken_at']} "
            f"({row['run_id']})")


def load_freshness(live_file: Path, pre_file: Path, week: int, *, repro: bool = False, echo=print):
    """The freshness tracker for this run, and the file it was read from.

    The pre-week snapshot (config/snapshots/RECENT_CONTENT_pre_weekN.json) is
    made once, by the week's first run, from RECENT_CONTENT.json. That run
    then saves the week's own fun facts into RECENT_CONTENT.json, so a rerun
    reading it would treat them as repeats. So (F4, 11-09):
      - first run of the week: reads RECENT_CONTENT.json, exactly as before
        (the snapshot it just made is the same bytes);
      - a rerun (the snapshot already existed): reads the snapshot, and says so;
      - --repro: reads the snapshot, as before, and saves nothing.
    Whatever it read, a save goes to RECENT_CONTENT.json, never the snapshot,
    so two runs in a row leave the same RECENT_CONTENT and the same facts."""
    from modules.content_freshness import FreshnessTracker
    created = False
    if not pre_file.exists():
        if live_file.exists():
            shutil.copy2(live_file, pre_file)
            created = True
            echo(f"  Saved pre-week freshness snapshot: {pre_file}")
        else:
            echo(f"  Warning: live freshness file not found at {live_file}")
            echo("  Starting fresh (no RECENT_CONTENT.json found)")
    if repro and pre_file.exists():
        src = pre_file
        echo(f"  Repro mode: using freshness snapshot: {src}")
    elif pre_file.exists() and not created:
        src = pre_file
        echo(f"  Rerun of week {week}: reading freshness from the pre-week snapshot {src} "
             f"(the state before this week's first run), not {live_file.name}, which that run "
             f"already updated. This run still saves to {live_file.name}.")
    else:
        src = live_file
        echo(f"  Using freshness file: {src}")
    tracker = FreshnessTracker.load(src)
    tracker.filepath = live_file            # a save never writes the snapshot
    tracker.set_current_week(week)
    return tracker, src


def main():
    parser = argparse.ArgumentParser(
        description="Generate weekly stats report for fantasy basketball newsletter"
    )
    parser.add_argument(
        "--week",
        type=int,
        required=True,
        help="Fantasy week number to generate report for",
    )
    parser.add_argument(
        "--base-path",
        type=str,
        default=".",
        help="Base path to project directory (default: current directory)",
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="Skip Monte Carlo simulations for faster generation",
    )
    parser.add_argument(
        "--title-sims",
        type=int,
        default=None,
        help="Simulations for title, playoff and Cup odds (default: config "
             "simulations.season_sims, 50000)",
    )
    parser.add_argument(
        "--betting-sims",
        type=int,
        default=5000,
        help="Number of betting line simulations (default: 5000)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Seed for every simulator in this run (default: chosen once per run and "
             "recorded in the report metadata and the point-in-time capture)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Output file path (default: output/stats_report_weekN.json)",
    )
    parser.add_argument(
        "--no-save-records",
        action="store_true",
        help="Skip saving updated RECORDS.json (records are saved by default)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Test run - don't save any files (stats report or RECORDS.json)",
    )
    parser.add_argument(
        "--regenerate-rosters",
        action="store_true",
        help="Regenerate config/ROSTERS.json from LINEUPS before running (overwrites any manual edits)",
    )
    parser.add_argument(
        "--ignore-rosters-config",
        action="store_true",
        help="Ignore config/ROSTERS.json and use LINEUPS directly for roster data",
    )
    parser.add_argument(
        "--fetch-injuries",
        action="store_true",
        help="Fetch current injury statuses from Yahoo API for more accurate betting lines",
    )
    parser.add_argument(
        "--no-fetch-injuries",
        action="store_true",
        help="Skip fetching injury statuses even if oauth2.json exists",
    )
    parser.add_argument(
        "--no-freshness",
        action="store_true",
        help="Disable freshness tracking (allow repetitive content)",
    )
    parser.add_argument(
        "--allow-stale-schedule",
        action="store_true",
        help="run even though the NBA schedule is older than the in-season "
             "limit (recorded in the point-in-time capture)",
    )
    parser.add_argument(
        "--allow-no-injury-statuses",
        action="store_true",
        help="run even though the Yahoo injury statuses were not fetched or the fetch "
             "failed: every line and odds figure is then priced with nobody tagged "
             "(recorded in the report metadata and the point-in-time capture)",
    )
    parser.add_argument(
        "--allow-incomplete-season-performers",
        action="store_true",
        help="run even though the season-performers section (Stats Corner) is "
             "incomplete or failed -- a rostered player without a Yahoo or "
             "basketball-reference id, a failed fetch, or a played-days disagreement "
             "(recorded in the report metadata and the capture; the page says so)",
    )
    parser.add_argument(
        "--allow-season-out-conflict",
        action="store_true",
        help="run even though a player tagged OFS (out for season) has a return in "
             "config/INJURY_OVERRIDES.json: the OVERRIDE WINS and the tag is dropped "
             "for this run (recorded in the report metadata and the capture)",
    )
    parser.add_argument(
        "--own-line",
        action="store_true",
        help="after week N+1's Monday window has closed, price this report's own week N+1 "
             "line instead of printing Monday's closing line (the fallback when the closing "
             "line is not on file; marked in the calibration log as published after the "
             "week's first tip). Before the close the report always prices its own (5g)",
    )
    parser.add_argument(
        "--repro",
        action="store_true",
        help="Repro run for the given week: use pre-week RECENT_CONTENT snapshot, do not save freshness, "
             "skip Yahoo injury fetch, and freeze looking_ahead from the existing stats report",
    )
    
    parser.add_argument(
        "--as-of-close",
        action="store_true",
        help="AN3, a missed week's build (modules/missed_week.py runs it, in its as-of folder only): "
             "the injury tags are the closing line's own record instead of a live fetch, and the "
             "build's clock is the close of the week after it. Refuses anywhere else",
    )

    args = parser.parse_args()
    
    # --dry-run implies --no-save-records
    if args.dry_run:
        args.no_save_records = True

    # One seed per run, chosen HERE and passed to every simulator, so a week
    # priced in the betting lines and simulated in the bracket comes off the
    # same keyed draws (one week, one simulated truth). The simulators refuse
    # to pick their own. What is recorded below is the seed actually used.
    own_seed = args.seed is None
    args.seed, seed_source = run_seed(args.seed)
    if args.title_sims is None:
        from modules.data_loader import SEASON_SIMS
        args.title_sims = SEASON_SIMS
    
    base_path = Path(args.base_path)
    week = args.week

    # Repro/snapshot paths
    snapshots_dir = base_path / "config" / "snapshots"
    snapshots_dir.mkdir(parents=True, exist_ok=True)

    freshness_live_file = base_path / "config" / "RECENT_CONTENT.json"
    freshness_pre_file = snapshots_dir / f"RECENT_CONTENT_pre_week{week}.json"
    freshness_post_file = snapshots_dir / f"RECENT_CONTENT_post_week{week}.json"

    # Cache for freezing betting lines / previews (Option A: freeze entire looking_ahead block)
    looking_ahead_cache_file = base_path / "output" / f"looking_ahead_week{week}.json"

    # Prior published report path (used during repro to freeze looking_ahead)
    prior_report_path = base_path / f"output/stats_report_week{week}.json"

    
    print("=" * 60)
    print(f"Fantasy Basketball Newsletter - Stats Report Generator")
    print(f"Week {week}")
    print(f"Seed {args.seed} ({seed_source})")
    if args.dry_run:
        print("*** DRY RUN - No files will be saved ***")
    print("=" * 60)
    print()
    
    # Load data
    print(f"Loading data from: {base_path.absolute()}")
    start_time = datetime.now()
    
    try:
        # Pass the target week explicitly so the report is built "as of" the
        # requested week. Without this, current_week auto-detects the latest
        # week present in the data -- which silently breaks regenerating an
        # earlier week once later weeks are loaded (e.g. a Week 22 report would
        # read as post_finals because Week 23 data exists). week is None-safe:
        # load_all_data falls back to auto-detect when current_week is None.
        data = load_all_data(base_path, current_week=week)
    except Exception as e:
        print(f"ERROR loading data: {e}")
        sys.exit(1)
    
    # A3: the NBA schedule must be fresh in season. --repro rebuilds a past
    # week and is exempt; --allow-stale-schedule is an explicit override.
    from modules.schedule_freshness import stale_problem, season_window_from
    from modules.nba_schedule import schedule_path as _schedule_path
    stale = None if args.repro else stale_problem(
        data.nba_schedule, _schedule_path(base_path),        # the file actually read (task 33)
        season_window_from(data.schedule))
    if stale and not args.allow_stale_schedule:
        print(f"REFUSED: {stale}")
        print("  Every startable-games count, line and odds figure reads it.")
        print("  Pass --allow-stale-schedule to run anyway (recorded in the capture).")
        sys.exit(1)
    if stale:
        print(f"WARNING (overridden): {stale}")
        print()

    # 5g s.7 (Nick, 11-25): after week N+1's window has closed, week N's issue
    # prints Monday's closing line; with no closing line on file this refuses
    # unless --own-line. Decided here, before the long build, on the build's
    # clock (the move ledger is read as of the same moment).
    from modules.league_clock import league_now as _league_now
    from modules import closing_line as _cl
    build_now = _league_now()
    if args.as_of_close:            # AN3: the as-of folder's inputs are at the close; so is the clock
        from modules import missed_week
        try:
            _as_of = missed_week.read_marker(base_path)
            if int(_as_of["week"]) != week:
                raise missed_week.MissedWeekRefused(f"this as-of folder is week {_as_of['week']}'s, not {week}'s")
        except missed_week.MissedWeekRefused as e:
            print(f"REFUSED: {e}")
            sys.exit(1)
        build_now = data.plan_now = _as_of["close"]
        print(f"AS OF THE CLOSE: a missed week's build; the clock and the tags are as of {build_now.isoformat()}")
    line_source = None
    if not args.fast and not args.repro:
        try:
            line_source = _cl.for_weekly_build(base_path, week, data.schedule.get("weeks", []),
                                               data.nba_schedule, now=build_now, own_line=args.own_line)
        except _cl.ClosingLineMissing as e:
            print(f"REFUSED: {e}")
            sys.exit(1)
        if line_source is None:
            print(f"Lines: week {week + 1} is not in the schedule; no lines to print")
        elif line_source["kind"] == "closing":
            print(f"Lines: week {week + 1}'s lines are Monday's closing line ({line_source['path']}, "
                  f"priced at the close {line_source['close']}); the previews are this report's own")
        else:
            print(f"Lines: {line_source['why']}")
        print()
    elif args.own_line:
        print("Note: --own-line has no effect with --fast or --repro")

    # The issue prints the closing line: price everything else in it on what
    # the closing run priced on (closing_inputs). A missed week's folder
    # already holds those inputs.
    at_close = None
    if line_source is not None and line_source["kind"] == "closing" and not args.as_of_close:
        try:
            at_close = closing_inputs(base_path, line_source, data.nba_schedule)
        except (RuntimeError, ValueError, KeyError, OSError) as e:
            print(f"REFUSED: the closing line is on file but what it was priced on can't be read: "
                  f"{type(e).__name__}: {e}")
            print("  Run python scripts\\state.py pull and try again. Or pass --own-line to price this "
                  "report's own line, on live tags.")
            sys.exit(1)
        data = at_close["data"]
        if own_seed:
            args.seed, seed_source = at_close["seed"], f"week {week + 1}'s, the closing line's"
        print(f"Priced on the closing run's inputs: tags {at_close['tags_from']}; projections, injury "
              f"entries and stakes as at Monday's first tip; IL slots as at the close; seed {args.seed} "
              f"({seed_source})")
        print()

    if data.durability_prior is not None:
        _dp = data.durability_prior.record()
        print(f"  Durability prior: {_dp['source']} ({_dp['players']} players, "
              f"median {_dp['median_gp']:.0f} GP)")
        if _dp["median_fallbacks"]:
            print("    no pre-season entry, using the median: "
                  + ", ".join(_dp["median_fallbacks"]))
    print(f"  PLAYERLOG: {len(data.playerlog)} rows")
    print(f"  LINEUPS: {len(data.lineups)} rows")
    print(f"  PLAYERLIST: {len(data.playerlist)} players")
    print(f"  Current week in data: {data.current_week}")
    print()
    
    # Handle roster config
    from modules.projections import ROSTERS_FILE, generate_rosters_file, load_rosters_from_config
    
    if args.regenerate_rosters:
        print("Regenerating config/ROSTERS.json from LINEUPS...")
        generate_rosters_file(data)
        print()
    
    if args.ignore_rosters_config:
        print("Ignoring config/ROSTERS.json - using LINEUPS for rosters")
        # Temporarily rename the file if it exists.
        # Self-healing: if a stale .bak survives from a previous crashed run,
        # restore it FIRST -- otherwise the rename below would fail on Windows
        # (target exists) and the live roster file could be lost permanently.
        import os
        _bak = str(ROSTERS_FILE) + ".bak"
        if Path(_bak).exists():
            os.replace(_bak, ROSTERS_FILE)
            print(f"  (Recovered stale {_bak} from a previous interrupted run)")
        if ROSTERS_FILE.exists():
            os.rename(ROSTERS_FILE, _bak)
            print(f"  (Temporarily moved {ROSTERS_FILE} to {ROSTERS_FILE}.bak)")
    else:
        # Check if ROSTERS.json exists and report
        config_rosters = load_rosters_from_config()
        if config_rosters:
            print(f"Using rosters from: {ROSTERS_FILE}")
            print("  (Edit this file to reflect waiver moves before running)")
            for mgr, players in config_rosters.items():
                print(f"    {mgr}: {len(players)} players")
        else:
            print("No config/ROSTERS.json found - using LINEUPS for rosters")
            print("  (Run with --regenerate-rosters to create editable roster file)")
    print()
    
    # Load waivers
    waiver_file = base_path / f"data/waivers_week{week}.txt"
    if waiver_file.exists():
        waivers = load_waiver_adds(str(waiver_file))
        print(f"Loaded waivers from: {waiver_file}")
        for manager, players in waivers.items():
            if players:
                print(f"  {manager}: {', '.join(players)}")
    else:
        print(f"No waiver file found at: {waiver_file}")
        waivers = {}
    print()
    
    # Fetch injury statuses from Yahoo API
    injury_statuses = {}
    oauth_file = base_path / "oauth2.json"
    
    # Determine if we should fetch injuries
    # Default: fetch if oauth file exists and not in fast mode, unless --no-fetch-injuries
    should_fetch = (
        (not args.repro) and (
            args.fetch_injuries or
            (oauth_file.exists() and not args.fast and not args.no_fetch_injuries)
        )
    )

    if args.repro:
        print("Repro mode: skipping injury status fetch and freezing looking_ahead")
        print()

    
    # The tags change every week and every line and odds figure reads them.
    # A failed or empty fetch is NOT "nobody is hurt": a simulating run
    # refuses without them unless --allow-no-injury-statuses, and the outcome
    # is recorded in the report metadata and the capture either way.
    from modules.fetch_injury_statuses import (fetch_injury_statuses, injury_input,
                                               InjuryStatusesUnavailable)
    from modules.absence import SeasonOutConflict, UnresolvedTagName
    from modules.projections import load_all_team_projections as _load_teams
    injuries_needed = not args.fast and not args.repro
    if args.as_of_close or at_close is not None:
        print("Injury statuses: the closing line's tag record (nothing is fetched)")
        should_fetch = False
        _fetch = ((lambda: at_close["tags"]) if at_close is not None
                  else (lambda: missed_week.tags_at_close(base_path)))
        _why_not = None
    elif should_fetch:
        print("Fetching current injury statuses from Yahoo API...")
        def _fetch():
            # TO1: an unconfirmed O stands as the cloud's last tag record has it
            # (modules/unconfirmed_o), so the build prices what the live line priced
            from modules import unconfirmed_o
            t = fetch_injury_statuses(oauth_file=str(oauth_file), verbose=True)
            unconfirmed_o.carry_latest(base_path, t)
            return t
        _why_not = None
    else:
        _fetch = None
        _why_not = ("--repro" if args.repro else "--fast" if args.fast
                    else "--no-fetch-injuries" if args.no_fetch_injuries else "no oauth2.json")
    _teams = _load_teams(data)
    _rostered = [n for tp in _teams.values() for n in tp.players]
    _projs = {n: p for tp in _teams.values() for n, p in tp.players.items()}
    try:
        injury = injury_input(_fetch, _rostered, injuries_needed,
                              args.allow_no_injury_statuses, _why_not,
                              projections=_projs,
                              allow_season_out_conflict=args.allow_season_out_conflict)
    except InjuryStatusesUnavailable as e:
        print(f"REFUSED: {e}")
        sys.exit(1)
    except (UnresolvedTagName, SeasonOutConflict) as e:
        print(f"REFUSED: {e}")
        sys.exit(1)
    injury_statuses = injury.statuses
    if injury.available and should_fetch:
        print(carry_verdicts(base_path, injury_statuses, _rostered))
    if args.as_of_close or at_close is not None:
        # the record's NBA-report verdicts and rest entries too: injury_input keeps only the tags,
        # and the closing line's title odds were priced on all of it
        injury_statuses = _fetch()
        if dict(injury_statuses) != dict(injury.statuses):
            print("REFUSED: the tag record as at the close doesn't match the rosters as at the close")
            sys.exit(1)
    if injury.available:
        nh = injury.record()["non_healthy"]
        print(f"  Loaded {len(injury_statuses)} player statuses ({len(nh)} non-healthy)")
        _fa = injury.record()["free_agents"]
        print(f"  Free agents: {_fa['count']} PLAYERLIST free agents tagged "
              f"({len(_fa['non_healthy'] or [])} non-healthy) -- the stand-in level reads them")
        if injury.rostered_without_status:
            print("  WARNING: no Yahoo status for rostered "
                  + ", ".join(injury.rostered_without_status) + " (ROSTERS.json out of sync?)")
        if injury.unmatched_healthy:
            print("  Note: healthy Yahoo names matching no rostered player: "
                  + ", ".join(injury.unmatched_healthy))
        for one in injury.season_out_conflicts:
            print(f"WARNING (overridden): {one['line']} -- {one['resolution']} "
                  f"(--allow-season-out-conflict).")
        for one in injury.noted:
            # SUSP / NA: no absence rule, and the baseline hazard already
            # charges their games through Yahoo's projected GP. Named loudly
            # so an INJURY_OVERRIDES entry can be judged (Nick, 10-22).
            print(f"  TAG NOTED: {one} is not an injury designation -- no chain, "
                  "no hard out. The absence is carried by his projected games; "
                  "add an INJURY_OVERRIDES entry if Yahoo's GP has not caught up.")
    elif injury.override:
        print(f"WARNING (overridden): no injury statuses -- {injury.problem}. "
              "Lines and odds assume nobody is tagged.")
    else:
        print(f"Injury statuses not used ({injury.problem}; this run prices nothing from them)")
    print()

    # Load freshness tracker for content deduplication
    freshness_tracker = None
    if not args.no_freshness:
        print("Loading content freshness tracker...")
        try:
            freshness_tracker, _freshness_in = load_freshness(
                freshness_live_file, freshness_pre_file, week, repro=args.repro)

            if freshness_tracker.fun_facts:
                print(f"  Loaded {len(freshness_tracker.fun_facts)} tracked facts from previous weeks")
            else:
                print("  Starting fresh (no previous content tracked)")

        except ImportError:
            print("  Warning: content_freshness module not found, skipping freshness tracking")
        except Exception as e:
            print(f"  Warning: Failed to load freshness tracker: {e}")
        print()
    else:
        print("Freshness tracking disabled (--no-freshness)")
        print()

    
    # Season performers (Stats Corner), as of week_end. Fetched BEFORE the long
    # build so an incomplete section refuses in minutes, not after it: Yahoo's
    # daily lines and every rostered player's basketball-reference game log
    # (about 3.5 minutes at basketball-reference's rate limit).
    from modules.season_performers import (build_season_performers, problems_of,
                                           SeasonPerformersIncomplete)
    print("Fetching season performers (Yahoo daily lines + basketball-reference game logs)...")
    try:
        season_performers = build_season_performers(
            base_path, week, allow_incomplete=args.allow_incomplete_season_performers)
    except SeasonPerformersIncomplete as e:
        print(f"REFUSED: {e}")
        print("  Pass --allow-incomplete-season-performers to run anyway (recorded in the "
              "report metadata and the capture; the page says the tables are incomplete).")
        sys.exit(1)
    sp_status = season_performers.get("status") or {}
    sp_override = (None if sp_status.get("complete")
                   else "; ".join(problems_of(sp_status)) or "not run")
    print()

    # Build report
    print("Building stats report...")
    if args.fast:
        print("  (Fast mode - skipping simulations)")
        run_sims = False
    else:
        print(f"  Title odds simulations: {args.title_sims}")
        print(f"  Betting line simulations: {args.betting_sims}")
        run_sims = True
    
    season_passes = []          # the season pass, recorded below (modules/title_odds_run)
    try:
        report = build_stats_report(
            data,
            week,
            waivers,
            run_simulations=run_sims,
            num_title_sims=args.title_sims,
            num_betting_sims=args.betting_sims,
            seed=args.seed,
            injury_statuses=injury_statuses,
            freshness_tracker=freshness_tracker,
            season_performers=season_performers,
            season_pass_out=season_passes,
            now=build_now,
            line_source=line_source,
        )
    except Exception as e:
        print(f"ERROR building report: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    report.setdefault("metadata", {})["injury_statuses"] = injury.record()
    # Whether this report's lines may be published. Step 9 logs the lines in
    # metadata.published_lines when it builds the page, and refuses to for a
    # report that is not publishable -- the guard that used to sit on the
    # append here travels with the report (HANDOFF_LOG_AT_PUBLISH 2026-10-28).
    run_mode = ("dry-run" if args.dry_run else "repro" if args.repro
                else "fast" if args.fast else "publish")
    report["metadata"]["run_mode"] = run_mode
    report["metadata"]["publishable"] = run_mode == "publish"
    if args.as_of_close:
        report["metadata"]["as_of_close"] = build_now.isoformat(timespec="seconds")
    # Which pre-season snapshot the baseline injury hazard took its durability
    # from. Recorded, not inferred from a directory listing at runtime.
    if data.durability_prior is not None:
        report["metadata"]["durability_prior"] = data.durability_prior.record()
    # -------------------------------------------------------------------------
    # Step 6: Repro mode -> freeze entire looking_ahead block (Option A)
    # -------------------------------------------------------------------------
    if args.repro:
        frozen_looking_ahead = None

        # Prefer freezing from the prior published stats report for the same week
        if prior_report_path.exists():
            try:
                with open(prior_report_path, "r", encoding="utf-8") as f:
                    prior_report = json.load(f)
                frozen_looking_ahead = prior_report.get("looking_ahead")
                # 5g: the frozen lines keep their source (closing or own)
                if "lines" in (prior_report.get("metadata") or {}):
                    report["metadata"]["lines"] = prior_report["metadata"]["lines"]
                print(f"Repro mode: froze looking_ahead from {prior_report_path}")
            except Exception as e:
                print(f"Warning: could not load prior report for looking_ahead freeze: {e}")

        # Fallback: freeze from a cached looking_ahead file if present
        if frozen_looking_ahead is None and looking_ahead_cache_file.exists():
            try:
                with open(looking_ahead_cache_file, "r", encoding="utf-8") as f:
                    frozen_looking_ahead = json.load(f)
                print(f"Repro mode: froze looking_ahead from {looking_ahead_cache_file}")
            except Exception as e:
                print(f"Warning: could not load looking_ahead cache: {e}")

        if frozen_looking_ahead is not None:
            report["looking_ahead"] = frozen_looking_ahead
        else:
            print("Warning: Repro mode requested, but no freeze source found for looking_ahead")
        print()

    # -------------------------------------------------------------------------
    # Step 7: Save freshness tracker (normal runs only; repro should not mutate continuity state)
    # -------------------------------------------------------------------------
    if freshness_tracker is not None and not args.dry_run and (not args.repro):
        try:
            freshness_tracker.cleanup_old_entries(week, max_age_weeks=10)
            freshness_tracker.save()
            print(f"Saved freshness tracker to: {freshness_tracker.filepath}")

            # Also snapshot post-week freshness state for auditing / future repro runs
            try:
                shutil.copy2(freshness_tracker.filepath, freshness_post_file)
                print(f"Saved post-week freshness snapshot: {freshness_post_file}")
            except Exception as e:
                print(f"Warning: Failed to write post-week freshness snapshot: {e}")

        except Exception as e:
            print(f"Warning: Failed to save freshness tracker: {e}")
    elif args.repro and freshness_tracker is not None and not args.dry_run:
        print("Repro mode: not saving freshness tracker (RECENT_CONTENT stays unchanged)")
    
    # Save report
    if args.output:
        output_path = Path(args.output)
    else:
        output_path = base_path / f"output/stats_report_week{week}.json"
    
    if args.dry_run:
        print(f"\n[DRY RUN] Would save stats report to: {output_path}")
    else:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        save_stats_report(report, output_path)
        if not args.repro:
            try:
                looking_ahead_cache_file.parent.mkdir(parents=True, exist_ok=True)
                with open(looking_ahead_cache_file, "w", encoding="utf-8") as f:
                    json.dump(report.get("looking_ahead", {}), f, indent=2)
                print(f"Saved looking_ahead cache to: {looking_ahead_cache_file}")
            except Exception as e:
                print(f"Warning: Failed to save looking_ahead cache: {e}")

    # -------------------------------------------------------------------------
    # C2/C3 dark launch: when the engine ran but is not published, write the
    # Section 10 preview for reading (weeks 1-2 by design; and any week the
    # premise gate is not CLEAR). Never part of the newsletter.
    # -------------------------------------------------------------------------
    _adv = report.get("advice") or {}
    if _adv.get("ran") and not _adv.get("published") and not args.dry_run:
        try:
            from modules.advice_render import render_preview_page
            prev = base_path / "output" / f"advice_preview_week{week}.html"
            prev.parent.mkdir(parents=True, exist_ok=True)
            prev.write_text(render_preview_page(_adv), encoding="utf-8")
            print(f"Saved C2/C3 preview (not in the newsletter): {prev}")
        except Exception as e:
            print(f"Warning: could not write the C2/C3 preview: {e}")

    # -------------------------------------------------------------------------
    # E1: the calibration log. This step PRODUCES the records -- they travel in
    # metadata.published_lines -- and Step 9 (newsletter_html_generator.py)
    # PUBLISHES them, appending once the page is written. Step 7 runs this
    # report more than once; a line logged here would include drafts nobody
    # saw, and a draft superseded because its number looked wrong biases the
    # very record E1 keeps (Nick, 10-28: log at Step 9). What stays here is
    # settlement -- last week's published lines against RECORDS.json -- and
    # the curve, and only on a publishable run: a dry run, a repro and --fast
    # must not touch an append-only record.
    # -------------------------------------------------------------------------
    from modules import calibration_log as cal
    _lines = (report.get("metadata") or {}).get("published_lines") or []
    if args.dry_run or args.repro or args.fast:
        why = "--dry-run" if args.dry_run else ("--repro" if args.repro else "--fast")
        print(f"Calibration log not touched ({why} is not a publishable run); "
              f"{len(_lines)} line(s) in this report, which Step 9 will refuse to log")
        print()
    else:
        if (report.get("metadata") or {}).get("lines", {}).get("source") == "closing":
            print(f"The issue prints week {week + 1}'s closing line, already in the calibration log "
                  "(source closing): Step 9 logs no new line")
        else:
            print(f"{len(_lines)} line(s) ready for the calibration log -- Step 9 logs them "
                  "when it builds the page (newsletter_html_generator.py --stats-report)")
        try:
            done = cal.settle(data.records, base_path)
            if done["settled"]:
                print(f"  Settled {done['settled']} line(s) from RECORDS.json weekly scores")
            for row in cal.format_curve(cal.curve(base_path)):
                print(row)
        except cal.CalibrationConflict as e:
            print(f"CALIBRATION LOG FAILURE: {e}")
            print("  The published lines and RECORDS.json disagree about a played "
                  "week. Nothing else in this report is affected, but fix it before "
                  "the curve is read again.")
        print()

    # -------------------------------------------------------------------------
    # Title-odds history (step 1a; design s.1 decision 4): every run that
    # priced title odds appends one row to output/title_odds_history.jsonl --
    # history for the hub's chart, never scored (calibration reads only the
    # published lines). Not on a dry run or a repro: those are not runs of
    # record. A malformed history file is reported, not repaired.
    # -------------------------------------------------------------------------
    # Since step 1c the run is recorded through modules/title_odds_run, the
    # one path the nightly run uses too: the history row (now with expected
    # records, playoff and Cup odds), output/title_odds_latest.json (what the
    # hub's power rankings read) and output/stakes.json.
    if run_sims and not (args.dry_run or args.repro):
        from modules import title_odds_history as toh, title_odds_run as tor
        from modules.league_clock import league_now as _ln
        try:
            if len(season_passes) != 1:
                raise ValueError(f"the build ran {len(season_passes)} season passes, not 1")
            tor.record(base_path, season_passes[0],
                       run_id=f"{_ln().isoformat(timespec='microseconds')}-generate_stats_report",
                       produced_by=f"generate_stats_report ({run_mode})", kind="weekly_build",
                       week=week, as_of=build_now if args.as_of_close else None)
            print(f"Title odds recorded in {toh.HISTORY_FILE}, {tor.LATEST_FILE.as_posix()} and "
                  f"{tor.STAKES_FILE.as_posix()} (history, not scored)")
        except (toh.HistoryCorrupt, ValueError) as e:
            print(f"TITLE ODDS HISTORY NOT WRITTEN: {e}")
        print()

    # -------------------------------------------------------------------------
    # Point-in-time capture: freeze the inputs behind this week's lines.
    # Overwritten in place every week, unrecoverable afterwards -- see
    # modules/point_in_time.py. Only publishable runs write one.
    # -------------------------------------------------------------------------
    if args.dry_run or args.repro or args.fast:
        reason = "--dry-run" if args.dry_run else ("--repro" if args.repro else "--fast")
        print(f"Point-in-time capture skipped ({reason} is not a publishable run)")
    else:
        try:
            from modules.point_in_time import capture_week_inputs
            from modules.data_loader import CURRENT_SEASON, TOTAL_WEEKS, NBA_SCHEDULE_FILE
            pit_dir = capture_week_inputs(
                base_path,
                week,
                season=CURRENT_SEASON,
                injury_statuses=injury_statuses,
                injury_fetch_attempted=should_fetch,
                nba_schedule_file=NBA_SCHEDULE_FILE or None,
                total_weeks=TOTAL_WEEKS,
                run_info={
                    "title_sims": args.title_sims,
                    "betting_sims": args.betting_sims,
                    "seed": args.seed,
                    "stale_schedule_override": stale,
                    "injury_statuses_override": injury.problem if injury.override else None,
                    "season_out_override": [c["line"] for c in injury.season_out_conflicts] or None,
                    "season_performers_override": sp_override,
                    "season_performers": {k: v for k, v in sp_status.items()
                                          if k not in ("cameos",)},
                    "durability_prior": (data.durability_prior.record()
                                         if data.durability_prior is not None else None),
                    "injury_statuses": injury.record(),
                },
            )
            print(f"Saved point-in-time inputs to: {pit_dir}")
            from modules.point_in_time import capture_report_outputs
            capture_report_outputs(base_path, week)
            print("  ... and the stats report the writer will be handed")
            if injury.override:
                print("  WARNING: no injury statuses (overridden); the capture records "
                      "that statuses were unavailable, not that everyone was healthy")
        except Exception as e:
            print(f"WARNING: point-in-time capture FAILED: {e}")
            print("  This week's inputs will be overwritten next week and cannot be "
                  "recovered. Fix and re-run Step 6 before publishing.")

    elapsed = (datetime.now() - start_time).total_seconds()
    
    print()
    print("=" * 60)
    print(f"Report generated successfully!")
    if not args.dry_run:
        print(f"  Output: {output_path}")
    else:
        print(f"  Output: [DRY RUN - not saved]")
    print(f"  Time: {elapsed:.1f} seconds")
    print("=" * 60)
    print()
    
    # Print summary
    print("REPORT SUMMARY")
    print("-" * 40)
    
    # Matchup results
    print("\nMatchup Results:")
    for matchup in report["matchup_summaries"]:
        winner = matchup["winner"]
        loser = matchup["manager_a"] if winner == matchup["manager_b"] else matchup["manager_b"]
        print(f"  {winner} def. {loser}: {matchup['score_a']:.1f} - {matchup['score_b']:.1f}")
    
    # Power rankings / Playoff odds
    if report.get("is_playoff_week") and report.get("playoff_odds"):
        po = report["playoff_odds"]
        print(f"\nPLAYOFF MODE ({po['playoff_round']})")
        print("\nSemifinal Matchups:")
        for semi in po.get("semi_matchups", []):
            print(f"  #{semi['seed_a']} {semi['manager_a']} ({semi['win_prob_a']:.1f}%) vs "
                  f"#{semi['seed_b']} {semi['manager_b']} ({semi['win_prob_b']:.1f}%)")
        print("\nChampionship Odds:")
        if report.get("power_rankings"):
            for pr in report["power_rankings"]:
                print(f"  {pr['rank']}. {pr['manager']} ({pr['record']}) - {pr['title_odds']:.1f}% championship")
    elif report.get("power_rankings"):
        print("\nPower Rankings:")
        for pr in report["power_rankings"]:
            print(f"  {pr['rank']}. {pr['manager']} ({pr['record']}) - {pr['title_odds']:.1f}% title odds")
    
    # Player of the week
    pow_data = report.get("player_of_week")
    if pow_data and pow_data.get("winner"):
        winner = pow_data["winner"]
        print(f"\nPlayer of the Week: {winner['player_name']} ({winner['manager']})")
        print(f"  {winner['total_fp']:.1f} FP on {winner['games']} games ({winner['fppg']:.1f} FPPG)")
    
    # Fun facts
    print("\nFun Facts:")
    for fact in report.get("fun_facts", [])[:5]:
        print(f"  * {fact['text']}")
    
    # Save records (default behavior; skipped by --no-save-records, --dry-run,
    # or --repro). Repro mode must be a pure read-only operation so re-running
    # an older week never alters RECORDS.json (standings, career stats, etc.).
    if args.repro:
        print("\n[repro mode] Skipping RECORDS.json save (repro is read-only)")
    elif not args.no_save_records:
        records_path = base_path / "config/RECORDS.json"
        
        # Update manager_season_totals from the report
        if "manager_season_totals" not in data.records:
            data.records["manager_season_totals"] = {}
        
        # Set wins/losses from current standings (which are already updated)
        for standing in report.get("current_standings", []):
            manager = standing["manager"]
            # Records are "W-L" (ties are not counted as wins or losses per the
            # project-wide tie convention in data_loader.py, but a "W-L-T" string
            # from any source must not crash the parser).
            record_parts = standing["record"].strip("()").split("-")
            wins = int(record_parts[0])
            losses = int(record_parts[1])
            # record_parts[2] (ties), if present, is intentionally ignored
            
            if manager not in data.records["manager_season_totals"]:
                data.records["manager_season_totals"][manager] = {"wins": 0, "losses": 0, "total_points": 0.0}
            
            data.records["manager_season_totals"][manager]["wins"] = wins
            data.records["manager_season_totals"][manager]["losses"] = losses
        
        # Update total_points from season_fppg_stats (which has accurate totals)
        season_stats = report.get("season_fppg_stats", {})
        for manager, stats in season_stats.items():
            if manager not in data.records["manager_season_totals"]:
                data.records["manager_season_totals"][manager] = {"wins": 0, "losses": 0, "total_points": 0.0}
            data.records["manager_season_totals"][manager]["total_points"] = stats.get("total_fp", 0.0)
        
        save_records(data.records, records_path)
        print(f"\nUpdated RECORDS.json saved to: {records_path}")
    elif args.dry_run:
        print(f"\n[DRY RUN] Would update RECORDS.json")
    
    # Restore rosters file if we moved it
    if args.ignore_rosters_config:
        backup_path = str(ROSTERS_FILE) + ".bak"
        if Path(backup_path).exists():
            import os
            os.replace(backup_path, ROSTERS_FILE)
            print(f"Restored {ROSTERS_FILE}")

    print()
    print("Done!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
