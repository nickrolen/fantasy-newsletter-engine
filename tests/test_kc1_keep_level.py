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


def test_the_parts_add_up_to_his_chance():
    """Nick, 12-22: "Does it not add up to 100?"."""
    from itertools import permutations
    cs, sc, miss, why = _why()
    p = lambda rows: M.probabilities_from_scores({"Nick": rows}, 5, miss)["Nick"]
    base = [(c.player, s) for c, s in sc["Nick"]]
    for n, ch in p(base).items():
        w = why[("Nick", n)]
        assert [x["key"] for x in w] == ["start", *M.WHY_KEYS]
        assert sum(x["effect"] for x in w) == pytest.approx(ch, abs=1e-12)
    # P9's, the long way: every order of adding the four inputs, averaged
    k, c = M.load_params()["points"]["mid"]["coef"], cs[9]
    w = {x["key"]: x for x in why[("Nick", "P9")]}
    pts = {x: k[x] * (float(w[x]["value"]) - w[x]["typical"]) for x in ("skill", "age", "availability")}
    pts["status"] = k["undrafted"]
    at = lambda on: p([(a, b - sum(v for x, v in pts.items() if x not in on)) if a == "P9" else (a, b) for a, b in base])["P9"]
    assert w["start"]["effect"] == pytest.approx(at(()), abs=1e-12) and w["age"]["typical"] == 25.5
    tot = dict.fromkeys(pts, 0.0)
    for o in permutations(pts):
        for i, x in enumerate(o):
            tot[x] += (at(o[:i + 1]) - at(o[:i])) / 24
    assert all(w[x]["effect"] == pytest.approx(v, abs=1e-12) for x, v in tot.items())
    assert w["status"]["effect"] < 0
    assert next(x for x in why[("Nick", "P5")] if x["key"] == "status")["effect"] == pytest.approx(0, abs=1e-12)


def test_a_cup_winners_line_is_his_own():
    cs, sc, miss, _ = _why()
    w = M.why_table({"Nick": cs}, M.load_params(), sc, miss, {"Nick": 6})
    p6 = M.probabilities_from_scores({"Nick": [(c.player, s) for c, s in sc["Nick"]]}, 6, miss)["Nick"]
    assert sum(x["effect"] for x in w[("Nick", "P5")]) == pytest.approx(p6["P5"], abs=1e-12)


def test_the_printed_parts_add_up_to_the_printed_chance():
    cs, sc, miss, why = _why()
    num = lambda t: round(10 * float(t.replace("\u2212", "-").rstrip("%")))
    ch = M.probabilities_from_scores({"Nick": [(c.player, s) for c, s in sc["Nick"]]}, 5, miss)["Nick"]
    for c in cs:
        v = C.why_view({"why": why[("Nick", c.player)], "skill": c.skill}, M.pct(round(ch[c.player], 4)), None, "x", "X", "Nick")
        assert num(v["start"]) + sum(num(r["effect"]) for r in v["rows"]) == num(v["total"]) == num(M.pct(ch[c.player]))
    with pytest.raises(ValueError, match="add up to"):
        C.why_view({"why": why[("Nick", "P9")], "skill": cs[9].skill}, "88.0%", None, "x", "X", "Nick")


def test_the_cards_words():
    cs, sc, miss, why = _why()
    order = [{"rank": i + 1, "name": c.player, "card": c.player.lower(), "keep": f"{90 - 7 * i}.0%"} for i, c in enumerate(cs)]
    kp = {n: M.pct(sum(x["effect"] for x in w)) for (_m, n), w in why.items()}
    v = C.why_view({"why": why[("Nick", "P9")], "skill": cs[9].skill}, kp["P9"], {"line": 5, "order": order}, "p9", "P9", "Nick")
    assert v["title"] == f"Why {kp['P9']}" and v["total"] == kp["P9"] and [r["label"] for r in v["rows"]] == [
        "Scoring level", "Age", "Added during the season", "Games played"]
    assert v["rows"][3]["sub"] == "" and all(r["sub"] for r in v["rows"][:3])     # Nick, 12-26: no line under it
    assert v["level"] == ("Every NBA game counts: 22.4 FPPG in 69 games (2025-26), then 29.5 in 25 games this season. "
                          "This season carries 50.0% of it.")
    assert "P4's now, at 62.0%" in v["race"]
    v = C.why_view({"why": why[("Nick", "P1")], "skill": cs[1].skill}, kp["P1"], {"line": 5, "order": order}, "p1", "P1", "Nick")
    assert "first player outside" in v["race"] and "P5" in v["race"]
    assert C.why_view({}, "4.0%", None, "p9", "P9", "Nick") is None              # a payload from before KC1
