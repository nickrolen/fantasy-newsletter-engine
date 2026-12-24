"""scripts/bot_apply.py and its firing in run.yml (G3b, 2026-12-07;
claude/HANDOFF_G3B_YAHOO_BOT_WIRING_2026-12-07.md s.2.4-2.8).

Pinned:
  - due: a window day runs it; another day, a closed window, "off", a window already run
    (it runs once) don't; "on" with no lines doesn't, dry_run with none does (the page
    check); the config key is required; two checklists for one day raise;
  - run, in each mode, against the recon-shaped fakes of tests/test_bot_pages.py: the
    "started" result is written before the browser opens; the result and screenshots go
    to output/bot_runs/week{N}/; a name with no id refuses before any browser; a missing
    or expired session stops every line with the fresh-sign-in text;
  - the issue's text in each mode;
  - no session text anywhere (the sentinel sweep: stdout, the result, the issue, files);
  - the workflow: the bot's steps sit in run.yml's run job (the one concurrency group),
    after the night's state commit, nightly only, soft, the secret only as an env value;
  - the real config ships dry_run; the manifest carries output/bot_runs.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import bot_apply as ba                                   # noqa: E402
from modules import yahoo_bot as yb                      # noqa: E402
from test_bot_pages import FormPage, FormYahoo, TEAM_KEYS  # noqa: E402

SENTINEL = "SECRET-COOKIE-VALUE-g3b-55e1"
WEEK, DAY = 8, "2026-12-14"
CLOSES = "2026-12-14T16:55-08:00"
NOW = "2026-12-14T00:14:00-08:00"
PAIRS = [("Marcus Able", 1001), ("Tyler Brook", 1002), ("Dana Cole", 1003), ("Lee Fox", 2002),
         ("Free Agent One", 9001), ("Free Agent Two", 9002)]
KEY_MANAGERS = {v: k for k, v in TEAM_KEYS.items()}


def cfg(mode="dry_run"):
    return {"commissioner": "Nick", "roster_moves": {"auto_apply": mode}}


def line(n, team, phase, player):
    return {"n": n, "phase": phase, "team": team, "player": player, "other": None, "entry": 100 + n,
            "text": f"{team}: {'+' if phase == 'add' else '-'}{player}"}


def checklist(lines=None, week=WEEK, window=DAY, closes=CLOSES, stopped=()):
    return {"schema": 1, "week": week, "window": window, "closes": closes,
            "built_at": "2026-12-14T00:07:12-08:00", "run_id": "r1",
            "lines": list(lines or []), "stopped": list(stopped), "order": "...", "notes": []}


LINES = [line(1, "Nick", "drop", "Tyler Brook"), line(2, "Hayden", "drop", "Lee Fox"),
         line(3, "Nick", "add", "Free Agent One"), line(4, "Hayden", "add", "Tyler Brook")]


def base(tmp_path, cl=None, mode="dry_run", week=WEEK):
    b = tmp_path / "engine"
    (b / "output").mkdir(parents=True)
    (b / "config").mkdir()
    (b / "config" / "league_config.json").write_text(json.dumps(cfg(mode)), encoding="utf-8")
    if cl is not False:
        (b / "output" / f"move_checklist_week{week}.json").write_text(
            json.dumps(cl if cl is not None else checklist(LINES)), encoding="utf-8")
    return b


def session():
    return yb.StorageState({"cookies": [{"name": "c", "value": SENTINEL, "domain": ".yahoo.com",
                                         "path": "/"}], "origins": []})


def go(b, y=None, *, now=NOW, sess=None, pairs=PAIRS, **knobs):
    y = y or FormYahoo()
    page = FormPage(y, **knobs)
    launched = []

    def launcher(storage, decide):
        launched.append(1)
        return page
    rec = ba.run(b, WEEK, now=now, session=sess or session(), launcher=launcher,
                 read_roster=y.read_roster, pairs=pairs, key_managers=KEY_MANAGERS,
                 confirm_reads=2, confirm_wait_s=0)
    return rec, page, y, launched


# =============================================================================
# due: when the bot runs
# =============================================================================

def test_a_window_day_is_due(tmp_path):
    d = ba.due(base(tmp_path), now=NOW)
    assert d == {"due": True, "week": WEEK, "mode": "dry_run",
                 "why": "week 8's window (2026-12-14): 4 line(s), mode dry_run"}


@pytest.mark.parametrize("now,why", [
    ("2026-12-15T00:14:00-08:00", "no checklist for 2026-12-15"),     # another day
    ("2026-12-13T23:59:00-08:00", "no checklist for 2026-12-13"),
    ("2026-12-14T16:55:00-08:00", "window closed"),                   # at the close
    ("2026-12-14T18:00:00-08:00", "window closed"),
])
def test_another_day_or_a_closed_window_is_not(tmp_path, now, why):
    d = ba.due(base(tmp_path), now=now)
    assert d["due"] is False and why in d["why"]


def test_off_never_runs_and_the_key_is_required(tmp_path):
    b = base(tmp_path, mode="off")
    d = ba.due(b, now=NOW)
    assert d["due"] is False and "off" in d["why"]
    (b / "config" / "league_config.json").write_text(json.dumps({"roster_moves": {}}), encoding="utf-8")
    with pytest.raises(KeyError, match="auto_apply"):
        ba.due(b, now=NOW)


def test_on_with_no_lines_is_not_due_but_dry_run_is(tmp_path):
    assert ba.due(base(tmp_path / "a", checklist([]), mode="on"), now=NOW)["due"] is False
    assert ba.due(base(tmp_path / "b", checklist([]), mode="dry_run"), now=NOW)["due"] is True


def test_no_checklist_is_not_due_and_two_for_one_day_raise(tmp_path):
    assert ba.due(base(tmp_path / "a", cl=False), now=NOW)["due"] is False
    b = base(tmp_path / "b")
    (b / "output" / "move_checklist_week9.json").write_text(json.dumps(checklist(LINES, week=9)),
                                                           encoding="utf-8")
    with pytest.raises(ba.BotApplyError, match="2 checklists"):
        ba.due(b, now=NOW)


def test_it_runs_once(tmp_path):
    b = base(tmp_path)
    rec, page, _, _ = go(b)
    assert rec["status"] == "done"
    d = ba.due(b, now=NOW)
    assert d["due"] is False and "has a bot run already" in d["why"]
    again, page2, _, launched = go(b)
    assert again == {} and launched == [] and page2.navigations == []


def test_due_writes_the_workflows_outputs(tmp_path, monkeypatch, capsys):
    b = base(tmp_path)
    out = tmp_path / "gh_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    assert ba.main(["due", "--base-path", str(b), "--now", NOW]) == 0
    assert out.read_text(encoding="utf-8") == "due=true\nweek=8\nmode=dry_run\n"
    assert "bot: due: week 8's window" in capsys.readouterr().out
    out.write_text("", encoding="utf-8")
    ba.main(["due", "--base-path", str(b), "--now", "2026-12-15T00:14:00-08:00"])
    assert out.read_text(encoding="utf-8") == "due=false\nweek=\nmode=dry_run\n"


# =============================================================================
# run
# =============================================================================

def test_dry_run_walks_every_line_and_checks_the_pages(tmp_path):
    b = base(tmp_path)
    rec, page, y, _ = go(b)
    assert page.submits == [] and y.posts == []
    assert [(x["n"], x["status"]) for x in rec["lines"]] == [(1, "dry_run"), (2, "dry_run"),
                                                            (3, "dry_run"), (4, "dry_run")]
    assert rec["lines"][3]["reason"].startswith("not walked: Tyler Brook stays on the team")
    assert rec["page_check"]["ok"] is True and len(rec["page_check"]["screenshots"]) == 3
    shots = [p for x in rec["lines"] for p in x["screenshots"]] + rec["page_check"]["screenshots"]
    assert shots and all(p.startswith("output/bot_runs/week8/") and (b / p).is_file() for p in shots)
    on_disk = json.loads((b / "output" / "bot_runs" / "week8" / "result.json").read_text(encoding="utf-8"))
    assert on_disk == rec and rec["status"] == "done" and rec["window"] == DAY
    assert rec["lines"][0]["text"] == "Nick: -Tyler Brook"


def test_on_applies_and_confirms(tmp_path):
    b = base(tmp_path, mode="on")
    rec, page, y, _ = go(b)
    assert [x["status"] for x in rec["lines"]] == ["applied"] * 4
    assert rec["page_check"] is None and len(page.submits) == 4
    assert "1002" in y.rosters["Hayden"] and "9001" in y.rosters["Nick"]


def test_the_started_result_is_on_disk_before_the_browser_opens(tmp_path):
    b = base(tmp_path)
    seen = []

    def launcher(storage, decide):
        r = json.loads((b / "output" / "bot_runs" / "week8" / "result.json").read_text(encoding="utf-8"))
        seen.append(r["status"])
        raise RuntimeError("the browser would not start")
    y = FormYahoo()
    with pytest.raises(RuntimeError):
        ba.run(b, WEEK, now=NOW, session=session(), launcher=launcher, read_roster=y.read_roster,
               pairs=PAIRS, key_managers=KEY_MANAGERS)
    assert seen == ["started"]
    assert ba.due(b, now=NOW)["due"] is False                # never run again
    t, body = tmp_path / "t", tmp_path / "b"
    ba.write_issue(b, WEEK, run_url="RUN", repo_url="REPO", title_out=t, body_out=body)
    assert "stopped before it finished" in body.read_text(encoding="utf-8")


def test_a_name_with_no_id_leaves_that_move_alone_and_the_rest_go_on(tmp_path):
    b = base(tmp_path, mode="on")
    rec, page, y, launched = go(b, pairs=[p for p in PAIRS if p[0] != "Free Agent One"])
    assert launched == [1] and rec["aborted"] == "" and rec["status"] == "done"
    assert [x["status"] for x in rec["lines"]] == ["applied", "applied", "stopped", "applied"]
    assert "Free Agent One has no Yahoo id on file" in rec["lines"][2]["reason"]
    _, body = _issue(tmp_path, b)
    assert "**STOPPED:** Nick: +Free Agent One -- Free Agent One has no Yahoo id on file" in body


@pytest.mark.parametrize("mode", ["dry_run", "on"])
def test_no_session_stops_every_line_with_the_sign_in_text(tmp_path, monkeypatch, mode):
    monkeypatch.delenv("YAHOO_BOT_SESSION", raising=False)
    b = base(tmp_path, mode=mode)
    y = FormYahoo()
    rec = ba.run(b, WEEK, now=NOW, launcher=lambda s, d: pytest.fail("no browser without a session"),
                 read_roster=y.read_roster, pairs=PAIRS, key_managers=KEY_MANAGERS)
    assert rec["session_expired"] == yb.FRESH_SIGNIN_TEXT
    assert [x["status"] for x in rec["lines"]] == ["not_reached"] * 4
    t, body = tmp_path / "t", tmp_path / "b"
    ba.write_issue(b, WEEK, run_url="RUN", repo_url="REPO", title_out=t, body_out=body)
    assert f"**{yb.FRESH_SIGNIN_TEXT}**" in body.read_text(encoding="utf-8")


def test_a_sign_in_page_at_the_page_check_stops_every_line(tmp_path):
    b = base(tmp_path)
    y = FormYahoo()

    class Expired(FormPage):
        def goto(self, url):
            super().goto(url)
            self._url = "https://login.yahoo.com/?done=x"
    page = Expired(y)
    rec = ba.run(b, WEEK, now=NOW, session=session(), launcher=lambda s, d: page,
                 read_roster=y.read_roster, pairs=PAIRS, key_managers=KEY_MANAGERS)
    assert rec["page_check"]["ok"] is False and rec["session_expired"] == yb.FRESH_SIGNIN_TEXT
    assert [x["status"] for x in rec["lines"]] == ["not_reached"] * 4 and page.shots == []
    assert page.closed


def test_a_missing_team_key_refuses(tmp_path):
    b = base(tmp_path, checklist([line(1, "Somebody", "drop", "Tyler Brook")]), mode="on")
    y = FormYahoo()
    rec = ba.run(b, WEEK, now=NOW, session=session(), launcher=lambda s, d: pytest.fail("no browser"),
                 read_roster=y.read_roster, pairs=PAIRS, key_managers=KEY_MANAGERS)
    assert "the team keys" in rec["aborted"] and "Somebody" in rec["aborted"]


def test_run_when_not_due_does_nothing(tmp_path, capsys):
    b = base(tmp_path)
    rec, page, y, launched = go(b, now="2026-12-15T00:14:00-08:00")
    assert rec == {} and launched == [] and "bot: not due" in capsys.readouterr().out
    assert not (b / "output" / "bot_runs").exists()


# =============================================================================
# the issue
# =============================================================================

def _issue(tmp_path, b, committed="success"):
    t, body = tmp_path / "t.txt", tmp_path / "b.md"
    ba.write_issue(b, WEEK, run_url="https://gh/run/1", repo_url="https://gh/repo",
                   title_out=t, body_out=body, committed=committed)
    return t.read_text(encoding="utf-8").strip(), body.read_text(encoding="utf-8")


def test_the_dry_run_issue_says_what_it_would_have_done(tmp_path):
    b = base(tmp_path, checklist(LINES, stopped=[{"team": "Benton", "reason": "a reason", "entries": [9]}]))
    go(b)
    title, body = _issue(tmp_path, b)
    assert title == "Yahoo bot: week 8 window (Mon 12-14)"
    assert body.startswith("**Dry run** (`roster_moves.auto_apply` = `dry_run`): the bot walked each line")
    assert "Nothing was submitted" in body
    assert "1. **would do:** Nick: -Tyler Brook [screenshot 1](https://gh/repo/blob/main/output/bot_runs/week8/" in body
    assert "4. **would do:** Hayden: +Tyler Brook -- not walked: Tyler Brook stays" in body
    assert "Page check: Nick's Edit Roster, Add Player and Drop Player pages opened" in body
    assert "- Benton: a reason" in body
    assert "<details><summary>The bot's log</summary>" in body and "Bot (dry_run):" in body
    assert body.rstrip().endswith("Run: https://gh/run/1")


def test_the_on_issue_lists_applied_and_whats_left_for_a_person(tmp_path):
    b = base(tmp_path, mode="on")
    go(b, no_effect={("Hayden", "commishdropplayer")})
    title, body = _issue(tmp_path, b)
    assert body.startswith("**On** (`roster_moves.auto_apply` = `on`)")
    assert "1. **applied:** Nick: -Tyler Brook" in body
    assert "2. **STOPPED:** Hayden: -Lee Fox -- submitted, but the API does not show the move" in body
    assert "4. **not reached:** Hayden: +Tyler Brook -- Hayden stopped at line 2" in body
    left = body[body.index("**Still for a person"):]
    assert "- 2. Hayden: -Lee Fox" in left and "- 4. Hayden: +Tyler Brook" in left and "- 1." not in left


def test_the_issue_says_when_the_commit_failed(tmp_path):
    b = base(tmp_path)
    go(b)
    _, body = _issue(tmp_path, b, committed="failure")
    assert "were **not** committed" in body


def test_an_issue_with_no_result_file_says_so(tmp_path):
    b = base(tmp_path)
    _, body = _issue(tmp_path, b)
    assert "the bot left no result file" in body and "stopped before it finished" in body


# =============================================================================
# secrets
# =============================================================================

def test_no_session_text_anywhere(tmp_path, capsys, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    for mode in ("dry_run", "on"):
        b = base(tmp_path / mode, mode=mode)
        go(b)
        _, body = _issue(tmp_path / mode, b)
        assert SENTINEL not in body
        for p in b.rglob("*"):
            if p.is_file():
                assert SENTINEL.encode() not in p.read_bytes(), p
    out = capsys.readouterr()
    assert SENTINEL not in out.out + out.err + caplog.text


# =============================================================================
# the firing (run.yml), the config, the manifest
# =============================================================================

def _run_job():
    import yaml
    wf = ROOT / "deploy" / "state-repo" / ".github" / "workflows" / "run.yml"
    return yaml.safe_load(wf.read_text(encoding="utf-8"))["jobs"]["run"]


def test_the_bot_runs_inside_the_run_job_after_the_nights_commit_nightly_only():
    job = _run_job()
    assert job["concurrency"] == {"group": "newsletter-state", "cancel-in-progress": False}
    steps = job["steps"]
    ids = [s.get("id") for s in steps]
    for i in ("bot-due", "bot-install", "bot", "bot-commit"):
        assert i in ids, i
    assert ids.index("commit-state") < ids.index("bot-due") < ids.index("bot-install") \
        < ids.index("bot") < ids.index("bot-commit")
    by = {s.get("id"): s for s in steps}
    assert by["bot-due"]["if"] == ("inputs.mode == 'nightly' && steps.run.outcome == 'success' && "
                                   "steps.commit-state.outcome == 'success'")
    assert by["bot-install"]["if"] == "steps.bot-due.outputs.due == 'true'"
    assert by["bot"]["if"] == "steps.bot-due.outputs.due == 'true' && steps.bot-install.outcome == 'success'"
    # G3d: the same five steps twice -- "Yahoo bot (12:01)" from the window's 12:01 AM run,
    # before the nightly, and G3b's after the night's commit (the fallback)
    bot_steps = [s for s in steps if str(s.get("name", "")).startswith("Yahoo bot")]
    assert len(bot_steps) == 10 and all(s.get("continue-on-error") is True for s in bot_steps)
    early = [s for s in bot_steps if str(s["name"]).startswith("Yahoo bot (12:01)")]
    late = [s for s in bot_steps if s not in early]
    assert len(early) == len(late) == 5
    assert max(steps.index(s) for s in early) < ids.index("run") < ids.index("commit-state") \
        < min(steps.index(s) for s in late)
    for b in ("bot", "bot-early"):
        assert by[b]["env"]["YAHOO_BOT_SESSION"] == "${{ secrets.YAHOO_BOT_SESSION }}"
    assert all("YAHOO_BOT_SESSION" not in str(s.get("env", {})) for s in bot_steps
               if s is not by["bot"] and s is not by["bot-early"])
    assert "bot_apply.py due --base-path ." in by["bot-due"]["run"]
    assert 'bot_apply.py run --base-path . --week "$BOT_WEEK" --oauth oauth2.json --phase nightly' in by["bot"]["run"]
    assert 'bot_apply.py run --base-path . --week "$BOT_WEEK" --oauth oauth2.json --phase window' \
        in by["bot-early"]["run"]
    assert "playwright install --with-deps chromium" in by["bot-install"]["run"]
    for issue in (early[-1], late[-1]):
        assert "--label bot-run" in issue["run"] and "bot_apply.py issue" in issue["run"]


def test_the_bot_never_prints_its_session_in_the_workflow():
    wf = (ROOT / "deploy" / "state-repo" / ".github" / "workflows" / "run.yml").read_text(encoding="utf-8")
    for ln in wf.splitlines():
        s = ln.strip()
        if "YAHOO_BOT_SESSION" in s and not s.startswith("#"):
            assert s == "YAHOO_BOT_SESSION: ${{ secrets.YAHOO_BOT_SESSION }}", s


def test_the_real_config_ships_on():
    """Nick 12-17: real moves from the 12-21 window (was dry_run for 12-14). Nick 12-20: OFF
    for the 12-21 window only (the Nick-Garrett trade's attached drop). TR2 (12-21): back ON from
    the 12-28 window, with the trade-carries-its-drop build."""
    c = json.loads((ROOT / "config" / "league_config.json").read_text(encoding="utf-8"))
    assert yb.auto_apply_mode(c) == "on" and "12-21 window only" in c["roster_moves"]["_auto_apply"]
    assert "Back ON from the 12-28 window with TR2" in c["roster_moves"]["_auto_apply"]
    assert "_auto_apply" in c["roster_moves"] and c["commissioner"] == "Nick"


def test_the_bots_runs_are_state():
    m = json.loads((ROOT / "config" / "STATE_MANIFEST.json").read_text(encoding="utf-8"))
    assert any(d["path"] == ba.RUNS_DIR.as_posix() for d in m["dirs"])
