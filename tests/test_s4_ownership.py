"""S4 job 1 (Nick, 12-01): a player card's History > Ownership shows the
current owner before his first logged game (Dyson Daniels, on Hayden's roster
from 11-30, listed only "Nick (draft)")."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.player_card_builder import _build_ownership_timeline  # noqa: E402

SK = "2026-27"
DRAFT_A = [{"season": SK, "manager": "Nick", "pick_number": 30, "round": 8, "is_keeper": False}]


def _g(date, mgr):
    return {"date": date, "manager": mgr}


def _season(tl, sk=SK):
    return [(e["manager"], e["acquired_via"]) for t in tl if t["season"] == sk for e in t["events"]]


def test_drafted_dropped_picked_up_and_no_game_yet_lists_both():
    games = [_g("2026-11-13", "Nick"), _g("2026-11-22", "Nick")]
    tl = _build_ownership_timeline("Dyson Daniels", [], games, DRAFT_A, [], SK, roster_manager="Hayden")
    assert _season(tl) == [("Nick", "draft"), ("Hayden", "waiver")]


def test_after_his_first_logged_game_the_same_list_once():
    games = [_g("2026-11-13", "Nick"), _g("2026-11-22", "Nick"), _g("2026-12-01", "Hayden")]
    with_roster = _build_ownership_timeline("Dyson Daniels", [], games, DRAFT_A, [], SK, roster_manager="Hayden")
    assert _season(with_roster) == [("Nick", "draft"), ("Hayden", "waiver")]
    assert with_roster == _build_ownership_timeline("Dyson Daniels", [], games, DRAFT_A, [], SK)   # as before


def test_a_player_with_no_change_is_unchanged():
    hist = [{"season_year": "2025-2026", "date": "2026-01-02", "manager": "Garrett"}]
    games = [_g("2026-10-25", "Nick"), _g("2026-11-29", "Nick")]
    before = _build_ownership_timeline("P", hist, games, DRAFT_A, [], SK)
    assert _build_ownership_timeline("P", hist, games, DRAFT_A, [], SK, roster_manager="Nick") == before
    assert _build_ownership_timeline("P", hist, games, DRAFT_A, [], SK, roster_manager=None) == before
    assert _season(before) == [("Nick", "draft")]


def test_a_traded_player_not_yet_played_for_his_new_team_reads_trade():
    games = [_g("2026-10-25", "Nick"), _g("2026-11-29", "Nick")]
    trades = [{"season": SK, "from_manager": "Nick", "to_manager": "Benton"}]
    tl = _build_ownership_timeline("P", [], games, DRAFT_A, trades, SK, roster_manager="Benton")
    assert _season(tl) == [("Nick", "draft"), ("Benton", "trade")]


def test_a_pickup_with_no_game_this_season_at_all():
    """Quickley, Nick's pickup on 11-30, had no game on any roster this season:
    the season now lists him; a same-owner re-pickup with no draft record is a
    pickup (a keeper has a draft record), never a guessed keeper."""
    hist = [{"season_year": "2025-2026", "date": "2026-03-01", "manager": "Nick"}]
    tl = _build_ownership_timeline("P", hist, [], [], [], SK, roster_manager="Nick")
    assert _season(tl) == [("Nick", "waiver")]
    assert tl[:-1] == _build_ownership_timeline("P", hist, [], [], [], SK)      # history untouched


def test_drafted_but_not_yet_played_reads_draft():
    tl = _build_ownership_timeline("P", [], [], DRAFT_A, [], SK, roster_manager="Nick")
    assert _season(tl) == [("Nick", "draft")]


def test_the_card_builder_reads_the_owner_from_rosters(tmp_path):
    """build_player_cards passes ROSTERS.json's owner (matched across spellings)."""
    from modules.player_card_builder import build_player_cards
    for d in ("data/historical", "config"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "config" / "ROSTERS.json").write_text(json.dumps(
        {"rosters": {"Hayden": ["Nikola Jokic"], "Nick": []}}), encoding="utf-8")
    name = "Nikola Jokić"                       # Yahoo's spelling on the card
    cards = build_player_cards([], tmp_path / "data", tmp_path / "config", tmp_path / "data" / "historical",
                               extra_players=[{"player_name": name, "manager": "Hayden"}],
                               nba={"lines": {name: None}, "notes": {name: "x"}})
    from modules.data_loader import CURRENT_SEASON
    assert [(t["season"], [(e["manager"], e["acquired_via"]) for e in t["events"]])
            for t in cards[0]["ownership_timeline"]] == [(CURRENT_SEASON, [("Hayden", "waiver")])]
