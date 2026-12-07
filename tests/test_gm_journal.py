"""
G1 (claude/HANDOFF_G1_GM_ENGINE_TOOLS_2026-11-30.md s.4): the GM journal --
the "Journal:" phone entry, the file's format (newest first, grouped by
month, every entry from Nick with its issue), the one writer, apply_entry's
path, and the manifest entry. Made-up text only.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import apply_entry as ae                                 # noqa: E402
from modules import gm_journal as gj                     # noqa: E402
from modules import phone_entries as pe                  # noqa: E402

LA = ZoneInfo("America/Los_Angeles")


@pytest.mark.parametrize("title,tag,text", [
    ("Journal: [decision] Keep the 2nd seat", "decision", "Keep the 2nd seat"),
    ("journal: [GOAL] Win the Cup", "goal", "Win the Cup"),
    ("Journal: Marcus asked about a C", None, "Marcus asked about a C"),
    ("Journal:   [watch]   Recheck the stash on Friday  ", "watch", "Recheck the stash on Friday"),
])
def test_the_entry_parses_with_its_optional_tag_and_round_trips(title, tag, text):
    p = pe.parse_title(title, ["Nick", "Hayden", "Benton", "Garrett"])
    assert p == {"kind": "journal", "tag": tag, "text": text}
    canon = pe.format_title(p)
    assert pe.parse_title(canon, ["Nick"]) == p
    assert canon == gj.format_title(p)


@pytest.mark.parametrize("title,why", [
    ("Journal: [plan] something", "is not a tag"),
    ("Journal:", "no text"),
    ("Journal: [note]", "no text"),
    ("Journal: ends with a ref (#12)", "issue reference"),
])
def test_bad_entries_are_refused_with_the_form(title, why):
    with pytest.raises(pe.TitleRefused) as e:
        pe.parse_title(title, ["Nick"])
    assert why in str(e.value) and "Journal: [decision|goal|trade|watch|note]" in str(e.value)


def test_the_form_is_in_the_phone_forms():
    assert "Journal: [decision|goal|trade|watch|note] <text>  (the tag optional)" in pe.forms_text()


def _at(s):
    return datetime.fromisoformat(s).replace(tzinfo=LA)


def test_the_file_is_newest_first_grouped_by_month_and_reads_back(tmp_path):
    base = tmp_path
    for issue, at, title in [(3, "2026-11-29 22:10", "Journal: [decision] Hold the IL returner all week"),
                             (5, "2026-12-01 08:00", "Journal: [trade] Offered a guard for a big"),
                             (4, "2026-11-30 07:48", "Journal: A plain note")]:
        ch = gj.add_change(base, gj.parse(title), at=_at(at), issue=issue)
        gj.write_change(base, ch)
    text = (base / gj.JOURNAL).read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if ln]
    assert lines[0] == gj.TITLE and lines[1] == gj.INTRO
    assert lines[2:] == [
        "## December 2026",
        "- 2026-12-01 08:00 Pacific · [trade] · Nick · Offered a guard for a big (#5)",
        "## November 2026",
        "- 2026-11-30 07:48 Pacific · Nick · A plain note (#4)",
        "- 2026-11-29 22:10 Pacific · [decision] · Nick · Hold the IL returner all week (#3)"]
    assert gj.render(gj.read(base)) == text
    assert gj.applied_issue(base, 4)["text"] == "A plain note"
    assert gj.applied_issue(base, 99) is None
    with pytest.raises(gj.JournalRefused, match="already in the journal"):
        gj.add_change(base, gj.parse("Journal: again"), at=_at("2026-12-02 09:00"), issue=4)


def test_a_line_it_cannot_read_raises_rather_than_being_dropped(tmp_path):
    p = tmp_path / gj.JOURNAL
    p.parent.mkdir(parents=True)
    p.write_text(gj.TITLE + "\n\nsomething typed by hand\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not a journal entry"):
        gj.read(tmp_path)


def test_apply_entry_applies_a_journal_entry_and_knows_it_applied(tmp_path):
    base = tmp_path
    (base / "config").mkdir()
    (base / "data").mkdir()
    (base / "output").mkdir()
    res = ae.apply_one(base, "Journal: [goal] Finish 2nd at worst", 31, _at("2026-11-30 07:48"),
                       _at("2026-11-30 07:49"))
    assert res["verdict"] == "applied" and res["facts_only"] is True and res.get("journal") is True
    assert "(#31)" in res["comment"] and res["cause"] == "journal entry #31 [goal]"
    assert gj.applied_issue(base, 31)["tag"] == "goal"
    assert ae.applied_as(base, 31).startswith("journal entry (2026-11-30 07:48")
    bad = ae.apply_one(base, "Journal: [plan] nope", 32, _at("2026-11-30 07:50"), _at("2026-11-30 07:51"))
    assert bad["verdict"] == "refused" and "is not a tag" in bad["comment"]


def test_the_effect_comment_for_a_journal_entry_says_so(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "before.json").write_text(json.dumps({"week": 7, "lines": None, "title_odds": None}))
    (out / "actions.json").write_text(json.dumps([{"issue": 31, "verdict": "applied", "facts_only": True,
                                                   "journal": True}]))
    runs = tmp_path / "runs.jsonl"
    runs.write_text(json.dumps({"mode": "refresh", "facts_only": True, "outcome": "ok"}) + "\n")

    class A:
        base_path, out_dir, runs_file, skip = str(tmp_path), str(out), str(runs), 0
    ae.cmd_effect(A)
    assert (out / "effect.md").read_text(encoding="utf-8").strip() == ae.JOURNAL_OK


def test_the_journal_has_one_writer():
    """gm_journal.write_change is the one writer of config/GM_JOURNAL.md, and
    apply_entry (the phone entry), the season reset (start_new_season,
    S8: Nick, 12-03, archive and reset it each season) and (GM5) the hub GM's
    journal receipt (gm_moves.apply_journal) its only callers."""
    import shared_build                                  # EP1: the sources read once per process
    callers = []
    for rel, src in shared_build.source_texts(ROOT).items():
        name = rel.split("/")[-1]
        if rel.count("/") == 1 and name != "gm_journal.py" and "write_change(" in src and "gm_journal" in src:
            callers.append(name)
    assert sorted(callers) == ["apply_entry.py", "gm_moves.py", "start_new_season.py"]
    body = (ROOT / "modules" / "gm_journal.py").read_text(encoding="utf-8")
    assert body.count(".write_text(") == 1 and "def write_change" in body


def test_the_journal_is_state_and_the_public_repo_ignores_it():
    m = json.loads((ROOT / "config" / "STATE_MANIFEST.json").read_text(encoding="utf-8"))
    assert any(f["path"] == "config/GM_JOURNAL.md" for f in m["files"])
    r = subprocess.run(["git", "check-ignore", "--no-index", "config/GM_JOURNAL.md"], cwd=str(ROOT),
                       capture_output=True, text=True)
    assert r.stdout.strip() == "config/GM_JOURNAL.md"
