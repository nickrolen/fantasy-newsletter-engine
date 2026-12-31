#!/usr/bin/env python3
"""
start_new_season.py -- Season-reset lifecycle script.

Archives the current season's working files, resets per-season configs to
empty defaults, and moves the season's outputs and week-keyed state into the
archive (19c, 12-08: moved, not copied and deleted -- one rename, nothing
deleted, and a rerun finds them already there). Every state file in
config/STATE_MANIFEST.json has a class here (STATE_CLASSES): reset, move,
copy, carry, lore or secret. modules/season_reset.py runs this as two steps
of the whole season reset (archive, reset_files).

SAFE BY DEFAULT: runs in dry-run mode unless --execute is passed.
Cross-platform: uses pathlib.Path and shutil only (no OS-specific commands).

Usage:
    python scripts/start_new_season.py              # dry-run (shows plan, changes nothing)
    python scripts/start_new_season.py --execute    # actually perform the reset
    python scripts/start_new_season.py --execute --force  # overwrite a differing archived file

The whole reset (history, config, draft, refits, the cloud) is
scripts/season_reset.py; this script is its archive and reset steps.
"""

import argparse
import fnmatch
import json
import os
import re
import shutil
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Resolve project root (one level up from scripts/)
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent

# ---------------------------------------------------------------------------
# Files the script must NEVER touch
# ---------------------------------------------------------------------------
PROTECTED_PATHS = {
    "config/league_config.json",         # manual edit only
    "data/LEAGUEHISTORY.xlsx",           # permanent historical record (archived as snapshot, never modified)
}
PROTECTED_DIRS = {
    "data/historical",                   # append-only historical archive
    "assets/headshots",                  # the headshot library (task 40a): players outlive seasons
}

def is_protected(rel_path_str: str) -> bool:
    """Return True if a path falls under the protected list."""
    normed = rel_path_str.replace("\\", "/")
    if normed in PROTECTED_PATHS:
        return True
    for d in PROTECTED_DIRS:
        if normed.startswith(d + "/") or normed == d:
            return True
    return False

def showcase_newsletters() -> set:
    """Newsletter files index.html links to -- the public GitHub Pages site.

    These live in output/ and match the archive/delete globs, but deleting
    them breaks nickrolen.github.io/fantasy-newsletter-engine and leaves six
    dead links in the repo. They are tracked in git on purpose.

    Derived from index.html rather than hardcoded, so the protection follows
    whatever the site actually references.
    """
    index = PROJECT_ROOT / "index.html"
    if not index.is_file():
        return set()
    try:
        html = index.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    names = set(re.findall(r'[A-Za-z0-9_\-]+\.html', html))
    return {f"output/{n}" for n in names if n.lower() != "index.html"}


def is_nba_schedule(rel_path_str: str) -> bool:
    """Return True for NBA schedule data files (never touched by reset)."""
    normed = rel_path_str.replace("\\", "/")
    return normed.startswith("data/nba_schedule_")


# ---------------------------------------------------------------------------
# Every state file's class at the reset (19c, 12-08)
# ---------------------------------------------------------------------------
# config/STATE_MANIFEST.json lists the league's state; each entry has one class
# here, and tests/test_start_new_season.py fails on a manifest entry without
# one (a file added mid-season must be decided, not left to leak into next
# season). Keys: an exact path, a "dir/" (everything below it) or a manifest
# pattern "dir/name-pattern".
#
#   reset   archived (copied), then reset by a Phase 2 writer
#   move    archived by MOVING it: next season starts with none (week-keyed,
#           or this season's history that next season must not read as its own)
#   copy    archived copy; the live file carries and next season's first run
#           replaces it
#   carry   cross-season by design: not archived, not touched
#   lore    lore-bearing: never opened, never copied by a session, carried
#   secret  never copied or opened, carried
STATE_CLASSES = {
    # -- files
    "data/newsletter_usage.jsonl": ("carry", "the API spend by month; the monthly cap reads it across seasons"),
    "data/LINEUPS.xlsx": ("reset", "the season's lineups: archived, then header only"),
    "data/PLAYERLOG.xlsx": ("reset", "the season's player log: archived, then header only"),
    "data/LEAGUEHISTORY.xlsx": ("copy", "rolled over by season_reset's leaguehistory step; a snapshot is archived"),
    "data/IL_SLOTS.json": ("copy", "who sits in an IL slot now: next season's first sync rewrites it"),
    "data/PLAYERLIST.xlsx": ("reset", "the season's projections: archived, then header only"),
    "data/calibration/published_lines.json": ("carry", "every published line: calibration gains from every season"),
    "config/ROSTERS.json": ("reset", "the season's rosters: archived, then empty"),
    "config/RECORDS.json": ("reset", "season sections emptied; all_time and team_name_history kept"),
    "config/INJURY_OVERRIDES.json": ("reset", "the season's injury entries: archived, then empty"),
    "config/TRANSACTION_RULINGS.json": ("reset", "the season's rulings: archived, then empty"),
    "config/TRADES.json": ("reset", "the trade log emptied; future draft-pick ownership kept"),
    "config/RECENT_CONTENT.json": ("reset", "what recent issues said: archived, then empty"),
    "config/LAST_WEEK_RECAP.md": ("reset", "the last recap: archived, then a placeholder"),
    "config/SEASON_LOG.md": ("move", "AN2: the drafter's season log; next season starts with none"),
    "config/POTW_HISTORY.json": ("reset", "rewritten with every season kept (career leaders)"),
    "config/LEAGUE_LORE.json": ("lore", "the league's memory: never opened, never reset"),
    "config/LORE_USAGE.json": ("reset", "lore-bearing: archived by copy and replaced by an empty ledger, never read"),
    "output/lore_for_drafting.json": ("lore", "the drafting export, regenerated; never opened"),
    "output/keeper_backtest.json": ("carry", "rebuilt at the keepability refit"),
    "output/title_odds_history.jsonl": ("move", "this season's title-odds runs; next season's chart starts empty"),
    "output/ratings_history.jsonl": ("move", "the weekly change reads a line a week back: next season starts its own"),
    "output/awards_history.jsonl": ("move", "per finished week of this season; a run with no file backfills its own"),
    "data/LEAGUE_HISTORY_DETAILED.json": ("carry", "an optional legacy all-time file"),
    "data/player_actuals.json": ("move", "this season's daily points, games and minutes, by date"),
    "data/projection_log.jsonl": ("move", "PC2: this season's projection for each tracked player's games, by date"),
    "data/yahoo_daily.jsonl": ("move", "YD1: Yahoo's own projections this season, by the day they were read"),
    "output/fa_value_ranges.json": ("move", "VTY1: the nightly's Value to you record; next season's first nightly writes its own (a record from another league day is never used)"),
    "output/week_ahead_monday.json": ("move", "HD1: one week's Monday-close numbers for the week-ahead card; next season's first window writes its own"),
    "output/injury_ledger.jsonl": ("carry", "IS1: how long each injury kept a player out, by its shape: every season adds to it; each episode names its season"),
    "output/injury_score.json": ("move", "IJ2: this season's monthly scores of our return dates"),
    "output/injury_drafts.json": ("move", "ID1: this season's drafted injury entries and their cards' states"),
    "output/bets_ledger.json": ("move", "BT1: this season's league-visible bets and their results (archived with the season; the Worker keeps every season, the engine reads only the current one)"),
    "output/trade_ideas.json": ("move", "V3: this season's last trade ideas (a new season's first nightly writes its own; an idea's window is checked before it is shown)"),
    "config/PLAYER_AGES.json": ("carry", "the age cache is cross-season by design"),
    "output/nightly_last.json": ("carry", "the night marker: one league day, read to admit one nightly a night"),
    "output/hub_salt.json": ("secret", "kept so remembered phones stay unlocked; never copied or opened"),
    "output/hub_state.json": ("copy", "the last published payload; next season's first build replaces it"),
    "output/nightly_runs.jsonl": ("carry", "the run record: dated rows, append-only"),
    "data/transaction_log.jsonl": ("move", "rows carry a fantasy_week but no season: next season would count them"),
    "output/mvp_odds.json": ("copy", "replaced by the first nightly that prices"),
    "output/title_odds_latest.json": ("copy", "replaced by the first title-odds run"),
    "output/stakes.json": ("copy", "another season's stakes are 18b's bootstrap (none) until the first pass"),
    "output/tag_records.jsonl": ("move", "read by week: the closing line would find last season's tags"),
    "config/.leaguehistory_applied_weeks.json": ("reset", "the applied-weeks ledger: archived, then empty"),
    "config/MOVE_LEDGER.json": ("move", "rows carry claim and window weeks but no season (19c decision: or carry)"),
    "data/move_ledger_states.jsonl": ("move", "goes with the ledger"),
    "output/override_history.jsonl": ("move", "the closing line replays it against INJURY_OVERRIDES, which the "
                                              "reset empties with no row: the old history would disagree"),
    "output/night_paragraph.json": ("copy", "replaced by the first nightly"),
    "output/nba_injury_reports.jsonl": ("move", "this season's NBA reports"),
    "config/TRADE_BLOCK.json": ("move", "no file is the empty block; load() refuses last season's"),
    "output/trade_block_history.jsonl": ("move", "goes with the block"),
    "config/TEAM_STATUS.json": ("move", "V5: a stance on this season against next; the new season starts with none set (everyone Balanced (not set)); load() refuses last season's file"),
    "config/GM_JOURNAL.md": ("reset", "Nick, 12-03: archive and reset it each season"),
    "output/advice_latest.json": ("copy", "replaced by the first advice run"),
    "output/advice_history.jsonl": ("move", "this season's advice runs; the scorecard is per season"),
    "output/nba_top_night.json": ("copy", "replaced by the first actuals step"),
    "assets/ARCHIVE_DEKS.json": ("move", "the deks of this season's re-rendered issues: goes with the archive"),
    # -- dirs
    "data/lore_backups/": ("lore", "lore backups: never opened"),
    "data/keepability/": ("carry", "how last season's published keep chances get scored (SEASON_RESET step 8)"),
    "config/snapshots/": ("move", "this season's PLAYERLIST snapshots and captures (the pinned prior is copied)"),
    "assets/headshots/": ("carry", "players outlive seasons"),
    "archive/": ("carry", "the archive itself"),
    "output/hub_archive/": ("move", "the newsletter archive is keyed by week: next season's week 1 would "
                                    "conflict (19c decision: or a season-aware archive)"),
    "output/team_pictures/": ("carry", "a cache of the managers' pictures"),
    "output/bot_runs/": ("move", "one folder per window week: next season's week N would read as already run"),
    # -- patterns
    "output/auto_newsletter_week*.json": ("move", "per week"),
    "data/waivers_week*.txt": ("move", "per week"),
    "data/nba_schedule_*.refetched.json": ("carry", "named by season: next season's has its own name"),
    "data/weeklycontextinput_week*.json": ("move", "per week"),
    "config/weeklycontextinput_week*.json": ("move", "per week"),
    "assets/WEEK*_DRAFT.md": ("move", "per issue (lore tags stripped in the archive)"),
    "output/WEEK*_NEWSLETTER*.html": ("move", "per issue (index.html's showcase issues are copied)"),
    "output/WEEK*_NEWSLETTER.pdf": ("move", "per issue"),
    "output/stats_report_week*.json": ("move", "per week"),
    "output/stats_report_week*.md": ("move", "per week"),
    "output/looking_ahead_week*.json": ("move", "per week"),
    "output/claim_check_week*.md": ("move", "per week"),
    "output/advice_preview_week*.html": ("move", "per week"),
    "output/angles_week*.json": ("move", "per week"),
    "output/angles_*.md": ("move", "this season's angles"),
    "output/live_lines_week*.json": ("move", "per week, with each week's .state.json"),
    "output/live_lines_week*.tag_log.jsonl": ("move", "per week"),
    "output/live_lines_week*.winprob.jsonl": ("move", "per week"),
    "output/live_lines_week*.html": ("move", "per week (week 1's two showcase pages are copied)"),
    "output/refresh_service.*": ("move", "this season's refresh log"),
    "output/closing_line_week*.json": ("move", "per week: next season's week N would read as already closed"),
    "output/closing_none_week*.json": ("move", "per week"),
    "output/move_checklist_week*.json": ("move", "per window week"),
    "output/prompts_week*.md": ("move", "per week"),
}
STATE_CLASS_NAMES = ("reset", "move", "copy", "carry", "lore", "secret")


def state_class(rel_path_str: str):
    """(class, why) for a state path, or None when no entry covers it: an
    exact path, else the longest "dir/" above it, else a pattern in its own
    directory."""
    r = rel_path_str.replace("\\", "/").strip("/")
    if r in STATE_CLASSES:
        return STATE_CLASSES[r]
    dirs = [k for k in STATE_CLASSES if k.endswith("/") and r.startswith(k)]
    if dirs:
        return STATE_CLASSES[max(dirs, key=len)]
    parent, _, name = r.rpartition("/")
    for k, v in STATE_CLASSES.items():
        d, _, pat = k.rpartition("/")
        if not k.endswith("/") and "*" in pat and d == parent and fnmatch.fnmatchcase(name, pat):
            return v
    return None


def _manifest():
    sys.path.insert(0, str(SCRIPT_DIR.parent))
    from modules import state_manifest
    base = PROJECT_ROOT if (PROJECT_ROOT / state_manifest.MANIFEST_FILE).is_file() else SCRIPT_DIR.parent
    return state_manifest.load(base)


def is_tracked_exception(rel_path_str: str) -> bool:
    """A manifest public exception: tracked in the engine repo on purpose, so
    archived by copy and never moved (the pinned durability prior, week 1's
    showcase live-line pages)."""
    return rel_path_str.replace("\\", "/") in set(_manifest().public_exceptions)


def state_files_of(classes) -> list:
    """Present state files (Paths) whose class is in `classes`."""
    man = _manifest()
    out = []
    for r in man.present(PROJECT_ROOT):
        c = state_class(r)
        if c is not None and c[0] in classes:
            out.append(PROJECT_ROOT / r)
    return out


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_config() -> dict:
    """Load league_config.json and return the parsed dict."""
    config_path = PROJECT_ROOT / "config" / "league_config.json"
    if not config_path.exists():
        print(f"ERROR: Config file not found: {config_path}")
        sys.exit(1)
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def collect_glob(pattern: str) -> list[Path]:
    """Glob relative to PROJECT_ROOT and return the matching FILES, sorted.

    Directories are dropped: the archive copies with shutil.copy2, which
    raises on a directory, and config/snapshots/ now has a subdirectory
    (point_in_time/) that a recursive pattern walks into.
    """
    return sorted(p for p in PROJECT_ROOT.glob(pattern) if p.is_file())


def rel(path: Path) -> str:
    """Return a clean relative path string from PROJECT_ROOT."""
    return str(path.relative_to(PROJECT_ROOT)).replace("\\", "/")


def _is_draft(path: Path) -> bool:
    return path.parent.name == "assets" and path.name.endswith("_DRAFT.md")


def _strip_lore_tags(text: str) -> str:
    import re
    return re.sub(r"<!--[\s\S]*?-->", "", text)


def verify_copy(src: Path, dst: Path) -> bool:
    """Verify that dst exists and has the same size as src."""
    if not dst.exists():
        return False
    return src.stat().st_size == dst.stat().st_size


def print_header(title: str) -> None:
    """Print a bold section header."""
    print()
    print("=" * 60)
    print(f"  {title}")
    print("=" * 60)


def print_file_list(label: str, paths: list[Path]) -> None:
    """Print a labeled list of files with count."""
    print(f"\n  {label} ({len(paths)} file{'s' if len(paths) != 1 else ''}):")
    for p in paths:
        print(f"    {rel(p)}")


# ---------------------------------------------------------------------------
# Phase 1: ARCHIVE
# ---------------------------------------------------------------------------

def get_archive_files() -> list[Path]:
    """Collect all files to be archived."""
    patterns = [
        "output/stats_report_week*.json",
        "output/stats_report_week*.md",
        "output/looking_ahead_week*.json",
        "output/*.html",
        "assets/WEEK*_DRAFT.md",
        "config/snapshots/**/*",       # incl. point_in_time/report_weekNN/
        "data/waivers_week*.txt",
    ]
    single_files = [
        "config/POTW_HISTORY.json",
        "config/RECENT_CONTENT.json",
        "config/ROSTERS.json",
        "config/TRADES.json",
        "config/INJURY_OVERRIDES.json",
        "config/PROJECTION_OVERRIDES.json",         # this season's patches on Yahoo rows
        "config/TRANSACTION_RULINGS.json",          # this season's commissioner rulings
        "config/RECORDS.json",
        "config/SCHEDULE.json",         # the season actually played; replaced each year
        "config/league_config.json",    # snapshot copy (original is never modified)
        "data/LEAGUEHISTORY.xlsx",      # snapshot copy (original is never modified)
        # Season data files -- MUST be archived before Phase 2 wipes them.
        # If these are missing from the archive and the user hasn't already rolled
        # them into data/historical/, the season's raw data is permanently lost.
        "data/PLAYERLOG.xlsx",          # daily player stat lines
        "data/LINEUPS.xlsx",            # slot-level lineup history (bench/injury metrics)
        "data/PLAYERLIST.xlsx",         # projection snapshot for the season
        # Per-season state that used to survive the reset and leak into the
        # next season. Archived here, reset in Phase 2.
        "config/DRAFT_PICKS_CURRENT.json",          # last season's picks + keeper flags
        "config/LAST_WEEK_RECAP.md",                # final week's reporter's-notebook entry
        "config/.leaguehistory_applied_weeks.json", # per-season applied-weeks ledger
        "config/LORE_USAGE.json",                   # which lore ran, this season (Nick, 11-17)
        "config/GM_JOURNAL.md",                     # the GM's strategy journal, this season (Nick, 12-03)
    ]

    files = []
    for pat in patterns:
        files.extend(collect_glob(pat))

    for sf in single_files:
        p = PROJECT_ROOT / sf
        if p.exists():
            files.append(p)

    # Every state file the classes archive (reset, copy, move): the lists above
    # predate the manifest and stay as they were.
    files.extend(state_files_of(("reset", "copy", "move")))

    # Deduplicate (in case glob patterns overlap) and sort
    files = sorted(set(files))
    return files


def _same_bytes(a: Path, b: Path) -> bool:
    if a.stat().st_size != b.stat().st_size:
        return False
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while True:
            x, y = fa.read(1 << 20), fb.read(1 << 20)
            if x != y:
                return False
            if not x:
                return True


def archive_files(season: str, execute: bool, force: bool = False) -> dict:
    """Phase 1, resumable (19c): copy what stays live, MOVE what next season
    starts without (get_delete_files: one rename each, nothing deleted).

    A file already archived with the same bytes is skipped (a rerun); a file
    whose archived copy DIFFERS refuses unless force -- after Phase 2 the live
    file is the reset one, and copying it over the season's would lose the
    season. Returns {"copied", "moved", "already", "failed"} (lists of paths)."""
    archive_dir = PROJECT_ROOT / "archive" / season
    files = get_archive_files()
    moving = set(get_delete_files())
    out = {"copied": [], "moved": [], "already": [], "failed": []}
    for src in files:
        r = rel(src)
        dst = archive_dir / src.relative_to(PROJECT_ROOT)
        move = src in moving
        if dst.exists() and not force:
            if _is_draft(src):
                same = dst.read_text(encoding="utf-8") == _strip_lore_tags(src.read_text(encoding="utf-8"))
            else:
                same = _same_bytes(src, dst)
            if not same:
                out["failed"].append(f"{r}: its archived copy differs (archive/{season}/{r}); --force to overwrite")
                continue
            if not move:
                out["already"].append(r)
                continue
        if not execute:
            out["moved" if move else "copied"].append(r)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        size = src.stat().st_size
        if move:
            os.replace(src, dst)
            if _is_draft(dst):
                # The lore tags name private lore entries: the archived draft keeps none.
                dst.write_text(_strip_lore_tags(dst.read_text(encoding="utf-8")), encoding="utf-8")
                ok = dst.exists() and not src.exists()
            else:
                ok = dst.exists() and not src.exists() and dst.stat().st_size == size
            (out["moved"] if ok else out["failed"]).append(r)
            continue
        if _is_draft(src):
            clean = _strip_lore_tags(src.read_text(encoding="utf-8"))
            dst.write_text(clean, encoding="utf-8")
            ok = dst.read_text(encoding="utf-8") == clean
        else:
            shutil.copy2(src, dst)
            ok = verify_copy(src, dst)
        (out["copied"] if ok else out["failed"]).append(r)
    return out


def archive_phase(season: str, archive_dir: Path, execute: bool, force: bool) -> bool:
    """Copy (or move) files into archive/<season>/. Returns True on success."""
    files = get_archive_files()

    print_header(f"PHASE 1: ARCHIVE  ->  archive/{season}/")

    if not files:
        print("\n  No files found to archive.")
        return True

    print(f"\n  Archive target: {rel(archive_dir)}")
    moving = set(get_delete_files())
    print_file_list("Files to copy into the archive", [f for f in files if f not in moving])
    print_file_list("Files to MOVE into the archive (next season starts without them)",
                    [f for f in files if f in moving])

    res = archive_files(season, execute, force)
    if res["failed"]:
        print("\n  ARCHIVE REFUSED or FAILED for:")
        for line in res["failed"]:
            print(f"    {line}")
        print("\n  ABORTING. No files have been reset.")
        return False
    if not execute:
        print(f"\n  [DRY-RUN] Would copy {len(res['copied'])} and move {len(res['moved'])} files"
              f" ({len(res['already'])} already archived).")
        return True
    print(f"\n  OK -- copied {len(res['copied'])}, moved {len(res['moved'])}, "
          f"{len(res['already'])} already archived. All verified.")
    return True


# ---------------------------------------------------------------------------
# Phase 2: RESET
# ---------------------------------------------------------------------------

def reset_recent_content(execute: bool) -> None:
    """Reset RECENT_CONTENT.json to empty schema."""
    path = PROJECT_ROOT / "config" / "RECENT_CONTENT.json"
    empty = {"fun_facts": {}, "trade_ideas": {}, "free_agent_recs": {}}
    if execute:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(empty, f, indent=2)
        print(f"    OK  {rel(path)}")
    else:
        print(f"    {rel(path)} -> empty (3 keys, all empty dicts)")


def reset_potw_history(execute: bool) -> None:
    """Carry POTW_HISTORY.json forward -- do NOT empty it.

    The file calls itself all-time history and the formatter feeds it to
    compute_potw_career_stats, but this used to write {"seasons": {}} every
    year. So it had never held more than one season, and the newsletter's
    career Player of the Week leaders were always really single-season
    leaders. Keeping the finished season is the whole point of the file.
    """
    path = PROJECT_ROOT / "config" / "POTW_HISTORY.json"
    existing = {}
    if path.is_file():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = {}

    seasons = existing.get("seasons") or {}
    kept = {k: v for k, v in seasons.items() if v}
    out = {
        "_comment": ("All-time Player of the Week history. The formatter reads "
                     "this at startup and appends the current week's winner "
                     "after each run. Organized by NBA season. Seasons are "
                     "KEPT across the season reset -- that is what makes the "
                     "career leaders career leaders."),
        "seasons": dict(sorted(kept.items())),
    }
    if execute:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
        print(f"    OK  {rel(path)} ({len(kept)} season(s) kept)")
    else:
        print(f"    {rel(path)} -> keeping {len(kept)} season(s): "
              f"{', '.join(sorted(kept)) or 'none'}")


def reset_injury_overrides(execute: bool) -> None:
    """Reset INJURY_OVERRIDES.json to empty schema."""
    path = PROJECT_ROOT / "config" / "INJURY_OVERRIDES.json"
    empty = {"players": [], "last_updated": ""}
    if execute:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(empty, f, indent=2)
        print(f"    OK  {rel(path)}")
    else:
        print(f"    {rel(path)} -> empty players list")


def reset_projection_overrides(execute: bool) -> None:
    """Reset PROJECTION_OVERRIDES.json to an empty list, keeping its comment.

    Each entry patches a row Yahoo had wrong THIS season and carries a review
    date; none of them describes next season's projections.
    """
    path = PROJECT_ROOT / "config" / "PROJECTION_OVERRIDES.json"
    if not path.exists():
        print(f"    SKIP {rel(path)} -- file not found")
        return
    blob = json.loads(path.read_text(encoding="utf-8"))
    empty = {"_comment": blob.get("_comment", ""), "overrides": []}
    if execute:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(empty, f, indent=2)
        print(f"    OK  {rel(path)}")
    else:
        print(f"    {rel(path)} -> empty overrides list")


def reset_transaction_rulings(execute: bool) -> None:
    """Reset TRANSACTION_RULINGS.json to no rulings, keeping its comment.

    Every ruling is dated inside this season's fantasy weeks; next season's
    readers would refuse one they cannot place (transaction_rulings)."""
    path = PROJECT_ROOT / "config" / "TRANSACTION_RULINGS.json"
    if not path.exists():
        print(f"    SKIP {rel(path)} -- file not found")
        return
    blob = json.loads(path.read_text(encoding="utf-8"))
    empty = {"_comment": blob.get("_comment", ""), "rulings": []}
    if execute:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(empty, f, indent=2)
        print(f"    OK  {rel(path)}")
    else:
        print(f"    {rel(path)} -> empty rulings list")


def reset_rosters(execute: bool) -> None:
    """Reset ROSTERS.json to empty schema."""
    path = PROJECT_ROOT / "config" / "ROSTERS.json"
    empty = {
        "_comment": "Current season rosters. Generated by generate_rosters.py or sync_transactions.py.",
        "_generated_from_week": None,
        "rosters": {},
        "_last_sync": None
    }
    if execute:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(empty, f, indent=2)
        print(f"    OK  {rel(path)}")
    else:
        print(f"    {rel(path)} -> empty rosters dict")


def reset_trades(execute: bool, upcoming_draft_year: int = None) -> None:
    """Clear the season's trade log but PRESERVE future draft-pick ownership.

    The trade LOG is per-season and is archived, so it resets. Draft-pick
    OWNERSHIP is not: the file's own _rolling_window_rule says it tracks a
    rolling 3-year window, because managers trade picks for drafts that have
    not happened yet. Those entries have to outlive the season they were
    traded in.

    Wiping them would have destroyed the 2026 ownership needed to set the
    draft order -- 12 entries from five trades -- and the 2027 entries
    alongside it. Yahoo does not track these; they are league bookkeeping and
    exist nowhere else.

    Years strictly BEFORE the upcoming draft are spent and are dropped.
    """
    path = PROJECT_ROOT / "config" / "TRADES.json"
    existing = {}
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                existing = json.load(f)
        except (json.JSONDecodeError, OSError):
            existing = {}

    ownership = existing.get("draft_pick_ownership", {}) or {}
    kept, dropped = {}, []
    for year, entries in ownership.items():
        if year.startswith("_"):
            kept[year] = entries
            continue
        if upcoming_draft_year and year.isdigit() and int(year) < upcoming_draft_year:
            dropped.append(year)
            continue
        kept[year] = entries

    n_picks = sum(len([k for k in v if not k.startswith("_")])
                  for v in kept.values() if isinstance(v, dict))

    reset = {
        "_description": "Trade log and draft pick ownership tracker. Updated after each trade.",
        "_usage": "Used by modules/records_tracker.py and scripts/format_stats_report.py.",
        "_rolling_window_rule": "Draft pick ownership tracks a rolling 3-year window.",
        "trades": [],
        "draft_pick_ownership": kept
    }
    if execute:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(reset, f, indent=2)
        print(f"    OK  {rel(path)} (trades cleared, {n_picks} pick-ownership entries kept"
              + (f", dropped spent year(s) {', '.join(dropped)}" if dropped else "") + ")")
    else:
        print(f"    {rel(path)} -> trades cleared; PRESERVING {n_picks} draft-pick "
              f"ownership entries across years {sorted(k for k in kept if not k.startswith('_'))}"
              + (f"; dropping spent year(s) {dropped}" if dropped else ""))


def reset_records(execute: bool) -> None:
    """Reset RECORDS.json: preserve all_time + team_name_history, reset current-season sections."""
    path = PROJECT_ROOT / "config" / "RECORDS.json"
    if not path.exists():
        print(f"    SKIP {rel(path)} -- file not found")
        return

    with open(path, "r", encoding="utf-8") as f:
        records = json.load(f)

    # Keys we KNOW are all-time / historical -- PRESERVE these
    all_time_keys = {"all_time", "team_name_history"}

    # Keys we KNOW are current-season -- RESET these
    current_season_keys = {
        "season_records",       # current season records
        "h2h_season",           # current season head-to-head
        "h2h_season_ties",      # current season tied weeks, per pair
        "manager_season_totals",# current season totals
        "weekly_scores",        # current season weekly scores
        "season_fppg_stats",    # current season FPPG
        "cumulative_blunders",  # current season blunders
        "single_week_blunders_high",  # current season blunder highs
        "last_updated_week",    # reset to 0
    }

    # Any key not in either set -> preserve + warn
    unknown_keys = set(records.keys()) - all_time_keys - current_season_keys

    if execute:
        new_records = {}
        for k in records:
            if k in all_time_keys:
                new_records[k] = records[k]
            elif k == "last_updated_week":
                new_records[k] = 0
            elif k in current_season_keys:
                new_records[k] = {}
            else:
                # Unknown key -- preserve it for safety
                new_records[k] = records[k]

        with open(path, "w", encoding="utf-8") as f:
            json.dump(new_records, f, indent=2)
        print(f"    OK  {rel(path)} (preserved all_time + team_name_history, reset {len(current_season_keys)} season sections)")
    else:
        print(f"    {rel(path)}:")
        print(f"      PRESERVE: {', '.join(sorted(all_time_keys))}")
        print(f"      RESET:    {', '.join(sorted(current_season_keys))}")

    if unknown_keys:
        print(f"    WARNING -- Unknown keys preserved for manual review: {', '.join(sorted(unknown_keys))}")


def reset_draft_picks_current(execute: bool) -> None:
    """Reset DRAFT_PICKS_CURRENT.json to an empty pick list.

    No script writes this file -- it is maintained by hand after the draft
    (pull_current_draft.py patches all_drafts.json, not this). Leaving last
    season's 52 picks in place would silently feed the wrong draft into
    report_builder and player_card_builder all year, so it is emptied here
    and flagged in the manual checklist.
    """
    path = PROJECT_ROOT / "config" / "DRAFT_PICKS_CURRENT.json"
    empty = {
        "_comment": "Current season draft picks. Keepers occupy the rounds after the drafted rounds -- 2026-27: rounds 1-9 drafted, 10-15 keepers (was 1-7 drafted, 8-13 keepers through 2025-26). Set is_keeper per pick; downstream code splits on that flag, not on a round number. Rebuilt by hand after each draft; merged into all_drafts.json via pull_historical_data.py at season end.",
        "season": "",
        "league_key": "",
        "picks": []
    }
    if execute:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(empty, f, indent=2)
        print(f"    OK  {rel(path)}")
    else:
        print(f"    {rel(path)} -> empty picks list (REBUILD BY HAND after the draft)")


def reset_last_week_recap(execute: bool) -> None:
    """Reset LAST_WEEK_RECAP.md to an empty placeholder.

    The formatter passes this to the drafting session as narrative context.
    A stale recap from last season's final week would seed the Week 1
    newsletter with dead storylines.
    """
    path = PROJECT_ROOT / "config" / "LAST_WEEK_RECAP.md"
    placeholder = (
        "# Last Week Recap\n"
        "\n"
        "*No prior week yet -- this is the first week of the season.*\n"
        "\n"
        "Rewritten after every newsletter (WEEKLY_WORKFLOW.md Step 10a) so the\n"
        "next drafting session has narrative continuity.\n"
    )
    if execute:
        with open(path, "w", encoding="utf-8") as f:
            f.write(placeholder)
        print(f"    OK  {rel(path)}")
    else:
        print(f"    {rel(path)} -> empty placeholder")


def reset_applied_weeks_ledger(execute: bool) -> None:
    """Reset the LEAGUEHISTORY applied-weeks ledger.

    update_leaguehistory.py uses this to avoid double-counting a week. Carrying
    last season's entries forward would make it silently skip the new season's
    weeks if the season keys ever collide.
    """
    path = PROJECT_ROOT / "config" / ".leaguehistory_applied_weeks.json"
    if not path.exists():
        print(f"    SKIP {rel(path)} -- file not found")
        return
    if execute:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({}, f, indent=2)
        print(f"    OK  {rel(path)}")
    else:
        print(f"    {rel(path)} -> empty ledger")


def reset_lore_usage(execute: bool) -> None:
    """Reset the lore-usage ledger (modules/lore_usage) to an empty one.

    Per-season (Nick, 11-17, STATUS item 17): which lore entries ran, by week,
    so the drafting chat prefers ones it has not used lately. Archived in
    Phase 1, emptied here. The ledger is replaced, never read: it is
    lore-bearing (lore only through output/lore_for_drafting.json)."""
    sys.path.insert(0, str(PROJECT_ROOT))
    from modules import lore_usage
    path = lore_usage.path(PROJECT_ROOT)
    if not path.exists():
        print(f"    SKIP {rel(path)} -- file not found")
        return
    if execute:
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"_comment": lore_usage._COMMENT, "weeks": {}}, indent=1) + "\n")
        print(f"    OK  {rel(path)}")
    else:
        print(f"    {rel(path)} -> empty ledger")


def reset_gm_journal(execute: bool) -> None:
    """Reset the GM agent's strategy journal (modules/gm_journal) to an empty
    one: its header, no entries. Per-season (Nick, 12-03: "archive and reset
    it each season"): archived in Phase 1, emptied here through the journal's
    one writer (gm_journal.write_change) with its own render, so the reset
    file is exactly what the Journal: entries read and add to."""
    sys.path.insert(0, str(PROJECT_ROOT))
    from modules import gm_journal
    path = PROJECT_ROOT / gm_journal.JOURNAL
    if not path.exists():
        print(f"    SKIP {rel(path)} -- file not found")
        return
    if execute:
        gm_journal.write_change(PROJECT_ROOT, {"before": path.read_text(encoding="utf-8"),
                                               "after": gm_journal.render([]), "entry": None,
                                               "cause": "season reset"})
        print(f"    OK  {rel(path)}")
    else:
        print(f"    {rel(path)} -> empty journal (its header)")


def reset_excel(filename: str, headers: list[str], execute: bool) -> None:
    """Clear data rows from an Excel file, keeping only the header row."""
    path = PROJECT_ROOT / "data" / filename
    if not path.exists():
        print(f"    SKIP data/{filename} -- file not found")
        return

    if execute:
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(headers)
        wb.save(path)
        wb.close()
        print(f"    OK  data/{filename} (header only, 0 data rows)")
    else:
        print(f"    data/{filename} -> header row preserved, all data rows cleared")


def reset_phase(execute: bool, upcoming_draft_year: int = None) -> None:
    """Reset per-season config files to empty defaults."""
    print_header("PHASE 2: RESET per-season files to empty defaults")

    if not execute:
        print("\n  [DRY-RUN] The following files would be reset:\n")
    else:
        print()

    reset_recent_content(execute)
    reset_potw_history(execute)
    reset_injury_overrides(execute)
    reset_projection_overrides(execute)
    reset_transaction_rulings(execute)
    reset_rosters(execute)
    reset_trades(execute, upcoming_draft_year)
    reset_records(execute)
    reset_draft_picks_current(execute)
    reset_last_week_recap(execute)
    reset_applied_weeks_ledger(execute)
    reset_lore_usage(execute)
    reset_gm_journal(execute)

    playerlog_headers = [
        "season_year", "week", "date", "manager", "fantasy_team",
        "player_name", "nba_team", "positions", "nba_opponent",
        "fantasy_points", "opponent_manager", "source", "notes",
        "is_injured", "started"
    ]
    reset_excel("PLAYERLOG.xlsx", playerlog_headers, execute)

    lineups_headers = [
        "season_year", "week", "date", "manager", "fantasy_team",
        "player_name", "nba_team", "positions", "slot", "nba_opponent",
        "fantasy_points", "source", "notes", "opponent_manager"
    ]
    reset_excel("LINEUPS.xlsx", lineups_headers, execute)

    # PLAYERLIST is a per-season projection snapshot. It was archived but
    # never cleared, so the live file stayed byte-identical to the archived
    # one -- populated, valid-looking, and a season out of date. A Week 1 run
    # would quietly project with last year's numbers instead of failing.
    # format_stats_report already handles an empty one loudly.
    # Full schema. The first truncation of this file dropped player_proj_GP,
    # projectedFPPG and age, which would have silently removed the projection
    # the simulators actually read.
    playerlist_headers = [
        "player_name", "player_nba_team", "player_position(s)",
        "player_total_proj_FP", "player_proj_GP", "projectedFPPG", "age",
    ]
    reset_excel("PLAYERLIST.xlsx", playerlist_headers, execute)


# ---------------------------------------------------------------------------
# Phase 3: DELETE archived output files from working dirs
# ---------------------------------------------------------------------------

def get_delete_files() -> list[Path]:
    """The files Phase 1 MOVES into the archive (19c: moved, not copied and
    deleted): per-season outputs and every "move"-class state file."""
    patterns = [
        "output/stats_report_week*.json",
        "output/stats_report_week*.md",
        "output/looking_ahead_week*.json",
        "output/*.html",
        "assets/WEEK*_DRAFT.md",
        "config/snapshots/**/*",       # incl. point_in_time/report_weekNN/
        "data/waivers_week*.txt",
    ]
    files = []
    for pat in patterns:
        files.extend(collect_glob(pat))
    files.extend(state_files_of(("move",)))

    # Tracked on purpose (the showcase issues index.html links, the manifest's
    # public exceptions): archived by copy, never moved.
    keep = showcase_newsletters() | set(_manifest().public_exceptions)
    files = [f for f in files if rel(f) not in keep]
    return sorted(set(files))


def delete_phase(execute: bool) -> None:
    """Phase 3 (19c): nothing is deleted any more -- Phase 1 moved these files
    into the archive. Reports any still at a live path (written after Phase 1)."""
    print_header("PHASE 3: CHECK nothing left that Phase 1 moves")
    files = get_delete_files()
    if not files:
        print("\n  None left: every per-season output is in the archive.")
        return
    print_file_list("Still at a live path (archive again to move them)" if execute
                    else "Phase 1 would move these", files)


# ---------------------------------------------------------------------------
# Manual checklist
# ---------------------------------------------------------------------------

def check_cup_winner_recorded(config: dict, season: str, execute: bool) -> bool:
    """Refuse to archive a season whose Cup winner has not been written down.

    The Cup winner keeps a sixth player the following season while everyone
    else keeps five. Nothing else in the project derives that -- it is a
    result, and once the season is archived and RECORDS.json is emptied there
    is no cheap way to recover it. If it is missing, next season's draft gets
    built with 20 keepers instead of 21 and a round that should have three
    picks silently gets four.

    Seasons before the Cup existed have nothing to check.
    """
    fmt = config.get("postseason_format", {})
    effective_from = fmt.get("effective_from")
    if not effective_from or str(season) < str(effective_from):
        return True
    if not config.get("postseason_format", {}).get("stages", {}).get("cup"):
        return True

    winners = config.get("keeper_rules", {}).get("cup_winners", {})
    winner = winners.get(season)
    if winner:
        print(f"\n  Cup winner for {season}: {winner} "
              "(keeps a sixth player next season).")
        return True

    print()
    print("!" * 60)
    print(f"  BLOCKED -- the {season} Cup winner is not recorded.")
    print("!" * 60)
    print(f"""
  Set it in config/league_config.json:

      "keeper_rules": {{
          "cup_winners": {{
              "{season}": "<manager who won weeks 22-23>"
          }}
      }}

  Why this blocks the reset rather than warning: the winner keeps a sixth
  player next season and the other three keep five. That asymmetry is what
  build_draft_order and keepers_for() work from. Archiving first empties
  RECORDS.json, and the result is then only recoverable by hand from the
  archive.

  If the Cup genuinely was not played, set it to the string "not played".
""")
    if not execute:
        print("  (dry run -- continuing so you can still preview the plan.)")
        return True
    return False


def print_manual_checklist(season: str) -> None:
    """Print the manual steps the script deliberately does not automate."""
    print_header("MANUAL STEPS TO COMPLETE THE NEW SEASON SETUP")
    print(f"""
  !!! READ FIRST -- DATA LOSS WARNING !!!

  BEFORE running with --execute, complete these steps. Phase 2 truncates
  PLAYERLOG.xlsx and LINEUPS.xlsx to header-only; the archive copies them, but
  the *permanent* historical record lives elsewhere and must be updated by hand:

    1. Append PLAYERLOG data to data/historical/HISTORICAL_PLAYERLOG.json
    2. Append final standings to data/historical/all_standings.json
    3. Update data/LEAGUEHISTORY.xlsx with final records/titles

  AFTER the reset (the script has archived season {season} and reset working files):

    4. Edit config/league_config.json:
       - season.current          -> new season (e.g. "2027-28")
       - season.current_long     -> new long form (e.g. "2027-2028")
       - season.data_era_season_number and season.league_season_number
                                 -> increment both by 1
       - yahoo.current_league_key -> new Yahoo league ID for the new season
       - yahoo.historical_league_keys -> add "{season}" with its league key
       - season.nba_schedule_file -> new filename (e.g. "data/nba_schedule_2027-28.json")
       - season.nba_unscheduled_window -> the new season's NBA Cup knockout dates
                                 (NBA key dates), or null dates if none
       - manager_to_team         -> update if any team names changed
       - season_structure        -> add the new season. Only needed if its
                                    shape differs from postseason_format;
                                    an unlisted season inherits that.
       - keeper_rules.cup_winners -> add the NEW season with null, so the
                                    next reset has somewhere to record it
       - league_structure.keepers_per_team / total_draft_rounds
                                 -> these two scalars describe the current
                                    season and are only meaningful while
                                    every manager keeps the same number.
                                    From 2027-28 they do NOT -- the Cup
                                    winner keeps a sixth. Use keepers_for()
                                    in code; verify_project_integrity checks
                                    the scalars only while they still apply.

       Run `python scripts/verify_project_integrity.py` after editing: it
       cross-checks the week layout, round math, keeper counts and payouts
       against each other and fails on any disagreement.

    5. Fetch the new NBA schedule:
       python scripts/fetch_nba_schedule.py --season <new> --output data/nba_schedule_<new>.json

    6. Create config/SCHEDULE.json for the new season (matchups + dates)

    7. Run the draft pull once the draft happens:
       python scripts/pull_current_draft.py

       NOTE: that script patches data/historical/all_drafts.json only. Nothing
       writes config/DRAFT_PICKS_CURRENT.json -- Phase 2 emptied it, so rebuild
       it by hand from the Yahoo draft results, including the is_keeper flags.
       report_builder and player_card_builder read it all season.
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Archive the current season and prepare the project for a new one.",
        epilog="DEFAULT: dry-run mode. Pass --execute to actually perform the reset."
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually perform the archive/reset/delete (default: dry-run only)"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow overwriting an existing archive/<season>/ folder"
    )
    args = parser.parse_args()

    execute = args.execute
    force = args.force

    # Load config
    config = load_config()
    season = config["season"]["current"]

    archive_dir = PROJECT_ROOT / "archive" / season

    # Banner
    mode = "EXECUTE MODE" if execute else "DRY-RUN MODE (no changes will be made)"
    print()
    print("*" * 60)
    print(f"  SEASON RESET -- {mode}")
    print(f"  Archiving season: {season}")
    print(f"  Archive target:   archive/{season}/")
    print("*" * 60)

    if not execute:
        print("\n  This is a preview. Pass --execute to perform the reset.")

    # Pre-flight: a season result that next season's rules depend on.
    if not check_cup_winner_recorded(config, season, execute):
        print("  ABORTED -- nothing was modified.")
        sys.exit(1)

    # Phase 1: Archive
    ok = archive_phase(season, archive_dir, execute, force)
    if not ok:
        print("\n  ABORTED -- archive phase failed. No files were modified.")
        sys.exit(1)

    # Phase 2: Reset
    # Season "2025-26" is followed by the 2026 draft.
    upcoming_draft_year = None
    try:
        upcoming_draft_year = int(str(season).split("-")[0]) + 1
    except (ValueError, IndexError):
        pass
    reset_phase(execute, upcoming_draft_year)

    # Phase 3: Delete
    delete_phase(execute)

    # Manual checklist (always printed)
    print_manual_checklist(season)

    # Summary
    if execute:
        print("=" * 60)
        print("  SEASON RESET COMPLETE")
        print(f"  Archived season {season} -> archive/{season}/")
        print("  Per-season files reset to empty defaults.")
        print("  Follow the manual checklist above to finish setup.")
        print("=" * 60)
    else:
        print("=" * 60)
        print("  DRY-RUN COMPLETE -- no files were modified.")
        print("  Review the plan above, then run with --execute to proceed.")
        print("=" * 60)
    print()


if __name__ == "__main__":
    main()
