"""
title_odds_history.py -- every title-odds run, kept as history.

Nick, 10-30 (claude/SELF_RUNNING_DESIGN.md s.1 decision 4, s.4 step 6,
invariant 13): keep every title-odds run -- the Monday build's and, from step
1c, every nightly one -- for a "title odds over time" chart on the hub and as
an audit trail. Calibration scores only the Monday publications: nightly runs
are correlated guesses about one outcome per season and would swamp the
scored record. So this file is HISTORY, never a score:
  - nothing that scores probabilities reads it (modules/calibration_log and
    every reader of the curve; a source test pins it);
  - it is league state, kept in the private repo (config/STATE_MANIFEST.json).

output/title_odds_history.jsonl, one JSON object per line, APPEND-ONLY:
    run_id, produced_by, as_of (the league clock, when the run priced),
    week, engine {commit, dirty}, engine_key, seed, num_simulations,
    title_odds {manager: %}, and playoff_odds / cup_odds when the run
    computed them. From step 1c (modules/title_odds_run, the one path): kind
    ("nightly", "pretip", "closing" or "weekly_build"), expected_record
    {manager: [W, L, T]}, and playoff_odds as {manager: % champion}.
A row is never rewritten. A malformed existing file RAISES (naming the line);
it is never truncated or repaired here.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

HISTORY_FILE = Path("output") / "title_odds_history.jsonl"
REQUIRED = ("run_id", "produced_by", "as_of", "engine", "engine_key", "seed",
            "num_simulations", "title_odds")
OPTIONAL = ("week", "playoff_odds", "cup_odds", "kind", "expected_record")


class HistoryCorrupt(ValueError):
    """The history file holds a line that is not a valid row."""


def _check(row: dict, where: str) -> None:
    if not isinstance(row, dict):
        raise HistoryCorrupt(f"{where}: not a JSON object")
    missing = [k for k in REQUIRED if k not in row]
    if missing:
        raise HistoryCorrupt(f"{where}: missing {missing}")
    unknown = sorted(set(row) - set(REQUIRED) - set(OPTIONAL))
    if unknown:
        raise HistoryCorrupt(f"{where}: unknown field(s) {unknown}")
    odds = row["title_odds"]
    if not isinstance(odds, dict) or not odds or not all(
            isinstance(v, (int, float)) for v in odds.values()):
        raise HistoryCorrupt(f"{where}: title_odds must be {{manager: number}}")


def read(base_path=".") -> list:
    """Every row, in order. No file is no rows. Raises HistoryCorrupt on any
    malformed line, and on a file whose last line is unterminated (a write
    that was cut off): the file is evidence, never silently skipped."""
    path = Path(base_path) / HISTORY_FILE
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    if text and not text.endswith("\n"):
        raise HistoryCorrupt(f"{HISTORY_FILE}: the last line is unterminated (a cut-off write); "
                             "fix the file by hand -- it is never truncated here")
    rows = []
    for i, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise HistoryCorrupt(f"{HISTORY_FILE} line {i}: blank line")
        try:
            row = json.loads(line)
        except json.JSONDecodeError as e:
            raise HistoryCorrupt(f"{HISTORY_FILE} line {i}: not JSON ({e})") from None
        _check(row, f"{HISTORY_FILE} line {i}")
        rows.append(row)
    return rows


def week_end_days(base_path=".") -> dict:
    """{week: its last day, "YYYY-MM-DD"} from config/SCHEDULE.json; {} without the file."""
    path = Path(base_path) / "config" / "SCHEDULE.json"
    if not path.is_file():
        return {}
    return {int(w["week"]): str(w["end_date"])[:10]
            for w in json.loads(path.read_text(encoding="utf-8")).get("weeks", [])}


def week_rows(rows: list, key: str = "title_odds", ends: dict = None) -> dict:
    """{week: the row that stands for it}: THE ONE RULE for "the odds at the end of a week", which Home's
    sparkline, Team > Stats, Front office and the manager card all show (12-23, 12-24: they were two rules, and
    Garrett's week 8 read 57.5 and 64.1).

    The last run made for the week (its own "week", in file order: once the Monday build has run, the published
    number). Until that build the last such run is Sunday's, from before the week's last games: then the first run
    after the week's end stands in, which has them (at most 7 days on; ends: week_end_days)."""
    rows = [r for r in rows if r.get(key) and r.get("week") is not None]
    out = {int(r["week"]): r for r in rows}
    for w, r in out.items():
        end = (ends or {}).get(w)
        if end is None or str(r["as_of"])[:10] > end:
            continue
        after = [x for x in rows if str(x["as_of"])[:10] > end]
        if after:
            first = min(after, key=lambda x: str(x["as_of"]))
            if (date.fromisoformat(str(first["as_of"])[:10]) - date.fromisoformat(end)).days <= 7:
                out[w] = first
    return out


def append(base_path, row: dict) -> dict:
    """Append one row. Reads (and so validates) the whole file first; the
    file is only ever opened for appending."""
    _check(row, "the new row")
    existing = read(base_path)
    if any(r["run_id"] == row["run_id"] for r in existing):
        raise HistoryCorrupt(f"run {row['run_id']} is already in {HISTORY_FILE}: a row is "
                             "never rewritten or repeated")
    path = Path(base_path) / HISTORY_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def make_row(*, base_path, run_id: str, produced_by: str, seed: int, num_simulations: int,
             title_odds: dict, week=None, playoff_odds=None, cup_odds=None, as_of=None,
             kind: str = None, expected_record: dict = None) -> dict:
    """A row for one run, stamped with the engine (calibration_log's one
    definition) and the league clock."""
    from .calibration_log import engine_key, engine_version
    from .league_clock import league_now
    eng = engine_version(base_path)
    row = {
        "run_id": str(run_id), "produced_by": str(produced_by),
        "as_of": (as_of or league_now()).isoformat(timespec="seconds"),
        "engine": {"commit": eng["commit"], "dirty": eng["dirty"]},
        "engine_key": engine_key({"engine_commit": eng["commit"], "engine_dirty": eng["dirty"]}),
        "seed": int(seed), "num_simulations": int(num_simulations),
        "title_odds": {str(m): float(v) for m, v in title_odds.items()},
    }
    if week is not None:
        row["week"] = int(week)
    if playoff_odds:
        row["playoff_odds"] = playoff_odds
    if cup_odds:
        row["cup_odds"] = {str(m): float(v) for m, v in cup_odds.items()}
    if kind is not None:
        row["kind"] = str(kind)
    if expected_record is not None:
        row["expected_record"] = {str(m): [float(x) for x in v] for m, v in expected_record.items()}
    return row
