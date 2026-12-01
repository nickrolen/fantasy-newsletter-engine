"""Nick, 11-30: "we need SOMETHING to differentiate between days with exactly
10 starts, and days where there are 1, 2, or more idle games left on the
bench." Option A: "10" with "+2" under it (Team > Schedule's idle), on the
Advice / Team > Schedule grid (tests/test_ar1_advice_redesign.py) and on
Matchups > Starts left (here)."""

from modules.hub_v2 import page


def test_a_starts_left_cell_with_games_on_the_bench_shows_plus_n_under_the_starts():
    tip = {"h": "Tue 12-01 · LM", "b": "A, B", "f": "10 starts · 2 more with a game, on the bench"}
    h = page._cell({"n": "10", "b": 4, "tip": tip, "sub": "+2"})
    assert ">10<small class=\"v2-cell-sub\">+2</small></button>" in h and "v2-cell--sub" in h
    h0 = page._cell({"n": "10", "b": 4, "tip": tip, "sub": ""})
    assert "v2-cell-sub" not in h0 and "v2-cell--sub" not in h0

