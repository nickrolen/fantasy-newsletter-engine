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
A week with a record never drafts again on a firing: a failed run waits for
Nick's dispatch with retry (state "failed" only), so no firing spends twice.
"settled: none" (the week has no closing line at all) is a REFUSAL: it opens one
issue, because Step 6 can't print a line it doesn't have (WEEKLY_WORKFLOW's
--own-line case is Nick's).

Nick's dispatch may name the week (`week`) and `retry`; or `preview_week`: a
past week drafted read-only for him to read (no window, no record needed); or
`season_log_weeks` (AN2): the season log's backfill for those weeks' published
issues ("1-7", or one week "8"), mode "season_log", no window needed.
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


def decide(now_utc: datetime, base, state_dir, *, week: int = None, retry: bool = False,
           preview_week: int = None, season_log_weeks: str = None) -> dict:
    """{"go": bool, "week": N or None (the backfill: its weeks, "1-7"), "mode":
    "draft"|"preview"|"season_log", "refuse": reason or "", "why": str}."""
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
        st = week_state(state_dir, n)
        if st["archived"]:
            return {"go": False, "week": n, "mode": "draft", "refuse": "", "why": f"issue {n} is archived"}
        if st["hand_draft"]:
            return {"go": False, "week": n, "mode": "draft", "refuse": "",
                    "why": f"assets/WEEK{n}_DRAFT.md exists with no AN1 record: Nick is building it by hand"}
        # retry: a failed run, or one that died mid-run (its record still says drafting)
        if st["record"] is not None and not (retry and st["record"] in ("failed", "drafting")):
            return {"go": False, "week": n, "mode": "draft", "refuse": "",
                    "why": f"issue {n} already has an AN1 run ({st['record']})"
                           + ("; Nick retries a failed one by dispatch with retry ticked"
                              if st["record"] == "failed" else "")}
        return {"go": True, "week": n, "mode": "draft", "refuse": "",
                "why": f"the window closed {close:%H:%M} {close:%Z}; week {w}'s closing line is on file; "
                       f"issue {n} " + ("is retried" if st["record"] else "is not drafted")}
    return {"go": False, "week": None, "mode": "draft",
            "refuse": (f"week {week} was asked for, but today isn't a window day (or the morning after one)"
                       if week is not None else ""),
            "why": "not a window day, nor the morning after one"}
