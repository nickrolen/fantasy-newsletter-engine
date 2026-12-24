"""TR2 (2026-12-21): a trade carries its own drop; the bot approves trades on Yahoo's real View
Trade page; a blocked team's own lines clear its IL slot first; the week's re-check; window adds
asked about (claude/HANDOFF_TR2_TRADES_AND_BOT_2026-12-21.md).

Everything committed here is made-up data (the synthetic names and the existing fakes' ids). The
checks on Nick's real recorded pages (_to_delete/g3/recon) and real transaction rows
(data/transaction_log.jsonl, the 12-21 trade and its attached drop) READ them at test time, on his
machine, and skip when they aren't there: no league data is written into this file.
"""
import json
import re
import sys
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from modules import move_ledger as ml                   # noqa: E402
from modules import phone_entries as pe                 # noqa: E402
from modules import trade_record as trd                 # noqa: E402
from modules import transaction_rulings as tr           # noqa: E402
from modules import yahoo_bot as yb                     # noqa: E402
from test_move_ledger import make_world, at, enter, refused, txn, WEEKS, M      # noqa: E402
from test_bot_pages import FormYahoo, FormPage, session, L, statuses, TEAM_KEYS, HOST, DAY  # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
RECON = ROOT / "_to_delete" / "g3" / "recon"
K1, K3 = TEAM_KEYS["Nick"], TEAM_KEYS["Garrett"]
SCHED = {"weeks": [{"week": w, "start_date": a.isoformat(), "end_date": b.isoformat()} for w, (a, b) in WEEKS.items()]}


# =============================================================================
# s.1 the grammar: a drop that rides with the trade
# =============================================================================

TRADE_DROP = ("Trade: Nick gets Pat Garrett01, Pat Garrett02, 2027 4th (Garrett); Garrett gets Pat Nick01, "
              "2027 3rd (Nick); Nick drops Pat Nick02")


def test_the_drop_part_parses_and_round_trips_through_the_phone_title():
    p = ml.parse(TRADE_DROP, M)
    assert p["sides"][0] == {"manager": "Nick", "gets": ["Pat Garrett01", "Pat Garrett02"],
                             "picks": ["2027 4th (Garrett)"], "drops": ["Pat Nick02"]}
    assert "drops" not in p["sides"][1]
    t = pe.parse_title(TRADE_DROP, M)
    assert pe.format_title(t) == TRADE_DROP
    assert ml.trade_drops(p) == [("Nick", "Pat Nick02")]


@pytest.mark.parametrize("text", [
    "Trade: Nick gets Pat Garrett01; Garrett gets Pat Nick01",
    "Trade: Nick gets Pat Garrett01, 2027 4th (Garrett); Garrett gets Pat Nick01, 2027 3rd (Nick)",
    "Trade: Benton gets Tatum; Hayden gets Barnes, Tyrese Maxey",
])
def test_every_trade_without_a_drop_parses_exactly_as_before(text):
    p = ml.parse(text, M)
    assert all("drops" not in s for s in p["sides"]) and ml.trade_drops(p) == []
    assert pe.format_title(pe.parse_title(text, M)) == text


def test_the_drop_part_may_come_between_the_sides():
    p = ml.parse("Trade: Nick gets Pat Garrett01; Nick drops Pat Nick02; Garrett gets Pat Nick01", M)
    assert p["sides"][0]["drops"] == ["Pat Nick02"] and len(p["sides"]) == 2


@pytest.mark.parametrize("text,why", [
    ("Trade: Nick gets Pat Garrett01; Garrett gets Pat Nick01; Benton drops Pat Benton01", "Benton is not in this trade"),
    ("Trade: Nick gets Pat Garrett01; Garrett gets Pat Nick01; Nick drops 2027 3rd (Nick)", "a player, not a pick"),
    ("Trade: Nick gets Pat Garrett01; Garrett gets Pat Nick01; Nick drops Pat Nick01", "can't also be dropped"),
    ("Trade: Nick gets Pat Garrett01; Garrett gets Pat Nick01; Nick drops Pat Nick02; Nick drops Pat Nick03",
     "two drop parts for Nick"),
    ("Trade: Nick gets Pat Garrett01; Garrett gets Pat Nick01; Nick drops Pat Nick02, Pat Nick02", "dropped twice"),
    ("Trade: Nick gets Pat Garrett01; Nick drops Pat Nick02", "exactly two sides"),
])
def test_each_drop_refusal(text, why):
    with pytest.raises(ml.EntryRefused, match=re.escape(why)):
        ml.parse(text, M)


# =============================================================================
# s.1 the ledger: the roster checks count it; no line of its own; the trade line carries it
# =============================================================================

def test_a_two_for_one_on_a_full_roster_is_refused_without_its_drop_and_accepted_with_it():
    w = make_world()                                   # Nick: 15 active, 1 IL (full)
    refused(w, [], "Trade: Nick gets Pat Garrett01, Pat Garrett02; Garrett gets Pat Nick01",
            "Nick would have 16 active", "enter the drop first")
    rows = []
    row = enter(w, rows, "Trade: Nick gets Pat Garrett01, Pat Garrett02; Garrett gets Pat Nick01; Nick drops Pat Nick02")
    assert row["parsed"]["sides"][0]["drops"] == ["Pat Nick02"]
    assert any("Nick after the 11-09 window: 15 active" in c for c in row["checks"])
    assert any("Nick drops Pat Nick02 with the trade" in c for c in row["checks"])
    ra = ml.rosters_after(w, rows, [], 4)
    assert "Pat Nick02" not in ra["rosters"]["Nick"] and "Pat Garrett02" in ra["rosters"]["Nick"]
    assert len([n for n in ra["rosters"]["Nick"] if n not in ra["il"]["Nick"]]) == 15


def test_the_checklist_has_no_drop_line_and_the_trade_line_carries_it():
    w, rows = make_world(), []
    enter(w, rows, "Trade: Nick gets Pat Garrett01, Pat Garrett02; Garrett gets Pat Nick01; Nick drops Pat Nick02")
    enter(w, rows, "Garrett move: +Desmond Bane")
    cl = ml.checklist(make_world(now=at("2026-11-09", 0, 2)), rows, [], 4)
    assert cl["stopped"] == []
    assert [x["phase"] for x in cl["lines"]] == ["trade", "trade", "trade", "add"]
    assert not any(x["phase"] == "drop" for x in cl["lines"])
    nick = [x for x in cl["lines"] if x["team"] == "Nick"]
    assert nick[0]["text"] == "Nick gets Pat Garrett01 from Garrett (trade; Nick drops Pat Nick02 with it)"
    assert nick[0]["with_drop"] == ["Pat Nick02"] and "with_drop" not in nick[1]
    assert yb.check_lines(cl["lines"])                 # the bot reads it as before


def test_the_plan_and_the_pool_see_the_drop():
    w, rows = make_world(), []
    e = enter(w, rows, "Trade: Nick gets Pat Garrett01, Pat Garrett02; Garrett gets Pat Nick01; Nick drops Pat Nick02")
    ents = ml.entries(rows)
    assert "Pat Nick02" in ml.pool(w, ents) and ml.pool(w, ents)["Pat Nick02"] == e["id"]
    # a riding drop ends any reservation of him, like a chat drop (rule 11)
    assert ml.reserved_by(ents, "Pat Nick02") is None


def test_known_moves_drops_him_for_the_plan(tmp_path, monkeypatch):
    rows = [{"row": "entry", "id": 1, "text": TRADE_DROP, "kind": "trade",
             "parsed": ml.parse(TRADE_DROP, M), "claimed_at": "2026-11-05T12:00:00-08:00", "claim_week": 3,
             "window_week": 4, "window": "2026-11-09", "entered_at": "2026-11-05T12:00:00-08:00",
             "entered_by": "test", "checks": []}]
    monkeypatch.setattr(ml, "read_rows", lambda b: rows)
    monkeypatch.setattr(ml, "read_states", lambda b: [])
    from modules import price_lock
    monkeypatch.setattr(price_lock, "window_close", lambda d, *a: datetime.combine(d, time(18, 55), tzinfo=LA))
    km = ml.known_moves(tmp_path, now=at("2026-11-06"))
    assert sorted(km[4]["Nick"]["drop"]) == ["Pat Nick01", "Pat Nick02"]         # traded away, and dropped with it
    assert sorted(km[4]["Nick"]["add"]) == ["Pat Garrett01", "Pat Garrett02"]


def test_verify_matches_the_riding_drop_to_yahoos_own_drop_transaction():
    rows = []
    w = make_world()
    enter(w, rows, "Trade: Nick gets Pat Garrett01, Pat Garrett02; Garrett gets Pat Nick01; Nick drops Pat Nick02")
    # Yahoo logs the allowed trade and its attached drop as two transactions, the same minute (12-21)
    t1 = txn(1, "2026-11-09T05:50:48-08:00", [("trade", "Pat Nick01", "Nick", "Garrett"),
                                              ("trade", "Pat Garrett01", "Garrett", "Nick"),
                                              ("trade", "Pat Garrett02", "Garrett", "Nick")])
    t2 = txn(2, "2026-11-09T05:50:48-08:00", [("drop", "Pat Nick02", "Nick", None)])
    w2 = make_world(now=at("2026-11-10", 0, 10), txs=[t1, t2], il_week=4)
    new, rep = ml.verify(w2, rows, [], run_id="r")
    st = [r for r in new if r.get("row") == "state"]
    assert st and st[0]["state"] == "applied" and st[0]["transactions"] == ["t.1", "t.2"]
    # without the drop in Yahoo: missing, and it says what
    w3 = make_world(now=at("2026-11-10", 0, 10), txs=[t1], il_week=4)
    new, rep = ml.verify(w3, rows, [], run_id="r")
    assert "Nick drops Pat Nick02 (with the trade)" in rep["missing"][0]


def _real_rows():
    p = ROOT / "data" / "transaction_log.jsonl"
    if not p.is_file():
        return None
    rows = {}
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if r.get("key") in ("478.l.16778.tr.195", "478.l.16778.tr.196"):
                rows[r["key"]] = r
    return rows if len(rows) == 2 else None


def test_verify_matches_12_21s_real_trade_and_its_attached_drop_a_copy_read_at_test_time():
    rows = _real_rows()
    if rows is None:
        pytest.skip("the real 12-21 rows (tr.195, tr.196) aren't in data/transaction_log.jsonl here")
    trade, drop = json.loads(json.dumps(rows["478.l.16778.tr.195"])), json.loads(json.dumps(rows["478.l.16778.tr.196"]))
    gets = {}
    for p in trade["players"]:
        gets.setdefault(p["to"]["manager"], []).append(p["name"])
    (dm,) = {p["from"]["manager"] for p in drop["players"]}
    sides = [{"manager": m, "gets": v} for m, v in gets.items()]
    for s in sides:
        if s["manager"] == dm:
            s["drops"] = [p["name"] for p in drop["players"]]
    e = {"row": "entry", "id": 1, "text": "Trade: (the 12-21 trade, from the log)", "kind": "trade",
         "parsed": {"sides": sides}, "claimed_at": "2026-12-20T13:25:00-08:00", "claim_week": 8,
         "window_week": 9, "window": "2026-12-21", "entered_at": "2026-12-20T13:26:00-08:00",
         "entered_by": "test", "checks": []}
    weeks = {8: (date(2026, 12, 14), date(2026, 12, 20)), 9: (date(2026, 12, 21), date(2026, 12, 27))}
    w = ml.World(now=datetime(2026, 12, 22, 0, 10, tzinfo=LA), weeks=weeks,
                 window_close=lambda d: datetime.combine(d, time(19, 25), tzinfo=LA), managers=M,
                 rosters={m: [] for m in M}, il={m: [] for m in M}, il_week=9, playerlist=[], universe=[],
                 tags={}, overrides=[], yahoo_adds=lambda c: {}, transactions=[trade, drop],
                 verify_from=date(2026, 11, 3), eligible_tags=("O", "OFS", "Q", "D"), commissioner="Nick")
    new, rep = ml.verify(w, [e], [], run_id="r")
    st = [r for r in new if r.get("row") == "state"]
    assert st[0]["state"] == "applied", rep
    assert st[0]["transactions"] == ["478.l.16778.tr.195", "478.l.16778.tr.196"]


def test_the_hub_reads_the_trade_with_its_drop_as_one_trade():
    from modules.hub_v2 import market
    e = {"id": 3, "kind": "trade", "parsed": ml.parse(TRADE_DROP, M), "claim_week": 3, "voided": None,
         "carries": []}
    it = ml.feed_item(e, "pending", at("2026-11-05"), date(2026, 11, 9))
    assert it["what"].endswith("Nick drops Pat Nick02") and all(p["kind"] == "trade" for p in it["parts"])
    assert market.is_trade(it)
    out = market.moves({"weeks": [{"key": 3, "label": "Week 3", "used": None, "items": [it]}]}, M, date(2026, 10, 20))
    (x,) = out["items"]
    assert x["head"] == "Trade" and set(x["ms"]) == {"Nick", "Garrett"}
    assert [p["segs"][0]["t"] for p in x["parts"]][-1] == "Nick drops Pat Nick02"


def test_the_record_carries_the_drop_only_when_there_is_one():
    e = {"id": 7, "kind": "trade", "claim_week": 8, "parsed": ml.parse(TRADE_DROP, M)}
    when = datetime(2026, 12, 21, 5, 50, tzinfo=LA)
    row = trd.build_row(e, trade_id=2, season="2026-27", day=when.date(), approved_at=when, teams={}, by="t")
    assert row["drops"] == {"Nick": ["Pat Nick02"]}
    e2 = {"id": 8, "kind": "trade", "claim_week": 8,
          "parsed": ml.parse("Trade: Nick gets Pat Garrett01; Garrett gets Pat Nick01", M)}
    assert "drops" not in trd.build_row(e2, trade_id=3, season="2026-27", day=when.date(), approved_at=when,
                                        teams={}, by="t")


# =============================================================================
# s.2 the bot approves trades: Yahoo's real View Trade page (recorded), and the flow on a made-up one
# =============================================================================

def _recorded(name):
    p = RECON / f"{name}.html"
    if not p.is_file():
        pytest.skip(f"Nick's recon page {name}.html isn't here")
    return p.read_text(encoding="utf-8")


def test_the_real_recorded_page_reads_one_trade_with_allow_and_its_drop():
    (p,) = yb.read_view_trade(_recorded("approve_trade"), TEAM_KEYS)
    s = json.loads((RECON / "approve_trade_summary.json").read_text(encoding="utf-8"))
    assert p.trade_id == re.search(r"trid=(\d+)", s["url"]).group(1)
    assert p.allowable is True and len(p.teams) == 2 and set(p.gets) == set(p.teams)
    assert len(p.drops) == 1 and p.pick_years == frozenset({2027})
    (q,) = yb.read_view_trade(_recorded("pending_trades"), TEAM_KEYS)     # 12-20: a player had started
    assert q.allowable is False and (q.gets, q.drops) == (p.gets, p.drops)


def test_the_real_page_matches_the_real_entry_only_with_its_drop():
    """Entry 12 (the ledger, read here) plus the drop Yahoo attached (tr.196, read here): the exact
    match. Without the drop in the entry: no match (TR1 decision 3's alternative)."""
    rows = _real_rows()
    html = _recorded("approve_trade")
    led = ROOT / "config" / "MOVE_LEDGER.json"
    if rows is None or not led.is_file():
        pytest.skip("the real ledger and transaction rows aren't here")
    e12 = next((r for r in json.loads(led.read_text(encoding="utf-8"))["rows"]
                if r.get("row") == "entry" and r.get("id") == 12), None)
    if e12 is None or e12["kind"] != "trade":
        pytest.skip("ledger entry 12 isn't the 12-21 trade here")
    from modules.transaction_log import transactions
    pairs = [(n, y) for _s, n, y in ml.yahoo_id_pairs(ROOT, transactions(ROOT))]
    drop = rows["478.l.16778.tr.196"]["players"]
    e = json.loads(json.dumps(e12))
    for s in e["parsed"]["sides"]:
        if s["manager"] == drop[0]["from"]["manager"]:
            s["drops"] = [p["name"] for p in drop]
    names = [n for s in e["parsed"]["sides"] for n in s["gets"] + s.get("drops", [])]
    ids, probs = yb.resolve_trade_ids(names, pairs)
    assert probs == {}
    c = yb.TradeContext(mode="dry_run", entries={12: e}, ids=ids, id_problems={}, next_draft=2027,
                        deadline=date(2027, 3, 4), window_day=date(2026, 12, 21))
    pend = yb.read_view_trade(html, TEAM_KEYS)
    exp, why = yb.expected_trade(e, TEAM_KEYS, c)
    assert why == "" and yb.match_pending(exp, pend)[0].trade_id == pend[0].trade_id
    exp0, _ = yb.expected_trade(e12, TEAM_KEYS, c)
    got, why0 = yb.match_pending(exp0, pend)
    assert got is None and "carries a drop for" in why0


def test_on_the_real_table_only_allow_passes_and_disallow_never():
    al = yb.Allowlist(yb.BotPages(), TEAM_KEYS, trade_mode="on")
    t = yb.TRADE_PAGES
    f = {**yb.team_fields(K1), "trade_id": "1"}
    al.check_approve_submit(yb._fill(t["approve_submit"], f), f)
    assert al.allows(HOST + "/nba/16778/1/viewtrade?trid=1")
    assert al.allows_write(HOST + "/nba/16778/1/allowtrade")
    for bad_url in (HOST + "/nba/16778/1/disallowtrade", HOST + "/nba/16778/1/proposetrade"):
        assert not al.allows_write(bad_url)
    controls = ['form[action="/nba/16778/1/disallowtrade"] a.Btn-negative',
                'form[action="/nba/16778/1/allowtrade"] a.Btn-negative', 'a.Btn',
                'a[href="/nba/16778/1/viewtrade?trid=1&from_page=view_ratify&viewing_mid=1&evaluate=1"]',
                'form[action="/nba/16778/1/allowtrade"] a.Btn-positive.other']
    for sel in controls:
        with pytest.raises(yb.NotAllowed):
            al.check_approve_submit(sel, f)
    for mode in ("off", "dry_run"):                  # the write only in "on"
        a2 = yb.Allowlist(yb.BotPages(), TEAM_KEYS, trade_mode=mode)
        assert not a2.allows_write(HOST + "/nba/16778/1/allowtrade")
    # the recorded page's two forms: the table's selectors name only the allow one
    html = _recorded("approve_trade")
    assert 'action="/nba/16778/1/disallowtrade"' in html
    sels = [t["approve_submit"], t["approve_marker"], t["pending_marker"]] + [s["selector"] for s in t["approve_steps"]]
    assert not any("disallow" in s.lower() for s in sels)


# -- a made-up View Trade page in the recorded page's shape --------------------------------------

def _player(pid, name):
    return (f'<tr><td><a class="Nowrap name F-link playernote" href="https://sports.yahoo.com/nba/players/{pid}" '
            f'target="_blank" data-ys-playerid="{pid}" id="playernote-{pid}" title="{name}">{name}</a>'
            f'<a href="https://sports.yahoo.com/nba/players/{pid}/news" class="playernote" data-ys-playerid="{pid}">'
            "note</a></td></tr>")


def view_html(tid, a, b, drop=None, allow=True, year=2027):
    """a, b: (team id, team name, [(pid, name)], [pick value "T_R"]); drop: (team name, [(pid, name)])."""
    out = ["<html><body><h1>View Trade</h1>"]
    for n, (team, name, players, picks) in enumerate((a, b)):
        out.append(f'<span>Players to Trade from...</span><div class="Fz-lg"><a class="Grid-u" href="/nba/16778/{team}">'
                   f'<img></a><div class="Grid-u Pstart-xl"> <h2> {name}</h2></div></div><table>'
                   + "".join(_player(p, nm) for p, nm in players) + "</table>")
        if picks:
            ins = "".join(f'<span class="F-shade Fw-n"><input type="hidden" name="{"o" if n == 0 else "a"}_picks[]" '
                          f'value="{v}">Round {v.split("_")[1]}</span>' for v in picks)
            out.append(f'<div class="ysf-proposed-draft-picks"> <div class="Fz-med"><span class="Pend-sm">'
                       f"{year} Draft Picks:</span>{ins}</div> </div>")
    if drop:
        out.append(f'<h2 class="tablehead" id="yui_9">{drop[0]} (Players to Drop)</h2><div class="Bdr"><table>'
                   + "".join(_player(p, nm) for p, nm in drop[1]) + "</table></div>")
    out.append('<div class="ysf-buttonbar Ta-c" id="buttonbar">')
    if allow:
        out.append(f'<div><form class="Grid-u" method="post" action="/nba/16778/1/allowtrade" id="yui_1">'
                   f'<input type="hidden" name="crumb" value="x"><input type="hidden" name="trid" value="{tid}">'
                   '<a id="yui_2" class="Btn Btn-positive ysf-cta" href="#">Allow Trade</a></form></div>')
    out.append(f'<div><form class="Grid-u" method="post" action="/nba/16778/1/disallowtrade" id="yui_3">'
               f'<input type="hidden" name="crumb" value="x"><input type="hidden" name="trid" value="{tid}">'
               '<a id="yui_4" class="Btn Btn-negative ysf-cta" href="#">Disallow Trade</a></form></div></div></body></html>')
    return "".join(out)


NICK_SIDE = ("1", "Luka One", [("1002", "Tyler Brook")], ["1_3"])
GARRETT_SIDE = ("3", "Team Three", [("3001", "Nikola Jokic")], ["3_4"])
DROP = ("Luka One", [("1004", "Jordan Dale")])


class ViewTradeYahoo(FormYahoo):
    def __init__(self, pages=None):
        super().__init__()
        self.pages = pages if pages is not None else {"77": view_html("77", NICK_SIDE, GARRETT_SIDE, DROP)}
        self.allowed = []
        self.tags = {"Dana Cole": "O"}

    def read_roster(self, team):
        r = super().read_roster(team)
        r["tags"] = {n: self.tags.get(n, "HEALTHY") for n in r["players"]}
        return r


class ViewTradePage(FormPage):
    """The recon's three forms (FormPage), plus Yahoo's View Trade page as the recon showed it."""

    def __init__(self, y, **kw):
        super().__init__(y, **kw)
        self.trade = None

    def goto(self, url):
        m = re.fullmatch(re.escape(HOST) + r"/nba/16778/1/viewtrade\?trid=(\d+)", url)
        if not m:
            self.trade = None
            return super().goto(url)
        self.navigations.append(url)
        self._url, self.trade = url, m.group(1)

    def content(self):
        return self.y.pages[self.trade]

    def has(self, sel):
        if self.trade is None:
            return super().has(sel)
        html = self.y.pages.get(self.trade, "")
        m = re.fullmatch(r'div#buttonbar input\[name="trid"\]\[value="(\d+)"\]', sel)
        if m:
            return f'name="trid" value="{m.group(1)}"' in html
        m = re.fullmatch(r'form\[action="/nba/16778/1/allowtrade"\] input\[name="trid"\]\[value="(\d+)"\]', sel)
        if m:
            return 'action="/nba/16778/1/allowtrade"' in html and f'value="{m.group(1)}"' in html
        if sel == 'form[action="/nba/16778/1/allowtrade"] a.Btn-positive':
            return 'action="/nba/16778/1/allowtrade"' in html
        raise AssertionError(f"a selector the recorded View Trade page doesn't have: {sel}")

    def submit(self, sel):
        if self.trade is None:
            return super().submit(sel)
        assert sel == 'form[action="/nba/16778/1/allowtrade"] a.Btn-positive', sel
        self.submits.append(("allow", self.trade))
        self.y.allowed.append(self.trade)
        r = self.y.rosters
        r["Nick"]["3001"] = r["Garrett"].pop("3001")              # the trade
        r["Garrett"]["1002"] = r["Nick"].pop("1002")
        del r["Nick"]["1004"]                                      # and its attached drop, with it
        self.y.pages.pop(self.trade)
        self._url, self.trade = HOST + "/nba/16778/1", None


ENTRY = {"id": 5, "kind": "trade", "text": "Trade: (made up)", "claim_week": 8, "window": DAY,
         "claimed_at": "2026-12-10T18:00:00-08:00",
         "parsed": {"sides": [{"manager": "Nick", "gets": ["Nikola Jokic"], "picks": ["2027 4th (Garrett)"],
                               "drops": ["Jordan Dale"]},
                              {"manager": "Garrett", "gets": ["Tyler Brook"], "picks": ["2027 3rd (Nick)"]}]}}
IDS = {"Nikola Jokic": "3001", "Tyler Brook": "1002", "Jordan Dale": "1004"}


def tctx(entry=ENTRY, tids=("77",)):
    return yb.TradeContext(mode="on", entries={5: entry}, ids=dict(IDS), id_problems={}, next_draft=2027,
                           deadline=date(2027, 3, 4), window_day=date.fromisoformat(DAY),
                           trade_ids=(lambda: list(tids)) if tids is not None else None)


def vt_bot(tmp_path, y, mode="on", trade_mode="on"):
    page = ViewTradePage(y)
    b = yb.YahooBot(mode=mode, team_keys=TEAM_KEYS, out_dir=tmp_path / "shots", launcher=lambda s, d: page,
                    window_date=DAY, trade_mode=trade_mode, trade_team="Nick")      # the REAL TRADE_PAGES
    b.open_session(session())
    return b, page


def T(n, team, player, other):
    return {"n": n, "team": team, "phase": "trade", "player": player, "other": other, "entry": 5,
            "text": f"{team} gets {player} from {other} (trade)"}


TLINES = [T(1, "Nick", "Nikola Jokic", "Garrett"), T(2, "Garrett", "Tyler Brook", "Nick"),
          L(3, "Garrett", "add", "Free Agent One", "9001")]


def tapply(y, b, c, mode="on", lines=TLINES):
    return yb.apply_lines(lines, mode, y.read_roster, b, sleep=lambda s: None, confirm_reads=3, confirm_wait_s=0,
                          trades=c)


def test_on_the_real_table_opens_the_trade_by_id_allows_it_once_and_the_teams_carry_on(tmp_path):
    y = ViewTradeYahoo()
    b, page = vt_bot(tmp_path, y)
    res = tapply(y, b, tctx())
    assert statuses(res) == [(1, "applied"), (2, "applied"), (3, "applied")]
    assert page.submits.count(("allow", "77")) == 1 and y.allowed == ["77"]
    assert HOST + "/nba/16778/1/viewtrade?trid=77" in page.navigations
    assert not any("/nba/16778/1" == u[len(HOST):] for u in page.navigations)     # never through My Team
    assert res.approved == [5] and "1004" not in y.rosters["Nick"]


def test_the_trade_phases_dry_run_walks_to_allow_and_presses_nothing(tmp_path):
    y = ViewTradeYahoo()
    b, page = vt_bot(tmp_path, y, trade_mode="dry_run")
    res = tapply(y, b, tctx())
    assert statuses(res) == [(1, "stopped"), (2, "not_reached"), (3, "not_reached")]
    assert "dry run: Yahoo's pending trade 77 matches entry 5" in res.lines[0].reason
    assert page.submits == [] and y.allowed == [] and "3001" in y.rosters["Garrett"]


def test_no_drop_in_yahoos_trade_is_no_match_when_the_entry_has_one(tmp_path):
    y = ViewTradeYahoo(pages={"77": view_html("77", NICK_SIDE, GARRETT_SIDE)})
    b, page = vt_bot(tmp_path, y)
    res = tapply(y, b, tctx())
    assert res.lines[0].status == "stopped" and page.submits == []
    assert "the entry has Nick drop 1 player(s) with the trade, and Yahoo's trade carries no drop" in res.lines[0].reason


def test_a_drop_in_yahoos_trade_the_entry_doesnt_name_is_no_match(tmp_path):
    e = json.loads(json.dumps(ENTRY))
    del e["parsed"]["sides"][0]["drops"]
    y = ViewTradeYahoo()
    b, page = vt_bot(tmp_path, y)
    res = tapply(y, b, tctx(entry=e))
    assert res.lines[0].status == "stopped" and page.submits == []
    assert "carries a drop for Nick that the entry doesn't name" in res.lines[0].reason


def test_no_allow_on_the_page_stops_before_anything_is_pressed(tmp_path):
    y = ViewTradeYahoo(pages={"77": view_html("77", NICK_SIDE, GARRETT_SIDE, DROP, allow=False)})
    b, page = vt_bot(tmp_path, y)
    res = tapply(y, b, tctx())
    assert statuses(res)[:2] == [(1, "stopped"), (2, "not_reached")] and page.submits == []
    assert "Yahoo shows no Allow Trade for trade 77" in res.lines[0].reason


def test_the_api_listing_no_pending_trade_and_the_api_failing_stop_two_teams_never_the_run(tmp_path):
    y = ViewTradeYahoo()
    b, page = vt_bot(tmp_path, y)
    res = tapply(y, b, tctx(tids=()))
    assert "Yahoo has no pending trade between Nick and Garrett" in res.lines[0].reason and res.aborted == ""

    def boom():
        raise AttributeError("'Team' object has no attribute 'proposed_trades'")
    c = tctx()
    c.trade_ids = boom
    y2 = ViewTradeYahoo()
    b2, page2 = vt_bot(tmp_path / "b", y2)
    res = tapply(y2, b2, c)
    assert res.lines[0].status == "stopped" and res.aborted == "" and page2.submits == []
    assert "couldn't be listed through the read-only API (AttributeError" in res.lines[0].reason


def test_a_traded_in_pick_goes_to_a_person():
    e = json.loads(json.dumps(ENTRY))
    e["parsed"]["sides"][1]["picks"] = ["2027 3rd (Hayden)"]          # Nick sends a pick he got from Hayden
    exp, why = yb.expected_trade(e, TEAM_KEYS, tctx(entry=e))
    assert exp is None and "a pick Nick got from Hayden" in why


def test_the_pages_pick_year_must_be_the_next_draft():
    p = yb.read_view_trade(view_html("77", NICK_SIDE, GARRETT_SIDE, DROP, year=2028), TEAM_KEYS)
    exp, _ = yb.expected_trade(ENTRY, TEAM_KEYS, tctx())
    got, why = yb.match_pending(exp, p)
    assert got is None and "picks are for the 2028 draft" in why


@pytest.mark.parametrize("bad,why", [
    (view_html("77", NICK_SIDE, NICK_SIDE), "one team"),
    ("<html>no bar</html>", "no button bar"),
    (view_html("77", ("9", "Nobody", [], []), GARRETT_SIDE), "names no team of the league"),
    (view_html("77", NICK_SIDE, GARRETT_SIDE, ("Somebody Else", [("1004", "Jordan Dale")])), "names no side"),
])
def test_a_view_trade_page_the_recon_didnt_show_raises(bad, why):
    with pytest.raises(yb.PageMismatch, match=why):
        yb.read_view_trade(bad, TEAM_KEYS)


def test_pending_trade_ids_come_from_the_read_only_api_and_a_strange_key_raises():
    class Team:
        def __init__(self, keys):
            self.keys = keys

        def proposed_trades(self):
            return [{"transaction_key": k} for k in self.keys]

    class Lg:
        def __init__(self, by):
            self.by = by

        def to_team(self, key):
            return Team(self.by.get(key, []))
    ids = yb.make_pending_trade_ids(Lg({K1: ["478.l.16778.pt.12", "478.l.16778.pt.3"], K3: ["478.l.16778.pt.3"]}),
                                    TEAM_KEYS)
    assert ids() == ["3", "12"]
    with pytest.raises(ValueError, match="pt"):
        yb.make_pending_trade_ids(Lg({K1: ["478.l.16778.tr.195"]}), TEAM_KEYS)()


# =============================================================================
# s.3 a blocked team's own lines clear its IL slot first (hypotheticals 1 and 2)
# =============================================================================

def test_hypothetical_1_an_activation_with_its_drop_goes_first_and_the_claims_follow():
    w, rows = make_world(), []
    enter(w, rows, "Garrett move: IL-Sarr -Pat Garrett01")                # Sarr: O when posted
    enter(w, rows, "Garrett move: +Desmond Bane -Pat Garrett02")
    enter(w, rows, "Benton move: +Anthony Black -Pat Benton01")
    cl = ml.checklist(make_world(now=at("2026-11-09", 0, 2), tags={"Alex Sarr": "HEALTHY"}), rows, [], 4)
    assert cl["stopped"] == []
    got = [(x["team"], x["phase"], x["player"], bool(x.get("unblock"))) for x in cl["lines"]]
    assert got == [("Garrett", "drop", "Pat Garrett01", True), ("Garrett", "il_activate", "Alex Sarr", True),
                   ("Garrett", "drop", "Pat Garrett02", False), ("Benton", "drop", "Pat Benton01", False),
                   ("Garrett", "add", "Desmond Bane", False), ("Benton", "add", "Anthony Black", False)]
    assert yb.check_lines(cl["lines"])


def test_hypothetical_2_a_swap_goes_first_and_the_claims_follow():
    w, rows = make_world(), []                     # Hayden: both IL slots full (Haliburton, Holmgren)
    enter(w, rows, "Hayden move: IL+Pat Hayden01 IL-Chet Holmgren")      # Pat Hayden01 is O
    enter(w, rows, "Hayden move: +Desmond Bane -Pat Hayden02")
    cl = ml.checklist(make_world(now=at("2026-11-09", 0, 2), tags={"Chet Holmgren": "HEALTHY"}), rows, [], 4)
    assert cl["stopped"] == []
    got = [(x["phase"], x["player"], x.get("other"), bool(x.get("unblock"))) for x in cl["lines"]]
    assert got == [("il_swap", "Pat Hayden01", "Chet Holmgren", True), ("drop", "Pat Hayden02", None, False),
                   ("add", "Desmond Bane", None, False)]


def test_hypothetical_3_the_swap_no_longer_legal_still_stops_the_team_with_the_reason():
    w, rows = make_world(), []
    enter(w, rows, "Hayden move: IL+Pat Hayden01 IL-Chet Holmgren")
    enter(w, rows, "Hayden move: +Desmond Bane -Pat Hayden02")
    enter(w, rows, "Benton move: +Anthony Black -Pat Benton01")
    cl = ml.checklist(make_world(now=at("2026-11-09", 0, 2), tags={"Chet Holmgren": "HEALTHY",
                                                                     "Pat Hayden01": "HEALTHY"}), rows, [], 4)
    (s,) = cl["stopped"]
    assert s["team"] == "Hayden" and "Pat Hayden01 is tagged HEALTHY" in s["reason"]
    assert [x["team"] for x in cl["lines"]] == ["Benton", "Benton"]                # the others untouched


def test_an_activation_whose_room_is_in_another_entry_still_clears_with_that_drop():
    w, rows = make_world(), []
    enter(w, rows, "Garrett move: -Pat Garrett01")
    enter(w, rows, "Garrett move: IL-Sarr")
    cl = ml.checklist(make_world(now=at("2026-11-09", 0, 2), tags={"Alex Sarr": "HEALTHY"}), rows, [], 4)
    assert cl["stopped"] == [] and [(x["phase"], bool(x.get("unblock"))) for x in cl["lines"]] == \
        [("drop", True), ("il_activate", True)]


def test_check_lines_refuses_an_unblock_line_after_the_teams_other_lines():
    lines = [L(1, "Nick", "add", "Free Agent One"), dict(L(2, "Nick", "drop", "Jordan Dale"), unblock=True)]
    with pytest.raises(ValueError, match="unblock"):
        yb.check_lines(lines)
    with pytest.raises(ValueError, match="names the player brought up"):
        yb.check_lines([L(1, "Nick", "il_swap", "Marcus Able")])


def U(n, team, phase, player, pid, **kw):
    return dict(L(n, team, phase, player, pid), unblock=True, **kw)


UNBLOCK = [U(1, "Nick", "drop", "Jordan Dale", "1004"), U(2, "Nick", "il_activate", "Dana Cole", "1003"),
           L(3, "Hayden", "drop", "Lee Fox", "2002"), L(4, "Nick", "add", "Free Agent One", "9001")]


def ubot(tmp_path, y, mode="on", **kw):
    page = FormPage(y, **kw)
    b = yb.YahooBot(mode=mode, team_keys=TEAM_KEYS, out_dir=tmp_path / "shots", launcher=lambda s, d: page,
                    window_date=DAY)
    b.open_session(session())
    return b, page


def uapply(y, b, lines=UNBLOCK, mode="on", tags=("O", "OFS", "Q", "D")):
    return yb.apply_lines(lines, mode, y.read_roster, b, sleep=lambda s: None, confirm_reads=3, confirm_wait_s=0,
                          il_eligible_tags=tags)


def test_the_bot_makes_the_unblock_lines_confirms_the_il_slots_then_the_claims(tmp_path):
    y = ViewTradeYahoo()
    y.tags = {}                                        # Dana Cole sits healthy in Nick's IL slot
    b, page = ubot(tmp_path, y)
    res = uapply(y, b)
    assert statuses(res) == [(1, "applied"), (2, "applied"), (3, "applied"), (4, "applied")]
    assert "then: his IL slots are valid (API)" in res.lines[1].reason
    assert [s[1] for s in page.submits] == ["commishdropplayer", "commisheditroster", "commishdropplayer",
                                           "commishaddplayer"]


def test_il_slots_still_invalid_after_the_unblock_lines_stop_the_team_only(tmp_path):
    y = ViewTradeYahoo()
    y.rosters["Nick"]["1005"] = "IL"                   # a second healthy player in IL his lines don't clear
    y.names["1005"] = "Other Healthy"
    y.tags = {}
    b, page = ubot(tmp_path, y)
    res = uapply(y, b)
    assert statuses(res) == [(1, "applied"), (2, "applied"), (3, "applied"), (4, "stopped")]
    assert "Other Healthy (HEALTHY)" in res.lines[3].reason and "the rest of his lines are a person's" in res.lines[3].reason


def test_the_unblock_lines_need_the_configs_tags(tmp_path):
    y = ViewTradeYahoo()
    b, page = ubot(tmp_path, y)
    with pytest.raises(ValueError, match="il_eligible_tags"):
        uapply(y, b, tags=None)


def test_dry_run_walks_the_unblock_lines_and_says_where_the_check_would_run(tmp_path):
    y = ViewTradeYahoo()
    y.tags = {}
    b, page = ubot(tmp_path, y, mode="dry_run")
    res = uapply(y, b, mode="dry_run")
    assert page.submits == [] and "here the bot would confirm through the API" in res.lines[1].reason


def test_the_bot_makes_an_il_swap_in_one_edit_roster_save(tmp_path):
    y = ViewTradeYahoo()
    y.tags = {"Marcus Able": "O"}                      # Dana Cole (IL) healthy; Marcus Able O goes down
    b, page = ubot(tmp_path, y, il_offered=("1001", "1003"))
    sw = U(1, "Nick", "il_swap", "Marcus Able", "1001", other="Dana Cole", other_id="1003")
    res = uapply(y, b, lines=[sw, L(2, "Nick", "add", "Free Agent One", "9001")])
    assert statuses(res) == [(1, "applied"), (2, "applied")]
    assert y.posts[0] == ("Nick", "commisheditroster", {"slots": {"1001": "IL", "1003": "BN"}, "dpids": [],
                                                       "apid": None})
    assert y.rosters["Nick"]["1001"] == "IL" and y.rosters["Nick"]["1003"] == "BN"


def test_a_swap_yahoo_offers_no_il_slot_for_stops_before_anything_is_touched(tmp_path):
    y = ViewTradeYahoo()
    y.tags = {"Marcus Able": "O"}
    b, page = ubot(tmp_path, y, il_offered=("1003",))
    sw = U(1, "Nick", "il_swap", "Marcus Able", "1001", other="Dana Cole", other_id="1003")
    res = uapply(y, b, lines=[sw])
    assert statuses(res) == [(1, "stopped")] and page.submits == []
    assert "Yahoo offers Marcus Able no IL slot today" in res.lines[0].reason


def test_resolve_player_ids_gives_a_swap_both_ids():
    lines = yb.resolve_player_ids([{"n": 1, "team": "Nick", "phase": "il_swap", "player": "Marcus Able",
                                    "other": "Dana Cole"}], [("Marcus Able", 1001), ("Dana Cole", 1003)])
    assert lines[0]["player_id"] == "1001" and lines[0]["other_id"] == "1003"


# =============================================================================
# s.4 the week's re-check (hypothetical 3): one flag, once
# =============================================================================

def test_hypothetical_3_one_recheck_flag_once_then_ok_when_it_holds_again():
    w, rows = make_world(), []
    enter(w, rows, "Hayden move: IL+Pat Hayden01 IL-Chet Holmgren")      # posted Wednesday; Pat Hayden01 O
    new, rep = ml.verify(make_world(now=at("2026-11-05", 23)), rows, [], run_id="wed")
    assert rep["recheck"] == [] and not [r for r in new if r["row"] == "recheck"]
    fri = make_world(now=at("2026-11-07", 0, 5), tags={"Pat Hayden01": "HEALTHY"})
    new, rep = ml.verify(fri, rows, [], run_id="fri")
    (row,) = [r for r in new if r["row"] == "recheck"]
    (flag,) = rep["recheck"]
    assert row["ok"] is False and flag.startswith("RECHECK Hayden: entry 1 (Hayden move: IL+Pat Hayden01 IL-Chet Holmgren)")
    assert "Pat Hayden01 is tagged HEALTHY" in flag and "Mon 11-09 window" in flag and flag in rep["flags"]
    states = list(new)
    new2, rep2 = ml.verify(make_world(now=at("2026-11-08", 0, 5), tags={"Pat Hayden01": "HEALTHY"}), rows, states,
                           run_id="sat")
    assert rep2["recheck"] == [] and not [r for r in new2 if r["row"] == "recheck"]     # not every night
    new3, rep3 = ml.verify(make_world(now=at("2026-11-08", 12)), rows, states + new2, run_id="sun")
    assert rep3["recheck"] == ["RECHECK OK Hayden: entry 1 (Hayden move: IL+Pat Hayden01 IL-Chet Holmgren) holds "
                               "again for the Mon 11-09 window"]
    ml_states = [r for r in states + new2 + new3 if r["row"] == "recheck"]
    assert [r["ok"] for r in ml_states] == [False, True]


def test_the_states_file_accepts_the_new_rows_and_refuses_a_bad_one(tmp_path):
    from modules.jsonl_log import append_rows
    p = tmp_path / ml.STATES_FILE
    append_rows(p, [{"row": "recheck", "entry": 1, "ok": False, "why": "x", "at": "a", "by": "b"},
                    {"row": "window_add", "key": "t.9", "at": "a", "by": "b", "why": "y"}])
    assert len(ml.read_states(tmp_path)) == 2
    append_rows(p, [{"row": "recheck", "entry": "1", "ok": True, "why": ""}])
    with pytest.raises(ml.LedgerError, match="recheck row"):
        ml.read_states(tmp_path)


# =============================================================================
# s.5 claim weeks without a hand-written ruling
# =============================================================================

def test_a_stopped_teams_chat_claim_made_by_hand_in_the_window_counts_in_its_claim_week():
    """12-21's case: the claim is in the ledger; at the window the team is stopped (a healthy player
    in its IL slot, no line of its own clears it), so the bot leaves it; a person makes it by hand in
    that window. It counts in its claim week (3), not the window's (4), with no ruling."""
    w, rows = make_world(), []
    enter(w, rows, "Garrett move: +Desmond Bane -Pat Garrett02")
    cl = ml.checklist(make_world(now=at("2026-11-09", 0, 2), tags={"Alex Sarr": "HEALTHY"}), rows, [], 4)
    assert [s["team"] for s in cl["stopped"]] == ["Garrett"]
    claims = ml.budget_claims(ml.entries(rows))
    add = {"date": "2026-11-09", "manager": "Garrett", "player": "Desmond Bane"}
    assert tr.add_budget_week(add, [], SCHED, ledger=claims) == 3
    assert tr.add_budget_week(add, [], SCHED, ledger=None) == 4            # without the ledger: the window's
    by_hand = [txn(1, "2026-11-09T09:00:00-08:00", [("drop", "Pat Garrett02", "Garrett", None)]),
               txn(2, "2026-11-09T09:01:00-08:00", [("add", "Desmond Bane", None, "Garrett")])]
    new, rep = ml.verify(make_world(now=at("2026-11-10", 0, 10), txs=by_hand, il_week=4), rows, [], run_id="r")
    assert [r["state"] for r in new if r["row"] == "state"] == ["applied"] and rep["window_adds"] == []


def _rulings(tmp_path, rulings):
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "TRANSACTION_RULINGS.json").write_text(json.dumps({"rulings": rulings}), encoding="utf-8")
    return tr.load_all(tmp_path, SCHED)


def test_a_window_add_matching_no_claim_is_asked_about_once_with_the_ruling_to_paste(tmp_path):
    txs = [txn(1, "2026-11-09T09:00:00-08:00", [("add", "Miles Bridges", None, "Hayden")], key="k.1"),
           txn(2, "2026-11-09T09:05:00-08:00", [("add", "Devin Booker", None, "Benton")], key="k.2")]
    w = make_world(now=at("2026-11-10", 0, 10), txs=txs, il_week=4)
    w.commissioner = "Nick"
    w.rulings = _rulings(tmp_path, [{"kind": "claim_week", "manager": "Benton", "player": "Devin Booker",
                                     "type": "add", "transaction_date": "2026-11-09", "claim_week": 3,
                                     "by": "Nick", "on": "2026-11-09", "reason": "ruled"}])
    new, rep = ml.verify(w, [], [], run_id="r")
    (flag,) = rep["window_adds"]                     # Benton's add is ruled already: not asked
    assert flag.startswith("WINDOW ADD Hayden: +Miles Bridges at 09:00 in the Mon 11-09 window (k.1)")
    assert "Needs a claim-week ruling?" in flag and flag in rep["flags"]
    ruling = json.loads(flag[flag.index("{"):flag.rindex("}") + 1])
    assert ruling == {"kind": "claim_week", "manager": "Hayden", "player": "Miles Bridges", "type": "add",
                      "transaction_date": "2026-11-09", "claim_week": 3, "by": "Nick", "on": "2026-11-10",
                      "reason": ruling["reason"]}
    assert _rulings(tmp_path / "x", [ruling])        # it loads as a ruling, as written
    again, rep2 = ml.verify(w, [], [r for r in new], run_id="r2")
    assert rep2["window_adds"] == [] and not [r for r in again if r["row"] == "window_add"]


def test_a_queued_window_move_is_not_asked_about():
    txs = [txn(1, "2026-11-09T00:05:00-08:00", [("add", "Miles Bridges", None, "Nick")], key="k.1")]
    rows = [{"row": "queue", "q": 1, "text": "Nick queue: +Miles Bridges -Pat Nick02",
             "parsed": {"manager": "Nick", "add": ["Miles Bridges"], "drop": ["Pat Nick02"], "il_place": [],
                        "il_activate": []}, "backup": None, "window": "2026-11-09", "window_week": 4}]
    w = make_world(now=at("2026-11-10", 0, 10), txs=txs, il_week=4)
    assert ml.window_add_questions(w, rows, [], stamp="s", run_id="r") == ([], [])


# =============================================================================
# bot_apply: the wiring
# =============================================================================

def test_bot_apply_runs_the_unblock_lines_with_the_configs_il_tags(tmp_path):
    import bot_apply as ba
    b = tmp_path / "engine"
    (b / "output").mkdir(parents=True)
    (b / "config").mkdir()
    (b / "config" / "league_config.json").write_text(json.dumps(
        {"commissioner": "Nick", "roster_moves": {"auto_apply": "on", "il_eligible_tags": ["O", "OFS", "Q", "D"]}}),
        encoding="utf-8")
    lines = [{"n": 1, "phase": "drop", "team": "Nick", "player": "Jordan Dale", "other": None, "entry": 101,
              "text": "Nick: drop Jordan Dale (first: allowed while blocked)", "unblock": True},
             {"n": 2, "phase": "il_activate", "team": "Nick", "player": "Dana Cole", "other": None, "entry": 101,
              "text": "Nick: activate Dana Cole from the IL slot (first: it clears the IL slot)", "unblock": True},
             {"n": 3, "phase": "add", "team": "Nick", "player": "Free Agent One", "other": None, "entry": 102,
              "text": "Nick: add Free Agent One"}]
    cl = {"schema": 1, "week": 8, "window": DAY, "closes": "2026-12-14T16:55-08:00", "built_at": "x",
          "run_id": "r1", "lines": lines, "stopped": [], "order": "...", "notes": []}
    (b / "output" / "move_checklist_week8.json").write_text(json.dumps(cl), encoding="utf-8")
    y = ViewTradeYahoo()
    y.tags = {}                                        # Dana Cole healthy in the IL slot: Nick is blocked
    page = FormPage(y)
    rec = ba.run(b, 8, now="2026-12-14T00:14:00-08:00",
                 session=yb.StorageState({"cookies": [{"name": "c", "value": "v", "domain": ".yahoo.com",
                                                       "path": "/"}], "origins": []}),
                 launcher=lambda s, d: page, read_roster=y.read_roster,
                 pairs=[("Jordan Dale", 1004), ("Dana Cole", 1003), ("Free Agent One", 9001)],
                 key_managers={v: k for k, v in TEAM_KEYS.items()}, confirm_reads=2, confirm_wait_s=0)
    assert [(x["n"], x["status"]) for x in rec["lines"]] == [(1, "applied"), (2, "applied"), (3, "applied")]
    assert "his IL slots are valid (API)" in rec["lines"][1]["reason"]


def test_pending_ids_prints_the_page_the_bot_would_open(tmp_path, monkeypatch):
    import bot_apply as ba
    b = tmp_path / "engine"
    (b / "config").mkdir(parents=True)
    (b / "config" / "league_config.json").write_text(json.dumps({"commissioner": "Nick", "roster_moves": {}}),
                                                     encoding="utf-8")
    import modules.data_loader as dl
    monkeypatch.setattr(dl, "team_key_managers", lambda base_path=None: {v: k for k, v in TEAM_KEYS.items()})

    class Team:
        def proposed_trades(self):
            return [{"transaction_key": "478.l.16778.pt.4"}]

    class Lg:
        def to_team(self, key):
            return Team()
    out = []
    assert ba.pending_ids(b, "unused", lg=Lg(), out=out.append) == 0
    assert out == ["pending trade 4: https://basketball.fantasysports.yahoo.com/nba/16778/1/viewtrade?trid=4"]
