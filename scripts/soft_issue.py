#!/usr/bin/env python3
"""
soft_issue.py -- the one issue that names what failed softly (label soft-failure; FX1,
12-23; bug hunt A10). STANDARD LIBRARY ONLY: the workflow runs it on the runner's own
python3. Nothing here calls GitHub: it writes a plan the workflow carries out.

    python3 scripts/soft_issue.py --mode nightly --runs-file output/nightly_runs.jsonl --skip N
        --steps "gm-snapshot=failure,bets-settle=success,..." --logs $RUNNER_TEMP
        --open open.json --out-dir DIR --run-url URL

TWO SOURCES: the run's own rows after the first N ("soft", modules/nightly.soft_failures),
and the workflow's soft steps (continue-on-error) whose outcome is "failure" (STEPS names
them; a step not named there is shown by its id).

A NIGHTLY owns the issue: it opens it, rewrites it to tonight's list, comments what is new
(GitHub sends no notice for an edited body), and closes it when nothing is left. ANY OTHER
RUN only adds what isn't there yet. A run that refused plans nothing: the failure issue has it.

DIR/plan.tsv: act (create, edit, comment, close), number, title, file; one a line, "-" for none.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

KEY_RE = re.compile(r"^- \*\*(.+?)\*\*", re.M)
TEXT_MAX = 300
STEPS = {
    "entry-list": "Your open issues couldn't be listed: a missed phone entry waits for the next run",
    "entry": "The catch-up of missed entries failed: they wait for the next run",
    "entry-commit": "A missed entry was checked but not saved: the next run applies it again",
    "entry-answer": "A missed entry was applied, and its issue wasn't answered",
    "gm-finish": "A hub GM receipt was settled, and your issue or the GM wasn't told",
    "window": "The window's 12:01 AM checklist run failed: the nightly publishes the checklist",
    "window-commit": "The 12:01 AM checklist wasn't saved: the nightly publishes it",
    "bot-early-commit": "The Yahoo bot's 12:01 AM result wasn't saved",
    "bot-early-issue": "The Yahoo bot's issue wasn't posted",
    "bets-settle": "The bets weren't settled",
    "injury-drafts": "The drafted injury entries failed",
    "il-cards": "The mid-week IL cards weren't sent",
    "published": "The hub was published, and the record of it wasn't saved: a later firing runs the night again",
    "gm-snapshot": "The GM chat's snapshot wasn't sent: the GMs answer from the last one",
    "gm-pack": "The GM chat's data pack wasn't sent: the GMs answer from the last one",
    "bot-commit": "The Yahoo bot's result wasn't saved",
    "bot-issue": "The Yahoo bot's issue wasn't posted",
    "effect": "An entry was applied, and the comment with its effect wasn't posted",
    "issue-returns": "The passed-return issues weren't updated",
    "issue-il": "The mid-week IL issue wasn't posted",
    "issue-close": "The failure issue wasn't closed",
    "issue-nba": "The NBA report's issues weren't updated",
    "issue-nudges": "The issues for a player out past 3 games weren't updated",
    "issue-ledger": "The move ledger's issue wasn't posted: its flags are in the run's record",
    "issue-trade-watch": "The trade watch's issue wasn't updated",
    "issue-schedule": "The NBA schedule's issue wasn't posted",
}


def last_line(path: Path) -> str:
    if not path.is_file():
        return ""
    lines = [x.strip() for x in path.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
    return lines[-1] if lines else ""


def found(rows: list, outcomes: list, logs=None) -> dict:
    """{key: text} of everything that failed softly in this job, the run's own first."""
    out = {}
    for r in rows:
        for x in r.get("soft") or []:
            out.setdefault(str(x["key"]), str(x["text"]))
    for step, outcome in outcomes:
        if outcome == "failure":
            why = last_line(Path(logs) / f"{step}.log") if logs else ""
            out.setdefault(STEPS.get(step, f"The workflow's step {step} failed"), why or "see the run log")
    return out


def _line(key: str, text: str) -> str:
    text = " ".join(str(text).replace("`", "'").split())[:TEXT_MAX]
    return f"- **{key}**: `{text}`"


def title(n: int) -> str:
    return f"{n} thing{'' if n == 1 else 's'} failed quietly in the last run"


def body(lines: list, run_url: str) -> str:
    return ("The run itself was good and the hub is up. These parts of it failed, and each is tried again by the "
            "next run:\n\n" + "\n".join(lines) + f"\n\nLast updated by {run_url}\n\nEach night rewrites this list, "
            "and the first night with nothing on it closes the issue.\n")


def plan(mode: str, rows: list, outcomes: list, open_issues: list, logs=None, run_url: str = "") -> list:
    """[(act, number, title, text)]."""
    if not rows or rows[-1].get("outcome") == "refused":
        return []
    now = found(rows, outcomes, logs)
    issue = open_issues[0] if open_issues else None
    lines = [_line(k, v) for k, v in now.items()]
    if issue is None:
        return [("create", "", title(len(now)), body(lines, run_url))] if now else []
    n, was = issue["number"], KEY_RE.findall(issue.get("body") or "")
    if mode == "nightly" and not now:
        return [("comment", n, "", f"Nothing failed quietly tonight ({run_url}).\n"), ("close", n, "", "")]
    new = [_line(k, v) for k, v in now.items() if k not in was]
    if mode != "nightly":
        if not new:
            return []
        lines = [x for x in (issue.get("body") or "").splitlines() if KEY_RE.match(x)] + new
    out = [("edit", n, title(len(lines)), body(lines, run_url))]
    if new:
        out.append(("comment", n, "", "New:\n\n" + "\n".join(new) + f"\n\n{run_url}\n"))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The soft-failure issue's plan (standard library only)")
    ap.add_argument("--mode", required=True)
    ap.add_argument("--runs-file", required=True)
    ap.add_argument("--skip", type=int, default=0)
    ap.add_argument("--steps", default="")
    ap.add_argument("--logs")
    ap.add_argument("--open", required=True, help="gh issue list --label soft-failure --json number,title,body")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--run-url", default="")
    a = ap.parse_args(argv)
    text = [x for x in Path(a.runs_file).read_text(encoding="utf-8").splitlines() if x.strip()]
    outcomes = [tuple(x.strip().split("=", 1)) for x in a.steps.split(",") if "=" in x]
    acts = plan(a.mode, [json.loads(x) for x in text[a.skip:]], outcomes,
                json.loads(Path(a.open).read_text(encoding="utf-8")), a.logs, a.run_url)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for i, (act, n, t, b) in enumerate(acts):
        (out / f"{i}.md").write_text(b, encoding="utf-8")
        rows.append("\t".join((act, str(n) or "-", t or "-", f"{i}.md")))      # bash's read drops an empty field
        print(act, n, t)
    (out / "plan.tsv").write_text("".join(x + "\n" for x in rows), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
