"""12-27 (Nick): an IL plan that broke (Benton: Davis lost his tag) is replaced by the new plan he posts; Home says the
plan broke; Advice can weigh dropping a player whose activation is posted (issue 174); a trade is priced during the
lock on the tags the line was priced on; one last check before the first tip. Made-up data throughout."""
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]

from modules import advice_v2 as av, move_ledger as ml                          # noqa: E402
from test_move_ledger import make_world, at, enter                              # noqa: E402

FRI = at("2026-11-07", 0, 5)
SWAP = "Hayden move: IL+Pat Hayden01 IL-Chet Holmgren"


def broken():
    rows = []
    enter(make_world(), rows, SWAP)
    return make_world(now=FRI, tags={"Pat Hayden01": "HEALTHY", "Pat Hayden03": "O"}), rows


@pytest.mark.parametrize("text", ["Hayden move: IL+Pat Hayden03 IL-Chet Holmgren",
                                  "Hayden move: IL-Chet Holmgren -Pat Hayden02", "Hayden move: -Chet Holmgren"])
def test_a_new_plan_for_the_same_player_replaces_the_broken_one(text):
    w, rows = broken()
    enter(w, rows, text)
    new = rows[-1]
    assert new["replaces"] == 1 and new["checks"][0].startswith("replaces entry 1 (") and len(rows) == 2
    ml._validate_entry_rows(rows, "x")
    old = ml.entries(rows, [])[0]
    assert ml.state_of(old, []) == "void" and old["voided"]["reason"] == "replaced by entry 2"
    assert ml.recheck_cards(w, rows, [])["Hayden"] == []
    window = make_world(now=at("2026-11-09", 0, 2), tags={"Pat Hayden01": "HEALTHY", "Pat Hayden03": "O"})
    assert ml.checklist(window, rows, [], 4)["stopped"] == []


def test_only_a_broken_plan_is_replaced_and_only_by_one_that_settles_it():
    w, rows = broken()
    enter(w, rows, "Hayden move: -Pat Hayden02")                                # nothing about Chet: beside it
    assert "replaces" not in rows[-1] and ml.recheck_cards(w, rows, [])["Hayden"]
    good, rows = make_world(tags={"Pat Hayden03": "O"}), []
    enter(good, rows, SWAP)                                                     # it still holds: never replaced
    with pytest.raises(ml.EntryRefused):
        enter(good, rows, "Hayden move: IL+Pat Hayden03 IL-Chet Holmgren")


def test_a_claim_stands_through_a_replacement():
    rows = []
    enter(make_world(), rows, "Nick move: +Desmond Bane IL+Anthony Edwards")
    bad = make_world(now=FRI, tags={"Anthony Edwards": "HEALTHY"})
    enter(bad, rows, "Nick move: +Desmond Bane -Anthony Edwards")
    assert rows[-1]["replaces"] == 1
    lv = ml.live(bad, ml.entries(rows, []), [])
    assert [e["id"] for e in lv] == [2]
    assert ml.adds_used(bad, ml.entries(rows, []), [], int(rows[0]["claim_week"]))["Nick"].count("Desmond Bane") == 1


def test_a_bad_replaces_row_is_refused():
    w, rows = broken()
    enter(w, rows, "Hayden move: IL+Pat Hayden03 IL-Chet Holmgren")
    with pytest.raises(ml.LedgerError, match="voided twice"):
        ml._validate_entry_rows(rows + [{"row": "void", "entry": 1, "by": "Nick", "on": "x", "reason": "y"}], "x")
    with pytest.raises(ml.LedgerError, match="not above it"):
        ml._validate_entry_rows([dict(rows[0]), dict(rows[1], replaces=9)], "x")


def test_home_says_the_plan_broke_and_what_waits():
    from modules.hub_v2.home import il_plan
    lv = {"chips": {"Benton": {"Well Guy": [{"text": "active from Mon 12-28", "kind": "new"}],
                               "Fit Guy": [{"text": "IL from Mon 12-28", "kind": "il"}]}},
          "joins": {"Benton": [{"player": "New One", "text": "+ New One joins Mon 12-28 (claimed Sat 12-26)"},
                               {"player": "New Two", "text": "+ New Two joins Mon 12-28 (claimed Sat 12-26)"}]}}
    p = il_plan(lv, "Benton", "Well Guy", lambda n: False)
    assert not p["planned"] and p["text"] == (
        "Benton\u2019s plan for Well Guy no longer works: Fit Guy has no O, OFS, Q or D tag, so he can\u2019t go to IL. "
        "Unless that changes by Mon 12-28, Benton needs a new plan, or his claims for New One and New Two wait for the "
        "next window.")
    assert il_plan(lv, "Benton", "Well Guy", lambda n: True)["planned"]
    assert il_plan({**lv, "joins": {}}, "Benton", "Well Guy", lambda n: False)["text"].endswith("needs a new plan.")


def test_a_player_dropped_by_a_move_isnt_also_activated():
    a = {10: {"Benton": {"il_place": ["Out Guy"], "drop": [], "add": [], "il_activate": ["Well Guy", "Other"]}}}
    b = {10: {"Benton": {"il_place": [], "drop": ["Well Guy"], "add": ["New"], "il_activate": []}}}
    got = av.merge_known(a, b)[10]["Benton"]
    assert got["il_activate"] == ["Other"] and got["il_place"] == ["Out Guy"] and got["drop"] == ["Well Guy"]
    assert a[10]["Benton"]["il_activate"] == ["Well Guy", "Other"]               # the inputs untouched


# the lock

def _locked(monkeypatch, rows, line, locked=True):
    from modules import gm_trade as gt, price_lock, tag_records, title_odds_run, week_state
    monkeypatch.setattr(price_lock, "status", lambda now, s=None: {
        "locked": locked, "league_day": "2026-12-26", "now": "", "first_tip": "2026-12-26T10:00-08:00"})
    monkeypatch.setattr(tag_records, "read", lambda base=".": rows)
    monkeypatch.setattr(title_odds_run, "line_anchors", lambda base: lambda w: line)
    monkeypatch.setattr(week_state, "week_for_date", lambda d, day: 9)
    data = NS(nba_schedule={}, get_current_rosters=lambda: {"Nick": ["A One", "B Two"], "Benton": ["C Three"]})
    return gt, NS(base=".", now=datetime(2026, 12, 26, 20, 47), data=data)


def _row(h, **tags):
    names = {"a": "A One", "b": "B Two", "c": "C Three"}
    return {"league_day": "2026-12-26", "taken_at": f"2026-12-26T{h:02d}:30:00-08:00",
            "tags": {"rostered": {names[k]: v for k, v in tags.items()}, "free_agents": {}}}


def test_during_the_lock_a_trade_is_priced_on_the_lines_own_tags(monkeypatch):
    rows = [_row(0, a="HEALTHY", b="Q", c="HEALTHY"), _row(8, a="Q", b="HEALTHY", c="HEALTHY"),
            _row(15, a="O", b="HEALTHY", c="D")]
    line = {"A One": ("Q", date(2026, 12, 26))}
    gt, ctx = _locked(monkeypatch, rows, line)
    tags, info = gt.pricing_tags(ctx)
    assert tags.get("A One") == "Q" and tags.get("C Three") == "HEALTHY"
    assert info == {"first_tip": "2026-12-26T10:00-08:00", "changed": ["A One", "C Three"]}
    gt, ctx = _locked(monkeypatch, rows, line, locked=False)                     # no lock: the latest, as before
    tags, info = gt.pricing_tags(ctx)
    assert info is None and tags.get("A One") == "O"
    gt, ctx = _locked(monkeypatch, rows[2:], line)                               # nothing on file matches: plain words
    with pytest.raises(gt.TradeRefused, match="Games are on"):
        gt.pricing_tags(ctx)


# the last check before the first tip

def test_the_last_check_runs_only_just_before_the_first_tip(monkeypatch):
    import run_guard as rg
    tz = rg.league_zone(ROOT)
    tip = datetime(2026, 12, 27, 12, 30, tzinfo=tz)
    monkeypatch.setattr(rg, "first_tip", lambda *a, **k: tip)
    monkeypatch.setattr(rg, "admits_afternoon", lambda *a, **k: (False, "no"))
    monkeypatch.setattr(rg, "window_days", lambda base: [])
    kind = lambda h, m: rg.afternoon_decision(datetime(2026, 12, 27, h, m, tzinfo=tz), ROOT)[0]
    assert [kind(11, 45), kind(12, 15), kind(12, 16), kind(12, 45), kind(13, 15)] == [None, "poll", "poll", None, None]
    monkeypatch.setattr(rg, "window_days", lambda base: [date(2026, 12, 27)])
    assert kind(12, 15) is None


# Nick, 12-28: Benton posted Boozer off IL and Coby White on, then put Naz Reid there himself in Yahoo. The plan
# "could not be made", so his claims stopped and every hub refresh failed.

NIGHT = at("2026-11-09", 0, 2)


def _posted(extra=()):
    rows = []
    for t in (SWAP, *extra):
        enter(make_world(), rows, t)
    return rows


def _now(il, **tags):
    return make_world(now=NIGHT, il_week=4, il={"Nick": ["Paolo Banchero"], "Hayden": il, "Garrett": ["Alex Sarr"], "Benton": []},
                      tags={"Chet Holmgren": "HEALTHY", "Pat Hayden03": "O", **{k.replace("_", " "): v for k, v in tags.items()}})


def test_his_own_il_change_settles_the_plan_and_his_claim_goes_ahead():
    rows = _posted(["Hayden move: +Desmond Bane -Pat Hayden05"])
    w = _now(["Tyrese Haliburton", "Pat Hayden03"])
    new, rep = ml.verify(w, rows, [], run_id="r")
    st = [x for x in new if x["row"] == "state"]
    assert [(x["entry"], x["state"], x["settled"]) for x in st] == [(1, "applied", True)]
    assert "Hayden set his own IL slots in Yahoo (Tyrese Haliburton, Pat Hayden03)" in st[0]["why"] and not rep["flags"]
    cl = ml.checklist(w, rows, new, 4)
    assert cl["stopped"] == [] and [(x["phase"], x["player"]) for x in cl["lines"]] == [
        ("drop", "Pat Hayden05"), ("add", "Desmond Bane")]


def test_slots_that_arent_valid_still_stop_him():
    rows = _posted(["Hayden move: +Desmond Bane -Pat Hayden05"])
    w = _now(["Tyrese Haliburton", "Pat Hayden03"], Pat_Hayden03="HEALTHY")
    new, _rep = ml.verify(w, rows, [], run_id="r")
    assert not [x for x in new if x["row"] == "state"]
    assert [x["team"] for x in ml.checklist(w, rows, new, 4)["stopped"]] == ["Hayden"]


def test_a_plan_made_as_posted_is_done_before_the_window_closes():
    rows = _posted(["Nick move: +Desmond Bane IL+Anthony Edwards"])
    w = _now(["Tyrese Haliburton", "Pat Hayden01"])
    new, rep = ml.verify(w, rows, [], run_id="r")
    st = [x for x in new if x["row"] == "state"]
    assert [(x["entry"], x["state"]) for x in st] == [(1, "applied")] and "settled" not in st[0]


def test_a_claim_with_an_il_move_is_done_once_yahoo_shows_both():
    from test_move_ledger import txn
    rows = []
    enter(make_world(), rows, "Nick move: +Desmond Bane IL+Anthony Edwards")
    tx = [txn(1, "2026-11-09T00:01:00-08:00", [("add", "Desmond Bane", None, "Nick")])]
    il = {"Nick": ["Paolo Banchero", "Anthony Edwards"], "Hayden": [], "Garrett": [], "Benton": []}
    new, _rep = ml.verify(make_world(now=NIGHT, il=il, il_week=4, txs=tx), rows, [], run_id="r")
    assert [(x["entry"], x["state"]) for x in new if x["row"] == "state"] == [(1, "applied")]


def test_half_a_swap_leaves_only_the_other_half():
    rows = _posted()
    w = _now(["Tyrese Haliburton"])
    new, _rep = ml.verify(w, rows, [], run_id="r")
    assert not [x for x in new if x["row"] == "state"]
    cl = ml.checklist(w, rows, new, 4)
    assert cl["stopped"] == [] and [(x["phase"], x["player"]) for x in cl["lines"]] == [("il_place", "Pat Hayden01")]


def _files(tmp_path, il, roster=("A", "B", "C", "D")):
    (tmp_path / "config").mkdir(exist_ok=True); (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "config/ROSTERS.json").write_text(json.dumps({"rosters": {"Hayden": list(roster), "Nick": ["X"]}}))
    (tmp_path / "data/IL_SLOTS.json").write_text(json.dumps({"fantasy_week": 4, "slots": {"Hayden": il}}))
    return tmp_path


def _mv(**k):
    return {"il_place": [], "drop": [], "add": [], "il_activate": [], **k}


def test_the_plan_is_priced_on_what_yahoo_has(tmp_path, capsys):
    def go(il, mv, traded=(), **f):
        out = {4: {"Hayden": mv, "Nick": _mv(add=["Z"], drop=["X"])}, 5: {}}
        ml._as_yahoo_has_it(_files(tmp_path, il, **f), out, set(traded))
        assert out[4]["Nick"] == _mv(add=["Z"], drop=["X"])                       # the others are untouched
        return out[4].get("Hayden")
    swap = _mv(il_place=["C"], il_activate=["B"])
    assert go(["A", "B"], swap) == swap                                          # not made yet
    assert go(["A", "C"], swap) == _mv()                                         # made
    assert go(["A"], swap) == _mv(il_place=["C"])                                # half made
    assert go(["A", "D"], swap) is None and "his IL slots are full" in capsys.readouterr().out
    assert go(["A", "D"], swap, traded=["Hayden"]) == swap
    assert go(["A", "B"], _mv(add=["N"], drop=["D"]), roster=("A", "B", "C", "N")) == _mv()
