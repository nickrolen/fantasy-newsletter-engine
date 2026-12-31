"""12-31: `bot_apply.py check` and botcheck.yml -- is the Yahoo bot signed in, any day, changing nothing."""
import yaml

import pytest

from test_bot_apply import (DAY, KEY_MANAGERS, NOW, ROOT, SENTINEL, FormPage, FormYahoo, ba, base, session, yb)

WF = ROOT / "deploy" / "state-repo" / ".github" / "workflows" / "botcheck.yml"


def go(tmp_path, page, *, now=NOW, mode="on", sess=None, cl=False):
    said, decided = [], []
    b = base(tmp_path, cl, mode=mode)

    def launcher(storage, decide):
        decided.append(decide)
        return page
    rc = ba.check(b, session=sess or session(), launcher=launcher, now=now, out_dir=tmp_path / "shots",
                  key_managers=KEY_MANAGERS, out=said.append)
    return rc, " ".join(said), b, decided


@pytest.mark.parametrize("mode", ["on", "dry_run", "off"])
def test_signed_in_and_nothing_touched_whatever_the_config_says(tmp_path, mode):
    page = FormPage(FormYahoo())
    rc, said, b, decided = go(tmp_path, page, mode=mode)
    assert rc == 0 and said.startswith("SIGNED IN. The bot opened its 3 pages")
    assert page.submits == [] and page.closed
    # every write is refused by the browser's own router too, even with the config "on"
    assert decided[0]("POST", "https://basketball.fantasysports.yahoo.com/nba/16778/1/commishdropplayer", False) != "continue"
    assert not (b / "output" / "bot_runs").exists()                      # the window's own run is still due
    assert SENTINEL not in said


def test_a_sign_in_page_is_not_signed_in(tmp_path):
    class Expired(FormPage):
        def goto(self, url):
            super().goto(url)
            self._url = "https://login.yahoo.com/?done=x"
    page = Expired(FormYahoo())
    rc, said, _b, _d = go(tmp_path, page)
    assert rc == 1 and said.startswith("NOT SIGNED IN.") and "bot_login.py" in said and page.closed and page.shots == []


def test_no_secret_is_not_signed_in(tmp_path, monkeypatch):
    monkeypatch.delenv(yb.SECRET_NAME, raising=False)
    said = []
    assert ba.check(base(tmp_path, False), launcher=lambda s, d: pytest.fail("no browser"), now=NOW,
                    out_dir=tmp_path / "s", key_managers=KEY_MANAGERS, out=said.append) == 1
    assert said[0].startswith("NOT SIGNED IN.")


def test_another_days_form_says_signed_in_but(tmp_path):
    rc, said, _b, _d = go(tmp_path, FormPage(FormYahoo()), now="2026-12-15T10:00:00-08:00")      # the fake's forms are DAY's
    assert DAY == "2026-12-14" and rc == 1 and said.startswith("SIGNED IN, but a page isn't what the bot expects")


def test_a_browser_that_fails_says_nothing_about_the_sign_in(tmp_path):
    def boom(storage, decide):
        raise RuntimeError("chromium did not start")
    said = []
    assert ba.check(base(tmp_path, False), session=session(), launcher=boom, now=NOW, out_dir=tmp_path / "s",
                    key_managers=KEY_MANAGERS, out=said.append) == 1
    assert said[0].startswith("NOT CHECKED: RuntimeError")


def test_the_workflow_is_a_button_and_read_only():
    text = WF.read_text(encoding="utf-8")
    w = yaml.safe_load(text)
    assert w["name"] == "Bot check" and w[True] == {"workflow_dispatch": None} and w["permissions"] == {"contents": "read"}
    job = w["jobs"]["check"]
    assert "concurrency" not in job and all(s.get("with", {}).get("persist-credentials") is False for s in job["steps"]
                                            if "checkout" in s.get("uses", ""))
    runs = "\n".join(s.get("run", "") for s in job["steps"])
    assert "bot_apply.py check" in runs and "bot_apply.py run" not in runs
    assert "git push" not in runs and "state_overlay.py out" not in runs and "upload-artifact" not in text
    assert [s["name"] for s in job["steps"] if "YAHOO_BOT_SESSION" in str(s.get("env", ""))] == ["Is the bot signed in?"]
