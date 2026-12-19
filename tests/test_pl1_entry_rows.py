"""PL1: every player with an injury or rest entry is in PLAYERLIST, whatever his rank.

The pool is Yahoo's top N free agents by rest-of-season projection, and an
injured star projects few games: on 12-18 a free agent back around New Year's
fell below the 175 cut, so he was missing from Market's Stash, Advice's
"+X to IL", the injury checker's tags and his own entry ("inert"). fetch_playerlist
now adds every injury and rest entry's player outside the pool: Yahoo's own row
from the same search 5f uses, by the id a snapshot knows, else by name. No row is
built for an entry, and a row outside check_playerlist's bounds (a zeroed rest of
season) is left out, because it would stop the nightly.

Made-up players; Yahoo's pages are synthetic (no network).
"""
import importlib.util
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules import playerlist_freshness, projection_overrides  # noqa: E402
from modules.data_loader import (  # noqa: E402
    DURABILITY_PRIOR, NBA_SCHEDULE_FILE, free_agents, resolve_injury_overrides,
)

KEY = "478.l.16778"


def _load(name):
    spec = importlib.util.spec_from_file_location(f"{name}_pl1", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run(mod, argv):
    old = sys.argv
    sys.argv = ["x", *argv]
    try:
        return mod.main()
    finally:
        sys.argv = old


# The pool: four healthy players. The entry players are outside it.
POOL = [("1", "Arlo Vance", "BOS", "SG", 60.0, 2700.0),
        ("2", "Bram Okafor", "BOS", "PG", 58.0, 2088.0),
        ("3", "Cyrus Delmont", "LAL", "C", 61.0, 1952.0),
        ("4", "Dario Pell\u00e9", "SAC", "C", 62.0, 3100.0)]      # an accent, as Yahoo writes some


def _collect(owner_for=None, pool=None):
    def collect(league_id, status, limit, label):
        out = {}
        for i, n, t, p, g, f in (pool or POOL):
            owned = (owner_for or {}).get(n)
            if status == "T" and not owned:
                continue
            out[i] = {"yahoo_id": i, "player_name": n, "nba_team": t, "positions": p,
                      "proj_gp": str(g), "total_fp": f"{f:,.2f}", "owner": owned}
        return out
    return collect


def _page(rows):
    """Yahoo's S_PSR table as its search returns it: a header row, then rows."""
    head = ("<tr><th></th><th></th><th>Players</th><th>Opp</th><th>Roster Status</th>"
            "<th>GP*</th><th>Fan Pts</th></tr>")
    body = "".join(
        f'<tr class="player-row"><td></td><td></td><td><a href="https://sports.yahoo.com/nba/players/{i}/" '
        f'class="name">{n}</a> <span>{t} - {p}</span></td><td>@BOS</td><td>FA</td>'
        f"<td>{g}</td><td>{f}</td></tr>" for i, n, t, p, g, f in rows)
    return f"<table>{head}{body}</table>"


# Recorded search pages, by the name searched
STAR = ("7001", "Kellan Ashby", "LAC", "SF,PF", "38", "1,520.00")        # 40.00 FPPG, back in a fortnight
GUARD = ("7002", "Mateo Rinaldi", "POR", "SG", "12", "336.00")          # 28.00 FPPG, out to March
ZEROED = ("7003", "Theo Marchetti", "OKC", "SF", "0", "0.00")           # Yahoo zeroed his rest of season
RESTER = ("7004", "Wes Calloway", "PHI", "C", "50", "2,250.00")         # a rest entry, outside the pool


def _injury(name, team, back="2027-01-01"):
    return {"player_name": name, "nba_team": team, "out_weeks": [9], "notes": "test",
            "return_week": 10, "return_games": 3, "total_week_games": 4, "return_date": back}


def _rest(name, team):
    return {"player_name": name, "nba_team": team, "kind": "b2b", "term": "temporary",
            "review_on": "2026-12-21", "since": "2026-11-30"}


def _file(tmp_path, players=(), rest=(), no_entry=()):
    (tmp_path / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps(
        {"players": list(players), "rest": list(rest), "last_updated": "2026-12-19",
         "rest_no_entry": [{"player_name": n, "on": "2026-12-04"} for n in no_entry]}), encoding="utf-8")


@pytest.fixture
def fetch(tmp_path, monkeypatch):
    fp = _load("fetch_playerlist")
    (tmp_path / "config" / "snapshots").mkdir(parents=True)
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(fp, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(fp, "ROSTERS", tmp_path / "none.json")
    monkeypatch.setattr(fp, "AGES", tmp_path / "ages.json")
    monkeypatch.setattr(fp, "PLAYERLIST", tmp_path / "data" / "PLAYERLIST.xlsx")
    monkeypatch.setattr(fp, "collect", _collect())
    monkeypatch.setattr(fp, "time", type("T", (), {"sleep": staticmethod(lambda s: None)}))
    fp._searched = []
    return fp


def _searching(fp, monkeypatch, pages):
    """pages: {name searched: page text or an Exception}; any other name: an empty table."""
    def search(league_id, name):
        fp._searched.append(name)
        page = pages.get(name, _page([]))
        if isinstance(page, Exception):
            raise page
        return page
    monkeypatch.setattr(fp, "fetch_search_page", search)


def _write_out(fp, tmp_path):
    out = tmp_path / "PL.xlsx"
    assert _run(fp, ["--execute", "--out", str(out), "--no-bbref-ages", "--league-key", KEY]) == 0
    return out, pd.read_excel(out), playerlist_freshness.read_stamp(out)


def _one(df, name):
    rows = df[df["player_name"] == name]
    assert len(rows) == 1, (name, list(df["player_name"]))
    return rows.iloc[0]


# --- the fetch ---------------------------------------------------------------

def test_an_injured_free_agent_outside_the_pool_gets_yahoos_own_row(fetch, tmp_path, monkeypatch, capsys):
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")])
    _searching(fetch, monkeypatch, {"Kellan Ashby": _page([STAR])})
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._searched == ["Kellan Ashby"]
    k = _one(df, "Kellan Ashby")
    assert (k["player_nba_team"], k["player_position(s)"], int(k["yahoo_id"])) == ("LAC", "SF,PF", 7001)
    assert (k["player_proj_GP"], k["player_total_proj_FP"], k["projectedFPPG"]) == (38.0, 1520.0, 40.0)
    assert len(df) == len(POOL) + 1
    x = projection_overrides.extras_from_stamp(st)
    assert x == {"pool_limit": 175, "rows": [{"yahoo_id": "7001", "player_name": "Kellan Ashby",
                                              "how": "search", "for": "injury entry"}]}
    printed = capsys.readouterr().out
    assert "Injury and rest entries outside Yahoo's 175 (1 added):" in printed
    assert "Kellan Ashby (id 7001, injury entry): Yahoo's row, by search -- LAC, SF,PF, 38 GP, 1,520.00 FP" in printed


def test_a_rest_entry_player_is_included_and_a_no_entry_answer_is_not(fetch, tmp_path, monkeypatch):
    _file(tmp_path, rest=[_rest("Wes Calloway", "PHI")], no_entry=["Mateo Rinaldi"])
    _searching(fetch, monkeypatch, {"Wes Calloway": _page([RESTER]), "Mateo Rinaldi": _page([GUARD])})
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._searched == ["Wes Calloway"]          # rest_no_entry is an answer, not an entry
    assert _one(df, "Wes Calloway")["projectedFPPG"] == 45.0
    assert "Mateo Rinaldi" not in set(df["player_name"])
    assert projection_overrides.extras_from_stamp(st)["rows"][0]["for"] == "rest entry"


def test_a_player_already_in_the_fetch_is_not_searched_or_doubled(fetch, tmp_path, monkeypatch):
    """Rostered (status=T) or in the pool, under any spelling PlayerIndex resolves."""
    _file(tmp_path, players=[_injury("Arlo Vance", "BOS"), _injury("Dario Pelle", "SAC")],
          rest=[_rest("Bram Okafor", "BOS")])
    monkeypatch.setattr(fetch, "collect", _collect({"Arlo Vance": "Kevin Quran't"}))
    _searching(fetch, monkeypatch, {})
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._searched == [] and len(df) == len(POOL)
    assert (df["player_name"] == "Dario Pell\u00e9").sum() == 1
    assert projection_overrides.extras_from_stamp(st)["rows"] == []


def test_a_player_with_an_injury_and_a_rest_entry_is_one_row(fetch, tmp_path, monkeypatch):
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")], rest=[_rest("Kellan Ashby", "LAC")])
    _searching(fetch, monkeypatch, {"Kellan Ashby": _page([STAR])})
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._searched == ["Kellan Ashby"] and (df["player_name"] == "Kellan Ashby").sum() == 1
    assert [x["for"] for x in projection_overrides.extras_from_stamp(st)["rows"]] == ["injury entry"]


def test_one_the_search_cannot_find_is_printed_and_left_out_with_no_built_row(fetch, tmp_path, monkeypatch, capsys):
    """Even with a snapshot that has him: an entry sets no numbers, so a built row would be stale ones."""
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC"), _injury("Mateo Rinaldi", "POR")])
    pd.DataFrame([{"player_name": "Kellan Ashby", "player_nba_team": "LAC", "player_position(s)": "SF,PF",
                   "player_total_proj_FP": 2800.0, "player_proj_GP": 70.0, "projectedFPPG": 40.0,
                   "age": 30}]).to_excel(tmp_path / "config" / "snapshots" / "PLAYERLIST_2026-11-02.xlsx",
                                         index=False)
    _searching(fetch, monkeypatch, {"Kellan Ashby": _page([]), "Mateo Rinaldi": OSError("no network")})
    out, df, st = _write_out(fetch, tmp_path)           # the run still succeeds
    assert len(df) == len(POOL)
    assert projection_overrides.extras_from_stamp(st)["rows"] == []
    printed = capsys.readouterr().out
    assert ("NOT ADDED -- Kellan Ashby (injury entry): Yahoo search for 'Kellan Ashby' returned no row of "
            "that name; left out (no row is built for an entry)") in printed
    assert "NOT ADDED -- Mateo Rinaldi (injury entry): Yahoo search failed (OSError: no network)" in printed


def test_a_zeroed_yahoo_row_is_left_out_because_it_would_stop_the_nightly(fetch, tmp_path, monkeypatch, capsys):
    _file(tmp_path, players=[_injury("Theo Marchetti", "OKC", back="2027-03-29")])
    _searching(fetch, monkeypatch, {"Theo Marchetti": _page([ZEROED])})
    out, df, st = _write_out(fetch, tmp_path)
    assert "Theo Marchetti" not in set(df["player_name"])
    printed = capsys.readouterr().out
    assert ("NOT ADDED -- Theo Marchetti (injury entry): Yahoo projects 0 GP / 0.00 FPPG, outside "
            "check_playerlist's bounds (FPPG 5-90, GP 1-82), which would stop the nightly") in printed
    assert "A projection override (config/PROJECTION_OVERRIDES.json) brings him in" in printed


def test_the_bounds_are_check_playerlists_own(fetch):
    """One definition: the floor that would refuse the file is the floor that keeps the row out."""
    import inspect
    check = _load("check_playerlist")
    assert fetch.check_bounds() == (check.FPPG_FLOOR, check.FPPG_CEILING, check.GP_CEILING)
    src = inspect.getsource(fetch.entry_rows) + inspect.getsource(fetch.check_bounds)
    assert "5.0" not in src and "90" not in src and "82" not in src


def test_a_snapshot_id_is_matched_by_id_and_a_namesake_is_not_taken(fetch, tmp_path, monkeypatch, capsys):
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")])
    pd.DataFrame([{"player_name": "Kellan Ashby", "player_nba_team": "LAC", "player_position(s)": "SF,PF",
                   "player_total_proj_FP": 2800.0, "player_proj_GP": 70.0, "projectedFPPG": 40.0,
                   "age": 30, "yahoo_id": 7001}]).to_excel(
        tmp_path / "config" / "snapshots" / "PLAYERLIST_2026-11-02.xlsx", index=False)
    namesake = ("9999", "Kellan Ashby", "MEM", "PG", "60", "900.00")
    _searching(fetch, monkeypatch, {"Kellan Ashby": _page([namesake])})
    out, df, st = _write_out(fetch, tmp_path)
    assert "Kellan Ashby" not in set(df["player_name"])
    assert "returned no row with id 7001" in capsys.readouterr().out
    # and with his own row on the page too, his is the one taken
    _searching(fetch, monkeypatch, {"Kellan Ashby": _page([namesake, STAR])})
    out, df, st = _write_out(fetch, tmp_path)
    assert int(_one(df, "Kellan Ashby")["yahoo_id"]) == 7001


def test_with_no_known_id_two_rows_of_his_name_are_taken_as_neither(fetch, tmp_path, monkeypatch, capsys):
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")])
    namesake = ("9999", "Kellan Ashby", "MEM", "PG", "60", "900.00")
    _searching(fetch, monkeypatch, {"Kellan Ashby": _page([namesake, STAR])})
    out, df, st = _write_out(fetch, tmp_path)
    assert "Kellan Ashby" not in set(df["player_name"])
    assert "returned 2 players of that name (ids 9999, 7001): not taken by name" in capsys.readouterr().out


def test_an_accented_yahoo_spelling_is_taken_through_playerindex(fetch, tmp_path, monkeypatch):
    _file(tmp_path, players=[_injury("Theo Marchetti", "OKC")])
    _searching(fetch, monkeypatch, {"Theo Marchetti": _page([("7003", "Th\u00e9o Marchetti", "OKC", "SF", "20", "500.00")])})
    out, df, st = _write_out(fetch, tmp_path)
    assert _one(df, "Th\u00e9o Marchetti")["projectedFPPG"] == 25.0


def test_a_team_that_differs_from_the_entry_is_taken_and_said(fetch, tmp_path, monkeypatch, capsys):
    """A trade since the entry was written, most likely: Yahoo's team is the file's."""
    _file(tmp_path, players=[_injury("Kellan Ashby", "NYK")])
    _searching(fetch, monkeypatch, {"Kellan Ashby": _page([STAR])})
    out, df, st = _write_out(fetch, tmp_path)
    assert _one(df, "Kellan Ashby")["player_nba_team"] == "LAC"
    assert "<-- his entry says NYK, Yahoo says LAC" in capsys.readouterr().out


def test_an_override_player_with_an_entry_is_one_row_the_overrides(fetch, tmp_path, monkeypatch):
    """5f runs first; the entry pass then finds him in the fetch and leaves him alone."""
    (tmp_path / "config" / "PROJECTION_OVERRIDES.json").write_text(json.dumps({"overrides": [{
        "yahoo_id": "7003", "player_name": "Theo Marchetti",
        "set": {"projectedFPPG": 30.0, "player_proj_GP": 40},
        "replaces": {"projectedFPPG": 0.0, "player_proj_GP": 0.0}, "reason": "zeroed", "source": "test",
        "added": "2026-12-19", "review_by": "2026-12-26"}]}), encoding="utf-8")
    _file(tmp_path, players=[_injury("Theo Marchetti", "OKC")])
    _searching(fetch, monkeypatch, {"Theo Marchetti": _page([ZEROED])})
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._searched == ["Theo Marchetti"]                  # once: 5f's search
    assert _one(df, "Theo Marchetti")["projectedFPPG"] == 30.0
    assert [x.get("for") for x in projection_overrides.extras_from_stamp(st)["rows"]] == [None]


def test_no_injury_file_is_no_entries(fetch, tmp_path, monkeypatch):
    _searching(fetch, monkeypatch, {})
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._searched == [] and len(df) == len(POOL)


def test_a_broken_injury_file_refuses_rather_than_skipping(fetch, tmp_path, monkeypatch):
    (tmp_path / "config" / "INJURY_OVERRIDES.json").write_text("{not json", encoding="utf-8")
    _searching(fetch, monkeypatch, {})
    with pytest.raises(json.JSONDecodeError):
        _run(fetch, ["--out", str(tmp_path / "PL.xlsx"), "--no-bbref-ages", "--league-key", KEY])


def test_the_preview_writes_nothing(fetch, tmp_path, monkeypatch, capsys):
    """Nick's check is a preview: it searches and prints, and writes no file."""
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")])
    _searching(fetch, monkeypatch, {"Kellan Ashby": _page([STAR])})
    before = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
    assert _run(fetch, ["--no-bbref-ages", "--league-key", KEY]) == 0
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")) == before
    assert "Kellan Ashby (id 7001, injury entry)" in capsys.readouterr().out


# --- downstream ----------------------------------------------------------------

def test_his_entry_resolves_and_he_is_a_free_agent_once_he_has_a_row(fetch, tmp_path, monkeypatch):
    """Before: 'match no rostered player and nothing in PLAYERLIST: inert'."""
    entry = _injury("Kellan Ashby", "LAC")
    _file(tmp_path, players=[entry])
    _searching(fetch, monkeypatch, {"Kellan Ashby": _page([STAR])})
    out, df, st = _write_out(fetch, tmp_path)
    before = resolve_injury_overrides({"players": [entry]}, {"Nick": []}, [p[1] for p in POOL])
    after = resolve_injury_overrides({"players": [entry]}, {"Nick": []}, list(df["player_name"]))
    assert before["_unresolved"] == ["Kellan Ashby"] and after["_unresolved"] == []
    fa = free_agents(df, {"Nick": ["Arlo Vance"]})
    assert "Kellan Ashby" in set(fa["player_name"])


@pytest.fixture
def check(tmp_path, monkeypatch):
    mod = _load("check_playerlist")
    for rel in (DURABILITY_PRIOR["snapshot"], "config/SCHEDULE.json", NBA_SCHEDULE_FILE):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        if (ROOT / rel).is_file():
            shutil.copy2(ROOT / rel, tmp_path / rel)
    monkeypatch.setattr(mod, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(mod, "PLAYERLIST", tmp_path / "data" / "PLAYERLIST.xlsx")
    monkeypatch.setattr(mod, "ROSTERS", tmp_path / "config" / "ROSTERS.json")
    monkeypatch.setattr(mod, "SNAPSHOTS", tmp_path / "snapshots")
    mod.PLAYERLIST.parent.mkdir(parents=True, exist_ok=True)
    mod.SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    return mod


def _pool_frame(n=40):
    teams = ["BOS", "NYK", "MIL", "DEN", "LAL", "GSW", "PHX", "DAL"]
    rows = []
    for i in range(n):
        gp = 60.0 - (i % 5)
        fppg = 50.0 - i * 0.5
        rows.append({"player_name": f"Player {chr(65 + i // 26)}{chr(65 + i % 26)}",
                     "player_nba_team": teams[i % len(teams)], "player_position(s)": "SF",
                     "player_total_proj_FP": round(fppg * gp, 2), "player_proj_GP": gp,
                     "projectedFPPG": fppg, "age": 26, "yahoo_id": 1000 + i})
    return pd.DataFrame(rows)


def _with_star(frame):
    row = {"player_name": "Kellan Ashby", "player_nba_team": "LAC", "player_position(s)": "SF,PF",
           "player_total_proj_FP": 1520.0, "player_proj_GP": 38.0, "projectedFPPG": 40.0, "age": 30,
           "yahoo_id": 7001}
    out = pd.concat([frame, pd.DataFrame([row])], ignore_index=True)
    return out.sort_values("player_total_proj_FP", ascending=False).reset_index(drop=True)


def _entry_stamp():
    return {projection_overrides.STAMP_KEY: projection_overrides.stamp_value([], []),
            projection_overrides.EXTRA_KEY: projection_overrides.extra_value(
                [{"yahoo_id": "7001", "player_name": "Kellan Ashby", "how": "search", "for": "injury entry"}],
                175)}


@pytest.fixture
def on_1124(check, monkeypatch):
    """5f's day (any day works; this one is before the Cup's stand-in window)."""
    from datetime import date
    import modules.league_clock as lc

    class D(date):
        @classmethod
        def today(cls):
            return cls(2026, 11, 24)
    monkeypatch.setattr(playerlist_freshness, "date", D)
    monkeypatch.setattr(check, "date", D)
    monkeypatch.setattr(lc, "league_today", lambda *a, **k: D.today())


def test_check_reports_an_entry_row_as_one_and_counts_it_as_nothing_else(check, on_1124, capsys):
    base = _pool_frame()
    playerlist_freshness.write(base, check.SNAPSHOTS / "PLAYERLIST_2026-11-16.xlsx", "yahoo:test",
                               now=datetime(2026, 11, 16, 1, 0))
    playerlist_freshness.write(_with_star(base), check.PLAYERLIST, "yahoo:test",
                               now=datetime(2026, 11, 24, 0, 41), extra=_entry_stamp())
    rc = _run(check, [])
    out = capsys.readouterr().out
    assert ("1 injury/rest entry row added outside Yahoo's 175: Kellan Ashby (injury entry, Yahoo's row, "
            "by search)") in out
    assert "override row" not in out
    assert f"({len(base)} players in both)" in out
    assert "duplicate" not in out and "shifted" not in out and "renamed" not in out
    assert "FAILURES" not in out, out
    assert rc == 0


def test_a_stamped_entry_row_missing_from_the_file_fails(check, on_1124, capsys):
    base = _pool_frame()
    playerlist_freshness.write(base, check.SNAPSHOTS / "PLAYERLIST_2026-11-16.xlsx", "yahoo:test",
                               now=datetime(2026, 11, 16, 1, 0))
    playerlist_freshness.write(base, check.PLAYERLIST, "yahoo:test",
                               now=datetime(2026, 11, 24, 0, 41), extra=_entry_stamp())
    assert _run(check, []) == 1
    assert "rows that are not in the file: ['Kellan Ashby']" in capsys.readouterr().out
