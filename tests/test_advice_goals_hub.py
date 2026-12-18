"""Advice goals on the hub (claude/HANDOFF_ADVICE_GOALS_2026-11-24.md Part B,
C.6, D): the Starts tile counted like Team > Schedule, the picker, each
goal's cards, the switch, the parts. Synthetic only (the made-up league)."""

from copy import copy
from datetime import date

import pytest

import hub_5d2_world as W
import hub_v2_market_fixture as MF
from modules import advice_live as al
from modules.hub_v2 import ranges as R


# =============================================================================
# Part B: the Starts tile (one source: Team > Schedule's day_fill)
# =============================================================================

def _plain_av(av, m, roster, extra_info):
    """A real Availability (hub_state's own class) with m's roster replaced --
    an independent route to Team > Schedule's count."""
    a = copy(av)
    a.rosters = {**av.rosters, m: list(roster)}
    a.info = {**extra_info, **av.info}
    return a


def test_the_starts_tile_counts_like_team_schedule():
    w = W.world()
    src, fa_av, m = w["src"], w["fa_av"], "Marcus"
    days = list(w["wk_dates"][7])
    il = w["av"].il.get(m) or {}
    active = [n for n in w["next_av"].rosters[m] if n not in il]
    drop = active[-1]
    checked = 0
    for add in w["fa"][:6]:
        mv = {"add": add, "drop": drop, "to_il": None}
        ex = R.move_starts(src, fa_av, m, [], mv, days)
        delta, gained = 0, []
        for d in days:
            av = src.av_on(d)
            a = R.day_fill(av, m, d, src.light_max, src.standins, src.nba(d))
            roster = [n for n in av.rosters[m] if n != drop] + [add]
            plain = _plain_av(av, m, roster, fa_av.info)
            plain.grid_status = (lambda base, fa: (lambda n, d: fa.grid_status(n, d) if n == add
                                                   else base.grid_status(n, d)))(av, fa_av)
            b = R.day_fill(plain, m, d, src.light_max, src.standins, src.nba(d))
            x = b.starts[0] - a.starts[0]
            delta += x
            if x > 0:
                gained.append(d)
        assert (ex["delta"], ex["gained"]) == (delta, gained)
        checked += 1
    assert checked == 6


def test_the_starts_tile_names_the_days_and_explains_the_mean():
    t = al.starts_tile(0.6, {"delta": 1, "gained": [date(2026, 12, 5)], "lost": []})
    assert (t["label"], t["value"], t["sub"]) == ("Starts", "+1", "Sat 12-05")
    assert "Team \u203a Schedule" in t["tip"] and "Simulated: +0.6 starts." in t["tip"]
    assert al.STARTS_DISAGREE not in t["tip"]
    days = [date(2026, 12, d) for d in (1, 2, 3, 4, 5)]
    t = al.starts_tile(-0.2, {"delta": 5, "gained": days, "lost": []})
    assert t["sub"] == "Tue 12-01, Wed 12-02, Thu 12-03, +2 more" and al.STARTS_DISAGREE in t["tip"]
    t = al.starts_tile(0.0, {"delta": 0, "gained": [], "lost": []})
    assert (t["value"], t["sub"]) == ("0", "same days")


def test_points_come_first_and_the_reason_leads_with_points_for_a_better_player():
    t = al.v2_tiles({"dstarts": [0.2, 0.1], "dpts": [30.0, 31.0], "title_odds": 0.004, "title_label": "title odds"},
                    show_title=True)
    assert [x["label"] for x in t] == ["Points", "Exp. starts", "Title odds"]
    assert al.v2_why({"dstarts": [0.2, 0.1], "dpts": [30.0, 31.0]}, {"weeks": [7, 8]}).startswith(
        "+61.0 points over weeks 7\u20138, mostly a better player")
    assert "expected lineup starts" in al.v2_why({"dstarts": [1.5, 1.0], "dpts": [30.0, 31.0]}, {"weeks": [7, 8]})


# =============================================================================
# Part D: the picker and the cards
# =============================================================================

def test_moved_keeps_the_hubs_name_rules_for_an_accented_name():
    """11-25 (the reviewer, on the real state): Moved merged the player info into
    a plain dict, so a roster's "Luka Doncic" missed info's "Luka Dončić" and
    day_fill raised KeyError. The info must keep PlayerIndex's rules, as the
    Availability it wraps does."""
    from modules.data_loader import PlayerIndex
    from modules.hub_v2.ranges import Moved

    class _Av:
        rosters = {"M1": ["Luka Doncic", "A Player"]}
        il = {}
        info = PlayerIndex({"Luka Dončić": {"nba_team": "LAL", "positions": ["PG"], "proj_fppg": 50.0},
                            "A Player": {"nba_team": "BOS", "positions": ["C"], "proj_fppg": 30.0}})
        team_dates = {}

    class _Fa:
        info = {"Free Guy": {"nba_team": "NYK", "positions": ["SF"], "proj_fppg": 25.0}}

    mv = Moved(_Av(), _Fa(), "M1", [{"add": "Free Guy", "drop": "A Player"}])
    assert mv.info["Luka Doncic"]["nba_team"] == "LAL"
    assert mv.info["Free Guy"]["nba_team"] == "NYK"
    assert "Free Guy" in mv.rosters["M1"] and "A Player" not in mv.rosters["M1"]


# AR1 (11-30): the goals' picker and per-goal card panes became one team's chips over one list
# (hub_v2/advice_page.py); their tests (chips, far_public, failed goals, the parts, the 4b rules) are
# tests/test_ar1_advice_redesign.py's.


@pytest.mark.slow
def test_publish_makes_each_teams_advice_a_part_and_keeps_the_first_load(tmp_path):
    """AR1: each team's Advice page (the grid, the chips' lists, each move's grid) is one
    encrypted part; the first load carries none of it and stays under the target."""
    import json
    import re
    from test_hub_v2 import synth_payload, PASS, TERMS, GEN, _archive
    from test_hub_v2_players import synth_cards
    from modules.hub_v2 import publish as v2pub
    base, out = tmp_path / "base", tmp_path / "out"
    base.mkdir()
    e = _archive(base)
    p = synth_payload()
    p["v2"]["issue"]["file"] = e["enc"]
    p["newsletter"]["current"]["file"] = e["enc"]
    rep = v2pub.build(base, p, PASS, salt=b"\x09" * 16, out_dir=out, iterations=1000, terms=TERMS, now=GEN,
                      pictures=[], cards=synth_cards(p))
    assert set(rep["advice_team_parts"]) == set(p["v2"]["team_order"])
    assert all(n <= 60_000 for n in rep["advice_team_parts"].values())
    assert rep["served_bytes"] <= v2pub.target_bytes()
    inner = v2pub.open_inner(PASS, json.loads(re.search(r'id="hub-bundle">(.*?)</script>',
                                                        (out / "index.html").read_text(encoding="utf-8"),
                                                        re.S).group(1)))
    assert 'data-ar-chip="' not in inner["page"] and 'data-gday="' not in inner["page"].split("data-ar-shell")[1][:2000]
