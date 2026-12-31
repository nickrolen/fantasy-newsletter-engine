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
    # Nick 12-09: the week's net starts, the same simulation's started games (as Advice's dstarts)
    assert wk[3]["dstarts"] == pytest.approx(a[3].starts - b[3].starts, abs=0.01)
    players, il = av.plan_roster(P, "Nick", 3)
    assert a[3].starts == pytest.approx(float(av._scores(inp, "Nick", players, il, 3, av.Settings())[1].mean()))
    assert wk[1]["dstarts"] == pytest.approx(p.dstarts[0], abs=0.01) and wk[2]["dstarts"] == pytest.approx(p.dstarts[1], abs=0.01)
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
    assert "The weeks, doing nothing → only this request" in txt                 # GG1 (Nick 12-30)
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


# =============================================================================
# LC1: a claim that joins a later Monday (`claim week N`)
# =============================================================================

from dataclasses import replace as _replace                    # noqa: E402
from datetime import date as _date, timedelta as _td           # noqa: E402

T4 = {(m, w): 0.5 for m in F.STASH_OPP for w in F.STASH_OPP[m]}


def _ledger(left=3, used=()):
    """The live layer's two ledger readers, made up: his adds left in any budget week, and who used them."""
    return gp.Checks(adds_left=lambda w: {"Nick": left, "Hayden": 0, "Benton": 0, "Garrett": 0},
                     used=lambda w: {"Nick": list(used)})


@pytest.fixture(scope="module")
def chat_league():
    """A chat horizon (Thursday of week 1, after the close): first week 2, weeks 1-4 in the schedule."""
    return F.injured_stash_inputs(F.injured_stash_fixture())


def _chat(inp, text, **kw):
    return gp.price_request(inp, gp.parse(text, M), opponents=F.STASH_OPP, ties=T4, **kw)


@pytest.mark.parametrize("text", [
    "Nick: +Both Guy -Spare claim week 9",
    "Nick: +Chet Holmgren to IL claim week 10",
    "Nick: +Both Guy -Spare; +Wire 0 -Bench 0 claim week 9",
    "Nick: +Both Guy -Spare claim; +Wire 0 -Bench 0 claim week 9; weeks 9-11",
    "Nick: +Both Guy -Spare claim week 9; +Wire 0 -Bench 0 claim week 9",
])
def test_lc1_claim_week_parses_and_round_trips(text):
    r = gp.parse(text, M)
    assert gp.format_request(r) == text
    assert gp.parse(gp.format_request(r), M) == r


def test_lc1_claim_wk_is_the_same_and_plain_claim_keeps_no_week():
    a = gp.parse("Nick: +Both Guy -Spare CLAIM WK 9", M).steps[0]
    assert (a.claim, a.claim_week, a.add, a.drop) == (True, 9, "Both Guy", "Spare")
    b = gp.parse("Nick: +Both Guy -Spare claim", M).steps[0]
    assert (b.claim, b.claim_week) == (True, None)
    s = gp.parse("Nick: +Hurt Star to IL claim week 4", M).steps[0]
    assert (s.stash, s.claim_week, s.add) == (True, 4, "Hurt Star")


@pytest.mark.parametrize("text,why", [
    ("Nick: +A -B claim week 9; +C -D", "comes last"),
    ("Nick: +A -B claim week 9; +C -D claim", "comes last"),
    ("Nick: +A -B claim week 9; +C -D claim week 10", "same Monday"),
])
def test_lc1_grammar_refusals(text, why):
    with pytest.raises(gp.PriceRefused) as e:
        gp.parse(text, M)
    assert why in str(e.value)


class _World:
    """A schedule of weeks 1-6 (Monday 11-02 on), for the week limits alone."""
    _weeks = (1, 2, 3, 4, 5, 6)

    def dates(self, w):
        d0 = _date(2026, 11, 2) + _td(days=7 * (int(w) - 1))
        return [d0 + _td(days=k) for k in range(7)]


CFG5 = {"postseason_format": {"stages": {**F.CFG["postseason_format"]["stages"], "regular_season": {"weeks": [1, 5]}}}}


@pytest.mark.parametrize("chat,first,n,ok,why", [
    # a chat horizon (the window closed): a claim now joins `first`; later ones first + 1 and + 2
    (True, 2, 3, True, None),
    (True, 2, 4, True, None),
    (True, 2, 2, False, "a claim posted now joins week 2 — write `claim` (no week)"),
    (True, 2, 1, False, "a claim posted now joins week 2"),
    (True, 2, 5, False, "the engine prices claims up to week 4; week 5 can be priced once week 2's window closes "
                        "(Mon 11-09)"),
    (True, 4, 6, False, "claims are priced through the regular season (week 5)"),
    (True, 2, 7, False, "week 7 is not in the schedule"),
    # a Monday horizon (the window open): a move now joins `first`; a plain claim first + 1
    (False, 2, 3, True, None),
    (False, 2, 4, True, None),
    (False, 2, 2, False, "a week-2 move is made in Yahoo now (this week's window) — drop `claim`"),
    (False, 2, 1, False, "week 1's window has passed"),
    (False, 2, 5, False, "the engine prices claims up to week 4; week 5 can be priced once week 2's window closes"),
])
def test_lc1_the_claim_weeks_are_advices_on_both_horizons(chat, first, n, ok, why):
    req = gp.parse(f"Nick: +A -B claim week {n}", M)
    if ok:
        assert gp.claim_week_of(req, first, chat, _World(), CFG5) == n
        assert ag.CLAIM_WEEKS == 2 and n - first in (1, 2)
    else:
        with pytest.raises(gp.PriceRefused) as e:
            gp.claim_week_of(req, first, chat, _World(), CFG5)
        assert why in str(e.value)


def test_lc1_a_plain_claim_and_a_later_week_on_a_monday_horizon_are_two_mondays():
    req = gp.parse("Nick: +A -B claim; +C -D claim week 4", M)
    with pytest.raises(gp.PriceRefused, match="same Monday"):
        gp.claim_week_of(req, 2, False, _World(), CFG5)
    # the same week named both ways is one Monday
    assert gp.claim_week_of(gp.parse("Nick: +A -B claim; +C -D claim week 3", M), 2, False, _World(), CFG5) == 3
    # on a chat horizon a plain claim is the move made now: a later claim after it is fine
    assert gp.claim_week_of(gp.parse("Nick: +A -B claim; +C -D claim week 4", M), 2, True, _World(), CFG5) == 4


def test_lc1_a_monday_horizon_claim_two_mondays_on_equals_advices_claim_pricing(league):
    """The fixture: a Monday move in week 1. `claim week 3` (first + 2) is AG3a's week-3 claim:
    claim_inputs pointed at week 3 on the plan as it stands, his week-2 adds from the ledger, the same pricer."""
    _fx, inp = league
    res = _price(inp, "Nick: +Stash Guy -Spare claim week 3", checks=_ledger(3))
    s = res["steps"][0]
    assert (s["kind"], s["budget_week"], s["joins_week"]) == ("claim", 2, 3)
    assert (s["adds_left_before"], s["adds_left_after"]) == (3, 2)
    assert res["horizon"]["claim_week"] == 3 and res["report_weeks"] == [3]
    assert s["joins"] == res["horizon"]["claim_joins"] == inp.world.dates(3)[0].isoformat()
    ci = ag.claim_inputs(inp, "Nick", None, 3, 3, F.OPP, TIES)
    p = av.price(ci, "Nick", [av.Move("Nick", "add_drop", "Stash Guy", drop="Spare")], av.Settings())[0]
    assert s["horizon"]["dwp"] == [round(x, 6) for x in p.dwp]
    assert s["horizon"]["weeks"] == list(ci.horizon)
    assert s["odds"]["title"] == pytest.approx(p.title_odds(inp.drop_config, True), abs=EPS)


def test_lc1_claim_week_next_monday_is_the_plain_claim(league):
    """On a Monday horizon `claim week first+1` is the plain claim: the same numbers (its default report
    weeks start at the claim week, which a plain claim's don't)."""
    _fx, inp = league
    a = _price(inp, "Nick: +Stash Guy -Spare claim")
    b = _price(inp, "Nick: +Stash Guy -Spare claim week 2")
    assert a["steps"][0]["horizon"] == b["steps"][0]["horizon"]
    assert (a["report_weeks"], b["report_weeks"]) == ([1, 2, 3], [2, 3])


def test_lc1_a_chat_horizon_later_claim_equals_advices_claim_pricing(chat_league):
    """The fixture equality on a chat horizon: `claim week 3` (first + 1, a week-2 add) is claim_inputs
    pointed at week 3 plus the same pricer, number for number."""
    inp = chat_league
    assert inp.kind == av.CHAT and int(inp.horizon[0]) == 2
    res = _chat(inp, "Nick: +Wire 0 -Spare claim week 3", checks=_ledger(3))
    s = res["steps"][0]
    assert (s["kind"], s["budget_week"], s["joins_week"]) == ("claim", 2, 3)
    assert res["report_weeks"] == [3, 4]
    ci = ag.claim_inputs(inp, "Nick", None, 3, 3, F.STASH_OPP, T4)
    p = av.price(ci, "Nick", [av.Move("Nick", "add_drop", "Wire 0", drop="Spare")], av.Settings())[0]
    assert s["horizon"]["dwp"] == [round(x, 6) for x in p.dwp]
    assert s["horizon"]["dpts"] == [round(x, 3) for x in p.dpts]
    # every week before the claim joins is the baseline's
    res2 = _chat(inp, "Nick: +Wire 0 -Spare claim week 4; weeks 4", checks=_ledger(3))
    assert res2["steps"][0]["budget_week"] == 3 and res2["steps"][0]["joins_week"] == 4


def test_lc1_a_move_now_then_a_later_claim_prices_the_claim_on_the_roster_after_it(chat_league):
    """"now step; later claim" on a chat horizon: step 1 is the move he can make now (joins week 2, a
    week-1 add), priced as before; step 2 is the week-3 claim priced on claim_inputs with step 1 as its
    baseline (Advice's Plan shape, as the Monday branch passes its steps)."""
    inp = chat_league
    res = _chat(inp, "Nick: +Wire 0 -Spare; +Wire 1 -Bench 0 claim week 3", checks=_ledger(3))
    a, b = res["steps"]
    assert (a["kind"], a["budget_week"], a["joins_week"]) == ("chat", 1, 2)
    assert (b["kind"], b["budget_week"], b["joins_week"]) == ("claim", 2, 3)
    assert (a["adds_left_before"], b["adds_left_before"]) == (2, 3)       # two budget weeks, two counts
    p1 = av.price(inp, "Nick", [av.Move("Nick", "add_drop", "Wire 0", drop="Spare")], av.Settings())[0]
    assert a["horizon"]["dwp"] == [round(x, 6) for x in p1.dwp]
    ci = ag.claim_inputs(inp, "Nick", gp._plan_obj("Nick", [p1]), 3, 3, F.STASH_OPP, T4)
    assert "Spare" not in ci.managers["Nick"].roster() and "Wire 0" in ci.managers["Nick"].roster()
    p2 = av.price(ci, "Nick", [av.Move("Nick", "add_drop", "Wire 1", drop="Bench 0")], av.Settings())[0]
    assert b["horizon"]["dwp"] == [round(x, 6) for x in p2.dwp]
    # a mixed request reports from the move made now; the per-week changes still telescope
    assert res["report_weeks"] == [2, 3, 4]
    for w in res["report_weeks"]:
        total = next(x["dwp"] for x in res["total"]["weeks"] if x["week"] == w)
        assert total == pytest.approx(sum(next(x["dwp"] for x in s["weeks"] if x["week"] == w) for s in (a, b)),
                                      abs=1e-5)
    # the claim can't drop the player step 1 adds
    with pytest.raises(gp.PriceRefused, match="adds or places him"):
        _chat(inp, "Nick: +Wire 0 -Spare; +Wire 1 -Wire 0 claim week 3", checks=_ledger(3))


def test_lc1_no_adds_left_in_the_claims_budget_week(league, chat_league):
    _fx, inp = league
    with pytest.raises(gp.PriceRefused) as e:
        _price(inp, "Nick: +Stash Guy -Spare claim week 3", checks=_ledger(0, used=("Old Pick", "Other", "Third")))
    assert ("Nick has no adds left in week 2 for a week-3 claim (Old Pick, Other, Third): a claim posted during "
            "week 2 counts in that week's budget (rule 7).") in str(e.value)
    with pytest.raises(gp.PriceRefused, match="no adds left in week 2 for a week-3 claim"):
        _chat(chat_league, "Nick: +Wire 0 -Spare claim week 3", checks=_ledger(0))
    # without the ledger's count, refused (never a default)
    with pytest.raises(gp.PriceRefused, match="ledger's count of week 2's adds is not given"):
        _price(inp, "Nick: +Stash Guy -Spare claim week 3")
    # the plain Monday claim still reads the week it shares with the Monday moves
    with pytest.raises(gp.PriceRefused, match="no adds left in week 1 for a week-2 claim"):
        _price(F.inputs(F.fixture(), nick_adds=1), "Nick: +Both Guy -Spare; +Stash Guy -Bench 0 claim week 2")


def test_lc1_a_ledger_move_at_the_claims_window_or_later_is_refused(league):
    _fx, inp = league
    known = {3: {"Nick": {"add": ["Wire 2"], "drop": ["Bench 2"], "il_place": [], "il_activate": []}}}
    inp2 = _replace(inp, plan=av.PlanSpec({**inp.plan.args, "known": known}))
    with pytest.raises(gp.PriceRefused, match="ledger already has a move of his at week 3's window"):
        _price(inp2, "Nick: +Stash Guy -Spare claim week 3", checks=_ledger(3))


@pytest.mark.parametrize("text,why", [
    ("Nick: +Bench 0 -Spare claim week 3", "on Nick's roster as of the week 3 (Mon 11-16) window"),
    ("Nick: +Stash Guy -Wire 0 claim week 3", "not on Nick's roster as of the week 3 (Mon 11-16) window"),
    ("Nick: +Stash Guy -Spare claim week 3; weeks 2-3", "a week-3 claim plays from week 3"),
    ("Nick: +Stash Guy -Spare claim week 4", "week 4 is not in the schedule"),
    ("Nick: +Both Guy -Spare claim; +Stash Guy -Bench 0 claim week 3", "same Monday"),
])
def test_lc1_refusals_on_a_monday_horizon(league, text, why):
    _fx, inp = league
    with pytest.raises(gp.PriceRefused) as e:
        _price(inp, text, checks=_ledger(3))
    assert why in str(e.value)


def test_lc1_past_the_regular_season_is_refused(chat_league):
    with pytest.raises(gp.PriceRefused, match=r"through the regular season \(week 3\)"):
        _chat(chat_league, "Nick: +Wire 0 -Spare claim week 4", checks=_ledger(3), league_config=F.CFG)


def test_lc1_the_text_names_the_monday_and_the_add(league, chat_league):
    _fx, inp = league
    d = inp.world.dates(3)[0]
    res = _price(inp, "Nick: +Both Guy -Bench 1; +Stash Guy -Spare claim week 3", checks=_ledger(3))
    txt = gp.summary_text(res)
    mon = f"{d:%a %m-%d}"
    assert f"Chat claim · joins {mon} (week 3) · uses a week-2 add." in txt
    assert f"Step 2: add Stash Guy, drop Spare (chat claim · joins {mon} (week 3) · uses a week-2 add)" in txt
    assert "Monday move (this week's window); adds count in week 1." in txt
    # a claim-only request doesn't say the week the moves made now would spend
    only = gp.summary_text(_chat(chat_league, "Nick: +Wire 0 -Spare claim week 3", checks=_ledger(3)))
    assert "adds count in week" not in only and "uses a week-2 add" in only
    # a plain claim on a chat horizon keeps its note; a later claim doesn't trigger it
    assert any("changes nothing" in n for n in _chat(chat_league, "Nick: +Wire 0 -Spare claim")["notes"])
    assert not _chat(chat_league, "Nick: +Wire 0 -Spare claim week 3", checks=_ledger(3))["notes"]


def test_lc1_a_hold_with_a_later_claim_is_priced_separately():
    """Out of scope (the handoff s.3): a hold and a later claim in one request are refused, as a hold and a
    plain claim are."""
    inp = F.returner_inputs(F.fixture(returner=True))
    with pytest.raises(gp.PriceRefused) as e:
        gp.price_request(inp, gp.parse("Nick: hold Hurt Guy; +Wire 0 -Bench 0 claim week 3", M), opponents=F.OPP,
                         ties=TIES, checks=_ledger(3))
    assert "alone" in str(e.value) or "separately" in str(e.value)


# =============================================================================
# S8: a hold at a later claim's window (`hold X week N` with `claim week N`)
# =============================================================================

def _late_wk3():
    """The flip fixture with Late back on week 3's Saturday (a mid-week returner at week 3's window). A chat
    horizon (Thursday of week 1): first week 2, so `claim week 3` joins week 3. At week 2's window the plan
    keeps Late in IL; at week 3's it activates him early, dropping Streak X (no game after week 2): the
    activation a week-3 claim is priced after, as Nick's Banchero / Siakam case on 12-03."""
    import advice_v2_scenarios as S
    fx = F.flip_fixture()
    p = fx.proj["Late"]
    p.return_date = S.day(3, 5).isoformat()
    p.return_week = 3
    return F.flip_inputs(fx)


@pytest.fixture(scope="module")
def late_league():
    return _late_wk3()


@pytest.mark.parametrize("text", [
    "Nick: hold Late week 3; +Wire 0 -Streak X claim week 3",
    "Nick: hold Late, Other Guy week 9; +Both Guy -Spare claim week 9",
    "Nick: hold Late week 3; +Wire 1 -Bench 0; +Wire 0 -Streak X claim week 3",
    "Nick: hold Late week 2; +Wire 0 -Spare claim; weeks 2-3",
])
def test_s8_a_later_hold_parses_and_round_trips(text):
    r = gp.parse(text, M)
    assert gp.format_request(r) == text
    assert gp.parse(gp.format_request(r), M) == r


def test_s8_week_stays_with_the_hold_and_a_plain_hold_has_none():
    r = gp.parse("Nick: hold Late wk 3; +Wire 0 -Streak X claim week 3", M)
    h = r.steps[0]
    assert (h.kind, h.hold, h.hold_week) == ("hold", ("Late",), 3)
    assert gp.format_request(r) == "Nick: hold Late week 3; +Wire 0 -Streak X claim week 3"
    assert gp.parse("Nick: hold Hurt Guy", M).steps[0].hold_week is None
    assert gp.parse("Nick: hold Hurt Guy, Late", M).steps[0].hold == ("Hurt Guy", "Late")


@pytest.mark.parametrize("text,why", [
    ("Nick: hold Late week 9", "A hold at week 9's window is priced with a claim for that week"),
    ("Nick: hold Late week 9; +Both Guy -Spare", "A hold at week 9's window is priced with a claim for that week"),
    ("Nick: hold Late week 9; +Both Guy -Spare claim week 10", "the claim joins week 10"),
    ("Nick: +Both Guy -Spare claim week 9; hold Late week 9", "put it first"),
])
def test_s8_grammar_refusals(text, why):
    with pytest.raises(gp.PriceRefused) as e:
        gp.parse(text, M)
    assert why in str(e.value)


def test_s8_the_hold_changes_the_claims_baseline_and_equals_the_engine_by_hand(late_league):
    """Without the hold, the week-3 claim's drop is the plan's activation drop (refused); with Late held in IL
    at week 3's window (il_keep: he is still out that Monday), the activation and its drop are gone and the
    claim is priced on that roster. The hold step is _hold_step on claim_inputs pointed at week 3; the claim is
    the same pricer on those inputs with the hold as their prior; the steps telescope to the whole plan."""
    inp = late_league
    assert inp.kind == av.CHAT and int(inp.horizon[0]) == 2
    with pytest.raises(gp.PriceRefused, match="activation step drops him at this window already"):
        _chat(inp, "Nick: +Wire 0 -Streak X claim week 3", checks=_ledger(3))
    res = _chat(inp, "Nick: hold Late week 3; +Wire 0 -Streak X claim week 3", checks=_ledger(3))
    h, c = res["steps"]
    assert (h["step"], h["kind"], h["how"], h["hold"], h["hold_week"]) == (1, "hold", "il_keep", ["Late"], 3)
    assert h["joins"] == inp.world.dates(3)[0].isoformat()
    assert h["activation"]["drops"] == ["Streak X"]                 # the plan's, before the hold
    assert (c["step"], c["kind"], c["budget_week"], c["joins_week"]) == (2, "claim", 2, 3)
    assert c["activation"] is None                                  # the hold took the activation away
    assert res["report_weeks"] == [3, 4] and res["horizon"]["claim_week"] == 3
    # by hand: the same functions
    ci = ag.claim_inputs(inp, "Nick", None, 3, 3, F.STASH_OPP, T4)
    act = av.activation_step(ci, "Nick")
    assert act["back"] == ["Late"] and act["drops"] == ["Streak X"]
    known = {3: {"Nick": {"il_place": [], "drop": [], "add": [], "il_activate": [], "il_keep": ["Late"]}}}
    S0 = av.Settings()
    r = av._measure(ci, "Nick", S0, av._price_base(ci, "Nick", S0), av._plan(ci, known))
    assert h["horizon"]["dwp"] == [round(x, 6) for x in r["dwp"]]
    held = _replace(ci, prior={"Nick": known})
    p = av.price(held, "Nick", [av.Move("Nick", "add_drop", "Wire 0", drop="Streak X")], S0)[0]
    assert c["horizon"]["dwp"] == [round(x, 6) for x in p.dwp]
    assert c["horizon"]["dpts"] == [round(x, 3) for x in p.dpts]
    # telescoping: hold + claim = the whole plan, week by week
    for w in res["report_weeks"]:
        total = next(x["dwp"] for x in res["total"]["weeks"] if x["week"] == w)
        assert total == pytest.approx(sum(next(x["dwp"] for x in s["weeks"] if x["week"] == w) for s in (h, c)),
                                      abs=1e-5)
    # the whole plan carries the hold: Late stays in IL at week 3's window
    P_all = av._plan(inp, res["_known"]["claim"])
    assert "Late" in P_all[3]["Nick"]["il"] and not P_all[3]["Nick"]["activated"]


def test_s8_a_move_now_then_a_later_hold_and_claim_telescope(late_league):
    inp = late_league
    res = _chat(inp, "Nick: hold Late week 3; +Wire 1 -Bench 0; +Wire 0 -Streak X claim week 3", checks=_ledger(3))
    a, h, c = res["steps"]
    assert [s["kind"] for s in (a, h, c)] == ["chat", "hold", "claim"]
    assert [s["step"] for s in (a, h, c)] == [1, 2, 3]
    assert res["report_weeks"] == [2, 3, 4]
    for w in res["report_weeks"]:
        total = next(x["dwp"] for x in res["total"]["weeks"] if x["week"] == w)
        assert total == pytest.approx(sum(next(x["dwp"] for x in s["weeks"] if x["week"] == w)
                                          for s in (a, h, c)), abs=1e-5)
    assert next(x for x in h["weeks"] if x["week"] == 2)["changes"] is False      # before week 3: unchanged


def test_s8_a_returner_back_by_the_window_is_refused_rule_3():
    """Late back on week 2's Saturday (the flip fixture): at week 3's window he is healthy, so holding him in
    IL there blocks every move of Nick's at that window (rule 3) -- the week-3 claim would carry (rule 16)."""
    inp = F.flip_inputs(F.flip_fixture())
    with pytest.raises(gp.PriceRefused) as e:
        _chat(inp, "Nick: hold Late week 3; +Wire 0 -P2 claim week 3", checks=_ledger(3))
    msg = str(e.value)
    assert "Late: back by week 3's window" in msg and "(rule 3)" in msg and "(rule 16)" in msg
    assert "dropping Streak X, so the claim needs another drop" in msg


@pytest.mark.parametrize("text,why", [
    ("Nick: hold Streak X week 3; +Wire 0 -P2 claim week 3", "IL slots at week 3's window"),
    ("Nick: hold Late week 3; +Wire 0 -P2 claim", "has no claim joining a later Monday"),
])
def test_s8_refusals_on_a_chat_horizon(late_league, text, why):
    with pytest.raises(gp.PriceRefused) as e:
        _chat(late_league, text, checks=_ledger(3))
    assert why in str(e.value)


def test_s8_a_player_not_back_by_the_window_has_nothing_to_hold(chat_league):
    with pytest.raises(gp.PriceRefused, match="does not activate him at week 3's window, so there is nothing to hold"):
        _chat(chat_league, "Nick: hold Long A week 3; +Wire 0 -Spare claim week 3", checks=_ledger(3))


def test_s8_a_hold_week_that_is_this_window_is_refused_on_a_monday_horizon(league):
    _fx, inp = league
    with pytest.raises(gp.PriceRefused, match="week 1's window is this one: write `hold Late`"):
        _price(inp, "Nick: hold Late week 1; +Stash Guy -Spare claim", checks=_ledger(3))


def test_s8_the_text_names_the_holds_monday(late_league):
    inp = late_league
    res = _chat(inp, "Nick: hold Late week 3; +Wire 0 -Streak X claim week 3", checks=_ledger(3))
    txt = gp.summary_text(res)
    mon = f"{inp.world.dates(3)[0]:%a %m-%d}"
    assert f"Step 1: hold Late in IL at {mon} (week 3)" in txt
    assert "adds count in week" not in txt and "uses a week-2 add" in txt
    assert "The weeks, doing nothing → only this request" in txt                 # GG1 (Nick 12-30)


# ---------------------------------------------------------------- S8 job 3 (12-04): the card's odds = the steps' sum

def test_s8j3_a_later_claims_card_odds_are_its_steps_and_advices(league):
    """A claim joining a later Monday: the whole plan's title odds are the claim step's own (claim_inputs'
    simulated weeks, Advice's claim number); the run-horizon measure stays as a diagnostic."""
    _fx, inp = league
    res = _price(inp, "Nick: +Stash Guy -Spare claim week 3", checks=_ledger(3))
    s, t = res["steps"][0], res["total"]
    assert t["odds"] == gp.steps_odds(res["steps"]) == {k: s["odds"][k] for k in ("title", "playoff")}
    assert "odds_run_horizon" in t
    ci = ag.claim_inputs(inp, "Nick", None, 3, 3, F.OPP, TIES)
    p = av.price(ci, "Nick", [av.Move("Nick", "add_drop", "Stash Guy", drop="Spare")], av.Settings())[0]
    assert t["odds"]["title"] == pytest.approx(p.title_odds(inp.drop_config, True), abs=EPS)


def test_s8j3_a_mixed_requests_card_odds_add_up(league):
    """A move now and a later claim: the card's title and Playoff Champion odds are the sum of the steps'."""
    _fx, inp = league
    res = _price(inp, "Nick: +Both Guy -Bench 1; +Stash Guy -Spare claim week 3", checks=_ledger(3))
    a, b = res["steps"]
    for k in ("title", "playoff"):
        if a["odds"][k] is None:
            assert res["total"]["odds"][k] is None
        else:
            assert res["total"]["odds"][k] == pytest.approx(a["odds"][k] + b["odds"][k], abs=2e-6)


def test_s8j3_a_move_now_only_request_is_unchanged(league):
    """No later claim: the total is the run-horizon measure, as before (no odds_run_horizon key)."""
    _fx, inp = league
    res = _price(inp, "Nick: +Both Guy -Bench 1")
    assert "odds_run_horizon" not in res["total"]


def test_s8j3_steps_odds_skips_a_hold_that_changes_nothing_and_keeps_none():
    hold0 = {"kind": "hold", "odds": None}
    a = {"kind": "monday", "odds": {"title": 0.01, "playoff": -0.002}}
    b = {"kind": "claim", "odds": {"title": 0.02, "playoff": None}}
    assert gp.steps_odds([hold0, a]) == {"title": 0.01, "playoff": -0.002}
    assert gp.steps_odds([a, b]) == {"title": 0.03, "playoff": None}
