"""
TS1 (claude/HANDOFF_TS1_TEAM_STATS_ENGINE_2026-11-29.md): modules/team_stats,
the one definition of every team stat -- the s.2a vocabulary, the
identities, starts lost and points lost, luck, the season table, the payload,
and the source pin (nothing else counts these).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from modules import team_stats as ts, blunders as bl        # noqa: E402


def R(name, slot, pos, fp=None, injured=False, date="2026-11-06", manager="Nick", week=3):
    """A row: fp None and not injured is no game; injured is a game he
    didn't play (Yahoo's DNP row)."""
    had = fp is not None or injured
    return ts.Row(season="2026-27", week=week, date=date, manager=manager, player=name,
                  positions=bl.parse_positions(pos), pos_str=pos, slot=bl.norm_slot(slot), had_game=had,
                  is_injured=bool(injured), fp=(0.0 if injured else fp) if had else None)


# Nick, Fri 11-06 (tests/test_blunders.NICK_1106): Jalen Johnson started at PF
# and did not play; Derrick White (PG,SG) sat on the bench and scored 38.00.
NICK_1106 = [
    R("Luka Doncic", "PG", "PG,SG", 58.65), R("Dyson Daniels", "SG", "SG,SF", 48.20),
    R("Damian Lillard", "G", "PG", 27.15), R("Jaylen Brown", "SF", "SG,SF,PF", 32.95),
    R("Jalen Johnson", "PF", "SF,PF", injured=True), R("Domantas Sabonis", "F", "PF,C", 33.35),
    R("Donovan Clingan", "C", "C", 41.15), R("Evan Mobley", "C", "PF,C", 45.15),
    R("Tyler Herro", "Util", "PG,SG", 39.30), R("Trae Young", "Util", "PG", 29.80),
    R("Derrick White", "BN", "PG,SG", 38.00), R("Desmond Bane", "BN", "SG,SF"),
    R("Miles Bridges", "BN", "PF"), R("Karl-Anthony Towns", "BN", "PF,C"), R("Julius Randle", "BN", "PF"),
    R("Anthony Edwards", "IL", "PG,SG", injured=True), R("Paolo Banchero", "IL", "PF"),
]


def test_the_1106_blunder_reads_one_of_38_through_team_stats():
    c, det = ts.day(NICK_1106, nba_day=True, where="Nick 11-06")
    assert (c.blunders, round(c.blunder_points, 2)) == (1, 38.00)
    assert det["blunders"][0].bench_player == "Derrick White"
    # the s.2a counts of that day
    assert (c.roster_games, c.starts, c.dead_starts, c.missed_games, c.bench_games, c.il_games) == (11, 9, 1, 1, 1, 1)
    assert (c.blunders, c.overflow, c.games_out, c.seats_filled, c.seats) == (1, 0, 2, 10, 10)


# --- starts lost and points lost: the four fixture days (handoff s.5) -------

def _value(v):
    return lambda player, date: (v, "fixture")


ELEVEN = [R(f"P{i}", s, p, 30.0 + i) for i, (s, p) in enumerate(
    [("PG", "PG"), ("SG", "SG"), ("G", "PG"), ("SF", "SF"), ("PF", "PF"), ("F", "SF"), ("C", "C"), ("C", "C"),
     ("Util", "PF"), ("Util", "SG")])] + [R("Spare", "BN", "PG", 25.0)]


def test_eleven_healthy_and_one_missed_costs_nothing():
    day = ELEVEN + [R("Hurt", "BN", "SF", injured=True)]
    c, det = ts.day(day, nba_day=True, value_of=_value(20.0))       # below every player who played
    assert (c.missed_games, c.starts_lost, c.points_lost) == (1, 0, 0.0)
    assert det["lost"] == [("Hurt", 20.0, "fixture", False)]


def test_nine_and_one_missed_is_one_start_lost_worth_his_value():
    day = ELEVEN[:9] + [R("Hurt", "Util", "SG", injured=True)]       # the Util seat open
    c, _det = ts.day(day, nba_day=True, value_of=_value(33.0))
    assert (c.dead_starts, c.starts_lost) == (1, 1)
    assert c.points_lost == pytest.approx(33.0)


def test_positions_that_block_him_lose_no_start():
    # nine played, the open seat is a C seat; the missed player is a PG and
    # every seat a PG can take holds a starter who outscored his value
    day = [r for r in ELEVEN[:10] if r.player != "P7"] + [R("Hurt", "BN", "PG", injured=True)]
    c, _det = ts.day(day, nba_day=True, value_of=_value(10.0))
    assert (c.missed_games, c.starts_lost, c.points_lost) == (1, 0, 0.0)


def test_displacing_a_starter_who_played_costs_his_value_minus_that_starters_points():
    day = ELEVEN[:10] + [R("Star", "BN", "PG", injured=True)]      # ten seats full; P0 (PG) scored 30
    c, _det = ts.day(day, nba_day=True, value_of=_value(50.0))
    assert c.starts_lost == 1
    assert c.points_lost == pytest.approx(50.0 - 30.0)


def test_il_slots_never_count_for_starts_lost():
    day = ELEVEN[:9] + [R("Stashed", "IL", "SG", injured=True)]
    c, det = ts.day(day, nba_day=True, value_of=_value(60.0))
    assert (c.starts_lost, c.points_lost, c.il_games, c.missed_games) == (0, 0.0, 1, 0)


def test_an_unvalued_missed_game_is_counted_and_never_seated():
    day = ELEVEN[:9] + [R("Rookie", "Util", "SG", injured=True)]
    c, det = ts.day(day, nba_day=True, value_of=lambda p, d: (None, "no projection"))
    assert (c.unvalued_missed, c.starts_lost, c.points_lost) == (1, 0, 0.0)


# --- the identities ----------------------------------------------------------

def test_a_broken_identity_raises_naming_where():
    c = ts.Counts(roster_games=5, starts=3, missed_games=1, dead_starts=1, bench_games=0)
    with pytest.raises(ts.IdentityError, match="Nick week 2 2026-11-03"):
        ts.check_identities(c, "Nick week 2 2026-11-03")


def test_a_zero_point_starter_is_a_start_and_a_zero_point_bench_game_is_reported_apart():
    day = [R("A", "PG", "PG", 0.0), R("B", "SG", "SG", -2.0), R("C", "BN", "SF", -1.5), R("D", "BN", "PF", 12.0)]
    c, _det = ts.day(day, nba_day=True)
    assert (c.starts, c.zero_starts, c.bench_games, c.bench_zero, c.roster_games) == (2, 2, 1, 1, 4)
    assert c.bench_points == pytest.approx(10.5)      # everything scored on the bench


@pytest.mark.slow
def test_the_identities_hold_on_every_manager_day_of_every_season():
    for s in ts.seasons(ROOT):
        S = ts.load_season(s, ROOT)
        C = ts.counts(S)                               # check_identities on every manager-day; raises
        for m, x in C.items():
            tot = ts.Counts()
            for c in x["weeks"].values():
                tot = tot + c
            assert tot.to_dict() == x["total"].to_dict(), (s, m)
            assert x["total"].starts_lost <= x["total"].missed_games


@pytest.mark.slow
def test_luck_sums_to_zero_and_all_play_wins_are_the_seasons_pairings_every_season():
    cfg = ts.config()
    for s in ts.seasons(ROOT):
        S = ts.load_season(s, ROOT, values=False)
        L = ts.luck(S, float(cfg["close_week_margin"]))
        fin = [w for w in S.finished_weeks if S.weeks[w].pairs and S.weeks[w].regular]
        assert abs(sum(x["luck"] for x in L.values())) < 1e-6, s
        n = len(S.managers)
        assert sum(x["ap_w"] + 0.5 * x["ap_t"] for x in L.values()) == pytest.approx(len(fin) * n * (n - 1) / 2), s


@pytest.mark.slow
def test_this_seasons_log_scores_equal_the_record_books():
    S = ts.load_season(ts.seasons(ROOT)[-1], ROOT, values=False)
    rec = json.loads((ROOT / "config" / "RECORDS.json").read_text(encoding="utf-8"))
    n = 0
    for m, es in (rec.get("weekly_scores") or {}).items():
        for e in es:
            W = S.weeks.get(int(e["week"]))
            if W is not None and W.finished:
                assert round(W.scores[m], 2) == round(float(e["score"]), 2), (m, e["week"])
                n += 1
    assert n > 0


# --- the season table, ranks and support ------------------------------------

def test_ranks_share_ties_and_follow_the_declared_direction():
    stats = {"managers": ["A", "B", "C", "D"],
             "values": {m: {k: None for k in ts.STAT} for m in "ABCD"}}
    for m, v in zip("ABCD", (5, 3, 5, 1)):
        stats["values"][m]["blunders"] = v            # lower is better
        stats["values"][m]["starts"] = v              # higher is better
    r = ts.rank_all(stats)
    assert [r[m]["blunders"]["rank"] for m in "ABCD"] == [3, 2, 3, 1]
    assert [r[m]["starts"]["rank"] for m in "ABCD"] == [1, 3, 1, 4]
    assert r["A"]["starts"]["league_avg"] == pytest.approx(3.5)
    assert r["A"]["bench_games"]["rank"] is None      # a split: no rank


def test_every_stat_declares_its_direction_unit_and_infotip():
    from modules.hub_v2 import infotips
    for st in ts.STATS:
        assert st.better in ("higher", "lower", None), st.key
        assert st.unit in ("pts", "n", "n1", "rate", "signed", "wins", "wins_signed", "pts_signed", "record"), st.key
        assert infotips.tip(f"ts_{st.key}")[1], st.key
        if st.scope != "all":
            assert st.why_not, st.key
    assert "hurt, resting or otherwise out" in infotips.tip("ts_missed_games")[1]
    assert infotips.tip("ts_title_odds")


def test_a_missing_config_key_raises():
    with pytest.raises(ts.TeamStatsError, match="close_week_margin"):
        ts.config({"team_stats": {"points_lost_min_games": 5}})
    with pytest.raises(ts.TeamStatsError, match="no team_stats"):
        ts.config({})


@pytest.mark.slow
def test_a_past_season_marks_what_it_cannot_support_with_the_reason():
    st = ts.season_stats(ts.load_season("2020-21", ROOT), ROOT)
    assert st["support"]["ats_record"] == ts.NO_LINES
    assert st["support"]["vs_projection"] == ts.NO_PROJ
    assert st["support"]["by_category"] == ts.NO_CATS
    assert st["support"]["drama"] == ts.NO_WINPROB
    assert st["support"]["il_slot_share"] == ts.NO_IL_SHAPE
    assert st["support"]["points_lost"] is None
    assert all(st["values"][m]["ats_record"] is None for m in st["managers"])


# --- the newsletter reads team_stats -----------------------------------------

def test_the_week_counts_match_the_newsletters_fields_on_a_fixture_frame():
    import pandas as pd
    lu = pd.DataFrame([
        {"date": "2026-11-06", "week": 3, "manager": "Nick", "player_name": "A", "slot": "PG", "positions": "PG",
         "nba_opponent": "BOS", "fantasy_points": 40.0},
        {"date": "2026-11-06", "week": 3, "manager": "Nick", "player_name": "B", "slot": "SG", "positions": "SG",
         "nba_opponent": "NYK", "fantasy_points": 0.0},
        {"date": "2026-11-06", "week": 3, "manager": "Nick", "player_name": "C", "slot": "BN", "positions": "SF",
         "nba_opponent": "MIA", "fantasy_points": 22.0},
        {"date": "2026-11-06", "week": 3, "manager": "Nick", "player_name": "D", "slot": "IL", "positions": "C",
         "nba_opponent": "LAL", "fantasy_points": 0.0},
        {"date": "2026-11-06", "week": 3, "manager": "Nick", "player_name": "E", "slot": "BN", "positions": "C",
         "nba_opponent": None, "fantasy_points": None},
    ])
    pl = pd.DataFrame([
        {"date": "2026-11-06", "manager": "Nick", "player_name": n, "fantasy_points": f, "is_injured": i}
        for n, f, i in (("A", 40.0, False), ("B", 0.0, True), ("C", 22.0, False), ("D", 0.0, True))])
    rows, pending = ts.rows_from_frames(lu, pl, "2026-27")
    c, _d = ts.day(rows, nba_day=True)
    assert pending == []
    assert (c.roster_games, c.starts, c.missed_games, c.dead_starts, c.bench_games, c.il_games, c.games_out) == \
        (3, 1, 1, 1, 1, 1, 2)
    assert c.blunders == 1                              # C (SF) into the open SF seat


def test_a_playerlog_row_no_lineup_holds_raises():
    import pandas as pd
    lu = pd.DataFrame([{"date": "2026-11-06", "week": 3, "manager": "Nick", "player_name": "A", "slot": "PG",
                        "positions": "PG", "nba_opponent": "BOS", "fantasy_points": 40.0}])
    pl = pd.DataFrame([{"date": "2026-11-06", "manager": "Nick", "player_name": "Z", "fantasy_points": 1.0,
                        "is_injured": False},
                       {"date": "2026-11-06", "manager": "Nick", "player_name": "A", "fantasy_points": 40.0,
                        "is_injured": False}])
    with pytest.raises(ts.TeamStatsError, match="no LINEUPS row"):
        ts.rows_from_frames(lu, pl, "2026-27")


def test_the_records_view_maps_the_stored_keys():
    rv = ts.records_view({"cumulative_bench_points": {"Nick": 12.5}, "cumulative_blunders": {"Nick": 2},
                          "season_fppg_stats": {"Nick": {"total_games": 40, "fppg": 35.1,
                                                         "positional": {"guard": {"games": 10, "fppg": 30.0}}}}})
    assert rv["Nick"]["bench_points"] == 12.5 and rv["Nick"]["blunders"] == 2
    assert rv["Nick"]["starts"] == 40 and rv["Nick"]["points_per_start"] == 35.1
    assert rv["Nick"]["positions"]["G"] == {"starts": 10, "points_per_start": 30.0}


# --- the source pin: nothing outside team_stats counts the s.2a numbers ------

# the old weekly fields and report keys (a stored state key such as
# RECORDS' "most_total_injury_games" keeps its name: team_stats.RECORDS_KEYS)
OLD_FIELDS = re.compile(r"\.(total_scheduled_games|total_healthy_starter_games|games_lost_to_injury|"
                        r"games_left_on_bench|injury_breakdown|efficiency_pct|team_fppg)\b|"
                        r"""["'](games_lost_to_injury|games_left_on_bench|non_il_injury_games|"""
                        r"""total_injury_burden_pct|non_il_injury_burden_pct|il_injury_games|scheduled_games|"""
                        r"""total_starter_games|season_injury_burden|team_efficiency_pct|efficiency_score|"""
                        r"""efficiency_pct)["']""")                       # TS2: the card's, renamed too
ZERO_AS_MISSED = re.compile(r"""\[["']fantasy_points["']\]\s*==\s*0\.0""")
BENCH_MASK = re.compile(r"""isin\(\[\s*["']BN["']\s*,\s*["']IL\+["']\s*\]\)""")


@pytest.mark.slow
def test_no_module_outside_team_stats_counts_the_vocabulary():
    hits = []
    for path in sorted(list((ROOT / "modules").rglob("*.py")) + list((ROOT / "scripts").glob("*.py"))):
        if path.name == "team_stats.py" or "__pycache__" in path.parts:
            continue
        if path.name.startswith("backtest_"):          # measures past seasons' raw logs: nothing it counts is shown
            continue
        text = path.read_text(encoding="utf-8")
        for rx in (OLD_FIELDS, ZERO_AS_MISSED, BENCH_MASK):
            for m in rx.finditer(text):
                hits.append(f"{path.relative_to(ROOT)}: {m.group(0)}")
    assert not hits, hits


@pytest.mark.slow
def test_the_newsletters_counters_call_team_stats():
    import inspect
    import update_leaguehistory as ulh
    from modules import weekly_stats as ws, report_builder as rb, fun_facts_generator as ff, what_if_analyzer as wi
    assert "ts.week_counts(" in inspect.getsource(ws.compute_manager_week_stats)
    assert "ts.vs_projection(" in inspect.getsource(ws.compute_manager_week_stats)
    assert "ts.season_health(" in inspect.getsource(rb.build_season_health)
    assert "ts.season_from_data(" in inspect.getsource(rb.build_positional_breakdown)
    assert "ts.counts(" in inspect.getsource(rb.build_bench_report)
    assert "ts.season_health(" in inspect.getsource(ff.generate_season_injury_burden_facts)
    assert "ts.day(" in inspect.getsource(wi.analyze_daily_what_if)
    for f in (ulh.compute_weekly_scheduled_from_lineups, ulh.compute_weekly_games_lost_from_lineups,
              ulh.compute_weekly_bench_games_from_lineups, ulh.compute_weekly_blunders_from_lineups):
        assert "_team_week(" in inspect.getsource(f), f.__name__
    assert "ts.counts(" in inspect.getsource(ulh._team_week)
    # the blunders inside team_stats are modules/blunders' own
    assert "bl.day(" in inspect.getsource(ts.day)


def test_the_glossary_is_the_new_vocabulary():
    t = (ROOT / "templates" / "newsletter_template.md").read_text(encoding="utf-8")
    for term in ("Roster games", "Starts", "Dead starts", "Missed games", "IL games", "Games out", "Out rate",
                 "Bench games", "Blunders", "Overflow", "Start rate", "Vs projection", "Points per start"):
        assert f"**{term}**" in t, term
    for old in ("Games lost to injury", "games_lost_to_injury", "Utilization rate", "utilization rate",
                "Season injury burden", "total_injury_burden_pct", "non_il_injury_games", "[efficiency_pct]",
                "Scheduled games", "Games left on bench", "season_injury_burden", "injury_breakdown"):
        assert old not in t, old
    # LEAGUEHISTORY's stored column names keep their words (state); nothing else does
    assert not re.search(r"games_left_on_bench(?!_current_season)", t)
    v = (ROOT / "templates" / "VERIFICATION_TEMPLATE.md").read_text(encoding="utf-8")
    for old in ("Games lost to injury", "total injury games", "il_injury_games", "Games left on bench",
                "scheduled = played"):
        assert old not in v, old


# --- the hub's payload (TS2 draws it) ----------------------------------------

def test_formats():
    from modules.hub_v2 import team_stats_parts as P
    assert P.fmt("record", {"w": 3, "l": 2, "t": 0, "wins": 3}) == "3-2"
    assert P.fmt("record", {"w": 3, "l": 1, "t": 1, "wins": 3.5}) == "3-1-1"
    assert P.fmt("signed", -0.0123) == "\u22121.2%" and P.fmt("signed", 0.0041) == "+0.4%"
    assert P.fmt("pts", 1234.56) == "1,234.6" and P.fmt("n", 12) == "12" and P.fmt("rate", 0.5) == "50.0%"
    assert P.fmt("wins_signed", -0.6667) == "\u22120.7" and P.fmt("pts", None) == ""


@pytest.mark.slow
def test_the_parts_are_formatted_lazy_small_and_pass_the_text_audits():
    from modules import hub_crypto
    from modules.hub_v2 import team_stats_parts as P, publish, publish_check as PC
    cur = ts.seasons(ROOT)[-1]
    A = {cur: ts.season_stats(ts.load_season(cur, ROOT), ROOT), "2020-21": ts.season_stats(ts.load_season("2020-21", ROOT), ROOT)}
    parts = P.build(A, P.title_odds(ROOT))
    assert len(parts["teams"]) == 8 and len(parts["all"]) == 12          # TS2: All teams for Summary too
    team = parts["teams"][(cur, A[cur]["managers"][0])]
    for chip, rows in team["chips"].items():
        for r in rows:
            assert isinstance(r["value"], str), (chip, r["key"])         # the page computes nothing
            assert r["tip"].startswith("ts_")
            assert r["why_not"] or r["value"] != "" or r["key"] in ("title_odds",), (chip, r["key"])
    past = parts["teams"][("2020-21", A["2020-21"]["managers"][0])]
    ats = next(r for r in past["chips"]["luck"] if r["key"] == "ats_record")
    assert ats["value"] == "" and ats["why_not"] == ts.NO_LINES
    key = hub_crypto.derive_key("test-only", b"0123456789abcdef", 1000)
    files, refs, sizes = P.seal(parts, key)
    assert max(sizes.values()) < publish.LAZY_CAP_BYTES
    pieces = {P.part_id(k): P.text_of(v) for g in ("teams", "all") for k, v in parts[g].items()}
    # RK1: the season counts' words, as the record book prints them
    pieces["records"] = " \u00b7 ".join(f'{x["label"]} {x["name"]} {r["value"]} {r["who"]} {r["ctx"]}'
                                       for x in P.history_lists(parts["records"], 7) for r in x["rows"])
    assert PC.champion_audit(pieces) == [] and PC.rule_audit(pieces) == []


def test_nothing_reaches_the_first_load():
    """TS2 wires the parts: they are drawn into encrypted lazy parts only
    (publish.stats_files; the frame's ref inside the team screen's own part).
    tests/test_ts2_stats_pages.py measures the published first load."""
    import inspect
    from modules.hub_v2 import publish, view
    assert "team_stats_parts" not in inspect.getsource(view)          # the view only passes the payload's parts on
    src = inspect.getsource(publish.build)
    assert "stats_files(vm, root, terms)" in src and 'tp["stats_ref"]' in src
