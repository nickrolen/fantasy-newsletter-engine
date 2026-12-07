"""The Yahoo bot's two run-once scripts (G3a, 2026-12-07): scripts/bot_login.py and
scripts/bot_recon.py. No browser, no network: the browser is a recording fake.

Pinned:
  - bot_login refuses a path inside the repo folder (or any git working tree), before a
    browser opens; it prints only the path, the cookie count and the size, never a
    cookie's value; it saves nothing until Yahoo's sign-in page is behind it;
  - bot_recon submits nothing (the fake records every submit, click and fill: none), its
    browser router aborts every write, it never screenshots or saves the sign-in page,
    and its summary never records a hidden input's value.
"""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SENTINEL = "COOKIE-VALUE-should-never-print-91c2"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


login = _load("bot_login")
recon = _load("bot_recon")


def state(n=4):
    return {"cookies": [{"name": f"Y{i}", "value": SENTINEL, "domain": ".yahoo.com", "path": "/",
                         "expires": -1, "httpOnly": True, "secure": True, "sameSite": "Lax"}
                        for i in range(n)],
            "origins": [{"origin": "https://www.yahoo.com",
                         "localStorage": [{"name": "k", "value": SENTINEL}]}]}


# =============================================================================
# bot_login
# =============================================================================

@pytest.mark.parametrize("rel", ["yahoo_bot_session.json", "config/yahoo_bot_session.json",
                                 "_to_delete/g3/s.json"])
def test_login_refuses_a_path_inside_the_repo(rel):
    with pytest.raises(login.RefusedPath, match="inside the repo"):
        login.check_out_path(ROOT / rel)


def test_login_refuses_any_git_working_tree_and_non_json(tmp_path):
    (tmp_path / "other_repo" / ".git").mkdir(parents=True)
    with pytest.raises(login.RefusedPath, match="git working tree"):
        login.check_out_path(tmp_path / "other_repo" / "s.json")
    with pytest.raises(login.RefusedPath, match="json"):
        login.check_out_path(tmp_path / "s.txt")
    assert login.check_out_path(tmp_path / "s.json") == (tmp_path / "s.json").resolve()


def test_login_main_refuses_before_opening_a_browser(capsys):
    opened = []
    rc = login.main(["--out", str(ROOT / "yahoo_bot_session.json")],
                    launcher=lambda: opened.append(1), ask=lambda p: "")
    assert rc == 2 and opened == []
    assert not (ROOT / "yahoo_bot_session.json").exists()
    assert "REFUSED" in capsys.readouterr().out


class FakeLoginBrowser:
    def __init__(self, urls, st):
        self.urls, self.st, self.gotos, self.closed = list(urls), st, [], False

    def goto(self, url):
        self.gotos.append(url)

    def url(self):
        return self.urls.pop(0) if len(self.urls) > 1 else self.urls[0]

    def storage_state(self):
        return self.st

    def close(self):
        self.closed = True


def test_login_saves_outside_the_repo_and_prints_no_cookie_value(tmp_path, capsys):
    out = tmp_path / "home" / "yahoo_bot_session.json"
    b = FakeLoginBrowser(["https://login.yahoo.com/account/challenge", "https://www.yahoo.com/"], state(4))
    rc = login.main(["--out", str(out)], launcher=lambda: b, ask=lambda p: "")
    printed = capsys.readouterr().out
    assert rc == 0 and b.closed and b.gotos == ["https://login.yahoo.com/"]
    assert SENTINEL not in printed
    assert str(out.resolve()) in printed and "4 Yahoo cookies" in printed
    assert "still on Yahoo's sign-in page" in printed          # the first Enter was too early
    assert "YAHOO_BOT_SESSION" in printed and "New repository secret" in printed
    assert "github.com/nickrolen/newsletter-state/settings/secrets/actions" in printed
    assert json.loads(out.read_text(encoding="ascii")) == state(4)


def test_login_saves_nothing_without_a_yahoo_sign_in(tmp_path, capsys):
    out = tmp_path / "s.json"
    b = FakeLoginBrowser(["https://www.yahoo.com/"], {"cookies": [], "origins": []})
    answers = iter(["", "q"])
    rc = login.main(["--out", str(out)], launcher=lambda: b, ask=lambda p: next(answers))
    assert rc == 1 and not out.exists() and b.closed
    assert "No Yahoo sign-in found" in capsys.readouterr().out


GOOGLE_SENTINEL = "GOOGLE-COOKIE-should-never-be-saved-5e1a"


def with_google(st):
    st = json.loads(json.dumps(st))
    st["cookies"] += [{"name": "SID", "value": GOOGLE_SENTINEL, "domain": ".google.com", "path": "/"},
                      {"name": "X", "value": GOOGLE_SENTINEL, "domain": "accounts.google.com", "path": "/"},
                      {"name": "Z", "value": GOOGLE_SENTINEL, "domain": ".notyahoo.com", "path": "/"}]
    st["origins"].append({"origin": "https://accounts.google.com",
                          "localStorage": [{"name": "g", "value": GOOGLE_SENTINEL}]})
    return st


def test_yahoo_only_keeps_yahoo_and_drops_google():
    kept = login.yahoo_only(with_google(state(3)))
    assert len(kept["cookies"]) == 3 and all(c["domain"] == ".yahoo.com" for c in kept["cookies"])
    assert [o["origin"] for o in kept["origins"]] == ["https://www.yahoo.com"]
    assert GOOGLE_SENTINEL not in json.dumps(kept)
    assert login._is_yahoo("login.yahoo.com") and login._is_yahoo(".yahoo.com")
    assert not login._is_yahoo("notyahoo.com") and not login._is_yahoo("yahoo.com.evil.example")


def test_login_saves_only_yahoo_cookies_after_a_google_sign_in(tmp_path, capsys):
    """12-07: the bot is a Gmail address, signed in through Google in an ordinary Chrome;
    the saved session (the secret) never carries the bot's Google session."""
    out = tmp_path / "home" / "yahoo_bot_session.json"
    b = FakeLoginBrowser(["https://www.yahoo.com/"], with_google(state(4)))
    rc = login.main(["--out", str(out)], launcher=lambda: b, ask=lambda p: "")
    printed = capsys.readouterr().out
    saved = out.read_text(encoding="ascii")
    assert rc == 0 and "4 Yahoo cookies" in printed
    assert GOOGLE_SENTINEL not in saved and "google" not in saved.lower()
    assert SENTINEL in saved and GOOGLE_SENTINEL not in printed


def test_chrome_is_ordinary_with_its_own_profile_at_the_sign_in(tmp_path):
    cmd = login.chrome_command(Path("C:/chrome.exe"), tmp_path / "prof", 9333)
    assert cmd[0].endswith("chrome.exe") and cmd[-1] == "https://login.yahoo.com/"
    assert f"--user-data-dir={tmp_path / 'prof'}" in cmd and "--remote-debugging-port=9333" in cmd
    assert not any("automation" in a or "headless" in a for a in cmd)


def test_find_chrome_explicit_and_missing(tmp_path, monkeypatch):
    exe = tmp_path / "chrome.exe"
    exe.write_bytes(b"")
    assert login.find_chrome(str(exe)) == exe
    with pytest.raises(FileNotFoundError):
        login.find_chrome(str(tmp_path / "nope.exe"))
    monkeypatch.setattr(login, "CHROME_CANDIDATES", ())
    monkeypatch.setattr(login.shutil, "which", lambda n: None)
    with pytest.raises(FileNotFoundError, match="--chrome"):
        login.find_chrome()


def test_the_chrome_launcher_never_drives_the_sign_in_and_cleans_up():
    """Source pins: the window is opened at the sign-in by Chrome itself (goto does
    nothing), the profile is a fresh temporary folder (outside the repo), and close()
    deletes it."""
    import inspect
    src = inspect.getsource(login._chrome_launcher)
    assert "tempfile.mkdtemp(" in src and "shutil.rmtree(profile" in src
    assert "def goto(self, url):\n            pass" in src
    assert "connect_over_cdp" in src and "127.0.0.1" in src


def test_login_warns_when_the_session_is_too_big_for_a_secret(tmp_path, capsys):
    login.report(tmp_path / "s.json", 3, 60 * 1024)
    printed = capsys.readouterr().out
    assert "48 KB" in printed and "New repository secret" not in printed


def test_login_without_playwright_prints_the_install_lines(tmp_path, capsys, monkeypatch):
    import builtins
    real = builtins.__import__

    def no_playwright(name, *a, **k):
        if name == "playwright" or name.startswith("playwright."):
            raise ImportError(name)
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_playwright)
    rc = login.main(["--out", str(tmp_path / "s.json")], ask=lambda p: "")
    out = capsys.readouterr().out
    assert rc == 1 and "python -m pip install playwright" in out
    assert "python -m playwright install chromium" in out


# =============================================================================
# bot_recon
# =============================================================================

PAGE = """<html><body><h1>Edit Rosters</h1>
<form action="/nba/16778/editroster" method="post" id="edit">
  <input type="hidden" name="crumb" value="%s">
  <select name="team"><option value="1" selected>Luka my Balls</option><option value="2">H</option></select>
  <select name="pos_123"><option value="BN">BN</option><option value="IL">IL</option></select>
  <button type="submit" name="save" value="go">Save Changes</button>
</form>
<a href="/nba/16778/addplayer?team=1">Add Player</a>
</body></html>""" % SENTINEL


class FakeReconPage:
    """Records everything: a recon that clicks, fills or submits fails the test."""

    def __init__(self, url, html=PAGE):
        self._url, self._html = url, html
        self.gotos, self.submits, self.clicks, self.fills, self.shots = [], [], [], [], []
        self.visited = [url]
        self.blocked = [("POST", "https://basketball.fantasysports.yahoo.com/beacon")]
        self.closed = False

    def goto(self, url):
        self.gotos.append(url)

    def url(self):
        return self._url

    def html(self):
        return self._html

    def screenshot(self, path):
        Path(path).write_bytes(b"PNG")
        self.shots.append(path)

    def submit(self, selector):
        self.submits.append(selector)

    def click(self, selector):
        self.clicks.append(selector)

    def fill(self, selector, value):
        self.fills.append(selector)

    def close(self):
        self.closed = True


EDIT = "https://basketball.fantasysports.yahoo.com/nba/16778/editroster?team=1"


def test_recon_submits_nothing_and_saves_the_page(tmp_path, capsys):
    page = FakeReconPage(EDIT)
    rc = recon.run_recon(page, tmp_path, "edit_rosters", ask=lambda p: "")
    assert rc == 0
    assert page.submits == [] and page.clicks == [] and page.fills == []
    assert page.gotos == [recon.START_URL]                     # one navigation: the start page
    for name in ("edit_rosters.html", "edit_rosters.png", "edit_rosters_summary.json",
                 "RECON_SUMMARY.md"):
        assert (tmp_path / name).is_file()
    s = json.loads((tmp_path / "edit_rosters_summary.json").read_text(encoding="utf-8"))
    form = s["forms"][0]
    assert form["method"] == "post" and form["action"] == "/nba/16778/editroster"
    assert [o["value"] for o in form["fields"][2]["options"]] == ["BN", "IL"]
    assert s["blocked_writes"] == [["POST", "https://basketball.fantasysports.yahoo.com/beacon"]]
    md = (tmp_path / "RECON_SUMMARY.md").read_text(encoding="utf-8")
    assert "edit_rosters_url" in md and "Save Changes" in md and "Add Player" in md
    assert 'Tell the reviewer "done"' in capsys.readouterr().out


def test_recon_never_records_a_hidden_inputs_value(tmp_path):
    recon.run_recon(FakeReconPage(EDIT), tmp_path, "edit_rosters", ask=lambda p: "")
    assert SENTINEL not in (tmp_path / "edit_rosters_summary.json").read_text(encoding="utf-8")
    assert SENTINEL not in (tmp_path / "RECON_SUMMARY.md").read_text(encoding="utf-8")
    assert "crumb" in (tmp_path / "RECON_SUMMARY.md").read_text(encoding="utf-8")


def test_recon_refuses_the_sign_in_page(tmp_path, capsys):
    page = FakeReconPage("https://login.yahoo.com/?done=x")
    rc = recon.run_recon(page, tmp_path, "edit_rosters", ask=lambda p: "")
    assert rc == 1 and page.shots == [] and list(tmp_path.iterdir()) == []
    assert "bot_login.py" in capsys.readouterr().out


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH"])
def test_recons_router_aborts_every_write(method):
    for url in (EDIT, "https://basketball.fantasysports.yahoo.com/nba/16778/editroster",
                "https://example.com/x"):
        for nav in (True, False):
            assert recon.recon_decision(method, url, nav) == "abort"


def test_recons_router_keeps_page_loads_on_yahoo():
    assert recon.recon_decision("GET", EDIT, True) == "continue"
    assert recon.recon_decision("GET", "https://evil.example/", True) == "abort"
    assert recon.recon_decision("GET", "http://basketball.fantasysports.yahoo.com/", True) == "abort"
    assert recon.recon_decision("GET", "https://yahoo.com.evil.example/", True) == "abort"
    assert recon.recon_decision("GET", "https://s.yimg.com/app.js", False) == "continue"


def test_recon_main_needs_a_session(tmp_path, capsys):
    rc = recon.main(["--session", str(tmp_path / "missing.json")], launcher=lambda s: None,
                    ask=lambda p: "", out_dir=tmp_path / "out")
    assert rc == 1 and "bot_login.py" in capsys.readouterr().out


def test_recon_main_runs_with_a_session_and_closes(tmp_path, capsys):
    sess = tmp_path / "s.json"
    sess.write_text(json.dumps(state(2)), encoding="utf-8")
    page = FakeReconPage(EDIT)
    rc = recon.main(["--session", str(sess)], launcher=lambda s: page, ask=lambda p: "",
                    out_dir=tmp_path / "out")
    assert rc == 0 and page.closed and page.submits == []
    out = capsys.readouterr().out
    assert SENTINEL not in out


def test_recon_checks_its_arguments(tmp_path):
    assert recon.main(["--label", "../x"], launcher=lambda s: None, ask=lambda p: "",
                      out_dir=tmp_path) == 2
    assert recon.main(["--start-url", "https://evil.example/"], launcher=lambda s: None,
                      ask=lambda p: "", out_dir=tmp_path) == 2


def test_recon_keeps_the_browser_running_while_it_waits_for_enter(tmp_path):
    """12-07: a plain input() froze the read-only router (Playwright's sync API answers it
    only inside a Playwright call), so no page loaded after the first. The wait now pumps
    the browser until Enter arrives."""
    import threading
    pumped = threading.Event()

    class Pumping(FakeReconPage):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.pumps = 0

        def pump(self, ms):
            self.pumps += 1
            pumped.set()

    page = Pumping(EDIT)

    def ask(prompt):
        assert pumped.wait(5), "the browser wasn't pumped while waiting for Enter"
        return ""
    assert recon.run_recon(page, tmp_path, "x", ask=ask) == 0
    assert page.pumps >= 1 and not page.submits and not page.clicks and not page.fills


def test_ask_while_pumping_passes_the_reply_and_errors():
    class P:
        def pump(self, ms):
            pass
    assert recon.ask_while_pumping(P(), lambda p: "q", "?") == "q"
    with pytest.raises(EOFError):
        recon.ask_while_pumping(P(), lambda p: (_ for _ in ()).throw(EOFError()), "?")


def test_recon_writes_only_to_its_scratch_folder():
    assert recon.RECON_DIR == ROOT / "_to_delete" / "g3" / "recon"


@pytest.mark.parametrize("mod", ["login", "recon"])
def test_the_help_text_formats(mod, capsys):
    """Python 3.14's argparse checks every help string's % at add_argument
    (a bare %USERPROFILE% raised there); --help formats them on every version."""
    m = {"login": login, "recon": recon}[mod]
    with pytest.raises(SystemExit) as e:
        m.main(["--help"], launcher=lambda *a: None, ask=lambda p: "")
    assert e.value.code == 0
    assert "%USERPROFILE%" in capsys.readouterr().out
