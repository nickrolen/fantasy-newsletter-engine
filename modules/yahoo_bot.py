"""
yahoo_bot.py -- the Yahoo bot's framework (G3a, 2026-12-07; claude/SELF_RUNNING_DESIGN.md
s.6.4-6.5 and s.10 invariant 15; claude/GM_AGENT_BRAINSTORM_2026-11-29.md s.5-6).

WHY A BROWSER. Yahoo's Fantasy API is read-only (claude/YAHOO_MOVE_TEST_RESULT_2026-10-30.md:
every write got 401), so the Monday window's moves are applied through the website, as a
dedicated bot account (a co-manager of Nick's team, made co-commissioner), on one page:
Commissioner -> Edit Rosters. Nick accepted, knowingly, that this breaches Yahoo's terms
and that any consequence lands on the bot account, which holds nothing else (decision 5,
10-30). Every move is CONFIRMED through the read-only API; the website's own success
message is never trusted.

THE PIECES
    YahooBot        the driver: open_session, edit_rosters, il_place, drop, add,
                    il_activate, screenshot, close. Nothing outside this module knows
                    Playwright exists; Playwright is imported lazily, inside the launcher,
                    so this module and its tests import without it.
    BOT_PAGES       the ONE table of Yahoo's page details (URLs, selectors, the steps of
                    each action). Every value is a named placeholder until Nick's recon
                    (scripts/bot_recon.py) and G3b fill it in; reading a placeholder
                    raises BotNotConfigured. Yahoo's markup is never guessed here.
    Allowlist       invariant 15: every navigation and every submit goes through it.
                    Only the Edit Rosters addresses and its four actions (IL placement,
                    drop, add, IL activation) pass; anything else raises BEFORE it
                    happens. A second line of defence sits under it in the browser: a
                    request router (route_decision) aborts every write request that is
                    not an allowlisted action's, and, in dry_run, every write at all.
    apply_lines     the apply loop: the checklist's lines in its order; before each line
                    the team's roster re-read through the API (a line already applied is
                    skipped); after each submit the move confirmed through the API; at the
                    first surprise that team stops and its remaining lines go back with
                    the reason; a line that may have gone through is never submitted again.
    StorageState    the saved sign-in (Playwright's storage_state), read from the
                    YAHOO_BOT_SESSION secret or a file. It is never printed, logged,
                    screenshotted or written into a run's outputs (its repr shows only
                    the cookie count; tests/test_yahoo_bot.py greps every log call).

MODES (config roster_moves.auto_apply, required; G3b adds the key)
    "off"      nothing happens; every line goes to the checklist for a person.
    "dry_run"  walks to each submit, screenshots it, submits nothing.
    "on"       submits, then confirms through the API.

WHAT G3a DOES NOT DO (G3b): fill BOT_PAGES from the recon, the workflow and the 12:01
firing, the ledger's queued-move kind, the checklist hookup, the config key, the issue
on a stopped line, the rollout (dry_run, the Benton test move, on).
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

# =============================================================================
# constants
# =============================================================================

MODES = ("on", "off", "dry_run")
ACTIONS = ("il_place", "drop", "add", "il_activate")          # the four, and only these
SECRET_NAME = "YAHOO_BOT_SESSION"                             # the private repo's secret
SESSION_FILE_NAME = "yahoo_bot_session.json"                  # bot_login.py's file, in the user's home

# Where scripts/bot_login.py sends Nick to sign in. A page on this host is never an
# Edit Rosters page: landing on it means the saved session has expired.
SIGNIN_URL = "https://login.yahoo.com/"
SIGNIN_HOST = "login.yahoo.com"

FRESH_SIGNIN_TEXT = "Bot session needs a fresh sign-in: run `python scripts\\bot_login.py`"

# The checklist's phase order (modules/move_ledger.checklist; il_swap is the checklist's
# own name for a swap). tests/test_yahoo_bot.py pins it against move_ledger.PHASES.
CHECKLIST_PHASE_ORDER = ("il_place", "il_swap", "drop", "trade", "add", "drop_after_join",
                         "il_activate", "add_il")
# The checklist phases the bot applies, and with which of its four actions.
BOT_ACTION_FOR_PHASE = {"il_place": "il_place", "drop": "drop", "drop_after_join": "drop",
                        "add": "add", "il_activate": "il_activate"}
# Phases a person applies: a swap (two slots in one edit), a trade (two teams), and an
# add straight into an IL slot (two Yahoo actions). G3b decides after the recon.
PERSON_PHASES = {"il_swap": "an IL swap is one lineup edit of two players",
                 "trade": "trades are not one of the bot's four actions",
                 "add_il": "an add straight into an IL slot is two Yahoo actions"}

# Line results.
APPLIED = "applied"                  # submitted, and the API shows the move
SKIPPED = "skipped_already"          # the API already showed the move before the line
STOPPED = "stopped"                  # this line hit the surprise; reason says what
NOT_REACHED = "not_reached"          # an earlier stop (team or run) kept it from running
DRY_RUN = "dry_run"                  # dry_run only: walked to the submit, submitted nothing
STATUSES = (APPLIED, SKIPPED, STOPPED, NOT_REACHED, DRY_RUN)

# Confirming a submit through the read-only API: Yahoo's API can lag the website by a
# few seconds, so the roster is re-read (reads only; never a second submit).
CONFIRM_READS = 4
CONFIRM_WAIT_S = 5.0

STEP_KINDS = ("click", "fill", "select", "wait")              # the steps an action may take

# =============================================================================
# errors
# =============================================================================


class BotError(RuntimeError):
    """Anything the bot refuses or meets."""


class BotNotConfigured(BotError):
    """A BOT_PAGES value is still a placeholder (before the recon and G3b)."""


class BotSessionExpired(BotError):
    """The saved sign-in is gone: a sign-in, captcha or verification page, or no
    session at all. The run's text is FRESH_SIGNIN_TEXT (G3b opens the issue)."""

    def __init__(self, detail: str = ""):
        super().__init__(FRESH_SIGNIN_TEXT + (f" ({detail})" if detail else ""))
        self.detail = detail


class NotAllowed(BotError):
    """Invariant 15: a navigation or submit outside the allowlist. Raised before it happens."""


class PageMismatch(BotError):
    """A page that isn't what the table says it should be."""


class SubmitRefused(BotError):
    """A submit the driver may not make (dry_run, or a write outside the allowlist)."""


# =============================================================================
# the mode (config roster_moves.auto_apply; G3b adds the key)
# =============================================================================

def check_mode(mode) -> str:
    if mode not in MODES:
        raise ValueError(f"auto_apply mode {mode!r} is not one of {MODES}")
    return mode


def auto_apply_mode(cfg: dict) -> str:
    """config roster_moves.auto_apply: "on", "off" or "dry_run". Required: missing or
    unrecognised RAISES (design s.6.5's kill switch is never defaulted)."""
    rm = cfg.get("roster_moves")
    if not isinstance(rm, dict) or "auto_apply" not in rm:
        raise KeyError("config roster_moves.auto_apply is required (\"on\", \"off\" or "
                       "\"dry_run\"; design s.6.5)")
    return check_mode(rm["auto_apply"])


# =============================================================================
# the saved sign-in
# =============================================================================

class StorageState:
    """Playwright's storage_state for the bot account. Its contents never leave this
    object except into the browser (for_playwright). repr/str show only the count."""

    __slots__ = ("_state",)

    def __init__(self, state: dict):
        if not isinstance(state, dict) or not isinstance(state.get("cookies"), list):
            raise BotSessionExpired("the saved session is not a Playwright storage state")
        if not state["cookies"]:
            raise BotSessionExpired("the saved session holds no cookies")
        if "origins" in state and not isinstance(state["origins"], list):
            raise BotSessionExpired("the saved session is not a Playwright storage state")
        self._state = state

    @property
    def cookie_count(self) -> int:
        return len(self._state["cookies"])

    def for_playwright(self) -> dict:
        """The state itself: only the launcher calls this, to hand it to the browser."""
        return self._state

    def __repr__(self) -> str:
        return f"<Yahoo bot session: {self.cookie_count} cookies>"

    __str__ = __repr__

    def __reduce__(self):
        raise TypeError("a Yahoo bot session is never pickled")


def _parse_state(text: str, where: str) -> StorageState:
    try:
        state = json.loads(text)
    except ValueError:
        raise BotSessionExpired(f"{where} is not valid JSON") from None
    return StorageState(state)


def storage_state_from_env(name: str = SECRET_NAME) -> StorageState:
    """The session from an environment variable (the runner's secret)."""
    text = os.environ.get(name)
    if not text:
        raise BotSessionExpired(f"the environment variable {name} is empty or missing")
    return _parse_state(text, f"the environment variable {name}")


def storage_state_from_file(path) -> StorageState:
    """The session from a file (bot_login.py's, on Nick's machine)."""
    p = Path(path).expanduser()
    if not p.is_file():
        raise BotSessionExpired(f"no session file at {p}")
    return _parse_state(p.read_text(encoding="utf-8"), f"the session file {p}")


# =============================================================================
# BOT_PAGES: the one table of Yahoo's page details
# =============================================================================

class Placeholder:
    """A BOT_PAGES value nobody has filled in yet. Reading it raises."""

    def __init__(self, key: str, what: str):
        self.key, self.what = key, what

    def __repr__(self) -> str:
        return f"<placeholder BOT_PAGES[{self.key!r}]: {self.what}>"


def _ph(key: str, what: str) -> Placeholder:
    return Placeholder(key, what)


# Template fields a URL, pattern or selector may use (from the team's Yahoo key, e.g.
# 478.l.16778.t.1): {game_id} 478, {league_id} 16778, {league_key} 478.l.16778,
# {team_id} 1, {team_key} 478.l.16778.t.1; and in an action's selectors {player}.
#
# Filled by G3b from Nick's recon (scripts/bot_recon.py's RECON_SUMMARY.md). NOTHING
# here may be a guess at Yahoo's markup: a value goes in only from what the recon saw.
BOT_PAGES = {
    "edit_rosters_url": _ph(
        "edit_rosters_url",
        "the Commissioner -> Edit Rosters address for one team (a template: {league_id}, "
        "{team_id} ...)"),
    "allowed_url_patterns": _ph(
        "allowed_url_patterns",
        "regular expressions, every page the bot may be on: the Edit Rosters page and any "
        "page its four actions pass through ({league_id}; {team_id} matches any of the "
        "league's teams); https only"),
    "write_url_patterns": _ph(
        "write_url_patterns",
        "regular expressions, the only addresses a write request (POST and the like) may "
        "go to: the four actions' form targets"),
    "session_expired_url_patterns": _ph(
        "session_expired_url_patterns",
        "regular expressions for the sign-in, captcha and verification pages, beyond "
        f"{SIGNIN_HOST} (always one)"),
    "session_expired_text": _ph(
        "session_expired_text",
        "text that only a sign-in, captcha or verification page shows"),
    "edit_rosters_marker": _ph(
        "edit_rosters_marker",
        "a selector present only on the Edit Rosters page"),
    "team_marker": _ph(
        "team_marker",
        "a selector (template, {team_id}/{team_key}) proving the page shows that team"),
    "actions": {
        a: _ph(f"actions.{a}",
               "{'steps': [{'do': 'click'|'fill'|'select'|'wait', 'selector': ..., "
               "'value': ...}], 'submit': <the selector that saves>} -- selectors may use "
               "{player}")
        for a in ACTIONS},
}


def _need(value, key: str):
    if isinstance(value, Placeholder):
        raise BotNotConfigured(
            f"BOT_PAGES[{value.key!r}] is not filled in yet ({value.what}). It comes from "
            "Nick's recon: he runs `python scripts\\bot_recon.py`, and G3b fills BOT_PAGES "
            "from its RECON_SUMMARY.md. Yahoo's markup is never guessed.")
    if value is None:
        raise BotNotConfigured(f"BOT_PAGES[{key!r}] is missing; run scripts\\bot_recon.py")
    return value


TEAM_KEY_RE = re.compile(r"^(?P<game_id>\d+)\.l\.(?P<league_id>\d+)\.t\.(?P<team_id>\d+)$")


def team_fields(team_key: str) -> dict:
    """Template fields from a Yahoo team key (478.l.16778.t.1). Anything else raises."""
    m = TEAM_KEY_RE.match(str(team_key))
    if not m:
        raise ValueError(f"{team_key!r} is not a Yahoo team key like 478.l.16778.t.1")
    g, lg, t = m.group("game_id"), m.group("league_id"), m.group("team_id")
    return {"game_id": g, "league_id": lg, "league_key": f"{g}.l.{lg}", "team_id": t,
            "team_key": str(team_key)}


def _fill(template: str, fields: dict) -> str:
    """{name} replaced for the known fields only; braces in CSS stay as they are."""
    out = str(template)
    for k, v in fields.items():
        out = out.replace("{" + k + "}", str(v))
    if re.search(r"\{(game_id|league_id|league_key|team_id|team_key|player)\}", out):
        raise BotNotConfigured(f"template {template!r} has a field this call cannot fill")
    return out


class BotPages:
    """BOT_PAGES, read through _need: a placeholder raises BotNotConfigured on use."""

    def __init__(self, table: dict = None):
        self.table = BOT_PAGES if table is None else table

    def get(self, key: str):
        return _need(self.table.get(key), key)

    def edit_rosters_url(self, fields: dict) -> str:
        return _fill(self.get("edit_rosters_url"), fields)

    def action(self, action: str) -> dict:
        if action not in ACTIONS:
            raise NotAllowed(f"{action!r} is not one of the bot's four actions {ACTIONS}")
        acts = _need(self.table.get("actions"), "actions")
        spec = _need(acts.get(action), f"actions.{action}")
        if not isinstance(spec, dict) or not isinstance(spec.get("steps"), list) \
                or not isinstance(spec.get("submit"), str) or not spec["submit"]:
            raise BotNotConfigured(f"BOT_PAGES['actions'][{action!r}] needs 'steps' (a list) "
                                   "and 'submit' (a selector)")
        for st in spec["steps"]:
            if not isinstance(st, dict) or st.get("do") not in STEP_KINDS or not st.get("selector"):
                raise BotNotConfigured(f"BOT_PAGES['actions'][{action!r}] has a step that is not "
                                       f"one of {STEP_KINDS} with a selector: {st!r}")
        return spec


# =============================================================================
# the allowlist (invariant 15)
# =============================================================================

def _compile(patterns, fields_any: dict, key: str, *, may_be_empty: bool = False) -> list:
    if not isinstance(patterns, (list, tuple)) or (not patterns and not may_be_empty):
        raise BotNotConfigured(f"BOT_PAGES[{key!r}] must be a non-empty list of patterns")
    out = []
    for p in patterns:
        s = str(p)
        for k, alts in fields_any.items():
            s = s.replace("{" + k + "}", "(?:" + "|".join(re.escape(a) for a in alts) + ")")
        if "{" in s and re.search(r"\{(game_id|league_id|league_key|team_id|team_key|player)\}", s):
            raise BotNotConfigured(f"BOT_PAGES[{key!r}] pattern {p!r} has an unknown field")
        out.append(re.compile(s))
    return out


class Allowlist:
    """Every navigation and every submit the bot makes passes through here first.
    Allowed: https pages matching BOT_PAGES' allowed_url_patterns (the Edit Rosters
    page and its four actions' pages), for the league's teams only; submits only of
    the four actions, each only through its own table selector."""

    def __init__(self, pages: BotPages, team_keys: dict):
        if not team_keys:
            raise ValueError("the allowlist needs the league's team keys")
        self.pages = pages
        self.fields = {m: team_fields(k) for m, k in team_keys.items()}
        anyf = {}
        for f in self.fields.values():
            for k, v in f.items():
                anyf.setdefault(k, [])
                if v not in anyf[k]:
                    anyf[k].append(v)
        self._any = anyf
        self._allowed = None
        self._writes = None
        self._expired = None

    # the compiled patterns, read lazily so a placeholder raises at first use
    def _allowed_res(self):
        if self._allowed is None:
            self._allowed = _compile(self.pages.get("allowed_url_patterns"), self._any,
                                     "allowed_url_patterns")
        return self._allowed

    def _write_res(self):
        if self._writes is None:
            self._writes = _compile(self.pages.get("write_url_patterns"), self._any,
                                    "write_url_patterns")
        return self._writes

    def _expired_res(self):
        if self._expired is None:
            # may be [] (the recon may never meet a captcha): the sign-in host always counts
            self._expired = _compile(self.pages.get("session_expired_url_patterns"), self._any,
                                     "session_expired_url_patterns", may_be_empty=True)
        return self._expired

    def allows(self, url: str) -> bool:
        if urlsplit(str(url)).scheme != "https":
            return False
        return any(r.fullmatch(str(url)) for r in self._allowed_res())

    def allows_write(self, url: str) -> bool:
        if urlsplit(str(url)).scheme != "https":
            return False
        return any(r.fullmatch(str(url)) for r in self._write_res())

    def is_session_expired_url(self, url: str) -> bool:
        if urlsplit(str(url)).hostname == SIGNIN_HOST:
            return True
        return any(r.search(str(url)) for r in self._expired_res())

    def check_navigation(self, url: str) -> None:
        if not self.allows(url):
            raise NotAllowed(f"navigation to {url} refused: not an allowlisted Edit Rosters "
                             "address (invariant 15)")

    def check_submit(self, action: str, selector: str, fields: dict) -> None:
        """A submit is allowed only for one of the four actions, only through that
        action's own table selector, filled for the line's team and player."""
        if action not in ACTIONS:
            raise NotAllowed(f"submit refused: {action!r} is not one of the bot's four actions "
                             f"{ACTIONS} (invariant 15)")
        want = _fill(self.pages.action(action)["submit"], fields)
        if selector != want:
            raise NotAllowed(f"submit refused: {selector!r} is not the {action} form's submit "
                             "in BOT_PAGES (invariant 15)")


def route_decision(method: str, url: str, is_navigation: bool, *, allows: Callable,
                   allows_write: Callable, writes_allowed: bool) -> str:
    """The browser's second line ("continue" or "abort"), for every request the page
    makes. A write request (anything but GET/HEAD) continues only when writes are
    allowed (mode "on") AND its address is an allowlisted action's; in dry_run every
    write is aborted. A page navigation continues only to an allowlisted address.
    Other reads (images, scripts, styles) continue."""
    m = str(method).upper()
    if m not in ("GET", "HEAD"):
        return "continue" if (writes_allowed and allows_write(url)) else "abort"
    if is_navigation:
        return "continue" if allows(url) else "abort"
    return "continue"


# =============================================================================
# the guarded page: the only way the driver touches the browser
# =============================================================================

class GuardedPage:
    """Wraps a page (Playwright's, through _PlaywrightPage, or a test's fake) so that
    every navigation and every submit passes the allowlist first, and every page the
    bot lands on is checked: a sign-in/captcha page raises BotSessionExpired; any other
    page outside the allowlist raises PageMismatch."""

    def __init__(self, page, allowlist: Allowlist, *, writes_allowed: bool):
        self.page = page
        self.allow = allowlist
        self.writes_allowed = bool(writes_allowed)
        self.submits = 0               # submits attempted (before the click: it may have gone)

    def landed(self) -> str:
        url = self.page.url()
        if self.allow.is_session_expired_url(url):
            raise BotSessionExpired("Yahoo showed a sign-in or verification page")
        texts = self.allow.pages.get("session_expired_text")      # may be [] (as above)
        if not isinstance(texts, (list, tuple)):
            raise BotNotConfigured("BOT_PAGES['session_expired_text'] must be a list")
        for t in texts:
            if self.page.has_text(t):
                raise BotSessionExpired("Yahoo showed a sign-in, captcha or verification page")
        if not self.allow.allows(url):
            raise PageMismatch(f"the browser is on {url}, which is not an allowlisted Edit "
                               "Rosters page")
        return url

    def goto(self, url: str) -> None:
        self.allow.check_navigation(url)
        try:
            self.page.goto(url)
        except BotError:
            raise
        except Exception as e:                         # the router aborted it, or a timeout
            self._after_failure(e)
        self.landed()

    def step(self, kind: str, selector: str, value: str = None) -> None:
        if kind not in STEP_KINDS:
            raise NotAllowed(f"step {kind!r} is not one of {STEP_KINDS}")
        self.landed()
        try:
            if kind == "click":
                self.page.click(selector)
            elif kind == "fill":
                self.page.fill(selector, value)
            elif kind == "select":
                self.page.select(selector, value)
            else:
                self.page.wait_for(selector)
        except BotError:
            raise
        except Exception as e:
            self._after_failure(e)
        self.landed()

    def submit(self, action: str, selector: str, fields: dict) -> None:
        self.landed()
        self.allow.check_submit(action, selector, fields)
        if not self.writes_allowed:
            raise SubmitRefused("dry_run: the bot submits nothing")
        self.submits += 1
        try:
            self.page.submit(selector)
        except BotError:
            raise
        except Exception as e:
            self._after_failure(e)
        self.landed()

    def _after_failure(self, e: Exception) -> None:
        # a sign-in page behind the failure is the session, not the page
        try:
            url = self.page.url()
        except Exception:
            url = ""
        if url and self.allow.is_session_expired_url(url):
            raise BotSessionExpired("Yahoo showed a sign-in or verification page")
        for (_m, u) in getattr(self.page, "blocked", []):
            if self.allow.is_session_expired_url(u):
                raise BotSessionExpired("Yahoo sent the bot to a sign-in page")
        raise PageMismatch(f"the page did not do what the table says ({type(e).__name__})")


# =============================================================================
# the Playwright page (lazy import; never used by the tests)
# =============================================================================

class _PlaywrightPage:
    """The real browser, behind the small page interface GuardedPage uses: goto, url,
    has, has_text, click, fill, select, wait_for, submit, screenshot, close; plus
    `blocked`, every request the router aborted (method, address)."""

    TIMEOUT_MS = 30_000

    def __init__(self, storage: StorageState, decide: Callable, *, headless: bool = True):
        from playwright.sync_api import sync_playwright    # lazy: not in the VM, not in the tests
        self.blocked = []
        self._decide = decide
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(headless=headless)
            self._ctx = self._browser.new_context(storage_state=storage.for_playwright(),
                                                  service_workers="block")
            self._ctx.route("**/*", self._route)
            self._page = self._ctx.new_page()
            self._page.set_default_timeout(self.TIMEOUT_MS)
        except Exception:
            self._pw.stop()
            raise

    def _route(self, route, request):
        if self._decide(request.method, request.url, request.is_navigation_request()) == "continue":
            route.continue_()
        else:
            self.blocked.append((request.method, request.url))
            route.abort()

    def goto(self, url):
        self._page.goto(url, wait_until="load")

    def url(self):
        return self._page.url

    def has(self, selector):
        return self._page.locator(selector).count() > 0

    def has_text(self, text):
        return self._page.get_by_text(text).count() > 0

    def click(self, selector):
        self._page.locator(selector).first.click()
        self._page.wait_for_load_state("load")

    def fill(self, selector, value):
        self._page.locator(selector).first.fill(value)

    def select(self, selector, value):
        self._page.locator(selector).first.select_option(value)

    def wait_for(self, selector):
        self._page.locator(selector).first.wait_for()

    def submit(self, selector):
        self._page.locator(selector).first.click()
        self._page.wait_for_load_state("load")

    def screenshot(self, path):
        self._page.screenshot(path=str(path), full_page=True)

    def close(self):
        try:
            self._ctx.close()
            self._browser.close()
        finally:
            self._pw.stop()


def playwright_launcher(storage: StorageState, decide: Callable) -> _PlaywrightPage:
    return _PlaywrightPage(storage, decide, headless=True)


# =============================================================================
# the driver
# =============================================================================

@dataclass
class ActionOutcome:
    action: str
    player: str
    submitted: bool
    screenshots: list = field(default_factory=list)


_LABEL_RE = re.compile(r"[^A-Za-z0-9_-]+")


class YahooBot:
    """The driver. mode "on" or "dry_run" (an "off" run never makes one). team_keys:
    {manager: Yahoo team key}; out_dir: where this run's screenshots go (the run's own
    output folder in the private repo; never the sign-in page, never the session).

        bot = YahooBot(mode="dry_run", team_keys=..., out_dir=...)
        bot.open_session(storage_state_from_env())
        bot.edit_rosters("Nick"); bot.drop("Some Player")
        bot.close()
    """

    def __init__(self, *, mode: str, team_keys: dict, out_dir, pages: dict = None,
                 launcher: Callable = None):
        if check_mode(mode) == "off":
            raise ValueError("auto_apply is off: no bot is made (every line goes to the checklist)")
        self.mode = mode
        self.pages = BotPages(pages)
        self.allow = Allowlist(self.pages, team_keys)
        self.out_dir = Path(out_dir)
        self._launcher = launcher or playwright_launcher
        self._raw = None
        self.page: Optional[GuardedPage] = None
        self.team: Optional[str] = None
        self._shots = 0

    # --- session --------------------------------------------------------------
    @property
    def is_open(self) -> bool:
        return self.page is not None

    @property
    def submits(self) -> int:
        return self.page.submits if self.page else 0

    def open_session(self, storage_state: StorageState) -> None:
        if not isinstance(storage_state, StorageState):
            raise TypeError("open_session takes a StorageState (storage_state_from_env or "
                            "storage_state_from_file), never the raw session")
        if self.page is not None:
            raise BotError("the bot's session is already open")
        allow, writes = self.allow, (self.mode == "on")

        def decide(method, url, is_nav):
            return route_decision(method, url, is_nav, allows=allow.allows,
                                  allows_write=allow.allows_write, writes_allowed=writes)

        self._raw = self._launcher(storage_state, decide)
        self.page = GuardedPage(self._raw, self.allow, writes_allowed=writes)
        log.info("bot session open (%s mode)", self.mode)

    def close(self) -> None:
        raw, self._raw, self.page, self.team = self._raw, None, None, None
        if raw is not None:
            raw.close()
            log.info("bot session closed")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def _need_open(self) -> GuardedPage:
        if self.page is None:
            raise BotError("the bot's session is not open (open_session first)")
        return self.page

    # --- pages ----------------------------------------------------------------
    def edit_rosters(self, team: str) -> None:
        """Commissioner -> Edit Rosters for `team` (a manager), checked: the page's
        marker, and the team's."""
        gp = self._need_open()
        if team not in self.allow.fields:
            raise NotAllowed(f"{team!r} is not one of the league's teams {sorted(self.allow.fields)}")
        f = self.allow.fields[team]
        self.team = None
        gp.goto(self.pages.edit_rosters_url(f))
        if not self._raw.has(self.pages.get("edit_rosters_marker")):
            raise PageMismatch("the page is not Edit Rosters (its marker is missing)")
        if not self._raw.has(_fill(self.pages.get("team_marker"), f)):
            raise PageMismatch(f"Edit Rosters is not showing {team}'s team")
        self.team = team
        log.info("edit rosters: %s", team)

    def screenshot(self, label: str) -> Path:
        """A screenshot of the current page, only if it is an allowlisted Edit Rosters
        page (never the sign-in page). Returns its path."""
        gp = self._need_open()
        gp.landed()                                  # raises on a sign-in or stray page
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._shots += 1
        name = _LABEL_RE.sub("_", str(label)).strip("_")[:80] or "shot"
        path = self.out_dir / f"{self._shots:03d}_{name}.png"
        self._raw.screenshot(path)
        return path

    # --- the four actions -------------------------------------------------------
    def il_place(self, player: str) -> ActionOutcome:
        return self._act("il_place", player)

    def drop(self, player: str) -> ActionOutcome:
        return self._act("drop", player)

    def add(self, player: str) -> ActionOutcome:
        return self._act("add", player)

    def il_activate(self, player: str) -> ActionOutcome:
        return self._act("il_activate", player)

    def _act(self, action: str, player: str) -> ActionOutcome:
        gp = self._need_open()
        if self.team is None:
            raise BotError("no team's Edit Rosters page is open (edit_rosters first)")
        team = self.team
        spec = self.pages.action(action)
        f = {**self.allow.fields[team], "player": player}
        for st in spec["steps"]:
            gp.step(st["do"], _fill(st["selector"], f),
                    _fill(st["value"], f) if st.get("value") is not None else None)
        out = ActionOutcome(action, player, submitted=False)
        out.screenshots.append(self.screenshot(f"{team}_{action}_{player}_at_submit"))
        if self.mode == "dry_run":
            log.info("dry_run: %s %s for %s walked to the submit; nothing submitted",
                     action, player, team)
            return out
        self.team = None                             # the page has changed: re-open before the next line
        gp.submit(action, _fill(spec["submit"], f), f)
        out.submitted = True
        out.screenshots.append(self.screenshot(f"{team}_{action}_{player}_after_submit"))
        log.info("submitted: %s %s for %s (not yet confirmed)", action, player, team)
        return out


# =============================================================================
# the apply loop
# =============================================================================

@dataclass
class LineResult:
    n: int
    team: str
    phase: str
    player: str
    entry: object
    status: str
    reason: str = ""
    screenshots: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"n": self.n, "team": self.team, "phase": self.phase, "player": self.player,
                "entry": self.entry, "status": self.status, "reason": self.reason,
                "screenshots": [str(p) for p in self.screenshots]}


@dataclass
class ApplyResult:
    mode: str
    lines: list
    session_expired: str = ""          # FRESH_SIGNIN_TEXT when the session ran out
    aborted: str = ""                  # a run-level stop (allowlist, configuration, a bug)

    def by_status(self, status: str) -> list:
        return [x for x in self.lines if x.status == status]

    def to_dict(self) -> dict:
        return {"mode": self.mode, "session_expired": self.session_expired,
                "aborted": self.aborted, "lines": [x.to_dict() for x in self.lines]}


def _index(names):
    from .data_loader import PlayerIndex
    return PlayerIndex({n: n for n in names})


def _on(name: str, names) -> bool:
    return _index(names).canonical(name) is not None


def _roster(read_roster: Callable, team: str) -> dict:
    r = read_roster(team)
    if not isinstance(r, dict) or not isinstance(r.get("players"), list) \
            or not isinstance(r.get("il"), list):
        raise ValueError(f"read_roster({team!r}) must return {{'players': [...], 'il': [...]}} "
                         "(check_rosters.live_rosters' shape for one team)")
    return r


def shows_done(phase: str, player: str, roster: dict) -> bool:
    """Does Yahoo's roster (through the read-only API) already show this line done?"""
    on_team, in_il = _on(player, roster["players"]), _on(player, roster["il"])
    action = BOT_ACTION_FOR_PHASE[phase]
    if action == "il_place":
        return in_il
    if action == "drop":
        return not on_team
    if action == "add":
        return on_team
    return on_team and not in_il                       # il_activate


def _cannot_start(phase: str, player: str, roster: dict) -> str:
    """A line not done that cannot be applied as written: the reason, or ""."""
    action = BOT_ACTION_FOR_PHASE[phase]
    if action in ("il_place", "il_activate") and not _on(player, roster["players"]):
        return f"{player} is not on the team's roster in Yahoo"
    return ""


def check_lines(lines: list) -> list:
    """The checklist's lines, in its order (by n). Each team's lines must follow the
    checklist's phase order (IL placements -> drops -> adds -> activations); a list out
    of that order RAISES (the bot never reorders a team's moves)."""
    need = ("n", "phase", "team", "player")
    for x in lines:
        if not isinstance(x, dict) or any(k not in x for k in need):
            raise ValueError(f"a checklist line needs {need}: {x!r}")
        if x["phase"] not in CHECKLIST_PHASE_ORDER:
            raise ValueError(f"line {x['n']}: unknown phase {x['phase']!r}")
    ns = [x["n"] for x in lines]
    if len(set(ns)) != len(ns):
        raise ValueError("two checklist lines share a number")
    out = sorted(lines, key=lambda x: x["n"])
    last = {}
    for x in out:
        i = CHECKLIST_PHASE_ORDER.index(x["phase"])
        if i < last.get(x["team"], -1):
            raise ValueError(f"line {x['n']} ({x['team']}: {x['phase']}) comes after a later phase: "
                             "a team's lines run IL placements -> drops -> adds -> activations")
        last[x["team"]] = i
    return out


def apply_lines(lines: list, mode: str, read_roster: Callable, driver: Optional[YahooBot], *,
                sleep: Callable = time.sleep, confirm_reads: int = CONFIRM_READS,
                confirm_wait_s: float = CONFIRM_WAIT_S) -> ApplyResult:
    """Apply validated checklist lines (modules/move_ledger.checklist's "lines") in the
    checklist's order.

    read_roster(team) -> {"players": [...], "il": [...]}: the team's roster through
    the READ-ONLY API (check_rosters.live_rosters' shape). driver: an open YahooBot
    whose mode equals `mode` (None when mode is "off").

    Per line: re-read the roster and skip a line already done; otherwise open the
    team's Edit Rosters page and make the move (dry_run: walk to the submit and stop);
    in "on", confirm it through the API. At the first surprise that team stops: the
    line is `stopped` with the reason, the team's later lines `not_reached`. A line that
    may have gone through is re-read and reported, never submitted again. A lost
    session (or a run-level refusal) stops every remaining line."""
    check_mode(mode)
    lines = check_lines(lines)
    res = ApplyResult(mode=mode, lines=[])

    def line(x, status, reason="", shots=()):
        r = LineResult(int(x["n"]), x["team"], x["phase"], x["player"], x.get("entry"), status,
                       reason, list(shots))
        res.lines.append(r)
        return r

    if mode == "off":
        for x in lines:
            line(x, NOT_REACHED, "roster_moves.auto_apply is off: a person applies the checklist")
        return res
    if driver is None or not driver.is_open:
        raise BotError("apply_lines needs an open YahooBot for mode " + repr(mode))
    if driver.mode != mode:
        raise ValueError(f"the driver is in {driver.mode!r} mode, the run in {mode!r}")

    stopped_teams = {}               # team -> "team stopped at line n: reason"
    run_stop = ""                    # every remaining line, any team
    unfreed = []                     # players whose drop was not applied (a later add of them waits)

    for x in lines:
        team, phase, player, n = x["team"], x["phase"], x["player"], int(x["n"])
        if run_stop:
            line(x, NOT_REACHED, run_stop)
            if phase in ("drop", "drop_after_join"):
                unfreed.append(player)
            continue
        if team in stopped_teams:
            line(x, NOT_REACHED, stopped_teams[team])
            if phase in ("drop", "drop_after_join"):
                unfreed.append(player)
            continue

        def stop_team(reason, shots=()):
            line(x, STOPPED, reason, shots)
            stopped_teams[team] = f"{team} stopped at line {n}: {reason}"
            if phase in ("drop", "drop_after_join"):
                unfreed.append(player)
            log.warning("line %d stopped (%s): %s", n, team, reason)

        if phase in PERSON_PHASES:
            stop_team(f"a person applies this line ({PERSON_PHASES[phase]})")
            continue
        if phase == "add" and unfreed and _on(player, unfreed):
            stop_team(f"{player} is still on the team that was to drop him (that drop was not "
                      "applied)")
            continue

        # --- before: the API's roster ------------------------------------------
        try:
            before = _roster(read_roster, team)
        except Exception as e:
            stop_team(f"the roster could not be read through the API ({type(e).__name__})")
            continue
        if shows_done(phase, player, before):
            line(x, SKIPPED, "Yahoo already shows this move")
            continue
        why = _cannot_start(phase, player, before)
        if why:
            stop_team(why)
            continue

        # --- the move -----------------------------------------------------------
        submits_before = driver.submits
        outcome, failure = None, None
        try:
            driver.edit_rosters(team)
            outcome = getattr(driver, BOT_ACTION_FOR_PHASE[phase])(player)
        except BotSessionExpired as e:
            failure = e
            res.session_expired = FRESH_SIGNIN_TEXT
            run_stop = "the bot's session ran out: " + FRESH_SIGNIN_TEXT
        except (BotNotConfigured, NotAllowed, SubmitRefused) as e:
            failure = e
            run_stop = f"run stopped: {type(e).__name__}: {e}"
            res.aborted = run_stop
        except BotError as e:                    # PageMismatch and the like: this team stops
            failure = e
        except Exception as e:                   # a bug: stop everything, loudly
            failure = e
            run_stop = f"run stopped: unexpected {type(e).__name__}"
            res.aborted = run_stop
        may_have_gone = driver.submits > submits_before
        shots = list(outcome.screenshots) if outcome else []

        if mode == "dry_run":
            if failure is None:
                line(x, DRY_RUN, "walked to the submit; nothing submitted", shots)
            else:
                stop_team(f"{type(failure).__name__}: {failure}", shots)
            continue

        if failure is not None and not may_have_gone:
            stop_team(f"{type(failure).__name__}: {failure}", shots)
            continue

        # --- after: confirm through the API (reads only; never a second submit) ----
        confirmed, read_error = False, ""
        for i in range(max(1, int(confirm_reads))):
            if i:
                sleep(confirm_wait_s)
            try:
                if shows_done(phase, player, _roster(read_roster, team)):
                    confirmed = True
                    break
            except Exception as e:
                read_error = type(e).__name__
        if confirmed and failure is None:
            line(x, APPLIED, "confirmed through the API", shots)
            continue
        if confirmed:                                # it went through, but something was off
            line(x, APPLIED, f"confirmed through the API after {type(failure).__name__}: {failure}",
                 shots)
            stopped_teams[team] = f"{team} stopped after line {n}: {type(failure).__name__}"
            continue
        reason = ("submitted, but the API does not show the move"
                  + (f" ({type(failure).__name__}: {failure})" if failure else "")
                  + (f"; the last read failed ({read_error})" if read_error else "")
                  + ". Not resubmitted: a person checks Yahoo")
        stop_team(reason, shots)
    return res


def format_result(res: ApplyResult) -> list:
    """The result in words, a line each (for the run's log and G3b's issue)."""
    out = [f"Bot ({res.mode}):"]
    if res.session_expired:
        out.append("  " + res.session_expired)
    if res.aborted:
        out.append("  " + res.aborted)
    for x in res.lines:
        out.append(f"  {x.n:2d}. [{x.status}] {x.team}: {x.phase} {x.player}"
                   + (f" -- {x.reason}" if x.reason else ""))
    return out
