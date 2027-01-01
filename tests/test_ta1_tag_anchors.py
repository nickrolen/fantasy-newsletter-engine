"""
tests/test_ta1_tag_anchors.py -- TA1: advice's injury-tag chains anchored where
the betting line's are (claude/HANDOFF_TA1_TAG_ANCHORS_2026-12-07.md; AB1 s.1.6).

Before: advice anchored every chain tag at its fetch date and restarted the
chain there, while the live line and the season pass anchor it where the line
first saw it and condition it on the games the logs resolved
(simulator_betting.TagChain). Mid-week, advice could charge a horizon game the
line had already spent. Now MondayInputs.tag_chain carries the pass's chain and
both of advice's draw sites (_scores and marginal_value) read it.

A. THE EQUALITY (s.2): on a synthetic league -- tags anchored a week before the
   fetch date, misses and a play observed, an NBA-report verdict -- advice's
   price draws (_scores) equal the season pass's own call (simulate_week_matrix
   with the chain and chain_start, as week_score_matrices makes it) bit for bit,
   and marginal_value's availability equals tag_blocks + baseline_blocks +
   entry_available game for game. Without the chain they differ (not vacuous).
B. THE RECOUNT: the chain's P(plays) per remaining game by hand from Nick's
   table (LEAGUE_RULES / the brief: O 0/.5/.4, Q .6/.55/.45 since 12-31) and the anchor,
   on crn's keyed uniforms -- never through absence's distribution code.
C. The claim and far inputs carry the chain; a far week normally sees none of it.
D. The refusals.
E. Real state (read-only): advice_live.line_chain IS the chain run_season builds,
   and a tag the line's record lacks is anchored at the fetch date and named.
"""
from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

import advice_v2_scenarios as S
from modules import absence, crn
from modules import advice_v2 as av
from modules import marginal_value as mv
from modules import simulator_betting as sb
from modules.projections import DEFAULT_WEEKLY_STD_DEV, TeamProjections

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from league_state import needs_state                        # noqa: E402

SEED, N = 20261207, 2000
SETTINGS = av.Settings(seed=SEED, price_sims=N, screen_sims=32, long_sims=8)
FETCH = S.day(1, 6)                 # Sunday of week 1: the tags' fetch date and the chain's as_of
NOW = S.at(1, 6, 15)                # after week 1's close: a chat move, horizon weeks 2-3
MON1 = S.day(1, 0)                  # the line's anchor: a week before the fetch
# Nick's stated table (LEAGUE_RULES / the brief, s.9): P(plays game k | missed every earlier one)
TABLE = {"O": (0.00, 0.50, 0.40), "Q": (0.60, 0.55, 0.45)}
REST = [(w, d) for w in (2, 3, 4) for d in (1, 3)]          # Tue and Thu of weeks 2-4


def league():
    """Nick's 15: nine fillers, an untagged 'Durable' (GP 60: the baseline) and
    five tagged players, each anchored by the line a week before the fetch
    unless said:
      Spent O   O; missed Mon, Wed, Fri of week 1 -- his chain is spent;
      Late O    O; missed Mon, Wed -- his third chain game is week 2's Tuesday;
      Played Q  Q; PLAYED Monday and Thursday -- the chain is over;
      Fresh Q   Q; first seen by the line on the fetch date (anchored there);
      Report Q  Q; missed Monday, the NBA report has him Out Sunday (the fetch date).
    A free agent tagged O (FA O), whom no line priced. Opponents flat."""
    fx = S.Fixture(weeks=(1, 2, 3, 4))
    for i in range(9):
        fx.player(f"Filler {i}", [(w, d) for w in (1, 2, 3, 4) for d in (0, 2, 4)], 20.0,
                  manager="Nick", keep=0.5 - 0.01 * i)
    fx.player("Durable", [(1, 0)] + REST, 22.0, gp=60, manager="Nick", keep=0.3)
    fx.player("Spent O", [(1, 0), (1, 2), (1, 4)] + REST, 30.0, status="O", manager="Nick", keep=0.9)
    fx.player("Late O", [(1, 0), (1, 2)] + REST, 30.0, status="O", manager="Nick", keep=0.9)
    fx.player("Played Q", [(1, 0), (1, 3)] + REST, 30.0, status="Q", manager="Nick", keep=0.9)
    fx.player("Fresh Q", REST, 30.0, status="Q", manager="Nick", keep=0.9)
    fx.player("Report Q", [(1, 0), (1, 6)] + REST, 30.0, status="Q", manager="Nick", keep=0.9)
    S.opponents_flat(fx, {"Hayden": 18.0, "Benton": 18.0, "Garrett": 18.0})
    fx.player("FA O", REST, 26.0, status="O", fa=True)
    for i in range(4):
        fx.player(f"Wire {i}", REST, 15.0 - i, fa=True)
    return fx


def line_chain():
    """The season pass's chain for week 1, as season_sim._tag_chain makes it."""
    return sb.TagChain(
        anchors={"Spent O": MON1, "Late O": MON1, "Played Q": MON1, "Fresh Q": FETCH, "Report Q": MON1},
        week_info=(1, [S.day(1, k) for k in range(7)]),
        observed={"Spent O": {S.day(1, 0): False, S.day(1, 2): False, S.day(1, 4): False},
                  "Late O": {S.day(1, 0): False, S.day(1, 2): False},
                  "Played Q": {S.day(1, 0): True, S.day(1, 3): True},
                  "Report Q": {S.day(1, 0): False},
                  "Durable": {S.day(1, 0): True}},
        as_of=FETCH)


DECIDED = {"nba_report": {"Report Q": {FETCH.isoformat(): "O"}}}


def inputs(chain=True):
    inp = league().inputs(now=NOW, close=S.close_of(1), balance=False,
                          tag_chain=line_chain() if chain else None)
    inp.decided = dict(DECIDED)          # before any draw: _scores and _mv_ctx read it
    return inp


def pass_world(inp):
    """The pass's data: the same schedule, current week = the week in progress."""
    return av.World(inp.world.nba_schedule, inp.world.schedule["weeks"], 1, None)


def pass_scores(inp, manager, week):
    """The season pass's own call for a later week (week_score_matrices)."""
    st = inp.managers[manager]
    world, chain = pass_world(inp), line_chain()
    tp = {manager: TeamProjections(manager, {x: inp.projection(x) for x in sorted(st.roster())},
                                   weekly_std_dev=float(inp.weekly_sd.get(manager, DEFAULT_WEEKLY_STD_DEV)))}
    res = sb.simulate_week_matrix(world, tp, world.week(week), inp.statuses, sb.KeyedDraws(SEED, N),
                                  managers=[manager], il_mask={manager: set(st.il)}, tag_chain=chain,
                                  chain_start=chain.as_of, decided=DECIDED)
    return res[manager]["score"]


# =============================================================================
# A. The equality
# =============================================================================

@pytest.mark.slow
def test_advice_prices_draw_exactly_the_season_passs_draws():
    inp = inputs()
    assert (inp.kind, inp.horizon, inp.anchor) == (av.CHAT, (2, 3), FETCH)
    for m in S.MANAGERS:
        st = inp.managers[m]
        for w in inp.weeks():
            mine = av._scores(inp, m, frozenset(st.roster()), frozenset(st.il), w, SETTINGS)[0]
            assert np.array_equal(mine, pass_scores(inp, m, w)), (m, w)


@pytest.mark.slow
def test_without_the_chain_nicks_week_two_draws_differ():
    """Not vacuous: the fetch-date anchors (before TA1) price week 2 otherwise."""
    inp = inputs(chain=False)
    st = inp.managers["Nick"]
    old = av._scores(inp, "Nick", frozenset(st.roster()), frozenset(st.il), 2, SETTINGS)[0]
    assert not np.array_equal(old, pass_scores(inp, "Nick", 2))
    assert old.mean() < pass_scores(inp, "Nick", 2).mean()      # games the line has spent, charged again


def _pass_availability(inp, name, d, week):
    world, chain = pass_world(inp), line_chain()
    tp = {"Nick": TeamProjections("Nick", {name: inp.projection(name)})}
    draws = sb.KeyedDraws(SEED, N)
    blocks = sb.tag_blocks(world, tp, inp.statuses, draws, None, chain.anchors, chain.week_info,
                           chain.observed, chain.as_of, None, DECIDED)
    base = sb.baseline_blocks(world, tp, draws, sb.hazard_anchor(world), ["Nick"],
                              injury_statuses=inp.statuses, start=chain.as_of, decided=DECIDED)
    p = inp.projection(name)
    gov = absence.override_governs(week, inp.world.dates(week), p.out_weeks, p.return_week, p.out_from)
    entry = (name, 0.0, 0.0, "G", None, frozenset(), 0.0, not gov, name)
    return sb.entry_available(N, entry, d, None, blocks.get(name), base.get(name))


@pytest.mark.slow
def test_marginal_values_draws_equal_the_passs_game_for_game():
    """The screen and the title term's later weeks (marginal_value) draw what the
    pass draws: every Nick player, every game of weeks 2-3."""
    inp = inputs()
    ctx = av._mv_ctx(inp, inp.weeks(), N, SEED)
    checked = 0
    for name in inp.managers["Nick"].roster():
        p = ctx.player(name)
        for w in inp.weeks():
            for d in inp.world.dates(w):
                if p.team in inp.world.teams_on(d):
                    assert np.array_equal(mv._draws(ctx, p, d, w), _pass_availability(inp, name, d, w)), \
                        (name, d)
                    checked += 1
    assert checked >= 40
    # and the chain reached marginal_value: Late O's third game, Report Q's, Fresh Q's two
    assert set(mv.tag_missed(ctx, ctx.player("Late O"))) == {S.day(2, 1)}
    assert not mv.tag_missed(ctx, ctx.player("Spent O"))
    assert not any(v.any() for v in mv.tag_missed(ctx, ctx.player("Played Q")).values())


# =============================================================================
# B. The recount
# =============================================================================

def test_the_tables_are_nicks():
    for tag, probs in TABLE.items():
        assert absence.CHAIN_PLAY[tag] == pytest.approx(probs), f"{tag}: the recount's table is not the config's"


def test_recount_late_o_anchored_a_week_before_the_fetch():
    """Late O: O on Monday of week 1 (the line's anchor), missed Monday and
    Wednesday (logged). His team's games from the anchor: Mon, Wed, then
    week 2's Tuesday -- the chain's THIRD game, P(plays) = .40 by the table,
    so he misses it exactly when his keyed uniform u >= .40, and he plays
    every game after (a chain is three games). Under the old fetch-date
    anchor that Tuesday was the chain's FIRST game: P(plays) = 0."""
    inp = inputs()
    ctx = av._mv_ctx(inp, inp.weeks(), N, SEED)
    u = crn.keyed_uniforms(SEED, "absence", "Late O", MON1, n=N)
    hand = u >= TABLE["O"][2]
    tue2 = S.day(2, 1)
    assert np.array_equal(mv.tag_missed(ctx, ctx.player("Late O"))[tue2], hand)
    blocks = sb.tag_blocks(pass_world(inp), {"Nick": TeamProjections("Nick", {"Late O": inp.projection("Late O")})},
                           inp.statuses, sb.KeyedDraws(SEED, N), None, *(lambda c: (c.anchors, c.week_info,
                           c.observed, c.as_of))(line_chain()))
    assert np.array_equal(blocks["Late O"].missed(tue2), hand)
    assert abs(hand.mean() - (1 - TABLE["O"][2])) < 4 * np.sqrt(0.25 * 0.75 / N)
    for d in (S.day(2, 3), S.day(3, 1), S.day(3, 3)):
        assert mv._draws(ctx, ctx.player("Late O"), d, 2 if d < S.day(3, 0) else 3).all()
    old = av._mv_ctx(inputs(chain=False), [2, 3], N, SEED)
    assert mv.tag_missed(old, old.player("Late O"))[tue2].all()          # P(plays) 0 at a restarted chain


def test_recount_fresh_q_from_the_fetch_date():
    """Fresh Q: the line anchored him on the fetch date (Sunday, no game);
    nothing observed. Games Tue, Thu of week 2 and Tue of week 3. By hand from
    the table: he misses game 1 iff u >= .6, game 2 iff u >= .6 + .4 x .55, game
    3 iff u >= that + .4 x .45 x .45; P(plays) .6, .82 (= 1 - .4 x .45),
    .901 (= 1 - .4 x .45 x .55)."""
    p1, p2, p3 = TABLE["Q"]
    t1 = p1
    t2 = t1 + (1 - p1) * p2
    t3 = t2 + (1 - p1) * (1 - p2) * p3
    inp = inputs()
    ctx = av._mv_ctx(inp, inp.weeks(), N, SEED)
    u = crn.keyed_uniforms(SEED, "absence", "Fresh Q", FETCH, n=N)
    got = mv.tag_missed(ctx, ctx.player("Fresh Q"))
    for d, t in ((S.day(2, 1), t1), (S.day(2, 3), t2), (S.day(3, 1), t3)):
        assert np.array_equal(got[d], u >= t), d
    assert (t1, 1 - t2, 1 - t3) == pytest.approx((0.6, 0.4 * 0.45, 0.4 * 0.45 * 0.55))   # P(miss) by hand


# =============================================================================
# C. The claim and far inputs
# =============================================================================

def test_a_claim_week_carries_the_chain_and_a_far_week_sees_only_what_is_left():
    """claim_inputs (dataclasses.replace) keeps the run's chain and world. A
    chain is at most three games, so by week 3 only Fresh Q's third game is
    left of any chain; Spent O, Late O and Played Q are untagged there."""
    from modules import advice_goals as ag
    inp = inputs()
    opp = {m: {3: o3, 4: o4} for m, o3, o4 in (("Nick", "Garrett", "Hayden"), ("Hayden", "Benton", "Nick"),
                                               ("Benton", "Hayden", "Garrett"), ("Garrett", "Nick", "Benton"))}
    ci = ag.claim_inputs(inp, "Nick", None, 3, 3, opp, {})
    assert ci.tag_chain is inp.tag_chain and ci.world is inp.world and ci.horizon == (3, 4)
    ctx = av._mv_ctx(ci, ci.weeks(), N, SEED)
    first3 = ci.world.dates(3)[0]
    for name in ("Spent O", "Late O", "Played Q", "Report Q"):
        assert not [d for d in mv.tag_missed(ctx, ctx.player(name)) if d >= first3], name
    assert [d for d in mv.tag_missed(ctx, ctx.player("Fresh Q")) if d >= first3] == [S.day(3, 1)]


# =============================================================================
# D. The refusals and the one-place rules
# =============================================================================

def test_with_fetch_anchors_keeps_the_lines_and_anchors_the_rest_at_the_fetch_date():
    inp = inputs()
    a = inp.tag_chain.anchors
    assert {n: a[n] for n in line_chain().anchors} == dict(line_chain().anchors)
    assert a["FA O"] == FETCH
    assert inp.world.current_week == 1                       # the pass's current week
    assert sb.hazard_anchor(inp.world) == S.day(2, 0)
    assert inputs(chain=False).world.current_week == 0       # unchanged without a chain


def test_the_inputs_refuse_a_chain_the_draws_would_misread():
    inp = inputs()
    with pytest.raises(ValueError, match="current week"):
        replace(inp, world=av.World(inp.world.nba_schedule, inp.world.schedule["weeks"], 0, None)).check()
    with pytest.raises(ValueError, match="does not anchor"):
        replace(inp, tag_chain=line_chain()).check()          # FA O has no anchor
    late = replace(inp.tag_chain, anchors={**inp.tag_chain.anchors, "Late O": S.day(2, 2)})
    with pytest.raises(ValueError, match="after the horizon"):
        replace(inp, tag_chain=late).check()
    with pytest.raises(ValueError, match="week 2's"):
        league().inputs(now=NOW, close=S.close_of(1), balance=False,
                        tag_chain=replace(line_chain(), week_info=(2, [S.day(2, k) for k in range(7)])))


def test_marginal_value_refuses_half_a_chain_and_an_unanchored_tag():
    inp = inputs()
    with pytest.raises(ValueError, match="go together"):
        mv.build_context({}, {}, inp.world.nba_schedule, inp.world.schedule["weeks"], "this_week", 1,
                         tag_chain=line_chain())
    ctx = av._mv_ctx(inp, inp.weeks(), 8, SEED)
    ctx.tag_chain = line_chain()                               # FA O's anchor gone
    ctx._chain_idx, ctx._missed = None, {}
    with pytest.raises(ValueError, match="no anchor"):
        mv.tag_missed(ctx, ctx.player("FA O"))


def test_without_a_chain_the_draw_sites_are_unchanged():
    """No chain: _scores anchors at the fetch date (tag_anchor) exactly as
    before; marginal_value builds no chain."""
    inp = inputs(chain=False)
    assert inp.tag_chain is None and av.chain_kw(inp) == {}
    ctx = av._mv_ctx(inp, inp.weeks(), 8, SEED)
    assert ctx.tag_chain is None and ctx.baseline_anchor is None


# =============================================================================
# E. Real state (read-only)
# =============================================================================

REAL = needs_state("data/LINEUPS.xlsx", "data/PLAYERLOG.xlsx", "data/PLAYERLIST.xlsx", "config/RECORDS.json",
                   "data/IL_SLOTS.json", "output/tag_records.jsonl",
                   why="advice's chain against the season pass's on the real state")


@pytest.fixture(scope="module")
def real():
    from datetime import date
    from modules import roster_plan, tag_records
    from modules.data_loader import load_all_data
    from modules.projections import load_all_team_projections
    data = load_all_data(ROOT, current_week=None)
    row = tag_records.latest(ROOT)
    tags = tag_records.as_tags(row)
    tps = load_all_team_projections(data)
    run = roster_plan.for_run(data, tps, tags)
    return data, tags, tps, run, date.fromisoformat(row["league_day"])


@REAL
@pytest.mark.slow
def test_real_advices_chain_is_the_one_run_season_builds(real, monkeypatch):
    from modules import advice_live as al, season_sim as ss, title_odds_run as tor
    data, tags, tps, run, fetch = real
    chain, meta = al.line_chain(ROOT, data, tps, run, tags, fetch)
    if chain is None:
        pytest.skip(f"no chain today: {meta['note']}")
    if meta["fetch_anchored"]:
        pytest.skip(f"the line's record lags the tags ({meta['fetch_anchored']}): the pass would refuse")
    seen = []
    real_tc = ss._tag_chain

    def spy(*a, **k):
        out = real_tc(*a, **k)
        seen.append(out)
        return out
    monkeypatch.setattr(ss, "_tag_chain", spy)
    class Enough(Exception):
        pass

    def stop(*a, **k):
        raise Enough()
    monkeypatch.setattr(ss, "week_score_matrices", stop)
    with pytest.raises(Enough):
        tor.run_pass(data, seed=1, sims=8, statuses=tags, through="regular", tag_anchors=tor.line_anchors(ROOT))
    pc, pa = seen[0]
    assert dict(chain.anchors) == dict(pc.anchors) == dict(pa)
    assert (chain.week_info, chain.as_of, chain.observed) == (pc.week_info, pc.as_of, pc.observed)


@REAL
@pytest.mark.slow
def test_real_a_tag_the_lines_record_lacks_is_anchored_at_the_fetch_date(real, monkeypatch):
    from modules import advice_live as al, title_odds_run as tor
    data, tags, tps, run, fetch = real
    chain, meta = al.line_chain(ROOT, data, tps, run, tags, fetch)
    if chain is None or not chain.anchors:
        pytest.skip("no chain today")
    gone = sorted(chain.anchors)[0]
    read = tor.line_anchors(ROOT)
    monkeypatch.setattr(tor, "line_anchors", lambda base: (lambda w: {n: v for n, v in read(w).items() if n != gone}))
    chain2, meta2 = al.line_chain(ROOT, data, tps, run, tags, fetch)
    assert meta2["fetch_anchored"] == [gone] and chain2.anchors[gone] == fetch
    assert {n: a for n, a in chain2.anchors.items() if n != gone} == \
        {n: a for n, a in chain.anchors.items() if n != gone}
