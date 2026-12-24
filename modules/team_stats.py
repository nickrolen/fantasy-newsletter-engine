"""
team_stats.py -- the one definition of every team stat (TS1, 11-29;
claude/HANDOFF_TS1_TEAM_STATS_ENGINE_2026-11-29.md; the design and the
vocabulary: claude/TEAM_STATS_BRAINSTORM_2026-11-29.md s.2a-s.8).

Nick, 11-29: "I just want everything to be consistent with each other moving
forward." The hub's Team > Stats, the newsletter's numbers (weekly_stats,
report_builder, fun_facts_generator, what_if_analyzer, records_tracker,
format_stats_report, update_leaguehistory) and the drafting glossary
(templates/newsletter_template.md items 8-10) all read these definitions.
Nothing else counts them (tests/test_team_stats.py pins it, as
test_blunders.py pins the blunder count).

THE VOCABULARY (s.2a; one row = one player on one roster on one day)
    roster games   games his active players' teams played: a row with a game,
                   slot not IL / IL+ (IL slots never count)
    starts         roster games a starter played (seat PG..Util, the game
                   played: not is_injured). A starter who played for 0 or
                   fewer points held his seat: a start (zero_starts counts them)
    dead starts    starters who didn't play (a game, is_injured)
    missed games   roster games a player didn't play (is_injured), starters
                   and bench alike. The logs mark ANY game a player didn't play
                   the same way (Yahoo's DNP rows): hurt, resting or otherwise
                   out. Never "scored 0.0": is_injured is the flag
    starts per week  starts in the finished weeks / the finished weeks (S7;
                   a 14-day week is one week)
    starts lost    missed games he'd have started: seated in the day's best
                   lineup (lineup_fill.exact_fill) from the players who played
                   (their points) plus the missed players (each at his value)
    points lost    that best lineup's total minus the best lineup's without
                   the missed players
    IL games       games by players in IL slots, played or not
    games out      games his players sat out: missed games + the IL games the
                   player didn't play. An IL game he did play (healthy, waiting
                   for the next window) is an IL game and not a game out: it
                   used to be counted as one (bug hunt B16)
    out rate       games out / (roster games + IL games)
    bench games    roster games played on the bench scoring > 0
    bench zero     bench games scoring 0 or less (reported; in no other count)
    blunders       bench games you could have started (modules/blunders, the
                   one definition), with blunder points
    overflow       bench games no seat could take without benching a starter
                   who played: bench games - blunders. PF1 splits it in two:
      by count     overflow with every seat taken (more than 10 played: no
                   seat at all)
      starts lost to positions
                   overflow while a seat stood open: no bench player who
                   played was eligible for it (min(10, starters who played +
                   bench games) - the most starters, the ahead measure's
                   rule, hub_v2/ranges.Day.lost)
    bench points   everything scored on the bench (what the what-if has
                   always called bench points: every bench row that played)
    start rate     starts / roster games
    seats filled   daily starting seats holding a player whose team played /
                   seats available (10 a day on every day with an NBA game);
                   the Lineup manager of the year's measure (manager_awards)
    vs projection  starters' points / their projections, shown "+3.3%"
    points per start   starters' points / starts

THE IDENTITIES (checked on every manager-day this module counts; a failure
raises IdentityError naming the manager, week and day)
    roster games = starts + missed games + bench games + bench zero
    missed games = dead starts + missed on the bench
    bench games  = blunders + overflow
    overflow     = overflow by count + starts lost to positions (PF1)
    games out    = missed games + IL games - IL games played
    starts lost  <= missed games (each a missed game)

SOURCES
    this season    LINEUPS (every rostered player every day: slot, positions)
                   joined to PLAYERLOG (a row when his team played: points,
                   is_injured), as load_all_data reads them (the effective-date
                   rulings applied). A LINEUPS game with no PLAYERLOG row yet
                   is PENDING (not counted, reported). A PLAYERLOG row no
                   LINEUPS row holds raises.
    past seasons   data/historical/HISTORICAL_PLAYERLOG.json. Its is_injured
                   is "had a game and 0.0 FP" (rollup_season_to_history), so a
                   past 0.0 game and a missed game are the same row there: the
                   logs cannot tell them apart before 2026-27.
"""

from __future__ import annotations

import bisect
import json
import math
import statistics
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Callable, Iterable, Optional

from . import blunders as bl
from . import lineup_fill

ROOT = Path(__file__).resolve().parent.parent
IL_SLOTS = frozenset({"IL", "IL+"})
BENCH = "BN"
SEATS = lineup_fill.NUM_SEATS
HISTORY = "data/historical/HISTORICAL_PLAYERLOG.json"
MATCHUPS = "data/historical/all_matchups.json"


class TeamStatsError(ValueError):
    """An input the team stats cannot read. Never defaulted."""


class IdentityError(TeamStatsError):
    """A counting identity failed: names the manager, week and day."""


# =============================================================================
# config (league_config.json "team_stats"; every key required)
# =============================================================================

CONFIG_KEYS = ("close_week_margin", "points_lost_min_games")


def config(cfg: Optional[dict] = None) -> dict:
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    ts = cfg.get("team_stats")
    if not isinstance(ts, dict):
        raise TeamStatsError("league_config.json has no team_stats block")
    miss = [k for k in CONFIG_KEYS if k not in ts]
    if miss:
        raise TeamStatsError(f"league_config.json team_stats lacks {miss}: the engine will not guess them")
    m, g = ts["close_week_margin"], ts["points_lost_min_games"]
    if isinstance(m, bool) or not isinstance(m, (int, float)) or m <= 0:
        raise TeamStatsError(f"team_stats.close_week_margin must be points above 0, not {m!r}")
    if isinstance(g, bool) or not isinstance(g, int) or g < 1:
        raise TeamStatsError(f"team_stats.points_lost_min_games must be a whole number of games >= 1, not {g!r}")
    return ts


# =============================================================================
# rows
# =============================================================================

@dataclass(frozen=True)
class Row:
    """One rostered player on one day."""
    season: str
    week: int
    date: str
    manager: str
    player: str
    positions: frozenset
    pos_str: str
    slot: str                   # PG SG G SF PF F C Util, BN, IL, IL+
    had_game: bool
    is_injured: bool
    fp: Optional[float]         # his points when he had a game (None: no game)
    pid: object = None

    @property
    def il(self) -> bool:
        return self.slot in IL_SLOTS

    @property
    def bench(self) -> bool:
        return self.slot == BENCH

    @property
    def starter(self) -> bool:
        return not self.il and not self.bench

    @property
    def appeared(self) -> bool:
        return self.had_game and not self.is_injured


def _isnan(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def _flag(v, what) -> bool:
    if _isnan(v):
        raise TeamStatsError(f"{what}: is_injured is missing")
    return bool(v)


def _num(v, what) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise TeamStatsError(f"{what}: fantasy points {v!r} is not a number") from None
    if math.isnan(x):
        raise TeamStatsError(f"{what}: fantasy points missing on a game row")
    return x


def _pos_str(v) -> str:
    return "" if _isnan(v) else str(v)


def rows_from_frames(lineups, playerlog, season: str) -> tuple:
    """(rows, pending) for this season from the LINEUPS and PLAYERLOG frames
    (module docstring). pending: LINEUPS games no PLAYERLOG row holds yet."""
    pl = {}
    for r in playerlog.to_dict("records"):
        key = (str(r["date"])[:10], str(r["manager"]).strip(), str(r["player_name"]))
        if key in pl:
            raise TeamStatsError(f"PLAYERLOG has two rows for {' '.join(key)}")
        pl[key] = r
    rows, pending, seen = [], [], set()
    for r in lineups.to_dict("records"):
        d, m, n = str(r["date"])[:10], str(r["manager"]).strip(), str(r["player_name"])
        key = (d, m, n)
        if key in seen:
            raise TeamStatsError(f"LINEUPS has two rows for {d} {m} {n}")
        seen.add(key)
        p = pl.pop(key, None)
        opp = r.get("nba_opponent")
        has_opp = not _isnan(opp) and str(opp).strip() != ""
        tag = f"{d} {m} {n}"
        if p is None:
            if has_opp:
                if not _isnan(r.get("fantasy_points")):
                    raise TeamStatsError(f"{tag}: LINEUPS has a scored game PLAYERLOG lacks")
                pending.append(tag)
            had, inj, fp = False, False, None
        else:
            had, inj, fp = True, _flag(p.get("is_injured"), tag), _num(p.get("fantasy_points"), tag)
        ps = _pos_str(r.get("positions"))
        rows.append(Row(season=season, week=int(r["week"]), date=d, manager=m, player=n,
                        positions=bl.parse_positions(ps), pos_str=ps, slot=bl.norm_slot(r["slot"]),
                        had_game=had, is_injured=inj, fp=fp))
    if pl:
        raise TeamStatsError(f"PLAYERLOG rows no LINEUPS row holds: {sorted(' '.join(k) for k in pl)[:5]}")
    # by day and manager, LINEUPS' own order within a day (stable): the
    # blunder and swap ties name players in that order, as they always have
    rows.sort(key=lambda x: (x.date, x.manager))
    return rows, pending


def rows_from_history(records: Iterable[dict]) -> list:
    """Rows from HISTORICAL_PLAYERLOG.json records (one season's or more)."""
    out = []
    for r in records:
        tag = f"{r['date']} {r['manager']} {r['player_name']}"
        had = bool(r["had_game"])
        ps = _pos_str(r.get("positions"))
        out.append(Row(season=r["season_key"], week=int(r["week"]), date=r["date"], manager=r["manager"],
                       player=r["player_name"], positions=bl.parse_positions(ps), pos_str=ps,
                       slot=bl.norm_slot(r["slot"]), had_game=had, is_injured=had and _flag(r["is_injured"], tag),
                       fp=_num(r["fantasy_points"], tag) if had else None, pid=r.get("player_id")))
    out.sort(key=lambda x: (x.date, x.manager))
    return out


# =============================================================================
# one manager-day
# =============================================================================

@dataclass
class Counts:
    """The s.2a counts and points for a manager over any span of days."""
    roster_games: int = 0
    starts: int = 0
    zero_starts: int = 0          # starts that scored 0 or less (inside starts)
    dead_starts: int = 0
    missed_games: int = 0
    missed_bench: int = 0
    bench_games: int = 0
    bench_zero: int = 0
    il_games: int = 0
    il_played: int = 0            # IL games he played (inside il_games; not games out)
    games_out: int = 0
    blunders: int = 0
    overflow: int = 0
    overflow_count: int = 0       # PF1: overflow with every seat taken (no seat at all)
    overflow_position: int = 0    # PF1: starts lost to positions (a seat open, nobody eligible)
    starts_lost: int = 0
    unvalued_missed: int = 0      # missed games with no value (not seated; reported)
    seats_filled: int = 0
    seats: int = 0
    nba_days: int = 0
    days: int = 0
    starter_points: float = 0.0
    bench_points: float = 0.0
    blunder_points: float = 0.0
    points_lost: float = 0.0
    swap_gain: float = 0.0        # the what-if's best swap a day, summed

    def __add__(self, o: "Counts") -> "Counts":
        return Counts(**{f.name: getattr(self, f.name) + getattr(o, f.name) for f in fields(self)})

    # -- the derived s.2a measures
    @property
    def out_rate(self) -> Optional[float]:
        d = self.roster_games + self.il_games
        return self.games_out / d if d else None

    @property
    def start_rate(self) -> Optional[float]:
        return self.starts / self.roster_games if self.roster_games else None

    @property
    def seats_filled_rate(self) -> Optional[float]:
        return self.seats_filled / self.seats if self.seats else None

    @property
    def points_per_start(self) -> Optional[float]:
        return self.starter_points / self.starts if self.starts else None

    @property
    def potential_gain(self) -> float:
        return self.swap_gain + self.blunder_points

    def to_dict(self) -> dict:
        d = {f.name: getattr(self, f.name) for f in fields(self)}
        for k in ("starter_points", "bench_points", "blunder_points", "points_lost", "swap_gain"):
            d[k] = round(d[k], 2)
        return d


def _ident(cond: bool, what: str, where: str):
    if not cond:
        raise IdentityError(f"{where}: {what}")


def check_identities(c: Counts, where: str) -> None:
    """The s.2a identities (module docstring); raises IdentityError."""
    _ident(c.roster_games == c.starts + c.missed_games + c.bench_games + c.bench_zero,
           f"roster games {c.roster_games} != starts {c.starts} + missed {c.missed_games} + bench "
           f"{c.bench_games} + bench zero {c.bench_zero}", where)
    _ident(c.missed_games == c.dead_starts + c.missed_bench,
           f"missed games {c.missed_games} != dead starts {c.dead_starts} + missed on the bench {c.missed_bench}",
           where)
    _ident(c.overflow >= 0 and c.bench_games == c.blunders + c.overflow,
           f"bench games {c.bench_games} != blunders {c.blunders} + overflow {c.overflow}", where)
    _ident(c.overflow_count >= 0 and c.overflow_position >= 0
           and c.overflow == c.overflow_count + c.overflow_position,
           f"overflow {c.overflow} != by count {c.overflow_count} + lost to positions {c.overflow_position}",
           where)
    _ident(c.games_out == c.missed_games + c.il_games - c.il_played,
           f"games out {c.games_out} != missed {c.missed_games} + IL games {c.il_games} - played {c.il_played}",
           where)
    _ident(c.starts_lost <= c.missed_games, f"starts lost {c.starts_lost} > missed games {c.missed_games}", where)
    _ident(c.seats_filled == c.starts + c.dead_starts,
           f"seats filled {c.seats_filled} != starts {c.starts} + dead starts {c.dead_starts}", where)


ValueOf = Callable[[str, str], tuple]          # (player, date) -> (value or None, source)


def best_lineup(players: list) -> tuple:
    """(total, seated keys) of the day's best lineup: lineup_fill.exact_fill
    over (key, positions, points); a player worth 0 or less never adds points,
    so he is left out."""
    pool = [p for p in players if p[2] > 0]
    started, _b, _a = lineup_fill.exact_fill(pool)
    w = {p[0]: p[2] for p in pool}
    return sum(w[k] for k in started), set(started)


def day(rows: list, *, nba_day: bool, value_of: Optional[ValueOf] = None, swap: Optional[Callable] = None,
        where: str = "") -> tuple:
    """(Counts, detail) for one manager-day. value_of: starts lost and points
    lost are counted only when given. swap(rows) -> the what-if's best swap
    gain for the day (what_if_analyzer.best_swap_gain), counted when given.
    detail: {"blunders": [blunders.Blunder], "lost": [(player, value, source,
    seated)], "missed": [players], "il": [players]}."""
    c = Counts(days=1)
    det = {"blunders": [], "lost": [], "missed": [], "il": [], "unvalued": []}
    starters_seated = 0
    for r in rows:
        if r.il:
            if r.had_game:
                c.il_games += 1
                if r.appeared:
                    c.il_played += 1
                else:
                    c.games_out += 1
                det["il"].append(r.player)
            continue
        if r.starter:
            starters_seated += 1
        if not r.had_game:
            continue
        c.roster_games += 1
        if r.is_injured:
            c.missed_games += 1
            c.games_out += 1
            det["missed"].append(r.player)
            if r.starter:
                c.dead_starts += 1
            else:
                c.missed_bench += 1
            continue
        if r.starter:
            c.starts += 1
            c.starter_points += r.fp
            if r.fp <= 0:
                c.zero_starts += 1
        else:
            c.bench_points += r.fp
            if r.fp > 0:
                c.bench_games += 1
            else:
                c.bench_zero += 1
    if starters_seated > SEATS:
        raise TeamStatsError(f"{where}: {starters_seated} starters but the lineup has {SEATS} seats")
    if nba_day:
        c.nba_days = 1
        c.seats = SEATS
        c.seats_filled = c.starts + c.dead_starts
    # blunders: the one definition
    b = bl.day(rows[0].date if rows else "", [bl.Row(name=r.player, slot=r.slot, positions=r.positions,
                                                      fp=r.fp if r.appeared else None, appeared=r.appeared)
                                               for r in rows])
    c.blunders = b.count
    c.blunder_points = b.points
    c.overflow = c.bench_games - c.blunders
    # PF1: the overflow split. After the blunders, starts + blunders seats hold a
    # player who played (the most starters: a matroid's rank, so keeping the
    # starters loses nothing); the rest are open. Overflow while a seat stands
    # open is lost to positions, up to the open seats; the rest had no seat.
    open_seats = SEATS - (c.starts + c.blunders)
    _ident(open_seats >= 0, f"starts {c.starts} + blunders {c.blunders} > {SEATS} seats", where)
    c.overflow_position = min(open_seats, c.overflow) if c.overflow > 0 else 0
    c.overflow_count = c.overflow - c.overflow_position
    _ident(c.overflow_count == 0 or open_seats == c.overflow_position,
           f"overflow by count {c.overflow_count} with {open_seats - c.overflow_position} seat(s) still open",
           where)
    det["blunders"] = list(b.blunders)
    # starts lost and points lost
    if value_of is not None:
        played = [(("P", r.player), r.positions, r.fp) for r in rows if not r.il and r.appeared]
        missed = []
        for r in rows:
            if not r.il and r.had_game and r.is_injured:
                v, src = value_of(r.player, r.date)
                if v is None:
                    c.unvalued_missed += 1
                    det["unvalued"].append((r.player, src))
                    continue
                missed.append((("M", r.player), r.positions, float(v), src))
        without, _s0 = best_lineup(played)
        with_, seated = best_lineup(played + [m[:3] for m in missed])
        for key, _pos, v, src in missed:
            s = key in seated
            c.starts_lost += int(s)
            det["lost"].append((key[1], v, src, s))
        c.points_lost = with_ - without
    if swap is not None:
        c.swap_gain = float(swap(rows))
    check_identities(c, where)
    return c, det


# =============================================================================
# a season
# =============================================================================

@dataclass
class Week:
    week: int
    start: str
    end: str
    pairs: list                 # [(manager_a, manager_b)]
    scores: dict                # {manager: points}, finished weeks only
    finished: bool
    regular: bool


@dataclass
class Season:
    season: str
    current: bool
    rows: list
    weeks: dict                 # week -> Week
    reg_through: int
    managers: list
    pending: list = field(default_factory=list)
    missing_days: dict = field(default_factory=dict)       # week -> [dates with no rows]
    value_of: Optional[ValueOf] = None
    value_note: str = ""
    projection_of: Optional[Callable] = None               # player -> projected FPPG (this season only)
    data: object = None
    _days: Optional[dict] = None

    def by_day(self) -> dict:
        """{(manager, date): [rows]} and the NBA days (any league player's
        team played)."""
        if self._days is None:
            by, nba = {}, set()
            for r in self.rows:
                by.setdefault((r.manager, r.date), []).append(r)
                if r.had_game:
                    nba.add(r.date)
            self._days = {"by": by, "nba": nba}
        return self._days

    @property
    def finished_weeks(self) -> list:
        return [w for w in sorted(self.weeks) if self.weeks[w].finished]


def _regular_through(season: str) -> int:
    from .data_loader import regular_season_weeks_for
    n = regular_season_weeks_for(season)
    if not n:
        raise TeamStatsError(f"{season}: no regular-season length (season_structure)")
    return int(n)


def _week_spans(rows: list) -> dict:
    out = {}
    for r in rows:
        a = out.setdefault(r.week, [r.date, r.date])
        a[0], a[1] = min(a[0], r.date), max(a[1], r.date)
    return out


def _missing(rows: list, spans: dict) -> dict:
    from datetime import date, timedelta
    have = {r.date for r in rows}
    out = {}
    for w, (a, b) in spans.items():
        d0, d1 = date.fromisoformat(a), date.fromisoformat(b)
        miss = [(d0 + timedelta(i)).isoformat() for i in range((d1 - d0).days + 1)
                if (d0 + timedelta(i)).isoformat() not in have]
        if miss:
            out[w] = miss
    return out


_HISTORY_CACHE: dict = {}


def history_rows(root=ROOT) -> dict:
    """{season: [Row]} from HISTORICAL_PLAYERLOG.json (read once a process)."""
    key = str(Path(root).resolve())
    if key not in _HISTORY_CACHE:
        raw = json.loads((Path(root) / HISTORY).read_text(encoding="utf-8"))
        by: dict = {}
        for r in raw:
            by.setdefault(r["season_key"], []).append(r)
        _HISTORY_CACHE[key] = {s: rows_from_history(v) for s, v in by.items()}
    return _HISTORY_CACHE[key]


def past_seasons(root=ROOT) -> list:
    return sorted(history_rows(root))


def seasons(root=ROOT) -> list:
    """Every season the logs allow: 2017-18 on, this season last."""
    from .data_loader import CURRENT_SEASON
    return [s for s in past_seasons(root) if s != CURRENT_SEASON] + [CURRENT_SEASON]


def load_season(season: str, root=ROOT, data=None, *, values: bool = True) -> Season:
    """One season's rows and weeks. This season reads `data` (load_all_data's
    FantasyData; loaded when None). values=False skips the starts-lost values
    (the newsletter's weekly counts do not need them)."""
    from .data_loader import CURRENT_SEASON
    root = Path(root)
    reg = _regular_through(season)
    if season == CURRENT_SEASON:
        if data is None:
            from .data_loader import load_all_data
            data = load_all_data(root)
        rows, pending = rows_from_frames(data.lineups, data.playerlog, season)
        if not rows:
            raise TeamStatsError(f"{season}: LINEUPS has no rows")
        last = max(r.date for r in rows if r.had_game) if any(r.had_game for r in rows) else ""
        sums: dict = {}
        for r in rows:
            if r.starter and r.appeared:
                sums.setdefault(r.week, {}).setdefault(r.manager, 0.0)
                sums[r.week][r.manager] += r.fp
        weeks = {}
        for w in data.schedule.get("weeks") or []:
            wk = int(w["week"])
            pairs = [(m["manager_a"], m["manager_b"]) for m in w.get("matchups") or []]
            fin = bool(last) and str(w["end_date"])[:10] <= last and bool(pairs)
            sc = {}
            if fin:
                for a, b in pairs:
                    for m in (a, b):
                        sc[m] = round(sums.get(wk, {}).get(m, 0.0), 2)
            weeks[wk] = Week(wk, str(w["start_date"])[:10], str(w["end_date"])[:10], pairs, sc, fin, wk <= reg)
        logged = {r.week for r in rows}
        spans = {w: [weeks[w].start, min(weeks[w].end, last)] for w in logged if w in weeks and last}
        S = Season(season, True, rows, weeks, reg, sorted({r.manager for r in rows}), pending,
                   _missing(rows, spans), data=data)
    else:
        allrows = history_rows(root)
        if season not in allrows:
            raise TeamStatsError(f"{season}: no rows in {HISTORY}")
        rows = allrows[season]
        mus = [m for m in json.loads((root / MATCHUPS).read_text(encoding="utf-8")) if m["season"] == season]
        spans = _week_spans(rows)
        weeks = {}
        for wk, (a, b) in sorted(spans.items()):
            ms = [m for m in mus if int(m["week"]) == wk]
            sc = {}
            for m in ms:
                sc[m["manager_a"]] = float(m["score_a"])
                sc[m["manager_b"]] = float(m["score_b"])
            weeks[wk] = Week(wk, a, b, [(m["manager_a"], m["manager_b"]) for m in ms], sc, bool(ms), wk <= reg)
        miss_mu = [w for w in range(1, reg + 1) if not (w in weeks and weeks[w].finished)]
        if miss_mu:
            raise TeamStatsError(f"{season}: regular-season weeks {miss_mu} lack a log or a matchup")
        S = Season(season, False, rows, weeks, reg, sorted({r.manager for r in rows}), [], _missing(rows, spans))
    if values:
        S.value_of, S.value_note = value_function(S, root)
    return S


# =============================================================================
# a missed player's value (s.9 decision 1, Nick 11-29)
# =============================================================================

def value_function(S: Season, root=ROOT) -> tuple:
    """(value_of, note). His average over the games he played this season
    before that day (any league roster: the log); before `points_lost_min_
    games` games, his projection:
        this season   the preseason PLAYERLIST (durability_prior.snapshot's
                      projectedFPPG), else the live PLAYERLIST's; neither RAISES
        past seasons  his previous NBA season's FPPG in this league's scoring
                      (NBA_SEASONS.json, as the Bust award's expectation)
    A past player with no projection (a rookie) is valued at his average to
    date when he has any game; with none he is UNVALUED: never seated,
    counted (unvalued_missed) and reported. Every value names its source."""
    need = int(config()["points_lost_min_games"])
    seen: dict = {}
    for r in S.rows:
        if r.appeared:
            seen.setdefault(r.player, {})[r.date] = r.fp
    hist = {}
    for n, by in seen.items():
        ds = sorted(by)
        cum, s = [], 0.0
        for d in ds:
            s += by[d]
            cum.append(s)
        hist[n] = (ds, cum)
    proj = _projections(S, root)

    def value_of(player: str, date: str) -> tuple:
        ds, cum = hist.get(player, ([], []))
        k = bisect.bisect_left(ds, date)
        if k >= need:
            return cum[k - 1] / k, "season average"
        p, src = proj(player)
        if p is not None:
            return p, src
        if S.current:
            raise TeamStatsError(f"{S.season} {player}: missed a game on {date} with {k} games played and no "
                                 "projection in the preseason or the live PLAYERLIST")
        if k:
            return cum[k - 1] / k, f"season average ({k} game{'s' if k != 1 else ''}; no projection)"
        return None, src

    note = (f"season average to date from {need} games; before that "
            + ("the preseason PLAYERLIST projection (else the live PLAYERLIST's)" if S.current else
               "his previous NBA season's FPPG (NBA_SEASONS.json); a player with neither: his average to date, "
               "else unvalued"))
    return value_of, note


def _projections(S: Season, root=ROOT) -> Callable:
    from .data_loader import PlayerIndex, _LEAGUE_CONFIG
    if S.current:
        import pandas as pd
        snap = (_LEAGUE_CONFIG.get("durability_prior") or {}).get("snapshot")
        if not snap:
            raise TeamStatsError("league_config durability_prior.snapshot (the preseason PLAYERLIST) is not set")
        pre, live = PlayerIndex(), PlayerIndex()
        for _, r in pd.read_excel(Path(root) / snap).iterrows():
            if not _isnan(r.get("projectedFPPG")) and float(r["projectedFPPG"]) > 0:
                pre[str(r["player_name"])] = float(r["projectedFPPG"])
        pl = getattr(S.data, "playerlist", None)
        if pl is not None and not pl.empty:
            for _, r in pl.iterrows():
                if not _isnan(r.get("projectedFPPG")) and float(r["projectedFPPG"]) > 0:
                    live[str(r["player_name"])] = float(r["projectedFPPG"])

        def proj(n):
            v = pre.get(n)
            if v is not None:
                return v, "preseason projection"
            v = live.get(n)
            return (v, "live projection") if v is not None else (None, "no projection")
        return proj
    from . import awards_past as AP, nba_prior
    nba = _nba(root)
    prev = nba_prior.season_label(nba_prior.season_year(S.season) - 1)
    pid = {}
    for r in S.rows:
        if r.pid not in (None, ""):
            pid.setdefault(r.player, r.pid)
    cache: dict = {}

    def proj(n):
        if n not in cache:
            e = AP._nba_entry(nba, n, pid.get(n))
            x = None if e is None else (e.get("seasons") or {}).get(prev)
            if e is None:
                cache[n] = (None, "not in NBA_SEASONS.json")
            elif x is None or int(x.get("gp") or 0) == 0:
                cache[n] = (None, f"no {prev} NBA season")
            else:
                cache[n] = (nba_prior.fppg_of(x, nba["values"]), f"{prev} NBA FPPG")
        return cache[n]
    return proj


_NBA_CACHE: dict = {}


def _nba(root=ROOT) -> dict:
    key = str(Path(root).resolve())
    if key not in _NBA_CACHE:
        from . import awards_past as AP
        _NBA_CACHE[key] = AP.nba_context(root)
    return _NBA_CACHE[key]


# =============================================================================
# counting a season, a week, a manager
# =============================================================================

def counts(S: Season, *, weeks: Optional[Iterable[int]] = None, managers: Optional[Iterable[str]] = None,
           starts_lost: bool = True, swaps: bool = True, keep_days: bool = False) -> dict:
    """{manager: {"total": Counts, "weeks": {week: Counts}, "days": [(date,
    Counts, detail)] when keep_days}} over the given weeks (every logged week
    when None). Every manager-day passes check_identities."""
    from . import what_if_analyzer as wi
    want_w = None if weeks is None else set(int(w) for w in weeks)
    want_m = None if managers is None else set(managers)
    D = S.by_day()
    out: dict = {}
    vf = S.value_of if starts_lost else None
    if starts_lost and vf is None:
        raise TeamStatsError(f"{S.season}: starts lost need the values (load_season(values=True))")
    for (m, d), rows in sorted(D["by"].items(), key=lambda kv: (kv[0][1], kv[0][0])):
        wk = rows[0].week
        if (want_w is not None and wk not in want_w) or (want_m is not None and m not in want_m):
            continue
        c, det = day(rows, nba_day=d in D["nba"], value_of=vf, swap=wi.best_swap_gain if swaps else None,
                     where=f"{S.season} {m} week {wk} {d}")
        x = out.setdefault(m, {"total": Counts(), "weeks": {}, "days": []})
        x["total"] = x["total"] + c
        x["weeks"][wk] = x["weeks"].get(wk, Counts()) + c
        if keep_days:
            x["days"].append((d, c, det))
    for m, x in out.items():
        check_identities(x["total"], f"{S.season} {m} (season)")
    return out


def vs_projection(starter_rows: Iterable[dict], projection: Callable) -> tuple:
    """(actual, projected, pct) for healthy starter rows ({"player_name",
    "fantasy_points"}): every row's points over the projections that exist
    (> 0). pct = 100 x actual / projected; 0.0 when nothing is projected.
    The newsletter's "vs projection" (was "efficiency"), unchanged."""
    import numpy as np
    rows = list(starter_rows)
    # numpy's sum, as pandas sums a column: the same float to the last bit
    actual = float(np.sum(np.array([r["fantasy_points"] for r in rows], dtype=float))) if rows else 0.0
    proj = 0.0
    for r in rows:
        p = projection(r["player_name"])
        if p is not None and p > 0:
            proj += p
    return actual, proj, (actual / proj * 100 if proj > 0 else 0.0)


def points_per_start(points: float, starts: int) -> float:
    """Starters' points / starts; 0 with no start (the newsletter's
    convention for an empty week)."""
    return points / starts if starts > 0 else 0.0


# =============================================================================
# the stored history, read under the new names (never written here)
# =============================================================================

# RECORDS.json and LEAGUEHISTORY.xlsx keep their keys (state files; the
# builders write none). The map, read here:
RECORDS_KEYS = {
    "cumulative_bench_points": "bench_points",
    "cumulative_blunders": "blunders",
    "single_week_blunders_high": "single_week_blunders_high",
    "season_fppg_stats.total_games": "starts",
    "season_fppg_stats.fppg": "points_per_start",
    "season_fppg_stats.positional.*.games": "starts (by position)",
    "season_fppg_stats.positional.*.fppg": "points per start (by position)",
}
LEAGUEHISTORY_KEYS = {
    "total_scheduled_games_current_season": "roster_games (+ IL+ rows before 2026-27, + the 0.0 non-misses)",
    "total_healthy_starter_games_current_season": "starts",
    "total_games_lost_to_injury_current_season": "missed_games",
    "total_games_left_on_bench_current_season": "bench_games (+ IL+ rows before 2026-27)",
}


def records_view(records: dict) -> dict:
    """RECORDS.json's team-stat totals under the s.2a names: {manager:
    {"bench_points", "blunders", "starts", "points_per_start", "positions":
    {G|F|C: {"starts", "points_per_start"}}}}."""
    out: dict = {}
    for m, v in (records.get("cumulative_bench_points") or {}).items():
        out.setdefault(m, {})["bench_points"] = float(v)
    for m, v in (records.get("cumulative_blunders") or {}).items():
        out.setdefault(m, {})["blunders"] = int(v)
    for m, v in (records.get("season_fppg_stats") or {}).items():
        x = out.setdefault(m, {})
        x["starts"] = int(v.get("total_games", 0))
        x["points_per_start"] = v.get("fppg")
        x["positions"] = {g: {"starts": int((v.get("positional") or {}).get(k, {}).get("games", 0)),
                              "points_per_start": (v.get("positional") or {}).get(k, {}).get("fppg")}
                          for g, k in (("G", "guard"), ("F", "forward"), ("C", "center"))}
    return out


# =============================================================================
# THE STATS (s.3-s.8): one registry, each stat's direction declared once
# =============================================================================
#
# unit: pts (points), n (a count), n1 (a count per week, one decimal), rate (a share, 0-1), signed (a share
# around 0, "+3.3%"), wins (half wins), record (W-L-T), text (a line, no rank).
# better: "higher", "lower" or None (no rank: a split or a line).
# scope: "all" (every season) or "current" (2026-27 on; the reason when not).

@dataclass(frozen=True)
class Stat:
    key: str
    chip: str
    label: str
    unit: str
    better: Optional[str]
    scope: str = "all"
    why_not: str = ""


NO_LINES = "no closing lines before 2026-27"
NO_WINPROB = "no win-% history before 2026-27"
NO_PROJ = "no projections before 2026-27"
NO_CATS = "no category lines before 2026-27"
NO_IL_SHAPE = "the IL slot count isn't recorded before 2025-26"
NO_POSITIONS = "this season's logs lack a bench player's positions"

STATS = (
    # Scoring (s.4)
    Stat("points_for", "scoring", "Points for", "pts", "higher"),
    Stat("points_against", "scoring", "Points against", "pts", None),
    Stat("avg_week", "scoring", "Average week", "pts", "higher"),
    Stat("median_week", "scoring", "Median week", "pts", "higher"),
    Stat("best_week", "scoring", "Best week", "pts", "higher"),
    Stat("worst_week", "scoring", "Worst week", "pts", "higher"),
    Stat("consistency", "scoring", "Consistency (week-to-week SD)", "pts", "lower"),
    Stat("starter_points", "scoring", "Starters' points", "pts", "higher"),
    Stat("points_per_start", "scoring", "Points per start", "pts", "higher"),
    Stat("more_starts", "scoring", "From more starts (vs league)", "pts", "higher"),
    Stat("better_starts", "scoring", "From better starts (vs league)", "pts", "higher"),
    Stat("vs_projection", "scoring", "Vs projection", "signed", "higher", "current", NO_PROJ),
    Stat("top_heavy", "scoring", "Top 3 scorers' share", "rate", None),
    # Lineups (s.5)
    Stat("starts", "lineups", "Starts", "n", "higher"),
    Stat("starts_per_week", "lineups", "Starts per week", "n1", "higher"),     # S7 (Nick, 12-02)
    Stat("start_rate", "lineups", "Start rate", "rate", "higher"),
    Stat("seats_filled", "lineups", "Seats filled", "rate", "higher"),
    Stat("blunders", "lineups", "Blunders", "n", "lower"),
    Stat("blunder_points", "lineups", "Blunder points", "pts", "lower"),
    Stat("dead_starts", "lineups", "Dead starts", "n", "lower"),
    Stat("bench_games", "lineups", "Bench games", "n", None),
    Stat("overflow", "lineups", "Overflow", "n", None),
    Stat("lost_to_positions", "lineups", "Starts lost to positions", "n", "lower"),     # PF1
    Stat("bench_points", "lineups", "Bench points", "pts", None),
    Stat("potential_gain", "lineups", "Potential gain", "pts", "lower"),
    Stat("lineup_cost_losses", "lineups", "Lineup-cost losses", "n", "lower"),
    # Health (s.6)
    # TS2: points lost leads (TS1 found starts lost ~= missed games here: 97 of 98)
    Stat("points_lost", "health", "Points lost", "pts", "lower"),
    Stat("starts_lost", "health", "Starts lost", "n", "lower"),
    Stat("missed_games", "health", "Missed games", "n", "lower"),
    Stat("il_games", "health", "IL games", "n", "lower"),
    Stat("il_played", "health", "IL games played", "n", None),        # Nick 12-23: played while in the slot
    Stat("games_out", "health", "Games out", "n", "lower"),
    Stat("out_rate", "health", "Out rate", "rate", "lower"),
    Stat("il_slot_days", "health", "IL slot-days used", "n", None),
    Stat("il_slot_share", "health", "IL slot-days used, of those available", "rate", None, "il_shape", NO_IL_SHAPE),
    # Roster (s.7)
    Stat("pickups", "roster", "Pickups", "n", None),
    Stat("points_per_pickup", "roster", "Points per pickup", "pts", "higher"),
    Stat("pickups_stuck", "roster", "Pickups that stuck", "n", None),
    Stat("players_used", "roster", "Players used", "n", None),
    Stat("players_rostered", "roster", "Players rostered", "n", None),
    Stat("share_keepers", "roster", "Points from keepers", "rate", None),
    Stat("share_draft", "roster", "Points from the draft", "rate", None),
    Stat("share_pickups", "roster", "Points from pickups", "rate", None),
    Stat("share_trades", "roster", "Points from trades", "rate", None),
    Stat("potw_wins", "roster", "Player of the Week wins", "n", "higher", "potw", "no Player of the Week history"),
    # Luck (s.8)
    Stat("record", "luck", "Record", "record", "higher"),
    Stat("all_play", "luck", "All-play record", "record", "higher"),
    Stat("median_record", "luck", "Median record", "record", "higher"),
    Stat("all_play_wins", "luck", "All-play expected wins", "wins", "higher"),
    Stat("luck", "luck", "Luck (wins)", "wins_signed", "higher"),
    Stat("opp_vs_avg", "luck", "Opponents vs their own average", "pts_signed", "lower"),
    Stat("schedule_strength", "luck", "Schedule strength faced", "pts", "lower"),
    Stat("close_record", "luck", "Close weeks", "record", "higher"),
    Stat("ats_record", "luck", "Against the spread", "record", "higher", "current", NO_LINES),
    Stat("line_wins", "luck", "Expected wins from the lines", "wins", "higher", "current", NO_LINES),
    Stat("vs_closing", "luck", "Points vs the closing projection", "pts_signed", "higher", "current", NO_LINES),
    Stat("time_ahead", "luck", "Time ahead", "rate", "higher", "current", NO_WINPROB),
)
STAT = {s.key: s for s in STATS}
CHIPS = ("summary", "scoring", "lineups", "health", "roster", "luck")
SUMMARY = ("points_for", "all_play", "luck", "points_per_start", "points_lost", "blunders", "ats_record",
           "title_odds")                     # TS2: points lost's tile, starts lost its small line

# Each stat's InfoTip (one line, s.2a's definitions) lives in
# hub_v2/infotips.TEAM_STATS, keyed like STATS ("change the words there and
# nowhere else"); the payload carries the key.


def _rec(w: float, l: float, t: float) -> dict:
    return {"w": int(w), "l": int(l), "t": int(t), "wins": w + 0.5 * t}


def _tie() -> float:
    from .data_loader import league_rule
    return float(league_rule("tiebreaker_rules", "tie_win_value"))


def luck(S: Season, close_margin: float) -> dict:
    """{manager: record, all-play, median, luck, opponents, close weeks}
    over the finished REGULAR-SEASON weeks (the standings' window: LEAGUE_
    RULES race 1; weeks 1-15, 1-21 before 2026-27), every week with all its
    pairs scored."""
    tv = _tie()
    out = {m: {"w": 0, "l": 0, "t": 0, "ap_w": 0, "ap_l": 0, "ap_t": 0, "md_w": 0, "md_l": 0, "md_t": 0,
               "cl_w": 0, "cl_l": 0, "cl_t": 0, "pa": 0.0, "opp": [], "weeks": 0, "ap_exp": 0.0}
           for m in S.managers}
    fin = [S.weeks[w] for w in S.finished_weeks if S.weeks[w].pairs and S.weeks[w].regular]
    avg = {m: statistics.mean([W.scores[m] for W in fin if m in W.scores]) for m in S.managers
           if any(m in W.scores for W in fin)}
    for W in fin:
        sc = {m: round(v, 2) for m, v in W.scores.items()}
        ms = [m for p in W.pairs for m in p]
        if sorted(ms) != sorted(sc):
            raise TeamStatsError(f"{S.season} week {W.week}: scores {sorted(sc)} don't match the pairs {W.pairs}")
        med = statistics.median(sc.values())
        for a, b in W.pairs:
            for m, o in ((a, b), (b, a)):
                x = out[m]
                x["weeks"] += 1
                x["pa"] += sc[o]
                x["opp"].append((W.week, o, sc[o], sc[o] - avg[o]))
                k = "w" if sc[m] > sc[o] else "l" if sc[m] < sc[o] else "t"
                x[k] += 1
                if abs(sc[m] - sc[o]) < close_margin:
                    x["cl_" + k] += 1
                ap = 0.0
                for o2 in ms:
                    if o2 == m:
                        continue
                    k2 = "w" if sc[m] > sc[o2] else "l" if sc[m] < sc[o2] else "t"
                    x["ap_" + k2] += 1
                    ap += 1.0 if k2 == "w" else tv if k2 == "t" else 0.0
                x["ap_exp"] += ap / (len(ms) - 1)
                k3 = "w" if sc[m] > med else "l" if sc[m] < med else "t"
                x["md_" + k3] += 1
    for m, x in out.items():
        x["actual_wins"] = x["w"] + tv * x["t"]
        x["luck"] = x["actual_wins"] - x["ap_exp"]
        x["opp_vs_avg"] = sum(o[3] for o in x["opp"])
        x["schedule_strength"] = statistics.mean([avg[o[1]] for o in x["opp"]]) if x["opp"] else None
    if fin:
        tot = sum(x["luck"] for x in out.values())
        if abs(tot) > 1e-6:
            raise IdentityError(f"{S.season}: luck sums to {tot:.6f}, not 0")
        pairs = sum(len(W.pairs) for W in fin)
        apw = sum(x["ap_w"] + 0.5 * x["ap_t"] for x in out.values())
        n = len(S.managers)
        if abs(apw - len(fin) * n * (n - 1) / 2) > 1e-6:
            raise IdentityError(f"{S.season}: all-play wins {apw} != the season's pairings "
                                f"{len(fin) * n * (n - 1) // 2}")
        if abs(sum(x["actual_wins"] for x in out.values()) - pairs) > 1e-6:
            raise IdentityError(f"{S.season}: actual wins don't sum to the {pairs} matchups")
    return out


def lines(S: Season, root=ROOT) -> dict:
    """This season: against the closing spread, expected wins from the lines,
    points vs the closing projection, biggest upsets; drama from the win-%
    history. An upset won, or a comeback, needs a win chance under 50%; an
    upset lost, or a collapse, one over 50%: a favorite who wins has upset
    nobody (bug hunt E14). None when there is none. {"weeks": [weeks with a closing line], "drama_weeks": [...],
    "by": {manager: {...}}}. A past season returns None."""
    if not S.current:
        return None
    from . import closing_line as CL, winprob_history as WH
    by = {m: {"ats_w": 0, "ats_l": 0, "ats_t": 0, "line_wins": 0.0, "vs_closing": 0.0, "upset_won": None,
              "upset_lost": None, "comeback": None, "collapse": None, "ahead": 0, "runs": 0} for m in S.managers}
    lw, dw = [], []
    for w in S.finished_weeks:
        W = S.weeks[w]
        p = CL.closing_path(root, w)
        if p.is_file():
            blob = json.loads(p.read_text(encoding="utf-8"))
            lw.append(w)
            for ln in blob.get("lines") or []:
                for side, o in (("a", "b"), ("b", "a")):
                    m, opp = ln[f"manager_{side}"], ln[f"manager_{o}"]
                    if m not in W.scores or opp not in W.scores:
                        raise TeamStatsError(f"closing line week {w}: {m} v {opp} isn't a finished matchup")
                    margin = round(W.scores[m] - W.scores[opp], 2)
                    adj = round(margin + float(ln[f"spread_{side}"]), 2)
                    x = by[m]
                    x["ats_" + ("w" if adj > 0 else "l" if adj < 0 else "t")] += 1
                    wp = float(ln[f"win_prob_{side}"]) / 100.0
                    x["line_wins"] += wp
                    x["vs_closing"] += W.scores[m] - float(ln[f"projected_final_{side}"])
                    if margin > 0 and wp < 0.5 and (x["upset_won"] is None or wp < x["upset_won"][1]):
                        x["upset_won"] = (w, wp, opp)
                    if margin < 0 and wp > 0.5 and (x["upset_lost"] is None or wp > x["upset_lost"][1]):
                        x["upset_lost"] = (w, wp, opp)
        runs = WH.read(root, w) if WH.path_for(root, w).is_file() else []
        if runs:
            dw.append(w)
            for run in runs:
                for mu in run.get("matchups") or []:
                    for side in ("a", "b"):
                        m = mu[f"manager_{side}"]
                        wp = float(mu[f"win_prob_{side}"]) / 100.0      # a share, like the closing line's
                        x = by[m]
                        x["runs"] += 1
                        x["ahead"] += int(wp > 0.5)
                        won = W.scores[m] > W.scores[mu[f"manager_{'b' if side == 'a' else 'a'}"]]
                        lost = W.scores[m] < W.scores[mu[f"manager_{'b' if side == 'a' else 'a'}"]]
                        if won and wp < 0.5 and (x["comeback"] is None or wp < x["comeback"][1]):
                            x["comeback"] = (w, wp, run.get("as_of"))
                        if lost and wp > 0.5 and (x["collapse"] is None or wp > x["collapse"][1]):
                            x["collapse"] = (w, wp, run.get("as_of"))
    return {"weeks": lw, "drama_weeks": dw, "by": by}


def _stints(S: Season) -> dict:
    """{(player, manager): [(first day, last day)]}: contiguous runs of days
    on that roster (a day he isn't logged on it ends a run)."""
    days = sorted({r.date for r in S.rows})
    ix = {d: i for i, d in enumerate(days)}
    on: dict = {}
    for r in S.rows:
        on.setdefault((r.player, r.manager), set()).add(ix[r.date])
    out = {}
    for k, s in on.items():
        runs, cur = [], None
        for i in sorted(s):
            if cur and i == cur[1] + 1:
                cur[1] = i
            else:
                cur = [i, i]
                runs.append(cur)
        out[k] = [(days[a], days[b]) for a, b in runs]
    return out


def arrivals(S: Season, root=ROOT) -> dict:
    """{(player, manager, first day): "keeper" | "draft" | "trade" | "pickup"}
    for every stint. The sources the awards' PAR-by-origin reads
    (keeper_history.Inputs: the draft lists and keepers, all_trades.json;
    this season DRAFT_PICKS_CURRENT.json and config/TRADES.json through
    rollup_season_to_history.build_trades): a stint that opens the season
    on a manager who drafted or kept him is "keeper"/"draft"; a stint that
    starts on or after a trade that sent him to that manager is "trade";
    anything else is a pickup."""
    from . import keeper_history as kh
    inp = _inputs(root)
    names = kh.Names([{"player_name": n, "player_id": p} for n, p in
                      sorted({(r.player, None if r.pid in (None, "") else int(r.pid)) for r in S.rows},
                             key=lambda t: (t[0], t[1] or 0))])
    picks = {}
    for p in inp.picks.get(S.season) or []:
        n = names.canon(p["player_name"], p.get("player_key")) or p["player_name"]
        picks[(n, p["manager"])] = "keeper" if p.get("is_keeper") else "draft"
    trades = []
    for t in _trades(S, root, inp):
        for mv in t.get("players") or []:
            n = names.canon(mv["player_name"]) or mv["player_name"]
            trades.append((n, mv["to_manager"], str(t["date"])[:10]))
    first = min(r.date for r in S.rows)
    out = {}
    for (n, m), runs in _stints(S).items():
        tds = sorted(td for tn, tm, td in trades if tn == n and tm == m)
        for i, (a, _b) in enumerate(runs):
            got = "pickup"
            prior = [td for td in tds if td <= a]
            if a == first and (n, m) in picks:
                got = picks[(n, m)]
            elif prior and not any(runs[j][0] >= prior[-1] for j in range(i)):
                got = "trade"                        # the first stint after the trade that sent him here
            out[(n, m, a)] = got
    return out


_INPUTS: dict = {}


def _inputs(root=ROOT):
    key = str(Path(root).resolve())
    if key not in _INPUTS:
        from . import keeper_history as kh
        _INPUTS[key] = kh.Inputs.load(root)
    return _INPUTS[key]


def _trades(S: Season, root, inp) -> list:
    if not S.current:
        return [t for t in inp.trades if t.get("season") == S.season]
    import sys as _sys
    _sys.path.insert(0, str(Path(root) / "scripts"))
    import rollup_season_to_history as R
    from .data_loader import _LEAGUE_CONFIG
    p = Path(root) / "config" / "TRADES.json"
    cfg = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    return list(R.build_trades(S.season, cfg, _LEAGUE_CONFIG) or [])


def category_points(c: dict, v: dict) -> dict:
    """One category line ({category: count}, player_actuals' cats.order)
    as fantasy points by category ({category: points per count},
    cats.values), with FGM/FGA and FTM/FTA as makes and misses (a make:
    its value plus its attempt's; a miss: the attempt's). Its values add to
    the line's points. Team > Stats' By category and the box score's
    "Where it's being won" (BX1) both read it."""
    return {
        "PTS": c["PTS"] * v["PTS"], "REB": c["REB"] * v["REB"], "AST": c["AST"] * v["AST"],
        "ST": c["ST"] * v["ST"], "BLK": c["BLK"] * v["BLK"], "3PTM": c["3PTM"] * v["3PTM"],
        "TO": c["TO"] * v["TO"],
        "FG makes": c["FGM"] * (v["FGM"] + v["FGA"]), "FG misses": (c["FGA"] - c["FGM"]) * v["FGA"],
        "FT makes": c["FTM"] * (v["FTM"] + v["FTA"]), "FT misses": (c["FTA"] - c["FTM"]) * v["FTA"],
    }


def categories(S: Season, root=ROOT) -> Optional[dict]:
    """This season: {manager: {category: points}} from player_actuals.json's
    cat_days on started days he played, in this league's scoring, with
    FGM/FGA and FTM/FTA as makes and misses (a make: its value plus its
    attempt's; a miss: the attempt's). None for a past season. A started
    game with no category line RAISES."""
    if not S.current:
        return None
    from . import player_actuals as pa
    from .data_loader import PlayerIndex
    blob = pa.load(root)
    order, vals = blob["cats"]["order"], blob["cats"]["values"]
    v = dict(zip(order, vals))
    idx = PlayerIndex()
    for rec in (blob.get("players") or {}).values():
        idx[rec["name"]] = rec
    out = {m: {} for m in S.managers}
    miss = []
    for r in S.rows:
        if not (r.starter and r.appeared):
            continue
        rec = idx.get(r.player)
        line = None if rec is None else (rec.get("cat_days") or {}).get(r.date)
        if line is None:
            miss.append(f"{r.date} {r.player}")
            continue
        pts = category_points(dict(zip(order, line)), v)
        for k, x in pts.items():
            out[r.manager][k] = out[r.manager].get(k, 0.0) + x
    if miss:
        raise TeamStatsError(f"{S.season}: started games with no category line in player_actuals.json: "
                             f"{len(miss)} ({miss[:3]})")
    return out


def potw(season: str, root=ROOT) -> Optional[dict]:
    p = Path(root) / "config" / "POTW_HISTORY.json"
    if not p.is_file():
        return None
    s = (json.loads(p.read_text(encoding="utf-8")).get("seasons") or {}).get(season)
    if s is None:
        return None
    out: dict = {}
    for e in s:
        out[e["manager"]] = out.get(e["manager"], 0) + 1
    return out


def il_slots_available(S: Season, rows_by_day: dict) -> Optional[dict]:
    """{manager: IL slot-days available} where the slot count is recorded:
    2026-27 (league_structure.il_slots) and 2025-26 (2 IL + 2 IL+ through
    week 15, 2 IL from week 16: LEAGUE_RULES "Roster slots"). None before."""
    from .data_loader import league_rule
    if S.current:
        n = lambda wk: int(league_rule("league_structure", "il_slots"))
    elif S.season == "2025-26":
        n = lambda wk: 4 if wk <= 15 else 2
    else:
        return None
    out: dict = {}
    for (m, d), rows in rows_by_day.items():
        out[m] = out.get(m, 0) + n(rows[0].week)
    return out


def season_stats(S: Season, root=ROOT, *, projection: Optional[Callable] = None) -> dict:
    """Every stat for every manager this season: {"season", "values":
    {manager: {key: value}}, "detail": {manager: {...}}, "support": {key:
    None or the reason}, "notes": [...], "weekly": {manager: [{week, points,
    partial, starts}]}, "league_weekly": [...]} -- numbers only; ranks and
    league averages by rank_all(), the formatting by hub_v2/team_stats_parts.
    projection: player -> projected FPPG for vs projection (this season;
    weekly_stats.projection_baseline over the season's data when None)."""
    cfg = config()
    C = counts(S, keep_days=True)
    L = luck(S, float(cfg["close_week_margin"]))
    LN = lines(S, root)
    CAT = categories(S, root)
    PW = potw(S.season, root)
    D = S.by_day()
    ILA = il_slots_available(S, D["by"])
    arr = arrivals(S, root)
    stints = _stints(S)
    last_day = max(r.date for r in S.rows)
    fin = S.finished_weeks
    support = {}
    # PF1: starts lost to positions reads each bench player's positions; a season whose logs lack
    # them for a bench game that scored can't support it (every season 2017-18 on has them, 12-07)
    nopos = any(r.bench and r.appeared and (r.fp or 0) > 0 and not r.positions for r in S.rows)
    for st in STATS:
        why = None
        if st.scope == "current" and not S.current:
            why = st.why_not
        elif st.key == "lost_to_positions" and nopos:
            why = NO_POSITIONS
        elif st.scope == "il_shape" and ILA is None:
            why = st.why_not
        elif st.scope == "potw" and PW is None:
            why = st.why_not
        elif st.key in ("ats_record", "line_wins", "vs_closing") and LN is not None and not LN["weeks"]:
            why = "no finished week with a closing line yet"
        elif st.key == "time_ahead" and LN is not None and not LN["drama_weeks"]:
            why = "no finished week with a win-% history yet"
        support[st.key] = why
    support["by_category"] = None if CAT is not None else NO_CATS
    support["drama"] = None if (LN is not None and LN["drama_weeks"]) else NO_WINPROB if LN is None else \
        "no finished week with a win-% history yet"
    if S.current and projection is None:
        from .weekly_stats import projection_baseline
        projection = lambda n: projection_baseline(S.data, n)   # noqa: E731
    values, detail, weekly = {}, {}, {}
    lg_s = statistics.mean([C[m]["total"].starts for m in S.managers]) if C else 0
    lg_p = statistics.mean([C[m]["total"].starter_points for m in S.managers]) if C else 0
    lg_pps = lg_p / lg_s if lg_s else 0
    for m in S.managers:
        c = C[m]["total"]
        x, lk = {}, L[m]
        sc = [S.weeks[w].scores[m] for w in fin if m in S.weeks[w].scores]
        x["points_for"] = round(sum(sc), 2)
        pa = [S.weeks[w].scores[o] for w in fin for a, b in S.weeks[w].pairs if m in (a, b)
              for o in ((b,) if m == a else (a,))]
        x["points_against"] = round(sum(pa), 2)
        x["avg_week"] = statistics.mean(sc) if sc else None
        x["median_week"] = statistics.median(sc) if sc else None
        bw = max(((S.weeks[w].scores[m], w) for w in fin if m in S.weeks[w].scores), default=None)
        ww = min(((S.weeks[w].scores[m], w) for w in fin if m in S.weeks[w].scores), default=None)
        x["best_week"] = bw[0] if bw else None
        x["worst_week"] = ww[0] if ww else None
        x["consistency"] = statistics.pstdev(sc) if len(sc) > 1 else None
        x["starter_points"] = round(c.starter_points, 2)
        x["points_per_start"] = c.points_per_start
        x["more_starts"] = (c.starts - lg_s) * lg_pps
        x["better_starts"] = c.starts * ((c.points_per_start or 0) - lg_pps)
        if S.current:
            st = [{"player_name": r.player, "fantasy_points": r.fp} for r in S.rows
                  if r.manager == m and r.starter and r.appeared]
            a, p, pct = vs_projection(st, projection)
            x["vs_projection"] = pct / 100 - 1 if p > 0 else None
        else:
            x["vs_projection"] = None
        by_p: dict = {}
        for r in S.rows:
            if r.manager == m and r.starter and r.appeared:
                by_p[r.player] = by_p.get(r.player, 0.0) + r.fp
        top = sorted(by_p.items(), key=lambda kv: -kv[1])
        x["top_heavy"] = sum(v for _n, v in top[:3]) / c.starter_points if c.starter_points > 0 else None
        # lineups
        x["starts"] = c.starts
        # S7: starts in the finished weeks / those weeks (the weeks this module counts; a 14-day week is one)
        x["starts_per_week"] = (sum(C[m]["weeks"].get(w, Counts()).starts for w in fin) / len(fin)) if fin else None
        x["start_rate"] = c.start_rate
        x["seats_filled"] = c.seats_filled_rate
        x["blunders"] = c.blunders
        x["blunder_points"] = round(c.blunder_points, 2)
        x["dead_starts"] = c.dead_starts
        x["bench_games"] = c.bench_games
        x["overflow"] = c.overflow
        x["lost_to_positions"] = c.overflow_position          # PF1
        x["bench_points"] = round(c.bench_points, 2)
        x["potential_gain"] = round(c.potential_gain, 2)
        lcl = []
        for w in fin:
            W = S.weeks[w]
            for a, b in W.pairs:
                if m in (a, b):
                    o = b if m == a else a
                    lost_by = W.scores[o] - W.scores[m]
                    pg = C[m]["weeks"].get(w, Counts()).potential_gain
                    if lost_by > 0 and pg >= lost_by:
                        lcl.append((w, round(lost_by, 2), round(pg, 2)))
        x["lineup_cost_losses"] = len(lcl)
        # health
        x["starts_lost"] = c.starts_lost
        x["points_lost"] = round(c.points_lost, 2)
        x["missed_games"] = c.missed_games
        x["il_games"] = c.il_games
        x["il_played"] = c.il_played
        x["games_out"] = c.games_out
        x["out_rate"] = c.out_rate
        ild = sum(1 for (mm, _d), rows in D["by"].items() if mm == m for r in rows if r.il)
        x["il_slot_days"] = ild
        x["il_slot_share"] = ild / ILA[m] if ILA and ILA.get(m) else None
        cost = who_it_cost(C[m]["days"], {d: D["by"][(m, d)] for d, _c, _det in C[m]["days"]})
        absn = _absences(S, m)
        # roster
        pk = [(k, v) for k, v in arr.items() if k[1] == m and v == "pickup"]
        pk_pts = 0.0
        share = {"keeper": 0.0, "draft": 0.0, "pickup": 0.0, "trade": 0.0}
        stint_of = {}
        for (n, mm, a), how in arr.items():
            if mm == m:
                for s0, s1 in stints[(n, mm)]:
                    if s0 == a:
                        stint_of.setdefault(n, []).append((s0, s1, how))
        for r in S.rows:
            if r.manager == m and r.starter and r.appeared:
                how = next(h for s0, s1, h in stint_of[r.player] if s0 <= r.date <= s1)
                share[how] += r.fp
                if how == "pickup":
                    pk_pts += r.fp
        x["pickups"] = len(pk)
        x["points_per_pickup"] = pk_pts / len(pk) if pk else None
        x["pickups_stuck"] = sum(1 for (n, mm, a), how in pk if any(s1 == last_day for s0, s1 in stints[(n, mm)]
                                                                  if s0 == a))
        x["players_used"] = len(by_p)
        x["players_rostered"] = len({n for (n, mm) in stints if mm == m})
        for k in ("keeper", "draft", "pickup", "trade"):
            x["share_" + {"keeper": "keepers", "draft": "draft", "pickup": "pickups", "trade": "trades"}[k]] = \
                share[k] / c.starter_points if c.starter_points > 0 else None
        x["potw_wins"] = (PW or {}).get(m, 0) if PW is not None else None
        # luck
        x["record"] = _rec(lk["w"], lk["l"], lk["t"])
        x["all_play"] = _rec(lk["ap_w"], lk["ap_l"], lk["ap_t"])
        x["median_record"] = _rec(lk["md_w"], lk["md_l"], lk["md_t"])
        x["all_play_wins"] = lk["ap_exp"]
        x["luck"] = lk["luck"]
        x["opp_vs_avg"] = lk["opp_vs_avg"]
        x["schedule_strength"] = lk["schedule_strength"]
        x["close_record"] = _rec(lk["cl_w"], lk["cl_l"], lk["cl_t"])
        if LN is not None:
            y = LN["by"][m]
            have = bool(LN["weeks"])
            x["ats_record"] = _rec(y["ats_w"], y["ats_l"], y["ats_t"]) if have else None
            x["line_wins"] = y["line_wins"] if have else None
            x["vs_closing"] = y["vs_closing"] if have else None
            x["time_ahead"] = y["ahead"] / y["runs"] if y["runs"] else None
        else:
            for k in ("ats_record", "line_wins", "vs_closing", "time_ahead"):
                x[k] = None
        values[m] = x
        top_games = sorted(((r.fp, r.player, r.date) for r in S.rows
                            if r.manager == m and r.starter and r.appeared), reverse=True)
        starts_by = {}
        for r in S.rows:
            if r.manager == m and r.starter and r.appeared:
                starts_by[r.player] = starts_by.get(r.player, 0) + 1
        pos: dict = {}
        from .data_loader import classify_position_group
        for r in S.rows:
            if r.manager == m and r.starter and r.appeared:
                g = classify_position_group(r.pos_str)
                e = pos.setdefault(g, {"points": 0.0, "starts": 0})
                e["points"] += r.fp
                e["starts"] += 1
        dow: dict = {}
        for (mm, d), rows in D["by"].items():
            if mm != m:
                continue
            from datetime import date as _date
            k = _date.fromisoformat(d).weekday()
            e = dow.setdefault(k, [0.0, 0])
            e[0] += sum(r.fp for r in rows if r.starter and r.appeared)
            e[1] += 1
        detail[m] = {
            "best_week": bw[1] if bw else None, "worst_week": ww[1] if ww else None,
            "lineup_cost_losses": lcl,
            "who_it_cost": sorted(({"player": n, **{k: (round(v, 2) if isinstance(v, float) else v)
                                                     for k, v in e.items()}} for n, e in cost.items()),
                                  key=lambda e: (-e["points"], -e["il_games"], e["player"])),
            "longest_absence": absn,
            "positions": {g: {"points": round(e["points"], 2), "starts": e["starts"],
                              "points_per_start": e["points"] / e["starts"] if e["starts"] else None,
                              "share": e["points"] / c.starter_points if c.starter_points > 0 else None}
                          for g, e in sorted(pos.items())},
            "categories": None if CAT is None else
            {k: {"points": round(v, 2), "share": v / sum(CAT[m].values()) if sum(CAT[m].values()) else None}
             for k, v in CAT[m].items()},
            "by_weekday": {("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[k]: e[0] / e[1]
                           for k, e in sorted(dow.items())},
            "top_points": [{"player": n, "points": round(v, 2)} for n, v in top[:5]],
            "most_starts": sorted(({"player": n, "starts": v} for n, v in starts_by.items()),
                                  key=lambda e: (-e["starts"], e["player"]))[:5],
            "best_game": ({"player": top_games[0][1], "points": top_games[0][0], "date": top_games[0][2]}
                          if top_games else None),
            "opponents": [{"week": w, "opp": o, "score": s, "vs_avg": round(d, 2)} for w, o, s, d in lk["opp"]],
            "lines": None if LN is None else {k: LN["by"][m][k] for k in ("upset_won", "upset_lost", "comeback",
                                                                         "collapse")},
            "unvalued_missed": c.unvalued_missed, "zero_starts": c.zero_starts, "bench_zero": c.bench_zero,
            "counts": c.to_dict(),
        }
        weekly[m] = [{"week": w, "points": round(S.weeks[w].scores[m], 2) if S.weeks[w].finished else
                      round(C[m]["weeks"][w].starter_points, 2),
                      "partial": not S.weeks[w].finished, "starts": C[m]["weeks"][w].starts}
                     for w in sorted(C[m]["weeks"])]
    notes = []
    if S.missing_days:
        notes.append("days with no log rows: " + "; ".join(f"week {w}: {', '.join(v)}"
                                                             for w, v in sorted(S.missing_days.items())))
    if not S.current:
        notes.append("missed games: the log marks a game that scored exactly 0.0 as missed (rollup_season_to_"
                     "history), so before 2026-27 a real 0.0 game counts as missed")
    if S.pending:
        notes.append(f"{len(S.pending)} game(s) not logged yet (not counted)")
    if LN is not None:
        notes.append(f"closing lines for weeks {LN['weeks'] or 'none'}; win-% history for weeks "
                     f"{LN['drama_weeks'] or 'none'}")
    notes.append("points lost: " + S.value_note)
    return {"season": S.season, "current": S.current, "managers": list(S.managers), "values": values,
            "detail": detail, "support": support, "notes": notes, "weekly": weekly,
            "finished_weeks": list(fin), "last_day": last_day, "weeks_logged": sorted({r.week for r in S.rows}),
            # RK1: the record book's counts by week (season_records, week_records), and the season's last week
            "by_week": {m: {w: {k: getattr(c, k) for k in WEEK_COUNTS} for w, c in C[m]["weeks"].items()}
                        for m in S.managers},
            "last_week": max(S.weeks), "regular_weeks": sum(1 for w in fin if S.weeks[w].regular)}


def who_it_cost(days: list, rows_by_day: dict) -> dict:
    """{player: {"missed", "starts_lost", "points", "il_games", "dead", "over", "empty"}} over
    one manager's days (counts' keep_days: [(date, Counts, detail)]) and that
    manager's rows by date: the "who it cost" list (Team > Stats' Health and
    the matchup box score, BX1). missed: his missed games (valued or not);
    starts_lost: those he'd have started; dead: those he was seated for
    (a dead start); il_games: his games in an IL slot. points: his points
    lost -- his share of a day's points lost is not separable when two miss
    the same day, so each player's own marginal (the day's best lineup with
    only him back, minus the day's best without any missed player) is what
    the list shows. over: the players who played and would have sat in that
    marginal lineup (who he'd have started over; Nick 12-11), in order met;
    empty: his starts where nobody would have sat (his seat went empty). The players' points can therefore add to more (or less)
    than the team's points lost when two miss one day."""
    def blank():
        return {"missed": 0, "starts_lost": 0, "points": 0.0, "il_games": 0, "dead": 0, "over": [], "empty": 0}
    cost: dict = {}
    for d, _c, det in days:
        for n, v, src, seated in det["lost"]:
            e = cost.setdefault(n, blank())
            e["missed"] += 1
            e["starts_lost"] += int(seated)
        for n in det["il"]:
            cost.setdefault(n, blank())["il_games"] += 1
        for n, _src in det["unvalued"]:
            cost.setdefault(n, blank())["missed"] += 1
        rows = rows_by_day[d]
        for r in rows:
            if r.starter and r.had_game and r.is_injured:
                cost.setdefault(r.player, blank())["dead"] += 1
        if not det["lost"]:
            continue
        played = [(("P", r.player), r.positions, r.fp) for r in rows if not r.il and r.appeared]
        base, s0 = best_lineup(played)
        for n, v, src, seated in det["lost"]:
            if not seated:
                continue
            r0 = next(r for r in rows if r.player == n)
            tot, s2 = best_lineup(played + [(("M", n), r0.positions, v)])
            cost[n]["points"] += tot - base
            # Nick 12-11: who he'd have started over (the starters his own marginal lineup sits);
            # nobody sat means his seat went empty that day
            if not (s0 - s2):
                cost[n]["empty"] += 1
            for k in sorted(s0 - s2, key=lambda k: k[1]):
                if k[1] not in cost[n]["over"]:
                    cost[n]["over"].append(k[1])
    return cost


def _absences(S: Season, m: str) -> Optional[dict]:
    """His longest run of his team's games sat out (missed or in an IL slot)
    while on this roster: {"player", "games", "from", "to"}."""
    best = None
    runs: dict = {}
    for r in S.rows:
        if r.manager != m or not r.had_game:
            continue
        out = r.il or r.is_injured
        cur = runs.get(r.player)
        if out:
            if cur is None:
                cur = runs[r.player] = {"player": r.player, "games": 0, "from": r.date, "to": r.date}
            cur["games"] += 1
            cur["to"] = r.date
            if best is None or cur["games"] > best["games"]:
                best = dict(cur)
        else:
            runs.pop(r.player, None)
    return best


def rank_all(stats: dict) -> dict:
    """{manager: {key: {"value", "rank", "league_avg"}}} for every ranked
    stat (better set): ties share a rank (1, 1, 3); the league average is the
    mean of the four teams' values. A record ranks on its wins."""
    out = {m: {} for m in stats["managers"]}
    for st in STATS:
        vals = {}
        for m in stats["managers"]:
            v = stats["values"][m].get(st.key)
            if isinstance(v, dict):
                v = v.get("wins")
            vals[m] = v
        rk = rank_values(vals, st.better)
        for m in stats["managers"]:
            out[m][st.key] = {"value": stats["values"][m].get(st.key), **rk[m]}
    return out


def rank_values(vals: dict, better: Optional[str]) -> dict:
    """{key: {"rank", "league_avg"}} for one stat's values {key: number or
    None}: ties share a rank (1, 1, 3); no rank without a direction or when a
    value is missing; the league average is the mean of all the values (None
    when one is missing). The one ranking rule (rank_all; TS2's today's-roster
    rows and title odds call it too)."""
    ok = {k: v for k, v in vals.items() if v is not None}
    full = bool(ok) and len(ok) == len(vals)
    avg = statistics.mean(ok.values()) if full else None
    out = {}
    for k, v in vals.items():
        r = None
        if better and v is not None and full:
            key = (lambda u: -u) if better == "higher" else (lambda u: u)
            r = 1 + sum(1 for u in ok.values() if key(u) < key(v) - 1e-9)
        out[k] = {"rank": r, "league_avg": avg}
    return out


def support_table(all_stats: dict) -> dict:
    """{season: {stat key: None (computed) or the reason}} for the result's
    season x stat table."""
    return {s: dict(v["support"]) for s, v in all_stats.items()}


# =============================================================================
# History > Records: single-season bests and worsts (TS2 draws them)
# =============================================================================

# (stat, the list's key, name, "max" / "min", what the list takes, its weeks). RK1 (Nick's rule, 12-21):
#   "count"  a total: every finished season, and this one as it runs
#   "final"  a rate, an average or a balance: a season only once it's over
# weeks: "all" (every logged week) or "regular" (the regular season's: the standings' window)
SEASON_RECORDS = (
    ("points_lost", "points_lost", "Most points lost in a season", "max", "count", "all"),
    ("starts_lost", "starts_lost", "Most starts lost in a season", "max", "count", "all"),
    ("missed_games", "missed_games", "Most missed games in a season", "max", "count", "all"),
    ("games_out", "games_out", "Most games out in a season", "max", "count", "all"),
    ("out_rate", "out_rate", "Highest out rate in a season", "max", "final", "all"),
    ("blunders", "blunders", "Most blunders in a season", "max", "count", "all"),
    ("blunder_points", "blunder_points", "Most blunder points in a season", "max", "count", "all"),
    ("dead_starts", "dead_starts", "Most dead starts in a season", "max", "count", "all"),
    ("start_rate", "start_rate", "Best start rate in a season", "max", "final", "all"),
    ("seats_filled", "seats_filled", "Most seats filled in a season", "max", "final", "all"),
    ("points_per_start", "points_per_start", "Most points per start in a season", "max", "final", "all"),
    ("luck", "luck", "Luckiest season (wins above all-play)", "max", "final", "regular"),
    ("luck", "luck_low", "Unluckiest season (wins below all-play)", "min", "final", "regular"),
    ("opp_vs_avg", "opp_vs_avg", "Toughest opponents (points above their average)", "max", "final", "regular"),
    ("consistency", "consistency", "Steadiest season (lowest weekly SD)", "min", "final", "all"),
)
# what season_stats keeps by week: every "count" stat above
WEEK_COUNTS = ("points_lost", "starts_lost", "missed_games", "games_out", "blunders", "blunder_points", "dead_starts")


def _over(st: dict, through: Optional[int]) -> bool:
    """A finished season: a past one, or this one once its last week is recorded."""
    return not st["current"] or (through is not None and through >= st["last_week"])


def season_records(all_stats: dict, top: int = 10, through: Optional[int] = None) -> list:
    """[{"key", "list", "name", "take", "rows": [{"season", "manager",
    "value", "final", "weeks"}]}]: each record's top N manager-seasons across
    every season computed. through: the latest recorded week: this season
    counts up to it (None: this season is left out). A "final" list takes this
    season only when that week is its last. weeks: how many the value covers."""
    out = []
    for key, lst, name, how, take, span in SEASON_RECORDS:
        rows = []
        for s, st in all_stats.items():
            over = _over(st, through)
            if not over and (take == "final" or not through):
                continue
            for m in st["managers"]:
                if over:
                    v = st["values"][m].get(key)
                    n = st["regular_weeks"] if span == "regular" else len(st["weeks_logged"])
                else:
                    ws = [w for w in st["by_week"][m] if w <= through]
                    v, n = (round(sum(st["by_week"][m][w][key] for w in ws), 2) if ws else None), len(ws)
                if v is not None and st["support"].get(key) is None:
                    rows.append({"season": s, "manager": m, "value": v, "final": over, "weeks": n})
        rows.sort(key=lambda r: (-r["value"] if how == "max" else r["value"], r["season"], r["manager"]))
        out.append({"key": key, "list": lst, "name": name, "take": take, "rows": rows[:top]})
    return out


def week_records(all_stats: dict, key: str, top: int = 10, through: Optional[int] = None) -> list:
    """[{"season", "manager", "week", "value", "points"}]: one count's top N
    manager-weeks (RK1: blunders), every season; this season's recorded weeks
    only. points: that week's blunder points. A tie keeps the earlier week."""
    rows = []
    for s, st in all_stats.items():
        for m, wk in st["by_week"].items():
            for w, c in wk.items():
                if (not st["current"] or (through and w <= through)) and c[key]:
                    rows.append({"season": s, "manager": m, "week": w, "value": c[key], "points": c["blunder_points"]})
    rows.sort(key=lambda r: (-r["value"], r["season"], r["week"], r["manager"]))
    return rows[:top]


def all_seasons(root=ROOT, data=None) -> dict:
    """{season: season_stats} for every season the logs allow."""
    from .data_loader import CURRENT_SEASON
    out = {}
    for s in seasons(root):
        S = load_season(s, root, data if s == CURRENT_SEASON else None)
        out[s] = season_stats(S, root)
    return out


# =============================================================================
# the newsletter's week (weekly_stats, report_builder, update_leaguehistory)
# =============================================================================

def season_from_data(data) -> Season:
    """This season's rows from a FantasyData's LINEUPS and PLAYERLOG, without
    weeks or values (the weekly counts need neither). Cached on `data` for
    the frames it was built from."""
    from .data_loader import CURRENT_SEASON
    key = (id(data.lineups), id(data.playerlog))
    hit = getattr(data, "_team_stats_season", None)
    if hit is not None and hit[0] == key:
        return hit[1]
    rows, pending = rows_from_frames(data.lineups, data.playerlog, CURRENT_SEASON)
    S = Season(CURRENT_SEASON, True, rows, {}, 0, sorted({r.manager for r in rows}), pending, {}, data=data)
    try:
        data._team_stats_season = (key, S)
    except AttributeError:
        pass
    return S


def week_counts(data, week: int) -> dict:
    """{manager: {"total": Counts, "weeks": {week: Counts}, "days": [(date,
    Counts, detail)]}} for one week of this season (no starts lost, no swaps:
    the what-if prices those)."""
    S = season_from_data(data)
    key = ("week", int(week))
    cache = getattr(data, "_team_stats_weeks", None)
    if cache is None or cache[0] is not S:
        cache = (S, {})
        try:
            data._team_stats_weeks = cache
        except AttributeError:
            pass
    if key not in cache[1]:
        cache[1][key] = counts(S, weeks=[week], starts_lost=False, swaps=False, keep_days=True)
    return cache[1][key]


def missed_breakdown(days: list) -> list:
    """[{"player", "games", "dates"}] from week_counts' days: each player's
    missed games (non-IL), most first, then by name."""
    by: dict = {}
    for d, _c, det in days:
        for n in det["missed"]:
            by.setdefault(n, []).append(d)
    out = [{"player": n, "games": len(ds), "dates": ds} for n, ds in sorted(by.items())]
    out.sort(key=lambda x: x["games"], reverse=True)
    return out


def season_health(data) -> dict:
    """{manager: missed games, IL games, games out, roster games, out rate,
    the players behind each} over this season's logged weeks: the
    newsletter's season health block (was "season injury burden")."""
    S = season_from_data(data)
    C = counts(S, starts_lost=False, swaps=False, keep_days=True)
    import pandas as pd

    def ranked(names: list, head: Optional[int] = None) -> list:
        # the order the season block has always printed: pandas' groupby
        # (by name) then sort_values by games, highest first
        if not names:
            return []
        t = (pd.DataFrame({"player_name": names}).groupby("player_name").size()
             .reset_index(name="games").sort_values("games", ascending=False))
        if head is not None:
            t = t.head(head)
        return [{"player": r["player_name"], "games": int(r["games"])} for _, r in t.iterrows()]

    out = {}
    for m in sorted(C):
        c = C[m]["total"]
        il_names, missed_names = [], []
        for _d, _c, det in C[m]["days"]:
            il_names += det["il"]
            missed_names += det["missed"]
        out[m] = {"missed_games": c.missed_games, "il_games": c.il_games, "il_played": c.il_played,
                  "games_out": c.games_out,
                  "roster_games": c.roster_games, "all_games": c.roster_games + c.il_games,
                  "out_rate": c.out_rate, "missed_rate": (c.missed_games / c.roster_games if c.roster_games
                                                          else None),
                  "top_missed": ranked(missed_names, 5), "il_players": ranked(il_names)}
    return out


# =============================================================================
# seats filled over the league log's rows (the Lineup manager of the year)
# =============================================================================

def seats_filled(rows: Iterable[dict]) -> dict:
    """{manager: {"filled", "slots", "days"}} over league-log rows (keeper_
    history / HISTORICAL_PLAYERLOG shape): on every day with an NBA game (a
    day on which any of these rows' players had a game), the seats (10)
    holding a starter whose team played, hurt or not. The same count as
    Counts.seats_filled (starts + dead starts on an NBA day): the log's
    `started` is the starter seat (rollup_season_to_history: 76,098 of 76,098
    rows). RAISES TeamStatsError on a day with more starters than seats.
    manager_awards' Lineup manager of the year reads this."""
    rows = list(rows)
    nba_days = {r["date"] for r in rows if r.get("had_game")}
    by: dict = {}
    for r in rows:
        by.setdefault((r["manager"], r["date"]), []).append(r)
    out: dict = {}
    for (m, d), rs in sorted(by.items()):
        st = [r for r in rs if r["started"] and r.get("slot") not in IL_SLOTS]
        if len(st) > SEATS:
            raise TeamStatsError(f"{m} {d}: {len(st)} starts but the seats hold {SEATS}")
        if d not in nba_days:
            continue
        x = out.setdefault(m, {"filled": 0, "slots": 0, "days": 0})
        x["filled"] += sum(1 for r in st if r.get("had_game"))
        x["slots"] += SEATS
        x["days"] += 1
    return out


# =============================================================================
# an archived stats report (before TS1), read under the new names
# =============================================================================

# output/stats_report_weekN.json is state: a report written before TS1 keeps
# its old keys on disk. format_stats_report reads every report through
# upgrade_report, so an archived week formats as it did, in the new words.
REPORT_KEYS = {
    "season_injury_burden.*": {
        "non_il_injury_games": "missed_games", "non_il_injury_burden_pct": "missed_rate_pct",
        "total_non_il_games": "roster_games", "top_non_il_injured": "top_missed",
        "total_injury_burden_pct": "out_rate_pct", "total_injury_games": "games_out",
        "total_scheduled_games": "all_games", "il_injury_games": "il_games"},
    "matchup_summaries[].stats_a|stats_b": {
        "efficiency_pct": "vs_projection_pct", "games_lost_to_injury": "missed_games",
        "injury_breakdown": "missed_breakdown"},
    "report_cards[]": {
        "efficiency_pct": "vs_projection_pct", "team_efficiency_pct": "vs_projection",
        "efficiency_score": "vs_projection_score", "games_left_on_bench": "bench_games",
        "games_lost_to_injury": "missed_games", "injury_breakdown": "missed_breakdown",
        "scheduled_games": "roster_games", "scheduled_games_league_avg": "roster_games_league_avg",
        "scheduled_games_z_score": "roster_games_z_score", "scheduled_games_adjustment": "roster_games_adjustment",
        "total_starter_games": "starts"},
    "team_stats[]": {
        "games_played": "starts", "team_fppg": "points_per_start", "scheduled_games": "roster_games",
        "games_lost_to_injury": "missed_games", "games_left_on_bench": "bench_games",
        "efficiency_pct": "vs_projection_pct"},
    "player_of_week.winner|honorable_mentions[]": {"efficiency_pct": "vs_projection", "efficiency_contribution": "team_share"},
    "bench_report.managers.*": {"bench_gp": "bench_games", "bench_fp": "bench_points",
                                "bench_fp_per_week": "bench_points_per_week"},
}


def _rename(d, keys: dict) -> None:
    if isinstance(d, dict):
        for old, new in keys.items():
            if old in d and new not in d:
                d[new] = d.pop(old)


def upgrade_report(report: dict) -> dict:
    """The same report dict, its pre-TS1 keys renamed in place (REPORT_KEYS);
    a TS1 report passes through unchanged."""
    if "season_injury_burden" in report and "season_health" not in report:
        sh = report.pop("season_injury_burden") or {}
        for v in sh.values():
            _rename(v, REPORT_KEYS["season_injury_burden.*"])
        report["season_health"] = sh
    for mu in report.get("matchup_summaries") or []:
        for side in ("stats_a", "stats_b"):
            _rename(mu.get(side), REPORT_KEYS["matchup_summaries[].stats_a|stats_b"])
    for rc in report.get("report_cards") or []:
        _rename(rc, REPORT_KEYS["report_cards[]"])
    for t in report.get("team_stats") or []:
        _rename(t, REPORT_KEYS["team_stats[]"])
    pw = report.get("player_of_week")
    if isinstance(pw, dict):
        _rename(pw.get("winner"), REPORT_KEYS["player_of_week.winner|honorable_mentions[]"])
        for c in pw.get("honorable_mentions") or []:
            _rename(c, REPORT_KEYS["player_of_week.winner|honorable_mentions[]"])
    for v in ((report.get("bench_report") or {}).get("managers") or {}).values():
        _rename(v, REPORT_KEYS["bench_report.managers.*"])
    return report
