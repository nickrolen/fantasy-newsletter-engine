"""AR1 (claude/HANDOFF_AR1_ADVICE_REDESIGN_2026-11-29.md + the 11-30 addendum):
the top 3 moves per goal, every move's win chance in the grid's 3 weeks, the
screen's cut, the grid (one component, starts, the positional mark) and the
redesigned Market > Advice. Synthetic leagues only (made-up names)."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pytest

import advice_goals_fixture as GF
from modules import advice_goals as ag, advice_v2 as av, advice_live as al

ST = av.Settings()
RULES = ag.NoiseRules.from_config(GF.CFG)
GRID = (1, 2, 3)


def _goals(fx):
    return {g.key: g for g in ag.goals_for(1, fx.week_dates(), GF.CFG)}


def _md(p):
    return {"kind": p.move.kind, "add": p.move.add, "drop": p.move.drop, "to_il": p.move.to_il,
            "title_odds": None}


def _key(d):
    return (d["add"], d["drop"], d.get("to_il"))


# =============================================================================
# 1. the engine: options and the grid's weeks
# =============================================================================

def test_options_are_the_plans_own_ranking_option_1_is_step_1():
    fx = GF.fixture()
    inp = GF.inputs(fx, 2)
    bal = av.plan_for(inp, "Nick", ST, av.RECOMMENDED, max_steps=2)
    opp, ties = GF.opponents()
    for key in ("next", "next3"):
        gp = ag.plan_goal(inp, "Nick", _goals(fx)[key], ST, opp, ties, max_steps=2, balanced=bal, grid=GRID,
                          options_n=3)
        assert 1 <= len(gp.options) <= 3
        assert gp.steps and gp.options[0] is gp.steps[0]                      # option 1 = step 1
        keys = [ag.goal_key(g) for g in gp.options]
        assert keys == sorted(keys, reverse=True)                              # best first
        assert all(av.qualifies(k, 0.0) for k in keys)                         # none fails the bar
        for s in list(gp.options) + list(gp.steps):
            assert set(s.grid) == set(GRID)                                    # every week of the grid


def test_the_grid_points_are_the_goals_own_points_on_the_same_draws():
    # Nick, 11-30: the hub's Proj points summed Yahoo's projections (-25 beside
    # +1.0/+0.3/+2.7% win); grid_pts are the engine's, from the same plan_weeks
    # draws as the win %, so in a goal's own weeks they equal its points change
    fx = GF.fixture()
    inp = GF.inputs(fx, 2)
    bal = av.plan_for(inp, "Nick", ST, av.RECOMMENDED, max_steps=2)
    opp, ties = GF.opponents()
    gp = ag.plan_goal(inp, "Nick", _goals(fx)["next3"], ST, opp, ties, max_steps=2, balanced=bal, grid=GRID,
                      options_n=3)
    checked = 0
    for s in gp.options:
        assert set(s.grid_pts) == set(GRID)
        for w in set(s.weeks) & set(GRID) & set(s.base):
            assert s.grid_pts[w] == pytest.approx(s.weeks[w].pts - s.base[w].pts, abs=1e-9)
            checked += 1
        d = ag.option_dict(s, _md)
        assert set(d["dpts_grid"]) == set(d["dwp_grid"])
    assert checked
    adv = av.advise_all(inp, ST, av.RECOMMENDED, max_steps=2)
    b = ag.balanced_entry(inp, "Nick", adv["Nick"], GRID, 3, ST, opp, ties, _md)
    for d in b["options"] + b["steps"]:
        assert set(d["dpts_grid"]) == set(d["dwp_grid"])


def test_the_proj_points_tile_is_the_engines_and_falls_back_on_an_old_file():
    from modules.hub_v2 import advice_page as ap
    weeks = [{"w": 7}, {"w": 8}, {"w": 9}]
    xs = [{"pts": -10.0}, {"pts": -15.0}]                       # the fill's (Yahoo's) projection
    assert ap._pts3({"dpts_grid": {"7": 12.7, "8": -2.1, "9": 14.0}}, weeks, xs) == pytest.approx(24.6)
    assert ap._pts3({}, weeks, xs) == pytest.approx(-25.0)      # an advice file from before
    assert ap._engine_pts({"target_pts": 5.0}, {"target": "wins"}, [7]) == 5.0
    assert ap._engine_pts({"dpts_grid": {"7": 1.0, "8": 2.0, "9": 3.0}}, {"target": "rs_title"}, [7, 8, 9]) == 6.0
    from modules.hub_v2 import grid as gd
    assert gd.why_line([{"delta": 0, "pts": -25.0}], noise=False, pts=24.6) == "same starts, +24.6 proj points"


def test_one_moves_week_is_the_same_under_every_chip():
    fx = GF.fixture()
    inp = GF.inputs(fx, 2)
    adv = av.advise_all(inp, ST, av.RECOMMENDED, max_steps=2)
    opp, ties = GF.opponents()
    seen = {}
    b = ag.balanced_entry(inp, "Nick", adv["Nick"], GRID, 3, ST, opp, ties, _md)
    for d in b["options"]:
        seen.setdefault(_key(d), []).append(d["dwp_grid"])
    for key in ("next", "next2", "next3"):
        gp = ag.plan_goal(inp, "Nick", _goals(fx)[key], ST, opp, ties, max_steps=2, balanced=adv["Nick"].plan,
                          grid=GRID, options_n=3)
        for g in gp.options:
            d = ag.option_dict(g, _md)
            seen.setdefault(_key(d), []).append(d["dwp_grid"])
    shared = [v for v in seen.values() if len(v) > 1]
    assert shared                                                             # a move under several chips
    for v in shared:
        assert all(x == v[0] for x in v)                                      # its weeks: identical
    # the goal's own weeks read the same as its grid weeks (one pricing)
    gp = ag.plan_goal(inp, "Nick", _goals(fx)["next3"], ST, opp, ties, max_steps=1, balanced=adv["Nick"].plan,
                      grid=GRID, options_n=3)
    for w, v in ag.week_changes(gp.steps[0]).items():
        assert gp.steps[0].grid[w] == pytest.approx(v, abs=1e-12)


def test_balanced_options_follow_its_ranking_and_steps_carry_the_grid():
    fx = GF.fixture()
    inp = GF.inputs(fx, 2)
    adv = av.advise_all(inp, ST, av.RECOMMENDED, max_steps=2)
    opp, ties = GF.opponents()
    b = ag.balanced_entry(inp, "Nick", adv["Nick"], GRID, 3, ST, opp, ties, _md)
    pl = adv["Nick"].plan
    assert b["options"] and _key(b["options"][0]) == (pl.steps[0].priced.move.add, pl.steps[0].priced.move.drop, None)
    assert len(b["options"]) <= 3 and [d["rank"] for d in b["options"]] == list(range(1, len(b["options"]) + 1))
    assert len(b["steps"]) == len(pl.steps) and all(set(s["dwp_grid"]) == {"1", "2", "3"} for s in b["steps"])
    # the horizon weeks agree with Priced.dwp (the same draws, the per-draw difference)
    p = pl.steps[0].priced
    assert b["options"][0]["dwp_grid"]["1"] == pytest.approx(p.dwp[0], abs=1e-6)
    assert b["options"][0]["dwp_grid"]["2"] == pytest.approx(p.dwp[1], abs=1e-6)


@pytest.mark.slow
def test_a_later_weeks_options_are_moves_made_now():
    """MN1 (Nick, 12-10): Wk N+2 ranks the moves made now (this horizon, this
    week's adds) by week N+2's win chance -- no claim, the run's own inputs."""
    inp = GF.inputs(GF.fixture(), 1)
    adv = {m: type("A", (), {"plan": av.plan_for(inp, m, ST, av.RECOMMENDED, max_steps=1)})() for m in inp.managers}
    goals = [g for g in ag.goals_for(1, GF.fixture().week_dates(), GF.CFG) if g.weeks == (3,)]
    assert len(goals) == 1 and goals[0].in_grid and not goals[0].near
    md = lambda p: {"add": p.move.add, "drop": p.move.drop, "kind": p.move.kind}  # noqa: E731
    res = ag.price_all(inp, adv, goals, ST, GF.OPP, {(m, w): 0.5 for m in GF.OPP for w in (1, 2, 3)}, RULES, md,
                       max_steps=1, grid=GRID, options_n=3)
    e = res["Nick"]["week:3"]
    assert "claim" not in e and e["options"] and e["options"][0]["add"] == e["plan"][0]["add"]
    for d in e["options"]:
        assert set(d["dwp_grid"]) == {"1", "2", "3"} and set(d["dstarts_grid"]) == {"1", "2", "3"}
        assert set(d["dstarts_weeks"]) == {"3"}
        assert d["dstarts_weeks"]["3"] == pytest.approx(d["dstarts_grid"]["3"], abs=1e-3)   # the same draws
        assert d["dwp_grid"]["3"] == pytest.approx(d["target"], abs=2e-6)       # its own number, its week


def test_a_stale_carried_goal_goes_pending_with_its_options():
    e = {"key": "ros", "plan": [{"add": "X"}], "options": [{"add": "X"}, {"add": "Y"}], "adds_left_priced": 3}
    assert al._carried_stale(e, 2)                                            # the whole entry is replaced
    assert not al._carried_stale(e, 3)


def test_options_n_is_required_and_bounded():
    from modules.data_loader import UnspecifiedRule
    assert al.options_n() == 3
    with pytest.raises(UnspecifiedRule):
        al.options_n({"advice": {}})
    for bad in (0, 6, True, "3"):
        with pytest.raises(al.AdviceInputError):
            al.options_n({"advice": {"options_n": bad}})


def test_the_grid_weeks_start_at_the_moves_first_week():
    # MN1: the move's first week (an open window: this week; else the next) and the next two
    wk = {w: [date(2026, 11, 30) + timedelta(days=7 * (w - 7) + (7 if w > 7 else 0) + i) for i in range(7)]
          for w in range(7, 11)}
    assert ag.grid_weeks(7, wk) == (7, 8, 9)
    assert ag.grid_weeks(8, wk) == (8, 9, 10)
    assert ag.grid_weeks(9, wk) == (9, 10)
    assert ag.week_of_day(date(2026, 12, 2), {7: [date(2026, 11, 30) + timedelta(days=i) for i in range(14)]}) == 7


def test_the_screens_week_totals_are_roster_totals_by_week():
    """The addendum's cut: a far goal's screen sums only its own weeks' days
    (marginal_value.roster_week_totals) -- the same numbers as by_week."""
    from modules import marginal_value as mv
    inp = GF.inputs(GF.fixture(), 1)
    ctx = av._mv_ctx(inp, [3], ST.screen_sims, ST.seed)
    rng = np.random.default_rng(1)
    names = list(inp.managers["Nick"].active) + list(inp.pool)
    for _ in range(8):
        roster = list(rng.choice(names, size=min(9, len(names)), replace=False))
        _p, _s, bw = mv.roster_totals(ctx, roster)
        wk, _st = mv.roster_week_totals(ctx, roster, [3])
        assert np.array_equal(wk[3], bw[3])
        assert float(np.mean(bw[3])) == float(np.mean(wk[3]))


# =============================================================================
# 2. the grid: starts, light / full, the positional mark (one definition)
# =============================================================================

def _av(players, add=None, today=date(2026, 12, 14)):
    """One team whose players all have a game on `today`: players [(name, positions)]."""
    from modules.hub_state import Availability
    from modules.hub_v2 import ranges
    info, team_dates = {}, {}
    for i, (n, pos) in enumerate(players + ([add] if add else [])):
        t = f"T{i:02d}"
        info[n] = {"positions": list(pos), "proj_fppg": 40.0 - i, "nba_team": t}
        team_dates[t] = [today]
    team_dates["ZZA"], team_dates["ZZB"] = [today], [today]
    names = [n for n, _p in players]
    weeks = {8: (today, today + timedelta(days=6))}
    av_ = Availability({"Marcus": names}, {"Marcus": []}, {}, {"players": []}, 8, info, team_dates, weeks, today, {})
    fa = av_.for_free_agents([add[0]], {}) if add else None
    src = ranges.Source(av_, av_, 8, {8: [today + timedelta(days=k) for k in range(7)]}, 4, {})
    return src, fa


ELEVEN_ONE_C = [("Towns", ["C"]), ("A Guard", ["PG"]), ("B Guard", ["SG"]), ("C Wing", ["SF"]), ("D Four", ["PF"]),
                ("E Combo", ["PG", "SG"]), ("F Wing", ["SF", "PF"]), ("G Guard", ["PG"]), ("H Wing", ["SF"]),
                ("I Four", ["PF"]), ("J Guard", ["SG"])]


def test_the_12_14_case_c_empty_and_a_c_fills_it():
    from modules.hub_v2 import grid as gd, ranges
    d = date(2026, 12, 14)
    src, fa = _av(ELEVEN_ONE_C, add=("Duren", ["C"]))
    x = src.day("Marcus", d)
    assert x.count[0] == 11 and x.starts[0] == 9 and x.lost == 1 and x.seats == ("C",)
    c = gd.cell(src, "Marcus", d, d)
    assert c["n"] == "9" and c["hole"] and c["em"] == "11 play · C empty"
    assert ranges.positional_days(src, "Marcus", [d])[0] == {"d": d, "play": 11, "starts": 9, "lost": 1,
                                                             "seats": ("C",)}
    xs = ranges.move_days(src, fa, "Marcus", [], {"add": "Duren", "drop": "J Guard"}, [d])
    assert xs[0]["delta"] == 1 and gd.moved_tag(xs[0]) == "+1 fills C"
    line = gd.explain(xs[0], lambda n: src.av.info.get(n, {}).get("positions") or fa.info[n]["positions"])
    assert "only Towns can fill a C seat, so 9 start" in line and "Duren fills it: 10" in line
    mvw = gd.moved_view(gd.week_view(src, "Marcus", [{"w": 8, "label": "Wk 8", "days": [d]}], d), {8: xs},
                        lambda n: [])
    c1 = mvw["weeks"][0]["cells"][0]               # BN1: the with-the-move cell, its border; no "9→10"
    assert c1["n"] == "10" and c1["em"] == "+1" and c1["mv"] == "up" and mvw["delta"] == {8: 1}
    assert gd.why_line(xs, noise=False) == "fills an empty C seat once"


def test_an_overflow_day_where_positions_dont_bind_shows_the_bench_count():
    # Nick, 11-30: "+2" under the 10 (two more with a game, on the bench), not "full"
    from modules.hub_v2 import grid as gd
    d = date(2026, 12, 14)
    src, _fa = _av(ELEVEN_ONE_C + [("K Center", ["C"])])                    # 12 play, two C: positions fit
    x = src.day("Marcus", d)
    assert x.starts[0] == 10 and x.lost == 0 and x.over and x.idle == (2, 2)
    c = gd.cell(src, "Marcus", d, d)
    assert c["n"] == "10" and c["em"] == "+2" and not c["hole"]
    assert "2 more with a game on the bench" in c["aria"]


def test_two_empty_seats_name_both():
    from modules.hub_v2 import grid as gd
    d = date(2026, 12, 14)
    guards = [(f"Guard {i}", ["PG", "SG"]) for i in range(9)] + [("A Four", ["PF"])]
    src, _fa = _av(guards)                                                   # 10 play: no C, one forward
    x = src.day("Marcus", d)
    assert x.lost >= 1 and len(set(x.seats)) >= 2
    c = gd.cell(src, "Marcus", d, d)
    for s in set(x.seats):
        assert s in c["em"]
    assert c["em"].endswith(" empty") and ", " in c["em"]


# =============================================================================
# 3. the page (the synthetic hub)
# =============================================================================

@pytest.fixture(scope="module")
def payload():
    import test_hub_v2 as T
    return T.synth_payload()


def test_team_schedule_cells_equal_the_advice_grids(payload):
    adv = payload["v2"]["market"]["advice"]["teams"]
    for m, tv in adv.items():
        panes = payload["v2"]["sched"]["teams"][m]["panes"]
        sched = {c["iso"]: (c["n"], c["em"], c["kind"], c["hole"]) for p in panes for w in p["grid"] for c in w["cells"]}
        grid = {c["iso"]: (c["n"], c["em"], c["kind"], c["hole"]) for w in tv["grid"] for c in w["cells"]}
        common = set(sched) & set(grid)
        assert len(common) >= 14
        for k in common:
            assert sched[k] == grid[k], (m, k)


def test_the_moves_come_first_and_the_grid_below_with_no_repeated_foot(payload):
    # Nick, 11-30: "this should be the first thing we see": the chips and the
    # lists open the page; the 3-week grid card follows; the page's foot
    # repeated each list's priced-at line and is gone
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from modules.hub_v2 import page_advice, view
    vm = view.build(payload, mode="preview", now=datetime(2026, 12, 2, 9, 0, tzinfo=ZoneInfo("America/Los_Angeles")))
    av_ = vm["market"]["advice"]
    tv = av_["teams"]["Marcus"]
    h = page_advice.team_html(tv, lambda t: "")
    assert h.index("data-ar-chip=") < h.index("data-ar-pane=") < h.index("data-ar-gt") < h.index('data-ar-g="base"')
    shell = page_advice.shell_html(dict(av_, foot="FOOT-LINE"), lambda t: "")
    assert "FOOT-LINE" not in shell


def test_one_grid_for_every_chip_and_the_identities(payload):
    from modules import advice_live as al_
    tv = payload["v2"]["market"]["advice"]["teams"]["Marcus"]
    assert set(tv["panes"]) == {c["key"] for c in tv["chips"]}
    for w in tv["grid"]:
        assert w["lo"] == sum(int(c["lo"]) for c in w["cells"])                # a week's total = its days
    for mid, mv in tv["moves"].items():
        if not mv["grid"]:
            continue
        for base, w in zip(tv["grid"], mv["grid"]):
            net = int(w["change"].replace("−", "-").split()[0])
            low = int(w["total"].split()[0].split("–")[0])
            assert low == sum(int(c["lo"]) for c in w["cells"])              # BN1: the total = its with-the-move days
            assert w["dir"] == ("up" if net > 0 else "down" if net < 0 else "")
        # AR4: a move entry is opened by a row or by a package's row (the "Then" row is gone)
        rows = [r for p in tv["panes"].values() for r in p["rows"]] + [
            r for p in tv["panes"].values() for rs in ((p.get("packs") or {}).get("lists") or {}).values() for r in rs]
        assert any(r["id"] == mid for r in rows)
        assert all("then" not in r for r in rows)
    for p in tv["panes"].values():
        assert len(p["rows"]) <= 3


def test_every_move_is_made_now(payload):
    # MN1: no claim weeks -- every chip's moves are on the roster as it is now (one compare group)
    tv = payload["v2"]["market"]["advice"]["teams"]["Marcus"]
    later = {r["id"] for k, p in tv["panes"].items() if k.startswith("week:") for r in p["rows"]}
    assert later
    assert all(mv["roster"] == "now" for mv in tv["moves"].values())
    assert not any("first: + " in (mv.get("head") or "") for mv in tv["moves"].values())
    # the pin across chips: the same move under two chips is one entry (one id)
    bal = [r["id"] for r in tv["panes"]["balanced"]["rows"]]
    ros = [r["id"] for r in tv["panes"]["ros"]["rows"]]
    assert set(bal) & set(ros)


def test_the_stop_lines_and_no_adds(payload):
    teams = payload["v2"]["market"]["advice"]["teams"]
    assert "The closest move" in teams["Tyler"]["panes"]["ros"]["stop"]
    assert "within the noise" in teams["Tyler"]["panes"]["ros"]["stop"]
    assert teams["Dana"]["panes"]["balanced"]["stop"].startswith("Your roster as it is")
    # MN1: out of adds, no chip advises a move; the next window from the calendar
    assert all(p["stop"] == "No adds left this week · your next adds come with Mon Dec 14’s window"
               and not p["rows"] and not p.get("packs") for p in teams["Jordan"]["panes"].values())
    for tv in teams.values():                                               # never an empty card
        for p in tv["panes"].values():
            assert p["rows"] or p["stop"]


def test_the_page_renders_one_team_box_each_and_the_routes():
    from modules.hub_v2 import page_advice, page
    assert "#/market/advice/" in page_advice.JS and "market'&&parts[1]==='advice'" in page.PAGE_JS
    assert "h==='v-advice'" in page.PAGE_JS                                 # the old link still lands


def _view(mutate=None, today=None, now=None):
    import hub_ar1_fixture as AR
    import test_hub_v2 as T
    p = T.synth_payload()
    w = AR.world(today or AR.TODAY)
    adv = AR.advice(w)
    if mutate:
        mutate(adv)
    AR.build_view(p, today=today or AR.TODAY, adv=adv, now=now)
    return p["v2"]["market"]["advice"]


def test_far_goals_hidden_until_public_and_failed_goals_leave_balanced():
    def hide(adv):
        for x in adv["goals"]["goals"]:
            if x["key"] == "ros":
                x["public"] = False
    tv = _view(hide)["teams"]["Marcus"]
    assert "ros" not in tv["panes"] and "balanced" in tv["panes"]

    def boom(adv):
        adv["goals"] = {"error": "boom", "goals": [], "managers": {}}
    tv = _view(boom)["teams"]["Marcus"]
    assert [c["key"] for c in tv["chips"]] == ["balanced"]
    assert tv["panes"]["balanced"]["rows"] and tv["panes"]["balanced"]["rows"][0]["add"]["name"]   # the plan's step


def test_a_hold_says_so_in_balanceds_place_and_an_activation_comes_first():
    def hold(adv):
        m = adv["managers"]["Marcus"]
        m["il_choice"] = {"choice": "hold"}
        m["hold"] = {"back": ["Some Returner"], "week": 7, "next_week": 8, "next_day": "2026-12-14",
                     "texts": {"numbers": "Against activating him now: Wk 7 −1.0%."}}
    p = _view(hold)["teams"]["Marcus"]["panes"]["balanced"]
    assert not p["rows"] and "Keep Some Returner in IL" in p["stop"] and "Against activating him now" in p["stop"]

    def act(adv):
        adv["managers"]["Marcus"]["activation"] = {"back": [], "drops": [], "text": "Activate Some Returner from IL."}
    p = _view(act)["teams"]["Marcus"]["panes"]
    assert p["balanced"]["pre"].startswith("First: Activate Some Returner from IL.") and p["next"]["pre"]
    # MN1: every chip is a move made now, after the same activation (no claim on Balanced's plan)
    assert p["week:9"]["pre"] == p["balanced"]["pre"]


def test_the_activations_line_has_its_own_title_odds_and_says_the_moves_are_on_top():
    """Nick 12-24: is the 6.0% with the activations or after them? After: the line says so where moves are listed."""
    def act(adv, tiles=({"label": "Points", "value": "+9.0"}, {"label": "Title odds", "value": "+1.9%"})):
        adv["managers"]["Marcus"]["activation"] = {
            "back": [], "drops": [], "text": "Activate Some Returner from IL. It costs no add.",
            "texts": {"v2": {"tiles": list(tiles)}}}
    p = _view(act)["teams"]["Marcus"]["panes"]
    assert p["balanced"]["rows"] and p["balanced"]["pre"] == (
        "First: Activate Some Returner from IL. It costs no add. +1.9% title odds. The moves below are on top of this.")
    assert all("act_line" not in x for x in p.values())
    for x in p.values():                                                     # no move listed: nothing is on top
        assert ("on top of this" in x["pre"]) == bool(x["rows"] and x["pre"])
    q = _view(lambda adv: act(adv, ()))["teams"]["Marcus"]["panes"]["balanced"]
    assert "title odds." not in q["pre"] and q["pre"].endswith("The moves below are on top of this.")


def test_the_window_line_and_the_adds_line():
    import hub_ar1_fixture as AR
    tv = _view(today=AR.MONDAY)["teams"]["Marcus"]
    assert tv["head"]["window"].startswith("Window open") and tv["head"]["adds"] == "2 adds left · Wk 7"
    tv = _view()["teams"]["Marcus"]
    assert tv["head"]["window"] == "Next window Mon Dec 14"
    cl = tv["panes"]["week:9"]                               # MN1: this week's adds, as every chip
    assert cl["adds"] == "" and cl["rows"][0]["why"].startswith("1 add · Week 7")


def test_after_the_window_closes_every_chip_gives_way_to_one_line_and_the_grid_moves_on():
    # Nick, 11-30: "Why is advice still suggesting week 7 moves to me after the week 7 window closed?"
    import hub_ar1_fixture as AR
    from modules.hub_v2 import advice_page as ap
    tz = ZoneInfo("America/Los_Angeles")
    before = _view(today=AR.MONDAY, now=datetime(2026, 11, 30, 19, 0, tzinfo=tz))["teams"]["Marcus"]
    assert before["head"]["window"].startswith("Window open") and before["panes"]["balanced"]["rows"]
    tv = _view(today=AR.MONDAY, now=datetime(2026, 11, 30, 19, 30, tzinfo=tz))["teams"]["Marcus"]
    assert tv["head"]["window"] == "Window closed · next window Mon Dec 14"
    for k, p in tv["panes"].items():                     # MN1: no claim chip stays open
        assert not p["rows"] and p["stop"] == ap.CLOSED_TEXT
    assert not tv["moves"]
    # MN1 (Nick, 12-10): open, weeks 7-9; closed, the next three
    assert [int(w["w"]) for w in before["grid"]] == [7, 8, 9]
    assert [int(w["w"]) for w in tv["grid"]] == [8, 9, 10]
    # a chat-horizon build (after the nightly) is never "closed"
    assert _view(now=datetime(2026, 12, 2, 9, 0, tzinfo=tz))["teams"]["Marcus"]["head"]["window"] \
        == "Next window Mon Dec 14"


def test_chip_order_and_a_later_weeks_row():
    tv = _view()["teams"]["Marcus"]
    assert [c["chip"] for c in tv["chips"]] == ["Balanced", "Wk 8", "Wk 9", "Wks 8–10", "Rest of season"]
    r = tv["panes"]["week:9"]["rows"][0]
    assert r["why"].startswith("1 add · Week 7") and r["risk"] == ""        # MN1: a move made now
    mv = tv["moves"][r["id"]]
    assert mv["roster"] == "now" and not any("week-8 add" in c for c in mv["cost"])
    assert [int(w["w"]) for w in mv["grid"]] == [8, 9, 10]                   # the grid covers Wk 9 and before
