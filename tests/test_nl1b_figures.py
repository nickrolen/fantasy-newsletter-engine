"""NL1B: the newsletter's other eight figures (claude/HANDOFF_NL1B_EIGHT_
FIGURES_2026-12-22.md). The made-up league (nl1b_fixture); every figure's
numbers are recounted here from the fixture's inputs, never from the figure.
The real weeks run as slow, read-only tests."""

import copy
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import nl1b_fixture as fx  # noqa: E402
from modules import nl_figures as nf, nl_history as nh, nl_svg, published_tables as pt  # noqa: E402
from league_state import needs_state  # noqa: E402

EIGHT = nf.LIBRARY[8:]
CFG = nf.config()
CFG["library"]["standout_day"]["starts_min"] = 5            # the made-up league has 3-5 starters a team


def cands(rep=None, cfg=CFG, **kw):
    return nf.candidates(rep or fx.report(), cfg, **{**fx.sources(), **kw})


def one(fid, rep=None, cfg=CFG, **kw):
    return next(c for c in cands(rep, cfg, **kw) if c["id"] == fid)


def lib(**over):
    c = copy.deepcopy(CFG)
    for fid, v in over.items():
        c["library"][fid].update(v)
    return c


# =============================================================================
# each figure, recounted from the inputs
# =============================================================================

def test_all_eight_fire_with_every_part_and_draw():
    cs = {c["id"]: c for c in cands()}
    for fid in EIGHT:
        c = cs[fid]
        assert c["eligible"] and c["strength"] >= 1 and not c["problem"], (fid, c["why"])
        assert c["caption"] and c["finding"].endswith(".") and c["aria"] and c["measure"] and c["tests"]
        html = nl_svg.figure(c, fx.SLOT, fx.MONO, fx.TEAM)
        assert f'data-figure="{fid}"' in html and 'aria-label="' in html and "<figcaption>" in html
        assert "None" not in html and "nan" not in html


def test_potw_nights():
    c = one("potw_nights")
    d = fx.actuals()["players"]["0"]["days"]
    played = [(k, v[0]) for k, v in sorted(d.items()) if v[1]]
    before = [p for k, p in played if k < fx.DAYS[0].isoformat()]
    assert c["data"]["average"] == pytest.approx(sum(before) / len(before), abs=0.005)
    assert [(g["day"], g["points"]) for g in c["data"]["games"]] == played[-10:]
    wk = [g["points"] for g in c["data"]["games"] if g["week"]]
    assert sum(wk) == pytest.approx(fx.report()["player_of_week"]["winner"]["total_fp"]) and max(wk) == 94.0
    assert "94.0 on Friday" in c["finding"]


def test_potw_nights_that_dont_add_up_are_a_problem():
    a = fx.actuals()
    a["players"]["0"]["days"][fx.DAYS[4].isoformat()][0] += 3.0               # a stat correction since the report
    c = one("potw_nights", actuals=a)
    assert not c["eligible"] and "269.0" in c["problem"] and "266.0" in c["problem"]


def test_potw_a_benched_night_is_shown_and_named_not_counted():
    rs = fx.rows()
    from dataclasses import replace
    rs = [replace(r, slot="BN") if r.player == "Dev Okafor" and r.date == fx.DAYS[0].isoformat() else r for r in rs]
    rep = fx.report()
    rep["player_of_week"]["winner"].update(total_fp=207.5, games=3)
    c = one("potw_nights", rep, rows=rs)
    assert not c["problem"] and "benched 1/11" in c["caption"]
    assert [g["started"] for g in c["data"]["games"] if g["week"]] == [False, True, True, True]


def test_standout_day():
    by = {}
    for ps in fx.STARTS.values():
        for _pos, _slot, g in ps.values():
            for i, v in g.items():
                by.setdefault(i, []).append(v)
    c = one("standout_day")
    for x in c["data"]["days"]:
        assert x["starts"] == len(by[x["weekday"]])
        assert x["per_start"] == pytest.approx(sum(by[x["weekday"]]) / len(by[x["weekday"]]), abs=0.005)
    rest = [v for i, vs in by.items() if i != 3 for v in vs]
    assert c["measure"]["weekday"] == "Thursday"
    assert c["measure"]["above_pct"] == pytest.approx(100 * (sum(by[3]) / len(by[3]) / (sum(rest) / len(rest)) - 1), abs=0.01)
    assert sum(x["points"] for x in c["data"]["days"]) == pytest.approx(sum(fx.score(m) for m in fx.M))


def test_standout_day_pools_the_two_of_a_weekday_and_leaves_out_a_thin_day():
    from modules.team_stats import Row
    def r(day, fp, n):
        return Row("s", 1, day, "Marcus", n, frozenset({"PG"}), "PG", "PG", True, False, fp)
    per = nf.by_weekday([r("2027-01-11", 10, "a"), r("2027-01-18", 40, "a"), r("2027-01-18", 40, "b"),
                         r("2027-01-12", 20, "a")])
    assert per[0] == {"weekday": 0, "points": 90.0, "starts": 3, "per_start": 30.0}       # over all three, not (10+40)/2
    assert nf.standout(per, 3)["weekday"] == 0 and nf.standout(per, 4) is None


def test_one_swap():
    c = one("one_swap")
    t, m = fx.score("Tyler"), fx.score("Marcus")
    assert (c["data"]["before"], c["data"]["after"], c["data"]["opponent_score"]) == (t, round(t - 12.5 + 61.5, 2), m)
    assert c["data"]["before"] < m < c["data"]["after"] and c["measure"]["manager"] == "Tyler"
    # Jordan's 9.0 doesn't cover a 61.5 loss; a winner's swap never counts
    assert c["measure"]["gain_to_margin"] == pytest.approx(49.0 / (m - t), abs=1e-4)


def test_next_week_games_is_the_grid():
    c = one("next_week_games")
    assert c["data"]["starts"] == {m: sum(g) for m, g in fx.GRID.items()} and c["measure"]["spread"] == 46 - 37
    html = nl_svg.figure(c, fx.SLOT, fx.MONO, fx.TEAM)
    from modules import games_grid as gg
    assert gg.render_html(fx.report()) in html                                          # the report's own grid, whole
    findings, unchecked = pt.check_document(f"<html><body>{html}</body></html>", {"season": None, "standings": {}})
    assert findings == [] and unchecked == [] and 'class="gg-table"' in html


def test_next_week_games_that_dont_add_up_are_a_problem():
    rep = fx.report()
    rep["schedule_strength"]["upcoming_week"]["managers"]["Dana"]["startable_games"] += 1
    assert "Dana" in one("next_week_games", rep)["problem"]


@pytest.mark.parametrize("lines,ok", [({"source": "closing"}, True), ({"source": "own", "after_close": True}, True),
                                      ({"source": "own", "after_close": False}, False), (None, False)])
def test_rosters_must_be_from_after_the_window(lines, ok):
    rep = fx.report()
    rep["metadata"]["lines"] = lines
    for fid in ("next_week_games", "trade_fit"):
        c = one(fid, rep)
        assert c["eligible"] is ok and (ok or "window closed" in c["why"]) and not c["problem"]


def test_luck():
    c = one("luck")
    assert c["measure"]["rank_gap"] == 2 and c["measure"]["manager"] in ("Dana", "Tyler")     # both are 2 apart
    rows = {r["manager"]: r for r in c["data"]["rows"]}
    li = fx.report()["luck_index"]["managers"]
    by_pts = sorted(li, key=lambda m: -li[m]["points_for"])
    for m, r in rows.items():
        assert r["by_points"] == nf.ordinal(by_pts.index(m) + 1) and r["for"] == li[m]["avg_points_for"]


def test_level_records_never_make_a_gap():
    assert nf.rank_spans({"a": 3, "b": 2, "c": 2, "d": 1}) == {"a": (1, 1), "b": (2, 3), "c": (2, 3), "d": (4, 4)}
    assert nf.rank_gap((2, 3), (3, 3)) == 0 and nf.rank_gap((1, 1), (3, 4)) == 2 and nf.rank_gap((4, 4), (1, 2)) == 2
    rep = fx.report()
    for r in rep["current_standings"]:
        r["record"] = "6-6"
    for x in rep["luck_index"]["managers"].values():
        x["actual_wins"] = 6.0
    assert not one("luck", rep)["eligible"]


def test_luck_stops_when_the_two_cover_different_weeks():
    rep = fx.report()
    for x in rep["luck_index"]["managers"].values():
        x["games_played"] = 16                                                       # the playoffs count in one, not the other
    c = one("luck", rep)
    assert not c["available"] and not c["problem"]


def test_waiver_pickups():
    c = one("waiver_pickups")
    a = {p["name"]: p["days"] for p in fx.actuals()["players"].values()}
    wk = {}
    for m, ps in fx.STARTS.items():
        for n, (_p, _s, by) in ps.items():
            wk[n] = sum(by.values())
    order = sorted(wk, key=lambda n: -wk[n])
    for r in c["data"]["rows"]:
        assert r["rank"] == order.index(r["player"]) + 1 <= 10 and r["week_points"] == pytest.approx(wk[r["player"]])
        for who, got in ((r["player"], r["points"]), (r["dropped"], r["dropped_points"])):
            assert got == pytest.approx(sum(v[0] for d, v in a[who].items() if d >= r["since"]))
    assert [(r["player"], r["dropped"], r["since"]) for r in c["data"]["rows"]] == [
        ("Theo Marsh", "Pete Lang", "2026-12-21"), ("Arlo Finch", "Gus Farrow", "2027-01-04")]       # his latest add


def test_waiver_pickups_that_dont_match_the_reports_waiver_numbers_are_a_problem():
    rep = fx.report()
    rep["waiver_roi"]["managers"]["Marcus"]["adds"][0]["total_fp"] = 250.0
    assert "Arlo Finch" in one("waiver_pickups", rep)["problem"]


D = "2027-01-04"


@pytest.mark.parametrize("moves,ledger,want", [
    ([fx.tx(D, "add/drop", [("add", "Dana", "A"), ("drop", "Dana", "B")])], [], "B"),
    ([fx.tx(D, "drop", [("drop", "Dana", "B")]), fx.tx(D, "add", [("add", "Dana", "A")])], [], "B"),
    # two and two in a batch: nobody can say which
    ([fx.tx(D, "drop", [("drop", "Dana", "B")]), fx.tx(D, "drop", [("drop", "Dana", "C")]),
      fx.tx(D, "add", [("add", "Dana", "A")]), fx.tx(D, "add", [("add", "Dana", "E")])], [], None),
    # ... unless the chat claim said so, and Yahoo has that drop
    ([fx.tx(D, "drop", [("drop", "Dana", "B")]), fx.tx(D, "drop", [("drop", "Dana", "C")]),
      fx.tx(D, "add", [("add", "Dana", "A")]), fx.tx(D, "add", [("add", "Dana", "E")])],
     [{"kind": "move", "window": D, "voided": None, "parsed": {"manager": "Dana", "add": ["A"], "drop": ["C"]}}], "C"),
    # ... and what's left after the claimed pair is a pair
    ([fx.tx(D, "drop", [("drop", "Dana", "B")]), fx.tx(D, "drop", [("drop", "Dana", "C")]),
      fx.tx(D, "add", [("add", "Dana", "A")]), fx.tx(D, "add", [("add", "Dana", "E")])],
     [{"kind": "move", "window": D, "voided": None, "parsed": {"manager": "Dana", "add": ["E"], "drop": ["C"]}}], "B"),
    # drop, add, drop, add: each add follows its drop
    ([fx.tx(D, "drop", [("drop", "Dana", "B")]), fx.tx(D, "add", [("add", "Dana", "E")]),
      fx.tx(D, "drop", [("drop", "Dana", "C")]), fx.tx(D, "add", [("add", "Dana", "A")])], [], "C"),
    # a voided test add and its undoing are neither
    ([fx.tx(D, "add", [("add", "Dana", "T")], void=("T",)), fx.tx(D, "drop", [("drop", "Dana", "T")]),
      fx.tx(D, "drop", [("drop", "Dana", "B")]), fx.tx(D, "add", [("add", "Dana", "A")])], [], "B"),
    # FX5 (C7): the drop a voided add took back is no drop: +A -T, then +T [void] -B, is +A -B
    # (with another pair of the day beside it, which used to make it a guess)
    ([fx.tx(D, "drop", [("drop", "Dana", "C")]), fx.tx(D, "add", [("add", "Dana", "E")]),
      fx.tx(D, "add/drop", [("add", "Dana", "A"), ("drop", "Dana", "T")]),
      fx.tx(D, "add/drop", [("add", "Dana", "T"), ("drop", "Dana", "B")], void=("T",))], [], "B"),
    # ... and the player dropped for him was a voided add: +T [void] -B, then +A -T, is +A -B
    ([fx.tx(D, "add/drop", [("add", "Dana", "T"), ("drop", "Dana", "B")], void=("T",)),
      fx.tx(D, "add/drop", [("add", "Dana", "A"), ("drop", "Dana", "T")])], [], "B"),
    # ... a tried and undone swap leaves the real one alone
    ([fx.tx(D, "add/drop", [("add", "Dana", "T"), ("drop", "Dana", "B")], void=("T",)),
      fx.tx(D, "add/drop", [("add", "Dana", "B"), ("drop", "Dana", "T")], void=("B",)),
      fx.tx(D, "add/drop", [("add", "Dana", "A"), ("drop", "Dana", "B")])], [], "B"),
    # another manager's drop, another day's drop, no drop at all
    ([fx.tx(D, "drop", [("drop", "Tyler", "B")]), fx.tx("2027-01-03", "drop", [("drop", "Dana", "C")]),
      fx.tx(D, "add", [("add", "Dana", "A")])], [], None),
])
def test_who_was_dropped_for_him(moves, ledger, want):
    assert nf.dropped_for(moves, ledger, "Dana", "A", D) == want


def test_position_mix():
    c = one("position_mix")
    for r in c["data"]["rows"]:
        tot = {"G": 0.0, "F": 0.0, "C": 0.0}
        for _n, (pos, _s, by) in fx.STARTS[r["manager"]].items():
            tot[fx._group(pos)[0].upper()] += sum(by.values())
        for g in "GFC":
            assert r["share"][g] == pytest.approx(100 * tot[g] / fx.score(r["manager"]), abs=0.01)
        assert sum(r["share"].values()) == pytest.approx(100, abs=0.02)
    rep = fx.report()
    rep["team_stats"][0]["weekly_fp"] += 1
    assert "Marcus" in one("position_mix", rep)["problem"]


def test_trade_fit():
    c = one("trade_fit")
    tot = {m: {"G": 0.0, "F": 0.0, "C": 0.0} for m in fx.M}
    for m, ps in fx.ROSTER.items():
        for _n, pos, f in ps:
            tot[m][fx._group(pos)[0].upper()] += f
    avg = {g: sum(tot[m][g] for m in fx.M) / 4 for g in "GFC"}
    a, b = c["data"]["managers"]
    x, y = c["data"]["positions"]
    for m in (a, b):
        for g in "GFC":
            assert c["data"]["diff"][m][g] == pytest.approx(tot[m][g] - avg[g], abs=0.005)
    four = (tot[a][x] - avg[x], avg[x] - tot[b][x], tot[b][y] - avg[y], avg[y] - tot[a][y])
    assert min(four) > 0                                                              # both ways
    assert c["measure"]["fit_pct"] == pytest.approx(min(100 * v / avg[g] for v, g in zip(four, (x, x, y, y))), abs=0.01)


def test_trade_fit_one_way_is_not_a_fit_and_the_deadline_ends_it():
    assert nf.best_fit({"a": {"G": 30, "F": 0, "C": 0}, "b": {"G": -30, "F": 0, "C": 0}}) is None
    rep, cfg = fx.report(), CFG["library"]["trade_fit"]
    nxt = date.fromisoformat(rep["schedule_strength"]["upcoming_week"]["start_date"])
    assert nf.trade_fit(cfg, rep, fx.TEAM, True, deadline=nxt)["eligible"]
    c = nf.trade_fit(cfg, rep, fx.TEAM, True, deadline=nxt - timedelta(days=1))
    assert not c["available"] and "deadline" in c["why"]
    rep["rosters"]["Dana"].append("Somebody New")
    assert "Dana" in nf.trade_fit(cfg, rep, fx.TEAM, True, deadline=nxt)["problem"]


# =============================================================================
# triggers at, under and over
# =============================================================================

@pytest.mark.parametrize("fid,at,over", [
    ("potw_nights", {"night_min": 94.0}, {"night_min": 94.1}),
    ("next_week_games", {"spread_min": 9}, {"spread_min": 10}),
    ("luck", {"rank_gap_min": 2}, {"rank_gap_min": 3}),
    ("waiver_pickups", {"top_n": 4}, {"top_n": 3}),
])
def test_triggers_hold_at_the_threshold_and_not_past_it(fid, at, over):
    assert one(fid, cfg=lib(**{fid: at}))["eligible"] and not one(fid, cfg=lib(**{fid: over}))["eligible"]


@pytest.mark.parametrize("fid,key,measure", [("standout_day", "above_min_pct", "above_pct"),
                                             ("position_mix", "share_min_pct", "share_pct"),
                                             ("trade_fit", "fit_min_pct", "fit_pct")])
def test_percent_triggers(fid, key, measure):
    v = next(t[1] for t in one(fid)["tests"] if t[0] == measure)
    assert one(fid, cfg=lib(**{fid: {key: v}}))["strength"] == pytest.approx(1.0)
    assert not one(fid, cfg=lib(**{fid: {key: v + 0.01}}))["eligible"]


def test_a_swap_that_only_ties_doesnt_flip_it():
    rep = fx.report()
    rep["what_if"]["manager_analysis"]["Tyler"]["best_swap"]["gain"] = fx.score("Marcus") - fx.score("Tyler")
    assert not one("one_swap", rep)["eligible"]


def test_a_streak():
    g = [("2027-01-01", 10), ("2027-01-02", 30), ("2027-01-03", 31), ("2027-01-04", 32), ("2027-01-05", 5)]
    assert nf.hot_run(g[:4], 25, "2027-01-04") == 3 and nf.hot_run(g[:4], 30, "2027-01-04") == 2
    # FX5 (C15): the last game ended the run, so he "has gone" none; a run from before the week isn't the week's
    assert nf.hot_run(g, 25, "2027-01-04") == 0 and nf.hot_run(g[:4], 25, "2027-01-05") == 0 and nf.hot_run([], 25, "x") == 0
    cfg = lib(potw_nights={"night_min": 200, "streak_over": 1.0})
    c = one("potw_nights", cfg=cfg)
    assert c["eligible"] and c["measure"]["streak"] == 5 and "straight games" in c["finding"]      # 1/8's 66.5, then the week
    assert not one("potw_nights", cfg=lib(potw_nights={"night_min": 200, "streak_over": 1.0,
                                                       "streak_prior_games_min": 13}))["eligible"]


# =============================================================================
# the picker: one swap, extreme, soft failures
# =============================================================================

def test_the_one_swap_outranks_the_bench_it_is_part_of():
    ids = [p["id"] for p in nf.pick(cands(), CFG)]
    assert "one_swap" in ids and "bench_points" not in ids
    # it ran last week and wasn't extreme: the bench is the story again
    cs = [dict(c, extreme=False) if c["id"] == "one_swap" else c for c in cands()]
    ids = [p["id"] for p in nf.pick(cs, CFG, previous=["one_swap"])]
    assert "bench_points" in ids and "one_swap" not in ids


def test_at_most_seven_one_a_section_and_a_rerun_is_identical():
    ps = nf.pick(cands(), CFG)
    assert len(ps) <= 7 and [p["id"] for p in ps] == [p["id"] for p in nf.pick(list(reversed(cands())), CFG)]
    secs = [p["section"] for p in ps if p["section"] != 1]
    assert len(secs) == len(set(secs))


def test_extreme_is_the_top_5_percent_where_history_has_it_else_double():
    hist = {"measures": {"luck": {"rank_gap": {"n": 100, "top5": 3.0}}, "position_mix": {"share_pct": {"n": 100, "top5": None}}}}
    def c(fid, name, v, s):
        return {"id": fid, "eligible": True, "tests": [(name, v, s)]}
    assert nf.extreme(c("luck", "rank_gap", 3, 1.5), hist, 2.0)[0]                       # rare, though not double
    assert not nf.extreme(c("luck", "rank_gap", 2, 2.5), hist, 2.0)[0]                   # double, but common
    assert not nf.extreme(c("position_mix", "share_pct", 99, 9), hist, 2.0)[0]           # nothing is rare enough
    assert nf.extreme(c("trade_fit", "fit_pct", 40, 2.0), hist, 2.0)[0] and not nf.extreme(c("trade_fit", "fit_pct", 39, 1.99), hist, 2.0)[0]
    # a measure that didn't fire can't make the week extreme
    two = {"id": "game_flow", "eligible": True, "tests": [("lead_changes", 9, 0.5), ("winner_max_deficit", 100, 1.0)]}
    h2 = {"measures": {"game_flow": {"lead_changes": {"n": 9, "top5": 5.0}, "winner_max_deficit": {"n": 9, "top5": 178.0}}}}
    assert not nf.extreme(two, h2, 2.0)[0]


def test_every_fired_measure_has_history_or_a_reason_it_doesnt():
    named = {(c["id"], t[0]) for c in cands() for t in c["tests"]}
    for fid, name in named:
        assert name in nh.MEASURES.get(fid, ()) or fid in nh.NO_HISTORY or (fid, name) == ("potw_nights", "streak"), (fid, name)
    assert set(nh.MEASURES) | set(nh.NO_HISTORY) == set(nf.LIBRARY) and not set(nh.MEASURES) & set(nh.NO_HISTORY)


def test_a_source_that_breaks_is_said_and_never_stops_the_issue():
    rep = fx.report()
    del rep["schedule_strength"]["upcoming_week"]["managers"]["Dana"]["daily_detail"]
    rep["waiver_roi"]["managers"]["Marcus"]["adds"][0]["date"] = "not a day"
    res = nf.build(rep, base=None, previous={"week": 11, "found": False, "figures": [], "pull_quote": False, "note": ""},
                   **{**fx.sources(), "actuals": nf.SourceError("data/player_actuals.json: broken")})
    said = {p["id"]: p["problem"] for p in res["figures"]["problems"]}
    assert set(said) >= {"next_week_games", "potw_nights", "waiver_pickups"} and "broken" in said["potw_nights"]
    md = nf.figures_markdown(dict(rep, figures=res["figures"]))
    assert md.count("FIGURE DATA PROBLEM") == len(said)


def test_without_the_logs_the_eight_say_so_quietly():
    rep = fx.report()
    cs = nf.candidates(rep, CFG, daily=fx.sources()["daily"], lost=fx.lost(), title=fx.title(), winprob=fx.winprob)
    for fid in ("potw_nights", "standout_day", "waiver_pickups"):
        c = next(c for c in cs if c["id"] == fid)
        assert not c["available"] and not c["problem"]


# =============================================================================
# the history file
# =============================================================================

def test_top5():
    assert nh.top5(list(range(1, 101))) == (96, 0.05)
    assert nh.top5([1] * 94 + [2] * 6) == (None, None)                                 # 6% are at the top: not rare
    assert nh.top5([1] * 95 + [2] * 5) == (2, 0.05)
    assert nh.top5([0] * 80 + [1] * 17 + [2] * 3) == (2, 0.03)


def test_the_committed_file_loads_and_holds_only_aggregates(tmp_path):
    blob = nh.load()
    from modules.data_loader import MANAGER_TO_TEAM
    text = (ROOT / nh.FILE).read_text(encoding="utf-8")
    assert not any(m in text or t in text for m, t in MANAGER_TO_TEAM.items())
    assert all(set(e) == {"n", "top5", "share"} for f in blob["measures"].values() for e in f.values())
    with pytest.raises(nh.FigureHistoryError):
        nh.load(tmp_path / "none.json")
    bad = copy.deepcopy(blob)
    bad["measures"].pop("luck")
    with pytest.raises(nh.FigureHistoryError):
        nh.check(bad)


@pytest.mark.slow
@needs_state("data/historical/HISTORICAL_PLAYERLOG.json", "data/historical/all_matchups.json",
             "data/historical/NBA_SEASONS.json", why="past seasons, read-only")
def test_the_committed_file_is_what_the_script_builds():
    assert nh.build(ROOT) == nh.load()


# =============================================================================
# the page
# =============================================================================

def _page(fids, legacy_grid=False):
    from modules import newsletter_page as npg
    from modules.data_loader import MANAGERS
    real = dict(zip(fx.M, MANAGERS))                                  # the page's colours are the config's managers

    def conv(x):
        if isinstance(x, dict):
            return {real.get(k, k): conv(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [conv(v) for v in x]
        return real.get(x, x) if isinstance(x, str) else x
    picks = [conv(nf._public(c, True)) for c in cands() if c["id"] in fids]
    rep = conv(fx.report())
    rep["figures"] = {"picks": picks}
    secs = [(4, "Player of the Week", "**Dev Okafor**\n\nFirst potw paragraph.\n\nSecond potw paragraph."),
            (5, "Fun Facts", "- A fact.\n\n- Another."), (6, "What If?", "A what-if.\n\nMore."),
            (7, "Power Rankings", "First rankings paragraph.\n\nLast rankings paragraph."),
            (8, "Stats Corner", "**Waiver Pickups**\n\n| Player | NBA Team | Manager | GP | Total FP | FPPG |\n"
                                "|---|---|---|---|---|---|\n| Arlo Finch | CHI | Nick | 4 | 140.0 | 35.0 |"),
            (10, "Rumor Mill", "A rumor.\n\n**Trade Ideas**\n\n- **A for B**\n\nWhy.\n\n**Hot Streaks**\n\n- **X**: hot.")]
    return npg.render_page("t", secs, report=rep, week=12, fixed_grid=legacy_grid)


def test_each_sits_in_its_section_once():
    html = _page(("potw_nights", "standout_day", "one_swap", "luck", "waiver_pickups", "trade_fit"))
    at = html.index
    assert at("First potw paragraph.") < at('data-figure="potw_nights"') < at("Second potw paragraph.")
    assert at('__title">Fun Facts</h2>') < at('data-figure="standout_day"') < at('__title">What If?</h2>')
    assert at("A what-if.") < at('data-figure="one_swap"') < at("More.")
    assert at("Last rankings paragraph.") < at('data-figure="luck"') < at('__title">Stats Corner</h2>')
    assert at("Arlo Finch</td>") < at('data-figure="waiver_pickups"') < at('__title">Rumor Mill</h2>')
    assert at("A rumor.") < at('data-figure="trade_fit"') < at("Trade Ideas")
    assert html.count("data-figure=") == 6 and "Games Grid" not in html


def test_the_grid_is_on_the_page_once_when_picked_and_always_on_an_old_issue():
    assert _page(("next_week_games",)).count("Week 13 Games Grid") == 1
    assert _page(("luck",), legacy_grid=True).count("Week 13 Games Grid") == 1
    assert _page(("next_week_games",), legacy_grid=True).count("Week 13 Games Grid") == 1


def test_the_page_keeps_nl1s_contracts_with_the_new_figures():
    from modules import gm_pack as gp
    from modules.hub_v2 import fonts
    html = _page(EIGHT)                                               # position_mix and waiver share a section: one shows
    findings, unchecked = pt.check_document(html, {"season": None, "standings": {}})
    assert findings == [] and unchecked == []
    lines = gp.issue_lines(html)
    assert "First potw paragraph." in lines and not any(ln.strip() in ("As started", "Guards", "average") for ln in lines)
    assert fonts.audit({"page": html})["uncovered"] == []
    assert not re.search(r"<script|\son[a-z]+=", html, re.I)


def test_the_svgs_stay_inside_their_box():
    import xml.etree.ElementTree as ET
    for c in cands():
        if c["id"] not in EIGHT or c["id"] == "next_week_games":
            continue
        svg = re.search(r"<svg.*?</svg>", nl_svg.figure(c, fx.SLOT, fx.MONO, fx.TEAM), re.S).group(0)
        root = ET.fromstring(svg)
        _a, _b, w, h = (float(v) for v in root.get("viewBox").split())
        for el in root.iter():
            for k, top in (("x", w), ("cx", w), ("x1", w), ("x2", w), ("y", h), ("cy", h), ("y1", h), ("y2", h)):
                if el.get(k) is not None:
                    assert -0.5 <= float(el.get(k)) <= top + 0.5, (c["id"], el.tag, k, el.get(k))
            if el.tag == "rect":
                assert float(el.get("x")) + float(el.get("width")) <= w + 0.5, c["id"]


# =============================================================================
# wiring and one definition
# =============================================================================

def test_step_6_carries_the_best_swap_and_says_a_problem():
    rb = (ROOT / "modules" / "report_builder.py").read_text(encoding="utf-8")
    assert '"best_swap": max(a.swaps, key=lambda s: s.gain).to_dict() if a.swaps else None' in rb
    assert "FIGURE DATA PROBLEM" in rb


def test_the_template_and_the_workflow_say_the_grid_is_picked():
    t = (ROOT / "templates" / "newsletter_template.md").read_text(encoding="utf-8")
    assert "only in a week the FIGURES block lists `next_week_games`" in t
    assert "16 figures" in (ROOT / "WEEKLY_WORKFLOW.md").read_text(encoding="utf-8")


REAL = ("output/stats_report_week8.json", "data/LINEUPS.xlsx", "data/PLAYERLOG.xlsx", "data/player_actuals.json",
        "data/transaction_log.jsonl", "config/ROSTERS.json")


@pytest.mark.slow
@needs_state(*REAL, why="the real week 8, read-only")
def test_the_real_week_8():
    from modules.data_loader import load_all_data
    from modules.what_if_analyzer import analyze_manager_what_if
    rep = json.loads((ROOT / "output" / "stats_report_week8.json").read_text(encoding="utf-8"))
    data = load_all_data(ROOT, current_week=8)
    for m, a in rep["what_if"]["manager_analysis"].items():
        sw = analyze_manager_what_if(data, m, 8).swaps
        a["best_swap"] = max(sw, key=lambda s: s.gain).to_dict() if sw else None
    fb = nf.build(rep, base=ROOT, data=data)["figures"]
    cs = {c["id"]: c for c in fb["candidates"] if c["id"] in EIGHT}
    assert fb["problems"] == [] and all(c["available"] for c in cs.values()), [(c["id"], c["why"]) for c in cs.values()]


@pytest.mark.slow
@needs_state("config/ROSTERS.json", "data/PLAYERLIST.xlsx", "data/LINEUPS.xlsx", why="today's rosters, read-only")
def test_trade_fits_strength_is_the_rumor_mills():
    """One definition: position_strength is compute_position_needs' total, on the same rosters."""
    from modules.data_loader import load_all_data
    from modules.rumor_mill_analyzer import compute_position_needs
    from modules.schedule_strength import build_schedule_strength
    data = load_all_data(ROOT)
    week = int(data.current_week)
    st = nf.position_strength({"schedule_strength": build_schedule_strength(data, week)})
    n = 0
    for m, needs in compute_position_needs(data).items():
        for x in needs:
            assert st[m][x.position] == pytest.approx(x.current_strength, abs=0.01), (m, x.position)
            n += 1
    assert n
