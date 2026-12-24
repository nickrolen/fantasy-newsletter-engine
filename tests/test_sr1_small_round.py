"""The small round of 12-24: the one rule for a week's end odds, and the cloud's pinned versions.
(The pricing cards' change is in deploy/gm-worker/test/sr1.test.js and tests/test_gm_trade.py's world; the
score note in tests/test_fx3_records.py.)"""
import re
from pathlib import Path

import pytest

import hub_v2_league_fixture as LF
from modules import title_odds_history as toh
from modules.hub_v2 import data as D, manager as MG

ROOT = Path(__file__).resolve().parents[1]
STATE_REPO = ROOT / "deploy" / "state-repo"
ENDS = {7: "2026-12-06", 8: "2026-12-20", 9: "2026-12-27"}


def _row(rid, week, as_of, a):
    return {"run_id": rid, "week": week, "as_of": as_of, "title_odds": {"A": a, "B": 100.0 - a}}


def _odds(rows, ends=ENDS):
    return {w: r["title_odds"]["A"] for w, r in toh.week_rows(rows, ends=ends).items()}


SUNDAY = _row("sun", 8, "2026-12-20T09:35:00-08:00", 57.0)
MONDAY = _row("mon", 9, "2026-12-21T00:07:00-08:00", 64.1)
BUILD = _row("build", 8, "2026-12-21T12:10:00-08:00", 57.5)


# ------------------------------------------------------- a week's end odds

def test_the_published_number_stands_for_the_week():
    # the build priced week 8 on Monday, after the nightly had already moved on to week 9
    assert _odds([SUNDAY, MONDAY, BUILD]) == {8: 57.5, 9: 64.1}


def test_before_the_build_the_first_run_after_the_weeks_games_stands_in():
    later = _row("tue", 9, "2026-12-22T00:07:00-08:00", 70.0)
    assert _odds([SUNDAY, MONDAY, later]) == {8: 64.1, 9: 70.0}
    assert _odds([SUNDAY, later, MONDAY])[8] == 64.1                       # the first by time, not by file order
    assert _odds([SUNDAY]) == {8: 57.0}                                    # nothing after it yet: its own last run


def test_a_run_more_than_a_week_on_never_stands_in():
    assert _odds([SUNDAY, _row("d7", 9, "2026-12-27T00:07:00-08:00", 70.0)])[8] == 70.0
    assert _odds([SUNDAY, _row("d8", 9, "2026-12-28T00:07:00-08:00", 70.0)])[8] == 57.0


def test_without_the_weeks_days_it_is_the_weeks_last_run():
    assert _odds([SUNDAY, MONDAY], ends=None) == {8: 57.0, 9: 64.1}


def test_rows_without_the_odds_or_a_week_are_passed_over():
    bare = {"run_id": "x", "week": 8, "as_of": "2026-12-21T13:00:00-08:00"}
    weekless = {k: v for k, v in _row("y", 8, "2026-12-21T13:00:00-08:00", 1.0).items() if k != "week"}
    assert _odds([BUILD, bare, weekless]) == {8: 57.5}


def test_the_weeks_days_come_from_the_schedule(tmp_path):
    assert toh.week_end_days(tmp_path) == {}
    ends = toh.week_end_days(ROOT)
    assert ends[8] == "2026-12-20" and ends[9] == "2026-12-27"


def test_homes_line_keeps_the_live_run_for_this_week_and_the_rule_for_the_rest():
    got = D.odds_by_week([SUNDAY, MONDAY], "title_odds", {"week": 9, "title_odds": {"A": 53.4, "B": 46.6}}, ENDS)
    assert {w: v["A"] for w, v in got.items()} == {8: 64.1, 9: 53.4}


def test_every_reader_uses_the_one_rule():
    for f in ("modules/hub_v2/data.py", "modules/hub_v2/team_stats_parts.py", "modules/hub_v2/manager.py",
              "modules/gm_scout.py"):
        src = (ROOT / f).read_text(encoding="utf-8")
        assert "week_rows(" in src, f


def test_the_manager_charts_finished_weeks_are_the_rules_rows():
    import test_hub_v2 as T2
    inp = LF.inputs(T2.synth_payload())
    out = MG.odds_chart(inp, "Marcus", {m: "x" for m in inp["managers"]})
    ends = {int(w["week"]): str(w["end_date"])[:10] for w in inp["weeks"]}
    want = toh.week_rows([r for r in inp["history_rows"] if r.get("title_odds")], ends=ends)
    n = 0
    for h in out["hits"]:
        m = re.search(r"After Week (\d+)", h["head"])
        if m:
            n += 1
            assert f"Marcus {want[int(m.group(1))]['title_odds']['Marcus']:.1f}%" in h["body"]
    assert n >= 1


# ------------------------------------------------- the cloud's pinned versions

def _pins():
    lines = (STATE_REPO / "constraints.txt").read_text(encoding="utf-8").splitlines()
    return [x.strip() for x in lines if x.strip() and not x.startswith("#")]


def test_every_line_is_one_exact_version_and_none_is_twice():
    pins = _pins()
    assert len(pins) >= 40
    for p in pins:
        assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*==[0-9][A-Za-z0-9.+]*", p), p
    names = [re.sub(r"[-_.]+", "-", p.split("==")[0]).lower() for p in pins]
    assert len(names) == len(set(names))


def test_everything_the_engine_requires_is_pinned_inside_its_range():
    requirements = pytest.importorskip("packaging.requirements")
    pins = {re.sub(r"[-_.]+", "-", p.split("==")[0]).lower(): p.split("==")[1] for p in _pins()}
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        r = requirements.Requirement(line)
        name = re.sub(r"[-_.]+", "-", r.name).lower()
        assert name in pins, f"{name}: in requirements.txt, not pinned in deploy/state-repo/constraints.txt"
        assert r.specifier.contains(pins[name]), (line, pins[name])


def test_every_install_in_the_cloud_uses_the_pins_and_so_does_its_cache():
    installs = keys = 0
    for wf in sorted((STATE_REPO / ".github" / "workflows").glob("*.yml")):
        for line in wf.read_text(encoding="utf-8").splitlines():
            if "engine/requirements.txt" not in line or line.strip().startswith("#"):
                continue
            if "pip install" in line:
                installs += 1
                assert "-c engine/deploy/state-repo/constraints.txt" in line, (wf.name, line)
            if "hashFiles" in line:
                keys += 1
                assert "engine/deploy/state-repo/constraints.txt" in line, (wf.name, line)
    assert installs == keys and installs >= 7, (installs, keys)


# ------------------------------------------------- the tests that need the league's state

def test_the_state_list_names_real_tests_once():
    import conftest
    ids = conftest.needs_state_ids()
    lines = [x for x in conftest.NEEDS_STATE_LIST.read_text(encoding="utf-8").splitlines()
             if x.strip() and not x.startswith("#")]
    assert lines == sorted(ids)
    for i in ids:
        f, name = i.split("::")
        assert f"def {name}(" in (ROOT / f).read_text(encoding="utf-8"), i


def test_they_are_skipped_only_where_there_is_no_league_at_all(tmp_path):
    import conftest
    assert conftest.league_state_absent(tmp_path)
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "RECORDS.json").write_text("{}", encoding="utf-8")
    assert not conftest.league_state_absent(tmp_path)          # a pull that lost a file: the tests run, and say so
