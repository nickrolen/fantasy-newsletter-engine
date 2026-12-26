"""PC1: the player card redesigned (claude/HANDOFF_PC1_PLAYER_CARD_2026-12-02.md):
the hero band in the fantasy team's colour, the OVR / POT / DUR tiles, the
tabs (NB2: Stats, Schedule, Career, Keeper), the Schedule tab's fit for
each team, the Keeper tab's race and "keepers like him", and the cut-out
headshots. Synthetic only: the made-up league of tests/test_hub_v2.py and
tests/hub_5d2_world.py; every headshot is a figure drawn in the test."""

import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

import league_state                                    # noqa: F401
import test_hub_v2 as H
import hub_5d2_world as W
import hub_v2_pcard_fixture as CF
from test_hub_v2_players import synth_cards

from modules.hub_v2 import (card as C, page, page_players as PP, pcard, publish as v2pub, ranges, tokens,
                            data as v2data, infotips)
from modules import headshots as hs, headshot_cutouts as hc

ROOT = H.ROOT
DASH = "\u2014"


@pytest.fixture(scope="module")
def syn():
    p = H.synth_payload()
    return p, synth_cards(p)


@pytest.fixture(scope="module")
def world():
    w = W.world(today=CF.DAY)
    return w


def _rows(p):
    return p["v2"]["players"]["rows"]


def _html(p, cards):
    return v2pub.card_html_all(p, cards)


# =============================================================================
# the hero and the tiles
# =============================================================================

def test_the_band_takes_the_fantasy_teams_colour_and_free_agents_grey(syn):
    p, cards = syn
    hh = _html(p, cards)
    slots = {m: p["v2"]["teams"][m]["slot"] for m in H.MGRS}
    for z in _rows(p):
        h = hh[z["key"]]
        if z["kind"] == "rostered":
            assert f'<section class="pc-hero" data-band="{slots[z["m"]]}">' in h
            assert f'class="v2-cardwrap pc lh-t-{slots[z["m"]]}"' in h
            assert f'<a class="pc-tchip v2-tap" href="#/teams/{z["m"]}"' in h            # the team chip links
        else:
            assert '<section class="pc-hero" data-band="fa">' in h and 'class="v2-cardwrap pc"' in h
            assert '<span class="pc-tchip">Free agent</span>' in h
    css = v2pub.card_css(p)
    assert '.pc-hero[data-band="fa"]{background:radial-gradient(120% 90% at 85% 100%,var(--seq-3) 0,' in css


def _lum(hexs):
    c = [int(hexs.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _cr(a, b):
    a, b = _lum(a), _lum(b)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def test_white_text_passes_aa_on_every_band_colour():
    v = tokens.values()
    text = v["ink-on-dark"]
    for slot in ("blue", "orange", "teal", "plum"):
        for stop in (f"team-{slot}", f"team-{slot}-ink"):             # the gradient's two ends
            assert _cr(text, v[stop]) >= 4.5, (stop, _cr(text, v[stop]))
    for stop in ("seq-3", "dark-raised"):                              # the free agents' grey
        assert _cr(text, v[stop]) >= 4.5
    # the chips sit on a white pill in their own status colour (the design system's AA pairs)
    assert ".pc-hero .lh-status{background:var(--surface)" in PP.CARD_CSS
    for c in ("up", "status-q", "status-out", "status-il"):
        assert _cr(v[c], v["surface"]) >= 4.5, c


def test_the_hero_has_his_name_bio_chips_and_notes(syn):
    p, cards = syn
    views = C.views(p, cards)
    hh = _html(p, cards)
    for k, v in views.items():
        h = hh[k]
        hero = v["hero"]
        assert f'<h1 class="pc-name">{hero["name"]}</h1>' in h
        assert '<p class="pc-bio">' in h
        chips = re.search(r'<div class="pc-chips">(.*?)</div>', h).group(1)
        if hero["chips"]:
            assert all(c["text"] in chips for c in hero["chips"])
        else:
            assert '<span class="lh-status lh-status--ok">Healthy</span>' in chips
        for n in hero["notes"]:
            assert f'<p class="pc-note">{n}</p>' in h
        assert (hero.get("arch") is not None) == ('class="pc-arch"' in h)            # only when shown


def test_the_three_tiles_carry_the_rows_numbers_and_weekly_changes(syn):
    p, cards = syn
    hh = _html(p, cards)
    for z in _rows(p):
        h = hh[z["key"]]
        tiles = re.search(r'<div class="pc-tiles">(.*?)</div><div class="v2-pane-host', h).group(1)
        vals = re.findall(r'<span class="pc-tv">([^<]*)</span>', tiles)
        assert vals == [z["ovr"], z["pot"], z["dur"]], (z["name"], vals)
        for k in ("ovr_d", "pot_d", "dur_d"):
            d = z.get(k)
            if d:
                assert d["long"] in tiles
        assert tiles.count('class="lh-info"') >= 3                                    # each tile keeps its InfoTip
        assert ('<span class="v2-prov">Prov.</span>' in tiles) == bool(z.get("prov"))
        assert tiles.count('<div class="lh-kpi pc-tile">') == 3 and "pc-main" not in tiles   # R4a (A.4): one tile style


# =============================================================================
# the tabs
# =============================================================================

def test_four_tabs_in_order_and_stats_sections_in_order(syn):
    p, cards = syn
    for k, h in _html(p, cards).items():
        tabs = re.findall(r'<button type="button" role="tab" data-pane="([a-z]+)"', h)
        assert tabs == ["stats", "sched", "career", "keeper"]                         # NB2 (Nick, 12-25)
        assert re.findall(r'role="tab" data-pane="[a-z]+" aria-selected="[a-z]+">([A-Za-z]+)<', h) == \
            ["Stats", "Schedule", "Career", "Keeper"]
        panes = re.findall(r'data-pane-of="([a-z]+)"', h)
        assert panes == ["stats", "sched", "career", "keeper"]
        season = h[h.index('data-pane-of="stats"'):h.index('data-pane-of="sched"')]
        # PC2 (12-09, on purpose): the game log replaced "Last 5 games"
        order = [season.index(x) for x in ('class="lh-kpis"', ">Attributes<", ">Fantasy points by game<", "Game log</h2>")]
        assert order == sorted(order)
        assert "Keeper outlook" not in season                                         # it lives in Keeper now
    assert ".pc-tabs{position:sticky;top:0;" in PP.CARD_CSS
    # the panes are the seg's siblings (page.pick shows one): the four sit under one host
    assert 'class="v2-pane-host pc-panes"><div class="lh-seg pc-tabs" role="tablist" data-seg="card">' in h


def test_no_age_curve_is_left(syn):
    p, cards = syn
    for h in _html(p, cards).values():
        assert "The age curve" not in h and "age_curve" not in h and "NBA age curve expects" not in h
    assert not hasattr(C, "age_curve") and "age_curve" not in infotips.TIPS


def test_compare_is_a_link_in_the_band(syn):
    for k, h in _html(*syn).items():                                         # R4a: each card carries its own link
        assert f'href="#/players/compare/{k}">Compare&nbsp;&rsaquo;</a>' in h
    vm = {"age": "38 min ago"}
    s = PP.card_screen(vm)
    assert "card-cmp" not in s and "Updated" in s                          # R4a (rules A.5): the bar is back + updated
    js = page.PAGE_JS
    assert "if(ix.css&&!document.getElementById('v2-card-css'))" in js                # the CSS goes in once


# =============================================================================
# the Keeper tab
# =============================================================================

def test_the_keeper_race_is_the_ranks_own_order_and_the_rules_keeper_line(syn):
    p, cards = syn
    views = C.views(p, cards)
    for z in _rows(p):
        k = views[z["key"]]["keeper"]
        if z["kind"] != "rostered":
            assert k["race"] is None
            continue
        rb = p["rosters"][z["m"]]
        tv = p["v2"]["teams"][z["m"]]["roster"]
        order = [rb["players"][i] for i in rb["orders"]["keep"]]
        race = k["race"]
        assert race["spots"] == f"{tv['keep_line']} spots" and race["line"] == f"{tv['keep_line']} keeper spots"
        shown = order[:pcard.RACE_SHOW]
        assert [r["name"] for r in race["rows"]][:len(shown)] == [x["name"] for x in shown]
        assert [r["keep"] for r in race["rows"]][:len(shown)] == [x["keep"] for x in shown]
        me = [r for r in race["rows"] if r["me"]]
        assert len(me) == 1 and me[0]["name"] == z["name"]
        # the card's own rank line and the race agree (one source)
        assert z["keep_rank"] == f"#{int(me[0]['rank'].rstrip('.'))}"
        assert k["rank"].startswith(f"{z['keep_rank']} of ")


def test_the_race_line_says_inside_or_outside():
    rc = {"line": 5, "order": [{"name": f"P{i}", "card": f"p{i}", "keep": f"{90 - 8 * i}%", "w": f"{90 - 8 * i}%",
                                "rank": i + 1} for i in range(11)]}
    r = C.race_view(rc, "p2", "P2", "Glass Cannons")
    assert r["text"] == "He's 3rd: inside the 5." and r["title"] == "Glass Cannons' keeper race"
    assert [x["cut"] for x in r["rows"]].index(True) == 4                       # the line after the 5th
    assert r["more"] == "+3 more, 26% or less" and len(r["rows"]) == 8
    assert C.race_view(rc, "p4", "P4", "T")["text"] == "He's 5th: the last of the 5 spots."
    far = C.race_view(rc, "p9", "P9", "T")
    assert far["text"] == "He's 10th: 5 places outside the 5."
    assert len(far["rows"]) == 9 and far["rows"][-1]["me"] and far["more"] == "+2 more, 26% or less"
    rc6 = dict(rc, line=6)                                                       # the line is the rules', never 5
    assert C.race_view(rc6, "p5", "P5", "T")["spots"] == "6 spots"
    assert C.race_view(rc6, "p5", "P5", "Dunk Tank")["title"] == "Dunk Tank's keeper race"


def _row(key, name, age, ovr, pot, kind="rostered", keep="50%", team="Glass Cannons"):
    return {"key": key, "name": name, "m": "Marcus" if kind == "rostered" else "", "age": str(age), "ovr_k": ovr, "pot_k": pot, "ovr": str(ovr), "pot": str(pot),
            "kind": kind, "keep": keep if kind == "rostered" else DASH,
            "chip": {"team": team if kind == "rostered" else "Free agent", "slot": "blue" if kind == "rostered" else ""}}


def test_keepers_like_him_band_order_free_agents_last_and_links():
    rows = [_row("me", "Me", 23, 77, 79, keep="78%"), _row("a", "A", 24, 79, 82, keep="91%"),
            _row("b", "B", 22, 74, 80, kind="fa"), _row("c", "C", 23, 76, 77, keep="54%"),
            _row("d", "D", 24, 75, 78, keep="41%"), _row("e", "E", 23, 80, 70, keep="12%"),
            _row("far", "Far", 30, 77, 77, keep="99%"), _row("low", "Low", 23, 60, 70, keep="99%")]
    lk = pcard.likes(rows, "me")
    assert not lk["widened"] and (lk["lo_age"], lk["hi_age"], lk["lo_ovr"], lk["hi_ovr"]) == (22, 24, 74, 80)
    names = [z["name"] for z in lk["rows"]]
    assert "Far" not in names and "Low" not in names and len(names) == 5            # him + the 4 closest
    assert "E" not in names                                                          # 3 OVR away: the 5th closest
    assert names == ["A", "Me", "C", "D", "B"]                                       # by keep, free agents last
    v = C.likes_view(lk, "23")
    assert v["band"] == "age 22 to 24, OVR 74 to 80"
    assert [z["keep"] for z in v["rows"]] == ["91%", "78%", "54%", "41%", "\u2013"]
    assert v["rows"][1]["me"] and v["rows"][4]["team"] == "Free agent"
    assert all(z["href"] == f"#/players/{k}" for z, k in zip(v["rows"], ["a", "me", "c", "d", "b"]))
    assert v["text"].startswith("Young players near his level")
    assert C.likes_view(lk, "27")["text"].startswith("Players near his age and level")


def test_keepers_like_him_widens_once_then_hides():
    rows = [_row("me", "Me", 23, 77, 79), _row("a", "A", 25, 81, 82), _row("b", "B", 21, 73, 80)]
    lk = pcard.likes(rows, "me")
    assert lk["widened"] and C.likes_view(lk, "23")["band"] == "age 21 to 25, OVR 72 to 82 (widened)"
    assert pcard.likes(rows[:2], "me") is None                                      # still fewer than 2 others
    assert pcard.likes([dict(rows[0], ovr_k=None)] + rows[1:], "me") is None        # no OVR: hidden


def test_the_keeper_tab_renders_tile_race_and_likes(syn):
    p, cards = syn
    views = C.views(p, cards)
    hh = _html(p, cards)
    z = next(z for z in _rows(p) if z["kind"] == "rostered")
    h = hh[z["key"]]
    kp = h[h.index('data-pane-of="keeper"'):]
    # R4a (rules A.13): the ring is a number tile, the race line its sub-line
    keep = views[z["key"]]["keeper"]["keep"]
    assert "pc-ring" not in kp and re.search(rf'<div class="lh-kpi[^"]*">.*?>{re.escape(keep)}<', kp)
    assert "keeper race" in kp and 'class="pc-cut"' in kp or len(p["rosters"][z["m"]]["players"]) <= \
        int(p["v2"]["teams"][z["m"]]["roster"]["keep_line"])
    fa = hh[H.FA_KEY]
    kf = fa[fa.index('data-pane-of="keeper"'):]
    assert "keeper race" not in kf and "Free agents have no keep chance." in kf and "pc-ring" not in kf


# =============================================================================
# the Schedule tab
# =============================================================================

def _sched(world):
    p = {"v2": {"players": {"rows": []}}}
    src = world["src"]
    join = world["wk_dates"][world["week"] + 1][0]
    ents = []
    for m in W.MGRS:
        for n in world["rosters"][m][:4] + world["rosters"][m][-1:]:
            ents.append({"key": n, "name": n, "kind": "rostered", "m": m, "nba": world["info"][n]["nba_team"]})
    for n in world["fa"][:6]:
        ents.append({"key": n, "name": n, "kind": "fa", "m": "", "nba": world["info"][n]["nba_team"]})
    opp = CF.opponents(world["team_dates"])
    return pcard.schedule(src, world["fa_av"], ents, W.MGRS, CF.DAY, join, opp), ents, join, opp


def test_his_games_are_the_nba_schedules(world):
    out, ents, join, opp = _sched(world)
    src = world["src"]
    weeks = pcard.card_weeks(src.week, src.wk_dates)
    assert weeks == [7, 8, 9]
    for e in ents:
        td = set(world["team_dates"][e["nba"]])
        days = [x for wk in out[e["key"]]["weeks"] for x in wk["days"]]
        assert [x[0] for x in days] == [d.isoformat() for w in weeks for d in src.wk_dates[w]]
        for iso, o, b2b in days:
            d = date.fromisoformat(iso)
            assert bool(o) == (d in td), (e["name"], iso)
            if o:
                assert o == opp[e["nba"]][iso]
            assert b2b == (d in td and d - timedelta(days=1) in td)


def test_a_free_agents_fit_is_advices_add_rule(world):
    out, ents, join, _opp = _sched(world)
    src, fa_av = world["src"], world["fa_av"]
    seen = set()
    for e in [x for x in ents if x["kind"] == "fa"]:
        for m in W.MGRS:
            f = out[e["key"]]["fit"][m]
            assert not f["own"]
            letters = f["c"]
            j = 0
            for wi, w in enumerate([7, 8, 9]):
                days = src.wk_dates[w]
                can = [d for d in days if d >= CF.DAY and d >= join]
                # +M is ranges.move_starts on the same add (Advice's starts rule)
                ms = ranges.move_starts(src, fa_av, m, [], {"add": e["name"]}, [d for d in can if fa_av.plays(e["name"], d) or True])
                assert f["m"][wi] == ms["delta"], (e["name"], m, w)
                rows = {x["d"]: x for x in ranges.move_days(src, fa_av, m, [], {"add": e["name"]}, can)}
                for d in days:
                    L = letters[j]
                    j += 1
                    has = d in set(world["team_dates"][e["nba"]])
                    if not has:
                        assert L == "-"
                    elif d < CF.DAY:
                        assert L == "p"
                    elif d < join:
                        assert L == "j"                                    # he can't join before Mon 12-14
                    else:
                        x = rows[d]
                        if e["name"] in x["ins"]:
                            assert L == ("s" if x["delta"] > 0 else "o")
                        else:
                            assert L in ("q", "x")
                    seen.add(L)
    assert {"s", "o", "j", "p"} <= seen


def test_a_rostered_players_fit_for_his_own_team_and_for_another(world):
    out, ents, join, _opp = _sched(world)
    src = world["src"]
    seen_own, seen_other = set(), set()
    for e in [x for x in ents if x["kind"] == "rostered"]:
        own = out[e["key"]]["fit"][e["m"]]
        assert own["own"]
        j = 0
        for wi, w in enumerate([7, 8, 9]):
            ahead = [d for d in src.wk_dates[w] if d >= CF.DAY]
            assert own["m"][wi] == src.player_starts(e["m"], ahead).get(e["name"], 0)   # Next starts' rule
            for d in src.wk_dates[w]:
                L = own["c"][j]
                j += 1
                if L in ("-", "p"):
                    continue
                x = src.day(e["m"], d)
                exp = "s" if e["name"] in x.started else "o" if (e["name"] in x.sure or e["name"] in x.maybe) else \
                    "i" if e["name"] in (src.av_on(d).il.get(e["m"]) or {}) else "x"
                assert L == exp
                seen_own.add(L)
        for m in [m for m in W.MGRS if m != e["m"]]:
            f = out[e["key"]]["fit"][m]
            later = [d for d in src.wk_dates[8] if d >= join]
            ms = ranges.move_starts(src, src.next_av, m, [], {"add": e["name"]}, later)
            assert f["m"][1] == ms["delta"]                                   # a trade's starts, Advice's rule
            seen_other |= set(f["c"])
    assert "s" in seen_own and ("i" in seen_own or "x" in seen_own)
    assert {"s", "j"} <= seen_other


def test_the_tab_without_im_set_the_legend_b2b_and_the_past_days(syn):
    p, cards = syn
    views = C.views(p, cards)
    hh = _html(p, cards)
    k = H.FA_KEY
    sc = views[k]["sched"]
    assert sc["error"] == "" and [w["label"] for w in sc["weeks"]] == ["Wk 7 \u00b7 rest", "Wk 8", "Wk 9"]
    h = hh[k]
    tab = h[h.index('data-pane-of="sched"'):h.index('data-pane-of="career"')]
    assert "Pick &ldquo;I&rsquo;m&hellip;&rdquo; to see how he&rsquo;d fit your team." in tab
    assert 'class="lh-sub pc-noview"' in tab and 'class="lh-sub pc-vonly"' in tab
    # R4a (rules A.6): the colours' words are the card's InfoTip
    tip = infotips.TIPS["card_sched"][1]
    assert "open seat" in tip and "bench someone" in tip and "back-to-back" in tip
    # Nick, 12-26 ("What do the green ones mean?"): the key is at the top of the tab, before the first week
    assert tab.index('class="pc-key pc-vonly"') < tab.index('class="pc-wks"')
    assert all(f'class="pc-kk{x}"' in tab for x, _t in PP.SCHED_KEY)
    css = v2pub.card_css(p)
    assert css.count('.pc-kks i.pc-kk') == 4
    assert "#hub[data-viewer] .pc-noview{display:none}" in css and ".pc-vonly{display:none}" in css
    for i, m in enumerate(p["v2"]["team_order"]):
        assert f'#hub[data-viewer="{m}"] .pc-d.f{i}s{{background:var(--grade-a-tint)' in css
        assert f'#hub[data-viewer="{m}"] .pc-d.f{i}o{{background:' in css and "status-q-tint" not in css
        assert f'#hub[data-viewer="{m}"] .pc-d:is(.f{i}x,.f{i}i){{' in css          # 12-26: a game he's out for
    cells = [c for w in sc["weeks"] for c in w["cells"]]
    assert [c["past"] for c in cells[:2]] == [True, True] and not any(c["past"] for c in cells[2:])
    # PC2 (12-09, on purpose): the tab lists every remaining week, each week's grid the 3-week grid's own
    # cells where it reaches (days, games, b2b marks, past days, fit classes), so the counts run over all weeks
    allc = [c for r in sc["all"]["rows"] for c in r["cells"]]
    for w, r in zip(sc["weeks"], sc["all"]["rows"]):
        assert [(*c["day"].split(), c["opp"], c["b2b"], c["past"], c["cls"]) for c in w["cells"]] == \
            [(c["dow"], c["d"], c["opp"], c["b2b"], c["past"], c["cls"]) for c in r["cells"]]
    assert tab.count("pc-past") == 2 == sum(c["past"] for c in allc)        # Mon 11-30 and Tue 12-01, dimmed
    b2b = [c for c in cells if c["b2b"]]                 # NB2: the line is under both nights of a back-to-back
    assert b2b and tab.count(" pc-b2b") == sum(c["bb"] for c in allc) > sum(c["b2b"] for c in allc)
    # a free agent can't join until Mon 12-14: week 7's head says so, no colour classes there
    w7 = sc["weeks"][0]
    assert set(w7["plus"].values()) <= {"joins Mon Dec 14", ""}
    assert all(not re.search(r"f\ds", c["cls"]) for c in w7["cells"])
    assert any(t.startswith("+") and t.endswith(" for you") for t in sc["weeks"][1]["plus"].values())


def test_the_own_teams_head_counts_his_starts(syn):
    p, cards = syn
    z = next(z for z in _rows(p) if z["kind"] == "rostered")
    sc = C.views(p, cards)[z["key"]]["sched"]
    f = p["v2"]["players"]["card_sched"]["cards"][z["key"]]["fit"][z["m"]]
    assert f["own"]
    for wi, w in enumerate(sc["weeks"]):
        n = f["m"][wi]
        assert w["plus"][z["m"]] == f"{n} start" + ("" if n == 1 else "s")


def test_a_failed_schedule_says_so_and_the_hub_goes_on(syn, world):
    p, cards = syn
    q = json.loads(json.dumps(p))
    q["v2"]["players"]["card_sched"] = {"error": "RuntimeError: boom", "cards": {}, "weeks": []}
    views = C.views(q, cards)
    assert all(v["sched"]["error"] == C.SCHED_ERR for v in views.values())
    h = v2pub.card_html_all(q, cards)[H.FA_KEY]
    assert C.SCHED_ERR.replace("'", "&#x27;") in h or C.SCHED_ERR in h
    # the soft step itself: a failure is its error, echoed; the payload goes on
    r = {"v2": {"players": {"rows": [{"key": "x", "name": "Nobody Here", "kind": "fa", "m": "", "nba": "ZZZ"}]},
                "team_order": W.MGRS}}
    said = []

    class Bad:
        week, wk_dates = 7, world["wk_dates"]

        @property
        def av(self):
            raise RuntimeError("boom")
    v2data.card_sched_soft(ROOT, r, {"ranges": Bad(), "fa_av": None, "today": CF.DAY, "join": None, "opp_of": {}},
                           echo=said.append)
    assert r["v2"]["players"]["card_sched"]["error"] == "RuntimeError: boom" and said
    assert "The player cards' Schedule tab couldn't update: RuntimeError: boom" in v2data.soft_notes(r)
    # and on a good world it fills every card
    r = {"v2": {"players": {"rows": [{"key": n, "name": n, "kind": "fa", "m": "", "nba": world["info"][n]["nba_team"]}
                                     for n in world["fa"][:2]]}, "team_order": W.MGRS}}
    v2data.card_sched_soft(ROOT, r, {"ranges": world["src"], "fa_av": world["fa_av"], "today": CF.DAY,
                                     "join": world["wk_dates"][8][0], "opp_of": CF.opponents(world["team_dates"])})
    cs = r["v2"]["players"]["card_sched"]
    assert cs["error"] is None and set(cs["cards"]) == set(world["fa"][:2]) and cs["weeks"] == [7, 8, 9]


def test_hub_state_builds_the_schedule_tab_from_the_one_range_source():
    src = (ROOT / "modules" / "hub_state.py").read_text(encoding="utf-8")
    assert ('v2data.card_sched_soft(base, payload, {"ranges": rsrc, "fa_av": pctx.get("_fa_av"), "today": today,'
            in src)
    psrc = (ROOT / "modules" / "hub_v2" / "pcard.py").read_text(encoding="utf-8")
    assert "ranges.move_days(src, fa, m, [], {\"add\": name}, part)" in psrc       # Advice's rule, not a copy
    assert "src.player_starts(m, ahead)" in psrc and "fill_daily_lineup" not in psrc and "exact_fill" not in psrc


# =============================================================================
# the page rules on the new card
# =============================================================================

def test_the_new_card_obeys_the_page_rules(syn):
    p, cards = syn
    for k, h in _html(p, cards).items():
        doc = f"<body>{h}</body>"
        assert not H.tap_violations(doc), (k, H.tap_violations(doc)[:3])
        assert not re.search(r"#[0-9A-Fa-f]{6}\b", h)
        for a in re.findall(r'<a [^>]*href="([^"]+)"', h):
            assert a.startswith("#/"), a
        for nm in re.findall(r'<a class="lh-name v2-tap" href="#/players/([^"]+)"', h):
            assert nm in cards["cards"], nm                                           # every name opens a card
    css = PP.CARD_CSS
    assert not re.search(r"#[0-9A-Fa-f]{3,8}\b", css) and not re.search(r"\d(?:\.\d+)?px", css)
    for rule in re.findall(r"([^{}]*\.lh-name[^{}]*)\{([^}]*)\}", css):
        assert "ellipsis" not in rule[1]                                               # names over chips (BX1)
    vals = tokens.values()
    for name in set(re.findall(r"var\(--([a-z0-9-]+)", css)):
        assert name in vals or name in ("team", "team-tint", "team-ink"), name
    assert "{{" not in v2pub.card_css(p)


def test_the_card_text_passes_the_champion_audit(syn):
    from modules.hub_v2 import publish_check as PC
    p, cards = syn
    hh = _html(p, cards)
    assert PC.champion_audit({f"card {k}": h for k, h in hh.items()}) == []


def test_the_renderer_does_no_arithmetic_on_the_new_card():
    import inspect
    src = "".join(inspect.getsource(f) for f in (PP.card_html, PP._hero_html, PP._tile, PP._tiles_html,
                                                 PP._season_html, PP._sched_html, PP._vu, PP._career_html,
                                                 PP._keeper_html, PP._league_html, PP._stats_html, PP._why_html,
                                                 PP._worth_html, PP._type_html))
    for banned in ("round", "float", "sum", "sorted", "max", "min", "int"):
        assert not re.search(rf"\b{banned}\(", src), banned


def test_the_first_load_does_not_carry_the_cards_css(syn):
    p, _cards = syn
    h = H.render(p)
    first = h.split('<script type="application/json" id="v2-cards">')[0]
    assert ".pc-hero{" not in first and ".v2-hero-r{" not in first and ".v2-keepbig{" not in first


# =============================================================================
# the cut-outs
# =============================================================================

def _figure(size=320, holes=True, speck=True, grey=(214, 214, 210)):
    """A drawn figure (head, neck, shoulders) on a light grey studio background,
    with the soft mask a segmenter would give: a hole in the torso (a gap the
    model missed) and a stray speck in a corner when asked."""
    import numpy as np
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (size, size), grey)
    m = Image.new("L", (size, size), 0)
    for d, fill in ((ImageDraw.Draw(img), None), (ImageDraw.Draw(m), 255)):
        def col(c):
            return fill if fill is not None else c
        d.ellipse((110, 40, 210, 160), fill=col((205, 160, 130)))                  # head
        d.rectangle((140, 150, 180, 200), fill=col((200, 155, 125)))               # neck
        d.pieslice((40, 180, 280, 420), 180, 360, fill=col((230, 235, 240)))      # shoulders
    mask = np.array(m)
    if holes:
        mask[250:270, 150:170] = 0                                                  # a hole in the torso
    if speck:
        mask[8:14, 8:14] = 255                                                      # a stray speck
    mask[mask == 255] = 240
    return img, mask


def test_the_mask_tidy_up_keeps_the_figure_fills_holes_drops_specks_and_feathers():
    import numpy as np
    _img, mask = _figure()
    a = hc.tidy_mask(mask)
    assert a.dtype == np.uint8 and a.shape == mask.shape
    assert a[10, 10] == 0                                                          # the speck is gone
    assert a[260, 160] == 255                                                      # the hole is filled
    assert a[100, 160] == 255 and a[5, 300] == 0                                   # the head kept, the corner clear
    row = a[100, 100:120]                                                          # across the head's left edge
    assert any(0 < v < 255 for v in row)                                           # feathered, not a hard step
    assert sum(1 for v in row if 0 < v < 255) <= 6                                 # a few px of edge, no more
    with pytest.raises(hc.CutoutError, match="no figure"):
        hc.tidy_mask(np.zeros((40, 40), dtype=np.uint8))


def _lib(tmp_path, names=("Alpha Drawn", "Beta Drawn")):
    from PIL import Image
    d = hs.lib_dir(tmp_path)
    d.mkdir(parents=True)
    for n in names:
        img, _m = _figure()
        img.save(d / f"{hs.player_slug(n)}.webp", "WEBP", quality=80)
    return d


def _remover():
    calls = []

    def rm(im):
        calls.append(im.size)
        return _figure(im.size[0])[1]
    rm.calls = calls
    return rm


def test_making_cutouts_is_idempotent_and_force_redoes_them(tmp_path):
    import os
    import time
    _lib(tmp_path)
    rm = _remover()
    rows = hc.make_all(tmp_path, rm)
    assert [r["status"] for r in rows] == ["made", "made"] and len(rm.calls) == 2
    from PIL import Image
    im = Image.open(hc.cut_path(tmp_path, "alpha-drawn"))
    assert im.mode == "RGBA" and im.getpixel((5, 300))[3] == 0 and im.getpixel((160, 100))[3] == 255
    assert [r["status"] for r in hc.make_all(tmp_path, rm)] == ["skipped", "skipped"] and len(rm.calls) == 2
    assert [r["status"] for r in hc.make_all(tmp_path, rm, force=True)] == ["made", "made"]
    # a replaced photo is newer than its cut-out: redone
    src = hs.lib_dir(tmp_path) / "beta-drawn.webp"
    later = time.time() + 5
    os.utime(src, (later, later))
    assert [r["status"] for r in hc.make_all(tmp_path, rm)] == ["skipped", "made"]
    # the library still lists exactly the photos (the cutouts folder is skipped)
    assert sorted(hs.library(tmp_path)) == ["alpha-drawn", "beta-drawn"]


def test_webp_is_smaller_than_png_for_a_cutout():
    img, mask = _figure()
    rgba = hc.compose(img, hc.tidy_mask(mask))
    webp, png = hc.encode(rgba, "webp"), hc.encode(rgba, "png")
    assert webp[:4] == b"RIFF" and webp[8:12] == b"WEBP" and len(webp) < len(png), (len(webp), len(png))


def test_the_reject_list_and_the_choice_of_image(tmp_path):
    _lib(tmp_path)
    hc.make_all(tmp_path, _remover(), only={"alpha-drawn"})
    photos = {"alpha-drawn": "assets/headshots/alpha-drawn.webp", "beta-drawn": "assets/headshots/beta-drawn.webp"}
    ch = hc.choose(tmp_path, photos)
    assert ch["alpha-drawn"] == {"path": "assets/headshots/cutouts/alpha-drawn.webp", "kind": "cut"}
    assert ch["beta-drawn"] == {"path": "assets/headshots/beta-drawn.webp", "kind": "framed"}     # no cut-out yet
    assert hc.set_rejected(tmp_path, "alpha-drawn", True) and not hc.set_rejected(tmp_path, "alpha-drawn", True)
    assert hc.choose(tmp_path, photos)["alpha-drawn"]["kind"] == "framed"
    assert hc.set_rejected(tmp_path, "alpha-drawn", False)
    assert hc.choose(tmp_path, photos)["alpha-drawn"]["kind"] == "cut"
    (hc.cut_dir(tmp_path) / hc.REJECT_FILE).write_text('{"rejected": ["Not A Slug"]}', encoding="utf-8")
    with pytest.raises(hc.CutoutError):
        hc.rejected(tmp_path)


def test_the_script_rejects_and_allows_by_name_and_makes_the_sheet(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import headshot_cutouts as script
    _lib(tmp_path)
    said = []
    assert script.main(["--base-path", str(tmp_path)], out=said.append, remover=_remover()) == 0
    assert any(x.startswith("2 made") for x in said) and any("Contact sheet" in x for x in said)
    sheet = (tmp_path / script.SHEET).read_text(encoding="utf-8")
    assert sheet.count("<figure") == 2 and "data:image/webp;base64," in sheet
    said.clear()
    assert script.main(["--base-path", str(tmp_path), "reject", "Alpha Drawn"], out=said.append) == 0
    assert said[0].startswith("REJECTED: alpha-drawn") and hc.rejected(tmp_path) == {"alpha-drawn"}
    assert script.main(["--base-path", str(tmp_path), "allow", "Alpha Drawn"], out=said.append) == 0
    assert hc.rejected(tmp_path) == set()
    said.clear()
    assert script.main(["--base-path", str(tmp_path), "reject", "Nobody At All"], out=said.append) == 1
    assert said[0].startswith("REFUSED")


def test_without_rembg_the_script_refuses_plainly(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "rembg", None)                              # import rembg -> ImportError
    with pytest.raises(hc.CutoutError, match=r'rembg is not installed.*pip install "rembg\[cpu\]"'):
        hc.rembg_remover()
    sys.path.insert(0, str(ROOT / "scripts"))
    import headshot_cutouts as script
    _lib(tmp_path)
    said = []
    assert script.main(["--base-path", str(tmp_path)], out=said.append) == 1
    assert said[0].startswith("REFUSED: rembg is not installed")
    # the headshots step: a new photo stays framed, and says so
    assert hc.after_add(tmp_path, "alpha-drawn").startswith("no cut-out yet (rembg isn't installed")


def test_the_card_frames_the_original_or_shows_the_cutout(tmp_path, syn):
    p, cards = syn
    cards = json.loads(json.dumps(cards))
    _lib(tmp_path, ("Marcus Guard", "Free Guy"))
    hc.make_all(tmp_path, _remover(), only={"marcus-guard"})
    cards["photos"] = {"marcus-guard": "assets/headshots/marcus-guard.webp", H.FA_KEY: "assets/headshots/free-guy.webp"}
    pc = v2pub.preview_cards(tmp_path, p, cards)
    assert 'data-photo-kind="cut"' in pc["cards"]["marcus-guard"]["html"]
    assert 'data-photo-kind="framed"' in pc["cards"][H.FA_KEY]["html"]
    other = next(k for k in pc["cards"] if k not in ("marcus-guard", H.FA_KEY))
    assert 'data-photo-kind="none"' in pc["cards"][other]["html"] and pc["cards"][other]["photo"] is None
    cut = hc.cut_path(tmp_path, "marcus-guard").read_bytes()
    import base64
    assert pc["cards"]["marcus-guard"]["photo"] == "data:image/webp;base64," + base64.b64encode(cut).decode()
    assert pc["css"] == v2pub.card_css(p)
    css = PP.CARD_CSS
    assert '.pc-photo[data-photo-kind="framed"],.pc-photo[data-photo-kind="none"]{' in css
    assert "box-shadow:0 0 0 var(--space-2) var(--team-tint)" in css                # the ring, never a bare box


def test_the_publish_check_passes_with_cutouts_on_a_synthetic_preview(tmp_path, syn):
    from modules.hub_v2 import publish_check as PC
    p, cards = syn
    p = json.loads(json.dumps(p))
    cards = json.loads(json.dumps(cards))
    e = H._archive(tmp_path)
    p["v2"]["issue"]["file"] = e["enc"]
    nl = p["newsletter"]
    nl["archive"] = []
    if nl.get("current"):
        nl["current"] = dict(nl["current"], file=e["enc"])
    _lib(tmp_path, ("Marcus Guard", "Free Guy"))
    hc.make_all(tmp_path, _remover(), only={"marcus-guard"})
    cards["photos"] = {"marcus-guard": "assets/headshots/marcus-guard.webp", H.FA_KEY: "assets/headshots/free-guy.webp"}
    rep = PC.check(tmp_path, p, cards, tmp_path / "chk", now=H.GEN, terms=H.TERMS, keep_shown=True)
    assert not [x for x in rep["problems"] if "card" in x or "headshot" in x], rep["problems"]
    assert rep["opened"]["cards"] == len(cards["cards"]) and rep["opened"]["photos"] == 2
