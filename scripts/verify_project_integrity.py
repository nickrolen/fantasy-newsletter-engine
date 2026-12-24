#!/usr/bin/env python3
"""
verify_project_integrity.py -- Comprehensive project health check.

Run this AFTER any batch of file edits (especially automated/Cowork edits) to
catch silent file truncation, syntax breakage, broken imports, config drift,
encoding corruption, and engine-output regressions.

USAGE:
    python scripts/verify_project_integrity.py                  # all checks except golden master
    python scripts/verify_project_integrity.py --baseline       # update file-size baseline after success
    python scripts/verify_project_integrity.py --update-baselines   # EP1: by hand, after a deliberate
                                                # change: prints every size change, flags any shrink
                                                # over 30%, then writes (size failures included)
    python scripts/verify_project_integrity.py --show-changes   # the same list, nothing written
    python scripts/verify_project_integrity.py --compare-golden # also run golden master check
    python scripts/verify_project_integrity.py --verbose        # show every file checked

EXIT CODES:
    0 = success (warnings are OK)
    1 = at least one FAILURE
"""

import argparse
import ast
import importlib
import json
import os
import re
import sys
import traceback
from pathlib import Path


# ----------------------------------------------------------------------------
# Project layout
# ----------------------------------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
MODULES_DIR = PROJECT_ROOT / "modules"
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
CONFIG_DIR = PROJECT_ROOT / "config"
OUTPUT_DIR = PROJECT_ROOT / "output"
BASELINE_FILE = CONFIG_DIR / ".file_baselines.json"
_GOLDEN_NAME = "stats_report_week22.json"
GOLDEN_REPORT = OUTPUT_DIR / _GOLDEN_NAME


def _resolve_golden():
    """Golden master reference, live or archived.

    The season reset deletes output/, so this check goes dark from the reset
    until the new season produces a week-22 report -- which is precisely the
    stretch when the engine is being changed most. Fall back to the most
    recently archived season so the regression check keeps working.
    """
    if GOLDEN_REPORT.is_file():
        return GOLDEN_REPORT
    archive = PROJECT_ROOT / "archive"
    if archive.is_dir():
        for season in sorted((d for d in archive.iterdir() if d.is_dir()), reverse=True):
            candidate = season / "output" / _GOLDEN_NAME
            if candidate.is_file():
                return candidate
    # Nothing anywhere. Hand back the live path so the caller's .is_file()
    # check fails and the golden-master step SKIPs. This line used to read
    # `return _resolve_golden()`, which calls itself: with no golden report
    # live or archived it recursed until RecursionError.
    return GOLDEN_REPORT
LEAGUE_CONFIG = CONFIG_DIR / "league_config.json"

# Required top-level keys in league_config.json
REQUIRED_CONFIG_KEYS = [
    "managers",
    "manager_to_team",
    "yahoo",
    "league_structure",
    "season",
    "tiebreaker_rules",
    "season_structure",
    "postseason_format",
    "keeper_rules",
    "payouts",
]

# Dirs to skip when scanning
SKIP_DIRS = {"__pycache__", ".git", "node_modules", "venv", ".venv", "archive"}

# Extensions tracked for baseline + size diffs
BASELINE_EXTENSIONS = {".py", ".json", ".md"}

# Top-level folders the size baseline never records or checks: scratch comes
# and goes (every cleanup of _to_delete\ produced "DISAPPEARED" failures --
# 13 on 11-12), and a --baseline --force taken while it holds files would make
# the next cleanup fail again. A baseline written before this rule may still
# list such files; they are ignored, never reported.
BASELINE_SKIP_TOP = {"_to_delete"}


def _baseline_skipped(rel):
    """True for a path (relative, forward slashes) the size baseline ignores."""
    return rel.split("/", 1)[0] in BASELINE_SKIP_TOP

# Shrink threshold (fraction). 0.20 means flag if file dropped by >20%.
SHRINK_THRESHOLD = 0.20
# --update-baselines prints every change, and marks a shrink over this for review (EP1)
REVIEW_SHRINK = 0.30
UPDATE_COMMAND = "python scripts\\verify_project_integrity.py --update-baselines"

# Threshold for "suspiciously small" Python files (bytes)
SMALL_PY_BYTES = 100


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

def _walk_files(root, extensions=None, skip_top=()):
    """Yield Path objects for files under root, skipping junk dirs (and, at the
    root only, the top-level folders in skip_top)."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS
                       and not d.startswith(".")
                       and not (dirpath == str(root) and d in skip_top)]
        for fname in filenames:
            p = Path(dirpath) / fname
            if extensions is None or p.suffix.lower() in extensions:
                yield p


def _rel(p):
    """Return path relative to project root using forward slashes."""
    try:
        return str(Path(p).resolve().relative_to(PROJECT_ROOT)).replace("\\", "/")
    except ValueError:
        return str(p).replace("\\", "/")


def _fmt_line(label, status, max_label=32):
    """Format a status line like '[1/6] Python Syntax .............. 45/45 OK'."""
    dots = "." * max(3, max_label - len(label))
    return f"{label} {dots} {status}"


# ----------------------------------------------------------------------------
# Check 1: Python Syntax
# ----------------------------------------------------------------------------

def check_python_syntax(verbose=False):
    """Parse every .py file in modules/ and scripts/ with ast.parse()."""
    failures = []
    warnings = []
    checked = 0
    targets = []

    for base in (MODULES_DIR, SCRIPTS_DIR):
        if base.is_dir():
            targets.extend(_walk_files(base, {".py"}))

    for fpath in targets:
        checked += 1
        rel = _rel(fpath)
        try:
            size = fpath.stat().st_size
        except OSError as e:
            failures.append(f"[SYNTAX] {rel}: cannot stat: {e}")
            continue

        if size < SMALL_PY_BYTES and fpath.name != "__init__.py":
            warnings.append(
                f"[SIZE] {rel}: {size} bytes (suspiciously small)"
            )

        try:
            with open(fpath, "r", encoding="utf-8") as f:
                source = f.read()
            ast.parse(source, filename=str(fpath))
            if verbose:
                print(f"    OK  {rel} ({size:,} bytes)")
        except SyntaxError as e:
            failures.append(
                f"[SYNTAX] {rel}: line {e.lineno}: {e.msg}"
            )
        except Exception as e:
            failures.append(f"[SYNTAX] {rel}: {type(e).__name__}: {e}")

    passed = checked - len([f for f in failures if f.startswith("[SYNTAX]")])
    status = f"{passed}/{checked} OK"
    if failures:
        status = f"{passed}/{checked} ({len(failures)} FAIL)"
    return {
        "label": "[1/6] Python Syntax",
        "status": status,
        "failures": failures,
        "warnings": warnings,
        "checked": checked,
    }


# ----------------------------------------------------------------------------
# Check 2: File Size Baseline
# ----------------------------------------------------------------------------

def load_baseline():
    """Load baseline file, or return None if it doesn't exist."""
    if not BASELINE_FILE.is_file():
        return None
    try:
        with open(BASELINE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        print(f"  WARNING: could not load baseline ({e}); treating as missing.")
        return None


def collect_current_sizes():
    """Collect {rel_path: size} for all baseline-eligible files."""
    sizes = {}
    # EP1: scratch is pruned, not walked and then dropped -- _to_delete\ holds the builders'
    # pytest and logs, and walking it was most of this check's 80 s in a builder's VM
    for fpath in _walk_files(PROJECT_ROOT, BASELINE_EXTENSIONS, skip_top=BASELINE_SKIP_TOP):
        # Skip the baseline file itself
        if fpath.resolve() == BASELINE_FILE.resolve():
            continue
        if _baseline_skipped(_rel(fpath)):
            continue
        try:
            sizes[_rel(fpath)] = fpath.stat().st_size
        except OSError:
            continue
    return sizes


def check_file_baselines(verbose=False):
    """Compare current file sizes against baseline."""
    failures = []
    warnings = []
    info = []

    baseline = load_baseline()
    current = collect_current_sizes()

    if baseline is None:
        return {
            "label": "[2/6] File Size Baseline",
            "status": "NO BASELINE -- truncation guard DISABLED (run with --baseline)",
            "failures": [],
            "warnings": [
                "[SIZE] No readable baseline found; the file-size truncation "
                "guard is DISABLED. Run with --baseline to (re)create it."
            ],
            "info": [f"{len(current)} files tracked in current scan."],
            "current_sizes": current,
        }

    baseline_sizes = {rel: n for rel, n in baseline.get("sizes", {}).items()
                      if not _baseline_skipped(rel)}
    checked = 0
    new_files = []
    shrunk = []
    disappeared = []

    for rel, old_size in baseline_sizes.items():
        checked += 1
        new_size = current.get(rel)
        if new_size is None:
            disappeared.append(rel)
            failures.append(f"[SIZE] {rel}: DISAPPEARED since baseline")
            continue
        if old_size <= 0:
            continue
        delta = new_size - old_size
        pct = delta / old_size
        if pct <= -SHRINK_THRESHOLD:
            # A FAILURE, not a warning. WEEKLY_WORKFLOW Step 0a tells you
            # this check "flags any file that shrank by more than 20%" and
            # that "exit code 1 means at least one failure", and calls
            # silent truncation the main danger it exists for. It was
            # appending to warnings, so a truncated file exited 0 and read
            # as all-clear -- the guard reporting success at the one moment
            # it had something to say.
            #
            # Legitimate shrinkage happens at the season reset, which is
            # what --baseline --force is for.
            failures.append(
                f"[SIZE] {rel}: {old_size:,} -> {new_size:,} bytes "
                f"({pct * 100:+.1f}%) *** POSSIBLE TRUNCATION ***"
            )
            shrunk.append(rel)
        elif verbose:
            print(f"    OK  {rel}: {old_size:,} -> {new_size:,} ({pct*100:+.1f}%)")

    for rel in current:
        if rel not in baseline_sizes:
            new_files.append(rel)

    if new_files:
        info.append(f"{len(new_files)} new file(s) not in baseline (OK).")
        if verbose:
            for n in new_files:
                info.append(f"  NEW: {n}")

    if failures:
        # EP1: say how to accept a deliberate change -- every run until then repeats these
        info.append(f"If these files changed or went away on purpose, refresh the baseline by hand: "
                    f"{UPDATE_COMMAND} (it prints every change first; never in a run)")
    status_bits = [f"{checked - len(shrunk) - len(disappeared)}/{checked} OK"]
    if warnings:
        status_bits.append(f"{len(warnings)} warning(s)")
    if failures:
        status_bits.append(f"{len(failures)} FAIL")
    return {
        "label": "[2/6] File Size Baseline",
        "status": ", ".join(status_bits),
        "failures": failures,
        "warnings": warnings,
        "info": info,
        "current_sizes": current,
    }


def write_baseline(current_sizes):
    """Write baseline file with current sizes."""
    BASELINE_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "description": (
            "Recorded file sizes for verify_project_integrity.py. "
            "Files that shrink by more than 20% trigger a truncation warning."
        ),
        "sizes": current_sizes,
    }
    with open(BASELINE_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)


def baseline_changes(old_sizes, current):
    """Every difference between a baseline's sizes and today's (EP1): {"gone": [rel],
    "shrunk": [(rel, old, new, pct)], "grown": [...], "new": [(rel, new)]}, each sorted.
    Scratch paths (BASELINE_SKIP_TOP) are left out on both sides."""
    old = {r: n for r, n in (old_sizes or {}).items() if not _baseline_skipped(r)}
    cur = {r: n for r, n in current.items() if not _baseline_skipped(r)}
    out = {"gone": sorted(r for r in old if r not in cur), "shrunk": [], "grown": [],
           "new": sorted((r, cur[r]) for r in cur if r not in old)}
    for r in sorted(old):
        if r not in cur or cur[r] == old[r]:
            continue
        pct = (cur[r] - old[r]) / old[r] if old[r] > 0 else float("inf")
        out["shrunk" if cur[r] < old[r] else "grown"].append((r, old[r], cur[r], pct))
    return out


def print_baseline_changes(changes, echo=print):
    """The --update-baselines / --show-changes list. Returns the shrinks over REVIEW_SHRINK."""
    review = [c for c in changes["shrunk"] if c[3] <= -REVIEW_SHRINK]
    echo(f"Size changes against the baseline: {len(changes['gone'])} gone, {len(changes['shrunk'])} "
         f"shrunk, {len(changes['grown'])} grown, {len(changes['new'])} new.")
    for r in changes["gone"]:
        echo(f"  GONE    {r}")
    for r, a, b, pct in changes["shrunk"]:
        flag = "  *** REVIEW: shrank over 30% ***" if pct <= -REVIEW_SHRINK else ""
        echo(f"  SHRUNK  {r}: {a:,} -> {b:,} ({pct * 100:+.1f}%){flag}")
    for r, a, b, pct in changes["grown"]:
        echo(f"  GREW    {r}: {a:,} -> {b:,} ({pct * 100:+.1f}%)")
    for r, b in changes["new"]:
        echo(f"  NEW     {r}: {b:,}")
    if review:
        echo(f"{len(review)} file(s) shrank by over 30%: check each is a deliberate rewrite, not a "
             f"truncation, before trusting the new baseline.")
    return review


def update_baselines(all_failures, current_sizes, environ=None, echo=print):
    """--update-baselines (EP1): by hand only. Prints every change against the old
    baseline, then writes today's sizes -- size failures are what it is for, so they
    don't stop it; any other failure does (a truncated file usually breaks syntax or
    an import too). Refuses inside a GitHub Actions run. Returns the exit code."""
    env = os.environ if environ is None else environ
    if env.get("GITHUB_ACTIONS") or env.get("CI"):
        echo("--update-baselines runs only by hand, never in a run (GITHUB_ACTIONS/CI is set). "
             "Nothing written.")
        return 1
    other = [f for f in all_failures if not f.startswith("[SIZE]")]
    if other:
        echo(f"\nBaseline NOT updated: {len(other)} failure(s) that are not size checks. Fix them first.")
        return 1
    old = load_baseline()
    print_baseline_changes(baseline_changes((old or {}).get("sizes", {}), current_sizes), echo)
    write_baseline(current_sizes)
    echo(f"\nBaseline updated: {_rel(BASELINE_FILE)} ({len(current_sizes)} files recorded)")
    return 0


# ----------------------------------------------------------------------------
# Check 3: Import Chain
# ----------------------------------------------------------------------------

def check_import_chain(verbose=False):
    """Verify every module in modules/ can be imported."""
    failures = []
    warnings = []
    checked = 0
    passed = 0

    if not MODULES_DIR.is_dir():
        return {
            "label": "[3/6] Import Chain",
            "status": "SKIPPED (no modules/ dir)",
            "failures": [],
            "warnings": [],
        }

    # Make project root importable
    root_str = str(PROJECT_ROOT)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)

    module_files = sorted(
        p for p in MODULES_DIR.glob("*.py")
        if p.name != "__init__.py"
    )

    for mod_path in module_files:
        checked += 1
        name = mod_path.stem
        full_name = f"modules.{name}"
        try:
            # Force a fresh import so we catch breakage in already-loaded modules
            if full_name in sys.modules:
                importlib.reload(sys.modules[full_name])
            else:
                importlib.import_module(full_name)
            passed += 1
            if verbose:
                print(f"    OK  {full_name}")
        except Exception as e:
            tb_lines = traceback.format_exception_only(type(e), e)
            err = tb_lines[-1].strip() if tb_lines else str(e)
            failures.append(f"[IMPORT] {full_name}: {err}")

    status = f"{passed}/{checked} OK"
    if failures:
        status = f"{passed}/{checked} ({len(failures)} FAIL)"
    return {
        "label": "[3/6] Import Chain",
        "status": status,
        "failures": failures,
        "warnings": warnings,
    }


# ----------------------------------------------------------------------------
# Check 4: Config Integrity
# ----------------------------------------------------------------------------

# Files the season reset is supposed to empty or replace. If one of these is
# byte-identical to the copy archived under a FINISHED season, the reset
# missed it and the live file is last season's.
#
# Deliberately not every file: LEAGUEHISTORY.xlsx, POTW_HISTORY.json,
# ROOKIE_SEASONS.json, DRAFT_ROUND_VALUES.json and TRADES draft_pick_ownership
# are all meant to carry forward unchanged.
PER_SEASON_FILES = [
    "data/PLAYERLOG.xlsx",
    "data/LINEUPS.xlsx",
    "data/PLAYERLIST.xlsx",
    "config/RECORDS.json",
    "config/ROSTERS.json",
    "config/DRAFT_PICKS_CURRENT.json",
    "config/SCHEDULE.json",
    "config/RECENT_CONTENT.json",
    "config/LAST_WEEK_RECAP.md",
]

# Directories whose entire contents belong to one season. Everything inside
# is swept and compared against the archive, so a new kind of per-season
# file does not have to be remembered and added to PER_SEASON_FILES above.
#
# assets/ is deliberately NOT here: helmet.png and friends are reused every
# season and are SUPPOSED to be byte-identical to the archived copies.
PER_SEASON_DIRS = [
    "output",
    "config/snapshots",
]


def _check_no_file_survived_the_reset(warnings):
    """Catch a per-season file the reset archived but forgot to clear.

    PLAYERLIST.xlsx was exactly this: archived correctly, never truncated, so
    the live file stayed byte-identical to the archived one. It looked
    populated and valid, which is worse than missing -- Week 1 would have
    projected with last season's numbers rather than failing.

    Two passes, because a named list can only catch what someone remembered
    to name. PER_SEASON_FILES covers the specific files; PER_SEASON_DIRS
    sweeps whole directories whose contents belong to one season.

    The sweep is not hypothetical. All six of 2025-26's newsletters sat in
    output/ through the reset, byte-identical to archive/2025-26/output/,
    and this check passed clean the whole time -- output/ was not on the
    list, so it was never looked at. Byte-identical to an archived copy is
    precisely this check's signature, and it missed 7.5 MB of it.
    """
    import hashlib

    failures = []
    archive = PROJECT_ROOT / "archive"
    if not archive.is_dir():
        return failures
    seasons = sorted(d.name for d in archive.iterdir() if d.is_dir())
    if not seasons:
        return failures

    def digest(path):
        try:
            return hashlib.md5(path.read_bytes()).hexdigest()
        except OSError:
            return None

    def swept_paths():
        """Relative paths to check: the named files, then the swept dirs."""
        seen = set()
        for rel_path in PER_SEASON_FILES:
            if rel_path not in seen:
                seen.add(rel_path)
                yield rel_path
        for rel_dir in PER_SEASON_DIRS:
            live_dir = PROJECT_ROOT / rel_dir
            if not live_dir.is_dir():
                continue
            for live in sorted(live_dir.rglob("*")):
                if not live.is_file():
                    continue
                rel_path = live.relative_to(PROJECT_ROOT).as_posix()
                if rel_path not in seen:
                    seen.add(rel_path)
                    yield rel_path

    for rel_path in swept_paths():
        live = PROJECT_ROOT / rel_path
        if not live.is_file():
            continue
        live_hash = digest(live)
        if live_hash is None:
            continue
        for season in seasons:
            archived = archive / season / rel_path
            if archived.is_file() and digest(archived) == live_hash:
                failures.append(
                    f"[RESET] {rel_path} is byte-identical to "
                    f"archive/{season}/{rel_path}. It is the {season} file, "
                    "not this season's.")
                break
    return failures


def _check_career_honors_agree(warnings):
    """RECORDS must not disagree with LEAGUEHISTORY about who won what.

    LEAGUEHISTORY.xlsx is the only file that counts the two pre-rules seasons,
    so it is the sole source for career titles and playoff championships.
    RECORDS.json carries copies, written by backfill_player_records.py.

    Copies drift. playoff_titles in RECORDS sat at a placeholder 1, 0, 0, 0
    against a true 3, 2, 3, 2 while the backfill only ever copied titles, and
    the 2025-26 power rankings published the placeholder all season. Nothing
    compared the copy to its source, so nothing noticed.
    """
    failures = []
    lh_path = PROJECT_ROOT / "data" / "LEAGUEHISTORY.xlsx"
    records_path = CONFIG_DIR / "RECORDS.json"
    if not (lh_path.is_file() and records_path.is_file()):
        return failures

    try:
        import pandas as pd
        lh = pd.read_excel(lh_path)
        records = json.loads(records_path.read_text(encoding="utf-8"))
    except Exception as e:
        warnings.append(f"[HONORS] could not compare RECORDS to "
                        f"LEAGUEHISTORY: {type(e).__name__}: {e}")
        return failures

    if "manager_name" not in lh.columns:
        failures.append("[HONORS] LEAGUEHISTORY.xlsx has no manager_name column")
        return failures

    source = {}
    for _, row in lh.iterrows():
        mgr = row.get("manager_name")
        if mgr:
            source[mgr] = {
                "titles": row.get("titles_won"),
                "playoff_titles": row.get("playoff_championships"),
                "seasons": row.get("seasons_completed"),
            }

    careers = records.get("all_time", {}).get("manager_careers", {})
    for mgr, stats in careers.items():
        truth = source.get(mgr)
        if not truth:
            failures.append(f"[HONORS] RECORDS has career stats for {mgr}, "
                            f"who has no row in LEAGUEHISTORY.xlsx")
            continue
        for field, column in (("titles", "titles"),
                              ("playoff_titles", "playoff_titles")):
            if field not in stats or truth[column] is None:
                continue
            try:
                have, want = int(stats[field]), int(truth[column])
            except (TypeError, ValueError):
                continue
            if have != want:
                failures.append(
                    f"[HONORS] {mgr}: RECORDS says {field}={have}, "
                    f"LEAGUEHISTORY says {want}. LEAGUEHISTORY is the source "
                    f"of truth; re-run scripts/backfill_player_records.py.")

    # A title per completed season, no more. Playoff championships may be
    # fewer -- 2019-20 was never awarded one -- but never more.
    seasons = {int(v["seasons"]) for v in source.values()
               if v["seasons"] is not None}
    if len(seasons) == 1:
        played = seasons.pop()
        for field, label in (("titles", "titles"),
                             ("playoff_titles", "playoff championships")):
            total = sum(int(v[field]) for v in source.values()
                        if v[field] is not None)
            if total > played:
                failures.append(
                    f"[HONORS] LEAGUEHISTORY awards {total} {label} across "
                    f"{played} completed seasons. There cannot be more than "
                    f"one per season.")
        awarded = sum(int(v["titles"]) for v in source.values()
                      if v["titles"] is not None)
        if awarded < played:
            warnings.append(
                f"[HONORS] LEAGUEHISTORY awards {awarded} regular-season "
                f"titles across {played} completed seasons. Expected one per "
                f"season unless a season was genuinely unawarded.")

    return failures


def _check_stored_standings_reconcile(cfg, warnings):
    """all_standings.json's regular-season finishes must be what the matchups
    and the configured tiebreak produce.

    The history grid used to re-rank on wins alone and print the commissioner
    ahead on every tie (2021-22, 2022-23, through 2025-26). It now reads
    regular_season_rank, which makes that field load-bearing -- so it is
    re-derived here from all_matchups.json with angles.final_order (wins,
    head-to-head among the tied, total points) and must agree, season by
    season, along with each manager's regular-season W-L. Reconciled for all
    nine seasons 2017-18 to 2025-26 on 2026-10-13.
    """
    failures = []
    rules = cfg.get("tiebreaker_rules", {})
    if (rules.get("standings"), rules.get("fallback")) != ("h2h_regular_season", "total_points"):
        failures.append(
            f"[STANDINGS] tiebreaker_rules standings/fallback are "
            f"{rules.get('standings')!r}/{rules.get('fallback')!r}; this check "
            "implements h2h_regular_season then total_points. Teach it the new "
            "rule before trusting regular_season_rank.")
        return failures
    hist = PROJECT_ROOT / "data" / "historical"
    try:
        standings = json.loads((hist / "all_standings.json").read_text(encoding="utf-8"))
        matchups = json.loads((hist / "all_matchups.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        failures.append(f"[STANDINGS] could not read the historical files: {e}")
        return failures
    from modules.angles import final_order
    from modules.data_loader import SEASON_STRUCTURE
    by_season = {}
    for r in standings:
        by_season.setdefault(r["season"], {})[r["manager"]] = r
    for season, rows in sorted(by_season.items()):
        reg_last = (SEASON_STRUCTURE.get(season) or {}).get("regular_through")
        if reg_last is None:
            failures.append(f"[STANDINGS] {season}: season_structure has no "
                            "regular_through, so its standings cannot be checked")
            continue
        games = [m for m in matchups if m["season"] == season]
        reg = [m for m in games if m["week"] <= reg_last]
        derived = final_order(games, reg_last)
        stored = sorted(rows, key=lambda m: rows[m].get("regular_season_rank") or 99)
        if derived != stored:
            failures.append(f"[STANDINGS] {season}: stored regular-season finish "
                            f"{stored}, matchups and tiebreak give {derived}")
        for mgr, r in rows.items():
            w = sum(1 for m in reg if m["winner"] == mgr)
            l = sum(1 for m in reg if m["loser"] == mgr)
            if (r.get("reg_wins"), r.get("reg_losses")) != (w, l):
                failures.append(f"[STANDINGS] {season} {mgr}: stored "
                                f"{r.get('reg_wins')}-{r.get('reg_losses')}, "
                                f"matchups give {w}-{l}")
    return failures


def _check_pre_data_era_reconciles(cfg, warnings):
    """Nine seasons of derived results plus two honoured ones must equal
    LEAGUEHISTORY exactly, for both honours.

    This is the only check that ties the three sources together:

        all_standings.json      nine seasons, derived from Yahoo
        pre_data_era            two seasons, hand-entered
        LEAGUEHISTORY.xlsx      eleven seasons, the honour roll

    Each is maintained separately and any of the three can drift. RECORDS
    carried a note asserting this reconciliation as a settled fact while the
    values it described did not actually match -- a claim about a check
    nothing performed.

    It is also what catches a mis-aimed pre_data_era key. Crediting a
    regular-season title to the playoff column still totals eleven, so a sum
    check alone would pass; only a per-manager comparison fails.
    """
    failures = []
    lh_path = PROJECT_ROOT / "data" / "LEAGUEHISTORY.xlsx"
    standings_path = PROJECT_ROOT / "data" / "historical" / "all_standings.json"
    pre = cfg.get("pre_data_era", {})
    if not (lh_path.is_file() and standings_path.is_file() and pre):
        return failures

    try:
        import pandas as pd
        lh = pd.read_excel(lh_path)
        standings = json.loads(standings_path.read_text(encoding="utf-8"))
    except Exception as e:
        warnings.append(f"[ERA] could not reconcile pre_data_era: "
                        f"{type(e).__name__}: {e}")
        return failures

    derived = {}
    for row in standings:
        mgr = row.get("manager")
        if not mgr:
            continue
        tally = derived.setdefault(mgr, {"titles_won": 0,
                                         "playoff_championships": 0})
        if row.get("regular_season_rank") == 1:
            tally["titles_won"] += 1
        if row.get("playoff_rank") == 1:
            tally["playoff_championships"] += 1

    for _, row in lh.iterrows():
        mgr = row.get("manager_name")
        if not mgr or mgr not in derived:
            continue
        for column in ("titles_won", "playoff_championships"):
            if column not in lh.columns:
                continue
            honored = int(pre.get(column, {}).get(mgr, 0))
            expected = derived[mgr][column] + honored
            try:
                actual = int(row.get(column))
            except (TypeError, ValueError):
                continue
            if actual != expected:
                failures.append(
                    f"[ERA] {mgr} {column}: LEAGUEHISTORY says {actual}, but "
                    f"{derived[mgr][column]} derived from all_standings plus "
                    f"{honored} honoured in pre_data_era is {expected}.")
    return failures


def _check_potw_attribution(warnings):
    """Every Player of the Week must have played for the manager credited.

    POTW_HISTORY is appended to once a week by format_stats_report and then
    never looked at again, so a wrong row survives forever and quietly skews
    the career tallies the newsletter prints. Week 8 of 2025-26 credited
    Stephen Curry to Garrett; Curry played both his games that week for
    Hayden. One award moved between managers and nothing noticed for a year.

    Checked against HISTORICAL_PLAYERLOG, which records who actually started
    whom. Only completed seasons present in the log can be checked.
    """
    failures = []
    potw_path = CONFIG_DIR / "POTW_HISTORY.json"
    log_path = PROJECT_ROOT / "data" / "historical" / "HISTORICAL_PLAYERLOG.json"
    if not (potw_path.is_file() and log_path.is_file()):
        return failures

    try:
        potw = json.loads(potw_path.read_text(encoding="utf-8"))
        rows = json.loads(log_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        warnings.append(f"[POTW] could not verify attribution: "
                        f"{type(e).__name__}: {e}")
        return failures

    if isinstance(rows, dict):
        rows = rows.get("rows", [])

    # (season, week, player) -> the managers he actually played for
    played = {}
    for row in rows:
        season = str(row.get("season_year", ""))
        short = season if "-" in season and len(season) == 7 else ""
        if len(season) == 9 and season[4] == "-":        # 2025-2026
            short = f"{season[:4]}-{season[7:]}"
        key = (short or season, row.get("week"), row.get("player_name"))
        played.setdefault(key, set()).add(row.get("manager"))

    seasons = potw.get("seasons", potw)
    if not isinstance(seasons, dict):
        return failures

    for season, entries in seasons.items():
        if not isinstance(entries, list):
            entries = entries.get("weeks", []) if isinstance(entries, dict) else []
        for entry in entries:
            week, player = entry.get("week"), entry.get("player")
            credited = entry.get("manager")
            if not (week and player and credited):
                continue
            actual = played.get((season, week, player))
            if not actual:
                continue        # season not in the log, or no games recorded
            if credited not in actual:
                failures.append(
                    f"[POTW] {season} week {week}: {player} is credited to "
                    f"{credited}, but the log has him playing for "
                    f"{' and '.join(sorted(a for a in actual if a))}.")
    return failures


def _check_league_keys(cfg, warnings):
    """Yahoo league keys in config must match the ones in the pulled data.

    Eight of the nine were wrong from the first commit -- config claimed
    380.l.23647 for 2017-18 where Yahoo's own team keys say 375.l.132631.
    Nothing noticed because the Yahoo scripts are only run at season
    boundaries, and a wrong key fails as a 404 rather than as bad data.

    data/historical/all_teams.json stores keys of the form
    "<league_key>.t.<n>", pulled from Yahoo, so the league prefix is Yahoo's
    own answer rather than something typed by hand.
    """
    failures = []
    stored = cfg.get("yahoo", {}).get("historical_league_keys", {})
    teams_path = PROJECT_ROOT / "data" / "historical" / "all_teams.json"
    if not (stored and teams_path.is_file()):
        return failures

    try:
        teams = json.loads(teams_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return failures

    for season, entry in sorted(teams.items()):
        if not isinstance(entry, dict) or not entry:
            continue
        prefixes = {k.rsplit(".t.", 1)[0] for k in entry if ".t." in k}
        if len(prefixes) != 1:
            failures.append(
                f"[YAHOO] all_teams.json {season} mixes league keys: "
                f"{sorted(prefixes)}")
            continue
        actual = prefixes.pop()
        listed = stored.get(season)
        if listed is None:
            warnings.append(f"[YAHOO] {season} has team data but no entry in "
                            "historical_league_keys")
        elif listed != actual:
            failures.append(
                f"[YAHOO] historical_league_keys['{season}'] is '{listed}' but "
                f"the pulled team keys say '{actual}'")
    return failures


def _check_schedule_matches_config(cfg, warnings):
    """config/SCHEDULE.json must describe the season league_config names.

    The season reset does not clear SCHEDULE.json -- the new one cannot be
    built until the league exists on Yahoo -- so for the whole preseason the
    live file is the PREVIOUS season's. Nothing used to notice. Six modules
    read week counts out of it, so a stale file silently applied last
    season's 21-week regular season to a 15-week one, and its dates are a
    year off the NBA schedule, which makes every game count zero.

    A failure here is expected during the preseason and is the point: it is a
    to-do that announces itself instead of one that has to be remembered.
    """
    failures = []
    path = PROJECT_ROOT / "config" / "SCHEDULE.json"
    if not path.is_file():
        failures.append("[SCHEDULE] config/SCHEDULE.json does not exist")
        return failures

    try:
        sched = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return [f"[SCHEDULE] config/SCHEDULE.json unreadable: {e}"]

    season = cfg.get("season", {})
    want_long = season.get("current_long")
    got = str(sched.get("season_year", ""))
    if want_long and got != want_long:
        failures.append(
            f"[SCHEDULE] season_year is '{got}' but league_config says "
            f"'{want_long}'. This is last season's schedule: its matchups, "
            "dates and week counts are all wrong for the current season.")

    for field in ("regular_season_weeks", "playoff_start_week", "total_weeks"):
        if field in sched and sched[field] != season.get(field):
            failures.append(
                f"[SCHEDULE] {field}={sched[field]} but league_config says "
                f"{season.get(field)}")

    weeks = sched.get("weeks") or []
    if weeks and season.get("total_weeks") and len(weeks) != season["total_weeks"]:
        failures.append(
            f"[SCHEDULE] has {len(weeks)} weeks, league_config says "
            f"{season['total_weeks']}")

    # Week 1 has to land inside the NBA season the projections will use.
    nba_file = season.get("nba_schedule_file")
    if weeks and nba_file:
        nba_path = PROJECT_ROOT / nba_file
        if not nba_path.is_file():
            failures.append(f"[SCHEDULE] season.nba_schedule_file '{nba_file}' "
                            "does not exist; projections cannot load")
        else:
            try:
                games = json.loads(nba_path.read_text(encoding="utf-8")).get("games", [])
                dates = sorted({g["date"][:10] for g in games if g.get("date")})
                start = str(weeks[0].get("start_date", ""))[:10]
                if dates and start and not (dates[0] <= start <= dates[-1]):
                    failures.append(
                        f"[SCHEDULE] week 1 starts {start}, but the NBA "
                        f"schedule runs {dates[0]} to {dates[-1]}. Every "
                        "team's game count would be zero.")
            except (OSError, json.JSONDecodeError, KeyError):
                warnings.append("[SCHEDULE] could not read the NBA schedule to "
                                "cross-check week 1")

    managers = cfg.get("managers", [])
    named = {m for w in weeks for mu in w.get("matchups", [])
             for m in (mu.get("manager_a"), mu.get("manager_b")) if m}
    unknown = sorted(named - set(managers))
    if unknown:
        failures.append(f"[SCHEDULE] matchups name unknown managers: {unknown}")

    # The regular season must be complete and correctly balanced. The
    # postseason legitimately cannot be: the bracket pairings depend on the
    # final standings, and Yahoo holds the Cup weeks for a bracket of its own
    # until its playoffs are turned off. Those are warnings, not failures.
    from collections import Counter
    reg_last = season.get("regular_season_weeks") or 0
    reg_weeks = [w for w in weeks if (w.get("week") or 0) <= reg_last]
    pairs = Counter()
    for w in reg_weeks:
        if not w.get("matchups"):
            failures.append(
                f"[SCHEDULE] week {w.get('week')} is in the regular season but "
                "has no matchups")
        for mu in w.get("matchups", []):
            a, b = mu.get("manager_a"), mu.get("manager_b")
            if a and b:
                pairs[tuple(sorted((a, b)))] += 1
    meetings = (cfg.get("postseason_format", {}).get("stages", {})
                .get("regular_season", {}).get("meetings_per_opponent"))
    if pairs and meetings:
        off = {f"{a} vs {b}": n for (a, b), n in sorted(pairs.items())
               if n != meetings}
        if off:
            failures.append(
                f"[SCHEDULE] every pair should meet {meetings} times in the "
                f"regular season; these do not: {off}")

    for w in weeks:
        week_no = w.get("week") or 0
        if week_no > reg_last and not w.get("matchups"):
            warnings.append(
                f"[SCHEDULE] week {week_no} has no matchups yet. Bracket and "
                "Cup pairings depend on results, so this is expected until "
                "they are set -- but Yahoo also returns nothing for a week it "
                "is holding for its own playoff bracket.")

    return failures


def _check_season_format(cfg, warnings):
    """Cross-check the week layout, keeper rules and payouts against each other.

    These five numbers -- the last regular-season week, the first playoff
    week, the last week of the season, the round count and the keeper count --
    live in four different places in this file and are read by different
    modules. When they disagree the failure is silent: records get built
    against one boundary and the draft order against another. Checking them
    here is cheap; finding out in February is not.
    """
    failures = []
    season = cfg.get("season", {})
    fmt = cfg.get("postseason_format", {})
    stages = fmt.get("stages", {})
    ls = cfg.get("league_structure", {})
    current = season.get("current")

    # --- roster and round math ---
    roster, il = ls.get("roster_size"), ls.get("il_slots")
    if roster is not None and il is not None:
        if ls.get("total_rounds") != roster - il:
            failures.append(
                f"[CONFIG] league_structure.total_rounds={ls.get('total_rounds')} "
                f"but roster_size - il_slots = {roster - il}; you draft into "
                "every non-IL spot")
        parts = (ls.get("starters", 0), ls.get("bench", 0), il)
        if sum(parts) != roster:
            failures.append(
                f"[CONFIG] starters+bench+il = {sum(parts)} != roster_size {roster}")

    # --- stages tile the season ---
    spans = []
    for name in ("regular_season", "playoffs", "cup"):
        weeks = stages.get(name, {}).get("weeks")
        if not weeks or len(weeks) != 2:
            failures.append(f"[CONFIG] postseason_format.stages.{name}.weeks is missing")
        else:
            spans.append((name, int(weeks[0]), int(weeks[1])))
    if len(spans) == 3:
        if spans[0][1] != 1:
            failures.append("[CONFIG] the regular season must start at week 1")
        for (na, _, la), (nb, fb, _) in zip(spans, spans[1:]):
            if fb != la + 1:
                failures.append(
                    f"[CONFIG] gap or overlap between {na} (ends wk {la}) and "
                    f"{nb} (starts wk {fb})")
        reg_last, season_last = spans[0][2], spans[2][2]
        if season.get("regular_season_weeks") != reg_last:
            failures.append(
                f"[CONFIG] season.regular_season_weeks="
                f"{season.get('regular_season_weeks')} but the regular season "
                f"stage ends at week {reg_last}")
        if season.get("playoff_start_week") != reg_last + 1:
            failures.append(
                f"[CONFIG] season.playoff_start_week="
                f"{season.get('playoff_start_week')} but the regular season "
                f"ends at week {reg_last}")
        if season.get("total_weeks") != season_last:
            failures.append(
                f"[CONFIG] season.total_weeks={season.get('total_weeks')} but "
                f"the Cup ends at week {season_last}")

        # meetings per opponent must fill the regular season, and be odd
        meetings = stages["regular_season"].get("meetings_per_opponent")
        teams = ls.get("num_teams")
        if meetings and teams:
            if meetings * (teams - 1) != reg_last:
                failures.append(
                    f"[CONFIG] {meetings} meetings x {teams - 1} opponents = "
                    f"{meetings * (teams - 1)} weeks, not {reg_last}")
            if meetings % 2 == 0:
                failures.append(
                    f"[CONFIG] meetings_per_opponent={meetings} is even, so a "
                    "season series can end drawn")

    # --- the current season's own entry agrees ---
    entry = cfg.get("season_structure", {}).get(current)
    if not isinstance(entry, dict):
        failures.append(f"[CONFIG] season_structure has no entry for '{current}'")
    elif entry.get("regular_through") != season.get("regular_season_weeks"):
        failures.append(
            f"[CONFIG] season_structure['{current}'].regular_through="
            f"{entry.get('regular_through')} != season.regular_season_weeks="
            f"{season.get('regular_season_weeks')}")

    # --- keepers ---
    kr = cfg.get("keeper_rules", {})
    rule = kr.get("seasons", {}).get(current) or kr.get("default", {})
    total_rounds = ls.get("total_rounds")
    base = rule.get("base")
    bonus = rule.get("cup_winner_bonus", 0)
    if base is None:
        failures.append(f"[CONFIG] keeper_rules has no base keeper count for '{current}'")
    elif total_rounds is not None:
        if base + bonus > total_rounds:
            failures.append(
                f"[CONFIG] {base}+{bonus} keepers exceeds {total_rounds} rounds")
        if bonus == 0:
            # uniform season: the legacy scalars must still agree
            if ls.get("keepers_per_team") != base:
                failures.append(
                    f"[CONFIG] league_structure.keepers_per_team="
                    f"{ls.get('keepers_per_team')} != keeper_rules base {base}")
            if ls.get("total_draft_rounds") != total_rounds - base:
                failures.append(
                    f"[CONFIG] total_draft_rounds={ls.get('total_draft_rounds')} "
                    f"!= {total_rounds} rounds - {base} keepers")

    if "cup_winners" not in kr:
        failures.append("[CONFIG] keeper_rules.cup_winners is missing; nothing "
                        "records who earns the extra keeper")
    elif current in kr["cup_winners"] and kr["cup_winners"][current] is None:
        warnings.append(
            f"[CONFIG] keeper_rules.cup_winners['{current}'] is still null. "
            "Fill it in when the Cup is decided, or the next season's draft "
            "will be built one keeper short.")

    # --- payouts ---
    payouts = cfg.get("payouts", {})
    for stage in stages.values():
        key = stage.get("title_key")
        if key and key not in payouts:
            failures.append(f"[CONFIG] '{key}' has a title but no payouts entry")
    for key, entry in payouts.items():
        if key.startswith("_") or not isinstance(entry, dict):
            continue
        total, per = entry.get("total"), entry.get("per_payer")
        if total is None or per is None:
            continue
        if total != per * 2:
            failures.append(
                f"[CONFIG] payouts.{key}: total {total} != 2 x per_payer {per} "
                "(3rd and 4th each pay)")

    return failures


def _season_window(cfg):
    """(week-1 start, last-week end) as dates from config/SCHEDULE.json.

    None when SCHEDULE.json is missing, unreadable or for a different season
    than league_config -- the date-based checks below then stay quiet, and
    _check_schedule_matches_config reports the mismatch itself.
    """
    from datetime import date
    try:
        with open(PROJECT_ROOT / "config" / "SCHEDULE.json", "r", encoding="utf-8") as f:
            sched = json.load(f)
        current_long = cfg.get("season", {}).get("current_long")
        if current_long and sched.get("season_year") != current_long:
            return None
        weeks = sorted(sched.get("weeks", []), key=lambda w: w["week"])
        return (date.fromisoformat(weeks[0]["start_date"]),
                date.fromisoformat(weeks[-1]["end_date"]))
    except Exception:
        return None


# INJURY_OVERRIDES.json is the only block-structure input the engine has.
# It must be reviewed before Week 1 and kept current through the season.
INJURY_OVERRIDES_DUE_DAYS_BEFORE_WEEK1 = 2   # Sun Oct 18 for a Tue Oct 20 start
INJURY_OVERRIDES_WARN_DAYS_BEFORE_WEEK1 = 14
INJURY_OVERRIDES_MAX_AGE_DAYS = 8
PLAYERLIST_SNAPSHOT_MAX_AGE_DAYS = 8


def _check_override_entries(blob, warnings, today, base=None):
    """Every INJURY_OVERRIDES entry, against the NBA and the schedules.

    THE POLICY (STATUS_2026-10-28): the file describes injuries, not rosters.
    So a name FAILS only when it matches no NBA player at all (the cached
    reference, modules/nba_reference.py: PLAYERLIST, ROSTERS.json and
    basketball-reference's lists), with a typo hint when one is close. An
    entry for a real player on no roster and not in PLAYERLIST is fine and
    inert until he reappears; it gets one line here, not a failure.

    The shape is checked as assertions (modules/injury_entries.shape_problems):
    out_weeks contiguous, return_week one after the last, return_date parses
    and falls in return_week, and with nba_team the two game counts match the
    NBA schedule. No nba_team: a warning that those are unverified. A return
    that has passed: a warning."""
    from datetime import date as _date
    from modules import injury_entries as ie, nba_reference as nr
    base = Path(base or PROJECT_ROOT)
    failures = []
    entries = list(blob.get("players") or [])
    if not entries:
        return failures
    try:
        ref = nr.Reference(base)
    except nr.ReferenceMissing as e:
        return [f"[INJURY] cannot check the names in INJURY_OVERRIDES.json: {e}"]
    for e in entries:
        name = str(e.get("player_name", ""))
        if ref.resolve(name) is None:
            failures.append(f"[INJURY] INJURY_OVERRIDES.json: {ref.unknown_message(name)} "
                            "Every simulation ignores an entry for nobody.")
    inert = [str(e.get("player_name")) for e in entries
             if ref.resolve(str(e.get("player_name"))) is not None
             and not ref.in_league_files(str(e.get("player_name")))]
    if inert:
        # EP1 (12-07): an info line, not a warning: nothing is wrong (STATUS_2026-10-28's policy), and
        # a warning on every run that needs no action hid the ones that do. check_config_integrity
        # moves INFO_PREFIX lines from warnings to its info.
        warnings.append(f"{INFO_PREFIX}[INJURY] {len(inert)} override(s) for players on no roster and not in "
                        f"PLAYERLIST ({', '.join(inert)}): inert until they reappear -- as "
                        "intended (overrides describe injuries, not rosters; 10-28).")
    try:
        schedule = json.loads((base / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))
        from modules import nba_schedule as ns                     # C16: the schedule every reader reads
        nba = ns.read_raw(ns.schedule_path(base))
    except Exception as err:
        return failures + [f"[INJURY] cannot check override shapes: no schedule ({err})"]
    games = ie.team_games(nba)
    for e in entries:
        fail, warn = ie.shape_problems(e, schedule, games, today or _date.today())
        failures += [f"[INJURY] INJURY_OVERRIDES.json {x}" for x in fail]
        warnings += [f"[INJURY] INJURY_OVERRIDES.json {x}" for x in warn]
    return failures


INFO_PREFIX = "[INFO] "     # a line a check reports with no action needed (EP1)


PLAYS_ENTRY_KEYS = ("player_name", "nba_team", "plays_from", "tag_at_entry", "set_at", "set_by")


def _check_plays_entries(blob) -> list:
    """S3 (IA1 decision 8): INJURY_OVERRIDES.json's "plays" list, the shape
    scripts/overrides.py's plays_change writes -- absent, or a list of entries
    with exactly PLAYS_ENTRY_KEYS: a player name, his NBA team (or null when
    the reference had none), plays_from YYYY-MM-DD, the Q/D/O tag the entry
    turns off, set_at an ISO time and set_by. One entry per player (names
    through PlayerIndex). The writer refuses bad entries; this catches a hand
    edit. Every problem is a failure (the engine raises on them anyway)."""
    from datetime import datetime as _dt
    from modules import absence
    from modules.data_loader import PlayerIndex
    plays = blob.get("plays")
    if plays is None:
        return []
    if not isinstance(plays, list):
        return [f"[INJURY] INJURY_OVERRIDES.json \"plays\" must be a list of entries, not "
                f"{type(plays).__name__}"]
    failures, seen = [], PlayerIndex()
    for i, e in enumerate(plays):
        where = f"[INJURY] INJURY_OVERRIDES.json plays[{i}]"
        if not isinstance(e, dict):
            failures.append(f"{where} is not an entry ({type(e).__name__})")
            continue
        name = e.get("player_name")
        if isinstance(name, str) and name.strip():
            where += f" ({name})"
        missing = [k for k in PLAYS_ENTRY_KEYS if k not in e]
        extra = sorted(set(e) - set(PLAYS_ENTRY_KEYS))
        if missing:
            failures.append(f"{where}: missing {', '.join(missing)}")
        if extra:
            failures.append(f"{where}: unknown key(s) {', '.join(extra)}")
        if not (isinstance(name, str) and name.strip()):
            failures.append(f"{where}: player_name must be a name")
        elif seen.get(name) is not None:
            failures.append(f"{where}: a second plays entry for {seen.canonical(name)} (one per player)")
        else:
            seen[name] = True
        team = e.get("nba_team")
        if "nba_team" in e and team is not None and not (isinstance(team, str) and team.strip()):
            failures.append(f"{where}: nba_team must be a team code or null, not {team!r}")
        if "plays_from" in e:
            try:
                absence.parse_plays_from(e["plays_from"], name if isinstance(name, str) else None)
            except ValueError as err:
                failures.append(f"{where}: {err}")
        if "tag_at_entry" in e:
            try:
                if absence.chain_tag(e["tag_at_entry"]) is None:
                    failures.append(f"{where}: tag_at_entry {e['tag_at_entry']!r} is not Q, D or O "
                                    "(a plays entry turns a Q/D/O tag off)")
            except absence.UnmodelledTag as err:
                failures.append(f"{where}: tag_at_entry: {err}")
        if "set_at" in e:
            try:
                _dt.fromisoformat(str(e["set_at"]))
            except ValueError:
                failures.append(f"{where}: set_at {e['set_at']!r} is not an ISO time")
        if "set_by" in e and not (isinstance(e["set_by"], str) and e["set_by"].strip()):
            failures.append(f"{where}: set_by must say who set it")
    return failures


def _check_injury_overrides_current(cfg, warnings, today=None):
    """last_updated is the review stamp. Empty players[] can be legitimate;
    an empty last_updated means nobody looked."""
    from datetime import date, timedelta
    failures = []
    window = _season_window(cfg)
    if window is None:
        return failures
    week1, season_end = window
    today = today or date.today()
    if today > season_end:
        return failures
    due = week1 - timedelta(days=INJURY_OVERRIDES_DUE_DAYS_BEFORE_WEEK1)

    path = PROJECT_ROOT / "config" / "INJURY_OVERRIDES.json"
    try:
        with open(path, "r", encoding="utf-8") as f:
            blob = json.load(f)
        stamp = (blob.get("last_updated") or "").strip()
    except Exception as e:
        failures.append(f"[INJURY] could not read config/INJURY_OVERRIDES.json: {e}")
        return failures

    # Every name must be an NBA player, and every entry well formed.
    failures.extend(_check_override_entries(blob, warnings, today))
    failures.extend(_check_plays_entries(blob))          # S3: IA1's plays list

    if not stamp:
        if today >= week1:
            failures.append(
                "[INJURY] config/INJURY_OVERRIDES.json has never been reviewed "
                f"this season (last_updated is empty) and Week 1 began {week1}. "
                "It is the only block-absence input; every simulator is running "
                "on coin-flip availability alone. Review it and set last_updated "
                "(YYYY-MM-DD).")
        elif today >= week1 - timedelta(days=INJURY_OVERRIDES_WARN_DAYS_BEFORE_WEEK1):
            warnings.append(
                f"[INJURY] config/INJURY_OVERRIDES.json is due {due} "
                f"(two days before Week 1 on {week1}) and has not been "
                "reviewed: last_updated is empty. Becomes a FAILURE on "
                f"{week1}.")
        return failures

    try:
        stamped = date.fromisoformat(stamp[:10])
    except ValueError:
        failures.append(
            f"[INJURY] INJURY_OVERRIDES.json last_updated '{stamp}' is not "
            "YYYY-MM-DD; nothing can tell how stale it is.")
        return failures
    if stamped < week1 - timedelta(days=60):
        failures.append(
            f"[INJURY] INJURY_OVERRIDES.json last_updated {stamped} predates "
            f"this season (Week 1 {week1}). Last season's file survived.")
    elif today >= week1 and (today - stamped).days > INJURY_OVERRIDES_MAX_AGE_DAYS:
        warnings.append(
            f"[INJURY] INJURY_OVERRIDES.json last reviewed {stamped}, "
            f"{(today - stamped).days} days ago. Step 5 is weekly.")
    return failures


def _check_point_in_time_record(cfg, warnings, today=None):
    """The weekly snapshots exist for every week that needed one.

    Two series. point_in_time/report_weekNN/ is written by Step 6 itself; a
    gap means Step 6 ran in --fast or the capture failed. PLAYERLIST_<date>
    is written by check_playerlist --snapshot and is the week-over-week
    baseline. Either gap is permanent once the live files move on.
    """
    from datetime import date
    sys.path.insert(0, str(PROJECT_ROOT))
    from modules.point_in_time import (missing_captures, report_weeks,
                                       missing_outputs, output_drift)
    failures = []
    weeks = report_weeks(PROJECT_ROOT)
    if weeks:
        latest_w = max(weeks)
        lacks = missing_outputs(PROJECT_ROOT, latest_w)
        if lacks:
            warnings.append(
                f"[SNAPSHOT] the week {latest_w} capture has no copy of "
                f"{lacks} -- run Step 6.5 (format_stats_report) so the claim "
                "check can always be re-run against what the writer had.")
        drift = output_drift(PROJECT_ROOT, latest_w)
        if drift:
            warnings.append(
                f"[SNAPSHOT] output/{drift} changed after the week {latest_w} "
                "capture (a re-run or --repro). The capture keeps the version "
                "captured; if the newsletter used the new one, re-run Step 6.")

    missing = missing_captures(PROJECT_ROOT)
    if missing:
        latest = max(report_weeks(PROJECT_ROOT))
        if latest in missing:
            failures.append(
                f"[SNAPSHOT] output/stats_report_week{latest}.json has no "
                f"point-in-time capture. Re-run Step 6 without --fast NOW: "
                "next week's PLAYERLIST and INJURY_OVERRIDES overwrite these "
                "inputs for good.")
        older = [w for w in missing if w != latest]
        if older:
            warnings.append(
                "[SNAPSHOT] no point-in-time capture for report week(s) "
                f"{older}. Those inputs are lost; the lines they priced cannot "
                "be backtested against what the engine knew.")

    window = _season_window(cfg)
    if window is None:
        return failures
    week1, season_end = window
    today = today or date.today()
    if not (week1 <= today <= season_end):
        return failures
    snaps = sorted((PROJECT_ROOT / "config" / "snapshots").glob("PLAYERLIST_*.xlsx"))
    newest = None
    for snap in snaps:
        try:
            d = date.fromisoformat(snap.stem[len("PLAYERLIST_"):][:10])
        except ValueError:
            continue
        newest = d if newest is None or d > newest else newest
    if newest is None:
        warnings.append(
            "[SNAPSHOT] no PLAYERLIST_<date>.xlsx in config/snapshots. Run "
            "python scripts\\check_playerlist.py --snapshot (Step 4.75).")
    elif (today - newest).days > PLAYERLIST_SNAPSHOT_MAX_AGE_DAYS:
        warnings.append(
            f"[SNAPSHOT] newest PLAYERLIST snapshot is {newest}, "
            f"{(today - newest).days} days old. Step 4.75's --snapshot was "
            "skipped; that week's projections are unrecorded.")
    return failures


def _check_nba_schedule_fresh(cfg, warnings, today=None):
    """A3: warn here; Step 6 is where a stale schedule is refused. Reads the
    file Step 6 reads (nba_schedule.schedule_path: the refetched copy when
    there is one, refreshed every night), not season.nba_schedule_file itself
    -- the base file is weeks old by design, and warning on it said Step 6
    would refuse when it would not (11-12)."""
    sys.path.insert(0, str(PROJECT_ROOT))
    from modules.schedule_freshness import stale_problem
    from modules.nba_schedule import schedule_path
    nba_file = cfg.get("season", {}).get("nba_schedule_file")
    if not nba_file:
        return []
    path = schedule_path(PROJECT_ROOT, cfg)
    try:
        sched = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []   # _check_schedule_matches_config reports a missing file
    problem = stale_problem(sched, path, _season_window(cfg), today=today)
    if problem:
        warnings.append(f"[SCHEDULE] {problem} Step 6 will refuse to run.")
    return []


def _check_durability_prior(cfg, warnings):
    """The baseline injury hazard's durability prior must be a PRE-SEASON
    PLAYERLIST snapshot, named in config.

    The GP column means projected games of 82 before week 1 and games of those
    REMAINING after it, so an in-season file as the prior drops the hazard from
    about 16% a game to about 1.5% and switches the injury model off
    (claude/HANDOFF_DURABILITY_PRIOR_2026-10-22.md). This is also what a new
    season has to set: the preseason checklist points this key at that season's
    own snapshot, and these three checks are what notice if it does not.
    """
    sys.path.insert(0, str(PROJECT_ROOT))
    from modules.data_loader import gp_column_is_flat
    import pandas as pd
    out = []
    prior = cfg.get("durability_prior") or {}
    rel = prior.get("snapshot")
    if not rel:
        return ["[DURABILITY] config durability_prior.snapshot is not set: the baseline "
                "injury hazard has no durability prior"]
    path = PROJECT_ROOT / rel
    if not path.is_file():
        return [f"[DURABILITY] durability_prior.snapshot {rel} does not exist. Take a "
                "PLAYERLIST before week 1 (python scripts/check_playerlist.py --snapshot) "
                "and point the key at it"]
    try:
        frame = pd.read_excel(path)
    except Exception as e:
        return [f"[DURABILITY] could not read durability_prior.snapshot {rel}: {e}"]
    if "player_proj_GP" not in frame.columns:
        return [f"[DURABILITY] durability_prior.snapshot {rel} has no player_proj_GP column"]
    flat, shape = gp_column_is_flat(frame["player_proj_GP"])
    if flat:
        out.append(f"[DURABILITY] durability_prior.snapshot {rel} is in-season shaped: "
                   f"{shape['within_one']} of {shape['n']} players ({shape['share']:.0%}) "
                   f"within one game of the median {shape['median']:.0f}. In season Yahoo's "
                   "GP column is games remaining, not a durability forecast -- point the "
                   "key at a snapshot taken before week 1")
    # taken before the season started?
    found = re.search(r"(\d{4}-\d{2}-\d{2})", Path(rel).name)
    starts = [str(w.get("start_date"))[:10] for w in _schedule_weeks() if w.get("start_date")]
    if found and starts:
        taken, week1 = found.group(1), min(starts)
        if taken >= week1:
            out.append(f"[DURABILITY] durability_prior.snapshot {rel} was taken on {taken}, "
                       f"on or after week 1 ({week1}). The prior must predate the season")
    return out


def _schedule_weeks():
    try:
        blob = json.loads((PROJECT_ROOT / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))
        return blob.get("weeks", []) or []
    except (OSError, json.JSONDecodeError):
        return []


# ----------------------------------------------------------------------------
# League state (config/STATE_MANIFEST.json, P2 2026-10-31)
# ----------------------------------------------------------------------------
# The checks below that read the league's state -- files that live in the
# private repo nickrolen/newsletter-state, not in this public one -- with the
# manifest paths each one needs. Two modes, and no third:
#   default            every path must exist; a missing one FAILS ("pull
#                      first"), where these checks used to return quietly;
#   --no-league-state  (the public CI, which has no state) skips exactly these
#                      checks and lists each one in the output.
# tests/test_state_manifest.py pins that every check reading a manifest path
# is listed here and every path listed is a manifest path.
STATE_CHECKS = {
    "_check_no_file_survived_the_reset": ["archive"],
    "_check_career_honors_agree": ["data/LEAGUEHISTORY.xlsx", "config/RECORDS.json"],
    "_check_pre_data_era_reconciles": ["data/LEAGUEHISTORY.xlsx"],
    "_check_potw_attribution": ["config/POTW_HISTORY.json"],
    "_check_injury_overrides_current": ["config/INJURY_OVERRIDES.json", "data/PLAYERLIST.xlsx",
                                        "config/ROSTERS.json"],
    "_check_point_in_time_record": ["config/snapshots/point_in_time"],
}


def _state_gate(no_league_state, skipped):
    """run(check, *args): the check's failures, or [] with the check noted
    in `skipped` under --no-league-state, or one failure naming the missing
    state paths."""
    def run(check, *args):
        need = STATE_CHECKS.get(check.__name__)
        if need is None:
            return check(*args)
        if no_league_state:
            skipped.append(f"[STATE] skipped (--no-league-state): {check.__name__} "
                           f"(reads {', '.join(need)})")
            return []
        missing = [p for p in need if not (PROJECT_ROOT / p).exists()]
        if missing:
            return [f"[STATE] {check.__name__} needs {', '.join(missing)}, which "
                    f"{'is' if len(missing) == 1 else 'are'} not here. Run "
                    "`python scripts/state.py pull` (or pass --no-league-state where there is "
                    "no league state at all: the public CI)"]
        return check(*args)
    return run


def check_config_integrity(verbose=False, no_league_state=False):
    """Verify league_config.json structural invariants."""
    failures = []
    warnings = []
    skipped = []
    state = _state_gate(no_league_state, skipped)

    if not LEAGUE_CONFIG.is_file():
        return {
            "label": "[4/6] Config Integrity",
            "status": "FAIL (config missing)",
            "failures": [f"[CONFIG] {_rel(LEAGUE_CONFIG)}: file does not exist"],
            "warnings": [],
        }

    try:
        with open(LEAGUE_CONFIG, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except json.JSONDecodeError as e:
        return {
            "label": "[4/6] Config Integrity",
            "status": "FAIL (invalid JSON)",
            "failures": [f"[CONFIG] league_config.json: JSON error: {e}"],
            "warnings": [],
        }
    except OSError as e:
        return {
            "label": "[4/6] Config Integrity",
            "status": "FAIL (read error)",
            "failures": [f"[CONFIG] league_config.json: read error: {e}"],
            "warnings": [],
        }

    # Top-level keys
    for key in REQUIRED_CONFIG_KEYS:
        if key not in cfg:
            failures.append(f"[CONFIG] missing required top-level key: '{key}'")

    if failures:
        return {
            "label": "[4/6] Config Integrity",
            "status": f"FAIL ({len(failures)} issue(s))",
            "failures": failures,
            "warnings": warnings,
        }

    managers = cfg.get("managers", [])
    manager_to_team = cfg.get("manager_to_team", {})
    manager_colors = cfg.get("manager_colors", {})
    manager_aliases = cfg.get("manager_aliases", {})
    num_teams = cfg.get("league_structure", {}).get("num_teams")

    if num_teams is not None and len(managers) != num_teams:
        failures.append(
            f"[CONFIG] len(managers)={len(managers)} != "
            f"league_structure.num_teams={num_teams}"
        )

    if len(manager_to_team) != len(managers):
        failures.append(
            f"[CONFIG] len(manager_to_team)={len(manager_to_team)} != "
            f"len(managers)={len(managers)}"
        )

    # alias values should be canonical manager names
    alias_targets = set(manager_aliases.values())

    for mgr in managers:
        if mgr not in manager_to_team:
            failures.append(f"[CONFIG] manager '{mgr}' missing from manager_to_team")
        if mgr not in manager_colors:
            failures.append(f"[CONFIG] manager '{mgr}' missing from manager_colors")
        if mgr not in alias_targets:
            failures.append(
                f"[CONFIG] manager '{mgr}' not referenced as alias target in manager_aliases"
            )

    failures.extend(state(_check_season_format, cfg, warnings))
    failures.extend(state(_check_schedule_matches_config, cfg, warnings))
    failures.extend(state(_check_league_keys, cfg, warnings))
    failures.extend(state(_check_no_file_survived_the_reset, warnings))
    failures.extend(state(_check_career_honors_agree, warnings))
    failures.extend(state(_check_pre_data_era_reconciles, cfg, warnings))
    failures.extend(state(_check_stored_standings_reconcile, cfg, warnings))
    failures.extend(state(_check_potw_attribution, warnings))
    failures.extend(state(_check_injury_overrides_current, cfg, warnings))
    failures.extend(state(_check_point_in_time_record, cfg, warnings))
    failures.extend(state(_check_nba_schedule_fresh, cfg, warnings))
    failures.extend(state(_check_durability_prior, cfg, warnings))

    if failures:
        status = f"FAIL ({len(failures)} issue(s))"
    else:
        status = "ALL CHECKS PASSED"
    if skipped:
        status += f" ({len(skipped)} league-state check(s) skipped)"
    info = [w[len(INFO_PREFIX):] for w in warnings if w.startswith(INFO_PREFIX)]
    return {
        "label": "[4/6] Config Integrity",
        "status": status,
        "failures": failures,
        "warnings": [w for w in warnings if not w.startswith(INFO_PREFIX)],
        "info": skipped + info,
    }


# ----------------------------------------------------------------------------
# Check 5: ASCII Compliance
# ----------------------------------------------------------------------------

def check_ascii_compliance(verbose=False):
    """Scan every .py file for non-ASCII characters."""
    failures = []
    warnings = []
    checked = 0
    clean = 0

    targets = []
    for base in (MODULES_DIR, SCRIPTS_DIR):
        if base.is_dir():
            targets.extend(_walk_files(base, {".py"}))

    for fpath in targets:
        checked += 1
        rel = _rel(fpath)
        try:
            with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
        except Exception as e:
            failures.append(f"[ASCII] {rel}: read error: {e}")
            continue

        non_ascii_lines = []
        for i, line in enumerate(content.split("\n"), 1):
            for ch in line:
                if ord(ch) > 127:
                    non_ascii_lines.append((i, ch))
                    break  # one report per line is enough

        if non_ascii_lines:
            first_line, first_ch = non_ascii_lines[0]
            warnings.append(
                f"[ASCII] {rel}: {len(non_ascii_lines)} non-ASCII char(s) "
                f"(first at line {first_line}, U+{ord(first_ch):04X})"
            )
        else:
            clean += 1
            if verbose:
                print(f"    OK  {rel}")

    status = f"{clean}/{checked} OK"
    if warnings:
        status += f" ({len(warnings)} pre-existing)"
    return {
        "label": "[5/6] ASCII Compliance",
        "status": status,
        "failures": failures,
        "warnings": warnings,
    }


# ----------------------------------------------------------------------------
# Check 6: Golden Master Comparison
# ----------------------------------------------------------------------------

def check_golden_master(verbose=False):
    """Lightweight sanity check on output/stats_report_week22.json vs config."""
    failures = []
    warnings = []

    if not _resolve_golden().is_file():
        return {
            "label": "[6/6] Golden Master",
            "status": "SKIPPED (no stats_report_week22.json)",
            "failures": [],
            "warnings": [],
        }
    if not LEAGUE_CONFIG.is_file():
        return {
            "label": "[6/6] Golden Master",
            "status": "SKIPPED (no league_config.json)",
            "failures": [],
            "warnings": [],
        }

    try:
        with open(_resolve_golden(), "r", encoding="utf-8") as f:
            report = json.load(f)
        with open(LEAGUE_CONFIG, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        return {
            "label": "[6/6] Golden Master",
            "status": "FAIL (load error)",
            "failures": [f"[GOLDEN] load error: {e}"],
            "warnings": [],
        }

    cfg_managers = set(cfg.get("managers", []))

    # playoff_odds.seeds covers all configured managers
    seeds = report.get("playoff_odds", {}).get("seeds", {})
    seed_managers = set(seeds.keys())
    if seed_managers != cfg_managers:
        missing = cfg_managers - seed_managers
        extra = seed_managers - cfg_managers
        if missing:
            failures.append(
                f"[GOLDEN] playoff_odds.seeds missing managers: {sorted(missing)}"
            )
        if extra:
            failures.append(
                f"[GOLDEN] playoff_odds.seeds has unknown managers: {sorted(extra)}"
            )

    # Report cards: every configured manager appears, and has a grade
    cards = report.get("report_cards", [])
    if not isinstance(cards, list) or not cards:
        failures.append("[GOLDEN] report_cards is missing or empty")
    else:
        seen_managers = set()
        for card in cards:
            mgr = card.get("manager")
            if mgr is None:
                failures.append("[GOLDEN] report_cards entry missing 'manager' field")
                continue
            seen_managers.add(mgr)
            # Accept either 'letter_grade' or 'grade'
            grade = card.get("letter_grade", card.get("grade"))
            if grade is None or grade == "":
                failures.append(
                    f"[GOLDEN] report_cards: manager '{mgr}' has missing/None grade"
                )
        missing = cfg_managers - seen_managers
        extra = seen_managers - cfg_managers
        if missing:
            failures.append(
                f"[GOLDEN] report_cards missing managers: {sorted(missing)}"
            )
        if extra:
            failures.append(
                f"[GOLDEN] report_cards has unknown managers: {sorted(extra)}"
            )

    if failures:
        status = f"FAIL ({len(failures)} issue(s))"
    else:
        status = "ALL CHECKS PASSED"
    return {
        "label": "[6/6] Golden Master",
        "status": status,
        "failures": failures,
        "warnings": warnings,
    }


# ----------------------------------------------------------------------------
# Driver
# ----------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Comprehensive project integrity checker."
    )
    parser.add_argument(
        "--baseline", action="store_true",
        help="Update the file-size baseline after a successful run."
    )
    parser.add_argument(
        "--force", action="store_true",
        help="With --baseline: rewrite the baseline even though size checks "
             "failed. For the documented post-season-reset case, where the "
             "failures ARE the stale baseline. Review the list first."
    )
    parser.add_argument(
        "--update-baselines", action="store_true",
        help="By hand, after a deliberate change (EP1): print every size change against the "
             "baseline (a shrink over 30%% marked for review), then write today's sizes. Size "
             "failures don't stop it; any other failure does. Refuses in a GitHub Actions run."
    )
    parser.add_argument(
        "--show-changes", action="store_true",
        help="Print the same list as --update-baselines and write nothing."
    )
    parser.add_argument(
        "--compare-golden", action="store_true",
        help="Also run the golden master comparison."
    )
    parser.add_argument(
        "--verbose", action="store_true",
        help="Show every file checked, not just issues."
    )
    parser.add_argument(
        "--no-league-state", action="store_true",
        help="Skip the checks that read the league's state (config/STATE_MANIFEST.json), "
             "listing each one. For the public CI, which has no state. Without it a missing "
             "state file fails."
    )
    args = parser.parse_args()

    print("=" * 60)
    print("PROJECT INTEGRITY CHECK")
    print("=" * 60)

    results = []
    results.append(check_python_syntax(args.verbose))
    results.append(check_file_baselines(args.verbose))
    results.append(check_import_chain(args.verbose))
    results.append(check_config_integrity(args.verbose, args.no_league_state))
    results.append(check_ascii_compliance(args.verbose))
    if args.compare_golden:
        results.append(check_golden_master(args.verbose))
    else:
        results.append({
            "label": "[6/6] Golden Master",
            "status": "SKIPPED (no --compare-golden flag)",
            "failures": [],
            "warnings": [],
        })

    for r in results:
        print(_fmt_line(r["label"], r["status"]))

    all_warnings = []
    all_failures = []
    for r in results:
        all_warnings.extend(r.get("warnings", []))
        all_failures.extend(r.get("failures", []))

    if all_warnings:
        print("\nWARNINGS:")
        for w in all_warnings:
            print(f"  {w}")

    if all_failures:
        print("\nFAILURES:")
        for f in all_failures:
            print(f"  {f}")

    # Extra info lines (new files, etc.)
    for r in results:
        for line in r.get("info", []):
            print(f"  {line}")

    print()
    print(f"RESULT: {len(all_warnings)} WARNING(S), {len(all_failures)} FAILURE(S)")

    size_check = next((r for r in results if r["label"].startswith("[2/6]")), None)
    if args.show_changes or args.update_baselines:
        current = (size_check or {}).get("current_sizes") or collect_current_sizes()
        print()
        if args.show_changes:
            print_baseline_changes(baseline_changes((load_baseline() or {}).get("sizes", {}), current))
            print("(--show-changes: nothing written)")
        if args.update_baselines:
            return update_baselines(all_failures, current)
        return 1 if all_failures else 0

    # Baseline update happens AFTER all checks, only if no failures
    if args.baseline:
        size_only = all(f.startswith("[SIZE]") for f in all_failures)
        if all_failures and not (args.force and size_only):
            print("\nBaseline NOT updated (failures present). Fix failures and re-run.")
            if size_only:
                print()
                print("All failures are size/existence checks. If they are expected --")
                print("after scripts/start_new_season.py, every deleted output file and")
                print("every emptied config file reports here -- review the list above,")
                print("confirm nothing unexpected is in it, then re-run with:")
                print(f"    {UPDATE_COMMAND}")
            return 1
        if all_failures:
            print(f"\n--force: rewriting the baseline over {len(all_failures)} "
                  f"size failure(s), all of them size/existence checks.")
        baseline_check = next(
            (r for r in results if r["label"].startswith("[2/6]")), None
        )
        current_sizes = baseline_check.get("current_sizes") if baseline_check else None
        if current_sizes is None:
            current_sizes = collect_current_sizes()
        write_baseline(current_sizes)
        print(f"\nBaseline updated: {_rel(BASELINE_FILE)} "
              f"({len(current_sizes)} files recorded)")

    return 1 if all_failures else 0


if __name__ == "__main__":
    sys.exit(main())
