"""FX3 (12-23, bug hunt B9, B10, B16, B17, E14, N1): what a count holds is what
its words say.

B9  the NBA Cup final is no game the league counts, in the file or not
B10 a finished week's scores are compared with Yahoo's, and nothing is changed
B16 an IL game the player played is not a "game out"
B17 a rostered player's consistency reads his whole NBA season
E14 a favorite who wins has upset nobody
N1  an age nobody has is None, and the ages on disk fill the ones we have
"""
import copy
import json
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace as NS

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from modules import blunders as bl, data_loader as dl, player_actuals as pa      # noqa: E402
from modules import season_outcomes as so, team_stats as ts                      # noqa: E402
from modules.data_loader import CURRENT_SEASON, MANAGERS                         # noqa: E402


# --- B9 ---------------------------------------------------------------------

@pytest.fixture
def cup_day(monkeypatch):
    from modules import nba_schedule
    d = date(2026, 12, 15)
    monkeypatch.setattr(nba_schedule, "window_config", lambda cfg=None: {"cup_final": d})
    return d


def _cache(tmp_path, d, season=CURRENT_SEASON):
    first = d - timedelta(days=2)
    blob = pa.empty(season, first)
    blob["players"]["7"] = {"name": "Cup Finalist", "days": {
        first.isoformat(): [40.0, 1], (d - timedelta(days=1)).isoformat(): [0.0, 0], d.isoformat(): [90.5, 1]}}
    blob["roster_names"]["Cup Finalist"] = 7
    (tmp_path / "data").mkdir(exist_ok=True)
    pa.write(tmp_path, blob, d + timedelta(days=1))
    return blob


def test_the_cup_final_is_no_game_to_any_reader_and_stays_in_the_file(tmp_path, cup_day):
    _cache(tmp_path, cup_day)
    got = pa.load(tmp_path)["players"]["7"]["days"]
    assert got[cup_day.isoformat()] == [0.0, 0]
    assert pa.season(pa.load(tmp_path), "Cup Finalist", cup_day)[1] == 1
    assert pa.read_cache(tmp_path)["players"]["7"]["days"][cup_day.isoformat()] == [90.5, 1]


def test_another_seasons_cache_and_a_season_with_no_cup_final_are_left_alone(tmp_path, monkeypatch, cup_day):
    _cache(tmp_path, cup_day, season="2019-20")
    assert pa.load(tmp_path)["players"]["7"]["days"][cup_day.isoformat()] == [90.5, 1]
    from modules import nba_schedule
    monkeypatch.setattr(nba_schedule, "window_config", lambda cfg=None: {"cup_final": None})
    blob = _cache(tmp_path, cup_day)
    assert pa.counted(copy.deepcopy(blob)) == blob


# --- B16 --------------------------------------------------------------------

def _row(name, slot, fp=None, injured=False):
    return ts.Row(season=CURRENT_SEASON, week=3, date="2026-11-06", manager="Nick", player=name,
                  positions=bl.parse_positions("PG,SG"), pos_str="PG,SG", slot=bl.norm_slot(slot),
                  had_game=fp is not None or injured, is_injured=injured, fp=0.0 if injured else fp)


def test_an_il_game_he_played_is_an_il_game_and_not_a_game_out():
    c, _ = ts.day([_row("Starter", "PG", 30.0), _row("Sat", "BN", injured=True),
                   _row("Hurt", "IL", injured=True), _row("Healthy", "IL", 44.0)], nba_day=True, where="t")
    assert (c.missed_games, c.il_games, c.il_played, c.games_out) == (1, 2, 1, 2)


# --- E14 --------------------------------------------------------------------

def _lines(tmp_path, wp_a, a_wins):
    a, b, c, d = MANAGERS
    (tmp_path / "output").mkdir(exist_ok=True)
    rows = [{"manager_a": x, "manager_b": y, "spread_a": 0.0, "spread_b": 0.0, "win_prob_a": p,
             "win_prob_b": 100 - p, "projected_final_a": 0.0, "projected_final_b": 0.0}
            for x, y, p in ((a, b, wp_a), (c, d, 50.0))]
    (tmp_path / "output" / "closing_line_week1.json").write_text(json.dumps({"lines": rows}), encoding="utf-8")
    scores = {a: 110.0 if a_wins else 90.0, b: 100.0, c: 120.0, d: 80.0}
    S = NS(current=True, managers=list(MANAGERS), finished_weeks=[1], weeks={1: NS(scores=scores)})
    return ts.lines(S, tmp_path)["by"]


def test_a_favorite_who_wins_upset_nobody_and_an_underdog_did(tmp_path):
    a, b, c, d = MANAGERS
    fav = _lines(tmp_path, 72.8, True)
    assert fav[a]["upset_won"] is None and fav[b]["upset_lost"] is None
    dog = _lines(tmp_path, 27.2, True)
    assert dog[a]["upset_won"] == (1, pytest.approx(0.272), b)
    assert dog[b]["upset_lost"] == (1, pytest.approx(0.728), a)
    assert dog[c]["upset_won"] is None and dog[d]["upset_lost"] is None          # an even game: nobody's upset


# --- B17 --------------------------------------------------------------------

@pytest.mark.slow
def test_a_rostered_players_consistency_reads_his_whole_nba_season():
    from modules import keeper_history as kh, ratings
    season = "2024-25"
    inputs = kh.Inputs.load(ROOT)
    snap = kh.snapshot(inputs, kh.next_season(season), "mid", ages=None, check=False, labels=False)
    sched = {}
    for r in inputs.log[season]:
        if r["had_game"] and r["nba_team"]:
            sched.setdefault(r["nba_team"], set()).add(r["date"])
    sched = {t: sorted(v) for t, v in sched.items()}
    last = inputs.log[season][-1]["date"]
    old = ratings.rate(snap, inputs, sched, last)
    late = next(n for n, p in sorted(old["players"].items())
                if "shows after" in (p["grades"]["consistency"]["reason"] or ""))
    scores = [30.0, 34.0] * 13

    def nba(name, team):
        return None if name != late else {"games": 26, "fppg": statistics.mean(scores), "team_games": 30,
                                          "scores": scores}
    new = ratings.rate(snap, inputs, sched, last, nba=nba)
    got = new["players"][late]["grades"]["consistency"]
    assert got["letter"] is not None and got["value"] == pytest.approx(-2.0 / 32.0)


# --- B10 --------------------------------------------------------------------

def _board(scores, pairs, keys=None):
    """Yahoo's scoreboard answer, the shape league.matchups(week) returns."""
    def team(m):
        meta = [{"team_key": f"466.l.1.t.{MANAGERS.index(m) + 1}"}, {"name": dl.MANAGER_TO_TEAM[m]}, []]
        return {"team": [meta, {"team_points": {"coverage_type": "week", "total": f"{scores[m]:.2f}"}}]}
    ms = {str(i): {"matchup": {"0": {"teams": {"0": team(a), "1": team(b), "count": 2}}}}
          for i, (a, b) in enumerate(pairs)}
    return {"fantasy_content": {"league": [{}, {"scoreboard": {"0": {"matchups": {**ms, "count": len(pairs)}}}}]}}


class OneCall:
    def __init__(self, raw):
        self.raw, self.asked = raw, []

    def matchups(self, week):
        self.asked.append(week)
        return self.raw


@pytest.fixture
def finished(monkeypatch):
    a, b, c, d = MANAGERS
    ours = {a: 1500.25, b: 1499.75, c: 1600.0, d: 1400.0}
    monkeypatch.setattr(dl, "team_key_managers", lambda *x, **k: {})
    monkeypatch.setattr(so, "final_scores", lambda data: {1: dict.fromkeys(MANAGERS, 1.0), 2: ours})
    data = NS(get_week_matchups=lambda w: [{"manager_a": a, "manager_b": b}, {"manager_a": c, "manager_b": d}])
    return data, ours, [(a, b), (c, d)]


def test_scores_that_match_yahoos_say_so_in_one_call(finished):
    data, ours, pairs = finished
    lg = OneCall(_board(ours, pairs))
    [r] = so.check_yahoo_scores(data, lg)
    assert lg.asked == [2] and r["differences"] == [] and "matches" in r["text"]


def test_a_correction_that_flips_a_result_is_named_and_nothing_is_changed(finished):
    from modules.nightly import SOFT_RE
    data, ours, pairs = finished
    a, b = pairs[0]
    before = dict(ours)
    lg = OneCall(_board({**ours, a: 1499.25}, pairs))
    [r] = so.check_yahoo_scores(data, lg)
    assert r["differences"] == [(a, 1500.25, 1499.25)] and r["result_changes"] is True
    assert SOFT_RE.match(r["text"]) and "A RESULT CHANGES" in r["text"] and "; " not in r["text"]
    [r] = so.check_yahoo_scores(data, OneCall(_board({**ours, a: 1501.25}, pairs)))
    assert r["result_changes"] is False and "No result changes" in r["text"] and SOFT_RE.match(r["text"])
    # 12-24: under a point and nothing flipped: said, never an issue
    [r] = so.check_yahoo_scores(data, OneCall(_board({**ours, a: 1500.70}, pairs)))
    assert r["result_changes"] is False and not SOFT_RE.match(r["text"])
    assert f"{a} 1,500.25 here and 1,500.70 in Yahoo" in r["text"] and "; " not in r["text"]
    assert ours == before


def test_an_answer_without_every_manager_raises(finished):
    data, ours, pairs = finished
    with pytest.raises(ValueError, match="not every manager"):
        so.check_yahoo_scores(data, OneCall(_board(ours, pairs[:1])))


# --- N1 ---------------------------------------------------------------------

def test_the_ages_on_disk_answer_by_any_spelling_and_never_guess(monkeypatch):
    import scripts.fetch_playerlist as sfp

    def no_network(*a, **k):
        raise AssertionError("a network call")
    monkeypatch.setattr(sfp, "ages_from_basketball_reference", no_network)
    monkeypatch.setattr(dl, "_KNOWN_AGES", {})
    age, src = dl.known_age("Nikola Vucevic", "2025-26")
    assert age == 35 and src.startswith("bbref")
    assert dl.known_age("Nikola Vučević", "2025-26") == (age, src)
    assert dl.known_age("Nobody At All") == (None, None)


def test_a_new_player_takes_the_age_on_disk_and_a_cached_one_keeps_his(monkeypatch):
    import fetch_playerlist as fp
    monkeypatch.setattr(fp, "known_age", lambda n: {"New Man": (24, "bbref x"), "Old Man": (99, "bbref x")}.get(
        n, (None, None)))
    rows = [{"yahoo_id": "1", "player_name": "New Man"}, {"yahoo_id": "2", "player_name": "Old Man"},
            {"yahoo_id": "3", "player_name": "Nobody"}]
    assert fp.ages_kept_on_disk(rows, {"2": 33}) == {"1": (24, "bbref x")}


def test_no_reader_assumes_an_age(monkeypatch):
    from modules import keepability_v2 as v2, rumor_mill_analyzer as rm
    monkeypatch.setattr(rm, "known_age", lambda n: (31, "bbref x") if n == "On Disk" else (None, None))
    pl = pd.DataFrame({"player_name": ["Known", "On Disk", "Nobody"], "age": [22, None, None]})
    assert dict(rm.load_player_ages(NS(playerlist=pl)).items()) == {"Known": 22, "On Disk": 31}
    p = NS(projected_fppg=40.0, actual_fppg=None, actual_games=0)
    assert rm.compute_dynasty_value(40.0, None) == 40.0 and rm.compute_trade_value(p, None) == 40.0
    assert not rm._at_most(None, 23) and not rm._at_least(None, 30)
    assert v2._get_age_factor(None) == 1.0
    men = [{"player_name": "x", "age": None, "keepability_score": 10} for _ in range(40)]
    tiers = {p["keeper_tier"] for p in v2.assign_keeper_tiers(men)}
    assert tiers == {"Lock", "Strong Hold", "On the Bubble", "Waiver Wire"}            # never an age's tier


def test_the_run_names_every_player_without_an_age_and_fills_the_rest(tmp_path, monkeypatch, capsys):
    import fetch_playerlist as fp
    names = [f"Nobody {i:02d}" for i in range(15)] + ["New Man"]
    rows = {str(i): {"yahoo_id": str(i), "player_name": n, "nba_team": "CLE", "positions": "PG", "proj_gp": "40",
                     "total_fp": "1,000.00", "owner": None} for i, n in enumerate(names, 1)}
    for d in ("config", "data"):
        (tmp_path / d).mkdir()
    (tmp_path / "config" / "PROJECTION_OVERRIDES.json").write_text('{"overrides": []}', encoding="utf-8")
    (tmp_path / "config" / "league_config.json").write_text('{"playerlist": {"entry_depth": 100}}', encoding="utf-8")
    monkeypatch.setattr(fp, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(fp, "ROSTERS", tmp_path / "none.json")
    monkeypatch.setattr(fp, "AGES", tmp_path / "ages.json")
    monkeypatch.setattr(fp, "PLAYERLIST", tmp_path / "data" / "PLAYERLIST.xlsx")
    monkeypatch.setattr(fp, "collect", lambda league, status, limit, label: {} if status == "T" else dict(rows))
    monkeypatch.setattr(fp, "known_age", lambda n: (24, "bbref x") if n == "New Man" else (None, None))
    monkeypatch.setattr(fp, "ages_from_basketball_reference", lambda *a, **k: pytest.fail("a network call"))
    monkeypatch.setattr(sys, "argv", ["x", "--execute", "--no-bbref-ages", "--league-key", "478.l.16778"])
    assert fp.main() == 0
    out = capsys.readouterr().out
    line = next(x for x in out.splitlines() if "NO AGE FOUND" in x)
    assert all(n in line for n in names[:15]) and "New Man" not in line and "15 player(s)" in line
    ages = pd.read_excel(fp.PLAYERLIST).set_index("player_name")["age"]
    assert ages["New Man"] == 24 and ages.drop("New Man").isna().all()
    assert json.loads(fp.AGES.read_text(encoding="utf-8"))["ages"] == {"16": 24}
