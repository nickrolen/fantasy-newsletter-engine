"""RB3: the rest-entry back-test's harness (scripts/backtest_rest_entries.py).

The readings by hand, the detector on a fixture, the metric on a known
answer, no future leak, and (slow, skipped without the caches) a real season.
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
_spec = importlib.util.spec_from_file_location("backtest_rest_entries",
                                               ROOT / "scripts" / "backtest_rest_entries.py")
bt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bt)

from modules import absence  # noqa: E402

FLAG = {"last_second_nights": 4, "sat_at_least": 2}


def params(n=10):
    return absence.BaselineParams(n, 0.75, 1.24, 9.5, "healthy_at_anchor", True)


BASE = date(2027, 1, 1)
# ten games, second nights 01-02, 01-07, 01-12
TEN = [BASE + timedelta(days=o) for o in (0, 1, 3, 5, 6, 8, 10, 11, 13, 15)]


# ---------------------------------------------------------------- the readings
def test_short_absence_share_is_iA2s_28_percent():
    assert bt.short_absence_share(params()) == pytest.approx(0.75 * 1.24 / (0.75 * 1.24 + 0.25 * 9.5))
    assert round(bt.short_absence_share(params()), 4) == 0.2814


def test_the_three_readings_by_hand():
    # t = 01-03: R = 8 games left, k = 2 second nights (01-07, 01-12); mr 0.3, mr R = 2.4
    r = bt.readings(0.3, TEN, BASE + timedelta(days=2), params())
    assert (r["R"], r["k"]) == (8, 2)
    assert round(r["N"], 3) == 0.067          # (2.4 - 2) / 6
    assert round(r["K"], 3) == 0.300          # the plain rate
    assert round(r["M"], 3) == 0.287          # (2.4 - min(2, .2814 x 2.4)) / 6
    assert r["N"] == pytest.approx(0.4 / 6)
    assert r["M"] == pytest.approx((2.4 - 0.75 * 1.24 / 3.305 * 2.4) / 6)


def test_net_floors_at_zero_and_m_never_below_n():
    r = bt.readings_from_counts(0.1, 50, 11, params())     # Haliburton's shape: k > mr R
    assert r["N"] == 0.0 and r["K"] == 0.1
    assert r["M"] == pytest.approx((5.0 - 0.75 * 1.24 / 3.305 * 5.0) / 39)
    for mr in (0.05, 0.17, 0.27, 0.4):
        for k in (0, 5, 13, 20):
            x = bt.readings_from_counts(mr, 63, k, params())
            assert x["N"] - 1e-12 <= x["M"]


def test_m_reproduces_iA2s_kyrie():
    # IA2 s.1: mr .268, 63 games, 13 second nights -> net 7.8%; middle "13 + 12.2 ~ 25"
    r = bt.readings_from_counts(0.268, 63, 13, params())
    assert round(r["N"], 3) == 0.078
    assert r["M"] * 50 == pytest.approx(12.13, abs=0.01)
    assert 13 + r["M"] * 50 == pytest.approx(25.2, abs=0.15)


def test_n_is_the_engines_own_rate():
    t = BASE + timedelta(days=2)
    p = params()
    rest = absence.rest_absence({"kind": "b2b"}, TEN, t, absence.remaining_team_games(TEN, t, p))
    bb = absence.BaselineBlocks(1, "2026-27", "X", TEN, t, 0.3, 2, p, start=t, tagged=False, rest=rest)
    assert bt.readings(0.3, TEN, t, p)["N"] == bb.rate
    keep = absence.BaselineBlocks(1, "2026-27", "X", TEN, t, 0.3, 2, p, start=t, tagged=False)
    assert bt.readings(0.3, TEN, t, p)["K"] == keep.rate


def test_game_probs_keep_b2b_nights_in_the_chain():
    t = BASE + timedelta(days=2)
    gp = bt.game_probs(0.2, TEN, t, params(), healthy=True)
    want = absence.absent_probabilities(0.2, 8, params(), True)
    assert list(gp.values()) == pytest.approx(list(want))
    st = bt.game_probs(0.2, TEN, t, params(), healthy=False)
    assert list(st.values()) == pytest.approx([0.2] * 8)


# ---------------------------------------------------------------- the detector
# 15 games every other day, then b2bs at offsets 30-31, 37-38, 44-45
OFFS = list(range(0, 30, 2)) + [30, 31, 33, 35, 37, 38, 40, 42, 44, 45, 47]
TEAM = [BASE + timedelta(days=o) for o in OFFS]


def days_for(sat_offsets, observed=OFFS):
    return {(BASE + timedelta(days=o)).isoformat(): [0.0 if o in sat_offsets else 30.0, 0 if o in sat_offsets else 1]
            for o in observed}


def test_detector_flags_on_the_second_sit():
    t = bt.entry_day(days_for({31, 38}), TEAM, FLAG)
    assert t == BASE + timedelta(days=39)                  # the morning after 01-39's sit


def test_detector_waits_for_the_minimum_team_games():
    t = bt.entry_day(days_for({31, 38}), TEAM, FLAG, min_team_games=25)
    assert t == BASE + timedelta(days=46)                  # after the 25th game; still 2 of 3


def test_detector_skips_a_player_in_a_long_absence_and_counts_after_played_only():
    # sat 31; missed 37 AND 38: 38's first night wasn't played, so it isn't a rest night
    assert bt.entry_day(days_for({31, 37, 38}), TEAM, FLAG) is None


def test_detector_reads_no_unobserved_night_as_played():
    # 31's first night not observed: 31 isn't counted, so only 38 is a sit (1 of 2)
    observed = [o for o in OFFS if o != 30]
    assert bt.entry_day(days_for({31, 38}, observed), TEAM, FLAG) is None


# ---------------------------------------------------------------- no future leak
def test_no_future_leak():
    days = days_for({31, 38})
    t = bt.entry_day(days, TEAM, FLAG)
    # garbage on every day from t on: read, it would raise
    poisoned = {k: (v if date.fromisoformat(k) < t else [None, "not a number"]) for k, v in days.items()}
    assert bt.entry_day(poisoned, TEAM, FLAG) == t
    flipped = {k: (v if date.fromisoformat(k) < t else [0.0, 0]) for k, v in days.items()}
    assert bt.entry_day(flipped, TEAM, FLAG) == t
    p = params(len(TEAM))
    a = bt.build_entry("x", "P", "P", "XXX", TEAM, t, days, {"own": 0.2}, p)
    b = bt.build_entry("x", "P", "P", "XXX", TEAM, t, flipped, {"own": 0.2}, p)
    assert a["rates"] == b["rates"] and a["probs"] == b["probs"]
    assert [g[3] for g in a["games"]] != [g[3] for g in b["games"]]
    assert all(date.fromisoformat(g[0]) >= t for g in a["games"])


def test_scored_games_end_at_the_first_unobserved_game():
    observed = [o for o in OFFS if o != 42]
    t = BASE + timedelta(days=39)
    g = bt.scored_games(days_for(set(), observed), TEAM, t)
    assert [x[0] for x in g] == [BASE + timedelta(days=40)]
    g2 = bt.scored_games(days_for(set(), observed), TEAM, t, skip={BASE + timedelta(days=42)})
    assert [x[0] for x in g2] == [BASE + timedelta(days=o) for o in (40, 44, 45, 47)]
    assert [x[2] for x in g2] == [False, False, True, False]


# ---------------------------------------------------------------- the metric
def test_logloss_and_brier_known_answers():
    assert bt.logloss([0.5, 0.5], [1, 0]).mean() == pytest.approx(math.log(2))
    assert bt.logloss([0.0], [1])[0] == pytest.approx(-math.log(0.001))
    assert bt.logloss([1.0], [0])[0] == pytest.approx(-math.log(0.001))
    assert bt.brier([0.2], [1])[0] == pytest.approx(0.64)


def _e(pkey, games, probs, mr=0.2):
    return {"pkey": pkey, "games": games, "rates": {"v": {"mr": mr}},
            "probs": {f"v|s|{x}": probs[x] for x in bt.READINGS}}


FIX = [_e("A", [["d", 0, 0, 1], ["d", 5, 0, 0], ["d", 6, 1, 1]],
          {"N": [0.5, 0.5, 0.5], "K": [0.9, 0.1, 0.9], "M": [0.5, 0.5, 0.5]}),
       _e("B", [["d", 20, 0, 0]], {"N": [0.5], "K": [0.1], "M": [0.5]})]


def test_table_on_a_fixture():
    h14 = bt.table(FIX, "v|s", 14, B=200)
    assert (h14["games"], h14["players"], h14["misses"]) == (2, 1, 1)
    assert h14["ll"]["N"][0] == pytest.approx(math.log(2))
    assert h14["ll"]["K"][0] == pytest.approx(-math.log(0.9))
    assert h14["ll"]["N"][1:] == pytest.approx([math.log(2)] * 2)          # one player: no spread
    ros = bt.table(FIX, "v|s", None, B=200)
    assert ros["games"] == 3 and ros["players"] == 2
    assert ros["ll"]["K"][0] == pytest.approx(-math.log(0.9))
    assert ros["diff_ll"]["N-K"][0] == pytest.approx(math.log(2) + math.log(0.9))
    assert ros["pred"]["K"] == pytest.approx((0.9 + 0.1 + 0.1) / 3)
    assert ros["actual"] == pytest.approx(1 / 3)


def test_calibration_and_double_count_on_a_fixture():
    cal = bt.calibration(FIX, "v|s")
    k = {round(r[0], 2): r for r in cal["K"]}
    assert k[0.05][2] == 0
    assert k[0.1][2] == 2 and k[0.1][3] == pytest.approx(0.1) and k[0.1][4] == 0.0
    assert k[0.3][2] == 1 and k[0.3][4] == 1.0
    dc = bt.double_count(FIX, "v|s", B=200)
    assert dc["entries"] == 2 and dc["b2b_nights"] == 1 and dc["b2b_sat"] == 1
    assert dc["actual_per_entry"] == pytest.approx(1.0)                    # A: 2 misses, B: 0
    assert dc["pred_per_entry"]["N"] == pytest.approx((0.5 + 0.5 + 1 + 0.5) / 2)
    assert dc["projection_per_entry"] == pytest.approx((0.2 * 3 + 0.2 * 1) / 2)


def _rows(nk, nm, km):
    def r(d):
        return {"diff_ll": {"N-K": d[0], "N-M": d[1], "K-M": d[2]}}
    return {h: r((nk, nm, km)) for h, _ in bt.HORIZONS}


def test_the_rule():
    pos, neg, zero = [0.02, 0.01, 0.03], [-0.02, -0.03, -0.01], [0.01, -0.01, 0.02]
    assert bt.verdict(_rows(zero, zero, zero))["winner"] == "N"           # a tie keeps N
    assert bt.verdict(_rows(pos, zero, zero))["winner"] == "K"
    assert bt.verdict(_rows(zero, pos, zero))["winner"] == "M"
    assert bt.verdict(_rows(pos, pos, zero))["winner"] == "K"             # both, not separated: K
    assert bt.verdict(_rows(pos, pos, pos))["winner"] == "M"              # K - M > 0: M better
    assert bt.verdict(_rows(pos, pos, neg))["winner"] == "K"
    v = bt.verdict(_rows(neg, neg, zero))
    assert v["winner"] == "N" and v["N_beats_K"] and v["N_beats_M"]
    # lower at two horizons only: not a win
    rows = _rows(pos, zero, zero)
    rows["H14"]["diff_ll"]["N-K"] = zero
    assert bt.verdict(rows)["winner"] == "N"


def test_out_must_be_scratch(tmp_path):
    with pytest.raises(SystemExit):
        bt._scratch(tmp_path / "somewhere")
    assert bt._scratch(tmp_path / "_to_delete" / "rb3").is_dir()


# ---------------------------------------------------------------- the real run
LOG = ROOT / "data" / "historical" / "HISTORICAL_PLAYERLOG.json"
SCHED = ROOT / "data" / "nba_schedule_2025-26.json"


@pytest.mark.slow
def test_a_real_season_builds_sane_entries():
    if not (LOG.is_file() and SCHED.is_file()):
        pytest.skip("the historical log or the 2025-26 schedule is not on this machine")
    cfg = json.loads((ROOT / "config" / "league_config.json").read_text())
    p = absence.baseline_params(cfg)
    flag = absence.rest_config(cfg)["flag"]
    by = bt.load_log()
    entries, info = bt.history_entries("2025-26", by, flag, p)
    assert info["teams"] == 30 and not info["log_teams_not_in_schedule"]
    assert entries
    sched = bt.history_schedule("2025-26")
    for e in entries:
        t = date.fromisoformat(e["t"])
        S = sched[e["team"]]
        assert sum(1 for d in S if d < t) >= bt.MIN_TEAM_GAMES
        assert all(date.fromisoformat(g[0]) >= t for g in e["games"])
        for pr in ("own", "league"):
            r = e["rates"][pr]
            assert 0.0 <= r["N"] <= r["M"] + 1e-12 and r["K"] == pytest.approx(r["mr"])
        for v in e["probs"].values():
            assert len(v) == len(e["games"]) and all(0.0 <= x <= 1.0 for x in v)
