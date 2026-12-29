"""AR2: Rest of season finds the moves that raise title odds most
(claude/HANDOFF_AR2_TITLE_ODDS_SCREEN_2026-11-30.md). The leverage's one
definition, the title screen (the Durant shape, the stash through the plan),
the union, the re-pricing and the "within the noise of #1" mark, the recall
script, the merged day notes (K15) and the hub's mark. Made-up players only."""

import inspect
import math
from datetime import date
from types import SimpleNamespace as NS

import numpy as np
import pytest

import advice_goals_fixture as GF
from modules import advice_goals as ag, advice_v2 as av, injured_drop, title_odds_run

ST = av.Settings()
TITLE = ag.TitleScreen(finalists=20, drops=10, adds=25, reprice_top=6, reprice_sims=2000, reprice_long_sims=400,
                       stash=3)


def _ids(moves):
    return {(m.add, m.drop) for m in moves}


def _ros(fx):
    return {g.key: g for g in ag.goals_for(1, fx.week_dates(), GF.CFG)}["ros"]


# =============================================================================
# 1. the leverage: one definition
# =============================================================================

def test_the_title_leverage_is_the_stakes_causal_leverage_through_the_one_price():
    fx = GF.durant_fixture()
    inp = GF.durant_inputs(fx)
    assert av.title_leverage(inp, "Nick", 3) == pytest.approx(0.4)
    assert av.title_leverage(inp, "Nick", 1) == pytest.approx(0.01)
    # a point's value: L x the margin's density at zero (injured_drop's one price of a point)
    pv = av.title_point_values(inp, "Nick")
    assert sorted(pv) == [1, 2, 3]
    for w, v in pv.items():
        ws = inp.stakes["Nick"].weeks[w]
        assert v == pytest.approx(av.title_leverage(inp, "Nick", w) * ws.density())
    # the source pins: no second copy of the leverage or of a point's price
    assert "_leverage_parts" in inspect.getsource(av.title_leverage)
    assert "injured_drop.win_value_parts" in inspect.getsource(av._leverage_parts)
    assert "injured_drop.point_value_parts" in inspect.getsource(av.title_point_values)
    assert "def leverage" not in inspect.getsource(ag)


def test_a_must_win_week_has_more_leverage_than_a_decided_one_and_a_tie_counts_half():
    rng = np.random.default_rng(1)
    n = 4000
    must = rng.integers(0, 2, n).astype(float)           # the title goes with this week
    decided = rng.integers(0, 2, n).astype(float)        # unrelated to the title
    title = must == 1.0
    assert title_odds_run.leverage(must, title)["leverage"] == pytest.approx(1.0)
    assert abs(title_odds_run.leverage(decided, title)["leverage"]) < 0.06
    # a T is neither a win nor a loss in the leverage (P(title | wins) - P(title | loses))...
    tied = must.copy()
    tied[:100] = 0.5
    lv = title_odds_run.leverage(tied, title)
    assert lv["n_tie"] == 100 and lv["n_win"] + lv["n_loss"] == n - 100
    # ... and half a win in the price: a draw turned from a loss into a tie is worth L / 2
    mine, theirs = np.array([10.0, 10.0]), np.array([10.0, 11.0])
    assert list(av._win_draws(mine, theirs)) == [0.5, 0.0]
    assert ag._win_draws is av._win_draws                  # one per-draw win indicator


def test_the_title_draws_average_to_the_title_change():
    fx = GF.durant_fixture()
    inp = GF.durant_inputs(fx)
    p = av.price(inp, "Nick", [av.Move("Nick", "add_drop", "Late Star", drop="Old Star")], ST)[0]
    h, l = p.rs_draws
    assert len(h) == ST.price_sims and len(l) == ST.long_sims
    assert float(np.mean(h) + np.mean(l)) == pytest.approx(p.dT_rs / inp.drop_config.rs_weight, abs=1e-9)


# =============================================================================
# 2. the screen: the Durant shape, and a stash through the plan
# =============================================================================

@pytest.mark.slow
def test_the_durant_shape_reaches_the_title_screens_finalists_and_not_balanceds():
    fx = GF.durant_fixture()
    inp = GF.durant_inputs(fx)
    move = ("Late Star", "Old Star")
    old = av.finalists(av.candidate_moves(inp, "Nick", ST), ST)      # AR1's Rest of season: Balanced's screen
    new = ag.title_finalists(inp, "Nick", ST, TITLE)
    assert move not in _ids(old)
    assert move in _ids(new)
    assert (new[0].add, new[0].drop) == move                          # the title screen ranks it first
    # and the price agrees: it is Rest of season's top move
    ranked, _bar = ag.rank_goal(inp, "Nick", _ros(fx), ST, *GF.opponents(), title=TITLE)
    assert (ranked[0].priced.move.add, ranked[0].priced.move.drop) == move
    assert ranked[0].priced.dwp[0] < 0 < ranked[0].target             # it costs week 1 and raises title odds


def test_a_free_agent_out_at_the_window_is_valued_through_the_plan():
    # AR3: with an IL slot open the screen makes "+Hurt Star to IL" instead (tests/test_ar3_stash.py);
    # the drop-paired stash, valued through the plan, is the no-open-slot case
    fx = GF.durant_fixture(stash=True, il_full=True)
    inp = GF.durant_inputs(fx)
    pv = av.title_point_values(inp, "Nick")
    moves = av.candidate_moves(inp, "Nick", ST, per_point=pv, drops_n=10, adds_n=25, stash_n=3)
    hurt = [m for m in moves if m.add == "Hurt Star"]
    assert hurt and len({m.drop for m in hurt}) == 10                # with every kept drop
    # the cheapest drop's value IS the plan's: in IL with a stand-in in his active spot
    d0 = min(hurt, key=lambda m: -m.screen_points).drop
    ctx = av._mv_ctx(inp, sorted(pv), ST.screen_sims, ST.seed)
    best = max(hurt, key=lambda m: m.screen_points)
    assert best.screen_points == pytest.approx(av._plan_title_value(inp, "Nick", av.Move(
        "Nick", "add_drop", "Hurt Star", drop=best.drop), ctx, pv))
    w1, w2 = inp.horizon
    P = av._plan(inp, av.known_for(av.Move("Nick", "add_drop", "Hurt Star", drop=d0), w1, None, w2,
                                   step=av.activation_step(inp, "Nick")))
    assert "Hurt Star" in P[1]["Nick"]["il"] and any(n in av.PlanSpec.standins(P) for n in P[1]["Nick"]["active"])
    # stash_n=0: no plan builds; out-at-window adds are valued on a static roster as before
    static = av.candidate_moves(inp, "Nick", ST, per_point=pv, drops_n=10, adds_n=25, stash_n=0)
    assert all(m.screen_points != best.screen_points for m in static if m.add == "Hurt Star")
    assert "Hurt Star" in {m.add for m in ag.title_finalists(inp, "Nick", ST, TITLE)}


def test_the_title_screen_config_is_required():
    with pytest.raises(ag.GoalError, match="title_screen is missing"):
        ag.TitleScreen.from_config({"advice": {}})
    good = {k: 1 for k in ag.TitleScreen.KEYS}
    assert ag.TitleScreen.from_config({"advice": {"title_screen": good}}).finalists == 1
    for k in ag.TitleScreen.KEYS:
        with pytest.raises(ag.GoalError, match=k):
            ag.TitleScreen.from_config({"advice": {"title_screen": {**good, k: 0}}})
    real = ag.TitleScreen.from_config()
    assert real.finalists >= 12 and real.reprice_sims > ST.price_sims and real.reprice_long_sims > ST.long_sims


# =============================================================================
# 3. the union
# =============================================================================

@pytest.mark.slow
def test_a_move_another_goal_lists_is_priced_by_rest_of_season_and_the_near_goals(monkeypatch):
    fx = GF.durant_fixture()
    inp = GF.durant_inputs(fx, nick_adds=2)
    adv = av.advise_all(inp, ST, av.RECOMMENDED, max_steps=1)
    goals = {g.key: g for g in ag.goals_for(1, fx.week_dates(), GF.CFG)}
    opp = {m: dict(GF.OPP[m]) for m in GF.OPP}
    seen = {}
    real = ag.plan_goal

    def spy(inputs, m, goal, *a, **k):
        gp = real(inputs, m, goal, *a, **k)
        if m == "Nick":
            seen.setdefault(goal.key, []).append((gp, tuple(k.get("extra") or ())))
        return gp
    monkeypatch.setattr(ag, "plan_goal", spy)
    md = lambda p: {"add": p.move.add, "drop": p.move.drop, "kind": p.move.kind}
    out = ag.price_all(inp, adv, [goals["next"], goals["next3"], goals["ros"]], ST, opp, {}, ag.NoiseRules.from_config(GF.CFG),
                       md, max_steps=1, grid=(), options_n=3, title=TITLE)
    ros_plan, ros_extra = seen["ros"][-1]
    listed = {ag.move_id(x.priced.move) for k in ("next", "next3") for x in seen[k][0][0].options}
    listed |= {ag.move_id(m) for m in ag.balanced_moves(adv["Nick"], inp, "Nick", 3)}
    assert listed and listed <= ros_plan.priced_ids                    # every listed move priced by ros
    assert {ag.move_id(m) for m in ros_extra} == listed
    # the near goals again with ros's options: priced there too
    ros_opts = {ag.move_id(x.priced.move) for x in ros_plan.options}
    for k in ("next", "next3"):
        last = seen[k][-1][0]
        assert ros_opts <= last.priced_ids
        if len(seen[k]) > 1:
            assert out["Nick"][k]["union_pass"] is True
    assert out["Nick"]["ros"]["screen"]["union"] >= 0 and out["Nick"]["ros"]["options"]


def test_the_union_refuses_a_move_of_other_inputs():
    fx = GF.durant_fixture()
    inp = GF.durant_inputs(fx)
    with pytest.raises(ag.GoalError, match="not a move of these inputs"):
        ag._with_extra(inp, "Nick", [], [av.Move("Nick", "add_drop", "Filler 1", drop="Filler 2")])


# =============================================================================
# 4. noise: the re-priced top and the mark
# =============================================================================

@pytest.mark.slow
def test_rest_of_season_reprices_its_top_at_more_simulations():
    fx = GF.durant_fixture()
    inp = GF.durant_inputs(fx)
    t3 = ag.TitleScreen(**{**TITLE.__dict__, "reprice_top": 3})
    ranked, _bar = ag.rank_goal(inp, "Nick", _ros(fx), ST, *GF.opponents(), title=t3)
    top, rest = ranked[:3], ranked[3:]
    assert all(g.first is not None and len(g.priced.rs_draws[0]) == t3.reprice_sims
               and len(g.priced.rs_draws[1]) == t3.reprice_long_sims for g in top)
    assert [g.target for g in top] == sorted((g.target for g in top), reverse=True) or any(
        abs(g.target) < av.FLAT_WIN for g in top)
    assert all(g.first is None and len(g.priced.rs_draws[0]) == ST.price_sims for g in rest)
    # a plan's later step is not re-priced (the options are the first step's)
    r2, _b = ag.rank_goal(inp, "Nick", _ros(fx), ST, *GF.opponents(), title=t3, reprice=False)
    assert all(g.first is None for g in r2)


def _gp(t, h, l):
    return NS(target=t, priced=NS(rs_draws=(np.asarray(h, float), np.asarray(l, float))))


def test_within_the_noise_of_number_1():
    rng = np.random.default_rng(3)
    goal = ag.Goal("ros", "Rest of season", "", (), ag.NIGHTLY, "rs_title")
    h, l = rng.normal(0.03, 0.05, 1000), rng.normal(0.0, 0.02, 200)
    a = _gp(0.030, h, l)
    close = _gp(0.029, h + rng.normal(0, 0.02, 1000), l)     # 0.1 point behind, paired draws
    far = _gp(0.010, h - 0.02, l)
    se = ag.pair_se(a, close, goal)
    assert se is not None and 0 < se < 0.001
    assert ag.near_top([a, close, far], goal, 2.0) == [False, True, False]
    # a wins goal: each goal week's per-draw win difference
    gw = ag.Goal("next", "Wk 1", "", (1,), ag.NEAR, "wins")
    w = (rng.random(1000) < 0.5).astype(float)
    x = NS(target=0.10, weeks={1: ag.WeekDraws(1, w, 0.0)})
    y = NS(target=0.099, weeks={1: ag.WeekDraws(1, np.where(rng.random(1000) < 0.02, 1 - w, w), 0.0)})
    assert ag.near_top([x, y], gw, 2.0) == [False, True]


@pytest.mark.slow
def test_an_entrys_options_carry_the_mark():
    fx = GF.durant_fixture()
    inp = GF.durant_inputs(fx, nick_adds=2)
    bal = av.plan_for(inp, "Nick", ST, av.RECOMMENDED, max_steps=1)
    opp, ties = GF.opponents()
    gp = ag.plan_goal(inp, "Nick", _ros(fx), ST, opp, ties, max_steps=1, balanced=bal, options_n=3, title=TITLE)
    md = lambda p: {"add": p.move.add, "drop": p.move.drop}
    e = ag.entry(_ros(fx), gp, {"vs_balanced": "same"}, md, z=2.0)
    assert e["options"] and e["options"][0]["near_top"] is False
    assert all(isinstance(o["near_top"], bool) for o in e["options"])
    marks = ag.near_top(gp.options, _ros(fx), 2.0)
    assert [o["near_top"] for o in e["options"]] == marks
    assert e["screen"]["priced"] >= len(e["options"])


# =============================================================================
# 5. the recall script
# =============================================================================

@pytest.mark.slow
@pytest.mark.usefixtures("league_starts")
def test_the_recall_script_on_the_fixture(tmp_path):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        "ar2_screen_recall", Path(__file__).resolve().parent.parent / "scripts" / "ar2_screen_recall.py")
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    fx = GF.durant_fixture()
    inp = GF.durant_inputs(fx)
    prog = R.run_manager(inp, "Nick", ST, TITLE, 7, tmp_path, math.inf, lambda s: None)
    assert len(prog["priced"]) == len(prog["moves"])
    rep = R.report(prog, 2.0)
    assert rep["new"]["contains_true_top3"] == 3 and rep["new"]["pass_within_noise"]
    assert rep["old"]["contains_true_top3"] == 0
    assert set(rep) >= {"moves_priced", "true_top3_pct", "old", "new"}
    # counts and ranks only: no player name in the report
    assert "Star" not in str(rep) and "Filler" not in str(rep)


@pytest.mark.slow
@pytest.mark.real
def test_the_recall_script_on_real_state(tmp_path):
    """Nick's list (real): today's files, one manager, a small set."""
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    if not (root / "output" / "advice_latest.json").is_file():
        pytest.skip("no league state")
    sys_path = str(root / "scripts")
    import sys
    sys.path.insert(0, sys_path)
    import hash_state
    before = hash_state.record()
    spec = importlib.util.spec_from_file_location("ar2_screen_recall", root / "scripts" / "ar2_screen_recall.py")
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    assert R.main(["--managers", "Nick", "--adds", "3", "--out", str(tmp_path)]) == 0
    import json
    rep = json.loads((tmp_path / "recall_report.json").read_text(encoding="utf-8"))
    assert rep["managers"]["Nick"]["moves_priced"] > 0
    assert hash_state.record() == before


# =============================================================================
# 6. K15: an open move's repeated day notes, merged
# =============================================================================

def _day(d, s=9, n=11, ins=("Duren",)):
    return {"d": d, "delta": 1, "lost": 1, "seats": ["C"], "seats_after": [], "plays": ["Towns"],
            "ins": list(ins), "n": n, "s": s}


def test_repeated_day_notes_merge_into_one_line():
    from modules.hub_v2 import grid as gd
    pos = lambda n: ["C"] if n in ("Towns", "Duren") else ["G"]
    a, b, c = date(2026, 12, 14), date(2026, 12, 16), date(2026, 12, 27)
    one = gd.merged_notes([_day(a)], pos)
    assert one == [gd.explain(_day(a), pos)]
    two = gd.merged_notes([_day(a), _day(c)], pos)
    assert two == ["Mon Dec 14 and Sun Dec 27: 11 play, but only Towns can fill a C seat, so 9 start. Duren fills it: 10."]
    three = gd.merged_notes([_day(a), _day(b, s=8, n=10), _day(c)], pos)
    assert len(three) == 2 and three[0].startswith("Mon Dec 14 and Sun Dec 27: ") and three[1].startswith("Wed Dec 16: ")
    assert gd.merged_notes([{**_day(a), "lost": 0}], pos) == []


# =============================================================================
# 7. the hub: the mark on a row, and nothing else new
# =============================================================================

@pytest.mark.slow
def test_the_hub_row_carries_the_mark_and_nothing_else_changes():
    import test_ar1_advice_redesign as A
    from modules.hub_v2 import advice_page as ap

    def mark(adv):
        ros = adv["goals"]["managers"]["Marcus"]["ros"]
        ros["options"][1]["near_top"] = True
    plain = A._view()["teams"]["Marcus"]["panes"]["ros"]
    marked = A._view(mark)["teams"]["Marcus"]["panes"]["ros"]
    assert marked["rows"][1]["label"] == plain["rows"][1]["label"] + ap.DOT + ap.NEAR_TOP
    assert ap.NEAR_TOP not in marked["rows"][0]["label"]
    assert marked["sub"] == plain["sub"] == "Ranked by League Championship odds"
    strip = lambda p: {**p, "rows": [{**r, "label": r["label"].replace(ap.DOT + ap.NEAR_TOP, "")} for r in p["rows"]]}
    assert strip(marked) == strip(plain)

    def noise_wins(adv):                                     # within the noise of standing pat says that instead
        o = adv["goals"]["managers"]["Marcus"]["ros"]["options"][1]
        o["near_top"], o["noise"] = True, True
    assert ap.NEAR_TOP not in A._view(noise_wins)["teams"]["Marcus"]["panes"]["ros"]["rows"][1]["label"]
