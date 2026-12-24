"""FX4 (claude/HANDOFF_BUG_FIXES_2026-12-23.md): value and prices -- B3, B4, B5, B6, B11, B12, B14, E1, E4 and the
name joins. Synthetic only (made-up players, teams and managers); no league data."""
import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import test_g2b_trade_choice as G
import test_vty1_value_by_range as V
from modules import absence, advice_live as al, advice_v2 as av, data_loader as dl, gm_scout as gs, gm_trade as gt
from modules import marginal_value as mv, projections as pj, return_ramp as rr, simulator_betting as sb, trade_ideas as ti
from modules.hub_v2 import team_value as TVM

PT = timezone(timedelta(hours=-8))
D0 = date(2026, 11, 2)


# =============================================================================
# B6: every NBA game, behind a switch
# =============================================================================

def _world_b6(tmp_path, days, first="2026-10-20", log=None):
    (tmp_path / "data").mkdir(exist_ok=True)
    blob = {"first_day": first, "players": {str(i): {"name": n, "days": d} for i, (n, d) in enumerate(days.items())}}
    log = log or [("Luka Doncic", "2026-10-20", 60.0), ("Bench Guy", "2026-10-23", 10.0)]
    pl = pd.DataFrame([{"player_name": n, "date": d, "fantasy_points": f, "started": True, "is_injured": False}
                       for n, d, f in log])
    return SimpleNamespace(playerlog=pl, base_path=tmp_path), blob


def _set(monkeypatch, on, blob=None):
    from modules import player_actuals as pa
    c = dict(dl._LEAGUE_CONFIG["projection_shrinkage"], all_nba_games=on, all_nba_k0_games=26)
    monkeypatch.setitem(dl._LEAGUE_CONFIG, "projection_shrinkage", c)
    if blob is not None:
        monkeypatch.setattr(pa, "load", lambda base, required=True: blob)


def _projs():
    return dl.PlayerIndex({n: pj.PlayerProjection(player_name=n, nba_team="T", positions=["PG"], projected_fppg=20.0,
                                                  projected_gp=70.0) for n in ("Luka Don\u010di\u0107", "Free Agent", "Half Known")})


DAYS = {"Luka Doncic": {"2026-10-20": [60.0, 1], "2026-10-21": [0.0, 0], "2026-10-22": [30.0, 1], "2026-10-23": [0.0, 0],
                        "2026-10-24": [99.0, 1]},
        "Free Agent": {"2026-10-20": [10.0, 1], "2026-10-21": [0.0, 0], "2026-10-22": [20.0, 1], "2026-10-23": [30.0, 1]},
        "Half Known": {"2026-10-23": [50.0, 1]}}


def test_b6_off_is_the_league_starts_and_reads_no_nba_file(tmp_path, monkeypatch):
    data, _b = _world_b6(tmp_path, DAYS)
    _set(monkeypatch, "off")
    P = _projs()
    pj.populate_actual_stats(P, data)
    assert (P["Luka Doncic"].actual_games, P["Luka Doncic"].actual_fppg) == (1, 60.0)
    assert P["Free Agent"].actual_games == 0 and P["Free Agent"].effective_fppg == 20.0
    assert pj.shrinkage_k0() == 20.0


def test_b6_on_counts_every_nba_game_and_none_after_the_logs_last_day(tmp_path, monkeypatch):
    data, blob = _world_b6(tmp_path, DAYS)
    _set(monkeypatch, "on", blob)
    P = _projs()
    pj.populate_actual_stats(P, data)
    assert (P["Luka Doncic"].actual_games, P["Luka Doncic"].actual_fppg) == (2, 45.0)       # not 10-24's 99
    assert (P["Free Agent"].actual_games, P["Free Agent"].actual_fppg) == (3, 20.0)
    assert P["Half Known"].actual_games == 0                       # days missing: never a partial average
    assert pj.shrinkage_k0() == 26.0
    assert P["Luka Doncic"].effective_fppg == pytest.approx((2 * 45.0 + 26 * 20.0) / 28)


def test_b6_the_switch_takes_on_or_off_only(monkeypatch):
    _set(monkeypatch, "yes")
    with pytest.raises(ValueError, match="all_nba_games"):
        pj.all_nba_games()


# =============================================================================
# B11: Team value and Value to you price a player as the line does
# =============================================================================

def _ctx(rest=None, ramp=None, factors=None, as_line=True, sims=4000, days=14):
    """One team playing every day for two weeks; star (40) on a one-man roster."""
    games = [{"date": (D0 + timedelta(days=k)).isoformat(), "home": "AAA", "away": "BBB"} for k in range(days)]
    weeks = [{"week": w, "start_date": (D0 + timedelta(days=7 * (w - 2))).isoformat(),
              "end_date": (D0 + timedelta(days=7 * (w - 2) + 6)).isoformat()} for w in (2, 3)]
    p = pj.PlayerProjection(player_name="Star Guy", nba_team="AAA", positions=["PG"], projected_fppg=40.0,
                            projected_gp=82.0, minutes_factors=factors, ramp=ramp)
    ctx = mv.build_context({"Star Guy": p}, {"M": ["Star Guy"]}, {"games": games}, weeks, "this_week", 1, sims=sims,
                           seed=5, decided={"rest": {"Star Guy": rest}} if rest else None, as_line=as_line)
    return ctx


def test_b11_a_b2b_entry_sits_him_every_second_night_and_only_with_as_line():
    ctx = _ctx({"kind": "b2b"})
    p = ctx.players["Star Guy"]
    second = absence.b2b_second_nights(ctx.team_dates["AAA"])
    for d, w, _t in ctx.days:
        assert mv._draws(ctx, p, d, w).any() == (d not in second)
    off = _ctx({"kind": "b2b"}, as_line=False)
    assert all(mv._draws(off, off.players["Star Guy"], d, w).any() for d, w, _t in off.days)      # Advice's screen


def test_b11_rest_and_ramp_draws_are_the_lines_own():
    nights = {D0 + timedelta(days=3): 0.25}
    ramp = rr.Ramp("Star Guy", D0 - timedelta(days=30), D0, 30, "logs", {}, nights)
    ctx = _ctx({"kind": "one_in", "n": 4}, ramp=ramp)
    draws = sb.KeyedDraws(5, 4000)
    blk = sb._decided_block(draws, "Star Guy", None, [], None, (), "", D0, {}, None, {"kind": "one_in", "n": 4},
                            ctx.team_dates["AAA"])._replace(ramp_draw=(draws, "Star Guy", nights))
    for d, _w, _t in ctx.days:
        assert np.array_equal(mv.rest_missed(ctx, ctx.players["Star Guy"], d), blk.rest_missed(d))
    assert mv.rest_missed(ctx, ctx.players["Star Guy"], D0).mean() == pytest.approx(0.25, abs=0.03)


def test_b11_a_minutes_limit_scales_only_its_games():
    d1 = D0 + timedelta(days=1)
    full, lim = _ctx(), _ctx(factors={d1: 0.5})
    for di, (d, _w, _t) in enumerate(full.days):
        a, b = (mv._day_totals(c, di, ("Star Guy",))[0].mean() for c in (full, lim))
        assert b == pytest.approx(a * (0.5 if d == d1 else 1.0))


def test_b11_free_agents_rest_entries_are_read_and_an_out_for_season_one_is_not():
    data = SimpleNamespace(injury_overrides={"rest": [{"player_name": "Wire Guy", "kind": "b2b"},
                                                      {"player_name": "Done Guy", "kind": "b2b"}]})
    row = {"tags": {"decided": {"rest": {"Star Guy": {"kind": "one_in", "n": 4}}},
                    "free_agent_decided": {"nba_report": {"Wire Guy": {"2026-11-02": "Q"}}}}}
    out = TVM.line_decided(data, row, {"Done Guy": "OFS"})
    assert out["rest"] == {"Star Guy": {"kind": "one_in", "n": 4}, "Wire Guy": {"kind": "b2b"}}
    assert out["nba_report"] == {"Wire Guy": {"2026-11-02": "Q"}}


# =============================================================================
# B3, B12: the roster he will really have; the noise
# =============================================================================

@pytest.fixture
def _stages(monkeypatch):
    spans = {"regular_season": (2, 5), "playoffs": (6, 6), "cup": (7, 7)}
    monkeypatch.setattr(mv, "stage_weeks", lambda season, stage: spans.get(stage))


def _compute(world, monkeypatch, active, pool, **kw):
    from modules import hub_state
    projs, _r, nba, weeks, _f = world
    monkeypatch.setattr(pj, "load_player_projections", lambda data: dl.PlayerIndex(projs))
    monkeypatch.setattr(pj, "populate_actual_stats", lambda p, d: None)
    monkeypatch.setattr(hub_state, "free_agent_tags", lambda row, names: {n: "HEALTHY" for n in names})
    monkeypatch.setattr(TVM, "horizon", lambda *a: ("chat", (2, 3)))
    data = SimpleNamespace(nba_schedule=nba, schedule={"weeks": weeks}, injury_overrides={}, base_path=".")
    return TVM.compute(data=data, now=V.NOW, week=1, wk_dates={}, active=active, pool=pool,
                       tag_row={"league_day": V.FIRST.isoformat(), "tags": {}}, tags={}, sims=48, seed=11, **kw)


def test_b3_a_pending_claim_is_priced_on_the_roster_he_will_have(monkeypatch, _stages):
    w = V._world(3)
    R, fas = w[1], w[4]
    add, drop, target = fas[0], R["Marcus"][0], fas[1]
    after = {m: list(v) for m, v in R.items()}
    after["Marcus"] = [n for n in R["Marcus"] if n != drop] + [add]
    pool = [n for n in fas if n != add] + [drop]
    got = _compute(w, monkeypatch, R, pool, fa=[target], coming=[after, after])
    want = _compute(w, monkeypatch, after, pool, fa=[target])              # the roster as if it were today's
    assert got["fa_values"] == want["fa_values"] and got["values"] == want["values"]
    assert got["fa_values"]["Marcus"] != _compute(w, monkeypatch, R, [n for n in fas if n != add], fa=[target])["fa_values"]["Marcus"]
    assert got["leaving"] == {"Marcus": [drop], "Tyler": [], "Dana": [], "Jordan": []} and drop not in got["values"]["Marcus"]


def test_b3_a_move_that_joins_a_week_later_is_priced_week_by_week(monkeypatch, _stages):
    w = V._world(4)
    R, fas = w[1], w[4]
    add, drop, f = fas[0], R["Marcus"][0], fas[1]
    second = {m: list(v) for m, v in R.items()}
    second["Marcus"] = [n for n in R["Marcus"] if n != drop] + [add]
    pool = [n for n in fas if n != add]
    got = _compute(w, monkeypatch, R, pool, fa=[f], coming=[R, second])
    a = _compute(w, monkeypatch, R, pool, fa=[f])
    x = got["fa_values"]["Marcus"][f]
    assert x["drop"] != drop                                    # he is gone in week 3: not a drop for both weeks
    projs, _r, nba, weeks, _f = w
    _c, _bw, _t = V._ctx(w, sims=48, seed=11)
    ctx = mv.build_context(projs, R, nba, weeks, "this_week", 1, extra_players=fas, sims=48, seed=11,
                           tag_anchor=V.FIRST, as_line=True)
    ctx.weeks, ctx.days = [2, 3], _t and [(d, wk, frozenset(_t.get(d, ()))) for wk in (2, 3) for d in _bw[wk]]
    wk = lambda ros, k: float(mv.roster_totals(ctx, ros)[2][k].mean())
    swap = lambda ros: [n for n in ros if n != x["drop"]] + [f]
    by_hand = (wk(swap(R["Marcus"]), 2) - wk(R["Marcus"], 2)) + (wk(swap(second["Marcus"]), 3) - wk(second["Marcus"], 3))
    assert x["pts"] == pytest.approx(by_hand)
    assert got["fa_values"]["Tyler"] == a["fa_values"]["Tyler"]


def test_b3_the_span_prices_the_same_two_weeks_and_a_changed_claim_is_stale(monkeypatch, _stages):
    w = V._world(4)
    R, fas = w[1], w[4]
    second = {m: list(v) for m, v in R.items()}
    second["Marcus"] = [n for n in R["Marcus"] if n != R["Marcus"][0]] + [fas[0]]
    pool = [n for n in fas if n != fas[0]]
    bw = mv._week_dates(w[3])
    kw = dict(fa=pool[:3], ranges=V._ranges(bw), coming=[R, second])
    got = _compute(w, monkeypatch, R, pool, mode="price", **kw)
    assert got["fa_error"] is None
    plain = _compute(w, monkeypatch, R, pool, fa=pool[:3], coming=[R, second])
    for f in pool[:3]:
        assert got["fa_values"]["Marcus"][f]["pts"] == pytest.approx(plain["fa_values"]["Marcus"][f]["pts"])
    rec = got["fa_record"]
    base = dict(now=V.NOW, horizon=[2, 3], fa=pool[:3], ranges=V._ranges(bw), wk_dates=bw)
    assert TVM.reuse(rec, None, active=R, later={"Marcus": second["Marcus"]}, **base)["stale"]["managers"] == {}
    assert list(TVM.reuse(rec, None, active=R, **base)["stale"]["managers"]) == ["Marcus"]


def test_b3_an_accented_name_is_one_player_across_the_ledger_and_the_list(monkeypatch, _stages):
    projs, R, nba, weeks, fas = V._world(5)
    projs = {("Nikola Joki\u0107" if n == fas[0] else n): p for n, p in projs.items()}
    w = (projs, R, nba, weeks, fas)
    after = {m: list(v) for m, v in R.items()}
    after["Marcus"] = R["Marcus"][1:] + ["Nikola Jokic"]                   # the ledger's spelling
    got = _compute(w, monkeypatch, R, ["Nikola Joki\u0107"] + fas[1:], fa=["Nikola Joki\u0107", fas[1]], coming=[after, after])
    assert "Nikola Joki\u0107" not in got["fa_values"]["Marcus"] and "Nikola Jokic" in got["values"]["Marcus"]


def test_b12_the_shown_values_run_enough_simulations():
    """48 gave a spread of 7-9 points a number (bug hunt B12); 400, about 3: the page's "a few points"."""
    assert TVM.SIMS >= 400


# =============================================================================
# B4: a trade must beat the best add he could make without it
# =============================================================================

def test_b4_the_best_add_is_advices_own_and_ignores_this_weeks_spent_adds():
    inp = G._inputs(G._fixture())
    rec = av.recommend(inp, "Benton", av.Settings())
    p, known = gt.best_add(inp, "Benton")
    assert p.move == rec.ranked[0][1].move
    assert known == av.known_for(p.move, 1, p.followup_drop, 2, step=av.activation_step(inp, "Benton"))
    none = replace(inp, managers={**inp.managers, "Benton": replace(inp.managers["Benton"], adds_left=0)})
    assert gt.best_add(none, "Benton")[0].move == p.move           # the window's own add, as the trade's pickup uses


def _pass(champ, week1, n=100):
    """A season pass's fields price() reads: Benton champion in `champ` of n, his week-1 result `week1`."""
    M = ["Nick", "Benton"]
    fin = np.array([[1, 0] if i < champ else [0, 1] for i in range(n)])
    wk = np.array([[1.0 - (i < week1), float(i < week1)] for i in range(n)])
    return SimpleNamespace(managers=M, reg_finish=fin, dollars=np.array([[0.0, 180.0 if i < champ else 0.0] for i in range(n)]),
                           week_results={1: wk, 2: wk, 3: wk}, num_simulations=n, through="cup", data=None,
                           title_result=lambda: SimpleNamespace(title_odds={"Nick": 100.0 - champ, "Benton": float(champ)}))


def _priced(monkeypatch, without):
    base, aft = _pass(30, 50), _pass(36, 55)
    monkeypatch.setattr(gt, "run_passes", lambda *a, **k: (base, aft))
    monkeypatch.setattr(gt, "money_expected", lambda sp, as_of: ({m: float(sp.dollars[:, i].mean()) for i, m in
                                                                 enumerate(sp.managers)}, {}))
    t = replace(G._trade(), need_drops={}, fill_spots={}, a_picks=(), b_picks=(), adds={"Benton": ("Good FA",)})
    return gt.price(SimpleNamespace(), t, seed=1, sims=100, statuses=None, tag_anchors=None, known_base={},
                    now=datetime(2026, 11, 1), keep={}, lines=[], picks_in_round=lambda y, r: 4, next_draft=2027,
                    rules=G.RULES, without=without)


def test_b4_the_side_with_a_pickup_is_measured_against_his_own_best_add(monkeypatch):
    alone = {"Benton": {"add": "Good FA", "drop": "Benton 0", "to_il": None, "pass": _pass(36, 60)}}
    plain, new = _priced(monkeypatch, None), _priced(monkeypatch, alone)
    assert plain["teams"]["Benton"]["title"]["change"] == pytest.approx(0.06)          # the pickup's gain, credited
    b = new["teams"]["Benton"]
    assert b["title"]["before"] == 0.36 and b["title"]["change"] == 0.0                # none of it is the trade's
    assert b["weeks"][0]["change"] == pytest.approx(-0.05) and b["money"]["change"] == 0.0
    assert new["teams"]["Nick"] == plain["teams"]["Nick"]                              # the other side is unchanged
    assert "pass" not in new["without"]["Benton"] and "without" not in plain
    new.update(chosen={}, sources={})
    assert "Benton\u2019s before: no trade, and he adds Good FA for Benton 0" in gt.move_lines(new)


def test_b4_one_pass_a_manager_a_night_and_only_for_a_side_with_a_pickup(monkeypatch):
    calls = []
    monkeypatch.setattr(gt, "best_add", lambda inputs, m: (SimpleNamespace(move=av.Move(m, "swap", "Good FA", "X")), {1: {}}))
    monkeypatch.setattr(gt, "run_passes", lambda data, t, base_pass=None, **k: calls.append(base_pass) or ("BASE", "ALONE"))
    ctx = SimpleNamespace(inputs=None, data=SimpleNamespace())
    args = {"seed": 1, "statuses": None, "tag_anchors": None, "known_base": {}}
    t, cache = replace(G._trade(), adds={"Benton": ("Good FA",)}), {}
    out, base = gt.without_trade(ctx, t, args=args, sims=9, now=None, cache=cache)
    assert list(out) == ["Benton"] and out["Benton"]["pass"] == "ALONE" and base == "BASE"
    gt.without_trade(ctx, t, args=args, sims=9, now=None, base_pass=base, cache=cache)
    assert calls == [None]
    assert gt.without_trade(ctx, G._trade(), args=args, sims=9, now=None, base_pass=base)[0] == {}


def test_b4_the_screens_own_add_is_who_he_would_miss_least():
    scr = SimpleNamespace(lines=lambda m, ros: {"near": [0.0], "title": 0.01 * ("Fa" in ros) - 0.02 * ("Good" not in ros), "pts": {1: 0.0}})
    rules = SimpleNamespace(weights={"balanced": {"near": 1, "title": 1, "next": 1}}, next_season_min=1.0)
    ln = ti.screen_add("M", scr, ["Good", "Bad"], ["Good", "Bad"], 2, "Fa", lambda d: 0.0, "balanced", rules, 0.005)
    assert ln["title"] == pytest.approx(0.01)
    assert ti.screen_add("M", scr, ["Good"], ["Good"], 1, "Fa", lambda d: 0.0, "balanced", rules, 0.005) is None
    assert ti.screen_add("M", scr, ["Good"], ["Good"], 1, None, lambda d: 0.0, "balanced", rules, 0.005) is None


# =============================================================================
# B5, E4: what the GM and the Front office are given
# =============================================================================

def test_b5_the_average_is_every_nba_game_and_the_engines_level_has_its_own_name(monkeypatch):
    blob = {"first_day": "2026-10-20", "roster_names": {}, "players": {"1": {"name": "Star Guy", "days": {
        "2026-10-20": [50.0, 1], "2026-10-21": [0.0, 0], "2026-10-22": [40.0, 1], "2026-10-23": [90.0, 1]}}}}
    assert gs.season_average(blob, "Star Guy", date(2026, 10, 22)) == (45.0, 2)
    assert gs.season_average(blob, "Star Guy", date(2026, 10, 25)) == (None, None)       # days missing: no number
    assert gs.season_average(blob, "Nobody Else", date(2026, 10, 22)) == (None, None)
    p = SimpleNamespace(nba_team="AAA", positions=["PG"], effective_fppg=30.0, projected_fppg=28.0, return_date=None)
    monkeypatch.setattr(gs, "actuals_through", lambda ctx: (blob, date(2026, 10, 22)))
    st = SimpleNamespace(active=["Star Guy"], il=[], keep={}, joining=(), il_capacity=2, active_capacity=15)
    ctx = SimpleNamespace(base="/nowhere", inputs=SimpleNamespace(managers={"M": st}, projection=lambda n: p, status=lambda n: "HEALTHY"))
    from modules import tag_records
    monkeypatch.setattr(tag_records, "latest", lambda base: {})
    monkeypatch.setattr(tag_records, "notes_for", lambda row, names: {})
    r = gs._roster(ctx, "M")["players"][0]
    assert (r["fppg"], r["games_played"], r["engine_level"], r["projected_fppg"]) == (45.0, 2, 30.0, 28.0)
    from modules import gm_snapshot as gsn
    pool = SimpleNamespace(pool=["Star Guy"], projection=lambda n: p, status=lambda n: "HEALTHY")
    grid = SimpleNamespace(week=1, wk_dates={}, today=date(2026, 10, 23))
    f = gsn._free_agents(SimpleNamespace(inputs=pool, grid=lambda: grid), None)[0]
    assert (f["fppg"], f["games_played"], f["engine_level"], f["projected_fppg"]) == (45.0, 2, 30.0, 28.0)
    assert "engine_level" in gsn.UNITS and "average" in gsn.UNITS["fppg"]


def test_e4_this_week_is_measured_from_the_weeks_first_run(tmp_path, monkeypatch):
    from modules import title_odds_run as tor
    monkeypatch.setattr(tor, "load_latest", lambda base: {"title_odds": {"M": 47.0}})
    row = lambda at, wk, t: json.dumps({"as_of": at, "week": wk, "title_odds": {"M": t}})
    (tmp_path / "output").mkdir()
    (tmp_path / "output" / "title_odds_history.jsonl").write_text("\n".join([
        row("2026-12-20T11:30:00-08:00", 8, 73.3),               # Sunday, before Sunday's games
        row("2026-12-21T00:05:00-08:00", 9, 64.1),               # week 9's first run: week 8 is final
        row("2026-12-21T19:56:00-08:00", 8, 57.5),               # the weekly build, filed under the week it reports
        row("2026-12-23T07:52:00-08:00", 9, 47.0)]) + "\n", encoding="utf-8")
    start = datetime(2026, 12, 21, tzinfo=PT)
    assert gs._odds(tmp_path, "M", start)["change"]["title"] == pytest.approx(47.0 - 64.1)
    assert gs._odds(tmp_path, "M", start + timedelta(days=7))["change"]["title"] is None


# =============================================================================
# B14: the ramp's note; E1: who else is told to add him
# =============================================================================

def test_b14_the_note_stops_saying_limited_once_those_games_are_played():
    f = {D0 + timedelta(days=k): 0.9 for k in (0, 2)}
    r = rr.Ramp("A", D0 - timedelta(days=49), D0, 49, "logs", f, {D0 + timedelta(days=6): 0.2})
    say = lambda k: rr.note(r, D0 + timedelta(days=k))
    assert say(0) == say(2) == rr.note(r) == "Back from 7 weeks out: projected limited for his first 2 games"
    assert say(3) == say(6) == "Back from 7 weeks out: may sit a back-to-back through Sun 11-08"
    assert say(7) == ""
    assert rr.note(r, D0 - timedelta(days=5)) == rr.note(r)                      # not back yet


def _payload():
    mo = lambda add: {"add": add, "drop": "X"}
    e = lambda plan=(), options=(), packs=(): {"plan": [mo(a) for a in plan], "options": [mo(a) for a in options],
                                               "packages": {"by_k": {"2": [{"moves": [mo(a) for a in packs]}]}} if packs else None}
    mans = {m: dict(e(plan), move=None, also_wanted_by=[]) for m, plan in (("A", ["Star"]), ("B", []), ("C", []))}
    mans["A"]["move"] = mans["A"]["plan"][0]
    return {"managers": mans, "goals": {
        "goals": [{"key": "balanced", "chip": "Balanced", "public": True}, {"key": "next", "chip": "Wk 10", "public": True},
                  {"key": "week:13", "chip": "Wk 13", "public": False}],
        "balanced": {"A": e(options=["Star", "Nikola Joki\u0107"]), "B": e(), "C": e()},
        "managers": {"A": {}, "B": {"next": e(options=["Other", "Star"]), "week:13": e(options=["Hidden"])},
                     "C": {"next": e(packs=["Nikola Jokic", "Hidden"])}}}}


def test_e1_also_wanted_reads_every_shown_goal_and_option():
    p = _payload()
    al.mark_also_wanted(p)
    a, b, c = (p["goals"]["balanced"]["A"]["options"], p["goals"]["managers"]["B"]["next"]["options"],
               p["goals"]["managers"]["C"]["next"]["packages"]["by_k"]["2"][0]["moves"])
    assert [d["also_wanted_by"] for d in a] == [["B"], ["C"]]                    # another goal's 2nd option; another spelling
    assert [d["also_wanted_by"] for d in b] == [[], ["A"]]
    assert [d["also_wanted_by"] for d in c] == [["A"], []]                       # B's Wk 13 isn't shown to anyone
    assert p["managers"]["A"]["also_wanted_by"] == p["managers"]["A"]["move"]["also_wanted_by"] == ["B"]
    assert al.also_advised(p, "A", "Star") == [("B", ["Wk 10"])]


def test_e1_run_step_marks_after_the_goals():
    import inspect
    src = inspect.getsource(al.run_step)
    assert src.index('payload["goals"] = goals') < src.index("mark_also_wanted(payload)")
