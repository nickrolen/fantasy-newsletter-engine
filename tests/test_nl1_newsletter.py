"""NL1: the newsletter in the hub's design, with a weekly figure picker
(claude/HANDOFF_NL1_NEWSLETTER_REDESIGN_2026-12-07.md s.6).

Synthetic unless marked: each figure's invariant against the report, the
picker's rules, the dek and the pull quote, the page, and the s.5 contracts
on a synthetic issue. The real week 6 (its draft, its report and the page it
shipped as) runs as slow, read-only tests: the contracts must hold there too.
"""

import copy
import json
import re
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from modules import nl_figures as nf, newsletter_page as npg, newsletter_shape as shape  # noqa: E402
from modules.data_loader import MANAGER_TO_TEAM as T  # noqa: E402
from league_state import needs_state  # noqa: E402

DAYS = [date(2027, 1, 11) + timedelta(days=i) for i in range(7)]
DAILY = {"Nick": [210.5, 150.0, 240.25, 180.0, 260.0, 140.0, 230.0],
         "Hayden": [250.0, 220.0, 150.0, 230.0, 160.0, 230.0, 180.0],
         "Benton": [100.0, 120.0, 110.0, 90.0, 300.0, 310.0, 320.0],
         "Garrett": [200.0, 230.0, 190.0, 250.0, 210.0, 160.0, 150.0]}
CFG = nf.config()


def _report(week=12):
    mus = []
    for a, b in (("Nick", "Hayden"), ("Benton", "Garrett")):
        sa, sb = round(sum(DAILY[a]), 2), round(sum(DAILY[b]), 2)
        mus.append({"manager_a": a, "manager_b": b, "score_a": sa, "score_b": sb,
                    "winner": a if sa > sb else b, "margin": abs(sa - sb),
                    "stats_a": {"missed_breakdown": [{"player": "Ann Arbor", "games": 2, "dates": []}]},
                    "stats_b": {"missed_breakdown": [{"player": "Bo Brook", "games": 3, "dates": []},
                                                     {"player": "Cy Cole", "games": 1, "dates": []}]}})
    return {
        "metadata": {"week": week, "season_year": "2026-2027",
                     "date_range": {"start": DAYS[0].isoformat(), "end": DAYS[-1].isoformat()}},
        "matchup_summaries": mus,
        "team_stats": [{"manager": m, "team_name": T[m], "starts": s, "points_per_start": r,
                        "positional_stats": {"center": {"players": ["Dev Okafor"] if m == "Nick" else []}}}
                       for m, s, r in (("Nick", 50, 28.3), ("Hayden", 42, 33.3),
                                       ("Benton", 45, 30.6), ("Garrett", 44, 31.6))],
        "current_standings": [{"manager": m, "record": r} for m, r in
                              (("Nick", "8-4"), ("Garrett", "7-5"), ("Hayden", "5-7"), ("Benton", "4-8"))],
        "power_rankings": [{"rank": i + 1, "manager": m, "team_name": T[m], "record": r, "title_odds": o,
                            "trend": tr, "trend_value": tv}
                           for i, (m, r, o, tr, tv) in enumerate((("Nick", "8-4", 52.0, "up", 14.0),
                                                                  ("Garrett", "7-5", 31.0, "down", 9.0),
                                                                  ("Hayden", "5-7", 12.0, "flat", 0.4),
                                                                  ("Benton", "4-8", 5.0, "down", 5.4)))],
        "player_of_week": {"winner": {"player_name": "Dev Okafor", "manager": "Nick", "total_fp": 312.4,
                                      "games": 4, "fppg": 78.1, "nba_team": "POR"}},
        "what_if": {"manager_analysis": {
            "Nick": {"total_potential_gain": 40.0, "would_flip_matchup": False},
            "Hayden": {"total_potential_gain": 120.5, "would_flip_matchup": False},
            "Benton": {"total_potential_gain": 15.5, "would_flip_matchup": False},
            "Garrett": {"total_potential_gain": 0.0, "would_flip_matchup": False}}},
        "record_book": {"team_records": [{"record": "Highest Weekly Team Score", "entries": [
            {"rank": 1, "value": 2773.1, "holder": "Hayden", "season": "2024-25", "detail": "Wk 7, 71 games",
             "is_current_season": False},
            {"rank": 2, "value": 2700.0, "holder": "Nick", "season": "2025-26", "detail": "Wk 3",
             "is_current_season": False}]}]},
        "record_updates": [],
    }


def _daily():
    return {m: {d.isoformat(): v for d, v in zip(DAYS, vs)} for m, vs in DAILY.items()}


def _actuals(fppg=None):
    """A player_actuals blob: each player's points and games before the week."""
    fppg = fppg or {"Ann Arbor": (300.0, 10), "Bo Brook": (412.0, 10), "Cy Cole": (99.0, 3)}
    first = DAYS[0] - timedelta(days=10)
    players, names = {}, {}
    for i, (n, (p, g)) in enumerate(fppg.items()):
        days = {}
        for k in range(10):
            d = (first + timedelta(days=k)).isoformat()
            played = k < g
            days[d] = [round(p / g, 4) if played else 0.0, 1 if played else 0]
        players[str(i + 1)] = {"name": n, "days": days}
        names[n] = i + 1
    return {"first_day": first.isoformat(), "players": players, "roster_names": names}


def _lost():
    """team_stats' points lost per manager for the week (nl_figures.points_lost's shape)."""
    def one(p, st, missed, players):
        return {"points_lost": p, "starts_lost": st, "missed": missed, "unvalued": 0, "players": players}
    return {"Nick": one(45.0, 2, 2, [{"player": "Ann Arbor", "starts_lost": 2, "points": 45.0}]),
            "Hayden": one(20.0, 1, 4, [{"player": "Bo Brook", "starts_lost": 1, "points": 20.0}]),
            "Benton": one(60.0, 2, 2, [{"player": "Ann Arbor", "starts_lost": 2, "points": 60.0}]),
            "Garrett": one(0.0, 0, 4, [])}


def _cands(report=None, **kw):
    rep = report or _report()
    src = dict(daily=_daily(), lost=_lost(), title={"weeks": [], "series": {}}, winprob=lambda a, b: None,
               tz=None)
    src.update(kw)
    from modules.league_clock import league_tz
    src["tz"] = src["tz"] or league_tz()
    return nf.candidates(rep, CFG, **src)


def _one(cands, fid, i=None):
    return [c for c in cands if c["id"] == fid and (i is None or c["matchup_index"] == i)][0]


# =============================================================================
# each figure's invariant, against the report
# =============================================================================

def test_game_flow_ends_at_the_scores_and_steps_by_each_days_points():
    rep = _report()
    for i, mu in enumerate(rep["matchup_summaries"]):
        c = _one(_cands(rep), "game_flow", i)
        d = c["data"]
        a, b = mu["manager_a"], mu["manager_b"]
        assert d["cum"][a][-1] == pytest.approx(mu["score_a"]) and d["cum"][b][-1] == pytest.approx(mu["score_b"])
        for m in (a, b):
            steps = [d["cum"][m][0]] + [y - x for x, y in zip(d["cum"][m], d["cum"][m][1:])]
            assert steps == pytest.approx(DAILY[m]) and d["daily"][m] == pytest.approx(DAILY[m])


def test_days_that_dont_sum_to_the_score_are_a_problem_never_a_figure():
    rep = _report()
    rep["matchup_summaries"][0]["score_a"] += 5.0                   # a stat correction after the logs
    cs = _cands(rep)
    for fid in ("game_flow", "daily_margins"):
        c = _one(cs, fid, 0)
        assert not c["eligible"] and not c["available"] and "sum to" in c["problem"]
    picks = nf.pick(cs, CFG)
    assert all(not (p["id"] in ("game_flow", "daily_margins") and p["matchup_index"] == 0) for p in picks)
    rep["figures"] = {"picks": [], "problems": [{"id": "game_flow", "matchup": ["Nick", "Hayden"],
                                                 "problem": _one(cs, "game_flow", 0)["problem"]}],
                      "pull_quote": {"why": "allowed this week"}}
    assert "FIGURE DATA PROBLEM" in nf.figures_markdown(rep)


def test_daily_margins_sum_to_the_margin():
    rep = _report()
    for i, mu in enumerate(rep["matchup_summaries"]):
        d = _one(_cands(rep), "daily_margins", i)["data"]
        assert sum(d["margins"]) == pytest.approx(mu["score_a"] - mu["score_b"])
        assert d["total"] == pytest.approx(mu["score_a"] - mu["score_b"], abs=0.006)


def test_starts_vs_rate_is_team_stats():
    rep = _report()
    ts = {t["manager"]: t for t in rep["team_stats"]}
    for i in (0, 1):
        d = _one(_cands(rep), "starts_vs_rate", i)["data"]
        for m in d["managers"]:
            assert d["starts"][m] == ts[m]["starts"] and d["points_per_start"][m] == ts[m]["points_per_start"]


def _winprob_base(tmp_path, week, rows):
    out = tmp_path / "output"
    out.mkdir(parents=True, exist_ok=True)
    lines = []
    for k, (pa, day) in enumerate(rows):
        lines.append(json.dumps({"schema": 1, "week": week, "run_id": f"r{k}", "trigger": "nightly",
                                 "as_of": datetime.combine(day, time(1, k)).isoformat() + "-08:00",
                                 "league_day": day.isoformat(), "completed_dates": [],
                                 "matchups": [{"manager_a": "Nick", "manager_b": "Hayden", "win_prob_a": pa,
                                               "win_prob_b": round(100 - pa, 2), "banked_a": 0, "banked_b": 0,
                                               "projected_final_a": 1, "projected_final_b": 1},
                                              {"manager_a": "Benton", "manager_b": "Garrett", "win_prob_a": 50,
                                               "win_prob_b": 50, "banked_a": 0, "banked_b": 0,
                                               "projected_final_a": 1, "projected_final_b": 1}]}))
    (out / f"live_lines_week{week}.winprob.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_win_pct_path_is_the_jsonl_rows(tmp_path):
    rows = [(55.0, DAYS[0]), (70.0, DAYS[1]), (22.0, DAYS[3]), (64.5, DAYS[5]), (91.0, DAYS[6])]
    _winprob_base(tmp_path, 12, rows)
    rep = _report()
    pts = nf.win_points(tmp_path, 12, "Nick", "Hayden")
    c = _one(_cands(rep, winprob=lambda a, b: nf.win_points(tmp_path, 12, a, b)), "win_pct_path", 0)
    # Hayden won (1,420.00 to 1,410.75): the figure draws his line, the rows' win_prob_b
    assert [p[1] for p in c["data"]["points"]] == pytest.approx([100 - r[0] for r in rows])
    assert [p[1] for p in c["data"]["points"]] == pytest.approx([p[2] for p in pts])
    assert [p[0] for p in c["data"]["points"]] == [p[0].isoformat() for p in pts]
    assert c["measure"]["swing_against_winner"] == pytest.approx(69.0) and c["eligible"]
    assert c["measure"]["favourite_lost"] is True                                # Nick at 91% at the last update
    assert nf.win_points(tmp_path, 3, "Nick", "Hayden") is None                 # no file: not eligible


def test_injury_cost_is_team_stats_points_lost():
    """Nick, 12-07: the figure draws TS1's points lost (lineup-aware), not games x FPPG."""
    rep, lost = _report(), _lost()
    for i, mu in enumerate(rep["matchup_summaries"]):
        c = _one(_cands(rep), "injury_cost", i)
        for m in (mu["manager_a"], mu["manager_b"]):
            assert c["data"]["per"][m]["total"] == lost[m]["points_lost"]
            assert c["data"]["per"][m]["games"] == lost[m]["starts_lost"]
            assert c["data"]["per"][m]["players"] == lost[m]["players"][:3]
    assert "points lost" in c["caption"] and "FPPG" not in c["caption"]


def test_injury_cost_without_points_lost_is_unavailable():
    c = _one(_cands(lost="team stats' points lost: ValueError: no week"), "injury_cost", 1)
    assert not c["available"] and "no week" in c["why"]
    c = _one(_cands(lost=None), "injury_cost", 1)
    assert not c["available"]
    part = {m: v for m, v in _lost().items() if m != "Garrett"}
    assert not _one(_cands(lost=part), "injury_cost", 1)["available"]


@pytest.mark.slow
def test_points_lost_on_the_real_week_6_is_team_stats_own():
    """Read-only: nl_figures.points_lost is team_stats.counts' week (the one definition)."""
    from modules import team_stats as ts
    from modules.data_loader import CURRENT_SEASON, MANAGERS, load_all_data
    import json as _json
    rp = ROOT / "output" / "stats_report_week6.json"
    if not rp.is_file():
        pytest.skip("no real week-6 report here")
    rep = _json.loads(rp.read_text(encoding="utf-8"))
    data = load_all_data(ROOT)
    got = nf.points_lost(data, 6, nf.week_days(rep), list(MANAGERS), ROOT)
    S = ts.load_season(CURRENT_SEASON, ROOT, data=data, values=True)
    want = ts.counts(S, weeks=[6], managers=list(MANAGERS), starts_lost=True, swaps=False)
    for m in MANAGERS:
        assert got[m]["points_lost"] == pytest.approx(want[m]["weeks"][6].points_lost, abs=0.01)
        assert 0 <= got[m]["starts_lost"] <= got[m]["missed"]


def test_bench_points_is_what_if():
    rep = _report()
    rep["what_if"]["manager_analysis"]["Hayden"]["would_flip_matchup"] = True
    c = _one(_cands(rep), "bench_points")
    got = {r["manager"]: (r["gain"], r["flips"]) for r in c["data"]["rows"]}
    want = {m: (a["total_potential_gain"], a["would_flip_matchup"])
            for m, a in rep["what_if"]["manager_analysis"].items()}
    assert got == want and c["eligible"]


def _record_week(rep, week, value=2811.4):
    rb = rep["record_book"]["team_records"][0]["entries"]
    old_book = copy.deepcopy(rb)
    rb.insert(0, {"rank": 0, "value": value, "holder": "Nick", "season": "2026-27",
                  "detail": f"Wk {week}, 72 games", "is_current_season": True})
    for i, e in enumerate(rb, 1):
        e["rank"] = i
    rep["record_updates"] = [{"type": "highest_weekly_team_score", "value": value, "previous": 2400.0}]
    return old_book


def test_record_falls_new_mark_is_the_update_and_old_mark_the_book_before():
    rep = _report()
    old_book = _record_week(rep, 12)
    c = _one(_cands(rep), "record_falls")
    r = c["data"]["records"][0]
    assert c["eligible"] and r["new"]["value"] == rep["record_updates"][0]["value"] == r["update_value"]
    assert r["old"]["value"] == old_book[0]["value"] and r["old"]["holder"] == old_book[0]["holder"]


def test_a_season_record_or_another_weeks_never_fires():
    rep = _report()
    _record_week(rep, 11)                                              # last week's
    assert not _one(_cands(rep), "record_falls")["eligible"]
    rep = _report()
    rep["record_book"]["team_records"] = [{"record": "Most Games Out (Season)", "entries": [
        {"rank": 1, "value": 74, "holder": "Hayden", "season": "2026-27", "detail": "Wk 12",
         "is_current_season": True}]}]                                  # a season-only list
    assert not _one(_cands(rep), "record_falls")["eligible"]


def _history(tmp_path, weeks):
    out = tmp_path / "output"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for w, odds in weeks.items():
        rows.append(json.dumps({"run_id": f"w{w}", "produced_by": "generate_stats_report (publish)",
                                "as_of": f"2027-01-{w:02d}T07:00:00-08:00", "engine": {}, "engine_key": "x",
                                "seed": 1, "num_simulations": 10, "title_odds": odds, "week": w,
                                "kind": "weekly_build"}))
        rows.append(json.dumps({"run_id": f"n{w}", "produced_by": "nightly.py (nightly)",
                                "as_of": f"2027-01-{w:02d}T09:00:00-08:00", "engine": {}, "engine_key": "x",
                                "seed": 1, "num_simulations": 10, "title_odds": {m: 1.0 for m in odds},
                                "week": w, "kind": "nightly"}))
    (out / "title_odds_history.jsonl").write_text("\n".join(rows) + "\n", encoding="utf-8")


def test_title_odds_path_is_the_history(tmp_path):
    hist = {10: {"Nick": 30.0, "Garrett": 40.0, "Hayden": 20.0, "Benton": 10.0},
            11: {"Nick": 38.0, "Garrett": 40.0, "Hayden": 11.6, "Benton": 10.4}}
    _history(tmp_path, hist)
    rep = _report()
    tp = nf.title_points(tmp_path, rep)
    assert tp["weeks"] == [10, 11, 12]
    for m in hist[10]:
        assert tp["series"][m][:2] == [hist[10][m], hist[11][m]]               # the weekly-build rows, not nightly
    now = {p["manager"]: p["title_odds"] for p in rep["power_rankings"]}
    assert {m: s[-1] for m, s in tp["series"].items()} == now
    c = _one(_cands(rep, title=tp), "title_odds_path")
    assert c["eligible"] and c["measure"]["biggest_move"] == pytest.approx(14.0)


# =============================================================================
# the triggers, at, under and over each threshold
# =============================================================================

def _gf(cum_a, cum_b, winner="a"):
    mu = {"a": "Nick", "b": "Hayden", "i": 0, "winner": "Nick" if winner == "a" else "Hayden",
          "loser": "Hayden" if winner == "a" else "Nick", "margin": abs(cum_a[-1] - cum_b[-1]), "raw": {}}
    da = [cum_a[0]] + [y - x for x, y in zip(cum_a, cum_a[1:])]
    db = [cum_b[0]] + [y - x for x, y in zip(cum_b, cum_b[1:])]
    return nf.game_flow(mu, CFG["library"]["game_flow"], DAYS[:len(cum_a)], (da, db, cum_a, cum_b), T)


def test_game_flow_triggers():
    assert not _gf([10, 5, 30, 40], [5, 10, 20, 30])["eligible"]                 # 2 changes
    assert _gf([10, 5, 30, 40], [5, 10, 20, 50], winner="b")["eligible"]          # 3
    c = _gf([10, 5, 30, 25, 50], [5, 10, 20, 30, 40])                             # 4
    assert c["eligible"] and c["strength"] == pytest.approx(4 / 3, abs=1e-4)
    assert not _gf([100, 200, 400], [199.99, 299.98, 300])["eligible"]            # trailed by 99.99
    c = _gf([100, 200, 400], [200, 300, 300])                                     # 100
    assert c["eligible"] and c["strength"] == pytest.approx(1.0)


def _dm(day_wins_loser, n=6):
    mu = {"a": "Nick", "b": "Hayden", "i": 0, "winner": "Nick", "loser": "Hayden", "margin": 1, "margin_text": "1.0", "raw": {}}
    da = [10.0 if i >= day_wins_loser else 1.0 for i in range(n)]
    db = [5.0 if i >= day_wins_loser else 2.0 for i in range(n)]
    ca = [sum(da[:i + 1]) for i in range(n)]
    cb = [sum(db[:i + 1]) for i in range(n)]
    return nf.daily_margins(mu, CFG["library"]["daily_margins"], DAYS[:n], (da, db, ca, cb), T)


def test_daily_margins_triggers():
    assert not _dm(2)["eligible"] and _dm(3)["eligible"] and _dm(4)["strength"] == pytest.approx(4 / 3, abs=1e-4)


def _wp(vals, winner="Nick"):
    from modules.league_clock import league_tz
    mu = {"a": "Nick", "b": "Hayden", "i": 0, "winner": winner, "loser": "Hayden" if winner == "Nick" else "Nick",
          "margin": 1, "raw": {}}
    t0 = datetime(2027, 1, 11, tzinfo=league_tz())
    pts = [(t0 + timedelta(hours=10 * k), v, 100 - v, "x") for k, v in enumerate(vals)]
    return nf.win_pct_path(mu, CFG["library"]["win_pct_path"], DAYS, pts, T, league_tz())


def test_win_pct_path_triggers():
    assert not _wp([50, 69.9, 30, 99])["eligible"]                                 # fell 39.9
    assert _wp([50, 70, 30, 99])["eligible"]                                       # fell 40
    assert _wp([50, 80, 30, 99])["strength"] == pytest.approx(50 / 40)
    assert not _wp([50, 20, 60, 100])["eligible"]                                  # the climb to 100 isn't a swing
    c = _wp([50, 55, 60, 70], winner="Hayden")                                     # the 70% favourite lost
    assert c["eligible"] and c["measure"]["favourite_lost"] and c["strength"] == pytest.approx(70 / 50)


def test_starts_vs_rate_triggers():
    rep = _report()                                                # matchup 0: Hayden beat Nick
    ts = {t["manager"]: t for t in rep["team_stats"]}
    ts["Hayden"]["starts"], ts["Nick"]["starts"], ts["Nick"]["points_per_start"] = 49, 42, 40.0
    assert not _one(_cands(rep), "starts_vs_rate", 0)["eligible"]               # gap 7
    ts["Hayden"]["starts"] = 50                                                    # gap 8
    c = _one(_cands(rep), "starts_vs_rate", 0)
    assert c["eligible"] and c["strength"] == pytest.approx(1.0)
    ts["Nick"]["points_per_start"] = 20.0                                          # the loser's rate not better
    assert not _one(_cands(rep), "starts_vs_rate", 0)["eligible"]


def test_injury_cost_triggers_above_the_margin_only():
    rep = _report()
    mu = rep["matchup_summaries"][1]                       # Benton v Garrett: Garrett won; Benton missed Ann (2 x 30)
    loser_cost = 2 * 30.0
    for margin, ok in ((loser_cost + 0.01, False), (loser_cost, False), (loser_cost - 0.01, True)):
        mu["score_b"] = round(mu["score_a"] + margin, 2)
        assert _one(_cands(rep, daily=None), "injury_cost", 1)["eligible"] is ok, margin


def test_title_odds_triggers(tmp_path):
    for move, ok in ((9.99, False), (10.0, True), (12.0, True)):
        tp = {"weeks": [11, 12], "series": {"Nick": [52.0 - move, 52.0], "Garrett": [31.0, 31.0],
                                            "Hayden": [12.0, 12.0], "Benton": [5.0, 5.0]}}
        assert _one(_cands(title=tp), "title_odds_path")["eligible"] is ok


# =============================================================================
# the picker
# =============================================================================

def C(fid, mi=None, s=1.0, ok=True):
    return {"id": fid, "section": nf.SECTION[fid], "matchup": ["x", f"y{mi}"] if mi is not None else None,
            "matchup_index": mi, "eligible": ok, "available": True, "strength": s if ok else 0.0,
            "extreme": ok and s >= 2.0}


def ids(picks):
    return [(p["id"], p["matchup_index"]) for p in picks]


def test_one_per_matchup_and_one_per_section():
    cs = [C("game_flow", 0, 1.5), C("injury_cost", 0, 3.0), C("win_pct_path", 1, 1.2),
          C("bench_points", None, 1.1), C("record_falls", None, 1.0), C("title_odds_path", None, 2.0)]
    assert ids(nf.pick(cs, CFG)) == [("injury_cost", 0), ("win_pct_path", 1), ("record_falls", None),
                                     ("bench_points", None), ("title_odds_path", None)]


def test_two_matchups_prefer_different_figures_unless_the_second_has_no_other():
    cs = [C("injury_cost", 0, 3.0), C("injury_cost", 1, 2.0), C("game_flow", 1, 1.1)]
    assert ids(nf.pick(cs, CFG)) == [("injury_cost", 0), ("game_flow", 1)]
    cs = [C("injury_cost", 0, 3.0), C("game_flow", 0, 1.2), C("injury_cost", 1, 5.0)]
    # matchup 1 picks first (its best is stronger), so matchup 0 takes its other figure
    assert ids(nf.pick(cs, CFG)) == [("game_flow", 0), ("injury_cost", 1)]
    cs = [C("injury_cost", 0, 3.0), C("injury_cost", 1, 2.0)]   # no other: both
    assert ids(nf.pick(cs, CFG)) == [("injury_cost", 0), ("injury_cost", 1)]


def test_the_cap_drops_non_matchup_figures_first():
    cfg = copy.deepcopy(CFG)
    cfg["max_per_issue"] = 2
    cs = [C("game_flow", 0, 1.0), C("game_flow", 1, 1.0), C("title_odds_path", None, 9.0)]
    assert ids(nf.pick(cs, cfg)) == [("game_flow", 0), ("game_flow", 1)]
    cfg["max_per_issue"] = 3
    cs = [C("game_flow", 0, 1.0), C("record_falls", None, 1.5), C("bench_points", None, 1.2),
          C("title_odds_path", None, 3.0)]
    assert ids(nf.pick(cs, cfg)) == [("game_flow", 0), ("record_falls", None), ("title_odds_path", None)]


def test_no_repeats_unless_extreme():
    cs = [C("title_odds_path", None, 1.99), C("record_falls", None, 1.0)]
    assert ids(nf.pick(cs, CFG, previous=["title_odds_path"])) == [("record_falls", None)]
    cs = [C("title_odds_path", None, 2.0)]                                         # at repeat_if_strength: runs
    assert ids(nf.pick(cs, CFG, previous=["title_odds_path"])) == [("title_odds_path", None)]


def test_ties_go_by_the_library_order_and_a_rerun_is_identical():
    cs = [C("injury_cost", 0, 1.5), C("game_flow", 0, 1.5), C("daily_margins", 0, 1.5)]
    assert ids(nf.pick(cs, CFG)) == [("game_flow", 0)]
    cs = _cands()
    assert nf.pick(cs, CFG) == nf.pick(copy.deepcopy(cs), CFG)
    assert nf.pick(list(reversed(cs)), CFG) == nf.pick(cs, CFG)


def test_an_empty_week_has_no_figures_and_a_disabled_figure_never_runs():
    assert nf.pick([C("game_flow", 0, ok=False), C("title_odds_path", ok=False)], CFG) == []
    cfg = copy.deepcopy(CFG)
    cfg["library"]["game_flow"]["enabled"] = False
    cs = [dict(C("game_flow", 0, 2.0), enabled=False)]
    assert nf.pick(cs, cfg) == [] and ids(nf.pick(cs, cfg, all_enabled=True)) == [("game_flow", 0)]


@pytest.mark.parametrize("mutate", [
    lambda c: c.pop("newsletter"),
    lambda c: c["newsletter"]["figures"].pop("max_per_issue"),
    lambda c: c["newsletter"]["figures"].__setitem__("max_per_issue", 0),
    lambda c: c["newsletter"]["figures"].__setitem__("repeat_if_strength", "2"),
    lambda c: c["newsletter"]["figures"]["library"].pop("game_flow"),
    lambda c: c["newsletter"]["figures"]["library"].__setitem__("no_such_figure", {"enabled": True}),
    lambda c: c["newsletter"]["figures"]["library"]["game_flow"].pop("comeback_min"),
    lambda c: c["newsletter"]["figures"]["library"]["game_flow"].__setitem__("comeback_min", -1),
    lambda c: c["newsletter"]["figures"]["library"]["bench_points"].__setitem__("enabled", "yes"),
])
def test_a_malformed_config_raises(mutate):
    cfg = json.loads((ROOT / "config" / "league_config.json").read_text(encoding="utf-8"))
    mutate(cfg)
    with pytest.raises(nf.FiguresConfigError):
        nf.config(cfg)


def test_the_config_is_every_figure_in_library_order():
    cfg = json.loads((ROOT / "config" / "league_config.json").read_text(encoding="utf-8"))
    lib = [k for k in cfg["newsletter"]["figures"]["library"] if not k.startswith("_")]
    assert lib == list(nf.LIBRARY) and len(nf.LIBRARY) == 16
    assert CFG["max_per_issue"] == 7 and CFG["repeat_if_strength"] == 2.0


# =============================================================================
# the previous issue, the pull quote flag, the dek
# =============================================================================

def _archive(tmp_path, week, html):
    d = tmp_path / "output" / "hub_archive"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"week{week:02d}-abc.html").write_text(html, encoding="utf-8")
    (d / "index.json").write_text(json.dumps({"version": 1, "issues": [
        {"week": week, "plain": f"week{week:02d}-abc.html"}]}), encoding="utf-8")


def test_the_previous_issue_is_read_from_the_archive(tmp_path):
    assert nf.previous_issue(tmp_path, 8)["found"] is False                         # no archive: none
    _archive(tmp_path, 7, '<figure class="lh-figure" data-figure="game_flow"></figure>'
                          '<blockquote class="lh-pull">x</blockquote><figure data-figure="title_odds_path">')
    p = nf.previous_issue(tmp_path, 8)
    assert p["figures"] == ["game_flow", "title_odds_path"] and p["pull_quote"] is True
    assert nf.previous_issue(tmp_path, 9)["found"] is False                         # no week 8 in it
    _archive(tmp_path, 7, "<p>an old-design issue</p>")
    assert nf.previous_issue(tmp_path, 8)["pull_quote"] is False


def test_the_pull_quote_flag_follows_the_previous_issue(tmp_path):
    rep = _report(week=8)
    _archive(tmp_path, 7, '<blockquote class="lh-pull">x</blockquote>')
    got = nf.build(rep, base=tmp_path, daily=_daily(), actuals=_actuals())
    assert got["pull_quote_allowed"] is False and "issue 7 had one" in got["figures"]["pull_quote"]["why"]
    assert "PULL QUOTE: not allowed: issue 7 had one" in nf.figures_markdown({**rep, **got})
    _archive(tmp_path, 7, "<p>none</p>")
    got = nf.build(rep, base=tmp_path, daily=_daily(), actuals=_actuals())
    assert got["pull_quote_allowed"] is True
    assert "PULL QUOTE: allowed this week" in nf.figures_markdown({**rep, **got})


DEK = "**Dek:** Luka my Balls won by 141.75 while Spayed for Cade came back on the weekend."


def test_the_dek_rules():
    g = _gen()
    with pytest.raises(SystemExit, match="no dek"):
        g.check_dek("## t\n\n### **1. Matchup Summaries**\n", 7)
    g.check_dek("## t\n\n### **1. Matchup Summaries**\n", 6)                       # before issue 7: optional
    g.check_dek("## t\n**Season**\n\n" + DEK + "\n\n### **1. Matchup Summaries**\n", 7)
    long = "**Dek:** " + " ".join(["word"] * 31) + "."
    for bad, why in ((long, "31 words"), ("**Dek:** One. Two.", "one sentence"),
                     ("**Dek:** Nick won <!--lore:x-->.", "lore"), ("**Dek:** No full stop", "one sentence")):
        with pytest.raises(SystemExit, match=why):
            g.check_dek("## t\n\n" + bad + "\n\n### **1. Matchup Summaries**\n", 7)


def test_the_dek_is_claim_checked_and_a_planted_wrong_number_is_caught():
    from modules import claim_check as cc
    from test_claim_check import _V
    v = _V()
    pool = cc.build_pool(v, [("r", {"Nick": {"margin": 141.75, "games": 4}})], [], [])
    head = "## **Title**\n\n"
    ok = head + "**Dek:** Nick won by 141.75 over 4 games.\n\n### **1. Matchup Summaries**\n\nText.\n"
    assert [f.token for f in cc.check(ok, pool, v) if f.kind == "unsupported_number"] == []
    bad = ok.replace("141.75", "151.75")
    assert "151.75" in [f.token for f in cc.check(bad, pool, v) if f.kind == "unsupported_number"]


def _draft_s1(pull, where="s1"):
    s1 = (f"### **1. Matchup Summaries**\n\n**{T['Nick']} 1410.75 def. {T['Hayden']} 1420.00**\n\n"
          "First paragraph. This line is worth repeating.\n\nSecond paragraph.\n\n"
          + (pull + "\n\n" if where == "s1" else "")
          + f"**{T['Garrett']} 1390.00 def. {T['Benton']} 1350.00**\n\nAnother paragraph.\n\n"
          + (pull + "\n\n" if where == "s1b" else ""))
    s2 = "### **2. Report Cards**\n\nText.\n\n" + (pull + "\n" if where == "s2" else "")
    return "## t\n\n" + s1 + s2


def test_the_pull_quote_refusals():
    npg_ = npg
    pull = "**Pull quote:** This line is worth repeating."
    assert npg_.pull_quote_problems(_draft_s1(pull), True) == []
    assert npg_.pull_quote_problems(_draft_s1(pull.replace("This", "\"This")), True) == []
    assert any("not allowed" in p for p in npg_.pull_quote_problems(_draft_s1(pull), False))
    assert any("built before NL1" in p for p in npg_.pull_quote_problems(_draft_s1(pull), None))
    assert any("outside Section 1" in p for p in npg_.pull_quote_problems(_draft_s1(pull, "s2"), True))
    assert any("word for word" in p for p in npg_.pull_quote_problems(_draft_s1(pull, "s1b"), True))
    assert any("word for word" in p for p in
               npg_.pull_quote_problems(_draft_s1("**Pull quote:** This line is worth a repeat."), True))
    two = _draft_s1(pull).replace("Second paragraph.", "Second paragraph.\n\n" + pull)
    assert any("2 pull quotes" in p for p in npg_.pull_quote_problems(two, True))
    with pytest.raises(SystemExit, match="pull quote"):
        _gen().check_pull_quote(_draft_s1(pull), {"pull_quote_allowed": False})


# =============================================================================
# the page
# =============================================================================

def _gen():
    import newsletter_html_generator as g
    return g


def _synthetic_issue():
    """A full synthetic issue: draft and report, with every figure the report
    can carry forced into its picks (cands' data), a dek and a pull quote."""
    rep = _report()
    _record_week(rep, 12)
    rep["what_if"]["manager_analysis"]["Hayden"]["would_flip_matchup"] = True
    tp = {"weeks": [10, 11, 12], "series": {"Nick": [30, 38, 52], "Garrett": [40, 40, 31],
                                            "Hayden": [20, 11.6, 12], "Benton": [10, 10.4, 5]}}
    cs = _cands(rep, title=tp)
    picks = [_one(cs, "game_flow", 0), _one(cs, "injury_cost", 1), _one(cs, "record_falls"),
             _one(cs, "bench_points"), _one(cs, "title_odds_path")]
    rep["figures"] = {"picks": [nf._public(p, True) for p in picks], "pull_quote": {"allowed": True}}
    rep["pull_quote_allowed"] = True
    rep["glance"] = nf.glance(rep, {"looking_ahead": {"matchup_previews": [
        {"betting_line": {"manager_a": "Nick", "manager_b": "Hayden", "win_prob_a": 40, "win_prob_b": 60,
                          "spread_a": 60.5, "spread_b": -60.5}},
        {"betting_line": {"manager_a": "Benton", "manager_b": "Garrett", "win_prob_a": 55, "win_prob_b": 45,
                          "spread_a": -12, "spread_b": 12}}]}})
    sa = rep["matchup_summaries"]
    draft = (
        "## **CHS Alumni Fantasy Basketball League -- Week 12 Newsletter**\n\n**Season 2026-27 | Week 12**\n\n"
        "**Dek:** A made-up week for the page's tests.\n\n---\n\n"
        f"### **1. Matchup Summaries**\n\n**{T['Nick']} {sa[0]['score_a']:.2f} def. {T['Hayden']} "
        f"{sa[0]['score_b']:.2f}**\n\n*{T['Nick']} (8-4): 50 starts, 28.30 points per start*\n\n"
        "The first paragraph of matchup one. A line worth repeating.\n\nThe second paragraph of matchup one.\n\n"
        "**Pull quote:** A line worth repeating.\n\n"
        f"**{T['Benton']} {sa[1]['score_a']:.2f} def. {T['Garrett']} {sa[1]['score_b']:.2f}**\n\n"
        "The first paragraph of matchup two.\n\n"
        f"### **2. Report Cards**\n\n**Nick ({T['Nick']}) -- A-**\n\nGrade paragraph.\n\n"
        f"**Benton ({T['Benton']}) -- D+**\n\nAnother grade paragraph.\n\n"
        f"### **3. Betting Lines**\n\nThese are next week's lines.\n\n**{T['Nick']} vs {T['Garrett']}**\n\n"
        f"*Line: {T['Nick']} -64.5 ({T['Garrett']} +64.5) | O/U: 4100*\n"
        f"*Win Prob: {T['Nick']} 66.00% | {T['Garrett']} 34.00%*\n"
        f"*Moneyline: {T['Nick']} -194 | {T['Garrett']} +194*\n"
        f"*Avg Score: {T['Nick']} 2082.10 | {T['Garrett']} 2017.60*\n\n"
        "Nick has three more starts. The weekend decides it.\n\n" + shape.NEXT_WEEK_POINTER + "\n\n"
        f"**{T['Hayden']} vs {T['Benton']}**\n\n*Line: {T['Hayden']} -10.5 ({T['Benton']} +10.5) | O/U: 3900*\n"
        f"*Win Prob: {T['Hayden']} 55.00% | {T['Benton']} 45.00%*\n"
        f"*Moneyline: {T['Hayden']} -122 | {T['Benton']} +122*\n"
        f"*Avg Score: {T['Hayden']} 1955.25 | {T['Benton']} 1944.75*\n\n"
        "Close all week.\n\n" + shape.NEXT_WEEK_POINTER + "\n\n"
        "### **4. Player of the Week**\n\n**Dev Okafor**\n\n*312.40 FP over 4 games (78.10 FPPG)*\n\n"
        "Okafor paragraph.\n\n"
        "### **5. Fun Facts**\n\n- A fact.\n\n- Another fact.\n\n"
        "### **6. What If?**\n\n- A what-if.\n\nThe what-if summary.\n\n"
        "### **7. Power Rankings**\n\n| Rank | Team | Record | Title Odds | Trend |\n|---|---|---|---|---|\n"
        + "".join(f"| {i + 1} | {T[m]} | {r} | {o}% | {t} |\n" for i, (m, r, o, t) in enumerate(
            (("Nick", "8-4", "52.0", "^"), ("Garrett", "7-5", "31.0", "v"), ("Hayden", "5-7", "12.0", "->"),
             ("Benton", "4-8", "5.0", "v"))))
        + "\nThe rankings paragraph.\n\n"
        "### **8. Stats Corner**\n\n**Top Performances**\n\n| Rank | Player | NBA Team | Manager | FP | Date | Opponent |\n"
        "|---|---|---|---|---|---|---|\n| 1 | Dev Okafor | POR | Nick | 94.00 | 2027-01-14 | @LAL |\n"
        "| 2 | Ike Mbeki | NYK | Hayden | 88.50 | 2027-01-12 | BOS |\n\n"
        "**Worst Performances**\n\n| Rank | Player | NBA Team | Manager | FP | Date | Opponent |\n"
        "|---|---|---|---|---|---|---|\n| 1 | Kade Moss | MIA | Benton | 6.50 | 2027-01-13 | ORL |\n"
        "| 2 | Sam Hale | UTA | Garrett | 8.00 | 2027-01-15 | DEN |\n\n"
        "**Waiver Pickups**\n\n| Player | NBA Team | Manager | GP | Total FP | FPPG |\n|---|---|---|---|---|---|\n"
        "| Arlo Finch | CHI | Hayden | 4 | 140.00 | 35.00 |\n\n"
        "### **9. Around the NBA**\n\n- **A headline**\n\nA story.\n\n"
        "### **10. Rumor Mill**\n\nA rumor.\n\n**Trade Ideas**\n\n- **Nick sends A <-> Hayden sends B**\n\nWhy.\n\n"
        "**Hot Streaks**\n\n- **Dev Okafor** (Nick): 30% above projection.\n\n"
        "**Slump Watch**\n\n- **Kade Moss** (Benton): 25% below projection.\n\n" + shape.ADVICE_POINTER + "\n")
    return draft, rep


@pytest.fixture(scope="module")
def issue():
    draft, rep = _synthetic_issue()
    sched = {"weeks": [{"week": 12, "start_date": "2027-01-11", "end_date": "2027-01-17"},
                       {"week": 13, "start_date": "2027-01-18", "end_date": "2027-01-24"}]}
    html = npg.render_issue(draft, rep, week=12, legacy=False, helmet_uri="data:image/png;base64,AAAA",
                            schedule=sched)
    return draft, rep, html


def test_the_masthead_is_the_title_and_two_helmets_and_no_headline(issue):
    _d, _r, html = issue
    head = html[html.index('<header class="lh-masthead'):html.index("</header>")]
    assert "CHS Alumni Weekly Newsletter" in head and head.count('class="nl-helmet') == 2
    assert head.count("nl-helmet--r") == 1 and 'class="lh-masthead__headline' not in html
    assert '<p class="lh-masthead__dek">A made-up week for the page' in head
    assert [a for a in re.findall(r'<a href="#[^"]+">([^<]+)</a>', head)] == [
        "Matchups", "Report cards", "Lines", "Player of the Week", "Fun facts", "What if?", "Rankings",
        "Stats corner", "Around the NBA", "Rumor mill"]
    assert "Hub" not in re.findall(r">([^<]+)</a>", head)


def test_the_kicker_date_is_the_first_day_of_the_next_week_from_the_schedule(issue):
    assert "Issue 12 · Mon Jan 18" in issue[2]
    sched = json.loads((ROOT / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))
    w7 = [w for w in sched["weeks"] if w["week"] == 8][0]["start_date"]
    assert npg.publish_date(7, sched) == date.fromisoformat(w7)                    # 12-14, after the 14-day week


def test_the_glance_tiles_come_from_the_report(issue):
    _d, rep, html = issue
    mus = nf.matchups(rep)
    high = max(max(m["score_a"], m["score_b"]) for m in mus)
    close = min(m["margin"] for m in mus)
    tiles = re.findall(r'<span class="lh-label">([^<]+)</span><span class="lh-kpi__value">([^<]+)</span>'
                       r'<span class="lh-kpi__ctx">([^<]+)</span>', html)
    assert tiles[0][:2] == ("High score", nf.pts(high))
    assert tiles[1][:2] == ("Closest game", f"{nf.pts(close)} pts")
    assert tiles[2][:2] == ("The lines", "1 of 2") and "the +12.0 dog won" in tiles[2][2]
    g = nf.glance(_report(), None)                                                 # no prior line: Biggest win
    assert g["tiles"][2]["label"] == "Biggest win"


def test_the_score_cards_are_the_reports_scores_and_records(issue):
    _d, rep, html = issue
    for mu in rep["matchup_summaries"]:
        for m, s in ((mu["manager_a"], mu["score_a"]), (mu["manager_b"], mu["score_b"])):
            rec = {r["manager"]: r["record"] for r in rep["current_standings"]}[m]
            assert re.search(rf'{re.escape(T[m])}</span><span class="nl-score__mgr">{m} · {rec}</span>'
                             rf'</span><span class="nl-score__pts">{re.escape(nf.pts(s))}</span>', html), m


def test_figures_sit_after_the_first_paragraph_and_carry_their_id(issue):
    _d, rep, html = issue
    i_p1 = html.index("The first paragraph of matchup one.")
    i_fig = html.index('data-figure="game_flow"')
    assert i_p1 < i_fig < html.index("The second paragraph of matchup one.")
    i2 = html.index("The first paragraph of matchup two.")
    assert i2 < html.index('data-figure="injury_cost"')
    for fid in ("record_falls", "bench_points", "title_odds_path"):
        assert html.count(f'data-figure="{fid}"') == 1
    assert 'class="nl-grid' not in html                                          # NL1B: the grid is a picked figure
    assert html.count('<blockquote class="lh-pull">') == 1
    assert html.index("The second paragraph of matchup one.") < html.index('class="lh-pull"')


def test_potw_has_no_podium_and_initials_without_a_photo(issue):
    html = issue[2]
    assert "podium" not in html.lower() and "potw-img" not in html
    assert '<span class="nl-potw__ini" aria-hidden="true">DO</span>' in html
    assert "<h3 class=\"nl-potw__name\">Dev Okafor</h3>" in html and "C · POR" in html
    for lab, v in (("Fantasy pts", "312.4"), ("Games", "4"), ("FPPG", "78.1")):
        assert f'<span class="lh-label">{lab}</span><span class="lh-kpi__value">{v}</span>' in html


def test_stats_corner_has_no_panels_and_the_page_no_script_and_no_font_request(issue):
    html = issue[2]
    for gone in ("sc-subnav", "sc-donut", "sc-rb-", "sc-hist-table", "sc-pickup-table", "sc-h2h", "data-viz=\"draft",
                 "paginateTable", "onclick", "<script", "googleapis", "gstatic"):
        assert gone not in html, gone
    assert "@font-face" in html and "data:font/woff2;base64," in html
    assert len(html.encode("utf-8")) < 600_000


def test_report_cards_and_rankings_in_the_hubs_components(issue):
    html = issue[2]
    assert 'lh-grade-badge lh-g-a' in html and 'lh-grade-badge lh-g-d' in html
    assert '<span class="lh-delta lh-delta--up">▲ 14.0</span>' in html
    assert '<span class="lh-delta lh-delta--flat">steady</span>' in html
    assert 'class="nl-two"' in html and html.count('class="lh-card nl-card"') == 2


def test_the_contracts_on_the_synthetic_issue(issue):
    """s.5: hub_matchups' blocks, the table check, gm_pack's lines, the fonts."""
    from modules import hub_matchups as hm, published_tables as pt, gm_pack as gp
    from modules.hub_v2 import fonts
    draft, rep, html = issue
    blocks = hm.newsletter_blocks(html, [{"manager_a": "Nick", "manager_b": "Garrett"},
                                         {"manager_a": "Hayden", "manager_b": "Benton"}], T, 12)
    assert blocks[("Nick", "Garrett")] == {
        "paragraphs": ["Nick has three more starts. The weekend decides it."],
        "line": f"{T['Nick']} -64.5 / -194, O/U 4100"}
    assert blocks[("Hayden", "Benton")]["paragraphs"] == ["Close all week."]
    assert '<p>On the hub' not in html and "<p class=\"lh-prose\"><strong>On the hub" not in html
    root = pt.parse(html)
    got = [(pt._heading_before(t), pt._dispatch(t, pt._heading_before(t)).__name__)
           for t in root.find_all("table")]
    assert got == [("Betting Lines", "check_betting_line"), ("Betting Lines", "check_betting_line"),
                   ("Power Rankings", "check_ranked_table"), ("Top Performances", "check_ranked_table"),
                   ("Worst Performances", "check_ranked_table"), ("Waiver Pickups", "check_per_game_table")]
    findings, unchecked = pt.check_document(html, {"season": None, "standings": {}})
    assert findings == [] and unchecked == []
    lines = gp.issue_lines(html)
    text = "\n".join(lines)
    for _n, h, _c in npg.sections_of(draft):
        assert h in lines
    for para in ("The first paragraph of matchup one. A line worth repeating.", "Okafor paragraph.",
                 "The what-if summary.", "The rankings paragraph.", "Close all week."):
        assert para in text
    assert not any("Day 1" in ln or "Wk 10" in ln for ln in lines)               # an SVG adds no lines
    assert any(ln.startswith("How the week unfolded") for ln in lines)          # but its caption
    a = fonts.audit({"page": html})
    assert a["uncovered"] == []


def test_the_rendered_page_is_the_same_with_scripts_off(issue):
    """No <script>, no inline handler, no <noscript>: the page with JS off is the page."""
    html = issue[2]
    assert not re.search(r"<script|<noscript|\son[a-z]+=", html, re.I)


@pytest.mark.skipif(True, reason="no browser on the VM (no Playwright, no Chrome): the 360-px "
                                 "no-horizontal-scroll check is the reviewer's, on a phone")
def test_no_horizontal_scroll_at_360px():
    pass


# =============================================================================
# the gates, the podium, legacy re-renders
# =============================================================================

def test_podium_is_refused(tmp_path, monkeypatch):
    g = _gen()
    d = tmp_path / "WEEK7_DRAFT.md"
    d.write_text("# x\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["g", "--input", str(d), "--output", str(tmp_path / "o.html"),
                                      "--podium", "assets/podium.png"])
    with pytest.raises(SystemExit, match="the podium left the issue"):
        g.main()
    with pytest.raises(SystemExit, match="the podium left the issue"):
        g.build_newsletter_html("# x\n", str(tmp_path / "o.html"), None, None, "assets/podium.png")


def test_main_refuses_a_week_7_draft_without_a_dek(tmp_path, monkeypatch):
    g = _gen()
    full = "".join(f"### **{n}. {name}**\n\nProse.\n\n" for n, name in g.required_sections())
    d = tmp_path / "WEEK7_DRAFT.md"
    d.write_text("## t\n\n" + full, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["g", "--input", str(d), "--output", str(tmp_path / "o.html")])
    with pytest.raises(SystemExit, match="no dek"):
        g.main()
    src = (ROOT / "scripts" / "newsletter_html_generator.py").read_text(encoding="utf-8")
    main = src[src.index("def main():"):]
    assert main.index("check_cut_blocks(markdown_text)") < main.index("check_dek(markdown_text, week)") \
        < main.index("check_pull_quote(markdown_text, report)") < main.index("out = build_newsletter_html(")


def test_legacy_drops_the_cut_blocks_needs_no_dek_and_writes_nothing(tmp_path):
    draft, rep = _synthetic_issue()
    draft = draft.replace("**Dek:** A made-up week for the page's tests.\n\n", "")
    draft = draft.replace("### **8. Stats Corner**\n\n",
                          "### **8. Stats Corner**\n\n**Keeper Watch**\n\nA keeper paragraph.\n\n"
                          "**Season Best -> Total FP:**\n\n| Rank | Player | Total FP |\n|---|---|---|\n| 1 | X | 9 |\n\n")
    rep.pop("figures")
    rep.pop("glance")
    info = {}
    before = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    html = npg.render_issue(draft, rep, week=12, legacy=True, dek="An approved dek.", base=tmp_path, info=info)
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == before
    assert info["dropped"] == ["Keeper Watch", "Season Best -> Total FP"]
    assert "A keeper paragraph." not in html and "An approved dek." in html
    assert "Top Performances" in html


# =============================================================================
# the wiring: Step 6, Step 6.5, the text
# =============================================================================

def test_step_6_builds_the_figures_and_step_6_5_prints_them():
    rb = (ROOT / "modules" / "report_builder.py").read_text(encoding="utf-8")
    assert "_nl_figures.build(stats_report, base=data.base_path, data=data)" in rb
    assert '"previous": u.previous_value' in rb
    fsr = (ROOT / "scripts" / "format_stats_report.py").read_text(encoding="utf-8")
    assert "figures_block = figures_markdown(data)" in fsr
    draft, rep = _synthetic_issue()
    md = nf.figures_markdown(rep)
    assert "FIGURES" in md and "`game_flow`" in md and "Caption: \"How the week unfolded" in md


def test_the_template_prompts_and_workflow_carry_the_dek_and_pull_quote():
    tpl = (ROOT / "templates" / "newsletter_template.md").read_text(encoding="utf-8")
    assert "**Dek:**" in tpl and "**Pull quote:**" in tpl and "FIGURES" in tpl
    pr = (ROOT / "templates" / "NEWSLETTER_PROMPTS.md").read_text(encoding="utf-8")
    assert "**Dek:**" in pr
    wf = (ROOT / "WEEKLY_WORKFLOW.md").read_text(encoding="utf-8")
    assert "--podium" not in wf and "FIGURES" in wf and "**Dek:**" in wf
    assert "Stats Corner visualizations" not in wf
    from modules import prepare_prompts as pp                       # the dek ask is Part 3's, written last
    parts = [b for b in pp.prompt_blocks(pr) if "Sections 9-10" in b]
    assert parts and "**Dek:**" in parts[0] and parts[0].index("End of Week") < parts[0].index("**Dek:**")


# =============================================================================
# the real week 6 (slow, read-only): the contracts hold on what shipped
# =============================================================================

REAL = ("assets/WEEK6_DRAFT.md", "output/stats_report_week6.json", "output/WEEK6_NEWSLETTER.html")


@pytest.fixture(scope="module")
def week6(tmp_path_factory):
    g = _gen()
    out = tmp_path_factory.mktemp("nl1w6") / "WEEK6.html"
    md = (ROOT / REAL[0]).read_text(encoding="utf-8")
    g.build_newsletter_html(md, str(out), str(ROOT / "assets" / "helmet.png"),
                            stats_report_path=str(ROOT / REAL[1]))
    return out.read_text(encoding="utf-8"), (ROOT / REAL[2]).read_text(encoding="utf-8"), md


@pytest.mark.slow
@needs_state(*REAL, why="the new page against the week-6 issue that shipped")
def test_week6_hub_blocks_are_unchanged(week6):
    from modules import hub_matchups as hm
    new, old, _md = week6
    sched = json.loads((ROOT / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))
    mus = [w for w in sched["weeks"] if w["week"] == 7][0]["matchups"]
    assert hm.newsletter_blocks(new, mus, T, 6) == hm.newsletter_blocks(old, mus, T, 6)


CUT_TABLES = {"Season Waiver Wire ROI", "Head-to-Head Records", "Historical League Standings",
              "Historical Playoff Results", "Historical Luck Index"}


@pytest.mark.slow
@needs_state(*REAL, why="the new page against the week-6 issue that shipped")
def test_week6_every_table_but_the_cut_panels_is_checked_the_same_way(week6):
    from modules import published_tables as pt
    new, old, _md = week6

    def disp(doc):
        root = pt.parse(doc)
        return [(pt._heading_before(t), (pt._dispatch(t, pt._heading_before(t)) or (lambda: 0)).__name__)
                for t in root.find_all("table")]
    # NL1B: the games grid is a figure the picker chooses (this week's page has no pick), checked when it shows
    assert disp(new) == [x for x in disp(old) if x[0] not in CUT_TABLES and x[1] != "check_games_grid"]
    ctx = pt.load_context(ROOT, "2026-27")
    fn, un = pt.check_document(new, ctx)
    fo, uo = pt.check_document(old, ctx)
    assert fn == [] and len(un) <= len(uo)


@pytest.mark.slow
@needs_state(*REAL, why="the new page against the week-6 issue that shipped")
def test_week6_every_heading_and_paragraph_is_in_the_issue_lines_and_the_fonts_draw_it(week6):
    from modules import gm_pack as gp
    from modules.hub_v2 import fonts
    import html as H
    g = _gen()
    new, _old, md = week6
    lines = gp.issue_lines(new)
    text = "\n".join(lines)
    clean = g.strip_draft_comments(md).replace("—", "--").replace("–", "--")
    for _n, h, c in npg.sections_of(clean):
        assert h in lines
        for para in re.split(r"\n\s*\n", c):
            p = " ".join(x.strip() for x in para.strip().split("\n"))
            if not p or p.startswith(("|", "**", "*", "---", "- ")):
                continue
            plain = " ".join(H.unescape(re.sub(r"<[^>]+>", "", g.strip_markdown_formatting(p))).split())
            assert plain in text, plain[:80]
    assert fonts.audit({"page": new})["uncovered"] == []
    assert len(new.encode("utf-8")) < 400_000


@pytest.mark.slow
@needs_state("output/hub_archive/index.json", why="hub_archive.verify on the real archive, read-only")
def test_the_archive_is_untouched():
    from modules import hub_archive
    hub_archive.verify(ROOT)
