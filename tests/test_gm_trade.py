"""
tests/test_gm_trade.py -- G2: the GM chat prices trades (claude/HANDOFF_G2_TRADE_PRICING_2026-12-08.md).

A. The grammar: forms, the round trip, refusals; seen_by (his side first).
B. The checks (check() on a made-up TradeWorld): every refusal with the rule's words; pick ownership;
   the forced-drop requirement; the known-move encoding.
C. The pricing on the season-sim test world (tests/test_season_sim.py's made-up league): a picks-only
   trade prices to exactly 0 (common random numbers); a player trade leaves the other managers' scores
   bit-identical; expected money recounted from the pass's own dollars; deterministic.
D. The picks: slot odds from a known finish (4th -> pick 1), the 10th round's Cup-winner pick; the slot
   history from a fixture draft table ("N drafts", "so far", MIN_GP).
E. public(): the card's strings only; the summary.
F. The job path: gm_issue.price_trade_job (the job's manager), ask.py gm-price's trade kind (no names in the
   log), the effective date, the config key.
G. Real state (slow): one trade priced read-only (hash_state identical).

Made-up leagues only.
"""
from __future__ import annotations

import io
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from modules import gm_trade as gt                       # noqa: E402
from modules import gm_issue as gi                       # noqa: E402
from modules.data_loader import MANAGERS                 # noqa: E402

M = list(MANAGERS)
JOB = "AbCdEfGhIjKlMnOpQrStUv"


# =============================================================================
# A. the grammar
# =============================================================================

def test_the_forms_parse():
    r = gt.parse("Nick trade Benton: gives Pascal Siakam, 2027 1st; gets 2027 1st (Benton)", M)
    assert (r.manager, r.other) == ("Nick", "Benton")
    assert r.gives == ("Pascal Siakam", gt.Pick(2027, 1, None)) and r.gets == (gt.Pick(2027, 1, "Benton"),)
    r = gt.parse("nick TRADES hayden: gets Wire Guy, 2028 2nd round; gives 2027 3rd (Garrett); Nick drops Spare", M)
    assert r.gets == ("Wire Guy", gt.Pick(2028, 2, None)) and r.gives == (gt.Pick(2027, 3, "Garrett"),)
    assert r.drops == (("Nick", ("Spare",)),)


def test_the_round_trip():
    for text in ["Nick trade Benton: gives Pascal Siakam, 2027 1st; gets 2027 1st (Benton)",
                 "Hayden trade Garrett: gives A Guy, B Guy; gets C Guy; Garrett drops D Guy, E Guy",
                 "Benton trade Nick: gives 2027 11th, 2028 2nd (Hayden); gets 2027 1st (Garrett), 2028 3rd; "
                 "Benton drops X; Nick drops Y",
                 "Nick trade Benton: gives A Guy, B Guy; gets C Guy; Nick adds D Guy",                 # G2b
                 "Nick trade Benton: gives A Guy; gets C Guy, E Guy; Nick drops F Guy; Benton adds D Guy, G Guy"]:
        r = gt.parse(text, M)
        assert gt.format_request(r) == text
        assert gt.parse(gt.format_request(r), M) == r
    r = gt.parse("nick trades benton: gives a, 2027 1st round; gets 2027 2nd (benton)", M)
    assert gt.format_request(r) == "Nick trade Benton: gives a, 2027 1st; gets 2027 2nd (Benton)"
    assert gt.parse(gt.format_request(r), M) == r


@pytest.mark.parametrize("text,why", [
    ("", "empty"), ("Nick trade Benton: gives A\ngets B", "one line"),
    ("Nick: gives A; gets B", "start with"), ("Nick trade Nick: gives A; gets B", "two different managers"),
    ("Nick trade Mallory: gives A; gets B", "not a manager"), ("Nick trade Benton: gives A", "both `gives` and `gets`"),
    ("Nick trade Benton: gives A; gives B; gets C", "given twice"), ("Nick trade Benton: gives A,; gets B", "empty item"),
    ("Nick trade Benton: gives 2027 2th; gets B", "not a round"), ("Nick trade Benton: gives 2027 first; gets B", "not a pick"),
    ("Nick trade Benton: gives A; gets B; Hayden drops C", "not in this trade"),
    ("Nick trade Benton: gives A; gets B; Nick drops 2027 1st", "a drop names players"),
    ("Nick trade Benton: gives A; Nick drops C; gets B", "after `gives` and `gets`"),
    ("Nick trade Benton: gives A; gets B; whatever", "is not `gives"),
    # G2b: the adds clause
    ("Nick trade Benton: gives A; gets B; Hayden adds C", "not in this trade: only Nick or Benton can have an add"),
    ("Nick trade Benton: gives A; gets B; Nick adds 2027 1st", "an add names players"),
    ("Nick trade Benton: gives A; Nick adds C; gets B", "after `gives` and `gets`"),
    ("Nick trade Benton: gives A; gets B; Nick adds C; Nick adds D", "Nick's adds are given twice"),
])
def test_grammar_refusals(text, why):
    with pytest.raises(gt.TradeRefused, match=re.escape(why)):
        gt.parse(text, M)


def test_seen_by_puts_his_side_first_and_refuses_a_trade_without_him():
    r = gt.parse("Benton trade Nick: gives Siakam Guy, 2027 1st; gets 2027 1st; Benton drops Z", M)
    s = gt.seen_by(r, "Nick")
    assert (s.manager, s.other) == ("Nick", "Benton")
    assert s.gives == (gt.Pick(2027, 1, "Nick"),) and s.gets == ("Siakam Guy", gt.Pick(2027, 1, "Benton"))
    assert s.drops == r.drops
    assert gt.seen_by(r, "Benton") is r
    with pytest.raises(gt.TradeRefused, match="Only trades involving Hayden's own team"):
        gt.seen_by(r, "Hayden")


def test_is_trade_tells_a_trade_from_moves():
    assert gt.is_trade("Nick trade Benton: gives A; gets B")
    assert not gt.is_trade("Nick: +A -B") and not gt.is_trade(None)


# =============================================================================
# B. the checks
# =============================================================================

def _tw(**kw):
    kw.setdefault("free_agents", ["Free Agent", "Wire Guy"])
    act = {m: tuple(f"{m} P{j}" for j in range(15)) for m in M}
    il = {m: () for m in M}
    il["Benton"] = ("Benton Hurt",)
    act["Hayden"] = act["Hayden"][:14]                    # Hayden has an open spot
    base = dict(managers=M, rosters={m: (act[m], il[m]) for m in M},
                universe=[n for m in M for n in act[m] + il[m]] + ["Free Agent", "Wire Guy"],
                owners={(2027, 2, "Hayden"): "Benton", (2027, 3, "Nick"): "Garrett"},
                drafts=[2027, 2028], live_rounds=lambda y: 10, picks_in_round=lambda y, r: 3 if r == 10 else 4,
                deadline=date(2027, 3, 4), today=date(2026, 12, 8), active_spots=15, il_slots=2,
                window_week=8, window_day=date(2026, 12, 14))
    base.update(kw)
    return gt.TradeWorld(**base)


def _check(text, **kw):
    return gt.check(gt.parse(text, M), _tw(**kw))


def test_a_legal_trade_and_its_known_moves():
    t = _check("Nick trade Benton: gives Nick P1, 2027 1st; gets 2027 1st (Benton); Benton drops Benton P2")
    assert (t.a, t.b, t.a_gets, t.b_gets) == ("Nick", "Benton", (), ("Nick P1",))
    assert t.a_picks == (gt.Pick(2027, 1, "Benton"),) and t.b_picks == (gt.Pick(2027, 1, "Nick"),)
    assert t.known() == {8: {"Nick": {"il_place": [], "drop": ["Nick P1"], "add": [], "il_activate": []},
                             "Benton": {"il_place": [], "drop": ["Benton P2"], "add": ["Nick P1"], "il_activate": []}}}
    # last names resolve, as the ledger's resolver does
    t = _check("Nick trade Hayden: gives Nick P3; gets Hayden P4")
    assert t.b_gets == ("Nick P3",) and t.a_gets == ("Hayden P4",)


def test_picks_owned_by_trade_and_the_owner_default():
    t = _check("Benton trade Nick: gives 2027 2nd (Hayden); gets 2027 2nd")
    assert t.a_picks == (gt.Pick(2027, 2, "Nick"),) and t.b_picks == (gt.Pick(2027, 2, "Hayden"),)
    with pytest.raises(gt.TradeRefused, match=r"Nick doesn't own Nick's 2027 3rd: Garrett holds it\."):
        _check("Nick trade Benton: gives 2027 3rd; gets 2027 3rd")
    with pytest.raises(gt.TradeRefused, match=r"Hayden doesn't own Hayden's 2027 2nd: Benton holds it\."):
        _check("Nick trade Hayden: gives 2027 2nd; gets 2027 2nd")


@pytest.mark.parametrize("text,kw,why", [
    ("Nick trade Benton: gives Hayden P1; gets Benton P1", {}, "Hayden P1 is not on Nick's roster as of the Mon 12-14 window (he is Hayden's)."),
    ("Nick trade Benton: gives Free Agent; gets Benton P1", {}, "(he is not on any roster)"),
    ("Nick trade Benton: gives Nick P1; gets Hurt", {}, "Benton Hurt is in Benton's IL slot: trading an IL player is not modelled"),
    ("Nick trade Benton: gives Nick P1, Nick P1; gets Benton P1", {}, "The same player is named twice"),
    ("Nick trade Benton: gives Nick P1, 2027 1st; gets Benton P1", {},
     "A pick is never added to a player-only trade on its own (LEAGUE_RULES \"Traded draft picks\": a pick is traded only for a pick, in equal numbers each way). Nick gives 1 pick and gets none"),
    ("Nick trade Benton: gives 2027 1st, 2027 2nd; gets 2027 1st", {},
     "A pick is traded only for a pick, in equal numbers each way (LEAGUE_RULES \"Traded draft picks\"): Nick gives 2 and gets 1. Two picks for one is not allowed."),
    ("Nick trade Benton: gives 2027 11th; gets 2027 1st", {}, "Keeper rounds can't be traded (LEAGUE_RULES): the 2027 draft has 10 live rounds, and round 11 holds keepers."),
    ("Nick trade Benton: gives 2026 1st; gets 2026 1st", {}, "The 2026 draft is already made"),
    ("Nick trade Benton: gives 2030 1st; gets 2030 1st", {}, "The league's pick tracker holds the 2027, 2028 drafts, not 2030"),
    ("Nick trade Benton: gives 2027 1st, 2027 1st; gets 2027 1st (Benton), 2027 2nd (Benton)", {}, "The same pick is named twice"),
    ("Nick trade Benton: gives Nick P1; gets Benton P1", {"today": date(2027, 3, 5)},
     "The trade deadline was 2027-03-04 (rule 13)"),
    ("Nick trade Hayden: gives Nick P1, Nick P2; gets Hayden P1; Hayden drops Hayden P2", {},
     "Hayden needs no drop after the trade (15 for 15 active spots): leave his drops out."),
    ("Nick trade Benton: gives Nick P1; gets Benton P1, Benton P2; Nick drops Nick P2, Nick P3", {},
     "Nick needs 1 drop after the trade (16 for 15 active spots): name only that many."),
    ("Nick trade Benton: gives Nick P1; gets Benton P1, Benton P2; Nick drops Nick P1", {}, "matches no player"),
    # G2b: a named add
    ("Nick trade Benton: gives Nick P1, Nick P2; gets Benton P1; Nick adds Benton P3", {},
     "Benton P3 is not a free agent at the Mon 12-14 window (he is Benton's): Nick can add only a free agent."),
    ("Nick trade Benton: gives Nick P1, Nick P2; gets Benton P1; Nick adds Free Agent", {"free_agents": []},
     "Free Agent is not a free agent at the Mon 12-14 window: claimed in the chat (rule 10), or not in Yahoo's player list."),
    ("Nick trade Benton: gives Nick P1; gets Benton P1; Nick adds Free Agent", {},
     "Nick has no open active spot after the trade (15 for 15 active spots): an add needs one. Leave his adds out."),
    ("Nick trade Benton: gives Nick P1, Nick P2; gets Benton P1; Nick adds Free Agent, Wire Guy", {},
     "Nick has 1 open active spot after the trade (14 for 15): name at most that many adds."),
    ("Nick trade Benton: gives Nick P1, Nick P2; gets Benton P1; Nick adds Free Agent, Free Agent", {},
     "Free Agent is named twice in Nick's adds."),
])
def test_check_refusals_with_the_rules_words(text, kw, why):
    with pytest.raises(gt.TradeRefused) as e:
        _check(text, **kw)
    assert why in str(e.value), str(e.value)


def test_a_drop_may_be_a_player_he_just_received_and_two_for_one_with_its_drop():
    t = _check("Nick trade Benton: gives Nick P1; gets Benton P1, Benton P2; Nick drops Benton P2")
    assert t.drops == {"Nick": ("Benton P2",)}
    assert t.known()[8]["Nick"] == {"il_place": [], "drop": ["Nick P1", "Benton P2"], "add": ["Benton P1", "Benton P2"],
                                    "il_activate": []}
    # an open spot takes the extra player with no drop
    t = _check("Nick trade Hayden: gives Nick P1, Nick P2; gets Hayden P1")
    assert t.drops == {}


def test_g2b_an_over_full_side_is_left_to_the_engine_not_refused():
    """G2b (Nick 12-08): a side over its active spots with too few drops named is checked, not refused:
    need_drops says how many the engine chooses; a named drop is honoured and counted."""
    t = _check("Nick trade Benton: gives Nick P1; gets Benton P1, Benton P2")
    assert t.need_drops == {"Nick": 1} and t.drops == {} and t.unresolved() == {"Nick": 1}
    t = _check("Nick trade Benton: gives Nick P1; gets Benton P1, Benton P2, Benton P3; Nick drops Nick P2")
    assert t.need_drops == {"Nick": 1} and t.drops == {"Nick": ("Nick P2",)}
    t = _check("Nick trade Benton: gives Nick P1; gets Benton P1, Benton P2; Nick drops Benton P2")
    assert t.need_drops == {} and t.unresolved() == {}
    # Benton, who sends two and gets one, is left an open spot the trade opened: the engine fills it
    t = _check("Nick trade Benton: gives Nick P1; gets Benton P1, Benton P2")
    assert t.fill_spots == {"Benton": 1}


def test_g2b_the_spots_a_trade_opens_and_named_adds():
    t = _check("Nick trade Hayden: gives Nick P1, Nick P2; gets Hayden P1")
    assert t.fill_spots == {"Nick": 1} and t.need_drops == {}      # Hayden's open spot before the trade is the plan's
    t = _check("Nick trade Hayden: gives Nick P1, Nick P2; gets Hayden P1; Nick adds Free Agent")
    assert t.adds == {"Nick": ("Free Agent",)} and t.fill_spots == {}
    assert t.known()[8]["Nick"] == {"il_place": [], "drop": ["Nick P1", "Nick P2"], "add": ["Hayden P1", "Free Agent"],
                                    "il_activate": []}
    t = _check("Nick trade Hayden: gives Nick P1, Nick P2, Nick P3; gets Hayden P1; Nick adds Free Agent")
    assert t.fill_spots == {"Nick": 1} and t.adds == {"Nick": ("Free Agent",)}
    # Hayden had an open spot: getting one more player than he sends fills it, nothing to choose
    t = _check("Nick trade Hayden: gives Nick P1, Nick P2; gets Hayden P1")
    assert "Hayden" not in t.fill_spots and "Hayden" not in t.need_drops


def test_g2b_with_choices_puts_the_engines_picks_in_the_trade():
    t = _check("Nick trade Benton: gives Nick P1; gets Benton P1, Benton P2")
    ch = {"Nick": {"drops": {"players": ["Nick P5"], "value": -0.01}},
          "Benton": {"adds": {"players": ["Free Agent"], "value": 0.02}, "named_adds": [], "adds_left": 3}}
    u = gt.with_choices(t, ch)
    assert u.drops == {"Nick": ("Nick P5",)} and u.adds == {"Benton": ("Free Agent",)} and u.unresolved() == {}
    k = u.known()[8]
    assert k["Nick"]["drop"] == ["Nick P1", "Nick P5"] and k["Benton"]["add"] == ["Nick P1", "Free Agent"]
    assert t.drops == {} and t.adds == {}                         # the checked trade is not changed


def test_the_effective_date_is_the_horizons_window():
    from datetime import timezone
    hz = SimpleNamespace(weeks=(8, 9), effective=datetime(2026, 12, 14, 0, 1, tzinfo=timezone.utc))
    assert gt.window_of(SimpleNamespace(hz=hz)) == (8, date(2026, 12, 14))
    hz = SimpleNamespace(weeks=(8, 9), effective=date(2026, 12, 14))
    assert gt.window_of(SimpleNamespace(hz=hz)) == (8, date(2026, 12, 14))


def test_the_config_key_is_required_never_defaulted():
    assert gt.trade_sims({"simulations": {"trade_sims": 20000}}) == 20000
    for bad in ({}, {"simulations": {}}, {"simulations": {"trade_sims": 0}}, {"simulations": {"trade_sims": "20000"}},
                {"simulations": {"trade_sims": True}}):
        with pytest.raises(gt.TradeRefused, match="trade_sims"):
            gt.trade_sims(bad)


# =============================================================================
# C. the pricing on the made-up season (common random numbers)
# =============================================================================

@pytest.fixture(scope="module")
def world():
    import test_season_sim as T
    from modules import simulator_playoff_odds as spo
    mp = pytest.MonkeyPatch()
    mp.setattr(spo, "resolve_completed_week", lambda d, w: None)
    data, teams = T._world()
    yield data, teams
    mp.undo()


NOW = None


def _now():
    from modules.league_clock import league_tz
    return datetime(2026, 12, 8, 12, 0, tzinfo=league_tz())


def _trade(a_gets=(), b_gets=(), a_picks=(), b_picks=(), drops=None, week=9):
    return gt.Trade("Nick", "Benton", tuple(a_gets), tuple(b_gets), tuple(a_picks), tuple(b_picks), drops or {},
                    week, date(2026, 12, 14), "x")


LINES = [{"season": s, "round": r, "pick_number": (r - 1) * 4 + k, "manager": "Nick", "player": f"P{s}{r}{k}",
          "starts": 10 * k, "fp": 300.0 * k, "so_far": s == "2026-27"}
         for s in ("2024-25", "2025-26", "2026-27") for r in (1, 2) for k in (1, 2, 3, 4)]


def _price(world, trade, sims=300):
    data, teams = world
    keep = {m: {n: 0.5 for n in teams[m].players} for m in M}
    return gt.price(data, trade, seed=11, sims=sims, statuses=None, tag_anchors=None, known_base={}, now=_now(),
                    keep=keep, lines=LINES, picks_in_round=lambda y, r: 4, next_draft=2027, team_projections=teams)


def test_a_picks_only_trade_prices_to_exactly_zero(world):
    res = _price(world, _trade(a_picks=[gt.Pick(2027, 1, "Benton")], b_picks=[gt.Pick(2027, 1, "Nick")]))
    base, aft = res["_passes"]
    for k in ("dollars", "reg_finish", "reg_points", "cup_finish"):
        assert np.array_equal(getattr(base, k), getattr(aft, k)), k
    for m in ("Nick", "Benton"):
        t = res["teams"][m]
        assert t["title"]["change"] == 0.0 and t["money"]["change"] == 0.0 and t["title"]["se"] == 0.0
        assert [x["change"] for x in t["weeks"]] == [0.0, 0.0, 0.0]          # GD1: three weeks


def test_a_player_trade_moves_only_the_two_teams_and_is_paired(world):
    data, teams = world
    res = _price(world, _trade(a_gets=["Benton1"], b_gets=["Nick1"]))
    base, aft = res["_passes"]
    for o in ("Hayden", "Garrett"):
        j = base.managers.index(o)
        assert np.array_equal(base.reg_points[:, j], aft.reg_points[:, j]), o      # their scores never move
    for m in ("Nick", "Benton"):
        j = base.managers.index(m)
        assert not np.array_equal(base.reg_points[:, j], aft.reg_points[:, j])
    nick = res["teams"]["Nick"]
    # the change and its paired SE, recounted from the two passes' iterations
    j = base.managers.index("Nick")
    d = aft.dollars[:, j] - base.dollars[:, j]
    assert nick["money"]["change"] == round(float(aft.dollars[:, j].mean() - base.dollars[:, j].mean()), 2)
    assert nick["money"]["se"] == round(float(d.std(ddof=1) / np.sqrt(d.size)), 2)
    # GD1 (Nick 12-19): the weeks are the trade's first THREE, with the made-up schedule's opponents; the first
    # two stay named for trade ideas' "next 2 weeks" lines
    assert [x["week"] for x in nick["weeks"]] == [9, 10, 11]
    assert res["weeks"] == [9, 10, 11] and res["near_weeks"] == [9, 10]
    assert nick["weeks"][0]["opponent"] == "Hayden" and res["teams"]["Benton"]["weeks"][0]["opponent"] == "Garrett"
    # and the same trade priced again gives the same numbers
    res2 = _price(world, _trade(a_gets=["Benton1"], b_gets=["Nick1"]))
    assert res2["teams"] == res["teams"]
    assert data.known_moves == {}                                  # restored


def test_money_equals_league_money_and_the_passs_own_dollars(world):
    res = _price(world, _trade(a_gets=["Benton1"], b_gets=["Nick1"]))
    base, aft = res["_passes"]
    from modules import title_odds_run as tor
    from modules.hub_v2 import money_view as mv
    for sp, key in ((base, "before"), (aft, "after")):
        ro = tor.readouts(sp)
        latest = {**ro, "as_of": _now().isoformat(), "kind": "x", "num_simulations": sp.num_simulations, "through": "cup"}
        exp = mv.build(latest, list(sp.managers))["check"]["expected"]
        for m in ("Nick", "Benton"):
            j = sp.managers.index(m)
            assert res["teams"][m]["money"][key] == round(exp[m], 2)
            assert abs(float(sp.dollars[:, j].mean()) - exp[m]) < 1e-6         # the independent recount
    for sp, key in ((base, "before"), (aft, "after")):
        for m in ("Nick", "Benton"):
            j = sp.managers.index(m)
            assert abs(res["teams"][m]["title"][key] - float((sp.reg_finish[:, 0] == j).mean())) < 1e-6


def test_money_is_refused_on_a_pass_without_the_cup():
    sp = SimpleNamespace(through="playoffs", num_simulations=10, managers=M)
    from modules import title_odds_run as tor
    with pytest.raises(gt.TradeRefused, match="money can't be priced"):
        orig = tor.readouts
        try:
            tor.readouts = lambda s: {"ledger": None, "finish_distribution": {m: {str(k): 25.0 for k in (1, 2, 3, 4)} for m in M},
                                      "expected_record": {m: [7.0, 8.0, 0.0] for m in M}}
            gt.money_expected(sp, as_of=_now())
        finally:
            tor.readouts = orig


def test_the_players_keep_chances_and_the_picks(world):
    res = _price(world, _trade(a_gets=["Benton1"], b_gets=["Nick1"], a_picks=[gt.Pick(2027, 1, "Benton")],
                               b_picks=[gt.Pick(2027, 1, "Nick")]))
    assert {(p["player"], p["from"], p["keep"]) for p in res["players"]} == {("Benton1", "Benton", 0.5), ("Nick1", "Nick", 0.5)}
    for p in res["picks"]:
        assert abs(sum(p["odds"]["slots"]) + p["odds"]["none"] - 1.0) < 1e-5 and p["odds_source"] == "after"
        assert [h["drafts"] for h in p["history"]] == [3, 3, 3, 3]
    base, aft = res["_passes"]
    pos = gt._place_of(aft)
    j = aft.managers.index("Benton")
    want = float((pos[:, j] == 4).mean())                    # last place picks first
    got = next(p for p in res["picks"] if p["pick"]["owner"] == "Benton")["odds"]["slots"][0]
    assert abs(got - want) < 1e-6


# =============================================================================
# D. the picks
# =============================================================================

def _sp(places_by_iter, cup_winner=None):
    """A pass with known regular-season places: places_by_iter[i] = {manager: place}."""
    n = len(places_by_iter)
    rf = np.zeros((n, 4), dtype=int)
    for i, pl in enumerate(places_by_iter):
        for m, p in pl.items():
            rf[i, p - 1] = M.index(m)
    cf = np.full((n, 4), -1, dtype=int)
    if cup_winner is not None:
        cf[:, 0] = [M.index(c) for c in cup_winner]
    return SimpleNamespace(managers=M, reg_finish=rf, cup_finish=cf, through="cup")


def test_slot_odds_fourth_picks_first():
    order = {"Nick": 1, "Hayden": 2, "Benton": 3, "Garrett": 4}
    flip = {"Nick": 4, "Hayden": 3, "Benton": 2, "Garrett": 1}
    sp = _sp([order, order, order, flip])
    assert gt.pick_slots(sp, gt.Pick(2027, 1, "Garrett"), 4) == {"slots": [0.75, 0.0, 0.0, 0.25], "none": 0.0}
    assert gt.pick_slots(sp, gt.Pick(2027, 1, "Nick"), 4) == {"slots": [0.25, 0.0, 0.0, 0.75], "none": 0.0}
    assert gt.pick_slots(sp, gt.Pick(2027, 3, "Hayden"), 4) == {"slots": [0.0, 0.25, 0.75, 0.0], "none": 0.0}


def test_the_10th_round_loses_the_cup_winners_pick():
    order = {"Nick": 1, "Hayden": 2, "Benton": 3, "Garrett": 4}
    sp = _sp([order, order, order, order], cup_winner=["Garrett", "Nick", "Hayden", "Benton"])
    # Benton (3rd): with Garrett's pick gone he picks 1st; with Nick or Hayden gone, 2nd; as Cup winner, none
    assert gt.pick_slots(sp, gt.Pick(2027, 10, "Benton"), 3) == {"slots": [0.25, 0.5, 0.0], "none": 0.25}
    # Nick (1st) picks last of the three unless he wins the Cup
    assert gt.pick_slots(sp, gt.Pick(2027, 10, "Nick"), 3) == {"slots": [0.0, 0.0, 0.75], "none": 0.25}
    with pytest.raises(gt.TradeRefused, match="did not play the Cup"):
        gt.pick_slots(_sp([order]), gt.Pick(2027, 10, "Nick"), 3)


def test_slot_history_from_a_fixture_draft_table():
    lines = [
        {"season": "2024-25", "round": 1, "pick_number": 2, "player": "B1", "starts": 40, "fp": 1600.0},
        {"season": "2024-25", "round": 1, "pick_number": 1, "player": "A1", "starts": 50, "fp": 2000.0},
        {"season": "2025-26", "round": 1, "pick_number": 1, "player": "C1", "starts": 4, "fp": 160.0},
        {"season": "2026-27", "round": 1, "pick_number": 1, "player": "D1", "starts": 20, "fp": 700.0, "so_far": True},
        {"season": "2026-27", "round": 8, "pick_number": 29, "player": "E8", "starts": 10, "fp": 200.0, "so_far": True},
    ]
    h = gt.slot_history(lines, 1, 1, 5)
    assert h["drafts"] == 3
    assert h["picks"] == [{"season": "2024-25", "player": "A1", "starts": 50, "so_far": False, "fppg": 40.0},
                          {"season": "2025-26", "player": "C1", "starts": 4, "so_far": False, "fppg": None},
                          {"season": "2026-27", "player": "D1", "starts": 20, "so_far": True, "fppg": 35.0}]
    assert gt.slot_history(lines, 1, 2, 5)["drafts"] == 1
    assert gt.slot_history(lines, 8, 1, 5) == {"picks": [{"season": "2026-27", "player": "E8", "starts": 10,
                                                          "so_far": True, "fppg": 20.0}], "drafts": 1}
    assert gt.slot_history(lines, 10, 1, 5) == {"picks": [], "drafts": 0}


def test_history_lines_are_the_round_values_lines_plus_this_season(tmp_path, monkeypatch):
    from modules import draft_values as dv
    monkeypatch.setattr(dv, "load", lambda base: {"lines": [{"season": "2024-25", "round": 1, "pick_number": 1,
                                                             "player": "A", "starts": 5, "fp": 100.0}]})
    from modules import draft_history as DH
    monkeypatch.setattr(DH, "order_trusted", lambda s: False)
    assert gt.history_lines(tmp_path) == [{"season": "2024-25", "round": 1, "pick_number": 1, "player": "A",
                                           "starts": 5, "fp": 100.0, "so_far": False}]


# =============================================================================
# E. public(): strings only
# =============================================================================

def _leaves(x, path=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from _leaves(v, f"{path}.{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _leaves(v, f"{path}[{i}]")
    else:
        yield path, x


def test_the_card_is_strings_only_and_reads_the_mock(world):
    res = _price(world, _trade(a_gets=["Benton1"], b_gets=["Nick1"], a_picks=[gt.Pick(2027, 1, "Benton")],
                               b_picks=[gt.Pick(2027, 1, "Nick")]))
    res["sources"] = {"tags_run": "2026-12-08T00:07:00-08:00-nightly"}
    pub = gt.public(res)
    assert "_passes" not in pub
    json.dumps(pub)
    c = pub["card"]
    # R4a: a chance cell also carries its raw numbers, which the hub rounds once; every word stays a string
    raw = [(p, v) for p, v in _leaves(c) if ".raw[" in p]
    assert raw and all(isinstance(v, float) for _p, v in raw)
    bad = [(p, v) for p, v in _leaves(c) if not isinstance(v, str) and ".raw[" not in p]
    assert not bad, bad
    assert c["head"] == "Trade priced" and c["from"] == "from Mon 12-14" and c["cols"] == ["Nick", "Benton"]
    assert c["sides"] == ["Nick gets Benton's 2027 1st + Benton1", "Benton gets Nick's 2027 1st + Nick1"]
    labels = [r["label"] for r in c["rows"]]
    assert labels[:5] == ["Title odds", "Expected money, both pots", "Win % wk 9", "Win % wk 10", "Win % wk 11"]
    assert set(labels[5:]) == {"Keep chance: Benton1", "Keep chance: Nick1"}
    assert c["rows"][2]["cells"][0]["sub"] == "vs Hayden"
    assert "→" in c["rows"][0]["cells"][0]["v"]
    assert [b["k"] for b in c["picks"][0]["bars"]] == ["Pick 1", "Pick 2", "Pick 3", "Pick 4"]
    assert (gt.slot_pct(0.0), gt.slot_pct(0.004), gt.slot_pct(0.226), gt.slot_pct(0.996), gt.slot_pct(1.0)) == \
        ("0.0%", "0.4%", "22.6%", "99.6%", "100.0%")      # Nick 12-16: chances one decimal
    assert c["picks"][0]["bars"][0]["h"].startswith("1.01: ") and c["picks"][0]["bars"][0]["h"].endswith("3 drafts")
    assert "so far (26-27)" in c["picks"][0]["bars"][0]["h"]
    assert c["foot"][0] == "Priced on the 12:07 AM nightly run on Tue 12-08 · 300 sims"
    assert "Picks aren't in the odds above." in c["foot"]
    s = gt.summary_text(pub)
    assert s.startswith("Trade priced, from Mon 12-14: x") and "Picks aren't in the odds above." in s


def test_the_card_without_picks_has_no_pick_line(world):
    res = _price(world, _trade(a_gets=["Benton1"], b_gets=["Nick1"]))
    c = gt.public(res)["card"]
    assert c["picks"] == [] and "Picks aren't in the odds above." not in c["foot"]
    assert c["foot"][0] == "Priced · 300 sims"


def test_a_later_drafts_pick_has_no_odds_and_says_why():
    res = {"a": "Nick", "b": "Benton", "request": "x", "window": {"week": 8, "day": "2026-12-14"},
           "gets": {"Nick": {"players": []}, "Benton": {"players": []}}, "drops": {}, "weeks": [],
           "teams": {m: {"title": None, "money": None, "weeks": []} for m in ("Nick", "Benton")}, "players": [],
           "picks": [{"pick": {"year": 2028, "round": 1, "owner": "Benton"}, "from": "Benton", "to": "Nick",
                      "picks_in_round": 4, "odds": None, "odds_source": None,
                      "history": [{"picks": [], "drafts": 0}] * 4}], "sims": 20000}
    c = gt.card(res)
    p = c["picks"][0]
    assert p["sub"] == "2028 order: the 2027-28 finish, not priced yet"
    assert all("p" not in b for b in p["bars"]) and p["bars"][0]["h"] == "1.01: no keeper-era draft had this pick"


# =============================================================================
# F. the job path
# =============================================================================

def test_price_trade_job_is_the_jobs_manager(monkeypatch):
    seen = {}

    def fake_live(base, text, manager=None, ctx=None, sims=None, now=None):
        seen["text"], seen["manager"] = text, manager
        return {"a": "Nick", "b": "Benton", "request": text, "window": {"week": 8, "day": "2026-12-14"},
                "gets": {"Nick": {"players": ["B"]}, "Benton": {"players": ["A"]}}, "drops": {}, "weeks": [],
                "teams": {m: {"title": None, "money": None, "weeks": []} for m in ("Nick", "Benton")},
                "players": [], "picks": [], "sims": 20000,
                "sources": {"tags_run": "2026-12-08T00:07:00-08:00-nightly"}, "_passes": object()}
    monkeypatch.setattr(gt, "price_live", fake_live)
    r = gi.price_trade_job(ROOT, "Nick", "Benton trade Nick: gives B; gets A", ctx=object())
    assert r["verdict"] == "answered" and seen == {"text": "Nick trade Benton: gives A; gets B", "manager": "Nick"}
    assert r["run"] == "the 12:07 AM nightly run on Tue 12-08" and r["result"]["card"]["head"] == "Trade priced"
    assert "_passes" not in r["result"]
    r = gi.price_trade_job(ROOT, "Hayden", "Benton trade Nick: gives B; gets A", ctx=object())
    assert r["verdict"] == "refused" and "Only trades involving Hayden's own team" in r["summary"]
    r = gi.price_trade_job(ROOT, "Nick", "Nick: +A -B", ctx=object())
    assert r["verdict"] == "refused" and "start with `<Manager> trade <Manager>:`" in r["summary"]
    r = gi.price_trade_job(ROOT, "Mallory", "Nick trade Benton: gives A; gets B", ctx=object())
    assert r["verdict"] == "refused"

    def boom(*a, **k):
        raise gt.TradeRefused("A pick is traded only for a pick")
    monkeypatch.setattr(gt, "price_live", boom)
    r = gi.price_trade_job(ROOT, "Nick", "Nick trade Benton: gives A; gets B", ctx=object())
    assert r == {"verdict": "refused", "summary": "A pick is traded only for a pick", "result": None, "run": None}

    def err(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(gt, "price_live", err)
    assert gi.price_trade_job(ROOT, "Nick", "Nick trade Benton: gives A; gets B", ctx=object())["verdict"] == "error"


SECRET = "Both Guy"


def test_ask_gm_price_prices_a_trade_job_and_prints_no_names(monkeypatch, capsys, tmp_path):
    import ask
    seen = {}
    monkeypatch.setattr(gi, "fetch_job", lambda url, tok, j: {"id": JOB, "manager": "Nick", "kind": "trade",
                                                              "moves": f"Nick trade Benton: gives {SECRET}; gets X"})

    def trade_job(base, manager, text, **k):
        print(f"engine noise naming {SECRET}")
        print(SECRET, file=sys.stderr)
        seen["trade"] = (manager, text)
        return {"verdict": "answered", "summary": "s", "result": {"card": {}}, "run": None}
    monkeypatch.setattr(gi, "price_trade_job", trade_job)
    monkeypatch.setattr(gi, "price_job", lambda *a, **k: pytest.fail("a trade job priced as moves"))
    monkeypatch.setattr(gi, "post_result", lambda url, tok, j, res: seen.setdefault("posted", res))
    monkeypatch.setenv("GM_WORKER_URL", "https://gm.test")
    monkeypatch.setenv("GM_UPLOAD_TOKEN", "tok")
    assert ask.main(["--base-path", str(tmp_path), "gm-price", "--job", JOB]) == 0
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err
    assert re.fullmatch(rf"gm-price job {JOB} \(trade\): answered \(fetch \d+\.\d s, pricing \d+\.\d s, post \d+\.\d s\)\n",
                        out.out)
    assert seen["trade"][0] == "Nick" and seen["posted"]["verdict"] == "answered"


def test_fetch_job_takes_a_kind(monkeypatch):
    monkeypatch.setattr(gi, "_call", lambda *a, **k: {"id": JOB, "manager": "Nick", "moves": "x"})
    assert gi.fetch_job("https://x", "t", JOB)["kind"] == "moves"
    monkeypatch.setattr(gi, "_call", lambda *a, **k: {"id": JOB, "manager": "Nick", "moves": "x", "kind": "trade"})
    assert gi.fetch_job("https://x", "t", JOB)["kind"] == "trade"
    monkeypatch.setattr(gi, "_call", lambda *a, **k: {"id": JOB, "manager": "Nick", "moves": "x", "kind": "rm"})
    with pytest.raises(gi.JobError, match="kind"):
        gi.fetch_job("https://x", "t", JOB)


def test_one_definition_each():
    """Nothing recounted: the module reads the engine's own functions (a source check)."""
    import inspect
    src = inspect.getsource(gt)
    for needle in ("run_season(", "mv.build(", "tor.readouts(", "ml.resolve_name(", "gm_snapshot.draft_picks(",
                   "DH.live_rounds(", "DH.picks_in_round(", "ml.trade_deadline()", "ml.roster_shape()", "ml.simulate(",
                   "dv.pick_game(", "av.merge_known(", "ml.known_moves("):
        assert needle in src, needle
    assert "def standings_order" not in src and "payouts" not in src.replace("same payouts", "")


# =============================================================================
# G. real state (slow, read-only)
# =============================================================================

@pytest.mark.slow
@pytest.mark.real
def test_real_state_a_trade_is_priced_read_only():
    if not (ROOT / "output" / "advice_latest.json").is_file():
        pytest.skip("no league state")
    import hash_state
    from modules import gm_context
    before = hash_state.record()
    ctx = gm_context.load(ROOT)
    ww, wday = gt.window_of(ctx)
    tw = gt.trade_world(ctx, ww, wday)
    keep = {m: dict(st.keep) for m, st in ctx.inputs.managers.items()}
    a, b = "Nick", "Benton"
    give = sorted([p for p in tw.rosters[a][0] if keep[a].get(p) is not None], key=lambda p: keep[a][p])[0]
    drop = sorted([p for p in tw.rosters[b][0] if keep[b].get(p) is not None], key=lambda p: keep[b][p])[0]
    over = len(tw.rosters[b][0]) + 1 - tw.active_spots
    text = f"{a} trade {b}: gives {give}; gets 2027 9th ({b})"
    if tw.owners.get((2027, 9, b), b) != b or tw.owners.get((2027, 9, a), a) != a:
        pytest.skip("the 9th-round picks changed hands")
    text = f"{a} trade {b}: gives {give}, 2027 9th; gets 2027 9th ({b})" + (f"; {b} drops {drop}" if over > 0 else "")
    r = gi.price_trade_job(ROOT, a, text, ctx=ctx, sims=2000)
    assert r["verdict"] == "answered", r["summary"]
    assert r["result"]["card"]["head"] == "Trade priced" and len(r["result"]["picks"]) == 2
    assert hash_state.record() == before
