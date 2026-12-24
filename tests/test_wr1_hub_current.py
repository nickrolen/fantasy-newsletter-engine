"""WR1 (claude/HANDOFF_WR1_THE_HUB_STAYS_CURRENT_2026-12-21.md): the hub stays current.

  1. what counts as a change (scripts/monday_poll.changes), and the same reads as the run's
  2. one change, one refresh: the check end to end, a flip back, a refusal, the queue, a flaky read
  3. the plan: which firing checks, refreshes or does nothing (scripts/run_guard.py)
  4. the refresh (modules/nightly.py): its cause, its snapshot, the goals
  5. Value to you priced again for a changed roster only (modules/hub_v2/team_value.py)
  6. the workflow

Made-up league only (Marcus, Dana, Jordan, Tyler); no state, no network.
"""
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import actions_minutes as am                                   # noqa: E402
import monday_poll as mp                                       # noqa: E402
import run_guard as rg                                         # noqa: E402
from modules import advice_live, nba_injury_report as nr, nightly       # noqa: E402
from modules.fetch_injury_statuses import Tags                 # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
MON = date(2026, 12, 28)                                       # a window day; first tip 16:30, close 19:25
NOW = datetime(2026, 12, 28, 12, 0, tzinfo=LA)
MGRS = ("Marcus", "Dana", "Jordan", "Tyler")
FIXTURE = ROOT / "tests" / "fixtures" / "nba_injury_report" / "Injury-Report_2026-11-10_05_00PM.pdf"


def utc(t):
    return t.astimezone(timezone.utc)


# =============================================================================
# the made-up league, as Yahoo's client gives it
# =============================================================================

class League:
    """The four calls the check makes, in the shapes fetch_injury_statuses and check_rosters read."""

    def __init__(self):
        self.slots = {m: {f"{m} One": "PG", f"{m} Two": "BN", f"{m} Hurt": "IL"} for m in MGRS}
        self.status = {f"{m} Hurt": "O" for m in MGRS}         # player_details' status
        self.on_roster = {}                                    # the roster call's own status
        self.wire = {"Wire Good": "", "Wire Oth\u00e9r": "", "Wire Unlisted": ""}
        self.raw = [{"transaction_key": "k1"}]
        self.fail = 0

    def ids(self):
        return {n: i for i, n in enumerate(sorted(n for s in self.slots.values() for n in s), start=1)}

    def transactions(self, tran_types, count):
        if self.fail:
            self.fail -= 1
            raise RuntimeError("Yahoo said 999")
        return list(self.raw)

    def teams(self):
        return {f"478.l.9.t.{i}": {"name": f"Team {m}"} for i, m in enumerate(MGRS, start=1)}

    def to_team(self, key):
        m = MGRS[int(key.split(".")[-1]) - 1]
        ids = self.ids()
        return SimpleNamespace(roster=lambda: [
            {"player_id": ids[n], "name": n, "selected_position": p, "status": self.on_roster.get(n, "")}
            for n, p in self.slots[m].items()])

    def player_details(self, ids):
        names = {i: n for n, i in self.ids().items()}
        return [{"player_id": str(i), "name": {"full": names[i]}, "status": self.status.get(names[i])} for i in ids]

    def free_agents(self, pos):
        assert pos == "P"
        return [{"name": n, "status": t} for n, t in self.wire.items()]


KEYS = {f"478.l.9.t.{i}": m for i, m in enumerate(MGRS, start=1)}


def snap_of(lg, report=None, listed=("Wire Good", "Wire Other")):
    got = mp.read_league(lg, KEYS, {})
    return mp.snapshot(got["slots"], got["tags"], got["fa"], report, listed)


def report(status, day="2026-12-28", matchup="AAA@BBB"):
    return mp.report_block([{"game_date": day, "matchup": matchup, "player": n, "status": s}
                            for n, s in status.items()] or
                           [{"game_date": day, "matchup": matchup, "player": "Nobody Known", "status": "Out"}],
                           "2026-12-28T14:45-05:00", MON)


def test_the_check_reads_yahoo_as_the_run_does(monkeypatch, tmp_path):
    """A difference between the two reads would be a change for ever: one refresh every 15 minutes."""
    import importlib
    import check_rosters as cr
    from modules import data_loader, yahoo_auth
    fis = importlib.import_module("modules.fetch_injury_statuses")      # modules/__init__ exports a function by that name
    lg = League()
    lg.on_roster = {"Dana One": "Q", "Tyler Two": "GTD"}
    lg.status.update({"Dana Two": "D", "Jordan One": "P", "Tyler Hurt": "Out For Season", "Marcus Two": "NA"})
    lg.wire["Wire Good"] = "O"
    (tmp_path / "oauth2.json").write_text("{}")
    monkeypatch.setattr(fis, "YAHOO_API_AVAILABLE", True)
    monkeypatch.setattr(fis, "OAuth2", object, raising=False)
    monkeypatch.setattr(fis, "get_league", lambda oauth: lg)
    monkeypatch.setattr(yahoo_auth, "build_oauth", lambda *a, **k: None)
    monkeypatch.setattr(data_loader, "manager_for_team", lambda name, key, **k: KEYS[key])
    tags = fis.fetch_injury_statuses(str(tmp_path / "oauth2.json"), free_agents=["Wire Good", "Wire Other"])
    slots = {m: v["slots"] for m, v in cr.live_rosters(tmp_path / "oauth2.json").items()}
    run = mp.snapshot(slots, tags.to_json()["rostered"], tags.to_json()["free_agents"], None,
                      ["Wire Good", "Wire Other"])
    got = snap_of(lg)
    assert (got["rosters"], got["il"], got["tags"]) == (run["rosters"], run["il"], run["tags"])
    assert run["tags"]["Tyler Hurt"] == "OFS" and run["tags"]["Jordan One"] == "" == run["tags"]["Marcus Two"]
    assert mp.changes(run, got, MON) == [] == mp.changes(got, run, MON)
    assert set(mp.IL_SLOTS) == set(data_loader.IL_SLOTS)
    for t in (None, "", "Q", "Questionable", "D", "doubtful", "O", "Out", "OFS", "Out for the season", "P", "SUSP", "NA"):
        n = fis.normalize_injury_status(t)
        assert mp.priced_tag(t) == (n if n in mp.PRICED_TAGS else ""), t


def _texts(a, b):
    return [x["text"] for x in mp.changes(a, b, MON)]


def test_each_kind_of_change_is_named():
    lg = League()
    was = snap_of(lg)
    assert _texts(was, snap_of(lg)) == []
    lg.status["Marcus One"] = "O"
    assert _texts(was, snap_of(lg)) == ["Marcus One O"]
    del lg.status["Marcus One"]
    lg.wire["Wire Oth\u00e9r"] = "Q"                           # listed; Yahoo's spelling has the accent
    assert _texts(was, snap_of(lg)) == ["Wire Other Q"]
    lg.wire.update({"Wire Oth\u00e9r": "", "Wire Unlisted": "O"})      # on no list of the hub's
    assert _texts(was, snap_of(lg)) == []
    lg.slots["Dana"].update({"Dana Hurt": "BN", "Dana Two": "IL"})
    assert _texts(was, snap_of(lg)) == ["Dana's IL: Dana Two in, Dana Hurt out"]
    lg = League()
    lg.slots["Tyler"].pop("Tyler Hurt")
    lg.slots["Tyler"]["Wire Good"] = "BN"
    del lg.wire["Wire Good"]
    assert _texts(was, snap_of(lg)) == ["Tyler's roster: +Wire Good, -Tyler Hurt"]    # his IL spot is the same news


def test_a_probable_or_suspended_tag_prices_nothing_and_is_no_change():
    lg = League()
    was = snap_of(lg)
    lg.status.update({"Marcus One": "P", "Dana One": "SUSP"})
    assert _texts(was, snap_of(lg)) == []


def test_the_nba_report_counts_by_what_it_says_not_that_it_was_filed():
    lg = League()
    quiet = snap_of(lg, report({}))
    later = dict(report({}), filed_at="2026-12-28T15:00-05:00")
    assert _texts(quiet, snap_of(lg, later)) == []                                     # a new filing, nothing in it
    assert _texts(quiet, snap_of(lg, report({"Marcus One": "Out"}))) == ["NBA report: Marcus One out"]
    assert _texts(quiet, snap_of(lg, report({"Marcus Hurt": "Out"}))) == []            # Yahoo has him O already
    assert _texts(quiet, snap_of(lg, report({"Marcus One": "Probable", "Some Stranger": "Out"}))) == []
    q = snap_of(lg, report({"Marcus One": "Questionable"}))
    assert _texts(q, snap_of(lg, report({}))) == ["NBA report: Marcus One expected to play"]   # off it, his game still on
    gone = report({}, matchup="CCC@DDD")
    assert _texts(q, snap_of(lg, gone)) == []                                          # his game left the report
    assert _texts(q, snap_of(lg, None)) == []                                          # no report to read
    lg.status["Marcus One"] = "O"                                                      # Yahoo and the report together
    assert _texts(quiet, snap_of(lg, report({"Marcus One": "Out"}))) == ["Marcus One O"]


def test_the_check_reads_the_same_report_the_engine_reads():
    pdf = FIXTURE.read_bytes()
    want = [(e["game_date"], e["matchup"], e["name"], e["status"]) for e in nr.parse(pdf)["entries"]]
    rows = mp.pdf_entries(pdf)
    assert [(e["game_date"], e["matchup"], e["name"], e["status"]) for e in rows] == want and len(want) == 82
    assert [mp.fold(e["player"]) for e in rows] == [mp.fold(e["player"]) for e in nr.parse(pdf)["entries"]]
    assert set(mp.REPORT_TAG) == set(nr.STATUSES) and mp.NAME_RE.pattern == nr.NAME_RE.pattern
    with pytest.raises(mp.PollError, match="no rows"):
        mp.pdf_entries(b"%PDF-1.4 nothing")


# =============================================================================
# 2. one change, one refresh
# =============================================================================

def row(live, mode="refresh", outcome="ok", at="2026-12-28T09:00:00-08:00", **kw):
    return {"run_id": at + mode, "mode": mode, "outcome": outcome, "started_at": at,
            **({"live": live} if live else {}), **kw}


class World:
    """A state checkout and a Yahoo; tick() is one firing's check, land() the refresh it started."""

    def __init__(self, tmp_path, monkeypatch):
        self.base, self.state = tmp_path / "engine", tmp_path / "live"
        for d in (self.base / "config", self.state / "config", self.state / "data", self.state / "output"):
            d.mkdir(parents=True)
        cfg = {"yahoo": {"current_league_key": "478.l.9"}, "league_structure": {"time_zone": "America/Los_Angeles"},
               "manager_to_team": {m: f"Team {m}" for m in MGRS},
               "live_refresh": {"nba_report": {"index_url": "https://x/", "pdf_url": "https://x/{date}{hh}{mm}{ampm}",
                                               "time_zone": "America/New_York", "timeout_seconds": 1}}}
        (self.base / "config" / "league_config.json").write_text(json.dumps(cfg))
        (self.state / "config" / "RECORDS.json").write_text(json.dumps({"team_name_history": {
            "2026-27": {k: {"manager": m, "team_name": "Renamed"} for k, m in KEYS.items()}}}))
        self.lg, self.rows, self.logged = League(), [], ["k1"]
        self.gh, self.summary = tmp_path / "gh", tmp_path / "summary"
        monkeypatch.setenv("GITHUB_OUTPUT", str(self.gh))
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(self.summary))
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        self.waits, self.api = [], None
        self.rows.append(row(snap_of(self.lg)))

    def get(self, url, timeout, headers=None):
        if self.api is not None and "api.github.com" in url:
            return json.dumps(self.api(url)).encode()
        raise OSError("no network")

    def tick(self, mode="pretip", rc=0):
        (self.state / "output" / "nightly_runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in self.rows))
        (self.state / "data" / "transaction_log.jsonl").write_text(
            "".join(json.dumps({"row": "transaction", "key": k}) + "\n" for k in self.logged))
        for p in (self.gh, self.summary):
            p.write_text("")
        got = mp.main(["--base-path", str(self.base), "--state-dir", str(self.state), "--oauth", "x", "--mode", mode,
                       "--repo", "o/r", "--run-id", "7"], reader=lambda o, k, keys, names: mp.read_league(self.lg, keys, names),
                      get=self.get, now=utc(NOW), sleep=self.waits.append)
        assert got == rc
        if rc:
            return None
        out = dict(ln.split("=", 1) for ln in self.gh.read_text().splitlines())
        self.found = json.loads(out["found"])
        self.head = self.summary.read_text().splitlines()[0].removeprefix("### ")
        return out["go"] == "true"

    def land(self, outcome="ok", live=True, **kw):
        self.rows.append(row(snap_of(self.lg) if live else None, "poll", outcome, "2026-12-28T11:00:00-08:00",
                             found=self.found, **kw))
        self.logged = [r["transaction_key"] for r in self.lg.raw]


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def _tag(lg):
    lg.status["Marcus One"] = "O"


def _listed(lg):
    lg.wire["Wire Good"] = "Q"


def _il(lg):
    lg.slots["Dana"].update({"Dana Hurt": "BN", "Dana Two": "IL"})


def _roster(lg):
    lg.slots["Tyler"].pop("Tyler Two")


def _move(lg):
    lg.raw = [{"transaction_key": "k2", "type": "add", "status": "successful"}, *lg.raw]


@pytest.mark.parametrize("change, says", [
    (_tag, "Run: Marcus One O"), (_listed, "Run: Wire Good Q"), (_roster, "Run: Tyler's roster: -Tyler Two"),
    (_il, "Run: Dana's IL: Dana Two in, Dana Hurt out"), (_move, "Run: 1 new transaction(s)")])
def test_each_change_starts_exactly_one_refresh_and_none_starts_none(world, change, says):
    assert not world.tick() and world.head == "No run: checked at 12:00, nothing changed"
    change(world.lg)
    assert world.tick() and world.head == says
    world.land()
    assert [world.tick() for _ in range(3)] == [False] * 3


def test_a_tag_that_flips_back_is_a_change_each_time(world):
    for _ in range(4):                                         # O, healthy, O, healthy
        world.lg.status["Marcus One"] = None if world.lg.status.get("Marcus One") else "O"
        assert world.tick()
        world.land()
        assert not world.tick()


def test_a_run_that_built_no_priced_hub_leaves_its_change_to_be_found(world):
    _tag(world.lg)
    seen = snap_of(world.lg)
    world.rows += [row(seen, outcome="ok", facts_only=True), row(None, "nightly", "refused"),
                   row(None, "closing"), row(None, "afternoon", "unchanged")]
    assert world.tick()
    world.rows.append(row(seen, "refresh", "locked"))          # games on: the hub was built, prices locked
    assert not world.tick()


def test_a_change_two_refreshes_could_not_land_starts_no_third_today(world):
    _tag(world.lg)
    for _ in range(2):
        assert world.tick()
        world.land("refused", live=False)
    assert not world.tick() and world.head.startswith("No run: Marcus One O -- 2 refreshes today didn't land it")
    _listed(world.lg)                                          # another change still goes
    assert world.tick() and [x["who"] for x in world.found] == ["Wire Good"]
    world.rows = [dict(r, started_at=r["started_at"].replace("12-28", "12-27")) for r in world.rows]
    assert world.tick() and len(world.found) == 2              # tomorrow it is tried again


def test_a_refresh_that_ran_but_never_shows_the_change_is_no_loop(world):
    _tag(world.lg)
    old = world.rows[0]["live"]
    for _ in range(2):
        assert world.tick()
        world.rows.append(row(old, "poll", "ok", "2026-12-28T11:00:00-08:00", found=world.found))
    assert not world.tick()


def test_one_flaky_read_never_turns_the_day_red_and_an_outage_does(world, capsys):
    world.lg.fail = 2
    assert not world.tick() and world.waits == [20, 60]
    world.lg.fail = 3
    world.tick(rc=1)
    assert "POLL REFUSED: Yahoo could not be read, 3 tries (RuntimeError: Yahoo said 999)" in capsys.readouterr().out


def test_nothing_to_compare_with_refuses(world, capsys):
    world.rows = [row(None)]
    world.tick(rc=1)
    assert "force a Nightly once" in capsys.readouterr().out


def _queue(jobs):
    def api(url):
        if url.endswith("/jobs?per_page=50"):
            return {"jobs": [{"name": n, "status": s} for n, s in jobs]}
        return {"workflow_runs": [{"id": 7, "name": "Pre-tip", "status": "in_progress"},
                                  {"id": 5, "name": "Entry", "status": "queued"},
                                  {"id": 4, "name": "Nightly", "status": "completed"}]}
    return api


@pytest.mark.parametrize("jobs, monday, midweek", [
    ([("entry / run", "in_progress")], False, True),           # Monday: the next check is 15 minutes away
    ([("entry / run", "queued")], False, False),               # ours would cancel the one already waiting
    ([("draft", "in_progress")], False, True),
    ([("pretip / guard", "in_progress")], True, True),         # a guard holds nothing
    ([], True, True)])                                         # accepted by GitHub, never started (12-07)
def test_a_change_found_while_a_run_is_going_waits(world, monkeypatch, jobs, monday, midweek):
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    world.api = _queue(jobs)
    _tag(world.lg)
    assert world.tick() is monday
    if not monday:
        assert world.head.startswith("No run: Marcus One O waits: Entry is ")
    assert world.tick("afternoon") is midweek
    world.api = None                                           # the API can't be read: the group still queues them
    assert world.tick()


# =============================================================================
# 3. the plan
# =============================================================================

def kinds(day, times, mode):
    f = rg.monday_decision if mode == "pretip" else rg.afternoon_decision
    none = ROOT / "tests" / "__no_state__"
    return [f(utc(datetime(day.year, day.month, day.day, *map(int, t.split(":")), tzinfo=LA)), ROOT, none)[0]
            for t in times]


DAILY = ("08:30", "11:30", "15:30", "20:30")


@pytest.mark.parametrize("day, want", [
    (date(2026, 12, 22), ["poll", "poll", "afternoon", None]),         # Tue, first tip 16:00
    (date(2026, 12, 26), ["afternoon", "poll", "poll", None]),         # Sat, first tip 10:00: tags after it too
    (date(2026, 12, 27), ["poll", "afternoon", "poll", "poll"]),       # Sun, first tip 12:30, and the evening
    (date(2026, 12, 24), ["poll", "poll", "poll", None]),              # no games
    (date(2026, 12, 28), [None, None, None, None])])                   # a window Monday: the pre-tip job's
def test_the_tuesday_to_sunday_plan(day, want):
    assert kinds(day, DAILY, "afternoon") == want


def test_every_monday_firing_checks_until_the_closing_run_is_next():
    ts = [f"{h:02d}:{m:02d}" for h in range(7, 20) for m in (0, 15, 30, 45)]
    k = dict(zip(ts, kinds(MON, ts, "pretip")))
    assert [t for t, x in k.items() if x == "pretip"] == ["15:45", "16:00", "16:15"]
    assert [t for t, x in k.items() if x == "closing"] == ["19:30", "19:45"]
    assert [t for t, x in k.items() if x is None] == ["19:15"]           # 10 minutes to the 19:25 close
    assert sum(x == "poll" for x in k.values()) == 52 - 6


def test_the_sunday_check_leaves_time_to_claim_and_is_the_cron_job_orgs():
    cfg = json.loads((ROOT / "config/league_config.json").read_text(encoding="utf-8"))["live_refresh"]
    job = am.job(ROOT, "Sunday evening")
    assert (job["times"], job["days"], job["workflow"]) == ([cfg["sunday_check"]], ["Sun"], "afternoon.yml")
    pre = am.job(ROOT, "Pre-tip")
    assert sorted(cfg["monday_poll_slots"]) == list(range(0, 60, pre["every_minutes"]))
    at = datetime.strptime(cfg["sunday_check"], "%H:%M").time()
    d = date(2026, 12, 27)
    while d <= date(2027, 4, 11):                              # after every Sunday's last tip, from here on
        tips = rg.tip_times(ROOT, d, LA, ROOT)
        assert not tips or tips[-1].time() < at, d
        d += timedelta(days=7)
    assert at.hour < 22


def test_a_check_is_not_called_a_run_before_it_has_looked(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "s"))
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "o"))
    assert rg.main(["afternoon", "--now", "2026-12-22T19:30:00Z"]) == 0
    assert (tmp_path / "s").read_text().startswith("### Check: has anything changed?")
    assert (tmp_path / "o").read_text().splitlines() == ["go=false", "poll=true"]


# =============================================================================
# 4. the refresh
# =============================================================================

def _run(tmp_path, lg, mode="poll", now=NOW, before=None, keys=()):
    out = tmp_path / "output"
    out.mkdir(parents=True, exist_ok=True)
    if before is not None:
        (out / "nightly_runs.jsonl").write_text(json.dumps(row(before)) + "\n")
    run = nightly.Run(tmp_path, mode, now=now, echo=lambda *a: None, **({"cause": "x"} if mode == "refresh" else {}))
    got = mp.read_league(lg, KEYS, {})
    run.ctx["sync"] = {"log": {"new_keys": list(keys)}, "slots": got["slots"]}
    run.ctx["tags"] = Tags({n: t or "HEALTHY" for n, t in got["tags"].items()},
                           {mp.strip_accents(n): t or "HEALTHY" for n, t in lg.wire.items()})
    return run


def test_the_refresh_names_its_cause_from_what_it_read(tmp_path):
    lg = League()
    was = snap_of(lg)
    _tag(lg)
    _il(lg)
    run = _run(tmp_path, lg, before=was)
    assert run.step_moves() == "Dana's IL: Dana Two in, Dana Hurt out; Marcus One O"
    with pytest.raises(nightly.NothingNew):                    # another run covered it first
        _run(tmp_path, lg, before=snap_of(lg)).step_moves()


def test_the_snapshot_of_a_run_is_the_checks_own(tmp_path):
    lg = League()
    _tag(lg)
    got = _run(tmp_path, lg).live_snapshot(["Wire Good", "Wire Other"])
    assert mp.changes(got, snap_of(lg), MON) == [] and got["listed"] == ["Wire Good", "Wire Other"]
    assert _run(tmp_path, lg).ctx.get("live") is None          # recorded by the hub step alone


def test_a_row_carries_the_snapshot_only_behind_a_built_hub(tmp_path, monkeypatch):
    monkeypatch.setenv("LIVE_FOUND", '[{"k":"tag","who":"Marcus One","to":"O","text":"Marcus One O"}]')
    lg = League()
    for last, want in ((lambda: None, True), (lambda: 1 / 0, False)):
        run = _run(tmp_path, lg)
        steps = {n: (lambda: None) for n in run.steps()}
        steps["hub"] = lambda run=run, last=last: (run.ctx.__setitem__("live", run.live_snapshot([])), last())
        got = run.execute(steps)
        assert ("live" in got) is want and mp.is_baseline(got) is want
        assert got["found"][0]["who"] == "Marcus One"


def test_an_afternoon_check_whose_line_stood_still_builds_the_hub_for_an_il_swap(tmp_path):
    lg = League()
    was = snap_of(lg)
    tue = datetime(2026, 12, 22, 15, 30, tzinfo=LA)
    run = _run(tmp_path, lg, "afternoon", tue, was)
    run.ctx["line"] = {"outcome": "unchanged"}
    assert run._afternoon_unchanged()
    _il(lg)
    run = _run(tmp_path, lg, "afternoon", tue, was)
    run.ctx["line"] = {"outcome": "unchanged"}
    assert not run._afternoon_unchanged()


TUE = datetime(2026, 12, 29, 9, 0, tzinfo=LA)


@pytest.mark.parametrize("mode, now, changed, want", [
    ("poll", NOW, True, True), ("refresh", NOW, False, True), ("pretip", NOW, True, True),
    ("pretip", NOW, False, False), ("nightly", NOW, True, False),
    ("poll", datetime(2026, 12, 28, 19, 26, tzinfo=LA), True, False),                  # the window has closed
    ("poll", TUE, True, False), ("refresh", TUE, True, False)])
def test_the_goals_are_priced_again_while_the_window_is_open(tmp_path, monkeypatch, mode, now, changed, want):
    lg = League()
    was = snap_of(lg)
    if changed:
        _tag(lg)
    got = {}

    def new(base, now, *, run_id, mode, cause, echo=print, reprice_goals=False):
        got["goals"] = reprice_goals
        return {"block": {}, "lines": [], "detail": "d"}

    def old(base, now, *, run_id, mode, cause, echo=print):    # advice_live before AP1
        got["goals"] = "not passed"
        return {"block": {}, "lines": [], "detail": "d"}
    monkeypatch.setattr(advice_live, "run_step", new)
    detail = _run(tmp_path, lg, mode, now, was).step_advice()
    assert got["goals"] is want and ("goals re-priced" in detail) is want
    monkeypatch.setattr(advice_live, "run_step", old)
    assert _run(tmp_path, lg, mode, now, was).step_advice() == "d" and got["goals"] == "not passed"


def test_a_midweek_transaction_is_not_called_a_monday_move():
    tx = [{"type": "add", "key": "k", "players": [{"name": "A One", "action": "add", "to": {"manager": "Dana"}}]}]
    assert nightly.moves_cause(tx) == "Monday move: Dana added A One"
    assert nightly.moves_cause(tx, monday=False) == "Yahoo move: Dana added A One"


# =============================================================================
# 5. Value to you
# =============================================================================

@pytest.mark.slow
def test_only_the_changed_roster_is_priced_again(monkeypatch):
    import test_vty1_value_by_range as V
    from modules import marginal_value as mv
    from modules.hub_v2 import team_value as TVM
    stages = {"regular_season": (2, 5), "playoffs": (6, 6), "cup": (7, 7)}
    monkeypatch.setattr(mv, "stage_weeks", lambda season, stage: stages.get(stage))
    w = V._world(3)
    _projs, rosters, _nba, _weeks, fas = w
    fas = fas[:4]
    ctx, bw, teams = V._ctx(w)
    rl = V._ranges(bw)
    at = datetime(2026, 11, 1, 9, 0, tzinfo=LA)
    kw = dict(kind="monday", sims=48, seed=11)
    night = TVM.record(TVM.span_price(ctx, rosters, fas, rl, [2, 3], bw, teams), now=at, horizon=[2, 3],
                       active=rosters, ranges=rl, **kw)
    night = json.loads(json.dumps(night))
    use = dict(horizon=[2, 3], fa=fas, ranges=rl, wk_dates=bw)
    before = TVM.reuse(night, None, now=at, active=rosters, **use)
    now = at + timedelta(hours=2)
    swapped = {m: list(v) for m, v in rosters.items()}
    swapped["Tyler"] = swapped["Tyler"][1:]                    # Tyler put a player in IL: one active spot open
    stale = TVM.reuse(night, None, now=now, active=swapped, **use)
    assert set(stale["stale"]["managers"]) == {"Tyler"} and "Tyler" not in stale["horizon"]

    calls = []
    real = TVM.span_price
    monkeypatch.setattr(TVM, "span_price", lambda c, a, *r: calls.append(sorted(a)) or real(c, a, *r))
    ctx2, *_ = V._ctx(w)
    rec = TVM.reprice_changed(ctx2, night, {"Tyler": swapped["Tyler"]}, fas, rl, [2, 3], bw, teams, now=now, **kw)
    assert calls == [["Tyler"]]
    rec = json.loads(json.dumps(rec))                          # as the next run reads it
    after = TVM.reuse(rec, None, now=now + timedelta(hours=1), active=swapped, **use)
    assert after["stale"] == {"all": None, "managers": {}, "ranges": {}}
    for m in ("Marcus", "Dana", "Jordan"):                     # untouched, to the bit
        assert after["horizon"][m] == before["horizon"][m]
        assert all(after["ranges"][k][m] == before["ranges"][k][m] for k in before["ranges"])
    # his numbers are the ones a whole night's pricing on today's rosters would give him
    ctx3, *_ = V._ctx(w)
    full = real(ctx3, swapped, fas, rl, [2, 3], bw, teams)
    for k in after["ranges"]:
        assert after["ranges"][k]["Tyler"] == full["ranges"][k]["Tyler"], k
    assert after["priced_by"] == {"Tyler": now.isoformat()} and after["priced_at"] == at.isoformat()
    assert {k: v for k, v in rec.items() if k != "repriced"} == night
    # he moves again: his own record is stale, the night's still isn't used for him
    swapped["Tyler"] = swapped["Tyler"][1:]
    again = TVM.reuse(rec, None, now=now, active=swapped, **use)
    assert set(again["stale"]["managers"]) == {"Tyler"} and "Tyler" not in again["horizon"]
    # after the close the weeks move on: every manager, the repriced one too, from his by-week values
    ahead = [r for r in rl if r.key == "cup"]
    swapped["Tyler"] = rosters["Tyler"][1:]
    moved = TVM.reuse(rec, None, now=now, active=swapped, **dict(use, horizon=[3, 4], ranges=ahead))
    assert not moved["stale"]["managers"] and set(moved["horizon"]) == set(V.MGRS)


def test_a_failed_repricing_leaves_the_dash_and_says_so():
    from modules.hub_v2 import data as D
    notes = D.soft_notes({"v2": {"fa_value": {"stale": {"all": None, "managers": {"Tyler": "his roster changed"},
                                                        "ranges": {}, "reprice_error": "Tyler: ValueError: x"}}}})
    assert notes == ["Value to you for Tyler not shown (dashes): his roster changed",
                     "Value to you couldn't be priced again: Tyler: ValueError: x"]


# =============================================================================
# 6. the workflow
# =============================================================================

def test_the_workflow_checks_starts_and_keeps_the_change():
    import yaml
    wf = ROOT / "deploy" / "state-repo" / ".github" / "workflows"
    load = lambda n: yaml.safe_load((wf / n).read_text(encoding="utf-8"))        # noqa: E731
    jobs = load("run.yml")["jobs"]
    guard = jobs["guard"]
    live = next(s for s in guard["steps"] if (s.get("with") or {}).get("path") == "live")
    assert live["if"] == "steps.guard.outputs.poll == 'true'"
    assert set(live["with"]["sparse-checkout"].split()) == {"/" + mp.RUNS_REL, "/" + mp.LOG_REL, "/" + mp.MARKER_REL,
                                                                  "/config/RECORDS.json"}
    poll = next(s for s in guard["steps"] if s.get("id") == "poll")
    assert "--state-dir live" in poll["run"] and '--mode "$MODE"' in poll["run"]
    assert guard["outputs"]["found"] == "${{ steps.poll.outputs.found }}"
    run = next(s for s in jobs["run"]["steps"] if s.get("id") == "run")
    assert run["env"]["LIVE_FOUND"] == "${{ needs.guard.outputs.found }}"
    assert 'elif [ "$KIND" = poll ]; then\n  set -- --poll' in run["run"]
    # a change found on a Tuesday runs the check's refresh, not the afternoon run
    assert run["run"].index('"$KIND" = poll') < run["run"].index('"$MODE" = afternoon')
    for n in ("pretip.yml", "afternoon.yml"):
        assert load(n)["permissions"] == {"contents": "write", "issues": "write", "actions": "read"}, n
    # the queue the check looks at: every job of every workflow in the one group
    grouped = {j for p in wf.glob("*.yml") for j, v in load(p.name)["jobs"].items()
               if (v.get("concurrency") or {}).get("group") == "newsletter-state"}
    assert grouped == set(mp.GROUP_JOBS)
