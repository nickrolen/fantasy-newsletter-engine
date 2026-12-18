"""G0: trade and draft grades (modules/grades.py) -- made-up data only, except
the one @real back-test at the end. Accuracy first (Nick, 12-04): every
number is recounted here by hand, a line's numbers are its chips', and a
missing config rule raises.

The synthetic league: Marcus, Tyler, Dana, Jordan."""
from __future__ import annotations

import copy
import math

import pytest

from modules import grades as G

M = "−"
RULES = {
    "keeper_credit_points": 500,
    "trade_weights": {"season_points": 1.0, "picks": 1.0, "money_points_per_dollar": 1.0},
    "letters": [["A+", 95], ["A", 88], ["A" + M, 80], ["B+", 70], ["B", 58], ["B" + M, 46], ["C+", 36],
                ["C", 26], ["C" + M, 18], ["D+", 12], ["D", 7], ["D" + M, 3], ["F", 0]],
    "manager_draft": "mean_z",
    "preseason_projection": {},
}
A, B = 2000.0, -600.0                      # a made-up draft_values total_fp curve


def cfg_with(g):
    return {"grades": g}


def table(lines):
    return {"measures": {"total_fp": {"curve": {"a": A, "b": B, "form": "a + b * ln(round)"}}}, "lines": lines}


# =============================================================================
# 1. config: every key required, nothing defaulted
# =============================================================================

def test_rules_accepts_the_full_block():
    assert G.rules(cfg_with(copy.deepcopy(RULES)))["manager_draft"] == "mean_z"


def test_rules_refuses_a_missing_block():
    with pytest.raises(G.GradesConfigError, match="no grades block"):
        G.rules({})


@pytest.mark.parametrize("key", ["keeper_credit_points", "trade_weights", "letters", "manager_draft",
                                 "preseason_projection"])
def test_rules_refuses_a_missing_key(key):
    g = copy.deepcopy(RULES)
    del g[key]
    with pytest.raises(G.GradesConfigError, match=key):
        G.rules(cfg_with(g))


@pytest.mark.parametrize("key", G.TRADE_WEIGHT_KEYS)
def test_rules_refuses_a_missing_weight(key):
    g = copy.deepcopy(RULES)
    del g["trade_weights"][key]
    with pytest.raises(G.GradesConfigError, match=key):
        G.rules(cfg_with(g))


@pytest.mark.parametrize("letters,msg", [
    ([["A", 50], ["B", 60], ["F", 0]], "fall strictly"),
    ([["A", 50], ["F", 5]], "percentile 0"),
    ([["A", 50], ["A", 0]], "repeats"),
    ([["A", 50]], "at least two"),
])
def test_rules_refuses_a_bad_letter_scale(letters, msg):
    g = copy.deepcopy(RULES)
    g["letters"] = letters
    with pytest.raises(G.GradesConfigError, match=msg):
        G.rules(cfg_with(g))


def test_rules_refuses_an_unknown_manager_draft_method():
    g = copy.deepcopy(RULES)
    g["manager_draft"] = "sum"
    with pytest.raises(G.GradesConfigError, match="manager_draft"):
        G.rules(cfg_with(g))


def test_the_real_config_has_a_valid_block():
    from modules.data_loader import _LEAGUE_CONFIG
    g = G.rules(_LEAGUE_CONFIG)
    assert g["letters"][0][0] == "A+" and g["letters"][-1] == ["F", 0]


# =============================================================================
# 2. the letter scale
# =============================================================================

def test_percentile_counts_ties_half():
    ref = [1.0, 2.0, 2.0, 3.0]
    assert G.percentile(2.0, ref) == pytest.approx(100 * (1 + 0.5 * 2) / 4)
    assert G.percentile(0.0, ref) == 0.0 and G.percentile(9.0, ref) == 100.0


def test_letter_takes_the_first_cut_reached():
    cuts = RULES["letters"]
    assert G.letter(100, cuts) == "A+" and G.letter(95, cuts) == "A+" and G.letter(94.9, cuts) == "A"
    assert G.letter(50, cuts) == "B" + M and G.letter(0, cuts) == "F"


def test_twenty_values_spread_over_the_scale_by_percentile():
    vals = [float(i) for i in range(20)]
    got = [G.letter(G.percentile(v, vals), RULES["letters"]) for v in vals]
    assert got[0] == "F" and got[-1] == "A+"
    # percentile of i is (i + 0.5) * 5: i = 10 -> 52.5 -> B-
    assert got[10] == "B" + M


# =============================================================================
# 3. draft picks: points against the slot curve, by hand
# =============================================================================

LINES = [   # one made-up draft, 2 rounds of 4 (the Synthetic league)
    {"season": "2030-31", "round": 1, "pick_number": 1, "manager": "Marcus", "player": "Corwin Hale", "starts": 74, "fp": 3412.0},
    {"season": "2030-31", "round": 1, "pick_number": 2, "manager": "Tyler", "player": "Tobin Ashgrove", "starts": 70, "fp": 1986.0},
    {"season": "2030-31", "round": 1, "pick_number": 3, "manager": "Jordan", "player": "Rylan Banfield", "starts": 41, "fp": 544.0},
    {"season": "2030-31", "round": 1, "pick_number": 4, "manager": "Dana", "player": "Pax Pembry", "starts": 76, "fp": 2105.0},
    {"season": "2030-31", "round": 2, "pick_number": 5, "manager": "Marcus", "player": "Ezra Quill", "starts": 78, "fp": 2220.0},
    {"season": "2030-31", "round": 2, "pick_number": 6, "manager": "Tyler", "player": "Lorne Vasquez", "starts": 72, "fp": 1701.0},
    {"season": "2030-31", "round": 2, "pick_number": 7, "manager": "Jordan", "player": "Jory Wilde", "starts": 66, "fp": 1240.0},
    {"season": "2030-31", "round": 2, "pick_number": 8, "manager": "Dana", "player": "Theo Wingate", "starts": 80, "fp": 2054.0},
]
KEPT = {"2030-31": {"Corwin Hale": ("Marcus", 8), "Theo Wingate": ("Tyler", 9)}}   # Wingate traded, kept by Tyler


def _picks(rules=RULES, kept=KEPT):
    return G.grade_picks(G.pick_rows(table(LINES), kept, {"2030-31": lambda n: n}, rules, lambda s, r: 4), rules)


def test_slot_position_spans_the_round():
    assert G.slot_position(1, 1, 4) == 0.625 and G.slot_position(1, 4, 4) == 1.375
    assert G.slot_position(3, 2, 4) == 2.875


def test_expected_by_hand_at_the_slot_and_at_the_round():
    assert G.expected(table([]), 2, 3, 4) == pytest.approx(A + B * math.log(2 - 0.5 + 2.5 / 4))
    assert G.expected(table([]), 2) == pytest.approx(A + B * math.log(2))


def test_a_pick_by_hand():
    p = {x["player"]: x for x in _picks()}["Ezra Quill"]          # 2.01, not kept
    exp = A + B * math.log(2 - 0.5 + 0.5 / 4)                     # t = 1.625
    assert p["slot"] == "2.01" and p["j"] == 1
    assert p["expected"] == pytest.approx(exp)
    assert p["vs_slot"] == pytest.approx(2220.0 / exp - 1)
    assert p["kept"] is False and p["keeper_credit"] == 0
    assert p["value"] == pytest.approx(2220.0 - exp)


def test_a_kept_pick_gets_the_credit_even_if_another_manager_kept_him():
    p = {x["player"]: x for x in _picks()}["Theo Wingate"]         # 2.04, Dana's pick, kept by Tyler
    exp = A + B * math.log(1.5 + 3.5 / 4)
    assert p["kept"] is True and p["kept_by"] == "Tyler" and p["keeper_round"] == 9
    assert p["value"] == pytest.approx(2054.0 - exp + 500)


def test_keepers_not_chosen_yet_are_pending_not_no():
    ps = _picks(kept={"2030-31": None})
    assert all(p["kept"] is None and p["keeper_credit"] == 0 for p in ps)


def test_a_round_short_of_picks_raises():
    with pytest.raises(G.GradesError, match="round 2"):
        G.pick_rows(table(LINES[:7]), KEPT, {"2030-31": lambda n: n}, RULES, lambda s, r: 4)


def test_pick_letters_are_percentiles_of_the_graded_picks():
    ps = _picks()
    vals = [p["value"] for p in ps]
    for p in ps:
        assert p["letter"] == G.letter(G.percentile(p["value"], vals), RULES["letters"])
    best = max(ps, key=lambda p: p["value"])
    assert best["letter"] == G.letter(100 * 7.5 / 8, RULES["letters"])


def test_a_managers_draft_by_hand():
    ps = _picks()
    out = {(m["manager"]): m for m in G.manager_drafts(ps, RULES)}
    vals = [p["value"] for p in ps]
    mu = sum(vals) / 8
    sd = math.sqrt(sum((v - mu) ** 2 for v in vals) / 7)
    mine = [p["value"] for p in ps if p["manager"] == "Marcus"]
    z = (sum(mine) / 2 - mu) / (sd / math.sqrt(2))
    m = out["Marcus"]
    assert m["z"] == pytest.approx(z)
    assert m["pct"] == pytest.approx(100 * 0.5 * (1 + math.erf(z / math.sqrt(2))))
    assert m["letter"] == G.letter(m["pct"], RULES["letters"])
    assert m["picks"] == 2


def test_a_managers_draft_line_equals_its_chips():
    for m in G.manager_drafts(_picks(), RULES):
        chip_nums = {x for c in m["chips"] for x in G.numbers_in(c["text"])}
        for x in G.numbers_in(m["line"]):
            assert x in chip_nums, (x, m["line"], [c["text"] for c in m["chips"]])
        beat = [c for c in m["chips"] if c["key"] == "beat"][0]
        assert f"{beat['value']} of {m['picks']} picks beat their slot" in m["line"]


# =============================================================================
# 4. trades: a side's season points recounted by hand from the logs
# =============================================================================

def row(day, mgr, player, fp, started=True, week=3, had_game=True, injured=False):
    return {"date": day, "manager": mgr, "player_name": player, "fantasy_points": fp, "started": started,
            "week": week, "had_game": had_game, "is_injured": injured}


ROWS = [
    # Quill: Dana's before the trade, Marcus's from 2031-01-19
    row("2031-01-12", "Dana", "Ezra Quill", 40.0),
    row("2031-01-19", "Marcus", "Ezra Quill", 41.5),
    row("2031-01-20", "Marcus", "Ezra Quill", 30.25),
    row("2031-01-21", "Marcus", "Ezra Quill", 22.0, started=False),           # benched: no
    row("2031-01-22", "Marcus", "Ezra Quill", 0.0, injured=True),             # the 0.0 injured row: no
    row("2031-03-30", "Marcus", "Ezra Quill", 55.0, week=22),                 # past the regular season: no
    row("2031-01-25", "Tyler", "Ezra Quill", 33.0),                           # re-traded away: Tyler's, not Marcus's
    # Rookwood: Marcus's before, Dana's after
    row("2031-01-18", "Marcus", "Rafe Rookwood", 25.0),
    row("2031-01-19", "Dana", "Rafe Rookwood", 18.0),
    row("2031-01-24", "Dana", "Rafe Rookwood", 21.75),
    row("2031-01-26", "Dana", "Nolan Drummel", 99.0),                         # not in the trade
]


def test_side_points_by_hand():
    pts, n = G.side_points(ROWS, "Marcus", {"Ezra Quill"}, "2031-01-19", 21)
    assert (pts, n) == (41.5 + 30.25, 2)
    pts, n = G.side_points(ROWS, "Dana", {"Rafe Rookwood"}, "2031-01-19", 21)
    assert (pts, n) == (18.0 + 21.75, 2)


def _side(me, other, keepers=None, picks=None, money=None, titles=None, rules=RULES):
    got = {"Marcus": {"Ezra Quill"}, "Dana": {"Rafe Rookwood"}}
    pts = {"Marcus": 71.75, "Dana": 39.75}
    return G.trade_side({}, me, other, got=got, points=pts, keepers=keepers,
                        picks=picks or {"Marcus": [], "Dana": []}, money=money, titles=titles or {}, rules_=rules)


def test_a_trade_side_by_hand_with_every_part():
    keepers = {"Marcus": ["Ezra Quill"], "Dana": []}
    picks = {"Marcus": [(1500.0, "Dana's 2031 2nd → Bram Ivesdale", True)],
             "Dana": [(0.0, "Marcus's 2019 3rd (not valued)", False)]}
    money = {"Marcus": 225.0, "Dana": -75.0}
    titles = {"Marcus": (True, True), "Dana": (False, False)}
    s = _side("Marcus", "Dana", keepers, picks, money, titles)
    by = {c["key"]: c["value"] for c in s["chips"]}
    assert by == {"points": pytest.approx(32.0), "keepers": 500.0, "picks": 1500.0, "money": 225.0}
    assert s["value"] == pytest.approx(32.0 + 500 + 1500 + 225)
    o = _side("Dana", "Marcus", keepers, picks, money, titles)
    assert {c["key"]: c["value"] for c in o["chips"]} == {"points": pytest.approx(-32.0), "keepers": -500.0,
                                                           "picks": -1500.0, "money": -75.0}
    assert "Marcus kept Ezra Quill" in o["line"] and "Kept: none " + M + "500.0" in [c["text"] for c in o["chips"]]
    assert s["line"].startswith("Ezra Quill: +32.0 season points against what he gave up; kept Ezra Quill; picks +1,500.0")
    assert s["line"].endswith("League and Playoff Champion that season.")


def test_weights_multiply_their_parts():
    r = copy.deepcopy(RULES)
    r["trade_weights"] = {"season_points": 2.0, "picks": 0.5, "money_points_per_dollar": 0.0}
    picks = {"Marcus": [(1000.0, "x", True)], "Dana": []}
    s = _side("Marcus", "Dana", picks=picks, money={"Marcus": 150.0, "Dana": -50.0}, rules=r)
    by = {c["key"]: c["value"] for c in s["chips"]}
    assert by["points"] == pytest.approx(64.0) and by["picks"] == 500.0 and by["money"] == 0.0


def test_no_keeper_decision_means_no_keeper_chip():
    s = _side("Marcus", "Dana", keepers=None)
    assert "keepers" not in {c["key"] for c in s["chips"]} and s["kept"] is None


def test_every_number_in_a_line_is_a_chips_and_the_chips_sum_to_the_value():
    keepers = {"Marcus": [], "Dana": ["Rafe Rookwood"]}
    picks = {"Marcus": [(812.4, "Dana's 2031 4th (est.)", True)], "Dana": []}
    for me, other in (("Marcus", "Dana"), ("Dana", "Marcus")):
        s = _side(me, other, keepers, picks, {"Marcus": -25.0, "Dana": 125.0},
                  {"Marcus": (False, True), "Dana": (True, False)})
        assert s["value"] == pytest.approx(math.fsum(c["value"] for c in s["chips"]))
        nums = {x for c in s["chips"] for x in G.numbers_in(c["text"])}
        for x in G.numbers_in(s["line"]):
            assert x in nums, (x, s["line"])


def test_money_words_name_which_title():
    w = 1.0
    assert G._money_chip(225, (True, True), w)["text"] == "League and Playoff Champion +225"
    assert G._money_chip(125, (True, False), w)["text"] == "League Champion +125"
    assert G._money_chip(25, (False, True), w)["text"] == "Playoff Champion +25"
    assert G._money_chip(-75, (False, False), w)["text"] == "Money " + M + "75"
    assert G._money_chip(None, (False, False), w) is None


def test_side_letters_against_every_side():
    trades = [{"sides": {"Marcus": {"value": float(v)}, "Dana": {"value": float(-v)}}} for v in (10, 200, 900)]
    G.grade_sides(trades, RULES)
    vals = [10, -10, 200, -200, 900, -900]
    assert trades[2]["sides"]["Marcus"]["letter"] == G.letter(G.percentile(900, vals), RULES["letters"])
    assert trades[2]["sides"]["Dana"]["letter"] == G.letter(100 * 0.5 / 6, RULES["letters"]) == "D"


# =============================================================================
# 5. vs projection
# =============================================================================

def test_vs_projection_by_hand():
    days = {"2030-10-20": [40.0, 1], "2030-10-21": [0.0, 0], "2031-02-01": [35.5, 1], "2031-04-01": [60.0, 1]}
    v = G.vs_projection(days, 2460.0, ("2030-10-20", "2031-02-08"), 50, 82)
    assert v["actual"] == 75.5
    assert v["projected"] == pytest.approx(2460.0 * 50 / 82)
    assert v["pct"] == pytest.approx(75.5 / (2460.0 * 50 / 82) - 1)


def test_signed_and_pct_text():
    assert G.signed(1240.4) == "+1,240.4" and G.signed(-1240.6) == M + "1,240.6" and G.signed(0.02) == "0.0"   # DEC1
    assert G.pct_text(0.716) == "+71.6%" and G.pct_text(-0.52) == M + "52.0%"


# =============================================================================
# 6. one definition: the game set and the curve are draft_values'
# =============================================================================

def test_grades_uses_draft_values_game_set_and_curve():
    import inspect
    src = inspect.getsource(G)
    assert "from .draft_values import pick_game" in src
    assert 'table["measures"]["total_fp"]["curve"]' in src
    assert "def pick_game" not in src and "_wls_log" not in src


# =============================================================================
# 7. the real back-test (slow, read-only)
# =============================================================================

@pytest.mark.slow
@pytest.mark.real
def test_real_backtest_grades_everything_read_only():
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    if not (root / "data" / "historical" / "HISTORICAL_PLAYERLOG.json").is_file():
        pytest.skip("no league history")
    sys.path.insert(0, str(root / "scripts"))
    import hash_state
    before = hash_state.record()
    ctx = G.Context(root)
    picks, mgr = ctx.draft_grades()
    trades = ctx.trade_grades(picks)
    assert picks and mgr and trades
    assert all(len(t["sides"]) == 2 for t in trades)
    assert all(t["season"] < ctx.current for t in trades)
    for t in trades:
        for s in t["sides"].values():
            assert s["value"] == pytest.approx(math.fsum(c["value"] for c in s["chips"]))
            nums = {x for c in s["chips"] for x in G.numbers_in(c["text"])}
            assert all(x in nums for x in G.numbers_in(s["line"])), s["line"]
    for m in mgr:
        nums = {x for c in m["chips"] for x in G.numbers_in(c["text"])}
        assert all(x in nums for x in G.numbers_in(m["line"])), m["line"]
    assert hash_state.record() == before
