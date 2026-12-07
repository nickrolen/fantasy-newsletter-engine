#!/usr/bin/env python3
"""
bot_login.py -- sign the Yahoo bot account in once, and save its session (G3a, 2026-12-07;
claude/SELF_RUNNING_DESIGN.md s.6.5 "The session").

Run by Nick, on his machine, once (and again whenever a run says "Bot session needs a
fresh sign-in"):

    python -m pip install playwright
    python -m playwright install chromium
    python scripts\\bot_login.py

It opens an ORDINARY Chrome window (Nick's installed Google Chrome, with an empty profile
of its own in a temporary folder) at Yahoo's sign-in. Nick signs in as the BOT account
(never his own), with Google or Yahoo's 2-step check if it asks, then presses Enter here.
Only then does the script attach to that window (Chrome's remote-debugging port, on this
machine only) and read the session.

  Why an ordinary Chrome (12-07): the bot account is a Gmail address, and Yahoo signs a
  Gmail address in through Google. Google refuses a browser a script is driving ("This
  browser or app may not be secure"), which is what Playwright's own Chromium is. Nothing
  drives this window while Nick signs in.

The script saves only the YAHOO cookies and Yahoo origins (yahoo_only: never a Google
cookie, so the secret can't reach the bot's Google account) to a file OUTSIDE the repo,
%USERPROFILE%\\yahoo_bot_session.json, and prints only the file's path, the cookie count
and its size, never its contents. Then it prints the steps to paste the file into the
private repo's secret YAHOO_BOT_SESSION. When it ends it closes the window and deletes
the temporary profile (it held the Google sign-in).

It refuses to write inside the repo folder, or inside any git working tree: the session
is a password-equivalent, and the engine repo is public.

    --out PATH          save somewhere else (still never inside a repo)
    --chrome PATH       Chrome's chrome.exe, if it isn't in the usual places
    --browser playwright   G3a's Playwright Chromium instead (a Yahoo-password account only)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modules.yahoo_bot import SECRET_NAME, SESSION_FILE_NAME, SIGNIN_HOST, SIGNIN_URL  # noqa: E402

INSTALL = ("python -m pip install playwright\n"
           "python -m playwright install chromium")
STATE_REPO = "nickrolen/newsletter-state"
SECRET_LIMIT_BYTES = 48 * 1024           # GitHub's limit for one Actions secret


class RefusedPath(SystemExit):
    pass


def default_out() -> Path:
    """%USERPROFILE%\\yahoo_bot_session.json on Windows; the home folder elsewhere."""
    home = os.environ.get("USERPROFILE") if os.name == "nt" else None
    return Path(home or Path.home()) / SESSION_FILE_NAME


def check_out_path(path, repo_root: Path = ROOT) -> Path:
    """The resolved path, or RefusedPath when it is inside the repo folder or any git
    working tree (a folder with .git above the file)."""
    p = Path(path).expanduser().resolve()
    repo = Path(repo_root).resolve()
    if p == repo or repo in p.parents:
        raise RefusedPath(f"REFUSED: {p} is inside the repo folder ({repo}). The session is a "
                          "password-equivalent and never goes in the repo. Use the default "
                          f"(%USERPROFILE%\\{SESSION_FILE_NAME}).")
    for d in p.parents:
        if (d / ".git").exists():
            raise RefusedPath(f"REFUSED: {p} is inside a git working tree ({d}). Save the "
                              "session outside every repo.")
    if p.suffix.lower() != ".json":
        raise RefusedPath(f"REFUSED: {p} must be a .json file")
    return p


def _is_yahoo(host) -> bool:
    h = str(host or "").lstrip(".").lower()
    return h == "yahoo.com" or h.endswith(".yahoo.com")


def yahoo_only(state: dict) -> dict:
    """The storage state with only Yahoo's cookies and origins: never a Google cookie
    (the sign-in through Google leaves the bot's Google session in the same browser)."""
    return {"cookies": [c for c in state.get("cookies", []) if _is_yahoo(c.get("domain"))],
            "origins": [o for o in state.get("origins", [])
                        if _is_yahoo(urlsplit(str(o.get("origin", ""))).hostname)]}


def yahoo_cookie_count(state: dict) -> int:
    return sum(1 for c in state.get("cookies", []) if _is_yahoo(c.get("domain")))


def save_state(state: dict, out: Path) -> int:
    """Write the storage state to `out` (owner-only where the OS allows), atomically.
    Returns the file's size in bytes."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    body = json.dumps(state, ensure_ascii=True, separators=(",", ":"))
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(body)
    os.replace(tmp, out)
    return out.stat().st_size


def paste_steps(out: Path) -> str:
    return f"""
Next: put the session into the private repo's secret {SECRET_NAME}.
  1. Copy the file to the clipboard. In this same window (PowerShell or Command Prompt) run:
         type "{out}" | clip
  2. Open https://github.com/{STATE_REPO}/settings/secrets/actions
     (GitHub -> newsletter-state -> Settings -> Secrets and variables -> Actions).
  3. Click "New repository secret".
     If {SECRET_NAME} is already in the list, click the pencil next to it instead.
  4. Name: {SECRET_NAME}
  5. Secret: click in the box and press Ctrl+V. Don't read or change what's pasted.
  6. Click "Add secret" (or "Update secret").
  7. Clear the clipboard:
         cmd /c "echo.|clip"
Keep the file where it is: scripts\\bot_recon.py reads it next. Never move it into a repo
folder, email it, or paste it anywhere but that secret box."""


def report(out: Path, count: int, size: int) -> None:
    """Prints the path, the cookie count and the size. Never the contents."""
    print(f"Saved the bot's session: {out}")
    print(f"  {count} Yahoo cookies, {size / 1024:.1f} KB")
    if size > SECRET_LIMIT_BYTES:
        print(f"  WARNING: that is over GitHub's 48 KB limit for a secret. Don't paste it; "
              "tell the reviewer.")
        return
    print(paste_steps(out))


CHROME_CANDIDATES = (r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                     r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
                     r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")


def find_chrome(explicit=None) -> Path:
    """Nick's installed Google Chrome; raises FileNotFoundError when there is none."""
    if explicit:
        p = Path(explicit).expanduser()
        if p.is_file():
            return p
        raise FileNotFoundError(f"--chrome {p}: no such file")
    for c in CHROME_CANDIDATES:
        p = Path(os.path.expandvars(c))
        if "%" not in str(p) and p.is_file():
            return p
    for name in ("chrome", "google-chrome", "google-chrome-stable"):
        w = shutil.which(name)
        if w:
            return Path(w)
    raise FileNotFoundError("Google Chrome wasn't found in the usual places. Pass its path: "
                            '--chrome "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"')


def chrome_command(chrome, profile, port: int) -> list:
    """An ordinary Chrome: its own empty profile, the debugging port on this machine only,
    opened at Yahoo's sign-in. No automation switch (nothing drives it while Nick signs in)."""
    return [str(chrome), f"--user-data-dir={profile}", f"--remote-debugging-port={int(port)}",
            "--no-first-run", "--no-default-browser-check", SIGNIN_URL]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _chrome_launcher(chrome_path=None):
    """Opens an ordinary Chrome at the sign-in; attaches only when asked for the page or
    the session (after Nick's Enter). close() closes it and deletes its temporary profile."""
    chrome = find_chrome(chrome_path)
    profile = Path(tempfile.mkdtemp(prefix="yahoo_bot_chrome_"))
    port = _free_port()
    proc = subprocess.Popen(chrome_command(chrome, profile, port),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    held = {"pw": None, "browser": None}

    def browser():
        if held["browser"] is None:
            from playwright.sync_api import sync_playwright
            held["pw"] = sync_playwright().start()
            last = None
            for _ in range(20):
                try:
                    held["browser"] = held["pw"].chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                    break
                except Exception as e:  # noqa: BLE001 -- Chrome still starting, or closed
                    last = e
                    time.sleep(0.5)
            else:
                raise RuntimeError(f"couldn't reach the Chrome window ({type(last).__name__}). "
                                   "Was it closed? Run the script again.")
        return held["browser"]

    class Handle:
        def goto(self, url):
            pass        # Chrome opened at the sign-in itself; nothing drives it before Enter

        def url(self):
            pages = [p for c in browser().contexts for p in c.pages
                     if urlsplit(p.url).scheme in ("http", "https")]
            return pages[-1].url if pages else ""

        def storage_state(self):
            return browser().contexts[0].storage_state()

        def close(self):
            try:
                if held["browser"] is not None:
                    held["browser"].close()
            except Exception:  # noqa: BLE001
                pass
            finally:
                if held["pw"] is not None:
                    held["pw"].stop()
                proc.terminate()
                try:
                    proc.wait(10)
                except Exception:  # noqa: BLE001
                    proc.kill()
                time.sleep(1)
                shutil.rmtree(profile, ignore_errors=True)
                if profile.exists():
                    print(f"Note: delete the temporary Chrome profile by hand: {profile}")

    return Handle()


def _playwright_launcher():
    """A visible Chromium; returns (browser handle, context, page, stop)."""
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    browser = pw.chromium.launch(headless=False)
    ctx = browser.new_context()
    page = ctx.new_page()

    class Handle:
        def goto(self, url):
            page.goto(url)

        def url(self):
            return page.url

        def storage_state(self):
            return ctx.storage_state()

        def close(self):
            try:
                browser.close()
            finally:
                pw.stop()

    return Handle()


def main(argv=None, *, launcher=None, ask=input) -> int:
    ap = argparse.ArgumentParser(description="Sign the Yahoo bot account in once and save its "
                                             "session outside the repo.")
    ap.add_argument("--out", help=f"where to save it (default %%USERPROFILE%%\\{SESSION_FILE_NAME})")
    ap.add_argument("--chrome", help="Chrome's chrome.exe, if it isn't in the usual places")
    ap.add_argument("--browser", choices=("chrome", "playwright"), default="chrome",
                    help="chrome (default): an ordinary Chrome window; playwright: G3a's "
                         "Playwright Chromium (Google refuses it)")
    args = ap.parse_args(argv)
    try:
        out = check_out_path(args.out or default_out())
    except RefusedPath as e:
        print(e.code)
        return 2
    if launcher is None:
        try:
            import playwright  # noqa: F401
        except ImportError:
            print("Playwright isn't installed. Run these two lines, then this script again:\n"
                  + INSTALL)
            return 1
        if args.browser == "playwright":
            launcher = _playwright_launcher
        else:
            try:
                find_chrome(args.chrome)
            except FileNotFoundError as e:
                print(e)
                return 1
            launcher = lambda: _chrome_launcher(args.chrome)  # noqa: E731
    print("A Chrome window will open at Yahoo's sign-in (an ordinary Chrome with an empty "
          "profile of its own).\n"
          "Sign in as the BOT account (not your own). Sign in with Google is fine; do the "
          "2-step check if it asks.\n"
          "Leave the window open, and come back to this one.")
    h = launcher()
    try:
        h.goto(SIGNIN_URL)
        while True:
            reply = ask("When you're signed in (Yahoo's home page shows the bot account), "
                        "press Enter here. Type q and Enter to quit without saving: ")
            if str(reply).strip().lower() == "q":
                print("Quit; nothing saved.")
                return 1
            if urlsplit(h.url()).hostname == SIGNIN_HOST:
                print("The browser is still on Yahoo's sign-in page. Finish signing in first.")
                continue
            state = yahoo_only(h.storage_state())
            count = yahoo_cookie_count(state)
            if count == 0:
                print("No Yahoo sign-in found in the browser yet. Finish signing in first.")
                continue
            size = save_state(state, out)
            report(out, count, size)
            return 0
    finally:
        h.close()


if __name__ == "__main__":
    sys.exit(main())
