"""
projections.py

Handles player projections, variance modeling, and availability calculations.
Used by both betting line and title odds simulations.
"""

from dataclasses import dataclass
from typing import Optional
from datetime import date
import math

import pandas as pd
import numpy as np

from .data_loader import FantasyData, MANAGERS, PlayerIndex, normalize_player_name
from .absence import parse_out_from


# =============================================================================
# CONFIGURATION
# =============================================================================

# Yahoo injury tags (Q / D / O, and OFS) are turned into missed games by
# modules/absence.py, the one absence model (A2). The per-calendar-day decay
# curve and the flat per-tag rates that used to live here are gone -- do not
# reintroduce them.
#
# NOTE: INJURY_OVERRIDES out_weeks is the source of truth for who's actually OUT.
# Yahoo's INJ tag just means they have an injury designation, not that they're missing games.

# Default standard deviation for weekly scoring (used weeks 1-4)
DEFAULT_WEEKLY_STD_DEV = 150.0

# Default player game variance (as fraction of projection).
# Calibrated to observed game-to-game CV measured in keepability_v2.py:
# CV ranges roughly 24-42% across players, with a league median ~33%.
# We use 0.35 -- slightly above the median to account for projection
# uncertainty layered on top of intrinsic game-to-game variance.
# (Was 0.80 prior to June 2026 sampling-engine recalibration; that value
# roughly doubled real variance, inflated upset probabilities, and combined
# with zero-truncation to add a ~4% positive bias to expected scores.)
DEFAULT_PLAYER_VARIANCE = 0.35

# How season-to-date FPPG and the projection are blended: ONE curve,
# k / (k + k0), k0 from league_config projection_shrinkage.k0_games -- see
# PlayerProjection.effective_fppg for the measurements behind it.


def projection_error_sd(actual_games) -> float:
    """tau(k): the sd of a player's TRUE level around effective_fppg, as a
    fraction of that level, after k = actual_games appearances (the same k
    effective_fppg shrinks on).

        tau(0) = DEFAULT_PLAYER_VARIANCE / sqrt(k0) * projection_error.scale
        tau(k) = tau(0) * sqrt(k0 / (k + k0))

    Derived from the shrinkage curve, not chosen: in the normal model behind
    k/(k+k0), k0 = sigma_game^2 / tau^2, so the persistent error and the
    curve are ONE model and cannot drift apart -- change k0 and the width
    follows. 7.8% at k=0 with the engine's constants (0.35, k0 = 20) at scale
    1.0; 5.5% at 20 games, 3.9% at 60. The routes measured so far: CV 0.35 /
    k0 24.5 (against Yahoo) 7.1%; CV 0.337 (measured) / k0 20, 7.5%; the 10-21
    illustration, 7% (HANDOFF_PERSISTENT_ERROR_2026-10-28).

    T1 (Nick, 11-26): the scale is 1.5, so 11.7% at k=0, 8.3% at 20 games and
    5.9% at 60. Measured: against eight past seasons and Yahoo's real
    2025-11-10 projection, each player's error is about 1.3-1.4 times wider in
    sd than this tau, and the roster-level persistent error about 2.5% against
    the 1.6% scale 1.0 gave; no correlated team component was found, so there
    is no team factor (claude/T1_PHASE1_2026-11-26.md). Still one curve: k0
    stays 20, though a tau 1.5 times wider implies k0 near 9 (for the audit).

    Same tau for everyone, rookies included -- a rookie's error is surely
    wider; deferred. Raises if projection_error.scale is missing."""
    from .data_loader import league_rule
    scale = float(league_rule("projection_error", "scale"))
    if scale < 0:
        raise ValueError(f"projection_error.scale must be >= 0, not {scale}")
    k0 = shrinkage_k0()
    k = float(actual_games or 0)
    return DEFAULT_PLAYER_VARIANCE / math.sqrt(k0) * scale * math.sqrt(k0 / (k + k0))


def shrinkage_k0() -> float:
    """league_config projection_shrinkage.k0_games, in games; with
    all_nba_games "on" (B6), all_nba_k0_games, the weight refitted on every NBA
    game. Raises if the key is missing (data_loader.UnspecifiedRule) -- no
    default in code."""
    from .data_loader import league_rule
    key = "all_nba_k0_games" if all_nba_games() else "k0_games"
    k0 = float(league_rule("projection_shrinkage", key))
    if not k0 > 0:
        raise ValueError(f"projection_shrinkage.{key} must be > 0, not {k0}")
    return k0


def all_nba_games(cfg: dict = None) -> bool:
    """B6 (Nick, 12-23): projection_shrinkage.all_nba_games -- "on": a player's
    season so far is every NBA game he played (nba_actual_stats), on a league
    roster or not; "off": the games he started in a league lineup
    (compute_actual_stats). Anything else, or no key, RAISES."""
    if cfg is None:
        from .data_loader import league_rule
        v = league_rule("projection_shrinkage", "all_nba_games")
    else:
        v = (cfg.get("projection_shrinkage") or {}).get("all_nba_games")
    if v not in ("on", "off"):
        raise ValueError(f'projection_shrinkage.all_nba_games must be "on" or "off", not {v!r}')
    return v == "on"

# Path to editable rosters file
from pathlib import Path
DEFAULT_ROSTERS_FILE = Path(__file__).resolve().parent.parent / "config" / "ROSTERS.json"
# Backwards-compat alias (other modules may import ROSTERS_FILE)
ROSTERS_FILE = DEFAULT_ROSTERS_FILE


# =============================================================================
# ROSTER LOADING
# =============================================================================

def _resolve_rosters_file(rosters_file: Path | str | None) -> Path:
    """Return an absolute Path for the rosters config file."""
    if rosters_file is None:
        return ROSTERS_FILE
    return Path(rosters_file)


def _validate_rosters_payload(payload: object) -> dict[str, list[str]]:
    """
    Validate the shape of ROSTERS.json.

    Expected:
      { "rosters": { "<manager>": ["Player A", "Player B", ...], ... }, ... }

    Returns the validated "rosters" dict.
    Raises ValueError on any schema issues.
    """
    if not isinstance(payload, dict):
        raise ValueError("ROSTERS.json must contain a JSON object at the top level.")

    rosters = payload.get("rosters")
    if not isinstance(rosters, dict):
        raise ValueError('ROSTERS.json must contain a top-level key "rosters" as an object/dict.')

    validated: dict[str, list[str]] = {}
    for mgr, players in rosters.items():
        if not isinstance(mgr, str) or not mgr.strip():
            raise ValueError("ROSTERS.json roster keys must be non-empty strings (manager names).")
        if not isinstance(players, list) or not all(isinstance(p, str) and p.strip() for p in players):
            raise ValueError(f'ROSTERS.json rosters["{mgr}"] must be a list of non-empty strings (player names).')
        validated[mgr] = players

    return validated


def load_rosters_from_config(
    rosters_file: Path | str | None = None,
    *,
    strict: bool = True,
) -> dict[str, list[str]] | None:
    """
    Load rosters from config/ROSTERS.json if it exists.

    Returns:
        Dict mapping manager -> list of player names, or None if file doesn't exist.

    Notes:
        - If the file exists but is invalid JSON or fails schema validation, this
          will raise a ValueError by default (strict=True). This is intentional:
          silently ignoring a corrupted roster file leads to quietly-wrong sims.
        - For legacy behavior (return None on errors), call with strict=False.
    """
    import json

    path = _resolve_rosters_file(rosters_file)

    if not path.exists():
        return None

    try:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        return _validate_rosters_payload(payload)
    except Exception as e:
        if not strict:
            return None
        raise ValueError(f"Invalid rosters config at {path}: {e}") from e


def generate_rosters_file(
    data: FantasyData,
    rosters_file: Path | str | None = None,
) -> None:
    """
    Generate/regenerate config/ROSTERS.json from LINEUPS.

    Call this to create a fresh ROSTERS.json based on the most recent
    week's lineups, which you can then manually edit.

    Args:
        data: FantasyData container
        rosters_file: Optional override path for where to write the file.
    """
    import json

    path = _resolve_rosters_file(rosters_file)
    path.parent.mkdir(parents=True, exist_ok=True)

    # Get most recent week's lineups
    max_week = int(data.lineups["week"].max())
    recent = data.lineups[data.lineups["week"] == max_week]

    rosters: dict[str, list[str]] = {}
    for manager in MANAGERS:
        players = recent[recent["manager"] == manager]["player_name"].unique().tolist()
        rosters[manager] = sorted(players)

    output = {
        "_comment": (
            "Edit this file to reflect current rosters before running simulations. "
            f"Auto-generated from LINEUPS week {max_week}"
        ),
        "_generated_from_week": max_week,
        "rosters": rosters,
    }

    with open(path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"Generated {path}")
    for mgr, players in rosters.items():
        print(f"  {mgr}: {len(players)} players")


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class PlayerProjection:
    """Projection data for a single player."""
    player_name: str
    nba_team: str
    positions: list[str]
    projected_fppg: float
    projected_gp: float = 0.0
    projected_total_fp: float = 0.0

    # Variance modeling
    std_dev: float = 0.0  # Standard deviation for sampling

    # Current status
    injury_status: str = "HEALTHY"
    out_weeks: list[int] = None  # From injury overrides

    # Partial return fields (from INJURY_OVERRIDES)
    return_week: int = None  # Week player is returning
    return_games: int = None  # Expected games in return week
    total_week_games: int = None  # Total team games in return week
    return_date: str = None  # Specific date player returns (YYYY-MM-DD)
    out_from: Optional[date] = None  # Out on and after this date, within its week (A2)

    # Actual season performance (populated from PLAYERLOG)
    actual_fppg: float = None  # Actual FPPG from this season
    actual_games: int = 0  # Games played this season
    actual_std: float = None  # Actual standard deviation

    # A replacement-level stand-in from the roster plan (roster_plan.standin):
    # his projected_gp IS his durability prior, never looked up by name.
    standin: bool = False

    # IS1: {game date: factor} while he is on a minutes limit (modules/minutes_limits.factors); None with no limit, and
    # always with minutes_limits.apply "off". game_fp_params is its one reader.
    minutes_factors: Optional[dict] = None

    # RR1: his return ramp (modules/return_ramp.Ramp) while one is live, else None -- and always None with
    # return_ramp.apply "off". Its game factors are merged into minutes_factors (a stated limit wins on its dates);
    # its b2b chances are read by simulator_betting.tag_blocks; its note by the card and the GM's pricing.
    ramp: Optional[object] = None

    def __post_init__(self):
        if self.out_weeks is None:
            self.out_weeks = []
        if self.std_dev == 0.0:
            self.std_dev = self.projected_fppg * DEFAULT_PLAYER_VARIANCE

    @property
    def return_availability(self) -> float:
        """Get availability percentage for return week (0.0 to 1.0)."""
        if self.return_week and self.return_games and self.total_week_games:
            return self.return_games / self.total_week_games
        return 1.0  # Fully available if no return info

    @property
    def effective_fppg(self) -> float:
        """The FPPG every simulated game is drawn around: the projection,
        shrunk toward season-to-date actuals by ONE curve,

            weight on actuals = k / (k + k0),   k = actual_games,
            k0 = league_config projection_shrinkage.k0_games (20).

        No threshold and no branch: the projection keeps weight at every k,
        however large (at 40 games, 1/3; at 100, 1/6).

        WHAT IT REPLACED (2026-10-28, HANDOFF_SHRINKAGE_CURVE): a linear ramp
        to MIN_GAMES_FOR_ACTUAL = 10 games, then pure actuals -- the
        projection discarded entirely. 10 was chosen, not measured. The
        measured optimum weight at ten games is about 0.42, not 1.00, and ten
        games was the engine's single worst cutoff (26% above the achievable
        error there). Scrapping actuals instead (weight 0, proposed 10-23 and
        withdrawn) is worse still: pooled over k = 1..30, RMSE 4.81 against
        the cliff's 4.66, 29% worse at thirty games
        (REVIEW_PROJECTION_VS_ACTUALS_RESULT_2026-10-23).

        THE MEASUREMENTS BEHIND k0, each against a different prior:
          league mean                 k0 =  4.7   (weight 0.68 at k=10; 589 player-seasons)
          prior-season FPPG           k0 = 13     (weight 0.42 at k=10; 401 player-seasons)
          the real Yahoo projection   k0 = 24.5   (weight 0.31 at k=10; 21 players)
        The better the prior, the more the actuals are shrunk, as it must be.
        k/(k+13) is oracle-identical at every cutoff on the nine-season
        backtest and k/(k+20) within 0.03 RMSE of it everywhere. 20 is the
        safer end: the nine-season work stands prior-season FPPG in for a
        projection -- a worse prior than Yahoo's -- which biases every weight
        it reports upward, and the one test against Yahoo implies 24.5.
        Revisit with this season's settled data, starting from these numbers.
        """
        if self.actual_fppg is None or not self.actual_games:
            return self.projected_fppg
        k = float(self.actual_games)
        weight = k / (k + shrinkage_k0())
        return weight * self.actual_fppg + (1 - weight) * self.projected_fppg

    @property
    def effective_std(self) -> float:
        """The per-game spread every simulated game uses: std_dev (the
        projection times DEFAULT_PLAYER_VARIANCE), at every k.

        It no longer switches to the player's measured spread (actual_std):
        split-half reliability of a player's own variance is 0.17 (measured
        2026-10-28), so a ten-game estimate is about 86% noise. actual_std is
        still computed and kept for the reports that print it."""
        return self.std_dev


@dataclass
class TeamProjections:
    """Projections for an entire team/manager."""
    manager: str
    players: dict[str, PlayerProjection]  # player_name -> projection

    # Team-level variance (from historical weekly scores)
    weekly_std_dev: float = DEFAULT_WEEKLY_STD_DEV
    weekly_scores: list[float] = None  # Historical weekly scores

    def __post_init__(self):
        if self.weekly_scores is None:
            self.weekly_scores = []

    def get_player(self, name: str) -> Optional[PlayerProjection]:
        """Get projection for a player by name."""
        return self.players.get(name)

    @property
    def total_projected_fppg(self) -> float:
        """Sum of all player projected FPPG."""
        return sum(p.projected_fppg for p in self.players.values())


# =============================================================================
# ACTUAL PERFORMANCE LOADING
# =============================================================================

def appearances(playerlog: pd.DataFrame) -> pd.DataFrame:
    """The started rows on which the player actually PLAYED.

    `started` means a lineup slot was occupied, not that he played: a player
    in the lineup whose NBA team played and who sat scores 0.0 on that row.
    `is_injured` is defined as exactly that row -- had a game, scored 0.0
    (scripts/rollup_season_to_history.py) -- so excluding it leaves the games
    he appeared in. The historical log also carries off-day rows (had_game
    False, also 0.0); the live log has no had_game column because it only
    ever holds game days. Both are excluded here, so either log is safe.

    Missing is_injured raises rather than counting every slot: that silent
    default is the bug this exists to prevent (HANDOFF_DNP_FIX_2026-10-23).
    """
    if playerlog.empty:
        return playerlog        # no rows: nothing to misclassify, nothing to refuse
    if "is_injured" not in playerlog.columns:
        raise ValueError("PLAYERLOG has no is_injured column, so a missed game cannot "
                         "be told from an appearance; refusing to average lineup slots")
    mask = (playerlog["started"] == True) & (playerlog["is_injured"] == False)
    if "had_game" in playerlog.columns:
        mask &= playerlog["had_game"] == True
    return playerlog[mask]


def compute_actual_stats(data: FantasyData) -> dict[str, dict]:
    """
    Compute actual season stats from PLAYERLOG: per game he PLAYED.

    Counts appearances, not lineup slots (appearances()). The engine prices
    whether he plays as its own term -- tags, INJURY_OVERRIDES, the baseline
    hazard -- so the scoring side must be E[fp | he plays]. Averaging the
    slots he sat in as zeros charged every absence twice: 8.7% off
    actual_fppg and +19% on actual_std across nine seasons, and Jokic read
    0.00 after one missed game (REVIEW_PROJECTION_VS_ACTUALS_RESULT_2026-10-23).
    'games' is his appearance count, so a player with misses and no
    appearances has none and effective_fppg falls back to his projection.

    Returns dict mapping player_name -> {
        'actual_fppg': float,
        'games': int,
        'std': float,
        'total_fp': float,
    }
    """
    started = appearances(data.playerlog).copy()

    if started.empty:
        return {}

    # Group by player
    stats = started.groupby('player_name')['fantasy_points'].agg(['mean', 'count', 'std', 'sum'])
    stats.columns = ['actual_fppg', 'games', 'std', 'total_fp']

    # Convert to dict
    result = {}
    for player_name, row in stats.iterrows():
        result[player_name] = {
            'actual_fppg': row['actual_fppg'],
            'games': int(row['games']),
            'std': row['std'] if pd.notna(row['std']) else 0.0,
            'total_fp': row['total_fp'],
        }

    return result


def nba_actual_stats(data: FantasyData, league: PlayerIndex) -> PlayerIndex:
    """B6: compute_actual_stats' shape from every NBA game a player played this
    season (data/player_actuals.json), through the last day the league log holds
    -- never past it, so a rebuild of an earlier day reads no later game. A
    player whose daily lines are missing or don't cover every one of those days
    keeps his league games (`league`, compute_actual_stats'), never a partial
    average. No player_actuals file RAISES."""
    from datetime import date as _date
    from . import player_actuals as pa
    blob = pa.load(getattr(data, "base_path", "."))
    if data.playerlog.empty:
        return league                   # nothing banked: every player is his projection
    last = _date.fromisoformat(str(pd.to_datetime(data.playerlog["date"]).max())[:10])
    want = [d.isoformat() for d in pa.days_between(_date.fromisoformat(blob["first_day"]), last)]
    out = PlayerIndex(dict(league))
    for rec in blob["players"].values():
        days = rec["days"]
        if any(d not in days for d in want):
            continue
        pts = [float(days[d][0]) for d in want if int(days[d][1]) >= 1]
        name = out.canonical(rec["name"]) or rec["name"]
        if not pts:
            out.pop(name, None)
            continue
        s = pd.Series(pts)
        out[name] = {"actual_fppg": float(s.mean()), "games": len(pts),
                     "std": float(s.std()) if len(pts) > 1 else 0.0, "total_fp": float(s.sum())}
    return out


def populate_actual_stats(
    player_projections: dict[str, PlayerProjection],
    data: FantasyData,
) -> None:
    """
    Populate actual season stats into PlayerProjection objects.

    Modifies projections in place.
    """
    # names through PlayerIndex (bug hunt B1, 12-23): the log writes "Luka Doncic" and Yahoo's list "Luka Don\u010di\u0107",
    # so an exact match priced five players all season as if they had played no game
    actual_stats = PlayerIndex(compute_actual_stats(data))
    if all_nba_games():                 # B6: every NBA game, not only his league starts
        actual_stats = nba_actual_stats(data, actual_stats)

    for name, proj in player_projections.items():
        stats = actual_stats.get(name)
        if stats is not None:
            proj.actual_fppg = stats['actual_fppg']
            proj.actual_games = stats['games']
            proj.actual_std = stats['std']


# =============================================================================
# PROJECTION LOADING
# =============================================================================

def _minutes_factors(data: FantasyData):
    """IS1: {player: {date: factor}} of the minutes limits on file, a PlayerIndex; None when there is nothing to scale
    (no limit, or minutes_limits.apply "off"), so every projection is then exactly what it was."""
    from . import minutes_limits as ml
    over = getattr(data, "injury_overrides", None) or {}
    if not over.get("minutes") or ml.config()["apply"] != "on":
        return None
    from .simulator_betting import team_season_dates
    return PlayerIndex(ml.factors(over, team_season_dates(data))) or None


def _ramps(data: FantasyData):
    """RR1: {player: return_ramp.Ramp}, a PlayerIndex; None when nothing is ramped (none live, or return_ramp.apply
    "off": then nothing is read, and every projection is exactly what it was)."""
    from . import return_ramp as rr
    c = rr.config()
    if c["apply"] != "on":
        return None
    from . import player_actuals as pa
    from .simulator_betting import team_season_dates
    team_of = dict(zip(data.playerlist["player_name"].astype(str), data.playerlist["player_nba_team"].astype(str)))
    over = getattr(data, "injury_overrides", None) or {}
    played = rr.played_days(pa.load(getattr(data, "base_path", "."), required=False))
    return PlayerIndex(rr.plans(over.get("players") or [], played, team_of, team_season_dates(data), c)) or None


def load_player_projections(data: FantasyData) -> dict[str, PlayerProjection]:
    """
    Load projections for all players from PLAYERLIST.

    Returns dict mapping player_name -> PlayerProjection
    """
    projections = {}
    limits = _minutes_factors(data)
    ramps = _ramps(data)

    for _, row in data.playerlist.iterrows():
        name = row["player_name"]

        # Get positions
        positions_str = row.get("player_position(s)", "")
        if pd.isna(positions_str):
            positions = []
        else:
            positions = [p.strip() for p in str(positions_str).split(",")]

        # Get injury override weeks if any
        out_weeks = data.get_player_injury_weeks(name)

        # Get return info if any
        return_info = data.get_player_return_info(name) or {}

        factors = limits.get(name) if limits else None
        ramp = ramps.get(name) if ramps else None
        if ramp is not None and ramp.factors:
            factors = {**ramp.factors, **(factors or {})}     # RR1: a stated minutes limit wins on its games
        proj = PlayerProjection(
            player_name=name,
            nba_team=str(row.get("player_nba_team", "")),
            positions=positions,
            projected_fppg=float(row.get("projectedFPPG", 0)),
            projected_gp=float(row.get("player_proj_GP", 0)),
            projected_total_fp=float(row.get("player_total_proj_FP", 0)),
            out_weeks=out_weeks,
            return_week=return_info.get("return_week"),
            return_games=return_info.get("return_games"),
            total_week_games=return_info.get("total_week_games"),
            return_date=return_info.get("return_date"),
            out_from=parse_out_from(data.get_player_out_from(name)),
            minutes_factors=factors,
            ramp=ramp,
        )

        projections[name] = proj

    # A PlayerIndex, so every roster lookup into it resolves spellings the
    # same way (resolve_projection).
    return PlayerIndex(projections)


def load_team_projections(
    data: FantasyData,
    manager: str,
    player_projections: dict[str, PlayerProjection] = None,
    rosters_override: dict[str, list[str]] = None,
) -> TeamProjections:
    """
    Load projections for a manager's roster.

    Args:
        data: FantasyData container
        manager: Manager name
        player_projections: Pre-loaded player projections (optional)
        rosters_override: Dict of manager -> player list to use instead of LINEUPS
                         If None, will check config/ROSTERS.json first, then fall back to LINEUPS
    """
    if player_projections is None:
        player_projections = load_player_projections(data)

    # Determine roster source: override > config file > lineups
    roster_players = None

    if rosters_override and manager in rosters_override:
        roster_players = rosters_override[manager]
    else:
        # Try loading from config/ROSTERS.json
        config_rosters = load_rosters_from_config()
        if config_rosters and manager in config_rosters:
            roster_players = config_rosters[manager]

    if roster_players:
        # Use roster from config file or override
        team_players = {}
        for name in roster_players:
            found = resolve_projection(player_projections, name)
            if found is not None:
                team_players[name] = found
            else:
                # Player not in PLAYERLIST - create basic projection
                # Try to get positions from lineups if available
                player_lineups = data.lineups[data.lineups['player_name'] == name]
                if not player_lineups.empty:
                    positions_str = player_lineups.iloc[0].get('positions', '')
                    nba_team = str(player_lineups.iloc[0].get('nba_team', ''))
                else:
                    positions_str = ''
                    nba_team = ''

                if pd.isna(positions_str):
                    positions = []
                else:
                    positions = [p.strip() for p in str(positions_str).split(",")]

                # Get injury override weeks if any (important for simulation accuracy)
                out_weeks = data.get_player_injury_weeks(name)

                team_players[name] = PlayerProjection(
                    player_name=name,
                    nba_team=nba_team,
                    positions=positions,
                    projected_fppg=0.0,  # Unknown projection
                    out_weeks=out_weeks,
                )
    else:
        # Fall back to LINEUPS (original behavior)
        most_recent = data.lineups["date"].max()
        roster_df = data.lineups[
            (data.lineups["manager"] == manager) &
            (data.lineups["date"] == most_recent)
        ]

        team_players = {}
        for _, row in roster_df.iterrows():
            name = row["player_name"]

            found = resolve_projection(player_projections, name)
            if found is not None:
                team_players[name] = found
            else:
                # Player not in PLAYERLIST - create basic projection
                positions_str = row.get("positions", "")
                if pd.isna(positions_str):
                    positions = []
                else:
                    positions = [p.strip() for p in str(positions_str).split(",")]

                # Get injury override weeks if any (important for simulation accuracy)
                out_weeks = data.get_player_injury_weeks(name)

                team_players[name] = PlayerProjection(
                    player_name=name,
                    nba_team=str(row.get("nba_team", "")),
                    positions=positions,
                    projected_fppg=0.0,  # Unknown projection
                    out_weeks=out_weeks,
                )

    # Calculate weekly std dev from historical scores
    weekly_std_dev = compute_team_weekly_std_dev(data, manager)

    # Get historical weekly scores
    weekly_scores = get_historical_weekly_scores(data, manager)

    return TeamProjections(
        manager=manager,
        players=team_players,
        weekly_std_dev=weekly_std_dev,
        weekly_scores=weekly_scores,
    )


def resolve_projection(player_projections: dict, name: str):
    """A player's projection, tolerant of how their name is spelled.

    Goes through PlayerIndex, the one resolver every other join uses. The
    version this replaced stopped at accents and punctuation, so on
    2026-10-12 -- with Yahoo writing "S. Gilgeous-Alexander" and the roster
    "Shai Gilgeous-Alexander" -- Hayden's best player and Nick's Nickeil
    Alexander-Walker projected 0.0 FPPG in every playoff, title and Cup
    simulation, while FantasyData.get_player_projection, which had the full
    ladder, returned 46.12 and 32.66. Two copies of one rule had drifted.
    """
    if not isinstance(player_projections, PlayerIndex):
        player_projections = PlayerIndex(player_projections)
    return player_projections.get(name)


def load_all_team_projections(data: FantasyData) -> dict[str, TeamProjections]:
    """Load projections for all managers, including actual season performance."""
    player_projections = load_player_projections(data)

    # Populate actual season stats from PLAYERLOG
    populate_actual_stats(player_projections, data)

    return {
        manager: load_team_projections(data, manager, player_projections)
        for manager in MANAGERS
    }


# =============================================================================
# VARIANCE MODELING
# =============================================================================

def compute_team_weekly_std_dev(data: FantasyData, manager: str) -> float:
    """
    Compute standard deviation of a manager's weekly scores.

    Uses actual weekly totals from PLAYERLOG.
    Returns DEFAULT_WEEKLY_STD_DEV if not enough data (< 4 weeks).
    """
    # Group by week and sum fantasy points for healthy starters
    mask = (
        (data.playerlog["manager"] == manager) &
        (data.playerlog["started"] == True) &
        (data.playerlog["is_injured"] == False)
    )

    weekly_totals = (
        data.playerlog[mask]
        .groupby("week")["fantasy_points"]
        .sum()
    )

    if len(weekly_totals) < 4:
        return DEFAULT_WEEKLY_STD_DEV

    return float(weekly_totals.std())


def get_historical_weekly_scores(data: FantasyData, manager: str) -> list[float]:
    """Get list of historical weekly scores for a manager."""
    mask = (
        (data.playerlog["manager"] == manager) &
        (data.playerlog["started"] == True) &
        (data.playerlog["is_injured"] == False)
    )

    weekly_totals = (
        data.playerlog[mask]
        .groupby("week")["fantasy_points"]
        .sum()
        .sort_index()
    )

    return weekly_totals.tolist()


# =============================================================================
# GAME SCORING PARAMETERS
# =============================================================================
#
# The global-random samplers that used to live here (is_player_available,
# sample_player_game_fp, sample_team_weekly_variance,
# get_player_availability_ros) fed title odds' old week model. Every
# simulator now draws through modules/crn.py; only the parameters remain.

def game_fp_params(player: PlayerProjection, variance_factor: float = 1.0,
                   game_date: Optional[date] = None) -> tuple[float, float]:
    """(mean, std) of one game's fantasy points -- the one definition, used
    by the keyed week engine (simulator_betting). mean <= 0 means the player
    scores 0.0. game_date (IS1): on a game his minutes limit covers, both are
    scaled by its factor (PlayerProjection.minutes_factors); RR1: so are his
    return ramp's first games back, merged into the same map.
    """
    # effective_fppg: the projection shrunk toward actuals by k/(k+k0).
    # Falls back to projected_fppg when there's no actual data yet.
    mean = player.effective_fppg
    if mean is None or mean <= 0:
        mean = player.projected_fppg
    if mean <= 0:
        return 0.0, 0.0
    # effective_std: the projection-derived std_dev at every k (a player's
    # own measured spread is too noisy to use -- see effective_std).
    base_std = player.effective_std if player.effective_std else player.std_dev
    k = (player.minutes_factors or {}).get(game_date)
    if k is not None:
        return mean * k, base_std * variance_factor * k
    return mean, base_std * variance_factor


# =============================================================================
# UNDERPERFORMANCE INDEX (for Rumor Mill)
# =============================================================================

def compute_underperformance_index(
    data: FantasyData,
    player_name: str,
    manager: str,
    weeks_lookback: int = 4,
) -> Optional[float]:
    """
    Compute underperformance index for a player.

    Index = (actual FPPG - projected FPPG) / projected FPPG * 100

    Negative values indicate underperformance.

    Args:
        data: FantasyData container
        player_name: Player to analyze
        manager: Manager who owns the player
        weeks_lookback: Number of weeks to look back (default: 4)

    Returns:
        Underperformance index (percentage), or None if not enough data
    """
    current_week = data.current_week
    min_week = max(1, current_week - weeks_lookback + 1)

    # Get player's games in lookback period
    mask = (
        (data.playerlog["player_name"] == player_name) &
        (data.playerlog["manager"] == manager) &
        (data.playerlog["week"] >= min_week) &
        (data.playerlog["week"] <= current_week) &
        (data.playerlog["started"] == True) &
        (data.playerlog["is_injured"] == False)
    )

    games = data.playerlog[mask]

    if len(games) < 2:
        return None

    actual_fppg = games["fantasy_points"].mean()
    projected_fppg = data.get_player_projection(player_name)

    if projected_fppg is None or projected_fppg <= 0:
        return None

    return ((actual_fppg - projected_fppg) / projected_fppg) * 100


def get_underperformers(
    data: FantasyData,
    threshold: float = -15.0,
    weeks_lookback: int = 4,
) -> list[dict]:
    """
    Get list of underperforming players.

    Args:
        data: FantasyData container
        threshold: Underperformance index threshold (e.g., -15 = 15% below projection)
        weeks_lookback: Number of weeks to look back (default: 4)

    Returns:
        List of dicts with player info and underperformance index
    """
    underperformers = []

    # Use ROSTERS.json as source of truth for current rosters
    current_rosters = data.get_current_rosters()

    for manager, players in current_rosters.items():
        for player in players:
            index = compute_underperformance_index(
                data, player, manager, weeks_lookback
            )

            if index is not None and index < threshold:
                underperformers.append({
                    "player_name": player,
                    "manager": manager,
                    "underperformance_index": index,
                    "projected_fppg": data.get_player_projection(player),
                })

    # Sort by underperformance (most negative first)
    underperformers.sort(key=lambda x: x["underperformance_index"])

    return underperformers


def get_overperformers(
    data: FantasyData,
    threshold: float = 15.0,
    weeks_lookback: int = 4,
) -> list[dict]:
    """
    Get list of overperforming players (hot streaks).

    Args:
        data: FantasyData container
        threshold: Overperformance index threshold (e.g., 15 = 15% above projection)
        weeks_lookback: Number of weeks to look back (default: 4)

    Returns:
        List of dicts with player info and overperformance index
    """
    overperformers = []

    # Use ROSTERS.json as source of truth for current rosters
    current_rosters = data.get_current_rosters()

    for manager, players in current_rosters.items():
        for player in players:
            index = compute_underperformance_index(
                data, player, manager, weeks_lookback
            )

            if index is not None and index > threshold:
                overperformers.append({
                    "player_name": player,
                    "manager": manager,
                    "overperformance_index": index,
                    "projected_fppg": data.get_player_projection(player),
                })

    # Sort by overperformance (most positive first)
    overperformers.sort(key=lambda x: x["overperformance_index"], reverse=True)

    return overperformers




# =============================================================================
# TESTING / MAIN
# =============================================================================

if __name__ == "__main__":
    import sys
    from pathlib import Path
    from .data_loader import load_all_data
    
    base = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    
    print(f"Loading data from: {base.absolute()}")
    print("-" * 50)
    
    data = load_all_data(base)
    
    # Load all team projections
    team_projections = load_all_team_projections(data)
    
    print("\nTeam Projections:")
    for manager in MANAGERS:
        tp = team_projections[manager]
        print(f"\n{manager}:")
        print(f"  Roster size: {len(tp.players)}")
        print(f"  Total projected FPPG: {tp.total_projected_fppg:.1f}")
        print(f"  Weekly std dev: {tp.weekly_std_dev:.1f}")
        
        # Show top 3 projected players
        sorted_players = sorted(
            tp.players.values(),
            key=lambda p: p.projected_fppg,
            reverse=True
        )[:3]
        print(f"  Top 3: {', '.join(p.player_name for p in sorted_players)}")
    
    print("\n" + "-" * 50)
    print("Underperformers (< -15%):")
    
    underperformers = get_underperformers(data, threshold=-15.0)
    for up in underperformers[:5]:
        print(f"  {up['player_name']} ({up['manager']}): {up['underperformance_index']:.1f}%")
