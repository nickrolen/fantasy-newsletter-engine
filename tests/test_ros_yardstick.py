"""12-31: Rest of season counts matchups won once the title is out of play for a team, and wins print two decimals."""
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from modules import advice_goals as ag, advice_v2 as av
from modules.hub_v2 import advice_page as ap
from modules.hub_v2.text import signed_wins

ROS = ag.Goal("ros", "Rest of season", "", (11, 12, 13, 14, 15), ag.NIGHTLY, "rs_title")


def world(title, *, reg=True, values=None, monkeypatch=None):
    monkeypatch.setattr(av, "title_point_values", lambda inp, m: {11: 0.001} if values is None else values)
    return NS(stakes={"Nick": NS(rs_title=title, regular_season=reg)}, drop_config=NS(rs_weight=2.0, rs_little_left=0.05))


@pytest.mark.parametrize("title,values,want", [
    (0.30, None, "rs_title"), (0.05, None, "rs_title"), (0.0499, None, "wins"), (0.0, {}, "wins"),
    (1.0, {}, "wins"),                                       # he has won it: no week moves it either
])
def test_the_yardstick_is_the_floor_the_keeper_rule_already_uses(monkeypatch, title, values, want):
    inp = world(title, values=values, monkeypatch=monkeypatch)
    g = ag.yardstick(ROS, inp, "Nick")
    assert g.target == want and g.weeks == ROS.weeks and g.key == "ros"
    if want == "wins":
        assert ag.title_out(inp, "Nick") == ({"under": 0.05} if title < 0.05 else {"settled": True})


def test_only_rest_of_season_and_only_with_stakes(monkeypatch):
    inp = world(0.0, values={}, monkeypatch=monkeypatch)
    wk = replace(ROS, key="next2", target="wins", weeks=(11, 12))
    assert ag.yardstick(wk, inp, "Nick") is wk
    assert ag.yardstick(ROS, NS(stakes={}, drop_config=inp.drop_config), "Nick") is ROS       # raises later, as before
    assert ag.yardstick(ROS, world(0.0, reg=False, monkeypatch=monkeypatch), "Nick") is ROS


def test_the_weeks_are_the_regular_seasons_only():
    from modules import data_loader as dl
    import json
    from datetime import date, timedelta
    from pathlib import Path
    sch = json.loads((Path(__file__).parent.parent / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))
    wk = {}
    for w in sch["weeks"]:
        a, b = date.fromisoformat(w["start_date"]), date.fromisoformat(w["end_date"])
        wk[int(w["week"])] = [a + timedelta(k) for k in range((b - a).days + 1)]
    ros = next(g for g in ag.goals_for(11, wk) if g.key == "ros")
    assert ros.weeks == (11, 12, 13, 14, 15)


def test_wins_print_two_decimals_and_say_why():
    assert [signed_wins(x) for x in (0.137, -0.046, 0.004, -0.004, 0)] == ["+0.14", "\u22120.05", "0.00", "0.00", "0.00"]
    goal = {"key": "ros", "target": "wins", "weeks": [11, 12, 13, 14, 15]}
    assert ap._value(goal, {"target": 0.137}, True) == ("+0.14 wins", "Wks 11\u201315")
    assert ap.title_out_words({"under": 0.05}) == "your title odds are under 5%"
    assert ap.title_out_words({"settled": True}) == "the title race is settled"


def test_a_number_inside_the_noise_is_marked():
    import numpy as np
    wins = lambda p: ag.WeekDraws(11, np.array([1.0] * p + [0.0] * (100 - p)), 0.0, np.zeros(100), 0.0)   # noqa: E731
    g = replace(ROS, target="wins", weeks=(11,))
    assert ag.faint(g, {11: wins(51)}, {11: wins(50)}, 2.0) == {"faint": True}
    assert ag.faint(g, {11: wins(70)}, {11: wins(50)}, 2.0) == {}
    assert ag.faint(ROS, {11: wins(51)}, {11: wins(50)}, 2.0) == {}
