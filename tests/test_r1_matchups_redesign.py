"""R1 (12-14): the Matchups redesign (claude/HANDOFF_R1_MATCHUPS_REDESIGN_2026-12-14.md;
the mock Nick approved 12-12, claude/REDESIGN_MOCK_BATCH1_2026-12-12.md).

  - the card family: this week, a finished week (last week and the week
    picker's), next week and an upcoming week, each in the live card's shape;
  - the viewer's game first (rule B.1), client side: the published page keeps
    the engine's order, the page's script moves the "I'm..." pick's game first;
  - the recount (handoff s.3): every number a card shows, recounted from the
    payload -- the scores, the margin, covered (data.cover, the one rule), the
    startable sums and day counts, the night chart's nights adding up to the
    score;
  - next week's Preview: the number over each day's bar counts the starts;
  - each night's paragraph kept (output/night_paragraph.json's history), read
    and shown newest first, Monday's preview last;
  - Home has no Teams card.
Synthetic league only (tests/test_hub_v2.py's made-up teams).
"""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

import test_hub_v2 as H
from modules import hub_matchups as hm
from modules.hub_v2 import data as v2data, page, page_sched, view
from modules.hub_v2.ranges import rng

ROOT = Path(__file__).resolve().parents[1]
NOW = H.GEN + timedelta(hours=2)


@pytest.fixture(scope="module")
def syn():
    p = H.synth_payload()
    vm = view.build(copy.deepcopy(p), mode="preview", now=NOW)
    return p, vm, page.render(vm)


def _screen(h: str, route: str) -> str:
    i = h.index(f'data-route="{route}"')
    j = h.find('<section class="v2-screen"', i)
    return h[i:j if j > 0 else len(h)]


def _num(s: str) -> float:
    return float(str(s).replace(",", ""))


# =============================================================================
# the card family (rule B.2)
# =============================================================================

def test_this_weeks_card_says_whole_percents_with_names(syn):
    p, vm, h = syn
    for mu in p["v2"]["matchups"]:
        for s in ("a", "b"):
            assert re.fullmatch(r"(Marcus|Tyler|Dana|Jordan) (\d{1,2}\.\d%|<0\.1%|>99\.9%)", mu["wlab"][s]), mu["wlab"]
            assert f'>{mu["wlab"][s]}</span>' in h
    # no one-decimal win chance and no two-letter code under a card's bar (rules A.1, A.2)
    for lab in re.findall(r'<span class="v2-mc-wlab">(.*?)</span></span>', h):
        assert not re.search(r"\d+\.\d\d+%", lab) and not re.search(r">[A-Z]{2} \d", lab), lab     # Nick 12-16: one decimal
    # the matchup page's header says the names too
    pg = _screen(h, "matchups/w9-0")
    assert re.search(r'<span class="v2-wbar-l"><span class="lh-t-blue lh-team-text">Marcus 64.0%</span>', pg)


def test_a_finished_card_in_the_live_cards_shape(syn):
    p, vm, h = syn
    m = _screen(h, "matchups")
    lw = m[m.index('data-section="last"'):]
    cards = re.findall(r'<div class="lh-card v2-mcard" data-last="(w8-\d)"[^>]*>(.*?)Final charts', lw, re.S)
    assert [c[0] for c in cards] == ["w8-0", "w8-1"]
    for (cid, c), lc in zip(cards, p["v2"]["last"]["cards"]):
        assert c.count('class="lh-dsp v2-mc-score"') == 2 and 'aria-hidden="true">FINAL</span>' in c
        assert re.findall(r'class="v2-mc-res[^"]*">(Won|Lost|Tied)</span>', c) == \
            [lc["r1"]["res"]["a"], lc["r1"]["res"]["b"]]
        assert re.findall(r'<span class="lh-label">([^<]+)</span>', c) == \
            ["Line", "Margin", next(f"O/U {r['value']}" for r in lc["lines"]["rows"] if r["label"] == "Total")
             if lc["lines"]["rows"] else "O/U"]      # HD1: Covered's place
        if lc["close_win"] is None:
            assert "lh-winbar" not in c and '<span class="v2-mc-day">No closing line that week</span>' in c
        else:
            assert "lh-winbar" in c and '<span class="v2-mc-day">At the close</span>' in c
            assert f'>{lc["r1"]["close_bar"]["la"]}</span>' in c
    assert "Details &rsaquo;" in lw


def test_final_r1_strings():
    r = v2data.final_r1("Marcus", "Tyler", "a", "Marcus +158", [61.0, 39.0], "Marcus −64", "Marcus")
    assert r["res"] == {"a": "Won", "b": "Lost"} and r["close_cap"] == "At the close"
    assert r["close_bar"] == {"bar_a": "61.0%", "la": "Marcus 61.0%", "lb": "Tyler 39.0%"}
    assert [t["value"] for t in r["tiles"]] == ["Marcus −64", "Marcus +158", "Marcus ✓"]
    r = v2data.final_r1("Dana", "Jordan", "b", "Jordan +32", None, "", "")
    assert r["close_bar"] is None and r["close_cap"] == "No closing line that week"
    assert [t["value"] for t in r["tiles"]] == ["No line", "Jordan +32", "—"]
    assert v2data.final_r1("Dana", "Jordan", "", "Tied", [50.0, 50.0], "Pick’em", "")["res"] == \
        {"a": "Tied", "b": "Tied"}
    assert v2data.final_r1("Dana", "Jordan", "a", "Dana +20", [40.0, 60.0], "Jordan −20", "push")[
        "tiles"][2]["value"] == "Push"


def test_the_next_week_card_and_the_upcoming_card(syn):
    p, vm, h = syn
    nw = p["v2"]["next_week"]
    sec = _screen(h, "matchups")
    sec = sec[sec.index('data-section="next"'):]
    for i, c in enumerate(nw["cards"]):
        card = re.search(rf'<div class="lh-card v2-mcard v2-nxcard" data-next="{c["id"]}"[^>]*data-ord="{i}">(.*?)'
                         r'Preview &rsaquo;', sec, re.S).group(1)
        assert card.count("startable games") == 2
        for s in ("a", "b"):
            assert f'>{c[s]["starts"]}</span>' in card and f'>{c[s]["light"]} light</span>' in card
        # a light day count above 0 is an amber chip (rule A.11)
        assert ("v2-bchip--light" in card) == any(c[s]["light"] != "0" for s in ("a", "b"))
    # an upcoming week (the week picker): the same shape, no bar; "no line yet"
    fc = page.upcoming_mcard({"id": "w11-0", "href": "#/matchups/w11-0", "title": "x", "mgrs": "Dana|Marcus",
                              "sides": [{"team": vm["teams"][2], "name": "Pick & Roll Call", "manager": "Dana",
                                         "record": "1-2", "starts": "44", "light": "2"},
                                        {"team": vm["teams"][0], "name": "Glass Cannons", "manager": "Marcus",
                                         "record": "3-0", "starts": "45", "light": "1"}]}, 0)
    assert "lh-winbar" not in fc and fc.count("startable games") == 2 and ">44</span>" in fc and ">2 light</span>" in fc
    assert "Each night, projected" in fc and "Preview &rsaquo;" in fc
    up = page._future_week({"title": "Week 11 · Dec 14–20", "cards": [], "note": ""})
    assert '<h2 class="lh-eyebrow">Week 11</h2>' in up and "Dec 14–20 &middot; no line yet" in up


def test_an_upcoming_cards_numbers_are_team_schedules():
    sched = {"Dana": {"panes": [{"w": 11, "tiles": [{"k": "starts", "v": "44"},
                                                    {"k": "days", "v": "2 / 0", "parts": ["2", "0"]}]}]}}
    assert view._week_counts(sched, "Dana", "11") == {"starts": "44", "light": "2", "over": "0"}
    assert view._week_counts(sched, "Dana", "12")["starts"] == "—"


# =============================================================================
# the viewer's game first (rule B.1)
# =============================================================================

def test_the_published_order_is_the_engines_and_every_card_carries_its_managers(syn):
    p, vm, h = syn
    home = _screen(h, "home")
    ids = re.findall(r'data-matchup="(w9-\d)" data-mgr="([^"]+)" data-ord="(\d)"', home)
    assert ids == [(mu["id"], f'{mu["a"]}|{mu["b"]}', str(i)) for i, mu in enumerate(p["v2"]["matchups"])]
    m = _screen(h, "matchups")
    assert re.findall(r'data-last="(w8-\d)" data-mgr="[^"]+" data-ord="(\d)"', m) == [("w8-0", "0"), ("w8-1", "1")]
    assert len(re.findall(r'class="lh-card v2-mcard v2-nxcard" data-next="[^"]+" data-mgr="[^"]+" data-ord=', m)) == 2
    assert "Your game" not in h                         # Nick 12-12: "just put your game first, no label"
    assert "ownFirst(document)" in page.PAGE_JS and "window.ownFirst(past)" in page.pbx.JS


def _own_first_src() -> str:
    js = page.PAGE_JS
    i = js.index("function ownFirst(root){")
    j = js.index("window.ownFirst=ownFirst;")
    return js[i:j]


OWN_JS = r"""
// a few lines of DOM: an element with attributes, children and insertBefore
function El(attrs){this.a=attrs||{};this.children=[];this.parentNode=null;}
El.prototype.getAttribute=function(k){return k in this.a?this.a[k]:null;};
El.prototype.hasAttribute=function(k){return k in this.a;};
El.prototype.insertBefore=function(n,ref){var i=this.children.indexOf(n);if(i>=0){this.children.splice(i,1);}
  var j=ref?this.children.indexOf(ref):-1;if(j<0){this.children.push(n);}else{this.children.splice(j,0,n);}n.parentNode=this;};
Object.defineProperty(El.prototype,'nextSibling',{get:function(){var s=this.parentNode.children;return s[s.indexOf(this)+1]||null;}});
function sec(cards){var p=new El({});p.insertBefore(new El({h:1}),null);
  cards.forEach(function(c,i){p.insertBefore(new El({'data-mgr':c,'data-ord':String(i)}),null);});
  p.insertBefore(new El({note:1}),null);return p;}
var secs=JSON.parse(process.argv[2]).map(sec);
var root={querySelectorAll:function(){var out=[];secs.forEach(function(p){p.children.forEach(function(c){if(c.hasAttribute('data-mgr')){out.push(c);}});});return out;}};
var VIEWER='';
SRC
var out={};
JSON.parse(process.argv[3]).forEach(function(v){VIEWER=v;ownFirst(root);
  out[v||'-']=secs.map(function(p){return p.children.map(function(c){return c.getAttribute('data-mgr')||(c.a.h?'H':'N');});});});
console.log(JSON.stringify(out));
"""


def test_own_game_first_for_each_viewer_and_none(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed here")
    f = tmp_path / "own.js"
    f.write_text(OWN_JS.replace("SRC", _own_first_src()), encoding="utf-8")
    lists = [["Marcus|Tyler", "Dana|Jordan"], ["Dana|Jordan", "Marcus|Tyler"], ["Tyler|Marcus", "Jordan|Dana"]]
    viewers = ["Dana", "Marcus", "", "Tyler", "Jordan", "", "Nobody"]
    r = subprocess.run([node, str(f), json.dumps(lists), json.dumps(viewers)], capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    def want(cards, v):
        mine = [c for c in cards if v and v in c.split("|")]
        return ["H"] + mine + [c for c in cards if c not in mine] + ["N"]
    for v in viewers:
        assert out[v or "-"] == [want(c, v) for c in lists], (v, out[v or "-"])
    # nobody picked (after a pick): back to the engine's order, the heading and the note in place
    assert out["-"] == [["H"] + c + ["N"] for c in lists]


def test_the_reorder_never_sorts_or_compares_values():
    src = _own_first_src()
    assert ".sort(" not in page.PAGE_JS and "data-ord" in src


# =============================================================================
# the recount (handoff s.3)
# =============================================================================

def test_recount_this_weeks_nights_add_up_to_the_score(syn):
    p, vm, h = syn
    for c, mu in zip(p["matchups"]["cards"], p["v2"]["matchups"]):
        banked = [n for n in mu["nights"] if n["k"] == "b"]
        for s in ("a", "b"):
            assert f'{sum(n[s] for n in banked):,.1f}' == c[s]["now"]
        for n in banked:                                # the margin on top: the two printed scores (DEC1: one decimal)
            ra, rb = float(f'{n["a"]:.1f}'), float(f'{n["b"]:.1f}')
            assert n["top"] == (f"+{abs(ra - rb):,.1f}" if ra != rb else ("even" if ra else ""))
            assert n["top_m"] == (mu["a"] if ra > rb else mu["b"] if rb > ra else "")
        for n in mu["nights"]:
            if n["k"] == "p" and (n.get("sa") or n.get("sb")):
                assert n["top"] == f'{n["sa"]}·{n["sb"]}'
        # the chart prints each night's strings as made
        pg = _screen(h, f'matchups/{mu["id"]}')
        assert pg.count('class="v2-nt-n') == len(mu["nights"])
        for n in mu["nights"]:
            assert f'data-bx-go="{n["iso"]}"' in pg


def test_recount_last_weeks_margin_and_covered(syn):
    p, vm, h = syn
    for lc in p["v2"]["last"]["cards"]:
        fa, fb = _num(lc["score_a"]), _num(lc["score_b"])
        lead = lc["a"] if fa > fb else lc["b"]
        assert lc["margin"] == f"{lead} +{abs(fa - fb):,.1f}"
        assert lc["r1"]["tiles"][1]["value"] == lc["margin"]
        nights = lc["nights"]
        assert f'{sum(n["a"] for n in nights):,.1f}' == lc["score_a"]
        assert f'{sum(n["b"] for n in nights):,.1f}' == lc["score_b"]


@pytest.mark.parametrize("sa,fa,fb,want", [
    (-64.0, 1702, 1544, "Marcus"),     # won by 158, the spread 64: the favourite covered
    (-64.0, 1600, 1536, "push"),       # exactly 64
    (-64.0, 1600, 1550, "Tyler"),      # won by 50, short: the underdog covered
    (-64.0, 1500, 1550, "Tyler"),      # an upset
    (64.0, 1500, 1550, "Marcus"),      # Tyler the favourite by 64, won by 50: short, the underdog covered
    (0.0, 1500, 1550, "Tyler"),        # a pick'em: the winner
    (0.0, 1500, 1500, ""),             # a pick'em, tied
])
def test_covered_is_the_one_rule_and_line_verdict_agrees(sa, fa, fb, want):
    close = {"manager_a": "Marcus", "manager_b": "Tyler", "spread_a": sa, "spread_b": -sa,
             "win_prob_a": 61.0 if sa < 0 else 39.0, "win_prob_b": 39.0 if sa < 0 else 61.0}
    cv = v2data.cover(close, "Marcus", "Tyler", fa, fb)
    assert cv["covered"] == want
    _text, verdict = v2data.line_verdict(close, "Marcus", "Tyler", fa, fb)
    if want == "push":
        assert verdict.startswith("Push")
    elif cv["fav"] is not None and want == cv["fav"]:
        assert "covered" in verdict
    elif cv["fav"] is not None:
        assert "short of the spread" in verdict or verdict.startswith(("Upset", "Tied"))
    # the same orientation either way round
    flip = dict(close, manager_a="Tyler", manager_b="Marcus", spread_a=-sa, spread_b=sa,
                win_prob_a=close["win_prob_b"], win_prob_b=close["win_prob_a"])
    assert v2data.cover(flip, "Marcus", "Tyler", fa, fb)["covered"] == want


def test_recount_next_weeks_cards_against_team_schedule(syn):
    p, vm, h = syn
    nw = p["v2"]["next_week"]
    for c in nw["cards"]:
        for s in ("a", "b"):
            side = c[s]
            pane = next(pn for pn in p["v2"]["sched"]["teams"][side["m"]]["panes"] if pn["w"] == nw["week"])
            tl = {t["k"]: t for t in pane["tiles"]}
            assert side["starts"] == tl["starts"]["v"]
            assert [side["light"], side["over"]] == tl["days"]["parts"]
            assert side["out_n"] == str(len(side["injuries"]))
            # the days' strip (day_fill's kinds, the one definition): light and overflow days
            strip = pane["strip"]
            assert side["light"] == str(sum(1 for x in strip if x["kind"] == "light"))
            assert side["over"] == str(sum(1 for x in strip if x["kind"] == "over"))


def test_early_spread_and_moneyline_are_the_early_looks():
    from modules.simulator_betting import probability_to_american_odds as ml
    from modules.hub_state import _odds
    assert _odds(ml(0.60)) == "−150" and _odds(ml(0.40)) == "+150"


# =============================================================================
# next week's Preview: the bars' numbers count the starts (rule B.3)
# =============================================================================

def test_the_preview_counts_starts_amber_when_light(syn):
    p, vm, h = syn
    n_light = n_over = n_count = 0
    for m, t in p["v2"]["sched"]["teams"].items():
        for pn in t["panes"]:
            for x in pn["strip"]:
                if x["off"]:
                    assert x["lab"] == "" and x["lab_k"] == ""
                elif x["i"]:
                    assert x["lab"] == f'+{x["i"]}' and x["lab_k"] == "i"       # overflow: unchanged
                    n_over += 1
                else:
                    assert x["lab"] == rng(x["s"], x["s"] + x["q"])               # the starts, filled
                    assert x["lab_k"] == ("l" if x["kind"] == "light" else "")
                    n_light += x["lab_k"] == "l"
                    n_count += 1
    assert n_light and n_over and n_count
    nx = _screen(h, "matchups/next/0")
    assert 'class="v2-sn v2-sn-l"' in nx and 'class="v2-sn v2-sn-e"' not in nx
    assert ".v2-sn-l{color:var(--status-q)}" in page_sched.CSS
    # the header: one eyebrow with its InfoTip and the dates; the early look as chips; label-style tiles
    assert re.search(r'<h2 class="lh-eyebrow">Next week · Week \d+</h2><span class="lh-info">', nx)
    assert "early look</span>" in nx and nx.count('<span class="lh-label">Startable</span>') == 2
    assert "v2-stile" not in nx


# =============================================================================
# each night's paragraph kept, read and shown newest first
# =============================================================================

def _para(night, text, ba=500.0, bb=480.0):
    return {"head": "Tonight's update · x", "text": text, "framing": "close", "night": night,
            "f": {"ba": ba, "bb": bb, "wa": 60.0, "wb": 40.0, "pa": 55.0, "pb": 45.0}}


def test_the_night_file_keeps_every_night_of_this_week_and_last(tmp_path):
    (tmp_path / "output").mkdir()
    hm.write_night(tmp_path, {"week": 9, "league_day": "2026-12-01", "paras": {"Dana|Jordan": _para("2026-11-30", "one")}},
                   run_id="r1")
    hm.write_night(tmp_path, {"week": 9, "league_day": "2026-12-02", "paras": {"Dana|Jordan": _para("2026-12-01", "two")}},
                   run_id="r2")
    hm.write_night(tmp_path, {"week": 9, "league_day": "2026-12-02",                 # a rerun of the same night
                              "paras": {"Dana|Jordan": _para("2026-12-01", "two again")}}, run_id="r3")
    st = hm.read_night(tmp_path)
    assert st["schema"] == 2 and st["paras"]["Dana|Jordan"]["text"] == "two again"       # the latest, as before
    assert [p["text"] for p in hm.night_history(st, 9, "Dana", "Jordan")] == ["two again", "one"]
    assert hm.stored_para(st, 9, "Dana", "Jordan")["text"] == "two again"
    # two weeks on, week 9 drops (this week and last week are kept)
    hm.write_night(tmp_path, {"week": 10, "league_day": "2026-12-08", "paras": {"Dana|Jordan": _para("2026-12-07", "w10")}},
                   run_id="r4")
    assert set(hm.read_night(tmp_path)["history"]) == {"9", "10"}
    hm.write_night(tmp_path, {"week": 11, "league_day": "2026-12-15", "paras": {"Dana|Jordan": _para("2026-12-14", "w11")}},
                   run_id="r5")
    assert set(hm.read_night(tmp_path)["history"]) == {"10", "11"}


def test_a_file_from_before_r1_reads_as_its_one_night(tmp_path):
    (tmp_path / "output").mkdir()
    old = {"schema": 1, "run_id": "x", "week": 9, "league_day": "2026-12-02",
           "paras": {"Dana|Jordan": {"head": "Tonight's update · Wed 12-02", "text": "old", "framing": "close"}}}
    (tmp_path / "output" / "night_paragraph.json").write_text(json.dumps(old), encoding="utf-8")
    st = hm.read_night(tmp_path)
    hist = hm.night_history(st, 9, "Dana", "Jordan")
    assert [p["text"] for p in hist] == ["old"] and hist[0]["legacy"]
    tl = v2data.timeline([st["paras"]["Dana|Jordan"]], hist, st["league_day"])
    assert [x["text"] for x in tl] == ["old"]                          # the same night once, no invented text
    v = v2data.timeline_view(tl, "Dana", "Jordan", None)
    assert v[0]["eyebrow"] == "Latest update" and v[0]["chips"] == []
    # the next nightly writes schema 2 and keeps the old night beside the new one
    hm.write_night(tmp_path, {"week": 9, "league_day": "2026-12-03", "paras": {"Dana|Jordan": _para("2026-12-02", "new")}},
                   run_id="r2")
    assert [p["text"] for p in hm.night_history(hm.read_night(tmp_path), 9, "Dana", "Jordan")] == ["new", "old"]


def test_the_timeline_is_newest_first_with_its_chips(syn):
    tl = v2data.timeline(
        [_para("2026-12-01", "Tuesday's."), {"head": "Monday's preview (newsletter line: Jordan −20)",
                                             "text": "A close one.", "line": "Jordan −20"},
         {"head": "", "text": "More of the preview."}],
        [_para("2026-11-30", "Monday's.", 250.0, 230.0), _para("2026-12-01", "Tuesday's, stored.")], "2026-12-02")
    # Nick 12-19: only the newest night, then Monday's preview (not every night in order)
    assert [x["kind"] for x in tl] == ["night", "preview"]
    assert [x.get("text") for x in tl[:1]] == ["Tuesday's."]       # this build's night wins its night
    v = v2data.timeline_view(tl, "Dana", "Jordan", ("30", "29"))
    assert [x["eyebrow"] for x in v] == ["Tue Dec 1", "Monday’s preview"]
    assert [c["t"] for c in v[0]["chips"]] == ["Dana +20.0", "Dana 60.0% ▲ 5.0", "Starts left 30 · 29"]
    assert v[0]["chips"][0]["m"] == "Dana" and v[0]["chips"][1]["dir"] == "up"
    assert v[1]["texts"] == ["A close one.", "More of the preview."]
    assert v[1]["chips"] == [{"t": "Newsletter line: Jordan −20", "m": "", "dir": ""}]
    # a finished week: its Final and the preview, no nights
    tf = v2data.timeline([{"head": "Final", "text": "It ended.", "night": "2026-12-06"}, _para("2026-12-05", "Sat.")]
                         + [{"head": "Monday's preview (newsletter line: Jordan −20)", "text": "Close.", "line": "Jordan −20"}],
                         [_para("2026-12-04", "Fri.")], "2026-12-07")
    assert [x["kind"] for x in tf] == ["final", "preview"]
    # on the page: the managers' names in their colours, newest first, the preview last
    p, vm, h = syn
    pg = _screen(h, "matchups/w9-1")
    tl_html = pg[pg.index('data-section="timeline"'):]
    kinds = re.findall(r'data-blurb="(\w+)"', tl_html)
    assert kinds[0] == "night" and kinds[-1] == "preview"
    assert re.search(r'<(?:b|span) class="(?:lh-team-text|v2-mgr) lh-t-orange">Dana</', tl_html)      # NB3: names.paint's


def test_the_win_chip_is_the_viewers_side_in_his_game(syn):
    """Nick 12-14 (as mocked): a blurb's win chance chip is the viewer's own
    side's in his game ("Dana 48% \u25bc 1"); the favorite's for anyone else and
    with nobody picked. Both are printed; the viewer CSS picks one."""
    tl = v2data.timeline([_para("2026-12-01", "Tuesday's.")],
                         [_para("2026-11-30", "Monday's.", 250.0, 230.0)], "2026-12-02")
    v = v2data.timeline_view(tl, "Dana", "Jordan", None)
    wc = v[0]["chips"][1]
    assert wc["t"] == "Dana 60.0% \u25b2 5.0" and wc["m"] == ""
    assert wc["sides"]["Dana"] == {"t": "Dana 60.0% \u25b2 5.0", "dir": "up"}
    assert wc["sides"]["Jordan"]["t"].startswith("Jordan 40.0%") and wc["sides"]["Jordan"]["dir"] == "down"
    h = page._chips([wc], {"Dana": {"cls": "x"}, "Jordan": {"cls": "y"}})
    assert 'class="v2-bchip v2-wc-fav v2-bchip--up" data-wc-of="|Dana|Jordan|">Dana 60.0% \u25b2 5.0<' in h
    assert 'data-m="Jordan">Jordan 40.0%' in h and 'v2-wc-v v2-bchip--down' in h
    css = page.viewer_css(["Dana", "Jordan", "Marcus"])
    assert ".v2-wc-v{display:none}" in css
    assert '#hub[data-viewer="Jordan"] .v2-wc-v[data-m="Jordan"]{display:inline-flex}' in css
    assert '#hub[data-viewer="Jordan"] .v2-wc-fav[data-wc-of*="|Jordan|"]{display:none}' in css
    # Marcus (not in this game) keeps the favorite's: no rule hides it for him
    assert '.v2-wc-fav[data-wc-of*="|Marcus|"]' in css and "|Dana|Jordan|".find("|Marcus|") < 0
    p, vm, hh = syn
    pg = _screen(hh, "matchups/w9-1")
    tl_html = pg[pg.index('data-section="timeline"'):]
    if "v2-wc-fav" in tl_html:                     # the synthetic week has a win chance on its nights
        assert tl_html.count("v2-wc-v") == 2 * tl_html.count("v2-wc-fav")


def test_a_moves_print_follows_rule_a1():
    # DEC1 (12-18): one decimal (text.pct_move1, text.share1; pct_move and pct0 retired)
    assert v2data.pct_move1(3.04) == ("▲ 3.0", "up") and v2data.pct_move1(-0.44) == ("▼ 0.4", "down")
    assert v2data.pct_move1(0.02) == ("", "flat")
    assert [v2data.share1(x) for x in (0.0, 0.4, 1.0, 48.5, 99.2, 99.7, 100.0)] == \
        ["0.0%", "0.4%", "1.0%", "48.5%", "99.2%", "99.7%", "100.0%"]


# =============================================================================
# the Summary, Home and the first load
# =============================================================================

def test_the_summary_has_the_chart_the_timeline_and_whos_missing_and_no_starts_left_card(syn):
    p, vm, h = syn
    pg = _screen(h, "matchups/w9-0")
    sm = pg[pg.index('data-pane-of="summary"'):pg.index('data-pane-of="win"')]
    order = [sm.index(k) for k in ('data-section="nights"', 'data-section="timeline"', "Who&#x27;s missing"
                                   if "Who&#x27;s missing" in sm else "Who's missing")]
    assert order == sorted(order)
    assert ">Starts left</h2>" not in sm
    assert 'aria-label="What The week, night by night means"' in sm
    assert ">The week, night by night</h2>" in sm and "Tap a night for its box score." in sm


def test_home_has_no_teams_card_and_the_teams_tab_keeps_them(syn):
    p, vm, h = syn
    home = _screen(h, "home")
    assert 'data-section="teams"' not in home and "v2-tcard" not in home
    # R2a: the Teams tab is My team; with nobody picked it lists every team ("Whose team is this?")
    assert _screen(h, "teams").count('class="v2-mt-pick v2-tap') == len(p["v2"]["team_order"])


def test_this_weeks_matchup_pages_are_lazy_when_published():
    from modules.hub_v2 import publish
    vm = {"matchups": [{"route": "matchups/w9-0"}], "team_pages": [], "last": None, "next_week": None}
    assert "matchups/w9-0" in publish.lazy_routes(vm)
    assert "this week's matchup pages" in publish.LAZY_SCREENS
