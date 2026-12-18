"""S4 job 3 (12-01): the IA2 back-to-back flags ("... keeps sitting
back-to-back second nights: a rest entry?") carry their own label, rest-flag;
every other issue of the passed-return flow keeps return-passed. The dedupe by
title and the auto-close work as before, across both labels (an open flag
still labelled return-passed is relabelled, never opened twice). The step's
bash runs here against a stand-in gh (not on Windows: no bash there)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import apply_entry  # noqa: E402
import returns_issue as ri  # noqa: E402

WF = ROOT / "deploy" / "state-repo" / ".github" / "workflows" / "run.yml"
STEP = "Open or close the passed-return issues"

FLAG = "Kai Moreno keeps sitting back-to-back second nights: a rest entry?"
RETURN = "Coby White's return date (11-18) passed and Yahoo still tags him O: push or remove"
REVIEW = "Rest entry for Ari Vance is due for review (12-20): keep, change or remove"
BLOCK = {"issues": [{"player": "Coby White", "title": RETURN, "body": "b1"}], "removed": [],
         "rest_issues": [{"player": "Kai Moreno", "kind": "rest-flag", "title": FLAG, "body": "b2"},
                         {"player": "Ari Vance", "kind": "rest-review", "title": REVIEW, "body": "b3"}]}


def test_each_kind_gets_its_label():
    assert ri.labelled(BLOCK) == [("return-passed", RETURN), ("rest-flag", FLAG), ("return-passed", REVIEW)]
    assert ri.titles(BLOCK) == [RETURN, FLAG, REVIEW]                        # unchanged
    assert set(ri.LABELS) == {"return-passed", "rest-flag", "il-midweek"}          # IW1: the mid-week IL issues


def test_the_script_prints_label_and_title_and_the_bodies_are_unchanged(tmp_path):
    f = tmp_path / "runs.jsonl"
    f.write_text(json.dumps({"mode": "nightly", "returns": BLOCK}) + "\n", encoding="utf-8")
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "returns_issue.py"), "labelled",
                          "--runs-file", str(f)], capture_output=True, text=True, check=True).stdout
    assert out == f"return-passed\t{RETURN}\nrest-flag\t{FLAG}\nreturn-passed\t{REVIEW}\n"
    assert ri.body(BLOCK, FLAG) == "b2\n\n" and ri.body(BLOCK, RETURN, "u") == "b1\n\nRun: u\n"


def test_the_bot_labels_include_rest_flag():
    assert "rest-flag" in apply_entry.BOT_LABELS and "return-passed" in apply_entry.BOT_LABELS


def _step() -> str:
    import yaml
    for job in yaml.safe_load(WF.read_text(encoding="utf-8"))["jobs"].values():
        for st in job.get("steps") or []:
            if st.get("name") == STEP:
                return st["run"]
    raise AssertionError("no step")


def test_the_workflow_step_uses_each_label():
    run = _step()
    for lb, (colour, desc) in ri.LABELS.items():
        assert f'gh label create {lb} --repo "$GITHUB_REPOSITORY" --color {colour}' in run
        assert desc in run
    assert 'labels="return-passed rest-flag il-midweek"' in run            # IW1 (_to_delete/iw1/patches)
    assert '--label "$l" --body-file' in run                     # created under its own label
    assert "labelled" in run and "grep -qxF" in run and "open already" in run and "gh issue close" in run
    assert "--label return-passed --body-file" not in run        # no longer every issue's label


# -- the step's bash against a stand-in gh -----------------------------------

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
log = os.environ["GHLOG"]
with open(log, "a", encoding="utf-8") as f:
    f.write(json.dumps(a) + "\n")
if a[:2] == ["issue", "list"]:
    lb = a[a.index("--label") + 1]
    for n, labels, title in json.load(open(os.environ["GHOPEN"], encoding="utf-8")):
        if lb in labels:
            print(f"{n}\t{','.join(labels)}\t{title}")
if a[:2] == ["issue", "view"]:                       # IW1: an open issue's body and comments, one per line
    for line in json.load(open(os.environ["GHSAID"], encoding="utf-8")).get(a[2], []):
        print(line)
'''


def _run_step(tmp_path, block, open_issues, said=None):
    if os.name == "nt" or not shutil.which("bash"):
        pytest.skip("needs bash (the cloud's shell)")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    gh = bin_ / "gh"
    gh.write_text(FAKE_GH.replace("/usr/bin/env python3", sys.executable), encoding="utf-8")
    gh.chmod(0o755)
    runs = tmp_path / "runs.jsonl"
    runs.write_text(json.dumps({"mode": "nightly", "returns": block}) + "\n", encoding="utf-8")
    (tmp_path / "open.json").write_text(json.dumps(open_issues), encoding="utf-8")
    script = _step().replace("python3 ", f"{sys.executable} ") \
        .replace("engine/scripts/returns_issue.py", str(ROOT / "scripts" / "returns_issue.py")) \
        .replace("engine/output/nightly_runs.jsonl", str(runs))
    env = dict(os.environ, PATH=f"{bin_}{os.pathsep}{os.environ['PATH']}", RUNNER_TEMP=str(tmp_path),
               GITHUB_REPOSITORY="o/r", RUN_URL="URL", ROWS="0", GHLOG=str(tmp_path / "gh.log"),
               GHOPEN=str(tmp_path / "open.json"), GHSAID=str(tmp_path / "said.json"))
    (tmp_path / "said.json").write_text(json.dumps(said or {}), encoding="utf-8")
    subprocess.run(["bash", "-e", "-c", script], env=env, check=True, capture_output=True, text=True)
    log = tmp_path / "gh.log"
    calls = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return [c for c in calls if c[:2] != ["issue", "list"] and c[:2] != ["label", "create"]], calls


def test_a_new_flag_opens_under_rest_flag_and_a_new_return_under_return_passed(tmp_path):
    acts, calls = _run_step(tmp_path, BLOCK, [])
    made = {c[c.index("--title") + 1]: c[c.index("--label") + 1] for c in acts if c[:2] == ["issue", "create"]}
    assert made == {RETURN: "return-passed", FLAG: "rest-flag", REVIEW: "return-passed"}
    assert all(c[:2] == ["issue", "create"] for c in acts)
    assert {c[2] for c in calls if c[:2] == ["label", "create"]} == {"return-passed", "rest-flag", "il-midweek"}


def test_an_open_flag_under_the_old_label_is_relabelled_not_reopened(tmp_path):
    acts, _ = _run_step(tmp_path, BLOCK, [[32, ["return-passed"], FLAG], [40, ["return-passed"], RETURN],
                                          [41, ["return-passed"], REVIEW]])
    assert acts == [["issue", "edit", "32", "--repo", "o/r", "--add-label", "rest-flag"],
                    ["issue", "edit", "32", "--repo", "o/r", "--remove-label", "return-passed"]]


def test_open_and_still_listed_does_nothing(tmp_path):
    acts, _ = _run_step(tmp_path, BLOCK, [[32, ["rest-flag"], FLAG], [40, ["return-passed"], RETURN],
                                          [41, ["return-passed"], REVIEW]])
    assert acts == []


def test_a_flag_no_longer_listed_closes_and_a_return_closes_as_before(tmp_path):
    block = {"issues": [], "removed": [], "rest_issues": []}
    acts, _ = _run_step(tmp_path, block, [[32, ["rest-flag"], FLAG], [40, ["return-passed"], RETURN]])
    closes = {c[2]: c[c.index("--comment") + 1] for c in acts if c[:2] == ["issue", "close"]}
    assert closes == {"32": "Closed: no longer flagged (a rest entry was set or the pattern faded) (URL)",
                      "40": "Answered: no longer a passed return date (URL)"}
    assert len(acts) == 2


def test_a_return_passed_issue_is_unaffected_by_a_flag(tmp_path):
    block = {"issues": BLOCK["issues"], "removed": [], "rest_issues": []}
    acts, _ = _run_step(tmp_path, block, [[40, ["return-passed"], RETURN], [32, ["rest-flag"], FLAG]])
    assert acts == [["issue", "close", "32", "--repo", "o/r", "--comment",
                     "Closed: no longer flagged (a rest entry was set or the pattern faded) (URL)"]]


# -- IW1 (12-18): the mid-week IL check's issues, label il-midweek ----------------------------------------------

IL = "Mid-week IL change: Dana activated Ned Hale on Thu 01-31 (Ike Moss to IL)"
STARTS = "Started anyway: Fri 02-01 (UTIL)."
IL_BLOCK = {"issues": [], "removed": [], "rest_issues": [],
            "il_issues": [{"kind": "il-midweek", "player": "Ned Hale", "title": IL, "body": "b4", "starts_line": STARTS}]}


def test_a_midweek_il_issue_opens_under_its_own_label(tmp_path):
    acts, _ = _run_step(tmp_path, IL_BLOCK, [])
    assert [(c[:2], c[c.index("--label") + 1]) for c in acts] == [(["issue", "create"], "il-midweek")]


def test_an_open_midweek_il_issue_gets_a_new_start_as_a_comment_once(tmp_path):
    first, again = tmp_path / "first", tmp_path / "again"
    first.mkdir()
    again.mkdir()
    acts, _ = _run_step(first, IL_BLOCK, [[50, ["il-midweek"], IL]], said={"50": ["b4", "Not in a starting slot"]})
    assert acts == [["issue", "view", "50", "--repo", "o/r", "--json", "body,comments", "--jq", ".body, .comments[].body"],
                    ["issue", "comment", "50", "--repo", "o/r", "--body", f"{STARTS} (URL)"]]
    acts, _ = _run_step(again, IL_BLOCK, [[50, ["il-midweek"], IL]], said={"50": ["b4", f"{STARTS} (URL)"]})
    assert [c[:2] for c in acts] == [["issue", "view"]]                       # already said: no second comment


def test_a_midweek_il_issue_no_longer_listed_closes(tmp_path):
    acts, _ = _run_step(tmp_path, {"issues": [], "removed": [], "rest_issues": []}, [[50, ["il-midweek"], IL]])
    assert acts == [["issue", "close", "50", "--repo", "o/r", "--comment",
                     "Closed: the next window has passed (or the check runs again) (URL)"]]
