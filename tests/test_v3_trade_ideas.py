"""
tests/test_v3_trade_ideas.py -- V3: Advice suggests trades (claude/HANDOFF_V3_ADVICE_TRADE_IDEAS_2026-12-11.md;
Nick's decisions DESIGN_DECISIONS_2026-12-10.md "V3").

A. The config: every key required, never defaulted.
B. Next season: the slot values average to the round's; the keepers line by hand (keepability v3's own
   probabilities); a next-draft pick by its slot odds, a 2028 pick at its round's average (decision 6).
C. The pick rules: holdings are live rounds the side holds; every generated idea passes gm_trade.check
   (equal counts, no keeper round, no lone pick, owned picks); the balancer is one pick each way.
D. The filter and the steer: "helps both sides somewhere" recounted BY HAND from priced lines; each status's
   weights move the rank as the config says (by hand); the rebuild gate (youth, upside, game-changer).
E. build() on a made-up league (advice_v2_scenarios' fixture): the cap of 3 and the few-ideas line, no two
   ideas sharing a player, the deadline, and every stored card is G2's own card of the pricing (no second
   pricing); the baseline pass shared is the pass a pricing runs itself (bit for bit, the season-sim world).
F. Now: stale ideas dropped (a player moved, an add taken, a pick changed hands, the window passed).
G. The hub card (strings, the page, the publish check's text audits and fonts) and the GM snapshot's part.
H. Real state (slow): the screen and shortlist on today's files, read-only (hash_state identical).

Made-up names only (Marcus, Dana, Jordan, Tyler in the card mock; the fixtures' own names).
"""
from __future__ import annotations

import json
import sys
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "scripts"))

from modules import gm_trade as gt                       # noqa: E402
from modules import trade_ideas as ti                    # noqa: E402
from modules.data_loader import MANAGERS                 # noqa: E402

M = list(MANAGERS)
CFG = {"per_team": 3, "finalists_per_team": 3, "max_priced": 12, "pair_pool": 4, "next_season_min": 1.0,
       "premium_rounds": 2, "upside_min": 5, "game_changer_rank": 20, "max_seconds": 600, "partner_min_score": 0,
       "weights": {"balanced": {"near": 1, "title": 1, "next": 1}, "win_now": {"near": 2, "title": 1, "next": 0.5},
                   "rebuild": {"near": 0.5, "title": 1, "next": 2}}}
R = ti.Rules.from_config(CFG)


# =============================================================================
# A. config
# =============================================================================

def test_every_config_key_is_required():
    for k in CFG:
        bad = {x: v for x, v in CFG.items() if x != k}
        with pytest.raises(ti.IdeasError):
            ti.Rules.from_config(bad)
    with pytest.raises(ti.IdeasError):
        ti.Rules.from_config(None if False else {**CFG, "weights": {"balanced": CFG["weights"]["balanced"]}})
    with pytest.raises(ti.IdeasError):
        ti.Rules.from_config({**CFG, "per_team": "3"})
    with pytest.raises(ti.IdeasError):
        ti.Rules.from_config({**CFG, "next_season_min": 0})
    with pytest.raises(ti.IdeasError):
        ti.Rules.from_config({**CFG, "weights": {**CFG["weights"], "rebuild": {"near": 1, "title": 1}}})
    assert R.weights["rebuild"]["next"] == 2.0 and R.per_team == 3


def test_the_live_config_is_read_or_refused():
    from modules.data_loader import _LEAGUE_CONFIG as full
    if "trade_ideas" in full:
        ti.Rules.from_config()
    else:
        with pytest.raises(ti.IdeasError, match="never defaulted"):
            ti.Rules.from_config()


# =============================================================================
# B. next season
# =============================================================================

def test_slot_values_average_to_the_round_and_fall_by_the_slope():
    v = ti.slot_values(40.0, -3.6392, 1, 4)
    assert abs(sum(v) / 4 - 40.0) < 1e-12
    assert v[0] > v[1] > v[2] > v[3]
    # by hand: places 0.625, 0.875, 1.125, 1.375 on the round axis
    import math
    xs = [math.log(x) for x in (0.625, 0.875, 1.125, 1.375)]
    mx = sum(xs) / 4
    assert v == pytest.approx([40.0 - 3.6392 * (x - mx) for x in xs], abs=1e-12)


def test_the_keepers_line_by_hand():
    from modules.keepability_v3 import probabilities_from_scores
    ns = ti.NextSeason(score={"A": 2.0, "B": 1.0, "C": 0.0, "S": 3.0}, K={"Nick": 1, "Benton": 1},
                       missing={0: 1.0}, va={"A": 40.0, "B": 30.0, "C": 20.0, "S": 50.0}, pick_value=lambda p: 0.0)
    p = probabilities_from_scores({"Nick": [("A", 2.0), ("B", 1.0), ("C", 0.0)]}, 1, {0: 1.0})["Nick"]
    assert ns.keepers("Nick", ["A", "B", "C"]) == pytest.approx(40 * p["A"] + 30 * p["B"] + 20 * p["C"])
    # exact by hand: one keeper of three, P(i) = e^s_i / sum e^s
    e = np.exp([2.0, 1.0, 0.0])
    assert ns.keepers("Nick", ["A", "B", "C"]) == pytest.approx(float(np.dot(e / e.sum(), [40, 30, 20])))
    # the star moves in: his keeper set is worth more; a player with no score (a free agent) adds nothing
    assert ns.keepers("Nick", ["S", "B", "C"]) > ns.keepers("Nick", ["A", "B", "C"])
    assert ns.keepers("Nick", ["A", "B", "C", "Free Guy"]) == ns.keepers("Nick", ["A", "B", "C"])


def test_a_next_draft_pick_by_its_slot_odds_and_a_2028_pick_at_its_rounds_average(monkeypatch):
    from modules import draft_values as dv
    table = {"measures": {"fppg": {"curve": {"a": 40.0, "b": -4.0}, "rounds": {}}}}
    monkeypatch.setattr(dv, "load", lambda base: table)
    monkeypatch.setattr(dv, "value", lambda t, m, r: {"value": 40.0 - 2 * (r - 1)})
    kw = {"players": [], "missing_keepers": {0: 1.0}}
    finish = {m: {"1": 10.0, "2": 20.0, "3": 30.0, "4": 40.0} for m in M}
    ns, _info = ti.next_season_inputs(".", None, finish=finish, managers=M, picks_in_round=lambda y, r: 3 if r == 10 else 4,
                                      next_draft=2027, kw=kw, ratings_result={"players": {}})
    vals = ti.slot_values(40.0, -4.0, 1, 4)
    # 4th place picks first: P(slot 1) = P(4th) = 40%
    want = 0.4 * vals[0] + 0.3 * vals[1] + 0.2 * vals[2] + 0.1 * vals[3]
    assert ns.pick_value(ti.PickRef(2027, 1, "Nick")) == pytest.approx(want)
    assert ns.pick_value(ti.PickRef(2028, 1, "Nick")) == pytest.approx(40.0)          # decision 6
    assert ns.pick_value(ti.PickRef(2027, 10, "Nick")) == pytest.approx(40.0 - 18)    # 3 picks: the average
    with pytest.raises(ti.IdeasError):
        ns2, _ = ti.next_season_inputs(".", None, finish={}, managers=M, picks_in_round=lambda y, r: 4,
                                       next_draft=2027, kw=kw, ratings_result={"players": {}})
        ns2.pick_value(ti.PickRef(2027, 1, "Nick"))


# =============================================================================
# C. the pick rules
# =============================================================================

def _tw(rosters, **kw):
    base = dict(managers=M, rosters=rosters, universe=[n for a, i in rosters.values() for n in list(a) + list(i)],
                owners={(2027, 2, "Hayden"): "Benton", (2027, 3, "Nick"): "Garrett"},
                drafts=[2027, 2028], live_rounds=lambda y: 10 if y == 2027 else 9,
                picks_in_round=lambda y, r: 3 if (y == 2027 and r == 10) else 4,
                deadline=date(2027, 3, 4), today=date(2026, 11, 1), active_spots=15, il_slots=2,
                window_week=1, window_day=date(2026, 11, 2), free_agents=[])
    base.update(kw)
    return gt.TradeWorld(**base)


def test_holdings_are_the_live_rounds_each_side_holds():
    tw = _tw({m: ((), ()) for m in M})
    h = ti.holdings(tw)
    assert sum(len(v) for v in h.values()) == 4 * (10 + 9)
    assert ti.PickRef(2027, 2, "Hayden") in h["Benton"] and ti.PickRef(2027, 2, "Hayden") not in h["Hayden"]
    assert ti.PickRef(2027, 3, "Nick") in h["Garrett"]
    assert all(p.round <= (10 if p.year == 2027 else 9) for v in h.values() for p in v)    # no keeper round


# =============================================================================
# D. the filter and the steer, by hand
# =============================================================================

def _pl(w8, w9, title, money, bar=0.005):
    x = lambda c, b=bar: {"change": c, "bar": b, "within": abs(c) <= b}
    return {"weeks": [dict(x(w8), week=8), dict(x(w9), week=9)], "title": x(title), "money": x(money, 0.6)}


def test_helps_both_sides_recounted_by_hand():
    # Nick: +5.6 points wk 8 (bar 0.5), title +3.2 points, +$7; Benton: wk 9 +2.5, title -0.2 (within), +$1 (within)
    nick, benton = _pl(0.056, -0.011, 0.032, 7.0), _pl(0.007, 0.025, -0.002, 0.4)
    assert ti.priced_gains(nick, -0.14, R) == ["wk 8", "title", "money"]
    assert ti.priced_gains(benton, 0.09, R) == ["wk 8", "wk 9"]
    # by hand: a line gains when its change is positive and outside its bar
    assert ti.priced_gains(_pl(0.004, -0.02, -0.01, -3.0), 0.5, R) == []          # nothing beyond the noise
    assert ti.priced_gains(_pl(0.004, -0.02, -0.01, -3.0), 1.0, R) == ["next"]    # next season alone counts
    # Benton's rank, balanced, by hand: (0.007 + 0.025)/0.005 + (-0.002)/0.005 + 0.09/1.0
    assert ti.priced_rank(benton, 0.09, "balanced", R) == pytest.approx(6.4 - 0.4 + 0.09)


def test_each_status_moves_the_rank_as_the_config_says():
    pl = _pl(0.02, 0.01, 0.004, 1.0)            # near 6 bars, title 0.8 bars
    nxt = -3.0                                   # gives up 3 points per game next season
    by = {s: ti.priced_rank(pl, nxt, s, R) for s in ("balanced", "win_now", "rebuild")}
    assert by["balanced"] == pytest.approx(6 + 0.8 - 3)
    assert by["win_now"] == pytest.approx(2 * 6 + 0.8 - 0.5 * 3)          # production now, picks cheap
    assert by["rebuild"] == pytest.approx(0.5 * 6 + 0.8 - 2 * 3)          # next season counts double
    assert by["win_now"] > by["balanced"] > 0 > by["rebuild"]


def test_rebuild_keeps_his_premium_picks_unless_youth_upside_or_a_game_changer():
    first, third = ti.PickRef(2027, 1, "Nick"), ti.PickRef(2027, 3, "Nick")
    info = {"Old Vet": {"age": 33, "pot": 60, "ovr": 62}, "Kid": {"age": 21, "pot": 70, "ovr": 60},
            "Riser": {"age": 26, "pot": 75, "ovr": 68}, "Star": {"age": 30, "pot": 80, "ovr": 85}}
    rank = {"Star": 5, "Old Vet": 80, "Kid": 120, "Riser": 60}
    g = lambda gets, picks, st="rebuild": ti.gate("Nick", picks, gets, st, R, info, rank)
    assert g(["Old Vet"], [first]) is not None
    assert g(["Old Vet"], [third]) is None                         # not premium (round 3 > 2)
    assert g(["Kid"], [first]) is None                             # youth: 21 <= 23
    assert g(["Riser"], [first]) is None                           # upside: 75 - 68 = 7 >= 5
    assert g(["Star"], [first]) is None                            # game-changer: rank 5 <= 20
    assert g(["Old Vet"], [first], "win_now") is None              # win-now gives picks for production
    assert g(["Old Vet"], [first], "balanced") is None


# =============================================================================
# E. build() on a made-up league
# =============================================================================

def _res(trade, ch):
    """A pricing's result in gm_trade.price's shape: ch {manager: (w1, w2, title, money)} changes."""
    teams = {}
    for m in (trade.a, trade.b):
        w1, w2, t, mo = ch.get(m, (0, 0, 0, 0))
        cell = lambda c, b: {"before": 0.5, "after": 0.5 + c, "change": c, "se": 0.001, "bar": b,
                             "within": abs(c) <= b}
        teams[m] = {"title": cell(t, 0.005), "money": cell(mo, 0.6),
                    "weeks": [dict(cell(w1, 0.005), week=1, opponent=None), dict(cell(w2, 0.005), week=2, opponent=None)]}
    pk = []
    for to, frm, ps in ((trade.a, trade.b, trade.a_picks), (trade.b, trade.a, trade.b_picks)):
        for p in ps:
            pk.append({"pick": {"year": p.year, "round": p.round, "owner": p.owner}, "from": frm, "to": to,
                       "picks_in_round": 4, "odds": None, "odds_source": None,
                       "history": [{"picks": [], "drafts": 0}] * 4})
    return {"kind": "trade", "request": trade.request, "a": trade.a, "b": trade.b,
            "window": {"week": 1, "day": "2026-11-02"},
            "gets": {trade.a: {"players": list(trade.a_gets), "picks": [p.text() for p in trade.a_picks]},
                     trade.b: {"players": list(trade.b_gets), "picks": [p.text() for p in trade.b_picks]}},
            "drops": {m: list(v) for m, v in trade.drops.items()}, "adds": {}, "chosen": {}, "teams": teams,
            "players": [], "picks": pk, "weeks": [1, 2], "sims": 300, "seed": 1, "noise": {}, "seconds": {},
            "sources": {"tags_run": None}, "team_status": {}}


@pytest.fixture(scope="module")
def league():
    import test_g2b_trade_choice as G
    fx = G._fixture()
    inp = G._inputs(fx)
    return inp


def _ctx(inp):
    return SimpleNamespace(inputs=inp, managers=M, meta={"tags_run": None}, base=ROOT, data=None,
                           hz=SimpleNamespace(label=lambda: "Monday move"))


def _ns(inp):
    names = [n for st in inp.managers.values() for n in st.roster()]
    score = {n: (3.0 if n.startswith("Core") else 1.0 if "Star" in n else 0.0) for n in names}
    va = {n: 40.0 if n.startswith("Core") else 45.0 if "Star" in n else 20.0 for n in names}
    return ti.NextSeason(score=score, K={m: 5 for m in M}, missing={0: 1.0}, va=va,
                         pick_value=lambda p: 40.0 - 2.0 * (p.round - 1)), {}


def _flat(inp):
    """A next season that no player trade moves (every player the same score and value; no picks traded)."""
    names = [n for st in inp.managers.values() for n in st.roster()]
    return ti.NextSeason(score={n: 1.0 for n in names}, K={m: 5 for m in M}, missing={0: 1.0},
                         va={n: 30.0 for n in names}, pick_value=lambda p: 40.0 - 2.0 * (p.round - 1)), {}


def _build(inp, monkeypatch, prices, rules=R, today=date(2026, 11, 1), status=None, ns=None):
    from modules import advice_v2 as av
    tw = _tw({m: (tuple(st.active), tuple(st.il)) for m, st in inp.managers.items()}, today=today,
             free_agents=list(inp.pool))
    monkeypatch.setattr(gt, "window_of", lambda ctx: (1, date(2026, 11, 2)))
    monkeypatch.setattr(gt, "trade_world", lambda ctx, w, d: tw)
    monkeypatch.setattr(av, "title_point_values", lambda inputs, m: {1: 0.0004, 2: 0.0004, 3: 0.0004})
    monkeypatch.setattr(av, "title_leverage", lambda inputs, m, w: 0.04)
    if status:
        monkeypatch.setattr(ti, "status_of", lambda inputs, m: status.get(m, "balanced"))
    seen = []

    def fake(trade, base_pass):
        seen.append(trade)
        return prices(trade)
    ns, info = ns or _ns(inp)
    blob = ti.build(_ctx(inp), rules=rules, sims=300, now=datetime(2026, 11, 1, 12), noise=SimpleNamespace(title_floor=0.005),
                    ns=ns, info=info, finish={}, price_fn=fake, games=50.0)
    return blob, seen, tw


def _helps_all(trade):
    return _res(trade, {trade.a: (0.03, 0.01, 0.01, 2.0), trade.b: (0.02, 0.02, 0.01, 2.0)})


@pytest.mark.slow    # the whole screen on G2b's league: 8.1-8.9 s on Nick's 3.14 (12-11)
def test_build_every_idea_passes_the_rules_and_is_g2s_own_card(league, monkeypatch):
    blob, seen, tw = _build(league, monkeypatch, _helps_all)
    assert blob["shortlist"] and seen
    for t in seen:                               # every priced trade passed gm_trade.check (the rules' words)
        assert not t.unresolved() or t.need_drops
        assert len(t.a_picks) == len(t.b_picks) <= 1         # equal counts, one swap at most, never a lone pick
        for p in t.a_picks + t.b_picks:
            assert 1 <= p.round <= tw.live_rounds(p.year)       # no keeper round
    req = {t.request: t for t in seen}
    for tid, t in blob["trades"].items():
        res = _helps_all(req[t["request"]])
        pub = gt.public(res)
        assert t["cards"][t["a"]] == pub["card"]                 # G2's own card of that pricing
        assert t["cards"][t["b"]] == pub["card_partner"]         # and from the other side
    for m in M:
        assert len(blob["teams"][m]["ideas"]) <= 3
        names = [n for i in blob["teams"][m]["ideas"] for n in sum(blob["trades"][i]["gives"].values(), [])]
        assert len(names) == len(set(names))                     # no two ideas share a player


@pytest.mark.slow    # the whole screen on G2b's league: 8.1-8.9 s on Nick's 3.14 (12-11)
def test_build_drops_an_idea_that_helps_one_side_only(league, monkeypatch):
    one = lambda trade: _res(trade, {trade.a: (0.05, 0.05, 0.02, 5.0), trade.b: (-0.01, -0.01, -0.01, -3.0)})
    blob, seen, _tw_ = _build(league, monkeypatch, one, ns=_flat(league))
    # priced on a flat next season, the other side gains on no line; a pick-swap balancer's next season could
    # still help him, so only the player-only trades are asked to drop
    for t in blob["trades"].values():
        assert any(t["picks"][m] for m in (t["a"], t["b"])), t["request"]
    assert seen
    for r in blob["shortlist"]:
        if r.get("id") and not r["fate"].startswith("kept"):
            assert "no line helps" in r["fate"] or "partner bar" in r["fate"]


def test_the_few_ideas_line():
    assert ti.few_text(3, 3) is None
    assert ti.few_text(1, 3) == "Only 1 idea helps both sides today."
    assert ti.few_text(2, 3) == "Only 2 ideas help both sides today."
    assert ti.few_text(0, 3) == ti.NONE_TEXT


def test_no_ideas_after_the_deadline(league, monkeypatch):
    blob, seen, _ = _build(league, monkeypatch, _helps_all, today=date(2027, 3, 5))
    assert not seen and not blob["trades"] and blob["note"] == ti.DEADLINE_TEXT
    cur = ti.current(blob, rosters={}, il={}, owners={}, taken=[], window_week=1, today=date(2027, 3, 5),
                     deadline=date(2027, 3, 4), managers=M)
    assert all(t["note"] == ti.DEADLINE_TEXT and not t["ideas"] for t in cur["teams"].values())


def test_the_shared_baseline_is_the_pass_each_pricing_runs_itself():
    """gm_trade.run_passes' base_pass (V3): two trades priced against one baseline give exactly the numbers
    each gives priced alone (the season-sim test world; run_season is deterministic in its seed)."""
    import test_gm_trade as T
    mp = pytest.MonkeyPatch()
    from modules import simulator_playoff_odds as spo
    import test_season_sim as S
    mp.setattr(spo, "resolve_completed_week", lambda d, w: None)
    try:
        data, teams = S._world()
        world = (data, teams)
        t1 = T._trade(a_picks=[gt.Pick(2027, 1, "Benton")], b_picks=[gt.Pick(2027, 1, "Nick")])
        t2 = T._trade(a_gets=["Benton1"], b_gets=["Nick1"])
        alone = T._price(world, t2)
        first = T._price(world, t1)
        keep = {m: {n: 0.5 for n in teams[m].players} for m in M}
        shared = gt.price(data, t2, seed=11, sims=300, statuses=None, tag_anchors=None, known_base={}, now=T._now(),
                          keep=keep, lines=T.LINES, picks_in_round=lambda y, r: 4, next_draft=2027,
                          team_projections=teams, base_pass=first["_passes"][0])
        for k in ("dollars", "reg_finish", "reg_points", "cup_finish"):
            assert np.array_equal(getattr(alone["_passes"][1], k), getattr(shared["_passes"][1], k))
            assert np.array_equal(getattr(alone["_passes"][0], k), getattr(shared["_passes"][0], k))
        strip = lambda r: {k: v for k, v in r.items() if k not in ("_passes", "seconds")}
        assert json.dumps(strip(alone), sort_keys=True, default=str) == json.dumps(strip(shared), sort_keys=True,
                                                                                    default=str)
        with pytest.raises(gt.TradeRefused):
            gt.price(data, t2, seed=11, sims=200, statuses=None, tag_anchors=None, known_base={}, now=T._now(),
                     keep=keep, lines=T.LINES, picks_in_round=lambda y, r: 4, next_draft=2027,
                     team_projections=teams, base_pass=first["_passes"][0])
    finally:
        mp.undo()


# =============================================================================
# F. now: stale ideas dropped
# =============================================================================

def _blob():
    t = {"id": "t1", "a": "Nick", "b": "Benton", "request": "Nick trade Benton: gives A1; gets B1",
         "gives": {"Nick": ["A1"], "Benton": ["B1"]}, "picks": {"Nick": [], "Benton": [{"year": 2027, "round": 2,
                                                                                         "owner": "Benton"}]},
         "drops": {"Nick": ["A2"]}, "adds": {"Benton": ["Free Guy"]}, "cards": {}, "summary": {}, "why": {},
         "lines": {"Nick": {"status": "balanced"}, "Benton": {"status": "balanced"}}, "schedule_fit": False}
    return {"schema": 1, "as_of": "x", "window": {"week": 8}, "rules": {"per_team": 3}, "trades": {"t1": t},
            "teams": {m: {"ideas": ["t1"] if m in ("Nick", "Benton") else []} for m in M}, "status": {}}


def _cur(**kw):
    base = dict(rosters={"Nick": ["A1", "A2"], "Benton": ["B1"]}, il={}, owners={}, taken=["A1", "A2", "B1"],
                window_week=8, today=date(2026, 12, 11), deadline=date(2027, 3, 4), managers=M)
    base.update(kw)
    return ti.current(_blob(), **base)


def test_an_idea_stands_until_its_players_move():
    assert [x["id"] for x in _cur()["teams"]["Nick"]["ideas"]] == ["t1"]
    assert not _cur(rosters={"Nick": ["A2"], "Benton": ["B1"]})["teams"]["Nick"]["ideas"]          # A1 moved
    assert not _cur(rosters={"Nick": ["A1"], "Benton": ["B1"]})["teams"]["Nick"]["ideas"]          # his drop moved
    assert not _cur(il={"Nick": ["A1"]})["teams"]["Nick"]["ideas"]                                # into IL
    assert not _cur(taken=["A1", "A2", "B1", "Free Guy"])["teams"]["Benton"]["ideas"]            # the add is taken
    assert not _cur(owners={(2027, 2, "Benton"): "Hayden"})["teams"]["Benton"]["ideas"]          # the pick moved
    c = _cur(rosters={"Nick": ["A2"], "Benton": ["B1"]})
    assert c["dropped"] == [("t1", "A1 moved")] and c["teams"]["Nick"]["note"] == ti.NONE_TEXT


def test_every_idea_goes_when_its_window_passed_or_the_file_is_missing():
    c = _cur(window_week=9)
    assert all(not t["ideas"] and t["note"] == ti.STALE_TEXT for t in c["teams"].values())
    c = ti.current(None, rosters={}, il={}, owners={}, taken=[], window_week=8, today=date(2026, 12, 11),
                   deadline=date(2027, 3, 4), managers=M)
    assert all(t["note"] == ti.STALE_TEXT for t in c["teams"].values())


def test_the_file_round_trips_lf_and_refuses_another_schema(tmp_path):
    p = ti.write(tmp_path, _blob(), tmp_path / "x.json")
    assert b"\r" not in p.read_bytes()
    assert ti.read(tmp_path, p) == json.loads(p.read_text(encoding="utf-8"))
    p.write_text('{"schema": 2}', encoding="utf-8")
    with pytest.raises(ti.IdeasError):
        ti.read(tmp_path, p)
    assert ti.read(tmp_path, tmp_path / "none.json") is None


# =============================================================================
# G. the hub card and the GM
# =============================================================================

def _mock_card():
    """A made-up league's priced trade (Marcus, Dana), through G2's own card()."""
    res = {"kind": "trade", "request": "Marcus trade Dana: gives Leo Vance; gets Abe Kerr", "a": "Marcus", "b": "Dana",
           "window": {"week": 8, "day": "2026-12-14"},
           "gets": {"Marcus": {"players": ["Abe Kerr"], "picks": []}, "Dana": {"players": ["Leo Vance"], "picks": []}},
           "drops": {}, "adds": {}, "chosen": {}, "weeks": [8, 9], "sims": 20000, "seed": 1, "noise": {},
           "players": [{"player": "Leo Vance", "from": "Marcus", "to": "Dana", "keep": 0.41},
                       {"player": "Abe Kerr", "from": "Dana", "to": "Marcus", "keep": 0.12}],
           "picks": [], "sources": {"tags_run": None}, "team_status": {}, "seconds": {}}
    cell = lambda b, a, w=False: {"before": b, "after": a, "change": a - b, "se": 0.001, "bar": 0.005, "within": w}
    res["teams"] = {"Marcus": {"title": cell(0.31, 0.334), "money": cell(12.0, 19.0),
                               "weeks": [dict(cell(0.55, 0.61), week=8, opponent="Tyler"),
                                         dict(cell(0.48, 0.47, True), week=9, opponent="Jordan")]},
                    "Dana": {"title": cell(0.18, 0.178, True), "money": cell(-40.0, -39.0, True),
                             "weeks": [dict(cell(0.40, 0.41, True), week=8, opponent="Jordan"),
                                       dict(cell(0.52, 0.58), week=9, opponent="Tyler")]}}
    return gt.public(res)


def test_the_hub_card_and_its_page():
    """R2a: the idea card is redone (the swap first, one "Helps" line a side, the numbers behind a tap, the GM
    link) and lives in the Trade Center; its strings are still V3's (G2's card, the why lines)."""
    from modules.hub_v2 import ideas_card as ic, page_advice as pa
    pub = _mock_card()
    cur = {"teams": {"Marcus": {"ideas": [{"id": "t1", "a": "Marcus", "b": "Dana", "request": pub["request"],
                                           "cards": {"Marcus": pub["card"], "Dana": pub["card_partner"]},
                                           "why": {"Marcus": "Helps Marcus: win % wk 8, title odds, money",
                                                   "Dana": "Helps Dana: win % wk 9"},
                                           "lines": {"Marcus": {"status": "balanced"}, "Dana": {"status": "rebuild"}},
                                           "schedule_fit": True}], "note": "Only 1 idea helps both sides today."}},
           "error": None}
    iv = ti.team_view(cur, "Marcus")
    x = iv["ideas"][0]
    h = ic.idea_html(x, "Marcus", {}, "https://gm.example.dev/")
    for s_ in ("Schedule fit", "Helps Dana: win % Wk 9", "from Mon Dec 14", "Marcus gets Abe Kerr", "Title odds",
               "Keep chance: Leo Vance", "vs Tyler", "20,000 sims", "Price it in your GM"):
        assert s_.replace("'", "&#x27;") in h or s_ in h, s_
    assert "data-ti-idea" in h and ic.CSS.strip() and ic.CSS not in pa.CSS          # R2a: the CSS left Advice
    # the publish check's text audits and the fonts
    from modules.hub_v2 import publish_check as pc, fonts
    pieces = {"ideas": h}
    assert pc.champion_audit(pieces) == [] and pc.rule_audit(pieces) == []
    ta = pc.text_audit(pieces)
    assert not ta["object_hits"] and not ta["empty_hits"]
    assert fonts.audit(pieces)["uncovered"] == []


def test_the_team_view_is_from_his_side():
    pub = _mock_card()
    cur = {"teams": {"Dana": {"ideas": [{"id": "t1", "a": "Marcus", "b": "Dana", "request": pub["request"],
                                         "cards": {"Marcus": pub["card"], "Dana": pub["card_partner"]},
                                         "why": {"Marcus": "Helps Marcus: title odds", "Dana": "Helps Dana: win % wk 9"},
                                         "lines": {"Marcus": {"status": "balanced"}, "Dana": {"status": "rebuild"}},
                                         "schedule_fit": True}], "note": None}}, "error": None}
    v = ti.team_view(cur, "Dana")
    x = v["ideas"][0]
    assert x["card"]["cols"] == ["Dana", "Marcus"] and x["why"][0].startswith("Helps Dana")
    assert x["steer"] == "Priced for Rebuild" and x["fit"] == "Schedule fit" and v["error"] is False


def test_the_gm_snapshot_carries_every_teams_ideas(monkeypatch):
    from modules import gm_snapshot as gs
    pub = _mock_card()
    blob = {"schema": 1, "as_of": "2026-12-11T00:20:00", "window": {"week": 8}, "rules": {"per_team": 3},
            "status": {}, "trades": {"t1": {"id": "t1", "a": "Marcus", "b": "Dana", "request": pub["request"],
                                            "gives": {"Marcus": ["Leo Vance"], "Dana": ["Abe Kerr"]},
                                            "picks": {"Marcus": [], "Dana": []}, "drops": {}, "adds": {},
                                            "cards": {}, "summary": {"Marcus": "S-M", "Dana": "S-D"},
                                            "why": {"Marcus": "Helps Marcus: title odds", "Dana": "Helps Dana: x"},
                                            "lines": {"Marcus": {"status": "balanced"}, "Dana": {"status": "rebuild"}},
                                            "schedule_fit": True}},
            "teams": {"Marcus": {"ideas": ["t1"]}, "Dana": {"ideas": ["t1"]}}}
    monkeypatch.setattr(ti, "read", lambda base: blob)
    monkeypatch.setattr(ti, "live_now", lambda base, now, data, managers: dict(
        rosters={"Marcus": ["Leo Vance"], "Dana": ["Abe Kerr"]}, il={}, owners={}, taken=[], window_week=8,
        today=date(2026, 12, 11), deadline=date(2027, 3, 4), managers=["Marcus", "Dana"]))
    ctx = SimpleNamespace(base=ROOT, now=None, data=None, managers=["Marcus", "Dana"])
    part = gs.trade_ideas_part(ctx)
    assert part["teams"]["Dana"]["ideas"] == ["t1"] and part["trades"]["t1"]["summary"] == "S-M"
    assert part["trades"]["t1"]["priced_for"] == {"Marcus": "balanced", "Dana": "rebuild"}
    assert "trade_ideas" in Path(gs.__file__).read_text(encoding="utf-8")


def test_one_definition_each():
    src = Path(ti.__file__).read_text(encoding="utf-8")
    for s in ("gt.price(", "check(req, tw)", "gc.choose(", "av.protected_for(", "probabilities_from_scores",
              "mv.roster_week_totals(", "av.title_point_values(", "gt.public(res)", "base_pass=base_pass"):
        assert s in src, s
    run = (ROOT / "scripts" / "trade_ideas.py").read_text(encoding="utf-8")
    assert "print(f\"trade ideas: {n_ideas} ideas" in run and "player" not in run.split("def main")[1].split("print(")[1]


# =============================================================================
# H. real state (slow)
# =============================================================================

@pytest.mark.slow
@pytest.mark.real
def test_real_state_the_screen_and_shortlist_read_only():
    if not (ROOT / "output" / "title_odds_latest.json").is_file():
        pytest.skip("no real state")
    import hash_state
    from modules import gm_context
    from modules.league_clock import league_now
    before = hash_state.record()
    ctx = gm_context.load(ROOT, league_now())
    seen = []

    def rec(trade, base_pass):
        seen.append(trade)
        raise gt.TradeRefused("recorded")
    blob = ti.build(ctx, rules=R, sims=20000, now=ctx.now, price_fn=rec)
    assert blob["screened"]["singles"] > 0 and len(seen) == len(blob["shortlist"]) <= R.max_priced
    assert hash_state.record() == before


# -- Nick 12-11: the trade ideas run inside the nightly, right before the hub --------------------------------

def test_trade_ideas_is_a_nightly_step_right_before_the_hub():
    from modules import nightly
    st = nightly.STEPS["nightly"]
    assert st.index("trade_ideas") == st.index("hub") - 1
    for mode, steps in nightly.STEPS.items():
        if mode != "nightly":
            assert "trade_ideas" not in steps, mode


def test_the_workflow_no_longer_runs_trade_ideas_after_the_hub():
    wf = (Path(__file__).resolve().parent.parent / "deploy" / "state-repo" / ".github" / "workflows"
          / "run.yml").read_text(encoding="utf-8")
    assert "scripts/trade_ideas.py" not in wf
    assert "- name: Trade ideas (V3)" not in wf


class _R:
    def __init__(self, rc, out="", err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err


def _bare_run(tmp_path):
    from modules import nightly
    r = nightly.Run.__new__(nightly.Run)
    r.base, r.ctx = tmp_path, {}
    return r


def test_the_step_returns_the_scripts_summary_line(tmp_path, monkeypatch):
    from modules import nightly
    seen = {}

    def fake(cmd, **kw):
        seen["cmd"], seen["cwd"] = cmd, kw.get("cwd")
        return _R(0, "screening\ntrade ideas: 6 ideas (4 trades kept of 12 shortlisted; …); wrote trade_ideas.json\n")
    monkeypatch.setattr(nightly.subprocess, "run", fake)
    r = _bare_run(tmp_path)
    out = r.step_trade_ideas()
    assert out.startswith("trade ideas: 6 ideas")
    assert seen["cmd"][1:] == ["scripts/trade_ideas.py", "run"] and seen["cwd"] == str(tmp_path)
    assert r.ctx["trade_ideas"]["error"] is None


def test_the_step_is_soft_a_failure_or_timeout_never_raises(tmp_path, monkeypatch):
    from modules import nightly
    monkeypatch.setattr(nightly.subprocess, "run",
                        lambda cmd, **kw: _R(1, "trade ideas: FAILED (ValueError); trade_ideas.json records it; 3 s\n"))
    r = _bare_run(tmp_path)
    out = r.step_trade_ideas()
    assert out.startswith("FAILED (recorded, the run goes on): exit 1")
    assert r.ctx["trade_ideas"]["error"].startswith("trade ideas: FAILED")

    def boom(cmd, **kw):
        raise nightly.subprocess.TimeoutExpired(cmd, nightly.STEP_TIMEOUT_S)
    monkeypatch.setattr(nightly.subprocess, "run", boom)
    r = _bare_run(tmp_path)
    assert r.step_trade_ideas().startswith("FAILED (recorded, the run goes on): ran past")
