"""
auto_newsletter.py -- AN1, the automatic newsletter, stage 1
(claude/HANDOFF_AN1_AUTOMATIC_NEWSLETTER_2026-12-07.md; SELF_RUNNING_DESIGN s.8).

After a window Monday's closing run, the cloud runs Nick's Monday-night steps
and drafts the issue with the drafting model; an editor pass tightens it, the
claim check's fix loop repairs what it can, the preview is built and checked,
and the draft goes to Nick as an issue in newsletter-state ("Week N draft
ready"). His `approve` publishes it (Step 9, the hub archive, the recap, a hub
refresh); `revise: <instructions>` revises it; `stop` abandons it. Nothing is
ever sent anywhere: "publish" means archiving to the hub (Nick, 12-07).

THE STEPS (WEEKLY_WORKFLOW's Monday-night build; scripts/auto_newsletter.py draft):
  0. preconditions (refuse, naming the reason): the window has closed and the
     week's closing line is on file (modules/auto_newsletter_guard), issue N is
     neither archived nor drafted, and today's gates pass: integrity,
     check_rosters, check_playerlist, the engine check (nightly's rule).
  1. Step 2 (league history), Step 5.75 (records), Step 6 (the stats report),
     Step 6.5 (its .md), the lore export (review_lore.py --export), Step 7's
     prepare_prompts: the same scripts Nick runs, in his order.
  2. the draft: Parts 1, 2 and 3 of output/prompts_weekN.md, as written, in ONE
     API conversation over the files the prompts list (prepare_prompts.
     upload_paths: never config/LEAGUE_LORE.json); assembled into
     assets/WEEKN_DRAFT.md with the dek moved under the title lines.
  3. the editor pass (a fresh request): EDITOR_INSTRUCTION. editor_problems()
     refuses an edit that changed a number, a table row, a lore tag, a heading
     or another required element; then the pre-edit draft is kept.
  4. the fix loop: the claim check (scripts/check_draft.check_week), at most
     FIX_ROUNDS rounds; each round sends only the flagged sentences and puts the
     replacements back in place. What is still flagged goes to Nick.
  5. the preview: Step 9 with --no-log (its gates and the table check). A
     failure opens a failure issue, never the approval issue.
  6. the approval issue's text (the workflow posts it), or with
     newsletter.publish "auto" and a clean run, the publish itself.

THE SEASON LOG (AN2, modules/season_log): config/SEASON_LOG.md, one entry per
published issue. The drafter of issue N reads the entries before N (an upload
after LAST_WEEK_RECAP.md); a draft refuses while an earlier week has no entry
(the backfill writes it: `season-log --weeks a-b`). On approve, after the recap,
the model writes issue N's entry in the same conversation and it is appended.
A failed entry never undoes the publish: the comment names the backfill command.

A MISSED WEEK (AN3, modules/missed_week): issue N, never made on its own Monday
and asked for by Nick days later. The same run, with steps 1 to 5 done in an
as-of folder whose inputs are set back to week N+1's window close; what the steps
wrote comes back to the live folder only when the preview passed. Part 1 gets one
line saying so, the issue's title ends "(missed week)", and the record carries
"missed" so `revise` and `approve` read the same inputs. Nothing else differs.

THE RECORD: output/auto_newsletter_weekN.json (league state): the week's state
(drafting, awaiting_approval, published, stopped, failed), the draft's sha256 as
checked, the revisions used, what was left for Nick, and the run's cost. A week
with a record is never drafted again on its own (a failed run waits for Nick's
retry: no firing spends money twice).

RAISE, NEVER GUESS. Every refusal names its reason, which goes into the issue.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from . import auto_newsletter_api as api
from . import missed_week as mw
from . import season_log as slog

PY = sys.executable or "python"
NICK = "nickrolen"
LABEL = "newsletter-draft"
LABEL_FAILED = "newsletter-failed"
LABEL_PREVIEW = "newsletter-preview"
FIX_ROUNDS = 3
MAX_REVISIONS = 3
BODY_LIMIT = 60_000          # GitHub caps an issue body or comment at 65,536 characters
LORE_FILE = "config/LEAGUE_LORE.json"
RECORD_REL = "output/auto_newsletter_week{week}.json"
SECTION_HEAD = re.compile(r"^#{1,4}\s*\**\s*(\d{1,2})\.", re.M)
LORE_TAG = re.compile(r"<!--\s*lore:([A-Za-z0-9_.-]+)\s*-->")
# a comma only as a thousands separator: "18, 4" is two numbers, never "18," (12-08: the
# week-6 preview's editor pass was refused for "18," vs "18")
NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
STATES = ("drafting", "awaiting_approval", "published", "stopped", "failed")

# -----------------------------------------------------------------------------
# what the model is told, besides the prompts file (which is sent as written)
# -----------------------------------------------------------------------------

# The transport note: the prompts were written for a chat with uploads and
# downloads. This says how that maps here; it rewords nothing in them.
SYSTEM_PROMPT = (
    "You are drafting the CHS Alumni Fantasy Basketball League's weekly newsletter through the API, "
    "not in a chat window. The files the prompts call \"uploaded\" are the documents at the start of "
    "this conversation, each titled with its file name: they are the only files there are. Where a "
    "prompt says to present something as a downloadable file, write it as your reply instead: the "
    "file's content only, in markdown, with nothing before or after it and no code fence. Use the "
    "web search tool only where a prompt asks you to search the web."
)

EDITOR_INSTRUCTION = """You are now the newsletter's editor. Below is this week's complete draft, written from the documents above. Read `VOICE.md` and the style rules in `newsletter_template.md` again first.

Tighten and improve the writing in the league's voice (VOICE.md): cut padding, sharpen sentences, fix awkward phrasing and repetition, and keep every section's job.

Hard rules. A program checks them, and an edit that breaks any one of them is thrown away whole:
- Change no number. Every number in the draft stays exactly as written: no rounding, no spelling a number out, no number added or removed. (The draft writes every measured number with one decimal -- points, margins, spreads, totals, averages, percents -- and counts, records, ranks, dates, odds and money as they are; keep it so.)
- Add no fact. Say nothing the draft doesn't already say.
- Remove no required element. Every table row stays exactly as it is, character for character. The two title lines, the **Dek:** line, every section heading and their order, every "On the hub:" line, any **Pull quote:** line (still word for word from its paragraph) and the closing line all stay. Every lore tag <!--lore:...--> stays, with the sentence it supports.
- Do not search the web.

Return the whole edited draft and nothing else: no preamble, no notes, no code fence.

THE DRAFT:

"""

FIX_INSTRUCTION = """The claim check (scripts/check_draft.py) flagged the sentences below in this week's draft. Each finding says what it couldn't trace to the documents above: a number with no source, a ranking with no source, a history claim with no lore tag, a statement the report contradicts (the finding says what the report has), a dek or pull quote that can't run, and so on.

For each numbered sentence, write a replacement that fixes its finding using only the documents above: correct the number from the stats report, give the ranking its source, add the lore tag from lore_for_drafting.json that supports the claim, or drop the claim the documents can't support. Keep the league's voice (VOICE.md) and the sentence's place in its paragraph, and change nothing the finding doesn't need. To delete a sentence entirely, give an empty string. A dek or pull-quote line is replaced whole, its **Dek:** or **Pull quote:** label included.

Answer with JSON only, no code fence: {"replacements": [{"id": 1, "text": "..."}]}, one entry per numbered sentence.

THE FLAGGED SENTENCES:

"""

REVISE_INSTRUCTION = """Nick, the league's commissioner, has read this week's draft (below) and asks for these changes:

{instructions}

Revise the draft to make them. Every rule of the drafting prompts still holds: newsletter_template.md and VOICE.md, every number from the stats report, lore only from lore_for_drafting.json with its tag, the **Dek:** line under the title lines. Change nothing he didn't ask for. Return the whole revised draft and nothing else: no preamble, no notes, no code fence.

THE DRAFT:

"""

# WEEKLY_WORKFLOW Step 10a, as Nick's drafting chat was asked it
RECAP_INSTRUCTION = """Now update LAST_WEEK_RECAP.md based on the newsletter we just finalized (below). The current LAST_WEEK_RECAP.md is among the documents above.

Include:
1. **Week {week} Results** -> Final scores, margins, updated standings
2. **Key Storylines Covered** -> The 3-5 major narrative beats from this week's newsletter
3. **Running Threads to Continue** -> Ongoing storylines that should carry forward (streaks, milestone chases, injury watches, trade fallout)
4. **Callbacks Planted** -> Things the newsletter said in the "Looking Ahead" or "Betting Lines" section that should be followed up on next week (predictions, projected returns, etc.)
5. **Report Card Grades** -> This week's grades for easy reference
6. **Tone & Recurring Bits** -> Any running jokes, nicknames, recurring framing devices, and the POTW history

Only the most recent week's recap is kept: the file replaces itself each week. Every number from the newsletter or the stats report. Return the whole file and nothing else: no preamble, no code fence.

THE NEWSLETTER AS PUBLISHED:

"""


class Refused(RuntimeError):
    """The run stops here; the reason goes to Nick."""


class Skip(RuntimeError):
    """Nothing to do, and nothing to say: the issue is archived or drafted already
    (a second firing queued behind the first). No record is written, no issue opens."""


# =============================================================================
# small pieces
# =============================================================================

def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def strip_fence(text: str) -> str:
    t = text.strip("\n")
    lines = t.split("\n")
    if len(lines) >= 2 and lines[0].lstrip().startswith("```") and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1])
    return t


def sections_in(text: str) -> list:
    return [int(m.group(1)) for m in SECTION_HEAD.finditer(text)]


# =============================================================================
# the parts, and the assembly
# =============================================================================

PART_SECTIONS = {1: [1, 2, 3, 4], 2: [5, 6, 7, 8], 3: [9, 10]}
TITLE_RE = re.compile(r"^#{1,4}\s*\**\s*CHS Alumni", re.M)


# 12-08 (the first preview run, week 6): Part 3's reply came back with no
# "**Dek:**" line the pattern could see. A label the model wrote another way
# ("**Dek**:", "Dek:", "__Dek:__") is put back in the template's form; a dek
# given above Section 9 is moved to the end; with none at all, Draft asks for
# the dek line alone (DEK_ONLY), once.
DEK_LABEL = re.compile(r"^[ \t]*(?:\*\*|__|\*|_)?[ \t]*Dek[ \t]*(?:\*\*|__|\*|_)?[ \t]*:[ \t]*(?:\*\*|__|\*|_)?[ \t]*(?=\S)",
                       re.M | re.I)
DEK_ONLY = ("Your reply above has no dek line. Give only the dek now, exactly in this form, on one line, and "
            "nothing else: **Dek:** <your sentence>. The rules from the prompt still hold: one plain sentence, "
            "at most 30 words, ending in a full stop; no lore tag, no nickname; every number from the stats report; "
            "say what happened, not where the calendar is (no filler such as how many weeks remain).")


def normalize_dek(text: str) -> str:
    """Any line labelled as the dek, in the template's own form (**Dek:** ...)."""
    return DEK_LABEL.sub("**Dek:** ", text)


def dek_shape(text: str) -> str:
    """For the log, with no newsletter text: how many lines mention a dek, and
    each one's first characters (its label)."""
    hits = [ln.strip()[:9] for ln in text.split("\n") if "dek" in ln.lower()]
    return f"{len(hits)} line(s) mention a dek" + (f", starting {hits!r}" if hits else "")


def one_dek(draft: str) -> str:
    """The draft with its first dek line alone (issues 7 and 8 printed two: a part, or a revision, wrote
    its own beside the one assemble() places). A draft with one dek, or none, is returned as it is."""
    from .newsletter_page import DEK_RE
    if len(DEK_LABEL.findall(draft)) < 2:
        return draft
    t = normalize_dek(draft)
    lines, seen, out = t.split("\n"), False, []
    for ln in lines:
        if DEK_RE.match(ln):
            if seen:
                if out and not out[-1].strip():       # the blank line above it goes with it
                    out.pop()
                continue
            seen = True
        out.append(ln)
    return "\n".join(out)


def extract_part(text: str, part: int) -> str:
    """The part's newsletter text from the model's reply: from its first line
    (the title for Part 1, its first section's heading otherwise) on; for Part
    3, through the dek line. Refuses a reply that isn't the part asked for."""
    t = strip_fence(text.replace("\r\n", "\n"))
    if part == 3:
        t = normalize_dek(t)
    if part == 1:
        m = TITLE_RE.search(t)
    else:
        m = next((x for x in SECTION_HEAD.finditer(t) if int(x.group(1)) == PART_SECTIONS[part][0]), None)
    if m is None:
        raise Refused(f"Part {part}'s reply has no "
                      + ("title line" if part == 1 else f"Section {PART_SECTIONS[part][0]} heading")
                      + ": it isn't the part asked for")
    head, t = t[:m.start()], t[m.start():]
    got = sections_in(t)
    if got != PART_SECTIONS[part]:
        raise Refused(f"Part {part}'s reply has sections {got}, not {PART_SECTIONS[part]}")
    if part == 3:
        from .newsletter_page import DEK_RE
        deks = list(DEK_RE.finditer(t))
        above = list(DEK_RE.finditer(head))
        if not deks and len(above) == 1:                 # given above Section 9: moved to the end
            t = t.rstrip("\n") + "\n\n" + above[0].group(0).strip() + "\n"
            deks = list(DEK_RE.finditer(t))
        if len(deks) != 1:
            raise Refused(f"Part 3's reply has {len(deks)} **Dek:** lines, not 1 (the prompt asks for it last)")
        t = t[:deks[0].end()]
    return t.strip("\n") + "\n"


def _sep(a: str, b: str) -> str:
    if a.rstrip().endswith("---") or b.lstrip().startswith("---"):
        return "\n\n"
    return "\n\n---\n\n"


def assemble(p1: str, p2: str, p3: str) -> str:
    """The three parts as one draft, the dek moved directly under the two
    title lines (Part 3 gives it last: NEWSLETTER_PROMPTS, "Last: the dek")."""
    from .newsletter_page import DEK_RE
    m = DEK_RE.search(p3)
    if m is None:
        raise Refused("Part 3 has no **Dek:** line")
    dek_line = m.group(0).strip()
    p3 = (p3[:m.start()] + p3[m.end():]).rstrip() + "\n"
    a, b, c = p1.strip("\n"), p2.strip("\n"), p3.strip("\n")
    body = a + _sep(a, b) + b + _sep(b, c) + c + "\n"
    lines = body.split("\n")
    # the two title lines: the title, then the next non-empty line (the season line)
    if not TITLE_RE.match(lines[0]):
        raise Refused("the draft doesn't start with the title line")
    i = 1
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i >= len(lines) or not lines[i].lstrip().startswith("**Season"):
        raise Refused("the draft's second title line (**Season ... | Week N ...**) is missing")
    return one_dek("\n".join(lines[:i + 1] + ["", dek_line] + lines[i + 1:]))


# =============================================================================
# the editor's guard
# =============================================================================

def _numbers(text: str) -> Counter:
    return Counter(NUMBER.findall(LORE_TAG.sub(" ", text)))


def _rows(text: str) -> list:
    return [l.rstrip() for l in text.split("\n") if l.lstrip().startswith("|")]


def _heads(text: str) -> list:
    return [l.rstrip() for l in text.split("\n") if l.lstrip().startswith("#")]


def _hub_lines(text: str) -> list:
    return [l.strip() for l in text.split("\n") if "On the hub:" in l]


def _title_lines(text: str) -> list:
    return [l.rstrip() for l in text.split("\n") if l.strip()][:2]


def _closing(text: str) -> list:
    return [l.strip() for l in text.split("\n") if re.match(r"^\s*\**End of Week \d+ Newsletter", l)]


def editor_problems(before: str, after: str, *, week: int, pull_allowed) -> list:
    """Why the edit can't stand ([] when it can): a number, a table row, a lore
    tag, a heading, the title, the dek, an "On the hub:" line, the pull quote or
    the closing line changed or went missing."""
    from .newsletter_page import PULL_RE, dek_of, dek_problems, pull_quote_problems
    out = []
    nb, na = _numbers(before), _numbers(after)
    if nb != na:
        lost = sorted((nb - na).elements())
        new = sorted((na - nb).elements())
        out.append(f"numbers changed (gone: {', '.join(lost[:12]) or 'none'}; new: {', '.join(new[:12]) or 'none'})")
    if _rows(before) != _rows(after):
        out.append(f"table rows changed ({len(_rows(before))} before, {len(_rows(after))} after, "
                   "or a row's text differs)")
    if Counter(LORE_TAG.findall(before)) != Counter(LORE_TAG.findall(after)):
        out.append("lore tags changed")
    if _heads(before) != _heads(after):
        out.append("section headings changed or moved")
    if _title_lines(before) != _title_lines(after):
        out.append("the title lines changed")
    if _hub_lines(before) != _hub_lines(after):
        out.append("an \"On the hub:\" line changed")
    if _closing(before) != _closing(after):
        out.append("the closing line changed")
    if (dek_of(before) is None) != (dek_of(after) is None):
        out.append("the dek line went missing")
    elif not dek_problems(dek_of(before), week) and dek_problems(dek_of(after), week):
        out.append("the dek can't run any more: " + "; ".join(dek_problems(dek_of(after), week)))
    if len(PULL_RE.findall(before)) != len(PULL_RE.findall(after)):
        out.append("a pull quote line went missing or was added")
    elif not pull_quote_problems(before, pull_allowed) and pull_quote_problems(after, pull_allowed):
        out.append("the pull quote can't run any more: " + "; ".join(pull_quote_problems(after, pull_allowed)))
    return out


# =============================================================================
# the fix loop's targets
# =============================================================================

SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(*])")      # claim_check.split_units' rule


@dataclass
class Target:
    id: int
    line: int                 # 1-based line in the draft
    text: str                 # the raw sentence (or the whole line) to replace
    whole_line: bool
    findings: list = field(default_factory=list)   # one line each


def _strip_md(s: str) -> str:
    from .claim_check import strip_md
    return strip_md(s)


def targets_for(draft: str, findings: list, extra: list = ()) -> tuple:
    """(targets, left): the sentences the model may replace, and the findings
    it can't (a table row, line 0, a sentence the finding can't be found in).
    extra: (line, text, why) for whole-line targets (the dek, the pull quote)."""
    lines = draft.split("\n")
    by_key, left = {}, []
    for f in findings:
        desc = f"{f.kind} `{f.token}`"
        if not f.line or f.line > len(lines):
            left.append(f"S{f.section} {desc}: {f.sentence}")
            continue
        raw = lines[f.line - 1]
        if raw.lstrip().startswith("|"):
            left.append(f"S{f.section} L{f.line} {desc} (a table row: the table is the report's): {f.sentence}")
            continue
        segs = [s for s in SENT_SPLIT.split(raw) if s.strip()]
        want = (f.sentence or "").strip()
        hit = [s for s in segs if _strip_md(s).strip()[:200] == want[:200] or
               (want and _strip_md(s).strip().startswith(want[:120]))]
        if len(segs) == 1:
            hit = segs
        if len(hit) != 1:
            left.append(f"S{f.section} L{f.line} {desc} (its sentence can't be found in the line): {f.sentence}")
            continue
        key = (f.line, hit[0])
        t = by_key.get(key)
        if t is None:
            t = by_key[key] = Target(0, f.line, hit[0], len(segs) == 1 and hit[0].strip() == raw.strip())
        t.findings.append(desc)
    for line, text, why in extra:
        key = (line, text)
        t = by_key.get(key) or Target(0, line, text, True)
        t.findings.append(why)
        by_key[key] = t
    out = sorted(by_key.values(), key=lambda t: (t.line, t.text))
    for i, t in enumerate(out, 1):
        t.id = i
    return out, left


def fix_prompt(targets: list) -> str:
    parts = []
    for t in targets:
        parts.append(f"{t.id}. Line {t.line} -- {'; '.join(t.findings)}\n{t.text.strip()}")
    return FIX_INSTRUCTION + "\n\n".join(parts) + "\n"


def parse_replacements(text: str, targets: list) -> dict:
    """{id: replacement} from the model's JSON. Refuses anything malformed."""
    t = strip_fence(text).strip()
    if not t.startswith("{"):
        t = t[t.find("{"):] if "{" in t else t
    try:
        obj = json.loads(t)
    except json.JSONDecodeError:
        raise Refused("the fix round's answer isn't JSON") from None
    reps = obj.get("replacements") if isinstance(obj, dict) else None
    if not isinstance(reps, list):
        raise Refused("the fix round's answer has no \"replacements\" list")
    ids = {t.id for t in targets}
    out = {}
    for r in reps:
        if not isinstance(r, dict) or r.get("id") not in ids or not isinstance(r.get("text"), str):
            raise Refused(f"the fix round's answer has a malformed replacement: {str(r)[:120]}")
        if "\n" in r["text"].strip():
            raise Refused(f"replacement {r['id']} runs over more than one line")
        if r["text"].lstrip().startswith(("|", "#")):
            raise Refused(f"replacement {r['id']} is a table row or a heading")
        out[r["id"]] = r["text"].strip()
    return out


def apply_replacements(draft: str, targets: list, reps: dict) -> str:
    """Each replacement in place: the sentence's text in its line, or the whole line."""
    lines = draft.split("\n")
    for t in targets:
        if t.id not in reps:
            continue
        new = reps[t.id]
        raw = lines[t.line - 1]
        if t.whole_line:
            lead = raw[:len(raw) - len(raw.lstrip())]
            lines[t.line - 1] = (lead + new) if new else ""
            continue
        if t.text not in raw:
            raise Refused(f"line {t.line} changed under the fix round")
        if new:
            lines[t.line - 1] = raw.replace(t.text, new, 1)
        else:
            lines[t.line - 1] = re.sub(r"\s{2,}", " ", raw.replace(t.text, "", 1)).rstrip()
    out = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", out)


def gate_problems(draft: str, week: int, pull_allowed) -> list:
    """The dek and pull-quote problems as fix targets: (line, text, why)."""
    from .newsletter_page import DEK_RE, PULL_RE, dek_of, dek_problems, pull_quote_problems
    out = []
    lines = draft.split("\n")
    dp = dek_problems(dek_of(draft), week)
    if dp:
        idx = next((i for i, l in enumerate(lines, 1) if DEK_RE.match(l)), None)
        if idx is None:
            out.append((0, "", "dek: " + "; ".join(dp)))
        else:
            out.append((idx, lines[idx - 1], "dek: " + "; ".join(dp)))
    # the generator's check_pull_quote reads the draft without its HTML comments (lore tags)
    pp = pull_quote_problems(re.sub(r"<!--[\s\S]*?-->", "", draft), pull_allowed)
    if pp:
        for i, l in enumerate(lines, 1):
            if PULL_RE.match(l):
                out.append((i, l, "pull quote: " + "; ".join(pp)))
    return out


# =============================================================================
# the issue
# =============================================================================

def split_markdown(text: str, limit: int = BODY_LIMIT) -> list:
    """The draft in pieces of at most `limit` characters, cut between sections
    (at a --- line) where it can, else between paragraphs, else hard."""
    if len(text) <= limit:
        return [text]
    units = []                                   # in order: sections, else paragraphs, else slices
    for block in re.split(r"(?m)(?=^---\s*$)", text):
        if len(block) <= limit:
            units.append(block)
            continue
        for para in re.split(r"(?<=\n\n)", block):
            while len(para) > limit:
                units.append(para[:limit])
                para = para[limit:]
            if para:
                units.append(para)
    out, cur = [], ""
    for u in units:
        if cur and len(cur) + len(u) > limit:
            out.append(cur)
            cur = ""
        cur += u
    if cur:
        out.append(cur)
    return out


def figures_line(report: dict) -> list:
    fb = (report or {}).get("figures")
    if not isinstance(fb, dict):
        return ["none: the stats report carries no figures block"]
    try:
        from .nl_figures import NAMES, team_of
        team = team_of(report)
    except Exception:            # noqa: BLE001 -- the names are a nicety
        NAMES, team = {}, {}
    out = []
    for p in fb.get("picks") or []:
        where = f"Section {p.get('section')}"
        if p.get("matchup"):
            a, b = p["matchup"]
            where += f" ({team.get(a, a)} v {team.get(b, b)})"
        out.append(f"{where}: {NAMES.get(p.get('id'), p.get('id'))}")
    for pr in fb.get("problems") or []:
        out.append(f"FIGURE DATA PROBLEM `{pr.get('id')}`: {pr.get('problem')}")
    return out or ["none qualified this week"]


def commands_text(revisions_left: int) -> str:
    return "\n".join([
        "**Commands** (a comment on this issue, from Nick's account; anyone else's is ignored):",
        "- `approve`: publish. Step 9, the hub archive, the recap, the state push and a hub refresh.",
        f"- `revise: <your instructions>`: the model revises the draft; the editor and the fix loop run "
        f"again and the new draft is posted here ({revisions_left} of {MAX_REVISIONS} revisions left).",
        "- `stop`: abandon it; build it by hand.",
    ])


def status_lines(res: dict, nc: dict, month_usd: float) -> list:
    ed = res.get("editor") or {}
    left = res.get("left") or []
    un = res.get("unchecked") or []
    out = [
        f"**Dek:** {res.get('dek') or '(none)'}",
        "",
        "**Claim check:** " + ("no findings. It checks every number, and results, scores, streaks and places "
                               "against the report; it can't vouch for the rest" if not left else
                                f"{len(left)} finding(s) left after {res.get('fix_rounds', 0)} fix round(s), for you:"),
    ]
    out += [f"- {x}" for x in left] + ([""] if left else [])
    if un:                                # C8: not findings, and not checked: Nick reads them
        out += [f"**Not checked, for you to read:** {len(un)} sentence(s)"] + [f"- {x}" for x in un] + [""]
    out += [
        f"**Table check:** {res.get('table_check') or 'not run'}",
        "**Editor pass:** " + ("applied" if ed.get("applied") else
                               "refused, the pre-edit draft kept: " + "; ".join(ed.get("problems") or ["?"])),
        "**Figures:** " + "; ".join(res.get("figures") or ["none"]),
        f"**Cost:** this run ${res.get('usd', 0):.2f} ({res.get('calls', 0)} API calls); this month "
        f"${month_usd:.2f} of ${nc['cap']:.2f}",
    ]
    return out


# =============================================================================
# the record
# =============================================================================

def record_path(base, week: int) -> Path:
    return Path(base) / RECORD_REL.format(week=int(week))


def read_record(base, week: int) -> Optional[dict]:
    p = record_path(base, week)
    if not p.is_file():
        return None
    r = json.loads(p.read_text(encoding="utf-8"))
    if r.get("state") not in STATES or int(r.get("week", -1)) != int(week):
        raise Refused(f"{p.name} is malformed (state {r.get('state')!r}, week {r.get('week')!r})")
    return r


def write_record(base, rec: dict) -> None:
    p = record_path(base, rec["week"])
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_bytes((json.dumps(rec, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
    tmp.replace(p)


# =============================================================================
# the commands
# =============================================================================

def parse_command(body: str) -> tuple:
    """("approve", None) | ("revise", instructions) | ("stop", None) | (None, None)."""
    t = (body or "").strip()
    first = t.split("\n", 1)[0].strip().lower().rstrip(".!")
    if first == "approve" and "\n" not in t:
        return "approve", None
    if first == "stop" and "\n" not in t:
        return "stop", None
    m = re.match(r"(?is)^revise\s*:\s*(.+)$", t)
    if m and m.group(1).strip():
        return "revise", m.group(1).strip()
    return None, None


def authorized(author: str, sender: str) -> bool:
    """Invariant 12: Nick's comment, sent by Nick (scripts/apply_entry.authorized's rule)."""
    return str(author or "").lower() == NICK and str(sender or "").lower() == NICK


MISSED = " (missed week)"                            # AN3: the draft issue's title says so
WEEK_TITLE = re.compile(r"^Week (\d+) draft ready(?:" + re.escape(MISSED) + r")?$")


# =============================================================================
# the steps that run Nick's scripts
# =============================================================================

def run_script(base: Path, argv: list, echo=print, env: dict = None) -> tuple:
    """(exit code, output) of `python <argv>` in the engine folder."""
    p = subprocess.run([PY, *argv], cwd=str(base), capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    out = (p.stdout or "") + (p.stderr or "")
    return p.returncode, out


def _load_check_draft(base: Path):
    spec = importlib.util.spec_from_file_location("an1_check_draft", str(Path(base) / "scripts" / "check_draft.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# =============================================================================
# the pipeline
# =============================================================================

@dataclass
class Options:
    mode: str                  # "draft" (the cloud), "preview" (a past week: no state but the usage log),
    #                            "dry-run" (the fake API: nothing outside out_dir)
    out_dir: Path
    run_url: str = ""
    skip_steps: bool = False   # preview / dry-run: the week's Steps 2-7 are already done; never rerun
    skip_gates: tuple = ()     # dry-run only: gates not run here (named in the result)
    missed: bool = False       # AN3: a missed week (the steps run, in the as-of folder; a dry run's too)


def left_line(pub: dict) -> list:
    """What a publish left to do, as one line ([] when nothing)."""
    return [f"**Still to do:** {'; '.join(pub['left'])}."] if pub.get("left") else []


class Pipeline:
    def __init__(self, base, week: int, client, cfg: dict, opts: Options, *, now: Callable[[], datetime],
                 runner: Callable = None, claim_check: Callable = None, echo=print, key: str = None):
        self.base = self.live = Path(base)      # AN3: base is the as-of folder while a missed week is built
        self.missed = bool(opts.missed)
        self.folder = None
        self.week = int(week)
        self.client = client
        self.nc = api.newsletter_config(cfg)
        self.season = (cfg.get("season") or {}).get("current")      # AN2: the season log's header
        self.opts = opts
        self.now = now
        self.runner = runner or (lambda argv: run_script(self.base, argv,
                                                         env=self.folder.env() if self.folder else None))
        self.claim_check = claim_check
        self.key = key
        self._echo = echo
        self.log = []
        out = Path(opts.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        usage = (out / "newsletter_usage.jsonl") if opts.mode == "dry-run" else self.base / api.USAGE_REL
        self.usage = api.UsageLog(usage)
        self.run_id = f"{now().isoformat(timespec='seconds')}-{opts.mode}"

    # -- output
    def echo(self, s: str) -> None:
        s = api.redact(s, self.key)
        self.log.append(s)
        self._echo(s)

    @property
    def writes_state(self) -> bool:
        return self.opts.mode == "draft"

    def path(self, rel: str) -> Path:
        """Where a file this run writes goes: the engine folder in the cloud,
        out_dir otherwise (its name only)."""
        return self.base / rel if self.writes_state else Path(self.opts.out_dir).resolve() / Path(rel).name

    # -- the state this run writes must survive the copy-back
    def check_manifest(self) -> None:
        """Refuse before anything is spent if a state file this run writes isn't in
        config/STATE_MANIFEST.json: the workflow copies back only manifest paths, so
        the record (which stops a second draft) or the usage log (the cap) would be
        lost, and every later firing would draft and spend again."""
        if self.opts.mode == "dry-run":
            return
        from .state_manifest import ManifestError, load
        try:
            man = load(self.base)
        except ManifestError as e:
            raise Refused(f"config/STATE_MANIFEST.json can't be read: {e}") from None
        need = [api.USAGE_REL.as_posix()]
        if self.writes_state:
            need += [RECORD_REL.format(week=self.week), f"assets/WEEK{self.week}_DRAFT.md",
                     f"output/claim_check_week{self.week}.md", f"output/WEEK{self.week}_NEWSLETTER_preview.html",
                     f"output/WEEK{self.week}_NEWSLETTER.html", "config/LAST_WEEK_RECAP.md",
                     slog.LOG_REL.as_posix()]
        missing = [n for n in need if not man.contains(n)]
        if missing:
            raise Refused(f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} not in "
                          "config/STATE_MANIFEST.json: the run's state would be lost at the copy-back "
                          "(and the next firing would draft and spend again). Nothing was called.")

    # -- 0
    def preconditions(self, guard_reason: str = None) -> list:
        """Today's gates, in order; refuse on the first failure. Returns the lines run."""
        done = []
        rec = read_record(self.live, self.week)
        idx = json.loads((self.base / "output/hub_archive/index.json").read_text(encoding="utf-8")) \
            if (self.base / "output/hub_archive/index.json").is_file() else {"issues": []}
        archived = any(int(i.get("week", -1)) == self.week for i in idx.get("issues") or [])
        if self.writes_state:
            if archived:
                raise Skip(f"issue {self.week} is archived already")
            if rec is not None and rec["state"] not in ("failed", "drafting"):
                raise Skip(f"issue {self.week} is drafted already ({rec['state']})")
            if (self.base / f"assets/WEEK{self.week}_DRAFT.md").is_file() and rec is None:
                raise Skip(f"assets/WEEK{self.week}_DRAFT.md exists with no AN1 record: drafted by hand")
        else:
            done.append(f"archived: {'yes' if archived else 'no'}; record: {rec['state'] if rec else 'none'} "
                        f"({self.opts.mode}: not a refusal)")
        if guard_reason:
            done.append(f"window: {guard_reason}")
        for name, argv in (("integrity", ["scripts/verify_project_integrity.py"]),
                           ("check_rosters", ["scripts/check_rosters.py"]),
                           ("check_playerlist", ["scripts/check_playerlist.py"])):
            if name in self.opts.skip_gates:
                if self.opts.mode != "dry-run":
                    raise Refused(f"a gate can be skipped only in a dry run ({name})")
                done.append(f"{name}: skipped in this dry run")
                continue
            rc, out = self.runner(argv)
            done.append(f"{name}: exit {rc}")
            if rc != 0 and name == "check_playerlist" and self.last_issue():
                done[-1] += " (the season is over: no games left to project, so its projections stop nothing)"
                continue
            if rc != 0:
                tail = "\n".join(out.strip().split("\n")[-8:])
                if self.writes_state:
                    raise Refused(f"{name} failed (exit {rc}):\n{tail}")
                self.echo(f"  {name} failed (exit {rc}): a {self.opts.mode} reports it and goes on\n{tail}")
        done.append("engine: " + self.engine_check())
        done.append("season log: " + self.log_check())
        return done

    def last_issue(self) -> bool:
        """This is the schedule's last week's issue: no week follows it (A6)."""
        p = self.base / "config/SCHEDULE.json"
        weeks = json.loads(p.read_text(encoding="utf-8")).get("weeks") if p.is_file() else None
        return bool(weeks) and self.week == max(int(w["week"]) for w in weeks)

    def log_check(self) -> str:
        """AN2: every earlier issue's entry is in the season log before issue N is
        drafted (the drafter reads them all). A draft refuses; a preview or dry run
        reports it."""
        missing = slog.missing_weeks(slog.read(self.base), self.week)
        if not missing:
            return f"weeks 1-{self.week - 1} in" if self.week > 1 else "nothing before week 1"
        spec = str(missing[0]) if len(missing) == 1 else f"{missing[0]}-{missing[-1]}"
        why = (f"{slog.LOG_REL.as_posix()} has no entry for week(s) {slog.ranges(missing)}: the drafter reads "
               f"every earlier issue's entry. Write them first: Actions -> Newsletter -> Run workflow, "
               f"season_log_weeks \"{spec}\" (about $0.30-0.50 a week); then dispatch this week again "
               f"(week {self.week}{', missed_week ticked' if self.missed else ''}).")
        if self.writes_state:
            raise Refused(why)
        return f"MISSING weeks {slog.ranges(missing)} ({self.opts.mode}: not a refusal)"

    def engine_check(self) -> str:
        from .calibration_log import engine_version
        import os
        eng = engine_version(self.base)
        if not eng.get("commit") or eng.get("dirty") is None:
            raise Refused("the engine's commit or cleanliness is unknown (not a git checkout?)")
        msg = f"{eng['commit']}{' (dirty)' if eng['dirty'] else ''}"
        if eng["dirty"]:
            if self.writes_state:
                raise Refused(f"the engine at {eng['commit']} is dirty (uncommitted engine changes)")
            msg += f": a {self.opts.mode} goes on"
        pin = (os.environ.get("ENGINE_COMMIT") or "").strip()
        if pin:
            from .nightly import engine_head
            head = engine_head(self.base)
            if head != pin:
                raise Refused(f"the engine checkout is at {head}, not ENGINE_COMMIT {pin}")
            msg += ", = ENGINE_COMMIT"
        return msg

    # -- AN3: the as-of folder a missed week is built in
    @contextmanager
    def as_of_folder(self):
        """A missed week: everything inside runs in a fresh as-of folder
        (missed_week.build), removed afterwards in the cloud. Any other run:
        the live folder, as always."""
        if not self.missed:
            yield
            return
        self.echo(f"Missed week {self.week}: the as-of folder")
        self.folder = mw.build(self.live, Path(self.opts.out_dir).resolve() / "as_of", self.week, now=self.now(),
                               private=self.writes_state, echo=self.echo)
        self.base = self.folder.path
        try:
            yield
        finally:
            folder, self.folder, self.base = self.folder, None, self.live
            if self.writes_state:
                mw.remove(folder)

    def bring_back(self) -> list:
        """What the run wrote in the as-of folder, into the live one (a dry
        run: only named). [] for an ordinary week."""
        if self.folder is None:
            return []
        got = mw.collect(self.folder, write=self.writes_state)
        self.echo(f"  {'brought back' if self.writes_state else 'would bring back'}: {', '.join(got['back'])}; "
                  f"{got['rows']} title-odds row(s); never: {', '.join(got['kept_out']) or 'none'}")
        return got["back"]

    def missed_line(self) -> str:
        return mw.prompt_line(mw.clock(self.live, self.week), self.now().date())

    def add_missed_line(self) -> None:
        """One line in Part 1 of output/prompts_weekN.md, after its first."""
        from .prepare_prompts import ONLY_UPLOADED
        p = self.base / f"output/prompts_week{self.week}.md"
        text = p.read_text(encoding="utf-8")
        head, sep, rest = text.partition(ONLY_UPLOADED + "\n")
        if not sep:
            raise Refused(f"{p.name}: no prompt opens with the uploaded-files-only line")
        p.write_bytes((head + sep + "\n" + self.missed_line() + "\n" + rest).encode("utf-8"))

    # -- 1
    def steps(self) -> list:
        w = str(self.week)
        # AN3: the tags and the clock as at the close, and the closing line's own seed, so the
        # issue's title odds are the closing run's; a dry run has no network and no lore file
        six = [] if not self.missed else ["--as-of-close", "--seed", str(self.folder.seed)]
        offline = self.missed and self.opts.mode == "dry-run"
        if offline:
            six.append("--allow-incomplete-season-performers")
        plan = [("Step 2 (league history)", ["scripts/update_leaguehistory.py", "--week", w]),
                ("Step 5.75 (records)", ["scripts/backfill_player_records.py"]),
                ("Step 6 (the stats report)", ["scripts/generate_stats_report.py", "--week", w, *six]),
                ("Step 6.5 (its .md)", ["scripts/format_stats_report.py", "--week", w]),
                ("the lore export", ["scripts/review_lore.py", "--export", "--week", w]),
                ("Step 7 (prepare_prompts)", ["scripts/prepare_prompts.py", "--week", w])]
        done = []
        for name, argv in plan:
            if self.opts.skip_steps:
                done.append(f"{name}: skipped ({self.opts.mode}: done when the week was built)")
                continue
            if offline and argv[0] == "scripts/review_lore.py":
                done.append(f"{name}: not run (a dry run's folder has no lore file); the export on file is read")
                continue
            self.echo(f"{name}: python {' '.join(argv)}")
            rc, out = self.runner(argv)
            if rc != 0:
                tail = "\n".join(out.strip().split("\n")[-12:])
                raise Refused(f"{name} failed (exit {rc}):\n{tail}")
            done.append(f"{name}: ok")
        if self.missed:
            self.add_missed_line()
        return done

    # -- the uploads and the prompts
    def uploads(self) -> list:
        from .prepare_prompts import upload_paths
        out = []
        for rel in upload_paths(self.base, self.week):
            r = Path(rel).as_posix()
            if r == LORE_FILE or Path(r).name == Path(LORE_FILE).name:
                raise Refused(f"the uploads name {LORE_FILE}: only output/lore_for_drafting.json is ever sent")
            p = self.base / rel
            if not p.is_file():
                raise Refused(f"an upload is missing: {r}")
            text = p.read_text(encoding="utf-8")
            if r == slog.LOG_REL.as_posix():
                text = slog.text_before(text, self.week)      # AN2: only the issues before this one
            if self.missed and self.folder is None and r == "config/INJURY_OVERRIDES.json":
                text = mw.overrides_text(self.live, self.week)      # AN3: the recap reads what the draft read
            out.append((Path(r).name, text))
        return out

    def prompts(self) -> list:
        from .prepare_prompts import ONLY_UPLOADED, leftovers, prompt_blocks
        p = self.base / f"output/prompts_week{self.week}.md"
        if not p.is_file():
            raise Refused(f"output/prompts_week{self.week}.md is missing (Step 7's prepare_prompts)")
        text = p.read_text(encoding="utf-8")
        blocks = prompt_blocks(text)
        if len(blocks) < 3:
            raise Refused(f"{p.name} has {len(blocks)} prompts, not 3")
        for b in blocks[:3]:
            if not b.startswith(ONLY_UPLOADED + "\n"):
                raise Refused(f"{p.name}: a prompt doesn't open with the uploaded-files-only line")
        if leftovers(text):
            raise Refused(f"{p.name} still has {leftovers(text)}")
        return blocks[:3]

    def conversation(self, uploads):
        return api.Conversation(self.client, self.nc, system=SYSTEM_PROMPT, uploads=uploads,
                                usage_log=self.usage, now=self.now, run=self.run_id, week=self.week,
                                echo=self.echo, key=self.key)

    # -- 2
    def draft(self, conv) -> str:
        p1, p2, p3 = self.prompts()
        parts = []
        for i, prompt in enumerate((p1, p2, p3), 1):
            self.echo(f"Part {i}:")
            reply = conv.ask(prompt, f"part {i}", "draft")
            if i == 3:
                from .newsletter_page import DEK_RE
                if not DEK_RE.search(normalize_dek(reply)):    # 12-08: ask for it alone, once
                    self.echo(f"  no dek line ({dek_shape(reply)}): asking for the dek alone")
                    dek = normalize_dek(strip_fence(conv.ask(DEK_ONLY, "part 3 dek", "fix")))
                    m = DEK_RE.search(dek)
                    if m:
                        reply = reply.rstrip("\n") + "\n\n" + m.group(0).strip() + "\n"
            parts.append(extract_part(reply, i))
        return assemble(*parts)

    def report(self) -> dict:
        p = self.base / f"output/stats_report_week{self.week}.json"
        if not p.is_file():
            raise Refused(f"output/stats_report_week{self.week}.json is missing")
        return json.loads(p.read_text(encoding="utf-8"))

    # -- 3
    def edit(self, conv, draft: str, pull_allowed) -> tuple:
        self.echo("The editor pass:")
        c = conv.fresh()
        edited = strip_fence(c.ask(EDITOR_INSTRUCTION + draft, "editor", "editor")).strip("\n") + "\n"
        probs = editor_problems(draft, edited, week=self.week, pull_allowed=pull_allowed)
        if probs:
            self.echo("  the edit is refused, the pre-edit draft kept: " + "; ".join(probs))
            return draft, {"applied": False, "problems": probs}
        self.echo("  the edit stands")
        return edited, {"applied": True, "problems": []}

    # -- 4
    def check(self, draft: str, *, final: bool) -> tuple:
        if self.claim_check is not None:
            return self.claim_check(draft, final)
        cd = _load_check_draft(self.base)
        report_path = None if self.writes_state else Path(self.opts.out_dir) / f"claim_check_week{self.week}.md"
        # the cloud refreshes the derived lore entries once (as Nick's check does) and records the
        # tags the final draft used; a preview or a dry run only reads the lore file
        refresh = self.writes_state and not getattr(self, "_lore_refreshed", False)
        findings, text, meta = cd.check_week(
            self.base, self.week, draft, refresh_lore=refresh,
            record_usage=self.writes_state and final, report_path=report_path, echo=self.echo)
        self._lore_refreshed = True
        self.unchecked = cd.unchecked_lines(meta)
        return findings, text

    def fix_loop(self, conv, draft: str, pull_allowed) -> tuple:
        rounds = 0
        left = []
        for rnd in range(1, FIX_ROUNDS + 1):
            findings, _ = self.check(draft, final=False)
            targets, unfixable = targets_for(draft, findings, gate_problems(draft, self.week, pull_allowed))
            self.echo(f"Claim check, round {rnd}: {len(findings)} finding(s); {len(targets)} sentence(s) to fix, "
                      f"{len(unfixable)} for Nick")
            if not targets:
                left = unfixable
                break
            rounds = rnd
            c = conv.fresh()
            reps = parse_replacements(c.ask(fix_prompt(targets), f"fix round {rnd}", "fix"), targets)
            draft = apply_replacements(draft, targets, reps)
        findings, _ = self.check(draft, final=True)
        targets, unfixable = targets_for(draft, findings, gate_problems(draft, self.week, pull_allowed))
        left = unfixable + [f"L{t.line}: {'; '.join(t.findings)}: {t.text.strip()[:200]}" for t in targets]
        self.echo(f"Claim check, final: {len(findings)} finding(s); {len(left)} left for Nick")
        return draft, rounds, left

    # -- 5
    def preview(self, draft_path: Path, *, log: bool) -> tuple:
        """Step 9: (ok, table-check line, output tail). log=False is --no-log (the preview)."""
        out = self.path(f"output/WEEK{self.week}_NEWSLETTER{'' if log else '_preview'}.html")
        argv = ["scripts/newsletter_html_generator.py", "--input", str(draft_path), "--output", str(out),
                "--helmet", "assets/helmet.png", "--stats-report", f"output/stats_report_week{self.week}.json"]
        if not log:
            argv.append("--no-log")
        self.echo(f"Step 9{'' if log else ' (preview, --no-log)'}: python {' '.join(argv)}")
        rc, text = self.runner(argv)
        tail = "\n".join(text.strip().split("\n")[-12:])
        for l in tail.split("\n"):
            self.echo(f"  | {l}")
        line = ("every checked table reconciles" if "table check: every checked table reconciles" in text else
                next((l.strip() for l in text.split("\n") if "TABLE CHECK:" in l), f"not reached (exit {rc})"))
        return rc == 0, line, tail

    # -- the whole draft run
    def run_draft(self, guard_reason: str = None) -> dict:
        res = {"week": self.week, "mode": self.opts.mode, "started": self.now().isoformat(timespec="seconds")}
        rec = {"week": self.week, "state": "drafting", "revisions": 0, "history": [],
               "created": res["started"], "run_url": self.opts.run_url}
        if self.missed:
            rec["missed"] = True
        try:
            self.check_manifest()
            res["preconditions"] = self.preconditions(guard_reason)
        except Refused as e:
            res["failed"] = str(e)
            self.write_issue_failed(res)
            return res
        except Skip as e:
            res["skipped"] = str(e)
            self.echo(f"nothing to do: {e}")
            self._write_plan({"kind": "none", "texts": [], "close": False})
            return res
        try:
            if self.writes_state:
                write_record(self.live, rec)
            with self.as_of_folder():                 # AN3: a missed week's; else the live folder
                res["steps"] = self.steps()
                if self.missed:
                    res["missed"] = mw.built_line(self.folder)
                report = self.report()
                pull_allowed = report.get("pull_quote_allowed")
                uploads = self.uploads()
                res["uploads"] = [n for n, _ in uploads]
                conv = self.conv = self.conversation(uploads)
                draft = self.draft(conv)
                res["pre_edit_sha256"] = sha256(draft)
                draft, res["editor"] = self.edit(conv, draft, pull_allowed)
                draft, res["fix_rounds"], res["left"] = self.fix_loop(conv, draft, pull_allowed)
                res["unchecked"] = list(getattr(self, "unchecked", None) or [])
                dpath = self.path(f"assets/WEEK{self.week}_DRAFT.md")
                dpath.parent.mkdir(parents=True, exist_ok=True)
                dpath.write_bytes(draft.encode("utf-8"))
                ok, res["table_check"], tail = self.preview(dpath, log=False)
                res["usd"], res["calls"] = conv.usd, len(conv.calls)
                res["figures"] = figures_line(report)
                from .newsletter_page import dek_of
                res["dek"] = dek_of(draft)
                res["draft"] = draft
                if not ok:
                    raise Refused(f"the preview (Step 9 --no-log) failed: the table check or a gate:\n{tail}")
                res["brought_back"] = self.bring_back()
        except Exception as e:      # noqa: BLE001 -- every stop is recorded and goes to Nick
            known = isinstance(e, (Refused, api.ApiError, api.CapRefused, api.NewsletterConfigError,
                                   mw.MissedWeekRefused))
            res["failed"] = api.redact(str(e) if known else f"{type(e).__name__}: {e}", self.key)
            if getattr(self, "conv", None) is not None:
                res["usd"], res["calls"] = self.conv.usd, len(self.conv.calls)
            if self.writes_state:
                rec.update(state="failed", reason=res["failed"],
                           history=rec["history"] + [{"at": self.now().isoformat(timespec="seconds"),
                                                      "event": "failed", "why": res["failed"][:500]}])
                write_record(self.live, rec)
            self.write_issue_failed(res)
            return res
        # stage 2: only a clean run publishes by itself -- the claim check clean after the loop,
        # the table check passed, and nothing refused (the editor's edit stood)
        clean = not res["left"] and bool(res["editor"]["applied"]) and ok
        auto = self.nc["publish"] == "auto" and self.writes_state and clean
        if self.writes_state:
            rec.update(state="awaiting_approval", draft_sha256=sha256(draft), left=res["left"],
                       editor=res["editor"], usd=res["usd"], table_check=res["table_check"],
                       history=rec["history"] + [{"at": self.now().isoformat(timespec="seconds"),
                                                  "event": "drafted", "usd": res["usd"]}])
            write_record(self.live, rec)
        res["clean"] = clean
        if auto:
            self.echo("newsletter.publish is \"auto\" and the run is clean: publishing")
            try:
                pub = self.publish(rec)
            except (Refused, api.ApiError, api.CapRefused, mw.MissedWeekRefused) as e:
                why = api.redact(str(e), self.key)
                res["auto_fallback"] = f"newsletter.publish is \"auto\", but publishing failed ({why}): approval needed"
                rec = read_record(self.live, self.week) or rec
                if rec.get("state") != "awaiting_approval":
                    rec["state"] = "awaiting_approval"
                    write_record(self.live, rec)
                self.write_issue_ready(res)
                return res
            res["published"] = pub
            self.write_issue_published(res, pub)
        else:
            if self.nc["publish"] == "auto" and self.writes_state:
                res["auto_fallback"] = "newsletter.publish is \"auto\", but the run wasn't clean: approval needed"
            self.write_issue_ready(res)
        return res

    # -- publish (approve, or auto)
    def _why(self, e: Exception) -> str:
        """A stop's reason: a named refusal's own words, else its type too."""
        known = isinstance(e, (Refused, slog.LogRefused, api.ApiError, api.CapRefused))
        return api.redact(str(e) if known else f"{type(e).__name__}: {e}", self.key)

    def publish(self, rec: dict) -> dict:
        """Step 9, the archive, then the recap and the season log. Once the
        issue is in the archive it is published: the record says so at once, and
        nothing after it raises (D4: a dropped connection in the recap read "Not
        done" on an archived issue). "left" names what is still to do."""
        draft_path = self.base / f"assets/WEEK{self.week}_DRAFT.md"
        text = draft_path.read_text(encoding="utf-8")
        if sha256(text) != rec.get("draft_sha256"):
            raise Refused(f"assets/WEEK{self.week}_DRAFT.md changed since it was checked: not published "
                          "(comment `revise:` or build it by hand)")
        # read before anything is published: a refusal here (AN3: a missed week's injury entries) publishes nothing
        uploads = self.uploads() if self.nc["recap"] == "api" else None
        ok, line, tail = self.preview(draft_path, log=True)
        if not ok:
            raise Refused(f"Step 9 failed: {line}\n{tail}")
        rc, out = self.runner(["scripts/archive_issue.py", "--week", str(self.week)])
        if rc != 0:
            raise Refused(f"archive_issue failed (exit {rc}): {out.strip()[-500:]}")
        self.echo(out.strip())
        left = []
        try:
            now = self.now().isoformat(timespec="seconds")
            rec.update(state="published", published=now,
                       history=rec.get("history", []) + [{"at": now, "event": "published"}])
            write_record(self.live, rec)
        except Exception as e:      # noqa: BLE001 -- the issue is archived whatever happens here
            why = self._why(e)
            self.echo(f"  the record: NOT written: {why}")
            left.append(f"the week's record, which still says it awaits approval ({why}): don't approve it again")
        recap = "Nick's (newsletter.recap is \"nick\")"
        c = None
        if self.nc["recap"] == "api":
            # the issue is archived by now: a recap that fails is reported, and never undoes the publish
            # (12-17 and 12-21: "Not published", with the issue already in the archive)
            try:
                c = self.conversation(uploads)
                body = strip_fence(c.ask(RECAP_INSTRUCTION.format(week=self.week) + text, "recap", "recap"))
                (self.base / "config/LAST_WEEK_RECAP.md").write_bytes((body.strip("\n") + "\n").encode("utf-8"))
                recap = f"written by the model (${c.usd:.2f})"
            except Exception as e:      # noqa: BLE001 -- any stop, named or not (D4)
                why = self._why(e)
                self.echo(f"  the recap: NOT written: {why}")
                left.append(f"config/LAST_WEEK_RECAP.md for week {self.week}, before the next draft")
                recap = (f"**NOT written** ({why}). The issue is published; config/LAST_WEEK_RECAP.md is still the "
                         f"week before's, so write week {self.week}'s before the next draft")
                c = None                      # the season log's entry gets a call of its own
        season_log = self.season_log_entry(text, c)
        if season_log.startswith("NOT written"):
            left.append(f"the season log's week {self.week} entry")
        return {"table_check": line, "archive": out.strip().split("\n")[-1], "recap": recap,
                "season_log": season_log, "left": left}

    def log_conversation(self):
        """A lean conversation for one season-log entry: no uploads, nothing cached
        (one call reads the log and the issue once)."""
        return api.Conversation(self.client, self.nc, system=slog.LOG_SYSTEM_PROMPT, uploads=[],
                                usage_log=self.usage, now=self.now, run=self.run_id, week=self.week,
                                echo=self.echo, key=self.key)

    def season_log_entry(self, text: str, recap_conv=None) -> str:
        """AN2: issue N's entry, appended to config/SEASON_LOG.md. In the recap's
        conversation when there is one (the issue and the log are in it already),
        else a lean call of its own. It never undoes the publish: a failure says
        how to write the entry later."""
        later = (f"write it later: Actions -> Newsletter -> Run workflow, season_log_weeks \"{self.week}\"")
        if self.client is None:
            return f"NOT written (no API key here): {later}"
        try:
            if not self.season:
                raise slog.LogRefused("config/league_config.json has no season.current")
            log_text = slog.read(self.base)
            if self.week in slog.weeks_in(log_text):
                return f"week {self.week}'s entry is in the log already: not written again"
            conv = recap_conv if recap_conv is not None else self.log_conversation()
            before = conv.usd
            body = slog.ask_entry(conv, self.week, issue=text, log_text=log_text,
                                  followup=recap_conv is not None)
            blk = slog.block(self.week, slog.issue_dek(self.base, self.week, text), body)
            slog.append(slog.log_path(self.base), self.week, blk, self.season)
        except Exception as e:          # noqa: BLE001 -- any stop, named or not (D4): the issue is published
            why = self._why(e)
            self.echo(f"  the season log entry: NOT written: {why}")
            return f"NOT written ({why}): {later}"
        return f"week {self.week}'s entry appended ({len(blk):,} characters, ${conv.usd - before:.2f})"

    # -- the commands
    def command(self, action: str, instructions: str = None) -> dict:
        self.check_manifest()
        rec = read_record(self.live, self.week)
        if rec is None or rec["state"] != "awaiting_approval":
            st = rec["state"] if rec else "no record"
            self.write_comment([f"Nothing to {action}: week {self.week}'s draft is {st}."], close=False)
            return {"action": action, "done": False, "why": st}
        self.missed = bool(rec.get("missed"))          # AN3: the comment's run reads it from the record
        now = self.now().isoformat(timespec="seconds")
        if action == "stop":
            rec.update(state="stopped", history=rec["history"] + [{"at": now, "event": "stopped"}])
            write_record(self.live, rec)
            self.write_comment([f"Stopped. Week {self.week} is yours to build by hand "
                                f"(assets/WEEK{self.week}_DRAFT.md stays as the last draft)."], close=True)
            return {"action": "stop", "done": True}
        if action == "approve":
            try:
                pub = self.publish(rec)
            except (Refused, api.ApiError, api.CapRefused, mw.MissedWeekRefused) as e:
                why = api.redact(str(e), self.key)
                self.write_comment([f"**Not published:** {why}"], close=False)
                return {"action": "approve", "done": False, "why": why}
            self.write_comment([f"**Published** to the hub's archive: issue {self.week}.", *left_line(pub),
                                f"- Step 9's table check: {pub['table_check']}",
                                f"- {pub['archive']}", f"- The recap: {pub['recap']}",
                                f"- The season log: {pub['season_log']}",
                                "", "The state push and a hub refresh follow; this issue closes when the hub "
                                "is rebuilt."], close=False)
            return {"action": "approve", "done": True, "published": pub}
        if action == "revise":
            if rec.get("revisions", 0) >= MAX_REVISIONS:
                self.write_comment([f"No revisions left ({MAX_REVISIONS} used): `approve`, `stop`, or build "
                                    "it by hand."], close=False)
                return {"action": "revise", "done": False, "why": "no revisions left"}
            return self.revise(rec, instructions)
        raise Refused(f"unknown command {action!r}")

    def revise(self, rec: dict, instructions: str) -> dict:
        res = {"action": "revise"}
        draft_path = self.live / f"assets/WEEK{self.week}_DRAFT.md"
        try:
            with self.as_of_folder():                 # AN3: a missed week's; else the live folder
                work = self.base / f"assets/WEEK{self.week}_DRAFT.md"
                report = self.report()
                pull_allowed = report.get("pull_quote_allowed")
                uploads = self.uploads()
                conv = self.conversation(uploads)
                old = work.read_text(encoding="utf-8")
                self.echo("The revision:")
                c = conv.fresh()
                ask = REVISE_INSTRUCTION.format(instructions=instructions)
                if self.missed:
                    ask = self.missed_line() + "\n\n" + ask
                draft = strip_fence(c.ask(ask + old, f"revision {rec.get('revisions', 0) + 1}",
                                          "revise")).strip("\n") + "\n"
                if sections_in(draft) != list(range(1, 11)):
                    raise Refused(f"the revised draft has sections {sections_in(draft)}, not 1-10")
                draft = one_dek(draft)
                draft, res["editor"] = self.edit(conv, draft, pull_allowed)
                draft, res["fix_rounds"], res["left"] = self.fix_loop(conv, draft, pull_allowed)
                res["unchecked"] = list(getattr(self, "unchecked", None) or [])
                work.write_bytes(draft.encode("utf-8"))
                ok, res["table_check"], tail = self.preview(work, log=False)
                res["usd"], res["calls"] = conv.usd, len(conv.calls)
                if not ok:
                    raise Refused(f"the preview failed:\n{tail}")
                self.bring_back()
        except (Refused, api.ApiError, api.CapRefused, mw.MissedWeekRefused) as e:
            why = api.redact(str(e), self.key)
            rec["history"].append({"at": self.now().isoformat(timespec="seconds"), "event": "revise failed",
                                   "why": why[:500]})
            if draft_path.is_file() and sha256(draft_path.read_text(encoding="utf-8")) != rec.get("draft_sha256"):
                rec["draft_sha256"] = None          # the file is no longer the checked draft
                rec["state"] = "failed"
            write_record(self.live, rec)
            self.write_comment([f"**The revision failed:** {why}"], close=False)
            return {"action": "revise", "done": False, "why": why}
        from .newsletter_page import dek_of
        res.update(dek=dek_of(draft), figures=figures_line(report), draft=draft)
        rec.update(revisions=rec.get("revisions", 0) + 1, draft_sha256=sha256(draft), left=res["left"],
                   history=rec["history"] + [{"at": self.now().isoformat(timespec="seconds"),
                                              "event": "revised", "usd": res["usd"]}])
        write_record(self.live, rec)
        head = [f"**Revision {rec['revisions']} of {MAX_REVISIONS}** ({instructions[:300]})", ""]
        head += status_lines(res, self.nc, self.usage.month_total(self.now()))
        head += ["", commands_text(MAX_REVISIONS - rec["revisions"])]
        self.write_comments_with_draft(head, draft)
        res["done"] = True
        return res

    # -- the issue's files (the workflow posts them)
    def _write_plan(self, plan: dict) -> None:
        out = Path(self.opts.out_dir)
        files = []
        for i, text in enumerate(plan.pop("texts")):
            f = out / f"post_{i:02d}.md"
            f.write_bytes(api.redact(text, self.key).encode("utf-8"))
            files.append(f.name)
        plan["files"] = files
        (out / "plan.json").write_bytes((json.dumps(plan, indent=2) + "\n").encode("utf-8"))

    def _header(self, title: str) -> list:
        return [f"**{title}** (drafted by `{self.nc['model']}`, effort {self.nc['effort']}"
                + (f"; [the run]({self.opts.run_url})" if self.opts.run_url else "") + ")", ""]

    def write_issue_ready(self, res: dict) -> None:
        preview = self.opts.mode != "draft"
        head = self._header(f"Week {self.week} draft ready" + (f" ({self.opts.mode}: not for publishing)"
                                                              if preview else ""))
        head += status_lines(res, self.nc, self.usage.month_total(self.now()))
        if res.get("missed"):
            head += ["", f"**Missed week:** {res['missed']}"]
        if res.get("auto_fallback"):
            head += ["", res["auto_fallback"]]
        head += ["", commands_text(MAX_REVISIONS) if not preview else
                 "No commands: this is a preview of a past week (nothing will be published)."]
        title = (f"Week {self.week} draft ready" + (MISSED if self.missed else "")) if not preview else \
            f"Week {self.week} preview draft ({self.opts.mode})"
        texts = self.body_and_comments(head, res["draft"])
        self._write_plan({"kind": "issue", "title": title, "labels": [LABEL if not preview else LABEL_PREVIEW],
                          "texts": texts, "close": False})      # a preview stays open for Nick to read

    def write_issue_published(self, res: dict, pub: dict) -> None:
        head = self._header(f"Week {self.week} published automatically")
        head += status_lines(res, self.nc, self.usage.month_total(self.now()))
        head += ["", *left_line(pub), f"- Step 9: {pub['table_check']}", f"- {pub['archive']}", f"- The recap: {pub['recap']}",
                 f"- The season log: {pub['season_log']}"]
        texts = self.body_and_comments(head, res["draft"])
        self._write_plan({"kind": "issue", "title": f"Week {self.week} published", "labels": [LABEL],
                          "texts": texts, "close": True, "published": True})

    def write_issue_failed(self, res: dict) -> None:
        head = self._header(f"Week {self.week}: the automatic draft stopped")
        head += [f"**Why:** {res['failed']}", ""]
        if res.get("preconditions"):
            head += ["**Gates:** " + "; ".join(res["preconditions"])]
        if res.get("steps"):
            head += ["**Steps:** " + "; ".join(res["steps"])]
        try:
            month = self.usage.month_total(self.now())
        except api.ApiError:
            month = float("nan")
        head += [f"**Cost:** this run ${res.get('usd', 0):.2f} ({res.get('calls', 0)} API calls); this month "
                 f"${month:.2f}"]
        head += ["", "Nothing was published. Fix what it names, then run it again: Actions -> Newsletter -> "
                 f"Run workflow, week {self.week}, {'missed_week and ' if self.missed else ''}retry ticked. "
                 "Or build the issue by hand."]
        title = (f"Newsletter week {self.week}: the draft stopped" if self.opts.mode == "draft"
                 else f"Week {self.week} {self.opts.mode}: stopped")
        self._write_plan({"kind": "issue", "title": title, "labels": [LABEL_FAILED],
                          "texts": ["\n".join(head) + "\n"], "close": False})

    def write_comment(self, lines: list, *, close: bool) -> None:
        self._write_plan({"kind": "comments", "texts": ["\n".join(lines) + "\n"], "close": close})

    def write_comments_with_draft(self, head: list, draft: str) -> None:
        self._write_plan({"kind": "comments", "texts": self.body_and_comments(head, draft), "close": False})

    def body_and_comments(self, head: list, draft: str) -> list:
        """The status, then the whole draft: in the body if it fits, else in
        comments after it, in order."""
        top = "\n".join(head) + "\n\n---\n\n"
        if len(top) + len(draft) <= BODY_LIMIT:
            return [top + draft]
        pieces = split_markdown(draft, BODY_LIMIT - 200)
        n = len(pieces)
        return [top + f"*The draft follows in {n} comment(s).*\n"] + \
            [f"*Draft, part {i} of {n}*\n\n" + p for i, p in enumerate(pieces, 1)]


# =============================================================================
# AN2: the season log's backfill (scripts/auto_newsletter.py season-log)
# =============================================================================

LABEL_LOG = "newsletter-log"
# the backfill's estimate: tokens per character (the price list's tokenizer, ~3.3
# characters a token for English prose) and the thinking a call is assumed to spend
EST_CHARS_PER_TOKEN = 3.3
EST_OUTPUT_TOKENS = 4_500


def season_log_estimate(base, weeks: list, nc: dict, log_text: str = None) -> dict:
    """The backfill's expected cost before it runs: each week's issue, the log so
    far (an entry ~1,500 characters a week) and the instruction, uncached, plus
    EST_OUTPUT_TOKENS of thinking and text. An estimate, not the cap's worst case
    (that is checked before every call, as for every call)."""
    pr = nc["prices"]
    have = len(slog.weeks_in(log_text)) if log_text else 0
    rows = []
    for i, w in enumerate(weeks):
        p = Path(base) / "assets" / f"WEEK{int(w)}_DRAFT.md"
        chars = (len(p.read_text(encoding="utf-8")) if p.is_file() else 40_000) + 1_500 * (have + i) \
            + len(slog.STANDALONE_INSTRUCTION)
        tok_in = chars / EST_CHARS_PER_TOKEN
        usd = (tok_in * pr["input"] + EST_OUTPUT_TOKENS * pr["output"]) / 1e6
        rows.append({"week": int(w), "input_tokens": int(tok_in), "usd": round(usd, 4)})
    return {"weeks": rows, "usd": round(sum(r["usd"] for r in rows), 2)}


def season_log_run(base, spec: str, client, cfg: dict, opts: Options, *, now, echo=print, key: str = None) -> dict:
    """Write the season log's entries for `spec` ("1-7", "8"): one model call a
    week, in order, each seeing the entries before it (modules/season_log.backfill).
    opts.mode "season-log" writes config/SEASON_LOG.md (the cloud); "dry-run"
    writes a copy in opts.out_dir and nothing else. Writes the issue's plan
    (plan.json, post_00.md) for the workflow. Returns {"weeks", "written",
    "stopped", "usd", "failed"}."""
    base = Path(base)
    res = {"spec": spec, "written": [], "stopped": None, "usd": 0.0, "failed": None}
    try:
        weeks = slog.parse_weeks(spec)
    except slog.LogRefused as e:
        weeks, res["failed"] = [], str(e)
    p = Pipeline(base, weeks[-1] if weeks else 1, client, cfg, opts, now=now, echo=echo, key=key)
    spec_label = slog.ranges(weeks) if weeks else str(spec)
    out_dir = Path(opts.out_dir)
    if opts.mode == "dry-run":
        log_file = out_dir / slog.LOG_REL.name
        real = slog.read(base)
        if real is not None and not log_file.exists():
            log_file.write_bytes(real.encode("utf-8"))
    elif opts.mode == "season-log":
        log_file = slog.log_path(base)
    else:
        raise Refused(f"season_log_run: mode {opts.mode!r}")
    if not res["failed"]:
        try:
            if opts.mode != "dry-run":
                from .state_manifest import ManifestError, load
                try:
                    man = load(base)
                except ManifestError as e:
                    raise Refused(f"config/STATE_MANIFEST.json can't be read: {e}") from None
                missing = [n for n in (api.USAGE_REL.as_posix(), slog.LOG_REL.as_posix()) if not man.contains(n)]
                if missing:
                    raise Refused(f"{', '.join(missing)} not in config/STATE_MANIFEST.json: the entries would be "
                                  "lost at the copy-back. Nothing was called.")
            if not p.season:
                raise Refused("config/league_config.json has no season.current")
            if client is None:
                raise Refused("no API client (the secret ANTHROPIC_NEWSLETTER_KEY)")
            log_text = log_file.read_text(encoding="utf-8") if log_file.is_file() else None
            todo = [w for w in weeks if w not in slog.weeks_in(log_text)]
            est = season_log_estimate(base, todo, p.nc, log_text)
            month = p.usage.month_total(now())
            echo(f"season log, weeks {spec_label}: {len(todo)} to write; estimate ${est['usd']:.2f} "
                 f"(this month so far ${month:.2f} of ${p.nc['cap']:.2f}; each call is checked against the cap)")

            def make_conv(w):
                return api.Conversation(client, p.nc, system=slog.LOG_SYSTEM_PROMPT, uploads=[], usage_log=p.usage,
                                        now=now, run=p.run_id, week=w, echo=p.echo, key=key)
            rows = slog.backfill(base, weeks, make_conv, log_file=log_file, season=p.season, echo=p.echo,
                                 stop_on=(api.ApiError, api.CapRefused))
        except (Refused, slog.LogRefused, api.ApiError, api.CapRefused) as e:
            res["failed"] = api.redact(str(e), key)
            rows = []
        res["rows"] = [{k: (api.redact(v, key) if k == "why" else v) for k, v in r.items() if k != "block"}
                       for r in rows]
        res["written"] = [r["week"] for r in rows if r.get("done")]
        stop = next((r for r in rows if r.get("stop")), None)
        res["stopped"] = stop and f"week {stop['week']}: {api.redact(stop['why'], key)}"
        res["usd"] = round(sum(r.get("usd", 0.0) for r in rows), 6)
    else:
        rows = []
    res["log_file"] = str(log_file)
    try:
        month = p.usage.month_total(now())
    except api.ApiError:
        month = float("nan")
    bad = res["failed"] or res["stopped"]
    head = [f"**Season log, weeks {spec_label}**" + (" (dry run: a copy, nothing committed)"
                                                    if opts.mode == "dry-run" else "")
            + (f" ([the run]({opts.run_url}))" if opts.run_url else ""), ""]
    if res["failed"]:
        head += [f"**Not run:** {res['failed']}", ""]
    for r in res.get("rows", []):
        head.append(f"- Week {r['week']}: " + (f"written ({r['chars']:,} characters, ${r['usd']:.2f})" if r.get("done")
                                               else api.redact(r["why"], key)))
    if res["stopped"]:
        head += ["", f"**Stopped at {res['stopped']}.** Later weeks wait for it: fix it and run again "
                 "(weeks already written are skipped)."]
    head += ["", f"**Cost:** this run ${res['usd']:.2f}; this month ${month:.2f} of ${p.nc['cap']:.2f}."]
    entries = [r["block"] for r in rows if r.get("done")]
    if entries:
        head += ["", "The entries written follow (the drafter reads them; a number in them is the issue's, "
                 "never a source)."]
    texts = p.body_and_comments(head, "\n".join(entries)) if entries else ["\n".join(head) + "\n"]
    title = f"Season log: weeks {spec_label}" + (" stopped" if bad else "") + \
        (" (dry run)" if opts.mode == "dry-run" else "")
    p._write_plan({"kind": "issue", "title": title, "labels": [LABEL_FAILED if bad else LABEL_LOG],
                   "texts": texts, "close": False})
    return res
