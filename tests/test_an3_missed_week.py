"""AN3: a missed week's newsletter on request (claude/HANDOFF_AN3_MISSED_WEEK_2026-12-16.md s.4).

The API is FAKED in every test; no network. The guard runs on the real config
and schedule with a made-up state checkout. The as-of folder and the run are
tested on a made-up week 9 (the made-up league of test_an1), asked for on the
Wednesday after week 10 opened, with week 10's data planted in every input.

test_step_6_takes_the_close needs the patch to scripts/generate_stats_report.py
(_to_delete/an3/patches): it fails until that is applied.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest
import yaml

from modules import auto_newsletter as an
from modules import missed_week as mw
from modules import season_log as slog
import test_an1_auto_newsletter as a1      # a sibling test module (the repo's way: a site-package called "tests" can shadow ours)

ROOT = Path(__file__).resolve().parent.parent
PT = ZoneInfo("America/Los_Angeles")


# =============================================================================
# the guard
# =============================================================================

ENGINE = {}                                # the guard's engine files, in a temp folder (it re-reads them every call)


def engine(tmp_path_factory=None):
    if "base" not in ENGINE:
        b = tmp_path_factory.mktemp("engine")
        sched = json.loads((ROOT / "config/league_config.json").read_text(encoding="utf-8"))["season"]
        for f in ("scripts/run_guard.py", "config/league_config.json", "config/SCHEDULE.json",
                  sched["nba_schedule_file"]):
            (b / f).parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / f, b / f)
        ENGINE["base"] = b
    return ENGINE["base"]


def decide(st, now, **kw):
    from modules import auto_newsletter_guard as g
    return g.decide(now.astimezone(timezone.utc), engine(), st, **kw)


def close_of(week):
    import importlib.util
    spec = importlib.util.spec_from_file_location("an3_rg", str(engine() / "scripts/run_guard.py"))
    rg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rg)
    day = next(d for d in rg.window_days(engine()) if rg.window_week(engine(), d) == week)
    return rg.window_open(engine(), day, PT)[1]


@pytest.fixture
def st(tmp_path, tmp_path_factory):
    """The real case: issue 7 missed, 1-6 published, week 8's closing line on file."""
    engine(tmp_path_factory)
    s = tmp_path / "state"
    (s / "output/hub_archive").mkdir(parents=True)
    (s / "assets").mkdir()
    archive(s, range(1, 7))
    (s / "output/closing_line_week8.json").write_text("{}")
    return s


def archive(s, weeks):
    (s / "output/hub_archive/index.json").write_text(json.dumps({"issues": [{"week": w} for w in weeks]}))


def wednesday():
    return close_of(8).replace(hour=10) + timedelta(days=2)


def test_a_missed_week_goes_on_a_wednesday(st):
    d = decide(st, wednesday(), week=7, missed_week=True)
    assert d["go"] and d["week"] == 7 and d["mode"] == "draft" and d["missed"] is True and d["refuse"] == ""
    assert d["why"].startswith("missed week 7, asked for by Nick")


def test_without_the_tick_the_same_week_is_refused_as_before(st):
    d = decide(st, wednesday(), week=7)
    assert not d["go"] and "isn't a window day" in d["refuse"] and "missed" not in d


def refused(d, *words):
    assert d["go"] is False and d["refuse"].startswith("missed week"), d
    for w in words:
        assert w in d["refuse"], d["refuse"]


def test_the_clock(st):
    c8, c9 = close_of(8), close_of(9)
    ask = dict(week=7, missed_week=True)
    # its own window: before the close nothing is missed; after it, it's the normal run's
    refused(decide(st, c8 - timedelta(minutes=5), **ask), "isn't missed yet", "Week 8's window closes")
    refused(decide(st, c8 + timedelta(minutes=30), **ask), "normal way", "missed_week not ticked")
    refused(decide(st, c8.replace(hour=11, minute=59) + timedelta(days=1), **ask), "normal way")
    # from noon the next day it's missed
    assert decide(st, c8.replace(hour=12, minute=0) + timedelta(days=1), **ask)["go"]
    # the next window day: free until that window closes, then its own issue has the queue
    assert decide(st, c9 - timedelta(minutes=1), **ask)["go"]
    for t in (c9, c9 + timedelta(hours=2), c9.replace(hour=9) + timedelta(days=1)):
        refused(decide(st, t, **ask), "the window's own issue (8) is being drafted", "ask again after Tue 12:00")
    assert decide(st, c9.replace(hour=12, minute=0) + timedelta(days=1), **ask)["go"]


def test_the_closing_line(st):
    (st / "output/closing_line_week8.json").unlink()
    refused(decide(st, wednesday(), week=7, missed_week=True), "week 8's closing line isn't on file")
    (st / "output/closing_none_week8.json").write_text("{}")
    refused(decide(st, wednesday(), week=7, missed_week=True), "has no closing line", "--own-line")


def test_published_hand_built_or_run_already(st):
    ask = dict(week=7, missed_week=True)
    archive(st, range(1, 8))
    refused(decide(st, wednesday(), **ask), "published already")
    archive(st, range(1, 7))
    (st / "assets/WEEK7_DRAFT.md").write_text("x")
    refused(decide(st, wednesday(), **ask), "by hand")
    rec = st / "output/auto_newsletter_week7.json"
    for state in ("failed", "drafting"):
        rec.write_text(json.dumps({"week": 7, "state": state}))
        refused(decide(st, wednesday(), **ask), "retry ticked")
        d = decide(st, wednesday(), retry=True, **ask)
        assert d["go"] and "retried" in d["why"]
    for state, words in (("awaiting_approval", "comment approve"), ("stopped", "stopped"), ("published", "published")):
        rec.write_text(json.dumps({"week": 7, "state": state}))
        refused(decide(st, wednesday(), retry=True, **ask), words)


def test_missed_weeks_go_in_order(st):
    archive(st, [1, 2, 3, 5])
    refused(decide(st, wednesday(), week=7, missed_week=True), "issues 4, 6 aren't published", "do week 4 first")


def test_a_week_that_isnt_there(st):
    for w in (0, 23, 60):
        refused(decide(st, wednesday(), week=w, missed_week=True), "not in config/SCHEDULE.json")


def test_the_input_goes_only_with_week(st):
    for kw in ({}, {"week": 7, "preview_week": 6}, {"week": 7, "season_log_weeks": "1-6"}, {"preview_week": 6}):
        with pytest.raises(ValueError, match="missed_week goes with week"):
            decide(st, wednesday(), missed_week=True, **kw)


def test_the_guards_cli(st, tmp_path, monkeypatch):
    from scripts import auto_newsletter as cli
    out = tmp_path / "gh"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    args = ["--base-path", str(ROOT), "guard", "--state-dir", str(st), "--now", wednesday().isoformat()]
    assert cli.main([*args, "--week", "7", "--missed-week"]) == 0
    got = dict(l.split("=", 1) for l in out.read_text().splitlines())
    assert got["go"] == "true" and got["missed"] == "true" and got["mode"] == "draft" and got["week"] == "7"
    out.write_text("")
    assert cli.main(args) == 0                                   # a cron firing: no inputs
    got = dict(l.split("=", 1) for l in out.read_text().splitlines())
    assert got["go"] == "false" and got["missed"] == "false" and got["refuse"] == ""


# =============================================================================
# the workflow
# =============================================================================

WF = ROOT / "deploy/state-repo/.github/workflows/newsletter.yml"


def test_the_workflows_input():
    d = yaml.safe_load(WF.read_text(encoding="utf-8"))
    inp = d[True]["workflow_dispatch"]["inputs"]["missed_week"]                  # `on:` is YAML's True
    assert inp["type"] == "boolean" and inp["default"] is False and inp["required"] is False
    assert d["jobs"]["guard"]["outputs"]["missed"] == "${{ steps.guard.outputs.missed }}"
    draft = next(s for s in d["jobs"]["draft"]["steps"] if s.get("id") == "draft")
    assert draft["env"]["MISSED"] == "${{ needs.guard.outputs.missed }}"
    assert 'if [ "$MISSED" = true ]; then args+=(--missed-week); fi' in draft["run"]


@pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None, reason="the runner's bash")
@pytest.mark.parametrize("env, ok", [
    ({"WEEK": "7", "MISSED": "true"}, True), ({"WEEK": "7", "MISSED": "false"}, True),
    ({}, True),                                                                # cron-job.org: no inputs at all
    ({"MISSED": "true"}, False), ({"WEEK": "7", "PREVIEW": "6", "MISSED": "true"}, False),
    ({"PREVIEW": "6", "MISSED": "true"}, False), ({"SEASON_LOG": "1-6", "MISSED": "true"}, False),
    ({"WEEK": "7; rm", "MISSED": "true"}, False)])
def test_the_workflows_bash_checks(env, ok):
    d = yaml.safe_load(WF.read_text(encoding="utf-8"))
    step = next(s for s in d["jobs"]["guard"]["steps"] if s["name"].startswith("The inputs"))
    assert step["env"]["MISSED"] == "${{ inputs.missed_week }}"
    full = {"WEEK": "", "PREVIEW": "", "SEASON_LOG": "", "MISSED": "", "PATH": "/usr/bin:/bin"}
    p = subprocess.run(["bash", "-e", "-c", step["run"]], env={**full, **env}, capture_output=True, text=True)
    assert (p.returncode == 0) is ok, p.stdout


def test_no_scheduled_firing_sets_it():
    for f in (ROOT / "deploy/state-repo").rglob("*"):
        if f.is_file() and f.name != "newsletter.yml":
            assert "missed_week" not in f.read_text(encoding="utf-8", errors="replace"), f
    d = yaml.safe_load(WF.read_text(encoding="utf-8"))
    assert set(d[True]) == {"workflow_dispatch", "issue_comment"}                # no schedule of its own


# =============================================================================
# a made-up week 9, missed: the world, with week 10's data in every input
# =============================================================================

LATE = "LEAK"                              # planted in everything dated after the close
LOG_COLS = ["season_year", "week", "date", "manager", "fantasy_team", "player_name", "nba_team", "positions", "slot",
            "nba_opponent", "fantasy_points"]
TEAMS = ("Nick", "Hayden", "Benton", "Garrett")                  # the config's managers; the players are made up


def jl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def odds(run, at, week, kind, v=25.0):
    return {"run_id": run, "produced_by": "t", "as_of": at.isoformat(timespec="seconds"), "engine": {}, "seed": 1,
            "engine_key": "e", "num_simulations": 1, "title_odds": {m: v for m in TEAMS}, "week": week, "kind": kind}


@pytest.fixture
def world(tmp_path, monkeypatch):
    """(pipeline, fake client, ck): issue 9 missed, asked for on the Wednesday."""
    p, client = a1.pipeline(tmp_path, config=a1.cfg(recap="api"))
    base = tmp_path / "base"
    for f in ("config/SCHEDULE.json", "config/league_config.json"):
        shutil.copyfile(ROOT / f, base / f)
    (base / "data").mkdir(exist_ok=True)
    # a made-up schedule: two games on week 10's Monday (the real one's Cup days need a refetched copy)
    from modules import data_loader
    tips = [datetime(2026, 12, 28, h, 0, tzinfo=PT).astimezone(timezone.utc) for h in (16, 19)]
    monkeypatch.setattr(data_loader, "load_nba_schedule", lambda path, today=None: {"games": [
        {"date": "2026-12-28", "home": "BOS", "away": "NYK", "tip_utc": t.strftime("%Y-%m-%dT%H:%M:%SZ")}
        for t in tips]})
    ck = mw.clock(base, 9)
    tip, close, mon = ck["first_tip"], ck["close"], ck["monday"]
    now = close + timedelta(days=1, hours=16)
    rows = []
    for i in range(-3, 2):                                        # Friday to Tuesday
        day = mon + timedelta(days=i)
        for m in TEAMS:
            name = f"{m} Starter" if i < 0 else f"{LATE} {m}"
            rows.append(["2026-2027", 9 if i < 0 else 10, datetime(day.year, day.month, day.day), m, f"Team {m}",
                         name, "NYK", "PG", "PG", "@BOS", 30.0 if i < 0 else 99.99])
    for f in ("LINEUPS", "PLAYERLOG"):
        pd.DataFrame(rows, columns=LOG_COLS).to_excel(base / f"data/{f}.xlsx", index=False)
    snap = base / "config/snapshots"
    (snap / "pretip").mkdir(parents=True)
    (snap / "pretip/PLAYERLIST.xlsx").write_bytes(b"pretip projections")
    (snap / "pretip/stakes.json").write_text('{"stakes": "tip"}')
    (base / "data/PLAYERLIST.xlsx").write_bytes(b"LEAK projections")
    (base / "output/stakes.json").write_text('{"stakes": "LEAK"}')
    (base / "output/title_odds_latest.json").write_text('{"today": true}')
    (base / "data/IL_SLOTS.json").write_text('{"slots": "LEAK"}')
    from modules import closing_line as cl, tag_records
    monkeypatch.setattr(cl, "playerlist_at_tip", lambda b, w, t: {
        "path": snap / "pretip/PLAYERLIST.xlsx", "rel": "pretip copy", "fetched_at": t - timedelta(hours=3)})
    monkeypatch.setattr(cl, "il_at_close", lambda b, w, c: {
        "blob": {"slots": {}, "fantasy_week": w}, "rel": "close copy", "fetched_at": c + timedelta(minutes=5)})
    monkeypatch.setattr(cl, "stakes_at_tip", lambda b, w, t: {"path": snap / "pretip/stakes.json", "rel": "s",
                                                              "as_of": t - timedelta(minutes=15)})
    monkeypatch.setattr(tag_records, "for_close", lambda b, d, t: {"tags": {}})
    (base / "config/ROSTERS.json").write_text(json.dumps(
        {"rosters": {m: [f"{m} Starter"] for m in TEAMS}, "_last_sync": now.isoformat()}))
    (base / "config/RECORDS.json").write_text('{"last_updated_week": 8}')
    (base / "output/live_lines_week10.state.json").write_text('{"seed": 424242}')
    early, late = (tip - timedelta(days=3)).isoformat(), (tip + timedelta(days=1)).isoformat()
    # the injury entries: one from before the tip, one set after it, one changed after it
    then = {"player_name": "Nick Starter", "notes": "knee", "updated_at": early}
    after = {"player_name": "Nick Starter", "notes": f"{LATE} back now", "updated_at": late}
    new = {"player_name": "Benton Starter", "notes": f"{LATE} new", "updated_at": late}
    rest = {"player_name": "Garrett Starter", "kind": f"{LATE}-b2b", "set_at": late, "set_by": "t"}
    (base / "config/INJURY_OVERRIDES.json").write_text(json.dumps(
        {"players": [after, new], "rest": [rest], "last_updated": late[:10]}))
    h = {"schema": 1, "last_updated_before": early[:10], "last_updated_after": late[:10], "by": "t", "issue": None,
         "at": late}
    jl(base / "output/override_history.jsonl", [
        dict(h, action="set-return", player="Nick Starter", before=then, after=after),
        dict(h, action="add", player="Benton Starter", before=None, after=new),
        dict(h, action="rest", player="Garrett Starter", before=None, after=rest)])
    jl(base / "output/title_odds_history.jsonl", [
        odds("n1", tip - timedelta(hours=16), 10, "nightly"), odds("closing-week10", close, 10, "closing", 40.0),
        odds("n2", close + timedelta(hours=6), 10, "nightly"), odds("n3", close + timedelta(days=1), 10, "nightly", 99.0)])
    jl(base / "output/awards_history.jsonl", [{"week": 9, "award": "mvp"}, {"week": 10, "award": LATE}])
    jl(base / "data/transaction_log.jsonl", [])
    for w in (9, 10, 11):
        (base / f"data/waivers_week{w}.txt").write_text(f"week {w}" + (LATE if w == 11 else ""))
    (base / "output/hub_archive").mkdir()
    (base / "output/hub_archive/index.json").write_text(json.dumps({"issues": [{"week": w} for w in range(1, 9)]}))
    # never with the caller's GIT_*: with GIT_DIR and GIT_WORK_TREE set, `git init` writes core.worktree into THAT
    # repo's config (12-16: it did, to the real one, from a run inside an as-of folder)
    subprocess.run(["git", "init", "-q", str(base)], check=True,
                   env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
    for k in ("GIT_DIR", "GIT_WORK_TREE"):
        monkeypatch.delenv(k, raising=False)

    p.now = lambda: now
    p.missed = p.opts.missed = True
    ran = []

    def runner(argv):
        """The steps, made up: Step 6 prints every input it can see into the report."""
        ran.append((argv, p.base))
        b = p.base
        if argv[0] == "scripts/update_leaguehistory.py":
            (b / "config/RECORDS.json").write_text('{"last_updated_week": 9}')
        if argv[0] == "scripts/generate_stats_report.py":
            seen = [pd.read_excel(b / f"data/{f}.xlsx").to_csv() for f in ("LINEUPS", "PLAYERLOG")]
            seen += [(b / f).read_text(encoding="utf-8", errors="replace") for f in (
                "data/PLAYERLIST.xlsx", "data/IL_SLOTS.json", "output/stakes.json", "config/INJURY_OVERRIDES.json",
                "config/ROSTERS.json", "output/title_odds_history.jsonl", "output/awards_history.jsonl")]
            seen += [f.read_text() for f in sorted((b / "data").glob("waivers_week*.txt"))]
            (b / "output/stats_report_week9.md").write_text("Marcus 1500.10\n" + "\n".join(seen))
            with open(b / "output/title_odds_history.jsonl", "a") as fh:
                fh.write(json.dumps(odds("build9", close, 9, "weekly_build", 40.0)) + "\n")
            (b / "output/title_odds_latest.json").write_text('{"old": true}')
            (b / "output/stakes.json").write_text('{"old": true}')
        if argv[0] == "scripts/newsletter_html_generator.py":
            return 0, "table check: every checked table reconciles"
        return 0, "ok"
    p.runner = runner
    p.ran = ran
    real = client.answer

    def answer(req):
        if "Now update LAST_WEEK_RECAP.md" in req["messages"][-1]["content"][-1]["text"]:
            return "# Week 9 recap", {"output_tokens": 10}
        return real(req)
    client.answer = answer
    return p, client, ck


def sent(client):
    return json.dumps([r["messages"] for r in client.requests])


def snapshot(base):
    return {f.relative_to(base).as_posix(): f.read_bytes() for f in base.rglob("*")
            if f.is_file() and ".git/" not in f.as_posix()}


def test_a_missed_weeks_draft(world, tmp_path):
    p, client, ck = world
    base = tmp_path / "base"
    before = snapshot(base)
    res = p.run_draft(guard_reason="missed week 9, asked for by Nick")
    assert not res.get("failed"), res.get("failed")
    plan = json.loads((tmp_path / "out/plan.json").read_text())
    assert plan["title"] == "Week 9 draft ready (missed week)" and plan["labels"] == [an.LABEL]
    body = (tmp_path / "out/post_00.md").read_text(encoding="utf-8")
    assert "**Missed week:** built as of Mon Dec 28" in body and "title odds are the closing run's" in body
    # every step ran in the as-of folder; Step 6 at the close, on the closing line's seed
    steps = {a[0]: a for a, where in p.ran if where != p.live}
    assert steps["scripts/generate_stats_report.py"][3:] == ["--as-of-close", "--seed", "424242"]
    assert "scripts/backfill_player_records.py" in steps and "scripts/update_leaguehistory.py" in steps
    assert not (tmp_path / "out/as_of").exists() and p.base == p.live            # gone, with its credentials
    rec = an.read_record(base, 9)
    assert rec["state"] == "awaiting_approval" and rec["missed"] is True
    # what came back, and what didn't
    now = snapshot(base)
    assert b'"last_updated_week": 9' in now["config/RECORDS.json"] and "assets/WEEK9_DRAFT.md" in now
    for same in ("data/LINEUPS.xlsx", "data/PLAYERLOG.xlsx", "data/PLAYERLIST.xlsx", "data/IL_SLOTS.json",
                 "config/INJURY_OVERRIDES.json", "config/ROSTERS.json", "output/stakes.json",
                 "output/title_odds_latest.json", "output/awards_history.jsonl", "data/waivers_week11.txt"):
        assert now[same] == before[same], same
    assert mw.MARKER not in now
    runs = [json.loads(l)["run_id"] for l in now["output/title_odds_history.jsonl"].decode().splitlines()]
    assert runs == ["n1", "closing-week10", "build9", "n2", "n3"]                # in time order: today's is last


def test_nothing_from_week_10_reaches_the_model(world, tmp_path):
    p, client, ck = world
    assert LATE in (tmp_path / "base/config/INJURY_OVERRIDES.json").read_text()       # the live files have it
    res = p.run_draft()
    assert not res.get("failed"), res.get("failed")
    text = sent(client)
    assert "Nick Starter" in text and "knee" in text                                  # week 9's own data is there
    assert LATE not in text and "99.99" not in text
    uploads = {b["title"]: b["source"]["data"] for b in client.requests[0]["messages"][0]["content"]
               if b.get("type") == "document"}
    assert "Nick Starter" in uploads["stats_report_week9.md"] and LATE not in json.dumps(uploads)


def test_part_1_says_so_once(world):
    p, client, ck = world
    p.run_draft()
    first = client.requests[0]["messages"][0]["content"][-1]["text"]
    line = next(l for l in first.split("\n") if l.startswith("MISSED WEEK"))
    assert "published late (on Dec 30)" in line and "week 9 only (Dec 21 to Dec 27)" in line
    assert "Nothing after Dec 27 is news" in line and "as of Monday Dec 28" in line
    assert first.startswith(a1.ONLY_UPLOADED + "\n")                                  # still opens as every prompt does
    asks = [r["messages"][-1]["content"][-1]["text"] for r in client.requests]
    assert sum("MISSED WEEK" in a for a in asks) == 1


def test_approve_publishes_writes_the_recap_and_the_log(world, tmp_path):
    p, client, ck = world
    base = tmp_path / "base"
    p.run_draft()
    p.missed = p.opts.missed = False                  # the comment's run isn't told: it reads the record
    n = len(client.requests)
    res = p.command("approve")
    assert res["done"] is True, res
    scripts = [a[0] for a, where in p.ran if where == p.live][-2:]
    assert scripts == ["scripts/newsletter_html_generator.py", "scripts/archive_issue.py"]
    assert (base / "config/LAST_WEEK_RECAP.md").read_text() == "# Week 9 recap\n"
    assert slog.weeks_in(slog.read(base)) == list(range(1, 10))
    assert an.read_record(base, 9)["state"] == "published"
    assert LATE not in json.dumps([r["messages"] for r in client.requests[n:]])       # the recap's uploads too
    assert "season log: week 9's entry appended" in (tmp_path / "out/post_00.md").read_text(encoding="utf-8")


def test_revise_works_on_the_same_inputs(world, tmp_path):
    p, client, ck = world
    p.run_draft()
    p.missed = p.opts.missed = False
    n = len(client.requests)
    res = p.command("revise", "shorter")
    assert res.get("done") is True, res
    asks = client.requests[n:]
    assert "MISSED WEEK" in asks[0]["messages"][-1]["content"][-1]["text"]
    assert LATE not in json.dumps([r["messages"] for r in asks])
    assert an.read_record(tmp_path / "base", 9)["revisions"] == 1


def test_the_issues_title_is_a_command_title():
    assert an.WEEK_TITLE.match("Week 7 draft ready (missed week)").group(1) == "7"
    assert an.WEEK_TITLE.match("Week 7 draft ready").group(1) == "7"
    assert an.WEEK_TITLE.match("Week 7 draft ready (preview)") is None


def test_a_failed_run_leaves_the_live_folder_as_it_was(world, tmp_path):
    p, client, ck = world
    base = tmp_path / "base"
    before = snapshot(base)
    client.answer = lambda req: ("not a newsletter", {"output_tokens": 5})
    res = p.run_draft()
    assert "title line" in res["failed"]
    now = snapshot(base)
    assert {k for k in now if now[k] != before.get(k)} == {"output/auto_newsletter_week9.json",
                                                          "data/newsletter_usage.jsonl"}
    assert an.read_record(base, 9)["state"] == "failed"
    body = (tmp_path / "out/post_00.md").read_text()
    assert "missed_week and retry ticked" in body
    assert not (tmp_path / "out/as_of").exists()


def test_a_gap_in_the_season_log_still_refuses(world, tmp_path):
    p, client, ck = world
    (tmp_path / "base/config/SEASON_LOG.md").unlink()
    res = p.run_draft()
    assert 'season_log_weeks "1-8"' in res["failed"] and "missed_week ticked" in res["failed"]
    assert client.requests == []


# =============================================================================
# the as-of folder
# =============================================================================

def build(p, tmp_path, **kw):
    return mw.build(p.live, tmp_path / "f", 9, now=kw.pop("now", p.now()), echo=lambda s: None, **kw)


def test_the_folder_is_the_week_as_it_ended(world, tmp_path):
    p, client, ck = world
    f = build(p, tmp_path)
    lu = pd.read_excel(f.path / "data/LINEUPS.xlsx")
    assert len(lu) == 12 and set(lu["week"]) == {9} and list(lu.columns) == LOG_COLS
    live = pd.read_excel(p.live / "data/LINEUPS.xlsx")
    # no kept cell changed
    pd.testing.assert_frame_equal(lu, live[live["week"] == 9].reset_index(drop=True), check_dtype=False)
    ov = json.loads((f.path / "config/INJURY_OVERRIDES.json").read_text())
    assert [(e["player_name"], e["notes"]) for e in ov["players"]] == [("Nick Starter", "knee")] and ov["rest"] == []
    assert json.loads(mw.overrides_text(p.live, 9)) == ov                                 # approve's reading is the same
    m = mw.read_marker(f.path)
    assert m["week"] == 9 and m["close"] == ck["close"] and f.seed == 424242


def test_a_dry_runs_folder_has_no_lore_and_no_credentials(world, tmp_path):
    p, client, ck = world
    private = ("config/LEAGUE_LORE.json", "oauth2.json", "data/lore_backups/LEAGUE_LORE_2026-12-30.json")
    for n in private:
        (p.live / n).parent.mkdir(exist_ok=True)
        (p.live / n).write_text("{}")
    f = build(p, tmp_path, private=False)
    assert not any((f.path / n).exists() for n in private)
    g = mw.build(p.live, tmp_path / "g", 9, now=p.now(), echo=lambda s: None)
    assert all((g.path / n).exists() for n in private)
    mw.remove(g)
    assert not g.path.exists() and (p.live / "output/hub_archive/index.json").is_file()    # the link, not the archive


def test_the_folder_refuses(world, tmp_path):
    p, client, ck = world
    with pytest.raises(mw.MissedWeekRefused, match="isn't missed yet"):
        build(p, tmp_path, now=ck["close"] - timedelta(minutes=1))
    (p.live / "config/RECORDS.json").write_text('{"last_updated_week": 10}')
    with pytest.raises(mw.MissedWeekRefused, match="RECORDS.json is at week 10"):
        build(p, tmp_path)
    (p.live / "config/RECORDS.json").write_text('{"last_updated_week": 8}')
    ov = json.loads((p.live / "config/INJURY_OVERRIDES.json").read_text())
    ov["rest"].append({"player_name": "Hayden Starter", "set_at": p.now().isoformat()})
    (p.live / "config/INJURY_OVERRIDES.json").write_text(json.dumps(ov))
    with pytest.raises(mw.MissedWeekRefused, match="Hayden Starter set after"):
        build(p, tmp_path)
    assert not (tmp_path / "f").exists()                                                  # refused before copying
    with pytest.raises(mw.MissedWeekRefused, match="MISSED_WEEK.json is missing"):
        mw.read_marker(p.live)


def txn(at, key="t1"):
    return {"row": "transaction", "key": key, "type": "add", "status": "successful", "timestamp": int(at.timestamp()),
            "time": at.isoformat(), "league_day": at.date().isoformat(), "players": [], "rulings": []}


def test_the_rosters_after_the_next_window(world, tmp_path):
    """Asked for after another window: the rosters are the last day of week 10's, from the logs."""
    p, client, ck = world
    jl(p.live / "data/transaction_log.jsonl", [txn(ck["close"] + timedelta(days=6, hours=20))])
    (p.live / "config/ROSTERS.json").write_text(json.dumps({"rosters": {m: ["Someone New"] for m in TEAMS},
                                                            "_last_sync": p.now().isoformat()}))
    ros, where = mw.rosters_at_close(p.live, ck)
    assert ros["Nick"] == [f"{LATE} Nick"] and "LINEUPS 2026-12-29" in where
    jl(p.live / "data/transaction_log.jsonl", [txn(ck["close"] + timedelta(hours=3))])     # inside the week
    with pytest.raises(mw.MissedWeekRefused, match="rule 4"):
        mw.rosters_at_close(p.live, ck)


def test_collect_refuses_a_written_input_and_a_changed_live_file(world, tmp_path):
    p, client, ck = world
    f = build(p, tmp_path)
    (f.path / "config/INJURY_OVERRIDES.json").write_text("{}")
    with pytest.raises(mw.MissedWeekRefused, match="set back to week 10's close"):
        mw.collect(f)
    del f.set_back["config/INJURY_OVERRIDES.json"]                  # (the same folder, for the second refusal)
    (f.path / "config/INJURY_OVERRIDES.json").write_bytes((p.live / "config/INJURY_OVERRIDES.json").read_bytes())
    (f.path / "config/RECORDS.json").write_text('{"last_updated_week": 9}')
    (p.live / "config/RECORDS.json").write_text('{"last_updated_week": 8, "moved": 1}')
    with pytest.raises(mw.MissedWeekRefused, match="RECORDS.json changed in the live folder"):
        mw.collect(f)
    assert json.loads((p.live / "config/RECORDS.json").read_text())["moved"] == 1


def test_the_trade_block_goes_back(world, tmp_path):
    from modules import trade_block as tb
    p, client, ck = world
    empty = tb.empty(list(TEAMS), "2026-27")
    now_ = json.loads(json.dumps(empty))
    now_["teams"]["Nick"].update(mode="selling", mode_set=ck["close"].date().isoformat())
    tb.write_change(p.live, empty, now_, action="mode", by=LATE, now=ck["close"] + timedelta(hours=20))
    f = build(p, tmp_path)
    assert tb.load(f.path)["teams"]["Nick"]["mode"] == "neutral" and tb.read_history(f.path) == []
    assert tb.load(p.live)["teams"]["Nick"]["mode"] == "selling"


# =============================================================================
# Step 6's patch
# =============================================================================

def test_step_6_takes_the_close():
    """_to_delete/an3/patches/generate_stats_report.patch. Fails until it's applied."""
    src = (ROOT / "scripts/generate_stats_report.py").read_text(encoding="utf-8")
    assert '"--as-of-close"' in src
    assert "missed_week.read_marker(base_path)" in src and "missed_week.tags_at_close(base_path)" in src
    assert 'build_now = data.plan_now = _as_of["close"]' in src


def test_one_definition_of_the_close():
    """The inputs as at the close are closing_line's own; nothing here works out a tip or a close."""
    src = (ROOT / "modules/missed_week.py").read_text(encoding="utf-8")
    for call in ("cl.playerlist_at_tip(", "cl.il_at_close(", "cl.stakes_at_tip(", "price_lock.window_close(",
                 "price_lock.first_tip(", "align_to_close(", "for_close(", "oh.as_of("):
        assert call in src, call
    assert "timedelta(minutes=5)" not in src
