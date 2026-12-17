"""19c: the season reset (modules/season_reset.py, scripts/season_reset.py).

Pinned: the reset never touches the real folder without --real, and a dry
run's child cannot write it; the step log resumes (a failed step runs again,
a done step never does); the config edits change only their keys; 2027-28's
draft shape comes from the config (10 live rounds, the 10th with 3); the
refit sums are exact (math.fsum); every state file has a reset class, and
the cross-season files are carried; the archive copies or moves, and a rerun
finds them there. 17d's refetch skip is in tests/test_nba_schedule.py.
"""
import json
import math
import random
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules import season_reset as R            # noqa: E402
from modules import state_manifest as SM         # noqa: E402

SCRIPT = ROOT / "scripts" / "season_reset.py"


def _sns(root):
    mod = R.load_script("start_new_season", ROOT)
    mod.PROJECT_ROOT = Path(root)
    return mod


def _cfg_text():
    return (ROOT / "config" / "league_config.json").read_text(encoding="utf-8")


def _copy_root(tmp_path, season=None, **edits):
    """A minimal copy: the engine's config (and manifest), the season moved if asked."""
    root = tmp_path / "copy"
    (root / "config").mkdir(parents=True)
    text = _cfg_text()
    cfg = json.loads(text)
    sets = {}
    if season:
        sets[("season", "current")] = season
        sets[("season", "current_long")] = R.long_label(season)
    sets.update(edits.pop("sets", {}))
    adds = edits.pop("adds", {})
    if sets or adds:
        text = R.edit_config_text(text, sets, adds)
    (root / "config" / "league_config.json").write_text(text, encoding="utf-8")
    shutil.copy2(ROOT / "config" / "STATE_MANIFEST.json", root / "config" / "STATE_MANIFEST.json")
    return root, cfg


# ---------------------------------------------------------------------------
# the real folder
# ---------------------------------------------------------------------------

def test_the_real_folder_needs_real_and_real_touches_nothing_else(tmp_path):
    with pytest.raises(R.RealFolderRefused):
        R.resolve_mode(ROOT, real=False, dry_run=True)
    with pytest.raises(R.ResetError):
        R.resolve_mode(None, real=False, dry_run=False)              # neither: refused
    with pytest.raises(R.ResetError):
        R.resolve_mode(tmp_path, real=True, dry_run=False)           # --real elsewhere
    with pytest.raises(R.ResetError):
        R.resolve_mode(tmp_path, real=False, dry_run=True)           # not a copy (no config)
    root, _ = _copy_root(tmp_path)
    assert R.resolve_mode(root, real=False, dry_run=True) == (root.resolve(), "dry")
    assert R.resolve_mode(None, real=True, dry_run=False) == (ROOT, "real")


def test_the_command_refuses_the_real_folder_and_a_bare_run():
    for argv in (["--dry-run", "--root", str(ROOT)], [], ["--real", "--as-of", "2027-04-20"]):
        cp = subprocess.run([sys.executable, str(SCRIPT)] + argv, capture_output=True, text=True, cwd=str(ROOT))
        assert cp.returncode == 1 and "REFUSED" in cp.stdout, (argv, cp.stdout, cp.stderr)


def test_a_dry_runs_child_cannot_write_the_real_folder_and_lists_its_real_reads(tmp_path):
    root, _ = _copy_root(tmp_path)
    probe = ROOT / "_to_delete" / "19c_guard_probe.txt"
    code = f"""
import sys, json, shutil, os
sys.path.insert(0, {str(ROOT)!r})
from modules import season_reset as R
from pathlib import Path
g = R.bind(Path({str(root)!r}), "dry")
out = {{}}
for name, fn in [("open", lambda: open({str(probe)!r}, "w")),
                 ("replace", lambda: os.replace({str(root / 'config' / 'STATE_MANIFEST.json')!r}, {str(probe)!r})),
                 ("copy2", lambda: shutil.copy2({str(root / 'config' / 'STATE_MANIFEST.json')!r}, {str(probe)!r})),
                 ("mkdir", lambda: os.mkdir({str(ROOT / '_to_delete' / '19c_guard_dir')!r}))]:
    try:
        fn(); out[name] = "WROTE"
    except R.RealFolderRefused:
        out[name] = "refused"
open({str(root / 'ok.txt')!r}, "w").write("x")          # the copy itself: allowed
open({str(ROOT / 'config' / 'SCHEDULE.json')!r}).read()     # a real data read: listed
open({str(ROOT / 'modules' / 'season_reset.py')!r}).read()  # code: not listed
from modules import data_loader as DL                        # the copy's config
out["config_from"] = str(Path(DL.__file__).parent.parent)
out["reads"] = sorted(g.reads)
print(json.dumps(out))
"""
    cp = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=str(root))
    assert cp.returncode == 0, cp.stderr
    out = json.loads(cp.stdout.strip().splitlines()[-1])
    assert [out[k] for k in ("open", "replace", "copy2", "mkdir")] == ["refused"] * 4
    assert not probe.exists() and not (ROOT / "_to_delete" / "19c_guard_dir").exists()
    assert (root / "ok.txt").read_text() == "x"
    assert out["reads"] == ["config/SCHEDULE.json"]
    assert Path(out["config_from"]) == root


def test_synthesize_and_make_copy_refuse_the_real_folder(tmp_path):
    with pytest.raises(R.RealFolderRefused):
        R.synthesize_end(ROOT)
    with pytest.raises(R.ResetError):
        R.make_copy(tmp_path / "elsewhere")                          # not under _to_delete/
    with pytest.raises(R.ResetError):
        R.make_copy(ROOT / "_to_delete")                             # not a job folder


# ---------------------------------------------------------------------------
# the config: targeted edits
# ---------------------------------------------------------------------------

def test_config_edits_change_only_their_keys():
    text = _cfg_text()
    cfg = json.loads(text)
    new = R.edit_config_text(text, {("season", "current"): "2027-28", ("yahoo", "current_league_key"): ""},
                             {("keeper_rules", "cup_winners", "2027-28"): None,
                              ("yahoo", "historical_league_keys", "2026-27"): "478.l.16778"})
    a, b = text.splitlines(), new.splitlines()
    import difflib
    changed = [ln for ln in difflib.unified_diff(a, b, lineterm="", n=0)
               if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    assert len(changed) == 10, changed     # each set: -1 +1; each add: the last member -1 +1 (its comma), +1
    got = json.loads(new)
    assert got["season"]["current"] == "2027-28" and got["yahoo"]["current_league_key"] == ""
    assert got["keeper_rules"]["cup_winners"]["2027-28"] is None
    cfg["season"]["current"] = "2027-28"
    cfg["yahoo"]["current_league_key"] = ""
    cfg["keeper_rules"]["cup_winners"]["2027-28"] = None
    cfg["yahoo"]["historical_league_keys"]["2026-27"] = "478.l.16778"
    assert got == cfg
    with pytest.raises(R.ResetError):
        R.edit_config_text(text, adds={("season", "current"): "x"})            # exists
    with pytest.raises(R.ResetError):
        R.edit_config_text(text, sets={("season", "no_such_key"): 1})          # never defaulted
    with pytest.raises(R.ResetError):
        R.edit_config_text(text, sets={("season",): {"a": 1}})                 # one scalar at a time


def test_next_config_moves_the_season_and_nulls_what_needs_an_answer():
    cfg = json.loads(_cfg_text())
    sets, adds = R.next_config_changes(cfg, cfg["season"]["current"])
    new = R.next_season(cfg["season"]["current"])
    assert sets[("season", "current")] == new and sets[("season", "nba_schedule_file")] == f"data/nba_schedule_{new}.json"
    assert sets[("season", "data_era_season_number")] == cfg["season"]["data_era_season_number"] + 1
    assert sets[("season", "league_season_number")] == cfg["season"]["league_season_number"] + 1
    assert sets[("yahoo", "current_league_key")] == ""                  # Yahoo refuses until the gate
    assert sets[("season", "nba_unscheduled_window", "from")] is None
    assert adds[("keeper_rules", "cup_winners", new)] is None
    assert adds[("yahoo", "historical_league_keys", cfg["season"]["current"])] == cfg["yahoo"]["current_league_key"]
    with pytest.raises(R.ResetError):
        R.next_config_changes(cfg, new)                                   # not the config's season


# ---------------------------------------------------------------------------
# the draft shape, from the config
# ---------------------------------------------------------------------------

def _child(root, step, season="2026-27", tmp=None):
    res = Path(tmp or root) / f".{step}.json"
    cp = subprocess.run([sys.executable, str(SCRIPT), "--_child", step, "--root", str(root), "--_mode", "dry",
                         "--_season", season, "--_result", str(res), "--as-of", "2027-04-20"],
                        capture_output=True, text=True, cwd=str(root))
    assert cp.returncode == 0, cp.stdout + cp.stderr
    return json.loads(res.read_text(encoding="utf-8"))


def test_2027_28s_draft_shape_comes_from_the_config(tmp_path):
    root, _ = _copy_root(tmp_path, "2027-28", adds={("keeper_rules", "cup_winners", "2027-28"): None},
                         sets={("keeper_rules", "cup_winners", "2026-27"): "Hayden"})
    rec = _child(root, "draft_shape")
    assert rec["status"] == "done", rec
    d = rec["detail"]
    assert d["live_rounds"] == 10 and d["picks_per_round"] == [4] * 9 + [3]
    assert d["keepers"]["Hayden"] == 6 and d["live_picks"]["Hayden"] == 9
    assert all(d["keepers"][m] == 5 and d["live_picks"][m] == 10 for m in d["keepers"] if m != "Hayden")
    assert (d["live_total"], d["keepers_total"]) == (39, 21)
    assert rec["reads_outside_copy"] == []


def test_a_cup_winner_not_recorded_fails_the_draft_shape(tmp_path):
    root, _ = _copy_root(tmp_path, "2027-28", adds={("keeper_rules", "cup_winners", "2027-28"): None})
    rec = _child(root, "draft_shape")
    assert rec["status"] == "failed" and "picks per round" in rec["reason"], rec


# ---------------------------------------------------------------------------
# the step log: resume
# ---------------------------------------------------------------------------

def test_a_failed_step_runs_again_and_a_done_step_never_does(tmp_path):
    season = json.loads(_cfg_text())["season"]["current"]
    root, _ = _copy_root(tmp_path, sets={("yahoo", "current_league_key"): ""})
    log = {"schema": 1, "season": season, "complete": False,
           "steps": {n: {"status": "done"} for n in ("preflight", "season_over", "outcomes", "rollup_history",
                                                      "leaguehistory", "archive", "reset_files")}}
    R._write_json(R.log_dir(root, season) / "log.json", log)
    lines = []
    R.run(root, "dry", today=date(2027, 4, 20), only=["next_config"], echo=lines.append)
    rec = R.read_log(root, season)["steps"]["next_config"]
    assert rec["status"] == "failed" and "current_league_key is empty" in rec["reason"] and rec["attempts"] == 1
    assert json.loads((root / "config" / "league_config.json").read_text())["season"]["current"] == season
    # fixed: the key is there again; the next run picks the step up
    p = root / "config" / "league_config.json"
    p.write_text(R.edit_config_text(p.read_text(encoding="utf-8"),
                                    {("yahoo", "current_league_key"): "478.l.16778"}), encoding="utf-8")
    R.run(root, "dry", today=date(2027, 4, 20), only=["next_config"], echo=lines.append)
    new = R.next_season(season)
    assert R.closing_season(root) == season                           # the open log keeps the season
    rec = R.read_log(root, season)["steps"]["next_config"]
    assert rec["status"] == "done" and rec["attempts"] == 2
    assert json.loads(p.read_text())["season"]["current"] == new
    before = p.read_text()
    R.run(root, "dry", today=date(2027, 4, 20), only=["next_config"], echo=lines.append)
    assert R.read_log(root, season)["steps"]["next_config"]["attempts"] == 2 and p.read_text() == before


def test_a_step_waits_on_its_needs_and_a_gate_stops_with_its_confirm(tmp_path):
    season = json.loads(_cfg_text())["season"]["current"]
    root, _ = _copy_root(tmp_path)
    lines = []
    R.run(root, "dry", today=date(2027, 4, 20), only=["leaguehistory", "draft_order"],
          echo=lines.append)
    steps = R.read_log(root, season)["steps"]
    assert steps["leaguehistory"] == {"status": "waiting", "on": ["rollup_history"]}
    assert steps["draft_order"]["status"] == "waiting"
    R._write_json(R.log_dir(root, season) / "log.json",
                  {"schema": 1, "season": season, "complete": False,
                   "steps": {"rollup_history": {"status": "done"}}})
    R.run(root, "dry", today=date(2027, 4, 20), only=["leaguehistory"], echo=lines.append)
    rec = R.read_log(root, season)["steps"]["leaguehistory"]
    assert rec["status"] == "stopped" and rec["confirm"] == "leaguehistory" and rec["commands"]
    with pytest.raises(R.ResetError):
        R.confirm(root, season, "not_a_question", True)
    R.confirm(root, season, "leaguehistory", "add")
    assert R.decisions(root, season)["leaguehistory"]["value"] == "add"


def test_every_step_is_described_and_named_once():
    names = [s.name for s in R.STEPS]
    assert len(names) == len(set(names))
    for s in R.STEPS:
        assert s.kind in ("check", "auto", "gate", "nick") and s.reads and s.writes and s.check and s.when, s.name
        assert all(n in names and names.index(n) < names.index(s.name) for n in s.needs), s.name
    plan = R.plan_text()
    for must in ("rollup_history", "leaguehistory", "archive", "outcomes", "draft_shape", "draft_order",
                 "age_curve_refit", "gates", "draft_ovr", "round_values", "nba_seasons_fetch", "nba_drafts_fetch",
                 "schedule", "nba_window", "next_config", "post_reset_checks", "cloud_paused", "cloud_resume"):
        assert must in plan


# ---------------------------------------------------------------------------
# exact sums at the refit
# ---------------------------------------------------------------------------

def test_the_round_values_refit_sums_exactly_in_any_order():
    from modules import draft_values as DV
    import inspect
    src = inspect.getsource(DV._wls_log) + inspect.getsource(DV.round_values) + inspect.getsource(DV.pick_lines)
    assert "math.fsum" in src
    bare = [ln for ln in src.splitlines() if "sum(" in ln and "fsum(" not in ln and "sum(ns)" not in ln]
    assert bare == [], bare                                          # every float sum is fsum
    rng = random.Random(7)
    lines = [{"season": "x", "round": r, "starts": 10, "par": rng.uniform(-300, 900) * 1e3 + 1e-7 * i,
              "fp": rng.uniform(0, 2500) + 0.1 * i} for i in range(80) for r in [1 + i % 9]]
    a = DV.round_values(lines, 10)
    rng.shuffle(lines)
    assert DV.round_values(lines, 10) == a                           # fsum: order can't move a digit


def test_the_age_curve_refit_uses_numpy_and_the_one_fit():
    import inspect
    src = inspect.getsource(R.age_curve_refit)
    assert "SK.fit_age_curve" in src and "SK.age_pairs" in src
    from modules import skill as SK
    assert "np.linalg.lstsq" in inspect.getsource(SK.fit_age_curve)


# ---------------------------------------------------------------------------
# every state file classified; cross-season files carried; the archive
# ---------------------------------------------------------------------------

def test_every_manifest_entry_has_a_reset_class():
    sns = _sns(ROOT)
    man = SM.load(ROOT)
    missing = [f for f in man.files if sns.state_class(f) is None]
    missing += [d for d, _ in man.dirs if sns.state_class(d + "/x") is None]
    missing += [f"{d}/{p}" for d, p, _ in man.patterns if sns.state_class(f"{d}/{p.replace('*', 'Z')}") is None]
    assert missing == [], f"state with no reset class (start_new_season.STATE_CLASSES): {missing}"
    assert {c for c, _ in sns.STATE_CLASSES.values()} <= set(sns.STATE_CLASS_NAMES)
    stale = [k for k in sns.STATE_CLASSES if not (k in man.files or (k.endswith("/") and k[:-1] in dict(man.dirs))
             or (k.rpartition("/")[0], k.rpartition("/")[2]) in {(d, p) for d, p, _ in man.patterns})]
    assert stale == [], f"classes for paths the manifest no longer lists: {stale}"


def test_the_cross_season_files_are_carried_and_the_week_keyed_moved():
    sns = _sns(ROOT)
    for p in ("config/PLAYER_AGES.json", "data/keepability/week05.json", "assets/headshots/x.webp",
              "archive/2025-26/config/RECORDS.json", "output/team_pictures/index.json",
              "data/nba_schedule_2026-27.refetched.json", "data/calibration/published_lines.json",
              "output/nightly_runs.jsonl", "data/newsletter_usage.jsonl",
              "output/injury_ledger.jsonl"):           # IS1: "a grade 2 hamstring: how long?" needs every season
        assert sns.state_class(p)[0] == "carry", p
    for p in ("config/LEAGUE_LORE.json", "data/lore_backups/LEAGUE_LORE_2026-10-12.json"):
        assert sns.state_class(p)[0] == "lore", p
    assert sns.state_class("output/hub_salt.json")[0] == "secret"
    for p in ("output/closing_line_week7.json", "output/live_lines_week3.state.json", "output/move_checklist_week5.json",
              "output/bot_runs/week9/result.json", "output/hub_archive/week01-abc.html", "config/TRADE_BLOCK.json",
              "output/override_history.jsonl", "data/transaction_log.jsonl", "output/tag_records.jsonl",
              "output/auto_newsletter_week3.json"):
        assert sns.state_class(p)[0] == "move", p


def test_the_archive_copies_moves_and_a_rerun_finds_them_there(tmp_path):
    root = tmp_path
    for rel, text in {"config/ROSTERS.json": '{"rosters": {"Nick": []}}',
                      "config/PLAYER_AGES.json": "{}",
                      "output/closing_line_week7.json": '{"w": 7}',
                      "config/TRADE_BLOCK.json": "{}",
                      "output/hub_state.json": "{}",
                      "assets/WEEK3_DRAFT.md": "hi <!-- lore:x --> there"}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    sns = _sns(root)
    res = sns.archive_files("2026-27", execute=True)
    A = root / "archive" / "2026-27"
    assert set(res["moved"]) >= {"output/closing_line_week7.json", "config/TRADE_BLOCK.json", "assets/WEEK3_DRAFT.md"}
    assert set(res["copied"]) >= {"config/ROSTERS.json", "output/hub_state.json"} and res["failed"] == []
    assert not (root / "output/closing_line_week7.json").exists() and (A / "output/closing_line_week7.json").exists()
    assert (root / "config/ROSTERS.json").exists() and (A / "config/ROSTERS.json").exists()
    assert (root / "config/PLAYER_AGES.json").exists() and not (A / "config/PLAYER_AGES.json").exists()
    assert (A / "assets/WEEK3_DRAFT.md").read_text(encoding="utf-8") == "hi  there"
    again = sns.archive_files("2026-27", execute=True)
    assert again["moved"] == [] and again["failed"] == [] and "config/ROSTERS.json" in again["already"]
    (root / "config/ROSTERS.json").write_text('{"rosters": {}}', encoding="utf-8")    # the reset's empty file
    third = sns.archive_files("2026-27", execute=True)
    assert any("config/ROSTERS.json" in f for f in third["failed"])                # never over the season's copy
    assert json.loads((A / "config/ROSTERS.json").read_text())["rosters"] == {"Nick": []}


def test_the_reset_step_names_every_class_writer():
    """reset_files runs start_new_season's Phase 2: every "reset" class has its writer there."""
    sns = _sns(ROOT)
    src = (ROOT / "scripts" / "start_new_season.py").read_text(encoding="utf-8")
    phase2 = src[src.index("def reset_phase("):src.index("# Phase 3")]
    writers = {"data/LINEUPS.xlsx": "LINEUPS.xlsx", "data/PLAYERLOG.xlsx": "PLAYERLOG.xlsx",
               "data/PLAYERLIST.xlsx": "PLAYERLIST.xlsx", "config/ROSTERS.json": "reset_rosters",
               "config/RECORDS.json": "reset_records", "config/INJURY_OVERRIDES.json": "reset_injury_overrides",
               "config/TRANSACTION_RULINGS.json": "reset_transaction_rulings", "config/TRADES.json": "reset_trades",
               "config/RECENT_CONTENT.json": "reset_recent_content", "config/LAST_WEEK_RECAP.md": "reset_last_week_recap",
               "config/POTW_HISTORY.json": "reset_potw_history", "config/LORE_USAGE.json": "reset_lore_usage",
               "config/.leaguehistory_applied_weeks.json": "reset_applied_weeks_ledger",
               "config/GM_JOURNAL.md": "reset_gm_journal"}
    resets = {k for k, (c, _) in sns.STATE_CLASSES.items() if c == "reset"}
    assert resets == set(writers)
    for k, w in writers.items():
        assert w in phase2, (k, w)
