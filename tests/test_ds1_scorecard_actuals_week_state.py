"""
tests/test_ds1_scorecard_actuals_week_state.py -- DS1
(claude/HANDOFF_DS1_SCORECARD_ACTUALS_AND_WEEK_STATE_2026-12-09.md).

  s.1 every frozen Advice pick's players are in the actuals' tracked extras
      (player_actuals.pick_names / pick_tracked / extras_set) for the pick's
      horizon plus a week, and while a pick's days are missing (catch-up);
      the scorecard then scores a pick whose free agent the hub no longer
      names (V4's made-up league, the real code paths end to end).
  s.2 the history row keeps the engine's stake scale (lbar), and the
      re-check uses dT_later / lbar when a row has it, the shown title odds
      when it doesn't, and says which.
  s.3 one week-state function (season_sim.in_progress_states) that
      run_season and advice_live.line_chain both call: a source pin, the
      fixture's pass reads exactly it, and on the real state (read-only) both
      callers get equal states.

No live Yahoo call: the sources are fakes. The real-state test skips without
the files.
"""

from __future__ import annotations

import copy
import json
import sys
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "scripts"))

from modules import advice_live as al                 # noqa: E402
from modules import advice_scorecard as sc            # noqa: E402
from modules import player_actuals as pa              # noqa: E402
from modules import season_sim as ss                  # noqa: E402

import test_v4_advice_scorecard as V4                 # noqa: E402  (the made-up league)


def _src(rel: str) -> str:
    """A module's text, read before anything parses it."""
    return (ROOT / rel).read_text(encoding="utf-8")


def _fn(text: str, name: str) -> str:
    """One top-level function's text, from its def to the next top-level def."""
    i = text.index(f"\ndef {name}(")
    j = text.find("\ndef ", i + 5)
    return text[i:j if j > 0 else None]


# =============================================================================
# s.1 the picks' players in the tracked extras
# =============================================================================

def _weeks():
    return {w: (a, b) for w, (a, b) in V4.WEEKS.items()}


def test_pick_players_are_every_frozen_picks_players_with_the_horizon_days():
    ents = {e["name"]: e for e in sc.pick_players(V4.history(), _weeks())}
    # the week-5 Monday row (00:05): Marcus top +Zed -Bo, backup +Yu -Bo; Tyler +Xi -Ty Player10;
    # the week-5 chat row (20:00): Marcus +Yu -Ed Forward, horizon 6-7 from 11-18
    assert set(ents) == {"Zed Free", "Bo Bench", "Yu Free", "Xi Free", "Ty Player10", "Ed Forward"}
    assert (ents["Zed Free"]["first_day"], ents["Zed Free"]["last_day"]) == ("2026-11-16", "2026-11-19")
    assert (ents["Ed Forward"]["first_day"], ents["Ed Forward"]["last_day"]) == ("2026-11-18", "2026-11-21")
    # Yu Free: the Monday backup (11-16..11-19) and the chat top (11-18..11-21): the widest span
    assert (ents["Yu Free"]["first_day"], ents["Yu Free"]["last_day"]) == ("2026-11-16", "2026-11-21")
    assert {(p[2], p[3], p[4]) for p in ents["Bo Bench"]["picks"]} == {("Marcus", "top", "drop"),
                                                                       ("Marcus", "backup", "drop")}
    # not the failed 00:02 row's, not the later 09:00 row's (Cy Guard), not the 11-17 chat row's
    assert "Cy Guard" not in ents
    # an IL move's IL player and follow-up drop are his players too
    h = [V4.hrow("2026-11-16T00:05:00-08:00", "monday", [5, 6], 5, "2026-11-16", V4.CLOSE5,
                  {"Marcus": (V4.mv("Zed Free", kind="il_add", to_il="Lo Hurt", followup="Al Point"), None)})]
    assert {e["name"] for e in sc.pick_players(h, _weeks())} == {"Zed Free", "Lo Hurt", "Al Point"}
    assert sc.pick_players([], _weeks()) == []


def test_a_pick_whose_horizon_is_not_in_the_schedule_raises():
    with pytest.raises(sc.ScorecardError, match="not in the schedule"):
        sc.pick_players(V4.history(), {5: V4.WEEKS[5], 6: V4.WEEKS[6]})       # the chat pick's week 7


def _ent(name, first, last):
    return {"name": name, "first_day": first, "last_day": last, "picks": []}


def test_tracked_for_the_horizon_plus_a_week_then_only_while_days_are_missing():
    e = _ent("Zed Free", "2026-11-16", "2026-11-19")
    full = {"players": {"7": {"name": "Zed Free", "days": {d: [0.0, 0] for d in
                                                           ("2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19")}}}}
    gap = copy.deepcopy(full)
    del gap["players"]["7"]["days"]["2026-11-17"]
    ids = {"Zed Free": 7}
    T = lambda blob, d: pa.pick_tracked([e], ids, blob, d)                        # noqa: E731
    assert T(full, date(2026, 11, 16)) == {"window": ["Zed Free"], "catch_up": []}   # frozen: tracked at once
    assert T(full, date(2026, 11, 26)) == {"window": ["Zed Free"], "catch_up": []}   # last day + 7
    assert pa.PICK_TRACK_DAYS == 7
    assert T(full, date(2026, 11, 27)) == {"window": [], "catch_up": []}              # after: not tracked
    assert T(gap, date(2026, 11, 27)) == {"window": [], "catch_up": ["Zed Free"]}     # a day missing: catch-up
    assert T(gap, date(2027, 2, 1)) == {"window": [], "catch_up": ["Zed Free"]}       # however late
    # days outside the horizon don't count (full has no 11-15 or 11-20 on: not a catch-up);
    # a name with no id can't be checked: his window only
    assert T(full, date(2026, 12, 30)) == {"window": [], "catch_up": []}
    assert pa.pick_tracked([e], {}, gap, date(2026, 11, 27)) == {"window": [], "catch_up": []}
    assert pa.pick_tracked([e], {}, gap, date(2026, 11, 20)) == {"window": ["Zed Free"], "catch_up": []}


def _zed_lines(w):
    """Yahoo's daily lines for Zed Free, from the made-up league's games: [points, games]."""
    pid = int(next(k for k, r in w["actuals"]["players"].items() if r["name"] == "Zed Free"))
    days = w["actuals"]["players"][str(pid)]["days"]
    return pid, {(pid, date.fromisoformat(d)): list(v) for d, v in days.items()}


def _base(tmp_path, w, zed_days, cap=20):
    """A base for the actuals step: the cap, the schedule, PLAYERLIST's ids,
    a hub payload that names none of the made-up league (the sample hub), the
    history, and a cache holding Zed Free only on `zed_days`."""
    import test_40b_fa_actuals as T40
    b = tmp_path / "base"
    for d in ("config", "data", "output"):
        (b / d).mkdir(parents=True, exist_ok=True)
    (b / "config" / "league_config.json").write_text(json.dumps({"actuals": {"extra_players_max": cap}}))
    (b / "config" / "SCHEDULE.json").write_text(json.dumps(w["data"].schedule))
    pl = w["data"].playerlist
    pd.DataFrame({"player_name": list(pl["player_name"]), "yahoo_id": list(pl["yahoo_id"])}).to_excel(
        b / "data" / "PLAYERLIST.xlsx", index=False)
    T40._write_payload(b, T40._payload())
    (b / "output" / "advice_history.jsonl").write_text("".join(json.dumps(r) + "\n" for r in V4.history()))
    pid, lines = _zed_lines(w)
    blob = pa.empty("2026-27", date(2026, 11, 16))
    blob["players"][str(pid)] = {"name": "Zed Free",
                                 "days": {d.isoformat(): v for (p, d), v in lines.items() if d.isoformat() in zed_days}}
    pa.write(b, blob, date(2026, 11, 21))
    return b, pid, lines


def _with_zed(w, cache_days: dict) -> dict:
    a = copy.deepcopy(w["actuals"])
    pid = next(k for k, r in a["players"].items() if r["name"] == "Zed Free")
    a["players"][pid]["days"] = dict(cache_days)
    a["players"][pid]["cat_days"] = {d: v for d, v in a["players"][pid]["cat_days"].items() if d in cache_days}
    return a


@pytest.mark.slow
def test_the_scorecard_scores_a_pick_whose_free_agent_the_hub_no_longer_names(tmp_path):
    """Marcus doesn't follow +Zed Free (so Zed stays a free agent, scored off
    Yahoo's daily line). The hub stopped naming Zed after 11-16: the cache has
    that day only, and the pick is "Not scored". The extras pass now tracks
    the pick's players; one night fetches Zed's missing days, and the pick
    scores exactly what it scores with every day cached."""
    import test_40b_fa_actuals as T40
    w = V4.world(followed=False)
    hist, mv = V4.history(), V4.moves(followed=False)
    full = sc.compute(ROOT, data=w["data"], actuals=w["actuals"], history=hist, moves=mv)
    want = V4.pick(full, 5, sc.MONDAY, "Marcus")
    assert want.real is not None and want.move["add"] == "Zed Free" and want.status != sc.FOLLOWED

    b, pid, lines = _base(tmp_path, w, {"2026-11-16"})
    gap = sc.compute(ROOT, data=w["data"], actuals=_with_zed(w, pa.load(b)["players"][str(pid)]["days"]),
                     history=hist, moves=mv)
    got = V4.pick(gap, 5, sc.MONDAY, "Marcus")
    assert got.real is None and "Zed Free: no daily line cached for 2026-11-17" in got.unscored

    # the hub's names don't include him (the sample hub), so before DS1 he was never asked for
    names, _g = pa.hub_names(b)
    assert "Zed Free" not in names
    assert "Zed Free" not in pa.extras_set(b, {}, picks=[], today=date(2026, 11, 21))["ids"]

    src = T40.FakeSource(lines)
    x = pa.update_extras(b, source=src, rostered={}, today=date(2026, 11, 21))
    assert "Zed Free" in x["picks"]["window"] and x["picks"]["catch_up"] == []
    asked = {d for d, pids in src.asked if pid in pids}
    assert asked == {date(2026, 11, d) for d in (17, 18, 19, 20)}           # only the missing finished days
    cached = pa.load(b)["players"][str(pid)]["days"]
    assert sorted(cached) == ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20"]
    after = sc.compute(ROOT, data=w["data"], actuals=_with_zed(w, cached), history=hist, moves=mv)
    p = V4.pick(after, 5, sc.MONDAY, "Marcus")
    assert p.unscored is None and p.real == want.real and p.trace == want.trace

    # a week after the horizon's last day (11-19 + 7 = 11-26) he is still tracked; after it, with
    # every day cached, he is not asked for again
    x = pa.update_extras(b, source=T40.FakeSource(lines), rostered={}, today=date(2026, 11, 26))
    assert "Zed Free" in pa.load(b)["extra_names"]
    src = T40.FakeSource(lines)
    x = pa.update_extras(b, source=src, rostered={}, today=date(2026, 11, 28))
    assert "Zed Free" not in x["picks"]["window"] + x["picks"]["catch_up"]
    assert "Zed Free" not in pa.load(b)["extra_names"]
    assert not [d for d, pids in src.asked if pid in pids]


def test_a_pick_from_before_ds1_catches_up_its_missing_days_from_the_past_lines(tmp_path):
    """Long after the window (V4's week-5 picks: Josh Hart, Kel'el Ware...),
    a pick whose days are missing is fetched once, every missing day, then
    dropped."""
    import test_40b_fa_actuals as T40
    w = V4.world(followed=False)
    b, pid, lines = _base(tmp_path, w, {"2026-11-16"})
    late = date(2026, 12, 20)                       # every pick's window is over (the last ends 11-28)
    src = T40.FakeSource(lines)                     # no line: [0, 0], a day with no game
    x = pa.update_extras(b, source=src, rostered={}, today=late)
    assert "Zed Free" in x["picks"]["catch_up"] and x["picks"]["window"] == []
    asked = {d for d, pids in src.asked if pid in pids}
    assert asked == {date(2026, 11, 17) + timedelta(days=k) for k in range(33)}   # 11-17 .. 12-19, once
    assert pa.load(b)["players"][str(pid)]["days"]["2026-11-17"] == lines[(pid, date(2026, 11, 17))]
    src = T40.FakeSource(lines)
    x = pa.update_extras(b, source=src, rostered={}, today=late + timedelta(days=1))
    assert "Zed Free" not in x["picks"]["catch_up"]
    assert not [d for d, pids in src.asked if pid in pids]


def test_a_rostered_pick_player_is_the_rostered_passs_and_the_picks_count_against_the_cap(tmp_path):
    w = V4.world(followed=False)
    b, pid, _lines = _base(tmp_path, w, {"2026-11-16"})
    today = date(2026, 11, 21)
    ex = pa.extras_set(b, {"Zed Free": pid}, today=today)
    assert "Zed Free" not in ex["ids"] and "Zed Free" not in ex["picks"]["window"]
    ex = pa.extras_set(b, {}, today=today)
    assert set(ex["picks"]["window"]) == {"Zed Free", "Bo Bench", "Yu Free", "Xi Free", "Ty Player10", "Ed Forward"}
    assert not set(ex["no_id"]) & set(ex["picks"]["window"])
    assert list(ex["ids"])[-6:] == ex["picks"]["window"]                  # after the hub's names
    b2, _p, _l = _base(tmp_path / "small", w, {"2026-11-16"}, cap=5)
    with pytest.raises(pa.ActualsError, match="the Advice picks add 6"):
        pa.extras_set(b2, {}, today=today)


def test_no_history_no_picks_and_the_extras_are_as_before(tmp_path):
    w = V4.world(followed=False)
    b, _pid, _l = _base(tmp_path, w, {"2026-11-16"})
    (b / "output" / "advice_history.jsonl").unlink()
    assert pa.pick_names(b) == []
    ex = pa.extras_set(b, {}, today=date(2026, 11, 21))
    assert ex["picks"] == {"window": [], "catch_up": []}


def test_the_desk_script_says_who_the_picks_added():
    import fetch_player_actuals as fpa
    x = {"from": "t", "players": 3, "cap": 9, "no_id": [], "backfilled": [], "missing_days": {},
         "picks": {"window": ["A", "B"], "catch_up": ["C"]}}
    assert any("Advice picks' players added (DS1): 2 in their pick's window, 1 catching up" in l and "C" in l
               for l in fpa._extras_lines(x))


# =============================================================================
# s.2 lbar in the history row, and the re-check
# =============================================================================

def _priced(lbar=0.37, dT_later=0.0123):
    from modules import advice_v2 as av
    return av.Priced(move=av.Move("Marcus", "add_drop", "Zed Free", "Bo Bench"), dwp=(0.03, 0.01),
                     wp_base=(0.5, 0.5), dpts=(10.0, 5.0), dstarts=(1.0, 0.0), dT_horizon=0.002,
                     dT_later=dT_later, dpts_later=12.0, lbar=lbar)


def test_the_move_dict_and_the_history_row_keep_the_engines_lbar_exactly():
    p = _priced(lbar=0.123456789012345)
    d = al._move_dict(p, 0.04, None, SimpleNamespace(weeks=(8, 9)), None)
    assert d["lbar"] == p.lbar                                # unrounded: the engine's own number
    t = al._hist_move(d)
    assert t["lbar"] == p.lbar
    assert "lbar" not in al._hist_move({k: v for k, v in d.items() if k != "lbar"})   # an old move: no key
    json.dumps(t)
    # the scorecard's pick carries it, and a row from before DS1 carries None
    assert sc._clean_move(t)["lbar"] == p.lbar and sc._clean_move(V4.mv("X"))["lbar"] is None


def test_the_recheck_uses_lbar_when_the_row_has_it_else_the_title_odds_and_says_which():
    import advice_recheck as ar
    from modules import advice_v2 as av
    p = _priced(lbar=0.2, dT_later=0.05)
    row = dict(al._hist_move(al._move_dict(p, 0.0, None, SimpleNamespace(weeks=(8, 9)), None)), real=1.0)
    assert ar.term_source(row) == "lbar" and ar.title_term(row) == (pytest.approx(0.25), "lbar")
    # the engine's own later term: Weighting("wins", lam).score == dwp1 + dwp2 + lam x dT_later / lbar
    for lam in ar.LAMBDAS:
        assert ar.score(row, lam) == pytest.approx(av.Weighting("t", "wins", 1, 1, lam).score(p), abs=2e-6)
    old = {k: v for k, v in row.items() if k != "lbar"}
    assert ar.term_source(old) == "title_odds" and ar.title_term(old) == (old["title_odds"], "title_odds")
    zero = dict(row, lbar=0.0)                                # nothing at stake: the engine's term is 0
    assert ar.title_term(zero) == (0.0, "lbar")
    # one event where the two terms disagree: the title odds favour the backup, lbar the top
    top = {"week": 8, "kind": "monday", "manager": "M", "role": "top", "dwp": [0.03, 0.0], "title_odds": 0.0,
           "dT_later": 0.04, "lbar": 0.2, "real": 5.0}
    bak = {"week": 8, "kind": "monday", "manager": "M", "role": "backup", "dwp": [0.03, 0.0], "title_odds": 0.05,
           "dT_later": 0.0, "lbar": 0.2, "real": 9.0}
    rep = ar.report([top, bak])
    assert rep["terms"] == {"lbar": 2, "title_odds": 0} and rep["by_lambda"][0.5]["differs"] == 0
    rep = ar.report([{k: v for k, v in r.items() if k != "lbar"} for r in (top, bak)])
    assert rep["terms"] == {"lbar": 0, "title_odds": 2} and rep["by_lambda"][0.5]["differs"] == 1


def test_the_scorecards_recheck_rows_carry_lbar():
    h = V4.history()
    h[2]["managers"]["Marcus"]["top"] = dict(h[2]["managers"]["Marcus"]["top"], lbar=0.3)
    c, _w = V4.card(hist=h)
    rows = {(r["manager"], r["role"], r["week"], r["kind"]): r for r in sc.recheck_rows(c)}
    assert rows[("Marcus", "top", 5, sc.MONDAY)]["lbar"] == 0.3
    assert rows[("Marcus", "backup", 5, sc.MONDAY)]["lbar"] is None


# =============================================================================
# s.3 one week-state function
# =============================================================================

def test_the_week_state_loop_lives_once_in_season_sim():
    s = _src("modules/season_sim.py")
    a = _src("modules/advice_live.py")
    one = _fn(s, "in_progress_states")
    assert "as_of = _as_of_for(data, w)" in one and "week_rosters(plan, team_projections, w)" in one
    assert "week_state(data, w, as_of, tp_w)" in one
    run = _fn(s, "run_season")
    assert "states = in_progress_states(data, plan, team_projections, pending + post_pending)" in run      # FX3: a bracket or Cup week too
    for gone in ("_as_of_for(", "week_rosters(", "week_state(data"):
        assert gone not in run, gone
    lc = _fn(a, "line_chain")
    assert "ss.in_progress_states(data, run, tps," in lc
    for gone in ("_as_of_for(", "week_rosters(", "week_state(", "from .week_state import", "from .roster_plan import"):
        assert gone not in lc, gone
    # the loop's lines appear once in the engine's two files
    assert (s + a).count("week_rosters(plan, team_projections, w)") == 1
    assert (s + a).count("week_rosters(run, tps, w)") == 0


@pytest.mark.slow
def test_run_season_reads_the_one_function_and_its_states_are_the_old_loops(monkeypatch):
    """The fixture's mid-week pass (test_tag_chain's): run_season's chain is
    built from in_progress_states' states, and those states equal the four
    lines the pass ran before DS1 (written out here as the reference)."""
    import test_tag_chain as TC
    from modules.roster_plan import week_rosters
    from modules import week_state as wsm
    data, teams, w, d0, as_of, seen = TC._midweek(monkeypatch)
    got, passed = [], []
    real_ips, real_tc = ss.in_progress_states, ss._tag_chain

    def ips(*a, **k):
        out = real_ips(*a, **k)
        got.append((a, out))
        return out

    def tc(states, *a, **k):
        passed.append(states)
        return real_tc(states, *a, **k)
    monkeypatch.setattr(ss, "in_progress_states", ips)
    monkeypatch.setattr(ss, "_tag_chain", tc)
    tags = {"Nick3": "O", "Hayden5": "Q"}
    ss.run_season(data, num_simulations=20, seed=11, team_projections=teams, injury_statuses=tags,
                  through="regular", tag_anchors=lambda week: {"Nick3": ("O", as_of), "Hayden5": ("Q", d0)})
    (args, states), = got
    assert passed == [states] and list(args[3]) == [w]
    plan = args[1]
    ref = {}
    for wk in [w]:                                            # the loop as run_season had it before DS1
        a_ = ss._as_of_for(data, wk)
        tp_w, mask_w = week_rosters(plan, teams, wk)
        ref[wk] = (a_, tp_w, mask_w, wsm.week_state(data, wk, a_, tp_w))
    assert set(ref) == set(states)
    for wk in ref:
        assert ref[wk][0] == states[wk][0] and ref[wk][2] == states[wk][2]
        assert {m: sorted(t.players) for m, t in ref[wk][1].items()} == \
            {m: sorted(t.players) for m, t in states[wk][1].items()}
        assert ref[wk][3] == states[wk][3]
    assert seen["tag_chain"].anchors == {"Nick3": as_of, "Hayden5": d0}


REAL = pytest.mark.skipif(not all((ROOT / p).is_file() for p in (
    "data/LINEUPS.xlsx", "data/PLAYERLOG.xlsx", "data/PLAYERLIST.xlsx", "config/RECORDS.json",
    "data/IL_SLOTS.json", "output/tag_records.jsonl")), reason="no real state here")


@REAL
@pytest.mark.slow
@pytest.mark.real
def test_real_line_chain_and_run_season_get_equal_states_from_the_one_function(monkeypatch):
    """Read-only. Both callers ask in_progress_states for the same weeks and
    get equal states; line_chain's chain is the pass's (TA1's real test is the
    chain-level pin)."""
    from modules import roster_plan, tag_records, title_odds_run as tor
    from modules.data_loader import load_all_data
    from modules.projections import load_all_team_projections
    data = load_all_data(ROOT, current_week=None)
    row = tag_records.latest(ROOT)
    tags = tag_records.as_tags(row)
    tps = load_all_team_projections(data)
    run = roster_plan.for_run(data, tps, tags)
    calls = []
    real_ips = ss.in_progress_states

    def ips(*a, **k):
        out = real_ips(*a, **k)
        calls.append((list(a[3]), out))
        return out
    monkeypatch.setattr(ss, "in_progress_states", ips)
    chain, meta = al.line_chain(ROOT, data, tps, run, tags, date.fromisoformat(row["league_day"]))

    class Enough(Exception):
        pass

    def stop(*a, **k):
        raise Enough()
    monkeypatch.setattr(ss, "week_score_matrices", stop)
    try:              # a line record that lags the tags: the pass refuses, after reading the states
        tor.run_pass(data, seed=1, sims=8, statuses=tags, through="regular", tag_anchors=tor.line_anchors(ROOT))
    except (Enough, ss.TagAnchorsMissing):
        pass
    assert len(calls) == 2
    (wa, sa), (wb, sb_) = calls
    assert wa == wb
    for w in wa:
        assert sa[w][0] == sb_[w][0] and sa[w][2] == sb_[w][2]
        assert {m: sorted(t.players) for m, t in sa[w][1].items()} == {m: sorted(t.players) for m, t in sb_[w][1].items()}
        assert sa[w][3] == sb_[w][3]
