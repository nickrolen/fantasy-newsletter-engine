"""
record_book.py -- the hub's record book (RK1, 12-21; claude/HANDOFF_RK1_THE_
RECORD_BOOK_2026-12-21.md): what League > History > Records lists, which lists
are computed here, and what is new this week.

Nick, 12-21: "we have the data for a robust and deep record book, why not
provide one"; of the card on top: "It should include anything to break a top
10, not just only include fully broken records."

THE LAYOUT is CARDS: six sections, each a few cards, each card its lists in
order. LISTS says what each list is called and its KIND:
    week      an entry has a week on it: new when that week is the latest
              recorded one
    running   a total that grows (a season's, a career's): this season counts
              as it runs ("so far"); an entry is new when its holder was not
              in the top 10 the week before, or has just reached #1
    final     a "fewest", a "worst", a rate or an average, and the draft
              lists: a season enters only once it is over, and is new then
    average   a career average: shown, never new (it would flicker)
    past      the awards' measures over past seasons (AWARDS_PAST)

WHERE A LIST COMES FROM
    config/RECORDS.json   (state, read only) every list stored correctly:
                          the newsletter and the player cards read the same
    compute()             the lists RECORDS lacks or has wrong. The
                          definitions are the record writer's own functions
                          (scripts/backfill_player_records), called on the
                          league log; none is copied here
    team_stats            the season counts and one-week blunders
                          (team_stats.season_records, week_records; joined by
                          hub_v2/team_stats_parts.add_history_group)

"The week before" is the same functions run on the log without the last
recorded week: RECORDS keeps no earlier copy.

NOTHING HERE IS WRITTEN. A list that fails is left out and named (compute's
"errors", the records' "skipped"); the rest of the page stands.
"""

from __future__ import annotations

import contextlib
import io
from collections import defaultdict
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

ROOT = Path(__file__).resolve().parent.parent
TOP = 10
WORST_MIN_MINUTES = 20          # Nick, 12-21: "keep worst player game, but put a 20 minute floor on it"
GARBAGE_UNDER = 15              # a garbage-time start scores under this
GARBAGE_MIN_STARTS = 30         # proposed (RK1 decision): the record book's own season minimum (MIN_GP_FPPG)
CAREER_MIN_GAMES = 150          # what career_fppg uses (backfill_player_records MIN_GP_CAREER; a test pins it)


class RecordBookError(RuntimeError):
    """An input the record book cannot read. Never defaulted."""


SECTIONS = (("weeks", "Weeks"), ("seasons", "Seasons"), ("players", "Players"), ("rookies", "Rookies"),
            ("moves", "Moves"), ("awards", "Awards"))

# (section, the card's heading, its name alone (the GM reads it by this), its lists)
CARDS = (
    ("weeks", "Scores", "Team week scores", (
        "highest_weekly_score", "lowest_weekly_score", "team_fppg_week_high", "team_fppg_week_low",
        "most_points_in_loss", "fewest_points_in_win")),
    ("weeks", "Matchups", "Matchups", (
        "biggest_blowout", "closest_game", "highest_matchup", "lowest_matchup")),
    ("weeks", "Days", "Team days", (
        "highest_daily_team_score", "best_daily_team_fppg", "worst_daily_team_fppg")),
    ("weeks", "Inside the week", "Inside the week", (
        "most_40plus_games_week", "most_sub20_games_week", "team_week_blunders", "best_duo_week", "best_duo_day")),
    ("seasons", "Results", "Team season results", (
        "best_season_record", "worst_season_record", "longest_win_streak", "longest_loss_streak")),
    ("seasons", "Scoring", "Team season scoring", (
        "best_manager_season", "best_manager_season_fpweek", "worst_manager_season_fpweek",
        "best_manager_season_fppg", "worst_manager_season_fppg", "team_season_points_per_start", "best_duo_season")),
    ("seasons", "Lineups", "Team season lineups", (
        "team_season_blunders", "team_season_blunder_points", "team_season_dead_starts", "team_season_starts_lost",
        "team_season_points_lost", "team_season_start_rate", "team_season_seats_filled")),
    ("seasons", "Injuries", "Team season injuries", (
        "team_season_games_out", "team_season_missed_games", "team_season_out_rate")),
    ("seasons", "Luck", "Team season luck", (
        "team_season_luck", "team_season_luck_low", "team_season_opp_vs_avg", "team_season_consistency")),
    ("players", "Games", "Player games", (
        "highest_single_game", "worst_game_minutes", "biggest_outperformance")),
    ("players", "Weeks", "Player weeks", ("most_fp_single_week", "best_fppg_single_week")),
    ("players", "Seasons", "Player seasons", (
        "best_season_total_fp", "best_season_fppg", "most_consistent_player", "most_games_over_40",
        "most_games_under_20", "garbage_time_share")),
    ("players", "Careers", "Player careers", (
        "career_total_fp", "career_fppg", "franchise_player", "longest_player_tenure")),
    ("rookies", "Rookies", "Rookies", (
        "best_rookie_single_game", "best_rookie_fantasy_week", "best_rookie_fppg_week",
        "best_rookie_season_total_fp", "best_rookie_season_fppg")),
    ("moves", "Draft", "Draft", (
        "biggest_draft_steal", "biggest_draft_bust", "biggest_draft_steal_totalfp", "biggest_draft_bust_totalfp",
        "best_keeper_value")),
    ("moves", "Pickups and trades", "Pickups and trades", ("best_pickup", "lopsided_trade")),
)

# key: (label inside its card, name standing alone, kind)
LISTS: Dict[str, tuple] = {
    "highest_weekly_score": ("Highest week", "Highest week", "week"),
    "lowest_weekly_score": ("Lowest week", "Lowest week", "week"),
    "team_fppg_week_high": ("Highest FPPG", "Highest team FPPG, one week", "week"),
    "team_fppg_week_low": ("Lowest FPPG", "Lowest team FPPG, one week", "week"),
    "most_points_in_loss": ("Most points in a loss", "Most points in a loss", "week"),
    "fewest_points_in_win": ("Fewest points in a win", "Fewest points in a win", "week"),
    "biggest_blowout": ("Biggest blowout", "Biggest blowout", "week"),
    "closest_game": ("Closest game", "Closest game", "week"),
    "highest_matchup": ("Highest-scoring matchup", "Highest-scoring matchup", "week"),
    "lowest_matchup": ("Lowest-scoring matchup", "Lowest-scoring matchup", "week"),
    "highest_daily_team_score": ("Best team day", "Best team day", "week"),
    "best_daily_team_fppg": ("Best team day, per game", "Best team day, per game", "week"),
    "worst_daily_team_fppg": ("Worst team day, per game", "Worst team day, per game", "week"),
    "most_40plus_games_week": ("Most 40-point games", "Most 40-point games, one week", "week"),
    "most_sub20_games_week": ("Most games under 20", "Most games under 20, one week", "week"),
    "team_week_blunders": ("Most blunders", "Most blunders, one week", "week"),
    "best_duo_week": ("Best duo, one week", "Best duo, one week", "week"),
    "best_duo_day": ("Best duo, one day", "Best duo, one day", "week"),
    "best_season_record": ("Best season", "Best season", "final"),
    "worst_season_record": ("Worst season", "Worst season", "final"),
    "longest_win_streak": ("Longest winning streak", "Longest winning streak", "running"),
    "longest_loss_streak": ("Longest losing streak", "Longest losing streak", "running"),
    "best_manager_season": ("Most points", "Most points, one season", "running"),
    "best_manager_season_fpweek": ("Most points a week", "Most points a week, one season", "final"),
    "worst_manager_season_fpweek": ("Fewest points a week", "Fewest points a week, one season", "final"),
    "best_manager_season_fppg": ("Best FPPG", "Best team FPPG, one season", "final"),
    "worst_manager_season_fppg": ("Worst FPPG", "Worst team FPPG, one season", "final"),
    "team_season_points_per_start": ("Most points per start", "Most points per start, one season", "final"),
    "best_duo_season": ("Best duo", "Best duo, one season", "running"),
    "team_season_blunders": ("Most blunders", "Most blunders, one season", "running"),
    "team_season_blunder_points": ("Most blunder points", "Most blunder points, one season", "running"),
    "team_season_dead_starts": ("Most dead starts", "Most dead starts, one season", "running"),
    "team_season_starts_lost": ("Most starts lost", "Most starts lost, one season", "running"),
    "team_season_points_lost": ("Most points lost", "Most points lost, one season", "running"),
    "team_season_start_rate": ("Best start rate", "Best start rate, one season", "final"),
    "team_season_seats_filled": ("Most seats filled", "Most seats filled, one season", "final"),
    "team_season_games_out": ("Most games out", "Most games out, one season", "running"),
    "team_season_missed_games": ("Most missed games", "Most missed games, one season", "running"),
    "team_season_out_rate": ("Highest out rate", "Highest out rate, one season", "final"),
    "team_season_luck": ("Luckiest", "Luckiest season", "final"),
    "team_season_luck_low": ("Unluckiest", "Unluckiest season", "final"),
    "team_season_opp_vs_avg": ("Toughest opponents", "Toughest opponents, one season", "final"),
    "team_season_consistency": ("Steadiest", "Steadiest season", "final"),
    "highest_single_game": ("Best game", "Best player game", "week"),
    "worst_game_minutes": (f"Worst game, {WORST_MIN_MINUTES}+ minutes",
                           f"Worst player game, {WORST_MIN_MINUTES}+ minutes", "week"),
    "biggest_outperformance": ("Biggest game over his average", "Biggest game over his average", "week"),
    "most_fp_single_week": ("Best week", "Best player week", "week"),
    "best_fppg_single_week": ("Best week, per game", "Best player week, per game", "week"),
    "best_season_total_fp": ("Best season", "Best player season", "running"),
    "best_season_fppg": ("Best season, per game", "Best player season, per game", "final"),
    "most_consistent_player": ("Most consistent", "Most consistent player", "final"),
    "most_games_over_40": ("Most 40-point games", "Most 40-point games, one season", "running"),
    "most_games_under_20": ("Most games under 20", "Most games under 20, one season", "running"),
    "garbage_time_share": ("Garbage-time king", "Garbage-time king", "final"),
    "career_total_fp": ("Most points", "Most career points", "running"),
    "career_fppg": (f"Best FPPG, {CAREER_MIN_GAMES}+ games", f"Best career FPPG, {CAREER_MIN_GAMES}+ games", "average"),
    "franchise_player": ("Most points for one manager", "Most points for one manager", "running"),
    "longest_player_tenure": ("Longest stay with one manager", "Longest stay with one manager", "running"),
    "best_rookie_single_game": ("Best game", "Best rookie game", "week"),
    "best_rookie_fantasy_week": ("Best week", "Best rookie week", "week"),
    "best_rookie_fppg_week": ("Best week, per game", "Best rookie week, per game", "week"),
    "best_rookie_season_total_fp": ("Best season", "Best rookie season", "running"),
    "best_rookie_season_fppg": ("Best season, per game", "Best rookie season, per game", "final"),
    "biggest_draft_steal": ("Biggest steal, per game", "Biggest draft steal, per game", "final"),
    "biggest_draft_bust": ("Biggest bust, per game", "Biggest draft bust, per game", "final"),
    "biggest_draft_steal_totalfp": ("Biggest steal, total points", "Biggest draft steal, total points", "final"),
    "biggest_draft_bust_totalfp": ("Biggest bust, total points", "Biggest draft bust, total points", "final"),
    "best_keeper_value": ("Best keeper", "Best keeper", "running"),
    "best_pickup": ("Best pickup", "Best pickup", "past"),
    "lopsided_trade": ("Most lopsided trade", "Most lopsided trade", "past"),
}

# a running list's holder, and the value that has to have moved for him to be new
HOLDER = {
    "longest_win_streak": (("manager", "season"), "length"), "longest_loss_streak": (("manager", "season"), "length"),
    "best_manager_season": (("manager", "season"), "total_fp"), "best_duo_season": (("manager", "season"), "combined_fp"),
    "best_season_total_fp": (("player_name", "season"), "total_fp"),
    "most_games_over_40": (("player_name", "season"), "count"),
    "most_games_under_20": (("player_name", "manager", "season"), "under_20_count"),
    "career_total_fp": (("player_name",), "gp"), "franchise_player": (("player_name", "manager"), "gp"),
    "longest_player_tenure": (("player_name", "manager"), "consecutive_seasons"),
    "best_rookie_season_total_fp": (("player_name", "season"), "total_fp"),
    "best_keeper_value": (("player_name", "manager"), "gp"),
}
TEAM_HOLDER = (("manager", "season"), "value")         # team_stats' season lists


def kind(key: str) -> str:
    return LISTS[key][2]


# =============================================================================
# what is new
# =============================================================================

def new_in_week(entries: list, season: str, week: Optional[int]) -> List[bool]:
    """An entry with a week on it: new when that is the latest recorded week."""
    if not week:
        return [False] * len(entries)
    return [e.get("season") == season and e.get("week") is not None and int(e["week"]) == int(week) for e in entries]


def new_since(entries: list, before: list, holder: tuple) -> List[bool]:
    """A running list against the same list the week before: new when the holder
    was not in it, or has just reached #1. A holder in twice (two streaks in a
    season) is new when he is in more often than before. An entry whose value
    hasn't moved is never new (a tie read the other way round is no news)."""
    fields, value = holder

    def who(e):
        return tuple(e.get(f) for f in fields)
    had = defaultdict(list)
    for i, e in enumerate(before):
        had[who(e)].append((i, e.get(value)))
    seen: Dict[tuple, int] = defaultdict(int)
    out = []
    for i, e in enumerate(entries):
        w = who(e)
        old = had.get(w) or []
        seen[w] += 1
        if any(v == e.get(value) for _i, v in old):
            out.append(False)
        elif seen[w] > len(old):
            out.append(True)
        else:
            out.append(i == 0 and old[0][0] != 0)
    return out


# =============================================================================
# the layout: cards in order, and the "New" card
# =============================================================================

def arrange(records: dict) -> dict:
    """The record book's groups in CARDS' order (a list in no card is an
    error), empty cards left out, and the "New in the record book" card from
    the rows marked new. In place and idempotent: league.records calls it, and
    team_stats_parts.add_history_group again once the season counts are in."""
    have = {lst["key"]: lst for g in records.get("groups") or [] for lst in g["lists"]}
    placed = {k for _s, _t, _n, keys in CARDS for k in keys}
    stray = sorted(set(have) - placed)
    if stray:
        raise RecordBookError(f"record-book lists with no card: {stray}")
    infos = records.get("infos") or {}
    records["groups"] = [{"section": s, "title": t, "label": n, "info": infos.get(n, ""),
                          "lists": [have[k] for k in keys if k in have]}
                         for s, t, n, keys in CARDS if any(k in have for k in keys)]
    fresh = [(int(r["rank"]) != 1, int(r["rank"]) if int(r["rank"]) != 1 else 0, i, g["section"], lst, r)
             for i, (g, lst) in enumerate((g, lst) for g in records["groups"] for lst in g["lists"])
             for r in lst["rows"] if r.get("new")]
    fresh.sort(key=lambda x: x[:3])
    wk = records.get("week")
    records["new"] = None if not fresh or not wk else {
        "title": f"New in the record book \u00b7 Week {wk}", "more": f"Show all {len(fresh)}",
        "rows": [{"badge": "New record" if r["rank"] == "1" else f"#{r['rank']}", "first": r["rank"] == "1",
                  "label": lst["name"], "who": r["who"], "ctx": r["ctx"], "value": r["value"],
                  "go": f"{s}|{lst['key']}"} for _a, _b, _c, s, lst, r in fresh]}
    return records


# =============================================================================
# the lists computed from the log
# =============================================================================

def _writer():
    """scripts/backfill_player_records: the record writer's own definitions."""
    import sys
    p = str(ROOT / "scripts")
    if p not in sys.path:
        sys.path.insert(0, p)
    import backfill_player_records as B
    return B


def started_games(rows: Iterable) -> list:
    """The record writer's started games (build_combined_playerlog's: a start
    with points, a negative game included) from team_stats' Rows."""
    return [{"player_name": r.player, "manager": r.manager, "fantasy_points": float(r.fp), "season": r.season,
             "week": r.week, "date": r.date} for r in rows if r.starter and r.fp is not None and r.fp != 0]


def _undated(games: list) -> list:
    """The same games with no date, for the writer's lists that never read one
    (its day lists scan every game for each day: most of its time)."""
    return [dict(g, date="") for g in games]


def worst_games(rows: Iterable, minutes_of: Callable) -> tuple:
    """(entries, {season: [starts, starts with no minutes on file]}): the worst
    starts of WORST_MIN_MINUTES or more, every one ranked. A start with no
    minutes is never listed. A 0.0 with minutes played is a game (the past
    logs mark it missed)."""
    out, cover = [], {}
    for r in rows:
        if not r.starter or not r.had_game or r.fp is None:
            continue
        mn = minutes_of(r)
        if r.fp != 0 or mn:
            c = cover.setdefault(r.season, [0, 0])
            c[0] += 1
            c[1] += mn is None
        if mn is not None and mn >= WORST_MIN_MINUTES:
            out.append({"player_name": r.player, "manager": r.manager, "fantasy_points": round(float(r.fp), 2),
                        "date": r.date, "season": r.season, "week": r.week, "minutes": int(mn)})
    out.sort(key=lambda e: (e["fantasy_points"], e["date"], e["player_name"]))
    return out[:TOP], cover


def unfloored_risk(rows: Iterable, minutes_of: Callable, listed: list) -> Dict[str, int]:
    """{season: starts with no minutes that would rank among `listed`}."""
    if len(listed) < TOP:
        return {}
    cut = listed[-1]["fantasy_points"]
    out: Dict[str, int] = {}
    for r in rows:
        if r.starter and r.had_game and r.fp is not None and r.fp != 0 and r.fp < cut and minutes_of(r) is None:
            out[r.season] = out.get(r.season, 0) + 1
    return out


def garbage_time(games: list) -> list:
    """The share of a player's starts for one manager in a season that scored
    under GARBAGE_UNDER, GARBAGE_MIN_STARTS or more starts, highest first."""
    by = defaultdict(list)
    for g in games:
        by[(g["season"], g["player_name"], g["manager"])].append(g["fantasy_points"])
    out = []
    for (s, p, m), fps in by.items():
        n = sum(1 for x in fps if x < GARBAGE_UNDER)
        if len(fps) >= GARBAGE_MIN_STARTS and n:
            out.append({"player_name": p, "manager": m, "season": s, "under_15_count": n, "total_starts": len(fps),
                        "share": n / len(fps)})
    out.sort(key=lambda e: (-e["share"], -e["total_starts"], e["season"], e["player_name"]))
    return out[:TOP]


def matchup_lists(finals: Iterable[tuple]) -> dict:
    """The four lists from every final: (season, week, a, b, score a, score b).
    A tie is no loss and no win; 0-0 was not played. Ties in a list keep the
    earlier week."""
    from .hub_v2.text import printed1
    loss, win, both = [], [], []
    for s, w, a, b, sa, sb in finals:
        if sa == 0 and sb == 0:
            continue
        hi, lo = ((a, sa), (b, sb)) if sa >= sb else ((b, sb), (a, sa))
        e = {"season": s, "week": int(w), "winner": hi[0], "loser": lo[0], "winner_score": hi[1], "loser_score": lo[1]}
        both.append(dict(e, tied=sa == sb, combined=round(printed1(sa) + printed1(sb), 1)))
        if sa != sb:
            loss.append(dict(e, manager=lo[0], score=lo[1]))
            win.append(dict(e, manager=hi[0], score=hi[1]))
    old = (lambda e: (e["season"], e["week"], e["winner"]))
    return {"most_points_in_loss": sorted(loss, key=lambda e: (-e["score"],) + old(e))[:TOP],
            "fewest_points_in_win": sorted(win, key=lambda e: (e["score"],) + old(e))[:TOP],
            "highest_matchup": sorted(both, key=lambda e: (-e["combined"],) + old(e))[:TOP],
            "lowest_matchup": sorted(both, key=lambda e: (e["combined"],) + old(e))[:TOP]}


def standings_of(finals: Iterable[tuple], season: str, reg: int) -> list:
    """One season's all_standings rows (the two fields read here) from its finals."""
    out: Dict[str, dict] = {}
    for s, w, a, b, sa, sb in finals:
        if s != season or int(w) > reg or (sa == 0 and sb == 0):
            continue
        for m, x, y in ((a, sa, sb), (b, sb, sa)):
            r = out.setdefault(m, {"season": s, "manager": m, "reg_wins": 0, "reg_losses": 0})
            r["reg_wins"] += x > y
            r["reg_losses"] += x < y
    return [out[m] for m in sorted(out)]


def season_records(standings: list, finals: Iterable[tuple], regular_through: Callable, tie_value: float) -> dict:
    """Best and worst season by regular-season winning percentage (a tie counts
    tie_value), more regular-season points breaking a tie. W and L are
    all_standings'; the weeks and points are the finals'. RAISES when the two
    disagree on the games played."""
    pts, wks = defaultdict(float), defaultdict(int)
    ties = defaultdict(int)
    for s, w, a, b, sa, sb in finals:
        if int(w) <= regular_through(s) and not (sa == 0 and sb == 0):
            for m, x in ((a, sa), (b, sb)):
                pts[(s, m)] += x
                wks[(s, m)] += 1
                ties[(s, m)] += sa == sb
    rows = []
    for r in standings:
        k = (r["season"], r["manager"])
        w, l, n, t = int(r["reg_wins"]), int(r["reg_losses"]), wks[k], ties[k]
        if not n or w + l + t != n:
            raise RecordBookError(f"{k[0]}: a regular season of {w}-{l} with {t} tie(s) has {n} finals on file")
        rows.append({"manager": k[1], "season": k[0], "wins": w, "losses": l, "ties": t, "weeks": n,
                     "points": round(pts[k], 2), "pct": (w + tie_value * t) / n})
    rows.sort(key=lambda e: (-e["pct"], -e["points"], e["season"], e["manager"]))
    return {"best_season_record": rows[:TOP],
            "worst_season_record": sorted(rows, key=lambda e: (e["pct"], e["points"], e["season"],
                                                               e["manager"]))[:TOP]}


def keepers(games: list, drafts: list) -> tuple:
    """(entries, unmatched): a keeper's points in starts for the manager who
    kept him, in the seasons he was kept, every pair ranked. unmatched: how
    many keepers (season, manager, player) never started for that manager."""
    from .data_loader import PlayerIndex
    names = PlayerIndex({g["player_name"]: g["player_name"] for g in games})
    kept = defaultdict(set)
    for d in drafts:
        if d.get("is_keeper"):
            n = names.get(d["player_name"])
            kept[(n or d["player_name"], d["manager"])].add(d["season"])
    acc: Dict[tuple, list] = {}
    for g in games:
        k = (names.get(g["player_name"]) or g["player_name"], g["manager"])
        if g["season"] in kept.get(k, ()):
            a = acc.setdefault(k, [0.0, 0, set()])
            a[0] += g["fantasy_points"]
            a[1] += 1
            a[2].add(g["season"])
    out = [{"player_name": p, "manager": m, "total_fp": round(v[0], 2), "gp": v[1], "seasons_kept": len(kept[(p, m)]),
            "first": min(kept[(p, m)]), "last": max(kept[(p, m)]), "season": "all-time"} for (p, m), v in acc.items()]
    out.sort(key=lambda e: (-e["total_fp"], e["player_name"], e["manager"]))
    played = sum(len(v[2]) for v in acc.values())
    return out[:TOP], sum(len(v) for v in kept.values()) - played


def _pick_rows(rows: Iterable) -> list:
    return [{"season_key": r.season, "week": r.week, "started": r.starter, "had_game": r.had_game,
             "is_injured": r.is_injured, "player_name": r.player, "manager": r.manager,
             "fantasy_points": r.fp or 0.0} for r in rows]


def _as_matchup(f: tuple) -> dict:
    s, w, a, b, sa, sb = f
    hi, lo = (a, b) if sa > sb else (b, a)
    return {"season": s, "week": int(w), "manager_a": a, "manager_b": b, "score_a": sa, "score_b": sb,
            "winner": None if sa == sb else hi, "loser": None if sa == sb else lo, "margin": round(abs(sa - sb), 2)}


FINAL_KEYS = {"player": ("best_season_fppg",), "rookie": ("best_rookie_season_fppg",),
              "expanded": ("most_consistent_player",),
              "team": ("best_manager_season_fpweek", "worst_manager_season_fpweek", "best_manager_season_fppg",
                       "worst_manager_season_fppg"),
              "draft": ("biggest_draft_steal", "biggest_draft_bust", "biggest_draft_steal_totalfp",
                        "biggest_draft_bust_totalfp")}
BEFORE_KEYS = {"player": ("best_season_total_fp", "most_games_over_40"), "rookie": ("best_rookie_season_total_fp",),
               "expanded": ("best_duo_season", "most_games_under_20", "career_total_fp", "franchise_player",
                            "longest_player_tenure"),
               "team": ("best_manager_season", "longest_win_streak", "longest_loss_streak")}


def compute(*, past: list, current: list, season: str, week: int, over: bool, finals: list, standings: list,
            drafts: list, pick_values: Optional[dict], rookies: dict, minutes_of: Callable, regular_through: Callable,
            tie_value: float) -> dict:
    """{"lists": {key: entries}, "before": {key: entries}, "errors": {key:
    why}, "minutes": {season: [starts, without minutes]}, "minutes_risk",
    "keepers_unmatched"}. past / current: team_stats Rows; week: the latest
    recorded week (this season's rows after it are not read); over: this
    season is finished. "lists" are shown; "before" is a running or final list
    as it stood before the latest week."""
    B = _writer()
    cur = [r for r in current if 1 <= r.week <= week]
    fin_now = [f for f in finals if f[0] != season or int(f[1]) <= week]
    g_past, g_cur = started_games(past), started_games(cur)
    g_prev = [g for g in g_cur if g["week"] <= week - 1]
    out = {"lists": {}, "before": {}, "errors": {}, "minutes": {}, "minutes_risk": {}, "keepers_unmatched": None}

    def run(keys, fn):
        try:
            with contextlib.redirect_stdout(io.StringIO()):         # the writer prints a line per list
                fn()
        except Exception as e:                       # noqa: BLE001 -- one failed list never takes the page down
            for k in keys:
                out["lists"].pop(k, None)
                out["before"].pop(k, None)
                out["errors"][k] = f"{type(e).__name__}: {e}".splitlines()[0][:200]

    def take(where, got, keys):
        for k in keys:
            rows = got.get(f"{k}_top10")
            if not rows:
                raise RecordBookError(f"{k}: the league log gives no entry")
            out[where][k] = rows

    def writer(part, games, fins):
        if part == "player":
            return B.compute_player_leaderboards(games)
        if part == "rookie":
            return B.compute_rookie_leaderboards(games, rookies)
        if part == "expanded":
            return B.compute_expanded_leaderboards(_undated(games))
        return B.compute_team_leaderboards([_as_matchup(f) for f in fins], games, current_season=season)

    def steals(rows, picks):
        import pandas as pd
        if pick_values is None:
            raise RecordBookError("the draft round values are missing (data/historical/DRAFT_ROUND_VALUES.json)")
        four = B.draft_steal_bust(B.pick_game_rows(_pick_rows(rows), pd.DataFrame()), picks, pick_values)
        return {f"{k}_top10": v[:TOP] for k, v in zip(FINAL_KEYS["draft"], four)}

    # -- the lists that take a season only once it's over: every past season, and this one when it is
    f_past = [f for f in fin_now if f[0] != season]
    done = [("before" if over else "lists", past, g_past, f_past, [d for d in drafts if d["season"] != season])]
    if over:
        done.append(("lists", past + cur, g_past + g_cur, fin_now, drafts))
    for where, rows, games, fins, picks in done:
        for part in ("player", "rookie", "expanded", "team"):
            run(FINAL_KEYS[part], lambda: take(where, writer(part, games, fins), FINAL_KEYS[part]))
        run(FINAL_KEYS["draft"], lambda: take(where, steals(rows, picks), FINAL_KEYS["draft"]))
        run(("garbage_time_share",), lambda: out[where].__setitem__("garbage_time_share", garbage_time(games)))

        def table():
            st = [r for r in standings if r["season"] != season]
            if where == "lists" and over:
                st = st + standings_of(fins, season, regular_through(season))
            out[where].update(season_records(st, fins, regular_through, tie_value))
        run(("best_season_record", "worst_season_record"), table)

    # -- the running lists the week before (this week's are RECORDS' own)
    g_all_prev, f_prev = g_past + g_prev, [f for f in fin_now if f[0] != season or int(f[1]) <= week - 1]
    for part, keys in BEFORE_KEYS.items():
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                take("before", writer(part, g_all_prev, f_prev), keys)
        except Exception as e:                       # noqa: BLE001 -- shown, but left out of the "New" card
            for k in keys:
                out["before"].pop(k, None)
                out["errors"][f"{k} (new this week)"] = f"{type(e).__name__}: {e}".splitlines()[0][:200]

    # -- the lists with a week on them that RECORDS doesn't keep, and the keepers
    run(("most_points_in_loss", "fewest_points_in_win", "highest_matchup", "lowest_matchup"),
        lambda: out["lists"].update(matchup_lists(fin_now)))

    def worst():
        rows, out["minutes"] = worst_games(past + cur, minutes_of)
        if not rows:
            raise RecordBookError("no start has minutes on file")
        out["lists"]["worst_game_minutes"] = rows
        out["minutes_risk"] = unfloored_risk(past + cur, minutes_of, rows)
    run(("worst_game_minutes",), worst)

    def keep():
        out["lists"]["best_keeper_value"], out["keepers_unmatched"] = keepers(g_past + g_cur, drafts)
        out["before"]["best_keeper_value"] = keepers(g_all_prev, drafts)[0]
        if not out["lists"]["best_keeper_value"]:
            raise RecordBookError("no keeper started a game")
    run(("best_keeper_value",), keep)
    return out


# =============================================================================
# the files
# =============================================================================

def minutes_finder(base, season: str) -> Callable:
    """row -> minutes played, or None. Past seasons: data/historical/NBA_
    GAMELOGS.json, by his Yahoo id, else his name (one matcher); this season:
    player_actuals.json's min_days, the box score's own source."""
    from . import nba_gamelogs as ng, player_actuals as pa
    from .data_loader import PlayerIndex
    blob = ng.load(base)
    if blob is None:
        raise RecordBookError(f"{ng.RELPATH} is missing: no minutes for past seasons")
    by_id = {str(p["yahoo"]): b for b, p in blob["players"].items() if p.get("yahoo") is not None}
    names = ng.index(blob)
    logs: Dict[tuple, dict] = {}
    now = PlayerIndex({r["name"]: r for r in (pa.load(base).get("players") or {}).values()})

    def of(r):
        if r.season == season:
            rec = now.get(r.player)
            v = None if rec is None else (rec.get("min_days") or {}).get(r.date)
            return None if v is None else int(v)
        b = (by_id.get(str(r.pid)) if r.pid is not None else None) or names.get(r.player)
        if b is None:
            return None
        k = (b, r.season)
        if k not in logs:
            logs[k] = {g[0]: g[4] for g in (blob["players"][b]["seasons"].get(r.season) or []) if g[3] is not None}
        return logs[k].get(r.date)
    return of


def with_details(stored: dict, rows: list, minutes_of: Callable) -> dict:
    """The stored player-game lists with each game's minutes, and the week of
    a game over his average (RECORDS keeps its date only), as new entries: the
    stored ones are never touched."""
    at = {(r.season, r.date, r.manager, r.player): r for r in rows if r.starter and r.had_game}
    out = {}
    for k in ("highest_single_game", "best_rookie_single_game", "biggest_outperformance"):
        es = stored.get(f"{k}_top10")
        if not isinstance(es, list):
            continue
        fresh = []
        for e in es:
            r = at.get((e.get("season"), str(e.get("date"))[:10], e.get("manager"), e.get("player_name")))
            fresh.append(dict(e) if r is None else dict(e, week=r.week, minutes=minutes_of(r)))
        out[f"{k}_top10"] = fresh
    return out
