"""FX5: the bug hunt's newsletter findings (claude/BUG_HUNT_C, D, E, B_2026-12-23).
Made-up league and numbers throughout; the findings are named by number."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import check_draft  # noqa: E402
import format_stats_report as fsr  # noqa: E402
import nl1b_fixture as fx  # noqa: E402
from modules import claim_check as cc, claim_facts as cf, nl_figures as nf, report_builder as rb  # noqa: E402

CFG = nf.config()

# =============================================================================
# C3: title odds and playoff odds are never one series
# =============================================================================


def _history(tmp_path, weeks):
    (tmp_path / "output").mkdir(exist_ok=True)
    rows = [{"run_id": f"r{w}", "produced_by": "generate_stats_report (publish)", "kind": "weekly_build", "week": w,
             "as_of": f"2027-01-{w:02d}T20:00:00-08:00", "engine": {}, "engine_key": "x", "seed": 1,
             "num_simulations": 10, "title_odds": o} for w, o in weeks.items()]
    (tmp_path / "output/title_odds_history.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_the_title_odds_figure_stops_when_the_report_holds_playoff_odds(tmp_path):
    rep = fx.report()
    _history(tmp_path, {fx.WEEK - 1: {"Marcus": 96.0, "Tyler": 3.0, "Dana": 0.5, "Jordan": 0.5}})
    rep["power_rankings"] = [{"manager": m, "title_odds": o} for m, o in zip(fx.M, (38.0, 27.0, 20.0, 15.0))]
    tp = nf.title_points(tmp_path, rep)
    c = nf.title_odds_path(CFG["library"]["title_odds_path"], rep, fx.TEAM, tp)
    assert c["eligible"] and c["measure"]["biggest_move"] == -58.0            # one race: the move is real
    rep["is_playoff_week"] = True                                             # the final week's report on
    assert nf.title_points(tmp_path, rep) == {"weeks": [], "series": {}}
    c = nf.title_odds_path(CFG["library"]["title_odds_path"], rep, fx.TEAM, tp)
    assert not c["available"] and not c["eligible"] and "playoffs" in c["why"]


def _last(tmp_path, week, playoff):
    (tmp_path / f"stats_report_week{week}.json").write_text(json.dumps(
        {"is_playoff_week": playoff, "power_rankings": [{"manager": "Dana", "title_odds": 96.0}]}), encoding="utf-8")


def test_last_weeks_odds_come_back_only_for_the_same_race(tmp_path):
    _last(tmp_path, 14, False)
    assert fsr.load_last_week_title_odds(15, tmp_path, playoff=True) == {}
    assert fsr.load_last_week_title_odds(15, tmp_path, playoff=False) == {"Dana": 96.0}
    _last(tmp_path, 15, True)
    assert fsr.load_last_week_title_odds(16, tmp_path, playoff=True) == {"Dana": 96.0}
    assert "load_last_week_title_odds(current_week, output_dir, bool(data.get(\"is_playoff_week\")))" in \
        (ROOT / "scripts/format_stats_report.py").read_text(encoding="utf-8")


def _section7(prev, playoff_round="pre_playoffs"):
    import collections
    data = {"power_rankings": [{"manager": "Dana", "team_name": "Night Shift", "record": "9-6", "title_odds": 38.0,
                                "rank": 1, "career_record": "1-1", "championships": 0}], "is_playoff_week": True}
    return fsr._format_section_7_playoff(data, collections.defaultdict(dict),
                                         {"seeds": {"Dana": 1}, "playoff_round": playoff_round}, prev)


def test_the_first_playoff_odds_say_there_is_nothing_to_compare():
    out = _section7({})
    assert "No movement to report" in out and "->" not in out
    assert "**Playoff Championship Odds Movement" in _section7({"Dana": 30.0}, "semifinals")
    assert "No movement to report" not in _section7({}, "semifinals")          # a missing report is not a new race


def test_the_first_playoff_odds_have_no_trend(monkeypatch):
    from types import SimpleNamespace as N
    from modules.data_loader import MANAGERS, Record
    each = lambda v: {m: v for m in MANAGERS}                                  # noqa: E731
    odds = N(title_odds=each(25.0), expected_record=each((8.0, 7.0, 0.0)), current_records=each(Record(8, 7, 0)),
             title_odds_delta=each(-58.0), magic_numbers={}, finish_distribution=each({}))
    monkeypatch.setattr(rb, "expected_standing", lambda r: 0.5)
    rows = rb.build_power_rankings(odds, {}, same_race=False)
    assert {(r["trend"], r["trend_value"]) for r in rows} == {(None, None)}
    assert {(r["trend"], r["trend_value"]) for r in rb.build_power_rankings(odds, {})} == {("down", 58.0)}
    assert "same_race=not (use_playoff_odds and week == regular_season_weeks)" in \
        (ROOT / "modules/report_builder.py").read_text(encoding="utf-8")


# =============================================================================
# C8: what a sentence says about its numbers
# =============================================================================
# Marcus beat Tyler 1,600.1 to 1,556.4; Dana beat Jordan 1,890.6 to 1,679.6.

def _league():
    st = {"win": lambda n: {"win_streak": n, "loss_streak": 0}, "loss": lambda n: {"win_streak": 0, "loss_streak": n}}
    rep = {"metadata": {"week": 8},
           "matchup_summaries": [
               {"manager_a": "Tyler", "manager_b": "Marcus", "score_a": 1556.4, "score_b": 1600.1},
               {"manager_a": "Dana", "manager_b": "Jordan", "score_a": 1890.6, "score_b": 1679.6}],
           "current_standings": [{"manager": m, "record": r} for m, r in
                                 (("Dana", "5-3"), ("Marcus", "4-4"), ("Jordan", "4-4"), ("Tyler", "3-5"))],
           "current_streaks": {"Dana": st["win"](1), "Marcus": st["win"](3), "Jordan": st["loss"](1), "Tyler": st["loss"](3)},
           "report_cards": [{"manager": m, "vs_projection": v} for m, v in
                            (("Dana", 5.1), ("Marcus", 2.0), ("Jordan", 5.9), ("Tyler", -1.8))],
           "team_stats": [{"manager": m, "points_per_start": v} for m, v in
                          (("Dana", 40.23), ("Marcus", 36.4), ("Jordan", 35.0), ("Tyler", 34.6))],
           "rosters": {"Dana": ["Ike Mbeki", "Rafael Quint"], "Marcus": ["Dev Okafor"], "Jordan": ["Cal Winters"],
                       "Tyler": ["Kade Moss"]},
           "best_worst": {"best": [{"player": "Ike Mbeki", "manager": "Dana", "fp": 70.9, "date": "2026-12-20"}]},
           "trades": [{"what": "trade: Dana sent Rafael Quint to Tyler"}],
           "record_book": {"best": [{"manager": "Jordan", "player": "Dev Okafor", "value": 90.5}]}}
    vocab = cc.Vocabulary(fx.M, fx.TEAM, {}, ["Ike Mbeki", "Rafael Quint", "Dev Okafor", "Cal Winters", "Kade Moss"])
    return rep, vocab, cc.build_pool(vocab, [("r", rep)], [])


def _claims(sentence, head="**A block**"):
    rep, vocab, pool = _league()
    found, un = cf.check(f"### **1. Matchup Summaries**\n\n{head}\n\n{sentence}\n", pool, vocab, rep)
    return [f.token for f in found], [f.sentence for f in un]


@pytest.mark.parametrize("sentence, why", [
    ("Tyler beat Marcus by 43.7.", "Marcus beat Tyler"),
    ("Marcus fell to Tyler.", "Marcus beat Tyler"),
    ("Marcus beat Jordan.", "didn't play each other"),
    ("Dana beat Jordan by 43.7.", "the margin was 211.0"),
    ("Dana lost by 211.0.", "Dana won"),
    ("Zone Defense scored 1,600.1.", "Marcus's score"),
    ("Kade Moss scored 70.9.", "no source gives Kade Moss 70.9"),
    ("Ike Mbeki scored 70.9 on Dec 16.", "wasn't on Dec 16"),
    ("Dana's Dev Okafor was quiet.", "Dev Okafor is Marcus's"),
    ("Jordan's Dev Okafor was quiet.", "Dev Okafor is Marcus's"),          # the record book is another season
    ("Tyler moved to 4-4.", "Tyler is 3-5"),
    ("Marcus is alone in first.", "tied for 2"),
    ("Dana is tied for first.", "place is 1"),
    ("Tyler has lost 5 straight.", "lost 3 straight"),
    ("Tyler's 34.6 points per start were the best of the four.", "not the best of the four"),
    ("Tyler's starters finished 1.8% above projection.", "1.8% below projection"),
    ("Dana traded Ike Mbeki to Marcus.", "no source has a trade of Ike Mbeki"),
])
def test_a_sentence_the_report_contradicts_is_a_finding(sentence, why):
    found, _ = _claims(sentence)
    assert found and any(why in t for t in found), found


@pytest.mark.parametrize("sentence", [
    "Marcus beat Tyler by 43.7.", "Tyler lost to Marcus.", "Glass Cannons edged Zone Defense 1,600.1 to 1,556.4.",
    "Dana won by 211.0.", "Ike Mbeki scored 70.9 on Dec 20.", "Dana's Ike Mbeki was loud.", "Tyler moved to 3-5.",
    "Dana is alone in first at 5-3.", "Marcus is tied for second.", "Tyler has lost 3 straight.",
    "Tyler's 34.6 points per start were the lowest of the four.", "Tyler's starters finished 1.8% below projection.",
    "Dana traded Rafael Quint to Tyler.", "Both teams beat their projection by 10.0%.",
    "Dana's 5.1% is the second-best mark of the four.", "The rest is opinion: Tyler deserved better.",
])
def test_a_true_or_unreadable_sentence_is_not_a_finding(sentence):
    assert _claims(sentence)[0] == []


@pytest.mark.parametrize("sentence", [
    "Tyler beat Marcus last season.", "Jordan is the reigning champion.", "Kade Moss returns on Monday.",
    "Tyler has won 8 straight in this matchup.", "Dana beat Jordan, and he is alone in third.",
])
def test_what_the_check_cant_settle_is_listed_and_is_not_a_finding(sentence):
    found, un = _claims(sentence)
    assert found == [] and un == [sentence]


def test_a_report_cards_own_line_is_about_its_manager():
    head = "**Jordan (Fast Break Bros) -- B+**"
    assert _claims("*Record: 4-4 | Lost to Dana by 211.0*", head) == ([], [])
    assert any("did not lose to Dana" in t for t in _claims("*Record: 4-4 | Lost to Dana by 211.0*",
                                                            "**Marcus (Glass Cannons) -- B+**")[0])


def test_the_words_no_longer_promise_every_claim():
    meta = {"sources": ["r"], "unchecked": [cc.Finding("unchecked", 1, 3, "", "Kade Moss returns on Monday.")]}
    text = check_draft.render([], 8, meta)
    assert "**No findings.**" in text and "It can't tell whether the rest" in text and "Clean" not in text
    assert "## Not checked, for you to read (1)" in text and "- S1 L3: Kade Moss returns on Monday." in text
    f = [cc.Finding(cf.KIND, 1, 3, "Marcus beat Tyler", "Tyler beat Marcus.")]
    assert "Sentences the report contradicts (1)" in check_draft.render(f, 8, meta)
    from modules import auto_newsletter as an
    out = "\n".join(an.status_lines({"unchecked": ["S1 L3: Kade Moss returns on Monday."]}, {"cap": 1.0}, 0.0))
    assert "**Claim check:** no findings" in out and "Kade Moss returns on Monday." in out and "clean" not in out


# =============================================================================
# E2, E8, E9: a card's record book, how he was acquired, this season's trades
# =============================================================================

from modules import player_card_builder as pcb  # noqa: E402

SK = "2026-27"


def test_a_record_shows_the_number_its_list_is_ranked_by():
    at = {"career_total_fp_top10": [{"player_name": "Dev Okafor", "total_fp": 12345.6, "fppg": 46.8, "season": "all-time"}],
          "best_season_fppg_top10": [{"player_name": "Dev Okafor", "total_fp": 3000.0, "fppg": 51.2, "season": SK}],
          "most_fp_single_week_top10": [{"player_name": "Dev Okafor", "weekly_fp": 301.5, "season": SK}],
          "best_pickup_top10": [{"player_name": "Dev Okafor", "par": 700.1, "season": SK}],
          "biggest_draft_steal_top10": [{"player_name": "Dev Okafor", "fppg": 43.6, "delta": 9.2, "season": "2025-26"}],
          "best_duo_week_top10": [{"player1": "Dev Okafor", "player2": "Ike Mbeki", "combined_fp": 1.0}]}
    got = {r["record"]: r["value"] for r in pcb._find_record_book_appearances("Dev Okafor", at)}
    assert got == {"Career Total FP": 12345.6, "Best Season FPPG": 51.2, "Most FP in a Single Week": 301.5,
                   "Best Pickup (PAR)": 700.1, "Biggest Draft Steal (FPPG)": 9.2}
    with pytest.raises(KeyError, match="RECORD_BOOK_VALUES has no field"):
        pcb._find_record_book_appearances("Dev Okafor", {"a_new_list_top10": [{"player_name": "Dev Okafor", "x": 1}]})


def test_every_labelled_player_record_has_its_field():
    pairs = {k for k in pcb.RECORD_BOOK_LABELS if k.startswith("best_duo")} | {"draft_of_year"}    # no one player
    assert set(pcb.RECORD_BOOK_LABELS) - pairs <= set(pcb.RECORD_BOOK_VALUES)


def _hist(*seasons, mgr="Dana", day="10-25"):
    return [{"season_year": s, "manager": mgr, "date": f"{s[:4]}-{day}"} for s in seasons]


def _via(tl):
    return {t["season"]: [e["acquired_via"] for e in t["events"]] for t in tl}


def test_only_a_keeper_pick_makes_a_keeper():
    """Same manager as last season and an early first game used to read "keeper"."""
    kept = [{"season": "2025-26", "manager": "Dana", "is_keeper": True}]
    tl = pcb._build_ownership_timeline("P", _hist("2024-25", "2025-26"), [], kept, [], SK)
    assert _via(tl) == {"2024-25": ["waiver"], "2025-26": ["keeper"]}
    tl = pcb._build_ownership_timeline("P", _hist("2024-25", "2025-26"), [], [], [], SK)
    assert _via(tl)["2025-26"] == ["waiver"]
    trade = [{"season": "2025-26", "from_manager": "Tyler", "to_manager": "Dana"}]
    tl = pcb._build_ownership_timeline("P", _hist("2024-25", "2025-26"), [], [], trade, SK)
    assert _via(tl)["2025-26"] == ["trade"]


def test_a_season_with_no_draft_list_says_nothing_it_doesnt_know():
    have = {"2017-18", "2019-20"}
    early = pcb._build_ownership_timeline("P", _hist("2018-19"), [], [], [], SK, draft_seasons=have)
    late = pcb._build_ownership_timeline("P", _hist("2018-19", day="12-20"), [], [], [], SK, draft_seasons=have)
    listed = pcb._build_ownership_timeline("P", _hist("2019-20"), [], [], [], SK, draft_seasons=have)
    assert (_via(early), _via(late), _via(listed)) == ({"2018-19": [""]}, {"2018-19": ["waiver"]}, {"2019-20": ["waiver"]})


def test_a_card_finds_his_draft_pick_and_the_picks_in_his_trade(tmp_path):
    """The whole builder: Yahoo's accents in this season's draft, and picks that live in TRADES.json."""
    cfg, dat = tmp_path / "config", tmp_path / "data"
    (dat / "historical").mkdir(parents=True)
    cfg.mkdir()

    def put(p, o):
        p.write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")
    put(cfg / "ROSTERS.json", {"rosters": {"Garrett": ["Luka Testic"]}})
    put(cfg / "RECORDS.json", {})
    put(cfg / "DRAFT_PICKS_CURRENT.json", {"picks": [
        {"season": SK, "player_name": "Luka Test\u00edc", "manager": "Nick", "pick_number": 40, "round": 10,
         "is_keeper": True}]})
    put(cfg / "TRADES.json", {"trades": [
        {"date": "2026-12-21", "side_a": {"manager": "Nick", "sent_players": ["Luka Testic"], "sent_picks": ["2027 3rd (Nick)"]},
         "side_b": {"manager": "Garrett", "sent_players": ["Cal Winters"], "sent_picks": ["2027 4th (Garrett)"]}}]})
    put(dat / "historical/all_trades.json", [])
    card, = pcb.build_player_cards([{"player_name": "Luka Testic", "manager": "Garrett", "age": 25, "pos_group": "G"}],
                                   dat, cfg, dat / "historical", current_season_key=SK,
                                   nba={"lines": {"Luka Testic": None}, "notes": {"Luka Testic": "none"}})
    assert [(d["season"], d["is_keeper"], d["round"]) for d in card["draft_history"]] == [(SK, True, 10)]
    t, = card["trade_history"]
    assert t["received_back"] == ["Cal Winters", "Garrett's 2027 4th"]
    assert [(p["pick"], p["from_manager"]) for p in t["picks"]] == [("Garrett's 2027 4th", "Garrett"), ("Nick's 2027 3rd", "Nick")]


# =============================================================================
# B19, C15, C22: what a figure prints
# =============================================================================

def _two(sa, sb):
    return {"metadata": {"week": 8}, "matchup_summaries": [
        {"manager_a": "Dana", "manager_b": "Tyler", "score_a": sa, "score_b": sb}]}


def test_a_margin_is_the_difference_of_the_two_printed_scores():
    """1,599.75 and 1,556.05 print as 1,599.8 and 1,556.0: 43.8 on the hub, 43.7 in the issue."""
    mu, = nf.matchups(_two(1599.75, 1556.05))
    assert (nf.pts(mu["score_a"]), nf.pts(mu["score_b"]), mu["margin_text"]) == ("1,599.8", "1,556.0", "43.8")
    assert mu["margin"] == pytest.approx(43.7)                               # what decides is still the scores
    assert nf.matchups(_two(1500.04, 1500.02))[0]["margin_text"] == "0.02"   # never "won by 0.0"
    lost = {m: {"points_lost": 50.0, "starts_lost": 2, "missed": 2, "unvalued": 0, "players": []} for m in ("Dana", "Tyler")}
    c = nf.injury_cost(mu, CFG["library"]["injury_cost"], fx.TEAM, lost)
    assert "more than the 43.8 margin" in c["finding"] and "was 43.8" in c["aria"] and c["data"]["margin_text"] == "43.8"
    assert "missed games cost" in c["finding"] and "injur" not in c["finding"] + c["caption"]          # C22: rest counts too


def test_the_writers_margin_is_the_hubs():
    src = (ROOT / "scripts/format_stats_report.py").read_text(encoding="utf-8")
    assert "- Margin: {_margin(matchup['score_a'], matchup['score_b'])}" in src and "matchup['margin']:.1f" not in src


def test_two_rates_that_print_the_same_are_no_finding():
    rep = _two(1600.0, 1500.0)
    rep["team_stats"] = [{"manager": "Dana", "starts": 50, "points_per_start": 36.21},
                         {"manager": "Tyler", "starts": 40, "points_per_start": 36.24}]
    mu, = nf.matchups(rep)
    c = nf.starts_vs_rate(mu, CFG["library"]["starts_vs_rate"], rep, fx.TEAM)
    assert not c["eligible"] and c["finding"] == ""
    rep["team_stats"][1]["points_per_start"] = 36.31
    assert "36.3 to 36.2" in nf.starts_vs_rate(mu, CFG["library"]["starts_vs_rate"], rep, fx.TEAM)["finding"]


# =============================================================================
# B15: a negative game is a game
# =============================================================================

def test_a_game_below_zero_is_a_game_under_twenty():
    import backfill_player_records as b
    games = [{"season": SK, "week": 3, "date": f"2026-11-{d:02d}", "manager": "Dana", "player_name": "Cal Winters",
              "fantasy_points": fp} for d, fp in enumerate([-4.5, 0.0, 12.0, 19.0] + [30.0] * 18, 1)]
    out = b.compute_expanded_leaderboards(games)
    week, = out["most_sub20_games_week_top10"]
    assert (week["count"], week["total_games"]) == (3, 21)                    # a 0.0 is a game he didn't play
    season, = out["most_games_under_20_top10"]
    assert (season["under_20_count"], season["total_starts"]) == (3, 21)
