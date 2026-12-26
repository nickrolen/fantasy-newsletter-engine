"""NB2 (12-25/26): the new player card (claude/PLAYER_CARD_CAREER_AND_SCHEDULE_2026-12-25.md and its addendum;
Nick's design): four tabs, Career's six cards and owner line, the Schedule's open weeks, the Stats tab's picker,
log and averages, the player type's pop-up, Why he's up / down, What he's worth to each team.

The Stats tab and the calendar are drawn by the card's script (page_players.CARD_JS) from the card's data block
(glog.card_blob), so these tests run that script in node: every number against an independent recount from the
made-up box scores, and the six cards against the ones the server prints. Synthetic only (tests/test_hub_v2.py's
league, tests/hub_v2_glog_fixture.py's inputs)."""

import copy
import json
import random
import re
import shutil
import subprocess
from datetime import date, timedelta

import pytest

import league_state                                    # noqa: F401
import test_hub_v2 as H
import hub_v2_glog_fixture as GF
from test_hub_v2_players import synth_cards

from modules import archetypes as AR, ratings
from modules.data_loader import UnspecifiedRule, league_rule
from modules.hub_v2 import card as C, glog as G, infotips, page, page_players as PP, publish as v2pub, tokens

ROOT = H.ROOT
DASH, MINUS, CHECK, NDASH = "\u2014", "\u2212", "\u2713", "\u2013"
node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
IX = {k: i for i, k in enumerate(GF.ORDER)}
SEASON = "2026-27"

RUN = r"""
let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{
  const I=JSON.parse(s);
  global.window={};global.location={hash:''};
  global.document={addEventListener(){},getElementById(){return null;},querySelector(){return null;}};
  (0,eval)(I.js);const P=window.PCARD,out=[];
  for(const j of I.jobs){
    const R=j.blob?P.load(j.blob):null,U=j.U,V=j.V;
    if(j.do==='tiles'){out.push(P.tiles(R,U));}
    else if(j.do==='cards'){out.push(P.cardsHtml(R,U));}
    else if(j.do==='stats'){out.push({bars:P.barsHtml(R,V),axis:P.axisHtml(R,V),log:P.logHtml(R,V),avg:P.avgHtml(R,V),
      meta:P.metaText(R,V),say:P.sayHtml(R,V)});}
    else if(j.do==='F'){out.push(j.x.map(x=>P.F(x,j.k)));}
    else if(j.do==='name'){out.push(P.nameOf(R,U.a,U.b));}
  }
  process.stdout.write(JSON.stringify(out));});
"""


def run(jobs: list) -> list:
    r = subprocess.run(["node", "-e", RUN], input=json.dumps({"js": PP.CARD_JS, "jobs": jobs}), capture_output=True,
                       text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


@pytest.fixture(scope="module")
def syn():
    p = H.synth_payload()
    return p, synth_cards(p)


@pytest.fixture(scope="module")
def fx(syn):
    return GF.inputs(syn[0])


@pytest.fixture(scope="module")
def views(syn):
    return C.views(*syn)


@pytest.fixture(scope="module")
def html(syn):
    return v2pub.card_html_all(*syn)


def _pane(h: str, key: str) -> str:
    i = h.index(f'data-pane-of="{key}"')
    j = h.find('data-pane-of="', i + 10)
    return h[i:] if j < 0 else h[i:j]


# =============================================================================
# 1. the tabs, and how the script travels
# =============================================================================

def test_four_tabs_and_an_old_links_tab_still_opens():
    assert [t for _k, t in PP.TABS] == ["Stats", "Schedule", "Career", "Keeper"]
    # an old link's tab: "history" opens Career, "season" opens Stats
    assert "{season:'stats',history:'career',schedule:'sched'}[p]||p" in PP.CARD_JS
    assert {"stats", "career", "sched"} <= {k for k, _t in PP.TABS}


def test_the_first_load_carries_none_of_the_cards_script(syn):
    first = H.render(syn[0]).split('<script type="application/json" id="v2-cards">')[0]
    assert "window.PCARD" not in first and "function barsHtml(" not in first
    css = v2pub.card_css(syn[0])
    m = re.search(r"/\*js([\s\S]*)\*/", css)                       # as the page's observer reads it
    assert m and m.group(1) == PP.CARD_JS and css.count("*/") == 1 and "*/" not in PP.CARD_JS and "{{" not in PP.CARD_JS
    assert r"/\/\*js([\s\S]*)\*\//.exec(s.textContent)" in PP.JS and "observe(document.head,{childList:true})" in PP.JS
    assert PP.CARD_JS.isascii() and "https://" not in PP.CARD_JS


@node
def test_the_script_parses(tmp_path):
    f = tmp_path / "card.js"
    f.write_text(PP.CARD_JS, encoding="utf-8")
    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


# =============================================================================
# 2. Career: the six cards, the line, "In this league"
# =============================================================================

@node
def test_the_scripts_rounding_is_the_engines():
    xs = [k / 8 for k in range(-40, 41)] + [k / 100 for k in range(-500, 501)] + [43.25, 0.05, 38.65, 866.55 / 7]
    one, two = run([{"do": "F", "x": xs, "k": 1}, {"do": "F", "x": xs, "k": 2}])
    assert one == [G._num(x) for x in xs]
    assert two == [G._num(x, 2) for x in xs]


@node
def test_the_server_and_the_script_print_the_same_six_cards(syn, views, html):
    """The whole career as the server prints it, and as the script redraws it: byte for byte."""
    jobs, want = [], []
    for k, v in views.items():
        cal = v["career"]["cal"]
        if cal is None:
            continue
        n = sum(r["n"] for r in cal["rows"])
        jobs.append({"do": "cards", "blob": v["data"], "U": {"a": 0, "b": n - 1, "own": None, "pin": None, "name": "Career"}})
        want.append(PP._cal_tiles(cal["sum"], v["teams"]))
        assert want[-1] in html[k]
    got = run(jobs)
    assert len(got) > 10
    for g, w in zip(got, want):
        assert g.replace("&#x27;", "'") == w.replace("&#x27;", "'")


@node
def test_any_stretch_and_any_managers_games_agree_with_the_engines_summary(syn, fx, views):
    p, _ = syn
    rnd = random.Random(8)
    jobs, want = [], []
    for e in (fx["one"], fx["two"], fx["fa"]):
        c = p["v2"]["players"]["card_log"]["cards"][e["key"]]
        flat = [[g[0], g[2], c["owners"].get(g[0]), g[4]] for s in c["seasons"] for g in s["g"]]
        edges, i = set(), 0
        for s in c["seasons"]:
            edges.add((i, i + len(s["g"]) - 1))
            i += len(s["g"])
        for _ in range(60):
            a, b = sorted((rnd.randrange(len(flat)), rnd.randrange(len(flat))))
            if (a, b) in edges:
                continue                       # a whole season prints the card's own strings (below)
            jobs.append({"do": "tiles", "blob": views[e["key"]]["data"], "U": {"a": a, "b": b, "own": None}})
            want.append(G.cal_summary(flat[a:b + 1], None if (a, b) == (0, len(flat) - 1) else flat)["tiles"])
        for m in {g[2] for g in flat if g[2]}:
            jobs.append({"do": "tiles", "blob": views[e["key"]]["data"], "U": {"a": 0, "b": len(flat) - 1, "own": m}})
            want.append(G.cal_summary([g for g in flat if g[2] == m], flat)["tiles"])
    got = run(jobs)
    assert len(got) > 150 and got == want


def test_the_six_cards_by_hand():
    """FP per min is all his points over all his minutes; the gaps are the printed numbers'."""
    g = [["2026-11-01", 40.0, "Ana", 40], ["2026-11-02", None, "Ana", None], ["2026-11-03", 10.5, None, 5]]
    past = [["2025-11-01", 20.0, None, 20]]
    t = G.cal_summary(g, past + g)["tiles"]
    assert t == [["FPPG", "25.2", "+1.7 vs career"], ["MPG", "22.5", "+0.8 vs career"], ["FP per min", "1.12", "+0.04 vs career"],
                 ["Played", "2 of 3", "33.3% missed"], ["Best game", "40.0", "Nov 1, 2026"], ["Longest out", "1", "game in a row"]]
    assert "35+ games" not in json.dumps(t)
    assert [x[1] for x in G.cal_summary([["2026-11-02", None, None, None]])["tiles"]] == [DASH, DASH, DASH, "0 of 1", DASH, "1"]


@node
def test_a_whole_season_picked_prints_the_cards_own_fppg_and_minutes(syn, fx, views):
    """One FPPG everywhere: the made-up Players row's differs from the made-up log's on purpose."""
    v = views[fx["one"]["key"]]
    r = v["career"]["cal"]["rows"][-1]
    z = next(x for x in syn[0]["v2"]["players"]["rows"] if x["key"] == fx["one"]["key"])
    t = run([{"do": "tiles", "blob": v["data"], "U": {"a": r["a"], "b": r["a"] + r["n"] - 1, "own": None}}])[0]
    assert t[0][1] == z["fppg"] == r["fppg"] and t[1][1] == r["mpg"]


def test_the_line_is_his_manager_day_by_day_and_never_filled_in():
    days = [(date(2025, 11, 1) + timedelta(days=i)).isoformat() for i in range(10)]
    g = [[d, "BOS", 20.0, "", 30, None] for d in days]
    own = {d: "Ana" for d in days[1:4]} | {d: "Ben" for d in days[4:6]} | {days[8]: "Ana"}
    r = G.calendar_view([{"s": "2025-26", "g": g, "future": []}], own)["rows"][0]
    assert r["line"] == [["Ana", "10.00%", "30.00%"], ["Ben", "40.00%", "20.00%"], ["Ana", "80.00%", "10.00%"]]
    # a season with games to come: the line stops where the games do
    r = G.calendar_view([{"s": SEASON, "g": g, "future": [["2026-04-01", "BOS"]] * 10}], own)["rows"][0]
    assert r["line"][0] == ["Ana", "5.00%", "15.00%"] and r["cells"].endswith("f" * 10)


def test_a_seasons_line_fits_a_phone_and_has_its_four_numbers(syn, fx, views, html):
    h = _pane(html[fx["one"]["key"]], "career")
    rows = views[fx["one"]["key"]]["career"]["cal"]["rows"]
    assert [r["s"] for r in rows] == GF.PAST + [SEASON]                    # oldest first
    for r in rows:
        assert (f'<b>{r["fppg"]}</b> FPPG &middot; <b>{r["gp"]}</b> GP &middot; <b>{r["mpg"]}</b> MPG &middot; '
                f'<b>{r["miss"]}</b> missed') in h
    assert "#1 in the NBA" in h
    raw = next(x for x in fx["gamelogs"]["players"].values() if x["name"] == fx["one"]["name"])["seasons"]["2024-25"]
    fps, mins = [GF.fp(x[3]) for x in raw if x[3]], [x[4] for x in raw if x[3]]
    assert (rows[0]["fppg"], rows[0]["gp"], rows[0]["mpg"], rows[0]["miss"]) == (
        f"{sum(fps) / len(fps):.1f}", str(len(fps)), f"{sum(mins) / len(mins):.1f}", f"{100 * (60 - len(fps)) / 60:.1f}%")
    assert "Before and after a long absence" not in h or 'data-co="' in h


def test_the_managers_chips_are_the_key(syn, fx):
    q = copy.deepcopy(syn[0])
    c = q["v2"]["players"]["card_log"]["cards"][fx["fa"]["key"]]
    g = c["seasons"][0]["g"]
    order = q["v2"]["team_order"]
    c["owners"] = {g[0][0]: order[2], g[1][0]: order[0]}
    h = _pane(v2pub.card_html_all(q, syn[1])[fx["fa"]["key"]], "career")
    assert re.findall(r'data-cm="([^"]+)"', h) == [order[0], order[2]]      # who had him on a game day, in the teams' order
    assert 'class="lh-chip lh-t-' in h and "Pin to compare</button>" in h


EV_CARD = {
    "ownership_timeline": [
        {"season": "2023-24", "events": [{"manager": "Ana", "acquired_via": "draft"}, {"manager": "Ben", "acquired_via": "trade"}]},
        {"season": "2024-25", "events": [{"manager": "Ben", "acquired_via": "keeper"}, {"manager": "Cy", "acquired_via": "waiver"}]},
        {"season": SEASON, "events": [{"manager": "Dee", "acquired_via": "waiver"}]}],
    "draft_history": [
        {"season": "2023-24", "manager": "Ana", "round": None, "pick_number": None, "is_keeper": False, "roi_label": None},
        {"season": "2024-25", "manager": "Ben", "round": 8, "pick_number": 31, "is_keeper": True, "roi_label": None},
        {"season": SEASON, "manager": "Cy", "round": 2, "pick_number": 6, "is_keeper": False, "roi_label": "Bust", "roi": -4.0}],
    "trade_history": [
        {"season": "2023-24", "date": "2024-01-05", "from_manager": "Ana", "to_manager": "Ben", "received_back": ["Bo Two", "a 2025 1st"]},
        {"season": SEASON, "date": "2026-08-02", "from_manager": "Ben", "to_manager": "Cy", "received_back": []}]}
EV_SPANS = {"2023-24": [["Ana", "2023-10-24", "2024-01-05"], ["Ben", "2024-01-06", "2024-04-07"]],
            "2024-25": [["Ben", "2024-10-22", "2025-01-02"], ["Cy", "2025-03-01", "2025-04-06"]],
            SEASON: [["Dee", "2026-11-03", "2026-12-01"]]}
EV_MARKS = {"2023-24": [["Ana", "next"], ["Ben", False]], "2024-25": [["Ben", "next"], ["Cy", False]], SEASON: [["Dee", True]]}


def test_in_this_league_is_oldest_first_in_the_order_things_happened():
    ev = [(e["season"], e["text"]) for e in G.league_events(EV_CARD, EV_SPANS, EV_MARKS)]
    assert ev == [
        ("2023-24", "Ana drafted him"),
        ("2023-24", "Traded: Ana to Ben, for Bo Two, a 2025 1st \u00b7 Jan 5"),            # a trade is one line, no "added"
        ("2024-25", "Ben kept him (round 8, pick 31)"),
        ("2024-25", "Ben dropped him \u00b7 Jan 2"),
        ("2024-25", "Cy added him \u00b7 Mar 1"),
        (SEASON, "Traded: Ben to Cy \u00b7 Aug 2"),                                     # a summer trade, before the draft
        (SEASON, "Cy drafted him (round 2, pick 6) \u00b7 Bust (\u22124.0 FPPG vs the slot)"),
        (SEASON, "Dee added him \u00b7 Nov 3"), (SEASON, "Dee dropped him \u00b7 Dec 1")]


def test_drops_are_never_guessed_and_a_season_only_the_logs_have_still_shows():
    marks = dict(EV_MARKS, **{"2024-25": [["Ben", True]]})
    spans = dict(EV_SPANS, **{"2024-25": [["Ben", "2024-10-22", "2025-01-02"]], "2022-23": [["Eve", "2022-10-20", "2023-04-01"]]})
    marks["2022-23"] = [["Eve", False]]
    ev = [e["text"] for e in G.league_events(EV_CARD, spans, marks)]
    assert ev[0] == "Eve had him"                                        # who, without how
    assert "Cy added him" in ev and not any("Ben dropped" in t for t in ev)       # the lists disagree: no days, no drops
    assert [e["text"] for e in G.league_events(EV_CARD, {}, {})].count("Dee added him") == 1     # the log failed: still told
    bad = copy.deepcopy(EV_CARD)
    bad["trade_history"][0]["date"] = "2/2/2021"
    with pytest.raises(ValueError):
        G.league_events(bad, {}, {})


def test_history_is_careers_last_card_with_nothing_lost(syn, views, html):
    for k, h in html.items():
        car = _pane(h, "career")
        assert "In this league</h2>" in car and "Ownership" not in h
        for r in views[k]["history"]["records"]:
            assert f"<b>{r['record']}</b>" in car and f"{r['rank']} &middot; {r['value']}" in car
        assert "drafted him (round 3, pick 12) \u00b7 Good Value (+3.3 FPPG vs the slot)" in car
    q = copy.deepcopy(syn[0])                                              # a star's forty: the best five, the rest a tap away
    book = q["v2"]["league_history"]["records"]
    row = lambda i: {"rank": str(i + 1), "value": "1.0", "who": "x", "ctx": "2024-25", "card": H.FA_KEY, "player": "x", "tip": None, "new": False}
    book["groups"] = [{"section": "players", "title": "T", "label": "T", "info": "",
                       "lists": [{"key": f"l{i}", "label": f"L{i}", "name": f"Record {i}", "rows": [row(i)]} for i in range(42)]}]
    hh = v2pub.card_html_all(q, syn[1])
    a, b = _pane(hh[H.FA_KEY], "career").split('<details class="pc-more"><summary>Show 37 more</summary>')
    assert a.count('class="pc-rec v2-tap"') == 5 and b.count('class="pc-rec v2-tap"') == 37
    assert all("Record book" not in x for k, x in hh.items() if k != H.FA_KEY)            # only when he has an entry


def test_the_cards_records_are_the_record_books_and_open_there(syn, views, html):
    """Nick, 12-26: "if I click on one of these records, it should take me to the entry in the record book". One
    source: every line is a row League > History > Records shows, with its rank and its number."""
    book = syn[0]["v2"]["league_history"]["records"]
    rows = {(g["section"], x["key"], r["rank"]): (x["name"], r) for g in book["groups"] for x in g["lists"] for r in x["rows"]}
    n = 0
    for k, v in views.items():
        mine = {t for t, (_n, r) in rows.items() if r["card"] == k}
        got = v["history"]["records"]
        assert {tuple(r["go"].split("/")) for r in got} == mine and len(got) == len(mine)
        for r in got:
            name, x = rows[tuple(r["go"].split("/"))]
            assert (r["record"], r["rank"], r["value"]) == (name, f"#{x['rank']}", x["value"])
            assert f'href="#/league/history/records/{r["go"]}"' in html[k]
        assert [int(r["rank"][1:]) for r in got] == sorted(int(r["rank"][1:]) for r in got)
        n += len(got)
    assert n > 20
    assert C.book_records(None) == {} == C.book_records({"groups": []})


# =============================================================================
# 3. Schedule
# =============================================================================

def test_every_weeks_days_are_open_and_the_line_is_under_both_nights(syn, fx, views, html):
    p = syn[0]
    cw = p["v2"]["players"]["card_weeks"]
    e = fx["one"]
    tab = _pane(html[e["key"]], "sched")
    assert "data-wkg" not in tab and " hidden" not in tab.split('class="pc-wks"', 1)[1].split("</section></div>")[0]
    wks = re.findall(r'<section class="pc-wk" role="listitem">(.*?)</section>', tab, re.S)
    assert len(wks) == len(cw["weeks"]) == 17
    games = {d for d in cw["teams"][e["nba"]]}
    two = 0
    for h, w, r in zip(wks, cw["weeks"], views[e["key"]]["sched"]["all"]["rows"]):
        cells = re.findall(r'<div class="(pc-d[^"]*)"><span>(.)</span><b>([^<]*)</b></div>', h)
        assert len(cells) == len(w["days"]) in (7, 14)
        two += len(cells) == 14
        for (cls, letter, opp), iso in zip(cells, w["days"]):
            d = date.fromisoformat(iso)
            assert letter == "MTWTFSS"[d.weekday()] and bool(opp) == (iso in games)
            near = {(d + timedelta(days=x)).isoformat() for x in (-1, 1)}
            assert ("pc-b2b" in cls) == (iso in games and bool(near & games)), iso
        n = sum(1 for d in w["days"] if d in games and d >= cw["today"])
        assert f'<b>{n}</b> game{"" if n == 1 else "s"}{" left" if r["now"] else ""}' in h
    assert two == 2 and ".pc-grid{display:grid;grid-template-columns:repeat(7," in PP.CARD_CSS
    assert ">Semis</em>" in tab and ">Cup</em>" in tab and ">now</em>" in tab


def test_the_three_week_fit_colours_ride_on_the_open_days(syn, fx, html):
    tab = _pane(html[fx["fa"]["key"]], "sched")
    assert re.search(r'<div class="pc-d pc-g (?:f\d[a-z] )*f\d[so]', tab) and "How he&rsquo;d fit" in tab and "for you</span>" in tab


# =============================================================================
# 4. Stats: the picker, the chart, the log, the averages
# =============================================================================

def _recount(rows: list) -> dict:
    """NBA averages by hand from box scores ([counts, minutes, fp])."""
    n = len(rows)
    t = {k: sum(r[0][IX[k]] for r in rows) for k in GF.ORDER}
    f = lambda x: f"{x:.1f}"                                          # noqa: E731
    return {"GP": str(n), "MIN": f(sum(r[1] for r in rows) / n), "PTS": f(t["PTS"] / n), "REB": f(t["REB"] / n),
            "AST": f(t["AST"] / n), "STL": f(t["ST"] / n), "BLK": f(t["BLK"] / n), "TO": f(t["TO"] / n), "3PM": f(t["3PTM"] / n),
            "FG%": f(100 * t["FGM"] / t["FGA"]), "3P%": DASH, "FT%": f(100 * t["FTM"] / t["FTA"])}


def _avgs(h: str) -> dict:
    return dict(re.findall(r"<em>([^<]+)</em><b>([^<]+)</b>", h))


@node
def test_the_averages_follow_the_season_the_stretch_and_the_career(syn, fx, views):
    e = fx["one"]
    v = views[e["key"]]
    raw = next(x for x in fx["gamelogs"]["players"].values() if x["name"] == e["name"])["seasons"]
    V = lambda s, sel=None: {"s": s, "sel": sel, "one": None, "pg": 0}          # noqa: E731
    got = run([{"do": "stats", "blob": v["data"], "V": V(0)}, {"do": "stats", "blob": v["data"], "V": V(1, [10, 29])},
               {"do": "stats", "blob": v["data"], "V": V(2)}, {"do": "stats", "blob": v["data"], "V": V("all")}])
    box = {s: [[r[3], r[4], GF.fp(r[3])] for r in raw[s] if r[3]] for s in raw}
    assert _avgs(got[0]["avg"]) == _recount(box["2024-25"])
    part = [[r[3], r[4], GF.fp(r[3])] for r in raw["2025-26"][10:30] if r[3]]
    assert _avgs(got[1]["avg"]) == _recount(part) and got[1]["meta"] == "20 games picked" and "the games you picked" in got[1]["avg"]
    rec = next(r for r in fx["actuals"]["players"].values() if r["name"] == e["name"])
    now = [[rec["cat_days"][d], rec["min_days"][d], x] for d, (x, g) in sorted(rec["days"].items()) if g == 1]
    a = _avgs(got[2]["avg"])
    z = next(x for x in syn[0]["v2"]["players"]["rows"] if x["key"] == e["key"])
    want = _recount(now)
    if z["min_k"] is not None:
        want["MIN"] = z["min"]                                                 # the card's own minutes
    assert a == want
    # the career: every game's totals, never an average of the seasons' averages
    assert {k: x for k, x in _avgs(got[3]["avg"]).items()} == _recount(box["2024-25"] + box["2025-26"] + now)
    assert "since 2024-25" in got[3]["avg"] and got[3]["meta"] == "per game"


@node
def test_the_log_is_the_engines_strings_newest_first_ten_a_page(views, fx):
    v = views[fx["one"]["key"]]
    lg = v["season"]["log"]["rows"]
    n = -(-len(lg) // 10)
    out = run([{"do": "stats", "blob": v["data"], "V": {"s": 2, "sel": None, "one": None, "pg": i}} for i in range(n)])
    rows = [r for o in out for r in re.findall(r"<tr data-row.*?</tr>", o["log"])]
    assert len(rows) == len(lg) and n > 1 and all(o["log"].count('class="v2-pgb"') == n for o in out)
    head = re.findall(r"<th[^>]*>([^<]*)</th>", out[0]["log"])
    assert head == ["Date", "Opp", "FP", "vs proj", "MIN", "PTS", "REB", "AST", "STL", "BLK", "TO", "3PM", "FG", "FT", "Start"]
    for h, r in zip(rows, lg):
        cells = [re.sub(r"<[^>]+>", "", c) for c in re.findall(r"<td[^>]*>(.*?)</td>", h)]
        if r["miss"]:
            assert cells == [r["day"], r["opp"], r["miss"], r["start"]]
            continue
        assert cells == [r["day"], r["opp"], r["fp"], r["vs"], r["min"], *r["cats"], r["fg"], r["ft"], r["start"]]
        assert ("lh-delta--up" in h) == (r["vdir"] == "up") and ("pc-vw" in h) == r["vw"]


@node
def test_a_past_seasons_log_has_no_projection_and_no_start(views, fx):
    v = views[fx["one"]["key"]]
    raw = next(x for x in fx["gamelogs"]["players"].values() if x["name"] == fx["one"]["name"])["seasons"]["2024-25"]
    o = run([{"do": "stats", "blob": v["data"], "V": {"s": 0, "sel": None, "one": None, "pg": 0}}])[0]
    head = re.findall(r"<th[^>]*>([^<]*)</th>", o["log"])
    assert "vs proj" not in head and "Start" not in head and len(head) == 13
    first = [re.sub(r"<[^>]+>", "", c) for c in re.findall(r"<td[^>]*>(.*?)</td>", re.search(r"<tr data-row.*?</tr>", o["log"]).group(0))]
    d, r = date.fromisoformat(raw[-1][0]), raw[-1]
    c = r[3]
    assert first == [f"{d:%a %b} {d.day}", r[2], f"{GF.fp(c):.1f}", str(r[4])] + [str(c[IX[k]]) for k in ("PTS", "REB", "AST", "ST", "BLK", "TO", "3PTM")] \
        + [f"{c[0]}-{c[1]}", f"{c[2]}-{c[3]}"]
    assert "Did Not Play" in "".join(run([{"do": "stats", "blob": v["data"], "V": {"s": 0, "sel": [0, 9], "one": None, "pg": 0}}])[0]["log"])


@node
def test_all_seasons_is_one_bar_and_one_row_a_season_and_says_where_it_starts(syn, fx):
    """Seasons with totals alone (no game log) count in it: from NBA_SEASONS.json, minutes a dash."""
    q = copy.deepcopy(syn[0])
    x = GF.inputs(q)
    x["nba_seasons"]["players"]["8001"]["seasons"]["2016-17"] = {"gp": 50, "stats": {
        "FGM": 200, "FGA": 450, "FTM": 100, "FTA": 125, "3PTM": 40, "PTS": 540, "REB": 200, "AST": 100, "ST": 30, "BLK": 20, "TO": 60}}
    x["nba_seasons"]["players"]["8001"]["seasons"][SEASON] = {"gp": 9, "stats": dict.fromkeys(GF.ORDER, 9)}      # never this one
    q["v2"]["players"]["card_log"] = GF.card_log(q, x)
    c = q["v2"]["players"]["card_log"]["cards"][fx["one"]["key"]]
    assert [t["s"] for t in c["totals"]] == ["2016-17"]                       # the seasons with a game log are not doubled
    fp = 200 - .45 * 450 + 100 - .75 * 125 + 3 * 40 + .5 * 540 + 1.5 * 200 + 2 * 100 + 3 * 30 + 3 * 20 - 2 * 60
    assert c["totals"][0]["f"] == round(100 * fp)
    v = C.views(q, syn[1])[fx["one"]["key"]]
    o = run([{"do": "stats", "blob": v["data"], "V": {"s": "all", "sel": None, "one": None, "pg": 0}}])[0]
    assert re.findall(r"<span>([^<]+)</span>", o["axis"]) == ["\u201917", "\u201925", "\u201926", "\u201927"]
    assert o["bars"].count("<i style") == 4 and f"<span>{fp / 50:.1f}</span>" in o["bars"]
    rows = re.findall(r"<tr>(<td.*?)</tr>", o["log"])
    assert len(rows) == 4 and SEASON in rows[0] and "2016-17" in rows[-1]          # newest first
    last = [re.sub(r"<[^>]+>", "", c) for c in re.findall(r"<td[^>]*>(.*?)</td>", rows[-1])]
    assert last == ["2016-17", "50", f"{fp / 50:.1f}", DASH, "10.8", "4.0", "2.0", "0.6", "0.4", "1.2", "0.8", "44.4", DASH, "80.0"]
    assert "since 2016-17" in o["avg"] and "Minutes since 2024-25." in o["avg"]
    h = v2pub.card_html_all(q, syn[1])[fx["one"]["key"]]
    assert '<option value="all">All seasons</option>' in h


@node
def test_the_chart_its_average_and_a_season_under_zero():
    """The average's label is beside the bars, never over them; one game at -2.2 (Kon Knueppel's card, 12-23) draws no line."""
    def blob(fps, f=""):
        g = [[(date(2026, 11, 1) + timedelta(days=i)).isoformat(), "@BOS", x, "out" if x is None else "", 30, None] for i, x in enumerate(fps)]
        cl = {"seasons": [{"s": SEASON, "teams": ["AAA"], "g": g, "future": []}], "log": None}
        return G.card_blob(cl, {"rows": []}, GF.ORDER, SEASON, {"fppg": f}, {})
    V = {"s": 0, "sel": None, "one": None, "pg": 0}
    lo, hi = run([{"do": "stats", "blob": blob([None, -2.2]), "V": V}, {"do": "stats", "blob": blob([40.0, 20.0], "31.0"), "V": V}])
    assert lo["bars"] == '<i class="x"></i><i style="height:1.5%"></i>'            # it still shows, and can be tapped
    assert hi["bars"] == ('<i style="height:100.0%"></i><i style="height:50.0%"></i><u style="bottom:75.0%"></u>'
                          '<b style="bottom:75.0%"><em>avg</em>31.0</b>')           # the card's own FPPG
    assert ".pc-gb{" in PP.CARD_CSS and "padding-right:var(--tap-min)" in re.search(r"\.pc-gb\{([^}]*)\}", PP.CARD_CSS).group(1)


def test_a_payload_from_before_the_deploy_draws_dashes_not_a_crash(syn, fx):
    q = copy.deepcopy(syn[0])
    for c in q["v2"]["players"]["card_log"]["cards"].values():
        for k in ("why", "totals", "spans"):
            c.pop(k)
        for s in c["seasons"]:
            s["g"] = [g[:4] for g in s["g"]]
    for z in q["v2"]["players"]["rows"]:
        for k in ("skills", "standouts"):
            (z.get("arch") or {}).pop(k, None)
    v = C.views(q, syn[1])[fx["one"]["key"]]
    assert v["season"]["why"] is None and v["career"]["cal"]["sum"]["tiles"][1][1] == DASH and v["history"]["events"]
    assert v2pub.card_html_all(q, syn[1])


def test_a_drag_is_the_charts_and_an_up_and_down_swipe_is_the_pages():
    for c in (".pc-gb{", ".pc-cc{display"):
        assert "touch-action:pan-y" in PP.CARD_CSS[PP.CARD_CSS.index(c):].split("}")[0]
    js = PP.CARD_JS
    i = js.index("addEventListener('pointercancel'")
    assert "R.U=g.was" in js[i:i + 400] and "R.V.sel=g.was[0]" in js[i:i + 400]           # a scroll puts back what was picked
    assert js.count("closest('.pc-gb,.pc-cc')") == 1                                        # nothing else can be dragged


def test_the_card_needs_no_new_source_for_threes(views, html, fx):
    assert "['3P%']" in PP.CARD_JS and "3P% is a dash" in infotips.tip("card_log")[1]


# =============================================================================
# 5. the player type's pop-up
# =============================================================================

def _type(key, **kw):
    ac = league_rule("ratings", "archetype")
    a = dict({"label": ac["labels"][key], "kw": "", "st": "", "preview": False}, **kw)
    return C.type_view(a, "78", 3)


def test_every_type_has_its_words_and_a_missing_one_raises():
    ac = league_rule("ratings", "archetype")
    assert set(ac["about"]) == set(AR.LABEL_KEYS) and set(ac["tag_about"]) == set(AR.TAG_KEYS)
    for k in AR.LABEL_KEYS:
        assert _type(k)["about"] == ac["about"][k]
    c = ratings.config()
    for blk, k in (("about", "swiss"), ("tag_about", "down")):
        bad = copy.deepcopy(c)
        del bad["archetype"][blk][k]
        with pytest.raises(ratings.RatingsInputError, match=blk):
            ratings.config(bad)
    with pytest.raises(C.CardError, match="not one of config"):
        C.type_view({"label": "Generational Big", "kw": "", "st": ""}, "80", 1)


def test_the_words_numbers_are_the_rules_numbers():
    ac = league_rule("ratings", "archetype")
    words = {2: "two", 3: "three", 4: "four", 5: "five"}
    assert words[ac["star_count"]] in ac["about"]["star"]
    for k in ("breakout", "down"):
        assert f"{100 * ac['trend_margin']:.0f}%" in ac["tag_about"][k] and words[len(ac["history_weights"])] in ac["tag_about"][k]


def test_the_numbers_are_the_ones_behind_his_own_label():
    t = _type("engine", standouts=["scoring", "playmaking", "rebounding"], kw="Rebounding \u00b7 Efficient",
              skills={"scoring": 91.4, "playmaking": 88.0, "rebounding": 83.0, "steals": 12.0})
    assert t["nums"] == [("Scoring", "better than ", "91%"), ("Playmaking", "better than ", "88%")]
    assert t["tags"][0] == ("Rebounding", " is his third strength.") and t["tags"][1][0] == "Efficient"
    assert t["foot"].endswith("over his last three seasons and this one.")
    assert _type("bucket", standouts=["scoring"], skills={"scoring": 99.9})["nums"] == [("Scoring", "better than ", "99%")]
    s = _type("star", kw="Interior Force \u00b7 Efficient", standouts=["scoring", "rebounding"], skills={"scoring": 99.0})
    assert s["nums"] == [("OVR", "78, 3rd of everyone, rostered or not", "")]
    assert s["tags"][0] == ("Interior Force", ": He scores a lot and adds a big man's rebounds or blocks.")
    a = _type("all_around", standouts=[], skills={"scoring": 66.0, "blocks": 50.0})
    assert a["nums"] == [("Best skill: Scoring", "better than ", "66%"), ("OVR", "78 (75 or better makes him All-Around)", "")]
    assert _type("role", standouts=[], skills={"shooting": 58.2, "steals": None})["nums"] == [("Best skill: Shooting", "better than ", "58%")]
    assert _type("glass", kw="Rookie")["foot"] == "Compared with rostered players, this season."
    assert _type("engine")["nums"] == []                    # a row without the percentiles: the words alone


def test_the_type_is_one_button_that_opens_its_words_above_the_tabs(syn, views, html):
    n = 0
    for k, v in views.items():
        if not v["hero"].get("arch"):
            continue
        n += 1
        m = re.search(r'<span class="lh-info pc-type"><button type="button" class="v2-arch-h" [^>]*aria-controls="([^"]+)"[^>]*>([^<]+)<svg.*?'
                      r'<span class="lh-info__pop pc-tpop" id="\1" role="note" hidden>', html[k], re.S)
        assert m and m.group(2) == v["hero"]["arch"]["label"]
    assert n and ".lh-info__pop.v2-pop-out{z-index:30}" in page.LAYOUT_CSS          # lifted while open (PC2)


# =============================================================================
# 6. why he's up / down
# =============================================================================

THROUGH = date(2026, 12, 20)


def _rows(specs):
    """Log rows newest first from (days ago, minutes, counts dict)."""
    out = []
    for ago, mn, c in specs:
        counts = [c.get(k, 0) for k in GF.ORDER]
        counts[IX["PTS"]] = 2 * counts[IX["FGM"]] + counts[IX["3PTM"]] + counts[IX["FTM"]]
        out.append([(THROUGH - timedelta(days=ago)).isoformat(), "AAA", "BBB", GF.fp(counts), None, "", mn, counts, "", ""])
    return out


BASE = {"FGM": 6, "FGA": 14, "FTM": 3, "FTA": 4, "3PTM": 2, "REB": 5, "AST": 4, "ST": 1, "BLK": 1, "TO": 2}


def test_the_four_parts_add_to_the_change_exactly():
    rnd = random.Random(4)
    for _ in range(200):
        rows = _rows([(i * 2, rnd.randint(12, 40), dict(zip(GF.ORDER, GF.counts(rnd)))) for i in range(rnd.randint(8, 30))])
        r = G.why_raw(rows, GF.ORDER, GF.VALUES, THROUGH)
        assert r["n"] == 7 and abs(sum(r["parts"]) - (r["fp"][1] - r["fp"][0])) < 1e-9
        # "everything else" is the other stats at his minutes: no shooting value leaks into it
        oth = lambda gs: sum(sum(x[7][IX[k]] * GF.VALUES[k] for k in ("REB", "AST", "ST", "BLK", "TO")) for x in gs)      # noqa: E731
        now = [x for x in rows if x[0] >= (THROUGH - timedelta(days=13)).isoformat()]
        ma = sum(x[6] for x in rows)
        want = oth(now) / 7 - sum(x[6] for x in now) / 7 * oth(rows) / ma
        assert abs(r["parts"][3] - want) < 1e-6


def test_each_part_is_the_thing_it_names():
    old = [(20 + i, 30, BASE) for i in range(20)]
    def parts(mn, **kw):
        return G.why_raw(_rows([(i, mn, dict(BASE, **kw)) for i in range(4)] + old), GF.ORDER, GF.VALUES, THROUGH)["parts"]
    r = G.why_raw(_rows([(i, 36, {k: round(v * 5 * 1.2) / 5 for k, v in BASE.items()}) for i in range(4)] + old), GF.ORDER, GF.VALUES, THROUGH)
    assert r["parts"][0] > 3 and max(abs(x) for x in r["parts"][1:]) < 0.35            # the same game for longer: minutes
    m, vo, sh, el = parts(30, FGM=9, FGA=14, **{"3PTM": 3})
    assert abs(m) < 1e-9 and sh > 5 and abs(vo) < 1.0 and abs(el) < 1e-9                    # the same shots, more of them in
    m, vo, sh, el = parts(30, FGM=9, FGA=21, FTM=4.5, FTA=6, **{"3PTM": 3})
    assert vo > 3 and abs(sh) < 0.2                                                        # more of the same shots
    m, vo, sh, el = parts(30, REB=10)
    assert abs(m) + abs(vo) + abs(sh) < 1e-9 and el > 5


def _why(parts, l14="35.0", fppg="30.0", n=6, cut=1.5):
    raw = {"n": n, "gp": 25, "fp": [30.0, 35.0], "min": [28.0, 31.0], "fga": [12.0, 14.0], "fg": [45.0, 51.0], "parts": parts}
    return G.why_view(raw, l14, fppg, cut, 4)


def test_the_sentences_are_the_ones_that_held_up():
    assert _why([2.0, 1.5, 1.0, 0.5])["say"] == "Mostly a bigger role. That tends to last longer than hot shooting."
    assert _why([-2.0, -1.5, -1.0, -0.5], "25.0")["say"] == "Mostly a smaller role."                 # that one didn't last: no more
    assert _why([0.5, 0.5, 3.0, 1.0])["say"] == "Mostly hot shooting, which usually cools off."
    assert _why([-0.5, -0.5, -3.0, -1.0], "25.0")["say"] == "Mostly cold shooting, which usually comes back."
    rest = "Mostly the rest of his game, not his minutes or his shooting."                              # 12-26
    assert _why([0.5, 0.5, 1.0, 3.0])["say"] == rest and _why([-0.5, -0.5, -1.0, -3.0], "25.0")["say"] == rest
    assert _why([-3.0, 0.0, 5.5, 2.5])["say"] != rest and _why([-4.0, -2.0, 5.0, 6.0])["say"] == "No one reason stands out."
    up, down = _why([2.0, 1.5, 1.0, 0.5]), _why([-2.0, -1.5, -1.0, 0.5], "26.0")
    assert up["title"] == "Why he's up" and down["title"] == "Why he's down"
    assert [r["name"] for r in up["rows"]] == ["More minutes", "More shots", "Better shooting", "Everything else"]
    assert [r["name"] for r in down["rows"]] == ["Fewer minutes", "Fewer shots", "Worse shooting", "Everything else"]


def test_the_printed_parts_add_to_the_printed_change_the_last_14_tiles_own():
    num = lambda t: float(t.replace(MINUS, "-").replace("+", ""))                         # noqa: E731
    rnd = random.Random(2)
    for _ in range(300):
        ps = [rnd.uniform(-4, 4) for _ in range(4)]
        fppg = rnd.uniform(15, 45)
        l14 = fppg + sum(ps)
        w = _why(ps, f"{l14:.1f}", f"{fppg:.1f}")
        if not w["rows"]:
            assert abs(num(w["total"])) < 1.5 and w["say"] == "About the same as his season."
            continue
        assert abs(num(w["total"]) - (float(f"{l14:.1f}") - float(f"{fppg:.1f}"))) < 1e-6
        assert abs(sum(num(r["v"]) for r in w["rows"]) - num(w["total"])) < 1e-6
        assert abs(num(w["rows"][3]["v"]) - ps[3]) < 0.31                                # the remainder holds the rounding


def test_a_small_change_few_games_and_none():
    w = _why([0.5, 0.5, 0.3, 0.1], "31.4")
    assert w["say"] == "About the same as his season." and w["rows"] == [] and w["total"] == "+1.4"
    assert _why([0.6, 0.5, 0.3, 0.1], "31.5")["rows"]                                    # 1.5 is a change
    w = _why([5.0, 0, 0, 0], n=3)
    assert w["say"] == "Too few games to say why: it takes 4." and w["games"] == "3 games" and not w["total"]
    assert _why(None)["say"] == "The box scores behind it aren't all in yet."
    assert G.why_view(None, "30.0", "30.0", 1.5, 4) is None
    assert _why(None, DASH, n=0)["say"] == "Too few games to say why: it takes 4."               # hurt for two weeks: still said
    assert G.why_raw([], GF.ORDER, GF.VALUES, THROUGH) is None
    r = G.why_raw(_rows([(20, 30, BASE)]), GF.ORDER, GF.VALUES, THROUGH)                # nothing in the 14 days
    assert r["n"] == 0 and r["parts"] is None


def test_the_cutoff_is_config_and_missing_raises(monkeypatch, syn):
    assert league_rule("hub", "card_why_min_change") == 1.5
    from modules import data_loader as DL
    cfg = copy.deepcopy(DL._LEAGUE_CONFIG)
    del cfg["hub"]["card_why_min_change"]
    monkeypatch.setattr(DL, "_LEAGUE_CONFIG", cfg)
    with pytest.raises(UnspecifiedRule, match="card_why_min_change"):
        C.views(*syn)


def test_the_card_prints_it_after_the_tiles(syn, views, html):
    n = 0
    for k, v in views.items():
        w, h = v["season"]["why"], _pane(html[k], "stats")
        if w is None:
            assert 'data-section="why"' not in h
            continue
        n += 1
        assert h.index('class="lh-kpis"') < h.index('data-section="why"') < h.index(">Attributes<") < h.index("Fantasy points by game")
        assert w["say"].replace("'", "&#x27;") in h and h.count('class="pc-ur"') == len(w["rows"])
        l14 = v["season"]["kpis"][3]["ctx"]
        if w["total"] and w["dir"]:
            assert w["total"][1:] in l14                                              # the Last 14 tile's change
    assert n > 5


# =============================================================================
# 7. what he's worth to each team
# =============================================================================

RANGES = [{"key": "w1", "label": "Next week", "sub": "Week 8"}, {"key": "ros", "label": "Rest of season", "sub": "Weeks 8-15"}]


def _worth(vals, **kw):
    f = lambda x: None if x is None else {"v": ("+" if x > 0 else MINUS if x < 0 else "") + str(abs(round(x))), "k": x}      # noqa: E731
    return dict({"error": None, "ranges": RANGES, "default": "ros", "owner": {},
                 "values": {n: {r: {m: f(x) for m, x in ms.items()} for r, ms in rs.items()} for n, rs in vals.items()},
                 "noise": {"w1": {"value": 4.0, "edge": 2.0}, "ros": {"value": 27.0, "edge": 4.0}}}, **kw)


def test_the_worth_card_is_v2_worths_own_strings_best_first():
    w = C.worth_view(_worth({"Al One": {"ros": {"Ana": 120.4, "Ben": 178.2, "Cy": -12.0}}}), "Al One", "Ana", ["Ana", "Ben", "Cy", "Dee"])
    assert w["ranges"] == [["ros", "Rest of season"]]                                   # a range with no number isn't offered
    assert w["v"]["ros"] == [["Ben", "+178", "100.0%"], ["Ana", "+120", "67.6%"], ["Cy", MINUS + "12", "0.0%"]]
    assert w["default"] == "ros" and w["noise"] == {"ros": [27.0, 4.0]} and w["own"] == "Ana"
    assert C.worth_view(_worth({"Al One": {"w1": {"Ana": 5.0}}}), "Al One", "", ["Ana"])["default"] == "w1"


def test_no_worth_no_card(syn):
    p, cards = syn
    for w in (None, {}, {"error": "RuntimeError: boom"}, _worth({}), _worth({"Al One": {"ros": {"Ana": None}}})):
        assert C.worth_view(w, "Al One", "", ["Ana"]) is None
    q = copy.deepcopy(p)
    q["v2"].pop("worth", None)
    assert all('data-section="worth"' not in h for h in v2pub.card_html_all(q, cards).values())


def test_the_worth_card_is_on_the_page_when_the_payload_has_it(syn):
    q = copy.deepcopy(syn[0])
    z = next(x for x in q["v2"]["players"]["rows"] if x["kind"] == "rostered")
    ms = q["v2"]["team_order"]
    q["v2"]["worth"] = _worth({z["name"]: {"ros": {m: 50.0 + 10 * i for i, m in enumerate(ms)}}})
    h = _pane(v2pub.card_html_all(q, syn[1])[z["key"]], "stats")
    assert h.index(">Attributes<") < h.index('data-section="worth"') < h.index("Fantasy points by game")
    assert "keeper value isn&rsquo;t in it" in h
    blob = json.loads(re.search(r'<script type="application/json" class="pc-wdata">(.*?)</script>', h).group(1))
    assert blob["own"] == z["m"] and [x[0] for x in blob["v"]["ros"]] == ms[::-1] and set(blob["cls"]) == set(ms)
    # a free agent's number has another baseline: the script only compares when somebody has him
    assert "if(W.own&&num(W.own)!==null){" in PP.CARD_JS and "Math.abs(d)<=nz[1]?" in PP.CARD_JS and "Math.max(num(a),num(o))<=nz[0]?" in PP.CARD_JS
    assert "#/manager/'+encodeURIComponent(x[0])" in PP.CARD_JS                      # each chip opens his manager card


# =============================================================================
# the managers' names
# =============================================================================

def test_every_managers_name_on_the_card_is_in_his_colour(html):
    """Outside a team chip, a button, a pick list and the hero's band (white on his colour)."""
    seen = 0
    for k, h in html.items():
        h = re.sub(r"<script.*?</script>|<section class=\"pc-hero\".*?</section>|<button.*?</button>|<option.*?</option>", "", h, flags=re.S)
        h, n = re.subn(r'<span class="v2-mgr lh-t-(?:blue|orange|teal|plum)">[^<]*</span>', "", h)
        seen += n
        text = " ".join(re.findall(r">([^<]+)<", h))
        for m in H.MGRS:                                       # a made-up player named for a manager ("Dana Big") isn't one
            assert not re.search(rf"\b{m}\b(?!\s+[A-Z][a-z])", text), (k, m, re.search(rf".{{30}}\b{m}\b.{{20}}", text))
    assert seen > 30
    assert "'<span class=\"v2-mgr '+(R.D.cls[m]||'')" in PP.CARD_JS
    # on the hero's band his ink shade would vanish (the band IS that colour): white, whoever wraps the name
    assert "#hub .pc-hero .v2-mgr{color:inherit}" in PP.CARD_CSS and ".pc-tchip{" in PP.CARD_CSS


def test_the_card_css_paints_no_unknown_token():
    vals = tokens.values()
    for name in set(re.findall(r"var\(--([a-z0-9-]+)", PP.CARD_CSS)):
        assert name in vals or name in ("team", "team-tint", "team-ink"), name


# =============================================================================
# the calendar's squares and the picker (PC2's own checks, on the new markup)
# =============================================================================

def test_the_calendars_squares_are_each_games_points_as_printed(syn, fx, views, html):
    c = syn[0]["v2"]["players"]["card_log"]["cards"]
    for e in (fx["one"], fx["two"], fx["fa"]):
        rows = views[e["key"]]["career"]["cal"]["rows"]
        assert [r["s"] for r in rows] == [s["s"] for s in c[e["key"]]["seasons"]] == views[e["key"]]["season"]["seasons"]
        for r, s in zip(rows, c[e["key"]]["seasons"]):
            want = "".join("x" if g[2] is None else "l" if float(f"{g[2]:.1f}") < 20 else "m" if float(f"{g[2]:.1f}") < 35 else "h"
                           for g in s["g"]) + "f" * len(s.get("future") or [])
            assert r["cells"] == want
            assert "".join(f'<i class="{x}"></i>' for x in want) in html[e["key"]]
    assert "v<20?'l':v<35?'m':'h'" in PP.CARD_JS and G.BANDS == (20.0, 35.0)


def test_the_picker_lists_every_season_newest_first_under_all_seasons(fx, html):
    h = _pane(html[fx["one"]["key"]], "stats")
    sel = re.search(r"<select data-pss[^>]*>(.*?)</select>", h).group(1)
    assert re.findall(r'<option value="([^"]+)"( selected)?>([^<]+)</option>', sel) == [
        ("all", "", "All seasons"), ("2", " selected", SEASON), ("1", "", "2025-26"), ("0", "", "2024-25")]
    u = _pane(html[fx["untracked"]["key"]], "stats")                       # nothing on file: no picker, and the log says why
    assert "data-pss" not in u and G.NOT_TRACKED.replace("'", "&#x27;") in u
