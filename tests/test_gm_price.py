"""
G1 (claude/HANDOFF_G1_GM_ENGINE_TOOLS_2026-11-30.md s.1): price, any moves on
demand. On the synthetic league of tests/advice_goals_fixture.py (made-up
players): a step's numbers are the engine's own for the same move
(advice_v2.price, advice_goals.plan_weeks), a later step is priced after the
earlier ones (advice_v2.apply_step), a claim is AG3a's claim pricing, every
refusal says why, and nothing writes. The real-state pass is slow (Nick's list).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import advice_goals_fixture as F                       # noqa: E402
from modules import advice_goals as ag                 # noqa: E402
from modules import advice_v2 as av                    # noqa: E402
from modules import gm_price as gp                     # noqa: E402
from modules.data_loader import MANAGERS               # noqa: E402

M = list(MANAGERS)
TIES = {(m, w): 0.5 for m in F.OPP for w in F.OPP[m]}
EPS = 1e-6


def _price(inp, text, **kw):
    return gp.price_request(inp, gp.parse(text, M), opponents=F.OPP, ties=TIES, **kw)


@pytest.fixture(scope="module")
def league():
    fx = F.fixture()
    return fx, F.inputs(fx, nick_adds=2)


# =============================================================================
# the grammar
# =============================================================================

@pytest.mark.parametrize("text", [
    "Nick: +Both Guy -Spare",
    "Nick: +Both Guy -Spare; +Wire 0 -Bench 0",
    "Nick: +Stash Guy -Spare claim",
    "Nick: +Both Guy IL+Out Guy",
    "Nick: +Both Guy -Hurt Guy IL+Out Guy",
    "Nick: hold Hurt Guy",
    "Nick: hold Hurt Guy; +Both Guy -Spare",
    "Nick: +Both Guy -Spare; weeks 1-3",
    "Nick: +Both Guy -Spare; weeks 2",
])
def test_every_form_parses_and_round_trips(text):
    r = gp.parse(text, M)
    assert gp.format_request(r) == text
    assert gp.parse(gp.format_request(r), M) == r


def test_the_parts_are_the_ledgers_and_names_stay_as_typed():
    r = gp.parse("nick: +okongwu -Alexander-Walker claim; weeks 7-9", M)
    assert r.manager == "Nick" and r.weeks == (7, 9)
    s = r.steps[0]
    assert (s.add, s.drop, s.to_il, s.claim) == ("okongwu", "Alexander-Walker", None, True)


@pytest.mark.parametrize("text,why", [
    ("", "empty"),
    ("+Both Guy -Spare", "manager and a colon"),
    ("Zed: +Both Guy", "not a manager"),
    ("Nick: -Spare", "every step adds"),
    ("Nick: +Both Guy IL-Hurt Guy", "IL- is not a step"),
    ("Nick: +Both Guy -Spare; hold Hurt Guy", "put it first"),
    ("Nick: +Both Guy -Spare claim; +Wire 0 -Bench 0", "cannot follow a claim"),
    ("Nick: +Both Guy; weeks 1; weeks 2", "twice"),
    ("Nick: +Both Guy; weeks 3-1", "before the first"),
    ("Nick: +Both Guy;; +Wire 0", "empty step"),
    ("Nick: weeks 1-2", "nothing to price"),
    ("Nick: +A +B", "two +"),
])
def test_grammar_refusals_say_why(text, why):
    with pytest.raises(gp.PriceRefused) as e:
        gp.parse(text, M)
    assert why in str(e.value)


# =============================================================================
# the numbers are the engine's
# =============================================================================

def test_a_single_move_equals_the_engines_own_numbers(league):
    _fx, inp = league
    res = _price(inp, "Nick: +Both Guy -Spare")
    s = res["steps"][0]
    p = av.price(inp, "Nick", [av.Move("Nick", "add_drop", "Both Guy", drop="Spare")], av.Settings())[0]
    assert s["move"]["kind"] == "add_drop"
    assert s["horizon"]["dwp"] == [round(x, 6) for x in p.dwp]
    assert s["horizon"]["flat"] == p.flat()
    # the per-week rows (advice_goals.plan_weeks) agree with price's horizon weeks
    wk = {x["week"]: x for x in s["weeks"]}
    assert abs(wk[1]["dwp"] - p.dwp[0]) < EPS and abs(wk[2]["dwp"] - p.dwp[1]) < EPS
    assert res["report_weeks"] == [1, 2, 3]
    t = p.title_odds(inp.drop_config, True)
    assert s["odds"]["title"] == pytest.approx(t, abs=EPS)
    # and plan_weeks on the same plans, directly
    P = av._plan(inp, av.known_for(p.move, 1, p.followup_drop, 2, step=av.activation_step(inp, "Nick")))
    a = ag.plan_weeks(inp, "Nick", P, [3], av.Settings(), F.OPP["Nick"], {3: 0.5})
    b = ag.plan_weeks(inp, "Nick", av._plan(inp), [3], av.Settings(), F.OPP["Nick"], {3: 0.5})
    assert wk[3]["dwp"] == pytest.approx(float((a[3].wins - b[3].wins).mean()), abs=EPS)
    assert wk[3]["dpts"] == pytest.approx(a[3].pts - b[3].pts, abs=0.01)
    assert s["budget_week"] == 1 and (s["adds_left_before"], s["adds_left_after"]) == (2, 1)


def test_step_two_is_priced_after_step_one_and_the_steps_sum_to_the_whole(league):
    _fx, inp = league
    res = _price(inp, "Nick: +Both Guy -Spare; +Now Guy -Bench 0")
    s1, s2 = res["steps"]
    p1 = av.price(inp, "Nick", [av.Move("Nick", "add_drop", "Both Guy", drop="Spare")], av.Settings())[0]
    cur = av.apply_step(inp, "Nick", p1, first=True)
    p2 = av.price(cur, "Nick", [av.Move("Nick", "add_drop", "Now Guy", drop="Bench 0")], av.Settings())[0]
    assert s2["horizon"]["dwp"] == [round(x, 6) for x in p2.dwp]
    assert s2["adds_left_before"] == 1 and s2["adds_left_after"] == 0
    for w in res["report_weeks"]:
        total = next(x["dwp"] for x in res["total"]["weeks"] if x["week"] == w)
        parts = sum(next(x["dwp"] for x in s["weeks"] if x["week"] == w) for s in (s1, s2))
        assert total == pytest.approx(parts, abs=1e-5)


def test_a_claim_joins_at_the_next_window_and_uses_this_weeks_add(league):
    _fx, inp = league
    res = _price(inp, "Nick: +Stash Guy -Spare claim")
    s = res["steps"][0]
    assert (s["kind"], s["budget_week"], s["joins_week"]) == ("claim", 1, 2)
    assert res["horizon"]["claim_week"] == 2
    wk = {x["week"]: x for x in s["weeks"]}
    assert wk[1]["dwp"] == 0.0 and wk[1]["dpts"] == 0.0 and wk[1]["changes"] is False
    ci = ag.claim_inputs(inp, "Nick", None, 2, 2, F.OPP, TIES)
    p = av.price(ci, "Nick", [av.Move("Nick", "add_drop", "Stash Guy", drop="Spare")], av.Settings())[0]
    assert s["horizon"]["dwp"] == [round(x, 6) for x in p.dwp]
    assert wk[2]["dwp"] == pytest.approx(p.dwp[0], abs=EPS)


def test_a_claim_after_a_monday_move_uses_the_same_weeks_budget(league):
    _fx, inp = league
    res = _price(inp, "Nick: +Both Guy -Spare; +Stash Guy -Bench 0 claim")
    a, b = res["steps"]
    assert (a["kind"], b["kind"]) == ("monday", "claim")
    assert b["budget_week"] == 1 and b["adds_left_before"] == 1 and b["adds_left_after"] == 0
    with pytest.raises(gp.PriceRefused, match="no adds left in week 1"):
        _price(F.inputs(F.fixture(), nick_adds=1), "Nick: +Both Guy -Spare; +Stash Guy -Bench 0 claim")


# =============================================================================
# the refusals
# =============================================================================

@pytest.mark.parametrize("text,why", [
    ("Nick: +Bench 0 -Spare", "on Nick's roster"),
    ("Nick: +Nobody Atall -Spare", "matches no player"),
    ("Nick: +Both Guy -Wire 0", "not on Nick's roster"),
    ("Nick: +Both Guy IL+Bench 1", "not IL-eligible"),
    ("Nick: +Wire 0", "16 active players"),
    ("Nick: +Wire 0 -Spare; +Spare -Bench 0", "step 1 drops him"),
    ("Nick: +Wire 0 -Spare; +Wire 1 -Wire 0", "adds or places him"),
    ("Nick: +Wire 0 -Spare; +Wire 0 -Bench 0", "already adds him"),
    ("Nick: +Wire 0 -Spare; weeks 7", "not in the schedule"),
])
def test_refusals_say_why(league, text, why):
    _fx, inp = league
    with pytest.raises(gp.PriceRefused) as e:
        _price(inp, text)
    assert why in str(e.value)


def test_no_adds_left_is_refused_with_the_budget_week():
    inp = F.inputs(F.fixture(), nick_adds=1)
    with pytest.raises(gp.PriceRefused, match="no adds left in week 1"):
        _price(inp, "Nick: +Both Guy -Spare; +Wire 0 -Bench 0")


def test_a_player_reserved_by_a_claim_is_refused_rule_10():
    fx = F.fixture()
    inp = fx.inputs(horizon=(1, 2), opponents=F.OPP, adds={"Nick": 2, "Hayden": 0, "Benton": 0, "Garrett": 0},
                    reserved=("Wire 1",))
    with pytest.raises(gp.PriceRefused, match="rule 10"):
        _price(inp, "Nick: +Wire 1 -Spare")


def test_a_healthy_player_in_an_il_slot_blocks_every_monday_move_rule_3():
    fx = F.fixture(returner=True)
    fx.statuses.pop("Hurt Guy")                       # in an IL slot, not tagged: rule 3
    inp = F.inputs(fx, nick_adds=2)
    assert "Hurt Guy" in inp.managers["Nick"].il
    with pytest.raises(gp.PriceRefused, match="rule 3"):
        _price(inp, "Nick: +Wire 0 -Spare")


def test_the_live_checks_reason_is_used_when_given(league):
    _fx, inp = league
    ck = gp.Checks(universe=list(inp.projections) + ["Someone Else"],
                   why_not=lambda n: f"{n} is not in data/PLAYERLIST.xlsx" if n == "Someone Else" else None)
    with pytest.raises(gp.PriceRefused, match="PLAYERLIST"):
        _price(inp, "Nick: +Someone Else -Spare", checks=ck)


# =============================================================================
# the text, and read-only
# =============================================================================

def test_the_summary_names_each_step_its_weeks_and_the_noise(league):
    _fx, inp = league
    res = _price(inp, "Nick: +Both Guy -Spare; +Now Guy -Bench 0", rules=ag.NoiseRules(2.0, 0.01, 0.01, 0.005))
    txt = gp.summary_text(res)
    assert "Step 1: add Both Guy, drop Spare" in txt and "Step 2: add Now Guy, drop Bench 0" in txt
    assert "The whole plan, against standing pat:" in txt
    assert re.search(r"Wk 1: vs Hayden [\d.]+% → [\d.]+%", txt)
    assert ("Within the noise" in txt) or ("Clears the noise bar" in txt)
    for s in res["steps"]:
        assert s["noise"]["bar"] is not None


def test_nothing_in_the_tools_writes():
    """The GM tools only read: no writer call in gm_context, gm_price, gm_scout
    or gm_issue (the journal has its one writer, pinned in test_gm_journal)."""
    pat = re.compile(r"\.write_text\(|\.write\(|json\.dump\(|to_excel\(|atomic_write|open\([^)]*['\"][wa]")
    for name in ("gm_context", "gm_price", "gm_scout", "gm_issue"):
        src = (ROOT / "modules" / f"{name}.py").read_text(encoding="utf-8")
        assert not pat.search(src), name


@pytest.mark.slow
@pytest.mark.real
def test_real_state_price_is_read_only_and_matches_the_engine():
    """Nick's list: today's files, a move built from them, hash_state before and after."""
    if not (ROOT / "output" / "advice_latest.json").is_file():
        pytest.skip("no league state")
    sys.path.insert(0, str(ROOT / "scripts"))
    import hash_state
    from modules import gm_context
    before = hash_state.record()
    ctx = gm_context.load(ROOT)
    m = "Nick"
    st = ctx.inputs.managers[m]
    if st.adds_left <= 0 or not ctx.inputs.pool:
        pytest.skip("no add left to price")
    prot = av.protected_for(ctx.inputs, m, av.Settings())
    # (AR2, 12-01: not a player the plan's activation step already drops at this window --
    # price_live refuses that drop, e.g. Siakam when Banchero is back)
    step = av.activation_step(ctx.inputs, m) or {}
    drop = next(n for n in sorted(st.active, key=lambda n: st.keep.get(n, 0.0))
                if n not in prot and n not in (step.get("drops") or []))
    res = gp.price_live(ROOT, f"{m}: +{ctx.inputs.pool[0]} -{drop}", ctx=ctx)
    p = av.price(ctx.inputs, m, [av.Move(m, res["steps"][0]["move"]["kind"], res["steps"][0]["move"]["add"],
                                         drop=drop)], av.Settings())[0]
    assert res["steps"][0]["horizon"]["dwp"] == [round(x, 6) for x in p.dwp]
    assert res["grid"]["weeks"]
    assert hash_state.record() == before
