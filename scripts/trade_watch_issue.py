#!/usr/bin/env python3
"""
trade_watch_issue.py -- the trade watch's one issue in the private repo (GM6). Standard library only; nothing
here calls GitHub (the workflow carries the plan out with gh).

    python3 scripts/trade_watch_issue.py --runs-file output/nightly_runs.jsonl --skip N --issue issue.json \\
        --out-dir DIR [--run-url URL]

issue.json: `gh issue list --label trade-watch --state all --limit 1 --json number,state,body,comments` (the
newest one, open or closed; [] for none). Writes DIR/plan.tsv (no line, or one: "create\\t-\\t<title>\\t<file>",
"comment\\t<number>\\t-\\t<file>" or "close\\t<number>\\t-\\t<file>") and the file it names.

EACH THING IS SAID ONCE. Every item carries a hidden mark ("<!-- trade-watch said: no-entry 3 -->"), and a
"settled" one when it is over; the newest mark in the issue says how a key stands. So a run that couldn't post
says it the next night, one Nick closed isn't said again, and one that comes back after it settled is.
When nothing is left the issue closes itself. A night whose read failed (the block's "error") plans nothing: it
neither says nor closes anything; the run's record names it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

LABEL = "trade-watch"
MARK_RE = re.compile(r"<!-- trade-watch (?P<how>said|settled): (?P<key>[a-z-]+ \d+) -->")
FOOT = ("The watch only reads: it never approves, denies or enters a trade. It closes this issue when nothing is "
        "left to look at.")


def last_block(runs_file: str, skip: int):
    p = Path(runs_file)
    if not p.is_file():
        return None
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()[skip:] if x.strip()]
    rows = [r["trade_watch"] for r in rows if r.get("trade_watch") is not None]
    return rows[-1] if rows else None


def read_issue(path: str):
    p = Path(path)
    got = json.loads(p.read_text(encoding="utf-8") or "[]") if p.is_file() else []
    return got[0] if got else None


def stands(issue) -> dict:
    """{key: "said" | "settled"}: the newest mark of each, in the order posted."""
    if not issue:
        return {}
    text = [issue.get("body") or ""] + [c.get("body") or "" for c in issue.get("comments") or []]
    return {m["key"]: m["how"] for t in text for m in MARK_RE.finditer(t)}


def _body(new: list, over: list, run_url: str, foot: bool) -> str:
    out = [f"- {x['text']} <!-- trade-watch said: {x['key']} -->" for x in new]
    if over:
        out += ([""] if out else []) + [f"- Settled: {k.replace('-', ' ')} <!-- trade-watch settled: {k} -->"
                                        for k in over]
    if foot:
        out += ["", FOOT]
    if run_url:
        out += ["", f"Run: {run_url}"]
    return "\n".join(out) + "\n"


def plan(block, issue, run_url: str = "") -> list:
    """[(action, number, title, text)], at most one."""
    if block is None or block.get("error"):
        return []
    items, st = block.get("items") or [], stands(issue)
    open_ = bool(issue) and str(issue.get("state")).upper() == "OPEN"
    here = {x["key"] for x in items}
    new = [x for x in items if st.get(x["key"]) != "said"]
    over = [k for k, how in st.items() if how == "said" and k not in here]
    if open_ and not items:
        return [("close", issue["number"], None, "Nothing is left to look at.\n\n" + _body([], over, run_url, False))]
    if open_:
        return [("comment", issue["number"], None, _body(new, over, run_url, False))] if new or over else []
    if new:
        return [("create", None, f"Trade watch: {len(new)} to look at", _body(new, [], run_url, True))]
    return []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs-file", required=True)
    ap.add_argument("--skip", type=int, default=0)
    ap.add_argument("--issue", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--run-url", default="")
    a = ap.parse_args(argv)
    acts = plan(last_block(a.runs_file, a.skip), read_issue(a.issue), a.run_url)
    d = Path(a.out_dir)
    d.mkdir(parents=True, exist_ok=True)
    lines = []
    for kind, n, title, text in acts:
        (d / "trade_watch.md").write_text(text, encoding="utf-8")
        lines.append("\t".join([kind, str(n) if n is not None else "-", title or "-", "trade_watch.md"]) + "\n")
        print(f"{kind} {n or ''} {title or ''}".strip())
    (d / "plan.tsv").write_text("".join(lines), encoding="utf-8")
    print(f"{len(acts)} action(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
