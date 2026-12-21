"""VTY1 (claude/HANDOFF_VTY1_VALUE_TO_YOU_BY_RANGE_2026-12-09.md; Nick 12-09:
"value to you should follow the range"): Value to you priced once a night
over every Market range from one span, each range its own sum and its own
best drop; Advice's two weeks today's number to the bit; every other build
reuses the nightly's record and never shows a stale number silently.
Synthetic only (made-up players and teams); no league data."""
import json
import random
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from modules import marginal_value as mv                                   # noqa: E402
from modules.projections import PlayerProjection                            # noqa: E402
from modules.hub_v2 import data as D, market, page_market as PM, pcols, team_value as TVM   # noqa: E402
from modules.hub_v2.ranges import Range                                     # noqa: E402

MGRS = ["Marcus", "Tyler", "Dana", "Jordan"]
TEAMS = [f"T{i:02d}" for i in range(20)]
POS = ["PG", "SG", "SF", "PF", "C", "PG,SG", "SF,PF", "PF,C", "SG,SF"]
FIRST = date(2026, 11, 2)                       # week 2's Monday (the synthetic season: weeks 2-7)
WEEKS = list(range(2, 8))
NOW = datetime(2026, 11, 1, 22, 0, tzinfo=timezone(timedelta(hours=-8)))   # the night before week 2


def _proj(name, team, pos, fppg, gp=78.0, **kw):
    return PlayerProjection(player_name=name, nba_team=team, positions=pos.split(","),
                            projected_fppg=fppg, projected_gp=gp, **kw)


def _sched(seed, teams=TEAMS, per_day=(3, 7)):
    rng = random.Random(seed)
    weeks, games = [], []
    for i, w in enumerate(WEEKS):
        d0 = FIRST + timedelta(days=7 * i)
        weeks.append({"week": w, "start_date": d0.isoformat(), "end_date": (d0 + timedelta(days=6)).isoformat()})
        for k in range(7):
            playing = rng.sample(teams, 2 * rng.randint(*per_day))
            games += [{"date": (d0 + timedelta(days=k)).isoformat() + "T00:00:00Z",
                       "home": playing[j], "away": playing[j + 1]} for j in range(0, len(playing), 2)]
    return weeks, {"games": games}


def _world(seed=0):
    rng = random.Random(seed)
    projs = {f"P{i}": _proj(f"P{i}", rng.choice(TEAMS), rng.choice(POS), round(rng.uniform(8, 55), 1),
                            gp=rng.uniform(50, 80)) for i in range(70)}
    names = list(projs)
    rosters = {m: names[i * 15:(i + 1) * 15] for i, m in enumerate(MGRS)}
    rosters["Jordan"] = rosters["Jordan"][:13]                  # two open spots: no drop
    weeks, nba = _sched(seed)
    return projs, rosters, nba, weeks, names[60:]


@pytest.fixture(autouse=True)
def _stages(monkeypatch):
    spans = {"regular_season": (2, 5), "playoffs": (6, 6), "cup": (7, 7)}
    monkeypatch.setattr(mv, "stage_weeks", lambda season, stage: spans.get(stage))


def _ctx(world, horizon=(2, 3), sims=48, seed=11):
    """Team value's own context (compute's): built, then its window set to the horizon."""
    projs, rosters, nba, weeks, fas = world
    ctx = mv.build_context(projs, rosters, nba, weeks, "this_week", current_week=1, extra_players=fas,
                           sims=sims, seed=seed, tag_anchor=FIRST)
    bw = mv._week_dates(weeks)
    teams = mv._teams_by_date(nba)
    ctx.weeks = list(horizon)
    ctx.days = [(d, w, frozenset(teams.get(d, ()))) for w in horizon for d in bw[w]]
    return ctx, bw, teams


def _ranges(bw, keys=None):
    spans = {"next": (2, 2), "next2": (2, 3), "next3": (2, 4), "ros": (2, 5), "semis": (6, 6), "cup": (7, 7)}
    out = []
    for k, (a, b) in spans.items():
        if keys and k not in keys:
            continue
        ws = tuple(range(a, b + 1))
        out.append(Range(k, k, k, ws, tuple(d for w in ws for d in bw[w]), False))
    return out


def _tot(ctx):
    def tot(roster):
        pts, _s, bwk = mv.roster_totals(ctx, list(roster))
        return float(pts.mean()), {w: float(bwk[w].mean()) for w in ctx.weeks}
    return tot


def _today_and_span(world, fa=None):
    """(today's _fa_values over the horizon, span_price's result) on one context, as compute runs them."""
    ctx, bw, teams = _ctx(world)
    _projs, rosters, _nba, _w, fas = world
    fa = fa or fas
    tot = _tot(ctx)
    bases = {m: tot(R) for m, R in rosters.items()}
    today = TVM._fa_values(ctx, tot, rosters, bases, fa, [2, 3])
    mv.release_caches(ctx)
    res = TVM.span_price(ctx, rosters, fa, _ranges(bw), [2, 3], bw, teams)
    return today, res, ctx, bw


@pytest.fixture(scope="module")
def priced():
    import pytest as _p
    mp = _p.MonkeyPatch()
    mp.setattr(mv, "stage_weeks", lambda season, stage: {"regular_season": (2, 5), "playoffs": (6, 6),
                                                         "cup": (7, 7)}.get(stage))
    import shared_build                 # S3: a build many tests share is not the first test's cost
    with shared_build.timed():
        w = _world(3)
        out = _today_and_span(w)
    mp.undo()
    return w, out


# =============================================================================
# the computation
# =============================================================================

def test_next_2_weeks_is_todays_value_to_you_bit_for_bit(priced):
    """Advice's two weeks from the span = _fa_values (5e's, unchanged) exactly:
    the same draws, roster_totals' own day order and sum; Market's "Next 2
    weeks" (the same days) too."""
    _w, (today, res, _ctx_, _bw) = priced
    assert set(res["horizon"]) == set(today) == set(MGRS)
    n = 0
    for m in MGRS:
        for f, x in today[m].items():
            h = res["horizon"][m][f]
            assert h["pts"] == x["pts"] and h["drop"] == x["drop"], (m, f)      # == : to the bit
            r = res["ranges"]["next2"][m][f]
            assert r["pts"] == x["pts"] and r["drop"] == x["drop"], (m, f)
            n += 1
    assert n == 40
    assert all(res["horizon"]["Jordan"][f]["drop"] is None for f in today["Jordan"])   # open spot: no drop


def test_a_range_is_the_sum_of_its_weeks_and_its_drop_that_sums_argmax(priced):
    """V_r = max_P sum over r's weeks of the pair's by-week points (rounded
    at WEEK_DP in the record: within 1e-3 a week), and the drop is that sum's
    argmax (or within the rounding of it)."""
    _w, (_t, res, _c, _bw) = priced
    span = res["span"]
    col = {w: i for i, w in enumerate(span)}
    weeks = {"next": [2], "next2": [2, 3], "next3": [2, 3, 4], "ros": [2, 3, 4, 5], "semis": [6], "cup": [7]}
    for k, ws in weeks.items():
        for m in MGRS:
            for f, x in res["ranges"][k][m].items():
                rows = res["by_week"][m][f]
                sums = {p: sum(v[col[w]] for w in ws) for p, v in rows.items()}
                best = max(sums.values())
                assert x["pts"] == pytest.approx(best, abs=1e-3 * len(ws)), (k, m, f)
                assert sums["" if x["drop"] is None else x["drop"]] == pytest.approx(best, abs=2e-3 * len(ws))


def test_the_span_runs_from_advice_first_week_to_the_last_range_week(priced):
    _w, (_t, res, ctx, _bw) = priced
    assert res["span"] == [2, 3, 4, 5, 6, 7]
    assert [w for _d, w, _t in ctx.days][0] == 2 and len(ctx.days) == 42
    assert res["days"]["next2"] == [FIRST.isoformat(), (FIRST + timedelta(days=13)).isoformat(), 14]
    with pytest.raises(TVM.TeamValueError):
        TVM.span_weeks(_ranges(_bw), [3, 4])                     # a range before the horizon


def test_the_best_drop_differs_by_range_a_hurt_player_then_back():
    """The handoff's fixture: S, the roster's star, is out weeks 2-3 and back
    from week 4. Over the next two weeks losing him costs nothing, so he is
    the drop; over the rest of the season the weakest player is."""
    rng = random.Random(5)
    projs = {f"R{i}": _proj(f"R{i}", TEAMS[i], "PG,SG,SF,PF,C", 20.0 + i) for i in range(1, 15)}
    projs["S"] = _proj("S", TEAMS[15], "PG,SG,SF,PF,C", 60.0, out_weeks=[2, 3])
    projs["F"] = _proj("F", TEAMS[16], "PG,SG,SF,PF,C", 30.0)
    rosters = {"Marcus": ["S"] + [f"R{i}" for i in range(1, 15)]}
    weeks, nba = _sched(5, teams=TEAMS[:17], per_day=(2, 4))
    ctx = mv.build_context(projs, rosters, nba, weeks, "this_week", current_week=1, extra_players=["F"],
                           sims=48, seed=3, tag_anchor=FIRST)
    bw, teams = mv._week_dates(weeks), mv._teams_by_date(nba)
    ctx.weeks = [2, 3]
    ctx.days = [(d, w, frozenset(teams.get(d, ()))) for w in (2, 3) for d in bw[w]]
    del rng
    res = TVM.span_price(ctx, rosters, ["F"], _ranges(bw), [2, 3], bw, teams)
    assert res["ranges"]["next2"]["Marcus"]["F"]["drop"] == "S"
    assert res["ranges"]["next"]["Marcus"]["F"]["drop"] == "S"
    assert res["horizon"]["Marcus"]["F"]["drop"] == "S"
    ros = res["ranges"]["ros"]["Marcus"]["F"]
    assert ros["drop"] != "S" and ros["pts"] > 0                         # over the season: someone else
    rows, col = res["by_week"]["Marcus"]["F"], {x: i for i, x in enumerate(res["span"])}
    assert sum(rows["S"][col[x]] for x in (2, 3, 4, 5)) < ros["pts"] - 50   # dropping the star costs plenty


def test_an_independent_recount_of_one_rest_of_season_value_from_roster_totals(priced):
    """One pair's Rest-of-season value, recounted from marginal_value.
    roster_totals on a FRESH context whose window is exactly those weeks: the
    same number (keyed draws), and no other drop does better."""
    w, (_t, res, _c, bw) = priced
    projs, rosters, nba, weeks, fas = w
    m, f = "Marcus", fas[0]
    x = res["ranges"]["ros"][m][f]
    ctx, _bw, teams = _ctx(w, horizon=(2, 3, 4, 5))
    R = rosters[m]
    base = float(mv.roster_totals(ctx, R)[0].mean())
    with_drop = {p: float(mv.roster_totals(ctx, [y for y in R if y != p] + [f])[0].mean()) - base for p in R}
    assert x["pts"] == pytest.approx(with_drop[x["drop"]], abs=1e-9)
    assert x["pts"] == pytest.approx(max(with_drop.values()), abs=1e-9)


# =============================================================================
# the record and the reuse
# =============================================================================

def _rec(priced, kind="chat", now=NOW):
    w, (_t, res, _c, bw) = priced
    return TVM.record(res, now=now, kind=kind, horizon=[2, 3], active=w[1], sims=48, seed=11, ranges=_ranges(bw))


def test_the_record_round_trips_and_reuse_shows_tonights_numbers_exactly(priced, tmp_path):
    w, (_t, res, _c, bw) = priced
    rec = _rec(priced)
    assert rec["by_week"] is None                                 # a night after the close: no by-week needed
    TVM.write_ranges(tmp_path, rec)
    raw = (tmp_path / TVM.RANGES_RELPATH).read_bytes()
    assert raw.endswith(b"\n") and b"\r\n" not in raw
    back, note = TVM.read_ranges(tmp_path)
    assert note is None and back == json.loads(json.dumps(rec))
    out = TVM.reuse(back, None, now=NOW, horizon=[2, 3], active=w[1], fa=w[4], ranges=_ranges(bw), wk_dates=bw)
    assert out["stale"] == {"all": None, "managers": {}, "ranges": {}}
    for k in ("next", "next2", "next3", "ros", "semis", "cup"):
        for m in MGRS:
            for f, x in res["ranges"][k][m].items():
                assert out["ranges"][k][m][f] == {"pts": x["pts"], "drop": x["drop"]}       # exact
    for m in MGRS:
        for f, x in res["horizon"][m].items():
            assert out["horizon"][m][f]["pts"] == x["pts"] and out["horizon"][m][f]["drop"] == x["drop"]


def test_a_changed_roster_is_marked_not_repriced_and_the_rest_stand(priced):
    w, (_t, res, _c, bw) = priced
    active = {m: list(v) for m, v in w[1].items()}
    active["Tyler"] = active["Tyler"][:-1] + ["P69"]
    out = TVM.reuse(_rec(priced), None, now=NOW, horizon=[2, 3], active=active, fa=w[4][:-1],
                    ranges=_ranges(bw), wk_dates=bw)
    assert set(out["stale"]["managers"]) == {"Tyler"} and "roster changed" in out["stale"]["managers"]["Tyler"]
    assert "Tyler" not in out["ranges"]["ros"] and "Tyler" not in out["horizon"]
    assert out["ranges"]["ros"]["Marcus"] == {f: {"pts": x["pts"], "drop": x["drop"]}
                                             for f, x in res["ranges"]["ros"]["Marcus"].items() if f != w[4][-1]}


def test_a_free_agent_the_record_lacks_is_left_out(priced):
    w, (_t, _res, _c, bw) = priced
    out = TVM.reuse(_rec(priced), None, now=NOW, horizon=[2, 3], active=w[1], fa=w[4] + ["Nobody New"],
                    ranges=_ranges(bw), wk_dates=bw)
    assert all("Nobody New" not in out["ranges"][k][m] for k in out["ranges"] for m in MGRS)


def test_a_missing_or_older_record_is_named_and_shows_nothing(priced, tmp_path):
    w, (_t, _res, _c, bw) = priced
    rec, note = TVM.read_ranges(tmp_path)
    assert rec is None and "missing" in note
    out = TVM.reuse(rec, note, now=NOW, horizon=[2, 3], active=w[1], fa=w[4], ranges=_ranges(bw), wk_dates=bw)
    assert "missing" in out["stale"]["all"] and out["horizon"] == {} and all(not v for v in out["ranges"].values())
    old = _rec(priced, now=NOW - timedelta(days=1))
    out = TVM.reuse(old, None, now=NOW, horizon=[2, 3], active=w[1], fa=w[4], ranges=_ranges(bw), wk_dates=bw)
    assert "last priced for 2026-10-31" in out["stale"]["all"] and out["horizon"] == {}
    (tmp_path / "output").mkdir()
    (tmp_path / TVM.RANGES_RELPATH).write_text(json.dumps({"schema": 99}), encoding="utf-8")
    rec, note = TVM.read_ranges(tmp_path)
    assert rec is None and "schema 99" in note


def test_after_the_close_a_monday_record_re_derives_the_moved_ranges(priced):
    """A record priced before Monday's close (kind "monday") keeps by-week
    values for the weeks the moved ranges reach; after the close the join
    week moves on and the relative ranges are re-derived (their own sum and
    drop). A night's record from after a close has none: the moved range is
    marked, never shown from other weeks."""
    w, (_t, res, _c, bw) = priced
    rec = json.loads(json.dumps(_rec(priced, kind="monday")))
    assert rec["by_week"]["weeks"] == [3, 4, 5]                    # h0+1 .. max(h0+3, the ros range's last)
    moved = [Range("next2", "n", "n", (3, 4), tuple(d for x in (3, 4) for d in bw[x]), False),
             Range("cup", "c", "c", (7,), tuple(bw[7]), False)]
    out = TVM.reuse(rec, None, now=NOW, horizon=[3, 4], active=w[1], fa=w[4], ranges=moved, wk_dates=bw)
    assert out["stale"]["ranges"] == {} and "horizon" not in out["stale"]
    col = {x: i for i, x in enumerate(res["span"])}
    for m in MGRS:
        for f, x in out["ranges"]["next2"][m].items():
            rows = res["by_week"][m][f]
            best = max(sum(v[col[k]] for k in (3, 4)) for v in rows.values())
            assert x["pts"] == pytest.approx(best, abs=1e-9)
        assert out["ranges"]["cup"][m] == {f: {"pts": x["pts"], "drop": x["drop"]}
                                          for f, x in res["ranges"]["cup"][m].items()}   # unmoved: exact
        assert out["horizon"][m] and all(set(x["by_week"]) == {3, 4} for x in out["horizon"][m].values())
    after = TVM.reuse(_rec(priced, kind="chat"), None, now=NOW, horizon=[3, 4], active=w[1], fa=w[4],
                      ranges=moved, wk_dates=bw)
    assert set(after["stale"]["ranges"]) == {"next2"} and "horizon" in after["stale"]
    assert after["ranges"]["next2"] == {} and after["horizon"] == {}


def test_compute_reuses_without_pricing_and_prices_only_when_asked():
    """mode "price" calls span_price (and writes nothing: the record goes back
    to the caller); mode "reuse" calls reuse() only; ranges need a mode; a
    failure is soft (fa_error) and Team value stands."""
    src = (ROOT / "modules" / "hub_v2" / "team_value.py").read_text(encoding="utf-8")
    body = src[src.index("def compute("):src.index("def _fa_values(")]
    assert 'if ranges is not None and mode not in ("price", "reuse"):' in body
    price = body[body.index('elif mode == "price":'):body.index("            else:\n                kw = dict(")]
    assert "span_price(" in price and "record(" in price and "reuse(" not in price
    rest = body[body.index("            else:\n                kw = dict("):]
    # WR1: a run that says so prices the changed managers again, and only then
    assert "if reprice and todo:" in rest and rest.index("if reprice and todo:") < rest.index("reprice_changed(")
    assert "span_price(" not in rest
    assert "write_ranges(" not in body and "open(" not in body                 # the build writes no file


# =============================================================================
# the view, Market, Players, the GM
# =============================================================================

def _tv(res, stale=None):
    return {"weeks": [2, 3], "fa_values": res["horizon"], "fa_ranges": res["ranges"], "fa_error": None,
            "fa_seconds": 1.0, "fa_stale": stale or {"all": None, "managers": {}, "ranges": {}},
            "fa_source": "priced", "fa_span": res["span"]}


def test_the_view_gives_each_range_its_own_strings_and_drop(priced):
    from modules.hub_v2.roster import _signed0
    w, (_t, res, _c, _bw) = priced
    v = D.fa_value_view(_tv(res), ({m: 0.05 for m in MGRS}, "title", None), MGRS, w[4])
    for f in w[4]:
        for k in ("next", "next2", "next3", "ros", "semis", "cup"):
            for m in MGRS:
                x = res["ranges"][k][m][f]
                assert v["ranges"][k][f][m] == {"tv": _signed0(x["pts"]), "tv_k": round(x["pts"], 4),
                                                "drop": x["drop"] or ""}
        assert v["values"][f]["Marcus"]["tv_k"] == round(res["horizon"]["Marcus"][f]["pts"], 4)
    assert v["managers"] == MGRS and v["source"] == "priced" and v["span"] == res["span"]
    old = D.fa_value_view({"weeks": [2, 3], "fa_values": res["horizon"], "fa_error": None, "fa_seconds": 1.0},
                          ({}, "title", None), MGRS, w[4])
    assert old["ranges"] == {} and old["values"]                    # before VTY1: no range is shown a number


def test_market_reads_each_range_its_own_value_and_drop_and_orders_by_it():
    src = (ROOT / "modules" / "hub_v2" / "market.py").read_text(encoding="utf-8")
    body = src[src.index("def range_tables("):src.index("def vu_note(")]
    assert 'fv = (fvb.get("ranges") or {}).get(r_.key) or {}' in body
    assert '(payload["v2"].get("fa_value") or {}).get("values")' not in body          # never the two weeks
    assert '"vd": {m: x["drop"] for m, x in vals.items()} if vals else None' in body
    assert 'orders[f"vtv@{m}"] = _orders([None if v is None else v.get(m) for v in vu_k], nm, False)["d"]' in body


def test_market_on_the_made_up_league_each_range_its_own_and_a_stale_manager_dashed():
    """market.build on the synthetic league (tests/hub_v2_market_fixture.py):
    each range's row carries that range's own string and drop, sorts by them,
    and a manager the record can't stand behind gets a dash in his own string
    and the one line under the table; the rendered page says the same."""
    import test_hub_v2 as TH
    import hub_v2_market_fixture as MF
    from modules.hub_v2 import ranges as RG
    p = TH.synth_payload()
    keys = [r.key for r in RG.ranges(MF.WEEKS[9][0], 9, MF.WEEKS)]
    fa = MF.FA_NAME
    p["v2"]["fa_value"] = {"weeks": [9, 10], "error": None, "values": {}, "managers": MGRS,
                           "stale": {"all": None, "managers": {"Tyler": "changed"}, "ranges": {}},
                           "ranges": {k: {fa: {m: {"tv": f"+{10 * i + j}", "tv_k": float(10 * i + j),
                                                   "drop": f"{m} Drop{k}"}
                                               for j, m in enumerate(MGRS) if m != "Tyler"}}
                                      for i, k in enumerate(keys)}}
    MF.add_market(p, advice_on=False)
    rg = p["v2"]["market"]["ranges"]
    assert keys and set(rg["avail"]) == set(keys)
    for i, k in enumerate(keys):
        row = next(r for r in rg["avail"][k]["rows"] if r["name"] == fa)
        assert row["vu"] == {"Marcus": f"+{10 * i}", "Tyler": "\u2014", "Dana": f"+{10 * i + 2}",
                             "Jordan": f"+{10 * i + 3}"}
        assert row["vd"] == {m: f"{m} Drop{k}" for m in MGRS if m != "Tyler"}
        assert "vtv@Tyler" in rg["avail"][k]["orders"]
        entry = next(x for x in rg["list"] if x["key"] == k)
        assert entry["vu_note"] == {"Tyler": market.VU_NOTE_MANAGER}
    h = TH.render(p)
    assert '<span class="v2-vu-v" data-m="Tyler">\u2014</span>' in h or 'data-m="Tyler">&mdash;' in h
    assert "your roster changed since last night" in h


def test_the_dash_line_says_why_once_and_only_to_whom_it_applies():
    v = {"stale": {"all": None, "managers": {"Tyler": "x"}, "ranges": {}}, "error": None}
    assert market.vu_note(v, "ros", MGRS) == {"Tyler": market.VU_NOTE_MANAGER}
    assert market.vu_note(dict(v, stale={"all": "missing", "managers": {}, "ranges": {}}), "ros", MGRS) == \
        {"all": market.VU_NOTE_ALL}
    assert market.vu_note(dict(v, stale={"all": None, "managers": {}, "ranges": {"next": "m"}}), "next", MGRS) == \
        {"all": market.VU_NOTE_RANGE}
    assert market.vu_note({"stale": {"all": None, "managers": {}, "ranges": {}}, "error": None}, "ros", MGRS) is None
    assert market.vu_note(dict(v, error="boom"), "ros", MGRS) is None       # the run's failure: its own note
    from modules.hub_v2.text import clean
    assert PM._vu_note({"Tyler": market.VU_NOTE_MANAGER}) == (
        '<div class="lh-table-note v2-vu v2-mk-vun"><span class="v2-vu-v" data-m="Tyler">'
        + clean(market.VU_NOTE_MANAGER) + "</span></div>")
    assert PM._vu_note({"all": market.VU_NOTE_ALL}) == (
        '<div class="lh-table-note v2-vu v2-mk-vun">' + clean(market.VU_NOTE_ALL) + "</div>")
    assert PM._vu_note(None) == ""
    assert "#hub[data-viewer] .v2-mk-vun{display:block}" in PM.CSS
    for t in (market.VU_NOTE_ALL, market.VU_NOTE_MANAGER, market.VU_NOTE_RANGE):
        assert len(t) < 100 and t.isascii()                                  # short, plain, no font work


def test_the_column_header_stays_value_to_you_the_range_line_says_the_weeks():
    src = (ROOT / "modules" / "hub_v2" / "page_market.py").read_text(encoding="utf-8")
    assert "Value to you<span class=\"v2-arrow\">" in src                    # the header: no weeks of its own
    assert "data-mkrange=\"{clean(t[\"key\"])}\"" in src or "data-mkrange" in src   # the section's range line


def test_players_keeps_advices_two_weeks_and_a_stale_manager_gets_a_dash(priced):
    w, (_t, res, _c, _bw) = priced
    v = D.fa_value_view(_tv(res), ({m: 0.05 for m in MGRS}, "title", None), MGRS, w[4])
    f = w[4][0]
    rows = [{"name": f, "kind": "fa"}, {"name": "P0", "kind": "rostered"}]
    vu = pcols.value_to_you(v, rows)
    assert vu["vtv"][0]["Marcus"] == (v["values"][f]["Marcus"]["tv"], v["values"][f]["Marcus"]["tv_k"])
    assert vu["vtv"][1] is None
    del v["values"][f]["Tyler"]                                        # a manager the record can't stand behind
    vu = pcols.value_to_you(v, rows)
    assert vu["vtv"][0]["Tyler"] == ("—", None) and vu["vtv"][0]["Marcus"][1] is not None
    assert "roster changed" in pcols.WHY["vtv"]


def test_soft_notes_name_every_stale_reuse():
    p = {"v2": {"fa_value": {"error": None, "stale": {"all": "x.json is missing", "managers": {"Tyler": "changed"},
                                                      "ranges": {"next": "moved"}, "horizon": "moved"}}}}
    notes = D.soft_notes(p)
    assert "Value to you not shown (dashes): x.json is missing" in notes
    assert "Value to you for Tyler not shown (dashes): changed" in notes
    assert "Value to you's next range not shown (dashes): moved" in notes
    assert "Value to you on Players not shown (dashes): moved" in notes


def test_the_ranges_ride_in_the_side_file():
    """Never the first load: the side file (players_file moves SIDE_KEYS;
    test_hubb_available_minutes checks the move on the synthetic hub)."""
    assert ("fa_value", "ranges") in D.SIDE_KEYS and ("fa_value", "values") in D.SIDE_KEYS
    hs = (ROOT / "modules" / "hub_state.py").read_text(encoding="utf-8")
    assert hs.index("v2data.market_soft(") < hs.index("v2data.players_file(payload)")   # read before the cut


def test_the_gm_gets_each_ranges_value_and_drop_by_name():
    src = (ROOT / "modules" / "gm_pack.py").read_text(encoding="utf-8")
    body = src[src.index("def market("):src.index("# build and push")]
    assert '"value_to_you": r["vu"]' in body and '"value_to_you_drop": r["vd"]' in body
    assert "Value to you over Advice's two weeks" in body and "_weeks_text(fvb.get('weeks'))" in body
    from modules import gm_pack as G
    assert G._weeks_text([8, 9]) == "8-9" and G._weeks_text([23]) == "23" and G._weeks_text([]) == "none"


# =============================================================================
# the wiring (PC2's files: the reviewer applies _to_delete/vty1/patches first)
# =============================================================================

def test_the_build_passes_the_range_list_and_only_the_nightly_prices():
    """P1/P2 (applied by the reviewer): hub_state passes Market's range list
    and fa_value_out to the teams step; the nightly alone passes a dict and
    writes the record after the hub."""
    hs = (ROOT / "modules" / "hub_state.py").read_text(encoding="utf-8")
    assert "fa_value_out: dict = None" in hs
    call = hs[hs.index("v2data.teams_soft("):hs.index("v2data.pcols_soft(")]
    assert '"range_list": sched_ctx_ranges(fcols, week, today' in call and '"fa_value_out": fa_value_out' in call
    nt = (ROOT / "modules" / "nightly.py").read_text(encoding="utf-8")
    hub = nt[nt.index("def step_hub("):nt.index("def _ratings_record(")]
    assert 'fa_value_reprice=self.mode != "nightly"' in hub        # WR1: the rest reprice changed rosters only
    assert "fa_value_out=fa_value_out" in hub and "_tvm.write_ranges(self.base, fa_value_out[\"record\"])" in hub
    assert hub.index("hub_state.write(self.base, payload)") < hub.index("_tvm.write_ranges(")


def test_the_teams_step_prices_with_the_out_dict_and_reuses_without():
    src = (ROOT / "modules" / "hub_v2" / "data.py").read_text(encoding="utf-8")
    body = src[src.index("def teams_soft("):src.index("def _range_list(")]
    assert 'fa_out = ctx.get("fa_value_out")' in body
    assert "tvm.read_ranges(base)" in body
    assert "price = fa_out is not None and not again" in body                                 # WR1
    assert 'mode=None if rl is None else ("price" if price else "reuse")' in body
    assert 'fa_out["record"] = tv["fa_record"]' in body
    # no range list (P1 not applied): Players keep the two weeks, Market's ranges dash, the run row says so
    assert D._range_list({}) is None and D._range_list({"range_list": ()}) == []
    assert 'tv["fa_stale"] = {"all": NO_RANGE_LIST' in body
    v = D.fa_value_view({"weeks": [2, 3], "fa_values": {"M": {"F": {"pts": 3.0, "drop": None}}}, "fa_error": None,
                         "fa_stale": {"all": D.NO_RANGE_LIST, "managers": {}, "ranges": {}}},
                        ({}, "title", None), ["M"], ["F"])
    assert v["values"]["F"]["M"]["tv"] == "+3.0" and v["ranges"] == {}
    assert market.vu_note(v, "ros", ["M"]) == {"all": market.VU_NOTE_ALL}
    assert any("passed no range list" in x for x in D.soft_notes({"v2": {"fa_value": v}}))


def test_the_market_infotip_says_this_ranges_weeks():
    """P3 (applied by the reviewer): the ⓘ's words (the handoff's)."""
    from modules.hub_v2 import infotips
    t = infotips.COLUMNS["market"]["vtv"][1]
    assert "over this range's weeks" in t and "loss costs you least over those weeks" in t
    assert "next two" not in t and "same number as" not in t
    assert "over the next two weeks" in infotips.COLUMNS["players"]["vtv"][1]   # Players: Advice's two weeks
