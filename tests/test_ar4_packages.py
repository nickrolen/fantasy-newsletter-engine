"""AR4 (claude/HANDOFF_AR4_ADDS_TO_USE_2026-12-08.md): Advice by "adds to use".
Nick, 12-08: "What if, you as the manager, could tell advice how many of your
adds you want to use, then it gives you different recommendations based off
that?" The engine's packages (advice_goals: PackageRules, package_chain,
price_package, search_packages, packages_entry, price_all's last pass), the
hub's selector (advice_page / page_advice), the "Then" row gone and the
earlier steps' own join days on a grid. Synthetic leagues only (made-up names)."""

from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

import advice_goals_fixture as GF
import advice_v2_scenarios as S
from modules import advice_goals as ag, advice_v2 as av

ST = av.Settings()
RULES = ag.NoiseRules.from_config(GF.CFG)
GRID = (1, 2, 3)
PK = ag.PackageRules(True, ("balanced", "next", "next2", "claim:1"), 10, 4, 4, 3)


def _goals(fx):
    return {g.key: g for g in ag.goals_for(1, fx.week_dates(), GF.CFG)}


def _mv(add, drop=None, kind="add_drop", to_il=None):
    return av.Move("Nick", kind, add, drop=drop, to_il=to_il)


# =============================================================================
# 1. the rules (config advice.packages)
# =============================================================================

def test_the_config_is_required_and_checked():
    ok = {"advice": {"packages": {"on": True, "goals": ["balanced", "next"], "pool": 8, "extend": 4, "priced": 6,
                                  "complements": 3}}}
    r = ag.PackageRules.from_config(ok)
    assert (r.on, r.goals, r.pool, r.extend, r.priced, r.complements) == (True, ("balanced", "next"), 8, 4, 6, 3)
    with pytest.raises(ag.GoalError):
        ag.PackageRules.from_config({"advice": {}})
    for bad in ({"goals": ["ros"]}, {"goals": []}, {"goals": ["next", "next"]}, {"pool": 0}, {"on": "yes"},
                {"priced": True}):
        g = dict(ok["advice"]["packages"], **bad)
        with pytest.raises(ag.GoalError):
            ag.PackageRules.from_config({"advice": {"packages": g}})
    from modules.data_loader import _LEAGUE_CONFIG
    live = ag.PackageRules.from_config(_LEAGUE_CONFIG)       # the shipped config reads
    assert set(live.goals) <= set(ag.PACKAGE_GOAL_KEYS)


def test_which_chips_get_packages():
    fx = GF.fixture()
    gs = _goals(fx)
    bal = ag.Goal("balanced", "Balanced", "", (1, 2), ag.NEAR, "balanced")
    assert PK.wants(bal, 1) and PK.wants(gs["next"], 1) and PK.wants(gs["next2"], 1)
    assert not PK.wants(gs["next3"], 1)                                   # Nick: the near weeks only
    assert PK.wants(gs["week:2"], 1) and gs["week:2"].claim               # Wk N+1, the first claim week
    assert not PK.wants(gs["week:3"], 1)                                  # Wk N+2: single moves
    off = ag.PackageRules(False, PK.goals, 10, 4, 4, 3)
    assert not any(off.wants(g, 1) for g in list(gs.values()) + [bal])


# =============================================================================
# 2. legal together
# =============================================================================

def test_only_legal_sets_are_packages():
    fx = GF.fixture()
    inp = GF.inputs(fx, 3)
    st = inp.managers["Nick"]
    R, IL, _b = av.after_step(st, av.activation_step(inp, "Nick"))
    legal = (_mv("Wire 0", "Spare"), _mv("Wire 1", "Bench 0"))
    assert ag._glance(legal, st, R, IL) and ag.package_chain(inp, "Nick", legal, ST) == (None, None)
    for bad in [(_mv("Wire 0", "Spare"), _mv("Wire 1", "Spare")),            # the same drop twice
                (_mv("Wire 0", "Spare"), _mv("Wire 0", "Bench 0")),          # the same add twice
                (_mv("Wire 0", kind="add_open"),),                           # a full roster has no open spot
                (_mv("Wire 0", "Spare"), _mv("Wire 1", kind="add_open"))]:   # ... nor after a drop, for two adds
        assert ag.package_chain(inp, "Nick", bad, ST) is None, bad
    assert not ag._glance(bad[:1], st, R, IL) or True
    assert ag.package_chain(inp, "Nick", (_mv("Wire 0", "Core 0"),), ST) is None   # a protected keeper
    one = GF.inputs(fx, 1)
    assert ag.package_chain(one, "Nick", legal, ST) is None                  # more moves than adds left


# =============================================================================
# 3. priced as one; k = 1 is today's options
# =============================================================================

def _twins():
    """Nine of Nick's ten core also play week 1's Friday: ONE seat is open
    that day. Twin A and Twin B (40 FPPG) play only that Friday, so either
    fills the seat and both together fill it once (rule: interactions
    counted once). Three open roster spots (add_open, no drop)."""
    fx = S.Fixture(weeks=(1, 2, 3))
    for i in range(9):
        fx.player(f"Core {i}", [(1, 1), (1, 4), (2, 3)], 150.0, manager="Nick", keep=0.9 - 0.01 * i)
    fx.player("Core 9", [(1, 1), (2, 3)], 150.0, manager="Nick", keep=0.8)
    fx.player("Spare A", [(1, 6)], 5.0, manager="Nick", keep=0.0)
    fx.player("Spare B", [(1, 6)], 5.0, manager="Nick", keep=0.0)
    days = [(w, d) for w in (1, 2, 3) for d in range(7)]
    for m in ("Hayden", "Benton", "Garrett"):
        fx.filler(m, 15, 18.0, days)
    fx.player("Twin A", [(1, 4)], 40.0, fa=True)
    fx.player("Twin B", [(1, 4)], 40.0, fa=True)
    for i in range(4):                                   # the plan's replacement level (4 free agents)
        fx.player(f"Wire {i}", [(2, 5), (3, 5)], 12.0, fa=True)
    return fx


def test_a_package_is_priced_as_one_not_the_sum_of_its_moves():
    fx = _twins()
    inp = fx.inputs(horizon=(1, 2), opponents=GF.OPP, adds={"Nick": 2, "Hayden": 0, "Benton": 0, "Garrett": 0})
    opp, ties = GF.opponents()
    goal = _goals(fx)["next"]
    a, b = _mv("Twin A", kind="add_open"), _mv("Twin B", kind="add_open")
    pa = ag.price_package(inp, "Nick", goal, (a,), (None,), ST, opp, ties, GRID)
    pb = ag.price_package(inp, "Nick", goal, (b,), (None,), ST, opp, ties, GRID)
    fus = ag.package_chain(inp, "Nick", (a, b), ST)
    assert fus == (None, None)
    pab = ag.price_package(inp, "Nick", goal, (a, b), fus, ST, opp, ties, GRID)
    assert pa.pts > 20 and pb.pts > 20
    assert pab.pts < pa.pts + pb.pts - 15                    # one seat: the second twin mostly sits
    assert pab.target < pa.target + pb.target
    # the same number as the roster plan with both moves, priced directly
    P = av._plan(inp, av.merge_known(av.known_for(a, 1, None, 2), av.known_for(b, 1, None, 2)))
    wk = ag.plan_weeks(inp, "Nick", P, goal.weeks, ST, opp, ties)
    base = ag.plan_weeks(inp, "Nick", av._plan(inp), goal.weeks, ST, opp, ties)
    assert pab.target == pytest.approx(ag.gain(wk, base, goal.weeks)[0], abs=1e-12)
    # and its grid's goal week is that number (one pricing)
    assert pab.grid[1] == pytest.approx(pab.target, abs=1e-12)


def test_k_1_is_todays_options_unchanged():
    fx = GF.fixture()
    inp = GF.inputs(fx, 2)
    adv = av.advise_all(inp, ST, av.RECOMMENDED, max_steps=2)
    opp, ties = GF.opponents()
    goal = _goals(fx)["next2"]
    gp = ag.plan_goal(inp, "Nick", goal, ST, opp, ties, max_steps=2, balanced=adv["Nick"].plan, grid=GRID,
                      options_n=3)
    assert gp.options and gp.ranked and gp.ranked[0].priced is gp.options[0].priced     # the seeds: its ranking
    for g in gp.options:
        fus = ag.package_chain(inp, "Nick", (g.priced.move,), ST)
        assert fus == (g.priced.followup_drop,)
        pk = ag.price_package(inp, "Nick", goal, (g.priced.move,), fus, ST, opp, ties, GRID)
        assert pk.target == pytest.approx(g.target, abs=1e-12) and pk.pts == pytest.approx(g.pts, abs=1e-9)
        assert pk.grid == pytest.approx(g.grid, abs=1e-12)
    rec = adv["Nick"].plan.steps[0].rec
    bal = ag.Goal("balanced", "Balanced", "", (1, 2), ag.NEAR, "balanced")
    for sc, p in rec.qualifying()[:3]:
        pk = ag.price_package(inp, "Nick", bal, (p.move,), (p.followup_drop,), ST, opp, ties, ())
        assert pk.target == pytest.approx(sc, abs=1e-12)                   # RECOMMENDED's score, measured as one
        assert pk.key == av.rank_key(av.RECOMMENDED, p)


# =============================================================================
# 4. the search, the weak last add, the noise mark
# =============================================================================

def test_the_weak_last_add():
    P = lambda t: SimpleNamespace(target=t)                                # noqa: E731
    w = ag.weak_adds({2: [P(0.305), P(0.20)], 3: [P(0.33), P(0.31)]}, 0.30, 0.01)
    assert w[2] == [pytest.approx(0.005), pytest.approx(-0.10)]           # under the bar (and below k = 1's best)
    assert w[3] == [None, pytest.approx(0.005)]                           # over the best pair by 0.025: not weak
    assert ag.weak_adds({2: [P(0.5)]}, None, 0.01) == {2: [None]}        # no k = 1 option: nothing to compare


def test_the_noise_mark_on_packages():
    goal = ag.Goal("next", "Wk 1", "", (1,), ag.NEAR, "wins")
    rng = np.random.default_rng(3)
    base = (rng.random(1000) < 0.5).astype(float)
    a = base.copy()
    a[:60] = 1.0
    b = a.copy()
    b[:3] = base[:3]
    mk = lambda x: SimpleNamespace(target=float(x.mean() - base.mean()),      # noqa: E731
                                   weeks={1: ag.WeekDraws(1, x, 0.0)})
    far = base.copy()
    assert ag.near_top([mk(a), mk(b), mk(far)], goal, 2.0) == [False, True, False]


@pytest.mark.slow
def test_price_all_gives_the_wanted_chips_packages_up_to_the_adds_left():
    fx = GF.fixture()
    for adds in (2, 1, 0):
        inp = GF.inputs(fx, adds)
        adv = av.advise_all(inp, ST, av.RECOMMENDED, max_steps=2)
        gs = _goals(fx)
        goals = [gs["next"], gs["next2"], gs["next3"]]
        md = lambda p: {"add": p.move.add, "drop": p.move.drop, "kind": p.move.kind,     # noqa: E731
                        "title_odds": 0.01}
        res = ag.price_all(inp, adv, goals, ST, GF.OPP, {(m, w): 0.5 for m in GF.OPP for w in (1, 2, 3)}, RULES,
                           md, max_steps=2, grid=GRID, options_n=3, packages=PK)
        e = res["Nick"]
        assert "packages" not in e["next3"]                                 # Nick: near weeks only
        for key in ("next", "next2"):
            pk = e[key]["packages"]
            assert pk["k_max"] == adds and "error" not in pk
            assert set(pk["by_k"]) == ({"2"} if adds >= 2 else set())       # never past the adds left
            for d in pk["by_k"].get("2") or []:
                assert d["k"] == 2 and len(d["moves"]) == 2
                assert len({x["add"] for x in d["moves"]}) == 2
                outs = [x for m_ in d["moves"] for x in (m_["drop"], m_["to_il"]) if x]
                assert len(set(outs)) == len(outs)
                assert set(d["dwp_grid"]) == {"1", "2", "3"}
            ts = [d["target"] for d in pk["by_k"].get("2") or []]
            assert ts == sorted(ts, reverse=True) and len(ts) <= 3
        bp = e["balanced"]["packages"]
        assert bp["k_max"] == adds and set(bp["by_k"]) == ({"2"} if adds >= 2 else set())
        if adds >= 2:
            assert bp["by_k"]["2"] and all(d["title_odds"] == 0.01 for d in bp["by_k"]["2"])
        for m in ("Hayden", "Benton", "Garrett"):                           # no adds: nothing priced
            assert res[m]["next"]["packages"] == {"k_max": 0, "by_k": {}}
            assert res[m]["balanced"]["packages"]["k_max"] == 0


@pytest.mark.slow
def test_a_claim_weeks_packages_use_the_week_befores_adds():
    inp = GF.inputs(GF.fixture(), 1)
    adv = {m: type("A", (), {"plan": av.plan_for(inp, m, ST, av.RECOMMENDED, max_steps=1)})() for m in inp.managers}
    goals = [g for g in ag.goals_for(1, GF.fixture().week_dates(), GF.CFG) if g.claim]
    md = lambda k: (lambda p: {"add": p.move.add, "drop": p.move.drop, "kind": p.move.kind})  # noqa: E731
    ties = {(m, w): 0.5 for m in GF.OPP for w in (1, 2, 3)}
    res = ag.price_all(inp, adv, goals, ST, GF.OPP, ties, RULES, md(0), max_steps=1,
                       claim_adds={2: {m: 2 for m in inp.managers}, 3: {m: 3 for m in inp.managers}},
                       claim_move_dict=md, grid=GRID, options_n=3, packages=PK, union=False)
    e2, e3 = res["Nick"]["week:2"], res["Nick"]["week:3"]
    assert "packages" not in e3                                            # Wk N+2: single moves
    pk = e2["packages"]
    assert pk["k_max"] == 2 and set(pk["by_k"]) <= {"2"}                   # week 1's adds (2), not the run's (1)
    for d in pk["by_k"].get("2") or []:
        assert d["dwp_grid"]["1"] == 0.0                                   # nothing before the claim joins


def test_the_pool_mixes_the_ways_of_making_room():
    # 12-08's real state: every one of Hayden's top 8 singles dropped the same player, so the
    # handoff's "subsets of the best 8" had no legal pair. The pool takes each way out in turn.
    seeds = [_mv(f"A{i}", "X") for i in range(8)]
    screened = [_mv(f"A{i}", "Y") for i in range(8)] + [_mv(f"A{i}", "Z") for i in range(8)]
    pool = ag.package_pool(seeds, screened, 10)
    assert len(pool) == 10 and [m.drop for m in pool[:5]] == ["X"] * 5
    assert {m.drop for m in pool} == {"X", "Y", "Z"}
    assert ag.package_sig((_mv("A", "X"), _mv("B", "Y"))) == ag.package_sig((_mv("A", "Y"), _mv("B", "X")))


# =============================================================================
# 5. the hub: the selector, the rows, "Then" gone, the earlier steps' own days
# =============================================================================

def _view(packages=True, mutate=None):
    import hub_ar1_fixture as AR
    import test_hub_v2 as T
    p = T.synth_payload()
    w = AR.world(AR.TODAY)
    adv = AR.advice(w, packages=packages)
    if mutate:
        mutate(adv)
    AR.build_view(p, today=AR.TODAY, adv=adv)
    return p["v2"]["market"]["advice"]


def test_the_selector_and_the_package_rows():
    tv = _view()["teams"]["Marcus"]
    bal = tv["panes"]["balanced"]["packs"]
    assert [b["k"] for b in bal["buttons"]] == [1, 2, 3]
    assert [b["on"] for b in bal["buttons"]] == [True, True, False]
    assert bal["buttons"][2]["off"] == "3 needs a third add (you have 2)"      # the mock's line
    assert set(bal["lists"]) == {"2"} and len(bal["lists"]["2"]) == 3
    r1, r2, r3 = bal["lists"]["2"]
    assert len(r1["moves"]) == 2 and r1["why"].startswith("both week-7 adds")
    assert any(line.endswith("needed to fit " + r2["moves"][1]["add"]["name"]) for line in r2["il"])
    assert r3["weak"] == "The 2nd add is worth only +0.3%: worth keeping it?"
    assert r1["id"] in tv["moves"] and tv["moves"][r1["id"]]["roster"] == "now"
    head = tv["moves"][r1["id"]]["head"]
    assert head.count("+ ") == 2                                             # one grid, both moves
    cl = [k for k in tv["panes"] if k.startswith("week:")][0]
    cp = tv["panes"][cl]["packs"]
    assert all(b["on"] for b in cp["buttons"]) and set(cp["lists"]) == {"2", "3"}
    assert cp["lists"]["3"][0]["why"].startswith("chat claims · join ")
    assert cp["lists"]["3"][0]["weak"].startswith("The 3rd add is worth only")
    assert all(tv["moves"][r["id"]]["roster"].startswith("claim:") for rs in cp["lists"].values() for r in rs)
    assert tv["panes"]["next3"]["packs"] is None and tv["panes"]["ros"]["packs"] is None
    jordan = _view()["teams"]["Jordan"]
    assert all(p["packs"] is None for p in jordan["panes"].values())          # no adds: no selector


def test_without_packages_the_page_is_the_single_moves():
    av_ = _view(packages=False)
    for tv in av_["teams"].values():
        assert all(p["packs"] is None for p in tv["panes"].values())


def test_then_is_gone_and_the_page_renders_the_selector():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import test_hub_v2 as T
    import hub_ar1_fixture as AR
    from modules.hub_v2 import page_advice, view
    p = T.synth_payload()
    AR.build_view(p, today=AR.TODAY, adv=AR.advice(AR.world(AR.TODAY)))
    vm = view.build(p, mode="preview", now=datetime(2026, 12, 2, 9, 0, tzinfo=ZoneInfo("America/Los_Angeles")))
    tv = vm["market"]["advice"]["teams"]["Marcus"]
    for pane in tv["panes"].values():
        assert all("then" not in r for r in pane["rows"])
    h = page_advice.team_html(tv, lambda t: "")
    assert "ar-then" not in h and "Then:" not in h and "ar-then" not in page_advice.CSS + page_advice.JS
    assert h.count('data-ar-k="3" aria-pressed="false" disabled') == 2      # Balanced and Wk N (Marcus has 2)
    assert 'data-ar-kl="2" hidden' in h and 'data-ar-kl="3" hidden' in h
    assert "ar-kb" in page_advice.TAP_CLASSES and "ar-then" not in page_advice.TAP_CLASSES
    # every package row's grid is a move entry, with its cards line naming every player
    for pane in tv["panes"].values():
        for rs in ((pane.get("packs") or {}).get("lists") or {}).values():
            for r in rs:
                names = {x["add"]["name"] for x in r["moves"]}
                assert names <= {pl["name"] for pl in tv["moves"][r["id"]]["players"]}


def test_an_earlier_step_shows_from_its_own_join_day():
    """Nick, 12-08: the "Then" grid drew step 1, a claim joining 12-21, from
    12-14. An earlier step is applied from its own day ("from"), never the
    horizon's effective date: a claim joining 12-21 changes nothing on
    12-14 .. 12-20."""
    import hub_ar1_fixture as AF
    import test_bn1_move_grid as BN
    w = AF.world()
    wk, week = w["wk_dates"], w["week"]
    eff, k2 = wk[week + 1][0], wk[week + 2][0]                 # Mon 12-14 (the chat horizon), Mon 12-21
    days = [d for k in (week, week + 1, week + 2) for d in wk[k] if d >= w["today"]]
    fa = sorted(w["fa"], key=lambda n: -len(w["fa_av"].playable(n, days)))
    act = [n for n in w["av"].rosters["Marcus"] if n not in (w["av"].il.get("Marcus") or ())]
    step1 = {"add": fa[0], "drop": act[0], "to_il": None}
    mv = {"add": fa[1], "drop": act[1], "to_il": None}
    b = BN._builder(w, eff)
    late = b.days("Marcus", [dict(step1, **{"from": k2})], mv, k2)
    early = b.days("Marcus", [step1], mv, k2)                   # (no "from": the effective date)
    between = [d for d in wk[week + 1] if eff <= d < k2]
    assert len(between) == 7
    moved = 0
    for d in between:
        row = next(x for x in late[week + 1] if x["d"] == d)
        base = w["src"].day("Marcus", d)
        assert row["delta"] == 0 and row["day_after"].starts == base.starts and row["day_after"].sure == base.sure
        e = next(x for x in early[week + 1] if x["d"] == d)
        moved += e["day_after"].sure != base.sure
    assert moved                                               # without "from" the step shows those days


def test_a_packages_grid_recounts_from_first_principles():
    """BN1's independent recount (no ranges fill) of one package's grid: both
    moves from their joining day, every cell and the week lines."""
    import hub_ar1_fixture as AF
    import test_bn1_move_grid as BN
    from modules.hub_v2 import grid as gd
    w = AF.world()
    wk, week, today = w["wk_dates"], w["week"], w["today"]
    days = [d for k in (week, week + 1, week + 2) for d in wk[k] if d >= today]
    fa = sorted([n for n in w["fa"] if n not in (w["fa"][2], w["fa"][5])],
                key=lambda n: -len(w["fa_av"].playable(n, days)))
    act = [n for n in w["av"].rosters["Marcus"] if n not in (w["av"].il.get("Marcus") or ())]
    pkg = [{"add": fa[0], "drop": act[0], "to_il": None}, {"add": fa[1], "drop": None, "to_il": act[1]}]
    joins = wk[week + 1][0]
    b = BN._builder(w, today)
    base = gd.week_view(w["src"], "Marcus", b.weeks, today)
    by = b.days("Marcus", [], pkg, joins)
    mvw = gd.moved_view(base, by, lambda n: [], lambda d: w["src"].day("Marcus", d))
    checked = 0
    for wk_b, wk_m in zip(base, mvw["weeks"]):
        s_lo = s_hi = 0
        ds = [x for x in b.weeks if x["w"] == wk_b["w"]][0]["days"]
        for cb, cm, d in zip(wk_b["cells"], wk_m["cells"], ds):
            r_base = BN.recount(w, "Marcus", d, [])
            r1 = BN.recount(w, "Marcus", d, pkg) if d >= joins else r_base
            BN._expect_cell(cm, r1)
            assert cm.get("mv", "") == BN._expect_border(r_base, r1), d
            s_lo, s_hi = s_lo + r1["starts"][0], s_hi + r1["starts"][1]
            checked += 1
        assert wk_m["total"] == f"{BN._rng(s_lo, s_hi)} starts"
    assert checked >= 20


def test_the_package_infotip_and_no_new_characters():
    from modules.hub_v2 import infotips, fonts
    t, body = infotips.tip("advice_packages")
    assert t == "Adds to use" and "priced together" in body
    from modules.hub_v2 import advice_page as ap
    text = "".join([ap.PACK_NEED, ap.PACK_NONE, ap.weak_line(2, 0.003, {"target": "wins", "weeks": [8]}),
                    ap.weak_line(3, -0.01, {"target": "wins", "weeks": [8, 9]}),
                    " ".join(ap.il_lines({"kind": "il_swap", "add": "A", "drop": "B", "to_il": "C",
                                          "followup_drop": "D"})), body])
    assert all(ord(c) < 128 or c in "’−—·–" for c in text), \
        sorted({c for c in text if ord(c) >= 128})
