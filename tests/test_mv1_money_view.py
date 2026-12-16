"""
tests/test_mv1_money_view.py -- MV1: League > Money (claude/HANDOFF_MV1_MONEY_
VIEW_2026-11-27.md; the design claude/MONEY_VIEW_MOCK_2026-11-27.md).

A. The outcomes: eight nets from the payout table, each description
   reproducing its dollars; a different table gives different nets.
B. The ledger block (title_odds_run.ledger_block): the nightly's pass writes
   it, zero-sum, every outcome one of the eight, each distribution summing to
   1; null without the Cup; soft when a check fails; every kind writes it
   (one path, record -> readouts); settled pots on a real pass once the
   regular season is over and once the semifinals are.
C. The view's strings (hub_v2/money_view): the prizes read the payouts; cards
   by expected net; the Language rule on every dollar line; money and the
   keeper never added; soft (a line naming why; the run row's note).
D. The page and the publish: one lazy part, the first load carries only the
   segment's button (and grows by at most 400 bytes); the preview's template;
   the publish check's Money audits.

Made-up leagues only: the hub's four made-up teams (tests/hub_mv1_fixture.py)
and the season-sim test world (tests/test_season_sim.py, tests/season_world.py).
"""
from __future__ import annotations

import copy
import inspect
import json
import re

import numpy as np
import pytest

import hub_mv1_fixture as MV1
import hub_v2_league_fixture as LF
from test_hub_v2 import synth_payload, render, PASS, TERMS, GEN, _archive, budget_bytes
from modules import money, title_odds_run as tor, season_sim as ss, simulator_playoff_odds as spo, claim_check as cc
from modules.data_loader import _LEAGUE_CONFIG
from modules.hub_v2 import (money_view as MV, page_money as PM, publish_check as pc, data as v2data, view, page,
                            publish as v2pub, league as L)
from modules.hub_v2.text import NotAString

NETS = [270, 180, 135, 90, 0, -45, -90, -135]


# =============================================================================
# A. the outcomes
# =============================================================================

def test_eight_outcomes_from_the_table_each_description_reproducing_its_dollars():
    outs = money.outcomes("2026-27")
    assert [o["net"] for o in outs] == NETS
    for o in outs:
        assert o["ways"]
        for w in o["ways"]:
            assert money.way_net(w, "2026-27") == {o["net"]}, (o, w)
            assert money.PLAYOFF_WORDS[w["playoffs"]] in o["text"]
    t = {o["net"]: o["text"] for o in outs}
    assert t == {270: "League Champion and Playoff Champion", 180: "League Champion, loses the final",
                 135: "League Champion, loses his semifinal", 90: "2nd and Playoff Champion",
                 0: "2nd and loses the final, or 3rd or 4th and Playoff Champion",
                 -45: "2nd, loses his semifinal", -90: "3rd or 4th, loses the final",
                 -135: "3rd or 4th, loses his semifinal"}


def test_the_outcomes_follow_the_config_never_constants():
    cfg = copy.deepcopy(_LEAGUE_CONFIG)
    r = [x for x in cfg["payouts_by_season"]["ranges"] if x["from"] == "2026-27"][0]
    r["regular_season"] = {"1": 200, "2": 0, "3": -100, "4": -100}
    r["playoffs"] = {"champion": 100, "runner_up": 0, "semifinal_loser": -50}
    assert [o["net"] for o in money.outcomes("2026-27", cfg)] == [300, 200, 150, 100, 0, -50, -100, -150]


# =============================================================================
# B. the ledger block
# =============================================================================

@pytest.fixture(scope="module")
def season_pass():
    import test_season_sim as T
    mp = pytest.MonkeyPatch()
    mp.setattr(spo, "resolve_completed_week", lambda d, w: None)
    try:
        data, teams = T._world()
        return T._pass(data, teams, n=400)
    finally:
        mp.undo()


def test_the_nightlys_pass_writes_a_zero_sum_ledger(season_pass):
    blk = tor.readouts(season_pass)["ledger"]
    assert blk is not None and "error" not in blk
    ms = blk["managers"]
    assert abs(sum(v["expected"] for v in ms.values())) < 1e-6
    for m, v in ms.items():
        assert list(v["distribution"]) == [str(n) for n in NETS]
        assert abs(sum(v["distribution"].values()) - 1.0) < 1e-9
        assert set(int(x) for x in np.unique(season_pass.dollars[:, season_pass.managers.index(m)])) <= set(NETS)
        # the keeper rides alone: no key mixes it with a dollar
        assert "p_sixth_keeper_next_season" in v and not any("keeper" in k for k in v if k.startswith("expected"))
    assert blk["outcomes"] == money.outcomes(blk["season"]) and blk["payouts"] == money.table(blk["season"])
    assert blk["keepers_next"] == {"season": "2027-28", "base": 5, "cup_winner": 6}
    assert blk["windows"] == {"regular_season": [1, 15], "playoffs": [16, 21], "semifinals": [16, 18], "cup": [22, 23]}


def test_no_ledger_without_the_cup():
    import test_season_sim as T
    mp = pytest.MonkeyPatch()
    mp.setattr(spo, "resolve_completed_week", lambda d, w: None)
    try:
        data, teams = T._world()
        sp = T._pass(data, teams, n=100, through="playoffs")
    finally:
        mp.undo()
    assert tor.readouts(sp)["ledger"] is None


def test_every_kind_writes_it_through_the_one_path(season_pass):
    """Every kind that writes title_odds_latest goes through record(), which
    reads readouts(): the ledger rides in latest_payload with the rest."""
    src = inspect.getsource(tor.record)
    assert "ro = readouts(sp)" in src and "latest_payload(sp, ro" in src
    ro = tor.readouts(season_pass)
    blob = tor.latest_payload(season_pass, ro, run_id="x", kind="nightly", produced_by="t", as_of=GEN, week=8,
                              engine={"commit": "c", "dirty": False})
    assert blob["ledger"] == ro["ledger"] and blob["through"] == "cup"
    assert set(tor.KINDS) == {"nightly", "pretip", "closing", "weekly_build", "refresh", "poll", "afternoon"}


def _fake(dollars):
    n = len(dollars)
    d = np.array(dollars, dtype=float)
    reg = np.tile(np.arange(4), (n, 1))
    sp = type("SP", (), {})()
    sp.through, sp.num_simulations, sp.managers, sp.dollars = "cup", n, list(MV1.MGRS), d
    sp.reg_finish, sp.semi_losers = reg, np.tile([2, 3], (n, 1))
    sp.playoff_finish, sp.cup_finish, sp.remaining_pairs = reg, reg, [("a", "b")]
    sp.ledger = lambda: ss.ledger(sp)
    sp.exact = lambda: {m: {"title": "alive", "league_pot": "alive", "playoff_champion": "alive",
                            "playoff_pot": "alive", "cup_champion": "alive"} for m in MV1.MGRS}
    return sp


def test_a_net_no_finish_makes_is_soft_and_named():
    blk = tor.ledger_block(_fake([[270, 17, -135, -152]] * 3))
    assert set(blk) == {"error"} and "LedgerCheck" in blk["error"] and "17" in blk["error"]


def test_money_that_does_not_sum_to_zero_is_soft_and_named():
    blk = tor.ledger_block(_fake([[270, 0, 0, 0]] * 3))
    assert set(blk) == {"error"} and "sum to" in blk["error"]


def test_regular_season_settled_on_a_real_pass_once_it_is_over(monkeypatch):
    from season_world import decided_world
    sim = {w: {"Nick": 200, "Hayden": 150, "Benton": 140, "Garrett": 100} for w in range(16, 24)}
    data = decided_world(monkeypatch, sim)
    sp = ss.run_season(data, num_simulations=40, seed=3)
    blk = tor.ledger_block(sp)
    rs = blk["payouts"]["regular_season"]
    want = {"Nick": rs["1"], "Hayden": rs["2"], "Benton": rs["3"], "Garrett": rs["4"]}    # 12-3, 9-6, 6-9, 3-12
    assert {m: v["settled"]["regular_season"] for m, v in blk["managers"].items()} == want
    assert blk["regular_season_decided"] and not blk["semifinals_decided"]
    mv = MV.build({"as_of": "2027-02-01T00:05:00-08:00", "kind": "nightly", "num_simulations": 40,
                   "through": "cup", "ledger": blk, **{k: tor.readouts(sp)[k] for k in
                                                       ("finish_distribution", "expected_record")}},
                  list(sp.managers))
    tiles = {c["m"]: c["tiles"][0] for c in mv["cards"]}
    assert tiles["Nick"]["lines"] == ["Settled: collects $180"] and tiles["Nick"]["settled"]
    assert tiles["Hayden"]["lines"] == ["Settled: neither pays nor collects"]
    assert tiles["Garrett"]["lines"] == ["Settled: pays $90"]
    assert not any("%" in x for t in tiles.values() for x in t["lines"])        # a result, not a chance


def test_playoff_pot_settled_on_a_real_pass_after_the_semifinals(monkeypatch):
    from season_world import decided_world
    decided = {w: {"Nick": 200, "Garrett": 100, "Hayden": 150, "Benton": 150.5} for w in (16, 17)}
    sim = {w: {"Nick": 1, "Garrett": 500, "Hayden": 100, "Benton": 90} for w in range(18, 24)}
    data = decided_world(monkeypatch, sim, decided=decided)
    sp = ss.run_season(data, num_simulations=40, seed=3)
    blk = tor.ledger_block(sp)
    po = blk["payouts"]["playoffs"]
    st = {m: v["settled"] for m, v in blk["managers"].items()}
    assert st["Garrett"]["playoffs"] == po["semifinal_loser"] and st["Hayden"]["playoffs"] == po["semifinal_loser"]
    assert st["Nick"]["won_semifinal"] and st["Benton"]["won_semifinal"] and st["Nick"]["playoffs"] is None
    assert blk["semifinals_decided"]
    mv = MV.build({"as_of": "2027-03-01T00:05:00-08:00", "kind": "nightly", "num_simulations": 40,
                   "through": "cup", "ledger": blk, **{k: tor.readouts(sp)[k] for k in
                                                       ("finish_distribution", "expected_record")}},
                  list(sp.managers))
    t = {c["m"]: c["tiles"][1]["lines"] for c in mv["cards"]}
    assert t["Garrett"] == ["Settled: lost his semifinal, pays $45"]
    assert t["Nick"][0] == "Won his semifinal: pays nothing" and t["Nick"][1].startswith("Collects $90 in the final: ")
    likely = {c["m"]: c["likely"] for c in mv["cards"]}
    assert likely["Garrett"] == "Settled, regular season and playoffs together: 3rd or 4th, loses his semifinal, −$135."


# =============================================================================
# C. the view's strings
# =============================================================================

def test_the_prizes_read_the_payouts_and_change_with_them():
    blk = MV1.latest()["ledger"]
    p = {x["k"]: x["t"] for x in MV.prizes(blk)}
    assert p["regular"].startswith("$180 to the League Champion, $90 each from 3rd and 4th; 2nd neither pays nor "
                                   "collects. Decided after Week 15.")
    assert p["playoffs"].startswith("$90 to the Playoff Champion, $45 from each semifinal loser")
    assert "weeks 16–18" in p["playoffs"] and "weeks 19–21" in p["playoffs"]
    assert p["cup"].startswith("No money: the winner gets a 6th keeper next season (2027-28") and "$" not in p["cup"]
    b2 = copy.deepcopy(blk)
    b2["payouts"]["regular_season"] = {"1": 200, "2": 0, "3": -100, "4": -100}
    assert MV.prizes(b2)[0]["t"].startswith("$200 to the League Champion, $100 each from 3rd and 4th")


def test_cards_by_expected_net_with_eight_bars_every_outcome_and_the_caveat():
    mv = MV.build(MV1.latest(), MV1.MGRS)
    assert mv["error"] == "" and mv["why"] == ""
    exp = mv["check"]["expected"]
    assert [c["m"] for c in mv["cards"]] == sorted(MV1.MGRS, key=lambda m: -exp[m])
    for c in mv["cards"]:
        assert [b["v"] for b in c["bars"]] == [money.dollars(n) for n in NETS]
        assert sum(b["top"] for b in c["bars"]) == 1
        assert [r["v"] for r in c["rows"]] == [money.dollars(n) for n in NETS]
        assert c["rows_note"] == "Expected, both pots: an average, not a forecast."     # HC1 L11
        assert c["net_sub"] == "expected, both pots, this season"
        assert [t["h"] for t in c["tiles"]] == ["Regular-season pot", "Playoff pot", "Cup"]
    f = mv["finish"]
    assert f["head"] == ["1st", "2nd", "3rd", "4th"] and len(f["rows"]) == 4
    assert "1 v 4, 2 v 3" in f["note"] and "draft order" in f["note"] and "simulated" not in f["note"]   # HC1 L10
    assert abs(sum(exp.values())) < 1e-6


def test_money_and_the_keeper_are_never_added():
    mv = MV.build(MV1.latest(), MV1.MGRS)
    for s in MV._strings(mv):
        assert not ("$" in s and "keeper" in s), s
    for c in mv["cards"]:
        assert c["tiles"][2]["lines"][-1] == "No money"
        assert not any("$" in x for x in c["tiles"][2]["lines"])


def test_the_language_rule_refuses_a_forbidden_word():
    mv = MV.build(MV1.latest(), MV1.MGRS)
    mv["cards"][0]["likely"] = "He is safe from paying."
    with pytest.raises(MV.MoneyViewError, match="Language rule"):
        MV._language(mv)


def test_pct_never_rounds_a_chance_to_zero_or_one_hundred():
    assert [MV.pct(x) for x in (0.0, 0.001, 0.005, 0.0149, 0.5, 0.996, 1.0)] == \
        ["0.0%", "0.1%", "0.5%", "1.5%", "50.0%", "99.6%", "100.0%"]   # Nick 12-16: text.chance1, one decimal
    assert [MV.pct(x) for x in (0.0004, 0.9996)] == ["<0.1%", ">99.9%"]


def test_the_view_is_soft_and_says_why():
    lt = MV1.latest()
    no_key = {k: v for k, v in lt.items() if k != "ledger"}
    assert "carries no ledger" in MV.build_soft(no_key, MV1.MGRS)["error"]
    assert "ledger failed its checks: LedgerCheck: x" in MV.build_soft(dict(lt, ledger={"error": "LedgerCheck: x"}),
                                                                        MV1.MGRS)["error"]
    assert "was not read" in MV.build_soft(None, MV1.MGRS)["error"]
    mv = MV.build_soft(dict(lt, ledger=None, through="playoffs", kind="closing"), MV1.MGRS)
    assert mv["error"] == "" and "priced through the Cup" in mv["why"] and mv["finish"] and not mv["cards"]


def test_the_run_row_names_a_money_failure_in_the_payload_and_in_the_side_file():
    p = synth_payload()
    LF.add_league(p, managers=False)
    p["v2"]["league"]["money"] = {"error": "MoneyViewError: boom"}
    assert "Money view couldn't update: MoneyViewError: boom" in v2data.soft_notes(p)
    p["v2"]["players"] = {"rows": []}
    side = v2data.players_file(p)                        # the stored payload no longer carries it
    assert "money" not in p["v2"]["league"]
    assert v2data.soft_notes(p) == [] or all("Money" not in x for x in v2data.soft_notes(p))
    assert "Money view couldn't update: MoneyViewError: boom" in v2data.soft_notes(p, side)


def test_a_league_build_never_fails_over_money():
    inp = LF.inputs(synth_payload())
    inp["latest"] = dict(inp["latest"], ledger={"error": "boom"})
    lg, _h = L.build(inp)
    assert lg["money"]["error"].startswith("MoneyViewError: the run's ledger failed its checks: boom")


# =============================================================================
# D. the page and the publish
# =============================================================================

def _money_html(p=None):
    p = p or synth_payload()
    vm = view.build(p, mode="preview", now=GEN)
    return page.pl.money_html(vm["league"]["money"], page._mono)


def test_every_dollar_line_names_its_pot_and_window_in_every_state():
    for state in ("alive", "regular_decided", "semis_decided"):
        p = synth_payload()
        inp = LF.inputs(p)
        inp["latest"] = MV1.latest(state)
        p["v2"]["league"], p["v2"]["league_history"] = L.build(inp)
        h = _money_html(p)
        assert pc.money_audit({state: h}) == [], state
        lines = [m.group(2) for m in pc.MONEY_LINE.finditer(h)]
        assert sum("$" in x for x in lines) >= 4 * 4, state           # each card: net, note, two pots' tiles
    bad = _money_html().replace("Decided after Week 15.", "Decided later.").replace(
        "Regular-season pot</b>", "First pot</b>")
    hits = pc.money_audit({"x": bad})
    assert hits and "First pot" in hits[0][1]
    assert pc.money_audit({"x": _money_html().replace("No money", "No money, safe")})


def test_the_renderer_prints_strings_only():
    vm = view.build(synth_payload(), mode="preview", now=GEN)
    mv = copy.deepcopy(vm["league"]["money"])
    mv["cards"][0]["net"] = 170
    with pytest.raises(NotAString):
        page.pl.money_html(mv, page._mono)


def test_the_bars_are_one_tap_control_and_the_rows_open_from_it():
    h = _money_html()
    assert h.count('<summary class="v2-mny-sum"') == 4 and h.count('class="v2-mny-row"') == 4 * 8
    assert "v2-mny-sum" in page.TAP_CLASSES
    assert re.search(r"\.v2-mny-sum\{[^}]*min-height:var\(--tap-min\)", PM.MONEY_CSS)


def test_the_css_is_tokens_only():
    assert not re.search(r"#[0-9A-Fa-f]{3,8}\b", PM.MONEY_CSS)
    assert not re.search(r"\d(?:\.\d+)?px", PM.MONEY_CSS)


def test_the_preview_carries_money_as_a_template_and_the_segment_routes():
    h = render()
    assert '<template id="v2-lg-money">' in h and 'data-lhpart-of="money"' in h
    assert "data-section=\"money\"" in h.split('<template id="v2-lg-money">')[1].split("</template>")[0]
    js = page.script()
    assert "data-lhpart-of=\"'+s+'\"" in js and "button[data-pane]" in js


def _publish(tmp_path, p, name):
    e = _archive(tmp_path)
    p["v2"]["issue"]["file"] = e["enc"]
    p["newsletter"]["current"]["file"] = e["enc"]
    out = tmp_path / name
    rep = v2pub.build(tmp_path, p, PASS, salt=b"\x05" * 16, out_dir=out, iterations=1000, terms=TERMS, now=GEN)
    inner = v2pub.open_inner(PASS, json.loads(re.search(r'id="hub-bundle">(.*?)</script>',
                                                        (out / "index.html").read_text(encoding="utf-8"),
                                                        re.S).group(1)))
    return rep, inner["page"], out


def test_published_money_is_one_part_and_the_first_load_grows_by_at_most_400_bytes(tmp_path):
    p = synth_payload()
    rep, pg, out = _publish(tmp_path, p, "with")
    assert "v2-mny" not in pg and "THE PRIZES" not in pg.upper()          # nothing of the view in the page
    ref = re.search(r'data-lhpart-of="money" data-part=\'([^\']+)\'', pg)
    assert ref
    import html as _html
    part = pc.open_part(out, json.loads(_html.unescape(ref.group(1))))
    assert 'data-section="money"' in part["html"] and "<style>" in part["html"]
    assert rep["league_parts"]["bytes"]["money"] <= 60_000
    q = synth_payload()
    del q["v2"]["league"]["money"]
    rep0, pg0, _o = _publish(tmp_path, q, "without")
    assert "The Money view is not in this build." in pg0
    grew = rep["served_bytes"] - rep0["served_bytes"]
    print("MV1 first-load growth", rep0["served_bytes"], rep["served_bytes"], grew, rep["league_parts"]["bytes"]["money"])
    assert grew <= 400, grew
    assert rep["served_bytes"] <= budget_bytes()


def test_the_publish_check_proves_the_numbers():
    p = synth_payload()
    assert pc.money_numbers(p) == []
    p["v2"]["league"]["money"]["check"]["expected"]["Marcus"] += 5.0
    assert any("sum to" in x for x in pc.money_numbers(p))
    q = synth_payload()
    q["v2"]["league"]["money"]["check"]["dist"]["Dana"]["270"] += 0.5
    assert any("Dana" in x and "not 1" in x for x in pc.money_numbers(q))
