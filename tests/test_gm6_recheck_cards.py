"""GM6 s.1 (claude/HANDOFF_GM6_GM_AND_TRADE_WATCH_2026-12-22.md): a card when a plan stops working. The ledger's
side (move_ledger.recheck_cards, plain_why, alternatives; the RECHECK flag's own check), the pricing behind its Price
buttons (gm_price: "IL-Y -X" and "; without entry N"), and the snapshot's private part. Made-up data throughout."""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import advice_goals_fixture as F                                                # noqa: E402
from modules import advice_goals as ag, advice_v2 as av                         # noqa: E402
from modules import gm_price as gp, gm_snapshot as gs, move_ledger as ml        # noqa: E402
from test_move_ledger import make_world, at, enter, M                           # noqa: E402

TIES = {(m, w): 0.5 for m in F.OPP for w in F.OPP[m]}
FRI = at("2026-11-07", 0, 5)


def cards(w, rows, states=()):
    return ml.recheck_cards(w, rows, list(states))


def test_a_healthy_player_in_the_plan_is_a_card_in_plain_words_on_his_page_only():
    w, rows = make_world(), []
    enter(w, rows, "Hayden move: IL+Pat Hayden01 IL-Chet Holmgren")
    assert cards(w, rows) == {m: [] for m in M}                                 # it holds: no card
    got = cards(make_world(now=FRI, tags={"Pat Hayden01": "HEALTHY"}), rows)
    assert [m for m in M if got[m]] == ["Hayden"]
    (c,) = got["Hayden"]
    assert f"{c['head']}: {c['why']}" == ("Your plan for Mon 11-09 no longer works: Pat Hayden01 is healthy, so he "
                                         "can't go into an IL slot.")
    assert "Pat Hayden01 is tagged HEALTHY" in c["reason"] and c["entry"] == 1
    assert [(a["label"], a["entry"], a["price"]) for a in c["alternatives"]] == [
        ("Activate Chet Holmgren, drop Pat Hayden01", "Hayden move: IL-Chet Holmgren -Pat Hayden01",
         "Hayden: IL-Chet Holmgren -Pat Hayden01; without entry 1")]


def test_the_card_and_the_recheck_flag_are_one_check():
    w, rows = make_world(), []
    enter(w, rows, "Hayden move: IL+Pat Hayden01 IL-Chet Holmgren")
    for tag in ("HEALTHY", "P", "O"):
        x = make_world(now=FRI, tags={"Pat Hayden01": tag})
        _new, flags = ml.recheck_changes(x, rows, [], stamp="s", run_id="r")
        assert bool(flags) == bool(cards(x, rows)["Hayden"])


def test_it_goes_when_the_entry_holds_again_or_is_voided_and_a_new_plan_alone_doesnt_clear_it():
    w, rows = make_world(), []
    enter(w, rows, "Hayden move: IL+Pat Hayden01 IL-Chet Holmgren")
    bad = make_world(now=FRI, tags={"Pat Hayden01": "HEALTHY"})
    assert cards(bad, rows)["Hayden"]
    assert cards(make_world(now=FRI), rows)["Hayden"] == []                     # tagged O again
    enter(bad, rows, "Hayden move: -Pat Hayden02")                              # a new entry beside the broken one
    window = make_world(now=at("2026-11-09", 0, 2), tags={"Pat Hayden01": "HEALTHY"})
    assert [s["team"] for s in ml.checklist(window, rows, [], 4)["stopped"]] == ["Hayden"]      # still stops him
    assert cards(bad, rows)["Hayden"]                                           # so the card stays
    rows.append({"row": "void", "entry": 1, "by": "Nick", "on": "x", "reason": "replaced"})
    assert cards(bad, rows)["Hayden"] == []
    assert ml.checklist(window, rows, [], 4)["stopped"] == []


def test_a_claim_with_an_il_placement_offers_the_drop_and_the_stash_the_ledger_would_take():
    # Nick has one IL slot open; Kawhi is out all of week 4 under an entry, so the stash is legal
    out = [{"player_name": "Kawhi Leonard", "out_weeks": [3, 4, 5], "return_date": "2026-11-30", "return_week": 7}]
    w, rows = make_world(overrides=out), []
    enter(w, rows, "Nick move: +Kawhi Leonard IL+Anthony Edwards")
    (c,) = cards(make_world(now=FRI, tags={"Anthony Edwards": "HEALTHY"}, overrides=out), rows)["Nick"]
    assert [a["price"] for a in c["alternatives"]] == [
        "Nick: +Kawhi Leonard -Anthony Edwards claim; without entry 1", "Nick: +Kawhi Leonard to IL claim; without entry 1"]
    assert c["alternatives"][0]["when"] == "Chat claim \u00b7 joins Mon 11-09 \u00b7 week 3 add"
    for a in c["alternatives"]:
        assert gp.format_request(gp.parse(a["price"], M)) == a["price"]          # the pricing takes each as written
    # a healthy free agent has no stash: only the drop is named
    rows2 = []
    enter(make_world(), rows2, "Nick move: +Desmond Bane IL+Anthony Edwards")
    (c,) = cards(make_world(now=FRI, tags={"Anthony Edwards": "HEALTHY"}), rows2)["Nick"]
    assert [a["label"] for a in c["alternatives"]] == ["Add Desmond Bane, drop Anthony Edwards"]


def test_an_entry_waiting_for_yahoos_tag_never_reads_as_healthy():
    inj = [{"player_name": "Pat Nick01", "out_weeks": [3, 4, 5], "return_date": "2026-11-30", "return_week": 7}]
    w, rows = make_world(overrides=inj), []
    enter(w, rows, "Nick move: IL+Pat Nick01")
    (c,) = cards(w, rows)["Nick"]
    assert c["head"] == "Your plan for Mon 11-09 doesn't work yet"
    assert c["why"] == ("Pat Nick01 has no injury tag in Yahoo yet, so he can't go into an IL slot. He needs one "
                        "(O, OFS) by Mon 11-09.")
    assert c["alternatives"] == []


def test_a_probable_player_and_a_dropped_player_are_said_as_they_are():
    w, rows = make_world(), []
    enter(w, rows, "Hayden move: IL+Pat Hayden01 IL-Chet Holmgren")
    (c,) = cards(make_world(now=FRI, tags={"Pat Hayden01": "P"}), rows)["Hayden"]
    assert c["why"].startswith("Pat Hayden01 is only listed as probable")
    w, rows = make_world(), []
    enter(w, rows, "Benton move: +Desmond Bane -Pat Benton01")
    gone = make_world(now=FRI)
    gone.rosters["Benton"].remove("Pat Benton01")
    (c,) = cards(gone, rows)["Benton"]
    assert c["why"] == "Pat Benton01 isn't on your roster any more."


def test_a_broken_trade_is_on_both_sides_cards_and_nobody_elses():
    w, rows = make_world(), []
    enter(w, rows, "Trade: Nick gets Pat Garrett01; Garrett gets Pat Nick01")
    gone = make_world(now=FRI)
    gone.rosters["Nick"].remove("Pat Nick01")
    got = cards(gone, rows)
    assert [m for m in M if got[m]] == ["Nick", "Garrett"]
    assert got["Nick"][0]["why"] == "Pat Nick01 isn't on your roster any more."
    assert got["Garrett"][0]["why"] == "Pat Nick01 isn't on Nick's roster any more."
    assert got["Nick"][0]["head"] == "Your trade for Mon 11-09 no longer works"


def test_every_problem_has_a_code_with_a_sentence():
    """simulate's problems and its parts stay in step, and no code falls through to the ledger's jargon."""
    src = (ROOT / "modules" / "move_ledger.py").read_text(encoding="utf-8")
    body = src[src.index("def simulate("):src.index("# the coming week's free-agent pool")]
    codes = set(re.findall(r'"(in_il|not_on_roster|not_eligible|il_full|not_in_il|traded_from_il|not_givers|on_roster|roster_full)"\)', body)) \
        | set(re.findall(r'"(not_in_il)",\n', body))
    w = make_world()
    for code in codes:
        s, _ = ml.plain_why(w, {"player": "Pat Nick01", "manager": "Nick", "other": "Garrett", "phase": "add",
                                "code": code}, "LEDGER", w.window_day(4), "Nick")
        assert s != "LEDGER" and "rule" not in s, code
    assert len(codes) == 9


# ------------------------------------------------------------------ the pricing behind the buttons

def test_the_grammar_takes_an_activation_with_a_drop_and_without_entry():
    for t in ("Nick: IL-Hurt Guy -Spare", "Nick: IL-Hurt Guy -Spare; without entry 3",
              "Nick: +Both Guy -Spare claim; without entry 12; weeks 2-3"):
        assert gp.format_request(gp.parse(t, M)) == t
    assert gp.parse("Nick: +Both Guy -Spare", M).without is None
    for bad, why in (("Nick: IL-Hurt Guy", "IL- is not a step"), ("Nick: IL-Hurt Guy -Spare; +Both Guy", "on its own"),
                     ("Nick: +A -B; without entry 1; without entry 2", "once")):
        with pytest.raises(gp.PriceRefused, match=why):
            gp.parse(bad, M)


def test_the_activation_is_the_engines_own_measure_of_that_plan():
    inp = F.returner_inputs(F.fixture(returner=True))
    st = inp.managers["Nick"]
    act = av.activation_step(inp, "Nick")
    assert act and "Hurt Guy" in act["back"]
    drop = next(n for n in st.active if n not in act["drops"])
    res = gp.price_request(inp, gp.parse(f"Nick: IL-Hurt Guy -{drop}", M), opponents=F.OPP, ties=TIES,
                           rules=ag.NoiseRules(2.0, 0.01, 0.01, 0.005))
    (s,) = res["steps"]
    assert s["kind"] == "activate" and s["drop"] == drop and "adds_left_before" not in s
    by = {w["week"]: w["dwp"] for w in s["weeks"]}
    tot = {w["week"]: w["dwp"] for w in res["total"]["weeks"]}
    assert by == pytest.approx(tot, abs=1e-6)
    w1 = inp.horizon[0]
    known = {w1: {"Nick": {"il_place": [], "drop": [drop], "add": [], "il_activate": ["Hurt Guy"]}}}
    ros = av.grid_rosters(av._plan(av.with_open(inp, max(res["report_weeks"])), known), "Nick", [w1])
    assert ros == {k: v for k, v in res["_known"]["plan_grid"]["after"].items() if k in ros}
    txt = gp.summary_text(res)
    assert f"Hurt Guy out of his IL slot, {drop} dropped" in txt and "no add used" in txt


def test_the_activation_refusals():
    inp = F.returner_inputs(F.fixture(returner=True))
    for t, why in (("Nick: IL-Spare -Bench 0", "IL slots"), ("Nick: IL-Hurt Guy -Wire 0", "not on Nick's roster")):
        with pytest.raises(gp.PriceRefused, match=why):
            gp.price_request(inp, gp.parse(t, M), opponents=F.OPP, ties=TIES)


def _ledger(tmp_path):
    rows = []
    enter(make_world(), rows, "Hayden move: IL+Pat Hayden01 IL-Chet Holmgren")
    (tmp_path / "config").mkdir()
    ml.write_entries(tmp_path, [], rows)
    return rows


def test_without_entry_reads_as_voided_everywhere_and_never_writes(tmp_path):
    rows = _ledger(tmp_path)
    before = (tmp_path / ml.LEDGER_FILE).read_bytes()
    with ml.without_entry(1):
        got = ml.read_rows(tmp_path)
        assert ml.entries(got)[0]["voided"] and ml.live(make_world(), ml.entries(got), []) == []
        with pytest.raises(ml.LedgerError, match="never writes"):
            ml.write_entries(tmp_path, got, [])
    assert ml.read_rows(tmp_path) == rows and (tmp_path / ml.LEDGER_FILE).read_bytes() == before
    with ml.without_entry(9):                                                    # no such entry: nothing changes
        assert ml.read_rows(tmp_path) == rows
    with ml.without_entry(None):
        assert ml.read_rows(tmp_path) == rows


def test_without_entry_is_only_his_own_waiting_entry(tmp_path):
    from types import SimpleNamespace as NS
    _ledger(tmp_path)
    with ml.without_entry(1):
        ctx = NS(rows=ml.read_rows(tmp_path), states=[], world=make_world())
    gp.check_without(ctx, gp.parse("Hayden: IL-Chet Holmgren -Pat Hayden01; without entry 1", M))
    for t in ("Nick: +A -B; without entry 1", "Hayden: +A -B; without entry 7"):
        with pytest.raises(gp.PriceRefused, match="no entry"):
            gp.check_without(ctx, gp.parse(t, M))
    ctx.states = [{"row": "state", "entry": 1, "state": "applied"}]
    with pytest.raises(gp.PriceRefused, match="isn't waiting"):
        gp.check_without(ctx, gp.parse("Hayden: +A -B; without entry 1", M))


# ------------------------------------------------------------------ the snapshot

def test_the_snapshots_parts_the_private_one_is_outside_the_core():
    from types import SimpleNamespace as NS
    rows = []
    enter(make_world(), rows, "Hayden move: IL+Pat Hayden01 IL-Chet Holmgren")
    p = gs.recheck_part(NS(now=FRI, world=make_world(now=FRI, tags={"Pat Hayden01": "HEALTHY"}), rows=rows, states=[]))
    assert p["as_of"].startswith("2026-11-07") and len(p["by_manager"]["Hayden"]) == 1 and p["by_manager"]["Nick"] == []
    assert gs.core_chars({"a": 1, "ledger_recheck": p}) == gs.core_chars({"a": 1})


def test_the_trusted_outlets_are_the_injury_drafters_config_and_a_missing_key_raises():
    import json
    c = json.loads((ROOT / "config" / "league_config.json").read_text(encoding="utf-8"))
    assert gs.player_news_part(c) == {"trusted_domains": c["injury_drafts"]["trusted_domains"],
                                      "fresh_hours": c["injury_drafts"]["fresh_hours"]}
    for k in ("trusted_domains", "fresh_hours"):
        bad = {"injury_drafts": {a: b for a, b in c["injury_drafts"].items() if a != k}}
        with pytest.raises(KeyError):
            gs.player_news_part(bad)
    for f in (ROOT / "deploy" / "gm-worker").glob("src/*.js"):                   # the Worker keeps no copy
        assert "rotowire" not in f.read_text(encoding="utf-8").lower(), f.name
