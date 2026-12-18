"""MN1 (claude/HANDOFF_MN1_ADVICE_MOVES_NOW_2026-12-10.md; Nick, 12-10: "We could
just ONLY suggest moves for whatever the current week and move budget is. Then,
if a guy is out of moves, he doesnt get moves advised to him at all? ... on monday
last week (the first day of week 7), while the window was open, it should have
shown week 7, 8, and 9, but then when the window closed ... week 8, 9 and 10").

  1. every chip ranks the moves made now; no claim weeks (the GM keeps its own)
  2. the grid starts at the first week a move made now can change
  3. the independent recount (BN1's pattern): Wk N+2, a far week and the
     multi-week chip, each option's win chance, points and starts recomputed
     from simulate_week_matrix on hand-built rosters -- never the goal pricer
  4. the why line never says "same starts" when the engine's starts differ
  5. out of adds: no add/drop advice on any chip; the IL decisions still show

Synthetic leagues only (made-up names)."""

from datetime import date, datetime, timedelta
import inspect
from zoneinfo import ZoneInfo

import numpy as np
import pytest

import advice_goals_fixture as GF
from modules import advice_goals as ag, advice_live as al, advice_v2 as av

PT = ZoneInfo("America/Los_Angeles")
RULES = ag.NoiseRules(2.0, 0.01, 0.01, 0.005)
NO_ADDS_LINE = "No adds left this week · your next adds come with Mon 12-14’s window"


def _league_weeks():
    """The real calendar's shape: week 7 is 14 days (11-30 .. 12-13)."""
    wk = {6: [date(2026, 11, 23) + timedelta(days=i) for i in range(7)],
          7: [date(2026, 11, 30) + timedelta(days=i) for i in range(14)]}
    for w in range(8, 16):
        d0 = date(2026, 12, 14) + timedelta(days=7 * (w - 8))
        wk[w] = [d0 + timedelta(days=i) for i in range(7)]
    return wk


# =============================================================================
# 1. the goals: moves made now, no claim weeks
# =============================================================================

def test_every_single_week_is_a_move_made_now_and_wk_n_plus_1_and_2_are_public():
    from modules.data_loader import _LEAGUE_CONFIG as cfg
    goals = {g.key: g for g in ag.goals_for(8, _league_weeks())}
    assert not hasattr(goals["week:9"], "claim")
    assert goals["week:9"].in_grid and goals["week:10"].in_grid and not goals["week:11"].in_grid
    shown = {k for k, g in goals.items() if ag.public(g, cfg)}
    assert {"balanced", "next", "week:9", "week:10", "next2", "next3", "ros"} <= shown
    assert "week:11" not in shown                                          # far_public stays false


def test_the_retired_claim_pricing_is_gone_from_advice_and_kept_for_the_gm():
    for name in ("plan_claim", "compare_claim", "claim_weeks_public"):
        assert not hasattr(ag, name), name
    for name in ("claim_head", "claim_intro", "claim_adds_text", "claim_risk_text", "claim_adds_left"):
        assert not hasattr(al, name), name
    sig = inspect.signature(ag.price_all).parameters
    assert "claim_adds" not in sig and "claim_move_dict" not in sig
    # the GM keeps "claim week N" (decision 5): its pricer and window stay
    from modules import gm_price
    src = inspect.getsource(gm_price)
    assert callable(ag.claim_inputs) and ag.CLAIM_WEEKS == 2 and "ag.claim_inputs(" in src
    from modules.data_loader import _LEAGUE_CONFIG as cfg
    assert "claim_weeks_public" not in cfg["advice"]["goals"]
    assert not any(k.startswith("claim:") for k in cfg["advice"]["packages"]["goals"])
    assert set(cfg["advice"]["packages"]["goals"]) <= set(ag.PACKAGE_GOAL_KEYS)


def test_the_rounds_are_in_reach_while_their_first_week_is_a_grid_week():
    wk = _league_weeks()
    semis = ag.Goal("semis", "Semifinals", "", (16, 17, 18), ag.NIGHTLY, "semifinal")
    assert ag.in_reach(semis, 13) is None                                  # week 16 is first + 3
    for first in (14, 15, 16):
        assert ag.in_reach(semis, first) is semis                          # priced as moves made now
    assert ag.in_reach(semis, 17) is None
    assert set(ag.grid_weeks(14, {**wk, 16: [], 17: []})) == {14, 15, 16}


# =============================================================================
# 2. the grid: the first week a move made now can change
# =============================================================================

@pytest.mark.parametrize("now,week,close,first,grid", [
    (datetime(2026, 11, 30, 10, 0, tzinfo=PT), 7, datetime(2026, 11, 30, 19, 25, tzinfo=PT), 7, (7, 8, 9)),
    (datetime(2026, 11, 30, 20, 0, tzinfo=PT), 7, datetime(2026, 11, 30, 19, 25, tzinfo=PT), 8, (8, 9, 10)),
    (datetime(2026, 12, 7, 10, 0, tzinfo=PT), 7, datetime(2026, 11, 30, 19, 25, tzinfo=PT), 8, (8, 9, 10)),
    (datetime(2026, 12, 10, 20, 30, tzinfo=PT), 7, datetime(2026, 11, 30, 19, 25, tzinfo=PT), 8, (8, 9, 10)),
    (datetime(2026, 12, 14, 10, 0, tzinfo=PT), 8, datetime(2026, 12, 14, 19, 25, tzinfo=PT), 8, (8, 9, 10)),
    (datetime(2026, 12, 14, 20, 0, tzinfo=PT), 8, datetime(2026, 12, 14, 19, 25, tzinfo=PT), 9, (9, 10, 11)),
])
def test_the_grid_follows_the_horizon_both_sides_of_a_close(now, week, close, first, grid):
    """Nick's own example: Mon 11-30 open -> 7, 8, 9 (week 7 once, 14 days);
    closed -> 8, 9, 10; Mon 12-07 is no window in the 14-day week; Thu 12-10
    -> 8, 9, 10; the next window Monday both sides of its close."""
    wk = _league_weeks()
    hz = av.horizon_for(now, week, wk, close)
    assert hz.weeks[0] == first
    assert ag.grid_weeks(hz.weeks[0], wk) == grid


def _ar1_view(mutate=None, today=None, now=None):
    import test_ar1_advice_redesign as T
    return T._view(mutate, today=today, now=now)


def test_the_page_grid_on_a_window_monday_before_and_after_the_close():
    import hub_ar1_fixture as AR
    before = _ar1_view(today=AR.MONDAY, now=datetime(2026, 11, 30, 19, 0, tzinfo=PT))["teams"]["Marcus"]
    after = _ar1_view(today=AR.MONDAY, now=datetime(2026, 11, 30, 19, 30, tzinfo=PT))["teams"]["Marcus"]
    assert [int(w["w"]) for w in before["grid"]] == [7, 8, 9]
    w7 = before["grid"][0]
    assert len(w7["cells"]) == 14                                          # the 14-day week, whole
    assert [int(w["w"]) for w in after["grid"]] == [8, 9, 10]
    # every move entry's grid is the page's weeks
    for mv in before["moves"].values():
        if mv["grid"]:
            assert [int(w["w"]) for w in mv["grid"]] == [7, 8, 9]
    tv = _ar1_view()["teams"]["Marcus"]                                    # Wed 12-02: a chat horizon
    assert [int(w["w"]) for w in tv["grid"]] == [8, 9, 10]
    assert all(r["label"] != "win % Wk 7" for p in tv["panes"].values() for r in p["rows"])


# =============================================================================
# 3. the independent recount
# =============================================================================

def _six():
    import test_ab1_advice_batch as AB
    fx = AB._six_week_fixture()
    named = {m: {w: GF.OPP[m][min(w, 3)] for w in range(1, 7)} for m in GF.OPP}
    inp = fx.inputs(horizon=(1, 2), opponents=named, balance=True,
                    adds={"Nick": 1, "Hayden": 0, "Benton": 0, "Garrett": 0})
    return AB, fx, named, inp


@pytest.mark.slow
def test_each_chip_kinds_option_recounted_by_hand():
    """Wk N+2 (week 3), a far week (week 5) and the multi-week chip (weeks
    1-3): option 1's win chance, points and starts in each of its weeks, and
    its grid weeks, recomputed from simulate_week_matrix on the plan's roster
    as it stands with the move applied by hand, against each week's
    opponent's roster."""
    AB, fx, named, inp = _six()
    grid = (1, 2, 3)
    adv = {m: type("A", (), {"plan": av.plan_for(inp, m, AB.FAST, av.RECOMMENDED, max_steps=1)})()
           for m in inp.managers}
    goals = [ag.Goal("week:3", "Wk 3", "", (3,), ag.NIGHTLY, "wins", in_grid=True),
             ag.Goal("week:5", "Wk 5", "", (5,), ag.NIGHTLY, "wins"),
             ag.Goal("next3", "Wks 1–3", "", (1, 2, 3), ag.NEAR, "wins")]
    md = lambda p: {"add": p.move.add, "drop": p.move.drop, "kind": p.move.kind,  # noqa: E731
                    "followup_drop": p.followup_drop}
    ties = {(m, w): 0.5 for m in named for w in range(1, 7)}
    res = ag.price_all(inp, adv, goals, AB.FAST, named, ties, RULES, md, max_steps=1, grid=grid, options_n=3,
                       union=False)["Nick"]
    assert av.activation_step(inp, "Nick") is None
    P0 = av._plan(inp)
    checked = 0
    for g in goals:
        e = res[g.key]
        assert "error" not in e, e
        d = next(x for x in e["options"] if x["kind"] == "add_drop" and x["drop"] and not x["followup_drop"])
        tot_w, tot_p = 0.0, 0.0
        for w in sorted(set(g.weeks) | set(grid)):
            base, il = av.plan_roster(P0, "Nick", w)
            moved = [n for n in base if n != d["drop"]] + [d["add"]]
            a, ag_ = AB._draws(inp, "Nick", moved, list(il), w)
            b, bg_ = AB._draws(inp, "Nick", list(base), list(il), w)
            o = named["Nick"][w]
            ob, oil = av.plan_roster(P0, o, w)
            osc, _ = AB._draws(inp, o, list(ob), list(oil), w)
            dwp = AB._p_win(a, osc) - AB._p_win(b, osc)
            dpts, dst = float(np.mean(a - b)), float(np.mean(ag_ - bg_))
            if w in grid:
                assert d["dwp_grid"][str(w)] == pytest.approx(dwp, abs=2e-6), (g.key, w)
                assert d["dpts_grid"][str(w)] == pytest.approx(dpts, abs=2e-3), (g.key, w)
                assert d["dstarts_grid"][str(w)] == pytest.approx(dst, abs=2e-3), (g.key, w)
            if w in g.weeks:
                assert d["dstarts_weeks"][str(w)] == pytest.approx(dst, abs=2e-3), (g.key, w)
                tot_w += dwp
                tot_p += dpts
        assert d["target"] == pytest.approx(tot_w, abs=5e-6), g.key            # the chip's own number
        assert d["target_pts"] == pytest.approx(tot_p, abs=5e-3), g.key
        checked += 1
    assert checked == 3


# =============================================================================
# 4. the why line
# =============================================================================

def test_the_why_line_never_says_same_starts_when_the_engines_starts_differ():
    from modules.hub_v2 import grid as gd
    # a week the grid doesn't show: nothing counted; the engine's +1.45 starts (Nick's week-10 case)
    assert gd.why_line([], noise=False, pts=52.0, starts=1.453, counted=False) == \
        "+1.5 expected starts, +52.0 proj points"
    # the days counted no change, but the engine's starts differ: the engine's
    flat = [{"d": date(2026, 12, 14), "delta": 0, "lost": 0, "pts": 0.0}]
    assert "same starts" not in gd.why_line(flat, noise=False, pts=20.0, starts=-0.6)
    # both agree: "same starts" is true
    assert gd.why_line(flat, noise=False, pts=20.0, starts=0.02) == "same starts, +20.0 proj points"
    # nothing counted and the engine's starts unknown: the points alone, never "same starts"
    assert gd.why_line([], noise=False, pts=20.0, starts=None, counted=False) == "+20.0 proj points"


def test_the_page_never_says_same_starts_against_the_engine():
    def far(adv):
        g = adv["goals"]
        g["goals"].append({"key": "week:12", "chip": "Wk 12", "weeks": [12], "target": "wins", "near": False,
                           "in_grid": False, "public": True})
        m = g["managers"]["Marcus"]
        base = dict(m["week:9"]["options"][0])
        m["week:12"] = {"key": "week:12", "vs_balanced": "different", "closest": None,
                        "texts": {"as_of": "As of 12:04 AM."},
                        "options": [dict(base, rank=1, target=0.04, target_pts=30.0, dstarts_weeks={"12": 1.453})],
                        "plan": []}
        for o in m["week:9"]["options"]:
            o["dstarts_weeks"] = {"9": 1.453}
        for x in ("Tyler", "Dana", "Jordan"):
            g["managers"][x]["week:12"] = {"key": "week:12", "vs_balanced": "noise", "options": [], "plan": []}
    tv = _ar1_view(far)["teams"]["Marcus"]
    r12 = tv["panes"]["week:12"]["rows"][0]
    assert "same starts" not in r12["why"] and r12["why"].endswith("+1.5 expected starts, +30.0 proj points")
    r9 = tv["panes"]["week:9"]["rows"][0]
    assert "same starts" not in r9["why"]


# =============================================================================
# 5. out of adds
# =============================================================================

def test_out_of_adds_no_goal_advises_a_move_in_the_engine():
    fx = GF.fixture()
    inp = GF.inputs(fx, 1)                                                 # Hayden: no adds
    goals = {g.key: g for g in ag.goals_for(1, fx.week_dates(), GF.CFG)}
    opp, ties = GF.opponents("Hayden")
    for key in ("next", "next3", "week:2", "week:3", "ros"):
        gp = ag.plan_goal(inp, "Hayden", goals[key], av.Settings(), opp, ties, options_n=3)
        assert gp.stop == "no_adds" and not gp.steps and not gp.options, key


def test_no_adds_text_comes_from_the_calendar():
    wk = _league_weeks()
    assert al.no_adds_text(7, al.first_day_of(wk)) == NO_ADDS_LINE
    assert al.no_adds_text(8, al.first_day_of(wk)) == \
        "No adds left this week · your next adds come with Mon 12-21’s window"
    assert al.no_adds_text(15, al.first_day_of(wk)) == "No adds left this week · no window is left this season"


def test_out_of_adds_the_page_shows_the_line_and_the_il_decisions_still_show():
    from modules.hub_v2.text import hub_words
    shown = hub_words(NO_ADDS_LINE)                                          # R4a: the hub's date form
    assert shown.endswith("Mon Dec 14’s window")
    tv = _ar1_view()["teams"]["Jordan"]
    for p in tv["panes"].values():
        assert p["stop"] == shown and not p["rows"] and not p.get("packs")

    def act(adv):
        adv["managers"]["Jordan"]["activation"] = {"back": [], "drops": [], "text": "Activate Some Returner from IL."}
    tv = _ar1_view(act)["teams"]["Jordan"]
    for p in tv["panes"].values():                                          # the activation uses no add
        assert p["pre"] == "First: Activate Some Returner from IL." and p["stop"] == shown

    def hold(adv):
        m = adv["managers"]["Jordan"]
        m["il_choice"] = {"choice": "hold"}
        m["hold"] = {"back": ["Some Returner"], "week": 7, "next_week": 8, "next_day": "2026-12-14",
                     "texts": {"numbers": "Against activating him now: Wk 8 −1.0%."}}
    tv = _ar1_view(hold)["teams"]["Jordan"]
    assert "Keep Some Returner in IL" in tv["panes"]["balanced"]["stop"]  # the hold still shows
    assert all(p["stop"] for p in tv["panes"].values())
