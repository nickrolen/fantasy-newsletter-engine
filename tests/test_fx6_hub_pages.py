"""FX6 (12-23, claude/HANDOFF_BUG_FIXES_2026-12-23.md): the hub's pages, one
test a finding (E = BUG_HUNT_E, B = BUG_HUNT_B). Made-up leagues only."""

import copy
import re
from datetime import date, timedelta
from types import SimpleNamespace as NS

import pytest

import hub_5d2_world as W
import hub_v2_front_fixture as FF
import hub_v2_league_fixture as LF
import hub_v2_sched_fixture as SF
import test_hub_v2 as T
from modules.hub_v2 import (card, data as D, front_office as fo, glog, grid, home, infotips,
                            league as L, manager, page_league, pcard, players as P, ranges as R, schedule as S,
                            text, tones, trade_center, view)

MINUS = "\u2212"


# =============================================================================
# Advice: who else is shown him (E1)
# =============================================================================

def _advice(mutate=None):
    import test_ar1_advice_redesign as AR1
    return AR1._view(mutate)


def _cost(v, m, add):
    return {mv["cost"][-1] for mv in v["teams"][m]["moves"].values() if mv["cmp"]["name"] == add}


def test_e1_another_goals_second_option_counts_as_wanted():
    """Tyler is shown Marcus's Rest of season pick, second, under Rest of season alone. The engine's list
    (Balanced's plans) doesn't have it, and the card said nobody else's advice adds him."""
    base = _advice()
    ros = [r["add"]["name"] for r in base["teams"]["Marcus"]["panes"]["ros"]["rows"]]
    name = ros[1]
    assert _cost(base, "Marcus", name) == {"Nobody else’s advice adds him"}

    def tyler_too(adv):
        g = adv["goals"]["managers"]
        o = copy.deepcopy(next(x for x in g["Marcus"]["ros"]["options"] if x["add"] == name))
        first = dict(copy.deepcopy(o), add=g["Marcus"]["week:9"]["options"][0]["add"] if "week:9" in g["Marcus"]
                     else o["add"], rank=1)
        o.update(rank=2, also_wanted_by=[], drop=None, kind="add")
        first.update(drop=None, kind="add")
        g["Tyler"]["ros"] = dict(g["Marcus"]["ros"], options=[first, o], plan=[])
    v = _advice(tyler_too)
    assert name in [r["add"]["name"] for r in v["teams"]["Tyler"]["panes"]["ros"]["rows"]]
    got = _cost(v, "Marcus", name)
    assert got == {"Also wanted by Tyler"}
    rows = [next(r["text"] for r in mv["cmp"]["rows"] if r["k"] == "also") for mv in v["teams"]["Marcus"]["moves"].values()
            if mv["cmp"]["name"] == name]
    assert set(rows) == {"Tyler"}


def test_e1_every_line_agrees_with_what_the_other_pages_show():
    v = _advice()
    shown = {m: {x["add"]["name"] for p in t["panes"].values() for r in
                 p["rows"] + [r for rs in ((p.get("packs") or {}).get("lists") or {}).values() for r in rs]
                 for x in (r["moves"] if "moves" in r else [r])} for m, t in v["teams"].items()}
    seen = 0
    for m, t in v["teams"].items():
        for mv in t["moves"].values():
            if "Nobody else" in (mv["cost"][-1] if mv["cost"] else ""):
                seen += 1
                for a in mv["cmp"]["name"].split(" + "):
                    assert not any(a in shown[o] for o in shown if o != m), (m, a)
    assert seen


# =============================================================================
# Players: a claimed player's tag (E3), missed games (B8)
# =============================================================================

def test_e3_a_claimed_player_keeps_his_injury_tag():
    entry = {"player_name": "Hurt Claim", "return_date": "2026-12-30"}
    av = NS(tags={"Hurt Claim": "O", "Fine Claim": "HEALTHY", "Quest": "Q"}, today=date(2026, 12, 23),
            weeks={}, override_covers=lambda n, w: entry if n == "Hurt Claim" else None, rest_night=lambda n: None)
    st = lambda: [{"text": "Claimed by Dana in the group chat", "kind": "new"}]   # noqa: E731
    uni = [{"key": k, "name": n, "kind": "fa", "status": st()}
           for k, n in (("hurt", "Hurt Claim"), ("fine", "Fine Claim"), ("quest", "Quest"))]
    reg = {u["key"]: {"status": st()} for u in uni}
    P.add_missing_tags(uni, av, [date(2026, 12, 23)], reg)
    assert [[c["kind"] for c in u["status"]] for u in uni] == [["new", "out"], ["new"], ["new", "q"]]
    assert "back 12-30" in uni[0]["status"][1]["text"]
    assert [reg[u["key"]]["status"] for u in uni] == [u["status"] for u in uni]
    P.add_missing_tags(uni, av, [date(2026, 12, 23)], reg)                    # a tag he has is never doubled
    assert len(uni[0]["status"]) == 2
    import inspect
    assert "add_missing_tags(" in inspect.getsource(P.build)


def test_b8_missed_counts_the_team_he_was_on_that_day(monkeypatch):
    from modules import projection_log as PL
    first = date(2026, 11, 2)
    d = [first + timedelta(days=i) for i in range(6)]
    iso = [x.isoformat() for x in d]
    # OLD plays days 1, 3; NEW plays days 0, 1, 2, 4, 5. He was OLD's through day 3, and played 1 and 4.
    monkeypatch.setattr(PL, "team_on", lambda ix, n, day, w: "OLD" if day <= iso[3] else None)
    ms = glog.Missed(None, {3: d}, {"OLD": {d[1], d[3]}, "NEW": {d[0], d[1], d[2], d[4], d[5]}}, first, d[5])
    assert ms.days("X", {iso[1], iso[4]}, "NEW") == [iso[3], iso[5]]            # not NEW's days 0 and 2


# =============================================================================
# the Keeper tab (E7)
# =============================================================================

def test_e7_the_race_note_names_the_best_hidden_chance_and_likes_run_by_keep():
    rc = {"line": 5, "order": [{"name": f"P{i}", "card": f"p{i}", "keep": k, "w": k, "rank": i + 1} for i, k in
                               enumerate(["99.0%", "80.1%", "61.0%", "40.2%", "30.0%", "12.5%", "9.9%", "8.0%", "4.3%",
                                          "0.4%"])]}
    assert card.race_view(rc, "p0", "P0", "T")["more"] == "+2 more, 4.3% or less"
    assert [pcard._pct_num(x) for x in ("4.3%", "71%", "<0.1%", ">99.9%", "\u2014", None)] == [4.3, 71.0, .1, 99.9, None, None]
    row = lambda k, keep: {"key": k, "name": k.upper(), "m": "Marcus", "age": "23", "ovr_k": 77, "pot_k": 79,   # noqa: E731
                           "ovr": "77", "pot": "79", "kind": "rostered", "keep": keep, "chip": {}}
    lk = pcard.likes([row("a", "12.5%"), row("b", "88.8%"), row("c", "41.0%")], "a")
    assert [z["keep"] for z in lk["rows"]] == ["88.8%", "41.0%", "12.5%"]


# =============================================================================
# League: all-time points (B7), small words (E28)
# =============================================================================

def test_b7_alltime_points_are_the_matchups_not_the_hand_kept_total():
    inp = LF.inputs(T.synth_payload())
    want = {r["m"]: r["pf"] for r in L.build(inp)[1]["alltime"]["rows"]}
    for r in inp["leaguehistory"]:
        r["total_points_scored_to_date"] += 28000.0
    assert {r["m"]: r["pf"] for r in L.build(inp)[1]["alltime"]["rows"]} == want


def test_e28_one_loss_and_one_season():
    assert page_league._unit({"unit": "losses", "value": "1"}) == "loss"
    assert page_league._unit({"unit": "losses", "value": "2"}) == "losses"
    assert page_league._unit({"unit": "PAR", "value": "1"}) == "PAR"
    assert page_league._seasons_back([{"season": "2025-26"}]) == "2025-26"
    assert page_league._seasons_back([{"season": "2025-26"}, {"season": "2017-18"}]) == "2025-26 back to 2017-18"


# =============================================================================
# Front office (E10, E11, E20, E24, B20)
# =============================================================================

def _wk(*pts, opp="ABC"):
    return [{"w": 9 + i, "pts": p, "opp": opp[i % len(opp)]} for i, p in enumerate(pts)]


def test_e10_about_the_same_only_when_they_are():
    assert fo.finding(_wk(10.0, 9.5, 9.0)) == "No week stands out: each is worth about the same."
    assert fo.finding(_wk(13.5, 12.5, 5.0)) == "No one week stands out."


def test_e11_weeks_worth_nothing_never_break_the_page():
    assert fo.finding(_wk(0.0, -0.2, 12.0)) == "Week 11 against C is worth the most."
    assert fo.finding(_wk(12.0, 0.0, 0.0, opp="A")) == "Week 9 against A is worth the most."
    assert fo.finding(_wk(8.0, 0.0, 8.0, -0.1, opp="AB")) == "Your two weeks against A are worth the most."
    assert fo.finding(_wk(30.0, 10.0, 9.0)) == "Week 9 against A is worth 3 times any other week.".replace(
        "3 times", fo._times(3.0))
    p = T.synth_payload()                                          # one team's flat league, all four pages stand
    st = FF.stakes()
    m = FF.MGRS[0]
    for w in st[m]:
        st[m][w]["lev"] = 0.0
    st[m][max(w for w in st[m])]["lev"] = 0.12
    assert set(fo.compose(FF.inputs(p, stakes=st))["teams"]) == set(FF.MGRS)


def test_e20_a_move_straight_to_il_says_so():
    row = {"id": "mv1", "add": {"name": "Big Man", "card": ""}, "lines": [], "to_il": "to IL · no drop · back Week 12",
           "value": "▲ 5.2%", "label": "title odds"}
    pack = {"id": "mv2", "moves": [{"add": {"name": "Guard", "card": ""}, "lines": [{"sign": MINUS, "kind": "down",
                                                                                   "name": "Out Man"}]},
                                   {"add": {"name": "Big Man", "card": ""}, "lines": [], "to_il": "to IL · no drop"}],
            "value": "▲ 1.0%", "label": "win % Wk 10"}
    tv = {"chips": [{"key": "ros", "chip": "Rest of season"}, {"key": "next", "chip": "Wk 10"}],
          "panes": {"ros": {"rows": [row]}, "next": {"rows": [pack]}}}
    a, b = fo.advice({"advice": {"teams": {"Dana": tv}}}, "Dana")["rows"]
    assert [x["name"] for x in a["lines"]] == ["to IL · no drop · back Week 12"]
    assert [x["name"] for x in b["lines"]] == ["Out Man", "Big Man", "to IL · no drop"]


def test_e20_advice_marks_the_stash_row():
    def stash(adv):
        o = adv["goals"]["managers"]["Marcus"]["ros"]["options"][0]
        o.update(kind="il_stash", drop=None, back_week=12)
    v = _advice(stash)
    assert v["teams"]["Marcus"]["panes"]["ros"]["rows"][0]["to_il"] == "to IL · no drop · back Week 12"


def test_e24_the_scouting_card_reads_as_words():
    keys = fo.RANK_KEYS[:3]
    inp = {"tstats": {"Dana": {k: {"label": k, "tone": "top"} for k in keys}}}
    assert trade_center._strong(inp, "Dana") == f"{keys[0]}, {keys[1]} and 1 more"
    assert trade_center._short(None) == "No position"


# =============================================================================
# Home (E15, E18), the tips (E12)
# =============================================================================

def test_e15_home_and_stats_and_front_office_end_a_week_on_one_run(tmp_path):
    from modules.hub_v2 import team_stats_parts as TS
    import json
    rows = [{"as_of": "2026-12-20T11:30:00-08:00", "week": 8, "title_odds": {"A": 73.3}},
            {"as_of": "2026-12-21T19:25:00-08:00", "week": 9, "title_odds": {"A": 52.0}},
            {"as_of": "2026-12-21T19:56:00-08:00", "week": 8, "title_odds": {"A": 57.5}},     # the newsletter's
            {"as_of": "2026-12-22T00:02:00-08:00", "week": 9, "title_odds": {"A": 41.8}}]
    got = D.odds_by_week(rows, "title_odds", {"week": 9, "title_odds": {"A": 41.8}})
    assert got == {8: {"A": 57.5}, 9: {"A": 41.8}}
    (tmp_path / "output").mkdir()
    (tmp_path / "output" / "title_odds_history.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows),
                                                                  encoding="utf-8")
    assert TS.title_odds(tmp_path)["A"]["spark"] == [got[w]["A"] for w in sorted(got)]
    spark, _s = D.sparks(got, ["A"], "Title odds")
    assert spark["A"]["texts"] == ["57.5%", "41.8%"] and spark["A"]["labels"] == ["Wk 8", "Wk 9"]


def test_e18_a_blocked_team_can_still_drop_a_player():
    w = T.synth_payload()["v2"]["home"]["window"]
    assert w["blocked"] and all("can only drop a player" in b["text"] and "can't" not in b["text"] for b in w["blocked"])
    assert "can only drop a player" in infotips.tip("window")[1]


def test_e12_the_power_rankings_tip_gives_their_own_order():
    t = infotips.tip("title_odds")[1]
    assert "Power rankings go by title odds" in t and "Standings by winning percentage" in t
    assert not re.search(r"\. Order: ", t)


# =============================================================================
# a finished week's card (E22), the manager card (E13, E19)
# =============================================================================

def test_e22_a_finished_weeks_card_has_that_weeks_records():
    from modules.data_loader import regular_season_weeks_for, CURRENT_SEASON
    reg = int(regular_season_weeks_for(CURRENT_SEASON))
    pair = [{"manager_a": "A", "manager_b": "B"}]
    data = NS(records={"weekly_scores": {"A": [{"week": 1, "score": 10.0}, {"week": 2, "score": 5.0}],
                                         "B": [{"week": 1, "score": 9.0}, {"week": 2, "score": 8.0}]}},
              schedule={"weeks": [{"week": w, "matchups": pair} for w in range(1, reg + 3)]})
    assert D.records_through(data, 1, {"A": 10.0, "B": 9.0}) == {"A": "1-0", "B": "0-1"}
    assert D.records_through(data, 2, {"A": 5.0, "B": 8.0}) == {"A": "1-1", "B": "1-1"}
    assert D.records_through(data, 3, {"A": 7.0, "B": 1.0}) == {"A": "2-1", "B": "1-2"}     # banked, not recorded yet
    assert D.records_through(data, reg + 1, {"A": 7.0, "B": 1.0}) == {"A": "1-1", "B": "1-1"}   # never a playoff week
    # the card prints its own, never today's
    p = T.synth_payload()
    c = copy.deepcopy(p["v2"]["last"]["cards"][0])
    c["recs"] = ["2-1", "1-2"]
    teams = {m: {"team": p["v2"]["teams"][m]["team"]} for m in (c["a"], c["b"])}
    monkey = view.win_chart, view.flow_chart
    view.win_chart = view.flow_chart = lambda *a, **k: None
    try:
        got = view.final_card(c, teams, sub="", paras=[], issue_attr=lambda f: ("data-issue", f))
    finally:
        view.win_chart, view.flow_chart = monkey
    assert [s["record"] for s in got["sides"]] == ["2-1", "1-2"]


def _g(phase, week, sa, sb, a="Me", b="You"):
    return {"season": "2025-26", "week": week, "a": a, "b": b, "sa": sa, "sb": sb, "phase": phase, "pre": False,
            "label": "", "k": 0}


def test_e19_each_tab_has_its_own_games_and_e13_the_printed_gap():
    reg = [_g("reg", 3, 1599.75, 1556.05), _g("reg", 9, 1000.0, 1400.0)]
    post = [_g("post", 20, 1300.0, 1310.0, a="You", b="Me")]
    r = manager._meets(reg, "Me", "2026-27")
    # E13: 1,599.8 - 1,556.0 as printed is 43.8 where the raw gap is 43.70 (1556.05 prints 1,556.0 or 1,556.1)
    want = text.num1(abs(text.printed1(1599.75) - text.printed1(1556.05)))
    assert r["big_win"] == {"v": f"+{want}", "e": "2025-26, Week 3"}
    assert r["worst_loss"] == {"v": f"{MINUS}400.0", "e": "2025-26, Week 9"} and "Week 9" in r["last"]
    p = manager._meets(post, "Me", "2026-27")
    assert p["big_win"] == {"v": "+10.0", "e": "2025-26, Week 20"} and p["worst_loss"]["e"] == "no loss yet"
    assert manager._meets([], "Me", "2026-27")["last"] == "Last meeting: none"


def test_e13_a_margin_is_the_gap_of_the_printed_scores():
    r = manager._meets([_g("reg", 1, 100.05, 90.0 + 0.04)], "Me", "2026-27")
    assert r["big_win"]["v"] == "+" + text.num1(text.printed1(100.05) - text.printed1(90.04))
    r = manager._meets([_g("reg", 1, 1200.26, 1100.24)], "Me", "2026-27")       # 100.02; printed 1,200.3 - 1,100.2
    assert r["big_win"]["v"] == "+100.1"


# =============================================================================
# Team > Schedule (E17, E21, E23/B13), Next week (E28/B20)
# =============================================================================

@pytest.fixture(scope="module")
def sched():
    ctx = SF.sched_ctx()
    return ctx, S.build(ctx)


def test_e17_the_same_starts_share_a_place(sched):
    ctx, (sc, _n) = sched
    ties = 0
    for i in range(len(sc["weeks"])):
        by = {}
        for m in W.MGRS:
            r = sc["teams"][m]["ov"][i]
            by.setdefault(r["starts"], set()).add(r["rk"])
        assert all(len(v) == 1 for v in by.values()), by
        for m in W.MGRS:
            r = sc["teams"][m]["ov"][i]
            tied = sum(sc["teams"][o]["ov"][i]["starts"] == r["starts"] for o in W.MGRS) > 1
            assert r["rk"].startswith("T-") == tied == r["rank"].endswith("tied")
            ties += tied
    assert ties                                               # the made-up league has one


def test_e21_the_label_says_everyone_plays(sched):
    _c, (sc, _n) = sched
    t = next(x for x in sc["teams"][W.MGRS[0]]["panes"][0]["tiles"] if x["k"] == "pts")
    assert t["label"] == "Pts if all play"
    assert "Projected points left is lower" in infotips.tip("startable")[1]


def _day(sure, maybe, lo, hi):
    n = len(sure) + len(maybe)
    return R.Day(d=date(2026, 12, 23), nba=9, count=(len(sure), n), starts=(len(lo), len(hi)), pts=(0.0, 0.0),
                 started=tuple(hi), sure_started=tuple(lo), sure=tuple(sure), maybe=tuple(maybe), nba_out=(),
                 est=False, kind="over" if n > 10 else "normal")


def test_e23_nobody_both_starts_and_sits():
    sure = [f"S{i}" for i in range(12)]
    x = _day(sure, ["Q1", "Q2"], sure[:10], sure[:8] + ["Q1", "Q2"])            # the real 12-23 day's shape
    lines = {ln[0]: ln for ln in x.start_lines()}
    assert lines["Start"][1] == "8+2" and lines["Start"][2].endswith("Q1 (Q), Q2 (Q)")
    assert lines["Start if a Q sits"][1:] == ["2", "S8, S9"]
    assert x.benched == ("S10", "S11") and x.sitting == ("S8", "S9", "S10", "S11")
    c = grid.day_cell(x, date(2026, 12, 23))
    names = [set(ln[2].replace(" (Q)", "").split(", ")) for ln in c["dd"]["lines"]
             if ln[0].startswith(("Start", "Sit"))]
    assert len(names) == 3 and not (names[0] & names[1] or names[0] & names[2] or names[1] & names[2])
    # no spare: the old lines
    y = _day(["A", "B"], ["Q"], ["A", "B"], ["A", "B", "Q"])
    assert y.start_lines() == [["Start", "2+1", "A, B, Q (Q)"]] and y.benched == ()


def test_e28_two_chances_add_to_100_as_printed():
    assert text.chance1(67.65) == "67.7%" and text.chance1(32.35) == "32.4%"      # each rounds up: 100.1
    assert text.chance_pair(67.65, 32.35) == ("67.7%", "32.3%")
    assert text.chance_pair(61.4, 38.6) == ("61.4%", "38.6%")
    assert text.chance_pair(60.0, 39.0) == ("60.0%", "39.0%")                      # a tie's share: not forced
    assert text.chance_pair(99.99, 0.01) == (text.chance1(99.99), text.chance1(0.01))


def test_e28_words_and_signs():
    assert text.hub_minus("-2.2") == f"{MINUS}2.2" and text.hub_minus("\u2014") == "\u2014" and text.hub_minus("3.1") == "3.1"
    assert P._int_or_none(f"{MINUS}2.2", 10) == -22
    assert P._int_or_none("86.5%", 10) > P._int_or_none("85.9%", 10)               # Compare: the shown decimal decides
    c = tones.config()
    assert tones.tone("light", 1, 1.0, c)["aria"].startswith("1 light day,")
    assert tones.tone("light", 2, 2.0, c)["aria"].startswith("2 light days,")
    from modules.hub_v2 import pcols
    assert pcols._games(1) == "His last game: " and pcols._games(3) == "His last 3 games: "


def test_e28_a_finished_weeks_win_chart_says_how_it_ended():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/Los_Angeles")
    e = {"start_date": "2026-12-14", "end_date": "2026-12-20"}
    at = lambda d: datetime(2026, 12, d, 0, 5, tzinfo=tz)                                              # noqa: E731
    pts = [(at(14), 61.0, 39.0, "nightly run"), (at(20), 0.0, 100.0, "final")]
    aria = D.win_series(e, "Dana", "Tyler", pts, tz, {})["aria"]
    assert "now" not in aria and "Dana's chance to beat Tyler through the week: lost, from 61.0%" in aria
    assert D.win_series(e, "Dana", "Tyler", pts[:1], tz, {})["aria"].endswith("61.0% now.")


def test_e26_the_wide_tabs_scroll_inside_themselves():
    from modules.hub_v2 import page_box
    for css, seg in ((page_box.CSS, "matchup"), (page_league.CSS, "league")):
        rule = next(ln for ln in css.splitlines() if ln.startswith(f'.lh-seg[data-seg="{seg}"]') and "button" not in ln)
        assert "overflow-x:auto" in rule
