"""R2a: My team, Front office and the Trade Center (claude/HANDOFF_R2A_MY_TEAM_TRADE_CENTER_2026-12-14.md;
the batch-2 mock Nick approved 12-13). Synthetic (the made-up league: Marcus, Tyler, Dana, Jordan;
tests/hub_v2_front_fixture.py) or a scratch league (tests/test_trade_block.py's).

  - My team: the tab, its route for each viewer and for none, the "Whose team is this?" list, the tab order,
    the other teams in the header, old links;
  - the Trade Center: its recount from the payload (the block against TRADE_BLOCK.json less players off the
    roster; the scouting numbers against their sources; the idea rows against the ideas file);
  - "Looking for": the phone entry, the GM, clear, the 80-character cap, a schema-1 file, the history row,
    the nightly upkeep;
  - Advice's line replaces the ideas card; the idea card's GM link never carries a send;
  - the parts: lazy, under the cap, the text audits and the fonts.
"""
from __future__ import annotations

import html as _html
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import hub_v2_front_fixture as FF                        # noqa: E402
import test_hub_v2 as H                                  # noqa: E402
from modules import gm_moves as gmm                      # noqa: E402
from modules import hub_state as hs                      # noqa: E402
from modules import phone_entries as pe                  # noqa: E402
from modules import trade_block as tb                    # noqa: E402
from modules import trade_ideas as ti                    # noqa: E402
from modules.hub_v2.text import hub_words                # noqa: E402
from modules.hub_v2 import (data as v2data, fonts, front_office as fo, ideas_card as ic, page,  # noqa: E402
                            page_advice as pa, publish, publish_check as PC, trade_center as tc, view)
from hub_names import plain                            # NB3: a name's color is tests/test_nb3_names.py's

LA = ZoneInfo("America/Los_Angeles")
NOW = datetime(2026, 12, 14, 10, 0, tzinfo=LA)
MGRS = ["Nick", "Hayden", "Benton", "Garrett"]          # the config's managers (the scratch league)
ROSTERS = {"Nick": ["Coby White", "Derrick White", "Nikola Jokic"],
           "Hayden": ["Jayson Tatum", "Kyrie Irving"],
           "Benton": ["Victor Wembanyama", "Klay Thompson"],
           "Garrett": ["Zion Williamson", "Paolo Banchero", "Tyler Herro"]}


@pytest.fixture(scope="module")
def syn():
    p = FF.add_front(H.synth_payload())
    vm = view.build(p, mode="preview", now=H.GEN + timedelta(hours=2))
    return p, vm, fo.parts_html(vm), page.render(vm)


def _card(h, key):
    i = h.index(f'data-fo-card="{key}"')
    j = h.find("data-fo-card=", i + 10)
    return h[i:] if j < 0 else h[i:j]


def _screen(h, route):
    m = re.search(rf'<section class="v2-screen" data-route="{re.escape(route)}"[^>]*>(.*?)</section>\s*(?:<section '
                  r'class="v2-screen"|<template|</main>)', h, re.S)
    return m.group(1)


def _league(tmp_path, rosters=None):
    b = tmp_path / "lg"
    (b / "config").mkdir(parents=True)
    (b / "output").mkdir()
    (b / "config" / "ROSTERS.json").write_text(json.dumps({"rosters": rosters or ROSTERS}))
    return b


def _apply(base, title, issue=1, now=NOW):
    return tb.apply(base, pe.parse_title(title, MGRS), issue=issue, created_at=now, now=now)


def _file(base):
    return json.loads((base / tb.PATH).read_text(encoding="utf-8"))


# =============================================================================
# My team: the tab, the route, the list, the tabs
# =============================================================================

def test_teams_is_my_team_and_nobody_picked_lists_every_team(syn):
    p, vm, _parts, h = syn
    assert ("teams", "My team") in [(t["key"], t["label"]) for t in vm["tabs"]]
    nav = re.search(r'<nav class="lh-tabbar".*?</nav>', h, re.S).group(0)
    assert ">My team<" in nav and ">Teams<" not in nav and 'href="#/teams" data-tab="teams"' in nav
    scr = _screen(h, "teams")
    assert "Whose team is this?" in scr and "v2-tcard" not in scr
    rows = re.findall(r'<button type="button" class="v2-mt-pick v2-tap [^"]+" data-me-pick="([^"]+)" data-mt-go="1"', scr)
    assert rows == [tp["m"] for tp in vm["team_pages"]] and sorted(rows) == sorted(FF.MGRS)
    for tp in vm["team_pages"]:                         # each row: his team, his name and record (the list's words)
        assert (f'<span class="lh-mrow__name">{_html.escape(tp["team"]["team"], quote=False)}</span>'
                f'<span class="lh-sub">{tp["m"]} &middot; {tp["record"]}</span>') in plain(scr)
    assert 'aria-controls' in scr and "Pick yours once" in scr


def test_the_router_opens_the_viewers_team_on_front_office_and_old_links_keep_working(syn):
    js = page.script()
    # #/teams with a team picked: his team's page, on Front office (and the address says so)
    assert ("if(r==='teams'&&VIEWER&&document.querySelector('.v2-screen[data-route=\"teams/'+VIEWER+'\"]')){"
            in js)
    assert "history.replaceState(null,'','#/teams/'+encodeURIComponent(VIEWER)+'/front');" in js
    assert "want='teams/'+VIEWER;seen['team']='front';" in js
    # a pick on My team's list (or the header's, while the list shows) opens the picked team
    assert "t.hasAttribute('data-mt-go')" in js and "route();" in js
    # old links: #/teams/<m> and its tab forms still land on the team page
    for tab in ("front", "stats", "schedule"):
        assert f"parts[2]==='{tab}'" in js
    assert "/^(roster|keepers|moves)$/.test(parts[2]||'')" in js
    _p, _vm, parts, h = syn
    rt = PC.routes(h + "".join(parts.values()))
    assert rt["unresolved"] == [], rt["unresolved"]
    for m in FF.MGRS:
        for tail in ("", "/front", "/front/trade", "/roster", "/schedule", "/stats", "/keepers", "/moves"):
            assert PC.routes(h + f'<a href="#/teams/{m}{tail}">x</a>')["unresolved"] == [], tail


def test_my_teams_tabs_run_front_office_first_as_a_scrolling_row(syn):
    _p, vm, _parts, h = syn
    assert page.TEAM_TABS == [("front", "Front office"), ("roster", "Roster"), ("schedule", "Schedule"),
                              ("stats", "Stats"), ("keepers", "Keepers"), ("moves", "Moves")]
    for m in FF.MGRS:
        scr = re.search(rf'<section class="v2-screen" data-route="teams/{m}" hidden>.*?</section>\n', h, re.S).group(0)
        seg = re.search(r'data-seg="team">(.*?)</div>', scr).group(1)
        assert re.findall(r'data-pane="(\w+)" aria-selected="(\w+)">([^<]+)<', seg) == [
            ("front", "true", "Front office"), ("roster", "false", "Roster"), ("schedule", "false", "Schedule"),
            ("stats", "false", "Stats"), ("keepers", "false", "Keepers"), ("moves", "false", "Moves")]
        panes = dict(re.findall(r'<div class="v2-pane" data-pane-of="(\w+)"( hidden)?', scr))
        assert panes["front"] == "" and all(panes[k] == " hidden" for k in panes if k != "front")
        # the other teams: a monogram each, opening that team (the script keeps the tab)
        others = re.findall(r'<a class="v2-oteam v2-tap" href="#/teams/([^"]+)" aria-label="([^"]+)">', scr)
        assert [o for o, _ in others] == [x for x in FF.MGRS if x != m]
        assert "v2-topbar" not in scr and "data-detail" not in scr.split(">", 1)[0]     # a tab root
    assert re.search(r'\.lh-seg\[data-seg="team"\]\{display:flex;overflow-x:auto', fo.PAGE_CSS)
    assert "mask-image" in fo.PAGE_CSS                                                # the right-edge fade (A.12)


@pytest.mark.slow
def test_in_jsdom_my_team_opens_the_viewers_team_or_the_list(tmp_path):
    """The published hub in jsdom (tests/js/shell_v2.js; skipped where jsdom isn't installed)."""
    import test_hub_switch as HS
    base = tmp_path / "pub"
    base.mkdir()
    p = HS._v2_world(base, keep_cards=True)
    out = base / "_to_delete" / "j" / "publish"
    publish.build(base, p, HS.PASS, salt=HS.SALT, out_dir=out, iterations=1000, terms=HS.T2.TERMS, now=HS.GEN,
                  pictures=[])
    for v in p["v2"]["team_order"]:
        r = HS._shell(out, {"hash": "#/teams", "viewer": v})
        assert r["screen"] == [f"teams/{v}"] and r["hash"] == f"#/teams/{v}/front" and "front" in r["selected"], r
    r = HS._shell(out, {"hash": "#/teams", "viewer": ""})
    assert r["screen"] == ["teams"] and r["hash"] == "#/teams", r
    r = HS._shell(out, {"hash": "#/teams/" + p["v2"]["team_order"][1], "viewer": p["v2"]["team_order"][0]})
    assert r["screen"] == ["teams/" + p["v2"]["team_order"][1]] and "front" in r["selected"], r   # an old link


# =============================================================================
# the Trade Center: the recount (s.3)
# =============================================================================

def test_the_block_is_trade_block_json_less_players_off_the_roster(tmp_path):
    base = _league(tmp_path)
    _apply(base, "Block: Garrett selling", 1)
    _apply(base, "Block: Garrett untouchable Zion Williamson", 2)
    _apply(base, "Block: Garrett on the block Tyler Herro, Paolo Banchero", 3)
    _apply(base, "Block: Hayden on the block Kyrie Irving", 4)
    _apply(base, "Block: Hayden looking for a center who plays Mondays", 5)
    stored = _file(base)
    rosters = dict(ROSTERS, Garrett=["Zion Williamson", "Tyler Herro"])             # Banchero traded away tonight
    view_ = hs.trade_block_view(tb.current(base, rosters), [{"manager": m, "team": f"Team {m}"} for m in MGRS],
                                {m: {"players": [{"name": n, "pos": "PG", "nba": "AAA"} for n in v]}
                                 for m, v in rosters.items()}, date(2027, 3, 4), NOW.date())
    model = tc.block(view_, MGRS)
    for b in model:
        want = [(e["player"], tb.LIST_LABEL[lst]) for lst in tb.LISTS for e in stored["teams"][b["m"]][lst]
                if e["player"] in rosters[b["m"]]]                                   # the file, less who's gone
        assert [(r["name"], r["list"]) for r in b["rows"]] == want
        assert b["stance"] == tb.MODE_LABEL[stored["teams"][b["m"]]["mode"]]
        lf = stored["teams"][b["m"]]["looking_for"]
        assert b["looking"] == (lf["text"] if lf else "")
        assert b["empty"] == ("" if want else "Nothing listed.")
    g = next(b for b in model if b["m"] == "Garrett")
    assert [r["sub"] for r in g["rows"]] == ["PG · AAA · since Dec 14", "PG · AAA · since Dec 14"]
    assert next(b for b in model if b["m"] == "Hayden")["looking_since"] == "since Dec 14"


def test_the_scouting_numbers_are_their_sources(syn):
    p, _vm, parts, _h = syn
    inp = FF.inputs(p)
    held = {}                                                       # an independent count of the made-up tracker
    for y, d in FF.PICKS["drafts"].items():
        for r in (1, 2):
            for o in FF.MGRS:
                own = next((x["owner"] for x in d["changed_hands"] if x["round"] == r and x["from"] == o), o)
                held.setdefault(own, []).append((int(y), r, o))
    assert tc.picks_held(FF.PICKS, FF.MGRS, 2) == {m: held[m] for m in FF.MGRS}
    for m in FF.MGRS:
        model = p["v2"]["front"]["teams"][m]["tc"]
        assert [s["m"] for s in model["scout"]] == [o for o in FF.MGRS if o != m]          # the other three
        for s in model["scout"]:
            o = s["m"]
            row = next(r for r in inp["standings"] if r["m"] == o)
            assert s["standing"] == f'{fo.ORD[int(row["rank"])]} · {row["record"]}'
            assert s["odds"] == v2data.chance1(inp["odds"][o]["title"])
            assert s["adds"] == str(p["v2"]["teams"][o]["adds_left"])
            assert s["status"] == p["team_status"]["teams"][o]["label"]
            tops = [inp["tstats"][o][k]["label"] for k in fo.RANK_KEYS
                    if k in inp["tstats"][o] and inp["tstats"][o][k].get("tone") == "top"]
            assert s["strong"] == ("—" if not tops else ", ".join(tops[:2]) + (f" and {len(tops) - 2} more" if len(tops) > 2 else ""))
            fit = (p["v2"]["sched"]["teams"].get(o) or {}).get("fit")
            assert s["short"] == ("No position" if not fit else
                                  f'{", ".join(x for x, _n in fit["seats"])} ({fit["lost"]} start{"s" if fit["lost"] != 1 else ""})')
            c = plain(_card(parts[m], "trade"))
            assert f'data-tc-scout="{o}"' in c and _html.escape(s["picks"], quote=False).replace("'", "&#x27;") in c
    dana = next(s for s in p["v2"]["front"]["teams"]["Marcus"]["tc"]["scout"] if s["m"] == "Dana")
    jordan = next(s for s in p["v2"]["front"]["teams"]["Marcus"]["tc"]["scout"] if s["m"] == "Jordan")
    assert dana["picks"] == "2027 1st, 1st (Jordan's), 2nd · 2028 1st, 2nd"
    assert jordan["picks"] == "2027 2nd · 2028 1st, 2nd"                              # his 2027 1st is Dana's


def test_the_idea_rows_are_the_ideas_file(syn):
    p, vm, parts, _h = syn
    cur = FF.ideas_cur()
    for m in FF.MGRS:
        c = plain(_card(parts[m], "trade"))
        rows = re.findall(r'<details class="tc-idea" data-ti-idea="([^"]+)">', c)
        assert rows == [x["id"] for x in cur["teams"][m]["ideas"]]
        for x in cur["teams"][m]["ideas"]:
            card = x["cards"][m]
            assert card["cols"][0] == m                                            # from his side
            assert _html.escape(" · ".join(card["sides"]), quote=False) in c       # the swap: the card's own lines
            for sd, line in zip(ti.team_view(cur, m)["ideas"][[y["id"] for y in cur["teams"][m]["ideas"]].index(x["id"])]["sides"],
                                card["sides"]):
                assert f'{sd["m"]} gets ' + (" + ".join(sd["items"]) or "nothing") == line   # split, then joined back
            o = x["b"] if x["a"] == m else x["a"]
            for w in (x["why"][m], x["why"][o]):
                assert _html.escape(hub_words(w), quote=False) in c              # R4a: "wk 8" is "Wk 8" (rule A.10)
        if not cur["teams"][m]["ideas"]:
            assert _html.escape(cur["teams"][m]["note"], quote=False) in c


def test_the_trade_center_header_block_scouting_ideas_and_footnote_in_that_order(syn):
    p, _vm, parts, _h = syn
    for m in FF.MGRS:
        c = _card(parts[m], "trade")
        assert "Trade Center" in c and "Deadline Thu Mar 4" in c
        assert c.index('data-tc="block"') < c.index('data-tc="scout"') < c.index('data-tc="ideas"') \
            < c.index('data-fo-card-part="history"')
        assert sorted(re.findall(r'data-tc-team="([^"]+)"', c)) == sorted(FF.MGRS)        # every team, his too
        assert c.count("Nothing listed.") == 3                                          # Jordan lists one
        assert "Looking for</span>a guard who plays Mondays" in c
        assert "Offers" not in c and "offer" not in PC.visible_text(c).lower()          # T2 isn't live: no chip
        assert f"{(FF.DEADLINE - FF.TODAY).days} days left" in c
    tcm = tc.compose(dict(FF.inputs(H.synth_payload()), today=FF.DEADLINE + timedelta(days=1)), "Marcus",
                     {"rows": [], "line": "", "last": "", "note": "No trades in this league yet."})
    assert tcm["chips"] == ["The trade deadline has passed"]


# =============================================================================
# "Looking for": phone, GM, clear, the cap, schema 1, history, upkeep
# =============================================================================

def test_the_phone_entry_round_trips_and_caps_at_80(tmp_path):
    p = pe.parse_title("block: hayden LOOKING FOR  a big who plays Mondays", MGRS)
    assert p == {"kind": "block", "manager": "Hayden", "mode": None, "players": [], "action": "looking",
                 "text": "a big who plays Mondays"}
    assert pe.format_title(p) == "Block: Hayden looking for a big who plays Mondays"
    for t in ("Block: Hayden looking for a big who plays Mondays", "Block: Hayden looking for clear"):
        assert pe.format_title(pe.parse_title(t, MGRS)) == t
    assert pe.parse_title("Block: Hayden looking for CLEAR", MGRS)["text"] is None
    assert pe.parse_title("Block: Hayden looking for " + "x" * 80, MGRS)["text"] == "x" * 80
    with pytest.raises(pe.TitleRefused, match="at most 80 characters; this one has 81"):
        pe.parse_title("Block: Hayden looking for " + "x" * 81, MGRS)
    with pytest.raises(pe.TitleRefused, match="says nothing"):
        pe.parse_title("Block: Hayden looking for", MGRS)
    assert "Block: <Manager> looking for <text>  (at most 80 characters)" in pe.FORMS
    assert "Block: <Manager> looking for clear" in pe.FORMS
    assert tb.LOOK_MAX == 80


def test_looking_for_sets_clears_refuses_and_writes_one_history_row_each(tmp_path):
    base = _league(tmp_path)
    ch = _apply(base, "Block: Benton looking for  a guard, Mondays!  ", 1)
    assert ch["action"] == "looking" and ch["text"] == "a guard, Mondays!" and ch["cause"] == \
        "trade block: Benton looking for a guard, Mondays!"
    f = _file(base)
    assert f["schema"] == 2 and f["teams"]["Benton"]["looking_for"] == {"text": "a guard, Mondays!", "set": "2026-12-14"}
    assert all(f["teams"][m]["looking_for"] is None for m in MGRS if m != "Benton")
    with pytest.raises(tb.BlockRefused, match="already looking for"):
        _apply(base, "Block: Benton looking for a guard, Mondays!", 2)
    _apply(base, "Block: Benton looking for clear", 3)
    assert _file(base)["teams"]["Benton"]["looking_for"] is None
    with pytest.raises(tb.BlockRefused, match="nothing to clear"):
        _apply(base, "Block: Benton looking for clear", 4)
    _apply(base, "Block: Benton looking for wings", 5)
    _apply(base, "Block: Benton clear", 6)                                       # "clear" takes it off too
    assert _file(base)["teams"]["Benton"] == {"mode": "neutral", "mode_set": "2026-12-14", "untouchable": [],
                                              "block": [], "looking_for": None}
    rows = tb.read_history(base)
    assert [r["action"] for r in rows] == ["looking", "looking", "looking", "clear"]
    assert all(r["schema"] == 2 and set(r["after"]) == {"Benton"} for r in rows)
    assert rows[0]["after"]["Benton"]["looking_for"]["text"] == "a guard, Mondays!" and \
        rows[1]["after"]["Benton"]["looking_for"] is None
    # the engine refuses over 80 too (a GM's text never went through the phone grammar's cap)
    with pytest.raises(tb.BlockRefused, match="at most 80"):
        tb.apply(base, {"kind": "block", "manager": "Benton", "action": "looking", "text": "y" * 81, "players": [],
                        "mode": None}, issue=7, created_at=NOW, now=NOW)


def test_a_schema_1_file_reads_as_no_line_and_the_next_write_is_schema_2(tmp_path):
    base = _league(tmp_path)
    old = {"schema": 1, "season": "2026-27",
           "teams": {m: {"mode": "neutral", "mode_set": None, "untouchable": [], "block": []} for m in MGRS}}
    old["teams"]["Nick"]["block"] = [{"player": "Coby White", "set": "2026-12-01"}]
    (base / tb.PATH).write_text(json.dumps(old))
    (base / tb.HISTORY).write_text(json.dumps({"schema": 1, "at": "2026-12-01T10:00:00-08:00", "action": "block",
                                               "before": {"Nick": dict(old["teams"]["Nick"], block=[])},
                                               "after": {"Nick": old["teams"]["Nick"]}, "moved": [],
                                               "by": "issue #1", "issue": 1}) + "\n")
    got = tb.load(base)
    assert got["schema"] == 2 and all(t["looking_for"] is None for t in got["teams"].values())
    assert tb.current(base, ROSTERS)["teams"]["Nick"]["looking_for"] is None
    assert len(tb.read_history(base)) == 1                                          # a schema-1 row still reads
    _apply(base, "Block: Nick looking for picks", 2)
    f = _file(base)
    assert f["schema"] == 2 and f["teams"]["Nick"]["block"] == old["teams"]["Nick"]["block"]
    assert set(f["teams"]["Hayden"]) == {"mode", "mode_set", "untouchable", "block", "looking_for"}
    bad = dict(f, teams=dict(f["teams"], Nick=dict(f["teams"]["Nick"], looking_for={"text": "z" * 81, "set": "2026-12-14"})))
    with pytest.raises(tb.TradeBlockError, match="looking_for"):
        tb.validate(bad)


def test_the_nightly_upkeep_keeps_the_line_and_only_touches_players(tmp_path):
    base = _league(tmp_path)
    _apply(base, "Block: Garrett on the block Tyler Herro", 1)
    _apply(base, "Block: Garrett looking for a point guard", 2)
    out = tb.upkeep(base, dict(ROSTERS, Garrett=["Zion Williamson", "Paolo Banchero"]), NOW.date(), NOW)
    assert out["removed"] == [{"manager": "Garrett", "player": "Tyler Herro", "list": "block"}]
    assert _file(base)["teams"]["Garrett"]["looking_for"] == {"text": "a point guard", "set": "2026-12-14"}


def test_the_gm_checks_and_applies_the_same_line(tmp_path):
    base = _league(tmp_path)
    c = gmm.check(base, "Hayden", "Block: Hayden looking for a big", [], now=NOW)
    assert c["verdict"] == "ok" and c["text"] == "Block: Hayden looking for a big"
    assert c["body"] == "trade block: looking for a big" and not (base / tb.PATH).exists()   # the dry run writes nothing
    r = {"id": "AbCdEfGhIjKlMnOpQrStUv", "code": "K7Q2", "manager": "Hayden", "kind": "block", "text": c["text"],
         "confirmed_at": NOW.isoformat(), "post_body": None}
    a = gmm.apply_receipt(base, r, NOW)
    assert a["verdict"] == "applied" and a["block"] == {"action": "looking", "players": [], "text": "a big"}
    assert a["post"].startswith("Hayden: trade block: looking for a big (now) · GM #K7Q2")
    assert _file(base)["teams"]["Hayden"]["looking_for"]["text"] == "a big"
    assert tb.read_history(base)[-1]["by"] == "GM #K7Q2"
    c2 = gmm.check(base, "Hayden", "Block: Hayden looking for clear", [], now=NOW)
    assert c2["verdict"] == "ok" and c2["body"] == "trade block: looking for clear"
    c3 = gmm.check(base, "Hayden", "Block: Hayden looking for " + "q" * 81, [], now=NOW)
    assert c3["verdict"] == "refused" and "at most 80" in c3["reason"]


def test_the_worker_accepts_the_looking_for_form():
    src = (ROOT / "deploy" / "gm-worker" / "src" / "moves.js").read_text(encoding="utf-8")
    assert "const LOOK_RE = /^looking for \\S[^\\u0000-\\u001f\\u007f<>]*$/iu;" in src
    assert "BODY_RE.test(body) || LOOK_RE.test(body)" in src
    assert '\\"looking for <what he wants, in his words, at most 80 characters>\\" / \\"looking for clear\\"' in src


# =============================================================================
# Advice links to the Trade Center; the idea card; the GM link never sends
# =============================================================================

def test_advice_keeps_one_line_where_the_ideas_card_was(syn):
    p, vm, parts, h = syn
    teams = vm["market"]["advice"]["teams"]
    assert sorted(teams) == sorted(FF.MGRS)
    for m in FF.MGRS:
        assert p["v2"]["market"]["advice"]["teams"][m]["ideas"] is not None         # the ideas are on file
        hh = pa.team_html(teams[m], lambda t: "")
        assert "data-ti-idea" not in hh and "ti-card" not in hh
        assert f'href="#/teams/{m}/front/trade">{pa.IDEAS_LINK}&nbsp;&rsaquo;</a>' in hh
    assert pa.IDEAS_LINK == "Trade ideas are in your Trade Center"
    assert ic.CSS not in pa.CSS and ".ti-idea" not in pa.CSS                       # the card's CSS left Advice
    assert all("data-ti-idea" in parts[m] for m in ("Marcus", "Dana", "Jordan"))   # the Trade Center has them


def test_the_idea_card_is_the_swap_the_helps_lines_the_numbers_and_the_gm_link(syn):
    p, vm, parts, _h = syn
    c = plain(_card(parts["Marcus"], "trade"))
    one = c[c.index('data-ti-idea="t1"'):c.index("</details></details>") if "</details></details>" in c else None]
    idea = ti.team_view(FF.ideas_cur(), "Marcus")["ideas"][0]
    assert one.index("ti-swap") < one.index("ti-help") < one.index('class="ti-nums"') < one.index("ti-gm")
    assert '<span class="lh-label">Marcus gets</span><b>Dana Guard</b>' in one
    assert '<span class="lh-label">Dana gets</span><b>Marcus Bench</b><b>Marcus Hurt</b>' in one
    assert "<summary>The numbers</summary>" in one and "Title odds" in one and "Schedule fit" in one
    gm = re.search(r'<a class="lh-link v2-tap ti-gm" data-ti-of="\|Marcus\|Dana\|" href="([^"]+)">', one).group(1)
    url, frag = _html.unescape(gm).split("#", 1)
    assert url == vm["gm_url"].split("#")[0] and frag.startswith("ask=")
    assert unquote(frag[len("ask="):]) == ti.ASK_HEAD + idea["request"]             # the trade's own request
    assert "send" not in frag.lower() and "&" not in frag                            # never a send, one value
    css = re.search(r"<style>(.*?)</style>", parts["Marcus"], re.S).group(1)
    assert ".ti-gm{display:none}" in css                                            # hidden unless a side views it
    assert '#hub[data-viewer="Dana"] .ti-gm[data-ti-of*="|Dana|"]{display:inline-flex}' in css
    # no GM address: no link
    bare = fo.parts_html(dict(vm, gm_url=None))["Marcus"]
    assert "ti-gm" not in bare.split("</style>", 1)[1]


def test_the_gm_page_fills_the_box_and_never_sends():
    app = (ROOT / "deploy" / "gm-worker" / "public" / "app.js").read_text(encoding="utf-8")
    body = app.split("function takeAsk() {", 1)[1].split("\n}\n", 1)[0]
    assert '$("ta").value = t;' in body and "setSend();" in body
    for bad in ("ask(", "submit", "requestSubmit", "click(", "/chat", "/price"):
        assert bad not in body, bad
    assert app.count("takeAsk();") == 2                                           # his chat, opened or new
    ask = (ROOT / "deploy" / "gm-worker" / "public" / "ask.js").read_text(encoding="utf-8")
    assert "export function askFromHash(hash)" in ask and "fetch" not in ask


# =============================================================================
# the parts: lazy, small, the audits, the fonts, the text rule
# =============================================================================

def test_the_parts_pass_the_audits_and_the_fonts(syn):
    _p, _vm, parts, _h = syn
    shown = {f"front {m}": h for m, h in parts.items()}
    assert fonts.audit(shown)["uncovered"] == []
    assert PC.champion_audit(shown) == [] and PC.rule_audit(shown) == []
    ta = PC.text_audit(shown)
    assert ta["object_hits"] == [] and ta["empty_hits"] == []
    for h in parts.values():
        css = re.search(r"<style>(.*?)</style>", h, re.S).group(1)
        assert not re.search(r"#[0-9a-fA-F]{3,6}\b", css) and not re.search(r"\d+px", css)
        # rule A.3: the InfoTip right after each card's title; A.5: the links in the footers
        for key in ("stand", "moves", "trade", "chart", "ranks", "weeks", "keepers"):
            c = _card(h, key)
            head = re.search(r'<div class="v2-fo-head"><span class="v2-fo-ti"><h2 class="lh-eyebrow">[^<]+</h2>'
                             r'<span class="lh-info">', c)
            assert head, key
            links = re.findall(r'<a class="lh-link[^"]*"', c.split("v2-mfoot")[0])
            assert links == [], (key, links)                                    # no way out above the footer


def test_the_first_load_carries_none_of_it_and_the_parts_stay_under_the_cap(tmp_path):
    p = FF.add_front(H.synth_payload())
    e = H._archive(tmp_path)
    p["v2"]["issue"]["file"] = e["enc"]
    rep = publish.build(tmp_path, p, H.PASS, salt=b"\x01" * 16, out_dir=tmp_path / "pub", iterations=1000,
                        terms=H.TERMS, now=H.GEN)
    fr = rep["front_parts"]
    assert fr["parts"] == 4 and fr["largest"] < publish.LAZY_CAP_BYTES, fr
    inner = publish.open_inner(H.PASS, json.loads(re.search(r'id="hub-bundle">(.*?)</script>',
                                                             (tmp_path / "pub" / "index.html").read_text(encoding="utf-8"),
                                                             re.S).group(1)))
    for x in ("data-fo-card", "tc-blocks", "data-ti-idea", "Scouting"):      # R4a: Market > Block says "Looking for" too
        assert x not in inner["page"], x
