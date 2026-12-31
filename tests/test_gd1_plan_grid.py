"""GD1 (claude/HANDOFF_GD1_PRICING_CARDS_AND_GRIDS_2026-12-21.md): the pricing cards get three weeks and the
games grid; Advice's grid and its win % read ONE roster plan.

    s.3  Nick, 12-21: "+RJ Barrett, IL Jalen Johnson, -Franz Wagner" showed +4 starts in week 10 but -4.0% win:
         the grid kept Franz in his IL slot through week 10; the win % priced his 12-28 return. Here the same
         shape on a made-up league: two out players, one in IL due back at the next window, a move that drops
         him. The grid (the GM's card and Advice's move grid) and the win % now move the same way every week,
         and the grid of the old way is shown to disagree (the bug, reproduced).
    s.1  the move card's grid: the hub's own cells (the shared source), the week totals and borders; three weeks.
    s.2  the trade: three weeks reported, both teams' grids from the same source, his team first on the card.
    s.4  the IL choice: tested in test_gd1_il_swap.py.
Made-up names only (the synthetic league of tests/advice_v2_scenarios.py)."""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import advice_goals_fixture as F                       # noqa: E402
import advice_v2_scenarios as S                        # noqa: E402
from modules import advice_v2 as av                    # noqa: E402
from modules import gm_price as gp                     # noqa: E402
from modules.data_loader import MANAGERS               # noqa: E402

M = list(MANAGERS)
TIES = {(m, w): 0.5 for m in F.OPP for w in F.OPP[m]}
RSQ = "\u2019"


# =============================================================================
# the made-up league, and its grid world (Team > Schedule's Availability on the same players and games)
# =============================================================================

def shape_1221():
    """12-21's shape. Nick: ten core players (one crowded day a week), three bench players, Spare (one week-1
    game), Jay Jonsen (active, O, out weeks 1-2) and Fran Wagoner in an IL slot (O, out week 1 only: back at
    week 2's window, three games a week). The free agent Arjay Barrow plays two games every week."""
    fx = S.Fixture(weeks=(1, 2, 3))
    S.nick_core(fx, crowded=((1, 1), (2, 3), (3, 3)))
    for i in range(3):
        fx.player(f"Bench {i}", [(w, d) for w in (1, 2, 3) for d in (0, 2, 5)], 33.0, manager="Nick", keep=0.3)
    fx.player("Jay Jonsen", [(w, d) for w in (1, 2, 3) for d in (1, 4)], 35.0, manager="Nick", keep=0.5,
              status="O", out_weeks=[1, 2])
    fx.player("Spare", [(1, 6)], 10.0, manager="Nick", keep=0.0)
    fx.player("Fran Wagoner", [(w, d) for w in (1, 2, 3) for d in (0, 2, 4)], 42.0, manager="Nick", il=True,
              keep=0.6, status="O", out_weeks=[1])
    days = [(w, d) for w in (1, 2, 3) for d in range(7)]
    for m in ("Hayden", "Benton", "Garrett"):
        fx.filler(m, 15, 18.0, days)
    fx.player("Arjay Barrow", [(w, d) for w in (1, 2, 3) for d in (1, 6)], 30.0, fa=True)
    for i in range(3):
        fx.player(f"Wire {i}", [(1, 4), (1, 6), (2, 4), (2, 6)], 20.0, fa=True)
    return fx


def grid_world(fx, week: int = 1, today: date = None):
    """gm_context.Grid's shape on the fixture: Team > Schedule's Availability on the same rosters, IL slots,
    games and injury weeks (each out week an injury entry's out_weeks), its free agents', and the weeks."""
    from modules.hub_state import Availability
    from modules.hub_v2 import ranges
    info, td = {}, {}
    for g in fx.games:
        d = date.fromisoformat(g["date"][:10])
        td.setdefault(g["home"], set()).add(d)
        td.setdefault(g["away"], set()).add(d)
    for n, p in fx.proj.items():
        info[n] = {"positions": list(p.positions), "proj_fppg": float(p.projected_fppg), "nba_team": p.nba_team}
    wks = {int(w["week"]): (date.fromisoformat(w["start_date"]), date.fromisoformat(w["end_date"]))
           for w in fx.schedule_weeks()}
    wk_dates = {w: [a + timedelta(days=k) for k in range((b - a).days + 1)] for w, (a, b) in wks.items()}
    over = {"players": [{"player_name": n, "out_weeks": list(p.out_weeks)} for n, p in fx.proj.items()
                        if p.out_weeks]}
    rosters = {m: list(fx.rosters[m]["active"]) + list(fx.rosters[m]["il"]) for m in M}
    il = {m: list(fx.rosters[m]["il"]) for m in M}
    today = today or wk_dates[week][0]
    a = Availability(rosters, il, {}, over, week, info, {k: sorted(v) for k, v in td.items()}, wks, today, {})
    fa = a.for_free_agents(list(fx.pool), {})
    src = ranges.Source(a, a, week, wk_dates, 4, {})
    return SimpleNamespace(src=src, fa_av=fa, wk_dates=wk_dates, today=today, week=week)


@pytest.fixture(scope="module")
def shape():
    fx = shape_1221()
    inp = fx.inputs(horizon=(1, 2), opponents=F.OPP, adds={"Nick": 2, "Hayden": 0, "Benton": 0, "Garrett": 0})
    res = gp.price_request(inp, gp.parse("Nick: +Arjay Barrow -Fran Wagoner IL+Jay Jonsen", M),
                           opponents=F.OPP, ties=TIES)
    return fx, inp, res, grid_world(fx)


def _sign(x, eps):
    return 0 if abs(x) < eps else (1 if x > 0 else -1)


# =============================================================================
# s.3: one plan
# =============================================================================

def test_the_shape_is_12_21s_the_plan_brings_him_back_and_the_move_drops_him(shape):
    fx, inp, res, g = shape
    P0 = av._plan(inp)
    a2, i2 = av.grid_roster(P0, "Nick", 2)
    assert "Fran Wagoner" in a2 and "Jay Jonsen" in i2               # standing pat: back at week 2's window
    pg = res["_known"]["plan_grid"]
    assert pg["after"][2][0].count("Fran Wagoner") == 0 and "Arjay Barrow" in pg["after"][2][0]
    assert pg["before"] == av.grid_rosters(P0, "Nick", res["report_weeks"])
    # no stand-in is ever on the grid's rosters (they are not players)
    stand = set(av.PlanSpec.standins(P0))
    assert not stand & {n for w in pg["before"].values() for n in w[0] + w[1]}


def test_the_gm_grid_and_the_win_chance_move_the_same_way_every_week(shape):
    """The handoff's test: grid and win % agree in direction for each week. GG1 (Nick 12-30): both read doing
    nothing, then only this move. Fran is left in his IL slot by both until he is activated, so dropping him from it
    costs no start, and Arjay's games are what the move brings; the realistic plan's win % (Fran back at week 2,
    then dropped: weeks 2 and 3 fall) stays beside it for the title odds. The 12-21 bug, the two of them in one card,
    stays fixed: the card's win % is the grid's."""
    fx, inp, res, g = shape
    gr = gp.grid(g, "Nick", res)
    old = gp._grid_old(g, "Nick", res)
    win = {x["week"]: x for x in res["only"]["weeks"]}
    plan = {x["week"]: x for x in res["total"]["weeks"]}
    new_d = {w["week"]: w["starts"][1] - w["starts"][0] for w in gr["weeks"]}
    old_d = {w["week"]: w["starts"][1] - w["starts"][0] for w in old["weeks"]}
    assert sorted(new_d) == [1, 2, 3]                                # three weeks by default
    for w, d in new_d.items():
        dwp = win[w]["dwp"]
        assert dwp is not None and abs(dwp) >= 0.005, (w, dwp)
        assert _sign(d, 0.5) * _sign(dwp, 0.005) >= 0, (w, d, dwp)   # never opposite ways
    # week 3: Jay is back, and the move left him in his IL slot: his two games for Arjay's two, a weaker player
    assert new_d[1] > 0 and new_d[2] > 0 and new_d[3] == 0 and win[3]["dwp"] < 0
    assert plan[2]["dwp"] < 0 and plan[3]["dwp"] < 0                 # the plan's own, unchanged
    # the old grid: the 12-21 contradiction (more starts in week 2, none lost in week 3, beside a falling win %)
    assert old_d[2] > 0 and old_d[3] >= 0


def test_every_cell_of_the_card_grid_is_the_hubs_own_cell_on_the_two_rosters(shape):
    """An independent check of the card's view: each cell is day_cell on day_fill of the roster (GG1: set by hand
    here, his roster as it stands and the same with only this move), the border move_border against doing nothing's."""
    from modules.hub_v2 import grid as gd, ranges
    from modules.hub_state import Availability
    fx, inp, res, g = shape
    gr = gp.grid(g, "Nick", res)
    now, il = list(fx.rosters["Nick"]["active"]), list(fx.rosters["Nick"]["il"])
    assert il == ["Fran Wagoner"]
    mine = [n for n in now if n != "Jay Jonsen"] + ["Arjay Barrow"], ["Jay Jonsen"]
    pg = {"before": {w: (now, il) for w in (1, 2, 3)}, "after": {w: mine for w in (1, 2, 3)}}

    def day_on(d, w, side):
        a, i = pg[side][w]
        base = g.src.av_on(d)
        names = set(a) | set(i)
        fa = set(g.fa_av.rosters["Free agents"] if "Free agents" in g.fa_av.rosters else
                 [n for v in g.fa_av.rosters.values() for n in v])
        v = SimpleNamespace(rosters={**base.rosters, "Nick": list(a) + list(i)},
                            il={**base.il, "Nick": set(i)}, info={**dict(g.fa_av.info), **dict(base.info)},
                            team_dates=base.team_dates)
        v.grid_status = lambda n, dd: (g.fa_av if n in fa else base).grid_status(n, dd)
        v.grid_players = lambda m, dd: Availability.grid_players(v, m, dd)
        assert names
        return ranges.day_fill(v, "Nick", d, g.src.light_max, {}, g.src.nba(d))
    seen = 0
    for wk in gr["view"]["weeks"]:
        w = int(wk["w"])
        days = [d for d in g.wk_dates[w] if d >= g.today]
        assert len(days) == len(wk["cells"])
        lo = 0
        for d, c in zip(days, wk["cells"]):
            b, a = day_on(d, w, "before"), day_on(d, w, "after")
            want = gd.day_cell(a, None)
            assert (c["n"], c["em"], c["kind"], c["hole"]) == (want["n"], want["em"], want["kind"], want["hole"])
            assert c.get("mv", "") == gd.move_border(b, a)
            assert c.get("dd")                                      # the card keeps every tap's detail
            lo += a.starts[0]
            seen += 1
        assert wk["total"].endswith("starts") and wk["total"].split(" ")[0].split("\u2013")[0] == str(lo)
    assert seen == 21


def test_advices_move_grid_reads_the_same_plans(shape):
    """Advice's path (advice_page.Builder.plan_rows: standing pat's plan from goals' "plan_grid" and the
    option's diff), against the base grid (the roster as it is): the move's own starts per week move with the
    win %, and the week's split names the plan's return ("Wagoner's return")."""
    from modules.hub_v2 import advice_page, grid as gd, schedule as sc
    fx, inp, res, g = shape
    pg = res["_known"]["plan_grid"]
    base = {str(w): v for w, v in pg["before"].items()}
    diff = av.roster_diff(pg["before"], pg["after"])
    b = advice_page.Builder.__new__(advice_page.Builder)
    b.src, b.fa_av, b.today, b.week, b.memo = g.src, g.fa_av, g.today, g.week, {}
    b.eff = g.today
    b.wk = {int(k): list(v) for k, v in g.wk_dates.items()}
    b.weeks = gd.days_of(sc.shown_weeks(1, b.wk, b.today))
    b.plan_base, b.plan_sig = {"Nick": base}, {"Nick": "x"}
    assert b.plan_ok("Nick", {"plan_base": "x"}) and not b.plan_ok("Nick", {"plan_base": "y"})
    by = b.plan_rows("Nick", diff, g.today)
    grid0 = gd.week_view(g.src, "Nick", b.weeks, g.today)
    mvw = gd.moved_view(grid0, by, lambda n: [], lambda d: g.src.day("Nick", d), earlier_label=b.plan_label("Nick"))
    win = {x["week"]: x["dwp"] for x in res["total"]["weeks"]}
    for w, d in mvw["delta"].items():
        assert _sign(d, 0.5) == _sign(win[w], 0.005), (w, d, win[w])
    wk2 = [x for x in mvw["weeks"] if int(x["w"]) == 2][0]
    assert f"Wagoner{RSQ}s return" in wk2["change"] and "this move" in wk2["change"]
    # the old way on the same move: the move from the roster as it stands said MORE starts in weeks 2 and 3
    old = b.days("Nick", [], {"add": "Arjay Barrow", "drop": "Fran Wagoner", "to_il": "Jay Jonsen"}, g.today)
    od = {w: sum(x["delta"] for x in rows) for w, rows in old.items()}
    assert od[2] > 0 and od[3] >= 0


def test_a_plan_that_keeps_him_in_il_says_the_moves_own_starts(shape):
    """12-28 (Hayden): George for Lendeborg with Barnes kept in IL read "+1 start (Barnes's return -3, this
    move +4)" and "+3 starts": the hold's starts credited to the add. Kept in IL, the week he is held is
    measured against the same roster keeping him there; every other week as before."""
    from modules.hub_v2 import advice_page, grid as gd, schedule as sc
    fx, inp, res, g = shape
    pg = res["_known"]["plan_grid"]
    base = {str(w): v for w, v in pg["before"].items()}
    now = g.src.av_on(g.today)
    il = list(now.il["Nick"])
    active = [n for n in now.rosters["Nick"] if n not in il]
    assert "Fran Wagoner" in il and "Fran Wagoner" in base["2"][0]              # the plan activates him in week 2
    after = {w: [list(v[0]), list(v[1])] for w, v in pg["before"].items()}
    after[2] = [list(active), list(il)]                                         # ... this one keeps him in IL
    for w in after:
        after[w][0] = [n for n in after[w][0] if n != "Spare"] + ["Arjay Barrow"]
    diff = av.roster_diff(pg["before"], after)
    b = advice_page.Builder.__new__(advice_page.Builder)
    b.src, b.fa_av, b.today, b.week, b.memo = g.src, g.fa_av, g.today, g.week, {}
    b.eff = g.today
    b.wk = {int(k): list(v) for k, v in g.wk_dates.items()}
    b.weeks = gd.days_of(sc.shown_weeks(1, b.wk, b.today))
    b.plan_base, b.plan_sig = {"Nick": base}, {"Nick": "x"}
    grid0 = gd.week_view(g.src, "Nick", b.weeks, g.today)

    def view(held):
        by = b.plan_rows("Nick", diff, g.today, held)
        mv = gd.moved_view(grid0, by, lambda n: [], lambda d: g.src.day("Nick", d), earlier_label=b.plan_label("Nick"))
        return by, mv, {int(x["w"]): x for x in mv["weeks"]}
    old_by, old, ow = view(())
    by, mv, wk = view(["Fran Wagoner"])
    assert "this move" in ow[2]["change"]                                       # the old wording, reproduced
    assert "this move" not in wk[2]["change"] and f"Wagoner{RSQ}s return" not in wk[2]["change"]
    # the week's own number: his roster as it is with the swap, minus his roster as it is
    want = sum(x["day_after"].starts[0] - g.src.day("Nick", x["d"]).starts[0] for x in by[2])
    assert mv["delta"][2] == want != old["delta"][2]
    assert wk[2]["cells"] == ow[2]["cells"] and wk[2]["total"] == ow[2]["total"]    # the grid itself never moves
    assert {w: d for w, d in mv["delta"].items() if w != 2} == {w: d for w, d in old["delta"].items() if w != 2}
    # someone else held explains nothing: measured as before
    assert view(["Jay Jonsen"])[1]["delta"] == old["delta"]


def test_a_diff_round_trips_and_carries_only_the_changes():
    base = {9: [["A", "B", "Franz"], ["JJ"]], 10: [["A", "B", "Franz"], ["JJ"]]}
    after = {9: [["A", "B", "RJ"], ["JJ"]], 10: [["A", "B", "RJ"], ["JJ"]]}
    d = av.roster_diff(base, after)
    assert d == {"9": {"a+": ["RJ"], "a-": ["Franz"]}, "10": {"a+": ["RJ"], "a-": ["Franz"]}}
    assert av.apply_diff(base, d, [9, 10]) == {9: [["A", "B", "RJ"], ["JJ"]], 10: [["A", "B", "RJ"], ["JJ"]]}
    assert av.roster_diff(base, base) == {}
    with pytest.raises(KeyError):
        av.apply_diff({}, d, [9])


def test_a_player_on_no_roster_raises_never_counted_as_nothing(shape):
    from modules.hub_v2 import ranges
    fx, inp, res, g = shape
    with pytest.raises(ranges.RangeError):
        ranges.PlanRoster(g.src.av, "Nick", ["Nobody At All"], [], (g.fa_av,))


def test_advice_engine_publishes_the_base_and_each_options_diff(shape):
    """advice_goals: base_grid_plan is standing pat's plan (without the manager's own steps) and an option's
    plan_grid is its move_plan's diff to it -- the GM's plan_grid for the same move."""
    from modules import advice_goals as ag
    fx, inp, res, g = shape
    weeks = [1, 2, 3]
    assert ag.base_grid_plan(inp, "Nick", weeks) == av.grid_rosters(av._plan(inp), "Nick", weeks)
    mv = [s for s in res["steps"] if s["kind"] == "monday"][0]["move"]
    P = av._plan(inp, res["_known"]["monday"])
    d = ag.grid_plan_diff(inp, "Nick", P, weeks)
    assert av.apply_diff(ag.base_grid_plan(inp, "Nick", weeks), d, weeks) == \
        {w: v for w, v in av.grid_rosters(P, "Nick", weeks).items()}
    assert d["2"]["a-"] == ["Fran Wagoner"] and "Arjay Barrow" in d["2"]["a+"] and mv["add"] == "Arjay Barrow"


def test_the_plan_signature_marks_a_carried_goal():
    from modules import advice_live as al
    a = {"9": [["A"], []]}
    assert al.plan_grid_sig(a) == al.plan_grid_sig({"9": [["A"], []]}) != al.plan_grid_sig({"9": [["B"], []]})


# =============================================================================
# s.1: the move card
# =============================================================================

def test_the_move_cards_grid_is_strings_and_three_weeks(shape):
    fx, inp, res, g = shape
    out = dict(res)
    out["grid"] = gp.grid(g, "Nick", res)
    pub = gp.public(out)
    v = pub["grid"]["view"]
    assert [int(w["w"]) for w in v["weeks"]] == [1, 2, 3] and res["report_weeks"] == [1, 2, 3]
    for w in v["weeks"]:
        assert isinstance(w["label"], str) and w["label"].startswith(f"Wk {w['w']}")
        assert len(w["cells"]) == 7 and all(isinstance(c["n"], str) for c in w["cells"])
        assert w["change"] == "" or w["change"][0] in "+\u2212" and w["change"][1:].isdigit()     # GG1: "50 starts \u00b7 +1"
    s = json.dumps(pub)
    assert len(s) < 120_000                                         # far under the Worker's 400 KB result cap
    assert "Wk 2" in gp.summary_text(out)


def test_the_default_is_the_next_three_weeks_and_weeks_only_when_typed():
    assert gp.REPORT_WEEKS == 3
    assert gp.report_weeks(9, None, range(1, 24)) == [9, 10, 11]
    assert gp.report_weeks(9, (9, 10), range(1, 24)) == [9, 10]


# =============================================================================
# s.2: the trade
# =============================================================================

def test_the_trade_grids_are_both_teams_on_the_plans_the_passes_play(shape):
    from modules import gm_trade as gt
    fx, inp, res, g = shape
    ctx = SimpleNamespace(inputs=inp, grid=lambda: g)
    trade = gt.Trade(a="Nick", b="Hayden", a_gets=("Hayden 0",), b_gets=("Bench 0",), a_picks=(), b_picks=(),
                     drops={}, window_week=1, window_day=g.wk_dates[1][0], request="Nick trade Hayden: x")
    grids = gt.trade_grids(ctx, trade, [1, 2, 3])
    assert set(grids) == {"Nick", "Hayden"}
    for m, gm in grids.items():
        assert [w["week"] for w in gm["weeks"]] == [1, 2, 3] and gm["view"]["weeks"]
    # Bench 0's three games a week leave Nick for Hayden; Hayden 0 plays every day (one game a day)
    nick = {w["week"]: w["starts"] for w in grids["Nick"]["weeks"]}
    hay = {w["week"]: w["starts"] for w in grids["Hayden"]["weeks"]}
    assert all(nick[w][1] - nick[w][0] > 0 for w in (1, 2, 3))      # Hayden 0 fills Nick's open days
    assert all(hay[w][1] - hay[w][0] <= 0 for w in (1, 2, 3))       # Hayden's days were full: no start gained
    # the card: his team first (its columns' order), the partner's card the other way round; strings only
    from modules import gm_trade as gt2
    res_t = {"a": "Nick", "b": "Hayden", "request": "x", "window": {"week": 1, "day": "2026-11-02"},
             "gets": {"Nick": {"players": ["Hayden 0"]}, "Hayden": {"players": ["Bench 0"]}}, "drops": {},
             "weeks": [1, 2, 3], "teams": {m: {"title": None, "money": None, "weeks": []} for m in ("Nick", "Hayden")},
             "players": [], "picks": [], "sims": 300, "grid": grids}
    c = gt2.card(res_t)
    assert [x["m"] for x in c["grids"]] == ["Nick", "Hayden"]
    assert c["grids"][0]["head"] == f"Nick{RSQ}s games grid \u00b7 with the trade"
    assert [x["m"] for x in gt2.card(res_t, first="Hayden")["grids"]] == ["Hayden", "Nick"]
    assert "Nick's starts (the games grid): wk 1 " in gt2.summary_text(res_t, c)
    assert len(json.dumps(c["grids"])) < 60_000                    # a card the GM page stores (encrypted) whole
