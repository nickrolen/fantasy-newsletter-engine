"""
closing_line.py -- the closing line: the official line (step 1c; Nick, 11-03).

Week N's line is priced ONCE more after Monday's window closes
(price_lock.window_close: the last tip minus 5 minutes, rule 4), on:
  - ROSTERS AND IL AS AT THE CLOSE: Yahoo's rosters (config/ROSTERS.json and
    data/IL_SLOTS.json, both synced after the close), with the transaction log
    confirming no transaction after the close: one RAISES (moves after the
    window break rule 4 and need Nick);
  - EVERYTHING ELSE AS AT MONDAY'S FIRST TIP: no Monday results banked (the
    as-of is Monday, nothing played; the logs are cut before Monday whenever
    this runs), and the tags from the latest tag record taken on Monday before
    the first tip (modules/tag_records.for_close: the pre-tip run's, else the
    12:01 AM run's). No such record refuses. Yahoo's projections must have
    been fetched before the first tip (PLAYERLIST's fetch stamp), or it refuses;
  - THE WEEK'S SEED, as every line of that week (live_lines_weekN.state.json).

PROJECTIONS AS AT THE FIRST TIP, FROM A COPY THE ENGINE KEEPS (H51, 11-17):
every run on a window Monday before the first tip that records tags also
copies the live PLAYERLIST to config/snapshots/pretip/PLAYERLIST_weekNN.xlsx
(capture_pretip_playerlist; state, under the config/snapshots manifest dir).
The closing line prices on the latest fetch made before the tip that the
engine still holds: the live file or that copy, whichever was fetched later
while still before the tip (playerlist_at_tip). So Monday's Step 4.75 refetch
after the tip (11-16, 6:28 PM) no longer refuses the close; with no pre-tip
copy and a post-tip live file it still refuses. A copy's stamp must describe
its rows and be before the tip, or it refuses.
No special case for a player added after his own game tipped: Yahoo locks a
player once his game starts (Nick).

THE INPUTS THAT MOVE AFTER THE CLOSE, PINNED (H52, 11-17). A closing line
priced late (the 12:05 AM retry, or a night later once the nightly goes on
after a refusal) must not read what moved since. Each is kept, or cut, at the
moment the closing line is defined at, the same pattern as the PLAYERLIST copy:
  - THE IL SLOTS, AS AT THE CLOSE: IL moves are not transactions, so the
    transaction check cannot see a Tuesday IL change. The first sync at or
    after the close (the closing run's own) keeps data/IL_SLOTS.json as
    config/snapshots/close/IL_SLOTS_weekNN.json (capture_il_at_close; never
    overwritten); the closing line prices on that copy (il_at_close), and
    refuses without it.
  - output/stakes.json, AS AT THE TIP: every pricing run rewrites it, and so
    does Monday's weekly build (Step 6, kind weekly_build, after the tip: week
    5's 12:05 AM close on 11-17 read the 6:36 PM build's file). Every run on a
    window Monday before the first tip that prices title odds keeps it as
    config/snapshots/pretip/stakes_weekNN.json (capture_pretip_stakes); the
    closing line reads the latest of the copy and the live file whose as_of
    is before the tip (stakes_at_tip), through data.stakes_file, and refuses
    with neither.
  - THE LOGS BEHIND THE KEEP CHANCES, AS OF SUNDAY: keeper_history.live_inputs
    read the live logs uncut; pre_close_data now sets data.logs_before (the
    window Monday) and the keeper watch cuts this season's rows before it.
  - THE PLAN'S CLOCK, THE CLOSE: the roster plan anchors tags and the IL
    file's week at its run's clock (data.plan_now). The closing line used the
    pricing run's own time, so a Monday-evening price and a Tuesday 12:05 AM
    price anchored a day apart; it now uses the window close itself, which is
    after the close (the week is locked) and the same whenever it runs.

INJURY ENTRIES AS AT MONDAY'S FIRST TIP (Step 3a, task 26): the overrides are
rebuilt as they stood at the first tip from output/override_history.jsonl
(modules/override_history.as_of: every change after the tip undone, newest
first), and the line RAISES when an entry that governs the week was changed
after the tip with no history record to undo (its updated_at says so), or when
the file disagrees with the history. Entries written before the history began
carry no updated_at and count as before the tip; no time is invented for them.

It uses no information from after the close, so it can run any time after it
(H52: the cloud's closing run right after the close; Tuesday's 12:05 AM run,
before the log pull, is the fallback). It
refuses before the close, and run twice it is byte-identical: the payload
carries the close, never the time it was computed; a second run that would
write different bytes raises (ClosingChanged) and writes nothing.

Writes:
  output/closing_line_weekN.json          the line (refresh_lines' payload shape)
  data/calibration/published_lines.json   its records, source "closing": SCORED,
                                          the headline (calibration_log)
  output/title_odds_history.jsonl         title odds re-priced at the close on
                                          the same information, one row marked
                                          kind "closing" (run id closing-weekN)
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path


class ClosingRefused(RuntimeError):
    """The closing line cannot be priced (and nothing was written)."""


class ClosingChanged(ClosingRefused):
    """A second run would write a different closing line or title-odds row."""


def closing_path(base_path, week: int) -> Path:
    return Path(base_path) / "output" / f"closing_line_week{int(week)}.json"


def run_id_for(week: int) -> str:
    return f"closing-week{int(week)}"


# =============================================================================
# the weekly build prints the closing line (5g s.7; Nick, 11-25)
# =============================================================================
#
# From 11-30 the newsletter is built on Monday night, after the add window
# closes. Week N's issue then prints week N+1's lines from Monday's closing
# line (output/closing_line_week<N+1>.json, already priced by the closing run
# and already in the calibration log as source "closing"); Step 6 prices no
# line of its own. Before the close it prices its own, as before (the Monday-
# morning fallback). After the close with no closing line it RAISES, unless
# --own-line asks for its own line (then marked published after the first tip,
# calibration_log.AFTER_FIRST_TIP).

class ClosingLineMissing(RuntimeError):
    """Step 6 after week N+1's close, with no closing line on file and no --own-line."""


LINE_PARTS_CLOSING = {
    "lines": "the closing line: spread, moneyline, over/under, win chances and projected finals",
    "previews": "this report: positions, starts, health and key players, from today's rosters and tags",
}


def for_weekly_build(base_path, report_week: int, schedule_weeks, nba_schedule, *, now: datetime,
                     own_line: bool = False) -> dict:
    """Where week `report_week`'s issue takes its week N+1 lines from.

    {"kind": "closing", "week": N+1, "close": ..., "path": rel path, "payload": the file}
        after week N+1's window has closed, the closing line on file;
    {"kind": "own", "week": N+1, "close": ..., "after_close": bool, "why": text}
        before the close (today's behaviour), or after it with own_line;
    None when week N+1 is not in the schedule (no lines to print).
    Raises ClosingLineMissing after the close with no closing line and no
    own_line, naming the file and the way out."""
    from . import price_lock
    if now.tzinfo is None:
        raise ValueError("for_weekly_build needs the league clock (an aware time)")
    nxt = int(report_week) + 1
    entry = next((w for w in schedule_weeks if int(w["week"]) == nxt), None)
    if entry is None:
        return None
    monday = date.fromisoformat(str(entry["start_date"])[:10])
    close = price_lock.window_close(monday, nba_schedule)
    out = {"week": nxt, "close": close.isoformat(timespec="seconds")}
    if now < close:
        return dict(out, kind="own", after_close=False,
                    why=f"built before week {nxt}'s window closed ({close.isoformat(timespec='minutes')}): "
                        "the report prices its own line (the Monday-morning fallback)")
    path = closing_path(base_path, nxt)
    rel = path.relative_to(Path(base_path)).as_posix() if path.is_absolute() else path.as_posix()
    if own_line:
        return dict(out, kind="own", after_close=True,
                    why=f"--own-line after week {nxt}'s window closed: the report prices its own line "
                        f"from the end of week {report_week}; it does not count the games played since")
    if not path.is_file():
        none = none_path(base_path, nxt)
        extra = (f" ({none.name} records that week {nxt} has no closing line)" if none.is_file()
                 else "")
        raise ClosingLineMissing(
            f"{rel} is missing{extra}: week {nxt}'s window closed {close.isoformat(timespec='minutes')}, "
            f"so week {report_week}'s issue prints Monday's closing line. Wait for the closing run "
            f"(about 20 minutes after the close; its run row says \"Closing line priced\") and "
            f"python scripts\\state.py pull, then run Step 6 again. Or run Step 6 with --own-line "
            f"to price its own line from the end of week {report_week} (it will not count the games "
            f"played since, and the calibration log marks it published after the first tip).")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if int(payload.get("week", -1)) != nxt or payload.get("kind") != "closing":
        raise ClosingLineMissing(f"{rel} is not week {nxt}'s closing line (week {payload.get('week')!r}, "
                                 f"kind {payload.get('kind')!r})")
    return dict(out, kind="closing", path=rel, payload=payload)


class LinesUnknown(ValueError):
    """A stats report that does not say where its lines come from (pre-5g)."""


def _day(iso: str) -> str:
    d = datetime.fromisoformat(str(iso))
    return f"{d:%A} {d:%m-%d}"


def lines_text(meta_lines: dict, report_week: int) -> dict:
    """What the drafting prompt (Part 1) and the formatted report say about
    where week N+1's Betting Lines come from (5g s.4, s.7), from the report's
    metadata.lines. {"prompt": one instruction for Part 1, "note": one line
    for the formatted report's Betting Lines block}. Raises LinesUnknown for a
    report with no metadata.lines (built before 5g: rerun Step 6)."""
    if not isinstance(meta_lines, dict) or "source" not in meta_lines:
        raise LinesUnknown(f"the week {report_week} stats report does not say where its betting lines "
                           "come from (metadata.lines; a report from before 5g): rerun Step 6")
    nxt, src = int(meta_lines.get("week", report_week + 1)), meta_lines["source"]
    if src is None:
        return {"prompt": f"This report has no week-{nxt} betting lines; Section 3 has no lines to quote.",
                "note": f"*No week-{nxt} betting lines in this report.*"}
    if src == "closing":
        return {"prompt": (f"These week-{nxt} lines are Monday's closing line, set when the add window "
                           "closed. Say so in one sentence in the Betting Lines section; the hub carries "
                           "the live line from here."),
                "note": (f"*Lines: Monday's closing line for week {nxt} ({meta_lines.get('file')}, priced at "
                         f"the window's close, {meta_lines.get('close')}). The rest of each preview "
                         "(positions, starts, health, key players) is this report's own, from today's "
                         f"rosters and tags. Title odds: {meta_lines.get('title_odds')}.*")}
    if src != "own":
        raise LinesUnknown(f"metadata.lines.source {src!r} is neither closing nor own")
    priced = meta_lines.get("priced_at")
    if not priced or not meta_lines.get("close"):
        raise LinesUnknown("metadata.lines has no priced_at or close: rerun Step 6")
    monday = date.fromisoformat(str(meta_lines["close"])[:10])
    mon = f"Monday {monday:%m-%d}"
    if meta_lines.get("after_close"):
        p_day = datetime.fromisoformat(str(priced)).date()
        games = (f"{mon}'s games" if (p_day - monday).days <= 1
                 else f"the games played from {mon} on")
        what = (f"These week-{nxt} lines were priced {_day(priced)} from the end of week {report_week}: "
                f"they do not count {games}.")
        return {"prompt": what + (" Say so in one sentence in the Betting Lines section, and point "
                                  "readers to the hub for the live line."),
                "note": f"*Lines: this report's own (--own-line). {what} The hub carries the live line.*"}
    what = (f"These week-{nxt} lines were priced {_day(priced)}, before the add window closed, from the "
            f"end of week {report_week}; they are this issue's own line, not the closing line.")
    return {"prompt": what + " No sentence about where they come from is needed.",
            "note": f"*Lines: {what}*"}


# =============================================================================
# when is a closing line due? (step 1c-ii, HANDOFF_STEP1C2 s.3)
# =============================================================================
#
# The scheduled nightly run asks this before its own steps. The answer is the
# LATEST window day (a fantasy week's first day) whose close has passed; it is
# due unless that week already has its closing line or its "no closing line"
# record. So a missed night is caught up on the next one, and a week is never
# priced twice. Only the latest week is ever considered: a closing line priced
# a week late would see moves made after its close.
#
# "No closing line this week" (HANDOFF s.3): a week whose Monday has no tag
# record from before its first tip (tag_records.NoPretipTags) cannot be priced
# now or ever, so it is recorded ONCE in output/closing_none_weekN.json and
# never retried. Every other refusal is retried the next night: those are
# fixable (a sync, a schedule refetch, Nick's ruling). Since H52 the night
# goes on after one (ClosingChanged excepted), and the cloud's closing run
# prices it first, right after the close (run_guard's "closing" firings).
# Nick can record one by hand when a refusal is permanent:
#     python scripts\nightly.py --no-closing-line --week N --reason "..."


PRETIP_DIR = Path("config") / "snapshots" / "pretip"


def pretip_playerlist_path(base_path, week: int) -> Path:
    """Week `week`'s pre-tip PLAYERLIST copy (state: config/snapshots is a
    manifest dir)."""
    return Path(base_path) / PRETIP_DIR / f"PLAYERLIST_week{int(week):02d}.xlsx"


def _playerlist_stamp(path: Path, what: str):
    """(fetched_at aware, stamp) of a PLAYERLIST workbook whose stamp describes
    its rows. Raises ClosingRefused otherwise (no stamp, naive, or rows that
    changed since the fetch)."""
    import pandas as pd
    from .playerlist_freshness import DATA_SHEET, assess, read_stamp
    st = read_stamp(path) or {}
    if not st.get("fetched_at"):
        raise ClosingRefused(f"{what} has no fetch stamp")
    at = _aware(st["fetched_at"], f"{what}'s fetch stamp")
    frame = pd.read_excel(path, sheet_name=DATA_SHEET)
    if assess(frame, st, today=at.date())["how"] != "stamp":
        raise ClosingRefused(f"{what}'s fetch stamp ({st['fetched_at']}) does not describe its rows "
                             "(edited or pasted since the fetch): it cannot vouch for the projections "
                             "as at the first tip.")
    return at, st


def playerlist_at_tip(base_path, week: int, first_tip: datetime) -> dict:
    """The PLAYERLIST the closing line prices on: the latest fetch made before
    `first_tip` among the live file and the week's pre-tip copy.
    {"path": Path, "rel": "data/PLAYERLIST.xlsx" | the copy's, "fetched_at":
    aware, "source": "live" | "pretip copy"}. Raises ClosingRefused when
    neither was fetched before the tip, or a copy's stamp cannot vouch for it."""
    base = Path(base_path)
    live = base / "data" / "PLAYERLIST.xlsx"
    copy = pretip_playerlist_path(base, week)
    found, late = [], []
    if copy.is_file():
        rel = copy.relative_to(base).as_posix()
        at, _st = _playerlist_stamp(copy, rel)
        if at >= first_tip:
            raise ClosingRefused(f"{rel} was fetched {at.isoformat(timespec='minutes')}, after Monday's "
                                 f"first tip ({first_tip.isoformat(timespec='minutes')}): a pre-tip "
                                 "copy must be from before the tip (it was not written by "
                                 "capture_pretip_playerlist?).")
        found.append({"path": copy, "rel": rel, "fetched_at": at, "source": "pretip copy"})
    if live.is_file():
        try:
            at, _st = _playerlist_stamp(live, "data/PLAYERLIST.xlsx")
        except ClosingRefused:
            if not found:
                raise
            at = None
        if at is not None and at < first_tip:
            found.append({"path": live, "rel": "data/PLAYERLIST.xlsx", "fetched_at": at,
                          "source": "live"})
        elif at is not None:
            late.append(at)
    if not found:
        when = (f"was fetched {late[0].isoformat(timespec='minutes')}, " if late else "")
        raise ClosingRefused(f"data/PLAYERLIST.xlsx {when}after Monday's first tip "
                             f"({first_tip.isoformat(timespec='minutes')}), and there is no pre-tip "
                             f"copy ({copy.relative_to(base).as_posix()}): the closing line's "
                             "projections are as at the first tip.")
    # the latest fetch before the tip; a tie (the copy of the live file) reads the copy
    return max(found, key=lambda f: (f["fetched_at"], f["source"] == "pretip copy"))


def capture_pretip_playerlist(base_path, now: datetime) -> str:
    """On a window Monday before the first tip, copy the live PLAYERLIST to
    the week's pre-tip copy (H51). Called by every nightly-family run that
    records tags (modules/nightly.py), so the copy is the live file as at the
    last run before the tip, whatever Monday's manual steps do later.
    Returns what it did (one line for the run record). Writes nothing on any
    other day, after the tip, when the live file was fetched after the tip,
    or when the copy already holds a later (or the same) fetch."""
    import os
    import shutil
    from . import price_lock
    from .data_loader import load_nba_schedule, load_schedule
    from .nba_schedule import schedule_path
    base = Path(base_path)
    if now.tzinfo is None:
        raise ValueError("capture_pretip_playerlist needs the league clock (aware)")
    from .league_clock import league_tz
    day = now.astimezone(league_tz()).date()
    sched = load_schedule(base / "config" / "SCHEDULE.json")
    week = next((int(w["week"]) for w in sched.get("weeks", [])
                 if str(w["start_date"])[:10] == day.isoformat()), None)
    if week is None:
        return "not a window day: no pre-tip PLAYERLIST copy"
    first = price_lock.first_tip(day, load_nba_schedule(schedule_path(base)))
    if first is None or now >= first:
        return "after the first tip: the pre-tip PLAYERLIST copy stands"
    live = base / "data" / "PLAYERLIST.xlsx"
    at, _st = _playerlist_stamp(live, "data/PLAYERLIST.xlsx")
    if at >= first:
        return (f"data/PLAYERLIST.xlsx was fetched {at.isoformat(timespec='minutes')}, after the first "
                "tip: not copied")
    copy = pretip_playerlist_path(base, week)
    if copy.is_file():
        had, _ = _playerlist_stamp(copy, copy.relative_to(base).as_posix())
        if had >= at:
            return (f"pre-tip PLAYERLIST copy for week {week} already holds the fetch of "
                    f"{had.isoformat(timespec='minutes')}")
    copy.parent.mkdir(parents=True, exist_ok=True)
    tmp = copy.with_name(copy.name + ".tmp")
    shutil.copyfile(live, tmp)
    os.replace(tmp, copy)
    return (f"pre-tip PLAYERLIST copy for week {week}: the fetch of {at.isoformat(timespec='minutes')}"
            f" -> {copy.relative_to(base).as_posix()}")


CLOSE_DIR = Path("config") / "snapshots" / "close"


def il_close_path(base_path, week: int) -> Path:
    """Week `week`'s IL slots as at the close (state: config/snapshots)."""
    return Path(base_path) / CLOSE_DIR / f"IL_SLOTS_week{int(week):02d}.json"


def _il_blob(path: Path, what: str) -> dict:
    blob = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(blob, dict) or "slots" not in blob or "fantasy_week" not in blob:
        raise ClosingRefused(f"{what} is not an IL slots file (slots, fantasy_week)")
    return blob


def capture_il_at_close(base_path, week: int, close: datetime) -> str:
    """After a sync at or after week `week`'s close: keep data/IL_SLOTS.json
    as the week's IL-at-the-close copy, once (the first sync after the close
    wins; never overwritten). Returns what it did (one line for the run
    record). Writes nothing when the live file was fetched before the close
    or is for another fantasy week, or when the copy exists."""
    import os
    import shutil
    base = Path(base_path)
    copy = il_close_path(base, week)
    rel = copy.relative_to(base).as_posix()
    if copy.is_file():
        had = _il_blob(copy, rel)
        return f"IL slots at week {week}'s close already kept ({rel}, fetched {had.get('fetched_at')})"
    live = base / "data" / "IL_SLOTS.json"
    blob = _il_blob(live, "data/IL_SLOTS.json")
    at = _aware(blob.get("fetched_at"), "data/IL_SLOTS.json's fetch time")
    if at < close:
        return (f"data/IL_SLOTS.json was fetched {at.isoformat(timespec='minutes')}, before week {week}'s "
                f"close: not kept")
    if int(blob["fantasy_week"]) != int(week):
        return (f"data/IL_SLOTS.json is for fantasy week {blob['fantasy_week']}, not {week}: not kept "
                "(the closing line refuses without its IL copy)")
    copy.parent.mkdir(parents=True, exist_ok=True)
    tmp = copy.with_name(copy.name + ".tmp")
    shutil.copyfile(live, tmp)
    os.replace(tmp, copy)
    return f"IL slots at week {week}'s close: the sync of {at.isoformat(timespec='minutes')} -> {rel}"


def il_at_close(base_path, week: int, close: datetime) -> dict:
    """The IL slots the closing line prices on: week `week`'s copy as at the
    close. {"blob", "rel", "fetched_at"}. Raises ClosingRefused without one, or
    when it is not from at or after the close, or for another fantasy week."""
    base = Path(base_path)
    copy = il_close_path(base, week)
    rel = copy.relative_to(base).as_posix()
    if not copy.is_file():
        raise ClosingRefused(f"{rel} is missing: the closing line's IL slots are as at the close, kept "
                             "by the first sync after it (nightly.py --closing syncs, then keeps them). "
                             "Run the closing run, which syncs first.")
    blob = _il_blob(copy, rel)
    at = _aware(blob.get("fetched_at"), f"{rel}'s fetch time")
    if at < close:
        raise ClosingRefused(f"{rel} was fetched {at.isoformat(timespec='minutes')}, before the close "
                             f"({close.isoformat(timespec='minutes')})")
    if int(blob["fantasy_week"]) != int(week):
        raise ClosingRefused(f"{rel} is for fantasy week {blob['fantasy_week']}, not {week}")
    return {"blob": blob, "rel": rel, "fetched_at": at}


def pretip_stakes_path(base_path, week: int) -> Path:
    """Week `week`'s pre-tip copy of output/stakes.json (state: config/snapshots)."""
    return Path(base_path) / PRETIP_DIR / f"stakes_week{int(week):02d}.json"


def _stakes_as_of(path: Path, what: str) -> datetime:
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ClosingRefused(f"{what} is unreadable ({e})") from None
    if not isinstance(blob, dict) or not blob.get("as_of"):
        raise ClosingRefused(f"{what} has no as_of: it cannot be placed against the first tip")
    return _aware(blob["as_of"], f"{what}'s as_of")


def capture_pretip_stakes(base_path, now: datetime) -> str:
    """On a window Monday before the first tip, after a run priced title odds
    (which rewrote output/stakes.json): keep it as the week's pre-tip stakes
    copy, unless the copy already holds a later (or the same) as_of. Returns
    what it did. Writes nothing on any other day, after the tip, or when the
    live file's as_of is at or after the tip."""
    import os
    import shutil
    from . import price_lock
    from .data_loader import load_nba_schedule, load_schedule
    from .league_clock import league_tz
    from .nba_schedule import schedule_path
    base = Path(base_path)
    if now.tzinfo is None:
        raise ValueError("capture_pretip_stakes needs the league clock (aware)")
    day = now.astimezone(league_tz()).date()
    sched = load_schedule(base / "config" / "SCHEDULE.json")
    week = next((int(w["week"]) for w in sched.get("weeks", [])
                 if str(w["start_date"])[:10] == day.isoformat()), None)
    if week is None:
        return "not a window day: no pre-tip stakes copy"
    first = price_lock.first_tip(day, load_nba_schedule(schedule_path(base)))
    if first is None or now >= first:
        return "after the first tip: the pre-tip stakes copy stands"
    live = base / "output" / "stakes.json"
    if not live.is_file():
        return "output/stakes.json is missing: no pre-tip stakes copy"
    at = _stakes_as_of(live, "output/stakes.json")
    if at >= first:
        return f"output/stakes.json is as of {at.isoformat(timespec='minutes')}, after the first tip: not copied"
    copy = pretip_stakes_path(base, week)
    if copy.is_file() and _stakes_as_of(copy, copy.relative_to(base).as_posix()) >= at:
        return f"pre-tip stakes copy for week {week} already holds a run as of {at.isoformat(timespec='minutes')} or later"
    copy.parent.mkdir(parents=True, exist_ok=True)
    tmp = copy.with_name(copy.name + ".tmp")
    shutil.copyfile(live, tmp)
    os.replace(tmp, copy)
    return (f"pre-tip stakes copy for week {week}: the run as of {at.isoformat(timespec='minutes')} -> "
            f"{copy.relative_to(base).as_posix()}")


def stakes_at_tip(base_path, week: int, first_tip: datetime) -> dict:
    """The stakes file the closing line's roster plan reads: the latest of the
    week's pre-tip copy and the live output/stakes.json whose as_of is before
    `first_tip`. {"path", "rel", "as_of", "source"}. Raises ClosingRefused
    when neither is."""
    base = Path(base_path)
    found = []
    for path, src in ((pretip_stakes_path(base, week), "pretip copy"), (base / "output" / "stakes.json", "live")):
        if path.is_file():
            rel = path.relative_to(base).as_posix()
            at = _stakes_as_of(path, rel)
            if at < first_tip:
                found.append({"path": path, "rel": rel, "as_of": at, "source": src})
    if not found:
        raise ClosingRefused(f"no stakes file as at Monday's first tip ({first_tip.isoformat(timespec='minutes')}): "
                             f"output/stakes.json is from after it and there is no pre-tip copy "
                             f"({pretip_stakes_path(base, week).relative_to(base).as_posix()}). The roster "
                             "plan's injured-drop decisions read the stakes as at the tip.")
    return max(found, key=lambda f: (f["as_of"], f["source"] == "pretip copy"))


def none_path(base_path, week: int) -> Path:
    return Path(base_path) / "output" / f"closing_none_week{int(week)}.json"


def settled(base_path, week: int) -> str:
    """"priced", "none" or "" (neither the line nor the record exists)."""
    if closing_path(base_path, week).is_file():
        return "priced"
    if none_path(base_path, week).is_file():
        return "none"
    return ""


def latest_closed_week(now: datetime, weeks, schedule):
    """The week of the latest window day whose close is at or before `now`
    (None before the first close). weeks: SCHEDULE.json's week entries;
    schedule: the NBA schedule (tip times). Raises price_lock's TipTimeMissing
    / NoGames for a window day whose close cannot be placed."""
    from . import price_lock
    if now.tzinfo is None:
        raise ValueError("latest_closed_week needs an aware time")
    days = sorted(((date.fromisoformat(str(w["start_date"])[:10]), int(w["week"])) for w in weeks),
                  reverse=True)
    for day, week in days:
        if day > now.date():
            continue
        if price_lock.window_close(day, schedule) <= now:
            return week
    return None


def due(base_path, now: datetime, data=None):
    """The week whose closing line the scheduled nightly run must price first,
    or None."""
    from .data_loader import load_all_data
    data = data or load_all_data(base_path, current_week=None)
    week = latest_closed_week(now, data.schedule.get("weeks", []), data.nba_schedule)
    if week is None or settled(base_path, week):
        return None
    return week


def closed_unsettled(base_path, now: datetime, data) -> list:
    """H52: every week whose window has closed by `now` with neither its
    closing line nor its "no closing line" record, from the first week that
    has either on (weeks before the closing line existed are not counted).
    due() only ever offers the LATEST closed week, so once the next window
    closes, an earlier refused week is never retried: the hub names it."""
    from . import price_lock
    weeks = sorted(((date.fromisoformat(str(w["start_date"])[:10]), int(w["week"]))
                    for w in data.schedule.get("weeks", [])), key=lambda x: x[1])
    settled_weeks = [w for _d, w in weeks if settled(base_path, w)]
    if not settled_weeks:
        return []
    out = []
    for day, w in weeks:
        if w < min(settled_weeks) or day > now.date():
            continue
        if price_lock.first_tip(day, data.nba_schedule) is None:
            continue
        if price_lock.window_close(day, data.nba_schedule) <= now and not settled(base_path, w):
            out.append(w)
    return out


def refusal_note(base_path, now: datetime, data) -> str:
    """H52: the hub's banner when a closing line is refused and not yet
    settled: "Week N's closing line refused: <error>" (the latest closing run
    for the due week refused), and every earlier closed week left unsettled.
    "" when there is nothing to say."""
    from .jsonl_log import read_rows
    from .nightly import RUNS_FILE
    weeks = closed_unsettled(base_path, now, data)
    if not weeks:
        return ""
    rows = read_rows(Path(base_path) / RUNS_FILE) if (Path(base_path) / RUNS_FILE).is_file() else []
    due_week = due(base_path, now, data=data)
    bits = []
    for w in weeks:
        if w == due_week:
            last = next((r for r in reversed(rows) if r.get("mode") == "closing" and r.get("week") == w), None)
            if last is not None and last.get("outcome") == "refused":
                err = " ".join(str(last.get("error") or "refused").split())
                bits.append(f"Week {w}'s closing line refused: {err[:200]}. It is retried at every 12:05 AM "
                            "update until it prices or is recorded as none.")
        else:
            bits.append(f"Week {w}'s closing line was never priced: a later window has closed, so it is not "
                        f"retried. Record it: python scripts\\nightly.py --no-closing-line --week {w} "
                        "--reason \"...\"")
    return " ".join(bits)


def record_none(base_path, week: int, *, reason: str, run_id: str, now: datetime,
                by: str = "nightly.py (scheduled)") -> Path:
    """Write output/closing_none_weekN.json: week N has no closing line, once.
    Refuses when the week already has its line or its record."""
    if not str(reason or "").strip():
        raise ClosingRefused("a 'no closing line' record needs its reason")
    got = settled(base_path, week)
    if got:
        raise ClosingRefused(f"week {week} already has its closing "
                             + ("line" if got == "priced" else "'no closing line' record")
                             + ": nothing to record")
    p = none_path(base_path, week)
    p.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps({"schema": 1, "week": int(week), "outcome": "no closing line this week",
                       "reason": str(reason), "recorded_at": now.isoformat(timespec="seconds"),
                       "run_id": run_id, "by": by}, indent=2) + "\n"
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(body, encoding="utf-8")
    tmp.replace(p)
    return p


def pre_close_data(base_path, monday: date, data=None):
    """The league's data as at Monday's first tip: LINEUPS and PLAYERLOG cut
    to the days before Monday, the logs' week recomputed from what is left."""
    import pandas as pd
    from .data_loader import load_all_data
    data = data or load_all_data(base_path, current_week=None)
    cut = monday.isoformat()
    for attr in ("lineups", "playerlog"):
        df = getattr(data, attr)
        if df is not None and len(df):
            setattr(data, attr, df[df["date"].astype(str).str[:10] < cut].copy())
    wk = data.playerlog["week"].max() if len(data.playerlog) else None
    data.current_week = int(wk) if wk is not None and pd.notna(wk) else 0
    data.__dict__.pop("_roster_plans", None)
    data.__dict__.pop("_keep_chances", None)
    # H52: the keep chances' own log read (keeper_history.live_inputs) is cut here too
    data.logs_before = monday
    return data


def _aware(text: str, what: str) -> datetime:
    t = datetime.fromisoformat(str(text))
    if t.tzinfo is None:
        raise ClosingRefused(f"{what} ({text}) carries no time zone: it cannot be placed against the "
                             "close. Re-run the step that writes it (it now stamps the league clock).")
    return t


def overrides_at(base_path, data, moment: datetime) -> dict:
    """INJURY_OVERRIDES as it stood at `moment` (Monday's first tip), resolved
    the way the loader resolves it (data_loader.resolve_injury_overrides):
    the file with every change after `moment` undone from the history
    (override_history.as_of). Raises ClosingRefused when the file and the
    history disagree."""
    from . import override_history as oh
    from .data_loader import (_read_rosters_file, load_injury_overrides,
                              resolve_injury_overrides)
    base = Path(base_path)
    raw = load_injury_overrides(base / "config" / "INJURY_OVERRIDES.json")
    try:
        rebuilt, _undone = oh.as_of(raw, oh.read(base), moment)
    except oh.OverrideHistoryError as e:
        raise ClosingRefused(f"the injury entries at Monday's first tip cannot be rebuilt: {e}") from None
    pl = data.playerlist
    return resolve_injury_overrides(rebuilt, _read_rosters_file(base / "config" / "ROSTERS.json"),
                                    pl["player_name"].dropna().tolist()
                                    if "player_name" in pl.columns else [])


def align_to_close(tags, rostered) -> tuple:
    """(tags, left, joined): the pre-tip tags re-sorted to the rosters AS AT
    THE CLOSE (11-17). The tags are the pre-tip run's, but the rosters are the
    close's, and a move between the two (a 3:55 PM drop, a 4:30 PM add) moves a
    player between the record's two populations:
      - a rostered tag whose player is on no roster at the close becomes a free
        agent's tag (`left`), so it can't land on nobody
        (absence.UnresolvedTagName refused week 5's close on 11-17 for Murray
        and Mobley, both O, both dropped after the pre-tip run);
      - a free agent's tag whose player is rostered at the close becomes a
        rostered tag (`joined`).
    The tag itself never changes: still as at the tip. The NBA report's Outs
    follow the same move (H52): a rostered player's Out (nba_outs) goes with
    him to the free agents (free_agent_nba_outs), and a free agent's Out --
    recorded beside the free agents' tags since H52 -- comes in with his tag,
    so a 4:30 PM add the NBA had Out Monday is out Monday in the closing line.
    A record from before H52 has no free agents' Outs: none come in."""
    from .data_loader import PlayerIndex
    from .fetch_injury_statuses import Tags
    roster = PlayerIndex({n: n for n in rostered})
    fa = dict(tags.free_agents) if tags.free_agents is not None else None
    keep, left, joined = {}, [], []
    for name, st in dict(tags).items():
        if roster.canonical(name) is None:
            left.append(name)
            if fa is not None:
                fa.setdefault(name, st)
        else:
            keep[name] = st
    have = {roster.canonical(n) for n in keep}
    if fa is not None:
        for name in sorted(fa):
            key = roster.canonical(name)
            if key is not None and key not in have:
                keep[name] = fa.pop(name)
                have.add(key)
                joined.append(name)
    outs, fa_outs = {}, {}
    for n, d in list(dict(tags.nba_outs or {}).items()) + list(dict(getattr(tags, "free_agent_nba_outs", None)
                                                                    or {}).items()):
        if roster.canonical(n) is not None:
            outs.setdefault(n, d)
        else:
            fa_outs.setdefault(n, d)
    # IA1: the report's verdicts and the live plays entries stay with a player
    # still rostered at the close; one who left takes none (a free agent's are
    # never computed), and one who joined has none (his Yahoo tag stands)
    dec = dict(getattr(tags, "decided", None) or {})
    for part in ("nba_report", "plays", "rest", "rest_out"):      # IA2: rest entries the same way; IJ2: rest nights
        if part in dec:
            dec[part] = {n: v for n, v in dec[part].items() if roster.canonical(n) is not None}
    return (Tags(keep, fa, tags.free_agents_assumed_healthy, outs or None, fa_outs or None, dec or None),
            sorted(left), sorted(joined))


def check_inputs(base_path, data, *, monday: date, first_tip: datetime, close: datetime,
                 week: int = None) -> dict:
    """Every input the closing line takes from disk, checked against the
    close and the first tip. Raises ClosingRefused naming the input. With
    `week`, the projections are playerlist_at_tip's (the live file or the
    week's pre-tip copy); without it, the live file only."""
    from . import transaction_log as tlog
    from .playerlist_freshness import read_stamp
    base = Path(base_path)
    late = tlog.after(base, close)
    if late:
        raise ClosingRefused(
            "transaction(s) after the window closed (" + close.isoformat(timespec="minutes") + "): "
            + "; ".join(f"{t['key']} {t['time']} {t['type']} "
                        + ", ".join(f"{p['action']} {p['name']}" for p in t["players"]) for t in late)
            + ". Moves after the window break rule 4: ask Nick before the closing line is priced.")
    ros = json.loads((base / "config" / "ROSTERS.json").read_text(encoding="utf-8"))
    synced = _aware(ros.get("_last_sync"), "config/ROSTERS.json's last sync")
    if week is not None:
        # H52: the IL slots as at the close, from the copy the first sync after it kept
        il_rel = il_at_close(base, week, close)
        fetched, il_what = il_rel["fetched_at"], il_rel["rel"]
    else:
        il = json.loads((base / "data" / "IL_SLOTS.json").read_text(encoding="utf-8"))
        fetched, il_what = _aware(il.get("fetched_at"), "data/IL_SLOTS.json's fetch time"), "data/IL_SLOTS.json"
    for what, t in (("config/ROSTERS.json", synced), (il_what, fetched)):
        if t < close:
            raise ClosingRefused(f"{what} was synced at {t.isoformat(timespec='minutes')}, before the "
                                 f"close ({close.isoformat(timespec='minutes')}): the closing line's "
                                 "rosters are as at the close. Run the nightly sync first "
                                 "(python scripts\\nightly.py --closing does it).")
    if week is not None:
        chosen = playerlist_at_tip(base, week, first_tip)
        pl_at, pl_rel = chosen["fetched_at"], chosen["rel"]
    else:
        st = read_stamp(base / "data" / "PLAYERLIST.xlsx") or {}
        if not st.get("fetched_at"):
            raise ClosingRefused("data/PLAYERLIST.xlsx has no fetch stamp")
        pl_at, pl_rel = _aware(st["fetched_at"], "data/PLAYERLIST.xlsx's fetch stamp"), \
            "data/PLAYERLIST.xlsx"
        if pl_at >= first_tip:
            raise ClosingRefused(f"data/PLAYERLIST.xlsx was fetched "
                                 f"{pl_at.isoformat(timespec='minutes')}, after Monday's first tip "
                                 f"({first_tip.isoformat(timespec='minutes')}): the closing line's "
                                 "projections are as at the first tip.")
    ov = str((data.injury_overrides or {}).get("last_updated") or "")
    if ov and ov[:10] > monday.isoformat():
        raise ClosingRefused(f"config/INJURY_OVERRIDES.json was last updated {ov}, after Monday "
                             f"{monday}: the closing line's injuries are as at the first tip.")
    return {"rosters_synced": synced, "il_fetched": fetched, "playerlist_fetched": pl_at,
            "playerlist": pl_rel, "overrides_last_updated": ov or None}


def price(base_path, week: int, *, now: datetime = None, sims: int = None, title_sims: int = None,
          data=None, write: bool = True, out_base=None) -> dict:
    """Price week `week`'s closing line and its title odds. Returns
    {"outcome": "priced" | "unchanged", "line": payload, "row": history row,
     "path": ...}. Raises ClosingRefused (nothing written) on any refusal.
    out_base: where the three outputs go (tests: a scratch folder; the inputs
    are still read from base_path). Default: base_path."""
    import refresh_lines as rl                       # scripts/ on sys.path (nightly.py)
    from . import calibration_log as cal, price_lock, tag_records, title_odds_run as tor
    from . import title_odds_history as toh
    from .data_loader import SEASON_SIMS, load_all_data
    from .league_clock import league_now
    from .simulator_betting import DEFAULT_NUM_SIMULATIONS
    from .week_state import week_entry
    base = Path(base_path)
    now = now or league_now()
    sims = sims or DEFAULT_NUM_SIMULATIONS
    title_sims = title_sims or SEASON_SIMS
    full = data or load_all_data(base, current_week=None)
    monday = date.fromisoformat(str(week_entry(full, week)["start_date"])[:10])
    first = price_lock.first_tip(monday, full.nba_schedule)
    if first is None:
        raise ClosingRefused(f"week {week} opens {monday}, a day with no NBA games: no window to close")
    close = price_lock.window_close(monday, full.nba_schedule)
    if now < close:
        raise ClosingRefused(f"week {week}'s window closes {close.isoformat(timespec='minutes')}; it is "
                             f"{now.isoformat(timespec='minutes')}. The closing line is priced after "
                             "the close.")
    # H51: the projections as at the first tip, from the live file or the
    # week's pre-tip copy (playerlist_at_tip); every load below reads that one
    pl = playerlist_at_tip(base, week, first)
    paths = {"playerlist": pl["rel"]}
    if data is None and pl["rel"] != "data/PLAYERLIST.xlsx":
        full = load_all_data(base, current_week=None, paths=paths)
    row = tag_records.for_close(base, monday, first)          # NoPretipTags is a refusal too
    # H52: the IL slots as at the close, the stakes as at the tip (pinned copies)
    il = il_at_close(base, week, close)
    stakes = stakes_at_tip(base, week, first)
    close_rostered = [n for v in json.loads((base / "config" / "ROSTERS.json").read_text(
        encoding="utf-8"))["rosters"].values() for n in v]
    tags, left_tags, joined_tags = align_to_close(tag_records.as_tags(row), close_rostered)
    at_tip = overrides_at(base, full, first)
    full.injury_overrides = at_tip
    info = check_inputs(base, full, monday=monday, first_tip=first, close=close, week=week)
    sp_ = base / "output" / f"live_lines_week{week}.state.json"
    if not sp_.is_file():
        raise ClosingRefused(f"{sp_.relative_to(base).as_posix()} is missing: the closing line is "
                             "priced on the week's seed, which the week's first line records")
    seed = int(json.loads(sp_.read_text(encoding="utf-8"))["seed"])

    data = pre_close_data(base, monday, load_all_data(base, current_week=None, paths=paths))
    data.injury_overrides = at_tip
    # 44b s.2: after the close, so the week is locked. H52: the close itself, not
    # this run's clock, so a 6 PM price and a 12:05 AM price anchor the plan alike
    data.plan_now = close
    data.il_slots = json.loads(json.dumps(il["blob"]))
    data.stakes_file = stakes["path"]
    p = rl.prepare(base, week, monday, seed=seed, statuses=tags, dry_run=True, data=data,
                   fresh_tags=True)
    from . import override_history as oh, week_state as ws
    from .simulator_betting import get_dates_in_week
    late = oh.changed_after(ws.governing_overrides(p.data, week, get_dates_in_week(p.entry), p.teams),
                            first)
    if late:
        raise ClosingRefused(
            "injury entr" + ("ies" if len(late) > 1 else "y") + " governing week "
            f"{week} changed after Monday's first tip ({first.isoformat(timespec='minutes')}) with no "
            "history record to undo: " + ", ".join(f"{e.get('player_name')} (updated_at "
                                                    f"{e.get('updated_at')})" for e in late)
            + ". The closing line uses no information from after the close (design s.4.1): "
              "ask Nick.")
    key = rl.cache_key(p, sims)
    stamp = close.isoformat(timespec="seconds")
    res, payload = rl.compute(p, sims, extra={
        "generated_at": stamp, "kind": "closing",
        "closing": {"window_close": stamp, "first_tip": first.isoformat(timespec="seconds"),
                    "as_of": monday.isoformat(), "seed": seed,
                    "tags": {"run_id": row["run_id"], "mode": row["mode"], "taken_at": row["taken_at"],
                             "left_roster_before_close": left_tags,
                             "joined_roster_before_close": joined_tags},
                    "overrides_last_updated": info["overrides_last_updated"],
                    "playerlist": {"file": pl["rel"],
                                   "fetched_at": pl["fetched_at"].isoformat(timespec="seconds")},
                    "il_slots": {"file": il["rel"],
                                 "fetched_at": il["fetched_at"].isoformat(timespec="seconds")},
                    "stakes": {"file": stakes["rel"],
                               "as_of": stakes["as_of"].isoformat(timespec="seconds")},
                    "rule": "rosters and IL as at the close; tags, projections and results as at "
                            "Monday's first tip; the week's seed (Nick, 11-03)"},
        "cache": key})
    records = rl.calibration_records(p, res, sims, key, source=cal.CLOSING, as_of=stamp)

    pass_data = pre_close_data(base, monday, load_all_data(base, current_week=None, paths=paths))
    pass_data.injury_overrides = at_tip
    pass_data.plan_now = close
    pass_data.il_slots = json.loads(json.dumps(il["blob"]))
    pass_data.stakes_file = stakes["path"]
    sp = tor.run_pass(pass_data, seed=seed, sims=title_sims, statuses=tags)
    ro = tor.readouts(sp)
    hist = toh.make_row(base_path=base, run_id=run_id_for(week), produced_by="closing_line",
                        seed=seed, num_simulations=title_sims, title_odds=ro["title_odds"],
                        week=week, playoff_odds=ro["playoff_odds"], cup_odds=ro["cup_odds"],
                        as_of=close, kind="closing", expected_record=ro["expected_record"])

    out = Path(out_base) if out_base is not None else base
    body = json.dumps(payload, indent=1, sort_keys=True) + "\n"
    path = closing_path(out, week)
    existing_row = next((r for r in toh.read(out) if r["run_id"] == hist["run_id"]), None)
    if path.is_file() or existing_row is not None:
        same_line = path.is_file() and path.read_text(encoding="utf-8") == body
        same_row = existing_row is not None and existing_row == json.loads(json.dumps(hist))
        if not (same_line and same_row):
            raise ClosingChanged(
                f"week {week}'s closing line is already on file and this run "
                + ("would price a different line" if not same_line else "would write a different "
                   "title-odds row")
                + " (an engine change, or an input changed after the close?). Nothing was written.")
        return {"outcome": "unchanged", "line": payload, "row": existing_row, "path": path,
                "calibration_added": 0}
    if not write:
        return {"outcome": "dry", "line": payload, "row": hist, "path": path, "calibration_added": 0}
    logged = cal.append(records, out)
    toh.append(out, hist)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(body)
    return {"outcome": "priced", "line": payload, "row": hist, "path": path,
            "calibration_added": logged["added"]}
