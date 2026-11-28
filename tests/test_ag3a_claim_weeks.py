"""
tests/test_ag3a_claim_weeks.py -- AG3a Part B (claude/HANDOFF_AG3A_FONTS_AND_
NEAR_WEEKS_2026-11-28.md): Wk 8 and Wk 9 as chat-claim plans. LEAGUE_RULES:
a midweek claim joins the following Monday and uses the add budget of the
week it is claimed in; week 7 is one fantasy week of 14 days.

A. The goals: the two single weeks after the move's first week are claim
   weeks; their chips are shown by advice.goals.claim_weeks_public (required),
   apart from far_public.
B. The engine (the made-up league of tests/advice_goals_fixture.py):
   a week-K claim costs nothing before week K -- every week before it is the
   baseline's, draw for draw; the baseline is Balanced's plan applied; it uses
   week K-1's add; no add left gives the line, not a move.
C. The strings and the run's goals pass: the head, the adds line, the
   availability line; week 7's 14 days are one week.
D. The hub (tests/hub_ag3a_fixture.py, the made-up league on the real range
   source): the picker's order; the card's strip is week K's alone and counts
   like Team > Schedule day by day; each goal's cards are a lazy part.
"""
from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

import advice_goals_fixture as GF
import hub_5d2_world as W
import hub_ag3a_fixture as F
import hub_v2_market_fixture as MF
from modules import advice_goals as ag, advice_live as al, advice_v2 as av
from modules.hub_v2 import ranges as R, schedule as S

ROOT = Path(__file__).resolve().parents[1]
ST = av.Settings()
RULES = ag.NoiseRules.from_config(GF.CFG)
TIES = {(m, w): 0.5 for m in GF.OPP for w in GF.OPP[m]}


def _league_weeks():
    """The league's calendar: Mondays, week 7 is 11-30 to 12-13 (14 days)."""
    out, d = {}, date(2026, 10, 19)
    for w in range(1, 24):
        n = 14 if w == 7 else 7
        out[w] = [d + timedelta(days=k) for k in range(n)]
        d += timedelta(days=n)
    return out


# ------------------------------------------------------------------ A. the goals

def test_the_two_single_weeks_after_the_first_are_claim_weeks():
    wk = _league_weeks()
    by = {g.key: g for g in ag.goals_for(7, wk)}
    assert [k for k, g in by.items() if g.claim] == ["week:8", "week:9"]
    assert by["week:8"].claim_week == 8 and by["week:10"].claim_week is None and by["next"].claim_week is None
    assert (by["week:8"].chip, by["week:9"].chip) == ("Wk 8", "Wk 9")
    assert not by["week:8"].near and by["week:8"].refresh == ag.NIGHTLY        # the nightly's pass, like every far goal
    late = {g.key: g for g in ag.goals_for(14, wk)}                             # only regular-season weeks exist
    assert [k for k, g in late.items() if g.claim] == ["week:15"]
    assert ag.CLAIM_WEEKS == 2


def test_the_claim_weeks_have_their_own_required_switch():
    wk = _league_weeks()
    by = {g.key: g for g in ag.goals_for(7, wk)}
    on = {"advice": {"goals": {"far_public": False, "ros_public": False, "claim_weeks_public": True}}}
    off = {"advice": {"goals": {"far_public": True, "ros_public": True, "claim_weeks_public": False}}}
    assert ag.public(by["week:8"], on) and ag.public(by["week:9"], on)
    assert not ag.public(by["week:10"], on) and not ag.public(by["ros"], on)    # far_public still hides Wk 10 on
    assert not ag.public(by["week:8"], off) and ag.public(by["week:10"], off)
    assert ag.public(by["next"], off)
    with pytest.raises(ag.GoalError, match="claim_weeks_public is missing"):
        ag.claim_weeks_public({"advice": {"goals": {"far_public": False}}})
    with pytest.raises(ag.GoalError, match="true or false"):
        ag.claim_weeks_public({"advice": {"goals": {"claim_weeks_public": "yes"}}})
    cfg = json.loads((ROOT / "config" / "league_config.json").read_text(encoding="utf-8"))
    assert cfg["advice"]["goals"]["claim_weeks_public"] is True and cfg["advice"]["goals"]["far_public"] is False
    assert ag.claim_weeks_public() is True


# ----------------------------------------------------------------- B. the engine

def _claim(K, left, fx=None, nick_adds=1, max_steps=2):
    fx = fx or GF.fixture()
    inp = GF.inputs(fx, nick_adds)
    bal = av.plan_for(inp, "Nick", ST, av.RECOMMENDED, max_steps=1)
    goal = {g.key: g for g in ag.goals_for(1, fx.week_dates(), GF.CFG)}[f"week:{K}"]
    ci = ag.claim_inputs(inp, "Nick", bal, K, left, GF.OPP, TIES)
    o, tv = GF.opponents()
    gp = ag.plan_claim(ci, "Nick", goal, ST, o, tv, max_steps=max_steps)
    return inp, bal, ci, gp, ag.compare_claim(ci, "Nick", gp, ST, o, tv, RULES, 1)


@pytest.mark.slow
def test_a_week_k_claim_costs_nothing_before_week_k():
    inp, bal, ci, gp, c = _claim(3, 3)
    assert [s.priced.move.add for s in bal.steps] == ["Now Guy"]              # Balanced: week 1's pickup
    assert [s.priced.move.add for s in gp.steps] == ["Stash Guy"]             # the claim: week 3's
    assert c["vs_balanced"] == "claim" and c["gain"] > c["bar"] and c["cost"] is None
    Pb = av._plan(ci)
    Pg = av._plan(ci, ag.plan_known(ci, "Nick", [s.priced for s in gp.steps]))
    for w in (1, 2):                                                          # the weeks before week 3
        assert Pg[w] == Pb[w]                                                 # every team's roster, the same
        mine = av._scores(ci, "Nick", *av.plan_roster(Pb, "Nick", w), w, ST)
        fresh = av._scores(replace(ci, _sims={}), "Nick", *av.plan_roster(Pg, "Nick", w), w, ST)
        assert np.array_equal(mine[0], fresh[0]) and np.array_equal(mine[1], fresh[1])     # draw for draw
    assert "Stash Guy" in av.plan_roster(Pg, "Nick", 3)[0] and "Stash Guy" not in av.plan_roster(Pb, "Nick", 3)[0]
    for m in ("Hayden", "Benton", "Garrett"):                                 # nobody else's roster moves
        for w in (1, 2, 3):
            assert av.plan_roster(Pg, m, w) == av.plan_roster(Pb, m, w)
    # the same chip priced as a move made now (before AG3a) held a roster spot for two weeks
    o, tv = GF.opponents()
    g0 = replace({g.key: g for g in ag.goals_for(1, GF.fixture().week_dates(), GF.CFG)}["week:3"], claim=False)
    made_now = ag.compare(inp, "Nick", ag.plan_goal(inp, "Nick", g0, ST, o, tv, max_steps=1, balanced=bal), bal,
                          ST, o, tv, RULES)
    assert made_now["cost"]["holds_weeks"] == 2


@pytest.mark.slow
def test_the_baseline_is_balanceds_plan_applied():
    inp, bal, ci, gp, _c = _claim(3, 3)
    with_bal = av._plan(inp, ag.plan_known(inp, "Nick", [s.priced for s in bal.steps]))
    Pb = av._plan(ci)
    for w in (1, 2, 3):
        assert av.plan_roster(Pb, "Nick", w) == av.plan_roster(with_bal, "Nick", w)
    st = ci.managers["Nick"]
    assert "Now Guy" in st.active and "Spare" not in st.active                # the roster Balanced leaves
    assert "Now Guy" in st.joining and "Now Guy" not in ci.pool               # no keep chance; out of the pool
    assert ci.horizon == (3, None) and ci.kind == av.CHAT and ci.far is True and ci.prior == {}
    assert gp.steps[0].priced.move.drop == "Now Guy"                          # a one-week pickup, then the next
    # the claim's gain is over that baseline, on week 3's own draws
    o, tv = GF.opponents()
    Pg = av._plan(ci, ag.plan_known(ci, "Nick", [s.priced for s in gp.steps]))
    g, _se, _p = ag.gain(ag.plan_weeks(ci, "Nick", Pg, (3,), ST, o, tv), ag.plan_weeks(ci, "Nick", Pb, (3,), ST, o, tv), (3,))
    assert gp.steps[0].target == pytest.approx(g)
    # the run's own inputs are untouched, and the far horizon is refused without the flag
    assert inp.horizon == (1, 2) and inp.far is False and "Now Guy" in inp.pool
    with pytest.raises(ValueError, match="too old"):
        replace(ci, far=False).check()
    with pytest.raises(ag.GoalError, match="after the move's first week"):
        ag.claim_inputs(inp, "Nick", bal, 1, 3, GF.OPP, TIES)
    with pytest.raises(ag.GoalError, match="not in the world's schedule"):
        ag.claim_inputs(inp, "Nick", bal, 4, 3, GF.OPP, TIES)


@pytest.mark.slow
def test_it_uses_week_k_minus_1s_adds():
    _i, _b, ci, gp, _c = _claim(2, 1)                                         # one week-1 add left
    assert ci.managers["Nick"].adds_left == 1 and len(gp.steps) <= 1
    _i, _b, ci2, gp2, _c2 = _claim(3, 2)
    assert ci2.managers["Nick"].adds_left == 2 and 1 <= len(gp2.steps) <= 2
    inp = GF.inputs(GF.fixture(), 1)
    adv = {m: type("A", (), {"plan": av.plan_for(inp, m, ST, av.RECOMMENDED, max_steps=1)})() for m in inp.managers}
    goals = [g for g in ag.goals_for(1, GF.fixture().week_dates(), GF.CFG) if g.claim]
    md = lambda k: (lambda p: {"add": p.move.add, "drop": p.move.drop, "kind": p.move.kind})
    res = ag.price_all(inp, adv, goals, ST, GF.OPP, TIES, RULES, md(0), max_steps=1,
                       claim_adds={2: {m: 0 for m in inp.managers}, 3: {m: 3 for m in inp.managers}},
                       claim_move_dict=md)
    e2, e3 = res["Nick"]["week:2"], res["Nick"]["week:3"]
    assert e2["claim"]["budget_week"] == 1 and e3["claim"]["budget_week"] == 2
    assert e3["vs_balanced"] == "claim" and e3["plan"][0]["add"] == "Stash Guy" and e3["claim"]["adds_left"] == 3
    assert e3["claim"]["balanced_adds"] == ["Now Guy"] and e3["cost"] is None
    assert e3["plan"][0]["dwp_weeks"] == {"3": pytest.approx(e3["plan"][0]["target"])}
    # no add left in week 1 for a week-2 claim: its own state, no move
    assert e2["vs_balanced"] == "no_adds" and e2["plan"] == []
    # the counts are required, by week and manager
    bad = ag.price_all(inp, adv, goals, ST, GF.OPP, TIES, RULES, md(0), max_steps=1, claim_adds={3: {}},
                       claim_move_dict=md)
    assert "week-2 adds left" in bad["Nick"]["week:3"]["error"] and "week-1 adds left" in bad["Nick"]["week:2"]["error"]


def test_the_adds_left_are_the_week_befores_less_balanceds_when_it_spends_them(monkeypatch):
    from types import SimpleNamespace as NS
    from modules import move_ledger as ml
    asked = []

    def counter(world, rows, states, week, budget, managers):
        asked.append(int(week))
        return {m: budget - (1 if (m, week) == ("Nick", 7) else 0) for m in managers}
    monkeypatch.setattr(ml.World, "from_base", classmethod(lambda cls, *a, **k: object()))
    monkeypatch.setattr(ml, "read_rows", lambda base: [])
    monkeypatch.setattr(ml, "read_states", lambda base: [])
    monkeypatch.setattr(ml, "roster_shape", lambda: (15, 2, 3))
    monkeypatch.setattr(al, "adds_left", counter)
    from modules.data_loader import MANAGERS
    adv = {m: NS(plan=NS(adds=["A", "B"] if m == "Nick" else [])) for m in MANAGERS}
    # a Monday move in week 7: Balanced spends week 7's adds, the week a week-8 claim uses
    monday = al.claim_adds_left(".", None, None, NS(budget_week=7), adv, [8, 9])
    assert asked == [7, 8]                                    # week K-1's count, once per claim week
    assert monday[8]["Nick"] == 3 - 1 - 2 and monday[9]["Nick"] == 3
    assert all(v == 3 for m, v in monday[8].items() if m != "Nick")
    # a chat move in week 6 (joins week 7): Balanced spends week 6's adds, not week 7's
    chat = al.claim_adds_left(".", None, None, NS(budget_week=6), adv, [8, 9])
    assert chat[8]["Nick"] == 3 - 1 and chat[9]["Nick"] == 3


# ------------------------------------------------- C. the strings, and week 7

def test_week_7s_14_days_are_one_week():
    wk = _league_weeks()
    assert len(wk[7]) == 14 and wk[7][0] == date(2026, 11, 30) and wk[8][0] == date(2026, 12, 14)
    g8, g9 = (g for g in ag.goals_for(7, wk) if g.claim)
    # a week-8 claim is made during week 7 -- all 14 days of it, one budget -- and joins Mon 12-14,
    # not Mon 12-07 (no window that day)
    assert al.claim_head(8, wk[8][0]) == "Claim in the chat during week 7 (uses a week-7 add) \u00b7 joins Mon 12-14"
    assert al.claim_head(9, wk[9][0]) == "Claim in the chat during week 8 (uses a week-8 add) \u00b7 joins Mon 12-21"
    assert "during week 7 (14 days)" in al.claim_intro(g8, wk[8][0], len(wk[7]))
    assert "(14 days)" not in al.claim_intro(g9, wk[9][0], len(wk[8]))
    assert "joins your roster Mon 12-14" in al.claim_intro(g8, wk[8][0], len(wk[7])).replace("It joins", "joins")
    sched = json.loads((ROOT / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))
    real = {int(w["week"]): w for w in sched["weeks"]}
    assert (real[7]["start_date"][:10], real[7]["end_date"][:10]) == ("2026-11-30", "2026-12-13")
    assert real[8]["start_date"][:10] == "2026-12-14" and real[9]["start_date"][:10] == "2026-12-21"


def test_the_claims_strings():
    assert al.claim_adds_text(3, 8) == "Uses 1 of your 3 week-7 adds"
    assert al.claim_adds_text(1, 9) == "Uses your last week-8 add"
    with pytest.raises(al.AdviceInputError):
        al.claim_adds_text(0, 8)
    assert al.claim_risk_text(["Hayden"]) == "Hayden\u2019s advice names him too: another team may claim him first."
    assert al.claim_risk_text(["Benton", "Hayden"]).startswith("Benton\u2019s and Hayden\u2019s advice names him too")
    g = ag.Goal("week:8", "Wk 8", "Week 8", (8,), ag.NIGHTLY, "wins", claim=True)
    none = {"vs_balanced": "no_adds", "plan": [], "claim": {"adds_left": 0, "balanced_adds": [], "balanced_same_week": False}}
    assert al.goal_texts(none, g)["line"] == "No week-7 add left for a week-8 claim."
    spent = {"vs_balanced": "no_adds", "plan": [], "claim": {"adds_left": 0, "balanced_adds": ["A", "B"],
                                                           "balanced_same_week": True}}
    assert al.goal_texts(spent, g)["line"] == "No week-7 add left for a week-8 claim. Balanced\u2019s plan uses them."
    assert al.goal_texts({"vs_balanced": "noise", "plan": [], "claim": {}}, g)["line"] == \
        "No claim for week 8 beats making none by more than the noise."
    t = al.goal_texts({"vs_balanced": "claim", "plan": [{"target": 0.049}], "claim": {}}, g)
    assert t["head"] == {"label": "Wk 8", "value": "+4.9%"} and t["costs"] == [] and t["line"] is None
    for s in (al.CLAIM_NOISE, al.CLAIM_NO_ADDS, al.claim_head(8, date(2026, 12, 14)), al.claim_risk_text(["A"])):
        assert not re.search(r"\brules?\s+\d", s) and "%" not in s            # no rule number; no invented odds


# ---------------------------------------------------------------- D. the hub

def _view():
    from test_hub_v2 import synth_payload
    p = synth_payload()
    adv = F.advice()
    MF.add_market(p, advice=adv)
    F.advice_view(p, adv)
    return p, adv, p["v2"]["market"]["advice"]["goals"]


@pytest.mark.slow
def test_the_picker_is_in_nicks_order_and_later_weeks_stay_in_the_list():
    _p, _adv, g = _view()
    assert [x["chip"] for x in g["picker"]] == ["Balanced", "Wk 7", "Wk 8", "Wk 9", "Wks 7\u20138", "Wks 7\u20139",
                                               "Rest of season"]
    assert [x["key"] for x in g["weeks"]] == ["week:11"]                      # a far week: "A week", as before
    assert g["panes"]["week:8"]["intro"].startswith("A plan for week 8 alone: the claim to post in the chat "
                                                    "during week 7 (14 days).")


@pytest.mark.slow
def test_the_claim_card_says_when_and_how_and_shows_week_k_alone():
    _p, _adv, g = _view()
    x = F.names()
    wk = x["w"]["wk_dates"]
    cards = {c["m"]: c for c in g["panes"]["week:8"]["cards"]}
    m = cards["Marcus"]
    assert m["adds"] == "3 week-7 adds left" and len(m["rows"]) == 1
    r = m["rows"][0]
    dc = r["card"]
    assert dc["head"] == "Claim in the chat during week 7 (uses a week-7 add) \u00b7 joins Mon 12-14"
    assert dc["foot"][0] == "Uses 1 of your 3 week-7 adds" and not [f for f in dc["foot"] if f.startswith("Joins")]
    sv = dc["strip"]
    assert [b["week"] for b in sv["weeks"]] == [8] and not sv.get("between")  # week 8 only; nothing before it
    assert [d["d"] for d in sv["weeks"][0]["days"]] == [str(d.day) for d in wk[8]] and len(wk[8]) == 7
    tiles = {t["label"]: t for t in dc["tiles"]}
    assert [w["label"] for w in tiles["Win %"]["rows"]] == ["Wk 8"] and tiles["Win %"]["rows"][0]["value"] == "+4.9%"
    assert "Title odds" in tiles and r["weeks"] == [{"label": "Wk 8", "value": "+4.9%", "dir": "up"}]
    # Proj points sums week 8's days: on the roster Balanced's plan leaves (its two moves first)
    adv = _adv["managers"]["Marcus"]["plan"]
    earlier = [{"add": d["add"], "drop": d["drop"], "to_il": d["to_il"]} for d in adv]
    xs = R.move_days(x["w"]["src"], x["w"]["fa_av"], "Marcus", earlier,
                     {"add": x["m8_add"], "drop": x["m8_drop"], "to_il": None}, list(wk[8]))
    assert tiles["Proj points"]["value"].replace("\u2212", "-").replace("+", "") == f"{al.proj_points(xs):.0f}"
    # week 9's plan: two claims, the second after the first, each on week 8's adds
    w9 = {c["m"]: c for c in g["panes"]["week:9"]["cards"]}["Marcus"]
    assert [r["card"]["foot"][0] for r in w9["rows"]] == ["Uses 1 of your 3 week-8 adds", "Uses 1 of your 2 week-8 adds"]
    assert all(r["card"]["head"].endswith("joins Mon 12-21") for r in w9["rows"])
    assert [b["week"] for r in w9["rows"] for b in r["card"]["strip"]["weeks"]] == [9, 9]


@pytest.mark.slow
def test_no_add_left_is_the_line_not_a_move_and_the_availability_lines_name_teams():
    _p, _adv, g = _view()
    cards = {c["m"]: c for c in g["panes"]["week:8"]["cards"]}
    t = cards["Tyler"]
    assert t["rows"] == [] and t["line"] == "No week-7 add left for a week-8 claim." and t["adds"] == "0 week-7 adds left"
    d = cards["Dana"]["rows"][0]
    assert [a["m"] for a in d["also"]] == ["Marcus", "Tyler"] and d["flag"] is True
    assert d["risk"] == "Marcus\u2019s and Tyler\u2019s advice names him too: another team may claim him first."
    j = cards["Jordan"]["rows"][0]
    assert j["also"] == [] and j["risk"].startswith("Marcus\u2019s advice names him too") and j["flag"] is True
    w9 = {c["m"]: c for c in g["panes"]["week:9"]["cards"]}
    assert w9["Dana"]["line"] == "No claim for week 9 beats making none by more than the noise."
    from test_hub_v2 import render
    page = render(_p)                                                         # the preview: every pane in the page
    html = page[page.index('data-goal-pane="week:8"'):page.index('data-goal-pane="week:9"')]
    assert "Claim in the chat during week 7 (uses a week-7 add)" in html
    assert "another team may claim him first" in html and "Also wanted by" in html
    assert "No week-7 add left for a week-8 claim." in html
    assert not re.search(r"\d+(?:\.\d+)?% (?:chance|likely)", html)           # no probability is invented


@pytest.mark.slow
def test_the_claim_strip_counts_like_team_schedule_day_by_day():
    """Jordan makes no move before his week-8 claim, so every box of his card
    is Team > Schedule's own day: its count, the starts under it, and the
    change on an independent route (AC1's test, on week 8's and week 9's days)."""
    from copy import copy
    _p, _adv, g = _view()
    x = F.names()
    w = x["w"]
    src, fa_av, m = w["src"], w["fa_av"], "Jordan"
    mv = {"add": x["j8_add"], "drop": x["j8_drop"], "to_il": None}
    card = {c["m"]: c for c in g["panes"]["week:8"]["cards"]}[m]["rows"][0]["card"]
    boxes = card["strip"]["weeks"][0]["days"]
    days = list(w["wk_dates"][8])
    xs = R.move_days(src, fa_av, m, [], mv, days)
    assert [b["n"] for b in boxes] == [str(src.day(m, d).count[0]) for d in days]
    assert boxes == al.week_block(8, xs)["days"]                             # the card shows that same source
    checked = 0
    for K in (8, 9):
        for d, y in zip(w["wk_dates"][K], R.move_days(src, fa_av, m, [], mv, list(w["wk_dates"][K]))):
            team = src.day(m, d)
            sd = S.strip_day(src, m, d, F.AC1.TODAY, {})
            assert y["d"] == d and y["n"] == team.count[0] and y["s"] == sd["s"] == team.starts[0]
            av_ = src.av_on(d)
            plain = copy(av_)
            plain.rosters = {**av_.rosters, m: [n for n in av_.rosters[m] if n != mv["drop"]] + [mv["add"]]}
            plain.info = {**fa_av.info, **av_.info}
            plain.grid_status = (lambda base, fa, a_: (lambda n, dd: fa.grid_status(n, dd) if n == a_
                                                       else base.grid_status(n, dd)))(av_, fa_av, mv["add"])
            b = R.day_fill(plain, m, d, src.light_max, src.standins, src.nba(d))
            assert y["delta"] == b.starts[0] - sd["s"]
            assert y["pts"] == pytest.approx(b.pts[0] - team.pts[0], abs=1e-3)
            checked += 1
    assert checked == 14


@pytest.mark.slow
def test_each_claim_weeks_cards_are_a_lazy_part_and_the_chips_cost_little(tmp_path):
    import hub_ac1_fixture as AC1
    from test_hub_v2 import synth_payload, PASS, TERMS, GEN, _archive
    from test_hub_v2_players import synth_cards
    from modules.hub_v2 import publish as v2pub
    sizes = {}
    for label, fx in (("ac1", AC1), ("ag3a", F)):
        base, out = tmp_path / label / "base", tmp_path / label / "out"
        base.mkdir(parents=True)
        e = _archive(base)
        p = synth_payload()
        adv = fx.advice()
        MF.add_market(p, advice=adv)
        fx.advice_view(p, adv)
        p["v2"]["issue"]["file"] = e["enc"]
        p["newsletter"]["current"]["file"] = e["enc"]
        rep = v2pub.build(base, p, PASS, salt=b"\x09" * 16, out_dir=out, iterations=1000, terms=TERMS, now=GEN,
                          pictures=[], cards=synth_cards(p))
        sizes[label] = (rep["served_bytes"], rep["advice_goal_parts"])
        if label == "ag3a":
            inner = v2pub.open_inner(PASS, json.loads(re.search(r'id="hub-bundle">(.*?)</script>',
                                                                (out / "index.html").read_text(encoding="utf-8"),
                                                                re.S).group(1)))
            page = inner["page"]
            assert 'data-goal="week:8"' in page and 'data-goal="week:9"' in page       # the chips
            assert "Claim in the chat during week" not in page                           # the cards: lazy
            assert "may claim him first" not in page
    assert {"week:8", "week:9"} <= set(sizes["ag3a"][1]) and "week:8" not in sizes["ac1"][1]
    grew = sizes["ag3a"][0] - sizes["ac1"][0]
    print("AG3a first-load growth (two chips, the picker's rule)", sizes["ac1"][0], sizes["ag3a"][0], grew,
          {k: v for k, v in sizes["ag3a"][1].items() if k in ("week:8", "week:9")})
    assert grew <= 400, grew
    assert sizes["ag3a"][0] <= v2pub.target_bytes()
