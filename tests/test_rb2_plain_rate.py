"""RB2 (Nick 12-08, "C"): a returning player misses at his PLAIN prior rate.

An INJURY_OVERRIDES entry's certain misses no longer come out of his later
rate (absence.py, NO DOUBLE CHARGE). In the weeks the entry governs nothing
changes; the healthy-start rule keeps its key (an entry governing a game from
the anchor keeps the stationary start); a rest entry (IA2) still nets under
absence_rest_entry.baseline "net". RB1's back-test: claude/RB1_RESULT_2026-12-08.md.
"""
import ast
import dataclasses
import inspect
import textwrap
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

from modules import absence
from modules import simulator_betting as sb
from modules.data_loader import FantasyData, MANAGERS
from modules.projections import PlayerProjection, TeamProjections

ROOT = Path(__file__).resolve().parent.parent
P = absence.baseline_params()                         # 82 games a team (the config's)
P_STAT = dataclasses.replace(P, start_rule="stationary")
SEED = 20261208
D = date.fromisoformat

# RB1's hand-built example (claude/RB1_RESULT_2026-12-08.md s.2; _to_delete\rb1\rb1_check.py):
# weeks 1-3 from Mon 2026-01-05, his team plays Tue/Thu/Sat (9 listed, 73 more counted as
# remaining), an entry out week 1 and back Thursday 01-15 of week 2, a prior of 0.2.
WEEKS = {w: [D("2026-01-05") + timedelta(days=7 * (w - 1) + i) for i in range(7)] for w in (1, 2, 3)}
TEAM = [D(x) for x in ("2026-01-06", "2026-01-08", "2026-01-10", "2026-01-13", "2026-01-15",
                       "2026-01-17", "2026-01-20", "2026-01-22", "2026-01-24")]
ENTRY = dict(out_weeks=[1], return_week=2, return_date="2026-01-15")


def _override(anchor):
    return absence.override_absence(WEEKS, TEAM, anchor, ENTRY["out_weeks"], ENTRY["return_week"],
                                    ENTRY["return_date"], player="X")


def _blocks(anchor, miss_rate=0.2, override=(0, 0.0), params=P, tagged=False, rest=(0, 0.0), n=50,
            dates=TEAM, start=None):
    return absence.BaselineBlocks(SEED, "2026-27", "X", dates, anchor, miss_rate, n, params, override,
                                  start=start or anchor, tagged=tagged, rest=rest)


# 1 -- RB1's three readings, worked by hand; C is the engine's
def test_rb1_hand_built_example_the_three_readings_and_c_is_the_engines():
    thu, mon = D("2026-01-08"), D("2026-01-12")
    # A: anchor the fetch date (Thu 01-08): 81 remaining, 5 governed, 3 of them missed
    rem_a, ov_a = absence.remaining_team_games(TEAM, thu, P), _override(thu)
    assert (rem_a, ov_a) == (81, (5, 3.0))
    assert absence.baseline_rate(0.2, rem_a, ov_a) == pytest.approx(13.2 / 76, abs=1e-12)
    assert round(13.2 / 76, 6) == 0.173684
    # B: anchor the next week's first day (Mon 01-12): 79 remaining, 3 governed, 1 missed
    rem_b, ov_b = absence.remaining_team_games(TEAM, mon, P), _override(mon)
    assert (rem_b, ov_b) == (79, (3, 1.0))
    assert absence.baseline_rate(0.2, rem_b, ov_b) == pytest.approx(14.8 / 76, abs=1e-12)
    # C, the engine's since RB2: the plain rate, whichever anchor, with the entry passed in
    for anchor, ov in ((thu, ov_a), (mon, ov_b)):
        b = _blocks(anchor, override=ov, tagged=True)
        assert b.rate == pytest.approx(0.2, abs=1e-15)    # 0.2 x R / R: the plain rate, to rounding
        assert b.override == ov                         # kept whole: it still decides the start


# 2 -- an entry ended / inside its weeks / no entry
def test_an_entry_whose_weeks_are_over_gives_the_plain_rate_and_the_healthy_start():
    after = D("2026-01-19")                             # week 3: the entry governs nothing from here
    ov = _override(after)
    assert ov == (0, 0.0)
    ended = _blocks(after, override=ov, params=P, n=500)
    none = _blocks(after, params=P, n=500)
    assert ended.rate == none.rate == pytest.approx(0.2, abs=1e-15)
    assert ended.healthy and none.healthy               # untagged, nothing governing: known healthy
    assert np.array_equal(ended.season_mask(), none.season_mask())


def test_inside_the_entrys_weeks_the_stationary_start_at_the_plain_rate():
    """Healthy-start key unchanged (RB2 question 1): an entry governing a game from
    the anchor keeps the stationary start; his chain runs at the plain rate, so
    once back he misses at it from his first game (RB1 scored C that way)."""
    mon = D("2026-01-12")
    inside = _blocks(mon, override=_override(mon), params=P, n=2000)
    assert not inside.healthy
    stationary = _blocks(mon, params=P_STAT, n=2000)    # no entry, stationary rule: the same chain
    assert inside.rate == stationary.rate == pytest.approx(0.2, abs=1e-15)
    assert np.array_equal(inside.season_mask(), stationary.season_mask())
    assert np.allclose(inside.expected_missed(), 0.2)
    # the same chain as before RB2's anchor arithmetic: B would have netted him to 14.8 / 76
    assert inside.rate > 14.8 / 76


def test_no_entry_is_unchanged():
    for anchor in (D("2026-01-06"), D("2026-01-12")):
        b = _blocks(anchor)
        rem = absence.remaining_team_games(TEAM, anchor, P)
        assert b.rate == absence.baseline_rate(0.2, rem) == pytest.approx(0.2, abs=1e-15)


# 3 -- a long entry is never priced at a 0.000 rate once back
def test_a_long_entry_misses_at_his_plain_rate_once_back():
    """RB1 s.4: under A and B seven long entries (return weeks 12-22) netted to a
    0.000 rate. Out 12 weeks of a 14-week season, back for the last two."""
    dates = [D("2026-10-20") + timedelta(days=2 * k) for k in range(49)]    # 49 listed, 98 days
    weeks = {w: [D("2026-10-19") + timedelta(days=7 * (w - 1) + i) for i in range(7)] for w in range(1, 15)}
    anchor = D("2026-10-19")
    ov = absence.override_absence(weeks, dates, anchor, list(range(1, 13)), 13, "2027-01-14", player="L")
    rem = absence.remaining_team_games(dates, anchor, P)
    mr = absence.durability_miss_rate(70.0, P)                              # 12 / 82
    assert absence.baseline_rate(mr, rem, ov) == 0.0                         # what B gave him
    b = absence.BaselineBlocks(SEED, "2026-27", "L", dates, anchor, mr, 4000, P, ov, start=anchor,
                               tagged=False)
    assert b.rate == pytest.approx(12 / 82)
    assert not b.healthy
    week14 = [i for i, d in enumerate(b.dates) if d in set(weeks[14])]
    assert week14
    assert b.expected_missed()[week14].sum() == pytest.approx(len(week14) * 12 / 82)
    drawn = b.season_mask()[:, week14].sum(axis=1).mean()
    assert drawn == pytest.approx(len(week14) * 12 / 82, abs=0.15)


# 4 -- rest entries (IA2): untouched by RB2 (question 2's default)
def test_a_rest_entry_still_nets_and_an_injury_entry_does_not():
    mon = D("2026-01-12")
    rem = absence.remaining_team_games(TEAM, mon, P)
    rest = (10, 10.0)
    both = _blocks(mon, override=_override(mon), rest=rest)
    rest_only = _blocks(mon, rest=rest)
    assert both.rate == rest_only.rate == pytest.approx((0.2 * rem - 10) / (rem - 10))
    assert both.rate == absence.baseline_rate(0.2, rem, rest)


def test_through_baseline_blocks_the_lines_and_the_pass_read_the_plain_rate():
    """simulator_betting.baseline_blocks (the lines, the season pass, advice's
    pricing, the MVP odds) builds the rate through BaselineBlocks: a player with
    an entry ending inside the window gets his plain rate, exactly."""
    data, teams, weeks = _week_world()
    anchor = D(weeks[0]["start_date"])
    p = teams["Nick"].players["P0Nick"]
    p.out_weeks, p.return_week = [1], 2
    p.return_date = (D(weeks[1]["start_date"]) + timedelta(days=3)).isoformat()
    base = sb.baseline_blocks(data, teams, sb.KeyedDraws(SEED, 200), anchor, ["Nick"])
    assert base["P0Nick"].override == (14, 10.0)
    assert base["P0Nick"].rate == pytest.approx((82 - 70) / 82)
    assert base["P1Nick"].rate == pytest.approx((82 - 70) / 82)            # no entry: the same plain rate
    assert not base["P0Nick"].healthy and base["P1Nick"].healthy


# 5 -- one place: every caller reads the rate through BaselineBlocks
def _calls(tree, name):
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call)
            and ((isinstance(n.func, ast.Name) and n.func.id == name)
                 or (isinstance(n.func, ast.Attribute) and n.func.attr == name))]


def test_source_pin_the_rate_is_built_in_one_place():
    found_rate, found_blocks = {}, {}
    for d in ("modules", "scripts"):
        for f in sorted((ROOT / d).rglob("*.py")):
            if f.name.startswith("backtest_"):
                continue                 # a back-test harness calls the engine's readings by design (RB3)
            text = f.read_text(encoding="utf-8")
            if "baseline_rate" not in text and "BaselineBlocks" not in text:
                continue                 # neither name: no call (parse only the files that mention one)
            tree = ast.parse(text)
            rel = f.relative_to(ROOT).as_posix()
            if _calls(tree, "baseline_rate"):
                found_rate[rel] = len(_calls(tree, "baseline_rate"))
            if _calls(tree, "BaselineBlocks"):
                found_blocks[rel] = len(_calls(tree, "BaselineBlocks"))
    # baseline_rate: called once, inside BaselineBlocks
    assert found_rate == {"modules/absence.py": 1}, found_rate
    # BaselineBlocks: built by the week engine's baseline_blocks and marginal_value.baseline only
    assert found_blocks == {"modules/simulator_betting.py": 1, "modules/marginal_value.py": 1}, found_blocks
    init = ast.parse(textwrap.dedent(inspect.getsource(absence.BaselineBlocks.__init__)))
    (call,) = _calls(init, "baseline_rate")
    # the third argument is the rest entry's term alone: an injury entry's is never netted
    assert ast.unparse(call.args[2]) == "rest", ast.unparse(call)
    for fn in (sb.baseline_blocks,):
        src = inspect.getsource(fn)
        assert "absence.BaselineBlocks(" in src and "baseline_rate" not in src


# a small world: one team (BOS) playing every day, weeks of seven days (test_baseline_hazard's)
def _week_world(n_weeks=11, team_gp=70.0):
    start = date(2026, 10, 19)
    weeks = [{"week": w, "start_date": (start + timedelta(days=7 * (w - 1))).isoformat(),
              "end_date": (start + timedelta(days=7 * w - 1)).isoformat()} for w in range(1, n_weeks + 1)]
    games = [{"date": (start + timedelta(days=k)).isoformat(), "home": "BOS", "away": "MIA"}
             for k in range(7 * n_weeks)]
    data = FantasyData(schedule={"weeks": weeks}, nba_schedule={"games": games}, current_week=0)
    teams = {m: TeamProjections(m, {f"P{j}{m}": PlayerProjection(player_name=f"P{j}{m}", nba_team="BOS",
                                                                 positions=["PG"], projected_fppg=30.0 - j,
                                                                 projected_gp=team_gp)
                                    for j in range(3)}, weekly_std_dev=100.0) for m in MANAGERS}
    return data, teams, weeks
