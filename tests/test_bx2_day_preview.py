"""BX2: a future night on the Box score, the day preview
(claude/HANDOFF_BX2_DAY_PREVIEW_2026-12-02.md). The swing on toy simulations
and on test_live_lines' made-up week; the preview on the made-up league
(tests/hub_v2_preview_fixture.py: the real Availability and range source);
the page on the synthetic hub."""

import inspect
import re
from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

import hub_v2_preview_fixture as PF
import test_hub_v2 as H

from modules import simulator_betting as sb
from modules.hub_v2 import preview_parts as pp, page_box as pbx, ranges, view, page, infotips
from modules.hub_v2.ranges import rng


class _Draws:
    """KeyedDraws' tie coin only (a_wins reads nothing else)."""

    def __init__(self, n, coin=0.9):
        self.n, self.coin = n, coin

    def uniforms(self, *_k):
        return np.full(self.n, self.coin)


# ---------------------------------------------------------------- the swing: the one definition

def test_a_wins_is_the_lines_own_win_rule():
    src = inspect.getsource(sb.line_from_scores)
    assert "a_wins(manager_a, manager_b, total_a, total_b, draws, week)" in src
    assert "tie & a_wins_tie" not in src                         # the rule lives in a_wins only
    a, b = np.array([3.0, 1.0, 2.0]), np.array([1.0, 3.0, 2.0])
    d = _Draws(3, coin=0.2)                                     # coin < .5: the sorted-first side wins a tie
    assert a_list(sb.a_wins("A", "B", a, b, d, 1)) == [True, False, True]
    assert a_list(sb.a_wins("B", "A", b, a, d, 1)) == [False, True, False]     # swapping flips nothing


def a_list(x):
    return [bool(v) for v in x]


def _toy(n=4000, seed=3):
    rs = np.random.default_rng(seed)
    nights = {date(2026, 12, 3 + k): rs.normal(100 + 20 * k, 10 + 15 * k, n).clip(0) for k in range(3)}
    other = rs.normal(380, 40, n)
    mine = sum(nights.values()) + rs.normal(0, 20, n)
    rem = {"A": {"score": mine}, "B": {"score": other}}
    return rem, nights


def test_on_a_toy_simulation_good_is_above_now_is_above_bad_and_the_counts_are_exact():
    rem, nights = _toy()
    n = len(rem["A"]["score"])
    sw = sb.night_swing("A", "B", rem, nights, _Draws(n), 5, {"A": 50.0, "B": 0.0})
    wins = (rem["A"]["score"] + 50.0) > rem["B"]["score"]
    k = int(round(n * sb.NIGHT_QUARTER))
    for d, x in sw.items():
        assert x["now"] == pytest.approx(100 * wins.mean())
        o = np.argsort(nights[d], kind="stable")
        assert x["bad"] == pytest.approx(100 * wins[o[:k]].mean())
        assert x["good"] == pytest.approx(100 * wins[o[n - k:]].mean())
        assert x["good"] >= x["now"] >= x["bad"]                  # the night adds to the total: it must hold
        assert x["gap"] == pytest.approx(x["good"] - x["bad"])
    # the widest night (the most spread) is the swing night
    assert sb.swing_night(sw) == max(sw, key=lambda d: sw[d]["gap"]) == date(2026, 12, 5)


def test_a_night_with_no_games_has_no_gap_and_a_bad_night_array_raises():
    rem, nights = _toy()
    n = len(rem["A"]["score"])
    flat = {date(2026, 12, 9): np.zeros(n)}
    sw = sb.night_swing("A", "B", rem, flat, _Draws(n), 5, {"A": 0, "B": 0})
    x = sw[date(2026, 12, 9)]
    assert x["bad"] == x["now"] == x["good"] and x["gap"] == 0
    assert sb.swing_night(sw) is None
    with pytest.raises(ValueError):
        sb.night_swing("A", "B", rem, {date(2026, 12, 9): np.zeros(n - 1)}, _Draws(n), 5, {"A": 0, "B": 0})


def test_the_swing_night_is_the_earliest_on_a_tie():
    sw = {date(2026, 12, 4): {"gap": 5.0}, date(2026, 12, 3): {"gap": 5.0}, date(2026, 12, 5): {"gap": 1.0}}
    assert sb.swing_night(sw) == date(2026, 12, 3)


@pytest.fixture(scope="module")
def remainder():
    import test_live_lines as LL
    from modules import week_state as ws
    data, week = LL._data(through=LL.D[2])
    teams = LL._teams()
    st = ws.week_state(data, 2, LL.D[2], teams)
    r0 = sb.simulate_week_remainder(data, teams, week, st, LL.SEED, LL.N)
    r1 = sb.simulate_week_remainder(data, teams, week, st, LL.SEED, LL.N, keep_nights=True)
    return r0, r1, st


def test_the_nights_kept_change_no_line_and_add_up_to_the_days_means(remainder):
    r0, r1, st = remainder
    assert r0.day_scores is None and r1.day_scores
    for a, b in zip(r0.lines, r1.lines):
        assert a == b                                           # draw for draw
    for m, days in r1.day_scores.items():
        for d, arr in days.items():
            assert float(arr.mean()) == pytest.approx(r1.day_means[m][d])
            assert d >= st.as_of


def test_the_payloads_swing_is_the_lines_own_run(remainder):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("refresh_lines_bx2",
                                                  Path(__file__).resolve().parents[1] / "scripts" / "refresh_lines.py")
    rl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rl)
    _r0, r1, st = remainder
    for ln in r1.lines:
        sw = rl.swing_payload(r1, st, ln.manager_a, ln.manager_b)
        assert sw["quarter"] == 25
        assert set(sw["a"]) == set(sw["b"]) == {d.isoformat() for d in st.remaining}
        for iso, (bad, now, good) in sw["a"].items():
            assert now == round(ln.win_prob_a, 2) and good >= bad
        for iso, (bad, now, good) in sw["b"].items():
            assert now == round(ln.win_prob_b, 2)
        assert sw["night_a"] is None or sw["night_a"] in sw["a"]
    # the live line carries it; the closing line (compute without swing) never does
    src = inspect.getsource(rl.price)
    assert "compute(p, sims, extra, swing=True)" in src
    from modules import closing_line
    assert "swing" not in inspect.getsource(closing_line)


# ---------------------------------------------------------------- the preview: one definition each

@pytest.fixture(scope="module")
def P():
    return PF.inputs()


def _nights():
    return [d for w in (9, 10, 11) for d in PF.wk_dates()[w] if d >= PF.TODAY]


def test_the_slot_order_is_the_leagues_and_the_seating_is_the_fills(P):
    from modules import lineup_fill
    assert sorted(pp.SLOT_ORDER) == sorted(s for s, _e in lineup_fill.SEATS)
    assert "PG SG G SF PF F C C UTIL UTIL" in inspect.getsource(sb.simulate_week_matrix)
    I, av = P
    for m in PF.BF.MGRS:
        for d in _nights():
            x = I.src.day(m, d)
            seat = ranges.fill_slots(av, list(x.sure) + list(x.maybe))
            assert sorted(n for _s, n in seat if n) == sorted(x.started), (m, d)


def test_a_lineups_total_is_the_comparisons_points_and_starts_and_seats_are_team_schedules(P):
    I, av = P
    for (a, b) in [("Marcus", "Tyler"), ("Dana", "Jordan")]:
        for d in _nights():
            v = pp.night(I, "w9-0", a, b, d, priced=True)
            cmp = {r["key"]: r for r in v["cmp"]}
            for side, m in (("a", a), ("b", b)):
                lu = v["lineups"][m]
                assert lu["total"] == cmp["fpts"][side]
                t = I.src.team(m, [d]).texts()                # Team > Schedule's own strings
                assert cmp["starts"][side] == t["starts"] and cmp["empty"][side] == t["empty"]
                assert cmp["over"][side] == t["idle"]
                starters = [r for r in lu["rows"] if not r.get("empty")]
                assert len(starters) == I.src.day(m, d).starts[1] and len(lu["rows"]) == ranges.SEATS
                assert [r["slot"] for r in lu["rows"]] == list(pp.SLOT_ORDER)
                hi = sum(float(r["proj"]) for r in starters)
                assert f"{hi:,.1f}" == lu["total"].split("–")[-1]


def test_each_players_projection_is_the_one_the_hub_shows(P):
    I, av = P
    v = pp.night(I, "w9-0", "Marcus", "Tyler", PF.TODAY, priced=True)
    for m, lu in v["lineups"].items():
        for r in lu["rows"] + lu["bench"]:
            if not r.get("empty"):
                assert r["proj"] == f"{float(av.info[r['name']]['proj_fppg']):.1f}"   # Team > Roster's Proj format
    assert 'f"{float(row.get(\'projectedFPPG\') or 0):.1f}"' in inspect.getsource(__import__("modules.hub_state",
                                                                                         fromlist=["x"]))


def _watch_all(I, kind):
    out = []
    for (a, b) in [("Marcus", "Tyler"), ("Dana", "Jordan")]:
        for d in _nights():
            for w in pp.watch(I, a, b, d):
                if w["kind"] == kind:
                    out.append((d, w))
    return out


def test_q_fires_on_his_next_game_only_with_who_moves_in(P):
    I, av = P
    hits = _watch_all(I, "q")
    assert [w["name"] for _d, w in hits] == [PF.Q_PLAYER]
    assert hits[0][0] == av.next_game(PF.Q_PLAYER)
    assert hits[0][1]["sub"].startswith("If he sits, ")
    # and the lineup carries his Q chip that night only
    for d in _nights():
        lu = pp.lineup(I, "Marcus", d)
        chip = [r["name"] for r in lu["rows"] if any(c["t"] == "Q" for c in r.get("chips") or [])]
        assert chip == ([PF.Q_PLAYER] if d == av.next_game(PF.Q_PLAYER) else [])


def test_d_fires_on_his_next_game_only_and_he_is_not_in_the_lineup(P):
    I, av = P
    hits = _watch_all(I, "d")
    assert [(d, w["name"]) for d, w in hits] == [(av.next_game(PF.D_PLAYER), PF.D_PLAYER)]
    d = hits[0][0]
    assert PF.D_PLAYER not in [r.get("name") for r in pp.lineup(I, "Tyler", d)["rows"]]


def test_rest_risk_fires_on_second_nights_only_for_an_entry_or_a_flag(P):
    from modules import absence
    I, av = P
    hits = _watch_all(I, "rest")
    names = {w["name"] for _d, w in hits}
    assert names == {PF.REST_ENTRY, PF.REST_FLAG}
    for d, w in hits:
        team = av.info[w["name"]]["nba_team"]
        assert d in absence.b2b_second_nights(av.team_dates[team])
    entry = [(d, w) for d, w in hits if w["name"] == PF.REST_ENTRY]
    assert entry and all("rests tonight" in w["text"] for _d, w in entry)
    flag = [(d, w) for d, w in hits if w["name"] == PF.REST_FLAG]
    assert flag and all(w["sub"] == "He sat 3 of his 4 second nights this season." for _d, w in flag)
    # every second night of his team's in the window fires (none missed)
    team = av.info[PF.REST_FLAG]["nba_team"]
    want = [d for d in _nights() if d in absence.b2b_second_nights(av.team_dates[team])]
    assert sorted(d for d, _w in flag) == want
    # without the flag, nothing
    I2 = pp.Inputs(**{**I.__dict__, "rest_counts": {}})
    assert {w["name"] for _d, w in _watch_all(I2, "rest")} == {PF.REST_ENTRY}


def test_empty_overflow_and_late_fire_only_when_they_apply(P):
    I, av = P
    for (a, b) in [("Marcus", "Tyler"), ("Dana", "Jordan")]:
        for d in _nights():
            ws = pp.watch(I, a, b, d)
            for m in (a, b):
                x = I.src.day(m, d)
                e = [w for w in ws if w["kind"] == "empty" and w["m"] == m]
                assert bool(e) == (x.nba > 0 and x.empty[0] > 0)
                o = [w["name"] for w in ws if w["kind"] == "over" and w["m"] == m]
                assert sorted(o) == sorted(x.sitting)
            late = [w for w in ws if w["kind"] == "late"]
            players = [n for m in (a, b) for n in list(I.src.day(m, d).sure) + list(I.src.day(m, d).maybe)
                       if (pp.game_of(I, av.info[n]["nba_team"], d) or {}).get("late")]
            assert bool(late) == bool(players)
            if late:
                assert f": {len(players)} player" in late[0]["text"]
    I2 = pp.Inputs(**{**I.__dict__, "late": pp.late_tip({"preview": {"late_tip": "23:59"}})})
    assert not _watch_all(I2, "late")


def test_the_empty_seat_links_to_advice_for_the_viewer_only(P):
    I, av = P
    w = next(w for _d, w in _watch_all(I, "empty"))
    assert w["link"]["href"] == f"#/market/advice/{w['m']}"
    h = pbx._watch([w], {})
    assert f'<span class="v2-vu-v" data-m="{w["m"]}">' in h          # shown only once he's picked himself


def test_the_late_tip_is_required():
    with pytest.raises(pp.PreviewError):
        pp.late_tip({})
    with pytest.raises(pp.PreviewError):
        pp.late_tip({"preview": {"late_tip": "7pm"}})
    import json
    from pathlib import Path
    cfg = json.loads((Path(__file__).resolve().parents[1] / "config" / "league_config.json").read_text(encoding="utf-8"))
    assert pp.late_tip(cfg["hub"]).strftime("%H:%M") == "19:00"


# ---------------------------------------------------------------- the swing card

def test_the_swing_card_this_week_from_the_line_and_absent_otherwise(P):
    I, av = P
    v = pp.night(I, "w9-0", "Marcus", "Tyler", PF.TODAY, priced=True)
    sw = v["swing"]
    assert not sw["absent"] and sw["now"] == "64.0%" and (sw["bad"], sw["good"]) == ("60.0%", "68.0%")
    last = PF.wk_dates()[9][-1]
    assert pp.night(I, "w9-0", "Marcus", "Tyler", last, priced=True)["swing"]["tag"]
    assert not sw["tag"]
    # the team on the right reads its own side
    assert pp.swing(I, "Tyler", PF.TODAY)["now"] == "36.0%"
    # a future week: the absent card
    fut = pp.night(I, "w10-0", "Marcus", "Dana", PF.wk_dates()[10][0], priced=False)
    assert fut["swing"] == {"absent": pp.SWING_ABSENT}
    # no swing on the line (an older line): absent
    I2, _ = PF.inputs(with_line=False)
    assert pp.night(I2, "w9-0", "Marcus", "Tyler", PF.TODAY, priced=True)["swing"] == {"absent": pp.SWING_ABSENT}
    h = pbx._swing({"absent": pp.SWING_ABSENT}, {}, _Ids())
    assert "Shows when the week" in h


class _Ids:
    n = 0

    def next(self, p):
        self.n += 1
        return f"{p}t{self.n}"


# ---------------------------------------------------------------- the page

@pytest.fixture(scope="module")
def syn():
    p = H.synth_payload()
    vm = view.build(p, mode="preview", now=H.GEN + timedelta(hours=2))
    return p, vm, page.render(vm)


def _templates(h):
    return dict(re.findall(r'<template id="(v2-bx-t\d+)">(.*?)</template>', h, re.S))


def test_future_days_are_tappable_dashed_and_today_has_the_dot(syn):
    p, vm, h = syn
    T = _templates(h)
    ref = re.search(r'data-route="matchups/w9-0".*?class="v2-bx" data-part=\'&quot;(v2-bx-t\d+)&quot;\'', h, re.S).group(1)
    fr = T[ref]
    fut = re.findall(r"data-bx-day=\"([\d-]+)\" data-part='&quot;(v2-bx-t\d+)&quot;' data-fut( data-now)?", fr)
    assert [d for d, _r, _n in fut] == ["2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06"]
    assert [d for d, _r, n in fut if n] == ["2026-12-03"]              # today only
    for d, r, _n in fut:
        part = T[r]
        assert f'data-bx-view="{d}" data-bx-pv="1"' in part and '<span class="v2-pv-pill">projected</span>' in part
        for title in ("How this night changes the week", "Team comparison", "What to watch", "Lineups"):
            assert f">{title}</h2>" in part, title
        assert "Projected tonight" in part
    css = pbx.PV_CSS
    assert "[data-fut]{border-style:dashed" in css and "[data-now]::after" in css
    assert "data-fut" not in pbx.CSS and "<style>" + pbx.PV_CSS.strip() + "</style>" in fr   # in the frame, not the first load


def test_upcoming_weeks_have_their_matchups_and_pages(syn):
    p, vm, h = syn
    T = _templates(h)
    for w, pairs in ((10, PF.UPCOMING[0][2]), (11, PF.UPCOMING[1][2])):
        ref = re.search(rf"data-mw=\"{w}\"[^>]*data-mw-st=\"upcoming\"[^>]*data-part='&quot;(v2-bx-t\d+)&quot;'", h).group(1)
        part = T[ref]
        assert 'data-section="upcoming"' in part and part.count('data-upcoming="') == len(pairs)
        for i in range(len(pairs)):
            scr = re.search(rf'data-route="matchups/w{w}-{i}".*?</section>', part, re.S).group(0)
            assert 'data-pane-of="box">' in scr and 'data-pane-of="box" hidden' not in scr    # its only pane, shown
            fref = re.search(r"class=\"v2-bx\" data-part='&quot;(v2-bx-t\d+)&quot;'", scr).group(1)
            fr = T[fref]
            assert len(re.findall(r" data-fut", fr)) == 7 and 'data-bx-pv="week"' in fr
    js = page.script()
    assert "matchups/w" in js                                             # BX1's routes carry them


def test_the_previews_text_and_css_pass_the_audits(syn):
    p, vm, h = syn
    for hex_ in re.findall(r"#[0-9a-fA-F]{3,8}\b", pbx.CSS + pbx.PV_CSS):
        raise AssertionError(f"a raw colour in the box CSS: {hex_}")
    for k in ("bx_pv_fpts", "bx_pv_starts", "bx_pv_pps", "bx_pv_empty", "bx_pv_over", "bx_swing"):
        assert k in infotips.TIPS
    T = _templates(h)
    pv = [x for x in T.values() if 'data-bx-pv="1"' in x]
    assert len(pv) == 36
    txt = " ".join(re.sub(r"<[^>]+>", " ", x) for x in pv)
    assert not re.search(r"\b(champion|title)\b", txt, re.I)
    assert not re.search(r"\brule \d", txt, re.I)
    # tap classes: the day chips and the team switch are BX1's
    assert all('class="v2-fchip v2-bx-day"' in x or "data-bx-day" not in x for x in T.values())


def test_the_preview_fails_softly_and_says_so(tmp_path):
    from modules.hub_v2 import data as v2data
    p = H.synth_payload()
    box = p["v2"]["box"]
    said = []
    v2data.preview_soft(box, {"data": None, "week": 9, "today": PF.TODAY, "src": object(), "team_of": PF.BF.TEAMS,
                              "tz": PF.TZ}, None, {}, echo=said.append)
    assert box["preview_error"] and said[0].startswith("DAY PREVIEW FAILED")
    assert not any(mp.get("future") for mp in box["views"].values())
    assert not any(c.get("fut") for mp in box["views"].values() for c in mp["chips"])
    assert [w["state"] for w in box["weeks"]] == ["this week", "final", "final"]
    assert any(x.startswith("The day preview couldn't update:") for x in v2data.soft_notes(p))
    assert ("box", "future") in v2data.SIDE_KEYS


def test_the_first_load_grows_by_the_pickers_options_only(syn):
    p, vm, h = syn
    pk = re.search(r'<div class="v2-mw".*?data-mw-past hidden></div>', h, re.S).group(0)
    up = re.findall(r'<a class="v2-mw-opt[^>]*data-mw-st="upcoming"[^>]*>.*?</a>', pk)
    assert len(up) == 2 and sum(len(x) for x in up) < 700
