"""
tests/test_ab1_advice_batch.py -- AB1, the advice batch
(claude/HANDOFF_AB1_ADVICE_BATCH_2026-12-07.md): H55's hold that blocks
nothing and C's pending-claim fix (s.1), early activation as its own priced
step (s.2), the goal card's reason sentence (s.3).

THE RECOUNTS (s.6, Nick 12-04: "ALL THE NUMBERS ARE ACCURATE"): every new
number is recomputed here from the week engine's own per-draw scores
(simulator_betting.simulate_week_matrix, KeyedDraws) on rosters BUILT BY HAND
in the test -- the plan's moves applied by the test, never read off the plan
the page prices -- and the win chance counted here (numpy), never through
advice_v2's _scores, _win or _measure.
"""

from __future__ import annotations

import re
from dataclasses import replace

import numpy as np
import pytest

import advice_v2_scenarios as S
from modules import advice_live as al
from modules import advice_v2 as av
from modules import roster_plan
from modules import simulator_betting as sb
from modules.projections import DEFAULT_WEEKLY_STD_DEV, TeamProjections
from test_advice_activation import negative_fixture
from test_advice_v2 import FAST, _every_week
from test_il_returns import returner_fixture

FILLERS = [f"Filler {i}" for i in range(14)]


# =============================================================================
# the recount: the week engine's draws on hand-built rosters
# =============================================================================

def _draws(inp, manager, active, il, week, settings=FAST):
    """(score draws, games draws) for `active` (+ `il` masked) in `week`:
    simulate_week_matrix itself, the price's seed and sims."""
    players = sorted(set(active) | set(il))
    tp = {manager: TeamProjections(manager, {n: inp.projection(n) for n in players},
                                   weekly_std_dev=float(inp.weekly_sd.get(manager, DEFAULT_WEEKLY_STD_DEV)))}
    res = sb.simulate_week_matrix(inp.world, tp, inp.world.week(week), inp.statuses,
                                  sb.KeyedDraws(settings.seed, settings.price_sims),
                                  tag_anchor=inp.anchor, managers=[manager], il_mask={manager: set(il)})[manager]
    return np.asarray(res["score"], float), np.asarray(res["games"], float)


def _p_win(mine, theirs, tie=0.5):
    return float(np.mean((mine > theirs) + tie * (mine == theirs)))


def recount(inp, manager, with_rosters, base_rosters, fx):
    """{dwp, dpts, dstarts} per horizon week: with_rosters / base_rosters are
    {week: (active, il)} built by hand; the opponent's roster is the
    fixture's own (no opponent moves)."""
    out = {"dwp": [], "dpts": [], "dstarts": []}
    for w in inp.horizon:
        a_sc, a_g = _draws(inp, manager, *with_rosters[w], w)
        b_sc, b_g = _draws(inp, manager, *base_rosters[w], w)
        opp = inp.managers[manager].opponents[w]
        o_sc, _ = _draws(inp, opp, fx.rosters[opp]["active"], fx.rosters[opp]["il"], w)
        out["dwp"].append(_p_win(a_sc, o_sc) - _p_win(b_sc, o_sc))
        out["dpts"].append(float(np.mean(a_sc - b_sc)))
        out["dstarts"].append(float(np.mean(a_g - b_g)))
    return out


def _close(priced, rc, tol=1e-9):
    for k in ("dwp", "dpts", "dstarts"):
        assert list(getattr(priced, k)) == pytest.approx(rc[k], abs=tol), k


def _with_rules(inp, tags=("O", "OFS", "Q", "D")):
    """The plan's rules with today's IL-eligible tags (the config's since 11-16;
    the scenarios' fixture rules predate it)."""
    r = dict(inp.plan.args["rules"])
    r["il_eligible_tags"] = set(tags)
    return replace(inp, plan=av.PlanSpec({**inp.plan.args, "rules": r}))


def _with_known(inp, known):
    return replace(inp, plan=av.PlanSpec({**inp.plan.args, "known": known}))


CLAIM = {2: {"Nick": {"il_place": [], "drop": ["Filler 13"], "add": ["Wire 0"], "il_activate": []}}}


# =============================================================================
# 1. H55: C's pending-claim fix (H54 decision 5)
# =============================================================================

def _chat_claim_inputs():
    """negative_fixture's chat move into weeks 2-3, Nick with a pending claim
    joining week 2 (+Wire 0 -Filler 13) and Hurt back at week 2's window."""
    fx = negative_fixture()
    inp = fx.inputs(now=S.at(1, 2), close=S.close_of(1), balance=True, adds={"Nick": 1})
    return fx, _with_known(inp, CLAIM)


@pytest.mark.slow
def test_c_carries_a_pending_claim_while_the_held_returner_blocks_the_window():
    """Rule 3: Hurt is back at weeks 2 and 3's windows, so holding him there
    blocks every move; the claim carries (rule 16) and joins at week 4."""
    fx, inp = _chat_claim_inputs()
    step = av.activation_step(inp, "Nick")
    C = av._plan(inp, av.hold_known(inp, "Nick", step))
    for w in (2, 3):
        v = C[w]["Nick"]
        assert v["held"] == ["Hurt"] and v["blocks"] is True and "Wire 0" not in v["active"]
        assert "Filler 13" in v["active"]
        assert v["carried"]["parts"] == {"drop": ["Filler 13"], "add": ["Wire 0"]}
    assert C[3]["Nick"]["carried_in"] == {"from_week": 2, "blocked_by": ["Hurt"]}
    v4 = C[4]["Nick"]
    assert "Wire 0" in v4["active"] and "Filler 13" not in v4["active"]
    assert v4["carried_in"] == {"from_week": 3, "blocked_by": ["Hurt"]}
    # the caller's known moves are untouched by the carry
    assert inp.plan.args["known"] == CLAIM


@pytest.mark.slow
def test_a_against_the_fixed_c_recounted_by_hand():
    """A (activate Hurt, drop Weak; the claim applies) against C (Hurt held, the
    claim NOT applied in weeks 2-3), recounted on hand-built rosters."""
    fx, inp = _chat_claim_inputs()
    step = av.activation_step(inp, "Nick")
    assert step["back"] == ["Hurt"] and step["drops"] == ["Weak"]
    a = av.price_activation(inp, "Nick", FAST)
    a_active = [n for n in FILLERS if n != "Filler 13"] + ["Wire 0", "Hurt"]
    c_active = FILLERS + ["Weak"]
    rc = recount(inp, "Nick", {2: (a_active, []), 3: (a_active, [])},
                 {2: (c_active, ["Hurt"]), 3: (c_active, ["Hurt"])}, fx)
    _close(a, rc)
    # the fix matters here: C with the claim applied (the old bug) prices differently
    old_c = [n for n in FILLERS if n != "Filler 13"] + ["Weak", "Wire 0"]
    rc_old = recount(inp, "Nick", {2: (a_active, []), 3: (a_active, [])},
                     {2: (old_c, ["Hurt"]), 3: (old_c, ["Hurt"])}, fx)
    assert rc_old["dpts"][0] != pytest.approx(rc["dpts"][0], abs=1e-6)


@pytest.mark.slow
def test_a_hold_that_blocks_nothing_still_applies_the_claim():
    """A Monday move, Hurt still tagged Q today (IL-eligible: rule 2): holding
    him blocks nothing (rule 3), so C's claim applies at the window."""
    fx = negative_fixture()
    fx.statuses["Hurt"] = "Q"
    fx.proj["Hurt"].return_date = S.day(2, 0).isoformat()
    fx.proj["Hurt"].return_week = 2
    inp = _with_known(_with_rules(fx.inputs(horizon=(2, 3), balance=True, adds={"Nick": 1})), CLAIM)
    step = av.activation_step(inp, "Nick")
    assert step is not None and step["back"] == ["Hurt"]
    C = av._plan(inp, av.hold_known(inp, "Nick", step))
    assert C[2]["Nick"]["blocks"] is False and "Wire 0" in C[2]["Nick"]["active"]
    assert "carried" not in C[2]["Nick"]
    # week 3 is a later window: Hurt is back there, so holding him blocks it
    assert C[3]["Nick"]["blocks"] is True


# =============================================================================
# 1. H55: the fourth option (K)
# =============================================================================

def _k_inputs(adds=1, tag="Q"):
    fx = negative_fixture()
    fx.statuses["Hurt"] = tag
    fx.proj["Hurt"].return_date = S.day(2, 0).isoformat()
    fx.proj["Hurt"].return_week = 2
    fx.player("Star", _every_week(0, 1, 2, 3, 4, 5, 6), 30.0, fa=True)
    inp = _with_rules(fx.inputs(horizon=(2, 3), balance=True, adds={"Nick": adds}))
    return fx, inp


@pytest.mark.slow
def test_k_keeps_him_in_il_and_still_makes_the_step_recounted_by_hand():
    fx, inp = _k_inputs()
    pl = av.plan_for(inp, "Nick", FAST, av.RECOMMENDED, 2)
    assert [s.priced.move.add for s in pl.steps] == ["Star"]
    drop = pl.steps[0].priced.move.drop
    k = pl.il.keep
    assert k is not None and pl.il.keep_why_not == "" and k.tags == {"Hurt": "Q"}
    assert k.next_week == 3 and k.next_drops == ("Weak",)
    # B for a Q returner blocks nothing either: it makes no move by choice
    assert pl.il.hold is not None and pl.il.hold.blocks is False
    k_active2 = [n for n in FILLERS if n != drop] + ["Weak", "Star"]
    k_active3 = [n for n in FILLERS if n != drop] + ["Star", "Hurt"]
    c_active = FILLERS + ["Weak"]
    rc = recount(inp, "Nick", {2: (k_active2, ["Hurt"]), 3: (k_active3, [])},
                 {2: (c_active, ["Hurt"]), 3: (c_active, ["Hurt"])}, fx)
    _close(k, rc)
    # K against A is exact: the same base (C); K gains Weak's week-2 starts
    assert k.dstarts[0] > pl.total.dstarts[0]


@pytest.mark.slow
def test_k_is_not_offered_on_a_chat_move_or_a_healthy_tag():
    fx = negative_fixture()
    inp = fx.inputs(now=S.at(1, 2), close=S.close_of(1), balance=True, adds={"Nick": 1})
    step = av.activation_step(inp, "Nick")
    assert av.keep_offer(inp, "Nick", step).startswith("a chat move")
    fx2, inp2 = _k_inputs(tag="P")
    step2 = av.activation_step(inp2, "Nick")
    assert step2 is not None and "not IL-eligible today" in av.keep_offer(inp2, "Nick", step2)
    assert av.keep_offer(inp2, "Nick", None) == "no returner at this window"


def _kp(dwp, dpts=(0.0, 0.0)):
    z = (0.0, 0.0)
    return av.KeepPriced({"week": 2, "back": ["Hurt"]}, {"Hurt": "Q"}, (), 3, None, (), tuple(dwp), (0.5, 0.5),
                         tuple(dpts), z, 0.0, 0.0, 0.0, 0.0)


def _hp(dwp, dpts=(0.0, 0.0)):
    z = (0.0, 0.0)
    return av.HoldPriced({"week": 2, "back": ["Hurt"]}, 3, None, (), tuple(dwp), (0.5, 0.5), tuple(dpts), z,
                         0.0, 0.0, 0.0, 0.0)


def test_choose_il_takes_k_or_b_only_above_the_bar_and_the_higher_when_both():
    s = replace(FAST, hold_bar=0.01)
    a = _hp((0.10, 0.0))
    w = av.RECOMMENDED
    assert av.choose_il(a, _hp((0.105, 0.0)), "", s, w, _kp((0.105, 0.0))).choice == "activate"
    assert av.choose_il(a, _hp((0.105, 0.0)), "", s, w, _kp((0.13, 0.0))).choice == "keep"
    assert av.choose_il(a, _hp((0.14, 0.0)), "", s, w, _kp((0.13, 0.0))).choice == "hold"
    c = av.choose_il(a, None, "no B", s, w, None, "a chat move")
    assert c.choice == "activate" and c.why_not == "no B" and c.keep_why_not == "a chat move"
    c = av.choose_il(a, None, "no B", s, w, _kp((0.2, 0.0)))
    assert c.choice == "keep" and c.keep_margin == pytest.approx(c.k_score - c.a_score)


@pytest.mark.slow
def test_the_plan_refuses_a_keep_that_would_block():
    fx, inp = _k_inputs(tag="P")
    with pytest.raises(ValueError, match="not IL-eligible today"):
        av._plan(inp, {2: {"Nick": {"il_place": [], "drop": [], "add": [], "il_activate": [], "il_stay": ["Hurt"]}}})
    fx, inp = _k_inputs()
    with pytest.raises(ValueError, match="later window"):
        av._plan(inp, {3: {"Nick": {"il_place": [], "drop": [], "add": [], "il_activate": [], "il_stay": ["Hurt"]}}})
    with pytest.raises(ValueError, match="one IL decision"):
        av._plan(inp, {2: {"Nick": {"il_place": [], "drop": [], "add": [], "il_activate": [], "il_hold": ["Hurt"],
                                    "il_stay": ["Hurt"]}}})


def test_the_texts_of_b_and_k():
    h = {"back": ["Hurt"], "week": 2, "next_week": 3, "next_day": "2026-10-26"}
    assert al.hold_text(h).endswith("It blocks your moves this window.")
    assert al.hold_text({**h, "blocks": False}).endswith("You make no other move this window.")
    k = {**h, "tags": {"Hurt": "Q"}}
    assert al.il_keep_text(k) == ("Keep Hurt in IL for week 2 (still tagged Q, so your moves stay open) and "
                               "activate him at week 3's window (Mon 10-26).")
    from modules.hub_v2 import advice_page as ap
    assert ap.keep_line(k) == "keep Hurt in IL · moves still open (tagged Q)."
    assert ap.early_line({"player": "Hurt", "drops": ["Weak"]}) == "activate Hurt now (no add), dropping Weak."


# =============================================================================
# 2. early activation
# =============================================================================

def _early_inputs():
    """advice_goals_fixture.flip_fixture: Late (O, back on week 2's Saturday) is a
    mid-week returner the plan keeps in IL at week 2's window (44b s.4:
    activating him costs Streak X's four week-2 games for Late's two). A chat
    move into weeks 2-3."""
    import advice_goals_fixture as GF
    fx = GF.flip_fixture()
    return fx, GF.flip_inputs(fx)


@pytest.mark.slow
def test_early_activation_is_priced_against_waiting_recounted_by_hand():
    fx, inp = _early_inputs()
    assert av.midweek_kept(inp, "Nick") == ["Late"]
    (e,) = av.price_early(inp, "Nick", FAST)
    assert e.player == "Late" and e.week == 2 and e.return_date == S.day(2, 5).isoformat()
    assert e.drops == ("Streak X",)
    base = av._plan(inp)
    assert "Late" in base[2]["Nick"]["il"] and base[3]["Nick"]["activated"] == ["Late"]
    wait_drop = base[3]["Nick"]["activation_drops"]
    assert wait_drop == ["Streak X"]
    active = list(fx.rosters["Nick"]["active"])
    early = [n for n in active if n != "Streak X"] + ["Late"]     # activated at week 2's window
    rc = recount(inp, "Nick", {2: (early, []), 3: (early, [])},
                 {2: (active, ["Late"]), 3: ([n for n in active if n not in wait_drop] + ["Late"], [])}, fx)
    _close(e, rc)
    assert e.recommended == (e.score > FAST.hold_bar)
    assert e.score == av.option_key(av.RECOMMENDED, e)[0]


@pytest.mark.slow
def test_early_activation_in_the_payload_and_the_plan_refuses_a_non_midweek_returner():
    fx, inp = _early_inputs()
    adv = av.advise_all(inp, FAST, av.RECOMMENDED, max_steps=2)
    p = al.latest_payload(run_id="ab1", mode="nightly", cause=None, now=S.at(1, 3), inputs=inp,
                          hz=fx.horizon(S.at(1, 3), S.close_of(1)), meta={}, advice=adv,
                          weighting=av.RECOMMENDED.name, settings=FAST, seconds={})
    (d,) = p["managers"]["Nick"]["early"]
    assert d["text"] == "Activate Late now (no add), dropping Streak X."
    assert d["texts"]["numbers"].count(al.EARLY_NOTE) == 1
    row = al.history_row(p, published=False)["managers"]["Nick"]
    assert row["early"][0]["dwp"] == d["dwp"] and "texts" not in row["early"][0]
    fx2 = returner_fixture()                           # back at the window, not mid-week
    inp2 = fx2.inputs(now=S.at(1, 2), close=S.close_of(1), balance=True, adds={"Nick": 0})
    assert av.price_early(inp2, "Nick", FAST) == ()
    with pytest.raises(ValueError, match="not a mid-week returner"):
        av._plan(inp2, av.early_known(inp2, "Nick", "Hurt"))
    # a later plan step is priced on step 1's roster: no early activation there
    assert av.price_early(replace(inp, prior={"Nick": {2: {}}}), "Nick", FAST) == ()


# =============================================================================
# 3. the goal card's reason sentence
# =============================================================================

WEEK_RE = re.compile(r"\bweeks? (\d+)(?:–(\d+))?|\bWk (\d+)")


def _weeks_named(text: str) -> set:
    out = set()
    for a, b, c in WEEK_RE.findall(text):
        if c:
            out.add(int(c))
        elif b:
            out |= set(range(int(a), int(b) + 1))
        else:
            out.add(int(a))
    return out


def _goal(key, weeks, target="wins", near=True, claim=False):
    from modules import advice_goals as ag
    return ag.Goal(key, "x", "x", tuple(weeks), ag.NEAR if near else ag.NIGHTLY, target, claim=claim)


@pytest.mark.parametrize("goal,hz_weeks", [
    (_goal("next", (10,)), [10, 11]),
    (_goal("next2", (10, 11)), [10, 11]),
    (_goal("next3", (10, 11, 12)), [10, 11]),
    (_goal("week:11", (11,), near=False, claim=True), [11, 12]),
    (_goal("week:13", (13,), near=False), [10, 11]),
    (_goal("ros", (10, 15), target="rs_title", near=False), [10, 11]),
])
def test_every_goals_reason_names_only_its_own_weeks(goal, hz_weeks):
    d = {"dstarts": [1.4, 0.6], "dpts": [20.0, 9.0], "target_pts": 21.5,
         "dwp_weeks": {str(w): 0.03 for w in goal.weeks}}
    hz = {"weeks": hz_weeks}
    why, reason = al.goal_why(goal, d, hz), al.goal_reason(goal, d, hz)
    allowed = set(range(min(goal.weeks), max(goal.weeks) + 1))
    for t in (why, reason):
        assert _weeks_named(t) <= allowed, (goal.key, t)
    assert "+22 points" in why or "+21 points" in why or "worth +22 points" in why
    v2w = al.goal_weeks_v2(goal, d)
    assert {int(x["label"].split()[1]) for x in v2w} <= allowed


def test_a_week_10_goal_no_longer_speaks_of_week_11():
    """The 11-25 bug: the week-10 goal's card said '+29 points over weeks 10-11'."""
    g = _goal("next", (10,))
    d = {"dstarts": [1.4, 0.6], "dpts": [20.0, 9.0], "target_pts": 20.0}
    assert al.goal_why(g, d, {"weeks": [10, 11]}) == "+1.4 expected lineup starts in week 10, worth +20 points."
    assert al.goal_reason(g, d, {"weeks": [10, 11]}) == "+1.4 starts (week 10 +1.4); +20 pts in week 10"


@pytest.mark.slow
def test_the_goals_pass_writes_each_goals_own_weeks():
    """End to end (advice_live.run_step on the goals fixture): every goal step's
    reason and sentence name only that goal's weeks."""
    import tempfile
    from test_advice_goals import _run_step
    with tempfile.TemporaryDirectory() as a:
        _out, latest = _run_step(a)
    g = latest["goals"]
    weeks = {x["key"]: x["weeks"] for x in g["goals"]}
    seen = 0
    for m, by in g["managers"].items():
        for key, e in by.items():
            for d in e.get("plan") or []:
                ws = weeks[key]
                allowed = set(range(min(ws), max(ws) + 1))
                for t in (d["text"]["reason"], d["text"]["v2"]["why"]):
                    assert _weeks_named(t) <= allowed, (m, key, t)
                seen += 1
    assert seen >= 1


# =============================================================================
# 4. the Semifinals, Finals and Cup goals
# =============================================================================

import math

from modules import advice_goals as ag
from modules import drop_inputs as di
from modules import title_odds_run as tor
import advice_goals_fixture as GF

W6 = (1, 2, 3, 4, 5, 6)
LEV_SEMI, LEV_CUP, SD = 0.4, 0.5, 200.0
RULES = {"band": 25, "wider": [50, 75], "min_n": 300, "boot": 200}


def _bracket_pass(n=40000, seed=7):
    """A made-up pass, two managers, through the Cup: semifinal week 16 and Cup
    week 22 (the league's own config weeks), A's semifinal and Cup outcomes
    tied to his week's result with noise; B never wins either."""
    from types import SimpleNamespace
    rng = np.random.default_rng(seed)
    w16 = np.where(rng.random(n) < 0.5, 1.0, 0.0)
    m16 = np.where(w16 == 1, 1.0, -1.0) * np.abs(rng.normal(0, 200, n))
    semi_a = (w16 == 1) ^ (rng.random(n) < 0.3)
    w22 = np.where(rng.random(n) < 0.5, 1.0, 0.0)
    m22 = np.where(w22 == 1, 1.0, -1.0) * np.abs(rng.normal(0, 200, n))
    cup_a = (w22 == 1) ^ (rng.random(n) < 0.2)
    reg = np.where(rng.random(n) < 0.5, 0, 1)
    return SimpleNamespace(
        managers=["A", "B"], regular_weeks=(1, 15), through="cup", seed=2 ** 62 + 3,
        week_results={16: np.stack([w16, 1 - w16], axis=1), 22: np.stack([w22, 1 - w22], axis=1)},
        week_margins={16: np.stack([m16, -m16], axis=1), 22: np.stack([m22, -m22], axis=1)},
        reg_finish=np.stack([reg, 1 - reg], axis=1), playoff_finish=np.stack([reg, 1 - reg], axis=1),
        semi_winners=np.stack([np.where(semi_a, 0, 2), np.full(n, 3)], axis=1),
        cup_finish=np.stack([np.where(cup_a, 0, 3), np.full(n, 2), np.full(n, 2), np.full(n, 2)], axis=1),
        in_progress={}, data=None), w16, semi_a, w22, cup_a


def test_the_stakes_carry_the_semifinal_and_cup_leverage_recounted():
    sp, w16, semi_a, w22, cup_a = _bracket_pass()
    st = tor.stakes(sp, rules=RULES)
    a16, a22 = st["A"]["semifinal"]["16"], st["A"]["cup"]["22"]
    # the all-iteration leverage, recounted from the arrays themselves
    assert a16["semifinal_leverage_all"] == pytest.approx(semi_a[w16 == 1].mean() - semi_a[w16 == 0].mean(), abs=1e-12)
    assert a22["cup_leverage_all"] == pytest.approx(cup_a[w22 == 1].mean() - cup_a[w22 == 0].mean(), abs=1e-12)
    assert st["A"]["p_semifinal"] == pytest.approx(semi_a.mean()) and st["A"]["p_cup"] == pytest.approx(cup_a.mean())
    for row, key in ((a16, "semifinal_leverage_causal"), (a22, "cup_leverage_causal")):
        assert row[key] is not None and 0.2 < row[key] < 0.8 and row["causal_se"] > 0
        assert row["margin_sd"] > 0
    assert st["B"]["semifinal"]["16"]["semifinal_leverage_all"] == 0.0
    # the races the file always had are unchanged in shape
    assert "16" in st["A"]["playoffs"] and "22" not in st["A"]["playoffs"]
    assert st == tor.stakes(sp, rules=RULES)                     # deterministic


def test_drop_inputs_maps_the_bracket_races_and_refuses_a_broken_row():
    blob = {"teams": {"Nick": {"semifinal": {"16": {"semifinal_leverage_causal": 0.3, "margin_mean": 5.0,
                                                    "margin_sd": 150.0}},
                               "playoffs": {"19": {"playoff_leverage_causal": None, "margin_mean": 0.0,
                                                   "margin_sd": 150.0}}}}}
    out = di.bracket_stakes(blob, ["Nick", "Hayden"])
    assert out["Nick"] == {"semifinal": {16: (0.3, 5.0, 150.0)}, "playoff_title": {19: (None, 0.0, 150.0)}}
    assert out["Hayden"] == {}                                        # no rows: no race, never a stand-in
    bad = {"teams": {"Nick": {"cup": {"22": {"cup_leverage_causal": 1.4, "margin_mean": 0.0, "margin_sd": 1.0}}}}}
    with pytest.raises(di.StakesFileError, match="not a difference"):
        di.bracket_stakes(bad, ["Nick"])


def _six_week_fixture():
    fx = S.Fixture(weeks=W6)
    S.nick_core(fx, crowded=tuple((w, 1) for w in W6))
    for i in range(4):
        fx.player(f"Bench {i}", [(w, d) for w in W6 for d in (0, 2, 5)], 33.0, manager="Nick", keep=0.3)
    fx.player("Spare", [(1, 6)], 10.0, manager="Nick", keep=0.0)
    for m in ("Hayden", "Benton", "Garrett"):
        fx.filler(m, 15, 18.0, [(w, d) for w in W6 for d in range(7)])
    fx.player("Semi Guy", [(4, d) for d in (0, 2, 3, 4, 5, 6)], 30.0, fa=True)
    for i in range(3):
        fx.player(f"Wire {i}", [(w, 4) for w in W6], 20.0, fa=True)
    return fx


OPP6 = {m: {**{w: o for w, o in GF.OPP[m].items()}, 4: None, 5: None, 6: None} for m in GF.OPP}
NO_ADDS = {"Hayden": 0, "Benton": 0, "Garrett": 0}


def _bracket_inputs(horizon):
    fx = _six_week_fixture()
    # the fixture's inputs need a name for every horizon week; the bracket weeks borrow week 3's
    # pairing (the postseason goals use no week's opponent: points x the race's value)
    named = {m: {w: (o if o is not None else GF.OPP[m][3]) for w, o in OPP6[m].items()} for m in OPP6}
    inp = fx.inputs(horizon=horizon, opponents=named, balance=False, adds={"Nick": 1, **NO_ADDS})
    inp.bracket_stakes = {"Nick": {"semifinal": {4: (LEV_SEMI, 0.0, SD)}}}
    return fx, inp


def _semis(first):
    goals = {g.key: g for g in ag.goals_for(first, _six_week_fixture().week_dates(), GF.CFG)}
    return goals.get("semis")


def _pv():
    return LEV_SEMI / (math.sqrt(2.0 * math.pi) * SD)           # leverage x N(0; 0, SD), by hand


@pytest.mark.slow
def test_the_semifinals_goal_made_now_recounted_by_hand():
    fx, inp = _bracket_inputs((4, 5))
    g = ag.in_reach(_semis(4), 4)
    assert g is not None and g.claim is False and g.target == "semifinal"
    gps = ag.price_goal(inp, "Nick", g, FAST, {w: None for w in W6}, {w: 0.5 for w in W6})
    top = max(gps, key=lambda x: x.target)
    assert (top.priced.move.add, top.priced.move.drop) == ("Semi Guy", "Spare")
    base = list(fx.rosters["Nick"]["active"])
    moved = [n for n in base if n != "Spare"] + ["Semi Guy"]
    a, _ = _draws(inp, "Nick", moved, [], 4)
    b, _ = _draws(inp, "Nick", base, [], 4)
    assert top.pts == pytest.approx(float(np.mean(a - b)), abs=1e-9)
    assert top.target == pytest.approx(_pv() * float(np.mean(a - b)), abs=1e-12)
    assert top.draws is not None and float(np.mean(top.draws)) == pytest.approx(top.target, abs=1e-12)


@pytest.mark.slow
def test_the_semifinals_goal_as_a_claim_plan_recounted_on_the_claim_roster():
    """From week 2 (Monday move), week 4 is the first week + 2: a chat claim
    posted during week 3, priced on claim_inputs (AG3a's pricer)."""
    fx, inp = _bracket_inputs((2, 3))
    g = ag.in_reach(_semis(2), 2)
    assert g is not None and g.claim is True
    adv = av.advise_all(inp, FAST, av.RECOMMENDED, max_steps=1)
    opp = {m: {w: (OPP6[m].get(w) if w <= 3 else None) for w in W6} for m in OPP6}
    ties = {(m, w): 0.5 for m in OPP6 for w in W6}
    md = lambda p: {"add": p.move.add, "drop": p.move.drop, "kind": p.move.kind}
    rules = ag.NoiseRules(2.0, 0.01, 0.01, 0.005)
    e = ag.price_all(inp, adv, [g], FAST, opp, ties, rules, md, max_steps=1, claim_adds={4: {m: 3 for m in OPP6}},
                     claim_move_dict=lambda k: md, union=False)["Nick"]["semis"]
    assert e["vs_balanced"] == "claim" and e["claim"]["week"] == 4 and e["claim"]["budget_week"] == 3
    assert e["bar"] == pytest.approx(max(2.0 * e["se"], 0.005 + 0.01 * 2))      # probability floor, h = 2
    step = e["plan"][0]
    ci = ag.claim_inputs(inp, "Nick", adv["Nick"].plan, 4, 3, opp, ties)
    base = list(ci.managers["Nick"].active)                       # the roster week 4's window opens on
    moved = [n for n in base if n != step["drop"]] + [step["add"]]
    a, _ = _draws(ci, "Nick", moved, list(ci.managers["Nick"].il), 4)
    b, _ = _draws(ci, "Nick", base, list(ci.managers["Nick"].il), 4)
    assert step["target"] == pytest.approx(_pv() * float(np.mean(a - b)), abs=1e-6)


def test_a_postseason_goal_is_absent_out_of_reach_and_needs_its_stakes():
    assert ag.in_reach(_semis(1), 1) is None                      # week 4 is first + 3
    assert ag.in_reach(_semis(3), 3).claim is True
    assert ag.in_reach(_semis(4), 4).claim is False
    fx, inp = _bracket_inputs((4, 5))
    inp.bracket_stakes = {}
    with pytest.raises(ag.GoalNotPriced, match="carries no semifinal"):
        ag.price_goal(inp, "Nick", ag.in_reach(_semis(4), 4), FAST, {w: None for w in W6}, {w: 0.5 for w in W6})
    r = ag.NoiseRules(2.0, 0.01, 0.01, 0.005)
    assert r.bar(ag.in_reach(_semis(2), 2), 2, 0.0) == pytest.approx(0.025)


def test_the_postseason_switch_is_required_and_ships_off():
    from modules.data_loader import _LEAGUE_CONFIG as cfg
    assert ag.postseason_public(cfg) is False
    with pytest.raises(ag.GoalError, match="postseason_public"):
        ag.postseason_public({"advice": {"goals": {}}})
    with pytest.raises(ag.GoalError, match="true or false"):
        ag.postseason_public({"advice": {"goals": {"postseason_public": "yes"}}})
    g = ag.in_reach(_semis(2), 2)
    assert ag.public(g, {"advice": {"goals": {"postseason_public": True, "claim_weeks_public": False}}}) is True
    assert ag.public(g, {"advice": {"goals": {"postseason_public": False, "claim_weeks_public": True}}}) is False


def test_the_hub_labels_a_postseason_goal_by_its_race():
    from modules.hub_v2 import advice_page as ap
    v, lab = ap._value({"key": "semis", "target": "semifinal", "weeks": [16, 17, 18]}, {"target": 0.031}, False)
    assert (v, lab) == ("+3.1%", "semifinal win %")
    b = ap.Builder.__new__(ap.Builder)
    assert b._sub({"target": "cup", "weeks": [22, 23], "claim": True}) == \
        "Chat claims for week 22, ranked by your Cup chance"
    assert al.bracket_intro(ag.Goal("semis", "Semifinals", "", (16, 17, 18), ag.NIGHTLY, "semifinal"),
                            {16: [S.day(1, 0)]}, 16).startswith("A plan for the Semifinals (weeks 16–18)")
