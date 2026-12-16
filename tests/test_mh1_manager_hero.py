"""MH1: the manager card's top card, redone (claude/HANDOFF_MH1_MANAGER_HERO_2026-12-16.md;
Nick 12-16 chose the mock's option B, "Trophy shelf").

A. The recount: every number on the card against its own source, for every manager
B. What left the card (the team names, the footer, the button, "a T counts half")
   and where a reader still finds it
C. The Cup's words before and after the first Cup; a manager with no titles
D. The team link and its tap class; the mark's size; nothing dark, no shadows
"""
from __future__ import annotations

import copy
import re
import sys
from html import unescape
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]

import hub_v2_league_fixture as LF                                   # noqa: E402
from modules import trophy_case as TC                                # noqa: E402
from modules.hub_v2 import league as L, manager as MG, page_manager as PM   # noqa: E402

KINDS = {"lc": "league", "po": "playoff", "cup": "cup"}


def _inputs() -> dict:
    import test_hub_v2 as T2
    return LF.inputs(T2.synth_payload())


def _cards(inp: dict) -> dict:
    return MG.build(inp, L.week_results(inp), LF.manager_extra())["cards"]


@pytest.fixture(scope="module")
def world():
    inp = _inputs()
    return inp, _cards(inp)


def _html(c: dict) -> str:
    return PM._hero(c, f'lh-t-{c["team"]["slot"]}')


def _drawn(h: str) -> dict:
    """The card read back from its HTML: what a manager sees, not the dict behind it."""
    def txt(x):
        return unescape(re.sub(r"<[^>]+>", "", x))
    rows = {}
    for part in h.split(' role="group"')[1:]:
        n, lab = re.search(r'<div class="mc-tro-n"><b>(.*?)</b><span>(.*?)</span></div>', part).groups()
        none = re.search(r'<span class="mc-tro-e">(.*?)</span>', part)
        rows[txt(lab)] = {"n": n, "chips": re.findall(r'<span class="mc-chip mc-chip--po">(.*?)</span>', part),
                          "none": txt(none.group(1)) if none else ""}
    stats = {txt(lab): (txt(v), txt(sub or "")) for v, lab, sub in re.findall(
        r"<div><b>(.*?)</b><span>(.*?)</span>(?:<small>(.*?)</small>)?</div>", h[h.index('<div class="mc-st">'):])}
    a = re.search(r'<a class="([^"]*)" href="([^"]*)">(.*?)</a>(.*?)</div>', h)
    return {"name": txt(re.search(r"<h1[^>]*>(.*?)</h1>", h).group(1)), "rows": rows, "stats": stats,
            "link": {"cls": a.group(1).split(), "href": unescape(a.group(2)), "t": txt(a.group(3)), "after": txt(a.group(4))}}


# =============================================================================
# A. the recount
# =============================================================================

def test_every_number_on_the_card_is_its_sources(world):
    inp, cards = world
    results = L.week_results(inp)
    at = {r["m"]: r for r in L.alltime(inp, results)["rows"]}
    tc = {r["m"]: r for r in TC.build(inp.get("base") or ".", past=inp.get("awards_past"), standings=inp["all_standings"],
                                      cfg=L._trophy_cfg(inp), managers=inp["managers"])["managers"]}
    assert sorted(cards) == sorted(LF.MGRS)
    for m in LF.MGRS:
        d = _drawn(_html(cards[m]))
        assert d["name"] == m
        assert list(d["rows"]) == ["★ League", "◆ Playoff", "Cup"]
        for (lab, row), kind in zip(d["rows"].items(), KINDS.values()):
            assert row["n"] == str(tc[m]["counts"][kind]) == str(len(row["chips"])), (m, lab)
            assert row["chips"] == [x["season"][2:] for x in tc[m]["items"][kind]], (m, lab)
            assert bool(row["none"]) == (not row["chips"]), (m, lab)            # words only where there's no chip
        assert d["stats"] == {"Career record": (at[m]["record"], "regular season"), "Win %": (at[m]["pct"], ""),
                              "All-time": (MG._ord(int(at[m]["rank"])), f"of {len(LF.MGRS)}")}, m
        team = inp["teams"][m]["team"]
        assert d["link"]["href"] == f"#/teams/{m}" and d["link"]["t"] == f"{team} ›", m


def test_the_titles_and_seasons_recounted_from_the_made_up_world(world):
    """The second count, from the fixture's own tables (no trophy_case, no all-time rows)."""
    _inp, cards = world
    pre = LF.PRE_ERA()["seasons"]
    lc = {s: v["league_champion"] for s, v in pre.items()} | {s: o[0] for s, o in LF.WORLD_ORDER.items()}
    po = {s: v["playoff_champion"] for s, v in pre.items()} | {s: b[2] for s, b in LF.WORLD_BRACKET.items()}
    n_seasons = len(pre) + len(LF.YAHOO) + 1                        # ... and this season; 2015-16 is in no list
    for m in LF.MGRS:
        d = _drawn(_html(cards[m]))
        assert d["rows"]["★ League"]["chips"] == sorted(s[2:] for s, w in lc.items() if w == m), m
        assert d["rows"]["◆ Playoff"]["chips"] == sorted(s[2:] for s, w in po.items() if w == m), m
        assert d["link"]["after"].strip() == f"· {n_seasons}th season", m


# =============================================================================
# B. what left the card, and where it still is
# =============================================================================

def test_the_old_rows_and_the_button_are_gone(world):
    _inp, cards = world
    for m, c in cards.items():
        h = PM.card_screen(c, {k: v["team"] for k, v in cards.items()}, "now", "", lambda ch, cid: "", lambda t: "", PM.CSS)
        for gone in ("Team page", "mc-names", "mc-tn", "mc-foot", "mc-dhero", "mc-ht", "mc-bio", "a T counts half",
                     "in the league since", "by win %"):
            assert gone not in h, (m, gone)
        assert "Manager</span>" not in _html(c)
        assert not {"names", "foot", "bio"} & set(c["hero"])
        assert all("sub" not in x for x in c["hero"]["hon"])


def test_every_seasons_team_name_is_still_in_the_career_table(world):
    """Nick 12-16 took the names row off the top card: the Career tab's table has each season's."""
    _inp, cards = world
    rows = {r["s"]: r["team"] for r in cards["Marcus"]["career"]["rows"]}
    assert rows["2014-15"] == "Old Cannons (standings only)" and rows["2018-19"] == "Brick City"
    assert rows["2020-21"] == "Pump Fake Nation" and rows["2026-27"] == cards["Marcus"]["hero"]["team"]
    h = PM._career(cards["Marcus"], "x", lambda ch, cid: "")
    for s, t in rows.items():
        assert f"<b>{s}</b>" in h and t.replace("'", "&#x27;") in h.replace("&#39;", "&#x27;"), s


# =============================================================================
# C. the Cup's words; no titles
# =============================================================================

def test_the_cup_row_before_and_after_the_first_cup(world):
    _inp, cards = world
    for m in LF.MGRS:
        assert _drawn(_html(cards[m]))["rows"]["Cup"] == {"n": "0", "chips": [], "none": "The first Cup is this season"}
    inp = _inputs()
    inp["cup_winners"] = {"_note": "a comment key is not a Cup", "2026-27": "Dana"}
    after = _cards(inp)
    assert _drawn(_html(after["Dana"]))["rows"]["Cup"] == {"n": "1", "chips": ["26-27"], "none": ""}
    for m in ("Marcus", "Tyler", "Jordan"):
        assert _drawn(_html(after[m]))["rows"]["Cup"] == {"n": "0", "chips": [], "none": "none yet"}


def test_a_manager_with_no_titles(world, monkeypatch):
    real = TC.build

    def none_for_jordan(*a, **k):
        out = copy.deepcopy(real(*a, **k))
        for r in out["managers"]:
            if r["m"] == "Jordan":
                for kind in KINDS.values():
                    r["counts"][kind], r["items"][kind] = 0, []
        return out
    monkeypatch.setattr(TC, "build", none_for_jordan)
    h = _html(_cards(_inputs())["Jordan"])
    d = _drawn(h)
    for lab in ("★ League", "◆ Playoff"):
        assert d["rows"][lab] == {"n": "0", "chips": [], "none": "none yet"}
    assert h.count('<div class="mc-tro mc-tro-0"') == 3             # every row in the muted style


# =============================================================================
# D. the link, the mark, the look
# =============================================================================

def test_the_team_link_is_a_tap_target_of_its_own(world):
    from modules.hub_v2 import page
    _inp, cards = world
    h = _html(cards["Tyler"])
    assert h.count("<a ") == 1 and "<button" not in h               # the one way out of the card
    assert "v2-tap" in _drawn(h)["link"]["cls"] and "v2-tap" in page.TAP_CLASSES
    # the class's own area: the 44-point ::after (page.LAYOUT_CSS); the link must not clip it
    assert re.search(r"\.v2-tap::after\{[^}]*height:var\(--tap-min\)", page.LAYOUT_CSS)
    rule = re.search(r"a\.mc-tlink\{([^}]*)\}", PM.CSS).group(1)
    assert "overflow:" not in rule and "overflow-wrap:anywhere" in rule and "display:inline-block" in rule


def test_the_mark_is_48_and_takes_the_teams_picture(world):
    _inp, cards = world
    c = copy.deepcopy(cards["Dana"])
    assert "v2-mono-48" in _html(c) and "v2-pic" not in _html(c)
    c["team"]["pic"] = True
    assert f'v2-mono-48 v2-pic v2-pic-{c["team"]["slot"]}' in _html(c)
    from modules.hub_v2 import tokens
    v = tokens.values()
    n = re.search(r"\.v2-mono-48\{--s:calc\(var\(--(space-\d+)\)\*(\d+)\)\}", PM.CSS)
    assert int(v[n.group(1)].removesuffix("px")) * int(n.group(2)) == 48


def test_nothing_dark_and_no_shadow_on_the_card(world):
    _inp, cards = world
    used = set(re.findall(r"\bmc-[a-z0-9-]+", _html(cards["Marcus"])))
    assert {"mc-hero", "mc-tlink", "mc-tro", "mc-st"} <= used
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", PM.CSS):
        if set(re.findall(r"\.(mc-[a-z0-9-]+)", sel)) & (used - {"mc-chips"}) and "mc-chip--lc" not in sel:
            assert "--dark" not in body and "shadow" not in body and "uppercase" not in body, sel


def test_a_long_team_name_goes_through_escaped_and_whole(world):
    _inp, cards = world
    c = copy.deepcopy(cards["Marcus"])
    name = "The Thirty-Letter <Team> Name!"
    assert len(name) == 30
    c["hero"]["team"] = name
    h = _html(c)
    assert "<Team>" not in h and _drawn(h)["link"]["t"] == f"{name} ›"
