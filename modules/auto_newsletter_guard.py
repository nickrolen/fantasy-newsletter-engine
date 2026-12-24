"""
auto_newsletter_guard.py -- does this newsletter firing draft an issue? (AN1 s.5)

STANDARD LIBRARY ONLY, like scripts/run_guard.py, whose functions it calls (one
definition of the window and the closing line): the workflow's guard job runs
it on the runner's own Python with a sparse checkout, so an idle firing costs
seconds. It is loaded by its path (scripts/auto_newsletter.py guard), never
through the modules package.

A firing DRAFTS week N when, on the league clock:
  - the day is a window day (a fantasy week W's first day) and its window has
    closed (the last tip - 5 minutes; run_guard.window_open), or it is the
    morning after one (before noon: the closing line's 12:05 AM fallback);
  - week W's closing line is on file (run_guard.closing_settled == "priced");
  - N = W - 1 is not archived (output/hub_archive/index.json), has no AN1
    record (output/auto_newsletter_weekN.json) and no hand-made draft
    (assets/WEEKN_DRAFT.md).
The season's LAST issue has no window after it and no line to print (week 24
doesn't exist): it goes on the day after its last day, once that night's run has
banked it (last_issue).
A week with a record never drafts again on a firing: a failed run waits for
Nick's dispatch with retry (state "failed" only), so no firing spends twice.
"settled: none" (the week has no closing line at all) is a REFUSAL: it opens one
issue, because Step 6 can't print a line it doesn't have (WEEKLY_WORKFLOW's
--own-line case is Nick's).

Nick's dispatch may name the week (`week`) and `retry`; or `preview_week`: a
past week drafted read-only for him to read (no window, no record needed); or
`season_log_weeks` (AN2): the season log's backfill for those weeks' published
issues ("1-7", or one week "8"), mode "season_log", no window needed; or
`missed_week` with `week` (AN3): issue N, never made on its own Monday, drafted
days later (decide_missed says when). cron-job.org's firings never set it.
"""

from __future__ import annotations

import importlib.util
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

MORNING_AFTER_HOUR = 12


def _run_guard(base):
    spec = importlib.util.spec_from_file_location("an1_run_guard", str(Path(base) / "scripts" / "run_guard.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def week_state(state_dir, week: int) -> dict:
    """{"archived", "record", "hand_draft"} for issue `week` in the state checkout."""
    root = Path(state_dir)
    idx = root / "output" / "hub_archive" / "index.json"
    archived = False
    if idx.is_file():
        archived = any(int(i.get("week", -1)) == int(week)
                       for i in json.loads(idx.read_text(encoding="utf-8")).get("issues") or [])
    rec_p = root / "output" / f"auto_newsletter_week{int(week)}.json"
    rec = json.loads(rec_p.read_text(encoding="utf-8")).get("state") if rec_p.is_file() else None
    hand = (root / "assets" / f"WEEK{int(week)}_DRAFT.md").is_file() and rec is None
    return {"archived": archived, "record": rec, "hand_draft": hand}


def season_log_spec(spec: str) -> str:
    """AN2's backfill weeks, checked: "1-7" or "8" (first <= last, from 1).
    Anything else raises ValueError. Standard library only, like the rest."""
    m = re.fullmatch(r"(\d{1,2})(?:-(\d{1,2}))?", str(spec or "").strip())
    if not m or int(m.group(1)) < 1 or (m.group(2) and int(m.group(2)) < int(m.group(1))):
        raise ValueError(f"season_log_weeks {spec!r}: one week (8) or a range (1-7)")
    return m.group(0)


def window_drafting(base, state_dir, now, tz, rg) -> tuple:
    """(the issue the window just closed drafts, when its drafting hours end)
    while the league clock is in them: from a window day's close to
    MORNING_AFTER_HOUR the next day. (None, None) outside them."""
    for day in (now.date(), now.date() - timedelta(days=1)):
        win = rg.window_open(base, day, tz, state_dir)
        if win is None:
            continue
        ends = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=tz) \
            .replace(hour=MORNING_AFTER_HOUR)
        if win[1] <= now < ends:
            return rg.window_week(base, day) - 1, ends
    return None, None


def drafted(state_dir, n: int, retry: bool) -> str:
    """Why issue `n` isn't drafted again ("" when it can be)."""
    st = week_state(state_dir, n)
    if st["archived"]:
        return f"issue {n} is archived"
    if st["hand_draft"]:
        return f"assets/WEEK{n}_DRAFT.md exists with no AN1 record: Nick is building it by hand"
    # retry: a failed run, or one that died mid-run (its record still says drafting)
    if st["record"] is not None and not (retry and st["record"] in ("failed", "drafting")):
        return (f"issue {n} already has an AN1 run ({st['record']})"
                + ("; Nick retries a failed one by dispatch with retry ticked" if st["record"] == "failed" else ""))
    return ""


def last_week(base, rg) -> tuple:
    """(the schedule's last week, the day after it ends)."""
    w = max(rg._read(base, "config/SCHEDULE.json").get("weeks") or [], key=lambda x: int(x["week"]))
    return int(w["week"]), datetime.fromisoformat(str(w["end_date"])[:10]).date() + timedelta(days=1)


def last_issue(base, state_dir, now, rg, *, week: int = None, retry: bool = False):
    """decide()'s answer for the season's last issue, or None when this isn't its
    time. No window follows it, so it waits for the last night instead: the
    nightly of the day after (or a later one) ran OK. A firing drafts it that day
    or the next morning, as after a window; Nick may ask for it by number later."""
    n, day = last_week(base, rg)
    if now.date() < day or (week is not None and int(week) != n):
        return None
    ends = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=now.tzinfo).replace(
        hour=MORNING_AFTER_HOUR)
    if week is None and now >= ends:
        return None
    m = rg.read_marker(state_dir)
    if m is None or m["league_day"] < day or not m["ok"]:
        return {"go": False, "week": n, "mode": "draft", "refuse": "",
                "why": f"issue {n} is the season's last: it waits for {day:%a %m-%d}'s nightly, which banks the last "
                       "night's games: nothing yet"}
    why = drafted(state_dir, n, retry)
    if why:
        return {"go": False, "week": n, "mode": "draft", "refuse": "", "why": why}
    return {"go": True, "week": n, "mode": "draft", "refuse": "",
            "why": f"the season's last issue: week {n} is over and its last night is banked; no window or closing "
                   "line follows it"}


def decide_missed(now_utc: datetime, base, state_dir, *, week: int, retry: bool = False) -> dict:
    """AN3: does Nick's dispatch draft missed issue `week` (N)? decide()'s dict,
    plus "missed": True when it goes (mode "draft": the same run). It goes when:
      1. week N+1's window has closed, and N isn't the issue that window drafts
         now (that is the normal run);
      2. week N+1's closing line is on file;
      3. issue N isn't archived, has no hand draft, and no AN1 record (or a
         failed or drafting one, with retry);
      4. issues 1 to N-1 are archived: a missed week goes in order;
      5. the clock isn't between a window's close and noon the next day, when
         that window's own issue has the queue.
    Nick asked for it by name, so every "no" is a REFUSAL that says what to do."""
    n = int(week)

    def no(reason):
        return {"go": False, "week": n, "mode": "draft", "refuse": f"missed week {n}: {reason}",
                "why": f"missed week {n} refused"}
    rg = _run_guard(base)
    tz = rg.league_zone(base)
    now = now_utc.astimezone(tz)
    nxt = n + 1
    day = next((d for d in rg.window_days(base) if rg.window_week(base, d) == nxt), None)
    last, over = last_week(base, rg)
    if n == last and now.date() >= over:
        return no(f"it's the season's last issue, which waits for no window. Run it the normal way: week {n}, "
                  "missed_week not ticked.")
    if n < 1 or day is None:
        return no(f"week {nxt if n >= 1 else n} is not in config/SCHEDULE.json. Check the week number.")
    win = rg.window_open(base, day, tz, state_dir)
    if win is None:
        return no(f"week {nxt} opens {day}, a day with no NBA games: it has no window and no closing line. "
                  "Build the issue by hand.")
    close = win[1]
    if now < close:
        return no(f"it isn't missed yet. Week {nxt}'s window closes {close:%a %b} {close.day} {close:%H:%M} {close:%Z}, "
                  f"and the automatic draft makes issue {n} after that.")
    own, ends = window_drafting(base, state_dir, now, tz, rg)
    if own == n:
        return no(f"it's the issue the window that just closed drafts. Run it the normal way: week {n}, "
                  "missed_week not ticked.")
    if own is not None:
        return no(f"the window's own issue ({own}) is being drafted; ask again after {ends:%a} {ends:%H:%M} {ends:%Z}.")
    settled = rg.closing_settled(state_dir, nxt)
    if settled == "":
        return no(f"week {nxt}'s closing line isn't on file (output/closing_line_week{nxt}.json). The nightly "
                  "prices a late one: check its last run, then ask again.")
    if settled == "none":
        return no(f"week {nxt} has no closing line (output/closing_none_week{nxt}.json): Step 6 can't print issue "
                  f"{n}'s Betting Lines. Build it by hand (Step 6 --own-line).")
    st = week_state(state_dir, n)
    if st["archived"]:
        return no(f"issue {n} is published already (it's in the archive): nothing is missed.")
    if st["hand_draft"]:
        return no(f"assets/WEEK{n}_DRAFT.md exists with no AN1 record: it's being built by hand. Finish it, or "
                  "delete the draft and push, then ask again.")
    if st["record"] in ("failed", "drafting") and not retry:
        return no(f"its last automatic run stopped ({st['record']}). Ask again with retry ticked as well.")
    if st["record"] is not None and st["record"] not in ("failed", "drafting"):
        return no(f"it already has an automatic draft ({st['record']})"
                  + (": comment approve, revise: or stop on its issue." if st["record"] == "awaiting_approval"
                     else "."))
    gap = [w for w in range(1, n) if not week_state(state_dir, w)["archived"]]
    if gap:
        return no(f"issue{'s' if len(gap) > 1 else ''} {', '.join(map(str, gap))} "
                  f"{'are' if len(gap) > 1 else 'is'}n't published, and missed weeks go in order: do week {gap[0]} "
                  "first.")
    return {"go": True, "week": n, "mode": "draft", "refuse": "", "missed": True,
            "why": f"missed week {n}, asked for by Nick: week {nxt}'s window closed {close:%a %b} {close.day} "
                   f"{close:%H:%M} {close:%Z}; its closing line is on file; issue {n} "
                   + ("is retried" if st["record"] else "is not drafted")}


def decide(now_utc: datetime, base, state_dir, *, week: int = None, retry: bool = False,
           preview_week: int = None, season_log_weeks: str = None, missed_week: bool = False) -> dict:
    """{"go": bool, "week": N or None (the backfill: its weeks, "1-7"), "mode":
    "draft"|"preview"|"season_log", "refuse": reason or "", "why": str}; a missed
    week that goes adds "missed": True (decide_missed)."""
    if missed_week:
        if week is None or preview_week is not None or season_log_weeks is not None:
            raise ValueError("missed_week goes with week, and never with preview_week or season_log_weeks")
        return decide_missed(now_utc, base, state_dir, week=int(week), retry=retry)
    if season_log_weeks is not None:
        if week is not None or preview_week is not None:
            raise ValueError("season_log_weeks goes alone (not with week or preview_week)")
        spec = season_log_spec(season_log_weeks)
        return {"go": True, "week": spec, "mode": "season_log", "refuse": "",
                "why": f"Nick's season-log backfill for weeks {spec} (no window needed)"}
    if preview_week is not None:
        return {"go": True, "week": int(preview_week), "mode": "preview", "refuse": "",
                "why": f"Nick's preview of week {preview_week} (read-only: no window needed)"}
    rg = _run_guard(base)
    tz = rg.league_zone(base)
    now = now_utc.astimezone(tz)
    days = [now.date()]
    if now.hour < MORNING_AFTER_HOUR:
        days.append(now.date() - timedelta(days=1))
    for day in days:
        win = rg.window_open(base, day, tz, state_dir)
        if win is None:
            continue
        _start, close = win
        if now < close:
            return {"go": False, "week": None, "mode": "draft", "refuse": "",
                    "why": f"the Monday window closes {close:%H:%M} {close:%Z}: nothing yet"}
        w = rg.window_week(base, day)
        n = w - 1
        if week is not None and int(week) != n:
            return {"go": False, "week": None, "mode": "draft",
                    "refuse": f"week {week} was asked for, but the window just closed is week {w}'s: "
                              f"its issue is {n}", "why": "the wrong week"}
        if n < 1:
            return {"go": False, "week": None, "mode": "draft", "refuse": "", "why": "week 1's window: no issue"}
        settled = rg.closing_settled(state_dir, w)
        if settled == "":
            return {"go": False, "week": n, "mode": "draft", "refuse": "",
                    "why": f"week {w}'s closing line isn't on file yet: nothing yet"}
        if settled == "none":
            return {"go": False, "week": n, "mode": "draft",
                    "refuse": f"week {w} has no closing line (output/closing_none_week{w}.json): Step 6 can't "
                              f"print issue {n}'s Betting Lines. Build it by hand (Step 6 --own-line).",
                    "why": "no closing line"}
        why = drafted(state_dir, n, retry)
        if why:
            return {"go": False, "week": n, "mode": "draft", "refuse": "", "why": why}
        st = week_state(state_dir, n)
        return {"go": True, "week": n, "mode": "draft", "refuse": "",
                "why": f"the window closed {close:%H:%M} {close:%Z}; week {w}'s closing line is on file; "
                       f"issue {n} " + ("is retried" if st["record"] else "is not drafted")}
    last = last_issue(base, state_dir, now, rg, week=week, retry=retry)
    if last is not None:
        return last
    return {"go": False, "week": None, "mode": "draft",
            "refuse": (f"week {week} was asked for, but today isn't a window day (or the morning after one)"
                       if week is not None else ""),
            "why": "not a window day, nor the morning after one"}
