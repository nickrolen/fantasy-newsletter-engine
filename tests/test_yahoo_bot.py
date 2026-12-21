"""The Yahoo bot's framework (G3a, 2026-12-07; claude/HANDOFF_G3A_YAHOO_BOT_FRAMEWORK_2026-12-07.md,
claude/SELF_RUNNING_DESIGN.md s.6.5 and s.10 invariant 15).

No network, no Playwright: everything runs through the driver's page interface with a
recording fake page and a fake Yahoo (the rosters the read-only API would return). The
page table here is a FAKE (host fy.example, one page per team). G3b filled the real
BOT_PAGES from Nick's recon: tests/test_bot_pages.py runs it through the guard and
against fakes of the recon's three forms; G3a's placeholder refusals run here on
yb.placeholder_pages().

Pinned:
  - the allowlist: a URL outside it raises before it happens; a submit outside the four
    actions, or through another selector, raises; the browser's router aborts writes;
  - the apply loop: the checklist's order; skip-if-applied; stop-the-team on an
    unconfirmed line with the rest not_reached; never a second submit; dry_run submits
    nothing; off does nothing; a captcha or sign-in page stops the run with
    BotSessionExpired's text;
  - the unfilled table (placeholder_pages): every value raises BotNotConfigured naming
    bot_recon.py;
  - secrets: the session is never logged, printed, put in a result or a screenshot's
    folder; every log/print call in the bot's three files is checked.
"""
import ast
import copy
import json
import logging
import pickle
import re
from pathlib import Path

import pytest

from modules import yahoo_bot as yb

ROOT = Path(__file__).parent.parent

TEAM_KEYS = {"Nick": "478.l.16778.t.1", "Hayden": "478.l.16778.t.2",
             "Garrett": "478.l.16778.t.3", "Benton": "478.l.16778.t.4"}
TEAM_OF_ID = {"1": "Nick", "2": "Hayden", "3": "Garrett", "4": "Benton"}

FAKE_PAGES = {
    "allowed_url_patterns": [r"https://fy\.example/l/{league_id}/edit/{team_id}"],
    "landing_url_patterns": [],
    "write_url_patterns": [r"https://fy\.example/l/{league_id}/save"],
    "session_expired_url_patterns": [r"/challenge"],
    "session_expired_text": ["Verify it's you"],
    "actions": {a: {"page": "https://fy.example/l/{league_id}/edit/{team_id}",
                    "marker": "#team-{team_id}",
                    "steps": [{"do": "click", "selector": "#row-{player}"},
                              {"do": "select", "selector": "#pos-{team_id}", "value": a}],
                    "submit": f"#save-{a}-{{player}}"} for a in yb.ACTIONS},
}

SENTINEL = "SECRET-COOKIE-VALUE-7f3a"


def session(n=3):
    return yb.StorageState({"cookies": [{"name": f"c{i}", "value": SENTINEL, "domain": ".yahoo.com",
                                         "path": "/"} for i in range(n)], "origins": []})


class FakeYahoo:
    """The league's rosters (what the read-only API returns) and the website's effects."""

    def __init__(self, rosters):
        self.rosters = copy.deepcopy(rosters)
        self.reads = []

    def read_roster(self, team):
        self.reads.append(team)
        return copy.deepcopy(self.rosters[team])

    def apply(self, team, action, player):
        r = self.rosters[team]
        if action == "il_place":
            r["il"].append(player)
        elif action == "drop":
            r["players"].remove(player)
            if player in r["il"]:
                r["il"].remove(player)
        elif action == "add":
            r["players"].append(player)
        elif action == "il_activate":
            r["il"].remove(player)


class FakePage:
    """Records every navigation, step and submit. Knobs make Yahoo misbehave."""

    def __init__(self, yahoo, *, expire_after_goto=0, captcha_after_goto=0, no_effect=(),
                 raise_after_submit=(), raise_before_submit=(), raise_on_click=(),
                 missing_team_marker=False):
        self.yahoo = yahoo
        self.navigations, self.steps, self.submits, self.shots, self.blocked = [], [], [], [], []
        self._url = "about:blank"
        self._captcha = False
        self.expire_after_goto = expire_after_goto        # the Nth goto lands on the sign-in page
        self.captcha_after_goto = captcha_after_goto      # the Nth goto shows a captcha
        self.no_effect = set(no_effect)                   # (action, player): submit "works", nothing changes
        self.raise_after_submit = set(raise_after_submit) # applied, then the page errors
        self.raise_before_submit = set(raise_before_submit)
        self.raise_on_click = set(raise_on_click)        # a step's selector that isn't there
        self.missing_team_marker = missing_team_marker
        self.closed = False
        self.waits = []

    def goto(self, url):
        self.navigations.append(url)
        n = len(self.navigations)
        if n == self.expire_after_goto:
            self._url = "https://login.yahoo.com/?done=x"
        else:
            self._url = url
        self._captcha = n == self.captcha_after_goto

    def url(self):
        return self._url

    def _team(self):
        m = re.search(r"/edit/(\d+)$", self._url)
        return TEAM_OF_ID[m.group(1)] if m else None

    def has(self, selector):
        if selector == "#edit-rosters":
            return "/edit/" in self._url
        m = re.match(r"#team-(\d+)$", selector)
        if m:
            return not self.missing_team_marker and self._url.endswith("/edit/" + m.group(1))
        return True

    def has_text(self, text):
        return self._captcha and text == "Verify it's you"

    def click(self, selector):
        if selector in self.raise_on_click:
            raise RuntimeError("no such element")
        self.steps.append(("click", selector))

    def fill(self, selector, value):
        self.steps.append(("fill", selector, value))

    def select(self, selector, value):
        self.steps.append(("select", selector, value))

    def wait_for(self, selector):
        self.steps.append(("wait", selector))

    def tick(self, selector):
        self.steps.append(("tick", selector))

    def value_of(self, selector):
        return "1"

    def is_checked(self, selector):
        return True

    def count(self, selector):
        return 1

    def wait(self, ms):
        self.waits.append(ms)

    def submit(self, selector):
        m = re.match(r"#save-(il_place|drop|add|il_activate)-(.+)$", selector)
        action, player = m.group(1), m.group(2)
        if (action, player) in self.raise_before_submit:
            raise RuntimeError("button not found")
        self.submits.append(selector)
        if (action, player) not in self.no_effect:
            self.yahoo.apply(self._team(), action, player)
        if (action, player) in self.raise_after_submit:
            raise RuntimeError("timeout after click")

    def screenshot(self, path):
        assert "login.yahoo.com" not in self._url, "screenshot of the sign-in page"
        Path(path).write_bytes(b"PNG")
        self.shots.append(Path(path))

    def close(self):
        self.closed = True


def bot(tmp_path, yahoo, mode="on", **knobs):
    page = FakePage(yahoo, **knobs)
    decisions = []

    def launcher(storage, decide):
        assert isinstance(storage, yb.StorageState)
        decisions.append(decide)
        return page

    b = yb.YahooBot(mode=mode, team_keys=TEAM_KEYS, out_dir=tmp_path / "shots", pages=FAKE_PAGES,
                    launcher=launcher)
    b.open_session(session())
    return b, page, decisions


def rosters():
    return {"Nick": {"players": ["Desmond Bane", "Mikal Bridges", "Paolo Banchero", "Jalen Duren"],
                     "il": ["Paolo Banchero"]},
            "Hayden": {"players": ["Stephen Curry", "Bam Adebayo"], "il": []},
            "Garrett": {"players": ["Victor Wembanyama"], "il": []},
            "Benton": {"players": ["Cade Cunningham", "Onyeka Okongwu"], "il": []}}


def L(n, team, phase, player, entry=None):
    return {"n": n, "team": team, "phase": phase, "player": player, "entry": entry or n,
            "text": f"{team}: {phase} {player}"}


def run(lines, mode, yahoo, driver):
    return yb.apply_lines(lines, mode, yahoo.read_roster, driver, sleep=lambda s: None,
                          confirm_reads=3, confirm_wait_s=0)


def statuses(res):
    return [(x.n, x.status) for x in res.lines]


# =============================================================================
# BOT_PAGES: placeholders until the recon
# =============================================================================

def _leaves(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from _leaves(x)
    else:
        yield v


def test_the_unfilled_table_is_every_value_a_placeholder():
    leaves = list(_leaves(yb.placeholder_pages()))
    assert len(leaves) == 5 + len(yb.ACTIONS)
    assert all(isinstance(v, yb.Placeholder) for v in leaves)
    assert set(yb.placeholder_pages()["actions"]) == set(yb.ACTIONS)


@pytest.mark.parametrize("key", ["allowed_url_patterns", "landing_url_patterns", "write_url_patterns",
                                 "session_expired_url_patterns", "session_expired_text"])
def test_a_placeholder_raises_bot_not_configured_naming_bot_recon(key):
    with pytest.raises(yb.BotNotConfigured, match=r"bot_recon\.py"):
        yb.BotPages(yb.placeholder_pages()).get(key)


@pytest.mark.parametrize("action", yb.ACTIONS)
def test_each_actions_placeholder_raises(action):
    with pytest.raises(yb.BotNotConfigured, match=r"bot_recon\.py"):
        yb.BotPages(yb.placeholder_pages()).action(action)


def test_the_unconfigured_driver_raises_before_any_navigation(tmp_path):
    page = FakePage(FakeYahoo(rosters()))
    b = yb.YahooBot(mode="dry_run", team_keys=TEAM_KEYS, out_dir=tmp_path,
                    launcher=lambda s, d: page, pages=yb.placeholder_pages())
    b.open_session(session())
    with pytest.raises(yb.BotNotConfigured, match=r"bot_recon\.py"):
        b.edit_rosters("Nick")
    assert page.navigations == [] and page.submits == []


def test_apply_lines_with_unconfigured_pages_stops_the_run_and_submits_nothing(tmp_path):
    y = FakeYahoo(rosters())
    page = FakePage(y)
    b = yb.YahooBot(mode="on", team_keys=TEAM_KEYS, out_dir=tmp_path, launcher=lambda s, d: page,
                    pages=yb.placeholder_pages())
    b.open_session(session())
    res = run([L(1, "Nick", "drop", "Mikal Bridges"), L(2, "Hayden", "drop", "Bam Adebayo")], "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "not_reached")]
    assert "BotNotConfigured" in res.aborted and page.submits == []


# =============================================================================
# the allowlist (invariant 15)
# =============================================================================

def allowlist():
    return yb.Allowlist(yb.BotPages(FAKE_PAGES), TEAM_KEYS)


@pytest.mark.parametrize("url", [
    "https://fy.example/l/16778/edit/1",
    "https://fy.example/l/16778/edit/4",
])
def test_the_edit_rosters_pages_are_allowed(url):
    allowlist().check_navigation(url)


@pytest.mark.parametrize("url", [
    "https://fy.example/l/16778/settings",          # league settings
    "https://fy.example/l/16778/trade/1",           # trades
    "https://fy.example/l/16778/edit/9",            # not one of the league's teams
    "https://fy.example/l/99999/edit/1",            # another league
    "http://fy.example/l/16778/edit/1",             # not https
    "https://fy.example/l/16778/edit/1/lineup",     # a longer path (fullmatch)
    "https://evil.example/?u=https://fy.example/l/16778/edit/1",
])
def test_a_url_outside_the_allowlist_raises(url):
    with pytest.raises(yb.NotAllowed):
        allowlist().check_navigation(url)


def test_a_navigation_outside_the_allowlist_raises_before_it_happens(tmp_path):
    b, page, _ = bot(tmp_path, FakeYahoo(rosters()))
    with pytest.raises(yb.NotAllowed):
        b.page.goto("https://fy.example/l/16778/settings")
    with pytest.raises(yb.NotAllowed):
        b.edit_rosters("Somebody Else")
    assert page.navigations == []


def test_a_form_outside_the_four_actions_raises():
    al = allowlist()
    f = {**yb.team_fields(TEAM_KEYS["Nick"]), "player": "Desmond Bane"}
    for action in ("trade", "lineup", "settings", "edit_lineup", ""):
        with pytest.raises(yb.NotAllowed):
            al.check_submit(action, "#save-drop-Desmond Bane", f)
    with pytest.raises(yb.NotAllowed):                         # another selector
        al.check_submit("drop", "#settings-save", f)
    with pytest.raises(yb.NotAllowed):                         # another player's
        al.check_submit("drop", "#save-drop-Mikal Bridges", f)
    al.check_submit("drop", "#save-drop-Desmond Bane", f)      # the table's own


def test_a_submit_outside_the_allowlist_raises_before_the_click(tmp_path):
    b, page, _ = bot(tmp_path, FakeYahoo(rosters()))
    b.edit_rosters("Nick")
    b.page.goto("https://fy.example/l/16778/edit/1")
    f = {**yb.team_fields(TEAM_KEYS["Nick"]), "player": "Desmond Bane"}
    with pytest.raises(yb.NotAllowed):
        b.page.submit("trade", "#save-drop-Desmond Bane", f)
    with pytest.raises(yb.NotAllowed):
        b.page.submit("drop", "#delete-team", f)
    assert page.submits == [] and b.submits == 0


def test_a_step_that_lands_off_the_allowlist_stops(tmp_path):
    b, page, _ = bot(tmp_path, FakeYahoo(rosters()))
    b.edit_rosters("Nick")
    b.page.goto("https://fy.example/l/16778/edit/1")
    page._url = "https://fy.example/l/16778/settings"          # a click that navigated away
    with pytest.raises(yb.PageMismatch):
        b.page.step("click", "#x")
    with pytest.raises(yb.NotAllowed):
        b.page.step("press_any_key", "#x")


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH"])
def test_the_router_aborts_writes_except_an_allowlisted_action_in_on(method):
    al = allowlist()

    def d(url, writes, nav=False):
        return yb.route_decision(method, url, nav, allows=al.allows, allows_write=al.allows_write,
                                 writes_allowed=writes)
    assert d("https://fy.example/l/16778/save", True) == "continue"
    assert d("https://fy.example/l/16778/save", False) == "abort"         # dry_run: none
    assert d("https://fy.example/l/16778/settings", True) == "abort"
    assert d("https://fy.example/l/16778/edit/1", True) == "abort"        # a page, not an action
    assert d("https://analytics.example/beacon", True) == "abort"


def test_the_router_lets_reads_through_but_not_stray_page_loads():
    al = allowlist()

    def d(url, nav):
        return yb.route_decision("GET", url, nav, allows=al.allows, allows_write=al.allows_write,
                                 writes_allowed=True)
    assert d("https://fy.example/l/16778/edit/2", True) == "continue"
    assert d("https://fy.example/l/16778/settings", True) == "abort"
    assert d("https://cdn.example/app.js", False) == "continue"


def test_the_bots_router_follows_its_mode(tmp_path):
    for mode, want in (("on", "continue"), ("dry_run", "abort")):
        _, _, decisions = bot(tmp_path, FakeYahoo(rosters()), mode=mode)
        assert decisions[0]("POST", "https://fy.example/l/16778/save", True) == want


def test_no_captcha_evidence_yet_means_empty_lists_and_the_sign_in_host_still_counts(tmp_path):
    pages = {**FAKE_PAGES, "session_expired_url_patterns": [], "session_expired_text": []}
    al = yb.Allowlist(yb.BotPages(pages), TEAM_KEYS)
    assert al.is_session_expired_url("https://login.yahoo.com/account/challenge")
    assert not al.is_session_expired_url("https://fy.example/l/16778/edit/1")
    with pytest.raises(yb.BotNotConfigured):                    # the page allowlist never may be empty
        yb.Allowlist(yb.BotPages({**FAKE_PAGES, "allowed_url_patterns": []}), TEAM_KEYS).allows("https://x")


def test_team_keys_are_checked():
    with pytest.raises(ValueError):
        yb.team_fields("Nick")
    assert yb.team_fields("478.l.16778.t.3") == {"game_id": "478", "league_id": "16778",
                                                 "league_key": "478.l.16778", "team_id": "3",
                                                 "team_key": "478.l.16778.t.3"}


# =============================================================================
# the driver
# =============================================================================

def test_an_action_checks_its_page_shows_the_team(tmp_path):
    # G3b: edit_rosters chooses the team; each action opens its own page and checks it
    b, page, _ = bot(tmp_path, FakeYahoo(rosters()), missing_team_marker=True)
    b.edit_rosters("Nick")
    assert page.navigations == []
    with pytest.raises(yb.PageMismatch, match="Nick"):
        b.drop("Mikal Bridges")
    assert page.navigations == ["https://fy.example/l/16778/edit/1"] and page.submits == []


def test_an_action_needs_an_open_page_and_a_team(tmp_path):
    b = yb.YahooBot(mode="on", team_keys=TEAM_KEYS, out_dir=tmp_path, pages=FAKE_PAGES,
                    launcher=lambda s, d: FakePage(FakeYahoo(rosters())))
    with pytest.raises(yb.BotError):
        b.drop("Desmond Bane")
    b.open_session(session())
    with pytest.raises(yb.BotError, match="edit_rosters"):
        b.drop("Desmond Bane")


def test_a_dry_run_driver_never_submits(tmp_path):
    y = FakeYahoo(rosters())
    b, page, _ = bot(tmp_path, y, mode="dry_run")
    for action, player in (("il_place", "Jalen Duren"), ("drop", "Mikal Bridges"),
                           ("add", "Some Free Agent"), ("il_activate", "Paolo Banchero")):
        b.edit_rosters("Nick")
        out = getattr(b, action)(player)
        assert out.submitted is False and len(out.screenshots) == 1
        assert out.screenshots[0].is_file()
    assert page.submits == [] and b.submits == 0 and y.rosters == rosters()
    with pytest.raises(yb.SubmitRefused):                       # even asked directly
        b.edit_rosters("Nick")
        b.page.submit("drop", "#save-drop-Mikal Bridges",
                      {**yb.team_fields(TEAM_KEYS["Nick"]), "player": "Mikal Bridges"})
    assert page.submits == []


def test_off_makes_no_driver_and_open_session_takes_no_raw_session(tmp_path):
    with pytest.raises(ValueError):
        yb.YahooBot(mode="off", team_keys=TEAM_KEYS, out_dir=tmp_path, pages=FAKE_PAGES)
    with pytest.raises(ValueError):
        yb.YahooBot(mode="maybe", team_keys=TEAM_KEYS, out_dir=tmp_path, pages=FAKE_PAGES)
    b = yb.YahooBot(mode="on", team_keys=TEAM_KEYS, out_dir=tmp_path, pages=FAKE_PAGES,
                    launcher=lambda s, d: None)
    with pytest.raises(TypeError):
        b.open_session({"cookies": [{"name": "x", "value": SENTINEL}]})


def test_close_closes_the_browser(tmp_path):
    b, page, _ = bot(tmp_path, FakeYahoo(rosters()))
    b.close()
    assert page.closed and not b.is_open
    b.close()                                                   # twice is fine


# =============================================================================
# the apply loop
# =============================================================================

def test_lines_run_in_the_checklists_order(tmp_path):
    y = FakeYahoo(rosters())
    b, page, _ = bot(tmp_path, y)
    lines = [L(4, "Benton", "add", "Mikal Bridges"), L(1, "Nick", "il_place", "Jalen Duren"),
             L(3, "Benton", "drop", "Onyeka Okongwu"), L(2, "Nick", "drop", "Mikal Bridges"),
             L(5, "Nick", "il_activate", "Paolo Banchero")]
    res = run(lines, "on", y, b)
    assert statuses(res) == [(1, "applied"), (2, "applied"), (3, "applied"), (4, "applied"),
                             (5, "applied")]
    assert page.submits == ["#save-il_place-Jalen Duren", "#save-drop-Mikal Bridges",
                            "#save-drop-Onyeka Okongwu", "#save-add-Mikal Bridges",
                            "#save-il_activate-Paolo Banchero"]
    assert "Mikal Bridges" in y.rosters["Benton"]["players"]
    assert all(x.reason == "confirmed through the API" for x in res.lines)


def test_a_teams_lines_out_of_phase_order_raise():
    bad = [L(1, "Nick", "add", "A Player"), L(2, "Nick", "drop", "Desmond Bane")]
    with pytest.raises(ValueError, match="IL placements -> drops -> adds -> activations"):
        yb.check_lines(bad)
    with pytest.raises(ValueError):
        yb.check_lines([L(1, "Nick", "teleport", "A Player")])
    with pytest.raises(ValueError):
        yb.check_lines([L(1, "Nick", "drop", "A"), L(1, "Hayden", "drop", "B")])


def test_the_phase_order_is_the_ledgers():
    from modules import move_ledger
    assert tuple(p for p in yb.CHECKLIST_PHASE_ORDER if p != "il_swap") == move_ledger.PHASES


def test_a_line_already_applied_is_skipped(tmp_path):
    y = FakeYahoo(rosters())
    y.rosters["Nick"]["players"].remove("Mikal Bridges")       # Nick dropped him himself
    b, page, _ = bot(tmp_path, y)
    res = run([L(1, "Nick", "il_place", "Paolo Banchero"), L(2, "Nick", "drop", "Mikal Bridges")],
              "on", y, b)
    assert statuses(res) == [(1, "skipped_already"), (2, "skipped_already")]
    assert page.submits == [] and page.navigations == []


def test_an_unconfirmed_line_stops_its_team_and_is_never_resubmitted(tmp_path):
    y = FakeYahoo(rosters())
    b, page, _ = bot(tmp_path, y, no_effect={("drop", "Mikal Bridges")})
    lines = [L(1, "Nick", "drop", "Mikal Bridges"), L(2, "Hayden", "drop", "Bam Adebayo"),
             L(3, "Nick", "add", "A Free Agent"), L(4, "Nick", "il_activate", "Paolo Banchero")]
    res = run(lines, "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "applied"), (3, "not_reached"), (4, "not_reached")]
    assert page.submits.count("#save-drop-Mikal Bridges") == 1
    assert "Not resubmitted" in res.lines[0].reason
    assert "Nick stopped at line 1" in res.lines[2].reason
    assert y.reads.count("Nick") == 1 + 3                       # before, then 3 confirm reads


def test_a_submit_whose_page_errors_is_read_back_not_resubmitted(tmp_path):
    y = FakeYahoo(rosters())
    b, page, _ = bot(tmp_path, y, raise_after_submit={("drop", "Mikal Bridges")},
                     no_effect={("drop", "Mikal Bridges")})
    res = run([L(1, "Nick", "drop", "Mikal Bridges"), L(2, "Nick", "add", "A Free Agent")], "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "not_reached")]
    assert len(page.submits) == 1 and "PageMismatch" in res.lines[0].reason


def test_a_submit_that_went_through_despite_an_error_is_applied_and_the_team_stops(tmp_path):
    y = FakeYahoo(rosters())
    b, page, _ = bot(tmp_path, y, raise_after_submit={("drop", "Mikal Bridges")})
    res = run([L(1, "Nick", "drop", "Mikal Bridges"), L(2, "Nick", "add", "A Free Agent"),
               L(3, "Hayden", "add", "Another One")], "on", y, b)
    assert statuses(res) == [(1, "applied"), (2, "not_reached"), (3, "applied")]
    assert len([s for s in page.submits if "Mikal" in s]) == 1


def test_a_failure_before_the_submit_stops_the_team_without_confirm_reads(tmp_path):
    y = FakeYahoo(rosters())
    b, page, _ = bot(tmp_path, y, raise_on_click={"#row-Mikal Bridges"})
    res = run([L(1, "Nick", "drop", "Mikal Bridges"), L(2, "Nick", "add", "A Free Agent")], "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "not_reached")]
    assert "PageMismatch" in res.lines[0].reason
    assert page.submits == [] and b.submits == 0 and y.reads == ["Nick"]


def test_a_submit_click_that_fails_still_counts_as_maybe_gone_and_is_read_back(tmp_path):
    y = FakeYahoo(rosters())
    b, page, _ = bot(tmp_path, y, raise_before_submit={("drop", "Mikal Bridges")})
    res = run([L(1, "Nick", "drop", "Mikal Bridges"), L(2, "Nick", "add", "A Free Agent")], "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "not_reached")]
    assert b.submits == 1 and y.reads == ["Nick"] * 4         # read back three times, never resubmitted
    assert "Not resubmitted" in res.lines[0].reason


def test_dry_run_submits_nothing(tmp_path):
    y = FakeYahoo(rosters())
    b, page, decisions = bot(tmp_path, y, mode="dry_run")
    lines = [L(1, "Nick", "il_place", "Jalen Duren"), L(2, "Nick", "drop", "Mikal Bridges"),
             L(3, "Benton", "drop", "Onyeka Okongwu"), L(4, "Nick", "add", "A Free Agent"),
             L(5, "Nick", "il_activate", "Paolo Banchero")]
    res = run(lines, "dry_run", y, b)
    assert statuses(res) == [(n, "dry_run") for n in range(1, 6)]
    assert page.submits == [] and b.submits == 0 and y.rosters == rosters()
    assert all(len(x.screenshots) == 1 and Path(x.screenshots[0]).is_file() for x in res.lines)
    assert decisions[0]("POST", "https://fy.example/l/16778/save", True) == "abort"


def test_off_does_nothing():
    y = FakeYahoo(rosters())
    res = yb.apply_lines([L(1, "Nick", "drop", "Mikal Bridges"), L(2, "Hayden", "add", "X")], "off",
                         y.read_roster, None)
    assert statuses(res) == [(1, "not_reached"), (2, "not_reached")]
    assert all("auto_apply is off" in x.reason for x in res.lines)
    assert y.reads == []


@pytest.mark.parametrize("knob", ["captcha_after_goto", "expire_after_goto"])
def test_a_captcha_or_sign_in_page_stops_the_run_with_bot_session_expired(tmp_path, knob):
    y = FakeYahoo(rosters())
    b, page, _ = bot(tmp_path, y, **{knob: 2})                 # line 2's page
    lines = [L(1, "Nick", "drop", "Mikal Bridges"), L(2, "Hayden", "drop", "Bam Adebayo"),
             L(3, "Benton", "drop", "Onyeka Okongwu"), L(4, "Nick", "add", "A Free Agent")]
    res = run(lines, "on", y, b)
    assert statuses(res) == [(1, "applied"), (2, "stopped"), (3, "not_reached"), (4, "not_reached")]
    assert res.session_expired == yb.FRESH_SIGNIN_TEXT
    assert "python scripts\\bot_login.py" in res.lines[1].reason
    assert "BotSessionExpired" in res.lines[1].reason
    assert all("session ran out" in x.reason for x in res.lines[2:])
    assert len(page.submits) == 1 and len(page.shots) == 2     # line 1's two; none of the sign-in page


def test_bot_session_expired_carries_the_runs_text():
    assert str(yb.BotSessionExpired()) == ("Bot session needs a fresh sign-in: run "
                                           "`python scripts\\bot_login.py`")


def test_a_person_applies_trades_and_stashes(tmp_path):
    """TR2 (12-21): the bot makes an IL swap itself now (tests/test_tr2_trades_and_bot.py)."""
    y = FakeYahoo(rosters())
    b, page, _ = bot(tmp_path, y)
    for phase in ("trade", "add_il"):
        res = run([L(1, "Nick", phase, "Desmond Bane"), L(9, "Nick", "add_il", "Someone Else")],
                  "on", y, b)
        assert statuses(res) == [(1, "stopped"), (9, "not_reached")]
        assert res.lines[0].reason.startswith("a person applies this line")
    assert page.submits == []


def test_an_add_waits_on_another_teams_drop_that_was_not_applied(tmp_path):
    y = FakeYahoo(rosters())
    b, page, _ = bot(tmp_path, y, no_effect={("drop", "Onyeka Okongwu")})
    res = run([L(1, "Benton", "drop", "Onyeka Okongwu"), L(2, "Nick", "add", "Onyeka Okongwu"),
               L(3, "Nick", "add", "A Free Agent")], "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "stopped"), (3, "not_reached")]
    assert "that drop was not applied" in res.lines[1].reason
    assert page.submits == ["#save-drop-Onyeka Okongwu"]


def test_an_il_line_for_a_player_not_on_the_roster_stops(tmp_path):
    y = FakeYahoo(rosters())
    b, page, _ = bot(tmp_path, y)
    res = run([L(1, "Nick", "il_place", "Nobody Here")], "on", y, b)
    assert statuses(res) == [(1, "stopped")] and "not on the team's roster" in res.lines[0].reason
    assert page.navigations == []


def test_a_roster_read_failure_stops_the_team(tmp_path):
    y = FakeYahoo(rosters())
    b, page, _ = bot(tmp_path, y)

    def broken(team):
        raise ConnectionError("api down")
    res = yb.apply_lines([L(1, "Nick", "drop", "Mikal Bridges"), L(2, "Nick", "add", "X")], "on",
                         broken, b, sleep=lambda s: None)
    assert statuses(res) == [(1, "stopped"), (2, "not_reached")] and page.submits == []


def test_the_mode_and_driver_must_agree(tmp_path):
    y = FakeYahoo(rosters())
    b, _, _ = bot(tmp_path, y, mode="dry_run")
    with pytest.raises(ValueError):
        yb.apply_lines([L(1, "Nick", "drop", "Mikal Bridges")], "on", y.read_roster, b)
    with pytest.raises(yb.BotError):
        yb.apply_lines([L(1, "Nick", "drop", "Mikal Bridges")], "on", y.read_roster, None)
    with pytest.raises(ValueError):
        yb.apply_lines([], "sometimes", y.read_roster, None)
    with pytest.raises(ValueError):                             # read_roster's shape is checked
        yb._roster(lambda t: ["Desmond Bane"], "Nick")


def test_names_match_through_player_index(tmp_path):
    y = FakeYahoo({**rosters(), "Nick": {"players": ["Nikola Jokic", "Luka Doncic"], "il": []}})
    b, page, _ = bot(tmp_path, y)
    res = run([L(1, "Nick", "add", "Nikola Joki\u0107")], "on", y, b)
    assert statuses(res) == [(1, "skipped_already")]


def test_format_result_reads(tmp_path):
    y = FakeYahoo(rosters())
    res = yb.apply_lines([L(1, "Nick", "drop", "Mikal Bridges")], "off", y.read_roster, None)
    assert yb.format_result(res)[1].startswith("   1. [not_reached] Nick: drop Mikal Bridges")


# =============================================================================
# the kill switch
# =============================================================================

def test_auto_apply_is_required_and_checked():
    for cfg in ({}, {"roster_moves": {}}, {"roster_moves": None}):
        with pytest.raises(KeyError, match="auto_apply"):
            yb.auto_apply_mode(cfg)
    with pytest.raises(ValueError):
        yb.auto_apply_mode({"roster_moves": {"auto_apply": "yes"}})
    for m in yb.MODES:
        assert yb.auto_apply_mode({"roster_moves": {"auto_apply": m}}) == m


# =============================================================================
# secrets
# =============================================================================

def test_the_session_never_shows_itself(tmp_path, monkeypatch):
    s = session(5)
    assert SENTINEL not in repr(s) and SENTINEL not in str(s) and "5 cookies" in repr(s)
    with pytest.raises(TypeError):
        pickle.dumps(s)
    monkeypatch.setenv("YAHOO_BOT_SESSION", json.dumps(s.for_playwright()))
    assert yb.storage_state_from_env().cookie_count == 5
    f = tmp_path / "s.json"
    f.write_text(json.dumps(s.for_playwright()), encoding="utf-8")
    assert yb.storage_state_from_file(f).cookie_count == 5


@pytest.mark.parametrize("text", ["", "not json " + SENTINEL, '{"cookies": []}',
                                  json.dumps({"origins": [SENTINEL]}), json.dumps([SENTINEL])])
def test_a_bad_session_is_expired_and_never_echoed(monkeypatch, text):
    monkeypatch.setenv("YAHOO_BOT_SESSION", text)
    with pytest.raises(yb.BotSessionExpired) as e:
        yb.storage_state_from_env()
    assert SENTINEL not in str(e.value) and e.value.__cause__ is None
    assert "bot_login.py" in str(e.value)


def test_no_secret_reaches_the_log_the_result_or_the_screenshots(tmp_path, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    y = FakeYahoo(rosters())
    lines = [L(1, "Nick", "drop", "Mikal Bridges"), L(2, "Hayden", "drop", "Bam Adebayo")]
    for mode in ("dry_run", "on"):
        b, page, _ = bot(tmp_path / mode, y, mode=mode, no_effect={("drop", "Bam Adebayo")})
        res = run(lines, mode, y, b)
        b.close()
        assert SENTINEL not in json.dumps(res.to_dict())
        assert SENTINEL not in "\n".join(yb.format_result(res))
        for p in (tmp_path / mode).rglob("*"):
            if p.is_file():
                assert SENTINEL.encode() not in p.read_bytes()
    out = capsys.readouterr()
    assert SENTINEL not in caplog.text and SENTINEL not in out.out + out.err
    assert "bot session open" in caplog.text


BOT_FILES = [ROOT / "modules" / "yahoo_bot.py", ROOT / "scripts" / "bot_login.py",
             ROOT / "scripts" / "bot_recon.py", ROOT / "scripts" / "bot_apply.py"]
SECRETISH = re.compile(r"storage|cookie|secret|session_text|state$|^state|raw", re.I)
LOG_METHODS = {"debug", "info", "warning", "warn", "error", "exception", "critical", "log"}


def _names(node):
    """Names and attributes in an expression, skipping what sits inside len()."""
    if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "len":
        return
    if isinstance(node, ast.Name):
        yield node.id
    elif isinstance(node, ast.Attribute):
        yield node.attr
    for child in ast.iter_child_nodes(node):
        yield from _names(child)


@pytest.mark.parametrize("path", BOT_FILES, ids=lambda p: p.name)
def test_no_log_or_print_call_passes_the_session(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    calls = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        is_print = isinstance(f, ast.Name) and f.id == "print"
        is_log = isinstance(f, ast.Attribute) and f.attr in LOG_METHODS \
            and isinstance(f.value, ast.Name) and f.value.id in ("log", "logger", "logging")
        if not (is_print or is_log):
            continue
        calls += 1
        args = list(node.args) + [k.value for k in node.keywords]
        bad = [n for a in args for n in _names(a) if SECRETISH.search(n)]
        assert not bad, f"{path.name}:{node.lineno} passes {bad} to {'print' if is_print else 'a log call'}"
    assert calls > 3, "the scan found almost no log or print calls -- it is broken"


def test_the_bot_module_imports_without_playwright():
    src = (ROOT / "modules" / "yahoo_bot.py").read_text(encoding="utf-8")
    top = [n for n in ast.parse(src).body if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert not any("playwright" in ast.dump(n) for n in top)
