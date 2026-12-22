"""KC1 (Nick, 12-22): a keep chance's scoring level is his OVR's own estimate, and the card says why."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from modules import keepability_v3 as M, keeper_skill as KS, nba_prior as NP, nba_seasons, nba_drafts, ratings  # noqa: E402
from modules.hub_v2 import card as C  # noqa: E402

S = "2026-27"


@pytest.fixture(scope="module")
def hist():
    h = NP.History(nba_seasons.load(str(ROOT)), nba_seasons.stat_values(str(ROOT)), {})
    h.drafts = nba_drafts.load(str(ROOT))
    return h


def _c(name, age, **k):
    return NS(player=name, age=age, games=k.get("games", 0), fppg=k.get("fppg"), kept=k.get("kept", False),
              undrafted=k.get("undrafted", False), availability=k.get("availability", 0.9), draft_rank=None,
              skill=None, skill_level=None)


def _attach(hist, cs, games):
    KS.attach(NS(candidates=cs), S, hist, ratings._skill_ctx(hist, S, ratings.config()), games)
    return cs


def test_the_level_is_ovrs_estimate_and_never_the_rostered_average(hist):
    c = _attach(hist, [_c("Jared McCain", 22)], lambda c: (28, 23.1))[0]
    ov = ratings._skill_of("Jared McCain", S, 22, 28, 23.1, 30, hist, ratings._skill_ctx(hist, S, ratings.config()))
    assert c.skill_level == ov["E_ovr"] and c.skill_level < 25          # 36.0 before: the rostered average
    assert [s[0] for s in c.skill["seasons"]] == ["2024-25", "2025-26"]


def test_a_few_huge_games_move_a_proven_record_a_little(hist):
    lv = lambda g, f: _attach(hist, [_c("Dylan Harper", 20)], lambda c: (g, f))[0].skill_level
    assert 1.0 < lv(28, (25 * 29.5 + 3 * 55) / 28) - lv(25, 29.5) < 3.0


def test_an_unknown_name_is_an_undrafted_rookie_not_a_star(hist):
    c = _attach(hist, [_c("Nobody Atall", 24)], lambda c: (0, None))[0]
    assert c.skill["kind"] == KS.NO_RECORD and c.skill["rookie"] and c.skill_level < 15


def test_this_season_counts_every_nba_game_when_his_days_are_complete():
    act = {"first_day": "2026-10-20", "roster_names": {"A B": 1}, "extra_names": {}, "players": {"1": {"name": "A B", "days": {
        "2026-10-20": [30.0, 1], "2026-10-21": [0.0, 0], "2026-10-22": [10.0, 1]}}}}
    f = KS.live_games(act, "2026-10-22")
    assert f(_c("A B", 22, games=1, fppg=99.0)) == (2, 20.0)
    assert KS.live_games(act, "2026-10-23")(_c("A B", 22, games=1, fppg=99.0)) == (1, 99.0)      # a day missing
    assert f(_c("C D", 22, games=3, fppg=12.0)) == (3, 12.0)


def test_scoring_without_the_level_raises():
    with pytest.raises(ValueError, match="no scoring level"):
        M.FEATURES["skill"](_c("A B", 22), {})


def _why():
    params = M.load_params()
    cs = [_c(f"P{i}", 20 + i, kept=i < 4, undrafted=i > 7, availability=0.5 + i / 25) for i in range(12)]
    for i, c in enumerate(cs):
        c.skill_level = 50.0 - 2 * i
        c.skill = {"level": c.skill_level, "before": 20.0, "share": 0.5, "pick": 2, "kind": "history", "rookie": False,
                   "seasons": [["2025-26", 69, 22.392]], "games": 25, "fppg": 29.5}
    ros = {"Nick": cs}
    sc, miss = M.scores(ros, "mid", params)
    return cs, sc, miss, M.why_table(ros, params, sc, miss)


def test_each_effect_is_his_chance_minus_the_chance_with_that_one_thing_typical():
    cs, sc, miss, why = _why()
    p = lambda rows: M.probabilities_from_scores({"Nick": rows}, 5, miss)["Nick"]
    base = [(c.player, s) for c, s in sc["Nick"]]
    k = M.load_params()["points"]["mid"]["coef"]
    age = next(w for w in why[("Nick", "P5")] if w["key"] == "age")
    alt = [(n, s + k["age"] * (25.5 - 25) if n == "P5" else s) for n, s in base]
    assert age["typical"] == 25.5 and age["effect"] == pytest.approx(p(base)["P5"] - p(alt)["P5"], abs=1e-12)
    assert next(w for w in why[("Nick", "P5")] if w["key"] == "status")["effect"] == 0       # drafted: the usual case
    assert next(w for w in why[("Nick", "P9")] if w["key"] == "status")["effect"] < 0


def test_the_cards_words():
    cs, sc, miss, why = _why()
    order = [{"rank": i + 1, "name": c.player, "card": c.player.lower(), "keep": f"{90 - 7 * i}.0%"} for i, c in enumerate(cs)]
    v = C.why_view({"why": why[("Nick", "P9")], "skill": cs[9].skill}, "4.0%", {"line": 5, "order": order}, "p9", "P9", "Nick")
    assert v["title"] == "Why 4.0%" and [r["label"] for r in v["rows"]] == [
        "Scoring level", "Age", "Added during the season", "Games played"]
    assert v["level"] == ("Every NBA game counts: 22.4 FPPG in 69 games (2025-26), then 29.5 in 25 games this season. "
                          "This season carries 50.0% of it.")
    assert "P4's now, at 62.0%" in v["race"]
    v = C.why_view({"why": why[("Nick", "P1")], "skill": cs[1].skill}, "9%", {"line": 5, "order": order}, "p1", "P1", "Nick")
    assert "first player outside" in v["race"] and "P5" in v["race"]
    assert C.why_view({}, "4.0%", None, "p9", "P9", "Nick") is None              # a payload from before KC1
