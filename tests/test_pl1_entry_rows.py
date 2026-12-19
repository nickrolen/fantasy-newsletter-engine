"""PL1: every player with an injury or rest entry is in PLAYERLIST, whatever his rank.

The pool is Yahoo's top N by rest-of-season projection, and an injured star
projects few games: on 12-18 a free agent back around New Year's fell below the
175 cut, so he was missing from Market's Stash, Advice's "+X to IL", the injury
checker's tags and his own entry ("inert"). fetch_playerlist now pages Yahoo's
free-agent list (status=A, the same S_PSR view and parser) on from the first free
agent the pool didn't reach, until every entry player is found or config
playerlist.entry_depth is reached. (12-19: Yahoo's player search ignores search=,
so 5f's search_row never worked; paging does.) No row is built for an entry, and
a row outside check_playerlist's bounds (a zeroed rest of season) is left out,
because it would stop the nightly.

Made-up players; Yahoo's pages are recorded here (no network).
"""
import importlib.util
import json
import shutil
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.error import HTTPError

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


# The pool (status=T and ALL, stubbed): four healthy players, all free agents.
POOL = [("1", "Arlo Vance", "BOS", "SG", 60.0, 2700.0),
        ("2", "Bram Okafor", "BOS", "PG", 58.0, 2088.0),
        ("3", "Cyrus Delmont", "LAL", "C", 61.0, 1952.0),
        ("4", "Dario Pell\u00e9", "SAC", "C", 62.0, 3100.0)]      # an accent, as Yahoo writes some


def _collect(owner_for=None):
    def collect(league_id, status, limit, label):
        out = {}
        for i, n, t, p, g, f in POOL:
            owned = (owner_for or {}).get(n)
            if status == "T" and not owned:
                continue
            out[i] = {"yahoo_id": i, "player_name": n, "nba_team": t, "positions": p,
                      "proj_gp": str(g), "total_fp": f"{f:,.2f}", "owner": owned}
        return out
    return collect


def _page(rows):
    """Yahoo's S_PSR table: a header row, then rows."""
    head = ("<tr><th></th><th></th><th>Players</th><th>Opp</th><th>Roster Status</th>"
            "<th>GP*</th><th>Fan Pts</th></tr>")
    body = "".join(
        f'<tr class="player-row"><td></td><td></td><td><a href="https://sports.yahoo.com/nba/players/{i}/" '
        f'class="name">{n}</a> <span>{t} - {p}</span></td><td>@BOS</td><td>FA</td>'
        f"<td>{g}</td><td>{f}</td></tr>" for i, n, t, p, g, f in rows)
    return f"<table>{head}{body}</table>"


def _filler(offset, n=25):
    """A page of made-up healthy free agents at this offset."""
    return [(str(50000 + offset + k), f"Filler {offset + k:03d}", "MEM", "SF", "40", "800.00")
            for k in range(n)]


STAR = ("7001", "Kellan Ashby", "LAC", "SF,PF", "38", "1,520.00")        # 40.00 FPPG, back in a fortnight
GUARD = ("7002", "Mateo Rinaldi", "POR", "SG", "12", "336.00")          # 28.00 FPPG, out to March
ZEROED = ("7003", "Theo Marchetti", "OKC", "SF", "0", "0.00")           # Yahoo zeroed his rest of season
RESTER = ("7004", "Wes Calloway", "PHI", "C", "50", "2,250.00")         # a rest entry, outside the pool


def _pages(placed: dict, last: int = 475):
    """{offset: page}: filler pages 0..last, with placed[offset] rows put first on that page."""
    out = {}
    for off in range(0, last + 1, 25):
        extra = placed.get(off, [])
        out[off] = _page(list(extra) + _filler(off, 25 - len(extra)))
    return out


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


def _depth(tmp_path, depth=500):
    (tmp_path / "config" / "league_config.json").write_text(
        json.dumps({"playerlist": {"entry_depth": depth}}), encoding="utf-8")


@pytest.fixture
def fetch(tmp_path, monkeypatch):
    fp = _load("fetch_playerlist")
    (tmp_path / "config" / "snapshots").mkdir(parents=True)
    (tmp_path / "data").mkdir()
    _depth(tmp_path)
    monkeypatch.setattr(fp, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(fp, "ROSTERS", tmp_path / "none.json")
    monkeypatch.setattr(fp, "AGES", tmp_path / "ages.json")
    monkeypatch.setattr(fp, "PLAYERLIST", tmp_path / "data" / "PLAYERLIST.xlsx")
    monkeypatch.setattr(fp, "collect", _collect())
    fp._slept = []
    monkeypatch.setattr(fp, "time", type("T", (), {"sleep": staticmethod(lambda s: fp._slept.append(s))}))
    fp._read = []

    def no_search(league_id, name):          # 5f's search; never the entry pass's
        raise AssertionError(f"the entry pass searched for {name}")
    monkeypatch.setattr(fp, "fetch_search_page", no_search)
    return fp


def _serving(fp, monkeypatch, pages):
    """Yahoo's status=A pages by offset: a page, an Exception, or absent (an empty table)."""
    def fetch_page(league_id, status, offset):
        assert status == "A", status                # T and ALL are the stubbed pool
        fp._read.append(offset)
        page = pages.get(offset, _page([]))
        if isinstance(page, Exception):
            raise page
        return page
    monkeypatch.setattr(fp, "fetch_page", fetch_page)


def _write_out(fp, tmp_path):
    out = tmp_path / "PL.xlsx"
    assert _run(fp, ["--execute", "--out", str(out), "--no-bbref-ages", "--league-key", KEY]) == 0
    return out, pd.read_excel(out), playerlist_freshness.read_stamp(out)


def _one(df, name):
    rows = df[df["player_name"] == name]
    assert len(rows) == 1, (name, list(df["player_name"]))
    return rows.iloc[0]


# --- the fetch ---------------------------------------------------------------

def test_an_injured_free_agent_outside_the_pool_gets_yahoos_row_from_the_free_agent_pages(
        fetch, tmp_path, monkeypatch, capsys):
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")])
    _serving(fetch, monkeypatch, _pages({50: [STAR]}))
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._read == [0, 25, 50]                         # and stopped: found
    assert fetch._slept == [1.0, 1.0]                         # a pause between pages, none after the last
    k = _one(df, "Kellan Ashby")
    assert (k["player_nba_team"], k["player_position(s)"], int(k["yahoo_id"])) == ("LAC", "SF,PF", 7001)
    assert (k["player_proj_GP"], k["player_total_proj_FP"], k["projectedFPPG"]) == (38.0, 1520.0, 40.0)
    assert len(df) == len(POOL) + 1
    assert projection_overrides.extras_from_stamp(st) == {"pool_limit": 175, "rows": [
        {"yahoo_id": "7001", "player_name": "Kellan Ashby", "how": "page", "for": "injury entry"}]}
    printed = capsys.readouterr().out
    assert "Injury and rest entries outside Yahoo's 175 (1 added):" in printed
    assert ("Kellan Ashby (id 7001, injury entry): Yahoo's row, free agent #51 -- LAC, SF,PF, 38 GP, "
            "1,520.00 FP") in printed


def test_paging_stops_as_soon_as_every_entry_player_is_found(fetch, tmp_path, monkeypatch):
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC"), _injury("Mateo Rinaldi", "POR")])
    _serving(fetch, monkeypatch, _pages({25: [GUARD], 100: [STAR]}))
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._read == [0, 25, 50, 75, 100]
    assert {"Kellan Ashby", "Mateo Rinaldi"} <= set(df["player_name"])


def test_paging_starts_at_the_page_of_the_first_free_agent_the_pool_did_not_reach(fetch, monkeypatch):
    """60 free agents collected: start at 50 (a page boundary, nothing skipped)."""
    have = {str(i): {"yahoo_id": str(i), "player_name": f"Pool {i:02d}", "owner": None} for i in range(60)}
    have.update({str(900 + i): {"yahoo_id": str(900 + i), "player_name": f"Owned {i}", "owner": "Team"}
                 for i in range(30)})                       # rostered rows don't count
    _serving(fetch, monkeypatch, _pages({75: [STAR]}))
    rows, extra, missed = fetch.entry_rows(KEY, {"players": [_injury("Kellan Ashby", "LAC")]}, have, sources=[])
    assert fetch._read == [50, 75] and [r["player_name"] for r in rows] == ["Kellan Ashby"]


def test_one_past_the_depth_is_printed_and_left_out_and_the_depth_is_the_configs(
        fetch, tmp_path, monkeypatch, capsys):
    _depth(tmp_path, 100)
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")])
    _serving(fetch, monkeypatch, _pages({100: [STAR]}))         # free agent #101: past 100
    out, df, st = _write_out(fetch, tmp_path)                   # the run still succeeds
    assert fetch._read == [0, 25, 50, 75]
    assert "Kellan Ashby" not in set(df["player_name"])
    assert projection_overrides.extras_from_stamp(st)["rows"] == []
    assert ("NOT ADDED -- Kellan Ashby (injury entry): not in Yahoo's free-agent list, offsets 0-99 "
            "(no row of that name; paging stopped: the depth limit (config playerlist.entry_depth 100)); "
            "left out (no row is built for an entry)") in capsys.readouterr().out


def test_the_depth_rule_is_required(fetch, tmp_path, monkeypatch):
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")])
    _serving(fetch, monkeypatch, _pages({}))
    (tmp_path / "config" / "league_config.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="no playerlist.entry_depth"):
        _run(fetch, ["--no-bbref-ages", "--league-key", KEY])
    for bad in (10, "500", True, 0):
        _depth(tmp_path, bad)
        with pytest.raises(ValueError, match="at least 25"):
            fetch.entry_depth()


def test_the_real_config_has_the_rule():
    fp = _load("fetch_playerlist")
    assert fp.entry_depth(ROOT) >= 175


def test_a_list_that_runs_out_or_repeats_stops_and_says_so(fetch, tmp_path, monkeypatch, capsys):
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")])
    _serving(fetch, monkeypatch, {0: _page(_filler(0)), 25: _page(_filler(25, 10))})   # then empty
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._read == [0, 25, 50]
    assert "offsets 0-49 (no row of that name; paging stopped: the list ran out)" in capsys.readouterr().out
    # Yahoo ignoring the offset (the same page every time): one repeat, then stop
    fetch._read.clear()
    same = _page(_filler(0))
    _serving(fetch, monkeypatch, {o: same for o in range(0, 500, 25)})
    _write_out(fetch, tmp_path)
    assert fetch._read == [0, 25]
    assert "paging stopped: Yahoo repeated a page" in capsys.readouterr().out


def test_an_error_mid_paging_leaves_the_rest_out_and_the_run_succeeds(fetch, tmp_path, monkeypatch, capsys):
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC"), _injury("Mateo Rinaldi", "POR")])
    pages = _pages({0: [GUARD], 50: [STAR]})
    pages[25] = HTTPError("u", 503, "busy", {}, None)
    _serving(fetch, monkeypatch, pages)
    out, df, st = _write_out(fetch, tmp_path)
    assert "Mateo Rinaldi" in set(df["player_name"]) and "Kellan Ashby" not in set(df["player_name"])
    printed = capsys.readouterr().out
    assert "NOT ADDED -- Kellan Ashby (injury entry): not in Yahoo's free-agent list, offsets 0-24" in printed
    assert "paging stopped: error: HTTP 503 at offset 25" in printed


def test_a_rest_entry_player_is_included_and_a_no_entry_answer_is_not(fetch, tmp_path, monkeypatch):
    _file(tmp_path, rest=[_rest("Wes Calloway", "PHI")], no_entry=["Mateo Rinaldi"])
    _serving(fetch, monkeypatch, _pages({0: [GUARD], 25: [RESTER]}))
    out, df, st = _write_out(fetch, tmp_path)
    assert _one(df, "Wes Calloway")["projectedFPPG"] == 45.0
    assert "Mateo Rinaldi" not in set(df["player_name"])       # rest_no_entry is an answer, not an entry
    assert projection_overrides.extras_from_stamp(st)["rows"][0]["for"] == "rest entry"


def test_a_player_already_in_the_fetch_is_not_paged_for_or_doubled(fetch, tmp_path, monkeypatch):
    """Rostered (status=T) or in the pool, under any spelling PlayerIndex resolves."""
    _file(tmp_path, players=[_injury("Arlo Vance", "BOS"), _injury("Dario Pelle", "SAC")],
          rest=[_rest("Bram Okafor", "BOS")])
    monkeypatch.setattr(fetch, "collect", _collect({"Arlo Vance": "Kevin Quran't"}))
    _serving(fetch, monkeypatch, _pages({}))
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._read == [] and len(df) == len(POOL)
    assert (df["player_name"] == "Dario Pell\u00e9").sum() == 1
    assert projection_overrides.extras_from_stamp(st)["rows"] == []


def test_a_player_with_an_injury_and_a_rest_entry_is_one_row(fetch, tmp_path, monkeypatch):
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")], rest=[_rest("Kellan Ashby", "LAC")])
    _serving(fetch, monkeypatch, _pages({0: [STAR]}))
    out, df, st = _write_out(fetch, tmp_path)
    assert (df["player_name"] == "Kellan Ashby").sum() == 1
    assert [x["for"] for x in projection_overrides.extras_from_stamp(st)["rows"]] == ["injury entry"]


def test_no_row_is_built_for_one_the_pages_never_reach(fetch, tmp_path, monkeypatch):
    """Even with a snapshot that has him: an entry sets no numbers, so a built row would be stale ones."""
    _depth(tmp_path, 50)
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")])
    pd.DataFrame([{"player_name": "Kellan Ashby", "player_nba_team": "LAC", "player_position(s)": "SF,PF",
                   "player_total_proj_FP": 2800.0, "player_proj_GP": 70.0, "projectedFPPG": 40.0,
                   "age": 30}]).to_excel(tmp_path / "config" / "snapshots" / "PLAYERLIST_2026-11-02.xlsx",
                                         index=False)
    _serving(fetch, monkeypatch, _pages({}))
    out, df, st = _write_out(fetch, tmp_path)
    assert "Kellan Ashby" not in set(df["player_name"]) and len(df) == len(POOL)


def test_a_zeroed_yahoo_row_is_left_out_because_it_would_stop_the_nightly(fetch, tmp_path, monkeypatch, capsys):
    _file(tmp_path, players=[_injury("Theo Marchetti", "OKC", back="2027-03-29")])
    _serving(fetch, monkeypatch, _pages({25: [ZEROED]}))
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


def test_a_snapshot_id_is_matched_by_id_and_a_namesake_is_not_taken(fetch, tmp_path, monkeypatch):
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")])
    pd.DataFrame([{"player_name": "Kellan Ashby", "player_nba_team": "LAC", "player_position(s)": "SF,PF",
                   "player_total_proj_FP": 2800.0, "player_proj_GP": 70.0, "projectedFPPG": 40.0,
                   "age": 30, "yahoo_id": 7001}]).to_excel(
        tmp_path / "config" / "snapshots" / "PLAYERLIST_2026-11-02.xlsx", index=False)
    namesake = ("9999", "Kellan Ashby", "MEM", "PG", "60", "900.00")
    _serving(fetch, monkeypatch, _pages({0: [namesake], 75: [STAR]}))
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._read == [0, 25, 50, 75]                    # the namesake didn't end the paging
    assert int(_one(df, "Kellan Ashby")["yahoo_id"]) == 7001


def test_with_no_known_id_two_rows_of_his_name_are_taken_as_neither(fetch, tmp_path, monkeypatch, capsys):
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")])
    namesake = ("9999", "Kellan Ashby", "MEM", "PG", "60", "900.00")
    _serving(fetch, monkeypatch, _pages({0: [namesake, STAR]}))
    out, df, st = _write_out(fetch, tmp_path)
    assert "Kellan Ashby" not in set(df["player_name"])
    assert "2 players of that name (ids 9999, 7001): not taken by name" in capsys.readouterr().out


def test_an_accented_yahoo_spelling_is_taken_through_playerindex(fetch, tmp_path, monkeypatch):
    _file(tmp_path, players=[_injury("Theo Marchetti", "OKC")])
    _serving(fetch, monkeypatch, _pages({0: [("7003", "Th\u00e9o Marchetti", "OKC", "SF", "20", "500.00")]}))
    out, df, st = _write_out(fetch, tmp_path)
    assert _one(df, "Th\u00e9o Marchetti")["projectedFPPG"] == 25.0


def test_a_team_that_differs_from_the_entry_is_taken_and_said(fetch, tmp_path, monkeypatch, capsys):
    """A trade since the entry was written, most likely: Yahoo's team is the file's."""
    _file(tmp_path, players=[_injury("Kellan Ashby", "NYK")])
    _serving(fetch, monkeypatch, _pages({0: [STAR]}))
    out, df, st = _write_out(fetch, tmp_path)
    assert _one(df, "Kellan Ashby")["player_nba_team"] == "LAC"
    assert "<-- his entry says NYK, Yahoo says LAC" in capsys.readouterr().out


def test_an_override_player_with_an_entry_is_one_row_the_overrides(fetch, tmp_path, monkeypatch):
    """5f runs first (untouched: its search, then its built row); the entry pass finds him in the fetch."""
    (tmp_path / "config" / "PROJECTION_OVERRIDES.json").write_text(json.dumps({"overrides": [{
        "yahoo_id": "7003", "player_name": "Theo Marchetti",
        "set": {"projectedFPPG": 30.0, "player_proj_GP": 40},
        "replaces": {"projectedFPPG": 0.0, "player_proj_GP": 0.0}, "reason": "zeroed", "source": "test",
        "added": "2026-12-19", "review_by": "2026-12-26"}]}), encoding="utf-8")
    _file(tmp_path, players=[_injury("Theo Marchetti", "OKC")])
    monkeypatch.setattr(fetch, "fetch_search_page", lambda league_id, name: _page([ZEROED]))
    _serving(fetch, monkeypatch, _pages({}))
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._read == []
    assert _one(df, "Theo Marchetti")["projectedFPPG"] == 30.0
    assert [x.get("for") for x in projection_overrides.extras_from_stamp(st)["rows"]] == [None]


def test_no_injury_file_is_no_paging_and_no_config_read(fetch, tmp_path, monkeypatch):
    (tmp_path / "config" / "league_config.json").unlink()
    _serving(fetch, monkeypatch, _pages({}))
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._read == [] and len(df) == len(POOL)


def test_a_broken_injury_file_refuses_rather_than_skipping(fetch, tmp_path, monkeypatch):
    (tmp_path / "config" / "INJURY_OVERRIDES.json").write_text("{not json", encoding="utf-8")
    _serving(fetch, monkeypatch, _pages({}))
    with pytest.raises(json.JSONDecodeError):
        _run(fetch, ["--out", str(tmp_path / "PL.xlsx"), "--no-bbref-ages", "--league-key", KEY])


def test_the_preview_writes_nothing(fetch, tmp_path, monkeypatch, capsys):
    """Nick's check is a preview: it pages and prints, and writes no file."""
    _file(tmp_path, players=[_injury("Kellan Ashby", "LAC")])
    _serving(fetch, monkeypatch, _pages({0: [STAR]}))
    before = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
    assert _run(fetch, ["--no-bbref-ages", "--league-key", KEY]) == 0
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")) == before
    assert "Kellan Ashby (id 7001, injury entry)" in capsys.readouterr().out


def test_collect_still_pages_from_zero_to_its_limit(fetch, monkeypatch):
    """The pool's paging is the same loop (page_through), unchanged for it."""
    fp = _load("fetch_playerlist")
    monkeypatch.setattr(fp, "time", type("T", (), {"sleep": staticmethod(lambda s: None)}))
    read = []

    def fetch_page(league_id, status, offset):
        read.append((status, offset))
        return _pages({})[offset]
    monkeypatch.setattr(fp, "fetch_page", fetch_page)
    found = fp.collect("16778", "ALL", 75, "pool")
    assert read == [("ALL", 0), ("ALL", 25), ("ALL", 50)] and len(found) == 75


# --- downstream ----------------------------------------------------------------

def test_his_entry_resolves_and_he_is_a_free_agent_once_he_has_a_row(fetch, tmp_path, monkeypatch):
    """Before: 'match no rostered player and nothing in PLAYERLIST: inert'."""
    entry = _injury("Kellan Ashby", "LAC")
    _file(tmp_path, players=[entry])
    _serving(fetch, monkeypatch, _pages({0: [STAR]}))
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
                [{"yahoo_id": "7001", "player_name": "Kellan Ashby", "how": "page", "for": "injury entry"}],
                175)}


@pytest.fixture
def on_1124(check, monkeypatch):
    """5f's day (any day works; this one is before the Cup's stand-in window)."""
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
            "from its free-agent list)") in out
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
