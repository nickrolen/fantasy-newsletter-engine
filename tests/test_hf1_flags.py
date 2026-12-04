"""HF1 (claude/HANDOFF_HF1_HUB_FLAGS_2026-12-03.md): the open flags on the hub,
and "Rest: <player> no entry".

  1. modules/open_flags: the entries' one definition (each parses as a phone
     entry; the issue bodies print the same entries); "still open" per kind,
     answered and unanswered; the hub's view (summary, the check-failed line,
     nothing when nothing is open; a row from before HF1).
  2. the new entry: parse and its refusal, the overrides change and its
     history row, a rest entry replaces it, refused while he has a rest entry,
     the phone path (facts only, its effect line); rest_patterns: scan leaves
     him out, a sit on or after the day brings him back, one before doesn't.
  3. the page: shown only for the commissioner's "I'm..." (CSS on the
     viewer), nothing when no flags; the Copy texts are the entries; tap
     sizes; the text and font audits; the first load's growth.
"""
from __future__ import annotations

import gzip
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import overrides as ov                                            # noqa: E402
import returns_issue as ri                                        # noqa: E402
from modules import open_flags as of                              # noqa: E402
from modules import override_history as oh                        # noqa: E402
from modules import phone_entries as pe                           # noqa: E402
from modules import rest_patterns as rp                           # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
NOW = datetime(2026, 11, 11, 14, 14, tzinfo=LA)
TODAY = date(2026, 12, 3)

RET = {"player": "Coby White", "kind": "return-passed", "return_date": "2026-12-02", "tag": "O",
       "title": "Coby White's return date 12-02 has passed; he is still tagged O"}
RET_OLD = {"player": "Coby White", "return_date": "2026-12-02", "tag": None,       # a row from before HF1
           "title": "Coby White's return date 12-02 has passed; his Yahoo tag is unknown"}
FLAG = {"player": "Kai Moreno", "kind": "rest-flag", "title": rp.title("Kai Moreno"), "last": [3, 4],
        "recent": [["2026-11-20", True], ["2026-11-25", False], ["2026-11-29", True], ["2026-12-02", True]]}
REVIEW = {"player": "Theo Banks", "kind": "rest-review", "form": "b2b", "review_on": "2026-12-01",
          "title": "Rest entry for Theo Banks is due for review (12-01): keep, change or remove"}
OFS = {"player": "Theo Banks", "kind": "rest-ofs", "title": "Rest entry for Theo Banks: Yahoo tags him out for the season"}


def _inj(name, rd):
    return {"player_name": name, "nba_team": "AAA", "return_date": rd}


def _rest(name, review="2026-12-01", kind="b2b"):
    return {"player_name": name, "nba_team": "AAA", "kind": kind, "review_on": review,
            "set_at": "2026-11-10T10:00:00-08:00", "set_by": "issue #1"}


def _ne(name, on):
    return {"player_name": name, "on": on, "set_at": f"{on}T10:00:00-08:00", "set_by": "issue #2"}


# =============================================================================
# 1. the entries, "still open", the hub's view
# =============================================================================

@pytest.mark.parametrize("issue", [RET, RET_OLD, FLAG, REVIEW, dict(REVIEW, form="1 in 3"), OFS])
def test_every_entry_is_a_phone_entry_that_parses(issue):
    for _lab, e in of.entries(issue):
        p = pe.parse_title(e.replace("MM/DD", "12/20"), ["Nick", "Hayden"])
        assert p["kind"] == "injury" and pe.format_title(p) == e.replace("MM/DD", "12/20")


def test_the_entries_are_the_handoffs():
    assert of.entries(RET) == [("Push the date", "Injury: Coby White back MM/DD"),
                               ("Or remove it", "Injury remove: Coby White")]
    assert [e for _l, e in of.entries(FLAG)] == ["Rest: Kai Moreno b2b", "Rest: Kai Moreno 1 in 4",
                                                 "Rest: Kai Moreno no entry"]
    assert [e for _l, e in of.entries(REVIEW)] == ["Rest: Theo Banks b2b review MM/DD", "Rest: Theo Banks 1 in 4",
                                                   "Rest remove: Theo Banks"]
    assert [e for _l, e in of.entries(dict(REVIEW, form="1 in 3"))][:2] == \
        ["Rest: Theo Banks 1 in 3 review MM/DD", "Rest: Theo Banks b2b"]
    assert of.entries(OFS) == [("Remove it", "Rest remove: Theo Banks")]
    assert of.why(RET) == "Return date 12-02 passed; Yahoo still has him O."
    assert of.why(RET_OLD) == "Return date 12-02 passed; his Yahoo tag is unknown."
    assert of.why(FLAG) == "Sat 3 of his last 4 back-to-back second nights."
    assert of.why({"player": "X", "kind": "rest-flag"}) == "Keeps sitting back-to-back second nights."
    with pytest.raises(of.FlagError):
        of.entries({"player": "X", "kind": "something"})


def test_the_issue_bodies_print_the_same_entries(tmp_path, monkeypatch):
    # rest_patterns.body (the flag's issue)
    c = rp.Counts(after_played=4, sat=3, recent=[(date(2026, 11, 20), True), (date(2026, 11, 25), False),
                                                   (date(2026, 11, 29), True), (date(2026, 12, 2), True)])
    body = rp.body("Kai Moreno", c, {}, [], {"last_second_nights": 4, "sat_at_least": 2})
    assert of.entries_md({"kind": "rest-flag", "player": "Kai Moreno"}) in body
    # the nightly's passed return (and its kind), the review and the OFS question
    from test_ia2_rest import _nightly_with_rest
    base, run = _nightly_with_rest(tmp_path, monkeypatch, "2026-11-20", tag="O")
    rest = run._rest_entries(run.ctx["tags"])
    run.ctx["nba_report"] = {"rest": dict(rest, ofs=[{"player": "Coby White", "text": "rests on back-to-backs"}])}
    blob = json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text())
    blob["players"] = [dict(_inj("Coby White", "2026-11-18"))]
    (base / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps(blob))
    run.step_returns()
    block = run.ctx["returns"]
    got = {i.get("kind"): i for i in of.flags(block)}
    assert set(got) == {"return-passed", "rest-review", "rest-ofs"}
    for i in got.values():
        assert of.entries_md(i) in i["body"]
        assert ri.body(block, i["title"]).startswith(i["body"])
    assert got["rest-review"]["form"] == "b2b" and got["rest-review"]["review_on"] == "2026-11-20"


def test_a_passed_return_flag_is_open_until_pushed_or_removed():
    blob = {"players": [_inj("Coby White", "2026-12-02")]}
    assert of.still_open(RET, blob, TODAY) and of.still_open(RET_OLD, blob, TODAY)
    assert not of.still_open(RET, {"players": [_inj("Coby White", "2026-12-10")]}, TODAY)     # pushed
    assert not of.still_open(RET, {"players": [_inj("Coby White", "2026-12-03")]}, TODAY)     # to today
    assert not of.still_open(RET, {"players": []}, TODAY)                                     # removed
    assert of.still_open(RET, {"players": [_inj("coby white", "2026-12-02")]}, TODAY)          # names via PlayerIndex


def test_a_rest_flag_is_open_until_a_rest_entry_or_a_no_entry_that_holds():
    assert of.still_open(FLAG, {"players": []}, TODAY)
    assert not of.still_open(FLAG, {"rest": [_rest("Kai Moreno")]}, TODAY)                    # an entry
    assert not of.still_open(FLAG, {"rest_no_entry": [_ne("Kai Moreno", "2026-12-03")]}, TODAY)
    # the flag the run raised after a strengthened "no entry" (a sit on or after its day) stays open
    assert of.still_open(FLAG, {"rest_no_entry": [_ne("Kai Moreno", "2026-12-02")]}, TODAY)
    assert of.still_open(FLAG, {"rest_no_entry": [_ne("Other Guy", "2026-12-03")]}, TODAY)
    old = {k: v for k, v in FLAG.items() if k not in ("last", "recent")}                     # before HF1
    assert not of.still_open(old, {"rest_no_entry": [_ne("Kai Moreno", "2026-11-01")]}, TODAY)


def test_a_review_and_an_ofs_question_close_on_their_answers():
    assert of.still_open(REVIEW, {"rest": [_rest("Theo Banks", "2026-12-01")]}, TODAY)
    assert not of.still_open(REVIEW, {"rest": [_rest("Theo Banks", "2026-12-24")]}, TODAY)   # a new date
    assert not of.still_open(REVIEW, {"rest": []}, TODAY)                                     # removed
    assert of.still_open(OFS, {"rest": [_rest("Theo Banks", "2026-12-24")]}, TODAY)
    assert not of.still_open(OFS, {"rest": []}, TODAY)


def test_the_hub_view_counts_and_says_when_the_check_failed():
    blob = {"players": [_inj("Coby White", "2026-12-02")], "rest": [_rest("Theo Banks")]}
    block = {"issues": [RET], "removed": [], "rest_issues": [FLAG, dict(FLAG, player="Jalen Okoro"), REVIEW]}
    v = of.hub_view(block, blob, TODAY)
    assert v["summary"] == "4 need an entry · 1 return date passed · 1 rest entry to check · 2 rest patterns"
    assert [r["player"] for r in v["rows"]] == ["Coby White", "Kai Moreno", "Jalen Okoro", "Theo Banks"]
    assert v["rows"][0]["entries"] == [list(x) for x in of.entries(RET)]
    assert v["check_failed"] is None and v["new_issue"] == "https://github.com/nickrolen/newsletter-state/issues/new"
    # all answered: nothing
    none = of.hub_view(block, {"rest": [_rest("Theo Banks", "2026-12-24"), _rest("Kai Moreno"),
                                        _rest("Jalen Okoro")]}, TODAY)
    assert none["rows"] == [] and none["summary"] == "" and none["check_failed"] is None
    assert of.hub_view(None, {}, TODAY)["rows"] == []
    # a failed rest-pattern check is a line of its own
    f = of.hub_view({"issues": [], "rest_flags_error": "KeyError: x"}, {}, TODAY)
    assert f["check_failed"] == "The rest-pattern check failed last night" and f["summary"] == "rest check failed"
    one = of.hub_view({"issues": [RET]}, blob, TODAY)
    assert one["summary"] == "1 needs an entry · 1 return date passed"


def test_the_hub_reads_this_runs_block_else_the_latest_row(tmp_path):
    (tmp_path / "output").mkdir()
    rows = [{"mode": "nightly", "returns": {"issues": [RET_OLD]}}, {"mode": "refresh"},
            {"mode": "nightly", "returns": {"issues": [RET]}}, {"mode": "afternoon"}]
    (tmp_path / "output" / "nightly_runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert of.latest_block(tmp_path) == {"issues": [RET]}
    assert of.latest_block(tmp_path / "nowhere") is None
    src = (ROOT / "modules" / "hub_state.py").read_text(encoding="utf-8")
    assert '"returns": returns if returns is not None else open_flags.latest_block(base)' in src
    assert 'returns=self.ctx.get("returns")' in (ROOT / "modules" / "nightly.py").read_text(encoding="utf-8")


def test_one_definition_of_the_entries():
    """The grammar's forms appear in open_flags only: the nightly and
    rest_patterns build their bodies through it (no second copy)."""
    for f in ("modules/nightly.py", "modules/rest_patterns.py"):
        src = (ROOT / f).read_text(encoding="utf-8")
        code = re.sub(r'"""[\s\S]*?"""', "", src)                    # the docstrings may name the forms
        assert "back MM/DD`" not in code and " no entry`" not in code and "Rest remove: {p}`" not in code, f
        assert "entries_md(" in src, f


# =============================================================================
# 2. "Rest: <player> no entry"
# =============================================================================

@pytest.mark.parametrize("title", ["Rest: Coby White no entry", "rest:  coby white   NO ENTRY"])
def test_no_entry_parses_and_round_trips(title):
    p = pe.parse_title(title)
    assert p == {"kind": "injury", "form": "rest-no-entry", "name": p["name"]}
    assert pe.format_title(p) == re.sub(r"\s+", " ", f"Rest: {p['name']} no entry")
    assert any("no entry" in f for f in pe.FORMS)


@pytest.mark.parametrize("title", ["Rest: Coby White no", "Rest: no entry", "Rest: Coby White no entries"])
def test_a_malformed_no_entry_refuses(title):
    with pytest.raises(pe.TitleRefused, match="starts like a rest entry but matches none of its forms"):
        pe.parse_title(title)


def _base(tmp_path):
    from test_ia2_rest import _project_with_tag
    return _project_with_tag(tmp_path)


def _blob(base):
    return json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text())


def test_no_entry_is_stored_with_its_history_and_replaced(tmp_path):
    base = _base(tmp_path)
    ch = ov.rest_no_entry_change(base, "Coby White", now=NOW, by="issue #51", issue=51)
    ov.apply(base, ch)
    blob = _blob(base)
    assert blob["rest_no_entry"] == [{"player_name": "Coby White", "on": "2026-11-11",
                                      "set_at": "2026-11-11T14:14:00-08:00", "set_by": "issue #51"}]
    assert blob["last_updated"] == "2026-11-11" and blob["players"] == []
    row = oh.read(base)[-1]
    assert (row["action"], row["issue"], row["before"]) == ("rest-no-entry", 51, None)
    rebuilt, _ = oh.as_of(blob, oh.read(base), datetime(2026, 11, 10, tzinfo=LA))
    assert rebuilt["players"] == []                       # as_of passes over it, like the rest list
    assert pe.cause_of("rest-no-entry", "Coby White", ch["after"]) == "rest flag answered: Coby White, no rest entry"
    # a new one replaces the old
    later = NOW + timedelta(days=3)
    ch2 = ov.rest_no_entry_change(base, "Coby White", now=later, by="desk")
    assert any(s.startswith('REPLACES his "no entry" of 2026-11-11') for s in ch2["shown"])
    ov.apply(base, ch2)
    assert [e["on"] for e in _blob(base)["rest_no_entry"]] == ["2026-11-14"]
    # a rest entry replaces it, and says so
    ch3 = ov.rest_change(base, "Coby White", {"kind": "b2b"}, now=later, by="issue #52", issue=52)
    assert any(s.startswith('REPLACES his "no entry"') for s in ch3["shown"])
    ov.apply(base, ch3)
    assert _blob(base)["rest_no_entry"] == [] and len(_blob(base)["rest"]) == 1
    # while he has a rest entry, "no entry" refuses (Rest remove: stops it)
    with pytest.raises(ov.ie.EntryRefused, match="has a rest entry .* `Rest remove: Coby White`"):
        ov.rest_no_entry_change(base, "Coby White", now=later, by="desk")
    with pytest.raises(ov.ie.EntryRefused):
        ov.rest_no_entry_change(base, "Nobody Atall", now=later, by="desk")


def test_the_history_checks_a_no_entry_row():
    with pytest.raises(oh.OverrideHistoryError, match="rest-no-entry has an after"):
        oh.check_row({"schema": 1, "at": "2026-11-11T14:14:00-08:00", "action": "rest-no-entry",
                      "player": "X", "before": None, "after": None, "last_updated_before": None,
                      "last_updated_after": None, "by": "desk", "issue": None}, "t")


def test_the_phone_no_entry_is_facts_only(tmp_path):
    import apply_entry as ae
    base = _base(tmp_path)
    out = ae.apply_one(base, "Rest: Coby White no entry", 61, NOW, NOW)
    assert out["verdict"] == "applied" and out["facts_only"] is True and out["no_entry"] is True
    assert out["cause"] == "rest flag answered: Coby White, no rest entry"
    assert _blob(base)["rest_no_entry"][0]["set_by"] == "issue #61"
    assert ae.applied_as(base, 61).startswith("rest-no-entry Coby White")
    # the effect comment after its facts-only refresh
    d = tmp_path / "eff"
    d.mkdir()
    (d / "before.json").write_text(json.dumps({"week": 4, "lines": None, "title_odds": None}))
    (d / "actions.json").write_text(json.dumps([{"verdict": "applied", "facts_only": True, "no_entry": True}]))
    runs = tmp_path / "runs.jsonl"
    runs.write_text(json.dumps({"mode": "refresh", "outcome": "ok", "facts_only": True}) + "\n")
    ae.cmd_effect(SimpleNamespace(base_path=str(base), out_dir=str(d), runs_file=str(runs), skip=0))
    assert (d / "effect.md").read_text().strip() == ae.NO_ENTRY_OK
    # with a priced entry beside it, the refresh prices (not facts only)
    ok = ae.apply_one(base, "Rest: Derrick White b2b", 62, NOW, NOW)
    assert ok["facts_only"] is False


def _scan(sat_second, no_entries=None):
    from test_ia2_rest import _scan_world, _season, _days, CFG
    import pandas as pd
    from test_absence import _betting_data
    team, played = _season(sat_second)
    data = _betting_data({"BOS": team})
    data.playerlist = pd.DataFrame({"player_name": ["A"], "player_nba_team": ["BOS"]})
    data.historical_playerlog = []
    actuals = {"roster_names": {"A": 1}, "players": {"1": {"name": "A", "days": _days(played, team[-1])}}}
    return team, rp.scan(data, actuals, team[-1], [], CFG, no_entries=no_entries)


def test_no_entry_leaves_him_out_until_strengthened(monkeypatch):
    from test_absence import _betting_data
    monkeypatch.setattr(type(_betting_data({"BOS": []})), "get_current_rosters", lambda self: {"Nick": ["A"]},
                        raising=False)
    team, res = _scan([0, 2])                         # sat second nights 1 and 3 of 4: flagged
    seconds = [team[2 * k + 1] for k in range(4)]
    (f,) = res["flags"]
    assert f["last"] == [2, 4] and f["recent"][1] == [seconds[1].isoformat(), False]
    # a "no entry" after his last sit holds: no flag
    _t, res2 = _scan([0, 2], {"A": seconds[2] + timedelta(days=1)})
    assert res2["flags"] == [] and res2["players"]["A"]["no_entry"] == (seconds[2] + timedelta(days=1)).isoformat()
    # a sit on the day of the "no entry" or after strengthens it: flagged again
    _t, res3 = _scan([0, 2], {"A": seconds[2]})
    assert [x["player"] for x in res3["flags"]] == ["A"]
    # a sit before it doesn't (seconds[2] sat, the "no entry" the day after seconds[2])
    _t, res4 = _scan([0, 2, 3], {"A": seconds[3]})
    assert [x["player"] for x in res4["flags"]] == ["A"]         # seconds[3] sat on the day: strengthened
    _t, res5 = _scan([0, 2], {"A": seconds[3]})                  # nothing sat on or after seconds[3]
    assert res5["flags"] == []
    assert rp.no_entry_holds(date(2026, 12, 3), None) is True
    assert rp.no_entry_holds(date(2026, 12, 3), [["2026-12-03", True]]) is False
    assert rp.no_entry_holds(date(2026, 12, 3), [["2026-12-02", True], ["2026-12-04", False]]) is True


def test_the_nightly_passes_the_no_entries_to_the_scan(tmp_path, monkeypatch):
    from test_ia2_rest import _nightly_with_rest
    from modules import player_actuals as pa
    base, run = _nightly_with_rest(tmp_path, monkeypatch, "2026-12-20")
    blob = _blob(base)
    blob["rest"] = []
    blob["rest_no_entry"] = [_ne("Kai Moreno", "2026-11-18")]
    (base / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps(blob))
    seen = {}

    def fake_scan(*a, **k):
        seen.update(k)
        return {"flags": [{"player": "Kai Moreno", "title": "t", "body": "b", "counts": "2 of 4",
                           "last": [2, 4], "recent": [["2026-11-19", True]]}]}
    monkeypatch.setattr(rp, "scan", fake_scan)
    monkeypatch.setattr(pa, "load", lambda *a, **k: {})
    out = run._rest_flags()
    assert seen["no_entries"] == {"Kai Moreno": date(2026, 11, 18)}
    assert out == [{"player": "Kai Moreno", "kind": "rest-flag", "title": "t", "body": "b", "last": [2, 4],
                    "recent": [["2026-11-19", True]]}]


# =============================================================================
# 3. the page
# =============================================================================

_PAGES = {}


def _pages(monkeypatch):
    """The synthetic page with flags (the commissioner set to one of the made-up
    managers, Marcus), and without."""
    if _PAGES:
        return _PAGES
    import test_hub_v2 as T
    from modules import data_loader
    from modules.hub_v2 import home
    p = T.build_synth_payload()
    _PAGES["none"] = T._render(json.loads(json.dumps(p)))
    monkeypatch.setattr(data_loader, "COMMISSIONER", "Marcus")
    blob = {"players": [_inj("Coby White", "2026-12-02")]}
    block = {"issues": [RET], "rest_issues": [FLAG, dict(FLAG, player="Jalen Okoro"),
                                              dict(FLAG, player="Theo Banks"), dict(FLAG, player="Ana Ruiz")]}
    p["v2"]["home"]["flags"] = home.flags({"returns": block, "overrides_raw": blob, "today": TODAY})
    _PAGES["flags"] = T._render(p)
    _PAGES["view"] = p["v2"]["home"]["flags"]
    return _PAGES


def test_the_flags_show_only_for_the_commissioners_im(monkeypatch):
    pg = _pages(monkeypatch)
    h = pg["flags"]
    home = re.search(r'data-route="home">(.*?)<section class="v2-screen"', h, re.S).group(1)
    assert home.lstrip().startswith('<details class="v2-flags" data-section="flags">')    # the top of Home
    css = re.search(r"<style>(.*?)</style>", h, re.S).group(1)
    assert ".v2-flags{display:none;" in css and '#hub[data-viewer="Marcus"] .v2-flags{display:block}' in css
    assert "#hub[data-viewer] .v2-flags" not in css                     # no other pick, and no pick, shows it
    assert re.findall(r'data-viewer="(\w+)"\] \.v2-flags', css) == ["Marcus"]
    # no flags: nothing on the page, no rule
    none = pg["none"]
    assert 'class="v2-flags"' not in none and '.v2-flags{display:block}' not in none
    assert "5 need an entry" in home and "1 return date passed" in home and "4 rest patterns" in home


def test_the_copy_texts_are_the_entries_and_the_taps_are_big_enough(monkeypatch):
    pg = _pages(monkeypatch)
    import html as _h
    h = pg["flags"]
    shown = [_h.unescape(x) for x in re.findall(r"<code>(.*?)</code><\/span><button type=\"button\" "
                                                 r"class=\"v2-fe-b\" data-copy>Copy</button>", h)]
    want = [e for r in pg["view"]["rows"] for _l, e in r["entries"]]
    assert shown == want and len(want) == 2 + 4 * 3
    assert 'href="https://github.com/nickrolen/newsletter-state/issues/new" target="_blank"' in h
    css = re.search(r"<style>(.*?)</style>", h, re.S).group(1)
    for sel in (".v2-fe-b{", ".v2-fl-head{", ".v2-fl-gh{"):
        rule = css[css.index(sel):css.index("}", css.index(sel))]
        assert "min-height:44px" in rule or "min-height:var(--tap-min)" in rule, sel
    assert "closest('[data-copy]')" in h and "navigator.clipboard.writeText" in h


def test_the_page_passes_the_text_and_font_audits(monkeypatch):
    pg = _pages(monkeypatch)
    from modules.hub_v2 import fonts, publish_check as pc
    h = pg["flags"]
    flags = re.search(r'(<details class="v2-flags".*?</details>)', h, re.S).group(1)
    assert fonts.audit({"flags": flags})["uncovered"] == []
    import test_hub_v2 as T
    txt = T.visible_text(flags)
    assert not re.search(r"\b(champion|title)\b", txt, re.I) and not re.search(r"\brule \d", txt, re.I)
    assert "$" not in txt
    # labels and short lines: no paragraph
    assert max(len(x) for x in re.findall(r">([^<]{1,})<", flags)) < 80


def test_the_first_load_grows_by_about_a_kilobyte_at_most(monkeypatch):
    """Today's shape (four rest flags, one passed date) served as the hub serves
    it: gzipped, then encrypted and base64'd (x 4/3)."""
    pg = _pages(monkeypatch)
    grow = (len(gzip.compress(pg["flags"].encode(), 9, mtime=0)) - len(gzip.compress(pg["none"].encode(), 9, mtime=0)))
    assert grow * 4 / 3 <= 1100, grow
