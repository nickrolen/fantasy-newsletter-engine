#!/usr/bin/env python3
"""
returns_issue.py -- the passed-return issues (decision 13b, Step 3a). Standard library only.

    python3 scripts/returns_issue.py titles   --runs-file output/nightly_runs.jsonl --skip N
    python3 scripts/returns_issue.py labelled --runs-file output/nightly_runs.jsonl --skip N
    python3 scripts/returns_issue.py body   --runs-file output/nightly_runs.jsonl --skip N --title T --run-url URL

The nightly run's returns step (modules/nightly.step_returns) checks every
injury entry whose return date has passed. With no O/OFS tag in Yahoo the
entry is removed (and listed in the run's summary); still tagged O/OFS, or
with no tag known, it asks Nick, here: one issue per player while it is open
(label return-passed). The workflow creates a title only when no open issue
has it (dedupe by title), and closes an open one whose title tonight's run no
longer lists (Nick answered it with an entry). Nothing here calls GitHub.

IA2: the rest entries' issues ride the same flow (the block's "rest_issues",
modules/nightly._rest_issues): a rest entry due for review, one Yahoo now tags
OFS, and the data's back-to-back flags (modules/rest_patterns). Each title is
stable while it stands, so the dedupe and the closing work unchanged.

S4 (12-01): each issue carries the label of its kind (label()): the data's
back-to-back flags ("... keeps sitting back-to-back second nights: a rest
entry?", kind "rest-flag") are labelled rest-flag; every other issue of the
flow (a passed return date, a rest entry's review or OFS question) keeps
return-passed. `labelled` prints "label<TAB>title" per issue; the workflow
lists the open issues under every label in LABELS, dedupes by title across
them (an open one under the old label is relabelled, never opened twice) and
closes an open one whose title tonight's run no longer lists, as before.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


# every label the flow uses: {label: (colour, description)}; the workflow
# creates each the way it creates its other labels (gh label create --force)
LABELS = {
    "return-passed": ("5319E7", "An injury entry's return date passed and he is still out: push or remove"),
    "rest-flag": ("1D76DB", "A player keeps sitting back-to-back second nights: a rest entry?"),
}


def label(issue: dict) -> str:
    """The issue's label, by its kind: rest-flag for the data's back-to-back
    flags, return-passed for everything else in the flow."""
    return "rest-flag" if issue.get("kind") == "rest-flag" else "return-passed"


def returns_block(runs_file: str, skip: int):
    """The last run row (after the first `skip`) that carries a returns block."""
    p = Path(runs_file)
    if not p.is_file():
        return None
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()[skip:] if x.strip()]
    blocks = [r["returns"] for r in rows if r.get("returns") is not None]
    return blocks[-1] if blocks else None


def _all(block) -> list:
    """Every flag the run lists, except (ID2) one Nick kept as is in his GM ("kept": the nightly's mark,
    open_flags.mark_kept): not listed, so its issue closes the next night."""
    b = block or {}
    return [i for i in list(b.get("issues") or []) + list(b.get("rest_issues") or []) if not i.get("kept")]


def titles(block) -> list:
    return [i["title"] for i in _all(block)]


def labelled(block) -> list:
    """[(label, title)] for every issue tonight's run lists."""
    return [(label(i), i["title"]) for i in _all(block)]


def body(block, title: str, run_url: str = "") -> str:
    hit = next((i for i in _all(block) if i["title"] == title), None)
    if hit is None:
        raise SystemExit(f"no passed-return issue titled {title!r} in the run")
    out = [hit["body"], ""]
    removed = (block or {}).get("removed") or []
    if removed and not str(hit.get("kind", "")).startswith("rest"):
        out.append("Removed tonight (no O/OFS tag in Yahoo): "
                   + ", ".join(f"{r['player']} (back {r['return_date'][5:]})" for r in removed) + ".")
        out.append("")
    if run_url:
        out.append(f"Run: {run_url}")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=("titles", "labelled", "body"))
    ap.add_argument("--runs-file", required=True)
    ap.add_argument("--skip", type=int, default=0)
    ap.add_argument("--title")
    ap.add_argument("--run-url", default="")
    a = ap.parse_args(argv)
    block = returns_block(a.runs_file, a.skip)
    if a.what == "titles":
        sys.stdout.write("".join(t + "\n" for t in titles(block)))
    elif a.what == "labelled":
        sys.stdout.write("".join(f"{lb}\t{t}\n" for lb, t in labelled(block)))
    else:
        sys.stdout.write(body(block, a.title or "", a.run_url))
    return 0


if __name__ == "__main__":
    sys.exit(main())
