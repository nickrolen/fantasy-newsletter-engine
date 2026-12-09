"""
season_log.py -- AN2: the newsletter drafter's season log, and the Betting
Lines' record (claude/HANDOFF_AN2_SEASON_LOG_2026-12-09.md; Nick, 12-08: "a
running memory that resets every season").

THE LOG: config/SEASON_LOG.md (league state; reset class "move": the season
reset archives it with the season's histories and next season starts with
none). One entry per published issue, oldest first, ~1-1.5 KB each, written by
the drafting model FROM THE ISSUE AS PUBLISHED:
  - on `approve` (modules/auto_newsletter.Pipeline.publish): a second small ask
    in the recap's conversation, after the recap (or a lean call of its own
    when newsletter.recap is "nick");
  - by the backfill (`python scripts/auto_newsletter.py season-log --weeks 1-7`,
    the cloud's newsletter.yml input season_log_weeks): one call per week, in
    order, each seeing the entries before it. A week already in the log is
    skipped; a week with no published issue refuses.
The program writes each entry's marker, its "## Week N" heading and its
**Dek:** line (the issue's own); the model writes the rest, in ENTRY_LABELS'
parts. A prediction is "(open)" until a later entry's **Settled:** line
closes it.

READ BY EVERY DRAFT: an upload in Part 1, after LAST_WEEK_RECAP.md, whenever
the file exists (modules/prepare_prompts; the template's prompt lines say how
to use it). The automatic draft of issue N sends only the entries before N
(text_before), and refuses while an earlier week has no entry (missing_weeks).

NUMBERS. A number in the log is the issue's, for the story only. The drafter
takes no number from it (the prompt says so), and the claim check
(scripts/check_draft.py) never reads it: its sources are the stats reports,
the trade context, INJURY_OVERRIDES, last week's draft and LAST_WEEK_RECAP.

THE LINES' RECORD (lines_record / record_block): how the line each issue
printed did against the result, season to date -- favourite right or wrong,
and the Brier score -- computed by the engine, never recalled by the model.
Data for the drafter's follow-ups, not printed in the newsletter (Nick, 12-08).
  - Which line: the calibration log's record (modules/calibration_log). Step 9
    logs the Monday build it printed (source weekly_build); from 5g an issue
    prints the closing line, which only the closing run logs (Step 9 logs
    nothing then). So a matchup-week's printed line is its weekly_build record
    when there is one, else its closing record; several of one source: the
    latest (calibration_log.latest_per_matchup_week).
  - Settled lines only (calibration_log.settled; Step 6 settles them).
  - The statistics are calibration_log's own (_metrics: backtest_metrics'
    hit_rate on p > 0.5 and brier_score, ties dropped): no second definition.
  - No new state file: it is recomputed from the calibration log each time.

RAISE, NEVER GUESS: a malformed entry is refused (LogRefused), never patched.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable, Optional

LOG_REL = Path("config") / "SEASON_LOG.md"
MARK = "<!-- season-log week={week} -->"
MARK_RE = re.compile(r"(?m)^<!-- season-log week=(\d+) -->[ \t]*$")
ENTRY_LABELS = ("Lead", "Threads", "Predictions and callbacks", "Settled", "Angles and lines used",
                "Running jokes and nicknames")
MAX_ENTRY_CHARS = 3000        # the target is ~1,000-1,500; past this the entry is refused
MIN_ENTRY_CHARS = 150
ENTRY_RETRIES = 1             # a malformed entry is asked for again once, then refused

HEADER = """# Season log -- {season}

The newsletter drafter's running memory of this season (AN2): one entry per published issue, oldest first, written by the model from the issue as published (on approve, or by the backfill). A prediction is open until a later entry's **Settled:** line closes it. **Numbers here are the issue's, for the story only: the drafter takes no number from this file**; every number comes from the stats report, and the claim check never reads this file. The season reset moves it into the season's archive.
"""

LOG_SYSTEM_PROMPT = (
    "You keep the season log of the CHS Alumni Fantasy Basketball League's weekly newsletter: a short "
    "entry per published issue that the next issues' drafter reads. Work only from the text you are "
    "given. Do not search the web."
)

ENTRY_RULES = """The log is the drafter's memory from issue to issue: each new draft reads it to continue the threads, follow up on the calls, and not repeat itself. Write the entry from the issue as published, in short plain lines, about 1,000-1,500 characters in all, with exactly these labelled parts, each starting its own line, in this order ("none" where a part is empty):

**Lead:** the issue's lead story, in one line.
**Threads:** one line each, starting "opened:", "continued:" or "closed:": the storylines the issue ran that a later issue may pick up (streaks, races, feuds, injury watches, trade fallout). A thread from an earlier entry that this issue ended is "closed:".
**Predictions and callbacks:** one line each: what the issue said would happen (a Betting Lines call, a projected return, a "watch for"), each ending "(open)".
**Settled:** one line each for an open prediction from an EARLIER entry that this issue shows was settled: "week N's call that ...: right", ": wrong" or ": moot". "none" if this issue settled none.
**Angles and lines used:** the openers, framings, comparisons and jokes this issue used, briefly, so no later issue reuses them.
**Running jokes and nicknames:** the ones this issue used or started.

Rules:
- Only what the issue says: add nothing from anywhere else, and no opinion of your own.
- No tables, no headings, no standings or score lists (the stats report has those). A number only where the story needs it, as the issue wrote it.
- Don't write a week heading or the dek: the program adds them.
- Do not search the web.

Return the entry and nothing else: no preamble, no code fence."""

# On approve, in the recap's conversation (the issue and SEASON_LOG.md are above)
FOLLOWUP_INSTRUCTION = ("Now write the season log's entry for week {week}'s issue: the newsletter as published, "
                        "above. SEASON_LOG.md, among the documents above, holds the entries for the issues "
                        "before it, oldest first" + "{none}" + ".\n\n" + ENTRY_RULES)

# A call of its own (the backfill, or approve with newsletter.recap "nick")
STANDALONE_INSTRUCTION = ("Write the season log's entry for week {week}'s issue: the newsletter as published, "
                          "below. SEASON_LOG.md, below it, holds the entries for the issues before it, oldest "
                          "first" + "{none}" + ".\n\n" + ENTRY_RULES +
                          "\n\n=== THE NEWSLETTER AS PUBLISHED: WEEK {week} ===\n\n{issue}\n\n"
                          "=== SEASON_LOG.md (the entries before week {week}) ===\n\n{log}\n")

RETRY_INSTRUCTION = ("That entry can't be filed: {problems}. Write it again with the same rules, fixing that. "
                     "Return the entry and nothing else.")


class LogRefused(RuntimeError):
    """The log can't take this entry, or the backfill can't run; the reason goes to Nick."""


# =============================================================================
# the file
# =============================================================================

def log_path(base) -> Path:
    return Path(base) / LOG_REL


def parse(text: str) -> tuple:
    """(header, {week: block}) of the log's text. A block runs from its marker to
    the next one. Two blocks for one week raise."""
    marks = list(MARK_RE.finditer(text or ""))
    header = (text or "")[:marks[0].start()] if marks else (text or "")
    blocks = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        w = int(m.group(1))
        if w in blocks:
            raise LogRefused(f"{LOG_REL.as_posix()} has two entries for week {w}")
        blocks[w] = text[m.start():end].rstrip("\n") + "\n"
    return header, blocks


def read(base) -> Optional[str]:
    p = log_path(base)
    return p.read_text(encoding="utf-8") if p.is_file() else None


def weeks_in(text: Optional[str]) -> list:
    return sorted(parse(text)[1]) if text else []


def text_before(text: str, week: int) -> str:
    """The log as issue `week`'s drafter sees it: the header and every entry
    before that week (a past week's preview must not read later issues)."""
    header, blocks = parse(text)
    kept = [blocks[w] for w in sorted(blocks) if w < int(week)]
    body = "\n".join(kept) if kept else f"(No entry before week {int(week)} yet.)\n"
    return header.rstrip("\n") + "\n\n" + body


def missing_weeks(text: Optional[str], week: int) -> list:
    """Weeks 1..week-1 with no entry: every earlier issue's entry must be in the
    log before issue `week` is drafted."""
    have = set(weeks_in(text))
    return [w for w in range(1, int(week)) if w not in have]


def ranges(weeks) -> str:
    """[1, 2, 3, 5] -> "1-3, 5"."""
    out, ws = [], sorted(set(int(w) for w in weeks))
    i = 0
    while i < len(ws):
        j = i
        while j + 1 < len(ws) and ws[j + 1] == ws[j] + 1:
            j += 1
        out.append(str(ws[i]) if i == j else f"{ws[i]}-{ws[j]}")
        i = j + 1
    return ", ".join(out)


def parse_weeks(spec: str) -> list:
    """"1-7" -> [1..7]; "8" -> [8]. Anything else raises."""
    m = re.fullmatch(r"\s*(\d{1,2})\s*(?:-\s*(\d{1,2})\s*)?", str(spec or ""))
    if not m:
        raise LogRefused(f"weeks {spec!r}: give one week (8) or a range (1-7)")
    a = int(m.group(1))
    b = int(m.group(2)) if m.group(2) else a
    if a < 1 or b < a:
        raise LogRefused(f"weeks {spec!r}: a range from week 1 up, first to last")
    return list(range(a, b + 1))


# =============================================================================
# an entry
# =============================================================================

def _strip_fence(text: str) -> str:
    t = (text or "").strip()
    m = re.match(r"^```[A-Za-z]*\n(.*?)\n?```$", t, re.S)
    return m.group(1).strip() if m else t


def clean_entry(text: str, week: int) -> tuple:
    """(the entry's body, [problems]). Harmless wrapping is removed (a code
    fence, HTML comments, a leading week heading, a **Dek:** line: the program
    writes those); anything else wrong is a problem, never patched."""
    t = _strip_fence(text)
    t = re.sub(r"<!--.*?-->", "", t, flags=re.S)
    lines = [l.rstrip() for l in t.replace("\r\n", "\n").split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines and re.match(r"^#{1,6}\s", lines[0]) and re.search(r"(?i)\bweek\b", lines[0]):
        lines.pop(0)
    # a label written **Lead**: is the same label
    lines = [re.sub(r"^\*\*([A-Za-z ]+)\*\*:", r"**\1:**", l) for l in lines]
    lines = [l for l in lines if not re.match(r"^\*\*Dek:\*\*", l)]
    body = "\n".join(lines).strip("\n")
    body = re.sub(r"\n{3,}", "\n\n", body)
    probs = []
    pos = []
    for lab in ENTRY_LABELS:
        found = [m.start() for m in re.finditer(rf"(?m)^\*\*{re.escape(lab)}:\*\*", body)]
        if len(found) != 1:
            probs.append(f"the **{lab}:** part appears {len(found)} times (once is right)")
        else:
            pos.append(found[0])
    if not probs and pos != sorted(pos):
        probs.append("the parts are out of order (" + ", ".join(ENTRY_LABELS) + ")")
    if not probs and not body.startswith("**Lead:**"):
        probs.append("text before **Lead:**")
    other = sorted({m.group(1) for m in re.finditer(r"(?m)^\*\*([A-Za-z ]+):\*\*", body)} - set(ENTRY_LABELS))
    if other:
        probs.append("parts that aren't the log's: " + ", ".join(f"**{o}:**" for o in other))
    if re.search(r"(?m)^\s*\|", body):
        probs.append("a table row (no tables: the stats report has those)")
    if re.search(r"(?m)^\s*#", body):
        probs.append("a heading (the program writes the week heading)")
    if len(body) > MAX_ENTRY_CHARS:
        probs.append(f"{len(body):,} characters (at most {MAX_ENTRY_CHARS:,}; the target is 1,000-1,500)")
    if len(body) < MIN_ENTRY_CHARS:
        probs.append(f"only {len(body)} characters")
    return body, probs


def block(week: int, dek: Optional[str], body: str) -> str:
    """The entry as the file holds it: marker, heading, then Lead, the dek, the rest."""
    lead, rest = body.split("\n", 1) if "\n" in body else (body, "")
    dek_line = f"**Dek:** {dek.strip()}" if dek and dek.strip() else "**Dek:** none"
    return (f"{MARK.format(week=int(week))}\n## Week {int(week)}\n\n{lead}\n{dek_line}\n"
            + (rest.strip("\n") + "\n" if rest.strip() else ""))


def issue_dek(base, week: int, issue_text: str) -> Optional[str]:
    """The issue's dek: its **Dek:** line, else the re-rendered issues' approved
    dek (assets/ARCHIVE_DEKS.json, NL1c), else None (issues before the dek)."""
    from .newsletter_page import dek_of
    d = dek_of(issue_text)
    if d:
        return d
    p = Path(base) / "assets" / "ARCHIVE_DEKS.json"
    if p.is_file():
        v = json.loads(p.read_text(encoding="utf-8")).get(str(int(week)))
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def append(path, week: int, entry_block: str, season: str) -> str:
    """Append one entry. A week already there, or one before the log's last
    week, refuses (entries are in order: each was written seeing the ones before
    it). Returns the file's new text."""
    p = Path(path)
    text = p.read_text(encoding="utf-8") if p.is_file() else None
    have = weeks_in(text)
    if int(week) in have:
        raise LogRefused(f"week {week} is in {LOG_REL.as_posix()} already")
    if have and int(week) < max(have):
        raise LogRefused(f"week {week} comes before the log's last entry (week {max(have)}): entries go in "
                         "order, each written seeing the ones before it")
    if text is None:
        text = HEADER.format(season=season)
    new = text.rstrip("\n") + "\n\n" + entry_block.rstrip("\n") + "\n"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_bytes(new.encode("utf-8"))
    tmp.replace(p)
    return new


def ask_entry(conv, week: int, *, issue: str = None, log_text: str = None, followup: bool) -> str:
    """The model's entry body for week `week`, checked (clean_entry). followup:
    the recap's conversation, which holds the issue and SEASON_LOG.md already;
    else one call of its own with both in it. A malformed entry is asked for
    again once, then refused."""
    none = "" if (log_text and weeks_in(log_text)) else " (there are none yet)"
    if followup:
        if conv.messages == []:
            raise LogRefused("a follow-up entry needs the recap's conversation")
        msg = FOLLOWUP_INSTRUCTION.format(week=int(week), none=none)
    else:
        lt = text_before(log_text, week) if log_text else "(The log is empty: this is the first entry.)"
        msg = STANDALONE_INSTRUCTION.format(week=int(week), none=none, issue=issue.strip("\n"), log=lt)
    reply = conv.ask(msg, f"season log week {int(week)}", "season_log")
    for attempt in range(ENTRY_RETRIES + 1):
        body, probs = clean_entry(reply, week)
        if not probs:
            return body
        if attempt == ENTRY_RETRIES:
            break
        reply = conv.ask(RETRY_INSTRUCTION.format(problems="; ".join(probs)),
                         f"season log week {int(week)} (again)", "season_log")
    raise LogRefused(f"week {week}'s entry was malformed twice: {'; '.join(probs)}")


# =============================================================================
# published issues, and the backfill
# =============================================================================

def archived_weeks(base) -> set:
    """Weeks whose issue is in the hub's archive (output/hub_archive/index.json):
    "published" means archived (Nick, 12-07). Only the week numbers are read."""
    idx = Path(base) / "output" / "hub_archive" / "index.json"
    if not idx.is_file():
        return set()
    return {int(i.get("week", -1)) for i in json.loads(idx.read_text(encoding="utf-8")).get("issues") or []}


def published_issue(base, week: int) -> str:
    """Issue `week` as published: assets/WEEKN_DRAFT.md, once the issue is archived."""
    if int(week) not in archived_weeks(base):
        raise LogRefused(f"issue {week} isn't published (not in the hub's archive): no entry without the issue")
    p = Path(base) / "assets" / f"WEEK{int(week)}_DRAFT.md"
    if not p.is_file():
        raise LogRefused(f"issue {week} is archived, but assets/WEEK{int(week)}_DRAFT.md isn't here")
    return p.read_text(encoding="utf-8")


def backfill(base, weeks: list, make_conv: Callable[[int], object], *, log_file, season: str,
             echo=print, stop_on: tuple = ()) -> list:
    """Write the entries for `weeks`, in order, into log_file (the real log, or a
    dry run's copy). One call per week, each seeing the entries before it. A
    week already in the log is skipped; the first week that can't be written
    stops the run (later weeks would miss it). Returns [{week, done, why, chars,
    usd}]. stop_on: the caller's errors that stop the run like a refusal (the
    API's, the cap's), so the weeks already written are still reported."""
    out = []
    lf = Path(log_file)
    for w in sorted(set(int(x) for x in weeks)):
        text = lf.read_text(encoding="utf-8") if lf.is_file() else None
        if w in weeks_in(text):
            echo(f"week {w}: in the log already: skipped")
            out.append({"week": w, "done": False, "why": "in the log already"})
            continue
        missing = missing_weeks(text, w)
        if missing:
            raise_or = f"week {w}: the log has no entry for week(s) {ranges(missing)}, which come first"
            echo(raise_or)
            out.append({"week": w, "done": False, "why": raise_or, "stop": True})
            break
        try:
            issue = published_issue(base, w)
            conv = make_conv(w)
            before = conv.usd
            body = ask_entry(conv, w, issue=issue, log_text=text, followup=False)
            blk = block(w, issue_dek(base, w, issue), body)
            append(lf, w, blk, season)
        except (LogRefused, *stop_on) as e:
            echo(f"week {w}: NOT written: {e}")
            out.append({"week": w, "done": False, "why": str(e), "stop": True})
            break
        usd = round(conv.usd - before, 6)
        echo(f"week {w}: written ({len(blk):,} characters, ${usd:.4f})")
        out.append({"week": w, "done": True, "chars": len(blk), "usd": usd, "block": blk})
    return out


# =============================================================================
# the Betting Lines' record (data for the drafter; never printed)
# =============================================================================

def printed_lines(base, week: int, season: str) -> list:
    """One calibration record per regular-season or bracket matchup-week, weeks
    <= `week`: the line the issue printed (the module docstring says which)."""
    from . import calibration_log as cal
    rows = [r for r in cal.load_log(base)["lines"]
            if str(r.get("season")) == str(season) and int(r["week"]) <= int(week)
            and r.get("source") in (cal.WEEKLY_BUILD, cal.CLOSING)]
    groups = {}
    for r in rows:
        groups.setdefault((int(r["week"]), r.get("matchup_id")), []).append(r)
    out = []
    for key in sorted(groups, key=lambda k: (k[0], k[1] or "")):
        g = groups[key]
        wb = [r for r in g if r.get("source") == cal.WEEKLY_BUILD]
        kept, _ = cal.latest_per_matchup_week(wb or [r for r in g if r.get("source") == cal.CLOSING])
        out.append(max(kept, key=lambda r: cal.as_of_instant(r.get("as_of"))) if len(kept) > 1 else kept[0])
    return out


def lines_record(base, week: int, season: str = None) -> dict:
    """{"season", "lines": [the printed lines], "settled": n, "favourite_right",
    "decided", "ties", "brier", "by_week": [...]}: the record to date."""
    from . import calibration_log as cal
    if season is None:
        cfg = json.loads((Path(base) / "config" / "league_config.json").read_text(encoding="utf-8"))
        season = cfg["season"]["current"]
    lines = printed_lines(base, week, season)
    done = cal.settled(lines)
    rec = {"season": season, "week": int(week), "lines": len(lines), "settled": len(done),
           "favourite_right": None, "decided": None, "ties": None, "brier": None, "by_week": []}
    if len(done) >= 2:
        prob = cal._metrics(done).get("probability") or {}
        if prob.get("n"):
            rec.update(favourite_right=prob["hit_rate"]["correct"], decided=prob["n"],
                       ties=prob["ties_dropped"], brier=prob["brier"])
        else:
            rec.update(decided=0, ties=prob.get("ties_dropped"))
    for w in sorted({int(r["week"]) for r in lines}):
        calls = []
        for r in [x for x in lines if int(x["week"]) == w]:
            a, b, pa = r["manager_a"], r["manager_b"], float(r["win_prob_a"])
            fav, dog, pf = (a, b, pa) if pa > 50.0 else (b, a, 100.0 - pa)     # p > 0.5: calibration's rule
            if r not in done:
                res = "not settled yet"
            elif float(r["actual_a"]) == float(r["actual_b"]):
                res = "tied: no call"
            else:
                won = a if float(r["actual_a"]) > float(r["actual_b"]) else b
                res = f"{won} won ({'right' if won == fav else 'wrong'})"
            calls.append(f"{fav} {pf:.1f}% v {dog}: {res}")
        src = {r.get("source") for r in lines if int(r["week"]) == w}
        rec["by_week"].append({"week": w, "source": "closing line" if src == {cal.CLOSING} else
                               "Monday build" if src == {cal.WEEKLY_BUILD} else "mixed", "calls": calls})
    return rec


def record_block(rec: dict) -> str:
    """The record as the prompt's short block."""
    if not rec["settled"]:
        return f"No line has been settled yet this season ({rec['season']})."
    ws = [b["week"] for b in rec["by_week"]]
    head = (f"Season {rec['season']} to date: {rec['settled']} line(s) settled, weeks {ranges(ws)}; "
            "each is the line the issue printed.")
    if rec["decided"]:
        head += (f" The favourite won {rec['favourite_right']} of {rec['decided']} decided matchups"
                 + (f" ({rec['ties']} tied, not counted)" if rec["ties"] else "")
                 + f". Brier score {rec['brier']:.3f} (0.250 is always saying 50%; lower is better).")
    elif rec["decided"] == 0:
        head += " Every settled matchup was tied."
    else:
        head += " (Too few settled lines for the totals.)"
    rows = [f"- Week {b['week']} ({b['source']}): " + "; ".join(b["calls"]) + "." for b in rec["by_week"]]
    return "\n".join([head, *rows])
