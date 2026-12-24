"""
claim_time.py -- WHEN a group-chat entry was made, and the league as it stood then
(FX1, 12-23; bug hunt A4 and A9). Both doors use it: Nick's phone entries
(scripts/apply_entry.py) and the hub GM's receipts (modules/gm_moves.py).

  world_at     A claim posted at 11:58 PM on a Sunday can reach its run a minute
               after midnight, before the night's sync has written the new week's
               data/IL_SLOTS.json. roster_plan refuses last week's file, rightly
               for anything made today; the claim was made while that file was
               current, so it is checked against the files as at its own time.
               Everything else (is its window still open?) is judged now.
  counts_from  A claim refused because Monday's window was open, then edited after
               it closed, counts from the edit: at its first time it could only be
               refused again. Any other correction keeps the first time (the
               claim's place in line).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path


def world_at(base_path, at: datetime, now: datetime):
    """move_ledger.World for an entry made at `at` and applied at `now` (both on
    the league clock): the league folder's files, the IL slots' week judged on
    `at`'s day, the clock `now`. Raises as World.from_base does: a file older
    than the claim's own week is still refused."""
    from . import move_ledger as ml
    world = ml.World.from_base(base_path, now=min(at, now))
    world.now = now
    return world


def window_open_at(base_path, at: datetime) -> bool:
    """Was a Monday window open at `at`? (12:01 AM to the last tip - 5 minutes: rule 4.)"""
    from . import price_lock
    from .data_loader import load_nba_schedule, load_schedule
    from .league_clock import league_tz
    from .move_ledger import WINDOW_OPENS
    from .nba_schedule import schedule_path
    base, at = Path(base_path), at.astimezone(league_tz())
    weeks = load_schedule(base / "config" / "SCHEDULE.json").get("weeks", [])
    if at.date().isoformat() not in {str(w["start_date"])[:10] for w in weeks}:
        return False
    if at < datetime.combine(at.date(), WINDOW_OPENS, tzinfo=league_tz()):
        return False
    return at < price_lock.window_close(at.date(), load_nba_schedule(schedule_path(base)))


def counts_from(base_path, text: str, created: datetime, edited: datetime = None) -> datetime:
    """The time a ledger entry's title counts from: `created`, or `edited` (the
    edit that is being applied) for a claim first posted while the window was
    open. Only an entry with an add is refused for the open window, so only one
    moves."""
    from . import move_ledger as ml
    from .data_loader import MANAGERS
    if edited is None or edited <= created:
        return created
    parsed = ml.parse(text, list(MANAGERS))
    if parsed["kind"] != "move" or not ml.entry_adds(parsed) or not window_open_at(base_path, created):
        return created
    return edited
