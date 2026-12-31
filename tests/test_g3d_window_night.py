"""
G3d (claude/HANDOFF_G3D_QUEUE_AT_1201_2026-12-08.md; Nick, 12-08): the commissioner's queued
window moves made at 12:01 AM, and the add checked before the drop.

  1. THE 12:01 PATH. cron-job.org's Nightly job fires at 00:01 every night (00:35, 01:01 and
     01:35 are the retries: minutes 1 and 35 of hours 0 and 1). On a window Monday the run job runs `nightly.py --window` before
     the nightly: sync, tags, the NBA report's stored read, the ledger step, which publishes the
     checklist (Nick's queued moves first in each phase); the state is committed; the bot's
     steps ("Yahoo bot (12:01)") run; then the nightly as ever. Any other night --window exits
     at once and writes no run row; a non-window Monday is an ordinary nightly.
  2. NEVER LOSING THE NIGHTLY. Everything stays in the run job: the one concurrency group, no
     new firing to be pending. The design doesn't depend on nothing else being pending at
     12:01: a nightly the group cancelled while it waited is fired again by the job's later
     firings, which the guard admits until the night's marker says it ran; no other scheduled
     firing enters the group in those hours; the window run and the bot are each once a
     window (the checklist file; the bot's result file).
  3. THE ADD BEFORE THE DROP. Before the bot makes a queued drop it checks Yahoo's Add Player
     page (read-only) for the queued add, else its backup. Neither there: the drop isn't made,
     the line says "both adds gone before the drop: the drop wasn't made", and his team goes on.
  4. NO "RULE 18": the queue is the commissioner's own tool, not a league rule (Nick, 12-08).
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import apply_entry as ae                                 # noqa: E402
import bot_apply as ba                                   # noqa: E402
from modules import data_loader                          # noqa: E402
from modules import gm_moves as gmm                      # noqa: E402
from modules import move_ledger as ml                    # noqa: E402
from modules import nightly                              # noqa: E402
from modules import yahoo_bot as yb                      # noqa: E402
from test_move_ledger import make_world, at               # noqa: E402
from test_bot_pages import FormYahoo, real_bot, L, statuses, run as run_lines   # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
WF = ROOT / "deploy" / "state-repo" / ".github" / "workflows"
CRON = ROOT / "deploy" / "state-repo" / "cron-job-org.json"
WORKER = ROOT / "deploy" / "gm-worker"
SAT = at("2026-11-07")                       # week 3: the next window is Mon 11-09 (week 4)
WINDOW = at("2026-11-09", 0, 3)              # the window day, two minutes after it opened
Q1 = "Nick queue: +Desmond Bane -Pat Nick01; if gone: +Devin Booker"
# window Mondays under PST and PDT (DST starts Sun 2027-03-14)
WINDOW_MONDAYS = [date(2026, 12, 14), date(2026, 12, 21), date(2027, 3, 15)]


@pytest.fixture(autouse=True)
def _commissioner(monkeypatch):
    monkeypatch.setattr(data_loader, "COMMISSIONER", "Nick")


# =============================================================================
# 1. the 12:01 path: nightly.py --window
# =============================================================================

def _decide(monkeypatch, tmp_path, times, *, close_hm=(18, 55)):
    """window_night_decision on a made-up schedule (week 8 = Mon 12-14), a fake clock and sleep."""
    from modules import nba_schedule, price_lock
    monkeypatch.setattr(data_loader, "load_schedule", lambda p: {"weeks": [
        {"week": 8, "start_date": "2026-12-14", "end_date": "2026-12-20"},
        {"week": 9, "start_date": "2026-12-21", "end_date": "2026-12-27"}]})
    monkeypatch.setattr(data_loader, "load_nba_schedule", lambda p, today=None: {})
    monkeypatch.setattr(nba_schedule, "schedule_path", lambda base: Path(base) / "nba.json")
    monkeypatch.setattr(price_lock, "window_close",
                        lambda day, sched=None: datetime.combine(day, time(*close_hm), tzinfo=LA))
    it, slept = iter(times), []
    return nightly.window_night_decision(tmp_path, clock=lambda: next(it), sleep=slept.append), slept


def T(d, hh, mm, ss=0):
    return datetime.combine(date.fromisoformat(d), time(hh, mm, ss), tzinfo=LA)


def test_window_night_is_due_on_a_window_day_once_the_window_has_opened(monkeypatch, tmp_path):
    d, slept = _decide(monkeypatch, tmp_path, [T("2026-12-14", 0, 2, 10)])
    assert d["due"] and d["week"] == 8 and slept == []
    assert d["why"] == "week 8's window opened at 12:01 AM and closes at 18:55"


def test_any_other_night_it_is_not_due(monkeypatch, tmp_path):
    d, _ = _decide(monkeypatch, tmp_path, [T("2026-12-15", 0, 2)])
    assert not d["due"] and d["why"] == "2026-12-15 is not a window day"
    d, _ = _decide(monkeypatch, tmp_path, [T("2026-12-07", 0, 2)])          # a Monday inside a 14-day week
    assert not d["due"] and d["why"] == "2026-12-07 is not a window day"     # an ordinary nightly
    d, _ = _decide(monkeypatch, tmp_path, [T("2026-12-14", 19, 0)])          # after the close
    assert not d["due"] and "window closed at 18:55" in d["why"]
    ml.checklist_path(tmp_path, 8).parent.mkdir(parents=True, exist_ok=True)
    ml.checklist_path(tmp_path, 8).write_text("{}", encoding="utf-8")       # a retried night
    d, _ = _decide(monkeypatch, tmp_path, [T("2026-12-14", 0, 40)])
    assert not d["due"] and "already published" in d["why"]


def test_a_run_a_little_early_waits_for_12_01_and_never_builds_the_checklist_before(monkeypatch, tmp_path):
    d, slept = _decide(monkeypatch, tmp_path, [T("2026-12-14", 0, 0, 20), T("2026-12-14", 0, 1, 3)])
    assert d["due"] and slept == [42.0] and d["now"] == T("2026-12-14", 0, 1, 3)
    monkeypatch.setattr(nightly, "WINDOW_WAIT_S", 30)
    d, slept = _decide(monkeypatch, tmp_path, [T("2026-12-14", 0, 0, 0)])  # 60 s early: too early to wait
    assert not d["due"] and slept == [] and "opens at 12:01 AM, 60 s from now" in d["why"]


def test_the_window_mode_runs_what_the_checklist_reads_and_prices_nothing():
    assert nightly.STEPS["window"] == ("engine", "logs", "sync", "settings", "tags", "nba_report", "ledger")
    assert "window" in nightly.MODES and "window" not in nightly.REPORT_READERS      # the stored read
    for s in ("line", "title_odds", "advice", "hub", "actuals"):
        assert s not in nightly.STEPS["window"]
    r = nightly.Run(".", "window", now=WINDOW)
    assert r.cause == "the window's 12:01 AM run"


def _ledger_world(monkeypatch, rows, now=WINDOW):
    w = make_world(now=now, il_week=4)
    monkeypatch.setattr(ml.World, "from_base", classmethod(lambda cls, base=".", now=None, data=None: w))
    monkeypatch.setattr(ml, "read_rows", lambda base: list(rows))
    monkeypatch.setattr(ml, "read_states", lambda base: [])
    monkeypatch.setattr(ml, "mode", lambda cfg=None: "on")
    monkeypatch.setattr(ml, "verify", lambda world, rows, states, run_id=None: ([], {
        "flags": [], "applied": [], "missing": [], "conflict": [], "carried": [], "pending": [],
        "unmatched": []}))
    monkeypatch.setattr(data_loader, "load_all_data", lambda *a, **k: SimpleNamespace(schedule={"weeks": []}))
    return w


def _queued(*texts):
    w = make_world(now=SAT)
    rows = []
    for t in texts:
        rows.append(ml.make_queue(w, t, rows, [], entered_by="test"))
    return rows


def test_the_window_runs_ledger_step_publishes_the_checklist_with_his_queue(monkeypatch, tmp_path):
    rows = _queued(Q1)
    _ledger_world(monkeypatch, rows)
    detail = nightly.Run(tmp_path, "window", now=WINDOW).step_ledger()
    cl = json.loads(ml.checklist_path(tmp_path, 4).read_text(encoding="utf-8"))
    assert "week 4 checklist: 3 line(s)" in detail
    assert [(x["phase"], x["player"], x.get("queue"), x.get("backup_for")) for x in cl["lines"]] == \
        [("drop", "Pat Nick01", 1, None), ("add", "Desmond Bane", 1, None), ("add", "Devin Booker", 1, 2)]
    assert cl["built_at"] == WINDOW.isoformat(timespec="seconds")
    # a second run that night finds it published and leaves it
    assert "already published" in nightly.Run(tmp_path, "window", now=WINDOW).step_ledger()
    # a refresh never publishes one (only the nightly and the window's run do)
    other = tmp_path / "b"
    nightly.Run(other, "refresh", now=WINDOW, cause="x").step_ledger()
    assert not ml.checklist_path(other, 4).exists()


def _main(monkeypatch, tmp_path, decision, execute=None):
    out = tmp_path / "gh_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setattr(nightly, "window_night_decision", lambda base: decision)
    if execute is not None:
        monkeypatch.setattr(nightly.Run, "execute", execute)
    code = nightly.main(["--window", "--base-path", str(tmp_path)])
    return code, (out.read_text(encoding="utf-8") if out.exists() else "")


def test_off_a_window_night_window_exits_at_once_and_writes_no_run_row(monkeypatch, tmp_path, capsys):
    code, out = _main(monkeypatch, tmp_path, {"due": False, "why": "2026-12-15 is not a window day",
                                              "week": None, "now": None},
                      execute=lambda self, steps=None: pytest.fail("no run off a window night"))
    assert code == 0 and out == "checklist=false\n"
    assert not (tmp_path / "output" / "nightly_runs.jsonl").exists()
    assert not (tmp_path / "output" / "nightly_last.json").exists()           # never the night's marker
    assert "nothing to do here (the nightly runs as ever)" in capsys.readouterr().out


def _row(exit_, flags=()):
    return {"run_id": "r", "mode": "window", "outcome": "ok" if exit_ == 0 else "refused",
            "seconds": 40.0, "error": None if exit_ == 0 else "StepRefused: x", "exit": exit_,
            "ledger": {"flags": list(flags)}}


def test_on_a_window_night_it_publishes_and_says_so_to_the_workflow(monkeypatch, tmp_path):
    def execute(self, steps=None):
        assert self.mode == "window" and self.now == WINDOW
        ml.checklist_path(self.base, 4).parent.mkdir(parents=True, exist_ok=True)
        ml.checklist_path(self.base, 4).write_text("{}", encoding="utf-8")
        return _row(0, ["CHECKLIST STOPPED Garrett: x"])
    code, out = _main(monkeypatch, tmp_path, {"due": True, "why": "w", "week": 4, "now": WINDOW}, execute)
    assert code == 0 and "ledger_flags=true\n" in out and out.endswith("checklist=true\n")
    assert not (tmp_path / "output" / "nightly_last.json").exists()


def test_a_refused_window_run_exits_1_and_leaves_the_checklist_to_the_nightly(monkeypatch, tmp_path, capsys):
    code, out = _main(monkeypatch, tmp_path, {"due": True, "why": "w", "week": 4, "now": WINDOW},
                      lambda self, steps=None: _row(1))
    assert code == 1 and out == "checklist=false\n"
    assert "the nightly publishes it, and the bot runs after the night" in capsys.readouterr().out


def test_window_takes_no_other_switch():
    for extra in (["--scheduled"], ["--ignore-clock"], ["--sims", "10"], ["--pretip"]):
        with pytest.raises(SystemExit):
            nightly.main(["--window", *extra])


# =============================================================================
# 2. never losing the nightly
# =============================================================================

def _cron():
    return json.loads(CRON.read_text(encoding="utf-8"))


def _firings(job, day):
    """A cron-job.org job's firings on `day` (league clock), from the plan of record."""
    if day.strftime("%a") not in job["days"]:
        return []
    if "times" in job:
        return [datetime.combine(day, time(*map(int, t.split(":"))), tzinfo=LA) for t in job["times"]]
    t = datetime.combine(day, time(*map(int, job["from"].split(":"))), tzinfo=LA)
    end = datetime.combine(day, time(*map(int, job["to"].split(":"))), tzinfo=LA)
    out = []
    while t <= end:
        out.append(t)
        t += timedelta(minutes=int(job["every_minutes"]))
    return out


def test_the_nightly_fires_at_12_01_every_night_with_its_three_retries():
    # cron-job.org's custom schedule is minutes x hours: minutes 1 and 35 of hours 0 and 1
    nj = next(j for j in _cron()["jobs"] if j["name"] == "Nightly")
    assert nj["workflow"] == "nightly.yml" and nj["times"] == ["00:01", "00:35", "01:01", "01:35"]
    assert nj["days"] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert _cron()["time_zone"] == "America/Los_Angeles"
    assert "00:01, 00:35, 01:01 and 01:35" in (WF / "nightly.yml").read_text(encoding="utf-8")


@pytest.mark.parametrize("monday", WINDOW_MONDAYS)
def test_no_other_scheduled_firing_enters_the_group_on_a_window_night(monday):
    """From 12:00 to 2:00 AM on a window Monday the only cron-job.org firings are the Nightly
    job's. (The other ways into the group are Nick's and the managers' own: an entry, a GM
    receipt, a desk push; the newsletter's jobs fire Monday evening and Tuesday.)"""
    lo = datetime.combine(monday, time(0, 0), tzinfo=LA)
    hi = lo + timedelta(hours=2)
    got = sorted((f, j["name"]) for j in _cron()["jobs"] for f in _firings(j, monday) if lo <= f < hi)
    assert [n for _f, n in got] == ["Nightly"] * 4
    assert [f.strftime("%H:%M") for f, _n in got] == ["00:01", "00:35", "01:01", "01:35"]


@pytest.mark.parametrize("monday", WINDOW_MONDAYS)
def test_a_nightly_cancelled_while_it_waited_is_fired_again_until_the_night_ran(monday):
    """GitHub keeps one pending run per concurrency group, so a dispatch can cancel a waiting
    nightly. A cancelled run never started, so it wrote no marker: the guard admits the next
    firing (and the next), and stops admitting once a run recorded the night."""
    rg = nightly.run_guard()
    nj = next(j for j in _cron()["jobs"] if j["name"] == "Nightly")
    fires = [f.astimezone(timezone.utc) for f in _firings(nj, monday)]
    yesterday = {"league_day": monday - timedelta(days=1), "attempts": 1, "ok": True}
    for f in fires:                                         # cancelled, cancelled, ...: still admitted
        assert rg.nightly_decision(f, LA, yesterday)[0], f
    ran = {"league_day": monday, "attempts": 1, "ok": True}
    for f in fires[1:]:                                     # once it ran: the retries exit at the guard
        assert not rg.nightly_decision(f, LA, ran)[0], f
    failed = {"league_day": monday, "attempts": 1, "ok": False}
    assert rg.nightly_decision(fires[1], LA, failed)[0]    # a failed night: one more try, as ever


def test_the_window_run_and_the_bot_are_each_once_a_window(monkeypatch, tmp_path):
    # the window run: not due once its checklist is on file (test_any_other_night_it_is_not_due);
    # the bot: not due once its result file is on file, whichever phase wrote it
    ml.checklist_path(tmp_path, 8).parent.mkdir(parents=True, exist_ok=True)
    ml.checklist_path(tmp_path, 8).write_text(json.dumps(
        {"week": 8, "window": "2026-12-14", "closes": "2026-12-14T18:55", "lines": []}), encoding="utf-8")
    cfg = {"roster_moves": {"auto_apply": "dry_run"}, "commissioner": "Nick"}
    assert ba.due(tmp_path, now="2026-12-14T00:03:00", cfg=cfg)["due"]
    ba.result_path(tmp_path, 8).parent.mkdir(parents=True, exist_ok=True)
    ba.result_path(tmp_path, 8).write_text(json.dumps({"phase": "window"}), encoding="utf-8")
    d = ba.due(tmp_path, now="2026-12-14T00:20:00", cfg=cfg)
    assert not d["due"] and "has a bot run already" in d["why"]


def _run_job():
    import yaml
    return yaml.safe_load((WF / "run.yml").read_text(encoding="utf-8"))["jobs"]["run"]


def test_the_window_phase_is_in_the_run_job_before_the_nightly_and_soft():
    job = _run_job()
    assert job["concurrency"] == {"group": "newsletter-state", "cancel-in-progress": False}
    steps = job["steps"]
    ids = [s.get("id") for s in steps]
    by = {s.get("id"): s for s in steps}
    order = ["entry", "window", "window-commit", "bot-early-due", "bot-early-install", "bot-early",
             "bot-early-commit", "run", "commit-state", "bot-due"]
    assert [ids.index(i) for i in order] == sorted(ids.index(i) for i in order)
    assert by["window"]["if"] == "inputs.mode == 'nightly'"
    assert "python scripts/nightly.py --window" in by["window"]["run"]
    assert by["window"]["env"] == {"ENGINE_COMMIT": "${{ steps.pin.outputs.commit }}"}
    assert by["window-commit"]["if"] == "steps.window.outputs.checklist == 'true'"
    assert by["bot-early-due"]["if"] == ("steps.window.outputs.checklist == 'true' && "
                                         "steps.window-commit.outcome == 'success'")
    early = [s for s in steps if str(s.get("name", "")).startswith(("Window night (12:01)", "Yahoo bot (12:01)"))]
    assert len(early) == 7 and all(s.get("continue-on-error") is True for s in early)
    # the nightly never waits on the window phase: its step has no condition on it
    assert "window" not in str(by["run"].get("if", "")) and "bot-early" not in str(by["run"].get("if", ""))
    # the fallback stays: G3b's steps after the night's commit, --phase nightly
    assert by["bot-due"]["if"] == ("inputs.mode == 'nightly' && steps.run.outcome == 'success' && "
                                   "steps.commit-state.outcome == 'success'")
    assert "--phase nightly" in by["bot"]["run"] and "--phase window" in by["bot-early"]["run"]
    # the checklist's flags (CHECKLIST STOPPED) are written by the window's run now: its issue reads them
    led = next(s for s in steps if s.get("name") == "Open or comment on the ledger issue")
    assert "steps.window.outputs.ledger_flags == 'true'" in led["if"]


def test_still_one_group_and_no_new_firing():
    import yaml
    run = yaml.safe_load((WF / "run.yml").read_text(encoding="utf-8"))["jobs"]
    assert [j for j, v in run.items() if "concurrency" in v] == ["run"]
    for name in ("nightly.yml", "pretip.yml", "afternoon.yml", "entry.yml", "overrides-push.yml"):
        assert "concurrency:" not in (WF / name).read_text(encoding="utf-8"), name
    assert sorted(p.name for p in WF.glob("*.yml")) == ["afternoon.yml", "ask.yml", "botcheck.yml", "entry.yml", "newsletter.yml",
                                                       "nightly.yml", "overrides-push.yml", "pretip.yml", "run.yml"]
    assert [j["name"] for j in _cron()["jobs"]] == ["Nightly", "Pre-tip", "Afternoon tags",
                                                       "Sunday evening",      # WR1: Nick's, 12-21
                                                       "Last check", "Last check weekend"]      # Nick's, 12-27


# =============================================================================
# 3. the add before the drop (yahoo_bot.apply_lines, on test_bot_pages' recon-shaped fakes)
# =============================================================================

def Q(n, phase, player, pid, q=1, backup_for=None, team="Nick"):
    x = L(n, team, phase, player, pid)
    x.update(queue=q, entry=f"Q{q}")
    if backup_for is not None:
        x["backup_for"] = backup_for
    return x


def _taken(y, *pids, by="Benton"):
    for p in pids:
        y.fa.discard(p)
        y.rosters[by][p] = "BN"


QUEUED = lambda: [Q(1, "drop", "Tyler Brook", "1002"), Q(2, "add", "Free Agent One", "9001"),   # noqa: E731
                  Q(3, "add", "Free Agent Two", "9002", backup_for=2)]


def test_both_adds_gone_the_queued_drop_is_not_made_and_his_team_goes_on(tmp_path):
    y = FormYahoo()
    _taken(y, "9001", "9002")
    b, page, _ = real_bot(tmp_path, y)
    res = run_lines(QUEUED() + [L(4, "Nick", "il_activate", "Dana Cole", "1003")], "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "stopped"), (3, "stopped"), (4, "applied")]
    assert res.lines[0].reason.startswith("both adds gone before the drop: the drop wasn't made (+Free Agent One: ")
    assert "+Free Agent Two: " in res.lines[0].reason
    for x in res.lines[1:3]:
        assert x.reason == "gone before the queued drop (line 1): not tried again; the drop wasn't made"
    assert "1002" in y.rosters["Nick"] and [f for _, f in page.submits] == ["commisheditroster"]
    # the check only read the add page: it never selected or ticked anything
    assert all(f != "commishdropplayer" for _, f in page.submits)
    # the issue says so, and leaves those lines for a person
    rec = {"mode": "on", "week": 8, "window": "2026-12-14", "status": "done",
           "lines": [dict(x.to_dict(), text=f"line {x.n}") for x in res.lines]}
    body = ba.issue_body(rec, run_url="u", repo_url="r")
    assert "both adds gone before the drop: the drop wasn't made" in body
    assert "**Still for a person, in the checklist's order:**\n- 1. line 1\n- 2. line 2\n- 3. line 3" in body


def test_its_add_gone_and_no_backup_says_its_add(tmp_path):
    y = FormYahoo()
    _taken(y, "9001")
    b, page, _ = real_bot(tmp_path, y)
    res = run_lines(QUEUED()[:2], "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "stopped")] and page.submits == []
    assert res.lines[0].reason.startswith("its add gone before the drop: the drop wasn't made (+Free Agent One: ")


def test_the_backup_still_there_the_drop_is_made_and_the_backup_added(tmp_path):
    y = FormYahoo()
    _taken(y, "9001")
    b, page, _ = real_bot(tmp_path, y)
    res = run_lines(QUEUED(), "on", y, b)
    assert statuses(res) == [(1, "applied"), (2, "stopped"), (3, "applied")]
    assert res.lines[0].reason == "confirmed through the API; checked first: +Free Agent Two is still available"
    assert "a lost race" in res.lines[1].reason
    assert "1002" not in y.rosters["Nick"] and "9002" in y.rosters["Nick"]


def test_the_add_still_there_the_drop_the_add_and_the_backup_unused(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y)
    res = run_lines(QUEUED(), "on", y, b)
    assert statuses(res) == [(1, "applied"), (2, "applied"), (3, yb.UNUSED)]
    assert res.lines[0].reason.endswith("checked first: +Free Agent One is still available")
    # one more page read (Add Player, before the drop), the submits unchanged
    assert [f for _, f in page.submits] == ["commishdropplayer", "commishaddplayer"]
    assert sum("commishaddplayer" in u for u in page.navigations) == 2


def test_an_add_already_on_his_roster_or_freed_by_a_chat_drop_lets_the_drop_go_ahead(tmp_path):
    y = FormYahoo()
    y.fa.discard("9001")
    y.rosters["Nick"]["9001"] = "BN"                     # he made the add by hand already
    b, page, _ = real_bot(tmp_path, y)
    res = run_lines(QUEUED(), "on", y, b)
    assert statuses(res)[0] == (1, "applied")
    assert res.lines[0].reason.endswith("checked first: +Free Agent One is already on his roster")
    # a queued add may rely on another team's chat drop tonight (rule 11; every drop before every add)
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path / "b", y)
    res = run_lines([Q(1, "drop", "Tyler Brook", "1002"), L(2, "Hayden", "drop", "Lee Fox", "2002"),
                     Q(3, "add", "Lee Fox", "2002")], "on", y, b)
    assert statuses(res) == [(1, "applied"), (2, "applied"), (3, "applied")]
    assert res.lines[0].reason.endswith("checked first: +Lee Fox is dropped by Hayden at line 2, later tonight "
                                        "(rule 11)")


def test_a_chat_drop_is_never_checked_and_a_page_surprise_stops_his_team(tmp_path):
    y = FormYahoo()
    _taken(y, "9001", "9002")
    b, page, _ = real_bot(tmp_path, y)
    res = run_lines([L(1, "Nick", "drop", "Tyler Brook", "1002"), L(2, "Nick", "add", "Free Agent One", "9001")],
                    "on", y, b)
    assert statuses(res) == [(1, "applied"), (2, "stopped")]            # G3b's chat lines, unchanged
    assert "checked first" not in res.lines[0].reason
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path / "b", y, date="2026-12-13")          # the add page dated another day
    res = run_lines(QUEUED() + [L(4, "Nick", "il_activate", "Dana Cole", "1003")], "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "not_reached"), (3, "not_reached"), (4, "not_reached")]
    assert res.lines[0].reason.startswith("the add-before-drop check could not be made, so the drop wasn't: ")
    assert page.submits == []


def test_dry_run_walks_the_check_like_any_page_and_reports_it(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y, mode="dry_run")
    res = run_lines(QUEUED(), "dry_run", y, b)
    assert statuses(res) == [(1, "dry_run"), (2, "dry_run"), (3, yb.UNUSED)] and page.submits == []
    assert res.lines[0].reason == ("walked to the submit; nothing submitted; checked first: +Free Agent One is "
                                   "still available")
    assert "check_add_Free_Agent_One" in res.lines[0].screenshots[0].name
    _taken(y, "9001", "9002")
    b, page, _ = real_bot(tmp_path / "b", y, mode="dry_run")
    res = run_lines(QUEUED(), "dry_run", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "stopped"), (3, "stopped")] and page.submits == []
    assert "both adds gone before the drop" in res.lines[0].reason


def test_the_check_is_read_only_and_uses_the_tables_own_availability_step(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y)
    b.edit_rosters("Nick")
    assert b.available("Free Agent One", "9001")[:2] == (True, "")
    assert page.apid is None and page.ticks == set() and page.submits == []
    _taken(y, "9001")
    b.edit_rosters("Nick")
    ok, why, shots = b.available("Free Agent One", "9001")
    assert not ok and why.startswith("Free Agent One is not in Yahoo's list of players this team can add")
    assert shots == []                                       # "on" takes no screenshot of the check


# =============================================================================
# the bot's phase, and the words
# =============================================================================

def test_the_bots_result_and_issue_say_which_phase_it_ran_in():
    rec = {"mode": "dry_run", "week": 8, "window": "2026-12-14", "status": "done", "lines": [],
           "started_at": "2026-12-14T00:04:10-08:00", "phase": "window"}
    body = ba.issue_body(rec, run_url="u", repo_url="r")
    assert "Ran from the window's 12:01 AM run at 12:04 AM Pacific, before the nightly." in body
    body = ba.issue_body(dict(rec, phase="nightly", started_at="2026-12-14T00:16:00-08:00"), run_url="u", repo_url="r")
    assert "Ran after the nightly at 12:16 AM Pacific: the window's 12:01 AM run didn't publish" in body
    assert "Ran " not in ba.issue_body({k: v for k, v in rec.items() if k != "phase"}, run_url="u", repo_url="r")
    with pytest.raises(ba.BotApplyError, match="phase must be one of"):
        ba.run(".", 8, phase="noon")
    assert ba.PHASES == ("window", "nightly")


def _source_files():
    """Every file the queue's words live in (a whole-tree scan runs past the fast tier's 8 s)."""
    for m in ("move_ledger", "gm_moves", "gm_snapshot", "phone_entries", "yahoo_bot", "nightly"):
        yield ROOT / "modules" / f"{m}.py"
    for s in ("apply_entry", "bot_apply", "ledger"):
        yield ROOT / "scripts" / f"{s}.py"
    yield from sorted((WORKER / "src").glob("*.js"))
    yield from sorted((WORKER / "public").glob("*.js"))
    yield WORKER / "README.md"
    yield from sorted((ROOT / "docs" / "gm_agent").glob("*.md"))
    yield WF / "run.yml"


def test_no_league_rule_number_for_the_queue_anywhere():
    """Nick, 12-08: "I don't see why we need to add this to league rules." No "rule 18"."""
    pat = re.compile("rule" + r"\s*" + "18", re.IGNORECASE)
    hits = [f"{p.relative_to(ROOT)}:{i}" for p in _source_files() if p.is_file()
            for i, ln in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if pat.search(ln)]
    assert hits == []
    w = make_world(now=SAT)
    with pytest.raises(ml.EntryRefused) as e:
        ml.make_queue(w, "Hayden queue: +Desmond Bane -Pat Hayden01", [], [])
    assert str(e.value).startswith("only the commissioner (Nick) queues window moves for the bot: the queue is "
                                   "his own tool as commissioner. Hayden's window moves are made in Yahoo at "
                                   "the window")


def test_his_gm_and_his_entries_say_the_new_time():
    texts = {"queue.js": (WORKER / "src" / "queue.js").read_text(encoding="utf-8"),
             "moves.js": (WORKER / "public" / "moves.js").read_text(encoding="utf-8"),
             "INSTRUCTIONS.md": (ROOT / "docs" / "gm_agent" / "INSTRUCTIONS.md").read_text(encoding="utf-8")}
    for name, t in texts.items():
        assert "12:15" not in t and "12:05" in t, name
    assert "if both are gone, it doesn't make the drop" in texts["queue.js"]
    assert "the bot doesn't make its drop" in texts["INSTRUCTIONS.md"]
    row = {"row": "queue", "q": 1, "text": Q1, "window": "2026-11-09", "window_week": 4, "backup": "Devin Booker",
           "parsed": {"manager": "Nick", "add": ["Desmond Bane"], "drop": ["Pat Nick01"]}, "checks": ["ok"]}
    c = ae.queue_comment(row)
    assert "about 12:05 AM Pacific, a few minutes after the window opens" in c and "12:15" not in c
    assert "Before it makes the drop, the bot checks the add or its backup can still be added: if both are " \
           "gone, the drop isn't made." in c
    d = gmm.describe_queue("Nick", row, 2, ml)
    assert d["when"].startswith("the bot makes it at the Mon 11-09 window, about 12:05 AM")
