"""
nightly.py -- everything the nightly run does, in order (step 1c-i).

    python scripts\\nightly.py                        the nightly run (12:01 AM, league clock)
    python scripts\\nightly.py --pretip               Monday's pre-tip run
    python scripts\\nightly.py --closing --week N     week N's closing line

claude/HANDOFF_STEP1C1_NIGHTLY_RUN_2026-11-03.md is the spec; SELF_RUNNING_DESIGN
s.2.4 and s.4 the design. The nightly run:

   1 engine        the engine is clean and at a known commit (a dirty one
                   refuses unless --allow-dirty-engine, for a builder's own
                   testing only: the runner never passes it)
   2 logs          update_fantasy_logs for every finished league day LINEUPS
                   lacks, across week boundaries (refresh_service.missing_days)
   3 sync          sync_transactions.nightly_sync: the transaction log, the
                   current week's partial adds file, ROSTERS.json (checked
                   against Yahoo's live rosters), IL_SLOTS.json
  3b team_pictures (nightly only; 4c3) each team's Yahoo picture, downscaled
                   and cached by content in output/team_pictures/
                   (modules/team_pictures). Soft: a failure is the run's
                   "team_pictures" block and TEAM PICTURES FAILED in the
                   summary; the hub keeps the last good picture or the monogram
   4 settings      yahoo_settings.check: a drift refuses
  4b schedule      (nightly only; task 33) refetch the NBA schedule at most once a
                   league day (modules/nba_schedule.refetch, through
                   fetch_nba_schedule.fetch_trimmed, basketball-reference):
                   written to the refetched
                   copy (league state) only if it never shrinks; a failed or
                   refused fetch keeps the stored schedule and is named in the
                   detail -- it never fails the night. Then (task 46) the stand-ins
                   for games the NBA has not scheduled are counted into the run
                   record's "schedule" block; from the window day of the fantasy
                   week holding the unscheduled window (Mon 11-30) on, stand-ins
                   still there are a flag: schedule_flags=true under the workflow
                   (the schedule issue, scripts/schedule_issue.py). Stand-ins
                   still needed on or after the window's first day raise (the
                   loader's rule): that does fail the night.
                   The AFTERNOON run has the step too (EN1, 12-17), a no-op
                   unless a team still owes games: while stand-ins exist it
                   refetches once more, before its line (12-06: the quarterfinal
                   teams' last games went up hours after the 12:05 AM refetch
                   and the day was priced on stand-ins). Never on a window
                   Monday (the pre-tip runs price that day's line)
   5 tags          fetch_playerlist --execute --no-bbref-ages and
                   check_playerlist (the live
                   file only; no daily PLAYERLIST snapshot), then Yahoo's
                   injury tags, recorded in output/tag_records.jsonl. Tags
                   are facts: recorded before anything asks to price, so a
                   locked night still refreshes them, and the hub reads them
 5b ledger        the move ledger (step 2, modules/move_ledger): verify every
                   pending entry against tonight's transaction log and IL slots
                   (applied / missing / conflict / carried, rule 16: a claim
                   blocked at its window moves to the next; S6) and flag every Yahoo move
                   outside a Monday window that matches no entry, into
                   data/move_ledger_states.jsonl; on a window day the first run
                   publishes that Monday's checklist (output/move_checklist_
                   weekN.json, IL eligibility on tonight's tags); in shadow mode,
                   the ledger's add counts beside the rulings'. Anything to look
                   at goes in the run record's "ledger" block and, under the
                   workflow, ledger_flags=true (the ledger issue). A flag never
                   stops the run: the hub still builds.
  5d trade_watch   (nightly only; GM6) Yahoo's pending trades through the read-only API against
                   the ledger's trade entries (modules/trade_watch): a pending trade with no
                   entry, an entry with no pending trade two days before its window, a review
                   that runs out before the next window. Its own issue (trade_watch=true under
                   the workflow, scripts/trade_watch_issue.py). Reads only. Soft: a failure is
                   the run's "trade_watch" block and TRADE WATCH FAILED, never a stop.
   6 line          refresh_service.run (cache key, price lock, records),
                   with step 5's tags
   7 title_odds    title_odds_run.price at the week's seed: the history row,
                   output/title_odds_latest.json, output/stakes.json. Skipped
                   (nothing priced) when the line step found prices locked.
                   4c6: the NIGHTLY run's pass also tallies started points,
                   and the MVP odds (modules/mvp_odds) go to output/mvp_odds.json;
                   softly (the run's "mvp" block, MVP ODDS FAILED). Pre-tip,
                   refresh, poll and afternoon runs never compute them
  7b advice       advice v2 (modules/advice_live): every manager's plan (H53) --
                   the Monday move before this week's window close, the chat
                   move after it -- with its backup, on the live rosters, the
                   ledger's pending moves, the tags and the stakes; written to
                   output/advice_latest.json and output/advice_history.jsonl.
                   Every run that prices runs it (nightly, pre-tip, refresh,
                   poll, afternoon), during the lock too: advice is not a price,
                   it plans future days. Not the facts-only refresh. A failure
                   is recorded (both outputs, the run's "advice" block, ADVICE
                   FAILED in the summary) and never stops the run
   8 actuals       player_actuals.update (the pre-tip run too, before its hub
                   step: a player added in the Monday window is backfilled here,
                   or the hub refuses with ActualsStale -- 11-09's 3:15 and 3:30
                   runs did). The closing run builds no hub and reads no actuals.
                   Then (40b) player_actuals.update_extras: every non-rostered
                   player the previous hub named, for the cards; its failure is
                   recorded (the run's "actuals" block, FREE-AGENT ACTUALS
                   FAILED in the summary) and never stops the run. Both
                   passes keep each day's categories from the same rows (4a2);
                   a category problem never costs the points: recorded
                   (CATEGORY STATS FAILED). Then, the nightly run only (4a2),
                   player_actuals.backfill_categories: days cached before
                   4a2, oldest first, at most actuals.category_backfill_
                   calls_max calls; its failure is recorded the same way
                   (the "actuals" block's "categories") and never stops the run.
                   5d1: one player's line that doesn't add up holds back only
                   him (CATEGORIES PENDING, retried for actuals.recheck_days,
                   then left empty once: CATEGORIES LEFT EMPTY); then
                   player_actuals.recheck_recent re-checks the last
                   recheck_days days for a game cached as 0 points and writes
                   a line Yahoo filled in late (LATE STAT LINE FILLED).
                   4a3: both passes keep each day's minutes from the same
                   game-scoped rows; a minutes problem never costs the points
                   or the categories: recorded (MINUTES FAILED). Then, the
                   nightly run only, player_actuals.backfill_minutes: days
                   cached before 4a3, oldest first, at most actuals.minutes_
                   backfill_calls_max calls; its failure is recorded the same
                   way (the "actuals" block's "minutes") and never stops the run.
                   LN1: then, every mode, nba_top_night.refresh: last night's
                   top 25 games across the whole NBA (2 Yahoo calls), when
                   output/nba_top_night.json isn't last night's; for Home's
                   Last night only, so a failure is recorded (the "actuals"
                   block's "nba_top", NBA TOP GAMES FAILED) and never stops the run
   8c trade_ideas  (nightly only; Nick 12-11) V3's trade ideas
                   (scripts/trade_ideas.py run, a child process) right before
                   the hub (after actuals: the ratings read them), so the
                   night's ideas are on the hub it builds.
                   Soft: a failure or a timeout is recorded on this step's
                   line and never stops the run (the script writes the
                   file's "error"; the hub then shows the still-current
                   ideas or its one line). Was its own workflow step after
                   the hub, which left the ideas off the hub until the next
                   build.
   9 hub           hub_state.build, then build_hub (encrypted when
                   HUB_PASSPHRASE is set, --preview-only otherwise).
                   5a: config hub.version picks the hub that publishes
                   ("v1" the current page, "v2" the new one, same place).
                   Under "v2" the new keys' and the ratings' soft failures
                   refuse the step (the run fails; nothing is pushed).
                   4c1: hub_state.build computes the ratings (OVR, POT, the
                   grades) on the run's own inputs, softly: an error is the
                   run's "ratings" block and RATINGS FAILED in the summary,
                   and the current hub goes out unchanged. A PUBLISHED run
                   appends their line to output/ratings_history.jsonl,
                   one line per as_of (a later run the same day skips).
                   4c5: it computes the awards too (modules/awards), as
                   softly (the "awards" block, AWARDS FAILED). A PUBLISHED
                   run appends output/awards_history.jsonl's lines for every
                   finished regular-season week not on file: one line per
                   award per week, never per run; the first such run, with
                   no file, backfills weeks 1..now.
                   Publishing is step 1c-ii. The player cards fail softly
                   (11-12, like advice): a card failure publishes the hub
                   with plain names and no card files, and is recorded (the
                   run's "cards" block, CARDS FAILED in the summary); the
                   page, the encryption and the plaintext scan still refuse
   8b projlog      PC2 (before actuals: actuals stays right before the hub,
                   or before 8c trade_ideas in the nightly):
                   modules/projection_log.step -- each tracked player's
                   projection for today's game (before the first tip; the
                   first run's kept), and once the weekly captures' for the
                   weeks before the log began. Soft: a failure is the run's
                   "projlog" block and PROJECTION LOG FAILED, never a stop.
                   Beside it, once a day (YD1): Yahoo's own projection for each
                   game, saved for a later test (modules/yahoo_daily); nothing
                   reads it. Soft too: YAHOO DAILY PROJECTIONS FAILED.
  10 the record    output/nightly_runs.jsonl: one row per run

SOFT FAILURES (12-23, bug hunt A10): a part that fails softly says so in capitals
("AWARD NOT COMPUTED (roy): ...", "CARDS FAILED: ..."), in the step's line, in the
summary or through the hub build's echo, and the run stays green. soft_failures()
reads those words, one place for every one of them, onto the run's row ("soft":
[{"key", "text"}]); the workflow keeps one issue of them (label soft-failure,
scripts/soft_issue.py). A NEW SOFT FAILURE NEEDS ONLY SUCH A LINE.

FAILURE POLICY (refresh_service's): any step that refuses stops the run; the
outputs of the steps after it are left exactly as the last good run wrote
them; the run is recorded and exits 1. A price lock is not a failure: the run
exits 0 and prices nothing.

--scheduled (the cron fires every 30 minutes through the early morning): exit
0 and do nothing unless the guard admits the firing: the league clock is in
[00:00, 06:00) and tonight's run hasn't happened (output/nightly_last.json,
written by record_night after every nightly-mode run; a refused night is
retried by every later firing of the night, up to run_guard.NIGHTLY_MAX_ATTEMPTS
-- SG1, 12-21: it was retried once, and the last two firings' green no-ops hid
a refused night). GitHub delays and drops scheduled firings (11-05: the first
scheduled night never fired), so one late or lost firing only delays the night.
With --pretip, --scheduled admits only [first tip - 45 min, first tip) on a
window day instead. Both decisions are scripts/run_guard.py's (standard
library only; the workflow's guard job runs the same functions).

STEP 3a (HANDOFF_STEP3A s.1), the refresh run:

    python scripts\\nightly.py --refresh --cause "injury update: Zion Williamson out, back 11-21"

  The nightly run's path without the log pull (design s.5): engine, banked,
  sync, settings, tags, ledger, line and title_odds (only when prices are not
  locked), actuals, hub. No guard on the clock: it runs whenever an entry
  lands; the workflow's concurrency group queues it behind a nightly or
  pre-tip run. --cause is required: one short line naming the trigger, built by
  the caller from its own inputs; it is recorded in the run's row (every mode's
  row carries one: "nightly", "Monday pre-tip"), and a priced line's win-% row
  carries it (decision 1).
  - banked: the price lock runs "from the first tip until the next 12:01 run's
    banking" (design s.4.1). price_lock.status covers the first tip to
    midnight; between midnight and the nightly run's log pull, last night's
    games are unbanked and nothing can be priced or built for the new day. So
    a refresh that finds a finished league day missing from the logs is
    DEFERRED: outcome "deferred", exit 0, nothing priced or built -- the
    entry is already committed, and the nightly run prices it.
  - line, title_odds: during the lock (price_lock.status) nothing is priced:
    the run's outcome is "locked" and the hub's lock note counts it as a
    change waiting (hub_state.lock_note).
  - hub: a refresh (and a pre-tip run) shows last night's matchup paragraph
    byte for byte (output/night_paragraph.json, written only by the nightly
    run's hub step; decisions 2-3).
  The nightly run gains step 5c, returns (decision 13b): an injury entry whose
  return date has passed is removed when Yahoo shows him with no O/OFS tag
  (recorded in output/override_history.jsonl and in the run's "returns"
  block), and gets one issue (scripts/returns_issue.py, label return-passed)
  when he is still tagged O/OFS or his tag is unknown.

WR1 (HANDOFF_WR1_THE_HUB_STAYS_CURRENT_2026-12-21), the hub stays current:
  - every run that builds the hub keeps on its row what it read ("live":
    rosters, IL slots, tags, the listed free agents, the NBA report's word on
    them); the guard job's check (scripts/monday_poll.py) compares Yahoo with
    the latest one, and a change starts `--poll`, on any day;
  - a poll's cause is what this run itself found changed (step moves), so a
    second run for the same change stops there (NothingNew);
  - while Monday's window is open a refresh prices Advice's goals again;
  - every run but the nightly prices Value to you again for a changed roster.

TASK 49 (HANDOFF_TRADE_BLOCK_2026-11-11), the trade block:
  - the nightly run's step 3a, trade_block, right after the sync: a listed
    player no longer on that manager's roster (traded, dropped) is taken off,
    and from the day after the trade deadline the whole block is cleared,
    once (modules/trade_block.upkeep; history rows by "nightly"; the run
    record's "trade_block" block). Nothing is re-priced.
  - the FACTS-ONLY refresh, after a trade-block entry (it changes no price):

        python scripts\\nightly.py --refresh --facts-only --cause "trade block: Garrett selling"

    the refresh's steps without line and title_odds (STEPS["refresh_facts"]),
    so no win-% point and no title-odds row; the run's row says
    "facts_only": true. Its step line_engine defers the run (exit 0, nothing
    built) when this week's line on disk was priced by another engine (just
    after set-engine): the hub refuses a line priced by another engine, and a
    facts-only run must not price one. The next run that prices rebuilds it.

STEP 1c-ii (HANDOFF_STEP1C2):
  - a scheduled nightly run first prices the latest closed week's closing line
    when it is due (closing_line.due): a week with no pre-tip tag record is
    recorded once as "no closing line" (closing_line.record_none) and the
    night goes on; H52 (Nick, 11-17): any other refusal is recorded loudly
    (the closing run's row, the failure issue through closing_refused=true,
    the hub's banner, a "closing" block in the nightly's row) and the night
    goes on too; due() retries it first thing every night. Only
    ClosingChanged (a second run would write different bytes) still stops the
    run (exit 1);
  - H52: `--closing --scheduled` is the cloud's closing run right after
    Monday's window closes (run_guard's "closing" firings): the week due()
    names, then actuals and the hub (STEPS["closing_hub"]);
  - the engine step compares HEAD with $ENGINE_COMMIT when it is set (the
    runner sets it from the private repo's ENGINE_COMMIT; design invariant 3);
  - --ignore-clock (only with --scheduled, nightly mode): the workflow's
    force input, workflow_dispatch only. It skips the night's guard, nothing else;
  - --no-closing-line --week N --reason TEXT: Nick records by hand that week N
    has no closing line, when its refusal is permanent.

G3d (claude/HANDOFF_G3D_QUEUE_AT_1201_2026-12-08.md; Nick, 12-08: "At 12:01 AM, ~10 min
earlier"), THE WINDOW'S 12:01 AM RUN:

    python scripts\\nightly.py --window

  The nightly fires at 12:01 AM (cron-job.org's Nightly job, every night, since G3d).
  On a window Monday the run job runs this BEFORE the nightly itself: the window's
  checklist first, so the Yahoo bot (scripts/bot_apply.py) makes the window's lines --
  Nick's queued moves first in each phase -- a few minutes after the window opens,
  instead of after the whole night (about 12:15).
  - It decides for itself (window_night_decision): today is a window day; the window
    has opened (a run up to WINDOW_WAIT_S early waits for 12:01); it hasn't closed; and
    its checklist isn't published yet. Any other time it exits 0 at once and writes no
    run row.
  - Its steps (STEPS["window"]): engine, logs, sync, settings, tags (no PLAYERLIST
    fetch: that stays the nightly's), the NBA report (the latest stored read, as a
    refresh reads it; it writes the tag record, the window's 12:01 record that
    tag_records.window_record and the ledger read), then the ledger step, which
    publishes the checklist exactly as the nightly's would (queue_at_window included).
  - It writes no night's marker: the nightly after it is the night. Under the workflow
    it writes checklist=true when it published one, and ledger_flags=true on a flag.
  - If it fails, nothing is lost: the nightly's own ledger step publishes the checklist
    and the bot runs after the night's commit (G3b's steps: the fallback).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path

RUNS_FILE = Path("output") / "nightly_runs.jsonl"
MODES = ("nightly", "pretip", "closing", "refresh", "poll", "afternoon", "window")
NIGHT_CAUSE = {"nightly": "nightly", "pretip": "Monday pre-tip", "window": "the window's 12:01 AM run"}
# G3d: how early a --window run may start and still wait for the window to open (12:01 AM)
WINDOW_WAIT_S = 180
# step 3b: the runs that are a refresh (no log pull, no clock guard of their
# own here, the lock judged before pricing, last night's paragraph reused)
REFRESH_MODES = ("refresh", "poll", "afternoon")
# step 3b: the runs that READ the NBA's injury report (the runs before tip that
# price); every other pricing run reuses the latest stored read
# WR1: a poll reads it too -- a changed report is one of the things that start one
REPORT_READERS = ("nightly", "pretip", "afternoon", "poll")
STEP_TIMEOUT_S = 900

# Advice v2 (V2 s.5): every mode that prices runs "advice", right after
# title_odds (the stakes it reads) and before actuals and the hub (which shows
# it when advice.hub is on); not refresh_facts, not closing.
STEPS = {
    "nightly": ("engine", "logs", "sync", "trade_block", "team_pictures", "settings", "schedule", "tags",
                "nba_report", "returns", "ledger", "trade_watch", "line", "title_odds", "advice", "projlog", "actuals",
                "trade_ideas", "hub", "nudges"),
    # Step 3a: the nightly path without the log pull; actuals stays right
    # before the hub, as in every mode that builds one (F1)
    "refresh": ("engine", "banked", "sync", "settings", "tags", "nba_report", "ledger", "line",
                "title_odds", "advice", "projlog", "actuals", "hub"),
    # task 49: a refresh after a trade-block entry, which changes no price: the
    # refresh without line and title_odds (no win-% point, no title-odds row);
    # mode "refresh" with facts_only (--refresh --facts-only)
    "refresh_facts": ("engine", "banked", "sync", "line_engine", "settings", "tags", "nba_report",
                      "ledger", "actuals", "hub"),
    "pretip": ("engine", "window", "logs", "sync", "settings", "tags", "nba_report", "ledger", "line",
               "title_odds", "advice", "projlog", "actuals", "hub"),
    # Step 3b, WR1: a check that found a change (the guard job's scripts/monday_poll.py): the
    # refresh. "moves" names its cause from what this run itself read (transactions, rosters, IL
    # slots, tags, the NBA report), so it comes after all of them
    "poll": ("engine", "banked", "sync", "settings", "tags", "nba_report", "moves", "ledger", "line",
             "title_odds", "advice", "projlog", "actuals", "hub"),
    # Step 3b: the afternoon tag check, about an hour before the day's first tip
    # IW1: il_watch right after the sync (it reads the live IL slots the sync just wrote): a mid-week IL change
    # made today is flagged before the first tip, not the next morning
    "afternoon": ("engine", "banked", "sync", "il_watch", "settings", "schedule", "tags", "nba_report", "changes",
                  "ledger", "line", "title_odds", "advice", "projlog", "actuals", "hub"),
    "closing": ("engine", "window", "sync", "closing"),
    # G3d: the window's 12:01 AM run (`nightly.py --window`), before the nightly on a window
    # Monday: what the checklist reads, then the ledger step that publishes it. No pricing,
    # no hub; the tag record comes from the nba_report step (the stored read, as a refresh)
    "window": ("engine", "logs", "sync", "settings", "tags", "nba_report", "ledger"),
    # H52: the cloud's closing run, right after Monday's window closes
    # (`nightly.py --closing --scheduled`, run_guard's "closing" firings): the
    # closing line, then the hub, so the win-% charts show the closing line
    # that evening instead of after the 12:05 AM nightly
    "closing_hub": ("engine", "window", "sync", "closing", "actuals", "hub"),
}


SOFT_RE = re.compile(r"^(?:PLAYER )?((?:[A-Z][A-Z0-9'&>,\- ]*? )?(?:FAILED|NOT COMPUTED|NOT WRITTEN|NOT RECORDED))\b"
                     r"((?: \(\w+\))?(?: for \w+)?)")
SOFT_WORDS_RE = re.compile(r"^(.{3,80}?) (couldn't (?:update|be priced)\b)")
SOFT_STEP_NAME = {"projlog": "PROJECTION LOG"}
SOFT_OWN_ISSUE = ("MID-WEEK IL CHECK FAILED",)            # said in an issue of its own already
SOFT_TEXT_MAX = 300


def soft_failures(steps: list, lines: list, skipped: list = ()) -> list:
    """[{"key", "text"}] of what failed softly in a run (the module's notes): `lines` (the hub build's echo
    and the summary's lines) first, then each finished step's detail, one entry a key. skipped: the sync's
    records that aren't moves (transaction_log.split); only one nobody has seen before ("flag") counts."""
    out: dict = {}

    def take(text, step=None):
        text = " ".join(str(text).split())
        m, w = SOFT_RE.match(text), SOFT_WORDS_RE.match(text)
        if m:
            key = m.group(1)
            if key.split(" ")[0] in ("FAILED", "NOT"):               # a step's bare "FAILED (recorded...)"
                if step is None:
                    return
                key = f"{SOFT_STEP_NAME.get(step, step.replace('_', ' ').upper())} {key}"
            key += m.group(2)
        elif w:
            key = f"{w.group(1)} {w.group(2)}"
        else:
            return
        if key not in SOFT_OWN_ISSUE:
            out.setdefault(key, text[:SOFT_TEXT_MAX])
    for x in lines:
        take(x)
    for s in steps:
        if s.get("outcome") == "ok":
            for seg in re.split(r"; | -- ", s.get("detail") or ""):
                take(seg, s["step"])
    for s in skipped or ():
        if s.get("flag"):
            out.setdefault(f"YAHOO RECORD NOT LOGGED ({s.get('key')})", s["text"][:SOFT_TEXT_MAX])
    return [{"key": k, "text": v} for k, v in out.items()]


class StepRefused(RuntimeError):
    """A step refused; the run stops here."""


class NothingNew(RuntimeError):
    """A poll that finds nothing changed since the hub was built (another run
    covered it first): nothing to refresh. Not a failure: the run stops, exit 0."""


class RunDeferred(RuntimeError):
    """A refresh before the nightly run has banked last night's games: nothing
    to price or build yet. Not a failure: the run stops, exit 0."""


def run_guard():
    """scripts/run_guard.py, the one definition of both scheduled guards."""
    scripts = str(Path(__file__).resolve().parent.parent / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import run_guard as rg
    return rg


def poll_module():
    """scripts/monday_poll.py (WR1): the one definition of what a run read (its snapshot) and of
    what changed between two of them."""
    scripts = str(Path(__file__).resolve().parent.parent / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import monday_poll as mp
    return mp


def scheduled_guard_decision(now_utc: datetime, base_path=".") -> tuple:
    """The nightly guard (scripts/run_guard.py): (admitted, why), reading the
    night's marker from this tree (the overlaid state, in the workflow), with
    the same window as the workflow's guard (run_guard.night_cutoff: to the
    day's first tip less an hour, at most noon, at least 6:00; 11-07)."""
    from .league_clock import league_tz
    rg = run_guard()
    tz = league_tz()
    cut, why = rg.night_cutoff(rg.ROOT, rg._aware(now_utc).astimezone(tz).date(), tz, base_path)
    return rg.nightly_decision(now_utc, tz, rg.read_marker(base_path), cut, why)


def scheduled_guard_admits(now_utc: datetime, base_path=".") -> bool:
    return scheduled_guard_decision(now_utc, base_path)[0]


def record_night(base_path, run_row: dict, ok: bool, now=None) -> dict:
    """After every nightly-mode run: output/nightly_last.json, the marker the
    guard reads (one run a night; a refused night is retried by the night's later
    firings, up to run_guard.NIGHTLY_MAX_ATTEMPTS). A run on the same league day
    adds an attempt; ok sticks once any attempt succeeded. THE NIGHT is the league
    day the run STARTED on (its row's started_at): a run forced at 11:50 PM that
    ends after midnight is not the next night's run (12-23, bug hunt A13). SG1: "error" is this
    run's error's first line when it failed (None when it ran OK), so the guard's
    no-op can say what refused. "ok_at" and "published" (kept from the last marker):
    run_guard's rule that a night is done once its hub is published."""
    from .data_loader import atomic_write_json
    from .league_clock import league_now
    rg = run_guard()
    if now is None and run_row.get("started_at"):
        from .league_clock import league_tz
        now = datetime.fromisoformat(str(run_row["started_at"])).astimezone(league_tz())
    now = now or league_now()
    day = now.date()
    path = Path(base_path) / rg.MARKER_REL
    prev = rg.read_marker(base_path)
    same = prev is not None and prev["league_day"] == day
    m = {"league_day": day.isoformat(),
         "attempts": (prev["attempts"] + 1) if same else 1,
         "ok": bool(ok or (same and prev["ok"])),
         "run_id": run_row.get("run_id"),
         "finished_at": run_row.get("finished_at"),
         "error": None if ok else (str(run_row.get("error") or "").splitlines() or ["(no error recorded)"])[0][:200],
         "ok_at": run_row.get("finished_at") if ok else (prev.get("ok_at") if same else None),
         "published": (prev or {}).get("published")}
    atomic_write_json(path, m)
    return m


def night_summary(marker: dict, ok: bool) -> str:
    """SG1: the nightly run's line about the night, printed after its outcome line and put on the job's
    summary page: which attempt this was and, on a refusal, whether the night's later firings retry it or
    its attempts are used up (run_guard.NIGHTLY_MAX_ATTEMPTS, the one limit). marker: record_night's."""
    rg = run_guard()
    n, cap = int(marker["attempts"]), int(rg.NIGHTLY_MAX_ATTEMPTS)
    if ok:
        return f"NIGHT OK: tonight's nightly ran OK (attempt {n})"
    if marker["ok"]:
        return f"NIGHT OK EARLIER: this run refused (attempt {n}), but tonight's nightly already ran OK"
    if n >= cap:
        return (f"NIGHT REFUSED: attempt {n} of {cap}, attempts used up: no firing retries tonight; "
                "force a Nightly once it's fixed")
    return f"NIGHT REFUSED: attempt {n} of {cap}; any later firing tonight retries it"


def _step_summary(line: str) -> None:
    """Under the workflow: one line on the job's summary page ($GITHUB_STEP_SUMMARY)."""
    out = os.environ.get("GITHUB_STEP_SUMMARY")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"### {line}\n")


def pretip_guard_admits(now_utc: datetime, base_path=".") -> tuple:
    """(admitted, why): only in [first tip - 45 min, first tip) on a window day."""
    return run_guard().admits_pretip(now_utc, Path(base_path))


def engine_head(base: Path) -> str:
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(base), capture_output=True, text=True,
                       timeout=20)
    return r.stdout.strip() if r.returncode == 0 else ""


# =============================================================================
# the steps
# =============================================================================

def child_env() -> dict:
    """The environment every child script runs in: UTF-8 stdout and stderr.

    A child's stdout here is a pipe, not a console, and on Windows Python
    then writes in the locale's code page (cp1252), which cannot encode a
    name like "Jokic" with its accent: fetch_playerlist died printing one on
    Nick's machine on 11-03 (the builder's Linux VM is UTF-8, so it never
    showed). Forcing UTF-8 here, and decoding it as UTF-8 below, makes the
    run independent of the machine's code page."""
    import os
    return dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")


def _subprocess(base: Path, args: list, what: str) -> str:
    cmd = [sys.executable, *args]
    try:
        r = subprocess.run(cmd, cwd=str(base), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=child_env(), timeout=STEP_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise StepRefused(f"{what} ran past {STEP_TIMEOUT_S}s")
    if r.returncode != 0:
        tail = (r.stdout + "\n" + r.stderr).strip().splitlines()[-6:]
        raise StepRefused(f"{what} exited {r.returncode}: " + " | ".join(tail))
    return r.stdout


class Run:
    """One run. Each step is a method; ctx carries what later steps need."""

    def __init__(self, base_path=".", mode: str = "nightly", *, week: int = None, now: datetime = None,
                 allow_dirty_engine: bool = False, sims: int = None, title_sims: int = None,
                 echo=print, cause: str = None, facts_only: bool = False, with_hub: bool = False):
        from .league_clock import league_now
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        if with_hub and mode != "closing":
            raise ValueError("with_hub is the closing run's switch (--closing --scheduled)")
        self.with_hub = bool(with_hub)
        if facts_only and mode != "refresh":
            raise ValueError("facts_only is a refresh's switch (--refresh --facts-only)")
        self.facts_only = bool(facts_only)
        if mode == "refresh" and not str(cause or "").strip():
            raise ValueError("a refresh run needs its cause (--cause): what triggered it, in one line")
        if mode in ("poll", "afternoon") and cause is not None:
            raise ValueError(f"a {mode} run names its own cause from its inputs; none is passed in")
        # poll and afternoon: set by their moves / changes step, from their own inputs
        self.cause = (str(cause).strip() if mode == "refresh" else NIGHT_CAUSE.get(mode))
        self.base = Path(base_path)
        self.mode = mode
        self.now = now or league_now()
        self.today = self.now.date()
        self.week = week
        self.allow_dirty = allow_dirty_engine
        self.sims = sims
        self.title_sims = title_sims
        self.echo = echo
        self.run_id = f"{self.now.isoformat(timespec='microseconds')}-{mode}"
        self.ctx = {}
        self.exception = None
        # WR1: the check's changes (the guard job's found output), kept on the run's row
        self.found = json.loads(os.environ.get("LIVE_FOUND") or "[]") if mode == "poll" else []

    # -- 1
    def step_engine(self):
        from .calibration_log import engine_version
        eng = engine_version(self.base)
        self.ctx["engine"] = eng
        if not eng.get("commit"):
            raise StepRefused("the engine's commit is unknown (not a git checkout?)")
        if eng.get("dirty") is None:
            raise StepRefused("whether the engine is dirty is unknown (git status failed)")
        if eng["dirty"] and not self.allow_dirty:
            raise StepRefused(f"the engine at {eng['commit']} is dirty (uncommitted changes under "
                              "modules/, scripts/ or league_config.json): a line priced now names "
                              "no code. Commit first.")
        pin = os.environ.get("ENGINE_COMMIT")
        if pin is not None:
            pin = pin.strip()
            if len(pin) != 40 or any(c not in "0123456789abcdef" for c in pin):
                raise StepRefused(f"ENGINE_COMMIT is set but is not a full commit SHA: {pin!r}")
            head = engine_head(self.base)
            if head != pin:
                raise StepRefused(f"the engine checkout is at {head or 'an unknown commit'}, not "
                                  f"ENGINE_COMMIT {pin}: a run never prices on code other than "
                                  "the pinned engine (design invariant 3)")
            self.ctx["engine_pinned"] = pin
        return f"{eng['commit']}{' (dirty, --allow-dirty-engine)' if eng['dirty'] else ''}"

    # -- the window (pretip, closing)
    def step_window(self):
        from . import price_lock
        from .data_loader import load_all_data
        from .week_state import week_entry, week_for_date
        data = load_all_data(self.base, current_week=None)
        if self.mode == "pretip":
            week = week_for_date(data, self.today)
            monday = date.fromisoformat(str(week_entry(data, week)["start_date"])[:10])
            if self.today != monday:
                raise StepRefused(f"--pretip runs on the week's window day ({monday}), not {self.today}")
            first = price_lock.first_tip(monday, data.nba_schedule)
            if first is None or self.now >= first:
                raise StepRefused(f"--pretip runs before Monday's first tip "
                                  f"({first.isoformat(timespec='minutes') if first else 'no games'})")
            self.week = week
            return f"week {week}, before the first tip {first.isoformat(timespec='minutes')}"
        if self.week is None:
            raise StepRefused("--closing needs --week N")
        monday = date.fromisoformat(str(week_entry(data, self.week)["start_date"])[:10])
        close = price_lock.window_close(monday, data.nba_schedule)
        if self.now < close:
            raise StepRefused(f"week {self.week}'s window closes {close.isoformat(timespec='minutes')}; "
                              "the closing line is priced after the close")
        self.ctx["window_close"] = close
        return f"week {self.week}'s window closed {close.isoformat(timespec='minutes')}"

    # -- refresh: is last night banked?
    def step_banked(self):
        import refresh_service as rs
        from .data_loader import load_all_data
        data = load_all_data(self.base, current_week=None)
        todo = rs.missing_days(data, self.today)
        if todo:
            raise RunDeferred(f"{', '.join(d.isoformat() for d in todo)} not banked yet: the 12:01 AM "
                              "run pulls the logs and prices this change; nothing priced or built now")
        return "every finished league day is banked"

    def steps(self) -> tuple:
        """This run's steps: STEPS[mode], or the facts-only refresh's."""
        if self.with_hub:
            return STEPS["closing_hub"]
        return STEPS["refresh_facts" if self.facts_only else self.mode]

    # -- 3a (nightly; task 49): the trade block's upkeep
    def step_trade_block(self):
        from . import trade_block as tb
        out = tb.upkeep(self.base, tb.rosters_now(self.base), self.today, self.now)
        self.ctx["trade_block"] = {"cleared": out["cleared"], "removed": out["removed"]}
        return tb.upkeep_text(out)

    # -- 4c3: each team's Yahoo picture, once a night (modules/team_pictures.py)
    def step_team_pictures(self):
        """The league's teams from Yahoo (the sync's own client), each team's
        logo downloaded, downscaled and cached by content in
        output/team_pictures/. SOFT, like the cards: any failure is recorded
        (the run row's "team_pictures" block, TEAM PICTURES FAILED in the
        summary) and the run goes on; the hub shows the last good picture, or
        the monogram."""
        from . import team_pictures as tp
        from .data_loader import MANAGERS
        t0 = time.perf_counter()
        try:
            blk = tp.fetch(self.base, list(MANAGERS), self._yahoo_teams(), now=self.now)
            blk["error"] = None
        except Exception as e:                       # noqa: BLE001 -- recorded loudly, never stops the run
            blk = {"error": f"{type(e).__name__}: {e}".splitlines()[0][:300], "teams": {}, "failures": {},
                   "seconds": round(time.perf_counter() - t0, 2)}
        self.ctx["team_pictures"] = blk
        if blk["error"] or blk["failures"]:
            why = blk["error"] or "; ".join(f"{m}: {w}" for m, w in sorted(blk["failures"].items()))
            self.ctx["team_pictures_lines"] = [f"TEAM PICTURES FAILED: {why} -- the hub shows the last good "
                                               "picture, or the monogram"]
        if blk["error"]:
            return f"team pictures FAILED (recorded; the run goes on): {blk['error']}"
        got = [m for m, v in blk["teams"].items() if v.get("sha")]
        changed = [m for m, v in blk["teams"].items() if v.get("changed")]
        dflt = [m for m, v in blk["teams"].items() if v.get("default")]      # 4c4: Yahoo's generic avatar
        return (f"team pictures: {len(got)} of {len(MANAGERS)} stored"
                + (f", changed: {', '.join(changed)}" if changed else ", none changed")
                + (f"; Yahoo's default avatar (monogram shown): {', '.join(sorted(dflt))}" if dflt else "")
                + (f"; FAILED: {', '.join(sorted(blk['failures']))}" if blk["failures"] else "")
                + ("" if blk.get("downscaled", True) else "; NOT downscaled (no Pillow)"))

    def _yahoo_league(self):
        """The read-only API's League, through the fail-fast OAuth client (yahoo_auth)."""
        from yahoo_oauth import OAuth2
        from .yahoo_auth import build_oauth
        from .fetch_injury_statuses import get_league
        return get_league(build_oauth(self.base / "oauth2.json", OAuth2=OAuth2))

    def _yahoo_teams(self) -> dict:
        """League.teams()."""
        return self._yahoo_league().teams()

    # -- facts-only refresh (task 49): the hub builds only on a line of this engine
    def step_line_engine(self):
        from . import live_lines_page as llp
        from .hub_state import load_line
        line = load_line(self.base, self.week)
        chk = llp.engine_check(line, self.base)
        if not chk["ok"] and not self.allow_dirty:
            if chk["payload"] and not str(chk["payload"]).endswith(("-dirty", "-unknown")):
                # 11-11: the hub shows the previous clean engine's line with a
                # note (hub_state.build previous_engine_ok), so the entry still
                # reaches the hub now
                return (f"week {self.week}'s line is the previous engine's ({chk['payload']}); the hub "
                        "shows it with a note until the next run that prices")
            raise RunDeferred(f"week {self.week}'s line on disk was priced by engine {chk['payload']}, the "
                              f"engine is {chk['current']}: a facts-only refresh prices nothing, so the "
                              "hub is rebuilt (with this change) by the next run that prices")
        return f"week {self.week}'s line is engine {chk['current']}'s"

    # -- 5c (nightly): passed return dates (decision 13b)
    def step_returns(self):
        """Every injury entry whose return date has passed (before today, the
        league clock): no O/OFS tag in Yahoo now -> removed (overrides.py's
        remove, recorded in the history and in this run's "returns" block);
        still tagged O/OFS, or not in Yahoo's lists at all (his tag unknown)
        -> an issue for Nick, one per player while it is open
        (scripts/returns_issue.py dedupes by title). IW1: the mid-week IL
        check's issues ride the same block ("il_issues", _il_watch)."""
        import overrides as ov
        from . import move_ledger as ml, open_flags
        from .absence import parse_return_date
        from .data_loader import PlayerIndex, load_all_data
        tags = self.ctx["tags"]
        blob = ov._read(self.base, ov.OVERRIDES)
        data = load_all_data(self.base, current_week=None)
        rostered = PlayerIndex({n: m for m, v in data.get_current_rosters().items() for n in v})
        listed = PlayerIndex({str(n): True for n in data.playerlist["player_name"].dropna()})
        fa = getattr(tags, "free_agents", None)
        removed, issues = [], []
        for e in list(blob.get("players") or []):
            name = str(e.get("player_name"))
            rd = parse_return_date(e.get("return_date"), name)
            if rd is None or rd >= self.today:
                continue
            if rostered.canonical(name) is not None:
                hit = tags.canonical(name)
                tag = tags[hit] if hit is not None else ""
            elif listed.canonical(name) is not None and fa is not None:
                hit = fa.canonical(name)
                tag = fa[hit] if hit is not None else ""
            else:
                tag = None                                   # not in Yahoo's lists: unknown
            tag = None if tag is None else str(tag or "").upper()
            md = f"{rd.month:02d}-{rd.day:02d}"
            # "Still out" is O/OFS (decision 13b), NOT the IL-eligible set: since 11-16 that
            # also has Q and D, and a Q player whose return date passed is back, not out.
            if tag is not None and not ml.tag_il_eligible(tag, ("O", "OFS")):
                ch = ov.remove_change(self.base, name, now=self.now, by="nightly (13b)")
                ov.apply(self.base, ch)
                removed.append({"player": ch["player"], "return_date": rd.isoformat(),
                                "tag": tag or "none"})
                continue
            if tag is None:
                title = f"{name}'s return date {md} has passed; his Yahoo tag is unknown"
            else:
                title = f"{name}'s return date {md} has passed; he is still tagged {tag}"
            # HF1: the entries from their one definition (modules/open_flags), as the hub shows them
            iss = {"player": name, "kind": "return-passed", "return_date": rd.isoformat(), "tag": tag,
                   "title": title}
            iss["body"] = (f"{title}.\n\n{open_flags.entries_md(iss)}\n\nThis issue closes by itself "
                           "the night after it is answered.")
            issues.append(iss)
        # IA1: plays entries the report step judged expired this run are dropped,
        # recorded in the history (action plays-remove) and in this block
        expired = []
        for x in ((self.ctx.get("nba_report") or {}).get("plays") or {}).get("expired") or []:
            ch = ov.remove_plays_change(self.base, x["player"], now=self.now, by="nightly (IA1 expiry)",
                                        why=x["why"])
            ov.apply(self.base, ch)
            expired.append({"player": ch["player"], "plays_from": x["plays_from"], "why": x["why"]})
        self.ctx["returns"] = {"removed": removed, "issues": issues}
        if expired:                     # IA1; absent when none, so older rows read the same
            self.ctx["returns"]["plays_expired"] = expired
        rest_issues = self._rest_issues()
        if rest_issues is not None:     # IA2; absent when none, so older rows read the same
            self.ctx["returns"].update(rest_issues)
        # IW1: a mid-week IL change, and the player brought up started anyway (modules/il_watch, the one
        # definition): its own issues in the same flow (label il-midweek); absent when none
        il = self._il_watch()
        if il["il_issues"] or il.get("il_watch_error"):
            self.ctx["returns"].update(il)
        # ID2: a flag he kept as is in his GM is marked: no GitHub issue (returns_issue), off the hub's line
        open_flags.mark_kept(self.ctx["returns"], open_flags.acks_of(self.base) or [])
        bits = [f"removed {r['player']} (back {r['return_date'][5:]}, tag {r['tag']})" for r in removed]
        bits += [f"issue: {i['title']}" + (" (kept as is in the GM)" if i.get("kept") else "") for i in issues]
        bits += [f"issue: {i['title']}" + (" (kept as is in the GM)" if i.get("kept") else "")
                 for i in (rest_issues or {}).get("rest_issues") or []]
        if (rest_issues or {}).get("rest_flags_error"):
            bits.append(f"REST FLAGS FAILED: {rest_issues['rest_flags_error']}")
        if il.get("il_watch_error"):
            bits.append(f"MID-WEEK IL CHECK FAILED: {il['il_watch_error']}")
        else:
            bits += [f"issue: {i['title']}" for i in il["il_issues"]]
        bits += [f"plays entry dropped: {x['player']} (from {x['plays_from'][5:]}; {x['why']})"
                 for x in expired]
        return "; ".join(bits) or "no passed return dates"

    def step_il_watch(self):
        """IW1 (the afternoon run): the mid-week IL check on the IL slots this run's sync fetched, so a change made
        today is flagged before the first tip. Its own block ("il_watch"), never "returns": the returns flow closes
        what a block no longer lists, and this run checks no return dates. The workflow only opens (never closes)
        from it; the nightly closes."""
        il = self._il_watch()
        self.ctx["il_watch"] = il
        if il.get("il_watch_error"):
            return f"MID-WEEK IL CHECK FAILED: {il['il_watch_error']}"
        return "; ".join(f"issue: {i['title']}" + (f" ({i['tonight_line']})" if i.get("tonight_line") else "")
                         for i in il["il_issues"]) or "no mid-week IL change"

    def _il_watch(self) -> dict:
        """IW1: modules/il_watch.run over the logs and the live IL slots this run synced (the steps before this one:
        logs, sync), for yesterday's and today's fantasy weeks. {"il_issues": [...]} (and "il_watch_error" with the
        one failure issue when the check raised: a flag never stops a run)."""
        from . import il_watch
        from .data_loader import load_schedule
        try:
            schedule = load_schedule(self.base / "config" / "SCHEDULE.json")
        except Exception as e:                          # noqa: BLE001 -- a flag never stops a run
            return {"il_issues": [il_watch.failed_issue(e)], "il_watch_error": f"{type(e).__name__}: {e}"}
        # IW2: today's starting slots, from this run's own sync (the live rosters it already fetched; never written):
        # the player brought up in a starting slot today is warned of before tip. None: no "tonight"
        slots = (self.ctx.get("sync") or {}).get("slots")
        return il_watch.run(self.base, schedule, self.today, live_slots=slots if slots and any(slots.values()) else None)

    def _rest_issues(self):
        """IA2: the rest entries' review issues (due, or Yahoo now tags him OFS:
        from the report step's judgement) and the data's flags (modules/
        rest_patterns: a back-to-back pattern with no entry), in the
        passed-return issue flow (scripts/returns_issue.py: deduped by title,
        closed the night a title is no longer listed). None when there are
        none. A failure to count the flags never stops the run: it is named
        (rest_flags_error) and the flags are left out."""
        from . import open_flags
        rest = (self.ctx.get("nba_report") or {}).get("rest") or {}
        out = []
        for x in rest.get("due") or []:
            p, rv = x["player"], date.fromisoformat(x["review_on"])
            title = f"Rest entry for {p} is due for review ({rv.month:02d}-{rv.day:02d}): keep, change or remove"
            iss = {"player": p, "kind": "rest-review", "title": title, "form": x["form"],
                   "review_on": x["review_on"]}
            # HF1: the entries from their one definition (modules/open_flags), as the hub shows them
            iss["body"] = (f"Your rest entry for {p} ({x['text']}) reached its review date, {rv:%a %m-%d}. "
                           "It keeps applying until you answer: keep it with a new review date, change "
                           f"its shape, or stop it.\n\n{open_flags.entries_md(iss)}\n\nThis issue closes "
                           "by itself the night after you answer.")
            out.append(iss)
        for x in rest.get("ofs") or []:
            p = x["player"]
            iss = {"player": p, "kind": "rest-ofs",
                   "title": f"Rest entry for {p}: Yahoo tags him out for the season"}
            iss["body"] = (f"Your rest entry for {p} ({x['text']}) is not applied while Yahoo tags him OFS "
                           "(out for season decides every game). If the season is over for him, remove "
                           f"it.\n\n{open_flags.entries_md(iss)}\n\nThis issue closes by itself once it's "
                           "removed or the tag clears.")
            out.append(iss)
        err = None
        try:
            out += self._rest_flags()
        except Exception as e:                          # noqa: BLE001 -- a flag never stops a run
            err = f"{type(e).__name__}: {e}"
        if not out and err is None:
            return None
        res = {"rest_issues": out}
        if err is not None:
            res["rest_flags_error"] = err
        return res

    def _rest_flags(self) -> list:
        """IA2 B: modules/rest_patterns.scan over every rostered player, through
        yesterday (the league clock), the players with a rest entry left out,
        and (HF1) those whose "no entry" still holds. Each flag carries its
        count ("last": [sat, of]) and its second nights ("recent") for the
        hub (modules/open_flags)."""
        from . import absence, nba_injury_report as nr, player_actuals as pa, rest_patterns as rp
        from .data_loader import load_all_data, load_injury_overrides
        cfg = absence.rest_config()["flag"]
        blob = load_injury_overrides(self.base / "config" / "INJURY_OVERRIDES.json")
        have = [str(e.get("player_name")) for e in blob.get("rest") or []]
        nope = {str(e.get("player_name")): rp.no_entry_on(e) for e in blob.get("rest_no_entry") or []}
        actuals = pa.load(self.base, required=False)
        if actuals is None:
            return []                   # no actuals file: the actuals step names it, and nothing to count
        data = load_all_data(self.base, current_week=None)
        res = rp.scan(data, actuals, self.today - timedelta(days=1), have, cfg, nr.read_rows(self.base),
                      no_entries=nope)
        return [{"player": f["player"], "kind": "rest-flag", "title": f["title"], "body": f["body"],
                 "last": f["last"], "recent": f["recent"]} for f in res["flags"]]

    # -- 2
    def step_logs(self):
        import refresh_service as rs
        from .data_loader import load_all_data
        data = load_all_data(self.base, current_week=None)
        todo = rs.missing_days(data, self.today)
        for d in todo:
            rs.pull_logs_subprocess(self.base, d)
        if todo:
            left = rs.missing_days(load_all_data(self.base, current_week=None), self.today)
            if left:
                raise StepRefused(f"after the pull, LINEUPS still lacks {[d.isoformat() for d in left]}")
        self.ctx["logs_pulled"] = [d.isoformat() for d in todo]
        return ", ".join(d.isoformat() for d in todo) or "nothing to pull"

    # -- 3
    def step_sync(self):
        import sync_transactions as st
        out = st.nightly_sync(self.base, run_id=self.run_id, now=self.now,
                              echo=lambda *a: None)
        self.ctx["sync"] = out
        if self.week is None:
            self.week = out["week"]
        log = out["log"]
        detail = (f"week {out['week']}: {log['appended']} new transaction(s), {log['total']} logged; "
                  + "; ".join(out["counts"]))
        for s in log.get("skipped") or []:                  # 12-23 (A1): named, never logged, never a stop
            detail += f"; skipped {s['text']}"
        if self.mode == "closing":
            detail += f"; {self._capture_il_at_close()}"
        if self.mode == "nightly":
            detail += f"; {self._yahoo_score_check()}"
        return detail

    def _yahoo_score_check(self) -> str:
        """12-23 (bug hunt B10): the last finished week's scores against Yahoo's own, one call
        (season_outcomes.check_yahoo_scores: league.matchups(week)). SOFT and read-only: a difference or a
        failed read is named (YAHOO SCORE CHECK FAILED), and no score or result is changed."""
        from .data_loader import load_all_data
        from .season_outcomes import check_yahoo_scores
        try:
            rows = check_yahoo_scores(load_all_data(self.base, current_week=None), self._yahoo_league())
        except Exception as e:                          # noqa: BLE001 -- named, never silent
            return f"YAHOO SCORE CHECK FAILED ({type(e).__name__}: {e})".splitlines()[0].replace("; ", ", ")
        return rows[0]["text"] if rows else "no finished week to check against Yahoo's scores"

    def _capture_il_at_close(self) -> str:
        """H52: the closing run's sync is the first after the close: keep the IL
        slots as at the close (closing_line.capture_il_at_close; once, never
        overwritten). A failure is named in the step and the run record
        (ctx "il_at_close"); the closing line then refuses without the copy."""
        from . import closing_line
        try:
            out = closing_line.capture_il_at_close(self.base, self.week, self.ctx["window_close"])
        except Exception as e:                          # noqa: BLE001 -- named, never silent
            out = f"IL-AT-THE-CLOSE COPY FAILED ({type(e).__name__}: {e})"
        self.ctx["il_at_close"] = out
        return out

    # -- 4
    def step_settings(self):
        from . import yahoo_settings as ys
        got = ys.check(ys.fetch_raw())
        return f"{len(got)} modelled settings match"

    # -- 4b
    def step_schedule(self):
        from . import nba_schedule as ns
        from .data_loader import load_nba_schedule, load_schedule
        if self.mode == "afternoon":
            # EN1: only while stand-ins are in the schedule, and never on a window Monday (the
            # guard runs no afternoon check that day; a hand-run one prices on what the night fetched)
            if not ns.owed(ns.read_raw(ns.schedule_path(self.base)), ns.window_config()):
                return "no stand-ins: nothing to refetch"
            if self.today in run_guard().window_days(self.base):
                return "a window day: the schedule stays as the nightly run fetched it"
        prior = schedule_attempt_today(self.base, self.today, self.mode)
        if prior is not None:
            fetched = {"outcome": "skipped", "why": f"already tried today ({prior})"}
        else:
            import fetch_nba_schedule as fns
            # basketball-reference: the source the refetch's checks are built on (its
            # remarks mark the NBA Cup final); cdn.nba.com 403s everywhere (Sep 2026)
            fetched = ns.refetch(self.base, self.today, lambda: fns.fetch_trimmed(source="bbref"))
        # recorded before the load, which may raise: a retried night never refetches twice
        self.ctx["schedule"] = {"league_day": self.today.isoformat(), "refetch": fetched}
        path = ns.schedule_path(self.base)
        sched = load_nba_schedule(path, today=self.today)       # raises past the window
        block = ns.info(sched)
        flags = []
        if block:
            win = ns.window_config()
            warn = ns.warn_from(load_schedule(self.base / "config" / "SCHEDULE.json"), win)
            if self.mode == "nightly" and warn is not None and self.today >= warn:   # once a day: one issue
                flags.append(f"STANDINS {block['games']} stand-in games: {ns.note_text(block)} The "
                             f"window was {warn:%a %m-%d}: refetch the schedule (the nightly run "
                             f"refetches it; last refetch: {fetched['outcome']}"
                             + (f", {fetched['why']}" if fetched.get("why") else "") + ")")
        self.ctx["schedule"] = {
            "league_day": self.today.isoformat(),
            "file": path.relative_to(self.base).as_posix() if path.is_relative_to(self.base) else str(path),
            "refetch": fetched, "standins": block["games"] if block else 0,
            "per_team": block["per_team"] if block else {}, "flags": flags}
        bits = [f"refetch {fetched['outcome']}"
                + (f" from {fetched['source']}" if fetched.get("source") else "")
                + (f" ({fetched['games']} games, +{fetched['added']} -{fetched['removed']}, "
                   f"{len(fetched['moved'])} moved)" if fetched["outcome"] in ("updated", "unchanged") else "")
                + (f": {fetched['why']}" if fetched.get("why") else "")]
        bits += [f"moved {m}" for m in fetched.get("moved") or []]
        bits += [f"NBA Cup final left out: {c}" for c in fetched.get("cup_final") or []]
        bits.append(f"{block['games']} stand-in games ({ns.note_text(block)})" if block
                    else "no stand-ins: every team at its full schedule")
        if flags:
            bits.append(f"{len(flags)} FLAG(S): " + " | ".join(flags))
        return "; ".join(bits)

    # -- 5
    def step_tags(self):
        from . import tag_records
        from .fetch_injury_statuses import fetch_injury_statuses
        done = []
        if self.mode == "nightly":
            # --no-bbref-ages: the nightly run reads Yahoo only; a missing
            # age is reported, never guessed, and Monday's workflow fetch
            # (Step 4.75) seeds it from basketball-reference as before
            out = _subprocess(self.base, ["scripts/fetch_playerlist.py", "--execute", "--no-bbref-ages"],
                              "fetch_playerlist --execute --no-bbref-ages")
            _subprocess(self.base, ["scripts/check_playerlist.py"], "check_playerlist")
            done.append("PLAYERLIST fetched and checked")
            done += [x.strip() for x in str(out or "").splitlines() if x.strip().startswith("NO AGE FOUND")]
        tags = fetch_injury_statuses(oauth_file=str(self.base / "oauth2.json"), verbose=False)
        self.ctx["tags"] = tags
        n = sum(1 for t in dict(tags).values() if str(t).upper() != "HEALTHY")
        if "nba_report" in self.steps():
            # step 3b: recorded by the nba_report step, with the report's Outs
            # (Tags.nba_outs), so the closing line reads what the pre-tip line priced
            done.append(f"{n} rostered tag(s) fetched")
            return "; ".join(done)
        done.append(self._unconfirmed_o(tags))
        row = tag_records.append(self.base, tags, run_id=self.run_id, mode=self.mode,
                                 week=self.week, now=self.now)
        done.append(f"{n} rostered tag(s) recorded at {row['taken_at']}")
        done.append(self._capture_pretip_playerlist())
        return "; ".join(done)

    def _capture_pretip_playerlist(self) -> str:
        """H51: beside every tag record, the closing line's pre-tip PLAYERLIST
        copy (closing_line.capture_pretip_playerlist: window Mondays before the
        first tip only). A failure here never stops the run: it is named in the
        step's detail and the run record (ctx "pretip_playerlist"), and the
        closing line refuses later if it has no pre-tip projections."""
        from . import closing_line
        try:
            out = closing_line.capture_pretip_playerlist(self.base, self.now)
        except Exception as e:                          # noqa: BLE001 -- named, never silent
            out = f"PRE-TIP PLAYERLIST COPY FAILED ({type(e).__name__}: {e})"
        self.ctx["pretip_playerlist"] = out
        return out

    # -- 5a (step 3b): the NBA's official injury report
    def step_nba_report(self):
        """Read the report (nightly, afternoon, pre-tip: REPORT_READERS) or
        reuse the latest stored read (refresh, poll); apply tonight's Outs to
        the tags (Tags.nba_outs, nba_injury_report.assess); record the tags.
        The report itself never stops the run: unavailable, unreadable or a
        failure here is named, nothing is applied, and Yahoo's tags stand. The
        tag record is written either way (tags are facts)."""
        from . import nba_injury_report as nr
        from . import tag_records
        tags = self.ctx["tags"]
        info = {"read": None, "outcome": None, "filed_at": None, "applied": {}, "flags": [],
                "loud": [], "unresolved": 0, "covered": [], "summary": None, "conflicts": [],
                "decisions": []}
        report_verdicts, rest_out = {}, {}
        try:
            row = None
            if self.mode in REPORT_READERS:
                row = nr.read_and_store(self.base, self.now, run_id=self.run_id, mode=self.mode)
                info["read"] = "read"
            else:
                info["read"] = "reused"
            lat = nr.latest(self.base)
            attempt, report = lat["attempt"], lat["report"]
            info["outcome"] = attempt.get("outcome") if attempt else "none"
            tags.free_agent_nba_outs = {}
            tags.free_agent_decided = {}
            if attempt is None or attempt.get("outcome") != "ok":
                tags.nba_outs = {}
                info["summary"] = (nr.summary(attempt, {}) if attempt else
                                   "NBA report: none read yet; Yahoo's tags stand")
            else:
                assessed = self._assess_report(nr, report, tags)
                tags.nba_outs = dict(assessed["applied"])
                # H52: the free agents' Outs, recorded beside their tags for the closing line
                tags.free_agent_nba_outs = dict(assessed.get("fa_applied") or {})
                # S3: the free agents' verdicts, recorded for the hub's Market and the advice screen
                # IJ2: and their rest nights ("rest_out": Out for rest, that game only)
                tags.free_agent_decided = {"nba_report": dict(assessed.get("fa_report") or {}),
                                           "rest_out": dict(assessed.get("fa_rest_out") or {})}
                report_verdicts = dict(assessed.get("report") or {})
                rest_out = dict(assessed.get("rest_out") or {})
                info.update(filed_at=report.get("filed_at"), applied=dict(assessed["applied"]),
                            flags=assessed["flags"], loud=assessed["loud"],
                            unresolved=len(assessed["unresolved"]), covered=assessed["covered"],
                            stale=assessed["stale"], summary=nr.summary(attempt, assessed),
                            conflicts=assessed.get("conflicts") or [],
                            decisions=assessed.get("decisions") or [],
                            decided_games=sum(len(v) for v in report_verdicts.values()),
                            fa_decided_games=sum(len(v) for v in (assessed.get("fa_report") or {}).values()))
                if assessed.get("fa_error"):              # S3: said, never silent
                    info["fa_error"] = assessed["fa_error"]
                    info["summary"] = (f"{info['summary']}; free agents' verdicts not recorded: "
                                       f"{assessed['fa_error']}")
        except Exception as e:                          # noqa: BLE001 -- never stops a run (s.4)
            tags.nba_outs = {}
            tags.free_agent_nba_outs = {}
            tags.free_agent_decided = {}
            report_verdicts, rest_out = {}, {}
            info.update(outcome="error", summary=f"NBA report unavailable ({type(e).__name__}: {e}); "
                                                 "Yahoo's tags stand")
        # IA1: Nick's plays entries, judged once for this run (live / expired / inert),
        # and the report's verdicts -- recorded with the tags, read by every engine
        plays = self._plays_entries(tags, report_verdicts)
        info["plays"] = plays
        # IA2: Nick's rest entries, judged once for this run (live / due / OFS)
        rest = self._rest_entries(tags)
        if rest["live"] or rest["due"] or rest["ofs"] or rest["inert"]:
            info["rest"] = rest          # absent when there are none, so older rows read the same
        tags.decided = {"nba_report": report_verdicts, "plays": plays["live"], "rest": rest["live"],
                        "rest_out": rest_out}
        if rest_out:
            info["rest_out"] = rest_out      # absent when there are none, as "rest"
        if plays["lines"] or rest["lines"]:
            info["summary"] = f"{info['summary']}; " + "; ".join(plays["lines"] + rest["lines"])
        self.ctx["nba_report"] = info
        uo = self._unconfirmed_o(tags)
        rec = tag_records.append(self.base, tags, run_id=self.run_id, mode=self.mode,
                                 week=self.week, now=self.now)
        return (f"{info['summary']}; {uo}; tags recorded at {rec['taken_at']}; "
                f"{self._capture_pretip_playerlist()}")

    def _unconfirmed_o(self, tags) -> str:
        """TO1 (modules/unconfirmed_o): judge this run's O tags against the
        previous tag record, after the NBA report's verdicts are on the tags
        (they confirm one) and before the record is written (it carries the
        state to the next run). The run record's "unconfirmed_o" block lists
        each unconfirmed O (player, since, scratch, priced as) and each event
        (unconfirmed, confirmed and how, cleared). A failure never stops the
        run, as the NBA report's: it is named (UNCONFIRMED O FAILED, the block's
        "error"), nothing is held, and Yahoo's tags stand (today's pricing)."""
        from . import unconfirmed_o
        try:
            block = unconfirmed_o.apply(self.base, tags, now=self.now, today=self.today)
        except Exception as e:                          # noqa: BLE001 -- named, never silent
            tags.hold_unconfirmed({}, {})
            why = f"{type(e).__name__}: {e}"
            self.ctx["unconfirmed_o"] = {"unconfirmed": [], "events": [], "error": why}
            return f"UNCONFIRMED O FAILED ({why}); Yahoo's tags stand"
        if block.get("unconfirmed") or block.get("events"):
            self.ctx["unconfirmed_o"] = block
        if block.get("skipped"):
            return f"unconfirmed O: skipped ({block['skipped']})"
        bits = [f"{len(block['unconfirmed'])} unconfirmed O"]
        bits += [f"{e['player']} {e['event']}" + (f" ({e['how']})" if e.get("how") else "")
                 for e in block["events"]]
        return "; ".join(bits)

    def _assess_report(self, nr, report, tags) -> dict:
        from .data_loader import PlayerIndex, load_all_data
        from .hub_state import override_out_on
        from .week_state import week_entry, week_for_date
        data = load_all_data(self.base, current_week=None)
        rosters = {m: list(v) for m, v in data.get_current_rosters().items()}
        wk = week_for_date(data, self.today)
        wstart = date.fromisoformat(str(week_entry(data, wk)["start_date"])[:10])
        over = PlayerIndex({e["player_name"]: e for e in (data.injury_overrides or {}).get("players", [])})

        def out_today(name):
            e = over.get(name)
            return e is not None and override_out_on(e, self.today, wk, wstart)
        def out_on(name, d):
            e = over.get(name)
            if e is None:
                return False
            w = week_for_date(data, d)
            return override_out_on(e, d, w, date.fromisoformat(str(week_entry(data, w)["start_date"])[:10]))
        from .simulator_betting import team_season_dates
        known = nr.known_players(self.base, rosters, data.playerlist)
        return nr.assess(report, tags, rosters, out_today, self.today, known, now=self.now,
                         team_dates=team_season_dates(data), override_out_on_date=out_on)

    def _plays_entries(self, tags, report_verdicts: dict) -> dict:
        """IA1: every plays entry in config/INJURY_OVERRIDES.json, judged on the
        run's day (absence.plays_entry_state): {"live": {rostered player:
        plays_from}, "expired": [{player, plays_from, why}], "inert": [...],
        "lines": [summary lines]}. A live entry for a player on no roster is
        listed as inert (nothing prices a free agent's tag). Expired entries
        are dropped by the nightly's returns step, recorded in the history."""
        from . import absence
        from .data_loader import PlayerIndex, load_all_data
        out = {"live": {}, "expired": [], "inert": [], "lines": []}
        from .data_loader import load_injury_overrides
        # the loader's reading: no file is no entries (data_loader.load_injury_overrides)
        blob = load_injury_overrides(self.base / "config" / "INJURY_OVERRIDES.json")
        entries = list(blob.get("plays") or [])
        if not entries:
            return out
        data = load_all_data(self.base, current_week=None)
        roster = PlayerIndex({n: n for v in data.get_current_rosters().values() for n in v})
        rep = PlayerIndex(dict(report_verdicts or {}))
        fa = getattr(tags, "free_agents", None)
        for e in entries:
            name = str(e.get("player_name"))
            key = roster.canonical(name)
            if key is not None:
                hit = tags.canonical(key)
                tag_now = tags[hit] if hit is not None else None
            else:
                hit = fa.canonical(name) if fa is not None else None
                tag_now = fa[hit] if hit is not None else None
            verdicts = {date.fromisoformat(d): v for d, v in (rep.get(key or name) or {}).items()}
            state, why = absence.plays_entry_state(e, tag_now, verdicts, self.today)
            pf = str(e["plays_from"])[:10]
            if state == "expired":
                out["expired"].append({"player": name, "plays_from": pf, "why": why})
                out["lines"].append(f"plays entry for {name} (from {pf[5:]}) expired: {why}")
            elif state == "inert" or key is None:
                out["inert"].append({"player": name, "plays_from": pf,
                                     "why": why or "not on a roster"})
            else:
                out["live"][key] = pf
                out["lines"].append(f"Commissioner's call: {key} plays from {pf[5:]}")
        return out

    def _rest_entries(self, tags) -> dict:
        """IA2: every rest entry in config/INJURY_OVERRIDES.json on the run's
        day: {"live": {rostered player: shape}, "due": [{player, review_on,
        text}], "ofs": [{player, text}], "inert": [{player, why}], "lines"}.
        A live entry keeps applying on and after its review date ("due": the
        nightly asks Nick). An entry for a player Yahoo tags OFS is kept OUT of
        the run (the engine would raise, absence.RestEntryConflict) and asked
        about instead. One for a player on no roster is inert."""
        from . import absence
        from .data_loader import PlayerIndex, load_all_data, load_injury_overrides
        out = {"live": {}, "due": [], "ofs": [], "inert": [], "lines": []}
        blob = load_injury_overrides(self.base / "config" / "INJURY_OVERRIDES.json")
        entries = list(blob.get("rest") or [])
        if not entries:
            return out
        data = load_all_data(self.base, current_week=None)
        roster = PlayerIndex({n: n for v in data.get_current_rosters().values() for n in v})
        for e in entries:
            name = str(e.get("player_name"))
            shape = absence.rest_spec({k: e[k] for k in ("kind", "n") if k in e})
            text = absence.rest_text(shape)
            rv = absence.rest_review_on(e)
            if absence.rest_entry_due(e, self.today):
                form = absence.rest_form(shape)
                out["due"].append({"player": name, "review_on": rv.isoformat(), "text": text, "form": form})
            key = roster.canonical(name)
            if key is None:
                out["inert"].append({"player": name, "why": "not on a roster"})
                continue
            hit = tags.canonical(key)
            tag_now = tags[hit] if hit is not None else None
            if tag_now is not None and absence.season_out(tag_now):
                out["ofs"].append({"player": key, "text": text})
                out["lines"].append(f"rest entry for {key} not applied: Yahoo tags him "
                                    f"{absence.normalised_tag(tag_now)}")
                continue
            out["live"][key] = shape
            out["lines"].append(f"Commissioner's call: {key} {text} (review {rv.month:02d}-{rv.day:02d})")
        return out

    # -- WR1: what this run read, and what of it changed since the hub on display was built
    def live_snapshot(self, listed=None):
        """monday_poll.snapshot of this run's own reads (the sync's live slots, the tags, the NBA
        report), or None when a step that reads them didn't run. listed: the free agents the hub
        shows (step_hub's payload); before it, the last hub's."""
        mp = poll_module()
        slots = (self.ctx.get("sync") or {}).get("slots")
        tags = self.ctx.get("tags")
        if not slots or not all(slots.values()) or not hasattr(tags, "to_json"):
            return None
        blob = tags.to_json()
        rep = None
        if (self.ctx.get("nba_report") or {}).get("outcome") == "ok":
            from . import nba_injury_report as nr
            r = nr.latest(self.base)["report"]
            rep = mp.report_block(r["entries"], r["filed_at"], self.today) if r else None
        if listed is None:
            listed = (self._hub_before() or {}).get("listed") or ()
        rep = mp.for_players(rep, list(blob["rostered"]) + list(listed))
        return mp.snapshot(slots, blob["rostered"], blob.get("free_agents") or {}, rep, listed)

    def _hub_before(self):
        """The snapshot the hub on display was built from (monday_poll.baseline), or None."""
        if "hub_before" not in self.ctx:
            from .jsonl_log import read_rows
            p = self.base / RUNS_FILE
            mp = poll_module()
            self.ctx["hub_before"] = mp.baseline(read_rows(p), mp.published_run(self.base)) if p.is_file() else None
        return self.ctx["hub_before"]

    def live_changes(self, strict: bool = False) -> list:
        """monday_poll.changes between that hub and this run's reads, once a run ([] when either is
        missing: a run before WR1's first, or one that read no rosters). A failure is named on the
        row (live_error) and is [] -- except in a poll's own cause step (strict), which raises."""
        if "live_changes" not in self.ctx:
            try:
                now = self.live_snapshot()
                was = self._hub_before()
                self.ctx["live_changes"] = [] if now is None or was is None else \
                    poll_module().changes(was, now, self.today)
                self.ctx["live_changes"] += self._unpublished()
            except Exception as e:                      # noqa: BLE001 -- named, never silent
                if strict:
                    raise
                self.ctx["live_error"] = f"{type(e).__name__}: {e}"[:300]
                self.ctx["live_changes"] = []
        return self.ctx["live_changes"]

    def _unpublished(self) -> list:
        """12-23 (A7): an earlier run built a hub that never went out (monday_poll.unpublished), as a
        change: this run publishes one."""
        from .jsonl_log import read_rows
        mp, p = poll_module(), self.base / RUNS_FILE
        return mp.unpublished(read_rows(p), mp.published_run(self.base), self.now) if p.is_file() else []

    # -- poll (step 3b, WR1): what this run read names the cause
    def step_moves(self):
        from . import transaction_log as tlog
        keys = list((self.ctx.get("sync") or {}).get("log", {}).get("new_keys") or [])
        found = self.live_changes(strict=True)
        if not keys and not found:
            raise NothingNew("nothing changed since the hub was built (another run covered it first): "
                             "nothing to refresh")
        bits = []
        if keys:
            rows = {t["key"]: t for t in tlog.transactions(self.base)}
            missing = [k for k in keys if k not in rows]
            if missing:
                raise StepRefused(f"the transaction log lacks {missing}, which the sync reported appending")
            bits.append(moves_cause([rows[k] for k in keys], monday=self.today.weekday() == 0))
            found = [x for x in found if x["k"] != "roster"]         # the transactions say it better
        if found:
            bits.append(poll_module().words(found))
        self.cause = "; ".join(bits)
        return self.cause

    # -- afternoon (step 3b): what changed since the line, from the inputs
    def step_changes(self):
        self.cause = afternoon_cause(self.base, self.week, self.ctx["tags"],
                                     (self.ctx.get("nba_report") or {}))
        got = (self.ctx.get("schedule") or {}).get("refetch") or {}
        if got.get("outcome") == "updated":                  # EN1: the refetch found the NBA's new games
            bits = [f"{got['added']} games posted"] if got["added"] else []
            bits += [f"{len(got['moved'])} moved"] if got["moved"] else []
            text = "NBA schedule update: " + (", ".join(bits) or "games removed")
            self.cause = text if self.cause.startswith("afternoon check: ") else f"{self.cause}; {text}"
        if self.cause == "afternoon check: no change" and self.live_changes():
            # WR1: an IL swap or a listed free agent's tag moves no line, but the hub shows it
            self.cause = poll_module().words(self.live_changes())
        return self.cause

    # -- 5b
    def step_ledger(self):
        from . import move_ledger as ml
        from .data_loader import load_all_data
        mode = ml.mode()
        rows, states = ml.read_rows(self.base), ml.read_states(self.base)
        data = load_all_data(self.base, current_week=None)
        from .roster_plan import season_over
        if season_over(data.schedule, self.today):          # 12-23 (A6): no window is left to verify
            return "the season is over: no window left, nothing to verify"
        world = ml.World.from_base(self.base, now=self.now, data=data)
        new, rep = ml.verify(world, rows, states, run_id=self.run_id)
        ml.append_states(self.base, new)
        states = states + new
        flags = list(rep["flags"])
        bits = [f"{mode}: {len(rep['applied'])} applied, {len(rep['missing'])} missing, "
                f"{len(rep['conflict'])} conflict, {len(rep['carried'])} carried (rule 16), "
                f"{len(rep['pending'])} pending, {len(rep['unmatched'])} outside a window"]
        wk = world.current_week()
        cl_block = None
        if self.mode in ("nightly", "window") and self.today == world.window_day(wk):
            path = ml.checklist_path(self.base, wk)
            if path.is_file():
                bits.append(f"week {wk} checklist already published")
            else:
                cl = ml.checklist(world, rows, states, wk, run_id=self.run_id)
                from .data_loader import atomic_write_json
                atomic_write_json(path, cl, indent=1)
                bits.append(f"week {wk} checklist: {len(cl['lines'])} line(s), "
                            f"{len(cl['stopped'])} team(s) stopped")
                flags += [f"CHECKLIST STOPPED {x['team']}: {x['reason']}" for x in cl["stopped"]]
                cl_block = {"week": wk, "lines": len(cl["lines"]), "stopped": cl["stopped"]}
        shadow = None
        if mode == "shadow":
            cmp_ = ml.shadow_compare(self.base, data.schedule, ml.entries(rows))
            shadow = {"differences": [d["text"] for d in cmp_["differences"]], "error": cmp_["error"]}
            if cmp_["error"]:
                flags.append(f"SHADOW the ledger's count could not be made: {cmp_['error']}")
            flags += [f"SHADOW {d}" for d in shadow["differences"]]
            bits.append(f"shadow: {len(cmp_['differences'])} difference(s) from the rulings"
                        + (" (error)" if cmp_["error"] else ""))
        self.ctx["ledger"] = {"mode": mode, "flags": flags, "applied": rep["applied"],
                              "missing": rep["missing"], "conflict": rep["conflict"],
                              "carried": rep["carried"],
                              "unmatched": rep["unmatched"], "pending": rep["pending"],
                              "checklist": cl_block, "shadow": shadow}
        if flags:
            bits.append(f"{len(flags)} FLAG(S): " + " | ".join(flags))
        return "; ".join(bits)

    # -- 5d (GM6): Yahoo's pending trades against the ledger's
    def step_trade_watch(self):
        """modules/trade_watch.run. SOFT: any failure is the block's "error" and this step's line; the run goes on."""
        from . import trade_watch as tw
        try:
            b = tw.run(self.base, self.now, self._yahoo_league)
        except Exception as e:                       # noqa: BLE001 -- recorded loudly, never stops the run
            b = {"error": f"{type(e).__name__}: {e}".splitlines()[0][:300], "items": []}
        self.ctx["trade_watch"] = b
        return tw.detail(b)

    # -- 6
    def step_line(self):
        import refresh_service as rs
        from .simulator_betting import DEFAULT_NUM_SIMULATIONS
        if self.mode in REFRESH_MODES:
            # the lock is judged here, before anything prices: a refresh during
            # the lock prices nothing, even when the line's inputs are unchanged
            # (title odds would otherwise re-price mid-game)
            from . import price_lock
            from .data_loader import load_all_data
            st = price_lock.status(self.now, load_all_data(self.base, current_week=None).nba_schedule)
            if st["locked"]:
                self.ctx["locked"] = True
                return (f"locked: games are on (first tip {st['first_tip']}); nothing priced -- "
                        f"{self.cause} is priced after tonight's games")
        out = rs.run(self.base, as_of=self.today, week=self.week,
                     sims=self.sims or DEFAULT_NUM_SIMULATIONS, trigger=self.mode,
                     pull_logs=False, statuses=self.ctx["tags"], now=self.now, cause=self.cause)
        self.ctx["line"] = out
        if out["exit"] != 0:
            raise StepRefused(f"refresh_service: {out.get('error')}")
        self.ctx["locked"] = out["outcome"] == "locked"
        return out["outcome"] + (f" ({out.get('why_priced')})" if out.get("why_priced") else "")

    # -- 7
    def _afternoon_unchanged(self) -> bool:
        """Step 3b: an afternoon check whose line came back unchanged (nothing
        moved since the last line) writes nothing more: no title odds, no hub.
        WR1: unless something the hub shows did change (live_changes)."""
        return self.mode == "afternoon" and (self.ctx.get("line") or {}).get("outcome") == "unchanged" \
            and not self.live_changes()

    def _reprice_goals(self) -> bool:
        """WR1 (Nick, 12-21): while Monday's window is open, a refresh prices Advice's goals too, so
        none offers a player someone just added. Every poll and entry does; a pre-tip run when
        something changed since the hub was built (it is then the run that covers the change)."""
        if self.mode not in ("poll", "refresh", "pretip"):
            return False
        rg = run_guard()
        from .league_clock import league_tz
        win = rg.window_open(rg.ROOT, self.today, league_tz(), self.base)
        if win is None or not win[0] <= self.now < win[1]:
            return False
        return self.mode != "pretip" or bool(self.live_changes())

    def step_title_odds(self):
        from . import title_odds_run as tor
        from .data_loader import SEASON_SIMS, load_all_data
        if self._afternoon_unchanged():
            self.ctx["unchanged"] = True
            return "skipped: nothing changed since the last line"
        if self.ctx.get("locked"):
            self.ctx["title_odds_outcome"] = "locked"
            return "locked: nothing priced"
        sp_ = self.base / "output" / f"live_lines_week{self.week}.state.json"
        if not sp_.is_file():
            raise StepRefused(f"{sp_.relative_to(self.base).as_posix()} is missing: title odds are "
                              "priced at the week's seed")
        seed = int(json.loads(sp_.read_text(encoding="utf-8"))["seed"])
        sims = self.title_sims or SEASON_SIMS
        data = load_all_data(self.base, current_week=None)
        # 4c6: the nightly's pass also tallies started points for the MVP odds
        # (a read of the same arrays: the title odds are bit-identical with it)
        mvp = self.mode == "nightly"
        out = tor.price(self.base, data, seed=seed, sims=sims, statuses=self.ctx["tags"],
                        run_id=self.run_id, produced_by=f"nightly.py ({self.mode})", kind=self.mode,
                        week=self.week, now=self.now, **({"mvp": True} if mvp else {}))
        odds = out["row"]["title_odds"]
        tail = ""
        if mvp:
            self.ctx["mvp"] = self._mvp_record(out["pass"])
            tail = f"; MVP odds: {self.ctx['mvp']['detail']}"
        return (f"seed {seed}, {sims:,} sims: "
                + ", ".join(f"{m} {v:.1f}" for m, v in sorted(odds.items(), key=lambda kv: -kv[1]))
                + f"; {self._capture_pretip_stakes()}" + tail)

    def _mvp_record(self, sp) -> dict:
        """4c6: the MVP odds from the nightly's own pass (modules/mvp_odds):
        the awards as of the live log's last day, the odds, output/mvp_odds.json.
        FAILS SOFTLY, like the awards: a failure is the run's "mvp" block and
        MVP ODDS FAILED in the summary; the title odds are already written and
        the file keeps the last good night's odds (the page prints their day)."""
        from . import awards, keeper_history as kh, mvp_odds
        t0 = time.perf_counter()
        rec = {"error": None, "seconds": None, "through": None, "favourite": None, "p": None,
               "file": None, "detail": ""}
        lines = []
        try:
            inp = awards.gather(self.base, live=kh.live_inputs(self.base, kh.Inputs.load(self.base)))
            if not inp["days"]:
                raise mvp_odds.MvpOddsError("the live log has no day yet")
            res = awards.compute(inp, inp["days"][-1])
            blob = mvp_odds.compute(sp, res)
            blob["run_id"] = self.run_id
            p = mvp_odds.write(self.base, blob)
            top = blob["contenders"][0] if blob["contenders"] else None
            rec.update(through=blob["through"], file=p.relative_to(self.base).as_posix(),
                       favourite=top["label"] if top else None, p=top["p"] if top else None)
            rec["detail"] = (f"{top['label']} {mvp_odds.short_pct(top['p'])} (through {blob['through']})"
                             if top else "no contender")
        except Exception as e:                       # noqa: BLE001 -- recorded loudly, never stops the run
            msg = f"{type(e).__name__}: {e}".splitlines()[0][:300]
            rec["error"] = msg
            rec["detail"] = "FAILED (recorded; the title odds are written)"
            lines.append(f"MVP ODDS FAILED: {msg} -- the page keeps the last good night's odds, with their day")
        rec["seconds"] = round(time.perf_counter() - t0, 2)
        self.ctx["mvp_lines"] = lines
        return rec

    def _capture_pretip_stakes(self) -> str:
        """H52: after title odds rewrote output/stakes.json, the closing line's
        pre-tip stakes copy (closing_line.capture_pretip_stakes: window Mondays
        before the first tip only). A failure never stops the run: it is named
        (ctx "pretip_stakes"), and the closing line refuses later if it has no
        stakes as at the tip."""
        from . import closing_line
        try:
            out = closing_line.capture_pretip_stakes(self.base, self.now)
        except Exception as e:                          # noqa: BLE001 -- named, never silent
            out = f"PRE-TIP STAKES COPY FAILED ({type(e).__name__}: {e})"
        self.ctx["pretip_stakes"] = out
        return out

    # -- 7b (advice v2)
    def step_advice(self):
        """Advice for every manager (modules/advice_live.run_step): built,
        advised and written; an error is recorded there and the run goes on.
        An afternoon check that changed nothing writes nothing more. WR1: on a
        window day's refresh the goals are priced again too (_reprice_goals)."""
        import inspect
        from . import advice_live as al
        if self._afternoon_unchanged():
            return "skipped: nothing changed since the last line"
        # AP1's switch: passed only when advice_live has it
        has = "reprice_goals" in inspect.signature(al.run_step).parameters
        goals = has and self._reprice_goals()
        out = al.run_step(self.base, self.now, run_id=self.run_id, mode=self.mode, cause=self.cause,
                          echo=self.echo, **({"reprice_goals": True} if goals else {}))
        self.ctx["advice"] = out["block"]
        self.ctx["advice_lines"] = out["lines"]
        return out["detail"] + ("; goals re-priced (the window is open)" if goals else "")

    # -- 8
    def step_actuals(self):
        from . import player_actuals as pa
        if self._afternoon_unchanged():
            return "skipped: nothing changed since the last line"
        r = pa.update(self.base, today=self.today)
        detail = (f"through {r['through']}: {len(r['days_fetched'])} day(s), {r['calls']} call(s)"
                  + (f"; backfilled {', '.join(r['backfilled'])}" if r["backfilled"] else ""))
        block: dict = {}
        lines: list = []
        cat_errors = list(r.get("cat_errors") or [])
        cat_held = list(r.get("cat_held") or [])                 # 5d1 s.2b: one player's line, held back
        min_errors = list(r.get("min_errors") or [])             # 4a3
        # 40b: then every non-rostered player the previous hub named, in their
        # own batches. It feeds only the player cards, which fail softly, so a
        # failure here (Yahoo, the cap, the names) is recorded loudly -- the
        # run's "actuals" block, FREE-AGENT ACTUALS FAILED in the summary --
        # and the run goes on; the rostered days above are already written.
        t0 = time.perf_counter()
        try:
            x = pa.update_extras(self.base, source=r.get("source"), rostered=r["ids"], today=self.today,
                                 header=r.get("header"))
        except Exception as e:                       # noqa: BLE001 -- recorded loudly, never stops the run
            err = f"{type(e).__name__}: {e}".splitlines()[0][:500]
            block.update({"extras": None, "error": err, "seconds": round(time.perf_counter() - t0, 2)})
            lines.append(f"FREE-AGENT ACTUALS FAILED: {err} -- their cards keep the note; "
                         "the rostered players' numbers are fetched")
            detail += f"; free agents FAILED (recorded, the run goes on): {err}"
        else:
            cat_errors += list(x.get("cat_errors") or [])
            cat_held += list(x.get("cat_held") or [])
            min_errors += list(x.get("min_errors") or [])
            block.update({"extras": x["players"], "no_id": x["no_id"], "days": len(x["days_fetched"]),
                          "calls": x["calls"], "backfilled": x["backfilled"], "error": None,
                          "seconds": round(time.perf_counter() - t0, 2)})
            detail += (f"; free agents {x['players']} (cap {x['cap']}), {len(x['days_fetched'])} day(s), "
                       f"{x['calls']} call(s)" + (f", backfilled {', '.join(x['backfilled'])}" if x["backfilled"] else "")
                       + (f"; no Yahoo id: {', '.join(x['no_id'])}" if x["no_id"] else ""))
        # 4a2: the categories. A day's categories that failed above are left
        # out (its points are written) and recorded; the nightly run then fills
        # days cached without categories, at most the config's calls. Both
        # feed only the grade tiles, so a failure is recorded loudly
        # (CATEGORY STATS FAILED) and the run goes on.
        cats: dict = {"errors": cat_errors, "held": cat_held, "backfill": None, "error": None,
                      "recheck": None, "recheck_error": None}
        if self.mode == "nightly" and not hasattr(r.get("source"), "cats_day"):
            cats["backfill"] = "skipped: the source fetches no categories"
        elif self.mode == "nightly":
            t1 = time.perf_counter()
            try:
                bf = pa.backfill_categories(self.base, source=r.get("source"), today=self.today,
                                            header=r.get("header"))
            except Exception as e:                   # noqa: BLE001 -- recorded loudly, never stops the run
                err = f"{type(e).__name__}: {e}".splitlines()[0][:500]
                cats["error"] = err
                detail += f"; categories' backfill FAILED (recorded, the run goes on): {err}"
            else:
                cats["backfill"] = {k: bf.get(k, []) for k in ("days_done", "days_left", "calls", "cap",
                                                               "corrections", "late_filled", "held", "given_up",
                                                               "failed_days", "stopped")}
                detail += (f"; categories backfilled {len(bf['days_done'])} day(s), {bf['calls']} call(s), "
                           f"{bf['days_left']} day(s) left")
                for c in bf.get("late_filled", []):
                    lines.append(f"LATE STAT LINE FILLED: {c}")
                for c in bf.get("held", []):
                    lines.append(f"CATEGORIES PENDING: {c} -- the others are written; re-checked nightly")
                for c in bf.get("given_up", []):
                    lines.append(f"CATEGORIES LEFT EMPTY: {c} -- recorded once, never asked again")
                for c in bf.get("failed_days", []):
                    lines.append(f"CATEGORY STATS FAILED: {c} -- every player's line failed; retried tomorrow")
            # 5d1 s.2: re-check the last few days for a line Yahoo filled in late
            # (a day cached as 0 points in 1 game). Soft and loud, like the backfill.
            if hasattr(r.get("source"), "recheck_day"):
                try:
                    rc = pa.recheck_recent(self.base, source=r.get("source"), today=self.today,
                                           header=r.get("header"))
                except Exception as e:               # noqa: BLE001 -- recorded loudly, never stops the run
                    err = f"{type(e).__name__}: {e}".splitlines()[0][:500]
                    cats["recheck_error"] = err
                    detail += f"; the late-line re-check FAILED (recorded, the run goes on): {err}"
                    lines.append(f"LATE-LINE RE-CHECK FAILED: {err} -- tomorrow's run re-checks again")
                else:
                    cats["recheck"] = {k: rc[k] for k in ("days", "asked", "calls", "settled", "late_filled",
                                                          "phantoms")}
                    filled = rc["settled"] + rc["late_filled"]
                    detail += (f"; re-checked {rc['asked']} 0-point game(s) over {rc['days']} day(s), "
                               f"{rc['calls']} call(s)" + (f", {len(filled)} late line(s) filled" if filled else ""))
                    for c in filled:
                        lines.append(f"LATE STAT LINE FILLED: {c}")
                    for c in rc["phantoms"]:
                        lines.append(f"PHANTOM GAME CORRECTED: {c}")
            cats["seconds"] = round(time.perf_counter() - t1, 2)
        for e in cat_errors:
            lines.append(f"CATEGORY STATS FAILED: {e} -- that day's points are written; the backfill retries it")
        if cats["error"]:
            lines.append(f"CATEGORY STATS FAILED: the backfill: {cats['error']} -- the grade tiles wait")
        if cat_errors:
            detail += f"; {len(cat_errors)} day(s) of categories FAILED (recorded)"
        for e in cat_held:
            lines.append(f"CATEGORIES PENDING: {e} -- the others are written; re-checked nightly")
        if cat_held:
            detail += f"; {len(cat_held)} player-day(s) of categories pending (recorded)"
        block["categories"] = cats
        # 4a3: the minutes. A day's minutes that failed above are left out (its
        # points and categories are written) and recorded; the nightly run then
        # fills days cached without minutes, at most the config's calls. Both
        # feed only MIN, MIN delta and the card's last 5, so a failure is
        # recorded loudly (MINUTES FAILED) and the run goes on.
        mins: dict = {"errors": min_errors, "backfill": None, "error": None}
        if self.mode == "nightly" and not hasattr(r.get("source"), "minutes_day"):
            mins["backfill"] = "skipped: the source fetches no minutes"
        elif self.mode == "nightly":
            t2 = time.perf_counter()
            try:
                bm = pa.backfill_minutes(self.base, source=r.get("source"), today=self.today)
            except Exception as e:                   # noqa: BLE001 -- recorded loudly, never stops the run
                err = f"{type(e).__name__}: {e}".splitlines()[0][:500]
                mins["error"] = err
                detail += f"; minutes' backfill FAILED (recorded, the run goes on): {err}"
            else:
                mins["backfill"] = {k: bm[k] for k in ("days_done", "days_left", "calls", "cap", "corrections",
                                                       "stopped")}
                detail += (f"; minutes backfilled {len(bm['days_done'])} day(s), {bm['calls']} call(s), "
                           f"{bm['days_left']} day(s) left")
                if bm["corrections"]:                # 5c: phantom games rewritten as no game
                    detail += f"; {len(bm['corrections'])} phantom game(s) corrected"
                    for c in bm["corrections"]:
                        lines.append(f"PHANTOM GAME CORRECTED: {c}")
            mins["seconds"] = round(time.perf_counter() - t2, 2)
        for e in min_errors:
            lines.append(f"MINUTES FAILED: {e} -- that day's points and categories are written; the backfill retries it")
        if mins["error"]:
            lines.append(f"MINUTES FAILED: the backfill: {mins['error']} -- MIN and MIN delta wait")
        if min_errors:
            detail += f"; {len(min_errors)} day(s) of minutes FAILED (recorded)"
        block["minutes"] = mins
        # LN1: last night's top games across the whole NBA (modules/nba_top_night),
        # for Home's "Last night": fetched when the file isn't last night's (the
        # 12:05 AM nightly; a later run that day reuses it), checked against the
        # tracked players and the league log. Feeds only that card, which falls
        # back to the tracked players: a failure is recorded loudly (NBA TOP
        # GAMES FAILED) and never stops the run.
        block["nba_top"] = self._nba_top(r.get("source"), lines)
        nt = block["nba_top"]
        detail += ("; NBA top games: " + ("FAILED (recorded, the run goes on)" if nt.get("error") else
                                          f"kept {nt['day']}" if nt.get("kept") else
                                          f"{nt['day']}, {nt['calls']} call(s), {nt['seconds']} s"
                                          if nt.get("day") else str(nt.get("skipped"))))
        self.ctx["actuals"] = block
        self.ctx["actuals_lines"] = lines
        return detail

    def _nba_top(self, source, lines: list) -> dict:
        """LN1: nba_top_night.refresh, softly. The run's "actuals" block's
        "nba_top": its result, {"skipped"} (a source with no Yahoo session),
        or {"error"}."""
        from . import nba_top_night as NT
        t0 = time.perf_counter()
        if not hasattr(getattr(source, "lg", None), "yhandler"):
            return {"skipped": "the source has no Yahoo session"}
        try:
            r = NT.refresh(self.base, source=source, today=self.today, now=self.now)
        except Exception as e:                       # noqa: BLE001 -- recorded loudly, never stops the run
            err = f"{type(e).__name__}: {e}".splitlines()[0][:500]
            lines.append(f"NBA TOP GAMES FAILED: {err} -- Home's Last night shows the tracked players")
            return {"error": err, "seconds": round(time.perf_counter() - t0, 2)}
        return dict(r, error=None, seconds=round(time.perf_counter() - t0, 2))

    # -- PC2: each tracked player's projection for today's game, saved (modules/projection_log.py)
    def step_projlog(self):
        """PC2 (12-09): data/projection_log.jsonl. The run's first projection
        of each tracked player with a game today, before the day's first tip
        (a later run adds only the players not yet logged), and, once, the
        weekly captures for every week before the log began. SOFT: it feeds
        only the player cards' game log, so a failure is recorded (the run's
        "projlog" block, PROJECTION LOG FAILED in the summary) and the run
        goes on. YD1: Yahoo's own daily projections first, whether or not
        anything changed (the 8:30 AM Pacific check is most days' only morning run)."""
        from . import projection_log as PL
        yahoo = self._yahoo_daily()
        if self._afternoon_unchanged():
            return ("skipped: nothing changed since the last line (the nightly logged today); "
                    f"Yahoo's daily projections: {yahoo}")
        t0 = time.perf_counter()
        try:
            out = PL.step(self.base, now=self.now, run_id=self.run_id, mode=self.mode)
        except Exception as e:                       # noqa: BLE001 -- recorded loudly, never stops the run
            err = f"{type(e).__name__}: {e}".splitlines()[0][:500]
            self.ctx["projlog"] = {"error": err, "seconds": round(time.perf_counter() - t0, 2)}
            self.ctx.setdefault("cards_lines", []).append(
                f"PROJECTION LOG FAILED: {err} -- the game log's vs proj for today's games will show a dash")
            return f"FAILED (recorded, the run goes on): {err}; Yahoo's daily projections: {yahoo}"
        self.ctx["projlog"] = {"error": None, "written": out["written"], "day_rows": out["day_rows"],
                               "week_rows": out["week_rows"], "seconds": round(time.perf_counter() - t0, 2)}
        return f"{PL.summary(out)}; Yahoo's daily projections: {yahoo}"

    def _yahoo_daily(self) -> str:
        """YD1 (12-31): yahoo_daily.step, softly. The run's "yahoo_daily" block: {"said",
        "error", "seconds"}. It feeds nothing yet, so a failure never stops the run."""
        from . import price_lock, yahoo_daily as YD
        from .data_loader import load_all_data
        t0, err = time.perf_counter(), None
        try:
            tip = price_lock.first_tip(self.today, load_all_data(self.base, current_week=None).nba_schedule)
            out = YD.step(self.base, now=self.now, run_id=self.run_id, first_tip=tip)
            said = out["said"]
            self.ctx.setdefault("cards_lines", []).extend(out["flags"])
        except Exception as e:                       # noqa: BLE001 -- recorded loudly, never stops the run
            err = f"{type(e).__name__}: {e}".splitlines()[0][:500]
            said = f"FAILED (recorded, the run goes on): {err}"
            self.ctx.setdefault("cards_lines", []).append(
                f"YAHOO DAILY PROJECTIONS FAILED: {err} -- today's aren't saved; nothing else uses them")
        self.ctx["yahoo_daily"] = {"said": said, "error": err, "seconds": round(time.perf_counter() - t0, 2)}
        return said

    # -- 9
    def step_hub(self):
        import build_hub
        from . import hub_matchups, hub_state
        if self._afternoon_unchanged():
            return "skipped: nothing changed since the last line (nothing published)"
        # decisions 2-3: only the nightly run builds the matchup paragraph; a
        # refresh or a pre-tip run shows last night's, byte for byte
        night_out, cards_out, ratings_out, players_out, awards_out = {}, {}, {}, {}, {}
        # VTY1: only the nightly prices Value to you over every range; the rest reuse its record.
        # WR1: and price it again for each manager whose roster changed since (fa_value_reprice)
        fa_value_out = {}
        payload = hub_state.build(self.base, now=self.now, allow_engine_mismatch=self.allow_dirty,
                                  previous_engine_ok=self.mode in REFRESH_MODES,
                                  echo=self._hub_echo,
                                  night="build" if self.mode == "nightly" else "reuse",
                                  night_out=night_out, nba_report=self.ctx.get("nba_report"),
                                  # HF1: this run's flags; IW2: the afternoon's IL check in place of the last
                                  # nightly's (open_flags.latest_block)
                                  returns=self.ctx.get("returns") if self.ctx.get("il_watch") is None else
                                  open_flags_block(self.base, self.ctx["il_watch"]),
                                  cards_out=cards_out, ratings_out=ratings_out, players_out=players_out,
                                  awards_out=awards_out, fa_value_out=fa_value_out,
                                  fa_value_reprice=self.mode != "nightly")
        # 5a: config hub.version. Under "v2" the new hub is the hub, so its
        # soft failures (the new keys, the ratings) are hard here, before
        # anything is written: the run fails, the failure issue opens, nothing
        # is pushed, and the last good page stays up. Under "v1" nothing
        # changes: they stay soft (v2_error, the "ratings" block).
        from . import hub_version
        ver = hub_version.version(self.base)
        if ver == "v2":
            try:
                hub_version.check_v2_whole(payload)
            except hub_version.V2HubFailed as e:
                raise StepRefused(str(e)) from None
        # task 40: the player cards, on every run that builds the hub, from this
        # build's own keepability; build_hub publishes them (output/hub_cards.json,
        # regenerable, not state). THEY FAIL SOFTLY (Nick, 11-12, like advice):
        # any card failure -- annotate (in hub_state.build), building them here,
        # or their publish files (build_hub.run) -- leaves the hub with plain
        # names and no card files, and is recorded loudly: the run's "cards"
        # block, CARDS FAILED in the summary, this step's line. The run goes on.
        from . import hub_cards
        err = cards_out.get("error")
        cards = None
        t0 = time.perf_counter()
        if err is None:
            try:
                cards = hub_cards.build(self.base, payload, data=cards_out.get("data"),
                                        keeper_watch=cards_out.get("keeper_watch"), echo=lambda *a: None)
                hub_cards.write(self.base, cards)
            except Exception as e:                   # noqa: BLE001 -- recorded loudly, never stops the run
                err = hub_cards.failure("build", e)
                cards = None
                hub_cards.strip(payload)
        if cards is None:
            hub_cards.discard(self.base)             # an earlier run's cards are never reused
        # 5b: under "v2" the stored payload leaves out the current page's own keys
        if ver == "v2":
            from .hub_v2 import data as _v2data
            _v2data.store_v2(payload)
        # 4c2: the new hub's Players rows go to output/hub_players.json (not state)
        hub_state.write(self.base, payload)
        if players_out:
            hub_state.write_players(self.base, players_out)
        if self.mode == "nightly" and night_out.get("night") is not None:
            hub_matchups.write_night(self.base, night_out["night"], run_id=self.run_id)
        # HD1: the week-ahead card's numbers at Monday's close, kept once (its small "was"); soft
        wa_note = ""
        try:
            from .data_loader import load_nba_schedule
            from .hub_v2 import week_ahead as _wa
            from .nba_schedule import schedule_path
            mus_ = (players_out.get("moved") or {}).get("matchups") or (payload.get("v2") or {}).get("matchups") or []
            note_ = _wa.write_monday(self.base, payload, mus_, load_nba_schedule(schedule_path(self.base)),
                                     self.now, self.run_id)
            wa_note = f" -- {note_}" if note_ else ""
        except Exception as e:                       # noqa: BLE001 -- the card shows no "was"; the hub goes on
            wa_note = f" -- WEEK-AHEAD RECORD NOT WRITTEN: {type(e).__name__}: {e}".splitlines()[0][:300]
        # WR1: the free agents this hub shows, for its snapshot
        fb_ = payload.get("free_agents") or {}
        listed = {r["name"] for r in (fb_.get("rows") or []) + (fb_.get("range_rows") or [])
                  + ((payload.get("stash") or {}).get("rows") or [])}
        fa_rec_note = ""
        if fa_value_out.get("repriced"):
            fa_rec_note = (f" -- Value to you priced again for {', '.join(fa_value_out['repriced'])} "
                           f"({fa_value_out['seconds']} s)")
        if fa_value_out and fa_value_out.get("record") is not None:      # VTY1: the day's Value to you
            from .hub_v2 import team_value as _tvm
            try:
                _tvm.write_ranges(self.base, fa_value_out["record"])
            except OSError as e:                     # soft: the day's other runs then name it and show dashes
                fa_rec_note += f" -- VALUE TO YOU RECORD NOT WRITTEN: {type(e).__name__}: {e}"
        self.ctx["headshots"] = hub_cards.coverage(self.base, payload) if cards is not None else None
        enc = bool(os.environ.get("HUB_PASSPHRASE"))
        res = build_hub.run(self.base, preview_only=not enc, echo=self._hub_echo)
        if res["rc"] != 0:
            raise StepRefused(f"build_hub exited {res['rc']}")
        if res["cards_error"] is not None and err is None:
            # the card files failed at publish: the hub went out with plain names;
            # the state's payload says so too
            err = res["cards_error"]
            cards = None
            hub_state.write(self.base, res["payload"])
            hub_cards.discard(self.base)
            self.ctx["headshots"] = None
        self.ctx["ratings"] = self._ratings_record(ratings_out, published=enc)
        self.ctx["awards"] = self._awards_record(awards_out, published=enc)
        self.ctx["cards"] = {"error": None if err is None else err["error"],
                             "stage": None if err is None else err["stage"],
                             "cards": None if cards is None else len(cards["cards"]),
                             "seconds": round(time.perf_counter() - t0, 2)}
        self.ctx["coverage"] = payload.get("coverage")       # CV1: who is named with no card, row or stats (soft)
        if err is not None:
            self.ctx["cards_lines"] = [f"CARDS FAILED ({err['stage']}): {err['error']} -- the hub published "
                                       "with plain names and no card files"]
            bits = (f"player cards FAILED at {err['stage']} (recorded; the hub published with plain names, "
                    f"the run goes on): {err['error']}")
        else:
            hs = self.ctx["headshots"]
            bits = (f"{len(cards['cards'])} player cards ({cards['seconds']} s), headshots: {hs['with']} of "
                    f"{hs['rostered']} rostered")
        rep = res.get("report") or {}
        # WR1: what this hub was built from: the next check compares Yahoo with it
        try:
            self.ctx["live"] = self.live_snapshot(listed)
        except Exception as e:                       # noqa: BLE001 -- the hub is built; the check then
            self.ctx["live_error"] = f"{type(e).__name__}: {e}"[:300]      # compares with an older one
            fa_rec_note += f" -- WHAT THIS HUB READ NOT RECORDED: {self.ctx['live_error']}"
        return ("encrypted publish directory" if enc else "preview only (no HUB_PASSPHRASE)") \
            + f"; {bits}" \
            + (" -- ENGINE MISMATCH banner (dirty engine)" if payload["header"]["engine_mismatch"] else "") \
            + ("" if ver == "v1" else
               f"; the new hub (hub.version v2)"
               + (f", first load {rep['served_bytes']:,} of {rep['budget_bytes']:,} bytes" if rep else "")
               + (" -- OVER BUDGET" if rep.get("over_budget") else "")
               + (f" -- lazy files over the cap: {rep['over_cap']}" if rep.get("over_cap") else "")) \
            + "".join(f" -- {x}" for x in _v2data_notes(payload, players_out)) \
            + fa_rec_note + wa_note                                                 # VTY1, HD1

    def _hub_echo(self, *a) -> None:
        """The hub build's lines: not printed; what failed softly among them is kept (soft_failures)."""
        text = " ".join(str(x) for x in a)
        if SOFT_RE.match(text):
            self.ctx.setdefault("hub_lines", []).append(text)

    def _ratings_record(self, rt: dict, published: bool) -> dict:
        """4c1: the ratings step's record (the run's "ratings" block), and the
        weekly history: one line of output/ratings_history.jsonl per PUBLISHED
        run (the encrypted hub went out) and as_of (a same-day repeat skips); none on a preview build or when the
        ratings failed. Soft until the switch-over, like v2: a failure is
        recorded (RATINGS FAILED in the summary) and the run goes on."""
        from . import ratings
        res = rt.get("result")
        lines = []
        rec = {"error": rt.get("error"), "seconds": rt.get("seconds"),
               "as_of": None if res is None else res["as_of"],
               "players": None if res is None else len(res["players"]),
               "weekly_change_from": (rt.get("previous_line") or {}).get("as_of"),
               "history": None}
        if "fa_error" in rt:                             # 5b: the free agents' ratings (soft)
            fas = (res or {}).get("free_agents") or {}
            rec["free_agents"] = sum(1 for f in fas.values() if f["ovr"] is not None)
            rec["free_agents_error"] = rt.get("fa_error")
            rec["free_agents_seconds"] = rt.get("fa_seconds")
            if rt.get("fa_error"):
                lines.append(f"FREE-AGENT RATINGS FAILED: {rt['fa_error']} -- free agents show no OVR/POT")
        if rt.get("error"):
            lines.append(f"RATINGS FAILED: {rt['error']} -- the new hub shows no OVR/POT; the current hub went out")
            rec["history"] = "not written: the ratings failed"
        elif not published:
            rec["history"] = "not written: a preview build (nothing published)"
        elif rt.get("line") is not None:
            try:
                done = ratings.append_history(self.base, rt["line"])
                rec["history"] = (f"appended ({ratings.HISTORY_RELPATH.as_posix()})" if done is not None
                                  else f"skipped: a line for {rt['line']['as_of']} is already on file")
            except Exception as e:                   # noqa: BLE001 -- recorded loudly, never stops the run
                msg = f"{type(e).__name__}: {e}".splitlines()[0][:300]
                rec["history"] = f"FAILED: {msg}"
                lines.append(f"RATINGS HISTORY FAILED: {msg} -- next week's change reads an older line")
        self.ctx["ratings_lines"] = lines
        return rec

    def _awards_record(self, aw: dict, published: bool) -> dict:
        """4c5: the awards step's record (the run's "awards" block), and the
        races' history: output/awards_history.jsonl gets the pending lines
        (every finished regular-season week not on file, oldest first) on a
        PUBLISHED run only; none on a preview build or when the awards
        failed. Append-only, one line per award per week. Soft until the
        switch-over: a failure is recorded (AWARDS FAILED in the summary) and
        the run goes on."""
        from . import awards
        pend = aw.get("pending") or []
        weeks = sorted({int(x["week"]) for x in pend})
        rec = {"error": aw.get("error"), "seconds": aw.get("seconds"), "through": aw.get("through"),
               "week": aw.get("week"), "on_file": aw.get("on_file"), "pending_weeks": weeks, "history": None,
               "not_computed": dict(aw.get("not_computed") or {})}       # HC1 L27: the hub says only "Not computed"
        lines = [f"AWARD NOT COMPUTED ({k}): {why}" for k, why in sorted(rec["not_computed"].items())]
        if aw.get("error"):
            lines.append(f"AWARDS FAILED: {aw['error']} -- the new hub's Awards say why; the current hub went out")
            rec["history"] = "not written: the awards failed"
        elif not pend:
            rec["history"] = "nothing to append: every finished week is on file"
        elif not published:
            rec["history"] = f"not written: a preview build (weeks {weeks} pending)"
        else:
            try:
                awards.append_history(self.base, pend)
                rec["history"] = f"appended weeks {weeks} ({len(pend)} lines, {awards.HISTORY_RELPATH.as_posix()})"
            except Exception as e:                   # noqa: BLE001 -- recorded loudly, never stops the run
                msg = f"{type(e).__name__}: {e}".splitlines()[0][:300]
                rec["history"] = f"FAILED: {msg}"
                lines.append(f"AWARDS HISTORY FAILED: {msg} -- the races miss those weeks until a run appends them")
        self.ctx["awards_lines"] = lines
        return rec

    # -- 8c (nightly only; Nick 12-11): V3's trade ideas, right before the hub
    def step_trade_ideas(self):
        """scripts/trade_ideas.py run, as a child process, so the hub this run
        builds shows tonight's ideas. Soft, like projlog: a non-zero exit or a
        timeout is recorded on this step's line and the run goes on (the
        script records an error in output/trade_ideas.json itself). Its log
        line names no player or manager (counts and seconds only)."""
        t0 = time.perf_counter()
        cmd = [sys.executable, "scripts/trade_ideas.py", "run"]
        try:
            r = subprocess.run(cmd, cwd=str(self.base), capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=child_env(), timeout=STEP_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            self.ctx["trade_ideas"] = {"error": f"ran past {STEP_TIMEOUT_S}s",
                                       "seconds": round(time.perf_counter() - t0, 2)}
            return f"FAILED (recorded, the run goes on): ran past {STEP_TIMEOUT_S}s"
        lines = [ln for ln in (r.stdout or "").splitlines() if ln.startswith("trade ideas:")]
        line = lines[-1] if lines else ""
        self.ctx["trade_ideas"] = {"error": None if r.returncode == 0 else (line or f"exit {r.returncode}"),
                                   "seconds": round(time.perf_counter() - t0, 2)}
        if r.returncode != 0:
            tail = " | ".join((r.stdout + "\n" + r.stderr).strip().splitlines()[-3:])
            return f"FAILED (recorded, the run goes on): exit {r.returncode}: {tail}"
        return line or "trade ideas: done (no summary line)"

    # -- (nightly, last; step 3b s.3): the O-past-3-games nudge
    def step_nudges(self):
        """Every player tagged O for more than live_refresh.o_nudge.more_than_games
        of his team's games with no injury entry -- rostered, and the free agents
        the stash could show -- gets one issue (scripts/nudge_issue.py, label
        o-no-entry). Listed in the run's "nudges" block; never guessed."""
        from . import o_nudge
        out = o_nudge.find(self.base, self.ctx["tags"], self.today)
        self.ctx["nudges"] = out
        bits = [i["title"] for i in out]
        return "; ".join(bits) or "no player O past the cap without an entry"

    # -- closing
    def step_closing(self):
        from . import closing_line
        out = closing_line.price(self.base, self.week, now=self.now, sims=self.sims,
                                 title_sims=self.title_sims)
        self.ctx["closing"] = out
        lines = "; ".join(f"{ln['matchup']} {ln['manager_a']} {ln['spread_a']:+.1f} "
                          f"({ln['win_prob_a']:.1f}%)" for ln in out["line"]["lines"])
        return f"{out['outcome']}: {lines}; calibration records added {out['calibration_added']}"

    # =========================================================================
    def execute(self, steps: dict = None) -> dict:
        """Run the mode's steps in order. steps: {name: callable} overrides
        (tests). Returns the run record's row (also appended to the file)."""
        from .league_clock import league_now
        started = league_now()
        rows, error, outcome = [], None, "ok"
        from .roster_plan import take_notes
        take_notes()                                    # this run's notes only
        for name in self.steps():
            fn = (steps or {}).get(name) or getattr(self, f"step_{name}")
            t0 = time.perf_counter()
            try:
                detail = fn()
                # the roster plan's notes (task 18b: the stakes bootstrap) go on
                # the step that built the plan, in the run record and on screen
                from .roster_plan import take_notes
                notes = take_notes()
                # 44b s.3: a keeper-watch failure falls back loudly -- the run row and the summary
                kw = [n_ for n_ in notes if n_.startswith("KEEPER WATCH FAILED")]
                if kw:
                    blk = self.ctx.setdefault("keeper_watch", {"failed": True, "notes": [], "steps": []})
                    blk["notes"] = list(dict.fromkeys(blk["notes"] + kw))
                    blk["steps"].append(name)
                if notes:
                    detail = "; ".join([str(detail or "")] + notes) if detail else "; ".join(notes)
                rows.append({"step": name, "outcome": "ok", "seconds": round(time.perf_counter() - t0, 2),
                             "detail": str(detail or "")})
                self.echo(f"  [{name}] ok ({rows[-1]['seconds']} s): {detail}")
            except NothingNew as e:
                rows.append({"step": name, "outcome": "nothing new",
                             "seconds": round(time.perf_counter() - t0, 2), "detail": str(e)})
                self.echo(f"  [{name}] NOTHING NEW: {e}")
                outcome = "nothing new"
                break
            except RunDeferred as e:
                rows.append({"step": name, "outcome": "deferred",
                             "seconds": round(time.perf_counter() - t0, 2), "detail": str(e)})
                self.echo(f"  [{name}] DEFERRED: {e}")
                outcome = "deferred"
                break
            except Exception as e:                          # noqa: BLE001 -- the policy
                error = f"{type(e).__name__}: {e}"
                self.exception = e
                rows.append({"step": name, "outcome": "refused",
                             "seconds": round(time.perf_counter() - t0, 2), "detail": error})
                self.echo(f"  [{name}] REFUSED ({rows[-1]['seconds']} s): {error}")
                self.echo(traceback.format_exc())
                outcome = "refused"
                break
        if outcome == "ok" and self.ctx.get("locked"):
            outcome = "locked"
        if outcome == "ok" and self.ctx.get("unchanged"):
            outcome = "unchanged"
        eng = self.ctx.get("engine") or {}
        row = {"run_id": self.run_id, "mode": self.mode, "week": self.week,
               "started_at": started.isoformat(timespec="seconds"),
               "finished_at": league_now().isoformat(timespec="seconds"),
               "seconds": round(sum(r["seconds"] for r in rows), 2),
               "engine": {"commit": eng.get("commit"), "dirty": eng.get("dirty")},
               "allow_dirty_engine": self.allow_dirty, "steps": rows, "outcome": outcome,
               "exit": 1 if outcome == "refused" else 0, "error": error}
        if self.cause is not None:
            row["cause"] = self.cause
        if self.facts_only:
            row["facts_only"] = True
        if self.ctx.get("live") is not None and outcome != "refused":      # WR1: only behind a built hub
            row["live"] = self.ctx["live"]
        if self.ctx.get("live_error"):
            row["live_error"] = self.ctx["live_error"]
        if self.found:                                           # WR1: what the check started this run for
            row["found"] = self.found
        if self.ctx.get("trade_block") is not None:
            row["trade_block"] = self.ctx["trade_block"]
        if self.ctx.get("returns") is not None:
            row["returns"] = self.ctx["returns"]
        if self.ctx.get("il_watch") is not None:                 # IW1 (the afternoon run)
            row["il_watch"] = self.ctx["il_watch"]
        if self.ctx.get("unconfirmed_o") is not None:            # TO1
            row["unconfirmed_o"] = self.ctx["unconfirmed_o"]
        if self.ctx.get("ledger") is not None:
            row["ledger"] = self.ctx["ledger"]
        if self.ctx.get("trade_watch") is not None:              # GM6
            row["trade_watch"] = self.ctx["trade_watch"]
        if self.ctx.get("schedule") is not None:
            row["schedule"] = self.ctx["schedule"]
        if self.ctx.get("nba_report") is not None:
            row["nba_report"] = self.ctx["nba_report"]
        if self.ctx.get("nudges") is not None:
            row["nudges"] = self.ctx["nudges"]
        if self.ctx.get("advice") is not None:
            row["advice"] = self.ctx["advice"]
        if self.ctx.get("headshots") is not None:
            row["headshots"] = self.ctx["headshots"]
        if self.ctx.get("cards") is not None:
            row["cards"] = self.ctx["cards"]
        if self.ctx.get("team_pictures") is not None:            # 4c3
            row["team_pictures"] = self.ctx["team_pictures"]
        if self.ctx.get("ratings") is not None:
            row["ratings"] = self.ctx["ratings"]
        if self.ctx.get("awards") is not None:                   # 4c5
            row["awards"] = self.ctx["awards"]
        if self.ctx.get("mvp") is not None:                      # 4c6
            row["mvp"] = self.ctx["mvp"]
        if self.ctx.get("actuals") is not None:
            row["actuals"] = self.ctx["actuals"]
        if self.ctx.get("projlog") is not None:                  # PC2
            row["projlog"] = self.ctx["projlog"]
        if self.ctx.get("yahoo_daily") is not None:              # YD1
            row["yahoo_daily"] = self.ctx["yahoo_daily"]
        if self.ctx.get("coverage") is not None:                 # CV1
            row["coverage"] = self.ctx["coverage"]
        if self.ctx.get("keeper_watch") is not None:
            row["keeper_watch"] = self.ctx["keeper_watch"]
        if self.ctx.get("pretip_playerlist") is not None:
            row["pretip_playerlist"] = self.ctx["pretip_playerlist"]
        if self.ctx.get("pretip_stakes") is not None:              # H52
            row["pretip_stakes"] = self.ctx["pretip_stakes"]
        if self.ctx.get("il_at_close") is not None:                # H52
            row["il_at_close"] = self.ctx["il_at_close"]
        if self.ctx.get("closing_block") is not None:              # H52: the night's closing line
            row["closing"] = self.ctx["closing_block"]
        soft = soft_failures(rows, [x for k in ("advice_lines", "ratings_lines", "awards_lines", "mvp_lines",
                                                "actuals_lines", "cards_lines", "team_pictures_lines", "hub_lines")
                                    for x in self.ctx.get(k) or []],
                             ((self.ctx.get("sync") or {}).get("log") or {}).get("skipped"))
        if soft:                                                   # 12-23 (A10)
            row["soft"] = soft
        if self.mode == "nightly":
            row["afternoon"] = afternoon_plan_today(self.base, self.today)
        from .jsonl_log import append_rows
        append_rows(self.base / RUNS_FILE, [row])
        return row


def moves_cause(rows: list, monday: bool = True) -> str:
    """A poll's cause, from the transactions themselves (transaction_log rows):
    "Monday move: Benton added PJ Washington, dropped Paul George";
    several: "Monday moves: ...; ...". On another day (WR1): "Yahoo move: ..."."""
    bits = []
    for t in rows:
        if t["type"] == "trade":
            sides = {}
            for p in t["players"]:
                fm, to = (p.get("from") or {}).get("manager"), (p.get("to") or {}).get("manager")
                sides.setdefault((fm, to), []).append(p["name"])
            bits.append("trade: " + ("; ".join(f"{fm} sends {', '.join(v)} to {to}"
                                                for (fm, to), v in sorted(sides.items(), key=str))
                                     or "; ".join(f"{m} gets {', '.join(v)}"          # picks alone
                                                  for m, v in sorted((t.get("gets_picks") or {}).items()))))
            continue
        by = {}
        for p in t["players"]:
            if p["action"] == "add":
                m = (p.get("to") or {}).get("manager")
                by.setdefault(m, []).append(f"added {p['name']}")
            elif p["action"] == "drop":
                m = (p.get("from") or {}).get("manager")
                by.setdefault(m, []).append(f"dropped {p['name']}")
        for m, acts in by.items():
            if not m:
                raise StepRefused(f"transaction {t['key']} names no manager for {acts}")
            bits.append(f"{m} {', '.join(acts)}")
    if not bits:
        raise StepRefused("the new transactions name no player: no cause can be built")
    return ("Monday" if monday else "Yahoo") + (" move: " if len(bits) == 1 else " moves: ") + "; ".join(bits)


def _tag_word(tag) -> str:
    """The chain tag (Q, D, O) or "healthy": the line's state file keeps chain
    tags only, so only they are compared (an OFS, SUSP or NA change still moves
    the line's cache key, and its win-% point says "also moved: tags")."""
    from . import absence
    t = absence.chain_tag(tag) if tag is not None else None
    return t or "healthy"


def afternoon_cause(base, week: int, tags, report: dict) -> str:
    """The afternoon check's cause from its own inputs: each rostered tag that
    differs from the tags the current line priced (its state file), and each
    NBA-report Out it applies that the line did not (its "nba_outs"), and back.
    "tag update: Jalen Johnson Q->O; NBA report: Zion Williamson out tonight".
    Nothing changed: "afternoon check: no change" (the line's cache then
    says unchanged, and nothing is written)."""
    from .data_loader import PlayerIndex
    base = Path(base)
    sp = base / "output" / f"live_lines_week{week}.state.json"
    lp = base / "output" / f"live_lines_week{week}.json"
    if not sp.is_file() or not lp.is_file():
        return f"afternoon check: no week {week} line yet"
    priced = PlayerIndex({n: (v or {}).get("tag") for n, v in
                          (json.loads(sp.read_text(encoding="utf-8")).get("tags") or {}).items()})
    now = PlayerIndex({n: t for n, t in dict(tags).items()})
    changed = []
    for n in sorted(set(dict.keys(now)) | set(dict.keys(priced))):
        a, b = _tag_word(priced.get(n)), _tag_word(now.get(n))
        if a != b:
            changed.append(f"{n} {a}\u2192{b}")
    line_outs = json.loads(lp.read_text(encoding="utf-8")).get("nba_outs") or {}
    applied = (report or {}).get("applied") or {}
    bits = []
    if changed:
        bits.append("tag update: " + ", ".join(changed))
    new = sorted(set(applied) - set(line_outs))
    gone = sorted(set(line_outs) - set(applied))
    if new:
        bits.append("NBA report: " + ", ".join(f"{n} out tonight" for n in new))
    if gone:
        bits.append("NBA report: " + ", ".join(f"{n} no longer out" for n in gone))
    return "; ".join(bits) or "afternoon check: no change"


def afternoon_plan_today(base, today: date) -> dict:
    """The nightly run's note on today's afternoon check (run_guard.afternoon_plan):
    the firing that runs, or SKIPPED and why. Never stops the night."""
    rg = run_guard()
    try:
        from .league_clock import league_tz
        return rg.afternoon_plan(rg.ROOT, today, league_tz(), base)
    except Exception as e:                              # noqa: BLE001 -- a note, not a gate
        return {"day": today.isoformat(), "firing": None, "why": f"unknown ({type(e).__name__}: {e})"}


def scheduled_closing(base_path=".", *, now: datetime = None, allow_dirty_engine: bool = False,
                      sims: int = None, title_sims: int = None, echo=print, data=None,
                      steps: dict = None, with_hub: bool = False) -> dict:
    """The scheduled nightly run's first job (HANDOFF_STEP1C2 s.3): price the
    latest closed week's closing line when it is due.

    Returns {"week": N or None, "outcome": "not due" | "ok" | "none recorded"
    | "refused", "row": the closing run's row or None}. "refused" stops the
    nightly run; "none recorded" (no pre-tip tag record: tag_records.NoPretipTags)
    writes output/closing_none_weekN.json once and lets the night go on."""
    from . import closing_line
    from .league_clock import league_now
    from .tag_records import NoPretipTags
    now = now or league_now()
    week = closing_line.due(base_path, now, data=data)
    if week is None:
        return {"week": None, "outcome": "not due", "row": None}
    echo(f"closing line due: week {week}")
    crun = Run(base_path, "closing", week=week, now=now, allow_dirty_engine=allow_dirty_engine,
               sims=sims, title_sims=title_sims, echo=echo, with_hub=with_hub)
    row = crun.execute(steps)
    if row["outcome"] != "refused":
        return {"week": week, "outcome": "ok", "row": row, "exception": None}
    if isinstance(crun.exception, NoPretipTags):
        p = closing_line.record_none(base_path, week, reason=str(crun.exception),
                                     run_id=crun.run_id, now=now)
        echo(f"week {week}: no closing line this week (no pre-tip tag record); recorded once "
             f"in {Path(p).relative_to(Path(base_path)).as_posix()}, never retried")
        return {"week": week, "outcome": "none recorded", "row": row, "exception": crun.exception}
    return {"week": week, "outcome": "refused", "row": row, "exception": crun.exception}


def closing_summary(c: dict) -> dict:
    """The nightly row's "closing" block (H52): what the night's closing step did."""
    row = c.get("row") or {}
    return {"week": c.get("week"), "outcome": c.get("outcome"), "run_id": row.get("run_id"),
            "error": row.get("error")}


def _scheduled_closing_run(a) -> int:
    """`nightly.py --closing --scheduled` (H52): the cloud's closing run, right
    after Monday's window closes (run_guard's "closing" firings). The week that
    is due (closing_line.due: the latest closed week with neither its line nor
    its "no closing line" record), priced with the hub after it; nothing to do
    when none is due (the line is on file: a second firing). A week with no
    pre-tip tag record is recorded once, as the nightly does. Any refusal exits
    1 (the failure issue); the next firing in the guard's 30 minutes retries
    once, then the 12:05 AM nightly does (its due())."""
    c = scheduled_closing(a.base_path, allow_dirty_engine=a.allow_dirty_engine, sims=a.sims,
                          title_sims=a.title_sims, with_hub=True)
    if c["outcome"] == "not due":
        print("--closing --scheduled: no closing line is due (it is on file, recorded as none, or no "
              "window has closed); nothing to do.")
        return _ran(False)
    row = c["row"]
    print(f"closing run, week {c['week']}: {c['outcome'].upper()} in {row['seconds']} s"
          + (f": {row['error']}" if row["error"] else "") + f" (recorded in {RUNS_FILE.as_posix()})")
    if c["outcome"] == "refused":
        return _ran(False, 1)
    if c["outcome"] == "none recorded":
        return _ran(False, 0)
    return _ran(True, 0)


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="The nightly run, Monday's pre-tip run, or a week's "
                                             "closing line (steps 1c-i, 1c-ii).")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--pretip", action="store_true", help="Monday's pre-tip run (before the first tip)")
    g.add_argument("--closing", action="store_true", help="the closing line for --week N")
    g.add_argument("--no-closing-line", action="store_true",
                   help="record that --week N has no closing line (with --reason), once")
    g.add_argument("--refresh", action="store_true",
                   help="Step 3a: the nightly path without the log pull, after an entry (needs --cause)")
    g.add_argument("--poll", action="store_true",
                   help="Step 3b: a Monday poll found a new Yahoo transaction: sync, then refresh "
                        "with the transactions as the cause")
    g.add_argument("--afternoon", action="store_true",
                   help="Step 3b: the afternoon tag check (tags, the NBA report, a refresh)")
    g.add_argument("--window", action="store_true",
                   help="G3d: on a window Monday, before the nightly: publish the window's checklist "
                        "(Nick's queued moves included) so the bot goes first; any other time it "
                        "does nothing")
    ap.add_argument("--cause", help="with --refresh: what triggered it, one short line")
    ap.add_argument("--facts-only", action="store_true",
                    help="with --refresh (task 49): rebuild the hub's facts and price nothing "
                         "(a trade-block entry)")
    ap.add_argument("--week", type=int)
    ap.add_argument("--reason", help="with --no-closing-line: why (recorded)")
    ap.add_argument("--scheduled", action="store_true",
                    help="the cloud's cron: exit 0 doing nothing unless the guard admits this "
                         "moment (scripts/run_guard.py); a nightly run then prices a due "
                         "closing line first")
    ap.add_argument("--ignore-clock", action="store_true",
                    help="with --scheduled (nightly only): skip the night's guard -- the "
                         "workflow's force input, workflow_dispatch only")
    ap.add_argument("--allow-dirty-engine", action="store_true",
                    help="builder testing only: run on uncommitted code. The runner never passes it")
    ap.add_argument("--sims", type=int, help="line simulations (default: the line's default)")
    ap.add_argument("--title-sims", type=int, help="title-odds simulations (default: season_sims)")
    ap.add_argument("--base-path", default=".")
    a = ap.parse_args(argv)
    if a.week is not None and not (a.closing or a.no_closing_line):
        ap.error("--week goes with --closing or --no-closing-line")
    if a.ignore_clock and not a.scheduled:
        ap.error("--ignore-clock goes with --scheduled")
    if a.scheduled and a.no_closing_line:
        ap.error("--scheduled is for the nightly, pre-tip and closing runs")
    if a.scheduled and a.closing and a.week is not None:
        ap.error("--closing --scheduled prices the week that is due (closing_line.due): no --week")
    if a.closing and not a.scheduled and a.week is None:
        ap.error("--closing needs --week N (or --scheduled, the cloud's closing run)")
    if a.ignore_clock and a.pretip:
        ap.error("--ignore-clock is for the nightly run only: the pre-tip run has its window")
    if a.refresh and not str(a.cause or "").strip():
        ap.error("--refresh needs --cause: what triggered it, in one short line")
    if a.cause is not None and not a.refresh:
        ap.error("--cause goes with --refresh")
    if a.facts_only and not a.refresh:
        ap.error("--facts-only goes with --refresh")
    if a.refresh and a.scheduled:
        ap.error("--refresh has no clock guard: it runs whenever an entry lands")
    if (a.poll or a.afternoon) and a.scheduled:
        ap.error("--poll and --afternoon are admitted by the workflow's guard job, not here")
    if a.window and (a.scheduled or a.ignore_clock or a.sims or a.title_sims):
        ap.error("--window decides for itself (a window day, the window open, no checklist yet) "
                 "and prices nothing")
    from datetime import timezone
    if a.no_closing_line:
        return _no_closing_line(a)
    if a.window:
        return _window_run(a)
    if a.scheduled and a.closing:
        return _scheduled_closing_run(a)
    if a.scheduled:
        now_utc = datetime.now(timezone.utc)
        if a.pretip:
            ok, why = pretip_guard_admits(now_utc, a.base_path)
            if not ok:
                print(f"--pretip --scheduled: {why}; nothing to do.")
                return _ran(False)
        elif a.ignore_clock:
            print("--scheduled --ignore-clock: the night's guard is skipped (forced run).")
        else:
            ok, why = scheduled_guard_decision(now_utc, a.base_path)
            if not ok:
                print(f"--scheduled: {why}; nothing to do.")
                return _ran(False)
    mode = ("pretip" if a.pretip else "closing" if a.closing else "refresh" if a.refresh
            else "poll" if a.poll else "afternoon" if a.afternoon else "nightly")
    closing_block = None
    if a.scheduled and mode == "nightly":
        from .closing_line import ClosingChanged
        c = scheduled_closing(a.base_path, allow_dirty_engine=a.allow_dirty_engine, sims=a.sims,
                              title_sims=a.title_sims)
        if c["outcome"] == "refused" and isinstance(c.get("exception"), ClosingChanged):
            # a second run would write different bytes: the engine or a settled
            # input moved. That still stops everything (H52 keeps the stop for it)
            row = c["row"]
            print(f"closing run for week {c['week']} REFUSED in {row['seconds']} s: {row['error']} "
                  f"(recorded in {RUNS_FILE.as_posix()}); the closing line CHANGED: the nightly run "
                  "does not start")
            mk = record_night(a.base_path, row, ok=False)
            if mk:
                print(night_summary(mk, False))
                _step_summary(night_summary(mk, False))
            return _ran(True, 1)
        if c["outcome"] != "not due":
            closing_block = closing_summary(c)
            if c["outcome"] == "refused":
                # H52 (Nick, 11-17): any other refusal is recorded loudly and the night
                # goes on -- the closing run's row (above), the failure issue
                # (closing_refused=true for the workflow), the hub's banner, this
                # row's "closing" block; due() retries it first thing every night
                row = c["row"]
                print(f"CLOSING LINE REFUSED: week {c['week']}'s closing run refused in {row['seconds']} s: "
                      f"{row['error']} (recorded in {RUNS_FILE.as_posix()}). The nightly run goes on; "
                      "the 12:05 AM run retries it every night until it prices or Nick records "
                      f"python scripts\\nightly.py --no-closing-line --week {c['week']} --reason \"...\"")
                _gh_flag("closing_refused")
            else:
                print(f"closing line, week {c['week']}: {c['outcome']}")
    run = Run(a.base_path, mode, week=a.week, allow_dirty_engine=a.allow_dirty_engine,
              sims=a.sims, title_sims=a.title_sims, cause=a.cause, facts_only=a.facts_only)
    if closing_block is not None:
        run.ctx["closing_block"] = closing_block
    print(f"{mode} run {run.run_id}")
    row = run.execute()
    night = None
    if mode == "nightly":
        mk = record_night(a.base_path, row, ok=row["exit"] == 0)
        night = night_summary(mk, row["exit"] == 0) if mk else None
    print(f"{mode} run {row['outcome'].upper()} in {row['seconds']} s"
          + (f": {row['error']}" if row["error"] else "")
          + f" (recorded in {RUNS_FILE.as_posix()})")
    if night:
        print(night)
        _step_summary(night)
    flags = (row.get("ledger") or {}).get("flags") or []
    if flags:
        print(f"MOVE LEDGER: {len(flags)} flag(s) to look at:")
        for f_ in flags:
            print(f"  {f_}")
        _ledger_flags(True)
    tw_ = row.get("trade_watch")                                # GM6
    if tw_ is not None and tw_.get("error"):
        print(f"TRADE WATCH FAILED: {tw_['error']}")
    elif tw_ is not None:
        for x in tw_["items"]:
            print(f"TRADE WATCH: {x['key']}")
        _gh_flag("trade_watch")
    tb_ = row.get("trade_block") or {}
    if tb_.get("cleared"):
        print("TRADE BLOCK: the trade deadline has passed; every team's block cleared")
    for r in tb_.get("removed") or []:
        print(f"TRADE BLOCK: {r['player']} taken off {r['manager']}'s list (no longer on his roster)")
    if row.get("returns") is not None:
        ret = row["returns"]
        for r in ret["removed"]:
            print(f"RETURN PASSED: removed {r['player']} (back {r['return_date']}, tag {r['tag']})")
        for i in ret["issues"]:
            print(f"RETURN PASSED: {i['title']}")
        for i in ret.get("rest_issues") or []:          # IA2
            print(f"REST: {i['title']}")
        if ret.get("rest_flags_error"):
            print(f"REST FLAGS FAILED (no flag issues tonight): {ret['rest_flags_error']}")
        if ret.get("il_watch_error"):                   # IW1
            print(f"MID-WEEK IL CHECK FAILED (one issue says so): {ret['il_watch_error']}")
        else:
            for i in ret.get("il_issues") or []:
                print(f"MID-WEEK IL: {i['title']}" + (f" -- {i['starts_line']}" if i.get("starts_line") else "")
                      + (f" -- {i['tonight_line']}" if i.get("tonight_line") else ""))          # IW2
        _gh_flag("returns")
    if row.get("il_watch") is not None:                         # IW1 (the afternoon run)
        iw_ = row["il_watch"]
        if iw_.get("il_watch_error"):
            print(f"MID-WEEK IL CHECK FAILED: {iw_['il_watch_error']}")
        for i in iw_.get("il_issues") or []:
            print(f"MID-WEEK IL: {i['title']}" + (f" -- {i['tonight_line']}" if i.get("tonight_line") else ""))
        if iw_.get("il_issues"):
            _gh_flag("il_watch")
    rep_ = row.get("nba_report") or {}
    if rep_.get("summary"):
        print(rep_["summary"])
    if rep_.get("flags") or rep_.get("loud") or rep_.get("conflicts"):
        _gh_flag("nba_flags")
    for n_ in row.get("nudges") or []:
        print(f"NUDGE: {n_['title']}")
    if row.get("nudges") is not None:
        _gh_flag("nudges")
    if row.get("afternoon") is not None:
        print(f"AFTERNOON CHECK TODAY: {row['afternoon']['why']}")
    for line in run.ctx.get("advice_lines") or []:                # advice v2: one line per manager
        print(line)
    for line in run.ctx.get("cards_lines") or []:                 # the cards fail softly, loudly
        print(line)
    for line in run.ctx.get("team_pictures_lines") or []:         # 4c3: so do the team pictures
        print(line)
    for line in run.ctx.get("ratings_lines") or []:               # 4c1: so do the ratings
        print(line)
    for line in run.ctx.get("awards_lines") or []:                # 4c5: so do the awards
        print(line)
    for line in run.ctx.get("mvp_lines") or []:                   # 4c6: so do the MVP odds
        print(line)
    for line in run.ctx.get("actuals_lines") or []:               # 40b: so do their free agents' numbers
        print(line)
    for line in (row.get("keeper_watch") or {}).get("notes") or []:   # 44b s.3: the plan fell back
        print(line)
    if row.get("headshots") is not None:                          # task 40a: the library's reach
        hs_ = row["headshots"]
        print(f"headshots: {hs_['with']} of {hs_['rostered']} rostered")
    if mode in REFRESH_MODES:
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a", encoding="utf-8") as f:
                f.write(f"ran={'false' if row['outcome'] in ('deferred', 'nothing new', 'unchanged') else 'true'}\n")
        return row["exit"]
    sflags = (row.get("schedule") or {}).get("flags") or []
    if sflags:
        print(f"NBA SCHEDULE: {len(sflags)} flag(s):")
        for f_ in sflags:
            print(f"  {f_}")
        _schedule_flags(True)
    return _ran(True, row["exit"]) if a.scheduled else row["exit"]


def window_night_decision(base_path=".", *, clock=None, sleep=None) -> dict:
    """G3d: does the window's 12:01 AM run publish the checklist now? {"due", "why",
    "week", "now"}. Due when today (the league clock) is a fantasy week's first day (its
    window day, SCHEDULE.json), the window has opened (rule 4: 12:01 AM; a run up to
    WINDOW_WAIT_S early waits for it, so a checklist is never built before the queue can
    join it), the window hasn't closed (price_lock.window_close), and the week's checklist
    isn't on file yet (a retried night finds it and leaves it to the bot's own due()).
    clock and sleep are the tests'."""
    from . import move_ledger as ml, price_lock
    from .data_loader import load_nba_schedule, load_schedule
    from .league_clock import league_now, league_tz
    from .nba_schedule import schedule_path
    base = Path(base_path)
    clock = clock or league_now
    tz = league_tz()
    now = clock()
    today = now.date()
    sched = load_schedule(base / "config" / "SCHEDULE.json")
    week = next((int(w["week"]) for w in sched.get("weeks", [])
                 if str(w["start_date"])[:10] == today.isoformat()), None)
    out = {"due": False, "why": "", "week": week, "now": now}
    if week is None:
        out["why"] = f"{today} is not a window day"
        return out
    opens = datetime.combine(today, ml.WINDOW_OPENS, tzinfo=tz)
    if now < opens:
        gap = (opens - now).total_seconds()
        if gap > WINDOW_WAIT_S:
            out["why"] = (f"week {week}'s window opens at 12:01 AM, {int(gap)} s from now: "
                          "the nightly publishes its checklist")
            return out
        (sleep or time.sleep)(gap + 2)
        now = clock()
        out["now"] = now
        if now < opens:
            out["why"] = f"waited for 12:01 AM, and the clock reads {now:%H:%M:%S}"
            return out
    close = price_lock.window_close(today, load_nba_schedule(schedule_path(base)))
    if now >= close:
        out["why"] = f"week {week}'s window closed at {close:%H:%M}"
        return out
    if ml.checklist_path(base, week).is_file():
        out["why"] = (f"week {week}'s checklist is already published (an earlier run tonight): "
                      "the bot's own due() decides whether it has run")
        return out
    out["due"] = True
    out["why"] = f"week {week}'s window opened at 12:01 AM and closes at {close:%H:%M}"
    return out


def _gh_out(pairs: dict) -> None:
    """Under the workflow: each key=value for a later step."""
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            for k, v in pairs.items():
                f.write(f"{k}={v}\n")


def _window_run(a) -> int:
    """G3d: `nightly.py --window` (the module's notes). Exit 0 when there is nothing to do
    or the checklist is published; 1 when a step refused (the workflow's step is soft: the
    nightly then publishes it, and G3b's bot steps after the night apply it)."""
    from . import move_ledger as ml
    d = window_night_decision(a.base_path)
    if not d["due"]:
        print(f"--window: {d['why']}; nothing to do here (the nightly runs as ever).")
        _gh_out({"checklist": "false"})
        return 0
    run = Run(a.base_path, "window", now=d["now"], allow_dirty_engine=a.allow_dirty_engine)
    print(f"window run {run.run_id}: {d['why']}")
    row = run.execute()
    published = row["exit"] == 0 and ml.checklist_path(a.base_path, d["week"]).is_file()
    print(f"window run {row['outcome'].upper()} in {row['seconds']} s"
          + (f": {row['error']}" if row["error"] else "")
          + f" (recorded in {RUNS_FILE.as_posix()}); week {d['week']}'s checklist "
          + ("published: the bot goes before the nightly" if published else
             "NOT published here: the nightly publishes it, and the bot runs after the night"))
    flags = (row.get("ledger") or {}).get("flags") or []
    if flags:
        print(f"MOVE LEDGER: {len(flags)} flag(s) to look at:")
        for f_ in flags:
            print(f"  {f_}")
        _ledger_flags(True)
    _gh_out({"checklist": "true" if published else "false"})
    return row["exit"]


def open_flags_block(base, il_watch: dict) -> dict:
    """IW2: the hub's flags block on an afternoon run: the last nightly's returns block with this run's IL check (its
    "il_watch" block, not yet in the run rows) in place of the nightly's il_issues (open_flags.latest_block)."""
    from . import open_flags
    return open_flags.latest_block(base, il_watch=il_watch)


def _gh_flag(name: str) -> None:
    """Under the workflow: <name>=true for a later step."""
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"{name}=true\n")


def _ledger_flags(on: bool) -> None:
    """Under the workflow: ledger_flags=true, for the step that opens (or
    comments on) the ledger issue (scripts/ledger_issue.py). A flag is not a
    failure: the run stays green and the hub publishes."""
    out = os.environ.get("GITHUB_OUTPUT")
    if out and on:
        with open(out, "a", encoding="utf-8") as f:
            f.write("ledger_flags=true\n")


def _schedule_flags(on: bool) -> None:
    """Under the workflow: schedule_flags=true, for the step that opens (or
    comments on) the schedule issue (scripts/schedule_issue.py): stand-ins
    still there at the window of the week they fall in. Not a failure."""
    out = os.environ.get("GITHUB_OUTPUT")
    if out and on:
        with open(out, "a", encoding="utf-8") as f:
            f.write("schedule_flags=true\n")


def schedule_attempt_today(base_path, today: date, mode: str = "nightly"):
    """The run id of today's earlier run of this mode that already tried the
    refetch (the run record), or None: the refetch runs at most once a league
    day in the nightly, a retried night included, and at most once in the
    afternoon run (EN1: while stand-ins exist)."""
    from .jsonl_log import read_rows
    p = Path(base_path) / RUNS_FILE
    if not p.is_file():
        return None
    for r in reversed(read_rows(p)):
        sc = r.get("schedule") or {}
        if r.get("mode") != mode or sc.get("league_day") != today.isoformat():
            continue
        out = (sc.get("refetch") or {}).get("outcome")
        if out not in (None, "skipped"):
            return r.get("run_id")
    return None


def _ran(ran: bool, code: int = 0) -> int:
    """Under the workflow ($GITHUB_OUTPUT set): ran=true|false for its later
    steps -- a scheduled run the guard declined built no hub, so nothing is
    published and no failure issue is closed. Returns `code`."""
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"ran={'true' if ran else 'false'}\n")
    return code


def _no_closing_line(a) -> int:
    """--no-closing-line --week N --reason TEXT (Nick, by hand)."""
    from . import closing_line, price_lock
    from .data_loader import load_all_data
    from .league_clock import league_now
    from .week_state import week_entry
    if a.week is None or not (a.reason or "").strip():
        print("REFUSED: --no-closing-line needs --week N and --reason")
        return 1
    now = league_now()
    try:
        data = load_all_data(a.base_path, current_week=None)
        monday = date.fromisoformat(str(week_entry(data, a.week)["start_date"])[:10])
        close = price_lock.window_close(monday, data.nba_schedule)
        if now < close:
            print(f"REFUSED: week {a.week}'s window closes {close.isoformat(timespec='minutes')}; "
                  "nothing to record before it")
            return 1
        p = closing_line.record_none(a.base_path, a.week, reason=a.reason,
                                     run_id=f"{now.isoformat(timespec='seconds')}-no-closing-line",
                                     now=now, by="nightly.py --no-closing-line (by hand)")
    except (closing_line.ClosingRefused, KeyError) as e:
        print(f"REFUSED: {e}")
        return 1
    print(f"recorded: week {a.week} has no closing line ({p})")
    return 0


def _v2data_notes(payload: dict, side: dict = None) -> list:
    """5e: the new hub's soft failures for the hub step's line (a Home card
    that couldn't update, Value to you): named in the run row, never fatal.
    side (MV1): the side file's object, where the manager cards and the Money
    view ride once the payload is stored."""
    from .hub_v2 import data as _d
    try:
        return _d.soft_notes(payload, side)
    except Exception:                            # noqa: BLE001 -- a note, never a failure
        return []
