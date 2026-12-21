"""RK1 (12-21): League > History > Records, rebuilt (modules/record_book, hub_v2/league's record book,
team_stats.season_records / week_records, page_league._records). Made-up names only."""
from __future__ import annotations

import re
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from modules import record_book as RB                                   # noqa: E402
from modules import team_stats as ts                                    # noqa: E402
from modules.hub_v2 import league as L, page_league as PL, team_stats_parts as tp   # noqa: E402
import hub_v2_league_fixture as LF                                      # noqa: E402
import hub_v2_tstats_fixture as TF                                      # noqa: E402

CUR = "2026-27"
MGRS = LF.MGRS
SEATS = ["PG", "SG", "G", "SF", "PF", "F", "C", "C", "Util", "Util"]


def _row(season="2024-25", week=1, d="2024-10-22", m="Marcus", p="Marcus One", fp=30.0, slot="PG", had=True, inj=False):
    return ts.Row(season=season, week=week, date=d, manager=m, player=p, positions=frozenset({"PG"}), pos_str="PG",
                  slot=slot, had_game=had, is_injured=inj, fp=fp if had else None)


def _season(season, weeks, y):
    """Four managers, ten starters each, two games a week each."""
    out = []
    d0 = date(y, 10, 20)
    for w in weeks:
        for i, m in enumerate(MGRS):
            for k in range(10):
                for g in (0, 3):
                    fp = 12.25 + 3 * k + i + LF._h(season, w, m, k, g) % 160 / 10
                    out.append(_row(season, w, (d0 + timedelta(days=7 * (w - 1) + g)).isoformat(), m, f"{m} P{k}", fp,
                                    SEATS[k]))
    return out


def _finals(rows):
    sc = {}
    for r in rows:
        k = (r.season, r.week, r.manager)
        sc[k] = round(sc.get(k, 0.0) + r.fp, 2)
    out = []
    for s, w in sorted({(r.season, r.week) for r in rows}):
        for a, b in LF.PAIRS[(w - 1) % 3]:
            out.append((s, w, a, b, sc[(s, w, a)], sc[(s, w, b)]))
    return out


REG = {"2024-25": 21, "2025-26": 21, CUR: 15}


@pytest.fixture(scope="module")
def world():
    past = _season("2024-25", range(1, 24), 2024) + _season("2025-26", range(1, 24), 2025)
    cur = _season(CUR, range(1, 24), 2026)
    return past, cur


def _compute(world, week, over=False, minutes=lambda r: 30, **kw):
    past, cur = world
    fin = _finals(past + cur)
    std = [r for s in ("2024-25", "2025-26") for r in RB.standings_of(fin, s, REG[s])]
    drafts = [{"season": s, "round": 1 + k % 7, "pick_number": 1 + 4 * k + i, "manager": m, "player_name": f"{m} P{k}",
               "is_keeper": k >= 7} for s in REG for i, m in enumerate(MGRS) for k in range(10)]
    vals = {"schema": 1}
    a = dict(past=past, current=cur, season=CUR, week=week, over=over, finals=fin, standings=std, drafts=drafts,
             pick_values=vals, rookies={f"{m} P0": s for m, s in zip(MGRS, ("2024-25", "2025-26", CUR, CUR))},
             minutes_of=minutes, regular_through=REG.__getitem__, tie_value=0.5)
    a.update(kw)
    return RB.compute(**a)


@pytest.fixture(autouse=True)
def _round_values(monkeypatch):
    from modules import draft_values as DV
    monkeypatch.setattr(DV, "value", lambda t, k, rd: {"value": 30.0 if k == "fppg" else 900.0})


# ---------------------------------------------------------------- the lists (the handoff's s.3)

def test_best_and_worst_season_rank_by_winning_percentage_not_points():
    fin, std = [], []
    for w in range(1, 11):                               # Dana scores more and loses more
        fin.append(("2024-25", w, "Marcus", "Dana", 1000.0, 999.0 if w < 9 else 5000.0))
        fin.append(("2025-26", w, "Tyler", "Jordan", 900.0, 900.0 if w == 1 else 800.0 if w < 9 else 901.0))
    for s in ("2024-25", "2025-26"):
        std += RB.standings_of(fin, s, 21)
    out = RB.season_records(std, fin, lambda s: 21, 0.5)
    best = [(e["manager"], e["wins"], e["losses"], e["ties"]) for e in out["best_season_record"]]
    assert best == [("Marcus", 8, 2, 0), ("Tyler", 7, 2, 1), ("Jordan", 2, 7, 1), ("Dana", 2, 8, 0)]   # a tie counts half
    assert [e["manager"] for e in out["worst_season_record"]] == ["Dana", "Jordan", "Tyler", "Marcus"]
    std[0] = dict(std[0], reg_wins=9)
    with pytest.raises(RB.RecordBookError, match="finals on file"):
        RB.season_records(std, fin, lambda s: 21, 0.5)


def test_more_points_break_a_tie_on_percentage():
    fin = [("2024-25", 1, "Marcus", "Dana", 100.0, 90.0), ("2024-25", 1, "Tyler", "Jordan", 300.0, 80.0)]
    out = RB.season_records(RB.standings_of(fin, "2024-25", 21), fin, lambda s: 21, 0.5)
    assert [e["manager"] for e in out["best_season_record"]] == ["Tyler", "Marcus", "Dana", "Jordan"]
    assert [e["manager"] for e in out["worst_season_record"]] == ["Jordan", "Dana", "Marcus", "Tyler"]


def test_a_season_in_progress_is_in_no_final_list_and_joins_once_it_is_over(world):
    out = _compute(world, 7)
    assert out["errors"] == {}
    finals = [k for k in out["lists"] if RB.kind(k) == "final"]
    assert len(finals) == 14 and set(RB.FINAL_KEYS["draft"]) <= set(finals)
    for k in finals:
        assert out["lists"][k] and all(e["season"] != CUR for e in out["lists"][k]), k
    done = _compute(world, 23, over=True)
    assert done["errors"] == {}
    assert any(e["season"] == CUR for k in finals for e in done["lists"][k])
    for k in finals:                                      # what they were before it ended: the same without it
        assert all(e["season"] != CUR for e in done["before"][k]), k


def test_garbage_time_is_every_season_by_share_with_a_minimum():
    g = []
    for s, p, low, n in (("2018-19", "Short", 12, 20), ("2018-19", "Many", 14, 60), ("2024-25", "Share", 12, 30)):
        g += [{"player_name": p, "manager": "Dana", "season": s, "week": 1, "date": "", "fantasy_points":
               10.0 if i < low else 25.0} for i in range(n)]
    out = RB.garbage_time(g)
    assert [(e["player_name"], e["under_15_count"], e["total_starts"]) for e in out] == [("Share", 12, 30), ("Many", 14, 60)]


def test_the_worst_game_needs_twenty_minutes_and_minutes_on_file():
    mins = {"Early Exit": 6, "Full Night": 31, "Zero Night": 28, "No Minutes": None}
    rows = [_row(p="Early Exit", fp=-4.5), _row(p="Full Night", fp=1.25), _row(p="No Minutes", fp=-9.0),
            _row(p="Zero Night", fp=0.0, inj=True), _row(p="Bench", fp=-8.0, slot="BN")]
    rows += [_row(p=f"Fine {i}", fp=20.0 + i) for i in range(9)]
    of = (lambda r: mins.get(r.player, 25))
    out, cover = RB.worst_games(rows, of)
    assert [e["player_name"] for e in out[:2]] == ["Zero Night", "Full Night"] and len(out) == 10
    assert not {"Early Exit", "No Minutes", "Bench"} & {e["player_name"] for e in out}
    assert cover == {"2024-25": [13, 1]}
    assert RB.unfloored_risk(rows, of, out) == {"2024-25": 1}          # counted, never shown


def test_the_four_matchup_lists():
    fin = [("2024-25", 1, "Marcus", "Dana", 1500.0, 1400.0), ("2024-25", 1, "Tyler", "Jordan", 900.0, 850.0),
           ("2024-25", 2, "Marcus", "Tyler", 1450.0, 1450.0), ("2024-25", 2, "Dana", "Jordan", 0.0, 0.0),
           ("2024-25", 22, "Jordan", "Dana", 1000.0, 1300.0)]          # a playoff week counts, as the week lists do
    out = RB.matchup_lists(fin)
    assert [(e["manager"], e["score"]) for e in out["most_points_in_loss"]] == [("Dana", 1400.0), ("Jordan", 1000.0),
                                                                                ("Jordan", 850.0)]
    assert [(e["manager"], e["score"]) for e in out["fewest_points_in_win"]][:2] == [("Tyler", 900.0), ("Dana", 1300.0)]
    assert [e["combined"] for e in out["highest_matchup"]] == [2900.0, 2900.0, 2300.0, 1750.0]
    assert out["lowest_matchup"][0]["combined"] == 1750.0 and sum(e["tied"] for e in out["highest_matchup"]) == 1


def test_a_keeper_counts_only_the_seasons_he_was_kept():
    g = [{"player_name": "Marcus Star", "manager": m, "season": s, "week": 1, "date": "", "fantasy_points": 50.0}
         for s, m in (("2020-21", "Marcus"), ("2021-22", "Marcus"), ("2022-23", "Marcus"), ("2022-23", "Dana"))]
    d = [{"season": s, "manager": "Marcus", "player_name": "Marcus Star", "is_keeper": True} for s in ("2021-22", "2022-23")]
    d.append({"season": "2022-23", "manager": "Tyler", "player_name": "Hurt Guy", "is_keeper": True})
    out, unmatched = RB.keepers(g, d)
    assert [(e["manager"], e["total_fp"], e["gp"], e["seasons_kept"]) for e in out] == [("Marcus", 100.0, 2, 2)]
    assert unmatched == 1


def test_the_career_minimum_printed_is_the_one_used():
    src = (ROOT / "scripts" / "backfill_player_records.py").read_text(encoding="utf-8")
    assert f"MIN_GP_CAREER = {RB.CAREER_MIN_GAMES}\n" in src
    assert f"MIN_GP_FPPG = {RB.GARBAGE_MIN_STARTS}\n" in src
    assert f"{RB.CAREER_MIN_GAMES}+ games" in RB.LISTS["career_fppg"][0]


def _stats(cur_blunders=(9, 1), last=23):
    A = {TF.PAST: TF.season_stats(TF.PAST, False), CUR: TF.season_stats(CUR, True)}
    for st in A.values():
        st["last_week"] = last
        for m in st["managers"]:
            for c in st["by_week"][m].values():
                c.update(blunders=0)
    A[TF.PAST]["by_week"]["Dana"][3]["blunders"] = 6
    A[TF.PAST]["values"]["Dana"]["blunders"] = 6
    A[CUR]["by_week"]["Tyler"][1]["blunders"], A[CUR]["by_week"]["Tyler"][2]["blunders"] = cur_blunders
    return A


def test_one_week_blunders_cover_every_season():
    rows = ts.week_records(_stats(), "blunders", through=1)
    assert [(r["season"], r["manager"], r["week"], r["value"]) for r in rows] == [(CUR, "Tyler", 1, 9), (TF.PAST, "Dana", 3, 6)]


def test_season_counts_run_to_the_recorded_week_and_rates_wait():
    A = _stats()
    by = {r["list"]: r["rows"] for r in ts.season_records(A, through=2)}
    top = by["blunders"][0]
    assert (top["season"], top["manager"], top["value"], top["final"], top["weeks"]) == (CUR, "Tyler", 10, False, 2)
    assert all(x["season"] != CUR for r in ts.SEASON_RECORDS if r[4] == "final" for x in by[r[1]])
    assert all(x["season"] != CUR for r in ts.season_records(A) for x in r["rows"])      # no recorded week: past only
    over = {r["list"]: r["rows"] for r in ts.season_records(_stats(last=6), through=6)}
    assert any(x["season"] == CUR and x["final"] for x in over["start_rate"])


# ---------------------------------------------------------------- the "New" card

def _book(lists, week=9, sections=None):
    """A record book with `lists`: {key: [new flag per rank]}."""
    rows = (lambda fl: [{"rank": str(i), "value": "1", "who": "Dana", "ctx": "x", "card": None, "player": "", "tip": None,
                         "new": f} for i, f in enumerate(fl, 1)])
    return RB.arrange({"week": week, "groups": [{"lists": [L._named(k, rows(v)) for k, v in lists.items()]}]})


def test_new_ones_first_then_by_rank():
    n = _book({"biggest_blowout": [False] * 6 + [True], "highest_weekly_score": [False, False, False, True],
               "closest_game": [True, False]})["new"]
    assert n["title"] == "New in the record book \u00b7 Week 9" and n["more"] == "Show all 3"
    assert [(r["badge"], r["label"]) for r in n["rows"]] == [("New record", "Closest game"), ("#4", "Highest week"),
                                                             ("#7", "Biggest blowout")]


def test_no_card_with_nothing_new_or_no_recorded_week():
    assert _book({"closest_game": [False]})["new"] is None
    assert _book({"closest_game": [True]}, week=None)["new"] is None


def test_an_entry_with_a_week_counts_only_in_the_latest_recorded_week():
    es = [{"season": CUR, "week": 7}, {"season": CUR, "week": 6}, {"season": "2024-25", "week": 7}]
    assert RB.new_in_week(es, CUR, 7) == [True, False, False] and RB.new_in_week(es, CUR, None) == [False] * 3


def test_a_running_total_counts_when_he_enters_or_reaches_first():
    h = (("player_name",), "gp")
    was = [{"player_name": n, "gp": g} for n, g in (("A", 50), ("B", 49), ("C", 30))]
    now = [{"player_name": n, "gp": g} for n, g in (("B", 52), ("A", 51), ("D", 33), ("C", 30))]
    assert RB.new_since(now, was, h) == [True, False, True, False]
    assert RB.new_since(was, was, h) == [False] * 3                    # there already: no news
    two = (("manager", "season"), "length")                            # a second streak in one season is its own entry
    s1 = [{"manager": "Dana", "season": CUR, "length": 5}]
    assert RB.new_since([{"manager": "Dana", "season": CUR, "length": 5}, {"manager": "Dana", "season": CUR, "length": 4}],
                        s1, two) == [False, True]


def test_the_week_before_is_the_log_without_the_last_week(world):
    a, b = _compute(world, 8), _compute(world, 9)
    assert b["before"]["career_total_fp"][0]["gp"] == a["before"]["career_total_fp"][0]["gp"] + 2
    one = _compute(world, 1)                                           # a season's Week 1: before it, no season
    assert one["errors"] == {}
    assert all(e["season"] != CUR for k in ("best_season_total_fp", "best_duo_season") for e in one["before"][k])


def test_team_counts_are_new_against_the_week_before():
    rows = (lambda ls: {x["key"]: [(r["who"], r["new"]) for r in x["rows"]] for x in ls})
    got = rows(tp.history_lists(_stats((3, 9)), 2))["team_season_blunders"]          # 3, then 12: past Dana's 6
    assert got[0] == ("Tyler", True) and not any(n for _w, n in got[1:])
    assert not any(n for _w, n in rows(tp.history_lists(_stats((9, 1)), 2))["team_season_blunders"])   # first already


# ---------------------------------------------------------------- the page

@pytest.fixture(scope="module")
def hub():
    from test_hub_v2 import synth_payload
    p = synth_payload()
    rec = p["v2"]["league_history"]["records"]
    r = dict(rec, groups=[dict(g, lists=[dict(x, rows=[dict(y, href="") for y in x["rows"]]) for x in g["lists"]])
                          for g in rec["groups"]])
    return p, rec, PL._records(r)


def test_every_list_is_in_its_section_with_a_holder_and_context(hub):
    _p, rec, h = hub
    shown = [x["key"] for g in rec["groups"] for x in g["lists"]]
    assert shown == [k for c in RB.CARDS for k in c[3]] and len(shown) == 70 and rec["skipped"] == []
    for g in rec["groups"]:
        assert g["info"], g["label"]
        for x in g["lists"]:
            for r in x["rows"]:
                assert r["value"] and r["who"] and r["ctx"], (x["key"], r)
    assert [k for k, _l in rec["sections"]] == ["weeks", "seasons", "players", "rookies", "moves", "awards"]
    assert "tiles" not in rec                                          # the four big tiles are gone
    assert "worst_manager_season" not in shown                         # Nick, 12-21: no "Fewest points" in a season


def test_every_season_total_prints_its_weeks_and_this_season_says_so_far(hub):
    _p, rec, _h = hub
    by = {x["key"]: x for g in rec["groups"] for x in g["lists"]}
    for k in by:
        if k.startswith("team_season_") or k.startswith(("best_manager_season", "worst_manager_season")):
            assert all(re.search(r"\b\d+ weeks?\b", r["ctx"]) for r in by[k]["rows"]), k
    live = [r["ctx"] for r in by["team_season_blunders"]["rows"] if r["ctx"].startswith(CUR)]
    assert live and all(c.startswith(f"{CUR} so far") for c in live)


def test_the_page_shows_the_holder_first_five_new_and_the_badges(hub):
    _p, rec, h = hub
    n = rec["new"]["rows"]
    assert len(n) == 7 and n[0]["badge"] == "New record"
    top, rest = h.split("data-rbrest hidden", 1)
    assert top.count("data-rbgo=") == 5 and rest.count("data-rbgo=") == 2 and ">Show all 7</button>" in h
    assert h.count('class="v2-rb-new"') >= len(n)
    s = re.search(r'<details data-rblist="closest_game">.*?</details>', h, re.S).group(0)
    head = s.split("</summary>")[0]
    assert " over " in head and "\u2013" in head and s.count('class="v2-lg-rec"') == 3
    assert re.findall(r'data-pane="(\w+)"', h) == [k for k, _l in rec["sections"]]


def test_the_section_is_in_the_route():
    assert "'#/league/history/records/'+key" in PL.JS and "rbSec(parts[2]" in PL.JS


def test_a_margin_is_the_gap_of_the_printed_scores():
    inp = {"records_alltime": {"closest_game_top10": [{"season": "2024-25", "week": 1, "winner": "Dana", "loser": "Tyler",
                                                       "margin": 1.95}]},
           "all_matchups": [{"season": "2024-25", "week": 1, "manager_a": "Tyler", "manager_b": "Dana", "score_a": 1000.04,
                             "score_b": 1001.99}], "weekly_scores": {}, "weeks": [], "season": CUR}
    out = L.with_record_book(inp, {"lists": {}, "details": {}, "errors": {}})
    assert out["records_alltime"]["closest_game_top10"][0]["margin"] == 2.0       # 1,002.0 - 1,000.0
    assert inp["records_alltime"]["closest_game_top10"][0]["margin"] == 1.95      # RECORDS' own entry untouched


# ---------------------------------------------------------------- one failure never takes the page down

def test_a_missing_minutes_file_costs_one_list(world):
    def none(_r):
        raise RB.RecordBookError("no minutes on this run")
    out = _compute(world, 7, minutes=none)
    assert list(out["errors"]) == ["worst_game_minutes"] and "worst_game_minutes" not in out["lists"]
    assert "best_keeper_value" in out["lists"] and "most_points_in_loss" in out["lists"]


def test_no_league_log_leaves_the_stored_lists_and_says_why(tmp_path):
    said = []
    base = {"season": CUR, "records_week": 7, "weeks": [], "all_standings": [], "all_drafts": [], "all_matchups": [],
            "draft_current": {}, "records_alltime": LF.records_alltime(), "weekly_scores": {}}
    rb = L.record_book_inputs(tmp_path, None, base, echo=said.append)
    assert rb["lists"] == {} and said and said[0].startswith("RECORD BOOK:")
    inp = LF.inputs(__import__("test_hub_v2").synth_payload())
    inp = L.with_record_book(dict(inp, records_alltime=dict(LF.records_alltime(), best_season_fppg_top10=[{"season": CUR}])),
                             rb)
    rec = L.records(inp, L.week_results(inp))
    shown = {x["key"] for g in rec["groups"] for x in g["lists"]}
    assert "highest_weekly_score" in shown and not shown & set(L.COMPUTED)        # RECORDS' own copy never stands in
    assert any("league log" in x for x in rec["skipped"])


def test_a_failed_season_count_leaves_the_rest(hub):
    import copy
    rec = copy.deepcopy(hub[1])
    tp.add_history_group(rec, {"2024-25": {}})
    shown = {x["key"] for g in rec["groups"] for x in g["lists"]}
    assert "highest_weekly_score" in shown and not any(k.startswith(tp.LIST_KEY) for k in shown)
    assert any(x.startswith("the season counts:") for x in rec["skipped"])
