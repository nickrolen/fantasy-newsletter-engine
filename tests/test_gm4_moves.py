"""GM4: moves through each manager's hub GM (claude/HANDOFF_GM4_MOVES_THROUGH_THE_GM_2026-12-07.md;
LEAGUE_RULES rule 17).

  - ONE DEFINITION: the dry-run check (gm_moves.check) refuses exactly what the apply
    (gm_moves.apply_receipt, through move_ledger.add / trade_block.apply) refuses, in the same
    words, on every refusal kind: not a free agent, reserved (by an entry, and by a pending GM
    receipt), no adds left, no open IL slot, not IL-eligible, the window, the trade deadline;
  - the check writes nothing; the apply's claimed_at is the RECEIPT's time, and the claim week
    follows from it (a Sunday 11:58 PM receipt counts in that week, rule 7);
  - authorization (invariant 12's second door): a receipt for another manager's team, a trade,
    an injury entry or a malformed receipt is refused; a forged job id applies nothing; Nick's
    issue path is unchanged beside it;
  - Nick's issue: its title is the post, its body the receipt, the entry, the claim week; NEEDS
    NICK on a race with his own phone entry; dedupe by the receipt code; a failed commit leaves
    an applied receipt waiting;
  - the workflows: the check job is read-only; the move job's token scopes; no job puts a move's
    text in an input, an env value or a log line;
  - privacy: nothing the scripts print names a player.
The ledger worlds are test_move_ledger's (made up); nothing here touches league files.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

import apply_entry as ae                                 # noqa: E402
import ask                                               # noqa: E402
from modules import gm_moves as gmm                      # noqa: E402
from modules import move_ledger as ml                    # noqa: E402
from modules import phone_entries as pe                  # noqa: E402
from modules import trade_block as tb                    # noqa: E402
from test_move_ledger import make_world, at              # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
WF = ROOT / "deploy" / "state-repo" / ".github" / "workflows"
WORKER = ROOT / "deploy" / "gm-worker"
ID = "AbCdEfGhIjKlMnOpQrStUv"            # 22 base64url characters
ID2 = "ZyXwVuTsRqPoNmLkJiHgFe"


@pytest.fixture(autouse=True)
def _no_snapshot(monkeypatch):
    monkeypatch.setattr(ae, "snapshot", lambda base, now: {"week": 3, "lines": None, "title_odds": None})


def _base(tmp_path):
    b = tmp_path / "lg"
    for d in ("config", "data", "output"):
        (b / d).mkdir(parents=True, exist_ok=True)
    return b


def _world(monkeypatch, now, **kw):
    w = make_world(now=now, **kw)
    monkeypatch.setattr(ml.World, "from_base", classmethod(lambda cls, base=".", now=None, data=None: w))
    return w


def _ledger(base, w, *texts, when=None):
    """Entries already in the ledger (Nick's phone entries, say)."""
    for t in texts:
        ml.add(base, t, now=w.now, claimed_at=when or at("2026-11-03"), world=w)


def _receipt(text, manager, t, code="K7Q2", mid=ID, kind="move", post_body=None):
    return {"id": mid, "code": code, "manager": manager, "kind": kind, "text": text,
            "confirmed_at": t.isoformat(), "post_body": post_body}


def _same_refusal(base, w, manager, text, now, pending=(), *bits):
    """The check refuses; the apply of the same move, confirmed at the same time, refuses in the same words."""
    before = sorted(p.name for p in base.rglob("*"))
    c = gmm.check(base, manager, text, list(pending), now=now, world=w)
    assert c["verdict"] == "refused", c
    assert sorted(p.name for p in base.rglob("*")) == before                 # the check wrote nothing
    a = gmm.apply_receipt(base, _receipt(text, manager, now), now)
    assert a["verdict"] == "needs_nick", a
    assert a["reason"] == c["reason"], (a["reason"], c["reason"])
    for b in bits:
        assert b in c["reason"], c["reason"]
    return c["reason"]


# =============================================================================
# one definition
# =============================================================================

def test_the_code_alphabet_is_one_definition_with_the_workers():
    assert gmm.CODE_RE.pattern == ml.GM_CODE_RE.pattern
    js = (WORKER / "src" / "moves.js").read_text(encoding="utf-8")
    alpha = re.search(r'CODE_ALPHABET = "([A-Z0-9]+)"', js)[1]
    assert f"^[{alpha}]{{4}}$" == gmm.CODE_RE.pattern
    assert not set("01OIL") & set(alpha)


def test_the_check_and_the_apply_call_the_ledgers_own_checks():
    import inspect
    chk, app = inspect.getsource(gmm.check), inspect.getsource(gmm.apply_receipt)
    assert "ml.make_entry(" in chk and "dry_run=True" in chk                   # the dry run
    assert "ml.add(" in app and "tb.apply(" in app                            # the apply
    assert "make_entry(world, text, rows, states, claimed_at=claimed_at" in inspect.getsource(ml.add)
    # no league rule in the Worker: it never reads a roster, a budget, a tag, a window or an IL slot
    src = (WORKER / "src" / "moves.js").read_text(encoding="utf-8") + (WORKER / "src" / "index.js").read_text(encoding="utf-8")
    for word in ("adds_used", "add_budget_week", "weekly_add_budget", "il_eligible", "eligible_tags", "window_close",
                 "ROSTERS.json", "trade_deadline", "resolve_name", "PlayerIndex", "active_spots", "il_slots"):
        assert word not in src, word


def test_a_good_claim_checks_ok_and_writes_nothing(tmp_path, monkeypatch):
    base = _base(tmp_path)
    w = _world(monkeypatch, at("2026-11-05", 14, 14))
    before = sorted(p.name for p in base.rglob("*"))
    c = gmm.check(base, "Nick", "Nick move: +Bane -Pat Nick01", [], now=w.now, world=w)
    assert c["verdict"] == "ok", c
    assert sorted(p.name for p in base.rglob("*")) == before
    assert c["text"] == "Nick move: +Desmond Bane -Pat Nick01"                 # names resolved, written in full
    assert (c["claim_week"], c["window_week"], c["joins"]) == (3, 4, "2026-11-09")
    assert c["adds"] == ["Desmond Bane"] and c["adds_left"] == 2
    assert c["when"] == "joins Mon 11-09 · uses your week-3 add (2 left)"
    assert c["post_body"] == "Nick: +Desmond Bane -Pat Nick01 (claim, joins Mon 11-09)"
    assert set(c["players"]) == {"Desmond Bane", "Pat Nick01"}
    assert c["valid_until"] == "2026-11-05T14:29:00-08:00"                    # 15 minutes


def test_a_card_expires_at_the_weeks_end_so_a_sunday_check_never_crosses_into_the_next_week(tmp_path, monkeypatch):
    base = _base(tmp_path)
    w = _world(monkeypatch, at("2026-11-08", 23, 55))
    c = gmm.check(base, "Nick", "Nick move: +Desmond Bane -Pat Nick01", [], now=w.now, world=w)
    assert c["claim_week"] == 3 and c["valid_until"] == "2026-11-09T00:00:00-08:00"


def test_an_il_plan_with_no_add(tmp_path, monkeypatch):
    base = _base(tmp_path)
    w = _world(monkeypatch, at("2026-11-05"))
    c = gmm.check(base, "Nick", "Nick move: IL-Paolo Banchero -Pat Nick02", [], now=w.now, world=w)
    assert c["verdict"] == "ok", c
    assert c["adds"] == [] and c["adds_left"] is None
    assert c["when"] == "at the Mon 11-09 window · no add used"
    assert c["post_body"] == "Nick: -Pat Nick02 IL-Paolo Banchero (at the Mon 11-09 window)"


@pytest.mark.parametrize("case", ["not a free agent", "reserved by an entry", "no adds left", "no open IL slot",
                                  "not IL-eligible", "the window"])
def test_the_dry_run_refuses_exactly_what_the_apply_refuses(tmp_path, monkeypatch, case):
    base = _base(tmp_path)
    now = at("2026-11-23") if case == "the window" else at("2026-11-05", 14, 14)
    # Kawhi out weeks 3-4 under an injury entry: a stash's rule 2 passes, so the slot itself decides
    w = _world(monkeypatch, now, overrides=[{"player_name": "Kawhi Leonard", "nba_team": "LAC", "out_weeks": [3, 4],
                                             "return_week": 5, "return_date": "2026-11-18"}])
    if case == "not a free agent":
        _same_refusal(base, w, "Nick", "Nick move: +Pat Hayden01 -Pat Nick01", now, (), "on Hayden's roster")
    elif case == "reserved by an entry":
        _ledger(base, w, "Garrett move: +Desmond Bane -Pat Garrett01")
        _same_refusal(base, w, "Nick", "Nick move: +Desmond Bane -Pat Nick01", now, (), "reserved: Garrett claimed him")
    elif case == "no adds left":
        _ledger(base, w, "Nick move: +Anthony Black -Pat Nick01", "Nick move: +Leaky Black -Pat Nick02",
                "Nick move: +Devin Booker -Pat Nick03")
        _same_refusal(base, w, "Nick", "Nick move: +Miles Bridges -Pat Nick04", now, (), "has used 3 of 3 adds in week 3")
    elif case == "no open IL slot":
        # Hayden's two IL slots are full: a stash needs an open one
        _same_refusal(base, w, "Hayden", "Hayden move: +Kawhi Leonard to IL", now, (), "IL slots are full at the 11-09 window")
    elif case == "not IL-eligible":
        _same_refusal(base, w, "Nick", "Nick move: +Desmond Bane IL+Pat Nick01", now, (), "Pat Nick01 is tagged healthy")
    else:
        _same_refusal(base, w, "Nick", "Nick move: +Desmond Bane -Pat Nick01", now, (), "after the last fantasy week")


def test_a_pending_gm_receipt_reserves_its_player_in_the_check_in_the_ledgers_words(tmp_path, monkeypatch):
    base = _base(tmp_path)
    w = _world(monkeypatch, at("2026-11-05", 14, 30))
    pending = [_receipt("Garrett move: +Desmond Bane -Pat Garrett01", "Garrett", at("2026-11-05", 14, 14))]
    c = gmm.check(base, "Nick", "Nick move: +Desmond Bane -Pat Nick01", pending, now=w.now, world=w)
    assert c == {"verdict": "refused",
                 "reason": "Desmond Bane was claimed by Garrett at 2:14 PM on Thu 11-05 (GM #K7Q2; rule 10)"}
    # and once that receipt is applied, the apply of the later one refuses in the same words
    gmm.apply_receipt(base, pending[0], w.now)
    a = gmm.apply_receipt(base, _receipt("Nick move: +Desmond Bane -Pat Nick01", "Nick", w.now, code="P9X3", mid=ID2), w.now)
    assert a["verdict"] == "needs_nick" and a["reason"] == c["reason"]


def test_a_pending_receipt_already_in_the_ledger_or_refused_is_skipped(tmp_path, monkeypatch):
    base = _base(tmp_path)
    w = _world(monkeypatch, at("2026-11-05", 15))
    r1 = _receipt("Garrett move: +Anthony Black -Pat Garrett01", "Garrett", at("2026-11-05", 14), code="AAAA")
    gmm.apply_receipt(base, r1, w.now)                                     # in the ledger now
    r2 = _receipt("Benton move: +Pat Hayden01", "Benton", at("2026-11-05", 14, 5), code="BBBB", mid=ID2)   # refused
    c = gmm.check(base, "Nick", "Nick move: +Desmond Bane -Pat Nick01", [r1, r2], now=w.now, world=w)
    assert c["verdict"] == "ok" and c["pending_seen"] == [] and c["pending_skipped"] == ["BBBB"]


def test_the_trade_deadline_refuses_a_block_change_in_both(tmp_path, monkeypatch):
    b = tmp_path / "lg"
    (b / "config").mkdir(parents=True)
    (b / "output").mkdir()
    (b / "config" / "ROSTERS.json").write_text(json.dumps({"rosters": {
        "Nick": ["Coby White"], "Hayden": ["Jayson Tatum"], "Benton": ["Klay Thompson"], "Garrett": ["Tyler Herro"]}}))
    now = datetime(2027, 3, 5, 12, 0, tzinfo=LA)
    c = gmm.check(b, "Hayden", "Block: Hayden on the block Jayson Tatum", [], now=now)
    a = gmm.apply_receipt(b, _receipt("Block: Hayden on the block Jayson Tatum", "Hayden", now, kind="block"), now)
    assert c["verdict"] == "refused" and "trade deadline has passed" in c["reason"]
    assert a["verdict"] == "needs_nick" and a["reason"] == c["reason"]
    assert not (b / tb.PATH).exists()
    # before the deadline: ok, and applied as a Block: entry is (by "GM #<code>"), once
    now = datetime(2026, 12, 9, 12, 0, tzinfo=LA)
    c = gmm.check(b, "Hayden", "Block: Hayden on the block Tatum", [], now=now)
    assert c["verdict"] == "ok" and c["text"] == "Block: Hayden on the block Jayson Tatum" and c["adds"] == []
    assert not (b / tb.PATH).exists()                                          # the dry run wrote nothing
    r = _receipt(c["text"], "Hayden", now, kind="block")
    a = gmm.apply_receipt(b, r, now)
    assert a["verdict"] == "applied" and a["post"] == "Hayden: trade block: on the block Jayson Tatum (now) · GM #K7Q2 · 12:00 PM"
    assert tb.applied_gm(b, "K7Q2")["by"] == "GM #K7Q2"
    assert gmm.apply_receipt(b, r, now)["verdict"] == "already"


# =============================================================================
# the apply: the receipt's time, authorization
# =============================================================================

def test_the_apply_claims_at_the_receipts_time_and_a_sunday_1158_pm_receipt_counts_in_that_week(tmp_path, monkeypatch):
    base = _base(tmp_path)
    w = _world(monkeypatch, at("2026-11-09", 0, 3))                          # Monday, the run after midnight
    t = at("2026-11-08", 23, 58)
    a = gmm.apply_receipt(base, _receipt("Nick move: +Desmond Bane -Pat Nick01", "Nick", t), w.now)
    assert a["verdict"] == "applied", a
    row = ml.entries(ml.read_rows(base))[0]
    assert row["claimed_at"] == "2026-11-08T23:58:00-08:00" and row["claim_week"] == 3 and row["window_week"] == 4
    assert row["gm"] == "K7Q2" and row["entered_by"] == "GM #K7Q2 (Nick)"
    assert a["entry_id"] == 1 and a["adds_left"] == 2
    assert a["post"] == "Nick: +Desmond Bane -Pat Nick01 (claim, joins Mon 11-09) · GM #K7Q2 · 11:58 PM"
    # once: a second apply of the same receipt finds it
    again = gmm.apply_receipt(base, _receipt("Nick move: +Desmond Bane -Pat Nick01", "Nick", t), w.now)
    assert again["verdict"] == "already" and again["entry_id"] == 1
    assert len(ml.entries(ml.read_rows(base))) == 1
    # the hub's moves feed marks it with its receipt
    e = ml.entries(ml.read_rows(base))[0]
    assert ml.feed_item(e, "pending", t, date(2026, 11, 9))["note"].startswith("GM #K7Q2; week 3 budget")


def test_a_receipt_whose_window_closed_before_the_run_needs_nick(tmp_path, monkeypatch):
    base = _base(tmp_path)
    w = _world(monkeypatch, at("2026-11-09", 19, 0))                         # after the 6:55 PM close
    a = gmm.apply_receipt(base, _receipt("Nick move: +Desmond Bane -Pat Nick01", "Nick", at("2026-11-08", 23, 58)), w.now)
    assert a["verdict"] == "needs_nick" and "has closed" in a["reason"]
    assert ml.read_rows(base) == []


@pytest.mark.parametrize("receipt,why", [
    (_receipt("Garrett move: +Desmond Bane -Pat Garrett01", "Nick", at("2026-11-05")), "only his own team"),
    (_receipt("Block: Garrett on the block Pat Garrett01", "Nick", at("2026-11-05"), kind="block"), "only his own team"),
    (_receipt("Trade: Nick gets Pat Garrett01; Garrett gets Pat Nick01", "Nick", at("2026-11-05")), "trades go through"),
    (_receipt("Injury: Pat Nick01 knee, back 11/20", "Nick", at("2026-11-05")), "injury and rest entries are Nick's"),
    (_receipt("Nick move: +Desmond Bane -Pat Nick01", "Nick", at("2026-11-05"), code="KIL0"), "not a GM receipt"),
    (_receipt("Nick move: +Desmond Bane -Pat Nick01", "Nick", at("2026-11-05"), mid="short"), "not a GM receipt"),
    ({**_receipt("Nick move: +Desmond Bane -Pat Nick01", "Nick", at("2026-11-05")), "confirmed_at": "2026-11-05T12:00"},
     "not a GM receipt"),
    ({**_receipt("Nick move: +Desmond Bane -Pat Nick01", "Nick", at("2026-11-05")), "manager": "Bob"}, "not a GM receipt"),
])
def test_a_receipt_for_another_managers_team_or_not_a_move_is_refused_and_writes_nothing(tmp_path, monkeypatch,
                                                                                         receipt, why):
    base = _base(tmp_path)
    w = _world(monkeypatch, at("2026-11-05", 13))
    a = gmm.apply_receipt(base, receipt, w.now)
    assert a["verdict"] == "needs_nick" and why in a["reason"], a
    assert ml.read_rows(base) == [] and not (base / tb.PATH).exists()


def test_make_entry_takes_a_gm_code_only_on_a_move_and_only_once(tmp_path, monkeypatch):
    base = _base(tmp_path)
    w = _world(monkeypatch, at("2026-11-05"))
    with pytest.raises(ml.EntryRefused, match="not a GM receipt code"):
        ml.make_entry(w, "Nick move: +Desmond Bane -Pat Nick01", [], [], gm="k7q2")
    ml.add(base, "Nick move: +Desmond Bane -Pat Nick01", now=w.now, world=w, gm="K7Q2")
    with pytest.raises(ml.EntryRefused, match="already ledger entry 1"):
        ml.make_entry(w, "Nick move: +Anthony Black -Pat Nick02", ml.read_rows(base), [], gm="K7Q2")
    rows = ml.read_rows(base) + [dict(ml.read_rows(base)[0], id=2)]
    with pytest.raises(ml.LedgerError, match="entered twice"):
        ml._validate_entry_rows(rows, "x")


# =============================================================================
# the run: apply --gm, time order, a forged id, Nick's issues unchanged, privacy
# =============================================================================

class FakeWorker:
    def __init__(self, jobs=None, receipts=()):
        self.jobs = dict(jobs or {})
        self.receipts = list(receipts)
        self.calls = []

    def __call__(self, method, url, token, path, body=None):
        self.calls.append((method, path, body))
        if path.startswith("/move_job/"):
            j = self.jobs.get(path.split("/")[-1])
            if j is None:
                raise gmm.JobError("the Worker answered 404: no such move")
            return j
        if path == "/move_receipts":
            return {"receipts": list(self.receipts)}
        if path in ("/move_checked", "/move_applied"):
            return {"stored": "ok"}
        raise AssertionError(path)


def _gm_env(monkeypatch, worker, job=None):
    monkeypatch.setattr(gmm, "_worker", worker)
    monkeypatch.setenv("GM_WORKER_URL", "https://gm.example")
    monkeypatch.setenv("GM_UPLOAD_TOKEN", "up")
    if job:
        monkeypatch.setenv("GM_MOVE", job)
    else:
        monkeypatch.delenv("GM_MOVE", raising=False)


def _run_apply(base, tmp_path, event=None, open_issues=(), gm=True, now="2026-11-05T15:00:00-08:00"):
    out = tmp_path / "entry_out"
    ev = tmp_path / "event.json"
    ev.write_text(json.dumps(event or {}))
    op = tmp_path / "open.json"
    op.write_text(json.dumps(list(open_issues)))
    a = SimpleNamespace(base_path=str(base), out_dir=str(out), event=str(ev), open_issues=str(op), now=now, gm=gm)
    assert ae.cmd_apply(a) == 0
    return (json.loads((out / "actions.json").read_text()), json.loads((out / "gm_actions.json").read_text()), out)


def test_a_dispatched_receipt_is_applied_with_its_cause_and_nothing_names_a_player(tmp_path, monkeypatch, capsys):
    base = _base(tmp_path)
    _world(monkeypatch, at("2026-11-05", 15))
    r = dict(_receipt("Nick move: +Desmond Bane -Pat Nick01", "Nick", at("2026-11-05", 14, 14)), purpose="apply")
    wk = FakeWorker({ID: r})
    _gm_env(monkeypatch, wk, job=ID)
    gh = tmp_path / "gh_out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh))
    acts, gm, out = _run_apply(base, tmp_path)
    assert acts == [] and [g["verdict"] for g in gm] == ["applied"] and gm[0]["code"] == "K7Q2"
    outputs = dict(x.split("=", 1) for x in gh.read_text().splitlines())
    assert outputs == {"applied": "true", "cause": "GM move #K7Q2", "facts_only": "false", "gm": "true"}
    printed = capsys.readouterr()
    assert "Bane" not in printed.out + printed.err and "Pat Nick" not in printed.out + printed.err
    assert printed.out.strip() == "GM #K7Q2: applied"
    assert ml.entries(ml.read_rows(base))[0]["gm"] == "K7Q2"


def test_a_forged_job_id_applies_nothing(tmp_path, monkeypatch, capsys):
    base = _base(tmp_path)
    _world(monkeypatch, at("2026-11-05", 15))
    _gm_env(monkeypatch, FakeWorker({}), job=ID2)
    acts, gm, _ = _run_apply(base, tmp_path)
    assert gm == [] and acts == [] and ml.read_rows(base) == []
    assert "GM move job ZyXwVuTsRqPoNmLkJiHgFe: refused" in capsys.readouterr().out
    # a check job's id is not a receipt either
    _gm_env(monkeypatch, FakeWorker({ID: {"id": ID, "purpose": "check", "manager": "Nick", "text": "Nick move: +X"}}), job=ID)
    acts, gm, _ = _run_apply(base, tmp_path)
    assert gm == [] and ml.read_rows(base) == []
    # and a malformed one never reaches the Worker
    with pytest.raises(gmm.JobError, match="not a job id"):
        gmm.fetch_job("https://gm.example", "up", "../../x")


def test_receipts_and_nicks_issues_apply_in_time_order_and_his_issue_path_is_unchanged(tmp_path, monkeypatch):
    from test_phone_entries import _event
    base = _base(tmp_path)
    _world(monkeypatch, at("2026-11-05", 15))
    # Garrett's GM receipt at 2:00 PM and Nick's phone issue at 2:10 PM, both for Bane: the receipt is first
    r = _receipt("Garrett move: +Desmond Bane -Pat Garrett01", "Garrett", at("2026-11-05", 14, 0))
    _gm_env(monkeypatch, FakeWorker({}, receipts=[r]))
    ev = _event(9, "Nick move: +Desmond Bane -Pat Nick01", created="2026-11-05T22:10:00Z")
    acts, gm, _ = _run_apply(base, tmp_path, ev)
    assert gm[0]["verdict"] == "applied"
    assert acts[0]["issue"] == 9 and acts[0]["verdict"] == "refused" and "claimed by Garrett" in acts[0]["comment"]
    # another manager's issue is still refused, unchanged, beside a receipt
    acts, gm, _ = _run_apply(base, tmp_path, _event(10, "Injury remove: Pat Nick01", author="hayden", sender="hayden"))
    assert acts[0]["verdict"] == "unauthorized" and acts[0]["comment"] == ae.UNAUTHORIZED


def test_without_gm_or_a_worker_nothing_changes_for_the_issue_path(tmp_path, monkeypatch):
    base = _base(tmp_path)
    _world(monkeypatch, at("2026-11-05", 15))
    wk = FakeWorker({}, receipts=[_receipt("Nick move: +Desmond Bane -Pat Nick01", "Nick", at("2026-11-05", 14))])
    _gm_env(monkeypatch, wk)
    acts, gm, _ = _run_apply(base, tmp_path, gm=False)
    assert gm == [] and wk.calls == []
    monkeypatch.delenv("GM_WORKER_URL")
    acts, gm, _ = _run_apply(base, tmp_path, gm=True)
    assert gm == [] and wk.calls == []


def test_a_race_with_nicks_phone_entry_opens_needs_nick(tmp_path, monkeypatch):
    base = _base(tmp_path)
    w = _world(monkeypatch, at("2026-11-05", 15))
    # the receipt was confirmed at 2:14, but Nick's own phone entry for Bane got into the ledger first
    _ledger(base, w, "Garrett move: +Desmond Bane -Pat Garrett01", when=at("2026-11-05", 14, 20))
    r = _receipt("Hayden move: +Desmond Bane -Pat Hayden01", "Hayden", at("2026-11-05", 14, 14),
                 post_body="Hayden: +Desmond Bane -Pat Hayden01 (claim, joins Mon 11-09)")
    a = gmm.apply_receipt(base, r, w.now)
    assert a["verdict"] == "needs_nick" and "reserved: Garrett claimed him" in a["reason"]
    pl = gmm.issue_payload(a)
    assert pl["title"].startswith("NEEDS NICK: Hayden: +Desmond Bane -Pat Hayden01 (claim, joins Mon 11-09) · GM #K7Q2 · 2:14 PM — ")
    assert pl["labels"] == ["gm-move", "needs-ruling"] and len(pl["title"]) <= 256
    assert "binds from its receipt (rule 17)" in pl["body"]


def test_nicks_issue_title_is_the_post_and_its_body_the_receipt():
    a = {"verdict": "applied", "job": ID, "code": "K7Q2", "manager": "Hayden", "kind": "move",
         "at": "2026-12-09T14:14:07-08:00", "entry_id": 42, "claim_week": 7, "adds": ["Chet Holmgren"], "adds_left": 0,
         "post": "Hayden: +Chet Holmgren to IL (claim, joins Mon 12-14) · GM #K7Q2 · 2:14 PM"}
    pl = gmm.issue_payload(a)
    assert pl["title"] == "Hayden: +Chet Holmgren to IL (claim, joins Mon 12-14) · GM #K7Q2 · 2:14 PM"
    assert pl["labels"] == ["gm-move"]
    assert pl["body"].splitlines() == [
        "**GM receipt:** #K7Q2, confirmed Wed 12-09 2:14:07 PM Pacific. It binds from then (LEAGUE_RULES rule 17).",
        "**Ledger entry:** 42.",
        "**Claim week:** 7: Hayden has 0 adds left in week 7.",
        "",
        "Paste the title into the group chat, then close this issue."]


def test_finish_opens_each_issue_once_tells_the_worker_and_leaves_an_unsaved_receipt_waiting(monkeypatch):
    made, told, seen = [], [], []

    def github(method, path, token, body=None, ok=(200, 201)):
        seen.append((method, path))
        if path.endswith("/labels"):
            return 201, {}
        if method == "GET":
            return 200, [{"number": 7, "title": "Tyler: +A (claim, joins Mon 12-14) · GM #AAAA · 1:00 PM"}]
        made.append(body)
        return 201, {"number": 50 + len(made)}
    monkeypatch.setattr(gmm, "_github", github)
    monkeypatch.setattr(gmm, "_worker", lambda m, u, t, p, b=None: told.append((p, b)) or {"stored": "x"})
    base = {"job": ID, "manager": "Marcus", "kind": "move", "at": "2026-12-09T14:14:07-08:00", "entry_id": 3,
            "claim_week": 7, "adds": [], "post": "Marcus: IL+B (at the Mon 12-14 window) · GM #K7Q2 · 2:14 PM"}
    acts = [dict(base, verdict="applied", code="K7Q2"),
            dict(base, verdict="already", code="AAAA", job=ID2),                    # its issue exists: no second one
            dict(base, verdict="needs_nick", code="BBBB", reason="x is reserved", entry_id=None)]
    logs = []
    assert gmm.finish(acts, "success", repo="o/r", gh_token="t", url="https://w", token="u", log=logs.append) == 3
    assert [b["title"] for b in made] == [acts[0]["post"], "NEEDS NICK: " + acts[2]["post"] + " — x is reserved"]
    assert [(p, b["verdict"], b["issue"]) for p, b in told] == [("/move_applied", "applied", 51), ("/move_applied", "applied", 7),
                                                               ("/move_applied", "needs_nick", 52)]
    assert logs == ["GM #K7Q2: applied, issue #51", "GM #AAAA: applied, issue #7", "GM #BBBB: needs Nick, issue #52"]
    # the entry's commit failed: the applied one is left waiting (no issue, no callback); a needs-Nick one is still told
    made.clear(), told.clear(), logs.clear()
    gmm.finish(acts[:1] + acts[2:], "failure", repo="o/r", gh_token="t", url="https://w", token="u", log=logs.append)
    assert [p for p, _ in told] == ["/move_applied"] and told[0][1]["verdict"] == "needs_nick"
    assert logs[0] == "GM #K7Q2: applied but not saved (the commit failed): the next run applies it again"


def test_gm_check_posts_the_result_and_prints_no_move(tmp_path, monkeypatch, capsys):
    base = _base(tmp_path)
    w = _world(monkeypatch, at("2026-11-05", 15))
    monkeypatch.setattr("modules.league_clock.league_now", lambda: w.now)
    job = {"id": ID, "purpose": "check", "manager": "Nick", "kind": "move", "text": "Nick move: +Bane -Pat Nick01",
           "pending": []}
    wk = FakeWorker({ID: job})
    _gm_env(monkeypatch, wk)
    assert ask.main(["--base-path", str(base), "gm-check", "--job", ID]) == 0
    out = capsys.readouterr()
    assert "Bane" not in out.out + out.err and out.out.startswith(f"gm-check job {ID}: ok (")
    posted = [b for m, p, b in wk.calls if p == "/move_checked"][0]
    assert posted["verdict"] == "ok" and posted["result"]["text"] == "Nick move: +Desmond Bane -Pat Nick01"
    assert ml.read_rows(base) == []
    # a refused job and a bad id
    assert ask.main(["--base-path", str(base), "gm-check", "--job", ID2]) == 1
    assert ask.main(["--base-path", str(base), "gm-check", "--job", "x"]) == 2


# =============================================================================
# the workflows
# =============================================================================

def _wf(name):
    return yaml.safe_load((WF / name).read_text(encoding="utf-8"))


def test_the_check_job_is_read_only_and_carries_only_the_id():
    text = (WF / "ask.yml").read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    inputs = wf[True]["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"job", "kind"} and inputs["kind"]["options"] == ["price", "check"]
    assert inputs["kind"]["default"] == "price"                               # GP1's dispatch is unchanged
    job = wf["jobs"]["check"]
    assert job["if"] == "github.event_name == 'workflow_dispatch' && inputs.kind == 'check'"
    assert wf["jobs"]["price"]["if"] == "github.event_name == 'workflow_dispatch' && inputs.kind != 'check'"
    assert job["permissions"] == {"contents": "read"}
    steps = job["steps"]
    assert steps[0]["env"] == {"JOB": "${{ inputs.job }}"} and "^[A-Za-z0-9_-]{22}$" in steps[0]["run"]
    runs = "\n".join(s.get("run", "") for s in steps)
    assert 'python scripts/ask.py gm-check --job "$JOB"' in runs
    for no in ("state_overlay.py out", "git push", "git commit", "gh issue", "set -x"):
        assert no not in runs
    for s in steps:
        if s.get("uses", "").startswith("actions/checkout"):
            assert s["with"]["persist-credentials"] is False
    chk = next(s for s in steps if s.get("name") == "Check")
    assert chk["env"] == {"JOB": "${{ inputs.job }}", "GM_WORKER_URL": "${{ secrets.GM_WORKER_URL }}",
                          "GM_UPLOAD_TOKEN": "${{ secrets.GM_UPLOAD_TOKEN }}"}


def test_the_move_job_runs_the_one_entry_definition_with_its_scopes():
    entry = _wf("entry.yml")
    on = entry[True]
    assert on["issues"]["types"] == ["opened", "edited"] and set(on["workflow_dispatch"]["inputs"]) == {"move"}
    job = entry["jobs"]["gm-move"]
    assert job["if"] == "github.event_name == 'workflow_dispatch'"
    assert job["permissions"] == {"actions": "read", "contents": "write", "issues": "write"}   # FX1: run-cancelled reads its job
    assert job["uses"] == "./.github/workflows/run.yml"
    assert job["with"] == {"mode": "refresh", "entry": True, "gm_move": "${{ inputs.move }}"}
    for j in ("refuse", "entry"):                                              # the issue jobs never on a dispatch
        assert entry["jobs"][j]["if"].startswith("github.event_name == 'issues' &&")
    run = _wf("run.yml")
    assert run[True]["workflow_call"]["inputs"]["gm_move"] == {
        "description": "GM4, refresh with entry only (entry.yml gm-move): a hub GM receipt's id; the move is fetched by it",
        "type": "string", "default": ""}
    steps = run["jobs"]["run"]["steps"]
    names = [s.get("name") for s in steps]
    idc = steps[names.index("The GM receipt's id")]
    assert idc["if"] == "inputs.gm_move != ''" and "^[A-Za-z0-9_-]{22}$" in idc["run"]
    ap = steps[names.index("Apply the entry")]
    assert ap["env"]["GM_MOVE"] == "${{ inputs.gm_move }}" and "--gm" in ap["run"]
    fin = steps[names.index("GM moves: Nick's issues and the Worker's receipts")]
    assert fin["if"] == "always() && steps.entry.outputs.gm == 'true'" and fin["continue-on-error"] is True
    assert names.index("Commit the entry to the private repo") < names.index("GM moves: Nick's issues and the Worker's receipts") \
        < names.index("Run")
    assert "--committed \"$COMMITTED\"" in fin["run"] and fin["env"]["COMMITTED"] == "${{ steps.entry-commit.outcome }}"
    dead = steps[names.index("Answer an entry step that failed")]
    assert "inputs.gm_move == ''" in dead["if"]


def test_no_job_puts_a_moves_text_in_an_input_an_env_value_or_a_log_line():
    ids = {"inputs.job", "inputs.kind", "inputs.move", "inputs.gm_move", "inputs.mode", "inputs.cause", "inputs.entry",
           "inputs.force",
           "inputs.week", "inputs.retry", "inputs.preview_week",     # AN1 (newsletter.yml): digits and a flag, checked
           "inputs.season_log_weeks",     # AN2 (newsletter.yml): "8" or "1-7", checked before use
           "inputs.missed_week"}          # AN3 (newsletter.yml): a checkbox
    for p in WF.glob("*.yml"):
        text = p.read_text(encoding="utf-8")
        for i, line in enumerate(text.splitlines(), 1):
            for ref in re.findall(r"inputs\.[a-z_]+", line):
                assert ref in ids, (p.name, i, line)
            for ref in ("inputs.move", "inputs.gm_move"):
                if ref in line and not line.strip().startswith("#"):
                    assert re.match(r"^\s*(GM_MOVE: \$\{\{ inputs\.gm_move \}\}|gm_move: \$\{\{ inputs\.move \}\}|"
                                    r"if: inputs\.gm_move != ''|if: always\(\) && inputs\.entry && inputs\.gm_move == '' .*)$",
                                    line), (p.name, i, line)
            assert "echo \"$GM_MOVE" not in line and "gm_actions.json" not in line.replace("--out-dir", "")
    # the Worker dispatches only ids (src/moves.js)
    js = (WORKER / "src" / "moves.js").read_text(encoding="utf-8")
    assert '{ job: id, kind: "check" }' in js and "{ move: id }" in js
    # the scripts print codes and verdicts only
    for fn in (ae.cmd_apply, ae.cmd_gm_finish, ask.cmd_gm_check, gmm.finish):
        import inspect
        for ln in inspect.getsource(fn).splitlines():
            if "print(" in ln or "log(" in ln:
                assert "text" not in ln and "post" not in ln and "title" not in ln, ln
