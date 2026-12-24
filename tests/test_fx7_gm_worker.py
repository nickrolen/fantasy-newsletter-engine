"""
test_fx7_gm_worker.py -- FX7 (claude/HANDOFF_BUG_FIXES_2026-12-23.md): the engine's half of the GM Worker's bug fixes.
The Worker's half: deploy/gm-worker/test/fx7.test.js and fx7_page.test.js. Made-up league.

  D5   a bet's settle voids one whose OTHER side could lose more than the cap
  D1   the NEEDS NICK issue says where to rule, and what happens until he does
  D15  scripts/gm_takeback.py: one statement, refusals, and wrangler's answer read
  E16  a pricing's text names its two counts of starts for what they are
"""
import importlib
import json
import re
import sqlite3
import sys
from pathlib import Path

import pytest

from modules import bets, gm_moves as gmm, gm_price as gp

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
tb = importlib.import_module("gm_takeback")

RULES = {"cap_dollars": 50, "live": True, "custom_days": 7}


def _bet(odds, stake, **kw):
    return {"id": "b1", "market": {"k": "c", "text": "He tops 60"}, "side": "proposer", "line": None, "odds": odds, "stake_cents": stake,
            "proposer": "Dana", "accepter": "Jordan", "state": "matched", "custom_odds": True, **kw}


@pytest.mark.parametrize("odds,stake,ok", [(100, 5000, True), (-10000, 5000, True), (250, 2000, True), (250, 2100, False),
                                           (9900, 5000, False), (9900, 100, False)])
def test_d5_the_cap_is_the_most_either_side_can_lose(odds, stake, ok):
    why = bets.recheck(_bet(odds, stake), RULES)
    assert why is None if ok else why == "the other side could lose more than the $50 cap"


def test_d5_a_bet_past_the_cap_settles_void():
    fin = {9: {"Marcus": 1700.0, "Tyler": 1650.0}}
    b = _bet(400, 5000, market={"k": "m", "week": 9, "a": "Marcus", "b": "Tyler", "kind": "moneyline"}, side="a")
    assert bets.settle_all([b], fin, {}, RULES) == [{"id": "b1", "result": "void", "net_proposer_cents": 0,
                                                     "why": "Void: the other side could lose more than the $50 cap."}]


def test_d1_the_issue_says_where_to_rule():
    pl = gmm.issue_payload({"verdict": "needs_nick", "kind": "move", "code": "K7Q2", "manager": "Tyler", "at": "2026-12-23T14:14:00-08:00",
                            "post": "Tyler: +Leo Vance · GM #K7Q2 · 2:14 PM", "reason": "Leo Vance is on Dana's roster"})
    for words in ("**Not in the ledger:** Leo Vance is on Dana's roster", "It counts", "It doesn't count", "at the top of your GM",
                  "off limits to everyone"):
        assert words in pl["body"], words


def _db():
    schema = (ROOT / "deploy" / "gm-worker" / "schema.sql").read_text(encoding="utf-8")
    db = sqlite3.connect(":memory:")
    db.executescript(re.search(r"CREATE TABLE IF NOT EXISTS offers \([\s\S]*?\n\);", schema)[0])
    for i, (pair, state, fin) in enumerate([("Garrett|Nick", "accepted", 100), ("Garrett|Nick", "accepted", 200),
                                            ("Garrett|Nick", "declined", 300), ("Benton|Nick", "accepted", 400)]):
        db.execute("INSERT INTO offers (id, sender, receiver, pair, trade, job, state, created, until, expires, finished) "
                   "VALUES (?, 'a', 'b', ?, ?, ?, ?, 1, 'x', 1, ?)", (str(i), pair, f"t{i}", str(i), state, fin))
    return db


def test_d15_takes_back_the_two_managers_last_accepted_trade_only():
    db = _db()
    if sqlite3.sqlite_version_info < (3, 35):
        pytest.skip("this SQLite has no RETURNING (D1's does)")
    assert tb.sql_for("Nick", "Garrett") == tb.sql_for("Garrett", "Nick")
    assert [r[0] for r in db.execute(tb.sql_for("Nick", "Garrett")).fetchall()] == ["t1"]
    assert [r[0] for r in db.execute("SELECT state FROM offers ORDER BY id")] == ["accepted", "undone", "declined", "accepted"]
    assert db.execute("SELECT finished > 1000 FROM offers WHERE id = '1'").fetchone()[0] == 1
    assert db.execute(tb.sql_for("Hayden", "Garrett")).fetchall() == []


def test_d15_the_script_refuses_reads_wrangler_and_says_what_it_did(monkeypatch, capsys):
    ran = []

    class R:
        returncode, stderr = 0, ""
        stdout = "\N{CLOUD} wrangler\n" + json.dumps([{"results": [{"trade": "Nick trade Garrett: gives A; gets B",
                                                                   "accepted_at": "2026-12-24T18:00:00.000Z"}], "success": True}])
    monkeypatch.setattr(tb.shutil, "which", lambda n: "npx")
    monkeypatch.setattr(tb.subprocess, "run", lambda cmd, **k: ran.append((cmd, k)) or R)
    from modules.data_loader import MANAGERS
    a, b = MANAGERS[:2]
    assert tb.main([a, "Zed"]) == 1 and tb.main([a, a]) == 1 and tb.main([a, b, "--dry-run"]) == 0 and ran == []
    assert tb.main([a.lower(), b]) == 0
    assert len(ran) == 1 and ran[0][0][-1] == tb.sql_for(a, b) and "--remote" in ran[0][0] and ran[0][1]["cwd"] == tb.WORKER
    assert "Taken back (accepted 2026-12-24): Nick trade Garrett: gives A; gets B" in capsys.readouterr().out
    R.stdout = json.dumps([{"results": [], "success": True}])
    assert tb.main([a, b]) == 0 and "Nothing to take back" in capsys.readouterr().out
    R.stdout = "what"
    assert tb.main([a, b]) == 1


def test_e16_the_text_names_both_counts_of_starts():
    week = {"week": 10, "opponent": "Tyler", "days": 7, "wp_before": 0.5, "wp_after": 0.51, "dwp": 0.01, "dpts": 3.0, "dstarts": -0.3}
    assert gp._week_lines([week]) == ["  Wk 10: vs Tyler 50.0% \u2192 51.0% (+1.0%); points +3.0; average starts \u22120.3"]
    src = (ROOT / "modules" / "gm_price.py").read_text(encoding="utf-8")
    assert "These are his card's starts; the average starts above" in src
    prompt = (ROOT / "deploy" / "gm-worker" / "src" / "prompt.js").read_text(encoding="utf-8")
    assert "Say the days' count; if you give the average, call it that." in prompt
