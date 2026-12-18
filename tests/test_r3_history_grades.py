"""R3: League > History's grades (claude/HANDOFF_R3_HISTORY_GRADES_2026-12-16.md).

The stored file (modules/grades.build/check/load/write, scripts/build_grades.py),
the reset's steps, and the Draft and Trades pages, recounted from the file:
every letter, number, line and chip on the page is the file's. Made-up league
(tests/r3_grades_fixture.py), except the tests on the tracked GRADES.json.

The pages need infotips_R3.patch (the grades' InfoTips and column
definitions); until it is applied, the page tests fail saying so."""
from __future__ import annotations

import copy
import html as _html
import json
import re
from collections import Counter
from pathlib import Path

import pytest

import league_state                                    # noqa: F401
import hub_v2_league_fixture as LF
import r3_grades_fixture as RG
from modules import grades as G, season_reset as R, trade_picks as TP
from modules.hub_v2 import infotips, league as L, page_league as PL

ROOT = Path(__file__).resolve().parents[1]
M, DASH, DOT = "−", "—", " · "


# =============================================================================
# helpers
# =============================================================================

@pytest.fixture(scope="module")
def payload():
    from test_hub_v2 import synth_payload
    return synth_payload()


@pytest.fixture()
def inp(payload):
    """The made-up league with two whole graded drafts."""
    i = RG.rich(LF.inputs(copy.deepcopy(payload)))
    i.update(RG.graded(i))
    return i


@pytest.fixture()
def tips():
    missing = [k for k in ("grades_draft", "grades_trades") if k not in infotips.TIPS] + \
        [k for k in ("pick_player", "grade", "points", "games", "vs_slot", "proj", "kept")
         if k not in infotips.COLUMNS["draft"]]
    assert not missing, f"apply _to_delete/r3/patches/infotips_R3.patch first: infotips lacks {missing}"


def _view(inp, which):
    """The chip's model as the page gets it (view.league_history's joins)."""
    teams = {m: {"cls": f"lh-t-{m.lower()}", "href": f"#/teams/{m}", "team": f"{m}'s Team", "manager": m}
             for m in inp["managers"]}
    if which == "draft":
        d = L.draft(inp)
        return dict(d, seasons=[dict(s, rows=[dict(r, team=teams[r["m"]], href="") for r in s["rows"]])
                                for s in d["seasons"]])
    t = L.trades(inp)
    return dict(t, items=[dict(it, teams=[teams[m] for m in it["ms"]],
                               sides=[dict(sd, team=teams[sd["m"]], gets=[dict(g, href="") for g in sd["gets"]])
                                      for sd in it["sides"]]) for it in t["items"]])


def _season(inp, s):
    return next(x for x in _view(inp, "draft")["seasons"] if x["season"] == s)


def _text(h: str) -> str:
    return " ".join(_html.unescape(re.sub(r"<[^>]*>", " ", h)).split())


def _rows(h: str) -> list:
    """A draft table's body: each row's cells as text."""
    body = h[h.index("<tbody>"):h.index("</tbody>")]
    return [[_text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)] for r in re.findall(r"<tr>(.*?)</tr>", body, re.S)]


def _heads(h: str) -> list:
    return [_text(x) for x in re.findall(r"<th[^>]*>(.*?)</th>", h, re.S)]


# =============================================================================
# 1. the stored file
# =============================================================================

def test_the_file_round_trips_and_a_missing_one_is_none(tmp_path, inp):
    assert G.load(tmp_path) is None
    (tmp_path / G.FILE).parent.mkdir(parents=True)
    obj = G.check(G._rounded(inp["grades"]))
    (tmp_path / G.FILE).write_text(G.dumps(obj), encoding="utf-8")
    assert G.load(tmp_path) == obj and G.same_grades(G.load(tmp_path), dict(obj, built_at="another day"))
    assert not G.same_grades(None, obj)


def _break(obj, how):
    o = copy.deepcopy(obj)
    side = next(iter(o["trades"][0]["sides"].values()))
    if how == "schema":
        o["schema"] = 99
    elif how == "a pick's field":
        del o["picks"][3]["vs_slot"]
    elif how == "a letter":
        o["managers"][0]["letter"] = "Z"
    elif how == "chips":
        side["chips"][0]["value"] += 5
    elif how == "a side":
        o["trades"][0]["sides"].popitem()
    elif how == "a manager":
        o["managers"].pop()
    elif how == "twice":
        o["picks"].append(o["picks"][0])
    elif how == "projection":
        o["vs_projection"] = {}
    return o


@pytest.mark.parametrize("how,msg", [("schema", "schema 99"), ("a pick's field", "vs_slot"), ("a letter", "'Z'"),
                                     ("chips", "don't sum"), ("a side", "has the sides"), ("a manager", "managers"),
                                     ("twice", "twice"), ("projection", "vs_projection")])
def test_a_malformed_file_raises(tmp_path, inp, how, msg):
    p = tmp_path / G.FILE
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(_break(inp["grades"], how)), encoding="utf-8")
    with pytest.raises(G.GradesError, match=msg):
        G.load(tmp_path)


def test_a_file_that_is_not_json_raises(tmp_path):
    p = tmp_path / G.FILE
    p.parent.mkdir(parents=True)
    p.write_text("{", encoding="utf-8")
    with pytest.raises(G.GradesError, match="not JSON"):
        G.load(tmp_path)


def test_write_keeps_the_file_when_only_the_time_changes(tmp_path, inp, monkeypatch):
    (tmp_path / G.FILE).parent.mkdir(parents=True)
    base = G.check(G._rounded(inp["grades"]))
    seen = []

    def build(root, cfg=None, *, built_at, previous):
        seen.append(previous)
        return dict(base, built_at=built_at)
    monkeypatch.setattr(G, "build", build)
    assert G.write(tmp_path, built_at="day 1")[1] is True
    first = (tmp_path / G.FILE).read_bytes()
    obj, changed = G.write(tmp_path, built_at="day 2")
    assert changed is False and obj["built_at"] == "day 1" and (tmp_path / G.FILE).read_bytes() == first
    assert seen[0] is None and seen[1]["built_at"] == "day 1"            # the old file reaches the build
    assert b"\r" not in first


def test_a_finished_seasons_projection_is_stored_final_then_carried_over():
    class Ctx:
        rules = {"preseason_projection": {"2026-27": "snap.xlsx"}}
        inputs = type("I", (), {"picks": {"2026-27": [{"player_name": "Ezra Quill"}, {"player_name": "Pax Pembry"}]}})
        fn = None

        def projection(self, season):
            return self.fn
    c = Ctx()
    assert G._vs_projection_rows(c, "2025-26", None) == {}                # before the projections were kept
    row = {"actual": 900.0, "projected": 1000.0, "pct": -0.1}

    class Fn:
        so_far = False

        def __call__(self, n):
            return row if n == "Ezra Quill" else None
    c.fn = Fn()
    assert G._vs_projection_rows(c, "2026-27", None) == {"Ezra Quill": row}
    c.fn = None                                                            # a later reset: its files are gone
    assert G._vs_projection_rows(c, "2026-27", {"vs_projection": {"2026-27": {"Ezra Quill": row}}}) == {"Ezra Quill": row}
    with pytest.raises(G.GradesError, match="would not be final"):
        G._vs_projection_rows(c, "2026-27", None)
    c.fn = Fn()
    c.fn.so_far = True
    with pytest.raises(G.GradesError, match="would not be final"):
        G._vs_projection_rows(c, "2026-27", None)


def test_the_tracked_file_has_g0s_counts_and_letters():
    """G0_RESULT s.4: 56 picks, 8 manager drafts, 72 sides, and their letters (until a reset adds a season)."""
    obj = G.load(ROOT)
    assert obj is not None, "data/historical/GRADES.json is missing: python scripts/build_grades.py"
    old = {"2024-25", "2025-26"}
    assert len([p for p in obj["picks"] if p["season"] in old]) == 56
    assert len([m for m in obj["managers"] if m["season"] in old]) == 8
    sides = [s for t in obj["trades"] if t["season"] <= "2025-26" for s in t["sides"].values()]
    assert len(sides) == 72
    if set(obj["drafts"]) == old:
        def dist(rows):
            return {k.replace(M, "-"): v for k, v in Counter(r["letter"] for r in rows).items()}
        assert dist(obj["picks"]) == {"A+": 3, "A": 4, "A-": 4, "B+": 6, "B": 7, "B-": 6, "C+": 6, "C": 5, "C-": 5,
                                      "D+": 3, "D": 3, "D-": 2, "F": 2}
        assert dist(obj["managers"]) == {"A": 1, "A-": 1, "B+": 1, "C+": 2, "C": 1, "C-": 1, "D": 1}
        assert dist(sides) == {"A+": 4, "A": 5, "A-": 5, "B+": 8, "B": 8, "B-": 9, "C+": 7, "C": 7, "C-": 6, "D+": 4,
                               "D": 4, "D-": 3, "F": 2}


@pytest.mark.slow
@pytest.mark.real
def test_the_tracked_file_is_what_a_build_gives_and_building_writes_no_state():
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import hash_state
    before = hash_state.record()
    old = G.load(ROOT)
    assert G.same_grades(old, G.build(ROOT, built_at="now", previous=old))
    assert hash_state.record() == before


# =============================================================================
# 2. Vs projection, so far and closed
# =============================================================================

def _world(root: Path, through: str, archived: bool = False):
    """A made-up season: a team with 4 games in weeks 1-2, 8 in the year."""
    import pandas as pd
    base = root / "archive" / "2026-27" if archived else root
    for d in (base / "data", base / "config", root / "data"):
        d.mkdir(parents=True, exist_ok=True)
    days = ["2026-10-20", "2026-10-22", "2026-10-27", "2026-10-29"]
    rest = ["2026-12-01", "2026-12-03", "2027-01-05", "2027-01-07"]
    (root / "data" / "nba_schedule_2026-27.json").write_text(json.dumps(
        {"games": [{"date": d, "home": "BOS", "away": "NYK"} for d in days + rest]}), encoding="utf-8")
    (base / "data" / "player_actuals.json").write_text(json.dumps({"season": "2026-27", "players": {
        "1": {"name": "Ezra Quill", "days": {d: [30.0, 1] for d in days if d <= through}}}}), encoding="utf-8")
    (base / "config" / "SCHEDULE.json").write_text(json.dumps({"season_year": "2026-2027", "weeks": [
        {"week": 1, "start_date": "2026-10-20", "end_date": "2026-10-25"},
        {"week": 2, "start_date": "2026-10-26", "end_date": "2026-10-29"}]}), encoding="utf-8")
    pd.DataFrame([{"player_name": "Ezra Quill", "player_nba_team": "BOS", "player_total_proj_FP": 320.0}]).to_excel(
        root / "snap.xlsx", index=False)
    rules = {"preseason_projection": {"2026-27": "snap.xlsx"}}
    cfg = {"season_structure": {"2026-27": {"regular_through": 2}}}
    return G.projection_for("2026-27", root, cfg, rules), cfg, rules


def test_so_far_compares_points_so_far_with_the_projection_for_the_games_so_far(tmp_path):
    fn, _c, _r = _world(tmp_path, "2026-10-22")
    # 320 over 8 games = 40 a game; 2 played: 60 points against 80 projected, never against 4 games' 160
    assert fn.so_far and fn.through == "2026-10-22"
    assert fn("Ezra Quill") == {"actual": 60.0, "projected": 80.0, "pct": pytest.approx(-0.25)}
    assert fn("Nobody Here") is None


def test_a_closed_season_is_read_from_the_resets_archive_and_is_final(tmp_path):
    fn, cfg, rules = _world(tmp_path, "2026-10-29", archived=True)
    assert not fn.so_far and fn("Ezra Quill")["pct"] == pytest.approx(120 / 160 - 1)
    assert G.projection_for("2025-26", tmp_path, cfg, rules) is None       # no snapshot named: a dash
    (tmp_path / "archive" / "2026-27" / "data" / "player_actuals.json").unlink()
    with pytest.raises(G.GradesError, match="player_actuals.json"):
        G.projection_for("2026-27", tmp_path, cfg, rules)


# =============================================================================
# 3. History > Draft, recounted from the file
# =============================================================================

def _kept_text(p):
    if p["kept"] is None:
        return "Pending"
    if not p["kept"]:
        return "No"
    return ("Kept" if p["kept_by"] == p["manager"] else f"Kept by {p['kept_by']}") + f" · R{p['keeper_round']}"


@pytest.mark.parametrize("season", ["2024-25", "2025-26"])
def test_every_pick_row_prints_the_files_values(tips, inp, season):
    h = PL._wide_draft_table(_season(inp, season))
    assert _heads(h) == ["Pick · Player", "Grade", "Then", "Deadline", "Points", "Games", "Vs slot",
                         "Vs projection", "Kept next season"]
    stored = {p["pick_number"]: p for p in inp["grades"]["picks"] if p["season"] == season}
    rows = _rows(h)
    picks = sorted((r for r in inp["all_drafts"] if r["season"] == season), key=lambda r: r["pick_number"])
    assert len(rows) == len(picks) == 60 and len(stored) == 28
    for r, pk in zip(rows, picks):
        assert pk["player_name"] in r[0] and r[0].endswith(pk["manager"])
        p = stored.get(pk["pick_number"])
        if p is None:                                                      # a keeper: no grade, and K
            assert pk["is_keeper"] and " K " in r[0] and [r[1], *r[4:]] == [DASH] * 6
            continue
        from modules.hub_v2.text import num1, pct_signed1         # DEC1: one decimal
        assert r[0].startswith(p["slot"] + " ")
        assert [r[1], *r[4:]] == [p["letter"], num1(p["points"]), str(p["games"]),
                                  pct_signed1(100 * p["vs_slot"]), DASH, _kept_text(p)]


def test_every_managers_card_prints_the_files_letter_line_and_chips_best_first(tips, inp):
    for season in ("2024-25", "2025-26"):
        h = PL.draft_cards_html(_season(inp, season))
        stored = sorted((m for m in inp["grades"]["managers"] if m["season"] == season), key=lambda m: -m["pct"])
        cards = re.findall(r'<details class="v2-gr-row" data-grade-m="([^"]+)">(.*?)</details>', h, re.S)
        assert [c[0] for c in cards] == [m["manager"] for m in stored]
        for (_who, c), m in zip(cards, stored):
            summary, rest = c.split("</summary>")
            assert re.search(r'<span class="v2-bx-gr [^"]*">([^<]+)</span>', summary).group(1) == m["letter"]
            assert m["line"] in _text(summary)
            chips = re.findall(r'<span class="v2-gr-chip">(.*?)</span>', rest)         # behind the tap
            assert [_html.unescape(x) for x in chips] == [x["text"] for x in m["chips"]]
            assert "v2-gr-chip" not in summary


def test_kept_names_the_round_the_other_manager_and_pending():
    p = {"kept": True, "kept_by": "Dana", "manager": "Dana", "keeper_round": 12}
    assert L._kept(p) == "Kept · R12"
    assert L._kept(dict(p, manager="Tyler")) == "Kept by Dana · R12"
    assert L._kept(dict(p, kept=False, kept_by=None)) == "No"
    assert L._kept(dict(p, kept=None)) == "Pending"


def test_kept_shows_all_three_ways_on_the_page(tips, inp):
    cells = {r[8] for r in _rows(PL._wide_draft_table(_season(inp, "2024-25")))}
    assert any(re.fullmatch(r"Kept · R\d+", c) for c in cells) and "No" in cells
    assert any(re.fullmatch(r"Kept by \w+ · R\d+", c) for c in cells)
    for p in inp["grades"]["picks"]:
        if p["season"] == "2025-26":
            p["kept"], p["kept_by"], p["keeper_round"] = None, None, None
    assert {r[8] for r in _rows(PL._wide_draft_table(_season(inp, "2025-26")))} == {"Pending", DASH}


def test_this_seasons_draft_has_vs_projection_so_far_and_no_grades(tips, inp):
    s = _season(inp, "2026-27")
    h = PL.draft_season_html(s)
    assert _heads(h) == ["Pick · Player", "Then", "Now", "Vs projection so far"] and "draft-grades" not in h
    for r in _rows(h):
        v = next((inp["projection"](p["player_name"]) for p in inp["draft_current"]["picks"] if p["player_name"] in r[0]))
        assert r[3] == (DASH if v is None else G.pct_text(v["pct"]))
    inp["projection"].so_far = False                                       # the regular season is over
    assert _heads(PL.draft_season_html(_season(inp, "2026-27")))[3] == "Vs projection"


def test_a_stored_vs_projection_shows_on_a_graded_draft(tips, inp):
    name = next(p["player"] for p in inp["grades"]["picks"] if p["season"] == "2025-26")
    inp["grades"]["vs_projection"]["2025-26"] = {name: {"actual": 1120.0, "projected": 1000.0, "pct": 0.12}}
    rows = _rows(PL._wide_draft_table(_season(inp, "2025-26")))
    assert [r[7] for r in rows if name in r[0]] == ["+12.0%"] and Counter(r[7] for r in rows)[DASH] == 59


def test_an_ungraded_draft_is_unchanged_by_the_grades(inp):
    bare = dict(inp, grades=None, projection=None)
    a, b = (PL.draft_season_html(_season(i, "2023-24")) for i in (inp, bare))
    assert a == b and _heads(a)[:3] == ["Player", "Then", "Deadline"] and "v2-bx-gr" not in a


def test_the_header_and_dates_follow_the_rules(tips, inp):
    h = PL.draft_season_html(_season(inp, "2024-25"))
    for title in ("Draft grades · 2024-25", "2024-25 draft"):           # A.3: the InfoTip right after the title
        assert re.search(re.escape(title) + r'</h2><span class="lh-info">', h)
    assert "opening day Tue Oct 22" in h                                   # A.10
    assert h.rstrip().endswith("K = a keeper</div></section></div>")       # A.6: the card's last line


# =============================================================================
# 4. History > Trades, recounted from the file
# =============================================================================

def test_every_side_prints_its_letter_line_and_chips_and_the_chips_sum(tips, inp):
    tr = _view(inp, "trades")
    stored = {t["key"]: t for t in inp["grades"]["trades"]}
    n = 0
    for t in inp["all_trades"]:
        g = stored[G.trade_key(t)]
        h = PL.trades_season_html(tr, t["season"])
        cards = [c for c in h.split('<section class="lh-card')[1:]
                 if all(p["player_name"] in _html.unescape(c) for p in t["players"])]
        assert len(cards) == 1
        for m, s in g["sides"].items():
            c = cards[0].split(f'data-side="{m}"')[1].split('<div class="v2-lg-side"')[0]
            head, rest = c.split("<details>")
            assert re.search(r'<span class="v2-bx-gr [^"]*">([^<]+)</span>', head).group(1) == s["letter"]
            assert s["line"] in _text(head) and "v2-gr-chip" not in head
            chips = [_html.unescape(x) for x in re.findall(r'<span class="v2-gr-chip">(.*?)</span>', rest)]
            assert chips == [x["text"] for x in s["chips"]]
            # the printed chips sum to the stored value (each rounded to a point)
            nums = [float(x.rsplit(" ", 1)[1].replace(",", "").replace(M, "-").replace("±", "")) for x in chips]
            assert sum(nums) == pytest.approx(s["value"], abs=0.5 * len(nums) + 0.01)
            assert set(G.numbers_in(s["line"])) <= {x for c_ in chips for x in G.numbers_in(c_)}
            n += 1
    assert n == 2 * len(inp["all_trades"])


def test_this_seasons_trades_say_graded_after_the_season(tips, inp):
    h = PL.trades_season_html(_view(inp, "trades"), "2026-27")
    assert h.count("Graded after the season") == 1 and "v2-bx-gr" not in h and "Fri Nov 20, 2026" in h


def test_a_past_trade_the_file_lacks_is_said_to_be_ungraded(tips, inp, capsys):
    inp["grades"]["trades"] = inp["grades"]["trades"][1:]
    tr = L.trades(inp)
    assert [it["status"] for it in tr["items"] if it["season"] != "2026-27"].count("Not graded") == 1
    assert "1 past trade(s) not in GRADES.json" in capsys.readouterr().out


def test_a_picks_arrow_text_stays(inp):
    b = L._became(inp)
    live = [r for r in inp["all_drafts"] if r["season"] == "2025-26" and r["round"] == 2]
    p = {"draft": "2025-26", "round": 2, "original_manager": "Marcus", "to_manager": "Marcus"}
    assert TP.show(p, b) == f"Marcus's 2025 2nd → {live[0]['player_name']}, 2.01"


# =============================================================================
# 5. missing, malformed, stale
# =============================================================================

def test_a_missing_file_shows_todays_tables_and_logs_one_line(tmp_path, inp):
    lines = []
    got = L.stored_grades(tmp_path, "2031-32", inp["all_drafts"], echo=lines.append)
    assert got == {"grades": None, "grades_error": None, "projection": None}
    assert len(lines) == 1 and "no data/historical/GRADES.json" in lines[0]
    bare = dict(inp, **got)
    h = PL.draft_season_html(_season(bare, "2025-26"))
    assert _heads(h) == ["Pick", "Player", "Then", "Deadline"] and "v2-bx-gr" not in h
    tr = PL._trades(_view(bare, "trades"))
    assert "v2-bx-gr" not in tr and "Graded" not in tr and "couldn" not in tr


def test_a_malformed_file_says_so_on_both_pages_and_nothing_is_graded(tmp_path, inp):
    p = tmp_path / G.FILE
    p.parent.mkdir(parents=True)
    p.write_text('{"schema": 99}', encoding="utf-8")
    lines = []
    got = L.stored_grades(tmp_path, "2031-32", inp["all_drafts"], echo=lines.append)
    assert got["grades"] is None and "GradesError" in got["grades_error"] and "FAILED" in lines[0]
    bad = dict(inp, **got)
    for h in (PL._draft(_view(bad, "draft")), PL._trades(_view(bad, "trades"))):
        assert h.count("Grades couldn’t load.") == 1 and "v2-bx-gr" not in h


def test_a_file_whose_picks_are_not_the_drafts_is_stale(inp):
    L.check_picks(inp["grades"], inp["all_drafts"])
    bad = copy.deepcopy(inp["grades"])
    bad["picks"][0]["manager"] = "Nobody"
    with pytest.raises(L.LeagueError, match="differ on 1 pick"):
        L.check_picks(bad, inp["all_drafts"])
    with pytest.raises(L.LeagueError, match="differ on 1 pick"):
        L.check_picks(dict(inp["grades"], picks=inp["grades"]["picks"][1:]), inp["all_drafts"])


# =============================================================================
# 6. the reset, one definition, words and characters
# =============================================================================

def test_the_resets_grades_steps_are_in_order():
    names = [s.name for s in R.STEPS]
    assert names.index("grades") == names.index("round_values") + 1
    assert names.index("archive") < names.index("grades")                  # so the closed season reads archive/<season>/
    assert names.index("grades_kept") == names.index("draft_pull") + 1
    by = {s.name: s for s in R.STEPS}
    assert by["grades"].needs == ("round_values",) and set(by["grades_kept"].needs) == {"draft_pull", "grades"}
    assert "grades_kept" in by["cloud_resume"].needs
    assert all("GRADES.json" in by[k].writes for k in ("grades", "grades_kept"))


def test_a_picks_row_and_its_text_are_one_reading():
    rows = [{"pick_number": i + 1, "round": i // 4 + 1, "manager": m, "player_name": f"P{i}", "is_keeper": False}
            for i, m in enumerate(["Marcus", "Tyler", "Dana", "Jordan"] * 2)]
    b = TP.Became({"2024-25": rows})
    p = {"draft": "2024-25", "round": 2, "original_manager": "Dana", "to_manager": "Dana"}
    assert b.row(p) == dict(rows[6], in_round=3) and b.of(p) == "P6, 2.03"
    assert b.row(dict(p, to_manager="Tyler")) is None and b.of(dict(p, to_manager="Tyler")) is None
    src = (ROOT / "modules" / "grades.py").read_text(encoding="utf-8")
    assert "became.row(" in src and "became.of(" not in src and 'rsplit(", "' not in src


def test_the_hub_grades_nothing():
    for f in ("league.py", "page_league.py"):
        src = (ROOT / "modules" / "hub_v2" / f).read_text(encoding="utf-8")
        for word in ("grades.Context", "G.Context", "draft_grades(", "trade_grades(", "percentile(", "G.letter(", "G.build("):
            assert word not in src, (f, word)


def test_the_infotips_weights_are_the_configs(tips):
    r = G.rules()
    k = f"{r['keeper_credit_points']:g}"
    draft, trades = infotips.tip("grades_draft")[1], infotips.tip("grades_trades")[1]
    assert f"{k} points of credit" in draft and f"; {k} for each of them he kept" in trades
    assert r["trade_weights"] == {"season_points": 1.0, "picks": 1.0, "money_points_per_dollar": 1.0}
    assert "1 point per dollar" in trades


def test_the_words_and_characters_pass_the_publish_audits(tips, inp):
    from modules.hub_v2 import fonts, publish_check as pc
    # the real file's lines and chips too (read only; nothing printed)
    obj = G.load(ROOT)
    sides = [s for t in obj["trades"] for s in t["sides"].values()] + obj["managers"]
    real = "".join(f"<p>{_html.escape(s['line'])}</p>" + PL._chips([c["text"] for c in s["chips"]]) for s in sides)
    pieces = {"draft": PL._draft(_view(inp, "draft")), "trades": PL._trades(_view(inp, "trades")), "real": real}
    assert pc.champion_audit(pieces) == []
    assert fonts.audit(pieces)["uncovered"] == []
