"""
tests/test_bt1_bets.py -- BT1: bets on the lines (claude/HANDOFF_BT1_BETS_2026-12-17.md), the engine's side.

A. The money: the cents table the Worker pins too (deploy/gm-worker/test/bt1.test.js), the accepter's
   exact other side, American odds from the engine's one conversion; the JS and the Python arithmetic
   agree on a random grid (node, when it's here).
B. The markets: the snapshot's part from a made-up line and title-odds run (moneyline from the win
   chance, spread and total even money, decided sides not offered, win totals and the points leader
   custom only); the config rules required, never defaulted; the snapshot names the part.
C. The rule and the words: against (futures included), describe (the Worker's words).
D. Settling: win / lose / push on each kind; season markets when the stage is in RECORDS; void on the
   re-check (the cap, his own team, after the first tip); a stat correction re-settles; nets sum to 0.
E. The season: settle_up's payments clear every balance on random ledgers, in the fewest payments
   (checked against a brute-force partition); "so far" before the pots are decided.
F. The calibration report: counts, buckets, Brier from backtest_metrics; numbers only.
G. The hub: the Bet links on the matchup card only while bets are on; League > Money's bets (D, E, F)
   from a made-up ledger; off: one line and the lines' record; the Language rule on F's dollar lines.

Made-up league only (Marcus, Tyler, Dana, Jordan).
"""
from __future__ import annotations

import inspect
import itertools
import json
import random
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from modules import bets, lines_calibration as lc
from modules.hub_v2 import bets_view as BV, page_money as PM, publish_check as pc

MGRS = ["Marcus", "Tyler", "Dana", "Jordan"]
ROOT = Path(__file__).resolve().parent.parent

# THE SHARED TABLE (deploy/gm-worker/test/bt1.test.js has the same rows)
WIN_TABLE = [(2000, -140, 1429), (1429, 140, 2001), (2000, 100, 2000), (1000, -115, 870), (1000, 115, 1150),
             (5000, -10000, 50), (100, -105, 95), (100, 105, 105), (3700, -230, 1609), (4500, 145, 6525),
             (100, -300, 33), (100, -150, 67)]


# ---------------------------------------------------------------- A. the money

def test_the_cents_table_and_the_other_side():
    for s, o, w in WIN_TABLE:
        assert bets.to_win_cents(s, o) == w, (s, o)
    assert bets.sides_cents(2000, -140) == {"proposer": {"risk": 2000, "win": 1429}, "accepter": {"risk": 1429, "win": 2000}}
    assert bets.american(58.4) == -140 and bets.american(41.6) == 140          # the handoff's example
    assert bets.usd(1429) == "$14.29" and bets.usd(-1429, sign=True) == "\u2212$14.29" and bets.usd(0, sign=True) == "$0.00"
    for bad in (99, -99, 0, 10001, 1.5):
        with pytest.raises(bets.BetsError):
            bets.to_win_cents(1000, bad)


@pytest.mark.skipif(shutil.which("node") is None, reason="node isn't here")
def test_the_worker_and_the_engine_agree_on_every_cent():
    rnd = random.Random(7)
    grid = [(rnd.randint(1, 50) * 100, rnd.choice([-1, 1]) * rnd.randint(100, 2000)) for _ in range(2000)]
    js = ("import('./public/bets.js').then((m) => { const g = JSON.parse(process.argv[1]); "
          "console.log(JSON.stringify(g.map(([s, o]) => m.toWinCents(s, o)))); });")
    out = subprocess.run(["node", "--input-type=module", "-e", js, json.dumps(grid)], cwd=ROOT / "deploy" / "gm-worker",
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [bets.to_win_cents(s, o) for s, o in grid]


# ---------------------------------------------------------------- B. the markets

def test_rules_are_required_never_defaulted():
    ok = {"bets": {"live": False, "cap_dollars": 50, "custom_days": 7}}
    assert bets.rules(ok) == {"live": False, "cap_dollars": 50, "custom_days": 7}
    for k in ("live", "cap_dollars", "custom_days"):
        bad = {"bets": {x: v for x, v in ok["bets"].items() if x != k}}
        with pytest.raises(bets.BetsError, match=k):
            bets.rules(bad)
    with pytest.raises(bets.BetsError):
        bets.rules({})
    for bad in ({"live": "yes"}, {"cap_dollars": 50.5}, {"cap_dollars": 0}, {"custom_days": 0}):
        with pytest.raises(bets.BetsError):
            bets.rules({"bets": {**ok["bets"], **bad}})
    assert bets.hub_live({"live": ["Marcus"]}) and not bets.hub_live({"live": []}) and not bets.hub_live({"live": False})
    from modules.data_loader import _LEAGUE_CONFIG
    assert bets.rules(_LEAGUE_CONFIG)["live"] is False                      # ships switched off


def _line(week=9, wa=58.4):
    return {"week": week, "generated_at": "2026-12-18T00:30:00-08:00", "lines": [
        {"manager_a": "Marcus", "manager_b": "Tyler", "spread_a": -38.5, "spread_b": 38.5, "over_under": 3410,
         "win_prob_a": wa, "win_prob_b": 100 - wa},
        {"manager_a": "Dana", "manager_b": "Jordan", "spread_a": 12.0, "spread_b": -12.0, "over_under": 3300,
         "win_prob_a": 99.97, "win_prob_b": 0.03}]}


def _latest():
    return {"schema": 1, "as_of": "2026-12-18T00:40:00-08:00", "title_odds": {"Marcus": 41.2, "Tyler": 30.5, "Dana": 28.3, "Jordan": 0.0},
            "playoff_odds": {"Marcus": 30.0, "Tyler": 30.0, "Dana": 25.0, "Jordan": 15.0},
            "cup_odds": {"Marcus": 25.0, "Tyler": 25.0, "Dana": 25.0, "Jordan": 25.0}}


def test_matchup_markets_from_the_line():
    mk = bets.matchup_markets(_line())
    a, b = mk
    assert a["id"] == "Marcus|Tyler" and a["ml"] == {"a": -140, "b": 140} and a["spread"] == {"a": -38.5, "b": 38.5}
    assert a["total"] == 3410 and a["open"] is True
    assert b["open"] is False and "decided" in b["why"]                          # 99.97%: not offered
    bad = _line()
    bad["lines"][0]["win_prob_b"] = 50
    with pytest.raises(bets.BetsError, match="sum"):
        bets.matchup_markets(bad)


def test_season_markets_from_the_title_odds_run():
    sm = bets.season_markets(_latest(), {"title": "2027-02-07", "playoff": "2027-03-28", "cup": "2027-04-11"})
    assert [m["id"] for m in sm] == ["title", "playoff", "cup"]
    t = sm[0]
    assert [s["m"] for s in t["sides"]] == ["Marcus", "Tyler", "Dana", "Jordan"]
    assert t["sides"][0]["yes"] == bets.american(41.2) and t["sides"][0]["no"] == bets.american(58.8)
    assert t["sides"][3] == {"m": "Jordan", "chance": 0.0, "yes": None, "no": None, "open": False}
    bad = _latest()
    bad["cup_odds"]["Marcus"] = 30.0
    with pytest.raises(bets.BetsError, match="cup_odds"):
        bets.season_markets(bad, {"title": "x", "playoff": "x", "cup": "x"})
    assert [x["id"] for x in [{"id": k} for k, _ in bets.CUSTOM_ONLY]] == ["wins", "points"]   # never estimated


class _Grid:
    def __init__(self, today):
        self.week, self.today = 9, today
        start = date(2026, 10, 20)
        self.wk_dates = {w: [start + timedelta(days=7 * (w - 1) + i) for i in range(7)] for w in range(1, 24)}


class _Ctx:
    def __init__(self, base, today, games):
        self.base = base
        self._g = _Grid(today)
        self.data = type("D", (), {"nba_schedule": {"games": games}})()

    def grid(self):
        return self._g


def test_the_snapshot_part(tmp_path, monkeypatch):
    out = tmp_path / "output"
    out.mkdir()
    (out / "live_lines_week9.json").write_text(json.dumps(_line()), encoding="utf-8")
    (out / "title_odds_latest.json").write_text(json.dumps(_latest()), encoding="utf-8")
    monkeypatch.delenv("GITHUB_RUN_ID", raising=False)
    today = date(2026, 12, 18)
    games = [{"date": "2026-12-18", "away": "AAA", "home": "BBB", "tip_utc": "2026-12-19T00:00:00Z"},
             {"date": "2026-12-18", "away": "CCC", "home": "DDD", "tip_utc": "2026-12-19T03:00:00Z"}]
    p = bets.markets_part(_Ctx(tmp_path, today, games))
    assert p["today"] == "2026-12-18" and p["first_tip"] == "2026-12-18T16:00-08:00"      # the first tip, Pacific
    assert p["cap_dollars"] == 50 and p["custom_days"] == 7
    from modules.data_loader import CURRENT_SEASON
    assert p["league_season"] == CURRENT_SEASON
    assert len(p["matchups"]) == 2 and [s["id"] for s in p["season"]] == ["title", "playoff", "cup"]
    assert p["season"][0]["ends"] == (date(2026, 10, 20) + timedelta(days=7 * 14 + 6)).isoformat()   # week 15's last day
    # no games today: no first tip (open all day)
    assert bets.markets_part(_Ctx(tmp_path, date(2026, 12, 24), games))["first_tip"] is None
    # the line for another week refuses
    (out / "live_lines_week9.json").write_text(json.dumps(_line(week=8)), encoding="utf-8")
    with pytest.raises(bets.BetsError, match="week 8"):
        bets.markets_part(_Ctx(tmp_path, today, games))


def test_the_snapshot_names_the_part():
    from modules import gm_snapshot
    src = inspect.getsource(gm_snapshot.build)
    assert '"bets": lambda: _bets_part(ctx)' in src
    assert "bets.markets_part(ctx)" in inspect.getsource(gm_snapshot._bets_part)


# ---------------------------------------------------------------- C. the rule and the words

MK = {"k": "m", "week": 9, "id": "Marcus|Tyler", "a": "Marcus", "b": "Tyler", "kind": "moneyline"}


def test_against_your_own_team_futures_included():
    assert bets.against("Marcus", MK, "b") and not bets.against("Marcus", MK, "a")
    assert bets.against("Tyler", {**MK, "kind": "spread"}, "a") and not bets.against("Dana", MK, "b")
    assert bets.against("Marcus", {**MK, "kind": "total"}, "under") and not bets.against("Marcus", {**MK, "kind": "total"}, "over")
    assert not bets.against("Dana", {**MK, "kind": "total"}, "under")
    assert bets.against("Dana", {"k": "s", "id": "title", "m": "Dana"}, "no")
    assert not bets.against("Dana", {"k": "s", "id": "title", "m": "Tyler"}, "no")
    assert not bets.against("Dana", {"k": "c", "text": "x"}, "proposer")             # the commissioner's call


def test_the_words_are_the_workers():
    assert bets.describe(MK, "a") == "Marcus to beat Tyler"
    assert bets.describe({**MK, "kind": "spread"}, "a", -38.5) == "Marcus \u221238.5"
    assert bets.describe({**MK, "kind": "spread"}, "b", 38.5) == "Tyler +38.5"
    assert bets.describe({**MK, "kind": "total"}, "over", 3410) == "Over 3,410.0"
    assert bets.describe({"k": "s", "id": "title", "m": "Dana"}, "no") == "Dana not to be League Champion"
    assert bets.describe({"k": "s", "id": "cup", "m": "Dana"}, "yes") == "Dana to win the Cup"


# ---------------------------------------------------------------- D. settling

def _bet(i, kind="moneyline", side="a", line=None, odds=-140, stake=2000, p="Dana", a="Jordan", **kw):
    mk = dict(MK, kind=kind) if kind in bets.KINDS else kw.pop("market")
    return {"id": f"b{i}", "market": mk, "side": side, "line": line, "odds": odds, "stake_cents": stake,
            "proposer": p, "accepter": a, "state": "matched", "matched_at": "2026-12-18T15:00:00Z", **kw}


def test_decide_each_kind():
    fin = {9: {"Marcus": 1700.0, "Tyler": 1650.0}}
    assert bets.decide(_bet(1), fin, {})[0] == "proposer"
    assert bets.decide(_bet(2, side="b", odds=140), fin, {})[0] == "accepter"
    assert bets.decide(_bet(3), {9: {"Marcus": 1650.0, "Tyler": 1650.0}}, {})[0] == "push"
    assert bets.decide(_bet(4, kind="spread", line=-38.5, odds=100), fin, {})[0] == "proposer"      # by 50
    assert bets.decide(_bet(5, kind="spread", line=-50.0, odds=100), fin, {})[0] == "push"
    assert bets.decide(_bet(6, kind="spread", side="b", line=38.5, odds=100), fin, {})[0] == "accepter"
    assert bets.decide(_bet(7, kind="total", side="over", line=3300, odds=100), fin, {})[0] == "proposer"
    assert bets.decide(_bet(8, kind="total", side="under", line=3350, odds=100), fin, {})[0] == "push"
    assert bets.decide(_bet(9), {9: {"Marcus": 1700.0}}, {}) is None                                 # not final yet
    s = _bet(10, kind=None, side="yes", odds=145, market={"k": "s", "id": "title", "m": "Tyler"})
    assert bets.decide(s, {}, {"title": None}) is None
    assert bets.decide(s, {}, {"title": "Tyler"})[0] == "proposer"
    assert bets.decide(dict(s, side="no"), {}, {"title": "Tyler"})[0] == "accepter"
    assert bets.decide(_bet(11, kind=None, side="proposer", odds=150, market={"k": "c", "text": "x"}), fin, {}) is None


def test_the_recheck_voids_a_broken_bet():
    r = {"cap_dollars": 50, "live": True, "custom_days": 7}
    assert bets.recheck(_bet(1), r) is None
    assert "cap" in bets.recheck(_bet(2, stake=5100), r)
    assert "whole dollars" in bets.recheck(_bet(3, stake=1050), r)
    assert "Marcus bet against his own team" in bets.recheck(_bet(4, p="Marcus", side="b", odds=140), r)
    assert "Tyler took the side against" in bets.recheck(_bet(5, a="Tyler", side="b", odds=140), r)
    assert "even money" in bets.recheck(_bet(6, kind="spread", line=-38.5, odds=-110), r)
    assert bets.recheck(_bet(7, kind="spread", line=-38.5, odds=-110, custom_odds=True), r) is None
    tip = datetime(2026, 12, 18, 7, 0, tzinfo=timezone.utc)                                   # before 15:00Z
    assert "after the day's first tip" in bets.recheck(_bet(8), r, first_tip_of=lambda d: tip)
    res = bets.settle_all([_bet(9, stake=9900)], {9: {"Marcus": 1.0, "Tyler": 0.0}}, {}, r)
    assert res == [{"id": "b9", "result": "void", "net_proposer_cents": 0, "why": "Void: the stake is over the $50 cap."}]


def test_a_stat_correction_re_settles_and_nets_sum_to_zero():
    r = {"cap_dollars": 50, "live": True, "custom_days": 7}
    bs = [_bet(1), _bet(2, kind="total", side="over", line=3350, odds=100, p="Marcus", a="Dana")]
    first = bets.settle_all(bs, {9: {"Marcus": 1700.0, "Tyler": 1650.0}}, {}, r)
    assert [x["result"] for x in first] == ["proposer", "push"]
    again = bets.settle_all(bs, {9: {"Marcus": 1640.0, "Tyler": 1650.0}}, {}, r)       # a correction: Tyler wins
    assert [x["result"] for x in again] == ["accepter", "accepter"]
    assert again[0]["net_proposer_cents"] == -2000
    led = [dict(b, state="settled", result=x["result"]) for b, x in zip(bs, again)]
    n = bets.bet_nets(led, MGRS)
    assert n == {"Marcus": -2000, "Tyler": 0, "Dana": 0, "Jordan": 2000}


# ---------------------------------------------------------------- E. the season

def _groups_brute(vals):
    """The most zero-sum groups a list splits into, by every set partition (small n only)."""
    n = len(vals)

    def parts(xs):
        if not xs:
            yield []
            return
        first, rest = xs[0], xs[1:]
        for k in range(len(rest) + 1):
            for comb in itertools.combinations(rest, k):
                left = [x for x in rest if x not in comb]
                for p in parts(left):
                    yield [[first, *comb]] + p
    best = 0
    for p in parts(list(range(n))):
        if all(sum(vals[i] for i in g) == 0 for g in p):
            best = max(best, len(p))
    return best


def test_settle_up_clears_every_balance_in_the_fewest_payments():
    rnd = random.Random(11)
    for trial in range(400):
        n = rnd.randint(2, 6)
        names = [f"M{i}" for i in range(n)]
        vals = [rnd.choice([-1, 1]) * rnd.randint(0, 40) * rnd.choice([25, 100, 129]) for _ in range(n - 1)]
        if trial % 5 == 0 and n >= 4:                                # plant a zero-sum pair: fewer payments are possible
            vals[1] = -vals[0]
        vals.append(-sum(vals))
        nets = dict(zip(names, vals))
        pays = bets.settle_up(nets)
        bal = dict(nets)
        for p in pays:
            assert p["cents"] > 0
            bal[p["from"]] += p["cents"]
            bal[p["to"]] -= p["cents"]
        assert all(v == 0 for v in bal.values()), (nets, pays)
        nz = [v for v in vals if v != 0]
        assert len(pays) == len(nz) - _groups_brute(nz), (nets, pays)
    with pytest.raises(bets.BetsError):
        bets.settle_up({"A": 1, "B": 0})


def test_the_season_money_so_far_and_final():
    sm = bets.season_money(MGRS, {"Marcus": 1286, "Tyler": -2936, "Dana": 3450, "Jordan": -1800}, None)
    assert sm["final"] is False and sm["rows"]["Marcus"]["pots"] is None
    assert sum(r["net"] for r in sm["rows"].values()) == 0
    pots = {"Marcus": 18000, "Tyler": -9000, "Dana": 0, "Jordan": -9000}
    sm2 = bets.season_money(MGRS, {"Marcus": 1286, "Tyler": -2936, "Dana": 3450, "Jordan": -1800}, pots)
    assert sm2["final"] and sm2["rows"]["Marcus"]["net"] == 19286 and len(sm2["payments"]) <= 3
    # not decided: no pots (a season in progress)
    assert bets.pots_cents("2026-27", {"weekly_scores": {m: [{"week": 1, "score": 1.0}] for m in MGRS}}, {"weeks": []}, MGRS) is None


def test_one_seasons_bets_only():
    old = dict(_bet(1), market=dict(MK, season="2025-26"), state="settled", result="proposer")
    new = dict(_bet(2), market=dict(MK, season="2026-27"))
    pub = dict(_bet(3), market=dict(MK, season="2026-27"), state="open", accepter=None, receiver=None)
    cut = bets.this_season({"bets": [old, new, pub], "open_public": 9}, "2026-27")
    assert [b["id"] for b in cut["bets"]] == ["b2", "b3"] and cut["open_public"] == 1
    from modules.gm_snapshot import run_id  # noqa: F401 -- markets_part stamps the season (test_the_snapshot_part)


def test_the_ledger_doc_applies_the_results():
    worker = {"bets": [_bet(1), dict(_bet(2), state="open", accepter=None, receiver=None)], "open_public": 1}
    res = [{"id": "b1", "result": "proposer", "net_proposer_cents": 1429, "why": "x"}]
    doc = bets.ledger_doc(worker, res, MGRS, datetime(2026, 12, 18, tzinfo=timezone.utc), "gh-1")
    assert doc["bets"][0]["state"] == "settled" and doc["nets_cents"]["Dana"] == 1429 and doc["open_public"] == 1


# ---------------------------------------------------------------- F. the calibration report

def _log(tmp_path, rows):
    p = tmp_path / "data" / "calibration"
    p.mkdir(parents=True)
    (p / "published_lines.json").write_text(json.dumps({"schema": 1, "lines": rows}), encoding="utf-8")


def _rec(week, src, wa, aa, ab, spread=-10.0, total=3000.0, as_of="2026-11-09T21:00:00-08:00", mid="Dana|Marcus"):
    return {"season": "2026-27", "week": week, "matchup_id": mid, "source": src, "manager_a": "Marcus", "manager_b": "Dana",
            "win_prob_a": wa, "win_prob_b": 100 - wa, "spread_a": spread, "total": total, "actual_a": aa, "actual_b": ab,
            "settled_at": "2026-11-17", "as_of": as_of, "engine_commit": "abc", "engine_dirty": False,
            "line_key": f"{week}{src}{as_of}"}


def test_the_calibration_report(tmp_path):
    _log(tmp_path, [_rec(4, "closing", 70.0, 1600, 1500), _rec(5, "closing", 55.0, 1400, 1500),
                    _rec(6, "closing", 30.0, 1400, 1500, spread=10.0),
                    _rec(4, "live_refresh", 60.0, 1600, 1500, as_of="2026-11-10T01:00:00-08:00"),
                    _rec(4, "live_refresh", 90.0, 1600, 1500, as_of="2026-11-14T01:00:00-08:00")])
    rep = lc.report(tmp_path, "2026-27")
    c = rep["closing"]
    assert c["n"] == 3 and c["favorites"] == {"won": 2, "of": 3, "ties": 0}          # 70 won, 55 lost, 70 (B) won
    assert {b["label"]: b["n"] for b in c["buckets"]} == {"50\u201360%": 1, "60\u201375%": 2, "75%+": 0}
    from modules.backtest_metrics import brier_score
    assert c["brier"] == round(brier_score([0.7, 0.55, 0.7], [1, 0, 1]), 4)
    assert c["spread"] == {"covered": 2, "not": 1, "push": 0}
    assert rep["opening"]["n"] == 1 and rep["opening"]["buckets"][1]["n"] == 1        # the EARLIEST live line (60%)
    t = lc.text(rep)
    assert "Favorites won **2 of 3**" in t and "Marcus" not in t and "Dana" not in t  # numbers only
    assert lc.summary(tmp_path, "2026-27") == {"n": 3, "fav": "2 of 3", "cover": "2 of 3", "over": "1 of 3",
                                               "since": None}             # weeks 4-6: before the current engine
    assert "from .backtest_metrics import brier_score, brier_skill_score" in inspect.getsource(lc.view)   # one definition


# ---------------------------------------------------------------- G. the hub

TEAMS = {m: {"cls": f"t{i}", "slot": i, "mono": m[:2].upper(), "team": f"Team {m}", "manager": m, "href": f"#/teams/{m}",
             "mhref": ""} for i, m in enumerate(MGRS)}


def _mgr(t):
    return f"<b>{t['manager']}</b>"


def _inp(tmp_path, live, ledger=None):
    if ledger is not None:
        bets.write_ledger(tmp_path, ledger)
    return {"base": tmp_path, "managers": MGRS, "latest": _latest(), "season": "2026-27",
            "weekly_scores": {m: [{"week": 1, "score": 1.0}] for m in MGRS}, "weeks": []}


def _settled_ledger():
    b1 = dict(_bet(1), state="settled", result="proposer", net_cents=1429, settled_at="2026-12-15")
    b2 = dict(_bet(2, kind="total", side="over", line=3410, odds=100, p="Marcus", a="Tyler"), state="matched")
    b3 = dict(_bet(3), state="open", accepter=None, receiver=None)
    return {"schema": 1, "as_of": "x", "run": "r", "bets": [b1, b2, b3], "open_public": 1,
            "nets_cents": bets.bet_nets([b1, b2, b3], MGRS)}


def test_league_money_bets_off_and_on(tmp_path, monkeypatch):
    import modules.hub_v2.data as v2data
    monkeypatch.setattr(v2data, "gm_chat_url", lambda *a: "https://gm.test/")
    monkeypatch.setattr(bets, "rules", lambda cfg=None: {"live": False, "cap_dollars": 50, "custom_days": 7})
    off = BV.build(_inp(tmp_path, False, _settled_ledger()))
    assert off["on"] is False and off["off"] == BV.OFF_TEXT and off["season"] == [] and off["custom"] is None
    assert [r["m"] for r in off["nets"]] == ["Dana", "Marcus", "Tyler", "Jordan"] and off["nets"][0]["v"] == "+$14.29"
    assert off["settle"]["final"] is False and off["settle"]["head"] == "Bets so far"
    monkeypatch.setattr(bets, "rules", lambda cfg=None: {"live": ["Marcus"], "cap_dollars": 50, "custom_days": 7})
    on = BV.build(_inp(tmp_path, True))
    assert on["on"] and on["custom"] == "https://gm.test/#bet=c"
    assert on["season"][0]["rows"][0] == {"m": "Marcus", "t": "41.2% \u00b7 +145", "href": "https://gm.test/#bet=s%3Atitle%3AMarcus"}
    assert all(r["m"] != "Jordan" for r in on["season"][0]["rows"])                 # 0.0%: not offered
    assert [o["chip"] for o in on["open"]] == ["Matched", "Open to all"]
    assert on["settled"][0] == {"t": "Wk 9 \u00b7 Marcus to beat Tyler \u00b7 \u2212140 \u00b7 $20", "r": "Dana +$14.29", "dir": "up"}
    from modules.hub_v2 import view
    html = PM.bets_html(view.money({"cards": [], "bets": on}, TEAMS)["bets"], _mgr)
    assert "Bets this season" in html and "Bet &rsaquo;" in html and "How the lines have done" not in html   # no record file
    assert "safe" not in html.lower() and "guarantee" not in html.lower()


def test_the_final_settle_up_obeys_the_language_rule(tmp_path, monkeypatch):
    import modules.hub_v2.data as v2data
    monkeypatch.setattr(v2data, "gm_chat_url", lambda *a: None)
    monkeypatch.setattr(bets, "pots_cents", lambda *a: {"Marcus": 18000, "Tyler": -9000, "Dana": 0, "Jordan": -9000})
    bv = BV.build(_inp(tmp_path, False, _settled_ledger()))
    assert bv["settle"]["final"] and bv["settle"]["head"] == "The season's money"
    from modules.hub_v2 import view
    html = ('<div class="v2-mny" data-section="money">' + PM.bets_html(view.money({"cards": [], "bets": bv}, TEAMS)["bets"], _mgr)
            + "</div>")
    assert pc.money_audit({"money": html}) == []
    assert "pays" in html and html.count("data-mline") == 4


def test_the_matchup_cards_bet_links(tmp_path, monkeypatch):
    import modules.hub_v2.data as v2data
    monkeypatch.setattr(v2data, "gm_chat_url", lambda *a: "https://gm.test/")
    from modules import price_lock
    tip = datetime(2026, 12, 18, 16, 0, tzinfo=timezone(timedelta(hours=-8)))
    monkeypatch.setattr(price_lock, "first_tip", lambda d, s=None: tip)
    mus = [{"id": "w9-0", "a": "Marcus", "b": "Tyler"}]
    monkeypatch.setattr(bets, "rules", lambda cfg=None: {"live": False, "cap_dollars": 50, "custom_days": 7})
    assert BV.strip(tmp_path, tip - timedelta(hours=3), mus) == {"on": False, "text": "", "by": {}, "error": None}
    monkeypatch.setattr(bets, "rules", lambda cfg=None: {"live": True, "cap_dollars": 50, "custom_days": 7})
    bets.write_ledger(tmp_path, {"schema": 1, "bets": [dict(_bet(1, p="Dana", a="Jordan"), state="matched")],
                                 "open_public": 0, "nets_cents": {}})
    st = BV.strip(tmp_path, tip - timedelta(hours=3), mus)
    assert st["text"] == "Bets open until the first tip \u00b7 4:00 PM"
    assert st["by"]["w9-0"]["href"]["moneyline"] == "https://gm.test/#bet=m%3A9%3AMarcus%7CTyler%3Amoneyline"
    assert st["by"]["w9-0"]["matched"] == ["Dana v Jordan: Marcus to beat Tyler \u00b7 \u2212140 \u00b7 $20"]
    assert BV.strip(tmp_path, tip + timedelta(minutes=1), mus)["text"] == "Bets reopen after 12:01 AM"
    from modules.hub_v2 import page
    mu = {"id": "w9-0", "href": "#/matchups/w9-0", "title": "A vs B", "mgrs": "Marcus|Tyler",
          "sides": [{"team": TEAMS["Marcus"], "name": "Team Marcus", "manager": "Marcus", "record": "5-3", "now": "812",
                     "proj": "1,700", "wlab": "Marcus 58.4%"},
                    {"team": TEAMS["Tyler"], "name": "Team Tyler", "manager": "Tyler", "record": "4-4", "now": "771",
                     "proj": "1,650", "wlab": "Tyler 41.6%"}],
          "bar_a": "58.4%", "bar_aria": "x", "day": "3 of 7 days played", "spread": "Marcus \u221238.5", "total": "3,410",
          "moneyline": "\u2212140 / +140", "note": "n", "note_src": "s", "bet": dict(st["by"]["w9-0"], strip=st["text"])}
    monkeypatch.setattr(page, "_mono", lambda t, *a: "")
    html = page._matchup_card(mu)
    assert html.count('class="lh-kpi lh-kpi--nested v2-bet-tile v2-tap"') == 3 and html.count("Bet &rsaquo;") == 3
    assert "Bets open until the first tip" in html and "Dana v Jordan" in html
    plain = page._matchup_card(dict(mu, bet=None))
    assert "v2-bet" not in plain and plain.count('<span class="lh-kpi lh-kpi--nested">') == 3
