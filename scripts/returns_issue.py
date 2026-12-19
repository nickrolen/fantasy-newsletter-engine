#!/usr/bin/env python3
"""
returns_issue.py -- the passed-return issues (decision 13b, Step 3a). Standard library only.

    python3 scripts/returns_issue.py titles   --runs-file output/nightly_runs.jsonl --skip N
    python3 scripts/returns_issue.py labelled --runs-file output/nightly_runs.jsonl --skip N
    python3 scripts/returns_issue.py body   --runs-file output/nightly_runs.jsonl --skip N --title T --run-url URL
    python3 scripts/returns_issue.py comment --runs-file output/nightly_runs.jsonl --skip N --title T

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

IW1 (12-18): the mid-week IL check's issues (modules/il_watch; the block's
"il_issues", kinds il-midweek and il-midweek-failed) ride the same flow under
their own label, il-midweek. Each title names the day of the change and holds
all week, so the issue opens once; `comment` prints the starts line ("Started
anyway: ...") for an open one, which the workflow posts when the issue doesn't
already carry that exact text (a later night's start). The issue closes the
night after the next window, when the check no longer lists it.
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
    "il-midweek": ("D93F0B", "A mid-week IL change: the player brought up stays on the bench until the next window"),
}


def label(issue: dict) -> str:
    """The issue's label, by its kind: rest-flag for the data's back-to-back
    flags, il-midweek for the mid-week IL check's (IW1), return-passed for
    everything else in the flow."""
    k = str(issue.get("kind") or "")
    if k == "rest-flag":
        return "rest-flag"
    return "il-midweek" if k.startswith("il-midweek") else "return-passed"


def returns_block(runs_file: str, skip: int, key: str = "returns"):
    """The last run row (after the first `skip`) that carries a returns block
    (IW1: or the afternoon run's "il_watch" block, key="il_watch")."""
    p = Path(runs_file)
    if not p.is_file():
        return None
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()[skip:] if x.strip()]
    blocks = [r[key] for r in rows if r.get(key) is not None]
    return blocks[-1] if blocks else None


def _all(block) -> list:
    """Every flag the run lists, except (ID2) one Nick kept as is in his GM ("kept": the nightly's mark,
    open_flags.mark_kept): not listed, so its issue closes the next night. IW2: a mid-week IL issue stays listed
    when he marked the player benched in his GM (its "kept"): its issue still comments each new start and closes the
    night after the next window, as IW1's (handoff IW2 s.1: "nothing about IW1's issue changes")."""
    b = block or {}
    return [i for i in list(b.get("issues") or []) + list(b.get("rest_issues") or [])
            + list(b.get("il_issues") or []) if not i.get("kept") or str(i.get("kind") or "").startswith("il-midweek")]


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
    if removed and not str(hit.get("kind", "")).startswith(("rest", "il-")):
        out.append("Removed tonight (no O/OFS tag in Yahoo): "
                   + ", ".join(f"{r['player']} (back {r['return_date'][5:]})" for r in removed) + ".")
        out.append("")
    if run_url:
        out.append(f"Run: {run_url}")
    return "\n".join(out) + "\n"


def comment(block, title: str) -> str:
    """IW1: the text an open mid-week IL issue gets as a comment tonight (its starts line), or "" (nothing new
    to say). The workflow posts it only when the issue's body and comments don't already hold this exact text.
    IW2: and his starting slot today, before tip ("He's in a starting slot tonight (UTIL, vs BOS 7:00 PM). Bench him
    before tip."), after the starts line: a day's warning is new text once."""
    hit = next((i for i in _all(block) if i["title"] == title), None)
    if hit is None:
        raise SystemExit(f"no issue titled {title!r} in the run")
    return " ".join(x for x in (str(hit.get("starts_line") or ""), str(hit.get("tonight_line") or "")) if x)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=("titles", "labelled", "body", "comment"))
    ap.add_argument("--runs-file", required=True)
    ap.add_argument("--skip", type=int, default=0)
    ap.add_argument("--title")
    ap.add_argument("--run-url", default="")
    ap.add_argument("--key", default="returns", choices=("returns", "il_watch"))
    a = ap.parse_args(argv)
    block = returns_block(a.runs_file, a.skip, a.key)
    if a.what == "titles":
        sys.stdout.write("".join(t + "\n" for t in titles(block)))
    elif a.what == "labelled":
        sys.stdout.write("".join(f"{lb}\t{t}\n" for lb, t in labelled(block)))
    elif a.what == "comment":
        c = comment(block, a.title or "")
        sys.stdout.write(c + "\n" if c else "")
    else:
        sys.stdout.write(body(block, a.title or "", a.run_url))
    return 0


if __name__ == "__main__":
    sys.exit(main())
