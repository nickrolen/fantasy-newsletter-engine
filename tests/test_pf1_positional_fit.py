"""
PF1 (claude/HANDOFF_PF1_POSITIONAL_FIT_2026-12-07.md): positional fit, the
rest -- Team > Roster's line (hub_v2/fit), what would fix it (a stand-in at
one position, ranges.standin_days), the season's starts lost to positions
(team_stats' overflow split) and the Lineups row.

Nick, 12-04: "Priority one is that ALL THE NUMBERS ARE ACCURATE." THE
RECOUNT (s.4) is independent: it never calls day_fill, fill_seats,
exact_fill or blunders. Each day it takes the roster (IL slots out), the sure
players (Availability.grid_status "plays", each checked against his NBA
team's games), their positions, the ten seats (PG, SG, G, SF, PF, F, C, C,
UTIL, UTIL), and finds the most starters with a MAX FLOW (Edmonds-Karp over
source -> player -> seat type (its capacity) -> sink): a different algorithm
from the fill's player-by-player augmenting greedy. Made-up names only; the
real-state tests read the state on disk and print counts only.
"""

from __future__ import annotations

import re
import sys
from collections import deque
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

ALL = frozenset({"PG", "SG", "SF", "PF", "C"})
# the ten seats as the league lists them (LEAGUE_RULES: 10 starters), the recount's own table
SEATS10 = (("PG", {"PG"}), ("SG", {"SG"}), ("G", {"PG", "SG"}), ("SF", {"SF"}), ("PF", {"PF"}),
           ("F", {"SF", "PF"}), ("C", {"C"}), ("C", {"C"}), ("UTIL", ALL), ("UTIL", ALL))
NAME = {"Util": "UTIL"}


# =============================================================================
# the recount: a max flow, from first principles
# =============================================================================

def max_seated(players, seats=SEATS10) -> int:
    """The most of `players` ([positions]) seated at once: Edmonds-Karp on
    source -> player (1) -> seat type (its capacity) -> sink."""
    types = {}
    for name, elig in seats:
        types.setdefault(name, [frozenset(elig), 0])[1] += 1
    tn = list(types)
    P = len(players)
    S, T = 0, 1 + P + len(tn)
    n = T + 1
    cap = [[0] * n for _ in range(n)]
    for i, pos in enumerate(players):
        cap[S][1 + i] = 1
        for j, t in enumerate(tn):
            if set(pos) & types[t][0]:
                cap[1 + i][1 + P + j] = 1
    for j, t in enumerate(tn):
        cap[1 + P + j][T] = types[t][1]
    flow = 0
    while True:
        par = [-1] * n
        par[S] = S
        q = deque([S])
        while q and par[T] < 0:
            u = q.popleft()
            for v in range(n):
                if par[v] < 0 and cap[u][v] > 0:
                    par[v] = u
                    q.append(v)
        if par[T] < 0:
            return flow
        v = T
        while v != S:
            u = par[v]
            cap[u][v] -= 1
            cap[v][u] += 1
            v = u
        flow += 1


def sure_players(av, m, d):
    """His sure players on d: the roster, IL slots out, Availability's own
    "plays" (each checked against his NBA team's games that day)."""
    il = av.il.get(m) or {}
    out = []
    for n in av.rosters.get(m, []):
        if n in il:
            continue
        if av.grid_status(n, d) == "plays":
            assert d in set(av.team_dates.get(av.info[n]["nba_team"]) or ()), (n, d)
            out.append(n)
    return out


def recount_day(av, m, d, extra=None):
    """{"play", "starts", "lost"}; extra: one more player's positions (the stand-in)."""
    pos = [list(av.info[n]["positions"]) for n in sure_players(av, m, d)]
    if extra is not None:
        pos.append(list(extra))
    starts = max_seated(pos)
    return {"play": len(pos), "starts": starts, "lost": max(0, min(10, len(pos)) - starts), "_pos": pos}


def seats_achievable(pos, empty, starts) -> bool:
    """The grid's empty seats are an outcome of a maximum assignment: with
    those seats taken away, the rest still seat `starts` players."""
    left = list(SEATS10)
    for s in empty:
        k = next(i for i, (nm, _e) in enumerate(left) if nm == NAME.get(s, s))
        left.pop(k)
    return len(left) == starts and max_seated(pos, left) == starts


def check_team(src, m, days):
    """The s.4 recount of one team over `days` against positional_days, the
    grid's marks and the Roster line. Returns the line (or None)."""
    from modules.hub_v2 import fit, grid as gd, ranges
    rows = ranges.positional_days(src, m, days)
    for r in rows:
        rc = recount_day(src.av_on(r["d"]), m, r["d"])
        assert (rc["play"], rc["starts"], rc["lost"]) == (r["play"], r["starts"], r["lost"]), (m, r["d"], rc, r)
        assert len(r["seats"]) == (10 - r["starts"] if r["lost"] else 0), (m, r["d"])
        if r["lost"]:
            assert seats_achievable(rc["_pos"], r["seats"], r["starts"]), (m, r["d"], r["seats"])
        c = gd.cell(src, m, r["d"], days[0])
        assert c["hole"] == bool(rc["lost"]), (m, r["d"])
        if rc["lost"]:
            assert c["em"].endswith(f"{gd.seat_names(r['seats'])} empty")
    f = fit.team_fit(src, m, days)
    lost_days = [r["d"] for r in rows if recount_day(src.av_on(r["d"]), m, r["d"])["lost"]]
    if not lost_days:
        assert f is None
        return None
    total = sum(recount_day(src.av_on(d), m, d)["lost"] for d in lost_days)
    assert f["lost"] == total and sum(n for _s, n in f["seats"]) == total
    assert f["days"] == [d.isoformat() for d in lost_days]
    # the fix: each position's stand-in, recounted
    by = {}
    for p in fit.FIX_POSITIONS:
        by[p] = sum(recount_day(src.av_on(d), m, d, extra=[p])["starts"] - recount_day(src.av_on(d), m, d)["starts"]
                    for d in lost_days)
    best = max(by.values())
    assert f["fix"]["n"] == best and f["fix"]["pos"] == [p for p in fit.FIX_POSITIONS if by[p] == best]
    assert fit.best_fix(src, m, lost_days)["by"] == by
    return f


# =============================================================================
# hand-built days
# =============================================================================

def team(schedule, today=date(2026, 12, 14), days=7):
    """One team ("Marcus") whose players [(name, positions, [day offsets he plays])]."""
    from modules.hub_state import Availability
    from modules.hub_v2 import ranges
    info, team_dates = {}, {}
    for i, (n, pos, offs) in enumerate(schedule):
        t = f"T{i:02d}"
        info[n] = {"positions": list(pos), "proj_fppg": 40.0 - i, "nba_team": t}
        team_dates[t] = [today + timedelta(days=k) for k in offs]
    allds = sorted({d for ds in team_dates.values() for d in ds})
    team_dates["ZZA"], team_dates["ZZB"] = list(allds), list(allds)
    names = [n for n, _p, _o in schedule]
    weeks = {8: (today, today + timedelta(days=6)), 9: (today + timedelta(days=7), today + timedelta(days=13))}
    av = Availability({"Marcus": names}, {"Marcus": []}, {}, {"players": []}, 8, info, team_dates, weeks, today, {})
    wk = {8: [today + timedelta(days=k) for k in range(7)], 9: [today + timedelta(days=7 + k) for k in range(7)]}
    src = ranges.Source(av, av, 8, wk, 4, {})
    return src, [today + timedelta(days=k) for k in range(days)]


ELEVEN_ONE_C = [("Towns", ["C"]), ("A Guard", ["PG"]), ("B Guard", ["SG"]), ("C Wing", ["SF"]), ("D Four", ["PF"]),
                ("E Combo", ["PG", "SG"]), ("F Wing", ["SF", "PF"]), ("G Guard", ["PG"]), ("H Wing", ["SF"]),
                ("I Four", ["PF"]), ("J Guard", ["SG"])]


def test_the_12_14_case_is_light_at_c_and_a_c_wins_it_back():
    from modules.hub_v2 import fit
    src, days = team([(n, p, [0]) for n, p in ELEVEN_ONE_C])
    f = check_team(src, "Marcus", days)
    assert f["line"] == "Light at C: 1 start lost over the next 3 weeks (Mon Dec 14)"
    assert f["seats"] == [["C", 1]] and f["lost"] == 1
    assert f["href"] == "#/teams/Marcus/schedule/2026-12-14"
    assert f["fix"]["text"] == "A C-eligible player would win it back"
    assert f["fix"]["href"] == "#/market?r=next3&pos=C" and f["fix"]["link"] == "Free agents at C"
    assert fit.best_fix(src, "Marcus", days[:1])["by"] == {"PG": 0, "SG": 0, "SF": 0, "PF": 0, "C": 1}


def test_no_line_when_nothing_is_lost():
    # ten play, every seat fits; an eleventh with a game is overflow by count, not positions
    ten = [("Towns", ["C"]), ("Big", ["C"])] + ELEVEN_ONE_C[1:]
    src, days = team([(n, p, [0, 1, 2]) for n, p in ten])
    assert check_team(src, "Marcus", days) is None
    from modules.hub_v2 import ranges
    assert [r["lost"] for r in ranges.positional_days(src, "Marcus", days)] == [0] * 7


def test_two_seats_are_ordered_by_cost_and_their_counts_sum_to_the_line():
    # Mon and Tue: the C hole; Wed: eleven play with one SF and one PF, so the F seat sits empty
    sched = [(n, p, [0, 1]) for n, p in ELEVEN_ONE_C]
    sched += [("Big2", ["C"], [2]), ("Big3", ["C"], [2]), ("Big4", ["C"], [2]), ("K Guard", ["PG"], [2]),
              ("L Guard", ["SG"], [2]), ("M Combo", ["PG", "SG"], [2]), ("N Guard", ["PG"], [2]),
              ("O Guard", ["SG"], [2]), ("P Guard", ["PG"], [2]), ("Q Wing", ["SF"], [2]), ("R Four", ["PF"], [2])]
    src, days = team(sched)
    f = check_team(src, "Marcus", days)
    assert f["seats"] == [["C", 2], ["F", 1]]
    assert f["line"] == "Light at C: 2 starts lost and F: 1 over the next 3 weeks (Mon Dec 14, Tue Dec 15, Wed Dec 16)"
    assert f["fix"]["pos"] == ["C"] and f["fix"]["n"] == 2
    assert f["fix"]["text"] == "A C-eligible player would win back 2 of them"


def test_the_dates_are_capped_at_three_then_an_ellipsis():
    src, days = team([(n, p, [0, 1, 2, 3]) for n, p in ELEVEN_ONE_C])
    f = check_team(src, "Marcus", days)
    assert f["line"] == "Light at C: 4 starts lost over the next 3 weeks (Mon Dec 14, Tue Dec 15, Wed Dec 16, …)"
    assert f["fix"]["text"] == "A C-eligible player would win back all 4"


def test_a_guard_hole_names_every_position_that_wins_it_back_and_the_market_link_takes_them_all():
    # eleven play, one PG and no SG: the PG seat holds him, the SG and G seats sit empty (the recount checks
    # they are a real outcome); a PG or an SG wins one back, so the tie names both
    sched = [("A Guard", ["PG"], [0]), ("C Wing", ["SF"], [0]), ("D Four", ["PF"], [0]), ("F Wing", ["SF", "PF"], [0]),
             ("H Wing", ["SF"], [0]), ("I Four", ["PF"], [0]), ("Towns", ["C"], [0]), ("Big", ["C"], [0]),
             ("Big2", ["C"], [0]), ("S Wing", ["SF"], [0]), ("T Four", ["PF"], [0])]
    src, days = team(sched)
    f = check_team(src, "Marcus", days)
    assert f["line"] == "Light at SG: 1 start lost and G: 1 over the next 3 weeks (Mon Dec 14)"
    assert f["fix"]["pos"] == ["PG", "SG"] and f["fix"]["n"] == 1
    assert f["fix"]["text"] == "A PG- or SG-eligible player would win back 1 of them"
    assert f["fix"]["href"] == "#/market?r=next3&pos=PG,SG" and f["fix"]["link"] == "Free agents at PG or SG"


def test_the_stand_in_plays_only_on_its_days_and_never_on_the_roster():
    from modules.hub_v2 import ranges
    src, days = team([(n, p, [0]) for n, p in ELEVEN_ONE_C])
    xs = ranges.standin_days(src, "Marcus", "C", days)
    assert [x["gain"] for x in xs] == [1, 0, 0, 0, 0, 0, 0]       # no game for the team after Monday
    assert ranges.STANDIN not in src.av.rosters["Marcus"]
    with pytest.raises(ranges.RangeError):
        ranges.StandIn(src.av, "Marcus", "G", days)               # a seat, not a position


# =============================================================================
# the synthetic league: every team, every day of the grid
# =============================================================================

@pytest.mark.parametrize("today", [date(2026, 12, 2), date(2026, 11, 24), date(2026, 11, 30)])
def test_the_recount_agrees_with_every_team_on_the_synthetic_league(today):
    import hub_5d2_world as W
    from modules.hub_v2 import grid as gd, schedule as sc
    w = W.world(today=today)
    weeks = gd.days_of(sc.shown_weeks(w["week"], w["wk_dates"], today))
    days = [d for x in weeks for d in x["days"]]
    lines = {m: check_team(w["src"], m, days) for m in W.MGRS}
    assert any(lines.values())
    # the line's dates are exactly the days the grid marks, week by week (Team > Schedule's own grid)
    for m, f in lines.items():
        marked = [c["iso"] for wk in gd.week_view(w["src"], m, weeks, today) for c in wk["cells"] if c["hole"]]
        assert (f["days"] if f else []) == marked, m


def test_the_schedule_build_carries_each_teams_line_into_the_team_page():
    import hub_v2_sched_fixture as SF
    import test_hub_v2 as TH
    from modules.hub_v2 import fit, grid as gd, schedule as sc
    p = TH.synth_payload()
    w = SF.W.world(today=SF.DAY)
    days = [d for x in gd.days_of(sc.shown_weeks(w["week"], w["wk_dates"], SF.DAY)) for d in x["days"]]
    h = TH.render(p)
    for m in SF.W.MGRS:
        f = p["v2"]["sched"]["teams"][m]["fit"]
        assert f == fit.team_fit(w["src"], m, days), m
        assert f["fix"]["href"].startswith("#/market?r=next3&pos=")
        scr = h[h.index(f'data-route="teams/{m}"'):]
        scr = scr[:scr.index('data-section="keepers"', scr.index('data-section="roster"'))
                  if False else scr.index("</section>", scr.index('data-section="roster"'))]
        assert "data-fit-line" in scr and f["line"].replace("&", "&amp;") in scr
        # above the table
        assert scr.index("data-fit-line") < scr.index('class="lh-table v2-rt"')


# =============================================================================
# one definition, no recount in page code
# =============================================================================

def test_positional_days_is_reused_never_recounted():
    src = (ROOT / "modules" / "hub_v2" / "fit.py").read_text(encoding="utf-8")
    code = re.sub(r'"""[\s\S]*?"""', "", src)
    assert "ranges.positional_days(" in code and "ranges.standin_days(" in code
    for banned in ("day_fill", "fill_seats", "exact_fill", "fill_daily_lineup", ".starts[", ".count[", "lineup_fill", "grid_players"):
        assert banned not in code, banned
    sch = (ROOT / "modules" / "hub_v2" / "schedule.py").read_text(encoding="utf-8")
    assert "pfit.team_fit(src, m, grid_days" in sch
    for f in ("page.py", "page_sched.py", "page_market.py", "view.py"):
        s = (ROOT / "modules" / "hub_v2" / f).read_text(encoding="utf-8")
        assert "positional_days" not in s and "standin_days" not in s, f
    pg = (ROOT / "modules" / "hub_v2" / "page.py").read_text(encoding="utf-8")
    body = pg[pg.index("def _fit("):pg.index("def _roster(")]
    assert re.search(r"[+\-*/] *\d", body.replace("v2-fit", "")) is None      # prints strings only


def test_the_page_draws_the_line_above_the_roster_table_and_routes_its_taps():
    from modules.hub_v2 import page
    f = {"line": "Light at C: 1 start lost over the next 3 weeks (Mon Dec 14)", "lost": 1, "seats": [["C", 1]],
         "days": ["2026-12-14"], "href": "#/teams/Marcus/schedule/2026-12-14",
         "fix": {"pos": ["C"], "n": 1, "text": "A C-eligible player would win it back", "link": "Free agents at C",
                 "href": "#/market?r=next3&pos=C"}}
    html = page._fit(f, page._Ids())
    assert 'href="#/teams/Marcus/schedule/2026-12-14"' in html and "Light at C: 1 start lost" in html
    assert 'href="#/market?r=next3&amp;pos=C"' in html or 'href="#/market?r=next3&pos=C"' in html
    assert "A C-eligible player would win it back." in html and "What Light at a position means" in html
    assert page._fit(None, page._Ids()) == ""
    js = page.PAGE_JS
    assert "parts[2]==='schedule'" in js and "window.sdRoute(target,parts[3]||'')" in js
    from modules.hub_v2 import page_sched, page_market
    assert "window.sdRoute=function(scr,iso)" in page_sched.JS
    assert "if(q.pos!==undefined){mkPos(q.pos);}" in page_market.JS and "MK.pos.split(',')" in page_market.JS


# =============================================================================
# behind: the overflow split (team_stats, the one definition)
# =============================================================================

def _R(name, slot, pos, fp=None, injured=False):
    from modules import team_stats as ts, blunders as bl
    had = fp is not None or injured
    return ts.Row(season="2026-27", week=3, date="2026-11-06", manager="Nick", player=name,
                  positions=bl.parse_positions(pos), pos_str=pos, slot=bl.norm_slot(slot), had_game=had,
                  is_injured=bool(injured), fp=(0.0 if injured else fp) if had else None)


TEN = [("PG", "PG"), ("SG", "SG"), ("G", "PG"), ("SF", "SF"), ("PF", "PF"), ("F", "SF"), ("C", "C"), ("C", "C"),
       ("Util", "PF"), ("Util", "SG")]


def test_the_split_by_count_by_position_and_both():
    from modules import team_stats as ts
    full = [_R(f"P{i}", s, p, 30.0 + i) for i, (s, p) in enumerate(TEN)]
    # by count: ten starters played, two more on the bench scored
    c, _ = ts.day(full + [_R("X", "BN", "C", 20.0), _R("Y", "BN", "PG", 19.0)], nba_day=True)
    assert (c.overflow, c.overflow_count, c.overflow_position) == (2, 2, 0)
    # by position: a C seat empty (its starter didn't play), the bench player is a PG
    holed = [r if r.player != "P7" else _R("P7", "C", "C", injured=True) for r in full]
    c, _ = ts.day(holed + [_R("X", "BN", "PG", 20.0)], nba_day=True)
    assert (c.blunders, c.overflow, c.overflow_count, c.overflow_position) == (0, 1, 0, 1)
    # both: one seat open, two guards on the bench who can't take it
    c, _ = ts.day(holed + [_R("X", "BN", "PG", 20.0), _R("Y", "BN", "SG", 19.0)], nba_day=True)
    assert (c.overflow, c.overflow_count, c.overflow_position) == (2, 1, 1)
    # a blunder first: the open C seat taken by a bench C; the guard behind him is overflow by count
    c, _ = ts.day(holed + [_R("Z", "BN", "C", 25.0), _R("X", "BN", "PG", 20.0)], nba_day=True)
    assert (c.blunders, c.overflow, c.overflow_count, c.overflow_position) == (1, 1, 1, 0)
    with pytest.raises(ts.IdentityError, match="by count"):
        ts.check_identities(ts.Counts(roster_games=3, bench_games=3, blunders=1, overflow=2, overflow_count=2,
                                      overflow_position=1),
                            "Nick week 3")


def test_the_lineups_row_ranks_lower_is_better_and_says_why_when_a_season_cant_support_it():
    from modules import team_stats as ts
    from modules.hub_v2 import team_stats_parts as tp
    import hub_v2_tstats_fixture as F
    s = ts.STAT["lost_to_positions"]
    assert (s.chip, s.label, s.unit, s.better) == ("lineups", "Starts lost to positions", "n", "lower")
    cur = F.season_stats(F.CUR, True)
    for i, m in enumerate(F.MGRS):
        cur["values"][m]["lost_to_positions"] = [4, 0, 2, 2][i]
    past = F.season_stats(F.PAST, False)
    past["support"]["lost_to_positions"] = ts.NO_POSITIONS
    out = tp.build({F.CUR: cur, F.PAST: past})
    rows = {m: next(r for r in out["teams"][(F.CUR, m)]["chips"]["lineups"] if r["key"] == "lost_to_positions")
            for m in F.MGRS}
    assert rows["Tyler"]["rank"] == "1st" and rows["Marcus"]["rank"] == "4th"
    assert rows["Dana"]["rank"] == rows["Jordan"]["rank"] == "T-2nd"
    assert rows["Marcus"]["value"] == "4" and rows["Marcus"]["better"] == "lower"
    pr = next(r for r in out["teams"][(F.PAST, "Marcus")]["chips"]["lineups"] if r["key"] == "lost_to_positions")
    assert pr["value"] == "" and pr["why_not"] == ts.NO_POSITIONS
    from modules.hub_v2 import page_stats
    assert any("lost_to_positions" in keys for _t, keys in page_stats.SECTIONS["lineups"])


def test_the_bench_bar_gains_a_third_part_only_when_positions_cost_a_start():
    from modules.hub_v2 import team_stats_parts as tp
    a = tp._split({"bench_games": 20, "blunders": 5, "overflow": 15, "lost_to_positions": 3})
    assert (a["w_blunders"], a["w_overflow"], a["w_positions"], a["positions"]) == ("25.0%", "60.0%", "15.0%", "3")
    b = tp._split({"bench_games": 20, "blunders": 5, "overflow": 15, "lost_to_positions": 0})
    assert (b["w_overflow"], b["positions"], b["w_positions"]) == ("75.0%", "", "")


# =============================================================================
# real state (read-only; counts only)
# =============================================================================

def _real_grid():
    from modules import gm_context as gc
    from modules.data_loader import load_all_data
    from modules.league_clock import league_now
    data = load_all_data(ROOT, current_week=None)
    return gc.build_grid(ROOT, league_now(), data, []), data


@pytest.mark.slow
@pytest.mark.real
def test_the_recount_agrees_with_every_real_team_today():
    from modules.hub_v2 import grid as gd, schedule as sc
    try:
        g, _data = _real_grid()
    except FileNotFoundError as e:                            # no league state in this checkout
        pytest.skip(f"no real state: {e}")
    weeks = gd.days_of(sc.shown_weeks(g.week, g.wk_dates, g.today))
    days = [d for x in weeks for d in x["days"]]
    for m in sorted(g.src.av.rosters):
        f = check_team(g.src, m, days)
        print(m, "no line" if f is None else (f["lost"], f["seats"], f["days"], f["fix"]["pos"], f["fix"]["n"]))


def _flow_split(rows):
    """One manager-day from the logs, counted here: (starters who played,
    bench games, the most seated, by count, by position). A starter who played
    is eligible where Yahoo seated him."""
    elig = {nm: e for nm, e in SEATS10}
    elig["Util"] = ALL
    starters, bench = [], []
    for r in rows:
        if r.slot in ("IL", "IL+") or not r.had_game or r.is_injured:
            continue
        if r.slot == "BN":
            if r.fp > 0:
                bench.append(set(r.positions))
        else:
            # Yahoo seated him, so he was eligible there: a listing that doesn't fit his seat is stale
            # and takes the seat's positions (blunders' rule); a listing that fits stays as it is
            e = set(elig[NAME.get(r.slot, r.slot)])
            starters.append(set(r.positions) if set(r.positions) & e else set(r.positions) | e)
    most = max_seated(starters + bench)
    overflow = len(bench) - (most - len(starters))
    pos = min(10 - most, overflow)
    return len(starters), len(bench), most, overflow - pos, pos


@pytest.mark.slow
@pytest.mark.real
def test_the_overflow_split_recounts_from_the_logs_day_by_day():
    from modules import team_stats as ts
    from modules.data_loader import CURRENT_SEASON
    try:
        S = ts.load_season(CURRENT_SEASON, ROOT, values=False)
    except FileNotFoundError as e:                            # no league state in this checkout
        pytest.skip(f"no real state: {e}")
    C = ts.counts(S, starts_lost=False, swaps=False, keep_days=True)
    by = S.by_day()["by"]
    for m, x in C.items():
        tot = [0, 0]
        for d, c, _det in x["days"]:
            _s, _b, _most, cnt, pos = _flow_split(by[(m, d)])
            assert (c.overflow_count, c.overflow_position) == (cnt, pos), (m, d)
            tot[0] += cnt
            tot[1] += pos
        assert (x["total"].overflow_count, x["total"].overflow_position) == tuple(tot)
        print(m, "overflow", x["total"].overflow, "by count", tot[0], "lost to positions", tot[1])
