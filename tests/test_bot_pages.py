"""The Yahoo bot's real page table (G3b, 2026-12-07; claude/HANDOFF_G3B_YAHOO_BOT_WIRING_2026-12-07.md).

BOT_PAGES was filled from Nick's recon of the Commissioner pages. Pinned here:
  - the guard with the real table: every action's submit passes check_submit; every page
    passes check_navigation for all four teams; nothing outside /nba/16778/ passes as a
    page, a landing page or a write;
  - each action against FAKES OF THE RECON'S FORMS: the forms' field names and values only
    (form ids, select name = player id, option values PG/BN/IL, dpids[] checkboxes, the
    hidden apid select, the hidden date and stage, a#ysf-commish-form-submit). The ids and
    names below are made up; no league data;
  - the date check, the race (a player not in Add Player's list), IL not offered, a
    pre-ticked drop box, a second stage after a submit;
  - name -> Yahoo id (resolve_player_ids): accents, a suffix, two players with one name
    (raises), a name with no id (raises);
  - read_roster through the read-only API (make_read_roster) and team_keys_from;
  - the waits pump the browser (never time.sleep while a page is open).
"""
import re
import time
from pathlib import Path

import pytest

from modules import yahoo_bot as yb

TEAM_KEYS = {"Nick": "478.l.16778.t.1", "Hayden": "478.l.16778.t.2",
             "Garrett": "478.l.16778.t.3", "Benton": "478.l.16778.t.4"}
TEAM_OF_ID = {"1": "Nick", "2": "Hayden", "3": "Garrett", "4": "Benton"}
HOST = "https://basketball.fantasysports.yahoo.com"
DAY = "2026-12-14"
FORMS = {"commisheditroster", "commishaddplayer", "commishdropplayer"}


def session():
    return yb.StorageState({"cookies": [{"name": "c", "value": "x", "domain": ".yahoo.com", "path": "/"}],
                            "origins": []})


# =============================================================================
# a fake Yahoo with the recon's three forms
# =============================================================================

class FormYahoo:
    """Rosters keyed by (made-up) Yahoo id: {team: {pid: slot}}; free agents; names."""

    def __init__(self):
        self.names = {"1001": "Marcus Able", "1002": "Tyler Brook", "1003": "Dana Cole",
                      "1004": "Jordan Dale", "2001": "Sam Evers", "2002": "Lee Fox",
                      "3001": "Nikola Jokic", "9001": "Free Agent One", "9002": "Free Agent Two"}
        self.rosters = {"Nick": {"1001": "PG", "1002": "BN", "1003": "IL", "1004": "C"},
                        "Hayden": {"2001": "SG", "2002": "BN"},
                        "Garrett": {"3001": "C"}, "Benton": {}}
        self.fa = {"9001", "9002"}
        self.posts = []
        self.reads = []

    def read_roster(self, team):
        self.reads.append(team)
        r = self.rosters[team]
        names = [self.names[p] for p in r]
        return {"players": names, "il": [self.names[p] for p, s in r.items() if s == "IL"],
                "ids": {self.names[p]: p for p in r}}

    def post(self, team, form, data):
        self.posts.append((team, form, dict(data)))
        r = self.rosters[team]
        if form == "commisheditroster":
            for pid, slot in data["slots"].items():
                r[pid] = slot
        elif form == "commishdropplayer":
            for pid in data["dpids"]:
                del r[pid]
                self.fa.add(pid)
        elif form == "commishaddplayer":
            pid = data["apid"]
            self.fa.discard(pid)
            r[pid] = "BN"


class FormPage:
    """The page interface GuardedPage uses, over the recon's forms. Any selector the fake
    does not model fails the test: the real table may use only what the recon showed."""

    def __init__(self, y, *, date=DAY, il_offered=("1003",), no_effect=(), stage_after=None,
                 preticked=(), land_on=None, wrong_team_form=False):
        self.y = y
        self.date, self.il_offered = date, set(il_offered)
        self.no_effect, self.stage_after = set(no_effect), stage_after
        self.preticked, self.land_on = set(preticked), land_on
        self.wrong_team_form = wrong_team_form
        self._url, self.team, self.form = "about:blank", None, None
        self.navigations, self.submits, self.shots, self.blocked, self.waits = [], [], [], [], []
        self.stage = "1"
        self.closed = False

    # -- navigation
    def goto(self, url):
        self.navigations.append(url)
        m = re.fullmatch(re.escape(HOST) + r"/nba/16778/(\d+)/(commish\w+)", url)
        assert m and m.group(2) in FORMS, url
        self._url, self.team, self.form = url, TEAM_OF_ID[m.group(1)], m.group(2)
        self.slots = dict(self.y.rosters[self.team])
        self.ticks = set(self.preticked)
        self.apid = None
        self.stage = "1"

    def url(self):
        return self._url

    def _tid(self):
        return {v: k for k, v in TEAM_OF_ID.items()}[self.team]

    # -- the selectors the table may use
    def _parse(self, sel):
        m = re.fullmatch(r'form#edit-(\w+)-form\[action="/nba/16778/(\d+)/(\w+)"\]', sel)
        if m:
            return ("marker", m.group(1), m.group(2), m.group(3))
        m = re.fullmatch(r'form#edit-(\w+)-form\[action="/nba/16778/\d+/\w+"\] input\[name="stage"\]', sel)
        if m:
            return ("stage", m.group(1))
        m = re.fullmatch(r'form#edit-(\w+)-form (.+)', sel)
        assert m, f"a selector the recon's forms don't have: {sel}"
        form, rest = m.group(1), m.group(2)
        for kind, rx in (("date", r'input\[name="date"\]'),
                         ("option", r'select\[name="(\d+)"\] option\[value="(\w+)"\]'),
                         ("slot", r'select\[name="(\d+)"\]'),
                         ("dpid", r'input\[name="dpids\[\]"\]\[value="(\d+)"\]'),
                         ("checked", r'input\[name="dpids\[\]"\]:checked'),
                         ("apid_option", r'select#apid option\[value="(\d+)"\]'),
                         ("apid", r'select#apid'),
                         ("submit", r'a#ysf-commish-form-submit')):
            mm = re.fullmatch(rx, rest)
            if mm:
                return (kind, form) + mm.groups()
        raise AssertionError(f"a selector the recon's forms don't have: {sel}")

    def _on_form(self, form):
        return form == self.form

    def has(self, sel):
        p = self._parse(sel)
        if p[0] == "marker":
            return (p[1] == self.form == p[3] and p[2] == self._tid()) != self.wrong_team_form
        if not self._on_form(p[1]):
            return False
        if p[0] == "option":
            pid, val = p[2], p[3]
            if pid not in self.slots:
                return False
            return val in ("BN", "Util") or (val == "IL" and (pid in self.il_offered
                                                              or self.slots[pid] == "IL"))
        if p[0] == "dpid":
            return p[2] in self.y.rosters[self.team]
        if p[0] == "apid_option":
            return p[2] in self.y.fa
        return True

    def has_text(self, text):
        return False

    def click(self, sel):
        raise AssertionError(f"the real table never clicks: {sel}")

    def fill(self, sel, value):
        raise AssertionError(f"the real table never fills: {sel}")

    def select(self, sel, value):
        p = self._parse(sel)
        assert self._on_form(p[1])
        if p[0] == "slot":
            assert self.has(f'form#edit-{p[1]}-form select[name="{p[2]}"] option[value="{value}"]'), \
                "selected an option the select doesn't have"
            self.slots[p[2]] = value
        elif p[0] == "apid":
            assert value in self.y.fa
            self.apid = value
        else:
            raise AssertionError(sel)

    def tick(self, sel):
        p = self._parse(sel)
        assert p[0] == "dpid" and self._on_form(p[1])
        self.ticks.add(p[2])

    def value_of(self, sel):
        p = self._parse(sel)
        if p[0] == "stage":
            return self.stage
        assert self._on_form(p[1]), sel
        return {"date": lambda: self.date, "slot": lambda: self.slots[p[2]],
                "apid": lambda: self.apid or ""}[p[0]]()

    def is_checked(self, sel):
        p = self._parse(sel)
        return p[2] in self.ticks

    def count(self, sel):
        p = self._parse(sel)
        assert p[0] == "checked"
        return len(self.ticks)

    def wait_for(self, sel):
        raise AssertionError("the real table never waits on a selector")

    def wait(self, ms):
        self.waits.append(ms)

    def submit(self, sel):
        p = self._parse(sel)
        assert p[0] == "submit" and p[1] == self.form
        self.submits.append((self.team, self.form))
        changed = {k: v for k, v in self.slots.items() if self.y.rosters[self.team].get(k) != v}
        data = {"slots": changed, "dpids": sorted(self.ticks), "apid": self.apid}
        if (self.team, self.form) not in self.no_effect:
            self.y.post(self.team, self.form, data)
        if self.stage_after:
            self.stage = self.stage_after
        if self.land_on:
            self._url = self.land_on

    def screenshot(self, path):
        Path(path).write_bytes(b"PNG")
        self.shots.append(Path(path))

    def close(self):
        self.closed = True


def real_bot(tmp_path, y, mode="on", **knobs):
    page = FormPage(y, **knobs)
    decisions = []

    def launcher(storage, decide):
        decisions.append(decide)
        return page
    b = yb.YahooBot(mode=mode, team_keys=TEAM_KEYS, out_dir=tmp_path / "shots", launcher=launcher,
                    window_date=DAY)
    b.open_session(session())
    return b, page, decisions


def L(n, team, phase, player, pid=None):
    x = {"n": n, "team": team, "phase": phase, "player": player, "entry": n,
         "text": f"{team}: {phase} {player}"}
    if pid is not None:
        x["player_id"] = pid
    return x


def run(lines, mode, y, b):
    return yb.apply_lines(lines, mode, y.read_roster, b, sleep=lambda s: None, confirm_reads=3,
                          confirm_wait_s=0)


def statuses(res):
    return [(x.n, x.status) for x in res.lines]


# =============================================================================
# the real table through the guard
# =============================================================================

def _leaves(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from _leaves(x)
    elif isinstance(v, list):
        for x in v:
            yield from _leaves(x)
    else:
        yield v


def test_the_real_table_is_filled_and_every_action_validates():
    assert not any(isinstance(v, yb.Placeholder) for v in _leaves(yb.BOT_PAGES))
    assert set(yb.BOT_PAGES["actions"]) == set(yb.ACTIONS)
    pages = yb.BotPages()
    for a in yb.ACTIONS:
        spec = pages.action(a)
        assert spec["submit"].endswith(" a#ysf-commish-form-submit")
        # selectors by id, name and value only: never visible text, never position
        for st in spec["steps"]:
            assert not re.search(r":has-text|:text|text=|nth-|:nth|>>|xpath", st["selector"]), st
        # the first step checks the form's date is the window day
        assert spec["steps"][0] == {"do": "expect", "value": "{date}",
                                    "selector": spec["submit"].split(" ")[0] + ' input[name="date"]'}
    allow = yb.Allowlist(pages, TEAM_KEYS)
    allow.check_ready()


@pytest.mark.parametrize("team", sorted(TEAM_KEYS))
@pytest.mark.parametrize("action", yb.ACTIONS)
def test_every_page_and_submit_passes_the_guard_for_every_team(team, action):
    pages, allow = yb.BotPages(), yb.Allowlist(yb.BotPages(), TEAM_KEYS)
    f = {**yb.team_fields(TEAM_KEYS[team]), "player": "Marcus Able", "player_id": "1001", "date": DAY}
    spec = pages.action(action)
    url = yb._fill(spec["page"], f)
    assert url.startswith(f"{HOST}/nba/16778/{f['team_id']}/commish")
    allow.check_navigation(url)
    assert allow.allows_write(url)                 # the form posts to itself
    allow.check_submit(action, yb._fill(spec["submit"], f), f)
    with pytest.raises(yb.NotAllowed):
        allow.check_submit(action, "form#edit-commishtrade-form a#ysf-commish-form-submit", f)


@pytest.mark.parametrize("url", [
    f"{HOST}/nba/16778/editrosters",                       # the list: never needed, so not opened
    f"{HOST}/nba/16778/commishhome",
    f"{HOST}/nba/16778/1/commishtrade",                   # any other commissioner tool
    f"{HOST}/nba/16778/1/commisheditroster?x=1",           # a query
    f"{HOST}/nba/16778/1/commisheditroster/more",          # a longer path
    f"{HOST}/nba/16778/5/commishdropplayer",               # not one of the league's teams
    f"{HOST}/nba/99999/1/commishdropplayer",               # another league
    "http://basketball.fantasysports.yahoo.com/nba/16778/1/commishdropplayer",
    f"https://football.fantasysports.yahoo.com/nba/16778/1/commishdropplayer",
    f"https://evil.example/?u={HOST}/nba/16778/1/commishdropplayer",
])
def test_nothing_else_is_a_page_the_bot_may_open(url):
    with pytest.raises(yb.NotAllowed):
        yb.Allowlist(yb.BotPages(), TEAM_KEYS).check_navigation(url)


def test_writes_go_only_to_the_three_forms_and_landing_stays_inside_the_league():
    allow = yb.Allowlist(yb.BotPages(), TEAM_KEYS)
    for t in "1234":
        for p in ("commisheditroster", "commishaddplayer", "commishdropplayer"):
            assert allow.allows_write(f"{HOST}/nba/16778/{t}/{p}")
    for bad in (f"{HOST}/nba/16778/editrosters", f"{HOST}/nba/16778/1/commishtrade",
                f"{HOST}/nba/16778/commishsettings", f"{HOST}/nba/99999/1/commishdropplayer",
                "https://pbs.yahoo.com/openrtb2/auction", "https://geo.yahoo.com/p?s=1"):
        assert not allow.allows_write(bad), bad
    for ok in (f"{HOST}/nba/16778/commishhome?changesaved=1", f"{HOST}/nba/16778/editrosters",
               f"{HOST}/nba/16778/1", f"{HOST}/nba/16778/2/commishaddplayer?stage=2"):
        assert allow.allows_landing(ok), ok
    for bad in (f"{HOST}/nba/16778/1/commishtrade", f"{HOST}/nba/99999/commishhome",
                f"{HOST}/nba/16778/9", "https://sports.yahoo.com/nba/players/1001",
                f"{HOST}/nba/16778/commishsettings"):
        assert not allow.allows_landing(bad), bad


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH"])
def test_the_router_with_the_real_table(method):
    allow = yb.Allowlist(yb.BotPages(), TEAM_KEYS)
    form = f"{HOST}/nba/16778/1/commishdropplayer"

    def d(url, writes, nav=False):
        allows = allow.allows_landing if writes else allow.allows
        return yb.route_decision(method, url, nav, allows=allows, allows_write=allow.allows_write,
                                 writes_allowed=writes)
    assert d(form, True) == "continue"
    assert d(form, False) == "abort"                   # dry_run: no write at all
    assert d("https://pbs.yahoo.com/openrtb2/auction", True) == "abort"
    assert d(f"{HOST}/nba/16778/1/commishtrade", True) == "abort"
    g = lambda url, writes: yb.route_decision("GET", url, True, allows=(  # noqa: E731
        allow.allows_landing if writes else allow.allows), allows_write=allow.allows_write,
        writes_allowed=writes)
    assert g(f"{HOST}/nba/16778/commishhome?x=1", True) == "continue"    # "on": a submit's landing
    assert g(f"{HOST}/nba/16778/commishhome?x=1", False) == "abort"      # dry_run never lands there
    assert g("https://accounts.google.com/signin", True) == "abort"


def test_a_sign_in_on_yahoo_or_google_is_the_session():
    allow = yb.Allowlist(yb.BotPages(), TEAM_KEYS)
    assert allow.is_session_expired_url("https://login.yahoo.com/?done=x")
    assert allow.is_session_expired_url("https://accounts.google.com/v3/signin/identifier")
    assert not allow.is_session_expired_url(f"{HOST}/nba/16778/1/commishdropplayer")


# =============================================================================
# each action against the recon's forms
# =============================================================================

@pytest.mark.parametrize("action,team,player,pid", [
    ("il_place", "Nick", "Marcus Able", "1001"), ("il_activate", "Nick", "Dana Cole", "1003"),
    ("drop", "Nick", "Tyler Brook", "1002"), ("add", "Nick", "Free Agent One", "9001")])
def test_each_action_dry_run_walks_its_form_and_submits_nothing(tmp_path, action, team, player, pid):
    y = FormYahoo()
    before = {t: dict(r) for t, r in y.rosters.items()}
    b, page, decisions = real_bot(tmp_path, y, mode="dry_run", il_offered=("1001", "1003"))
    b.edit_rosters(team)
    out = getattr(b, action)(player, pid)
    want = {"il_place": "commisheditroster", "il_activate": "commisheditroster",
            "drop": "commishdropplayer", "add": "commishaddplayer"}[action]
    assert page.navigations == [f"{HOST}/nba/16778/1/{want}"]
    assert out.submitted is False and len(out.screenshots) == 1 and out.screenshots[0].is_file()
    assert page.submits == [] and b.submits == 0 and y.rosters == before
    # what the form shows at the submit
    if action == "il_place":
        assert page.slots["1001"] == "IL"
    elif action == "il_activate":
        assert page.slots["1003"] == "BN"
    elif action == "drop":
        assert page.ticks == {"1002"}
    else:
        assert page.apid == "9001"


def test_on_applies_every_kind_and_confirms_through_the_api(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y, il_offered=("1001",))
    lines = [L(1, "Nick", "il_place", "Marcus Able", "1001"), L(2, "Nick", "drop", "Tyler Brook", "1002"),
             L(3, "Hayden", "drop", "Lee Fox", "2002"), L(4, "Nick", "add", "Free Agent One", "9001"),
             L(5, "Hayden", "add", "Tyler Brook", "1002"), L(6, "Nick", "il_activate", "Dana Cole", "1003")]
    res = run(lines, "on", y, b)
    assert statuses(res) == [(n, "applied") for n in range(1, 7)]
    assert y.rosters["Nick"] == {"1001": "IL", "1003": "BN", "1004": "C", "9001": "BN"}
    assert y.rosters["Hayden"] == {"2001": "SG", "1002": "BN"}
    assert [f for _, f in page.submits] == ["commisheditroster", "commishdropplayer", "commishdropplayer",
                                            "commishaddplayer", "commishaddplayer", "commisheditroster"]
    # Edit Roster posted only the one player's change each time
    assert [p[2]["slots"] for p in y.posts if p[1] == "commisheditroster"] == [{"1001": "IL"}, {"1003": "BN"}]


def test_a_form_dated_another_day_is_refused_before_anything_is_touched(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y, date="2026-12-13")
    res = run([L(1, "Nick", "drop", "Tyler Brook", "1002"), L(2, "Hayden", "drop", "Lee Fox", "2002")],
              "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "stopped")]
    assert "'2026-12-13', not '2026-12-14'" in res.lines[0].reason and page.submits == []


def test_the_window_date_is_required_and_checked(tmp_path):
    with pytest.raises(ValueError):
        yb.YahooBot(mode="on", team_keys=TEAM_KEYS, out_dir=tmp_path, window_date="12/14/2026")
    page = FormPage(FormYahoo())
    b = yb.YahooBot(mode="on", team_keys=TEAM_KEYS, out_dir=tmp_path, launcher=lambda s, d: page)
    b.open_session(session())
    b.edit_rosters("Nick")
    with pytest.raises(yb.BotNotConfigured, match=r"\{date\}"):
        b.drop("Tyler Brook", "1002")
    assert page.submits == []


def test_a_lost_race_stops_before_any_submit_and_says_so(tmp_path):
    y = FormYahoo()
    y.fa.discard("9001")
    y.rosters["Benton"]["9001"] = "BN"                     # Benton added him in Yahoo first
    b, page, _ = real_bot(tmp_path, y)
    res = run([L(1, "Nick", "add", "Free Agent One", "9001"), L(2, "Nick", "add", "Free Agent Two", "9002")],
              "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "not_reached")]
    assert "a lost race" in res.lines[0].reason and "Not retried" in res.lines[0].reason
    assert page.submits == []


def test_il_not_offered_stops_the_team(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y, mode="dry_run", il_offered=())
    res = run([L(1, "Nick", "il_place", "Marcus Able", "1001")], "dry_run", y, b)
    assert statuses(res) == [(1, "stopped")]
    assert "no IL slot today" in res.lines[0].reason and page.submits == []


def test_a_drop_box_already_ticked_refuses(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y, preticked={"1004"})
    res = run([L(1, "Nick", "drop", "Tyler Brook", "1002")], "on", y, b)
    assert statuses(res) == [(1, "stopped")] and "not 0" in res.lines[0].reason
    assert page.submits == [] and "1004" in y.rosters["Nick"]


def test_a_page_showing_another_teams_form_refuses(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y, wrong_team_form=True)
    res = run([L(1, "Nick", "drop", "Tyler Brook", "1002")], "on", y, b)
    assert statuses(res) == [(1, "stopped")] and "marker is missing" in res.lines[0].reason
    assert page.submits == []


def test_a_second_stage_after_a_submit_is_never_taken(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y, stage_after="2", no_effect={("Nick", "commishaddplayer")})
    res = run([L(1, "Nick", "add", "Free Agent One", "9001"), L(2, "Nick", "il_activate", "Dana Cole", "1003")],
              "on", y, b)
    assert statuses(res) == [(1, "stopped"), (2, "not_reached")]
    assert "stage 2" in res.lines[0].reason and "Not resubmitted" in res.lines[0].reason
    assert len(page.submits) == 1


def test_a_submit_may_land_on_the_leagues_own_pages(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y, land_on=f"{HOST}/nba/16778/commishhome?changes=1")
    res = run([L(1, "Nick", "drop", "Tyler Brook", "1002"), L(2, "Nick", "add", "Free Agent One", "9001")],
              "on", y, b)
    assert statuses(res) == [(1, "applied"), (2, "applied")]
    assert res.lines[0].reason == "confirmed through the API"
    assert len(page.shots) == 4                             # at the submit and after, each line


def test_a_submit_landing_outside_the_league_stops_the_team_after_the_read_back(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y, land_on="https://www.yahoo.com/")
    res = run([L(1, "Nick", "drop", "Tyler Brook", "1002"), L(2, "Nick", "add", "Free Agent One", "9001")],
              "on", y, b)
    assert statuses(res) == [(1, "applied"), (2, "not_reached")]   # it went through: confirmed, team stops
    assert "PageMismatch" in res.lines[0].reason and len(page.submits) == 1


def test_the_page_check_opens_three_pages_and_touches_nothing(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y, mode="dry_run")
    shots = b.page_check("Nick")
    assert [u.rsplit("/", 1)[1] for u in page.navigations] == ["commisheditroster", "commishdropplayer",
                                                               "commishaddplayer"]
    assert len(shots) == 3 and page.submits == [] and page.slots == y.rosters["Nick"]
    b2, page2, _ = real_bot(tmp_path / "x", y, mode="dry_run", date="2026-12-13")
    with pytest.raises(yb.PageMismatch):
        b2.page_check("Nick")
    b3, _, _ = real_bot(tmp_path / "y", y, mode="on")
    with pytest.raises(yb.BotError):
        b3.page_check("Nick")


def test_dry_run_does_not_walk_an_add_of_a_player_its_drop_only_walked(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y, mode="dry_run")
    res = run([L(1, "Hayden", "drop", "Lee Fox", "2002"), L(2, "Nick", "add", "Lee Fox", "2002"),
               L(3, "Nick", "add", "Free Agent One", "9001")], "dry_run", y, b)
    assert statuses(res) == [(1, "dry_run"), (2, "dry_run"), (3, "dry_run")]
    assert res.lines[1].reason.startswith("not walked: Lee Fox stays on the team that drops him at line 1")
    assert res.lines[1].screenshots == [] and len(res.lines[2].screenshots) == 1


# =============================================================================
# ids: the line's id against Yahoo's roster
# =============================================================================

def test_the_roster_check_goes_by_id_when_both_sides_have_one(tmp_path):
    y = FormYahoo()
    y.names["1002"] = "Marcus Able"                         # two Marcus Ables, one on the roster
    b, page, _ = real_bot(tmp_path, y)
    res = run([L(1, "Nick", "drop", "Marcus Able", "5555")], "on", y, b)
    assert statuses(res) == [(1, "stopped")] and "as id" in res.lines[0].reason
    assert page.submits == []


def test_a_name_on_the_roster_under_its_own_id_is_not_a_mismatch(tmp_path):
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y)
    res = run([L(1, "Nick", "add", "Tyler Brook", "1002")], "on", y, b)
    assert statuses(res) == [(1, "skipped_already")]


# =============================================================================
# name -> Yahoo id
# =============================================================================

PAIRS = [("Marcus Able", 1001), ("Nikola Joki\u0107", 3001), ("Nikola Jokic", 3001),
         ("Bobby Brown Jr.", 4001), ("Same Name", 5001), ("Same Name", 5002), ("Tyler Brook", "1002")]


def test_resolve_player_ids_matches_as_the_engine_does():
    lines = [L(1, "Nick", "drop", "Marcus Able"), L(2, "Nick", "add", "Nikola Jokic"),
             L(3, "Nick", "add", "Nikola Joki\u0107"), L(4, "Nick", "add", "Bobby Brown"),
             L(5, "Nick", "trade", "Nobody On File"), L(6, "Nick", "add_il", "Nobody On File")]
    out = yb.resolve_player_ids(lines, PAIRS)
    assert [x.get("player_id") for x in out] == ["1001", "3001", "3001", "4001", None, None]
    assert "player_id" not in lines[0]                      # the input is not changed


def test_two_players_with_one_name_or_none_mark_those_lines_alone():
    out = yb.resolve_player_ids([L(1, "Nick", "drop", "Same Name"), L(2, "Nick", "add", "Not On File"),
                                 L(3, "Nick", "add", "Marcus Able")], PAIRS)
    assert "Same Name matches 2 Yahoo ids (5001, 5002)" in out[0]["no_id"] and "player_id" not in out[0]
    assert "Not On File has no Yahoo id on file" in out[1]["no_id"] and "player_id" not in out[1]
    assert "no_id" not in out[2] and out[2]["player_id"] == "1001"


def test_the_id_pairs_come_from_the_one_reader(tmp_path):
    from modules import move_ledger as ml
    txs = [{"players": [{"name": "Marcus Able", "player_key": "478.p.1001"},
                        {"name": "Log Only", "player_key": "478.p.7007"}]}]
    pairs = ml.yahoo_id_pairs(tmp_path, txs)                # no PLAYERLIST in tmp_path
    assert pairs == [("transactions", "Marcus Able", 1001), ("transactions", "Log Only", 7007)]
    idx = ml.yahoo_ids(tmp_path, txs)
    assert idx["Log Only"] == 7007 and idx["Marcus Able"] == 1001


# =============================================================================
# read_roster, team keys
# =============================================================================

class FakeTeam:
    def __init__(self, rows):
        self.rows = rows

    def roster(self):
        return self.rows


class FakeLeague:
    def __init__(self, teams):
        self.teams, self.asked = teams, []

    def to_team(self, key):
        self.asked.append(key)
        return FakeTeam(self.teams[key])


def test_read_roster_reads_one_team_with_ids():
    lg = FakeLeague({"478.l.16778.t.1": [
        {"player_id": 1001, "name": "Marcus Able", "selected_position": "PG"},
        {"player_id": 3001, "name": "Nikola Joki\u0107", "selected_position": "IL"},
        {"player_id": "1002", "name": "Tyler Brook", "selected_position": "BN"}]})
    rr = yb.make_read_roster(lg, TEAM_KEYS)
    assert rr("Nick") == {"players": ["Marcus Able", "Nikola Jokic", "Tyler Brook"],
                          "il": ["Nikola Jokic"],
                          "ids": {"Marcus Able": "1001", "Nikola Jokic": "3001", "Tyler Brook": "1002"},
                          # TR2: each player's tag (HEALTHY for none), for the IL check after an unblock
                          "tags": {"Marcus Able": "HEALTHY", "Nikola Jokic": "HEALTHY", "Tyler Brook": "HEALTHY"}}
    assert lg.asked == ["478.l.16778.t.1"]
    with pytest.raises(ValueError):
        rr("Somebody")
    bad = yb.make_read_roster(FakeLeague({"478.l.16778.t.1": [{"name": "No Id"}]}), TEAM_KEYS)
    with pytest.raises(ValueError, match="no id"):
        bad("Nick")


def test_team_keys_from_the_records():
    km = {v: k for k, v in TEAM_KEYS.items()}
    assert yb.team_keys_from(km, managers=["Nick", "Benton"]) == TEAM_KEYS
    with pytest.raises(ValueError):
        yb.team_keys_from({"478.l.16778.t.1": "Nick", "478.l.16778.t.2": "Nick"})
    with pytest.raises(ValueError):
        yb.team_keys_from({"478.l.16778.t.1": "Nick"}, managers=["Hayden"])
    with pytest.raises(ValueError):
        yb.team_keys_from({"Nick's team": "Nick"})
    with pytest.raises(ValueError):
        yb.team_keys_from({})


# =============================================================================
# the waits pump the browser (s.2.7)
# =============================================================================

def test_confirmation_waits_go_through_the_page_never_time_sleep(tmp_path, monkeypatch):
    """12-07 (bot_recon, 0b5babf): Playwright's sync API answers the guarded router only
    inside a Playwright call, so a time.sleep with a page open freezes its requests. The
    apply loop's confirmation waits use the driver's wait (page.wait_for_timeout)."""
    def no_sleep(s):
        raise AssertionError("time.sleep while a page is open")
    monkeypatch.setattr(time, "sleep", no_sleep)
    y = FormYahoo()
    b, page, _ = real_bot(tmp_path, y, no_effect={("Nick", "commishdropplayer")})
    res = yb.apply_lines([L(1, "Nick", "drop", "Tyler Brook", "1002")], "on", y.read_roster, b,
                         confirm_reads=3, confirm_wait_s=2.5)
    assert statuses(res) == [(1, "stopped")]
    assert page.waits == [2500, 2500]                        # between the three reads, in the page


def test_the_drivers_wait_needs_an_open_page(tmp_path):
    b = yb.YahooBot(mode="on", team_keys=TEAM_KEYS, out_dir=tmp_path, launcher=lambda s, d: None)
    with pytest.raises(yb.BotError):
        b.wait(1)


def test_the_playwright_page_waits_with_wait_for_timeout():
    src = Path(yb.__file__).read_text(encoding="utf-8")
    body = src[src.index("class _PlaywrightPage"):src.index("def playwright_launcher")]
    assert "self._page.wait_for_timeout(ms)" in body and "time.sleep(" not in body
    loop = src[src.index("def apply_lines"):src.index("def format_result")]
    assert "time.sleep(" not in loop and "sleep = time.sleep" not in loop and "driver.wait" in loop
