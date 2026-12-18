"""S4 job 2 (from G1's use, 11-30): the GM scout prints Team > Stats' own
strings: rates as percentages, vs projection signed with one decimal, every
stat with Team > Stats' rank text, Bench points ranked most to least.
Made-up league and names only."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modules import gm_scout as gs                       # noqa: E402

MINUS = "−"


def _stats_world():
    ms = ["Marcus", "Tyler", "Dana", "Jordan"]
    vals = {
        "Marcus": {"points_for": 5012.4, "points_lost": 120.5, "starts_lost": 6, "blunders": 3,
                   "blunder_points": 41.0, "bench_points": 312.5, "seats_filled": 0.7, "start_rate": 0.8,
                   "out_rate": 0.2, "vs_projection": -0.004, "luck": 0.52, "pickups": 9},
        "Tyler": {"points_for": 4800.0, "points_lost": 99.0, "starts_lost": 4, "blunders": 1,
                  "blunder_points": 10.0, "bench_points": 401.0, "seats_filled": 0.82, "start_rate": 0.75,
                  "out_rate": 0.12, "vs_projection": 0.031, "luck": -0.4, "pickups": 12},
        "Dana": {"points_for": 4700.0, "points_lost": 150.0, "starts_lost": 8, "blunders": 5,
                 "blunder_points": 60.0, "bench_points": 180.25, "seats_filled": 0.66, "start_rate": 0.7,
                 "out_rate": 0.25, "vs_projection": 0.0, "luck": 0.0, "pickups": 9},
        "Jordan": {"points_for": 4650.0, "points_lost": 80.0, "starts_lost": 3, "blunders": 2,
                   "blunder_points": 22.0, "bench_points": 250.0, "seats_filled": 0.9, "start_rate": 0.85,
                   "out_rate": 0.1, "vs_projection": 0.012, "luck": -0.12, "pickups": 4},
    }
    return {"managers": ms, "values": vals, "support": {}, "current": True, "last_day": date(2026, 11, 30)}


@pytest.fixture()
def scout_stats(monkeypatch):
    from modules import team_stats as ts
    st = _stats_world()
    monkeypatch.setattr(ts, "load_season", lambda *a, **k: None)
    monkeypatch.setattr(ts, "season_stats", lambda *a, **k: st)
    ctx = SimpleNamespace(base=str(ROOT), data=None)
    return st, {m: gs._stats(ctx, m) for m in st["managers"]}


def _minimal():
    return {"manager": "Marcus", "as_of": "2026-12-02T08:00:00-08:00",
            "odds": {"record": "4-3", "title": 41.2, "playoff": 30.0, "cup": 22.5},
            "roster": {"players": []}, "adds": {"budget": 3, "weeks": [], "pending_claims": []},
            "opponents": {}, "grid": [],
            "weak_spots": {"empty_seats_3wk": {}, "empty_days_3wk": 0, "light_days_3wk": 0},
            "advice": {}, "trades": {}, "seconds": {"total": 0}}


def test_each_scout_line_is_formatted_as_team_stats_shows_it(scout_stats):
    _, by = scout_stats
    lines = gs.summary_text({**_minimal(), "stats": by["Marcus"]}).splitlines()
    want = ["  Points for: 5,012.4 (1st)", "  Points lost: 120.5 (3rd)", "  Starts lost: 6 (3rd)",
            "  Blunders: 3 (3rd)", "  Blunder points: 41.0 (3rd)", "  Bench points: 312.5 (2nd most)",
            "  Seats filled: 70.0% (3rd)", "  Start rate: 80.0% (2nd)", "  Out rate: 20.0% (3rd)",
            f"  Vs projection: {MINUS}0.4% (4th)", "  Luck (wins): +0.5 (1st)", "  Pickups: 9 (T-2nd most)"]
    i = lines.index("Team › Stats (rank of 4):")
    assert lines[i + 1:i + 1 + len(want)] == want


def test_a_zero_vs_projection_and_the_neutral_ends(scout_stats):
    _, by = scout_stats
    dana = {x["key"]: x for x in by["Dana"]["lines"]}
    assert dana["vs_projection"]["text"] == "0.0%"                 # never "-0.0%" (DEC1)
    assert dana["bench_points"]["rank_text"] == "least"
    assert {x["key"]: x for x in by["Tyler"]["lines"]}["bench_points"]["rank_text"] == "most"
    assert {x["key"]: x for x in by["Tyler"]["lines"]}["vs_projection"]["text"] == "+3.1%"


def test_the_numbers_stay_numbers_in_the_json(scout_stats):
    _, by = scout_stats
    m = {x["key"]: x for x in by["Marcus"]["lines"]}
    assert m["seats_filled"]["value"] == 0.7 and m["seats_filled"]["rank"] == 3
    assert m["bench_points"]["value"] == 312.5 and m["bench_points"]["rank"] is None   # no direction


def test_every_value_and_rank_is_team_stats_own(monkeypatch):
    """The made-up league's full season (the TS2 fixture) through Team > Stats'
    own builder and through the scout: the same value and rank strings for
    every stat the scout prints (Bench points' order included)."""
    sys.path.insert(0, str(ROOT / "tests"))
    import hub_v2_tstats_fixture as TF
    from modules import team_stats as ts
    from modules.hub_v2 import team_stats_parts as tsp
    st = TF.season_stats("2026-27", True)
    monkeypatch.setattr(ts, "load_season", lambda *a, **k: None)
    monkeypatch.setattr(ts, "season_stats", lambda *a, **k: st)
    built = tsp.build({"2026-27": st}, TF.title_odds())["teams"]
    seen = 0
    for m in st["managers"]:
        page = built[("2026-27", m)]["chips"]
        rows = {r["key"]: r for c in ts.CHIPS if c != "summary" for r in page[c]}
        lines = gs._stats(SimpleNamespace(base=str(ROOT), data=None), m)["lines"]
        for x in lines:
            assert (x["text"], x["rank_text"]) == (rows[x["key"]]["value"], rows[x["key"]]["rank"]), (m, x["key"])
            seen += 1
        bp = {x["key"]: x for x in lines}["bench_points"]
        assert bp["rank_text"] and bp["rank_text"].endswith(("most", "least"))
    assert seen >= 4 * 10


def test_the_scout_has_no_formatter_of_its_own():
    src = (ROOT / "modules" / "gm_scout.py").read_text(encoding="utf-8")
    assert "tsp.stat_row(" in src and "(rank {" not in src and ':.1f}" if isinstance(v, float)' not in src
