"""GG1 (claude/HANDOFF_GG1_GAMES_GRID_DO_NOTHING_2026-12-30.md): the games grid shows doing nothing, then only this move.

Nick, 12-30: "the games grid shows me what my lineup looks like over the next 3 weeks if I did nothing and made no
moves, and then what it would look like if I made ONLY this one move and no other moves, which to me is the function of
the games grid." On a player back from IL: "there should also be an option to just leave the guy in IL and do nothing.
And honestly I think that should be the default setting."

The definition's own tests (modules/do_nothing.py). THE RECOUNTS: every number is recomputed here on rosters BUILT BY
HAND: the starts from the fixture's raw games and lineup_fill (_starts), the win chance and points from the week
engine's own draws (test_ab1_advice_batch._draws, _p_win), never through do_nothing or advice_v2._scores.
Made-up names only."""

from __future__ import annotations

import copy
from dataclasses import replace
from datetime import date

import numpy as np
import pytest

import advice_goals_fixture as F
import advice_v2_scenarios as S
import test_ap1_real_plans as AP
from modules import advice_goals as ag
from modules import advice_v2 as av
from modules import do_nothing as dn
from modules import gm_price as gp
from modules import gm_trade as gt
from modules.lineup_fill import exact_fill
from test_ab1_advice_batch import _draws, _p_win
from test_gd1_plan_grid import grid_world

ME = "Nick"
MGRS = list(F.OPP)
W3 = [1, 2, 3]
FAST = av.Settings(price_sims=400)
TIES = {(m, w): 0.5 for m in F.OPP for w in F.OPP[m]}
TV = {w: 0.5 for w in W3}
DAYS = [(w, d) for w in W3 for d in range(7)]
CORE = [f"Core {i}" for i in range(10)]
BENCH = ["Bench 0", "Bench 1", "Bench 2"]


# ---------------------------------------------------------------- the made-up league

def league(*, back=(1, 2), tag="O", spare=True, second=False, nurk=((1, 0), (1, 1), (1, 3), (1, 4), (2, 0), (2, 1), (2, 4), (3, 6)),
           lengths=None):
    """Nick: ten core players (one crowded day a week), three bench players, Mid Hart, Spare (one week-1 game) and, in an
    IL slot, Cal Return (out weeks `back`: he can come back at the next window, week 3 unless given). The free agent
    Nurk Addams plays four and three days in weeks 1 and 2 and one in week 3: the realistic plan cuts him for Cal's
    return, so its own grid would show no gain at all in week 3. second: also Dee Later in IL, out weeks 1-2."""
    fx = S.Fixture(weeks=(1, 2, 3), lengths=lengths)
    S.nick_core(fx, crowded=((1, 1), (2, 3), (3, 3)))
    for n in BENCH:
        fx.player(n, [(w, d) for w in W3 for d in (0, 2, 5)], 33.0, manager=ME, keep=0.3)
    fx.player("Mid Hart", [(w, d) for w in W3 for d in (1, 5)], 24.0, manager=ME, keep=0.2)
    if spare:
        fx.player("Spare", [(1, 6)], 10.0, manager=ME, keep=0.0)
    fx.player("Cal Return", [(w, d) for w in W3 for d in (1, 4, 6)], 45.0, manager=ME, il=True, keep=0.6, status=tag,
              out_weeks=list(back))
    if second:
        fx.player("Dee Later", [(w, d) for w in W3 for d in (0, 4)], 41.0, manager=ME, il=True, keep=0.5, status="O",
                  out_weeks=[1, 2])
    for m in ("Hayden", "Benton", "Garrett"):
        fx.filler(m, 15, 18.0, DAYS)
    fx.player("Nurk Addams", list(nurk), 30.0, fa=True)
    fx.player("Stash Hill", [(w, d) for w in W3 for d in (2, 6)], 36.0, fa=True, status="O", out_weeks=[1, 2, 3])
    for i in range(3):
        fx.player(f"Wire {i}", [(w, d) for w in W3 for d in (4, 6)], 20.0 - i, fa=True)
    return fx


def monday(fx, adds=2):
    return fx.inputs(horizon=(1, 2), opponents=F.OPP, adds={ME: adds, "Hayden": 0, "Benton": 0, "Garrett": 0})


NURK = av.Move(ME, "add_drop", "Nurk Addams", "Spare")


def laid(inp, moves=(NURK,), weeks=W3, **kw):
    P = av._plan(inp, av.merge_known(*[av.known_for(mo, 1) for mo in moves]))
    return P, dn.lay_out(inp, ME, dn.own_moves(list(moves), 1), weeks, P=P, **kw)


def priced(inp, lay, m=ME):
    return dn.price(inp, lay, FAST, F.OPP[m], TV)


# ---------------------------------------------------------------- the recount, never through the code under test

def _starts(fx, active, week, ws=None):
    """Starts in the week: per day, the raw games and the most seats lineup_fill gives those who play."""
    a, b = next((date.fromisoformat(w["start_date"]), date.fromisoformat(w["end_date"])) for w in fx.schedule_weeks()
                if w["week"] == week)
    by = {}
    for g in fx.games:
        d = date.fromisoformat(g["date"][:10])
        if a <= d <= b:
            by.setdefault(d, set()).update((g["home"], g["away"]))
    out = 0
    for d, teams in by.items():
        on = [n for n in active if fx.proj[n].nba_team in teams and week not in (fx.proj[n].out_weeks or ())]
        out += len(exact_fill([(n, frozenset(fx.proj[n].positions), 1.0) for n in on])[0])
    return out


def recounted(fx, inp, active, il, week, m=ME, opp=None):
    """(win chance, mean points) of a roster built by hand, against the opponent's fixture roster (or the one given)."""
    mine, _ = _draws(inp, m, active, il, week, FAST)
    o = F.OPP[m][week]
    theirs, _ = _draws(inp, o, *(opp or (fx.rosters[o]["active"], fx.rosters[o]["il"])), week, FAST)
    return _p_win(mine, theirs), float(mine.mean())


def same(d, want):
    assert float(d.wins.mean()) == pytest.approx(want[0], abs=1e-9)
    assert d.pts == pytest.approx(want[1], abs=1e-6)


@pytest.fixture(scope="module")
def case():
    fx = league()
    inp = monday(fx)
    P, lay = laid(inp)
    return fx, inp, P, lay, priced(inp, lay)


# =============================================================================
# the case itself
# =============================================================================

def test_the_realistic_plan_cuts_the_new_player_and_the_two_rosters_do_not(case):
    fx, inp, P, lay, pr = case
    assert P[3][ME]["activated"] == ["Cal Return"] and P[3][ME]["activation_drops"] == ["Nurk Addams"]
    assert "Nurk Addams" not in P[3][ME]["active"]
    now = tuple(sorted(CORE + BENCH + ["Mid Hart", "Spare"]))
    mine = tuple(sorted(CORE + BENCH + ["Mid Hart", "Nurk Addams"]))
    for w in W3:
        assert (lay.base[w].active, lay.base[w].il) == (now, ("Cal Return",))
        assert (lay.states[0].stands[w].active, lay.states[0].stands[w].il) == (mine, ("Cal Return",))
    assert lay.rental == [("Nurk Addams", 14)]
    # in the third week: more starts and a better chance, together
    assert _starts(fx, mine, 3) - _starts(fx, now, 3) == 1
    assert pr.states[0][3].wins.mean() > pr.base[3].wins.mean() and pr.states[0][3].pts > pr.base[3].pts


def test_do_nothing_only_this_move_and_every_choice_are_recounted(case):
    fx, inp, P, lay, pr = case
    assert [s.actions for s in lay.states][:2] == [(("leave", None),), (("cut", "Nurk Addams"),)]
    assert len(lay.states) == 4                                  # leave, the engine's pick, the next two closest
    now, mine = CORE + BENCH + ["Mid Hart", "Spare"], CORE + BENCH + ["Mid Hart", "Nurk Addams"]
    for w in W3:
        same(pr.base[w], recounted(fx, inp, now, ["Cal Return"], w))
        same(pr.states[0][w], recounted(fx, inp, mine, ["Cal Return"], w))
        for s, d in zip(lay.states[1:], pr.states[1:]):
            cut = s.actions[0][1]
            if w < 3:                                            # not before his window
                same(d[w], recounted(fx, inp, mine, ["Cal Return"], w))
            else:
                same(d[w], recounted(fx, inp, [n for n in mine if n != cut] + ["Cal Return"], [], w))


def test_the_engines_pick_and_the_next_two_are_the_plans_own(case):
    fx, inp, P, lay, pr = case
    cs = lay.tree[()]
    assert cs[0].kind == "leave" and not cs[0].pick
    assert cs[1].pick and cs[1].cut == P[3][ME]["activation_drops"][0] and cs[1].days == 14
    row = P[3][ME]["activation_detail"][0]
    assert [c.cut for c in cs[2:]] == [n for _v, n in row["next"]][:2]
    prot = av.protected_for(inp, ME, FAST)
    assert not {c.cut for c in cs} & (set(prot) | {"Cal Return"})
    assert all(c.more is None or c.more >= 0 for c in cs[2:])


def test_nothing_the_ranking_reads_moves(case):
    """The realistic plan's price, before and after the two rosters are priced: the same numbers to the bit."""
    fx, inp, P, lay, pr = case
    fresh = monday(league())
    a = av.price(fresh, ME, [NURK], FAST)[0]
    _P, lay2 = laid(fresh)
    priced(fresh, lay2)
    b = av.price(fresh, ME, [NURK], FAST)[0]
    assert a == b


# =============================================================================
# the GM's move card on the same league: numbers, grid and words agree
# =============================================================================

@pytest.fixture(scope="module")
def card():
    fx = league()
    inp = monday(fx)
    res = gp.price_request(inp, gp.parse("Nick: +Nurk Addams -Spare", MGRS), opponents=F.OPP, ties=TIES, settings=FAST)
    g = grid_world(fx)
    res["grid"] = gp.grid(g, ME, res)
    return fx, inp, res


def test_the_move_card_win_and_starts_move_together_and_no_split_names_the_returner(card):
    fx, inp, res = card
    now, mine = CORE + BENCH + ["Mid Hart", "Spare"], CORE + BENCH + ["Mid Hart", "Nurk Addams"]
    v = res["grid"]["view"]
    for w, x, k in zip(res["only"]["weeks"], v["weeks"], W3):
        want = (_starts(fx, now, k), _starts(fx, mine, k))
        assert res["grid"]["weeks"][k - 1]["starts"] == list(want)
        d = want[1] - want[0]
        assert x["total"] == f"{want[1]} starts" and x["change"] == ("" if not d else f"{d:+d}".replace("-", "\u2212"))
        a, b = recounted(fx, inp, now, ["Cal Return"], k)[0], recounted(fx, inp, mine, ["Cal Return"], k)[0]
        assert (w["wp_before"], w["wp_after"]) == (pytest.approx(a, abs=1e-6), pytest.approx(b, abs=1e-6))
        assert x["win"] == f"Win {round(100 * a, 9):.1f}% \u2192 {round(100 * b, 9):.1f}%"
        assert d > 0 and b > a
        assert "return" not in x["change"].lower() and "Return" not in x["who"]
    assert v["weeks"][0]["who"] == "Addams in \u00b7 Spare out" and v["weeks"][2]["who"] == v["weeks"][0]["who"]
    # the realistic plan's own week 3 stays under "total": the title odds' numbers
    assert res["total"]["weeks"][2] != res["only"]["weeks"][2]


def test_the_card_words_and_what_a_tap_draws(card):
    fx, inp, res = card
    v = res["grid"]["view"]
    s0, s1 = v["states"][0], v["states"][1]
    c = s0["cards"][0]
    assert c["title"] == "Cal Return can come off IL Mon Nov 16" and c["why"] == ""
    assert [x["t"] for x in c["choices"]][:2] == ["Leave him in IL", "Activate him, cut Addams"]
    assert [x["s"] for x in c["choices"]][:2] == ["Default", "The engine\u2019s pick \u00b7 the title odds use this"]
    assert c["note"] == "You can make no other moves until he is activated."
    assert s1["cards"][0]["note"] == "Addams would be a two-week pickup."
    assert [x["on"] for x in s1["cards"][0]["choices"]] == [False, True, False, False]
    # week 3 alone is redrawn, on the rosters built by hand
    assert s1["w"][:2] == [0, 1] and s1["w"][2] >= 3
    m = v["more"][s1["w"][2] - 3]
    n = _starts(fx, CORE + BENCH + ["Mid Hart", "Cal Return"], 3)
    assert m["of"] == 2 and m["total"] == f"{n} starts"
    assert s1["delta"]["3"] == n - _starts(fx, CORE + BENCH + ["Mid Hart", "Spare"], 3)
    txt = gp.summary_text(res)
    assert "doing nothing \u2192 only this move" in txt and "Title odds assume your injured players come back" in txt


# =============================================================================
# rule 3, a tagged returner, an open spot, two returners
# =============================================================================

def test_rule_3_a_healthy_returner_at_the_moves_window_has_to_come_off():
    """He is healthy at the window the move is made in: leaving him isn't offered, the engine's pick is the default."""
    fx = league(back=(), tag=None)
    inp = monday(fx)
    P, lay = laid(inp, steps=[av.activation_step(inp, ME)])
    r = lay.returners[0]
    assert (r.player, r.week, r.forced, r.blocks) == ("Cal Return", 1, "healthy", True)
    assert all(c.kind != "leave" for c in lay.tree[()]) and lay.states[0].picks[0].pick
    assert "Cal Return" in lay.states[0].stands[1].active and lay.states[0].stands[1].il == ()
    assert "Cal Return" in lay.base[1].il                        # doing nothing still leaves him there
    pr = priced(inp, lay)
    card = dn.states(dn.pack(pr, lambda w: av.window_day(inp.plan, w)))[0]["cards"][0]
    from modules.hub_v2 import grid as gd
    c = gd.choice_cards([card], ["Nurk Addams"], {})[0]
    assert c["title"].startswith("Cal Return has to come off IL") and "healthy player in IL blocks" in c["why"]
    assert c["choices"][0]["s"] == "Default \u00b7 the engine\u2019s pick \u00b7 the title odds use this" and c["choices"][0]["on"]


def test_a_questionable_returner_may_stay_while_the_move_is_made():
    """Tagged Q today at this window: the league lets him stay in his slot beside other moves."""
    fx = league(back=(), tag="Q")
    inp = monday(fx)
    a = inp.plan.args
    inp = replace(inp, plan=av.PlanSpec({**a, "rules": {**a["rules"], "il_eligible_tags": {"O", "OFS", "Q", "D"}}}))
    P, lay = laid(inp)
    r = lay.returners[0]
    assert r.forced == "" and lay.tree[()][0].kind == "leave"
    assert lay.states[0].stands[1].il == ("Cal Return",)
    assert r.week == 2                                           # today's tag holds him at this window; the next one can


def test_an_open_active_spot_brings_him_back_with_nobody_dropped():
    fx = league(spare=False)                                     # 14 active
    inp = monday(fx)
    P, lay = laid(inp, moves=())
    assert [c.kind for c in lay.tree[()]] == ["leave", "open"] and lay.tree[()][1].pick
    assert set(lay.states[1].stands[3].active) == set(CORE + BENCH + ["Mid Hart", "Cal Return"])
    from modules.hub_v2 import grid as gd
    card = dn.states(dn.pack(priced(inp, lay), lambda w: av.window_day(inp.plan, w)))[1]["cards"][0]
    assert gd.choice_cards([card], [], {})[0]["choices"][1]["t"] == "Activate him, nobody dropped"


def test_two_returners_every_pairing_when_it_fits_and_each_with_the_other_at_default_when_not(monkeypatch):
    fx = league(second=True)
    inp = monday(fx)
    P, lay = laid(inp)
    assert {r.player for r in lay.returners} == {"Cal Return", "Dee Later"} and not lay.capped
    acts = {s.actions for s in lay.states}
    assert len(acts) == len(lay.states) and lay.states[0].actions == (("leave", None),) * 2
    assert any(a[0][0] == "cut" and a[1][0] == "cut" for a in acts)
    for s in lay.states:                                          # never the same player cut twice, never over 15
        cuts = [c for _k, c in s.actions if c]
        assert len(set(cuts)) == len(cuts) and all(len(v.active) <= 15 for v in s.stands.values())
    full = dn.states(dn.pack(priced(inp, lay), lambda w: av.window_day(inp.plan, w)))
    for s in full:                                                # a tap leads to the choice it names
        for i, k in enumerate(s["cards"]):
            for c in k["choices"]:
                t = full[c["to"]]["cards"][i]
                got = t["choices"][t["on"]]
                assert (got["kind"], got.get("cut")) == (c["kind"], c.get("cut"))
    both = next(s for s in lay.states if all(a[0] == "cut" for a in s.actions))
    d = dn.draws(inp, ME, both.stands, [3], FAST, F.OPP[ME], TV)[3]
    same(d, recounted(fx, inp, list(both.stands[3].active), [], 3))
    monkeypatch.setattr(dn, "MAX_STATES", 4)
    small = laid(inp)[1]
    first = small.states[0].actions
    assert small.capped and all(sum(a != b for a, b in zip(s.actions, first)) <= 1 for s in small.states)
    from modules.hub_v2 import grid as gd
    cards = dn.states(dn.pack(priced(inp, small), lambda w: av.window_day(inp.plan, w)))[0]["cards"]
    assert all("with your other returning players at their defaults" in c["note"]
               for c in gd.choice_cards(cards, ["Nurk Addams"], {}, capped=True))


def test_where_the_plan_gives_his_slot_to_a_hurt_player_that_swap_is_the_pick():
    """The returner comes back at week 3 and an active player is out then: the plan has the hurt one in IL and drops no
    player for the returner (only a stand-in, who is nobody). On his roster as it stands that is a swap, and the pick."""
    fx = league()
    fx.statuses["Mid Hart"] = "O"
    fx.proj["Mid Hart"].out_weeks = [2, 3]
    inp = monday(fx)
    P, lay = laid(inp)
    v = P[3][ME]
    assert "Cal Return" in v["activated"] and "Mid Hart" in v["il"] and not set(v["activation_drops"]) & set(fx.proj)
    r = next(i for i, x in enumerate(lay.returners) if x.player == "Cal Return")
    cs = lay.tree[lay.states[0].actions[:r]]
    assert [c.kind for c in cs][:2] == ["leave", "swap"] and cs[1].cut == "Mid Hart" and cs[1].pick
    s = next(x for x in lay.states if x.actions[r] == ("swap", "Mid Hart"))
    assert "Cal Return" in s.stands[3].active and "Mid Hart" in s.stands[3].il
    assert len(s.stands[3].active) == 15 and len(s.stands[3].il) == 1
    same(dn.draws(inp, ME, s.stands, [3], FAST, F.OPP[ME], TV)[3],
         recounted(fx, inp, CORE + BENCH + ["Nurk Addams", "Cal Return"], ["Mid Hart"], 3))
    from modules.hub_v2 import grid as gd
    st = dn.states(dn.pack(priced(inp, lay), lambda w: av.window_day(inp.plan, w)))
    c = gd.choice_cards(st[0]["cards"], ["Nurk Addams"], {})[r]
    assert (c["choices"][1]["t"], c["choices"][1]["s"]) == ("Activate him, put Mid Hart in IL", "The engine\u2019s pick \u00b7 the title odds use this")


# =============================================================================
# posted moves, a stash, a package, a held start, a 14-day week
# =============================================================================

def test_a_posted_claim_is_in_both_rosters_from_its_own_window():
    fx = league()
    inp = monday(fx)
    claim = {2: {ME: {"il_place": [], "drop": ["Mid Hart"], "add": ["Wire 0"], "il_activate": []}}}
    inp = replace(inp, plan=av.PlanSpec({**inp.plan.args, "known": claim}))
    P, lay = laid(inp)
    pr = priced(inp, lay)
    now = CORE + BENCH + ["Mid Hart", "Spare"]
    later = CORE + BENCH + ["Wire 0", "Spare"]
    assert set(lay.base[1].active) == set(now) and set(lay.base[2].active) == set(lay.base[3].active) == set(later)
    swap = lambda r: [n for n in r if n != "Spare"] + ["Nurk Addams"]                       # noqa: E731
    for w, r in ((1, now), (2, later), (3, later)):
        same(pr.base[w], recounted(fx, inp, r, ["Cal Return"], w))
        same(pr.states[0][w], recounted(fx, inp, swap(r), ["Cal Return"], w))
    from modules.hub_v2 import grid as gd
    g = grid_world(fx)
    N = dn.pack_nothing(lay.base, pr.base, dn.today(inp, ME))
    v = gd.nothing_view(g.src, ME, gd.plan_weeks_of(g.wk_dates, W3, g.today), N, g.today, (g.fa_av,), {})
    assert [x["who"] for x in v] == [gd.NO_CHANGES, "Wire 0 in \u00b7 Hart out", gd.NO_CHANGES]


def test_a_stash_straight_to_il_changes_nothing_until_he_can_play():
    fx = league()
    inp = monday(fx)
    mv = av.Move(ME, "il_stash", "Stash Hill", None)
    P, lay = laid(inp, moves=(mv,))
    pr = priced(inp, lay)
    for w in W3:
        assert set(lay.states[0].stands[w].il) == {"Cal Return", "Stash Hill"}
        same(pr.states[0][w], recounted(fx, inp, CORE + BENCH + ["Mid Hart", "Spare"], ["Cal Return", "Stash Hill"], w))
        assert float(pr.states[0][w].wins.mean()) == float(pr.base[w].wins.mean())


def test_a_package_moves_both_players_at_once():
    fx = league()
    inp = monday(fx)
    mvs = (NURK, av.Move(ME, "add_drop", "Wire 0", "Mid Hart"))
    P, lay = laid(inp, moves=mvs)
    pr = priced(inp, lay)
    r = CORE + BENCH + ["Nurk Addams", "Wire 0"]
    for w in W3:
        assert set(lay.states[0].stands[w].active) == set(r)
        same(pr.states[0][w], recounted(fx, inp, r, ["Cal Return"], w))


def test_a_14_day_week_counts_once_with_all_its_days():
    more = [(3, d) for d in range(7, 14)]
    fx = league(lengths={3: 14})
    for n in BENCH:                                              # their second seven days
        for _w, d in more[::2]:
            fx.games.append({"date": S.day(3, d).isoformat() + "T00:00:00Z", "home": fx.proj[n].nba_team,
                             "away": "Z" + fx.proj[n].nba_team})
    inp = monday(fx)
    P, lay = laid(inp)
    pr = priced(inp, lay)
    mine = CORE + BENCH + ["Mid Hart", "Nurk Addams"]
    same(pr.states[0][3], recounted(fx, inp, mine, ["Cal Return"], 3))
    g = grid_world(fx)
    from modules.hub_v2 import grid as gd
    N = dn.pack_nothing(lay.base, pr.base, dn.today(inp, ME))
    wks = gd.plan_weeks_of(g.wk_dates, W3, g.today)
    v = gd.only_view(g.src, ME, wks, N, dn.states(dn.pack(pr, lambda w: av.window_day(inp.plan, w))),
                     gd.nothing_view(g.src, ME, wks, N, g.today, (g.fa_av,), {}), lambda n: list(fx.proj[n].positions),
                     ["Nurk Addams"], (g.fa_av,), {})
    assert len(v["weeks"]) == 3 and len(v["weeks"][2]["cells"]) == 14
    assert v["weeks"][2]["total"] == f"{_starts(fx, mine, 3)} starts"


def test_a_held_start_reads_the_same_two_rosters(monkeypatch):
    """AP1: an option that holds a returner this week. His roster as it stands is the same; he stays in IL, and only the
    windows after the hold offer him."""
    monkeypatch.setattr(S, "MANAGERS", AP.TEAMS)
    inp = AP.inputs(AP.world(full=True))
    h = av.held_start(inp, AP.ME)
    assert h is not None and dn.origin(h) is inp
    D0, D1 = dn.nothing(inp, AP.ME, W3), dn.nothing(h, AP.ME, W3)
    assert D0 == D1 and "Kay Knox" in D0[1].il
    mo = av.Move(AP.ME, "add_drop", "Gil Darden", "Vic Dunn")
    P = av._plan(h, av.known_for(mo, 1))
    lay = dn.lay_out(h, AP.ME, dn.own_moves([mo], 1), W3, P=P, held={"Kay Knox": 1})
    assert "Kay Knox" in lay.states[0].stands[1].il and "Gil Darden" in lay.states[0].stands[1].active
    assert all(r.week > 1 for r in lay.returners if r.player == "Kay Knox")
    assert [c.kind for c in lay.tree[()]][0] == "leave"


def test_a_move_that_needs_his_slot_says_so(monkeypatch):
    """Both IL slots taken and the move puts a third player there. Kay Knox is back this Saturday and still tagged O, so
    the league would let him stay; but the slot is needed, so he is activated and the card says why."""
    monkeypatch.setattr(S, "MANAGERS", AP.TEAMS)
    fx = AP.world(full=True)
    fx.player("Long Gone", [(w, 1) for w in AP.WEEKS], 20.0, manager=AP.ME, il=True, keep=0.1, status="O",
              out_weeks=list(AP.WEEKS))
    inp = AP.inputs(fx)
    mv = av.Move(AP.ME, "il_add", "Gil Darden", None, "Ky Irwin")
    lay = dn.lay_out(inp, AP.ME, dn.own_moves([mv], 1), W3, P=av._plan(inp))
    assert ("Kay Knox", 1, False) in [(r.player, r.week, r.blocks) for r in lay.returners]
    assert all(set(s.stands[1].il) == {"Long Gone", "Ky Irwin"} for s in lay.states)
    opp = {w: AP.OPP[AP.ME][w] for w in W3}
    st = dn.states(dn.pack(dn.price(inp, lay, FAST, opp, TV), lambda w: av.window_day(inp.plan, w)))
    c = next(x for x in st[0]["cards"] if x["player"] == "Kay Knox")
    assert c["forced"] == "slot" and all(x["kind"] != "leave" for x in c["choices"])
    from modules.hub_v2 import grid as gd
    assert "This move needs his IL slot." in [x["why"] for x in gd.choice_cards(st[0]["cards"], ["Gil Darden"], {})]


# =============================================================================
# the trade, where the two sides meet
# =============================================================================

def test_a_trades_week_the_two_sides_meet_adds_to_100():
    fx = league()
    inp = monday(fx)
    trade = gt.Trade(a=ME, b="Hayden", a_gets=("Hayden 0",), b_gets=("Mid Hart",), a_picks=(), b_picks=(), drops={},
                     window_week=1, window_day=S.day(1, 0), request="Nick trade Hayden: x")
    out, plans = gt.do_nothing_weeks(inp, trade, W3, F.OPP, TIES, ag.NoiseRules(2.0, 0.01, 0.01, 0.005), FAST)
    assert set(plans) == {ME, "Hayden"}
    a, b = out["weeks"][ME], out["weeks"]["Hayden"]
    assert a[0]["opponent"] == "Hayden" and b[0]["opponent"] == ME
    for k in ("before", "after"):
        assert a[0][k] + b[0][k] == pytest.approx(1.0, abs=2e-6)
    mine = [n for n in CORE + BENCH + ["Mid Hart", "Spare"] if n != "Mid Hart"] + ["Hayden 0"]
    his = [f"Hayden {i}" for i in range(1, 15)] + ["Mid Hart"]
    now = CORE + BENCH + ["Mid Hart", "Spare"]
    assert a[0]["after"] == pytest.approx(recounted(fx, inp, mine, ["Cal Return"], 1, opp=(his, []))[0], abs=1e-6)
    assert a[0]["before"] == pytest.approx(recounted(fx, inp, now, ["Cal Return"], 1)[0], abs=1e-6)
    # a week against someone else: the opponent as he is
    assert a[1]["after"] == pytest.approx(recounted(fx, inp, mine, ["Cal Return"], 2)[0], abs=1e-6)


# =============================================================================
# Advice's pass over a run's listed moves
# =============================================================================

def _entry(*opts):
    return {"options": [dict(kind=o.kind, add=o.add, drop=o.drop, to_il=o.to_il, followup_drop=None, title_odds=0.01,
                             dwp_grid={"1": 0.02}, rank=i + 1) for i, o in enumerate(opts)], "closest": None}


def test_the_pass_adds_its_own_keys_and_touches_no_other(monkeypatch):
    inp = monday(league())
    second = av.Move(ME, "add_drop", "Wire 0", "Spare")
    ents = {m: [] for m in MGRS}
    ents[ME] = [_entry(NURK, second), _entry(NURK)]
    was = copy.deepcopy(ents)
    out = dn.advice_pass(inp, ents, W3, FAST, F.OPP, TIES)
    assert out["errors"] == [] and out["trimmed"] == {} and set(out["nothing"]) == set(MGRS)
    assert len(out["only"][ME]) == 2                             # a move listed twice is priced once
    assert ents[ME][0]["options"][0]["only"] == ents[ME][1]["options"][0]["only"] != ents[ME][0]["options"][1]["only"]
    for e in ents[ME]:
        for d in e["options"]:
            d.pop("only")
    assert ents == was
    # past the room: fewer choices, never fewer moves, and it says so
    monkeypatch.setattr(dn, "TEAM_STATES", 5)
    small = dn.advice_pass(inp, ents, W3, FAST, F.OPP, TIES)
    assert small["trimmed"][ME] and set(small["only"][ME]) == set(out["only"][ME])
    assert all(1 <= len(v["states"]) <= 2 for v in small["only"][ME].values())
    assert small["only"][ME]["o1"]["states"][0] == out["only"][ME]["o1"]["states"][0]


def test_a_move_that_fails_is_named_and_the_others_stand():
    inp = monday(league())
    ents = {m: [] for m in MGRS}
    ents[ME] = [_entry(NURK, av.Move(ME, "add_drop", "Nobody Atall", "Spare"))]
    out = dn.advice_pass(inp, ents, W3, FAST, F.OPP, TIES)
    assert len(out["errors"]) == 1 and "Nobody Atall" in out["errors"][0]
    a, b = ents[ME][0]["options"]
    assert a["only"] in out["only"][ME] and "only" not in b


def test_missing_inputs_raise_never_default():
    inp = monday(league())
    with pytest.raises(dn.NothingError):
        dn.nothing(inp, "Nobody", W3)
    with pytest.raises(dn.NothingError):
        dn.nothing(inp, ME, [0, 1])
    with pytest.raises(dn.NothingError):
        dn.draws(inp, ME, dn.nothing(inp, ME, W3), W3, FAST, {1: "Hayden"}, TV)
    with pytest.raises(dn.Illegal):                              # sixteen active
        dn.lay_out(inp, ME, dn.own_moves([av.Move(ME, "add_open", "Nurk Addams", None)], 1), W3, P=av._plan(inp))


def test_a_week_with_no_matchup_has_points_and_no_chance():
    inp = monday(league())
    D = dn.nothing(inp, ME, W3)
    got = dn.week_numbers(dn.draws(inp, ME, D, W3, FAST, {1: "Hayden", 2: None, 3: "Benton"}, TV))
    assert got["2"]["wp"] is None and got["2"]["pts"] > 0
    assert np.isfinite(got["1"]["wp"])
