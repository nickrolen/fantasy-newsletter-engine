"""G2b (claude/HANDOFF_G2B_TRADE_DROP_AND_FILL_2026-12-09.md): the engine picks a trade's forced drop and the
short side's fill, each on that team's roster AFTER the trade, by its own Balanced value (advice's pricing).
Nick, 12-08: "keyonte may be the best guy to drop for LeBron, but he might not be the best guy to drop for
Sabonis... Lebron and Sabonis have different positions, and schedules." Synthetic league only (made-up names).

The league (advice_v2_scenarios.Fixture; three weeks, a Monday move in week 1, horizon 1-2):
  Nick: nine core players who play Monday and Friday (one seat open each day), Core 9 (Tuesday), Mon Guy
        (Mon + Wed, 30), Fri Guy (Fri + Sat, 32), three bench players (Tue, Thu, Sun, 33). Core 0-3 are his
        top keep chances (protected).
  Benton: Fri Star (Fri + Sat, 45), Mon Star (Mon + Wed, 45), thirteen fillers who play Mon-Wed.
  Free agents: Good FA (Thu-Sun, 26), Ok FA (Thu + Sun, 26), Wire 0-4 (Sunday, 12: replacement level).
A pick swap with a star riding along puts Nick one over and leaves Benton one short: Nick's drop and
Benton's fill are chosen in one pass. Receiving Fri Star crowds Friday, so Fri Guy is the drop; receiving
Mon Star crowds Monday, so Mon Guy is.
"""

from dataclasses import replace
from datetime import date

import numpy as np
import pytest

import advice_goals_fixture as GF
import advice_v2_scenarios as S
from modules import advice_goals as ag, advice_v2 as av, gm_trade as gt, gm_trade_choice as gc, injured_drop
from modules import roster_plan as rp

ST = av.Settings()
RULES = ag.NoiseRules.from_config(GF.CFG)
OPP = {"Nick": {1: "Hayden", 2: "Garrett", 3: "Garrett"}, "Benton": {1: "Garrett", 2: "Hayden", 3: "Hayden"},
       "Hayden": {1: "Nick", 2: "Benton", 3: "Benton"}, "Garrett": {1: "Benton", 2: "Nick", 3: "Nick"}}
W = (1, 2, 3)


def _fixture(dud_keeper=False, hurt=False):
    """dud_keeper: Core 0 (his top keep chance) has no game in weeks 1-3 -- the cheapest drop on value, but
    protected. hurt: Nick has Hurt Guy in an IL slot (out all three weeks)."""
    fx = S.Fixture(weeks=W)
    for i in range(9):
        days = [] if (dud_keeper and i == 0) else [(w, d) for w in W for d in (0, 4)]
        fx.player(f"Core {i}", days, 40.0, manager="Nick", keep=0.9 - 0.01 * i)
    fx.player("Core 9", [(w, 1) for w in W], 40.0, manager="Nick", keep=0.8)
    fx.player("Mon Guy", [(w, d) for w in W for d in (0, 2)], 30.0, manager="Nick", keep=0.1)
    fx.player("Fri Guy", [(w, d) for w in W for d in (4, 5)], 32.0, manager="Nick", keep=0.1)
    for i in range(3):
        fx.player(f"Bench {i}", [(w, d) for w in W for d in (1, 3, 6)], 33.0, manager="Nick", keep=0.3)
    if hurt:
        fx.player("Hurt Guy", [(w, d) for w in W for d in (0, 3)], 5.0, manager="Nick", il=True, keep=0.05,
                  status="O", out_weeks=[1, 2, 3])
    fx.player("Fri Star", [(w, d) for w in W for d in (4, 5)], 45.0, manager="Benton", keep=0.4)
    fx.player("Mon Star", [(w, d) for w in W for d in (0, 2)], 45.0, manager="Benton", keep=0.4)
    for i in range(13):
        fx.player(f"Benton {i}", [(w, d) for w in W for d in (0, 1, 2)], 30.0, manager="Benton", keep=0.2)
    every = [(w, d) for w in W for d in range(7)]
    for m in ("Hayden", "Garrett"):
        fx.filler(m, 15, 17.0, every)
    fx.player("Good FA", [(w, d) for w in W for d in (3, 4, 5, 6)], 26.0, fa=True)
    fx.player("Ok FA", [(w, d) for w in W for d in (3, 6)], 26.0, fa=True)
    for i in range(5):
        fx.player(f"Wire {i}", [(w, 6) for w in W], 12.0, fa=True)
    return fx


def _inputs(fx, used=None):
    inp = fx.inputs(horizon=(1, 2), opponents=OPP, balance=False,
                    adds={"Nick": 3, "Hayden": 0, "Benton": 3, "Garrett": 0})
    if used is not None:                       # adds already counted at the open window (roster_plan's budget)
        inp = replace(inp, plan=av.PlanSpec({**inp.plan.args, "start_adds_used": dict(used)}))
    return inp


def _trade(gets=("Fri Star",), **kw):
    t = gt.Trade("Nick", "Benton", tuple(gets), (), (gt.Pick(2027, 1, "Benton"),), (gt.Pick(2027, 1, "Nick"),), {},
                 1, date(2026, 11, 2), "x", need_drops={"Nick": len(gets)}, fill_spots={"Benton": len(gets)})
    return replace(t, **kw)


@pytest.fixture(scope="module")
def both():
    """The Fri Star trade's choices (Nick's drop and Benton's fill, one pass) and its inputs."""
    inp = _inputs(_fixture())
    return inp, gc.choose(inp, _trade(), rules=RULES)


# =============================================================================
# 1. the drop
# =============================================================================

def test_the_drop_is_chosen_on_the_roster_after_the_trade(both):
    """Nick's LeBron-vs-Sabonis point: the best drop depends on whom he gets."""
    _inp, ch = both
    assert ch["Nick"]["drops"]["players"] == ["Fri Guy"]                  # Fri Star crowds Friday
    other = gc.choose(_inputs(_fixture()), _trade(("Mon Star",)), rules=RULES)
    assert other["Nick"]["drops"]["players"] == ["Mon Guy"]               # Mon Star crowds Monday
    # and every candidate is priced on that roster: the incoming star is among them, the outgoing never is
    ranked = [tuple(r["players"]) for r in ch["Nick"]["drops"]["ranked"]]
    assert ("Fri Star",) in ranked and ("Mon Star",) not in ranked


def test_never_a_protected_keeper_or_an_il_player():
    inp = _inputs(_fixture(dud_keeper=True, hurt=True))
    ai = gc.after_inputs(inp, _trade())
    prot = av.protected_for(ai, "Nick", ST)
    assert {"Core 0", "Core 1", "Core 2", "Core 3"} <= set(prot)
    rec = gc.choose_drops(ai, "Nick", 1, ST, RULES)
    names = {n for r in rec["ranked"] for n in r["players"]}
    assert not names & set(prot) and "Hurt Guy" not in names
    assert rec["players"] != ["Core 0"] and rec["protected"] == sorted(prot)
    # Core 0 has no game: dropping him would cost nothing, and still he is never a candidate
    loose = gc.price_set(ai, "Nick", "drop", ["Core 0"], ST, {})
    assert loose["key"] >= max(r["key"] for r in rec["_rows"])


@pytest.mark.usefixtures("league_starts")
def test_two_drops_are_one_set_priced_as_one():
    inp = _inputs(_fixture())
    t = _trade(("Fri Star", "Mon Star"))
    ai = gc.after_inputs(inp, t)
    rec = gc.choose_drops(ai, "Nick", 2, ST, RULES)
    assert len(rec["players"]) == 2 and all(len(r["players"]) == 2 for r in rec["ranked"])
    # the screen's best 8 hold the best of EVERY legal pair, each priced in full as one (recall)
    from itertools import combinations
    cands = sorted(n for n in ai.managers["Nick"].active if n not in av.protected_for(ai, "Nick", ST))
    every = [gc.price_set(ai, "Nick", "drop", list(s), ST, {}) for s in combinations(cands, 2)]
    top = max(every, key=lambda r: r["key"])
    assert top["players"] == rec["players"] and top["value"] == pytest.approx(rec["value"], abs=1e-12)
    # two Monday-Friday players crowd both days: dropping a core player and Core 9 beats dropping the two
    # crowded bench players (each core drop frees a Monday AND a Friday seat for them)
    assert sorted(rec["players"]) == ["Core 5", "Core 9"]
    one = gc.price_set(ai, "Nick", "drop", rec["players"], ST, {})          # the set as one, priced again
    assert one["value"] == pytest.approx(rec["value"], abs=1e-12)
    from math import comb
    assert rec["screened"] == comb(rec["candidates"], 2) and len(rec["ranked"]) == gc.LIMITS.drops_priced


def test_a_named_drop_is_honoured_a_protected_keeper_noted():
    inp = _inputs(_fixture())
    t = _trade(drops={"Nick": ("Core 0",)}, need_drops={}, fill_spots={})
    ch = gc.choose(inp, t, rules=RULES)
    assert ch["Nick"] == {"named_drops": ["Core 0"], "protected_named": ["Core 0"]}
    res = {"a": "Nick", "b": "Benton", "drops": {"Nick": ["Core 0"]}, "adds": {}, "chosen": gc.public(ch)}
    assert gt.move_lines(res) == ["Nick drops Core 0 (a protected keeper)"]


def test_the_cards_lines(both):
    _inp, ch = both
    pub = gc.public(ch)
    res = {"a": "Nick", "b": "Benton", "drops": {"Nick": ["Fri Guy"]}, "adds": {"Benton": ["Good FA"]}, "chosen": pub}
    lines = gt.move_lines(res)
    assert lines[0] == "Nick drops Fri Guy: the drop that costs him least (Balanced)"
    assert "Benton adds Good FA: his best free agent (Balanced)" in lines
    # a runner-up within the noise gets its one short line; one outside it gets none
    pub2 = {"Nick": {"drops": {**pub["Nick"]["drops"], "runner_up": {"players": ["Core 9"], "gap": 0.004, "within": True}}}}
    res2 = {"a": "Nick", "b": "Benton", "drops": {"Nick": ["Fri Guy"]}, "adds": {}, "chosen": pub2}
    assert gt.move_lines(res2) == ["Nick drops Fri Guy: the drop that costs him least (Balanced)",
                                   "≈ Core 9: 0.4% behind, within the noise"]
    assert pub["Nick"]["drops"]["runner_up"]["within"] is False and not any(x.startswith("≈") for x in lines)


# =============================================================================
# 2. the fill
# =============================================================================

def test_the_fill_is_the_best_free_agent_on_the_roster_after_the_trade(both):
    _inp, ch = both
    b = ch["Benton"]
    assert b["adds"]["players"] == ["Good FA"] and b["adds_left"] == 3 and "waits" not in b
    assert b["adds"]["runner_up"]["players"] == ["Ok FA"] and b["adds"]["runner_up"]["within"] is False


def test_no_add_left_the_spot_waits_for_the_next_window():
    inp = _inputs(_fixture(), used={"Benton": 3})
    ch = gc.choose(inp, _trade(), rules=RULES)
    b = ch["Benton"]
    assert "adds" not in b and b["adds_left"] == 0
    assert b["waits"] == {"spots": 1, "until": "2026-11-09", "week": 1}
    res = {"a": "Nick", "b": "Benton", "drops": {"Nick": ch["Nick"]["drops"]["players"]}, "adds": {},
           "chosen": gc.public(ch)}
    assert gt.move_lines(res)[-1] == "Benton's open spot waits for Mon 11-09 (no week-1 add left)"
    # the plan's own rule agrees: with no add left, the stand-in waits a window (roster_plan.window_adds)
    ai = gc.after_inputs(inp, _trade())
    P0 = av._plan(ai)
    assert P0[1]["Benton"]["waiting"] == 1 and not P0[1]["Benton"]["added"]
    assert any(n.startswith(gc.OPEN_SPOT) for n in P0[2]["Benton"]["added"])
    assert rp.window_adds(ai.plan.args["rules"], 1, 1, {"Benton": 3}, "Benton") == 0
    assert rp.window_adds(ai.plan.args["rules"], 2, 1, {"Benton": 3}, "Benton") == 3


def test_a_named_add_is_honoured_and_checked_against_the_adds_left():
    inp = _inputs(_fixture())
    t = _trade(adds={"Benton": ("Ok FA",)}, fill_spots={})
    ch = gc.choose(inp, t, rules=RULES)
    assert ch["Benton"] == {"named_adds": ["Ok FA"], "adds_left": 3}
    res = {"a": "Nick", "b": "Benton", "drops": {"Nick": ch["Nick"]["drops"]["players"]}, "adds": {"Benton": ["Ok FA"]},
           "chosen": gc.public(ch)}
    assert "Benton adds Ok FA" in gt.move_lines(res)
    ai = gc.after_inputs(inp, t)
    assert "Ok FA" in ai.managers["Benton"].active and "Ok FA" not in ai.pool
    with pytest.raises(gt.TradeRefused, match=r"Benton names 1 add at the Mon 11-02 window but has 0 week-1 adds left "
                                              r"for it: 3 adds per team per fantasy week \(rule 6\)\."):
        gc.choose(_inputs(_fixture(), used={"Benton": 3}), t, rules=RULES)


def test_the_fill_replaces_the_stand_in_in_the_trade_pass_only(monkeypatch):
    """The fill is a known add at the window: the plan with it has him by name and no open-spot stand-in;
    the plan without it (P0) has the stand-in. And the season passes: the baseline's known moves are the
    ledger's alone (G2's, bit for bit); only the trade pass carries the trade and the fill."""
    inp = _inputs(_fixture())
    t = gt.with_choices(_trade(), gc.choose(inp, _trade(), rules=RULES))
    ai = gc.after_inputs(inp, _trade())
    P0, Pf = av._plan(ai), av._plan(ai, {1: {"Benton": {**gc._empty(), "add": ["Good FA"]}}})
    assert any(n.startswith(gc.OPEN_SPOT) for n in P0[1]["Benton"]["added"])
    assert "Good FA" in Pf[1]["Benton"]["active"] and not Pf[1]["Benton"]["added"]
    seen = []
    import modules.season_sim as ss
    monkeypatch.setattr(ss, "run_season", lambda data, **k: seen.append(data.known_moves) or object())
    data = type("D", (), {})()
    base = {1: {"Hayden": {"il_place": [], "drop": ["Hayden 1"], "add": ["Wire 0"], "il_activate": []}}}
    gt.run_passes(data, t, seed=1, sims=10, statuses=None, tag_anchors=None, known_base=base, team_projections={})
    assert seen[0] == av.merge_known(base)
    assert seen[1] == av.merge_known(base, t.known())
    assert seen[1][1]["Benton"]["add"] == ["Good FA"] and seen[1][1]["Nick"]["drop"] == ["Fri Guy"]
    assert "Benton" not in seen[0][1] and not hasattr(data, "known_moves")


# =============================================================================
# 3. both sides, the recount, the guard
# =============================================================================

def test_both_sides_are_chosen_each_on_its_own_roster(both):
    inp, ch = both
    alone = gc.choose(inp, _trade(fill_spots={}), rules=RULES)
    assert alone["Nick"]["drops"]["players"] == ch["Nick"]["drops"]["players"]
    assert alone["Nick"]["drops"]["value"] == pytest.approx(ch["Nick"]["drops"]["value"], abs=1e-12)
    only = gc.choose(inp, _trade(need_drops={}, drops={"Nick": ("Fri Guy",)}), rules=RULES)
    assert only["Benton"]["adds"]["players"] == ch["Benton"]["adds"]["players"]


def _recount(ai, m, P):
    """RECOMMENDED's score of plan P against P0, from the primitives (_scores' draws, _win, the later weeks'
    points and point values) -- not through _measure."""
    b = av._price_base(ai, m, ST)
    dwp, dpts = [0.0, 0.0], 0.0
    for k, w in enumerate(ai.horizon):
        players, il = av.plan_roster(P, m, w)
        sc = av._scores(ai, m, players, il, w, ST)[0]
        dpts += float(np.mean(sc - b["base_sc"][k][0]))
        if b["opp_sc"][k] is not None:
            dwp[k] = av._win(sc, b["opp_sc"][k], b["ties"][k]) - b["wp_base"][k]
    later = 0.0
    if b["later"]:
        ctx = av._later_ctx(ai, b["later"], ST.long_sims, ST.seed, [b["P0"], P])
        for w in b["later"]:
            a_, z_ = P[w][m]["active"], b["P0"][w][m]["active"]
            d = 0.0 if sorted(a_) == sorted(z_) else av._week_points(ctx, a_, w) - av._week_points(ctx, z_, w)
            later += sum(injured_drop.point_value_parts(b["ts"].weeks[w], ai.drop_config)) * d
    flat = abs(dwp[0]) + abs(dwp[1]) < av.FLAT_WIN
    win = 0.0 if flat else av.RECOMMENDED.w1 * dwp[0] + av.RECOMMENDED.w2 * dwp[1]
    pen = av.RECOMMENDED.lam * min(0.0, later) / b["lbar"] if b["lbar"] else 0.0
    return win + pen


def test_an_independent_recount_of_the_choices(both):
    inp, ch = both
    ai = gc.after_inputs(inp, _trade())
    for r in ch["Nick"]["drops"]["_rows"]:                    # every drop priced, the chosen one included
        assert _recount(ai, "Nick", r["plan"]) == pytest.approx(r["value"], abs=1e-9), r["players"]
    # the fill, by Advice's own single-move pricing of "+Good FA" into Benton's open spot (advice_v2.price)
    pp = av.price(ai, "Benton", [av.Move("Benton", "add_open", "Good FA")], ST)[0]
    assert av.rank_key(av.RECOMMENDED, pp)[0] == pytest.approx(ch["Benton"]["adds"]["value"], abs=1e-9)


def test_price_refuses_a_trade_whose_forced_drop_is_not_chosen():
    with pytest.raises(gt.TradeRefused, match=r"aren't chosen \(Nick: 1\)"):
        gt.price(None, _trade(), seed=1, sims=1, statuses=None, tag_anchors=None, known_base={}, now=None, keep={},
                 lines=[], picks_in_round=lambda y, r: 4, next_draft=2027)


def test_one_definition_each():
    """Advice's own functions; nothing priced or budgeted a second way (a source check, read as text)."""
    import inspect
    src = inspect.getsource(gc)
    for needle in ("av._measure(", "av._price_base(", "av._plan(", "av.screen_total(", "av.protected_for(",
                   "av.rank_key(av.RECOMMENDED", "rp.window_adds(", "rules.bar(", "av._win_draws(", "av.merge_known("):
        assert needle in src, needle
    for banned in ("simulate_week_matrix(", "roster_totals(", "add_budget\"] -", "keep_rank("):
        assert banned not in src, banned
    rsrc = inspect.getsource(rp.build)
    assert "window_adds(rules, week, start_week, start_adds_used, m)" in rsrc


# =============================================================================
# 4. real state (slow, read-only)
# =============================================================================

@pytest.mark.slow
@pytest.mark.real
def test_real_state_a_two_for_one_is_chosen_and_priced_read_only():
    """Nick gets two of Benton's players for one: Nick's drop and Benton's fill are the engine's. Answered, the
    card's move lines say so, and no state file changes."""
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "scripts"))
    import hash_state
    from modules import gm_context, gm_issue as gi
    if not (root / "output" / "advice_latest.json").is_file():
        pytest.skip("no league state")
    before = hash_state.record()
    ctx = gm_context.load(root)
    ww, wday = gt.window_of(ctx)
    tw = gt.trade_world(ctx, ww, wday)
    keep = {m: dict(st.keep) for m, st in ctx.inputs.managers.items()}
    low = lambda m: sorted([p for p in tw.rosters[m][0] if keep[m].get(p) is not None], key=lambda p: (keep[m][p], p))
    if len(tw.rosters["Nick"][0]) != 15 or len(tw.rosters["Benton"][0]) != 15:
        pytest.skip("a full 15 on both sides is this test's case")
    text = f"Nick trade Benton: gives {low('Nick')[0]}; gets {low('Benton')[0]}, {low('Benton')[1]}"
    r = gi.price_trade_job(root, "Nick", text, ctx=ctx, sims=2000)
    assert r["verdict"] == "answered", r["summary"]
    lines = r["result"]["card"]["drops"]
    assert any(x.startswith("Nick drops ") and x.endswith("the drop that costs him least (Balanced)") for x in lines)
    assert any(x.startswith("Benton adds ") and x.endswith("his best free agent (Balanced)")
               or x.startswith("Benton's open spot waits") for x in lines)
    assert r["result"]["seconds"]["choices"] > 0
    assert hash_state.record() == before
