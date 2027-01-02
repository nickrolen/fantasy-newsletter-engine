"""AR3: price an injured free agent's stash as what it really is
(claude/HANDOFF_AR3_STASH_PRICING_2026-12-01.md; Nick 12-01). The honest stash
("+X to IL", no drop) when an IL slot is open at the window, the drop-paired
stash only when none is, the row that says what each is, gm_price's form for
it, and s.2.1's decomposition on the fixture. Made-up players only
(tests/advice_goals_fixture.py's Durant shape, its stash variant)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import advice_goals_fixture as GF                       # noqa: E402
from modules import advice_goals as ag                  # noqa: E402
from modules import advice_live as al                   # noqa: E402
from modules import advice_v2 as av                     # noqa: E402
from modules import gm_price as gp                      # noqa: E402
from modules import roster_plan                         # noqa: E402
from modules.data_loader import MANAGERS                # noqa: E402
from modules.hub_v2 import advice_page as ap            # noqa: E402

ST = av.Settings()
M = list(MANAGERS)
TIES = {(m, w): 0.5 for m in GF.OPP for w in GF.OPP[m]}
TITLE = ag.TitleScreen(finalists=20, drops=10, adds=25, reprice_top=6, reprice_sims=2000, reprice_long_sims=400,
                       stash=3)


def _league(**kw):
    fx = GF.durant_fixture(stash=True, **kw)
    return fx, GF.durant_inputs(fx)


def _screen(inp):
    pv = av.title_point_values(inp, "Nick")
    return av.candidate_moves(inp, "Nick", ST, per_point=pv, drops_n=10, adds_n=25, stash_n=3)


def _plan_with(inp, mo, fu=None):
    w1, w2 = inp.horizon
    return av._plan(inp, av.known_for(mo, w1, fu, w2, step=av.activation_step(inp, "Nick")))


STASH = av.Move("Nick", "il_stash", "Hurt Star")


# =============================================================================
# 1. the honest stash is generated when a slot is open, and only then
# =============================================================================

def test_a_no_drop_stash_is_generated_and_priced_when_an_il_slot_is_open():
    _fx, inp = _league()
    assert av.il_open_at_window(inp, "Nick") and av.stash_eligible(inp, "Hurt Star")
    hurt = [m for m in _screen(inp) if m.add == "Hurt Star"]
    assert [(m.kind, m.drop, m.to_il) for m in hurt] == [("il_stash", None, None)]   # no drop-paired version
    assert "Hurt Star" in {m.add for m in ag.title_finalists(inp, "Nick", ST, TITLE)}
    p = av.price(inp, "Nick", [STASH], ST)[0]
    assert p.back_week == 3 and p.standin_week is None and p.followup_drop is None
    assert p.title_odds(inp.drop_config, True) > 0                    # six 45-FPPG games in week 3
    # the plan: straight into the open slot at the window, the active 15 untouched, no stand-in
    P0, P = av._plan(inp), _plan_with(inp, STASH)
    for w in (1, 2):
        assert "Hurt Star" in P[w]["Nick"]["il"]
        assert sorted(P[w]["Nick"]["active"]) == sorted(P0[w]["Nick"]["active"])
        assert not P[w]["Nick"]["added"]
    assert "Hurt Star" in P[3]["Nick"]["active"]
    assert STASH.describe() == "add Hurt Star to IL (no drop)"


def test_no_open_slot_keeps_the_drop_paired_stash_and_no_stash_move():
    _fx, inp = _league(il_full=True)
    assert not av.il_open_at_window(inp, "Nick")
    hurt = [m for m in _screen(inp) if m.add == "Hurt Star"]
    assert hurt and all(m.kind == "add_drop" for m in hurt) and len({m.drop for m in hurt}) == 10


def test_an_il_ineligible_add_gets_no_stash():
    # his entry has him out at the window, but a Monday move's IL eligibility is his Yahoo tag now (rule 2)
    _fx, inp = _league(stash_status="HEALTHY")
    assert av._out_at_window(inp, "Hurt Star") and not av.stash_eligible(inp, "Hurt Star")
    hurt = [m for m in _screen(inp) if m.add == "Hurt Star"]
    assert hurt and all(m.kind == "add_drop" for m in hurt)


def test_a_chat_moves_eligibility_is_the_plans_rule_on_the_joining_monday():
    _fx, inp = _league()
    chat = NS(kind=av.CHAT, horizon=(2, 3), projection=inp.projection, statuses=inp.statuses)
    assert av.stash_eligible(chat, "Hurt Star")                       # his entry: out all of week 2
    late = NS(kind=av.CHAT, horizon=(3, None), projection=inp.projection, statuses=inp.statuses)
    assert not av.stash_eligible(late, "Hurt Star")                   # back for week 3: not out that week


def test_a_claim_he_asks_for_needs_the_tag_only_and_advice_stays_stricter():
    """IL2 (Nick, 2027-01-01). gm_price's two checks: a tagged player whose entry doesn't cover the joining week."""
    base = dict(kind=av.CHAT, horizon=(3, None), locked={}, managers={"Nick": NS(il_capacity=2)})
    for tag in ("O", "Q", "D", "OFS"):
        cur = NS(statuses={"Hurt Star": tag}, status=lambda n, t=tag: t, projection=_league()[1].projection, **base)
        assert not av.stash_eligible(cur, "Hurt Star")               # what Advice would suggest: still out by then
        assert gp._resolve_stash(cur, "Nick", "Hurt Star", [], ["A"], None, window="11-09", chat=True).kind == "il_stash"
    cur.statuses["Hurt Star"] = "HEALTHY"
    with pytest.raises(gp.PriceRefused, match="he needs an O, OFS, Q or D tag now, or an injury entry"):
        gp._resolve_stash(cur, "Nick", "Hurt Star", [], ["A"], None, window="11-09", chat=True)


# =============================================================================
# 2. the honest stash changes nothing before his return
# =============================================================================

def test_the_no_drop_stash_changes_no_week_before_his_return():
    _fx, inp = _league()
    p = av.price(inp, "Nick", [STASH], ST)[0]
    assert p.dwp == (0.0, 0.0) and p.dpts == (0.0, 0.0) and p.dstarts == (0.0, 0.0)
    weeks = [1, 2, 3]
    opp = {w: GF.OPP["Nick"][w] for w in weeks}
    ties = {w: 0.5 for w in weeks}
    base = ag.plan_weeks(inp, "Nick", av._plan(inp), weeks, ST, opp, ties)
    after = ag.plan_weeks(inp, "Nick", _plan_with(inp, STASH), weeks, ST, opp, ties)
    g, se, pts = ag.gain(after, base, [1, 2])
    assert g == 0.0 and pts == 0.0                                   # the same rosters, the same draws
    assert after[3].pts > base[3].pts                                 # his own games, once back


# =============================================================================
# 3. the rows say what each stash is
# =============================================================================

def test_the_drop_paired_stashs_row_names_the_later_pickup():
    _fx, inp = _league()
    mo = av.Move("Nick", "add_drop", "Hurt Star", drop="Filler 0")
    p = av.price(inp, "Nick", [mo], ST)[0]
    assert p.standin_week == 1 and p.back_week == 3                   # the plan's stand-in joins at the window
    d = al._move_dict(p, 0.0, inp, NS(weeks=inp.horizon), inp.drop_config)
    assert d["standin_week"] == 1
    note = ap.stash_note(d)
    assert note.startswith("drops Filler 0; a free agent fills his spot")
    assert "uses an add" in note
    s = av.price(inp, "Nick", [STASH], ST)[0]
    ds = al._move_dict(s, 0.0, inp, NS(weeks=inp.horizon), inp.drop_config)
    assert ap.stash_note(ds) == "to IL · no drop · back Week 3"
    assert al.move_text(ds) == "Add Hurt Star straight into an open IL slot (no drop)"
    assert ap._mv(ds) == {"add": "Hurt Star", "drop": None, "to_il": "Hurt Star"}     # the grid: in, then IL
    # any other move: no note
    other = al._move_dict(av.price(inp, "Nick", [av.Move("Nick", "add_drop", "Wire 0", drop="Filler 0")], ST)[0],
                          0.0, inp, NS(weeks=inp.horizon), inp.drop_config)
    assert other["standin_week"] is None and ap.stash_note(other) == ""


# =============================================================================
# 4. gm_price: "+X to IL"
# =============================================================================

def _price(inp, text):
    return gp.price_request(inp, gp.parse(text, M), opponents=GF.OPP, ties=TIES)


@pytest.mark.parametrize("text", ["Nick: +Hurt Star to IL", "Nick: +Hurt Star to IL claim",
                                  "Nick: +Hurt Star to IL; weeks 1-3"])
def test_the_to_il_form_parses_and_round_trips(text):
    r = gp.parse(text, M)
    assert r.steps[0].stash and r.steps[0].drop is None and r.steps[0].to_il is None
    assert gp.format_request(r) == text and gp.parse(gp.format_request(r), M) == r


def test_the_to_il_form_prices_as_the_engines_stash():
    _fx, inp = _league()
    res = _price(inp, "Nick: +Hurt Star to IL; weeks 1-3")
    s = res["steps"][0]
    assert s["move"]["kind"] == "il_stash" and s["move"]["drop"] is None and s["back_week"] == 3
    p = av.price(inp, "Nick", [STASH], ST)[0]
    assert s["odds"]["title"] == pytest.approx(p.dT_rs / inp.drop_config.rs_weight, abs=1e-6)
    assert [w["dwp"] for w in s["weeks"][:2]] == [0.0, 0.0]
    txt = gp.summary_text(res)
    assert "add Hurt Star to IL (no drop)" in txt and "To IL · no drop · back week 3" in txt


def test_the_to_il_form_refuses_with_no_open_slot_or_an_ineligible_add():
    _fx, full = _league(il_full=True)
    with pytest.raises(gp.PriceRefused, match="no IL slot open"):
        _price(full, "Nick: +Hurt Star to IL")
    _fx, healthy = _league(stash_status="HEALTHY")
    with pytest.raises(gp.PriceRefused, match="not IL-eligible"):
        _price(healthy, "Nick: +Hurt Star to IL")
    _fx, inp = _league()
    with pytest.raises(gp.PriceRefused, match="not IL-eligible"):
        _price(inp, "Nick: +Wire 0 to IL")                             # healthy: no IL slot for him


def test_naming_the_add_twice_still_refuses_and_points_to_the_new_form():
    with pytest.raises(gp.PriceRefused, match=r"named twice.*`\+Hurt Star to IL`"):
        gp.parse("Nick: +Hurt Star IL+Hurt Star", M)


def test_the_drop_paired_stash_says_so_in_the_price_text():
    _fx, inp = _league()
    txt = gp.summary_text(_price(inp, "Nick: +Hurt Star -Filler 0"))
    assert "his spot is filled by a replacement-level pickup (week 1, uses an add)" in txt


# =============================================================================
# 5. s.2.1's decomposition, on the fixture
# =============================================================================

def test_the_drop_paired_stashs_early_weeks_are_the_stand_in_against_the_drop():
    """The real case (12-01: +Chet -Smith, weeks 9-10 up 2-3 points of win chance
    while Chet is out): the move's weeks before his return differ from the
    plan without it by ONE swap -- the drop out, a replacement-level stand-in
    in, on the IL'd add's NBA team (roster_plan.standin: "the injured player
    he covers") -- so their change is the stand-in's games and level against
    the drop's. Here the stand-in inherits Hurt Star's six games a week, the
    drop has one: the weeks before his return go UP on a player the move
    never names. The honest stash has no such swap (above: zero)."""
    _fx, inp = _league()
    mo = av.Move("Nick", "add_drop", "Hurt Star", drop="Filler 0")
    P0, P = av._plan(inp), _plan_with(inp, mo)
    stand = av.PlanSpec.standins(P)
    hurt = inp.projection("Hurt Star")
    for w in (1, 2):
        a, b = set(P[w]["Nick"]["active"]), set(P0[w]["Nick"]["active"])
        (si,) = a - b
        assert b - a == {"Filler 0"} and si.startswith("Replacement for Hurt Star (")
        assert stand[si].nba_team == hurt.nba_team and stand[si].nba_team != inp.projection("Filler 0").nba_team
        assert "Hurt Star" in P[w]["Nick"]["il"]
    p = av.price(inp, "Nick", [mo], ST)[0]
    assert p.dpts[0] > 0 and p.dpts[1] > 0                           # the stand-in's games, not Hurt Star's
    # the same weeks' points are exactly the two rosters' (the decomposition is complete)
    for k, w in enumerate((1, 2)):
        a = av._scores(inp, "Nick", *av.plan_roster(P, "Nick", w), w, ST)[0].mean()
        b = av._scores(inp, "Nick", *av.plan_roster(P0, "Nick", w), w, ST)[0].mean()
        assert p.dpts[k] == pytest.approx(a - b)
    assert roster_plan.standin.__doc__ and "injured player he covers" in roster_plan.standin.__doc__


# =============================================================================
# 6. the plumbing: the known-move encoding and the plan
# =============================================================================

def test_the_stash_encoding_adds_him_straight_into_il_after_the_activations():
    k = av.known_for(STASH, 1)
    assert k == {1: {"Nick": {"il_place": [], "drop": [], "add": [], "il_activate": [], "add_il": ["Hurt Star"]}}}
    assert av.merge_known(k, {1: {"Nick": {"add_il": ["X"]}}})[1]["Nick"]["add_il"] == ["Hurt Star", "X"]
    with pytest.raises(ValueError, match="no drop"):
        av.known_for(av.Move("Nick", "il_stash", "Hurt Star", drop="Filler 0"), 1)
    # roster_plan: over the IL slots raises; a player already on the roster raises
    _fx, full = _league(il_full=True)
    with pytest.raises(ValueError, match="IL slots"):
        full.plan.plan(k)


def test_a_stash_step_applies_with_him_in_il():
    fx = GF.durant_fixture(stash=True)
    inp = GF.durant_inputs(fx, nick_adds=2)
    p = av.price(inp, "Nick", [STASH], ST)[0]
    nxt = av.apply_step(inp, "Nick", p, first=True)
    st = nxt.managers["Nick"]
    assert "Hurt Star" in st.il and "Hurt Star" not in st.active and st.adds_left == 1
    assert "Hurt Star" in nxt.locked["Nick"] and "Hurt Star" not in nxt.pool


# =============================================================================
# 7. the hub's rows (Market > Advice, the AR1 fixture's synthetic league)
# =============================================================================

def test_the_hub_rows_say_what_each_stash_is():
    import test_ar1_advice_redesign as AR1

    def mutate(adv):
        opts = adv["goals"]["managers"]["Marcus"]["ros"]["options"]
        opts[0].update(kind="il_stash", drop=None, to_il=None, back_week=12, standin_week=None)
        opts[1].update(standin_week=8)
    tv = AR1._view(mutate)["teams"]["Marcus"]
    rows = tv["panes"]["ros"]["rows"]
    assert "to IL · no drop · back Week 12" in rows[0]["why"]
    assert not any(x["sign"] == ap.MINUS for x in rows[0]["lines"])           # no drop line
    assert tv["moves"][rows[0]["id"]]["head"].split(" · ")[0].endswith("(to IL)")
    drop = rows[1]["lines"][-1]["name"]
    assert f"drops {drop}; a free agent fills his spot (Week 8, uses an add)" in rows[1]["why"]
    plain = AR1._view()["teams"]["Marcus"]["panes"]["ros"]["rows"]
    assert all("replacement-level" not in r["why"] and "no drop" not in r["why"] for r in plain)


# =============================================================================
# 7. AR3 follow-up (12-01): every goal and the union price the honest stash
# =============================================================================

PAIRED = av.Move("Nick", "add_drop", "Hurt Star", drop="Filler 0")


def test_honest_stash_turns_a_drop_paired_stash_into_the_one_il_stash():
    _fx, inp = _league()
    other = av.Move("Nick", "add_drop", "Wire 0", drop="Filler 1")
    out = av.honest_stash(inp, "Nick", [PAIRED, other, av.Move("Nick", "add_drop", "Hurt Star", drop="Filler 2"),
                                        STASH])
    assert [(m.kind, m.add, m.drop) for m in out] == [("il_stash", "Hurt Star", None), ("add_drop", "Wire 0", "Filler 1")]
    # no slot open: unchanged
    _fx, full = _league(il_full=True)
    assert av.honest_stash(full, "Nick", [PAIRED, other]) == [PAIRED, other]
    # not IL-eligible at the window (a Monday move, healthy tag): unchanged
    _fx, healthy = _league(stash_status="HEALTHY")
    assert av.honest_stash(healthy, "Nick", [PAIRED]) == [PAIRED]


@pytest.mark.slow
def test_a_goal_prices_a_union_drop_paired_stash_as_the_il_stash():
    """The 12-01 nightly: Wk 13-15's drop-paired "+Chet -X" reached Rest of
    season through AR2's union and outranked "+Chet to IL" on its free stand-in."""
    fx, inp = _league()
    gw = ag.Goal("next", "Wk 1", "", (1,), ag.NEAR, "wins")
    opp, ties = GF.opponents()
    for goal in (gw, {g.key: g for g in ag.goals_for(1, fx.week_dates(), GF.CFG)}["ros"]):
        gps = ag.price_goal(inp, "Nick", goal, ST, opp, ties, extra=[PAIRED], title=TITLE)
        hurt = [(g.priced.move.kind, g.priced.move.drop) for g in gps if g.priced.move.add == "Hurt Star"]
        assert hurt == [("il_stash", None)], (goal.key, hurt)
