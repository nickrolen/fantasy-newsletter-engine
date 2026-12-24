"""
schedule_strength.py

Computes schedule strength for each fantasy manager by simulating optimal
daily lineups.  Instead of naively summing every rostered player's NBA
games (which inflates bench-heavy rosters), this module determines how
many games actually fit into starting slots on each game day.

KEY CONCEPT -- "startable games":
  On any given day a manager can start at most 10 players:
      PG(1) SG(1) G(1) SF(1) PF(1) F(1) C(2) Util(2)
  If 14 healthy players have games that day, only 10 start; the other 4
  sit on the bench no matter what.  "startable_games" counts only the
  games that make it into an optimal lineup (greedy by projected FPPG).

DESTINATION: Section 3 (Betting Lines) -- explains *usable* schedule
advantages, not just raw game counts.

DATA SOURCES:
  - nba_schedule_2025-26.json: Every NBA game with date, home, away
  - ROSTERS.json: Which players belong to which manager
  - PLAYERLIST.xlsx: player_name -> nba_team, position(s), projectedFPPG
  - SCHEDULE.json: Fantasy week date ranges
  - INJURY_OVERRIDES.json: Who is injured (for weekly view)

INTEGRATION POINTS:
  - report_builder.py: build_stats_report() calls build_schedule_strength()
  - format_stats_report.py: Section 3 uses startable_games in betting lines
"""

from datetime import date, datetime, timedelta
from typing import Optional

import pandas as pd

from .data_loader import (PlayerIndex, FantasyData, MANAGERS, TOTAL_WEEKS,
                          roster_index, add_budget_for)
from .lineup_fill import exact_fill, max_starters, open_seats
from .absence import parse_return_date


# Date parsing warnings: avoid silently dropping NBA games when schedule dates are malformed.
MAX_DATE_PARSE_WARNINGS = 5
_DATE_PARSE_WARNINGS_SHOWN = 0
_WARNED_DATE_PARSE_KEYS: set[tuple[str, str, str]] = set()


def _warn_bad_game_date(raw_date: object, home: object, away: object) -> None:
    """Print a limited number of warnings for unparseable NBA schedule dates."""
    global _DATE_PARSE_WARNINGS_SHOWN

    key = (str(raw_date), str(home), str(away))
    if key in _WARNED_DATE_PARSE_KEYS:
        return
    _WARNED_DATE_PARSE_KEYS.add(key)

    _DATE_PARSE_WARNINGS_SHOWN += 1
    if _DATE_PARSE_WARNINGS_SHOWN <= MAX_DATE_PARSE_WARNINGS:
        print(
            f"Warning: Could not parse NBA schedule date {raw_date!r} for game {away}@{home}; skipping."
        )
    elif _DATE_PARSE_WARNINGS_SHOWN == MAX_DATE_PARSE_WARNINGS + 1:
        print(
            "Warning: More unparseable NBA schedule dates encountered; further warnings suppressed."
        )


# ============================================================================
# CONSTANTS
# ============================================================================

# The 30 real NBA teams.  Anything else (All-Star, exhibition) is filtered.
NBA_TEAMS = {
    "ATL", "BKN", "BOS", "CHA", "CHI", "CLE", "DAL", "DEN", "DET",
    "GSW", "HOU", "IND", "LAC", "LAL", "MEM", "MIA", "MIL", "MIN",
    "NOP", "NYK", "OKC", "ORL", "PHI", "PHX", "POR", "SAC", "SAS",
    "TOR", "UTA", "WAS",
}

# Yahoo H2H fantasy basketball starting slots.
# Each tuple: (slot_name, set_of_eligible_positions, capacity)
# Ordered from MOST restrictive to LEAST restrictive -- this ordering is
# critical for the greedy lineup algorithm.
SLOT_DEFINITIONS = [
    ("PG",   {"PG"},           1),
    ("SG",   {"SG"},           1),
    ("SF",   {"SF"},           1),
    ("PF",   {"PF"},           1),
    ("C",    {"C"},            2),
    ("G",    {"PG", "SG"},     1),
    ("F",    {"SF", "PF"},     1),
    ("Util", {"PG", "SG", "SF", "PF", "C"}, 2),
]

# Max starters per day (sum of all slot capacities)
MAX_STARTERS_PER_DAY = sum(cap for _, _, cap in SLOT_DEFINITIONS)  # 10


# ============================================================================
# CORE: NBA SCHEDULE HELPERS
# ============================================================================

def count_nba_team_games(
    nba_schedule: dict,
    start_date: date,
    end_date: date,
) -> dict[str, int]:
    """
    Count how many games each NBA team plays in a date range (inclusive).

    Filters out All-Star / exhibition games (non-NBA team codes),
    games with None for home or away, and games outside the date range.

    Returns:
        Dict mapping NBA team abbreviation -> game count.
    """
    team_games: dict[str, int] = {team: 0 for team in NBA_TEAMS}

    for game in nba_schedule.get("games", []):
        home = game.get("home")
        away = game.get("away")
        if home is None or away is None:
            continue
        if home not in NBA_TEAMS or away not in NBA_TEAMS:
            continue

        raw_date = game.get("date", "")
        try:
            game_date = datetime.fromisoformat(
                raw_date.replace("Z", "+00:00")
            ).date()
        except (ValueError, AttributeError):
            _warn_bad_game_date(raw_date, home, away)
            continue

        if start_date <= game_date <= end_date:
            team_games[home] += 1
            team_games[away] += 1

    return team_games


def get_daily_nba_schedule(
    nba_schedule: dict,
    start_date: date,
    end_date: date,
) -> dict[date, set[str]]:
    """
    Build a day-by-day lookup of which NBA teams are playing.

    Returns:
        Dict mapping each date -> set of NBA team abbreviations with a
        game that day.
        Example: {date(2026,2,2): {"LAL","BOS","DEN",...}, ...}
    """
    daily: dict[date, set[str]] = {}

    for game in nba_schedule.get("games", []):
        home = game.get("home")
        away = game.get("away")
        if home is None or away is None:
            continue
        if home not in NBA_TEAMS or away not in NBA_TEAMS:
            continue

        raw_date = game.get("date", "")
        try:
            game_date = datetime.fromisoformat(
                raw_date.replace("Z", "+00:00")
            ).date()
        except (ValueError, AttributeError):
            _warn_bad_game_date(raw_date, home, away)
            continue

        if start_date <= game_date <= end_date:
            if game_date not in daily:
                daily[game_date] = set()
            daily[game_date].add(home)
            daily[game_date].add(away)

    return daily


# ============================================================================
# CORE: PLAYER INFO
# ============================================================================

def build_player_team_map(playerlist: pd.DataFrame) -> dict[str, str]:
    """
    Build a mapping from player name to their NBA team abbreviation.

    Kept for backward compatibility -- callers that only need the team
    can still use this lighter-weight lookup. Names through PlayerIndex (12-23): as a plain dict, rostered
    players whose names Yahoo accents or shortens had no team, and their games were left out of the total.
    """
    mapping = PlayerIndex()
    for _, row in playerlist.iterrows():
        name = row.get("player_name")
        team = row.get("player_nba_team")
        if pd.notna(name) and pd.notna(team):
            mapping[str(name)] = str(team)
    return mapping


def build_player_info_map(
    playerlist: pd.DataFrame,
) -> dict[str, dict]:
    """
    Build a rich player-info lookup from PLAYERLIST.

    Returns:
        Dict mapping player_name -> {
            "nba_team": str,
            "positions": set[str],   (e.g. {"PG","SG"})
            "proj_fppg": float,
        }
    """
    info: dict[str, dict] = PlayerIndex()

    for _, row in playerlist.iterrows():
        name = row.get("player_name")
        team = row.get("player_nba_team")
        if pd.isna(name) or pd.isna(team):
            continue

        name = str(name)
        team = str(team)

        # Parse positions: "PG,SG" -> {"PG", "SG"}
        raw_pos = row.get("player_position(s)", "")
        if pd.isna(raw_pos) or not raw_pos:
            positions = set()
        else:
            positions = {p.strip() for p in str(raw_pos).split(",")}

        proj = row.get("projectedFPPG", 0.0)
        if pd.isna(proj):
            proj = 0.0

        info[name] = {
            "nba_team": team,
            "positions": positions,
            "proj_fppg": float(proj),
        }

    return info


def augment_player_info_from_lineups(
    player_info: dict[str, dict],
    rosters: dict[str, list[str]],
    lineups: Optional[pd.DataFrame],
) -> list[str]:
    """Fill in rostered players PLAYERLIST does not carry.

    PLAYERLIST is Yahoo's top ~175. A deep streamer can be rostered without
    being on it, and the lineup simulation used to skip him -- his games
    read as empty slots, which is exactly the number C5 puts in front of a
    manager. LINEUPS records every rostered player's NBA team and positions
    daily, so the most recent row is used. proj_fppg is 0.0: he sorts last
    and only starts where nobody projected better can.

    Returns the names filled in this way. Mutates player_info.
    """
    filled: list[str] = []
    if lineups is None or getattr(lineups, "empty", True):
        return filled
    needed = [p for players in rosters.values() for p in players
              if player_info.get(p) is None]
    if not needed:
        return filled
    cols = {"player_name", "nba_team", "positions", "date"}
    if not cols.issubset(lineups.columns):
        return filled
    recent = lineups.dropna(subset=["nba_team"]).sort_values("date")
    latest = PlayerIndex()
    for row in recent.itertuples(index=False):
        latest[str(row.player_name)] = (str(row.nba_team), row.positions)
    for name in needed:
        hit = latest.get(name)
        if hit is None:
            continue
        team, raw_pos = hit
        if team not in NBA_TEAMS:
            continue
        positions = set() if pd.isna(raw_pos) else {
            x.strip() for x in str(raw_pos).split(",") if x.strip()}
        player_info[name] = {"nba_team": team, "positions": positions,
                             "proj_fppg": 0.0}
        filled.append(name)
    return filled


def build_free_agent_pool(
    player_info: dict[str, dict],
    rosters: dict[str, list[str]],
    ledger_view: Optional[dict] = None,
) -> list[tuple[str, str, set[str], float]]:
    """(name, nba_team, positions, proj_fppg) for every PLAYERLIST player on
    no roster.

    Matched through PlayerIndex, not a normalised-name set: on 2026-10-05
    Yahoo started spelling rostered players "S. Gilgeous-Alexander", and a
    plain normalisation would list him as a free agent.

    ledger_view (5g s.1; move_ledger.hub_view): a player a live group-chat
    claim reserves is not a free agent (rule 10); one a live chat drop frees
    is (rule 11), as in data_loader.free_agents.
    """
    rostered = roster_index(rosters)
    reserved = freed = {}
    if ledger_view is not None:
        from .move_ledger import coming_pool
        reserved, freed = coming_pool(ledger_view)
    pool = []
    for name, info in player_info.items():
        if name in reserved:
            continue
        if name in rostered and name not in freed:
            continue
        pool.append((name, info["nba_team"], set(info["positions"]),
                     float(info.get("proj_fppg", 0.0))))
    return pool


# ============================================================================
# CORE: DAILY LINEUP SIMULATION
# ============================================================================

def fill_daily_lineup(
    available_players: list[tuple[str, set[str], float]],
) -> tuple[list[str], list[str]]:
    """(started, benched) -- see fill_daily_lineup_detail."""
    started, benched, _remaining = fill_daily_lineup_detail(available_players)
    return started, benched


def open_slot_list(remaining: dict[str, int]) -> list[str]:
    """Unfilled slots, one entry per open seat, in SLOT_DEFINITIONS order.

    {"C": 1, "Util": 2, ...} -> ["C", "Util", "Util"]
    """
    out: list[str] = []
    for slot_name, _eligible, _cap in SLOT_DEFINITIONS:
        out.extend([slot_name] * max(0, remaining.get(slot_name, 0)))
    return out


def fill_daily_lineup_detail(
    available_players: list[tuple[str, set[str], float]],
) -> tuple[list[str], list[str], dict[str, int]]:
    """Fill starting slots for one game day -- exactly (modules/lineup_fill).

    This was a greedy: players in projection order, each into his most
    restrictive free slot, never moving anyone already placed. That is not a
    maximum matching -- it benched a startable player on 26 of 627
    manager-days in 2025-26. The matroid greedy in lineup_fill gives both
    the most starters and the most projected points.

    Args:
        available_players: (player_name, positions_set, proj_fppg).

    Returns:
        (started, benched, remaining) -- two lists of player names in
        descending projection, and the open capacity in each slot.
    """
    started, benched, assignment = exact_fill(
        [(n, frozenset(p), proj) for n, p, proj in available_players])
    remaining = {name: 0 for name, _e, _c in SLOT_DEFINITIONS}
    for slot in open_seats(assignment):
        remaining[slot] += 1
    return started, benched, remaining


def _resolve_budgets(add_budget, managers):
    """(league_budget, {manager: adds remaining}, add data synced?).

    Accepts build_add_budget's block, a flat int, or None.

    Per-manager REMAINING is the number that matters, not the league rule.
    The newsletter is written on the Monday morning after a week closes,
    which is inside the previewed week's free-add window and before any game
    has tipped (build_add_budget's own docstring). A manager who has already
    spent two of his three adds in that window can recover far less than the
    rule allows, and quoting the rule would overstate it.

    None falls back to the league rule for everyone, which is what every
    caller outside report_builder wants.
    """
    if isinstance(add_budget, dict):
        league = add_budget.get("budget")
        per = add_budget.get("managers") or {}
        return (
            league,
            {m: (per.get(m) or {}).get("remaining", league) for m in managers},
            bool(add_budget.get("source_exists")),
        )
    if add_budget is None:
        add_budget = add_budget_for()
    return add_budget, {m: add_budget for m in managers}, None


def recoverable_under_budget(
    day_pools: list[tuple[list, int, set[str]]],
    free_agents: Optional[list[tuple[str, str, set[str], float]]],
    budget: Optional[int],
) -> tuple[Optional[int], list[str]]:
    """WITHDRAWN 2026-10-15, before it ever published. Do not wire this in.

    THE DEFECT. A roster is full. Adding a free agent therefore requires
    dropping someone, and the dropped player's starts are lost. This function
    adds the candidate's positions to each day's pool and never removes
    anybody, so it reports a GROSS gain where only a NET gain is reachable.
    Its own signature is the proof: it is handed day_pools, free_agents and
    budget, and never the roster, so it cannot subtract a drop even in
    principle.

    Measured: on a roster where each incumbent supplies one start and three
    free agents each play three otherwise-empty days, this returns 9 while the
    best legal net gain is 0. Against the real week-2 pool it returned 11 for
    Nick where an exhaustive legal optimisation found 5.

    It was published as "a floor, not a ceiling". That was wrong, and wrong by
    construction rather than by degree. The invariant test that guarded it
    checks recoverable <= open seats, which is the wrong constraint: the
    binding one is the drop, not the seat.

    The fix needs the roster threaded in and the objective changed to
    net-of-replacement. Until then nothing calls this.

    Extra starts available by adding at most `budget` free agents.

    Why this and not "fillable": fillable is max_starters(roster + EVERY free
    agent playing tonight) - started, i.e. the ceiling with unlimited adds.
    With a ~175-deep pool that ceiling is always just the day's empty seats,
    so fillable is 10*days - starts restated and carries no information of
    its own. The league caps adds at `budget` a week, so the reachable number
    is much smaller and is the one worth printing.

    The 2026-27 rule (Nick, 10-15): 3 adds a matchup week, no rollover. An add
    made in the pre-matchup window -- 12:01 AM on the first day until that
    day's first tip -- starts that night. One made after the first tip is held
    until the next matchup begins, so it cannot help the week it was made in.
    This function therefore models adds landing BEFORE the week starts, each
    one active on every day its NBA team plays.

    Greedy, deliberately: it takes the best single add, locks it in, and
    repeats. Any set it builds is feasible, so the result is a lower bound on
    the true optimum, never an overstatement. Returns (extra_starts, names);
    the names are for tests and are NOT published -- naming adds is C2/C3
    advice, which is gated.

    Returns (None, []) when the rule does not apply -- no add budget that
    season, or no free-agent pool -- so an unanswerable question renders as
    "?" rather than 0. A budget of 0 is different: the manager has spent
    every add he had, and 0 is the true answer.
    """
    # None means the rule does not apply (no add budget that season) and
    # renders "?". Zero means he has spent every add he had, and the honest
    # answer is 0 -- a "?" there would hide a real, reachable nothing.
    if budget is None or free_agents is None or not day_pools:
        return None, []
    if budget <= 0:
        return 0, []
    if not free_agents:
        return None, []

    cands: list[tuple[str, frozenset, tuple[int, ...]]] = []
    for name, team, pos, _proj in free_agents:
        days = tuple(i for i, (_sets, _st, teams) in enumerate(day_pools)
                     if team in teams)
        if days:
            cands.append((name, frozenset(pos), days))
    if not cands:
        return 0, []

    def extra_for(sel: list[tuple[str, frozenset, tuple[int, ...]]]) -> int:
        touched: set[int] = set()
        for _n, _p, days in sel:
            touched.update(days)
        tot = 0
        for i in touched:
            sets, started, _teams = day_pools[i]
            add = [p for _n, p, days in sel if i in days]
            tot += max_starters(list(sets) + add) - started
        return tot

    chosen: list[tuple[str, frozenset, tuple[int, ...]]] = []
    gained = 0
    for _ in range(int(budget)):
        best, best_gain = None, 0
        taken = {c[0] for c in chosen}
        for cand in cands:
            if cand[0] in taken:
                continue
            gain = extra_for(chosen + [cand]) - gained
            if gain > best_gain:
                best, best_gain = cand, gain
        if best is None:
            break
        chosen.append(best)
        gained += best_gain
    return gained, [c[0] for c in chosen]


def simulate_daily_lineups(
    manager: str,
    roster: list[str],
    player_info: dict[str, dict],
    daily_schedule: dict[date, set[str]],
    out_players: dict[str, Optional[date]],
    free_agents: Optional[list[tuple[str, str, set[str], float]]] = None,
    add_budget: Optional[int] = None,
    il_slot=(),
) -> dict:
    """
    Simulate optimal lineups for every game day in the period.

    il_slot: the names in this manager's IL slots for the week (roster_plan,
    the same mask the betting simulator applies). An IL slot is fixed for
    the week, both directions (LEAGUE_RULES 2026-27 IL rule 5): the occupant
    plays no game of it, healthy or not, so he counts 0 total, 0 healthy and
    0 started, and his days are filled from who is actually available.

    For each day:
      1. Find healthy rostered players whose NBA team plays that day.
      2. Sort by projected FPPG descending.
      3. Greedily fill the 10 starting slots.
      4. Track who starts and who rides the bench.

    Handles partial returns: a player in out_players whose value is a
    date (not None) is unavailable BEFORE that date and available on or
    after it.  A value of None means out for the entire period.

    Args:
        manager: Manager name (for labelling only).
        roster: List of player names on this manager's roster.
        player_info: Full player-info map from build_player_info_map().
        daily_schedule: From get_daily_nba_schedule() -- {date: set(teams)}.
        out_players: Dict mapping player name -> return date.
                     None value = out the entire period.
                     date value = unavailable before that date, available
                     on or after it.

    Returns:
        Dict with:
          - startable_games: int (games that made it into starting lineups)
          - bench_games: int (healthy games that did NOT fit into lineups)
          - healthy_games: int (startable + bench -- all non-injured games)
          - total_games: int (including injured players' games)
          - daily_detail: list of per-day dicts (day, available, started,
                          benched counts)
          - player_breakdown: list of per-player dicts
    """
    # Per-player accumulators
    player_total = {p: 0 for p in roster}
    player_healthy = {p: 0 for p in roster}
    player_started = {p: 0 for p in roster}
    player_benched = {p: 0 for p in roster}

    daily_detail: list[dict] = []
    # (roster position sets, starters, teams playing) per day, for
    # recoverable_under_budget -- a week-level question, not a daily one.
    week_pool: list[tuple[list, int, set[str]]] = []

    # A rostered player with no player_info used to be skipped silently --
    # every one of his games read as an empty slot. Name them instead.
    unmatched = [p for p in roster if player_info.get(p) is None]
    on_il = set(il_slot or ())

    for game_day in sorted(daily_schedule.keys()):
        teams_playing = daily_schedule[game_day]

        # Who on this roster has a game today?
        available: list[tuple[str, set[str], float]] = []
        injured_with_game = 0

        for player_name in roster:
            if player_name in on_il:
                continue                    # off the whole week: no game of it counts
            pi = player_info.get(player_name)
            if pi is None:
                continue
            if pi["nba_team"] not in teams_playing:
                continue

            # This player's team plays today
            player_total[player_name] += 1

            # Check injury / partial-return status
            if player_name in out_players:
                return_date = out_players[player_name]
                if return_date is None or game_day < return_date:
                    # Still out (no return date, or before return date)
                    injured_with_game += 1
                    continue
                # On or after return date -- player is available

            player_healthy[player_name] += 1
            available.append((
                player_name,
                pi["positions"],
                pi["proj_fppg"],
            ))

        # Sort by projection descending
        available.sort(key=lambda x: -x[2])

        # Fill lineup
        started, benched_list, remaining = fill_daily_lineup_detail(available)

        for p in started:
            player_started[p] += 1
        for p in benched_list:
            player_benched[p] += 1

        detail = {
            "date": game_day.isoformat(),
            "available_healthy": len(available),
            "started": len(started),
            "benched": len(benched_list),
            "injured_with_game": injured_with_game,
            "open_slots": open_slot_list(remaining),
            "benched_players": list(benched_list),
        }
        if free_agents is not None:
            # Exact: how many MORE could start if every healthy free agent
            # playing tonight were added, existing starters free to move.
            # (The current starters always extend to a maximum lineup of the
            # larger pool, so none of them is displaced to make the count.)
            playing = [frozenset(fa[2]) for fa in free_agents if fa[1] in teams_playing]
            detail["free_agents_playing"] = len(playing)
            detail["fillable"] = max_starters(
                [frozenset(a[1]) for a in available] + playing) - len(started)
        daily_detail.append(detail)
        week_pool.append(([frozenset(a[1]) for a in available],
                          len(started), set(teams_playing)))

    # recoverable_under_budget is NOT called here any more, and its result is
    # not published. See the WITHDRAWN note on that function: it counts the
    # starts an add would bring without subtracting the starts of the player
    # the add displaces, so on a full roster it overstates the reachable gain
    # and can exceed the legal maximum. week_pool is still assembled because
    # the corrected version needs exactly this per-day material.

    # Totals
    total_games = sum(player_total.values())
    healthy_games = sum(player_healthy.values())
    startable_games = sum(player_started.values())
    bench_games = sum(player_benched.values())

    # Player breakdown (sorted by started games desc, then projection)
    player_breakdown = []
    for p in roster:
        pi = player_info.get(p, {})
        # Determine injury status string
        if p in on_il:
            inj_status = "IL slot (out all week)"
        elif p in out_players:
            ret = out_players[p]
            if ret is None:
                inj_status = "out"
            else:
                inj_status = f"returns {ret.isoformat()}"
        else:
            inj_status = "healthy"
        player_breakdown.append({
            "player": p,
            "nba_team": pi.get("nba_team", "???"),
            "positions": ",".join(sorted(pi.get("positions", set()))),
            "proj_fppg": pi.get("proj_fppg", 0.0),
            "total_games": player_total.get(p, 0),
            "healthy_games": player_healthy.get(p, 0),
            "started_games": player_started.get(p, 0),
            "benched_games": player_benched.get(p, 0),
            "is_injured": p in out_players or p in on_il,
            "in_il_slot": p in on_il,
            "injury_status": inj_status,
        })
    player_breakdown.sort(
        key=lambda x: (-x["started_games"], -x["proj_fppg"])
    )

    return {
        "total_games": total_games,
        "healthy_games": healthy_games,
        "startable_games": startable_games,
        "bench_games": bench_games,
        "player_breakdown": player_breakdown,
        "daily_detail": daily_detail,
        "unmatched_players": unmatched,
    }


# ============================================================================
# LEGACY-COMPATIBLE WRAPPER
# ============================================================================

def count_manager_games(
    manager: str,
    rosters: dict[str, list[str]],
    player_team_map: dict[str, str],
    nba_team_games: dict[str, int],
    injury_overrides: Optional[dict] = None,
    week: Optional[int] = None,
) -> dict:
    """
    Legacy API -- counts total and healthy games without lineup simulation.

    Still used by _build_for_week_range (ROS) where daily simulation is
    too expensive and injuries change anyway.  Returns the same shape as
    before so existing callers don't break.
    """
    players = rosters.get(manager, [])
    player_breakdown = []
    total_games = 0
    healthy_games = 0

    out_players = set()
    if injury_overrides and week is not None:
        for player_entry in injury_overrides.get("players", []):
            if week in player_entry.get("out_weeks", []):
                out_players.add(player_entry["player_name"])

    for player_name in players:
        nba_team = player_team_map.get(player_name)
        if nba_team is None:
            player_breakdown.append({
                "player": player_name,
                "nba_team": "???",
                "games": 0,
                "is_injured": player_name in out_players,
            })
            continue

        games = nba_team_games.get(nba_team, 0)
        is_injured = player_name in out_players

        player_breakdown.append({
            "player": player_name,
            "nba_team": nba_team,
            "games": games,
            "is_injured": is_injured,
        })

        total_games += games
        if not is_injured:
            healthy_games += games

    player_breakdown.sort(key=lambda x: -x["games"])

    return {
        "total_games": total_games,
        "healthy_games": healthy_games,
        "player_breakdown": player_breakdown,
    }


# ============================================================================
# RANKING HELPER
# ============================================================================

def add_rankings(
    manager_data: dict[str, dict],
    key: str,
    rank_key: str,
) -> None:
    """
    Add a ranking field to each manager's data dict, ranked by a given key.
    Rank 1 = most games (best schedule strength).  Mutates in place.
    """
    sorted_managers = sorted(
        manager_data.keys(),
        key=lambda m: -manager_data[m].get(key, 0),
    )
    for rank, manager in enumerate(sorted_managers, start=1):
        manager_data[manager][rank_key] = rank


# ============================================================================
# MAIN BUILDER (called by report_builder.py)
# ============================================================================

def upcoming_il_mask(data: FantasyData, week_num: int, injury_statuses: dict = None) -> dict:
    """{manager: names in an IL slot in week_num}, from roster_plan -- the
    same plan, the same call, the betting lines price that week from
    (simulator_betting: week_rosters(for_run(...))). For the locked week (the
    IL file's) it is exactly data/IL_SLOTS.json; a week before the plan
    starts has no mask. A missing or stale IL file RAISES, as it does for
    the lines."""
    from .projections import load_all_team_projections
    from .roster_plan import for_run, week_rosters
    teams = load_all_team_projections(data)
    _, mask = week_rosters(for_run(data, teams, injury_statuses), teams, week_num)
    return {m: set(v) for m, v in (mask or {}).items()}


def build_schedule_strength(
    data: FantasyData,
    week: int,
    add_budget: Optional[int] = None,
    il_mask: Optional[dict] = None,
    injury_statuses: Optional[dict] = None,
) -> dict:
    """
    Build the complete schedule strength analysis for the upcoming week
    and the rest of the season.

    For the upcoming week: uses daily lineup simulation to compute
    "startable_games" (games that fit into optimal starting lineups).
    This is the number that matters for matchup context.

    For rest-of-season: uses simple game counts (no lineup sim) because
    injuries change week to week and the per-day simulation would be
    misleadingly precise over 6+ weeks.

    Args:
        data: FantasyData container
        week: The CURRENT week number (just completed).  Schedule
              strength is computed for week+1 (upcoming) and for
              weeks week+1 through total_weeks (rest of season).

    Returns:
        Dict with structure:
        {
            "upcoming_week": {
                "week": 16,
                "start_date": "...", "end_date": "...",
                "managers": {
                    "Nick": {
                        "total_games": 59,
                        "healthy_games": 56,
                        "startable_games": 42,
                        "bench_games": 14,
                        "daily_detail": [...],
                        "player_breakdown": [...],
                        "startable_rank": 1,
                        ...
                    }, ...
                }
            },
            "rest_of_season": { ... },
            "nba_team_games_this_week": { ... },
        }
    """
    rosters = data.get_current_rosters()
    player_info = build_player_info_map(data.playerlist)
    from_lineups = augment_player_info_from_lineups(
        player_info, rosters, getattr(data, "lineups", None))
    player_team_map = build_player_team_map(data.playerlist)
    free_agents = build_free_agent_pool(player_info, rosters, getattr(data, "ledger_view", None))
    schedule_weeks = data.schedule.get("weeks", [])
    # From config, not SCHEDULE.json (stale all preseason) and not the old
    # literal 21, which was never the total -- it was the regular season.
    total_weeks = TOTAL_WEEKS

    upcoming_week_num = week + 1

    # IL slots for the upcoming week. The grid used to ignore them, so on
    # 10-26 Garrett's Flagg and Knueppel and Hayden's Kawhi -- all three in
    # IL slots for week 2 -- were counted as healthy starters (Garrett 50
    # Starts, Hayden 47) while the betting lines had them out. Same source as
    # the lines now. Only the upcoming week is lineup-simulated; it is the
    # locked week whenever the roster sync has run for it (the IL file's
    # week). For a later week the mask is roster_plan's IL for that week, but
    # its stand-in pickups are not modelled here: the grid stays the real
    # ROSTERS.json lists. The rest-of-season counts below are raw team games
    # and apply no injury or IL filter, as before.
    if il_mask is None:
        il_mask = upcoming_il_mask(data, upcoming_week_num, injury_statuses)

    # --- Upcoming week (with daily lineup simulation) ---
    upcoming_result = _build_for_week_with_lineups(
        upcoming_week_num,
        schedule_weeks,
        data.nba_schedule,
        rosters,
        player_info,
        data.injury_overrides,
        free_agents=free_agents,
        # build_add_budget's block when report_builder passes it, so adds
        # already spent in the previewed week's pre-tip window are subtracted.
        # None falls back to the league rule, which is None before 2026-27.
        add_budget=add_budget,
        il_mask=il_mask,
    )
    if "managers" in upcoming_result:
        upcoming_result["player_info_from_lineups"] = from_lineups

    # --- Rest of season (simple counts, no lineup sim) ---
    ros_result = _build_for_week_range(
        start_week=upcoming_week_num,
        end_week=total_weeks,
        schedule_weeks=schedule_weeks,
        nba_schedule=data.nba_schedule,
        rosters=rosters,
        player_team_map=player_team_map,
        injury_overrides=data.injury_overrides,
    )

    return {
        "upcoming_week": upcoming_result,
        "rest_of_season": ros_result,
        "nba_team_games_this_week": upcoming_result.get(
            "nba_team_games", {}
        ),
    }


# ============================================================================
# INTERNAL HELPERS
# ============================================================================

def _get_week_dates(
    week_num: int,
    schedule_weeks: list[dict],
) -> Optional[tuple[date, date]]:
    """Look up start/end dates for a fantasy week number."""
    for w in schedule_weeks:
        if w["week"] == week_num:
            start = datetime.strptime(w["start_date"], "%Y-%m-%d").date()
            end = datetime.strptime(w["end_date"], "%Y-%m-%d").date()
            return (start, end)
    return None


def _build_for_week_with_lineups(
    week_num: int,
    schedule_weeks: list[dict],
    nba_schedule: dict,
    rosters: dict[str, list[str]],
    player_info: dict[str, dict],
    injury_overrides: dict,
    free_agents: Optional[list[tuple[str, str, set[str], float]]] = None,
    add_budget: Optional[int] = None,
    il_mask: Optional[dict] = None,
) -> dict:
    """
    Build schedule strength for a single fantasy week using daily
    lineup simulation. il_mask: {manager: names in an IL slot this week}.

    This is the new, lineup-aware version that replaces the naive
    _build_for_week for the upcoming week.
    """
    dates = _get_week_dates(week_num, schedule_weeks)
    if dates is None:
        return {
            "week": week_num,
            "error": f"Week {week_num} not found in schedule",
        }

    start_date, end_date = dates

    # Get daily schedule (which teams play each day)
    daily_schedule = get_daily_nba_schedule(
        nba_schedule, start_date, end_date,
    )

    # Also get aggregate team game counts (for the summary dict)
    nba_team_games = count_nba_team_games(
        nba_schedule, start_date, end_date,
    )

    # Build injured-player dict for this week.
    # Keys are player names; values are return dates (or None if out
    # for the entire week).  Players with return_week == this week
    # and a return_date are partially available.
    out_players: dict[str, Optional[date]] = {}
    if injury_overrides:
        for entry in injury_overrides.get("players", []):
            player_name = entry.get("player_name", "")

            # Hard out for this week
            if week_num in entry.get("out_weeks", []):
                out_players[player_name] = None
                continue

            # Partial return: player was out in previous weeks and
            # return_week == this week.  They are unavailable before
            # return_date and available on or after it.
            ret_week = entry.get("return_week")
            if ret_week == week_num:
                # A malformed date RAISES, naming him: it used to be
                # caught here and treated as "fully available".
                ret_date = parse_return_date(entry.get("return_date"), player_name)
                if ret_date is not None:
                    out_players[player_name] = ret_date

    # An injured free agent cannot fill a hole either.
    if free_agents is not None:
        out_index = PlayerIndex(out_players)
        free_agents = [fa for fa in free_agents
                       if fa[0] not in out_index or out_index.get(fa[0]) is not None]

    # Simulate each manager's lineups
    league_budget, remaining_by_mgr, adds_synced = _resolve_budgets(
        add_budget, MANAGERS)

    managers_data: dict[str, dict] = {}
    for manager in MANAGERS:
        roster = rosters.get(manager, [])
        result = simulate_daily_lineups(
            manager=manager,
            roster=roster,
            player_info=player_info,
            daily_schedule=daily_schedule,
            out_players=out_players,
            free_agents=free_agents,
            add_budget=remaining_by_mgr.get(manager),
            il_slot=(il_mask or {}).get(manager) or (),
        )
        result["adds_remaining"] = remaining_by_mgr.get(manager)
        managers_data[manager] = result

    # Add rankings
    add_rankings(managers_data, "startable_games", "startable_rank")
    add_rankings(managers_data, "healthy_games", "healthy_rank")
    add_rankings(managers_data, "total_games", "total_rank")

    return {
        "week": week_num,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "managers": managers_data,
        "nba_team_games": nba_team_games,
        "nba_games_by_day": {
            d.isoformat(): len(teams) // 2
            for d, teams in sorted(daily_schedule.items())
        },
        "free_agent_pool_size": None if free_agents is None else len(free_agents),
        "weekly_add_budget": league_budget,
        "add_data_synced": adds_synced,
        "il_slots": {m: sorted(v) for m, v in sorted((il_mask or {}).items()) if v},
    }


def _build_for_week_range(
    start_week: int,
    end_week: int,
    schedule_weeks: list[dict],
    nba_schedule: dict,
    rosters: dict[str, list[str]],
    player_team_map: dict[str, str],
    injury_overrides: dict,
) -> dict:
    """
    Build schedule strength across multiple fantasy weeks (rest of season).

    Uses the simpler count_manager_games (no daily lineup sim) because
    over multiple weeks injuries change and daily precision is misleading.
    """
    start_dates = _get_week_dates(start_week, schedule_weeks)
    end_dates = _get_week_dates(end_week, schedule_weeks)

    if start_dates is None or end_dates is None:
        return {
            "error": f"Could not find weeks {start_week}-{end_week}"
        }

    overall_start = start_dates[0]
    overall_end = end_dates[1]
    weeks_remaining = end_week - start_week + 1

    nba_team_games = count_nba_team_games(
        nba_schedule, overall_start, overall_end,
    )

    # No injury filtering for ROS -- injuries change weekly
    managers_data = {}
    for manager in MANAGERS:
        managers_data[manager] = count_manager_games(
            manager, rosters, player_team_map, nba_team_games,
            injury_overrides=None,
            week=None,
        )

    add_rankings(managers_data, "total_games", "total_rank")

    # Strip player_breakdown from ROS to keep JSON size reasonable
    for manager in managers_data:
        del managers_data[manager]["player_breakdown"]

    return {
        "weeks_remaining": weeks_remaining,
        "start_date": overall_start.isoformat(),
        "end_date": overall_end.isoformat(),
        "managers": managers_data,
    }
