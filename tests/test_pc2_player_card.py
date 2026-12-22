"""PC2: the player card rework (claude/HANDOFF_PC2_PLAYER_CARD_REWORK_2026-12-09.md):
the InfoTip above every bar (s.1), the game log (s.2), projections saved daily
and "vs proj" (s.3), past seasons' game logs and the season picker (s.4), the
career calendar and table (s.5), every remaining week of the schedule (s.6).
Synthetic: the made-up league of tests/test_hub_v2.py with
tests/hub_v2_glog_fixture.py's made-up inputs through the real engine path;
the real-state tests (slow) only read."""

import gzip
import json
import math
import os
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

import league_state                                    # noqa: F401
import test_hub_v2 as H
import hub_v2_glog_fixture as GF
from test_hub_v2_players import synth_cards

from modules.hub_v2 import card as C, glog as G, page, page_players as PP, publish as v2pub, pager, infotips, fonts
from modules import projection_log as PL, nba_gamelogs as NG, nightly

ROOT = H.ROOT
DASH, MINUS, CHECK, NDASH = "—", "−", "✓", "–"


@pytest.fixture(scope="module")
def syn():
    p = H.synth_payload()
    return p, synth_cards(p)


@pytest.fixture(scope="module")
def fx(syn):
    p, _ = syn
    return GF.inputs(p)


def _views(syn):
    p, cards = syn
    return C.views(p, cards)


def _html(syn):
    p, cards = syn
    return v2pub.card_html_all(p, cards)


def _key(p, name):
    return next(z["key"] for z in p["v2"]["players"]["rows"] if z["name"] == name)


# =============================================================================
# s.1 the InfoTip above everything
# =============================================================================

def test_an_open_popover_is_lifted_above_every_bar():
    js = page.PAGE_JS
    i = js.index("function placePop(btn,pop){")
    assert js.index("popLift(pop);", i) < js.index("getBoundingClientRect", i)           # lifted, then placed
    assert "function popLift(p){if(p.parentNode!==hub){p.v2H=p.parentNode;hub.appendChild(p);" in js
    assert "pp.hidden=true;popHome(pp);" in js                                         # closed: home again
    assert "if(!open){placePop(t,pp);}else{popHome(pp);}" in js
    j = js.index("function route(){")
    assert js.index("closeTips(null);", j) < js.index("var r=location.hash", j)        # no popover outlives its screen
    css = page.LAYOUT_CSS + PP.CARD_CSS
    assert ".lh-info__pop.v2-pop-out{z-index:30}" in page.LAYOUT_CSS
    # every other layer's z-index is under it: the card's tabs, the hero blocks, the tab bar, the overlays, the tip
    zs = [int(z) for z in re.findall(r"z-index:(\d+)", css)]
    assert max(z for z in zs if z != 30) < 30
    assert ".pc-tabs{position:sticky;top:0;z-index:5;" in PP.CARD_CSS
    assert "// PC2" not in js and "LIFTED" not in js                    # the why lives in Python, not the first load


def _chrome():
    for c in (os.environ.get("HUB_TEST_CHROME"), shutil.which("google-chrome"), shutil.which("chromium"),
              shutil.which("chrome")):
        if c:
            return c
    return None


def synthetic_page(syn) -> str:
    p, cards = syn
    from modules.hub_v2 import view
    return page.render(view.build(p, mode="preview", now=H.GEN + timedelta(hours=2)),
                       cards=v2pub.preview_cards(ROOT, p, cards))


TOP_JS = """(sel) => {
  const b = document.querySelector(sel); b.click();
  const pop = document.getElementById(b.getAttribute('aria-controls'));
  const r = pop.getBoundingClientRect(), t = document.querySelector('.pc-tabs').getBoundingClientRect();
  const x0 = Math.max(r.left, t.left) + 2, x1 = Math.min(r.right, t.right) - 2;
  const y0 = Math.max(r.top, t.top) + 2, y1 = Math.min(r.bottom, t.bottom) - 2;
  const over = x1 > x0 && y1 > y0;
  const x = over ? (x0 + x1) / 2 : (r.left + r.right) / 2, y = over ? (y0 + y1) / 2 : (r.top + r.bottom) / 2;
  const hit = document.elementFromPoint(x, y);
  const ok = !!hit && (hit === pop || pop.contains(hit));
  b.click();
  return {ok, over, hit: hit ? hit.className + '' : null, home: pop.parentNode === b.parentNode};
}"""


@pytest.mark.slow
def test_the_tile_tips_are_above_the_cards_tabs_in_a_real_browser(tmp_path, syn):
    """Headless Chrome (HUB_TEST_CHROME): OVR's, POT's and DUR's InfoTips, on the
    card at rest and scrolled so its sticky tabs sit under them: the top element
    at the tip's centre (over the tabs, where they overlap) is the tip."""
    pw = pytest.importorskip("playwright.sync_api")
    chrome = _chrome()
    if chrome is None:
        pytest.skip("no Chrome here (HUB_TEST_CHROME)")
    f = tmp_path / "p.html"
    f.write_text(synthetic_page(syn), encoding="utf-8")
    p, _ = syn
    key = next(z["key"] for z in p["v2"]["players"]["rows"] if z["kind"] == "rostered" and z.get("arch"))
    with pw.sync_playwright() as P:
        b = P.chromium.launch(executable_path=chrome)
        pg = b.new_page(viewport={"width": 390, "height": 844})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f.as_uri() + f"#/players/{key}")
        pg.wait_for_selector(".pc-tiles")
        seen_over = 0
        for scroll in (0, None):
            if scroll is None:                       # the tabs stuck at the top, the tiles just under them
                pg.evaluate("() => { const t = document.querySelector('.pc-tiles').getBoundingClientRect();"
                            " window.scrollBy(0, t.top - 4); }")
            for i in range(3):
                r = pg.evaluate(TOP_JS, f".pc-tiles .pc-tile:nth-child({i + 1}) .lh-info > button")
                assert r["ok"], (scroll, i, r)
                assert r["home"]                     # closed: back in its tile
                seen_over += r["over"]
        assert seen_over, "no tip overlapped the tabs: the check proved nothing"
        assert not errs, errs
        b.close()


# =============================================================================
# s.2 the game log
# =============================================================================

def test_the_game_log_has_every_row_type_newest_first(syn, fx):
    p, _ = syn
    v = _views(syn)
    one = fx["one"]
    lg = v[one["key"]]["season"]["log"]
    rows = lg["rows"]
    games = sorted(d for d in fx["team_dates"][one["nba"]] if d <= GF.THROUGH.isoformat())
    assert len(rows) == len(games)                                  # every team game through the last finished day
    days = [r["day"] for r in rows]
    want = [f"{date.fromisoformat(d):%a %b} {date.fromisoformat(d).day}"
            for d in reversed(games)]
    assert days == want                                             # newest first
    why = {r["miss"] for r in rows if r["miss"]}
    assert {"Out · ankle (O)", "Out (injury entry)", "Rest", "Did not play"} <= why
    played = [r for r in rows if not r["miss"]]
    assert all(r["fp"] and r["min"] != DASH and len(r["cats"]) == 7 and "-" in r["fg"] for r in played)
    assert {r["start"] for r in rows} <= {CHECK, NDASH, ""} and CHECK in {r["start"] for r in rows}
    fa = v[fx["fa"]["key"]]["season"]["log"]["rows"]
    assert {r["start"] for r in fa} == {""}                          # not rostered: blank
    h = _html(syn)[one["key"]]
    assert ">Game log<" in h and ">Last 5 games<" not in h
    assert h.count('<td colspan="12" class="pc-why">') == sum(1 for r in rows if r["miss"])
    for col in ("Date", "Opp", "FP", "vs proj", "MIN", "PTS", "REB", "AST", "STL", "BLK", "TO", "3PM", "FG", "FT",
                "Start"):
        assert f">{col}</th>" in h


def test_a_missed_game_never_gets_a_reason_nobody_recorded(fx):
    tags = {"2026-11-03": ({"A": "HEALTHY"}, {"A": "Knee"})}
    r = G.Reasons(tags, lambda iso: None, [], lambda iso: 3)
    assert r.reason_of("A", "2026-11-03", set()) == "Did not play"           # healthy: no reason
    assert r.reason_of("A", "2026-11-04", set()) == "Did not play"           # no record that day
    r = G.Reasons({"2026-11-03": ({"A": "Q"}, {})}, lambda iso: None, [], lambda iso: 3)
    assert r.reason_of("A", "2026-11-03", set()) == "Out (Q)"
    # an entry covers its out weeks until its return date
    ent = [{"player_name": "A", "out_weeks": [3], "return_date": "2026-11-05"}]
    r = G.Reasons({}, lambda iso: ent, [], lambda iso: 3)
    assert r.reason_of("A", "2026-11-04", set()) == "Out (injury entry)"
    assert r.reason_of("A", "2026-11-05", set()) == "Did not play"
    # a b2b rest entry: only a back-to-back's second night, while the entry is live
    rest = [{"player": "A", "kind": "b2b", "from": "2026-11-01", "to": "2026-11-20"}]
    r = G.Reasons({}, lambda iso: None, rest, lambda iso: 3)
    assert r.reason_of("A", "2026-11-04", {"2026-11-03", "2026-11-04"}) == "Rest"
    assert r.reason_of("A", "2026-11-06", {"2026-11-06"}) == "Did not play"
    assert r.reason_of("A", "2026-11-21", {"2026-11-20", "2026-11-21"}) == "Did not play"
    spans = G.rest_spans([{"action": "rest", "player": "A", "at": "2026-11-01T10:00:00-08:00", "after": {"kind": "b2b"}},
                          {"action": "rest-remove", "player": "A", "at": "2026-11-20T10:00:00-08:00"}],
                         {"rest": [{"player_name": "B", "kind": "1 in 4", "set_at": "2026-11-30T13:39:48-08:00"}]})
    assert spans == [{"player": "A", "kind": "b2b", "from": "2026-11-01", "to": "2026-11-20"},
                     {"player": "B", "kind": "1 in 4", "from": "2026-11-30", "to": None}]


def test_the_tag_that_counts_is_the_last_before_the_first_tip():
    tz = timezone(timedelta(hours=-8))
    rec = [{"league_day": "2026-11-03", "taken_at": "2026-11-03T00:05:00-08:00",
            "tags": {"rostered": {"A": "Q"}, "free_agents": {}, "notes": {"A": {"injury_note": "Ankle"}}}},
           {"league_day": "2026-11-03", "taken_at": "2026-11-03T15:00:00-08:00",
            "tags": {"rostered": {"A": "O"}, "free_agents": {}, "notes": {"A": {"injury_note": "Knee"}}}},
           {"league_day": "2026-11-03", "taken_at": "2026-11-03T21:00:00-08:00",
            "tags": {"rostered": {"A": "HEALTHY"}, "free_agents": {}, "notes": {}}}]
    t = G.tag_days(rec, lambda d: datetime(2026, 11, 3, 16, 0, tzinfo=tz))
    assert t["2026-11-03"][0]["A"] == "O" and t["2026-11-03"][1]["A"] == "Knee"


def test_fp_is_the_categories_on_every_tracked_game(fx):
    """FP recomputed from the categories equals the cache's FP on every played
    game, except a stat-corrected day, where the categories score the
    correction (player_actuals' rule) and the FP shown stays the cache's."""
    p = H.synth_payload()
    cl = GF.card_log(p, fx)
    n = corrected = 0
    for e in fx["cast"]:
        c = cl["cards"][e["key"]]
        if c["log"] is None:
            continue
        rec = next(r for r in fx["actuals"]["players"].values() if r["name"] == e["name"])
        for r in c["log"]:
            if r[3] is None:
                continue
            n += 1
            assert r[3] == rec["days"][r[0]][0]                                    # the cache's FP, as is
            got = round(sum(x * GF.VALUES[k] for x, k in zip(r[7], GF.ORDER)), 2)
            if r[0] in (rec.get("cat_corrections") or {}):
                corrected += 1
                assert got == rec["cat_corrections"][r[0]] and got != r[3]
            else:
                assert abs(got - r[3]) < 0.005, (e["name"], r[0], got, r[3])
    assert n > 100 and corrected == 1


@pytest.mark.slow
def test_real_fp_is_the_categories_on_every_tracked_game():
    """Today's cache (read-only): every tracked player's every played day, the
    game log's row against the categories at the league's values."""
    from modules import player_actuals as pa
    blob = pa.load(ROOT, required=False)
    if blob is None:
        pytest.skip("no data/player_actuals.json here")
    vals = dict(zip(blob["cats"]["order"], blob["cats"]["values"]))
    first = date.fromisoformat(blob["first_day"])
    through = max(date.fromisoformat(d) for r in blob["players"].values() for d in r["days"])
    ix = PL.Index([])
    n = 0
    for rec in blob["players"].values():
        played = {d for d, (_p, g) in rec["days"].items() if int(g) == 1}
        if any((first + timedelta(days=i)).isoformat() not in rec["days"] for i in range((through - first).days + 1)):
            continue
        rows = G.game_log(rec, rec["name"], first=first, through=through, team_now="T", team_dates={"T": played},
                          opp_of={}, week_of=lambda iso: None, projix=ix, started={},
                          reasons=G.Reasons({}, lambda iso: None, [], lambda iso: None))
        for r in rows:
            assert r[3] == rec["days"][r[0]][0]
            got = round(sum(x * vals[k] for x, k in zip(r[7], blob["cats"]["order"])), 2)
            corr = (rec.get("cat_corrections") or {}).get(r[0])
            assert abs(got - (r[3] if corr is None else corr)) < 0.005, (rec["name"], r[0])
            n += 1
    assert n > 1000


def test_ten_rows_a_page_with_page_buttons_newest_page_first(syn, fx):
    h = _html(syn)[fx["one"]["key"]]
    v = _views(syn)[fx["one"]["key"]]["season"]["log"]
    n = len(v["rows"])
    assert n > 10 and v["pages"] == math.ceil(n / 10)
    box = h[h.index('<div data-pgbox>'):]
    assert '<table class="lh-table pc-log" data-pg="10">' in box
    rows = re.findall(r'<tr data-i="(\d+)"( data-pgoff)?', box)
    assert [int(i) for i, _o in rows] == list(range(n))
    assert all(bool(o) == (int(i) >= 10) for i, o in rows)                      # page 1 shown first
    assert box.count('class="v2-pgb"') == math.ceil(n / 10) and 'aria-current="page"' in box
    assert pager.nav_html(n) in box
    css = PP.CARD_CSS
    assert ".pc-log th.pc-l-day,.pc-log td.pc-l-day{position:sticky;left:0;" in css   # the date column sticky


def test_an_untracked_player_says_so_and_a_lagging_one_too(syn, fx):
    v = _views(syn)
    u = v[fx["untracked"]["key"]]["season"]["log"]
    assert u == {"rows": [], "pages": 0, "note": G.NOT_TRACKED}
    h = _html(syn)[fx["untracked"]["key"]]
    assert G.NOT_TRACKED.replace("'", "&#x27;") in h or G.NOT_TRACKED in h
    assert "<table class=\"lh-table pc-log\"" not in h                       # never an empty table
    assert G.log_view({"log": None, "lag": True}, [])["note"] == G.LAG
    assert G.log_view(None, [], "boom")["note"] == G.LOG_ERR


# =============================================================================
# s.3 the projection log and vs proj
# =============================================================================

class _Data:
    """A FantasyData stand-in: PLAYERLIST rows and the NBA schedule."""

    def __init__(self, rows, games):
        import pandas as pd
        self.playerlist = pd.DataFrame(rows, columns=["player_name", "player_nba_team", "projectedFPPG"])
        self.nba_schedule = {"games": games}
        self.schedule = {"weeks": [{"week": 1, "start_date": "2026-10-20", "end_date": "2026-10-25"},
                                   {"week": 2, "start_date": "2026-10-26", "end_date": "2026-11-01"}]}

    def get_player_projection(self, n):
        r = self.playerlist[self.playerlist["player_name"] == n]
        return None if r.empty else float(r["projectedFPPG"].iloc[0])


def test_the_log_writes_one_row_per_player_per_game_and_keeps_the_first():
    d = _Data([["Al One", "AAA", 30.0], ["Bo Two", "BBB", 20.0], ["Cy Three", "CCC", 10.0]],
              [{"date": "2026-10-28T00:00:00Z", "home": "AAA", "away": "BBB"}])
    rows, cnt = PL.day_rows(d, ["Al One", "Bo Two", "Cy Three", "No Body"], date(2026, 10, 28), run_id="r1",
                            mode="nightly", at="t", ix=PL.Index([]), effective=lambda n: 31.0)
    assert [(r["player"], r["team"], r["proj"], r["eff"]) for r in rows] == [("Al One", "AAA", 30.0, 31.0),
                                                                            ("Bo Two", "BBB", 20.0, 31.0)]
    assert cnt == {"with_game": 2, "already": 0, "no_projection": 0}         # Cy's team has no game; No Body isn't listed
    # a later run the same day writes nothing for a player already logged
    ix = PL.Index(rows)
    d.playerlist.loc[0, "projectedFPPG"] = 99.0
    again, cnt = PL.day_rows(d, ["Al One", "Bo Two"], date(2026, 10, 28), run_id="r2", mode="afternoon", at="t2",
                             ix=ix, effective=None)
    assert again == [] and cnt["already"] == 2
    # the reader keeps the FIRST row of a key, whatever the file holds
    dup = rows + [dict(rows[0], proj=99.0, run_id="r2")]
    assert PL.game_projection(PL.Index(dup), "Al One", "2026-10-28", 2) == {"proj": 30.0, "kind": "day",
                                                                            "source": "r1"}


def test_the_step_logs_before_the_first_tip_only_and_backfills_once(tmp_path, monkeypatch):
    from modules import price_lock
    tz = timezone(timedelta(hours=-8))
    d = _Data([["Al One", "AAA", 30.0]], [{"date": "2026-10-28T00:00:00Z", "home": "AAA", "away": "BBB"}])
    monkeypatch.setattr(PL, "tracked_names", lambda base: ["Al One"])
    monkeypatch.setattr(PL, "effective_of", lambda data: (lambda n: 30.5))
    monkeypatch.setattr(price_lock, "first_tip", lambda day, sched: datetime(2026, 10, 28, 16, 0, tzinfo=tz))
    cap = [{"path": "x", "rel": "made-up.xlsx", "kind": "snapshot", "fetched_at": "2026-10-19T10:00:00",
            "day": date(2026, 10, 19)}]
    monkeypatch.setattr(PL, "captures", lambda base: cap)
    monkeypatch.setattr(PL, "_projector", lambda data, path: (lambda n: {"Al One": 28.0, "Bo Two": 18.0}.get(n),
                                                             {"player_name": ["Al One", "Bo Two"],
                                                              "player_nba_team": ["AAA", "BBB"]}))
    out = PL.step(tmp_path, now=datetime(2026, 10, 28, 0, 5, tzinfo=tz), run_id="n1", mode="nightly", data=d)
    rows = PL.read(tmp_path)
    assert out["day_rows"] == 1 and out["week_rows"] == 4                       # weeks 1 and 2 began before the 28th
    assert {(r["kind"], r.get("week"), r["player"]) for r in rows if r["kind"] == "week"} == \
        {("week", 1, "Al One"), ("week", 1, "Bo Two"), ("week", 2, "Al One"), ("week", 2, "Bo Two")}
    out = PL.step(tmp_path, now=datetime(2026, 10, 28, 15, 0, tzinfo=tz), run_id="a1", mode="afternoon", data=d)
    assert out["written"] == 0                                                   # logged already; backfilled already
    out = PL.step(tmp_path, now=datetime(2026, 10, 28, 17, 0, tzinfo=tz), run_id="r1", mode="refresh", data=d)
    assert out["written"] == 0 and "after today's first tip" in out["skipped"]
    assert len(PL.read(tmp_path)) == 5


def test_a_weeks_capture_is_the_latest_on_or_before_its_first_day():
    def c(kind, stamp):
        return {"kind": kind, "rel": f"{kind}-{stamp}", "fetched_at": stamp, "day": date.fromisoformat(stamp[:10])}
    caps = [c("snapshot", "2026-10-13T16:39:36"), c("snapshot", "2026-10-26T22:09:19"),
            c("point_in_time", "2026-10-26T22:09:19"), c("pretip", "2026-11-23T02:07:57-08:00"),
            c("point_in_time", "2026-11-24T07:29:47-08:00")]
    assert PL.weekly_source(caps, date(2026, 10, 20), date(2026, 10, 25))["rel"] == "snapshot-2026-10-13T16:39:36"
    # the same fetch in two places: the point-in-time capture (the tie order) over the snapshot
    assert PL.weekly_source(caps, date(2026, 10, 26), date(2026, 11, 1))["kind"] == "point_in_time"
    # the pre-tip copy on the week's first day beats the capture made the next day
    assert PL.weekly_source(caps, date(2026, 11, 23), date(2026, 11, 29))["kind"] == "pretip"
    # none on or before: the earliest during the week; none at all: None
    assert PL.weekly_source(caps[3:], date(2026, 11, 22), date(2026, 11, 29))["kind"] == "pretip"
    assert PL.weekly_source(caps[:1], date(2026, 10, 1), date(2026, 10, 7)) is None


def test_vs_proj_reads_the_day_row_then_the_weeks_and_never_makes_one_up(syn, fx):
    v = _views(syn)
    p, _ = syn
    cl = p["v2"]["players"]["card_log"]["cards"]
    one = fx["one"]
    kinds = {r[0]: r[5] for r in cl[one["key"]]["log"] if r[3] is not None}
    assert {k for d, k in kinds.items() if d >= GF.LOG_START.isoformat()} == {"day"}
    assert {k for d, k in kinds.items() if d < GF.LOG_START.isoformat()} == {"week"}
    lg = v[one["key"]]["season"]["log"]["rows"]
    assert any(r.get("vw") for r in lg) and any(r.get("vw") is False for r in lg if not r["miss"])
    # the free agent has no projection log rows: every vs proj a dash
    fa = [r for r in v[fx["fa"]["key"]]["season"]["log"]["rows"] if not r["miss"]]
    assert fa and {r["vs"] for r in fa} == {DASH} and {r["vdir"] for r in fa} == {""}


def test_three_games_vs_proj_recounted_by_hand(syn, fx):
    """Independent of glog: the cache's FP and the log's projection, subtracted
    here, against the strings on the rendered card (one decimal, sign, colour)."""
    p, _ = syn
    one = fx["one"]
    rec = next(r for r in fx["actuals"]["players"].values() if r["name"] == one["name"])
    proj = {r["date"]: r["proj"] for r in fx["plog"] if r["kind"] == "day" and r["player"] == one["name"]}
    wk = {r["week"]: r["proj"] for r in fx["plog"] if r["kind"] == "week" and r["player"] == one["name"]}
    played = sorted(d for d, (_p, g) in rec["days"].items() if g == 1)
    picks = [d for d in played if d in proj][-2:] + [played[0]]
    h = _html(syn)[one["key"]]
    for d in picks:
        pr = proj[d] if d in proj else wk[fx["week_of"](d)]
        diff = rec["days"][d][0] - pr
        want = ("+" if diff > 0.05 else MINUS if diff < -0.05 else "") + f"{abs(diff):.1f}"
        day = date.fromisoformat(d)
        m = re.search(rf'<td class="pc-l-day">{day:%a %b} {day.day}</td><td>[^<]*</td>'
                      rf'<td><b>([^<]+)</b></td><td class="lh-delta([^"]*)">([^<]+)</td>', h)
        assert m, d
        assert m.group(1) == f"{rec['days'][d][0]:.1f}" and m.group(3) == want
        assert ("lh-delta--up" in m.group(2)) == (diff > 0.05) and ("pc-vw" in m.group(2)) == (d not in proj)


def test_the_runs_save_the_log_softly_before_actuals():
    for mode in ("nightly", "refresh", "pretip", "poll", "afternoon"):
        st = nightly.STEPS[mode]
        assert st.index("projlog") == st.index("actuals") - 1, mode
    for mode in ("refresh_facts", "closing", "closing_hub", "window"):
        assert "projlog" not in nightly.STEPS[mode]
    r = nightly.Run(ROOT, mode="nightly", echo=lambda *a: None)

    def boom(*a, **k):
        raise RuntimeError("no capture")
    import modules.projection_log as m
    old = m.step
    m.step = boom
    try:
        out = r.step_projlog()
    finally:
        m.step = old
    assert out.startswith("FAILED (recorded, the run goes on): RuntimeError: no capture")
    assert r.ctx["projlog"]["error"] == "RuntimeError: no capture"
    assert any(x.startswith("PROJECTION LOG FAILED") for x in r.ctx["cards_lines"])


# =============================================================================
# s.4 past seasons: the fetch, the file, the season picker
# =============================================================================

NEW_PAGE = """<html><table class="stats_table" id="player_game_log_reg"><thead><tr><th data-stat="ranker">Rk</th></tr></thead>
<tbody>
<tr><th data-stat="ranker">1</th><td data-stat="date">2024-10-22</td><td data-stat="team_name_abbr">BRK</td>
<td data-stat="game_location">@</td><td data-stat="opp_name_abbr">PHO</td><td data-stat="mp">34:30</td>
<td data-stat="fg">8</td><td data-stat="fga">15</td><td data-stat="fg3">2</td><td data-stat="ft">4</td>
<td data-stat="fta">5</td><td data-stat="trb">7</td><td data-stat="ast">6</td><td data-stat="stl">1</td>
<td data-stat="blk">0</td><td data-stat="tov">3</td><td data-stat="pts">22</td></tr>
<tr class="thead"><th data-stat="ranker">Rk</th></tr>
<tr><th data-stat="ranker">2</th><td data-stat="date">2024-10-24</td><td data-stat="team_name_abbr">BRK</td>
<td data-stat="game_location"></td><td data-stat="opp_name_abbr">CHO</td><td data-stat="reason" colspan="20">Inactive</td></tr>
<tr class="partial_table"><th data-stat="ranker">2</th><td data-stat="player_game_num_career"> </td>
<td data-stat="team_game_num_season">3</td><td data-stat="date"><a href="/b.html">2024-10-26</a></td>
<td data-stat="team_name_abbr"><a>BRK</a></td><td data-stat="game_location">@</td><td data-stat="opp_name_abbr"><a>BOS</a></td>
<td data-stat="game_result"><a>L, 100-110</a></td><td class="center " data-stat="is_starter" colspan="26" >Did Not Dress</td></tr>
</tbody></table>
<table id="player_game_log_post"><tbody><tr><td data-stat="date">2025-04-20</td></tr></tbody></table></html>"""
OLD_PAGE = """<table id="pgl_basic"><tbody><tr><td data-stat="date_game">2018-10-17</td><td data-stat="team_id">LAL</td>
<td data-stat="game_location"></td><td data-stat="opp_id">POR</td><td data-stat="mp">37:12</td><td data-stat="fg">10</td>
<td data-stat="fga">19</td><td data-stat="fg3">1</td><td data-stat="ft">5</td><td data-stat="fta">8</td>
<td data-stat="trb">12</td><td data-stat="ast">6</td><td data-stat="stl">1</td><td data-stat="blk">1</td>
<td data-stat="tov">5</td><td data-stat="pts">26</td></tr></tbody></table>"""
STATS = ["FGM", "FGA", "FTM", "FTA", "3PTM", "PTS", "REB", "AST", "ST", "BLK", "TO"]


def test_a_game_log_page_is_read_new_layout_and_old():
    rows = NG.parse_gamelog(NEW_PAGE, "doejo01", "2024-25", STATS)
    assert rows == [["2024-10-22", "BKN", "@PHX", [8, 15, 4, 5, 2, 22, 7, 6, 1, 0, 3], 35, None],
                    ["2024-10-24", "BKN", "CHA", None, None, "Inactive"],
                    ["2024-10-26", "BKN", "@BOS", None, None, "Did Not Dress"]]   # the live layout (12-10 probe)
    assert NG.game_fp(rows[0][3], STATS, GF.VALUES) == round(8 - 0.45 * 15 + 4 - 0.75 * 5 + 6 + 11 + 10.5 + 12 + 3
                                                             - 6, 2)
    old = NG.parse_gamelog(OLD_PAGE, "doejo01", "2018-19", STATS)
    assert old == [["2018-10-17", "LAL", "POR", [10, 19, 5, 8, 1, 26, 12, 6, 1, 1, 5], 37, None]]
    with pytest.raises(NG.ShapeError, match="no column"):
        NG.parse_gamelog(NEW_PAGE.replace('data-stat="tov"', 'data-stat="turnovers"'), "doejo01", "2024-25", STATS)
    with pytest.raises(NG.ShapeError, match="identity"):
        NG.parse_gamelog(NEW_PAGE.replace('data-stat="pts">22', 'data-stat="pts">23'), "doejo01", "2024-25", STATS)
    narrow = NEW_PAGE.replace('colspan="26" >Did Not Dress', 'colspan="1" >Did Not Dress')
    assert NG.parse_gamelog(narrow, "doejo01", "2024-25", STATS)[-1][5] == "Did Not Dress"   # the 1-wide row
    with pytest.raises(NG.ShapeError, match="no column"):
        NG.parse_gamelog(NEW_PAGE.replace('colspan="26" >Did Not Dress', 'colspan="1" >Rained out'),
                         "doejo01", "2024-25", STATS)                     # an unknown text still refuses
    with pytest.raises(NG.ShapeError, match="no column"):                  # no stats and no spanning cell
        NG.parse_gamelog(NEW_PAGE.replace('colspan="26" >Did Not Dress', '>Rained out'), "doejo01", "2024-25", STATS)
    with pytest.raises(NG.ShapeError, match="no regular-season game log table"):
        NG.parse_gamelog("<html></html>", "doejo01", "2024-25", STATS)


def test_a_cached_page_is_never_fetched_again(tmp_path):
    calls = []

    def fetch(url):
        calls.append(url)
        return NEW_PAGE
    c = NG.cache_path(tmp_path, "doejo01", "2024-25")
    t1 = NG.get_page(tmp_path, "doejo01", "2024-25", fetch=fetch, sleeper=lambda s: None)
    t2 = NG.get_page(tmp_path, "doejo01", "2024-25", fetch=fetch, sleeper=lambda s: None)
    assert t1 == t2 == NEW_PAGE and calls == ["https://www.basketball-reference.com/players/d/doejo01/gamelog/2025"]
    with pytest.raises(NG.RefetchRefused):
        NG.fetch_page("any", c, fetch=fetch)
    assert len(calls) == 1
    # polite: a second fetch waits PACE first
    waits = []
    NG.get_page(tmp_path, "doejo01", "2023-24", fetch=fetch, sleeper=waits.append, state={"fetched": 1})
    assert waits == [NG.PACE]


def _world(tmp_path, pages):
    """A made-up folder: rosters, a league log, cached season pages."""
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "ROSTERS.json").write_text(json.dumps({"rosters": {"Marcus": ["Jo Doe"]}}))
    (tmp_path / "data" / "historical").mkdir(parents=True)
    log = [{"season_key": "2024-25", "date": "2024-10-22", "player_name": "Jo Doe", "player_id": 5,
            "manager": "Marcus", "had_game": True, "is_injured": False,
            "fantasy_points": NG.game_fp([8, 15, 4, 5, 2, 22, 7, 6, 1, 0, 3], STATS, GF.VALUES)},
           {"season_key": "2024-25", "date": "2024-10-24", "player_name": "Jo Doe", "player_id": 5,
            "manager": "Marcus", "had_game": True, "is_injured": True, "fantasy_points": 0.0}]
    (tmp_path / "data" / "historical" / "HISTORICAL_PLAYERLOG.json").write_text(json.dumps(log))
    cache = tmp_path / "data" / ".cache"
    cache.mkdir(parents=True)
    for s in pages:
        (cache / f"bbref_per_game_{s}.html").write_text(
            '<tr><td data-append-csv="doejo01" data-stat="name_display"><a>Jo Doe</a></td></tr>'
            '<tr><td data-append-csv="roero01" data-stat="name_display"><a>Ro Roe</a></td></tr>')


def test_the_plan_the_fetch_the_check_and_the_file(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import fetch_nba_gamelogs as F
    monkeypatch.setattr(NG, "FIRST", "2024-25")
    _world(tmp_path, ["2024-25", "2025-26"])
    pl = NG.plan(tmp_path, current="2026-27")
    assert pl["seasons"] == ["2024-25", "2025-26"] and pl["matched"] == 1 and pl["unmatched"] == []
    assert [(b, s) for b, s, _n in pl["pages"]] == [("doejo01", "2024-25"), ("doejo01", "2025-26")]
    assert pl["minutes"] == round(2 * NG.PACE / 60, 1)
    # the run: no network but the stand-in; the second page misreads and the check refuses
    (tmp_path / "config" / "league_config.json").write_text(json.dumps(
        {"yahoo_settings": {"stat_values": GF.VALUES}}))
    monkeypatch.setattr("modules.nba_seasons._config", lambda base: {"yahoo_settings": {"stat_values": GF.VALUES}})
    said = []
    assert F.main(["--base-path", str(tmp_path), "--plan"], log=said.append) == 0
    assert not NG.cache_path(tmp_path, "doejo01", "2024-25").exists()           # --plan fetches nothing
    bad = NEW_PAGE.replace('data-stat="trb">7', 'data-stat="trb">9')            # 3 points too many: the check differs
    rc = F.main(["--base-path", str(tmp_path)], fetch=lambda url: bad, sleeper=lambda s: None, log=said.append)
    assert rc == 1 and any(x.startswith("CHECK DIFFERS") for x in said)
    assert not (tmp_path / NG.RELPATH).exists()
    # the cache holds the bad pages now: they are never fetched again, so a rerun refuses the same way
    calls = []
    assert F.main(["--base-path", str(tmp_path)], fetch=lambda u: calls.append(u) or NEW_PAGE,
                  sleeper=lambda s: None, log=said.append) == 1 and calls == []
    for s in ("2024-25", "2025-26"):
        NG.cache_path(tmp_path, "doejo01", s).write_text(NEW_PAGE.replace("2024-", f"{s[:4]}-"))
    said.clear()
    assert F.main(["--base-path", str(tmp_path)], fetch=lambda u: 1 / 0, sleeper=lambda s: None,
                  log=said.append) == 0
    blob = NG.load(tmp_path)
    assert blob["players"]["doejo01"]["name"] == "Jo Doe" and blob["players"]["doejo01"]["yahoo"] == "5"
    assert set(blob["players"]["doejo01"]["seasons"]) == {"2024-25", "2025-26"}
    assert blob["check"]["compared"] == 1 and blob["check"]["identical"] == 1
    assert any(x.startswith("CHECK PASSED") for x in said)


def test_the_season_picker_lists_each_season_on_file(syn, fx):
    v = _views(syn)
    h = _html(syn)
    one = v[fx["one"]["key"]]["season"]
    assert [c["s"] for c in one["charts"]] == GF.PAST + ["2026-27"] and one["chart_default"] == "2026-27"
    hh = h[fx["one"]["key"]]
    opts = re.findall(r'<option value="([^"]+)"( selected)?>', hh)
    assert [o for o, _s in opts] == ["2026-27"] + GF.PAST[::-1] and [s for _o, s in opts] == [" selected", "", ""]
    panes = re.findall(r'<div data-pcs-of="[^|]+\|([^"]+)"( hidden)?>', hh)
    assert panes == [("2024-25", " hidden"), ("2025-26", " hidden"), ("2026-27", "")]
    # one season on file: no picker; none (the untracked player with no past): this season's bars as before
    two = h[fx["two"]["key"]]
    assert "data-pcs=" in two
    un = v[fx["untracked"]["key"]]["season"]
    assert un["charts"] == [] and un["bars"] is not None
    # the chart: played bars, missed marks, the caption and this season's average = the card's FPPG
    p, _ = syn
    z = next(r for r in p["v2"]["players"]["rows"] if r["key"] == fx["one"]["key"])
    cur = one["charts"][-1]
    n_missed = sum(1 for b in cur["bars"] if b["miss"])
    assert n_missed == sum(1 for r in one["log"]["rows"] if r["miss"]) >= len(fx["misses"][fx["one"]["name"]])
    assert cur["caption"] == f"{len(cur['bars']) - n_missed} of {len(cur['bars'])} games · avg {z['fppg']}"
    assert cur["avg"]["t"] == f"avg {z['fppg']}"


def test_past_seasons_are_scored_at_todays_values(fx):
    s = G.past_seasons(fx["gamelogs"], fx["one"]["name"], GF.VALUES)
    raw = next(p for p in fx["gamelogs"]["players"].values() if p["name"] == fx["one"]["name"])
    for sea in s:
        for g, r in zip(sea["g"], raw["seasons"][sea["s"]]):
            assert g[2] == (None if r[3] is None else GF.fp(r[3]))
    assert s[1]["teams"] == ["ARC", "ZPH"]                                     # traded: both teams, in order


# =============================================================================
# s.5 the career calendar and the season table
# =============================================================================

def test_the_calendar_agrees_with_the_chart(syn, fx):
    v = _views(syn)
    for k in (fx["one"]["key"], fx["two"]["key"], fx["fa"]["key"]):
        cv = v[k]
        cal = cv["career"]["cal"]["rows"]
        assert [r["s"] for r in cal] == [c["s"] for c in cv["season"]["charts"]]           # oldest at top
        for r, ch in zip(cal, cv["season"]["charts"]):
            past = [c for c in r["cells"] if c["c"] != "f"]
            assert len(past) == len(ch["bars"])
            for c, b in zip(past, ch["bars"]):
                assert (c["c"] == "x") == b["miss"]
                if not b["miss"]:
                    fp = float(b["label"].rsplit(": ", 1)[1])
                    assert c["c"] == ("l" if fp < 20 else "m" if fp < 35 else "h")
                    assert c["label"] == b["label"]
    # this season's grey cells: his team's games after the last finished day
    cur = v[fx["one"]["key"]]["career"]["cal"]["rows"][-1]
    fut = sorted(d for d in fx["world"]["team_dates"][fx["one"]["nba"]] if d > GF.THROUGH)
    assert sum(1 for c in cur["cells"] if c["c"] == "f") == len(fut)
    assert v[fx["one"]["key"]]["career"]["cal"]["key"] == [("l", "Under 20.0"), ("m", "20.0–35.0"), ("h", "35.0+"),
                                                           ("x", "Missed"), ("f", "To come")]
    h = _html(syn)[fx["one"]["key"]]
    assert ">Career calendar<" in h and "FPPG by season" not in h and "v2-cline" not in h   # the line chart is gone


def test_a_season_row_carries_the_old_by_season_table(syn, fx):
    """CC1: the table under the calendar is gone; its facts are on the season's row, to the digit."""
    v, hs = _views(syn), _html(syn)
    for k in (fx["one"]["key"], fx["two"]["key"]):
        assert "By season" not in hs[k]
        car = v[k]["career"]
        for r, t in zip(car["cal"]["rows"], car["table"]):
            assert r["s"] == t["s"] and r["t"] is t and r["fppg"] == t["fppg"]
            if t["s"] != "2026-27":                           # this season's GP is the Players row's own (a made-up one here)
                assert str(sum(1 for x in r["v"].split(",") if x)) == t["gp"]
            assert len(r["v"].split(",")) == len(r["d"].split(",")) == len(r["o"])


def test_the_career_calendars_stretches():
    """CC1: the shortcuts, the long absences, the owners by day, and the career's tiles."""
    own = G.owner_days([{"date": "2025-11-01", "manager": "Ana"}, {"date": "2025-11-02", "manager": ""}],
                       [{"date": "2026-11-01T00:00", "manager": "Ben"}])
    assert own == {"2025-11-01": "Ana", "2026-11-01": "Ben"}
    days = [f"2025-11-{d:02d}" for d in range(1, 31)]
    g = [[d, "@ BOS", None if 5 <= i < 15 else 30.0 + i, ""] for i, d in enumerate(days)]
    c = G.calendar_view([{"s": "2025-26", "g": g, "future": []}], {d: "Ana" for d in days[:20]})
    assert [q[1:] for q in c["quick"]] == [(0, 29), (15, 29)]          # never "last 82" of 30 games
    assert [x[1:] for x in c["outs"]] == [(5, 14)] and c["outs"][0][0].endswith("10 games")
    t = {k: v for k, v, _ in c["sum"]["tiles"]}
    fps = [x[2] for x in g if x[2] is not None]
    assert t["FPPG"] == f"{sum(fps) / 20:.1f}" and t["Played"] == "20" and t["Missed"] == "33.3%"
    assert t["Longest out"] == "10" and t["Best game"] == "59.0"
    assert c["sum"]["owners"][0][0] == "Ana" and c["sum"]["owners"][0][1].startswith("10 games")
    g[5][2] = 30.0                                                    # nine in a row is no shortcut
    assert G.calendar_view([{"s": "2025-26", "g": g, "future": []}])["outs"] == []


def test_the_table_phrases_are_computed_never_guessed():
    card = {"ownership_timeline": [
        {"season": "2023-24", "events": [{"manager": "Nick", "acquired_via": "draft"}]},
        {"season": "2024-25", "events": [{"manager": "Nick", "acquired_via": "keeper"},
                                         {"manager": "Hayden", "acquired_via": "trade"}]},
        {"season": "2025-26", "events": [{"manager": "Benton", "acquired_via": "waiver"},
                                         {"manager": "Garrett", "acquired_via": "waiver"}]}],
        "draft_history": [{"season": "2023-24", "manager": "Nick", "round": 4, "pick_number": None, "is_keeper": False},
                          {"season": "2024-25", "manager": "Nick", "round": 12, "pick_number": 47, "is_keeper": True}]}
    st = {"2023-24": [["Nick", False]], "2024-25": [["Nick", "next"], ["Hayden", True]],
          "2025-26": [["Benton", "next"], ["Garrett", False]], "2026-27": [["Dana", False]]}
    ph = G.league_phrases(card, st)
    assert ph["2023-24"] == "Nick, drafted"                            # the round isn't trusted that season
    assert ph["2024-25"] == "Nick, kept R12 → Hayden, traded, dropped"
    assert ph["2025-26"] == "Benton, added, dropped → Garrett, added"
    assert ph["2026-27"] == "Dana"                                     # the logs say who; nothing says how
    # the logs and the timeline disagree on the managers: no drops at all
    ph = G.league_phrases(card, {"2025-26": [["Benton", True]]})
    assert ph["2025-26"] == "Benton, added → Garrett, added"
    rows = G.table_view({"seasons": [{"s": "2022-23", "teams": [], "g": [], "min": []}], "ranks": {}, "stints": {}},
                        card, "2026-27", None, None, None)
    assert rows[0]["league"] == "Not rostered"


def test_the_league_stints_mark_their_drops():
    hist = [{"season_key": "2024-25", "date": "2024-11-01", "manager": "Nick"},
            {"season_key": "2024-25", "date": "2024-12-01", "manager": "Nick"},
            {"season_key": "2024-25", "date": "2025-01-05", "manager": "Hayden"},
            {"season_key": "2023-24", "date": "2023-11-01", "manager": "Dana"}]
    st = G.stints(hist, [{"date": "2026-11-01", "manager": "Marcus"}], "2026-27", None,
                  {"2024-25": "2025-04-10", "2023-24": "2023-11-01"})
    assert st["2024-25"] == [["Nick", "next"], ["Hayden", True]]       # Hayden's stint ended before the season did
    assert st["2023-24"] == [["Dana", False]]
    assert st["2026-27"] == [["Marcus", True]]                         # on no roster now: dropped
    st = G.stints([], [], "2026-27", "Tyler", {})
    assert st["2026-27"] == [["Tyler", False]]


def test_the_nba_rank_has_its_games_minimum(syn, fx):
    r = G.nba_ranks(fx["nba_seasons"], GF.VALUES)
    assert r["2025-26"]["of"] == 31                                    # 30 fillers and #1; #2 has 12 games
    assert r["2025-26"]["rank"].get(fx["one"]["name"]) == 1 and r["2025-26"]["rank"].get(fx["two"]["name"]) is None
    v = _views(syn)
    tbl = {x["s"]: x for x in v[fx["one"]["key"]]["career"]["table"]}
    assert tbl["2025-26"]["rank"] == "#1" and tbl["2026-27"]["rank"] == DASH
    assert {x["s"]: x["rank"] for x in v[fx["two"]["key"]]["career"]["table"]}["2025-26"] == DASH
    assert tbl["2025-26"]["team"] == "TOT (ARC, ZPH)" and tbl["2024-25"]["team"] == "ARC"
    p, _ = syn
    z = next(x for x in p["v2"]["players"]["rows"] if x["key"] == fx["one"]["key"])
    assert (tbl["2026-27"]["gp"], tbl["2026-27"]["fppg"]) == (z["gp"], z["fppg"])          # the card's own numbers
    # ties share a rank
    blob = {"players": {str(i): {"name": f"P{i}", "seasons": {"s": {"gp": 30, "stats": dict.fromkeys(STATS, 0) | {
        "PTS": 300 if i < 2 else 200}}}} for i in range(3)}}
    rk = G.nba_ranks(blob, GF.VALUES)["s"]["rank"]
    assert (rk["P0"], rk["P1"], rk["P2"]) == (1, 1, 3)


# =============================================================================
# s.6 every remaining week
# =============================================================================

def test_every_remaining_week_is_listed_and_labeled(syn, fx):
    p, _ = syn
    cw = p["v2"]["players"]["card_weeks"]
    assert [w["w"] for w in cw["weeks"]] == list(range(7, 24))
    lab = {w["w"]: w["label"] for w in cw["weeks"]}
    assert {w for w, x in lab.items() if x == "Semis"} == {16, 17, 18}
    assert {w for w, x in lab.items() if x == "Final"} == {19, 20, 21}
    assert {w for w, x in lab.items() if x == "Cup"} == {22, 23}
    v = _views(syn)
    rows = v[fx["one"]["key"]]["sched"]["all"]["rows"]
    assert rows[0]["now"] and not any(r["now"] for r in rows[1:])
    tm = fx["one"]["nba"]
    for r, w in zip(rows, cw["weeks"]):
        games = [d for d in w["days"] if d in cw["teams"][tm] and d >= cw["today"]]
        assert r["games"] == str(len(games))
        assert r["opps"] == (" ".join(cw["teams"][tm][d] for d in games) or DASH)
    with pytest.raises(G.GlogError, match="no label"):
        G.week_labels([16], {"playoffs": {"rounds": [{"name": "Quarters", "weeks": [16, 16]}]}})


def test_a_tap_on_a_week_opens_its_grid_one_at_a_time(syn, fx):
    h = _html(syn)[fx["one"]["key"]]
    tab = h[h.index('data-pane-of="sched"'):h.index('data-pane-of="career"')]
    btn = re.findall(r'<button type="button" class="pc-wkr v2-tap" aria-expanded="false" aria-controls="([^"]+)" '
                     r'data-wkg="\1">', tab)
    grids = re.findall(r'<div class="pc-wkg" id="([^"]+)" hidden>', tab)
    assert btn == grids and len(grids) == 17                           # each row opens its own week, all shut at first
    assert ">Semis</em>" in tab and ">Cup</em>" in tab and ">now</em>" in tab
    js = PP.JS
    assert "for(var i=0;i<bs.length;i++){var me=bs[i]===w&&on;" in js                    # one open, a 2nd tap shuts
    # the grid's data: the team schedule once (by team), never a copy per card
    p, _ = syn
    cl = p["v2"]["players"]["card_log"]["cards"]
    assert all("weeks" not in c and "days" not in c for c in cl.values())
    assert set(p["v2"]["players"]["card_weeks"]) >= {"weeks", "teams", "today"}


def test_a_week_inside_the_three_week_fit_keeps_its_colours(syn, fx):
    v = _views(syn)
    s = v[fx["fa"]["key"]]["sched"]
    for w, r in zip(s["weeks"], s["all"]["rows"]):
        assert [c["cls"] for c in w["cells"]] == [c["cls"] for c in r["cells"]]
        assert r["plus"] == w["plus"]
    assert all(c["cls"] == "" for r in s["all"]["rows"][3:] for c in r["cells"])


# =============================================================================
# the page rules, the tips, the bytes
# =============================================================================

def test_the_new_parts_obey_the_page_rules(syn):
    import inspect
    src = "".join(inspect.getsource(f) for f in (PP._charts_html, PP._bars_html, PP._log_html, PP._sched_html,
                                                 PP._career_html, PP._season_html))
    for banned in ("round", "float", "sum", "sorted", "max", "min", "int"):
        assert not re.search(rf"\b{banned}\(", src), banned
    for k, h in _html(syn).items():
        assert not H.tap_violations(f"<body>{h}</body>"), k
    for k in ("card_log", "card_pts", "card_cal", "card_sched"):
        assert infotips.tip(k)[1]
    assert "earlier games (lighter) against that week's projection" in infotips.tip("card_log")[1]
    assert "today's league scoring" in infotips.tip("card_pts")[1]
    assert 0x2713 in fonts.SYSTEM_FONT                                  # the Start column's check mark


def test_a_full_season_heavy_card_stays_under_the_lazy_part_cap(syn, fx):
    """Nine 82-game past seasons and an 82-row game log on one card: its part,
    gzipped and sealed (base64), under 60 KB."""
    p, cards = syn
    q = json.loads(json.dumps(p))
    c = q["v2"]["players"]["card_log"]["cards"][fx["one"]["key"]]
    log = c["log"]
    while len(log) < 82:
        log = log + c["log"]
    past = []
    for i in range(9):
        y = 2017 + i
        g = [[(date(y, 10, 20) + timedelta(days=2 * j)).isoformat(), "@BLZ" if j % 2 else "CMT",
              None if j % 9 == 0 else 10.0 + (j * 7) % 50 + 0.35, "Did Not Play" if j % 9 == 0 else ""]
             for j in range(82)]
        past.append({"s": f"{y}-{str(y + 1)[2:]}", "teams": ["ARC"], "g": g, "min": [33] * 70})
    c.update(log=log[:82], seasons=past + [s for s in c["seasons"] if s["s"] == "2026-27"])
    h = v2pub.card_html_all(q, cards)[fx["one"]["key"]]
    gz = len(gzip.compress(json.dumps({"html": h}).encode(), 9))
    assert gz * 4 / 3 < 60_000, gz


@pytest.mark.slow
def test_real_projection_backfill_coverage_and_fetch_plan():
    """Read-only, today's state: the weekly backfill's sources and coverage (in
    memory, as the first nightly would write them) and the fetch's plan."""
    from modules.data_loader import load_all_data, CURRENT_SEASON
    if not (ROOT / "data" / "PLAYERLIST.xlsx").is_file():
        pytest.skip("no league state here")
    data = load_all_data(ROOT, current_week=None)
    rows, done = PL.week_rows(data, PL.captures(ROOT), PL._weeks(data), date.today(), PL.Index([]),
                              run_id="t", at="t")
    assert rows and all(s for w, s in done if w <= 7)
    pl = NG.plan(ROOT, current=CURRENT_SEASON)
    assert pl["matched"] > 200 and len(pl["pages"]) + pl["cached"] > 1000


def test_a_full_past_season_gets_thin_gaps_so_its_bars_have_width():
    """Nick, 12-22: 82 games with 4 px gaps left the bars about 0.1 px each on a phone; most vanished."""
    from modules.hub_v2 import page_players as pp

    class Ids:
        def next(self, k):
            return k + "1"

    def chart(n):
        return pp._bars_html({"bars": [{"h": "50%", "label": f"g{i}"} for i in range(n)], "avg": None,
                              "axis": ["a", "b"], "aria": "x"}, Ids(), "t")
    few, many = chart(29), chart(82)
    assert "v2-dense" not in few and "Tap a bar for the game." in few
    assert 'class="lh-bars v2-bars v2-dense t"' in many and "slide across" in many and many.count("v2-bar\"") == 82
    assert ".v2-bars.v2-dense{gap:calc(var(--space-2) / 2)" in pp.CSS
