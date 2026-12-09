"""PG1: POT's gate harness (scripts/backtest_pot.py; claude/HANDOFF_PG1_POT_GATE_HARNESS_2026-12-09.md).

1. the bar: point estimate >= 0 and the lower end >= the margin, both inclusive
2. the bootstrap: the sum of the per-roster differences, seeded; mismatched rosters raise
3. the metric: each held-out decision is scored with a fit on the others (recomputed here)
4. no leak into a fold: the held-out decision's labels and values never reach its fit or choice
5. a grid tie goes to the later point (4a's published w = 1)
6. point in time: the NBA file, the drafts and both aging curves see nothing after S
7. the league curve's recipe: 20+ games both, weight the smaller count
8. the April mode: a decision without keepers is named, not scored; a season not in the log refuses
9. the output stays under _to_delete; the shipped feature is ratings' own
10. slow: the gate reruns to 4a4's published numbers (needs the local basketball-reference cache)
11. slow: a future season changes no row of a decision (real data)
"""
from __future__ import annotations

import copy
import inspect
import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from scripts import backtest_pot as BP

ROOT = Path(__file__).resolve().parents[1]


# fixtures ------------------------------------------------------------------

def _dec(seed=7, decisions=("2021-22", "2022-23", "2023-24", "2024-25"), managers=("A", "B"), n=8, k=3):
    """A synthetic gate: each manager keeps his k best by a noisy feature."""
    rng = np.random.default_rng(seed)
    out = {}
    for d in decisions:
        cands, vals, keepers = [], [], {}
        for m in managers:
            x = rng.normal(20, 6, n)
            noisy = x + rng.normal(0, 4, n)
            kept = set(np.argsort(-noisy)[:k])
            for i in range(n):
                p = f"{d}-{m}-{i}"
                cands.append(SimpleNamespace(manager=m, player=p, kept_next=i in kept))
                vals.append(float(x[i]))
                if i in kept:
                    keepers.setdefault(m, []).append(p)
        out[d] = {"snap": SimpleNamespace(candidates=cands, keepers=keepers),
                  "values": {"f": vals, "g": [v * 0.5 for v in vals], "h": [v * 0.5 for v in vals]}}
    return out


# 1 -------------------------------------------------------------------------

def test_the_bar():
    assert BP.MARGIN == -7.0
    assert BP.passes((0.0, -7.0, 10.0))                 # both ends inclusive
    assert BP.passes((20.8, 4.5, 37.9))
    assert not BP.passes((-0.01, 5.0, 9.0))             # the point estimate below 0
    assert not BP.passes((3.0, -7.01, 12.0))            # the lower end past the margin
    assert BP.passes((3.0, -6.0, 12.0), margin=-7.0) and not BP.passes((3.0, -6.0, 12.0), margin=-5.0)


# 2 -------------------------------------------------------------------------

def test_the_bootstrap_is_the_sum_and_seeded():
    dec = _dec()
    ds = list(dec)
    a, b = BP.lodo(dec, ds, "f"), BP.lodo(dec, ds, "g")
    d1, d2 = BP.boot_diff(a, b, ds), BP.boot_diff(a, b, ds)
    assert d1 == d2
    assert d1[0] == pytest.approx(sum(sum(a[d]["ll_rosters"]) - sum(b[d]["ll_rosters"]) for d in ds))
    assert d1[1] <= d1[0] <= d1[2]
    bad = copy.deepcopy(b)
    bad[ds[0]]["managers"] = list(reversed(bad[ds[0]]["managers"]))
    with pytest.raises(BP.BacktestError):
        BP.boot_diff(a, bad, ds)


# 3 -------------------------------------------------------------------------

def test_each_held_out_decision_is_scored_with_a_fit_on_the_others():
    from modules import keepability_v3 as M
    dec = _dec()
    ds = list(dec)
    res = BP.lodo(dec, ds, "f")
    for held in ds:
        train = [d for d in ds if d != held]
        assert res[held]["train"] == train
        beta = M.fit(BP.rosters_for(dec, train, "f"))["beta"]
        test = BP.rosters_for(dec, [held], "f")
        assert res[held]["beta"] == pytest.approx(list(beta))
        assert res[held]["ll"] == pytest.approx(float(M.loglik(test, beta).sum()))
        assert len(res[held]["ll_rosters"]) == 2 and res[held]["ll"] < 0
        # hits: the top 6 by score against the keepers (beta > 0 here: the top 6 by the feature)
        assert beta[0] > 0
        snap, v = dec[held]["snap"], dec[held]["values"]["f"]
        hits = 0
        for m in ("A", "B"):
            mine = sorted([(-v[i], c.player) for i, c in enumerate(snap.candidates) if c.manager == m])[:BP.TOP_K]
            hits += len({p for _s, p in mine} & set(snap.keepers[m]))
        assert res[held]["hits"] == hits
    assert BP.total(res) == (pytest.approx(sum(r["ll"] for r in res.values())), sum(r["hits"] for r in res.values()))


def test_a_fold_that_holds_its_own_decision_raises():
    with pytest.raises(BP.BacktestError):
        BP.lodo_one(_dec(), "2021-22", ["2021-22", "2022-23"], "f")


# 4 -------------------------------------------------------------------------

def test_the_held_out_decision_never_reaches_its_fit():
    dec = _dec()
    ds = list(dec)
    before = BP.lodo(dec, ds, "f")
    flipped = copy.deepcopy(dec)
    for c in flipped["2023-24"]["snap"].candidates:          # its labels and values scrambled
        c.kept_next = not c.kept_next if c.manager == "A" else c.kept_next
    flipped["2023-24"]["values"]["f"] = list(reversed(flipped["2023-24"]["values"]["f"]))
    after = BP.lodo(flipped, ds, "f")
    assert after["2023-24"]["beta"] == pytest.approx(before["2023-24"]["beta"])     # its own fit: unchanged
    assert after["2023-24"]["ll"] != pytest.approx(before["2023-24"]["ll"])          # its score: changed
    assert after["2021-22"]["beta"] != pytest.approx(before["2021-22"]["beta"])      # the others' fits see it


def test_a_grid_choice_never_reads_the_held_out_decision():
    dec = _dec()
    ds = list(dec)
    for d in ds:
        dec[d]["values"]["h"] = [x ** 1.5 for x in dec[d]["values"]["f"]]
    before = BP.lodo_choose(dec, ds, ["f", "h"])
    poked = copy.deepcopy(dec)
    poked["2022-23"]["values"]["h"] = [-x for x in poked["2022-23"]["values"]["h"]]
    after = BP.lodo_choose(poked, ds, ["f", "h"])
    assert after["2022-23"]["chosen"] == before["2022-23"]["chosen"]


# 5 -------------------------------------------------------------------------

def test_a_grid_tie_goes_to_the_later_point():
    dec = _dec()
    ds = list(dec)
    res = BP.lodo_choose(dec, ds, ["g", "h"])                 # g and h are the same feature
    assert {r["chosen"] for r in res.values()} == {"h"}


# 6 -------------------------------------------------------------------------

def _blob(seasons=("2016-17", "2017-18", "2018-19", "2019-20", "2020-21"), n=60, seed=3):
    rng = np.random.default_rng(seed)
    players = {}
    for i in range(n):
        f, out = rng.uniform(10, 40), {}
        for s in seasons:
            gp = int(rng.integers(20, 80))
            f *= rng.uniform(0.85, 1.15)
            out[s] = {"gp": gp, "stats": {"PTS": f * gp}}
        players[str(1000 + i)] = {"name": f"P{i}", "seasons": out}
    return {"players": players}, {str(1000 + i): {"2016-17": 20 + i % 15} for i in range(n)}


def test_the_cuts_see_nothing_after_S():
    blob, _ = _blob()
    cut = BP.cut_blob(blob, "2018-19")
    assert {s for e in cut["players"].values() for s in e["seasons"]} == {"2016-17", "2017-18", "2018-19"}
    assert {s for e in blob["players"].values() for s in e["seasons"]} >= {"2019-20", "2020-21"}   # not mutated
    drafts = {"players": {"1": {"year": 2018, "pick": 3}, "2": {"year": 2019, "pick": 1}}}
    assert set(BP.cut_drafts(drafts, "2018-19")["players"]) == {"1"}


def test_the_nba_curve_sees_nothing_after_S():
    blob, ages = _blob()
    age_of = BP.age_from(ages)
    a = BP.nba_curve(BP.cut_blob(blob, "2019-20"), {"PTS": 1.0}, age_of, "2019-20")
    later = copy.deepcopy(blob)
    for e in later["players"].values():
        e["seasons"]["2020-21"]["stats"]["PTS"] *= 3                    # a wild season after S
    b = BP.nba_curve(BP.cut_blob(later, "2019-20"), {"PTS": 1.0}, age_of, "2019-20")
    assert a["coef"] == b["coef"] and a["pairs"] == b["pairs"] == 60 * 3
    c = BP.nba_curve(BP.cut_blob(blob, "2020-21"), {"PTS": 1.0}, age_of, "2020-21")
    assert c["pairs"] == 60 * 4                                         # S's own pairs (t+1 = S) count


def _lines(seasons=("2017-18", "2018-19", "2019-20", "2020-21"), n=50, seed=5):
    rng = np.random.default_rng(seed)
    lines = {s: {} for s in seasons}
    for i in range(n):
        f = rng.uniform(15, 40)
        for s in seasons:
            f *= rng.uniform(0.85, 1.15)
            lines[s][f"P{i}"] = (int(rng.integers(5, 70)), f)
    ages = {s: {f"P{i}": 20 + i % 15 + int(s[:4]) - 2017 for i in range(n)} for s in seasons}
    return lines, ages


def test_the_league_curve_sees_nothing_after_S():
    lines, ages = _lines()
    a = BP.league_curve({s: v for s, v in lines.items() if s <= "2019-20"}, ages, "2019-20")
    b = BP.league_curve(lines, ages, "2019-20")                           # 2020-21 present, ignored
    assert a == b


# 7 -------------------------------------------------------------------------

def test_the_league_curves_recipe():
    lines, ages = _lines()
    S = "2020-21"
    got = BP.league_curve(lines, ages, S)
    rows = []
    for t, t1 in (("2017-18", "2018-19"), ("2018-19", "2019-20"), ("2019-20", "2020-21")):
        for n, (g0, f0) in lines[t].items():
            g1, f1 = lines[t1][n]
            if g0 >= 20 and g1 >= 20:
                rows.append((ages[t][n] - 27.0, math.log(f1 / f0), min(g0, g1)))
    a, y, w = (np.array(c, float) for c in zip(*rows))
    X = np.column_stack([np.ones_like(a), a, a * a]) * np.sqrt(w)[:, None]
    beta = np.linalg.lstsq(X, y * np.sqrt(w), rcond=None)[0]
    assert got["pairs"] == len(rows) and got["coef"] == [round(float(x), 6) for x in beta]


# 8 -------------------------------------------------------------------------

def _inputs(seasons, keepers_for):
    from modules import keeper_history as kh
    log = {s: [{"player_name": "X", "player_id": 1}] for s in seasons}
    picks = {d: [{"manager": "A", "player_name": "X", "is_keeper": True}] for d in keepers_for}
    return kh.Inputs(log=log, picks=picks, trades=[])


def test_the_april_mode_names_a_decision_without_keepers():
    inp = _inputs(["2020-21", "2021-22", "2022-23", "2023-24"], ["2021-22", "2022-23", "2023-24"])
    got, skipped = BP.decisions_through(inp, "2023-24")
    assert got == ["2021-22", "2022-23", "2023-24"]
    assert [d for d, _ in skipped] == ["2024-25"] and "draft" in skipped[0][1]
    assert BP.decisions_through(inp, "2021-22")[0] == ["2021-22", "2022-23"]
    assert BP.default_through(inp) == "2022-23"
    with pytest.raises(BP.BacktestError):
        BP.decisions_through(inp, "2024-25")                         # not in the log yet: refuses


# 9 -------------------------------------------------------------------------

def test_the_output_stays_under_to_delete():
    with pytest.raises(BP.BacktestError):
        BP.main(["--out", "gate.json"])


def test_the_shipped_feature_is_ratings_own():
    src = inspect.getsource(BP.decision_rows)
    assert "ratings._skill_of(" in src and "ratings.pot_value(" in src
    assert "next_year_weight" in src                                  # the nesting check reads the config


# 10 ------------------------------------------------------------------------

CACHE = [ROOT / "data" / ".cache" / f"bbref_totals_{s}.html" for s in ("2014-15", "2022-23")] + \
        [ROOT / "data" / ".cache" / f"bbref_per_game_{s}.html" for s in ("2023-24", "2024-25")]
DATA = [ROOT / "data" / "historical" / f for f in ("HISTORICAL_PLAYERLOG.json", "NBA_SEASONS.json",
                                                   "NBA_DRAFTS.json", "BBREF_AGES.json")]


@pytest.fixture(scope="module")
def gate():
    ctx = BP.load(ROOT)
    return ctx, BP.run(ROOT, "2025-26", ctx=ctx)


@pytest.mark.slow
@pytest.mark.skipif(not all(p.is_file() for p in CACHE + DATA), reason="needs basketball-reference's local cache")
def test_the_gate_reruns_to_the_published_numbers(gate):
    _ctx, res = gate
    assert res["decisions"] == ["2021-22", "2022-23", "2023-24", "2024-25", "2025-26", "2026-27"]
    assert (res["rosters"], res["keepers"]) == (24, 144)
    t = {k: (round(v[0], 1), v[1]) for k, v in res["totals"].items()}
    assert t["shipped"] == (-92.8, 116)                           # 4a4: -92.8, 116
    assert t["4a"] == (-113.5, 110)                               # 4a / 4a4: -113.5, 110
    assert t["fppg"] == (-148.4, 103)                             # 4a: -148.4, 103
    assert t["estimate x league curve"][0] == -98.4               # 4a4: -98.4
    assert t["shipped, w re-chosen"] == t["shipped"]              # w 0 in every fold, as 4a4
    pub = BP.PUBLISHED["4a"]["by_decision"]
    assert all(abs(res["features"]["4a"][d]["ll"] - pub[d]) < 0.015 for d in pub)
    assert {r["chosen"] for r in res["features"]["4a"].values()} == {"4a w=1"}
    d = res["diff_vs_4a"]
    assert round(d[0], 1) == 20.8 and [round(d[1], 1), round(d[2], 1)] == [4.9, 37.2]   # 4a4: [+4.5, +37.9]
    assert res["PASS"] is True
    assert not any(res["unplaced"].values())
    cfg = json.loads((ROOT / "config" / "league_config.json").read_text(encoding="utf-8"))["ratings"]
    assert res["curves"]["2026-27"]["league"]["coef"] == cfg["pot"]["age_curve"]["coef"]
    assert res["curves"]["2026-27"]["league"]["pairs"] == 359
    assert res["curves"]["2026-27"]["nba"]["coef"] == cfg["skill"]["age_curve"]["coef"]


# 11 ------------------------------------------------------------------------

@pytest.mark.slow
@pytest.mark.skipif(not all(p.is_file() for p in CACHE + DATA), reason="needs basketball-reference's local cache")
def test_a_future_season_changes_no_row(gate):
    ctx, _res = gate
    d, S = "2023-24", "2022-23"
    before = BP.decision_rows(ctx, d)
    fut = copy.copy(ctx)
    fut.blob = copy.deepcopy(ctx.blob)
    for e in fut.blob["players"].values():
        for s, x in e["seasons"].items():
            if s > S:
                x["gp"] = int(x["gp"]) + 7
                x["stats"] = {k: float(v) * 2 for k, v in x["stats"].items()}
    fut.drafts = copy.deepcopy(ctx.drafts)
    for p in fut.drafts["players"].values():
        if int(p["year"]) > int(S[:4]):
            p["pick"] = 1
    fut.lines = {s: ({n: (g + 5, f * 2) for n, (g, f) in v.items()} if s > S else v) for s, v in ctx.lines.items()}
    after = BP.decision_rows(fut, d)
    assert after["values"] == before["values"]
    assert after["curves"] == before["curves"]
