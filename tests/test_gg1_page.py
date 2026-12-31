"""GG1: Market > Advice and the GM's card draw doing nothing, then only this move
(claude/HANDOFF_GG1_GAMES_GRID_DO_NOTHING_2026-12-30.md s.2-s.5). The page on the made-up league (hub_gg1_fixture): the
words, the printed numbers that must agree, the choices riding in the team's lazy part, a file from before GG1, and the
stored card for the GM. Made-up names only."""

from __future__ import annotations

import gzip
import json
import re
from pathlib import Path

import pytest

import hub_gg1_fixture as G
from modules import do_nothing as dn
from modules.hub_v2 import grid as gd, page_advice, page_grid
from modules.hub_v2.infotips import TIPS

MINUS = "\u2212"


@pytest.fixture(scope="module")
def built():
    import hub_ar1_fixture as AR
    p = G.view()
    vm = G.vm(p)["market"]["advice"]["teams"]
    w = AR.world()
    return {"teams": vm, "world": w, "html": {m: page_advice.team_html(tv, lambda t: "") for m, tv in vm.items()},
            "only": G.advice(w)["goals"]["do_nothing"]}


def _alts(html):
    return json.loads(re.search(r"<script type=\"application/json\" data-gd-alts>(.*?)</script>", html, re.S).group(1))


def _num(t):
    return float(t.replace(MINUS, "-").replace("%", ""))


# =============================================================================
# the grid with no move, and with one
# =============================================================================

def test_with_no_move_the_grid_is_doing_nothing(built):
    from modules.hub_v2 import ranges
    for m, tv in built["teams"].items():
        D = built["only"]["nothing"][m]
        for w in tv["grid"]:
            k = str(w["w"])
            assert w["who"] == "No roster changes" and w["win"] == f"Win {100 * D['weeks'][k]['wp']:.1f}%"
            assert not w.get("change")
            # an IL player starts on no day of it
            src = built["world"]["src"]
            days = [d for d in built["world"]["wk_dates"][int(k)]]
            roster = (tuple(D["roster"][k][0]), tuple(D["roster"][k][1]))
            lo = sum(ranges.plan_day(src, m, d, roster, (built["world"]["fa_av"], src.next_av, src.av)).starts[0] for d in days)
            assert w["total"].split(" ")[0].split("\u2013")[0] == str(lo)


def test_a_move_says_what_it_is_compared_with_and_its_numbers_agree(built):
    tv = built["teams"]["Marcus"]
    assert len(tv["moves"]) >= 8 and all(mv.get("states") for mv in tv["moves"].values())
    for mv in tv["moves"].values():
        n = mv["name"].count("+ ")
        assert mv["sub"] == f"{n} add{'s' if n > 1 else ''} \u00b7 joins Mon Dec 14 \u00b7 compared with making no moves"
        for base, w in zip(tv["grid"], mv["grid"]):
            a, b = [int(x["total"].split(" ")[0].split("\u2013")[0]) for x in (base, w)]
            assert w["change"] == gd._signed(b - a)                                  # the starts printed add up
            x, y = re.match(r"Win ([\d.]+)% \u2192 ([\d.]+)%$", w["win"]).groups()
            assert base["win"] == f"Win {x}%"
            tile = next(r for t in mv["tiles"] if t.get("rows") for r in t["rows"] if r["label"] == f"Wk {w['w']}")
            shown = float(re.sub(r"[^\d.]", "", tile["value"])) * (-1 if tile["dir"] == "down" else 1)
            assert shown == pytest.approx(float(y) - float(x), abs=1e-9)             # Win % by week = the grid's own line
            assert "return" not in w["change"] and "this move" not in w["change"]    # the old split label is gone


def test_the_choices_their_words_and_only_that_week_and_later_change(built):
    tv = built["teams"]["Marcus"]
    mv = tv["moves"][tv["panes"]["balanced"]["rows"][0]["id"]]
    s0 = mv["states"][0]
    c = s0["cards"][0]
    assert re.match(r"[A-Z]\w+ [A-Z]\w+ can come off IL Mon Dec 28$", c["title"])
    assert [(x["t"], x["s"]) for x in c["choices"]][0] == ("Leave him in IL", "Default") and c["choices"][0]["on"]
    assert c["choices"][1]["s"] == "The engine\u2019s pick \u00b7 the title odds use this" and c["choices"][1]["t"].startswith("Activate him, cut ")
    assert c["choices"][2]["s"] == "About the same the rest of the season"
    assert re.match(r"Costs [\d.]+ more points the rest of the season$", c["choices"][3]["s"])
    assert c["note"] == "You can make no other moves until he is activated."
    assert mv["states"][1]["cards"][0]["note"].endswith(" would be a two-week pickup.")
    for s in mv["states"][1:]:
        assert s["w"][:2] == [0, 1] and s["w"][2] >= 3
        w = mv["more"][s["w"][2] - 3]
        base = int(tv["grid"][2]["total"].split(" ")[0].split("\u2013")[0])
        assert w["change"] == gd._signed(int(w["total"].split(" ")[0].split("\u2013")[0]) - base)       # against doing nothing
        assert " in" in w["who"]
    row = tv["panes"]["balanced"]["rows"][0]
    assert "tag" not in row and "tag" not in mv            # Nick, 12-31: the card says it, not the move's row
    # what the cards say isn't said twice, and the ranking's number is the row's own
    assert not any("next window" in x.lower() for x in row.get("il") or [])
    assert row["label"].startswith("title odds")


def test_a_player_who_has_to_come_off_says_why(built):
    tv = built["teams"]["Tyler"]
    mv = next(iter(tv["moves"].values())) if tv["moves"] else None
    if mv is None:                                                                   # his closest move is a stop line
        only = next(iter(built["only"]["only"]["Tyler"].values()))
        cards = gd.choice_cards(dn.states(only)[0]["cards"], [], {})
    else:
        cards = mv["states"][0]["cards"]
    assert "has to come off IL Mon Dec 14" in cards[0]["title"]
    assert cards[0]["why"] == ("He is healthy by then, and a healthy player in IL blocks every other move, so this move "
                               "needs him activated.")
    assert [x["t"] for x in cards[0]["choices"]] and not any("Leave" in x["t"] for x in cards[0]["choices"])
    assert cards[0]["choices"][0]["s"] == "Default \u00b7 the engine\u2019s pick \u00b7 the title odds use this"


# =============================================================================
# the HTML: the choices ride in the team's lazy part, strings only
# =============================================================================

def test_the_part_holds_every_choice_and_a_tap_can_rebuild_it(built):
    tv, h = built["teams"]["Marcus"], built["html"]["Marcus"]
    A = _alts(h)
    assert set(A["M"]) == {k for k, mv in tv["moves"].items() if mv["states"][0]["cards"]}
    for k, M in A["M"].items():
        mv = tv["moves"][k]
        assert len(M["S"]) == len(M["T"]) == len(mv["states"])
        for s, S_, T_ in zip(mv["states"], M["S"], M["T"]):
            assert S_[0] == s["w"]
            assert [c[0] for c in S_[1]] == [c["title"] for c in s["cards"]]
            tiles = {k2: x["value"] for k2, x in page_advice._tile_keys(s["tiles"])}
            first = {k2: x["value"] for k2, x in page_advice._tile_keys(mv["states"][0]["tiles"])}
            for k2, v in tiles.items():                                              # the tile's text after a tap
                assert T_[0].get(k2, [first[k2]])[0] == v
        for w, W_ in zip(mv["more"], M["W"]):
            assert W_[:6] == [w["of"], w["total"], w["change"], {"up": "gd-up", "down": "gd-down"}.get(w["dir"], ""),
                              w["who"], w["win"]]
            for c in W_[6]:
                assert c[5] == -1 or A["D"][c[5]][0]                                 # a day's detail is there to open
    body = re.sub(r"<script.*?</script>", "", h, flags=re.S)
    for i in re.findall(r'data-gdx="(\d+)"', body):
        assert int(i) < len(A["D"])
    raw = re.search(r"data-gd-alts>(.*?)</script>", h, re.S).group(1)
    assert "<" not in raw and "&" not in raw


def test_the_buttons_are_full_width_and_44_px_and_the_split_label_is_gone(built):
    h = built["html"]["Marcus"]
    assert "gd-ch" in page_grid.TAP_CLASSES
    assert re.search(r"button\.gd-ch\{[^}]*width:100%;min-height:var\(--tap-min\)", page_grid.CSS)
    assert h.count('class="gd-ch"') >= 4 * 8 and "this move" not in re.sub(r"<script.*?</script>", "", h, flags=re.S)
    assert "Doing nothing</button>" not in h                                         # no view buttons
    assert any("Assumes your injured players come back and are activated." in str(x) for x in TIPS["advice_title_odds"])
    assert 'class="ar-pick"' not in h


def test_the_first_load_does_not_grow(built):
    """The choices are in the team's part; the shell the page opens with carries none of them."""
    import inspect
    shell = inspect.getsource(page_advice.shell_html)
    assert "alts_html" not in shell and "states" not in shell
    n = len(gzip.compress(built["html"]["Marcus"].encode("utf-8"), 9))
    assert n < page_advice.PART_ROOM


def test_with_no_room_the_moves_stay_and_the_page_says_the_choices_are_not_shown(built, monkeypatch):
    monkeypatch.setattr(page_advice, "PART_ROOM", 100)
    tv = built["teams"]["Marcus"]
    h = page_advice.team_html(tv, lambda t: "")
    assert page_advice.NO_ROOM in h and 'class="gd-ch"' not in h
    assert h.count("data-ar-g=") == built["html"]["Marcus"].count("data-ar-g=")


# =============================================================================
# a file from before GG1; a move that failed
# =============================================================================

def test_a_file_from_before_draws_as_before():
    import hub_ar1_fixture as AR
    import test_hub_v2 as T
    old = AR.build_view(T.synth_payload())["v2"]["market"]["advice"]["teams"]["Marcus"]
    assert old["moves"]
    for mv in old["moves"].values():
        assert "states" not in mv and mv["roster"] == "now" and "win" not in (mv["grid"] or [{}])[0]
    assert "win" not in old["grid"][0]


def test_a_move_without_the_new_numbers_never_mixes_with_one_that_has_them():
    import hub_ar1_fixture as AR
    w = AR.world()
    add = AR.advice(w)["goals"]["balanced"]["Marcus"]["options"][1]["add"]
    tv = G.view(skip=(add,))["v2"]["market"]["advice"]["teams"]["Marcus"]
    olds = [mv for mv in tv["moves"].values() if not mv.get("states")]
    news = [mv for mv in tv["moves"].values() if mv.get("states")]
    assert olds and news
    assert {mv["roster"] for mv in olds} == {"before GG1"} and {mv["roster"] for mv in news} == {"now"}      # compare refuses
    for mv in olds:                                                 # against the roster as it is, never the new win line
        assert all("win" not in x for x in mv["grid"] or [])


def test_a_player_next_weeks_rosters_dropped_still_counts_when_doing_nothing(built):
    """Dana's fifteenth man is off next week's rosters (the plan drops him for a returner). Doing nothing keeps him."""
    w = built["world"]
    gone = set(w["av"].rosters["Dana"]) - set(w["src"].next_av.rosters["Dana"])
    assert gone and gone <= set(built["only"]["nothing"]["Dana"]["roster"][str(built["teams"]["Dana"]["grid"][0]["w"])][0])
    assert built["teams"]["Dana"]["grid"][0]["who"] == "No roster changes"           # drawn, not the fallback


# =============================================================================
# the words
# =============================================================================

def test_short_names_and_the_line_of_who_comes_and_goes():
    s = gd.short_names(["Ann Bell", "Bo Bell", "Cy Dorsey", "Ed Moss Jr."])
    assert s["Cy Dorsey"] == "Dorsey" and s["Ann Bell"] == "Ann Bell" and s["Bo Bell"] == "Bo Bell"
    assert gd.who_line((("Ann Bell",), ()), (("Ann Bell",), ()), s) == gd.NO_CHANGES
    assert gd.who_line((("Ann Bell",), ()), (("Cy Dorsey",), ()), s) == "Dorsey in \u00b7 Ann Bell out"
    assert gd.win_line(0.438, 0.4738) == "Win 43.8% \u2192 47.4%" and gd.win_line(None) == gd.NO_MATCHUP
    assert gd.win_change(0.43849, 0.47351) == pytest.approx(0.036)                   # of the two as printed: 43.8, 47.4
    # an exact half (62.75) prints one way in the line, the change, the card's rows (numfmt.js) and the GM's text
    from modules import gm_price as gp
    assert gd.win_line(0.6275, one=True) == "Win 62.8%" and gp._pct(0.6275, False) == "62.8%"
    assert gd.win_change(0.5, 0.6275) == pytest.approx(0.128)


def test_advice_show_prints_what_the_page_shows(built):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import advice_show
    adv = G.advice(built["world"])
    out = []
    advice_show.show_options(adv, out.append)
    txt = "\n".join(out)
    assert "Doing nothing: wk 8 56.1%, wk 9 48.3%, wk 10 52.2%" in txt
    assert "only this move: wk 8 +2.1%, wk 9 +3.5%, wk 10 +1.1% (3 other choices" in txt and "the realistic plan: wk 8" in txt
    old = []
    import hub_ar1_fixture as AR
    advice_show.show_options(AR.advice(built["world"]), old.append)
    assert "only this move" not in "\n".join(old)


def test_the_title_odds_line_is_only_on_a_pick_the_odds_really_use():
    """Two players back: with the first left in IL, the second's pick isn't what the title odds are priced on."""
    leave, cut = {"kind": "leave", "to": 0}, {"kind": "cut", "cut": "Cy Dorsey", "pick": True, "to": 1, "days": 7}
    card = lambda who, day, on: {"player": who, "day": day, "forced": "", "blocks": True, "tag": "O",      # noqa: E731
                                 "on": on, "choices": [dict(leave), dict(cut)]}
    says = lambda on: [c["choices"][1]["s"] for c in gd.choice_cards(                                       # noqa: E731
        [card("Ann Bell", "2027-01-11", on), card("Bo Hart", "2027-01-18", 0)], ["Cy Dorsey"], {})]
    full = "The engine\u2019s pick \u00b7 the title odds use this"
    assert says(0) == [full, "The engine\u2019s pick"] and says(1) == [full, full]
