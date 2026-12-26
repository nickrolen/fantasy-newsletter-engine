"""VTY2, NB1 (claude/HANDOFF_NB_NIGHT_BUILD_2026-12-25.md; Nick 12-25: "I'd love to get all 3 of these tables to
agree with each other in some way"): Value to you for every player, one range, three tables (hub_v2/worth.py on
hub_v2/team_value.span_price). Made-up players and teams only; no league data."""
import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import test_vty1_value_by_range as V                                         # noqa: E402  (its made-up world)
from modules import marginal_value as mv                                     # noqa: E402
from modules.hub_v2 import data as D, team_value as TVM, worth as W          # noqa: E402

MGRS = V.MGRS
STAGES = {"regular_season": (2, 5), "playoffs": (6, 6), "cup": (7, 7)}
KEYS = ("next", "next2", "next3", "ros", "semis", "cup")
BACK = V.FIRST + timedelta(days=9)                     # week 3's Wednesday


@pytest.fixture(autouse=True)
def _stages(monkeypatch):
    monkeypatch.setattr(mv, "stage_weeks", lambda season, stage: STAGES.get(stage))


def _world():
    """V's league with IL slots: Tyler's P60 is hurt until week 3's Wednesday, Dana's P61 for the season, and
    Marcus's own P0 (on his active roster) is out until the same Wednesday. Free agents: P62-P69."""
    projs, rosters, nba, weeks, _fas = V._world(3)
    projs = dict(projs)
    hurt = dict(out_weeks=[2], return_week=3, return_date=BACK.isoformat())
    # every one of them can start: their numbers aren't zero
    projs["P60"] = V._proj("P60", projs["P60"].nba_team, "PG,SG,SF,PF,C", 48.0, **hurt)
    projs["P61"] = V._proj("P61", projs["P61"].nba_team, "SF,PF", 41.0, out_weeks=[2, 3, 4, 5, 6, 7])
    projs["P0"] = V._proj("P0", projs["P0"].nba_team, "PG,SG,SF,PF,C", 44.0, **hurt)
    return projs, rosters, nba, weeks, [f"P{i}" for i in range(62, 70)]


def _owner(rosters):
    return dict({n: m for m, R in rosters.items() for n in R}, P60="Tyler", P61="Dana")


def _ctx(w):
    projs, rosters, nba, weeks, fas = w
    ctx, bw, teams = V._ctx((projs, rosters, nba, weeks, fas + ["P60", "P61"]))
    return ctx, bw, teams


def _price(w, owner=True, after=(), rosters=None):
    ctx, bw, teams = _ctx(w)
    R = rosters or w[1]
    kw = {"owner": _owner(R) if owner is True else owner, "after": after} if owner else {}
    return TVM.span_price(ctx, R, w[4], V._ranges(bw), [2, 3], bw, teams, **kw), ctx, bw, teams


@pytest.fixture(scope="module")
def night():
    import shared_build
    mp = pytest.MonkeyPatch()
    mp.setattr(mv, "stage_weeks", lambda season, stage: STAGES.get(stage))
    with shared_build.timed():
        w = _world()
        _c, bw, _t = _ctx(w)
        after = [r for r in V._ranges({k: v for k, v in bw.items()}) if r.key in ("semis", "cup")] + [
            _rng("next2", (3, 4), bw), _rng("next", (3,), bw)]
        res, *_ = _price(w, after=after)
        plain, *_ = _price(w, owner=None)
    mp.undo()
    rec = TVM.record(res, now=V.NOW, kind="monday", horizon=[2, 3], active=w[1], sims=48, seed=11, ranges=V._ranges(bw))
    return w, res, plain, json.loads(json.dumps(rec)), bw


def _rng(key, weeks, bw):
    from modules.hub_v2.ranges import Range
    return Range(key, key, key, tuple(weeks), tuple(d for x in weeks for d in bw[x]), False)


def _view(rec, rosters, bw, owner=None, managers=None, ranges=None):
    return TVM._worth_view(rec, list(managers or rosters), owner or _owner(rosters), ranges or V._ranges(bw))


# =============================================================================
# the numbers
# =============================================================================

def test_the_free_agents_are_the_same_to_the_bit(night):
    _w, res, plain, _rec, _bw = night
    assert "worth" not in plain
    for k in ("horizon", "ranges", "by_week", "days", "span"):
        assert res[k] == plain[k], k


def test_an_independent_recount_of_own_other_and_il_players_in_every_range(night):
    """From marginal_value.roster_totals alone, on a fresh context whose window is exactly the days counted."""
    w, _res, _plain, rec, bw = night
    projs, rosters, _nba, _weeks, fas = w
    view = _view(rec, rosters, bw)
    m, R, seen = "Marcus", rosters["Marcus"], set()
    for r in V._ranges(bw):
        for x in (R[0], R[1], R[2], rosters["Dana"][3], rosters["Jordan"][0], "P60", "P61"):
            c = view["ranges"][r.key][m].get(x)
            hurt = x in ("P0", "P60")
            days = [d for d in r.days if not hurt or d >= BACK]
            team = projs[x].nba_team
            ctx, _b, teams = _ctx(w)
            if x == "P61" or not any(team in teams.get(d, ()) for d in days):
                assert c is None, (r.key, x)                           # he can't play in it: no number
                continue
            ctx.days = [(d, wk, frozenset(teams.get(d, ()))) for wk in r.weeks for d in bw[wk] if d in days]
            ctx.weeks = sorted({wk for _d, wk, _t in ctx.days})
            tot = lambda ros: float(mv.roster_totals(ctx, ros)[0].mean())
            if x in R:
                want = tot(R) - max(tot([n for n in R if n != x] + [f]) for f in fas)
            else:
                with_x = {p: tot([n for n in R if n != p] + [x]) for p in R}
                p = max(sorted(with_x), key=lambda q: round(with_x[q], 6))
                want = with_x[p] - max(tot([n for n in R if n != p] + [f]) for f in fas)
            assert c["pts"] == pytest.approx(want, abs=0.011), (r.key, x)
            assert c["kind"] == ("own" if x in R else "roster")
            assert (c["from"] == BACK.isoformat()) == (hurt and r.days[0] < BACK <= r.days[-1]), (r.key, x)
            assert sum(c["wk"].values()) == pytest.approx(c["pts"], abs=0.11 * len(r.weeks))
            seen.add((r.key, c["kind"], c["from"] is not None))
    assert {k for k, _a, _b in seen} == set(KEYS)
    assert {(a, b) for _k, a, b in seen} == {("own", True), ("own", False), ("roster", True), ("roster", False)}


def test_a_free_agent_is_measured_against_the_player_he_would_miss_least(night):
    w, res, _plain, rec, bw = night
    view = _view(rec, w[1], bw)
    for k in KEYS:
        for m in MGRS:
            for f in w[4]:
                c, x = view["ranges"][k][m][f], res["ranges"][k][m][f]
                assert c["pts"] == pytest.approx(x["pts"], abs=0.0051) and c["vs"] == x["drop"] and c["kind"] == "fa"


def test_the_noise_is_what_a_second_pricing_moves(night):
    """Priced again on another seed: 95% of the numbers moved by about what the first night said (within a
    factor of two either way: one more seed is one more draw)."""
    import numpy as np
    w, _res, _plain, rec, bw = night
    a = _view(rec, w[1], bw)
    ctx, bw, teams = V._ctx((w[0], w[1], w[2], w[3], w[4] + ["P60", "P61"]), seed=77)
    res = TVM.span_price(ctx, w[1], w[4], V._ranges(bw), [2, 3], bw, teams, owner=_owner(w[1]))
    b = _view(json.loads(json.dumps(TVM.record(res, now=V.NOW, kind="chat", horizon=[2, 3], active=w[1], sims=48,
                                               seed=77, ranges=V._ranges(bw)))), w[1], bw)
    for k in KEYS:
        moved = [abs(x["pts"] - b["ranges"][k][m][n]["pts"]) for m in MGRS for n, x in a["ranges"][k][m].items()
                 if x["kind"] != "fa" and x["from"] is None]
        n = a["noise"][k]
        assert 0 < n["edge"] and 0.5 * n["value"] < np.quantile(moved, 0.95) < 2.0 * n["value"], (k, n)


# =============================================================================
# the record: a claim, a trade, the close, an old file
# =============================================================================

def test_a_claim_needs_no_new_pricing_for_the_others(night):
    """Tyler claims the free agent the others are measured against: their numbers move to the next best one, and
    the claimed player is now one of Tyler's, on the rostered scale."""
    w, _res, _plain, rec, bw = night
    before = _view(rec, w[1], bw)
    star = before["ranges"]["ros"]["Marcus"][w[1]["Marcus"][1]]["vs"]
    owner = dict(_owner(w[1]), **{star: "Tyler"})
    after = _view(rec, w[1], bw, owner=owner, managers=["Marcus", "Dana", "Jordan"])["ranges"]["ros"]["Marcus"]
    ctx, _b, teams = _ctx(w)
    alone = TVM.span_price(ctx, w[1], [f for f in w[4] if f != star], V._ranges(bw), [2, 3], bw, teams, owner=owner)    # a whole new pricing
    want = _view(json.loads(json.dumps(TVM.record(alone, now=V.NOW, kind="chat", horizon=[2, 3], active=w[1], sims=48,
                                                  seed=11, ranges=V._ranges(bw)))), w[1], bw, owner=owner)["ranges"]["ros"]["Marcus"]
    assert set(after) == set(want) and after[star]["kind"] == "roster"
    for n, x in want.items():
        assert after[n]["pts"] == pytest.approx(x["pts"], abs=0.011) and after[n]["vs"] == x["vs"] != star, n


def test_a_trade_changes_two_rosters_and_whose_he_is(night):
    w, _res, _plain, rec, bw = night
    a, b = w[1]["Marcus"][2], w[1]["Tyler"][2]
    now = {m: list(v) for m, v in w[1].items()}
    now["Marcus"][2], now["Tyler"][2] = b, a
    use = dict(now=V.NOW, horizon=[2, 3], fa=w[4], ranges=V._ranges(bw), wk_dates=bw)
    got = TVM.reuse(rec, None, active=now, **use)
    assert set(got["stale"]["managers"]) == {"Marcus", "Tyler"}
    ctx, _bw, teams = _ctx(w)
    again = TVM.reprice_changed(ctx, rec, {m: now[m] for m in ("Marcus", "Tyler")}, w[4], V._ranges(bw), [2, 3], bw, teams,
                                now=V.NOW, kind="monday", sims=48, seed=11, owner=_owner(now))
    again = json.loads(json.dumps(again))
    assert TVM.reuse(again, None, active=now, **use)["stale"]["managers"] == {}
    view = _view(again, now, bw)
    whole = _view(json.loads(json.dumps(TVM.record(_price(w, rosters=now)[0], now=V.NOW, kind="chat", horizon=[2, 3],
                                                   active=now, sims=48, seed=11, ranges=V._ranges(bw)))), now, bw)
    assert view["ranges"] == whole["ranges"]                    # every manager, the two and the two it didn't touch
    assert view["owner"][a] == "Tyler" and view["ranges"]["ros"]["Tyler"][a]["kind"] == "own"
    assert view["ranges"]["ros"]["Marcus"][a]["kind"] == "roster"


def test_after_mondays_close_every_rostered_player_still_has_a_number(night):
    """The join week moves on: the night priced those weeks too ("<range>+"), so the evening's build has them."""
    w, _res, _plain, rec, bw = night
    moved = [_rng("next", (3,), bw), _rng("next2", (3, 4), bw), _rng("cup", (7,), bw)]
    view = _view(rec, w[1], bw, ranges=moved)
    assert view["stale"] == {} and set(view["noise"]) == {"next", "next2", "cup"}
    ctx, _b, teams = V._ctx((w[0], w[1], w[2], w[3], w[4] + ["P60", "P61"]), horizon=(2, 3))
    fresh = TVM.span_price(ctx, w[1], w[4], moved, [2, 3], bw, teams, owner=_owner(w[1]))
    want = _view(json.loads(json.dumps(TVM.record(fresh, now=V.NOW, kind="chat", horizon=[2, 3], active=w[1], sims=48,
                                                  seed=11, ranges=moved))), w[1], bw, ranges=moved)
    assert view["ranges"] == want["ranges"]
    unknown = _view(rec, w[1], bw, ranges=[_rng("next", (4,), bw)])
    assert unknown["ranges"]["next"] == {} and "moved" in unknown["stale"]["next"]


def test_the_ranges_after_the_close_are_markets_own(night):
    from modules.hub_v2 import ranges as rg
    wk = {w_: [date(2026, 12, 28) + timedelta(days=7 * (w_ - 10) + d) for d in range(7)] for w_ in range(10, 24)}
    now = rg.ranges(wk[10][0], 10, wk)
    got = TVM.after_close(now, [10, 11], wk)
    assert [r.key for r in got] == [r.key for r in now] and got[0].weeks == (11,) and got[3].weeks == (11, 12, 13, 14, 15)
    assert TVM.after_close(now, [23], wk) == []
    assert TVM._worth_kw({"a": "M"}, "chat", now, [10, 11], wk)["after"] == ()                 # Mondays only
    assert TVM._worth_kw({"a": "M"}, "monday", now, [10, 11], wk)["after"] and TVM._worth_kw({}, "monday", now, [10], wk) == {}


def test_the_file_from_before_tonight_is_stale_and_named_never_a_crash(tmp_path, night):
    """The first run after the deploy reads the OLD file (schema 1, free agents only)."""
    w, _res, _plain, rec, bw = night
    old = {k: v for k, v in dict(rec, schema=1).items() if k != "worth"}
    TVM.write_ranges(tmp_path, old)
    got, why = TVM.read_ranges(tmp_path)
    assert got is None and "schema 1, not 2" in why
    out = TVM.reuse(got, why, now=V.NOW, horizon=[2, 3], active=w[1], fa=w[4], ranges=V._ranges(bw), wk_dates=bw)
    assert "schema 1" in out["stale"]["all"]
    view = TVM._worth_view(None, MGRS, _owner(w[1]), V._ranges(bw), out["stale"]["all"])
    block = W.block({"worth": view, "fa_error": None}, ({}, None), V._ranges(bw), MGRS)
    assert "schema 1" in block["error"] and block["values"] == {}
    notes = D.soft_notes({"v2": {"fa_value": {"error": None, "stale": out["stale"]}, "worth": block}})
    assert len(notes) == 1 and "schema 1" in notes[0]                       # said once
    assert "no value for rostered players" in W.block({"fa_error": None}, None, V._ranges(bw), MGRS)["error"]
    assert W.block({"fa_error": "boom"}, None, V._ranges(bw), MGRS)["error"] == "boom"


def test_compute_prices_and_reuses_every_rostered_player(night, monkeypatch):
    """compute() end to end: the night prices, the next run reads the same numbers off the record's file form, and
    a player whose projection is gone is a dash, not a failure."""
    import test_fx4_value_and_prices as FX
    w = _world()
    bw = mv._week_dates(w[3])
    il = [{"Marcus": [], "Tyler": ["P60"], "Dana": ["P61", "Nobody Projected"], "Jordan": []}] * 2
    kw = dict(fa=w[4][:4], ranges=V._ranges(bw, ("next", "ros")), coming=[w[1], w[1]], il=il)
    monkeypatch.setattr(TVM, "after_close", lambda *a: ())
    real = TVM.compute
    monkeypatch.setattr(TVM, "compute", lambda **k: real(**dict(k, wk_dates=bw)))
    a = FX._compute(w, monkeypatch, w[1], w[4], mode="price", **kw)
    assert a["fa_error"] is None and a["worth"]["error"] is None
    assert a["worth"]["owner"]["P60"] == "Tyler" and "Nobody Projected" not in a["worth"]["owner"]
    assert set(a["worth"]["ranges"]["ros"]["Marcus"]) == {n for R in w[1].values() for n in R} | set(w[4][:4]) | {"P60"}
    rec = json.loads(json.dumps(a["fa_record"]))
    b = FX._compute(w, monkeypatch, w[1], w[4], mode="reuse", prior=rec, **dict(kw, ranges=V._ranges(bw, ("next", "ros"))))
    assert rec["league_day"] == V.NOW.date().isoformat() and b["worth"] == a["worth"]
    none = FX._compute(w, monkeypatch, w[1], w[4], mode="reuse", prior=None, prior_note="gone", **kw)
    assert none["worth"]["error"] == "gone" and none["worth"]["ranges"] == {"next": {}, "ros": {}}


# =============================================================================
# the strings
# =============================================================================

def _two(vals, noise=(10.0, 4.0), owner=None, weeks=(5, 6)):
    """W.block for one range, "ros": vals {manager: {player: points}}."""
    from modules.hub_v2.ranges import Range
    owner = owner or {}
    num = lambda n, v, m: {"pts": v, "wk": {w: v / len(weeks) for w in weeks}, "gross": 100.0 + v, "vs": "F", "from": None,
                           "kind": "fa" if n not in owner else "own" if owner[n] == m else "roster"}
    tv = {"fa_error": None, "worth": {"ranges": {"ros": {m: {n: num(n, v, m) for n, v in d.items()} for m, d in vals.items()}},
                                      "noise": {"ros": {"value": noise[0], "edge": noise[1]}}, "stale": {}, "owner": owner,
                                      "error": None}}
    rl = [Range("ros", "Rest of season", "Weeks 5-6", tuple(weeks), (), False)]
    pr = {m: {w: (("title", 0.01) if w <= 15 else ("champion", 0.03)) for w in range(1, 22)} for m in vals}
    return W.block(tv, (pr, None), rl, list(vals))


def test_the_contract_the_player_card_reads():
    """HANDOFF_NB_NIGHT_BUILD s.3."""
    b = _two({"A": {"X": 178.2, "Y": -12.4, "F1": 0.3}, "B": {"X": 1033.0}}, owner={"X": "A", "Y": "B"})
    assert set(b) >= {"error", "ranges", "default", "values", "owner", "noise"} and b["error"] is None
    assert b["ranges"] == [{"key": "ros", "label": "Rest of season", "sub": "Weeks 5-6"}] and b["default"] == "ros"
    x = b["values"]["X"]["ros"]
    assert (x["A"]["v"], x["A"]["k"], x["B"]["v"]) == ("+178", 178.2, "+1,033")
    assert b["values"]["Y"]["ros"]["A"]["v"] == "\u221212" and "B" not in b["values"]["Y"]["ros"]        # no number: no entry
    assert b["values"]["F1"]["ros"]["A"]["v"] == "0"
    assert b["owner"] == {"X": "A", "Y": "B"} and b["noise"] == {"ros": {"value": 10.0, "edge": 4.0}}
    assert ("worth", "values") in D.SIDE_KEYS and ("worth", "owner") in D.SIDE_KEYS                      # the side file


def test_the_math_behind_a_tap_adds_up_as_printed():
    for v in (178.2, -12.4, 0.49, 0.5, -0.5, 33.3):
        c = _two({"A": {"X": v}}, owner={"X": "A"})["values"]["X"]["ros"]["A"]
        assert W.printed(c["a"]) - W.printed(c["b"]) == W.printed(c["v"]) and c["vs"] == "F"


def test_edge_is_the_difference_of_the_printed_numbers_and_only_for_a_player_who_helps():
    b = _two({"A": {"X": 40.4, "Y": 9.0, "Z": 30.0, "F1": 50.0}, "B": {"X": 27.6, "Y": -50.0, "Z": 27.0},
              "C": {"X": 60.0, "Y": 8.0, "Z": 12.0}}, owner={"X": "B", "Y": "B", "Z": "B"})
    e = W.edges(b, "X", "ros")
    assert e["edge"] == {"A": (40 - 28, False), "C": (60 - 28, False)} and e["more"] == ("C", 32)
    assert W.edges(b, "Y", "ros") == {"edge": {}, "more": None}              # +9 is inside a value's noise: no edge
    assert W.edges(b, "Z", "ros") == {"edge": {"A": (3, True), "C": (-15, False)}, "more": None}         # 3: too close
    assert W.edges(b, "F1", "ros") == {"edge": {}, "more": None}             # a free agent is nobody's


def test_title_delta_is_each_weeks_points_at_its_own_races_price():
    pr = {5: ("title", 0.02), 6: ("title", 0.05), 15: ("title", 0.1), 16: ("champion", 0.03)}
    assert W.title_of({5: 100.0, 6: -20.0}, pr) == pytest.approx(1.0)
    assert W.title_of({16: 100.0}, pr) == pytest.approx(3.0)
    assert W.title_of({15: 1.0, 16: 1.0}, pr) is None                        # over both races: a dash
    assert W.title_of({22: 5.0}, pr) is None and W.title_of({5: 1.0}, None) is None      # the Cup; no prices
    assert _two({"A": {"X": 50.0}}, weeks=(5, 6))["values"]["X"]["ros"]["A"]["t"] == "+0.5"
    assert _two({"A": {"X": 50.0}}, weeks=(15, 16))["values"]["X"]["ros"]["A"]["t"] == "\u2014"
    assert _two({"A": {"X": 50.0}}, weeks=(22,))["values"]["X"]["ros"]["A"]["t"] == "\u2014"


def test_the_weeks_prices_come_from_each_weeks_own_race(tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    from modules import drop_inputs as di, injured_drop as idr
    cfg = idr.from_rules()
    reg, po = idr.WeekStake(15, 0.2, None, 0.0, 100.0), idr.WeekStake(16, None, 0.3, 0.0, 100.0)
    monkeypatch.setattr(di, "read_stakes", lambda base: ({"schema": 3, "week": 15}, None))
    monkeypatch.setattr(di, "team_stakes", lambda *a, **k: NS(weeks={15: reg, 16: po}))
    got, note = TVM.week_prices(tmp_path, ["M"])
    assert note is None and got["M"][15][0] == "title" and got["M"][16][0] == "champion"
    assert got["M"][15][1] == pytest.approx(100 * idr.point_value_parts(reg, cfg)[0] / cfg.rs_weight)
    assert got["M"][16][1] == pytest.approx(100 * idr.point_value_parts(po, cfg)[1] / cfg.playoff_weight)
    monkeypatch.setattr(di, "read_stakes", lambda base: (None, "no stakes yet"))
    assert TVM.week_prices(tmp_path, ["M"]) == ({}, "no stakes yet")


# =============================================================================
# the pages
# =============================================================================

@pytest.fixture(scope="module")
def syn():
    import test_hub_v2 as TH
    p = TH.synth_payload()
    return p, TH.render(p)


def test_one_viewer_player_and_range_is_one_string_on_all_three_tables(syn):
    """Every table's cells are empty until the page writes them, and all three are written from the range's ONE
    block: a row names its player by his v2.players row, the same number on every page."""
    import re
    p, h = syn
    rows, vals = p["v2"]["players"]["rows"], p["v2"]["worth"]["values"]
    blocks = {k: json.loads(b) for k, b in re.findall(r'<script type="application/json" data-worth="(\w+)">(.*?)</script>', h, re.S)}
    assert list(blocks) == [r["key"] for r in p["v2"]["worth"]["ranges"]]
    for k, b in blocks.items():
        for i, r in b["r"].items():
            assert r["n"] == rows[int(i)]["name"]
            for j, m in enumerate(b["m"]):
                want = (vals.get(r["n"]) or {}).get(k, {}).get(m)
                assert (r["c"].get(str(j)) or [None])[0] == (want and want["v"])
    team = h[h.index('data-route="teams/Marcus"'):]
    seen = 0
    for i, name in re.findall(r'<tr data-i="\d+" data-w="(\d+)"[^>]*>.*?class="lh-name[^>]*>([^<]+)<', team[:team.index("</table>")], re.S):
        assert rows[int(i)]["name"] == name
        seen += 1
    assert seen == len(p["rosters"]["Marcus"]["players"])
    mk = re.search(r'<tr data-i="0" data-w="(\d+)"', h[h.index('id="mk-fa"'):]).group(1)
    assert rows[int(mk)]["name"] == "Free Guy"


def test_the_block_holds_what_the_words_say(syn):
    p, _h = syn
    w = p["v2"]["worth"]
    b = next(x for x in p["v2"]["market"]["ranges"]["list"] if x["key"] == "ros")["worth"]
    rows = p["v2"]["players"]["rows"]
    for i, r in b["r"].items():
        n, o = rows[int(i)]["name"], w["owner"].get(rows[int(i)]["name"])
        assert r["o"] == (o or "") and r["h"] == (w["values"][n]["ros"][o]["v"] if o else "\u2014")
        for j, m in enumerate(b["m"]):
            c = r["c"][str(j)]
            if c[2]:                                                         # Edge = the two printed numbers' difference
                assert W.printed(c[2]) == W.printed(c[0]) - W.printed(r["h"]) and m != o
            else:
                assert m == o or not o or w["values"][n]["ros"][m]["k"] <= w["noise"]["ros"]["value"]
    assert all(len(set(o)) == len(o) for o in b["o"].values())
    assert b["r"][next(i for i in b["r"] if rows[int(i)]["name"] == "Marcus Hurt")]["f"] == "Dec 4"


def test_a_table_opened_or_filtered_gets_its_numbers():
    """The page's script fills the cells of what is on screen: after a part opens or a filter (plFilter), a tab, a
    route, a chip, Simple/Detailed, a new range and a new viewer."""
    import re
    from modules.hub_v2 import page
    js = page.script()
    for fn in ("plFilter", "pick", "dgroup", "mkRange"):
        body = js[js.index(f"function {fn}("):]
        assert "wFill();" in body[:re.search(r"\n\}", body).start()], fn
    assert "nameFit(target);wFill();" in js and "mkFilter();wFill();});" in js


def test_no_red_on_your_own_players_and_the_range_is_one_and_remembered():
    from modules.hub_v2 import page, market
    js = page.script()
    assert "v.charAt(0)===MN&&(c==='e'||c==='v'&&r.o!==m)?' v2-wneg'" in js              # Nick, 12-25, 8:07 PM
    assert "localStorage.setItem('hub.range',key)" in js and "localStorage.getItem('hub.range')" in js
    assert market.DEFAULT_RANGE == W.DEFAULT == "ros"
    assert "window.HUBRANGE={get:" in js and "new CustomEvent('hub:range'" in js          # the player card follows it
    assert "You can only add him once." in W.WORDS["players"]["vtv"][1]
    assert W.WORDS["players"]["vtv"] == W.WORDS["roster"]["tv"] == W.WORDS["market"]["vtv"]


def test_a_page_built_from_a_stored_payload_has_every_definition():
    """Found on the real hub, 12-25: the page is built in a process that never priced anything, and the columns'
    words are put in infotips by hub_v2/worth's import."""
    code = ("from modules.hub_v2 import page_market, page; from modules.hub_v2.text import colh; "
            "colh('market', 'vtd'); colh('players', 'edge'); colh('roster', 'wmore'); print('ok')")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert r.stdout.strip() == "ok", r.stderr[-800:]
