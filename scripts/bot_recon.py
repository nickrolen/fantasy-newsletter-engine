#!/usr/bin/env python3
"""
bot_recon.py -- look at Yahoo's Commissioner -> Edit Rosters page once, read-only, as the
bot account, so G3b can fill modules/yahoo_bot.BOT_PAGES from what Yahoo really shows
(G3a, 2026-12-07; never guess Yahoo's markup).

Run by Nick, on his machine, after scripts\\bot_login.py:

    python scripts\\bot_recon.py

It opens a VISIBLE Chromium signed in with the bot's saved session
(%USERPROFILE%\\yahoo_bot_session.json), at Yahoo Fantasy Basketball. Nick clicks to his
league -> Commissioner -> Edit Rosters -> his own team, presses nothing that saves, and
presses Enter here. The script then saves, to _to_delete\\g3\\recon\\ in the repo folder
(scratch: gitignored, never committed, never off the machine):

    <label>.html            the page's HTML
    <label>.png             a screenshot (never of the sign-in page)
    <label>_summary.json    its forms, fields, selects, buttons and links, the addresses
                            visited, and every write the browser blocked
    RECON_SUMMARY.md        the same in words, and which BOT_PAGES key each part feeds

READ-ONLY, ENFORCED: the browser aborts every request that is not a read (every POST,
PUT, DELETE ...), whoever clicks, and every page outside yahoo.com. So nothing can be
saved in Yahoo while it runs; the blocked writes are listed for G3b. The script itself
only navigates once (to the start page) and reads.

    --label NAME       the capture's file name (default edit_rosters)
    --session PATH     the saved session (default %USERPROFILE%\\yahoo_bot_session.json)
    --start-url URL    where the browser opens (default Yahoo Fantasy Basketball)

Nick sends nothing from here: he says "done", and the reviewer reads the scratch files
on his machine.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modules.yahoo_bot import (SESSION_FILE_NAME, SIGNIN_HOST, BotSessionExpired,  # noqa: E402
                               storage_state_from_file)

RECON_DIR = ROOT / "_to_delete" / "g3" / "recon"
START_URL = "https://basketball.fantasysports.yahoo.com/"
# TR2 (12-21; BUG_HUNT item 7): where each capture is, in Yahoo's own menu words (Nick, 12-19:
# "Commissioner Tools > Manage Other Teams > Edit Rosters > Edit Roster"). Until TR2 every label
# was told "Commissioner -> Edit Rosters". A label not listed is told to open the page it names.
_MENU = "Commissioner Tools > Manage Other Teams > Edit Rosters"
RECON_PATHS = {
    "edit_rosters": f"{_MENU} (the list of teams)",
    "edit_roster": f"{_MENU} > Edit Roster for your own team (Luka my Balls)",
    "add_player": f"{_MENU} > Add Player for your own team (Luka my Balls)",
    "drop_player": f"{_MENU} > Drop Player for your own team (Luka my Balls)",
    "approve_trade": ("the pending trade's own View Trade page: "
                      "https://basketball.fantasysports.yahoo.com/nba/16778/1/viewtrade?trid=N "
                      "(python scripts\\bot_apply.py pending-ids --oauth oauth2.json lists N; or start there "
                      "with --start-url). Not through My Team: a weekly recap popup can cover its banner"),
}
RECON_PATHS["pending_trades"] = RECON_PATHS["approve_trade"]


def recon_path_text(label: str) -> str:
    """TR2: the prompt's words for where `label`'s page is."""
    return RECON_PATHS.get(label, f"the page this capture ({label}) is for")
INSTALL = ("python -m pip install playwright\n"
           "python -m playwright install chromium")
MAX_LINKS = 600


# =============================================================================
# the read-only guard
# =============================================================================

def _yahoo(url: str) -> bool:
    s = urlsplit(str(url))
    host = (s.hostname or "").lower()
    return s.scheme == "https" and (host == "yahoo.com" or host.endswith(".yahoo.com"))


def recon_decision(method: str, url: str, is_navigation: bool) -> str:
    """"continue" or "abort" for each request the page makes. Every write (anything
    but GET/HEAD) is aborted, to any address; a page navigation continues only to
    https yahoo.com pages. Other reads (images, scripts, styles) continue."""
    if str(method).upper() not in ("GET", "HEAD"):
        return "abort"
    if is_navigation:
        return "continue" if _yahoo(url) else "abort"
    return "continue"


# =============================================================================
# reading the page
# =============================================================================

class _Summary(HTMLParser):
    """Forms (action, method, fields), selects (options), buttons, links, headings.
    A hidden input's VALUE is never recorded (Yahoo's per-session tokens live there);
    its name is."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms, self.loose, self.links, self.headings = [], [], [], []
        self._form = None
        self._select = None
        self._option = None
        self._text_into = None     # (dict, key) collecting text
        self._heading = None

    def _target(self):
        return self._form["fields"] if self._form is not None else self.loose

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        keep = {k: a[k] for k in ("id", "name", "class", "type") if k in a}
        if tag == "form":
            self._form = {"action": a.get("action", ""), "method": a.get("method", "get").lower(),
                          **{k: a[k] for k in ("id", "name", "class") if k in a}, "fields": []}
            self.forms.append(self._form)
        elif tag == "input":
            f = {"tag": "input", **keep}
            if a.get("type", "text").lower() in ("submit", "button", "radio", "checkbox"):
                f["value"] = a.get("value", "")
            self._target().append(f)
        elif tag == "select":
            self._select = {"tag": "select", **keep, "options": []}
            self._target().append(self._select)
        elif tag == "option" and self._select is not None:
            self._option = {"value": a.get("value", ""), "text": ""}
            self._select["options"].append(self._option)
            self._text_into = (self._option, "text")
        elif tag == "button":
            b = {"tag": "button", **keep, "value": a.get("value", ""), "text": ""}
            self._target().append(b)
            self._text_into = (b, "text")
        elif tag == "textarea":
            self._target().append({"tag": "textarea", **keep})
        elif tag == "a" and len(self.links) < MAX_LINKS:
            link = {"href": a.get("href", ""), "text": "",
                    **{k: a[k] for k in ("id", "class") if k in a}}
            if self._form is not None:
                link["in_form"] = self._form.get("id") or self._form.get("action")
            self.links.append(link)
            self._text_into = (link, "text")
        elif tag in ("h1", "h2", "h3"):
            self._heading = {"tag": tag, "text": ""}
            self.headings.append(self._heading)

    def handle_endtag(self, tag):
        if tag == "form":
            self._form = None
        elif tag == "select":
            self._select = None
        elif tag in ("option", "button", "a"):
            self._text_into = None
        elif tag in ("h1", "h2", "h3"):
            self._heading = None

    def handle_data(self, data):
        if self._text_into is not None:
            d, k = self._text_into
            d[k] = (d[k] + " " + data.strip()).strip()[:200]
        if self._heading is not None:
            self._heading["text"] = (self._heading["text"] + " " + data.strip()).strip()[:200]


def summarize_html(html: str) -> dict:
    p = _Summary()
    p.feed(html)
    p.close()
    return {"forms": p.forms, "fields_outside_forms": p.loose, "links": p.links,
            "headings": p.headings}


GUIDE = """## What G3b fills in `BOT_PAGES` from this (modules/yahoo_bot.py)

Fill each key only from what is above; never guess Yahoo's markup.

- `edit_rosters_url`: the Edit Rosters address (the last address visited), as a template:
  the league's number as `{league_id}`, the team's as `{team_id}`.
- `allowed_url_patterns`: regular expressions for that page and every page the four
  actions pass through (one more recon per page, `--label`, if an action leaves the page).
- `write_url_patterns`: the four actions' form targets (the forms' `action` with method
  post, and the blocked writes below, where they belong to an action).
- `edit_rosters_marker` / `team_marker`: a selector only this page has, and one that
  proves which team it shows (a heading, a selected option in a team picker).
- `actions.il_place / drop / add / il_activate`: each one's steps (`click`, `fill`,
  `select`, `wait` with a selector; `{player}` for the player) and its `submit` selector.
- `session_expired_url_patterns` / `session_expired_text`: from a capture of the sign-in
  or verification page if one is ever seen (never screenshotted).
"""


def summary_markdown(label: str, url: str, visited: list, s: dict, blocked: list) -> str:
    out = [f"# Recon: {label}", "", f"- Page: `{url}`",
           f"- Addresses visited: {len(visited)}"]
    out += [f"  - `{u}`" for u in visited]
    out += [f"- Writes the browser blocked (nothing was saved in Yahoo): {len(blocked)}"]
    out += [f"  - {m} `{u}`" for m, u in blocked]
    out += ["", "## Headings"] + [f"- {h['tag']}: {h['text']}" for h in s["headings"]]
    out += ["", f"## Forms ({len(s['forms'])})"]
    for i, f in enumerate(s["forms"], 1):
        out.append(f"### Form {i}: {f['method'].upper()} `{f['action']}`"
                   + (f" id=`{f['id']}`" if f.get("id") else "")
                   + (f" name=`{f['name']}`" if f.get("name") else ""))
        for fld in f["fields"]:
            out.append("- " + _field(fld))
    if s["fields_outside_forms"]:
        out += ["", "## Fields outside any form"] + ["- " + _field(f) for f in s["fields_outside_forms"]]
    out += ["", f"## Links ({len(s['links'])})"]
    out += [f"- `{l['href']}` {l['text']}" + (f" (in form {l['in_form']})" if l.get("in_form") else "")
            for l in s["links"]]
    out += ["", GUIDE]
    return "\n".join(out) + "\n"


def _field(f: dict) -> str:
    bits = [f["tag"]] + [f"{k}=`{f[k]}`" for k in ("type", "name", "id", "class", "value") if f.get(k)]
    if f.get("text"):
        bits.append(f"text: {f['text']}")
    line = " ".join(bits)
    if f["tag"] == "select":
        line += "; options: " + ", ".join(f"`{o['value']}` {o['text']}" for o in f["options"][:60])
    return line


# =============================================================================
# the run
# =============================================================================

_LABEL_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def capture(page, out_dir: Path, label: str) -> dict:
    """Save one page: HTML, screenshot, summary. Refuses the sign-in page (no screenshot,
    nothing saved). Reads only: it never clicks, fills or submits."""
    if not _LABEL_RE.match(label):
        raise ValueError(f"label {label!r}: letters, digits, _ and - only")
    url = page.url()
    if urlsplit(url).hostname == SIGNIN_HOST:
        raise BotSessionExpired("the browser is on Yahoo's sign-in page")
    out_dir.mkdir(parents=True, exist_ok=True)
    html = page.html()
    (out_dir / f"{label}.html").write_text(html, encoding="utf-8")
    page.screenshot(out_dir / f"{label}.png")
    s = summarize_html(html)
    visited = list(getattr(page, "visited", []))
    blocked = list(getattr(page, "blocked", []))
    (out_dir / f"{label}_summary.json").write_text(
        json.dumps({"label": label, "url": url, "visited": visited, "blocked_writes": blocked,
                    **s}, indent=2), encoding="utf-8")
    md = out_dir / "RECON_SUMMARY.md"
    prior = md.read_text(encoding="utf-8") + "\n---\n\n" if md.exists() else ""
    md.write_text(prior + summary_markdown(label, url, visited, s, blocked), encoding="utf-8")
    return {"forms": len(s["forms"]), "links": len(s["links"]), "blocked": len(blocked)}


def ask_while_pumping(page, ask, prompt: str):
    """ask(prompt) on a helper thread while this one keeps the browser's event loop
    turning (page.pump). Playwright's sync API answers the read-only router only while a
    Playwright call is running; a plain input() froze every request the page made
    (12-07: Nick's clicks and pasted addresses never loaded)."""
    box = {}

    def run():
        try:
            box["reply"] = ask(prompt)
        except BaseException as e:  # noqa: BLE001 -- EOF, Ctrl+C: hand it to the caller
            box["error"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    pump = getattr(page, "pump", None)
    while t.is_alive():
        if pump is not None:
            pump(250)
        else:
            time.sleep(0.05)
    if "error" in box:
        raise box["error"]
    return box.get("reply", "")


def run_recon(page, out_dir: Path, label: str, *, start_url: str = START_URL, ask=input) -> int:
    page.goto(start_url)
    print(f"In the browser: open your league, then {recon_path_text(label)}.\n"
          "Only click links to get there. Don't press any Submit, Save, Allow, Disallow,\n"
          "Add or Drop button (the browser blocks every save anyway).")
    while True:
        reply = ask_while_pumping(page, ask, "When the browser shows the page to capture, press "
                                  "Enter here (q and Enter to quit): ")
        if str(reply).strip().lower() == "q":
            print("Quit; nothing saved.")
            return 1
        try:
            got = capture(page, out_dir, label)
        except BotSessionExpired:
            print("The browser is on Yahoo's sign-in page: the bot's session has run out.\n"
                  "Run python scripts\\bot_login.py again, then this script. Nothing saved.")
            return 1
        print(f"Saved to {out_dir}: {label}.html, {label}.png, {label}_summary.json, "
              "RECON_SUMMARY.md")
        print(f"  {got['forms']} forms, {got['links']} links, {got['blocked']} writes blocked "
              "(nothing was saved in Yahoo)")
        print('Done. Tell the reviewer "done". Don\'t send these files anywhere: the reviewer '
              "reads them on this machine.")
        return 0


class _ReconPage:
    """A visible Chromium with the bot's session, read-only (recon_decision on every
    request). goto, url, html, screenshot, close; visited and blocked recorded."""

    def __init__(self, storage):
        from playwright.sync_api import sync_playwright    # lazy
        self.visited, self.blocked = [], []
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(headless=False)
            self._ctx = self._browser.new_context(storage_state=storage.for_playwright(),
                                                  service_workers="block")
            self._ctx.route("**/*", self._route)
            self._page = self._ctx.new_page()
            self._page.on("framenavigated",
                          lambda fr: self.visited.append(fr.url) if fr == self._page.main_frame else None)
        except Exception:
            self._pw.stop()
            raise

    def _route(self, route, request):
        if recon_decision(request.method, request.url, request.is_navigation_request()) == "continue":
            route.continue_()
        else:
            self.blocked.append((request.method, request.url))
            route.abort()

    def goto(self, url):
        self._page.goto(url)

    def pump(self, ms: int):
        """Let the browser's events run (the router included) for ms milliseconds."""
        self._page.wait_for_timeout(ms)

    def url(self):
        return self._page.url

    def html(self):
        return self._page.content()

    def screenshot(self, path):
        self._page.screenshot(path=str(path), full_page=True)

    def close(self):
        try:
            self._browser.close()
        finally:
            self._pw.stop()


def main(argv=None, *, launcher=None, ask=input, out_dir: Path = None) -> int:
    ap = argparse.ArgumentParser(description="Read-only look at Yahoo's Edit Rosters page, "
                                             "as the bot account, for G3b.")
    ap.add_argument("--label", default="edit_rosters")
    ap.add_argument("--session", help=f"the saved session (default %%USERPROFILE%%\\{SESSION_FILE_NAME})")
    ap.add_argument("--start-url", default=START_URL)
    args = ap.parse_args(argv)
    if not _LABEL_RE.match(args.label):
        print(f"--label {args.label!r}: letters, digits, _ and - only")
        return 2
    if not args.start_url.startswith("https://") or not _yahoo(args.start_url):
        print("--start-url must be an https yahoo.com address")
        return 2
    home = os.environ.get("USERPROFILE") if os.name == "nt" else None
    path = Path(args.session) if args.session else Path(home or Path.home()) / SESSION_FILE_NAME
    try:
        storage = storage_state_from_file(path)
    except BotSessionExpired:
        print(f"No usable session at {path}. Run python scripts\\bot_login.py first.")
        return 1
    if launcher is None:
        try:
            import playwright  # noqa: F401
        except ImportError:
            print("Playwright isn't installed. Run these two lines, then this script again:\n"
                  + INSTALL)
            return 1
        launcher = _ReconPage
    page = launcher(storage)
    try:
        return run_recon(page, out_dir or RECON_DIR, args.label, start_url=args.start_url, ask=ask)
    finally:
        page.close()


if __name__ == "__main__":
    sys.exit(main())
