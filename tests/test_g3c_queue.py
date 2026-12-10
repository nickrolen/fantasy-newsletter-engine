"""G3c: Nick's queued window moves (claude/HANDOFF_G3C_NICKS_QUEUED_WINDOW_MOVES_2026-12-07.md).

  - the grammar ("Nick queue: ...", "; if gone: +<backup>", "Nick queue cancel: Q3") and its round trip
    through the phone forms; the commissioner only (another manager's queue refused with the reason);
  - the checks at queue time (move_ledger.make_queue) and again at the window (queue_at_window, through
    checklist()), in the ledger's words: the WINDOW week's adds (a queue made Sunday of week 3 uses week
    4's), a player reserved by a chat claim refused, not twice in the queue, the roster after the window;
    a chat claim's budget counts his queued adds; cancellable until the window opens, not after;
  - the backup: used only when its primary is refused at the window or lost at Yahoo; never both; its
    own checks;
  - the firing: the queue joins the window's checklist only once the window has opened (it is private
    before), first within each phase, in the one global order; the bot (apply_lines / bot_apply.run)
    makes it once, on the window day, in dry_run walks it to the submit; a lost race on a queued add stops
    that line only and runs its backup;
  - the GM tool's engine side: gm_moves.check / apply_receipt / finish for a queue receipt (the
    commissioner's only; no post, no issue but NEEDS NICK; a refusal at the apply is "refused"); the
    queue reaches his GM only through journal_payload's "queue";
  - no second copy of a rule: the Worker's src/queue.js holds no league rule (pinned).
The worlds are test_move_ledger's (made up); nothing here touches league files.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

import apply_entry as ae                                 # noqa: E402
import bot_apply as ba                                   # noqa: E402
from modules import data_loader                          # noqa: E402
from modules import gm_moves as gmm                      # noqa: E402
from modules import gm_snapshot as gs                    # noqa: E402
from modules import move_ledger as ml                    # noqa: E402
from modules import phone_entries as pe                  # noqa: E402
from modules import yahoo_bot as yb                      # noqa: E402
from test_move_ledger import make_world, at, enter       # noqa: E402
from test_bot_pages import FormYahoo, real_bot, L, statuses, run as run_lines   # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
ID = "AbCdEfGhIjKlMnOpQrStUv"
WORKER = ROOT / "deploy" / "gm-worker"
SAT = at("2026-11-07")                       # week 3: the next window is Mon 11-09 (week 4)
WINDOW = at("2026-11-09", 0, 12)             # the window day, after the nightly's checklist
Q1 = "Nick queue: +Desmond Bane -Pat Nick01; if gone: +Devin Booker"


@pytest.fixture(autouse=True)
def _commissioner(monkeypatch):
    monkeypatch.setattr(data_loader, "COMMISSIONER", "Nick")
    monkeypatch.setattr(ae, "snapshot", lambda base, now: {"week": 3, "lines": None, "title_odds": None})


def queue(w, rows, text, states=(), queued_at=None, **kw):
    row = ml.make_queue(w, text, rows, list(states), queued_at=queued_at, entered_by="test", **kw)
    rows.append(row)
    return row


def refused(w, rows, text, *bits, queued_at=None):
    with pytest.raises(ml.EntryRefused) as e:
        ml.make_queue(w, text, rows, [], queued_at=queued_at)
    for b in bits:
        assert b in str(e.value), str(e.value)
    return str(e.value)


def _base(tmp_path):
    b = tmp_path / "lg"
    for d in ("config", "data", "output"):
        (b / d).mkdir(parents=True, exist_ok=True)
    return b


def _world(monkeypatch, now, **kw):
    w = make_world(now=now, **kw)
    monkeypatch.setattr(ml.World, "from_base", classmethod(lambda cls, base=".", now=None, data=None: w))
    return w


# =============================================================================
# the grammar
# =============================================================================

@pytest.mark.parametrize("text,move,backup", [
    ("Nick queue: +Bane -Pat Nick01", {"add": ["Bane"], "drop": ["Pat Nick01"]}, None),
    ("Nick queue: +Bane -Pat Nick01; if gone: +Booker", {"add": ["Bane"], "drop": ["Pat Nick01"]}, "Booker"),
    ("nick QUEUE: +Bane IL+Edwards ;  IF GONE:+Booker", {"add": ["Bane"], "il_place": ["Edwards"]}, "Booker"),
    ("Nick queue: -Pat Nick01", {"drop": ["Pat Nick01"]}, None),
    ("Nick queue: IL-Banchero -Pat Nick02", {"il_activate": ["Banchero"], "drop": ["Pat Nick02"]}, None),
    ("Nick queue: +Kawhi Leonard to IL", {"add_il": ["Kawhi Leonard"]}, None),
])
def test_every_queue_form_parses(text, move, backup):
    q = ml.parse_queue(text, ["Nick", "Hayden", "Garrett", "Benton"])
    assert q["kind"] == "queue" and q["manager"] == "Nick" and q["backup"] == backup
    for k in ("add", "drop", "il_place", "il_activate"):
        assert q["move"][k] == move.get(k, [])
    assert q["move"].get("add_il", []) == move.get("add_il", [])


def test_the_cancel_form_and_the_round_trip_through_the_phone_forms():
    m = ["Nick", "Hayden", "Garrett", "Benton"]
    assert ml.parse_queue("nick queue cancel: q3", m) == {"kind": "queue_cancel", "manager": "Nick", "q": 3}
    for t in ("Nick queue: +Desmond Bane -Pat Nick01; if gone: +Devin Booker", "Nick queue: +Kawhi Leonard to IL",
              "Nick queue: -Pat Nick01 IL+Anthony Edwards", "Nick queue cancel: Q3"):
        p = pe.parse_title(t, m)
        assert p["kind"] == "queue" and pe.format_title(p) == t
    assert any("queue" in f for f in pe.FORMS)


@pytest.mark.parametrize("text,bit", [
    ("Nick queue: +Bane; if gone: +Booker; if gone: +Bridges", "one backup per queued move"),
    ("Nick queue: +Bane; if gone: -Booker", "a backup is one add"),
    ("Nick queue: +Bane; if gone: +Booker -Pat Nick01", "a backup is one add"),
    ("Nick queue: +Kawhi Leonard to IL; if gone: +Booker", "takes no backup"),
    ("Nick queue: -Pat Nick01; if gone: +Booker", "this move adds nobody"),
    ("Nick queue: +Bane; Booker", "after ';'"),
    ("Nick queue: +Bane; if gone: +Bane", "named twice"),
    ("Nick queue cancel: three", "not a queued move's id"),
])
def test_a_malformed_queue_refuses_with_the_reason(text, bit):
    with pytest.raises(ml.EntryRefused, match=re.escape(bit)):
        ml.parse_queue(text, ["Nick", "Hayden", "Garrett", "Benton"])


def test_only_the_commissioner_queues():
    w = make_world(now=SAT)
    why = refused(w, [], "Hayden queue: +Desmond Bane -Pat Hayden01", "only the commissioner (Nick)",
                  "Hayden's window moves are made in Yahoo")
    assert "Hayden move:" in why
    w.commissioner = "Hayden"                                   # the config decides, never a default
    assert queue(w, [], "Hayden queue: +Desmond Bane -Pat Hayden01")["parsed"]["manager"] == "Hayden"
    w.commissioner = None
    data_loader.COMMISSIONER = None
    with pytest.raises(ml.LedgerError, match="names no commissioner"):
        ml.make_queue(w, Q1, [], [])


# =============================================================================
# the checks at queue time
# =============================================================================

def test_a_queued_move_is_checked_for_the_next_window_with_full_names():
    w = make_world(now=SAT)
    r = queue(w, [], Q1)
    assert r["row"] == "queue" and r["q"] == 1 and r["window_week"] == 4 == r["budget_week"]
    assert r["window"] == "2026-11-09" and r["backup"] == "Devin Booker"
    assert r["text"] == "Nick queue: +Desmond Bane -Pat Nick01; if gone: +Devin Booker"
    assert any("week 4 adds (the window's week, rule 6)" in c for c in r["checks"])
    assert any(c.startswith("backup +Devin Booker:") for c in r["checks"])


def test_it_uses_the_window_weeks_budget_not_the_queue_weeks():
    # Sunday of week 3: Nick's week-3 adds are all used, and the queue still goes (it uses week 4's)
    sun = at("2026-11-08", 21, 0)
    w = make_world(now=sun, yahoo={3: {"Nick": ["Pat X1", "Pat X2", "Pat X3"]}})
    assert queue(w, [], "Nick queue: +Desmond Bane -Pat Nick01")["budget_week"] == 4
    # week 4's adds are what count: three already there refuse it, in the window week's words
    w = make_world(now=sun, yahoo={4: {"Nick": ["Pat X1", "Pat X2", "Pat X3"]}})
    refused(w, [], "Nick queue: +Desmond Bane -Pat Nick01", "has used 3 of 3 adds in week 4",
            "uses week 4's adds (rule 6)")


def test_his_other_queued_adds_count_and_a_player_is_queued_once():
    w = make_world(now=SAT)
    rows = []
    queue(w, rows, "Nick queue: +Desmond Bane -Pat Nick01")
    queue(w, rows, "Nick queue: +Anthony Black -Pat Nick02")
    refused(w, rows, "Nick queue: +Desmond Bane -Pat Nick03", "Desmond Bane is already in Nick's queue", "(Q1)")
    queue(w, rows, "Nick queue: +Leaky Black -Pat Nick03")
    refused(w, rows, "Nick queue: +Miles Bridges -Pat Nick04", "has used 3 of 3 adds in week 4",
            "Desmond Bane (queued Q1)")
    # a drop already in his queue can't be dropped again
    refused(w, rows[:1], "Nick queue: -Pat Nick01", "Pat Nick01 is not on Nick's roster")


def test_a_player_reserved_by_a_chat_claim_is_refused_and_a_queue_reserves_nobody():
    w = make_world(now=SAT)
    rows = []
    enter(w, rows, "Hayden move: +Desmond Bane -Pat Hayden01")
    refused(w, rows, "Nick queue: +Desmond Bane -Pat Nick01", "Desmond Bane is reserved: Hayden claimed him")
    refused(w, rows, "Nick queue: +Anthony Black -Pat Nick01; if gone: +Desmond Bane",
            "its backup +Desmond Bane:", "reserved")
    # Nick's queued add reserves nobody: Hayden may still claim the player in the chat
    queue(w, rows, "Nick queue: +Anthony Black -Pat Nick01")
    assert enter(w, rows, "Hayden move: +Anthony Black -Pat Hayden02")["id"] == 2
    # and the queue is no chat entry: not in entries(), the pool or anybody's budget
    assert [e["id"] for e in ml.entries(rows)] == [1, 2]
    assert ml.budget_claims(ml.entries(rows)) == [
        {"manager": "Hayden", "player": "Desmond Bane", "window": "2026-11-09", "claim_week": 3, "entry": 1},
        {"manager": "Hayden", "player": "Anthony Black", "window": "2026-11-09", "claim_week": 3, "entry": 2}]


def test_a_chat_claim_in_the_window_week_counts_his_queued_adds():
    w = make_world(now=SAT)
    rows = []
    for t in ("+Desmond Bane -Pat Nick01", "+Anthony Black -Pat Nick02", "+Leaky Black -Pat Nick03"):
        queue(w, rows, f"Nick queue: {t}")
    w.now = at("2026-11-09", 0, 0)          # Mon 12:00 AM: week 4, its window not open yet
    with pytest.raises(ml.EntryRefused, match=r"has used 3 of 3 adds in week 4 .*queued Q1"):
        ml.make_entry(w, "Nick move: +Miles Bridges -Pat Nick04", rows, [])
    # Hayden's claims never count Nick's queue
    assert ml.make_entry(w, "Hayden move: +Miles Bridges -Pat Hayden01", rows, [])["claim_week"] == 4


def test_the_roster_after_the_window_and_il_at_queue_time():
    w = make_world(now=SAT)
    refused(w, [], "Nick queue: +Desmond Bane", "Nick's roster is full")
    r = queue(w, [], "Nick queue: -Pat Nick01 IL+Anthony Edwards")
    assert any("IL+Anthony Edwards: tagged O now" in c and "checked again" in c for c in r["checks"])


def test_it_is_queued_only_before_its_window_opens_and_cancelled_only_then():
    w = make_world(now=SAT)
    rows = []
    queue(w, rows, Q1)
    w.now = at("2026-11-09", 0, 1)                         # 12:01 AM: the week 4 window is open
    # a queue made now is for the next window (week 5)
    assert queue(w, rows, "Nick queue: +Miles Bridges -Pat Nick02")["window_week"] == 5
    # a receipt confirmed before 12:01 and applied after it is too late
    refused(w, rows, "Nick queue: +Anthony Black -Pat Nick03", "window opened at 12:01 AM",
            queued_at=at("2026-11-08", 23, 59))
    refused(w, rows, "Nick queue cancel: Q1", "Q1's window (Mon 11-09) opened at 12:01 AM")
    w.now = SAT
    c = ml.make_queue(w, "Nick queue cancel: Q2", rows, [])
    assert c == {"row": "queue_cancel", "q": 2, "text": "Nick queue cancel: Q2", "by": "Nick",
                 "on": SAT.isoformat(timespec="seconds")}
    rows.append(c)
    refused(w, rows, "Nick queue cancel: Q2", "Q2 is already cancelled")
    refused(w, rows, "Nick queue cancel: Q9", "there is no queued move Q9")
    assert [r["q"] for r in ml.pending_queue(rows)] == [1]


def test_the_rows_validate_and_only_add_queue_writes_them(tmp_path, monkeypatch):
    b = _base(tmp_path)
    w = _world(monkeypatch, SAT)
    r = ml.add_queue(b, Q1, now=SAT, world=w, issue=41)
    assert ml.read_rows(b) == [r] and r["issue"] == 41
    with pytest.raises(ml.EntryRefused, match="issue #41 is already applied"):
        ml.add_queue(b, "Nick queue: +Anthony Black -Pat Nick02", now=SAT, world=w, issue=41)
    c = ml.add_queue(b, "Nick queue cancel: Q1", now=SAT, world=w, gm="K7Q2")
    assert ml.read_rows(b)[-1] == c and c["gm"] == "K7Q2"
    bad = json.loads((b / ml.LEDGER_FILE).read_text(encoding="utf-8"))
    bad["rows"].append(dict(r, q=3))
    with pytest.raises(ml.LedgerError, match="expected Q2"):
        ml._validate_entry_rows(bad["rows"], "x")
    bad["rows"][-1] = dict(r, q=2, budget_week=3)
    with pytest.raises(ml.LedgerError, match="window week 4"):
        ml._validate_entry_rows(bad["rows"], "x")
    bad["rows"][-1] = {"row": "queue_cancel", "q": 1, "by": "x", "on": "y", "text": "z"}
    with pytest.raises(ml.LedgerError, match="cancelled twice"):
        ml._validate_entry_rows(bad["rows"], "x")


# =============================================================================
# at the window: the checklist
# =============================================================================

def _queued(*texts, now=SAT):
    w = make_world(now=now)
    rows = []
    for t in texts:
        queue(w, rows, t)
    return rows


def test_before_the_window_opens_the_queue_is_in_no_checklist():
    rows = _queued(Q1)
    cl = ml.checklist(make_world(now=at("2026-11-09", 0, 0)), rows, [], 4)
    assert cl["lines"] == [] and cl["queue"] is None


def test_at_the_window_it_joins_the_checklist_first_in_each_phase_with_its_backup():
    w = make_world(now=SAT)
    rows = []
    enter(w, rows, "Hayden move: +Kawhi Leonard -Pat Hayden02")
    queue(w, rows, Q1)
    cl = ml.checklist(make_world(now=WINDOW, il_week=4), rows, [], 4)
    got = [(x["n"], x["team"], x["phase"], x["player"], x.get("queue"), x.get("backup_for")) for x in cl["lines"]]
    assert got == [(1, "Nick", "drop", "Pat Nick01", 1, None), (2, "Hayden", "drop", "Pat Hayden02", None, None),
                   (3, "Nick", "add", "Desmond Bane", 1, None), (4, "Nick", "add", "Devin Booker", 1, 3),
                   (5, "Hayden", "add", "Kawhi Leonard", None, None)]
    assert cl["lines"][2]["text"] == "Nick: add Desmond Bane (queued Q1)"
    assert "only if line 3's add of Desmond Bane can't be made" in cl["lines"][3]["text"]
    assert cl["queue"]["accepted"] == [{"q": 1, "label": "Q1", "text": Q1.replace("Bane", "Desmond Bane")
                                        .replace("Desmond Desmond", "Desmond").replace("Booker", "Devin Booker")
                                        .replace("Devin Devin", "Devin"), "used": "primary",
                                        "backup": "Devin Booker", "primary_refused": None}]
    yb.check_lines(cl["lines"])                                # the bot's own order check passes
    assert "queued Q1" in "\n".join(ml.format_checklist(cl))


def test_a_primary_refused_at_the_window_runs_its_backup_and_never_both():
    rows = _queued(Q1)
    w = make_world(now=WINDOW, il_week=4)
    w.rosters["Garrett"].append("Desmond Bane")                # Garrett added him in Yahoo at 12:02
    cl = ml.checklist(w, rows, [], 4)
    assert [(x["phase"], x["player"]) for x in cl["lines"]] == [("drop", "Pat Nick01"), ("add", "Devin Booker")]
    assert cl["lines"][1]["text"] == "Nick: add Devin Booker (queued Q1, its backup)"
    a = cl["queue"]["accepted"][0]
    assert a["used"] == "backup" and a["backup"] is None and "on Garrett's roster" in a["primary_refused"]


def test_both_refused_stops_the_whole_queued_move_in_the_ledgers_words():
    rows = _queued(Q1)
    w = make_world(now=WINDOW, il_week=4)
    w.rosters["Garrett"] += ["Desmond Bane", "Devin Booker"]
    cl = ml.checklist(w, rows, [], 4)
    assert cl["lines"] == []                                   # not even its drop
    s = cl["queue"]["stopped"][0]
    assert s["label"] == "Q1" and s["team"] == "Nick"
    assert "Desmond Bane is on Garrett's roster" in s["reason"] and "its backup +Devin Booker: Devin Booker is on " \
        "Garrett's roster" in s["reason"]
    assert any("QUEUED Q1 NOT MADE" in x for x in ml.format_checklist(cl))


def test_at_the_window_the_budget_and_a_later_chat_claim_are_checked_again():
    w = make_world(now=SAT)
    rows = []
    queue(w, rows, "Nick queue: +Desmond Bane -Pat Nick01; if gone: +Devin Booker")
    enter(w, rows, "Hayden move: +Desmond Bane -Pat Hayden01")     # claimed in the chat after Nick queued
    cl = ml.checklist(make_world(now=WINDOW, il_week=4), rows, [], 4)
    a = cl["queue"]["accepted"][0]
    assert a["used"] == "backup" and "reserved: Hayden claimed him" in a["primary_refused"]
    # three Yahoo adds in week 4 already (another window move of his): nothing left for the queue
    cl = ml.checklist(make_world(now=WINDOW, il_week=4, yahoo={4: {"Nick": ["A", "B", "C"]}}), rows[:1], [], 4)
    assert cl["lines"] == [] and "has used 3 of 3 adds in week 4" in cl["queue"]["stopped"][0]["reason"]


def test_at_the_window_il_is_the_tag_alone():
    rows = _queued("Nick queue: -Pat Nick01 IL+Anthony Edwards")
    cl = ml.checklist(make_world(now=WINDOW, il_week=4, tags={"Anthony Edwards": "P"}), rows, [], 4)
    assert cl["lines"] == [] and "only O or OFS may go into an IL slot" in cl["queue"]["stopped"][0]["reason"]


def test_a_cancelled_queue_is_never_made_and_a_made_one_is_not_made_twice():
    w = make_world(now=SAT)
    rows = []
    queue(w, rows, Q1)
    rows.append(ml.make_queue(w, "Nick queue cancel: Q1", rows, []))
    assert ml.checklist(make_world(now=WINDOW, il_week=4), rows, [], 4)["lines"] == []
    rows = _queued(Q1)
    tx = {"key": "t1", "league_day": "2026-11-09", "time": "2026-11-09T00:16:00-08:00", "players": [
        {"action": "add", "name": "Devin Booker", "to": {"manager": "Nick"}, "from": None}]}
    cl = ml.checklist(make_world(now=WINDOW, il_week=4, txs=[tx]), rows, [], 4)
    assert cl["lines"] == [] and cl["queue"]["made"] == [{"q": 1, "label": "Q1", "player": "Devin Booker"}]


# =============================================================================
# the bot: the backup at Yahoo, and the run
# =============================================================================

def Q(n, phase, player, pid, q=1, backup_for=None, team="Nick"):
    x = L(n, team, phase, player, pid)
    x.update(queue=q, entry=f"Q{q}")
    if backup_for is not None:
        x["backup_for"] = backup_for
    return x


def test_a_lost_race_on_a_queued_add_runs_its_backup_and_the_team_goes_on(tmp_path):
    y = FormYahoo()
    y.fa.discard("9001")
    y.rosters["Benton"]["9001"] = "BN"                         # Benton added him in Yahoo first
    b, page, _ = real_bot(tmp_path, y)
    res = run_lines([Q(1, "drop", "Tyler Brook", "1002"), Q(2, "add", "Free Agent One", "9001"),
                     Q(3, "add", "Free Agent Two", "9002", backup_for=2),
                     L(4, "Nick", "il_activate", "Dana Cole", "1003")], "on", y, b)
    assert statuses(res) == [(1, "applied"), (2, "stopped"), (3, "applied"), (4, "applied")]
    assert "a lost race" in res.lines[1].reason and "its backup runs in its place" in res.lines[1].reason
    assert "9002" in y.rosters["Nick"] and "9001" not in y.rosters["Nick"]
    assert [f for _, f in page.submits] == ["commishdropplayer", "commishaddplayer", "commisheditroster"]


def test_the_backup_is_unused_when_its_add_is_made_and_not_reached_when_its_add_was_not(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y)
    res = run_lines([Q(1, "drop", "Tyler Brook", "1002"), Q(2, "add", "Free Agent One", "9001"),
                     Q(3, "add", "Free Agent Two", "9002", backup_for=2)], "on", y, b)
    assert statuses(res) == [(1, "applied"), (2, "applied"), (3, yb.UNUSED)]
    assert res.lines[2].reason == "not needed: line 2's add was made" and "9002" in y.fa
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path / "b", y, date="2026-12-13")      # a form dated another day: the team stops
    res = run_lines([Q(1, "drop", "Tyler Brook", "1002"), Q(2, "add", "Free Agent One", "9001"),
                     Q(3, "add", "Free Agent Two", "9002", backup_for=2)], "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "not_reached"), (3, "not_reached")] and page.submits == []


def test_both_lost_and_a_chat_lines_lost_race_still_stops_its_team(tmp_path):
    y = FormYahoo()
    y.fa -= {"9001", "9002"}
    y.rosters["Benton"].update({"9001": "BN", "9002": "BN"})
    b, page, _ = real_bot(tmp_path, y)
    res = run_lines([Q(1, "add", "Free Agent One", "9001"), Q(2, "add", "Free Agent Two", "9002", backup_for=1),
                     L(3, "Nick", "il_activate", "Dana Cole", "1003")], "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "stopped"), (3, "applied")]
    assert "neither add was made" in res.lines[1].reason
    y = FormYahoo()
    y.fa.discard("9001")
    y.rosters["Benton"]["9001"] = "BN"
    b, page, _ = real_bot(tmp_path / "b", y)
    res = run_lines([L(1, "Nick", "add", "Free Agent One", "9001"), L(2, "Nick", "il_activate", "Dana Cole", "1003")],
                    "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "not_reached")]       # G3b, unchanged


def test_dry_run_walks_the_add_and_leaves_the_backup(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y, mode="dry_run")
    res = run_lines([Q(1, "add", "Free Agent One", "9001"), Q(2, "add", "Free Agent Two", "9002", backup_for=1)],
                    "dry_run", y, b)
    assert statuses(res) == [(1, "dry_run"), (2, yb.UNUSED)] and page.submits == []
    assert "walked to the submit (dry run)" in res.lines[1].reason
    y.fa.discard("9001")
    y.rosters["Benton"]["9001"] = "BN"
    b, page, _ = real_bot(tmp_path / "b", y, mode="dry_run")
    res = run_lines([Q(1, "add", "Free Agent One", "9001"), Q(2, "add", "Free Agent Two", "9002", backup_for=1)],
                    "dry_run", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "dry_run")] and page.submits == []


def test_a_queued_stash_stops_for_a_person_and_a_misplaced_backup_raises():
    with pytest.raises(ValueError, match="a backup must be an add following its own queued add"):
        yb.check_lines([Q(1, "add", "A", "1"), Q(2, "add", "B", "2", q=2, backup_for=1)])
    with pytest.raises(ValueError, match="a backup must be an add"):
        yb.check_lines([Q(1, "drop", "A", "1"), Q(2, "add", "B", "2", backup_for=1)])
    assert "add_il" in yb.PERSON_PHASES


def test_the_lost_race_is_marked_in_the_table_and_raised_before_any_submit():
    req = [st for st in yb.BOT_PAGES["actions"]["add"]["steps"] if st["do"] == "require"]
    assert len(req) == 1 and req[0]["race"] is True
    assert issubclass(yb.LostRace, yb.PageMismatch)
    assert not any(st.get("race") for a in ("drop", "il_place", "il_activate")
                   for st in yb.BOT_PAGES["actions"][a]["steps"])


def _cl_with_queue():
    rows = _queued(Q1)
    w = make_world(now=WINDOW, il_week=4)
    return ml.checklist(w, rows, [], 4)


def test_the_bot_run_takes_the_queue_with_the_checklist_once_on_the_window_day(tmp_path):
    from test_bot_apply import base as bot_base, go, checklist as bot_checklist, NOW
    lines = [dict(Q(1, "drop", "Tyler Brook", None), text="Nick: drop Tyler Brook (queued Q1)"),
             dict(Q(2, "add", "Free Agent One", None), text="Nick: add Free Agent One (queued Q1)"),
             dict(Q(3, "add", "Free Agent Two", None, backup_for=2), text="Nick: add Free Agent Two (Q1's backup)"),
             {"n": 4, "phase": "drop", "team": "Hayden", "player": "Lee Fox", "other": None, "entry": 7,
              "text": "Hayden: -Lee Fox"}]
    for x in lines:
        x.pop("player_id", None)
    cl = bot_checklist(lines)
    cl["queue"] = {"accepted": [], "made": [], "notes": [], "stopped": [
        {"q": 2, "label": "Q2", "team": "Nick", "text": "Nick queue: +X -Y", "reason": "refused at the 12-14 window: X is on Hayden's roster"}]}
    b = bot_base(tmp_path, cl, mode="dry_run")
    rec, page, y, launched = go(b)
    assert rec["status"] == "done" and [x["status"] for x in rec["lines"]] == ["dry_run", "dry_run", yb.UNUSED, "dry_run"]
    assert rec["lines"][1]["queue"] == 1 and rec["lines"][2]["backup_for"] == 2
    assert rec["queue_stopped"] == [{"label": "Q2", "text": "Nick queue: +X -Y",
                                     "reason": "refused at the 12-14 window: X is on Hayden's roster"}]
    body = ba.issue_body(rec, run_url="R", repo_url="U")
    assert "3. **backup not needed:** Nick: add Free Agent Two (Q1's backup) -- not needed" in body
    assert "- Q2 `Nick queue: +X -Y`: refused at the 12-14 window" in body
    # once: the result exists, so it isn't due again
    assert ba.due(b, now=NOW)["due"] is False


def test_on_a_lost_race_whose_backup_was_made_is_not_left_for_a_person():
    rec = {"mode": "on", "status": "done", "week": 8, "window": "2026-12-14", "lines": [
        {"n": 1, "team": "Nick", "phase": "add", "player": "A", "entry": "Q1", "status": "stopped", "queue": 1,
         "reason": "a lost race: ...; its backup runs in its place", "screenshots": [], "text": "Nick: add A (queued Q1)"},
        {"n": 2, "team": "Nick", "phase": "add", "player": "B", "entry": "Q1", "status": "applied", "queue": 1,
         "backup_for": 1, "reason": "confirmed", "screenshots": [], "text": "Nick: add B (Q1's backup)"}]}
    body = ba.issue_body(rec, run_url="R", repo_url="U")
    assert "Still for a person" not in body


def test_the_real_config_has_a_commissioner_for_the_world():
    assert ml.commissioner() == "Nick"
    with pytest.raises(ml.LedgerError, match="names no commissioner"):
        ml.commissioner({"roster_moves": {}})


# =============================================================================
# the phone entry
# =============================================================================

def test_the_phone_entry_queues_and_cancels_through_add_queue(tmp_path, monkeypatch):
    b = _base(tmp_path)
    _world(monkeypatch, SAT)
    res = ae.apply_one(b, Q1, 52, SAT, SAT)
    assert res["verdict"] == "applied" and res["facts_only"] is True and res["queue"] is True
    assert res["cause"] == "commissioner's entry #52" and "Bane" not in res["cause"]
    assert "queued move Q1" in res["comment"] and "Mon 11-09 window" in res["comment"]
    assert "Nick queue cancel: Q1" in res["comment"]
    assert ae.applied_as(b, 52) == "queued move Q1"
    res = ae.apply_one(b, "Nick queue cancel: Q1", 53, SAT, SAT)
    assert res["verdict"] == "applied" and "Q1 is cancelled" in res["comment"]
    res = ae.apply_one(b, "Hayden queue: +Anthony Black -Pat Hayden01", 54, SAT, SAT)
    assert res["verdict"] == "refused" and "only the commissioner (Nick)" in res["comment"]
    assert ae.QUEUE_OK.startswith("No prices change")


# =============================================================================
# the GM tool's engine side
# =============================================================================

def _receipt(text, manager="Nick", t=None, code="K7Q2", mid=ID, kind="queue"):
    return {"id": mid, "code": code, "manager": manager, "kind": kind, "text": text,
            "confirmed_at": (t or SAT).isoformat(), "post_body": None}


def test_the_gm_check_is_make_queue_and_writes_nothing(tmp_path, monkeypatch):
    b = _base(tmp_path)
    w = _world(monkeypatch, SAT)
    c = gmm.check(b, "Nick", "Nick queue: +Bane -Pat Nick01; if gone: +Booker", [], now=SAT, world=w)
    assert c["verdict"] == "ok" and c["kind"] == "queue" and c["text"] == Q1.replace("+Bane", "+Desmond Bane") \
        .replace("+Booker", "+Devin Booker")
    assert c["adds_left"] == 2 and c["post_body"] == "Nick: queued window move" and "Bane" not in c["post_body"]
    assert "the bot makes it at the Mon 11-09 window" in c["when"] and "cancellable until it opens" in c["when"]
    assert set(c["players"]) == {"Desmond Bane", "Pat Nick01", "Devin Booker"}
    assert c["valid_until"] == "2026-11-07T12:15:00-08:00"
    assert list(b.rglob("*.json")) == []
    # another manager's: the commissioner's only, in the ledger's words
    c = gmm.check(b, "Hayden", "Hayden queue: +Bane -Pat Hayden01", [], now=SAT, world=w)
    assert c["verdict"] == "refused" and "only the commissioner (Nick)" in c["reason"]
    # a forged text for another team: refused before any check
    c = gmm.check(b, "Hayden", "Nick queue: +Bane -Pat Nick01", [], now=SAT, world=w)
    assert c["verdict"] == "refused" and "a manager moves only his own team" in c["reason"]
    # his pending queue receipts count: a second queue of the same player is refused
    c = gmm.check(b, "Nick", "Nick queue: +Bane -Pat Nick02", [_receipt(Q1)], now=SAT, world=w)
    assert c["verdict"] == "refused" and "already in Nick's queue" in c["reason"]
    # the card's expiry never passes the window's opening
    late = at("2026-11-08", 23, 55)
    w.now = late
    c = gmm.check(b, "Nick", Q1, [], now=late, world=w)
    assert c["valid_until"] == "2026-11-09T00:01:00-08:00"


def test_the_apply_writes_the_queue_row_for_the_commissioner_only(tmp_path, monkeypatch):
    b = _base(tmp_path)
    w = _world(monkeypatch, SAT)
    a = gmm.apply_receipt(b, _receipt(Q1), SAT)
    assert a["verdict"] == "applied" and a["entry_id"] == 1 and a["queue"] is True
    r = ml.read_rows(b)[0]
    assert r["row"] == "queue" and r["gm"] == "K7Q2" and r["queued_at"] == SAT.isoformat(timespec="seconds")
    assert gmm.apply_receipt(b, _receipt(Q1), SAT)["verdict"] == "already"
    h = gmm.apply_receipt(b, _receipt("Hayden queue: +Anthony Black -Pat Hayden01", manager="Hayden", code="AAAA"), SAT)
    assert h["verdict"] == "needs_nick" and "only the commissioner queues" in h["reason"]
    assert len(ml.read_rows(b)) == 1
    # confirmed Sunday 11:59 PM, applied after 12:01 AM: the window opened: refused, nothing written
    w.now = at("2026-11-09", 0, 3)
    late = gmm.apply_receipt(b, _receipt("Nick queue: +Anthony Black -Pat Nick02", t=at("2026-11-08", 23, 59),
                                         code="BBBB"), w.now)
    assert late["verdict"] == "refused" and "window opened at 12:01 AM" in late["reason"]
    assert len(ml.read_rows(b)) == 1
    # a move receipt never carries a queue, nor a queue receipt a move
    m = gmm.apply_receipt(b, _receipt(Q1, kind="move", code="CCCC"), SAT)
    assert m["verdict"] == "needs_nick" and "disagree" in m["reason"]
    q = gmm.apply_receipt(b, _receipt("Nick move: +Anthony Black -Pat Nick02", code="DDDD"), SAT)
    assert q["verdict"] == "needs_nick" and "disagree" in q["reason"]


def test_finish_opens_no_issue_but_needs_nick_and_never_the_move(monkeypatch):
    calls, logs = [], []
    monkeypatch.setattr(gmm, "_github", lambda method, path, token, body=None, ok=(200, 201):
                        calls.append((method, path, body)) or (201, {"number": 61} if method == "POST" else []))
    monkeypatch.setattr(gmm, "_worker", lambda method, url, token, path, body=None: calls.append(("W", path, body)) or {})
    acts = [{"job": ID, "code": "K7Q2", "manager": "Nick", "kind": "queue", "verdict": "applied",
             "at": SAT.isoformat(), "post": "Nick: queued window move · GM #K7Q2 · 12:00 PM", "entry_id": 1},
            {"job": ID, "code": "BBBB", "manager": "Nick", "kind": "queue", "verdict": "refused", "at": SAT.isoformat(),
             "post": "Nick: queued window move · GM #BBBB · 12:00 PM", "reason": "the window opened"},
            {"job": ID, "code": "AAAA", "manager": "Hayden", "kind": "queue", "verdict": "needs_nick",
             "at": SAT.isoformat(), "post": "Hayden: queued window move · GM #AAAA · 12:00 PM",
             "reason": "only the commissioner queues window moves"}]
    gmm.finish(acts, "success", repo="o/r", gh_token="t", url="https://w", token="u", log=logs.append)
    made = [c for c in calls if c[0] == "POST" and c[1].endswith("/issues")]
    assert len(made) == 1 and made[0][2]["title"] == "NEEDS NICK: Hayden: queued window move · GM #AAAA · 12:00 PM"
    verdicts = [c[2]["verdict"] for c in calls if c[0] == "W"]
    assert verdicts == ["applied", "refused", "needs_nick"]
    assert logs == ["GM #K7Q2: queued", "GM #BBBB: not queued", "GM #AAAA: needs Nick, issue #61"]


def test_apply_entry_applies_a_queue_receipt_as_private_and_facts_only(tmp_path, monkeypatch):
    b = _base(tmp_path)
    _world(monkeypatch, SAT)
    monkeypatch.setattr(ae, "gm_receipts", lambda job=None, log=print: [_receipt(Q1)])
    out = tmp_path / "out"
    gh = tmp_path / "gh.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh))
    ae.main(["--base-path", str(b), "apply", "--out-dir", str(out), "--now", SAT.isoformat(), "--gm"])
    assert (out / "cause.txt").read_text(encoding="utf-8").strip() == "GM queue #K7Q2"
    assert "facts_only=true" in gh.read_text(encoding="utf-8")
    assert json.loads((out / "gm_actions.json").read_text(encoding="utf-8"))[0]["verdict"] == "applied"


def test_his_queue_reaches_only_his_block_through_the_journal_push(tmp_path, monkeypatch):
    b = _base(tmp_path)
    _world(monkeypatch, SAT)
    ml.add_queue(b, Q1, now=SAT)
    pl = gs.journal_payload(b, now=at("2026-11-08", 9, 0))
    assert pl["queue"]["lines"] == ["Q1: +Desmond Bane -Pat Nick01; if gone: +Devin Booker (the Mon 11-09 window; "
                                    "queued Sat 11-07 12:00 PM)"]
    assert ml.queue_view(ml.read_rows(b), at("2026-11-09", 0, 5))[0].endswith("at the window today: the bot makes it "
                                                                            "after the nightly run)")
    assert ml.queue_view(ml.read_rows(b), at("2026-11-10", 9, 0)) == []
    # the snapshot every GM shares never reads the queue
    src = (ROOT / "modules" / "gm_snapshot.py").read_text(encoding="utf-8")
    body = (src.index("def journal_payload"), src.index("def push_journal"))
    assert all(body[0] <= m.start() < body[1] for m in re.finditer(r"queue_view|queue_rows|pending_queue", src))


def test_the_worker_holds_no_queue_rule():
    src = (WORKER / "src" / "queue.js").read_text(encoding="utf-8")
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("//"))
    code = re.sub(r"`[^`]*`|\"(?:[^\"\\\\]|\\\\.)*\"", '""', code)       # the tool's and the rules' words
    for word in ("roster", "budget", "adds_used", "window_week", "tag", "il_slot", "reserved", "PlayerIndex",
                 "free agent", "deadline", "add_budget"):
        assert word not in code, word
    idx = (WORKER / "src" / "index.js").read_text(encoding="utf-8")
    assert "kind NOT IN ('journal', 'queue', 'injury', 'status')" in idx   # never in any GM's pending list (ID1: nor a draft; V5: nor a status)
