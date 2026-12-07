"""
G1 (claude/HANDOFF_G1_GM_ENGINE_TOOLS_2026-11-30.md s.3): "Price:" and
"Scout:" from the phone -- the titles, the author check (the entries' one
login), apply_entry skipping them, the comment's shape, and ask.yml.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import apply_entry as ae                                 # noqa: E402
import ask                                               # noqa: E402
from modules import gm_issue as gi                       # noqa: E402

M = ["Nick", "Hayden", "Benton", "Garrett"]
WF = ROOT / "deploy" / "state-repo" / ".github" / "workflows"


@pytest.mark.parametrize("title,ok", [
    ("Price: Nick: +Quickley -Siakam", True), ("price:Nick: +A -B", True), ("  SCOUT: hayden", True),
    ("Injury: Tatum knee, back 12/09", False), ("Nick move: +A -B", False), ("Journal: price: x", False),
    ("Pricey: x", False), (None, False)])
def test_is_ask(title, ok):
    assert gi.is_ask(title) is ok


def test_parse_ask_forms():
    q = gi.parse_ask("Price: Nick: +Quickley -Siakam; +George -Wagner", M)
    assert q["kind"] == "price" and q["request"].manager == "Nick" and len(q["request"].steps) == 2
    assert gi.parse_ask("scout:  garrett ", M) == {"kind": "scout", "manager": "Garrett"}


@pytest.mark.parametrize("title,why", [
    ("Scout: Zed", "not a manager"), ("Price: Zed: +A -B", "not a manager"),
    ("Price: Nick: -B", "every step adds"), ("Injury: x", "not a question")])
def test_parse_ask_refusals(title, why):
    with pytest.raises(gi.AskRefused) as e:
        gi.parse_ask(title, M)
    assert why in str(e.value)


def _event(title, author="nickrolen", sender="nickrolen", action="opened", changed=False, n=7):
    ev = {"action": action, "sender": {"login": sender},
          "issue": {"number": n, "title": title, "user": {"login": author}, "created_at": "2026-11-30T15:00:00Z",
                    "labels": [], "state": "open"}}
    if changed:
        ev["changes"] = {"title": {"from": "x"}}
    return ev


@pytest.mark.parametrize("ev,want", [
    (_event("Price: Nick: +A -B"), {"ask": True, "nick": True}),
    (_event("Scout: Hayden", author="someone"), {"ask": True, "nick": False}),
    (_event("Scout: Hayden", sender="someone"), {"ask": True, "nick": False}),
    (_event("Scout: Hayden", action="edited"), {"ask": False, "nick": True}),        # a body edit: no
    (_event("Scout: Hayden", action="edited", changed=True), {"ask": True, "nick": True}),
    (_event("Injury: Tatum knee, back 12/09"), {"ask": False, "nick": True}),
    (_event("Price: Nick: +A -B", author="github-actions[bot]"), {"ask": False, "nick": False})])
def test_the_route_uses_the_one_login_and_the_title_kind(ev, want):
    assert ask.route(ev) == want
    assert ask.route.__module__ == "ask" and ae.NICK == "nickrolen"


def test_apply_entry_never_applies_a_question():
    ev = _event("Price: Nick: +A -B", n=40)
    opens = [{"number": 40, "title": "Price: Nick: +A -B", "author": {"login": "nickrolen"},
              "createdAt": "2026-11-30T15:00:00Z", "labels": []},
             {"number": 41, "title": "Scout: Hayden", "author": {"login": "nickrolen"},
              "createdAt": "2026-11-30T15:01:00Z", "labels": []},
             {"number": 42, "title": "Injury remove: Coby White", "author": {"login": "nickrolen"},
              "createdAt": "2026-11-30T15:02:00Z", "labels": []}]
    q = ae.queue(ev, opens)
    assert [i["number"] for i, _is_event in q] == [42]


def test_the_comment_carries_the_json_collapsed_and_slims_it_when_too_long():
    obj = {"a": 1, "grid": {"weeks": [{"week": 7, "days": [{"d": "x" * 100}] * 1000, "starts": [1, 2]}]}}
    c = gi.comment_text("summary", obj)
    assert c.startswith("summary\n\n<details><summary>JSON</summary>")
    assert len(c) <= gi.MAX_COMMENT and '"days"' not in c and '"starts":[1,2]' in c
    big = {"x": "y" * 70000}
    assert "over a comment's room" in gi.comment_text("s", big)


def test_answer_refuses_a_bad_title_without_reading_the_state(tmp_path):
    r = gi.answer(tmp_path, "Price: Nick: -Siakam")
    assert r["verdict"] == "refused" and "every step adds" in r["comment"]


def test_ask_yml():
    text = (WF / "ask.yml").read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    assert wf[True]["issues"]["types"] == ["opened", "edited"]
    assert wf["permissions"] == {"contents": "read", "issues": "write"}
    # GP1 added the dispatch path's `price` job (tests/test_gm_job.py); the issue path is unchanged
    assert set(wf["jobs"]) == {"route", "refuse", "ask", "price", "check"}      # GM4: check, a move's dry run
    assert wf["jobs"]["route"]["if"] == "github.event_name == 'issues' && github.event.issue.user.login != 'github-actions[bot]'"
    issue_path = yaml.safe_dump({k: wf["jobs"][k] for k in ("route", "refuse", "ask")})
    assert "concurrency" not in text and "secrets." not in issue_path and "event.issue.title" not in text
    assert "git push" not in text and "git commit" not in text and "state_overlay.py out" not in text
    steps = wf["jobs"]["ask"]["steps"]
    runs = "\n".join(s.get("run", "") for s in steps)
    assert "python scripts/state_overlay.py in --state-dir ../state" in runs
    assert "python scripts/ask.py answer --event" in runs
    assert wf["jobs"]["ask"]["if"] == "needs.route.outputs.ask == 'true' && needs.route.outputs.nick == 'true'"
    assert wf["jobs"]["refuse"]["if"] == "needs.route.outputs.ask == 'true' && needs.route.outputs.nick != 'true'"
    route = "\n".join(s.get("run", "") for s in wf["jobs"]["route"]["steps"])
    assert "python3 engine/scripts/ask.py --base-path engine route" in route
    # the route job's sparse checkout holds every file the router imports
    sparse = next(s for s in wf["jobs"]["route"]["steps"] if s.get("with", {}).get("path") == "engine")
    assert set(sparse["with"]["sparse-checkout"].split()) == {"/scripts/ask.py", "/scripts/apply_entry.py",
                                                              "/modules/gm_issue.py"}


def test_the_router_needs_only_the_standard_library():
    """ask.py route runs on the runner's python3 with three files: gm_issue's
    and apply_entry's top levels import the standard library only."""
    import ast
    std = set(sys.stdlib_module_names) | {"__future__"}
    for p in (ROOT / "modules" / "gm_issue.py", ROOT / "scripts" / "apply_entry.py", ROOT / "scripts" / "ask.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Import):
                assert all(a.name.split(".")[0] in std for a in node.names), (p.name, ast.dump(node))
            if isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] in std, (p.name, node.module)
