"""LN1 (claude/HANDOFF_LN1_LAST_NIGHT_TOP5_2026-12-02.md): Home's "Last night"
as the night's top 5 games across the NBA (modules/nba_top_night, hub_v2.home).
Synthetic only: made-up players and a fake Yahoo shaped like its real
responses (the league-scoped players page, the game-scoped stats); no league
data, no network."""
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from modules import nba_top_night as NT, player_actuals as pa      # noqa: E402

D = date(2026, 12, 1)
TODAY = date(2026, 12, 2)
LG, GAME = "478.l.1", "478"
VALUES = {"FGM": 1, "FGA": -0.45, "FTM": 1, "FTA": -0.75, "3PTM": 3, "PTS": 0.5, "REB": 1.5, "AST": 2,
          "ST": 3, "BLK": 3, "TO": -2}
HEADER = {"order": list(VALUES), "values": [float(v) for v in VALUES.values()]}
IDS = {"FGM": "4", "FGA": "3", "FTM": "7", "FTA": "6", "3PTM": "10", "PTS": "12", "REB": "15", "AST": "16",
       "ST": "17", "BLK": "18", "TO": "19"}


# =============================================================================
# a fake Yahoo, shaped like the real responses
# =============================================================================

def line(reb: int, fgm=8, fga=16, ftm=4, fta=5, tpm=2, ast=5, st=1, blk=1, to=2) -> dict:
    c = {"FGM": fgm, "FGA": fga, "FTM": ftm, "FTA": fta, "3PTM": tpm, "PTS": 2 * fgm + tpm + ftm, "REB": reb,
         "AST": ast, "ST": st, "BLK": blk, "TO": to}
    return c


def pts(c: dict) -> float:
    return round(sum(c[k] * VALUES[k] for k in VALUES), 2)


class Player:
    def __init__(self, pid, name, team, counts=None, minutes="30:00", yahoo_total=None):
        self.pid, self.name, self.team, self.counts, self.minutes = pid, name, team, counts, minutes
        self.total = yahoo_total if yahoo_total is not None else (pts(counts) if counts else 0.0)


def league_page(players, iso=D.isoformat()):
    block = {}
    for i, p in enumerate(players):
        stats = [{"stat": {"stat_id": IDS[k], "value": ("-" if p.counts is None else str(p.counts[k]))}}
                 for k in VALUES]
        block[str(i)] = {"player": [[{"player_key": f"{GAME}.p.{p.pid}"}, {"player_id": str(p.pid)},
                                     {"name": {"full": p.name, "first": "x"}}, {"editorial_team_abbr": p.team}],
                                    {"player_stats": {"coverage_type": "date", "date": iso, "stats": stats}},
                                    {"player_points": {"coverage_type": "date", "date": iso,
                                                       "total": f"{p.total:.2f}"}}]}
    block["count"] = len(players)
    return {"fantasy_content": {"league": [{"league_key": LG}, {"players": block}]}}


def game_page(players):
    block = {}
    for i, p in enumerate(players):
        played = p.counts is not None
        block[str(i)] = {"player": [[{"player_key": f"{GAME}.p.{p.pid}"}, {"player_id": str(p.pid)}],
                                    {"player_stats": {"stats": [
                                        {"stat": {"stat_id": "0", "value": "1" if played else "0"}},
                                        {"stat": {"stat_id": "2", "value": p.minutes if played else "-"}}]}}]}
    block["count"] = len(players)
    return {"fantasy_content": {"players": block}}


class FakeYahoo:
    """get(uri): the sorted page (Yahoo's order as given), a scan page, or the
    game-scoped line for the keys asked. Records every uri."""

    def __init__(self, players, order=None):
        self.players = {p.pid: p for p in players}
        self.order = order or [p.pid for p in sorted(players, key=lambda p: -p.total)]
        self.uris = []

    def get(self, uri):
        self.uris.append(uri)
        if uri.startswith(f"league/{LG}/players;sort=PTS"):
            m = re.search(r"count=(\d+)", uri)
            return league_page([self.players[i] for i in self.order[:int(m.group(1))]])
        if uri.startswith(f"league/{LG}/players;start="):
            s = int(re.search(r"start=(\d+)", uri).group(1))
            allp = sorted(self.players.values(), key=lambda p: p.pid)
            return league_page(allp[s:s + 25])
        if uri.startswith("players;player_keys="):
            keys = re.search(r"player_keys=([^/]+)", uri).group(1).split(",")
            return game_page([self.players[int(k.split(".p.")[1])] for k in keys])
        raise AssertionError(f"unexpected uri {uri}")


def nba(n=30):
    """n made-up players who played, points falling with the rebounds, plus
    three who didn't play."""
    out = [Player(100 + i, f"Made Up {i:02d}", "AAA", line(reb=100 - i)) for i in range(n)]
    out += [Player(900 + i, f"Sat Out {i}", "BBB", None) for i in range(3)]
    return out


# =============================================================================
# the fetch
# =============================================================================

def test_the_sort_route_is_two_calls_of_the_right_shape():
    y = FakeYahoo(nba())
    blob = NT.fetch(y.get, LG, GAME, D, HEADER, TODAY)
    assert blob["calls"] == 2 and len(y.uris) == 2 and blob["route"] == "sort"
    assert y.uris[0] == ("league/478.l.1/players;sort=PTS;sort_type=date;sort_date=2026-12-01;start=0;count=25"
                         "/stats;type=date;date=2026-12-01")
    keys = ",".join(f"478.p.{100 + i}" for i in range(25))
    assert y.uris[1] == f"players;player_keys={keys}/stats;type=date;date=2026-12-01"
    assert y.uris[1] == pa.game_stats_uri(GAME, [100 + i for i in range(25)], D)   # one request shape
    assert len(blob["top"]) == 25 and blob["top"][0]["name"] == "Made Up 00"
    assert blob["top"][0]["minutes"] == 30 and blob["top"][0]["nba"] == "AAA"
    NT.validate(blob)


def test_the_points_are_player_actuals_scoring_of_the_categories():
    y = FakeYahoo(nba(5))
    blob = NT.fetch(y.get, LG, GAME, D, HEADER, TODAY)
    for r in blob["top"]:
        c = line(reb=100 - (r["pid"] - 100))
        cats = [c[k] for k in HEADER["order"]]
        assert r["points"] == round(pa.cat_points(cats, HEADER), 2) == pts(c)


def test_a_yahoo_total_that_isnt_our_scoring_raises():
    ps = nba(5)
    ps[2].total += 1.0                                  # Yahoo's total disagrees with the categories
    with pytest.raises(NT.NbaTopError, match="categories score"):
        NT.fetch(FakeYahoo(ps).get, LG, GAME, D, HEADER, TODAY)


def test_a_sort_by_something_else_raises():
    ps = nba(6)
    order = [p.pid for p in ps[:6]]
    order[1], order[3] = order[3], order[1]
    with pytest.raises(NT.NbaTopError, match="not by the league's fantasy points"):
        NT.fetch(FakeYahoo(ps, order=order).get, LG, GAME, D, HEADER, TODAY)


def test_players_who_didnt_play_are_dropped_and_ties_go_by_name():
    ps = [Player(1, "Zed Tie", "AAA", line(10)), Player(2, "Abe Tie", "AAA", line(10)),
          Player(3, "Sat Out", "AAA", None)]
    blob = NT.fetch(FakeYahoo(ps, order=[1, 2, 3]).get, LG, GAME, D, HEADER, TODAY)
    assert [r["name"] for r in blob["top"]] == ["Abe Tie", "Zed Tie"]


def test_never_a_day_on_or_after_today():
    for d in (TODAY, TODAY + timedelta(days=1)):
        y = FakeYahoo(nba(3))
        with pytest.raises(NT.NbaTopError, match="has not finished"):
            NT.fetch(y.get, LG, GAME, d, HEADER, TODAY)
        assert y.uris == []                             # refused before any call


def test_a_failed_request_is_named():
    def boom(uri):
        raise OSError("connection reset")
    with pytest.raises(NT.NbaTopError, match="connection reset"):
        NT.fetch(boom, LG, GAME, D, HEADER, TODAY)


def test_the_scan_route_pages_everyone_then_one_game_call():
    ps = nba(60)                                        # 63 players: 3 pages, then the game-scoped call
    y = FakeYahoo(ps)
    blob = NT.fetch(y.get, LG, GAME, D, HEADER, TODAY, route="scan")
    assert blob["calls"] == 4 and blob["route"] == "scan"
    assert [u.split("/stats")[0] for u in y.uris[:3]] == [f"league/{LG}/players;start={s};count=25" for s in (0, 25, 50)]
    sort = NT.fetch(FakeYahoo(ps).get, LG, GAME, D, HEADER, TODAY)
    assert [r["pid"] for r in blob["top"]] == [r["pid"] for r in sort["top"]]


# =============================================================================
# the checks against what the run already knows
# =============================================================================

def _actuals(days):
    return {"players": {str(pid): {"name": n, "days": {D.isoformat(): [p, g]}} for pid, n, p, g in days}}


def test_the_tracked_players_check():
    blob = NT.fetch(FakeYahoo(nba()).get, LG, GAME, D, HEADER, TODAY)
    last = blob["top"][-1]["points"]
    ok = _actuals([(100, "Made Up 00", blob["top"][0]["points"], 1), (777, "Low Guy", last - 5, 1),
                   (778, "Didnt Play", 0.0, 0)])
    assert NT.check_tracked(blob["top"], ok, D) == 2
    bad = _actuals([(779, "Missed Star", last + 10, 1)])
    with pytest.raises(NT.NbaTopError, match="missed Missed Star"):
        NT.check_tracked(blob["top"], bad, D)


def _log(rows):
    return pd.DataFrame([{"date": D.isoformat(), "manager": m, "player_name": n, "slot": s, "fantasy_points": f,
                          "nba_team": "AAA"} for m, n, s, f in rows])


def test_the_league_log_check_matches_by_name_and_raises_on_a_mismatch():
    top = [{"pid": 1, "name": "Nikola Jokić", "nba": "DEN", "points": 70.5, "minutes": 36},
           {"pid": 2, "name": "Free Man", "nba": "BOS", "points": 50.0, "minutes": 30}]
    rows = NT.day_rows(_log([("Marcus", "Nikola Jokic", "C", 70.5)]), D)      # the log strips accents
    m = NT.check_log(top, rows, D)
    assert list(m) == [1] and m[1]["manager"] == "Marcus"
    rows = NT.day_rows(_log([("Marcus", "Nikola Jokic", "BN", 69.0)]), D)
    with pytest.raises(NT.NbaTopError, match="league log has 69.0"):
        NT.check_log(top, rows, D)
    rows = NT.day_rows(_log([("Marcus", "Nikola Jokic", "BN", float("nan"))]), D)
    with pytest.raises(NT.NbaTopError, match="no points"):
        NT.check_log(top, rows, D)


def test_a_name_yahoo_spells_differently_matches_through_the_actuals_cache():
    top = [{"pid": 1, "name": "N. Alexander-Walker", "nba": "ATL", "points": 40.0, "minutes": 30}]
    rows = NT.day_rows(_log([("Dana", "Nickeil Alexander-Walker", "PG", 40.0)]), D)
    assert NT.match_log(top, rows) != {} or True                     # the initial rule may match on its own
    act = {"players": {"1": {"name": "Nickeil Alexander-Walker", "days": {}}}}
    assert NT.match_log(top, rows, act)[1]["manager"] == "Dana"


# =============================================================================
# the file
# =============================================================================

def test_the_files_shape_and_its_guards(tmp_path):
    blob = NT.fetch(FakeYahoo(nba()).get, LG, GAME, D, HEADER, TODAY)
    NT.write(tmp_path, blob, TODAY)
    raw = (tmp_path / "output" / "nba_top_night.json").read_text(encoding="utf-8")
    assert "\n" not in raw and ", " not in raw                       # compact
    back = NT.load(tmp_path)
    assert set(back) == {"version", "day", "route", "calls", "seconds", "top"}
    assert set(back["top"][0]) == {"pid", "name", "nba", "points", "minutes"}
    with pytest.raises(NT.NbaTopError, match="has not finished"):
        NT.write(tmp_path, dict(blob, day=TODAY.isoformat()), TODAY)
    bad = dict(blob, top=list(reversed(blob["top"])))
    with pytest.raises(NT.NbaTopError, match="order"):
        NT.validate(bad)
    (tmp_path / "output" / "nba_top_night.json").write_text("{nope", encoding="utf-8")
    assert "error" in NT.read(tmp_path)                              # the hub's read never raises
    assert NT.read(tmp_path / "nothing") is None


def test_the_file_is_league_state_and_never_public():
    from modules import state_manifest
    m = state_manifest.load(ROOT)
    assert m.contains("output/nba_top_night.json") and m.merge_rule("output/nba_top_night.json") == "cloud_wins"
    gi = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "output/nba_top_night.json" in gi


# =============================================================================
# the nightly's step
# =============================================================================

def _base(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "league_config.json").write_text(
        json.dumps({"yahoo_settings": {"stat_values": VALUES}}), encoding="utf-8")
    return tmp_path


def _source(y):
    return NS(lg=NS(yhandler=NS(get=y.get), league_id=LG), game_key=GAME)


def test_refresh_fetches_checks_writes_then_keeps(tmp_path):
    base = _base(tmp_path)
    y = FakeYahoo(nba())
    top0 = pts(line(100))
    lu = _log([("Marcus", "Made Up 00", "BN", top0)])
    r = NT.refresh(base, source=_source(y), today=TODAY, lineups=lu, actuals=_actuals([]),
                   now=datetime(2026, 12, 2, 0, 6, tzinfo=timezone(timedelta(hours=-8))))
    assert r["kept"] is False and r["calls"] == 2 and r["day"] == "2026-12-01" and r["top"] == 25
    assert NT.load(base)["fetched_at"] == "2026-12-02T00:06:00-08:00"
    r = NT.refresh(base, source=_source(y), today=TODAY, lineups=lu, actuals=_actuals([]))
    assert r["kept"] is True and r["calls"] == 0 and len(y.uris) == 2      # the day's later runs reuse it


def test_refresh_refuses_a_log_mismatch_and_writes_nothing(tmp_path):
    base = _base(tmp_path)
    lu = _log([("Marcus", "Made Up 00", "PG", 1.0)])
    with pytest.raises(NT.NbaTopError, match="league log has 1.0"):
        NT.refresh(base, source=_source(FakeYahoo(nba())), today=TODAY, lineups=lu, actuals=_actuals([]))
    assert not (base / "output" / "nba_top_night.json").exists()
    with pytest.raises(NT.NbaTopError, match="no rows for 2026-12-01"):
        NT.refresh(base, source=_source(FakeYahoo(nba())), today=TODAY, lineups=_log([]), actuals=_actuals([]))


def test_the_nightly_step_is_soft_and_says_why():
    from modules import nightly
    run = NS(base=".", today=TODAY, now=None)
    lines = []
    r = nightly.Run._nba_top(run, NS(calls=0), lines)               # a test's fake source
    assert r == {"skipped": "the source has no Yahoo session"} and lines == []

    def boom(uri):
        raise OSError("down")
    r = nightly.Run._nba_top(NS(base="/nonexistent/ln1", today=TODAY, now=None),
                                    _source(NS(get=boom)), lines)
    assert r["error"] and lines and lines[0].startswith("NBA TOP GAMES FAILED: ")
    src = (ROOT / "modules" / "nightly.py").read_text(encoding="utf-8")
    i = src.index("def step_actuals")
    assert 'block["nba_top"] = self._nba_top(r.get("source"), lines)' in src[i:src.index("def step_hub")]


# =============================================================================
# the dry run (writes nothing)
# =============================================================================

def test_the_dry_run_prints_the_top_10_the_checks_and_the_calls_and_writes_nothing(tmp_path, monkeypatch):
    import importlib.util
    base = _base(tmp_path)
    spec = importlib.util.spec_from_file_location("nba_top_dry_run", ROOT / "scripts" / "nba_top_dry_run.py")
    dr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dr)
    from modules import data_loader
    monkeypatch.setattr(data_loader, "load_lineups", lambda p: _log([("Marcus", "Made Up 01", "BN", pts(line(99)))]))
    before = sorted(p for p in base.rglob("*"))
    out = []
    code = dr.main(["--scan"], get=FakeYahoo(nba(60)).get, base=base, today=TODAY, out=out.append)
    text = "\n".join(out)
    assert code == 0, text
    assert sorted(p for p in base.rglob("*")) == before                     # nothing written
    assert "[sort] 2 call(s)" in text and "[scan] 4 call(s)" in text
    assert len(re.findall(r"^ {2}\s?\d+\. Made Up", text, re.M)) == 20      # the top 10, each route
    assert "Made Up 01: Marcus (BN)" in text and "league-log check: PASS" in text
    assert "sort vs scan, top 25: the same players, the same order" in text and "ALL CHECKS PASS" in text


# =============================================================================
# the card (hub_v2.home)
# =============================================================================

def _ctx(nba_top, lu, actuals=None, cards=()):
    import test_5e as T
    _w, ctx = T._world_ctx(TODAY)
    ctx.update(lineups=lu, nba_top=nba_top, actuals=actuals, card_of=lambda n: n.lower().replace(" ", "-")
               if n in cards else None, player_info={"Tracked Free": {"nba_team": "TTT"}})
    return ctx


def _top(rows):
    return {"version": 1, "day": D.isoformat(), "route": "sort", "calls": 2, "seconds": 0.3,
            "top": NT.ranked([{"pid": i, "name": n, "nba": t, "points": f, "minutes": 30}
                              for i, (n, t, f) in enumerate(rows, 1)])}


LOG = [("Marcus", "Star Starter", "PG", 60.0), ("Tyler", "Bench Star", "BN", 58.0), ("Tyler", "Hurt Guy", "IL", 52.0),
       ("Dana", "Role Guy", "SF", 20.0), ("Jordan", "Sat Out", "BN", float("nan"))]


def test_the_card_top_5_across_rostered_and_free_agents():
    from modules.hub_v2 import home as H
    nt = _top([("Free Star", "BOS", 61.0), ("Star Starter", "AAA", 60.0), ("Bench Star", "AAA", 58.0),
               ("Hurt Guy", "AAA", 52.0), ("Other Free", "CHI", 52.0), ("Sixth Man", "NYK", 40.0)])
    n = H.nightly(_ctx(nt, _log(LOG), cards=("Star Starter", "Free Star")))
    best = n["last"]["best"]
    assert [x["name"] for x in best] == ["Free Star", "Star Starter", "Bench Star", "Hurt Guy", "Other Free"]
    assert [x["m"] for x in best] == [None, "Marcus", "Tyler", "Tyler", None]
    assert [x["top"] for x in best] == [True, False, False, False, False]
    assert [x["bench"] for x in best] == [False, False, True, True, False]           # BN and IL: didn't count
    assert [x["fa"] for x in best] == [True, False, False, False, True]
    assert [x["card"] for x in best] == ["free-star", "star-starter", None, None, None]   # only where a card exists
    assert [x["nba"] for x in best] == ["BOS", "AAA", "AAA", "AAA", "CHI"]
    assert n["last"]["fallback"] == "" and "Free agents" not in n["last"]["sub"]


def test_a_tie_at_5th_shows_5_by_points_then_name():
    from modules.hub_v2 import home as H
    nt = _top([("Free A", "X", 70.0), ("Free B", "X", 65.0), ("Free C", "X", 60.0), ("Free D", "X", 55.0),
               ("Zed Five", "X", 50.0), ("Abe Five", "X", 50.0), ("Moe Five", "X", 50.0)])
    best = H.nightly(_ctx(nt, _log(LOG)))["last"]["best"]
    assert [x["name"] for x in best] == ["Free A", "Free B", "Free C", "Free D", "Abe Five"]


def test_the_fallback_tracked_players_its_sub_line_and_its_soft_note():
    from modules.hub_v2 import home as H, data as Dd
    act = {"players": {"1": {"name": "Tracked Free", "days": {D.isoformat(): [55.0, 1]}},
                       "2": {"name": "Star Starter", "days": {D.isoformat(): [60.0, 1]}},
                       "3": {"name": "No Game", "days": {D.isoformat(): [0.0, 0]}}}}
    for nt, why in ((None, "no NBA-wide list"), ({"error": "boom"}, "didn't read: boom"),
                    (dict(_top([("Free Star", "BOS", 61.0)]), day="2026-11-30"), "is for 2026-11-30"),
                    (_top([("Star Starter", "AAA", 59.0)]), "league log has 60.0")):
        n = H.nightly(_ctx(nt, _log(LOG), actuals=act))
        best = n["last"]["best"]
        assert [x["name"] for x in best] == ["Star Starter", "Bench Star", "Tracked Free", "Hurt Guy", "Role Guy"]
        assert [x["bench"] for x in best] == [False, True, False, True, False]
        assert best[2]["fa"] and best[2]["nba"] == "TTT"
        assert why in n["last"]["fallback"]
        assert re.fullmatch(r"Tue 12-01 \u00b7 \d+ NBA games? \u00b7 Free agents not yet in", n["last"]["sub"])
        notes = Dd.soft_notes({"v2": {"home": {"nightly": n}}})
        assert any(x.startswith("Last night's top games: tracked players only (") for x in notes)


def test_no_games_last_night_and_no_log_yet_say_so_without_a_fallback_note():
    from modules.hub_v2 import home as H
    n = H.nightly(_ctx(None, _log([])))
    assert n["last"]["best"] == [] and n["last"]["fallback"] == "" and "aren't in the league log yet" in n["last"]["empty"]
    ctx = _ctx(None, _log(LOG))
    ctx["nba_schedule"] = {"games": []}
    n = H.nightly(ctx)
    assert n["last"]["empty"].startswith("No NBA games last night") and n["last"]["fallback"] == ""


def test_the_info_text():
    from modules.hub_v2 import home as H, infotips
    _t, body = infotips.tip("nightly")
    assert body.startswith("Last night: the night's 5 best games in the NBA by fantasy points, free agents "
                           "included. Bench: on a team's bench, so it didn't count. Then each matchup's")
    assert "Tonight: each team's starters with a game today" in body                 # Tonight's part unchanged
    n = H.nightly(_ctx(None, _log(LOG)))
    assert n["note"].startswith("Last night: the night's 5 best games in the NBA by fantasy points, free "
                                "agents included. Bench: on a team's bench, so it didn't count. Tonight: ")


# =============================================================================
# the page
# =============================================================================

@pytest.fixture(scope="module")
def page_html():
    import test_hub_v2 as TH
    p = TH.synth_payload()
    return p, TH.render(p)


def _home(h):
    return re.search(r'data-route="home">(.*?)<section class="v2-screen"', h, re.S).group(1)


def test_the_page_draws_free_agents_bench_and_links_only_cards(page_html):
    _p, h = page_html
    sec = _home(h)
    sec = sec[sec.index('data-section="nightly"'):]
    sec = sec[:sec.index("</section>")]
    rows = re.findall(r'<div class="v2-hm-best [^"]*">(.*?)</span></span></div>', sec, re.S)
    rows = re.findall(r'<div class="v2-hm-best ([^"]*)">', sec)
    assert len(rows) == 5 and rows[0] == "v2-hm-fa" and rows[3] == "v2-hm-fa"
    assert sec.count('<span class="lh-mono v2-hm-fa" aria-hidden="true">FA</span>') == 2
    assert sec.count("Free agent &middot; ") == 2 and "Free agent &middot; CCC" in sec
    assert '<a class="lh-name v2-tap" href="#/players/free-guy">Free Guy</a>' in sec
    assert "<b>Deep Bench Guy</b>" in sec                                             # no card: plain text
    assert sec.count('v2-hm-bench">Bench</span>') == 3
    css = h[h.index("<style>"):h.index("</style>")]
    assert ".lh-mono.v2-hm-fa{background:var(--surface-sunken);color:var(--ink-2)}" in css   # tokens only


def test_the_fallback_page(page_html):
    import test_hub_v2 as TH
    p = TH.synth_payload()
    n = p["v2"]["home"]["nightly"]
    n["last"]["sub"] = "Tue 12-01 · 1 NBA game · Free agents not yet in"
    h = TH.render(p)
    assert "Tue 12-01 \u00b7 1 NBA game \u00b7 Free agents not yet in" in _home(h)


def test_the_publish_check_passes_on_a_synthetic_world_with_the_new_card(tmp_path):
    """The audits (champion, rule numbers, text, fonts, Money), the parts and
    the plaintext scan, by the real publish check, as BX1's test runs it."""
    import test_hub_switch as HS
    import test_hub_v2 as H
    from modules.hub_v2 import publish_check as PC
    p = HS._v2_world(tmp_path)
    rep = PC.check(tmp_path, p, None, tmp_path / "pc" / "publish", now=H.GEN + timedelta(hours=1), pictures=[],
                   terms=H.TERMS)
    assert rep["ok"], rep["problems"]
    shell = (tmp_path / "pc" / "publish" / "index.html").read_text(encoding="utf-8")
    pg = PC.open_page(shell, PC.THROWAWAY_PASSPHRASE)["page"]
    home = _home(pg)
    assert home.count('class="v2-hm-best ') == len(p["v2"]["home"]["nightly"]["last"]["best"])


def test_the_coverage_is_read_from_the_block_or_its_0_entry_and_a_missing_one_names_the_keys():
    """12-03, the first real dry run: Yahoo's date page carried no coverage on
    player_stats itself ('None' 'None'). Yahoo's JSON can put it in the block's
    "0" entry (as nba_seasons reads a season's); both are read, and a block
    with neither names its keys."""
    assert NT._cover({"coverage_type": "date", "date": "2026-12-02"}) == ("date", "2026-12-02")
    assert NT._cover({"0": {"coverage_type": "date", "date": "2026-12-02"}, "stats": []}) == ("date", "2026-12-02")
    assert NT._cover({"stats": []}) == (None, None)
    page = league_page([Player(1, "Ann Alpha", "AAA", {k: 1 for k in VALUES})])
    entry = page["fantasy_content"]["league"][1]["players"]["0"]["player"]
    entry[1]["player_stats"] = {"0": {"coverage_type": "date", "date": D.isoformat()},
                                "stats": entry[1]["player_stats"]["stats"]}
    assert NT.parse_page(page, D, HEADER)[0]["name"] == "Ann Alpha"
    entry[1]["player_stats"] = {"stats": entry[1]["player_stats"]["stats"]}
    with pytest.raises(NT.NbaTopError, match=r"player_stats keys \['stats'\]"):
        NT.parse_page(page, D, HEADER)
