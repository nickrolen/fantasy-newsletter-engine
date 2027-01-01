"""
gm_moves.py -- moves through each manager's hub GM (GM4; LEAGUE_RULES rule 17;
claude/HANDOFF_GM4_MOVES_THROUGH_THE_GM_2026-12-07.md; HUB_GM_CHAT_DESIGN s.10).

    check(base, manager, text, pending, now)   the DRY RUN: every check the apply makes, nothing written
    apply_receipt(base, receipt, now)          a confirmed receipt into the ledger (or the trade block)
    issue_payload(act)                         Nick's GitHub issue for it: the title is the group-chat post
    fetch_job / post_check / fetch_receipts / post_applied     the Worker (the upload token)
    finish(actions, committed, ...)            after the entry's commit: Nick's issues and the callbacks

THE FLOW. The manager asks his GM; the GM writes the move in the ledger grammar and
calls propose_move. The Worker stores a check job and starts ask.yml's `check` job
with ONLY its id. That job (scripts/ask.py gm-check, read-only) fetches the move and
the Worker's pending receipts by the id, runs check() and posts the result back. The
Confirm card is the Worker's. On Confirm the Worker stores the receipt (a 4-character
code and the Worker's time: the claim's time, rule 17) and starts entry.yml's
`gm-move` job (run.yml, mode refresh) with the receipt's id; scripts/apply_entry.py
fetches it, applies it with apply_receipt() (claimed_at = the receipt's time), the
state is committed, and finish() opens Nick's issue (its title is the post he pastes
into the iMessage group) and tells the Worker "applied" or "needs Nick".

ONE DEFINITION. check() and apply_receipt() call the same functions:
  a move   move_ledger.make_entry (parse, resolve_name through PlayerIndex, free agent
           and not reserved, adds left in the claim week through add_budget_week's
           counter, IL eligibility and open slots, the window and joining day, the
           deadline) -- check() calls it and writes nothing; the apply calls
           move_ledger.add, which calls it and then writes;
  a block  trade_block.apply (dry_run=True for the check).
The Worker holds no check of its own (a source test pins it): it compares only its
own receipts (the same player, the same manager) and the card's expiry.

THE PENDING RECEIPTS. A receipt confirmed but not yet in the ledger binds from its
time (rule 17), so check() runs every pending receipt the Worker sends through
make_entry first, oldest first, as the ledger will hold them; a receipt already in
the ledger (its "gm" code) is skipped, and one the ledger refuses (a race with
Nick's own entry: Nick rules) is skipped and named in "pending_skipped".

AUTHORIZATION (invariant 12's second door, scripts/apply_entry.py). A receipt is
applied only when fetched from the Worker by its id with the upload token, and only
when the manager in its entry text is the receipt's own manager (a manager moves
only his own team). Trades, injury, rest and journal entries never go through it.

PRIVACY. The move text is never a workflow input, an env value or a log line: the
jobs carry only the id, the engine's own output is swallowed (the callers), and the
scripts print the id or the receipt code, the verdict and seconds. Nick's issue
title is the post itself (it is meant for the group chat).

GM5 (claude/HANDOFF_GM5_NICKS_GM_MOVES_IN_2026-12-07.md): THE JOURNAL. The
commissioner's GM proposes a journal line (propose_journal; no check job: the
journal's only rule is gm_journal.parse, run here at the apply), he taps Save, and
the receipt (kind "journal") comes through this same pipeline. apply_receipt
applies it only when its manager is the league config's commissioner (any other
manager's: NEEDS NICK, nothing written); gm_journal.parse refuses a bad line
("refused": the card reads "Not saved: <the reason>"); applied_gm makes it
idempotent. The journal is private: no group-chat post and no issue (only a NEEDS
NICK one, whose title and body never carry the line), and the line is never in a
result's "post", a log line or the Worker callback.

G3c (claude/HANDOFF_G3C_NICKS_QUEUED_WINDOW_MOVES_2026-12-07.md): THE QUEUE. The commissioner's GM
proposes a queued WINDOW move ("Nick queue: +A -B; if gone: +C", or "Nick queue cancel: Q3") with
propose_queue (his tool only, live whatever MOVES_LIVE says: it is not a chat move). It goes through
GM4's check job: check() runs move_ledger.make_queue (the queue's one check: the next window's week,
its adds left, not reserved by a chat claim, the roster after that window) and writes nothing. His
Confirm is GM4's receipt; the apply (apply_queue) writes the queue row through move_ledger.add_queue
with the receipt's time, only when its manager is the commissioner (any other: NEEDS NICK, nothing
written). A queued move is private until the window: no group-chat post, no issue (only a NEEDS NICK
one, whose title never carries the move), and a refusal at the apply (its window opened since the
check) is "refused": the card reads "Not queued: <the reason>". It reserves nobody, so a queue
receipt is never in another GM's pending list and never another manager's conflict.

ID1 (claude/HANDOFF_ID1_DRAFTED_INJURY_ENTRIES_2026-12-09.md): A DRAFTED INJURY ENTRY. The nightly drafts
injury entries (modules/injury_drafts) and pushes them to the Worker; the commissioner's GM shows a card per
draft, and his Save is a GM4 receipt of kind "injury" (no check job: the drafts step pre-checked the line).
apply_injury writes it only when its manager is the commissioner (any other: NEEDS NICK, nothing written),
through scripts/apply_entry.injury_change and overrides.apply -- the same path, and the same overrides.py
checks, as Nick's phone issue -- with the receipt's time and "GM draft #K7Q2" as the history row's `by`
(idempotent on it). A line the checks refuse now (a date passed since the draft) is "refused": the card reads
"Not saved: <the reason>". No group-chat post and no issue (an injury entry is Nick's own), only a NEEDS NICK
one. It prices like a phone entry (not facts-only).

ID2 (claude/HANDOFF_ID2_EVERY_FLAG_A_GM_CARD_2026-12-11.md; Nick 12-11): A FLAG CARD. Every open flag on the
hub's Home line is also a card in his GM (modules/flag_cards), with the flag's own choices; his Save on one choice
is the same receipt (kind "injury"), its text the chosen line, and the receipt says it is a flag card ("card":
"flag", its "key"). apply_injury takes the card's forms (injury_drafts.CARD_FORMS: a return date, a removal, a
rest entry, its removal, a rest flag's "no entry") through the same injury_change and overrides.apply, `by`
"GM card #K7Q2". "Keep it as is" (text flag_cards.KEEP_PREFIX + the player) writes no entry: it records the
acknowledgement (injury_drafts.record_ack) that quiets the flag until it changes. A "no entry" and a Keep change
no price ("facts_only"); every other choice prices like a phone entry.

V5 (claude/HANDOFF_V5_TEAM_STATUS_2026-12-10.md; Nick 12-08): A TEAM STATUS. Every manager's GM offers
"Set your team status to Rebuild?" (propose_status, no check job: modules/team_status is the rule, run
here at the apply); his Save is a GM4 receipt of kind "status" whose text the Worker writes from HIS
signed-in session ("Status: Hayden Rebuild"). apply_status writes config/TEAM_STATUS.json through
team_status.apply_receipt, only for the receipt's own manager (a text naming anyone else: NEEDS NICK,
nothing written), idempotent on the code. A status is public (the hub shows it), but it is not a move:
no group-chat post and no issue (only a NEEDS NICK one). It changes no line and no title odds
(facts-only); Advice reads it at its next pricing run.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta, time as dtime
from pathlib import Path

JOB_RE = re.compile(r"^[A-Za-z0-9_-]{22}$")              # the Worker's ids (16 random bytes, base64url)
CODE_RE = re.compile(r"^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{4}$")   # = move_ledger.GM_CODE_RE (a test pins it)
VALID_FOR = timedelta(minutes=15)                         # a check's Confirm card (the handoff)
LABEL = "gm-move"
NEEDS_LABEL = "needs-ruling"
NEEDS = "NEEDS NICK"
POST_LINE = "Paste the title into the group chat, then close this issue."
TITLE_CHARS = 256                                        # GitHub's limit
REASON_CHARS = 600
NOT_THROUGH_GM = ("only his own claims, drops, IL plans and trade block go through the GM: trades go through "
                  "G2, and injury and rest entries are Nick's")


class GmMoveRefused(ValueError):
    """Not a move this manager can make through his GM; the message says why."""


class JobError(RuntimeError):
    """The Worker or GitHub couldn't be reached, or refused."""


# =============================================================================
# the text
# =============================================================================

def _strip_forms(text: str) -> str:
    """The refusal's own words, without the grammar's list of forms."""
    s = str(text)
    for cut in ("\n\nAccepted forms:", "\n\nThe forms:", "\n\nThe form:"):
        s = s.split(cut)[0]
    return s.strip()[:REASON_CHARS]


def parse_text(text: str, manager: str, managers) -> dict:
    """phone_entries.parse_title's form of `text`, refused unless it is `manager`'s own
    move ("<Manager> move: ...") or his own trade block ("Block: <Manager> ...")."""
    from . import phone_entries as pe
    if not isinstance(text, str) or not text.strip() or "\n" in text.strip():
        raise GmMoveRefused("one move, on one line")
    if manager not in managers:
        raise GmMoveRefused(f"{manager!r} is not one of the league's managers")
    try:
        p = pe.parse_title(text.strip(), list(managers))
    except pe.TitleRefused as e:
        raise GmMoveRefused(_strip_forms(e)) from None
    if p["kind"] == "ledger":
        if p["parsed"]["kind"] != "move":
            raise GmMoveRefused(NOT_THROUGH_GM)
        owner = p["parsed"]["manager"]
    elif p["kind"] == "queue":                         # G3c: the commissioner's queued window move
        owner = p["parsed"]["manager"]
    elif p["kind"] == "block":
        owner = p["manager"]
    else:
        raise GmMoveRefused(NOT_THROUGH_GM)
    if owner != manager:
        raise GmMoveRefused(f"a manager moves only his own team: this receipt is {manager}'s and the entry "
                            f"names {owner}")
    return p


def move_parts(parsed: dict) -> list:
    """["+Chet Holmgren", "-Marcus Smart", "IL+Paolo Banchero", ...]: ledger_comment's order."""
    return ([f"+{n}" for n in parsed["add"]] + [f"-{n}" for n in parsed["drop"]]
            + [f"IL+{n}" for n in parsed["il_place"]] + [f"IL-{n}" for n in parsed["il_activate"]]
            + [f"+{n} to IL" for n in parsed.get("add_il") or []])


def canonical_move(manager: str, parsed: dict) -> str:
    """The entry text with every name resolved: what the receipt stores and the apply re-checks."""
    return f"{manager} move: {' '.join(move_parts(parsed))}"


def _md(d) -> str:
    return f"{d:%a %m-%d}"


def _hm(t: datetime) -> str:
    return f"{t:%I:%M %p}".lstrip("0")


def describe_move(manager: str, row: dict, adds_left) -> dict:
    """{"body", "what", "when"} for a ledger row: the post's middle and the card's line."""
    from . import move_ledger as ml
    from datetime import date
    q = row["parsed"]
    wday = date.fromisoformat(row["window"])
    body = " ".join(move_parts(q))
    if ml.entry_adds(q):
        what = f"claim, joins {_md(wday)}"
        when = f"joins {_md(wday)} · uses your week-{row['claim_week']} add ({adds_left} left)"
    else:
        what = f"at the {_md(wday)} window"
        when = f"at the {_md(wday)} window · no add used"
    return {"body": body, "what": what, "when": when}


def describe_block(ch: dict) -> dict:
    from .phone_entries import BLOCK_TEXT
    if ch["action"] == "mode":
        body = f"trade block: {ch['mode']}"
    elif ch["action"] == "clear":
        body = "trade block: clear"
    elif ch["action"] == "looking":                      # R2a: his "looking for" line, or its clear
        body = f"trade block: looking for {ch['text']}" if ch.get("text") else "trade block: looking for clear"
    else:
        body = f"trade block: {BLOCK_TEXT[ch['action']]} {', '.join(ch['players'])}"
    return {"body": body, "what": "now", "when": "his trade block · changes now · no add used"}


def post_body(manager: str, d: dict) -> str:
    """"Hayden: +Chet Holmgren to IL (claim, joins Mon 12-14)" -- the post without its receipt."""
    return f"{manager}: {d['body']} ({d['what']})"


def post_text(body: str, code: str, at: datetime) -> str:
    """The group-chat post (Nick's issue title): "<body> · GM #K7Q2 · 2:14 PM" (the receipt's time,
    Pacific). The Worker's pending list writes the same line (src/moves.js postLine)."""
    return f"{body} · GM #{code} · {_hm(at)}"


def league_time(text: str) -> datetime:
    """An ISO time with a zone (the Worker's "Z") on the league clock. RAISES ValueError without one."""
    from .league_clock import league_tz
    t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError(f"{text!r} carries no time zone")
    return t.astimezone(league_tz())


# =============================================================================
# the check (read-only) and the apply
# =============================================================================

def _week_end(world, week: int) -> datetime:
    """The league-clock midnight that ends fantasy week `week` (a Sunday 11:58 PM claim counts in it, rule 7)."""
    from .league_clock import league_tz
    return datetime.combine(world.weeks[week][1] + timedelta(days=1), dtime(0, 0), tzinfo=league_tz())


def _pending_rows(ml, world, rows, states, pending, have) -> tuple:
    """The rows with the Worker's pending receipts entered, oldest first, as the ledger will hold them
    (G3c: a queue receipt as its queue row, through make_queue)."""
    seen, skipped = [], []
    for r in sorted(pending or [], key=lambda r: str(r.get("confirmed_at") or "")):
        code = r.get("code")
        if r.get("kind") not in ("move", "queue") or code in have or not CODE_RE.match(str(code or "")):
            continue
        try:
            make = ml.make_queue if r["kind"] == "queue" else ml.make_entry
            kw = ({"queued_at": league_time(r["confirmed_at"])} if r["kind"] == "queue"
                  else {"claimed_at": league_time(r["confirmed_at"])})
            row = make(world, r["text"], rows, states, entered_by=f"GM #{code} ({r.get('manager')})", gm=code, **kw)
        except (ml.EntryRefused, ml.LedgerError, ValueError, KeyError):
            skipped.append(code)
            continue
        rows = rows + [row]
        seen.append(code)
    return rows, seen, skipped


def check(base_path, manager: str, text: str, pending=(), now: datetime = None, world=None) -> dict:
    """The DRY RUN of one move through the GM: {"verdict": "ok", ...} or {"verdict": "refused",
    "reason": the ledger's own words} or {"verdict": "error", "reason"}. Writes nothing. Never raises."""
    from . import move_ledger as ml, phone_entries as pe, trade_block as tb
    from .data_loader import MANAGERS
    from .league_clock import league_now
    base = Path(base_path)
    now = now or league_now()
    try:
        p = parse_text(text, manager, list(MANAGERS))
        if p["kind"] == "block":
            ch = tb.apply(base, p, issue=None, created_at=now, now=now, by=f"GM check ({manager})",
                          dry_run=True)
            canon = pe.format_title({**p, "players": ch["players"]})
            d = describe_block(ch)
            return {"verdict": "ok", "kind": "block", "manager": manager, "text": canon, **d,
                    "post_body": post_body(manager, d), "players": [], "adds": [], "adds_left": None,
                    "il_slot": [], "checks": list(ch.get("notes") or []), "warnings": [],
                    "pending_seen": [], "pending_skipped": [], "checked_at": now.isoformat(timespec="seconds"),
                    "valid_until": (now + VALID_FOR).isoformat(timespec="seconds")}
        rows, states = ml.read_rows(base), ml.read_states(base)
        world = world or ml.World.from_base(base, now=now)
        have = {r.get("gm") for r in rows if r.get("gm")}
        rows, seen, skipped = _pending_rows(ml, world, rows, states, pending, have)
        if p["kind"] == "queue":                     # G3c
            return check_queue(ml, world, manager, text, rows, states, now, seen, skipped)
        first = ml.make_entry(world, text.strip(), rows, states, claimed_at=now,
                              entered_by=f"GM check ({manager})")
        canon = canonical_move(manager, first["parsed"])
        row = ml.make_entry(world, canon, rows, states, claimed_at=now, entered_by=f"GM check ({manager})")
        if row["parsed"] != first["parsed"]:          # the resolved text must check the same
            raise ml.EntryRefused("the move's names resolve differently once written out in full: write "
                                  "each player's full name")
    except (GmMoveRefused, ml.EntryRefused, tb.BlockRefused) as e:
        return {"verdict": "refused", "reason": _strip_forms(e)}
    except Exception as e:                           # noqa: BLE001 -- answered, never silent
        return {"verdict": "error", "reason": f"the engine failed ({type(e).__name__}: {e})"[:REASON_CHARS]}
    q = row["parsed"]
    adds = ml.entry_adds(q)
    left = None
    if adds:
        used = ml.adds_used(world, ml.entries(rows), states, row["claim_week"]).get(manager, [])
        left = world.budget - len(used) - len(adds)
    d = describe_move(manager, row, left)
    names = [n for k in ("add", "drop", "il_place", "il_activate", "add_il") for n in q.get(k) or []]
    until = min(now + VALID_FOR, _week_end(world, row["claim_week"]))
    return {"verdict": "ok", "kind": "move", "manager": manager, "text": canon, **d,
            "post_body": post_body(manager, d), "joins": row["window"], "claim_week": row["claim_week"],
            "window_week": row["window_week"], "adds": adds, "adds_left": left,
            "il_slot": list(q["il_place"]) + list(q.get("add_il") or []), "players": names,
            "checks": row["checks"], "warnings": row.get("warnings") or [], "pending_seen": seen,
            "pending_skipped": skipped, "checked_at": now.isoformat(timespec="seconds"),
            "valid_until": until.isoformat(timespec="seconds")}


def describe_queue(manager: str, row: dict, adds_left, ml) -> dict:
    """G3c: {"body", "what", "when"} for a queue row (or its cancel): the card's line. Never a post."""
    from datetime import date
    if row["row"] == "queue_cancel":
        return {"body": f"cancel {ml.queue_label(row['q'])}", "what": "queue",
                "when": f"cancels your queued move {ml.queue_label(row['q'])} · the bot won't make it"}
    wday = date.fromisoformat(row["window"])
    body = row["text"].split(":", 1)[1].strip()
    adds = ml.entry_adds(row["parsed"])
    when = (f"the bot makes it at the {_md(wday)} window, about 12:05 AM"
            + (f" · uses a week-{row['window_week']} add ({adds_left} left)" if adds else " · no add used")
            + " · cancellable until it opens")
    if row["parsed"].get("add_il"):
        when += " · a stash: a person makes it at the window, the bot stops at it"
    return {"body": body, "what": f"queued for the {_md(wday)} window", "when": when}


def check_queue(ml, world, manager: str, text: str, rows: list, states: list, now: datetime, seen: list,
                skipped: list) -> dict:
    """G3c: check()'s queued window move (or cancel): move_ledger.make_queue, twice (as written and as
    re-written in full); writes nothing. RAISES EntryRefused / LedgerError for check() to answer."""
    first = ml.make_queue(world, text.strip(), rows, states, queued_at=now, entered_by=f"GM check ({manager})")
    canon = first["text"]
    row = ml.make_queue(world, canon, rows, states, queued_at=now, entered_by=f"GM check ({manager})")
    if row.get("parsed") != first.get("parsed") or row.get("backup") != first.get("backup"):
        raise ml.EntryRefused("the queued move's names resolve differently once written out in full: write each "
                              "player's full name")
    left, adds, names, until = None, [], [], now + VALID_FOR
    if row["row"] == "queue":
        q = row["parsed"]
        adds = ml.entry_adds(q)
        if adds:
            used = ml.adds_used(world, ml.entries(rows), states, row["window_week"]).get(manager, [])
            queued = ml.queue_adds(world, rows, row["window_week"]).get(manager, [])
            left = world.budget - len(used) - len(queued) - len(adds)
        names = [n for k in ("add", "drop", "il_place", "il_activate", "add_il") for n in q.get(k) or []] + (
            [row["backup"]] if row.get("backup") else [])
        until = min(until, world.window_open(int(row["window_week"])))
    else:
        hit = next(r for r in ml.queue_rows(rows) if r["q"] == row["q"])
        until = min(until, world.window_open(int(hit["window_week"])))
    d = describe_queue(manager, row, left, ml)
    return {"verdict": "ok", "kind": "queue", "manager": manager, "text": canon, **d,
            "post_body": f"{manager}: queued window move", "joins": row.get("window"),
            "claim_week": None, "window_week": row.get("window_week"), "adds": adds, "adds_left": left,
            "il_slot": [], "players": names, "checks": row.get("checks") or [], "warnings": row.get("warnings") or [],
            "pending_seen": seen, "pending_skipped": skipped, "checked_at": now.isoformat(timespec="seconds"),
            "valid_until": until.isoformat(timespec="seconds")}


def _receipt(r: dict, managers) -> tuple:
    """(id, code, manager, kind, text, time) of a receipt the Worker sent. RAISES GmMoveRefused."""
    if not isinstance(r, dict):
        raise GmMoveRefused("not a receipt")
    mid, code, m, kind, text = r.get("id"), r.get("code"), r.get("manager"), r.get("kind"), r.get("text")
    if not JOB_RE.match(str(mid or "")) or not CODE_RE.match(str(code or "")):
        raise GmMoveRefused("not a GM receipt (its id or code)")
    if m not in managers or kind not in ("move", "block", "journal", "queue", "injury", "status") \
            or not isinstance(text, str):
        raise GmMoveRefused("not a GM receipt (its manager, kind or text)")
    try:
        at = league_time(r.get("confirmed_at"))
    except (TypeError, ValueError):
        raise GmMoveRefused("not a GM receipt (its time)") from None
    return mid, code, m, kind, text, at


def apply_receipt(base_path, receipt: dict, now: datetime = None) -> dict:
    """A confirmed receipt into the ledger (a move: move_ledger.add, claimed_at = the receipt's time) or
    the trade block (trade_block.apply). {"verdict": "applied" | "already" | "needs_nick", "job", "code",
    "manager", "kind", "at", "post", "entry_id", "reason", ...}. Writes only when applied. Never raises."""
    from . import move_ledger as ml, trade_block as tb
    from .claim_time import world_at                 # 12-23: a receipt from before midnight, applied after it
    from .data_loader import MANAGERS
    from .league_clock import league_now
    base = Path(base_path)
    now = now or league_now()
    try:
        mid, code, m, kind, text, at = _receipt(receipt, list(MANAGERS))
    except GmMoveRefused as e:
        return {"verdict": "needs_nick", "job": str(receipt.get("id") if isinstance(receipt, dict) else ""),
                "code": None, "manager": None, "kind": None, "at": None, "post": None, "entry_id": None,
                "reason": str(e)}
    if kind == "journal":                            # GM5: never a post with the line in it
        return apply_journal(base, mid, code, m, text, at)
    if kind == "queue":                              # G3c: private until the window: no post
        return apply_queue(base, mid, code, m, text, at, now)
    if kind == "injury":                             # ID1: his Save on a drafted injury entry; ID2: a flag card
        return apply_injury(base, mid, code, m, text, at, now, card=receipt.get("card"), key=receipt.get("key"))
    if kind == "status":                             # V5: his own team status
        return apply_status(base, mid, code, m, text, at)
    pb = str(receipt.get("post_body") or f"{m}: {text.split(':', 1)[-1].strip()}")
    out = {"job": mid, "code": code, "manager": m, "kind": kind, "at": at.isoformat(timespec="seconds"),
           "entry_id": None, "reason": None, "post": post_text(pb, code, at)}
    try:
        p = parse_text(text, m, list(MANAGERS))      # authorization: his own team, a move or his block
        if (p["kind"] == "block") != (kind == "block") or p["kind"] == "queue":
            raise GmMoveRefused("the receipt's kind and its text disagree")
        if kind == "block":
            if tb.applied_gm(base, code) is not None:
                return {**out, "verdict": "already"}
            ch = tb.apply(base, p, issue=None, created_at=at, now=now, by=f"GM #{code}")
            d = describe_block(ch)
            return {**out, "verdict": "applied", "post": post_text(post_body(m, d), code, at),
                    "cause_block": True, "block": {"action": ch["action"], "players": ch["players"],
                                                   "text": ch.get("text")}}
        done = next((e for e in ml.entries(ml.read_rows(base)) if e.get("gm") == code), None)
        if done is not None:
            return {**out, "verdict": "already", "entry_id": done["id"]}
        row = ml.add(base, text, now=now, claimed_at=at, world=world_at(base, at, now),
                     entered_by=f"GM #{code} ({m})", gm=code)
    except (GmMoveRefused, ml.EntryRefused, tb.BlockRefused) as e:
        return {**out, "verdict": "needs_nick", "reason": _strip_forms(e)}
    except Exception as e:                           # noqa: BLE001 -- Nick rules; never silent
        return {**out, "verdict": "needs_nick",
                "reason": f"the engine failed while applying it ({type(e).__name__}: {e})"[:REASON_CHARS]}
    # saved: from here the entry stands, whatever the rest does
    left = None
    try:
        if ml.entry_adds(row["parsed"]):
            world = world_at(base, at, now)
            rows, states = ml.read_rows(base), ml.read_states(base)
            used = ml.adds_used(world, ml.entries(rows), states, row["claim_week"]).get(m, [])
            left = world.budget - len(used)
        d = describe_move(m, row, left)
        out["post"] = post_text(post_body(m, d), code, at)
    except Exception:                                # noqa: BLE001 -- the receipt's post stands
        pass
    return {**out, "verdict": "applied", "entry_id": row["id"], "claim_week": row["claim_week"],
            "window": row["window"], "adds_left": left, "adds": ml.entry_adds(row["parsed"])}


def apply_journal(base_path, mid: str, code: str, manager: str, text: str, at: datetime) -> dict:
    """GM5: a journal receipt into config/GM_JOURNAL.md (gm_journal: parse, add_change with the receipt's
    code and time, write_change). Only the commissioner's (data_loader.COMMISSIONER, the league config):
    any other manager's is NEEDS NICK and nothing is written. A line gm_journal refuses is "refused" (the
    card: "Not saved: <the reason>"). Never raises; the result never carries the line."""
    from . import gm_journal as gj
    from .data_loader import COMMISSIONER
    base = Path(base_path)
    out = {"job": mid, "code": code, "manager": manager, "kind": "journal", "journal": True,
           "at": at.isoformat(timespec="seconds"), "entry_id": None, "reason": None,
           "post": post_text(f"{manager}: journal entry", code, at)}
    if not COMMISSIONER:
        return {**out, "verdict": "needs_nick", "reason": "the league config names no commissioner: nothing was written"}
    if manager != COMMISSIONER:
        return {**out, "verdict": "needs_nick",
                "reason": f"only the commissioner's GM saves to his journal: this receipt is {manager}'s, and "
                          "nothing was written"}
    try:
        p = gj.parse(text)
        if gj.applied_gm(base, code) is not None:
            return {**out, "verdict": "already"}
        ch = gj.add_change(base, p, at=at, gm=code)
        gj.write_change(base, ch)
    except gj.JournalRefused as e:
        return {**out, "verdict": "refused", "reason": _strip_forms(e)}
    except Exception as e:                           # noqa: BLE001 -- its message could quote the file
        return {**out, "verdict": "needs_nick",
                "reason": f"the engine failed while saving it ({type(e).__name__}); nothing was written"}
    return {**out, "verdict": "applied"}


def apply_status(base_path, mid: str, code: str, manager: str, text: str, at: datetime) -> dict:
    """V5: a team status receipt into config/TEAM_STATUS.json (team_status.apply_receipt, the one
    writer: the receipt's time and code). Only HIS OWN team: a text naming another manager (or not a
    status entry) is NEEDS NICK and nothing is written. Idempotent on the code. Never raises."""
    from . import team_status as ts
    base = Path(base_path)
    out = {"job": mid, "code": code, "manager": manager, "kind": "status", "team_status": True,
           "at": at.isoformat(timespec="seconds"), "entry_id": None, "reason": None,
           "post": post_text(f"{manager}: team status", code, at)}
    try:
        r = ts.apply_receipt(base, manager, text, at, code)
    except ts.StatusRefused as e:
        return {**out, "verdict": "needs_nick", "reason": f"{_strip_forms(e)}; nothing was written"}
    except Exception as e:                           # noqa: BLE001 -- Nick rules; never silent
        return {**out, "verdict": "needs_nick",
                "reason": f"the engine failed while saving it ({type(e).__name__}); nothing was written"}
    return {**out, "verdict": r["verdict"], "status": r["status"], "before": r["before"]}


def apply_queue(base_path, mid: str, code: str, manager: str, text: str, at: datetime, now: datetime) -> dict:
    """G3c: a queue receipt into config/MOVE_LEDGER.json (move_ledger.add_queue, queued_at = the receipt's
    time, gm = its code). Only the commissioner's (data_loader.COMMISSIONER): any other manager's is NEEDS
    NICK and nothing is written. A queued move the ledger refuses now (its window opened since the check) is
    "refused": the card reads "Not queued: <the reason>". Never raises; never a post with the move in it."""
    from . import move_ledger as ml
    from .data_loader import COMMISSIONER, MANAGERS
    base = Path(base_path)
    out = {"job": mid, "code": code, "manager": manager, "kind": "queue", "queue": True,
           "at": at.isoformat(timespec="seconds"), "entry_id": None, "reason": None,
           "post": post_text(f"{manager}: queued window move", code, at)}
    if not COMMISSIONER:
        return {**out, "verdict": "needs_nick", "reason": "the league config names no commissioner: nothing was written"}
    if manager != COMMISSIONER:
        return {**out, "verdict": "needs_nick",
                "reason": f"only the commissioner queues window moves: this receipt is {manager}'s, and nothing "
                          "was written"}
    try:
        p = parse_text(text, manager, list(MANAGERS))
        if p["kind"] != "queue":
            raise GmMoveRefused("the receipt's kind and its text disagree")
        done = next((r for r in ml.read_rows(base) if r.get("gm") == code), None)
        if done is not None:
            return {**out, "verdict": "already", "entry_id": done.get("q")}
        row = ml.add_queue(base, text, now=now, queued_at=at, entered_by=f"GM #{code} ({manager})", gm=code)
    except GmMoveRefused as e:
        return {**out, "verdict": "needs_nick", "reason": _strip_forms(e)}
    except ml.EntryRefused as e:
        return {**out, "verdict": "refused", "reason": _strip_forms(e)}
    except Exception as e:                           # noqa: BLE001 -- Nick rules; never silent
        return {**out, "verdict": "needs_nick",
                "reason": f"the engine failed while queueing it ({type(e).__name__}); nothing was written"}
    return {**out, "verdict": "applied", "entry_id": row["q"], "window": row.get("window")}


def injury_by(code: str) -> str:
    """The override-history row's `by` for a drafted entry he saved (its idempotence key)."""
    return f"GM draft #{code}"


def card_by(code: str) -> str:
    """ID2: the override-history row's `by` for a flag card's choice he saved (its idempotence key)."""
    return f"GM card #{code}"


def apply_injury(base_path, mid: str, code: str, manager: str, text: str, at: datetime, now: datetime,
                 card: str = None, key: str = None) -> dict:
    """ID1: a drafted injury entry he saved, into config/INJURY_OVERRIDES.json through the phone path's own
    function (scripts/apply_entry.injury_change: overrides.py's add / out for season / set-return and their
    checks), then overrides.apply (the file and its history row, `by` "GM draft #K7Q2", the receipt's time).
    Only the commissioner's (data_loader.COMMISSIONER): any other manager's is NEEDS NICK and nothing is
    written. A line the checks refuse is "refused" (the card: "Not saved: <the reason>"). Idempotent on the
    history row's `by`. Never raises."""
    import importlib
    import sys
    from . import flag_cards as fc, injury_drafts as idr, injury_entries as ie, override_history as oh
    from . import phone_entries as pe
    from .data_loader import COMMISSIONER
    base = Path(base_path)
    flag = card == "flag"
    out = {"job": mid, "code": code, "manager": manager, "kind": "injury", "injury": True,
           "at": at.isoformat(timespec="seconds"), "entry_id": None, "reason": None, "player": None, "cause": None,
           "facts_only": False, "post": post_text(f"{manager}: {'flag card' if flag else 'drafted injury entry'}",
                                                  code, at)}
    if not COMMISSIONER:
        return {**out, "verdict": "needs_nick", "reason": "the league config names no commissioner: nothing was written"}
    if manager != COMMISSIONER:
        return {**out, "verdict": "needs_nick",
                "reason": f"only the commissioner saves drafted injury entries: this receipt is {manager}'s, and "
                          "nothing was written"}
    if flag and fc.keep_player(text) is not None:     # ID2: "Keep it as is": no entry, the flag goes quiet
        if not key:
            return {**out, "verdict": "refused", "reason": "a Keep receipt carries its card's key: nothing was kept"}
        try:
            got = idr.record_ack(base, key, code, at)
        except ValueError as e:
            return {**out, "verdict": "refused", "reason": str(e)}
        except Exception as e:                       # noqa: BLE001 -- Nick rules; never silent
            return {**out, "verdict": "needs_nick",
                    "reason": f"the engine failed while keeping it ({type(e).__name__}); nothing was written"}
        return {**out, "verdict": got["verdict"], "player": got["player"], "action": "keep", "facts_only": True,
                "cause": f"GM card #{code}: kept as is ({got['player']})"}
    forms = idr.CARD_FORMS if flag else idr.ID1_FORMS
    try:
        if any(r.get("by") in (injury_by(code), card_by(code)) for r in oh.read(base)):
            return {**out, "verdict": "already"}
        p = pe.parse_title(text)
        if p.get("kind") != "injury" or p.get("form") not in forms:
            raise pe.TitleRefused("a flag card's choice is a dated or plays entry, a removal, a rest entry or a minutes limit" if flag
                                  else "a drafted entry is a new injury entry, a return date or a removal")
        sp = str(Path(__file__).resolve().parent.parent / "scripts")
        if sp not in sys.path:
            sys.path.insert(0, sp)
        ae = importlib.import_module("apply_entry")
        ov = importlib.import_module("overrides")
        ch = ae.injury_change(base, p, created_at=at, now=now, by=card_by(code) if flag else injury_by(code),
                              issue=None)
        ov.apply(base, ch)
    except (pe.TitleRefused, ie.EntryRefused) as e:
        return {**out, "verdict": "refused", "reason": _strip_forms(str(e).split("\n\n")[0])}
    except Exception as e:                           # noqa: BLE001 -- Nick rules; never silent
        return {**out, "verdict": "needs_nick",
                "reason": f"the engine failed while saving it ({type(e).__name__}); nothing was written"}
    try:
        cause = pe.cause_of(ch["action"], ch["player"], ch["after"])
    except Exception:                                # noqa: BLE001 -- the entry is saved
        cause = card_by(code) if flag else injury_by(code)
    return {**out, "verdict": "applied", "player": ch["player"], "action": ch["action"], "cause": cause,
            # HF1: a "no entry" changes no price; IS1: nor does a rest entry's term, or a limit while they aren't applied
            "facts_only": ch["action"] == "rest-no-entry" or bool(ch.get("facts_only"))}


# =============================================================================
# Nick's issue
# =============================================================================

def issue_payload(act: dict) -> dict:
    """{"title", "body", "labels"} for an applied (or already applied) receipt, or a NEEDS NICK one."""
    at = datetime.fromisoformat(act["at"]) if act.get("at") else None
    when = f"{at:%a %m-%d} {at:%I:%M:%S %p}".replace(" 0", " ") + " Pacific" if at else "(no time)"
    post = act.get("post") or f"GM move job {act.get('job')}"
    head = f"**GM receipt:** #{act.get('code')}, confirmed {when}. It binds from then (LEAGUE_RULES rule 17)."
    if act.get("kind") == "queue":                   # G3c: only a NEEDS NICK one; never the move itself
        reason = str(act.get("reason") or "not queued")
        title = f"{NEEDS}: {post}"
        body = [f"**GM receipt:** #{act.get('code')}, confirmed {when}: a queued window move from "
                f"{act.get('manager')}'s GM.",
                f"**Not queued:** {reason}",
                "",
                "Nothing was written. Only the commissioner's GM queues window moves for the bot; if this was yours, "
                "queue it again (or make it in Yahoo at the window). Close this issue."]
        return {"title": title[:TITLE_CHARS], "body": "\n".join(body), "labels": [LABEL, NEEDS_LABEL]}
    if act.get("kind") == "injury":                  # ID1: only a NEEDS NICK one
        reason = str(act.get("reason") or "not saved")
        title = f"{NEEDS}: {post} \N{EM DASH} {reason.split(chr(10))[0]}"
        if len(title) > TITLE_CHARS:
            title = title[:TITLE_CHARS - 1] + "\N{HORIZONTAL ELLIPSIS}"
        body = [f"**GM receipt:** #{act.get('code')}, saved {when}: a drafted injury entry from {act.get('manager')}'s GM.",
                f"**Not saved:** {reason}",
                "",
                "Only the commissioner's GM saves drafted injury entries. Nothing was written. If it was yours, enter "
                "it from the phone (`Injury: ...`). Close this issue."]
        return {"title": title, "body": "\n".join(body), "labels": [LABEL, NEEDS_LABEL]}
    if act.get("kind") == "status":                  # V5: only a NEEDS NICK one
        reason = str(act.get("reason") or "not saved")
        title = f"{NEEDS}: {post} \N{EM DASH} {reason.split(chr(10))[0]}"
        if len(title) > TITLE_CHARS:
            title = title[:TITLE_CHARS - 1] + "\N{HORIZONTAL ELLIPSIS}"
        body = [f"**GM receipt:** #{act.get('code')}, saved {when}: a team status from {act.get('manager')}'s GM.",
                f"**Not saved:** {reason}",
                "",
                "A manager sets only his own team's status, from his own GM. Nothing was written. Close this issue."]
        return {"title": title, "body": "\n".join(body), "labels": [LABEL, NEEDS_LABEL]}
    if act.get("kind") == "journal":                 # GM5: only a NEEDS NICK one; never the line itself
        reason = str(act.get("reason") or "not saved")
        title = f"{NEEDS}: {post} — {reason.split(chr(10))[0]}"
        if len(title) > TITLE_CHARS:
            title = title[:TITLE_CHARS - 1] + "…"
        body = [f"**GM receipt:** #{act.get('code')}, saved {when}: a journal entry from {act.get('manager')}'s GM.",
                f"**Not saved:** {reason}",
                "",
                "Only the commissioner's GM saves journal entries. Nothing was written, and the line isn't in this "
                "issue (it stays private to that chat). Close this issue."]
        return {"title": title, "body": "\n".join(body), "labels": [LABEL, NEEDS_LABEL]}
    if act["verdict"] in ("applied", "already"):
        lines = [head]
        if act.get("kind") == "block":
            lines.append("**The trade block:** updated (`config/TRADE_BLOCK.json`). No add is used.")
        else:
            lines.append(f"**Ledger entry:** {act.get('entry_id')}.")
            if act.get("claim_week") is not None:
                if act.get("adds"):
                    lines.append(f"**Claim week:** {act['claim_week']}: {act.get('manager')} has "
                                 f"{act.get('adds_left')} add{'s' if act.get('adds_left') != 1 else ''} left in "
                                 f"week {act['claim_week']}.")
                else:
                    lines.append(f"**Claim week:** {act['claim_week']}. No add is used.")
        lines += ["", POST_LINE]
        return {"title": post[:TITLE_CHARS], "body": "\n".join(lines), "labels": [LABEL]}
    reason = str(act.get("reason") or "not applied")
    short = reason.split("\n")[0]
    title = f"{NEEDS}: {post} — {short}"
    if len(title) > TITLE_CHARS:
        title = title[:TITLE_CHARS - 1] + "…"
    body = [head,
            f"**Not in the ledger:** {reason}",
            "",
            "The move still binds from its receipt (rule 17): something outside the GM (your own phone entry, "
            "or a change since the check) got there first, or the engine failed. Rule on it as commissioner "
            "(a phone entry, `ledger.py add --at` with the receipt's time, or a ruling), then tap your ruling on the "
            "card at the top of your GM: \"It counts\" once it's entered, or \"It doesn't count\". Until you do, the "
            "player stays off limits to everyone. If it counts, post the move in the group chat; then close this issue."]
    return {"title": title, "body": "\n".join(body), "labels": [LABEL, NEEDS_LABEL]}


# =============================================================================
# the Worker and GitHub
# =============================================================================

def _worker(method: str, url: str, token: str, path: str, body: dict = None) -> dict:
    from .gm_issue import JobError as WorkerError, _call
    try:
        return _call(method, url, token, path, body)
    except WorkerError as e:
        raise JobError(str(e)) from None


def fetch_job(url: str, token: str, job: str) -> dict:
    """A check job ({"purpose": "check", "id", "manager", "kind", "text", "pending"}) or a receipt
    ({"purpose": "apply", "id", "code", "manager", "kind", "text", "confirmed_at", "post_body"})."""
    if not JOB_RE.match(str(job or "")):
        raise JobError("not a job id")
    j = _worker("GET", url, token, f"/move_job/{job}")
    if j.get("id") != job or j.get("purpose") not in ("check", "apply") or not isinstance(j.get("text"), str) \
            or not isinstance(j.get("manager"), str):
        raise JobError("the Worker's job is malformed")
    return j


def post_check(url: str, token: str, job: str, res: dict) -> dict:
    return _worker("POST", url, token, "/move_checked", {"job": job, "verdict": res["verdict"], "result": res})


def fetch_receipts(url: str, token: str) -> list:
    """The confirmed receipts not yet applied, oldest first (the catch-up)."""
    j = _worker("GET", url, token, "/move_receipts")
    rs = j.get("receipts")
    if not isinstance(rs, list):
        raise JobError("the Worker's receipts are malformed")
    return [r for r in rs if isinstance(r, dict)]


def post_applied(url: str, token: str, act: dict, issue) -> dict:
    v = ("applied" if act["verdict"] in ("applied", "already")
         else "refused" if act["verdict"] == "refused" and act.get("kind") in ("journal", "queue", "injury")
         else "needs_nick")
    return _worker("POST", url, token, "/move_applied", {
        "move": act["job"], "verdict": v, "entry_id": act.get("entry_id"),
        "issue": int(issue) if issue is not None else None, "reason": act.get("reason")})


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _github(method: str, path: str, token: str, body: dict = None, ok=(200, 201)):
    """api.github.com with the workflow's token: (status, JSON). Never follows a redirect."""
    from .gm_snapshot import USER_AGENT
    if not token:
        raise JobError("no GitHub token (GH_TOKEN)")
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request("https://api.github.com" + path, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28", **({"Content-Type": "application/json"} if data else {})})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode("utf-8") or "null")
    except urllib.error.HTTPError as e:
        if e.code in ok:
            return e.code, None
        raise JobError(f"GitHub answered {e.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise JobError(f"could not reach GitHub ({type(e).__name__})") from None


LABELS = {LABEL: ("0E8A16", "A move made through a manager's hub GM: paste the title into the group chat"),
          NEEDS_LABEL: ("B60205", "A GM move that needs Nick's ruling")}


def _ensure_labels(repo: str, token: str) -> None:
    for name, (color, desc) in LABELS.items():
        try:
            _github("POST", f"/repos/{repo}/labels", token, {"name": name, "color": color, "description": desc},
                    ok=(200, 201, 422))                # 422: it exists
        except JobError:
            pass                                      # the issue is created without it


def _existing(repo: str, token: str, code: str):
    """The number of an issue already opened for this receipt (any state), or None."""
    _, issues = _github("GET", f"/repos/{repo}/issues?labels={LABEL}&state=all&per_page=100", token)
    for i in issues or []:
        if f"GM #{code} ·" in str(i.get("title") or ""):
            return int(i["number"])
    return None


def finish(actions: list, committed: str, *, repo: str, gh_token: str, url: str, token: str, log=print) -> int:
    """After the entry's commit: for each receipt the run settled, Nick's issue (deduped by the receipt
    code) and the Worker's callback. An applied receipt whose commit failed is left alone: it stays
    "confirmed" on the Worker, and the next run applies it again. Returns how many were settled."""
    done = 0
    labelled = False
    for act in actions:
        v = act.get("verdict")
        if v not in ("applied", "already", "needs_nick", "refused") or not act.get("job"):
            continue
        if v == "refused" and act.get("kind") not in ("journal", "queue", "injury"):
            continue
        tag = f"GM #{act.get('code')}" if act.get("code") else f"GM move job {act['job']}"
        if v == "applied" and committed != "success":
            log(f"{tag}: applied but not saved (the commit failed): the next run applies it again")
            continue
        issue = None
        journal = act.get("kind") == "journal"
        injury = act.get("kind") == "injury"
        status = act.get("kind") == "status"          # V5: public on the hub, but not a move: no post
        private = journal or injury or status or act.get("kind") == "queue"   # G3c: the queue too; ID1: his own entries
        if not private or v == "needs_nick":         # GM5: the journal is private: a NEEDS NICK issue only
            try:
                if not labelled:
                    _ensure_labels(repo, gh_token)
                    labelled = True
                issue = _existing(repo, gh_token, act["code"]) if act.get("code") else None
                if issue is None:
                    pl = issue_payload(act)
                    _, j = _github("POST", f"/repos/{repo}/issues", gh_token, pl)
                    issue = int((j or {}).get("number"))
            except (JobError, TypeError, ValueError) as e:
                log(f"{tag}: Nick's issue wasn't opened ({e})")
        try:
            post_applied(url, token, act, issue)
            done += 1
            said = ("saved to the journal" if journal else "saved the injury entry" if injury
                    else "saved the team status" if status else "queued" if private else "applied") \
                if v in ("applied", "already") else ("not saved" if journal or injury else "not queued") \
                if v == "refused" else "needs Nick"
            log(f"{tag}: {said}" + (f", issue #{issue}" if issue is not None else ""))
        except JobError as e:
            log(f"{tag}: the Worker wasn't told ({e}); the next run tells it")
    return done
