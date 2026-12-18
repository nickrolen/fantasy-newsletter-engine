"""MS1 (claude/HANDOFF_MS1_MATCHUP_SUMMARY_ON_PAST_WEEKS_2026-12-17.md): a
finished week's Summary shows the published issue's own matchup summary, word
for word, in the Final paragraph's place.

The issues here are made up and written by the newsletter's own renderer
(tests/ms1_issue_fixture.py). The last section reads the real published issues
when they are here: read only, counted and compared, never printed."""
import html as _html
import json
import re
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

import ms1_issue_fixture as F
import test_hub_v2 as H
from modules import hub_matchups as hm
from modules.hub_v2 import data as v2data, page, publish_check as PC, view

ROOT = Path(__file__).resolve().parent.parent
MT, DJ = ("Marcus", "Tyler"), ("Dana", "Jordan")


def read(html, pairs=(MT, DJ), teams=F.TEAMS, issue=8):
    return hm.issue_summaries(html, F.matchups(pairs), teams, issue)


def words(parts, k="p"):
    return ["".join(r[0] for r in x["runs"]) for x in parts if x["k"] == k]


# =============================================================================
# 1. reading the issue's Section 1
# =============================================================================

def test_each_matchups_paragraphs_word_for_word():
    s = read(F.issue())
    assert s["problems"] == [] and set(s["by"]) == {MT, DJ}
    for k, want in F.PARAS.items():
        assert words(s["by"][k]) == [F.plain(x) for x in want]


def test_no_stat_line_figure_score_or_other_section_comes_along():
    t = json.dumps(list(read(F.issue())["by"].values()))
    for x in ("Stat line", "figure words", "caption", "1,702", "5-3", "Glass Cannons", "Card words", "on paper"):
        assert x not in t


def test_the_pull_quote_stays_with_its_matchup_where_the_issue_puts_it():
    by = read(F.issue())["by"]
    assert [x["k"] for x in by[MT]] == ["p", "p", "pull", "p"] and words(by[MT], "pull") == [f"“{F.PULL}”"]
    assert [x["k"] for x in by[DJ]] == ["p", "p", "p"]


def test_the_emphasis_is_kept_as_runs():
    runs = [r for x in read(F.issue())["by"][MT] for r in x["runs"]]
    assert ["second", "i", ""] in runs and ["he left one start on the table all week", "b", ""] in runs


@pytest.mark.parametrize("order", [(MT, DJ), (DJ, MT), (("Tyler", "Marcus"), ("Jordan", "Dana"))])
def test_blocks_match_by_their_teams_never_by_order(order):
    s = read(F.issue(order=order))
    assert s["problems"] == [] and {k: words(v) for k, v in s["by"].items()} == \
        {k: [F.plain(x) for x in v] for k, v in F.PARAS.items()}


def test_a_team_renamed_since_the_issue_still_matches():
    now = dict(F.TEAMS, Marcus="Paper Tigers", Dana="Zone Offense")
    s = read(F.issue(), teams=now)
    assert s["problems"] == [] and set(s["by"]) == {MT, DJ}
    assert s["names"] == F.TEAMS                                # each team as that issue printed it


def test_a_team_that_took_anothers_old_name_goes_to_the_right_manager():
    now = dict(F.TEAMS, Marcus="Pick & Roll Call", Dana="Glass Cannons")
    s = read(F.issue(), teams=now)
    assert words(s["by"][MT])[0] == F.plain(F.MARCUS_TYLER[0]) and words(s["by"][DJ])[0] == F.DANA_JORDAN[0]


def test_a_block_with_no_score_card_matches_by_its_header():
    # the renderer's plain header carries the scores ("A 1702.00 -- B 1544.00"), not a "v": not readable, so named
    s = read(F.issue(carded=False))
    assert s["by"] == {} and len(s["problems"]) >= 2
    h = re.sub(r'<div class="nl-score".*?</div></div>', "", F.issue(), flags=re.S)        # a label and no card
    assert set(read(h)["by"]) == {MT, DJ}


def test_a_week_the_issue_does_not_cover_is_named_not_guessed():
    s = read(F.issue(), pairs=(("Marcus", "Dana"), ("Tyler", "Jordan")))
    assert s["by"] == {}
    assert sum("matches no matchup" in x for x in s["problems"]) == 2 and sum("no block" in x for x in s["problems"]) == 2


def test_two_blocks_for_one_matchup_show_neither():
    s = read(F.issue(order=(MT, MT, DJ)))
    assert set(s["by"]) == {DJ} and any("Marcus vs Tyler: two blocks" in x for x in s["problems"])


def test_a_list_in_a_block_leaves_that_block_out_whole_and_says_so():
    s = read(F.issue(extra="- one\n- two"))                     # lands in the last block, Dana v Jordan's
    assert set(s["by"]) == {MT} and any("Dana vs Jordan" in x and "outside its paragraphs" in x for x in s["problems"])


def test_an_issue_without_the_section_raises():
    with pytest.raises(hm.SummaryError, match="no matchup-summaries"):
        read(F.issue(section=False))


def test_a_lore_tag_and_a_comment_never_come_along():
    h = F.issue().replace("the slow way,", "the slow way,<!-- lore: secret --> ")
    by = read(h)["by"]
    assert set(by) == {MT, DJ} and "secret" not in json.dumps(list(by.values()))


# =============================================================================
# 2. only a published issue
# =============================================================================

def _world(tmp_path, weeks=(6, 7, 8), **kw):
    """A folder whose archive holds made-up issues for `weeks` (as files, no
    index), and the hub's own list of them."""
    d = tmp_path / "output" / "hub_archive"
    d.mkdir(parents=True)
    listed = []
    for w in weeks:
        (d / f"week{w:02d}-{w}{w}{w}.html").write_text(F.issue(w, **kw), encoding="utf-8")
        listed.append({"week": str(w), "label": f"Week {w}", "file": f"week{w:02d}-{w}{w}{w}.enc", "size": "1 KB"})
    listed.reverse()
    return {"current": listed[0] if listed else None, "archive": listed[1:]}


def test_a_draft_or_an_unlisted_issue_is_never_read(tmp_path):
    nl = _world(tmp_path, weeks=(7,))
    (tmp_path / "output" / "hub_archive" / "week08-999.html").write_text(F.issue(8), encoding="utf-8")
    (tmp_path / "output" / "WEEK8_NEWSLETTER.html").write_text(F.issue(8), encoding="utf-8")
    assert hm.past_summary(tmp_path, nl, 8, F.matchups(), F.TEAMS) is None
    assert hm.past_summary(tmp_path, nl, 7, F.matchups(), F.TEAMS)["file"] == "week07-777.enc"


def test_a_listed_issue_whose_page_is_gone_raises(tmp_path):
    nl = _world(tmp_path, weeks=(8,))
    (tmp_path / "output" / "hub_archive" / "week08-888.html").rename(tmp_path / "x.html")
    with pytest.raises(hm.SummaryError, match="missing"):
        hm.past_summary(tmp_path, nl, 8, F.matchups(), F.TEAMS)


def test_the_archives_index_is_never_opened(monkeypatch, tmp_path):
    from modules import hub_archive
    monkeypatch.setattr(hub_archive, "load_index", lambda *a, **k: pytest.fail("the index was read"))
    nl = _world(tmp_path)
    hm.past_summary(tmp_path, nl, 8, F.matchups(), F.TEAMS)
    assert hm.past_preview(tmp_path, nl, 8, F.matchups(), F.TEAMS)["state"] == "issue"


def test_an_earlier_weeks_preview_is_the_issue_before_it_by_that_issues_names(tmp_path):
    nl = _world(tmp_path)
    pv = hm.past_preview(tmp_path, nl, 8, F.matchups(), dict(F.TEAMS, Marcus="Paper Tigers"))
    assert pv["by"][MT] == {"paragraphs": ["Marcus and Tyler look even on paper."],
                            "line": "Glass Cannons -20.5 / -140, O/U 3100"}
    assert hm.past_preview(tmp_path, nl, 1, F.matchups(), F.TEAMS)["state"] == "none"
    assert hm.past_preview(tmp_path, {"current": None, "archive": []}, 8, F.matchups(), F.TEAMS)["state"] == "waiting"


# =============================================================================
# 3. the Summary of last week and of the week picker's weeks (data.summary_soft)
# =============================================================================

D7 = date(2026, 11, 16)
SCORE = {"Marcus": 1702.0, "Tyler": 1544.0, "Dana": 1480.0, "Jordan": 1512.0}


def _flow(data, w, end_plus):
    last = (end_plus - timedelta(days=1)).isoformat()
    return {"total": dict(SCORE), "banked": {m: {last: 200.0} for m in SCORE},
            "top": {m: {last: {"player": f"{m} Guard", "points": 50.0}} for m in SCORE}}


def _soft(monkeypatch, tmp_path, issues=(6, 7, 8), **kw):
    """summary_soft over a made-up week 9: last week 8, the picker's 7 and 6."""
    import modules.week_state as ws
    nl = _world(tmp_path, weeks=issues, **kw)
    monkeypatch.setattr(ws, "week_entry", lambda data, w: {
        "week": w, "matchups": F.matchups(), "end_date": (D7 + timedelta(days=7 * (w - 7) + 6)).isoformat()})
    monkeypatch.setattr(hm, "week_flow", _flow)
    chip = {"t": "Marcus +158", "m": "Marcus", "dir": ""}
    fin = {"kind": "final", "eyebrow": "Final · Sun Nov 29", "chips": [chip], "texts": ["Marcus finished 158.0 ahead."]}
    pre = {"kind": "preview", "eyebrow": "Monday’s preview", "chips": [], "texts": ["A close one on paper."]}
    card = lambda a, b: {"a": a, "b": b, "won": "a" if SCORE[a] > SCORE[b] else "b",
                         "margin": "Marcus +158" if a == "Marcus" else "Jordan +32"}
    p = {"newsletter": nl, "v2": {
        "last": {"week": 8, "cards": [dict(card(a, b), timeline=[dict(fin), dict(pre)]) for a, b in F.PARAS]},
        "box": {"past": {str(w): {"cards": [card(a, b) for a, b in F.PARAS]} for w in (6, 7)}}}}
    said = []
    notes = v2data.summary_soft(tmp_path, p, {"data": NS(), "team_of": F.TEAMS}, echo=said.append)
    return p, notes, said


def test_last_week_swaps_only_the_final_paragraph(monkeypatch, tmp_path):
    p, notes, _ = _soft(monkeypatch, tmp_path)
    assert notes == []
    c = p["v2"]["last"]["cards"][0]
    it, pre = c["timeline"]
    assert (it["kind"], it["eyebrow"]) == ("issue", "Matchup summary · Issue 8")
    assert words(it["parts"]) == [F.plain(x) for x in F.MARCUS_TYLER]
    assert it["chips"] == [{"t": "Marcus +158", "m": "Marcus", "dir": ""}]
    assert it["issue"] == {"week": "8", "file": "week08-888.enc", "text": "From issue 8"}
    assert pre == {"kind": "preview", "eyebrow": "Monday’s preview", "chips": [], "texts": ["A close one on paper."]}


def test_the_pickers_weeks_get_a_summary_each_from_their_own_issue(monkeypatch, tmp_path):
    p, notes, _ = _soft(monkeypatch, tmp_path)
    for w in ("6", "7"):
        for c, k in zip(p["v2"]["box"]["past"][w]["cards"], F.PARAS):
            kinds = [x["kind"] for x in c["timeline"]]
            # week 6's preview was issue 5's: not published here, so no line promises one
            assert kinds == (["issue", "preview"] if w == "7" else ["issue"])
            it = c["timeline"][0]
            assert it["eyebrow"] == f"Matchup summary · Issue {w}" and it["issue"]["file"].startswith(f"week0{w}-")
            assert words(it["parts"]) == [F.plain(x) for x in F.PARAS[k]]
            assert it["chips"] == [{"t": c["margin"], "m": c["margin"].split(" ")[0], "dir": ""}]


def test_an_issue_not_published_yet_leaves_the_final_paragraph(monkeypatch, tmp_path):
    p, notes, _ = _soft(monkeypatch, tmp_path, issues=(6,))
    assert notes == []                                          # nothing is wrong: it just isn't out yet
    assert [x["kind"] for x in p["v2"]["last"]["cards"][0]["timeline"]] == ["final", "preview"]
    assert p["v2"]["last"]["cards"][0]["timeline"][0]["texts"] == ["Marcus finished 158.0 ahead."]
    tl = p["v2"]["box"]["past"]["7"]["cards"][0]["timeline"]
    assert [x["kind"] for x in tl] == ["final", "preview"] and tl[0]["eyebrow"] == "Final · Sun Nov 22"
    assert "1,702.0" in tl[0]["texts"][0] and "158.0" in tl[0]["texts"][0] and tl[0]["chips"][0]["t"] == "Marcus +158.0"


def test_what_cannot_be_shown_keeps_the_final_and_the_run_says_why(monkeypatch, tmp_path):
    p, notes, said = _soft(monkeypatch, tmp_path, extra="- one\n- two")        # every issue's Dana v Jordan
    for cards in (p["v2"]["last"]["cards"], p["v2"]["box"]["past"]["7"]["cards"]):
        assert [c["timeline"][0]["kind"] for c in cards] == ["issue", "final"]
    assert len(notes) == 3 == len(said) and all("Dana vs Jordan" in n for n in notes)
    out = v2data.soft_notes({"v2": p["v2"]})
    assert sum("matchup summary isn't shown" in x for x in out) == 3


def test_a_broken_week_never_stops_the_others(monkeypatch, tmp_path):
    p, notes, _ = _soft(monkeypatch, tmp_path)
    (tmp_path / "output" / "hub_archive" / "week07-777.html").rename(tmp_path / "gone.html")
    for blk in p["v2"]["box"]["past"].values():
        for c in blk["cards"]:
            c.pop("timeline")
    notes = v2data.summary_soft(tmp_path, p, {"data": NS(), "team_of": F.TEAMS}, echo=lambda *_: None)
    assert len(notes) == 1 and notes[0].startswith("Week 7: ") and "missing" in notes[0]
    past = p["v2"]["box"]["past"]
    assert past["7"]["cards"][0]["timeline"][0]["kind"] == "final"
    assert past["6"]["cards"][0]["timeline"][0]["kind"] == "issue"


def test_this_week_and_the_upcoming_weeks_are_not_touched(monkeypatch, tmp_path):
    import copy
    q = H.synth_payload()
    before = copy.deepcopy((q["v2"]["matchups"], q["v2"]["box"].get("future"), q["v2"]["next_week"]))
    import modules.week_state as ws
    monkeypatch.setattr(ws, "week_entry", lambda data, w: {"week": w, "matchups": F.matchups(), "end_date": "2026-11-22"})
    monkeypatch.setattr(hm, "week_flow", _flow)
    v2data.summary_soft(tmp_path, q, {"data": NS(), "team_of": F.TEAMS}, echo=lambda *_: None)
    assert before == (q["v2"]["matchups"], q["v2"]["box"].get("future"), q["v2"]["next_week"])


def test_one_final_paragraph_builder():
    src = (ROOT / "modules" / "hub_matchups.py").read_text(encoding="utf-8")
    assert src.count('"head": "Final"') == 1 and src.count("def preview_paras(") == 1


# =============================================================================
# 4. the page
# =============================================================================

def _screen(h, route):
    i = h.index(f'data-route="{route}"')
    j = h.find('class="v2-screen"', i)
    return h[i:j if j > 0 else len(h)]


def _pane(scr, k):
    return re.search(rf'<div class="v2-pane" data-pane-of="{k}"( hidden)?>(.*?)(?=<div class="v2-pane"|</div></section>$|\Z)',
                     scr, re.S)


def _text(h):
    return " ".join(_html.unescape(re.sub(r"<[^>]+>", "", h)).split())


@pytest.fixture(scope="module")
def html():
    return H.render()


def test_last_weeks_summary_reads_chart_summary_preview_closing_line(html):
    scr = _screen(html, "matchups/w8-0")
    pane = _pane(scr, "summary").group(2)
    order = ["night by night", "Matchup summary · Issue 8", "From issue 8", "Monday&#x27;s preview|Monday’s preview",
             "The closing line"]
    at = [re.search(x, pane).start() for x in order]
    assert at == sorted(at)
    assert "are done." not in pane                              # the Final paragraph it replaces
    for x in F.MARCUS_TYLER:
        assert F.plain(x) in _text(pane)
    assert pane.count('<blockquote class="lh-pull">') == 1 and "<em>second</em>" in pane
    assert re.search(r"<strong>he left one start", pane)


def test_the_words_are_escaped_and_bring_no_markup_of_their_own(html):
    pane = _pane(_screen(html, "matchups/w8-1"), "summary").group(2)
    assert "&quot;fine&quot; &lt;- the polite word" in pane
    evil = [["<script>x</script> <img src=x onerror=y>", "b", ""], ["go", "", 'https://a.example/"onclick="z']]
    h = page._runs(evil, None)
    assert "<script" not in h and "<img" not in h and 'onclick="z' not in h
    s = hm.issue_summaries(F.issue().replace("the slow way", '<a href="javascript:x()">the slow way</a>'),
                           F.matchups(), F.TEAMS, 8)
    assert all(r[2] == "" for x in s["by"][DJ] for r in x["runs"])


def test_the_link_opens_the_issue_frame_in_the_preview_and_when_published(html):
    btn = re.search(r'<button type="button" class="lh-link v2-from" ([\w-]+)="([^"]+)">From issue 8 &rsaquo;</button>', html)
    assert btn.group(1) == "data-href" and btn.group(2).endswith(".html")
    pub = view.build(H.synth_payload(), mode="publish", now=H.GEN)
    it = pub["last"]["cards"][0]["timeline"][0]
    assert it["issue"]["attr"] == ("data-issue", pub["issue"]["attr"][1])


def test_an_earlier_weeks_page_opens_on_its_summary(html):
    tid = re.search(r"data-mw=\"7\"[^>]*data-part='&quot;(v2-bx-t\d+)&quot;'", html).group(1)
    part = re.search(rf'<template id="{tid}">(.*?)</template>', html, re.S).group(1)
    for mid in ("w7-0", "w7-1"):
        scr = _screen(part, f"matchups/{mid}")
        seg = re.search(r'data-seg="pastmu">(.*?)</div>', scr).group(1)
        assert re.findall(r'data-pane="(\w+)"', seg) == ["summary", "win", "flow", "lines", "box"]
        assert _pane(scr, "summary").group(1) is None and _pane(scr, "win").group(1) == " hidden"
        assert scr.count('data-bx-go="') == 7                   # its night chart
        assert "finished 49.0 ahead of" in scr and "Matchup summary" not in scr      # week 7's issue: not published


def test_the_publish_check_reads_the_links_in_the_pickers_parts():
    src = Path(PC.__file__).read_text(encoding="utf-8")
    assert "for h in [page, *shown.values()] for x in re.findall(r'data-issue=" in src


# =============================================================================
# 5. the real published issues (read only, never printed)
# =============================================================================

def _real():
    st = ROOT / "output" / "hub_state.json"
    if not st.is_file() or not (ROOT / "output" / "hub_archive").is_dir():
        pytest.skip("no league state here")
    p = json.loads(st.read_text(encoding="utf-8"))
    weeks = {int(w["week"]): w for w in json.loads((ROOT / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))["weeks"]}
    return p["newsletter"], weeks, [w for w in range(1, int(p["week"])) if hm.published_issue(p["newsletter"], w)]


def test_every_published_issue_gives_each_matchup_its_own_words():
    from modules.data_loader import MANAGER_TO_TEAM
    nl, sched, have = _real()
    assert have, "no finished week has a published issue"
    for w in have:
        mus = sched[w]["matchups"]
        s = hm.past_summary(ROOT, nl, w, mus, dict(MANAGER_TO_TEAM))
        assert len(s["by"]) == len(mus) and s["problems"] == [], f"week {w}"
        raw = hm._issue_html(ROOT, hm.published_issue(nl, w)).read_text(encoding="utf-8")
        sec = re.search(r'<section[^>]*id="matchup-summaries".*?</section>', raw, re.S).group(0)
        want = [_text(x) for x in re.findall(r'<(?:p class="lh-prose"|blockquote class="lh-pull")>(.*?)</(?:p|blockquote)>',
                                             sec, re.S)]
        got = ["".join(r[0] for r in x["runs"]) for v in s["by"].values() for x in v]
        assert (sorted(got) == sorted(want)) is True, f"week {w}: a paragraph differs or is missing"
