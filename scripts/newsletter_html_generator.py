"""newsletter_html_generator.py -- Step 9: the weekly issue's HTML from its draft.

The page itself is modules/newsletter_page.render_issue (NL1, 12-07: the
hub's design, the report's figures, a dek and an optional pull quote); the
draft's markdown reader is modules/newsletter_md. This script is the gate
and the publish step around them:

  - refuses a draft missing a section, carrying a 4d cut block, missing its
    dek (from issue 7), or with a pull quote that may not run (s.3);
  - resolves the Player of the Week photo from the headshot library;
  - writes the page, then the table check, the keepability snapshot and the
    calibration log (each skipped by --no-log).

Usage:
  python scripts/newsletter_html_generator.py --input assets/WEEK7_DRAFT.md --output output/WEEK7_NEWSLETTER.html --helmet assets/helmet.png --stats-report output/stats_report_week7.json
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
from pathlib import Path
from typing import List, Tuple, Optional

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from modules import newsletter_shape as _shape
from modules import newsletter_page as _page
from modules.data_loader import (
    MANAGER_TO_TEAM as _CFG_MANAGER_TO_TEAM,
    MANAGERS,
    LEAGUE_NAME, LEAGUE_NAME_SHORT,
)
# The draft's markdown reader moved to modules/newsletter_md (NL1); its names
# stay importable from here (the tests and older callers use them).
from modules.newsletter_md import (  # noqa: F401
    _MANAGER_ALT, _MANAGER_BY_LOWER, _TEAM_NAMES, set_team_names, _team_alt, scoreboard_header,
    versus_header, MANAGER_TO_TEAM, names_match, strip_markdown_formatting, parse_markdown_table,
    parse_paginated_table, is_table_separator, parse_betting_line, parse_all_betting_lines,
    build_betting_table_from_data, parse_section, parse_section_parts, KEEPER_WATCH_HEADER, BOLD_HEADER,
    lift_block, keeper_watch_summary_html, parse_report_cards, parse_looking_ahead, parse_newsletter,
    mark_season_joins, keeper_watch_nba_lines, reset_counters,
)

PODIUM_GONE = "--podium: the podium left the issue (Nick, 12-07). Drop --podium from the command."


# -------------------------
# Image handling
# -------------------------

def image_to_base64(path: str) -> Optional[str]:
    """Convert an image file to base64 data URI."""
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode("utf-8")
        ext = Path(path).suffix.lower()
        mime = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".webp": "image/webp",
        }.get(ext, "image/png")
        return f"data:{mime};base64,{data}"
    except Exception:
        return None


# The Player of the Week photo comes from the league's one headshot library
# (modules/headshots, task 40a): assets/headshots/<winner-slug>.webp. The old
# weekly folder assets/potw/ is retired.
POTW_DIR = Path(__file__).resolve().parent.parent / "assets" / "headshots"
POTW_EXTS = (".webp", ".png", ".jpg", ".jpeg")      # the library is .webp; an explicit --potw may be any


class PotwImageMismatch(SystemExit):
    """--potw names a file for a different player than this week's winner."""


from modules.headshots import player_slug  # noqa: E402 -- the one slug rule (task 40a)


def potw_winner(markdown_text: str, stats_report: Optional[dict]) -> Optional[str]:
    """This week's Player of the Week: the stats report's winner, else the
    draft's "Player of the Week: Name" line."""
    w = ((stats_report or {}).get("player_of_week") or {}).get("winner") or {}
    if w.get("player_name"):
        return str(w["player_name"])
    m = re.search(r"Player of the Week:\s*([^(\n*]+)", markdown_text.replace("**", ""))
    return m.group(1).strip() if m else None


def resolve_potw_image(winner: Optional[str], explicit: Optional[str] = None,
                       potw_dir: Path = POTW_DIR, echo=print) -> Optional[str]:
    """The photo for THIS week's winner, or None -- never another player's.

    The page used to take --potw assets/potw.png every week: a fixed file
    from 2025-12-01, so week 1 showed Luka Don\u010di\u0107 beside Tyrese Maxey.
    Now the photo is the headshot library's assets/headshots/<player-slug>.webp
    (task 40a), supplied by Nick through scripts/headshots.py. No file: his initials in the circle, and one line saying so.
    An explicit --potw must be named for the winner, or this REFUSES."""
    if explicit:
        if not winner:
            raise PotwImageMismatch(f"--potw {explicit}: this week's Player of the Week is "
                                    "unknown, so the photo cannot be checked -- refusing")
        if player_slug(Path(explicit).stem) != player_slug(winner):
            raise PotwImageMismatch(
                f"--potw {explicit} is not this week's Player of the Week ({winner}): "
                f"the file must be named {player_slug(winner)}.png (or .jpg/.jpeg/.webp). "
                "Refusing -- the page never shows another player's photo.")
        return explicit
    if not winner:
        echo("  Player of the Week photo: no winner found, so no photo (his initials)")
        return None
    for ext in POTW_EXTS:
        f = Path(potw_dir) / f"{player_slug(winner)}{ext}"
        if f.is_file():
            return str(f)
    echo(f"  Player of the Week photo: none for {winner} "
         f"({Path(potw_dir).name}/{player_slug(winner)}.webp) -- his initials instead; add one with "
         f"python scripts\\headshots.py add <file> \"{winner}\"")
    return None


def generate_html(
    title: str,
    subtitle: str,
    sections: List[Tuple[str, str]],
    helmet_base64: Optional[str] = None,
    potw_base64: Optional[str] = None,
    podium_base64: Optional[str] = None,
    stats_report: Optional[dict] = None,
    data_dir: Optional[Path] = None,
    config_dir: Optional[Path] = None,
    historical_dir: Optional[Path] = None,
    week: Optional[int] = None,
    dek: Optional[str] = None,
) -> str:
    """The issue's HTML from parsed sections [(heading, content)] (NL1: the
    page is modules/newsletter_page; this keeps the old entry point). A
    section is numbered by the template's name, else by its place. The
    podium is gone (Nick, 12-07): podium_base64 is ignored."""
    names = {name.lower(): n for n, name in required_sections()}
    secs = []
    for i, (h, c) in enumerate(sections, 1):
        num = names.get(h.lower(), 7 if "playoff championship odds" in h.lower() else i)
        secs.append((num, h, c))
    if stats_report:
        set_team_names(stats_report)
    if week is None:
        week = ((stats_report or {}).get("metadata") or {}).get("week")
        if week is None:
            m = re.search(r"\bWeek (\d+)", subtitle or "")
            week = int(m.group(1)) if m else None
    return _page.render_page(title, secs, report=stats_report, week=week, dek=dek, helmet_uri=helmet_base64,
                             potw_uri=potw_base64,
                             pub=_page.publish_date(week, _page.load_schedule()),
                             glance=(stats_report or {}).get("glance"))


# -------------------------
# Main
# -------------------------

def build_newsletter_html(
    markdown_text: str,
    output_path: str,
    helmet_path: Optional[str] = None,
    potw_path: Optional[str] = None,
    podium_path: Optional[str] = None,
    stats_report_path: Optional[str] = None,
    potw_dir: Optional[Path] = None,
    *,
    week: Optional[int] = None,
    legacy: bool = False,
) -> str:
    """Build the issue from its draft (modules/newsletter_page.render_issue).
    potw_path: an explicit Player of the Week photo, which must be named for
    the winner; None looks in the headshot library (resolve_potw_image).
    No podium (Nick, 12-07): a podium_path REFUSES."""
    if podium_path:
        raise SystemExit(PODIUM_GONE)
    reset_counters()
    # Lore tags (<!--lore:id-->) are for the claim check, not readers -- and
    # not for anyone viewing source either: the repo is public, the lore
    # file is not, and an entry id like "myth-garrett-title-drought" gives
    # the entry away. Every HTML comment in the draft goes, not only
    # well-formed tags, so a mistyped one can't slip through.
    markdown_text = strip_draft_comments(markdown_text)
    markdown_text = markdown_text.replace('\u2014', '--').replace('\u2013', '--')

    stats_report = None
    if stats_report_path and os.path.exists(stats_report_path):
        with open(stats_report_path, 'r', encoding='utf-8') as f:
            stats_report = json.load(f)
    set_team_names(stats_report)

    helmet_uri = image_to_base64(helmet_path)
    potw_path = resolve_potw_image(potw_winner(markdown_text, stats_report), potw_path,
                                   potw_dir=potw_dir or POTW_DIR)
    potw_uri = image_to_base64(potw_path)

    # The project root comes from the STATS REPORT's path (it lives in
    # output/): the page reads config/SCHEDULE.json from there (the kicker's
    # date). A --stats-report outside a project REFUSES (10-14: a base with no
    # config/ or data/ once built a complete-looking page from nothing).
    root = Path(__file__).resolve().parent.parent
    sr_path = Path(stats_report_path).resolve() if stats_report_path else None
    if sr_path:
        project_root = sr_path.parent.parent
        missing_dirs = [d for d in (project_root / "data", project_root / "config") if not d.exists()]
        if missing_dirs:
            raise SystemExit(
                "cannot resolve the project directories from --stats-report.\n"
                f"  --stats-report: {sr_path}\n"
                f"  implies project root: {project_root}\n"
                + "".join(f"  missing: {d}\n" for d in missing_dirs)
                + "  Pass a stats report that sits in the project's output/ directory, or omit "
                  "--stats-report.")
        root = project_root

    if week is None:
        week = ((stats_report or {}).get("metadata") or {}).get("week")
    if week is None:
        _t, sub, _s = parse_newsletter(markdown_text)
        m = re.search(r"\bWeek (\d+)", sub or "")
        week = int(m.group(1)) if m else None

    html = _page.render_issue(markdown_text, stats_report, week=week, legacy=legacy,
                              helmet_uri=helmet_uri, potw_uri=potw_uri, base=root)

    if re.search(r"\blore\s*:", html, re.I):
        raise ValueError("a lore reference survived into the published HTML "
                         "-- refusing to write it")
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)

    return output_path


def strip_draft_comments(text: str) -> str:
    """Remove every HTML comment from a draft (lore tags live in them)."""
    return re.sub(r"<!--[\s\S]*?-->", "", text)


def required_sections() -> List[Tuple[int, str]]:
    """The sections a complete newsletter has, READ FROM THE TEMPLATE.

    Derived rather than typed. A hand-written list here would be a second
    copy of the template's section order, free to drift from it -- the same
    shape as every other bug this project has had to chase down.
    """
    tpl = Path(__file__).parent.parent / "templates" / "newsletter_template.md"
    text = tpl.read_text(encoding="utf-8")
    found = re.findall(r"^## \*\*(\d+)\.\s*(.+?)\*\*\s*$", text, re.M)
    if not found:
        raise SystemExit(f"cannot read the section list from {tpl}")
    return [(int(n), name.strip()) for n, name in found]


def check_sections_complete(markdown_text: str) -> None:
    """Refuse to build a newsletter that is missing sections.

    10-14: a draft holding sections 1-8 built a polished 1.7MB page. The
    table check reported 0 findings, the claim check 2 trivial ones, and
    nothing anywhere said that Around the NBA and Rumor Mill were simply
    absent. A page that is 80% of a newsletter must not look like a whole
    one, so this raises instead of warning, and there is no override.

    Matched on section NUMBER, never on name. The names change: the
    template's own postseason addendum renames section 7 from "Power
    Rankings" to "Playoff Championship Odds" from week 16 onward, and the
    published WEEK21 draft uses that name. Gating on names refused a
    newsletter that had actually shipped.
    """
    required = required_sections()
    pattern = re.compile(r"^#{1,3}\s*\*?\*?(\d+)\.\s+[^*\n]+\*?\*?\s*$", re.M)
    have = {int(n) for n in pattern.findall(markdown_text)}
    missing = [(n, name) for n, name in required if n not in have]
    if missing:
        lines = "\n".join(
            f"    {n}. {name} (or its postseason name)" for n, name in missing)
        raise SystemExit(
            f"draft is incomplete -- refusing to build.\n"
            f"  missing {len(missing)} of {len(required)} sections:\n"
            f"{lines}\n"
            f"  Draft them first. A partial draft renders as a finished page."
        )


CUT_HEADING = re.compile(
    r"^\*\*\s*(" + "|".join(re.escape(h) for h in _shape.CUT_DRAFT_HEADINGS) + r")\b[^*]*\*\*:?\s*$",
    re.M | re.I)


def check_cut_blocks(markdown_text: str) -> None:
    """Refuse a draft that still carries a block 4d cut (newsletter_shape.
    CUT_DRAFT_HEADINGS): Projected Finish Distribution, Money and Exposure,
    the four season tables, Top Available Free Agents, Keeper Watch, Free
    Agent Targets. Like check_sections_complete, there is no override: the
    page would render it as an ordinary heading and paragraphs."""
    found = sorted({m.group(1) for m in CUT_HEADING.finditer(markdown_text)}, key=str.lower)
    if found:
        raise SystemExit(
            "draft carries block(s) the newsletter no longer has -- refusing to build.\n"
            f"  {', '.join(found)}\n"
            "  4d (NEWSLETTER_REVIEW 2026-11-25): the finish table and Money and Exposure are on\n"
            "  the hub; the season tables, free agents and free-agent targets too; Keeper Watch\n"
            "  is cut. Delete them from the draft (templates/newsletter_template.md).")


def _read_report(path) -> Optional[dict]:
    if not path or not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def issue_week(draft_path: str, report: Optional[dict]) -> Optional[int]:
    """The issue's number: the stats report's week, else the draft's name
    (WEEKN_DRAFT.md); None when neither says."""
    w = ((report or {}).get("metadata") or {}).get("week")
    if w is not None:
        return int(w)
    m = re.search(r"WEEK(\d+)_DRAFT", os.path.basename(str(draft_path)))
    return int(m.group(1)) if m else None


DEK_FROM_ISSUE = 7


def check_dek(markdown_text: str, week: Optional[int]) -> None:
    """Refuse a draft whose dek can't run (NL1 s.3): missing from issue 7 on
    (as check_sections_complete refuses a missing section), over 30 words,
    more than one sentence, or carrying a lore tag. Read before the lore tags
    are stripped, so a tag in the dek is seen."""
    bad = _page.dek_problems(_page.dek_of(markdown_text), week, required_from=DEK_FROM_ISSUE)
    n = len(_page.DEK_RE.findall(markdown_text))
    if n > 1:                                     # issues 7 and 8 printed two
        bad = list(bad) + [f"the draft has {n} **Dek:** lines, not 1: keep the one under the title lines"]
    if bad:
        raise SystemExit("the dek can't run -- refusing to build.\n" + "".join(f"  {b}\n" for b in bad)
                         + "  The dek is the issue's one-sentence summary, under the title lines, "
                           "written last (templates/newsletter_template.md).")


def check_pull_quote(markdown_text: str, report: Optional[dict]) -> None:
    """Refuse a draft whose pull quote may not run (NL1 s.3): two of them, one
    outside Section 1, one not word for word in its matchup's paragraphs, or
    any when the report's pull_quote_allowed is false (the previous issue had
    one). A draft with none passes."""
    allowed = (report or {}).get("pull_quote_allowed") if report is not None else None
    bad = _page.pull_quote_problems(strip_draft_comments(markdown_text), allowed)
    if bad:
        raise SystemExit("the pull quote can't run -- refusing to build.\n" + "".join(f"  {b}\n" for b in bad)
                         + "  Fix the draft, or delete the **Pull quote:** line (it is optional).")


def main():
    ap = argparse.ArgumentParser(description="Generate an HTML newsletter from a markdown draft.")
    ap.add_argument("--input", required=True, help="Path to the markdown draft.")
    ap.add_argument("--output", required=True, help="Output HTML path.")
    ap.add_argument("--helmet", default=None, help="Optional helmet/logo image.")
    ap.add_argument("--potw", default=None,
                    help="Player of the Week photo. Normally omitted: the page uses "
                         "the headshot library's assets/headshots/<winner-slug>.webp when it "
                         "exists and his initials "
                         "otherwise. A path given here must be named for this week's winner, "
                         "or the build refuses.")
    ap.add_argument("--podium", default=None, help="Removed (Nick, 12-07): passing it refuses.")
    ap.add_argument("--stats-report", default=None,
                    help="Path to stats_report_weekN.json: the figures, the glance tiles, the score "
                         "cards and the pull-quote rule come from it.")
    ap.add_argument("--no-log", action="store_true",
                    help="a preview build: write the page but do not log its betting lines "
                         "to data/calibration/published_lines.json (this step is what "
                         "publishes them)")
    
    args = ap.parse_args()
    if args.podium:
        raise SystemExit(PODIUM_GONE)

    with open(args.input, "r", encoding="utf-8") as f:
        markdown_text = f.read()

    # Gate: every section present, before anything is rendered. Placed in
    # main() and not in build_newsletter_html(), which tests call with
    # deliberately partial drafts.
    check_sections_complete(markdown_text)
    check_cut_blocks(markdown_text)
    report = _read_report(getattr(args, "stats_report", None))
    week = issue_week(args.input, report)
    check_dek(markdown_text, week)
    check_pull_quote(markdown_text, report)

    out = build_newsletter_html(
        markdown_text, args.output, args.helmet, args.potw,
        stats_report_path=getattr(args, 'stats_report', None), week=week,
    )
    print(f"Built HTML newsletter: {out} ({os.path.getsize(out)} bytes)")
    print(claim_check_status(args.input))
    status = table_check(out)
    # The keepability snapshot first: a week already published with
    # different numbers STOPS the build (exit 1) before anything else is
    # logged as published (Nick, 10-30).
    snap = publish_keepability_snapshot(getattr(args, "stats_report", None),
                                        sendable=status == 0, preview=args.no_log)
    if snap.get("conflict"):
        print("STOPPED: this week's keeper watch was already published with different "
              "numbers. Nothing was logged. Find out what changed since it was published "
              f"(the published file: {snap.get('path')}).")
        return 1
    log_published_lines(getattr(args, "stats_report", None), sendable=status == 0,
                        preview=args.no_log)
    return status


def log_published_lines(stats_report_path, *, sendable: bool, preview: bool = False) -> dict:
    """E1: append this week's lines to the calibration log -- AT PUBLISH.

    Called only after the page has been written (build_newsletter_html raises
    first otherwise, so a failed write logs nothing). The records were built
    by Step 6 and travel in the stats report's metadata.published_lines with
    their line_key; their identity is that key, so building the page twice
    logs once. Refuses -- logs nothing, says why -- for a preview (--no-log),
    a page the table check says not to send, and a report Step 6 did not mark
    publishable (--dry-run, --repro, --fast, or a report from before the mark
    existed): the guard Step 6 used to apply to its own append.

    Returns {"logged": int, "skipped": int, "why_not": str|None}."""
    def no(why):
        print(f"calibration log: NOT written -- {why}")
        return {"logged": 0, "skipped": 0, "why_not": why}
    if not stats_report_path:
        return no("no --stats-report, so no lines to log; this week's lines are not in the "
                  "record until the page is built with one")
    if preview:
        return no("--no-log (a preview build)")
    if not sendable:
        return no("the table check says not to send this page; fix it and build again")
    sr_path = Path(stats_report_path).resolve()
    with open(sr_path, "r", encoding="utf-8") as f:
        meta = (json.load(f).get("metadata") or {})
    if meta.get("publishable") is not True:
        mode = meta.get("run_mode") or "unmarked (a report from before Step 9 logged)"
        return no(f"the stats report is not publishable (Step 6 run mode: {mode}); "
                  "regenerate it with a normal Step 6 run")
    lines = list(meta.get("published_lines") or [])
    src = (meta.get("lines") or {})
    if src.get("source") == "closing":
        # 5g s.7: the issue printed Monday's closing line, which the closing
        # run already logged (source "closing"): nothing new to log
        if lines:
            return no(f"the report prints week {src.get('week')}'s closing line but carries "
                      f"{len(lines)} line record(s) of its own: rebuild it with Step 6")
        print(f"calibration log: the issue printed week {src.get('week')}'s closing line (already logged)")
        return {"logged": 0, "skipped": 0, "why_not": None, "closing": True}
    if not lines:
        return no("the stats report carries no published lines")
    from modules import calibration_log as cal
    from modules.league_clock import league_now
    # 5g s.2b: published_at on the league clock with its offset (it was naive
    # local time); a weekly-build line published at or after its week's first
    # tip is marked so (calibration_log.AFTER_FIRST_TIP): the curve leaves it out
    now = league_now()
    stamp = now.isoformat(timespec="seconds")
    root = sr_path.parent.parent
    tip_of = cal.tip_resolver(root)
    for r in lines:
        r.setdefault("published_at", stamp)
        if r.get("source") == cal.WEEKLY_BUILD and not r.get(cal.AFTER_FIRST_TIP):
            r[cal.AFTER_FIRST_TIP] = (cal.as_of_instant(r["published_at"], "published_at")
                                      >= tip_of(r.get("season"), int(r["week"])))
    wrote = cal.append(lines, root)
    print(f"calibration log: {wrote['added']} line(s) logged to {wrote['path']}"
          + (f" ({wrote['skipped']} already there)" if wrote["skipped"] else ""))
    return {"logged": wrote["added"], "skipped": wrote["skipped"], "why_not": None}


def publish_keepability_snapshot(stats_report_path, *, sendable: bool, preview: bool = False) -> dict:
    """Keepability v3's weekly snapshot, data/keepability/<season>_weekNN.json
    -- AT PUBLISH, under the same guards as the calibration log: not for a
    preview (--no-log), a page the table check says not to send, or a report
    Step 6 did not mark publishable. Written once: a published week's file is
    never rewritten (keepability_v3.publish_snapshot). Next week's summary
    reads it for who crossed the line, and next offseason the real keeper
    decisions are scored against it.

    Returns {"wrote": bool, "conflict": bool, "why_not": str|None, "path": str|None};
    conflict: the week was already published with different numbers -- the
    caller stops the build with a non-zero exit."""
    def no(why):
        print(f"keepability snapshot: NOT written -- {why}")
        return {"wrote": False, "conflict": False, "why_not": why, "path": None}
    if not stats_report_path:
        return no("no --stats-report")
    if preview:
        return no("--no-log (a preview build)")
    if not sendable:
        return no("the table check says not to send this page; fix it and build again")
    sr_path = Path(stats_report_path).resolve()
    with open(sr_path, "r", encoding="utf-8") as f:
        report = json.load(f)
    meta = report.get("metadata") or {}
    if meta.get("publishable") is not True:
        mode = meta.get("run_mode") or "unmarked"
        return no(f"the stats report is not publishable (Step 6 run mode: {mode})")
    kw = report.get("keeper_watch") or {}
    if not kw.get("players") or any(p.get("keep_k5") is None for p in kw["players"]):
        return no("the stats report carries no keepability v3 table")
    from modules import keepability_v3 as kv3
    res = kv3.publish_snapshot(kw, sr_path.parent.parent)
    if res["wrote"]:
        print(f"keepability snapshot: written to {res['path']}")
        return {"wrote": True, "conflict": False, "why_not": None, "path": res["path"]}
    print(f"keepability snapshot: NOT rewritten -- {res['why']} ({res['path']})")
    return {"wrote": False, "conflict": bool(res.get("conflict")), "why_not": res["why"],
            "path": res["path"]}


def table_check(html_path: str) -> int:
    """Reconcile every table in the built page (modules/published_tables).

    The page is still written, so it can be looked at; the exit code is 1
    when any relation fails, because each finding is a wrong number in print.
    History grids published two seasons wrong for a year before anyone
    noticed (10-13); this is what notices.
    """
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "check_published_tables",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_published_tables.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    findings = mod.check_file(Path(html_path))
    if findings:
        print(f"\nTABLE CHECK: {len(findings)} finding(s) -- do not send this page.")
        return 1
    print("table check: every checked table reconciles")
    return 0


def claim_check_status(draft_path: str) -> str:
    """One line on whether the draft was claim-checked after its last
    edit. Informational: the generator never refuses to build."""
    m = re.search(r"WEEK(\d+)_DRAFT", os.path.basename(draft_path))
    if not m:
        return "claim check: unknown week (draft not named WEEKN_DRAFT.md)"
    root = os.path.dirname(os.path.dirname(os.path.abspath(draft_path)))
    rep = os.path.join(root, "output", f"claim_check_week{m.group(1)}.md")
    if not os.path.exists(rep):
        return (f"claim check: NOT RUN -- python scripts/check_draft.py "
                f"--week {m.group(1)}")
    if os.path.getmtime(rep) < os.path.getmtime(draft_path):
        return "claim check: STALE -- the draft changed after the last check"
    with open(rep, encoding="utf-8") as f:
        text = f.read()
    m2 = re.search(r"\*\*(\d+) finding", text)
    return ("claim check: no findings" if "**No findings.**" in text else
            f"claim check: {m2.group(1) if m2 else '?'} finding(s) -- "
            f"see {rep}")


if __name__ == "__main__":
    sys.exit(main())
