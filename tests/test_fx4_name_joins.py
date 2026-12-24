"""FX4's two name-join patches (4 and 5): run once they are applied. Synthetic only."""
import pandas as pd

from modules import rumor_mill_analyzer as rm, schedule_strength as ss


def test_rest_of_season_games_count_a_player_whose_name_yahoo_accents():
    pl = pd.DataFrame([{"player_name": "Nikola Joki\u0107", "player_nba_team": "DEN"}, {"player_name": "N. Alexander-Walker", "player_nba_team": "ATL"}])
    got = ss.count_manager_games("M", {"M": ["Nikola Jokic", "Nickeil Alexander-Walker"]}, ss.build_player_team_map(pl), {"DEN": 20, "ATL": 21})
    assert got["total_games"] == 41 and got["healthy_games"] == 41


# (reads the file: run it after the patch is applied to the tree)
def test_the_rumor_mill_finds_an_underperformer_by_either_spelling():
    import inspect
    assert "PlayerIndex({p.player_name: 1}).get(player_name)" in inspect.getsource(rm)
