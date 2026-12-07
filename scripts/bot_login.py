#!/usr/bin/env python3
"""
bot_login.py -- sign the Yahoo bot account in once, and save its session (G3a, 2026-12-07;
claude/SELF_RUNNING_DESIGN.md s.6.5 "The session").

Run by Nick, on his machine, once (and again whenever a run says "Bot session needs a
fresh sign-in"):

    python -m pip install playwright
    python -m playwright install chromium
    python scripts\\bot_login.py

It opens a VISIBLE Chromium at Yahoo's sign-in. Nick signs in as the BOT account (never
his own), with Yahoo's 2-step check if it asks, then presses Enter here. The script
saves Playwright's storage_state (the session's cookies) to a file OUTSIDE the repo,
%USERPROFILE%\\yahoo_bot_session.json, and prints only the file's path, the cookie count
and its size, never its contents. Then it prints the steps to paste the file into the
private repo's secret YAHOO_BOT_SESSION.

It refuses to write inside the repo folder, or inside any git working tree: the session
is a password-equivalent, and the engine repo is public.

    --out PATH   save somewhere else (still never inside a repo)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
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


def yahoo_cookie_count(state: dict) -> int:
    return sum(1 for c in state.get("cookies", [])
               if str(c.get("domain", "")).lstrip(".").endswith("yahoo.com"))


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
        launcher = _playwright_launcher
    print("A browser window will open at Yahoo's sign-in.\n"
          "Sign in as the BOT account (not your own), with Yahoo's 2-step check if it asks.\n"
          "Leave the browser open, and come back to this window.")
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
            state = h.storage_state()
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
