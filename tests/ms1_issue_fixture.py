"""MS1: a made-up issue for the made-up league (Marcus, Tyler, Dana, Jordan),
its Section 1 written by the newsletter's OWN renderer (newsletter_page.
sec_matchups), so the reader (hub_matchups.issue_summaries) is always tested on
the markup the issues really carry. No real name anywhere.

issue(week, order=..., teams=..., pull=..., extra=...) -> the page's HTML
MARCUS_TYLER, DANA_JORDAN: each matchup's paragraphs, as drafted."""
from __future__ import annotations

import html as _html
from contextlib import contextmanager

MGRS = ["Marcus", "Tyler", "Dana", "Jordan"]
TEAMS = {"Marcus": "Glass Cannons", "Tyler": "Zone Defense", "Dana": "Pick & Roll Call", "Jordan": "Fast Break Bros"}
SLOT = {"Marcus": "blue", "Tyler": "orange", "Dana": "teal", "Jordan": "plum"}
MONO = {"Marcus": "GC", "Tyler": "ZD", "Dana": "PR", "Jordan": "FB"}
PULL = "The bench was the story, and nobody was sitting on it."
MARCUS_TYLER = [
    "Marcus led on six of the seven nights and never let Tyler closer than 40 after Wednesday. "
    "It was the kind of week where the *second* unit did the talking.",
    f"{PULL} Marcus started 41 of a possible 42, and his three smallest nights still beat Tyler's average.",
    "Tyler can point at two missed games from his center and a cold Friday. He can't point at much else: "
    "**he left one start on the table all week**, and it wasn't worth 158.0 points."]
DANA_JORDAN = [
    "Jordan beat Dana the slow way, by a few points a night, with no single night worth more than 10.",
    "Dana had the lead once, after Tuesday, and gave it back by breakfast. Her guards were fine. "
    "Her forwards were \"fine\" <- the polite word for it.",
    "It was the closest week either of them has had since opening night."]
PARAS = {("Marcus", "Tyler"): MARCUS_TYLER, ("Dana", "Jordan"): DANA_JORDAN}
SCORES = {"Marcus": 1702.0, "Tyler": 1544.0, "Dana": 1480.0, "Jordan": 1512.0}
FIGURE = ('<figure class="nl-fig" data-figure="daily_margins"><svg viewBox="0 0 10 10"><text>Day 1 figure words</text>'
          '</svg><figcaption>Figure caption words</figcaption></figure>')


@contextmanager
def _team_names(names):
    from modules import newsletter_md as md
    keep = set(md._TEAM_NAMES)
    md._TEAM_NAMES.clear()
    md._TEAM_NAMES.update(names)
    try:
        yield
    finally:
        md._TEAM_NAMES.clear()
        md._TEAM_NAMES.update(keep)


def _ctx(teams, carded):
    """newsletter_page.Ctx's fields for the made-up league (its __init__ reads
    the real league's config)."""
    from modules import newsletter_page as npg
    cx = npg.Ctx.__new__(npg.Ctx)
    cx.report, cx.week, cx.team, cx.slot, cx.mono = {}, 8, dict(teams), SLOT, MONO
    cx.mgr_of = {t.lower(): m for m, t in teams.items()}
    cx.record = {m: "5-3" for m in MGRS}
    cx.picks = [{"section": 1, "matchup": ["Marcus", "Tyler"], "id": "daily_margins"}]
    cx.mus = [{"a": a, "b": b, "score_a": SCORES[a], "score_b": SCORES[b],
               "winner": a if SCORES[a] > SCORES[b] else b} for a, b in PARAS] if carded else []
    cx.figure = lambda p: FIGURE if p else ""
    return cx


def draft(order=(("Marcus", "Tyler"), ("Dana", "Jordan")), teams=TEAMS, pull=True, extra=""):
    o = []
    for a, b in order:
        k = (a, b) if (a, b) in PARAS else (b, a)
        o += [f"**{teams[a]} {SCORES[a]:.2f} -- {teams[b]} {SCORES[b]:.2f}**", "",
              "*Stat line words: 12 games missed*", "", PARAS[k][0], "", PARAS[k][1], ""]
        if pull and k == ("Marcus", "Tyler"):
            o += [f"**Pull quote:** {PULL}", ""]
        o += [PARAS[k][2], ""]
    return "\n".join(o + ([extra] if extra else []))


def issue(week=8, *, order=(("Marcus", "Tyler"), ("Dana", "Jordan")), teams=TEAMS, pull=True, extra="",
          carded=True, section=True, next_pairs=(("Marcus", "Tyler"), ("Dana", "Jordan"))) -> str:
    from modules import newsletter_page as npg
    with _team_names(teams.values()):
        s1 = npg.sec_matchups(draft(order, teams, pull, extra), "Matchup Summaries", _ctx(teams, carded))
    e = lambda x: _html.escape(x, quote=True)
    lines = "".join(
        f'<div class="matchup-header">{e(teams[a])} vs {e(teams[b])}</div><table><tr><th>Team</th><th>Spread</th>'
        f'<th>Total</th><th>Moneyline</th></tr><tr><td>{e(teams[a])}</td><td>-20.5</td><td>o3100</td><td>-140</td></tr>'
        f'<tr><td>{e(teams[b])}</td><td>+20.5</td><td>u3100</td><td>+120</td></tr></table>'
        f'<p class="lh-prose">{a} and {b} look even on paper.</p>' for a, b in next_pairs)
    sec = (f'<section class="lh-nl-sec" id="matchup-summaries"><div class="lh-nl-sec__head"><span class="lh-nl-sec__num">'
           f'1</span><h2 class="lh-nl-sec__title">Matchup Summaries</h2></div>{s1}</section>' if section else "")
    return (f'<!DOCTYPE html><html><body><main>{sec}<section class="lh-nl-sec" id="report-cards"><p class="lh-prose">'
            f'Card words.</p></section><section class="lh-nl-sec" id="betting-lines">{lines}</section></main></body></html>')


def matchups(pairs=(("Marcus", "Tyler"), ("Dana", "Jordan"))) -> list:
    return [{"manager_a": a, "manager_b": b} for a, b in pairs]


def plain(paragraph: str) -> str:
    """A drafted paragraph as a reader sees it (no markdown markers)."""
    return paragraph.replace("*", "")
