"""
calibration_log.py -- E1: every line the newsletter publishes, logged at
publish time, settled when the week closes, and scored by engine version.

WHY NOT backtest_extract
------------------------
scripts/backtest_extract.py is RETROSPECTIVE: it parses published newsletter
HTML to recover lines that went out, because for 2025-26 the HTML is the only
immutable record (output/*.json gets overwritten by re-runs). It produced the
12 lines and the -120.8 level bias in data/backtest/.

This is the forward-looking twin. A line is logged as it is published, with
everything needed to reproduce and settle it, so the curve builds itself week
by week and nobody parses HTML again.

THE FIELD THAT MATTERS MOST: WHICH ENGINE PRODUCED THE LINE
-----------------------------------------------------------
The -120.8 baseline was measured on an engine that no longer exists.
output/live_lines_week1.json, generated 2026-10-20, still carries the caveat
"the 10% injury discount applies to the simulated remainder only" -- a
mechanism deleted on 10-21. In three days the betting path also gained
positional lineups, a baseline injury hazard, a new tag vocabulary and a
frozen durability prior, and the same week-1 matchup moved from +27 to +22 on
the spread and 3030 to 2830 on the total.

So a curve that pools lines from both sides of that is not a measurement of
anything. Every record carries its ENGINE VERSION (the git commit, plus
whether the tree was dirty) alongside the seed, the state hash and the as-of
timestamp, and `curve()` groups by engine version. Pooling across versions
takes an explicit mix_versions=True -- the mistake is impossible, not
discouraged, because this is the project's defining defect aimed at the one
artifact whose whole purpose is to stay true.

APPEND-ONLY
-----------
A line is never rewritten. A line re-issued mid-week by a B2 refresh
(scripts/refresh_lines.py) is a NEW record with its own as-of timestamp, so
the log says what was on the page when. The ONE field group that fills in
later is settlement, once and never again: re-running the same build appends
nothing (same line key -- see IDENTITY), and a settled line that disagrees with RECORDS.json
RAISES rather than being quietly corrected -- that disagreement means the log
and the records disagree about what happened.

ONE OUTCOME, ONE OBSERVATION (HANDOFF_CURVE_GROUPING, Nick 10-28)
----------------------------------------------------------------
The record's identity is the line key, which covers the whole week's inputs
including the as-of date, so every midnight refresh appends a record per
matchup, and a change to one manager re-logs both matchups. A seven-day week
ends with ~14 records describing two outcomes (28 in a 14-day week). They are
all kept -- they are the record of what was published and when -- but the
curve scores ONE line per (season, week, matchup) within each group: the one
with the latest as_of, ties going to the later-appended record. Pooled as
independent, the duplicates shrink the standard error by about the square
root of the duplication and the curve claims confidence it has not got.

A GROUP IS ENGINE x SOURCE (Nick 10-28), in the pooled-versions mode too. A
weekly-build line and a live-refresh line on the same matchup-week share one
outcome, so they cannot sit in one pool either: each product gets its own
curve -- the weekly build's is the newsletter's line, the live refresh's is
the live page's. Two engines on the same week stay apart as well: that is the
comparison the engine split exists to make.

THE METRICS ARE NOT HERE
------------------------
Every statistic comes from modules/backtest_metrics.py -- score_error_stats,
margin_error_stats, standardized_residuals, dispersion_ratio, implied_sigma,
brier_score, log_loss, brier_skill_score, hit_rate. There is no second
implementation of any of them in this module, and a test asserts it.

WHAT THIS IS NOT
----------------
All four managers see these lines, so a systematic bias gets arbitraged. The
statistical curve is one signal; who actually bets which side is the other,
and that is D2's ledger, not this. This is instrumentation: it reports to the
build's console, never into the newsletter, which has its own voice rules.
"""

from __future__ import annotations

import json
import subprocess
from datetime import date, datetime
from pathlib import Path
from typing import Iterable, Optional, Sequence

from . import backtest_metrics as bm
from .data_loader import CURRENT_SEASON, atomic_write_json

# WORK_BREAKDOWN.md says config/PUBLISHED_LINES.json. Overridden on purpose:
# config/ holds settings the code reads, not a growing append-only log, and
# tests/test_start_new_season.py::test_config_dir_has_no_unclassified_files
# requires every file there to be classified per-season or cross-season. This
# sits beside the retrospective data instead.
LOG_RELPATH = Path("data") / "calibration" / "published_lines.json"
SCHEMA = 1

# The source that produced a record, for reading the log by eye.
WEEKLY_BUILD = "weekly_build"          # generate_stats_report, the pre-week line
LIVE_REFRESH = "live_refresh"          # refresh_lines, a mid-week re-issue
CLOSING = "closing"                    # the closing line: priced once at the Monday window's
                                       # close (modules/closing_line, step 1c)

# WHAT IS SCORED (Nick, 10-30; design s.1 decision 4, step 1a): only Monday's
# published lines. A live re-price is HISTORY: it is still recorded (the hub's
# line chart wants it), but no curve scores it. Scoring it would score the
# LAST re-price of each week -- a near-certain line on Sunday -- and from the
# nightly run there would be dozens of them a week. curve() scores
# SCORED_SOURCES only and lists every other source under "history", counted,
# labelled, never scored. tests/test_calibration_log.py pins it.
#
# THE CLOSING LINE IS THE OFFICIAL LINE (Nick, 11-03; step 1c): it is scored
# and it is the HEADLINE wherever calibration is shown. The Monday-morning
# newsletter line (WEEKLY_BUILD) stays scored too, as its own group beside
# it. The two are never pooled (a group is engine x source).
SCORED_SOURCES = (CLOSING, WEEKLY_BUILD)
HEADLINE_SOURCE = CLOSING

# What makes two records the same published line: the LINE KEY, which is
# week_state.line_cache_key -- the same answer B3's refresh service uses to
# decide that nothing changed, over the played state, the tags, the
# projections used, the governing INJURY_OVERRIDES entries, the schedule, the
# assumptions, the seed, the simulation count and the engine. One definition:
# if the cache says the line is unchanged, the log does not append.
#
# It used to be a parallel tuple ending in `as_of`, and as_of is a wall-clock
# timestamp to the second -- so "idempotent" held only for a rerun inside the
# same second (two minutes apart on 2026-10-23: both kept), while the tuple
# could not see a tag or an override at all. Dropping as_of or truncating it to
# the day would have fixed the first and kept the second: a tag change the same
# day, same state and seed, would have been skipped as a duplicate.
#
# A dirty or unknown engine's key cannot vouch for the code (two uncommitted
# simulators share it), so for those records the published numbers join the
# identity: the same inputs and the same numbers are one record; different
# numbers from the "same" engine are two.
IDENTITY = ("season", "week", "matchup_id", "source", "line_key")
PUBLISHED = ("spread_a", "total", "moneyline_a", "moneyline_b", "win_prob_a", "win_prob_b",
             "projected_a", "projected_b", "banked_a", "banked_b")
# Records written before 2026-10-28 carry no line_key; they keep the old tuple.
LEGACY_IDENTITY = ("season", "week", "matchup_id", "engine_commit", "engine_dirty",
                   "seed", "num_simulations", "state_hash", "as_of", "source")

SETTLEMENT = ("actual_a", "actual_b", "actual_source", "settled_at")


class CalibrationConflict(RuntimeError):
    """The log and RECORDS.json disagree about what happened."""


class EngineVersionMix(ValueError):
    """Asked to pool lines from different engines without saying so."""


# =============================================================================
# a weekly build published after its week's first tip (5g s.2b, 11-25)
# =============================================================================
#
# On 11-24 Step 6 ran after week 6 had begun, and the week-5 issue's two lines
# went into this log stamped Tuesday: priced from the end of week 5, published
# after week 6's first tip. They are not pre-week lines. From 5g a weekly-build
# record carries AFTER_FIRST_TIP (true when its as_of, or its published_at at
# Step 9, is at or after the week's first tip; the stored tip times, the same
# source as price_lock). The curve leaves every such record out and says how
# many. Records written before 5g carry no mark; the curve applies the same
# rule to them by their as_of (source weekly_build). The log is never edited.
#
# THE STAMPS: before 5g the weekly build wrote as_of and published_at as NAIVE
# local times on Nick's machine (2026-11-24T16:42:36 is Phoenix: the history
# row of the same build reads 15:43 Pacific). From 5g they are written on the
# league clock with the offset. as_of_instant reads both: aware as written,
# naive as LEGACY_NAIVE_TZ.
AFTER_FIRST_TIP = "published_after_first_tip"
LEGACY_NAIVE_TZ = "America/Phoenix"


def as_of_instant(raw, what: str = "as_of") -> datetime:
    """A record's as_of or published_at as an aware time: one with an offset
    as written; a naive one (a weekly build's stamp before 5g) in
    LEGACY_NAIVE_TZ. A bare date or anything else raises CalibrationConflict."""
    from zoneinfo import ZoneInfo
    text = str(raw or "")
    if len(text) <= 10:
        raise CalibrationConflict(f"{what} {raw!r} is not a time: whether it is after the week's "
                                  "first tip cannot be told")
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        raise CalibrationConflict(f"{what} {raw!r} is not an ISO time") from None
    if when.tzinfo is None:
        when = when.replace(tzinfo=ZoneInfo(LEGACY_NAIVE_TZ))
    return when


def week_first_tip(week: int, schedule: dict, nba_schedule) -> datetime:
    """Week `week`'s first tip: price_lock.first_tip on its first day (SCHEDULE.json
    weeks; the NBA schedule's stored tip times). Raises CalibrationConflict when
    the week is not in the schedule or its first day has no games."""
    from . import price_lock
    entry = next((w for w in (schedule or {}).get("weeks", []) if int(w["week"]) == int(week)), None)
    if entry is None:
        raise CalibrationConflict(f"week {week} is not in config/SCHEDULE.json: its first tip is unknown")
    day = date.fromisoformat(str(entry["start_date"])[:10])
    tip = price_lock.first_tip(day, nba_schedule)
    if tip is None:
        raise CalibrationConflict(f"week {week} opens {day}, a day with no NBA games: no first tip")
    return tip


def tip_resolver(base_path="."):
    """first_tip(season, week) for the curve, from base_path's SCHEDULE.json and
    NBA schedule, read once and only when needed. The current season only:
    another season's tips are not on file, and that raises."""
    cache: dict = {}

    def first_tip(season, week):
        if str(season) != str(CURRENT_SEASON):
            raise CalibrationConflict(f"a {season} weekly-build record: only {CURRENT_SEASON}'s tip "
                                      "times are on file, so whether it was published after its "
                                      "week's first tip cannot be told")
        if "sched" not in cache:
            from .data_loader import load_nba_schedule
            from .nba_schedule import schedule_path
            base = Path(base_path)
            cache["sched"] = json.loads((base / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))
            cache["nba"] = load_nba_schedule(schedule_path(base))
        return week_first_tip(int(week), cache["sched"], cache["nba"])
    return first_tip


def is_after_first_tip(record: dict, first_tip) -> bool:
    """A weekly-build record published after its week's first tip: its mark
    when it carries one (5g on); else, for a record from before the mark, its
    as_of at or after the tip. Any other source: False (the rule is about the
    weekly build; live re-prices are history and the closing line is priced at
    the close by design). first_tip: callable(season, week) -> aware time."""
    if str(record.get("source")) != WEEKLY_BUILD:
        return False
    if AFTER_FIRST_TIP in record:
        return bool(record[AFTER_FIRST_TIP])
    return as_of_instant(record.get("as_of")) >= first_tip(record.get("season"), int(record["week"]))


# =============================================================================
# the engine that produced a line
# =============================================================================

_ENGINE_VERSION: dict = {}


# WHAT "THE ENGINE" IS -- the paths whose changes change the simulator.
# Dirtiness is checked against these and nothing else (HANDOFF_ENGINE_KEY_SCOPE
# 2026-10-23). The whole tree was wrong in both directions of the build:
#   - a refresh writes output/live_lines_weekN*.json and
#     data/calibration/published_lines.json -- its OWN outputs -- so the render
#     that follows read "<commit>-dirty" and refused the payload just priced;
#   - the weekly workflow writes into config/ every week (fetch_playerlist ->
#     PLAYER_AGES.json, check_playerlist --snapshot -> config/snapshots/,
#     update_leaguehistory -> .leaguehistory_applied_weeks.json, the build ->
#     RECENT_CONTENT.json, format_stats_report -> POTW_HISTORY.json and
#     LAST_WEEK_RECAP.md) and INJURY_OVERRIDES.json is edited by hand. Those
#     are inputs and newsletter state, not the simulator; counting them would
#     have marked every line of every week "-dirty".
# So: the code, the one config file that holds the simulator's parameters,
# and the frozen durability prior league_config names (engine_paths). Inputs
# belong to the state hash and to the line record, not to this key.
ENGINE_PATHS = ("modules", "scripts", "config/league_config.json")


def engine_paths(base_path=".") -> list:
    """ENGINE_PATHS plus the durability-prior snapshot league_config names.

    That snapshot is a frozen engine input (data_loader.load_durability_prior):
    overwriting it in place changes every hazard, so it counts. The weekly
    snapshots beside it do not. A league_config that cannot be read adds
    nothing here -- the file itself is in ENGINE_PATHS, so an edit to it is
    already dirty.
    """
    paths = list(ENGINE_PATHS)
    try:
        conf = json.loads((Path(base_path) / "config" / "league_config.json")
                          .read_text(encoding="utf-8"))
        snap = (conf.get("durability_prior") or {}).get("snapshot")
    except (OSError, ValueError, AttributeError):
        snap = None
    if snap:
        paths.append(str(snap).replace("\\", "/"))
    return paths


def engine_version(base_path=".") -> dict:
    """{"commit": short sha or None, "dirty": bool}.

    `dirty` matters: on a dirty engine the commit does not identify the
    simulator, so two records can share a commit and not share a simulator.
    Recorded rather than hidden, and it is part of the grouping key.

    "Dirty" means a change under engine_paths() -- the simulator's code and
    parameters -- not anywhere in the tree. See ENGINE_PATHS for why.

    CACHED PER PROCESS per path. `git status --porcelain` takes about 4
    seconds on a repo mounted over the desktop bridge, and a run asks for
    the engine once per logged line and once per rendered page -- which made
    the live-line page's tests 160 seconds on their own. One run is one
    engine by definition (E1 records one engine per line), so re-reading it
    mid-process cannot tell us anything the first read did not.
    """
    key = str(Path(base_path).resolve())
    hit = _ENGINE_VERSION.get(key)
    if hit is not None:
        return dict(hit)

    def _git(*args):
        try:
            # 20s, not 5: `git status --porcelain` takes about 4 seconds on a
            # repo mounted over the desktop bridge, and two of them at once
            # (a parallel test run) pushed past a 5-second limit -- which
            # returned dirty=None, an engine whose dirtiness is UNKNOWN.
            out = subprocess.run(["git", *args], cwd=str(base_path),
                                 capture_output=True, text=True, timeout=20)
            return out.stdout.strip() if out.returncode == 0 else None
        except Exception:
            return None
    commit = _git("rev-parse", "--short", "HEAD")
    status = _git("status", "--porcelain", "--", *engine_paths(base_path))
    out = {"commit": commit, "dirty": bool(status) if status is not None else None}
    _ENGINE_VERSION[key] = out
    return dict(out)


def engine_key(record: dict) -> str:
    """The label a curve is grouped under.

    Three states, not two: clean is the bare commit, dirty is suffixed, and
    UNKNOWN dirtiness (git could not say) gets its own label rather than
    being filed as clean. A dirty tree pooled with the clean commit's lines
    is the exact mistake this field exists to prevent, so an unknown answer
    must not round down to the safe-looking one.
    """
    commit = record.get("engine_commit") or "unknown"
    dirty = record.get("engine_dirty")
    if dirty is None:
        return f"{commit}-unknown"
    return f"{commit}-dirty" if dirty else commit


# =============================================================================
# the record
# =============================================================================

def line_record(line, *, week: int, season: str = None, seed: int,
                num_simulations: int, engine: dict, line_key: str, as_of: str = None,
                state_hash: str = None, source: str = WEEKLY_BUILD,
                tags: dict = None, overrides_governing: dict = None) -> dict:
    """One published line, as logged. `line` is a simulator_betting.BettingLine.

    The numbers are the ones that went on the page: the spread and total are
    the rounded, published values, and the projected scores are what the
    newsletter printed beside them.

    line_key is week_state.line_cache_key(...)["key"] for the inputs this line
    was priced from -- the record's identity (IDENTITY). Required: a record
    without one cannot be told apart from a rerun.
    """
    if not line_key:
        raise ValueError("line_record needs line_key (week_state.line_cache_key): it is the "
                         "record's identity, and without it a rerun logs the same line twice")
    a, b = line.manager_a, line.manager_b
    tags = dict(tags or {})
    return {
        "season": str(season or CURRENT_SEASON),
        "week": int(week),
        "manager_a": a,
        "manager_b": b,
        "matchup_id": _matchup_id(a, b),
        "team_a": getattr(line, "team_name_a", a),
        "team_b": getattr(line, "team_name_b", b),
        # the line as published
        "spread_a": float(line.spread_a),
        "total": float(line.over_under),
        "moneyline_a": int(line.moneyline_a),
        "moneyline_b": int(line.moneyline_b),
        "win_prob_a": float(line.win_prob_a),
        "win_prob_b": float(line.win_prob_b),
        "projected_a": float(line.avg_score_a),
        "projected_b": float(line.avg_score_b),
        "banked_a": float(getattr(line, "banked_a", 0.0) or 0.0),
        "banked_b": float(getattr(line, "banked_b", 0.0) or 0.0),
        # provenance: which engine, which draws, as of when
        "engine_commit": engine.get("commit"),
        "engine_dirty": engine.get("dirty"),
        "seed": None if seed is None else int(seed),
        "num_simulations": int(num_simulations),
        "state_hash": state_hash,
        "line_key": str(line_key),
        "as_of": as_of or _league_stamp(),
        "source": source,
        # the inputs that move a line
        "tags": {k: str(v) for k, v in sorted(tags.items()) if str(v).upper() != "HEALTHY"},
        "overrides_governing": {m: bool(v) for m, v in sorted((overrides_governing or {}).items())},
        # settlement, filled in once the week closes
        "actual_a": None,
        "actual_b": None,
        "actual_source": None,
        "settled_at": None,
    }


def _league_stamp() -> str:
    """Now on the league clock, with its offset, to the second (5g s.2b)."""
    from .league_clock import league_now
    return league_now().isoformat(timespec="seconds")


def overrides_governing(week: int, week_dates: Sequence[date], rosters: dict,
                        override_players: Iterable[dict]) -> dict:
    """{manager: did an INJURY_OVERRIDES entry govern his roster this week}.

    One of the two inputs that move a line and are not in the line itself (the
    other is the tags). Uses absence.override_governs, the same rule the
    simulators apply, so the log records the condition the engine saw rather
    than a second reading of the file.
    """
    from . import absence
    from .data_loader import PlayerIndex
    out = {m: False for m in rosters}
    where = PlayerIndex()
    for manager, players in (rosters or {}).items():
        for name in players or []:
            where[name] = manager
    for entry in override_players or []:
        manager = where.get(entry.get("player_name", ""))
        if manager is None:
            continue
        if absence.override_governs(
                week, week_dates, entry.get("out_weeks") or (),
                entry.get("return_week"),
                absence.parse_out_from(entry.get("out_from"))):
            out[manager] = True
    return out


def _matchup_id(a: str, b: str) -> str:
    """Order-free, the same convention as simulator_betting.matchup_id."""
    return "|".join(sorted((a, b)))


def identity(record: dict) -> tuple:
    """What makes two records the same published line (see IDENTITY)."""
    if not record.get("line_key"):
        return ("legacy",) + tuple(record.get(k) for k in LEGACY_IDENTITY)
    out = tuple(record.get(k) for k in IDENTITY)
    if record.get("engine_dirty") is not False:          # dirty, or unknown
        out += tuple(record.get(k) for k in PUBLISHED)
    return out


# =============================================================================
# the file
# =============================================================================

def log_path(base_path=".") -> Path:
    return Path(base_path) / LOG_RELPATH


def load_log(base_path=".") -> dict:
    """The log, or an empty one. A corrupt file RAISES: this is an
    append-only record, and overwriting it with a fresh one would delete
    history that cannot be recovered."""
    path = log_path(base_path)
    if not path.is_file():
        return {"schema": SCHEMA, "lines": []}
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise CalibrationConflict(
            f"{path} is not readable JSON ({e}). It is the append-only record of "
            "every published line; fix or restore it rather than letting a build "
            "start a new one.") from None
    blob.setdefault("schema", SCHEMA)
    blob.setdefault("lines", [])
    return blob


def save_log(blob: dict, base_path=".") -> Path:
    path = log_path(base_path)
    blob["schema"] = blob.get("schema", SCHEMA)
    blob["_comment"] = (
        "Append-only: every line the newsletter published, logged at publish time. "
        "A re-issued line is a new entry, never an edit. Metrics live in "
        "modules/backtest_metrics.py and are grouped by engine_commit -- see "
        "modules/calibration_log.py.")
    atomic_write_json(path, blob)
    return path


def append(records: Sequence[dict], base_path=".") -> dict:
    """Append records that are not already there. {"added", "skipped", "path"}.

    Idempotent by IDENTITY (the line key), so re-running a build with nothing
    changed logs nothing twice -- a minute later or a day later -- while a
    re-issue whose inputs moved (a new day's played state, a tag, an override,
    a projection) appends.
    """
    blob = load_log(base_path)
    seen = {identity(r) for r in blob["lines"]}
    added = 0
    for record in records:
        if identity(record) in seen:
            continue
        blob["lines"].append(record)
        seen.add(identity(record))
        added += 1
    if added:
        save_log(blob, base_path)
    return {"added": added, "skipped": len(records) - added, "path": str(log_path(base_path))}


# =============================================================================
# settlement
# =============================================================================

def weekly_scores(records_json: dict) -> dict:
    """{week: {manager: score}} from RECORDS.json weekly_scores."""
    out: dict = {}
    raw = (records_json or {}).get("weekly_scores") or {}
    if isinstance(raw, dict):
        for manager, entries in raw.items():
            for entry in entries or []:
                week = entry.get("week")
                if week is None:
                    continue
                out.setdefault(int(week), {})[manager] = float(entry.get("score") or 0.0)
    return out


def settle(records_json: dict, base_path=".", today: date = None) -> dict:
    """Fill in actuals for every unsettled line whose week has closed.

    A week counts as closed when RECORDS.json has a score for both managers.
    Idempotent. A line already settled whose actuals disagree with RECORDS
    RAISES CalibrationConflict -- the log and the records cannot both be the
    truth about a played week.
    """
    blob = load_log(base_path)
    scores = weekly_scores(records_json)
    stamp = (today or date.today()).isoformat()
    settled, conflicts = 0, []
    for record in blob["lines"]:
        week_scores = scores.get(int(record["week"])) or {}
        a = week_scores.get(record["manager_a"])
        b = week_scores.get(record["manager_b"])
        if a is None or b is None:
            continue
        if record.get("settled_at"):
            if (not _same(record.get("actual_a"), a)) or (not _same(record.get("actual_b"), b)):
                conflicts.append(
                    f"week {record['week']} {record['manager_a']} v {record['manager_b']}: "
                    f"the log says {record.get('actual_a')}-{record.get('actual_b')}, "
                    f"RECORDS.json says {a}-{b}")
            continue
        record["actual_a"], record["actual_b"] = float(a), float(b)
        record["actual_source"] = "RECORDS.json weekly_scores"
        record["settled_at"] = stamp
        settled += 1
    if conflicts:
        # Many records describe one matchup-week (see the module docstring):
        # name each disagreement once, with how many records carry it.
        counts: dict = {}
        for c in conflicts:
            counts[c] = counts.get(c, 0) + 1
        conflicts = [c if n == 1 else f"{c} ({n} records)" for c, n in counts.items()]
        raise CalibrationConflict(
            "settled lines disagree with RECORDS.json: " + "; ".join(conflicts) +
            ". One of the two is wrong about a played week -- fix it rather than "
            "letting the calibration curve average them.")
    if settled:
        save_log(blob, base_path)
    return {"settled": settled, "unsettled": sum(1 for r in blob["lines"] if not r.get("settled_at")),
            "total": len(blob["lines"])}


def _same(x, y, tol: float = 0.01) -> bool:
    try:
        return abs(float(x) - float(y)) <= tol
    except (TypeError, ValueError):
        return False


# =============================================================================
# the live curve -- every statistic from backtest_metrics
# =============================================================================

def settled(lines: Iterable[dict]) -> list:
    """Only lines with actuals. An unsettled line is a forecast, not an
    observation, and never counts towards the curve."""
    return [r for r in lines
            if r.get("settled_at") and r.get("actual_a") is not None
            and r.get("actual_b") is not None]


def _as_of_key(record: dict, position: int) -> tuple:
    """Sort key for "latest": the as_of instant (a bare date is its midnight),
    then position in the log -- the later-appended record wins a tie."""
    raw = str(record.get("as_of") or "")
    try:
        when = datetime.fromisoformat(raw)
    except ValueError:
        raise CalibrationConflict(f"week {record.get('week')} {record.get('matchup_id')}: "
                                  f"as_of {raw!r} is not an ISO date or time") from None
    if len(raw) > 10:
        # 5g: one clock for both forms (a naive stamp is a pre-5g weekly build's
        # Phoenix time), compared as naive UTC
        from datetime import timezone as _tz
        when = as_of_instant(raw).astimezone(_tz.utc).replace(tzinfo=None)
    elif when.tzinfo is not None:
        when = when.replace(tzinfo=None)
    return (when, position)


def latest_per_matchup_week(rows: Sequence[dict]) -> tuple:
    """(the rows to score, what was collapsed).

    One row per (season, week, matchup_id, source, engine): the latest as_of,
    a tie going to the later-appended row. `rows` are in log order. Each
    entry of `collapsed` names the line used and how many records it stood
    for; `ties` names any tie whose records carried DIFFERENT published
    numbers (the later one was used, and the summary says so)."""
    groups: dict = {}
    for i, r in enumerate(rows):
        key = (str(r.get("season")), int(r["week"]), r.get("matchup_id"), r.get("source"),
               engine_key(r))
        groups.setdefault(key, []).append((_as_of_key(r, i), r))
    kept, collapsed, ties = [], [], []
    for key in sorted(groups, key=lambda k: (k[0], k[1], k[2] or "", k[3] or "", k[4])):
        members = sorted(groups[key], key=lambda x: x[0])
        (when, _pos), chosen = members[-1]
        kept.append(chosen)
        collapsed.append({"season": key[0], "week": key[1], "matchup_id": key[2],
                          "source": key[3], "as_of": chosen.get("as_of"), "of": len(members)})
        same_time = [r for (w, _p), r in members if w == when]
        if len(same_time) > 1 and len({tuple(r.get(f) for f in PUBLISHED) for r in same_time}) > 1:
            ties.append(f"week {key[1]} {key[2]} ({key[3]}): {len(same_time)} records share "
                        f"as_of {chosen.get('as_of')} with different published numbers; "
                        "the later-appended was used")
    return kept, {"collapsed": collapsed, "ties": ties}


def curve(base_path=".", lines: Sequence[dict] = None, engine: str = None,
          mix_versions: bool = False, first_tip=None) -> dict:
    """Calibration of the settled lines, BY ENGINE VERSION AND BY SOURCE.

    Returns {"groups": {group label: metrics}, "history": {group label:
    counts}, "headline": the official line's source, "unsettled": n,
    "engines": [...], "sources": [...]}. Only SCORED_SOURCES (the closing
    line, the headline, and the weekly build) are scored, in "groups"; every other
    source (the live re-prices) is counted in "history" and never scored. A group label is group_label(engine, source):
    "abc1234 / weekly_build". mix_versions=True pools every version per source,
    the engine part labelled as mixed; anything else keeps them apart, because
    the engine changed under the lines (see the module docstring). Asking for
    one named `engine` is exact, still split by source. Sources are never
    pooled: two products' lines on one matchup-week share one outcome.

    5g: a weekly-build record published after its week's first tip
    (is_after_first_tip) is left out of everything here, and counted in
    "after_first_tip". first_tip: callable(season, week) -> aware time, for
    the records from before the mark; default tip_resolver(base_path).
    """
    rows = list(lines if lines is not None else load_log(base_path)["lines"])
    first_tip = first_tip or tip_resolver(base_path)
    late = [r for r in rows if is_after_first_tip(r, first_tip)]
    if late:
        late_ids = {id(r) for r in late}
        rows = [r for r in rows if id(r) not in late_ids]
    after = {"left_out": len(late), "settled_left_out": len(settled(late)),
             "weeks": sorted({int(r["week"]) for r in late}),
             "marked": sum(1 for r in late if AFTER_FIRST_TIP in r),
             "note": "weekly-build lines published after their week's first tip are not pre-week "
                     "lines, and are not scored (5g, 11-25)"}
    done = settled(rows)
    engines = sorted({engine_key(r) for r in done})
    sources = sorted({str(r.get("source")) for r in done})
    if engine is not None:
        by_engine = {engine: [r for r in done if engine_key(r) == engine]}
    elif mix_versions:
        label = "mixed (%d engine%s)" % (len(engines), "" if len(engines) == 1 else "s")
        by_engine = {label: done}
    else:
        by_engine = {k: [r for r in done if engine_key(r) == k] for k in engines}
    groups, history = {}, {}
    for eng, members in by_engine.items():
        for src in sorted({str(r.get("source")) for r in members}):
            rows_ = [r for r in members if str(r.get("source")) == src]
            if src in SCORED_SOURCES:
                groups[group_label(eng, src)] = rows_
            else:
                kept, info = latest_per_matchup_week(rows_)
                history[group_label(eng, src)] = {
                    "n_records": len(rows_), "n_lines": len(kept),
                    "weeks": sorted({int(r["week"]) for r in kept}),
                    "note": "history, not scored: only the closing line (official) and Monday's "
                            "newsletter line are scored (Nick, 10-30, 11-03)"}
    return {
        "groups": {k: _metrics(v) for k, v in groups.items()},
        "headline": HEADLINE_SOURCE,
        "history": history,
        "engines": engines,
        "sources": sources,
        "settled": len(done),
        "unsettled": len(rows) - len(done),
        "records": len(rows) + len(late),
        "after_first_tip": after,
    }


SOURCE_LABELS = {CLOSING: "the closing line, the official line", WEEKLY_BUILD: "the newsletter's line",
                 LIVE_REFRESH: "the live page's line"}


def _group_order(key: str) -> tuple:
    """The headline source's groups first, then the other scored sources in
    SCORED_SOURCES order, each by engine."""
    eng, _, src = key.rpartition(" / ")
    rank = SCORED_SOURCES.index(src) if src in SCORED_SOURCES else len(SCORED_SOURCES)
    return (rank, eng)


def group_label(engine: str, source: str) -> str:
    """One curve: an engine (or the pooled versions) and one source."""
    return f"{engine} / {source}"


def _metrics(rows: Sequence[dict]) -> dict:
    """Every number here comes from backtest_metrics, over ONE line per
    matchup-week and source (latest_per_matchup_week): n_records is how many
    settled records the group holds, n_lines how many distinct lines they
    describe -- the n every statistic uses."""
    n_records = len(rows)
    rows, info = latest_per_matchup_week(rows)
    out = {"n_lines": len(rows), "n_records": n_records,
           "weeks": sorted({int(r["week"]) for r in rows}),
           "collapsed": info["collapsed"], "ties": info["ties"]}
    if len(rows) < 2:
        out["note"] = "need at least 2 settled lines for the statistics"
        return out
    projected = [r["projected_a"] for r in rows] + [r["projected_b"] for r in rows]
    actual = [r["actual_a"] for r in rows] + [r["actual_b"] for r in rows]
    proj_margin = [r["projected_a"] - r["projected_b"] for r in rows]
    act_margin = [r["actual_a"] - r["actual_b"] for r in rows]
    probs = [r["win_prob_a"] / 100.0 for r in rows]

    out["level"] = bm.score_error_stats(projected, actual)
    out["margin"] = bm.margin_error_stats(proj_margin, act_margin)
    residuals = bm.standardized_residuals(proj_margin, act_margin, probs)
    out["dispersion"] = (bm.dispersion_ratio(residuals) if len(residuals) >= 2
                         else {"n": len(residuals),
                               "note": "sigma is not identified on these lines"})
    # A tied week is neither a win nor a loss (tiebreaker_rules), and the
    # probability scores take 0/1 outcomes, so ties are dropped and counted.
    scored = [(p, 1 if r["actual_a"] > r["actual_b"] else 0)
              for p, r in zip(probs, rows) if r["actual_a"] != r["actual_b"]]
    ties = len(rows) - len(scored)
    if scored:
        p_list = [p for p, _ in scored]
        outcomes = [o for _, o in scored]
        out["probability"] = {
            "n": len(scored),
            "ties_dropped": ties,
            "brier": bm.brier_score(p_list, outcomes),
            "brier_skill_vs_coin_flip": bm.brier_skill_score(p_list, outcomes),
            "log_loss": bm.log_loss(p_list, outcomes),
            "coin_flip_log_loss": bm.log_loss([0.5] * len(scored), outcomes),
            "hit_rate": bm.hit_rate([p > 0.5 for p in p_list],
                                    [bool(o) for o in outcomes]),
        }
    else:
        out["probability"] = {"n": 0, "ties_dropped": ties,
                              "note": "no decided lines yet"}
    return out


def _used_lines(m: dict) -> list:
    """Which record each scored line is: "week 2 (live_refresh): Benton|Nick
    latest of 7" -- one console line per week and source, so nobody wonders
    where the other records went."""
    by = {}
    for c in m.get("collapsed", []):
        by.setdefault((c["week"], c["source"]), []).append(
            f"{c['matchup_id']} latest of {c['of']}" if c["of"] > 1 else f"{c['matchup_id']} (1)")
    out = [f"      week {w} ({src}): " + ", ".join(v) for (w, src), v in sorted(by.items())]
    return out + [f"      NOTE: {t}" for t in m.get("ties", [])]


def format_curve(result: dict) -> list:
    """The curve as console lines. Instrumentation for the build's output --
    never the newsletter."""
    out = []
    total = result["settled"] + result["unsettled"]
    late = result.get("after_first_tip") or {}
    late_line = (f"    left out: {late['left_out']} weekly-build record(s) published after their "
                 f"week's first tip (week{'s' if len(late['weeks']) > 1 else ''} "
                 f"{', '.join(str(w) for w in late['weeks'])}; {late['settled_left_out']} settled) "
                 f"-- not pre-week lines, not scored" if late.get("left_out") else None)
    if not total and not late_line:
        return ["  Calibration log: empty -- no line has been published yet."]
    if not total:
        return [f"  Calibration log: {result.get('records', 0)} record(s), none scored", late_line]
    out.append(f"  Calibration log: {result.get('records', total)} record(s), {result['settled']} settled, "
               f"{result['unsettled']} awaiting a result")
    if late_line:
        out.append(late_line)
    if not result["settled"]:
        out.append("    (no settled line yet, so there is no curve: the first "
                   "week's lines settle on next week's build)")
        return out
    for key, m in sorted(result["groups"].items(), key=lambda kv: _group_order(kv[0])):
        if not m["n_lines"]:
            continue
        eng, _, src = key.rpartition(" / ")
        what = SOURCE_LABELS.get(src)
        name = (("HEADLINE: " if src == HEADLINE_SOURCE else "")
                + f"engine {eng}, {src}" + (f" ({what})" if what else ""))
        out.append(f"    {name}: {m['n_lines']} line(s) from {m['n_records']} settled "
                   f"record(s), weeks {m['weeks'][0]}-{m['weeks'][-1]}"
                   if m["weeks"] else f"    {name}")
        out += _used_lines(m)
        if "note" in m:
            out.append(f"      {m['note']}")
            continue
        lvl, mar = m["level"], m["margin"]
        out.append(f"      level  bias {lvl['bias']:+.1f} +/- {lvl['se_bias']:.1f} "
                   f"(t {lvl['t_stat']:+.2f}), mae {lvl['mae']:.1f}, "
                   f"{lvl['below']}/{lvl['n']} under projection")
        out.append(f"      margin bias {mar['bias']:+.1f} +/- {mar['se_bias']:.1f}")
        disp = m["dispersion"]
        if "rms" in disp:
            out.append(f"      spread rms {disp['rms']:.2f} "
                       f"[{disp['ci_low']:.2f}, {disp['ci_high']:.2f}] -- {disp['verdict']}")
        prob = m["probability"]
        if prob.get("n"):
            out.append(f"      probs  brier {prob['brier']:.3f} vs 0.250 coin flip "
                       f"(skill {prob['brier_skill_vs_coin_flip']:+.3f}), "
                       f"log loss {prob['log_loss']:.3f} vs {prob['coin_flip_log_loss']:.3f}, "
                       f"favourite {prob['hit_rate']['correct']}/{prob['hit_rate']['n']}")
    for key, h in sorted((result.get("history") or {}).items()):
        eng, _, src = key.rpartition(" / ")
        what = SOURCE_LABELS.get(src)
        weeks = f", weeks {h['weeks'][0]}-{h['weeks'][-1]}" if h["weeks"] else ""
        out.append(f"    engine {eng}, {src}" + (f" ({what})" if what else "")
                   + f": {h['n_records']} settled record(s){weeks} -- {h['note']}")
    return out


# =============================================================================
# the level, by engine and source (S2, 11-27; T1 raised it) -- a report only
# =============================================================================
#
# T1 (11-26) found the lines under-projected every settled week (+2.2, +4.7,
# +7.6, +9.2% of the team totals), mostly on engines from before task 32
# (deployed 11-25, which raised totals about 6%). curve() answers "is the
# official line calibrated" on one line per matchup-week of the two scored
# sources; this answers a narrower question on every source: IS THE TEAM TOTAL
# AT THE RIGHT LEVEL, ENGINE BY ENGINE. Nothing here changes a price or the
# curve.
#
# ONE OBSERVATION PER TEAM-WEEK in a group (engine x source, never pooled
# unless asked), in two parts that are never mixed:
#   full   the line was priced before the team had banked a point: its
#          projected total against the week's actual. The LATEST such record
#          in the group (the last full-week projection it published).
#   rest   the line was priced after the team had banked points: what was
#          still to come, projected - banked against actual - banked. The
#          EARLIEST such record in the group (the most of the week still to
#          play). A re-price late in a week is nearly all banked points, so
#          its total says nothing about the level; its remainder does.
# A weekly-build record published after its week's first tip is left out, as
# in curve() (5g). Every statistic is backtest_metrics.score_error_stats
# (error = actual - projected: POSITIVE means the engine projected too low);
# the percentage is that bias over the group's mean projection.

LEVEL_PARTS = ("full", "rest")
LEVEL_SOURCES = (CLOSING, WEEKLY_BUILD, LIVE_REFRESH)


def _level_observations(rows: Sequence[dict]) -> dict:
    """{"full": [...], "rest": [...]} for one group's settled records (log
    order): one observation per (season, week, manager) and part."""
    best = {part: {} for part in LEVEL_PARTS}
    for i, r in enumerate(rows):
        when = _as_of_key(r, i)
        for side in ("a", "b"):
            banked = float(r.get(f"banked_{side}") or 0.0)
            part = "rest" if banked > 0 else "full"
            key = (str(r.get("season")), int(r["week"]), str(r[f"manager_{side}"]))
            held = best[part].get(key)
            if held is None or (when > held[0] if part == "full" else when < held[0]):
                best[part][key] = (when, {"season": key[0], "week": key[1], "manager": key[2],
                                          "projected": float(r[f"projected_{side}"]) - banked,
                                          "actual": float(r[f"actual_{side}"]) - banked,
                                          "as_of": r.get("as_of")})
    return {part: [v[1] for _k, v in sorted(d.items())] for part, d in best.items()}


def _level_stats(obs: Sequence[dict]) -> dict:
    """n, the weeks, the mean projection, and actual - projected: its mean
    (bias), standard error and both as a share of the mean projection. One
    observation has no standard error; none has no statistics."""
    out = {"n": len(obs), "weeks": sorted({int(o["week"]) for o in obs})}
    if not obs:
        return out
    projected = [o["projected"] for o in obs]
    actual = [o["actual"] for o in obs]
    out["mean_projected"] = sum(projected) / len(projected)
    if len(obs) == 1:
        out.update({"bias": actual[0] - projected[0], "se_bias": None, "below": int(actual[0] < projected[0])})
    else:
        st = bm.score_error_stats(projected, actual)
        out.update({"bias": st["bias"], "se_bias": st["se_bias"], "below": st["below"]})
    base = out["mean_projected"]
    out["bias_pct"] = None if not base else 100.0 * out["bias"] / base
    out["se_pct"] = None if not base or out["se_bias"] is None else 100.0 * out["se_bias"] / base
    return out


def _level_group(rows: Sequence[dict]) -> dict:
    obs = _level_observations(rows)
    stamps = sorted(_as_of_key(r, i)[0] for i, r in enumerate(rows))
    return {"n_records": len(rows), "first": stamps[0].date().isoformat(), "last": stamps[-1].date().isoformat(),
            **{part: _level_stats(obs[part]) for part in LEVEL_PARTS}}


def level(base_path=".", lines: Sequence[dict] = None, first_tip=None, pool_from: str = None) -> dict:
    """The settled lines' level, by engine version and source.

    Returns {"groups": [{"engine", "source", "n_records", "first", "last",
    "full": stats, "rest": stats}], "pooled": [...], "settled", "unsettled",
    "unsettled_weeks", "left_out"}: the groups in the order their engines
    first priced a line, each source in LEVEL_SOURCES' order. `first` and
    `last` are the days (UTC) of the group's earliest and latest record.

    pool_from "YYYY-MM-DD" (asked for, never the default): per source, every
    engine's records priced before that day (league clock), and those priced
    on or after it, as two pooled groups -- for a question like "before and
    after task 32" while each engine has only a handful of team-weeks. It
    pools engine versions, and its rows say so."""
    rows = list(lines if lines is not None else load_log(base_path)["lines"])
    first_tip = first_tip or tip_resolver(base_path)
    late = {id(r) for r in rows if is_after_first_tip(r, first_tip)}
    kept = [r for r in rows if id(r) not in late]
    done = settled(kept)
    order: dict = {}
    for i, r in enumerate(done):
        k = engine_key(r)
        when = _as_of_key(r, i)[0]
        order[k] = min(order.get(k, when), when)
    groups = []
    for eng in sorted(order, key=lambda k: (order[k], k)):
        members = [r for r in done if engine_key(r) == eng]
        srcs = {str(r.get("source")) for r in members}
        for src in [s for s in LEVEL_SOURCES if s in srcs] + sorted(srcs - set(LEVEL_SOURCES)):
            groups.append({"engine": eng, "source": src,
                           **_level_group([r for r in members if str(r.get("source")) == src])})
    pooled = []
    if pool_from is not None:
        day = date.fromisoformat(str(pool_from))
        from .league_clock import league_tz
        tz = league_tz()

        def priced_on(r):
            raw = str(r.get("as_of") or "")
            if len(raw) <= 10:
                return date.fromisoformat(raw)
            return as_of_instant(raw).astimezone(tz).date()
        srcs = {str(r.get("source")) for r in done}
        for src in [s for s in LEVEL_SOURCES if s in srcs] + sorted(srcs - set(LEVEL_SOURCES)):
            for label, pick in ((f"priced before {day.isoformat()}", lambda r: priced_on(r) < day),
                                (f"priced {day.isoformat()} or later", lambda r: priced_on(r) >= day)):
                members = [r for r in done if str(r.get("source")) == src and pick(r)]
                if members:
                    pooled.append({"label": label, "source": src,
                                   "engines": sorted({engine_key(r) for r in members}),
                                   **_level_group(members)})
    waiting = [r for r in kept if id(r) not in {id(x) for x in done}]
    return {"groups": groups, "pooled": pooled, "pool_from": pool_from, "settled": len(done),
            "unsettled": len(waiting), "unsettled_weeks": sorted({int(r["week"]) for r in waiting}),
            "left_out": len(late), "records": len(rows)}


def _level_cell(st: dict) -> str:
    if not st["n"]:
        return "none"
    wk = st["weeks"]
    span = f"wk {wk[0]}" if len(wk) == 1 else f"wks {wk[0]}-{wk[-1]}"
    if st["se_bias"] is None:
        num = f"{st['bias']:+.1f} pts ({st['bias_pct']:+.1f}%), one team-week: no standard error"
    else:
        num = (f"{st['bias']:+.1f} +/- {st['se_bias']:.1f} pts ({st['bias_pct']:+.1f}% +/- {st['se_pct']:.1f}%), "
               f"{st['below']}/{st['n']} under projection")
    return f"n {st['n']} ({span}), mean projected {st['mean_projected']:.0f}: actual - projected {num}"


def format_level(result: dict) -> list:
    """The level report as console lines (instrumentation, never the newsletter)."""
    out = [f"  Calibration log, the level by engine and source: {result['records']} record(s), "
           f"{result['settled']} settled, {result['unsettled']} awaiting a result"
           + (f" (week{'s' if len(result['unsettled_weeks']) > 1 else ''} "
              f"{', '.join(str(w) for w in result['unsettled_weeks'])})" if result["unsettled_weeks"] else "")]
    if result["left_out"]:
        out.append(f"    left out: {result['left_out']} weekly-build record(s) published after their week's "
                   "first tip (not pre-week lines)")
    out.append("    actual - projected per team-week: POSITIVE = the engine projected too low. full: lines priced "
               "before the team banked a point (its total). rest: lines priced after (what was still to come).")
    if not result["groups"]:
        out.append("    (no settled line yet)")
        return out
    for g in result["groups"]:
        what = SOURCE_LABELS.get(g["source"])
        out.append(f"    engine {g['engine']}, {g['source']}" + (f" ({what})" if what else "")
                   + f": {g['n_records']} settled record(s), priced {g['first']} to {g['last']}")
        for part in LEVEL_PARTS:
            out.append(f"      {part}  {_level_cell(g[part])}")
    if result["pooled"]:
        out.append(f"    POOLED ACROSS ENGINE VERSIONS (asked for: pool_from {result['pool_from']}), by the day "
                   "the line was priced, one observation per team-week:")
        for g in result["pooled"]:
            out.append(f"    {g['label']}, {g['source']}: {len(g['engines'])} engine version(s), "
                       f"{g['n_records']} settled record(s)")
            for part in LEVEL_PARTS:
                out.append(f"      {part}  {_level_cell(g[part])}")
    return out
