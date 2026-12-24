"""
FX1 (12-23): the runs and the state. claude/BUG_HUNT_A_2026-12-23.md (A1 and A4 to A15),
_D (D7, D17, D20) and _E (E9, the Moves feed). The league here is made up.
"""

from __future__ import annotations

import json
import re
import sys
import types
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import monday_poll as mp                               # noqa: E402
from modules import transaction_log as tlog            # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
MANAGERS = {"k.t.1": "Marcus", "k.t.2": "Tyler", "k.t.3": "Dana", "k.t.4": "Jordan"}
WEEKS = {"weeks": [{"week": 1, "start_date": "2026-10-20", "end_date": "2026-10-25", "matchups": []},
                   {"week": 9, "start_date": "2026-12-21", "end_date": "2026-12-27", "matchups": []},
                   {"week": 10, "start_date": "2026-12-28", "end_date": "2027-01-03", "matchups": []}]}


def _ts(*a) -> str:
    return str(int(datetime(*a, tzinfo=LA).timestamp()))


def _side(name, pid, action, src, dst):
    td = {"type": action}
    for w, t in (("source", src), ("destination", dst)):
        td.update({f"{w}_type": "team", f"{w}_team_key": f"k.t.{t}", f"{w}_team_name": f"T{t}"} if t else
                  {f"{w}_type": "freeagents"})
    return {"player": [[{"player_key": f"p.{pid}"}, {"name": {"full": name}}], {"transaction_data": [td]}]}


def _trade(i, status="successful", players=True, picks=()):
    t = {"transaction_key": f"k.tr.{i}", "transaction_id": str(i), "type": "trade", "status": status,
         "timestamp": _ts(2026, 12, 21, 6, 0),
         "players": {"0": _side("Al One", 1, "trade", 1, 2), "1": _side("Bo Two", 2, "trade", 2, 1), "count": 2}
         if players else []}
    if picks:
        t["picks"] = [{"pick": {"round": str(r), "source_team_key": f"k.t.{a}", "destination_team_key": f"k.t.{b}",
                                "original_team_key": f"k.t.{o}"}} for r, a, b, o in picks]
    return t


ADD = {"transaction_key": "k.tr.9", "transaction_id": "9", "type": "add", "status": "successful",
       "timestamp": _ts(2026, 12, 21, 7, 0), "players": {"0": _side("Cy Three", 3, "add", None, 3), "count": 1}}
SWAP = ((1, 1, 2, 1), (2, 2, 1, 2))                    # Marcus's 1st to Tyler, Tyler's 2nd to Marcus


def _sync(base, raw):
    return tlog.sync(base, raw, manager_of=lambda n, k: MANAGERS[k], week_of=lambda d: tlog.week_containing(WEEKS, d),
                     run_id="t", now=datetime(2026, 12, 21, 8, tzinfo=LA))


def _state(base, trades=()):
    (base / "config").mkdir(exist_ok=True)
    (base / "config" / "SCHEDULE.json").write_text(json.dumps(WEEKS), encoding="utf-8")
    (base / "config" / "TRADES.json").write_text(json.dumps({"trades": list(trades)}), encoding="utf-8")


# =============================================================================
# A1: a record that isn't a completed move is skipped and named
# =============================================================================

def test_a1_a_disallowed_trade_is_named_not_logged_and_stops_nothing(tmp_path):
    out = _sync(tmp_path, [_trade(2, "vetoed"), ADD])
    assert (out["appended"], out["new_keys"]) == (1, ["k.tr.9"])
    [s] = out["skipped"]
    assert (s["key"], s["status"], s["flag"]) == ("k.tr.2", "vetoed", False) and "not a move" in s["text"]
    assert [t["key"] for t in tlog.transactions(tmp_path)] == ["k.tr.9"]
    assert _sync(tmp_path, [_trade(2, "vetoed"), ADD])["appended"] == 0           # every later run too


def test_a1_a_status_or_type_nobody_has_seen_is_skipped_and_flagged(tmp_path):
    out = _sync(tmp_path, [_trade(2, "in_review"), dict(ADD, type="commish"), ADD])
    assert out["appended"] == 1 and [s["flag"] for s in out["skipped"]] == [True, True]
    assert "in_review" in out["skipped"][0]["text"]


def test_a1_a_logged_trade_yahoo_takes_back_still_raises(tmp_path):
    _sync(tmp_path, [_trade(1)])
    with pytest.raises(tlog.TransactionChanged, match="now says trade vetoed"):
        _sync(tmp_path, [_trade(1, "vetoed")])


def _st(monkeypatch):
    for n in ("yahoo_oauth", "yahoo_fantasy_api"):
        if n not in sys.modules:
            m = types.ModuleType(n)
            m.OAuth2 = m.League = m.Game = object
            monkeypatch.setitem(sys.modules, n, m)
    import sync_transactions as st
    monkeypatch.setattr(st, "manager_for_team", lambda n, k=None: MANAGERS[k])
    return st


def test_a1_a_disallowed_trade_moves_nobody_on_the_rosters(monkeypatch):
    st = _st(monkeypatch)
    got = st.get_recent_transactions(None, raw=[_trade(2, "vetoed"), _trade(3, players=False, picks=SWAP), ADD])
    assert [(t["type"], t["player_name"]) for t in got] == [("add", "Cy Three")]


def test_a1_the_check_never_takes_a_disallowed_trade_for_news():
    raw = [_trade(2, "vetoed"), ADD]
    assert [r["transaction_key"] for r in mp.new_transactions(raw, set())] == ["k.tr.9"]
    assert (mp.MOVE_STATUSES, mp.MOVE_TYPES) == (tlog.STATUSES, tlog.TYPES)


def test_a1_a_move_two_refreshes_failed_to_land_is_held():
    item = {"k": "move", "who": "k.tr.2", "to": "", "text": "1 new transaction(s)"}
    live = {"rosters": {"Tyler": ["A"]}, "il": {}, "tags": {}, "fa": {}, "listed": []}
    row = {"mode": "poll", "started_at": "2026-12-28T07:00:00-08:00", "found": [item], "outcome": "refused",
           "live": live}
    assert mp.held([row], [item], "2026-12-28") == []
    assert mp.held([row, row], [item], "2026-12-28") == [item]
    assert mp.held([row, row], [dict(item, who="k.tr.2,k.tr.5")], "2026-12-28") == []       # another move: tried


# =============================================================================
# A5: a trade of picks alone; E9: a trade's picks in Moves
# =============================================================================

def test_a5_a_pick_for_pick_trade_is_logged_with_no_player_and_shown(tmp_path):
    _state(tmp_path)
    assert _sync(tmp_path, [_trade(3, players=False, picks=SWAP)])["appended"] == 1
    [t] = tlog.transactions(tmp_path)
    assert t["players"] == [] and t["gets_picks"] == {"Tyler": ["2027 1st (Marcus)"], "Marcus": ["2027 2nd (Tyler)"]}
    it = tlog.feed_item(t, WEEKS)
    assert [p["text"] for p in it["parts"]] == ["Tyler gets 2027 1st (Marcus)", "Marcus gets 2027 2nd (Tyler)"]
    from modules import nightly
    assert nightly.moves_cause([t]) == "Monday move: trade: Marcus gets 2027 2nd (Tyler); Tyler gets 2027 1st (Marcus)"


def test_a5_every_reader_of_the_log_takes_a_trade_with_no_player(tmp_path):
    from modules import hub_moves, transaction_rulings as tr
    from modules.hub_v2 import market, pcols, roster
    _state(tmp_path)
    _sync(tmp_path, [_trade(3, players=False, picks=SWAP), ADD])
    ts = tlog.transactions(tmp_path)
    mv = hub_moves.by_week(ts, [], WEEKS, None, {9: {"Dana": ["Cy Three"]}}, week=9,
                           managers=list(MANAGERS.values()), budget=3, mode="shadow")
    items = market.moves(mv, list(MANAGERS.values()), date(2026, 10, 20))["items"]
    assert [i["ms"] for i in items if i["mkind"] == "trade"] == [["Marcus", "Tyler"]]
    assert tr.log_drops(ts) == [] and tr.without_voided_drops(ts, [])[0]["key"]
    assert list(pcols.moves_of(pcols.transactions(tmp_path), date(2026, 10, 20))) == ["Cy Three"]
    assert list(roster.acquisitions(tmp_path)) == [("Dana", "Cy Three")]


def test_a5_a_trade_with_nothing_readable_in_it_is_flagged_not_logged(tmp_path):
    bad = _trade(3, players=False, picks=SWAP)
    del bad["picks"][0]["pick"]["round"]
    out = _sync(tmp_path, [bad])
    assert out["appended"] == 0 and out["skipped"][0]["flag"] is True


def test_e9_moves_shows_the_picks_trades_json_holds(tmp_path):
    row = {"date": "2026-12-21", "side_a": {"manager": "Marcus", "sent_players": ["Al One"], "sent_picks": ["2027 3rd (Marcus)"]},
           "side_b": {"manager": "Tyler", "sent_players": ["Bo Two"], "sent_picks": ["2028 3rd (Tyler)"]}}
    other = {"date": "2026-12-21", "side_a": {"manager": "Dana"}, "side_b": {"manager": "Tyler", "sent_picks": ["2027 9th (Tyler)"]}}
    _state(tmp_path, [other, row])
    _sync(tmp_path, [_trade(1), ADD])
    it = tlog.feed_item(tlog.transactions(tmp_path)[0], WEEKS)
    assert it["note"] == "Picks: Tyler gets 2027 3rd (Marcus); Marcus gets 2028 3rd (Tyler)"
    assert [p["text"] for p in it["parts"]] == ["Tyler gets Al One", "Marcus gets Bo Two"]
    # that pair twice in one day: the players say which row
    twin = dict(row, side_a=dict(row["side_a"], sent_players=["Someone Else"], sent_picks=["2027 7th (Marcus)"]))
    _state(tmp_path, [twin, row])
    assert "3rd (Marcus)" in tlog.feed_item(tlog.transactions(tmp_path)[0], WEEKS)["note"]


def test_e9_no_trades_file_is_no_stop_and_yahoos_own_picks_stand(tmp_path):
    _sync(tmp_path, [_trade(1, picks=SWAP)])
    it = tlog.feed_item(tlog.transactions(tmp_path)[0], WEEKS)
    assert it["note"] == "Picks: Tyler gets 1st (Marcus); Marcus gets 2nd (Tyler)"


# =============================================================================
# A4: a claim from before midnight, applied after it; A9: a claim edited after the open window
# =============================================================================

@pytest.fixture
def ledger(monkeypatch):
    """test_move_ledger's made-up league, week 3; from_base refuses last week's IL file as roster_plan does."""
    from modules import claim_time as ct, move_ledger as ml
    from modules.roster_plan import ILSlotsError
    from test_move_ledger import make_world
    asked = []

    def from_base(cls, base=".", now=None, data=None):
        asked.append(now)
        w = make_world(now=now, il_week=3)
        if w.week_of(now.date()) > 3:
            raise ILSlotsError("data/IL_SLOTS.json is from fantasy week 3 and today is in week 4")
        return w
    monkeypatch.setattr(ml.World, "from_base", classmethod(from_base))
    monkeypatch.setattr(ct, "window_open_at", lambda base, at: at.date() == date(2026, 11, 2) and 0 < at.hour < 19)
    return asked


def _week3(d, h, m=0):
    return datetime(2026, 11, d, h, m, tzinfo=LA)


def test_a4_a_claim_posted_before_midnight_is_applied_after_it(tmp_path, ledger):
    import apply_entry as ae
    from modules import move_ledger as ml
    res = ae.apply_guarded(tmp_path, "Benton move: +Bane -Alexander-Walker", 51, _week3(8, 23, 58), _week3(9, 0, 1))
    assert res["verdict"] == "applied", res["comment"]
    row = ml.read_rows(tmp_path)[-1]
    assert (row["claim_week"], row["window"], row["claimed_at"]) == (3, "2026-11-09", "2026-11-08T23:58:00-08:00")
    assert row["entered_at"].startswith("2026-11-09T00:01") and "1 of 3 used in week 3" in res["comment"]


def test_a4_an_entry_made_after_midnight_still_needs_the_new_weeks_file(tmp_path, ledger):
    import apply_entry as ae
    res = ae.apply_guarded(tmp_path, "Benton move: +Bane -Alexander-Walker", 52, _week3(9, 0, 2), _week3(9, 0, 3))
    assert res["verdict"] == "error" and "ILSlotsError" in res["comment"]


def test_a4_the_window_is_still_judged_now(tmp_path, ledger):
    import apply_entry as ae
    res = ae.apply_guarded(tmp_path, "Benton move: +Bane -Alexander-Walker", 53, _week3(8, 23, 58), _week3(9, 21))
    assert res["verdict"] == "refused" and "has closed" in res["comment"]


@pytest.mark.parametrize("created, edited, want", [
    (_week3(2, 18), _week3(2, 20, 30), "2026-11-02T20:30:00-08:00"),       # refused for the open window: from the edit
    (_week3(2, 20), _week3(3, 9), "2026-11-02T20:00:00-08:00"),            # a typo fixed later: its first time
    (_week3(2, 20), None, "2026-11-02T20:00:00-08:00")])
def test_a9_what_an_edited_claim_counts_from(tmp_path, ledger, created, edited, want):
    import apply_entry as ae
    from modules import move_ledger as ml
    res = ae.apply_guarded(tmp_path, "Benton move: +Bane -Alexander-Walker", 54, created, _week3(4, 9), edited)
    assert res["verdict"] == "applied", res["comment"]
    assert ml.read_rows(tmp_path)[-1]["claimed_at"] == want


def test_a9_a_move_with_no_add_keeps_its_time_and_the_event_carries_the_edit(tmp_path, ledger):
    import apply_entry as ae
    from modules import claim_time as ct
    assert ct.counts_from(tmp_path, "Benton move: -Alexander-Walker", _week3(2, 18), _week3(2, 21)) == _week3(2, 18)
    ev = {"issue": {"number": 7, "title": "x", "user": {"login": "nickrolen"}, "created_at": "2026-11-03T02:00:00Z",
                    "updated_at": "2026-11-03T04:30:00Z", "labels": [], "state": "open"}}
    assert ae.queue(ev, [])[0][0]["edited_at"] == "2026-11-03T04:30:00Z"


def test_a9_the_open_window_is_the_ledgers_own(monkeypatch, tmp_path):
    """window_open_at against rule 4's clock on the season's real tips: 12:01 AM to the last tip - 5 minutes."""
    from modules import claim_time as ct, price_lock
    from modules.data_loader import load_nba_schedule
    from modules.nba_schedule import schedule_path
    mon = date(2026, 12, 21)
    close = price_lock.window_close(mon, load_nba_schedule(schedule_path(ROOT)))
    t = lambda *a: datetime(2026, 12, *a, tzinfo=LA)                      # noqa: E731
    assert [ct.window_open_at(ROOT, x) for x in (t(21, 0, 0), t(21, 0, 1), t(21, 12), close, t(22, 12))] == \
        [False, True, True, False, False]


# =============================================================================
# A6: the season's last night; A12: two files that merge; A13: a run across midnight
# =============================================================================

def test_a6_the_sync_runs_the_morning_after_the_season(tmp_path, monkeypatch):
    from modules import roster_plan as rp
    st = _st(monkeypatch)
    _state(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "config" / "ROSTERS.json").write_text(json.dumps({"rosters": {m: [] for m in MANAGERS.values()}
                                                                  | {"Dana": ["Cy Three"]}}), encoding="utf-8")
    live = {m: {"players": ["Cy Three"] if m == "Dana" else [], "il": []} for m in MANAGERS.values()}
    adds = tmp_path / "data" / "waivers_week10.txt"
    adds.write_text("the last week's adds, final\n", encoding="utf-8")
    out = st.nightly_sync(tmp_path, raw=[ADD], live=live, now=datetime(2027, 1, 4, 0, 1, tzinfo=LA), echo=lambda *a: None)
    assert out["week"] == 10 and adds.read_text(encoding="utf-8") == "the last week's adds, final\n"
    data = types.SimpleNamespace(schedule=WEEKS)
    assert rp.load_il_slots(tmp_path, data, today=date(2027, 1, 4))["fantasy_week"] == 10
    with pytest.raises(rp.ILSlotsError, match="no fantasy week"):
        rp.roster_week_on(WEEKS, date(2026, 10, 1))                      # before the season: still refused


def test_a12_the_projection_log_and_the_injury_ledger_merge_by_their_own_time():
    from modules import state_merge as sm
    line = lambda k, t, p: (json.dumps({k: t, "player": p}) + "\n").encode()          # noqa: E731
    base = line("at", "2026-12-22T00:01:00-08:00", "A")
    b, c = line("at", "2026-12-23T00:01:00-08:00", "B"), line("at", "2026-12-23T09:00:00-08:00", "C")
    for rel in ("data/projection_log.jsonl", "output/injury_ledger.jsonl"):
        assert sm.merge("append_jsonl", base, base + c, base + b, rel)[0] == base + b + c
    with pytest.raises(sm.MergeRefused, match="no readable as_of or at"):
        sm.merge("append_jsonl", base, base + b'{"player": "D"}\n', base + b, "x")


def test_a12_every_file_the_manifest_calls_mergeable_writes_a_time_it_merges_by():
    from modules import state_manifest, state_merge as sm
    man = state_manifest.load(ROOT)
    for rel in [f["path"] for f in json.loads((ROOT / "config" / "STATE_MANIFEST.json").read_text(encoding="utf-8"))["files"]
                if f.get("merge") == "append_jsonl"]:
        assert man.merge_rule(rel) == "append_jsonl"
        p = ROOT / rel
        if p.is_file():                                                  # league state: on Nick's machine only
            sm._as_of(p.read_bytes().splitlines()[-1], rel)


def test_a13_a_run_that_crosses_midnight_is_the_night_it_started(tmp_path):
    from modules import nightly
    import run_guard as rg
    row = {"run_id": "r", "started_at": "2026-12-26T23:50:00-08:00", "finished_at": "2026-12-27T00:03:00-08:00"}
    assert nightly.record_night(tmp_path, row, ok=True)["league_day"] == "2026-12-26"
    v = rg.nightly_verdict(datetime(2026, 12, 27, 0, 1, tzinfo=LA).astimezone(timezone.utc), LA, rg.read_marker(tmp_path))
    assert v["go"] and v["kind"] == "first"


# =============================================================================
# A7, A8: published is part of a night being done
# =============================================================================

NIGHT = date(2026, 12, 22)


def _at(h, m=0):
    return datetime(2026, 12, 22, h, m, tzinfo=LA)


def _verdict(base, h, m=0):
    import run_guard as rg
    return rg.nightly_verdict(_at(h, m).astimezone(timezone.utc), LA, rg.read_marker(base))


def _engine(tmp_path, rows):
    base = tmp_path / "engine"
    (base / "config").mkdir(parents=True)
    (base / "output").mkdir()
    (base / "config" / "league_config.json").write_text(json.dumps(
        {"league_structure": {"time_zone": "America/Los_Angeles"}}), encoding="utf-8")
    (base / "output" / "nightly_runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return base


def test_a7_a_good_night_whose_hub_never_went_out_is_run_again(tmp_path):
    from modules import nightly
    import night_state as ns
    import run_guard as rg
    good = {"run_id": "n1", "mode": "nightly", "outcome": "ok", "started_at": _at(0, 1).isoformat(),
            "finished_at": _at(0, 12).isoformat()}
    base = _engine(tmp_path, [{"run_id": "old", "mode": "poll", "outcome": "ok"}, good])
    nightly.record_night(base, good, ok=True)
    v = _verdict(base, 0, 35)
    assert v["go"] and v["kind"] == "retry" and "its hub was never published" in v["headline"]
    assert rg.night_not_ok(_verdict(base, 13))                                    # past the night's window: red, not green
    state = tmp_path / "state"
    (state / "output").mkdir(parents=True)
    m = ns.record_published(base, state, 1, now=_at(0, 14).astimezone(timezone.utc))
    assert m["published"] == {"run_id": "n1", "mode": "nightly", "at": "2026-12-22T00:14:00-08:00"}
    assert (state / rg.MARKER_REL).read_bytes() == (base / rg.MARKER_REL).read_bytes()
    v = _verdict(base, 0, 35)
    assert (v["go"], v["kind"], v["night_ok"]) == (False, "ran", True)
    # a second attempt that refuses keeps both facts
    nightly.record_night(base, dict(good, run_id="n2", error="X: y"), ok=False)
    assert rg.night_done(rg.read_marker(base), NIGHT)


def test_a7_any_later_hub_holds_the_night_and_an_old_marker_reads_as_before(tmp_path):
    import run_guard as rg
    m = {"league_day": NIGHT, "attempts": 1, "ok": True, "ok_at": _at(0, 12).isoformat()}
    assert not rg.night_done(m, NIGHT)
    assert not rg.night_done(dict(m, published={"at": _at(0, 5).isoformat()}), NIGHT)       # last night's
    assert rg.night_done(dict(m, published={"at": _at(9).isoformat(), "mode": "poll"}), NIGHT)
    assert rg.night_done({"league_day": NIGHT, "attempts": 1, "ok": True}, NIGHT)           # before 12-23
    assert rg.nightly_verdict(_at(1, 40).astimezone(timezone.utc), LA, dict(m, attempts=4))["kind"] == "used_up"


def test_a7_the_check_compares_with_the_hub_that_went_out_and_starts_one_that_did_not(tmp_path):
    live = lambda x: {"rosters": {"Tyler": [x]}, "il": {}, "tags": {}, "fa": {}, "listed": [], "report": None}    # noqa: E731
    rows = [{"run_id": "r1", "outcome": "ok", "live": live("A"), "finished_at": _at(8).isoformat()},
            {"run_id": "r2", "outcome": "ok", "live": live("B"), "finished_at": _at(9).isoformat()}]
    assert mp.baseline(rows) == live("B") and mp.unpublished(rows, None, _at(10)) == []     # none recorded: as before
    assert mp.baseline(rows, "r1") == live("A") and mp.baseline(rows, "r2") == live("B")
    assert mp.unpublished(rows, "r2", _at(10)) == [] == mp.unpublished(rows, "r1", _at(9, 5))    # still publishing
    [x] = mp.unpublished(rows, "r1", _at(10))
    assert (x["k"], x["who"]) == ("hub", "r2") and not mp.landed(live("B"), x)
    tried = [dict(rows[1], mode="poll", started_at=_at(10 + i).isoformat(), found=[x]) for i in range(2)]
    assert mp.held(rows + tried, [x], NIGHT.isoformat()) == [x]                             # and not for ever
    (tmp_path / "output").mkdir()
    assert mp.published_run(tmp_path) is None
    (tmp_path / mp.MARKER_REL).write_text('{"published": {"run_id": "r1"}}', encoding="utf-8")
    assert mp.published_run(tmp_path) == "r1"


def test_a7_the_refresh_it_starts_has_its_cause(tmp_path, monkeypatch):
    from modules import nightly
    (tmp_path / "output").mkdir()
    rows = [{"run_id": "r2", "outcome": "ok", "live": {"rosters": {}}, "finished_at": _at(9).isoformat()}]
    (tmp_path / "output" / "nightly_runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [{"run_id": "r1"}, *rows]))
    (tmp_path / mp.MARKER_REL).write_text('{"published": {"run_id": "r1"}}', encoding="utf-8")
    run = nightly.Run(tmp_path, "poll", now=_at(10))
    assert run.step_moves() == "the last run's hub was never published"
    (tmp_path / mp.MARKER_REL).write_text('{"published": {"run_id": "r2"}}', encoding="utf-8")
    with pytest.raises(nightly.NothingNew):
        nightly.Run(tmp_path, "poll", now=_at(10)).step_moves()


# =============================================================================
# A10: what fails softly is named in one issue
# =============================================================================

def test_a10_the_runs_own_words_become_its_soft_failures():
    from modules.nightly import soft_failures
    steps = [{"step": "hub", "outcome": "ok", "detail": "encrypted publish directory; 9 player cards (3 s) -- Value to you "
              "couldn't update: KeyError: x -- WEEK-AHEAD RECORD NOT WRITTEN: OSError: y"},
             {"step": "trade_ideas", "outcome": "ok", "detail": "FAILED (recorded, the run goes on): exit 1: boom"},
             {"step": "trade_watch", "outcome": "ok", "detail": "TRADE WATCH FAILED (recorded, the run goes on): z"},
             {"step": "returns", "outcome": "ok", "detail": "MID-WEEK IL CHECK FAILED: w"},           # its own issue
             {"step": "title_odds", "outcome": "ok", "detail": "seed 1; MVP odds: FAILED (recorded)"},
             {"step": "line", "outcome": "refused", "detail": "TagError: FAILED"}]
    lines = ["AWARD NOT COMPUTED (roy): Not computed: a file is behind", "FRONT OFFICE FAILED (the hub goes on): q",
             "ADVICE FAILED for Dana: ValueError: r", "ADVICE: Marcus: hold", "LATE STAT LINE FILLED: s"]
    got = {x["key"] for x in soft_failures(steps, lines, [{"key": "k1", "flag": True, "text": "t"},
                                                          {"key": "k2", "flag": False, "text": "vetoed"}])}
    assert got == {"AWARD NOT COMPUTED (roy)", "FRONT OFFICE FAILED", "ADVICE FAILED for Dana", "TRADE IDEAS FAILED",
                   "TRADE WATCH FAILED", "WEEK-AHEAD RECORD NOT WRITTEN", "Value to you couldn't update",
                   "YAHOO RECORD NOT LOGGED (k1)"}


def test_a10_a_run_carries_them_on_its_row_and_a_clean_one_carries_none(tmp_path, monkeypatch):
    from modules import nightly
    monkeypatch.setattr(nightly, "afternoon_plan_today", lambda b, d: {})
    run = nightly.Run(tmp_path, "nightly", now=_at(0, 1))
    steps = {s: (lambda: "") for s in run.steps()}

    def hub():
        run._hub_echo("AWARDS FAILED (the new hub's Awards say why): KeyError: x")
        run._hub_echo("wrote output/hub_state.json")
        return "ok"
    row = run.execute(dict(steps, hub=hub))
    assert row["outcome"] == "ok" and [x["key"] for x in row["soft"]] == ["AWARDS FAILED"]
    assert "soft" not in nightly.Run(tmp_path, "nightly", now=_at(0, 1)).execute(steps)


def test_a10_the_issue_opens_updates_and_closes():
    import soft_issue as si
    row = lambda *k: [{"outcome": "ok", "soft": [{"key": x, "text": f"why `{x}`"} for x in k]}]       # noqa: E731
    [(act, _n, title, body)] = si.plan("nightly", row("A FAILED"), [("gm-snapshot", "failure"), ("bot", "success")], [])
    assert act == "create" and title.startswith("2 things") and si.KEY_RE.findall(body) == ["A FAILED", si.STEPS["gm-snapshot"]]
    was = [{"number": 7, "title": title, "body": body}]
    acts = si.plan("nightly", row("A FAILED", "B FAILED"), [], was)                    # the snapshot is fine now, B is new
    assert [(a, n) for a, n, *_ in acts] == [("edit", 7), ("comment", 7)]
    assert si.KEY_RE.findall(acts[0][3]) == ["A FAILED", "B FAILED"] and "A FAILED" not in acts[1][3]
    assert [a[0] for a in si.plan("nightly", row("A FAILED"), [], [dict(was[0], body=si.body([si._line("A FAILED", "x")], ""))])] == ["edit"]
    assert [a[0] for a in si.plan("nightly", row(), [], was)] == ["comment", "close"]
    # another run adds, and never takes away or closes
    assert si.plan("poll", row(), [], was) == [] == si.plan("nightly", row(), [], [])
    assert si.KEY_RE.findall(si.plan("poll", row("C FAILED"), [], was)[0][3]) == ["A FAILED", si.STEPS["gm-snapshot"], "C FAILED"]
    assert si.plan("nightly", [{"outcome": "refused", "soft": [{"key": "A", "text": "x"}]}], [], was) == []


def test_a10_the_plan_file_reads_in_bash(tmp_path):
    import soft_issue as si
    (tmp_path / "runs.jsonl").write_text(json.dumps({"outcome": "ok", "soft": [{"key": "A FAILED", "text": "x"}]}) + "\n")
    (tmp_path / "open.json").write_text("[]")
    assert si.main(["--mode", "nightly", "--runs-file", str(tmp_path / "runs.jsonl"), "--open", str(tmp_path / "open.json"),
                    "--out-dir", str(tmp_path / "o")]) == 0
    act, n, title, f = (tmp_path / "o" / "plan.tsv").read_text().rstrip("\n").split("\t")
    assert (act, n, title) == ("create", "-", "1 thing failed quietly in the last run") and (tmp_path / "o" / f).is_file()


# =============================================================================
# the workflows
# =============================================================================

WF = ROOT / "deploy" / "state-repo" / ".github" / "workflows"


def _wf(name):
    return pytest.importorskip("yaml").safe_load((WF / f"{name}.yml").read_text(encoding="utf-8"))


def test_the_record_of_the_published_hub_follows_the_publish_and_nothing_overwrites_it():
    steps = _wf("run")["jobs"]["run"]["steps"]
    ids = [s.get("id") for s in steps]
    p = steps[ids.index("published")]
    assert ids.index("published") == ids.index("publish") + 1 < ids.index("bot-commit")
    assert p["if"] == "steps.publish.outcome == 'success'" and p["continue-on-error"] is True
    assert "night_state.py published --base-path engine --state-dir state" in p["run"]


def test_a7_the_record_survives_a_desk_push_and_never_lets_a_later_step_undo_it(tmp_path):
    """The step's own script against a real repo: a desk push lands between the state's commit and the record."""
    import os
    import shutil
    import subprocess
    if not shutil.which("git") or not shutil.which("bash") or os.name == "nt":
        pytest.skip("needs git and bash")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    git = lambda d, *a: subprocess.run(["git", *a], cwd=d, env=env, text=True, capture_output=True, check=True).stdout.strip()   # noqa: E731
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "origin.git")
    git(tmp_path, "clone", "-q", "origin.git", "desk")
    desk = tmp_path / "desk"
    for k, v in (("user.name", "nick"), ("user.email", "n@x")):
        git(desk, "config", k, v)
    (desk / "output").mkdir()
    marker = {"league_day": "2026-12-22", "attempts": 1, "ok": True, "ok_at": _at(0, 12).isoformat()}
    (desk / "output" / "nightly_last.json").write_text(json.dumps(marker))
    (desk / "desk.txt").write_text("old\n")
    git(desk, "add", "-A")
    git(desk, "commit", "-q", "-m", "s")
    git(desk, "push", "-q", "origin", "HEAD:main")
    ws = tmp_path / "ws"
    ws.mkdir()
    git(ws, "clone", "-q", "--depth", "1", (tmp_path / "origin.git").as_uri(), "state")
    base = _engine(ws, [{"run_id": "n1", "mode": "nightly", "outcome": "ok"}])
    (base / "output" / "nightly_last.json").write_text(json.dumps(marker))
    (base / "scripts").mkdir()
    for s in ("run_guard.py", "night_state.py"):
        shutil.copy(ROOT / "scripts" / s, base / "scripts" / s)
    (desk / "desk.txt").write_text("new\n")
    git(desk, "commit", "-q", "-am", "the desk")
    git(desk, "push", "-q", "origin", "HEAD:main")
    r = subprocess.run(["bash", "-e", "-c", p_run()], cwd=ws, text=True, capture_output=True,
                       env={**env, "RUNNER_TEMP": str(tmp_path), "MODE": "nightly", "RUN_ID": "5", "RUN_URL": "u",
                            "ROWS": "0", "BRANCH": "main"})
    assert r.returncode == 0, r.stdout + r.stderr
    git(desk, "pull", "-q", "origin", "main")
    assert json.loads((desk / "output" / "nightly_last.json").read_text())["published"]["run_id"] == "n1"
    assert (desk / "desk.txt").read_text() == "new\n"
    st = ws / "state"
    assert (st / "desk.txt").read_text() == "old\n" and "published" in (st / "output" / "nightly_last.json").read_text()
    assert subprocess.run(["git", "merge-base", "--is-ancestor", "origin/main", "HEAD"], cwd=st, env=env).returncode == 1


def p_run():
    return next(s for s in _wf("run")["jobs"]["run"]["steps"] if s.get("id") == "published")["run"]


def test_a15_every_step_that_only_talks_to_github_after_the_run_is_soft_and_named():
    import soft_issue as si
    steps = _wf("run")["jobs"]["run"]["steps"]
    after = steps[[s.get("id") for s in steps].index("publish") + 1:]
    hard = [s["name"] for s in after if s.get("continue-on-error") is not True]
    assert hard == ["Open or comment on the failure issue"]
    soft = next(s for s in steps if s["name"] == "Open, update or close the soft-failure issue")
    listed = dict(x.split("=", 1) for x in soft["env"]["SOFT_STEPS"].split(","))
    assert set(listed) == set(si.STEPS) and all(v == "${{ steps.%s.outcome }}" % k for k, v in listed.items())
    want = {s["id"] for s in steps if s.get("continue-on-error") and s.get("id")} - {
        "bot-early-due", "bot-early-install", "bot-early", "bot-due", "bot-install", "bot"}          # the bot's own issue
    assert set(si.STEPS) == want


def test_a15_a_step_that_fails_after_a_good_run_is_not_called_a_run_that_never_ran():
    import run_issue as ri
    t = ri.title([("state", "success"), ("run", "success"), ("publish", "success")], [{"mode": "nightly", "outcome": "ok"}])
    assert "a step after the run failed" in t and "before its steps ran" not in t


def test_a14_a_pretip_run_closes_the_failure_issue_only_when_the_night_is_done(tmp_path, monkeypatch, capsys):
    import night_state as ns
    step = next(s for s in _wf("run")["jobs"]["run"]["steps"] if s.get("id") == "issue-close")
    assert re.search(r'"\$MODE" = pretip \] && ! python3 engine/scripts/night_state\.py .done.', step["run"])
    base = _engine(tmp_path, [])
    assert ns.main(["done", "--base-path", str(base)]) == 1                       # no night at all
    today = datetime.now(LA)
    m = {"league_day": today.date().isoformat(), "attempts": 1, "ok": True, "ok_at": today.isoformat()}
    (base / "output" / "nightly_last.json").write_text(json.dumps(m))
    assert ns.main(["done", "--base-path", str(base)]) == 1                       # ran, never published
    (base / "output" / "nightly_last.json").write_text(json.dumps(dict(m, published={"at": today.isoformat()})))
    assert ns.main(["done", "--base-path", str(base)]) == 0


def test_a8_a_cut_off_run_opens_the_failure_issue_and_a_displaced_nightly_fires_again():
    run = _wf("run")["jobs"]
    j = run["run-cancelled"]
    assert j["needs"] == ["guard", "run"] and "concurrency" not in j
    assert j["if"] == "always() && (needs.run.result == 'cancelled' || needs.run.result == 'failure')"
    [s] = j["steps"]
    assert int(s["env"]["LIMIT_MINUTES"]) == run["run"]["timeout-minutes"]
    assert "gh workflow run nightly.yml" in s["run"] and "--label run-failed" in s["run"]
    assert _wf("nightly")["permissions"]["actions"] == "write"
    for name in ("pretip", "afternoon", "overrides-push", "entry", "newsletter"):
        w = _wf(name)
        assert w["permissions"]["actions"] == "read", name
        for jb in w["jobs"].values():
            if str(jb.get("uses", "")).endswith("run.yml") and "permissions" in jb:
                assert jb["permissions"]["actions"] == "read", name


def _bash(script, tmp_path, env, gh):
    """One workflow step's script, with a made-up `gh` that prints what `gh` maps its arguments to and logs each call."""
    import os
    import shutil
    import subprocess
    if not shutil.which("bash") or not shutil.which("jq") or os.name == "nt":
        pytest.skip("needs bash and jq")
    d = tmp_path / "bin"
    d.mkdir(exist_ok=True)
    (tmp_path / "gh.json").write_text(json.dumps(gh))
    (d / "gh").write_text(f"""#!{sys.executable}
import json, subprocess, sys
a = " ".join(sys.argv[1:])
open({str(tmp_path / 'calls')!r}, "a").write(a.replace(chr(10), " ") + chr(10))
for k, v in json.load(open({str(tmp_path / 'gh.json')!r})).items():
    if k in a:
        if "--jq" in sys.argv:
            v = subprocess.run(["jq", "-rc", sys.argv[sys.argv.index("--jq") + 1]], input=json.dumps(v), text=True, capture_output=True, check=True).stdout
        print(v, end="")
        break
""")
    (d / "gh").chmod(0o755)
    (tmp_path / "calls").write_text("")
    r = subprocess.run(["bash", "-e", "-c", script], cwd=tmp_path, text=True, capture_output=True,
                       env={**os.environ, "PATH": f"{d}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "o/r", **env})
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout, (tmp_path / "calls").read_text()


@pytest.mark.parametrize("steps, mins, newer, result, mode, said, called", [
    ([], 0, 1, "cancelled", "nightly", "pushed out of the queue", "workflow run nightly.yml --repo o/r --ref main -f force=false"),
    ([], 0, 1, "cancelled", "refresh", "pushed out of the queue", None),
    ([], 0, 0, "cancelled", "nightly", "cancelled by hand", None),
    ([{"name": "Run", "conclusion": "cancelled"}], 45, 0, "cancelled", "nightly", "at: Run", "issue create"),
    ([{"name": "Run", "conclusion": "cancelled"}], 45, 0, "failure", "nightly", "at: Run", "issue create"),
    ([{"name": "Run", "conclusion": "cancelled"}], 12, 0, "cancelled", "nightly", "nothing to say", None),
    ([{"name": "Run", "conclusion": "failure"}], 12, 0, "failure", "nightly", "nothing to say", None)])
def test_a8_the_cancelled_job_step_tells_them_apart(tmp_path, steps, mins, newer, result, mode, said, called):
    script = _wf("run")["jobs"]["run-cancelled"]["steps"][0]["run"]
    job = {"name": f"{mode} / run", "steps": steps, "started_at": "2026-12-22T08:01:00Z",
           "completed_at": f"2026-12-22T08:{1 + mins:02d}:05Z"}
    out, calls = _bash(script, tmp_path, {"MODE": mode, "FORCE": "false", "RUN_ID": "50", "BRANCH": "main", "RESULT": result,
                                          "LIMIT_MINUTES": "45", "RUN_URL": "u"},
                       {"runs/50/jobs": {"jobs": [{"name": "nightly / guard", "steps": [1]}, job]},
                        "actions/runs?per_page": {"workflow_runs": [{"id": 50 + i, "status": "in_progress"} for i in range(newer + 1)]},
                        "issue list": []})
    assert said in out
    for c in ("workflow run", "issue create"):
        assert (c in calls) is bool(called and c in called), calls
    if called:
        assert called in calls


def test_a11_a_displaced_command_is_answered_and_one_that_started_is_not(tmp_path):
    j = _wf("newsletter")["jobs"]["command-displaced"]
    assert (j["needs"], j["if"]) == ("command", "always() && needs.command.result == 'cancelled'")
    for steps, want in (([], True), ([{"name": "x"}], False)):
        _out, calls = _bash(j["steps"][0]["run"], tmp_path, {"GITHUB_RUN_ID": "9", "N": "12", "RUN_URL": "u"},
                            {"runs/9/jobs": {"jobs": [{"name": "guard", "steps": [1]}, {"name": "command", "steps": steps}]}})
        assert ("issue comment 12" in calls) is want
        if want:
            assert "Comment it again" in (tmp_path / "body.md").read_text()


# =============================================================================
# D7, D20
# =============================================================================

def test_d7_the_estimate_counts_the_gms_pricings_and_the_newsletter_against_15_dollars(monkeypatch):
    import actions_minutes as am
    toml = (ROOT / "deploy" / "gm-worker" / "wrangler.toml").read_text(encoding="utf-8")
    cap = int(re.search(r'DAILY_PRICINGS = "(\d+)"', toml).group(1))
    assert am.BUDGET_DOLLARS == 15.0 and am.GM_PRICINGS_PER_DAY[1] == 4 * cap
    monkeypatch.setattr(am, "read_log", lambda base, path=None: [])
    monkeypatch.setattr(am, "advice_seconds", lambda rows: {m: {"seconds": (60, 120)} for m in am.PRICES})
    monkeypatch.setattr(am, "season_counts", lambda start, base: {
        "afternoon_runs": 0, "weeks": 10, "checks": 0, "window_mondays": 10, "polls_per_monday": 0, "pretip_runs": 0,
        "closing_mondays": 0})
    typical, worst = am.estimate(date(2026, 12, 23), ROOT)["estimates"]
    assert typical["by_workflow"]["ask.yml (GM pricings)"] == round(30.4 * 4)
    assert worst["by_workflow"]["ask.yml (GM pricings)"] == round(30.4 * 12 * 3) and worst["by_workflow"]["newsletter.yml"] > 150


def test_d20_ci_takes_nothing_from_another_projects_main_and_only_reads():
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "/main/" not in text and re.search(r"rhysd/actionlint/v([\d.]+)/scripts/\S+\) \1\n", text)
    assert pytest.importorskip("yaml").safe_load(text)["permissions"] == {"contents": "read"}
