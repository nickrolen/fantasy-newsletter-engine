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
                    each action), filled by G3b from Nick's recon (scripts/bot_recon.py).
                    Nothing in it is a guess at Yahoo's markup. placeholder_pages() is
                    G3a's unfilled form: reading a placeholder raises BotNotConfigured.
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

G3b (2026-12-07; claude/HANDOFF_G3B_YAHOO_BOT_WIRING_2026-12-07.md) filled BOT_PAGES from
Nick's recon of the four Commissioner pages (_to_delete/g3/recon), and wired the bot:
    - three pages, not one: Edit Roster (lineup and IL slots, today's), Add Player, Drop
      Player, each a server-rendered POST form keyed by the Yahoo player id ({player_id});
    - each action checks its form's hidden date is the window day ({date}) before it
      touches anything, and REQUIRES the player's own control (the race: a player another
      team added is not in Add Player's list, so the line stops before any submit);
    - the ids come from move_ledger.yahoo_id_pairs (PLAYERLIST, then the transaction log):
      a name with no id, or with two, is never guessed: that move alone isn't made (resolve_player_ids);
    - read_roster through the read-only API (make_read_roster), with each player's id;
    - every wait while a page is open goes through the page (YahooBot.wait ->
      page.wait_for_timeout), never time.sleep: Playwright's sync API answers the guarded
      router only inside a Playwright call (the stall bot_recon met, 0b5babf);
    - scripts/bot_apply.py runs it from the window-day nightly (run.yml) and opens the issue.

TR2 (2026-12-21; claude/HANDOFF_TR2_TRADES_AND_BOT_2026-12-21.md):
    - TRADE_PAGES filled from Nick's recon of Yahoo's View Trade page, opened straight by its trade
      id (the read-only API's pending trades, make_pending_trade_ids). TF1 B (2027-01-02): a trade
      between two other teams isn't in that API, so an entry with no match has its link read off My
      Team (find_trades; read, never clicked) and its own page opened the same way;
      read_view_trade reads it; only its Allow form is ever touched. A drop attached to the
      Yahoo trade matches only the entry's own drop that rides with the trade;
    - a fifth action, il_swap: one Edit Roster save of the player sent down and the one brought up;
    - a team blocked by a healthy player in its IL slot (rule 3) makes its own clearing lines first
      ("unblock": its drops, then the activation or swap), and its IL slots are confirmed valid
      through the API (the roster read's tags) before the rest of its lines.
"""

from __future__ import annotations

import html as _html
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlsplit

from .move_ledger import CHECKLIST_ORDER, DROP_PHASES, STARTED_TEXT, TRADE_STARTED_TEXT, UNBLOCK_ORDER

log = logging.getLogger(__name__)

# =============================================================================
# constants
# =============================================================================

MODES = ("on", "off", "dry_run")
# the five, and only these. TR2 (12-21): "il_swap", one Edit Roster save of two players (the one
# brought up to BN, the one sent down to IL), on the same page and form as il_place/il_activate
ACTIONS = ("il_place", "drop", "add", "il_activate", "il_swap")
SECRET_NAME = "YAHOO_BOT_SESSION"                             # the private repo's secret
SESSION_FILE_NAME = "yahoo_bot_session.json"                  # bot_login.py's file, in the user's home

# Where scripts/bot_login.py sends Nick to sign in. A page on this host is never an
# Edit Rosters page: landing on it means the saved session has expired.
SIGNIN_URL = "https://login.yahoo.com/"
SIGNIN_HOST = "login.yahoo.com"

FRESH_SIGNIN_TEXT = "Bot session needs a fresh sign-in: run `python scripts\\bot_login.py`"

# The checklist's phase order: move_ledger's own (the order is written once, there; FX2, 12-23).
CHECKLIST_PHASE_ORDER = CHECKLIST_ORDER
# The checklist phases the bot applies, and with which of its four actions.
BOT_ACTION_FOR_PHASE = {"il_place": "il_place", "drop": "drop", "drop_from_il": "drop", "drop_after_join": "drop",
                        "add": "add", "il_activate": "il_activate", "il_swap": "il_swap"}
# Phases a person applies: a trade (two teams; TR1's trade phase approves one, see below) and an
# add straight into an IL slot (two Yahoo actions). TR2 (12-21): the bot makes an IL swap itself
# (Nick's hypothetical 2), one Edit Roster save of the two players' selects.
PERSON_PHASES = {"trade": "trades are not one of the bot's five actions",
                 "add_il": "an add straight into an IL slot is two Yahoo actions"}
# TR2 (12-21): a team with a healthy player in an IL slot (rule 3) has its own clearing lines FIRST,
# marked "unblock" by move_ledger.checklist: its drops (the one move Yahoo allows while he's there),
# then the activation or the swap. Within that prefix, this order; after it, CHECKLIST_PHASE_ORDER.
UNBLOCK_PHASE_ORDER = UNBLOCK_ORDER

# TR1 (2026-12-19): the bot approves a pending trade at the window, ONLY when it exactly
# matches Nick's trade entry (roster_moves.approve_trades, required; see approve_trades_mode).
# It never denies, vetoes, rejects or cancels: a selector naming one of these is refused when
# the table is read, and only the approve submit passes check_approve_submit.
FORBIDDEN_TRADE_WORDS = ("deny", "veto", "reject", "cancel", "disallow", "decline", "remove")
TRADE_RECON_TEXT = ("Yahoo's commissioner pages for pending trades are not recorded yet: Nick runs "
                    "`python scripts\\bot_recon.py --label pending_trades` and `--label approve_trade` "
                    "while a trade is pending, and a follow-up fills TRADE_PAGES from them. "
                    "Yahoo's markup is never guessed")

# Line results.
APPLIED = "applied"                  # submitted, and the API shows the move
SKIPPED = "skipped_already"          # the API already showed the move before the line
STOPPED = "stopped"                  # this line hit the surprise; reason says what
NOT_REACHED = "not_reached"          # an earlier stop (team or run) kept it from running
DRY_RUN = "dry_run"                  # dry_run only: walked to the submit, submitted nothing
UNUSED = "backup_unused"             # G3c: a queued add's backup, not needed (its add was made or walked)
STATUSES = (APPLIED, SKIPPED, STOPPED, NOT_REACHED, DRY_RUN, UNUSED)

# Confirming a submit through the read-only API: Yahoo's API can lag the website by a
# few seconds, so the roster is re-read (reads only; never a second submit).
CONFIRM_READS = 4
CONFIRM_WAIT_S = 5.0

# The steps an action may take. G3b added four for the recon's forms:
#   tick     check a checkbox (Drop Player's dpids[])
#   expect   the control's value is `value` ("checked" for a checkbox); else PageMismatch
#   require  the selector is on the page now (no waiting); else PageMismatch with `why`
#   count    exactly `value` elements match (e.g. one ticked drop box, never two)
STEP_KINDS = ("click", "fill", "select", "wait", "tick", "expect", "require", "count")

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


class LostRace(PageMismatch):
    """G3c: an add whose player isn't in Add Player's list before any submit (a step marked "race": another
    team added him first). Nothing was submitted. A queued add's line stops and its backup (if any) runs
    in its place; the team goes on. Any other line: as PageMismatch (that team stops)."""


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


def approve_trades_mode(cfg: dict) -> str:
    """TR1: config roster_moves.approve_trades, "off", "dry_run" or "on". Required: missing
    or unrecognised RAISES (like auto_apply). off: a trade line stops both teams for a person
    (G3a's behaviour, unchanged). dry_run: the bot finds the matching pending trade, walks to
    its approve button, screenshots it, presses nothing, and stops both teams. on: it
    approves the exact match, confirms it through the API, and the two teams carry on."""
    rm = cfg.get("roster_moves")
    if not isinstance(rm, dict) or "approve_trades" not in rm:
        raise KeyError("config roster_moves.approve_trades is required (\"on\", \"off\" or \"dry_run\"; "
                       "TR1)")
    v = rm["approve_trades"]
    if v not in MODES:
        raise ValueError(f"approve_trades mode {v!r} is not one of {MODES}")
    return v


def trade_phase_mode(auto_apply: str, approve_trades: str) -> str:
    """The trade phase's own mode: "off" when either switch is off; "dry_run" when either is
    a dry run (under auto_apply dry_run nothing is ever pressed); "on" only when both are."""
    check_mode(auto_apply), check_mode(approve_trades)
    if "off" in (auto_apply, approve_trades):
        return "off"
    return "dry_run" if "dry_run" in (auto_apply, approve_trades) else "on"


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
# {team_id} 1, {team_key} 478.l.16778.t.1; and in an action: {player} (the checklist's
# name), {player_id} (his Yahoo id, resolve_player_ids) and {date} (the window day,
# YYYY-MM-DD: every form carries today's date in a hidden input, and the bot refuses a
# form whose date isn't the window's).
TEMPLATE_FIELDS = ("game_id", "league_id", "league_key", "team_id", "team_key", "player",
                   "player_id", "date", "trade_id",       # trade_id: TR1, a pending trade's Yahoo id
                   "other", "other_id")                   # TR2: a swap's player brought up from IL
_FIELD_RE = re.compile(r"\{(" + "|".join(TEMPLATE_FIELDS) + r")\}")

_TABLE_KEYS = ("allowed_url_patterns", "landing_url_patterns", "write_url_patterns",
               "session_expired_url_patterns", "session_expired_text")


def placeholder_pages() -> dict:
    """G3a's unfilled table: every value a named placeholder (reading one raises
    BotNotConfigured). Kept for the tests of that refusal; BOT_PAGES is the real one."""
    what = {
        "allowed_url_patterns": "regular expressions, every page the bot may open ({league_id}; "
                                "{team_id} matches any of the league's teams); https only",
        "landing_url_patterns": "regular expressions, the pages a submit may land on (the league's "
                                "own pages); [] if none beyond the allowed ones",
        "write_url_patterns": "regular expressions, the only addresses a write request (POST and "
                              "the like) may go to: the actions' form targets",
        "session_expired_url_patterns": "regular expressions for the sign-in, captcha and "
                                        f"verification pages, beyond {SIGNIN_HOST} (always one)",
        "session_expired_text": "text that only a sign-in, captcha or verification page shows",
    }
    table = {k: _ph(k, what[k]) for k in _TABLE_KEYS}
    table["actions"] = {
        a: _ph(f"actions.{a}",
               "{'page': <url>, 'marker': <selector>, 'steps': [{'do': ..., 'selector': ..., "
               "'value': ...}], 'submit': <the selector that saves>}")
        for a in ACTIONS}
    return table


# TR1: the commissioner's pending-trades page(s), every key a placeholder until Nick's recon of a
# real pending trade (scripts/bot_recon.py --label pending_trades / approve_trade). Patterns may
# use {league_id} (a trade's own id goes in a pattern as a regex, never {trade_id}); the pages
# and selectors may use {league_id} and {trade_id}. "reader" is a function
# reader(html, team_keys) -> [PendingTrade], written against the recorded page.
TRADE_KEYS = ("allowed_url_patterns", "landing_url_patterns", "write_url_patterns", "pending_page",
              "pending_marker", "reader", "approve_page", "approve_marker", "approve_steps",
              "approve_submit")


def placeholder_trade_pages() -> dict:
    what = {"allowed_url_patterns": "the pending-trades page(s) the bot may open (regexes)",
            "landing_url_patterns": "where an approval may land (regexes; [] if only allowed pages)",
            "write_url_patterns": "the approve form's target (regexes): the only trade write",
            "pending_page": "the commissioner's pending-trades page (a URL template)",
            "pending_marker": "the selector proving it is that page",
            "reader": "reader(html, team_keys) -> [PendingTrade], from the recorded page",
            "approve_page": "the page holding a pending trade's approve control ({trade_id})",
            "approve_marker": "the selector proving it is that trade's page ({trade_id})",
            "approve_steps": "steps before the approve (a list, maybe [])",
            "approve_submit": "the approve control's selector ({trade_id}); never deny/veto/cancel"}
    return {k: _ph(f"trades.{k}", what[k]) for k in TRADE_KEYS}


# ---------------------------------------------------------------------------
# BOT_PAGES: filled by G3b from Nick's recon, 2026-12-07 (scripts/bot_recon.py's captures of
# Commissioner -> Edit Rosters and its three pages for Luka my Balls, team 1; read on his
# machine, never copied). What the recon showed, and nothing else:
#   - Edit Rosters (/nba/16778/editrosters) is only the list of teams; each team has three
#     pages, each a server-rendered form POSTing to its own address, with hidden stage
#     (1), crumb and date (YYYY-MM-DD, today) inputs, a hidden input "s", and the save
#     button a#ysf-commish-form-submit (an <a href="#">) inside the form:
#       /nba/16778/<team_id>/commisheditroster   form#edit-commisheditroster-form:
#           one <select name="<player id>"> per player; options are his positions, BN,
#           and "IL" only when he may take an IL slot (the two in Nick's IL showed it,
#           selected; no other player had it)
#       /nba/16778/<team_id>/commishaddplayer    form#edit-commishaddplayer-form:
#           a search box (apid-input) and a hidden <select id="apid" name="apid"> of every
#           addable player, value = player id, none selected
#       /nba/16778/<team_id>/commishdropplayer   form#edit-commishdropplayer-form:
#           <input type="checkbox" name="dpids[]" value="<player id>">, none ticked
#   - Nick (12-07): adds and drops go through Add Player / Drop Player; Edit Roster only
#     changes the current day's lineup, IL slots included. Yahoo's own text there: an add
#     or a drop overwrites lineup changes already made for later days.
# Selectors are by id, name and value only, never by visible text or position. Where a
# submit lands is not in the recon (no submit was made): landing_url_patterns are the
# league's own pages the forms link to (commishhome, editrosters) and the team's pages;
# the first "on" window shows which (G3b result s.1).
# ---------------------------------------------------------------------------
_HOST = r"https://basketball\.fantasysports\.yahoo\.com"
_ACTION_PATHS = ("commisheditroster", "commishaddplayer", "commishdropplayer")
_PAGE = "https://basketball.fantasysports.yahoo.com/nba/{league_id}/{team_id}/%s"
_FORM = "form#edit-%s-form"
_SUBMIT = _FORM + " a#ysf-commish-form-submit"
_MARKER = _FORM + '[action="/nba/{league_id}/{team_id}/%s"]'


def _date_step(path: str) -> dict:
    return {"do": "expect", "selector": (_FORM % path) + ' input[name="date"]', "value": "{date}"}


def _lineup_action(slot: str, why: str) -> dict:
    p = "commisheditroster"
    sel = (_FORM % p) + ' select[name="{player_id}"]'
    return {"page": _PAGE % p, "marker": _MARKER % (p, p),
            "steps": [_date_step(p),
                      {"do": "require", "selector": sel + f' option[value="{slot}"]', "why": why},
                      {"do": "select", "selector": sel, "value": slot},
                      {"do": "expect", "selector": sel, "value": slot}],
            "submit": _SUBMIT % p}


def _swap_action() -> dict:
    """TR2 (12-21): an IL swap as ONE Edit Roster save: the player brought up ({other_id}) to BN,
    the player sent down ({player_id}) to IL, both selects set, both checked, one submit. The
    recon (12-07) shows the page renders each player's options by eligibility, not by room: the
    two players then in Nick's IL slots were offered BN with 15 already active. Whether an
    O-tagged active player is offered IL while both slots are full isn't in the recon (nobody
    active was tagged that day): the `require` stops the line before anything is touched if he
    isn't, and every swap is confirmed through the API."""
    p = "commisheditroster"
    down = (_FORM % p) + ' select[name="{player_id}"]'
    up = (_FORM % p) + ' select[name="{other_id}"]'
    return {"page": _PAGE % p, "marker": _MARKER % (p, p),
            "steps": [_date_step(p),
                      {"do": "require", "selector": down + ' option[value="IL"]',
                       "why": "Yahoo offers {player} no IL slot today (not IL-eligible, or Yahoo won't offer "
                              "one while the slots are full): the swap wasn't made"},
                      {"do": "require", "selector": up + ' option[value="BN"]',
                       "why": "Yahoo offers {other} no bench seat on Edit Roster: the swap wasn't made"},
                      {"do": "select", "selector": up, "value": "BN"},
                      {"do": "select", "selector": down, "value": "IL"},
                      {"do": "expect", "selector": up, "value": "BN"},
                      {"do": "expect", "selector": down, "value": "IL"}],
            "submit": _SUBMIT % p}


BOT_PAGES = {
    "allowed_url_patterns": [_HOST + r"/nba/{league_id}/{team_id}/(?:%s)" % "|".join(_ACTION_PATHS)],
    "landing_url_patterns": [
        _HOST + r"/nba/{league_id}/(?:commishhome|editrosters)(?:\?[^#\s]*)?",
        _HOST + r"/nba/{league_id}/{team_id}(?:/(?:%s))?(?:\?[^#\s]*)?" % "|".join(_ACTION_PATHS)],
    "write_url_patterns": [_HOST + r"/nba/{league_id}/{team_id}/(?:%s)" % "|".join(_ACTION_PATHS)],
    # the sign-in host always counts (SIGNIN_HOST). The bot is a Gmail address signed in
    # through Google (2fe4023): a runner sent to Google is the same stop (the handoff, s.2.6).
    # No captcha page has been seen, so no text yet.
    "session_expired_url_patterns": [r"^https://accounts\.google\.com/"],
    "session_expired_text": [],
    "actions": {
        "il_place": _lineup_action(
            "IL", "Yahoo offers {player} no IL slot today (not IL-eligible, or both slots full)"),
        "il_activate": _lineup_action(
            "BN", "Yahoo offers {player} no bench seat on Edit Roster"),
        "il_swap": _swap_action(),                     # TR2
        "drop": {
            "page": _PAGE % "commishdropplayer",
            "marker": _MARKER % ("commishdropplayer", "commishdropplayer"),
            "steps": [_date_step("commishdropplayer"),
                      {"do": "require", "selector": (_FORM % "commishdropplayer")
                       + ' input[name="dpids[]"][value="{player_id}"]',
                       "why": "{player} is not on Yahoo's Drop Player list for this team"},
                      {"do": "count", "selector": (_FORM % "commishdropplayer")
                       + ' input[name="dpids[]"]:checked', "value": "0"},
                      {"do": "tick", "selector": (_FORM % "commishdropplayer")
                       + ' input[name="dpids[]"][value="{player_id}"]'},
                      {"do": "expect", "selector": (_FORM % "commishdropplayer")
                       + ' input[name="dpids[]"][value="{player_id}"]', "value": "checked"},
                      {"do": "count", "selector": (_FORM % "commishdropplayer")
                       + ' input[name="dpids[]"]:checked', "value": "1"}],
            "submit": _SUBMIT % "commishdropplayer"},
        "add": {
            "page": _PAGE % "commishaddplayer",
            "marker": _MARKER % ("commishaddplayer", "commishaddplayer"),
            "steps": [_date_step("commishaddplayer"),
                      {"do": "require", "selector": (_FORM % "commishaddplayer")
                       + ' select#apid option[value="{player_id}"]', "race": True,
                       "why": "{player} is not in Yahoo's list of players this team can add: "
                              "another team may have added him first (a lost race; rule 10 "
                              "reserves him). Not retried"},
                      {"do": "select", "selector": (_FORM % "commishaddplayer") + " select#apid",
                       "value": "{player_id}"},
                      {"do": "expect", "selector": (_FORM % "commishaddplayer") + " select#apid",
                       "value": "{player_id}"}],
            "submit": _SUBMIT % "commishaddplayer"},
    },
}

# TR2 (12-21): TRADE_PAGES, filled from Nick's recon of the Nick-Garrett trade (scripts/bot_recon.py,
# _to_delete/g3/recon/approve_trade.* captured 12-21 05:49 Pacific, with Allow on the page; and
# pending_trades.*, 12-20 12:52 Pacific, the same page while a player in it had already started that
# day: only Disallow, and "you cannot allow this deal until tomorrow"). Read on his machine, never
# copied. What the recon showed, and nothing else:
#   - the trade's own page, /nba/16778/<team id>/viewtrade?trid=<N> (team 1, Nick's: the bot is his
#     team's co-manager; the page's analytics say yTeamID=1). NOT reached through My Team, where a
#     weekly recap popup blocks the Transactions banner (12-21): the bot opens it straight, by trid;
#   - "Players to Trade from... <team>" twice: each side's outgoing players (a#playernote with
#     data-ys-playerid) and "<year> Draft Picks:" with hidden o_picks[] / a_picks[] inputs valued
#     "<team id>_<round>"; then "<team> (Players to Drop)": the drop attached to the trade;
#   - div#buttonbar: form[action="/nba/16778/1/allowtrade"] (hidden crumb and trid; the save is an
#     <a href="#"> "Allow Trade", a.Btn-positive) and form[action=".../disallowtrade"] (a.Btn-
#     negative, NEVER touched: only the allow form's selectors are in the table, FORBIDDEN_TRADE_
#     WORDS refuses any other). Without the allow form (12-20) the require step stops the line.
#   - where an Allow lands is not in the recon (nothing was pressed): landing_url_patterns are the
#     league's own pages; the first "on" approval shows which.
# THE TRADE ID: Yahoo's read-only API lists a team's pending trades (yahoo-fantasy-api 2.12.3's
# Team.proposed_trades()) with keys "<game>.l.<league>.pt.<N>": N is taken as the page's trid
# (make_pending_trade_ids). The recon's first trade of the season is trid=1, while the trade Yahoo
# processed is transaction tr.195: trid is the pending-trade counter, not the transaction id. NOT
# verified against the live API (TR2 makes no live call): the 12-28 dry run reads both and walks
# the page; `python scripts\bot_apply.py pending-ids` shows the API's keys while a trade is pending.
# TF1 B (2027-01-02): the API never lists a trade between two OTHER teams (12-23), but Yahoo shows the
# commissioner an accepted one in a banner on My Team (Nick, 1-01). find_page is My Team: find_trades
# READS the View Trade links out of its HTML (trade_links) and never clicks there, so a popup over the
# banner doesn't matter. Each trade is then opened on its own page, as above.
# Pages and selectors use {league_id}, {team_id} (the commissioner's team, YahooBot.trade_team, or the
# team in a found link's address) and {trade_id}.
_TRADE_PAGE = "https://basketball.fantasysports.yahoo.com/nba/{league_id}/{team_id}/viewtrade?trid={trade_id}"
_ALLOW_FORM = 'form[action="/nba/{league_id}/{team_id}/allowtrade"]'
TRADE_PAGES = {
    "allowed_url_patterns": [_HOST + r"/nba/{league_id}/{team_id}/viewtrade\?trid=\d+",
                             _HOST + r"/nba/{league_id}/{team_id}/?(?:\?[^#\s]*)?"],     # TF1 B: My Team, read only
    "find_page": "https://basketball.fantasysports.yahoo.com/nba/{league_id}/{team_id}",
    "landing_url_patterns": [_HOST + r"/nba/{league_id}/{team_id}(?:/viewtrade)?(?:\?[^#\s]*)?",
                             _HOST + r"/nba/{league_id}(?:/(?:transactions|commishhome))?/?(?:\?[^#\s]*)?"],
    "write_url_patterns": [_HOST + r"/nba/{league_id}/{team_id}/allowtrade"],
    "pending_page": _TRADE_PAGE,
    "pending_marker": 'div#buttonbar input[name="trid"][value="{trade_id}"]',
    "reader": None,                                     # read_view_trade, set below (defined later)
    "approve_page": _TRADE_PAGE,
    "approve_marker": 'div#buttonbar input[name="trid"][value="{trade_id}"]',
    "approve_steps": [{"do": "require", "selector": _ALLOW_FORM + ' input[name="trid"][value="{trade_id}"]',
                       "why": "Yahoo shows no Allow Trade for trade {trade_id}: the other manager hasn't "
                              "accepted it yet, or a player in it has already started today's game (Yahoo: "
                              "\"you cannot allow this deal until tomorrow\")"}],
    "approve_submit": _ALLOW_FORM + " a.Btn-positive",
}

# The form's hidden stage input: 1 on every page the recon saw. A submit that lands on
# the same form at another stage means Yahoo wants a second step (a confirm, or a drop
# for a full roster): the bot never takes it; the line stops and a person finishes.
STAGE_SELECTOR = 'input[name="stage"]'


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
    """{name} replaced for the known fields only; braces in CSS stay as they are. A
    field the call cannot fill (no player id, no window date) raises."""
    out = str(template)
    for k, v in fields.items():
        if v is not None:
            out = out.replace("{" + k + "}", str(v))
    m = _FIELD_RE.search(out)
    if m:
        raise BotNotConfigured(f"template {template!r} needs {{{m.group(1)}}}, which this call "
                               "does not have")
    return out


class BotPages:
    """BOT_PAGES, read through _need: a placeholder raises BotNotConfigured on use."""

    def __init__(self, table: dict = None, trades: dict = None):
        self.table = BOT_PAGES if table is None else table
        self.trade_table = TRADE_PAGES if trades is None else trades     # TR1

    def get(self, key: str):
        return _need(self.table.get(key), key)

    def trades_ready(self) -> bool:
        """TR1: the trade table is there and every key filled (no placeholder)."""
        t = self.trade_table
        return isinstance(t, dict) and all(k in t and not isinstance(t[k], Placeholder) and t[k] is not None
                                           for k in TRADE_KEYS)

    def trades(self) -> dict:
        """TR1: the trade table, checked: every key filled (else BotNotConfigured with the
        recon's text), a callable reader, and no selector naming a deny, veto or cancel."""
        t = self.trade_table
        if not isinstance(t, dict):
            raise BotNotConfigured("TRADE_PAGES is missing. " + TRADE_RECON_TEXT)
        for k in TRADE_KEYS:
            v = t.get(k)
            if isinstance(v, Placeholder) or v is None:
                raise BotNotConfigured(f"TRADE_PAGES[{k!r}] is not filled in yet. " + TRADE_RECON_TEXT)
        if not callable(t["reader"]):
            raise BotNotConfigured("TRADE_PAGES['reader'] must be a function (html, team_keys)")
        if not isinstance(t["approve_steps"], list):
            raise BotNotConfigured("TRADE_PAGES['approve_steps'] must be a list")
        sels = [t["approve_submit"], t["approve_marker"]] + [str(st.get("selector", "")) for st in t["approve_steps"]
                                                              if isinstance(st, dict)]
        for s in sels:
            low = str(s).lower()
            bad = [w for w in FORBIDDEN_TRADE_WORDS if w in low]
            if bad:
                raise BotNotConfigured(f"TRADE_PAGES selector {s!r} names {bad[0]!r}: the bot never "
                                       "denies, vetoes or cancels a trade (TR1)")
        for st in t["approve_steps"]:
            if not isinstance(st, dict) or st.get("do") not in STEP_KINDS or not st.get("selector") \
                    or st["do"] == "click":
                raise BotNotConfigured(f"TRADE_PAGES['approve_steps'] has a step that is not one of "
                                       f"{tuple(k for k in STEP_KINDS if k != 'click')} with a selector: {st!r}")
        return t

    def action(self, action: str) -> dict:
        if action not in ACTIONS:
            raise NotAllowed(f"{action!r} is not one of the bot's four actions {ACTIONS}")
        acts = _need(self.table.get("actions"), "actions")
        spec = _need(acts.get(action), f"actions.{action}")
        if not isinstance(spec, dict) or not isinstance(spec.get("steps"), list) \
                or not isinstance(spec.get("submit"), str) or not spec["submit"]:
            raise BotNotConfigured(f"BOT_PAGES['actions'][{action!r}] needs 'steps' (a list) "
                                   "and 'submit' (a selector)")
        for k in ("page", "marker"):
            if not isinstance(spec.get(k), str) or not spec[k]:
                raise BotNotConfigured(f"BOT_PAGES['actions'][{action!r}] needs {k!r}: the "
                                       "action's own page (a URL template) and the selector "
                                       "proving it shows that team's form")
        for st in spec["steps"]:
            if not isinstance(st, dict) or st.get("do") not in STEP_KINDS or not st.get("selector"):
                raise BotNotConfigured(f"BOT_PAGES['actions'][{action!r}] has a step that is not "
                                       f"one of {STEP_KINDS} with a selector: {st!r}")
            if st["do"] in ("select", "fill", "expect", "count") and st.get("value") is None:
                raise BotNotConfigured(f"BOT_PAGES['actions'][{action!r}]: a {st['do']!r} step "
                                       f"needs a value: {st!r}")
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
        if "{" in s and _FIELD_RE.search(s):
            raise BotNotConfigured(f"BOT_PAGES[{key!r}] pattern {p!r} has an unknown field")
        out.append(re.compile(s))
    return out


class Allowlist:
    """Every navigation and every submit the bot makes passes through here first.
    Allowed: https pages matching BOT_PAGES' allowed_url_patterns (the Edit Rosters
    page and its four actions' pages), for the league's teams only; submits only of
    the four actions, each only through its own table selector."""

    def __init__(self, pages: BotPages, team_keys: dict, *, trade_mode: str = "off"):
        if not team_keys:
            raise ValueError("the allowlist needs the league's team keys")
        self.pages = pages
        # TR1: the trade pages pass only while the trade phase isn't off, and only once the
        # table is filled; their write (the approve) only when it is "on"
        self.trade_mode = check_mode(trade_mode)
        self._trade = {}
        self.team_keys = dict(team_keys)
        self.fields = {m: team_fields(k) for m, k in team_keys.items()}
        anyf = {}
        for f in self.fields.values():
            for k, v in f.items():
                anyf.setdefault(k, [])
                if v not in anyf[k]:
                    anyf[k].append(v)
        self._any = anyf
        self._allowed = None
        self._landing = None
        self._writes = None
        self._expired = None

    # the compiled patterns, read lazily so a placeholder raises at first use
    def _allowed_res(self):
        if self._allowed is None:
            self._allowed = _compile(self.pages.get("allowed_url_patterns"), self._any,
                                     "allowed_url_patterns")
        return self._allowed

    def _landing_res(self):
        if self._landing is None:
            # may be []: then a submit may land only on an allowed page
            self._landing = _compile(self.pages.get("landing_url_patterns"), self._any,
                                     "landing_url_patterns", may_be_empty=True)
        return self._landing

    def check_ready(self) -> None:
        """Every pattern list compiles (a placeholder raises BotNotConfigured here,
        before anything opens a page)."""
        self._allowed_res(), self._landing_res(), self._write_res(), self._expired_res()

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

    def _trade_res(self, key: str, *, writes: bool = False) -> list:
        """TR1: the trade table's compiled patterns, or [] (trade phase off, a write outside
        "on", or the table not filled: then nothing more passes than before TR1)."""
        if self.trade_mode == "off" or (writes and self.trade_mode != "on") or not self.pages.trades_ready():
            return []
        if key not in self._trade:
            self._trade[key] = _compile(self.pages.trades()[key], self._any, f"trades.{key}",
                                        may_be_empty=(key == "landing_url_patterns"))
        return self._trade[key]

    def allows(self, url: str) -> bool:
        if urlsplit(str(url)).scheme != "https":
            return False
        return any(r.fullmatch(str(url)) for r in self._allowed_res()) \
            or any(r.fullmatch(str(url)) for r in self._trade_res("allowed_url_patterns"))

    def allows_landing(self, url: str) -> bool:
        """A page a submit may land on: an allowed page, or one of the league's own pages
        (landing_url_patterns). Never a page the bot may open itself (check_navigation)."""
        if self.allows(url):
            return True
        if urlsplit(str(url)).scheme != "https":
            return False
        return any(r.fullmatch(str(url)) for r in self._landing_res()) \
            or any(r.fullmatch(str(url)) for r in self._trade_res("landing_url_patterns"))

    def allows_write(self, url: str) -> bool:
        if urlsplit(str(url)).scheme != "https":
            return False
        return any(r.fullmatch(str(url)) for r in self._write_res()) \
            or any(r.fullmatch(str(url)) for r in self._trade_res("write_url_patterns", writes=True))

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

    def check_approve_submit(self, selector: str, fields: dict) -> None:
        """TR1: the one trade submit: the table's approve control for THIS pending trade,
        only while the trade phase is "on". Anything else (deny, veto, cancel, another
        trade's approve, any other control) raises NotAllowed before the click."""
        if self.trade_mode != "on":
            raise NotAllowed(f"approve refused: the trade phase is {self.trade_mode!r}, not 'on' (TR1)")
        low = str(selector).lower()
        if any(w in low for w in FORBIDDEN_TRADE_WORDS):
            raise NotAllowed(f"submit refused: {selector!r}: the bot never denies, vetoes or cancels a trade")
        want = _fill(self.pages.trades()["approve_submit"], fields)
        if selector != want:
            raise NotAllowed(f"submit refused: {selector!r} is not this pending trade's approve control in "
                             "TRADE_PAGES (TR1)")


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
    page outside the allowlist raises PageMismatch. After a submit (only), the league's
    own landing pages are accepted too (landing_url_patterns)."""

    def __init__(self, page, allowlist: Allowlist, *, writes_allowed: bool):
        self.page = page
        self.allow = allowlist
        self.writes_allowed = bool(writes_allowed)
        self.submits = 0               # submits attempted (before the click: it may have gone)
        self.after_submit = False      # the page is wherever the last submit landed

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
        ok = self.allow.allows_landing(url) if self.after_submit else self.allow.allows(url)
        if not ok:
            raise PageMismatch(f"the browser is on {url}, which is not an allowlisted Edit "
                               "Rosters page")
        return url

    def goto(self, url: str) -> None:
        self.allow.check_navigation(url)
        self.after_submit = False
        try:
            self.page.goto(url)
        except BotError:
            raise
        except Exception as e:                         # the router aborted it, or a timeout
            self._after_failure(e)
        self.landed()

    def step(self, kind: str, selector: str, value: str = None, why: str = "") -> None:
        if kind not in STEP_KINDS:
            raise NotAllowed(f"step {kind!r} is not one of {STEP_KINDS}")
        if self.after_submit:
            raise BotError("a step after a submit: the action's page must be opened again")
        self.landed()
        try:
            if kind == "click":
                self.page.click(selector)
            elif kind == "fill":
                self.page.fill(selector, value)
            elif kind == "select":
                self.page.select(selector, value)
            elif kind == "tick":
                self.page.tick(selector)
            elif kind == "require":
                if not self.page.has(selector):
                    raise PageMismatch(why or f"the page has no {selector}")
            elif kind == "expect":
                got = ("checked" if self.page.is_checked(selector) else "unchecked") \
                    if value in ("checked", "unchecked") else self.page.value_of(selector)
                if str(got) != str(value):
                    raise PageMismatch(f"{selector} is {got!r}, not {value!r}: nothing submitted")
            elif kind == "count":
                n = self.page.count(selector)
                if n != int(value):
                    raise PageMismatch(f"{n} elements match {selector}, not {value}: nothing "
                                       "submitted")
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
        self.after_submit = True
        try:
            self.page.submit(selector)
        except BotError:
            raise
        except Exception as e:
            self._after_failure(e)
        self.landed()

    def submit_approve(self, selector: str, fields: dict) -> None:
        """TR1: the approve click, through check_approve_submit (counted before the click)."""
        self.landed()
        self.allow.check_approve_submit(selector, fields)
        if not self.writes_allowed:
            raise SubmitRefused("dry_run: the bot submits nothing")
        self.submits += 1
        self.after_submit = True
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
    has, has_text, click, fill, select, tick, value_of, is_checked, count, wait_for,
    wait, submit, screenshot, close; plus `blocked`, every request the router aborted
    (method, address), and `dialogs`, every dialog the page raised (accepted only
    during a submit, in "on": the submit is already the move; dismissed otherwise)."""

    TIMEOUT_MS = 30_000

    def __init__(self, storage: StorageState, decide: Callable, *, headless: bool = True):
        from playwright.sync_api import sync_playwright    # lazy: not in the VM, not in the tests
        self.blocked = []
        self.dialogs = []
        self._accepting = False
        self._decide = decide
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(headless=headless)
            self._ctx = self._browser.new_context(storage_state=storage.for_playwright(),
                                                  service_workers="block")
            self._ctx.route("**/*", self._route)
            self._page = self._ctx.new_page()
            self._page.set_default_timeout(self.TIMEOUT_MS)
            self._page.on("dialog", self._dialog)
        except Exception:
            self._pw.stop()
            raise

    def _route(self, route, request):
        if self._decide(request.method, request.url, request.is_navigation_request()) == "continue":
            route.continue_()
        else:
            self.blocked.append((request.method, request.url))
            route.abort()

    def _dialog(self, dialog):
        accepted = self._accepting
        self.dialogs.append({"type": dialog.type, "accepted": accepted,
                             "message": str(dialog.message)[:160]})
        dialog.accept() if accepted else dialog.dismiss()

    def goto(self, url):
        self._page.goto(url, wait_until="load")

    def url(self):
        return self._page.url

    def has(self, selector):
        return self._page.locator(selector).count() > 0

    def has_text(self, text):
        return self._page.get_by_text(text).count() > 0

    def content(self):
        """TR1: the page's HTML, for TRADE_PAGES['reader'] (never written anywhere)."""
        return self._page.content()

    def click(self, selector):
        self._page.locator(selector).first.click()
        self._page.wait_for_load_state("load")

    def fill(self, selector, value):
        self._page.locator(selector).first.fill(value)

    def select(self, selector, value):
        # force: Add Player's select#apid is hidden (class "Hidden"; the visible search
        # box feeds it). The expect step after it checks the value really took.
        self._page.locator(selector).first.select_option(value=value, force=True)

    def tick(self, selector):
        self._page.locator(selector).first.check()

    def value_of(self, selector):
        return self._page.locator(selector).first.input_value()

    def is_checked(self, selector):
        return self._page.locator(selector).first.is_checked()

    def count(self, selector):
        return self._page.locator(selector).count()

    def wait_for(self, selector):
        self._page.locator(selector).first.wait_for()

    def wait(self, ms):
        """A wait that keeps the browser turning (the guarded router answers only inside
        a Playwright call: time.sleep would freeze the page's requests, 0b5babf)."""
        self._page.wait_for_timeout(ms)

    def submit(self, selector):
        # the save is an <a href="#"> whose script posts the form: wait for that navigation
        self._accepting = True
        try:
            with self._page.expect_navigation(wait_until="load", timeout=self.TIMEOUT_MS):
                self._page.locator(selector).first.click()
        finally:
            self._accepting = False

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
    note: str = ""                     # after a submit: what the page said beyond landing


_LABEL_RE = re.compile(r"[^A-Za-z0-9_-]+")
_ISO_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class YahooBot:
    """The driver. mode "on" or "dry_run" (an "off" run never makes one). team_keys:
    {manager: Yahoo team key}; out_dir: where this run's screenshots go (the run's own
    output folder in the private repo; never the sign-in page, never the session);
    window_date: the window day, YYYY-MM-DD (every form's hidden date must equal it).

        bot = YahooBot(mode="dry_run", team_keys=..., out_dir=..., window_date="2026-12-14")
        bot.open_session(storage_state_from_env())
        bot.edit_rosters("Nick"); bot.drop("Some Player", "6417")
        bot.close()
    """

    def __init__(self, *, mode: str, team_keys: dict, out_dir, pages: dict = None,
                 launcher: Callable = None, window_date: str = None, trade_mode: str = "off",
                 trade_pages: dict = None, trade_team: str = None):
        if check_mode(mode) == "off":
            raise ValueError("auto_apply is off: no bot is made (every line goes to the checklist)")
        if window_date is not None and not _ISO_DAY_RE.match(str(window_date)):
            raise ValueError(f"window_date {window_date!r} is not YYYY-MM-DD")
        self.mode = mode
        self.window_date = window_date
        self.pages = BotPages(pages, trade_pages)
        # TR1: the trade phase never presses more than the bot's own mode allows
        self.trade_mode = trade_phase_mode(mode, trade_mode) if trade_mode != "off" else "off"
        self.allow = Allowlist(self.pages, team_keys, trade_mode=self.trade_mode)
        self.out_dir = Path(out_dir)
        # TR2: whose team's address the trade pages sit under (the commissioner's: the bot co-manages it)
        if trade_team is not None and trade_team not in self.allow.fields:
            raise ValueError(f"trade_team {trade_team!r} is not one of the league's teams")
        self.trade_team = trade_team
        self._launcher = launcher or playwright_launcher
        self._raw = None
        self.page: Optional[GuardedPage] = None
        self.team: Optional[str] = None
        self.found_at: dict = {}                    # TF1 B: {trade id: the manager whose address its link had}
        self.unread_trades: dict = {}               # C19: pending trades whose page couldn't be read {id: why}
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
        # a page load continues only to an allowed page; in "on", also to the league's own
        # pages a submit lands on. dry_run never submits, so it never needs those.
        allows_nav = allow.allows_landing if writes else allow.allows

        def decide(method, url, is_nav):
            return route_decision(method, url, is_nav, allows=allows_nav,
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

    def wait(self, seconds: float) -> None:
        """Wait with the browser turning (page.wait_for_timeout), never time.sleep: the
        guarded router is answered only inside a Playwright call (0b5babf)."""
        if self._raw is None:
            raise BotError("the bot's session is not open")
        self._raw.wait(int(float(seconds) * 1000))

    # --- the team ---------------------------------------------------------------
    def edit_rosters(self, team: str) -> None:
        """Choose the team (a manager) whose Commissioner pages the next action opens.
        Each action opens its own page (Edit Roster, Add Player, Drop Player) and checks
        it shows that team's form. The table is checked here, before any page opens."""
        self._need_open()
        if team not in self.allow.fields:
            raise NotAllowed(f"{team!r} is not one of the league's teams {sorted(self.allow.fields)}")
        self.allow.check_ready()
        self.team = team
        log.info("edit rosters: %s", team)

    def _open(self, action: str, f: dict) -> dict:
        """Open the action's page for the team and check it: the form (with the team's
        own address) is there. Returns the action's spec."""
        gp = self._need_open()
        spec = self.pages.action(action)
        gp.goto(_fill(spec["page"], f))
        if not self._raw.has(_fill(spec["marker"], f)):
            raise PageMismatch(f"the page is not {action}'s form for {self.team}'s team (its "
                               "marker is missing)")
        return spec

    def page_check(self, team: str) -> list:
        """dry_run only: open each of the team's three Commissioner pages, check its form
        and its date, screenshot it. Nothing is touched or submitted. For a window with no
        lines, so the dry run still shows the session works from the runner."""
        if self.mode != "dry_run":
            raise BotError("page_check is for dry_run only")
        self.edit_rosters(team)
        f = {**self.allow.fields[team], "date": self.window_date}
        shots, seen = [], set()
        for action in ACTIONS:
            spec = self.pages.action(action)
            if spec["page"] in seen:
                continue
            seen.add(spec["page"])
            self._open(action, f)
            date_steps = [st for st in spec["steps"] if st["do"] == "expect"
                          and "{date}" in str(st.get("value"))]
            for st in date_steps:
                self.page.step("expect", _fill(st["selector"], f), _fill(st["value"], f))
            shots.append(self.screenshot(f"page_check_{team}_{action}"))
        return shots

    def screenshot(self, label: str) -> Path:
        """A screenshot of the current page, only if it is an allowlisted page (never the
        sign-in page). Returns its path."""
        gp = self._need_open()
        gp.landed()                                  # raises on a sign-in or stray page
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._shots += 1
        name = _LABEL_RE.sub("_", str(label)).strip("_")[:80] or "shot"
        path = self.out_dir / f"{self._shots:03d}_{name}.png"
        self._raw.screenshot(path)
        return path

    # --- the four actions -------------------------------------------------------
    def il_place(self, player: str, player_id=None) -> ActionOutcome:
        return self._act("il_place", player, player_id)

    def drop(self, player: str, player_id=None) -> ActionOutcome:
        return self._act("drop", player, player_id)

    def add(self, player: str, player_id=None) -> ActionOutcome:
        return self._act("add", player, player_id)

    def il_activate(self, player: str, player_id=None) -> ActionOutcome:
        return self._act("il_activate", player, player_id)

    def il_swap(self, player: str, player_id=None, other: str = None, other_id=None) -> ActionOutcome:
        """TR2: `player` into the IL slot and `other` out of it to BN, one Edit Roster save."""
        if not other:
            raise BotError("an IL swap names the player brought up (other)")
        return self._act("il_swap", player, player_id, other=other, other_id=other_id)

    def available(self, player: str, player_id=None) -> tuple:
        """G3d (Nick, 12-08: "check the add before the drop"). READ-ONLY, in both modes: open
        the chosen team's Add Player page and walk the add's own steps up to its availability
        check (the `require` the table marks "race"). (True, "", screenshots) when the player
        is in Yahoo's list of players this team can add; (False, the table's reason,
        screenshots) when he isn't. Nothing is selected, ticked or submitted. Any other
        surprise (the marker, the form's date, a sign-in page) RAISES, as in an action.
        dry_run screenshots the page (the check is walked like any page); "on" doesn't."""
        gp = self._need_open()
        if self.team is None:
            raise BotError("no team chosen (edit_rosters first)")
        team = self.team
        f = {**self.allow.fields[team], "player": player,
             "player_id": None if player_id is None else str(player_id),
             "date": self.window_date}
        spec = self._open("add", f)
        steps = spec["steps"]
        k = next((i for i, st in enumerate(steps) if st["do"] == "require" and st.get("race")), None)
        if k is None:
            raise BotNotConfigured("the add action has no availability check (a require marked race)")
        for st in steps[:k]:
            gp.step(st["do"], _fill(st["selector"], f),
                    _fill(st["value"], f) if st.get("value") is not None else None,
                    _fill(st["why"], f) if st.get("why") else "")
        req = steps[k]
        gp.landed()
        try:
            here = bool(self._raw.has(_fill(req["selector"], f)))
        except BotError:
            raise
        except Exception as e:                      # the page, not the player: as an action's step
            gp._after_failure(e)
        gp.landed()
        shots = [self.screenshot(f"{team}_check_add_{player}")] if self.mode == "dry_run" else []
        log.info("add-before-drop check: %s %s for %s", player, "available" if here else "gone", team)
        return here, ("" if here else _fill(req.get("why") or "", f)), shots

    def _second_stage(self, spec: dict, f: dict) -> str:
        """After a submit: the same form back at another stage (Yahoo wants a second
        step), or ""."""
        try:
            marker = _fill(spec["marker"], f)
            if self._raw.has(marker):
                st = self._raw.value_of(f"{marker} {STAGE_SELECTOR}")
                if str(st) not in ("", "1"):
                    return str(st)
        except BotError:
            raise
        except Exception:
            return ""
        return ""

    def _act(self, action: str, player: str, player_id=None, *, other: str = None,
             other_id=None) -> ActionOutcome:
        gp = self._need_open()
        if self.team is None:
            raise BotError("no team chosen (edit_rosters first)")
        team = self.team
        f = {**self.allow.fields[team], "player": player,
             "player_id": None if player_id is None else str(player_id),
             "date": self.window_date, "other": other,
             "other_id": None if other_id is None else str(other_id)}
        spec = self._open(action, f)
        for st in spec["steps"]:
            try:
                gp.step(st["do"], _fill(st["selector"], f),
                        _fill(st["value"], f) if st.get("value") is not None else None,
                        _fill(st["why"], f) if st.get("why") else "")
            except PageMismatch as e:
                if st.get("race") and st["do"] == "require" and not isinstance(e, LostRace):
                    raise LostRace(str(e)) from None          # G3c: before any submit
                raise
        out = ActionOutcome(action, player, submitted=False)
        out.screenshots.append(self.screenshot(f"{team}_{action}_{player}_at_submit"))
        if self.mode == "dry_run":
            log.info("dry_run: %s %s for %s walked to the submit; nothing submitted",
                     action, player, team)
            return out
        self.team = None                             # the page has changed: choose again before the next line
        gp.submit(action, _fill(spec["submit"], f), f)
        out.submitted = True
        out.screenshots.append(self.screenshot(f"{team}_{action}_{player}_after_submit"))
        stage = self._second_stage(spec, f)
        notes = []
        if stage:
            notes.append(f"Yahoo came back with the form at stage {stage} (a second step): the bot "
                         "never takes it; a person finishes in Yahoo")
        for d in getattr(self._raw, "dialogs", [])[-3:]:
            notes.append(f"Yahoo's {d['type']} dialog {'accepted' if d['accepted'] else 'dismissed'}: "
                         f"{d['message']!r}")
        if hasattr(self._raw, "dialogs"):
            self._raw.dialogs.clear()
        out.note = "; ".join(notes)
        log.info("submitted: %s %s for %s (not yet confirmed)", action, player, team)
        return out

    # --- TR1: pending trades ------------------------------------------------------
    def _league_fields(self) -> dict:
        any_team = sorted(self.allow.fields)[0]
        f = dict(self.allow.fields[any_team])
        f.pop("team_id"), f.pop("team_key")
        return f

    def _trade_fields(self, trade_id=None) -> dict:
        """TR2: the trade pages' fields: the commissioner's team's (the pages sit under his team's
        address), else the league's alone (a table that uses no {team_id}). TF1 B: a trade found on
        My Team keeps the team its own link had."""
        who = self.found_at.get(str(trade_id), self.trade_team)
        return dict(self.allow.fields[who]) if who else self._league_fields()

    def _read_trade(self, t: dict, tid) -> Optional[list]:
        """One trade's own page, read ([PendingTrade]); None when it can't be (C19: that trade's alone,
        named in self.unread_trades)."""
        ff = {**self._trade_fields(tid), "trade_id": str(tid)}
        self._need_open().goto(_fill(t["pending_page"], ff))
        try:
            if not self._raw.has(_fill(t["pending_marker"], ff)):
                raise PageMismatch(f"the page is not pending trade {tid}'s (its marker is missing)")
            one = t["reader"](self._raw.content(), dict(self.allow.team_keys))
        except PageMismatch as e:
            self.unread_trades[str(tid)] = str(e)
            log.warning("pending trade %s couldn't be read: %s", tid, e)
            return None
        if not isinstance(one, list) or any(not isinstance(x, PendingTrade) for x in one) \
                or any(str(x.trade_id) != str(tid) for x in one):
            raise BotNotConfigured(f"TRADE_PAGES['reader'] must return trade {tid}'s PendingTrade")
        return one

    def find_trades(self, known=()) -> list:
        """TF1 B, read-only: the pending trades Yahoo shows the commissioner on My Team and the API
        doesn't list, each read from its own page into [PendingTrade]; `known` ids are left out. []
        when the table has no find_page or the page has no such link. Nothing is clicked, and nothing
        is screenshotted: such a page can hold an offer that is none of the league's business yet."""
        gp = self._need_open()
        if self.trade_mode == "off":
            raise BotError("the trade phase is off: no trade page is opened")
        t = self.pages.trades()
        if not t.get("find_page") or not self.trade_team:
            return []
        f = self.allow.fields[self.trade_team]
        gp.goto(_fill(t["find_page"], f))
        by_id = {x["team_id"]: m for m, x in self.allow.fields.items()}
        links = [(tid, by_id[team]) for tid, team in trade_links(self._raw.content(), f["league_id"])
                 if team in by_id and tid not in {str(k) for k in known}]
        got = []
        for tid, who in links:
            self.found_at[tid] = who
            got += self._read_trade(t, tid) or []
        log.info("pending trades found on My Team: %d link(s), %d read", len(links), len(got))
        return got

    def pending_trades(self, trade_ids=None) -> list:
        """TR1, read-only: read Yahoo's pending trades into [PendingTrade] (TRADE_PAGES['reader'] on
        the HTML). TR2: when the table's pending page is a trade's own page ({trade_id}: Yahoo's
        View Trade, the real table), each id in `trade_ids` (the read-only API's) is opened and read;
        else the one list page, as TR1 built it. A screenshot of each in dry_run. Raises
        BotNotConfigured while the trade table is a placeholder. C19: a pending trade whose own page
        can't be read is left out and named in self.unread_trades ({id: why}); the others are read."""
        gp = self._need_open()
        self.unread_trades = {}
        if self.trade_mode == "off":
            raise BotError("the trade phase is off: no trade page is opened")
        t = self.pages.trades()
        f = self._trade_fields()
        if "{trade_id}" in str(t["pending_page"]):
            if trade_ids is None:
                raise BotError("no pending trade ids to open (the read-only API lists them)")
            got = []
            for tid in trade_ids:
                one = self._read_trade(t, tid)
                if one is None:
                    continue
                got += one
                if self.mode == "dry_run":
                    self.screenshot(f"trade_{tid}_view")
            log.info("pending trades read: %d", len(got))
            return got
        gp.goto(_fill(t["pending_page"], f))
        if not self._raw.has(_fill(t["pending_marker"], f)):
            raise PageMismatch("the page is not the commissioner's pending trades (its marker is missing)")
        got = t["reader"](self._raw.content(), dict(self.allow.team_keys))
        if not isinstance(got, list) or any(not isinstance(x, PendingTrade) for x in got):
            raise BotNotConfigured("TRADE_PAGES['reader'] must return a list of PendingTrade")
        if self.mode == "dry_run":
            self.screenshot("pending_trades")
        log.info("pending trades read: %d", len(got))
        return got

    def approve_trade(self, pending: "PendingTrade") -> ActionOutcome:
        """TR1: open this pending trade's approve page, walk its steps to the approve control
        and screenshot it. The trade phase's dry_run stops there; "on" presses approve
        (check_approve_submit: only the approve, only this trade) and screenshots again.
        Never denies, vetoes or cancels."""
        gp = self._need_open()
        if self.trade_mode == "off":
            raise BotError("the trade phase is off: no trade is approved")
        t = self.pages.trades()
        f = {**self._trade_fields(pending.trade_id), "trade_id": str(pending.trade_id), "date": self.window_date}
        gp.goto(_fill(t["approve_page"], f))
        if not self._raw.has(_fill(t["approve_marker"], f)):
            raise PageMismatch(f"the page is not pending trade {pending.trade_id}'s (its marker is missing)")
        for st in t["approve_steps"]:
            gp.step(st["do"], _fill(st["selector"], f),
                    _fill(st["value"], f) if st.get("value") is not None else None,
                    _fill(st["why"], f) if st.get("why") else "")
        gp.step("require", _fill(t["approve_submit"], f), why=f"pending trade {pending.trade_id} has no "
                "approve control on Yahoo's page")
        out = ActionOutcome("approve_trade", pending.text, submitted=False)
        out.screenshots.append(self.screenshot(f"trade_{pending.trade_id}_at_approve"))
        if self.trade_mode != "on":
            log.info("trade dry run: pending trade %s walked to approve; nothing pressed", pending.trade_id)
            return out
        gp.submit_approve(_fill(t["approve_submit"], f), f)
        out.submitted = True
        out.screenshots.append(self.screenshot(f"trade_{pending.trade_id}_after_approve"))
        notes = [f"Yahoo's {d['type']} dialog {'accepted' if d['accepted'] else 'dismissed'}: {d['message']!r}"
                 for d in getattr(self._raw, "dialogs", [])[-3:]]
        if hasattr(self._raw, "dialogs"):
            self._raw.dialogs.clear()
        out.note = "; ".join(notes)
        log.info("approved: pending trade %s (not yet confirmed)", pending.trade_id)
        return out


# =============================================================================
# TR1: a pending trade, what the entry expects, and the exact match
# =============================================================================

@dataclass(frozen=True)
class PendingTrade:
    """One pending trade as the commissioner's page shows it (TRADE_PAGES['reader']).
    teams: the two team keys; gets: {team key: {"players": frozenset of Yahoo ids, "picks":
    frozenset of (round, original owner's team key)}} (Yahoo keeps no draft year on a pick);
    drops: {team key: frozenset of ids} a drop attached to the trade; text: the page's words,
    for the issue. TR2: pick_years, the draft years the page names for its picks (Yahoo's View
    Trade says "2027 Draft Picks"; empty when the page names none); allowable, whether the page
    shows the Allow form (None: not read)."""
    trade_id: str
    teams: tuple
    gets: dict
    drops: dict = field(default_factory=dict)
    text: str = ""
    pick_years: frozenset = frozenset()
    allowable: Optional[bool] = None


@dataclass
class TradeContext:
    """What the trade phase needs beside the lines (scripts/bot_apply.py builds it).
    mode: approve_trades ("dry_run" or "on"; trade_phase_mode with auto_apply decides what is
    pressed); entries: {ledger entry id: the ledger's trade entry}; ids: {player name: Yahoo
    id} for the trades' players (resolve_trade_ids); id_problems: {name: why}; next_draft: the
    next draft's year (its picks go through Yahoo; later ones are agreed in the chat only);
    deadline and window_day: dates (never approve after the deadline)."""
    mode: str
    entries: dict
    ids: dict
    id_problems: dict
    next_draft: int
    deadline: object
    window_day: object
    # TR2: () -> [Yahoo's pending trade ids], from the read-only API (make_pending_trade_ids); None
    # with a table that reads one list page (TR1's tests)
    trade_ids: Optional[Callable] = None


def _id_index(pairs):
    from .data_loader import PlayerIndex, normalize_player_name
    by_norm = {}
    for n, y in ((str(n), str(int(y))) for n, y in pairs):
        key = normalize_player_name(n)
        if not key:
            continue
        disp, ids = by_norm.setdefault(key, (n, set()))
        ids.add(y)
    return PlayerIndex({disp: frozenset(ids) for disp, ids in by_norm.values()})


def resolve_trade_ids(names, pairs) -> tuple:
    """TR1: ({name: Yahoo id}, {name: why}) for a trade's players, matched as
    resolve_player_ids matches (PlayerIndex over move_ledger.yahoo_id_pairs). Never raises:
    a trade whose player has no id, or two, stops its two teams, not the run."""
    index = _id_index(pairs)
    ids, problems = {}, {}
    for name in names:
        got = index.get(name)
        if not got:
            problems[name] = f"{name} has no Yahoo id on file (PLAYERLIST, the transaction log)"
        elif len(got) > 1:
            problems[name] = f"{name} matches {len(got)} Yahoo ids ({', '.join(sorted(got))})"
        else:
            ids[name] = next(iter(got))
    return ids, problems


def _pick(label: str) -> tuple:
    m = re.match(r"^(\d{4}) (\d+)(?:st|nd|rd|th) \((\w+)\)$", str(label).strip())
    if not m:
        raise ValueError(f"a pick label {label!r} is not 'YYYY Nth (Manager)'")
    return int(m.group(1)), int(m.group(2)), m.group(3)


def expected_trade(entry: dict, team_keys: dict, ctx: TradeContext) -> tuple:
    """(what Yahoo's pending trade must show, "") or (None, why): {"managers": (A, B), "teams":
    {team key: manager}, "gets": {team key: {"players": frozenset(ids), "picks":
    frozenset((round, original team key))}}, "names": {team key: [what he gets, in words]},
    "chat_picks": [labels beyond the next draft: not expected in Yahoo]}."""
    a, b = entry["parsed"]["sides"]
    A, B = a["manager"], b["manager"]
    for m in (A, B):
        if m not in team_keys:
            return None, f"no Yahoo team key for {m}"
    named = [n for s in (a, b) for n in list(s["gets"]) + list(s.get("drops") or [])]     # TR2: drops too
    probs = [ctx.id_problems[n] for n in named if n in ctx.id_problems]
    probs += [f"{n} has no Yahoo id" for n in named if n not in ctx.ids and n not in ctx.id_problems]
    if probs:
        return None, "; ".join(probs)
    gets, names, chat = {}, {}, []
    for s in (a, b):
        key = team_keys[s["manager"]]
        giver = B if s is a else A
        picks = set()
        for lab in s.get("picks") or []:
            y, r, orig = _pick(lab)
            if y > ctx.next_draft:
                chat.append(lab)
                continue
            if orig not in team_keys:
                return None, f"no Yahoo team key for {orig} (the original owner of {lab})"
            if orig != giver:                          # TR2: see read_view_trade's picks
                return None, (f"{lab} is a pick {giver} got from {orig}: Yahoo's View Trade names a pick by a "
                              "team and a round, and the recon showed only a team's own picks, so the bot can't "
                              "confirm which pick Yahoo means. A person approves this trade")
            picks.add((r, team_keys[orig]))
        gets[key] = {"players": frozenset(str(ctx.ids[n]) for n in s["gets"]), "picks": frozenset(picks)}
        names[key] = list(s["gets"]) + [lab for lab in s.get("picks") or [] if lab not in chat]
    drops = {team_keys[s["manager"]]: frozenset(str(ctx.ids[n]) for n in s.get("drops") or []) for s in (a, b)}
    return {"managers": (A, B), "teams": {team_keys[A]: A, team_keys[B]: B}, "gets": gets, "names": names,
            "chat_picks": chat, "drops": drops, "next_draft": int(ctx.next_draft)}, ""


def _say(p: PendingTrade, teams: dict) -> str:
    return p.text or f"pending trade {p.trade_id} ({' / '.join(teams.get(k, k) for k in p.teams)})"


def match_pending(exp: dict, pendings: list) -> tuple:
    """(the one PendingTrade that matches exactly, "") or (None, why). Exactly: the same two
    teams; every player each side gets, by Yahoo id; every next-draft pick, by round and
    original team; nothing more, nothing less. TR2 (TR1 decision 3's alternative): a drop
    attached to the Yahoo trade only when it is exactly the entry's drop that rides with the
    trade ("...; Nick drops Jalen Smith"), each side, by Yahoo id; and the page's pick years are
    the next draft's. Two exact matches is no match."""
    teams = exp["teams"]
    pair = set(teams)
    cands = [p for p in pendings if set(p.teams) == pair]
    if not cands:
        return None, f"Yahoo has no pending trade between {' and '.join(exp['managers'])}"
    exact, diffs = [], []
    for p in cands:
        why = []
        for key in pair:
            want = exp["gets"][key]
            got = p.gets.get(key) or {}
            gp, gk = frozenset(str(x) for x in got.get("players") or ()), frozenset(got.get("picks") or ())
            if gp != want["players"] or gk != want["picks"]:
                why.append(f"{teams[key]} gets {len(gp)} player(s) and {len(gk)} pick(s) in Yahoo, "
                           f"{len(want['players'])} and {len(want['picks'])} in the entry"
                           + ("" if (len(gp), len(gk)) != (len(want["players"]), len(want["picks"]))
                              else " (different ones)"))
            want_d = (exp.get("drops") or {}).get(key, frozenset())
            got_d = frozenset(str(x) for x in p.drops.get(key) or ())
            if got_d != want_d:
                why.append(f"Yahoo's trade carries a drop for {teams[key]} that the entry doesn't name (a drop "
                           f"that rides with the trade goes in the entry: `; {teams[key]} drops <player>`)"
                           if got_d and not want_d else
                           f"the entry has {teams[key]} drop {len(want_d)} player(s) with the trade, and Yahoo's "
                           "trade carries no drop for him" if want_d and not got_d else
                           f"Yahoo's trade drops a different player for {teams[key]} than the entry")
        if p.pick_years and exp.get("next_draft") is not None and set(p.pick_years) != {int(exp["next_draft"])}:
            why.append(f"Yahoo's picks are for the {', '.join(map(str, sorted(p.pick_years)))} draft, not the "
                       f"{exp['next_draft']} draft")
        if why:
            diffs.append(f"{_say(p, teams)}: " + "; ".join(why))
        else:
            exact.append(p)
    if len(exact) == 1:
        return exact[0], ""
    if len(exact) > 1:
        return None, (f"{len(exact)} pending trades in Yahoo match the entry exactly "
                      f"({', '.join(p.trade_id for p in exact)}): a person approves the right one")
    return None, "Yahoo's pending trade doesn't match the entry: " + " | ".join(diffs)


def shown_found(exp: dict, found: list) -> list:
    """TF1 B: of the trades found on My Team, the ones an entry may be held against, and so named in a
    reason: those Yahoo lets the commissioner allow, and the entry's own exact trade (approve_trade says
    why it can't be allowed yet). Any other may be an offer nobody has accepted: it stays unnamed."""
    return [p for p in found if p.allowable or match_pending(exp, [p])[0] is not None]


def trade_shows(exp: dict, rosters: dict) -> str:
    """Through the read-only API: "all" when every player each side gets is on his roster
    and off the giver's, "none" when none has moved, else "part". rosters: {team key:
    read_roster's dict}. A trade with no players can't be seen this way: "none"."""
    keys = list(exp["teams"])
    moved, total = 0, 0
    for k in keys:
        other = keys[1] if k == keys[0] else keys[0]
        for pid in exp["gets"][k]["players"]:
            total += 1
            mine = {str(v) for v in (rosters[k].get("ids") or {}).values()}
            theirs = {str(v) for v in (rosters[other].get("ids") or {}).values()}
            if pid in mine and pid not in theirs:
                moved += 1
    if total and moved == total:
        return "all"
    return "none" if moved == 0 else "part"


_SIDE_HEAD = "Players to Trade from..."
_PLAYER_RE = re.compile(r'<a [^>]*?class="Nowrap name F-link playernote"[^>]*?data-ys-playerid="(\d+)"')
_PICK_INPUT_RE = re.compile(r'name="[oa]_picks\[\]" value="([^"]*)"')


def read_view_trade(html: str, team_keys: dict) -> list:
    """TR2: TRADE_PAGES['reader'], from Nick's recon of Yahoo's View Trade page (12-20 and 12-21;
    see TRADE_PAGES): [one PendingTrade]. Each "Players to Trade from..." section is one side's
    OUTGOING players and picks, so they are what the other team gets; a "<team> (Players to
    Drop)" table is that team's attached drop; the trade's id is the trid of the button bar's
    forms; allowable says whether its Allow form is there. A pick's hidden value is "<team
    id>_<round>", read as the ORIGINAL owner's team (the recon's two picks were each team's own,
    so holder and original owner agree there; expected_trade sends any other pick to a person).
    Anything the recon didn't show (not two sides, a team or a pick it can't read, a drop for a
    team not in the trade) RAISES PageMismatch: the two teams stop, nothing is guessed."""
    s = str(html)
    bb = s.find('id="buttonbar"')
    if bb < 0:
        raise PageMismatch("Yahoo's View Trade page has no button bar (div#buttonbar)")
    m = re.search(r'<input type="hidden" name="trid" value="(\d+)"', s[bb:])
    if not m:
        raise PageMismatch("no trade id (trid) on Yahoo's View Trade page")
    tid = m.group(1)
    allowable = re.search(r'<form[^>]*action="/nba/\d+/\d+/allowtrade"', s[bb:]) is not None
    by_id = {team_fields(k)["team_id"]: k for k in team_keys.values()}
    body = s[:bb]
    starts = [x.start() for x in re.finditer(re.escape(_SIDE_HEAD), body)]
    if len(starts) != 2:
        raise PageMismatch(f"Yahoo's View Trade page shows {len(starts)} sides, not 2")
    # Yahoo gives a heading a generated id some days (12-20's page) and not others (12-21's)
    drop_hs = list(re.finditer(r'<h2 class="tablehead"[^>]*>\s*(.*?)\s*\(Players to Drop\)\s*</h2>', body))
    if drop_hs and drop_hs[0].start() < starts[1]:
        raise PageMismatch("a Players to Drop table before the second side on Yahoo's View Trade page")
    ends = [starts[1], drop_hs[0].start() if drop_hs else bb]
    sides = []
    for a, b in zip(starts, ends):
        sec = body[a:b]
        tm = re.search(r'<a class="Grid-u"[^>]*? href="/nba/\d+/(\d+)"', sec)
        nm = re.search(r'<h2[^>]*>\s*(.*?)\s*</h2>', sec)
        if not tm or not nm or tm.group(1) not in by_id:
            raise PageMismatch("a side of Yahoo's View Trade page names no team of the league")
        picks, years, seen = set(), set(), 0
        for pm in re.finditer(r'(\d{4}) Draft Picks:(.*?)</div>', sec, re.S):
            for v in _PICK_INPUT_RE.findall(pm.group(2)):
                vm = re.fullmatch(r"(\d+)_(\d+)", v)
                if not vm or vm.group(1) not in by_id:
                    raise PageMismatch(f"a pick on Yahoo's View Trade page reads {v!r}, not <team id>_<round>")
                picks.add((int(vm.group(2)), by_id[vm.group(1)]))
                years.add(int(pm.group(1)))
                seen += 1
        if seen != len(_PICK_INPUT_RE.findall(sec)):
            raise PageMismatch("a pick on Yahoo's View Trade page outside a \"<year> Draft Picks\" line")
        sides.append({"key": by_id[tm.group(1)], "name": _html.unescape(nm.group(1)).strip(),
                      "players": frozenset(_PLAYER_RE.findall(sec)), "picks": frozenset(picks), "years": years})
    A, B = sides
    if A["key"] == B["key"]:
        raise PageMismatch("both sides of Yahoo's View Trade page are one team")
    names = {A["name"]: A["key"], B["name"]: B["key"]}
    drops = {}
    for i, d in enumerate(drop_hs):
        key = names.get(_html.unescape(d.group(1)).strip())
        seg = body[d.end():drop_hs[i + 1].start() if i + 1 < len(drop_hs) else bb]
        ids = frozenset(_PLAYER_RE.findall(seg))
        if key is None or not ids or key in drops:
            raise PageMismatch("a Players to Drop table on Yahoo's View Trade page names no side of the trade")
        drops[key] = ids
    text = (f"Yahoo trade {tid}: {A['name']} sends {len(A['players'])} player(s) and {len(A['picks'])} pick(s), "
            f"{B['name']} sends {len(B['players'])} and {len(B['picks'])}"
            + "".join(f"; {n} drops {len(drops[k])}" for n, k in names.items() if k in drops)
            + ("" if allowable else " (no Allow on the page)"))
    return [PendingTrade(trade_id=tid, teams=(A["key"], B["key"]),
                         gets={B["key"]: {"players": A["players"], "picks": A["picks"]},
                               A["key"]: {"players": B["players"], "picks": B["picks"]}},
                         drops=drops, text=text, pick_years=frozenset(A["years"] | B["years"]),
                         allowable=allowable)]


TRADE_PAGES["reader"] = read_view_trade

_LINK_RE = re.compile(r"""href\s*=\s*["']([^"'<>]*/viewtrade\?[^"'<>]*)["']""", re.I)


def trade_links(html: str, league_id: str) -> list:
    """TF1 B: every View Trade link of this league in a page's HTML, [(trade id, team id)], once per
    trade, in the page's order. An address of another league, or without a trade id, is left out."""
    out = {}
    for h in _LINK_RE.findall(str(html)):
        u = urlsplit(_html.unescape(h))
        m = re.fullmatch(r"/nba/(\d+)/(\d+)/viewtrade", u.path)
        tid = re.search(r"(?:^|&)trid=(\d+)(?:&|$)", u.query)
        if m and tid and m.group(1) == str(league_id) and u.hostname in (None, "basketball.fantasysports.yahoo.com"):
            out.setdefault(tid.group(1), m.group(2))
    return list(out.items())

PENDING_TRADE_KEY_RE = re.compile(r"^\d+\.l\.\d+\.pt\.(?P<id>\d+)$")


NOT_HIS_TEAM = "You are not a manager of this team"      # Yahoo's words (the 12-23 nightly)


def make_pending_trade_ids(lg, team_keys: dict, refused: list = None) -> Callable:
    """TR2: () -> [Yahoo's pending trade ids], through the READ-ONLY API: each team's pending
    trades (yahoo-fantasy-api 2.12.3's Team.proposed_trades(), the read the cloud installs), each
    key "<game>.l.<league>.pt.<N>" giving N, the View Trade page's trid (see TRADE_PAGES: not
    verified against the live API; a key in any other shape RAISES, and the trade stops its two
    teams). Every team in team_keys is asked; the ids come back once each, in order.
    YAHOO ANSWERS ONLY FOR THE SIGNED-IN MANAGER'S OWN TEAM, the commissioner included (12-23): a
    team refused with NOT_HIS_TEAM is skipped and its key put in `refused` (when given), so a trade
    between two such teams is never seen here. Every team refused, or any other error, RAISES."""
    def ids() -> list:
        out, no = set(), []
        for key in sorted(set(team_keys.values())):
            try:
                got = lg.to_team(key).proposed_trades() or []
            except Exception as e:                       # noqa: BLE001 -- only Yahoo's one refusal is taken
                if NOT_HIS_TEAM not in str(e):
                    raise
                no.append(key)
                continue
            for t in got:
                k = str((t or {}).get("transaction_key") or "")
                mm = PENDING_TRADE_KEY_RE.match(k)
                if not mm:
                    raise ValueError(f"a pending trade whose key isn't <game>.l.<league>.pt.<N>: {k!r}")
                out.add(mm.group("id"))
        if no and len(no) == len(set(team_keys.values())):
            raise ValueError("Yahoo shows this sign-in no team's pending trades")
        if refused is not None:
            refused[:] = no
        return sorted(out, key=int)
    return ids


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
    # TR1, only when the trade phase ran (not in to_dict otherwise: the result is as before)
    trades: list = field(default_factory=list)      # {"entry", "status", "reason"[, "pending_id"]} per trade
    approved: list = field(default_factory=list)    # ledger entry ids approved AND confirmed
    pending: list = field(default_factory=list)     # Yahoo's pending trades matched to no entry, in words
    # C1: a claim whose drop was made and whose add wasn't: {"team", "entry", "dropped", "adds", "reason"}
    # each (not in to_dict when there is none)
    short: list = field(default_factory=list)

    def by_status(self, status: str) -> list:
        return [x for x in self.lines if x.status == status]

    def to_dict(self) -> dict:
        d = {"mode": self.mode, "session_expired": self.session_expired,
             "aborted": self.aborted, "lines": [x.to_dict() for x in self.lines]}
        if self.trades or self.approved or self.pending:
            d.update(trades=list(self.trades), approved=list(self.approved), pending=list(self.pending))
        if self.short:
            d["short"] = [dict(x) for x in self.short]
        return d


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


def _ids_of(roster: dict, names) -> Optional[set]:
    """The Yahoo ids of these roster names, when read_roster gave ids ({"ids": {name: id}})."""
    ids = roster.get("ids")
    if not isinstance(ids, dict):
        return None
    return {str(ids[n]) for n in names if ids.get(n) is not None}


def _present(player: str, player_id, names, roster: dict) -> bool:
    """Is the player among these roster names? By his Yahoo id when both the line and the
    roster read carry ids (the API's ids are Yahoo's own), else by name (PlayerIndex)."""
    got = _ids_of(roster, names)
    if player_id is not None and got is not None:
        return str(player_id) in got
    return _on(player, names)


def shows_done(phase: str, player: str, roster: dict, player_id=None, other: str = None,
               other_id=None) -> bool:
    """Does Yahoo's roster (through the read-only API) already show this line done? A swap
    (TR2): `player` in an IL slot, and `other` on the team out of it."""
    on_team = _present(player, player_id, roster["players"], roster)
    in_il = _present(player, player_id, roster["il"], roster)
    action = BOT_ACTION_FOR_PHASE[phase]
    if action == "il_swap":
        return in_il and _present(other, other_id, roster["players"], roster) \
            and not _present(other, other_id, roster["il"], roster)
    if action == "il_place":
        return in_il
    if action == "drop":
        return not on_team
    if action == "add":
        return on_team
    return on_team and not in_il                       # il_activate


def _id_mismatch(player: str, roster: dict, player_id) -> str:
    """The name and the id must name the same player on Yahoo's roster: the reason when
    the roster read has the name under another id, or ""."""
    ids = roster.get("ids") if isinstance(roster.get("ids"), dict) else None
    if player_id is None or ids is None:
        return ""
    named = _index(roster["players"]).canonical(player)
    if named is not None and ids.get(named) is not None and str(ids[named]) != str(player_id):
        return (f"Yahoo's roster has {player} as id {ids[named]}, but the bot's id for him is "
                f"{player_id} (PLAYERLIST): a person checks which player is meant")
    return ""


def _cannot_start(phase: str, player: str, roster: dict, player_id=None, other: str = None,
                  other_id=None) -> str:
    """A line not done that cannot be applied as written: the reason, or ""."""
    action = BOT_ACTION_FOR_PHASE[phase]
    if action == "il_swap":                            # TR2: both on the team, the one brought up in IL
        if not _present(player, player_id, roster["players"], roster):
            return f"{player} is not on the team's roster in Yahoo"
        if not _present(other, other_id, roster["il"], roster):
            return f"{other} is not in the team's IL slot in Yahoo"
        return ""
    if action in ("il_place", "il_activate") \
            and not _present(player, player_id, roster["players"], roster):
        return f"{player} is not on the team's roster in Yahoo"
    return ""


def check_lines(lines: list) -> list:
    """The checklist's lines, in its order (by n). Each team's lines must follow the
    checklist's phase order (IL placements -> drops -> adds -> activations), but for a line
    that waited for another ("after": the lines it depends on, all before it; "late", the
    checklist's own mark); a list out of that order RAISES (the bot never reorders a team's moves)."""
    need = ("n", "phase", "team", "player")
    for x in lines:
        if not isinstance(x, dict) or any(k not in x for k in need):
            raise ValueError(f"a checklist line needs {need}: {x!r}")
        if x["phase"] not in CHECKLIST_PHASE_ORDER:
            raise ValueError(f"line {x['n']}: unknown phase {x['phase']!r}")
    ns = [x["n"] for x in lines]
    if len(set(ns)) != len(ns):
        raise ValueError("two checklist lines share a number")
    by_n = {x["n"]: x for x in lines}
    for x in lines:                                  # G3c: a backup follows its own queued add
        bf = x.get("backup_for")
        if bf is None:
            continue
        p = by_n.get(bf)
        if x["phase"] != "add" or p is None or p["phase"] != "add" or p["team"] != x["team"] \
                or p.get("queue") is None or p.get("queue") != x.get("queue") or not bf < x["n"] \
                or p.get("backup_for") is not None:
            raise ValueError(f"line {x['n']}: a backup must be an add following its own queued add "
                             f"(backup_for {bf!r})")
    for x in lines:                                  # TR2: a swap names the player brought up
        if x["phase"] == "il_swap" and not x.get("other"):
            raise ValueError(f"line {x['n']}: an IL swap names the player brought up from IL (other)")
    for x in lines:                                  # C1, C9: it depends on lines before it
        if any(d not in by_n or not d < x["n"] for d in x.get("after") or []):
            raise ValueError(f"line {x['n']}: it depends on lines {x['after']!r}, which must all come before it")
    out = sorted(lines, key=lambda x: x["n"])
    last, last_u, rest = {}, {}, set()
    for x in out:
        if x.get("unblock"):                         # TR2: a blocked team's clearing lines, first
            if x["phase"] not in UNBLOCK_PHASE_ORDER or x["team"] in rest:
                raise ValueError(f"line {x['n']} ({x['team']}: {x['phase']}): an unblock line is a drop, "
                                 "an activation or a swap, before every other line of its team")
            i = UNBLOCK_PHASE_ORDER.index(x["phase"])
            if i < last_u.get(x["team"], -1):
                raise ValueError(f"line {x['n']} ({x['team']}): a team's unblock lines run its drops, then "
                                 "the activation or swap")
            last_u[x["team"]] = i
            continue
        rest.add(x["team"])
        i = CHECKLIST_PHASE_ORDER.index(x["phase"])
        if i < last.get(x["team"], -1) and not (x.get("after") or x.get("late")):      # it waited
            raise ValueError(f"line {x['n']} ({x['team']}: {x['phase']}) comes after a later phase: "
                             "a team's lines run IL placements -> drops -> adds -> activations")
        last[x["team"]] = i
    return out


def il_slots_invalid(roster: dict, eligible_tags) -> str:
    """TR2: "" when every player in the roster read's IL slots carries an IL-eligible tag (rule 2,
    move_ledger.tag_il_eligible, the one definition), else what's wrong. The read must carry the
    tags (make_read_roster's "tags"); without them the slots can't be confirmed."""
    from .move_ledger import tag_il_eligible
    tags = roster.get("tags")
    if not isinstance(tags, dict):
        return "the roster read carries no tags, so the IL slots can't be confirmed"
    bad = [f"{n} ({tags.get(n) or 'no tag'})" for n in roster["il"] if not tag_il_eligible(tags.get(n), eligible_tags)]
    return "" if not bad else "still in an IL slot without an IL-eligible tag: " + ", ".join(bad)


def apply_lines(lines: list, mode: str, read_roster: Callable, driver: Optional[YahooBot], *,
                sleep: Callable = None, confirm_reads: int = CONFIRM_READS,
                confirm_wait_s: float = CONFIRM_WAIT_S, trades: Optional[TradeContext] = None,
                il_eligible_tags=None, started: Optional[Callable] = None) -> ApplyResult:
    """Apply validated checklist lines (modules/move_ledger.checklist's "lines") in the
    checklist's order.

    read_roster(team) -> {"players": [...], "il": [...]} (and "ids": {name: Yahoo id},
    make_read_roster's): the team's roster through the READ-ONLY API
    (check_rosters.live_rosters' shape). driver: an open YahooBot whose mode equals
    `mode` (None when mode is "off"). A line's "player_id" (resolve_player_ids) goes to
    the driver's action. sleep: the wait between confirmation reads; by default the
    driver's own (page.wait_for_timeout: the browser keeps turning), never time.sleep.

    Per line: re-read the roster and skip a line already done; otherwise open the
    team's Edit Rosters page and make the move (dry_run: walk to the submit and stop);
    in "on", confirm it through the API. At the first surprise that team stops: the
    line is `stopped` with the reason, the team's later lines `not_reached`. A line that
    may have gone through is re-read and reported, never submitted again. A lost
    session (or a run-level refusal) stops every remaining line.

    G3c, the commissioner's queued window moves (a line with "queue": n). A queued add
    that loses the race BEFORE any submit (LostRace: he isn't in Add Player's list) is
    `stopped` and the team goes on (a lost race is the queue's expected outcome, rule 8);
    its backup line ("backup_for": that line's n) then runs in its place. A backup runs
    ONLY then: when its add was made, skipped as done, walked (dry_run) or may have gone
    through, the backup is `backup_unused`; when its add was not reached, neither is it.
    Never both, and nothing is retried.

    G3d (Nick, 12-08: "check the add before the drop"). Before the bot makes a QUEUED DROP
    (a drop line with "queue": n, not yet in Yahoo), it checks on Yahoo's Add Player page
    (YahooBot.available, read-only) that the queued move's add, or else its backup, can
    still be added (or is already on his roster). If one can, the drop goes ahead and its
    line says which. If neither can, the drop is NOT made: the line is `stopped` with
    "both adds gone before the drop: the drop wasn't made" ("its add" when there is no
    backup), the queued add lines are `stopped` without being tried again, and the rest of
    his team goes on. A page surprise during the check stops his team (as an action's
    would). dry_run walks the check like any page and reports it.

    TR1, the trade phase (trades: a TradeContext; None, or approve_trades "off", is G3a's
    behaviour: a trade line stops its team for a person). At a trade entry's FIRST line, in
    the checklist's order (after IL placements and drops, before adds): both teams still
    going, not after the deadline, the players' ids known; the API shows the trade already
    (approved by hand) -> every line of it `skipped_already`, the teams go on; part of it ->
    both teams stop. Else the commissioner's pending trades are read (once a run, read-only)
    and the ONE that matches the entry exactly (match_pending) is approved: in the trade
    phase's dry run, walked to the approve and not pressed, and both teams stop (a person
    approves); in "on", pressed once, then confirmed through the API (both rosters) -> every
    line of it `applied`, the teams go on, and its entry id joins res.approved (bot_apply
    records it in config/TRADES.json); not confirmed -> both teams stop, never pressed
    again. Anything that doesn't match stays pending in Yahoo and stops both teams with the
    reason. The trade pages unset (TRADE_PAGES, the recon) stop the two teams, never
    the run. At the end the pending trades no entry matched are listed (res.pending).

    TR2 (12-21), a team blocked by a healthy player in its IL slot (rule 3). Its own lines that
    clear the slot come first, marked "unblock" (move_ledger.checklist): its drops, then the
    activation or the swap (an "il_swap" line the bot now makes itself: one Edit Roster save).
    Before that team's next line, the bot confirms through the API that every player in its IL
    slots carries an IL-eligible tag (il_slots_invalid, il_eligible_tags: the config's; the read
    re-tried like a confirmation). Not valid: the team stops there, and the rest of its lines are
    a person's. dry_run walks the lines and notes where the check would run.

    FX2 (12-23; BUG_HUNT_C). AN ENTRY THAT CAN'T BE MADE IS LEFT ALONE, WHOLE (C1): none of its lines
    are tried, its drop above all, each is `stopped` with the reason, and the rest of the team goes on:
      - a line it depends on ("after") wasn't made: the drop that frees the player it adds;
      - before the drop of a CHAT CLAIM, as before a queued one (G3d), its add is checked on Yahoo's
        Add Player page. A blocked team's clearing drop ("unblock") is checked against every team's
        roster through the API instead: his slots aren't valid yet, so that page may not list anyone;
      - a player of it has no single Yahoo id on file ("no_id", resolve_player_ids; C20). A queued
        add without one gives way to its backup;
      - it drops a player whose game has started (C11; `started`: name -> his tip, or None): "tomorrow".
    If the add fails after the drop all the same, the team stops (as any surprise) and res.short says
    who was dropped for nobody, for the top of the issue."""
    check_mode(mode)
    lines = check_lines(lines)
    res = ApplyResult(mode=mode, lines=[])
    by_n = {}                        # G3c: n -> its LineResult (a backup reads its add's)

    def line(x, status, reason="", shots=()):
        r = LineResult(int(x["n"]), x["team"], x["phase"], x["player"], x.get("entry"), status,
                       reason, list(shots))
        res.lines.append(r)
        by_n[int(x["n"])] = r
        return r

    if mode == "off":
        for x in lines:
            line(x, NOT_REACHED, "roster_moves.auto_apply is off: a person applies the checklist")
        return res
    if driver is None or not driver.is_open:
        raise BotError("apply_lines needs an open YahooBot for mode " + repr(mode))
    if driver.mode != mode:
        raise ValueError(f"the driver is in {driver.mode!r} mode, the run in {mode!r}")
    pause = sleep if sleep is not None else driver.wait
    unblock_last = {}                # TR2: team -> its last "unblock" line's n
    for y in lines:
        if y.get("unblock"):
            unblock_last[y["team"]] = max(unblock_last.get(y["team"], 0), int(y["n"]))
    if unblock_last and il_eligible_tags is None:
        raise ValueError("apply_lines: a checklist with unblock lines needs il_eligible_tags "
                         "(roster_moves.il_eligible_tags; TR2)")
    il_checked = set()               # TR2: teams whose IL slots were checked after their unblock lines

    stopped_teams = {}               # team -> "team stopped at line n: reason"
    run_stop = ""                    # every remaining line, any team
    lost = set()                     # G3c: queued adds lost before any submit (their backups run)
    has_backup = {int(x["backup_for"]) for x in lines if x.get("backup_for") is not None}
    unfreed = []                     # players whose drop was not applied (a later add of them waits)
    dry_dropped = {}                 # dry_run: player -> the line whose drop was only walked
    gone = {}                        # G3d: queue n -> the drop line whose add-before-drop check found both gone
    checked = {}                     # G3d: drop line n -> (what the check found, its screenshots)
    drop_lines = [y for y in lines if y["phase"] in DROP_PHASES]
    trade_done = {}                  # TR1: entry id -> {"status", "reason"} once approved or seen done
    pend_cache = None                # TR1: Yahoo's pending trades, read once (again after an approval)
    found_cache = None               # TF1 B: the ones only My Team shows, looked for when an entry has no match
    matched_ids = set()              # TR1: the pending trades an entry matched exactly

    held = {}                        # FX2: group -> why the rest of its lines aren't tried

    def group(y):
        """The lines made together or not at all: a chat entry's, a queued move's, of one team."""
        if y.get("queue") is not None:
            return ("Q", y["queue"], y["team"])
        return ("entry", y["entry"], y["team"]) if y.get("entry") is not None else ("line", int(y["n"]))

    members = {}
    for y in lines:
        members.setdefault(group(y), []).append(y)

    def rosters_with(name, name_id, but):
        """C1: the other team whose roster has him now, through the API, or None. Raises when a read fails."""
        for m_ in sorted(driver.allow.team_keys):
            if m_ != but:
                r_ = _roster(read_roster, m_)
                if _present(name, name_id, r_["players"], r_):
                    return m_
        return None

    def dropped_by_other(name, team_):
        """G3d: another team's drop line of this player in tonight's checklist, or None. A
        queued add may rely on a chat drop (rule 11: that player is in the pool; G3c)."""
        return next((y for y in drop_lines if y["team"] != team_ and _on(name, [y["player"]])), None)

    for x in lines:
        team, phase, player, n = x["team"], x["phase"], x["player"], int(x["n"])
        pid = x.get("player_id")
        if run_stop:
            line(x, NOT_REACHED, run_stop)
            if phase in DROP_PHASES:
                unfreed.append(player)
            continue
        if team in stopped_teams:
            line(x, NOT_REACHED, stopped_teams[team])
            if phase in DROP_PHASES:
                unfreed.append(player)
            continue

        def stop_team(reason, shots=()):
            line(x, STOPPED, reason, shots)
            stopped_teams[team] = f"{team} stopped at line {n}: {reason}"
            if phase in DROP_PHASES:
                unfreed.append(player)
            log.warning("line %d stopped (%s): %s", n, team, reason)

        def leave(reason, shots=()):
            """FX2: this entry can't be made: none of it is tried, and the team goes on."""
            line(x, STOPPED, reason, shots)
            held[group(x)] = f"not tried: {reason} (line {n}, the same move)"
            if phase in DROP_PHASES:
                unfreed.append(player)
            log.warning("line %d not made (%s): %s", n, team, reason)

        # TR2: after a blocked team's clearing lines, its IL slots must be valid before anything else
        if team in unblock_last and team not in il_checked and not x.get("unblock"):
            il_checked.add(team)
            ub = by_n.get(unblock_last[team])
            if mode == "dry_run":
                if ub is not None:
                    ub.reason += (("; " if ub.reason else "") + f"dry run: here the bot would confirm through the "
                                  f"API that {team}'s IL slots are valid, before his other lines")
            else:
                bad, read_error = "", ""
                for i in range(max(1, int(confirm_reads))):
                    if i:
                        pause(confirm_wait_s)
                    try:
                        bad, read_error = il_slots_invalid(_roster(read_roster, team), il_eligible_tags), ""
                    except Exception as e:
                        bad, read_error = "unread", type(e).__name__
                        continue
                    if not bad:
                        break
                if bad:
                    stop_team(f"after the lines that clear {team}'s IL slot (to line {unblock_last[team]}), "
                              + (f"the roster could not be read through the API ({read_error})" if read_error
                                 else f"Yahoo's API shows {bad}")
                              + ": Yahoo allows no other move, so the rest of his lines are a person's")
                    continue
                if ub is not None:
                    ub.reason += ("; " if ub.reason else "") + "then: his IL slots are valid (API)"

        if group(x) in held:                             # FX2
            line(x, STOPPED, held[group(x)])
            if phase in DROP_PHASES:
                unfreed.append(player)
            continue
        if x.get("queue") is None:                       # FX2: what this line needs first (C1, C9)
            late = [by_n[d] for d in x.get("after") or [] if by_n[d].status not in (APPLIED, SKIPPED, DRY_RUN)]
            if late:
                leave(f"line {late[0].n} wasn't made ({late[0].team}: {late[0].phase.replace('_', ' ')} "
                      f"{late[0].player}), and this move depends on it")
                continue
        lacks = next((y for y in members[group(x)] if y.get("no_id")
                      and not (y.get("queue") is not None and y["phase"] == "add")), None)
        if lacks is not None and phase in BOT_ACTION_FOR_PHASE:              # C20
            leave(f"{lacks['no_id']}: a person makes this move")
            continue
        if phase == "add" and x.get("queue") is not None and x["queue"] in gone:   # G3d
            line(x, STOPPED, f"gone before the queued drop (line {gone[x['queue']]}): not tried again; "
                             "the drop wasn't made")
            continue
        bf = x.get("backup_for")
        if bf is not None and int(bf) not in lost:   # G3c: only in place of a lost queued add
            p = by_n.get(int(bf))
            ps = p.status if p is not None else NOT_REACHED
            if ps == NOT_REACHED:
                line(x, NOT_REACHED, f"its add (line {bf}) was not reached")
            else:
                line(x, UNUSED, f"not needed: line {bf}'s add was "
                                + {APPLIED: "made", SKIPPED: "already in Yahoo",
                                   DRY_RUN: "walked to the submit (dry run)"}.get(ps, "not lost before a submit"))
            continue
        if x.get("no_id") and phase == "add":            # C20: a queued add with no id: its backup, if any
            lost.add(n)
            line(x, STOPPED, x["no_id"] + ("; its backup runs in its place" if n in has_backup else ""))
            continue
        if phase == "trade" and trades is not None:      # TR1: the bot approves the trade
            eid = x.get("entry")
            done = trade_done.get(eid)
            if done is not None:                         # a later line of a trade already settled
                line(x, done["status"], done["reason"])
                continue
            ent = trades.entries.get(eid)
            if ent is None:
                stop_team(f"trade entry {eid} isn't in the move ledger: a person applies this line")
                continue
            mgrs = [s["manager"] for s in ent["parsed"]["sides"]]
            other_m = mgrs[1] if mgrs[0] == team else mgrs[0]

            def stop_trade(reason, shots=(), _o=other_m, _eid=eid):
                stop_team(reason, shots)
                if _o not in stopped_teams:
                    stopped_teams[_o] = f"{_o} stopped at line {n} (the trade with {team}): {reason}"
                res.trades.append({"entry": _eid, "status": STOPPED, "reason": reason})

            if other_m in stopped_teams:
                stop_trade(f"the trade's other side stopped first ({stopped_teams[other_m]}): it isn't approved")
                continue
            agreed = date.fromisoformat(str(ent["claimed_at"])[:10])      # C2: the day it was agreed, not the window
            if agreed > trades.deadline:
                stop_trade(f"agreed {agreed}, after the trade deadline ({trades.deadline}): the bot approves no trade "
                           "agreed after it (rule 13)")
                continue
            exp, why = expected_trade(ent, driver.allow.team_keys, trades)
            if exp is None:
                stop_trade(f"not approved: {why}")
                continue
            try:
                rs = {k: _roster(read_roster, m) for k, m in exp["teams"].items()}
            except Exception as e:
                stop_trade(f"the rosters could not be read through the API ({type(e).__name__})")
                continue
            seen = trade_shows(exp, rs)
            if seen == "all":
                why = "Yahoo already shows the trade (approved by hand)"
                line(x, SKIPPED, why)
                trade_done[eid] = {"status": SKIPPED, "reason": why}
                res.trades.append({"entry": eid, "status": SKIPPED, "reason": why})
                continue
            if seen == "part":
                stop_trade("Yahoo shows part of the trade already: a person checks it")
                continue
            tipped = next((n_ for s_ in ent["parsed"]["sides"] for n_ in list(s_["gets"]) + list(s_.get("drops") or [])
                           if started is not None and started(n_) is not None), None)
            if tipped is not None:                       # C11: Yahoo's own rule for a trade
                stop_trade(TRADE_STARTED_TEXT.format(n=tipped))
                continue
            tids = None                                  # TR2: Yahoo's pending trade ids (the API's)
            if pend_cache is None and trades.trade_ids is not None:
                try:
                    tids = list(trades.trade_ids())
                except Exception as e:
                    stop_trade(f"not approved: Yahoo's pending trades couldn't be listed through the read-only API "
                               f"({type(e).__name__}: {e})")
                    continue
            submits_before = driver.submits
            outcome, failure, match, mwhy = None, None, None, ""
            try:
                if pend_cache is None:
                    pend_cache = driver.pending_trades(tids)
                match, mwhy = match_pending(exp, pend_cache)
                if match is None:                    # TF1 B: a trade the API can't list (not Nick's)
                    try:
                        if found_cache is None:
                            found_cache = driver.find_trades({p.trade_id for p in pend_cache})
                        match, mwhy = match_pending(exp, pend_cache + shown_found(exp, found_cache))
                    except PageMismatch as e:        # these two teams, never the run
                        mwhy += f"; My Team couldn't be read for more ({e})"
                if match is None and driver.unread_trades:       # C19
                    mwhy += "; " + "; ".join(f"pending trade {i_} couldn't be read ({w_})"
                                             for i_, w_ in sorted(driver.unread_trades.items()))
                if match is not None:
                    matched_ids.add(match.trade_id)
                    outcome = driver.approve_trade(match)
            except BotSessionExpired as e:
                failure = e
                res.session_expired = FRESH_SIGNIN_TEXT
                run_stop = "the bot's session ran out: " + FRESH_SIGNIN_TEXT
            except BotNotConfigured as e:            # the trade pages: these two teams, never the run
                failure = e
            except (NotAllowed, SubmitRefused) as e:
                failure = e
                run_stop = f"run stopped: {type(e).__name__}: {e}"
                res.aborted = run_stop
            except BotError as e:
                failure = e
            except Exception as e:                   # a bug: stop everything, loudly
                failure = e
                run_stop = f"run stopped: unexpected {type(e).__name__}"
                res.aborted = run_stop
            may_have_gone = driver.submits > submits_before
            shots = list(outcome.screenshots) if outcome else []
            if failure is None and match is None:
                stop_trade(f"not approved: {mwhy}")
                continue
            if failure is not None and not may_have_gone:
                stop_trade(f"not approved: {failure}" if isinstance(failure, BotNotConfigured)
                           else f"not approved: {type(failure).__name__}: {failure}", shots)
                continue
            if failure is None and not outcome.submitted:  # the trade phase's dry run
                stop_trade(f"dry run: Yahoo's pending trade {match.trade_id} matches entry {eid}; the approve was "
                           "walked, not pressed: a person approves it in Yahoo", shots)
                continue
            pend_cache = found_cache = None          # the page has changed: read again if needed
            confirmed, read_error = False, ""
            for i in range(max(1, int(confirm_reads))):
                if i:
                    pause(confirm_wait_s)
                try:
                    if trade_shows(exp, {k: _roster(read_roster, m) for k, m in exp["teams"].items()}) == "all":
                        confirmed = True
                        break
                except Exception as e:
                    read_error = type(e).__name__
            note = outcome.note if outcome else ""
            if confirmed:
                why = (f"the trade (entry {eid}) approved and confirmed through the API"
                       + (f" ({note})" if note else "")
                       + (f", after {type(failure).__name__}: {failure}" if failure else ""))
                line(x, APPLIED, why, shots)
                trade_done[eid] = {"status": APPLIED, "reason": f"the trade (entry {eid}) approved at line {n}; "
                                                                "confirmed through the API"}
                res.approved.append(eid)
                res.trades.append({"entry": eid, "status": APPLIED, "reason": why, "pending_id": match.trade_id})
                if failure is not None:              # it went through, but something was off: both stop
                    for m_ in mgrs:
                        stopped_teams.setdefault(m_, f"{m_} stopped after line {n}: {type(failure).__name__}")
                continue
            stop_trade("approved, but the API does not show the trade"
                       + (f" ({type(failure).__name__}: {failure})" if failure else "")
                       + (f"; {note}" if note else "")
                       + (f"; the last read failed ({read_error})" if read_error else "")
                       + ". Not pressed again: a person checks Yahoo", shots)
            continue
        if phase in PERSON_PHASES:
            stop_team(f"a person applies this line ({PERSON_PHASES[phase]})")
            continue
        if phase == "add" and unfreed and _on(player, unfreed):
            stop_team(f"{player} is still on the team that was to drop him (that drop was not "
                      "applied)")
            continue
        if mode == "dry_run" and phase == "add" and dry_dropped and _on(player, list(dry_dropped)):
            k = _index(list(dry_dropped)).canonical(player)
            line(x, DRY_RUN, f"not walked: {player} stays on the team that drops him at line "
                             f"{dry_dropped[k]} until that drop is made, and a dry run makes none")
            continue

        # --- before: the API's roster ------------------------------------------
        try:
            before = _roster(read_roster, team)
        except Exception as e:
            stop_team(f"the roster could not be read through the API ({type(e).__name__})")
            continue
        why = _id_mismatch(player, before, pid)
        if why:
            stop_team(why)
            continue
        oth, oth_id = x.get("other"), x.get("other_id")          # TR2: a swap's player brought up
        if shows_done(phase, player, before, pid, oth, oth_id):
            line(x, SKIPPED, "Yahoo already shows this move")
            continue
        why = _cannot_start(phase, player, before, pid, oth, oth_id)
        if why:
            stop_team(why)
            continue

        if phase in DROP_PHASES and started is not None and started(player) is not None:      # C11
            leave(STARTED_TEXT.format(n=player))
            continue

        # --- G3d, C1: a drop waits on its add (or backup) still being there: a queued move's, a chat claim's
        if phase in DROP_PHASES:
            chat = x.get("queue") is None
            qadds = [y for y in members[group(x)] if y["phase"] == "add"]
            if qadds:
                found, tried, pshots, fail = "", [], [], None
                for y in qadds:
                    ypid = y.get("player_id")
                    if shows_done("add", y["player"], before, ypid):
                        found = f"+{y['player']} is already on his roster"
                        break
                    if y.get("no_id"):                                   # C20 (a queued add)
                        tried.append(f"+{y['player']}: {y['no_id']}")
                        continue
                    od = dropped_by_other(y["player"], team)
                    if od is not None:
                        odr = by_n.get(int(od["n"]))
                        if odr is None and chat:         # C1: the checklist never writes them this way round
                            tried.append(f"+{y['player']}: {od['team']} drops him only later (line {od['n']})")
                            continue
                        if odr is None:
                            found = (f"+{y['player']} is dropped by {od['team']} at line {od['n']}, "
                                     "later tonight (rule 11)")
                            break
                        if odr.status == DRY_RUN:
                            found = (f"+{y['player']} is dropped by {od['team']} at line {od['n']} "
                                     "(walked: a dry run makes no drop)")
                            break
                        if odr.status not in (APPLIED, SKIPPED):
                            tried.append(f"+{y['player']}: {od['team']}'s drop of him (line {od['n']}) "
                                         "wasn't made")
                            continue
                    if chat and x.get("unblock"):        # C1: his slots aren't valid yet: ask the API, not the page
                        try:
                            has = rosters_with(y["player"], ypid, team)
                        except Exception as e:
                            fail = BotError(f"the teams' rosters could not be read through the API ({type(e).__name__})")
                            break
                        if has is None:
                            found = f"+{y['player']} is on no other team's roster (API)"
                            break
                        tried.append(f"+{y['player']}: he is on {has}'s roster")
                        continue
                    try:
                        driver.edit_rosters(team)
                        ok, ywhy, ys = driver.available(y["player"], ypid)
                    except BotSessionExpired as e:
                        fail = e
                        res.session_expired = FRESH_SIGNIN_TEXT
                        run_stop = "the bot's session ran out: " + FRESH_SIGNIN_TEXT
                        break
                    except (BotNotConfigured, NotAllowed, SubmitRefused) as e:
                        fail = e
                        run_stop = f"run stopped: {type(e).__name__}: {e}"
                        res.aborted = run_stop
                        break
                    except BotError as e:
                        fail = e
                        break
                    except Exception as e:           # a bug: stop everything, loudly
                        fail = e
                        run_stop = f"run stopped: unexpected {type(e).__name__}"
                        res.aborted = run_stop
                        break
                    pshots += ys
                    if ok:
                        found = f"+{y['player']} is still available"
                        break
                    tried.append(f"+{y['player']}: {ywhy}")
                if fail is not None:
                    stop_team(f"the add-before-drop check could not be made, so the drop wasn't: "
                              f"{type(fail).__name__}: {fail}", pshots)
                    continue
                if not found and chat:                   # C1: the claim can't be made: nobody is dropped for it
                    leave("its add can't be made, so nobody was dropped for it (" + "; ".join(tried) + ")", pshots)
                    continue
                if not found:
                    words = "both adds" if len(qadds) > 1 else "its add"
                    line(x, STOPPED, f"{words} gone before the drop: the drop wasn't made ("
                                     + "; ".join(tried) + ")", pshots)
                    unfreed.append(player)
                    gone[x["queue"]] = n
                    log.warning("line %d: a queued drop not made: its adds are gone (%s)", n, team)
                    continue
                checked[n] = (found, pshots)

        # --- the move -----------------------------------------------------------
        submits_before = driver.submits
        outcome, failure = None, None
        try:
            driver.edit_rosters(team)
            if phase == "il_swap":                   # TR2: one Edit Roster save of both players
                outcome = driver.il_swap(player, pid, oth, oth_id)
            else:
                outcome = getattr(driver, BOT_ACTION_FOR_PHASE[phase])(player, pid)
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

        if isinstance(failure, LostRace) and not may_have_gone and x.get("queue") is not None:
            lost.add(n)                              # G3c: the team goes on; the backup (if any) runs
            tail = ("; its backup runs in its place" if n in has_backup
                    else "; it was the backup, so neither add was made" if x.get("backup_for") is not None
                    else "; no backup was queued")
            line(x, STOPPED, f"a lost race: {failure}{tail}", shots)
            log.warning("line %d: a queued add lost the race (%s)", n, team)
            continue

        if mode == "dry_run":
            if failure is None:
                line(x, DRY_RUN, "walked to the submit; nothing submitted", shots)
                if phase in DROP_PHASES:
                    dry_dropped[player] = n
            else:
                stop_team(f"{type(failure).__name__}: {failure}", shots)
            continue

        if failure is not None and not may_have_gone:
            stop_team(f"{type(failure).__name__}: {failure}", shots)
            continue

        # --- after: confirm through the API (reads only; never a second submit) ----
        confirmed, read_error = False, ""
        note = outcome.note if outcome else ""
        for i in range(max(1, int(confirm_reads))):
            if i:
                pause(confirm_wait_s)
            try:
                if shows_done(phase, player, _roster(read_roster, team), pid, oth, oth_id):
                    confirmed = True
                    break
            except Exception as e:
                read_error = type(e).__name__
        if confirmed and failure is None:
            line(x, APPLIED, "confirmed through the API" + (f" ({note})" if note else ""), shots)
            continue
        if confirmed:                                # it went through, but something was off
            line(x, APPLIED, f"confirmed through the API after {type(failure).__name__}: {failure}",
                 shots)
            stopped_teams[team] = f"{team} stopped after line {n}: {type(failure).__name__}"
            continue
        reason = ("submitted, but the API does not show the move"
                  + (f" ({type(failure).__name__}: {failure})" if failure else "")
                  + (f"; {note}" if note else "")
                  + (f"; the last read failed ({read_error})" if read_error else "")
                  + ". Not resubmitted: a person checks Yahoo")
        stop_team(reason, shots)
    if trades is not None and not run_stop and driver.trade_mode != "off":   # TR1: what else is pending
        names = {k: m for m, k in driver.allow.team_keys.items()}
        try:
            if pend_cache is None and driver.pages.trades_ready():
                pend_cache = driver.pending_trades(trades.trade_ids() if trades.trade_ids is not None else None)
        except Exception as e:                       # a list for the issue: never a line's outcome
            res.pending.append(f"Yahoo's pending trades couldn't be read at the end ({type(e).__name__})")
        for i_, w_ in sorted(driver.unread_trades.items()):      # C19
            res.pending.append(f"pending trade {i_} couldn't be read ({w_}): a person looks at it in Yahoo")
        for p in pend_cache or []:
            if p.trade_id not in matched_ids:
                res.pending.append(f"pending in Yahoo, matched to no entry: {_say(p, names)}")
        more = [p for p in found_cache or [] if p.allowable and p.trade_id not in matched_ids]
        if more:                                     # TF1 B: how many, never what
            res.pending.append(f"{len(more)} more accepted trade(s) on My Team in Yahoo, matched to no entry")
    for n_, (found, pshots) in checked.items():      # G3d: what the add-before-drop check found
        r = by_n.get(n_)
        if r is not None:
            r.reason = (f"{r.reason}; " if r.reason else "") + f"checked first: {found}"
            r.screenshots = list(pshots) + list(r.screenshots)
    if mode == "on":                                 # C1: dropped, and nobody added in his place
        for g in members.values():
            rs = [(y, by_n[int(y["n"])]) for y in g]
            out_ = [r for y, r in rs if y["phase"] in DROP_PHASES and (
                r.status == APPLIED or (r.status == SKIPPED and y["phase"] != "drop_after_join"))]
            adds = [r for y, r in rs if y["phase"] == "add"]
            if out_ and adds and not any(r.status in (APPLIED, SKIPPED) for r in adds):
                res.short.append({"team": out_[0].team, "entry": out_[0].entry, "dropped": out_[0].player,
                                  "adds": [r.player for r in adds], "reason": adds[-1].reason})
    return res


def short_text(x: dict) -> str:
    """C1: one claim whose drop was made and whose add wasn't, in words."""
    return (f"{x['team']} is a player short: {x['dropped']} was dropped, and "
            + " or ".join(x["adds"]) + f" was not added ({x['reason']})")


def format_result(res: ApplyResult) -> list:
    """The result in words, a line each (for the run's log and G3b's issue)."""
    out = [f"Bot ({res.mode}):"]
    if res.session_expired:
        out.append("  " + res.session_expired)
    if res.aborted:
        out.append("  " + res.aborted)
    out += ["  A PLAYER SHORT: " + short_text(x) for x in res.short]
    for x in res.lines:
        out.append(f"  {x.n:2d}. [{x.status}] {x.team}: {x.phase} {x.player}"
                   + (f" -- {x.reason}" if x.reason else ""))
    for t in res.trades:                             # TR1
        out.append(f"  trade entry {t['entry']}: [{t['status']}] {t['reason']}")
    for p in res.pending:
        out.append(f"  {p}")
    return out


# =============================================================================
# the wiring's inputs (G3b): player ids, the roster read, the team keys
# =============================================================================

def resolve_player_ids(lines: list, pairs) -> list:
    """The checklist's lines, each line the bot applies given its "player_id".

    pairs: every (name, Yahoo id) on file, move_ledger.yahoo_id_pairs (PLAYERLIST's
    yahoo_id, then the transaction log's player keys), duplicates kept. A name is
    matched as the engine matches names (PlayerIndex: exact, accents and punctuation,
    then a suffix or an initial only when it lands on one player); every pair whose name
    is that player's counts. No id, or two different ids: the line gets "no_id", the reason,
    instead (nothing is guessed), and apply_lines makes none of that move; every other move
    goes on (C20, 12-23: it used to refuse the whole window). Lines a person applies (trades,
    stashes) need no id."""
    # One PlayerIndex key per normalised spelling (nba_seasons_bbref's pattern):
    # every pair whose name spells alike lands under one key, so two ids for one
    # name stay together and come back ambiguous. The match itself is PlayerIndex's.
    # (_id_index: the one builder; TR1's resolve_trade_ids reads it too.)
    index = _id_index(pairs)
    out = []
    for x in lines:
        x, problems = dict(x), []
        if x.get("phase") in BOT_ACTION_FOR_PHASE:
            for key, idkey in (("player", "player_id"), ("other", "other_id")):   # TR2: a swap's two
                if key == "other" and x.get("phase") != "il_swap":
                    continue
                name = x.get(key)
                ids = index.get(name) if name else None
                if not ids:
                    problems.append(f"{name} has no Yahoo id on file (PLAYERLIST, the transaction log)")
                elif len(ids) > 1:
                    problems.append(f"{name} matches {len(ids)} Yahoo ids "
                                    f"({', '.join(sorted(ids))}): two players, one name")
                else:
                    x[idkey] = next(iter(ids))
        if problems:
            x["no_id"] = "; ".join(problems)
        out.append(x)
    return out


def make_read_roster(lg, team_keys: dict, *, strip=None, il_slots=None) -> Callable:
    """read_roster(team) through the READ-ONLY API: lg.to_team(key).roster() for one
    team (yahoo_fantasy_api's League), as check_rosters.live_rosters reads all four.
    Returns {"players": [names], "il": [names in an IL slot], "ids": {name: Yahoo id}, "tags":
    {name: his tag, fetch_injury_statuses.normalize_injury_status (HEALTHY for none)}}; names
    accent-stripped as the transaction sync spells them. A player with no id, or a team not in
    team_keys, raises. TR2: the tags confirm a blocked team's IL slots are valid (il_slots_invalid)."""
    from .fetch_injury_statuses import normalize_injury_status
    if strip is None:
        from .fetch_injury_statuses import strip_accents as strip
    if il_slots is None:
        from .data_loader import IL_SLOTS as il_slots
    slots = {str(s).upper() for s in il_slots}

    def read_roster(team: str) -> dict:
        if team not in team_keys:
            raise ValueError(f"{team!r} is not one of the league's teams")
        players, il, ids, tags = [], [], {}, {}
        for p in lg.to_team(team_keys[team]).roster():
            name = strip(p["name"])
            pid = p.get("player_id")
            if pid in (None, ""):
                raise ValueError(f"Yahoo's roster for {team} has a player with no id")
            players.append(name)
            ids[name] = str(int(pid))
            tags[name] = normalize_injury_status(p.get("status"))
            if str(p.get("selected_position", "")).upper() in slots:
                il.append(name)
        return {"players": players, "il": il, "ids": ids, "tags": tags}
    return read_roster


def team_keys_from(key_managers: dict, managers=None) -> dict:
    """{manager: team key}, from data_loader.team_key_managers() ({team key: manager})
    inverted. A manager with two keys, or (given managers) a missing one, raises."""
    out = {}
    for key, m in key_managers.items():
        team_fields(key)                              # a real team key, or it raises
        if m in out:
            raise ValueError(f"{m} has two team keys ({out[m]}, {key})")
        out[m] = key
    for m in managers or []:
        if m not in out:
            raise ValueError(f"no team key for {m} in RECORDS' team_name_history")
    if not out:
        raise ValueError("no team keys (RECORDS' team_name_history is empty for this season)")
    return out
