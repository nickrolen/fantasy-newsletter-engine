"""TF1 part B (2027-01-02): the bot finds an accepted trade between two OTHER teams, which Yahoo's API never lists, by
reading its link off My Team, and Bot check says beforehand what it will find. Made-up names and pages."""
import json
import re
from datetime import date

import pytest

from test_bot_apply import KEY_MANAGERS, NOW, ba, base
from test_bot_pages import DAY, HOST, TEAM_KEYS, L, session, statuses
from test_tr2_trades_and_bot import ENTRY, GARRETT_SIDE, NICK_SIDE, DROP, IDS, ViewTradePage, ViewTradeYahoo, tctx, view_html, yb
from modules import move_ledger as ml

ID = {m: yb.team_fields(k)["team_id"] for m, k in TEAM_KEYS.items()}
MY_TEAM = HOST + "/nba/16778/" + ID["Nick"]


def link(tid, team=ID["Nick"], more="&amp;from_page=view_ratify"):
    return f'<a class="banner" href="/nba/16778/{team}/viewtrade?trid={tid}{more}">1 trade to review</a>'


class Yahoo(ViewTradeYahoo):
    """Benton sends Hayden one player for nothing in Yahoo (the picks are two drafts away); Hayden's drop rides along."""

    def __init__(self, *, my_team=None, allow=True, drop=True, pages=None):
        super().__init__(pages={})
        self.rosters["Benton"]["7001"], self.rosters["Hayden"]["7002"] = "BN", "BN"
        self.names.update({"7001": "Big Forward", "7002": "Deep Bench"})
        self.pages = pages if pages is not None else {"9": view_html(
            "9", (ID["Hayden"], "Team H", [], []), (ID["Benton"], "Team B", [("7001", "Big Forward")], []),
            ("Team H", [("7002", "Deep Bench")]) if drop else None, allow=allow)}
        self.my_team = '<div class="popup">Your weekly recap</div>' + link("9") if my_team is None else my_team


class Page(ViewTradePage):
    def __init__(self, y, **kw):
        super().__init__(y, **kw)
        self.mine = False

    def goto(self, url):
        self.mine = url == MY_TEAM
        if self.mine:
            self.navigations.append(url)
            self._url, self.trade = url, None
            return
        m = re.fullmatch(re.escape(HOST) + r"/nba/16778/\d+/viewtrade\?trid=(\d+)", url)
        if m:
            self.navigations.append(url)
            self._url, self.trade = url, m.group(1)
            return
        super().goto(url)

    def content(self):
        return self.y.my_team if self.mine else super().content()

    def submit(self, sel):
        if self.trade != "9":
            return super().submit(sel)
        assert sel == f'form[action="/nba/16778/{ID["Nick"]}/allowtrade"] a.Btn-positive'
        self.submits.append(("allow", "9"))
        r = self.y.rosters
        r["Hayden"]["7001"] = r["Benton"].pop("7001")
        del r["Hayden"]["7002"]
        self.y.pages.pop("9")
        self.y.my_team = "<p>nothing to review</p>"
        self._url, self.trade = MY_TEAM, None


TEXT = ("Trade: Hayden gets Big Forward, 2028 8th (Benton); Benton gets 2028 1st (Hayden); Hayden drops Deep Bench")
E = {"id": 5, "kind": "trade", "text": TEXT, "claim_week": 8, "window": DAY, "claimed_at": "2026-12-10T18:00:00-08:00",
     "parsed": ml.parse(TEXT, ["Nick", "Hayden", "Garrett", "Benton"])}
LINES = [{"n": 1, "team": "Hayden", "phase": "trade", "player": "Big Forward", "other": "Benton", "entry": 5, "text": "t"},
         L(2, "Hayden", "add", "Free Agent One", "9001")]


def ctx(entry=E, tids=()):
    c = tctx(entry=entry, tids=tids)
    c.ids = {**IDS, "Big Forward": "7001", "Deep Bench": "7002"}
    return c


def go(tmp_path, y, *, c=None, mode="on", trade_mode="on", lines=LINES):
    page = Page(y)
    b = yb.YahooBot(mode=mode, team_keys=TEAM_KEYS, out_dir=tmp_path / "shots", launcher=lambda s, d: page,
                    window_date=DAY, trade_mode=trade_mode, trade_team="Nick")
    b.open_session(session())
    res = yb.apply_lines(lines, mode, y.read_roster, b, sleep=lambda s: None, confirm_reads=3, confirm_wait_s=0,
                         trades=c or ctx())
    return res, page, b


def test_a_trade_nick_isnt_in_is_found_matched_and_allowed_once_and_the_team_carries_on(tmp_path):
    y = Yahoo()
    res, page, _b = go(tmp_path, y)
    assert statuses(res) == [(1, "applied"), (2, "applied")] and res.approved == [5]
    assert page.submits.count(("allow", "9")) == 1
    assert page.navigations[:2] == [MY_TEAM, MY_TEAM + "/viewtrade?trid=9"]      # its own address, not the link's words
    assert "7001" in y.rosters["Hayden"] and "7002" not in y.rosters["Hayden"]


def test_the_trade_phases_dry_run_finds_it_and_presses_nothing(tmp_path):
    res, page, _b = go(tmp_path, Yahoo(), trade_mode="dry_run")
    assert "dry run: Yahoo's pending trade 9 matches entry 5" in res.lines[0].reason and page.submits == []


def test_my_team_isnt_opened_when_the_api_lists_the_entrys_trade(tmp_path):
    y = Yahoo(pages={"77": view_html("77", NICK_SIDE, GARRETT_SIDE, DROP)})
    t = [{"n": 1, "team": "Nick", "phase": "trade", "player": "Nikola Jokic", "other": "Garrett", "entry": 5, "text": "t"}]
    res, page, _b = go(tmp_path, y, c=ctx(ENTRY, ("77",)), lines=t)
    assert res.approved == [5] and MY_TEAM not in page.navigations


@pytest.mark.parametrize("html", ["<p>nothing here</p>", link("9").replace("16778", "99999"), link("x9"), link("9", "77")])
def test_no_link_of_this_league_is_no_match_for_two_teams_and_never_the_run(tmp_path, html):
    res, page, _b = go(tmp_path, Yahoo(my_team=html))
    assert res.lines[0].status == "stopped" and res.aborted == "" and page.submits == []
    assert "Yahoo has no pending trade between Hayden and Benton" in res.lines[0].reason


def test_a_missing_drop_or_another_player_is_no_match(tmp_path):
    res, page, _b = go(tmp_path, Yahoo(drop=False))
    assert page.submits == [] and "the entry has Hayden drop 1 player(s) with the trade" in res.lines[0].reason


def test_the_entrys_own_trade_not_accepted_yet_says_so_and_stops(tmp_path):
    res, page, _b = go(tmp_path, Yahoo(allow=False))
    assert res.lines[0].status == "stopped" and page.submits == []
    assert "Yahoo shows no Allow Trade for trade 9" in res.lines[0].reason


def test_an_offer_that_isnt_the_entrys_is_never_named(tmp_path):
    offer = view_html("12", (ID["Hayden"], "Team H", [("7002", "Deep Bench")], []),
                      (ID["Benton"], "Team B", [("7001", "Big Forward")], []), allow=False)
    y = Yahoo(pages={"12": offer}, my_team=link("12"))
    res, _page, b = go(tmp_path, y, mode="dry_run", trade_mode="dry_run")
    said = json.dumps([r.reason for r in res.lines] + res.pending) + " ".join(map(str, _page.shots))
    assert "has no pending trade between" in said
    assert not any(w in said for w in ("trade 12", "trade_12", "Team H", "1 player"))


def test_an_accepted_trade_with_no_entry_is_counted_not_described(tmp_path):
    y = Yahoo(my_team=link("9") + link("77"))
    y.pages["77"] = view_html("77", NICK_SIDE, GARRETT_SIDE, DROP)
    res, _page, _b = go(tmp_path, y, trade_mode="dry_run")
    assert "1 more accepted trade(s) on My Team in Yahoo, matched to no entry" in res.pending
    assert not any("Luka One" in p for p in res.pending)


def test_a_page_that_wont_read_stops_two_teams_and_says_which(tmp_path):
    res, _page, _b = go(tmp_path, Yahoo(pages={"9": "<html>new layout</html>"}))
    assert res.aborted == "" and "pending trade 9 couldn't be read" in res.lines[0].reason


def test_my_team_sending_the_bot_elsewhere_stops_two_teams_and_a_sign_in_stops_the_run(tmp_path):
    class Elsewhere(Page):
        to = "https://basketball.fantasysports.yahoo.com/nba/16778/standings"

        def goto(self, url):
            super().goto(url)
            if url == MY_TEAM:
                self._url = self.to
    for to, aborts in ((Elsewhere.to, False), ("https://login.yahoo.com/?x", True)):
        page = type("P", (Elsewhere,), {"to": to})(Yahoo())
        b = yb.YahooBot(mode="on", team_keys=TEAM_KEYS, out_dir=tmp_path / "s", launcher=lambda s, d: page,
                        window_date=DAY, trade_mode="on", trade_team="Nick")
        b.open_session(session())
        res = yb.apply_lines(LINES, "on", page.y.read_roster, b, sleep=lambda s: None, confirm_reads=1,
                             confirm_wait_s=0, trades=ctx())
        assert page.submits == [] and bool(res.session_expired) is aborts
        assert aborts or "My Team couldn't be read" in res.lines[0].reason


def test_my_team_is_for_reading_only_and_closed_while_trades_are_off():
    on = yb.Allowlist(yb.BotPages(), TEAM_KEYS, trade_mode="on")
    assert on.allows(MY_TEAM) and not on.allows_write(MY_TEAM)
    assert not on.allows(MY_TEAM + "/editroster") and not on.allows(MY_TEAM.replace("16778", "999"))
    assert not yb.Allowlist(yb.BotPages(), TEAM_KEYS, trade_mode="off").allows(MY_TEAM)


def test_links_once_each_in_order_absolute_or_not():
    h = link("4") + f"<a href='{HOST}/nba/16778/3/viewtrade?a=1&amp;trid=5'>x</a>" + link("4", "2") \
        + '<a href="https://evil.example/nba/16778/1/viewtrade?trid=6">x</a>'
    assert yb.trade_links(h, "16778") == [("4", ID["Nick"]), ("5", "3")]


# -- Bot check says it beforehand ----------------------------------------------------------------

def check(tmp_path, y, monkeypatch, entry=None):
    b = base(tmp_path, False, mode="on")
    if entry is not None:
        (b / "config" / "MOVE_LEDGER.json").write_text("{}", encoding="utf-8")
        monkeypatch.setattr(ml, "read_rows", lambda p: [])
        monkeypatch.setattr(ml, "read_states", lambda p: [])
        monkeypatch.setattr(ml, "entries", lambda rows: [entry])
        monkeypatch.setattr(ba, "trade_context", lambda *a: (ctx(entry), []))
        monkeypatch.setattr(ba, "_id_pairs", lambda p: [])
    said, page = [], Page(y)
    rc = ba.check(b, session=session(), launcher=lambda s, d: page, now=NOW, out_dir=tmp_path / "shots",
                  key_managers=KEY_MANAGERS, out=said.append)
    assert page.submits == [] and not any("trade" in re.split(r"[\\/]", str(s))[-1] for s in page.shots)
    return rc, said


def test_bot_check_finds_the_trade_before_there_is_an_entry(tmp_path, monkeypatch):
    rc, said = check(tmp_path, Yahoo(), monkeypatch)
    assert rc == 0 and said[0].startswith("SIGNED IN.") and len(said) == 2
    assert said[1].startswith("TRADES: 1 on My Team the bot could approve: trade 9 (") and "Hayden" in said[1]


def test_bot_check_says_whether_the_entry_matches(tmp_path, monkeypatch):
    _rc, said = check(tmp_path, Yahoo(), monkeypatch, E)
    assert said[-1] == "TRADES: entry 5 matches trade 9"


def test_bot_check_says_why_it_doesnt(tmp_path, monkeypatch):
    _rc, said = check(tmp_path, Yahoo(drop=False), monkeypatch, E)
    assert said[-1].startswith("TRADES: entry 5 has no match: ") and "drop 1 player(s)" in said[-1]


def test_bot_check_counts_an_offer_nobody_accepted_and_names_nothing(tmp_path, monkeypatch):
    rc, said = check(tmp_path, Yahoo(allow=False), monkeypatch)
    assert rc == 0 and said[1] == "TRADES: 0 on My Team the bot could approve" and said[2].startswith("TRADES: 1 more there")
    assert "trade 9" not in " ".join(said) and "Hayden" not in " ".join(said)


def test_trouble_with_trades_never_changes_the_sign_ins_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(yb.YahooBot, "find_trades", lambda self, known=(): 1 / 0)
    rc, said = check(tmp_path, Yahoo(), monkeypatch)
    assert rc == 0 and said[0].startswith("SIGNED IN.") and said[1].startswith("TRADES: not checked (ZeroDivisionError")
