"""
nl_figures.py -- the newsletter's figure library and the weekly picker
(NL1, claude/HANDOFF_NL1_NEWSLETTER_REDESIGN_2026-12-07.md s.4; Nick, 12-06:
"I would love for it to have a bunch of visuals that it COULD include, and
then decide which one is the most interesting TO include every week").

WHERE IT RUNS
    Step 6 (report_builder.build_stats_report) calls build(): every
    candidate's measure, eligibility and strength, THE PICKS, and for each
    pick the data series it draws, its caption, its aria-label and a one-line
    finding. The report carries them as report["figures"], with
    report["glance"] (the three tiles under the masthead) and
    report["pull_quote_allowed"].
    Step 6.5 (format_stats_report) prints figures_markdown(): the drafter sees
    each pick and its finding, so the prose can point at a figure and every
    number stays claim-checkable (they are in the report's JSON).
    Step 9 (modules/newsletter_page) draws exactly the report's picks; it
    never re-picks (legacy re-renders, NL1c, are the one exception: an old
    report has no figures block, so render_issue(legacy=True) runs build()
    with the data that week has).

THE NUMBERS (Nick, 12-04: "Priority one is that ALL THE NUMBERS ARE
ACCURATE"). Every series comes from the report's own sources, never retyped:
    game_flow, daily_margins   each day's started points per team: week_state
                               (banked_by_day), the source hub_matchups.
                               week_flow uses. The days must sum to the
                               report's score, or the candidate is NOT drawn
                               and the report says why (a stat correction or a
                               scope difference), never papered over.
    win_pct_path               output/live_lines_weekN.winprob.jsonl and the
                               closing line, read the way the hub reads them
                               (winprob_history.read, hub_charts.winprob_points).
                               The swing is the largest fall in the WINNER's
                               chance from a point to a later low (a swing
                               toward the team that lost); the climb to 100% as
                               the week resolves never counts.
    starts_vs_rate             report team_stats (starts, points_per_start).
    injury_cost                TS1's POINTS LOST for the week (Nick, 12-07:
                               "yes, switch to 'points lost'"): team_stats.
                               counts over the week's days, the hub's Team >
                               Stats number and the box score's -- the best
                               lineup with the missed players back minus the
                               one without them, each valued at his average
                               before that day (team_stats.value_function).
                               Only misses that would have started count.
                               Per player: team_stats.who_it_cost.
    bench_points               report what_if.manager_analysis
                               (total_potential_gain, would_flip_matchup).
    record_falls               the report's record book: an ALL-TIME record
                               whose top entry is from this week (a season
                               record never fires); the old mark is the best
                               entry from any other week.
    title_odds_path            output/title_odds_history.jsonl, each week's
                               weekly-build row (the published report's own
                               odds), plus this report's power rankings.
  NL1B (claude/HANDOFF_NL1B_EIGHT_FIGURES_2026-12-22.md), the other eight:
    potw_nights                report player_of_week.winner, and his games from
                               data/player_actuals.json (the hub's one FPPG).
                               His average is his season's BEFORE the week.
                               The nights he started must add up to the
                               report's total, or it is a problem, not drawn.
    standout_day               team_stats' rows for the week: points PER START
                               by weekday (a day with more NBA games is not a
                               story), the starts printed under each day. A
                               14-day week pools the two of each weekday.
    one_swap                   report what_if ("best_swap": what_if_analyzer's
                               best swap, both players played).
    next_week_games            games_grid.build_grid on the report's
                               schedule_strength (the starts grid).
    luck                       report luck_index (points for and against) and
                               current_standings (records).
    waiver_pickups             report waiver_roi (his points since the add) and
                               player_actuals (the dropped player's over the
                               same days); who was dropped for whom:
                               dropped_for (the transaction log, the ledger).
    position_mix               report team_stats.positional_stats. A player
                               with several positions counts whole, at the one
                               group data_loader.classify_position_group gives
                               him: the report's one split (a Util start has
                               no position of its own).
    trade_fit                  report schedule_strength's player rows: each
                               team's projected FPPG by position group against
                               the league average, rumor_mill_analyzer.
                               compute_position_needs' measure (a test pins
                               the two equal).
  next_week_games and trade_fit read the rosters as of the build, and only
  when the report was built after the window closed (rosters_final).

THE RULES (s.4.3, as built)
    1 strength = measure / its threshold; eligible when the trigger holds.
    2 Section 1: each matchup gets at most its one strongest eligible figure;
      a matchup takes a figure another matchup already took only when it has
      no other eligible one. Matchups pick in order of their best strength.
    3 Every other section gets at most one.
    4 At most max_per_issue in all: the weakest non-matchup figure goes first;
      a matchup's figure goes only once no non-matchup figure is left.
    5 A figure that ran in the previous published issue (the archive's
      plaintext, data-figure="<id>")
      runs again only when EXTREME (NL1B s.2): a measure that fired is in the
      top 5% of every past team-week or matchup-week (data/historical/
      FIGURE_HISTORY.json, scripts/build_figure_history.py; nl_history). A measure past
      seasons cannot give keeps "double the trigger": strength >=
      repeat_if_strength.
    6 Ties: the library's order (LIBRARY), then the matchup's order. A rerun
      gives the same picks.
    7 No eligible figure, no figure.
    8 One swap is part of the points on the bench, so bench_points is always
      at least as strong: when one swap alone flips the result, that is the
      story and bench_points steps aside (STEPS_ASIDE).

CONFIG: league_config.json newsletter.figures, every key required (a missing
or malformed one RAISES): max_per_issue, repeat_if_strength, and per figure
"enabled" and its thresholds (KEYS).
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Optional

# The library, in tie-break order. Ids are stable (NL1's 8, then NL1B's 8).
LIBRARY = ("game_flow", "daily_margins", "win_pct_path", "starts_vs_rate", "injury_cost",
           "bench_points", "record_falls", "title_odds_path",
           "potw_nights", "standout_day", "one_swap", "next_week_games", "luck", "waiver_pickups",
           "position_mix", "trade_fit")
SECTION = {"game_flow": 1, "daily_margins": 1, "win_pct_path": 1, "starts_vs_rate": 1, "injury_cost": 1,
           "bench_points": 6, "record_falls": 5, "title_odds_path": 7,
           "potw_nights": 4, "standout_day": 5, "one_swap": 6, "next_week_games": 7, "luck": 7,
           "waiver_pickups": 8, "position_mix": 8, "trade_fit": 10}
# {the figure that steps aside: the one it steps aside for} (rule 8)
STEPS_ASIDE = {"bench_points": "one_swap"}
MATCHUP_FIGURES = tuple(f for f in LIBRARY if SECTION[f] == 1)
NAMES = {"game_flow": "Game flow", "daily_margins": "Daily margins", "win_pct_path": "Win % through the week",
         "starts_vs_rate": "Starts and points per start", "injury_cost": "What the missed games cost",
         "bench_points": "Points on the bench", "record_falls": "A record falls",
         "title_odds_path": "Title odds over the season",
         "potw_nights": "His nights", "standout_day": "A day that stood out", "one_swap": "The one swap",
         "next_week_games": "Next week's games", "luck": "Luck", "waiver_pickups": "Waiver pickups",
         "position_mix": "Position mix", "trade_fit": "Trade fit"}
# per figure: its threshold keys (number > 0) besides "enabled"
KEYS = {
    "game_flow": ("lead_changes_min", "comeback_min"),
    "daily_margins": ("loser_day_share_min",),
    "win_pct_path": ("swing_min",),
    "starts_vs_rate": ("starts_gap_min",),
    "injury_cost": ("cost_to_margin_min",),
    "bench_points": (),
    "record_falls": ("records_min",),
    "title_odds_path": ("move_min",),
    "potw_nights": ("night_min", "streak_min", "streak_over", "streak_prior_games_min"),
    "standout_day": ("above_min_pct", "starts_min"),
    "one_swap": ("gain_to_margin_min",),
    "next_week_games": ("spread_min",),
    "luck": ("rank_gap_min",),
    "waiver_pickups": ("top_n",),
    "position_mix": ("share_min_pct",),
    "trade_fit": ("fit_min_pct",),
}
TOP_KEYS = ("max_per_issue", "repeat_if_strength", "library")

MINUS = "−"
DOT = "·"


class FiguresConfigError(ValueError):
    """newsletter.figures is missing or malformed. Never defaulted."""


class SourceError(str):
    """Why a source could not be read when it should have been: an error that
    was caught, not a week that lacks the data. A candidate with one is a
    PROBLEM: the FIGURES block and Step 6's output both say so."""


# =============================================================================
# config
# =============================================================================

def config(league_config: dict = None) -> dict:
    """league_config.json newsletter.figures, checked. RAISES on anything
    missing, unknown or malformed."""
    if league_config is None:
        from .data_loader import _LEAGUE_CONFIG as league_config
    nl = league_config.get("newsletter")
    if not isinstance(nl, dict) or not isinstance(nl.get("figures"), dict):
        raise FiguresConfigError("config/league_config.json has no newsletter.figures: the figure picker's "
                                 "rules (max_per_issue, repeat_if_strength, each figure's trigger) are required")
    f = nl["figures"]
    where = "league_config newsletter.figures"
    got = {k: v for k, v in f.items() if not str(k).startswith("_")}
    miss = [k for k in TOP_KEYS if k not in got]
    extra = [k for k in got if k not in TOP_KEYS]
    if miss or extra:
        raise FiguresConfigError(f"{where}: missing {miss}, unknown {extra}")
    mx = got["max_per_issue"]
    if isinstance(mx, bool) or not isinstance(mx, int) or mx < 1:
        raise FiguresConfigError(f"{where}.max_per_issue must be a whole number >= 1, not {mx!r}")
    rp = got["repeat_if_strength"]
    if isinstance(rp, bool) or not isinstance(rp, (int, float)) or not rp >= 1:
        raise FiguresConfigError(f"{where}.repeat_if_strength must be a number >= 1, not {rp!r}")
    lib = got["library"]
    if not isinstance(lib, dict):
        raise FiguresConfigError(f"{where}.library must be an object, one entry per figure")
    lib = {k: v for k, v in lib.items() if not str(k).startswith("_")}
    miss = [k for k in LIBRARY if k not in lib]
    extra = [k for k in lib if k not in LIBRARY]
    if miss or extra:
        raise FiguresConfigError(f"{where}.library: missing {miss}, unknown {extra} (the library is "
                                 f"{', '.join(LIBRARY)})")
    out = {"max_per_issue": int(mx), "repeat_if_strength": float(rp), "library": {}}
    for fid in LIBRARY:
        e = lib[fid]
        if not isinstance(e, dict):
            raise FiguresConfigError(f"{where}.library.{fid} must be an object")
        e = {k: v for k, v in e.items() if not str(k).startswith("_")}
        want = ("enabled",) + KEYS[fid]
        miss = [k for k in want if k not in e]
        extra = [k for k in e if k not in want]
        if miss or extra:
            raise FiguresConfigError(f"{where}.library.{fid}: missing {miss}, unknown {extra}")
        if not isinstance(e["enabled"], bool):
            raise FiguresConfigError(f"{where}.library.{fid}.enabled must be true or false")
        for k in KEYS[fid]:
            v = e[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not v > 0 or math.isinf(v):
                raise FiguresConfigError(f"{where}.library.{fid}.{k} must be a number > 0, not {v!r}")
        out["library"][fid] = {k: e[k] for k in want}
    return out


# =============================================================================
# formatting (plain, the issue's own style)
# =============================================================================

def pts(x: float) -> str:
    """Fantasy points as the issue prints them: DEC1's one decimal, thousands comma
    (modules/hub_v2/text.num1, the one definition; was two decimals)."""
    from .hub_v2.text import num1
    return num1(x)


def p1(x: float) -> str:
    """A measured number, one decimal always (DEC1: "3.0", never "3")."""
    from .hub_v2.text import num1
    return num1(x)


def signed(x: float) -> str:
    """With its sign, one decimal: "+3.2", "\u22120.4", "0.0" (text.signed1)."""
    from .hub_v2.text import signed1
    return signed1(x)


def poss(name: str) -> str:
    """The possessive: "Garrett's", "Luka my Balls'"."""
    return f"{name}'" if str(name).endswith("s") else f"{name}'s"


def _r2(x: float) -> float:
    return round(float(x) + 0.0, 2)


# =============================================================================
# the report, read
# =============================================================================

def team_of(report: dict) -> dict:
    """{manager: team name} from the report (team_stats, report cards), else
    config: a team renamed mid-season is named as the report names it."""
    from .data_loader import MANAGER_TO_TEAM
    out = dict(MANAGER_TO_TEAM)
    for key in ("report_cards", "team_stats", "power_rankings"):
        for t in report.get(key) or []:
            if t.get("manager") and t.get("team_name"):
                out[t["manager"]] = t["team_name"]
    return out


def week_days(report: dict) -> list:
    dr = (report.get("metadata") or {}).get("date_range") or {}
    if not dr.get("start") or not dr.get("end"):
        raise ValueError("the stats report has no metadata.date_range: the week's days are unknown")
    a = date.fromisoformat(str(dr["start"])[:10])
    b = date.fromisoformat(str(dr["end"])[:10])
    return [a + timedelta(days=i) for i in range((b - a).days + 1)]


def matchups(report: dict) -> list:
    """[{a, b, score_a, score_b, winner, loser, margin, margin_text, i}] in the
    report's order. winner/loser None on a tie. margin decides; margin_text is
    what is printed: the difference of the two printed scores, as on the hub
    (B19: 43.7 here, 43.8 there, of 1,599.8 and 1,556.0)."""
    from .hub_matchups import _margin
    out = []
    for i, m in enumerate(report.get("matchup_summaries") or []):
        a, b = m["manager_a"], m["manager_b"]
        sa, sb = float(m["score_a"]), float(m["score_b"])
        w = m.get("winner")
        if w not in (a, b):
            w = a if sa > sb else b if sb > sa else None
        lo = None if w is None else (b if w == a else a)
        out.append({"a": a, "b": b, "score_a": sa, "score_b": sb, "winner": w, "loser": lo,
                    "margin": abs(sa - sb), "margin_text": _margin(sa, sb), "i": i, "raw": m})
    return out


def _cand(fid, mu=None, **kw) -> dict:
    c = {"id": fid, "section": SECTION[fid], "matchup": [mu["a"], mu["b"]] if mu else None, "tests": [],
         "matchup_index": mu["i"] if mu else None, "eligible": False, "strength": 0.0,
         "measure": {}, "why": "", "available": True, "problem": None}
    c.update(kw)
    return c


def _unavailable(fid, mu, why, problem=None) -> dict:
    if problem is None and isinstance(why, SourceError):
        problem = str(why)
    return _cand(fid, mu, available=False, why=str(why), problem=problem)


# =============================================================================
# the day series (game_flow, daily_margins)
# =============================================================================

def daily_points(data, week: int, days: list) -> dict:
    """{manager: {iso: points}} for every day of the week, from week_state's
    banked_by_day (the logs; hub_matchups.week_flow's source). A day nobody
    banked is 0. RAISES what week_state raises (a missing log day)."""
    from . import week_state as ws
    st = ws.week_state(data, week, days[-1] + timedelta(days=1))
    out = {}
    for m in st.banked:
        bd = st.banked_by_day.get(m) or {}
        out[m] = {d.isoformat(): _r2(bd.get(d, 0.0)) for d in days}
    return out


def _series(daily: dict, mu: dict, days: list):
    """(daily_a, daily_b, cum_a, cum_b) or a problem string."""
    a, b = mu["a"], mu["b"]
    if a not in daily or b not in daily:
        return f"the logs have no days for {a if a not in daily else b}"
    iso = [d.isoformat() for d in days]
    da = [_r2(daily[a].get(d, 0.0)) for d in iso]
    db = [_r2(daily[b].get(d, 0.0)) for d in iso]
    ca, cb, ra, rb = [], [], 0.0, 0.0
    for x, y in zip(da, db):
        ra, rb = ra + x, rb + y
        ca.append(_r2(ra))
        cb.append(_r2(rb))
    bad = [(m, s, sc) for m, s, sc in ((a, ca[-1], mu["score_a"]), (b, cb[-1], mu["score_b"]))
           if abs(s - sc) > 0.011]
    if bad:
        return "; ".join(f"{m}'s days sum to {pts(s)}, the report's score is {pts(sc)}" for m, s, sc in bad)
    return da, db, ca, cb


def lead_changes(cum_a: list, cum_b: list) -> int:
    """Changes of leader at the end of each day (a tie leads nobody)."""
    leaders = [("a" if x > y else "b") for x, y in zip(cum_a, cum_b) if abs(x - y) > 1e-9]
    return sum(1 for p, q in zip(leaders, leaders[1:]) if p != q)


def winner_deficit(cum_w: list, cum_l: list) -> float:
    """The most the winner trailed by at any day's end (0 if never)."""
    return max([0.0] + [_r2(l - w) for w, l in zip(cum_w, cum_l)])


def loser_days(day_l: list, day_w: list) -> tuple:
    """(days the loser won, days with games)."""
    played = [(x, y) for x, y in zip(day_l, day_w) if abs(x) > 1e-9 or abs(y) > 1e-9]
    return sum(1 for x, y in played if x > y), len(played)


def day_axis(days: list) -> dict:
    """The axis labels: "Day 1 / Day 8 / Day 14" for narrow screens, weekdays
    for wide (s.4.5)."""
    n = len(days)
    narrow = [[0, "Day 1"]] + ([[n // 2, f"Day {n // 2 + 1}"]] if n >= 7 else []) + [[n - 1, f"Day {n}"]]
    wide = [[i, f"{d:%a}"] for i, d in enumerate(days)] if n <= 7 else \
        [[i, f"{d:%a}"] for i, d in enumerate(days) if i % 7 in (0, 3, 6)]
    return {"narrow": narrow, "wide": wide}


def game_flow(mu, cfg, days, series, team) -> dict:
    fid = "game_flow"
    if isinstance(series, str):
        return _unavailable(fid, mu, series, problem=series if "sum to" in series else None)
    da, db, ca, cb = series
    a, b, w = mu["a"], mu["b"], mu["winner"]
    lc = lead_changes(ca, cb)
    deficit = 0.0
    if w is not None:
        cw, cl = (ca, cb) if w == a else (cb, ca)
        deficit = winner_deficit(cw, cl)
    s1 = lc / cfg["lead_changes_min"]
    s2 = deficit / cfg["comeback_min"]
    strength = max(s1, s2)
    eligible = lc >= cfg["lead_changes_min"] or deficit >= cfg["comeback_min"] - 1e-9
    n = len(days)
    bits = []
    if lc:
        bits.append(f"the lead changed {lc} time{'s' if lc != 1 else ''}")
    if deficit > 0 and w is not None:
        bits.append(f"{team[w]} trailed by as much as {pts(deficit)} and won")
    lead = (f"{team[w]} led at the end of every day" if w else "neither team pulled away")
    finding = ("; ".join(bits) or lead) + f": {team[a]} {pts(ca[-1])}, {team[b]} {pts(cb[-1])}"
    finding = finding[0].upper() + finding[1:] + "."
    cap = ("How the week unfolded" if n <= 7 else f"How the {n} days unfolded") + f" {DOT} cumulative fantasy points"
    aria = (f"Cumulative fantasy points by day: {team[a]} finished with {pts(ca[-1])}, {team[b]} with "
            f"{pts(cb[-1])}; the lead changed {lc} time{'s' if lc != 1 else ''}"
            + (f"; {team[w]} trailed by as much as {pts(deficit)}" if deficit > 0 and w else ""))
    return _cand(fid, mu, eligible=bool(eligible), strength=round(strength, 4) if eligible else 0.0,
                 measure={"lead_changes": lc, "winner_max_deficit": _r2(deficit)},
                 tests=[("lead_changes", lc, s1), ("winner_max_deficit", deficit, s2)],
                 why=(f"lead changes {lc} (trigger {p1(cfg['lead_changes_min'])}), winner's deepest deficit "
                      f"{pts(deficit)} (trigger {p1(cfg['comeback_min'])})"),
                 caption=cap, finding=finding, aria=aria,
                 data={"days": [d.isoformat() for d in days], "axis": day_axis(days),
                       "managers": [a, b], "daily": {a: da, b: db}, "cum": {a: ca, b: cb}})


def daily_margins(mu, cfg, days, series, team) -> dict:
    fid = "daily_margins"
    if isinstance(series, str):
        return _unavailable(fid, mu, series, problem=series if "sum to" in series else None)
    da, db, ca, cb = series
    a, b, w, lo = mu["a"], mu["b"], mu["winner"], mu["loser"]
    margins = [_r2(x - y) for x, y in zip(da, db)]
    lw, played = loser_days(da, db) if lo == a else loser_days(db, da)
    if w is None:
        return _cand(fid, mu, why="a tie: no loser", measure={"days": played})
    share = lw / played if played else 0.0
    strength = share / cfg["loser_day_share_min"]
    eligible = played > 0 and share >= cfg["loser_day_share_min"] - 1e-9
    winners = [(a if m > 1e-9 else b if m < -1e-9 else None) for m in margins]
    finding = (f"{team[lo]} won {lw} of the {played} days with games and still lost by "
               f"{mu['margin_text']}.")
    aria = (f"Each day's margin, {team[a]} minus {team[b]}: {team[lo]} won {lw} of {played} days; "
            f"the days add up to {signed(sum(margins))} for {team[a]}")
    return _cand(fid, mu, eligible=eligible, strength=round(strength, 4) if eligible else 0.0,
                 tests=[("loser_day_share", share, strength)],
                 measure={"loser_days_won": lw, "days_with_games": played, "share": round(share, 4)},
                 why=f"the loser won {lw} of {played} days (trigger: a share of "
                     f"{p1(cfg['loser_day_share_min'])})",
                 caption=f"Who won each day {DOT} the day's margin in fantasy points",
                 finding=finding, aria=aria,
                 data={"days": [d.isoformat() for d in days], "axis": day_axis(days), "managers": [a, b],
                       "margins": margins, "day_winner": winners,
                       "total": _r2(sum(margins))})


# =============================================================================
# win % (win_pct_path)
# =============================================================================

def win_points(base, week: int, a: str, b: str):
    """[(datetime, win % a, win % b, label)] the hub's way, or None when the
    week has no win-% history file (weeks 1-3)."""
    from . import winprob_history as wh, hub_charts as hc
    p = wh.path_for(base, week)
    if not Path(p).is_file():
        return None
    rows = wh.read(base, week)
    cp = Path(base) / "output" / f"closing_line_week{week}.json"
    closing = json.loads(cp.read_text(encoding="utf-8")) if cp.is_file() else None
    return hc.winprob_points(a, b, rows, closing, None)


def swing_against(vals: list) -> tuple:
    """(points, from, to): the largest fall in a line from a point to a later
    low -- for the winner's line, how far the week swung toward the team that
    lost. Reaching 100% at the end is resolution, not a swing, so the rise
    never counts."""
    best = (0.0, None, None)
    for i, v in enumerate(vals):
        lo = min(vals[i:])
        if v - lo > best[0] + 1e-9:
            best = (_r2(v - lo), v, lo)
    return best


def win_pct_path(mu, cfg, days, points, team, tz) -> dict:
    fid = "win_pct_path"
    if points is None:
        return _unavailable(fid, mu, "no win-% history for this week (it began in week 4)")
    if not points:
        return _unavailable(fid, mu, "the win-% history has no row for this matchup")
    a, b, w = mu["a"], mu["b"], mu["winner"]
    who = w or a
    vals = [(pa if who == a else pb) for _dt, pa, pb, _l in points]
    swing, s_from, s_to = swing_against(vals)
    if w is None:                                          # a tie: either way
        other = swing_against([100.0 - v for v in vals])
        if other[0] > swing:
            swing, s_from, s_to = other[0], 100.0 - other[1], 100.0 - other[2]
    last_dt, la, lb, _l = max(points, key=lambda p: p[0])
    fav, fav_p = (a, la) if la > 50 else (b, lb) if lb > 50 else (None, 50.0)
    late_flip = fav is not None and w is not None and fav != w
    s1 = swing / cfg["swing_min"]
    s2 = (fav_p / 50.0) if late_flip else 0.0
    strength = max(s1, s2)
    eligible = swing >= cfg["swing_min"] - 1e-9 or late_flip
    t0 = datetime.combine(days[0], time(0), tzinfo=tz)
    t1 = datetime.combine(days[-1] + timedelta(days=1), time(0), tzinfo=tz)
    bits = []
    if swing >= cfg["swing_min"] - 1e-9 and w is not None:
        bits.append(f"{poss(team[w])} chance to win fell from {p1(s_from)}% to {p1(s_to)}% during the week, "
                    "and they won")
    if late_flip:
        bits.append(f"{team[fav]} was the {p1(fav_p)}% favorite at the last update and lost")
    aria = (f"{poss(team[who])} chance to win through the week: {p1(vals[0])}% at the start, as low as "
            f"{p1(min(vals))}% and as high as {p1(max(vals))}%, {p1(vals[-1])}% at the last update")
    return _cand(fid, mu, eligible=bool(eligible), strength=round(strength, 4) if eligible else 0.0,
                 tests=[("swing_against_winner", swing, s1), ("favourite_lost_pct", fav_p, s2)],
                 measure={"swing_against_winner": swing, "range": _r2(max(vals) - min(vals)),
                          "last_favourite": fav, "last_favourite_pct": _r2(fav_p), "favourite_lost": late_flip},
                 why=f"the line swung {p1(swing)} points toward the loser (trigger {p1(cfg['swing_min'])}); "
                     f"last favorite {fav or 'none'}{' lost' if late_flip else ''}",
                 caption=f"{poss(team[who])} chance to win {DOT} every priced line through the week",
                 finding=("; ".join(bits) + ".") if bits else "", aria=aria,
                 data={"manager": who, "t0": t0.isoformat(), "t1": t1.isoformat(),
                       "days": [d.isoformat() for d in days], "axis": day_axis(days),
                       "points": [[dt.isoformat(), _r2(v)] for (dt, _pa, _pb, _l), v in zip(points, vals)]})


# =============================================================================
# starts and rate
# =============================================================================

def starts_vs_rate(mu, cfg, report, team) -> dict:
    fid = "starts_vs_rate"
    ts = {t.get("manager"): t for t in report.get("team_stats") or []}
    a, b, w, lo = mu["a"], mu["b"], mu["winner"], mu["loser"]
    if any(ts.get(m, {}).get(k) is None for m in (a, b) for k in ("starts", "points_per_start")):
        return _unavailable(fid, mu, "the report's team_stats has no starts / points per start")
    st = {m: int(ts[m]["starts"]) for m in (a, b)}
    pps = {m: float(ts[m]["points_per_start"]) for m in (a, b)}
    gap = abs(st[a] - st[b])
    more = a if st[a] > st[b] else b if st[b] > st[a] else None
    cond = w is not None and more == w and pps[lo] > pps[w] and pts(pps[lo]) != pts(pps[w])    # C22: "36.2 to 36.2"
    eligible = cond and gap >= cfg["starts_gap_min"]
    strength = gap / cfg["starts_gap_min"]
    finding = (f"{team[w]} had {gap} more starts ({st[w]} to {st[lo]}); {team[lo]} scored more per start "
               f"({pts(pps[lo])} to {pts(pps[w])})." if cond else "")
    aria = (f"Starts: {team[a]} {st[a]}, {team[b]} {st[b]}. Points per start: {team[a]} {pts(pps[a])}, "
            f"{team[b]} {pts(pps[b])}")
    return _cand(fid, mu, eligible=bool(eligible), strength=round(strength, 4) if eligible else 0.0,
                 tests=[("starts_gap", gap, strength)],
                 measure={"starts_gap": gap, "more_starts_won": more == w and w is not None,
                          "loser_better_rate": bool(w and pps[lo] > pps[w])},
                 why=f"starts gap {gap} (trigger {p1(cfg['starts_gap_min'])}), the team with more starts "
                     f"{'won' if (w and more == w) else 'did not win'}, the loser's rate was "
                     f"{'better' if (w and pps[lo] > pps[w]) else 'not better'}",
                 caption=f"Volume against rate {DOT} starts, and fantasy points per start",
                 finding=finding, aria=aria,
                 data={"managers": [a, b], "starts": st, "points_per_start": {m: _r2(pps[m]) for m in (a, b)}})


# =============================================================================
# missed games (injury_cost): TS1's points lost (Nick, 12-07)
# =============================================================================

def points_lost(data, week: int, days: list, managers: list, base=None) -> dict:
    """{manager: {"points_lost", "starts_lost", "missed", "unvalued", "players":
    [{"player", "starts_lost", "points"}]}} for the week: team_stats.counts
    (the one definition; values on) and team_stats.who_it_cost. RAISES when
    the season can't be loaded (the caller records it)."""
    from . import team_stats as ts
    from .data_loader import CURRENT_SEASON
    S = ts.load_season(CURRENT_SEASON, base if base is not None else ts.ROOT, data=data, values=True)
    got = ts.counts(S, weeks=[int(week)], managers=list(managers), starts_lost=True, swaps=False,
                    keep_days=True)
    by = S.by_day()["by"]
    out = {}
    for m in managers:
        x = got.get(m)
        if x is None or int(week) not in x["weeks"]:
            raise ValueError(f"team stats has no week {week} for {m}")
        c = x["weeks"][int(week)]
        cost = ts.who_it_cost(x["days"], {d: by[(m, d)] for d, _c, _det in x["days"]})
        players = sorted(({"player": n, "starts_lost": int(v["starts_lost"]), "points": _r2(v["points"])}
                          for n, v in cost.items() if v["starts_lost"] > 0),
                         key=lambda r: (-r["points"], r["player"]))
        out[m] = {"points_lost": _r2(c.points_lost), "starts_lost": int(c.starts_lost),
                  "missed": int(c.missed_games), "unvalued": int(c.unvalued_missed), "players": players}
    return out


def injury_cost(mu, cfg, team, lost) -> dict:
    fid = "injury_cost"
    a, b, w, lo = mu["a"], mu["b"], mu["winner"], mu["loser"]
    if lost is None:
        return _unavailable(fid, mu, "no day-by-day logs passed (Step 6 passes them)")
    if isinstance(lost, str):
        return _unavailable(fid, mu, lost)
    if w is None:
        return _cand(fid, mu, why="a tie: no margin")
    if a not in lost or b not in lost:
        return _unavailable(fid, mu, "team stats' points lost has no row for this matchup")
    per = {t: {"total": lost[t]["points_lost"], "games": lost[t]["starts_lost"],
               "missed": lost[t]["missed"], "unvalued": lost[t]["unvalued"],
               "players": lost[t]["players"][:3]} for t in (a, b)}
    margin, printed = mu["margin"], mu["margin_text"]
    ratio = cfg["cost_to_margin_min"]
    est = per[lo]["total"]
    eligible = margin > 0 and est > margin * ratio
    strength = est / (margin * ratio) if margin > 0 else 0.0
    finding = (f"{poss(team[lo])} missed games cost {pts(est)} points ({per[lo]['games']} starts lost), "
               f"more than the {printed} margin.")
    aria = (f"Points lost to missed games, the starts they would have filled: {team[a]} {pts(per[a]['total'])} "
            f"({per[a]['games']} starts), {team[b]} {pts(per[b]['total'])} ({per[b]['games']} starts); "
            f"the margin was {printed}")
    return _cand(fid, mu, eligible=bool(eligible), strength=round(strength, 4) if eligible else 0.0,
                 tests=[("points_lost_to_margin", est / margin if margin > 0 else 0.0, strength)],
                 measure={"loser_points_lost": est, "margin": _r2(margin)},
                 why=f"the loser's points lost {pts(est)} against a {printed} margin "
                     f"(trigger: more than {p1(ratio)} times the margin)",
                 caption=f"What the missed games cost {DOT} points lost: the starts missed players would have filled",
                 finding=finding if eligible else "", aria=aria,
                 data={"managers": [a, b], "per": per, "margin": _r2(margin), "margin_text": printed, "loser": lo})


# =============================================================================
# bench points (What If?)
# =============================================================================

def bench_points(cfg, report, team) -> dict:
    fid = "bench_points"
    wi = ((report.get("what_if") or {}).get("manager_analysis") or {})
    if not wi:
        return _unavailable(fid, None, "the report has no what_if")
    margin_of = {m: (_r2(mu["margin"]), mu["margin_text"]) for mu in matchups(report) for m in (mu["a"], mu["b"])}
    rows = []
    for m, an in wi.items():
        if "total_potential_gain" not in an or "would_flip_matchup" not in an:
            return _unavailable(fid, None, "what_if lacks total_potential_gain / would_flip_matchup")
        mg, printed = margin_of.get(m, (0.0, pts(0.0)))
        rows.append({"manager": m, "gain": _r2(an["total_potential_gain"]),
                     "flips": bool(an["would_flip_matchup"]), "margin": mg, "margin_text": printed})
    rows.sort(key=lambda r: (-r["gain"], r["manager"]))
    flips = [r for r in rows if r["flips"]]
    strength = max([1.0] + [r["gain"] / r["margin"] for r in flips if r["margin"] > 0]) if flips else 0.0
    finding = "; ".join(f"{poss(team[r['manager']])} best lineup would have scored {pts(r['gain'])} more, "
                        f"enough to turn a {r['margin_text']} loss into a win" for r in flips)
    aria = "Points left on the bench, best lineup minus the one started: " + ", ".join(
        f"{team[r['manager']]} {pts(r['gain'])}" for r in rows)
    return _cand(fid, None, eligible=bool(flips), strength=round(strength, 4) if flips else 0.0,
                 tests=[("gain_to_margin", strength, strength)],
                 measure={"flippers": [r["manager"] for r in flips]},
                 why=(f"{len(flips)} team(s) would have flipped the result" if flips else
                      "no team's best lineup would have flipped its result"),
                 caption=f"Points left on the bench {DOT} best lineup minus the one started",
                 finding=(finding + ".") if flips else "", aria=aria, data={"rows": rows})


# =============================================================================
# a record falls (Fun Facts)
# =============================================================================

_WK = re.compile(r"\bWk (\d+)\b")
_DAY = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
# the season record_updates types that share an all-time record's name
UPDATE_TYPE = {"Highest Weekly Team Score": "highest_weekly_team_score",
               "Lowest Weekly Team Score": "lowest_weekly_team_score",
               "Highest Single Game": "highest_single_game",
               "Lowest Single Game": "lowest_single_game"}


def _this_week(entry: dict, week: int, days: list) -> bool:
    if not entry.get("is_current_season"):
        return False
    det = str(entry.get("detail") or "")
    m = _WK.search(det)
    if m:
        return int(m.group(1)) == int(week)
    d = _DAY.search(det)
    if d:
        return days[0].isoformat() <= d.group(1) <= days[-1].isoformat()
    return False


def _holder(e: dict) -> str:
    if e.get("player"):
        return f"{e['player']} ({e['manager']})" if e.get("manager") else str(e["player"])
    return str(e.get("holder") or e.get("manager") or "")


def fallen_records(report: dict, week: int, days: list) -> list:
    """Every ALL-TIME record (a record with entries from past seasons) whose
    top entry is from this week, with the old mark: the best entry from any
    other week, in the book's order."""
    rb = report.get("record_book") or {}
    ups = {}
    for u in report.get("record_updates") or []:
        ups.setdefault(u.get("type"), []).append(u)
    out = []
    for grp in ("team_records", "player_records", "rookie_records"):
        for rec in rb.get(grp) or []:
            es = sorted(rec.get("entries") or [], key=lambda e: e.get("rank", 0))
            if not es or not any(not e.get("is_current_season") for e in es):
                continue                                  # a season-only list: not an all-time record
            if not _this_week(es[0], week, days):
                continue
            old = next((e for e in es if not _this_week(e, week, days)), None)
            if old is None:
                continue
            new = es[0]
            upd = [u for u in ups.get(UPDATE_TYPE.get(rec["record"]), [])
                   if abs(float(u.get("value", 0)) - float(new["value"])) < 0.006]
            out.append({"record": rec["record"], "group": grp,
                        "new": {"value": new["value"], "holder": _holder(new), "season": new.get("season"),
                                "detail": new.get("detail")},
                        "old": {"value": old["value"], "holder": _holder(old), "season": old.get("season"),
                                "detail": old.get("detail")},
                        "update_value": upd[-1]["value"] if upd else None})
    return out


def _num_text(v) -> str:
    """A record's value: a count (a JSON int) whole, a measured value one decimal (DEC1; was two)."""
    return f"{v:,}" if isinstance(v, int) and not isinstance(v, bool) else p1(v)


def record_falls(cfg, report, week, days) -> dict:
    fid = "record_falls"
    if not (report.get("record_book") or {}).get("team_records"):
        return _unavailable(fid, None, "the report has no record book")
    fell = fallen_records(report, week, days)
    n = len(fell)
    eligible = n >= cfg["records_min"]
    strength = n / cfg["records_min"]
    f0 = fell[0] if fell else None
    finding = (f"An all-time league record fell: {f0['record']}, {_num_text(f0['new']['value'])} by "
               f"{f0['new']['holder']}; the old mark was {_num_text(f0['old']['value'])} by "
               f"{f0['old']['holder']} ({f0['old']['season']})." if f0 else "")
    aria = (f"New all-time record, {f0['record']}: {_num_text(f0['new']['value'])} by {f0['new']['holder']}. "
            f"The old record: {_num_text(f0['old']['value'])} by {f0['old']['holder']}, {f0['old']['season']}"
            if f0 else "")
    return _cand(fid, None, eligible=bool(eligible), strength=round(strength, 4) if eligible else 0.0,
                 tests=[("records", n, strength)],
                 measure={"records": n},
                 why=f"{n} all-time record(s) fell (trigger {p1(cfg['records_min'])})",
                 caption=f"A league record falls {DOT} {f0['record'].lower()}" if f0 else "",
                 finding=finding, aria=aria, data={"records": fell})


# =============================================================================
# title odds (Power Rankings)
# =============================================================================

def title_points(base, report: dict) -> dict:
    """{"weeks": [w...], "series": {manager: [odds...]}}: each earlier week's
    weekly-build row (its published report's own odds; the last row of that
    week by as_of), and this report's power rankings. A week with no such
    row is left out (no interpolation). From the final regular-season week on
    the power rankings hold the playoffs' odds (is_playoff_week), another race:
    no series (C3)."""
    from . import title_odds_history as toh
    week = int((report.get("metadata") or {})["week"])
    rows = toh.read(base)
    byw = {}
    for r in sorted(rows, key=lambda r: r["as_of"]):
        built = r.get("kind") == "weekly_build" or str(r.get("produced_by", "")).startswith("generate_stats_report")
        if built and r.get("week") is not None and int(r["week"]) < week and r.get("title_odds"):
            byw[int(r["week"])] = {m: float(v) for m, v in r["title_odds"].items()}
    now = {p["manager"]: float(p["title_odds"]) for p in report.get("power_rankings") or []
           if p.get("title_odds") is not None}
    if not now or report.get("is_playoff_week"):
        return {"weeks": [], "series": {}}
    byw[week] = now
    weeks = sorted(byw)
    ms = list(now)
    return {"weeks": weeks, "series": {m: [(_r2(byw[w][m]) if m in byw[w] else None) for w in weeks]
                                       for m in ms}}


def title_odds_path(cfg, report, team, tp) -> dict:
    fid = "title_odds_path"
    week = int((report.get("metadata") or {})["week"])
    if isinstance(tp, str):
        return _unavailable(fid, None, tp)
    if report.get("is_playoff_week"):
        return _unavailable(fid, None, "the League Champion is decided: the report's odds are the playoffs'")
    if tp is None or not tp["weeks"]:
        return _unavailable(fid, None, "no title odds in the report")
    if week - 1 not in tp["weeks"]:
        return _unavailable(fid, None, f"the title-odds history has no week-{week - 1} row (the last issue)")
    i0, i1 = tp["weeks"].index(week - 1), tp["weeks"].index(week)
    moves = {m: _r2(s[i1] - s[i0]) for m, s in tp["series"].items() if s[i0] is not None and s[i1] is not None}
    if not moves:
        return _unavailable(fid, None, f"no manager has odds at both week {week - 1} and week {week}")
    top = max(moves, key=lambda m: (abs(moves[m]), m))
    mv = abs(moves[top])
    eligible = mv >= cfg["move_min"] - 1e-9
    strength = mv / cfg["move_min"]
    finding = (f"{poss(team[top])} title odds moved {signed(moves[top])} points since the last issue, to "
               f"{p1(tp['series'][top][i1])}%.")
    aria = ("Title odds by week: " + "; ".join(
        f"{team[m]} {p1(tp['series'][m][i1])}% ({signed(moves[m])} since week {week - 1})"
        for m in sorted(moves, key=lambda m: -tp["series"][m][i1])))
    return _cand(fid, None, eligible=bool(eligible), strength=round(strength, 4) if eligible else 0.0,
                 tests=[("biggest_move", mv, strength)],
                 measure={"biggest_move": moves[top], "manager": top},
                 why=f"biggest move {signed(moves[top])} points ({top}; trigger {p1(cfg['move_min'])})",
                 caption=f"Title odds this season {DOT} the League Champion, after each week",
                 finding=finding if eligible else "", aria=aria,
                 data={"weeks": tp["weeks"], "series": tp["series"]})


# =============================================================================
# NL1B: the sources the other eight share
# =============================================================================

GROUPS = ("G", "F", "C")
GROUP_NAMES = {"G": "guards", "F": "forwards", "C": "centers"}
REPORT_GROUPS = {"G": "guard", "F": "forward", "C": "center"}
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
NIGHTS_SHOWN = 10            # potw_nights: his last games, as many as a phone's width reads
PICKUPS_SHOWN = 3            # waiver_pickups: the best three


def _sources(base, data, week, rows, actuals, transactions, ledger) -> tuple:
    """What was not passed is read: this week's team_stats rows from `data`;
    player_actuals, the transaction log and the move ledger from `base` (only
    with `data`: a report re-rendered without the logs draws none of these).
    An error is a SourceError, recorded, never drawn."""
    def read(have, what, fn):
        if have is not None or data is None:
            return have
        try:
            return fn()
        except Exception as e:                                   # noqa: BLE001 -- recorded, never drawn
            return SourceError(f"{what}: {type(e).__name__}: {e}")

    def _rows():
        from . import team_stats as ts
        return [r for r in ts.season_from_data(data).rows if r.week == int(week)]

    def _actuals():
        from . import player_actuals as pa
        return pa.load(base)

    def _tx():
        from . import transaction_log as tl
        return tl.transactions(base)

    def _ledger():
        from . import move_ledger as ml
        return ml.entries(ml.read_rows(base), ml.read_states(base))
    return (read(rows, "team stats' rows", _rows), read(actuals, "data/player_actuals.json", _actuals),
            read(transactions, "the transaction log", _tx), read(ledger, "the move ledger", _ledger))


def built_after_close(report: dict) -> bool:
    """Whether the report was built after week N+1's window closed, so its
    rosters are the ones that play week N+1 (metadata.lines, 5g s.7: the
    closing line exists only after the close; "own" says which side)."""
    ln = (report.get("metadata") or {}).get("lines")
    if not isinstance(ln, dict):
        return False
    return ln.get("source") == "closing" or bool(ln.get("after_close"))


NOT_FINAL = "the report was built before the window closed: next week's rosters can still change"


def started_points(rows: list) -> dict:
    """{manager: started points} of the week's team_stats rows."""
    out = {}
    for r in rows:
        if r.starter and r.appeared:
            out[r.manager] = out.get(r.manager, 0.0) + r.fp
    return {m: _r2(v) for m, v in out.items()}


def _rows_off_score(rows: list, report: dict) -> Optional[str]:
    """The rows' started points against the report's scores: what doesn't
    match, or None."""
    got = started_points(rows)
    bad = [f"{m}'s starts sum to {pts(got.get(m, 0.0))}, the report's score is {pts(sc)}"
           for mu in matchups(report) for m, sc in ((mu["a"], mu["score_a"]), (mu["b"], mu["score_b"]))
           if abs(got.get(m, 0.0) - sc) > 0.011]
    return "; ".join(bad) or None


def _md(iso: str) -> str:
    d = date.fromisoformat(str(iso)[:10])
    return f"{d.month}/{d.day}"


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _and(names: list) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


# =============================================================================
# Player of the Week: his nights
# =============================================================================

def hot_run(games: list, bar: float, since: str) -> int:
    """The straight games over `bar` he is on: up to his last game, which is on
    or after `since` (0 when it wasn't over the bar: a run it ended is not one
    he "has gone", C15). games: [(iso, points)] in order."""
    if not games or games[-1][0] < since:
        return 0
    run = 0
    for _iso, p in reversed(games):
        if p <= bar:
            break
        run += 1
    return run


def his_games(actuals: dict, name: str, first: date, last: date):
    """[(iso, points)] of every game he played in [first, last]
    (player_actuals' days, by any spelling, rostered now or not), or a
    SourceError when he or a day is missing."""
    from . import player_actuals as pa
    his = pa.find_days(actuals, name)
    if his is None:
        return SourceError(f"{name} is not in data/player_actuals.json")
    want = [d.isoformat() for d in pa.days_between(first, last)]
    gone = [d for d in want if d not in his]
    if gone:
        return SourceError(f"data/player_actuals.json lacks {name} on {gone[0]}"
                           + (f" and {len(gone) - 1} more" if len(gone) > 1 else ""))
    return [(d, float(his[d][0])) for d in want if his[d][1]]


def potw_nights(cfg, report, days, team, actuals, rows) -> dict:
    fid = "potw_nights"
    w = (report.get("player_of_week") or {}).get("winner") or {}
    if not w.get("player_name"):
        return _unavailable(fid, None, "the report has no Player of the Week")
    if actuals is None or rows is None:
        return _unavailable(fid, None, "no player_actuals or logs passed (Step 6 reads them)")
    for src in (actuals, rows):
        if isinstance(src, str):
            return _unavailable(fid, None, src)
    name, mgr = w["player_name"], w["manager"]
    first, last = days[0].isoformat(), days[-1].isoformat()
    games = his_games(actuals, name, date.fromisoformat(actuals["first_day"]), days[-1])
    if isinstance(games, str):
        return _unavailable(fid, None, games)
    prior = [p for d, p in games if d < first]
    week_games = [(d, p) for d, p in games if d >= first]
    started = {r.date for r in rows if r.manager == mgr and r.player == name and r.starter and r.appeared}
    tot = sum(p for d, p in week_games if d in started)
    if abs(tot - float(w["total_fp"])) > 0.011 or len(started) != int(w["games"]):
        why = (f"{poss(name)} starts add up to {pts(tot)} in {len(started)} games in the players' daily numbers, "
               f"the report has {pts(w['total_fp'])} in {int(w['games'])}")
        return _unavailable(fid, None, why, problem=why)
    if not prior:
        return _unavailable(fid, None, f"{name} has no game before this week: no average to draw")
    avg = sum(prior) / len(prior)
    best_d, best = max(week_games, key=lambda g: g[1])
    run = hot_run(games, cfg["streak_over"] * avg, first) if len(prior) >= cfg["streak_prior_games_min"] else 0
    s1, s2 = best / cfg["night_min"], run / cfg["streak_min"]
    ok = best >= cfg["night_min"] - 1e-9 or run >= cfg["streak_min"]
    bits = []
    if best >= cfg["night_min"] - 1e-9:
        bits.append(f"{name} scored {pts(best)} on {WEEKDAYS[date.fromisoformat(best_d).weekday()]}")
    if run >= cfg["streak_min"]:
        bits.append((f"{name} has" if not bits else "he has") + f" gone {run} straight games more than "
                    f"{p1(100 * (cfg['streak_over'] - 1))}% over his average")
    shown = games[-NIGHTS_SHOWN:]
    sat = [d for d, _p in shown if d >= first and d not in started]
    aria = (f"{poss(name)} last {len(shown)} games, the week's in his team's color: "
            + ", ".join(f"{_md(d)} {pts(p)}" for d, p in shown)
            + f". His average before the week was {pts(avg)}")
    return _cand(fid, None, eligible=bool(ok), strength=round(max(s1, s2), 4) if ok else 0.0,
                 tests=[("best_night", best, s1), ("streak", run, s2)],
                 measure={"best_night": _r2(best), "streak": run, "average_before": _r2(avg),
                          "games_before": len(prior)},
                 why=(f"his best night {pts(best)} (trigger {p1(cfg['night_min'])}); {run} straight games more than "
                      f"{p1(100 * (cfg['streak_over'] - 1))}% over his average (trigger {p1(cfg['streak_min'])}"
                      + ("" if len(prior) >= cfg["streak_prior_games_min"] else
                         f"; not counted: {len(prior)} games before the week") + ")"),
                 caption=(f"{poss(name)} last {len(shown)} games {DOT} this week in color, dashed: his "
                          "average before it" + (f" {DOT} benched {', '.join(_md(d) for d in sat)}" if sat else "")),
                 finding=("; ".join(bits) + f". His average before the week was {pts(avg)}.") if bits else "",
                 aria=aria,
                 data={"player": name, "manager": mgr, "average": _r2(avg),
                       "games": [{"day": d, "points": _r2(p), "week": d >= first, "started": d in started}
                                 for d, p in shown]})


# =============================================================================
# Fun Facts: a day that stood out
# =============================================================================

def by_weekday(rows: list) -> list:
    """[{"weekday" 0-6, "points", "starts", "per_start"}] of the league's
    starts, Monday first; a weekday nobody started a game is left out. Two of
    a weekday (a 14-day week) are pooled: all their points over all their
    starts."""
    from .team_stats import points_per_start
    got = {}
    for r in rows:
        if r.starter and r.appeared:
            x = got.setdefault(date.fromisoformat(r.date).weekday(), [0.0, 0])
            x[0] += r.fp
            x[1] += 1
    return [{"weekday": k, "points": _r2(p), "starts": n, "per_start": points_per_start(p, n)}
            for k, (p, n) in sorted(got.items())]


def standout(per: list, starts_min: float) -> Optional[dict]:
    """The weekday furthest above the others' points per start (all their
    points over all their starts), among those with `starts_min` starts:
    {"weekday", "above" (0.2 = 20%), "others"}; None with fewer than two
    weekdays or none big enough."""
    P, N = sum(d["points"] for d in per), sum(d["starts"] for d in per)
    best = None
    for d in per:
        rest = N - d["starts"]
        if d["starts"] < starts_min or rest <= 0 or P - d["points"] <= 0:
            continue
        others = (P - d["points"]) / rest
        x = {"weekday": d["weekday"], "above": d["per_start"] / others - 1, "others": others}
        if best is None or x["above"] > best["above"] + 1e-12:
            best = x
    return best


def standout_day(cfg, report, days, rows) -> dict:
    fid = "standout_day"
    if rows is None:
        return _unavailable(fid, None, "no logs passed (Step 6 passes them)")
    if isinstance(rows, str):
        return _unavailable(fid, None, rows)
    off = _rows_off_score(rows, report)
    if off:
        return _unavailable(fid, None, off, problem=off)
    per = by_weekday(rows)
    top = standout(per, cfg["starts_min"])
    if top is None:
        return _unavailable(fid, None, f"no weekday had {p1(cfg['starts_min'])} starts")
    above = 100 * top["above"]
    ok = above >= cfg["above_min_pct"] - 1e-9
    d = [x for x in per if x["weekday"] == top["weekday"]][0]
    nm = WEEKDAYS[top["weekday"]]
    two = len(days) > 7
    finding = (f"{nm}{'s' if two else ''} ran {pts(d['per_start'])} points a start across the league "
               f"({d['starts']} starts), {p1(above)}% above the other days' {pts(top['others'])}.")
    aria = ("The league's fantasy points per start by weekday: "
            + ", ".join(f"{WEEKDAYS[x['weekday']]} {pts(x['per_start'])} ({x['starts']} starts)" for x in per)
            + f". {nm} was {p1(above)}% above the other days' {pts(top['others'])}")
    return _cand(fid, None, eligible=bool(ok), strength=round(above / cfg["above_min_pct"], 4) if ok else 0.0,
                 tests=[("above_pct", above, above / cfg["above_min_pct"])],
                 measure={"weekday": nm, "above_pct": _r2(above), "starts": d["starts"]},
                 why=f"{nm} was {p1(above)}% above the other days' points per start (trigger "
                     f"{p1(cfg['above_min_pct'])}%, from {p1(cfg['starts_min'])} starts)",
                 caption=f"The league's points per start by weekday {DOT} starts under each day, dashed: the other days",
                 finding=finding if ok else "", aria=aria,
                 data={"days": [dict(x, per_start=_r2(x["per_start"])) for x in per], "top": top["weekday"],
                       "others": _r2(top["others"])})


# =============================================================================
# What If?: the one swap
# =============================================================================

def one_swap(cfg, report, team) -> dict:
    fid = "one_swap"
    wi = ((report.get("what_if") or {}).get("manager_analysis") or {})
    if not wi:
        return _unavailable(fid, None, "the report has no what_if")
    if any("best_swap" not in an for an in wi.values()):
        return _unavailable(fid, None, "what_if has no best_swap (a report from before NL1B)")
    best = None
    for mu in matchups(report):
        lo = mu["loser"]
        sw = (wi.get(lo) or {}).get("best_swap") if lo else None
        if not sw or mu["margin"] <= 0:
            continue
        x = {"mu": mu, "swap": sw, "ratio": float(sw["gain"]) / mu["margin"]}
        if best is None or x["ratio"] > best["ratio"] + 1e-12:
            best = x
    if best is None:
        return _cand(fid, None, why="no losing team had a swap that gains", measure={"gain_to_margin": 0.0})
    mu, sw, lo, w = best["mu"], best["swap"], best["mu"]["loser"], best["mu"]["winner"]
    own = mu["score_a"] if lo == mu["a"] else mu["score_b"]
    opp = mu["score_b"] if lo == mu["a"] else mu["score_a"]
    after = _r2(own + float(sw["gain"]))
    ok = best["ratio"] > cfg["gain_to_margin_min"] + 1e-9
    day = WEEKDAYS[date.fromisoformat(str(sw["date"])[:10]).weekday()]
    finding = (f"Starting {sw['bench_player']} ({pts(sw['bench_player_fp'])}) over {sw['starter_replaced']} "
               f"({pts(sw['starter_fp'])}) on {day} would have won it for {team[lo]}: {pts(after)} to "
               f"{pts(opp)} instead of a {mu['margin_text']} loss.")
    aria = (f"{team[lo]} scored {pts(own)} as started and {pts(after)} with {sw['bench_player']} in for "
            f"{sw['starter_replaced']}; {team[w]} scored {pts(opp)}")
    return _cand(fid, None, eligible=bool(ok), strength=round(best["ratio"] / cfg["gain_to_margin_min"], 4) if ok else 0.0,
                 tests=[("gain_to_margin", best["ratio"], best["ratio"] / cfg["gain_to_margin_min"])],
                 measure={"gain_to_margin": round(best["ratio"], 4), "manager": lo},
                 why=f"{poss(lo)} best swap gained {pts(sw['gain'])} against a {mu['margin_text']} loss (trigger: "
                     f"more than {p1(cfg['gain_to_margin_min'])} times the margin)",
                 caption=f"One swap {DOT} {sw['bench_player']} for {sw['starter_replaced']}, {day}",
                 finding=finding if ok else "", aria=aria,
                 data={"manager": lo, "opponent": w, "before": _r2(own), "after": after, "opponent_score": _r2(opp),
                       "swap": {k: sw[k] for k in ("date", "bench_player", "bench_player_fp", "starter_replaced",
                                                   "starter_fp", "slot", "gain")}})


# =============================================================================
# Power Rankings: next week's games
# =============================================================================

_GRID_KEYS = ("week", "start_date", "end_date", "nba_games_by_day", "free_agent_pool_size", "weekly_add_budget",
              "add_data_synced")
_GRID_DAY = ("date", "started", "benched", "open_slots", "benched_players", "fillable", "injured_with_game")


def next_week_games(cfg, report, team, final: bool) -> dict:
    fid = "next_week_games"
    from .games_grid import build_grid
    grid = build_grid(report)
    if grid is None:
        return _unavailable(fid, None, "the report has no games grid for next week")
    if not final:
        return _unavailable(fid, None, NOT_FINAL)
    st = {r["manager"]: r["startable"] for r in grid["rows"]}
    off = [f"{r['manager']}'s days sum to {sum(c.get('started', 0) for c in r['cells'])} starts, the grid says "
           f"{r['startable']}" for r in grid["rows"] if sum(c.get("started", 0) for c in r["cells"]) != r["startable"]]
    if off:
        return _unavailable(fid, None, "; ".join(off), problem="; ".join(off))
    hi, lo = max(st.values()), min(st.values())
    spread = hi - lo
    ok = spread >= cfg["spread_min"]
    most, few = [team[m] for m in st if st[m] == hi], [team[m] for m in st if st[m] == lo]
    finding = (f"{_and(most)} {'has' if len(most) == 1 else 'have'} the most starts in week {grid['week']}, {hi}; "
               f"{_and(few)} {'has' if len(few) == 1 else 'have'} the fewest, {lo}.")
    aria = (f"Week {grid['week']}'s starts, day by day: "
            + "; ".join(f"{team[r['manager']]} {r['startable']} ("
                        + ", ".join("none" if c["off"] else str(c["started"]) for c in r["cells"]) + ")"
                        for r in grid["rows"]))
    up = report["schedule_strength"]["upcoming_week"]
    slim = {k: up.get(k) for k in _GRID_KEYS}
    slim["managers"] = {m: {"startable_games": x["startable_games"],
                            "unmatched_players": list(x.get("unmatched_players") or []),
                            "daily_detail": [{k: d.get(k) for k in _GRID_DAY if k in d} for d in x["daily_detail"]]}
                        for m, x in up["managers"].items()}
    return _cand(fid, None, eligible=bool(ok), strength=round(spread / cfg["spread_min"], 4) if ok else 0.0,
                 tests=[("spread", spread, spread / cfg["spread_min"])],
                 measure={"spread": spread, "starts": st},
                 why=f"starts spread {spread} ({hi} to {lo}; trigger {p1(cfg['spread_min'])})",
                 caption=f"Week {grid['week']}'s games {DOT} the starts that fit each lineup, day by day",
                 finding=finding if ok else "", aria=aria,
                 data={"starts": st, "report": {"schedule_strength": {"upcoming_week": slim}}})


# =============================================================================
# Power Rankings: luck
# =============================================================================

def rank_spans(vals: dict) -> dict:
    """{key: (first, last)}: the places, highest value first, that `key` shares
    with everyone level with it ((2, 2) alone; (2, 3) in a two-way tie)."""
    return {k: (1 + sum(1 for x in vals.values() if x > v + 1e-9), sum(1 for x in vals.values() if x >= v - 1e-9))
            for k, v in vals.items()}


def rank_gap(a: tuple, b: tuple) -> int:
    """Places between two spans; 0 when they overlap, so a tie never makes
    a gap."""
    return max(0, a[0] - b[1], b[0] - a[1])


def _place(span: tuple) -> str:
    return ordinal(span[0]) if span[0] == span[1] else f"tied for {ordinal(span[0])}"


def luck(cfg, report, team) -> dict:
    fid = "luck"
    li = (report.get("luck_index") or {}).get("managers") or {}
    st = {r["manager"]: r["record"] for r in report.get("current_standings") or []}
    if not li or set(li) != set(st):
        return _unavailable(fid, None, "the report has no luck index for every team in the standings")
    from .data_loader import parse_record_string
    recs = {m: parse_record_string(r) for m, r in st.items()}
    wins = {m: float(r.standing) for m, r in recs.items()}
    games = {m: r.games for m, r in recs.items()}
    if any(abs(wins[m] - float(li[m]["actual_wins"])) > 0.051 or games[m] != int(li[m]["games_played"]) for m in li):
        return _unavailable(fid, None, "the standings and the luck index cover different weeks (the regular "
                                       "season is over)")
    if not all(games.values()):
        return _unavailable(fid, None, "no games played")
    by_rec = rank_spans({m: wins[m] / games[m] for m in li})
    by_pts = rank_spans({m: float(li[m]["points_for"]) for m in li})
    gaps = {m: rank_gap(by_rec[m], by_pts[m]) for m in li}
    order = [r["manager"] for r in report["current_standings"]]
    top = max(order, key=lambda m: (gaps[m], -order.index(m)))
    g = gaps[top]
    ok = g >= cfg["rank_gap_min"]
    finding = (f"{team[top]} is {_place(by_pts[top])} in points and {_place(by_rec[top])} by record ({st[top]}).")
    aria = ("Average points for and against, with the record: "
            + "; ".join(f"{team[m]} {pts(li[m]['avg_points_for'])} for, {pts(li[m]['avg_points_against'])} against, "
                        f"{st[m]}" for m in order))
    return _cand(fid, None, eligible=bool(ok), strength=round(g / cfg["rank_gap_min"], 4) if ok else 0.0,
                 tests=[("rank_gap", g, g / cfg["rank_gap_min"])],
                 measure={"rank_gap": g, "manager": top},
                 why=f"{top} is {_place(by_rec[top])} by record and {_place(by_pts[top])} in points: a gap of {g} "
                     f"(trigger {p1(cfg['rank_gap_min'])}; level records share a place)",
                 caption=f"Luck {DOT} points scored and points allowed, the average week",
                 finding=finding if ok else "", aria=aria,
                 data={"rows": [{"manager": m, "record": st[m], "for": float(li[m]["avg_points_for"]),
                                 "against": float(li[m]["avg_points_against"]), "by_record": _place(by_rec[m]),
                                 "by_points": _place(by_pts[m])} for m in order], "top": top})


# =============================================================================
# Stats Corner: waiver pickups
# =============================================================================

def _same_name(a: str, b: str) -> bool:
    from .data_loader import PlayerIndex
    return a == b or PlayerIndex({b: b}).get(a) is not None


def dropped_for(transactions: list, ledger: list, manager: str, player: str, day: str) -> Optional[str]:
    """Who `manager` dropped for `player` on `day` (the add's league day), or
    None when no one player can be named. A voided add and the drop that it
    undoes (or that undoes it) never happened: both come out, and the moves
    they sat in are read as one (12-21: +Bridges -Randle, then +Randle [void]
    -Murphy, is +Bridges -Murphy). Then:
      1. the drop in the same Yahoo add/drop;
      2. else the drop his chat claim named (the move ledger's one-for-one
         entry for that window), when Yahoo has that drop that day;
      3. else, once those pairs are out, the one drop left that day against
         the one add left, or a drop on its own followed at once by this add
         on its own."""
    moves, move = [], {}                    # [kind, name, transaction] in order; transaction -> its move
    for i, t in enumerate(transactions):
        if t["league_day"] != day or t["type"] == "trade":
            continue
        void = {r["player"] for r in t.get("rulings") or [] if r["kind"] == "void"}
        adds = [p["name"] for p in t["players"] if p["action"] == "add" and p["to"].get("manager") == manager]
        drops = [p["name"] for p in t["players"] if p["action"] == "drop" and p["from"].get("manager") == manager]
        moves += [["void" if a in void else "add", a, i] for a in adds] + [["drop", d, i] for d in drops]
        move[i] = i
    for v in [x for x in moves if x[0] == "void"]:
        at = moves.index(v)
        moves.remove(v)
        undone = ([x for x in reversed(moves[:at]) if x[0] == "drop" and _same_name(v[1], x[1])]
                  + [x for x in moves[at:] if x[0] == "drop" and _same_name(v[1], x[1])])
        if undone:                          # the drop it took back, else the drop that took it back
            moves.remove(undone[0])
            one, other = move[v[2]], move[undone[0][2]]
            move = {k: one if g == other else g for k, g in move.items()}
    pairs = []
    for g in dict.fromkeys(move[x[2]] for x in moves):
        adds = [x for x in moves if move[x[2]] == g and x[0] == "add"]
        drops = [x for x in moves if move[x[2]] == g and x[0] == "drop"]
        if len(adds) == 1 and len(drops) == 1:
            pairs.append((adds[0][1], drops[0][1]))
            moves = [x for x in moves if move[x[2]] != g]
    singles = [(k, n) for k, n, _i in moves]
    for a, d in pairs:
        if _same_name(player, a):
            return d
    for e in ledger:
        p = e.get("parsed") or {}
        if (e.get("voided") or e.get("kind") != "move" or p.get("manager") != manager
                or str(e.get("window"))[:10] != day or len(p.get("add") or []) != 1 or len(p.get("drop") or []) != 1):
            continue
        a = next((x for x in singles if x[0] == "add" and _same_name(p["add"][0], x[1])), None)
        d = next((x for x in singles if x[0] == "drop" and _same_name(p["drop"][0], x[1])), None)
        if a and d:
            if _same_name(player, a[1]):
                return d[1]
            singles.remove(a)
            singles.remove(d)
    i = next((i for i, x in enumerate(singles) if x[0] == "add" and _same_name(player, x[1])), None)
    if i is None:
        return None
    kinds = [k for k, _n in singles]
    if kinds.count("add") == 1 and kinds.count("drop") == 1:
        return next(n for k, n in singles if k == "drop")
    if i >= 1 and kinds[i - 1] == "drop" and (i == 1 or kinds[i - 2] != "drop") \
            and (i + 1 == len(kinds) or kinds[i + 1] != "add"):
        return singles[i - 1][1]
    return None


def week_ranks(rows: list) -> list:
    """[(manager, player, started points)] of the week, most first."""
    got = {}
    for r in rows:
        if r.starter and r.appeared:
            got[(r.manager, r.player)] = got.get((r.manager, r.player), 0.0) + r.fp
    return [(m, n, _r2(v)) for (m, n), v in sorted(got.items(), key=lambda kv: (-round(kv[1], 2), kv[0][1]))]


def waiver_pickups(cfg, report, days, team, rows, actuals, transactions, ledger) -> dict:
    fid = "waiver_pickups"
    roi = (report.get("waiver_roi") or {}).get("managers")
    if not roi:
        return _unavailable(fid, None, "the report has no waiver ROI")
    for src in (rows, actuals, transactions, ledger):
        if src is None:
            return _unavailable(fid, None, "no logs, player_actuals or moves passed (Step 6 reads them)")
        if isinstance(src, str):
            return _unavailable(fid, None, src)
    off = _rows_off_score(rows, report)
    if off:
        return _unavailable(fid, None, off, problem=off)
    n = int(cfg["top_n"])
    adds = {}
    for m, q in roi.items():
        for a in q.get("adds") or []:
            k = (m, a["player_name"])
            if k not in adds or a["date"] > adds[k]["date"]:     # his latest add is the stint he is in
                adds[k] = a
    ranked = week_ranks(rows)
    hits = [(i + 1, m, p, v) for i, (m, p, v) in enumerate(ranked[:n]) if (m, p) in adds]
    first_up = next((i + 1 for i, (m, p, _v) in enumerate(ranked) if (m, p) in adds), None)
    if not hits:
        return _cand(fid, None, measure={"best_rank": first_up},
                     why=f"no pickup in the week's top {n} (the best was {ordinal(first_up) if first_up else 'none'})")
    out, bad = [], []
    for rk, m, p, v in hits[:PICKUPS_SHOWN]:
        a = adds[(m, p)]
        d0 = date.fromisoformat(a["date"])
        who = dropped_for(transactions, ledger, m, p, a["date"])
        got = [his_games(actuals, x, d0, days[-1]) for x in (p, who) if x is not None]
        for x in got:
            if isinstance(x, str):
                return _unavailable(fid, None, x)
        mine = sum(v2 for _d, v2 in got[0])
        theirs = _r2(sum(v2 for _d, v2 in got[1])) if who is not None else None
        if abs(mine - float(a["total_fp"])) > 0.011:
            bad.append(f"{p} has {pts(mine)} since {_md(a['date'])} in the players' daily numbers, the report's "
                       f"waiver numbers say {pts(a['total_fp'])}")
        out.append({"player": p, "manager": m, "rank": rk, "week_points": v, "since": a["date"],
                    "points": _r2(float(a["total_fp"])), "dropped": who, "dropped_points": theirs})
    if bad:
        return _unavailable(fid, None, "; ".join(bad), problem="; ".join(bad))
    b = out[0]
    strength = 1 + (n - b["rank"]) / n
    finding = (f"{b['player']}, picked up by {team[b['manager']]} on {_md(b['since'])}, was {ordinal(b['rank'])} in the "
               f"league this week with {pts(b['week_points'])}. He has {pts(b['points'])} since the add"
               + (f"; {b['dropped']}, dropped for him, has {pts(b['dropped_points'])}." if b["dropped"] else "."))
    aria = ("Points since each pickup: " + "; ".join(
        f"{x['player']} ({team[x['manager']]}, since {_md(x['since'])}) {pts(x['points'])}"
        + (f", {x['dropped']}, dropped for him, {pts(x['dropped_points'])}" if x["dropped"] else "") for x in out))
    return _cand(fid, None, eligible=True, strength=round(strength, 4),
                 tests=[("best_rank", b["rank"], strength)],
                 measure={"best_rank": b["rank"], "pickups_in_top": len(hits)},
                 why=f"{len(hits)} pickup(s) in the week's top {n}, the best {ordinal(b['rank'])}",
                 caption=f"Points since the add {DOT} gray: the player dropped for him, over the same days",
                 finding=finding, aria=aria, data={"rows": out, "top_n": n, "through": days[-1].isoformat()})


# =============================================================================
# Stats Corner: position mix
# =============================================================================

def shares(points: dict) -> dict:
    """{group: % of the points}."""
    t = sum(points.values())
    return {g: 100 * points[g] / t for g in GROUPS}


def position_mix(cfg, report, team) -> dict:
    fid = "position_mix"
    ts = report.get("team_stats") or []
    if not ts or any(not isinstance((t.get("positional_stats") or {}).get(k), dict)
                     for t in ts for k in REPORT_GROUPS.values()):
        return _unavailable(fid, None, "the report's team_stats has no points by position")
    rows, bad = [], []
    for t in ts:
        p = {g: float(t["positional_stats"][k]["total_fp"]) for g, k in REPORT_GROUPS.items()}
        if abs(sum(p.values()) - float(t["weekly_fp"])) > 0.03:             # three totals, each to the cent
            bad.append(f"{t['manager']}'s positions sum to {pts(sum(p.values()))}, his week was {pts(t['weekly_fp'])}")
        if sum(p.values()) <= 0:
            return _unavailable(fid, None, f"{t['manager']} scored nothing")
        rows.append({"manager": t["manager"], "points": {g: _r2(v) for g, v in p.items()},
                     "share": {g: _r2(v) for g, v in shares(p).items()}})
    if bad:
        return _unavailable(fid, None, "; ".join(bad), problem="; ".join(bad))
    top, g = max(((r, g) for r in rows for g in GROUPS), key=lambda x: x[0]["share"][x[1]])
    sh = top["share"][g]
    ok = sh >= cfg["share_min_pct"] - 1e-9
    aria = ("Each team's points by position: " + "; ".join(
        f"{team[r['manager']]} " + ", ".join(f"{GROUP_NAMES[k]} {p1(r['share'][k])}%" for k in GROUPS) for r in rows))
    return _cand(fid, None, eligible=bool(ok), strength=round(sh / cfg["share_min_pct"], 4) if ok else 0.0,
                 tests=[("share_pct", sh, sh / cfg["share_min_pct"])],
                 measure={"share_pct": sh, "manager": top["manager"], "position": g},
                 why=f"{top['manager']} got {p1(sh)}% from {GROUP_NAMES[g]} (trigger {p1(cfg['share_min_pct'])}%)",
                 caption=f"Where the points came from {DOT} guards, forwards and centers, this week",
                 finding=(f"{team[top['manager']]} got {p1(sh)}% of its points from {GROUP_NAMES[g]} "
                          f"({pts(top['points'][g])}).") if ok else "",
                 aria=aria, data={"rows": rows, "top": top["manager"], "position": g})


# =============================================================================
# Rumor Mill: trade fit
# =============================================================================

def position_strength(report: dict) -> Optional[dict]:
    """{manager: {G/F/C: projected FPPG on the roster}} from the report's
    schedule_strength rows, every rostered player, hurt or not: the total
    rumor_mill_analyzer.compute_position_needs compares."""
    from .data_loader import classify_position_group
    ms = ((report.get("schedule_strength") or {}).get("upcoming_week") or {}).get("managers")
    if not ms or any(not x.get("player_breakdown") for x in ms.values()):
        return None
    out = {}
    for m, x in ms.items():
        t = {g: 0.0 for g in GROUPS}
        for p in x["player_breakdown"]:
            t[classify_position_group(p["positions"])] += float(p["proj_fppg"])
        out[m] = t
    return out


def best_fit(pct: dict) -> Optional[dict]:
    """The best two-way fit: a is over the league average at `x` where b is
    under it, and b is over at `y` where a is under. fit = the smallest of the
    four percentages. None when no pair fits."""
    best = None
    ms = list(pct)
    for i, a in enumerate(ms):
        for b in ms[i + 1:]:
            for x in GROUPS:
                for y in GROUPS:
                    v = min(pct[a][x], -pct[b][x], pct[b][y], -pct[a][y])
                    if x != y and v > 0 and (best is None or v > best["fit"] + 1e-12):
                        best = {"a": a, "b": b, "x": x, "y": y, "fit": v}
    return best


def trade_fit(cfg, report, team, final: bool, deadline: date = None) -> dict:
    fid = "trade_fit"
    st = position_strength(report)
    if st is None:
        return _unavailable(fid, None, "the report has no player rows for next week's rosters")
    if not final:
        return _unavailable(fid, None, NOT_FINAL)
    if deadline is None:
        from .data_loader import league_rule
        deadline = date.fromisoformat(str(league_rule("yahoo_settings", "trade_deadline")))
    nxt = date.fromisoformat(report["schedule_strength"]["upcoming_week"]["start_date"])
    if nxt > deadline:                                           # the issue goes out the day next week opens
        return _unavailable(fid, None, f"the trade deadline ({_md(deadline.isoformat())}) has passed")
    rost = report.get("rosters") or {}
    names = {m: {p["player"] for p in x["player_breakdown"]}
             for m, x in report["schedule_strength"]["upcoming_week"]["managers"].items()}
    off = [m for m in names if set(rost.get(m) or []) != names[m]]
    if off:
        why = f"next week's player rows and the report's rosters differ for {', '.join(off)}"
        return _unavailable(fid, None, why, problem=why)
    avg = {g: sum(t[g] for t in st.values()) / len(st) for g in GROUPS}
    if any(v <= 0 for v in avg.values()):
        return _unavailable(fid, None, "a position has no projections (no games left)")
    pct = {m: {g: 100 * (t[g] / avg[g] - 1) for g in GROUPS} for m, t in st.items()}
    f = best_fit(pct)
    if f is None:
        return _cand(fid, None, why="no two teams' surplus and gap match both ways", measure={"fit_pct": 0.0})
    ok = f["fit"] >= cfg["fit_min_pct"] - 1e-9
    a, b, x, y = f["a"], f["b"], f["x"], f["y"]
    diff = {m: {g: _r2(st[m][g] - avg[g]) for g in GROUPS} for m in (a, b)}
    finding = (f"{team[a]} has {pts(diff[a][x])} more projected points a game at {GROUP_NAMES[x][:-1]} than the "
               f"league average and {team[b]} {pts(-diff[b][x])} fewer; at {GROUP_NAMES[y][:-1]} it's the reverse, "
               f"{team[b]} {pts(diff[b][y])} over and {team[a]} {pts(-diff[a][y])} under.")
    aria = ("Projected points per game by position against the league average: " + "; ".join(
        f"{team[m]} " + ", ".join(f"{GROUP_NAMES[g]} {signed(diff[m][g])}" for g in GROUPS) for m in (a, b)))
    return _cand(fid, None, eligible=bool(ok), strength=round(f["fit"] / cfg["fit_min_pct"], 4) if ok else 0.0,
                 tests=[("fit_pct", f["fit"], f["fit"] / cfg["fit_min_pct"])],
                 measure={"fit_pct": _r2(f["fit"]), "teams": [a, b], "positions": [x, y]},
                 why=f"{a} over at {x} and under at {y}, {b} the reverse, each by at least {p1(f['fit'])}% (trigger "
                     f"{p1(cfg['fit_min_pct'])}%)",
                 caption=f"Who has what the other needs {DOT} projected points a game over or under the league average",
                 finding=finding if ok else "", aria=aria,
                 data={"managers": [a, b], "diff": diff, "average": {g: _r2(v) for g, v in avg.items()},
                       "positions": [x, y]})


# =============================================================================
# candidates and the picker
# =============================================================================

def candidates(report: dict, cfg: dict, *, base=None, data=None, daily: dict = None,
               lost=None, title: dict = None, winprob=None, tz=None, actuals=None, rows=None,
               transactions=None, ledger=None, rosters_final: bool = None, history: dict = None) -> list:
    """Every candidate, in library order then matchup order. Data sources not
    passed are read: daily from `data` (week_state), actuals and the title
    history from `base`, win % from `base`. A source that can't be had makes
    its candidates unavailable, with the reason; a candidate's days that don't
    sum to the report's score is a PROBLEM, recorded, never drawn."""
    lib = cfg["library"]
    meta = report.get("metadata") or {}
    week = int(meta["week"])
    days = week_days(report)
    team = team_of(report)
    mus = matchups(report)
    if tz is None:
        from .league_clock import league_tz
        tz = league_tz()
    if daily is None and data is not None:
        try:
            daily = daily_points(data, week, days)
        except Exception as e:                                   # noqa: BLE001 -- recorded, never drawn
            daily = SourceError(f"the logs: {type(e).__name__}: {e}")
    if lost is None and data is not None:
        try:
            lost = points_lost(data, week, days, list(team), base)
        except Exception as e:                                   # noqa: BLE001 -- recorded, never drawn
            lost = SourceError(f"team stats' points lost: {type(e).__name__}: {e}")
    if title is None and base is not None:
        try:
            title = title_points(base, report)
        except Exception as e:                                   # noqa: BLE001 -- recorded, never drawn
            title = SourceError(f"the title-odds history: {type(e).__name__}: {e}")
    rows, actuals, transactions, ledger = _sources(base, data, week, rows, actuals, transactions, ledger)
    if rosters_final is None:
        rosters_final = built_after_close(report)
    out = []
    for mu in mus:
        if daily is None:
            series = "no day-by-day logs passed (Step 6 passes them)"
        elif isinstance(daily, str):
            series = daily
        else:
            series = _series(daily, mu, days)
        if winprob is not None:
            wp = winprob(mu["a"], mu["b"])
        elif base is not None:
            try:
                wp = win_points(base, week, mu["a"], mu["b"])
            except Exception as e:                               # noqa: BLE001
                wp = SourceError(f"the win-% history: {type(e).__name__}: {e}")
        else:
            wp = None
        per = {
            "game_flow": lambda: game_flow(mu, lib["game_flow"], days, series, team),
            "daily_margins": lambda: daily_margins(mu, lib["daily_margins"], days, series, team),
            "win_pct_path": lambda: (_unavailable("win_pct_path", mu, wp) if isinstance(wp, str)
                                     else win_pct_path(mu, lib["win_pct_path"], days, wp, team, tz)),
            "starts_vs_rate": lambda: starts_vs_rate(mu, lib["starts_vs_rate"], report, team),
            "injury_cost": lambda: injury_cost(mu, lib["injury_cost"], team, lost),
        }
        for fid in MATCHUP_FIGURES:
            out.append(per[fid]())
    out.append(bench_points(lib["bench_points"], report, team))
    out.append(record_falls(lib["record_falls"], report, week, days))
    out.append(title_odds_path(lib["title_odds_path"], report, team, title))
    eight = {
        "potw_nights": lambda c: potw_nights(c, report, days, team, actuals, rows),
        "standout_day": lambda c: standout_day(c, report, days, rows),
        "one_swap": lambda c: one_swap(c, report, team),
        "next_week_games": lambda c: next_week_games(c, report, team, rosters_final),
        "luck": lambda c: luck(c, report, team),
        "waiver_pickups": lambda c: waiver_pickups(c, report, days, team, rows, actuals, transactions, ledger),
        "position_mix": lambda c: position_mix(c, report, team),
        "trade_fit": lambda c: trade_fit(c, report, team, rosters_final),
    }
    for fid, fn in eight.items():
        try:
            out.append(fn(lib[fid]))
        except Exception as e:                                   # noqa: BLE001 -- a chart never stops the issue: a PROBLEM
            out.append(_unavailable(fid, None, SourceError(f"{type(e).__name__}: {e}")))
    if history is None:
        from . import nl_history
        history = nl_history.load()
    rank = {f: i for i, f in enumerate(LIBRARY)}
    out.sort(key=lambda c: (rank[c["id"]], -1 if c["matchup_index"] is None else c["matchup_index"]))
    for c in out:
        c["enabled"] = bool(lib[c["id"]]["enabled"])
        c["extreme"], c["extreme_why"] = extreme(c, history, cfg["repeat_if_strength"])
    return out


def extreme(c: dict, history: dict, repeat_if_strength: float) -> tuple:
    """(is it extreme, why): NL1B s.2. Each measure that fired (its strength
    at least 1) is held to the top 5% of every past team-week or matchup-week
    where history has it (nl_history: {figure: {measure: {"top5", ...}}}),
    else to "double the trigger" (strength >= repeat_if_strength)."""
    if not c["eligible"]:
        return False, "not eligible"
    hist = history["measures"].get(c["id"]) or {}
    why, hit = [], False
    for name, value, strength in c["tests"]:
        if strength < 1 - 1e-9:
            continue
        h = hist.get(name)
        if h is not None:
            top = h["top5"]
            ok = top is not None and value >= top - 1e-9
            why.append(f"{name} {p1(value)}, " + (f"the top 5% of {h['n']:,} past weeks starts at {p1(top)}"
                                                  if top is not None else
                                                  f"no value is rare enough in {h['n']:,} past weeks"))
        else:
            ok = strength >= repeat_if_strength - 1e-9
            why.append(f"{name} at {p1(strength)} times its trigger (no history: "
                       f"{p1(repeat_if_strength)} needed)")
        hit = hit or ok
    return hit, "; ".join(why)


def _key(c) -> tuple:
    return (-c["strength"], LIBRARY.index(c["id"]), c["matchup_index"] if c["matchup_index"] is not None else -1)


def pick(cands: list, cfg: dict, previous: list = (), *, all_enabled: bool = False) -> list:
    """The picks (s.4.3), in page order (section, then matchup). Each pick is
    its candidate dict. `previous`: the figure ids the previous published
    issue carried."""
    prev = set(previous or ())

    def ok(c):
        if not c["eligible"] or not c.get("available", True):
            return False
        if not all_enabled and not cfg["library"][c["id"]]["enabled"]:
            return False
        return c["id"] not in prev or bool(c["extreme"])

    pool = [c for c in cands if ok(c)]
    there = {c["id"] for c in pool}
    pool = [c for c in pool if STEPS_ASIDE.get(c["id"]) not in there]          # rule 8
    chosen = []
    # rule 2: per matchup, in order of each matchup's best strength
    by_mu = {}
    for c in pool:
        if c["section"] == 1:
            by_mu.setdefault(c["matchup_index"], []).append(c)
    order = sorted(by_mu, key=lambda i: (_key(min(by_mu[i], key=_key)), i))
    used = set()
    for i in order:
        cs = sorted(by_mu[i], key=_key)
        fresh = [c for c in cs if c["id"] not in used]
        c = (fresh or cs)[0]
        used.add(c["id"])
        chosen.append(c)
    # rule 3: one per other section
    by_sec = {}
    for c in pool:
        if c["section"] != 1:
            by_sec.setdefault(c["section"], []).append(c)
    for s in sorted(by_sec):
        chosen.append(sorted(by_sec[s], key=_key)[0])
    # rule 4: the cap, non-matchup figures dropped first
    cap = cfg["max_per_issue"]
    while len(chosen) > cap:
        others = [c for c in chosen if c["section"] != 1]
        victim = max(others or chosen, key=_key)                # the weakest (largest key)
        chosen.remove(victim)
    chosen.sort(key=lambda c: (c["section"], -1 if c["matchup_index"] is None else c["matchup_index"]))
    return chosen


# =============================================================================
# the previous issue (s.4.4), the glance tiles, the whole block
# =============================================================================

FIG_ATTR = re.compile(r'data-figure="([a-z0-9_]+)"')
PULL_CLASS = re.compile(r'class="[^"]*\blh-pull\b[^"]*"')


def previous_issue(base, week: int) -> dict:
    """{"week", "found", "figures": [ids], "pull_quote": bool, "note"} for the
    previous week's PUBLISHED issue: the archive's plaintext. No state file."""
    pw = int(week) - 1
    if pw < 1:
        return {"week": pw, "found": False, "figures": [], "pull_quote": False,
                "note": "no issue before week 1"}
    from . import hub_archive
    idx = hub_archive.load_index(base)
    entry = [e for e in idx.get("issues", []) if int(e["week"]) == pw]
    if not entry:
        return {"week": pw, "found": False, "figures": [], "pull_quote": False,
                "note": f"the archive has no issue {pw}: counted as none"}
    p = hub_archive.archive_dir(base) / entry[0]["plain"]
    if not p.is_file():
        raise FileNotFoundError(f"{p} is missing: the archive lists issue {pw}")
    return previous_from_html(pw, p.read_text(encoding="utf-8"))


def previous_from_html(pw: int, text: str) -> dict:
    """previous_issue's record for issue `pw` from its HTML: the figure ids it
    carried (data-figure) and whether it had a pull quote. The one reading:
    previous_issue (the archive's plaintext) and NL1c's re-render run (the
    issue it re-rendered just before) both use it."""
    figs = []
    for f in FIG_ATTR.findall(text):
        if f not in figs:
            figs.append(f)
    return {"week": int(pw), "found": True, "figures": figs, "pull_quote": bool(PULL_CLASS.search(text)),
            "note": f"issue {int(pw)} carried {', '.join(figs) if figs else 'no figure'}"
                    f"{' and a pull quote' if PULL_CLASS.search(text) else ''}"}


def predictions(prev_report: Optional[dict]) -> dict:
    """{(sorted pair): {"favorite", "underdog", "spread_dog", "fav_pct"}} from the
    previous report's lines (what that issue printed): the same reading Step
    6.5's upset detection uses (format_stats_report.load_last_week_betting_
    predictions): the favourite is the higher win prob, a on a tie."""
    out = {}
    la = (prev_report or {}).get("looking_ahead") or {}
    for p in la.get("matchup_previews") or []:
        bl = p.get("betting_line") or {}
        if not bl:
            continue
        a, b = bl.get("manager_a", p.get("manager_a")), bl.get("manager_b", p.get("manager_b"))
        pa, pb = float(bl.get("win_prob_a", 50)), float(bl.get("win_prob_b", 50))
        sa, sb = float(bl.get("spread_a", 0)), float(bl.get("spread_b", 0))
        fav, dog, sd = (a, b, sb) if pa >= pb else (b, a, sa)
        out[tuple(sorted([a, b]))] = {"favorite": fav, "underdog": dog, "spread_dog": sd,
                                      "fav_pct": max(pa, pb)}
    return out


def glance(report: dict, prev_report: Optional[dict] = None) -> dict:
    """The three tiles under the masthead, from the report (and the previous
    report's lines, what last issue printed)."""
    team = team_of(report)
    mus = matchups(report)
    days = week_days(report)
    if not mus:
        return {"days": len(days), "tiles": []}
    scores = [(mu["score_a"], mu["a"]) for mu in mus] + [(mu["score_b"], mu["b"]) for mu in mus]
    hs, hm = max(scores, key=lambda s: (s[0], s[1]))
    season_high = any(u.get("type") == "highest_weekly_team_score" and abs(float(u.get("value", 0)) - hs) < 0.006
                      for u in report.get("record_updates") or [])
    tiles = [{"label": "High score", "value": pts(hs),
              "ctx": team[hm] + (f" {DOT} season high" if season_high else "")}]
    decided = [mu for mu in mus if mu["winner"]]
    if decided:
        c = min(decided, key=lambda mu: (mu["margin"], mu["i"]))
        tiles.append({"label": "Closest game", "value": f"{c['margin_text']} pts",
                      "ctx": f"{team[c['winner']]} over {team[c['loser']]}"})
    preds = predictions(prev_report)
    known = [(mu, preds[tuple(sorted([mu["a"], mu["b"]]))]) for mu in decided
             if tuple(sorted([mu["a"], mu["b"]])) in preds]
    if known:
        won = sum(1 for mu, p in known if mu["winner"] == p["favorite"])
        dogs = [p["spread_dog"] for mu, p in known if mu["winner"] == p["underdog"]]
        ctx = "favorites won"
        if len(dogs) == 1:
            ctx += f" {DOT} the {signed(dogs[0])} dog won"
        elif dogs:
            ctx += f" {DOT} the " + " and ".join(signed(d) for d in dogs) + " dogs won"
        tiles.append({"label": "The lines", "value": f"{won} of {len(known)}", "ctx": ctx,
                      "source": f"week {int(report['metadata']['week']) - 1}'s report (the lines that issue printed)"})
    elif decided:
        big = max(decided, key=lambda mu: (mu["margin"], -mu["i"]))
        tiles.append({"label": "Biggest win", "value": f"{big['margin_text']} pts",
                      "ctx": f"{team[big['winner']]} over {team[big['loser']]}"})
    return {"days": len(days), "tiles": tiles}


def _public(c: dict, with_data: bool) -> dict:
    keep = ("id", "section", "matchup", "matchup_index", "eligible", "available", "enabled", "strength",
            "extreme", "extreme_why", "measure", "why", "problem")
    out = {k: c.get(k) for k in keep}
    if with_data:
        out.update({k: c.get(k) for k in ("caption", "finding", "aria", "data")})
    return out


def build(report: dict, *, base, data=None, prev_report: Optional[dict] = None, league_config: dict = None,
          previous: dict = None, **sources) -> dict:
    """{"figures": ..., "glance": ..., "pull_quote_allowed": bool} for the
    report. Step 6 calls it with `data` (the logs); a legacy re-render without.
    RAISES on a malformed config (never defaulted)."""
    cfg = config(league_config)
    week = int(report["metadata"]["week"])
    if previous is None:
        previous = previous_issue(base, week)
    cands = candidates(report, cfg, base=base, data=data, **sources)
    picks = pick(cands, cfg, previous.get("figures") or [])
    every = pick(cands, cfg, previous.get("figures") or [], all_enabled=True)
    allowed = not previous.get("pull_quote")
    block = {
        "rules": {"max_per_issue": cfg["max_per_issue"], "repeat_if_strength": cfg["repeat_if_strength"],
                  "extreme": "a measure in the top 5% of every past team-week or matchup-week "
                             "(data/historical/FIGURE_HISTORY.json); with no history, strength at least "
                             "repeat_if_strength"},
        "previous_issue": previous,
        "candidates": [_public(c, False) for c in cands],
        "picks": [_public(c, True) for c in picks],
        "all_enabled_picks": [c["id"] + (f" {c['matchup'][0]}-{c['matchup'][1]}" if c["matchup"] else "")
                              for c in every],
        "problems": [{"id": c["id"], "matchup": c["matchup"], "problem": c["problem"]}
                     for c in cands if c.get("problem")],
        "pull_quote": {"allowed": allowed,
                       "why": ("allowed this week" if allowed else
                               f"not allowed: issue {previous['week']} had one")},
    }
    if prev_report is None and base is not None and week > 1:
        p = Path(base) / "output" / f"stats_report_week{week - 1}.json"
        if p.is_file():
            prev_report = json.loads(p.read_text(encoding="utf-8"))
    return {"figures": block, "glance": glance(report, prev_report), "pull_quote_allowed": allowed}


def figures_markdown(report: dict) -> str:
    """Step 6.5's FIGURES block: each pick's section, matchup, finding and
    caption, the pull-quote line, and any data problem."""
    fb = report.get("figures")
    if not isinstance(fb, dict):
        return ""
    team = team_of(report)
    lines = ["## -> FIGURES -> what the page draws this week", "",
             "The engine picked these figures from its library; the page draws each one in its section "
             "(in Section 1 after the matchup's first paragraph). Each finding's numbers are in this report, "
             "so you may write toward a figure (\"the chart below...\") and the claim check checks it. "
             "Don't retype a figure's numbers that you don't use.", ""]
    picks = fb.get("picks") or []
    if not picks:
        lines.append("- No figure qualified this week. No section gets a chart.")
    for p in picks:
        where = f"Section {p['section']}"
        if p.get("matchup"):
            a, b = p["matchup"]
            where += f", {team.get(a, a)} v {team.get(b, b)}"
        lines.append(f"- {where} -- {NAMES[p['id']]} (`{p['id']}`): {p.get('finding') or ''} "
                     f"Caption: \"{p.get('caption') or ''}\"")
    for pr in fb.get("problems") or []:
        mu = f" for {pr['matchup'][0]} v {pr['matchup'][1]}" if pr.get("matchup") else ""
        lines.append(f"- FIGURE DATA PROBLEM: `{pr['id']}`{mu}: {pr['problem']}. Not drawn; tell the reviewer.")
    pq = fb.get("pull_quote") or {}
    lines += ["", "PULL QUOTE: " + (pq.get("why") or "unknown"), ""]
    return "\n".join(lines) + "\n"
