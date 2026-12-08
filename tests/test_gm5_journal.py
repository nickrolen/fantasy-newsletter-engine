"""GM5: Nick's GM moves into the hub (claude/HANDOFF_GM5_NICKS_GM_MOVES_IN_2026-12-07.md; the GM chat's
phase (c)).

  - gm_journal reads and writes both ids: the issue "(#12)" and the hub GM's receipt "(GM #K7Q2)"; the
    lines already in the file are byte-identical (and the real journal, read-only, parses unchanged);
    applied_gm makes a receipt's apply idempotent;
  - the apply's journal path (gm_moves.apply_journal through apply_entry --gm): the commissioner's
    receipt is written with the receipt's time and code; any other manager's is NEEDS NICK and nothing is
    written; a line gm_journal refuses is "refused" in its words; no result, cause, log line or issue
    carries the line; gm-finish opens no issue for it and tells the Worker "applied" or "refused";
  - the push: the journal goes to the Worker's /journal (never the snapshot), named for the config's
    commissioner; soft (a failed push never fails the step, and never prints the journal's text).
The leagues here are made up, or the real files read-only.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import apply_entry as ae                                 # noqa: E402
import gm_snapshot as gs_script                          # noqa: E402
from modules import data_loader                          # noqa: E402
from modules import gm_journal as gj                     # noqa: E402
from modules import gm_moves as gmm                      # noqa: E402
from modules import gm_snapshot as gs                    # noqa: E402
from modules import move_ledger as ml                    # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
ID = "AbCdEfGhIjKlMnOpQrStUv"
ID2 = "ZyXwVuTsRqPoNmLkJiHgFe"
SENTINEL = "Zebra-Quokka-7731 sentinel"


def _at(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=LA)


def _base(tmp_path):
    b = tmp_path / "lg"
    (b / "config").mkdir(parents=True)
    return b


def _receipt(text, manager="Nick", t="2026-12-07T14:14:07-08:00", code="K7Q2", mid=ID, kind="journal"):
    return {"id": mid, "code": code, "manager": manager, "kind": kind, "text": text, "confirmed_at": t,
            "post_body": None, "purpose": "apply"}


@pytest.fixture(autouse=True)
def _commissioner(monkeypatch):
    monkeypatch.setattr(data_loader, "COMMISSIONER", "Nick")
    monkeypatch.setattr(ae, "snapshot", lambda base, now: {"week": 7, "lines": None, "title_odds": None})


# =============================================================================
# the journal's two ids
# =============================================================================

def test_the_gm_code_is_the_ledgers():
    assert gj.GM_CODE == ml.GM_CODE_RE.pattern.strip("^$")
    assert gj.RE_GM.pattern.strip("^$") == gmm.CODE_RE.pattern.strip("^$")


def test_both_ids_read_and_write_and_the_old_lines_are_unchanged(tmp_path):
    base = _base(tmp_path)
    for issue, at, title in [(3, "2026-11-29 22:10", "Journal: [decision] Hold the IL returner all week"),
                             (5, "2026-12-01 08:00", "Journal: [trade] Offered a guard for a big")]:
        gj.write_change(base, gj.add_change(base, gj.parse(title), at=_at(at), issue=issue))
    before = (base / gj.JOURNAL).read_bytes()
    ch = gj.add_change(base, gj.parse("Journal: [goal] Finish 2nd at worst"), at=_at("2026-12-07 14:14"), gm="K7Q2")
    assert ch["cause"] == "journal entry GM #K7Q2 [goal]"
    gj.write_change(base, ch)
    text = (base / gj.JOURNAL).read_text(encoding="utf-8")
    assert "- 2026-12-07 14:14 Pacific · [goal] · Nick · Finish 2nd at worst (GM #K7Q2)" in text
    old = [x for x in before.decode("utf-8").splitlines() if x.startswith("- ")]
    assert all(x in text.splitlines() for x in old)                        # the old lines, byte for byte
    es = gj.read(base)
    assert [(e["issue"], e.get("gm")) for e in es] == [(None, "K7Q2"), (5, None), (3, None)]
    assert "gm" not in es[1]                                               # a phone entry's dict is unchanged
    assert gj.render(es) == text                                            # it reads back exactly
    assert gj.applied_gm(base, "K7Q2")["text"] == "Finish 2nd at worst"
    assert gj.applied_gm(base, "AAAA") is None and gj.applied_issue(base, 5)["issue"] == 5
    with pytest.raises(gj.JournalRefused, match="GM #K7Q2 is already in the journal"):
        gj.add_change(base, gj.parse("Journal: again"), at=_at("2026-12-07 15:00"), gm="K7Q2")
    for kw in ({}, {"issue": 9, "gm": "AAAA"}):
        with pytest.raises(ValueError, match="exactly one"):
            gj.add_change(base, gj.parse("Journal: x"), at=_at("2026-12-07 15:00"), **kw)
    with pytest.raises(ValueError, match="not a GM receipt code"):
        gj.add_change(base, gj.parse("Journal: x"), at=_at("2026-12-07 15:00"), gm="K7O2")      # no O
    # same minute: the issue first (newest first by issue), then the receipt
    gj.write_change(base, gj.add_change(base, gj.parse("Journal: same minute"), at=_at("2026-12-07 14:14"), issue=40))
    lines = [x for x in (base / gj.JOURNAL).read_text(encoding="utf-8").splitlines() if x.startswith("- ")]
    assert lines[0].endswith("(#40)") and lines[1].endswith("(GM #K7Q2)")


@pytest.mark.parametrize("title", ["Journal: ends with a ref (GM #K7Q2)", "Journal: ends with a ref (#12)"])
def test_a_line_ending_in_an_id_is_refused(title):
    with pytest.raises(gj.JournalRefused, match="the journal adds its own"):
        gj.parse(title)


@pytest.mark.real          # G3c: journal_payload also reads the real ledger's queue (conftest's live-ledger guard)
def test_the_real_journal_parses_unchanged_read_only():
    p = ROOT / gj.JOURNAL
    if not p.is_file():
        pytest.skip("no journal in this folder")
    raw = p.read_bytes()
    es = gj.read(ROOT)
    assert gj.render(es).encode("utf-8") == raw
    pl = gs.journal_payload(ROOT, now=_at("2026-12-07 14:00"))
    assert pl["manager"] == "Nick" and len(pl["lines"]) == len(es)
    assert all(line in raw.decode("utf-8").splitlines() for line in pl["lines"])
    assert p.read_bytes() == raw                                            # nothing written


# =============================================================================
# the apply
# =============================================================================

def test_the_commissioners_receipt_is_written_with_its_time_and_code_and_is_idempotent(tmp_path):
    base = _base(tmp_path)
    r = gmm.apply_receipt(base, _receipt(f"Journal: [decision] {SENTINEL}"), _at("2026-12-07 14:15"))
    assert r["verdict"] == "applied" and r["kind"] == "journal" and r["journal"] is True and r["code"] == "K7Q2"
    assert r["post"] == "Nick: journal entry · GM #K7Q2 · 2:14 PM"
    assert SENTINEL not in json.dumps(r)                                    # the result never carries the line
    text = (base / gj.JOURNAL).read_text(encoding="utf-8")
    assert f"- 2026-12-07 14:14 Pacific · [decision] · Nick · {SENTINEL} (GM #K7Q2)" in text
    again = gmm.apply_receipt(base, _receipt(f"Journal: [decision] {SENTINEL}"), _at("2026-12-07 14:20"))
    assert again["verdict"] == "already"
    assert (base / gj.JOURNAL).read_text(encoding="utf-8") == text


def test_another_managers_journal_receipt_is_needs_nick_and_nothing_is_written(tmp_path):
    base = _base(tmp_path)
    r = gmm.apply_receipt(base, _receipt(f"Journal: {SENTINEL}", manager="Hayden"), _at("2026-12-07 14:15"))
    assert r["verdict"] == "needs_nick"
    assert "only the commissioner's GM saves to his journal: this receipt is Hayden's" in r["reason"]
    assert not (base / gj.JOURNAL).exists()
    assert SENTINEL not in json.dumps(r)
    pl = gmm.issue_payload(r)
    assert pl["title"].startswith("NEEDS NICK: Hayden: journal entry · GM #K7Q2 · 2:14 PM — only the commissioner's")
    assert SENTINEL not in json.dumps(pl) and pl["labels"] == [gmm.LABEL, gmm.NEEDS_LABEL]
    # no commissioner in the config: refused too (never a default name)
    data_loader.COMMISSIONER = None
    r2 = gmm.apply_receipt(base, _receipt("Journal: x"), _at("2026-12-07 14:15"))
    assert r2["verdict"] == "needs_nick" and "names no commissioner" in r2["reason"]
    assert not (base / gj.JOURNAL).exists()


def test_a_line_the_journal_refuses_is_refused_in_its_words(tmp_path):
    base = _base(tmp_path)
    r = gmm.apply_receipt(base, _receipt("Journal: [plan] nope"), _at("2026-12-07 14:15"))
    assert r["verdict"] == "refused"
    assert r["reason"] == "[plan] is not a tag (decision, goal, trade, watch, note)."
    assert not (base / gj.JOURNAL).exists()


def test_a_journal_line_never_rides_a_move_receipt_and_a_move_never_rides_a_journal_one(tmp_path):
    base = _base(tmp_path)
    r = gmm.apply_receipt(base, _receipt("Journal: x", kind="move"), _at("2026-12-07 14:15"))
    assert r["verdict"] == "needs_nick" and gmm.NOT_THROUGH_GM in r["reason"]
    r = gmm.apply_receipt(base, _receipt("Nick move: +A -B"), _at("2026-12-07 14:15"))
    assert r["verdict"] == "refused" and "not a journal entry" in r["reason"]
    assert not (base / gj.JOURNAL).exists()


class FakeWorker:
    def __init__(self, jobs=None, receipts=()):
        self.jobs, self.receipts, self.calls = dict(jobs or {}), list(receipts), []

    def __call__(self, method, url, token, path, body=None):
        self.calls.append((method, path, body))
        if path.startswith("/move_job/"):
            j = self.jobs.get(path.split("/")[-1])
            if j is None:
                raise gmm.JobError("the Worker answered 404: no such move")
            return j
        if path == "/move_receipts":
            return {"receipts": list(self.receipts)}
        if path == "/move_applied":
            return {"stored": "ok"}
        raise AssertionError(path)


def test_apply_gm_writes_the_journal_facts_only_and_prints_no_line(tmp_path, monkeypatch, capsys):
    base = _base(tmp_path)
    wk = FakeWorker({ID: _receipt(f"Journal: [watch] {SENTINEL}")})
    monkeypatch.setattr(gmm, "_worker", wk)
    monkeypatch.setenv("GM_WORKER_URL", "https://gm.example")
    monkeypatch.setenv("GM_UPLOAD_TOKEN", "up")
    monkeypatch.setenv("GM_MOVE", ID)
    gh = tmp_path / "gh_out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh))
    out = tmp_path / "entry_out"
    (tmp_path / "event.json").write_text("{}")
    (tmp_path / "open.json").write_text("[]")
    a = SimpleNamespace(base_path=str(base), out_dir=str(out), event=str(tmp_path / "event.json"),
                        open_issues=str(tmp_path / "open.json"), now="2026-12-07T14:20:00-08:00", gm=True)
    assert ae.cmd_apply(a) == 0
    printed = capsys.readouterr().out
    assert "GM #K7Q2: applied" in printed and SENTINEL not in printed
    assert (out / "cause.txt").read_text().strip() == "GM journal #K7Q2"
    outputs = gh.read_text()
    assert "applied=true" in outputs and "facts_only=true" in outputs and "gm=true" in outputs
    acts = json.loads((out / "gm_actions.json").read_text())
    assert [x["verdict"] for x in acts] == ["applied"] and SENTINEL not in json.dumps(acts)
    assert json.loads((out / "actions.json").read_text()) == []           # no issue to answer
    assert SENTINEL in (base / gj.JOURNAL).read_text(encoding="utf-8")
    # gm-finish: no issue for the journal; the Worker told "applied"; the log names the code only
    made = []
    monkeypatch.setattr(gmm, "_github", lambda *x, **k: made.append(x) or (201, {"number": 9}))
    logs = []
    assert gmm.finish(acts, "success", repo="o/r", gh_token="t", url="https://w", token="u", log=logs.append) == 1
    assert made == []
    told = [b for (_, p, b) in wk.calls if p == "/move_applied"]
    assert told == [{"move": ID, "verdict": "applied", "entry_id": None, "issue": None, "reason": None}]
    assert logs == ["GM #K7Q2: saved to the journal"]


def test_finish_tells_the_worker_refused_and_opens_an_issue_only_for_needs_nick(monkeypatch):
    made, told = [], []

    def github(method, path, token, body=None, ok=(200, 201)):
        if path.endswith("/labels"):
            return 201, {}
        if method == "GET":
            return 200, []
        made.append(body)
        return 201, {"number": 60 + len(made)}
    monkeypatch.setattr(gmm, "_github", github)
    monkeypatch.setattr(gmm, "_worker", lambda m, u, t, p, b=None: told.append(b) or {"stored": "x"})
    base = {"job": ID, "kind": "journal", "journal": True, "at": "2026-12-07T14:14:07-08:00", "entry_id": None,
            "post": "Nick: journal entry · GM #K7Q2 · 2:14 PM"}
    acts = [dict(base, verdict="refused", code="K7Q2", manager="Nick", reason="[plan] is not a tag"),
            dict(base, verdict="needs_nick", code="AAAA", manager="Hayden", job=ID2,
                 post="Hayden: journal entry · GM #AAAA · 2:14 PM", reason="only the commissioner's GM saves to his journal")]
    logs = []
    assert gmm.finish(acts, "skipped", repo="o/r", gh_token="t", url="https://w", token="u", log=logs.append) == 2
    assert [b["verdict"] for b in told] == ["refused", "needs_nick"] and told[0]["reason"] == "[plan] is not a tag"
    assert len(made) == 1 and made[0]["title"].startswith("NEEDS NICK: Hayden: journal entry · GM #AAAA")
    assert logs == ["GM #K7Q2: not saved", "GM #AAAA: needs Nick, issue #61"]


# =============================================================================
# the push
# =============================================================================

def test_the_push_names_the_commissioner_and_goes_to_its_own_route(tmp_path, monkeypatch):
    base = _base(tmp_path)
    gj.write_change(base, gj.add_change(base, gj.parse(f"Journal: [decision] {SENTINEL}"), at=_at("2026-12-07 14:14"), gm="K7Q2"))
    gj.write_change(base, gj.add_change(base, gj.parse("Journal: older"), at=_at("2026-12-01 08:00"), issue=5))
    pl = gs.journal_payload(base, now=_at("2026-12-07 14:20"))
    assert pl["manager"] == "Nick" and pl["built_at"] == "2026-12-07T14:20:00-08:00"
    assert pl["lines"] == [ln for ln in (base / gj.JOURNAL).read_text(encoding="utf-8").splitlines() if ln.startswith("- ")]
    sent = []
    monkeypatch.setattr(gs, "_post", lambda path, text, url, token, timeout: sent.append((path, text)) or {"stored": 2})
    assert gs.push_journal(pl, "https://w", "t") == {"stored": 2}
    assert sent[0][0] == "/journal" and json.loads(sent[0][1]) == pl
    data_loader.COMMISSIONER = None
    with pytest.raises(gs.SnapshotError, match="names no commissioner"):
        gs.journal_payload(base)


def test_the_journal_is_never_in_the_snapshot_and_the_packs_never_read_it():
    """gm_snapshot names gm_journal only in its docstring and in journal_payload (build() never reads it), and
    gm_pack never imports it."""
    src = (ROOT / "modules" / "gm_snapshot.py").read_text(encoding="utf-8")
    doc_end = src.index('"""', 3) + 3
    body = (src.index("def journal_payload"), src.index("def push_journal"))
    hits = [m.start() for m in re.finditer(r"gm_journal|GM_JOURNAL", src)]
    assert hits and all(h < doc_end or body[0] <= h < body[1] for h in hits)
    pack = (ROOT / "modules" / "gm_pack.py").read_text(encoding="utf-8")
    assert not re.search(r"import gm_journal|gm_journal import|from \.gm_journal|gm_journal\.", pack)
    assert "config/GM_JOURNAL.md" in pack and "no pack ever reads it" in pack


def test_a_failed_journal_push_is_soft_and_never_prints_the_journal(tmp_path, monkeypatch, capsys):
    base = _base(tmp_path)
    (base / gj.JOURNAL).write_text(f"# GM journal\n\n- not a line {SENTINEL}\n", encoding="utf-8")
    monkeypatch.setenv("GM_WORKER_URL", "https://w")
    monkeypatch.setenv("GM_UPLOAD_TOKEN", "t")
    monkeypatch.setattr(gs_script, "_snapshot", lambda a, gs_, url, token: 0)
    assert gs_script.main(["--push", "--base-path", str(base)]) == 0
    out = capsys.readouterr().out
    assert "GM journal: NOT PUSHED: config/GM_JOURNAL.md can't be read (ValueError, line 3)" in out
    assert SENTINEL not in out
    # the Worker refuses: said, and still exit 0; the snapshot's own exit code stands
    (base / gj.JOURNAL).unlink()
    monkeypatch.setattr(gs, "_post", lambda *a: (_ for _ in ()).throw(gs.SnapshotError("the Worker answered 403: x")))
    monkeypatch.setattr(gs_script, "_snapshot", lambda a, gs_, url, token: 1)
    assert gs_script.main(["--push", "--base-path", str(base)]) == 1
    assert "GM journal: NOT PUSHED: the Worker answered 403: x" in capsys.readouterr().out
    # a good push: counts and sizes only
    monkeypatch.setattr(gs, "_post", lambda *a: {"stored": 0})
    monkeypatch.setattr(gs_script, "_snapshot", lambda a, gs_, url, token: 0)
    assert gs_script.main(["--push", "--base-path", str(base)]) == 0
    assert "GM journal: pushed (0 entries, 0 characters; 0)" in capsys.readouterr().out
    # no Worker set up: no journal push at all
    monkeypatch.delenv("GM_UPLOAD_TOKEN")
    assert gs_script.main(["--push", "--base-path", str(base)]) == 0
    assert "GM journal" not in capsys.readouterr().out


# =============================================================================
# the desk files (GM5 s.4)
# =============================================================================

def test_the_desk_files_say_the_project_is_retired_and_carry_rule_17_and_the_hub_journal():
    ins = (ROOT / "docs" / "gm_agent" / "INSTRUCTIONS.md").read_text(encoding="utf-8")
    assert ins.splitlines()[0].startswith("Retired ") and ins.splitlines()[0].endswith(
        ": Nick's GM is the hub GM (https://gm-chat.nickrolen30.workers.dev/). This file is kept for the desk skill.")
    assert "Chat moves go through each manager's own hub GM (rule 17" in ins
    assert "(GM #K7Q2)" in ins and "Save" in ins
    skill = (ROOT / ".claude" / "skills" / "gm-agent" / "SKILL.md").read_text(encoding="utf-8")
    assert skill.startswith("---\nname: gm-agent\n")                       # still a valid skill
    assert "\nRetired " in skill and "rule 17" in skill and "hub GM" in skill
