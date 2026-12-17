"""Contract tests for the season-reset script.

The reset runs once a year, which is exactly why it drifts: a file gets added
to the project mid-season, nobody remembers to teach the reset about it, and
the following season silently starts with last season's state in it. That is
what happened to DRAFT_PICKS_CURRENT.json and LAST_WEEK_RECAP.md.

These tests pin two things:
  1. every per-season file the engine reads is either archived+reset, or is
     explicitly listed as intentionally untouched
  2. each reset writer emits a schema its readers actually tolerate
"""
import importlib.util
import json
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent


def _load_script():
    """Load scripts/start_new_season.py directly (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "start_new_season", PROJECT_ROOT / "scripts" / "start_new_season.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def sns(tmp_path, monkeypatch):
    """The script pointed at a throwaway project root, never the real one."""
    mod = _load_script()
    monkeypatch.setattr(mod, "PROJECT_ROOT", tmp_path)
    (tmp_path / "config").mkdir()
    (tmp_path / "data").mkdir()
    return mod


# ---------------------------------------------------------------------------
# Coverage: per-season config files must not survive the reset
# ---------------------------------------------------------------------------

# Files under config/ that are per-season state and MUST be reset each year.
PER_SEASON_CONFIG = {
    "config/RECENT_CONTENT.json",
    "config/POTW_HISTORY.json",
    "config/INJURY_OVERRIDES.json",
    "config/ROSTERS.json",
    "config/TRADES.json",
    "config/RECORDS.json",
    "config/DRAFT_PICKS_CURRENT.json",
    "config/LAST_WEEK_RECAP.md",
    # Which weeks update_leaguehistory has already applied. start_new_season
    # already classifies it per-season (its archive list calls it the
    # "per-season applied-weeks ledger") and reset_applied_weeks_ledger
    # clears it; this set just had not caught up.
    "config/.leaguehistory_applied_weeks.json",
    # Patches on THIS season's Yahoo rows, each with a review date
    # (HANDOFF_STALE_GATES sec.4): archived, then emptied.
    "config/PROJECTION_OVERRIDES.json",
    # The commissioner's rulings on this season's transactions, each dated in
    # this season's weeks (transaction_rulings): archived, then emptied.
    "config/TRANSACTION_RULINGS.json",
    # Which lore entries ran, by week (modules/lore_usage): per-season (Nick,
    # 11-17, STATUS item 17): archived, then emptied.
    "config/LORE_USAGE.json",
    # V5: each manager's team status for THIS season (start_new_season moves it;
    # the new season starts with none set).
    "config/TEAM_STATUS.json",
    # AN2: the newsletter drafter's season log (start_new_season moves it; next season starts with none).
    "config/SEASON_LOG.md",
    # The GM agent's strategy journal (modules/gm_journal): Nick's decisions
    # this season (Nick, 12-03: "archive and reset it each season"): archived,
    # then reset to its header.
    "config/GM_JOURNAL.md",
    # 19c (12-08): the move ledger's rows carry claim and window weeks but no
    # season, so it is archived by MOVING it (STATE_CLASSES "move"): next
    # season's week N can't meet last season's week-N entries. A 19c
    # decision for Nick (the alternative: carry it).
    "config/MOVE_LEDGER.json",
    # The trade block: no file is the empty block, and load() refuses last
    # season's (TRADE_BLOCK_RESULT s.9): moved into the archive.
    "config/TRADE_BLOCK.json",
}

# Files under config/ that deliberately carry across seasons.
CROSS_SEASON_CONFIG = {
    # Which files are league state (P2, 10-31): code-adjacent, not state itself.
    "config/STATE_MANIFEST.json",
    "config/league_config.json",        # league identity; edited by hand
    "config/league_config.json.example",
    # The injury-override template. Documentation, not state: it shows the three
    # entry shapes and which fields are load-bearing, and carries forward.
    "config/INJURY_OVERRIDES.json.example",
    "config/ROOKIE_SEASONS.json",       # append-only reference data
    "config/SCHEDULE.json",             # replaced wholesale for the new season
    "config/.file_baselines.json",      # machine-specific integrity baseline
    # Ages, keyed by Yahoo player id. Deliberately cross-season: the whole
    # point of the cache is that it is not rebuilt every year. Age itself is
    # aged forward by fetch_playerlist when it seeds from an archived
    # spreadsheet.
    "config/PLAYER_AGES.json",
    # League lore is the league's memory across seasons; derived entries
    # recompute from history, written ones are Nick's. Never reset.
    "config/LEAGUE_LORE.json",
    # Keepability v3's fitted coefficients. Refit once a season, AFTER the
    # keepers are chosen (scripts/fit_keepability_v3.py), so it carries through
    # the reset untouched; the weekly build only reads it.
    "config/keepability_v3_params.json",
}


SCRIPT_SRC = (PROJECT_ROOT / "scripts" / "start_new_season.py").read_text(
    encoding="utf-8"
)


def test_every_per_season_config_file_is_archived():
    """A new per-season config file must be added to the archive list.

    get_archive_files() only returns paths that exist on disk, so this asserts
    against the script's own source rather than the filesystem.
    """
    missing = sorted(e for e in PER_SEASON_CONFIG if f'"{e}"' not in SCRIPT_SRC)
    assert missing == [], (
        "per-season config files not archived by start_new_season.py: "
        f"{missing}. Add them to get_archive_files() and give them a reset writer."
    )


def test_config_dir_has_no_unclassified_files():
    """Every real config/ file is knowingly per-season or knowingly not.

    Forces a decision when someone adds a file to config/ mid-season.
    """
    # Backups written by the rollup/rollover/repair scripts are transient
    # artifacts, not configuration, and are gitignored.
    live = {
        f"config/{p.name}"
        for p in (PROJECT_ROOT / "config").iterdir()
        if p.is_file() and p.suffix not in {".bak", ".preRestore"}
    }
    unclassified = sorted(live - PER_SEASON_CONFIG - CROSS_SEASON_CONFIG)
    assert unclassified == [], (
        f"config/ files not classified in this test: {unclassified}. "
        "Decide whether each is per-season (archive + reset it) or cross-season, "
        "then add it to the matching set here."
    )


# ---------------------------------------------------------------------------
# Reset writers emit schemas the readers tolerate
# ---------------------------------------------------------------------------

def test_draft_picks_reset_is_readable_and_empty(sns, tmp_path):
    sns.reset_draft_picks_current(execute=True)
    data = json.loads((tmp_path / "config" / "DRAFT_PICKS_CURRENT.json").read_text())
    # report_builder and player_card_builder both do .get("picks", [])
    assert data.get("picks") == []
    assert data.get("season") == ""
    assert data.get("league_key") == ""


def test_last_week_recap_reset_carries_no_stale_narrative(sns, tmp_path):
    sns.reset_last_week_recap(execute=True)
    text = (tmp_path / "config" / "LAST_WEEK_RECAP.md").read_text(encoding="utf-8")
    assert text.startswith("# Last Week Recap")
    # No manager names, scores, or week numbers left over from last season.
    for manager in ("Nick", "Hayden", "Benton", "Garrett"):
        assert manager not in text


def test_applied_weeks_ledger_reset_is_empty(sns, tmp_path):
    ledger = tmp_path / "config" / ".leaguehistory_applied_weeks.json"
    ledger.write_text(json.dumps({"2025-26": {"applied_weeks": [1, 2, 3]}}))
    sns.reset_applied_weeks_ledger(execute=True)
    assert json.loads(ledger.read_text()) == {}


def test_gm_journal_reset_is_its_header_and_the_journal_still_works(sns, tmp_path):
    """S8: the reset journal is gm_journal's own empty render; it reads as no
    entries, and a Journal: entry adds to it as to any journal."""
    import sys
    from datetime import datetime, timezone
    sys.path.insert(0, str(PROJECT_ROOT))
    from modules import gm_journal as gj
    p = tmp_path / "config" / "GM_JOURNAL.md"
    e = {"at": "2026-11-30 15:00", "tag": "decision", "who": "Nick", "text": "Hold the last add", "issue": 46}
    p.write_text(gj.render([e]), encoding="utf-8", newline="\n")
    assert "config/GM_JOURNAL.md" in {sns.rel(f) for f in sns.get_archive_files()}
    sns.reset_gm_journal(execute=False)
    assert gj.read(tmp_path) == [e]                       # a dry run writes nothing
    sns.reset_gm_journal(execute=True)
    assert p.read_text(encoding="utf-8") == gj.render([]) and gj.read(tmp_path) == []
    assert p.read_text(encoding="utf-8").startswith(gj.TITLE + "\n")
    ch = gj.add_change(tmp_path, gj.parse("Journal: [goal] Win the League Championship"),
                       at=datetime(2027, 10, 20, 18, 0, tzinfo=timezone.utc), issue=101)
    gj.write_change(tmp_path, ch)
    assert [x["issue"] for x in gj.read(tmp_path)] == [101]


def test_gm_journal_reset_skips_when_absent(sns, tmp_path):
    sns.reset_gm_journal(execute=True)
    assert not (tmp_path / "config" / "GM_JOURNAL.md").exists()


def test_applied_weeks_ledger_reset_skips_when_absent(sns, tmp_path):
    sns.reset_applied_weeks_ledger(execute=True)
    assert not (tmp_path / "config" / ".leaguehistory_applied_weeks.json").exists()


# ---------------------------------------------------------------------------
# Dry run must never write
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "writer,filename",
    [
        ("reset_draft_picks_current", "DRAFT_PICKS_CURRENT.json"),
        ("reset_last_week_recap", "LAST_WEEK_RECAP.md"),
    ],
)
def test_dry_run_writes_nothing(sns, tmp_path, writer, filename):
    target = tmp_path / "config" / filename
    target.write_text("ORIGINAL", encoding="utf-8")
    getattr(sns, writer)(execute=False)
    assert target.read_text(encoding="utf-8") == "ORIGINAL"


# ---------------------------------------------------------------------------
# Protected paths stay protected
# ---------------------------------------------------------------------------

def test_historical_record_is_protected(sns):
    for p in (
        "data/historical/all_drafts.json",
        "data/historical/HISTORICAL_PLAYERLOG.json",
        "data/historical",
    ):
        assert sns.is_protected(p), f"{p} must never be touched by the reset"


def test_league_config_and_leaguehistory_are_protected(sns):
    assert sns.is_protected("config/league_config.json")
    assert sns.is_protected("data/LEAGUEHISTORY.xlsx")


def test_nba_schedule_is_never_reset(sns):
    assert sns.is_nba_schedule("data/nba_schedule_2026-27.json")
    assert not sns.is_nba_schedule("data/PLAYERLOG.xlsx")


# ---------------------------------------------------------------------------
# The GitHub Pages showcase must survive the reset
# ---------------------------------------------------------------------------

def test_showcase_newsletters_are_never_deleted(sns, tmp_path):
    """index.html links six newsletters; deleting them breaks the live site.

    They match the output/*.html glob the reset deletes, and they are tracked
    in git on purpose. Phase 3 must archive them and leave them in place.
    """
    (tmp_path / "output").mkdir(parents=True, exist_ok=True)
    (tmp_path / "index.html").write_text(
        '<a href="output/WEEK21_NEWSLETTER.html">wk21</a>'
        '<a href="output/WEEK20_NEWSLETTER.html">wk20</a>', encoding="utf-8")
    for n in ("WEEK20_NEWSLETTER.html", "WEEK21_NEWSLETTER.html",
              "WEEK22_NEWSLETTER.html"):
        (tmp_path / "output" / n).write_text("x", encoding="utf-8")

    keep = sns.showcase_newsletters()
    assert keep == {"output/WEEK21_NEWSLETTER.html", "output/WEEK20_NEWSLETTER.html"}

    doomed = {sns.rel(f) for f in sns.get_delete_files()}
    assert "output/WEEK20_NEWSLETTER.html" not in doomed
    assert "output/WEEK21_NEWSLETTER.html" not in doomed
    # one NOT referenced by index.html is still regenerable output
    assert "output/WEEK22_NEWSLETTER.html" in doomed


def test_showcase_files_are_still_archived(sns, tmp_path):
    """Protected from deletion, but they must still land in the archive."""
    (tmp_path / "output").mkdir(parents=True, exist_ok=True)
    (tmp_path / "index.html").write_text(
        '<a href="output/WEEK21_NEWSLETTER.html">wk21</a>', encoding="utf-8")
    (tmp_path / "output" / "WEEK21_NEWSLETTER.html").write_text("x", encoding="utf-8")
    archived = {sns.rel(f) for f in sns.get_archive_files()}
    assert "output/WEEK21_NEWSLETTER.html" in archived


def test_missing_index_html_protects_nothing_and_does_not_crash(sns):
    assert sns.showcase_newsletters() == set()


def test_index_html_itself_is_not_treated_as_a_newsletter(sns, tmp_path):
    (tmp_path / "index.html").write_text('<a href="index.html">self</a>', encoding="utf-8")
    assert sns.showcase_newsletters() == set()


# ---------------------------------------------------------------------------
# Draft-pick ownership must outlive the season it was traded in
# ---------------------------------------------------------------------------

def test_reset_preserves_future_draft_pick_ownership(sns, tmp_path):
    """Wiping this would destroy data that exists nowhere else.

    Managers trade picks for drafts that have not happened. Yahoo does not
    track those -- they are league bookkeeping. Clearing them at season reset
    would have destroyed the 2026 ownership needed to set the draft order.
    """
    tj = tmp_path / "config" / "TRADES.json"
    tj.write_text(json.dumps({
        "trades": [{"trade_id": 1}],
        "draft_pick_ownership": {
            "_note": "keep me",
            "2026": {"1_Nick": "Benton", "6_Hayden": "Benton"},
            "2027": {"2_Hayden": "Benton"},
        },
    }), encoding="utf-8")

    sns.reset_trades(execute=True, upcoming_draft_year=2026)
    out = json.loads(tj.read_text(encoding="utf-8"))

    assert out["trades"] == [], "the season's trade log is per-season and resets"
    own = out["draft_pick_ownership"]
    assert own["2026"] == {"1_Nick": "Benton", "6_Hayden": "Benton"}
    assert own["2027"] == {"2_Hayden": "Benton"}
    assert own["_note"] == "keep me"


def test_reset_drops_only_already_spent_draft_years(sns, tmp_path):
    tj = tmp_path / "config" / "TRADES.json"
    tj.write_text(json.dumps({
        "trades": [],
        "draft_pick_ownership": {
            "2025": {"1_Nick": "Benton"},      # already drafted, spent
            "2026": {"1_Nick": "Benton"},      # upcoming
            "2027": {"2_Hayden": "Benton"},    # future
        },
    }), encoding="utf-8")
    sns.reset_trades(execute=True, upcoming_draft_year=2026)
    own = json.loads(tj.read_text(encoding="utf-8"))["draft_pick_ownership"]
    assert "2025" not in own, "picks for a draft already held are spent"
    assert set(own) == {"2026", "2027"}


def test_reset_trades_dry_run_writes_nothing(sns, tmp_path):
    tj = tmp_path / "config" / "TRADES.json"
    original = json.dumps({"trades": [{"trade_id": 1}],
                           "draft_pick_ownership": {"2026": {"1_Nick": "Benton"}}})
    tj.write_text(original, encoding="utf-8")
    sns.reset_trades(execute=False, upcoming_draft_year=2026)
    assert tj.read_text(encoding="utf-8") == original


def test_schedule_json_is_archived(sns):
    """SCHEDULE.json describes the season that was played.

    It is replaced wholesale for the new season and is what the draft-order
    script reads back out of the archive, so it has to be archived.
    """
    src = (PROJECT_ROOT / "scripts" / "start_new_season.py").read_text(encoding="utf-8")
    archive_block = src[src.index("def get_archive_files"):src.index("def archive_phase")]
    assert '"config/SCHEDULE.json"' in archive_block


def test_the_age_cache_is_never_reset(sns):
    """PLAYER_AGES.json must survive the season reset.

    Ages are on neither Yahoo's projections page nor the Fantasy API, so they
    are expensive to reacquire. The POTW file taught this lesson the hard way:
    it called itself all-time history and was wiped every single year, so it
    never held more than one season.
    """
    src = (PROJECT_ROOT / "scripts" / "start_new_season.py").read_text(encoding="utf-8")
    # 19c: its one mention is its class in STATE_CLASSES, "carry"
    rest = src[:src.index("STATE_CLASSES = {")] + src[src.index("STATE_CLASS_NAMES = "):]
    for marker in ("PLAYER_AGES", "reset_player_ages"):
        assert marker not in rest, (
            f"start_new_season.py mentions {marker}; the age cache is "
            "cross-season and must not be archived or cleared")
    assert sns.state_class("config/PLAYER_AGES.json")[0] == "carry"


def test_the_lore_usage_ledger_is_reset_to_an_empty_one(tmp_path, monkeypatch):
    """H51 (item 17): the reset writes an empty ledger, which lore_usage
    reads as no usage at all (the file is written, never read here)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("sns", PROJECT_ROOT / "scripts" / "start_new_season.py")
    sns = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sns)
    from modules import lore_usage
    monkeypatch.setattr(sns, "PROJECT_ROOT", tmp_path)
    (tmp_path / "config").mkdir()
    lore_usage.record(tmp_path, "2026-27", 4, ["a", "b"])
    sns.reset_lore_usage(execute=False)
    assert lore_usage.last_used(tmp_path, "2026-27") == {"a": 4, "b": 4}     # a dry run writes nothing
    sns.reset_lore_usage(execute=True)
    assert lore_usage.load(tmp_path)["weeks"] == {}
    assert lore_usage.last_used(tmp_path, "2026-27") == {}
    assert "reset_lore_usage(execute)" in SCRIPT_SRC
