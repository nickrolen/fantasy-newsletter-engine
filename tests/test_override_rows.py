"""5f item 1: a projection override reaches its player even outside Yahoo's pool.

Evan Mobley (11-18 on): a free agent Yahoo projects at 0 GP / 0 FP, so he sorts
out of the 175-player pool and his override (37.4 FPPG over his team's games)
had no row to patch -- invisible on Market and in Advice, his injury entry
inert. fetch_playerlist now adds every live override's player by Yahoo id:
Yahoo's own row from its free-agent list, paged on past the pool and kept by id
(CV1, 12-22: the name search it replaced never filtered), or, if he isn't found, a
row BUILT from his last known snapshot row and marked as built. The entry pass (PL1)
reads on from where the override pass stopped: one walk.
No network: Yahoo's pages are synthetic here.
"""
import importlib.util
import json
import shutil
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules import playerlist_freshness, projection_overrides  # noqa: E402
from modules.data_loader import DURABILITY_PRIOR, NBA_SCHEDULE_FILE, free_agents  # noqa: E402

KEY = "478.l.16778"


def _load(name):
    spec = importlib.util.spec_from_file_location(f"{name}_5f", ROOT / "scripts" / f"{name}.py")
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


def _mobley(**over):
    e = {"yahoo_id": "6514", "player_name": "Evan Mobley",
         "set": {"projectedFPPG": 37.4, "player_proj_GP": "team"},
         "replaces": {"projectedFPPG": 0.0, "player_proj_GP": 0.0},
         "reason": "Yahoo's rest-of-season row is 0 GP / 0 FP", "source": "test",
         "added": "2026-11-16", "review_by": "2026-12-07"}
    e.update(over)
    return e


# The pool: three Cavaliers and others, Mobley not among them.
POOL = [("1", "Donovan Mitchell", "CLE", "SG", 60.0, 2700.0),
        ("2", "Darius Garland", "CLE", "PG", 58.0, 2088.0),
        ("3", "Jarrett Allen", "CLE", "C", 61.0, 1952.0),
        ("4", "Domantas Sabonis", "SAC", "C", 62.0, 3100.0)]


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
    """A page of Yahoo's S_PSR table: a header row, then rows."""
    head = ("<tr><th></th><th></th><th>Players</th><th>Opp</th><th>Roster Status</th>"
            "<th>GP*</th><th>Fan Pts</th></tr>")
    body = "".join(
        f'<tr class="player-row"><td></td><td></td><td><a href="https://sports.yahoo.com/nba/players/{i}/" '
        f'class="name">{n}</a> <span>{t} - {p}</span></td><td>@BOS</td><td>FA</td>'
        f"<td>{g}</td><td>{f}</td></tr>" for i, n, t, p, g, f in rows)
    return f"<table>{head}{body}</table>"


@pytest.fixture
def fetch(tmp_path, monkeypatch):
    fp = _load("fetch_playerlist")
    (tmp_path / "config" / "snapshots").mkdir(parents=True)
    (tmp_path / "data").mkdir()
    (tmp_path / "config" / "PROJECTION_OVERRIDES.json").write_text(
        json.dumps({"overrides": [_mobley()]}), encoding="utf-8")
    monkeypatch.setattr(fp, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(fp, "ROSTERS", tmp_path / "none.json")
    monkeypatch.setattr(fp, "AGES", tmp_path / "ages.json")
    monkeypatch.setattr(fp, "PLAYERLIST", tmp_path / "data" / "PLAYERLIST.xlsx")
    monkeypatch.setattr(fp, "collect", _collect())
    fp._slept, fp._read = [], []
    monkeypatch.setattr(fp, "time", type("T", (), {"sleep": staticmethod(lambda s: fp._slept.append(s))}))
    (tmp_path / "config" / "league_config.json").write_text(
        json.dumps({"playerlist": {"entry_depth": 100}}), encoding="utf-8")
    return fp


def _filler(offset, n=25):
    return [(str(50000 + offset + k), f"Filler {offset + k:03d}", "MEM", "SF", "40", "800.00") for k in range(n)]


def _serving(fp, monkeypatch, placed, last=475):
    """Yahoo's status=A pages: fillers, with placed[offset]'s rows first on that page (or an Exception there)."""
    def fetch_page(league_id, status, offset):
        assert status == "A", status
        fp._read.append(offset)
        x = placed.get(offset, [])
        if isinstance(x, Exception):
            raise x
        return _page(list(x) + _filler(offset, 25 - len(x))) if offset <= last else _page([])
    monkeypatch.setattr(fp, "fetch_page", fetch_page)


ZEROED = ("6514", "Evan Mobley", "CLE", "PF,C", "0", "0.00")


def _write_out(fp, tmp_path):
    out = tmp_path / "PL.xlsx"
    assert _run(fp, ["--execute", "--out", str(out), "--no-bbref-ages", "--league-key", KEY]) == 0
    return out, pd.read_excel(out), playerlist_freshness.read_stamp(out)


def test_an_overridden_free_agent_outside_the_pool_is_fetched_from_the_free_agent_pages_and_patched(
        fetch, tmp_path, monkeypatch, capsys):
    _serving(fetch, monkeypatch, {50: [ZEROED]})
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._read == [0, 25, 50]                                       # and stopped: found
    m = df[df["player_name"] == "Evan Mobley"].iloc[0]
    assert (m["projectedFPPG"], m["player_proj_GP"]) == (37.4, 61.0)      # "team": CLE's max
    assert m["player_total_proj_FP"] == pytest.approx(37.4 * 61.0, abs=0.01)
    assert (m["player_nba_team"], m["player_position(s)"], int(m["yahoo_id"])) == ("CLE", "PF,C", 6514)
    assert len(df) == len(POOL) + 1
    rec = projection_overrides.from_stamp(st)
    assert rec["applied"][0]["replaces_matches"] is True and not rec["unapplied"]
    assert rec["applied"][0]["yahoo"]["player_proj_GP"] == 0.0              # upstream recorded
    x = projection_overrides.extras_from_stamp(st)
    assert x == {"pool_limit": 175, "rows": [
        {"yahoo_id": "6514", "player_name": "Evan Mobley", "how": "page"}]}
    assert "Evan Mobley (id 6514): Yahoo's row, free agent #51" in capsys.readouterr().out


def test_a_row_of_his_name_under_another_id_is_not_taken_and_a_row_is_built_from_the_last_snapshot(
        fetch, tmp_path, monkeypatch, capsys):
    # a namesake in the list: never taken by name alone, and said (the override's id may be the wrong one)
    _serving(fetch, monkeypatch, {0: [("9999", "Evan Mobley", "LAL", "SF", "70", "700.00")]})
    old = pd.DataFrame([{"player_name": "Evan Mobley", "player_nba_team": "CLE",
                         "player_position(s)": "PF,C", "player_total_proj_FP": 2619.0,
                         "player_proj_GP": 69.3, "projectedFPPG": 37.79, "age": 25}])
    old.to_excel(tmp_path / "config" / "snapshots" / "PLAYERLIST_2026-11-09.xlsx", index=False)
    # a newer snapshot without him is skipped, not taken
    pd.DataFrame([{"player_name": "Jarrett Allen", "player_nba_team": "CLE",
                   "player_position(s)": "C", "player_total_proj_FP": 1.0, "player_proj_GP": 1.0,
                   "projectedFPPG": 1.0, "age": 28}]).to_excel(
        tmp_path / "config" / "snapshots" / "PLAYERLIST_2026-11-16.xlsx", index=False)
    out, df, st = _write_out(fetch, tmp_path)
    m = df[df["player_name"] == "Evan Mobley"]
    assert len(m) == 1 and m.iloc[0]["player_nba_team"] == "CLE"
    assert (m.iloc[0]["projectedFPPG"], m.iloc[0]["player_proj_GP"]) == (37.4, 61.0)
    x = projection_overrides.extras_from_stamp(st)["rows"][0]
    assert x["how"] == "built" and x["from"] == "config/snapshots/PLAYERLIST_2026-11-09.xlsx"
    assert fetch._read == [0, 25, 50, 75]                                   # to the configured depth
    assert x["search"] == ("not in Yahoo's free-agent list, offsets 0-99 (no row with his id 6514; Yahoo lists Evan "
                           "Mobley under id 9999: check the override's id; paging stopped: the depth limit (config "
                           "playerlist.entry_depth 100))")
    rec = projection_overrides.from_stamp(st)
    a = rec["applied"][0]
    assert a["built"] is True and a["replaces_matches"] is None
    assert a["yahoo"] == {"player_proj_GP": None, "player_total_proj_FP": None, "projectedFPPG": None}
    printed = capsys.readouterr().out
    assert "BUILT from config/snapshots/PLAYERLIST_2026-11-09.xlsx (CLE, PF,C)" in printed
    # the review still runs on it: review_by fails when due; replaces is said, not faked
    entries = [_mobley()]
    fails, warns, lines = projection_overrides.review(entries, rec, date(2026, 12, 7))
    assert fails == [] and "BUILT" in lines[0] and "was not checked" in warns[0]
    fails, _, _ = projection_overrides.review(entries, rec, date(2026, 12, 8))
    assert len(fails) == 1 and "due for review on 2026-12-07" in fails[0]


def test_a_failed_page_and_no_snapshot_leaves_him_out_and_says_so(fetch, tmp_path, monkeypatch, capsys):
    _serving(fetch, monkeypatch, {0: OSError("no network")})
    out, df, st = _write_out(fetch, tmp_path)
    assert "Evan Mobley" not in set(df["player_name"]) and len(df) == len(POOL)
    assert projection_overrides.extras_from_stamp(st)["rows"] == []
    rec = projection_overrides.from_stamp(st)
    assert rec["unapplied"][0]["why"] == "not in this fetch"
    printed = capsys.readouterr().out
    assert "NOT ADDED -- Evan Mobley: not in Yahoo's free-agent list, no page read" in printed
    assert "error: OSError at offset 0" in printed
    assert "no PLAYERLIST snapshot has him" in printed


def test_a_player_already_in_the_fetch_is_not_looked_for_or_doubled(fetch, tmp_path, monkeypatch):
    global POOL
    _serving(fetch, monkeypatch, {})
    pool = POOL + [("6514", "Evan Mobley", "CLE", "PF,C", 0.0, 0.0)]
    monkeypatch.setattr(sys.modules[__name__], "POOL", pool)
    monkeypatch.setattr(fetch, "collect", _collect({"Evan Mobley": "Kevin Quran't"}))
    out, df, st = _write_out(fetch, tmp_path)
    assert fetch._read == [] and (df["player_name"] == "Evan Mobley").sum() == 1
    assert projection_overrides.extras_from_stamp(st)["rows"] == []


def test_the_built_row_needs_an_override_that_sets_both_numbers(fetch, tmp_path, monkeypatch, capsys):
    (tmp_path / "config" / "PROJECTION_OVERRIDES.json").write_text(
        json.dumps({"overrides": [_mobley(set={"projectedFPPG": 37.4})]}), encoding="utf-8")
    _serving(fetch, monkeypatch, {}, last=0)
    pd.DataFrame([{"player_name": "Evan Mobley", "player_nba_team": "CLE", "player_position(s)": "PF,C",
                   "player_total_proj_FP": 1.0, "player_proj_GP": 1.0, "projectedFPPG": 1.0}]).to_excel(
        tmp_path / "config" / "snapshots" / "PLAYERLIST_2026-11-09.xlsx", index=False)
    out, df, st = _write_out(fetch, tmp_path)
    assert "Evan Mobley" not in set(df["player_name"])
    assert "does not set both projectedFPPG and player_proj_GP" in capsys.readouterr().out


def test_replaces_is_checked_against_yahoos_row_now(fetch, tmp_path, monkeypatch):
    """Yahoo fixed him while he was outside the pool: the found row says so, and the review fails, as for a
    rostered player. A built row never could (every one until 12-22)."""
    _serving(fetch, monkeypatch, {0: [("6514", "Evan Mobley", "CLE", "PF,C", "50", "1,825.00")]})
    out, df, st = _write_out(fetch, tmp_path)
    rec = projection_overrides.from_stamp(st)
    a = rec["applied"][0]
    assert a["replaces_matches"] is False and a["yahoo"]["projectedFPPG"] == 36.5 and "built" not in a
    fails, _w, _l = projection_overrides.review([_mobley()], rec, date(2026, 11, 24))
    assert len(fails) == 1 and "has changed since its override was written" in fails[0]


def _entry(name, team):
    return {"player_name": name, "nba_team": team, "out_weeks": [9], "return_week": 10, "return_date": "2027-01-01"}


def _two_passes(fetch, tmp_path, monkeypatch, placed, entry="Kellan Ashby"):
    (tmp_path / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps({"players": [_entry(entry, "LAC")]}),
                                                               encoding="utf-8")
    _serving(fetch, monkeypatch, placed)
    return _write_out(fetch, tmp_path)


ASHBY = ("7001", "Kellan Ashby", "LAC", "SF,PF", "38", "1,520.00")


@pytest.mark.parametrize("override_at,entry_at,read", [
    (25, 75, [0, 25, 50, 75]),          # the entry pass goes on from the page after the override's
    (75, 25, [0, 25, 50, 75]),          # he was on a page already read: no page is read again
    (50, 50, [0, 25, 50])])
def test_the_two_passes_share_one_walk(fetch, tmp_path, monkeypatch, override_at, entry_at, read):
    placed = {}
    placed.setdefault(override_at, []).append(ZEROED)
    placed.setdefault(entry_at, []).append(ASHBY)
    out, df, st = _two_passes(fetch, tmp_path, monkeypatch, placed)
    assert fetch._read == read and fetch._slept == [1.0] * (len(read) - 1)      # a pause between any two pages
    assert {"Evan Mobley", "Kellan Ashby"} <= set(df["player_name"])
    assert [(x["how"], x.get("for")) for x in projection_overrides.extras_from_stamp(st)["rows"]] == [
        ("page", None), ("page", "injury entry")]


def test_an_override_nobody_finds_walks_once_and_the_entry_pass_reads_nothing_more(fetch, tmp_path, monkeypatch, capsys):
    pd.DataFrame([{"player_name": "Evan Mobley", "player_nba_team": "CLE", "player_position(s)": "PF,C",
                   "player_total_proj_FP": 1.0, "player_proj_GP": 1.0, "projectedFPPG": 1.0}]).to_excel(
        tmp_path / "config" / "snapshots" / "PLAYERLIST_2026-11-09.xlsx", index=False)
    out, df, st = _two_passes(fetch, tmp_path, monkeypatch, {75: [ASHBY]}, entry="Nobody Here")
    assert fetch._read == [0, 25, 50, 75]
    assert projection_overrides.extras_from_stamp(st)["rows"][0]["how"] == "built"
    assert "NOT ADDED -- Nobody Here (injury entry)" in capsys.readouterr().out


def test_an_error_mid_walk_is_not_retried_by_the_second_pass(fetch, tmp_path, monkeypatch):
    out, df, st = _two_passes(fetch, tmp_path, monkeypatch, {25: OSError("down"), 50: [ZEROED, ASHBY]})
    assert fetch._read == [0, 25] and len(df) == len(POOL)


def test_a_built_row_does_not_move_where_the_walk_starts(fetch):
    """The start counts the pool alone. The entry pass used to count a built override row as a free agent: at a page
    boundary it would have started one page late and skipped one."""
    have = {str(i): {"yahoo_id": str(i), "player_name": f"Pool {i:02d}", "owner": None} for i in range(49)}
    pages = fetch.FreeAgentPages("16778", have)
    have["x"] = {"yahoo_id": "x", "player_name": "Built Row", "owner": None}
    assert pages.start == 25


def test_the_name_search_is_gone():
    src = (ROOT / "scripts" / "fetch_playerlist.py").read_text(encoding="utf-8")
    assert "&search=" not in src and "def search_row" not in src


# --- check_playerlist: expected and reported; never a shift, jump or duplicate ---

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
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "PROJECTION_OVERRIDES.json").write_text(
        json.dumps({"overrides": [_mobley()]}), encoding="utf-8")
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


def _with_mobley(frame, now_fppg=37.4, gp=60.0):
    row = {"player_name": "Evan Mobley", "player_nba_team": "CLE", "player_position(s)": "PF,C",
           "player_total_proj_FP": round(now_fppg * gp, 2), "player_proj_GP": gp,
           "projectedFPPG": now_fppg, "age": 25, "yahoo_id": 6514}
    out = pd.concat([frame, pd.DataFrame([row])], ignore_index=True)
    return out.sort_values("player_total_proj_FP", ascending=False).reset_index(drop=True)


def _stamp(how="page"):
    applied = [{"yahoo_id": "6514", "player_name": "Evan Mobley",
                "yahoo": ({"player_proj_GP": 0.0, "player_total_proj_FP": 0.0, "projectedFPPG": 0.0}
                          if how == "page" else
                          {"player_proj_GP": None, "player_total_proj_FP": None, "projectedFPPG": None}),
                "now": {"player_proj_GP": 60.0, "player_total_proj_FP": 2244.0, "projectedFPPG": 37.4},
                "replaces": _mobley()["replaces"], "replaces_matches": True if how == "page" else None,
                "reason": "r", "review_by": "2026-12-07", **({"built": True} if how == "built" else {})}]
    x = {"yahoo_id": "6514", "player_name": "Evan Mobley", "how": how}
    if how == "built":
        x.update({"from": "config/snapshots/PLAYERLIST_2026-11-09.xlsx", "search": "s"})
    return {projection_overrides.STAMP_KEY: projection_overrides.stamp_value(applied, []),
            projection_overrides.EXTRA_KEY: projection_overrides.extra_value([x], 175)}


class _Nov24(date):
    @classmethod
    def today(cls):
        return cls(2026, 11, 24)


@pytest.fixture
def on_1124(check, monkeypatch):
    import modules.league_clock as lc
    monkeypatch.setattr(playerlist_freshness, "date", _Nov24)
    monkeypatch.setattr(check, "date", _Nov24)
    monkeypatch.setattr(lc, "league_today", lambda *a, **k: _Nov24.today())


def _snapshot(check, frame, name="PLAYERLIST_2026-11-16.xlsx", extra=None):
    playerlist_freshness.write(frame, check.SNAPSHOTS / name, "yahoo:test",
                               now=datetime(2026, 11, 16, 1, 0), extra=extra)


def test_check_reports_the_extra_row_and_counts_it_as_nothing_else(check, on_1124, capsys):
    base = _pool_frame()
    _snapshot(check, base)                                   # last week: no Mobley
    live = _with_mobley(base)
    playerlist_freshness.write(live, check.PLAYERLIST, "yahoo:test",
                               now=datetime(2026, 11, 24, 0, 41), extra=_stamp())
    rc = _run(check, [])
    out = capsys.readouterr().out
    assert "1 override row added outside Yahoo's 175: Evan Mobley (Yahoo's row, from its free-agent list)" in out
    assert "Evan Mobley: FPPG 0.00 -> 37.40" in out                    # the override check ran
    assert "duplicate" not in out and "shifted" not in out
    assert "moved more than" not in out                               # no FPPG jump
    assert f"({len(base)} players in both)" in out
    assert "FAILURES" not in out, out
    assert rc == 0


def test_identical_pool_files_are_still_identical_with_the_extra_row_left_out(check, on_1124, capsys):
    """Size and the identical-file check compare the pool only: last week's
    snapshot already had him as an extra row, this week's does too."""
    base = _pool_frame()
    _snapshot(check, _with_mobley(base), extra=_stamp())
    playerlist_freshness.write(_with_mobley(base), check.PLAYERLIST, "yahoo:test",
                               now=datetime(2026, 11, 24, 0, 41), extra=_stamp())
    assert _run(check, []) == 0
    out = capsys.readouterr().out
    assert f"({len(base)} players in both)" in out and "projections unchanged since" in out


def test_a_built_extra_row_is_reported_as_built_and_warns_not_fails(check, on_1124, capsys):
    base = _pool_frame()
    _snapshot(check, base)
    playerlist_freshness.write(_with_mobley(base), check.PLAYERLIST, "yahoo:test",
                               now=datetime(2026, 11, 24, 0, 41), extra=_stamp("built"))
    assert _run(check, []) == 0
    out = capsys.readouterr().out
    assert "Evan Mobley (BUILT from config/snapshots/PLAYERLIST_2026-11-09.xlsx)" in out
    assert "'replaces'" in out and "was not checked" in out


def test_a_shift_in_the_pool_still_fails_with_an_extra_row_present(check, on_1124, capsys):
    base = _pool_frame()
    _snapshot(check, base)
    shifted = base.copy()
    shifted["player_nba_team"] = shifted["player_nba_team"].shift(1).fillna("CLE")
    playerlist_freshness.write(_with_mobley(shifted), check.PLAYERLIST, "yahoo:test",
                               now=datetime(2026, 11, 24, 0, 41), extra=_stamp())
    assert _run(check, []) == 1
    assert "stats shifted against names" in capsys.readouterr().out


def test_a_stamped_extra_row_missing_from_the_file_fails(check, on_1124, capsys):
    base = _pool_frame()
    _snapshot(check, base)
    playerlist_freshness.write(base, check.PLAYERLIST, "yahoo:test",
                               now=datetime(2026, 11, 24, 0, 41), extra=_stamp())
    assert _run(check, []) == 1
    assert "override rows that are not in the file: ['Evan Mobley']" in capsys.readouterr().out


def test_the_free_agent_views_see_him_like_any_other_free_agent():
    """Market, Advice, Players and the cards take free agents from
    data_loader.free_agents: PLAYERLIST rows on no roster. A row in the file is
    all he needed."""
    frame = _with_mobley(_pool_frame(6))
    fa = free_agents(frame, {"Nick": ["Player AA", "Player AB"]})
    assert "Evan Mobley" in set(fa["player_name"])
    assert fa[fa["player_name"] == "Evan Mobley"].iloc[0]["projectedFPPG"] == 37.4


def test_his_injury_entry_applies_once_he_has_a_row():
    """Before: 'match no rostered player and nothing in PLAYERLIST: inert'."""
    from modules.data_loader import resolve_injury_overrides
    entry = {"player_name": "Evan Mobley", "nba_team": "CLE", "out_weeks": [5],
             "return_week": 6, "return_date": "2026-11-29"}
    before = resolve_injury_overrides({"players": [entry]}, {"Nick": []}, list(_pool_frame(6)["player_name"]))
    after = resolve_injury_overrides({"players": [entry]}, {"Nick": []},
                                     list(_with_mobley(_pool_frame(6))["player_name"]))
    assert before["_unresolved"] == ["Evan Mobley"] and after["_unresolved"] == []
