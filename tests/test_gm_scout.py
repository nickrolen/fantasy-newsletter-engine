"""
G1 (claude/HANDOFF_G1_GM_ENGINE_TOOLS_2026-11-30.md s.2): scout. The grid
summary is Team > Schedule's own numbers (the same days and the same
ranges.Source.team), the odds and trades read their files as written, the
text carries every field; the real-state pass (every field, read-only) is slow.
Made-up league and names (tests/hub_5d2_world.py) only.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import hub_5d2_world as W                                # noqa: E402
from modules import gm_context                           # noqa: E402
from modules import gm_scout as gs                       # noqa: E402

DAY = date(2026, 12, 2)


@pytest.fixture(scope="module")
def grid():
    w = W.world(today=DAY)
    return gm_context.Grid(w["src"], w["fa_av"], w["wk_dates"], DAY, w["week"]), w


def test_the_grid_summary_is_team_schedules_numbers(grid):
    from modules.hub_v2 import schedule
    g, w = grid
    weeks = [x["w"] for x in schedule.shown_weeks(g.week, g.wk_dates, DAY)]
    for m in W.MGRS:
        rows = gs.grid_summary(g, m, weeks)
        assert [r["week"] for r in rows] == weeks
        for r, x in zip(rows, schedule.shown_weeks(g.week, g.wk_dates, DAY)):
            t = g.src.team(m, x["_days"])                       # Team > Schedule's own call
            assert (r["days"], tuple(r["games"]), tuple(r["starts"]), tuple(r["empty"])) == \
                   (len(x["_days"]), t.games, t.starts, t.empty)
            assert (r["light_days"], r["over_days"]) == (t.light_days, t.over_days)
            assert len(r["light"]) == t.light_days and len(r["over"]) == t.over_days
            # the empty seats by name add up to the empty count on the sure players
            assert sum(r["empty_seats"].values()) == t.empty[1]


def _odds_files(base):
    (base / "output").mkdir(parents=True, exist_ok=True)
    latest = {"schema": 1, "run_id": "r1", "as_of": "2026-12-02T00:05:00-08:00", "week": 7,
              "records": {"Marcus": "4-2"}, "records_after_banked": {"Marcus": "4-3"},
              "title_odds": {"Marcus": 41.2}, "playoff_odds": {"Marcus": 30.0}, "cup_odds": {"Marcus": 22.5},
              "finish_distribution": {"Marcus": {"1": 41.2, "2": 30.0, "3": 20.0, "4": 8.8}}}
    (base / "output" / "title_odds_latest.json").write_text(json.dumps(latest))
    rows = [{"as_of": f"2026-11-{d:02d}T00:05:00-08:00", "week": 5 + (d > 23) + (d > 30), "title_odds": {"Marcus": d}}
            for d in range(17, 31)]
    (base / "output" / "title_odds_history.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")


def test_the_odds_and_their_trend_are_read_as_written(tmp_path, monkeypatch):
    from modules import title_odds_run as tor
    _odds_files(tmp_path)
    monkeypatch.setattr(tor, "load_latest", lambda base: json.loads(
        (Path(base) / "output" / "title_odds_latest.json").read_text()))
    o = gs._odds(tmp_path, "Marcus")
    assert (o["record"], o["record_before_banked"], o["title"], o["playoff"], o["cup"]) == \
           ("4-3", "4-2", 41.2, 30.0, 22.5)
    assert [h["title"] for h in o["trend"]] == list(range(23, 31))
    assert [h["week"] for h in o["by_week"]] == [5, 6]
    assert o["by_week"][-1]["title"] == 30


def test_trades_by_partner(tmp_path):
    (tmp_path / "data" / "historical").mkdir(parents=True)
    (tmp_path / "config").mkdir()
    trades = [{"season": "2024-25", "date": "Jan 5", "trader_manager": "Marcus", "tradee_manager": "Tyler",
               "players": [{"player_name": "A One", "from_manager": "Marcus", "to_manager": "Tyler"},
                           {"player_name": "B Two", "from_manager": "Tyler", "to_manager": "Marcus"}],
               "draft_picks": [{"from_manager": "Tyler", "to_manager": "Marcus"}]},
              {"season": "2025-26", "date": "Feb 2", "trader_manager": "Dana", "tradee_manager": "Marcus",
               "players": [{"player_name": "C Three", "from_manager": "Marcus", "to_manager": "Dana"}],
               "draft_picks": []},
              {"season": "2025-26", "date": "Mar 1", "trader_manager": "Dana", "tradee_manager": "Jordan",
               "players": [], "draft_picks": []}]
    (tmp_path / "data" / "historical" / "all_trades.json").write_text(json.dumps(trades))
    (tmp_path / "config" / "TRADES.json").write_text(json.dumps({"trades": []}))
    t = gs._trades(tmp_path, "Marcus")
    assert t["count"] == 2
    assert t["partners"]["Tyler"] == {"trades": 1, "seasons": ["2024-25"], "players_in": 1, "players_out": 1,
                                      "picks_in": 1, "picks_out": 0, "last": "2025-01-05"}   # FO1: the last trade's day
    assert t["partners"]["Dana"]["last"] == "2026-02-02"
    assert gs.trade_day({"date": "2018-02-27", "season": "2017-18"}) == "2018-02-27"
    assert gs.trade_day({"date": "Feb 2 - Feb 8", "season": "2025-26"}) == "2026-02-02"
    assert gs.trade_day({"date": "Dec 1", "season": "2025-26"}) == "2025-12-01" and gs.trade_day({"date": "x"}) is None
    assert t["recent"][-1] == {"season": "2025-26", "date": "Feb 2", "with": "Dana", "got": [], "gave": ["C Three"],
                               "picks_in": 0, "picks_out": 0}


def test_the_text_carries_every_part():
    res = {"manager": "Marcus", "as_of": "2026-12-02T08:00:00-08:00",
           "odds": {"record": "4-3", "title": 41.2, "playoff": 30.0, "cup": 22.5, "by_week": [{"week": 6, "title": 30.0}]},
           "roster": {"players": [{"player": "A One", "slot": "active", "positions": ["PG"], "fppg": 30.1,
                                   "keep": 0.5, "tag": "Q", "return_date": None, "joining": False},
                                  {"player": "B Two", "slot": "IL", "positions": ["C"], "fppg": 25.0,
                                   "keep": None, "tag": "O", "return_date": "2026-12-10", "joining": False}]},
           "adds": {"budget": 3, "weeks": [{"week": 7, "left": 2}, {"week": 8, "left": 3}],
                    "pending_claims": [{"text": "Marcus move: +C Three -A One"}]},
           "opponents": {"7": "Tyler"},
           "grid": [{"week": 7, "starts": [40, 41], "games": [45, 46], "empty": [9, 10], "light_days": 1,
                     "over_days": 2, "empty_seats": {"C": 4, "Util": 3}, "empty_days": ["2026-12-03"]}],
           "weak_spots": {"empty_seats_3wk": {"C": 4}, "empty_days_3wk": 1, "light_days_3wk": 1},
           "stats": {"lines": [{"label": "Points lost", "value": 120.5, "rank": 2, "text": "120.5",
                                "rank_text": "2nd"}]},
           "advice": {"balanced": [{"describe": "add C Three, drop A One"}],
                      "goals": [{"goal": "Wk 8", "vs_balanced": "claim", "plan": ["add D Four, drop B Two"]}]},
           "trades": {"count": 1, "partners": {"Tyler": {"trades": 1, "seasons": ["2024-25"]}}, "recent": []},
           "seconds": {"total": 1.2}}
    txt = gs.summary_text(res)
    for s in ("Record 4-3", "Title odds (League Champion) 41.2%", "Playoff Champion 30.0%", "Cup 22.5%",
              "A One (PG): 30.1, keep 50.0%, Q", "IL B Two (C): 25.0, keep —, O, back 12-10",
              "week 7 2 of 3", "Pending claims: Marcus move: +C Three -A One",
              "Wk 7 vs Tyler: starts 40–41 of 45–46 games", "empty seat-days C×4, Util×3",
              "Points lost: 120.5 (2nd)", "His Advice (Balanced): add C Three, drop A One",
              "Wk 8 (claim): add D Four, drop B Two", "Trades in this league: 1; Tyler 1 (2024-25)"):
        assert s in txt, s


@pytest.mark.slow
@pytest.mark.real
def test_real_state_scout_has_every_field_and_reads_only():
    if not (ROOT / "output" / "title_odds_latest.json").is_file():
        pytest.skip("no league state")
    sys.path.insert(0, str(ROOT / "scripts"))
    import hash_state
    before = hash_state.record()
    ctx = gm_context.load(ROOT)
    for m in ctx.managers:
        r = gs.scout(ctx, m)
        for k in ("odds", "roster", "adds", "grid", "weak_spots", "stats", "advice", "trades", "opponents"):
            assert r.get(k) is not None, (m, k)
        assert r["roster"]["players"] and len(r["grid"]) >= 1
        assert gs.summary_text({**r, "seconds": {"total": 0}})
    assert hash_state.record() == before
