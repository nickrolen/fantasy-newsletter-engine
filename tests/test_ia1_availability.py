"""IA1 (claude/HANDOFF_IA1_AVAILABILITY_2026-11-28.md): availability both ways.

  A. the NBA report decides the game it covers: the table row by row (not
     listed / Available / Probable play, Q and D are their chain's step, Out a
     certain miss), a team that did not submit gives nothing, a report that
     covers game 1 only leaves game 2 to the chain (or healthy after a play);
  B. Nick's "plays" entry: the grammar, the storage and history, the refusals,
     the three expiries;
  precedence: an out entry beats the report (and asks), the report's Out beats
     a plays entry, a plays entry beats Yahoo's O, OFS plus plays raises;
  one function: the line, the season pass's default path and the hub's grid
     read the same verdicts; Kyrie's case as a fixture; draw-for-draw: a world
     with no reports and no plays entries prices exactly as before.
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import flag_issues as fi                                          # noqa: E402
import overrides as ov                                            # noqa: E402
from modules import absence                                       # noqa: E402
from modules import hub_state as hs                               # noqa: E402
from modules import nba_injury_report as nr                       # noqa: E402
from modules import nightly                                       # noqa: E402
from modules import override_history as oh                        # noqa: E402
from modules import phone_entries as pe                           # noqa: E402
from modules import simulator_betting as sb                       # noqa: E402
from modules import tag_records                                   # noqa: E402
from modules import week_state as ws                              # noqa: E402
from modules.fetch_injury_statuses import Tags                    # noqa: E402
from modules.projections import TeamProjections                   # noqa: E402
from test_absence import MON, MWF, _betting_data, _proj           # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
N = 20000
CFG = nr.config()
Q, D, O = (absence.CHAIN_PLAY[t] for t in ("Q", "D", "O"))


# =============================================================================
# helpers
# =============================================================================

def _blocks(tag, decided=None, outs=None, as_of=None, n=N, seed=7):
    data = _betting_data({"BOS": MWF})
    teams = {"Nick": TeamProjections("Nick", {"A": _proj("A", "BOS")})}
    statuses = {"A": tag} if tag else {}
    return sb.tag_blocks(data, teams, statuses, sb.KeyedDraws(seed, n), MON, nba_outs=outs,
                         decided=decided, as_of=as_of).get("A")


def _avail(block, base=None, n=N):
    """[n, 3] available on MWF, through the simulator's own precedence."""
    entry = (None,) * 4 + (None, None, None, True)
    return np.stack([sb.entry_available(n, entry, d, None, block, base) for d in MWF], axis=1)


def _report(day, *rows):
    return {"nba_report": {"A": {day.isoformat(): v for day, v in rows}}} if rows else {}


class _AlwaysOut:
    """A baseline that misses every game: shows where the baseline is read."""
    season_out = False

    def missed(self, d):
        return np.ones(N, dtype=bool)


# =============================================================================
# A. the report's table, through assess (the verdicts) and the simulator (the games)
# =============================================================================

TODAY = date(2026, 11, 17)
TOMORROW = date(2026, 11, 18)
KNOWN = {"Zion Williamson": "NOP", "Coby White": "CHA", "Jalen Johnson": "ATL", "Davion Mitchell": "MIA",
         "Trey Murphy": "NOP", "Herb Jones": "NOP", "Dejounte Murray": "NOP"}
ROSTERS = {"Nick": ["Zion Williamson", "Coby White", "Jalen Johnson", "Davion Mitchell", "Trey Murphy",
                    "Herb Jones", "Dejounte Murray"]}
TEAM_DATES = {"NOP": [TODAY, TOMORROW], "CHA": [TODAY], "ATL": [TODAY], "MIA": [TOMORROW]}


def _e(player, status, day=TODAY, team="New Orleans Pelicans"):
    last, first = player.split(" ", 1)[1], player.split(" ", 1)[0]
    return {"game_date": day.isoformat(), "game_time": "08:00 (ET)", "matchup": "NOP@MIA", "team": team,
            "name": f"{last}, {first}", "player": player, "status": status, "reason": ""}


def _assess(entries, not_submitted=(), tags=None, out_on=None, filed="2026-11-17T13:00-05:00"):
    rep = {"filed_at": filed, "entries": list(entries), "not_submitted": list(not_submitted)}
    return nr.assess(rep, tags or {}, ROSTERS, lambda n: False, TODAY, KNOWN,
                     now=datetime(2026, 11, 17, 15, 30, tzinfo=LA), cfg=CFG, team_dates=TEAM_DATES,
                     override_out_on_date=out_on)


def test_the_table_row_by_row_through_assess():
    a = _assess([_e("Zion Williamson", "Available"), _e("Trey Murphy", "Probable"),
                 _e("Herb Jones", "Questionable"), _e("Dejounte Murray", "Doubtful"),
                 _e("Jalen Johnson", "Out", team="Atlanta Hawks")],
                not_submitted=[{"game_date": TOMORROW.isoformat(), "matchup": "NOP@MIA",
                                "team": "Miami Heat"}])
    t = TODAY.isoformat()
    assert a["report"]["Zion Williamson"][t] == "plays"          # Available
    assert a["report"]["Trey Murphy"][t] == "plays"              # Probable
    assert a["report"]["Coby White"] == {t: "plays"}             # not listed, his team submitted
    assert a["report"]["Herb Jones"][t] == "Q"
    assert a["report"]["Dejounte Murray"][t] == "D"
    assert a["report"]["Jalen Johnson"] == {t: "O"}
    # tomorrow is covered (MIA is listed as not submitted): NOP submitted, so a NOP player
    # not listed plays; MIA did not submit, so Davion Mitchell gets nothing
    assert a["report"]["Zion Williamson"][TOMORROW.isoformat()] == "plays"
    assert "Davion Mitchell" not in a["report"]


def test_a_day_the_report_does_not_cover_and_a_past_day_decide_nothing():
    a = _assess([_e("Zion Williamson", "Out", day=date(2026, 11, 16))])
    assert a["report"] == {}                    # 11-16 is before today; 11-17 is not in this report
    a = _assess([_e("Zion Williamson", "Out")], filed="2026-11-15T13:00-05:00")
    assert a["report"] == {} and a["stale"]     # a stale report: Yahoo's tags stand


def test_an_unmatched_name_that_may_be_him_decides_nothing_for_him():
    a = _assess([_e("Zion Willamson", "Out")])
    assert "Zion Williamson" not in a["report"] and a["loud"]
    assert a["report"]["Trey Murphy"] == {TODAY.isoformat(): "plays"}      # 11-18 is not in this report


def test_the_decisions_that_change_a_yahoo_chain_are_named_in_the_summary():
    a = _assess([_e("Dejounte Murray", "Out")], tags={"Zion Williamson": "O", "Coby White": "Q"})
    assert {(x["player"], x["verdict"], x["yahoo"]) for x in a["decisions"]} == {
        ("Zion Williamson", "plays", "O"), ("Coby White", "plays", "Q")}
    s = nr.summary({"outcome": "ok", "filed_at": "2026-11-17T13:00-05:00"}, a)
    assert "the report decides: " in s and "Zion Williamson available Tue 11-17 (Yahoo: O)" in s


@pytest.mark.parametrize("verdict,miss1", [("plays", 0.0), ("Q", 1 - Q[0]), ("D", 1 - D[0]), ("O", 1.0)])
def test_the_table_row_by_row_through_the_simulator(verdict, miss1):
    blk = _blocks("O", _report(MON, (MWF[0], verdict)))
    av = _avail(blk)
    assert (1 - av[:, 0].mean()) == pytest.approx(miss1, abs=0.01)
    # the chain goes on from the decided game with O's own steps
    if verdict == "plays":
        assert av.all()                                       # healthy after (as when seen playing)
    elif verdict != "O":
        p_out_g2 = (1 - {"Q": Q, "D": D}[verdict][0]) * (1 - O[1])
        assert (1 - av[:, 1].mean()) == pytest.approx(p_out_g2, abs=0.01)


def test_a_team_that_did_not_submit_leaves_yahoos_chain_exactly():
    plain = _blocks("O")
    none = _blocks("O", {})                     # nothing decided for him
    assert (plain.k == none.k).all() and plain.games == none.games and plain.basis == none.basis


def test_a_report_covering_game_1_only_leaves_game_2_to_the_chain():
    blk = _blocks("D", _report(MON, (MWF[0], "Q")))
    av = _avail(blk)
    assert (1 - av[:, 0].mean()) == pytest.approx(1 - Q[0], abs=0.01)
    assert (1 - av[:, 1].mean()) == pytest.approx((1 - Q[0]) * (1 - D[1]), abs=0.01)
    # the tag's own draw ("absence", player, anchor): Q's g1 step is above D's, so every
    # simulation that misses g1 under the report's Q also misses it under D alone
    plain = _avail(_blocks("D"))
    assert ((~av[:, 0]) <= (~plain[:, 0])).all()
    assert blk.basis.endswith("NBA report: questionable " + MWF[0].isoformat())


def test_an_out_on_the_chains_next_game_is_drawn_as_step_3b_drew_it():
    old = _blocks("Q", outs={"A": MWF[0].isoformat()})
    new = _blocks("Q", _report(MON, (MWF[0], "O")))
    assert (_avail(old) == _avail(new)).all()
    assert new.forced == frozenset({MWF[0]})


def test_an_untagged_player_the_report_has_questionable_is_that_games_step_then_the_rate():
    blk = _blocks(None, _report(MON, (MWF[1], "Q")))
    av = _avail(blk, _AlwaysOut())
    assert not av[:, 0].any() and not av[:, 2].any()          # the baseline decides the others
    assert av[:, 1].mean() == pytest.approx(Q[0], abs=0.01)   # the report decides MWF[1]


def test_a_played_verdict_beats_the_baseline_on_that_game():
    blk = _blocks(None, _report(MON, (MWF[0], "plays")))
    av = _avail(blk, _AlwaysOut())
    assert av[:, 0].all() and not av[:, 1].any()


def test_a_q_then_q_report_for_an_untagged_player_is_one_chain():
    blk = _blocks(None, _report(MON, (MWF[0], "Q"), (MWF[1], "Q")))
    av = _avail(blk, _AlwaysOut())
    assert (1 - av[:, 1].mean()) == pytest.approx((1 - Q[0]) * (1 - Q[1]), abs=0.01)
    assert (av[:, 0] <= av[:, 1]).all()                       # played g1 -> plays g2 (absorbing)


# =============================================================================
# precedence
# =============================================================================

def test_an_out_entry_beats_the_report_and_asks():
    a = _assess([_e("Zion Williamson", "Available")],
                out_on=lambda n, d: n == "Zion Williamson" and d == TODAY)
    assert TODAY.isoformat() not in a["report"].get("Zion Williamson", {})
    (c,) = a["conflicts"]
    assert c["text"] == ("INJURY_OVERRIDES says Zion Williamson is out on Tue 11-17, but the NBA report "
                         "lists him Available: update the entry?")
    # the issue, and the hub's line
    (t,) = fi.nba_titles({"conflicts": a["conflicts"]})
    assert t["title"] == "Injury entry vs NBA report: Zion Williamson Tue 11-17" and "entry wins" in t["body"]
    assert fi.title_day(t["title"], TODAY) == TODAY            # it closes after the game
    assert c["text"] in hs.nba_note(ROOT, {"outcome": "ok", "filed_at": "2026-11-17T13:00-05:00",
                                           "conflicts": a["conflicts"]})["flags"]
    # an entry and an Out agree: nothing to ask; not listed at all is a conflict too
    assert _assess([_e("Zion Williamson", "Out")], out_on=lambda n, d: n == "Zion Williamson")["conflicts"] == []
    # (a day is covered when the report lists it: here by Dejounte Murray's line)
    (c2,) = [x for x in _assess([_e("Dejounte Murray", "Out")],
                                out_on=lambda n, d: n == "Coby White")["conflicts"]]
    assert "lists him not at all (available)" in c2["text"]


def test_an_out_entry_beats_the_report_in_the_simulator_too():
    # the week plan never lists an out-entry day (simulator_betting._eligible): a verdict
    # there cannot reach a price, and assess records none
    p = _proj("A", "BOS", out_weeks=[2])
    assert not sb._eligible(p, 2, MWF[0], MON)


def test_the_reports_out_beats_a_plays_entry():
    blk = _blocks("O", {"nba_report": {"A": {MWF[0].isoformat(): "O"}}, "plays": {"A": MWF[0].isoformat()}})
    assert not _avail(blk)[:, 0].any()
    assert absence.plays_entry_state({"player_name": "A", "plays_from": "2026-11-17", "tag_at_entry": "O"},
                                     "O", {TODAY: "O"}, TODAY, 7)[0] == "expired"


def test_a_plays_entry_beats_yahoos_o():
    blk = _blocks("O", {"plays": {"A": MWF[0].isoformat()}})
    assert blk.games == [] and "Commissioner's call" in blk.basis
    av = _avail(blk)
    assert av.all()                                           # no tag misses: the rate only (none here)
    later = _avail(_blocks("O", {"plays": {"A": MWF[1].isoformat()}}))
    assert not later[:, 0].any()                              # before its date the tag still counts
    assert later[:, 1].all() and later[:, 2].all()


def test_ofs_plus_a_plays_entry_raises():
    with pytest.raises(absence.PlaysEntryConflict):
        _blocks("OFS", {"plays": {"A": MWF[0].isoformat()}})
    with pytest.raises(absence.PlaysEntryConflict):
        absence.plays_entry_state({"player_name": "A", "plays_from": "2026-11-17", "tag_at_entry": "OFS"},
                                  "OFS", {}, TODAY, 7)


# =============================================================================
# B. expiry, each of the three ways
# =============================================================================

E = {"player_name": "Kyrie Irving", "plays_from": "2026-11-30", "tag_at_entry": "O"}


def test_a_plays_entry_is_live_until_one_of_three_things():
    assert absence.plays_entry_state(E, "O", {}, date(2026, 11, 28), 7) == ("live", None)
    assert absence.plays_entry_state(E, "O", {}, date(2026, 12, 6), 7) == ("live", None)


def test_expiry_one_yahoo_changes_his_tag():
    assert absence.plays_entry_state(E, "Q", {}, date(2026, 11, 29), 7) == (
        "expired", "Yahoo's tag changed (O to Q)")
    assert absence.plays_entry_state(E, "HEALTHY", {}, date(2026, 11, 29), 7)[1] == \
        "Yahoo's tag changed (O to HEALTHY)"


def test_expiry_two_a_filed_report_lists_him_out():
    st, why = absence.plays_entry_state(E, "O", {date(2026, 11, 30): "O"}, date(2026, 11, 29), 7)
    assert st == "expired" and why == "the NBA report lists him Out for 2026-11-30"
    assert absence.plays_entry_state(E, "O", {date(2026, 11, 30): "Q"}, date(2026, 11, 29), 7)[0] == "live"
    # an Out before plays_from is what the entry expects: it stays live
    E2 = dict(E, plays_from="2026-12-02")
    assert absence.plays_entry_state(E2, "O", {date(2026, 11, 30): "O"}, date(2026, 11, 29), 7) == ("live", None)
    assert absence.plays_entry_state(E2, "O", {date(2026, 12, 2): "O"}, date(2026, 11, 29), 7)[0] == "expired"


def test_expiry_three_seven_days_after_its_date_from_config():
    assert absence.plays_expiry_days() == 7
    assert absence.plays_entry_state(E, "O", {}, date(2026, 12, 7))[0] == "expired"
    assert absence.plays_entry_state(E, "O", {}, date(2026, 12, 7))[1] == "7 days after 2026-11-30"
    with pytest.raises(KeyError):
        absence.plays_expiry_days({})
    assert absence.plays_entry_state(E, None, {}, date(2026, 11, 29), 7)[0] == "inert"


def _nightly_with_entry(tmp_path, monkeypatch, tag, report=None):
    from test_phone_entries import _project
    base = _project(tmp_path, entries=[])
    blob = json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text())
    blob["plays"] = [{"player_name": "Coby White", "nba_team": "AAA", "plays_from": "2026-11-14",
                      "tag_at_entry": "O", "set_at": "2026-11-11T14:14:00-08:00", "set_by": "issue #9"}]
    (base / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps(blob))
    import pandas as pd
    from modules import data_loader
    monkeypatch.setattr(data_loader, "load_all_data", lambda *a, **k: SimpleNamespace(
        get_current_rosters=lambda: {"Nick": ["Coby White"]},
        playerlist=pd.DataFrame({"player_name": ["Coby White"]})))
    run = nightly.Run(base, "nightly", now=datetime(2026, 11, 13, 0, 5, tzinfo=LA))
    run.ctx["tags"] = Tags({"Coby White": tag}, {})
    return base, run


def test_the_nightly_records_a_live_entry_with_the_tags_and_drops_an_expired_one(tmp_path, monkeypatch):
    base, run = _nightly_with_entry(tmp_path, monkeypatch, "O")
    plays = run._plays_entries(run.ctx["tags"], {})
    assert plays["live"] == {"Coby White": "2026-11-14"} and plays["expired"] == []
    base2, run2 = _nightly_with_entry(tmp_path / "b", monkeypatch, "Q")
    plays2 = run2._plays_entries(run2.ctx["tags"], {})
    assert plays2["live"] == {} and plays2["expired"][0]["why"] == "Yahoo's tag changed (O to Q)"
    run2.ctx["nba_report"] = {"plays": plays2}
    detail = run2.step_returns()
    assert "plays entry dropped: Coby White (from 11-14; Yahoo's tag changed (O to Q))" in detail
    assert json.loads((base2 / "config" / "INJURY_OVERRIDES.json").read_text())["plays"] == []
    row = oh.read(base2)[-1]
    assert row["action"] == "plays-remove" and row["by"] == "nightly (IA1 expiry)"
    assert run2.ctx["returns"]["plays_expired"][0]["player"] == "Coby White"


# =============================================================================
# B. the grammar, storage and history
# =============================================================================

@pytest.mark.parametrize("title,form", [("Injury: Kyrie Irving plays from 11/30", "plays"),
                                        ("Injury remove: Kyrie Irving plays", "remove-plays")])
def test_the_plays_forms_parse_and_round_trip(title, form):
    p = pe.parse_title(title, ["Nick"])
    assert p["form"] == form and pe.format_title(p) == title
    assert "Injury: <player> plays from MM/DD" in pe.forms_text()


def _project_with_tag(tmp_path, tag, entries=()):
    from test_phone_entries import _project
    base = _project(tmp_path, entries=list(entries))
    tag_records.append(base, Tags({"Coby White": tag}, {"Jayson Tatum": "HEALTHY"}), run_id="r1",
                       mode="nightly", week=4, now=datetime(2026, 11, 11, 0, 5, tzinfo=LA))
    return base


NOW = datetime(2026, 11, 11, 14, 14, tzinfo=LA)


def test_a_plays_entry_is_stored_with_its_tag_date_and_who_and_has_history(tmp_path):
    base = _project_with_tag(tmp_path, "O")
    ch = ov.plays_change(base, "Coby White", date(2026, 11, 14), now=NOW, by="issue #12", issue=12)
    ov.apply(base, ch)
    blob = json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text())
    assert blob["plays"] == [{"player_name": "Coby White", "nba_team": "AAA", "plays_from": "2026-11-14",
                              "tag_at_entry": "O", "set_at": "2026-11-11T14:14:00-08:00",
                              "set_by": "issue #12"}]
    assert blob["players"] == []                                  # the injury entries are untouched
    row = oh.read(base)[-1]
    assert row["action"] == "plays" and row["issue"] == 12 and row["after"]["plays_from"] == "2026-11-14"
    # the closing line's overrides-as-of pass over it (it is not a "players" entry)
    rebuilt, _ = oh.as_of(blob, oh.read(base), datetime(2026, 11, 10, tzinfo=LA))
    assert rebuilt["players"] == []
    assert pe.cause_of("plays", "Coby White", ch["after"]) == "commissioner's call: Coby White plays from 11-14"
    # remove works on it: by name when he has no injury entry, or by the plays form
    ch2 = ov.remove_change(base, "Coby White", now=NOW, by="issue #13", issue=13)
    assert ch2["action"] == "plays-remove"
    ov.apply(base, ch2)
    assert json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text())["plays"] == []


@pytest.mark.parametrize("tag,day,why", [
    ("HEALTHY", date(2026, 11, 14), "nothing for a plays entry to turn off"),
    ("OFS", date(2026, 11, 14), "out for season"),
    ("O", date(2026, 11, 10), "in the past"),
])
def test_a_plays_entry_refuses_rather_than_guesses(tmp_path, tag, day, why):
    base = _project_with_tag(tmp_path, tag)
    with pytest.raises(ov.ie.EntryRefused, match=why):
        ov.plays_change(base, "Coby White", day, now=NOW, by="desk")


def test_a_plays_entry_inside_an_injury_entrys_out_days_refuses(tmp_path):
    from test_phone_entries import _project
    base = _project(tmp_path)                                     # Coby White out, back 11-18
    tag_records.append(base, Tags({"Coby White": "O"}, {}), run_id="r1", mode="nightly", week=4,
                       now=datetime(2026, 11, 11, 0, 5, tzinfo=LA))
    with pytest.raises(ov.ie.EntryRefused, match="injury entry keeps him out"):
        ov.plays_change(base, "Coby White", date(2026, 11, 14), now=NOW, by="desk")
    ch = ov.plays_change(base, "Coby White", date(2026, 11, 18), now=NOW, by="desk")
    assert ch["after"]["plays_from"] == "2026-11-18"
    ov.apply(base, ch)
    with pytest.raises(ov.ie.EntryRefused, match="injury entry and a plays entry"):
        ov.remove_change(base, "Coby White", now=NOW, by="desk")
    ov.apply(base, ov.remove_plays_change(base, "Coby White", now=NOW, by="desk"))


def test_a_phone_plays_entry_applies_through_the_same_workflow(tmp_path, monkeypatch):
    import apply_entry as ae
    base = _project_with_tag(tmp_path, "O")
    out = ae.apply_one(base, "Injury: Coby White plays from 11/14", 21, NOW, NOW)
    assert out["verdict"] == "applied" and out["cause"] == "commissioner's call: Coby White plays from 11-14"
    assert "**Applied:** plays Coby White" in out["comment"]
    assert oh.applied_issue(base, 21)["action"] == "plays"


# =============================================================================
# one function; the hub; Kyrie's case; draw-for-draw
# =============================================================================

def test_the_engines_read_one_function():
    src = (ROOT / "modules" / "simulator_betting.py").read_text(encoding="utf-8")
    assert src.count("absence.plan_games(") == 1 and "absence.baseline_tagged(" in src
    for f in ("modules/season_sim.py", "scripts/refresh_lines.py", "modules/advice_v2.py",
              "modules/advice_live.py", "modules/closing_line.py"):
        assert "decided" in (ROOT / f).read_text(encoding="utf-8"), f


def test_the_line_the_pass_default_and_the_explicit_path_agree():
    data = _betting_data({"BOS": MWF})
    teams = {"Nick": TeamProjections("Nick", {"A": _proj("A", "BOS")})}
    week = {"week": 1, "start_date": MON.isoformat(), "end_date": (MON + timedelta(days=6)).isoformat()}
    dec = {"nba_report": {"A": {MWF[0].isoformat(): "Q"}}}
    tags = Tags({"A": "O"}, {}, decided=dec)
    a = sb.simulate_week_matrix(data, teams, week, tags, sb.KeyedDraws(3, 4000), MON, managers=["Nick"])
    b = sb.simulate_week_matrix(data, teams, week, {"A": "O"}, sb.KeyedDraws(3, 4000), MON,
                                managers=["Nick"], decided=dec)
    assert (a["Nick"]["score"] == b["Nick"]["score"]).all()
    c = sb.simulate_week_matrix(data, teams, week, {"A": "O"}, sb.KeyedDraws(3, 4000), MON, managers=["Nick"])
    assert (a["Nick"]["games"] != c["Nick"]["games"]).any()


def _hub(tag, decided, today=MON):
    info = {"A": {"nba_team": "BOS"}}
    weeks = {1: (MON, MON + timedelta(days=6))}
    return hs.Availability({"Nick": ["A"]}, {}, {"A": tag} if tag else {}, {"players": []}, 1, info,
                           {"BOS": MWF}, weeks, today, decided=decided)


@pytest.mark.parametrize("verdict,grid", [("plays", "plays"), ("Q", "maybe"), ("D", "out"), ("O", "nba")])
def test_the_hub_grid_reads_the_same_verdicts(verdict, grid):
    av = _hub("D", _report(MON, (MWF[0], verdict)))
    assert av.grid_status("A", MWF[0]) == grid
    assert av.plays("A", MWF[0]) == (verdict in ("plays", "Q"))


def test_the_hub_o_tag_ends_at_a_reported_play_and_at_a_plays_entry():
    av = _hub("O", _report(MON, (MWF[0], "plays")))
    assert [av.grid_status("A", d) for d in MWF] == ["plays", "plays", "plays"]
    av = _hub("O", {"plays": {"A": MWF[1].isoformat()}})
    assert [av.grid_status("A", d) for d in MWF] == ["out", "plays", "plays"]
    plain = _hub("O", {})
    assert [plain.grid_status("A", d) for d in MWF] == ["out", "out", "out"]


def test_the_hub_shows_the_commissioners_call_and_the_reports_verdict():
    av = _hub("O", {"nba_report": {"A": {MWF[0].isoformat(): "plays"}}, "plays": {"A": MWF[0].isoformat()}})
    assert [c["text"] for c in av.decided_chips("A")] == ["Commissioner's call: plays from Mon 10-26",
                                                         "NBA report: available for Mon 10-26"]
    assert [c["text"] for c in _hub(None, _report(MON, (MWF[0], "plays"))).decided_chips("A")] == []
    assert [c["text"] for c in _hub(None, _report(MON, (MWF[0], "Q"))).decided_chips("A")] == \
        ["NBA report: Questionable for Mon 10-26"]


# Kyrie Irving (Garrett's), 11-28: Yahoo O after one missed game; Dallas next plays Mon 11-30
KYRIE_GAMES = [date(2026, 11, 30), date(2026, 12, 2), date(2026, 12, 6)]


def _kyrie(decided=None):
    sat = date(2026, 11, 28)
    data = _betting_data({"BOS": KYRIE_GAMES})
    teams = {"Garrett": TeamProjections("Garrett", {"Kyrie Irving": _proj("Kyrie Irving", "BOS")})}
    blk = sb.tag_blocks(data, teams, {"Kyrie Irving": "O"}, sb.KeyedDraws(11, N), sat, decided=decided,
                        as_of=sat).get("Kyrie Irving")
    entry = (None,) * 4 + (None, None, None, True)
    return np.stack([sb.entry_available(N, entry, d, None, blk, None) for d in KYRIE_GAMES], axis=1)


def test_kyrie_with_no_report_misses_11_30_for_certain():
    av = _kyrie()
    assert not av[:, 0].any() and av[:, 1].mean() == pytest.approx(O[1], abs=0.01)


def test_kyrie_with_a_report_not_listing_him_plays_11_30_and_is_healthy_after():
    a = nr.assess({"filed_at": "2026-11-29T17:00-05:00", "not_submitted": [],
                   "entries": [_e("Klay Thompson", "Out", day=date(2026, 11, 30), team="Dallas Mavericks")]},
                  {"Kyrie Irving": "O"}, {"Garrett": ["Kyrie Irving"]}, lambda n: False, date(2026, 11, 29),
                  {"Kyrie Irving": "DAL", "Klay Thompson": "DAL"},
                  now=datetime(2026, 11, 29, 15, 0, tzinfo=LA), cfg=CFG,
                  team_dates={"DAL": KYRIE_GAMES}, override_out_on_date=lambda n, d: False)
    assert a["report"] == {"Kyrie Irving": {"2026-11-30": "plays"}}
    av = _kyrie({"nba_report": a["report"]})
    assert av.all()


def test_kyrie_with_plays_from_11_30_plays():
    assert _kyrie({"plays": {"Kyrie Irving": "2026-11-30"}}).all()


def test_draw_for_draw_nothing_decided_prices_exactly_as_before():
    for tag in absence.CHAIN_PLAY:
        for obs in ((), (False,), (True,), (False, False)):
            assert absence.missed_distribution_steps(absence.CHAIN_PLAY[tag], obs) == \
                absence.missed_distribution(tag, obs)
    for tag in ("O", "Q", "D", None):
        a, b = _blocks(tag), _blocks(tag, {})
        if a is None:
            assert b is None
            continue
        assert (a.k == b.k).all() and a.start == b.start and a.plays == frozenset() and a.extra == ()
    data = _betting_data({"BOS": MWF})
    teams = {"Nick": TeamProjections("Nick", {"A": _proj("A", "BOS")})}
    week = {"week": 1, "start_date": MON.isoformat(), "end_date": (MON + timedelta(days=6)).isoformat()}
    x = sb.simulate_week_matrix(data, teams, week, {"A": "Q"}, sb.KeyedDraws(5, 3000), MON, managers=["Nick"])
    y = sb.simulate_week_matrix(data, teams, week, Tags({"A": "Q"}, {}), sb.KeyedDraws(5, 3000), MON,
                                managers=["Nick"], decided={})
    assert (x["Nick"]["score"] == y["Nick"]["score"]).all()


def test_the_decisions_ride_on_the_tags_the_record_and_the_cache_key():
    t = Tags({"A": "O"}, {}, decided={"nba_report": {"A": {"2026-11-30": "plays"}}, "plays": {}})
    assert Tags.from_json(t.to_json()).decided == {"nba_report": {"A": {"2026-11-30": "plays"}}}
    assert "decided" not in Tags({"A": "O"}, {}).to_json()          # older records read the same
    with pytest.raises(absence.UnmodelledTag):
        Tags({}, {}, decided={"nba_report": {"A": {"2026-11-30": "maybe"}}})
    kw = dict(state_hash="s", tags="t", projections="p", overrides=[], schedule="x", assumptions=[],
              seed=1, num_simulations=10, engine={"commit": "c", "dirty": False}, il={})
    assert ws.line_cache_key(**kw) == ws.line_cache_key(**kw, decided={})
    assert "decided" in ws.line_cache_key(**kw, decided=t.decided)["parts"]


def test_the_closing_line_keeps_a_rostered_players_decisions_only():
    from modules import closing_line as cl
    t = Tags({"A": "O", "B": "Q"}, {}, decided={"nba_report": {"A": {"2026-11-30": "plays"},
                                                               "B": {"2026-11-30": "Q"}},
                                                "plays": {"B": "2026-11-30"}})
    out, left, _joined = cl.align_to_close(t, ["A"])
    assert left == ["B"] and out.decided == {"nba_report": {"A": {"2026-11-30": "plays"}}}
