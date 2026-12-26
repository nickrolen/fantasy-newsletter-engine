"""HUB-B (12-09): Market > Available at 50 rows, 10 a page, with page buttons
(Nick, 12-08); the minutes-trend chip on the player card (4a5 s.8); HB1's
payload trim (decision 2: the current page's own keys are not built under
hub.version "v2"; Value to you's values ride in the side file).
Synthetic (the made-up league: Marcus, Tyler, Dana, Jordan), plus read-only
real-state checks (slow, real) on the shared real build."""
import copy
import json
import math
import re
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

import league_state
import test_hub_v2 as TH
from test_hub_v2 import synth_payload, GEN, PASS, TERMS, FA_NAME, FA_KEY, MGRS

from modules import hub_state as HS, ratings
from modules.hub_v2 import (pager, page_market as PM, page, publish as v2pub, data as v2data, infotips,
                            players as P)

ROOT = Path(__file__).resolve().parents[1]


def _src(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")       # text first, then any parsing


# =============================================================================
# 1. Market > Available: 50 rows (the source), 10 a page (the page)
# =============================================================================

class _Av:
    """playable: the days his invented NBA team plays (no injuries)."""
    def __init__(self, plays):
        self.plays_on = plays

    def playable(self, name, days):
        return [d for d in days if d in self.plays_on[name]]

    tags = {}
    info = {}


def _pool(n: int):
    """n made-up free agents with varied projections and schedules."""
    days = [date(2026, 12, 14) + timedelta(days=i) for i in range(21)]
    recs, plays = [], {}
    for i in range(n):
        name = f"Free Agent {i:02d}"
        recs.append({"player_name": name, "projectedFPPG": 10.0 + (i * 37 % 23) + (i % 3) * 0.5,
                     "player_position(s)": ("PG", "SF", "C")[i % 3]})
        plays[name] = {d for j, d in enumerate(days) if (j + i) % (2 + i % 3) == 0}
    av = _Av(plays)
    av.info = {n_: {"nba_team": "AAA"} for n_ in plays}
    return recs, av, days


def _recount(recs, plays, days):
    """The ranking, recounted here: projected FPPG x the games he plays on the
    range's days, then the higher projection, then the name."""
    rows = []
    for r in recs:
        g = sum(1 for d in days if d in plays[r["player_name"]])
        rows.append((-(float(r["projectedFPPG"]) * g), -float(r["projectedFPPG"]), r["player_name"]))
    return [x[2] for x in sorted(rows)]


@pytest.mark.parametrize("n_pool, want", [(60, 50), (50, 50), (31, 31)])
def test_each_range_lists_50_and_rows_11_to_50_recount(monkeypatch, n_pool, want):
    recs, av, days = _pool(n_pool)
    monkeypatch.setattr(HS, "free_agent_status", lambda av, n, tag, window: {"chips": [], "source": "healthy"})
    rl = [NS(key="next", days=tuple(days[:7])), NS(key="next3", days=tuple(days))]
    names, extra = HS.range_free_agents(recs, [], av, rl, 50, set(), set(), [days[:7]], set())
    for r_ in rl:
        assert len(names[r_.key]) == want
        assert names[r_.key] == _recount(recs, av.plays_on, list(r_.days))[:want]   # rows 1-50, 11-50 included
    # every listed name comes back as a row (cards and Players rows), none twice
    assert sorted(r["name"] for r in extra) == sorted(set(names["next"]) | set(names["next3"]))


def test_the_list_length_is_the_config_key_and_it_is_required():
    base = {"free_agents_top_n": 50, "light_night_max": 4, "stash_top_n": 5}
    assert HS.hub_config({"hub": base})["free_agents_top_n"] == 50
    with pytest.raises(HS.HubInputError, match="free_agents_top_n"):
        HS.hub_config({"hub": {k: v for k, v in base.items() if k != "free_agents_top_n"}})
    # one key: the best-available rows and every range's list (hub_state reads it in both places)
    src = _src("modules/hub_state.py")
    assert src.count('cfg["free_agents_top_n"]') == 3


def _tab(n: int) -> dict:
    rows = []
    for i in range(n):
        cells = {k: str(i) for k, _l in PM.RANGE_COLS}
        rows.append({"name": f"Free Agent {i:02d}", "href": "", "sub": "SF · AAA", "chips": [], "h": "1",
                     "pos": "SF", "fit": "", "light": "", "vu": None, "cells": cells,
                     "games": [{"n": "3", "b": 2, "tip": None}]})
    order = list(reversed(range(n)))                       # the default order is not the row order
    return {"key": "next3", "label": "Next 3 weeks", "sub": "x", "weeks": [{"label": "Wk 8"}], "rows": rows,
            "note": "n", "orders_json": json.dumps({"pts": order}), "default_rows": order}


@pytest.mark.parametrize("n", [50, 23, 10, 7, 0])
def test_ten_rows_a_page_and_the_buttons_under_the_table(n):
    h = PM.range_table(_tab(n), True)
    assert 'data-pgbox' in h and 'data-pg="10"' in h
    assert h.index("</table>") < h.index('data-pgnav') < h.index('class="lh-table-note"')     # under the table
    trs = re.findall(r'<tr data-i="(\d+)"( data-pgoff)?', h)
    assert [int(i) for i, _o in trs] == list(reversed(range(n)))                         # the default order
    assert [bool(o) for _i, o in trs] == [k >= 10 for k in range(n)]                     # page 1 shown
    btns = re.findall(r'<button type="button" class="v2-pgb" data-pgb="(\d+)"[^>]*>', h)
    want = max(1, math.ceil(n / 10))
    assert btns == [str(k) for k in range(1, want + 1)]                                 # 1 2 3 4 5, fewer
    assert h.count('aria-current="page"') == 1 and 'data-pgb="1" aria-label="Page 1 of' in h
    assert ('disabled' in h.split("data-pgnav")[1]) == (want == 1)                      # one page: disabled


def test_the_buttons_are_tap_targets_with_a_visible_focus_and_no_standing_text():
    assert "v2-pgb" in PM.TAP_CLASSES and "v2-pgb" in page.TAP_CLASSES
    css = pager.CSS
    assert re.search(r"\.v2-pgb\{[^}]*min-height:var\(--tap-min\)", css)
    assert re.search(r"\.v2-pgb\{[^}]*min-width:var\(--tap-min\)", css)
    assert ".v2-pgb:focus-visible{outline:" in css and "tr[data-pgoff]{display:none}" in css
    assert not re.search(r"#[0-9a-fA-F]{3,6}\b|\d(?:\.\d+)?px", css)                    # tokens only
    assert pager.CSS in PM.CSS and pager.JS in PM.JS
    # no text beyond the digits: the nav prints only its buttons
    assert re.sub(r"<[^>]+>", "", pager.nav_html(50)) == "12345"


def test_a_sort_and_a_filter_go_back_to_page_1():
    js = page.script()
    sort = js[js.index("function sortTable("):js.index("function readout(")]
    assert "if(tbl.hasAttribute('data-pg')){pgShow(tbl,1);}" in sort
    mk = PM.JS[PM.JS.index("function mkFilter("):PM.JS.index("function mkRange(")]
    assert "pgShow(tbs[b],1);" in mk
    assert js.count("function pgShow(") == 1


NODE_RUN = r"""
const PJS = require('fs').readFileSync(0, 'utf8');
global.document = {addEventListener(){}};
function El(a){this.a=Object.assign({},a);this.hidden=false;}
El.prototype.hasAttribute=function(k){return k in this.a;};
El.prototype.getAttribute=function(k){return k in this.a?this.a[k]:null;};
El.prototype.setAttribute=function(k,v){this.a[k]=String(v);};
El.prototype.removeAttribute=function(k){delete this.a[k];};
eval(PJS);
const out = {};
function table(n){const rows=[];for(let i=0;i<n;i++){rows.push(new El({'data-i':String(i)}));}
  const nav={innerHTML:''},box={querySelector:s=>s==='[data-pgnav]'?nav:null};
  const tb=new El({'data-pg':'10'});tb.querySelectorAll=()=>rows;tb.closest=()=>box;return {tb,rows,nav};}
const shown = rows => rows.filter(r=>!r.hidden&&!r.hasAttribute('data-pgoff')).map(r=>Number(r.a['data-i']));
let t = table(50); pgShow(t.tb, 3); out.p3 = shown(t.rows); out.nav3 = t.nav.innerHTML;
pgShow(t.tb, 9); out.p9 = shown(t.rows); out.cur9 = t.tb.getAttribute('data-pgp');
for (let i = 0; i < 15; i++) { t.rows[2 * i].hidden = true; }            // a filter leaves 35
pgShow(t.tb, 1); out.f1 = shown(t.rows); out.fnav = t.nav.innerHTML;
pgShow(t.tb, 4); out.f4 = shown(t.rows);
t = table(4); pgShow(t.tb, 1); out.small = t.nav.innerHTML;
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_page_script_shows_one_page_of_the_rows_a_filter_leaves(tmp_path):
    js = pager.JS
    r = subprocess.run(["node", "-e", NODE_RUN], input=js, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    assert o["p3"] == list(range(20, 30))
    assert o["nav3"].count('class="v2-pgb"') == 5 and 'data-pgb="3" aria-label="Page 3 of 5" aria-current="page"' in o["nav3"]
    assert o["p9"] == list(range(40, 50)) and o["cur9"] == "5"                          # past the end: the last
    left = [i for i in range(50) if not (i % 2 == 0 and i < 30)]
    assert o["f1"] == left[:10] and o["f4"] == left[30:35]                               # pages of what's left
    assert o["fnav"].count('class="v2-pgb"') == 4
    assert o["small"].count('class="v2-pgb"') == 1 and " disabled" in o["small"]


def test_published_the_default_range_is_a_part_too(tmp_path):
    """The first load carries none of Available's rows: every range, the
    default's too, is an encrypted part (opened when Market is shown)."""
    p = synth_payload()
    e = TH._archive(tmp_path)
    p["v2"]["issue"]["file"] = e["enc"]
    rep = v2pub.build(tmp_path, p, PASS, salt=b"\x02" * 16, out_dir=tmp_path / "_to_delete" / "x" / "publish",
                      iterations=1000, terms=TERMS, now=GEN, strict_issues=False)
    keys = [x["key"] for x in p["v2"]["market"]["ranges"]["list"]]
    assert sorted(rep["market_range_parts"]) == sorted(keys)
    mk = PM.JS[PM.JS.index("function mkRoute("):PM.JS.index("function mkPos(")]
    assert "if(q.r||MK.r){mkRange(q.r||MK.r,false);}" in mk                       # Market shown: its range (the default too) opened


def test_the_players_tables_are_unchanged():
    """Nick, 12-08: "No change needed to any of the tables on the 'Players'
    page": no page buttons there."""
    from modules.hub_v2 import page_players as PP
    h = TH.render()
    pl = h[h.index('data-route="players"'):]
    pl = pl[:pl.index('<section class="v2-screen"', 10)]
    assert "data-pg=" not in pl and "v2-pager" not in pl
    import inspect
    assert "pager" not in inspect.getsource(PP.players_screen) + inspect.getsource(PP.group_html)   # PC2: the card's game log pages


# =============================================================================
# 2. The minutes chip on the card
# =============================================================================

def _tagged_payload(monkeypatch, tags: dict):
    """The synthetic payload with ratings carrying minutes_tag for the named
    players (ratings.minutes_trend's shape)."""
    real = TH.synth_ratings

    def with_tags(rosters, previous):
        res = real(rosters, previous)
        for n, t in tags.items():
            (res["free_agents"] if n == FA_NAME else res["players"])[n]["minutes_tag"] = dict(t)
        return res
    monkeypatch.setattr(TH, "synth_ratings", with_tags)
    return TH.build_synth_payload()


def _cards(p):
    import test_hub_v2_players as TP
    cards = TP.synth_cards(p)
    return v2pub.card_html_all(p, cards)


def _trend(tag, text, last, before):
    return {"tag": tag, "text": text, "reason": None, "last_games": 5, "last_mpg": last, "before_games": 9,
            "before_mpg": before, "last_fppm": 1.1, "before_fppm": 1.0}


def test_the_chip_its_numbers_and_its_tip_on_a_rostered_and_a_free_agents_card(monkeypatch):
    p0 = synth_payload()
    rostered = next(z for z in p0["v2"]["players"]["rows"] if z["kind"] == "rostered" and z.get("arch"))["name"]
    p = _tagged_payload(monkeypatch, {rostered: _trend("up", "Minutes up", 31.24, 24.8),
                                      FA_NAME: _trend("breakout", "Role breakout", 30.0, 22.15)})
    rows = {z["name"]: z for z in p["v2"]["players"]["rows"]}
    assert rows[rostered]["mtag"] == {"text": "Minutes up", "kind": "up", "n": "31.2 vs 24.8 min"}
    assert rows[FA_NAME]["mtag"] == {"text": "Role breakout", "kind": "breakout", "n": "30.0 vs 22.1 min"}
    html = _cards(p)
    for n, z in rows.items():
        h = html[z["key"]]
        if n in (rostered, FA_NAME):
            m = z["mtag"]
            assert f'<span class="pc-mtag" data-mtag="{m["kind"]}">{m["text"]}</span>' in h
            assert f'<span class="pc-mtagn">{m["n"]}</span>' in h
            assert 'aria-label="What Minutes trend means"' in h
            tip = h[h.index('pc-mtagrow'):]
            assert "Minutes per game over his last 5 games against his earlier games this season." in tip
            arch = h[h.index('class="pc-arch"'):]
            assert arch.index("pc-mtag") > 0                                # beside the archetype's tags
        else:
            assert "pc-mtag" not in h and "mtag" not in z
    # card only (the default): the Players table shows no chip
    assert "pc-mtag" not in TH.render(p)


def test_a_reading_with_no_tag_and_too_few_games_render_exactly_as_off(monkeypatch):
    """Off, ratings carry no minutes_tag at all (4a5's own test); on, a player
    with no tag or too few games carries one with text None: the rows and
    every card are then the same as off, byte for byte."""
    off = synth_payload()
    few = ratings.minutes_trend([("2026-11-01", 30.0, 30.0)] * 12, {
        "last_games": 5, "min_before_games": 8, "role_change_minutes": 5, "breakout_rate_share": 0.95,
        "labels": {"up": "Minutes up", "breakout": "Role breakout", "down": "Minutes down"}})
    assert few["tag"] is None and few["text"] is None and "reads after 13" in few["reason"]
    level = _trend(None, None, 30.0, 29.0)
    names = [z["name"] for z in off["v2"]["players"]["rows"]]
    p = _tagged_payload(monkeypatch, {n: (few if i % 2 else level) for i, n in enumerate(names)})
    assert p["v2"]["players"] == off["v2"]["players"]
    assert _cards(p) == _cards(off)


def test_the_tip_and_the_words_are_plain_ascii():
    title, body = infotips.tip("minutes_tag")
    assert body == "Minutes per game over his last 5 games against his earlier games this season."
    labels = ratings.config()["minutes_tags"]["labels"]
    assert all(t.isascii() for t in labels.values()) and title.isascii() and body.isascii()
    assert ratings.config()["minutes_tags"]["last_games"] == 5            # the tip says 5
    assert re.search(r"\.pc-mtag\{[^}]*\}", P.__doc__ or "") is None      # (the CSS lives in page_players)
    from modules.hub_v2 import page_players as PP
    assert ".pc-mtag{" in PP.CARD_CSS and not re.search(r"#[0-9a-fA-F]{3,6}\b|\d(?:\.\d+)?px",
                                                        PP.CARD_CSS[PP.CARD_CSS.index(".pc-mtag{"):])


# =============================================================================
# 3. The payload trim
# =============================================================================

def test_under_v2_the_v1_keys_are_not_built():
    src = _src("modules/hub_state.py")
    assert "v1_keys = hub_version.version(base) == \"v1\"" in src
    assert "_LEAGUE_CONFIG[\"season\"], cup_weeks(), chart=v1_keys)" in src
    assert 'del payload["grid"], payload["advice_empty"]' in src
    assert '[v for v in mviews["views"] if v.get("kind") != "chart"]' in src
    # exactly store_v2's list: the keys no v2 reader reads
    assert set(v2data.V2_UNREAD) == {("power", "chart"), ("power", "chart_title"), ("grid",), ("advice_empty",)}


def test_the_v2_page_is_the_same_with_or_without_the_v1_keys(tmp_path, monkeypatch):
    """No v2 reader reads them: the published hub is byte-identical."""
    from types import SimpleNamespace
    from modules import hub_crypto
    monkeypatch.setattr(hub_crypto, "secrets", SimpleNamespace(token_bytes=lambda n: b"\x07" * n))
    e = TH._archive(tmp_path)
    a = synth_payload()
    a["v2"]["issue"]["file"] = e["enc"]
    b = copy.deepcopy(a)
    b["grid"] = {"tabs": [{"key": "this", "rows": []}], "legend": {}, "foot": "x"}
    b["power"]["chart"] = {"lines": [1, 2, 3]}
    b["power"]["chart_title"] = "Title odds"
    b["advice_empty"] = "x"
    b["matchup_views"] = list(b["matchup_views"]) + [{"id": "v-x-win", "kind": "chart", "chart": {"x": [1]}}]
    for x, d in ((a, "a"), (b, "b")):
        v2pub.build(tmp_path, x, PASS, salt=b"\x01" * 16, out_dir=tmp_path / d, iterations=1000, terms=TERMS,
                    now=GEN, strict_issues=False)

    def files(d):
        return {str(f.relative_to(d)): f.read_bytes() for f in sorted(d.rglob("*")) if f.is_file()}
    assert files(tmp_path / "a") == files(tmp_path / "b")


def test_value_to_you_rides_in_the_side_file_and_comes_back():
    p = synth_payload()
    want = copy.deepcopy(p["v2"]["fa_value"]["values"])
    assert want                                                              # the synthetic league has values
    obj = json.loads(json.dumps(v2data.players_file(p)))
    assert "values" not in p["v2"]["fa_value"] and obj["moved"]["fa_value.values"] == want
    assert "fa_value.values" in p["v2"]["players_file"]["moved"]
    assert set(p["v2"]["fa_value"]) == {"weeks", "seconds", "n", "error",  # the rest stays
                                        "stale", "source", "priced_at", "span", "managers", "priced_by"}   # (VTY1's, WR1's)
    assert {"worth.values", "worth.owner"} <= set(p["v2"]["players_file"]["moved"])      # VTY2: every player, by range
    assert set(p["v2"]["worth"]) == {"error", "ranges", "default", "noise", "stale", "price_note"}
    v2data.attach_players(p, obj)
    assert p["v2"]["worth"]["values"] and p["v2"]["worth"]["owner"]
    assert p["v2"]["fa_value"]["values"] == want


def test_every_reader_of_value_to_you_reads_inside_the_build_or_after_attach():
    """market.range_tables and pcols.build run inside hub_state.build, before
    players_file cuts the side file; gm_pack reads after load_hub attaches."""
    hs = _src("modules/hub_state.py")
    assert hs.index("v2data.market_soft(") < hs.index("v2data.players_file(payload)")
    readers = {}
    for f in sorted((ROOT / "modules").rglob("*.py")):
        t = f.read_text(encoding="utf-8")
        if re.search(r'"fa_value"\)?\s*(?:or \{\}\)\s*)?(?:\.get\(\s*"values"|\[\s*"values")', t):
            readers[f.relative_to(ROOT).as_posix()] = True
    assert set(readers) <= {"modules/hub_v2/market.py", "modules/gm_pack.py", "modules/hub_v2/data.py"}, readers
    assert "data.attach_players(payload, side)" in _src("modules/gm_pack.py")


# =============================================================================
# real state (read-only; the shared real build)
# =============================================================================

@pytest.fixture(scope="module")
def real():
    needed = [ROOT / "output" / "title_odds_latest.json", ROOT / "output" / "tag_records.jsonl",
              ROOT / "data" / "transaction_log.jsonl", ROOT / "config" / "ROSTERS.json"]
    if not all(p.exists() for p in needed):
        pytest.skip("league state not in this checkout")
    league_state.skip_if_actuals_behind()
    try:
        r = league_state.real_hub()
    except HS.HubInputError as e:
        pytest.skip(f"the real hub does not build on this checkout's state: {e}")
    return r


@pytest.mark.slow
@pytest.mark.real
def test_real_v1_keys_absent_value_to_you_in_the_side_file_and_the_payload_under_target(real):
    from modules import hub_version
    p = real["payload"]
    if hub_version.version() != "v2":
        pytest.skip("hub.version is v1")
    assert "grid" not in p and "advice_empty" not in p and "chart" not in p["power"]
    assert all(v["kind"] == "summary" for v in p["matchup_views"])
    assert "fa_value.values" in p["v2"]["players_file"]["moved"] and "values" not in p["v2"]["fa_value"]
    assert len(json.dumps(p)) <= 285_000                                     # HB1's target


@pytest.mark.slow
@pytest.mark.real
def test_real_each_range_lists_the_config_count_and_its_order_recounts(real):
    """Every range lists hub.free_agents_top_n (or every free agent, when
    fewer); its rows' Proj pts are Yahoo's projected FPPG (PLAYERLIST) x the
    games counted in the row's week cells; the order recounts from those."""
    from modules.data_loader import load_all_data, PlayerIndex
    p = copy.deepcopy(real["payload"])
    v2data.attach_players(p, real["players"])
    top_n = HS.hub_config()["free_agents_top_n"]
    proj = PlayerIndex({r["player_name"]: r for r in load_all_data(ROOT, current_week=None).playerlist
                        .to_dict("records")})
    rg = p["v2"]["market"]["ranges"]
    # a player dropped in the chat counts from the next window only (hub_state's ranking), while
    # the table counts every day of the range: he is left out of the recount's order
    dropped = {r["name"] for r in p["free_agents"]["rows"] + (p["free_agents"].get("range_rows") or [])
               if any(str(c.get("text", "")).startswith("available from") for c in r.get("tags") or [])}
    for x in rg["list"]:
        t = rg["avail"][x["key"]]
        names = p["free_agents"]["ranges"][x["key"]]
        assert [r["name"] for r in t["rows"]] == names and len(names) <= top_n
        keys = []
        for r in t["rows"]:
            pj = float(proj.get(r["name"])["projectedFPPG"])
            g = int(r["cells"]["total"])
            if x["key"] != "ros":
                assert g == sum(int(c["n"]) for c in r["games"])
            assert r["cells"]["pts"] == f"{pj * g:.1f}"
            if r["name"] not in dropped:
                keys.append((-(pj * g), -pj, r["name"]))
        assert [k[2] for k in sorted(keys)] == [n for n in names if n not in dropped], x["key"]
