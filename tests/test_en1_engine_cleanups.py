"""EN1 (claude/HANDOFF_EN1_ENGINE_CLEANUPS_2026-12-17.md): three clean-ups that change no number.

  1. H53 F1: the roster plan cached by its real inputs (roster_plan.WindowMemo) and the daily fill
     remembered by position sets (marginal_value._seat). The bar is IDENTICAL, so every test here
     compares with ==, never approx.
  2. The quarterfinal teams' last game on its real days (nba_schedule.knockout_standins), on a
     made-up NBA Cup; this season's schedule is untouched.
  3. The afternoon run's refetch while stand-ins exist (nightly.step_schedule).
(H53 F2, the advice step's seconds: tests/test_40b_fa_actuals.py. TA1 decision 3, the one week-state
function: tests/test_ds1_scorecard_actuals_week_state.py.)
"""
import copy
import json
import random
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import test_nba_schedule as TNS                                # noqa: E402
import test_roster_plan as TRP                                 # noqa: E402
from modules import advice_v2 as av                            # noqa: E402
from modules import lineup_fill                                # noqa: E402
from modules import marginal_value as mv                       # noqa: E402
from modules import nba_schedule as ns                         # noqa: E402
from modules import nightly                                    # noqa: E402
from modules import roster_plan as rp                          # noqa: E402
from modules.data_loader import MANAGERS, PlayerIndex, _LEAGUE_CONFIG, load_nba_schedule      # noqa: E402

LA = ZoneInfo("America/Los_Angeles")


# =============================================================================
# 1a. the roster plan's windows, reused
# =============================================================================

def league():
    """A league where windows do things: Nick's star out weeks 3-5 and a
    mid-week returner, Hayden's IL player back at week 4, Garrett two short."""
    players, rosters = TRP._league(fa=20)
    players["Nick_0"] = TRP._p("Nick_0", 40.0, out=[3, 4], ret="2026-11-17")        # a Tuesday, week 5
    players["Nick_3"] = TRP._p("Nick_3", 37.0, out=[3, 4, 5], ret="2026-11-23")
    players["Hayden_1"] = TRP._p("Hayden_1", 39.0, out=[3], ret="2026-11-09")
    players["Benton_2"] = TRP._p("Benton_2", 38.0, out=[6, 7], ret="2026-12-14")
    for n in rosters["Garrett"][13:]:
        del players[n]
    rosters["Garrett"] = rosters["Garrett"][:13]
    rosters["Hayden"] = rosters["Hayden"] + ["Hayden_il"]
    players["Hayden_il"] = TRP._p("Hayden_il", 33.0, out=[3], ret="2026-11-09")
    tags = {n: "HEALTHY" for n in players}
    return dict(start_week=2, il_slots={"Hayden": ["Hayden_il"]}, rosters=rosters, windows=TRP.WINDOWS,
                players=PlayerIndex(players), statuses=tags, rules=TRP.RULES, standin_gp=TRP.GP,
                order=list(MANAGERS), drops=TRP.activation_ctx(players))


def moves(rng, args):
    """Random known moves: an add for a drop, for one or two managers, at one or two windows."""
    known, fas = {}, [f"FA_{i}" for i in range(20)]
    rng.shuffle(fas)
    for m in rng.sample(sorted(MANAGERS), rng.choice((1, 1, 2))):
        for w in sorted(rng.sample([2, 3, 4, 5, 6], rng.choice((1, 2)))):
            known.setdefault(w, {})[m] = {"il_place": [], "il_activate": [], "add": [fas.pop()],
                                          "drop": [f"{m}_{rng.choice((8, 9, 10))}"] if w < 5 else []}
            if w >= 5:
                known[w][m] = {"il_hold": []}
    return known


def outcome(args, **kw):
    """The plan, or the refusal a move earns (a player dropped twice)."""
    try:
        return rp.build(**args, **kw)
    except ValueError as e:
        return str(e)


def test_a_plan_is_the_same_with_the_memo_as_without_it():
    args, memo, rng = league(), rp.WindowMemo(), random.Random(7)
    base = rp.build(**args)
    assert rp.build(**args, memo=memo) == base
    played = memo.misses
    assert rp.build(**args, memo=memo) == base and memo.misses == played          # every window reused
    plans = 0
    for _ in range(80):
        known = moves(rng, args)
        want = outcome(args, known=copy.deepcopy(known))
        assert outcome(args, known=known, memo=memo) == want
        plans += isinstance(want, dict)
    assert plans >= 40 and memo.hits > 2 * memo.misses
    assert rp.build(**args, memo=memo) == base                       # and nothing stored was changed


def test_another_teams_move_reaches_a_window_through_the_replacement_level():
    """Hayden took the 4th-best free agent before the window: the level falls, and Garrett's open-spot
    stand-ins with it.
    Garrett's own inputs are the same, so a memo keyed on his roster alone would be wrong here."""
    args, memo = league(), rp.WindowMemo()
    base = rp.build(**args, memo=memo)
    known = {2: {"Hayden": {"il_place": [], "il_activate": [], "add": ["FA_3"], "drop": ["Hayden_14"]}}}
    got = rp.build(**args, known=known, memo=memo)
    assert got == rp.build(**args, known=known)
    assert base[3]["Garrett"]["added"] == ["Replacement for open spot 1, Garrett (27.0)",
                                           "Replacement for open spot 2, Garrett (27.0)"]
    assert got[3]["Garrett"]["added"] == ["Replacement for open spot 1, Garrett (26.0)",
                                          "Replacement for open spot 2, Garrett (26.0)"]


def test_a_change_to_a_plan_never_reaches_the_memo_or_another_plan():
    args, memo = league(), rp.WindowMemo()
    a = rp.build(**args, memo=memo)
    want = copy.deepcopy(a)
    for wk in a.values():
        for v in wk.values():
            v["active"].append("nobody")
            v["standins"].clear()
            for d in v.get("activation_detail") or []:
                d["loss"] = -1
    assert rp.build(**args, memo=memo) == want


@pytest.mark.parametrize("change", [
    {"rules": {**TRP.RULES, "replacement_rank": 6}}, {"no_standins": frozenset({"Garrett"})},
    {"standin_gp": 50.0}, {"rules": {**TRP.RULES, "add_budget": 1}},
    {"open_day": date(2026, 10, 26), "start_adds_used": {"Garrett": 2}}])
def test_a_plan_on_other_arguments_never_reads_these_windows(change):
    args, memo = league(), rp.WindowMemo()
    rp.build(**args, memo=memo)
    other = {**args, **change}
    assert rp.build(**other, memo=memo) == rp.build(**other) != rp.build(**args)


def test_a_held_window_and_a_refused_one_are_never_stored():
    args, memo = league(), rp.WindowMemo()
    hold = {4: {"Hayden": {"il_hold": ["Hayden_il"], "add": ["FA_9"], "drop": ["Hayden_14"],
                           "il_place": [], "il_activate": []}}}
    want = rp.build(**args, known=copy.deepcopy(hold))
    assert want[4]["Hayden"]["blocks"] is True and "FA_9" in want[5]["Hayden"]["active"]     # rule 16: carried
    for _ in range(3):
        assert rp.build(**args, known=copy.deepcopy(hold), memo=memo) == want
    table, = memo._tables.values()
    assert not any(k[0] == 4 and k[1] == "Hayden" and "il_hold" in k[8] for k in table._windows)
    bad = {3: {"Nick": {"il_place": [], "il_activate": [], "add": ["FA_1"], "drop": ["Nobody At All"]}}}
    for _ in range(2):
        with pytest.raises(ValueError, match="who is not on his roster"):
            rp.build(**args, known=bad, memo=memo)


def test_a_run_and_every_spec_made_from_its_plan_share_one_memo():
    """advice_goals.claim_inputs and gm_trade_choice.after_inputs make specs from {**spec.args, ...}."""
    args = league()
    spec = av.PlanSpec({**args, "known": {}})
    memo = spec.args["memo"]
    spec.plan()
    known = {3: {"Nick": {"il_place": [], "il_activate": [], "add": ["FA_5"], "drop": ["Nick_14"]}}}
    other = av.PlanSpec({**spec.args, "known": known})
    assert other.args["memo"] is memo and other.plan() == rp.build(**args, known=known) and memo.hits > 0
    assert "memo" not in args                                  # the caller's arguments are not touched
    src = (ROOT / "modules" / "roster_plan.py").read_text(encoding="utf-8")
    assert "start_adds_used=used, memo=WindowMemo())" in src   # for_run's own build fills it first


# =============================================================================
# 1b. the daily fill, remembered by position sets
# =============================================================================

POS = [frozenset(x) for x in (("PG",), ("SG",), ("SF",), ("PF",), ("C",), ("PG", "SG"), ("SG", "SF"),
                              ("SF", "PF"), ("PF", "C"), ("PG", "SG", "SF"), ("SF", "PF", "C"), ())]


def walk(players):
    """_day_totals' fill: best first, each offered to the lineup so far."""
    lineup, started = mv._NOBODY, []
    for name, pos, _f in sorted(players, key=lambda p: -p[2]):
        then = lineup.next[pos] if pos in lineup.next else mv._seat(lineup, pos)
        if then is not None:
            lineup = then
            started.append(name)
    return started


def test_the_remembered_fill_is_exact_fills_on_random_lineups():
    rng = random.Random(17)
    for _ in range(4000):
        pool = rng.sample(POS, rng.randint(2, len(POS)))             # crowded shapes too, so some are benched
        players = [(f"p{i}", rng.choice(pool), float(rng.choice((20, 25, 25, 30, 41.5)) + rng.random() * rng.choice((0, 1))))
                   for i in range(rng.randint(0, 16))]
        assert walk(players) == lineup_fill.exact_fill(players)[0]


def test_a_days_totals_are_exact_fills_sum_to_the_last_digit(monkeypatch):
    """_day_totals against the old way, written out: each simulation's lineup filled by exact_fill, the
    started projections summed in its order."""
    rng = random.Random(3)
    ps = {f"p{i:02d}": mv.MVPlayer(f"p{i:02d}", "BOS", rng.choice(POS[:11]), round(rng.uniform(15, 50), 3), 70.0)
          for i in range(14)}
    plays = {n: np.random.default_rng(i).random(60) < 0.8 for i, n in enumerate(ps)}
    monkeypatch.setattr(mv, "_draws", lambda ctx, p, d, w: plays[p.name])
    ctx = SimpleNamespace(days=[(date(2026, 11, 2), 3, frozenset({"BOS"}))], sims=60, _day={},
                          player=lambda n: ps[n])
    pts, starts = mv._day_totals(ctx, 0, tuple(ps))
    for i in range(60):
        on = [n for n in ps if plays[n][i]]
        got = lineup_fill.exact_fill([(n, ps[n].positions, ps[n].fppg) for n in on])[0]
        assert pts[i] == sum(ps[n].fppg for n in got) and starts[i] == len(got)


def test_exact_fill_is_still_the_one_fill():
    import inspect
    assert "exact_fill(" in inspect.getsource(mv._seat)
    src = (ROOT / "modules" / "marginal_value.py").read_text(encoding="utf-8")
    assert "def augment" not in src and src.count("exact_fill(") >= 1


# =============================================================================
# 2. the quarterfinal teams' last game, on a made-up NBA Cup
# =============================================================================

TEAMS = [f"T{i:02d}" for i in range(16)]
QF = [("2026-12-04", "T00", "T01"), ("2026-12-04", "T02", "T03"),          # (day, home, away)
      ("2026-12-05", "T04", "T05"), ("2026-12-05", "T06", "T07")]


@pytest.fixture
def cup(monkeypatch):
    """16 made-up teams, 3 games each before the knockouts, the quarterfinals posted, and the eight
    others' last two games posted (12-07 and 12-09): the eight quarterfinal teams owe one game."""
    monkeypatch.setattr(ns, "_teams", lambda: list(TEAMS))
    games = []
    for k, d in enumerate(("2026-11-02", "2026-11-04", "2026-11-06")):
        games += [{"date": f"{d}T00:00:00Z", "home": TEAMS[i], "away": TEAMS[(i + 1 + 2 * k) % 16]}
                  for i in range(0, 16, 2)]
    games += [{"date": f"{d}T00:00:00Z", "home": h, "away": a} for d, h, a in QF]
    games += [{"date": f"{d}T00:00:00Z", "home": h, "away": a}
              for d, h, a in (("2026-12-07", "T08", "T09"), ("2026-12-07", "T10", "T11"),
                              ("2026-12-07", "T12", "T13"), ("2026-12-07", "T14", "T15"),
                              ("2026-12-09", "T08", "T10"), ("2026-12-09", "T09", "T11"),
                              ("2026-12-09", "T12", "T14"), ("2026-12-09", "T13", "T15"),
                              ("2026-12-31", "ASG", "ASH"))]
    return {"games": games}


def window(knockout, g=5):
    w = {"from": "2026-12-04", "to": "2026-12-10", "cup_final": "2026-12-11", "games_per_team": g,
         "source": "made up", "knockout": knockout}
    return ns.window_config({"season": {ns.WINDOW_KEY: w}})


def days(odds=None, **kw):
    return {"quarterfinals": ["2026-12-04", "2026-12-05"], "semifinals": ["2026-12-08"],
            "losers": ["2026-12-10"], "odds": odds or {}, **kw}


def by_team(standins):
    return {t: g["date"][5:10] for g in standins for t in (g["home"], g["away"])}


BEFORE = date(2026, 12, 1)


def test_each_quarterfinal_sends_one_team_to_the_semifinals_day_and_one_to_the_losers(cup):
    st = ns.make_standins(cup, window(days({"T00": 0.7, "T03": 0.55, "T04": 0.4, "T05": 0.6})), BEFORE)
    assert len(st) == 4 and all(g["tbd"] for g in st)
    # T00 and T03 by their odds, T05 by his (and T04's), T06 the host with no odds given
    assert by_team(st) == {"T00": "12-08", "T03": "12-08", "T05": "12-08", "T06": "12-08",
                           "T01": "12-10", "T02": "12-10", "T04": "12-10", "T07": "12-10"}
    sched = ns.with_standins(cup, window(days()), BEFORE)
    assert set(ns.team_counts(sched["games"]).values()) == {5}                  # exactly the game owed
    assert sched["unscheduled"]["placed"] == "knockout days" and sched["unscheduled"]["games"] == 4
    assert not any(g["date"].startswith("2026-12-11") for g in st)              # the final never counts


def test_every_bracket_the_odds_allow_puts_one_of_each_pair_on_each_day(cup):
    """All 16 ways four quarterfinals can go."""
    for k in range(16):
        odds = {}
        for i, (_d, h, a) in enumerate(QF):
            odds[h] = 0.8 if k >> i & 1 else 0.2
        got = by_team(ns.make_standins(cup, window(days(odds)), BEFORE))
        for i, (_d, h, a) in enumerate(QF):
            assert (got[h], got[a]) == (("12-08", "12-10") if k >> i & 1 else ("12-10", "12-08"))


def test_without_the_block_they_are_spread_over_days_nobody_can_play(cup):
    """The 12-06 lesson, as a fact about the old builder: the same owed games, on the wrong days."""
    sched = ns.with_standins(cup, window(None), BEFORE)
    assert sched["unscheduled"]["placed"] == "spread"
    assert not set(by_team([g for g in sched["games"] if g.get("tbd")]).values()) <= {"12-08", "12-10"}


def test_two_semifinal_days_take_one_game_each_and_a_past_day_takes_none(cup):
    two = window(days(semifinals=["2026-12-08", "2026-12-09"], losers=["2026-12-07", "2026-12-10"]))
    st = ns.make_standins(cup, two, BEFORE)
    assert sorted(g["date"][5:10] for g in st) == ["12-07", "12-08", "12-09", "12-10"]
    st = ns.make_standins(cup, two, date(2026, 12, 9))                          # 12-07 and 12-08 are past
    assert sorted(g["date"][5:10] for g in st) == ["12-09", "12-09", "12-10", "12-10"]


def test_the_even_spread_still_runs_whenever_the_shape_is_not_there(cup):
    w = window(days())
    # before the quarterfinals are posted, every one of those teams owes two
    early = {"games": [g for g in cup["games"] if g["date"][:10] not in ("2026-12-04", "2026-12-05")]}
    assert ns.with_standins(early, w, BEFORE)["unscheduled"]["placed"] == "spread"
    assert ns.make_standins(early, w, BEFORE) == ns.make_standins(early, dict(w, knockout=None), BEFORE)
    # a team outside them owes one too
    short = {"games": [g for g in cup["games"] if (g["home"], g["away"]) != ("T08", "T09")]}
    assert ns.make_standins(short, w, BEFORE) == ns.make_standins(short, dict(w, knockout=None), BEFORE)
    # the semifinals are posted, the losers' games are not: no quarterfinal has both teams owing, so the
    # losers are spread over the days left
    posted = {"games": cup["games"] + [{"date": "2026-12-08T00:00:00Z", "home": "T00", "away": "T02"},
                                       {"date": "2026-12-08T00:00:00Z", "home": "T04", "away": "T06"}]}
    st = ns.make_standins(posted, w, date(2026, 12, 6))
    assert {t for g in st for t in (g["home"], g["away"])} == {"T01", "T03", "T05", "T07"}


def test_the_stand_ins_are_the_same_whatever_order_the_schedule_is_in(cup):
    w = window(days({"T02": 0.5}))
    assert ns.make_standins({"games": cup["games"][::-1]}, w, BEFORE) == ns.make_standins(cup, w, BEFORE)


@pytest.mark.parametrize("bad, why", [
    (days(semifinals=[]), "semifinals must list its days"), (days(losers=["12/10"]), "not dates"),
    (days(semifinals=["2026-12-05"]), "quarterfinals come before"),
    (days(losers=["2026-12-12"]), "inside the window"), (days(odds={"T00": 60}), "between 0 and 1"),
    (days(odds={"XXX": 0.5}), "not an NBA team"), (dict(days(), odds=None), "odds must be an object"),
    ("x", "must be an object or null")])
def test_the_block_is_checked_and_never_defaulted(cup, bad, why):
    with pytest.raises(ns.StandInError, match=why):
        window(bad)


def test_a_missing_block_and_odds_that_disagree_raise(cup):
    with pytest.raises(ns.StandInError, match="don't add to 1"):
        ns.make_standins(cup, window(days({"T00": 0.7, "T01": 0.4})), BEFORE)
    cfg = copy.deepcopy(_LEAGUE_CONFIG)
    del cfg["season"][ns.WINDOW_KEY]["knockout"]
    with pytest.raises(ns.StandInError, match="knockout is missing"):
        ns.window_config(cfg)
    w = {"from": "2026-12-04", "to": "2026-12-11", "cup_final": "2026-12-11", "games_per_team": 5, "source": "x",
         "knockout": days(losers=["2026-12-11"])}
    with pytest.raises(ns.StandInError, match="final's day"):
        ns.window_config({"season": {ns.WINDOW_KEY: w}})


def test_this_seasons_schedule_is_exactly_the_stored_one():
    """2026-27 has no game left to stand in for once it is refetched: nothing is added, whatever the block."""
    path = ns.schedule_path(ROOT)
    raw = ns.read_raw(path)
    if ns.owed(raw, ns.window_config()):
        pytest.skip("the schedule on disk still owes games (no refetched copy here)")
    assert _LEAGUE_CONFIG["season"][ns.WINDOW_KEY]["knockout"] is None
    got = load_nba_schedule(path, today=date(2026, 12, 17))
    assert got["games"] == raw["games"] and ns.info(got) is None


# =============================================================================
# 3. the afternoon run's refetch, while stand-ins exist
# =============================================================================

def afternoon(base, now, monkeypatch, fetch):
    import fetch_nba_schedule as fns
    monkeypatch.setattr(fns, "fetch_trimmed", lambda *a, **k: fetch())
    run = nightly.Run(base, "afternoon", now=now, echo=lambda *a: None)
    row = run.execute({n: (lambda n=n: n) for n in nightly.STEPS["afternoon"] if n != "schedule"})
    return row, next(s["detail"] for s in row["steps"] if s["step"] == "schedule"), run


def test_the_afternoon_run_refetches_once_while_stand_ins_exist(tmp_path, monkeypatch):
    base, calls = TNS.night_base(tmp_path), []
    if not ns.owed(ns.read_raw(TNS.ENGINE), ns.window_config()):
        pytest.skip("the engine's schedule already has every game")
    posted = [{k: v for k, v in s.items() if k != "tbd"} | {"tip_utc": f"{s['date'][:10]}T01:00:00Z"}
              for s in ns.make_standins({"games": TNS.real_games()}, ns.window_config(), date(2026, 11, 5))]

    def same():
        calls.append(1)
        return {"games": TNS.real_games()}, "bbref"

    def new():
        calls.append(1)
        return {"games": TNS.real_games() + posted}, "bbref"
    # the night before: the nightly's own refetch does not count against the afternoon's
    TNS.run_step(base, datetime(2026, 12, 6, 0, 5, tzinfo=LA), monkeypatch, same)
    assert len(calls) == 1
    row, detail, run = afternoon(base, datetime(2026, 12, 6, 11, 30, tzinfo=LA), monkeypatch, new)
    assert row["exit"] == 0 and len(calls) == 2 and "no stand-ins: every team at its full schedule" in detail
    assert row["schedule"]["refetch"]["outcome"] == "updated" and row["schedule"]["flags"] == []
    assert ns.refetched_path(base).is_file()
    # its line's cause says so
    monkeypatch.setattr(nightly, "afternoon_cause", lambda *a: "afternoon check: no change")
    run.ctx["tags"] = {}
    assert run.step_changes() == "NBA schedule update: 30 games posted"
    monkeypatch.setattr(nightly, "afternoon_cause", lambda *a: "tag update: A B O\u2192healthy")
    assert run.step_changes() == "tag update: A B O\u2192healthy; NBA schedule update: 30 games posted"
    # every game is posted: a no-op from here on, and the run record says nothing
    row, detail, _ = afternoon(base, datetime(2026, 12, 8, 15, 30, tzinfo=LA), monkeypatch, new)
    assert detail == "no stand-ins: nothing to refetch" and len(calls) == 2 and "schedule" not in row


def test_it_never_fetches_twice_an_afternoon_nor_on_a_window_monday(tmp_path, monkeypatch):
    base, calls = TNS.night_base(tmp_path), []
    if not ns.owed(ns.read_raw(TNS.ENGINE), ns.window_config()):
        pytest.skip("the engine's schedule already has every game")

    def down():
        calls.append(1)
        raise RuntimeError("HTTP 429")
    at = lambda d, h: datetime(2026, *d, h, 30, tzinfo=LA)                              # noqa: E731
    row, detail, run = afternoon(base, at((11, 29), 11), monkeypatch, down)
    assert row["exit"] == 0 and "refetch failed" in detail and len(calls) == 1          # kept, never fails the run
    run.ctx["tags"] = {}
    monkeypatch.setattr(nightly, "afternoon_cause", lambda *a: "afternoon check: no change")
    assert run.step_changes() == "afternoon check: no change"
    _row, detail, _ = afternoon(base, at((11, 29), 15), monkeypatch, down)
    assert "refetch skipped: already tried today" in detail and len(calls) == 1
    _row, detail, _ = afternoon(base, at((11, 30), 15), monkeypatch, down)              # week 7's window
    assert detail == "a window day: the schedule stays as the nightly run fetched it" and len(calls) == 1
    rg = nightly.run_guard()
    assert rg.afternoon_plan(ROOT, date(2026, 11, 30), LA, base)["firing"] is None      # and the guard runs none


def test_only_the_nightly_flags_stand_ins_at_their_window(tmp_path, monkeypatch):
    base = TNS.night_base(tmp_path)
    if not ns.owed(ns.read_raw(TNS.ENGINE), ns.window_config()):
        pytest.skip("the engine's schedule already has every game")

    def down():
        raise RuntimeError("down")
    row = TNS.run_step(base, datetime(2026, 12, 2, 0, 5, tzinfo=LA), monkeypatch, down)
    assert len(row["schedule"]["flags"]) == 1
    row, _detail, _ = afternoon(base, datetime(2026, 12, 2, 15, 30, tzinfo=LA), monkeypatch, down)
    assert row["schedule"]["standins"] == 30 and row["schedule"]["flags"] == []


