"""RR1 (claude/HANDOFF_RR1_RETURN_RAMP_2026-12-21.md): the return ramp. A synthetic league (made-up names): the
rule's dates and factors, the b2b chance, a stated minutes limit winning, apply "off" changing nothing, the config's
keys required."""
from __future__ import annotations

import copy
from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from modules import data_loader as dl
from modules import projections as pj
from modules import return_ramp as rr
from modules import simulator_betting as sb
from modules.data_loader import _LEAGUE_CONFIG

D = date.fromisoformat
P, Q = "Marcus Webb", "Tyler Stone"
# team AAA: every other day from 11-01, plus a back-to-back on 12-06/12-07 and 12-20/12-21 (16 days after 12-05)
AAA = sorted({D("2026-11-01") + timedelta(days=2 * i) for i in range(40)} | {D("2026-12-06"), D("2026-12-20")})


def C(apply="on"):
    c = copy.deepcopy(_LEAGUE_CONFIG)
    c["return_ramp"]["apply"] = apply
    return c


def cfg(apply="on"):
    return rr.config(C(apply))


def test_the_config_is_required_and_ships_on():
    assert rr.config()["apply"] == "on"                                       # Nick 12-21: on from the 12-22 deploy
    for k in rr.REQUIRED:
        c = C()
        del c["return_ramp"][k]
        with pytest.raises(rr.RampConfigError, match=k):
            rr.config(c)
    for k in rr.BUCKET_KEYS:
        c = C()
        del c["return_ramp"]["buckets"][1][k]
        with pytest.raises(rr.RampConfigError, match=k):
            rr.config(c)
    bad = [("apply", "yes"), ("min_days", 0), ("b2b_base_rate", 1.0), ("games", 2.5)]
    for k, v in bad:
        c = C()
        c["return_ramp"][k] = v
        with pytest.raises(rr.RampConfigError):
            rr.config(c)
    for b, v in (("factors", [0.8, 0.9, 1.01, 1.0, 1.0]), ("factors", [0.8, 0.9]), ("b2b_rate", -0.1), ("from_days", 13)):
        c = C()
        c["return_ramp"]["buckets"][0][b] = v
        with pytest.raises(rr.RampConfigError):
            rr.config(c)


def test_factors_never_above_one():
    for b in rr.config()["buckets"]:
        assert all(0 < f <= 1.0 for f in b["factors"])


def test_the_b2b_chance():
    assert rr.b2b_chance(0.111, 0.111) == 0.0 and rr.b2b_chance(0.05, 0.111) == 0.0
    assert rr.b2b_chance(0.337, 0.111) == pytest.approx((0.337 - 0.111) / 0.889)
    # his own chance m and q together: the bucket's rate when m is the league's normal one
    q = rr.b2b_chance(0.22, 0.111)
    assert 1 - (1 - 0.111) * (1 - q) == pytest.approx(0.22)


def test_a_30_day_absence_ramps_g1_to_g5_and_its_b2b_nights():
    c = cfg()
    b = rr.bucket_for(30, c)
    assert b["from_days"] == 21
    r = rr.ramp_of(P, D("2026-11-05"), D("2026-12-05"), AAA, c, "entry")
    assert r.days_out == 30
    games = [d for d in AAA if d >= D("2026-12-05")][:5]
    assert games[:3] == [D("2026-12-05"), D("2026-12-06"), D("2026-12-07")]
    assert r.factors == {d: f for d, f in zip(games, b["factors"]) if f != 1.0}
    q = rr.b2b_chance(b["b2b_rate"], c["b2b_base_rate"])
    # 12-06 (the day after the return game) and 12-07? 12-07's day before (12-06) is a game: a second night.
    # 12-21 is 16 days after: outside b2b_days (14).
    assert r.b2b == {D("2026-12-06"): q, D("2026-12-07"): q}
    assert D("2026-12-05") not in r.b2b                     # the return game itself is never one


def test_a_10_day_absence_has_no_ramp():
    c = cfg()
    assert rr.bucket_for(10, c) is None and rr.bucket_for(13, c) is None
    assert rr.ramp_of(P, D("2026-11-25"), D("2026-12-05"), AAA, c, "entry") is None


def test_which_return_plans_picks():
    c = cfg()
    played = {P: [D("2026-11-01"), D("2026-11-03"), D("2026-11-05")],          # out since 11-05, entry back 12-05
              Q: [D("2026-11-01"), D("2026-11-03"), D("2026-11-29"), D("2026-12-01")]}   # already back 11-29
    entries = [{"player_name": P, "return_date": "2026-12-05"}, {"player_name": "Dana Cole", "return_date": "2026-12-05"}]
    team_of = {P: "AAA", Q: "AAA", "Dana Cole": "AAA", "Jordan Park": "AAA"}
    out = rr.plans(entries, played, team_of, {"AAA": AAA}, c)
    assert set(out) == {P, Q}                         # Dana: nothing known of her games; Jordan: no return
    assert (out[P].source, out[P].last_played, out[P].return_game, out[P].days_out) == ("entry", D("2026-11-05"), D("2026-12-05"), 30)
    assert (out[Q].source, out[Q].last_played, out[Q].return_game) == ("logs", D("2026-11-03"), D("2026-11-29"))
    # no game played this season: his team's first game stands in for his last one
    out = rr.plans(entries[:1], {P: []}, {P: "AAA"}, {"AAA": AAA}, c)
    assert out[P].last_played == AAA[0] and out[P].days_out == 34
    # an entry return close to his last game (a ruling, not an absence) leaves an earlier logged return in charge
    played = {P: [D("2026-11-01"), D("2026-11-25"), D("2026-11-27")]}
    out = rr.plans([{"player_name": P, "return_date": "2026-12-01"}], played, {P: "AAA"}, {"AAA": AAA}, c)
    assert out[P].source == "logs" and out[P].return_game == D("2026-11-25")
    assert rr.plans(entries, {P: played[P]}, team_of, {"AAA": AAA}, cfg("off")) == {}


def test_the_note():
    r = rr.Ramp(P, D("2026-11-04"), D("2026-12-26"), 52, "entry", {D("2026-12-26"): 0.8, D("2026-12-27"): 0.9})
    assert rr.note(r) == "Back from 7 weeks out: projected limited for his first 2 games"
    r = rr.Ramp(P, r.last_played, r.return_game, 23, "entry", r.factors)
    assert rr.note(r) == "Back from 23 days out: projected limited for his first 2 games"


def _data(minutes=()):
    return SimpleNamespace(playerlist=pd.DataFrame([{"player_name": n, "player_position(s)": "C", "player_nba_team": "AAA",
                                                     "projectedFPPG": 40.0, "player_proj_GP": 60, "player_total_proj_FP": 2400.0}
                                                    for n in (P, Q)]),
                           injury_overrides={"players": [{"player_name": P, "return_date": "2026-12-05"}], "minutes": list(minutes)},
                           get_player_injury_weeks=lambda n: [], get_player_return_info=lambda n: {},
                           get_player_out_from=lambda n: None, base_path=".")


@pytest.fixture
def world(monkeypatch):
    from modules import player_actuals as pa
    blob = {"players": {"1": {"name": P, "days": {"2026-11-01": [30.0, 1], "2026-11-03": [31.0, 1], "2026-11-05": [5.0, 1],
                                                    "2026-11-07": [0.0, 0]}},
                        "2": {"name": Q, "days": {d.isoformat(): [30.0, 1] for d in AAA if d < D("2026-12-21")}}}}
    monkeypatch.setattr(pa, "load", lambda base=".", required=True: blob)
    monkeypatch.setattr(sb, "team_season_dates", lambda d: {"AAA": AAA})


def test_apply_off_is_bit_for_bit(world, monkeypatch):
    monkeypatch.setattr(dl, "_LEAGUE_CONFIG", C("off"))
    got = pj.load_player_projections(_data())
    for n in (P, Q):
        assert got[n].ramp is None and got[n].minutes_factors is None
        for d in AAA:
            assert pj.game_fp_params(got[n], game_date=d) == (40.0, 40.0 * pj.DEFAULT_PLAYER_VARIANCE)


def test_apply_on_scales_the_first_games_and_a_stated_limit_wins(world, monkeypatch):
    c = C("on")
    c["minutes_limits"]["apply"] = "on"
    monkeypatch.setattr(dl, "_LEAGUE_CONFIG", c)
    lim = {"player_name": P, "nba_team": "AAA", "limit": 17, "from": "2026-12-05", "games": 1, "until": None, "usual": 34.0}
    for minutes, g1 in (((), None), ((lim,), 0.5)):
        got = pj.load_player_projections(_data(minutes))
        p, q = got[P], got[Q]
        f = rr.bucket_for(30, rr.config(c))["factors"]
        games = [d for d in AAA if d >= D("2026-12-05")][:6]
        full = (40.0, 40.0 * pj.DEFAULT_PLAYER_VARIANCE)
        want = [g1 if g1 is not None else f[0]] + f[1:]
        for d, k in zip(games, want):
            assert pj.game_fp_params(p, game_date=d) == pytest.approx((full[0] * k, full[1] * k))
        assert pj.game_fp_params(p, game_date=games[5]) == full            # the sixth game: over
        assert pj.game_fp_params(p) == full and p.effective_fppg == 40.0    # season-long numbers aren't ramped
        assert q.ramp is None and q.minutes_factors is None                  # never out 14+ days


def test_the_b2b_chance_in_the_sim_ors_with_rest_entries():
    n = 40000
    draws = sb.KeyedDraws(7, n)
    night, other = D("2026-12-06"), D("2026-12-09")
    q = 0.25
    base = sb.TagBlock([], np.zeros(n, dtype=int))
    assert base.rest_missed(night) is None                                   # no ramp: as before
    ramp = base._replace(ramp_draw=(draws, P, {night: q}))
    m = ramp.rest_missed(night)
    assert abs(m.mean() - q) < 0.01 and ramp.rest_missed(other) is None
    certain = ramp._replace(rest=frozenset({night}))
    assert certain.rest_missed(night).all()                                  # a b2b rest entry's sit stays certain
    one_in = ramp._replace(rest_draw=(draws, P, 0.25))
    both = one_in.rest_missed(night)
    assert abs(both.mean() - (1 - 0.75 * 0.75)) < 0.01                       # OR'd: never below either
    assert (both >= m).all()


def test_tag_blocks_gives_a_ramped_player_his_nights():
    n = 20000
    draws = sb.KeyedDraws(3, n)
    night = D("2026-12-06")
    p = SimpleNamespace(nba_team="AAA", ramp=rr.Ramp(P, D("2026-11-05"), D("2026-12-05"), 30, "entry", {}, {night: 0.3}))
    other = SimpleNamespace(nba_team="AAA", ramp=None)
    teams = {"Marcus": SimpleNamespace(players={P: p, Q: other})}
    blocks = sb.tag_blocks(None, teams, None, draws)
    assert set(blocks) == {P}
    entry = (P, 40.0, 10.0, "C", None, frozenset({"C"}), 40.0, True, P)
    avail = sb.entry_available(n, entry, night, None, blocks[P], None)
    assert abs((~avail).mean() - 0.3) < 0.01
    assert sb.entry_available(n, entry, D("2026-12-09"), None, blocks[P], None).all()
    p.ramp = None
    assert sb.tag_blocks(None, teams, None, draws) == {}                     # nothing ramped: nothing at all


def _ramp():
    return rr.Ramp(P, D("2026-11-05"), D("2026-12-05"), 30, "entry",
                   {D("2026-12-05"): 0.79, D("2026-12-06"): 0.86}, {D("2026-12-06"): 0.12})


def test_the_status_line_says_it_once_while_it_has_games_to_come():
    from modules.hub_state import Availability
    weeks = {1: (D("2026-11-30"), D("2026-12-06")), 2: (D("2026-12-07"), D("2026-12-13"))}
    info = {P: {"nba_team": "AAA"}, Q: {"nba_team": "AAA"}}
    for today, want in ((D("2026-12-01"), 1), (D("2026-12-07"), 0)):
        av = Availability({"Marcus": [P, Q]}, {}, {}, {"players": []}, 1, info, {"AAA": AAA}, weeks, today,
                          ramps={P: _ramp()})
        notes = [c["text"] for c in av.decided_chips(P) if "Back from" in c["text"]]
        assert notes == ["Back from 4 weeks out: projected limited for his first 2 games"] * want
        assert av.decided_chips(Q) == []
        assert av.with_rosters({"Marcus": [P]}, {}, {}).ramps is av.ramps
    off = Availability({"Marcus": [P]}, {}, {}, {"players": []}, 1, info, {"AAA": AAA}, weeks, D("2026-12-01"))
    assert off.decided_chips(P) == []                                        # apply "off": no ramps, nothing said


def test_the_gm_pricing_says_it_once():
    from modules import gm_price as gp
    p = SimpleNamespace(player_name=P, ramp=_ramp())
    inputs = SimpleNamespace(managers={"Marcus": SimpleNamespace(active=(P, Q), il=(P,))},
                             projections={P: p, Q: SimpleNamespace(player_name=Q, ramp=None)}, anchor=D("2026-12-01"))
    req = SimpleNamespace(steps=[SimpleNamespace(kind="move", add=P), SimpleNamespace(kind="hold", add=None)])
    assert gp.ramp_notes(inputs, "Marcus", req) == [f"{P}: back from 4 weeks out: projected limited for his first 2 games."]
    inputs.anchor = D("2026-12-10")
    assert gp.ramp_notes(inputs, "Marcus", req) == []                        # its games are behind us


def test_a_ramp_reaches_the_lines_fingerprint():
    """12-22: the first cloud run with a live ramp refused every line -- the ramp's {date: ...} keys reached
    json.dumps in week_state.projections_fingerprint. Dates as keys are written out, and a changed ramp
    changes the fingerprint."""
    from dataclasses import dataclass
    from types import SimpleNamespace
    from typing import Optional
    from modules import week_state as ws

    @dataclass
    class P:
        ramp: Optional[object] = None
        minutes_factors: Optional[dict] = None

    def fp(ramp, factors=None):
        return ws.projections_fingerprint(
            {"Nick": SimpleNamespace(weekly_std_dev=1.0, players={"A": P(ramp, factors)})})
    r = _ramp()
    assert r.factors and all(isinstance(d, date) for d in r.factors)
    a = fp(r, dict(r.factors))
    assert a == fp(_ramp(), dict(_ramp().factors)) and a != fp(None)
    d0 = min(r.factors)
    assert a != fp(r, {**r.factors, d0: r.factors[d0] - 0.1})
