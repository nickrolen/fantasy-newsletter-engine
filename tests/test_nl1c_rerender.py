"""NL1c: issues 1-6 re-rendered in the new design for the hub's archive
(claude/HANDOFF_NL1C_ARCHIVE_RERENDER_2026-12-07.md s.4).

Synthetic: the archive's swap (the entry points at the re-render, the
original kept under "original"), verify both ways, IssueChanged against the
original, the refusals (--replace, the original never overwritten), the
readers, and the script's checks each catching a planted error.

Real (slow, read-only; nothing is written to output/): each of weeks 1-6
rendered from its draft and report and checked against the issue that
shipped: the hub's Monday-preview blocks, every number, the paragraphs the GM
reads, the table check, the fonts, the size; the dek's numbers; a dry run
writes nothing.
"""

import importlib.util
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from modules import hub_archive, hub_crypto, nl_figures as nf  # noqa: E402
from league_state import needs_state  # noqa: E402

TZ = ZoneInfo("America/Los_Angeles")
T0 = datetime(2026, 11, 2, 11, 6, tzinfo=TZ)
T1 = datetime(2026, 12, 8, 0, 30, tzinfo=TZ)
T2 = datetime(2026, 12, 9, 0, 30, tzinfo=TZ)
TERMS = ["Mgr One", "Mgr Two", "Team Uno", "Team Dos", "<!-- lore:"]

# the six deks Nick approved (claude/NL1C_ARCHIVE_RERENDER_DECISIONS_2026-12-07.md), word for word
APPROVED_DEKS = {
    "1": "Nick opens the season with the week's top score, 1561.80, and a fifth straight win over Benton, "
         "while Hayden beats Garrett by 278.70.",
    "2": "Benton posts the season's highest score, 1735.75, to edge Garrett by 47.20, and Nick beats Hayden "
         "by 250.00 on games played, not points per game.",
    "3": "Benton beats Hayden by 2.05, the third-closest game in league history, and Garrett beats Nick, the "
         "-235 favorite, by 95.40.",
    "4": "Garrett beats Hayden by 775.80, the widest margin the league has on record, and Benton beats Nick as "
         "a +205 underdog to sit alone in first at 3-1.",
    "5": "Garrett follows his record win with a 374.55-point rout of Benton, Nick beats Hayden for the eighth "
         "straight time, and three managers share first at 3-2.",
    "6": "Garrett beats Nick to take first place alone at 4-2, and Hayden ends a four-week losing run with a "
         "44.05-point upset of Benton.",
}


def _script():
    spec = importlib.util.spec_from_file_location("rerender_archive", ROOT / "scripts" / "rerender_archive.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


RA = _script()


# =============================================================================
# the archive (synthetic)
# =============================================================================

ORIGINAL = b"<html>Week 1 -- Mgr One beat Mgr Two, as sent</html>"
RERENDER = b"<html><main>Week 1 -- Mgr One beat Mgr Two, in the new design</main></html>"
RERENDER2 = b"<html><main>Week 1 -- Mgr One beat Mgr Two, in the new design, again</main></html>"


def seed(base, week=1, body=ORIGINAL):
    out = base / "output"
    out.mkdir(exist_ok=True)
    (out / f"WEEK{week}_NEWSLETTER.html").write_bytes(body)
    return hub_archive.archive_issue(base, week, avoid=TERMS, now=T0)["entry"]


def files(base) -> dict:
    d = hub_archive.archive_dir(base)
    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(d.iterdir()) if p.name != "index.json"}


def rr(base, data=RERENDER, week=1, **kw):
    kw.setdefault("dek", "Mgr One beats Mgr Two.")
    kw.setdefault("avoid", TERMS)
    kw.setdefault("now", T1)
    return hub_archive.rerender_issue(base, week, data, **kw)


def test_the_entry_points_at_the_rerender_and_keeps_the_original(tmp_path):
    before = seed(tmp_path)
    old_files = files(tmp_path)
    r = rr(tmp_path)
    e = r["entry"]
    assert r["wrote"] is True
    d = hub_archive.archive_dir(tmp_path)
    # the readers' keys are the re-render's
    assert (d / e["plain"]).read_bytes() == RERENDER and e["sha256"] == hub_archive.sha256(RERENDER)
    assert hub_crypto.open_sealed(hub_crypto.unb64(e["key_b64"]), (d / e["enc"]).read_bytes()) == RERENDER
    assert e["bytes"] == len(RERENDER) and e["enc_bytes"] == (d / e["enc"]).stat().st_size
    assert e["enc_size_text"] == hub_archive.size_text(e["enc_bytes"])
    assert re.fullmatch(r"week01-[0-9a-f]{12}\.html", e["plain"]) and e["plain"] != before["plain"]
    assert e["rerendered_at"] == T1.isoformat(timespec="seconds")
    assert e["dek"] == "Mgr One beats Mgr Two." and e["design"] == "NL1"
    # the original, every old value unchanged
    assert e["original"] == {k: before[k] for k in hub_archive.FILE_KEYS + hub_archive.ORIGINAL_ONLY}
    assert e["source"] == before["source"] and e["archived_at"] == before["archived_at"]
    # the original's files untouched (bytes and mtime); the re-render's beside them
    now_files = files(tmp_path)
    for name, v in old_files.items():
        assert now_files[name] == v
    assert set(now_files) == set(old_files) | {e["plain"], e["enc"]}
    assert hub_archive.load_index(tmp_path)["issues"] == [e]
    hub_archive.verify(tmp_path)


def test_verify_checks_the_rerender_and_the_original(tmp_path):
    seed(tmp_path)
    e = rr(tmp_path)["entry"]
    d = hub_archive.archive_dir(tmp_path)
    for name in (e["original"]["plain"], e["original"]["enc"], e["plain"], e["enc"]):
        keep = (d / name).read_bytes()
        (d / name).write_bytes(keep + b"x")
        with pytest.raises(hub_archive.ArchiveError, match=re.escape(name)):
            hub_archive.verify(tmp_path)
        (d / name).write_bytes(keep)
        hub_archive.verify(tmp_path)
    # a key that doesn't open the original's copy
    idx = json.loads((d / "index.json").read_text())
    good = idx["issues"][0]["original"]["key_b64"]
    idx["issues"][0]["original"]["key_b64"] = e["key_b64"]
    (d / "index.json").write_text(json.dumps(idx))
    with pytest.raises(hub_archive.ArchiveError, match="original"):
        hub_archive.verify(tmp_path)
    idx["issues"][0]["original"]["key_b64"] = good
    del idx["issues"][0]["dek"]
    (d / "index.json").write_text(json.dumps(idx))
    with pytest.raises(hub_archive.ArchiveError, match="no dek"):
        hub_archive.verify(tmp_path)


def test_issue_changed_compares_the_sent_issue_with_the_original(tmp_path):
    seed(tmp_path)
    rr(tmp_path)
    src = tmp_path / "output" / "WEEK1_NEWSLETTER.html"
    hub_archive.verify(tmp_path)                       # the sent file is still the original: fine
    assert hub_archive.archive_issue(tmp_path, 1, avoid=TERMS, now=T2)["why"] == "already archived, identical"
    src.write_bytes(RERENDER)                          # even the re-render's bytes are not the issue as sent
    with pytest.raises(hub_archive.IssueChanged):
        hub_archive.verify(tmp_path)
    with pytest.raises(hub_archive.ArchiveConflict):
        hub_archive.archive_issue(tmp_path, 1, avoid=TERMS, now=T2)
    src.write_bytes(ORIGINAL)
    hub_archive.verify(tmp_path)


def test_a_second_rerender_needs_replace_and_the_original_is_never_replaced(tmp_path):
    seed(tmp_path)
    first = rr(tmp_path)["entry"]
    assert rr(tmp_path)["why"] == "already re-rendered, identical"          # same bytes: a no-op
    with pytest.raises(hub_archive.RerenderExists):
        rr(tmp_path, RERENDER2)
    kept = files(tmp_path)
    second = rr(tmp_path, RERENDER2, replace=True, now=T2, dek="Another dek.")["entry"]
    assert second["sha256"] == hub_archive.sha256(RERENDER2) and second["dek"] == "Another dek."
    assert second["original"] == first["original"]
    assert second["replaced"] == [{**{k: first[k] for k in hub_archive.FILE_KEYS},
                                   "rerendered_at": first["rerendered_at"], "dek": first["dek"], "design": "NL1"}]
    now_files = files(tmp_path)
    for name, v in kept.items():                       # the earlier re-render's files stay on disk
        assert now_files[name] == v
    hub_archive.verify(tmp_path)
    # back to the first re-render: its own files and key, no rewrite
    back = rr(tmp_path, RERENDER, replace=True, now=T2)["entry"]
    assert {k: back[k] for k in hub_archive.FILE_KEYS} == {k: first[k] for k in hub_archive.FILE_KEYS}
    assert [r["sha256"] for r in back["replaced"]] == [second["sha256"]]
    assert files(tmp_path) == now_files
    hub_archive.verify(tmp_path)
    # the original: bytes identical to it are refused, with or without --replace
    for rep in (False, True):
        with pytest.raises(hub_archive.ArchiveError, match="byte-identical"):
            rr(tmp_path, ORIGINAL, replace=rep)
    assert hub_archive.load_index(tmp_path)["issues"][0]["original"] == first["original"]


def test_the_refusals(tmp_path):
    with pytest.raises(hub_archive.ArchiveError, match="not archived"):
        seed(tmp_path, 2)
        rr(tmp_path, week=1)
    with pytest.raises(hub_archive.ArchiveError, match="scan terms"):
        rr(tmp_path, week=2, avoid=None)
    with pytest.raises(hub_archive.ArchiveError, match="dek"):
        rr(tmp_path, week=2, dek="")
    assert "original" not in hub_archive.load_index(tmp_path)["issues"][0]


def test_the_rerenders_copy_is_resealed_until_no_scan_term_turns_up(tmp_path, monkeypatch):
    seed(tmp_path)
    real, calls = hub_crypto.seal, []

    def seal(key, data):
        calls.append(1)
        out = real(key, data)
        return b"Mgr One" + out if len(calls) == 1 else out
    monkeypatch.setattr(hub_crypto, "seal", seal)
    e = rr(tmp_path)["entry"]
    assert len(calls) == 2
    assert b"Mgr One" not in (hub_archive.archive_dir(tmp_path) / e["enc"]).read_bytes()
    monkeypatch.undo()
    hub_archive.verify(tmp_path)


def test_issue_7_on_is_archived_as_today_with_no_original(tmp_path):
    seed(tmp_path, 1)
    rr(tmp_path)
    e7 = seed(tmp_path, 7, b"<html>Week 7 -- Team Uno</html>")
    assert "original" not in e7 and set(e7) == {"week", "source", "sha256", "bytes", "plain", "enc", "enc_sha256",
                                                "enc_bytes", "enc_size_text", "key_b64", "archived_at"}
    hub_archive.verify(tmp_path)


# =============================================================================
# the readers read the re-render, and the hub never lists the original
# =============================================================================

def test_the_readers_get_the_rerender(tmp_path):
    from modules import gm_pack, hub_state
    seed(tmp_path, 1)
    fig = b'<html><main><figure data-figure="game_flow"></figure><blockquote class="lh-pull">x</blockquote></main></html>'
    e = rr(tmp_path, fig)["entry"]
    prev = nf.previous_issue(tmp_path, 2)                 # the variety rule reads the re-render
    assert prev["found"] and prev["figures"] == ["game_flow"] and prev["pull_quote"] is True
    assert prev == nf.previous_from_html(1, fig.decode())
    m = gm_pack.ISSUE_FILE.match(e["plain"])              # the GM pack's file rule takes its name
    assert m and m.group(2) == e["sha256"][:12]
    sched = {"weeks": [{"week": 1, "start_date": "2026-10-20", "end_date": "2026-10-26"}]}
    blk = hub_state.newsletter_block(hub_archive.load_index(tmp_path), sched)
    assert blk["current"]["file"] == e["enc"] and blk["current"]["size"] == e["enc_size_text"]
    assert e["original"]["enc"] not in json.dumps(blk)


def test_the_hub_publishes_the_rerender_and_refuses_the_original(tmp_path):
    from modules import hub_publish
    from test_hub import sample_payload, PASS
    seed(tmp_path, 2, b"<html>Team Uno 1735 def. Team Dos</html>")
    e = rr(tmp_path, b"<html><main>Team Uno 1735 def. Team Dos, re-rendered</main></html>", week=2)["entry"]
    p = sample_payload()
    p["newsletter"]["current"]["file"] = e["enc"]
    rep = hub_publish.build(tmp_path, p, PASS, terms=TERMS, iterations=1000, now=T1)
    assert sorted(rep["files"]) == ["index.html", f"issues/{e['enc']}"]
    assert (hub_publish.publish_dir(tmp_path) / "issues" / e["enc"]).read_bytes() == \
        (hub_archive.archive_dir(tmp_path) / e["enc"]).read_bytes()
    p["newsletter"]["current"]["file"] = e["original"]["enc"]
    with pytest.raises(hub_publish.PublishError, match="does not hold"):
        hub_publish.build(tmp_path, p, PASS, terms=TERMS, iterations=1000, now=T1)


# =============================================================================
# the script's pieces (synthetic)
# =============================================================================

def test_parse_weeks():
    assert RA.parse_weeks("1-6") == [1, 2, 3, 4, 5, 6]
    assert RA.parse_weeks("3") == [3] and RA.parse_weeks("1,3-4") == [1, 3, 4]
    for bad in ("", "0", "6-1", "a", "1,1", "1-"):
        with pytest.raises(RA.RerenderError):
            RA.parse_weeks(bad)


def test_the_deks_file_raises_when_missing_or_malformed(tmp_path):
    with pytest.raises(RA.RerenderError, match="missing"):
        RA.load_deks(tmp_path / "none.json")
    for bad in ([], {}, {"x": "a"}, {"1": ""}, {"1": 3}):
        (tmp_path / "d.json").write_text(json.dumps(bad))
        with pytest.raises(RA.RerenderError):
            RA.load_deks(tmp_path / "d.json")
    (tmp_path / "d.json").write_text(json.dumps(APPROVED_DEKS))
    assert RA.load_deks(tmp_path / "d.json") == {int(k): v for k, v in APPROVED_DEKS.items()}


def test_each_approved_dek_is_a_dek():
    from modules import newsletter_page as npg
    for w, d in APPROVED_DEKS.items():
        assert npg.dek_problems(d, int(w)) == [], w


def test_run_refuses_a_deks_override_outside_a_dry_run_and_previews_under_output(tmp_path):
    with pytest.raises(RA.RerenderError, match="dry run"):
        RA.run(tmp_path, weeks=[1], dry_run=False, deks_path=tmp_path / "d.json")
    (tmp_path / "d.json").write_text(json.dumps(APPROVED_DEKS))
    with pytest.raises(RA.RerenderError, match="no approved dek"):
        RA.run(tmp_path, weeks=[7], dry_run=True, deks_path=tmp_path / "d.json")
    with pytest.raises(RA.RerenderError, match="never under output"):
        RA.run(tmp_path, weeks=[1], dry_run=True, deks_path=tmp_path / "d.json",
               preview_dir=tmp_path / "output" / "x")
    assert not (tmp_path / "output").exists()


def test_numbers_are_unsigned_and_without_commas():
    assert RA.numbers("Nick 1,561.80 (-235), +205 and 3-1 at 66.9%.") == {"1561.80", "235", "205", "3", "1", "66.9"}


BODY = ('<html><div class="lh-masthead">Issue 9 1999</div><main><p>He scored 1,561.80.</p>'
        '<figure data-figure="game_flow"><svg><text>7777</text></svg><figcaption>8888</figcaption></figure>'
        '<table><tr><td>1</td><td>1145.60</td></tr></table>'
        '<span class="lh-delta lh-delta--up">▲ 9.2</span>'
        '<section id="betting-lines"><div class="matchup-header">A vs B</div><table><tr><td>4444</td></tr></table>'
        '<p>Line 55.5</p></section><img src="x"><p>end 66</p></main></html>')


def test_the_body_reads_prose_and_tables_and_skips_what_is_checked_elsewhere():
    t = RA.body_text(BODY)
    assert RA.numbers(t) == {"1561.80", "1", "1145.60", "55.5", "66"}
    for gone in ("1999", "7777", "8888", "9.2", "4444"):
        assert gone not in t


def test_a_planted_number_is_caught():
    orig = "<html><p>He scored 1,561.80 and 1 then 1145.60 and Line 55.5 and end 66.</p></html>"
    assert RA.number_problems(orig, BODY) == []
    assert RA.number_problems(orig, BODY.replace("1145.60", "1154.60")) == [
        "the number 1154.60 is in the re-render's prose or tables and not in the original issue"]
    assert RA.dek_number_problems("He scored 1561.80 and 12.", orig) == [
        "the dek's number 12 is not in the original issue"]


def _bet(ml_b, avg_b, spread_b="+295.0"):
    return ('<section id="betting-lines"><div class="matchup-header">Team Uno vs Team Dos</div><table>'
            '<tr><th>Team</th><th>Spread</th><th>Total</th><th>Moneyline</th><th>Win Prob</th><th>Avg Score</th></tr>'
            '<tr><td>Team Uno</td><td>-295.0</td><td>o3020</td><td>-920</td><td>90.20%</td><td>1658.22</td></tr>'
            f'<tr><td>Team Dos</td><td>{spread_b}</td><td>u3020</td><td>{ml_b}</td><td>9.80%</td><td>{avg_b}</td></tr>'
            '</table><p>Para.</p></section>')


REPORT = {"looking_ahead": {"matchup_previews": [{"betting_line": {
    "team_name_a": "Team Uno", "team_name_b": "Team Dos", "spread_a": -295.0, "spread_b": 295.0, "over_under": 3020,
    "win_prob_a": 90.2, "win_prob_b": 9.8, "moneyline_a": -920, "moneyline_b": 920,
    "avg_score_a": 1658.2234, "avg_score_b": 1363.3632}}]}}


def test_a_betting_cell_differs_only_as_a_correction_the_report_confirms():
    probs, fixes = RA.betting_check(_bet("-183", "183"), _bet("+920", "1363.36"), REPORT)
    assert probs == [] and [(f["column"], f["original"], f["rerender"]) for f in fixes] == [
        ("Moneyline", "-183", "+920"), ("Avg Score", "183", "1363.36")]
    probs, fixes = RA.betting_check(_bet("-183", "183"), _bet("+921", "1363.36"), REPORT)
    assert len(probs) == 1 and "Moneyline" in probs[0] and len(fixes) == 1
    probs, _ = RA.betting_check(_bet("+920", "1363.36"), _bet("+920", "1363.36", "+296.0"), REPORT)
    assert len(probs) == 1 and "Spread" in probs[0]
    assert RA.betting_check(_bet("+920", "1363.36"), _bet("+920", "1363.36"), REPORT) == ([], [])


def test_a_wrong_rankings_delta_is_caught():
    from modules.data_loader import MANAGER_TO_TEAM
    m = sorted(MANAGER_TO_TEAM)[0]
    page = (f'<span class="nl-rank__name">{MANAGER_TO_TEAM[m]}</span></span></td>'
            '<td><span class="lh-delta lh-delta--up">▲ 9.2</span></td>')
    rep = {"power_rankings": [{"manager": m, "title_odds": 17.138}]}
    prev = {"power_rankings": [{"manager": m, "title_odds": 7.97}]}
    assert RA.delta_problems(page, rep, prev) == []
    bad = RA.delta_problems(page.replace("9.2", "9.1"), rep, prev)
    assert len(bad) == 1 and "▲ 9.2" in bad[0]
    steady = page.replace('lh-delta--up">▲ 9.2', 'lh-delta--flat">steady')
    assert RA.delta_problems(steady, {"power_rankings": [{"manager": m, "title_odds": 8.5}]}, prev) == []
    assert RA.delta_problems(steady, rep, None) == []           # week 1: no report before


def test_a_lost_paragraph_outside_a_dropped_block_is_caught():
    draft = ("# 1. Matchup Summaries\n\nKept para.\n\n# 8. Stats Corner\n\n**Keeper Watch**\n\nGone para one.\n\n"
             "**Waiver Pickups**\n\nKept two.\n")
    orig = "<html><p>Kept para.</p><p>Gone para one.</p><p>Kept two.</p></html>"
    new = "<html><main><p>Kept para.</p><p>Kept two.</p></main></html>"
    assert RA.paragraph_check(orig, new, draft) == ([], {"Keeper Watch": ["Gone para one."]})
    probs, _ = RA.paragraph_check(orig, new.replace("Kept two.", ""), draft)
    assert len(probs) == 1 and "Kept two." in probs[0]


def test_the_legacy_picker_takes_the_previous_issue_it_is_given():
    from modules import newsletter_page as npg
    with pytest.raises(npg.IssueError, match="previous issue is week 3"):
        npg.render_issue("# 1. Matchup Summaries\n\nx\n", {"matchup_summaries": [{}]}, week=5, legacy=True,
                         dek="A dek.", previous={"week": 3, "figures": []}, schedule={"weeks": []})


# =============================================================================
# the real weeks 1-6 (slow, read-only): rendered and checked against what shipped
# =============================================================================

REAL = ["output/hub_archive/index.json", "config/SCHEDULE.json", "assets/helmet.png"] + \
    [f"assets/WEEK{w}_DRAFT.md" for w in range(1, 7)] + [f"output/stats_report_week{w}.json" for w in range(1, 7)]

# the corrections the checks accept, pinned: weeks 1-3's originals printed Blink-183's moneyline
# and average score as "-183" and "183" (the old page's team-name handling); the report's line
# has the real numbers, and the re-render prints them
CORRECTIONS = {
    1: [("Blink-183 vs Spayed for Cade", "Moneyline", "-183", "+920"),
        ("Blink-183 vs Spayed for Cade", "Avg Score", "183", "1363.36")],
    2: [("Luka my Balls vs Blink-183", "Moneyline", "-183", "+235"),
        ("Luka my Balls vs Blink-183", "Avg Score", "183", "1596.03")],
    3: [("Big Nik Energy vs Blink-183", "Moneyline", "-183", "-230"),
        ("Big Nik Energy vs Blink-183", "Avg Score", "183", "1631.56")],
}
LINE_CHANGES = {3: [(["Hayden", "Garrett"], "Blink-183 -121.5 / -183, O/U 3140", "Blink-183 -121.5 / -230, O/U 3140")]}
DROPPED = ["Projected Finish Distribution", "Money and Exposure", "Best Performers (Total FP, This Season)",
           "Best Performers (FPPG, This Season)", "Worst Performers (Total FP, This Season)",
           "Worst Performers (FPPG, This Season)", "Top Available Free Agents", "Keeper Watch", "Free Agent Targets"]
# the original's tables the re-render doesn't have: the cut blocks' and the Stats Corner panels'
PANELS = ["Season Waiver Wire ROI"] * 4 + ["Head-to-Head Records", "Historical League Standings",
                                          "Historical Playoff Results", "Historical Luck Index"]
CUT_TABLES = ["Projected Finish Distribution", "Title and money", "Pots and the Cup", "Money and Exposure",
              "Season Waiver Wire ROI", "Season Waiver Wire ROI", "Season Waiver Wire ROI", "Season Waiver Wire ROI",
              "Keeper Watch", "Keeper Watch", "Keeper Watch", "Keeper Watch",
              "Best Performers (Total FP, This Season)", "Best Performers (FPPG, This Season)",
              "Worst Performers (Total FP, This Season)", "Worst Performers (FPPG, This Season)",
              "Top Available Free Agents", "Head-to-Head Records", "Historical League Standings",
              "Historical Playoff Results", "Historical Luck Index"]


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    """Weeks 1-6 rendered by the script's own run (a dry run into scratch),
    with every check's result; and the archive's bytes before and after."""
    out = tmp_path_factory.mktemp("nl1c_real")
    (out / "deks.json").write_text(json.dumps(APPROVED_DEKS), encoding="utf-8")
    arch = hub_archive.archive_dir(ROOT)
    before = {p.name: p.stat().st_mtime_ns for p in arch.iterdir()}
    outs = sorted(p.name for p in (ROOT / "output").iterdir())
    res = RA.run(ROOT, weeks=list(range(1, 7)), dry_run=True, deks_path=out / "deks.json",
                 preview_dir=out / "pv", echo=lambda *_a, **_k: None)
    after = {p.name: p.stat().st_mtime_ns for p in arch.iterdir()}
    return {"res": res, "dir": out / "pv", "archive": (before, after),
            "outputs": (outs, sorted(p.name for p in (ROOT / "output").iterdir()))}


@pytest.mark.slow
@needs_state(*REAL, why="the re-renders against the issues that shipped, read-only")
def test_the_dry_run_writes_nothing(real):
    before, after = real["archive"]
    assert before == after
    assert real["outputs"][0] == real["outputs"][1]
    assert real["res"]["wrote"] == []
    assert sorted(p.name for p in real["dir"].iterdir()) == [f"WEEK{w}_rerender.html" for w in range(1, 7)]


@pytest.mark.slow
@needs_state(*REAL, why="the re-renders against the issues that shipped, read-only")
@pytest.mark.parametrize("week", range(1, 7))
def test_every_check_passes_on_the_real_week(real, week):
    r = real["res"]["weeks"][week]
    assert r["problems"] == []
    assert [(f["matchup"], f["column"], f["original"], f["rerender"]) for f in r["corrections"]] == \
        CORRECTIONS.get(week, [])
    assert [(c["pair"], c["original"], c["rerender"]) for c in r["line_changes"]] == LINE_CHANGES.get(week, [])
    assert r["bytes"] < RA.MAX_BYTES
    assert r["dropped"] == (DROPPED if week < 6 else [])
    assert r["dropped_tables"] == (CUT_TABLES if week < 6 else PANELS)
    assert set(r["dropped_paragraphs"]) <= set(DROPPED) and (week == 6) == (not r["dropped_paragraphs"])


@pytest.mark.slow
@needs_state(*REAL, why="the re-renders against the issues that shipped, read-only")
def test_the_variety_rule_runs_issue_1_to_6(real):
    ws = real["res"]["weeks"]
    assert ws[1]["previous"] == "no issue before week 1"
    for w in range(2, 7):
        assert ws[w]["previous"].startswith(f"issue {w - 1} carried "), ws[w]["previous"]
        assert set(nf.previous_from_html(w - 1, (real["dir"] / f"WEEK{w - 1}_rerender.html").read_text(
            encoding="utf-8"))["figures"]) == set(ws[w - 1]["figures"])
        for p in ws[w]["picks"]:                              # a repeat runs only when extreme (>= 2.0)
            if p["id"] in ws[w - 1]["figures"]:
                assert p["strength"] >= 2.0, (w, p)
    assert "win_pct_path" not in ws[1]["figures"] + ws[2]["figures"] + ws[3]["figures"]


@pytest.mark.slow
@needs_state(*REAL, why="the re-renders against the issues that shipped, read-only")
def test_the_contracts_each_catch_a_planted_error_on_week_4(real):
    """The checks are not vacuous: a wrong number, a changed preview
    paragraph and a dropped kept paragraph in the real week 4 are each caught."""
    idx = hub_archive.load_index(ROOT)
    _rec, orig = RA.original_of(ROOT, idx, 4)
    page = (real["dir"] / "WEEK4_rerender.html").read_text(encoding="utf-8")
    report = json.loads((ROOT / "output" / "stats_report_week4.json").read_text(encoding="utf-8"))
    prev = json.loads((ROOT / "output" / "stats_report_week3.json").read_text(encoding="utf-8"))
    draft = RA._generator().strip_draft_comments((ROOT / "assets" / "WEEK4_DRAFT.md").read_text(encoding="utf-8"))
    draft = draft.replace("—", "--").replace("–", "--")
    ok = RA.check_week(4, orig, page, APPROVED_DEKS["4"], ROOT, report=report, prev_report=prev, draft_text=draft)
    assert ok["problems"] == []
    m = re.compile(r"<p[^>]*>(?:(?!</p>).)*?(\d{3,4}\.\d\d)", re.S).search(page, page.index("<main>"))
    wrong = page[:m.start(1)] + "9876.54" + page[m.end(1):]
    assert any("9876.54" in p for p in RA.check_week(4, orig, wrong, APPROVED_DEKS["4"], ROOT, report=report,
                                                     prev_report=prev, draft_text=draft)["problems"])
    sec = page.index('id="betting-lines"')
    pm = re.compile(r"<p[^>]*>").search(page, page.index("matchup-header", sec))
    changed = page[:pm.end()] + "Changed. " + page[pm.end():]
    probs = RA.check_week(4, orig, changed, APPROVED_DEKS["4"], ROOT, report=report, prev_report=prev,
                          draft_text=draft)["problems"]
    assert any("Monday-preview paragraphs" in p for p in probs)
    s1 = page.index('<section class="lh-nl-sec"')
    long_p = re.compile(r"<p[^>]*>((?:(?!</p>).){200,}?)</p>", re.S).search(page, s1)
    gone = page[:long_p.start()] + page[long_p.end():]
    probs = RA.check_week(4, orig, gone, APPROVED_DEKS["4"], ROOT, report=report, prev_report=prev,
                          draft_text=draft)["problems"]
    assert any("in no dropped block" in p for p in probs)
    assert any("not in the original" in p for p in RA.check_week(
        4, orig, page, APPROVED_DEKS["4"].replace("775.80", "775.90"), ROOT, report=report, prev_report=prev,
        draft_text=draft)["problems"])


@pytest.mark.slow
@needs_state(*REAL, why="the re-renders against the issues that shipped, read-only")
def test_a_rerender_is_the_same_bytes_every_time(real):
    from modules.data_loader import load_all_data
    page = (real["dir"] / "WEEK6_rerender.html").read_bytes()
    prev = nf.previous_from_html(5, (real["dir"] / "WEEK5_rerender.html").read_text(encoding="utf-8"))
    again, _info = RA.render_week(6, base=ROOT, dek=APPROVED_DEKS["6"], data=load_all_data(ROOT), previous=prev,
                                  echo=lambda *_a, **_k: None)
    assert again.encode("utf-8") == page


@pytest.mark.slow
@needs_state("assets/ARCHIVE_DEKS.json", why="the reviewer's deks file is Nick's approved lines, word for word")
def test_the_deks_file_is_the_approved_deks():
    assert json.loads((ROOT / "assets" / "ARCHIVE_DEKS.json").read_text(encoding="utf-8")) == APPROVED_DEKS


@pytest.mark.slow
@needs_state("output/hub_archive/index.json", why="the real archive verifies, read-only")
def test_the_real_archive_verifies():
    hub_archive.verify(ROOT)
