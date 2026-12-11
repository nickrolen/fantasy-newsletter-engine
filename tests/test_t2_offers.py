"""
tests/test_t2_offers.py -- T2: trade offers between managers through their GMs
(claude/HANDOFF_T2_TRADE_OFFERS_THROUGH_THE_GMS_2026-12-10.md). The engine's side:

A. The card from the other side (gm_trade.card(first=...), public()'s card_partner and summary_partner): the same
   strings as the pricing's own card, his column, side line and move lines first; nothing recounted.
B. The Accept re-check: gm_trade.check_live (check() on today's files, the accepting manager's side, nothing priced)
   and gm_issue.check_trade_job (answered / refused with the rule's words / error; the JOB's manager); fetch_job takes
   the kind "trade_check"; ask.py gm-price runs it and prints no name.
C. The snapshot carries league.trade_deadline (move_ledger's reader); V5 decision 13: gm_price.status_line, one
   sentence for the GM's summary and the page's card, only when a status is set.

Made-up leagues only.
"""
from __future__ import annotations

import re
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from modules import gm_trade as gt                       # noqa: E402
from modules import gm_issue as gi                       # noqa: E402
from test_gm_trade import world, _price, _trade, _tw, M, JOB   # noqa: E402,F401  (world: the module fixture)


# =============================================================================
# A. the card from the other side
# =============================================================================

def _pub(world):
    res = _price(world, _trade(a_gets=["Benton1"], b_gets=["Nick1"], a_picks=[gt.Pick(2027, 1, "Benton")],
                               b_picks=[gt.Pick(2027, 1, "Nick")]))
    res["sources"] = {"tags_run": "2026-12-08T00:07:00-08:00-nightly"}
    return gt.public(res)


def test_the_partners_card_is_the_same_numbers_his_column_first(world):
    pub = _pub(world)
    c, p = pub["card"], pub["card_partner"]
    assert c["cols"] == ["Nick", "Benton"] and p["cols"] == ["Benton", "Nick"]
    assert p["sides"] == list(reversed(c["sides"]))
    assert [r["label"] for r in p["rows"]] == [r["label"] for r in c["rows"]]
    for rc, rp in zip(c["rows"], p["rows"]):
        assert rp["cells"] == list(reversed(rc["cells"])), rc["label"]      # every number the same string, swapped
    assert p["picks"] == c["picks"] and p["foot"] == c["foot"] and p["head"] == c["head"] and p["from"] == c["from"]
    # card(first=a) is the pricing's own card; a name on neither side raises
    assert gt.card(pub, first="Nick") == c and gt.card(pub, first="Benton") == p
    with pytest.raises(ValueError, match="neither side"):
        gt.card(pub, first="Hayden")
    s, sp = pub["summary_partner"], gt.summary_text(pub)
    assert s.splitlines()[0] == sp.splitlines()[0]                          # the request, as priced
    assert re.search(r"Benton\s+\|\s+Nick$", "\n".join(x for x in s.splitlines() if x.strip().endswith("Nick")))
    assert "Picks aren't in the odds above." in s


def test_the_partners_move_lines_put_his_side_first():
    res = {"a": "Nick", "b": "Benton", "drops": {"Nick": ["N Drop"], "Benton": ["B Drop"]}, "adds": {},
           "chosen": {}}
    assert gt.move_lines(res) == ["Nick drops N Drop", "Benton drops B Drop"]
    assert gt.move_lines(res, "Benton") == ["Benton drops B Drop", "Nick drops N Drop"]


# =============================================================================
# B. the Accept re-check
# =============================================================================

def _ctx(tw):
    hz = SimpleNamespace(weeks=[8, 9], effective=datetime(2026, 12, 14), label=lambda: "the Mon 12-14 window")
    return SimpleNamespace(managers=list(M), hz=hz, now=datetime(2026, 12, 10, 12, 0), meta={"tags_run": None}), tw


def test_check_live_is_check_on_his_side_and_prices_nothing(monkeypatch):
    ctx, tw = _ctx(_tw())
    monkeypatch.setattr(gt, "trade_world", lambda c, w, d: tw)
    monkeypatch.setattr(gt, "price", lambda *a, **k: pytest.fail("Accept's re-check priced the trade"))
    r = gt.check_live(text="Nick trade Benton: gives Nick P1; gets Benton P1", manager="Benton", ctx=ctx)
    assert r["ok"] is True and r["window"] == {"week": 8, "day": "2026-12-14"}
    assert r["request"] == "Benton trade Nick: gives Benton P1; gets Nick P1"      # seen by the one accepting
    # the world moved since the offer was priced: Nick P1 left Nick's roster (to Hayden's), so Accept is refused
    moved = {m: (tuple(f"{m} P{j}" for j in range(15)), ()) for m in M}
    moved["Nick"] = (tuple(n for n in moved["Nick"][0] if n != "Nick P1"), ())
    moved["Hayden"] = (moved["Hayden"][0][:14] + ("Nick P1",), ())
    monkeypatch.setattr(gt, "trade_world", lambda c, w, d: _tw(rosters=moved))
    with pytest.raises(gt.TradeRefused, match="Nick P1"):
        gt.check_live(text="Nick trade Benton: gives Nick P1; gets Benton P1", manager="Benton", ctx=ctx)
    monkeypatch.setattr(gt, "trade_world", lambda c, w, d: _tw(today=date(2027, 3, 5)))
    with pytest.raises(gt.TradeRefused, match="trade deadline"):
        gt.check_live(text="Nick trade Benton: gives Nick P1; gets Benton P1", manager="Benton", ctx=ctx)


def test_check_trade_job_answers_refuses_and_never_raises(monkeypatch):
    seen = {}

    def fake(base, text, manager=None, ctx=None, now=None):
        seen["text"], seen["manager"] = text, manager
        return {"ok": True, "request": text, "window": {"week": 8, "day": "2026-12-14"}, "as_of": "x",
                "sources": {"tags_run": "2026-12-10T00:05:00-08:00-nightly"}}
    monkeypatch.setattr(gt, "check_live", fake)
    r = gi.check_trade_job(ROOT, "Benton", "Nick trade Benton: gives A; gets B", ctx=object())
    assert r["verdict"] == "answered" and seen == {"text": "Benton trade Nick: gives B; gets A", "manager": "Benton"}
    assert r["result"] == {"kind": "trade_check", "ok": True, "window": {"week": 8, "day": "2026-12-14"}}
    assert r["summary"] == "The trade still passes every rule on the 12:05 AM nightly run on Thu 12-10; it takes effect Mon 12-14."
    assert gi.check_trade_job(ROOT, "Hayden", "Nick trade Benton: gives A; gets B", ctx=object())["verdict"] == "refused"
    assert gi.check_trade_job(ROOT, "Mallory", "Nick trade Benton: gives A; gets B", ctx=object())["verdict"] == "refused"
    assert gi.check_trade_job(ROOT, "Nick", "Nick: +A -B", ctx=object())["verdict"] == "refused"

    def no(*a, **k):
        raise gt.TradeRefused("Leo Vance is not on Nick's roster as of the window (he is Hayden's).")
    monkeypatch.setattr(gt, "check_live", no)
    r = gi.check_trade_job(ROOT, "Benton", "Nick trade Benton: gives A; gets B", ctx=object())
    assert r == {"verdict": "refused", "summary": "Leo Vance is not on Nick's roster as of the window (he is Hayden's).",
                 "result": None, "run": None}

    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(gt, "check_live", boom)
    assert gi.check_trade_job(ROOT, "Benton", "Nick trade Benton: gives A; gets B", ctx=object())["verdict"] == "error"


def test_fetch_job_takes_the_trade_check_kind(monkeypatch):
    monkeypatch.setattr(gi, "_call", lambda *a, **k: {"id": JOB, "manager": "Nick", "moves": "x", "kind": "trade_check"})
    assert gi.fetch_job("https://x", "t", JOB)["kind"] == "trade_check"


SECRET = "Sentinel Guy"


def test_ask_gm_price_runs_an_accept_check_and_prints_no_names(monkeypatch, capsys, tmp_path):
    import ask
    seen = {}
    monkeypatch.setattr(gi, "fetch_job", lambda url, tok, j: {"id": JOB, "manager": "Benton", "kind": "trade_check",
                                                              "moves": f"Nick trade Benton: gives {SECRET}; gets X"})

    def check_job(base, manager, text, **k):
        print(f"engine noise naming {SECRET}")
        seen["check"] = (manager, text)
        return {"verdict": "answered", "summary": "s", "result": {"kind": "trade_check", "ok": True}, "run": None}
    monkeypatch.setattr(gi, "check_trade_job", check_job)
    monkeypatch.setattr(gi, "price_trade_job", lambda *a, **k: pytest.fail("an Accept check priced the trade"))
    monkeypatch.setattr(gi, "price_job", lambda *a, **k: pytest.fail("an Accept check priced as moves"))
    monkeypatch.setattr(gi, "post_result", lambda url, tok, j, res: seen.setdefault("posted", res))
    monkeypatch.setenv("GM_WORKER_URL", "https://gm.test")
    monkeypatch.setenv("GM_UPLOAD_TOKEN", "tok")
    assert ask.main(["--base-path", str(tmp_path), "gm-price", "--job", JOB]) == 0
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err
    assert re.fullmatch(rf"gm-price job {JOB} \(trade check\): answered \(fetch \d+\.\d s, pricing \d+\.\d s, post \d+\.\d s\)\n",
                        out.out)
    assert seen["check"][0] == "Benton" and seen["posted"]["verdict"] == "answered"


# =============================================================================
# C. the snapshot's deadline; V5 decision 13's line
# =============================================================================

def test_the_snapshot_carries_the_trade_deadline_from_the_ledgers_reader():
    import inspect
    from modules import gm_snapshot, move_ledger
    assert gm_snapshot._trade_deadline() == move_ledger.trade_deadline().isoformat()
    src = inspect.getsource(gm_snapshot.build)
    assert '"trade_deadline": lambda: _trade_deadline()' in src
    assert 'snap["league"]["trade_deadline"] = v' in src


def test_the_status_line_only_when_set_one_sentence_for_both():
    from modules import gm_price as gp
    rb = {"status": "rebuild", "label": "Rebuild", "priced_for": "Rebuild"}
    bal = {"status": "balanced", "label": "Balanced", "priced_for": None}
    assert gp.status_line(None) is None and gp.status_line(bal) is None
    assert gp.status_line(rb) == ("Team status: Rebuild (it changes Advice's picks and which of his keepers Advice "
                                  "protects; not these numbers).")
    assert gp.status_line(rb, you=True).replace("your", "his") == gp.status_line(rb)
    assert gp.public({"team_status": rb, "_x": 1})["status_line"] == gp.status_line(rb, you=True)
    assert "status_line" not in gp.public({"team_status": bal})
