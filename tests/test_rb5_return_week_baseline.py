"""RB5 (Nick 12-09, RB4's reading B): on his RETURN WEEK's games strictly
after his return_date, an INJURY_OVERRIDES player misses at his plain rate --
the baseline applies there -- instead of being a certain play.

claude/HANDOFF_RB5_RETURN_WEEK_BASELINE_2026-12-09.md; the evidence is
claude/RB4_RESULT_2026-12-09.md. Unchanged, and pinned here: the return-date
game itself is a certain play; games before it are out; a return_games entry
without a date keeps its pro-rate and no baseline; out_weeks and out_from
weeks are governed whole; the tag stays suppressed for the whole return week;
the chain keeps its stationary start through the return week.
"""
import ast
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

from modules import absence
from modules import marginal_value as mv
from modules import miss_rate as mr
from modules import simulator_betting as sb
from modules.data_loader import FantasyData
from modules.projections import PlayerProjection, TeamProjections

ROOT = Path(__file__).parent.parent
SEED = 20261210
START = date(2026, 10, 19)                       # week 1's Monday
N_WEEKS = 5


def _wk(w):
    return [START + timedelta(days=7 * (w - 1) + k) for k in range(7)]


W2 = _wk(2)                                      # the return week: Mon..Sun
RET = W2[2]                                      # back on Wednesday


# =============================================================================
# baseline_applies by hand
# =============================================================================

def test_before_on_and_after_the_return_date():
    for d in W2:
        got = absence.baseline_applies(2, d, W2, (), 2, RET.isoformat())
        assert got is (d > RET), d


def test_a_date_object_and_a_longer_iso_string_read_the_same():
    for d in W2:
        assert absence.baseline_applies(2, d, W2, return_week=2, return_date=RET) is (d > RET)
        assert absence.baseline_applies(2, d, W2, return_week=2,
                                        return_date=RET.isoformat() + "T00:00:00") is (d > RET)


def test_an_out_weeks_week_is_governed_whole():
    # the return week also listed as out: out_weeks wins, the week stays baseline-free
    assert not any(absence.baseline_applies(2, d, W2, [2], 2, RET) for d in W2)
    # an ordinary out week before the return week
    assert not any(absence.baseline_applies(1, d, _wk(1), [1], 2, RET) for d in _wk(1))


def test_an_out_from_inside_the_return_week_governs_it_whole():
    assert not any(absence.baseline_applies(2, d, W2, (), 2, RET, out_from=W2[5]) for d in W2)
    # an out_from in another week doesn't touch the return week
    assert [absence.baseline_applies(2, d, W2, (), 2, RET, out_from=_wk(4)[1]) for d in W2] == \
        [d > RET for d in W2]


def test_a_return_games_entry_without_a_date_gets_no_baseline():
    assert not any(absence.baseline_applies(2, d, W2, (), 2, None) for d in W2)


def test_a_week_the_entry_does_not_touch_and_no_entry():
    for w in (3, 4):
        assert all(absence.baseline_applies(w, d, _wk(w), [1], 2, RET) for d in _wk(w))
    assert all(absence.baseline_applies(2, d, W2) for d in W2)


def test_a_malformed_date_raises_naming_the_player_and_a_day_outside_the_week_raises():
    with pytest.raises(ValueError, match="Someone"):
        absence.baseline_applies(2, W2[4], W2, (), 2, "12/09", player="Someone")
    with pytest.raises(ValueError, match="not in week 2"):
        absence.baseline_applies(2, _wk(3)[0], W2, (), 2, RET)


def test_override_governs_and_tag_suppressed_stay_per_week():
    """B doesn't bring the tag back, and the per-week readers keep their answer."""
    assert absence.override_governs(2, W2, (), 2, None)
    assert absence.tag_suppressed(2, W2, (), 2, None)


# =============================================================================
# A fixture season: one team (BOS) playing every day, weeks of seven days
# =============================================================================

def _world(return_week=2, return_date=RET, return_games=None, total_week_games=None):
    weeks = [{"week": w, "start_date": _wk(w)[0].isoformat(), "end_date": _wk(w)[-1].isoformat()}
             for w in range(1, N_WEEKS + 1)]
    games = [{"date": d.isoformat(), "home": "BOS", "away": "MIA"}
             for w in range(1, N_WEEKS + 1) for d in _wk(w)]
    data = FantasyData(schedule={"weeks": weeks}, nba_schedule={"games": games}, current_week=1)
    r = PlayerProjection(player_name="R", nba_team="BOS", positions=["PG"], projected_fppg=30.0,
                         projected_gp=60.0, return_week=return_week,
                         return_date=return_date.isoformat() if return_date else None,
                         return_games=return_games, total_week_games=total_week_games)
    h = PlayerProjection(player_name="H", nba_team="BOS", positions=["SG"], projected_fppg=25.0,
                         projected_gp=60.0)
    teams = {"Nick": TeamProjections("Nick", {"R": r, "H": h}, weekly_std_dev=100.0)}
    return data, teams, weeks


def _sim_avail(data, teams, weeks, draws, name, d, anchor):
    w = (d - START).days // 7 + 1
    return sb.availability_on(data, teams, weeks[w - 1], {}, draws, "Nick", name, d, anchor)


def test_the_plan_marks_the_baseline_per_game():
    data, teams, weeks = _world()
    plan = sb._week_plan(data, teams, weeks[1], ["Nick"])["Nick"]
    got = {d: e[7] for d, es in plan for e in es if e[8] == "R"}
    assert sorted(got) == [d for d in W2 if d >= RET]               # out before the date: not planned
    assert got == {d: d > RET for d in W2 if d >= RET}
    assert all(e[7] for _d, es in plan for e in es if e[8] == "H")


def test_the_simulator_out_before_plays_on_and_the_stationary_chain_after():
    data, teams, weeks = _world()
    anchor = W2[0]
    draws = sb.KeyedDraws(SEED, 4000)
    base = sb.baseline_blocks(data, teams, draws, anchor, ["Nick"])["R"]
    assert base.override[0] == 7 and not base.healthy                # the stationary start, as RB2
    for d in W2:
        a = _sim_avail(data, teams, weeks, draws, "R", d, anchor)
        if d < RET:
            assert not a.any(), d
        elif d == RET:
            assert a.all(), d
        else:
            assert np.array_equal(a, ~base.missed(d)), d                # the chain's own draws
            assert 0 < (~a).mean() < 0.5, d
    # the stationary chain on those days: its expected miss there is the plain rate
    exp = base.expected_missed()
    for d in W2[3:]:
        assert exp[base.dates.index(d)] == pytest.approx(base.rate)
    assert base.rate == pytest.approx((82 - 60) / 82)


def test_marginal_value_gives_the_same_masks():
    """The parity: simulate_week_matrix's availability and marginal_value's are
    one model, on a return week too."""
    data, teams, weeks = _world()
    anchor = W2[0]
    n = 3000
    draws = sb.KeyedDraws(SEED, n)
    ctx = mv.build_context({k: v for k, v in teams["Nick"].players.items()}, {"Nick": ["R", "H"]},
                           data.nba_schedule, data.schedule["weeks"], "this_week", 1,
                           injury_statuses={}, sims=n, seed=SEED)
    assert ctx.weeks == [2] and ctx.days[0][0] == anchor
    for name in ("R", "H"):
        for d in W2:
            a = mv._draws(ctx, ctx.player(name), d, 2)
            b = _sim_avail(data, teams, weeks, draws, name, d, anchor)
            assert np.array_equal(a, b), (name, d, int((a != b).sum()))
    # and the after-date games really are drawn (not certain plays) in both
    assert not mv._draws(ctx, ctx.player("R"), W2[4], 2).all()


def test_with_the_anchor_after_the_return_date_the_chain_still_starts_stationary():
    data, teams, weeks = _world()
    anchor = W2[4]                                   # Friday: after Wednesday's return
    draws = sb.KeyedDraws(SEED, 2000)
    base = sb.baseline_blocks(data, teams, draws, anchor, ["Nick"])
    assert base["R"].override[0] == 3                # Fri, Sat, Sun still in the governed week
    assert base["R"].healthy is False                # stationary, not RB4's H
    assert base["H"].healthy is True                 # the rule is live here: no entry starts healthy
    for d in W2[4:]:
        a = _sim_avail(data, teams, weeks, draws, "R", d, anchor)
        assert np.array_equal(a, ~base["R"].missed(d)), d


def test_a_return_games_entry_without_a_date_keeps_its_pro_rate_and_no_baseline():
    data, teams, weeks = _world(return_date=None, return_games=7, total_week_games=7)
    draws = sb.KeyedDraws(SEED, 2000)
    for d in W2:
        assert _sim_avail(data, teams, weeks, draws, "R", d, W2[0]).all(), d   # 7 of 7: every game


def test_the_tag_stays_suppressed_for_the_whole_return_week():
    data, teams, weeks = _world()
    draws = sb.KeyedDraws(SEED, 500)
    assert sb.tag_blocks(data, teams, {"R": "O"}, draws, W2[0]) == {}


def test_miss_rate_counts_the_after_date_games_as_planned_games():
    data, teams, weeks = _world()
    draws = sb.KeyedDraws(SEED, 4000)
    got = mr.simulated(data, teams, [2], {}, draws, W2[0], ["Nick"], exclude_governed=True)
    assert got["excluded_games"] == 3                # Mon, Tue (out) and Wednesday's return
    assert got["games"] == 7 + 4                     # H's seven, R's four after the date
    base = sb.baseline_blocks(data, teams, draws, W2[0], ["Nick"])
    want = sum(float(base[n].missed(d).mean()) for n, ds in (("H", W2), ("R", W2[3:])) for d in ds)
    assert got["missed"] == pytest.approx(want)
    # the weeks 1-15 form counts every game: the entry's two outs as misses, the return game played
    whole = mr.simulated(data, teams, [2], {}, draws, W2[0], ["Nick"])
    assert whole["games"] == 14 and whole["excluded_games"] == 0
    assert whole["missed"] == pytest.approx(want + 2)


# =============================================================================
# Source pins
# =============================================================================

def _calls(path, fn):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call)
            and (getattr(n.func, "attr", None) == fn or getattr(n.func, "id", None) == fn)]


def test_the_three_callers_gate_the_baseline_through_baseline_applies():
    for path in ("modules/simulator_betting.py", "modules/marginal_value.py", "modules/miss_rate.py"):
        assert len(_calls(path, "baseline_applies")) == 1, path
        assert not _calls(path, "override_governs"), path


def test_override_absence_still_counts_the_whole_return_week():
    """The chain's start reads override_absence's governed count: RB5 must not
    change what it counts (the return week's games after the date included)."""
    weeks = {w: _wk(w) for w in range(1, N_WEEKS + 1)}
    team = [d for w in weeks.values() for d in w]
    gov, missed = absence.override_absence(weeks, team, W2[0], (), 2, RET)
    assert (gov, missed) == (7, 2.0)
