"""
report_builder.py

Assembles all computed statistics into a final JSON report.
This is the output that gets fed to the LLM for newsletter generation.
"""

import json
import math
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from typing import Optional, Any

import numpy as np

from .data_loader import SEASON_SIMS
from .data_loader import (PlayerIndex, add_budget_for, FantasyData, LEAGUE_STRUCTURE, MANAGERS, MANAGER_TO_TEAM,
                          CURRENT_SEASON, classify_position_group,
                          phase_for_week, regular_season_weeks_for,
                          is_regular_season_week, keepers_for,
                          load_resolved_injury_overrides)
from .weekly_stats import (
    WeeklyReport,
    compute_weekly_report,
    load_waiver_adds,
)
from .projections import load_all_team_projections, get_underperformers
from .records_tracker import (
    update_records_from_weekly_report,
    RECORDS_PHASE_STATE,
    RECORDS_PHASE_HISTORY,
    RecordUpdate,
    get_current_streaks,
    get_season_series,
    get_h2h_streak,
)
from .simulator_title_odds import (run_title_odds_simulation, TitleOddsResult,
                                   expected_standing, format_expected_record)
from .simulator_playoff_odds import run_playoff_odds_simulation, PlayoffOddsResult, rank_managers_by_standings
from .simulator_cup_odds import run_cup_odds_simulation, CupOddsResult, cup_rounds
from .simulator_playoff_odds import bracket_rounds
from .season_sim import run_season
from .simulator_betting import generate_weekly_betting_lines, WeeklyBettingLines
from .what_if_analyzer import analyze_weekly_what_if, WeeklyWhatIf
from .fun_facts_generator import generate_fun_facts, FunFact
from .rumor_mill_analyzer import generate_rumor_mill_analysis, RumorMillAnalysis
from .season_performers import build_season_performers
from .luck_index import build_luck_index, build_historical_luck
from .waiver_roi import build_waiver_roi
from .schedule_strength import build_schedule_strength
from .consistency_score import build_consistency_scores


# =============================================================================
# JSON SERIALIZATION HELPERS
# =============================================================================

def serialize_date(obj):
    """JSON serializer for date objects."""
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def dataclass_to_dict(obj) -> Any:
    """Convert dataclass objects to dicts recursively."""
    if hasattr(obj, "__dataclass_fields__"):
        return {k: dataclass_to_dict(v) for k, v in asdict(obj).items()}
    elif isinstance(obj, dict):
        return {k: dataclass_to_dict(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [dataclass_to_dict(item) for item in obj]
    elif isinstance(obj, (date, datetime)):
        return obj.isoformat()
    else:
        return obj


# =============================================================================
# REPORT STRUCTURE
# =============================================================================

def get_notable_injuries(
    manager: str,
    week: int,
    injury_overrides: dict,
    rosters: dict[str, list[str]],
    exclude_season_long: bool = True,
) -> list[dict]:
    """
    Get notable injuries for a manager in a given week.
    
    Args:
        manager: Manager name
        week: Week number to check
        injury_overrides: INJURY_OVERRIDES data dict
        rosters: Dict mapping manager -> list of player names
        exclude_season_long: If True, exclude players out for 18+ weeks (season-long injuries)
    
    Returns:
        List of dicts with 'player' and 'notes' keys
    """
    injuries = []
    manager_roster = rosters.get(manager, [])
    
    for player_entry in injury_overrides.get("players", []):
        player_name = player_entry.get("player_name", "")
        out_weeks = player_entry.get("out_weeks", [])
        notes = player_entry.get("notes", "")
        
        # Check if this player is on the manager's roster
        if player_name not in manager_roster:
            continue
        
        # Check if player is out for this week
        if week not in out_weeks:
            continue
        
        # Optionally exclude season-long injuries (18+ weeks typically means full season)
        if exclude_season_long and len(out_weeks) >= 18:
            continue
        
        injuries.append({
            "player": player_name,
            "notes": notes,
        })
    
    return injuries


def get_rosters_from_lineups(lineups_df) -> dict[str, list[str]]:
    """
    Get current rosters, preferring ROSTERS.json over LINEUPS.
    
    Returns dict mapping manager -> list of player names.
    """
    # Try ROSTERS.json first (source of truth for current rosters)
    from pathlib import Path
    import json
    
    rosters_file = Path(__file__).parent.parent / "config" / "ROSTERS.json"
    if rosters_file.exists():
        try:
            with open(rosters_file, "r", encoding="utf-8") as f:
                config_data = json.load(f)
            config_rosters = config_data.get("rosters", config_data)
            # Filter to only manager entries (lists of players)
            rosters = {
                manager: players
                for manager, players in config_rosters.items()
                if isinstance(players, list)
            }
            if rosters:
                return rosters
        except (json.JSONDecodeError, KeyError):
            pass  # Fall through to LINEUPS method
    
    # Fall back to LINEUPS
    max_date = lineups_df['date'].max()
    recent = lineups_df[lineups_df['date'] == max_date]
    
    rosters = {}
    for manager in MANAGERS:
        players = recent[recent['manager'] == manager]['player_name'].unique().tolist()
        rosters[manager] = players
    
    return rosters


def build_matchup_summary(
    report: WeeklyReport,
    records: dict,
    data: FantasyData = None,
    week: int = None,
) -> list[dict]:
    """
    Build matchup summaries section.
    
    Args:
        report: WeeklyReport with matchup results
        records: Records dict with H2H data
        data: FantasyData container (optional, for injuries and H2H streaks)
        week: Week number (optional, for injuries and H2H streaks)
    """
    summaries = []
    
    # Get all-time H2H data
    all_time_h2h = records.get("all_time", {}).get("h2h", {})
    
    # Get rosters and injury overrides if data is provided
    rosters = {}
    injury_overrides = {}
    all_matchups = []
    current_season_h2h = records.get("h2h_season", {})
    
    if data is not None:
        rosters = get_rosters_from_lineups(data.lineups)
        injury_overrides = data.injury_overrides
        all_matchups = data.all_matchups
    
    for matchup in report.matchups:
        stats_a = report.manager_stats[matchup.manager_a]
        stats_b = report.manager_stats[matchup.manager_b]
        
        # Get season series
        series_a, series_b = get_season_series(records, matchup.manager_a, matchup.manager_b)
        
        # Get all-time series
        h2h_key = f"{min(matchup.manager_a, matchup.manager_b)}_vs_{max(matchup.manager_a, matchup.manager_b)}"
        all_time_record = all_time_h2h.get(h2h_key, {})
        all_time_a = all_time_record.get(matchup.manager_a.lower(), 0)
        all_time_b = all_time_record.get(matchup.manager_b.lower(), 0)
        
        # Get H2H streak (if data available)
        h2h_streak_holder = ""
        h2h_streak_length = 0
        h2h_streak_last_loss_season = ""
        
        if all_matchups and week is not None:
            current_season = records.get("season_records", {}).get("season", CURRENT_SEASON)
            # Use weekly_scores + schedule for accurate current season H2H tracking
            weekly_scores = records.get("weekly_scores", {})
            h2h_streak = get_h2h_streak(
                all_matchups,
                matchup.manager_a,
                matchup.manager_b,
                current_season=current_season,
                current_season_h2h=current_season_h2h,
                weekly_scores=weekly_scores,
                schedule=data.schedule if data else None,
            )
            h2h_streak_holder = h2h_streak.get("streak_holder", "") or ""
            h2h_streak_length = h2h_streak.get("streak_length", 0)
            h2h_streak_last_loss_season = h2h_streak.get("last_loss_season", "") or ""
        
        # Get notable injuries (if data available)
        notable_injuries_a = []
        notable_injuries_b = []
        
        if injury_overrides and rosters and week is not None:
            notable_injuries_a = get_notable_injuries(
                matchup.manager_a, week, injury_overrides, rosters
            )
            notable_injuries_b = get_notable_injuries(
                matchup.manager_b, week, injury_overrides, rosters
            )
        
        summary = {
            "manager_a": matchup.manager_a,
            "manager_b": matchup.manager_b,
            "score_a": matchup.score_a,
            "score_b": matchup.score_b,
            "winner": matchup.winner,
            "margin": matchup.margin,
            "season_series": {
                matchup.manager_a: series_a,
                matchup.manager_b: series_b,
            },
            "all_time_series": {
                matchup.manager_a: all_time_a,
                matchup.manager_b: all_time_b,
            },
            # H2H streak info
            "h2h_streak_holder": h2h_streak_holder,
            "h2h_streak_length": h2h_streak_length,
            "h2h_streak_last_loss_season": h2h_streak_last_loss_season,
            # Notable injuries
            "notable_injuries_a": notable_injuries_a,
            "notable_injuries_b": notable_injuries_b,
            "stats_a": {
                "total_fp": stats_a.total_fp,
                "vs_projection_pct": stats_a.vs_projection_pct,
                "missed_games": stats_a.missed_games,
                "missed_breakdown": stats_a.missed_breakdown,
                "guard_fp": stats_a.guard_stats.total_fp,
                "forward_fp": stats_a.forward_stats.total_fp,
                "center_fp": stats_a.center_stats.total_fp,
                "best_performers": [
                    {
                        "name": p.player_name,
                        "fp": p.total_fp,
                        "games": p.games_started,
                    }
                    for p in stats_a.best_performers
                ],
                "worst_performer": {
                    "name": stats_a.worst_healthy_performer.player_name if stats_a.worst_healthy_performer else None,
                    "fppg": stats_a.worst_healthy_performer.fppg if stats_a.worst_healthy_performer else 0,
                    "games": stats_a.worst_healthy_performer.games_started if stats_a.worst_healthy_performer else 0,
                } if stats_a.worst_healthy_performer else None,
            },
            "stats_b": {
                "total_fp": stats_b.total_fp,
                "vs_projection_pct": stats_b.vs_projection_pct,
                "missed_games": stats_b.missed_games,
                "missed_breakdown": stats_b.missed_breakdown,
                "guard_fp": stats_b.guard_stats.total_fp,
                "forward_fp": stats_b.forward_stats.total_fp,
                "center_fp": stats_b.center_stats.total_fp,
                "best_performers": [
                    {
                        "name": p.player_name,
                        "fp": p.total_fp,
                        "games": p.games_started,
                    }
                    for p in stats_b.best_performers
                ],
                "worst_performer": {
                    "name": stats_b.worst_healthy_performer.player_name if stats_b.worst_healthy_performer else None,
                    "fppg": stats_b.worst_healthy_performer.fppg if stats_b.worst_healthy_performer else 0,
                    "games": stats_b.worst_healthy_performer.games_started if stats_b.worst_healthy_performer else 0,
                } if stats_b.worst_healthy_performer else None,
            },
        }
        summaries.append(summary)
    
    return summaries


def _joined_this_week(data, week: int) -> dict:
    """transaction_rulings.joined_by_budget_week for the report week (H51)."""
    from . import transaction_rulings as _tr
    root = Path(__file__).resolve().parent.parent
    schedule = getattr(data, "schedule", None) or _tr._schedule(root)
    return _tr.joined_by_budget_week(root, week, schedule)


def _joined_split(buckets: dict, week: int, manager: str, waiver_adds) -> dict:
    """{"week_adds", "claims", "claim_weeks", "no_budget"} for one card. The
    split must cover exactly the card's players (the same file, the same
    rulings): anything else raises rather than print a split that doesn't
    add up."""
    from .data_loader import PlayerIndex
    idx = PlayerIndex({n: n for n in waiver_adds})
    flat = sorted(str(idx.canonical(n)) for v in buckets.values() for n in v)
    if flat != sorted(str(n) for n in waiver_adds):
        raise ValueError(f"{manager}'s week-{week} report card: the players who joined "
                         f"({sorted(waiver_adds)}) are not the waivers file's add lines as the "
                         f"add budget counts them ({buckets}): the split would not add up")
    claims = {bw: len(v) for bw, v in buckets.items() if bw is not None and int(bw) < int(week)}
    later = [bw for bw in buckets if bw is not None and int(bw) > int(week)]
    if later:
        raise ValueError(f"{manager}'s week-{week} file has adds counted in a later week {later}")
    return {"week_adds": len(buckets.get(int(week), [])), "claims": sum(claims.values()),
            "claim_weeks": {str(k): v for k, v in sorted(claims.items())},
            "no_budget": len(buckets.get(None, []))}


def build_report_cards(report: WeeklyReport, data: FantasyData,
                       what_if: "WeeklyWhatIf" = None) -> list[dict]:
    """
    Build manager report cards section using the original grading formula.
    
    Components:
    - Vs-projection score: Based on team performance vs projections
    - Management score: Based on bench games, blunders, missed flips, roster games
    - Waiver score: Based on waiver wire activity and production
    - Overall: Weighted combination of the above

    The record on each card is read live from `data`, the same call
    current_standings uses, rather than from a copy taken earlier in the
    build. That is what keeps a card from printing 12-3 under a standings
    table reading 13-3: there is one source, read once per render, and
    `data` is required rather than optional so a caller cannot quietly fall
    back to a stale one.
    """
    joined = _joined_this_week(data, report.week)
    cards = []
    
    # Vs projection from weekly_stats (modules/team_stats.vs_projection):
    # healthy starters' points / their projections. It measures performance
    # vs projection, NOT availability (start rate).
    team_eff_pcts = {}
    for manager in MANAGERS:
        stats = report.manager_stats[manager]
        # Convert from percentage (e.g., 106.3%) to delta from 100 (e.g., +6.3%)
        # Used in grading formula where positive = outperformed projections
        team_eff_pcts[manager] = stats.vs_projection_pct - 100.0
    
    # Roster games (was "scheduled games") z-scores for each manager
    scheduled_games_data = {}
    all_scheduled = [report.manager_stats[m].roster_games for m in MANAGERS]
    avg_scheduled = sum(all_scheduled) / len(all_scheduled) if all_scheduled else 0
    
    # Calculate standard deviation
    if len(all_scheduled) > 1:
        variance = sum((x - avg_scheduled) ** 2 for x in all_scheduled) / len(all_scheduled)
        std_scheduled = variance ** 0.5
    else:
        std_scheduled = 1  # Avoid division by zero
    
    for manager in MANAGERS:
        sched = report.manager_stats[manager].roster_games
        z_score = (sched - avg_scheduled) / std_scheduled if std_scheduled > 0 else 0
        scheduled_games_data[manager] = {
            "roster_games": sched,
            "league_avg": avg_scheduled,
            "z_score": z_score,
        }
    
    # Build cards
    for manager in MANAGERS:
        stats = report.manager_stats[manager]
        eff_pct = team_eff_pcts.get(manager, 0.0)
        
        # -------------------------
        # Vs-projection score: 0% -> 75, +20% (or higher) -> 100; very negative can go to 0
        # -------------------------
        eff_pct_capped = min(eff_pct, 20)
        eff_score = 75 + eff_pct_capped * 1.25
        eff_score = max(0, min(100, eff_score))
        
        # -------------------------
        # Management score
        # -------------------------
        bench_left = stats.bench_games
        
        # Get missed flip/big swings and blunders from what_if if available
        miss_flip = 0
        miss_big = 0
        blunders = 0
        blunder_points = 0.0
        if what_if and manager in what_if.manager_analysis:
            analysis = what_if.manager_analysis[manager]
            # Count matchup-flipping swaps as missed flips
            if analysis.would_flip_matchup:
                miss_flip = 1
            # Count swaps with gain > 20 as "big swings"
            for swap in analysis.swaps:
                if swap.gain > 20:
                    miss_big += 1
            # Blunders: bench games you could have started (modules/blunders)
            blunders = analysis.total_blunders
            blunder_points = analysis.total_blunder_points
        
        # Penalties:
        #   -2 per bench game (unavoidable overflow is mild)
        #   -5 per blunder (manager negligence -- avoidable points left on table)
        #   -9 per missed matchup flip
        #   -3 per missed big swing (>20 pt swap)
        mgmt_score = 95 - 2 * bench_left - 5 * blunders - 9 * miss_flip - 3 * miss_big
        mgmt_score = max(0, min(100, mgmt_score))
        
        # Roster-games adjustment: +1 SD -> +10 points; -1 SD -> -10; cap at -> 15
        sg = scheduled_games_data[manager]
        games_adj = max(-15.0, min(15.0, sg["z_score"] * 10.0))
        mgmt_score = max(0, min(100, mgmt_score + games_adj))
        
        # -------------------------
        # Waiver score
        # -------------------------
        # Scoring philosophy:
        #   - 75 = no waiver activity (neutral, didn't help or hurt)
        #   - 80 = average waiver week (~100 FP per add, ~30 FPPG)
        #   - 90 = good waiver week (~130 FP per add, ~40 FPPG)
        #   - 100 = excellent waiver week (~160+ FP per add, ~50+ FPPG)
        #   - 60 = poor waiver week (~40 FP per add, ~15 FPPG)
        #   - Below 50 = disaster (waiver adds were bench-worthy)
        #
        # Formula: Linear scale centered at 80 for 100 FP/add
        #   waiver_score = 80 + (fp_per_add - 100) / 3
        #   This gives: 40 FP -> 60, 100 FP -> 80, 130 FP -> 90, 160 FP -> 100
        
        adds_count = len(stats.waiver_adds)
        waiver_fp = stats.waiver_fp
        split = _joined_split(joined.get(manager, {}), report.week, manager, stats.waiver_adds)
        
        if adds_count == 0:
            waiver_score = 75.0  # Neutral - no waiver activity
            fp_per_add = 0.0
        else:
            fp_per_add = waiver_fp / adds_count
            # Linear scale: 100 FP/add = 80 score, +/- 3 FP = +/- 1 point
            waiver_score = 80 + (fp_per_add - 100) / 3
            waiver_score = max(0, min(100, waiver_score))
        
        # -------------------------
        # Overall formula
        # -------------------------
        overall = 35 + 1.5 * eff_pct + 0.35 * mgmt_score + 0.15 * waiver_score
        overall = max(0, min(100, overall))
        
        # Letter grade ladder
        def letter(x):
            if x >= 97:
                return "A+"
            if x >= 93:
                return "A"
            if x >= 90:
                return "A-"
            if x >= 86:
                return "B+"
            if x >= 82:
                return "B"
            if x >= 78:
                return "B-"
            if x >= 74:
                return "C+"
            if x >= 70:
                return "C"
            if x >= 66:
                return "C-"
            if x >= 62:
                return "D+"
            if x >= 58:
                return "D"
            if x >= 54:
                return "D-"
            return "F"
        
        cards.append({
            "manager": manager,
            "team_name": stats.fantasy_team,
            "letter_grade": letter(overall),
            "overall_score": round(overall, 1),
            "vs_projection_score": round(eff_score, 1),
            "management_score": round(mgmt_score, 1),
            "waiver_score": round(waiver_score, 1),
            "vs_projection_pct": round(stats.vs_projection_pct, 1),  # starters' points / projections (e.g., 106.3%)
            "vs_projection": round(eff_pct, 1),  # Delta from 100% (e.g., +6.3%)
            "weekly_fp": stats.total_fp,
            "bench_games": bench_left,
            "blunders": blunders,
            "blunder_points": round(blunder_points, 1),
            "missed_games": stats.missed_games,
            "missed_breakdown": stats.missed_breakdown,
            "missed_flip_swings": miss_flip,
            "missed_big_swings": miss_big,
            "waiver_adds_count": adds_count,
            "waiver_fp_total": waiver_fp,
            "waiver_games": stats.waiver_games,
            "waiver_fppg": round(waiver_fp / stats.waiver_games, 2) if stats.waiver_games > 0 else 0.0,
            "fp_per_add": round(fp_per_add, 1),
            # H51: the same players, split by where each counts (the ADD BUDGET
            # table's counting): this week's adds, earlier weeks' claims, none
            "joined_week_adds": split["week_adds"],
            "joined_claims": split["claims"],
            "joined_claim_weeks": split["claim_weeks"],
            "joined_no_budget": split["no_budget"],
            "roster_games": sg["roster_games"],
            "roster_games_league_avg": round(sg["league_avg"], 1),
            "roster_games_z_score": round(sg["z_score"], 2),
            "roster_games_adjustment": round(games_adj, 1),
            "starts": stats.starts,
            "record": str(data.get_manager_record(manager)),
        })
    
    return report_card_order(cards)


def report_card_order(cards: list) -> list:
    """Report cards in published order: overall_score, highest first.

    The tiebreak is the week's fantasy points (`weekly_fp`), the thing the
    card grades. It used to be the manager's NAME -- an alphabetical rule
    nobody made -- while the drafting prompt said "letter grade, then Total
    FP", and report cards carry no total_fp, so that tiebreak could not run
    at all (10-15). check_draft holds the draft to this same function.

    Equal on both is a tie no rule covers. It is not resolved silently:
    each tied card gets `tied_with`, and check_draft reports it as a finding.
    It does not raise here, because a week with nothing played (every card
    0 and 0.0) would then take the whole stats report down over a display
    order. Within a tie the incoming order is kept, and labelled as such.
    """
    def key(c):
        return (c["overall_score"], round(float(c["weekly_fp"]), 2))
    groups: dict = {}
    for c in cards:
        groups.setdefault(key(c), []).append(c["manager"])
    for c in cards:
        others = [m for m in groups[key(c)] if m != c["manager"]]
        if others:
            c["tied_with"] = others
        else:
            c.pop("tied_with", None)
    return sorted(cards, key=lambda c: (-c["overall_score"], -float(c["weekly_fp"])))


def career_honors(leaguehistory) -> dict:
    """{manager: {titles, playoff_titles, seasons_completed}} from LEAGUEHISTORY.

    LEAGUEHISTORY.xlsx is the ONLY file in the project that counts the two
    seasons played before the current rules, so it is the only honest source
    for career honours. Everything else -- all_standings, RECORDS,
    manager_careers -- starts at 2017-18 and is two seasons short.

    That asymmetry is deliberate and the league knows about it. The danger is
    not the asymmetry, it is substituting one scope for the other without
    saying so: an 11-season title count quietly replaced by a 9-season one is
    a smaller number that still looks like a real number.

    Returns {} when LEAGUEHISTORY is unavailable. Callers must treat that as
    "unknown" and leave the field out, never as zero.
    """
    honors = {}
    if leaguehistory is None:
        return honors
    try:
        if leaguehistory.empty:
            return honors
        columns = set(leaguehistory.columns)
    except AttributeError:
        return honors
    if "manager_name" not in columns:
        return honors

    def whole(row, column):
        if column not in columns:
            return None
        value = row.get(column)
        try:
            if value is None or value != value:   # NaN
                return None
            return int(value)
        except (TypeError, ValueError):
            return None

    for _, row in leaguehistory.iterrows():
        manager = row.get("manager_name")
        if not manager:
            continue
        honors[manager] = {
            "titles": whole(row, "titles_won"),
            "playoff_titles": whole(row, "playoff_championships"),
            "seasons_completed": whole(row, "seasons_completed"),
        }
    return honors


def keeper_quality_from(keeper_watch: Optional[dict], managers) -> tuple:
    """({manager: keeper quality in FPPG}, {manager: his five likeliest
    keepers}). Keeper quality (keepability v3; Nick, 10-29, design section 6
    option b) is the expected level of a team's keepers: the sum over his
    roster of keep chance at K = 5 times the player's v3 level (FPPG),
    divided by 5. Empty without a keeper watch; RAISES on a table without v3
    keep chances or levels."""
    if not keeper_watch:
        return {}, {}
    from .keepability_v3 import LINE_UNDECIDED
    players = keeper_watch.get("players", [])
    missing = [p.get("player_name") for p in players
               if p.get("keep_k5") is None or p.get("level") is None]
    if missing:
        raise ValueError(f"keeper_watch has no v3 keep chance or level for {missing[:5]}")
    quality, top = {}, {}
    for manager in managers:
        mine = sorted((p for p in players if p.get("manager") == manager), key=lambda p: p["rank"])
        quality[manager] = round(sum(p["keep_k5"] * p["level"] for p in mine) / LINE_UNDECIDED, 1)
        top[manager] = [p["player_name"] for p in mine[:LINE_UNDECIDED]]
    return quality, top


def build_power_rankings(
    title_odds: TitleOddsResult,
    records: dict,
    leaguehistory: "pd.DataFrame" = None,
    keeper_watch: dict = None,
    same_race: bool = True,
) -> list[dict]:
    """Build power rankings section.

    same_race: last week's stored odds are the same race's. The final
    regular-season week's report is the first to hold playoff odds, and last
    week's are title odds: no trend (None), never one minus the other (C3).
    
    When keeper_watch is provided (keepability v3), a keeper_quality is
    computed for each team -- the expected FPPG level of his likely keepers:
    sum of keep chance (K = 5) x v3 level, over 5 -- and used as the LAST sort term,
    after title odds and expected wins. It breaks ties; it does not
    override the projected finish.
    """
    from .data_loader import MANAGER_TO_TEAM
    
    rankings = []
    
    # Get career stats from all-time records
    career_stats = records.get("all_time", {}).get("manager_careers", {})
    
    # Both honours come from LEAGUEHISTORY. They used to come from different
    # places -- titles from here, playoff championships from manager_careers,
    # whose playoff_titles were never backfilled and sat at placeholder zeros.
    # The 2025-26 week-22 report shipped "playoff_championships": 1, 0, 0, 0
    # against a true 3, 2, 3, 2. Same row, two scopes, one of them fiction.
    honors = career_honors(leaguehistory)
    championships = {m: h["titles"] for m, h in honors.items()
                     if h.get("titles") is not None}
    
    # Keeper quality (keepability v3; Nick, 10-29, design section 6 option b):
    # the expected level of each team's keepers -- the sum over his roster of
    # keep chance at K = 5 times the player's v3 level (FPPG), divided by 5.
    # A team whose likely keepers score more ranks higher. In FPPG. It breaks
    # ties only (sort_key below). top_5_keepers: his five likeliest keepers
    # (the line at 5 while the Cup is undecided). The v2.2 average retired.
    keeper_quality, top_5_keepers = keeper_quality_from(keeper_watch, MANAGERS)
    
    # Sort by title odds (optionally blended with keeper quality)
    # If keeper data available: 80% title odds + 20% keeper quality (normalized)
    def sort_key(m):
        # Title odds first, then the PROJECTED FINISH, then keeper quality.
        #
        # This used to be 0.80 * odds + 0.20 * keeper_quality, with expected
        # wins only breaking an exact tie of that blend. That is fine while
        # odds separate the field -- but once two managers are eliminated
        # their odds are both 0.0, the 20% term becomes 100% of the signal,
        # and keeper quality alone decides the order. Measured at week 16 of
        # 2025-26: Hayden (4-12, keeper quality 73.1) ranked third and
        # Garrett (6-10, keeper quality 71.3) fourth, contradicting the
        # Projected Finish Distribution printed directly above it, which gave
        # Garrett 81.14% to finish third and Hayden 81.26% to finish fourth.
        # One section, two orderings, opposite conclusions.
        #
        # Expected wins now outranks keeper quality, so this table cannot
        # disagree with the projection beside it. Keeper quality still breaks
        # genuine ties, which is what it was added for.
        return (title_odds.title_odds[m],
                expected_standing(title_odds.expected_record[m]),
                keeper_quality.get(m, 0.0) if keeper_quality else 0.0)
    
    sorted_managers = sorted(MANAGERS, key=sort_key, reverse=True)
    
    for rank, manager in enumerate(sorted_managers, 1):
        record = title_odds.current_records[manager]
        
        delta = title_odds.title_odds_delta.get(manager)
        if delta is not None:
            if delta > 1:
                trend = "up"
            elif delta < -1:
                trend = "down"
            else:
                trend = "flat"
            trend_value = abs(delta)
        else:
            trend = "flat"
            trend_value = 0
        if not same_race:
            trend, trend_value = None, None
        
        # Career record for this manager
        career = career_stats.get(manager, {})
        career_wins = career.get("total_wins", 0)
        career_losses = career.get("total_losses", 0)
        career_win_pct = career.get("win_pct", 0)
        
        rankings.append({
            "rank": rank,
            "manager": manager,
            "team_name": MANAGER_TO_TEAM.get(manager, manager),
            "record": str(record),
            "title_odds": title_odds.title_odds[manager],
            "trend": trend,
            "trend_value": trend_value,
            "expected_record": format_expected_record(title_odds.expected_record[manager]),
            "magic_number": title_odds.magic_numbers.get(manager),
            "finish_distribution": title_odds.finish_distribution[manager],
            "career_record": f"{career_wins}-{career_losses}" if career_wins > 0 else None,
            "career_win_pct": career_win_pct,
            # None, not 0, for the same reason as playoff_championships
            # below: a manager with six titles reading "0" is a
            # statement, and an unreadable LEAGUEHISTORY is not one.
            "championships": honors.get(manager, {}).get("titles"),
            # Playoff bracket championships -- distinct from regular-season
            # titles, and from the same source as them. None, not 0, when
            # LEAGUEHISTORY is unavailable: absent reads as unknown, whereas
            # zero reads as a fact and is indistinguishable from a real zero.
            "playoff_championships": honors.get(manager, {}).get("playoff_titles"),
            "keeper_quality": keeper_quality.get(manager),
            "top_5_keepers": top_5_keepers.get(manager, []),
        })
    
    return rankings


def build_best_worst(report: WeeklyReport, data: FantasyData, week: int) -> dict:
    """Build best/worst of the week section."""
    # Best single games
    all_games = []
    for ps in report.all_player_stats:
        for game in ps.game_logs:
            if game["started"] and not game["is_injured"]:
                all_games.append({
                    "player_name": ps.player_name,
                    "nba_team": ps.nba_team,
                    "manager": ps.manager,
                    "date": game["date"],
                    "fantasy_points": game["fantasy_points"],
                    "nba_opponent": game.get("nba_opponent", ""),
                })
    
    all_games.sort(key=lambda x: x["fantasy_points"], reverse=True)
    best_games = all_games[:5]
    worst_games = sorted(all_games, key=lambda x: x["fantasy_points"])[:5]
    
    # Best waiver pickups (from report)
    waiver_performances = []
    for manager in MANAGERS:
        stats = report.manager_stats[manager]
        for waiver_player in stats.waiver_adds:
            if waiver_player in stats.player_stats:
                ps = stats.player_stats[waiver_player]
                if ps.games_started > 0:
                    waiver_performances.append({
                        "player_name": waiver_player,
                        "nba_team": ps.nba_team,
                        "manager": manager,
                        "games": ps.games_started,
                        "total_fp": ps.total_fp,
                        "fppg": ps.fppg,
                    })
    
    # Sort by total FP descending (most productive first)
    waiver_performances.sort(key=lambda x: x["total_fp"], reverse=True)
    
    # All waivers included - no limit
    best_waivers = waiver_performances
    
    # Best available free agents with game counts
    free_agents = data.get_free_agents()
    best_fa = []
    
    # Get date ranges for NEXT week and the week after (for FA pickup recommendations)
    # When reporting on week N, we want to show games for week N+1 and N+2
    this_week_dates = []  # Actually next week (week + 1)
    next_week_dates = []  # Week after (week + 2)
    for w in data.schedule.get("weeks", []):
        if w["week"] == week + 1:
            from datetime import datetime, timedelta
            start = datetime.strptime(w["start_date"], "%Y-%m-%d").date()
            end = datetime.strptime(w["end_date"], "%Y-%m-%d").date()
            current = start
            while current <= end:
                this_week_dates.append(current)
                current += timedelta(days=1)
        elif w["week"] == week + 2:
            from datetime import datetime, timedelta
            start = datetime.strptime(w["start_date"], "%Y-%m-%d").date()
            end = datetime.strptime(w["end_date"], "%Y-%m-%d").date()
            current = start
            while current <= end:
                next_week_dates.append(current)
                current += timedelta(days=1)
    
    # Count games per team for this week and next week
    def count_team_games(dates_list):
        team_games = {}
        for d in dates_list:
            games = data.get_nba_games_for_date(d)
            for game in games:
                home = game.get("home_team", "")
                away = game.get("away_team", "")
                if home:
                    team_games[home] = team_games.get(home, 0) + 1
                if away:
                    team_games[away] = team_games.get(away, 0) + 1
        return team_games
    
    this_week_team_games = count_team_games(this_week_dates)
    next_week_team_games = count_team_games(next_week_dates)
    
    # Build set of injured player names from INJURY_OVERRIDES
    injured_players = set()
    for player in data.injury_overrides.get("players", []):
        player_name = player.get("player_name", "")
        out_weeks = player.get("out_weeks", [])
        # Exclude if player has ANY weeks they're out for
        if player_name and out_weeks:
            injured_players.add(player_name)
    
    if not free_agents.empty:
        # Filter out injured players before sorting
        if injured_players:
            free_agents = free_agents[~free_agents["player_name"].isin(injured_players)]
        
        fa_sorted = free_agents.sort_values("projectedFPPG", ascending=False)
        for _, row in fa_sorted.head(5).iterrows():
            nba_team = row.get("player_nba_team", "")
            best_fa.append({
                "player_name": row["player_name"],
                "positions": row.get("player_position(s)", ""),
                "nba_team": nba_team,
                "projected_fppg": row.get("projectedFPPG", 0),
                "games_this_week": this_week_team_games.get(nba_team, 0),
                "games_next_week": next_week_team_games.get(nba_team, 0),
            })
    
    return {
        "best_games": best_games,
        "worst_games": worst_games,
        "best_waivers": best_waivers,
        "best_free_agents": best_fa,
    }


def build_team_stats(report: WeeklyReport) -> list[dict]:
    """Build team stats section: the week's s.2a counts (modules/team_stats,
    through weekly_stats), points per start and the positional breakdown."""
    stats = []
    
    for manager in MANAGERS:
        ms = report.manager_stats[manager]
        
        # Calculate positional FPPG
        guard_fppg = ms.guard_stats.total_fp / ms.guard_stats.games if ms.guard_stats.games > 0 else 0
        forward_fppg = ms.forward_stats.total_fp / ms.forward_stats.games if ms.forward_stats.games > 0 else 0
        center_fppg = ms.center_stats.total_fp / ms.center_stats.games if ms.center_stats.games > 0 else 0
        
        stats.append({
            "manager": manager,
            "team_name": MANAGER_TO_TEAM.get(manager, manager),
            "weekly_fp": ms.total_fp,
            "starts": ms.starts,
            "points_per_start": round(ms.points_per_start, 2),
            "roster_games": ms.roster_games,
            "missed_games": ms.missed_games,
            "bench_games": ms.bench_games,
            "vs_projection_pct": ms.vs_projection_pct,
            "positional_stats": {
                "guard": {
                    "total_fp": ms.guard_stats.total_fp,
                    "games": ms.guard_stats.games,
                    "fppg": round(guard_fppg, 2),
                    "players": ms.guard_stats.players,
                },
                "forward": {
                    "total_fp": ms.forward_stats.total_fp,
                    "games": ms.forward_stats.games,
                    "fppg": round(forward_fppg, 2),
                    "players": ms.forward_stats.players,
                },
                "center": {
                    "total_fp": ms.center_stats.total_fp,
                    "games": ms.center_stats.games,
                    "fppg": round(center_fppg, 2),
                    "players": ms.center_stats.players,
                },
            },
        })
    
    # Sort by total FP descending
    stats.sort(key=lambda x: x["weekly_fp"], reverse=True)
    return stats


def build_player_of_week(report: WeeklyReport) -> dict:
    """Determine Player of the Week with best game details."""
    # Get all qualified players (min 2 GP, healthy starter)
    candidates = []
    
    for ps in report.all_player_stats:
        if ps.games_started < 2:
            continue
        
        # His share of the team's points (%)
        manager_stats = report.manager_stats[ps.manager]
        team_share = (ps.total_fp / manager_stats.total_fp * 100) if manager_stats.total_fp > 0 else 0
        
        # His points vs projection as a delta from 100%
        # e.g., if vs_projection_pct is 111.3%, vs_projection is +11.3
        player_vs_projection = None
        if ps.vs_projection_pct is not None:
            player_vs_projection = ps.vs_projection_pct - 100.0
        
        # Get best game details
        best_game_info = None
        if ps.best_game:
            bg = ps.best_game
            best_game_info = {
                "date": bg.get("date", ""),
                "opponent": bg.get("nba_opponent", ""),
                "fantasy_points": bg.get("fantasy_points", 0),
            }
        
        candidates.append({
            "player_name": ps.player_name,
            "manager": ps.manager,
            "total_fp": ps.total_fp,
            "fppg": ps.fppg,
            "games": ps.games_started,
            "team_share": team_share,  # % of team total (for selection tiers)
            "vs_projection": player_vs_projection,  # Delta from 100% (e.g., +11.3 means 111.3%)
            "nba_team": ps.nba_team,
            "best_game": best_game_info,
        })
    
    if not candidates:
        return None
    
    # Sort by total FP, then FPPG
    candidates.sort(key=lambda x: (x["total_fp"], x["fppg"]), reverse=True)
    
    # Apply qualification tiers
    top_total = sorted(candidates, key=lambda x: x["total_fp"], reverse=True)
    top_fppg = sorted(candidates, key=lambda x: x["fppg"], reverse=True)
    
    top_4_total = set(c["player_name"] for c in top_total[:4])
    top_4_fppg = set(c["player_name"] for c in top_fppg[:4])
    top_8_total = set(c["player_name"] for c in top_total[:8])
    
    winner = None
    
    # Tier 1: Top 4 total AND top 4 FPPG AND team_share >= 15%
    for c in candidates:
        if (c["player_name"] in top_4_total and 
            c["player_name"] in top_4_fppg and 
            c["team_share"] >= 15):
            winner = c
            break
    
    # Tier 2: Top 8 total AND top 4 FPPG AND team_share >= 15%
    if not winner:
        for c in candidates:
            if (c["player_name"] in top_8_total and 
                c["player_name"] in top_4_fppg and 
                c["team_share"] >= 15):
                winner = c
                break
    
    # Tier 3: Top 4 total AND team_share >= 10%
    if not winner:
        for c in candidates:
            if c["player_name"] in top_4_total and c["team_share"] >= 10:
                winner = c
                break
    
    # Fallback: Highest total FP
    if not winner:
        winner = candidates[0]
    
    # Get honorable mentions
    honorable = [c for c in candidates if c["player_name"] != winner["player_name"]][:2]
    
    return {
        "winner": winner,
        "honorable_mentions": honorable,
    }


def build_scoring_trends(records: dict, current_week: int) -> dict:
    """
    Build scoring trends section showing each manager's recent trajectory.
    
    Returns dict with:
    - last_5_weeks: list of scores
    - last_5_avg: average of last 5 weeks
    - last_3_avg: average of last 3 weeks (more recent trend)
    - season_avg: full season average
    - trend: "hot", "cold", or "stable"
    - trend_description: human-readable description
    """
    weekly_scores = records.get("weekly_scores", {})
    
    trends = {}
    for manager, scores_list in weekly_scores.items():
        if not scores_list:
            continue
        
        # Extract just the scores, sorted by week
        sorted_scores = sorted(scores_list, key=lambda x: x["week"])
        all_scores = [s["score"] for s in sorted_scores]
        
        # Calculate averages
        season_avg = sum(all_scores) / len(all_scores) if all_scores else 0
        
        last_5 = all_scores[-5:] if len(all_scores) >= 5 else all_scores
        last_5_avg = sum(last_5) / len(last_5) if last_5 else 0
        
        last_3 = all_scores[-3:] if len(all_scores) >= 3 else all_scores
        last_3_avg = sum(last_3) / len(last_3) if last_3 else 0
        
        # Determine trend based on last 3 vs season average
        if season_avg > 0:
            pct_diff = (last_3_avg - season_avg) / season_avg * 100
            
            if pct_diff >= 8:
                trend = "hot"
                trend_desc = f"averaging {last_3_avg:.1f} over last 3 weeks, {pct_diff:.1f}% above season average"
            elif pct_diff <= -8:
                trend = "cold"
                trend_desc = f"averaging {last_3_avg:.1f} over last 3 weeks, {abs(pct_diff):.1f}% below season average"
            else:
                trend = "stable"
                trend_desc = f"averaging {last_3_avg:.1f} over last 3 weeks, in line with season average"
        else:
            trend = "stable"
            trend_desc = "insufficient data"
        
        # Get week-over-week trajectory
        if len(all_scores) >= 2:
            recent_trajectory = []
            for i in range(max(0, len(all_scores) - 3), len(all_scores)):
                if i > 0:
                    diff = all_scores[i] - all_scores[i-1]
                    # Use Unicode escape sequences for arrows
                    if diff > 50:
                        recent_trajectory.append("^")  # up arrow
                    elif diff < -50:
                        recent_trajectory.append("v")  # down arrow
                    else:
                        recent_trajectory.append("->")  # right arrow
            trajectory_str = "".join(recent_trajectory)
        else:
            trajectory_str = ""
        
        trends[manager] = {
            "last_5_weeks": last_5,
            "last_5_avg": round(last_5_avg, 1),
            "last_3_avg": round(last_3_avg, 1),
            "season_avg": round(season_avg, 1),
            "trend": trend,
            "trend_description": trend_desc,
            "trajectory": trajectory_str,
            "current_week_score": all_scores[-1] if all_scores else 0,
            "weeks_played": len(all_scores),
        }
    
    return trends


def build_rosters(data: FantasyData) -> dict:
    """
    Build a simple roster mapping for each manager.
    
    Returns dict mapping manager name to list of player names.
    Used by LLM to connect NBA news to fantasy implications.
    
    Uses config/ROSTERS.json if it exists, otherwise falls back to LINEUPS.
    """
    from .projections import load_rosters_from_config
    
    # Try loading from config file first
    config_rosters = load_rosters_from_config()
    if config_rosters:
        return config_rosters
    
    # Fall back to LINEUPS
    rosters = {}
    
    # Get the most recent week's lineups to determine current rosters
    max_week = data.lineups['week'].max()
    recent_lineups = data.lineups[data.lineups['week'] == max_week]
    
    for manager in MANAGERS:
        # Get all unique players on this manager's roster from recent lineups
        manager_players = recent_lineups[
            recent_lineups['manager'] == manager
        ]['player_name'].unique().tolist()
        
        rosters[manager] = sorted(manager_players)
    
    return rosters


def build_current_streaks(records: dict) -> dict:
    """
    Build current win/loss streaks for each manager, plus season-longest streaks.
    
    Returns dict mapping manager -> {win_streak, loss_streak, season_longest_win, season_longest_loss}.
    
    Handles both old format (current_win_streak/current_loss_streak dicts)
    and new format (current_streaks with win/loss keys per manager).
    """
    season_records = records.get("season_records", {})
    
    # Get season-longest streaks
    season_longest_win = season_records.get("season_longest_win_streak", {})
    season_longest_loss = season_records.get("season_longest_loss_streak", {})
    
    # Check for new format first
    if "current_streaks" in season_records:
        streaks = {}
        for manager in MANAGERS:
            mgr_streaks = season_records["current_streaks"].get(manager, {})
            longest_win = season_longest_win.get(manager, {})
            longest_loss = season_longest_loss.get(manager, {})
            streaks[manager] = {
                "win_streak": mgr_streaks.get("win", 0),
                "loss_streak": mgr_streaks.get("loss", 0),
                "season_longest_win_streak": longest_win.get("length", 0),
                "season_longest_win_weeks": f"{longest_win.get('start_week', 0)}-{longest_win.get('end_week', 0)}" if longest_win.get("length", 0) > 0 else None,
                "season_longest_loss_streak": longest_loss.get("length", 0),
                "season_longest_loss_weeks": f"{longest_loss.get('start_week', 0)}-{longest_loss.get('end_week', 0)}" if longest_loss.get("length", 0) > 0 else None,
            }
        return streaks
    
    # Fall back to old format
    win_streaks = season_records.get("current_win_streak", {})
    loss_streaks = season_records.get("current_loss_streak", {})
    
    streaks = {}
    for manager in MANAGERS:
        longest_win = season_longest_win.get(manager, {})
        longest_loss = season_longest_loss.get(manager, {})
        streaks[manager] = {
            "win_streak": win_streaks.get(manager, 0),
            "loss_streak": loss_streaks.get(manager, 0),
            "season_longest_win_streak": longest_win.get("length", 0),
            "season_longest_win_weeks": f"{longest_win.get('start_week', 0)}-{longest_win.get('end_week', 0)}" if longest_win.get("length", 0) > 0 else None,
            "season_longest_loss_streak": longest_loss.get("length", 0),
            "season_longest_loss_weeks": f"{longest_loss.get('start_week', 0)}-{longest_loss.get('end_week', 0)}" if longest_loss.get("length", 0) > 0 else None,
        }
    
    return streaks


def build_season_health(data: FantasyData) -> dict:
    """
    Season-long health per manager (was "season injury burden"), from
    modules/team_stats.season_health, the one definition (s.2a):
    - missed games: roster games a player didn't play (is_injured: hurt,
      resting or otherwise out), any non-IL slot, bench included
    - IL games: every game a player in an IL slot had, played or not
    - IL games played: the IL games he did play (in il_games, never in games out)
    - games out = missed games + the IL games he didn't play
    - out rate = games out / all games (roster games + IL games)
    - missed rate = missed games / roster games

    Returns {manager: {"missed_games", "missed_rate_pct", "roster_games",
    "top_missed", "out_rate_pct", "games_out", "all_games", "il_games",
    "il_played", "il_players"}}.
    """
    from . import team_stats as ts
    health = ts.season_health(data)
    out = {}
    for manager in MANAGERS:
        h = health.get(manager)
        if h is None:
            raise ValueError(f"season health: no rows for {manager} this season")
        missed_pct = (h["missed_games"] / h["roster_games"] * 100) if h["roster_games"] > 0 else 0.0
        out_pct = (h["games_out"] / h["all_games"] * 100) if h["all_games"] > 0 else 0.0
        out[manager] = {
            "missed_games": h["missed_games"],
            "missed_rate_pct": round(missed_pct, 1),
            "roster_games": h["roster_games"],
            "top_missed": h["top_missed"],
            "out_rate_pct": round(out_pct, 1),
            "games_out": h["games_out"],
            "all_games": h["all_games"],
            "il_games": h["il_games"],
            "il_played": h["il_played"],
            "il_players": h["il_players"],
        }
    return out


class TeamHealthInputError(ValueError):
    """Current Team Health refuses rather than default: an IL file for
    another week, or no statement about the tags at all."""


def _md(d) -> str:
    return f"{d.month:02d}-{d.day:02d}"


def _tilde(x: float) -> str:
    s = f"{x:.1f}"
    return s[:-2] if s.endswith(".0") else s


def build_current_team_health(
    data: FantasyData,
    week: int,
    injury_overrides: dict = None,
    injury_statuses=None,
    il_state: dict = None,
    decided: dict = None,
) -> dict:
    """
    Each team's health entering week N+1: the share of its projected FPPG
    that is available, and who is not, and why.

    Unavailable (STATUS task 20; Nick, 11-02, after the week 2 issue printed
    Garrett at 100.0% with Kon Knueppel in his IL slot for all of week 3):
      1. every player in an IL slot for week N+1 (data/IL_SLOTS.json, or
         data.il_slots / il_state): out the whole week, whatever his tag
         (rule 5). Why: "IL slot".
      2. an OFS tag: out for the season (absence precedence step 0).
      3. an INJURY_OVERRIDES entry covering the week, as before: out_weeks
         -> out; return_week with return_games/total_week_games -> the
         missed share. Why: "override, back MM-DD".
      4. a Q/D/O tag with no override touching the week
         (absence.tag_suppressed): the games the absence model expects him
         to miss of his team's games that week -- absence.missed_distribution,
         the chain the simulators draw from, anchored on the week's first
         day as theirs is. A tag alone costs at most MAX_TAG_GAMES games.
         Why: "O tag, expected to miss ~1.6 of 4 games".
         A live plays entry (injury_statuses.decided["plays"], as every
         simulator reads it) ends the tag at its date: only his games before
         it can be missed, and none of them this week is not counted at all.
         Why: "O tag, plays from 12-23: expected to miss ~1 of 4 games".
         Week N+1 in progress (the hub, all week): only the games he has left,
         the days after the last one in the player log. Why: "Q tag, expected
         to miss ~0.6 of 3 games left"; with none, "Q tag, no games left this
         week" (still listed: he is tagged).

    The weighting is PLAYERLIST's projected FPPG, as before.

    RAISES (TeamHealthInputError) on an IL state for a week other than N+1,
    and on injury_statuses None (no statement about the tags). A run
    explicitly priced without tags (fetch_injury_statuses.Tags.none(): --fast,
    --repro, --allow-no-injury-statuses, all recorded in the report metadata)
    counts IL slots and overrides and says the tags were not counted
    ("tags": "not counted ...").

    Args:
        data: FantasyData container
        week: the report week (health is for week + 1)
        injury_overrides: INJURY_OVERRIDES data (default data.injury_overrides)
        injury_statuses: the run's Yahoo tags (rostered player -> tag)
        il_state: {"fantasy_week", "slots"}; default data.il_slots, else the
            checked file (roster_plan.load_il_slots)
        decided: Tags.decided (the plays entries); default injury_statuses'
            own. The hub passes the tag record's: its tags are a plain dict.
    """
    from . import absence
    from .roster_plan import load_il_slots, check_against_rosters
    from .simulator_betting import schedule_week_dates, team_season_dates

    if injury_overrides is None:
        injury_overrides = data.injury_overrides if data.injury_overrides else {"players": []}
    if injury_statuses is None:
        raise TeamHealthInputError(
            "Current Team Health needs the run's injury tags (a Q/D/O player misses games, an "
            "OFS player the season): pass injury_statuses, or Tags.none() for a run priced "
            "without tags")
    no_tags = bool(getattr(injury_statuses, "free_agents_assumed_healthy", False)) and \
        not len(injury_statuses)
    tags = PlayerIndex(dict(injury_statuses))
    if decided is None:
        decided = getattr(injury_statuses, "decided", None)
    decided_ix = absence.decided_index(decided)

    target_week = week + 1
    week_dates = sorted(schedule_week_dates(data).get(target_week) or [])

    # Load player projections (and NBA teams) from PLAYERLIST
    playerlist = data.playerlist
    proj_by_player = PlayerIndex()
    team_by_player = PlayerIndex()
    for _, row in playerlist.iterrows():
        name = row['player_name']
        proj_by_player[name] = float(row.get('projectedFPPG', 0) or 0)
        team_by_player[name] = str(row.get('player_nba_team') or "").upper()

    rosters = data.get_current_rosters() if hasattr(data, 'get_current_rosters') \
        else get_rosters_from_lineups(data.lineups)

    # Who sits in an IL slot for week N+1
    if week_dates:
        il = il_state if il_state is not None else getattr(data, "il_slots", None)
        if il is None:
            il = load_il_slots(getattr(data, "base_path", "."), data)
        if int(il.get("fantasy_week", -1)) != target_week:
            raise TeamHealthInputError(
                f"the IL state is for fantasy week {il.get('fantasy_week')}, and Current Team "
                f"Health is for week {target_week}: re-run the roster sync "
                "(python scripts/sync_transactions.py --week N --apply, or --il-only)")
        check_against_rosters(il, rosters)
        il_slots = {m: PlayerIndex({n: True for n in v}) for m, v in (il.get("slots") or {}).items()}
        il_week = target_week
    else:
        # After the last week of the schedule there is no week N+1: no IL
        # state or tag game to count. Overrides only, and said so.
        il_slots, il_week = {}, None

    # Build injury lookup: player -> {out_weeks, notes, return fields}
    injury_lookup = PlayerIndex()
    for entry in injury_overrides.get("players", []):
        player_name = entry.get("player_name", "")
        injury_lookup[player_name] = {
            "out_weeks": entry.get("out_weeks", []),
            "notes": entry.get("notes", ""),
            "return_week": entry.get("return_week"),
            "return_games": entry.get("return_games"),
            "total_week_games": entry.get("total_week_games"),
            "return_notes": entry.get("return_notes", ""),
            "return_date": absence.parse_return_date(entry.get("return_date"), player_name),
            "out_from": absence.parse_out_from(entry.get("out_from")),
        }

    week_start = {int(w["week"]): date.fromisoformat(str(w["start_date"])[:10])
                  for w in (data.schedule or {}).get("weeks", [])}
    season_dates = team_season_dates(data) if week_dates else {}

    # E5: the week in progress: a game already played is not one he can still miss
    log = getattr(data, "playerlog", None)
    banked = {date.fromisoformat(str(d)[:10]) for d in log["date"].dropna().unique()} & set(week_dates) \
        if log is not None and len(log) else set()
    last_played = max(banked) if banked else None
    left = " left" if banked else ""

    def back_date(info):
        if info["return_date"] is not None:
            return info["return_date"]
        if info["return_week"] is not None and int(info["return_week"]) in week_start:
            return week_start[int(info["return_week"])]
        return None

    def override_why(info):
        d = back_date(info)
        return f"override, back {_md(d)}" if d is not None else "override, no return date"

    teams = {}
    returning_players = []

    for manager in MANAGERS:
        roster = rosters.get(manager, [])
        slot = il_slots.get(manager) or PlayerIndex()

        total_fppg = 0.0
        injured_fppg = 0.0
        injured_players = []

        for player in roster:
            proj = proj_by_player.get(player, 0)
            total_fppg += proj
            info = injury_lookup.get(player)
            tag = tags.get(player)
            remaining = None
            if info is not None:
                remaining = sum(1 for w in info["out_weeks"] if w >= target_week)

            # 1. an IL slot: out the whole week, whatever his tag (rule 5)
            if player in slot:
                injured_fppg += proj
                injured_players.append({
                    "player": player, "proj_fppg": round(proj, 1),
                    "notes": info["notes"] if info else "",
                    "remaining_weeks": remaining if remaining else 1,
                    "is_season_long": bool(info and len(info["out_weeks"]) >= 18)
                                      or absence.season_out(tag),
                    "status": "out", "availability_pct": 0,
                    "source": "il_slot", "why": "IL slot",
                })
                continue

            # 2. OFS: out for the season (precedence step 0)
            if absence.season_out(tag):
                injured_fppg += proj
                injured_players.append({
                    "player": player, "proj_fppg": round(proj, 1),
                    "notes": info["notes"] if info else "",
                    "remaining_weeks": remaining or 0, "is_season_long": True,
                    "status": "out", "availability_pct": 0,
                    "source": "season_out", "why": "OFS tag, out for the season",
                })
                continue

            if info is not None:
                out_weeks = info["out_weeks"]
                return_week = info["return_week"]
                return_games = info["return_games"]
                total_week_games = info["total_week_games"]

                # 3a. override: fully out this week
                if target_week in out_weeks:
                    injured_fppg += proj
                    injured_players.append({
                        "player": player, "proj_fppg": round(proj, 1),
                        "notes": info["notes"], "remaining_weeks": remaining,
                        "is_season_long": len(out_weeks) >= 18,
                        "status": "out", "availability_pct": 0,
                        "source": "override", "why": override_why(info),
                    })
                    continue

                # 3b. override: returning this week with partial availability
                if return_week == target_week and return_games and total_week_games:
                    availability_pct = (return_games / total_week_games) * 100
                    injured_fppg += proj * (1 - return_games / total_week_games)
                    injured_players.append({
                        "player": player, "proj_fppg": round(proj, 1),
                        "notes": info["return_notes"] or info["notes"],
                        "remaining_weeks": 0, "is_season_long": False,
                        "status": "returning", "availability_pct": round(availability_pct, 0),
                        "return_games": return_games, "total_week_games": total_week_games,
                        "source": "override",
                        "why": f"{override_why(info)} ({return_games} of {total_week_games} games)",
                    })
                    returning_players.append({
                        "player": player, "manager": manager, "proj_fppg": round(proj, 1),
                        "return_games": return_games, "total_week_games": total_week_games,
                        "return_notes": info["return_notes"],
                    })
                    continue

            # 4. a Q/D/O tag no override governs this week: the absence model; and (IJ2)
            # a rest night, tagged or not: Out for "Rest" on the NBA report, that game only
            ctag = absence.chain_tag(tag) if tag is not None else None
            plays_from = absence.decided_for(decided, player, decided_ix)[1]
            night = plays_from.night if isinstance(plays_from, absence.AfterRest) else None
            if (ctag is None and night is None) or not week_dates or no_tags:
                continue
            if info is not None and absence.tag_suppressed(
                    target_week, week_dates, info["out_weeks"], info["return_week"],
                    info["out_from"]):
                continue
            team = team_by_player.get(player)
            if not team:
                raise TeamHealthInputError(f"{player} ({manager}) is tagged {tag} but has no NBA "
                                           "team in PLAYERLIST: his games can't be counted")
            games = [d for d in season_dates.get(team, []) if week_dates[0] <= d <= week_dates[-1]
                     and (last_played is None or d > last_played)]
            n = len(games)
            if night is not None and night not in games:
                continue                        # IJ2: his rest night was another week's game
            open_games = n if plays_from is None else sum(1 for d in games if d < plays_from)
            if plays_from is not None and not open_games:
                continue                        # he plays every game of the week
            expected = 1.0 if night is not None else sum(
                p * min(r, open_games) for r, p in enumerate(absence.missed_distribution(ctag)))
            share = expected / n if n else 0.0
            injured_fppg += proj * share
            game_word = "game" if n == 1 else "games"
            injured_players.append({
                "player": player, "proj_fppg": round(proj, 1),
                "notes": "", "remaining_weeks": 0, "is_season_long": False,
                "status": "tagged", "availability_pct": round(100 * (1 - share), 0),
                "tag": ctag or "O", "expected_missed": round(expected, 2), "week_games": n,
                "source": "tag",
                "why": (f"{absence.rest_night_text(night)}, 1 of {n} {game_word}{left}" if night is not None else
                        f"{ctag} tag, no games left this week" if not n else
                        f"{ctag} tag, " + (f"plays from {plays_from:%m-%d}: " if plays_from else "")
                        + f"expected to miss ~{_tilde(expected)} of {n} {game_word}{left}"),
            })

        healthy_fppg = total_fppg - injured_fppg
        health_pct = (healthy_fppg / total_fppg * 100) if total_fppg > 0 else 100.0

        # Sort injured players by proj_fppg descending
        injured_players.sort(key=lambda x: -x["proj_fppg"])

        teams[manager] = {
            "health_pct": round(health_pct, 1),
            "injured_players": injured_players,
            "injured_fppg": round(injured_fppg, 1),
            "healthy_fppg": round(healthy_fppg, 1),
            "total_fppg": round(total_fppg, 1),
            "num_injured": len(injured_players),
        }

    # Create rankings (sorted by health_pct descending)
    rankings = sorted(MANAGERS, key=lambda m: -teams[m]["health_pct"])

    return {
        "as_of_week": target_week,
        "teams": teams,
        "rankings": rankings,
        "healthiest": rankings[0],
        "most_injured": rankings[-1],
        "returning_players": returning_players,  # Players with confirmed partial returns
        "counted": {
            "il_slots_week": il_week,
            "tags": ("not counted: this run was priced without tags" if no_tags
                     else "counted" if week_dates else "no week after this one"),
            "overrides": "counted",
        },
    }


# =============================================================================
# POSITIONAL SCORING BREAKDOWN
# =============================================================================


def build_positional_breakdown(data: FantasyData, week: int) -> dict:
    """
    Positional scoring breakdown (G/F/C) per manager for the season, through
    `week`: starts and starters' points by position group (modules/
    team_stats' starts: a starter whose game he played; data_loader.
    classify_position_group on each row's positions).

    Returns {"managers": {m: {"G"|"F"|"C": {"gp": starts, "total_fp",
    "fppg": points per start}, "total_gp", "total_fp"}}, "league_totals":
    {...}} (the keys stats_corner_viz draws).
    """
    from . import team_stats as ts
    S = ts.season_from_data(data)
    # summed in PLAYERLOG's own row order (numpy, as pandas sums a column):
    # the same totals to the last bit as this block has always printed
    order = {(str(d)[:10], str(m).strip(), str(n)): i for i, (d, m, n) in enumerate(
        zip(data.playerlog["date"], data.playerlog["manager"], data.playerlog["player_name"]))}
    agg: dict = {}
    for r in sorted((r for r in S.rows if r.week <= week and r.starter and r.appeared),
                    key=lambda r: order[(r.date, r.manager, r.player)]):
        g = classify_position_group(r.pos_str)
        for key in ((r.manager, g), ("*", g)):
            e = agg.setdefault(key, [0, []])
            e[0] += 1
            e[1].append(r.fp)

    def cell(key):
        gp, fps = agg.get(key, (0, []))
        # numpy's float, as pandas returns it: its round() is the one this
        # block has always printed (2186.95 -> 2187.0)
        fp = np.sum(np.array(fps, dtype=float)) if fps else 0.0
        return gp, fp

    managers_data = {}
    for mgr in MANAGERS:
        mgr_entry, total_gp, total_fp = {}, 0, 0.0
        for pos in ("G", "F", "C"):
            gp, fp = cell((mgr, pos))
            mgr_entry[pos] = {"gp": gp, "total_fp": round(fp, 1), "fppg": round(fp / gp, 2) if gp > 0 else 0.0}
            total_gp += gp
            total_fp += fp
        mgr_entry["total_gp"] = total_gp
        mgr_entry["total_fp"] = round(total_fp, 1)
        managers_data[mgr] = mgr_entry
    league_totals = {}
    for pos in ("G", "F", "C"):
        gp, fp = cell(("*", pos))
        league_totals[pos] = {"gp": gp, "total_fp": round(fp, 1), "fppg": round(fp / gp, 2) if gp > 0 else 0.0}
    return {"managers": managers_data, "league_totals": league_totals}


# =============================================================================
# BENCH REPORT
# =============================================================================


def build_bench_report(data: FantasyData, week: int) -> dict:
    """
    Season-long bench report per manager through `week` (modules/team_stats):
    bench games (roster games played on the bench scoring > 0), bench points
    (everything scored on the bench) and blunders (RECORDS.json's
    cumulative_blunders, read as team_stats.records_view's "blunders").

    Returns {"managers": {m: {"bench_games", "bench_points",
    "bench_points_per_week", "blunders"}}}.
    """
    from . import team_stats as ts
    S = ts.season_from_data(data)
    C = ts.counts(S, weeks=range(1, week + 1), starts_lost=False, swaps=False)
    rv = ts.records_view(data.records)
    managers_data = {}
    lu_order = {(str(d)[:10], str(m).strip(), str(n)): i for i, (d, m, n) in enumerate(
        zip(data.lineups["date"], data.lineups["manager"], data.lineups["player_name"]))}
    for mgr in MANAGERS:
        c = C[mgr]["total"] if mgr in C else ts.Counts()
        # everything scored on the bench, summed in LINEUPS' row order with
        # numpy (as pandas sums a column), so equal totals print equal
        fps = [r.fp for r in sorted((r for r in S.rows if r.manager == mgr and r.week <= week and r.bench
                                     and r.appeared), key=lambda r: lu_order[(r.date, r.manager, r.player)])]
        bench_points = round(np.sum(np.array(fps, dtype=float)) if fps else 0.0, 1)
        managers_data[mgr] = {
            "bench_games": c.bench_games,
            "bench_points": bench_points,
            "bench_points_per_week": round(bench_points / week, 1) if week > 0 else 0.0,
            "blunders": (rv.get(mgr) or {}).get("blunders", 0),
        }
    return {"managers": managers_data}


# =============================================================================
# RECORD BOOK SNAPSHOT
# =============================================================================


def _patch_cumulative_records(all_time: dict, data) -> None:
    """
    Patch cumulative all-time records with live current-season PLAYERLOG data.

    The backfill script stores ``historical_fp`` (all seasons except current) on
    career tables.  This function recomputes the current-season portion from the
    live PLAYERLOG and updates ``total_fp`` and ``gp`` so the Record Book stays
    fresh between backfill runs.
    """
    if not hasattr(data, "playerlog") or data.playerlog is None or data.playerlog.empty:
        return

    pl = data.playerlog
    if "started" in pl.columns:
        started = pl[pl["started"] == True]
    else:
        started = pl
    started = started[started["fantasy_points"].notna() & (started["fantasy_points"] != 0)]

    if started.empty:
        return

    # Current-season FP per (player, manager)
    current_fp_by_mgr = (
        started.groupby(["player_name", "manager"])
        .agg(fp=("fantasy_points", "sum"), gp=("fantasy_points", "size"))
        .to_dict("index")
    )
    # Current-season FP per player (pure, across all managers)
    current_fp_pure = (
        started.groupby("player_name")
        .agg(fp=("fantasy_points", "sum"), gp=("fantasy_points", "size"))
        .to_dict("index")
    )

    # Career baselines, recomputed rather than trusted.
    #
    # These entries carry historical_fp/historical_gp -- the player's career
    # total through the last COMPLETED season -- and this function rebuilds
    # total_fp as baseline + live. The baseline was written once by
    # backfill_player_records.py and never advanced, so after 2025-26 was
    # rolled into HISTORICAL_PLAYERLOG.json the stored baselines were a season
    # short: Jokic 28,134.7 against a real 31,975.5. The first run of a new
    # season with live data would have rebuilt his career total WITHOUT
    # 2025-26 and re-sorted the leaderboards on it.
    #
    # Deriving it here means it cannot drift again. "Healthy start" is
    # started AND had_game AND NOT is_injured, which is the definition that
    # reproduces the stored figures exactly.
    hist_rows = getattr(data, "historical_playerlog", None) or []
    baseline_pure, baseline_by_mgr = {}, {}
    for row in hist_rows:
        if row.get("season_key") == CURRENT_SEASON:
            continue
        if not (row.get("started") and row.get("had_game")) or row.get("is_injured"):
            continue
        fp = float(row.get("fantasy_points") or 0.0)
        name = row.get("player_name", "")
        for store, key in ((baseline_pure, name),
                           (baseline_by_mgr, (name, row.get("manager", "")))):
            slot = store.setdefault(key, [0.0, 0])
            slot[0] += fp
            slot[1] += 1

    def _baseline(entry, store, key):
        """The recomputed baseline, or the stored one if the log cannot see
        this player at all (a pre-2017-18 name, say)."""
        found = store.get(key)
        if not found:
            return entry.get("historical_fp"), entry.get("historical_gp", 0)
        return round(found[0], 1), found[1]

    # Patch by-manager career tables
    for key in ["career_total_fp_by_manager_top10", "franchise_player_top10"]:
        entries = all_time.get(key, [])
        if not entries:
            continue
        updated = False
        for e in entries:
            if e.get("historical_fp") is None:
                continue
            player = e.get("player_name", "")
            manager = e.get("manager", "")
            hist_fp, hist_gp = _baseline(e, baseline_by_mgr, (player, manager))
            if hist_fp is None:
                continue
            e["historical_fp"], e["historical_gp"] = hist_fp, hist_gp
            live = current_fp_by_mgr.get((player, manager), {"fp": 0.0, "gp": 0})
            e["total_fp"] = round(hist_fp + live["fp"], 1)
            e["gp"] = hist_gp + live["gp"]
            if e["gp"] > 0:
                e["fppg"] = round(e["total_fp"] / e["gp"], 2)
            updated = True
        if updated:
            entries.sort(key=lambda x: x.get("total_fp", 0), reverse=True)

    # Patch pure career tables (career_total_fp, career_fppg)
    for key in ["career_total_fp_top10", "career_fppg_top10"]:
        entries = all_time.get(key, [])
        if not entries:
            continue
        updated = False
        for e in entries:
            if e.get("historical_fp") is None:
                continue
            player = e.get("player_name", "")
            hist_fp, hist_gp = _baseline(e, baseline_pure, player)
            if hist_fp is None:
                continue
            e["historical_fp"], e["historical_gp"] = hist_fp, hist_gp
            live = current_fp_pure.get(player, {"fp": 0.0, "gp": 0})
            e["total_fp"] = round(hist_fp + live["fp"], 1)
            e["gp"] = hist_gp + live["gp"]
            if e["gp"] > 0:
                e["fppg"] = round(e["total_fp"] / e["gp"], 2)
            updated = True
        if updated:
            sort_key = "fppg" if "fppg" in key else "total_fp"
            entries.sort(key=lambda x: x.get(sort_key, 0), reverse=True)


def _rebuild_head_to_head(all_time: dict, data) -> None:
    # --- Rebuild the H2H matrix ---
    #
    # This used to start from a stored "head_to_head_historical" baseline
    # written once by backfill_player_records.py. Two things were wrong with
    # that. The baseline was never advanced when a season was rolled into
    # history, so it sat at 348 games while the real record was 394 -- the
    # first run of a new season would have rebuilt the matrix WITHOUT the
    # season just completed. And it was on the all-games scope while
    # all_time.h2h, the table most of the engine reads, is regular-season
    # only; the same newsletter showed Nick leading Garrett 46-20 in one
    # section and 43-17 in another.
    #
    # Both are fixed by deriving the baseline from all_matchups.json on the
    # regular-season scope, which is the documented convention for every
    # standings-shaped record. The stored key is refreshed from the same
    # computation so it cannot drift again.
    historical_h2h = {}
    for row in getattr(data, "all_matchups", None) or []:
        if row.get("season") == CURRENT_SEASON or not row.get("winner"):
            continue
        if not is_regular_season_week(row.get("season"), row.get("week")):
            continue
        winner = row["winner"]
        loser = row["manager_a"] if winner == row["manager_b"] else row["manager_b"]
        key = f"{winner}_vs_{loser}"
        historical_h2h[key] = historical_h2h.get(key, 0) + 1
        historical_h2h.setdefault(f"{loser}_vs_{winner}", 0)
    if not historical_h2h:
        # No matchup file: fall back to whatever is stored rather than
        # blanking the table.
        historical_h2h = all_time.get("head_to_head_historical",
                                      all_time.get("head_to_head", {}))
    else:
        all_time["head_to_head_historical"] = dict(sorted(historical_h2h.items()))

    existing_h2h = {k: v for k, v in historical_h2h.items()}  # Copy to avoid mutating
    
    # Add current season H2H from h2h_season in data.records (updated by weekly_stats)
    # FIXED: Use MANAGERS lookup instead of .capitalize() so multi-word names
    # like "Mary Jane" are not mangled to "Mary jane".
    _mgr_by_lower = {m.lower(): m for m in MANAGERS}
    h2h_season = data.records.get("h2h_season", {})
    for key, val in h2h_season.items():
        parts = key.split('_vs_')
        m1, m2 = parts[0], parts[1]
        for mgr_lower, wins in val.items():
            mgr = _mgr_by_lower.get(mgr_lower.lower(), mgr_lower)
            opponent_raw = m2 if mgr.lower() == m1.lower() else m1
            opponent = _mgr_by_lower.get(opponent_raw.lower(), opponent_raw)
            h2h_key = f'{mgr}_vs_{opponent}'
            existing_h2h[h2h_key] = existing_h2h.get(h2h_key, 0) + wins
    
    # The matrix carries its own manager list for rendering. It used to be
    # derived from the current season's matchups, which meant it was empty
    # before Week 1; MANAGERS is the same list and is always available.
    existing_h2h["managers"] = sorted(MANAGERS)
    all_time["head_to_head"] = existing_h2h


def _merge_current_season_into_alltime(all_time: dict, data) -> None:
    """
    Merge current-season matchup results into all-time top-10 lists.

    all_matchups.json only covers historical seasons, so matchup-derived
    all-time tables (weekly scores, streaks, blowouts, etc.) are missing
    2025-26 data. This function reconstructs current-season matchups from
    PLAYERLOG + SCHEDULE and injects qualifying entries.
    """
    import json
    from collections import defaultdict

    cs = CURRENT_SEASON

    # Need PLAYERLOG and SCHEDULE
    if not hasattr(data, "playerlog") or data.playerlog is None or data.playerlog.empty:
        return
    if not hasattr(data, "schedule") or data.schedule is None:
        return

    pl = data.playerlog
    if "started" in pl.columns:
        started = pl[pl["started"] == True]
    else:
        started = pl
    started = started[started["fantasy_points"].notna() & (started["fantasy_points"] != 0)]
    if started.empty:
        return

    # Compute weekly team scores
    weekly = (
        started.groupby(["manager", "week"])
        .agg(score=("fantasy_points", "sum"), games=("fantasy_points", "size"))
        .reset_index()
    )
    weekly_dict = {}
    for _, row in weekly.iterrows():
        weekly_dict[(row["manager"], int(row["week"]))] = {
            "score": round(float(row["score"]), 2),
            "games": int(row["games"]),
        }

    # Get matchup pairings from SCHEDULE
    schedule = data.schedule
    if isinstance(schedule, dict):
        weeks = schedule.get("weeks", [])
    else:
        return

    # Reconstruct matchup results
    matchup_results = []
    for wk_data in weeks:
        wk = wk_data.get("week", 0)
        for m in wk_data.get("matchups", []):
            ma, mb = m.get("manager_a", ""), m.get("manager_b", "")
            sa_info = weekly_dict.get((ma, wk))
            sb_info = weekly_dict.get((mb, wk))
            if sa_info is None or sb_info is None:
                continue
            sa, sb = sa_info["score"], sb_info["score"]
            winner = ma if sa > sb else mb if sb > sa else None
            loser = mb if sa > sb else ma if sb > sa else None
            margin = round(abs(sa - sb), 2)
            matchup_results.append({
                "week": wk, "manager_a": ma, "manager_b": mb,
                "score_a": sa, "score_b": sb,
                "winner": winner, "loser": loser, "margin": margin,
            })

    if not matchup_results:
        return

    # --- Inject weekly team scores ---
    all_weekly = []
    for mr in matchup_results:
        for side, score_key in [("manager_a", "score_a"), ("manager_b", "score_b")]:
            mgr = mr[side]
            info = weekly_dict.get((mgr, mr["week"]), {})
            gc = info.get("games", 0)
            all_weekly.append({
                "score": mr[score_key], "manager": mgr, "season": cs,
                "week": mr["week"], "games": gc,
                "fppg": round(mr[score_key] / gc, 1) if gc > 0 else 0,
            })

    def _merge_top10(key, new_entries, sort_key, reverse=True):
        existing = all_time.get(key, [])
        # Remove any existing current-season entries to avoid dupes on re-run
        existing = [e for e in existing if e.get("season") != cs]
        combined = existing + new_entries
        combined.sort(key=lambda x: x.get(sort_key, 0), reverse=reverse)
        all_time[key] = combined[:10]

    _merge_top10("highest_weekly_score_top10", all_weekly, "score", True)
    _merge_top10("lowest_weekly_score_top10",
                 [s for s in all_weekly if s["score"] > 0], "score", False)

    # --- Inject blowouts and closest games ---
    cs_margins = [
        {"margin": mr["margin"], "winner": mr["winner"], "loser": mr["loser"],
         "season": cs, "week": mr["week"]}
        for mr in matchup_results if mr["winner"]
    ]
    _merge_top10("biggest_blowout_top10", cs_margins, "margin", True)
    _merge_top10("closest_game_top10", cs_margins, "margin", False)

    # --- Inject streaks ---
    sorted_mrs = sorted(matchup_results, key=lambda x: x["week"])
    cw, cl = defaultdict(int), defaultdict(int)
    all_win_streaks, all_loss_streaks = [], []
    for mr in sorted_mrs:
        w, lo = mr.get("winner"), mr.get("loser")
        if not w or not lo:
            # a tied week (a T) ends both managers' streaks, win or loss --
            # interim rule, flagged to Nick 10-20; angles counts runs the same
            for side in ("manager_a", "manager_b"):
                mgr = mr.get(side)
                if not mgr:
                    continue
                if cw[mgr] > 0:
                    all_win_streaks.append({"length": cw[mgr], "manager": mgr, "season": cs})
                if cl[mgr] > 0:
                    all_loss_streaks.append({"length": cl[mgr], "manager": mgr, "season": cs})
                cw[mgr] = cl[mgr] = 0
            continue
        cw[w] += 1
        if cl[w] > 0:
            all_loss_streaks.append({"length": cl[w], "manager": w, "season": cs})
        cl[w] = 0
        cl[lo] += 1
        if cw[lo] > 0:
            all_win_streaks.append({"length": cw[lo], "manager": lo, "season": cs})
        cw[lo] = 0
    # Flush active streaks
    for mgr, length in cw.items():
        if length > 0:
            all_win_streaks.append({"length": length, "manager": mgr, "season": cs})
    for mgr, length in cl.items():
        if length > 0:
            all_loss_streaks.append({"length": length, "manager": mgr, "season": cs})

    _merge_top10("longest_win_streak_top10", all_win_streaks, "length", True)
    _merge_top10("longest_loss_streak_top10", all_loss_streaks, "length", True)

    # --- Inject manager seasons ---
    #
    # TWO records per season, deliberately kept apart. `wins`/`losses` count
    # every matchup played (23 weeks: regular season, bracket and Cup) and are
    # what the volume leaderboards have always stored. `reg_wins`/`reg_losses`
    # are the COMPETITIVE record -- the one that decides the League Champion,
    # the draft order and the payouts.
    #
    # They used to differ by two games and nobody noticed. From 2026-27 they
    # differ by eight, and the competitive season is 15 weeks against 21
    # before it, so printing one while the reader assumes the other is now a
    # real misreading rather than a rounding error.
    # A tied week (winner None) is a T: `ties`/`reg_ties`, so W + L + T is
    # always the weeks played (tiebreaker_rules.regular_season_week).
    ms = defaultdict(lambda: {"wins": 0, "losses": 0, "ties": 0, "total_fp": 0.0, "weeks": 0,
                              "reg_wins": 0, "reg_losses": 0, "reg_ties": 0, "reg_weeks": 0})
    for mr in matchup_results:
        in_regular = is_regular_season_week(cs, mr["week"])
        for side, score_key in [("manager_a", "score_a"), ("manager_b", "score_b")]:
            mgr = mr[side]
            ms[mgr]["total_fp"] += mr[score_key]
            ms[mgr]["weeks"] += 1
            if in_regular:
                ms[mgr]["reg_weeks"] += 1
        if mr["winner"]:
            ms[mr["winner"]]["wins"] += 1
            if in_regular:
                ms[mr["winner"]]["reg_wins"] += 1
        if mr["loser"]:
            ms[mr["loser"]]["losses"] += 1
            if in_regular:
                ms[mr["loser"]]["reg_losses"] += 1
        if not mr["winner"] and not mr["loser"]:
            for side in ("manager_a", "manager_b"):
                ms[mr[side]]["ties"] += 1
                if in_regular:
                    ms[mr[side]]["reg_ties"] += 1
    cs_ms = [
        {"manager": mgr, "season": cs, "wins": d["wins"], "losses": d["losses"], "ties": d["ties"],
         "total_fp": round(d["total_fp"], 1), "weeks": d["weeks"],
         "reg_wins": d["reg_wins"], "reg_losses": d["reg_losses"], "reg_ties": d["reg_ties"],
         "reg_weeks": d["reg_weeks"],
         "fppg_per_week": round(d["total_fp"] / d["weeks"], 1) if d["weeks"] > 0 else 0}
        for mgr, d in ms.items()
    ]
    # Filter for "worst" leaderboards - require 18+ weeks to exclude incomplete seasons
    MIN_WEEKS_FOR_WORST = 18
    cs_ms_complete = [x for x in cs_ms if x["weeks"] >= MIN_WEEKS_FOR_WORST]
    
    # Total FP leaderboards
    _merge_top10("best_manager_season_top10", cs_ms, "total_fp", True)
    _merge_top10("worst_manager_season_top10", cs_ms_complete, "total_fp", False)
    # FP/week leaderboards
    _merge_top10("best_manager_season_fpweek_top10", cs_ms, "fppg_per_week", True)
    _merge_top10("worst_manager_season_fpweek_top10", cs_ms_complete, "fppg_per_week", False)



def build_record_book(data) -> dict:
    """
    Build the expanded Record Book with 6 categories for tabbed display.

    Categories:
        1. Team Records (16): scores, blowouts, close games, streaks,
           team FPPG, daily scores, duos (day/week/season), hot/cold weeks
        2. Player Records (14): single game, season FPPG/total, weekly FP,
           outperformance, consistency, most games under 20, Mr. Monday Night,
           Mr. 4th Quarter, career total FP, career FPPG, career FP by mgr,
           longest player tenure
        3. Rookie Records (4): if ROOKIE_SEASONS.json exists
        4. Manager Milestones (with franchise player badge) + H2H +
           best/worst manager season + Most Games Out
        5. Draft & Trades: draft class (total + FPPG), steal/bust (FPPG + TFP),
           trade acquisition (FP + FPPG), waiver pickup (FPPG + FP)

    Each record has a ranked entries list (up to 10) for both viz and LLM.

    Returns:
        {
            "team_records": [...],
            "player_records": [...],
            "rookie_records": [...],
            "manager_milestones": [...],
            "draft_records": [...],
            "manager_records": [...]
        }
    """
    records = data.records
    all_time = records.get("all_time", {})
    season = records.get("season_records", {})
    current_season = CURRENT_SEASON

    # Patch cumulative records with live current-season data
    _patch_cumulative_records(all_time, data)
    # Merge current-season matchup results into all-time top-10s
    # Runs even with no live data yet: it is a HISTORICAL rebuild plus
    # whatever the current season has so far, and the stored value it
    # replaces is on the wrong scope.
    _rebuild_head_to_head(all_time, data)
    _merge_current_season_into_alltime(all_time, data)

    result = {}

    # =========================================================================
    # 1. TEAM RECORDS
    # =========================================================================
    team_records = []

    # --- Highest Weekly Team Score ---
    team_records.append(_build_team_record(
        record_name="Highest Weekly Team Score",
        top10_key="highest_weekly_score_top10",
        single_key="highest_weekly_score",
        all_time=all_time,
        season_rec=season.get("highest_weekly_team_score", {}),
        value_field="score",
        current_season=current_season,
        detail_fn=lambda e: f"Wk {e.get('week', '?')}, {e.get('games', '?')} games, {e.get('fppg', 0):.1f} FPPG" if e.get('games') else f"Wk {e.get('week', '?')}",
        holder_fn=lambda e: e.get("manager", ""),
        unit="FP",
    ))

    # --- Lowest Weekly Team Score ---
    team_records.append(_build_team_record(
        record_name="Lowest Weekly Team Score",
        top10_key="lowest_weekly_score_top10",
        single_key="lowest_weekly_score",
        all_time=all_time,
        season_rec=season.get("lowest_weekly_team_score", {}),
        value_field="score",
        current_season=current_season,
        detail_fn=lambda e: f"Wk {e.get('week', '?')}, {e.get('games', '?')} games, {e.get('fppg', 0):.1f} FPPG" if e.get('games') else f"Wk {e.get('week', '?')}",
        holder_fn=lambda e: e.get("manager", ""),
        unit="FP",
    ))

    # --- Highest Team FPPG (Week) ---
    team_records.append(_build_team_record(
        record_name="Highest Team FPPG (Week)",
        top10_key="team_fppg_week_high_top10",
        single_key="team_fppg_week_high",
        all_time=all_time,
        season_rec={},
        value_field="avg_fppg",
        current_season=current_season,
        detail_fn=lambda e: f"Wk {e.get('week', '?')}, {e.get('games', 0)} games, {e.get('total_fp', 0):,.1f} total FP",
        holder_fn=lambda e: e.get("manager", ""),
        unit="FPPG",
        note="Avg FP per started game across a fantasy week",
    ))

    # --- Lowest Team FPPG (Week) ---
    team_records.append(_build_team_record(
        record_name="Lowest Team FPPG (Week)",
        top10_key="team_fppg_week_low_top10",
        single_key="team_fppg_week_low",
        all_time=all_time,
        season_rec={},
        value_field="avg_fppg",
        current_season=current_season,
        detail_fn=lambda e: f"Wk {e.get('week', '?')}, {e.get('games', 0)} games, {e.get('total_fp', 0):,.1f} total FP",
        holder_fn=lambda e: e.get("manager", ""),
        unit="FPPG",
        note="Avg FP per started game across a fantasy week",
    ))

    # --- Biggest Blowout ---
    team_records.append(_build_team_record(
        record_name="Biggest Blowout",
        top10_key="biggest_blowout_top10",
        single_key="biggest_blowout",
        all_time=all_time,
        season_rec=season.get("biggest_blowout", {}),
        value_field="margin",
        current_season=current_season,
        detail_fn=lambda e: f"Wk {e.get('week', '?')}",
        holder_fn=lambda e: f"{e.get('winner', '')} over {e.get('loser', '')}",
    ))

    # --- Closest Game ---
    team_records.append(_build_team_record(
        record_name="Closest Game",
        top10_key="closest_game_top10",
        single_key="closest_game",
        all_time=all_time,
        season_rec=season.get("closest_matchup", {}),
        value_field="margin",
        current_season=current_season,
        detail_fn=lambda e: f"Wk {e.get('week', '?')}",
        holder_fn=lambda e: f"{e.get('winner', '')} over {e.get('loser', '')}",
    ))

    # --- Longest Win Streak ---
    team_records.append(_build_streak_record(
        record_name="Longest Win Streak",
        top10_key="longest_win_streak_top10",
        per_manager_key="longest_win_streak",
        season_key="season_longest_win_streak",
        all_time=all_time,
        season_recs=season,
        current_season=current_season,
    ))

    # --- Longest Loss Streak ---
    team_records.append(_build_streak_record(
        record_name="Longest Loss Streak",
        top10_key="longest_loss_streak_top10",
        per_manager_key="longest_loss_streak",
        season_key="season_longest_loss_streak",
        all_time=all_time,
        season_recs=season,
        current_season=current_season,
    ))

    result["team_records"] = team_records

    # --- Best Daily Team FPPG (single day) ---
    team_records.append(_build_team_record(
        record_name="Best Daily Team FPPG",
        top10_key="best_daily_team_fppg_top10",
        single_key="best_daily_team_fppg",
        all_time=all_time,
        season_rec=season.get("best_collective_team_game", {}),
        value_field="avg_fp",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('date', '?')}, {e.get('starters', 0)} starters, {e.get('total_fp', 0):,.1f} total",
        holder_fn=lambda e: e.get("manager", ""),
        unit="FPPG",
        note="Avg FP per starter on a single day (min 5 starters)",
    ))

    # Worst Daily Team FPPG (single day)
    team_records.append(_build_team_record(
        record_name="Worst Daily Team FPPG",
        top10_key="worst_daily_team_fppg_top10",
        single_key="worst_daily_team_fppg",
        all_time=all_time,
        season_rec=season.get("worst_collective_team_game", {}),
        value_field="avg_fp",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('date', '?')}, {e.get('starters', 0)} starters, {e.get('total_fp', 0):,.1f} total",
        holder_fn=lambda e: e.get("manager", ""),
        unit="FPPG",
        note="Avg FP per starter on a single day (min 5 starters)",
    ))

    # --- Highest Daily Team Score (total FP on a single day) ---
    team_records.append(_build_team_record(
        record_name="Highest Daily Team Score",
        top10_key="highest_daily_team_score_top10",
        single_key="highest_daily_team_score",
        all_time=all_time,
        season_rec={},
        value_field="total_fp",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('date', '?')}, {e.get('starters', 0)} starters",
        holder_fn=lambda e: e.get("manager", ""),
        unit="FP",
        note="Total FP from all starters on a single day",
    ))

    # --- Best Combined Duo (Day) ---
    team_records.append(_build_team_record(
        record_name="Best Combined Duo (Day)",
        top10_key="best_duo_day_top10",
        single_key="best_duo_day",
        all_time=all_time,
        season_rec={},
        value_field="combined_fp",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('player1', '?')} ({e.get('player1_fp', 0):.1f}) + {e.get('player2', '?')} ({e.get('player2_fp', 0):.1f}), {e.get('date', '?')}",
        holder_fn=lambda e: e.get("manager", ""),
        unit="FP",
        note="Top 2 players combined FP on a single day",
    ))

    # Best Combined Duo (Week)
    team_records.append(_build_team_record(
        record_name="Best Combined Duo (Week)",
        top10_key="best_duo_week_top10",
        single_key="best_duo_week",
        all_time=all_time,
        season_rec=season.get("best_duo_output", {}),
        value_field="combined_fp",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('player1', '?')} ({e.get('player1_fp', 0):.1f}) + {e.get('player2', '?')} ({e.get('player2_fp', 0):.1f}), Wk {e.get('week', '?')}",
        holder_fn=lambda e: e.get("manager", ""),
        unit="FP",
    ))

    # Best Combined Duo (Season)
    team_records.append(_build_team_record(
        record_name="Best Combined Duo (Season)",
        top10_key="best_duo_season_top10",
        single_key="best_duo_season",
        all_time=all_time,
        season_rec={},
        value_field="combined_fp",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('player1', '?')} ({e.get('player1_fp', 0):,.1f}) + {e.get('player2', '?')} ({e.get('player2_fp', 0):,.1f})",
        holder_fn=lambda e: e.get("manager", ""),
        unit="FP",
        note="Top 2 players combined season total FP",
    ))

    # Most Games 40+ FP (Week)
    team_records.append(_build_team_record(
        record_name="Most Games 40+ FP (Week)",
        top10_key="most_40plus_games_week_top10",
        single_key="most_40plus_games_week",
        all_time=all_time,
        season_rec=season.get("most_40plus_fp_week", {}),
        value_field="count",
        current_season=current_season,
        detail_fn=lambda e: f"Wk {e.get('week', '?')}, {e.get('total_games', 0)} total games",
        holder_fn=lambda e: e.get("manager", ""),
        unit="games",
        note="Individual games scoring 40+ FP in a single fantasy week",
    ))

    # Most Games Sub-20 FP (Week)
    team_records.append(_build_team_record(
        record_name="Most Games Sub-20 FP (Week)",
        top10_key="most_sub20_games_week_top10",
        single_key="most_sub20_games_week",
        all_time=all_time,
        season_rec={},
        value_field="count",
        current_season=current_season,
        detail_fn=lambda e: f"Wk {e.get('week', '?')}, {e.get('total_games', 0)} total games",
        holder_fn=lambda e: e.get("manager", ""),
        unit="games",
        note="Individual games scoring under 20 FP in a single fantasy week",
    ))

    # =========================================================================
    # 2. PLAYER RECORDS
    # =========================================================================
    player_records = []

    # --- Highest Single Game ---
    player_records.append(_build_player_record(
        record_name="Highest Single Game",
        top10_key="highest_single_game_top10",
        all_time=all_time,
        value_field="fantasy_points",
        current_season=current_season,
        unit="FP",
    ))

    # --- Lowest Single Game ---
    player_records.append(_build_player_record(
        record_name="Lowest Single Game",
        top10_key="lowest_single_game_top10",
        all_time=all_time,
        value_field="fantasy_points",
        current_season=current_season,
        unit="FP",
    ))

    # --- Best Player Season FPPG ---
    player_records.append(_build_player_record(
        record_name="Best Player Season",
        top10_key="best_season_fppg_top10",
        all_time=all_time,
        value_field="fppg",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('gp', 0)} GP, {e.get('total_fp', 0):,.1f} FP",
        min_gp=30,
        unit="FPPG",
        note="Min 30 GP. Fantasy points per game (started games only)",
    ))

    # --- Best Player Season Total FP ---
    player_records.append(_build_player_record(
        record_name="Best Player Season",
        top10_key="best_season_total_fp_top10",
        all_time=all_time,
        value_field="total_fp",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('gp', 0)} GP, {e.get('fppg', 0):.1f} FPPG",
        unit="FP",
    ))

    # --- Most FP in Single Week ---
    player_records.append(_build_player_record(
        record_name="Most FP in Single Week",
        top10_key="most_fp_single_week_top10",
        all_time=all_time,
        value_field="weekly_fp",
        current_season=current_season,
        detail_fn=lambda e: f"Wk {e.get('week', '?')}, {e.get('games', 0)} games",
        unit="FP",
    ))

    # --- Best FPPG in Single Week ---
    player_records.append(_build_player_record(
        record_name="Best FPPG in Single Week",
        top10_key="best_fppg_single_week_top10",
        all_time=all_time,
        value_field="weekly_fppg",
        current_season=current_season,
        detail_fn=lambda e: f"Wk {e.get('week', '?')}, {e.get('games', 0)} games, {e.get('weekly_fp', 0):,.1f} FP",
        unit="FPPG",
        note="Min 3 games. Avg FP per game in a single fantasy week",
    ))

    # --- Biggest Single-Game Outperformance ---
    player_records.append(_build_player_record(
        record_name="Biggest Outperformance",
        top10_key="biggest_outperformance_top10",
        all_time=all_time,
        value_field="delta",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('game_fp', 0):.1f} FP vs {e.get('season_avg', 0):.1f} avg, {e.get('date', '')}",
        unit="FP above avg",
        note="Single-game FP minus player's season FPPG",
    ))

    # --- Most Consistent Player (lowest std dev) ---
    player_records.append(_build_player_record(
        record_name="Most Consistent Player",
        top10_key="most_consistent_player_top10",
        all_time=all_time,
        value_field="std_dev",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('avg_fp', 0):.1f} avg, {e.get('gp', 0)} GP",
        min_gp=30,
        unit="sigma (std dev)",
        note="Min 30 GP. Lower = more consistent game-to-game scoring",
    ))

    # --- Most Games Over 40 FP ---
    player_records.append(_build_player_record(
        record_name="Most Games Over 40 FP (Season)",
        top10_key="most_games_over_40_top10",
        all_time=all_time,
        value_field="count",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('gp', 0)} GP, {100 * e.get('count', 0) / e.get('gp', 1):.1f}% rate",
        unit="games",
        note="Started games scoring 40+ FP in a season",
    ))

    # --- Most Games Under 20 FP ---
    player_records.append(_build_player_record(
        record_name="Most Games Under 20 FP (Season)",
        top10_key="most_games_under_20_top10",
        all_time=all_time,
        value_field="under_20_count",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('total_starts', 0)} starts, {e.get('pct', 0):.1f}% rate",
        unit="games",
        note="Started games scoring under 20 FP in a season (min 20 GP)",
    ))

    # --- Mr. Monday Night ---
    player_records.append(_build_player_record(
        record_name="Mr. Monday Night",
        top10_key="mr_monday_night_top10",
        all_time=all_time,
        value_field="avg_fp",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('monday_games', 0)} Monday games",
        unit="FPPG",
        note="Avg FP in Monday games only (min 5 Monday starts)",
    ))

    # --- Mr. 4th Quarter (Sundays) ---
    player_records.append(_build_player_record(
        record_name="Mr. 4th Quarter",
        top10_key="mr_4th_quarter_top10",
        all_time=all_time,
        value_field="avg_fp",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('sunday_games', 0)} Sunday games",
        unit="FPPG",
        note="Avg FP in Sunday games only (min 5 Sunday starts)",
    ))

    # --- Best Player Career Total FP ---
    player_records.append(_build_player_record(
        record_name="Best Player Career",
        top10_key="career_total_fp_top10",
        all_time=all_time,
        value_field="total_fp",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('gp', 0)} GP, {e.get('seasons', 0)} seasons, {e.get('fppg', 0):.1f} FPPG",
        unit="FP",
        note="Cumulative career FP across all managers",
    ))

    # --- Best Player Career FPPG ---
    player_records.append(_build_player_record(
        record_name="Best Player Career",
        top10_key="career_fppg_top10",
        all_time=all_time,
        value_field="fppg",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('gp', 0)} GP, {e.get('total_fp', 0):,.1f} FP",
        unit="FPPG",
        note="Min 150 GP. Career fantasy points per game",
    ))

    # --- Best Player Career Total FP (By Manager) ---
    player_records.append(_build_player_record(
        record_name="Best Player Career (By Manager)",
        top10_key="career_total_fp_by_manager_top10",
        all_time=all_time,
        value_field="total_fp",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('gp', 0)} GP, {e.get('seasons', 0)} seasons, {e.get('fppg', 0):.1f} FPPG",
        unit="FP",
        note="Cumulative FP a player produced for a specific manager",
    ))

    # --- Longest Player Tenure ---
    player_records.append(_build_player_record(
        record_name="Longest Player Tenure",
        top10_key="longest_player_tenure_top10",
        all_time=all_time,
        value_field="consecutive_seasons",
        current_season=current_season,
        detail_fn=lambda e: f"{e.get('start_season', '?')} to {e.get('end_season', '?')}" + (" (active)" if e.get('active') else ""),
        unit="seasons",
        note="Most consecutive seasons a player stayed with the same manager",
    ))

    result["player_records"] = player_records

    # =========================================================================
    # 3. ROOKIE RECORDS (only if data exists)
    # =========================================================================
    # Check if any rookie top-10 keys exist in all_time
    has_rookie_data = any(
        k.startswith("best_rookie_") and k.endswith("_top10")
        for k in all_time
    )
    # Also check season_records for rookie data
    has_rookie_season = any(
        k.startswith("best_rookie_") for k in season
    )

    if has_rookie_data or has_rookie_season:
        rookie_records = []

        rookie_records.append(_build_player_record(
            record_name="Highest Rookie Single Game",
            top10_key="best_rookie_single_game_top10",
            all_time=all_time,
            value_field="fantasy_points",
            current_season=current_season,
            unit="FP",
        ))

        rookie_records.append(_build_player_record(
            record_name="Best Rookie Season",
            top10_key="best_rookie_season_fppg_top10",
            all_time=all_time,
            value_field="fppg",
            current_season=current_season,
            detail_fn=lambda e: f"{e.get('gp', 0)} GP, {e.get('total_fp', 0):,.1f} FP",
            min_gp=30,
            unit="FPPG",
            note="Min 30 GP. Fantasy points per game in NBA rookie season",
        ))

        rookie_records.append(_build_player_record(
            record_name="Best Rookie Season",
            top10_key="best_rookie_season_total_fp_top10",
            all_time=all_time,
            value_field="total_fp",
            current_season=current_season,
            detail_fn=lambda e: f"{e.get('gp', 0)} GP, {e.get('fppg', 0):.1f} FPPG",
            unit="FP",
        ))

        rookie_records.append(_build_player_record(
            record_name="Most Rookie FP in Single Week",
            top10_key="best_rookie_fantasy_week_top10",
            all_time=all_time,
            value_field="weekly_fp",
            current_season=current_season,
            detail_fn=lambda e: f"Wk {e.get('week', '?')}, {e.get('games', 0)} games",
            unit="FP",
        ))

        rookie_records.append(_build_player_record(
            record_name="Best Rookie FPPG in Single Week",
            top10_key="best_rookie_fppg_week_top10",
            all_time=all_time,
            value_field="weekly_fppg",
            current_season=current_season,
            detail_fn=lambda e: f"Wk {e.get('week', '?')}, {e.get('games', 0)} games, {e.get('weekly_fp', 0):,.1f} FP",
            unit="FPPG",
            note="Min 3 games. Avg FP per game in a single fantasy week",
        ))

        result["rookie_records"] = rookie_records

    # =========================================================================
    # 4. MANAGER MILESTONES
    # =========================================================================
    careers = all_time.get("manager_careers", {})
    milestones = []

    # Career honours come from LEAGUEHISTORY and nowhere else. There used to
    # be a fallback to manager_careers here, which is a DIFFERENT SCOPE: nine
    # seasons rather than eleven. It would have turned 6 titles into 5 and 3
    # into 2 with no warning -- numbers small enough to look ordinary. A
    # missing honour is left absent rather than defaulted, because 0 titles is
    # a claim and "unknown" is not.
    honors = career_honors(getattr(data, "leaguehistory", None))
    if not honors:
        print("  WARNING: LEAGUEHISTORY unavailable -- career titles and "
              "playoff championships omitted from manager milestones rather "
              "than substituted from the nine-season record.")

    for mgr, stats in careers.items():
        wins = stats.get("total_wins", 0)
        losses = stats.get("total_losses", 0)
        milestones.append({
            "manager": mgr,
            "career_wins": wins,
            "career_losses": losses,
            # Explicit denominator: 21 regular-season games per season through
            # 2025-26, 15 from 2026-27. Without it the record reads as though
            # every season contributed equally.
            "career_games": stats.get("games_played", wins + losses),
            "win_pct": stats.get("win_pct", 0),
            "career_points": round(stats.get("total_points_scored", 0), 2),
            "titles": honors.get(mgr, {}).get("titles"),
            # Playoff championships (won the playoff bracket) -- tracked
            # separately from regular-season titles but drawn from the same
            # file, so the two can never be quoted at different scopes.
            "playoff_titles": honors.get(mgr, {}).get("playoff_titles"),
            # Seasons completed is read, not inferred. Dividing career games
            # by 21 was right only while every season was 21 games; the
            # regular season is 15 from 2026-27, so that arithmetic starts
            # undercounting this year and drifts further every season after.
            "seasons": honors.get(mgr, {}).get("seasons_completed"),
        })

    # Explicit tiebreak. sort() is stable, so ranking on career_wins alone
    # fell back to MANAGERS order on a tie -- and MANAGERS starts with Nick.
    # That is exactly how the historical standings grid published him second
    # in 2021-22 and 2022-23, both ties. The 1st-4th badges on the manager
    # cards are read off this order, and Benton and Garrett are one win
    # apart, so a tie is not hypothetical.
    milestones.sort(
        key=lambda x: (x["career_wins"],
                       x.get("win_pct") or 0,
                       x.get("career_points") or 0),
        reverse=True,
    )
    result["manager_milestones"] = milestones

    # =========================================================================
    # 5. DRAFT & TRADES RECORDS
    # =========================================================================
    draft_records = []
    for key, name, val_field, dfn, unit, note in [
        # 5e (4C7 decision 6): Draft of the year replaces best_draft_class (one measure per idea)
        ("draft_of_year_top10", "Draft of the Year", "par_per_week",
         lambda e: (f"{e.get('picks', '?')} picks, {e.get('par', 0):,.1f} PAR over {e.get('regular_weeks', '?')} "
                    "weeks" + (", won the award" if e.get("won") else "")),
         "PAR a week", "The players he drafted that season (keepers apart), PAR in his own starts through the "
                       "regular season, per regular-season week (the Draft of the year award). *2017-18 to last "
                       "season; 2018-19 has no draft list"),
        ("biggest_draft_steal_top10", "Biggest Draft Steal", "delta",
         lambda e: f"P{e.get('pick_number', '?')} (R{e.get('round', '?')}): {e.get('fppg', 0):.1f} actual vs {e.get('expected_fppg', 0):.1f} expected",
         "FPPG above expected", "FPPG minus expected FPPG for draft pick (min 20 GP, keepers excluded). *2024-25 onward only: the pick order before that isn't reliable"),
        ("biggest_draft_bust_top10", "Biggest Draft Bust", "delta",
         lambda e: f"P{e.get('pick_number', '?')} (R{e.get('round', '?')}): {e.get('fppg', 0):.1f} actual vs {e.get('expected_fppg', 0):.1f} expected",
         "FPPG below expected", "FPPG minus expected FPPG for draft pick (min 20 GP, keepers excluded). *2024-25 onward only: the pick order before that isn't reliable"),
        ("biggest_draft_steal_totalfp_top10", "Biggest Draft Steal", "delta",
         lambda e: f"P{e.get('pick_number', '?')} (R{e.get('round', '?')}): {e.get('total_fp', 0):,.1f} actual vs {e.get('expected_total_fp', 0):,.1f} expected",
         "FP above expected", "Total FP minus expected Total FP for draft pick (min 20 GP, keepers excluded). *2024-25 onward only: the pick order before that isn't reliable"),
        ("biggest_draft_bust_totalfp_top10", "Biggest Draft Bust", "delta",
         lambda e: f"P{e.get('pick_number', '?')} (R{e.get('round', '?')}): {e.get('total_fp', 0):,.1f} actual vs {e.get('expected_total_fp', 0):,.1f} expected",
         "FP below expected", "Total FP minus expected Total FP for draft pick (min 20 GP, keepers excluded). *2024-25 onward only: the pick order before that isn't reliable"),
        # 4c7 D (one measure per idea): the awards' own measures, every past season (AWARDS_PAST)
        ("best_pickup_top10", "Best Pickup", "par",
         lambda e: f"added {str(e.get('add_date', '?'))[5:]}, {e.get('detail', '')}",
         "PAR", "Points above replacement in his starts for the manager who added him, from the add through "
                "the regular season (the Best pickup award). *2017-18 to last season"),
        ("lopsided_trade_top10", "Most Lopsided Trade", "par_gap",
         lambda e: f"{e.get('trade', '?')}: {e.get('sides', '')}",
         "PAR gap", "Each side's PAR in its own starts after the trade, plus its draft picks (est.); the gap "
                    "(the Trade of the Year award). *2017-18 to last season"),
    ]:
        src = all_time
        if key in PICK_POSITION_TOP10:
            # H56: measured against the pick's slot, so trusted pick orders only
            # (RECORDS.json is state; an entry from a punted season written
            # before H56 is never shown, and its pick number never printed)
            from . import draft_history as _dh
            src = {**all_time, key: [e for e in all_time.get(key) or [] if _dh.order_trusted(e.get("season"))]}
        if src.get(key):
            draft_records.append(_build_player_record(
                record_name=name,
                top10_key=key,
                all_time=src,
                value_field=val_field,
                current_season=current_season,
                detail_fn=dfn,
                unit=unit,
                note=note,
            ))

    result["draft_records"] = draft_records

    # =========================================================================
    # 6. MANAGER RECORDS
    # =========================================================================
    manager_records = []

    # Add franchise player badge to milestones (enriched with detail)
    badges = all_time.get("franchise_badges", {})
    by_mgr_top10 = all_time.get("career_total_fp_by_manager_top10", [])
    # Build lookup: (player, manager) -> detail dict
    franchise_detail = {}
    for e in by_mgr_top10:
        key = (e.get("player_name", ""), e.get("manager", ""))
        franchise_detail[key] = e

    for m in milestones:
        mgr = m["manager"]
        badge = badges.get(mgr, {})
        if not badge:
            stats = careers.get(mgr, {})
            badge = {"player": stats.get("franchise_player", ""), "total_fp": stats.get("franchise_player_fp", 0)}
        fp_name = badge.get("player", "")
        m["franchise_player"] = fp_name
        m["franchise_player_fp"] = badge.get("total_fp", 0)
        # Enrich with detail from career_total_fp_by_manager_top10
        detail = franchise_detail.get((fp_name, mgr), {})
        m["franchise_gp"] = detail.get("gp", 0)
        m["franchise_seasons"] = detail.get("seasons", 0)
        m["franchise_fppg"] = round(detail.get("fppg", 0), 1)

    # Head-to-Head matrix
    h2h = all_time.get("head_to_head", {})
    if h2h and h2h.get("managers"):
        result["head_to_head"] = h2h

    # Best Manager Season (by Total FP)
    if all_time.get("best_manager_season_top10"):
        manager_records.append(_build_team_record(
            record_name="Best Manager Season",
            top10_key="best_manager_season_top10",
            single_key="best_manager_season",
            all_time=all_time,
            season_rec={},
            value_field="total_fp",
            current_season=current_season,
            detail_fn=lambda e: _season_detail(
                e, f"{e.get('fppg_per_week', 0):,.1f} FP/week over {e.get('weeks', 0)} weeks played"),
            holder_fn=lambda e: e.get("manager", ""),
            unit="Total FP",
            note="Total fantasy points scored in a season, over every week played (23) -- not the regular season alone, so it stays comparable across the 2026-27 format change",
        ))

    # Worst Manager Season (by Total FP)
    if all_time.get("worst_manager_season_top10"):
        manager_records.append(_build_team_record(
            record_name="Worst Manager Season",
            top10_key="worst_manager_season_top10",
            single_key="worst_manager_season",
            all_time=all_time,
            season_rec={},
            value_field="total_fp",
            current_season=current_season,
            detail_fn=lambda e: _season_detail(
                e, f"{e.get('fppg_per_week', 0):,.1f} FP/week over {e.get('weeks', 0)} weeks played"),
            holder_fn=lambda e: e.get("manager", ""),
            unit="Total FP",
            note="Total fantasy points scored in a season, over every week played (23) -- not the regular season alone, so it stays comparable across the 2026-27 format change",
            min_weeks=18,
        ))

    # Best Manager Season (by FP/week)
    if all_time.get("best_manager_season_fpweek_top10"):
        manager_records.append(_build_team_record(
            record_name="Best Manager Season",
            top10_key="best_manager_season_fpweek_top10",
            single_key="best_manager_season_fpweek",
            all_time=all_time,
            season_rec={},
            value_field="fppg_per_week",
            current_season=current_season,
            detail_fn=lambda e: _season_detail(
                e, f"{e.get('total_fp', 0):,.1f} total FP over {e.get('weeks', 0)} weeks played"),
            holder_fn=lambda e: e.get("manager", ""),
            unit="FP/week",
            note="Average fantasy points per matchup week in a season, over every week played -- a rate, so season length does not affect it",
        ))

    # Worst Manager Season (by FP/week)
    if all_time.get("worst_manager_season_fpweek_top10"):
        manager_records.append(_build_team_record(
            record_name="Worst Manager Season",
            top10_key="worst_manager_season_fpweek_top10",
            single_key="worst_manager_season_fpweek",
            all_time=all_time,
            season_rec={},
            value_field="fppg_per_week",
            current_season=current_season,
            detail_fn=lambda e: _season_detail(
                e, f"{e.get('total_fp', 0):,.1f} total FP over {e.get('weeks', 0)} weeks played"),
            holder_fn=lambda e: e.get("manager", ""),
            unit="FP/week",
            note="Average fantasy points per matchup week in a season, over every week played -- a rate, so season length does not affect it",
            min_weeks=18,
        ))

    # Best Manager Season (by FP/game)
    if all_time.get("best_manager_season_fppg_top10"):
        manager_records.append(_build_team_record(
            record_name="Best Manager Season",
            top10_key="best_manager_season_fppg_top10",
            single_key="best_manager_season_fppg",
            all_time=all_time,
            season_rec={},
            value_field="fppg",
            current_season=current_season,
            detail_fn=lambda e: _season_detail(
                e, f"{e.get('total_fp', 0):,.1f} total FP over {e.get('games', 0)} player games"),
            holder_fn=lambda e: e.get("manager", ""),
            unit="FP/game",
            note="Average fantasy points per game started in a season",
        ))

    # Worst Manager Season (by FP/game)
    if all_time.get("worst_manager_season_fppg_top10"):
        manager_records.append(_build_team_record(
            record_name="Worst Manager Season",
            top10_key="worst_manager_season_fppg_top10",
            single_key="worst_manager_season_fppg",
            all_time=all_time,
            season_rec={},
            value_field="fppg",
            current_season=current_season,
            detail_fn=lambda e: _season_detail(
                e, f"{e.get('total_fp', 0):,.1f} total FP over {e.get('games', 0)} player games"),
            holder_fn=lambda e: e.get("manager", ""),
            unit="FP/game",
            note="Average fantasy points per game started in a season",
            min_weeks=18,
        ))

    # Most Games Out (Season) -- current season onward only. The stored keys
    # keep their names (RECORDS.json; team_stats.RECORDS_KEYS): games out =
    # missed games + the IL games the player didn't play
    if all_time.get("most_total_injury_games_top10"):
        manager_records.append(_build_team_record(
            record_name="Most Games Out (Season)",
            top10_key="most_total_injury_games_top10",
            single_key="most_total_injury_games",
            all_time=all_time,
            season_rec={},
            value_field="total_injury_games",
            current_season=current_season,
            detail_fn=lambda e: f"{e.get('non_il_injuries', 0)} missed + {e.get('total_injury_games', 0) - e.get('non_il_injuries', 0)} in IL slots, {e.get('burden_pct', 0):.1f}% out rate",
            holder_fn=lambda e: e.get("manager", ""),
            unit="games",
            note="Games out: missed games (hurt, resting or otherwise out) + IL games the player didn't play. *2025-26 onward only",
        ))

    result["manager_records"] = manager_records

    return result


# =========================================================================
# HELPER FUNCTIONS (add these just above build_record_book or after it)
# =========================================================================


def _build_team_record(
    record_name: str,
    top10_key: str,
    single_key: str,
    all_time: dict,
    season_rec: dict,
    value_field: str,
    current_season: str,
    detail_fn=None,
    holder_fn=None,
    unit: str = "",
    note: str = "",
    min_weeks: int = 0,
) -> dict:
    """Build a team record entry with top-10 leaderboard."""
    if detail_fn is None:
        detail_fn = lambda e: f"Wk {e.get('week', '?')}"
    if holder_fn is None:
        holder_fn = lambda e: e.get("manager", "")

    top10_raw = all_time.get(top10_key, [])
    
    # Filter by minimum weeks if specified (for "Worst" leaderboards)
    if min_weeks > 0:
        top10_raw = [e for e in top10_raw if e.get("weeks", 0) >= min_weeks][:10]

    entries = []
    for i, e in enumerate(top10_raw):
        is_current = e.get("season", "") == current_season
        entries.append({
            "rank": i + 1,
            "value": round(e.get(value_field, 0), 2),
            "holder": holder_fn(e),
            "season": e.get("season", ""),
            "detail": detail_fn(e),
            "is_current_season": is_current,
        })

    # Determine if current season holds the #1 spot
    is_new_record = False
    if entries and entries[0].get("is_current_season", False):
        is_new_record = True

    result = {
        "record": record_name,
        "entries": entries,
        "is_new_record": is_new_record,
    }
    if unit:
        result["unit"] = unit
    if note:
        result["note"] = note

    return result


def _build_streak_record(
    record_name: str,
    top10_key: str,
    per_manager_key: str,
    season_key: str,
    all_time: dict,
    season_recs: dict,
    current_season: str,
) -> dict:
    """Build a streak record entry from top-10 or per-manager data."""
    top10_raw = all_time.get(top10_key, [])

    # If top-10 exists, use it
    if top10_raw:
        entries = []
        for i, e in enumerate(top10_raw):
            entries.append({
                "rank": i + 1,
                "value": e.get("length", 0),
                "holder": e.get("manager", ""),
                "season": e.get("season", ""),
                "detail": "",
                "is_current_season": e.get("season", "") == current_season,
            })
    else:
        # Fall back to per-manager dict (legacy format)
        streak_dict = all_time.get(per_manager_key, {})
        flat = []
        for mgr, info in streak_dict.items():
            if isinstance(info, dict):
                flat.append({
                    "length": info.get("length", 0),
                    "manager": mgr,
                    "season": info.get("season", ""),
                })
        flat.sort(key=lambda x: x["length"], reverse=True)
        entries = []
        for i, e in enumerate(flat[:10]):
            entries.append({
                "rank": i + 1,
                "value": e["length"],
                "holder": e["manager"],
                "season": e["season"],
                "detail": "",
                "is_current_season": e["season"] == current_season,
            })

    is_new_record = bool(entries and entries[0].get("is_current_season", False))

    return {
        "record": record_name,
        "entries": entries,
        "is_new_record": is_new_record,
    }


def _build_player_record(
    record_name: str,
    top10_key: str,
    all_time: dict,
    value_field: str,
    current_season: str,
    detail_fn=None,
    min_gp: int = 0,
    unit: str = "",
    note: str = "",
) -> dict:
    """Build a player/rookie record entry with top-10 leaderboard."""
    if detail_fn is None:
        detail_fn = lambda e: f"Wk {e.get('week', '?')}"

    top10_raw = all_time.get(top10_key, [])

    entries = []
    for i, e in enumerate(top10_raw):
        is_current = e.get("season", "") == current_season
        entries.append({
            "rank": i + 1,
            "value": round(e.get(value_field, 0), 2),
            "player": e.get("player_name", "") or e.get("manager", ""),
            "manager": e.get("manager", ""),
            "season": e.get("season", ""),
            "detail": detail_fn(e),
            "is_current_season": is_current,
        })

    is_new_record = bool(entries and entries[0].get("is_current_season", False))

    record_dict = {
        "record": record_name,
        "entries": entries,
        "is_new_record": is_new_record,
    }
    if min_gp:
        record_dict["min_gp"] = min_gp
    if unit:
        record_dict["unit"] = unit
    if note:
        record_dict["note"] = note

    return record_dict



# =============================================================================
# KEEPER WATCH TABLE
# =============================================================================


def build_keeper_watch(data: FantasyData, week: int) -> dict:
    """The keeper watch: every rostered player's chance his manager keeps him
    next offseason (keepability v3, KEEPABILITY_V3_DESIGN.md), at K = 5 and
    K = 6, his rank on his team, the as-of model used and the level, prior
    and age behind it -- plus the summary's facts. Stamped with the report
    week (advice.protected_keepers raises on a stale stamp).

    The one source every consumer reads. There is no fallback: a missing
    history or parameters file RAISES; a newsletter does not quietly fall
    back to an older formula (v2.2 and the v1 single-season score retired
    10-29, HANDOFF_KEEPABILITY_C_WIRE)."""
    from . import keepability_v3
    print(f"  Building keepability v3 for {len(data.get_current_rosters())} teams...")
    kw = keepability_v3.keeper_watch(data, week, root=getattr(data, "base_path", None)
                                     or keepability_v3.ROOT)
    print(f"  \u2713 Keepability v3: {len(kw['players'])} players, model '{kw['as_of_point']}' "
          f"(log through {kw['as_of']})")
    return kw


# =============================================================================
# DRAFT VALUE TRACKER
# =============================================================================

# H56: the record book's lists measured against a pick's slot
PICK_POSITION_TOP10 = ("biggest_draft_steal_top10", "biggest_draft_bust_top10",
                       "biggest_draft_steal_totalfp_top10", "biggest_draft_bust_totalfp_top10")

# Value label thresholds (deviation from expected mid FPPG)
DRAFT_STEAL_THRESHOLD = 4.0    # actual >= mid + 4 -> Steal
DRAFT_GOOD_THRESHOLD = 1.0     # actual >= mid + 1 -> Good Value
DRAFT_FAIR_LOW = -3.0          # actual >= mid - 3 -> Fair
                                # actual < mid - 3  -> Bust


def _pick_is_keeper(pick: dict, round_num: int) -> bool:
    """True if a draft pick is a keeper rather than a drafted selection.

    Prefers the explicit is_keeper flag written into DRAFT_PICKS_CURRENT.json
    and all_drafts.json. Falls back to a round threshold read from
    league_config (total_draft_rounds) only when the flag is absent, so a
    hand-built or legacy picks file still classifies correctly.
    """
    if "is_keeper" in pick:
        return bool(pick["is_keeper"])
    drafted_rounds = LEAGUE_STRUCTURE.get("total_draft_rounds", 9)
    return round_num > drafted_rounds


def build_add_budget(data: FantasyData, week: int, *, ledger_view: dict) -> dict:
    """Adds used and remaining for the week that is currently open.

    The newsletter is written after a week closes, inside the NEXT week (on
    Monday night, after its window, since 11-30: Nick, 11-25). So the live
    question is not how many adds were used in the week just finished -- it is
    how many each team has left in the one that just opened.

    Counted the way the hub counts them (move_ledger.counted_adds_by_week; 5g
    s.1): every synced waivers file placed by transaction_rulings.
    add_budget_week (rule 7: a group-chat claim from week N applied in week
    N+1's window is LISTED in week N+1's file, marked "(week N claim)", and
    counted in week N), plus, in the ledger's "on" mode, every live chat claim
    not yet in Yahoo in its claim week: a claim uses an add the moment it is
    posted (rules 10 and 12). On 11-24 the report read the waivers files alone
    and showed Hayden 2 left with Daniels claimed (ledger entry 8).

    ledger_view: move_ledger.hub_view at the build's clock (required: Yahoo's
    files alone miss every pending claim). Before 2026-27 there was no add
    budget, and this returns None rather than reporting everyone as unlimited
    or everyone as over.
    """
    budget = add_budget_for(CURRENT_SEASON)
    if budget is None:
        return None
    if ledger_view is None:
        raise ValueError("build_add_budget needs the move ledger (move_ledger.hub_view): a group-chat "
                         "claim uses an add the moment it is posted (rules 10 and 12), and Yahoo's "
                         "synced adds alone miss it")

    upcoming = week + 1
    root = Path(__file__).resolve().parent.parent
    path = root / "data" / f"waivers_week{upcoming}.txt"

    # The commissioner's rulings (config/TRANSACTION_RULINGS.json) apply:
    # a voided add counts nowhere (Garrett's 10-26 Paul George), a claim
    # counts in its claim week. A ruling that matches no line raises.
    from . import transaction_rulings as _tr, move_ledger as _ml
    schedule = getattr(data, "schedule", None) or _tr._schedule(root)
    applied = []
    if path.is_file():
        _, applied = _tr.waiver_lines(path, root, upcoming, schedule)
    ledger_mode = _ml.mode()
    counts = _ml.counted_adds_by_week(root, schedule, ledger_view, ledger_mode=ledger_mode)
    used = counts.get(upcoming, {})
    over = _tr.over_budget(counts, budget)
    for wk, mgr, n in over:
        print(f"  WARNING: {mgr} used {n} adds in week {wk}, over the budget of {budget} "
              "(rule 6; Nick's call what that means)")
    # the live claims counted in the upcoming week, shown as such
    claims = {}
    if ledger_mode == "on":
        for c in ledger_view.get("live_claims") or []:
            if int(c["claim_week"]) == upcoming:
                wday = date.fromisoformat(str(c["window"])[:10])
                claims.setdefault(c["manager"], []).append(
                    {"player": c["player"], "window": c["window"], "entry": c["entry"],
                     "label": f"{c['player']} (chat claim, joins {wday:%m-%d})"})
    managers = {}
    for manager in MANAGERS:
        players = used.get(manager, []) or []
        mine = claims.get(manager, [])
        claimed = {c["player"] for c in mine}
        managers[manager] = {
            "used": len(players),
            "remaining": max(budget - len(players), 0),
            "players": list(players),
            "claims": mine,
            "shown": [p for p in players if p not in claimed] + [c["label"] for c in mine],
            "over_budget": len(players) > budget,
        }
    return {
        "week": upcoming,
        "budget": budget,
        "managers": managers,
        "source_exists": path.is_file(),
        "rulings_applied": [r.label() for r in applied],
        "over_budget_weeks": [{"week": wk, "manager": m, "used": n} for wk, m, n in over],
        "ledger": {"mode": ledger_mode,
                   "live_claims": sum(len(v) for v in claims.values())},
        "_note": (f"Adds used so far in week {upcoming}, which opened at "
                  f"12:01 AM on its first day. Trades do not count; a group-chat claim "
                  f"counts in the week it was claimed in (rule 7), from the moment it is "
                  f"posted (rules 10 and 12). "
                  f"{'No add data synced yet for this week.' if not path.is_file() else ''}"),
    }


def build_draft_value_tracker(data: FantasyData, week: int) -> dict:
    """
    Build draft value tracker comparing drafted players' actual production
    to their expected value based on draft position.

    Reads:
        - config/DRAFT_PICKS_CURRENT.json for who was picked where
        - data/historical/DRAFT_ROUND_VALUES.json (modules/draft_values) for
          expected FPPG per round (H56: one curve, by round)
        - PLAYERLOG for actual season stats

    Only grades drafted players. Keepers are listed separately without a
    value label. Drafted-vs-keeper is decided by the is_keeper flag, since
    the keeper rounds shift when the roster changes (8-13 through 2025-26,
    10-15 from 2026-27).

    Returns:
        {
            "drafted": [
                {
                    "player_name": "Cooper Flagg",
                    "manager": "Garrett",
                    "round": 1,
                    "pick": 1,
                    "expected_fppg": 41.0,
                    "actual_fppg": 38.50,
                    "total_fp": 1540.0,
                    "gp": 40,
                    "value": "Fair",
                    "delta": -2.5,
                    "still_rostered": True,
                    "status": "rostered",   # rostered|traded|claimed|dropped
                    "out_for_season": False,
                },
                ...
            ],
            "keepers": [ ... same fields minus value/delta ... ]
        }
    """
    import pandas as pd

    base = data.base_path

    # Load draft picks
    draft_file = base / "config" / "DRAFT_PICKS_CURRENT.json"
    if not draft_file.exists():
        return {"drafted": [], "keepers": []}
    with open(draft_file, encoding="utf-8") as f:
        draft_data = json.load(f)
    picks = draft_data.get("picks", [])

    # Expected value by round (H56: modules/draft_values, one curve)
    from . import draft_values as _dv
    try:
        round_values = _dv.load(base)
    except _dv.DraftValuesError:
        return {"drafted": [], "keepers": []}

    # Build season stats from PLAYERLOG (all games where player scored)
    plog = data.playerlog
    played_mask = (
        (plog["week"] <= week)
        & (plog["fantasy_points"].notna())
        & (plog["fantasy_points"] != 0.0)
        & (plog["nba_opponent"].notna())
    )
    played = plog[played_mask]

    player_season = PlayerIndex()
    for pname, grp in played.groupby("player_name"):
        gp = len(grp)
        total_fp = grp["fantasy_points"].sum()
        player_season[pname] = {
            "gp": gp,
            "total_fp": round(total_fp, 1),
            "fppg": round(total_fp / gp, 2) if gp > 0 else 0.0,
        }

    # Get current rosters for status check
    rosters = data.get_current_rosters()
    current_mgr_lookup = {}  # player -> current manager (or "FA")
    for mgr, players in rosters.items():
        for p in players:
            current_mgr_lookup[p] = mgr

    # Load waiver adds to distinguish trades from drop-and-claims
    waiver_adds_set = set()
    waiver_dir = base / "data"
    import glob as _glob
    import re as _re
    # FIXED: Match manager name by MANAGERS lookup so multi-word names
    # (e.g., "Mary Jane") are not truncated to the first word by \w+.
    _date_prefix = _re.compile(r'- \[\d{4}-\d{2}-\d{2}\]\s+(.+)$')
    from .transaction_rulings import waiver_lines as _waiver_lines
    for wf in sorted(_glob.glob(str(waiver_dir / "waivers_week*.txt"))):
        _wk = _re.search(r"waivers_week(\d+)\.txt$", wf)
        _lines = (_waiver_lines(wf, base, int(_wk.group(1)), data.schedule)[0] if _wk
                  else open(wf, encoding="utf-8").read().splitlines())
        for line in _lines:
            prefix_match = _date_prefix.match(line.strip())
            if not prefix_match:
                continue
            rest = prefix_match.group(1)
            for _mgr in MANAGERS:
                token = f"{_mgr}: "
                if rest.startswith(token):
                    from .transaction_rulings import split_claim_mark
                    player, _ = split_claim_mark(rest[len(token):])
                    waiver_adds_set.add((_mgr, player))
                    break

    # Load OFS players from INJURY_OVERRIDES
    # Resolved names (load_resolved_injury_overrides) and PlayerIndex
    # membership: a draft-pick spelling and an override spelling of the same
    # player used to be two people here.
    ofs_players = PlayerIndex()
    if (base / "config" / "INJURY_OVERRIDES.json").exists():
        overrides = load_resolved_injury_overrides(base)
        for inj in overrides.get("players", []):
            if inj.get("notes", "").lower().startswith("out for season"):
                ofs_players[inj["player_name"]] = True

    drafted = []

    for pick in picks:
        pname = pick.get("player_name", "Unknown")
        manager = pick.get("manager", "Unknown")
        round_num = pick.get("round", 0)
        pick_num = pick.get("pick_number", 0)

        # Skip keepers -- only drafted players get a value grade.
        #
        # Split on the is_keeper flag, not a round number. Keeper rounds moved
        # from 8-13 to 10-15 in 2026-27 when two IL+ slots became bench slots
        # and the draft grew from 13 rounds to 15; the old "round_num >= 8"
        # check would have silently dropped both new drafted rounds -- 8 of 36
        # picks -- out of the tracker every week.
        if _pick_is_keeper(pick, round_num):
            continue

        season = player_season.get(pname, {})
        actual_fppg = season.get("fppg", 0.0)
        total_fp = season.get("total_fp", 0.0)
        gp = season.get("gp", 0)

        # Determine player status: rostered / traded / claimed / dropped
        now_on = current_mgr_lookup.get(pname, "FA")
        if now_on == "FA":
            status = "dropped"
        elif now_on != manager:
            # Changed teams -- check if via waiver claim or trade
            if (now_on, pname) in waiver_adds_set:
                status = "claimed"
            else:
                status = "traded"
        else:
            status = "rostered"

        is_ofs = pname in ofs_players

        # Grade against the round's expected FPPG (H56: by round; a round the
        # table lacks raises -- a live pick is always in a live round)
        expected_mid = _dv.value(round_values, "fppg", int(round_num))["value"]

        delta = round(actual_fppg - expected_mid, 2)
        value = _compute_draft_value(delta, gp)

        drafted.append({
            "player_name": pname,
            "manager": manager,
            "round": round_num,
            "pick": pick_num,
            "expected_fppg": expected_mid,
            "actual_fppg": actual_fppg,
            "total_fp": total_fp,
            "gp": gp,
            "value": value,
            "delta": delta,
            "still_rostered": status == "rostered",
            "status": status,
            "out_for_season": is_ofs,
        })

    # Sort drafted by delta descending (biggest steals first)
    drafted.sort(key=lambda x: -x["delta"])

    return {"drafted": drafted}


def _compute_draft_value(delta: float, gp: int) -> str:
    """
    Assign a value label based on actual vs expected FPPG delta.

    Players with fewer than 10 games get 'Too Early' instead of
    Steal/Bust since the sample is too small.
    """
    if gp < 10:
        return "Too Early"
    if delta >= DRAFT_STEAL_THRESHOLD:
        return "Steal"
    if delta >= DRAFT_GOOD_THRESHOLD:
        return "Good Value"
    if delta >= DRAFT_FAIR_LOW:
        return "Fair"
    return "Bust"


# =============================================================================
# MAIN REPORT BUILDER
# =============================================================================

def _run_advice_guarded(data, week, run_simulations, title_odds, keeper_watch,
                        injury_statuses, freshness_tracker) -> dict:
    """C2/C3 for this week, or a status saying why not. Never raises."""
    try:
        from .advice_runner import run_advice_safely
        from .data_loader import ADVICE_PUBLISH_FROM_WEEK
        launched = ADVICE_PUBLISH_FROM_WEEK is not None and week >= ADVICE_PUBLISH_FROM_WEEK
        if not run_simulations:
            return {"ran": False, "status": "skipped", "published": False,
                    "launched": launched, "week": week,
                    "publish_reason": "this was a --fast run (simulations skipped)"}
        print("Running C2/C3 (waiver plans, trade finder)...")
        out = run_advice_safely(data.base_path, data, week, title_odds=title_odds,
                                keeper_watch=keeper_watch, injury_statuses=injury_statuses,
                                freshness_tracker=freshness_tracker)
        state = "published" if out.get("published") else ("preview" if out.get("ran") else "did not run")
        print(f"  C2/C3 {state}: {out.get('publish_reason')}"
              + (f" ({out.get('runtime_s')}s)" if out.get("runtime_s") else ""))
        return out
    except Exception as e:  # noqa: BLE001
        print(f"  WARNING: C2/C3 wiring failed: {type(e).__name__}: {e}")
        try:
            from .data_loader import ADVICE_PUBLISH_FROM_WEEK as _from
            launched = _from is not None and week >= _from
        except Exception:  # noqa: BLE001
            launched = True   # unknown: say it did not run rather than stay silent
        return {"ran": False, "status": "error", "published": False, "launched": launched,
                "week": week, "publish_reason": f"{type(e).__name__}: {e}"}


def _advice_off(week) -> dict:
    """report["advice"] when season.legacy_advice is "off": C2/C3 did not
    run. `launched` is False: C2/C3 never launched, so the rumor mill's old
    heuristic trade ideas and free-agent targets stay in Section 10 until
    advice v2 ships (Nick, 11-02: "B is fine for Rumor Mill"). With the
    switch "on", the launch rule (cleared from advice_publish_from_week) is
    unchanged. advice_render prints the one line (OFF_LINE)."""
    launched = False
    print("C2/C3 off (season.legacy_advice); Section 10 prints its one line.")
    return {"ran": False, "status": "off", "published": False, "launched": launched,
            "week": week, "legacy_advice": "off",
            "publish_reason": "season.legacy_advice is \"off\" until advice v2 ships "
                              "(claude/ADVICE_V2_DESIGN.md)"}


CLOSING_SIDED = ("spread", "win_prob", "moneyline", "std_dev", "banked", "remaining_mean",
                 "projected_final", "team_name")


def apply_closing_line(betting_lines, payload: dict) -> None:
    """5g s.7: put Monday's closing line (closing_line.for_weekly_build's
    payload, output/closing_line_week<N+1>.json) into the report's previews,
    in place: spread, moneyline, over/under, win chances, projected finals
    (avg_score is the projected final, as in a pre-week line). Everything else
    in a preview (positions, starts, health, key players, series) stays the
    report's own. Matched by the pair of managers, either way round; a preview
    with no closing matchup, or a closing matchup with no preview, raises."""
    if int(payload.get("week", -1)) != int(betting_lines.week):
        raise ValueError(f"the closing line is for week {payload.get('week')}, the report's lines for "
                         f"week {betting_lines.week}")
    by = {}
    for ln in payload.get("lines") or []:
        by[frozenset((ln["manager_a"], ln["manager_b"]))] = ln
    used = set()
    for pv in betting_lines.matchup_previews:
        bl = pv.betting_line
        key = frozenset((bl.manager_a, bl.manager_b))
        ln = by.get(key)
        if ln is None:
            raise ValueError(f"the week {betting_lines.week} closing line has no {bl.manager_a} v "
                             f"{bl.manager_b} matchup")
        used.add(key)
        flip = ln["manager_a"] != bl.manager_a
        try:
            for f in CLOSING_SIDED:
                a, b = ln[f"{f}_a"], ln[f"{f}_b"]
                if flip:
                    a, b = b, a
                setattr(bl, f"{f}_a", a)
                setattr(bl, f"{f}_b", b)
            bl.over_under = ln["over_under"]
        except KeyError as e:
            raise ValueError(f"the week {betting_lines.week} closing line's {ln.get('matchup')} has no "
                             f"{e.args[0]}") from None
        bl.avg_score_a, bl.avg_score_b = bl.projected_final_a, bl.projected_final_b
    extra = [" v ".join(sorted(k)) for k in by if k not in used]
    if extra:
        raise ValueError(f"the week {betting_lines.week} closing line has matchups the report does not: "
                         + ", ".join(extra))


def _published_line_records(data, betting_lines, seed, num_betting_sims,
                           injury_statuses) -> list:
    """calibration_log records for the lines this build publishes."""
    if betting_lines is None or not getattr(betting_lines, "matchup_previews", None):
        return []
    from . import calibration_log as cal
    from .simulator_betting import get_dates_in_week, schedule_week
    week = int(betting_lines.week)
    try:
        week_dates = get_dates_in_week(schedule_week(data, week))
    except KeyError:
        week_dates = []
    rosters = {m: list(v) for m, v in (data.get_current_rosters() or {}).items() if v}
    governing = cal.overrides_governing(
        week, week_dates, rosters, (data.injury_overrides or {}).get("players") or [])
    engine = cal.engine_version(data.base_path)
    # 5g s.2b: the stamp on the league clock with its offset (it was naive
    # local time), and the mark: published after the week's first tip
    from .league_clock import league_now
    now = league_now()
    stamp = now.isoformat(timespec="seconds")
    after_tip = now >= cal.week_first_tip(week, data.schedule, data.nba_schedule)
    # The record's identity: the same line key B3's refresh service caches on
    # (week_state.line_cache_key), over the inputs this pre-week line was
    # priced from. A pre-week line has no played state, so state_hash is None.
    # Re-running the build with nothing changed -- Step 7 drafts iteratively --
    # appends nothing; a tag, override or projection that moved appends.
    from . import week_state as ws
    from .projections import load_all_team_projections
    try:
        entry = schedule_week(data, week)
    except KeyError:
        entry = {"week": week}
    teams = load_all_team_projections(data)
    from .roster_plan import for_run, week_rosters
    teams, il_mask = week_rosters(for_run(data, teams, injury_statuses), teams, week)
    key = ws.line_cache_key(
        state_hash=None, tags=ws.tags_fingerprint(injury_statuses or {}, {}),
        projections=ws.projections_fingerprint(teams),
        overrides=ws.governing_overrides(data, week, week_dates, teams),
        schedule=ws.schedule_fingerprint(data, entry), assumptions=(),
        seed=seed, num_simulations=num_betting_sims, engine=engine,
        il={m: sorted(v) for m, v in sorted((il_mask or {}).items())})
    return [
        dict(cal.line_record(preview.betting_line, week=week, season=CURRENT_SEASON,
                             seed=seed, num_simulations=num_betting_sims, engine=engine,
                             line_key=key["key"], as_of=stamp, source=cal.WEEKLY_BUILD,
                             tags=injury_statuses, overrides_governing=governing),
             **{cal.AFTER_FIRST_TIP: after_tip})
        for preview in betting_lines.matchup_previews
    ]


def _lines_metadata(line_source, week: int, priced: bool, now: datetime) -> dict:
    """metadata.lines (5g s.7): which parts of week N+1's preview come from where."""
    nxt = int(week) + 1
    title = f"this report's own season pass, after week {week}"
    if not priced:
        return {"source": None, "week": nxt, "title_odds": title,
                "note": "no betting lines in this report (no simulations, or no week after it)"}
    ls = line_source or {}
    if ls.get("kind") == "closing":
        from .closing_line import LINE_PARTS_CLOSING
        return {"source": "closing", "week": nxt, "file": ls["path"], "close": ls["close"],
                "priced_at": ls["payload"].get("generated_at"),
                "parts": dict(LINE_PARTS_CLOSING), "title_odds": title, "logged": "already (source closing)"}
    return {"source": "own", "week": nxt, "after_close": bool(ls.get("after_close")),
            "close": ls.get("close"), "why": ls.get("why") or "no line source given",
            "priced_at": now.isoformat(timespec="seconds"),
            "parts": {"lines": f"this report: priced from the end of week {week}",
                      "previews": LINE_PARTS_OWN_PREVIEWS},
            "title_odds": title}


LINE_PARTS_OWN_PREVIEWS = "this report: positions, starts, health and key players, from today's rosters and tags"


def build_stats_report(
    data: FantasyData,
    week: int,
    waiver_adds: dict[str, list[str]] = None,
    run_simulations: bool = True,
    num_title_sims: int = None,
    num_betting_sims: int = 5000,
    seed: int = None,
    injury_statuses: dict[str, str] = None,
    freshness_tracker: "FreshnessTracker" = None,
    season_performers: dict = None,
    season_pass_out: list = None,
    now: datetime = None,
    line_source: dict = None,
) -> dict:
    """
    Build complete stats report for a week.
    
    Args:
        data: FantasyData container
        week: Week number to report on
        waiver_adds: Dict mapping manager -> list of waiver add player names
        run_simulations: Whether to run Monte Carlo simulations
        num_title_sims: Simulations for title, playoff and Cup odds (default:
                        config simulations.season_sims)
        num_betting_sims: Number of betting line simulations
        seed: THE seed for this run: every simulator gets it, so a week priced
              in the betting lines and simulated in the bracket share draws.
              Required when run_simulations is set.
        injury_statuses: Dict mapping player_name -> injury status (from Yahoo API)
        freshness_tracker: Optional tracker to filter stale/repetitive content
        season_pass_out: a list the season pass is appended to, so the caller
              can record the run through modules/title_odds_run (step 1c: one
              path for the weekly build's title odds and the nightly run's)
        now: the build's clock (the league clock; default league_now()). The
              move ledger is read as of it (5g s.1): a live group-chat claim
              counts in the add budget and reserves its player in every free-
              agent list; a live chat drop frees his player for the coming week.
        line_source: closing_line.for_weekly_build's answer (5g s.7). "closing":
              week N+1's lines are Monday's closing line, put into the report's
              own previews (apply_closing_line), and the report publishes no
              line records (the closing line is in the calibration log already).
              "own" (or None): the report prices its own line, as before.
    
    Returns:
        Complete stats report as dict (JSON-serializable)
    """
    waiver_adds = waiver_adds or {}
    if num_title_sims is None:
        num_title_sims = SEASON_SIMS
    if run_simulations and seed is None:
        raise ValueError("build_stats_report needs the run's seed when simulations run: "
                         "pass seed= (generate_stats_report chooses one per run)")
    # `is None`, not `or`: an empty Tags (a run priced without tags) carries
    # free_agents_assumed_healthy, and `or {}` would drop it.
    if injury_statuses is None:
        injury_statuses = {}
    # 5g s.1: the move ledger, as the hub reads it, before anything lists a
    # free agent or counts an add. Raises when it cannot be read: never
    # Yahoo's synced files alone.
    from .league_clock import league_now as _league_now
    from . import move_ledger as _ml
    now = now or _league_now()
    data.ledger_view = _ml.hub_view(data.base_path, now, data.nba_schedule)
    
    # Which stage of the season this week belongs to.
    #
    # This deliberately does NOT read playoff_start_week out of SCHEDULE.json.
    # That file is written per season and is stale for most of the preseason;
    # reading week 22 out of last year's copy would put six playoff weeks back
    # into the regular season. league_config's season_structure is the one
    # place the boundary lives.
    phase = phase_for_week(CURRENT_SEASON, week)
    regular_season_weeks = regular_season_weeks_for(CURRENT_SEASON)
    is_playoff = phase in ("playoffs", "cup")
    in_cup = phase == "cup"
    # Playoff odds also render for the FINAL regular-season week, when the
    # standings are locked and the bracket preview is the forward-looking story.
    use_playoff_odds = week >= regular_season_weeks
    
    # Compute weekly report
    report = compute_weekly_report(data, week, waiver_adds)

    # Week N's results go into RECORDS *here*, before anything reads them.
    #
    # They used to go in after the simulations, which left every consumer of
    # "where the season stands" -- the title-odds and playoff-odds sims, the
    # betting lines, the report cards, the power rankings -- reading a file
    # that was still at week N-1 while current_standings below was computed
    # after the write and read week N. One report, two answers; and since the
    # pipeline runs once a week, the disagreeing one is the one that ships.
    #
    # The simulations are the sharpest case: they model the weeks AFTER the
    # completed one, so a record short by a game made expected_record sum to
    # one less than the regular season is long.
    #
    # Only the state phase runs here. The derived history (title-odds trend,
    # bench points, blunders) cannot exist yet and runs after the what-if --
    # see the second call below.
    record_updates = update_records_from_weekly_report(
        data, report, season=CURRENT_SEASON, phase=RECORDS_PHASE_STATE,
    )

    # The season: ONE pass over weeks 1-23 (season_sim.run_season), so title
    # odds, the bracket and the Cup are three readouts of the same imagined
    # seasons -- iteration i is one season, its bracket seeded from its own
    # standings and its Cup from its own points. They used to be three Monte
    # Carlos on three streams, each assuming today's seeds.
    #
    # The pass goes as deep as the season's format does: a season with no
    # bracket or no Cup configured stops at the last stage it has, which is
    # exactly what the separate drivers used to price.
    title_odds = None
    cup_odds = None
    season_pass = None
    if run_simulations:
        through = ("cup" if bracket_rounds() and cup_rounds()
                   else "playoffs" if bracket_rounds() else "regular")
        from .title_odds_run import run_pass, line_anchors
        season_pass = run_pass(data, seed=seed, sims=num_title_sims,
                               statuses=injury_statuses, through=through,
                               tag_anchors=line_anchors(getattr(data, "base_path", ".")))
        if season_pass_out is not None:
            season_pass_out.append(season_pass)
        title_odds = season_pass.playoff_result() if use_playoff_odds else season_pass.title_result()
        # The Cup is a separate competition with its own seeding (points over
        # weeks 1-21), so it is its own readout rather than overwriting the
        # playoff odds. By Cup weeks the bracket is decided, so title_odds
        # above is settled rather than a forecast.
        if in_cup:
            cup_odds = season_pass.cup_result()

    # Money and Exposure (standing_threads.money_section; Nick, 10-29): the
    # ledger of the same pass, plus -- for every manager the roster plan gave
    # a replacement-level stand-in -- his title odds WITHOUT his stand-ins,
    # the counterfactual the section states ("without those pickups he is at
    # about N%"). One extra regular-season pass per such manager, same seed
    # and count; the build's pass and every number it publishes are unchanged.
    money_section = None
    if season_pass is not None and season_pass.through in ("playoffs", "cup"):
        from .standing_threads import money_section as _money_section
        without = {}
        for m, st in (season_pass.standins or {}).items():
            if st:
                cf = run_season(data, num_simulations=num_title_sims, seed=seed,
                                injury_statuses=injury_statuses, through="regular",
                                no_standins=frozenset({m}),
                                tag_anchors=line_anchors(getattr(data, "base_path", ".")))
                without[m] = float(cf.title_result().title_odds[m])
        money_section = _money_section(season_pass, without)

    # Run betting simulation
    betting_lines = None
    published_lines = []
    if run_simulations:
        betting_lines = generate_weekly_betting_lines(
            data, num_simulations=num_betting_sims, seed=seed,
            injury_statuses=injury_statuses
        )
        if (line_source or {}).get("kind") == "closing" and betting_lines is not None:
            # 5g s.7: Monday's closing line goes on the page; it is already in
            # the calibration log (source "closing"), so nothing new is logged
            apply_closing_line(betting_lines, line_source["payload"])
        else:
            # E1: the calibration record of what went on the page, built HERE,
            # where the lines are produced, and written by the caller -- a dry
            # run must not append to an append-only log
            # (modules/calibration_log.py, scripts/generate_stats_report.py).
            published_lines = _published_line_records(
                data, betting_lines, seed, num_betting_sims, injury_statuses)

    # What-if analysis
    matchup_results = {}
    for matchup in report.matchups:
        matchup_results[matchup.manager_a] = {
            "score": matchup.score_a,
            "opponent_score": matchup.score_b,
        }
        matchup_results[matchup.manager_b] = {
            "score": matchup.score_b,
            "opponent_score": matchup.score_a,
        }
    what_if = analyze_weekly_what_if(data, week, matchup_results)

    # The derived half of the records write, AFTER simulations + what_if so we
    # can pass title_odds, bench_points and blunders. Running this earlier
    # would leave title_odds_history empty (freezing the power-rankings trend
    # at "flat") and skip cumulative_blunders -- which is exactly why the
    # whole write used to sit here, and why only this half still does.
    title_odds_for_records = title_odds.title_odds if title_odds else None
    bench_points_for_records = {
        m: a.total_bench_points for m, a in what_if.manager_analysis.items()
    } if what_if is not None else None
    blunders_for_records = {
        m: a.total_blunders for m, a in what_if.manager_analysis.items()
    } if what_if is not None else None
    record_updates += update_records_from_weekly_report(
        data,
        report,
        title_odds=title_odds_for_records,
        bench_points=bench_points_for_records,
        blunders=blunders_for_records,
        season=CURRENT_SEASON,
        phase=RECORDS_PHASE_HISTORY,
    )
    
    # Generate fun facts (compute luck_index early so fun_facts can use it)
    luck_index_data = build_luck_index(data, week)
    fun_facts = generate_fun_facts(
        report, data, record_updates,
        title_odds=title_odds.title_odds if title_odds else None,
        waiver_adds=waiver_adds,
        luck_index=luck_index_data,
        freshness_tracker=freshness_tracker,
    )
    
    # Rumor mill analysis (with title odds and keeper_watch for V2 trade values)
    title_odds_dict = None
    if title_odds:
        # title_odds.title_odds is already dict[str, float] with percentages
        title_odds_dict = title_odds.title_odds
    
    # Build keeper_watch early so rumor mill can use V2 keepability scores
    keeper_watch_data = build_keeper_watch(data, week)
    # Stamped with the week it was computed for: C2's protected keepers
    # refuse a table stamped for any other week (advice.protected_keepers).
    if isinstance(keeper_watch_data, dict):
        keeper_watch_data["week"] = week
    
    rumor_mill = generate_rumor_mill_analysis(
        data, title_odds=title_odds_dict, week=week,
        freshness_tracker=freshness_tracker,
        keeper_watch=keeper_watch_data,
    )

    # C2/C3 -- waiver plans and the trade finder. NOTHING in here may break
    # the report: the whole block, import included, is guarded, and
    # advice_runner.run_advice_safely turns engine failures into a status
    # Section 10 prints. Test: tests/test_advice_wiring.py.
    # season.legacy_advice (required, read OUTSIDE the guard so a bad switch
    # raises): "off" means C2/C3 never runs (Nick, 11-01; advice v2,
    # claude/ADVICE_V2_DESIGN.md) and Section 10 prints one line instead.
    from .data_loader import legacy_advice_on
    if legacy_advice_on():
        advice = _run_advice_guarded(data, week, run_simulations, title_odds,
                                     keeper_watch_data, injury_statuses, freshness_tracker)
    else:
        advice = _advice_off(week)
    if advice.get("launched"):
        # From the launch week the old trade ideas / FA targets never stand in
        # for C2/C3, even when C2/C3 did not run -- Section 10 says why instead.
        rumor_mill.trade_ideas = []
        rumor_mill.free_agent_targets = []
    
    if season_performers is None:
        season_performers = build_season_performers(data.base_path, week)
    _sp_status = dict((season_performers or {}).get("status") or {})

    # Build report sections
    stats_report = {
        "metadata": {
            # Stats Corner's season tables: as of when, how complete, and
            # whether --allow-incomplete-season-performers let them through.
            "season_performers": _sp_status,
            "season_year": data.season_year,
            "week": week,
            "date_range": {
                "start": report.date_range[0].isoformat(),
                "end": report.date_range[1].isoformat(),
            },
            "generated_at": datetime.now().isoformat(),
            "seed": seed,
            # 5g s.7: where each part of the week N+1 preview comes from
            "lines": _lines_metadata(line_source, week, betting_lines is not None, now),
            # title odds are this report's own season pass, after week N
            "title_odds_as_of": f"after week {week}",
            # 5g s.1: the move ledger the free-agent lists and the add budget read
            "move_ledger": {"as_of": now.isoformat(timespec="seconds"),
                            "reserved": sorted(data.ledger_view["claimed"]),
                            "freed": sorted(data.ledger_view["dropped"])},
            # E1: what the betting section published, for the calibration log.
            # The caller appends these (never a dry run) and settles the weeks
            # that have closed -- modules/calibration_log.py.
            "published_lines": published_lines,
        },
        
        "matchup_summaries": build_matchup_summary(report, data.records, data=data, week=week),
        
        "team_stats": build_team_stats(report),
        
        "report_cards": build_report_cards(report, data, what_if),
        
        "looking_ahead": dataclass_to_dict(betting_lines) if betting_lines else None,
        
        "player_of_week": build_player_of_week(report),
        
        "fun_facts": [{"text": f.text, "category": f.category} for f in fun_facts],
        
        "what_if": {
            "manager_analysis": {
                m: {
                    "total_bench_points": a.total_bench_points,
                    "total_potential_gain": a.total_potential_gain,
                    "would_flip_matchup": a.would_flip_matchup,
                    "top_swaps": [s.to_dict() for s in a.swaps[:3]],
                    # NL1B: the week's single best one (top_swaps is the first
                    # three in day order); None when no swap gained
                    "best_swap": max(a.swaps, key=lambda s: s.gain).to_dict() if a.swaps else None,
                    "blunders": a.total_blunders,
                    "blunder_points": round(a.total_blunder_points, 1),
                    "blunder_details": [b.to_dict() for b in a.blunders],
                }
                for m, a in what_if.manager_analysis.items()
            },
            "notable_swaps": what_if.notable_swaps,
        },
        
        "power_rankings": build_power_rankings(title_odds, data.records, data.leaguehistory, keeper_watch=keeper_watch_data,
                                                 same_race=not (use_playoff_odds and week == regular_season_weeks)) if title_odds else None,
        
        "best_worst": build_best_worst(report, data, week),
        
        # Step 6 fetches it first and refuses an incomplete one unless
        # --allow-incomplete-season-performers; any other caller gets it here,
        # strictly (an incomplete section raises).
        "season_performers": season_performers,
        
        "advice": advice,
        "rumor_mill": {
            "trade_ideas": [dataclass_to_dict(t) for t in rumor_mill.trade_ideas],
            "free_agent_targets": [dataclass_to_dict(t) for t in rumor_mill.free_agent_targets],
            "hot_streak_candidates": [dataclass_to_dict(h) for h in rumor_mill.hot_streak_candidates],
            "drop_candidates": [dataclass_to_dict(d) for d in rumor_mill.drop_candidates],
        },
        
        "current_standings": [
            {
                "manager": m,
                "record": str(data.get_manager_record(m)),
            }
            # Use H2H-aware ranker so ties resolve via league tiebreaker_rules
            # (head-to-head regular-season series, then total points), not just
            # raw win count -- which would alphabetize ties.
            for m in rank_managers_by_standings(data)
        ],
        
        "record_updates": [
            {
                "type": u.record_type,
                "description": u.description,
                "value": u.current_value,
                # NL1: the mark it beat (None for a first mark); the record
                # being this season's, not the all-time book's
                "previous": u.previous_value,
            }
            for u in record_updates
        ],
        
        "all_time_records": build_all_time_records(data.records),
        
        "season_fppg_stats": data.records.get("season_fppg_stats", {}),
        
        "scoring_trends": build_scoring_trends(data.records, week),
        
        "rosters": build_rosters(data),
        
        "current_streaks": build_current_streaks(data.records),
        
        "season_health": build_season_health(data),
        
        "current_team_health": build_current_team_health(data, week,
                                                          injury_statuses=injury_statuses),

        # === NEW FEATURES ===
        "luck_index": luck_index_data,
        "historical_luck": build_historical_luck(data, week, current_season=CURRENT_SEASON),

        "waiver_roi": build_waiver_roi(data, week),
        # Bound here and reused two lines down so the grid's "Recoverable"
        # column spends each manager's REMAINING adds, not the league rule.
        # Dict literals evaluate in source order, so _ab is set first.
        "add_budget": (_ab := build_add_budget(data, week, ledger_view=data.ledger_view)),

        # IL slots from the same roster plan the betting lines use.
        "schedule_strength": build_schedule_strength(data, week, add_budget=_ab,
                                                     injury_statuses=injury_statuses),

        "consistency_scores": build_consistency_scores(data, week),

        "positional_breakdown": build_positional_breakdown(data, week),

        "bench_report": build_bench_report(data, week),

        "record_book": build_record_book(data),

        "keeper_watch": keeper_watch_data,
        "money_section": money_section,

        "draft_value_tracker": build_draft_value_tracker(data, week),
    }
    
    # Add playoff-specific data when applicable.
    # use_playoff_odds is True for the final regular season week AND actual playoff weeks,
    # so the championship odds section renders for all of them.
    # is_playoff_week tells the formatter to use the playoff section 7 layout.
    stats_report["is_playoff_week"] = use_playoff_odds
    if use_playoff_odds and isinstance(title_odds, PlayoffOddsResult):
        stats_report["playoff_odds"] = {
            "playoff_round": title_odds.playoff_round,
            "semi_matchups": title_odds.semi_matchups,
            "championship_matchup_probs": title_odds.championship_matchup_probs,
            "seeds": title_odds.seeds,
            "finish_distribution": title_odds.finish_distribution,
            "round_weeks": title_odds.round_weeks,
            "sweep_probability": title_odds.sweep_probability,
        }

    stats_report["is_cup_week"] = bool(in_cup)
    if isinstance(cup_odds, CupOddsResult):
        stats_report["cup_odds"] = {
            "cup_round": cup_odds.cup_round,
            "semi_matchups": cup_odds.semi_matchups,
            "seeds": cup_odds.seeds,
            "seeding_points": cup_odds.seeding_points,
            "seeding_weeks": list(cup_odds.seeding_weeks),
            "cup_odds": cup_odds.cup_odds,
            "finish_distribution": cup_odds.finish_distribution,
            "round_weeks": cup_odds.round_weeks,
            "keeper_stakes": cup_odds.keeper_stakes,
        }

    # NL1 (claude/HANDOFF_NL1_NEWSLETTER_REDESIGN_2026-12-07.md s.4): the
    # newsletter's figures (every candidate, the picks and what each draws),
    # the week-at-a-glance tiles, and whether this issue may carry a pull
    # quote (not when the previous published issue had one). Step 9 draws
    # exactly these picks. A malformed newsletter.figures config raises.
    from . import nl_figures as _nl_figures
    stats_report.update(_nl_figures.build(stats_report, base=data.base_path, data=data))
    for _p in stats_report["figures"]["problems"]:             # said in the run's output, not only in the block
        print(f"  FIGURE DATA PROBLEM: {_p['id']}{' ' + '-'.join(_p['matchup']) if _p['matchup'] else ''}: "
              f"{_p['problem']}")

    return stats_report


def _season_wl(e: dict) -> str:
    """The W-L to print for a season leaderboard entry, with its scope named.

    Entries written from 2026-27 onward carry the COMPETITIVE record
    (`reg_wins`/`reg_losses`/`reg_weeks`) alongside the all-games pair the
    leaderboards have always stored; scripts/backfill_season_record_scope.py
    filled those in for the seasons already on file.

    Either way the scope is named rather than assumed. The competitive season
    is 15 weeks from 2026-27 and was 21 before it, and the all-games figure
    now includes a six-week bracket and a two-week Cup -- so an unlabelled
    record is the one number in the book that can honestly be read two ways.
    """
    def wlt(w, l, t):
        return f"{w}-{l}" + (f"-{t}" if t else "")
    if e.get("reg_weeks"):
        return (f"{wlt(e.get('reg_wins', 0), e.get('reg_losses', 0), e.get('reg_ties', 0))} "
                f"regular season ({e['reg_weeks']} wks)")
    return f"{wlt(e.get('wins', 0), e.get('losses', 0), e.get('ties', 0))} all games"


def _season_detail(e: dict, tail: str) -> str:
    """One leaderboard detail line: scoped record, then the volume figure."""
    return f"{_season_wl(e)}, {tail}"


def build_all_time_records(records: dict) -> dict:
    """Build all-time records section for newsletter."""
    all_time = records.get("all_time", {})
    if not all_time:
        return None
    
    # Career standings
    careers = all_time.get("manager_careers", {})
    career_standings = sorted(
        [
            {
                "manager": m,
                "wins": stats.get("total_wins", 0),
                "losses": stats.get("total_losses", 0),
                "win_pct": stats.get("win_pct", 0),
                # Explicit denominator. A season adds 21 regular-season games
                # through 2025-26 and 15 from 2026-27, so career totals accrue
                # at two different rates and the count alone is misleading.
                # Sorting stays on win_pct, which is era-independent.
                "games_played": stats.get(
                    "games_played",
                    stats.get("total_wins", 0) + stats.get("total_losses", 0)),
                "games_scope": stats.get("games_scope", "regular_season"),
                "total_points": stats.get("total_points_scored", 0),
            }
            for m, stats in careers.items()
        ],
        key=lambda x: -x["win_pct"]
    )
    
    # H2H records.
    #
    # All-time head-to-head is regular-season only, so it now accrues at 5
    # meetings per season instead of 7. The counts still go up, just more
    # slowly -- which makes the rate the honest comparator across eras and the
    # count the flavour. Both are published; the renderer leads with the rate.
    h2h_summary = {}
    for key, data in all_time.get("h2h", {}).items():
        # Extract just wins, not the games list
        entry = {k: v for k, v in data.items() if k != "games"}
        wins = {k: v for k, v in entry.items() if isinstance(v, (int, float))}
        played = sum(wins.values())
        entry["games"] = played
        entry["pct"] = {
            k: round((v / played) * 100, 1) if played else 0.0
            for k, v in wins.items()
        }
        h2h_summary[key] = entry
    
    # Record book
    return {
        "career_standings": career_standings,
        "h2h_records": h2h_summary,
        "highest_weekly_score": all_time.get("highest_weekly_score"),
        "lowest_weekly_score": all_time.get("lowest_weekly_score"),
        "biggest_blowout": all_time.get("biggest_blowout"),
        "closest_game": all_time.get("closest_game"),
        "longest_win_streaks": {
            m: s for m, s in all_time.get("longest_win_streaks", {}).items()
        },
        "longest_loss_streaks": {
            m: s for m, s in all_time.get("longest_loss_streaks", {}).items()
        },
    }


def save_stats_report(report: dict, output_path) -> None:
    """Save the stats report dict to a JSON file."""
    from pathlib import Path as _Path
    p = _Path(output_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)




# =============================================================================
# TESTING / MAIN
# =============================================================================

if __name__ == "__main__":
    import sys
    from .data_loader import load_all_data
    
    base = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    week = int(sys.argv[2]) if len(sys.argv) > 2 else 11
    
    print(f"Loading data from: {base.absolute()}")
    print(f"Building report for week {week}")
    print("-" * 50)
    
    data = load_all_data(base)
    
    # Load waivers
    waiver_file = base / f"data/waivers_week{week}.txt"
    waivers = load_waiver_adds(str(waiver_file))
    
    # Build report (with fewer simulations for testing)
    report = build_stats_report(
        data, week, waivers,
        run_simulations=True,
        num_title_sims=1000,
        num_betting_sims=500,
        seed=42,
    )
    
    # Save
    output_path = base / f"output/stats_report_week{week}.json"
    save_stats_report(report, output_path)
    
    print(f"\nReport saved to: {output_path}")
    print(f"Report sections: {list(report.keys())}")
