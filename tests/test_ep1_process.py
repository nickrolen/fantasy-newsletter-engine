"""EP1 (12-07): the test suite's process -- the opt-in markers, the yahoo_oauth
skip, the chunk runner's frozen list, the shared source reader, and the
integrity check's deliberate baseline update (claude/HANDOFF_EP1_TESTS_AND_PROCESS_2026-12-07.md).
"""
import configparser
import importlib.util
import json
import re
from pathlib import Path

import pytest

import conftest
import shared_build

ROOT = Path(__file__).resolve().parents[1]


def _vpi():
    spec = importlib.util.spec_from_file_location(
        "vpi_ep1", ROOT / "scripts" / "verify_project_integrity.py")
    v = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v)
    return v


class _Item:
    def __init__(self, *marks):
        self.marks = set(marks)

    def get_closest_marker(self, name):
        return object() if name in self.marks else None


# ---------------------------------------------------------------------------
# 1. the markers
# ---------------------------------------------------------------------------

def test_the_markers_are_registered_and_pytest_ini_names_the_three_commands():
    ini = configparser.ConfigParser()
    ini.read(ROOT / "pytest.ini", encoding="utf-8")
    names = {l.split(":")[0].strip() for l in ini["pytest"]["markers"].splitlines() if l.strip()}
    assert {"slow", "data_check", "cloud_covered", "needs_yahoo_oauth"} <= names
    head = (ROOT / "pytest.ini").read_text(encoding="utf-8")
    for cmd in ('-m "not slow" -n 3', '-m "not slow and not hub_heavy"', "-n 4 -rfE"):
        assert cmd in head, cmd


@pytest.mark.parametrize("marks, expr, out", [
    ({"data_check"}, "not slow", "data_check"),
    ({"data_check"}, None, "data_check"),                      # the full suite leaves it out too
    ({"data_check"}, "data_check", None),
    ({"data_check", "slow"}, "slow or data_check", None),
    ({"cloud_covered", "slow"}, "slow", "cloud_covered"),
    ({"cloud_covered", "slow"}, "cloud_covered", None),
    ({"cloud_covered"}, "not cloud_covered", None),            # named: the expression decides
    ({"slow"}, "not slow", None),
    ({"data_checkx"}, "not slow", None),
])
def test_an_opt_in_test_runs_only_when_its_marker_is_named(marks, expr, out):
    assert conftest.opted_out(_Item(*marks), expr) == out


def test_a_word_inside_another_name_is_not_naming_the_marker():
    assert conftest.opted_out(_Item("data_check"), "my_data_checks") == "data_check"


def test_the_data_check_and_the_cloud_test_carry_their_markers():
    src = (ROOT / "tests" / "test_baseline_hazard.py").read_text(encoding="utf-8")
    for name in ("test_reality_dispersion_and_points_per_started_game_inside_the_historical_bands",
                 "test_reality_miss_rate_inside_the_range_real_seasons_produced",
                 "test_reality_miss_rate_by_week_inside_history_for_the_weeks_not_yet_played",
                 "test_reality_check_fails_with_nobody_ever_hurt"):
        head = src[:src.index(f"def {name}(")].rsplit("\n\n", 1)[-1]
        assert "@pytest.mark.data_check" in head, name
    live = (ROOT / "tests" / "test_advice_live.py").read_text(encoding="utf-8")
    head = live[:live.index("def test_a_nightly_runs_advice_step_on_the_real_state_writes_both_outputs(")]
    assert "@pytest.mark.cloud_covered" in head.rsplit("\n\n", 1)[-1]


# every test that loads scripts/sync_transactions.py (it imports yahoo_oauth at the top)
YAHOO = {
    "test_transaction_log.py": 3, "test_transaction_rulings.py": 1, "test_claim_week_rulings.py": 3,
    "test_league_clock.py": 2, "test_voided_drops.py": 1, "test_h52_closing_at_close.py": 1,
}


def test_the_yahoo_oauth_tests_are_marked():
    for f, n in YAHOO.items():
        src = (ROOT / "tests" / f).read_text(encoding="utf-8")
        assert src.count("@pytest.mark.needs_yahoo_oauth") == n, f


def test_the_yahoo_skip_follows_the_package(monkeypatch):
    monkeypatch.setattr(conftest, "_yahoo_oauth_missing", lambda: True)
    assert "yahoo_oauth is not installed" in conftest.YAHOO_SKIP
    assert conftest._yahoo_oauth_missing() is True
    monkeypatch.undo()
    assert conftest._yahoo_oauth_missing() == (importlib.util.find_spec("yahoo_oauth") is None)


def test_the_hub_heavy_files_exist_once_and_are_hub_page_suites():
    names = conftest.HUB_HEAVY_FILES
    assert len(names) == len(set(names))
    for f in names:
        src = (ROOT / "tests" / f).read_text(encoding="utf-8")
        assert re.search(r"test_hub_v2|hub_v2|hub_state|hub_publish|publish_check", src), f


def test_hub_heavy_is_applied_at_collection():
    src = (ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
    assert "item.add_marker(pytest.mark.hub_heavy)" in src


# ---------------------------------------------------------------------------
# 2. the chunk runner
# ---------------------------------------------------------------------------

def test_a_frozen_list_keeps_each_chunk_the_same_files(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import run_test_chunks as R
    lst = tmp_path / "files.txt"
    lst.write_text("tests/test_b.py\n# a comment\ntests/test_a.py\n\ntests/test_c.py\n", encoding="utf-8")
    monkeypatch.setitem(R.LIST, "path", str(lst))
    assert R.all_files() == ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py"]
    assert R.files_for(1, 2) == ["tests/test_a.py", "tests/test_c.py"]
    assert R.files_for(2, 2) == ["tests/test_b.py"]


# ---------------------------------------------------------------------------
# 3. the shared source reader
# ---------------------------------------------------------------------------

def test_the_shared_sources_are_every_py_file_once():
    got = shared_build.source_texts(ROOT)
    want = sorted(p.relative_to(ROOT).as_posix() for d in ("modules", "scripts")
                  for p in (ROOT / d).rglob("*.py") if "__pycache__" not in p.parts)
    assert list(got) == want
    assert shared_build.source_texts(ROOT) is got                      # read once per process


# ---------------------------------------------------------------------------
# 4. the integrity check's baselines
# ---------------------------------------------------------------------------

def test_baseline_changes_lists_every_kind_and_leaves_scratch_out():
    v = _vpi()
    ch = v.baseline_changes({"a.py": 100, "b.py": 100, "c.py": 100, "gone.md": 5, "_to_delete/x.py": 9},
                            {"a.py": 100, "b.py": 60, "c.py": 150, "new.json": 7, "_to_delete/y.py": 3})
    assert ch["gone"] == ["gone.md"]
    assert ch["shrunk"] == [("b.py", 100, 60, -0.4)]
    assert ch["grown"] == [("c.py", 100, 150, 0.5)]
    assert ch["new"] == [("new.json", 7)]
    lines = []
    review = v.print_baseline_changes(ch, lines.append)
    assert [r[0] for r in review] == ["b.py"]                      # over 30%: marked for review
    assert any("REVIEW" in l and "b.py" in l for l in lines)


def _tmp_project(v, tmp_path, monkeypatch):
    monkeypatch.setattr(v, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(v, "BASELINE_FILE", tmp_path / "config" / ".file_baselines.json")
    (tmp_path / "modules").mkdir()
    (tmp_path / "modules" / "a.py").write_text("x = 1\n" * 50)
    (tmp_path / "modules" / "b.py").write_text("y = 2\n" * 50)
    v.write_baseline(v.collect_current_sizes())


def test_a_size_failure_names_the_update_command(tmp_path, monkeypatch):
    v = _vpi()
    _tmp_project(v, tmp_path, monkeypatch)
    (tmp_path / "modules" / "b.py").write_bytes(b"y = 2\n")      # rewritten on purpose (bytes: Windows text mode writes CRLF)
    r = v.check_file_baselines()
    assert r["failures"] and all(f.startswith("[SIZE]") for f in r["failures"])
    assert any(v.UPDATE_COMMAND in line for line in r["info"])
    assert v.UPDATE_COMMAND == "python scripts\\verify_project_integrity.py --update-baselines"


def test_update_baselines_writes_over_size_failures_and_prints_them(tmp_path, monkeypatch):
    v = _vpi()
    _tmp_project(v, tmp_path, monkeypatch)
    (tmp_path / "modules" / "b.py").write_bytes(b"y = 2\n")      # bytes: Windows text mode writes CRLF
    (tmp_path / "modules" / "a.py").unlink()
    r = v.check_file_baselines()
    lines = []
    assert v.update_baselines(r["failures"], r["current_sizes"], environ={}, echo=lines.append) == 0
    assert any("GONE    modules/a.py" in l for l in lines)
    assert any("SHRUNK  modules/b.py" in l and "REVIEW" in l for l in lines)
    assert v.check_file_baselines()["failures"] == []
    blob = json.loads(v.BASELINE_FILE.read_text(encoding="utf-8"))
    assert blob["sizes"] == {"modules/b.py": 6}


def test_update_baselines_never_runs_in_a_run_or_over_other_failures(tmp_path, monkeypatch):
    v = _vpi()
    _tmp_project(v, tmp_path, monkeypatch)
    before = v.BASELINE_FILE.read_bytes()
    (tmp_path / "modules" / "b.py").write_bytes(b"y = 2\n")      # bytes: Windows text mode writes CRLF
    r = v.check_file_baselines()
    out = []
    assert v.update_baselines(r["failures"], r["current_sizes"], environ={"GITHUB_ACTIONS": "true"},
                              echo=out.append) == 1
    assert v.update_baselines(r["failures"] + ["[SYNTAX] modules/b.py: invalid syntax"], r["current_sizes"],
                              environ={}, echo=out.append) == 1
    assert v.BASELINE_FILE.read_bytes() == before


def test_the_inert_override_line_is_info_not_a_warning(monkeypatch):
    v = _vpi()
    line = f"{v.INFO_PREFIX}[INJURY] 2 override(s) for players on no roster and not in PLAYERLIST (A, B): inert"
    for name in ("_check_season_format", "_check_schedule_matches_config", "_check_league_keys",
                 "_check_no_file_survived_the_reset", "_check_career_honors_agree",
                 "_check_pre_data_era_reconciles", "_check_stored_standings_reconcile",
                 "_check_potw_attribution", "_check_point_in_time_record", "_check_nba_schedule_fresh",
                 "_check_durability_prior"):
        monkeypatch.setattr(v, name, lambda *a: [])

    def injury(cfg, warnings, today=None):
        warnings.append(line)
        warnings.append("[INJURY] a real warning")
        return []
    monkeypatch.setattr(v, "_check_injury_overrides_current", injury)
    r = v.check_config_integrity()
    assert r["warnings"] == ["[INJURY] a real warning"]
    assert line[len(v.INFO_PREFIX):] in r["info"]
    src = (ROOT / "scripts" / "verify_project_integrity.py").read_text(encoding="utf-8")
    assert 'warnings.append(f"{INFO_PREFIX}[INJURY] {len(inert)} override(s)' in src
