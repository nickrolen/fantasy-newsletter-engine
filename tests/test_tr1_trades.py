"""TR1 (2026-12-19): the bot approves trades at the window
(claude/HANDOFF_TR1_BOT_APPROVES_TRADES_2026-12-19.md).

Pinned here, on made-up data only (the existing fakes' ids and the synthetic names):
  - the Trade: grammar with picks (move_ledger.parse, phone_entries round trip); every old
    form parses exactly as before (no "picks" key); each refusal;
  - the entry's pick checks (move_ledger.pick_checks, World.pick_holders on a made-up
    config/TRADES.json): the holder, the receiver already holding it, keeper rounds, a past
    draft, a draft the tracker doesn't hold, a pick an earlier pending trade already sends,
    a pick beyond the next draft;
  - verify: a trade with picks is applied only once its config/TRADES.json record exists;
  - the switch (approve_trades_mode, trade_phase_mode) and the shipped config ("off");
  - the exact match (match_pending) and every mismatch; trade_shows;
  - the trade phase in apply_lines against FAKE trade pages shaped like the recon's forms
    (made-up URLs and selectors: the real ones come from Nick's recon): off as before; on
    approves once and confirms, the teams carry on; the trade phase's dry run presses
    nothing; no confirmation is never pressed again; already approved; a mismatch; the
    unset (placeholder) pages stop two teams, never the run; the deadline; pending trades
    with no entry; non-trade lines unchanged;
  - the guard: only the approve control passes; deny, veto, cancel, another trade's approve
    and any other control raise; the router's trade write only in "on";
  - the record (trade_record): both shapes, picks moved, once, a hand-written row, a pick
    its giver doesn't hold; and every reader of config/TRADES.json reads the row;
  - bot_apply: the key required with a trade line (before anything starts), the issue's
    Trades section, record_trades.
"""
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from modules import move_ledger as ml                   # noqa: E402
from modules import phone_entries as pe                 # noqa: E402
from modules import trade_record as trd                 # noqa: E402
from modules import yahoo_bot as yb                     # noqa: E402
from test_move_ledger import make_world, at, enter      # noqa: E402
from test_bot_pages import (FormYahoo, FormPage, session, L, statuses, TEAM_KEYS, HOST, DAY)  # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
M4 = ["Nick", "Hayden", "Garrett", "Benton"]


# =============================================================================
# the grammar
# =============================================================================

def test_a_trade_with_picks_parses_with_the_owner_written():
    p = ml.parse("Trade: Nick gets James Harden, Jusuf Nurkic, 2027 4th (Garrett); "
                 "Garrett gets Trae Young, 2027 3rd", M4)
    assert p == {"kind": "trade", "sides": [
        {"manager": "Nick", "gets": ["James Harden", "Jusuf Nurkic"], "picks": ["2027 4th (Garrett)"]},
        {"manager": "Garrett", "gets": ["Trae Young"], "picks": ["2027 3rd (Nick)"]}]}
    # picks only, both ways (a pick swap); "round" after the ordinal, as the GM accepts
    p = ml.parse("Trade: Nick gets 2027 1st round (Benton); Benton gets 2027 1st (Nick)", M4)
    assert [s["gets"] for s in p["sides"]] == [[], []]
    assert [s["picks"] for s in p["sides"]] == [["2027 1st (Benton)"], ["2027 1st (Nick)"]]


@pytest.mark.parametrize("text,want", [
    ("Trade: Benton gets Tatum; Hayden gets Barnes",
     {"kind": "trade", "sides": [{"manager": "Benton", "gets": ["Tatum"]},
                                 {"manager": "Hayden", "gets": ["Barnes"]}]}),
    ("Trade: Nick gets James Harden, Jusuf Nurkic; Garrett gets Trae Young",
     {"kind": "trade", "sides": [{"manager": "Nick", "gets": ["James Harden", "Jusuf Nurkic"]},
                                 {"manager": "Garrett", "gets": ["Trae Young"]}]}),
    ("Nick move: -Jalen Smith",
     {"kind": "move", "manager": "Nick", "add": [], "drop": ["Jalen Smith"], "il_place": [], "il_activate": []}),
    ("Garrett move: +Dylan Harper",
     {"kind": "move", "manager": "Garrett", "add": ["Dylan Harper"], "drop": [], "il_place": [], "il_activate": []}),
    ("Nick move: +Chet Holmgren to IL",
     {"kind": "move", "manager": "Nick", "add": [], "drop": [], "il_place": [], "il_activate": [],
      "add_il": ["Chet Holmgren"]}),
])
def test_every_old_form_parses_exactly_as_before(text, want):
    assert ml.parse(text, M4) == want


@pytest.mark.parametrize("title", [
    "Trade: Nick gets James Harden, Jusuf Nurkic; Garrett gets Trae Young",
    "Trade: Nick gets James Harden, Jusuf Nurkic, 2027 4th (Garrett); Garrett gets Trae Young, 2027 3rd (Nick)",
    "Nick move: -Jalen Smith",
    "Garrett move: +Dylan Harper",
    "Injury: LaMelo Ball back 12/21",
])
def test_phone_titles_round_trip(title):
    p = pe.parse_title(title, M4)
    assert pe.format_title(p) == title


def test_the_forms_text_shows_the_pick_form():
    assert any("2027 4th (<Manager>)" in f and f.startswith("Trade:") for f in pe.FORMS)


@pytest.mark.parametrize("text,why", [
    ("Trade: Nick gets Harden, 2027 4th; Garrett gets Young", "never added to a player-only trade"),
    ("Trade: Nick gets Harden, 2027 4th, 2027 5th; Garrett gets Young, 2027 3rd", "Nick gets 2 and Garrett gets 1"),
    ("Trade: Nick gets 2027 4nd (Garrett); Garrett gets 2027 3rd", "4nd is not a round (write 4th)"),
    ("Trade: Nick gets 2027 (Garrett); Garrett gets 2027 3rd", "is not a pick"),
    ("Trade: Nick gets 2027 4th (Garrett); Garrett gets 2027 4th (Garrett)", "the same pick is named twice"),
    ("Trade: Nick gets 2027 4th (Bob); Garrett gets 2027 3rd", "'Bob' is not a manager"),
])
def test_each_pick_refusal(text, why):
    with pytest.raises(ml.EntryRefused, match=re.escape(why)):
        ml.parse(text, M4)


# =============================================================================
# the entry's pick checks
# =============================================================================

def trades_doc(own=None, trades=()):
    return {"_description": "made up", "trades": list(trades),
            "draft_pick_ownership": {"2026": {"1_Nick": "Benton"},
                                     "2027": dict(own if own is not None else {"3_Hayden": "Garrett"}),
                                     "2028": {}}}


def world_with(tmp_path, doc=None, **kw):
    w = make_world(**kw)
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "TRADES.json").write_text(json.dumps(doc or trades_doc(), indent=2), encoding="utf-8")
    w.trades_file = tmp_path / "config" / "TRADES.json"
    return w


def full(text, w):
    return ml.parse(text, w.managers)


def test_pick_checks_pass_and_note_a_chat_pick(tmp_path):
    w = world_with(tmp_path)
    lines = ml.pick_checks(w, full("Trade: Nick gets 2027 3rd (Hayden); Garrett gets 2027 3rd", w), [])
    assert lines[0].startswith("picks: 2027 3rd (Hayden): held by Garrett, to Nick; 2027 3rd (Nick): held by Nick")
    lines = ml.pick_checks(w, full("Trade: Nick gets 2028 2nd; Garrett gets 2028 2nd", w), [])
    assert "a draft beyond the next (2027): agreed in the chat only" in lines[1]


@pytest.mark.parametrize("text,why", [
    ("Trade: Nick gets 2027 3rd (Hayden); Benton gets 2027 3rd", "Benton doesn't hold Hayden's 2027 3rd: Garrett does"),
    ("Trade: Garrett gets 2027 3rd (Hayden); Nick gets 2027 2nd", "Garrett already holds Hayden's 2027 3rd"),
    ("Trade: Nick gets 2027 12th (Garrett); Garrett gets 2027 3rd", "keeper rounds can't be traded"),
    ("Trade: Nick gets 2026 2nd (Garrett); Garrett gets 2026 3rd", "the 2026 draft is already made"),
    ("Trade: Nick gets 2029 2nd (Garrett); Garrett gets 2029 3rd", "holds the 2027, 2028 drafts, not 2029"),
])
def test_pick_check_refusals(tmp_path, text, why):
    w = world_with(tmp_path)
    with pytest.raises(ml.EntryRefused, match=re.escape(why)):
        ml.pick_checks(w, full(text, w), [])


def test_a_pick_an_earlier_pending_trade_sends_is_not_sent_twice(tmp_path):
    w = world_with(tmp_path)
    earlier = {"id": 1, "kind": "trade", "parsed": full("Trade: Benton gets 2027 3rd (Nick); Nick gets 2027 3rd", w)}
    with pytest.raises(ml.EntryRefused, match=re.escape("Nick doesn't hold Nick's 2027 3rd: Benton does")):
        ml.pick_checks(w, full("Trade: Garrett gets 2027 3rd (Nick); Nick gets 2027 4th", w), [earlier])


def test_a_trade_without_picks_never_reads_the_trades_file(tmp_path):
    w = make_world()                                   # trades_file None: would raise if read
    rows = []
    row = enter(w, rows, "Trade: Benton gets Pat Nick01; Nick gets Alexander-Walker")
    assert "picks" not in row["parsed"]["sides"][0] and not any("pick" in c for c in row["checks"])


def test_a_trade_entry_with_picks_records_them_and_its_checks(tmp_path):
    w = world_with(tmp_path)
    rows = []
    row = enter(w, rows, "Trade: Benton gets Pat Nick01, 2027 3rd (Nick); Nick gets Alexander-Walker, 2027 2nd")
    assert row["parsed"]["sides"] == [
        {"manager": "Benton", "gets": ["Pat Nick01"], "picks": ["2027 3rd (Nick)"]},
        {"manager": "Nick", "gets": ["Nickeil Alexander-Walker"], "picks": ["2027 2nd (Benton)"]}]
    assert any(c.startswith("picks: ") for c in row["checks"])
    cl = ml.checklist(w, rows, [], 4)                  # the lines: players only, as before
    assert sorted(x["player"] for x in cl["lines"]) == ["Nickeil Alexander-Walker", "Pat Nick01"]
    item = ml.feed_item(ml.entries(rows)[0], "pending", at("2026-11-05"), date(2026, 11, 9))
    assert [p["text"] for p in item["parts"]] == ["Benton gets Pat Nick01, 2027 3rd (Nick)",
                                                  "Nick gets Nickeil Alexander-Walker, 2027 2nd (Benton)"]


# =============================================================================
# verify: the picks come from the record
# =============================================================================

def _txn(i, when, players):
    t = datetime.fromisoformat(when)
    return {"row": "transaction", "key": f"t.{i}", "id": i, "type": "trade", "status": "successful",
            "timestamp": int(t.timestamp()), "time": when, "league_day": t.date().isoformat(),
            "players": [{"name": n, "action": "trade", "from": {"type": "team", "manager": f},
                         "to": {"type": "team", "manager": to}} for n, f, to in players], "rulings": []}


def _verify_case(tmp_path, recorded):
    w0 = world_with(tmp_path)
    rows = []
    enter(w0, rows, "Trade: Benton gets Pat Nick01, 2027 3rd (Nick); Nick gets Alexander-Walker, 2027 2nd")
    if recorded:
        doc = trades_doc(trades=[{"trade_id": 1, "ledger_entry": 1, "week": 3}])
        (tmp_path / "config" / "TRADES.json").write_text(json.dumps(doc), encoding="utf-8")
    tx = _txn(1, "2026-11-09T08:00:00-08:00", [("Pat Nick01", "Nick", "Benton"),
                                               ("Nickeil Alexander-Walker", "Benton", "Nick")])
    w = world_with(tmp_path, doc=json.loads((tmp_path / "config" / "TRADES.json").read_text()),
                   now=at("2026-11-10", 0, 5), txs=[tx])
    return ml.verify(w, rows, [], run_id="r1")


def test_verify_waits_for_the_picks_record(tmp_path):
    new, rep = _verify_case(tmp_path, recorded=False)
    assert new == [] and "not recorded in config/TRADES.json yet" in rep["pending"][0]
    assert "ledger.py record-trade 1" in rep["flags"][0]


def test_verify_applies_a_trade_once_its_picks_are_recorded(tmp_path):
    new, rep = _verify_case(tmp_path, recorded=True)
    assert [(r["entry"], r["state"]) for r in new] == [(1, "applied")]
    assert "picks recorded (config/TRADES.json trade 1)" in new[0]["why"]


def test_verify_of_a_trade_without_picks_is_as_before():
    w0, rows = make_world(), []
    enter(w0, rows, "Trade: Benton gets Pat Nick01; Nick gets Alexander-Walker")
    tx = _txn(1, "2026-11-09T08:00:00-08:00", [("Pat Nick01", "Nick", "Benton"),
                                               ("Nickeil Alexander-Walker", "Benton", "Nick")])
    new, _rep = ml.verify(make_world(now=at("2026-11-10", 0, 5), txs=[tx]), rows, [], run_id="r1")
    assert [(r["entry"], r["state"], r["why"]) for r in new] == [(1, "applied", "matched in Yahoo")]


# =============================================================================
# the switch
# =============================================================================

def test_approve_trades_is_required_and_checked():
    with pytest.raises(KeyError, match="approve_trades is required"):
        yb.approve_trades_mode({"roster_moves": {"auto_apply": "on"}})
    with pytest.raises(ValueError):
        yb.approve_trades_mode({"roster_moves": {"approve_trades": "yes"}})
    for v in ("off", "dry_run", "on"):
        assert yb.approve_trades_mode({"roster_moves": {"approve_trades": v}}) == v


def test_the_trade_phase_never_presses_more_than_either_switch():
    t = yb.trade_phase_mode
    assert [t("on", "on"), t("on", "dry_run"), t("dry_run", "on"), t("on", "off"), t("off", "on")] == \
        ["on", "dry_run", "dry_run", "off", "off"]


def test_the_shipped_config_has_the_key_on_with_the_pages_filled():
    """TR2 (12-21): TRADE_PAGES filled from Nick's recon; approve_trades dry_run for the 12-28 window
    (TR1 shipped it off, with placeholder pages); on since 2027-01-01 (Nick)."""
    c = json.loads((ROOT / "config" / "league_config.json").read_text(encoding="utf-8"))
    assert yb.approve_trades_mode(c) == "on" and "_approve_trades" in c["roster_moves"]
    assert yb.BotPages().trades_ready()
    assert not any(isinstance(v, yb.Placeholder) for v in yb.TRADE_PAGES.values())


# =============================================================================
# the exact match
# =============================================================================

K1, K2, K3, K4 = (TEAM_KEYS[m] for m in ("Nick", "Hayden", "Garrett", "Benton"))
ENTRY = {"id": 5, "kind": "trade", "text": "Trade: Nick gets Nikola Jokic, 2027 4th (Garrett); "
         "Garrett gets Tyler Brook, 2027 3rd (Nick)", "claim_week": 8, "window": DAY,
         "claimed_at": "2026-12-10T18:00:00-08:00",
         "parsed": {"sides": [{"manager": "Nick", "gets": ["Nikola Jokic"], "picks": ["2027 4th (Garrett)"]},
                              {"manager": "Garrett", "gets": ["Tyler Brook"], "picks": ["2027 3rd (Nick)"]}]}}


def ctx(mode="on", entries=None, deadline=date(2027, 3, 4), ids=None, problems=None):
    return yb.TradeContext(mode=mode, entries=entries if entries is not None else {5: ENTRY},
                           ids=ids if ids is not None else {"Nikola Jokic": "3001", "Tyler Brook": "1002"},
                           id_problems=problems or {}, next_draft=2027, deadline=deadline,
                           window_day=date.fromisoformat(DAY))


def pend(tid="77", nick=("3001",), garrett=("1002",), npicks=((4, K3),), gpicks=((3, K1),), drops=None,
         teams=(K1, K3)):
    return yb.PendingTrade(trade_id=tid, teams=teams,
                           gets={K1: {"players": frozenset(nick), "picks": frozenset(npicks)},
                                 K3: {"players": frozenset(garrett), "picks": frozenset(gpicks)}},
                           drops=drops or {}, text=f"pending {tid}")


def expected():
    exp, why = yb.expected_trade(ENTRY, TEAM_KEYS, ctx())
    assert why == ""
    return exp


def test_the_exact_match():
    p, why = yb.match_pending(expected(), [pend(), pend("88", teams=(K2, K4))])
    assert p.trade_id == "77" and why == ""


@pytest.mark.parametrize("p,why", [
    (pend(nick=("3001", "3002")), "Nick gets 2 player(s) and 1 pick(s) in Yahoo, 1 and 1 in the entry"),
    (pend(gpicks=()), "Garrett gets 1 player(s) and 0 pick(s) in Yahoo, 1 and 1 in the entry"),
    (pend(npicks=((5, K3),)), "(different ones)"),
    (pend(drops={K1: frozenset({"1004"})}), "carries a drop for Nick"),
    (pend(teams=(K1, K2)), "no pending trade between Nick and Garrett"),
])
def test_each_mismatch_is_no_match(p, why):
    got, reason = yb.match_pending(expected(), [p])
    assert got is None and why in reason


def test_two_exact_matches_is_no_match():
    got, why = yb.match_pending(expected(), [pend("77"), pend("78")])
    assert got is None and "2 pending trades in Yahoo match the entry exactly (77, 78)" in why


def test_a_pick_beyond_the_next_draft_is_not_expected_in_yahoo():
    e = json.loads(json.dumps(ENTRY))
    e["parsed"]["sides"][0]["picks"].append("2028 2nd (Garrett)")
    e["parsed"]["sides"][1]["picks"].append("2028 2nd (Nick)")
    exp, _ = yb.expected_trade(e, TEAM_KEYS, ctx(entries={5: e}))
    assert exp["chat_picks"] == ["2028 2nd (Garrett)", "2028 2nd (Nick)"]
    assert yb.match_pending(exp, [pend()])[0].trade_id == "77"


def test_a_player_with_no_id_is_no_match_and_says_so():
    exp, why = yb.expected_trade(ENTRY, TEAM_KEYS, ctx(ids={"Nikola Jokic": "3001"},
                                                       problems={"Tyler Brook": "Tyler Brook has no Yahoo id"}))
    assert exp is None and "Tyler Brook has no Yahoo id" in why


# =============================================================================
# fake trade pages (made up, shaped like the recon's forms: a POST form per trade)
# =============================================================================

PENDING = HOST + "/nba/16778/pendingtrades"


def reader(html, team_keys):
    out = []
    for d in json.loads(html):
        out.append(yb.PendingTrade(
            trade_id=d["id"], teams=tuple(d["teams"]),
            gets={k: {"players": frozenset(v["players"]), "picks": frozenset(tuple(p) for p in v["picks"])}
                  for k, v in d["gets"].items()},
            drops={k: frozenset(v) for k, v in (d.get("drops") or {}).items()}, text=d.get("text", "")))
    return out


FAKE_TRADE_PAGES = {
    "allowed_url_patterns": [re.escape(HOST) + r"/nba/{league_id}/pendingtrades(?:/\d+)?"],
    "landing_url_patterns": [re.escape(HOST) + r"/nba/{league_id}/pendingtrades\?done=1"],
    "write_url_patterns": [re.escape(HOST) + r"/nba/{league_id}/pendingtrades/\d+"],
    "pending_page": HOST + "/nba/{league_id}/pendingtrades",
    "pending_marker": "form#pending-trades",
    "reader": reader,
    "approve_page": HOST + "/nba/{league_id}/pendingtrades/{trade_id}",
    "approve_marker": "form#trade-{trade_id}",
    "approve_steps": [],
    "approve_submit": 'form#trade-{trade_id} button[name="approve"]',
}
OTHER_CONTROLS = ['form#trade-77 button[name="deny"]', 'form#trade-77 button[name="veto"]',
                  'form#trade-77 a.cancel-trade', 'form#trade-77 button[name="reject"]',
                  'form#trade-88 button[name="approve"]', 'form#trade-77 button[name="save"]', "#delete-team"]


class TradeYahoo(FormYahoo):
    def __init__(self, pending=None):
        super().__init__()
        self.pending = pending if pending is not None else [_pd()]
        self.approved = []


def _pd(tid="77", nick=("3001",), garrett=("1002",), drops=None):
    return {"id": tid, "teams": [K1, K3], "text": f"Nick \u21c4 Garrett ({tid})",
            "gets": {K1: {"players": list(nick), "picks": [[4, K3]]},
                     K3: {"players": list(garrett), "picks": [[3, K1]]}}, "drops": drops or {}}


class TradePage(FormPage):
    """The recon's three forms (FormPage), plus the made-up trade pages."""

    def __init__(self, y, *, no_effect_trade=False, **kw):
        super().__init__(y, **kw)
        self.no_effect_trade = no_effect_trade
        self.trade_page = None

    def goto(self, url):
        m = re.fullmatch(re.escape(PENDING) + r"(?:/(\d+))?", url)
        if not m:
            self.trade_page = None
            return super().goto(url)
        self.navigations.append(url)
        self._url, self.trade_page = url, ("list" if m.group(1) is None else m.group(1))

    def content(self):
        assert self.trade_page == "list"
        return json.dumps(self.y.pending)

    def has(self, sel):
        if self.trade_page is None:
            return super().has(sel)
        if sel == "form#pending-trades":
            return self.trade_page == "list"
        m = re.fullmatch(r'form#trade-(\d+)(?: (.+))?', sel)
        assert m, f"a selector the fake trade pages don't have: {sel}"
        here = self.trade_page == m.group(1) and any(d["id"] == m.group(1) for d in self.y.pending)
        return here and (m.group(2) in (None, 'button[name="approve"]', 'button[name="deny"]'))

    def submit(self, sel):
        if self.trade_page is None:
            return super().submit(sel)
        m = re.fullmatch(r'form#trade-(\d+) button\[name="approve"\]', sel)
        assert m, sel
        self.submits.append(("trade", m.group(1)))
        d = next(x for x in self.y.pending if x["id"] == m.group(1))
        if not self.no_effect_trade:
            self.y.pending.remove(d)
            self.y.approved.append(d["id"])
            team = {K1: "Nick", K3: "Garrett"}
            for k, other in ((K1, K3), (K3, K1)):
                for pid in d["gets"][k]["players"]:
                    slot = self.y.rosters[team[other]].pop(pid)
                    self.y.rosters[team[k]][pid] = slot
        self._url = PENDING + "?done=1"


def trade_bot(tmp_path, y, mode="on", trade_mode="on", pages=FAKE_TRADE_PAGES, **knobs):
    page = TradePage(y, **knobs)
    decisions = []

    def launcher(storage, decide):
        decisions.append(decide)
        return page
    b = yb.YahooBot(mode=mode, team_keys=TEAM_KEYS, out_dir=tmp_path / "shots", launcher=launcher,
                    window_date=DAY, trade_mode=trade_mode, trade_pages=pages)
    b.open_session(session())
    return b, page, decisions


def T(n, team, player, other, entry=5):
    return {"n": n, "team": team, "phase": "trade", "player": player, "other": other, "entry": entry,
            "text": f"{team} gets {player} from {other} (trade)"}


LINES = [L(1, "Hayden", "drop", "Lee Fox", "2002"), T(2, "Nick", "Nikola Jokic", "Garrett"),
         T(3, "Garrett", "Tyler Brook", "Nick"), L(4, "Garrett", "add", "Free Agent One", "9001"),
         L(5, "Nick", "add", "Free Agent Two", "9002")]


def apply(lines, mode, y, b, trades):
    return yb.apply_lines(lines, mode, y.read_roster, b, sleep=lambda s: None, confirm_reads=3,
                          confirm_wait_s=0, trades=trades)


# =============================================================================
# the trade phase
# =============================================================================

def test_off_is_g3as_behaviour_exactly(tmp_path):
    y = TradeYahoo()
    b, page, _ = trade_bot(tmp_path, y, trade_mode="off")
    res = apply(LINES, "on", y, b, None)
    assert statuses(res) == [(1, "applied"), (2, "stopped"), (3, "stopped"), (4, "not_reached"), (5, "not_reached")]
    assert res.lines[1].reason == "a person applies this line (trades are not one of the bot's five actions)"
    assert ("trade", "77") not in page.submits and y.pending and set(res.to_dict()) == \
        {"mode", "session_expired", "aborted", "lines"}


def test_on_approves_the_exact_match_once_confirms_and_the_teams_carry_on(tmp_path):
    y = TradeYahoo()
    b, page, _ = trade_bot(tmp_path, y)
    res = apply(LINES, "on", y, b, ctx())
    assert statuses(res) == [(1, "applied"), (2, "applied"), (3, "applied"), (4, "applied"), (5, "applied")]
    assert [s for s in page.submits if s[0] == "trade"] == [("trade", "77")]
    assert res.approved == [5] and y.approved == ["77"]
    assert "approved and confirmed through the API" in res.lines[1].reason
    assert "approved at line 2" in res.lines[2].reason
    assert "3001" in y.rosters["Nick"] and "1002" in y.rosters["Garrett"]
    assert res.pending == [] and res.to_dict()["approved"] == [5]


def test_the_trade_phases_dry_run_presses_nothing_and_stops_both_teams(tmp_path):
    y = TradeYahoo()
    b, page, decisions = trade_bot(tmp_path, y, trade_mode="dry_run")
    res = apply(LINES, "on", y, b, ctx(mode="dry_run"))
    assert statuses(res) == [(1, "applied"), (2, "stopped"), (3, "not_reached"), (4, "not_reached"),
                             (5, "not_reached")]
    assert res.lines[1].reason.startswith("dry run: Yahoo's pending trade 77 matches entry 5; the approve "
                                          "was walked, not pressed")
    assert not any(s[0] == "trade" for s in page.submits) and y.pending and res.approved == []
    assert any("trade_77_at_approve" in p.name for p in res.lines[1].screenshots)
    # the router: no trade write in the trade phase's dry run
    assert decisions[0]("POST", PENDING + "/77", False) == "abort"


def test_under_auto_apply_dry_run_nothing_is_pressed_whatever_approve_trades_says(tmp_path):
    y = TradeYahoo()
    b, page, _ = trade_bot(tmp_path, y, mode="dry_run", trade_mode="on")
    assert b.trade_mode == "dry_run"
    res = apply(LINES, "dry_run", y, b, ctx())
    assert res.lines[1].status == "stopped" and page.submits == [] and y.pending


def test_no_confirmation_is_never_pressed_again(tmp_path):
    y = TradeYahoo()
    b, page, _ = trade_bot(tmp_path, y, no_effect_trade=True)
    res = apply(LINES, "on", y, b, ctx())
    assert statuses(res)[1:4] == [(2, "stopped"), (3, "not_reached"), (4, "not_reached")]
    assert "approved, but the API does not show the trade" in res.lines[1].reason
    assert [s for s in page.submits if s[0] == "trade"] == [("trade", "77")] and res.approved == []


def test_already_approved_by_hand_is_skipped_and_the_teams_carry_on(tmp_path):
    y = TradeYahoo(pending=[])
    for pid, a, bm in (("3001", "Garrett", "Nick"), ("1002", "Nick", "Garrett")):
        y.rosters[bm][pid] = y.rosters[a].pop(pid)
    b, page, _ = trade_bot(tmp_path, y)
    res = apply(LINES, "on", y, b, ctx())
    assert statuses(res) == [(1, "applied"), (2, "skipped_already"), (3, "skipped_already"), (4, "applied"),
                             (5, "applied")]
    assert res.approved == [] and not any(u.startswith(PENDING + "/") for u in page.navigations)


def test_part_of_the_trade_in_yahoo_stops_both_teams(tmp_path):
    y = TradeYahoo()
    y.rosters["Nick"]["3001"] = y.rosters["Garrett"].pop("3001")
    b, page, _ = trade_bot(tmp_path, y)
    res = apply(LINES, "on", y, b, ctx())
    assert res.lines[1].status == "stopped" and "part of the trade" in res.lines[1].reason
    assert page.submits == [("Hayden", "commishdropplayer")]


def test_a_mismatch_stays_pending_stops_both_teams_and_says_what_yahoo_shows(tmp_path):
    y = TradeYahoo(pending=[_pd(nick=("3001", "2001"))])
    b, page, _ = trade_bot(tmp_path, y)
    res = apply(LINES, "on", y, b, ctx())
    assert statuses(res)[1:] == [(2, "stopped"), (3, "not_reached"), (4, "not_reached"), (5, "not_reached")]
    assert "Nick gets 2 player(s) and 1 pick(s) in Yahoo, 1 and 1 in the entry" in res.lines[1].reason
    assert y.pending and not any(s[0] == "trade" for s in page.submits)
    assert res.pending == ["pending in Yahoo, matched to no entry: Nick \u21c4 Garrett (77)"]


def test_a_drop_attached_to_the_yahoo_trade_is_no_match(tmp_path):
    y = TradeYahoo(pending=[_pd(drops={K1: ["1004"]})])
    b, page, _ = trade_bot(tmp_path, y)
    res = apply(LINES, "on", y, b, ctx())
    assert res.lines[1].status == "stopped" and "carries a drop for Nick" in res.lines[1].reason


def test_unset_trade_pages_stop_the_two_teams_never_the_run(tmp_path):
    y = TradeYahoo()
    b, page, _ = trade_bot(tmp_path, y, pages=yb.placeholder_trade_pages())   # TR1's unset table
    res = apply(LINES, "on", y, b, ctx())
    assert statuses(res) == [(1, "applied"), (2, "stopped"), (3, "not_reached"), (4, "not_reached"),
                             (5, "not_reached")]
    assert "is not filled in yet" in res.lines[1].reason and "bot_recon.py --label pending_trades" in \
        res.lines[1].reason
    assert res.aborted == "" and res.session_expired == ""


def test_hayden_carries_on_when_the_trade_stops(tmp_path):
    y = TradeYahoo()
    b, page, _ = trade_bot(tmp_path, y, pages=None)
    lines = [T(1, "Nick", "Nikola Jokic", "Garrett"), T(2, "Garrett", "Tyler Brook", "Nick"),
             L(3, "Hayden", "drop", "Lee Fox", "2002")]
    res = apply(lines, "on", y, b, ctx())
    assert statuses(res) == [(1, "stopped"), (2, "not_reached"), (3, "applied")]


def test_after_the_deadline_nothing_is_approved(tmp_path):
    y = TradeYahoo()
    b, page, _ = trade_bot(tmp_path, y)
    res = apply(LINES, "on", y, b, ctx(deadline=date(2026, 12, 1)))
    assert "after the trade deadline" in res.lines[1].reason and not any(s[0] == "trade" for s in page.submits)


def test_the_other_side_stopped_first_means_no_approval(tmp_path):
    y2 = TradeYahoo()
    b2, page2, _ = trade_bot(tmp_path / "b", y2)
    lines = [L(1, "Garrett", "drop", "Nikola Jokic", "3001"), T(2, "Nick", "Nikola Jokic", "Garrett"),
             T(3, "Garrett", "Tyler Brook", "Nick")]
    res = yb.apply_lines(lines, "on", lambda t: (_ for _ in ()).throw(RuntimeError("down")) if t == "Garrett"
                         else y2.read_roster(t), b2, sleep=lambda s: None, confirm_reads=1, confirm_wait_s=0,
                         trades=ctx())
    assert res.lines[0].status == "stopped" and res.lines[1].status == "stopped"
    assert "the trade's other side stopped first" in res.lines[1].reason
    assert not any(s[0] == "trade" for s in page2.submits)


def test_pending_trades_with_no_entry_are_listed_and_left_alone(tmp_path):
    other = _pd("90")
    other["teams"] = [TEAM_KEYS["Hayden"], TEAM_KEYS["Benton"]]
    other["text"] = "Hayden \u21c4 Benton (90)"
    y = TradeYahoo(pending=[_pd(), other])
    b, page, _ = trade_bot(tmp_path, y)
    res = apply(LINES, "on", y, b, ctx())
    assert res.approved == [5]
    assert res.pending == ["pending in Yahoo, matched to no entry: Hayden \u21c4 Benton (90)"]
    assert any(d["id"] == "90" for d in y.pending)


def test_a_window_with_no_trade_line_is_unchanged_by_the_trade_context(tmp_path):
    lines = [L(1, "Hayden", "drop", "Lee Fox", "2002"), L(2, "Nick", "add", "Free Agent Two", "9002")]
    y1, y2 = TradeYahoo(pending=[]), TradeYahoo(pending=[])
    b1, _p1, _ = trade_bot(tmp_path / "a", y1, trade_mode="off")
    b2, _p2, _ = trade_bot(tmp_path / "b", y2, pages=None)
    r1 = apply(lines, "on", y1, b1, None)
    r2 = apply(lines, "on", y2, b2, ctx())
    assert [(x.n, x.status, x.reason) for x in r1.lines] == [(x.n, x.status, x.reason) for x in r2.lines]


# =============================================================================
# the guard: only the approve, only this trade, only in "on"
# =============================================================================

def test_only_the_approve_control_passes_the_guard():
    al = yb.Allowlist(yb.BotPages(None, FAKE_TRADE_PAGES), TEAM_KEYS, trade_mode="on")
    f = {"league_id": "16778", "trade_id": "77"}
    al.check_approve_submit('form#trade-77 button[name="approve"]', f)
    for sel in OTHER_CONTROLS:
        with pytest.raises(yb.NotAllowed):
            al.check_approve_submit(sel, f)
    for mode in ("off", "dry_run"):
        with pytest.raises(yb.NotAllowed):
            yb.Allowlist(yb.BotPages(None, FAKE_TRADE_PAGES), TEAM_KEYS, trade_mode=mode).check_approve_submit(
                'form#trade-77 button[name="approve"]', f)


def test_a_table_naming_a_deny_control_is_refused():
    bad = dict(FAKE_TRADE_PAGES, approve_submit='form#trade-{trade_id} button[name="deny"]')
    with pytest.raises(yb.BotNotConfigured, match="never denies"):
        yb.BotPages(None, bad).trades()
    bad = dict(FAKE_TRADE_PAGES, approve_steps=[{"do": "click", "selector": "form#x button.veto"}])
    with pytest.raises(yb.BotNotConfigured):
        yb.BotPages(None, bad).trades()


def test_the_trade_pages_pass_only_while_the_trade_phase_is_on():
    url = PENDING + "/77"
    for mode, page, write in (("off", False, False), ("dry_run", True, False), ("on", True, True)):
        al = yb.Allowlist(yb.BotPages(None, FAKE_TRADE_PAGES), TEAM_KEYS, trade_mode=mode)
        assert (al.allows(url), al.allows_write(url)) == (page, write), mode
    al = yb.Allowlist(yb.BotPages(), TEAM_KEYS, trade_mode="on")          # the real, unset table
    assert not al.allows(url) and not al.allows_write(url)


def test_the_approve_on_the_driver_refuses_another_control(tmp_path):
    y = TradeYahoo()
    b, page, _ = trade_bot(tmp_path, y)
    b.page.goto(PENDING + "/77")
    for sel in OTHER_CONTROLS:
        with pytest.raises(yb.NotAllowed):
            b.page.submit_approve(sel, {"league_id": "16778", "trade_id": "77"})
    assert page.submits == [] and b.submits == 0


# =============================================================================
# the record and its readers
# =============================================================================

def base_with(tmp_path, doc=None):
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "TRADES.json").write_text(json.dumps(doc or trades_doc(), indent=2), encoding="utf-8")
    return tmp_path


TEAMS = {"Nick": "Luka One", "Hayden": "Team Two", "Garrett": "Team Three", "Benton": "Team Four"}
WHEN = datetime(2026, 12, 14, 0, 9, tzinfo=LA)


def rec(base, entry=ENTRY, **kw):
    return trd.record(base, entry, approved_at=WHEN, teams=TEAMS, managers=M4, season="2026-27", **kw)


def test_the_record_writes_both_shapes_and_moves_the_picks_once(tmp_path):
    base = base_with(tmp_path)
    r = rec(base)
    assert r["status"] == "written"
    doc = json.loads((base / "config" / "TRADES.json").read_text(encoding="utf-8"))
    row = doc["trades"][0]
    assert row["side_a"] == {"manager": "Nick", "sent_players": ["Tyler Brook"], "sent_picks": ["2027 3rd (Nick)"]}
    assert row["side_b"] == {"manager": "Garrett", "sent_players": ["Nikola Jokic"],
                             "sent_picks": ["2027 4th (Garrett)"]}
    assert (row["week"], row["date"], row["ledger_entry"], row["season"]) == (8, "2026-12-14", 5, "2026-27")
    assert row["picks"] == {"Nick": ["2027 3rd (Nick)"], "Garrett": ["2027 4th (Garrett)"]}
    assert {(p["player_name"], p["from_manager"], p["to_manager"]) for p in row["players"]} == \
        {("Tyler Brook", "Nick", "Garrett"), ("Nikola Jokic", "Garrett", "Nick")}
    assert doc["draft_pick_ownership"]["2027"] == {"3_Hayden": "Garrett", "3_Nick": "Garrett", "4_Garrett": "Nick"}
    before = (base / "config" / "TRADES.json").read_bytes()
    assert rec(base)["status"] == "already" and (base / "config" / "TRADES.json").read_bytes() == before


def test_a_pick_back_with_its_original_owner_loses_its_key(tmp_path):
    base = base_with(tmp_path)
    e = json.loads(json.dumps(ENTRY))
    e["parsed"]["sides"][0]["picks"] = ["2027 3rd (Hayden)"]       # Nick gets Hayden's 3rd from Garrett
    e["parsed"]["sides"][1]["picks"] = ["2027 3rd (Nick)"]
    rec(base, e)
    e2 = json.loads(json.dumps(ENTRY))
    e2.update(id=6, claim_week=9)
    e2["parsed"]["sides"] = [{"manager": "Hayden", "gets": [], "picks": ["2027 3rd (Hayden)"]},
                             {"manager": "Nick", "gets": [], "picks": ["2027 3rd (Hayden)"]}]
    with pytest.raises(trd.TradeRecordError):                       # Hayden doesn't hold Hayden's 3rd
        rec(base, e2)
    e2["parsed"]["sides"] = [{"manager": "Hayden", "gets": [], "picks": ["2027 3rd (Hayden)"]},
                             {"manager": "Nick", "gets": [], "picks": ["2027 5th (Hayden)"]}]
    rec(base, e2)
    own = json.loads((base / "config" / "TRADES.json").read_text())["draft_pick_ownership"]["2027"]
    assert "3_Hayden" not in own and own["5_Hayden"] == "Nick"


def test_a_pick_its_giver_doesnt_hold_writes_nothing(tmp_path):
    base = base_with(tmp_path, trades_doc(own={"4_Garrett": "Benton"}))
    before = (base / "config" / "TRADES.json").read_bytes()
    with pytest.raises(trd.TradeRecordError, match="Garrett doesn't hold Garrett's 2027 4th: Benton does"):
        rec(base)
    assert (base / "config" / "TRADES.json").read_bytes() == before


def test_a_hand_written_row_for_the_same_week_and_pair_is_not_doubled(tmp_path):
    hand = {"trade_id": 1, "week": 8, "date": "Dec 7 - Dec 13",
            "side_a": {"manager": "Garrett", "sent_players": [], "sent_picks": []},
            "side_b": {"manager": "Nick", "sent_players": [], "sent_picks": []}}
    base = base_with(tmp_path, trades_doc(trades=[hand]))
    r = rec(base)
    assert r["status"] == "already" and "written by hand or by format_stats_report" in r["why"]


def test_format_stats_reports_own_sync_adds_nothing_after_the_record(tmp_path):
    import format_stats_report as fsr
    base = base_with(tmp_path)
    rec(base)
    wc = tmp_path / "data" / "weeklycontextinput_week8.json"
    wc.parent.mkdir()
    wc.write_text(json.dumps({"week": 8, "date_range": "Dec 7 - Dec 13", "trades": [
        {"manager_a": "Nick", "sends_a": ["Tyler Brook", "2027 3rd round pick"],
         "manager_b": "Garrett", "sends_b": ["Nikola Jokic", "2027 4th round pick"]}]}), encoding="utf-8")
    before = (base / "config" / "TRADES.json").read_bytes()
    assert fsr.sync_weekly_trades_to_trades_json(base, 8) == 0
    assert (base / "config" / "TRADES.json").read_bytes() == before


def test_every_reader_reads_the_recorded_row(tmp_path):
    base = base_with(tmp_path)
    rec(base)
    doc = json.loads((base / "config" / "TRADES.json").read_text(encoding="utf-8"))
    row = doc["trades"][0]
    from modules import gm_snapshot, trade_picks
    from modules.hub_v2 import league, manager
    import rollup_season_to_history as R
    # the pick tracker's one reader
    dp = gm_snapshot.draft_picks(base, M4, "2026-27")
    assert {(x["round"], x["from"], x["owner"]) for x in dp["drafts"]["2027"]["changed_hands"]} == \
        {(3, "Hayden", "Garrett"), (3, "Nick", "Garrett"), (4, "Garrett", "Nick")}
    # H56's labels
    lp = trade_picks.label_picks(row, "2026-27")
    assert {(p["original_manager"], p["from_manager"], p["to_manager"], p["round"]) for p in lp} == \
        {("Nick", "Nick", "Garrett", 3), ("Garrett", "Garrett", "Nick", 4)}
    # the rollup (keeper_history, team_stats) and the player cards: side_a / side_b
    built = R.build_trades("2026-27", doc, {"manager_to_team": TEAMS})
    assert built[0]["picks"] == {"Nick": ["2027 3rd (Nick)"], "Garrett": ["2027 4th (Garrett)"]}
    from modules.player_card_builder import _flatten_trade_players
    assert {(p["player_name"], p["to_manager"]) for p in _flatten_trade_players(row)} == \
        {("Tyler Brook", "Garrett"), ("Nikola Jokic", "Nick")}
    # the hub: History > Trades, the manager page, the odds chart's marker
    assert manager._trades({"all_trades": [], "trades_now": doc["trades"]}) == \
        [{"season": "2026-27", "date": "2026-12-14", "a": "Nick", "b": "Garrett"}]
    out = league.trades({"all_trades": [], "trades_now": doc["trades"], "all_drafts": [], "draft_current": {},
                         "season": "2026-27"})
    assert out is not None
    assert league._trade_moment(row, "2026-27", LA) == datetime.fromtimestamp(row["timestamp"], LA)
    assert league._trade_date(row, "2026-27")[0] == "2026-12-14"
    # the GM's scout
    from modules import gm_scout
    t = gm_scout._trades(base, "Nick")
    assert t["partners"]["Garrett"]["trades"] == 1


# =============================================================================
# bot_apply
# =============================================================================

def _cl(tmp_path, lines, cfg):
    b = tmp_path / "b"
    (b / "output").mkdir(parents=True)
    (b / "config").mkdir()
    (b / "config" / "league_config.json").write_text(json.dumps(cfg), encoding="utf-8")
    (b / "output" / "move_checklist_week8.json").write_text(json.dumps(
        {"schema": 1, "week": 8, "window": DAY, "closes": DAY + "T18:55:00-08:00", "built_at": DAY + "T00:05:00",
         "run_id": "r", "lines": lines, "stopped": [], "queue": None}), encoding="utf-8")
    return b


def test_bot_apply_refuses_a_trade_line_without_the_key_before_anything_starts(tmp_path):
    import bot_apply as ba
    cfg = {"commissioner": "Nick", "roster_moves": {"auto_apply": "on"}}
    b = _cl(tmp_path, [T(1, "Nick", "Nikola Jokic", "Garrett")], cfg)
    with pytest.raises(KeyError, match="approve_trades is required"):
        ba.run(b, 8, now=DAY + "T00:10:00", cfg=cfg, session=session(), read_roster=lambda t: {},
               pairs=[], key_managers={v: k for k, v in TEAM_KEYS.items()})
    assert not ba.result_path(b, 8).exists()


def test_the_issue_has_a_trades_section_only_when_the_trade_phase_ran():
    import bot_apply as ba
    base = {"schema": 1, "week": 8, "window": DAY, "mode": "on", "phase": "window", "status": "done",
            "started_at": DAY + "T00:02:00-08:00", "lines": [], "checklist_stopped": [], "queue_stopped": []}
    body = ba.issue_body(base, run_url="R", repo_url="U")
    assert "**Trades**" not in body
    rec_ = dict(base, approve_trades="dry_run", trade_phase="dry_run",
                trades=[{"entry": 5, "status": "stopped", "reason": "dry run: Yahoo's pending trade 77 matches"}],
                pending=["pending in Yahoo, matched to no entry: Hayden \u21c4 Benton (90)"],
                trade_records=[{"entry": 6, "status": "failed", "why": "TradeRecordError: x"}],
                trade_notes=["entry 7 (Trade: ...): picks only, so the checklist has no line"])
    body = ba.issue_body(rec_, run_url="R", repo_url="U")
    assert "**Trades** (`roster_moves.approve_trades` = `dry_run`" in body
    assert "- entry 5: **left for a person** -- dry run: Yahoo's pending trade 77 matches" in body
    assert "Hayden \u21c4 Benton (90): left alone (post its entry, or deny it yourself)" in body
    assert "`python scripts\\ledger.py record-trade 6`" in body and "entry 7 (Trade: ...): picks only" in body


def test_record_trades_records_once_and_never_raises(tmp_path):
    import bot_apply as ba
    base = base_with(tmp_path)
    c = ctx()
    out = ba.record_trades(base, c, [5], now=DAY + "T00:10:00", week=8)
    assert out[0]["status"] == "written"
    assert ba.record_trades(base, c, [5], now=DAY + "T00:10:00", week=8)[0]["status"] == "already"
    bad = ctx(entries={5: dict(ENTRY, kind="move")})
    assert ba.record_trades(base, bad, [5], now=DAY + "T00:10:00", week=8)[0]["status"] == "failed"
