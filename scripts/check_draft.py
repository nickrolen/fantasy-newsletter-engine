"""
Prose-layer claim check (Step 7.5). Run on the assembled draft before
Step 8 and before the HTML generator:

    python scripts/check_draft.py --week N
    python scripts/check_draft.py --draft assets/WEEKN_DRAFT.md --week N

Every number must trace to stats_report_weekN (json or md), last week's
report, or an approved lore entry; every superlative to a ranking in the
sources; every claim about history ("again", "always", "first time
since") to a lore tag <!--lore:id--> or a supported number. A sentence whose
winner, score, streak, place, player's points or owner the report contradicts
is a finding (modules/claim_facts). What it can't settle it lists for Nick.
A draft with no finding is not a draft with no mistake.

Writes output/claim_check_weekN.md. Exit 0 = clean, 1 = findings,
2 = could not run (missing report).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from modules import claim_check as cc  # noqa: E402
from modules import claim_facts as cf  # noqa: E402
from modules.data_loader import magic_number_from_week as _magic_from  # noqa: E402

LORE_FILE = "config/LEAGUE_LORE.json"
KIND_ORDER = [cf.KIND, "unsupported_number", "unsupported_superlative",
              "unsourced_history", "fact_as_tendency", "approximate_number",
              "bad_lore_ref", "money_without_event", "report_card_order",
              "magic_number_early", "adds_over_card", "money_unqualified",
              "betting_line_mismatch"]
KIND_LABEL = {
    cf.KIND: "Sentences the report contradicts",
    "unsupported_number": "Numbers with no source",
    "unsupported_superlative": "Rankings with no source",
    "unsourced_history": "History claims with no lore tag",
    "bad_lore_ref": "Lore tags that don't resolve",
    "fact_as_tendency": "Lore facts told as character (say it as history)",
    "approximate_number": "Approximate numbers (template rule 2: give it)",
    "money_without_event": "Dollar figures in a week nothing was decided",
    "report_card_order": "Report cards out of overall_score order",
    "magic_number_early": f"Magic number before the week {_magic_from()} report",
    "adds_over_card": "Add counts above the card's week adds (joined_week_adds)",
    "money_unqualified": "Money lines without their pot and window (LEAGUE_RULES Language rule)",
    "betting_line_mismatch": "Betting Lines that are not the report's line (closing line)",
}


def load_lore(base: Path, refresh: bool = True) -> list:
    """Approved derived entries are recomputed before every check, so the
    numbers they make sayable are today's. If the history can't be read,
    the stored values are used and the check says so."""
    p = base / LORE_FILE
    if not p.exists():
        return []
    if refresh:
        try:
            import propose_lore
            from modules import lore as L
            lore = L.load(base)
            cells, _ = propose_lore.build_cells(base)
            changed = L.refresh(lore, cells)
            L.save(base, lore)
            for i in changed:
                print(f"lore: {i} changed state (stale={next(e['stale'] for e in lore['entries'] if e['id'] == i)})")
        except Exception as err:  # noqa: BLE001
            print(f"lore: refresh failed ({err}); using stored values")
    return json.loads(p.read_text(encoding="utf-8")).get("entries", [])


def run(draft_text: str, week: int, out_dirs: list[Path], config: dict,
        lore_entries: list, roster_players=(), bases=(),
        include_recap: bool = True, money_events=None) -> tuple[list, dict]:
    """money_events: this week's (angles_weekN.json); None skips the money
    rule -- main() always passes it, and refuses to run without it."""
    pool, vocab, lore, meta = prepare(week, out_dirs, config, lore_entries,
                                      roster_players, bases, include_recap)
    findings = cc.check(draft_text, pool, vocab, lore)
    # C8: what the sentence says about its numbers, not only the numbers
    wrong, meta["unchecked"] = cf.check(draft_text, pool, vocab, meta.get("current_report") or {},
                                        meta.get("previous_report"))
    findings += wrong
    cards = (meta.get("current_report") or {}).get("report_cards")
    if cards:
        findings += cc.report_card_findings(draft_text, cards)
        # H52: "made N adds" against the card's joined_week_adds (adff247's safety net)
        findings += cc.adds_claim_findings(draft_text, vocab, cards)
    # No magic number before presentation.magic_number_from_week (Nick, 11-02)
    findings += cc.magic_number_findings(draft_text, vocab, int(week))
    # 4d: a dollar line names its pot and window in any section (the Money
    # and Exposure block, where those lines lived, moved to the hub), and
    # Section 3's line blocks are the report's line, matchup by matchup.
    findings += cc.money_line_findings(draft_text, vocab)
    findings += cc.betting_lines_findings(draft_text, meta.get("current_report") or {},
                                          config.get("manager_to_team") or {})
    if money_events is not None:
        findings += cc.money_findings(draft_text, vocab, money_events)
        # VOICE.md: the decomposition ships as "912 -> 1498", never as a
        # "Banked:" label. Same check the live-line page's tests run.
        findings += cc.score_label_findings(draft_text, vocab)
    return findings, meta


def load_money_events(week: int, out_dirs: list[Path]) -> list:
    """What decided money this week, from the ANGLES file the stats report
    wrote. Missing is an error, not "nothing decided": the two would read
    the same and only one of them is true."""
    for d in out_dirs:
        f = d / f"angles_week{week}.json"
        if f.exists():
            sel = json.loads(f.read_text(encoding="utf-8"))
            if "money_events" not in sel:
                raise FileNotFoundError(
                    f"{f} has no money_events (written before 10-15): "
                    f"re-run format_stats_report.py --week {week}")
            return sel["money_events"]
    raise FileNotFoundError(
        f"angles_week{week}.json not found in {[str(d) for d in out_dirs]}: "
        f"the money rule needs this week's decided events")


def historical_team_names(base) -> dict:
    """{team name: manager} for every season in RECORDS.team_name_history."""
    path = Path(base) / "config" / "RECORDS.json"
    if not path.is_file():
        return {}
    history = json.loads(path.read_text(encoding="utf-8")).get(
        "team_name_history", {})
    out = {}
    for teams in history.values():
        for entry in (teams or {}).values():
            if entry.get("team_name") and entry.get("manager"):
                out[entry["team_name"]] = entry["manager"]
    return out


def prepare(week: int, out_dirs: list[Path], config: dict,
            lore_entries: list, roster_players=(), bases=(),
            include_recap: bool = True):
    """Sources: stats report N and N-1 (json + md), looking-ahead files,
    the week's trade context, INJURY_OVERRIDES, last week's published
    draft (what was said last week is a fact about last week), and
    LAST_WEEK_RECAP -- the files the drafting chat was given."""
    bases = [Path(b) for b in bases]
    reports, mds, players = [], [], set(roster_players)
    found_current, previous = False, None
    for w in (week, week - 1):
        for d in out_dirs:
            j = d / f"stats_report_week{w}.json"
            m = d / f"stats_report_week{w}.md"
            if j.exists():
                obj = json.loads(j.read_text(encoding="utf-8"))
                reports.append((j.name, obj))
                players |= cc.players_in(obj)
                if w == week:
                    found_current = True
                    current = obj
                else:
                    previous = obj
            if m.exists():
                mds.append((m.name, m.read_text(encoding="utf-8")))
            if j.exists() or m.exists():
                break
    extra = [f"looking_ahead_week{week}.json",
             f"looking_ahead_week{week + 1}.json",
             f"weeklycontextinput_week{week}.json"]
    for d in out_dirs + [base / "data" for base in bases]:
        for name in extra:
            if (d / name).exists():
                reports.append((name, json.loads((d / name).read_text(
                    encoding="utf-8"))))
    for base in bases:
        inj = base / "config" / "INJURY_OVERRIDES.json"
        if inj.exists():
            obj = json.loads(inj.read_text(encoding="utf-8"))
            reports.append((inj.name, obj))
            players |= cc.players_in(obj)
        prev = base / "assets" / f"WEEK{week - 1}_DRAFT.md"
        if prev.exists():
            mds.append((prev.name, prev.read_text(encoding="utf-8")))
        recap = base / "config" / "LAST_WEEK_RECAP.md"
        if recap.exists() and include_recap:
            mds.append((recap.name, recap.read_text(encoding="utf-8")))
    if not found_current:
        raise FileNotFoundError(f"stats_report_week{week}.json not found in "
                                f"{[str(d) for d in out_dirs]}")
    aliases = dict(config.get("manager_aliases") or {})
    # Every name a manager's team has carried, not just this season's. Benton
    # was "Smaxey" through 2025-26 and is "Kevin Quran't" from 2026-27; a
    # draft about an archived week (the dry run, any recap) uses the old
    # name, and a team name is how a table row is anchored to its manager.
    aliases.update(historical_team_names(base))
    for e in lore_entries:
        if e.get("kind") == "alias" and e.get("status") == "approved":
            aliases[e["alias"]] = e["name"]
            players.add(e["name"])
    vocab = cc.Vocabulary(config["managers"], config.get("manager_to_team"),
                          aliases, sorted(players))
    pool = cc.build_pool(vocab, reports, mds, lore_entries)
    lore = {e.get("id"): e for e in lore_entries}
    return pool, vocab, lore, {
        "sources": [n for n, _ in reports] + [n for n, _ in mds],
        "records": len(pool.records), "current_report": current, "previous_report": previous}


# what a check with no finding does and doesn't say (C8: it said "every claim traces to a source")
NO_FINDING = ("Every number is in a source that names someone its sentence is about, and no winner, margin, score, "
              "streak, place, record, owner or player's points that the check could read disagrees with the report. "
              "It can't tell whether the rest of a sentence is true.")


def unchecked_lines(meta: dict) -> list:
    """The sentences this check couldn't settle, for Nick to read ([] when there are none)."""
    un = meta.get("unchecked") or []
    return [f"S{f.section} L{f.line}: {f.sentence}" for f in un]


def render(findings: list, week: int, meta: dict) -> str:
    unknown = {f.kind for f in findings} - set(KIND_ORDER)
    if unknown:
        # render() lists findings by KIND_ORDER: an unlisted kind would be
        # counted in the total and printed nowhere.
        raise ValueError(f"finding kind(s) {sorted(unknown)} missing from KIND_ORDER")
    c = Counter(f.kind for f in findings)
    lines = [f"# Claim check -- week {week}", "",
             f"Sources: {', '.join(meta['sources'])}; lore entries: "
             f"{meta.get('lore', 0)} approved.", ""]
    for name in meta.get("drift", []):
        lines += [f"**Warning:** output/{name} changed after this week's "
                  "point-in-time capture (a re-run?). Checked against the "
                  "live file.", ""]
    un = unchecked_lines(meta)
    tail = ["", f"## Not checked, for you to read ({len(un)})", "",
            "Another week, another season, an injury's timetable, a title, or words the check couldn't pin on "
            "anyone. Not findings.", ""] + [f"- {x}" for x in un] if un else []
    if not findings:
        lines.append(f"**No findings.** {NO_FINDING}")
        return "\n".join(lines + tail) + "\n"
    lines.append(f"**{len(findings)} finding(s).** Fix each, or give it a "
                 "source: a lore entry for knowledge the numbers can't "
                 "prove. Step 8 still runs after this.")
    for k in KIND_ORDER:
        fs = [f for f in findings if f.kind == k]
        if not fs:
            continue
        lines += ["", f"## {KIND_LABEL[k]} ({len(fs)})", ""]
        for f in fs:
            lines.append(f"- S{f.section} L{f.line} `{f.token}` -- "
                         f"{f.sentence}")
    return "\n".join(lines + tail) + "\n"


def check_week(base: Path, week: int, draft_text: str, *, dirs=None,
               from_capture: bool = False, refresh_lore: bool = True,
               record_usage: bool = True, report_path: Path = None,
               echo=print) -> tuple:
    """The claim check of one draft, as main() runs it: (findings, report
    text, meta). Raises FileNotFoundError when it can't run (main's exit 2).

    AN1 (scripts/auto_newsletter.py) calls this for its fix loop. Its preview
    and dry runs pass refresh_lore=False and record_usage=False, which read
    the lore file and write nothing: the derived entries are not recomputed
    and saved, and the lore tags used are not recorded. report_path None
    writes output/claim_check_weekN.md, as main() always has; give a path to
    write elsewhere (a dry run's scratch)."""
    base = Path(base)
    dirs = [Path(d) for d in (dirs or [])] or [base / "output"]
    from modules.point_in_time import capture_dir, output_drift, OUTPUTS_SUBDIR
    if from_capture:
        dirs = [capture_dir(base, w) / OUTPUTS_SUBDIR for w in (week, week - 1)]
    config = json.loads((base / "config" / "league_config.json")
                        .read_text(encoding="utf-8"))
    lore = load_lore(base, refresh=refresh_lore)
    money = load_money_events(week, dirs)
    findings, meta = run(draft_text, week, dirs, config, lore, bases=[base],
                         money_events=money)
    meta["lore"] = sum(1 for e in lore if e.get("status") == "approved")
    meta["drift"] = [] if from_capture else output_drift(base, week)
    for name in meta["drift"]:
        echo(f"WARNING: output/{name} changed after this week's capture; "
             "checked against the live file")
    # Record which lore entries this draft actually used, so next week's
    # export can prefer ones that have not run lately. The tags are the only
    # record of what the drafting chat reached for; without this, every
    # approved entry looks equally fresh in all 23 issues (Nick, 10-14).
    # Season comes from the base's own config, not a module constant, so a
    # replay records against the season it is replaying.
    if record_usage:
        try:
            from modules.claim_check import LORE_TAG
            from modules import lore_usage
            season = (config.get("season") or {}).get("current")
            if season:
                lore_usage.record(base, season, week, LORE_TAG.findall(draft_text))
        except Exception as e:  # never let bookkeeping fail the check
            echo(f"  WARNING: lore usage not recorded: {type(e).__name__}: {e}")
    text = render(findings, week, meta)
    out = Path(report_path) if report_path is not None else (
        base / "output" / f"claim_check_week{week}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    meta["report_path"] = str(out)
    return findings, text, meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--week", type=int, required=True)
    ap.add_argument("--draft")
    ap.add_argument("--reports-dir", action="append")
    ap.add_argument("--from-capture", action="store_true",
                    help="check against the stats reports saved in the "
                         "point-in-time captures, not output/")
    ap.add_argument("--base", default=str(ROOT))
    args = ap.parse_args(argv)
    base = Path(args.base)
    draft = Path(args.draft) if args.draft else (
        base / "assets" / f"WEEK{args.week}_DRAFT.md")
    try:
        findings, _text, meta = check_week(
            base, args.week, draft.read_text(encoding="utf-8"),
            dirs=args.reports_dir, from_capture=args.from_capture)
    except FileNotFoundError as e:
        print(f"claim check could not run: {e}")
        return 2
    out = Path(meta["report_path"])
    c = Counter(f.kind for f in findings)
    print(f"claim check week {args.week}: {len(findings)} finding(s) "
          + ", ".join(f"{k}={v}" for k, v in c.items())
          + f"; {len(meta.get('unchecked') or [])} sentence(s) it couldn't check, listed for you -> {out}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
