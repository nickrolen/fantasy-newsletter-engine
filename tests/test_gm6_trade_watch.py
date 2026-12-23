"""GM6 s.5: the watch on Yahoo's pending trades (modules/trade_watch, scripts/trade_watch_issue, the nightly's step).
Made-up data and a fake API. The read has never run on a real pending trade: these pin what it does with the fields
it expects, and that anything else is reported by its number."""
import json
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts", ROOT / "tests"):
    sys.path.insert(0, str(p))

import trade_watch_issue as twi                                                 # noqa: E402
from modules import move_ledger as ml, nightly, trade_watch as tw               # noqa: E402
from test_bot_pages import TEAM_KEYS                                            # noqa: E402
from test_move_ledger import make_world, at, enter, M                           # noqa: E402

CFG = {"review_days": 7, "lead_days": 2}
KEYS = dict(TEAM_KEYS)
PAGE = lambda i: f"https://y.test/viewtrade?trid={i}"


def row(n, a="Nick", b="Garrett", gives=("Pat Nick01",), gets=("Pat Garrett01",), status="accepted", **kw):
    return {"transaction_key": f"478.l.16778.pt.{n}", "status": status, "trader_team_key": KEYS[a],
            "tradee_team_key": KEYS[b], "trader_players": [{"name": x, "player_id": 1} for x in gives],
            "tradee_players": [{"name": x, "player_id": 2} for x in gets], **kw}


class Lg:
    def __init__(self, rows, boom=None):
        self.rows, self.boom, self.asked = rows, boom, []

    def to_team(self, key):
        self.asked.append(key)
        if self.boom:
            raise self.boom
        return NS(proposed_trades=lambda: [r for r in self.rows if key in (r.get("trader_team_key"),
                                                                           r.get("tradee_team_key"))] or
                  ([r for r in self.rows if "trader_team_key" not in r] if key == KEYS["Nick"] else []))


def see(rows=(), ledger=(), now=None, prior=None, **kw):
    w = make_world(now=now or at("2026-11-05", 0, 5), **kw)
    return tw.watch(w, list(ledger), [], tw.read(Lg(list(rows)), KEYS), CFG, team_keys=KEYS, prior=prior,
                    commissioner="Nick", next_draft=2027, page=PAGE)


def keys(b):
    return [x["key"] for x in b["items"]]


TRADE = "Trade: Nick gets Pat Garrett01; Garrett gets Pat Nick01"


def test_the_config_is_required_and_the_patch_has_it():
    patch = json.loads((ROOT / "_to_delete" / "gm6" / "config_patch.json").read_text(encoding="utf-8")) \
        if (ROOT / "_to_delete" / "gm6" / "config_patch.json").is_file() else {"roster_moves": {"trade_watch": CFG}}
    assert tw.config(patch) == CFG
    for bad in ({}, {"roster_moves": {}}, {"roster_moves": {"trade_watch": {"review_days": 7}}},
                {"roster_moves": {"trade_watch": {"review_days": "7", "lead_days": 2}}}):
        with pytest.raises(tw.TradeWatchError, match="trade_watch"):
            tw.config(bad)


def test_a_pending_trade_with_no_entry_gives_the_exact_line_the_ledger_takes():
    b = see([row(3)])
    assert keys(b) == ["no-entry 3"]
    t = b["items"][0]["text"]
    assert f"`{TRADE}`" in t and PAGE(3) in t and "would refuse" not in t
    ml.make_entry(make_world(), TRADE, [], [])                                   # and the ledger takes it


def test_who_gives_whom_is_our_rosters_never_the_apis_order():
    swapped = row(3, gives=("Pat Garrett01",), gets=("Pat Nick01",))
    assert see([swapped])["items"] == see([row(3)])["items"]


def test_a_two_for_one_the_ledger_would_refuse_says_why():
    t = see([row(3, gets=("Pat Garrett01", "Pat Garrett02"))])["items"][0]["text"]
    assert "the ledger would refuse it: Nick would have 16 active" in t and "a drop, add them first" in t


def test_an_entry_that_matches_says_nothing_in_a_seven_day_week():
    w, rows = make_world(), []
    enter(w, rows, TRADE)
    for day in ("2026-11-05", "2026-11-07", "2026-11-08"):
        assert keys(see([row(3)], rows, now=at(day, 0, 5), prior={"read_at": at("2026-11-04", 0, 5).isoformat()})) == []


@pytest.mark.parametrize("bad,why", [
    ({"transaction_key": "478.l.16778.pt.3"}, "gave no players"),
    (row(3, gives=("Nobody Known",)), "on neither team's roster"),
    (dict(row(3), tradee_team_key="478.l.16778.t.99"), "didn't name its two teams"),
    (dict(row(3), trader_players=[{"player_id": 1}]), "a player with no name"),
])
def test_what_it_cant_read_is_the_number_and_the_page(bad, why):
    b = see([bad])
    assert keys(b) == ["no-entry 3"] and why in b["items"][0]["text"] and PAGE(3) in b["items"][0]["text"]
    assert b["fields"]["3"] == sorted(bad)                                       # what Yahoo sent, for the record
    assert "Nobody" not in json.dumps(b["fields"])


def test_a_number_alone_says_which_entry_it_may_be():
    w, rows = make_world(), []
    enter(w, rows, TRADE)
    b = see([{"transaction_key": "478.l.16778.pt.3"}], rows, now=at("2026-11-07", 0, 5))
    assert keys(b) == ["no-entry 3", "no-trade 1"]
    assert "It may be entry 1." in b["items"][0]["text"] and "it may be this one" in b["items"][1]["text"]


def test_an_entry_with_no_pending_trade_is_said_two_days_before_never_earlier():
    w, rows = make_world(), []
    enter(w, rows, TRADE)
    assert keys(see([], rows, now=at("2026-11-06", 0, 5))) == []
    b = see([], rows, now=at("2026-11-07", 0, 5))
    assert keys(b) == ["no-trade 1"] and "for the Mon 11-09 window" in b["items"][0]["text"]
    assert "two other teams" not in b["items"][0]["text"]


class OnlyNicks(Lg):
    """Yahoo's real answer, 12-23: the other teams' pending trades are refused, to the commissioner too."""
    def to_team(self, key):
        if key != KEYS["Nick"]:
            def no():
                raise RuntimeError(b'{"error": {"description": "You are not a manager of this team."}}')
            return NS(proposed_trades=no)
        return super().to_team(key)


def test_yahoo_shows_only_the_signed_in_managers_trades():
    got = tw.read(OnlyNicks([row(3)]), KEYS)
    assert got["ids"] == ["3"] and got["unseen"] == ["Benton", "Garrett", "Hayden"]
    rows = []
    enter(make_world(), rows, "Trade: Hayden gets Pat Garrett01; Garrett gets Pat Hayden01")
    w = make_world(now=at("2026-11-07", 0, 5))
    b = tw.watch(w, rows, [], tw.read(OnlyNicks([]), KEYS), CFG, team_keys=KEYS, commissioner="Nick",
                 next_draft=2027, page=PAGE)
    t = b["items"][0]["text"]
    assert t.startswith("**Check entry 1 in Yahoo**") and "has no pending trade" not in t
    assert "not seen: Benton, Garrett, Hayden" in tw.detail(b)
    with pytest.raises(RuntimeError, match="timeout"):                            # any other error still raises
        tw.read(Lg([], boom=RuntimeError("timeout")), KEYS)
    with pytest.raises(ValueError, match="no team's"):
        tw.read(OnlyNicks([]), {m: k for m, k in KEYS.items() if m != "Nick"})


def test_an_offer_nobody_accepted_is_counted_and_never_named():
    b = see([row(4, a="Hayden", b="Benton", gives=("Pat Hayden02",), gets=("Pat Benton01",), status="proposed")])
    assert b["items"] == [] and b["proposed"] == 1 and "Pat" not in json.dumps(b)
    w, rows = make_world(), []
    enter(w, rows, TRADE)
    b = see([row(3, status="proposed")], rows, now=at("2026-11-07", 0, 5))
    assert keys(b) == ["no-trade 1"] and "isn't accepted in Yahoo yet" in b["items"][0]["text"]


def test_a_later_drafts_pick_swap_is_never_looked_for_in_yahoo():
    e = lambda y: {"parsed": {"sides": [{"manager": "Nick", "gets": [], "picks": [f"{y} 1st (Garrett)"]},
                                        {"manager": "Garrett", "gets": [], "picks": [f"{y} 1st (Nick)"]}]}}
    assert tw.in_yahoo(e(2027), 2027) and not tw.in_yahoo(e(2028), 2027)


def test_a_review_that_ends_before_the_next_window_in_a_14_day_week():
    from test_move_ledger import WEEKS
    long = {**{w: v for w, v in WEEKS.items() if w < 4}, 4: (date(2026, 11, 9), date(2026, 11, 22)),
            5: (date(2026, 11, 23), date(2026, 11, 29))}
    w = make_world(now=at("2026-11-12", 0, 5))
    w.weeks = long
    got = tw.read(Lg([row(3)]), KEYS)
    prior = {"read_at": at("2026-11-11", 0, 5).isoformat(), "seen": {}}
    b = tw.watch(w, [], [], got, CFG, team_keys=KEYS, prior=prior, commissioner="Nick", next_draft=2027)
    assert keys(b) == ["no-entry 3", "runs-out 3"]
    assert "end about Wed 11-18, and the next window opens Mon 11-23" in b["items"][1]["text"]
    w.now = at("2026-11-14", 0, 5)                                               # the next nights: the same words
    b2 = tw.watch(w, [], [], got, CFG, team_keys=KEYS, prior=b, commissioner="Nick", next_draft=2027)
    assert b2["items"][1] == b["items"][1] and b2["seen"] == b["seen"]
    got["raw"]["3"]["trade_accepted_time"] = str(int(at("2026-11-17").timestamp()))   # Yahoo's own time wins
    assert keys(tw.watch(w, [], [], got, CFG, team_keys=KEYS, prior=b, commissioner="Nick", next_draft=2027)) == ["no-entry 3"]


def test_accepted_right_after_mondays_window_is_never_a_false_alarm():
    """Seen first on Tuesday; the read before it was Monday 12:05 AM, so the earliest end is the next Monday itself."""
    b = see([row(3)], now=at("2026-11-10", 0, 5), prior={"read_at": at("2026-11-09", 0, 5).isoformat()})
    assert keys(b) == ["no-entry 3"]


def test_the_bots_read_is_the_only_one():
    lg = Lg([row(3)])
    assert tw.read(lg, KEYS)["ids"] == ["3"] and sorted(lg.asked) == sorted(KEYS.values())   # each team once
    src = (ROOT / "modules" / "trade_watch.py").read_text(encoding="utf-8")
    assert "make_pending_trade_ids" in src and ".proposed_trades() or []" in src
    for w in ("allowtrade", "disallow", "write_entries", "append_states", "atomic_write", "YahooBot"):
        assert w not in src
    with pytest.raises(ValueError, match="pt"):
        tw.read(Lg([dict(row(3), transaction_key="478.l.16778.tr.3")]), KEYS)


# ------------------------------------------------------------------ the nightly's step

def _run(tmp_path, monkeypatch, fn):
    monkeypatch.setattr(tw, "run", fn)
    r = nightly.Run(tmp_path, "nightly", now=at("2026-11-05", 0, 5), echo=lambda *a: None)
    return r.execute({n: (lambda n=n: n) for n in nightly.STEPS["nightly"] if n != "trade_watch"})


def test_the_step_is_soft_and_a_failure_is_in_the_runs_record(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("Yahoo said 999")
    rec = _run(tmp_path, monkeypatch, boom)
    assert rec["outcome"] == "ok" and rec["trade_watch"]["error"] == "RuntimeError: Yahoo said 999"
    (st,) = [s for s in rec["steps"] if s["step"] == "trade_watch"]
    assert st["detail"].startswith("TRADE WATCH FAILED") and tw.last_block(tmp_path) is None
    good = {"read_at": "x", "ids": [], "seen": {}, "items": [], "proposed": 0, "statuses": {}, "fields": {}, "error": None}
    rec = _run(tmp_path, monkeypatch, lambda *a, **k: good)
    assert rec["trade_watch"] == good and tw.last_block(tmp_path) == good
    _run(tmp_path, monkeypatch, boom)
    assert tw.last_block(tmp_path) == good                                       # a failed night keeps the memory


def test_only_the_nightly_has_it_right_after_the_ledger():
    st = nightly.STEPS["nightly"]
    assert st[st.index("ledger") + 1] == "trade_watch"
    assert [m for m, s in nightly.STEPS.items() if "trade_watch" in s] == ["nightly"]


# ------------------------------------------------------------------ the issue

A, B = {"key": "no-entry 3", "text": "**Trade 3** x"}, {"key": "no-trade 1", "text": "**Entry 1** y"}


def blk(*items):
    return {"items": list(items), "error": None}


def issue(*posts, state="OPEN"):
    return {"number": 9, "state": state, "body": posts[0], "comments": [{"body": p} for p in posts[1:]]}


def test_each_thing_is_said_once_and_the_issue_closes_itself():
    ((act, n, title, body),) = twi.plan(blk(A), None)
    assert (act, n, title) == ("create", None, "Trade watch: 1 to look at") and "**Trade 3** x" in body
    i = issue(body)
    assert twi.plan(blk(A), i) == []                                             # the next night: nothing
    ((act, n, _t, c),) = twi.plan(blk(A, B), i)
    assert (act, n) == ("comment", 9) and "Entry 1" in c and "**Trade 3**" not in c
    i = issue(body, c)
    ((act, _n, _t, c2),) = twi.plan(blk(B), i)                                    # one of the two settled
    assert act == "comment" and "Settled: no entry 3" in c2 and "**Entry 1**" not in c2
    i = issue(body, c, c2)
    assert twi.plan(blk(B), i) == []
    ((act, _n, _t, c3),) = twi.plan(blk(), i)
    assert act == "close"
    i = issue(body, c, c2, c3, state="CLOSED")
    assert twi.plan(blk(), i) == [] and twi.plan(blk(A), i)[0][0] == "create"      # back after it settled: said again


def test_one_nick_closed_isnt_said_again_and_a_failed_read_plans_nothing():
    body = twi.plan(blk(A), None)[0][3]
    assert twi.plan(blk(A), issue(body, state="CLOSED")) == []
    assert twi.plan({"items": [], "error": "x"}, issue(body)) == [] and twi.plan(None, issue(body)) == []


def test_the_script_writes_the_workflows_plan(tmp_path):
    (tmp_path / "r.jsonl").write_text(json.dumps({"mode": "nightly", "trade_watch": blk(A)}) + "\n", encoding="utf-8")
    (tmp_path / "i.json").write_text("[]", encoding="utf-8")
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "trade_watch_issue.py"), "--runs-file",
                        str(tmp_path / "r.jsonl"), "--issue", str(tmp_path / "i.json"), "--out-dir", str(tmp_path / "o")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "o" / "plan.tsv").read_text(encoding="utf-8") == "create\t-\tTrade watch: 1 to look at\ttrade_watch.md\n"
    wf = (ROOT / "deploy" / "state-repo" / ".github" / "workflows" / "run.yml").read_text(encoding="utf-8")
    seg = wf[wf.index("Open, update or close the trade watch issue"):][:900]
    assert "steps.run.outputs.trade_watch == 'true'" in seg and "continue-on-error: true" in seg
