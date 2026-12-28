#!/usr/bin/env python3
"""
run_guard.py -- does this scheduled firing run? (step 1c-ii)

    python scripts/run_guard.py nightly     the night's run: admitted from 12:00 to
                                            5:59 AM league time, until the night's run
                                            has happened (output/nightly_last.json)
    python scripts/run_guard.py pretip      Monday's pre-tip run: admitted only in
                                            [first tip - 45 min, first tip) on a
                                            window day (a fantasy week's first day);
                                            outside it, while the Monday window is
                                            open, every other firing CHECKS
                                            (step 3b and WR1, monday_decision)
    python scripts/run_guard.py afternoon   Tuesday to Sunday (step 3b, WR1): the
                                            firing in [first tip - 90, first tip - 30]
                                            refreshes; every other one, and Sunday
                                            evening's, CHECKS (afternoon_decision)

STEP 3b. The pre-tip job fires every 15 minutes through Monday. A firing
the pre-tip window does not admit becomes a POLL when (a) the day is a window
day with games, (b) the window is open: 12:01 AM to the last tip - 5 minutes
(rule 4; price_lock.window_close), and (c) its slot minute is in
live_refresh.monday_poll_slots. The guard tells them apart by the clock alone: a
firing in [first tip - 45, first tip) is the pre-tip run, whatever its minute.
The CLI writes go=true for a pre-tip run and poll=true for a poll; the
workflow's poll steps then ask scripts/monday_poll.py whether anything changed,
and run the refresh only when something did.

WR1 (12-21; Nick: "Monday during the window is probably the time that its MOST
important for the hub to be constantly refreshing"): the poll looks at tags, IL
slots, rosters and the NBA report too, on every Monday firing (it was :00 and
:30, transactions only: a noon O tag waited for the 3:15 PM run). One less than
live_refresh.closing_room_minutes before the close starts nothing, so a refresh
never holds the queue when the closing run comes. TUESDAY TO SUNDAY every firing
of the afternoon job checks: the one 30-90 minutes before the first tip still
always refreshes, and the others (before it, after an early tip, on a day with
no games, a Monday that is not a window day, and live_refresh.sunday_check on
Sunday evening) refresh only on a change. Prices stay locked while games are on:
that is the run's own rule (price_lock), not this file's.

H52, THE CLOSING RUN (Nick, 11-17): the closing line is priced in the cloud
right after Monday's window closes, not at the 12:05 AM nightly. The same
pre-tip job's firings (every 15 minutes to 19:45 Pacific, cron-job.org) carry
it: a firing in [window close, window close + CLOSING_ADMIT) on a window day
whose week has neither its closing line (output/closing_line_weekN.json) nor
its "no closing line" record (output/closing_none_weekN.json) in the state
checkout is the CLOSING RUN (the CLI writes closing=true; the workflow runs
`nightly.py --closing --scheduled`). The close moves every week (the last tip
- 5 min), so it is derived, never written down. Two firings fall in the 30
minutes: the first prices; the second does nothing once the line is on file,
or is the one retry of a refusal (as a failed night is retried once). After
that the 12:05 AM nightly's due() is the fallback, as before.

STANDARD LIBRARY ONLY, ON PURPOSE (HANDOFF_STEP1C2 s.2). Most firings do
nothing: the nightly cron fires every 30 minutes through the early morning
(GitHub delays or drops scheduled firings under load: on 11-05 the first
scheduled night never fired at all), and only the first firing of the night
that finds no run recorded for tonight goes; every Monday pre-tip firing
outside its 45 minutes does nothing too. The
workflow's guard job runs this on the runner's own Python, before anything is
installed, with only these files checked out of the engine:
    config/league_config.json        league_structure.time_zone, season.nba_schedule_file
    config/SCHEDULE.json             the fantasy weeks (each week's first day is its window)
    data/nba_schedule_<season>.json  every game's tip_utc
so an idle firing costs seconds. tests/test_cloud_run.py runs it with every
module outside the standard library refused (tzdata excepted: zoneinfo's
database on a machine without one).

ONE DEFINITION. This file is the guard. modules/nightly.py's --scheduled
calls admits_nightly / admits_pretip from here; nothing else decides. The tip
times it reads must agree with modules/price_lock.first_tip on every window
day, and its zone with modules/league_clock.league_tz (both tested).

RAISE, NEVER GUESS. A missing config key, a missing file, or a window day with
a game that has no tip time raises GuardError (exit 1): the workflow's guard
job fails and the failure issue opens. A day that is not a window day never
reads a tip.

    --now 2026-11-09T23:30:00Z   decide for that instant (tests and rehearsals)
    --base-path DIR              the engine checkout (default: this repo)
    --state-dir DIR              where output/nightly_last.json is (the private
                                 checkout in the workflow; default: --base-path),
                                 and the refetched NBA schedule when there is one
                                 (schedule_file; task 33)

THE NIGHT'S MARKER (output/nightly_last.json, league state): {"league_day",
"attempts", "ok", "run_id", "finished_at"} and, since SG1, "error" (the last
failed attempt's first line, or null), written by modules/nightly.py after
every nightly-mode run. The guard admits a nightly firing when the league
clock is in [00:00, cutoff) and the marker is missing, is for an earlier
league day, or records a failed night with fewer than NIGHTLY_MAX_ATTEMPTS
attempts. A malformed marker raises.

SG1 (12-21): A REFUSED NIGHT IS RETRIED BY EVERY LATER FIRING. On 12-21 the
00:01 and 00:35 nightlies refused (a hub check); with two attempts allowed,
the 01:01 and 01:35 firings stopped here ("waiting for a run by hand") and
went green in 17-21 s, and a green no-op read as a good night while the hub
was stale. Now NIGHTLY_MAX_ATTEMPTS is the Nightly job's firings
(deploy/state-repo/cron-job-org.json; a test pins the two), so each firing
after a refusal retries, and a no-op says what it is:

  nightly_verdict(...) -> {"go", "why", "kind", "headline", "night_ok"}
      kind: "first" (no run yet tonight), "retry" (a refused night, attempts
      left), "ran" (tonight ran OK), "used_up" (refused, no attempts left),
      "outside" (outside the night's window). headline: one line that starts
      "Run:" or "No run:" ("No run: tonight's nightly already ran OK at 00:09";
      "No run: tonight's nightly refused 4 times, attempts used up").

Under GitHub Actions the CLI prints the headline as a notice annotation and
writes it to the job's step summary ($GITHUB_STEP_SUMMARY), so the run's page
says "No run: ..." at the top. (The run's title in the Actions list is fixed
by GitHub when the firing is dispatched, before the guard decides: it can't
say it. tests/test_sg1_*.py.)

A NIGHT THAT DIDN'T RUN OK IS NEVER A GREEN NO-OP (SG1): a nightly firing that
does nothing while tonight's run is not recorded OK ("used_up", or "outside"
with a refused night or no night at all) exits NIGHT_NOT_OK (2), so the guard
job fails, the Actions list shows it red, and the workflow's guard-failed job
comments on (or opens) the failure issue with the headline. Any other no-op
("ran", "outside" after a good night, every pretip and afternoon no-op) exits 0.

PUBLISHED IS PART OF A NIGHT BEING DONE (12-23, bug hunt A7 and A8). The state is
committed before the hub is pushed, so a night whose publish failed, or whose
job was cut off at its time limit, used to read as done and stayed off the hub.
The marker also carries "ok_at" (when tonight's good run finished) and
"published" ({"run_id", "mode", "at"}: the run whose hub is on display, written
by scripts/night_state.py after every publish, whatever the mode). A night is
done when it ran OK and a hub has been published since (night_done); until then
the night's later firings retry it. A marker from before 12-23 has no "ok_at"
and reads as before.

Prints the decision and why. Exit 0 (or 2, above); when $GITHUB_OUTPUT is set
it also writes go=true|false there for the workflow.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parent.parent
PRETIP_LEAD = timedelta(minutes=45)
NIGHTLY_LAST_HOUR = 6          # league clock: the night's window always runs at least to 6:00 AM
NIGHTLY_LATEST_HOUR = 12       # ... and, for a late firing, at most to noon (11-07)
NIGHTLY_TIP_MARGIN = timedelta(minutes=60)   # ... and never past the day's first tip less this
NIGHTLY_MAX_ATTEMPTS = 4       # SG1: every firing of the night (cron-job.org's Nightly job: 00:01, 00:35,
                               # 01:01, 01:35; a test pins the two) retries a refused night (was 2: 12-21)
NIGHT_NOT_OK = 2               # SG1: the exit of a nightly no-op while tonight's run is not recorded OK
MARKER_REL = "output/nightly_last.json"
MODES = ("nightly", "pretip", "afternoon")


class GuardError(RuntimeError):
    """The guard cannot decide: a file or key is missing, or a tip time is."""


_CACHE = {}


def _read(base, rel: str) -> dict:
    """The JSON file, parsed; re-read whenever the file changes (keyed on its
    path, size and modification time), so one process can ask many times."""
    p = Path(base) / rel
    if not p.is_file():
        raise GuardError(f"{rel} is missing under {base}: the guard reads it")
    st = p.stat()
    key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    if key not in _CACHE:
        _CACHE[key] = json.loads(p.read_text(encoding="utf-8"))
    return _CACHE[key]


def _key(blob: dict, *path, where: str):
    node = blob
    for k in path:
        if not isinstance(node, dict) or k not in node or node[k] in (None, ""):
            raise GuardError(f"{where} does not specify {'.'.join(path)}: the guard will not guess it")
        node = node[k]
    return node


def league_zone(base=ROOT) -> ZoneInfo:
    """league_structure.time_zone (the same key modules/league_clock reads)."""
    name = str(_key(_read(base, "config/league_config.json"), "league_structure", "time_zone",
                    where="config/league_config.json"))
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as e:
        raise GuardError(f"time zone {name!r} cannot be loaded ({e}); on a machine with no "
                         "time-zone database install tzdata") from None


def window_days(base=ROOT) -> list:
    """Every fantasy week's first day (its Monday window), from SCHEDULE.json."""
    weeks = _read(base, "config/SCHEDULE.json").get("weeks")
    if not weeks:
        raise GuardError("config/SCHEDULE.json has no weeks")
    return sorted(date.fromisoformat(str(w["start_date"])[:10]) for w in weeks)


REFETCH_SUFFIX = ".refetched"      # modules/nba_schedule.REFETCH_SUFFIX (tests pin the two agree)


def schedule_file(base, state_dir=None) -> tuple:
    """(root, relative path) of the NBA schedule the run reads: the refetched
    copy (state, task 33: <nba_schedule_file stem>.refetched.json) when there
    is one -- in the state checkout first, then in the engine tree (where the
    overlay puts it on the runner and on a desk) -- else the engine's file.
    modules/nba_schedule.schedule_path's rule; this module cannot import it."""
    rel = str(_key(_read(base, "config/league_config.json"), "season", "nba_schedule_file",
                   where="config/league_config.json")).replace("\\", "/")
    p = Path(rel)
    if p.suffix != ".json":
        raise GuardError(f"season.nba_schedule_file {rel!r} is not a .json file")
    copy = (p.parent / f"{p.stem}{REFETCH_SUFFIX}.json").as_posix()
    for root in ([state_dir] if state_dir is not None else []) + [base]:
        if (Path(root) / copy).is_file():
            return Path(root), copy
    return Path(base), rel


def _games_on(base, day: date, state_dir=None) -> list:
    root, rel = schedule_file(base, state_dir)
    d = day.isoformat()
    return [g for g in _read(root, rel).get("games", []) if str(g.get("date", ""))[:10] == d]


def first_tip(base, day: date, tz: ZoneInfo = None, state_dir=None):
    """The day's first tip on the league clock, or None on a day with no games.
    Raises GuardError when any game that day has no tip time."""
    tz = tz or league_zone(base)
    games = _games_on(base, day, state_dir)
    missing = [f"{g.get('away')} @ {g.get('home')}" for g in games if not g.get("tip_utc")]
    if missing:
        raise GuardError(f"{day}: no tip time for {', '.join(missing)} -- the pre-tip window "
                         "cannot be placed. Refetch the schedule (python scripts/fetch_nba_schedule.py "
                         "--source bbref --tips-only)")
    tips = sorted(datetime.strptime(str(g["tip_utc"]), "%Y-%m-%dT%H:%M:%SZ")
                  .replace(tzinfo=timezone.utc).astimezone(tz) for g in games)
    return tips[0] if tips else None


def _aware(now_utc: datetime) -> datetime:
    if now_utc.tzinfo is None:
        raise ValueError("the guard needs an aware time")
    return now_utc


def read_marker(state_dir) -> dict:
    """The night's marker, or None when there is none yet. Raises GuardError
    on a malformed one: the guard never guesses whether tonight has run."""
    p = Path(state_dir) / MARKER_REL
    if not p.is_file():
        return None
    try:
        m = json.loads(p.read_text(encoding="utf-8"))
        day = date.fromisoformat(str(m["league_day"]))
        attempts, ok = m["attempts"], m["ok"]
    except (ValueError, KeyError, TypeError) as e:
        raise GuardError(f"{MARKER_REL} is malformed ({e}): fix or remove it") from None
    if not isinstance(attempts, int) or attempts < 1 or not isinstance(ok, bool):
        raise GuardError(f"{MARKER_REL} is malformed: attempts must be a positive int, ok a bool")
    return {**m, "league_day": day}


def hub_published(marker: dict) -> bool:
    """A hub was published after the marker's good run finished (any later run's hub holds that night)."""
    ok_at = marker.get("ok_at")
    if not ok_at:
        return True                              # a marker from before "ok_at"
    at = (marker.get("published") or {}).get("at")
    return bool(at) and datetime.fromisoformat(str(at)) >= datetime.fromisoformat(str(ok_at))


def night_done(marker: dict, day: date) -> bool:
    """`day`'s nightly ran OK and its hub is published."""
    return marker is not None and marker["league_day"] == day and marker["ok"] and hub_published(marker)


def night_cutoff(base, day: date, tz: ZoneInfo, state_dir=None) -> tuple:
    """(cutoff, why): the end of `day`'s nightly window on the league clock.

    GitHub's scheduler delays firings by hours and drops most of them (11-05,
    11-06: none, then one at 6:49 AM Pacific), so a late firing should still
    do the night's work while that is harmless: the window runs to the day's
    first tip less NIGHTLY_TIP_MARGIN (before the price lock), at most to
    NIGHTLY_LATEST_HOUR, and never ends before NIGHTLY_LAST_HOUR (the old
    fixed cutoff). A day with no games runs to NIGHTLY_LATEST_HOUR. If the
    first tip can't be placed (a game with no tip time), the old 6:00 cutoff
    applies and the reason says so: the nightly run is never refused for it."""
    base_cut = datetime.combine(day, datetime.min.time(), tzinfo=tz).replace(hour=NIGHTLY_LAST_HOUR)
    latest = base_cut.replace(hour=NIGHTLY_LATEST_HOUR)
    try:
        tip = first_tip(base, day, tz, state_dir)
    except GuardError as e:
        return base_cut, f"the first tip can't be placed ({e}); window to {base_cut:%H:%M}"
    if tip is None:
        return latest, f"no games today; window to {latest:%H:%M}"
    cut = max(base_cut, min(latest, tip - NIGHTLY_TIP_MARGIN))
    return cut, f"first tip {tip:%H:%M}; window to {cut:%H:%M}"


def _hm(iso) -> str:
    """HH:MM of a marker's ISO time on its own clock (the league's), or "" when it has none."""
    try:
        return datetime.fromisoformat(str(iso)).strftime("%H:%M")
    except (TypeError, ValueError):
        return ""


def _times(n: int) -> str:
    return "once" if n == 1 else "twice" if n == 2 else f"{n} times"


def nightly_verdict(now_utc: datetime, tz: ZoneInfo, marker: dict = None, cutoff: datetime = None,
                    cutoff_why: str = None) -> dict:
    """{"go", "why", "kind", "headline", "night_ok"} (module docstring, SG1); night_ok: tonight's run is
    recorded OK. Admitted when the
    league clock is in [00:00, cutoff) and tonight's run has not happened OK: no
    marker, a marker for an earlier league day, or a refused night with attempts
    left (fewer than NIGHTLY_MAX_ATTEMPTS). `cutoff` (night_cutoff) defaults to
    NIGHTLY_LAST_HOUR on the league clock."""
    now = _aware(now_utc).astimezone(tz)
    clock = f"league clock {now:%Y-%m-%d %H:%M %Z}"
    if cutoff is None:
        cutoff = now.replace(hour=NIGHTLY_LAST_HOUR, minute=0, second=0, microsecond=0)
    today = marker is not None and marker["league_day"] == now.date()
    done = night_done(marker, now.date())
    unpub = (f"ran OK at {_hm(marker.get('ok_at'))}, but its hub was never published"
             if today and marker["ok"] and not done else "")
    err = (marker or {}).get("error")
    last = f" (last: {str(err).splitlines()[0][:120]})" if today and err else ""
    if now >= cutoff.astimezone(tz):
        why = (f"{clock}: outside the night's window "
               f"(00:00-{cutoff.astimezone(tz):%H:%M}{'; ' + cutoff_why if cutoff_why else ''})")
        if done:
            head = f"No run: outside the night's window; tonight's nightly ran OK at {_hm(marker.get('finished_at'))}"
        elif unpub:
            head = f"No run: outside the night's window, and tonight's nightly {unpub}"
        elif today:
            head = (f"No run: outside the night's window, and tonight's nightly refused "
                    f"{_times(marker['attempts'])}{last}")
        else:
            head = "No run: outside the night's window, and tonight's nightly has not run"
        return {"go": False, "why": why, "kind": "outside", "headline": head, "night_ok": done}
    if marker is not None and marker["league_day"] > now.date():
        raise GuardError(f"{MARKER_REL} is for {marker['league_day']}, after today ({now.date()})")
    if marker is None or not today:
        why = f"{clock}: " + ("no night recorded yet" if marker is None else "tonight's run has not happened")
        return {"go": True, "why": why, "kind": "first", "headline": "Run: tonight's nightly", "night_ok": False}
    n = int(marker["attempts"])
    if unpub:
        if n >= NIGHTLY_MAX_ATTEMPTS:
            return {"go": False, "kind": "used_up", "night_ok": False,
                    "why": f"tonight's run {unpub}, attempts used up; waiting for a run by hand",
                    "headline": f"No run: tonight's nightly {unpub}, attempts used up; force a Nightly"}
        return {"go": True, "kind": "retry", "night_ok": False,
                "why": f"tonight's run {unpub} ({marker.get('run_id')}); attempt {n + 1} of {NIGHTLY_MAX_ATTEMPTS}",
                "headline": f"Run: tonight's nightly, attempt {n + 1} of {NIGHTLY_MAX_ATTEMPTS} ({unpub})"}
    if marker["ok"]:
        at = _hm(marker.get("finished_at"))
        return {"go": False, "why": f"tonight's run already happened ({marker.get('run_id')})", "kind": "ran",
                "headline": "No run: tonight's nightly already ran OK" + (f" at {at}" if at else ""), "night_ok": True}
    if n >= NIGHTLY_MAX_ATTEMPTS:
        return {"go": False, "kind": "used_up", "night_ok": False,
                "why": f"tonight's run failed {n} time(s), attempts used up; waiting for a run by hand",
                "headline": (f"No run: tonight's nightly refused {_times(n)}, attempts used up{last}; "
                             "force a Nightly once it's fixed")}
    return {"go": True, "kind": "retry", "night_ok": False,
            "why": f"tonight's run failed {_times(n)} ({marker.get('run_id')}); attempt {n + 1} of {NIGHTLY_MAX_ATTEMPTS}",
            "headline": (f"Run: tonight's nightly, attempt {n + 1} of {NIGHTLY_MAX_ATTEMPTS} (refused {_times(n)}"
                         + (f"; last: {str(err).splitlines()[0][:120]})" if err else ")"))}


def nightly_decision(now_utc: datetime, tz: ZoneInfo, marker: dict = None, cutoff: datetime = None,
                     cutoff_why: str = None) -> tuple:
    """(admitted, why): nightly_verdict's go and why."""
    v = nightly_verdict(now_utc, tz, marker, cutoff, cutoff_why)
    return v["go"], v["why"]


def night_not_ok(verdict: dict) -> bool:
    """SG1: a nightly no-op while tonight's run is not recorded OK (exit NIGHT_NOT_OK, red): attempts used up,
    or outside the window with a refused night or none."""
    return not verdict["go"] and not verdict["night_ok"]


def admits_nightly(now_utc: datetime, tz: ZoneInfo, marker: dict = None) -> bool:
    """nightly_decision's verdict alone."""
    return nightly_decision(now_utc, tz, marker)[0]


def pretip_window(base, day: date, tz: ZoneInfo = None, state_dir=None):
    """(start, end) = [first tip - 45 min, first tip) on a window day; None on
    any other day, or a window day with no games."""
    tz = tz or league_zone(base)
    if day not in window_days(base):
        return None
    tip = first_tip(base, day, tz, state_dir)
    return None if tip is None else (tip - PRETIP_LEAD, tip)


def admits_pretip(now_utc: datetime, base=ROOT, state_dir=None) -> tuple:
    """(admitted, why)."""
    tz = league_zone(base)
    now = _aware(now_utc).astimezone(tz)
    win = pretip_window(base, now.date(), tz, state_dir)
    if win is None:
        return False, f"{now.date()} is not a window day with games"
    start, end = win
    if start <= now < end:
        return True, (f"in the pre-tip window {start:%H:%M}-{end:%H:%M} {end:%Z} "
                      f"(first tip {end:%H:%M})")
    return False, f"outside the pre-tip window {start:%H:%M}-{end:%H:%M} {end:%Z}"


# =============================================================================
# step 3b: Monday polling and the afternoon tag check
# =============================================================================

WINDOW_CLOSE_BEFORE_LAST_TIP = timedelta(minutes=5)   # rule 4; modules/price_lock's (tests pin it)
CLOSING_ADMIT = timedelta(minutes=30)   # H52: the closing run's firings after the close (two at 15 min)
CLOSING_REL = "output/closing_line_week{week}.json"     # modules/closing_line.closing_path (tests pin it)
CLOSING_NONE_REL = "output/closing_none_week{week}.json"  # modules/closing_line.none_path


def live_cfg(base=ROOT) -> dict:
    """config live_refresh's guard keys, checked. Raises GuardError on a
    missing or malformed one: the guard never guesses a firing time."""
    blob = _read(base, "config/league_config.json")
    where = "config/league_config.json"
    firings = _key(blob, "live_refresh", "afternoon_firings", where=where)
    lead = _key(blob, "live_refresh", "afternoon_lead_minutes", where=where)
    tol = _key(blob, "live_refresh", "firing_tolerance_minutes", where=where)
    slots = _key(blob, "live_refresh", "monday_poll_slots", where=where)
    room = _key(blob, "live_refresh", "closing_room_minutes", where=where)
    sunday = _key(blob, "live_refresh", "sunday_check", where=where)
    last = _key(blob, "live_refresh", "last_check_minutes", where=where)
    days = _key(blob, "live_refresh", "afternoon_days", where=where)
    try:
        times = sorted(datetime.strptime(str(f), "%H:%M").time() for f in firings)
        lo, hi = (int(x) for x in lead)
        last_lo, last_hi = (int(x) for x in last)
        tol, slots, room = int(tol), sorted(int(x) for x in slots), int(room)
        sunday = datetime.strptime(str(sunday), "%H:%M").time()
        names = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
        if any(d not in names for d in days):
            raise ValueError(f"afternoon_days {days} are not day names {names}")
        weekdays = {names.index(d) for d in days}
    except (TypeError, ValueError) as e:
        raise GuardError(f"{where} live_refresh is malformed ({e})") from None
    if not times or len(times) > 3:
        raise GuardError(f"{where} live_refresh.afternoon_firings must hold 1 to 3 times")
    if not 0 < lo < hi or not 0 < tol < 15 or not slots or any(not 0 <= x < 60 for x in slots) \
            or not 0 <= room < 60:
        raise GuardError(f"{where} live_refresh: lead [{lo}, {hi}], tolerance {tol}, slots {slots} or "
                         f"closing room {room} out of range")
    if not 0 < last_lo < last_hi <= lo:
        raise GuardError(f"{where} live_refresh.last_check_minutes [{last_lo}, {last_hi}] must lie inside (0, {lo}]")
    return {"firings": times, "last_check": (timedelta(minutes=last_lo), timedelta(minutes=last_hi)), "lead": (timedelta(minutes=lo), timedelta(minutes=hi)),
            "tolerance": timedelta(minutes=tol), "slots": slots, "weekdays": weekdays,
            "closing_room": timedelta(minutes=room), "sunday": sunday}


def tip_times(base, day: date, tz: ZoneInfo = None, state_dir=None) -> list:
    """Every tip of the day on the league clock, ascending ([] with no games).
    Raises GuardError when a game that day has no tip time (first_tip's rule)."""
    tz = tz or league_zone(base)
    games = _games_on(base, day, state_dir)
    if not games:
        return []
    first_tip(base, day, tz, state_dir)                 # raises on a missing tip
    return sorted(datetime.strptime(str(g["tip_utc"]), "%Y-%m-%dT%H:%M:%SZ")
                  .replace(tzinfo=timezone.utc).astimezone(tz) for g in games)


def window_open(base, day: date, tz: ZoneInfo = None, state_dir=None):
    """(open from, closes at) for a window day with games: 12:01 AM to the
    last tip - 5 minutes (rule 4). None on any other day."""
    tz = tz or league_zone(base)
    if day not in window_days(base):
        return None
    tips = tip_times(base, day, tz, state_dir)
    if not tips:
        return None
    start = datetime.combine(day, datetime.min.time(), tzinfo=tz).replace(minute=1)
    return start, tips[-1] - WINDOW_CLOSE_BEFORE_LAST_TIP


def window_week(base, day: date):
    """The fantasy week whose window day is `day` (SCHEDULE.json), or None."""
    for w in _read(base, "config/SCHEDULE.json").get("weeks") or []:
        if str(w.get("start_date", ""))[:10] == day.isoformat():
            return int(w["week"])
    return None


def closing_settled(state_dir, week: int) -> str:
    """"priced", "none" or "": modules/closing_line.settled's rule, read from
    the state checkout (the guard job's sparse checkout carries both files)."""
    root = Path(state_dir)
    if (root / CLOSING_REL.format(week=int(week))).is_file():
        return "priced"
    if (root / CLOSING_NONE_REL.format(week=int(week))).is_file():
        return "none"
    return ""


def _slot(now: datetime, cfg: dict):
    """The poll slot minute this firing stands for, or None."""
    for s in cfg["slots"]:
        if 0 <= (now.minute - s) % 60 < cfg["tolerance"].seconds // 60:
            return s
    return None


def monday_decision(now_utc: datetime, base=ROOT, state_dir=None) -> tuple:
    """(kind, why): kind "pretip" (the pre-tip run), "poll" (ask scripts/
    monday_poll.py whether anything changed; refresh if so), "closing" (H52:
    price the week's closing line, the first firings after the close) or None
    (nothing to do)."""
    tz = league_zone(base)
    now = _aware(now_utc).astimezone(tz)
    ok, why = admits_pretip(now_utc, base, state_dir)
    if ok:
        return "pretip", why
    win = window_open(base, now.date(), tz, state_dir)
    if win is None:
        return None, why
    start, close = win
    if now >= close:
        week = window_week(base, now.date())
        got = closing_settled(state_dir if state_dir is not None else base, week)
        if got:
            return None, (f"{why}; the Monday window closed {close:%H:%M} {close:%Z}, and week {week}'s "
                          f"closing line is settled ({got})")
        if now < close + CLOSING_ADMIT:
            return "closing", (f"closing: the Monday window closed {close:%H:%M} {close:%Z}; week {week}'s "
                               f"closing line is not on file (admitted to "
                               f"{close + CLOSING_ADMIT:%H:%M})")
        return None, (f"{why}; the Monday window closed {close:%H:%M} {close:%Z}, and the closing run's "
                      f"firings ended at {close + CLOSING_ADMIT:%H:%M}: the 12:05 AM nightly prices "
                      f"week {week}'s closing line")
    if not start <= now:
        return None, f"{why}; the Monday window is closed ({start:%H:%M}-{close:%H:%M} {close:%Z})"
    cfg = live_cfg(base)
    slot = _slot(now, cfg)
    if slot is None:
        return None, (f"{why}; the window is open but {now:%H:%M} is not a poll slot "
                      f"(:{', :'.join(f'{s:02d}' for s in cfg['slots'])})")
    if close - now < cfg["closing_room"]:
        return None, (f"{why}; the Monday window closes at {close:%H:%M} {close:%Z}: the closing run is next, "
                      "and no refresh starts this close to it")
    return "poll", (f"poll: the Monday window is open ({start:%H:%M}-{close:%H:%M} {close:%Z}) and "
                    f"{now:%H:%M} is the :{slot:02d} slot")


def afternoon_plan(base, day: date, tz: ZoneInfo = None, state_dir=None) -> dict:
    """Which afternoon firing runs on `day`: {"day", "first_tip" (HH:MM or
    None), "firing" (HH:MM or None), "why"}. None on a window day (the pre-tip
    runs instead), a day with no games, and a day no firing covers -- that
    day is skipped, and the nightly run names it in its summary."""
    tz = tz or league_zone(base)
    cfg = live_cfg(base)
    names = ", ".join(t.strftime("%H:%M") for t in cfg["firings"])
    if day in window_days(base):
        return {"day": day.isoformat(), "first_tip": None, "firing": None,
                "why": f"{day:%a %m-%d} is a window day: Monday's pre-tip runs instead"}
    tip = first_tip(base, day, tz, state_dir)
    if tip is None:
        return {"day": day.isoformat(), "first_tip": None, "firing": None,
                "why": f"{day:%a %m-%d}: no games"}
    if day.weekday() not in cfg["weekdays"]:
        return {"day": day.isoformat(), "first_tip": tip.strftime("%H:%M"), "firing": None,
                "why": (f"{day:%a %m-%d}: SKIPPED -- first tip {tip:%H:%M}, and the afternoon job does "
                        f"not fire on {day:%A}s")}
    lo, hi = tip - cfg["lead"][1], tip - cfg["lead"][0]
    fits = [datetime.combine(day, t, tzinfo=tz) for t in cfg["firings"]]
    fits = [f for f in fits if lo <= f <= hi]
    if not fits:
        return {"day": day.isoformat(), "first_tip": tip.strftime("%H:%M"), "firing": None,
                "why": (f"{day:%a %m-%d}: SKIPPED -- first tip {tip:%H:%M}, and no firing ({names}) "
                        f"falls in {lo:%H:%M}-{hi:%H:%M}")}
    f = max(fits)
    return {"day": day.isoformat(), "first_tip": tip.strftime("%H:%M"), "firing": f.strftime("%H:%M"),
            "why": f"{day:%a %m-%d}: the {f:%H:%M} firing (first tip {tip:%H:%M})"}


def admits_afternoon(now_utc: datetime, base=ROOT, state_dir=None) -> tuple:
    """(admitted, why): this firing is today's afternoon firing (afternoon_plan)."""
    tz = league_zone(base)
    now = _aware(now_utc).astimezone(tz)
    cfg = live_cfg(base)
    slot = None
    for t in cfg["firings"]:
        f = datetime.combine(now.date(), t, tzinfo=tz)
        if timedelta(0) <= now - f < cfg["tolerance"]:
            slot = f
    if slot is None:
        return False, f"{now:%H:%M} is not one of the afternoon firings ({', '.join(t.strftime('%H:%M') for t in cfg['firings'])})"
    plan = afternoon_plan(base, now.date(), tz, state_dir)
    if plan["firing"] != slot.strftime("%H:%M"):
        return False, f"the {slot:%H:%M} firing does not run today -- {plan['why']}"
    return True, plan["why"]


def afternoon_decision(now_utc: datetime, base=ROOT, state_dir=None) -> tuple:
    """WR1: (kind, why) of one firing of the afternoon job: "afternoon" (the run 30-90 minutes before
    the day's first tip, admits_afternoon: it always refreshes), "poll" (any other firing on a day that
    is not a window day, and Sunday evening's: a refresh only on a change) or None (a window day, whose
    pre-tip job checks every 15 minutes; or no firing's time)."""
    ok, why = admits_afternoon(now_utc, base, state_dir)
    if ok:
        return "afternoon", why
    tz = league_zone(base)
    now = _aware(now_utc).astimezone(tz)
    day, cfg = now.date(), live_cfg(base)
    times = [*cfg["firings"], *([cfg["sunday"]] if day.weekday() == 6 else [])]
    slot = next((t for t in times
                 if timedelta(0) <= now - datetime.combine(day, t, tzinfo=tz) < cfg["tolerance"]), None)
    if day in window_days(base):
        return None, f"{day:%a %m-%d} is a window day: the pre-tip job checks every 15 minutes"
    if slot is None:
        # the last check before the day's odds lock (Nick, 12-27): only the firing about 15 minutes before
        # the first tip does anything, a check like the others (a refresh only on a change)
        tip = first_tip(base, day, tz, state_dir)
        lo, hi = cfg["last_check"]
        if tip is not None and tip - hi <= now <= tip - lo:
            return "poll", f"check: the last one before the {tip:%H:%M} first tip ({day:%a %m-%d})"
        return None, why
    name = "Sunday evening's" if day.weekday() == 6 and slot == cfg["sunday"] else f"the {slot:%H:%M}"
    return "poll", f"check: {name} firing ({day:%a %m-%d})"


def nightly_verdict_at(now_utc: datetime, base=ROOT, state_dir=None) -> dict:
    """nightly_verdict on the files: the night's cutoff and the marker (decide's nightly reading)."""
    tz = league_zone(base)
    cut, why = night_cutoff(base, _aware(now_utc).astimezone(tz).date(), tz, state_dir)
    return nightly_verdict(now_utc, tz, read_marker(state_dir if state_dir else base), cut, why)


def decide(mode: str, now_utc: datetime, base=ROOT, state_dir=None) -> tuple:
    if mode == "nightly":
        v = nightly_verdict_at(now_utc, base, state_dir)
        return v["go"], v["why"]
    if mode == "pretip":
        return admits_pretip(now_utc, base, state_dir)
    if mode == "afternoon":
        return admits_afternoon(now_utc, base, state_dir)
    raise ValueError(f"mode must be one of {MODES}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Does this scheduled firing run? (standard library only)")
    ap.add_argument("mode", choices=MODES)
    ap.add_argument("--base-path", default=str(ROOT))
    ap.add_argument("--state-dir", help="where output/nightly_last.json and the refetched schedule "
                                        "are (default: --base-path)")
    ap.add_argument("--now", help="an ISO instant with its offset (tests); default: now")
    a = ap.parse_args(argv)
    now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else datetime.now(timezone.utc)
    base, state = Path(a.base_path), Path(a.state_dir) if a.state_dir else None
    poll = closing = False
    verdict = None
    try:
        if a.mode == "pretip":
            kind, why = monday_decision(now, base, state)
            ok, poll, closing = kind == "pretip", kind == "poll", kind == "closing"
        elif a.mode == "nightly":
            verdict = nightly_verdict_at(now, base, state)
            ok, why = verdict["go"], verdict["why"]
        else:
            kind, why = afternoon_decision(now, base, state)
            ok, poll = kind == "afternoon", kind == "poll"
    except (GuardError, ValueError) as e:
        print(f"GUARD REFUSED ({a.mode}): {e}")
        return 1
    head = headline(a.mode, ok, poll, closing, why, verdict)
    print(f"{a.mode}: {'GO' if ok else 'POLL' if poll else 'CLOSING' if closing else 'nothing to do'} -- {why}")
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::notice title={'Run' if (ok or closing) else 'Check' if poll else 'No run'}::{_gh_escape(head)}")
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as f:
            f.write(f"### {head}\n\n{a.mode}: {why}\n")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"go={'true' if ok else 'false'}\n")
            f.write(f"poll={'true' if poll else 'false'}\n")
            if a.mode == "pretip":
                f.write(f"closing={'true' if closing else 'false'}\n")
    if verdict is not None and night_not_ok(verdict):
        print(head)                 # the last line: the workflow's guard-failed job quotes it
        return NIGHT_NOT_OK
    return 0


def headline(mode: str, ok: bool, poll: bool, closing: bool, why: str, verdict: dict = None) -> str:
    """SG1: the firing's one line, "Run: ..." or "No run: ...", for the run's page (the notice and the
    step summary): the nightly's from nightly_verdict, the other modes' from their decision."""
    if verdict is not None:
        return verdict["headline"]
    name = {"pretip": "Monday's pre-tip run", "afternoon": "the afternoon tag check"}.get(mode, mode)
    if closing:
        return f"Run: the closing line ({why})"
    if poll:
        return f"Check: has anything changed? ({why})"        # WR1: monday_poll.py then says Run or No run
    return f"Run: {name} ({why})" if ok else f"No run: {name} isn't due ({why})"


def _gh_escape(s: str) -> str:
    """A workflow command's message: %, CR and LF escaped (GitHub's rule)."""
    return str(s).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


if __name__ == "__main__":
    sys.exit(main())
