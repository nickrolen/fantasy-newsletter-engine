"""CV1 (claude/HANDOFF_CV1_COVERAGE_AND_FIXES_2026-12-22.md).

A. every player we name has a card, a row and stats (modules/coverage): each source by hand, history left out, a
   source that can't be read said, the names on none of the hub's lists added, the check's words; the Yahoo ids
   on file (player_actuals.filed_ids); an injury entry's team.
B. the trade ideas' value check at the screen (modules/trade_ideas, docstring 9).
C. "How the lines have done" since the current engine's first week (modules/lines_calibration).
D. the career calendar's fixes (s.5): no sign on 0.0, no shortcut with nothing to compare, the page's words.

(s.2, the override search, is tests/test_override_rows.py.) Made-up names only.
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]

from modules import coverage as cov, hub_cards as hc, hub_state as hs, player_actuals as pa      # noqa: E402
from modules import trade_ideas as ti                                                             # noqa: E402
from modules.data_loader import CURRENT_SEASON                                                    # noqa: E402

NOW = datetime(2026, 12, 22, 12, tzinfo=timezone(timedelta(hours=-8)))


# =============================================================================
# A. who is named
# =============================================================================

@pytest.mark.parametrize("text,got", [
    ("Tim Harlow Jr. scored 40", {"Tim Harlow Jr."}),           # the longest name, not the father's
    ("Tim Harlow scored 40", {"Tim Harlow"}),
    ("Jimmy Boone had 30", {"Jimmy Boone III"}),                # without his suffix, and nobody else has that name
    ("Nikola Peric and N\u0131kola", {"Nikola Peri\u0107"}),    # accents fold both ways
    ("Nikola Peri\u0107\u2019s night", {"Nikola Peri\u0107"}),
    ("De\u2019Von Marsh", {"De'Von Marsh"}),                    # a curly apostrophe
    ("Harlow had 40; Boone sat", set()),                        # a last name can't say who
    ("Tim Harlowe", set()), ("Arti Mossman", set())])           # whole words
def test_full_names_only_longest_first(text, got):
    v = cov.Vocabulary(["Tim Harlow", "Tim Harlow Jr.", "Jimmy Boone III", "Nikola Peri\u0107", "De'Von Marsh", "Ti Moss",
                        "Mononym"])
    assert v.find(text) == got


def _write(b, rel, obj):
    p = b / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")


ISSUE = "week08-0123456789ab"


@pytest.fixture
def base(tmp_path, monkeypatch):
    """One made-up player a source, so each is found by his own source and no other."""
    b = tmp_path
    everyone = ["Advice Option", "Idea Give", "Idea Drop", "Idea Add", "Traded Now", "Ledger Claim", "Hurt Entry",
                "Rest Entry", "Open Draft", "Open Card", "Drafted Now", "Record Now", "Top Night", "News Guy", "Old Record",
                "Shut Card", "No Entry", "Flag Guy", "Traded Then"]
    pd.DataFrame({"player_name": everyone, "yahoo_id": range(1, len(everyone) + 1)}).to_excel(
        _p(b, "data/PLAYERLIST.xlsx"), index=False)
    _write(b, "config/ROSTERS.json", {"rosters": {"Marcus": ["Zed Alpha"]}})
    _write(b, "data/player_actuals.json", {"version": 1, "season": CURRENT_SEASON, "first_day": "2026-10-20",
                                           "players": {}, "roster_names": {}})
    _write(b, "data/NBA_PLAYER_REFERENCE.json", {"seasons": {"this_season": {"players": {"Zed Alpha": "AAA"}}}})
    _write(b, "output/advice_latest.json", {"goals": {"managers": {"Marcus": {"bal": {"options": [
        {"add": "Advice Option", "text": "x"}]}}}}, "managers": {}, "inputs": {"note": "Old Record"}})
    _write(b, "output/trade_ideas.json", {"schema": ti.SCHEMA, "trades": {"t1": {
        "gives": {"Marcus": ["Idea Give"]}, "drops": {"Dana": ["Idea Drop"]}, "adds": {"Marcus": ["Idea Add"]}}}})
    _write(b, "config/TRADES.json", {"trades": [{"season": CURRENT_SEASON, "players": [{"player_name": "Traded Now"}]},
                                                {"season": "2025-26", "players": [{"player_name": "Traded Then"}]}]})
    _write(b, "config/INJURY_OVERRIDES.json", {"players": [{"player_name": "Hurt Entry", "nba_team": "BBB"}],
                                               "rest": [{"player_name": "Rest Entry"}],
                                               "rest_no_entry": [{"player_name": "No Entry"}]})
    soon, past = (NOW + timedelta(days=1)).isoformat(), (NOW - timedelta(days=1)).isoformat()
    _write(b, "output/injury_drafts.json", {
        "drafts": [{"player": "Open Draft", "pushed": True, "valid_until": soon},
                   {"player": "Shut Card", "pushed": True, "valid_until": past},
                   {"player": "Shut Card", "pushed": False, "valid_until": soon}],
        "flag_cards": [{"player": "Open Card", "pushed": True, "valid_until": soon, "worker_state": None},
                       {"player": "Shut Card", "pushed": True, "valid_until": soon, "worker_state": "applied"}]})
    _write(b, "config/DRAFT_PICKS_CURRENT.json", {"picks": [{"player_name": "Drafted Now"}]})
    _write(b, "config/RECORDS.json", {"all_time": {"best": [{"player_name": "Record Now", "season": CURRENT_SEASON},
                                                            {"player_name": "Old Record", "season": "2019-20"}]}})
    _write(b, f"output/hub_archive/{ISSUE}.html", "<style>.Old{}</style><p><b>News</b> Guy had 50.</p>")
    from modules import move_ledger, nba_top_night, open_flags
    monkeypatch.setattr(move_ledger, "read_rows", lambda base: [{"parsed": {"add": ["Ledger Claim"]}}])
    monkeypatch.setattr(nba_top_night, "read", lambda base: {"top": [{"name": "Top Night", "points": 70.0}] + [
        {"name": f"Low {i}", "points": 10.0 - i} for i in range(9)]})
    _write(b, "output/nightly_runs.jsonl", "")
    monkeypatch.setattr(open_flags, "latest_block", lambda base: {"issues": [{"player": "Flag Guy"}]})
    return b


def _p(b, rel):
    (b / rel).parent.mkdir(parents=True, exist_ok=True)
    return b / rel


def _payload():
    from test_hub import sample_payload
    p = sample_payload()
    p["newsletter"]["current"] = {"week": "8", "label": "Week 8", "file": f"{ISSUE}.enc", "size": "1 KB"}
    return p


FA = [{"player_name": f"Pool {i:02d}", "projectedFPPG": 50.0 - i} for i in range(60)]


def _named(b, p=None, **k):
    return cov.named(b, p or _payload(), now=NOW, fa_records=FA, season_names=["Season Guy"], **k)


def test_each_source_names_its_own_and_history_names_nobody(base):
    nm = _named(base)
    assert nm["errors"] == {}
    where = nm["players"]
    want = {"Advice Option": "advice", "Idea Give": "trade_ideas", "Idea Drop": "trade_ideas", "Idea Add": "trade_ideas",
            "Traded Now": "trades", "Ledger Claim": "ledger", "Hurt Entry": "injuries", "Rest Entry": "injuries",
            "Open Draft": "injury_cards", "Open Card": "injury_cards", "Flag Guy": "flags", "Drafted Now": "season",
            "Season Guy": "season", "Record Now": "records", "Top Night": "last_night", "News Guy": "newsletter",
            "Pool 00": "gm_free_agents"}
    assert {n: where[n] for n in want} == {n: [s] for n, s in want.items()}
    assert where["Zed Alpha"] == ["rosters", "trade_block"]
    assert not {"Old Record", "Shut Card", "No Entry", "Traded Then", "Low 8"} & set(where)
    from modules.gm_snapshot import FA_N
    assert f"Pool {FA_N - 1:02d}" in where and f"Pool {FA_N:02d}" not in where       # the GM's own list, no deeper
    assert set(cov.LABELS) >= {s for s, _f in cov.SOURCES} | set(cov.HUB_LISTS)


def test_a_source_that_cant_be_read_is_said_and_the_rest_still_read(base):
    (base / "config" / "RECORDS.json").write_text("{", encoding="utf-8")
    (base / "output" / "hub_archive" / f"{ISSUE}.html").unlink()
    nm = _named(base)
    assert set(nm["errors"]) == {"records", "newsletter"} and "Hurt Entry" in nm["players"]
    said = cov.lines(dict(cov.check(_payload(), None, nm)))
    assert any(x.startswith("Coverage couldn't read the newest newsletter: ") for x in said)


def test_one_player_by_two_spellings_is_one_entry_with_both_places(base):
    p = _payload()
    _write(base, "config/INJURY_OVERRIDES.json", {"players": [{"player_name": "Z\u00e9d Alpha"}]})
    assert _named(base, p)["players"]["Zed Alpha"] == ["rosters", "trade_block", "injuries"]


def test_the_extra_names_get_a_card_and_the_next_fetch(base):
    p = _payload()
    ex = cov.extra(_named(base, p))
    assert "Hurt Entry" in {x["name"] for x in ex} and "Zed Alpha" not in {x["name"] for x in ex}
    before = json.dumps(dict(p, cards=None), sort_keys=True)                # strip leaves "cards": None
    p["also_named"] = [dict(x, tags=[{"text": "O", "kind": "out"}]) for x in ex if x["name"] == "Hurt Entry"]
    reg = hc.annotate(p)["players"]
    assert reg["hurt-entry"] == {"name": "Hurt Entry", "kind": "free_agent", "manager": "", "status": [
        {"text": "Free agent", "kind": "fa"}, {"text": "O", "kind": "out"}]}
    assert p["also_named"][0]["card"] == "hurt-entry"
    _write(base, "output/hub_state.json", p)
    assert "Hurt Entry" in pa.hub_names(base)[0]                       # his daily lines: the next actuals run
    hc.strip(p)
    _write(base, "output/hub_state.json", p)
    assert "Hurt Entry" in pa.hub_names(base)[0]                       # and when the cards failed
    del p["also_named"]
    assert json.dumps(p, sort_keys=True) == before


def test_a_name_that_shares_another_players_card_key_is_left_out_not_every_card():
    p = _payload()
    p["also_named"] = [{"name": "Zed. Alpha-", "where": ["newsletter"]}, {"name": "Fine Guy", "where": ["newsletter"]}]
    from modules.headshots import player_slug
    clash = next((n for n in ("Zed-Alpha", "Zed  Alpha", "Zed. Alpha-") if player_slug(n) == "zed-alpha"), None)
    assert clash
    real = hc.Keys.key

    def key(self, name):
        if name == "Zed. Alpha-":
            raise hc.CardsError("two players share the card key 'zed-alpha'")
        return real(self, name)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(hc.Keys, "key", key)
        reg = hc.annotate(p)["players"]
    assert "fine-guy" in reg and p["also_named"][0]["card"] is None and "share the card key" in p["also_named"][0]["left_out"]


def _side(names, note=None):
    return {"players": {"rows": [{"name": n, "season_note": (note or {}).get(n, "")} for n in names]}}


def test_the_check_says_who_lacks_what():
    p = _payload()
    p["also_named"] = [{"name": "New Guy", "where": ["injuries"]}]
    hc.annotate(p)
    nm = {"players": {"Zed Alpha": ["rosters"], "New Guy": ["injuries"], "No Card": ["newsletter", "advice"]}, "errors": {}}
    rec = cov.check(p, _side(["Zed Alpha", "New Guy"], {"New Guy": "his daily lines are fetched from tonight"}), nm)
    assert (rec["named"], rec["with_all"], rec["added"]) == (3, 1, 1)
    assert [x["name"] for x in rec["no_card"]] == [x["name"] for x in rec["no_row"]] == ["No Card"]
    assert rec["no_stats"] == [{"name": "New Guy", "where": ["injuries"], "why": "his daily lines are fetched from tonight"}]
    assert cov.lines(rec) == ["Named with no card: 1: No Card (the newest newsletter, Advice)",
                              "Named with no stats this season yet: 1: New Guy (injury and rest entries)"]
    assert cov.check(p, _side(["Zed Alpha"]), dict(nm, players={"Zed Alpha": ["rosters"]}), cards={"cards": {}})["no_card"]
    assert cov.lines(None) == [] and cov.lines({"error": "X: y"}) == ["Coverage check FAILED: X: y"]


def test_a_name_the_page_shows_and_no_source_has_is_a_gap_unless_its_history():
    v = cov.Vocabulary(["Page Guy", "Old Guy", "Zed Alpha"])
    p = {"v2": {"home": {"x": ["Page Guy had 50"]}, "tstats": {"a": "Old Guy"}, "league": {"managers": {"a": "Old Guy"}}},
         "coverage": {"a": "Old Guy"}}
    side = {"league_history": {"a": ["Old Guy"]}, "moved": {"tstats.parts": "Old Guy", "league.managers": ["Old Guy"],
                                                            "market.moves": "Zed Alpha"}}
    assert cov.page_names(p, side, v) == {"Page Guy", "Zed Alpha"}
    rec = cov.check(p, side, {"players": {"Zed Alpha": ["rosters"]}, "errors": {}}, vocab=v)
    assert {"name": "Page Guy", "where": ["page"]} in rec["no_card"]


def test_the_hub_build_leaves_out_a_listed_player_with_no_tag_and_a_failure_is_soft(monkeypatch):
    p, said = _payload(), []
    monkeypatch.setattr(cov, "vocabulary", lambda base: "V")
    monkeypatch.setattr(cov, "named", lambda *a, **k: {"players": {"No Tag": ["injuries"], "Off List": ["newsletter"],
                                                                   "Tagged": ["injuries"]}, "errors": {}})
    monkeypatch.setattr(hs, "free_agent_status", lambda av, n, tag, window: {"chips": [{"text": tag, "kind": "out"}]})
    kw = dict(now=NOW, fa_records=[], fa_av=NS(tags={"Tagged": "O"}), info={"No Tag": {"nba_team": "AAA"}}, window=[],
              season_names=[], echo=said.append)
    nm = hs.coverage_named(ROOT, p, **kw)
    assert [(x["name"], x["tags"]) for x in p["also_named"]] == [("Off List", []), ("Tagged", [{"text": "O", "kind": "out"}])]
    assert "No Tag" in nm["errors"]["free_agents"]                  # hub_v2.players would refuse the whole build on him

    def boom(*a, **k):
        raise ValueError("bad file")
    monkeypatch.setattr(cov, "named", boom)
    nm = hs.coverage_named(ROOT, p, **kw)
    assert p["also_named"] == [] and nm == {"error": "ValueError: bad file"} and "COVERAGE LIST FAILED" in said[-1]
    p["coverage"] = hs.coverage_check(p, None, nm)
    from modules.hub_v2 import data as v2data
    assert "Coverage check FAILED: ValueError: bad file" in v2data.soft_notes(p)        # the run's record says so


def test_the_yahoo_ids_on_file(tmp_path):
    _write(tmp_path, "data/player_actuals.json", {"version": 1, "season": CURRENT_SEASON, "first_day": "2026-10-20",
                                                  "players": {"11": {"name": "Cache Guy", "days": {}}}, "roster_names": {}})
    _write(tmp_path, "data/historical/NBA_SEASONS.json", {"players": {
        "21": {"name": "Season Gu\u00fd", "seasons": {"2025-26": {}}}, "22": {"name": "Old Namesake", "seasons": {"2014-15": {}}},
        "23": {"name": "Two Ids", "seasons": {"2025-26": {}}}, "24": {"name": "Both Files", "seasons": {"2024-25": {}}}}})
    _write(tmp_path, "data/historical/NBA_GAMELOGS.json", {"players": {
        "a": {"name": "Log Guy", "yahoo": "31", "seasons": {"2025-26": []}},
        "b": {"name": "Two Ids", "yahoo": "32", "seasons": {"2025-26": []}},
        "c": {"name": "Both Files", "yahoo": "24", "seasons": {"2024-25": []}},
        "d": {"name": "No Id", "yahoo": None, "seasons": {"2025-26": []}}}})
    got = pa.filed_ids(tmp_path, ["Cache Guy", "Season Guy", "Old Namesake", "Two Ids", "Both Files", "Log Guy", "No Id",
                                  "S. Guy"])
    assert got == {"Cache Guy": 11, "Season Guy": 21, "Both Files": 24, "Log Guy": 31}
    pd.DataFrame({"player_name": ["Listed Guy"], "yahoo_id": [1]}).to_excel(tmp_path / "data" / "PLAYERLIST.xlsx", index=False)
    assert pa.extra_ids(tmp_path, ["Listed Guy", "Log Guy", "No Id"]) == ({"Listed Guy": 1, "Log Guy": 31}, ["No Id"])


def test_an_injury_entrys_team_only_where_the_reference_has_none(tmp_path):
    from modules.hub_v2.players import reference_teams
    _write(tmp_path, "data/NBA_PLAYER_REFERENCE.json", {"seasons": {"this_season": {"players": {"Has Team": "AAA"}}}})
    _write(tmp_path, "config/INJURY_OVERRIDES.json", {"players": [{"player_name": "Has Team", "nba_team": "OLD"},
                                                                  {"player_name": "Out All Year", "nba_team": "bbb"}]})
    r = reference_teams(tmp_path)
    assert r["Has Team"] == "AAA" and r["Out All Year"] == "BBB"


# =============================================================================
# B. the value check at the screen
# =============================================================================

def _sv(gives, gets):
    return ti.SideValue(gives, gets, 0.0, 0.0)


FAIR, FAR = _sv(300.0, 290.0), _sv(300.0, 100.0)


def _cand(a, b, x, y, ra=1.0, rb=1.0, va=FAIR, vb=FAIR, drop_a=(), no_drop=None):
    c = ti.Cand(a, b, (x,), (y,))
    c.screen = {a: {"rank": ra, "value": va, "drops": list(drop_a)}, b: {"rank": rb, "value": vb, "drops": []}}
    if no_drop is not None:
        c.screen[a]["value_no_drop"] = no_drop
    return c


def test_only_a_stand_in_drop_that_decides_earns_a_second_look():
    d = lambda **k: ti.drop_decides(_cand("Marcus", "Dana", "A", "B", **k))
    assert not d()                                                              # fair: nothing to look at again
    assert not d(va=FAR)                                                        # no drop: the priced check's answer too
    assert d(va=FAR, drop_a=["Bench"], no_drop=FAIR)                            # the drop made it unfair
    assert not d(va=FAR, drop_a=["Bench"], no_drop=FAR)                         # unfair even with a free drop
    assert not d(va=FAR, drop_a=["Bench"], no_drop=FAIR, vb=FAR)                # and the other side fails on its own


def test_the_shortlist_is_round_robin_with_no_shared_player():
    M = ["Marcus", "Dana", "Tyler"]
    c1, c2 = _cand("Marcus", "Dana", "A", "B", 9, 1), _cand("Marcus", "Dana", "A", "C", 8, 7)
    c3, c4 = _cand("Marcus", "Tyler", "D", "E", 5, 2), _cand("Dana", "Tyler", "B", "F", 3, -1)
    assert ti.shortlist([c4, c3, c2, c1], M, 3, 12) == [c1, c2, c3, c4]         # c4: Dana's second (c1 shares A
    c5 = _cand("Dana", "Tyler", "C", "G", 3, -1)                                            # with her first)
    assert ti.shortlist([c5, c3, c2, c1], M, 3, 12) == [c1, c2, c3]                         # C is in her first already
    assert ti.shortlist([c4, c3, c2, c1], M, 3, 2) == [c1, c2] and ti.shortlist([c1], M, 3, 0) == []


@pytest.fixture(scope="module")
def league():
    import test_g2b_trade_choice as G
    return G._inputs(G._fixture())


@pytest.mark.slow                    # the whole screen on G2b's league, three times (~8 s each on 3.14)
def test_the_build_prices_the_fair_ones_and_keeps_the_second_looks_last(league, monkeypatch):
    import test_v3_trade_ideas as V
    blob, seen, _tw = V._build(league, monkeypatch, V._helps_all)
    sc = blob["screened"]
    assert 0 < sc["fair"] <= sc["passed"] and len(seen) == len(blob["shortlist"]) <= V.R.max_priced
    slots = [r["slot"] for r in blob["shortlist"]]
    assert slots.count("second look") <= ti.UNFILTERED_SLOTS and slots == sorted(slots)      # "fair" first
    for r in blob["shortlist"]:
        far = [v["gives"] - v["gets"] >= ti.FAIR_GAP_POINTS and v["gives"] - v["gets"] >= ti.FAIR_GAP_SHARE * v["gives"]
               for v in r["screen_value"].values()]
        assert any(far) == (r["slot"] == "second look")
    # nothing fair at the screen, and only the stand-in to blame: the second looks alone are priced
    monkeypatch.setattr(ti, "screen_fair", lambda c: False)
    monkeypatch.setattr(ti, "drop_decides", lambda c: True)
    blob, seen, _tw = V._build(league, monkeypatch, V._helps_all)
    assert 0 < len(seen) <= ti.UNFILTERED_SLOTS and blob["screened"]["fair"] == 0
    # nothing fair and nothing to look at again: nothing is priced, and every team says so
    monkeypatch.setattr(ti, "drop_decides", lambda c: False)
    blob, seen, _tw = V._build(league, monkeypatch, V._helps_all)
    assert seen == [] and {t["note"] for t in blob["teams"].values()} == {ti.NONE_TEXT}


# =============================================================================
# C. the lines since week 7
# =============================================================================

def test_the_lines_since_the_current_engine_with_the_overs(tmp_path):
    from modules import lines_calibration as lc
    from test_bt1_bets import _log, _rec
    _log(tmp_path, [_rec(6, "closing", 70.0, 1600, 1500), _rec(7, "closing", 55.0, 1400, 1500),
                    _rec(7, "closing", 60.0, 1600, 1595, mid="Jordan|Tyler"),
                    _rec(8, "closing", 60.0, 1500, 1500)])                     # a tie, and exactly on the total
    s = lc.summary(tmp_path, "2026-27")
    assert (s["n"], s["fav"], s["cover"], s["over"]) == (4, "2 of 3", "1 of 4", "2 of 3")
    assert s["since"] == {"week": 7, "n": 3, "fav": "1 of 2", "cover": "0 of 3", "over": "1 of 2"}
    assert lc.summary(tmp_path, "2027-28") == {"n": 0}


def test_the_card_prints_both_rows_and_keeps_the_small_sample_line():
    from modules.hub_v2 import page_money as PM
    bv = {"record": [{"t": "Season", "n": "10 matchups", "fav": "5 of 10", "cover": "4 of 10", "over": "8 of 10"},
                     {"t": "Since Wk 7", "n": "4 matchups", "fav": "2 of 4", "cover": "1 of 4", "over": "2 of 4"}]}
    html = PM.bets_html(bv, lambda t: "")
    assert html.count("<tbody><tr>") == 1 and "<td>Season<span" in html and "<td>Since Wk 7<span" in html
    assert 'data-colh="lines|over"' in html and "8 of 10" in html and "A small sample" in html and "engine" not in html
    one = PM.bets_html({"record": bv["record"][:1]}, lambda t: "")
    assert "Since Wk" not in one and "priced the way" not in one


# =============================================================================
# D. the career calendar
# =============================================================================

def _season(s, y, fps):
    return {"s": s, "team": "AAA", "g": [[(date(y, 10, 22) + timedelta(days=i)).isoformat(), "BBB", f, None]
                                         for i, f in enumerate(fps)]}


def test_a_gap_that_prints_as_zero_has_no_sign():
    from modules.hub_v2 import glog as G
    sub = lambda avg, career: G.cal_summary([["2026-10-22", avg, None]], career)["tiles"][0][2]
    assert sub(30.0, 30.04) == sub(30.04, 30.0) == "0.0 vs career"
    assert sub(31.0, 30.0) == "+1.0 vs career" and sub(29.0, 30.0) == "\u22121.0 vs career"


def test_an_absence_with_no_game_on_either_side_has_no_shortcut():
    from modules.hub_v2 import glog as G
    out = [None] * (G.CAL_OUT_MIN + 2)
    assert G.calendar_view([_season("2026-27", 2026, out)])["outs"] == []                       # a rookie yet to play
    assert len(G.calendar_view([_season("2026-27", 2026, [30.0] + out)])["outs"]) == 1          # hurt, not back
    assert len(G.calendar_view([_season("2026-27", 2026, out + [30.0])])["outs"]) == 1          # his debut came late


def test_the_page_says_no_game_since_and_doesnt_compare_a_stretch_with_itself():
    from modules.hub_v2 import page_players as PP
    js = "".join(v for v in vars(PP).values() if isinstance(v, str) and "function calOut(" in v)
    assert "before it, none since" in js and "after it, none before" in js
    assert "pick=P&&P[0]===A&&P[1]===B" in js and "if(P&&!pick){" in js
    assert "(v==='0.0'?'':" in js


def test_a_season_averaging_under_zero_draws_no_average_line_under_the_axis():
    """12-23, Kon Knueppel's card: one game at -2.2 put the dashed line and "avg -2.2" through the caption."""
    from modules.hub_v2 import glog
    sea = {"s": "2026-27", "g": [["2026-11-02", "@BOS", None, "out"], ["2026-11-04", "CHI", -2.2, ""]]}
    c = glog.season_chart(sea, "-2.2")
    assert c["avg"] is None and c["caption"].endswith("avg \u22122.2") and "Best \u22122.2" in c["axis"][1]
    assert [b["h"] for b in c["bars"]] == ["0%", "1.5%"]                      # his game still shows, and can be tapped
    c = glog.season_chart({"s": "2026-27", "g": [["2026-11-04", "CHI", 40.0, ""]]}, "40.0")
    assert c["avg"] == {"y": "100.0%", "t": "avg 40.0"} and c["bars"][0]["h"] == "100.0%"
