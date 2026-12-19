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

ID2 (claude/HANDOFF_ID2_EVERY_FLAG_A_GM_CARD_2026-12-11.md; Nick 12-11): EVERY
OPEN FLAG IS ALSO A CARD IN NICK'S GM (modules/flag_cards, modules/injury_drafts
.run). This module stays the one list of "what needs Nick":
    signature(issue)   what the flag is about, as it stands tonight (the kind,
                       the player folded, and the facts its question rests on:
                       a passed return date and his tag; a rest pattern's
                       count and its latest sat night; a review date and the
                       entry's shape). A changed signature is a new question.
    flag_key(issue)    its 12-hex hash: the card carries it, so the card and
                       the hub's row are the same flag.
    kept(issue, acks)  "Keep it as is" was saved on this flag's card (an
                       acknowledgement in output/injury_drafts.json, written by
                       the card's Save: modules/gm_moves.apply_injury). It holds
                       while the signature is the same: the flag is QUIET (no
                       row on the hub, no card) until something changes.
    open_now(...)      the open flags, kept ones left out: the cards' list and
                       the hub's rows are this one list.
hub_view(..., acks) leaves out kept flags (acks: the record's, when the hub's
build passes them; else the run's own "kept" marks, nightly's mark_kept).
Each row carries its "key" (the card's flag key).

IW2 (claude/HANDOFF_IW2_IL_ALERTS_HUB_AND_GM_2026-12-19.md; Nick 12-19): THE
MID-WEEK IL CHANGE IS A FLAG TOO (kind "il-midweek": modules/il_watch's issues,
the block's "il_issues"; its failure issue is no flag). One flag in three
places: the GitHub issue (IW1, unchanged), the hub's row, the GM card.
    entries     none: nothing is typed (the row has no Copy; its card's
                choices are "Benched, {manager} told" and "Keep it open")
    why         il_watch's own line ("Taken off IL Thu 01-31 (Ike Moss to IL),
                a mid-week day. Keep him on the bench through Sun 02-03 and
                tell Dana.")
    still_open  while il_watch lists it, and until the window after it has
                passed: open through the next window's day, gone the day after
                (the nightly after the window no longer lists it either)
    signature   the team, the player, the change's day and week, the players
                sent down, the days the same change came again, THE START DAYS
                and "tonight" (the day he sits in a starting slot before tip,
                the afternoon's warning): a new start is a new question
    kept        "Benched, {manager} told" is the existing acknowledgement, on
                this flag's key. It also holds for a later signature of the
                SAME CHANGE with no start it didn't know of: an ack's starts
                cover the starts now, and tonight is none or the ack's own
                (il_covers). So the card stays quiet until he starts again,
                or sits in a starting slot on a day the ack didn't see. An
                acknowledgement carries no signature: acks_of and
                with_signatures add its card's (output/injury_drafts.json).
summary's head: the IL changes first, counted on their own ("1 mid-week IL
change"), then "N need an entry" for the rest.
latest_block(base, il_watch): an afternoon run's newer IL check (its row's
"il_watch" block) stands in for the last nightly's il_issues, so the hub and
the cards show what the afternoon found before tip.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import List, Optional, Tuple

NEW_ISSUE_URL = "https://github.com/nickrolen/newsletter-state/issues/new"
IL = "il-midweek"                # IW2: modules/il_watch.KIND
KINDS = ("return-passed", "rest-flag", "rest-review", "rest-ofs", IL)
CHECK_FAILED = "The rest-pattern check failed last night"
IL_CHECK_FAILED = "The mid-week IL check failed on the last run"          # IW2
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
    if k == IL:
        return []                                                     # IW2: nothing to type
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
    if k == IL:                                                       # IW2: il_watch's own words
        return str(issue.get("why") or str(issue.get("title") or "").split(": ", 1)[-1])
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
    """Every flag in a run's returns block, in its order (return dates first). IW2: then the mid-week IL changes
    (il_issues of kind il-midweek; the check's own failure issue is no flag)."""
    b = block or {}
    return (list(b.get("issues") or []) + list(b.get("rest_issues") or [])
            + [i for i in b.get("il_issues") or [] if i.get("kind") == IL])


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
    if k == IL:                                                       # IW2: through the next window's day
        last = issue.get("next_window") or issue.get("week_end")
        return last is None or today <= date.fromisoformat(str(last)[:10])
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


def _fold(name) -> str:
    from .move_ledger import _fold as f
    return f(str(name))


def signature(issue: dict) -> dict:
    """ID2: what the flag is about tonight (the module docstring). Same signature, same question."""
    k, p = kind_of(issue), str(issue.get("player") or "")
    if not p:
        raise FlagError(f"a flag with no player ({issue.get('title')!r})")
    sig = {"kind": k, "player": _fold(p)}
    if k == "return-passed":
        sig.update(return_date=str(issue.get("return_date") or "")[:10] or None, tag=issue.get("tag"))
    elif k == "rest-flag":
        sat = [str(d)[:10] for d, s in (issue.get("recent") or []) if s]
        sig.update(last=list(issue.get("last") or []) or None, last_sat=sat[-1] if sat else None)
    elif k == "rest-review":
        sig.update(review_on=str(issue.get("review_on") or "")[:10] or None, form=issue.get("form"))
    elif k == IL:                                                     # IW2: the change, and every start
        tn = issue.get("tonight") or {}
        sig.update(manager=str(issue.get("manager") or ""), day=str(issue.get("day") or "")[:10],
                   week=issue.get("week"), brought_up=bool(issue.get("brought_up")),
                   sent_down=sorted(_fold(x) for x in issue.get("sent_down") or []),
                   again=sorted(str(x)[:10] for x in issue.get("again") or []),
                   starts=sorted(str(x["day"])[:10] for x in issue.get("starts") or []),
                   tonight=str(tn.get("day"))[:10] if tn.get("day") else None)
    return sig


def flag_key(issue: dict) -> str:
    """ID2: the flag's 12-hex key (its signature's hash): the card carries it."""
    return hashlib.sha256(json.dumps(signature(issue), sort_keys=True).encode()).hexdigest()[:12]


def _change(sig: dict) -> tuple:
    """IW2: which mid-week change a signature is about (everything but its starts, again days and tonight)."""
    return tuple(sig.get(x) if not isinstance(sig.get(x), list) else tuple(sig[x])
                 for x in ("kind", "manager", "player", "day", "week", "brought_up", "sent_down"))


def il_covers(acked: dict, now: dict) -> bool:
    """IW2: an acknowledgement on signature `acked` still holds for signature `now` of the same change: every start
    and every "again" day now was on the card he answered, and tonight is none, or the day that card warned of (or
    one it already had as a start). A new start, a new change or a new day in a starting slot is a new question."""
    if acked.get("kind") != IL or now.get("kind") != IL or _change(acked) != _change(now):
        return False
    if not set(now.get("starts") or ()) <= set(acked.get("starts") or ()):
        return False
    if not set(now.get("again") or ()) <= set(acked.get("again") or ()):
        return False
    t = now.get("tonight")
    return t is None or t == acked.get("tonight") or t in (acked.get("starts") or ())


def kept(issue: dict, acks) -> bool:
    """ID2: "Keep it as is" was saved on this flag's card, for this very signature. IW2: or, a mid-week IL change,
    "Benched" on an earlier card of the same change that covers it (il_covers; the ack's "signature", added by
    with_signatures)."""
    k = flag_key(issue)
    if any(isinstance(a, dict) and a.get("flag_key") == k for a in (acks or ())):
        return True
    if kind_of(issue) != IL:
        return False
    now = signature(issue)
    return any(isinstance(a, dict) and isinstance(a.get("signature"), dict) and il_covers(a["signature"], now)
               for a in (acks or ()))


def with_signatures(acks, cards) -> list:
    """IW2: the acknowledgements, each mid-week IL one with its card's signature (the drafts record's flag_cards, by
    the ack's card key; kept 60 days, longer than any IL flag lives). Copies: the record is not changed."""
    by = {c.get("key"): c for c in cards or () if isinstance(c, dict)}
    out = []
    for a in acks or ():
        c = by.get(a.get("key")) if isinstance(a, dict) else None
        if c is not None and a.get("kind") == IL and isinstance(c.get("signature"), dict):
            a = {**a, "signature": c["signature"]}
        out.append(a)
    return out


def mark_kept(block, acks):
    """ID2: the run's block with each kept flag marked "kept": True (the nightly marks them, so the
    flag's GitHub issue closes and the hub's line skips them without the record). Returns the block."""
    for i in flags(block):
        if kept(i, acks):
            i["kept"] = True
        else:
            i.pop("kept", None)
    return block


def acks_of(base):
    """ID2: the drafts record's acknowledgements (output/injury_drafts.json "acks"), or None when it can't be read
    (the hub then falls back to the run's own "kept" marks). SOFT: never raises."""
    try:
        from .injury_drafts import read_record
        rec = read_record(base)
        return with_signatures(rec.get("acks") or [], rec.get("flag_cards") or [])           # IW2
    except Exception:                                                # noqa: BLE001 -- a flag shows rather than hides
        return None


def open_now(block, blob: dict, today: date, acks=None) -> list:
    """ID2: the open flags (still_open), kept ones left out (acks given: the record's; None: the
    block's own "kept" marks). The cards' list and the hub's rows are this one list."""
    out = []
    for i in flags(block):
        if not still_open(i, blob, today):
            continue
        if (kept(i, acks) if acks is not None else bool(i.get("kept"))):
            continue
        out.append(i)
    return out


def summary(rows: list, error: Optional[str], il_error: Optional[str] = None) -> str:
    """The closed line: "3 need an entry · 1 return date passed · 2 rest patterns". IW2: the mid-week IL changes
    first, counted on their own: "1 mid-week IL change · 3 need an entry · ..." (they need an action, not an entry)."""
    def n_of(k):
        return sum(1 for r in rows if r["kind"] in k)

    def part(n, one, many):
        return f"{n} {one if n == 1 else many}" if n else None
    bits = [part(n_of(("return-passed",)), "return date passed", "return dates passed"),
            part(n_of(("rest-review", "rest-ofs")), "rest entry to check", "rest entries to check"),
            part(n_of(("rest-flag",)), "rest pattern", "rest patterns")]
    il, n = n_of((IL,)), sum(1 for r in rows if r["kind"] != IL)
    head = ([part(il, "mid-week IL change", "mid-week IL changes")] if il else []) \
        + ([f"{n} need{'s' if n == 1 else ''} an entry"] if n else [])
    tail = (["rest check failed"] if error else []) + (["IL check failed"] if il_error else [])
    return " · ".join(head + [b for b in bits if b] + tail)


def hub_view(block, blob: dict, today: date, acks=None) -> dict:
    """{"rows": [{"player", "kind", "why", "entries": [[label, entry]], "key"}],
    "summary", "check_failed", "new_issue"}: the open flags of a run's returns block,
    the answered ones dropped, and (ID2) the kept ones (open_now). rows [] and
    check_failed None: nothing to show. "key": the flag's card (flag_key)."""
    rows = []
    for i in open_now(block, blob, today, acks):
        rows.append({"player": str(i["player"]), "kind": kind_of(i), "why": why(i),
                     "entries": [[lab, e] for lab, e in entries(i)], "key": flag_key(i)})
        if rows[-1]["kind"] == IL:                                    # IW2: the manager and the chips
            rows[-1].update(manager=str(i.get("manager") or ""),
                            chips=[{"text": str(c["text"]), "hot": bool(c.get("hot"))} for c in i.get("chips") or []])
    rows = [r for r in rows if r["kind"] == IL] + [r for r in rows if r["kind"] != IL]          # IW2: first
    err = CHECK_FAILED if (block or {}).get("rest_flags_error") else None
    il_err = IL_CHECK_FAILED if (block or {}).get("il_watch_error") else None
    failed = " ".join(x + "." for x in (err, il_err) if x) or None
    return {"rows": rows, "summary": summary(rows, err, il_err), "check_failed": failed if il_err else err,
            "il_count": sum(1 for r in rows if r["kind"] == IL), "new_issue": NEW_ISSUE_URL}


def latest_block(base, il_watch: Optional[dict] = None) -> Optional[dict]:
    """The latest run row's returns block (output/nightly_runs.jsonl), or None. IW2: an afternoon run's IL check
    newer than that row (its "il_watch" block), or this run's own (il_watch, not yet written), stands in for the
    block's il_issues: the same check, a few hours later, with today's starting slots (with_il_watch)."""
    from pathlib import Path
    from .jsonl_log import read_rows
    block, newer = None, None
    for r in reversed(read_rows(Path(base) / "output" / "nightly_runs.jsonl")):
        if r.get("returns") is not None:
            block = r["returns"]
            break
        if newer is None and r.get("il_watch") is not None:
            newer = r["il_watch"]
    for w in (newer, il_watch):
        if w is not None:
            block = with_il_watch(block, w)
    return block


def with_il_watch(block: Optional[dict], il_watch: dict) -> dict:
    """IW2: a copy of the returns block with il_watch's IL issues (and its error) in place of its own."""
    out = {k: v for k, v in (block or {}).items() if k not in ("il_issues", "il_watch_error")}
    if il_watch.get("il_issues"):
        out["il_issues"] = list(il_watch["il_issues"])
    if il_watch.get("il_watch_error"):
        out["il_watch_error"] = il_watch["il_watch_error"]
    return out
