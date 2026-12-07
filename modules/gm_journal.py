"""
gm_journal.py -- the GM agent's strategy journal: Nick's own entries, one
file in the private state repo (G1; claude/HANDOFF_G1_GM_ENGINE_TOOLS_2026-11-30.md
s.4; GM_AGENT_BRAINSTORM s.4 and s.7.2).

    parse(title) -> {"kind": "journal", "tag", "text"}     a "Journal:" phone entry
    format_title(p) -> str                                  its canonical title
    render(entries) -> str                                  the file's text
    read(base) -> [entry]                                   the file's entries (raises on a line it can't read)
    add_change(base, p, *, at, issue=None, gm=None) -> change   the file with the entry added (writes nothing)
    write_change(base, change)                              the one writer
    applied_issue(base, issue) -> entry or None             already in the journal?
    applied_gm(base, code) -> entry or None                 GM5: a hub GM receipt already in the journal?

THE ENTRY (a phone entry, applied by scripts/apply_entry.py like any other):

    Journal: [decision] No Duren in his first few weeks back
    Journal: [goal] Win the League Championship; the Cup's 6th keeper next
    Journal: Garrett asked about Siakam: wants a C back

  An optional leading tag, one of TAGS; without one the entry is untagged
  (no tag is invented). The text is kept as typed.

THE FILE (config/GM_JOURNAL.md, in config/STATE_MANIFEST.json): a header, then
the entries NEWEST FIRST, one bullet each, grouped under the month (league
clock):

    ## November 2026

    - 2026-11-30 07:48 Pacific \u00b7 [decision] \u00b7 Nick \u00b7 No Duren in his first few weeks back (#31)

  Each entry: the date and time (the issue's opening, league clock), the tag,
  who it is from, the text, and the entry's id. WHO: "Nick" -- every entry is
  Nick's own: a phone entry from his own issue (apply_entry's author check), or
  (GM5) a line his own hub GM proposed and HE saved (a GM receipt, applied only
  when its manager is the commissioner: gm_moves.apply_receipt). The GM's own
  suggestions are never journal entries until he taps Save: the GM quotes his
  decisions only.

  THE ID (GM5, 12-07): the issue, "(#12)", or the hub GM's receipt, "(GM #K7Q2)"
  (move_ledger.GM_CODE_RE's alphabet; the time is the receipt's, the Worker's
  clock). The parser reads both forms; the lines already in the file are
  unchanged (render(read(file)) == file, a test pins it on the real file).

  The file is rewritten whole from its entries (render(read(...) + new)), so
  the order and the grouping are always the rule's. A line it cannot read
  RAISES: an edit by hand is never silently dropped.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Optional

JOURNAL = Path("config") / "GM_JOURNAL.md"
TAGS = ("decision", "goal", "trade", "watch", "note")
FORM = "Journal: [decision|goal|trade|watch|note] <text>  (the tag optional)"
WHO = "Nick"
TITLE = "# GM journal"
INTRO = ("Nick's decisions, goals, trade talks and things to watch, newest first. Written only by "
         "`Journal:` phone entries (modules/gm_journal.py); the GM agent reads it and quotes it, and never "
         "writes it.")
SEP = " \u00b7 "
RE_TITLE = re.compile(r"^\s*journal\s*:\s*(?P<rest>.*?)\s*$", re.I | re.S)
RE_TAG = re.compile(r"^\[(?P<tag>[^\]]*)\]\s*(?P<text>.*)$", re.S)
GM_CODE = r"[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{4}"     # = move_ledger.GM_CODE_RE's (a test pins it)
RE_LINE = re.compile(r"^- (?P<at>\d{4}-\d{2}-\d{2} \d{2}:\d{2}) Pacific" + re.escape(SEP)
                     + r"(?:\[(?P<tag>[a-z]+)\]" + re.escape(SEP) + r")?(?P<who>[A-Za-z]+)" + re.escape(SEP)
                     + r"(?P<text>.*?) \((?:#(?P<issue>\d+)|GM #(?P<gm>" + GM_CODE + r"))\)$")
RE_GM = re.compile(r"^" + GM_CODE + r"$")
RE_MONTH = re.compile(r"^## (?P<month>[A-Z][a-z]+ \d{4})$")
RE_ANY = re.compile(r"^\s*journal\b", re.I)


class JournalRefused(ValueError):
    """Not a journal entry; the message says why and gives the form."""


def _refuse(why: str) -> JournalRefused:
    return JournalRefused(f"{why}\n\nThe form: `{FORM}`")


def parse(title: str) -> dict:
    m = RE_TITLE.match(title or "")
    if not m:
        raise _refuse(f"{title!r} is not a journal entry.")
    rest = m["rest"]
    if "\n" in rest:
        raise _refuse("One entry per issue, on one line.")
    tag = None
    t = RE_TAG.match(rest)
    if t:
        tag = t["tag"].strip().lower()
        if tag not in TAGS:
            raise _refuse(f"[{t['tag']}] is not a tag ({', '.join(TAGS)}).")
        rest = t["text"].strip()
    if not rest:
        raise _refuse("A journal entry with no text.")
    if re.search(r"\((?:GM )?#\w+\)\s*$", rest):
        raise _refuse("The text may not end with an issue reference like (#12) or (GM #K7Q2): the journal "
                      "adds its own.")
    return {"kind": "journal", "tag": tag, "text": rest}


def format_title(p: dict) -> str:
    return "Journal: " + (f"[{p['tag']}] " if p.get("tag") else "") + p["text"]


def ref(e: dict) -> str:
    """The entry's id as the file writes it: "#12" (an issue) or "GM #K7Q2" (a hub GM receipt)."""
    if e.get("issue") is not None:
        return f"#{int(e['issue'])}"
    if e.get("gm") and RE_GM.match(str(e["gm"])):
        return f"GM #{e['gm']}"
    raise ValueError("a journal entry's id is an issue number or a GM receipt code")


def line(e: dict) -> str:
    return (f"- {e['at']} Pacific{SEP}" + (f"[{e['tag']}]{SEP}" if e.get("tag") else "")
            + f"{e['who']}{SEP}{e['text']} ({ref(e)})")


def order(e: dict) -> tuple:
    """Newest first by time; a tie by issue (newest first), and a GM receipt after the issues of its minute."""
    return (e["at"], int(e["issue"]) if e.get("issue") is not None else 0, e.get("gm") or "")


def render(entries) -> str:
    """The file: the header, then the entries newest first under their month
    (ties by issue, newest first)."""
    es = sorted(entries, key=order, reverse=True)
    out = [TITLE, "", INTRO]
    month = None
    for e in es:
        mo = datetime.strptime(e["at"][:7], "%Y-%m").strftime("%B %Y")
        if mo != month:
            out += ["", f"## {mo}", ""]
            month = mo
        out.append(line(e))
    return "\n".join(out) + "\n"


def parse_file(text: str) -> list:
    """The entries of a journal file; RAISES on any line that is neither the
    header, a month heading, a blank nor an entry."""
    out = []
    for i, ln in enumerate(text.splitlines(), 1):
        s = ln.rstrip()
        if not s or s == TITLE or s == INTRO or RE_MONTH.match(s):
            continue
        m = RE_LINE.match(s)
        if not m:
            raise ValueError(f"{JOURNAL.as_posix()} line {i} is not a journal entry: {s[:80]!r} "
                             "(the file is written only by Journal: entries)")
        e = {"at": m["at"], "tag": m["tag"], "who": m["who"], "text": m["text"],
             "issue": int(m["issue"]) if m["issue"] else None}
        if m["gm"]:
            e["gm"] = m["gm"]                         # GM5: a phone entry's dict is unchanged (no "gm" key)
        out.append(e)
    return out


def read(base) -> list:
    p = Path(base) / JOURNAL
    if not p.is_file():
        return []
    return parse_file(p.read_text(encoding="utf-8"))


def applied_issue(base, issue: int) -> Optional[dict]:
    for e in read(base):
        if e.get("issue") is not None and int(e["issue"]) == int(issue):
            return e
    return None


def applied_gm(base, code: str) -> Optional[dict]:
    """GM5: the entry a hub GM receipt already made (its code), or None: the apply is idempotent."""
    for e in read(base):
        if e.get("gm") and e["gm"] == code:
            return e
    return None


def add_change(base, p: dict, *, at: datetime, issue: int = None, gm: str = None) -> dict:
    """{"before", "after", "entry", "cause"}: the file with the entry added.
    at: the issue's opening (or the GM receipt's time) on the league clock.
    The id is exactly one of issue (a phone entry) or gm (GM5: a hub GM
    receipt's code). Writes nothing."""
    if at.tzinfo is None:
        raise ValueError("the journal's time is the league clock (an aware datetime)")
    if (issue is None) == (gm is None):
        raise ValueError("a journal entry's id is its issue number or its GM receipt code (exactly one)")
    if gm is not None and not RE_GM.match(str(gm)):
        raise ValueError("not a GM receipt code")
    if issue is not None and applied_issue(base, issue) is not None:
        raise JournalRefused(f"issue #{issue} is already in the journal")
    if gm is not None and applied_gm(base, gm) is not None:
        raise JournalRefused(f"GM #{gm} is already in the journal")
    from .league_clock import league_tz
    t = at.astimezone(league_tz())
    entry = {"at": t.strftime("%Y-%m-%d %H:%M"), "tag": p.get("tag"), "who": WHO, "text": p["text"],
             "issue": int(issue) if issue is not None else None}
    if gm is not None:
        entry["gm"] = gm
    old = read(base)
    p0 = Path(base) / JOURNAL
    before = p0.read_text(encoding="utf-8") if p0.is_file() else None
    after = render(old + [entry])
    return {"before": before, "after": after, "entry": entry,
            "cause": f"journal entry {ref(entry)}" + (f" [{entry['tag']}]" if entry["tag"] else "")}


def write_change(base, change: dict) -> Path:
    """THE ONE WRITER of config/GM_JOURNAL.md (a test pins it)."""
    p = Path(base) / JOURNAL
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".md.tmp")
    tmp.write_text(change["after"], encoding="utf-8", newline="\n")
    tmp.replace(p)
    return p
