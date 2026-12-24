#!/usr/bin/env python3
"""
apply_entry.py -- apply Nick's phone entries (GitHub issue titles) to the
league state, and write the comments the workflow posts (Step 3a;
claude/HANDOFF_STEP3A_PHONE_ENTRIES_2026-11-10.md s.2).

    python scripts/apply_entry.py apply --event $GITHUB_EVENT_PATH --open-issues open.json --out-dir DIR
    python scripts/apply_entry.py effect --out-dir DIR --runs-file output/nightly_runs.jsonl --skip N
    python scripts/apply_entry.py check "Injury: Tatum knee, back 12/09"      (desk: parse only)

The grammar is modules/phone_entries.py. The checks are the desk's, called,
never copied: injury entries through scripts/overrides.py (add / set-return /
set-notes / remove), moves and trades through modules/move_ledger.add (the
path `ledger.py add` takes: budget, roster legality, the reserved-player
rules, the trade deadline), the trade block through modules/trade_block.apply
(the roster check, the trade deadline; task 49), the GM journal through
modules/gm_journal (G1: one line in config/GM_JOURNAL.md; no price changes).
A question ("Price:", "Scout:"; modules/gm_issue) is not an entry: it is
skipped here and answered by ask.yml.

apply  reads the event (the issue that fired the workflow, its author, the
       sender, opened or edited) and the list of Nick's open issues, and
       applies, in issue order: the event's issue, then every other open
       issue of Nick's that has never been answered (no entry-refused label).
       That second part is the CATCH-UP: GitHub keeps at most one run waiting
       in a concurrency group and cancels the older one, so an entry whose
       run was cancelled is applied by the next entry's run.
       Per issue:
         - not Nick's (author or sender): "Only Nick's entries are applied", nothing else;
         - already applied (its number is in the override history or on a
           ledger entry): an edit gets "already applied as ...; open a new
           issue to change it", nothing else;
         - refused: the reason and the forms; state untouched; left open,
           labelled entry-refused (an edit re-parses it);
         - applied: the entry before and after (equal to the file's diff),
           the cause; closed.
       A move or trade is dated by the issue's first time, except a claim first
       posted while Monday's window was open and edited since: that counts from
       the edit; and it is checked against the league as at its own time, so the
       minutes after midnight lose nothing (modules/claim_time, 12-23).
       Writes DIR/actions.json, one DIR/<n>.md per comment, DIR/before.json
       (this week's win % and the title odds before anything was applied, for
       the effect), and under the workflow applied=true|false, cause=... and
       facts_only=true|false to $GITHUB_OUTPUT. facts_only is true when every
       entry applied is a trade-block entry, a journal entry or (HF1) a rest
       flag's "no entry": it changes no price, so the
       refresh is `nightly.py --refresh --facts-only` (the hub's facts
       rebuilt, the line and title odds not re-priced). A refusal exits 0: it
       is not a failed run.
       NEVER SILENT (5f; Nick's issue #21, 11-23, was neither saved nor
       answered): an entry that raises anything but a refusal is answered
       "Not applied" with the error (labelled entry-refused, so an edit
       retries it): every writer writes last, so nothing was saved; one
       whose check passed and was written is "applied" even if its comment
       then fails (a short comment instead); the "before"
       snapshot failing never stops it. Without an issue event (a desk push's
       refresh, the nightly: the run's catch-up, decision 5f-3) only the
       open issues are applied.
unsaved after a failed commit of the entry: every applied issue's comment
       becomes "checked, but NOT saved" with the commit's last line, and it
       is left open and unlabelled, so the next run's catch-up applies it.
effect after the refresh: DIR/effect.md -- each matchup's win % this week and
       the title odds, before and after; "priced after tonight's games" when
       the refresh found prices locked; the failure when it failed. After a
       facts-only refresh: "No prices change; the hub's trade block is updated."

NICK (the one login whose entries apply, invariant 12) is this file's
constant; the workflow's job conditions use the same login (a test pins it).

GM4 (claude/HANDOFF_GM4_MOVES_THROUGH_THE_GM_2026-12-07.md; LEAGUE_RULES rule
17): THE SECOND DOOR. A move a manager confirmed through his hub GM is applied
as a GM RECEIPT, never as an issue: `apply --gm` fetches it from the GM Worker
by its id (env GM_MOVE: the only thing entry.yml's dispatch carries) with the
upload token (GM_WORKER_URL, GM_UPLOAD_TOKEN), plus every receipt still waiting
(GET /move_receipts: the catch-up, so a run GitHub cancelled in the queue is
made up by the next one). modules/gm_moves.apply_receipt applies each through
move_ledger.add (or trade_block.apply), with claimed_at the RECEIPT's time
(binding at Confirm), and only when the entry's manager is the receipt's own (a
manager moves only his own team). Receipts and issues are applied in time order.
A forged id is refused by the Worker (404) and applies nothing. The move text is
never printed: the engine's output is swallowed, and the log shows the code and
the verdict only. Its cause is "GM move #K7Q2". DIR/gm_actions.json holds the
outcomes; after the commit, `gm-finish` opens Nick's issue (its title is the
group-chat post; "NEEDS NICK: ..." when the ledger refused it) and tells the
Worker "applied" or "needs Nick". Nick's own issues are unchanged.

G3c (claude/HANDOFF_G3C_NICKS_QUEUED_WINDOW_MOVES_2026-12-07.md): "Nick queue: ..." and "Nick queue
cancel: Q3" (modules/phone_entries' queue forms) are the commissioner's QUEUED WINDOW MOVES: written
through move_ledger.add_queue (its rows, never a chat entry), facts-only, cause "commissioner's entry
#<n>" (the move is private until the window: never in a cause). A queue receipt from his hub GM comes
through the second door (gm_moves.apply_queue), cause "GM queue #K7Q2"; gm-finish opens no issue for it.

GM5 (claude/HANDOFF_GM5_NICKS_GM_MOVES_IN_2026-12-07.md): a JOURNAL receipt (a line
the commissioner's hub GM proposed and he saved) comes through the same door:
gm_moves.apply_journal writes it to config/GM_JOURNAL.md with the receipt's code as
its id ("(GM #K7Q2)") only when its manager is the commissioner (any other: NEEDS
NICK, nothing written). Its cause is "GM journal #K7Q2" (never the line), it is
facts-only (no price changes), and gm-finish opens no issue for it (the journal is
private) and tells the Worker "applied" or "refused".

ID1 (claude/HANDOFF_ID1_DRAFTED_INJURY_ENTRIES_2026-12-09.md): a DRAFTED INJURY ENTRY the commissioner saved
from his hub GM comes through the same door (gm_moves.apply_injury): injury_change below -- the one function
every injury entry takes, phone issue or Save, and the drafts' dry-run pre-check -- then overrides.apply, with
the receipt's time and `by` "GM draft #K7Q2". Its cause is the phone entry's (pe.cause_of: "injury update:
<player> out, back 12-20"); it prices like a phone entry; gm-finish opens no issue for it (only a NEEDS NICK
one) and tells the Worker "applied" or "refused".

V5 (claude/HANDOFF_V5_TEAM_STATUS_2026-12-10.md): a TEAM STATUS any manager saved from his own hub GM comes
through the same door (gm_moves.apply_status: team_status.apply_receipt, his own team only). Its cause is
"GM status #K7Q2"; it is facts-only (it moves no line and no title odds: Advice reads it at its next pricing
run, and the hub shows it after this run); gm-finish opens no issue for it (only a NEEDS NICK one).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

NICK = "nickrolen"
REFUSED_LABEL = "entry-refused"
UNAUTHORIZED = "Only Nick's entries are applied."
BOT_LABELS = ("run-failed", "move-ledger", "nba-schedule", "return-passed", "rest-flag", "gm-move")


def authorized(author: str, sender: str) -> bool:
    """Invariant 12: only Nick's own issue, opened or edited by Nick."""
    return str(author or "").lower() == NICK and str(sender or "").lower() == NICK


# =============================================================================
# what was applied already
# =============================================================================

def applied_as(base: Path, issue: int):
    """A short description of how issue #issue was applied, or None."""
    from modules import gm_journal, move_ledger as ml, override_history as oh, trade_block as tb
    r = oh.applied_issue(base, issue)
    if r is not None:
        return f"{r['action']} {r['player']} ({r['at'][:16].replace('T', ' ')} Pacific)"
    r = tb.applied_issue(base, issue)
    if r is not None:
        return (f"trade block {r['action']} for {', '.join(sorted(r['after']))} "
                f"({r['at'][:16].replace('T', ' ')} Pacific)")
    rows = ml.read_rows(base)
    for e in ml.entries(rows):
        if e.get("issue") is not None and e.get("issue") == int(issue):
            return f"ledger entry {e['id']}: {e['text']}"
    for r in rows:                                          # G3c: a queued window move or its cancel
        if r.get("row") in ("queue", "queue_cancel") and r.get("issue") == int(issue):
            return f"queued move {ml.queue_label(r['q'])}" + (" (cancelled)" if r["row"] == "queue_cancel" else "")
    j = gm_journal.applied_issue(base, issue)               # G1: the GM journal
    if j is not None:
        return f"journal entry ({j['at']} Pacific)"
    return None


# =============================================================================
# one entry
# =============================================================================

def _league_time(text: str) -> datetime:
    from modules.league_clock import league_tz
    t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError(f"{text!r} carries no time zone")
    return t.astimezone(league_tz())


def _json_block(obj) -> str:
    if obj is None:
        return "(no entry)"
    return "```json\n" + json.dumps(obj, indent=1, ensure_ascii=False) + "\n```"


def injury_change(base: Path, p: dict, *, created_at: datetime, now: datetime, by: str, issue=None) -> dict:
    """The change an injury or rest title makes (p: phone_entries.parse_title's, kind "injury"), through
    scripts/overrides.py's own functions -- their checks are the gate. WRITES NOTHING (overrides.apply
    writes). The one path every injury entry takes: a phone issue (apply_one), a GM receipt (ID1: Nick's
    Save on a drafted injury entry, modules/gm_moves.apply_injury) and the drafts' dry-run pre-check
    (modules/injury_drafts.precheck). Raises EntryRefused / TitleRefused with the reason."""
    import overrides as ov
    from modules import phone_entries as pe
    if p.get("kind") != "injury":
        raise pe.TitleRefused(f"not an injury or rest entry ({p.get('kind')})")
    sched = json.loads((base / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))
    f = p["form"]
    md = (p.get("limit") or {}).get("until")             # IS1: a minutes limit, alone or after an injury entry
    until = pe.resolve_day(md, now.date(), sched) if md else None
    if f == "minutes":
        return ov.minutes_change(base, p["name"], p["limit"]["limit"], games=p["limit"]["games"], until=until, now=now,
                                 by=by, issue=issue)
    if f == "minutes-remove":
        return ov.remove_minutes_change(base, p["name"], now=now, by=by, issue=issue)
    if f == "rest-term":
        return ov.rest_term_change(base, p["name"], p["term"], now=now, by=by, issue=issue)
    if p.get("limit") is not None:
        ch = injury_change(base, {k: v for k, v in p.items() if k != "limit"}, created_at=created_at, now=now, by=by,
                           issue=issue)
        return ov.with_limit(base, ch, p["limit"], until=until, now=now, by=by, issue=issue)
    if f in ("add", "season"):
        ref = __import__("modules.nba_reference", fromlist=["Reference"]).Reference(base)
        name, notes = pe.split_subject(p["subject"], lambda n: ov.resolve_player(n, ref))
        back = pe.resolve_day(p["md"], now.date(), sched) if f == "add" else None
        ch = ov.add_change(base, name, back=back, season=(f == "season"), notes=notes, now=now,
                           out_day=created_at.date(), by=by, issue=issue, reference=ref)
        return ov.without_limit(base, ch, now=now, by=by, issue=issue)
    if f == "set-return":
        back = pe.resolve_day(p["md"], now.date(), sched)
        return ov.set_return_change(base, p["name"], back, now=now, by=by, issue=issue)
    if f == "set-notes":
        return ov.set_notes_change(base, p["name"], p["notes"], now=now, by=by, issue=issue)
    if f == "plays":
        return ov.plays_change(base, p["name"], pe.resolve_day(p["md"], now.date(), sched), now=now,
                               by=by, issue=issue)
    if f == "remove-plays":
        return ov.remove_plays_change(base, p["name"], now=now, by=by, issue=issue)
    if f == "rest":                                      # IA2
        review = pe.resolve_day(p["md"], now.date(), sched) if p.get("md") else None
        return ov.rest_change(base, p["name"], p["spec"], review_on=review, now=now, by=by, issue=issue,
                              term=p.get("term"))
    if f == "rest-remove":
        return ov.remove_rest_change(base, p["name"], now=now, by=by, issue=issue)
    if f == "rest-no-entry":                             # HF1: changes no price
        return ov.rest_no_entry_change(base, p["name"], now=now, by=by, issue=issue)
    return ov.remove_change(base, p["name"], now=now, by=by, issue=issue)


def apply_one(base: Path, title: str, issue: int, created_at: datetime, now: datetime,
              edited_at: datetime = None) -> dict:
    """{"verdict": "applied" | "refused", "comment": text, "cause": str or None,
    "facts_only": True for a trade-block entry (no price changes)}. Writes
    state only when applied. edited_at: the title edit being applied, if any."""
    import overrides as ov
    from modules import claim_time as ct
    from modules import gm_journal, injury_entries as ie, move_ledger as ml, phone_entries as pe
    from modules import trade_block as tb
    from modules.data_loader import MANAGERS
    by = f"issue #{issue}"
    try:
        p = pe.parse_title(title, list(MANAGERS))
        if p["kind"] == "ledger":
            at = min(ct.counts_from(base, p["text"], created_at, edited_at), now)
            row = ml.add(base, p["text"], now=now, claimed_at=at, world=ct.world_at(base, at, now),
                         entered_by=f"Nick (issue #{issue})", issue=issue)
            # saved: from here the entry stands, whatever its comment does
            try:
                comment = ledger_comment(base, row, now)
            except Exception as e:                       # noqa: BLE001 -- the entry is saved
                comment = (f"**Applied:** ledger entry {row['id']}: `{row['text']}`.\n\n(The full "
                           f"comment could not be written: {type(e).__name__}: {e}.) The hub "
                           "refreshes now; its effect follows in a second comment.")
            return {"verdict": "applied", "cause": p["text"], "comment": comment,
                    "facts_only": False}
        if p["kind"] == "queue":                         # G3c: changes no price; never on the hub
            row = ml.add_queue(base, p["text"], now=now, queued_at=min(created_at, now),
                               world=ct.world_at(base, created_at, now), entered_by=f"Nick (issue #{issue})", issue=issue)
            try:
                comment = queue_comment(row)
            except Exception as e:                       # noqa: BLE001 -- the row is saved
                comment = (f"**Applied:** queued move {ml.queue_label(row['q'])}. (The full comment could not "
                           f"be written: {type(e).__name__}: {e}.)")
            return {"verdict": "applied", "cause": f"commissioner's entry #{issue}", "comment": comment,
                    "facts_only": True, "queue": True}
        if p["kind"] == "block":
            ch = tb.apply(base, p, issue=issue, created_at=created_at, now=now)
            try:
                comment = block_comment(ch)
            except Exception as e:                       # noqa: BLE001 -- the entry is saved
                comment = (f"**Applied:** trade block, {ch.get('manager')} ({ch['cause']}).\n\n(The "
                           f"full comment could not be written: {type(e).__name__}: {e}.)")
            return {"verdict": "applied", "cause": ch["cause"], "comment": comment,
                    "facts_only": True}
        if p["kind"] == "journal":                       # G1: changes no price
            ch = gm_journal.add_change(base, p, at=created_at, issue=issue)
            gm_journal.write_change(base, ch)
            e = ch["entry"]
            try:
                comment = (f"**Applied:** journal entry (`config/GM_JOURNAL.md`):\n\n{gm_journal.line(e)}\n\n"
                           "No prices change. The hub refreshes now; a second comment follows.")
            except Exception as ex:                      # noqa: BLE001 -- the entry is saved
                comment = f"**Applied:** journal entry #{issue}. (The full comment could not be written: {ex}.)"
            return {"verdict": "applied", "cause": ch["cause"], "comment": comment, "facts_only": True,
                    "journal": True}
        ch = injury_change(base, p, created_at=created_at, now=now, by=by, issue=issue)
        ov.apply(base, ch)
    except (pe.TitleRefused, ie.EntryRefused, ml.EntryRefused, tb.BlockRefused, gm_journal.JournalRefused) as e:
        text = str(e)
        if "Accepted forms:" not in text:
            text += "\n\n" + pe.forms_text()
        return {"verdict": "refused", "cause": None, "facts_only": False,
                "comment": f"**Refused** (nothing was changed): {text}\n\nEdit the title to fix it, "
                           "or close this issue."}
    # saved: from here the entry stands, whatever its comment does (5f)
    try:
        cause = pe.cause_of(ch["action"], ch["player"], ch["after"])
    except Exception:                                    # noqa: BLE001 -- the entry is saved
        cause = f"injury entry: {ch.get('action')} {ch.get('player')}"
    try:
        comment = (f"**Applied:** {ch['action']} {ch['player']} (`config/INJURY_OVERRIDES.json`).\n\n"
                   f"Before:\n{_json_block(ch['before'])}\n\nAfter:\n{_json_block(ch['after'])}\n\n"
                   + "".join(f"- {s}\n" for s in ch["shown"])
                   + f"\nThe hub refreshes now ({cause}); its effect follows in a second comment.")
    except Exception as e:                               # noqa: BLE001 -- the entry is saved
        comment = (f"**Applied:** {ch.get('action')} {ch.get('player')} (`config/INJURY_OVERRIDES.json`)."
                   f"\n\n(The full comment could not be written: {type(e).__name__}: {e}.) The hub "
                   f"refreshes now ({cause}); its effect follows in a second comment.")
    if ch["action"] == "rest-no-entry" or ch.get("facts_only"):     # HF1, IS1: nothing to price, the flags only
        return {"verdict": "applied", "cause": cause, "comment": comment, "facts_only": True,
                "no_entry": True}
    return {"verdict": "applied", "cause": cause, "comment": comment, "facts_only": False}


def queue_comment(row: dict) -> str:
    """G3c: the Applied comment for a queued window move (or its cancel)."""
    from modules import move_ledger as ml
    lab = ml.queue_label(row["q"])
    if row["row"] == "queue_cancel":
        return (f"**Applied:** {lab} is cancelled (`{row['text']}`). The bot won't make it. No prices change; "
                "the hub never shows the queue.")
    wday = date.fromisoformat(row["window"])
    lines = [f"**Applied:** queued move {lab}: `{row['text']}`.", "",
             f"The bot makes it at the Mon {wday:%m-%d} window (week {row['window_week']}), about 12:05 AM Pacific, "
             f"a few minutes after the window opens; it's checked again there. It uses week {row['window_week']}'s adds (a window "
             "move, rule 6). It reserves nobody: first come, first served at the window (rule 8)."]
    if row.get("backup"):
        lines.append(f"If {row['parsed']['add'][0]} is gone at the window, the bot adds {row['backup']} instead "
                     "(never both).")
    if row["parsed"].get("drop") and row["parsed"].get("add"):
        lines.append("Before it makes the drop, the bot checks the add" + (" or its backup" if row.get("backup") else "")
                     + " can still be added: if " + ("both are" if row.get("backup") else "it's") + " gone, the drop isn't made.")
    if row["parsed"].get("add_il"):
        lines.append("A stash (+X to IL) is made by a person at the window: the bot stops at it.")
    lines += ["", "Checks: " + "; ".join(row["checks"]), "",
              f"Cancel it before the window opens with an issue titled `{row['text'].split(' queue:')[0]} queue "
              f"cancel: {lab}`. No prices change; the hub never shows the queue."]
    return "\n".join(lines)


def block_comment(ch: dict) -> str:
    """The Applied comment for a trade-block entry: the team before and after
    (equal to the file's diff: only his team changes), and any player moved
    from one list to the other."""
    from modules.trade_block import MODE_LABEL
    m = ch["manager"]
    what = {"untouchable": f"untouchable {', '.join(ch['players'])}",
            "block": f"on the block {', '.join(ch['players'])}",
            "remove": f"removed {', '.join(ch['players'])}",
            "mode": MODE_LABEL.get(ch.get("mode") or "", "").lower(),
            "clear": "cleared (both lists empty, neutral, no \"looking for\" line)",
            # R2a: his "looking for" line, or its clear
            "looking": (f"looking for {ch['text']}" if ch.get("text") else "looking for: cleared")}[ch["action"]]
    return (f"**Applied:** trade block, {m}: {what} (`config/TRADE_BLOCK.json`).\n\n"
            f"Before:\n{_json_block(ch['before'])}\n\nAfter:\n{_json_block(ch['after'])}\n\n"
            + "".join(f"- {n}\n" for n in ch["notes"])
            + f"\nNo prices change. The hub refreshes now ({ch['cause']}); a second comment follows.")


def ledger_comment(base: Path, row: dict, now: datetime) -> str:
    from modules import move_ledger as ml
    claimed = datetime.fromisoformat(row["claimed_at"])
    lines = [f"**Applied:** ledger entry {row['id']}: `{row['text']}`.", ""]
    if row["kind"] == "move":
        q = row["parsed"]
        parts = ([f"+{n}" for n in q["add"]] + [f"-{n}" for n in q["drop"]]
                 + [f"IL+{n}" for n in q["il_place"]] + [f"IL-{n}" for n in q["il_activate"]]
                 + [f"+{n} to IL" for n in q.get("add_il") or []])        # S5: a stash
        lines.append(f"{q['manager']}: {' '.join(parts)}.")
    else:
        lines.append("; ".join(f"{s['manager']} gets {', '.join(s['gets'])}" for s in row["parsed"]["sides"]) + ".")
    lines.append(f"Claimed {claimed:%a %m-%d %I:%M %p} Pacific: it counts in week {row['claim_week']}'s "
                 f"budget and takes effect in the Mon {date.fromisoformat(row['window']):%m-%d} window "
                 f"(week {row['window_week']}).")
    if row["kind"] == "move" and ml.entry_adds(row["parsed"]):
        from modules.claim_time import world_at
        world = world_at(base, claimed, now)
        rows, states = ml.read_rows(base), ml.read_states(base)
        used = ml.adds_used(world, ml.entries(rows), states, row["claim_week"])
        m = row["parsed"]["manager"]
        lines.append(f"{m}: {len(used.get(m, []))} of {world.budget} used in week {row['claim_week']}.")
    lines += ["", "Checks: " + "; ".join(row["checks"]), "",
              "This week's line does not change (a claim takes effect next Monday); title odds and "
              "the hub refresh now. The effect follows in a second comment."]
    return "\n".join(lines)


# =============================================================================
# the effect (after the refresh)
# =============================================================================

def snapshot(base: Path, now: datetime) -> dict:
    """This week's win % per matchup and the title odds, as on disk now."""
    from modules.data_loader import load_all_data
    from modules.week_state import week_for_date
    data = load_all_data(base, current_week=None)
    week = week_for_date(data, now.date())
    out = {"week": week, "lines": None, "title_odds": None}
    lp = base / "output" / f"live_lines_week{week}.json"
    if lp.is_file():
        line = json.loads(lp.read_text(encoding="utf-8"))
        out["lines"] = {f"{ln['manager_a']}|{ln['manager_b']}": [ln["win_prob_a"], ln["win_prob_b"]]
                        for ln in line["lines"]}
        out["line_generated_at"] = line.get("generated_at")
    tp = base / "output" / "title_odds_latest.json"
    if tp.is_file():
        t = json.loads(tp.read_text(encoding="utf-8"))
        out["title_odds"] = (t.get("row") or t).get("title_odds")
    return out


FACTS_ONLY_OK = "No prices change; the hub's trade block is updated."
JOURNAL_OK = "No prices change; the journal entry is saved (the hub does not show the journal)."   # G1
QUEUE_OK = "No prices change; the queued move is saved (the hub never shows the queue)."            # G3c
NO_ENTRY_OK = "No prices change; the hub's flags are updated."                                     # HF1


def effect_text(before: dict, after: dict, run_row) -> str:
    if run_row is None:
        return "The refresh did not run; the 12:01 AM run prices the change."
    outcome = run_row.get("outcome")
    if run_row.get("facts_only"):
        # a trade-block entry (task 49): nothing to price, only the hub's facts
        if outcome == "refused":
            return (f"No prices change. The hub's refresh failed ({run_row.get('error')}); the entry "
                    "stands, the failure issue has the details, and the 12:01 AM run rebuilds the hub.")
        if outcome == "deferred":
            why = next((s.get("detail") for s in run_row.get("steps") or []
                        if s.get("outcome") == "deferred"), "")
            return ("No prices change. The hub's trade block updates with the next run that rebuilds "
                    f"the hub ({why}).")
        return FACTS_ONLY_OK
    if outcome == "refused":
        return (f"The refresh failed ({run_row.get('error')}). The entry stands; the failure issue "
                "has the details, and the 12:01 AM run prices it.")
    if outcome == "deferred":
        return ("Priced by the 12:01 AM run: last night's games are not banked yet, and the nightly "
                "run banks them first.")
    if outcome == "locked":
        return "Priced after tonight's games (lines and title odds are locked while games are on)."
    lines = [f"**Effect** (week {after['week']}):"]
    for k, (a0, b0) in (before.get("lines") or {}).items():
        a, b = k.split("|")
        a1, b1 = (after.get("lines") or {}).get(k, [None, None])
        if a1 is None:
            continue
        lines.append(f"- {a} vs {b}: {a} {a0:.1f}% \u2192 {a1:.1f}%"
                     + ("" if abs(a1 - a0) >= 0.05 else " (unchanged)"))
    t0, t1 = before.get("title_odds") or {}, after.get("title_odds") or {}
    for m in sorted(t1, key=lambda m: -t1[m]):
        if m in t0:
            lines.append(f"- {m} title odds {t0[m]:.1f}% \u2192 {t1[m]:.1f}%")
    return "\n".join(lines)


# =============================================================================
# the CLI
# =============================================================================

def _gh_output(**kv) -> None:
    out = os.environ.get("GITHUB_OUTPUT")
    if not out:
        return
    with open(out, "a", encoding="utf-8") as f:
        for k, v in kv.items():
            f.write(f"{k}={str(v).replace(chr(10), ' ')}\n")


def queue(event: dict, open_issues: list) -> list:
    """[(issue dict, is_event)] in issue order: the event's issue, then every
    other open issue of Nick's never answered (no entry-refused label, no bot
    label). An event with no issue (a push, a schedule: the catch-up of a run
    that is not an entry's) gives the open issues only. A QUESTION ("Price:",
    "Scout:"; G1, modules/gm_issue.is_ask) is never an entry: ask.yml answers
    it, and it is skipped here, the event's issue and the open ones alike."""
    from modules.gm_issue import is_ask
    ev = event.get("issue")
    if ev and is_ask(ev.get("title")):
        ev = None
    items = {} if not ev else {
        int(ev["number"]): ({"number": int(ev["number"]), "title": ev["title"],
                             "author": (ev.get("user") or {}).get("login"),
                             "created_at": ev["created_at"], "edited_at": ev.get("updated_at"),
                             "labels": [x["name"] for x in ev.get("labels") or []],
                             "state": ev.get("state")}, True)}
    for i in open_issues or []:
        n = int(i["number"])
        labels = [x["name"] for x in i.get("labels") or []]
        author = (i.get("author") or {}).get("login")
        if n in items or str(author).lower() != NICK or REFUSED_LABEL in labels \
                or any(b in labels for b in BOT_LABELS) or is_ask(i.get("title")):
            continue
        items[n] = ({"number": n, "title": i["title"], "author": author, "created_at": i["createdAt"],
                     "labels": labels, "state": "open"}, False)
    return [items[n] for n in sorted(items)]


ERROR_TEXT = ("**Not applied** (nothing was saved): the engine failed while checking this entry "
              "({err}). It is not a problem with the title as far as the engine knows. Edit the title "
              "to retry it (an unchanged edit is enough once the cause is fixed), or enter it from "
              "the desk.")


def apply_guarded(base: Path, title: str, issue: int, created_at: datetime, now: datetime,
                  edited_at: datetime = None) -> dict:
    """apply_one, never raising: anything but a refusal is an "error" verdict
    with a comment. Nothing is undone here, and nothing needs to be: every
    writer apply_one calls (move_ledger.add, overrides.apply,
    trade_block.apply) writes last, after its checks, and everything apply_one
    does after a write is guarded (an "applied" with a short comment). So an
    exception that reaches this point was raised before anything was saved."""
    try:
        return apply_one(base, title, issue, created_at, now, edited_at)
    except Exception as e:                               # noqa: BLE001 -- answered, never silent
        return {"verdict": "error", "cause": None, "facts_only": False,
                "comment": ERROR_TEXT.format(err=f"{type(e).__name__}: {e}")}


def gm_receipts(job: str = None, log=print) -> list:
    """The GM receipts this run applies (GM4): the dispatched one (GM_MOVE, fetched by its id), then every
    one still waiting. Soft: no Worker configured, or one that can't be reached, applies none (the next run
    catches up); a forged or unknown id applies nothing."""
    from modules import gm_moves
    url, token = os.environ.get("GM_WORKER_URL", ""), os.environ.get("GM_UPLOAD_TOKEN", "")
    if not url or not token:
        if job:
            log(f"GM move job {job}: no Worker configured (GM_WORKER_URL, GM_UPLOAD_TOKEN): not applied")
        return []
    out, ids = [], set()
    if job:
        try:
            j = gm_moves.fetch_job(url, token, job)
            if j.get("purpose") != "apply":
                raise gm_moves.JobError("not a receipt")
            out.append(j)
            ids.add(j["id"])
        except gm_moves.JobError as e:
            log(f"GM move job {job}: refused ({e})")
    try:
        for r in gm_moves.fetch_receipts(url, token):
            if r.get("id") not in ids:
                out.append(r)
                ids.add(r.get("id"))
    except gm_moves.JobError as e:
        log(f"GM moves: the waiting receipts weren't fetched ({e})")
    return out


def apply_gm(base: Path, receipt: dict, now: datetime) -> dict:
    """gm_moves.apply_receipt with the engine's own output swallowed (it can name players)."""
    import contextlib
    import io
    from modules import gm_moves
    sink = io.StringIO()
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        return gm_moves.apply_receipt(base, receipt, now)


def cmd_apply(a) -> int:
    from modules.league_clock import league_now
    base = Path(a.base_path)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    now = _league_time(a.now) if a.now else league_now()
    event = json.loads(Path(a.event).read_text(encoding="utf-8")) if a.event else {}
    open_issues = json.loads(Path(a.open_issues).read_text(encoding="utf-8")) if a.open_issues else []
    sender = (event.get("sender") or {}).get("login")
    action = event.get("action")
    try:
        snap = snapshot(base, now)
    except Exception as e:                               # noqa: BLE001 -- the effect says so; entries go on
        snap = {"week": None, "lines": None, "title_odds": None,
                "error": f"{type(e).__name__}: {e}"}
    (out / "before.json").write_text(json.dumps(snap, indent=1), encoding="utf-8")
    actions, causes, gm_acts = [], [], []
    # GM4: the receipts and the issues, in time order (a receipt binds from its Confirm, rule 17)
    order = [(_league_time(it["created_at"]), 1, ("issue", it, ev)) for it, ev in queue(event, open_issues)]
    if getattr(a, "gm", False):
        for r in gm_receipts(os.environ.get("GM_MOVE") or None):
            try:
                at = _league_time(r.get("confirmed_at"))
            except (TypeError, ValueError):
                at = now
            order.append((at, 0, ("gm", r, False)))
    order.sort(key=lambda x: (x[0], x[1]))
    for _at, _k, (what, item, is_event) in order:
        if what == "gm":
            res = apply_gm(base, item, now)
            gm_acts.append(res)
            tag = f"GM #{res['code']}" if res.get("code") else f"GM move job {res.get('job')}"
            print(f"{tag}: {res['verdict']}")
            if res["verdict"] == "applied" and res.get("journal"):    # GM5: Nick's journal; changes no price
                causes.append(f"GM journal #{res['code']}")
                actions.append({"issue": None, "verdict": "applied", "comment": None, "close": False,
                                "label": None, "unlabel": False, "facts_only": True, "journal": True,
                                "gm": res["code"]})
            elif res["verdict"] == "applied" and res.get("injury"):   # ID1: his saved draft; prices like a phone entry
                causes.append(res.get("cause") or f"GM draft #{res['code']}")
                # ID2: a flag card's "no entry" or "Keep it as is" changes no price (facts_only)
                actions.append({"issue": None, "verdict": "applied", "comment": None, "close": False,
                                "label": None, "unlabel": False, "facts_only": bool(res.get("facts_only")),
                                "injury": True, "gm": res["code"]})
            elif res["verdict"] == "applied" and res.get("team_status"):   # V5: his team status; no price
                causes.append(f"GM status #{res['code']}")
                actions.append({"issue": None, "verdict": "applied", "comment": None, "close": False,
                                "label": None, "unlabel": False, "facts_only": True, "team_status": True,
                                "gm": res["code"]})
            elif res["verdict"] == "applied" and res.get("queue"):    # G3c: Nick's queue; private, no price
                causes.append(f"GM queue #{res['code']}")
                actions.append({"issue": None, "verdict": "applied", "comment": None, "close": False,
                                "label": None, "unlabel": False, "facts_only": True, "queue": True,
                                "gm": res["code"]})
            elif res["verdict"] == "applied":
                causes.append(f"GM move #{res['code']}")
                if res.get("cause_block"):
                    actions.append({"issue": None, "verdict": "applied", "comment": None, "close": False,
                                    "label": None, "unlabel": False, "facts_only": True, "gm": res["code"]})
                else:
                    actions.append({"issue": None, "verdict": "applied", "comment": None, "close": False,
                                    "label": None, "unlabel": False, "facts_only": False, "gm": res["code"]})
            continue
        n = item["number"]
        act = {"issue": n, "verdict": None, "comment": None, "close": False, "label": None,
               "unlabel": False, "facts_only": False}
        if not authorized(item["author"], sender if is_event else item["author"]):
            act.update(verdict="unauthorized", comment=UNAUTHORIZED)
        elif (done := applied_as(base, n)) is not None:
            act.update(verdict="already", close=item.get("state") == "open",
                       comment=(f"Already applied as {done}; open a new issue to change it."
                                if is_event and action == "edited" else None))
        else:
            edited = _league_time(item["edited_at"]) if action == "edited" and item.get("edited_at") else None
            res = apply_guarded(base, item["title"], n, _league_time(item["created_at"]), now, edited)
            act["verdict"] = res["verdict"]
            act["comment"] = res["comment"]
            if res["verdict"] == "applied":
                act["close"] = True
                act["unlabel"] = REFUSED_LABEL in item["labels"]
                act["facts_only"] = bool(res["facts_only"])
                if res.get("journal"):
                    act["journal"] = True                # G1: the effect comment says so
                if res.get("queue"):
                    act["queue"] = True                  # G3c: the effect comment says so
                if res.get("no_entry"):
                    act["no_entry"] = True               # HF1: the effect comment says so
                causes.append(res["cause"])
            else:
                act["label"] = REFUSED_LABEL
        if act["comment"]:
            (out / f"{n}.md").write_text(act["comment"] + "\n", encoding="utf-8")
            act["comment_file"] = f"{n}.md"
        actions.append(act)
        print(f"issue #{n}: {act['verdict']}")
    # the GM receipts' applied rows are counted for the outputs, never answered as issues
    gm_rows = [x for x in actions if x.get("gm")]
    actions = [x for x in actions if not x.get("gm")]
    (out / "actions.json").write_text(json.dumps(actions, indent=1), encoding="utf-8")
    (out / "gm_actions.json").write_text(json.dumps(gm_acts, indent=1, ensure_ascii=False), encoding="utf-8")
    cause = causes[0] if len(causes) == 1 else (f"{len(causes)} entries: " + "; ".join(causes)
                                                 if causes else "")
    (out / "cause.txt").write_text(cause + "\n", encoding="utf-8")
    # every applied entry a trade-block one: nothing to price (task 49)
    applied = [x for x in actions + gm_rows if x["verdict"] == "applied"]
    facts_only = bool(applied) and all(x["facts_only"] for x in applied)
    _gh_output(applied="true" if causes else "false", cause=cause,
               facts_only="true" if facts_only else "false",
               **({"gm": "true" if gm_acts else "false"} if getattr(a, "gm", False) else {}))
    return 0


def cmd_effect(a) -> int:
    from modules.league_clock import league_now
    base = Path(a.base_path)
    out = Path(a.out_dir)
    before = json.loads((out / "before.json").read_text(encoding="utf-8"))
    rows = []
    p = Path(a.runs_file)
    if p.is_file():
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()[a.skip:] if x.strip()]
    # the rows after --skip are this run's: a refresh's, or (the catch-up, 5f)
    # the nightly's that applied a missed entry
    runs = [r for r in rows if r.get("mode")]
    try:
        after = snapshot(base, league_now())
    except Exception as e:                               # noqa: BLE001 -- still answered
        after = {"week": None, "lines": None, "title_odds": None, "error": f"{type(e).__name__}: {e}"}
    text = effect_text(before, after, runs[-1] if runs else None)
    # G1: a journal entry alone changes no price and no hub fact: say so, not "the trade block"
    ap = out / "actions.json"
    applied = [x for x in (json.loads(ap.read_text(encoding="utf-8")) if ap.is_file() else [])
               if x.get("verdict") == "applied"]
    if text == FACTS_ONLY_OK and applied and all(x.get("journal") for x in applied):
        text = JOURNAL_OK
    elif text == FACTS_ONLY_OK and applied and all(x.get("queue") for x in applied):
        text = QUEUE_OK
    elif text == FACTS_ONLY_OK and applied and all(x.get("no_entry") for x in applied):
        text = NO_ENTRY_OK
    (out / "effect.md").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


def unsaved_text(log_tail: str) -> str:
    return ("**Checked, but NOT saved** to the league's state: committing it failed "
            f"({log_tail or 'see the run log'}). Nothing changed in the private repo. This issue "
            "stays open, and the next run applies it again.")


def cmd_unsaved(a) -> int:
    """The entry's commit failed: no applied issue may read "Applied" or be closed."""
    out = Path(a.out_dir)
    p = out / "actions.json"
    actions = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else []
    tail = ""
    if a.log and Path(a.log).is_file():
        lines = [x.strip() for x in Path(a.log).read_text(encoding="utf-8").splitlines() if x.strip()]
        tail = lines[-1] if lines else ""
    for act in actions:
        if act["verdict"] != "applied":
            continue
        act.update(verdict="unsaved", close=False, label=None, comment=unsaved_text(tail),
                   comment_file=f"{act['issue']}.md")
        (out / act["comment_file"]).write_text(act["comment"] + "\n", encoding="utf-8")
        print(f"issue #{act['issue']}: unsaved")
    p.write_text(json.dumps(actions, indent=1), encoding="utf-8")
    return 0


def cmd_gm_finish(a) -> int:
    """GM4, after the entry's commit: Nick's issue for each receipt the run settled (its title is the
    group-chat post) and the Worker's callback. Prints the receipt codes and issue numbers only."""
    from modules import gm_moves
    p = Path(a.out_dir) / "gm_actions.json"
    acts = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else []
    gm_moves.finish(acts, a.committed, repo=os.environ.get("GITHUB_REPOSITORY", ""),
                    gh_token=os.environ.get("GH_TOKEN", ""), url=os.environ.get("GM_WORKER_URL", ""),
                    token=os.environ.get("GM_UPLOAD_TOKEN", ""))
    return 0


def cmd_check(a) -> int:
    from modules import phone_entries as pe
    try:
        p = pe.parse_title(a.title)
    except pe.TitleRefused as e:
        print(f"REFUSED: {e}")
        return 2
    print(json.dumps(p, indent=1))
    print(f"canonical: {pe.format_title(p)}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-path", default=str(ROOT))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("apply")
    p.add_argument("--event", help="the workflow's event payload ($GITHUB_EVENT_PATH); an event "
                   "with no issue, or none, applies the open issues only (the catch-up)")
    p.add_argument("--open-issues", help="gh issue list --json number,title,createdAt,author,labels")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--now", help="ISO time (tests)")
    p.add_argument("--gm", action="store_true", help="GM4: also apply the GM Worker's receipts (env GM_MOVE: "
                   "the dispatched id; GM_WORKER_URL, GM_UPLOAD_TOKEN)")
    p = sub.add_parser("gm-finish")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--committed", required=True, help="the entry commit step's outcome (success, failure, skipped)")
    p = sub.add_parser("effect")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--runs-file", default="output/nightly_runs.jsonl")
    p.add_argument("--skip", type=int, default=0)
    p = sub.add_parser("unsaved")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--log", help="the commit step's log; its last line is the reason")
    p = sub.add_parser("check")
    p.add_argument("title")
    a = ap.parse_args(argv)
    return {"apply": cmd_apply, "effect": cmd_effect, "unsaved": cmd_unsaved,
            "check": cmd_check, "gm-finish": cmd_gm_finish}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
