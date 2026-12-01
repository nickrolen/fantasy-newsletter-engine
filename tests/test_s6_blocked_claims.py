"""S6: a claim blocked at the window carries to the next window -- LEAGUE_RULES
rule 16 (Nick, 12-01, option (a); claude/HANDOFF_S6_BLOCKED_CLAIMS_2026-12-01.md).

When verify finds a claim's window closed with none of it in Yahoo, and the
team was BLOCKED there (rule 3: a player in an IL slot without an IL-eligible
tag, per the latest tag record a run took in the window, on the IL slots kept
at the close), the entry is CARRIED: a "carried" state row moves it to the
next window. Its claim week (its add's budget week) and its reservation stay;
nobody drops or activates anyone. No tag record for the window: missing, as
before, with the reason. A carry can repeat; the add counts once.

Made-up players only, on a world built in memory (move_ledger.World); the
ledger files are written in tmp_path. The calendar is the real 2026-27 one
(week 3: 11-02; week 4's window Mon 11-09; week 5's 11-16; week 6's 11-23).
"""
import json
import sys
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from modules import move_ledger as ml                  # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
M = ["Nick", "Hayden", "Garrett", "Benton"]
WEEKS = {2: (date(2026, 10, 26), date(2026, 11, 1)), 3: (date(2026, 11, 2), date(2026, 11, 8)),
         4: (date(2026, 11, 9), date(2026, 11, 15)), 5: (date(2026, 11, 16), date(2026, 11, 22)),
         6: (date(2026, 11, 23), date(2026, 11, 29))}
SCHEDULE = {"weeks": [{"week": w, "start_date": a.isoformat(), "end_date": b.isoformat()}
                      for w, (a, b) in WEEKS.items()]}
FREE = ["Hurt Star", "Fit Guy", "Wire One", "Wire Two", "Wire Three"]
ENTRIES = [{"player_name": "Hurt Star", "out_weeks": [2, 3, 4, 5, 6], "return_date": "2026-11-30",
            "return_week": 7},
           {"player_name": "Long Out", "out_weeks": list(range(2, 11)), "return_date": "2027-01-05",
            "return_week": 11}]
NOW = datetime(2026, 11, 5, 12, 0, tzinfo=LA)              # Thursday, week 3: a claim joins 11-09
AFTER4 = datetime(2026, 11, 10, 0, 5, tzinfo=LA)           # the nightly after week 4's window
MID4 = datetime(2026, 11, 12, 12, 0, tzinfo=LA)            # Thursday, week 4
AFTER5 = datetime(2026, 11, 17, 0, 5, tzinfo=LA)           # the nightly after week 5's window


def roster(m):
    return [f"{m}_{j}" for j in range(15)]


def record(run, day, hh=15, mm=45, **tags):
    """A tag record as tag_records keeps it: tagged players only (a player it
    does not list is untagged)."""
    return {"run_id": run, "taken_at": f"{day}T{hh:02d}:{mm:02d}:00-08:00", "league_day": day,
            "tags": {"rostered": dict(tags), "free_agents": {}}}


BLOCKED4 = record("pre-4", "2026-11-09", **{"Long Out": "O"})      # Back Soon untagged in the IL slot


def il_of(nick):
    return {"Nick": list(nick), "Hayden": [], "Garrett": [], "Benton": []}


def make_world(now=NOW, nick_il=("Back Soon",), tags=None, txs=(), window_tags=None, close_il=None,
               il_week=None, yahoo_max=6):
    """Nick: 15 active (Nick_0 .. Nick_14) plus his IL `nick_il`; the others
    15 active, empty IL. Today's tags: Long Out and Hurt Star O; Back Soon is
    healthy (he sits in Nick's IL slot: rule 3 blocks Nick). window_tags /
    close_il: {week: record} / {week: {manager: [IL]}}."""
    rosters = {m: roster(m) for m in M}
    rosters["Nick"] = roster("Nick") + list(nick_il)
    t = {"Long Out": "O", "Hurt Star": "O"}
    t.update(tags or {})
    everyone = [n for v in rosters.values() for n in v] + FREE
    wt, ci = window_tags or {}, close_il or {}
    return ml.World(now=now, weeks=WEEKS, window_close=lambda d: datetime.combine(d, time(18, 55), tzinfo=LA),
                    managers=M, rosters=rosters, il=il_of(nick_il),
                    il_week=il_week or next(w for w, (a, b) in WEEKS.items() if a <= now.date() <= b),
                    playerlist=everyone, universe=everyone, tags=t, overrides=list(ENTRIES),
                    yahoo_adds=lambda claims: {}, transactions=list(txs), verify_from=date(2026, 11, 3),
                    eligible_tags=("O", "OFS", "Q", "D"),
                    window_tags=lambda w: wt.get(w), close_il=lambda w: ci.get(w), yahoo_max_adds=yahoo_max)


def enter(w, rows, text, states=(), claimed_at=None):
    row = ml.make_entry(w, text, rows, list(states), claimed_at=claimed_at, entered_by="test")
    rows.append(row)
    return row


def txn(i, when, players):
    t = datetime.fromisoformat(when)
    return {"row": "transaction", "key": f"t.{i}", "id": i, "type": players[0][0], "status": "successful",
            "timestamp": int(t.timestamp()), "time": when, "league_day": t.date().isoformat(),
            "players": [{"name": n, "action": a,
                         "from": {"type": "team" if f else "freeagents", "manager": f},
                         "to": {"type": "team" if to else "freeagents", "manager": to}}
                        for a, n, f, to in players], "rulings": []}


def blocked_after4(**kw):
    return make_world(now=AFTER4, window_tags={4: BLOCKED4}, close_il={4: il_of(["Back Soon"])}, **kw)


def claim_and_carry(text="Nick move: +Wire One -Nick_3"):
    rows = []
    enter(make_world(), rows, text)
    new, rep = ml.verify(blocked_after4(), rows, [], run_id="night-4")
    return rows, new, rep


# =============================================================================
# blocked and unapplied: carried
# =============================================================================

def test_a_claim_blocked_at_its_window_is_carried_to_the_next_one():
    rows, new, rep = claim_and_carry()
    assert [(r["entry"], r["state"]) for r in new] == [(1, "carried")]
    c = new[0]
    assert (c["from_window"], c["window"], c["window_week"]) == ("2026-11-09", "2026-11-16", 5)
    assert c["blocked_by"] == [{"player": "Back Soon", "tag": None}] and c["tags_run"] == "pre-4"
    assert c["why"].startswith("Nick: blocked at the 11-09 window: Back Soon in an IL slot, untagged")
    assert "carried to the Mon 11-16 window (rule 16)" in c["why"]
    assert rep["missing"] == [] and len(rep["carried"]) == 1
    assert any(f.startswith("CLAIM CARRIED (rule 16): entry 1 (Nick move: +Wire One -Nick_3)")
               for f in rep["flags"])


def test_a_carried_claim_keeps_its_week_its_add_and_its_reservation():
    rows, new, _ = claim_and_carry()
    states = list(new)
    e = ml.entries(rows, states)[0]
    assert (e["window"], e["window_week"], e["claim_week"]) == ("2026-11-16", 5, 3)
    assert (e["first_window"], e["first_window_week"]) == ("2026-11-09", 4)
    assert ml.state_of(e, states) == "pending" and ml.shown_state(e, states) == "carried"
    w = make_world(now=MID4)
    assert ml.adds_used(w, ml.entries(rows), states, 3) == {"Nick": ["Wire One"]}
    assert ml.adds_used(w, ml.entries(rows), states, 4) == {} == ml.adds_used(w, ml.entries(rows), states, 5)
    lv = ml.live(w, ml.entries(rows), states)
    assert [x["id"] for x in lv] == [1]
    assert ml.reserved_by(lv, "Wire One")["id"] == 1 and "Wire One" not in ml.pool(w, lv)
    assert ml.pool(w, lv)["Nick_3"] == 1                  # his chat drop stays freed (rule 11)
    # the claim week's budget is used: a 4th week-3 add is not possible, nor a re-claim by another team
    with pytest.raises(ml.EntryRefused, match="reserved"):
        ml.make_entry(w, "Benton move: +Wire One -Benton_1", rows, states)


def test_the_next_windows_checklist_known_moves_and_plan_include_it(tmp_path):
    rows, new, _ = claim_and_carry()
    # Back Soon now tagged O: Nick isn't blocked at week 5's window
    w = make_world(now=MID4, tags={"Back Soon": "O"})
    cl = ml.checklist(w, rows, new, 5)
    assert [x["text"] for x in cl["lines"]] == ["Nick: drop Nick_3", "Nick: add Wire One"]
    after = ml.rosters_after(w, rows, new, 5)
    assert "Wire One" in after["rosters"]["Nick"] and "Nick_3" not in after["rosters"]["Nick"]
    ml.write_entries(tmp_path, [], rows)
    ml.append_states(tmp_path, new)
    k = ml.known_moves(tmp_path, now=MID4)
    assert list(k) == [5] and k[5]["Nick"]["add"] == ["Wire One"] and k[5]["Nick"]["drop"] == ["Nick_3"]
    # still blocked at week 5 (Back Soon healthy): the checklist stops Nick and names the carried entry
    cl = ml.checklist(make_world(now=MID4), rows, new, 5)
    assert cl["lines"] == [] and cl["stopped"][0]["team"] == "Nick" and cl["stopped"][0]["entries"] == [1]


def test_the_add_counter_places_the_yahoo_add_at_the_new_window_in_the_claim_week():
    from modules import transaction_rulings as tr
    rows, new, _ = claim_and_carry()
    claims = ml.budget_claims(ml.entries(rows, new))
    assert claims == [{"manager": "Nick", "player": "Wire One", "window": "2026-11-16", "claim_week": 3,
                       "entry": 1}]
    add = {"date": "2026-11-16", "manager": "Nick", "player": "Wire One"}
    assert tr.add_budget_week(add, [], SCHEDULE, ledger=claims) == 3
    # without the carry the same add would be week 5's
    assert tr.add_budget_week(add, [], SCHEDULE, ledger=ml.budget_claims(ml.entries(rows))) == 5


# =============================================================================
# not carried
# =============================================================================

def test_not_blocked_and_no_add_is_missing_as_today():
    rows = []
    enter(make_world(), rows, "Nick move: +Wire One -Nick_3")
    w = make_world(now=AFTER4, nick_il=("Long Out",), window_tags={4: BLOCKED4},
                   close_il={4: il_of(["Long Out"])})
    new, rep = ml.verify(w, rows, [], run_id="r")
    assert [(r["entry"], r["state"]) for r in new] == [(1, "missing")]
    assert "without -Nick_3, +Wire One" in new[0]["why"]
    assert "not carried (rule 16): Nick's IL slots were valid at the window (tags of run pre-4, 15:45)" \
        in new[0]["why"]
    assert rep["carried"] == []


@pytest.mark.parametrize("tag", ["Q", "D", "O", "OFS"])
def test_an_eligible_tag_in_the_il_slot_is_not_a_block(tag):
    rows = []
    enter(make_world(), rows, "Nick move: +Wire One -Nick_3")
    w = make_world(now=AFTER4, window_tags={4: record("pre-4", "2026-11-09", **{"Back Soon": tag})},
                   close_il={4: il_of(["Back Soon"])})
    new, _ = ml.verify(w, rows, [], run_id="r")
    assert new[0]["state"] == "missing" and "IL slots were valid" in new[0]["why"]


def test_p_in_the_il_slot_is_a_block():
    rows = []
    enter(make_world(), rows, "Nick move: +Wire One -Nick_3")
    w = make_world(now=AFTER4, window_tags={4: record("pre-4", "2026-11-09", **{"Back Soon": "P"})},
                   close_il={4: il_of(["Back Soon"])})
    new, _ = ml.verify(w, rows, [], run_id="r")
    assert new[0]["state"] == "carried" and "Back Soon in an IL slot, tagged P" in new[0]["why"]


def test_no_tag_record_in_the_window_is_missing_with_the_reason():
    rows = []
    enter(make_world(), rows, "Nick move: +Wire One -Nick_3")
    w = make_world(now=AFTER4, close_il={4: il_of(["Back Soon"])})       # blocked, but no record
    new, rep = ml.verify(w, rows, [], run_id="r")
    assert new[0]["state"] == "missing"
    assert ("not carried (rule 16): no tag record was taken in the 11-09 window, so a block can't be shown"
            in new[0]["why"])


def test_a_world_built_without_the_tag_source_carries_nothing():
    rows = []
    enter(make_world(), rows, "Nick move: +Wire One -Nick_3")
    w = make_world(now=AFTER4)
    w.window_tags = None
    new, _ = ml.verify(w, rows, [], run_id="r")
    assert new[0]["state"] == "missing" and "no tag record" in new[0]["why"]


def test_il_slots_not_yet_synced_for_the_window_wait_pending_with_a_flag():
    rows = []
    enter(make_world(), rows, "Nick move: +Wire One -Nick_3")
    w = make_world(now=AFTER4, window_tags={4: BLOCKED4}, il_week=3)    # no copy; IL file still week 3
    new, rep = ml.verify(w, rows, [], run_id="r")
    assert new == [] and rep["missing"] == [] and rep["carried"] == []
    assert any("rule 16 not checked yet: Yahoo's IL file is week 3, not week 4" in p for p in rep["pending"])
    assert any("rule 16 not checked yet" in f for f in rep["flags"])
    # the week's own IL file serves when no copy was kept at the close
    w = make_world(now=AFTER4, window_tags={4: BLOCKED4}, il_week=4)
    assert ml.verify(w, rows, [], run_id="r")[0][0]["state"] == "carried"
    # a later week's IL file can never show the window: missing, with the reason
    w = make_world(now=AFTER4, window_tags={4: BLOCKED4}, il_week=5)
    new, _ = ml.verify(w, rows, [], run_id="r")
    assert new[0]["state"] == "missing" and "IL slots at the 11-09 window are not on file" in new[0]["why"]


def test_part_of_it_in_yahoo_is_not_a_block():
    rows = []
    enter(make_world(), rows, "Nick move: +Wire One -Nick_3")
    txs = [txn(1, "2026-11-09T10:00:00-08:00", [("drop", "Nick_3", "Nick", None)])]
    new, _ = ml.verify(blocked_after4(txs=txs), rows, [], run_id="r")
    assert new[0]["state"] == "missing" and "part of it is in Yahoo" in new[0]["why"]


def test_an_entry_with_no_add_is_not_carried():
    rows = []
    enter(make_world(), rows, "Nick move: -Nick_3")
    new, rep = ml.verify(blocked_after4(), rows, [], run_id="r")
    assert new[0]["state"] == "missing" and "rule 16" not in new[0]["why"] and rep["carried"] == []


def test_a_blocked_trade_is_not_carried_but_the_block_is_named():
    rows = []
    enter(make_world(), rows, "Trade: Nick gets Hayden_2; Hayden gets Nick_2")
    new, _ = ml.verify(blocked_after4(), rows, [], run_id="r")
    assert new[0]["state"] == "missing"
    assert "not carried: rule 16 covers claims, not trades (Nick: blocked at the 11-09 window" in new[0]["why"]


def test_a_block_with_no_next_window_in_the_schedule_is_missing():
    rows = []
    enter(make_world(), rows, "Nick move: +Wire One -Nick_3")
    w = blocked_after4()
    w.weeks = {k: v for k, v in WEEKS.items() if k <= 4}
    new, _ = ml.verify(w, rows, [], run_id="r")
    assert new[0]["state"] == "missing" and "week 5 has no window in the schedule" in new[0]["why"]


# =============================================================================
# again, and then applied
# =============================================================================

def blocked_after5(**kw):
    return make_world(now=AFTER5, window_tags={4: BLOCKED4, 5: record("pre-5", "2026-11-16")},
                      close_il={4: il_of(["Back Soon"]), 5: il_of(["Back Soon"])}, **kw)


def test_carried_twice_records_both_carries_and_counts_the_add_once():
    rows, new, _ = claim_and_carry()
    states = list(new)
    new2, rep = ml.verify(blocked_after5(), rows, states, run_id="night-5")
    assert [(r["entry"], r["state"], r["from_window"], r["window"], r["window_week"]) for r in new2] == [
        (1, "carried", "2026-11-16", "2026-11-23", 6)]
    assert "blocked at the 11-16 window" in new2[0]["why"]
    states += new2
    e = ml.entries(rows, states)[0]
    assert [c["window"] for c in e["carries"]] == ["2026-11-16", "2026-11-23"]
    assert (e["window"], e["window_week"], e["first_window"], e["claim_week"]) == ("2026-11-23", 6, "2026-11-09", 3)
    w = make_world(now=datetime(2026, 11, 19, 12, 0, tzinfo=LA))
    for wk, want in ((3, {"Nick": ["Wire One"]}), (4, {}), (5, {}), (6, {})):
        assert ml.adds_used(w, ml.entries(rows), states, wk) == want, wk
    # verify again before week 6's window: nothing new
    assert ml.verify(w, rows, states, run_id="r")[0] == []


def test_carried_then_applied_in_the_next_window():
    rows, new, _ = claim_and_carry()
    states = list(new)
    txs = [txn(1, "2026-11-16T10:00:00-08:00", [("add", "Wire One", None, "Nick"),
                                                  ("drop", "Nick_3", "Nick", None)])]
    new2, rep = ml.verify(blocked_after5(txs=txs), rows, states, run_id="night-5")
    assert [(r["entry"], r["state"]) for r in new2] == [(1, "applied")] and new2[0]["transactions"] == ["t.1"]
    states += new2
    e = ml.entries(rows, states)[0]
    assert ml.shown_state(e, states) == "applied" and e["window"] == "2026-11-16"
    item = ml.feed_item(e, ml.state_of(e, states), datetime.fromisoformat(e["claimed_at"]),
                        date.fromisoformat(e["window"]))
    assert item["state"] == "Applied" and "carried" not in item["note"]
    assert item["note"] == "group chat; week 3 budget; applied Mon 11-16"


def test_the_feed_item_reads_carried_and_clears_once_applied():
    rows, new, _ = claim_and_carry()
    e = ml.entries(rows, new)[0]
    item = ml.feed_item(e, ml.state_of(e, new), datetime.fromisoformat(e["claimed_at"]),
                        date.fromisoformat(e["window"]))
    assert item["state"] == "Carried"
    assert item["note"] == ("group chat; week 3 budget; carried to Mon 11-16: blocked at the window "
                            "(Back Soon in an IL slot)")


def test_the_hub_moves_feed_shows_the_carried_item_and_hides_it_once_yahoo_has_the_add():
    from modules import hub_moves
    rows, new, _ = claim_and_carry()
    ents = ml.entries(rows)

    claims = ml.budget_claims(ml.entries(rows, new))   # transaction_rulings.ledger_by_mode's argument

    def items(txs, counts):
        out = hub_moves.by_week(txs, [], SCHEDULE, claims, counts, week=5, managers=M, budget=3, mode="on",
                                ledger_entries=ents, ledger_states=new, live_claims=())
        return out, [x for t in out["weeks"] for x in t["items"] if x.get("kind") == "ledger"]
    out, got = items([], {})
    assert [(x["state"], x["note"]) for x in got] == [
        ("Carried", "group chat; week 3 budget; carried to Mon 11-16: blocked at the window "
                    "(Back Soon in an IL slot)")]
    assert [t["key"] for t in out["weeks"] if got[0] in t["items"]] == ["3"]   # under its claim week
    # Yahoo's add at the NEW window: placed in week 3 (the claim week), and the ledger item hides
    tx = txn(1, "2026-11-16T10:00:00-08:00", [("add", "Wire One", None, "Nick"),
                                              ("drop", "Nick_3", "Nick", None)])
    tx["fantasy_week"] = 5                              # as the sync logs it
    out, got = items([tx], {3: {"Nick": ["Wire One"]}})
    assert got == []


# =============================================================================
# a stash carries the same way; its slot is checked again
# =============================================================================

def test_a_stash_carries_and_its_slot_is_checked_again_at_the_new_window():
    rows = []
    enter(make_world(), rows, "Nick move: +Hurt Star to IL")      # Back Soon in one slot, one open
    new, rep = ml.verify(blocked_after4(), rows, [], run_id="night-4")
    assert [(r["entry"], r["state"], r["window"]) for r in new] == [(1, "carried", "2026-11-16")]
    e = ml.entries(rows, new)[0]
    assert e["parsed"]["add_il"] == ["Hurt Star"]
    # week 5: Back Soon tagged O now, a slot still open -> the stash's line
    w = make_world(now=MID4, tags={"Back Soon": "O"})
    cl = ml.checklist(w, rows, new, 5)
    assert [x["text"] for x in cl["lines"]] == ["Nick: add Hurt Star straight into an open IL slot (no drop)"]
    # week 5: both slots full by then -> the slot check stops it, with S5's refusal
    w = make_world(now=MID4, nick_il=("Back Soon", "Long Out"), tags={"Back Soon": "O"})
    cl = ml.checklist(w, rows, new, 5)
    assert cl["lines"] == [] and "IL slots are full at the 11-16 window" in cl["stopped"][0]["reason"]
    assert ml.adds_used(w, ml.entries(rows), new, 3) == {"Nick": ["Hurt Star"]}


# =============================================================================
# Yahoo's own allowance (6): the claims landing in one Yahoo week
# =============================================================================

def _two_carried_then(*week4):
    rows = []
    w = make_world()
    enter(w, rows, "Nick move: +Wire One -Nick_3")
    enter(w, rows, "Nick move: +Wire Two -Nick_4")
    new, _ = ml.verify(blocked_after4(), rows, [], run_id="night-4")
    assert [r["state"] for r in new] == ["carried", "carried"]
    w4 = make_world(now=MID4)
    for t in week4:
        enter(w4, rows, t, states=new)
    return rows, new, w4


def test_the_yahoo_week_flag_fires_above_6():
    rows, states, w = _two_carried_then("Nick move: +Wire Three -Nick_5", "Nick move: +Fit Guy -Nick_6")
    flags = ml.yahoo_week_flags(w, ml.entries(rows), states)
    assert flags == ["YAHOO ADDS Nick, week 5: up to 7 adds in Yahoo's week 5 (4 claim(s) to apply in the "
                     "Mon 11-16 window, 2 of them carried (rule 16); 0 already made there; up to 3 of his "
                     "own week-5 adds), over Yahoo's allowance of 6: raise his allowance in Yahoo before "
                     "the window"]
    assert flags[0] in ml.verify(w, rows, states, run_id="r")[1]["flags"]


def test_the_yahoo_week_flag_is_quiet_at_6():
    rows, states, w = _two_carried_then("Nick move: +Wire Three -Nick_5")
    assert ml.yahoo_week_flags(w, ml.entries(rows), states) == []


def test_the_yahoo_week_flag_needs_the_setting():
    rows, states, w = _two_carried_then("Nick move: +Wire Three -Nick_5")
    w.yahoo_max_adds = None
    with pytest.raises(ml.LedgerError, match="yahoo_max_adds"):
        ml.yahoo_week_flags(w, ml.entries(rows), states)


# =============================================================================
# the files: old rows load unchanged; a carried row is checked
# =============================================================================

def test_old_state_rows_load_unchanged_and_entries_keep_their_windows(tmp_path):
    rows = []
    w = make_world()
    enter(w, rows, "Nick move: +Wire One -Nick_3")
    enter(w, rows, "Nick move: +Wire Two -Nick_4")
    old = [{"row": "state", "entry": 1, "state": "applied", "at": "2026-11-10T00:05:00-08:00", "by": "r",
            "why": "matched in Yahoo", "transactions": ["t.1"]},
           {"row": "unmatched", "key": "t.9", "at": "x", "by": "r", "why": "w"}]
    ml.append_states(tmp_path, old)
    back = ml.read_states(tmp_path)
    assert back == old
    a, b = ml.entries(rows), ml.entries(rows, back)
    assert [(e["window"], e["window_week"]) for e in a] == [(e["window"], e["window_week"]) for e in b]
    assert [e["carries"] for e in b] == [[], []]
    assert [ml.shown_state(e, back) for e in b] == ["applied", "pending"]
    assert ml.carried(ml.carried(b, back), back) == b                    # idempotent


@pytest.mark.parametrize("bad", [{}, {"from_window": "2026-11-09", "window": "2026-11-09", "window_week": 4},
                                 {"from_window": "2026-11-09", "window": "2026-11-16", "window_week": "5"}])
def test_a_malformed_carried_row_raises(tmp_path, bad):
    row = {"row": "state", "entry": 1, "state": "carried", "at": "x", "by": "r", "why": "w", "transactions": []}
    row.update(bad)
    ml.append_states(tmp_path, [row])
    with pytest.raises(ml.LedgerError, match="carried row"):
        ml.read_states(tmp_path)


def test_the_window_tag_record_is_the_latest_inside_the_window(tmp_path):
    from modules import tag_records, jsonl_log
    day = date(2026, 11, 9)
    rows = [dict(record(r, "2026-11-09", hh, mm), mode="m", week=4)
            for r, hh, mm in (("a", 0, 5), ("b", 15, 45), ("after", 19, 30))]
    rows.append(dict(record("no-tags", "2026-11-09", 16, 0), mode="m", week=4))
    rows[-1]["tags"]["free_agents_assumed_healthy"] = True
    rows.append(dict(record("sunday", "2026-11-08", 23, 0), mode="m", week=3))
    jsonl_log.append_rows(tmp_path / tag_records.RECORD_FILE, rows)
    opened = datetime(2026, 11, 9, 0, 1, tzinfo=LA)
    close = datetime(2026, 11, 9, 18, 55, tzinfo=LA)
    assert tag_records.window_record(tmp_path, day, opened, close)["run_id"] == "b"
    assert tag_records.window_record(tmp_path, date(2026, 11, 16), opened, close) is None


# =============================================================================
# where it shows: ledger.py
# =============================================================================

def test_ledger_list_and_check_show_the_carry(tmp_path, capsys, monkeypatch):
    import ledger as lg
    rows, new, _ = claim_and_carry()
    ml.write_entries(tmp_path, [], rows)
    ml.append_states(tmp_path, new)
    assert lg.main(["--base-path", str(tmp_path), "list"]) == 0
    out = capsys.readouterr().out
    assert "[carried] Nick move: +Wire One -Nick_3" in out
    assert "window 2026-11-16 (claimed for 2026-11-09; carried 1x)" in out
    assert "Nick: blocked at the 11-09 window: Back Soon in an IL slot, untagged" in out
    w = make_world(now=MID4, tags={"Back Soon": "O"})
    monkeypatch.setattr(ml.World, "from_base", classmethod(lambda cls, base=".", now=None, data=None: w))
    assert lg.main(["--base-path", str(tmp_path), "check"]) == 0
    out = capsys.readouterr().out
    assert "1 ok: Nick move: +Wire One -Nick_3  (window 2026-11-16)" in out
    assert "carried: Nick: blocked at the 11-09 window" in out
