"""
open_flags.py -- HF1 (Nick, 12-03: "Let's get those flags on the hub
somewhere"): the flags the nightly raises as GitHub issues, their exact phone
entries, and whether each is still open.

THE FLAGS (the nightly's "returns" block, modules/nightly.step_returns; one
GitHub issue each, scripts/returns_issue.py):
    return-passed   an injury entry's return date passed and Yahoo still has
                    him O/OFS, or his tag is unknown ("issues"; rows from
                    before HF1 carry no "kind": they are this kind)
    rest-flag       the data's back-to-back pattern (modules/rest_patterns)
    rest-review     a rest entry due for review
    rest-ofs        a rest entry for a player Yahoo tags OFS
The rest ones ride in "rest_issues". The removed entries ("removed") and
TO1's unconfirmed O are not flags: nothing is asked.

ONE DEFINITION OF THE ENTRIES: entries(issue) is the [(label, entry)] list.
The issue bodies (nightly.step_returns, nightly._rest_issues,
rest_patterns.body) print it through entries_md(); the hub's Copy buttons
print it as is. Each entry is a phone_entries title (MM/DD: Nick types the
day). Never a second copy of the grammar.

STILL OPEN (still_open): the hub reads the latest run's block, then drops
every flag Nick has answered since, against INJURY_OVERRIDES as it stands at
this hub build:
    return-passed   open while he has an injury entry whose return date is
                    before today (pushed to today or later, or removed: gone)
    rest-flag       open while he has no rest entry and no "no entry" that
                    still holds (rest_patterns.no_entry_holds, the one
                    definition of "strengthened", on the flag's own second
                    nights; a row from before HF1 has none: any "no entry"
                    holds)
    rest-review     open while his rest entry is due (absence.rest_entry_due):
                    a new review date, a new shape or a removal clears it
    rest-ofs        open while he has a rest entry
So an answer clears the hub's line at the next hub build (an entry's refresh
builds the hub), not the next night. The GitHub issue still closes the night
after (returns_issue's close-when-not-listed rule).

hub_view(block, blob, today) is the hub's {"rows", "summary", "check_failed"};
nothing shows when both are empty. Shown only to "I'm <commissioner>"
(modules/hub_v2/page.py, client side like the picker itself: the flags name
players and dates, nothing private).
"""

from __future__ import annotations

from datetime import date
from typing import List, Optional, Tuple

NEW_ISSUE_URL = "https://github.com/nickrolen/newsletter-state/issues/new"
KINDS = ("return-passed", "rest-flag", "rest-review", "rest-ofs")
CHECK_FAILED = "The rest-pattern check failed last night"
ONE_IN = 4                       # "now and then": the issue bodies' 1 in 4 since IA2


class FlagError(ValueError):
    """A flag the hub can't read (an unknown kind, no player)."""


def kind_of(issue: dict) -> str:
    k = issue.get("kind") or "return-passed"
    if k not in KINDS:
        raise FlagError(f"unknown flag kind {k!r} ({issue.get('title')!r})")
    return k


def _md(iso) -> Optional[str]:
    if not iso:
        return None
    d = date.fromisoformat(str(iso)[:10])
    return f"{d.month:02d}-{d.day:02d}"


def entries(issue: dict) -> List[Tuple[str, str]]:
    """[(label, phone entry)] that answer the flag, best first."""
    k, p = kind_of(issue), str(issue.get("player") or "")
    if not p:
        raise FlagError(f"a flag with no player ({issue.get('title')!r})")
    if k == "return-passed":
        return [("Push the date", f"Injury: {p} back MM/DD"), ("Or remove it", f"Injury remove: {p}")]
    if k == "rest-flag":
        return [("Every second night", f"Rest: {p} b2b"), ("Now and then", f"Rest: {p} 1 in {ONE_IN}"),
                ("Not a pattern: stop asking", f"Rest: {p} no entry")]
    if k == "rest-review":
        form = issue.get("form")
        out = [("Keep it", f"Rest: {p} {form} review MM/DD")] if form else []
        other = f"1 in {ONE_IN}" if form == "b2b" else "b2b"
        return out + [("Change it", f"Rest: {p} {other}"), ("Stop it", f"Rest remove: {p}")]
    return [("Remove it", f"Rest remove: {p}")]                       # rest-ofs


def entries_md(issue: dict) -> str:
    """The entries as the issue bodies print them (Markdown)."""
    return "To answer, open a new issue with one of these as its title:\n" + "\n".join(
        f"- {lab}: `{e}`" for lab, e in entries(issue))


def why(issue: dict) -> str:
    """One plain line: why the flag is up."""
    k = kind_of(issue)
    if k == "return-passed":
        md = _md(issue.get("return_date"))
        tag = issue.get("tag")
        return (f"Return date {md} passed; "
                + (f"Yahoo still has him {tag}." if tag else "his Yahoo tag is unknown."))
    if k == "rest-flag":
        last = issue.get("last")
        if last:
            return f"Sat {last[0]} of his last {last[1]} back-to-back second nights."
        return "Keeps sitting back-to-back second nights."
    if k == "rest-review":
        md = _md(issue.get("review_on"))
        return f"Rest entry due for review ({md})." if md else "Rest entry due for review."
    return "Rest entry, but Yahoo has him out for the season."


def flags(block) -> list:
    """Every flag in a run's returns block, in its order (return dates first)."""
    b = block or {}
    return list(b.get("issues") or []) + list(b.get("rest_issues") or [])


def _find(rows, name: str):
    from .data_loader import PlayerIndex
    idx = PlayerIndex({str(e.get("player_name")): i for i, e in enumerate(rows or [])})
    hit = idx.canonical(name)
    return None if hit is None else rows[dict.__getitem__(idx, hit)]


def still_open(issue: dict, blob: dict, today: date) -> bool:
    """Is the flag unanswered, against INJURY_OVERRIDES as it stands (`blob`,
    names as written) on `today` (the league clock)? The module docstring."""
    from . import absence, rest_patterns as rp
    k, p = kind_of(issue), str(issue.get("player") or "")
    blob = blob or {}
    if k == "return-passed":
        e = _find(blob.get("players"), p)
        if e is None:
            return False
        rd = absence.parse_return_date(e.get("return_date"), p)
        return rd is not None and rd < today
    rest = _find(blob.get("rest"), p)
    if k == "rest-flag":
        if rest is not None:
            return False
        ne = _find(blob.get("rest_no_entry"), p)
        return ne is None or not rp.no_entry_holds(rp.no_entry_on(ne), issue.get("recent"))
    if rest is None:
        return False
    if k == "rest-review":
        return absence.rest_entry_due(rest, today)
    return True                                                       # rest-ofs


def summary(rows: list, error: Optional[str]) -> str:
    """The closed line: "3 need an entry · 1 return date passed · 2 rest patterns"."""
    def n_of(k):
        return sum(1 for r in rows if r["kind"] in k)

    def part(n, one, many):
        return f"{n} {one if n == 1 else many}" if n else None
    bits = [part(n_of(("return-passed",)), "return date passed", "return dates passed"),
            part(n_of(("rest-review", "rest-ofs")), "rest entry to check", "rest entries to check"),
            part(n_of(("rest-flag",)), "rest pattern", "rest patterns")]
    head = [f"{len(rows)} need{'s' if len(rows) == 1 else ''} an entry"] if rows else []
    tail = ["rest check failed"] if error else []
    return " · ".join(head + [b for b in bits if b] + tail)


def hub_view(block, blob: dict, today: date) -> dict:
    """{"rows": [{"player", "kind", "why", "entries": [[label, entry]]}],
    "summary", "check_failed", "new_issue"}: the open flags of a run's returns block,
    the answered ones dropped. rows [] and check_failed None: nothing to show."""
    rows = []
    for i in flags(block):
        if not still_open(i, blob, today):
            continue
        rows.append({"player": str(i["player"]), "kind": kind_of(i), "why": why(i),
                     "entries": [[lab, e] for lab, e in entries(i)]})
    err = CHECK_FAILED if (block or {}).get("rest_flags_error") else None
    return {"rows": rows, "summary": summary(rows, err), "check_failed": err, "new_issue": NEW_ISSUE_URL}


def latest_block(base) -> Optional[dict]:
    """The latest run row's returns block (output/nightly_runs.jsonl), or None."""
    from pathlib import Path
    from .jsonl_log import read_rows
    for r in reversed(read_rows(Path(base) / "output" / "nightly_runs.jsonl")):
        if r.get("returns") is not None:
            return r["returns"]
    return None
