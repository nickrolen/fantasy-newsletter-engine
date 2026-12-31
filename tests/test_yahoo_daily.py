"""YD1 (12-31): Yahoo's own daily projections, saved once a day (modules/yahoo_daily).
Made-up players; the pages have the shape Yahoo's had on 12-31 (public: Action, colspan 2)."""
import json
import re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from modules import nightly, yahoo_daily as YD

ROOT = Path(__file__).resolve().parents[1]
LA = ZoneInfo("America/Los_Angeles")
S = {"mode": "on", "start_hour": 6, "days": 3, "average_players": 50, "pause_seconds": 0, "budget_seconds": 60,
     "missing_max": 0.1, "zero_alert": 3}
CFG = {"playerlist": {"daily_projections": S}}


def team_page(day, team, rows, public=True, head="Fan Pts"):
    action_h = '<th colspan="2"><div>Action</div></th>' if public else ""
    action_d = '<td>+</td><td></td>' if public else ""
    body = "".join(
        f'<tr><td>PG</td><td><a class="name" href="https://sports.yahoo.com/nba/players/{i}" title="x">{n}</a>'
        f'<span class="ysf-player-status Nowrap F-injury Fz-xxs"><span title="Out">{t}</span></span></td>{action_d}'
        f"<td>{'1' if o else '-'}</td><td>{o}</td><td>{p}</td><td>16</td></tr>" for i, n, t, o, p in rows)
    return (f"<title>League - {team} | Fantasy</title><caption>{team}'s Players roster for {day}.</caption><table>"
            f"<tr><th></th><th></th><th>Rank</th></tr><tr><th>Pos</th><th>Players</th>{action_h}<th>GP*</th>"
            f"<th>Opp</th><th>{head}</th><th>Pre-Season</th></tr>{body}</table>")


ROWS = [(11, "Marcus Bell", "", "NYK", "35.41"), (12, "Dana O&#39;Ray", "O", "@IND", "0.00"),
        (13, "Tyler Voss", "Q", "", "0.00"), (14, "Jordan Pike", "", "BOS", "0.00")]


@pytest.mark.parametrize("public", [True, False])
def test_a_team_page_reads_the_same_with_and_without_a_login(public):
    got = YD.parse_team(team_page("2027-01-01", "Aces", ROWS, public), "2027-01-01", "Aces")
    assert got == {"11": {"n": "Marcus Bell", "t": "", "p": 35.41}, "12": {"n": "Dana O'Ray", "t": "O", "p": 0.0},
                   "13": {"n": "Tyler Voss", "t": "Q", "p": None},      # no game that day
                   "14": {"n": "Jordan Pike", "t": "", "p": 0.0}}


def test_the_wrong_page_is_never_read():
    ok = team_page("2027-01-01", "Aces", ROWS)
    for doc, day, team in ((ok, "2027-01-02", "Aces"), (ok, "2027-01-01", "Kings"),
                           (team_page("2027-01-01", "Aces", ROWS, head="Points"), "2027-01-01", "Aces"),
                           (team_page("2027-01-01", "Aces", []), "2027-01-01", "Aces")):
        with pytest.raises(YD.YahooDailyError):
            YD.parse_team(doc, day, team)


def test_a_zero_counts_only_with_an_injury_tag():
    assert YD.usable(30.1, "") and YD.usable(0.0, "O") and YD.usable(0, "Q")
    assert not YD.usable(0.0, "") and not YD.usable(0.0, "P") and not YD.usable(None, "O")


def averages(first):
    rows = "".join(f'<tr><td><a href="/nba/players/{i}">P {i}</a> UTA - PG</td><td>4.0</td><td>{100 + i}.5</td></tr>'
                   for i in range(first, first + 25))
    return f"<table><tr><th>Players</th><th>GP*</th><th>Fan Pts</th></tr>{rows}</table>"


def site(url):
    if "/players?" in url:
        return averages(int(url.rsplit("count=", 1)[1]) + 1)
    n, day = int(url.split("/team?")[0].rsplit("/", 1)[1]), url.split("date=")[1][:10]
    return team_page(day, TEAMS[n], [(n * 10 + 1, f"Star {n}", "", "NYK", f"{30 + n}.25")])


TEAMS = {1: "Aces", 2: "Kings", 3: "Jokers", 4: "Queens"}


def test_the_whole_day_is_collected():
    urls = []
    got = YD.collect("99", TEAMS, date(2027, 1, 1), S, get=lambda u: urls.append(u) or site(u))
    assert got["pages"] == len(urls) == 3 * 4 + 2 * 2 and got["missing"] == []
    assert got["games"]["21"] == {"n": "Star 2", "t": "", "g": {f"2027-01-0{d}": 32.25 for d in (1, 2, 3)}}
    assert len(got["avg"]["7"]) == len(got["avg"]["14"]) == 50 and got["avg"]["7"]["3"] == ["P 3", 4.0, 103.5]


def test_one_bad_page_is_tried_again_then_named_and_only_a_dead_site_raises():
    n = {"x": 0}

    def once(u):
        if "/3/team?date=2027-01-02" in u:
            n["x"] += 1
            raise OSError("reset")
        return site(u)
    got = YD.collect("99", TEAMS, date(2027, 1, 1), S, get=once)
    assert n["x"] == 2 and len(got["missing"]) == 1 and got["missing"][0].startswith("Jokers 2027-01-02: OSError")
    assert "2027-01-02" not in got["games"]["31"]["g"]
    got = YD.collect("99", TEAMS, date(2027, 1, 1), S, get=lambda u: site(u) if "/players?" not in u else 1 / 0)
    assert len(got["missing"]) == 4 and len(got["games"]) == 4 and got["avg"] == {"7": {}, "14": {}}
    calls = []
    with pytest.raises(YD.YahooDailyError, match="first 3 pages"):
        YD.collect("99", TEAMS, date(2027, 1, 1), S, get=lambda u: calls.append(u) or 1 / 0)
    assert len(calls) == 6
    t = iter(range(0, 9999, 7))
    got = YD.collect("99", TEAMS, date(2027, 1, 1), S, get=site, clock=lambda: next(t))
    assert 0 < len(got["missing"]) < got["pages"] and "out of time" in got["missing"][-1]      # the rest is kept


@pytest.fixture
def league(monkeypatch):
    from modules import data_loader as dl
    monkeypatch.setattr(dl, "MANAGER_TO_TEAM", {"A": "Aces", "B": "Kings", "C": "Jokers", "D": "Queens"})
    monkeypatch.setattr(dl, "LEAGUE_KEY", "478.l.99")
    monkeypatch.setattr(dl, "team_key_managers", lambda season=None, base_path=".": {
        f"478.l.99.t.{i}": m for i, m in enumerate("ABCD", 1)})


def test_one_row_a_day_from_the_first_run_after_six_and_before_the_tip(tmp_path, league):
    def go(h, mi=0, d=1):
        return YD.step(tmp_path, now=datetime(2027, 1, d, h, mi, tzinfo=LA), run_id=f"r{d}-{h}", cfg=CFG, get=site,
                       first_tip=datetime(2027, 1, d, 12, 0, tzinfo=LA))["said"]
    assert go(0, 1).startswith("waits for 6") and go(12).startswith("after today's first tip")
    assert YD.read(tmp_path) == []
    assert go(8, 30) == "12 games for 4 players, averages for 50"
    assert go(9) == "saved already today"
    assert go(8, 30, d=2).startswith("12 games")
    rows = YD.read(tmp_path)
    assert [r["day"] for r in rows] == ["2027-01-01", "2027-01-02"]
    assert set(rows[0]) == {"day", "at", "run_id", "games", "avg", "missing"}
    assert len(json.dumps(rows[0])) < 30_000


def test_a_partly_broken_day_is_saved_and_flagged(tmp_path, league):
    """Nick, 12-31: should it stop the day being recorded, or just flag it? Flag it."""
    def go(d, get):
        out = YD.step(tmp_path, now=datetime(2027, 1, d, 9, tzinfo=LA), run_id="r", cfg=CFG, get=get)
        assert len(YD.read(tmp_path)) == d, "saved whatever was read"
        return out

    def zeros(*teams):
        return lambda u: re.sub(r">3\d\.25<", ">0.00<", site(u)) if any(f"/{t}/team?" in u for t in teams) else site(u)
    two = go(1, zeros(1, 2))
    assert two["flags"] == [] and "6 zeros with no injury tag (kept, never used): Star 1, Star 2" in two["said"]
    three = go(2, zeros(1, 2, 4))
    assert three["flags"] == ["YAHOO ZERO CHECK FAILED: 3 players with no injury tag are projected for 0 "
                              "(Star 1, Star 2, Star 4). Saved as shown, never used"]
    part = go(3, lambda u: 1 / 0 if "/4/team?" in u else site(u))
    assert len(part["flags"]) == 1 and part["flags"][0].startswith(
        "YAHOO DAILY PROJECTIONS FAILED (partly): 3 of 16 pages couldn't be read; the rest are saved.")
    assert len(nightly.soft_failures([], three["flags"] + part["flags"])) == 2      # each reaches the issue


def test_the_config_is_required_and_the_switch_works(tmp_path):
    assert YD.settings()["mode"] in ("on", "off")                          # the real config has every key
    assert YD.step(tmp_path, now=datetime(2027, 1, 1, 9, tzinfo=LA), run_id="r",
                   cfg={"playerlist": {"daily_projections": dict(S, mode="off")}})["said"] == "off"
    with pytest.raises(YD.YahooDailyError):
        YD.settings({"playerlist": {"daily_projections": {k: v for k, v in S.items() if k != "days"}}})


def test_a_failure_never_stops_a_run_and_says_so(monkeypatch):
    r = nightly.Run(ROOT, mode="afternoon", echo=lambda *a: None)

    def boom(*a, **k):
        raise YD.YahooDailyError("Yahoo changed the page")
    monkeypatch.setattr(YD, "step", boom)
    monkeypatch.setattr("modules.data_loader.load_all_data", lambda *a, **k: type("D", (), {"nba_schedule": None})())
    monkeypatch.setattr("modules.price_lock.first_tip", lambda *a, **k: None)
    monkeypatch.setattr(r, "_afternoon_unchanged", lambda: True)
    out = r.step_projlog()
    assert out.startswith("skipped: nothing changed") and "FAILED (recorded, the run goes on)" in out
    assert r.ctx["yahoo_daily"]["error"] == "YahooDailyError: Yahoo changed the page"
    assert any(x.startswith("YAHOO DAILY PROJECTIONS FAILED: ") for x in r.ctx["cards_lines"])
    assert nightly.soft_failures([], r.ctx["cards_lines"])


def test_nothing_in_the_engine_reads_it_yet():
    """Saved to be tested first: no price, odds or advice may read it before Nick decides."""
    users = [p.relative_to(ROOT).as_posix() for d in ("modules", "scripts") for p in (ROOT / d).rglob("*.py")
             if re.search(r"\byahoo_daily\b", p.read_text(encoding="utf-8"))]
    assert sorted(users) == ["modules/nightly.py", "modules/yahoo_daily.py", "scripts/start_new_season.py"]
