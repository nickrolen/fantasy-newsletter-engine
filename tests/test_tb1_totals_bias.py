"""TB1: the totals-bias study harness (scripts/totals_bias.py), on made-up data
(the synthetic league: Marcus, Tyler, Dana, Jordan), plus one read-only real run.

Every number here is worked by hand. The harness changes no engine file and
writes only under _to_delete/."""

import importlib.util
import json
import math
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("totals_bias", ROOT / "scripts" / "totals_bias.py")
tb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tb)


# --------------------------------------------------------------------------- the pre-registration

def test_the_preregistered_constants_are_pinned():
    assert tb.P1_WEEKS == (4, 5, 6, 7)
    assert tb.P2_WEEKS == (5, 6, 7, 8)
    assert tb.MIN_SIZE == 0.02
    assert tb.POST32_FROM == "2026-11-25"
    assert tb.POST32_MIN == 0.01
    assert (tb.Z_ALPHA, tb.Z_POWER) == (1.96, 0.84)
    doc = tb.__doc__
    assert "11:45 AM Phoenix" in doc and "before any real outcome was computed" in doc


def test_t_quantiles():
    assert tb.t975(3) == 3.182 and tb.t975(1) == 12.706
    assert tb.t975(35) == tb.t975(30)              # the next smaller df: never narrower
    with pytest.raises(tb.StudyError):
        tb.t975(0)


# --------------------------------------------------------------------------- the statistics by hand

def test_week_stats_by_hand():
    s = tb.week_stats({1: 0.02, 2: 0.04, 3: 0.06})
    assert s["n"] == 3 and s["mean"] == pytest.approx(0.04)
    assert s["sd"] == pytest.approx(0.02)
    assert s["se"] == pytest.approx(0.02 / math.sqrt(3))
    assert s["lo"] == pytest.approx(0.04 - 4.303 * 0.02 / math.sqrt(3))
    assert s["hi"] == pytest.approx(0.04 + 4.303 * 0.02 / math.sqrt(3))
    assert s["lo"] == pytest.approx(-0.00969, abs=1e-5) and not tb.excludes_zero(s)


def test_excludes_zero_both_ways():
    assert not tb.excludes_zero(tb.week_stats({1: -0.05, 2: 0.05}))
    assert tb.excludes_zero(tb.week_stats({1: 0.050, 2: 0.051, 3: 0.049}))
    assert tb.excludes_zero(tb.week_stats({1: -0.050, 2: -0.051, 3: -0.049}))
    assert not tb.excludes_zero(tb.week_stats({1: 0.05}))   # one week: no interval


def test_cluster_mean_by_hand():
    rows = [{"v": 1.0, "c": "x"}, {"v": 3.0, "c": "x"}, {"v": 5.0, "c": "y"}, {"v": 7.0, "c": "y"}]
    s = tb.cluster_mean(rows, "v", "c")
    # mean 4; residual sums: x (-3 + -1) = -4, y (1 + 3) = 4; var = 2/1 * (16 + 16) / 16 = 4
    assert s["mean"] == 4 and s["clusters"] == 2
    assert s["se"] == pytest.approx(2.0)
    assert s["lo"] == pytest.approx(4 - 12.706 * 2)


def test_weeks_needed_by_hand():
    assert tb.weeks_needed(0.04, 0.02) == 32         # (2.8 * 2)^2 = 31.36
    assert tb.weeks_needed(0.04, -0.04) == 8         # 7.84
    assert tb.weeks_needed(None, 0.02) is None


def test_shape_by_hand():
    s = tb.shape([1.0, 2.0, 3.0, 10.0])
    assert s["mean"] == 4 and s["median"] == 2.5 and s["mean_minus_median"] == 1.5
    assert s["skew"] > 0 and s["p_over_mean"] == 0.25
    sym = tb.shape([1.0, 2.0, 3.0, 4.0, 5.0])
    assert sym["skew"] == pytest.approx(0.0) and sym["mean_minus_median"] == 0


# --------------------------------------------------------------------------- the units

def _line(week, a, b, pa, pb, xa, xb, total, as_of="2026-11-30", banked=0.0):
    return {"week": week, "manager_a": a, "manager_b": b, "projected_a": pa, "projected_b": pb,
            "actual_a": xa, "actual_b": xb, "total": total, "banked_a": banked, "banked_b": 0.0,
            "as_of": as_of, "engine_commit": "abc1234def"}


def test_team_weeks_and_the_week_means():
    ls = [_line(4, "Marcus", "Tyler", 1000.0, 1200.0, 1100.0, 1140.0, 2200),
          _line(4, "Dana", "Jordan", 900.0, 1000.0, 900.0, 1050.0, 1900),
          {**_line(5, "Marcus", "Dana", 1000.0, 1000.0, 0, 0, 2000), "actual_a": None}]   # unsettled: skipped
    rows = tb.team_weeks(ls)
    assert len(rows) == 4
    r = {x["manager"]: x["r"] for x in rows}
    assert r["Marcus"] == pytest.approx(0.10) and r["Tyler"] == pytest.approx(-0.05)
    assert r["Dana"] == 0 and r["Jordan"] == pytest.approx(0.05)
    assert tb.by_week_mean_r(rows, (4, 5)) == {4: pytest.approx(0.025)}


def test_a_line_priced_after_points_banked_is_refused():
    with pytest.raises(tb.StudyError):
        tb.team_weeks([_line(4, "Marcus", "Tyler", 1000.0, 1000.0, 1.0, 1.0, 2000, banked=5.0)])


def _closing(week, days, exp_a, exp_b):
    return {"week": week, "remaining_dates": days,
            "lines": [{"manager_a": "Marcus", "manager_b": "Tyler",
                       "daily_expected_a": dict(zip(days, exp_a)), "daily_expected_b": dict(zip(days, exp_b)),
                       "projected_final_a": sum(exp_a), "projected_final_b": sum(exp_b)}]}


def _live(days_banked, ba, bb):
    return {"lines": [{"manager_a": "Marcus", "manager_b": "Tyler",
                       "daily_banked_a": dict(zip(days_banked, ba)), "daily_banked_b": dict(zip(days_banked, bb))}]}


def test_actual_nights_and_the_derived_last_night():
    days = ["2026-11-16", "2026-11-17", "2026-11-18"]
    closing = _closing(5, days, [100.0, 110.0, 120.0], [90.0, 90.0, 90.0])
    live = _live(days[:2], [95.0, 130.0], [80.0, 70.0])
    act = tb.actual_nights(live, closing, {"Marcus": 345.0, "Tyler": 250.0}, days[-1])
    assert act["Marcus"] == {days[0]: 95.0, days[1]: 130.0, days[2]: 120.0}
    assert act["Tyler"][days[2]] == 100.0
    rows = tb.team_nights(closing, act)
    assert len(rows) == 6
    # week ratio: actual 345 + 250 = 595, expected 330 + 270 = 600 -> -5/600
    assert tb.ratio_by_week(rows) == {5: pytest.approx(-5 / 600)}
    assert tb.pooled_ratio(rows) == pytest.approx(-5 / 600)


def test_an_unfinished_week_counts_only_its_finished_nights():
    days = ["2026-12-14", "2026-12-15", "2026-12-16"]
    closing = _closing(8, days, [100.0, 100.0, 100.0], [50.0, 50.0, 50.0])
    act = tb.actual_nights(_live(days[:2], [110.0, 90.0], [60.0, 60.0]), closing, None, days[1])
    rows = tb.team_nights(closing, act)
    assert {r["date"] for r in rows} == set(days[:2])
    assert tb.ratio_by_week(rows) == {8: pytest.approx((320 - 300) / 300)}


def test_a_night_is_never_invented():
    days = ["2026-11-16", "2026-11-17", "2026-11-18"]
    closing = _closing(5, days, [1.0, 1.0, 1.0], [1.0, 1.0, 1.0])
    with pytest.raises(tb.StudyError):              # a middle night missing
        tb.actual_nights(_live([days[0], days[2]], [1.0, 1.0], [1.0, 1.0]), closing, {"Marcus": 3, "Tyler": 3},
                         days[-1])
    with pytest.raises(tb.StudyError):              # the last night with no settled total
        tb.actual_nights(_live(days[:2], [1.0, 1.0], [1.0, 1.0]), closing, None, days[-1])
    with pytest.raises(tb.StudyError):              # a total below the banked nights
        tb.actual_nights(_live(days[:2], [5.0, 5.0], [1.0, 1.0]), closing, {"Marcus": 3, "Tyler": 3}, days[-1])


def test_daily_expected_must_add_to_the_projected_final():
    days = ["2026-11-16", "2026-11-17"]
    closing = _closing(5, days, [100.0, 100.0], [50.0, 50.0])
    closing["lines"][0]["projected_final_a"] = 250.0
    with pytest.raises(tb.StudyError):
        tb.team_nights(closing, {"Marcus": {days[0]: 1.0}, "Tyler": {days[0]: 1.0}})


def test_over_under_counts_by_week():
    ls = [_line(4, "Marcus", "Tyler", 1, 1, 1100.0, 1140.0, 2200),     # 2240 over
          _line(4, "Dana", "Jordan", 1, 1, 900.0, 1000.0, 1900),       # 1900 push
          _line(5, "Marcus", "Dana", 1, 1, 900.0, 1000.0, 2000)]       # under
    o = tb.over_under(ls)
    assert (o["over"], o["under"], o["push"]) == (1, 1, 1)
    assert o["by_week"] == {4: ["over", "push"], 5: ["under"]}


def test_player_games_by_hand():
    rows = [{"kind": "day", "date": "2026-12-10", "player": "A", "proj": 30.0, "eff": 28.0},
            {"kind": "day", "date": "2026-12-10", "player": "B", "proj": 20.0, "eff": 21.0},
            {"kind": "day", "date": "2026-12-11", "player": "A", "proj": 30.0, "eff": 28.0},
            {"kind": "day", "date": "2026-12-11", "player": "C", "proj": 10.0, "eff": 10.0},   # missed
            {"kind": "day", "date": "2026-12-11", "player": "Z", "proj": 10.0, "eff": 10.0},   # unmatched
            {"kind": "day", "date": "2026-12-12", "player": "A", "proj": 30.0, "eff": 28.0},   # not finished
            {"kind": "week", "week": 1, "player": "A", "proj": 30.0}]
    act = {("A", "2026-12-10"): (36.0, 1), ("B", "2026-12-10"): (14.0, 1), ("A", "2026-12-11"): (33.0, 1),
           ("C", "2026-12-11"): (0.0, 0), ("A", "2026-12-12"): (50.0, 1)}
    pg = tb.player_games(rows, lambda n, d: act.get((n, d)), "2026-12-11")
    assert (pg["played"], pg["missed"], pg["unmatched"]) == (3, 1, 1)
    assert pg["miss_share"] == 0.25 and pg["nights"] == 2
    # d_proj: +6, -6, +3 -> mean 1; d_eff: +8, -7, +5 -> mean 2
    assert pg["vs_proj"]["mean"] == pytest.approx(1.0) and pg["vs_eff"]["mean"] == pytest.approx(2.0)
    assert pg["ratio_proj"] == pytest.approx(83 / 80 - 1) and pg["ratio_eff"] == pytest.approx(83 / 77 - 1)
    assert pg["share_over_proj"] == pytest.approx(2 / 3)
    # clusters: 12-10 residuals (5, -7) sum -2; 12-11 (2) sum 2 -> var = 2 * 8 / 9
    assert pg["vs_proj"]["se"] == pytest.approx(math.sqrt(2 * 8 / 9))


# --------------------------------------------------------------------------- the rule

def _st(mean, lo, hi):
    return {"n": 4, "mean": mean, "lo": lo, "hi": hi, "sd": 0.01}


def test_the_rule_on_fabricated_intervals():
    up = _st(0.05, 0.01, 0.09)
    assert tb.verdict(up, up, 0.03)["verdict"] == "SUPPORTED"
    assert tb.verdict(up, up, 0.005)["verdict"] == "OLD_ENGINES_ONLY"      # post-32 under 1%
    assert tb.verdict(up, up, -0.02)["verdict"] == "OLD_ENGINES_ONLY"      # post-32 the other way
    assert tb.verdict(up, up, None)["verdict"] == "OLD_ENGINES_ONLY"
    wide = _st(0.05, -0.01, 0.11)
    assert tb.verdict(up, wide, 0.03)["verdict"] == "HINT"                 # P2 includes 0
    assert tb.verdict(wide, wide, 0.03)["verdict"] == "HINT"
    small = _st(0.015, 0.012, 0.018)
    assert tb.verdict(small, small, 0.03)["verdict"] == "NONE"             # under 2% both ways
    assert tb.verdict(up, _st(-0.05, -0.09, -0.01), 0.03)["verdict"] == "NONE"   # opposite signs
    down = _st(-0.05, -0.09, -0.01)
    assert tb.verdict(down, down, -0.03)["verdict"] == "SUPPORTED"         # symmetric


def test_an_independent_recount_of_p1():
    """P1 by a second route (plain arithmetic, no harness code): week means of r."""
    ls = [_line(4, "Marcus", "Tyler", 1000.0, 1000.0, 1050.0, 1010.0, 2000),
          _line(4, "Dana", "Jordan", 800.0, 1000.0, 820.0, 990.0, 1800),
          _line(5, "Marcus", "Dana", 1100.0, 900.0, 1100.0, 990.0, 2000),
          _line(5, "Tyler", "Jordan", 1000.0, 1000.0, 980.0, 1060.0, 2000)]
    w4 = (0.05 + 0.01 + 0.025 - 0.01) / 4
    w5 = (0.0 + 0.10 - 0.02 + 0.06) / 4
    s = tb.week_stats(tb.by_week_mean_r(tb.team_weeks(ls), (4, 5)))
    assert s["values"] == {4: pytest.approx(w4), 5: pytest.approx(w5)}
    assert s["mean"] == pytest.approx((w4 + w5) / 2)
    assert s["sd"] == pytest.approx(abs(w4 - w5) / math.sqrt(2))


# --------------------------------------------------------------------------- read-only

def test_out_must_be_scratch(tmp_path):
    with pytest.raises(SystemExit):
        tb.main(["--out", str(tmp_path / "x"), "--part", "report"])


def test_the_harness_writes_nothing_but_its_own_scratch():
    src = (ROOT / "scripts" / "totals_bias.py").read_text(encoding="utf-8")
    for bad in ("atomic_write_json", "save_log", "rl.price(", "rl.refresh(", "_write(", "settle(",
                "state.py", "oauth2"):
        assert bad not in src, bad
    assert "dry_run=True" in src and "write_text" in src
    assert src.count("write_text") == 3             # units.json, pills.json, skew.json under --out


@pytest.mark.slow
def test_real_units_read_only():
    need = [ROOT / "data" / "calibration" / "published_lines.json", ROOT / "output" / "closing_line_week8.json",
            ROOT / "data" / "projection_log.jsonl", ROOT / "data" / "PLAYERLOG.xlsx"]
    if not all(p.exists() for p in need):
        pytest.skip("no real state here")
    u = tb.real_units(ROOT)
    assert u["p1"]["n"] == 4 and u["p2"]["n"] == 4
    assert u["nights_n"] > 100
    assert u["recount_max_diff"] is not None and u["recount_max_diff"] < 0.05
    assert u["verdict"]["verdict"] in ("SUPPORTED", "OLD_ENGINES_ONLY", "HINT", "NONE")
    assert u["player_games"]["played"] > 0
