"""
newsletter_page.py -- the weekly issue in the hub's design (NL1,
claude/HANDOFF_NL1_NEWSLETTER_REDESIGN_2026-12-07.md s.2; the mock Nick
approved, v4: https://claude.ai/artifact/YNgoq3xNffHm13rsaB6EVN).

    render_issue(draft_text, report, *, week, legacy, dek) -> html

THE PAGE, top to bottom: a dark masthead (the helmet, "CHS Alumni Weekly
Newsletter", the mirrored helmet; the kicker "Issue N . Mon Dec 14"; the dek;
a chip per section), the week at a glance (three tiles from the report), the
ten sections in one reading column, a one-line footer. No headline (Nick,
12-07: "Drop the headline, keep the dek"), no podium, no Stats Corner panels,
no script: every figure is server-side inline SVG (modules/nl_svg).

THE DESIGN SYSTEM is the hub's own, read where the hub reads it
(modules/hub_v2/tokens.css: design/league-hub/tokens.json, the embedded
woff2 subsets, components/bundle.css), never a second copy, plus this page's
layout CSS (PAGE_CSS). No font request: the issue renders offline and inside
the hub's issue frame.

THE CONTRACTS the old page kept, kept (s.5):
  - Betting Lines: <section id="betting-lines">, each matchup's <div
    class="matchup-header">A vs B</div>, the same table cells (newsletter_md.
    build_betting_table_from_data), its paragraphs as <p>, the "On the hub:"
    line a <div>: modules/hub_matchups.newsletter_blocks reads it.
  - Every table the table check reconciled is a real <table> with the same
    header cells and the same heading before it (published_tables._heading_
    before): Power Rankings (the rank rows ARE that table), Top/Worst
    Performances and Waiver Pickups (an <h4> caption each), and the games
    grid in an issue that picked it (next_week_games).
  - Every section heading and every drafted paragraph is text on the page
    (gm_pack.issue_lines); an SVG adds only its caption.

THE FIGURES are the report's picks (report["figures"]["picks"], Step 6): a
matchup's after its first paragraph, a section's after its first paragraph
(Power Rankings: after the paragraphs; Stats Corner: after its tables). The
games grid is one of them since NL1B (next_week_games), not a fixture. A legacy
re-render (NL1c) of a report with no figures block runs the picker on what
that week has.
"""

from __future__ import annotations

import html as _html
import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from . import newsletter_shape as _shape
from . import newsletter_md as md
from . import nl_figures as nf
from . import nl_svg

DOT = "·"
SHORT = {1: "Matchups", 2: "Report cards", 3: "Lines", 4: "Player of the Week", 5: "Fun facts",
         6: "What if?", 7: "Rankings", 8: "Stats corner", 9: "Around the NBA", 10: "Rumor mill"}
SECTION_RE = re.compile(r'^#{1,3}\s*\*?\*?(\d+)\.\s+([^*\n]+)\*?\*?\s*$', re.M)
DEK_RE = re.compile(r"^[ \t]*\*\*Dek:\*\*[ \t]*(.+?)[ \t]*$", re.M)
PULL_RE = re.compile(r"^[ \t]*\*\*Pull quote:\*\*[ \t]*(.+?)[ \t]*$", re.M)
BOLD_LINE = re.compile(r"^\*\*[^*]+\*\*:?$")
CUT_HEAD = re.compile(r"^\*\*\s*(" + "|".join(re.escape(h) for h in _shape.CUT_DRAFT_HEADINGS)
                      + r")\b[^*]*\*\*:?\s*$", re.I)
DEK_MAX_WORDS = 30


class IssueError(ValueError):
    """A draft or report the page can't render as asked."""


def _e(s) -> str:
    return _html.escape(str(s), quote=True)


# =============================================================================
# the draft: dek, pull quote, sections
# =============================================================================

def dek_of(draft_text: str) -> Optional[str]:
    """The draft's `**Dek:** <one sentence>` line, before Section 1, or None."""
    first = SECTION_RE.search(draft_text)
    head = draft_text[:first.start()] if first else draft_text
    found = DEK_RE.findall(head)
    return found[0].strip() if found else None


def dek_problems(dek: Optional[str], week: Optional[int], *, required_from: int = 7) -> List[str]:
    """Why a dek can't run (s.3): missing from week 7 on, over 30 words, more
    than one sentence, a lore tag. [] when it's fine."""
    out = []
    if not dek:
        if week is not None and int(week) >= required_from:
            out.append(f"the draft has no dek: from issue {required_from} on a line "
                       "`**Dek:** <one sentence>` goes directly under the title lines "
                       "(templates/newsletter_template.md, 'Dek')")
        return out
    if re.search(r"<!--\s*lore\s*:", dek, re.I) or "<!--" in dek:
        out.append("the dek carries a lore tag (or an HTML comment): the dek is plain, no lore")
    words = len(re.findall(r"\S+", md.strip_markdown_formatting(dek).replace("<strong>", "")
                           .replace("</strong>", "").replace("<em>", "").replace("</em>", "")))
    if words > DEK_MAX_WORDS:
        out.append(f"the dek is {words} words: at most {DEK_MAX_WORDS}")
    plain = re.sub(r"<!--[\s\S]*?-->", "", dek).strip()
    sentences = [s for s in re.split(r"(?<=[.!?])\s+(?=[\"'“(]?[A-Z0-9])", plain) if s.strip()]
    if len(sentences) != 1 or not re.search(r"[.!?][\"'”)]?$", plain):
        out.append("the dek must be one sentence, ending in a full stop")
    return out


def strip_dek(draft_text: str) -> str:
    first = SECTION_RE.search(draft_text)
    if not first:
        return DEK_RE.sub("", draft_text)
    return DEK_RE.sub("", draft_text[:first.start()]) + draft_text[first.start():]


def sections_of(draft_text: str) -> List[tuple]:
    """[(number, heading, content)] in the draft's order (parse_newsletter's
    rule, with the number kept)."""
    ms = list(SECTION_RE.finditer(draft_text))
    out = []
    for i, m in enumerate(ms):
        heading = m.group(2).strip().replace("**", "")
        end = ms[i + 1].start() if i + 1 < len(ms) else len(draft_text)
        content = draft_text[m.end():end].strip()
        first, _, rest = content.partition("\n")
        if first.replace("**", "").strip().lower() == heading.lower():
            content = rest.strip()
        out.append((int(m.group(1)), heading, content))
    return out


def _norm(s: str) -> str:
    s = re.sub(r"<!--[\s\S]*?-->", "", s)
    s = s.replace("**", "").replace("*", "")
    s = s.replace("—", "--").replace("–", "--")
    s = s.strip().strip("\"'“”‘’").strip()
    return " ".join(s.split())


def pull_quote_problems(draft_text: str, allowed: Optional[bool]) -> List[str]:
    """Why the draft's pull quote can't run (s.3): more than one, outside
    Section 1, not verbatim in a Section 1 paragraph of the same matchup, or
    not allowed this week (the previous issue had one). [] when fine or none."""
    found = list(PULL_RE.finditer(draft_text))
    if not found:
        return []
    out = []
    if len(found) > 1:
        out.append(f"the draft has {len(found)} pull quotes: at most one per issue")
    if allowed is None:
        out.append("the stats report says nothing about pull quotes (built before NL1): rebuild it with Step 6")
    elif allowed is False:
        out.append("a pull quote is not allowed this week: the previous issue had one (the report's "
                   "pull_quote_allowed)")
    secs = {n: (h, c) for n, h, c in sections_of(draft_text)}
    s1 = secs.get(1, ("", ""))[1]
    for m in found:
        q = _norm(m.group(1))
        if m.group(0).strip() not in s1:
            out.append(f"the pull quote \"{q[:60]}\" sits outside Section 1")
            continue
        blocks = matchup_blocks(s1)
        home = [b for b in blocks if m.group(0).strip() in b["raw"]]
        paras = [_norm(p) for b in home for p in b["paragraphs"]]
        if not any(q and q in p for p in paras):
            out.append(f"the pull quote \"{q[:60]}\" is not word for word in a paragraph of its matchup")
    return out


def matchup_blocks(s1: str) -> list:
    """Section 1 split at its scoreboard lines: [{"header", "lines", "raw",
    "paragraphs"}]; text before the first scoreboard line is header None."""
    blocks = [{"header": None, "lines": []}]
    for ln in s1.split("\n"):
        h = md.scoreboard_header(ln.strip()) if ln.strip() else None
        if h:
            blocks.append({"header": h, "lines": []})
        else:
            blocks[-1]["lines"].append(ln)
    out = []
    for b in blocks:
        if b["header"] is None and not "".join(b["lines"]).strip():
            continue
        b["raw"] = "\n".join(b["lines"])
        b["groups"] = _groups(b["lines"])
        b["paragraphs"] = [" ".join(g) for g in b["groups"] if _kind(g) == "p"]
        out.append(b)
    return out


def _groups(lines: list) -> list:
    gs, cur = [], []
    for ln in lines:
        s = ln.strip()
        if not s or s == "---" or s.startswith("---"):
            if cur:
                gs.append(cur)
                cur = []
            continue
        cur.append(s)
    if cur:
        gs.append(cur)
    return gs


def _is_stat(s: str) -> bool:
    """An italic stat line (*...*), not a bold one."""
    return len(s) > 2 and s.startswith("*") and s.endswith("*") and not s.startswith("**")


def _kind(g: list) -> str:
    if len(g) == 1 and PULL_RE.match(g[0]):
        return "pull"
    if all(_is_stat(x) for x in g):
        return "stat"
    if any(x.startswith(("|", "- ", "-> ")) for x in g) or all(BOLD_LINE.match(x) for x in g):
        return "other"
    return "p"


def drop_cut_blocks(content: str) -> tuple:
    """(content without the 4d cut blocks, [their headings]): legacy re-renders
    (NL1c; Nick, 12-07: "drop those sections from the re-renders too, since the
    hub covers them now"). A block runs from its bold heading to the next bold
    heading line or the section's end."""
    kept, blocks = cut_blocks(content)
    return kept, [h for h, _body in blocks]


def cut_blocks(content: str) -> tuple:
    """(content without the 4d cut blocks, [(heading, the block's text)]):
    drop_cut_blocks' one reading, with each dropped block's text kept (NL1c
    checks that every paragraph a re-render lacks came from one)."""
    out, blocks, skip = [], [], False
    for ln in content.split("\n"):
        s = ln.strip()
        m = CUT_HEAD.match(s)
        if m:
            skip = True
            blocks.append([s.strip("*: ").strip(), []])
            continue
        if skip and BOLD_LINE.match(s):
            skip = False
        if skip:
            blocks[-1][1].append(ln)
        else:
            out.append(ln)
    return "\n".join(out), [(h, "\n".join(ls)) for h, ls in blocks]


# =============================================================================
# the context: teams, colours, the report's pieces
# =============================================================================

class Ctx:
    def __init__(self, report: Optional[dict], week: Optional[int]):
        from .data_loader import MANAGER_TO_TEAM, MANAGERS
        from .hub_v2.data import team_slots, monograms
        self.report = report or {}
        self.week = week
        self.team = nf.team_of(self.report) if report else dict(MANAGER_TO_TEAM)
        self.slot = team_slots()
        self.mono = monograms({m: self.team[m] for m in MANAGERS})
        self.mgr_of = {t.lower(): m for m, t in self.team.items()}
        for m, t in MANAGER_TO_TEAM.items():
            self.mgr_of.setdefault(t.lower(), m)
        self.record = {r["manager"]: r["record"] for r in self.report.get("current_standings") or []}
        self.mus = nf.matchups(self.report) if self.report.get("matchup_summaries") else []
        self.picks = list(((self.report.get("figures") or {}).get("picks") or []))

    def mgr(self, team_name: str) -> Optional[str]:
        return self.mgr_of.get(str(team_name).strip().lower())

    def tcls(self, m: Optional[str]) -> str:
        return f"lh-t-{self.slot[m]}" if m in self.slot else ""

    def mono_span(self, m: str, size: int = 28) -> str:
        return (f'<span class="lh-mono nl-mono" style="--s:{size}px" data-mono="{_e(self.mono.get(m, "?"))}" '
                'aria-hidden="true"></span>')

    def pick_for(self, section: int, pair=None):
        for p in self.picks:
            if p["section"] != section:
                continue
            if pair is None and not p.get("matchup"):
                return p
            if pair is not None and p.get("matchup") and set(p["matchup"]) == set(pair):
                return p
        return None

    def figure(self, p) -> str:
        return nl_svg.figure(p, self.slot, self.mono, self.team) if p else ""


def _fix_tables(h: str) -> str:
    """parse_section's tables in the hub's table style; nothing else changes."""
    h = h.replace('<table>', '<table class="lh-table">')
    return h.replace('<div class="table-wrapper">', '<div class="table-wrapper nl-scroll">')


def _prose(parts: list) -> list:
    return [_fix_tables(p.replace("<p>", '<p class="lh-prose">', 1) if p.startswith("<p>") else p)
            for p in parts]


def _after_first(parts: list, fig: str) -> list:
    if not fig:
        return parts
    for i, p in enumerate(parts):
        if p.startswith(("<p", "<ul")):
            return parts[:i + 1] + [fig] + parts[i + 1:]
    return parts + [fig]


def generic(content: str, name: str, fig: str = "") -> str:
    return "\n".join(_after_first(_prose(md.parse_section_parts(content, name)), fig))


# =============================================================================
# the sections
# =============================================================================

def sec_matchups(content: str, name: str, cx: Ctx) -> str:
    out = []
    for b in matchup_blocks(content):
        if b["header"] is None:
            out.append(generic(b["raw"], name))
            continue
        mu, pair = _match(cx, b["header"])
        if mu is not None:
            out.append(_score_card(cx, b["header"], mu))
        else:
            out.append(f'<div class="matchup-header">{_e(b["header"])}</div>')
        fig = cx.figure(cx.pick_for(1, pair)) if pair else ""
        placed = False
        for g in b["groups"]:
            k = _kind(g)
            if k == "stat":
                out.extend(f'<p class="nl-stat">{md.strip_markdown_formatting(x.strip("*").strip())}</p>'
                           for x in g)
            elif k == "pull":
                q = PULL_RE.match(g[0]).group(1).strip().strip("\"“”").strip()
                out.append(f'<blockquote class="lh-pull">“{md.strip_markdown_formatting(q)}”</blockquote>')
            elif k == "p":
                out.append(f'<p class="lh-prose">{md.strip_markdown_formatting(" ".join(g))}</p>')
                if fig and not placed:
                    out.append(fig)
                    placed = True
            else:
                out.append(generic("\n".join(g), name))
        if fig and not placed:
            out.append(fig)
    return "\n".join(out)


def _match(cx: Ctx, header: str):
    """(the report's matchup, (a, b)) for a scoreboard line, by its team names."""
    found = []
    for t in sorted(cx.mgr_of, key=len, reverse=True):
        i = header.lower().find(t)
        if i >= 0 and all(not (j <= i < j + len(u) or i <= j < i + len(t)) for j, u in found):
            found.append((i, t))
    found.sort()
    ms = [cx.mgr(t) for _i, t in found]
    if len(ms) < 2:
        return None, None
    a, b = ms[0], ms[1]
    for mu in cx.mus:
        if {mu["a"], mu["b"]} == {a, b}:
            return mu, (a, b)
    return None, (a, b)


def _score_card(cx: Ctx, header: str, mu: dict) -> str:
    first, second = _match(cx, header)[1]
    score = {mu["a"]: mu["score_a"], mu["b"]: mu["score_b"]}
    rows = []
    for m in (first, second):
        win = " nl-win" if mu["winner"] == m else ""
        rec = cx.record.get(m)
        sub = f"{m} {DOT} {rec}" if rec else m
        rows.append(f'<div class="nl-score__row{win} {cx.tcls(m)}">{cx.mono_span(m)}'
                    f'<span class="nl-score__who"><span class="nl-score__name">{_e(cx.team[m])}</span>'
                    f'<span class="nl-score__mgr">{_e(sub)}</span></span>'
                    f'<span class="nl-score__pts">{_e(nf.pts(score[m]))}</span></div>')
    return (f'<div class="nl-mlabel">{_e(cx.team[first])} v {_e(cx.team[second])}</div>'
            f'<div class="nl-score" role="group" aria-label="{_e(header)}">{"".join(rows)}</div>')


def sec_report_cards(content: str, name: str, cx: Ctx) -> str:
    text = "\n".join(l for l in content.split("\n") if not l.strip().startswith("---"))
    blocks = re.split(rf'\n(?=\*?\*?(?:{md._MANAGER_ALT})\s*\([^)]+\)\s*(?:-{{1,2}}|->|:)\s*[A-F][+-]?)',
                      text.strip())
    out = []
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        lines = block.split("\n")
        first = re.sub(r"\*([^*]+)\*", r"\1", lines[0].replace("**", "").strip())
        g = re.match(r'^(.+?)\s*(?:-{1,2}|->|:)\s*([A-F][+-]?)(?:\s*\(previously ([A-F][+-]?)\))?\s*$', first)
        if not g:
            out.append(generic(block, name))
            continue
        who, grade, prev = g.group(1).strip(), g.group(2), g.group(3)
        mm = re.match(r"^(.+?)\s*\((.+)\)$", who)
        mgr, tname = (mm.group(1).strip(), mm.group(2).strip()) if mm else (who, who)
        m = mgr if mgr in cx.slot else cx.mgr(tname)
        letter = {"A": "a", "B": "b", "C": "c"}.get(grade[0], "d")
        body = []
        for ln in lines[1:]:
            s = ln.strip()
            if not s:
                continue
            if (s.startswith("*") and s.endswith("*")) or s.startswith(("Record:", "*Record:")):
                body.append(f'<p class="nl-stat">{md.strip_markdown_formatting(s.strip("*").strip())}</p>')
            else:
                body.append(f'<p class="lh-prose">{md.strip_markdown_formatting(s.replace("**", ""))}</p>')
        was = f' <span class="nl-rc__was">previously {_e(prev)}</span>' if prev else ""
        out.append(f'<div class="nl-rc {cx.tcls(m)}"><span class="lh-grade-badge lh-g-{letter}" '
                   f'aria-label="Grade {_e(grade)}">{_e(grade)}</span><div class="nl-rc__body">'
                   f'<div class="nl-rc__team"><span class="lh-swatch"></span>{_e(tname)}'
                   f'<span class="nl-rc__mgr">{_e(mgr)}</span>{was}</div>{"".join(body)}</div></div>')
    return "\n".join(out)


def sec_betting(content: str, name: str, cx: Ctx) -> str:
    lines = content.split("\n")
    blocks = [{"header": None, "lines": []}]
    for ln in lines:
        s = ln.strip()
        h = md.versus_header(s) if s and not s.startswith(_shape.HUB_POINTER_LEAD) else None
        if h and not md.parse_betting_line(s.strip("*")):
            blocks.append({"header": h, "lines": []})
        else:
            blocks[-1]["lines"].append(ln)
    out = []
    for b in blocks:
        if b["header"] is None:
            if "".join(b["lines"]).strip():
                out.append(generic("\n".join(b["lines"]), name))
            continue
        vs = re.match(r'^(.+?)\s+vs\.?\s+(.+)$', b["header"], re.I)
        ta, tb = (vs.group(1).strip(), vs.group(2).strip()) if vs else ("", "")
        bets, rest = [], []
        for ln in b["lines"]:
            s = ln.strip()
            pb = md.parse_betting_line(s.strip("*")) if s else None
            if pb and not rest:
                bets.append(pb)
            elif s or rest:
                rest.append(ln)
        card = [f'<div class="matchup-header">{_e(b["header"])}</div>']
        if bets and ta and tb:
            data = md.parse_all_betting_lines(bets)
            table = md.build_betting_table_from_data(data, ta, tb)
            wa, wb = _win_probs(data, ta, tb)
            ma, mb = cx.mgr(ta), cx.mgr(tb)
            if wa is not None and wb is not None:
                card.append(f'<div class="nl-line__teams"><span class="lh-team-text {cx.tcls(ma)}">{_e(ta)}</span>'
                            f'<span class="lh-team-text {cx.tcls(mb)}">{_e(tb)}</span></div>'
                            f'<div class="nl-line__pct"><span class="lh-team-text {cx.tcls(ma)}">{_e(wa)}%</span>'
                            f'<span class="lh-team-text {cx.tcls(mb)}">{_e(wb)}%</span></div>'
                            f'<div class="lh-winbar" role="img" aria-label="Win probability: {_e(ta)} {_e(wa)}%, '
                            f'{_e(tb)} {_e(wb)}%"><span class="{cx.tcls(ma)}" style="width:{_e(wa)}%"></span>'
                            f'<span class="{cx.tcls(mb)}"></span></div>')
            card.append(table.replace('class="betting-lines-table"', 'class="betting-lines-table lh-table"')
                        .replace('<div class="table-wrapper">', '<div class="table-wrapper nl-scroll">'))
        else:
            card.extend(f'<p class="nl-stat">{_e(lab)}: {_e(val)}</p>' for lab, val in bets)
        out.append(f'<div class="nl-line">{"".join(card)}</div>')
        if "".join(rest).strip():
            out.append("\n".join(_pointer_link(p) for p in _prose(md.parse_section_parts("\n".join(rest), name))))
    return "\n".join(out)


def _pointer_link(part: str) -> str:
    return part.replace('<div class="hub-pointer">', '<div class="hub-pointer lh-link">')


def _win_probs(data: dict, ta: str, tb: str):
    if "prob_team1" not in data:
        return None, None
    p1, p2 = data.get("win_prob_1", "").rstrip("%"), data.get("win_prob_2", "").rstrip("%")
    if md.names_match(data["prob_team1"], ta):
        return p1 or None, p2 or None
    return p2 or None, p1 or None


def _position(report: dict, manager: str, player: str) -> Optional[str]:
    for t in report.get("team_stats") or []:
        if t.get("manager") != manager:
            continue
        for k, lab in (("guard", "G"), ("forward", "F"), ("center", "C")):
            if player in ((t.get("positional_stats") or {}).get(k) or {}).get("players", []):
                return lab
    return None


def sec_potw(content: str, name: str, cx: Ctx, potw_uri: Optional[str]) -> str:
    from .hub_v2.players import initials
    w = ((cx.report.get("player_of_week") or {}).get("winner") or {})
    pname = w.get("player_name")
    if not pname:
        m = re.search(r"Player of the Week:\s*([^(\n*]+)", content.replace("**", ""))
        pname = m.group(1).strip() if m else None
    keep = []
    for ln in content.split("\n"):
        s = ln.strip().replace("**", "").strip()
        if pname and (s.lower() == pname.lower() or re.match(r"^Player of the Week:", s)):
            continue
        keep.append(ln)
    mgr = w.get("manager")
    shot = (f'<img src="{_e(potw_uri)}" alt="{_e(pname)}">' if potw_uri
            else f'<span class="nl-potw__ini" aria-hidden="true">{_e(initials(pname or "?"))}</span>')
    bio = [x for x in (_position(cx.report, mgr, pname) if mgr else None, w.get("nba_team")) if x]
    chip = (f'<span class="lh-chip {cx.tcls(mgr)}"><span class="lh-swatch"></span>{_e(cx.team[mgr])}</span>'
            if mgr in cx.team else "")
    hero = (f'<div class="nl-potw {cx.tcls(mgr)}"><div class="nl-potw__wrap"><div class="nl-potw__shot">{shot}</div>'
            f'<span class="nl-potw__badge">POTW</span></div><div class="nl-potw__who">'
            f'<h3 class="nl-potw__name">{_e(pname or "")}</h3>'
            + (f'<p class="nl-potw__bio">{_e(f" {DOT} ".join(bio))}</p>' if bio else "") + chip + '</div></div>')
    tiles = ""
    if w.get("total_fp") is not None:
        tiles = ('<div class="lh-tiles3 nl-tiles">'
                 + "".join(f'<div class="lh-kpi lh-kpi--nested"><span class="lh-label">{lab}</span>'
                           f'<span class="lh-kpi__value">{_e(v)}</span></div>'
                           for lab, v in (("Fantasy pts", nf.pts(w["total_fp"])), ("Games", str(int(w["games"]))),
                                          ("FPPG", nf.pts(w["fppg"]))))
                 + '</div>')
    return hero + tiles + generic("\n".join(keep), name, cx.figure(cx.pick_for(4)))


def _md_table(lines: list):
    hdr = [c.strip() for c in lines[0].strip().strip("|").split("|")]
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines[2:] if ln.strip()]
    return hdr, rows


def _split_table(content: str, want) -> tuple:
    """(before, table lines, after) around the first markdown table whose
    header satisfies want(header cells); (content, None, "") when none."""
    lines = content.split("\n")
    for i in range(len(lines) - 1):
        if "|" in lines[i] and md.is_table_separator(lines[i + 1]):
            hdr = [c.strip() for c in lines[i].strip().strip("|").split("|")]
            j = i + 2
            while j < len(lines) and lines[j].strip() and "|" in lines[j]:
                j += 1
            if want(hdr):
                return "\n".join(lines[:i]), lines[i:j], "\n".join(lines[j:])
    return content, None, ""


def _rank_table(tlines: list, cx: Ctx) -> str:
    hdr, rows = _md_table(tlines)
    pr = {p.get("team_name"): p for p in cx.report.get("power_rankings") or []}
    h = ['<div class="nl-rankwrap"><table class="lh-table nl-rank"><thead><tr>']
    h += [f'<th>{md.strip_markdown_formatting(c)}</th>' for c in hdr]
    h.append('</tr></thead><tbody>')
    it = hdr.index("Team") if "Team" in hdr else None
    itr = hdr.index("Trend") if "Trend" in hdr else None
    io = next((i for i, c in enumerate(hdr) if "Odds" in c), None)
    for r in rows:
        team = r[it] if it is not None and it < len(r) else ""
        m = cx.mgr(team)
        cells = []
        for i, c in enumerate(r):
            txt = md.strip_markdown_formatting(c)
            if i == 0:
                cells.append(f'<td class="nl-rank__n">{txt}</td>')
            elif i == it:
                cells.append(f'<td><span class="nl-rank__team {cx.tcls(m)}">{cx.mono_span(m) if m else ""}'
                             f'<span class="nl-rank__name">{txt}</span></span></td>')
            elif i == io:
                cells.append(f'<td class="nl-rank__odds">{txt}</td>')
            elif i == itr and team in pr and pr[team].get("trend") is not None:
                p = pr[team]
                tv = float(p.get("trend_value") or 0.0)
                if p["trend"] == "up":
                    d = f'<span class="lh-delta lh-delta--up">▲ {_e(nf.p1(tv))}</span>'
                elif p["trend"] == "down":
                    d = f'<span class="lh-delta lh-delta--down">▼ {_e(nf.p1(tv))}</span>'
                else:
                    d = '<span class="lh-delta lh-delta--flat">steady</span>'
                cells.append(f'<td>{d}</td>')
            else:
                cells.append(f'<td>{txt}</td>')
        h.append('<tr>' + "".join(cells) + '</tr>')
    h.append('</tbody></table>')
    if itr is not None and pr:
        race = "Playoff odds (Playoff Champion)" if cx.report.get("is_playoff_week") else "Title odds (League Champion)"
        h.append(f'<div class="lh-table-note">{race} and the change since the last issue, in points.</div>')
    h.append('</div>')
    return "".join(h)


def sec_rankings(content: str, name: str, cx: Ctx, grid_html: str = "") -> str:
    """grid_html: an old issue's fixed games grid (a legacy re-render only)."""
    before, tl, after = _split_table(content, lambda h: "Rank" in h)
    out = []
    if before.strip():
        out.append(generic(before, name))
    if tl:
        out.append(_rank_table(tl, cx))
    if after.strip():
        out.append(generic(after, name))
    p = cx.pick_for(7)
    if p:
        out.append(cx.figure(p))
    if grid_html and not (p and p["id"] == "next_week_games"):
        out.append(f'<div class="nl-grid">{grid_html}</div>')
    return "\n".join(out)


def _bold_segments(content: str) -> list:
    """[(header or None, markdown)] split at bold heading lines."""
    segs = [[None, []]]
    for ln in content.split("\n"):
        s = ln.strip()
        if BOLD_LINE.match(s) and not s.startswith(_shape.HUB_POINTER_LEAD):
            segs.append([s.strip("*: ").strip(), []])
        else:
            segs[-1][1].append(ln)
    return [(h, "\n".join(ls)) for h, ls in segs if h is not None or "".join(ls).strip()]


def sec_stats_corner(content: str, name: str, cx: Ctx) -> str:
    out = []
    for head, body in _bold_segments(content):
        before, tl, after = _split_table(body, lambda h: True)
        if head is not None and tl:
            if before.strip():
                out.append(generic(before, name))
            out.append(f'<div class="nl-tbl"><h4 class="nl-tbl__cap">{md.strip_markdown_formatting(head)}</h4>'
                       f'{_fix_tables(md.parse_markdown_table(tl))}</div>')
            if after.strip():
                out.append(generic(after, name))
        else:
            text = (f"**{head}**\n" if head else "") + body
            out.append(generic(text, name))
    p = cx.pick_for(8)                                            # the tables come first: it follows them
    if p:
        out.append(cx.figure(p))
    return "\n".join(out)


def sec_rumor_mill(content: str, name: str, cx: Ctx) -> str:
    out, cards, pointers = [], [], []
    fig = cx.figure(cx.pick_for(10))
    if cx.report.get("advice"):
        from .advice_render import render_html as render_advice_html
        try:
            adv = render_advice_html(cx.report.get("advice"))
        except Exception as e:                                        # noqa: BLE001 -- as before NL1
            print(f"  WARNING: advice block skipped: {e}")
            adv = ""
        if adv:
            out.append(adv)
    keep_lines = []
    for ln in content.split("\n"):
        if ln.strip().startswith(_shape.HUB_POINTER_LEAD):
            pointers.append(ln.strip())
        else:
            keep_lines.append(ln)
    for head, body in _bold_segments("\n".join(keep_lines)):
        if head and head.lower() in ("hot streaks", "slump watch"):
            parts = _prose(md.parse_section_parts(body, name))
            cards.append(f'<div class="lh-card nl-card"><span class="lh-eyebrow">{_e(head)}</span>'
                         f'{"".join(parts)}</div>')
            continue
        if cards:
            out.append(f'<div class="nl-two">{"".join(cards)}</div>')
            cards = []
        text = (f"**{head}**\n" if head else "") + body
        parts = _prose(md.parse_section_parts(text, name))
        if fig and any(x.startswith("<p") for x in parts):
            parts, fig = _after_first(parts, fig), ""
        out.append("\n".join(parts))
    if fig:
        out.append(fig)
    if cards:
        out.append(f'<div class="nl-two">{"".join(cards)}</div>')
    for ptr in pointers:
        out.append(f'<div class="hub-pointer lh-link">{md.strip_markdown_formatting(ptr)}</div>')
    return "\n".join(out)


# =============================================================================
# the page
# =============================================================================

def publish_date(week: Optional[int], schedule: Optional[dict]) -> Optional[date]:
    """The publishing Monday: the first day of week N+1 in SCHEDULE.json; past
    the last week, the day after week N ends."""
    if week is None or not schedule:
        return None
    ws = {int(w["week"]): w for w in schedule.get("weeks", [])}
    if int(week) + 1 in ws:
        return date.fromisoformat(str(ws[int(week) + 1]["start_date"])[:10])
    if int(week) in ws:
        return date.fromisoformat(str(ws[int(week)]["end_date"])[:10]) + timedelta(days=1)
    return None


def load_schedule(base=None) -> dict:
    root = Path(base) if base else Path(__file__).resolve().parent.parent
    p = root / "config" / "SCHEDULE.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def _slug(heading: str) -> str:
    return heading.lower().replace(" ", "-").replace("&", "and")


def _season_label(report: dict) -> Optional[str]:
    s = str((report.get("metadata") or {}).get("season_year") or "")
    m = re.fullmatch(r"(\d{4})-(\d{2,4})", s)
    return f"{m.group(1)}-{m.group(2)[-2:]}" if m else (s or None)


def masthead(title: str, week, pub: Optional[date], dek: Optional[str], secs: list,
             helmet_uri: Optional[str]) -> str:
    kick = [f"Issue {int(week)}"] if week is not None else []
    if pub:
        kick.append(f"{pub:%a} {pub:%b} {pub.day}")
    helm = (f'<img class="nl-helmet" src="{_e(helmet_uri)}" alt="">' if helmet_uri else
            '<span class="nl-helmet" aria-hidden="true"></span>')
    helm_r = (f'<img class="nl-helmet nl-helmet--r" src="{_e(helmet_uri)}" alt="">' if helmet_uri else
              '<span class="nl-helmet nl-helmet--r" aria-hidden="true"></span>')
    chips = "".join(f'<a href="#{_e(_slug(h))}">{_e(_chip(n, h))}</a>' for n, h, _c in secs)
    dek_html = f'<p class="lh-masthead__dek">{md.strip_markdown_formatting(_e(dek))}</p>' if dek else ""
    return (f'<header class="lh-masthead lh-on-dark nl-mast"><div class="nl-in">'
            f'<div class="nl-brand">{helm}<div class="nl-words">'
            + (f'<span class="lh-masthead__kicker">{_e(f" {DOT} ".join(kick))}</span>' if kick else "")
            + f'<h1 class="nl-title" id="top">{_e(title)}</h1></div>{helm_r}</div>{dek_html}'
            f'<nav class="lh-contents" aria-label="Sections">{chips}</nav></div></header>')


def _chip(num: int, heading: str) -> str:
    if num == 7 and "playoff" in heading.lower():
        return "Playoff odds"
    return SHORT.get(num, heading)


def glance_html(g: Optional[dict], week) -> str:
    if not g or not g.get("tiles"):
        return ""
    eb = f"Week {int(week)} at a glance" if week is not None else "The week at a glance"
    if g.get("days") and int(g["days"]) != 7:
        eb += f" {DOT} {int(g['days'])} days"
    tiles = "".join(f'<div class="lh-kpi lh-kpi--nested"><span class="lh-label">{_e(t["label"])}</span>'
                    f'<span class="lh-kpi__value">{_e(t["value"])}</span>'
                    f'<span class="lh-kpi__ctx">{_e(t["ctx"])}</span></div>' for t in g["tiles"])
    return (f'<div class="nl-glance" role="group" aria-label="Week at a glance"><div class="nl-in">'
            f'<span class="lh-eyebrow">{_e(eb)}</span><div class="lh-tiles3">{tiles}</div></div></div>')


def render_page(title: str, secs: list, *, report: Optional[dict], week, dek: Optional[str] = None,
                helmet_uri: Optional[str] = None, potw_uri: Optional[str] = None, pub: Optional[date] = None,
                glance: Optional[dict] = None, fixed_grid: bool = False) -> str:
    """The issue's HTML. secs: [(number, heading, content)]. fixed_grid: the
    games grid under the rankings every week, as issues 1-8 had it (legacy
    re-renders); since NL1B it is a figure the picker chooses."""
    from .hub_v2 import tokens
    cx = Ctx(report, week)
    body = []
    for num, heading, content in secs:
        h = heading.lower()
        if num == 1 or "matchup" in h:
            inner = sec_matchups(content, heading, cx)
        elif "report card" in h:
            inner = sec_report_cards(content, heading, cx)
        elif "betting lines" in h:
            inner = sec_betting(content, heading, cx)
        elif "player of the week" in h:
            inner = sec_potw(content, heading, cx, potw_uri)
        elif "power rankings" in h or "playoff championship odds" in h:
            grid = ""
            if fixed_grid and report:
                from .games_grid import render_html as grid_html
                grid = grid_html(report)
            inner = sec_rankings(content, heading, cx, grid)
        elif "stats corner" in h:
            inner = sec_stats_corner(content, heading, cx)
        elif "rumor mill" in h:
            inner = sec_rumor_mill(content, heading, cx)
        else:
            sec_no = num if num in (5, 6, 9) else None
            p = cx.pick_for(sec_no) if sec_no else None
            inner = generic(content, heading, cx.figure(p))
        body.append(f'<section class="lh-nl-sec" id="{_e(_slug(heading))}"><div class="lh-nl-sec__head">'
                    f'<span class="lh-nl-sec__num">{num}</span><h2 class="lh-nl-sec__title">{_e(heading)}</h2>'
                    f'</div>{inner}</section>')
    season = _season_label(report or {})
    foot = " · ".join(x for x in (f"{season} season" if season else None,
                                        f"Issue {int(week)}" if week is not None else None) if x)
    css = tokens.css(PAGE_CSS)
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="UTF-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
            f'<title>{_e(title)}</title>\n<style>{css}</style>\n</head>\n<body>\n<div class="lh-nl nl-page">\n'
            + masthead(title, week, pub, dek, secs, helmet_uri) + "\n"
            + glance_html(glance, week) + "\n<main>\n" + "\n".join(body) + "\n</main>\n"
            + (f'<footer class="nl-foot">{_e(foot)}</footer>\n' if foot else "")
            + '</div>\n</body>\n</html>\n')


def render_issue(draft_text: str, report: Optional[dict], *, week: Optional[int], legacy: bool,
                 dek: Optional[str] = None, helmet_uri: Optional[str] = None, potw_uri: Optional[str] = None,
                 base=None, schedule: Optional[dict] = None, info: Optional[dict] = None,
                 data=None, previous: Optional[dict] = None) -> str:
    """The issue's HTML from a draft and its stats report (s.7). No side
    effects: nothing logged, no snapshot, no archive write.

    legacy=True (NL1c, issues 1-6): any section by name with the generic
    renderer where it has no special one, the 4d cut blocks DROPPED (listed in
    info["dropped"]), no dek required (pass the approved one as `dek`), and the
    picker run on the data that week has when the report has no figures block.
    NL1c passes `data` (load_all_data's logs, so the day-by-day figures can be
    drawn) and `previous` (nl_figures.previous_issue's record of the issue
    re-rendered before this one, so the variety rule runs issue 1 to 6);
    without `previous` the previous issue is not read. Both are used only by
    that legacy picker run.
    `info` (a dict, optional) receives {"dropped", "figures", "picks", "dek"}."""
    info = info if info is not None else {}
    if previous is not None and (week is None or int(previous.get("week", -1)) != int(week) - 1):
        raise IssueError(f"issue {week}'s previous issue is week {previous.get('week')}, not the week before")
    text = re.sub(r"<!--[\s\S]*?-->", "", draft_text)
    text = text.replace("—", "--").replace("–", "--")
    d = dek if dek is not None else dek_of(text)
    text = strip_dek(text)
    if report:
        md.set_team_names(report)
    secs = sections_of(text)
    dropped = []
    if legacy:
        kept = []
        for n_, h, c in secs:
            c2, gone = drop_cut_blocks(c)
            dropped += gone
            kept.append((n_, h, c2))
        secs = kept
    report = dict(report or {})
    if legacy and report.get("matchup_summaries") and "figures" not in report and week is not None:
        if previous is None:
            previous = {"week": int(week) - 1, "found": False, "figures": [], "pull_quote": False,
                        "note": "a re-render: the previous issue is not read"}
        got = nf.build(report, base=base or Path(__file__).resolve().parent.parent, data=data,
                       previous=previous)
        report["figures"] = got["figures"]
        report.setdefault("glance", got["glance"])
    g = report.get("glance")
    if g is None and report.get("matchup_summaries"):
        prev = None
        if legacy and base and week:
            p = Path(base) / "output" / f"stats_report_week{int(week) - 1}.json"
            prev = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
        g = nf.glance(report, prev)
    title = _title()
    pub = publish_date(week, schedule if schedule is not None else load_schedule(base))
    picks = (report.get("figures") or {}).get("picks") or []
    info.update({"dropped": dropped, "dek": d, "figures": [p["id"] for p in picks],
                 "picks": [{"id": p["id"], "matchup": p.get("matchup"), "strength": p.get("strength")}
                           for p in picks]})
    return render_page(title, secs, report=report or None, week=week, dek=d, helmet_uri=helmet_uri,
                       potw_uri=potw_uri, pub=pub, glance=g, fixed_grid=legacy)


def _title() -> str:
    from .data_loader import LEAGUE_NAME_SHORT
    return f"{LEAGUE_NAME_SHORT} Weekly Newsletter"


# =============================================================================
# the page's own layout CSS (the design system's tokens; the bundle's
# components do the rest)
# =============================================================================

PAGE_CSS = """
:root{color-scheme:light}
*{min-width:0}
html{scroll-padding-top:12px;-webkit-text-size-adjust:100%}
body{margin:0;background:var(--surface);overflow-x:clip}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
.nl-page{background:var(--surface)}
.nl-in{max-width:var(--reading-max);margin:0 auto;width:100%}
.nl-mast{padding:14px 20px 22px}
.nl-mast .nl-in{display:flex;flex-direction:column;gap:var(--space-14)}
.nl-brand{display:grid;grid-template-columns:52px minmax(0,1fr) 52px;align-items:center;gap:10px}
.nl-helmet{width:52px;height:52px;object-fit:contain;display:block}
.nl-helmet--r{transform:scaleX(-1)}
.nl-words{display:flex;flex-direction:column;gap:6px;text-align:center}
.nl-title{margin:0;font-family:var(--font-display);font-size:30px;font-weight:700;line-height:1.02;letter-spacing:-0.01em;text-wrap:balance}
.lh-masthead__dek{text-align:center}
.lh-contents{margin:0;padding:0;flex-wrap:nowrap}
.lh-contents a{display:inline-flex;align-items:center;position:relative}
.lh-contents a::after{content:"";position:absolute;left:0;right:0;top:-6px;bottom:-6px}
@media (min-width:700px){
 .lh-contents{flex-wrap:wrap;overflow:visible}
 .nl-title{font-size:44px}
 .nl-brand{grid-template-columns:84px minmax(0,1fr) 84px}
 .nl-helmet{width:84px;height:84px}
}
.nl-glance{padding:18px 20px 22px}
.nl-glance .nl-in{display:flex;flex-direction:column;gap:10px}
.nl-glance .lh-eyebrow{color:var(--ink-3)}
.nl-glance .lh-kpi__value{font-size:19px}
.nl-glance .lh-kpi__ctx{font-weight:600}
@media (min-width:700px){.nl-glance .lh-kpi__value{font-size:22px}}
.lh-nl-sec{gap:var(--space-14)}
.lh-nl-sec p{margin:0}
.lh-nl-sec .lh-prose,.lh-nl-sec p:not([class]),.lh-nl-sec li{font-size:17px;line-height:1.65;color:var(--ink-body)}
.lh-nl-sec h4{margin:4px 0 0;font-size:15px;font-weight:800;color:var(--ink-strong)}
.lh-nl-sec ul{margin:0;padding-left:20px;display:flex;flex-direction:column;gap:10px}
.lh-nl-sec .bullet-detail{display:block;margin-top:4px}
.lh-nl-sec .nl-stat,.lh-nl-sec .stat-line{font-size:13px;line-height:1.45;color:var(--ink-2);font-style:italic}
.lh-nl-sec .matchup-header{font-size:13px;font-weight:800;color:var(--ink-2)}
.nl-mlabel{font-size:12px;font-weight:800;color:var(--ink-2);margin:8px 0 -6px}
.nl-score{display:flex;flex-direction:column;gap:2px;border:1px solid var(--line);border-radius:var(--radius-14);overflow:hidden}
.nl-score__row{display:grid;grid-template-columns:28px minmax(0,1fr) auto;align-items:center;column-gap:10px;padding:10px 14px}
.nl-score__row.nl-win{background:var(--team-tint)}
.nl-score__who{display:flex;flex-direction:column}
.nl-score__name{display:block;font-size:15px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.nl-score__mgr{display:block;font-size:11px;color:var(--ink-3);font-weight:600}
.nl-score__pts{font-family:var(--font-display);font-size:24px;font-weight:700;font-variant-numeric:tabular-nums}
.nl-score__row:not(.nl-win) .nl-score__pts{color:var(--ink-3)}
.nl-mono::before{content:attr(data-mono)}
.nl-fig svg{display:block;width:100%;height:auto;overflow:visible}
.nl-svg text{font-size:11px}
.nl-svg .lh-c-label{font-size:11px}
.nl-svg .nl-bar{fill:var(--team)}
.nl-svg .nl-track{fill:var(--track)}
.nl-svg .nl-dot{fill:var(--team)}
.nl-svg .nl-val{fill:var(--ink);font-weight:800}
.nl-svg .nl-rowlab{fill:var(--ink-2);font-weight:700}
.nl-svg .nl-grp{fill:var(--ink-2);font-weight:800;letter-spacing:0.04em}
.nl-svg .nl-note{fill:var(--ink-3);font-size:10px}
.nl-svg .nl-leg{fill:var(--team);font-weight:800}
.nl-svg .lh-c-ref{stroke:var(--axis-strong)}
.nl-svg .nl-sm{font-size:9.5px}
.nl-svg .nl-mute{fill:var(--seq-2)}
.nl-svg .nl-dark{fill:var(--ink-strong)}
.nl-svg .nl-halo{paint-order:stroke;stroke:var(--surface-subtle);stroke-width:3px;stroke-linejoin:round}
.nl-svg .nl-opp{stroke:var(--team);stroke-width:1.5;stroke-dasharray:4 4}
.nl-svg .nl-ring{fill:var(--surface-subtle);stroke:var(--team);stroke-width:2.5}
.nl-svg .nl-step{stroke:var(--team);stroke-width:2.5}
.nl-svg .nl-cell{fill:var(--ink);font-weight:700;font-variant-numeric:tabular-nums}
.nl-svg .nl-key{fill:var(--ink-2)}
.nl-svg .nl-s2{opacity:.45}
.nl-svg .nl-s3{opacity:.2}
.nl-svg .nl-in{font-size:10px;font-weight:800;fill:var(--ink-strong)}
.nl-svg .nl-s1t{fill:var(--surface)}
@media (max-width:519px){.nl-ax-w{display:none}}
@media (min-width:520px){.nl-ax-n{display:none}}
.nl-rec{display:flex;flex-direction:column;align-items:center;gap:4px;text-align:center;padding:6px 0}
.nl-rec__name{font-size:12px;font-weight:800;letter-spacing:0.08em;text-transform:uppercase;color:var(--ink-3)}
.nl-rec__new{font-family:var(--font-display);font-size:48px;font-weight:700;line-height:1;color:var(--ink-strong);font-variant-numeric:tabular-nums}
.nl-rec__who{font-size:14px;font-weight:700;color:var(--ink)}
.nl-rec__old,.nl-rec__more{font-size:13px;color:var(--ink-2)}
.nl-rc{display:grid;grid-template-columns:52px minmax(0,1fr);column-gap:14px;align-items:start}
.nl-rc__body{display:flex;flex-direction:column;gap:6px}
.nl-rc__team{display:flex;flex-wrap:wrap;align-items:center;gap:6px;font-size:15px;font-weight:800}
.nl-rc__mgr{font-size:12px;font-weight:600;color:var(--ink-3)}
.nl-rc__was{font-size:12px;font-weight:600;color:var(--ink-3)}
.nl-rc .lh-prose{font-size:16px;line-height:1.6}
.nl-line{display:flex;flex-direction:column;gap:10px;padding:14px;border:1px solid var(--line);border-radius:var(--radius-14)}
.nl-line .matchup-header{font-size:14px;color:var(--ink-strong)}
.nl-line__teams,.nl-line__pct{display:flex;justify-content:space-between;gap:8px}
.nl-line__teams{font-size:14px;font-weight:800}
.nl-line__teams span:last-child,.nl-line__pct span:last-child{text-align:right}
.nl-line__pct{font-family:var(--font-display);font-size:20px;font-weight:700;font-variant-numeric:tabular-nums}
.nl-line .lh-table{margin:0}
.lh-nl-sec .lh-table th{white-space:normal;line-height:1.2}
.lh-nl-sec .lh-table td{height:auto;font-size:12.5px}
.lh-nl-sec .lh-table th:first-child,.lh-nl-sec .lh-table td:first-child{padding-left:6px}
.lh-nl-sec .lh-table th:last-child,.lh-nl-sec .lh-table td:last-child{padding-right:6px}
.nl-scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}
.hub-pointer.lh-link{font-size:13px;font-weight:700;color:var(--accent);min-height:var(--tap-min);display:block;padding-top:12px}
.hub-pointer strong{font-weight:800}
.nl-potw{display:grid;grid-template-columns:96px minmax(0,1fr);column-gap:14px;align-items:center}
.nl-potw__wrap{position:relative;width:96px;height:96px}
.nl-potw__shot{width:96px;height:96px;border-radius:50%;background:var(--surface-subtle);box-shadow:0 0 0 3px var(--team);overflow:hidden;display:flex;align-items:center;justify-content:center}
.nl-potw__shot img{width:100%;height:100%;object-fit:cover;display:block}
.nl-potw__ini{font-family:var(--font-display);font-size:34px;font-weight:700;color:var(--team-ink)}
.nl-potw__badge{position:absolute;right:-4px;bottom:-2px;background:var(--ink-strong);color:var(--surface);font-size:10px;font-weight:800;letter-spacing:0.06em;border-radius:var(--radius-pill);padding:3px 7px;border:2px solid var(--surface)}
.nl-potw__who{display:flex;flex-direction:column;align-items:flex-start;gap:4px}
.nl-potw__name{margin:0;font-family:var(--font-display);font-size:30px;font-weight:700;line-height:1}
.lh-nl-sec .nl-potw__bio{font-size:13px;color:var(--ink-2)}
.nl-tiles .lh-kpi__value{font-size:19px}
.nl-rankwrap{border:1px solid var(--line);border-radius:var(--radius-14);overflow:hidden}
.nl-rank th{border-top:0}
.nl-rank td{font-size:14px}
.nl-rank th:nth-child(2),.nl-rank td:nth-child(2){text-align:left}
/* reviewer 12-07: a Stats Corner table's player column reads left, like the rankings' team column */
.nl-tbl .lh-table th:nth-child(2),.nl-tbl .lh-table td:nth-child(2){text-align:left}
/* reviewer 12-07: on a phone the win-% bar above shows Win Prob, so the table drops it and Avg Score
   from view (the cells stay in the HTML: hub_matchups and the table check read them unchanged) */
@media (max-width:519px){.betting-lines-table th:nth-child(n+5),.betting-lines-table td:nth-child(n+5){display:none}}
.nl-rank__n{font-family:var(--font-display);font-size:18px!important;font-weight:700}
.nl-rank__team{display:inline-flex;align-items:center;gap:8px;font-weight:700}
.nl-rank__odds{font-family:var(--font-display);font-size:18px!important;font-weight:700}
.nl-tbl{border:1px solid var(--line);border-radius:var(--radius-14);overflow:hidden}
.lh-nl-sec .nl-tbl__cap{margin:0;padding:10px 12px 8px;font-size:12px;font-weight:800;color:var(--ink-2)}
.nl-tbl .lh-table th{border-top:1px solid var(--line)}
.nl-two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
@media (max-width:420px){.nl-two{grid-template-columns:minmax(0,1fr)}}
.nl-card ul{padding-left:16px;gap:8px}
.nl-card li{font-size:14px;line-height:1.5}
.nl-grid .games-grid{margin:0}
.nl-grid .gg-title{font-size:12px;font-weight:800;color:var(--ink-2)}
.nl-grid .gg-sub,.nl-grid .gg-foot{font-size:12px;color:var(--ink-3);margin:4px 0 8px}
.nl-grid .gg-scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}
.nl-grid .gg-table{border-collapse:separate;border-spacing:3px;width:100%;min-width:560px;font-variant-numeric:tabular-nums}
.nl-grid th,.nl-grid td{padding:5px 4px;text-align:center;vertical-align:middle;font-size:12px}
.nl-grid thead th{font-size:10px;font-weight:800;letter-spacing:0.04em;text-transform:uppercase;color:var(--ink-3);white-space:nowrap}
.nl-grid .gg-nba{display:block;font-weight:600;text-transform:none;letter-spacing:0}
.nl-grid .gg-mgr{text-align:left;font-weight:800;white-space:nowrap}
.nl-grid td.gg-key{font-family:var(--font-display);font-size:17px;font-weight:700}
.nl-grid td.gg-top{color:var(--up)}
.nl-grid .gg-day{background:var(--seq-1);color:var(--ink-strong);border-radius:var(--radius-6)}
.nl-grid .gg-day.gg-full{background:var(--seq-3);color:var(--surface)}
.nl-grid .gg-day.gg-off{background:var(--surface-subtle);color:var(--ink-3)}
.nl-grid .gg-n{display:block;font-weight:800;font-size:13px}
.nl-grid .gg-open,.nl-grid .gg-idle{display:block;font-size:10px;white-space:nowrap}
.nl-grid .gg-open{color:var(--down)}
.nl-grid .gg-day.gg-full .gg-idle{color:var(--surface)}
/* NL1B: a 7-day grid fits a phone's figure; a 14-day one keeps its own scroller */
.nl-grid--fit .gg-table{min-width:0;table-layout:fixed;border-spacing:2px}
.nl-grid--fit th,.nl-grid--fit td{padding:4px 1px}
.nl-grid--fit thead th,.nl-grid--fit .gg-open,.nl-grid--fit .gg-idle{white-space:normal;line-height:1.15;letter-spacing:0;font-size:9.5px}
.nl-grid--fit .gg-mgr-h,.nl-grid--fit .gg-mgr{width:15%;font-size:11px}
.nl-grid--fit thead .gg-mgr-h,.nl-grid--fit thead .gg-key{font-size:8px}
.nl-grid--fit .gg-key{width:10%}
.nl-grid--fit td.gg-key{font-size:16px}
.adv-status{font-size:13px;color:var(--ink-2)}
.nl-foot{max-width:var(--reading-max);margin:0 auto;padding:22px 20px 40px;border-top:1px solid var(--line);font-size:12px;color:var(--ink-3)}
"""
