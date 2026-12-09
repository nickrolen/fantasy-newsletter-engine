"""RB4: the return-week and returner-bump back-test's harness
(scripts/backtest_return_week.py).

Each reading on a hand-built example, the return detection on a fixture, no
future leak, the metric's known answers, the rule on fabricated intervals,
--out under _to_delete/, and (slow, skipped without the data) a real season.
"""
from __future__ import annotations

import importlib.util
import json
import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("backtest_return_week",
                                               ROOT / "scripts" / "backtest_return_week.py")
bt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bt)

from modules import absence  # noqa: E402


def params(n=82, hold=False):
    return absence.BaselineParams(n, 0.75, 1.24, 9.5, "healthy_at_anchor", hold)


BASE = date(2027, 1, 4)                                   # a Monday


def seq_of(pattern, start=BASE, step=2):
    """'.' played, 'x' missed, '-' unobserved; one team game every `step` days."""
    return [(start + timedelta(days=step * i), c != "-", c == "x") for i, c in enumerate(pattern)]


def week_of_fixture(start=BASE, weeks=12):
    return {start + timedelta(days=i): 1 + i // 7 for i in range(7 * weeks)}


# ---------------------------------------------------------------- (a) the readings
def test_return_week_readings_by_hand():
    pr = bt.return_week_probs(0.2, 3, params())
    assert list(pr["P"]) == [0.0, 0.0, 0.0]                        # certain plays
    assert list(pr["B"]) == [0.2, 0.2, 0.2]                        # the plain rate
    # healthy-start ramp, hold off: h = rate / (L (1 - rate)), L = .75 x 1.24 + .25 x 9.5
    L = 0.75 * 1.24 + 0.25 * 9.5
    h = 0.2 / (L * 0.8)
    assert pr["H"][0] == pytest.approx(h)                          # one step from healthy
    # second game: P(absent) = 1 - P(healthy after two steps), by hand on the 3-state chain
    w, qs, ql = 0.75, 1 / 1.24, 1 / 9.5
    v1 = np.array([1 - h, h * w, h * (1 - w)])
    T = np.array([[1 - h, h * w, h * (1 - w)], [qs, 1 - qs, 0], [ql, 0, 1 - ql]])
    assert pr["H"][1] == pytest.approx(1 - (v1 @ T)[0])
    assert pr["H"][0] < pr["H"][1] < pr["H"][2] < 0.2            # the ramp rises toward the rate


def test_h_is_the_engines_healthy_ramp_with_the_hold():
    p = params(hold=True)
    pr = bt.return_week_probs(0.17, 5, p)
    assert np.allclose(pr["H"], absence.absent_probabilities(0.17, 5, p, True))
    assert pr["H"][0] == pytest.approx(min(1.0, (0.17 / (p.mean_length * 0.83)) * absence.healthy_start_scale(0.17, p)))


# ---------------------------------------------------------------- (b) the readings
def test_after_readings_by_hand():
    pr = bt.after_probs(0.2, [3, 15, 16, 40], 1.5, N=15)
    assert list(pr["C"]) == [0.2] * 4
    assert list(pr["K"]) == pytest.approx([0.3, 0.3, 0.2, 0.2])   # bumped on games 1..15 only
    assert list(bt.after_probs(0.8, [1], 1.5)["K"]) == [1.0]       # capped at a certain miss
    assert list(bt.after_probs(0.2, [2], 0.5)["K"]) == pytest.approx([0.1])   # f below 1 is allowed


def _ep(season, pkey, mr, post):
    return {"season": season, "pkey": pkey, "mr": {"own": mr}, "post": post}


def test_bump_factor_and_leave_one_season_out_by_hand():
    eps = [_ep("s1", "a", 0.2, [["", 0, 1, 1], ["", 1, 2, 1], ["", 1, 3, 0], ["", 2, 16, 1]]),
           _ep("s2", "b", 0.1, [["", 1, 1, 0], ["", 1, 2, 1], ["", 1, 3, 0], ["", 1, 4, 0]]),
           _ep("s3", "c", 0.25, [["", 1, 5, 1]])]
    # bump-window games: k >= 1 and 1 <= j <= 15 (the return week's game and j = 16 are out)
    # s1: 2 games, 1 miss, mr sum .4; s2: 4 games, 1 miss, .4; s3: 1 game, 1 miss, .25
    assert bt.bump_factor(eps, "own") == pytest.approx(3 / 1.05)
    lo = bt.loso_factors(eps, "own")
    assert lo == pytest.approx({"s1": 2 / 0.65, "s2": 2 / 0.65, "s3": 2 / 0.8})
    with pytest.raises(ValueError):
        bt.bump_factor([_ep("s1", "a", 0.2, [["", 0, 1, 1]])], "own")


# ---------------------------------------------------------------- the returns
def test_find_returns_on_a_fixture():
    rets, cut = bt.find_returns(seq_of("..xxxx..xxx.."))           # 4 then back; 3 is not a run
    assert rets == [(6, 4)] and cut == 0
    assert bt.find_returns(seq_of("..xxxxx-.."))[0] == [] and bt.find_returns(seq_of("..xxxxx-.."))[1] == 1
    assert bt.find_returns(seq_of("..xx-xx.."))[0] == []           # an unobserved game breaks the run
    assert bt.find_returns(seq_of("..xxxxxx"))[0] == []            # no return yet
    assert bt.find_returns(seq_of("xxxxxxxx.x"))[0] == [(8, 8)]    # from the season's first game
    assert bt.find_returns(seq_of("..xxxxxxxx."), 8)[0] == [(10, 8)]


def test_episode_games_weeks_and_horizon():
    seq = seq_of(".xxxx." + "." * 8 + "-...")                     # return at game 5 (01-14, week 2)
    wk = week_of_fixture()
    e = bt.episode("s", "p", "p", "T", seq, 5, 4, wk, {"own": 0.2})
    assert e["Ra"] == 2 and e["ret"] == "2027-01-14"
    # after it: 01-16 (wk 2), 01-18, 01-20, 01-22, 01-24 (wk 3), ... until the unobserved game
    assert [g[2] for g in e["post"]] == list(range(1, 9))
    assert [g[1] for g in e["post"][:3]] == [0, 1, 1]
    ua = bt.units_a([e], "own", params())
    assert len(ua) == 1 and len(ua[0][1]) == 1                    # one return-week game after the return
    ub = bt.units_b([e], "own", 1, {"s": 2.0})
    assert len(ub[0][1]) == sum(1 for g in e["post"] if g[1] == 1)
    assert list(ub[0][2]["K"]) == pytest.approx([0.4] * len(ub[0][1]))


def test_team_sequences_reads_rows_on_the_team_only():
    sched = {"AAA": [BASE, BASE + timedelta(2), BASE + timedelta(4)], "BBB": [BASE + timedelta(1)]}
    rows = [{"date": BASE.isoformat(), "nba_team": "AAA", "had_game": True, "fantasy_points": 0.0},
            {"date": (BASE + timedelta(2)).isoformat(), "nba_team": "AAA", "had_game": False, "fantasy_points": 0.0},
            {"date": (BASE + timedelta(4)).isoformat(), "nba_team": "BBB", "had_game": False, "fantasy_points": 0.0}]
    seqs, bad = bt.team_sequences(rows, sched)
    assert seqs["AAA"] == [(BASE, True, True), (BASE + timedelta(2), False, False),
                           (BASE + timedelta(4), False, False)]
    assert bad == 1                                                # on AAA on its game day, no game


# ---------------------------------------------------------------- no future leak
def test_no_future_leak_readings_ignore_outcomes_after_the_return():
    wk = week_of_fixture()
    s1 = seq_of(".xxxx." + ".x.x.x..x.")
    s2 = s1[:6] + [(d, o, not m) for d, o, m in s1[6:]]            # every outcome after the return flipped
    e1 = bt.episode("s", "p", "p", "T", s1, 5, 4, wk, {"own": 0.2})
    e2 = bt.episode("s", "p", "p", "T", s2, 5, 4, wk, {"own": 0.2})
    for f in (bt.units_a, lambda e, pr, p: bt.units_b(e, pr, 4, {"s": 1.7})):
        u1, u2 = f([e1], "own", params()), f([e2], "own", params())
        for r in u1[0][2]:
            assert np.array_equal(u1[0][2][r], u2[0][2][r])        # the same predictions
        assert np.array_equal(u1[0][1], 1 - u2[0][1])              # only the outcomes change
    assert bt.find_returns(s1)[0][0] == bt.find_returns(s2)[0][0]  # the return itself is found the same


def test_no_future_leak_a_seasons_factor_ignores_its_own_outcomes():
    a = [_ep("s1", "a", 0.2, [["", 1, 1, 1]]), _ep("s2", "b", 0.2, [["", 1, 1, 0], ["", 1, 2, 1]])]
    b = [_ep("s1", "a", 0.2, [["", 1, 1, 0]]), a[1]]                # s1's own outcome changed
    assert bt.loso_factors(a, "own")["s1"] == bt.loso_factors(b, "own")["s1"]


def test_no_future_leak_the_own_prior_reads_earlier_seasons_only():
    row = lambda s, pts: {"season_key": s, "player_id": 7, "player_name": "x", "had_game": True,
                          "fantasy_points": pts}
    by1 = {"s1": [row("s1", 0.0)], "s2": [row("s2", 10.0)], "s3": [row("s3", 0.0)]}
    by2 = {"s1": [row("s1", 0.0)], "s2": [row("s2", 10.0)], "s3": [row("s3", 10.0)] * 5}
    assert bt.rb3.own_prior(by1, "s3", 0.2) == bt.rb3.own_prior(by2, "s3", 0.2)


# ---------------------------------------------------------------- the metric
def test_metric_known_answers():
    assert bt.rb3.logloss([0.5], [1])[0] == pytest.approx(math.log(2))
    assert bt.rb3.logloss([0.0], [1])[0] == pytest.approx(-math.log(0.001))   # P's miss, clipped
    assert bt.rb3.brier([0.2], [1])[0] == pytest.approx(0.64)


def test_table_on_a_two_player_fixture():
    units = [("a", np.array([1.0, 0.0]), {"P": np.array([0.0, 0.0]), "B": np.array([0.5, 0.5]), "H": np.array([0.2, 0.2])}),
             ("b", np.array([0.0]), {"P": np.array([0.0]), "B": np.array([0.5]), "H": np.array([0.2])})]
    t = bt.table(units, bt.READ_A, B=200)
    assert (t["games"], t["players"], t["misses"]) == (3, 2, 1)
    assert t["actual"] == pytest.approx(1 / 3)
    ll_p = (-math.log(0.001) - 2 * math.log(0.999)) / 3
    assert t["ll"]["P"][0] == pytest.approx(ll_p)
    assert t["ll"]["B"][0] == pytest.approx(math.log(2))
    assert t["brier"]["H"][0] == pytest.approx((0.64 + 0.04 + 0.04) / 3)
    assert t["pred"]["B"] == pytest.approx(0.5)
    assert t["diff_ll"]["P-B"][0] == pytest.approx(ll_p - math.log(2))
    assert t["diff_ll"]["B-P"][0] == pytest.approx(-t["diff_ll"]["P-B"][0])
    for r in bt.READ_A:
        assert t["ll"][r][1] <= t["ll"][r][2]                     # an interval, low to high
    cal = bt.calibration(units, bt.READ_A)
    assert cal["P"][0][2] == 3 and cal["B"][-2][2] == 0 and cal["B"][-1][2] == 3


# ---------------------------------------------------------------- the rule, on fabricated intervals
def _row(diffs, brier=None):
    """diffs: {"X-Y": (d, lo, hi)} as LL(X) - LL(Y); both orders filled."""
    out = {"diff_ll": {}, "diff_brier": {}}
    for key, (d, lo, hi) in diffs.items():
        a, b = key.split("-")
        out["diff_ll"][key] = [d, lo, hi]
        out["diff_ll"][f"{b}-{a}"] = [-d, -hi, -lo]
    for key, (d, lo, hi) in (brier or diffs).items():
        a, b = key.split("-")
        out["diff_brier"][key] = [d, lo, hi]
        out["diff_brier"][f"{b}-{a}"] = [-d, -hi, -lo]
    return out


def test_rule_a():
    tie = (0.01, -0.02, 0.03)
    assert bt.rule_a(_row({"P-B": tie, "P-H": tie, "B-H": tie}))["winner"] == "P"            # a tie keeps P
    assert bt.rule_a(_row({"P-B": (.5, .2, .8), "P-H": tie, "B-H": tie}))["winner"] == "B"
    assert bt.rule_a(_row({"P-B": tie, "P-H": (.5, .2, .8), "B-H": tie}))["winner"] == "H"
    v = bt.rule_a(_row({"P-B": (.5, .2, .8), "P-H": (.6, .3, .9), "B-H": tie}))
    assert v["winner"] == "B" and "not separated" in v["why"]                                # the tie-break
    assert bt.rule_a(_row({"P-B": (.5, .2, .8), "P-H": (.6, .3, .9), "B-H": (.1, .02, .2)}))["winner"] == "H"
    assert bt.rule_a(_row({"P-B": (.5, .2, .8), "P-H": (.6, .3, .9), "B-H": (-.1, -.2, -.02)}))["winner"] == "B"
    assert bt.rule_a(_row({"P-B": (-.5, -.8, -.2), "P-H": tie, "B-H": tie}))["winner"] == "P"  # B worse


def test_rule_b():
    win, tie = (0.02, 0.01, 0.03), (0.02, -0.01, 0.05)
    assert bt.rule_b([_row({"C-K": win})] * 3)["winner"] == "K"
    assert bt.rule_b([_row({"C-K": win}), _row({"C-K": win}), _row({"C-K": tie})])["winner"] == "C"   # 2 of 3
    assert bt.rule_b([_row({"C-K": tie})] * 3)["winner"] == "C"                               # a tie keeps C
    v = bt.rule_b([_row({"C-K": (-.02, -.03, -.01)})] * 3)
    assert v["winner"] == "C" and v["C_beats_K"]


# ---------------------------------------------------------------- the CLI
def test_out_must_be_under_to_delete(tmp_path):
    with pytest.raises(SystemExit):
        bt._scratch(tmp_path / "real")
    ok = bt._scratch(tmp_path / "_to_delete" / "rb4")
    assert ok.is_dir()


def test_constants_are_the_preregistered_ones():
    assert (bt.MIN_RUN, bt.BUMP_N, bt.SENS_N, bt.HORIZONS_B, bt.SEED, bt.BOOT) == (4, 15, (8, 30), (1, 2, 4), 20261209, 4000)
    assert bt.HIST_SEASONS == ("2017-18", "2018-19", "2021-22", "2022-23", "2023-24", "2024-25", "2025-26")


# ---------------------------------------------------------------- slow: a real season
@pytest.mark.slow
def test_a_real_season_builds_sane_returns():
    if not (ROOT / "data" / "historical" / "HISTORICAL_PLAYERLOG.json").is_file() \
            or not (ROOT / "data" / "nba_schedule_2025-26.json").is_file():
        pytest.skip("no historical log or 2025-26 schedule here")
    by = bt.rb3.load_log()
    eps, info = bt.history_episodes("2025-26", by)
    assert info["teams"] == 30 and info["returns"] > 10
    for e in eps:
        assert e["run"] >= 4 and 0.0 < e["mr"]["own"] < 1.0 and 0.0 < e["mr"]["league"] < 1.0
        js = [g[2] for g in e["post"]]
        assert js == list(range(1, len(js) + 1))                  # consecutive observed games
        ks = [g[1] for g in e["post"]]
        assert ks == sorted(ks) and (not ks or ks[0] >= 0)
        assert all(g[0] > e["ret"] for g in e["post"])
    f = bt.bump_factor(eps, "own")
    assert 0.2 < f < 5.0
