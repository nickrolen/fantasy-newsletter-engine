#!/usr/bin/env python3
"""
rerender_archive.py -- issues 1-6 re-rendered in the new design for the hub's
archive (NL1c; Nick, 12-07: "I would actually love to go back and change all
the newsletters so far this year in the hub archive to this new design").

    python scripts/rerender_archive.py --weeks 1-6 --dry-run
    python scripts/rerender_archive.py --weeks 1-6
    python scripts/rerender_archive.py --weeks 3 --replace

For each week, in order: the draft (assets/WEEK{N}_DRAFT.md), its stats report
(output/stats_report_week{N}.json), the logs (so the day-by-day figures can be
drawn), the helmet, the Player of the Week photo (the headshot library) and
the approved dek (assets/ARCHIVE_DEKS.json), rendered by
newsletter_page.render_issue(legacy=True): the 4d cut blocks dropped, the
figure picker run on what that week has, with the issue re-rendered just
before as "previous" (the variety rule runs issue 1 to 6).

EVERY WEEK IS CHECKED BEFORE ANYTHING IS WRITTEN (check_week). Any problem
refuses the whole run:
  - the dek: one sentence, at most 30 words, no lore, and every number in it
    is in the original issue's text;
  - the hub's Monday previews: hub_matchups.newsletter_blocks returns the same
    blocks from the re-render as from the original;
  - every number in the re-render's prose and tables is in the original's
    text (the masthead, the glance tiles and the figures aside: those come
    from the report, and the figures have their own invariants);
  - the table check (published_tables) finds nothing;
  - every character is drawn by a hub font; the page is under 600 KB;
  - no lore reference.

Then (not --dry-run) hub_archive.rerender_issue points each week's archive
entry at its re-render; the original stays in the archive, unchanged, under
"original". A week already re-rendered with other bytes refuses unless
--replace. --dry-run writes nothing; --preview-dir DIR writes each re-render
there as WEEK{N}_rerender.html to look at (never under output/).
"""

from __future__ import annotations

import argparse
import html as _html
import importlib.util
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DEKS_RELPATH = Path("assets") / "ARCHIVE_DEKS.json"
MAX_BYTES = 600_000
DESIGN = "NL1"


class RerenderError(RuntimeError):
    pass


def _generator():
    """scripts/newsletter_html_generator.py: the issue's own helpers (the POTW
    photo, image data URIs, the draft's comment strip). One copy of each."""
    spec = importlib.util.spec_from_file_location("newsletter_html_generator",
                                                  ROOT / "scripts" / "newsletter_html_generator.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parse_weeks(text: str) -> list:
    """'1-6' -> [1..6]; '3' -> [3]; '1,3-4' -> [1, 3, 4]. RAISES on anything else."""
    out = []
    for part in str(text).split(","):
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", part)
        if not m:
            raise RerenderError(f"--weeks {text!r}: give weeks as 1-6, 3 or 1,3-4")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if a < 1 or b < a:
            raise RerenderError(f"--weeks {text!r}: {part.strip()} is not a range of weeks")
        out += list(range(a, b + 1))
    if len(out) != len(set(out)):
        raise RerenderError(f"--weeks {text!r} names a week twice")
    return sorted(out)


def load_deks(path: Path) -> dict:
    """{week: dek} from the deks file ({"1": "...", ...}). RAISES when it is
    missing or malformed: the deks are Nick's approved lines, never made up."""
    p = Path(path)
    if not p.is_file():
        raise RerenderError(f"{p} is missing: the approved deks (claude/NL1C_ARCHIVE_RERENDER_DECISIONS_"
                            "2026-12-07.md) go there, word for word")
    raw = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not raw:
        raise RerenderError(f"{p} is not an object of week -> dek")
    out = {}
    for k, v in raw.items():
        if not re.fullmatch(r"\d+", str(k)) or not isinstance(v, str) or not v.strip():
            raise RerenderError(f"{p}: {k!r} -> {v!r} is not a week and its dek")
        out[int(k)] = v.strip()
    return out


# =============================================================================
# reading an issue's text
# =============================================================================

NUM = re.compile(r"(?<![\w.])[-+−]?\d[\d,]*(?:\.\d+)?")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


def numbers(text: str) -> set:
    """Every number in a text, unsigned and without thousands commas
    ("1,561.80" -> "1561.80"; "+205" -> "205")."""
    out = set()
    for m in NUM.finditer(text):
        s = m.group(0).lstrip("+-−").replace(",", "").rstrip(".")
        if s:
            out.add(s)
    return out


def original_text(html_text: str) -> str:
    """The original issue's visible text: gm_pack.issue_lines (the one reader
    of an issue's text, which skips scripts, styles and SVGs)."""
    from modules import gm_pack
    return "\n".join(gm_pack.issue_lines(html_text))


class _Body(HTMLParser):
    """The re-render's prose and tables: the text inside <main>, every tag a
    break, without what is checked another way: the figures (<figure>, SVG:
    their own invariants), the power-rankings deltas (lh-delta: recounted from
    the two reports, delta_problems) and the betting tables (cell by cell
    against the original and the report, betting_check)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.main = 0
        self.depth = 0           # >0: inside a skipped element
        self.betting = 0         # inside <section id="betting-lines">: its depth
        self.out = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.out.append("\n")
        if self.depth:
            if tag not in VOID:
                self.depth += 1
            return
        if tag == "main":
            self.main += 1
        if tag == "section":
            if self.betting:
                self.betting += 1
            elif a.get("id") == "betting-lines":
                self.betting = 1
        cls = a.get("class") or ""
        if self.main and tag not in VOID and (
                tag in ("figure", "svg", "style", "script")
                or re.search(r"(?:^|\s)lh-delta(?:\s|$)", cls)
                or (tag == "table" and self.betting)):
            self.depth = 1

    def handle_startendtag(self, tag, attrs):
        self.out.append("\n")

    def handle_endtag(self, tag):
        self.out.append("\n")
        if self.depth:
            self.depth -= 1
            return
        if tag == "section" and self.betting:
            self.betting -= 1
        if tag == "main":
            self.main -= 1

    def handle_data(self, d):
        if self.main and not self.depth:
            self.out.append(d)


def body_text(html_text: str) -> str:
    p = _Body()
    p.feed(html_text)
    p.close()
    return "".join(p.out)


def betting_rows(html_text: str) -> list:
    """[{"header": "A vs B", "cells": [[header cells], [row], [row]]}] from
    the issue's betting section: hub_matchups' own reader."""
    from modules import hub_matchups as hm
    p = hm._Lines()
    p.feed(html_text)
    p.close()
    return [{"header": b["header"], "cells": [list(r) for r in b["cells"]]} for b in p.blocks]


# =============================================================================
# the checks (every week, before anything is written)
# =============================================================================

def _report_cells(report: dict) -> dict:
    """{team name: {column: the cell the report's line says}} for the week's
    betting lines (looking_ahead.matchup_previews[].betting_line): the
    numbers the draft's table was written from."""
    out = {}
    for p in ((report.get("looking_ahead") or {}).get("matchup_previews") or []):
        bl = p.get("betting_line") or {}
        for s in ("a", "b"):
            t = bl.get(f"team_name_{s}")
            if not t:
                continue
            ml = bl.get(f"moneyline_{s}")
            sp = bl.get(f"spread_{s}")
            ou = bl.get("over_under")
            out[t] = {"Spread": None if sp is None else f"{float(sp):+.1f}",
                      "Total": None if ou is None else f"{'o' if s == 'a' else 'u'}{ou:g}",
                      "Moneyline": None if ml is None else f"{int(ml):+d}",
                      "Win Prob": None if bl.get(f"win_prob_{s}") is None else f"{float(bl[f'win_prob_{s}']):.2f}%",
                      "Avg Score": (None if bl.get(f"avg_score_{s}") is None
                                    else f"{float(bl[f'avg_score_{s}']):.2f}")}
    return out


def betting_check(original: str, rerender: str, report: dict) -> tuple:
    """(problems, corrections). The re-render's betting tables, cell by cell:
    a cell the same as the original's is fine; a cell that differs is a
    CORRECTION when it is what the report's line says and the original's is
    not (weeks 1-3: the old page printed Blink-183's moneyline and average
    score as "-183" and "183"), and a problem otherwise."""
    probs, fixes = [], []
    old = {b["header"]: b["cells"] for b in betting_rows(original)}
    new = {b["header"]: b["cells"] for b in betting_rows(rerender)}
    if sorted(old) != sorted(new):
        return [f"the betting tables' matchups differ: {sorted(old)} vs {sorted(new)}"], []
    truth = _report_cells(report)
    for h in old:
        o, n = old[h], new[h]
        if len(o) != len(n) or o[0] != n[0] or [r[0] for r in o[1:]] != [r[0] for r in n[1:]]:
            probs.append(f"{h}: the betting table's shape differs from the original's "
                         f"({o[0]} / {n[0]}): an old-week shape, stopped")
            continue
        hdr = n[0]
        for ro, rn in zip(o[1:], n[1:]):
            team = rn[0]
            for col, a, b in zip(hdr[1:], ro[1:], rn[1:]):
                if a == b:
                    continue
                want = (truth.get(team) or {}).get(col)
                if want is not None and b == want and a != want:
                    fixes.append({"matchup": h, "team": team, "column": col, "original": a, "rerender": b})
                else:
                    probs.append(f"{h}: {team}'s {col} is {b!r} in the re-render and {a!r} in the original "
                                 f"(the report's line: {want!r})")
    return probs, fixes


def _corrected(cells: list, fixes: list, header: str) -> list:
    hdr = cells[0]
    out = [list(hdr)]
    for r in cells[1:]:
        r = list(r)
        for f in fixes:
            if f["matchup"] == header and f["team"] == r[0]:
                r[hdr.index(f["column"])] = f["rerender"]
        out.append(r)
    return out


def blocks_check(original: str, rerender: str, week: int, base: Path, fixes: list = ()) -> tuple:
    """(problems, line changes). The hub's Monday preview for week N+1 reads
    issue N's betting blocks (hub_matchups.newsletter_blocks): the re-render
    must give the original's paragraphs exactly, and the original's line
    except where a verified correction (betting_check) changes a cell the
    line reads."""
    from modules import hub_matchups as hm
    from modules.data_loader import MANAGER_TO_TEAM
    from modules.data_loader import CURRENT_SEASON
    from modules.season_outcomes import paired          # weeks 16-23 as the seeds pair them (12-23, bug hunt A3)
    sched = paired(CURRENT_SEASON, json.loads((base / "config" / "RECORDS.json").read_text(encoding="utf-8")),
                   json.loads((base / "config" / "SCHEDULE.json").read_text(encoding="utf-8")))
    nxt = [w for w in sched.get("weeks", []) if int(w["week"]) == int(week) + 1]
    if not nxt:
        return [f"config/SCHEDULE.json has no week {int(week) + 1}: the previews issue {week} feeds "
                "can't be checked"], []
    mus = nxt[0]["matchups"]
    try:
        old = hm.newsletter_blocks(original, mus, MANAGER_TO_TEAM, int(week))
    except hm.SummaryError as e:
        return [f"the original's betting blocks don't read: {e} (an old-week shape: stopped)"], []
    try:
        new = hm.newsletter_blocks(rerender, mus, MANAGER_TO_TEAM, int(week))
    except hm.SummaryError as e:
        return [f"the re-render's betting blocks don't read: {e}"], []
    if sorted(old) != sorted(new):
        return [f"the Monday-preview blocks name different matchups: {sorted(old)} vs {sorted(new)}"], []
    cells = {b["header"]: b["cells"] for b in betting_rows(original)}
    team = MANAGER_TO_TEAM
    probs, changes = [], []
    for k in sorted(old):
        if old[k]["paragraphs"] != new[k]["paragraphs"]:
            probs.append(f"the Monday-preview paragraphs for {k} differ from the original's")
        if old[k]["line"] != new[k]["line"]:
            hdr = [h for h in cells if {x.strip() for x in re.split(r"\s+vs\.?\s+", h)} == {team[k[0]], team[k[1]]}]
            fixed = hm.newsletter_line(_corrected(cells[hdr[0]], fixes, hdr[0])) if hdr else None
            if fixed == new[k]["line"]:
                changes.append({"pair": list(k), "original": old[k]["line"], "rerender": new[k]["line"]})
            else:
                probs.append(f"the Monday-preview line for {k} is {new[k]['line']!r}, the original's "
                             f"{old[k]['line']!r}, and no verified correction explains it")
    return probs, changes


def delta_problems(rerender: str, report: dict, prev_report) -> list:
    """The power-rankings deltas (lh-delta) recounted from the two reports:
    title odds this week minus last week's report, one decimal; "steady"
    within a point (or in week 1, with no report before)."""
    from modules import nl_figures as nf
    from modules.data_loader import MANAGER_TO_TEAM
    now = {p["manager"]: p.get("title_odds") for p in report.get("power_rankings") or []}
    was = {p["manager"]: p.get("title_odds") for p in (prev_report or {}).get("power_rankings") or []}
    by_team = {MANAGER_TO_TEAM[m]: m for m in now}
    rows = re.findall(r'<span class="nl-rank__name">([^<]+)</span>.*?<span class="lh-delta lh-delta--(\w+)">([^<]*)</span>',
                      rerender, re.S)
    out = []
    n_delta = len(re.findall(r'class="lh-delta lh-delta--', rerender))
    if n_delta != len(rows):
        out.append(f"{n_delta} power-rankings deltas, {len(rows)} read with their team")
    for name, kind, text in rows:
        m = by_team.get(_html.unescape(name))
        if m is None:
            out.append(f"the delta for {name!r} names no team")
            continue
        if m not in was or was[m] is None or now.get(m) is None:
            if kind != "flat":
                out.append(f"{name}'s delta {text!r} has no earlier report to count from")
            continue
        d = float(now[m]) - float(was[m])
        want = ("steady" if abs(d) <= 1.0 + 1e-9 else
                f"▲ {nf.p1(d)}" if d > 0 else f"▼ {nf.p1(-d)}")
        if text.strip() != want:
            out.append(f"{name}'s delta is {text!r}; the two reports give {want!r} ({d:+.3f})")
    return out


def number_problems(original: str, rerender: str) -> list:
    """Numbers in the re-render's prose and tables that the original's text
    doesn't have."""
    have = numbers(original_text(original))
    miss = sorted(numbers(body_text(rerender)) - have, key=lambda s: (len(s), s))
    return [f"the number {n} is in the re-render's prose or tables and not in the original issue" for n in miss]


def dek_number_problems(dek: str, original: str) -> list:
    have = numbers(original_text(original))
    return [f"the dek's number {n} is not in the original issue" for n in sorted(numbers(dek) - have)]


def table_problems(rerender: str, base: Path) -> list:
    from modules import published_tables as pt
    from modules.data_loader import CURRENT_SEASON
    findings, _unchecked = pt.check_document(rerender, pt.load_context(base, CURRENT_SEASON))
    return [f"table check: {f}" for f in findings]


def font_problems(rerender: str) -> list:
    from modules.hub_v2 import fonts
    return [f"no hub font draws {u}" for u in fonts.audit({"page": rerender})["uncovered"]]


class _Paras(HTMLParser):
    """The original issue's paragraphs: the text of every <p> (scripts,
    styles and SVGs aside)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.p, self.skip, self.buf, self.out = 0, 0, [], []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "svg"):
            self.skip += 1
        if tag == "p":
            self.p += 1
            self.buf = []

    def handle_endtag(self, tag):
        if tag in ("script", "style", "svg") and self.skip:
            self.skip -= 1
        if tag == "p" and self.p:
            self.p -= 1
            x = " ".join("".join(self.buf).replace("\u200b", "").split())
            if x:
                self.out.append(x)

    def handle_data(self, d):
        if self.p and not self.skip:
            self.buf.append(d)


def _plain(s: str) -> str:
    from modules import newsletter_md as md
    x = _html.unescape(re.sub(r"<[^>]+>", "", md.strip_markdown_formatting(s)))
    return " ".join(x.replace("\u200b", "").split())


def paragraph_check(original: str, rerender: str, draft_text: str) -> tuple:
    """(problems, {heading: [the original's paragraphs it took]}). Every
    paragraph of the original is in the re-render's text (gm_pack.issue_lines,
    what the GM reads), except those in a block the re-render dropped (the 4d
    cut blocks of this week's draft), which are listed."""
    from modules import gm_pack, newsletter_page as npg
    p = _Paras()
    p.feed(original)
    p.close()
    have = " ".join(" ".join(gm_pack.issue_lines(rerender)).split())
    blocks = []
    for _n, _h, c in npg.sections_of(npg.strip_dek(draft_text)):
        blocks += npg.cut_blocks(c)[1]
    texts = [(h, _plain(" ".join(body.split()))) for h, body in blocks]
    out, dropped = [], {}
    for para in p.out:
        if para in have:
            continue
        home = [h for h, txt in texts if para in txt]
        if home:
            dropped.setdefault(home[0], []).append(para)
        else:
            out.append(f"the original's paragraph \"{para[:80]}...\" is not in the re-render and in no "
                       "dropped block")
    return out, dropped


def dropped_tables(original: str, rerender: str) -> list:
    """The headings of the original's tables the re-render doesn't have (the
    Stats Corner panels and the cut blocks' tables)."""
    from modules import published_tables as pt

    def heads(doc):
        return [pt._heading_before(t) or "(no heading)" for t in pt.parse(doc).find_all("table")]
    new = heads(rerender)
    out = []
    for h in heads(original):
        if h in new:
            new.remove(h)
        else:
            out.append(h)
    return out


def check_week(week: int, original: str, rerender: str, dek: str, base: Path, *, report: dict,
               prev_report=None, draft_text: str = None) -> dict:
    """{"problems", "corrections", "line_changes", "dropped_paragraphs",
    "dropped_tables"} for week N's re-render; it may be archived when
    problems is []."""
    from modules import newsletter_page as npg
    if draft_text is None:
        raise RerenderError(f"issue {week}: the paragraph check needs the draft")
    out = [f"the dek: {p}" for p in npg.dek_problems(dek, week)]
    out += dek_number_problems(dek, original)
    bp, fixes = betting_check(original, rerender, report)
    out += bp
    kp, changes = blocks_check(original, rerender, week, base, fixes)
    out += kp
    out += delta_problems(rerender, report, prev_report)
    out += number_problems(original, rerender)
    out += table_problems(rerender, base)
    out += font_problems(rerender)
    n = len(rerender.encode("utf-8"))
    if n >= MAX_BYTES:
        out.append(f"the page is {n:,} bytes: at most {MAX_BYTES:,}")
    pp, dropped = paragraph_check(original, rerender, draft_text)
    out += pp
    if re.search(r"\blore\s*:", rerender, re.I):
        out.append("a lore reference survived into the page")
    return {"problems": out, "corrections": fixes, "line_changes": changes, "dropped_paragraphs": dropped,
            "dropped_tables": dropped_tables(original, rerender)}


# =============================================================================
# the render
# =============================================================================

def original_of(base: Path, idx: dict, week: int) -> tuple:
    """(the original issue's record, its HTML): the entry's "original" when
    the week was re-rendered, else the entry. RAISES when not archived."""
    from modules import hub_archive
    hit = [e for e in idx.get("issues", []) if int(e["week"]) == int(week)]
    if not hit:
        raise RerenderError(f"issue {week} is not in the archive (output/hub_archive/index.json): "
                            "only an archived issue is re-rendered")
    rec = hit[0].get("original") or hit[0]
    p = hub_archive.archive_dir(base) / rec["plain"]
    raw = p.read_bytes() if p.is_file() else None
    if raw is None or hub_archive.sha256(raw) != rec["sha256"]:
        raise RerenderError(f"{p} is missing or changed: the original issue {week} can't be read")
    return rec, raw.decode("utf-8")


def render_week(week: int, *, base: Path, dek: str, data, previous: dict, gen=None,
                echo=print) -> tuple:
    """(html, info) for issue N re-rendered. info: {"dropped", "figures", "dek",
    "potw"}."""
    from modules import newsletter_page as npg, newsletter_md as md
    gen = gen or _generator()
    draft = base / "assets" / f"WEEK{int(week)}_DRAFT.md"
    rep = base / "output" / f"stats_report_week{int(week)}.json"
    helmet = base / "assets" / "helmet.png"
    for p in (draft, rep, helmet):
        if not p.is_file():
            raise RerenderError(f"{p} is missing: issue {week} can't be re-rendered")
    report = json.loads(rep.read_text(encoding="utf-8"))
    rw = (report.get("metadata") or {}).get("week")
    if rw is None or int(rw) != int(week):
        raise RerenderError(f"{rep.name} is week {rw}, not week {week}")
    if "figures" in report:
        raise RerenderError(f"{rep.name} has a figures block: issue {week} was built in the new design, "
                            "not re-rendered")
    text = gen.strip_draft_comments(draft.read_text(encoding="utf-8"))
    text = text.replace("—", "--").replace("–", "--")
    md.reset_counters()
    md.set_team_names(report)
    helmet_uri = gen.image_to_base64(str(helmet))
    if not helmet_uri:
        raise RerenderError(f"{helmet} could not be read")
    winner = gen.potw_winner(text, report)
    potw = gen.resolve_potw_image(winner, None, potw_dir=base / "assets" / "headshots", echo=echo)
    info = {}
    html = npg.render_issue(text, report, week=int(week), legacy=True, dek=dek, helmet_uri=helmet_uri,
                            potw_uri=gen.image_to_base64(potw) if potw else None, base=base,
                            data=data, previous=previous, info=info)
    info["potw"] = {"winner": winner, "photo": Path(potw).name if potw else None}
    info["text"] = text
    return html, info


def run(base_path=".", *, weeks: list, dry_run: bool, replace: bool = False, deks_path=None,
        preview_dir=None, data=None, echo=print, now=None) -> dict:
    """The re-render run (module doc). Returns {"weeks": {N: {...}}, "wrote": [weeks]}.
    RAISES RerenderError when any week has a problem: nothing is written then."""
    from modules import hub_archive, nl_figures as nf
    base = Path(base_path).resolve()
    if deks_path is not None and not dry_run:
        raise RerenderError("--deks is for a dry run: the archive takes its deks from "
                            f"{DEKS_RELPATH} (league state)")
    deks = load_deks(Path(deks_path) if deks_path is not None else base / DEKS_RELPATH)
    missing = [w for w in weeks if w not in deks]
    if missing:
        raise RerenderError(f"no approved dek for issue(s) {missing} in the deks file")
    if preview_dir is not None:
        pd_ = Path(preview_dir).resolve()
        if pd_ == (base / "output").resolve() or (base / "output").resolve() in pd_.parents:
            raise RerenderError(f"--preview-dir {preview_dir}: never under output/ (the archive and the "
                                "issues as sent live there); use _to_delete\\<job>\\")
    idx = hub_archive.load_index(base)
    hub_archive.verify(base)
    if data is None:
        from modules.data_loader import load_all_data
        data = load_all_data(base)
    gen = _generator()
    done, out, prev_html = {}, {}, {}
    for w in weeks:
        if w - 1 in prev_html:
            previous = nf.previous_from_html(w - 1, prev_html[w - 1])
        else:
            previous = nf.previous_issue(base, w)
        rec, original = original_of(base, idx, w)
        html, info = render_week(w, base=base, dek=deks[w], data=data, previous=previous, gen=gen, echo=echo)
        prev_html[w] = html
        report = json.loads((base / "output" / f"stats_report_week{w}.json").read_text(encoding="utf-8"))
        pp = base / "output" / f"stats_report_week{w - 1}.json"
        prev_report = json.loads(pp.read_text(encoding="utf-8")) if w > 1 and pp.is_file() else None
        if w > 1 and prev_report is None:
            raise RerenderError(f"{pp} is missing: issue {w}'s power-rankings deltas can't be recounted")
        chk = check_week(w, original, html, deks[w], base, report=report, prev_report=prev_report,
                         draft_text=info["text"])
        probs = chk["problems"]
        b = html.encode("utf-8")
        cur = [e for e in idx["issues"] if int(e["week"]) == w][0]
        state = ("new" if "original" not in cur else
                 "identical" if cur["sha256"] == hub_archive.sha256(b) else "differs")
        if state == "differs" and not replace:
            probs.append(f"issue {w} was already re-rendered ({cur['sha256'][:12]}, "
                         f"{cur.get('rerendered_at')}) and this one is {hub_archive.sha256(b)[:12]}: "
                         "pass --replace to move the archive to it")
        out[w] = {"bytes": len(b), "sha256": hub_archive.sha256(b), "original_bytes": rec["bytes"],
                  "original_enc_bytes": rec["enc_bytes"], "dropped": info["dropped"],
                  "figures": info["figures"], "picks": info["picks"], "previous": previous.get("note"), "potw": info["potw"],
                  "archive": state, "problems": probs, "corrections": chk["corrections"],
                  "line_changes": chk["line_changes"],
                  "dropped_paragraphs": {h: len(v) for h, v in chk["dropped_paragraphs"].items()},
                  "dropped_tables": chk["dropped_tables"]}
        done[w] = b
        echo(f"Issue {w}: {len(b):,} bytes (the original {rec['bytes']:,}); figures "
             f"{', '.join(info['figures']) or 'none'}; dropped {len(info['dropped'])} block(s)"
             + (f"; {len(probs)} PROBLEM(S)" if probs else "; checks pass"))
        for f in chk["corrections"]:
            echo(f"  CORRECTION: {f['matchup']}, {f['team']}'s {f['column']}: the original printed "
                 f"{f['original']!r}; the report's line and the re-render {f['rerender']!r}")
        for c in chk["line_changes"]:
            echo(f"  MONDAY-PREVIEW LINE ({' v '.join(c['pair'])}): {c['original']!r} -> {c['rerender']!r} "
                 "(the correction above)")
        for p in probs:
            echo(f"  PROBLEM: {p}")
    if preview_dir is not None:                     # scratch, to look at: written even when a check fails
        pd_ = Path(preview_dir)
        pd_.mkdir(parents=True, exist_ok=True)
        for w, b in done.items():
            (pd_ / f"WEEK{w}_rerender.html").write_bytes(b)
        echo(f"Wrote {len(done)} preview(s) to {pd_}.")
    if any(r["problems"] for r in out.values()):
        bad = [w for w, r in out.items() if r["problems"]]
        raise RerenderError(f"issue(s) {bad} failed a check: nothing was written to the archive")
    wrote = []
    if not dry_run:
        from modules import hub_publish
        terms = hub_publish.scan_terms(base)
        for w in weeks:
            r = hub_archive.rerender_issue(base, w, done[w], dek=deks[w], design=DESIGN, avoid=terms,
                                           replace=replace, now=now)
            e = r["entry"]
            if r["wrote"]:
                wrote.append(w)
            echo(f"Issue {w}: {'archived the re-render' if r['wrote'] else r['why']} -- {e['plain']}, "
                 f"encrypted {e['enc']} {e['enc_bytes']:,} bytes ({e['enc_size_text']}); the original "
                 f"{e['original']['plain']} kept.")
        hub_archive.verify(base)
    else:
        echo("Dry run: nothing written to the archive.")
    return {"weeks": out, "wrote": wrote}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--weeks", required=True, help="the issues to re-render, e.g. 1-6")
    ap.add_argument("--dry-run", action="store_true", help="render and check; write nothing to the archive")
    ap.add_argument("--replace", action="store_true",
                    help="move a week already re-rendered to this re-render (the original is never replaced)")
    ap.add_argument("--preview-dir", default=None,
                    help="also write each re-render here as WEEK<N>_rerender.html (never under output/)")
    ap.add_argument("--deks", default=None, help="a deks file other than assets/ARCHIVE_DEKS.json (dry run only)")
    ap.add_argument("--base-path", default=".")
    a = ap.parse_args(argv)
    from modules import hub_archive, hub_publish
    try:
        run(a.base_path, weeks=parse_weeks(a.weeks), dry_run=a.dry_run, replace=a.replace,
            deks_path=a.deks, preview_dir=a.preview_dir)
    except (RerenderError, hub_archive.ArchiveError, hub_publish.PublishError) as e:
        print(f"REFUSED: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
