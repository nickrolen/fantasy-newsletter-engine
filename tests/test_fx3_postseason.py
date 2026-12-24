"""FX3 (12-23, bug hunt A2, A3, C17, C21): weeks 16-23.

A week is final only when its last day is in the logs; one in progress is
banked and finished by simulation, like a regular-season week; one that is
over and can't be read stops the run. Who plays whom comes from the seeds,
through the bracket's own functions, for every reader of the schedule.

The league is made up: the real season's dates, made-up players, games and
points.
"""
import json
import random
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from modules import roster_plan, season_outcomes as so, season_sim as ss
from modules import simulator_cup_odds as co, simulator_playoff_odds as po
from modules.data_loader import FantasyData, MANAGERS, Record, standings_order
from modules.projections import PlayerProjection, TeamProjections
from modules.week_state import MissingLogDay

ROOT = Path(__file__).resolve().parent.parent
SEATS = ["PG", "SG", "G", "SF", "PF", "F", "C", "C", "Util", "Util"] + ["BN"] * 5
TEAMS = ["BOS", "NYK", "LAL", "GSW", "MIA", "DEN", "PHX", "DAL", "MIL", "OKC"]
WEEKS = json.loads((ROOT / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))["weeks"]
PLACEHOLDER = {w["week"]: [(m["manager_a"], m["manager_b"]) for m in w["matchups"]] for w in WEEKS}


def D(s):
    return date.fromisoformat(s)


def world(nightly_of, recorded_through, seed=3):
    """The league as the nightly of `nightly_of` finds it: every day before it
    in the logs, RECORDS holding weeks 1..recorded_through."""
    rng = random.Random(seed)
    first, last = D(WEEKS[0]["start_date"]), D(WEEKS[-1]["end_date"])
    games, day, d = [], {}, first
    while d <= last:
        playing = rng.sample(TEAMS, 2 * rng.randint(1, 2))
        day[d] = set(playing)
        games += [{"date": d.isoformat(), "home": playing[j], "away": playing[j + 1]} for j in range(0, len(playing), 2)]
        d += timedelta(days=1)
    teams = {}
    for m in MANAGERS:
        ps = {f"{m}{j}": PlayerProjection(player_name=f"{m}{j}", nba_team=TEAMS[(j + 2 * MANAGERS.index(m)) % 10],
                                          positions=["PG", "SG", "SF", "PF", "C"],
                                          projected_fppg=round(rng.uniform(20, 40), 1), projected_gp=70.0)
              for j in range(15)}
        teams[m] = TeamProjections(m, ps, weekly_std_dev=140.0)
    lu, pl, scores = [], [], {}
    for w in WEEKS:
        d = D(w["start_date"])
        while d <= D(w["end_date"]) and d < nightly_of:
            for m in MANAGERS:
                for j in range(15):
                    n, slot = f"{m}{j}", SEATS[j]
                    p = teams[m].players[n]
                    has = p.nba_team in day[d]
                    base = {"week": w["week"], "date": d.isoformat(), "manager": m, "player_name": n, "slot": slot,
                            "nba_opponent": "XXX" if has else ""}
                    pts = round(max(1.0, rng.gauss(p.projected_fppg, 8)), 2)
                    lu.append(dict(base, fantasy_points=pts if has else None))
                    if has:
                        pl.append(dict(base, fantasy_points=pts, is_injured=False, started=slot != "BN"))
                        if slot != "BN":
                            scores.setdefault(w["week"], dict.fromkeys(MANAGERS, 0.0))[m] += pts
            d += timedelta(days=1)
    data = FantasyData(playerlog=pd.DataFrame(pl), lineups=pd.DataFrame(lu), schedule={"weeks": WEEKS},
                       nba_schedule={"games": games}, current_week=max(r["week"] for r in pl),
                       records={"weekly_scores": {m: [{"week": w, "score": round(scores[w][m], 2)}
                                                      for w in range(1, recorded_through + 1)] for m in MANAGERS}})
    wk = next(w["week"] for w in WEEKS if D(w["start_date"]) <= nightly_of <= D(w["end_date"])) \
        if nightly_of <= last else 23
    data.il_slots = roster_plan.no_il(wk)
    data.known_moves = {}
    so.settle_pairings(data)
    return data, teams, {w: {m: round(v, 2) for m, v in s.items()} for w, s in scores.items()}


def pairs_of(data, week):
    return [(m["manager_a"], m["manager_b"]) for m in data.get_week_matchups(week)]


def run(data, teams, n=40):
    return ss.run_season(data, num_simulations=n, seed=5, team_projections=teams, through="cup")


# =============================================================================
# A2: what is final, what is in progress
# =============================================================================

@pytest.mark.slow
@pytest.mark.parametrize("nightly, recorded, live, final", [
    ("2027-02-09", 14, 16, []),                                  # week 15 is over, not yet recorded
    ("2027-02-14", 15, 16, []),                                  # week 16's last day is still to play
    ("2027-02-15", 15, None, [16]),                              # the morning after it
    ("2027-02-28", 16, 17, [16]),                                # the 14-day week, one day left
    ("2027-03-02", 17, 18, [16, 17]),
    ("2027-03-08", 17, None, [16, 17, 18]),                      # week 18 over, not yet recorded
    ("2027-04-06", 22, 23, [16, 17, 18, 19, 20, 21, 22]),
    ("2027-04-12", 22, None, [16, 17, 18, 19, 20, 21, 22, 23]),  # after the Cup's last night
])
def test_a_postseason_week_is_final_only_after_its_last_day(nightly, recorded, live, final):
    data, teams, scores = world(D(nightly), recorded)
    sp = run(data, teams)
    decided = {**sp.decided_bracket, **sp.decided_cup}
    assert sorted(decided) == final
    assert all(decided[w] == pytest.approx(scores[w]) for w in final)
    post_live = [w for w in sp.in_progress if w > 15]
    assert post_live == ([live] if live else [])
    if live:
        # the played days are kept, the rest simulated: never the partial score, never a fresh week
        assert sp.in_progress[live]["banked"] == pytest.approx(scores[live])
        assert live not in sp.simulated_weeks and live in sp.week_results
        points = sp.semi_points if live <= 18 else sp.cup_week_points if live >= 22 else sp.final_points
        settled = {w: s for w, s in decided.items() if (w <= 18) == (live <= 18) and (w >= 22) == (live >= 22)}
        for j, m in enumerate(sp.managers):
            floor = scores[live][m] + sum(s[m] for s in settled.values())
            assert (points[:, j] >= floor - 1e-6).all() and points[:, j].std() > 0
    assert sorted(set(range(16, 24)) - set(final) - {live}) == [w for w in sp.simulated_weeks if w > 15]


@pytest.mark.slow
def test_one_night_into_the_cup_final_nobody_has_won_it():
    data, teams, _ = world(D("2027-04-06"), 22)
    odds = run(data, teams, n=150).cup_result().cup_odds
    alive = [m for m, v in odds.items() if v > 0]
    assert len(alive) == 2 and set(alive) == set(pairs_of(data, 23)[0])


def test_a_week_that_is_over_and_cannot_be_read_stops_loudly():
    data, _, _ = world(D("2027-02-15"), 15)
    data.lineups = data.lineups[data.lineups["date"] != "2027-02-10"]           # a day the log pull missed
    with pytest.raises(MissingLogDay, match="2027-02-10"):
        po.resolve_completed_week(data, 16)


def test_every_bracket_and_cup_week_is_open_on_its_last_night_and_final_the_next_morning():
    data, _, scores = world(D("2027-04-12"), 15)
    lineups, playerlog = data.lineups, data.playerlog
    for w in WEEKS[15:]:
        end = w["end_date"]
        data.lineups = lineups[lineups["date"] < end]               # the nightly of its last day
        data.playerlog = playerlog[playerlog["date"] < end]
        assert not po.resolve_completed_week(data, w["week"]), w["week"]
        if w["week"] in (18, 21, 22):                               # a round's last week: the next round isn't set
            assert (w["week"] + 1) not in so.postseason_of(data)
        data.lineups = lineups[lineups["date"] <= end]              # the next morning
        data.playerlog = playerlog[playerlog["date"] <= end]
        assert po.resolve_completed_week(data, w["week"]) == pytest.approx(scores[w["week"]]), w["week"]


def test_the_final_score_is_the_recorded_one_once_there_is_one():
    data, _, scores = world(D("2027-02-15"), 15)
    assert po.resolve_completed_week(data, 16) == pytest.approx(scores[16])     # from the logs
    for m in MANAGERS:
        data.records["weekly_scores"][m].append({"week": 16, "score": 1000.0})
    assert po.resolve_completed_week(data, 16) == dict.fromkeys(MANAGERS, 1000.0)


@pytest.mark.slow
def test_advices_weeks_in_progress_are_the_passs():
    for nightly, rec in (("2027-01-13", 11), ("2027-02-09", 14), ("2027-03-23", 20), ("2027-04-05", 22)):
        data, teams, _ = world(D(nightly), rec)
        assert ss.weeks_in_progress(data) == sorted(run(data, teams, n=2).in_progress), nightly


# =============================================================================
# A3: who plays whom
# =============================================================================

def test_before_week_15_is_over_no_postseason_pairing_is_shown():
    data, _, _ = world(D("2027-02-07"), 14)
    assert all(pairs_of(data, w) == [] for w in range(16, 24))
    assert all(pairs_of(data, w) == PLACEHOLDER[w] for w in range(1, 16))


def test_the_pairings_follow_the_seeds_the_moment_the_weeks_before_are_over():
    data, _, scores = world(D("2027-02-08"), 14)                 # Monday 12:05 AM: week 15 in the logs only
    seeds = po.get_playoff_seeds(data)
    by = {s: m for m, s in seeds.items()}
    semis = [(by[1], by[4]), (by[2], by[3])]
    assert [pairs_of(data, w) for w in (16, 17, 18)] == [semis] * 3
    assert semis != PLACEHOLDER[16]                              # else this proves nothing
    assert pairs_of(data, 19) == [] and pairs_of(data, 22) == []

    data, _, scores = world(D("2027-03-08"), 17)
    won = [max(p, key=lambda m: sum(scores[w][m] > scores[w][p[p[0] == m]] for w in (16, 17, 18))) for p in semis]
    lost = [p[p[0] == w] for p, w in zip(semis, won)]
    want = [tuple(sorted(x, key=seeds.get)) for x in (won, lost)]
    assert [pairs_of(data, w) for w in (19, 20, 21)] == [want] * 3
    assert pairs_of(data, 22) == []

    data, _, scores = world(D("2027-03-29"), 20)                 # the Cup: total points, weeks 1-21
    order = sorted(MANAGERS, key=lambda m: -sum(scores[w][m] for w in range(1, 22)))
    assert pairs_of(data, 22) == [(order[0], order[3]), (order[1], order[2])]
    assert co.get_cup_seeds(data) == {m: i for i, m in enumerate(order, 1)}
    assert pairs_of(data, 23) == []

    data, _, scores = world(D("2027-04-05"), 21)
    s = scores[22]
    ups = [max(p, key=s.get) for p in pairs_of(data, 22)]
    assert set(pairs_of(data, 23)[0]) == set(ups)


@pytest.mark.slow
def test_the_schedule_and_the_simulated_bracket_agree():
    data, teams, _ = world(D("2027-03-08"), 17)
    sp = run(data, teams, n=5)
    final = {sp.managers[j] for j in sp.semi_winners[0]}
    assert (sp.semi_winners == sp.semi_winners[0]).all() and final == set(pairs_of(data, 19)[0])


def test_the_raw_files_give_the_same_pairings_and_the_history_uses_them():
    data, _, scores = world(D("2027-04-12"), 23)
    raw = {"weeks": WEEKS}
    rows = so.build_matchups("2026-27", data.records, raw)
    for w in range(16, 24):
        assert [(r["manager_a"], r["manager_b"]) for r in rows if r["week"] == w] == pairs_of(data, w)
    # before the Cup is decided the other weeks stay as the file has them
    part = {"weekly_scores": {m: v[:16] for m, v in data.records["weekly_scores"].items()}}
    got = {w["week"]: [(m["manager_a"], m["manager_b"]) for m in w["matchups"]]
           for w in so.paired("2026-27", part, raw)["weeks"]}
    assert got[16] == pairs_of(data, 16) and got[20] == PLACEHOLDER[20]
    assert so.paired("2024-25", part, raw) is raw                # a season before the format


def test_every_loaded_schedule_goes_through_it():
    src = (ROOT / "modules" / "data_loader.py").read_text(encoding="utf-8")
    assert "return settle_pairings(data)" in src


# =============================================================================
# C17: a tied postseason week goes to the higher seed in the history too
# =============================================================================

def _rows(scores):
    recs = {"weekly_scores": {m: [{"week": w, "score": s[m]} for w, s in scores.items()] for m in MANAGERS}}
    return so.build_matchups("2026-27", recs, {"weeks": WEEKS})


def _decided_season():
    """Every week's scores in seed order: Nick 1st, Hayden 2nd, Benton 3rd, Garrett 4th."""
    return {w: {"Nick": 400.0, "Hayden": 300.0, "Benton": 200.0, "Garrett": 100.0} for w in range(1, 24)}


def test_a_series_that_goes_win_loss_tie_goes_to_the_higher_seed():
    s = _decided_season()
    s[17] = {"Nick": 400.0, "Garrett": 100.0, "Hayden": 200.0, "Benton": 300.0}
    s[18] = {"Nick": 400.0, "Garrett": 100.0, "Hayden": 250.0, "Benton": 250.0}
    st = so.build_standings("2026-27", _rows(s))
    assert {r["manager"]: r["playoff_rank"] for r in st} == {"Nick": 1, "Hayden": 2, "Benton": 3, "Garrett": 4}
    s[18]["Benton"] = 250.01                                     # one cent more and he is through
    st = so.build_standings("2026-27", _rows(s))
    assert next(r["playoff_rank"] for r in st if r["manager"] == "Benton") == 2


def test_a_tied_cup_game_goes_to_the_higher_cup_seed(monkeypatch):
    monkeypatch.setattr(so, "cup_winner", lambda season: None)
    s = _decided_season()
    s[23] = {"Nick": 250.0, "Hayden": 250.0, "Benton": 2.0, "Garrett": 1.0}
    assert so.cup_champion("2026-27", _rows(s)) == "Nick"
    # the Cup's own seeds, not the standings': Hayden outscores Nick over weeks 1-21
    s[21] = {"Nick": 400.0, "Hayden": 5000.0, "Benton": 2.0, "Garrett": 1.0}
    assert so.cup_champion("2026-27", _rows(s)) == "Hayden"


# =============================================================================
# C21: head-to-head is a record, not a count of wins
# =============================================================================

def test_a_three_way_tie_is_ordered_by_head_to_head_record():
    R = Record
    rec = {"A": R(5, 4), "B": R(5, 4), "C": R(5, 4), "D": R(3, 6)}
    h2h = {"A": {"B": R(2, 2), "C": R(0, 1)}, "B": {"A": R(2, 2), "C": R(1, 1)},
           "C": {"A": R(1, 0), "B": R(1, 1)}}                    # A 2-3, B 3-3, C 2-1
    assert standings_order(rec, h2h, dict.fromkeys("ABCD", 0.0) | {"A": 9.0}, list("ABCD")) == ["C", "B", "A", "D"]
    # everyone level: total points, as before
    even = {a: {b: R(1, 1) for b in "ABC" if b != a} for a in "ABC"}
    assert standings_order(rec, even, {"A": 1.0, "B": 3.0, "C": 2.0, "D": 9.0}, list("ABCD")) == ["B", "C", "A", "D"]
