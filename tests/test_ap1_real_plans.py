"""AP1 (claude/ADVICE_REAL_PLANS_2026-12-21.md; claude/HANDOFF_AP1_ADVICE_REAL_PLANS_2026-12-21.md): Advice
hands over a complete plan with real names. Nick, 12-21: "If it's telling me I need to pick someone up in order
for this move to make sense, it should tell me who the best guy is available to pick up."

The case, made up (Marcus is Garrett on 12-21): 14 active and one open spot; Kay Knox in IL, still O, back
Saturday of week 1; the second IL slot open; Ky Irwin active, O, back the same Saturday; the best free agents Gil
Darden and Miles Brook. Every rule is checked with the switch on, and what the engine did before with it off."""

from datetime import date, datetime
from types import SimpleNamespace

import pytest

import advice_v2_scenarios as S
from modules import advice_goals as ag, advice_live as al, advice_v2 as av, gm_price as gp, roster_plan as rp

ME = "Marcus"
TEAMS = ("Marcus", "Tyler", "Dana", "Jordan")
OPP = {"Marcus": {w: ("Tyler", "Dana", "Jordan")[(w - 1) % 3] for w in range(1, 7)}}
for _m in TEAMS[1:]:
    OPP[_m] = {w: ("Marcus" if OPP["Marcus"][w] == _m else next(x for x in TEAMS[1:] if x not in (_m, OPP["Marcus"][w])))
               for w in range(1, 7)}
ST = av.Settings(price_sims=400)
REAL = {"replacement_rank": 5}
WEEKS = (1, 2, 3, 4, 5)
PK = ag.PackageRules(True, ("balanced", "next", "next2"), 12, 4, 4, 3)
RULES = ag.NoiseRules(2.0, 0.01, 0.01, 0.005)
CFG = {"postseason_format": {"stages": {"regular_season": {"weeks": [1, 5]},
                                        "playoffs": {"rounds": [{"name": "Semifinals", "weeks": [6, 6]},
                                                                {"name": "Final", "weeks": [7, 7]}]},
                                        "cup": {"weeks": [8, 8]}}}}


@pytest.fixture(autouse=True)
def _teams(monkeypatch):
    monkeypatch.setattr(S, "MANAGERS", TEAMS)


def entry(fx, name, wd, week=1):
    """An injury entry: back on week's weekday `wd`."""
    p = fx.proj[name]
    p.return_date, p.return_week = S.day(week, wd).isoformat(), week
    return p


def world(knox_tag="O", irwin_tag="O", full=False, irwin_out=()):
    fx = S.Fixture(weeks=WEEKS)
    for i in range(8):                                                        # his keepers: three nights a week
        fx.player(f"Core {i}", [(w, d) for w in WEEKS for d in (1, 3, 5)], 40.0, manager=ME, keep=0.9 - 0.01 * i)
    for i in range(4):
        fx.player(f"Bench {i}", [(w, d) for w in WEEKS for d in (0, 2)], 28.0 + i, manager=ME, keep=0.2)
    fx.player("Vic Dunn", [(w, d) for w in WEEKS for d in (0, 4)], 20.0, manager=ME, keep=0.01)
    fx.player("Ky Irwin", [(w, d) for w in WEEKS for d in (2, 5)], 33.0, manager=ME, keep=0.3, status=irwin_tag,
              out_weeks=list(irwin_out))
    if not irwin_out:
        entry(fx, "Ky Irwin", 5)
    fx.player("Kay Knox", [(w, d) for w in WEEKS for d in (2, 5)], 34.0, manager=ME, il=True, keep=0.3, status=knox_tag)
    entry(fx, "Kay Knox", 5)
    if full:
        fx.player("Fifteenth Man", [(w, 6) for w in WEEKS], 12.0, manager=ME, keep=0.0)
    for m in TEAMS[1:]:
        fx.filler(m, 15, 25.0, [(w, d) for w in WEEKS for d in (0, 1, 2, 3, 4, 5, 6)])
    fx.player("Gil Darden", [(w, d) for w in WEEKS for d in (0, 2, 4, 6)], 36.0, fa=True)
    fx.player("Miles Brook", [(w, d) for w in WEEKS for d in (0, 4, 6)], 35.0, fa=True)
    for i in range(6):
        fx.player(f"Wire {i}", [(w, d) for w in WEEKS for d in (4, 6)], 26.0 - i, fa=True)
    return fx


def inputs(fx, adds=2, real=REAL, through=3):
    inp = fx.inputs(horizon=(1, 2), opponents=OPP, balance=False,
                    adds={m: (adds if m == ME else 0) for m in TEAMS})
    if real is not None:
        a = inp.plan.args
        inp.plan = av.PlanSpec({**a, "real": real, "rules": {**a["rules"], "replacement_rank": real["replacement_rank"]}})
        inp = av.with_open(inp, through)
    return inp


def standins(P, m=ME):
    stand = av.PlanSpec.standins(P)
    return {w: [n for n in P[w][m]["active"] if n in stand] for w in P}


def price(inp, text, weeks=None):
    req = gp.parse(f"{ME}: {text}", TEAMS)
    ties = {(m, w): 0.5 for m in TEAMS for w in range(1, 7)}
    return gp.price_request(inp, req, settings=ST, opponents=OPP, ties=ties, rules=RULES,
                            league_config=CFG)


# =============================================================================
# the switch
# =============================================================================

def test_the_switch_is_required_and_off_is_none():
    from modules.data_loader import _LEAGUE_CONFIG
    rp.real_plans(_LEAGUE_CONFIG)                                              # the shipped config reads
    assert rp.real_plans({"real_plans": {"apply": "off", "replacement_rank": 5}}) is None
    assert rp.real_plans({"real_plans": {"apply": "on", "replacement_rank": 5}}) == {"replacement_rank": 5}
    for bad in ({}, {"real_plans": {}}, {"real_plans": {"apply": True, "replacement_rank": 5}},
                {"real_plans": {"apply": "on"}}, {"real_plans": {"apply": "on", "replacement_rank": 0}}):
        with pytest.raises(ValueError):
            rp.real_plans(bad)
    with pytest.raises(ValueError):                                            # open spots need the switch
        rp.build(**{**inputs(world(), real=None).plan.args, "open_through": {ME: 3}})


def test_off_no_second_start_and_no_new_key_anywhere():
    inp = inputs(world(), real=None)
    assert av.with_open(inp, 3) is inp and av.held_start(inp, ME) is None and inp.plan.season() is inp.plan
    P = av._plan(inp)
    assert all("open" not in v for wk in P.values() for v in wk.values())
    pl = av.plan_for(inp, ME, ST)
    assert pl.held_inputs is None and pl.held_steps == () and pl.out_steps == pl.steps
    assert "open" not in price(inp, "hold Kay Knox")


# =============================================================================
# rule 3: a pricing is of the moves as written
# =============================================================================

def test_hold_alone_moves_only_the_week_he_is_held():
    before = price(inputs(world(), real=None), "hold Kay Knox")["total"]["weeks"]
    assert any(abs(x["dpts"]) > 1 for x in before[1:])                         # 12-21: credit for a made-up pickup
    r = price(inputs(world()), "hold Kay Knox")
    w1, w2, w3 = r["total"]["weeks"]
    assert w1["dpts"] < 0 and w1["dstarts"] < 0
    assert (w2["dpts"], w3["dpts"]) == (0.0, 0.0) and (w2["dwp"], w3["dwp"]) == (0.0, 0.0)
    assert r["open"] == 1 and "1 spot left open." in r["notes"]


def test_no_made_up_player_through_the_weeks_reported_then_the_same_fill_on_both_sides():
    off = inputs(world(), real=None)
    k = av.keep_known(off, ME, av.activation_step(off, ME), ())
    assert standins(av._plan(off, k))[1]                                       # today: a stand-in in week 1
    inp = inputs(world())
    hold, pat = av._plan(inp, k), av._plan(inp)
    drop = av._plan(inp, {1: {ME: {"il_place": [], "drop": ["Vic Dunn"], "add": [], "il_activate": []}}})
    for P in (hold, pat, drop):
        assert not any(standins(P)[w] for w in (1, 2, 3))
    assert [drop[w][ME]["open"] for w in (1, 2, 3)] == [1, 1, 1]               # the spot he opens stays open
    assert [hold[w][ME]["open"] for w in (1, 2, 3)] == [1, 0, 0]
    assert len(standins(drop)[4]) == 1 and len(drop[4][ME]["active"]) == 15     # filled only far out
    level = sorted((p.effective_fppg for n, p in inp.projections.items() if n in inp.pool), reverse=True)[4]
    assert next(iter(drop[4][ME]["standins"].values())).projected_fppg == pytest.approx(level)   # the 5th best


def test_a_request_reported_further_keeps_its_spot_open_that_far():
    r = price(inputs(world()), "hold Kay Knox; weeks 1-5")
    assert r["report_weeks"] == [1, 2, 3, 4, 5]
    assert all(x["dpts"] == 0.0 for x in r["total"]["weeks"][1:])


def test_the_opponents_rosters_stay_the_season_passs():
    fx = world()
    fx.rosters["Tyler"]["active"].remove("Tyler 14")                            # Tyler has an open spot too
    inp = inputs(fx)
    assert not standins(av._plan(inp), "Tyler")[1] and standins(av.opponents_plan(inp), "Tyler")[1]


# =============================================================================
# rules 1, 2: both starts, one scale
# =============================================================================

def test_the_held_start_only_while_he_is_still_il_eligible():
    inp = inputs(world())
    h = av.held_start(inp, ME)
    assert h.origin is inp and "Kay Knox" in av._plan(h)[1][ME]["il"] and "Kay Knox" in av._plan(h)[2][ME]["active"]
    assert "Kay Knox" in h.locked[ME]
    assert av.held_start(inputs(world(knox_tag=None)), ME) is None             # no tag today: rule 3 blocks his moves
    assert av.keep_offer(inp, ME, av.activation_step(inp, ME)) == ""


def test_both_starts_are_measured_against_the_plain_activation():
    inp = inputs(world())
    h = av.held_start(inp, ME)
    mo = av.Move(ME, "add_open", "Gil Darden")
    p = av.price(h, ME, [mo], ST)[0]
    # the same plan priced by hand: the hold and the add as known moves, against the run's own plan
    k = av.merge_known(av.keep_known(inp, ME, av.activation_step(inp, ME), ()), av.known_for(mo, 1))
    r = av._measure(inp, ME, ST, av._price_base(inp, ME, ST), av._plan(inp, k))
    assert p.dwp == r["dwp"] and p.dpts == r["dpts"]


def run_goals(inp, keys=("next", "next2")):
    adv = av.advise_all(inp, ST, max_steps=2)
    goals = [g for g in ag.goals_for(1, {w: [S.day(w, d) for d in range(7)] for w in WEEKS}, CFG)
             if g.key in keys]
    ties = {(m, w): 0.5 for m in TEAMS for w in range(1, 7)}

    def md(p):
        return {"kind": p.move.kind, "add": p.move.add, "drop": p.move.drop, "to_il": p.move.to_il,
                "followup_drop": p.followup_drop, "describe": p.move.describe()}
    bal = ag.Goal("balanced", "Balanced", "", (1, 2), ag.NEAR, "balanced")
    return adv, ag.price_all(inp, adv, [bal] + goals, ST, OPP, ties, RULES, md, max_steps=2, grid=(1, 2, 3),
                             options_n=3, packages=PK)


@pytest.fixture(scope="module")
def priced():
    mp = pytest.MonkeyPatch()
    mp.setattr(S, "MANAGERS", TEAMS)
    try:
        inp = inputs(world())
        yield (inp,) + run_goals(inp)
    finally:
        mp.undo()


def test_nicks_plan_is_one_of_the_compared_plans_with_real_names(priced):
    """"Whether it's put Kon and whoever else is on there in the IL slots and pick up two guys": the returner
    held, the player out into the free slot, two named adds, nobody dropped -- beside the activate-him plans."""
    inp, _adv, res = priced
    two = res[ME]["next2"]["packages"]["by_k"]["2"]
    assert {d["start"] for d in two} == {"now", "hold"}
    mine = [d for d in two if d["start"] == "hold" and len(d["moves"]) == 2 and not any(x["drop"] for x in d["moves"])]
    assert mine and mine[0]["held"] == ["Kay Knox"] and mine[0]["open"] == 0
    assert {x["to_il"] for x in mine[0]["moves"]} == {None, "Ky Irwin"}
    assert all(x["add"] in inp.pool for d in two for x in d["moves"])           # every add a real free agent
    ts = [d["target"] for d in two]
    assert ts == sorted(ts, reverse=True) and [d["rank"] for d in two] == list(range(1, len(two) + 1))
    off = run_goals(inputs(world(), real=None))[1][ME]["next2"]
    assert not any("start" in d for d in off["packages"]["by_k"]["2"])          # today: only the activation


def test_the_best_plan_wins_whichever_start_it_came_from(priced):
    _inp, _adv, res = priced
    for key in ("next", "next2"):
        for ds in res[ME][key]["packages"]["by_k"].values():
            assert ds[0]["target"] == max(d["target"] for d in ds)
        opts = res[ME][key]["options"]
        assert {d["start"] for d in opts} == {"now", "hold"} and opts[0]["target"] == max(d["target"] for d in opts)


# =============================================================================
# "adds to use": 1 at most one add, 2 and 3 exactly that many (Nick 12-25; a cap until then, rule 6)
# =============================================================================

def test_each_count_lists_its_own_plans_and_names_a_smaller_one_that_ranks_higher(priced):
    """Nick 12-25: "No point in repeating the same suggestions" (2 repeated 1's single adds)."""
    _inp, _adv, res = priced
    for key in ("balanced", "next", "next2"):
        pk = res[ME][key]["packages"]
        assert pk["cap"] and pk["k_max"] == 2 and sorted(pk["by_k"]) == ["1", "2"]
        for k, ds in pk["by_k"].items():
            assert ds and all(len(d["moves"]) == 2 if k == "2" else len(d["moves"]) <= 1 for d in ds)
        one, two = pk["by_k"]["1"][0], pk["by_k"]["2"][0]
        assert set(pk["fewer"]) == ({"2"} if one["target"] > two["target"] else set())
        if pk["fewer"]:
            assert pk["fewer"]["2"] == len(one["moves"])


def test_fewer_names_the_smaller_plan_only_where_it_ranks_first(monkeypatch):
    """Three adds left: two best, then one, then three; and nothing at three at all."""
    def plan(n, target):
        mv = tuple(av.Move(ME, "add_drop", f"Add {i}", f"Drop {i}") for i in range(n))
        return ag.Package(moves=mv, followups=(None,) * n, target=target, pts=0.0, key=(target, 0.0))
    goal = SimpleNamespace(target="rs_title", key="x", weeks=(1,))
    st = SimpleNamespace(last_add_bar=0.01, hold_bar=0.01)

    def run(ones, packs):
        monkeypatch.setattr(ag, "package_chain", lambda *a: (None,))
        monkeypatch.setattr(ag, "price_package", lambda inp, m, g, mvs, *a, **k: ones)
        monkeypatch.setattr(ag, "search_packages", lambda *a, **k: packs)
        monkeypatch.setattr(ag, "package_dict", lambda p, i, **k: (len(p.moves), p.target))
        return ag.capped_entry({"now": None}, ME, goal, st, None, None, None, k_max=3,
                               seeds={"now": [av.Move(ME, "add_drop", "Add 0", "Drop 0")]})
    e = run(plan(1, .10), {2: [plan(2, .15), plan(2, .08)], 3: [plan(3, .12)]})
    assert e["by_k"] == {"1": [(1, .10)], "2": [(2, .15), (2, .08)], "3": [(3, .12)]} and e["fewer"] == {"3": 2}
    e = run(plan(1, .20), {2: [plan(2, .15)], 3: []})
    assert e["by_k"]["3"] == [] and e["fewer"] == {"2": 1, "3": 1}


def test_the_page_says_once_that_fewer_adds_rank_higher():
    from modules.hub_v2 import advice_page as ap
    assert ap.fewer_line(1) == "The best plan with 1 add ranks higher: tap 1."
    assert ap.fewer_line(2) == "The best plan with 2 adds ranks higher: tap 2."
    assert ap.fewer_line(0) == "The best plan with no add ranks higher: tap 1."      # a held start alone, under 1
    assert ap.exact_empty(2) == "No two-add plan beats your roster as it is."


def test_the_open_spot_is_shown_and_the_next_tap_fills_it():
    from modules.hub_v2 import advice_page as ap
    fx = world(irwin_out=(1,))                                                  # out all week: the plan itself puts him in IL
    inp = inputs(fx, adds=2)
    h = av.held_start(inp, ME)
    mo = av.Move(ME, "add_open", "Gil Darden")
    f = av.plan_facts(h, ME, av._plan(h, av.known_for(mo, 1)))
    assert (f["start"], f["held"], f["open"]) == ("hold", ["Kay Knox"], 1)
    lines = ap.plan_lines(f, 1, 2)
    assert "Kay Knox stays in IL this week" in lines and "1 spot left open: tap 2 to see it filled" in lines
    assert ap.plan_lines(f, 2, 2)[1] == "1 spot left open"                      # nothing left to tap
    assert any(x.startswith("Mon ") and "Kay Knox" in x for x in lines)


def test_a_drop_at_the_next_window_names_who_it_is_for():
    """Benton's page, 12-21: an add moves the week-2 returner's drop onto the pickup himself; "Miles Brook
    dropped" alone read as a mistake."""
    from modules.hub_v2.advice_page import plan_lines
    fx = world()
    fx.proj["Ky Irwin"].status = ""
    fx.proj["Kay Knox"].return_week, fx.proj["Kay Knox"].return_date = 2, S.day(2, 0).isoformat()
    inp = inputs(fx)
    mine, pat = av._plan(inp), av.pat_plan(inp)
    entry_ = dict(mine[2][ME], activated=["Kay Knox"], activation_drops=["Miles Brook"])
    pat[2][ME].update(activated=["Kay Knox"], activation_drops=["Vic Dunn"])
    f = av.plan_facts(inp, ME, {**mine, 2: {**mine[2], ME: entry_}})
    assert f["start"] == "now" and f["next"]["back"] == ["Kay Knox"] and f["next"]["drops"] == ["Miles Brook"]
    assert plan_lines({**f, "open": 0}, 1, 2)[-1].endswith(": Kay Knox back, Miles Brook dropped")


def test_a_cap_nothing_beats_says_so_in_words():
    from modules.hub_v2 import advice_page as ap
    assert ap.cap_empty(1, {"back": ["Kay Knox"], "drops": []}) == "Activate Kay Knox; no add beats it with 1 add."
    assert ap.cap_empty(2, None) == "No add beats your roster as it is with 2 adds."


def test_the_compared_plans_join_the_list_in_rank_order():
    row = lambda s, k, mv=(): (s, SimpleNamespace(moves=mv), (k, 0.0), (s, k))      # noqa: E731
    rows = [row("now", .5), row("now", .4), row("now", .3), row("now", .2), row("hold", .1), row("hold", .05)]
    got = ag.cap_list(rows, 3)
    assert [s for s, _x in got] == ["now", "now", "now", "hold"]                 # hold's best, though not a top 3
    assert [s for s, _x in ag.cap_list([row("hold", .3), row("now", .3)], 1)][0] == "now"    # level: the plain activation
    assert ag.cap_list([], 3) == []


# =============================================================================
# GD1 s.5.3: the two window rules
# =============================================================================

def plan_of(fx, real, **kw):
    return av._plan(inputs(fx, real=real, **kw))


def test_the_later_returner_gets_the_slot():
    """Franz and Jalen, 12-21: more injured than slots; a slot is fixed for the week, so the sooner returner
    belongs on the active roster, where an early return can play."""
    fx = world()
    for n, w, f in (("Long One", 5, 20.0), ("Mid Two", 4, 21.0)):
        fx.player(n, [(x, 1) for x in WEEKS], f, manager=ME, keep=0.0, status="O", out_weeks=list(range(1, w)))
        fx.proj[n].return_date = S.day(w, 0).isoformat()
    fx.rosters[ME]["active"].remove("Ky Irwin")
    fx.player("Soon Star", [(x, d) for x in WEEKS for d in (0, 1, 2, 3)], 60.0, manager=ME, keep=0.95, status="O",
              out_weeks=[1])
    fx.proj["Soon Star"].return_date = S.day(2, 0).isoformat()
    fx.rosters[ME]["il"] = ["Soon Star"]                                         # he holds a slot now
    fx.rosters[ME]["active"] = [n for n in fx.rosters[ME]["active"] if n not in ("Soon Star", "Vic Dunn")]
    assert "Soon Star" in plan_of(fx, None)[1][ME]["il"]                         # today: the slots go by value
    v = plan_of(fx, REAL)[1][ME]
    assert v["il"] == ["Long One", "Mid Two"] and "Soon Star" in v["active"]


def test_a_player_out_all_week_takes_the_freed_slot_before_anyone_is_dropped():
    fx = world(full=True, irwin_out=(1, 2), knox_tag=None)
    fx.player("Slot Filler", [(w, 1) for w in WEEKS], 30.0, manager=ME, il=True, keep=0.1, status="O",
              out_weeks=list(WEEKS))
    p = fx.proj["Kay Knox"]
    p.return_date = p.return_week = None                                         # healthy: back at the window
    off, on = plan_of(fx, None)[1][ME], plan_of(fx, REAL)[1][ME]
    assert off["activation_drops"] and "Ky Irwin" in off["il"]                    # today: a drop, then the placement
    assert on["activation_drops"] == [] and on["dropped"] == []
    assert on["il"] == ["Ky Irwin", "Slot Filler"] and "Kay Knox" in on["active"] and len(on["active"]) == 15


def test_the_il_swap_line_survives_the_plan_doing_it_itself():
    fx = world(irwin_out=(1, 2))
    fx.proj["Ky Irwin"].return_date = S.day(3, 0).isoformat()
    fx.rosters[ME]["il"], fx.rosters[ME]["active"] = [], [n for n in fx.rosters[ME]["active"] if n != "Vic Dunn"]
    for n, w in (("Slot A", 2), ("Slot B", 5)):
        fx.player(n, [(x, 1) for x in WEEKS], 30.0, manager=ME, il=True, keep=0.1, status="O",
                  out_weeks=list(range(1, w)))
        fx.proj[n].return_date = S.day(w, 0).isoformat()
    fx.rosters[ME]["active"].remove("Kay Knox") if "Kay Knox" in fx.rosters[ME]["active"] else None
    inp = inputs(fx)
    o = av.il_swap_offer(inp, ME)
    assert (o["activate"], o["place"]) == ("Slot A", "Ky Irwin")
    x = av.price_il_swap(inp, ME, ST)
    assert x.taken and x.recommended


# =============================================================================
# item 16: no stale options; the goals re-priced on demand
# =============================================================================

def _far(inp):
    """A far goal as the nightly wrote it: three options, its marks taken on `inp`."""
    o = [{"rank": i, "add": a, "drop": d, "to_il": t} for i, (a, d, t) in enumerate(
        (("Gil Darden", "Vic Dunn", None), ("Miles Brook", "Bench 0", None), ("Wire 0", None, "Ky Irwin")), 1)]
    e = {"key": "ros", "options": o, "plan": [dict(o[0], step=1)], "closest": None, "adds_left_priced": 2}
    e["marks"] = al.entry_marks(e, inp)
    return e


def test_a_carried_option_that_no_longer_stands_is_not_shown():
    from dataclasses import replace
    fx = world()
    inp = inputs(fx)
    e = _far(inp)
    assert al.drop_stale_options(e, ME, inp) is e                                # nothing changed: carried whole
    adds = lambda x: [d["add"] for d in x["options"]]                            # noqa: E731
    # the 12-21 case: another team added him; or claimed him in the chat
    rostered = replace(inp, pool=tuple(n for n in inp.pool if n != "Miles Brook"))
    st = inp.managers["Tyler"]
    rostered.managers = {**inp.managers, "Tyler": replace(st, active=st.active[1:] + ("Miles Brook",))}
    claimed = replace(inp, pool=rostered.pool, reserved=frozenset({"Miles Brook"}))
    for now in (rostered, claimed):
        got = al.drop_stale_options(e, ME, now)
        assert adds(got) == ["Gil Darden", "Wire 0"] and [d["rank"] for d in got["options"]] == [1, 2]
        assert got["dropped_options"] == 1
    mine = inp.managers[ME]
    gone = replace(inp, managers={**inp.managers, ME: replace(mine, active=tuple(n for n in mine.active if n != "Bench 0"))})
    assert adds(al.drop_stale_options(e, ME, gone)) == ["Gil Darden", "Wire 0"]  # his drop is gone
    tagged = replace(inp, statuses={**inp.statuses, "Ky Irwin": "Q"})
    assert adds(al.drop_stale_options(e, ME, tagged)) == ["Gil Darden", "Miles Brook"]   # a named player's tag
    fx2 = world()
    entry(fx2, "Ky Irwin", 6)                                                    # his entry's date moved
    assert adds(al.drop_stale_options(e, ME, inputs(fx2))) == ["Gil Darden", "Miles Brook"]


def test_the_goal_waits_when_its_first_option_is_the_stale_one():
    from dataclasses import replace
    inp = inputs(world())
    e = _far(inp)
    assert al.drop_stale_options(e, ME, replace(inp, statuses={**inp.statuses, "Gil Darden": "O"})) is None
    assert al.drop_stale_options({k: v for k, v in e.items() if k != "marks"}, ME, inp) is None   # priced before the marks
    assert al.drop_stale_options({"key": "ros", "pending": "x"}, ME, inp) == {"key": "ros", "pending": "x"}


def test_reprice_goals_is_a_switch_on_run_step(monkeypatch, tmp_path):
    import inspect
    assert inspect.signature(al.run_step).parameters["reprice_goals"].default is False
    seen = []
    inp = inputs(world())
    hz = av.Horizon(av.MONDAY, (1, 2), 1, S.day(1, 0), S.close_of(1))
    monkeypatch.setattr(al, "build", lambda *a, **k: (inp, hz, {"week": 1, "week_first_day": S.day(1, 0).isoformat()}))
    monkeypatch.setattr(av, "advise_all", lambda *a, **k: {})
    monkeypatch.setattr(al, "latest_payload", lambda **k: {"managers": {}, "error": None, "horizon": {"label": "x", "weeks": [1, 2]}})
    monkeypatch.setattr(al, "history_row", lambda *a, **k: {})
    monkeypatch.setattr(al, "write", lambda *a, **k: None)
    monkeypatch.setattr(al, "goals_payload", lambda *a, **k: seen.append(k.get("reprice_goals", False)) or {"managers": {}})
    now = datetime(2026, 11, 2, 12, tzinfo=S.LA)
    for flag in (False, True):
        al.run_step(tmp_path, now, run_id="r", mode="refresh", cause=None, reprice_goals=flag)
    assert seen == [False, True]


# =============================================================================
# the GM's pricing, and the plan advice hands over when the held start wins
# =============================================================================

def test_the_gm_prices_a_hold_with_moves_and_every_step_counts():
    r = price(inputs(world(), adds=3), "hold Kay Knox; +Gil Darden IL+Ky Irwin; +Miles Brook")
    hold, one, two = r["steps"]
    assert (hold["open"], one["open"], two["open"]) == (1, 1, 0) and r["open"] == 0
    assert not any("spot" in n for n in r["notes"])
    for k in range(3):                                                           # the steps sum to the whole
        assert sum(s["weeks"][k]["dwp"] for s in r["steps"]) == pytest.approx(r["total"]["weeks"][k]["dwp"], abs=1e-5)


def test_the_kept_plans_steps_are_the_held_starts_own():
    pl = av.plan_for(inputs(world()), ME, ST, max_steps=2)
    assert pl.held_inputs is not None and pl.held_steps
    assert all(x.priced.move.drop != "Kay Knox" for x in pl.held_steps)
    assert pl.il.choice != "hold"                                                # B is K with no step, never "blocked"
    assert [m.add for m in pl.il.keep.steps] == [x.priced.move.add for x in pl.held_steps]
    if pl.kept:
        assert pl.adds == [x.priced.move.add for x in pl.held_steps]


# =============================================================================
# the trade card: both passes under one rule
# =============================================================================

def test_both_trade_passes_leave_open_spots_open_through_the_weeks_reported(monkeypatch):
    from modules import gm_trade as gt, season_sim
    seen = []

    def fake(data, **k):
        seen.append(dict(getattr(data, "open_through", None) or {}))
        return SimpleNamespace(num_simulations=k["num_simulations"], through="cup")
    monkeypatch.setattr(season_sim, "run_season", fake)
    trade = SimpleNamespace(window_week=9, known=lambda: {9: {}})
    kw = dict(seed=1, sims=10, statuses={}, tag_anchors=None, known_base={}, team_projections={m: 1 for m in TEAMS})
    on = SimpleNamespace(real_plans=REAL)
    base, _aft = gt.run_passes(on, trade, **kw)
    assert seen == [{m: 11 for m in TEAMS}] * 2 and "open_through" not in on.__dict__   # the data is left as it was
    gt.run_passes(on, trade, base_pass=base, **kw)                               # one baseline serves every idea
    assert len(seen) == 3
    seen.clear()
    off = SimpleNamespace(real_plans=None)
    old, _aft = gt.run_passes(off, trade, **kw)
    assert seen == [{}, {}] and not hasattr(old, "open_through")
    with pytest.raises(gt.TradeRefused):                                         # a baseline filled by another rule
        gt.run_passes(on, trade, base_pass=old, **kw)


# =============================================================================
# the page
# =============================================================================

def _page(cap_rows, options, act=True):
    import hub_ar1_fixture as F
    from modules.hub_v2 import advice_page, page_advice
    w = F.world(F.TODAY)
    adv = F.advice(w)
    m = "Marcus"
    names = [d["add"] for d in adv["goals"]["balanced"][m]["options"]]
    il = sorted(w["av"].il.get(m) or {}) or ["Kay Knox"]
    if act:
        adv["managers"][m]["activation"] = {"back": [il[0]], "drops": [], "text": f"{il[0]} is back for week 8: activate him."}
    b = adv["goals"]["balanced"][m]
    first, second = b["options"][0], b["options"][1]
    held = {"start": "hold", "held": [il[0]], "open": 1,
            "next": {"week": 9, "day": "2026-12-21", "back": [il[0]], "drops": [second["drop"]]}}
    now = {"start": "now", "held": [], "open": 0, "next": None}
    if options:
        b["options"] = [dict(first, **now), dict(second, drop=None, kind="add_open", **held)]
    mv = lambda d: {k: d.get(k) for k in ("kind", "add", "drop", "to_il", "followup_drop", "describe")}   # noqa: E731
    row = lambda i, ms, f: {"k": len(ms), "rank": i, "moves": [mv(x) for x in ms], "target": None, "target_pts": 9.0,   # noqa: E731
                            "noise": False, "near_top": False, "dwp_grid": first["dwp_grid"], "title_odds": 0.01,
                            "weak": None, **f}
    b["packages"] = {"k_max": 2, "cap": True, "by_k": {
        "1": [row(1, [first], now), row(2, [dict(second, drop=None, kind="add_open")], held)] if cap_rows else [],
        "2": [row(1, [first, second], now), row(2, [first], now)] if cap_rows else []}}
    ctx = {"ranges": w["src"], "fa_av": w["fa_av"], "wk_dates": w["wk_dates"], "today": w["today"], "week": w["week"]}
    B = advice_page.Builder(adv, ctx, [m], {m: m}, lambda n: "", lambda n: None, show_title=True)
    p = B.team(m)["panes"]["balanced"]
    html = "".join(page_advice._pack_row(r) if "moves" in r else page_advice._row(r) for r in p["rows"])
    return p, html, il[0], first, second, names


def test_the_page_says_which_start_each_plan_takes():
    p, html, who, first, second, _n = _page(True, True)
    one, two = p["rows"], p["packs"]["lists"]["2"]
    assert "1" not in p["packs"]["lists"] and len(one) == 2                      # "1" is the capped list
    assert one[0]["il"][0] == f"{who} activated"
    assert one[1]["il"] == [f"{who} stays in IL this week", "1 spot left open: tap 2 to see it filled",
                            f"Mon Dec 21: {who} back, {second['drop']} dropped"]
    assert two[0]["why"].startswith("both Week") and two[1]["why"].startswith("1 add")    # a smaller plan may win
    assert not p["pre"]                                                          # no "First: activate" above a hold
    assert "stays in IL this week" in html and "tap 2 to see it filled" in html


def test_a_tab_nothing_beats_says_activate_him():
    p, _html, who, *_ = _page(False, False)
    assert p["rows"] == [] and p["stop"] == f"Activate {who}; no add beats it with 1 add."
    assert p["packs"]["empty"]["2"] == f"Activate {who}; no add beats it with 2 adds."
    assert p["pre"].startswith("First: ")


def test_the_new_lines_use_characters_the_hub_fonts_draw():
    from modules.hub_v2 import advice_page as ap
    said = ap.CAP_NONE + ap.CAP_NONE_ACT + "".join(ap.plan_lines(
        {"start": "hold", "held": ["A"], "open": 2, "next": {"week": 2, "day": "2026-12-28", "back": ["A"], "drops": ["B"]}}, 1, 3))
    assert said.isascii()


def test_the_built_page_takes_whole_plans_in_the_first_list():
    """12-22: the first nightly with real_plans on refused the hub (KeyError 'add'): the "1" list holds plans
    ("moves"), and view.market read every row there as one move. The whole view, built and rendered."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import hub_ar1_fixture as F
    import test_hub_v2 as T
    from modules.hub_v2 import page_advice, view
    adv = F.advice(F.world(F.TODAY))
    b = adv["goals"]["balanced"]["Marcus"]
    first, second = b["options"][0], b["options"][1]
    now = {"start": "now", "held": [], "open": 0, "next": None}
    mv = lambda d: {k: d.get(k) for k in ("kind", "add", "drop", "to_il", "followup_drop", "describe")}   # noqa: E731
    row = lambda i, ms: {"k": len(ms), "rank": i, "moves": [mv(x) for x in ms], "target": None, "target_pts": 9.0,   # noqa: E731
                         "noise": False, "near_top": False, "dwp_grid": first["dwp_grid"], "title_odds": 0.01,
                         "weak": None, **now}
    b["packages"] = {"k_max": 2, "cap": True, "by_k": {"1": [row(1, [first]), row(2, [second]), row(3, [])],
                                                       "2": [row(1, [first, second])]}, "fewer": {"2": 1}}
    p = T.synth_payload()
    F.build_view(p, today=F.TODAY, adv=adv)
    vm = view.build(p, mode="preview", now=datetime(2026, 12, 2, 9, 0, tzinfo=ZoneInfo("America/Los_Angeles")))
    tv = vm["market"]["advice"]["teams"]["Marcus"]
    rows = tv["panes"]["balanced"]["rows"]
    assert len(rows) == 3 and all("moves" in r and "add" not in r for r in rows)
    held = tv["moves"][rows[2]["id"]]                      # a held start alone: a plan of no add
    assert held["head"] == "No add" and held["players"] == [] and rows[2]["why"].startswith("no add")
    assert all("href" in x["add"] for r in rows for x in r["moves"])          # every name to his card
    assert [x["name"] for x in tv["moves"][rows[0]["id"]]["players"]][0] == first["add"]
    h = page_advice.team_html(tv, lambda t: "")
    assert h.count(f"+ {first['add']}") >= 2
    assert h.count("The best plan with 1 add ranks higher: tap 1.") == 1
    assert h.index('data-ar-kl="2"') < h.index("ranks higher: tap 1.")                 # under 2, not under 1
    b["packages"]["by_k"]["2"] = []
    p = T.synth_payload()
    F.build_view(p, today=F.TODAY, adv=adv)
    tv = view.build(p, mode="preview", now=datetime(2026, 12, 2, 9, 0, tzinfo=ZoneInfo("America/Los_Angeles"))
                    )["market"]["advice"]["teams"]["Marcus"]
    h = page_advice.team_html(tv, lambda t: "")
    assert "No two-add plan beats your roster as it is." in h and "ranks higher: tap 1." in h


def test_the_front_office_reads_a_plan_row():
    """12-22: FRONT OFFICE FAILED: KeyError 'add' on the same rows (it fails softly, so no run says so loudly)."""
    from modules.hub_v2 import front_office as fo
    one = {"add": {"name": "A"}, "lines": [{"kind": "drop", "sign": "-", "name": "B"}]}
    plan = {"id": "mv1", "moves": [one], "il": [], "value": "+1%", "label": "x"}
    held = {"id": "mv2", "moves": [], "il": ["Kay Knox stays in IL this week"], "value": "+2%", "label": "y"}
    assert fo._sig(plan) == fo._sig(one) and fo._sig(held) == ()
    tv = {"head": {"adds": "", "window": ""}, "chips": [{"key": k, "chip": k} for k in ("balanced", "next", "next2")],
          "panes": {"balanced": {"rows": [held]}, "next": {"rows": [plan]}, "next2": {"rows": [dict(held, id="mv3")]}},
          "moves": {"mv2": {"head": "No add"}}}
    inp = {"advice": {"teams": {"M": tv}}}
    rows = fo.advice(inp, "M")["rows"]
    assert [(r["goal"], (r["add"] or {}).get("name"), r["stop"]) for r in rows] == \
        [("balanced", None, "Kay Knox stays in IL this week"), ("next", "A", "")]
    assert rows[1]["lines"] == one["lines"]
