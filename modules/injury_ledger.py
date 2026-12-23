"""
injury_ledger.py -- IS1 (claude/HANDOFF_IS1_INJURY_LEDGER_MINUTES_REST_2026-12-17.md; Nick 12-17: "this guy has a grade 2
hamstring strain: on average, how long has that kept a guy out?"): ONE RECORD PER INJURY, in one shape, with the first
timeline the news gave and the day he really came back. Nothing here is read by a price.

    output/injury_ledger.jsonl        (league state, append-only, CROSS-SEASON: never reset)

THE FILE IS EVENTS, one JSON object a line, never rewritten; episodes() folds them into the records:
    open      an injury entry began ("opened", the entry as it was saved)
    started   his last game before it, from the game logs (or the entry's own day when he hasn't played)
    entry     the entry's return date moved
    news      a news check said something new about it: fields, or a timeline
    close     the entry went (Remove, "he's back", the nightly's own removal)
    reopen    an entry again before he has played: the same injury
    returned  the first game he played after it, FROM THE GAME LOGS ONLY (never the model, never Nick's date)
    end       it ended without a return: "out for the season", "season ended", "out of reach"

ONE EPISODE, folded (made up):
    {"id": "2026-27/marcus webb/2026-12-02", "season": "2026-27", "player": "Marcus Webb", "nba_team": "AAA",
     "opened": "2026-12-02", "started": "2026-12-01", "started_from": "last game",
     "body_part": "hamstring", "side": "left", "type": "strain", "grade": 2,
     "fields_from": {"said": "...", "source": "ESPN", "url": "https://..."},
     "first_timeline": {"kind": "range", "said": "...", "low": 28, "high": 42, "from": "2026-12-02", "on": "2026-12-02",
                        "source": "ESPN", "url": "https://..."},
     "first_timeline_days": [29, 43],          counted from "started"; high None: "at least"
     "updates": [{"on", "from": "news" | "entry", "kind", "return_date", "said", "source", "url", "by"}],
     "first_return": "2027-01-10",             the first return date the entry gave (IJ2)
     "entry_return": "2027-01-13", "entry_open": false, "closed": "2027-01-08",
     "returned": "2027-01-07", "days_out": 37, "ended": "returned"}
A field the news didn't give is None, never guessed. first_timeline "kind" is the news check's ("date", "range",
"reeval": a re-evaluation window, NOT a return; "season"); the reader decides what to compare.

WHERE IT COMES FROM (sync, the one writer; idempotent: each event names its source row, "src", and is written once):
  - the entries: output/override_history.jsonl, every change to INJURY_OVERRIDES whoever made it (a card, a phone entry,
    the desk, the nightly), and the entries from before that history;
  - the fields and timelines: the news checks in output/injury_drafts.json about this injury, saved or not, as
    injury_drafts.check_answer checked them (details; the cited quote). Only the checked words: trace();
  - his games: data/player_actuals.json.
sync runs inside every write of INJURY_OVERRIDES (scripts/overrides.write_change; soft: a ledger that fails never
costs an entry) and in the nightly's injury step, which fills the returns, for closed episodes too.

THE FIELDS ARE TRACED (trace): each must be in the quote the model gives for it, by the words below. A side or a type
must sit beside the body part when the quote names two ("right hamstring strain and left ankle sprain"). A grade only
on a sprain or a strain. What fails is dropped with its reason.

THE ANALYSIS: time_out() is the ledger's own read, episodes by body part and type with their median days out. IJ2:
modules/injury_score scores our first return dates against the real ones; "how long do injuries like this last" is
modules/injury_history's to answer, from the NBA reports (the ledger is too thin for it).
"""

from __future__ import annotations

import json
import re
import statistics
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

LEDGER_REL = Path("output") / "injury_ledger.jsonl"
SCHEMA = 1
EVENTS = ("open", "started", "entry", "news", "close", "reopen", "returned", "end")
FIELDS = ("body_part", "side", "type", "grade")
SIDES = ("left", "right")
GRADED = ("sprain", "strain")
LEAD_DAYS = 14                # a check this long before the entry was saved is about the same injury
REACH_DAYS = 30               # closed and no game log of him for this long: out of reach
# body part -> the words that name it in a quote (the enum the prompt offers is the keys: one definition)
BODY_PARTS = {
    "head": r"head|concussion|facial|face|nose|nasal|jaw|orbital", "eye": r"eye|corneal", "neck": r"neck|cervical",
    "shoulder": r"shoulder|rotator cuff|labrum|ac joint", "elbow": r"elbow", "wrist": r"wrist", "hand": r"hand|metacarpal",
    "finger": r"finger", "thumb": r"thumb", "ribs": r"ribs?|rib cage|chest|pectoral", "back": r"back|lumbar|spine|disc",
    "abdomen": r"abdom\w*|oblique|core muscle|hernia", "hip": r"hips?", "groin": r"groin|adductor",
    "hamstring": r"hamstring", "quad": r"quad|quadriceps|thigh", "knee": r"knee|acl|mcl|pcl|menisc\w+|patell\w+",
    "calf": r"calf|calves|soleus", "shin": r"shin|tibia\w*|fibula\w*|lower leg", "achilles": r"achilles",
    "ankle": r"ankle", "foot": r"foot|feet|metatarsal|plantar|heel|navicular", "toe": r"toe",
}
TYPES = {
    "sprain": r"sprain\w*", "strain": r"strain\w*|pulled", "fracture": r"fractur\w*|broken|broke",
    "soreness": r"sore|soreness|tight|tightness", "surgery": r"surger\w+|surgical\w*|operation|arthroscop\w+",
    "illness": r"ill|illness|flu|virus|sick|infection", "rest": r"rest(?:ing|ed)?(?! of\b)|load management",
    "personal": r"personal", "other": r".*",
}
GRADE_WORDS = {"1": 1, "one": 1, "i": 1, "2": 2, "two": 2, "ii": 2, "3": 3, "three": 3, "iii": 3}
GRADE_RE = re.compile(r"\bgrade[\s-]+(1|2|3|one|two|three|iii|ii|i)\b", re.I)
NEAR = r"(?:\W+\w+){0,2}?\W+"          # at most two words between a side or a type and the body part


class LedgerError(ValueError):
    """The ledger file is malformed (never repaired here)."""


# =============================================================================
# the fields, traced to the quote
# =============================================================================

def _words(pattern: str) -> re.Pattern:
    return re.compile(rf"\b(?:{pattern})\b", re.I)


def body_parts_in(quote: str) -> list:
    """The body parts a quote names, in its order. "back" counts only as a body part ("back spasms", "lower back"),
    never the return ("expected back", "back in two weeks")."""
    hits = []
    for part, pat in BODY_PARTS.items():
        for m in _words(pat).finditer(quote):
            if part == "back" and m.group(0).lower() == "back" and not re.search(
                    r"\b(?:lower|upper|mid|sore|stiff|his)\W+$", quote[:m.start()], re.I) and not re.match(
                    r"\W+(?:spasm|injur|sore|tight|strain|sprain|surg|contusion|stiff|issue|pain)", quote[m.end():], re.I):
                continue
            hits.append((m.start(), part))
    return list(dict.fromkeys(p for _i, p in sorted(hits)))


def types_in(quote: str) -> list:
    return [t for t, pat in TYPES.items() if t != "other" and _words(pat).search(quote)]


def trace(claim: Optional[dict], quote) -> tuple:
    """(fields, dropped): the model's fields that `quote` really says, None for the rest, and the reason each claimed
    one was dropped ("grade 2: not in the quote"). claim: {"body_part", "side", "type", "grade"}."""
    q = str(quote or "")
    c = claim if isinstance(claim, dict) else {}
    out, dropped = dict.fromkeys(FIELDS), []

    def no(field, why):
        dropped.append(f"{field} {c.get(field)!r}: {why}")
    part, side, typ, grade = (c.get(f) for f in FIELDS)
    parts, types = body_parts_in(q), types_in(q)
    if part is not None:
        if part not in BODY_PARTS:
            no("body_part", "not on the list")
        elif part not in parts:
            no("body_part", "not in the quote")
        else:
            out["body_part"] = part
    here = BODY_PARTS.get(out["body_part"]) if out["body_part"] else None
    if side not in (None, "none"):
        if side not in SIDES:
            no("side", "not left or right")
        elif not _words(side).search(q):
            no("side", "not in the quote")
        elif here is None:
            no("side", "no body part to put it on")
        elif all(_words(s).search(q) for s in SIDES) and not re.search(rf"\b{side}\b{NEAR}(?:{here})\b", q, re.I):
            no("side", "the quote names both sides, and this one isn't beside the body part")
        else:
            out["side"] = side
    if typ is not None:
        if typ not in TYPES:
            no("type", "not on the list")
        elif typ != "other" and typ not in types:
            no("type", "not in the quote")
        elif typ != "other" and here and len(parts) > 1 and len([t for t in types]) > 1 and not (
                re.search(rf"\b(?:{here})\b{NEAR}(?:{TYPES[typ]})\b", q, re.I)
                or re.search(rf"\b(?:{TYPES[typ]})\b{NEAR}(?:{here})\b", q, re.I)):
            no("type", "the quote names two injuries, and this type isn't beside the body part")
        elif typ == "other" and out["body_part"] is None:
            no("type", "nothing in the quote says what it is")
        else:
            out["type"] = typ
    if grade is not None:
        said = {GRADE_WORDS[m.group(1).lower()] for m in GRADE_RE.finditer(q)}
        if grade not in (1, 2, 3) or isinstance(grade, bool):
            no("grade", "not 1, 2 or 3")
        elif out["type"] not in GRADED:
            no("grade", "only a sprain or a strain has one")
        elif said != {grade}:
            no("grade", "not in the quote" if grade not in said else "the quote gives more than one")
        else:
            out["grade"] = grade
    return out, dropped


def read_quote(quote) -> dict:
    """What a quote alone supports, for the answers stored before the model was asked for fields (the backfill): a
    part, a side, a type or a grade only when the quote names exactly one."""
    q = str(quote or "")
    parts, types = body_parts_in(q), types_in(q)
    sides = [s for s in SIDES if _words(s).search(q)]
    grades = {GRADE_WORDS[m.group(1).lower()] for m in GRADE_RE.finditer(q)}
    claim = {"body_part": parts[0] if len(parts) == 1 else None, "side": sides[0] if len(sides) == 1 else None,
             "type": types[0] if len(types) == 1 else None, "grade": next(iter(grades)) if len(grades) == 1 else None}
    return trace(claim, q)[0]


# =============================================================================
# the first timeline
# =============================================================================

BASIS_RE = re.compile(r"^(?:(?P<least>at least) )?(?P<lo>[\d.]+)(?:-(?P<hi>[\d.]+))? (?P<unit>day|week)s? from (?P<m>\d\d)-(?P<d>\d\d)$")


def _near_year(m: int, d: int, on: date) -> date:
    """MM-DD as the day nearest before (or at most a week after) `on`: a basis carries no year."""
    for y in (on.year, on.year - 1):
        v = date(y, m, d)
        if v <= on + timedelta(days=7):
            return v
    return date(on.year, m, d)


def timeline(ck: Optional[dict], on: date) -> Optional[dict]:
    """A checked answer's timeline: {"kind", "low", "high" (days; high None: "at least"), "from", "date", "said"}, or
    None. Read from the engine's own basis ("4-6 weeks from 12-02"), so old answers read the same as new ones."""
    ck = ck or {}
    k = ck.get("kind")
    if k not in ("date", "range", "reeval", "season") or ck.get("no_source") or ck.get("no_trusted_source"):
        return None
    out = {"kind": k, "low": None, "high": None, "from": None, "date": None, "said": ck.get("quote")}
    if k == "season":
        return out
    if k == "date":
        if not ck.get("date") or date.fromisoformat(ck["date"]) <= on:
            return None                                  # a day already here says he's back, not how long
        return {**out, "date": ck["date"]}
    m = BASIS_RE.match(str(ck.get("basis") or ""))
    if m is None:                                        # "re-evaluated Dec. 24"
        return {**out, "date": ck["reeval_end"]} if ck.get("reeval_end") else None
    w = 7 if m["unit"] == "week" else 1
    lo = float(m["lo"]) * w
    hi = None if m["least"] else float(m["hi"] or m["lo"]) * w
    return {**out, "low": int(-(-lo // 1)), "high": None if hi is None else int(-(-hi // 1)),
            "from": _near_year(int(m["m"]), int(m["d"]), on).isoformat()}


def timeline_days(t: Optional[dict], started: Optional[str]) -> Optional[list]:
    """[low, high] days from the injury day, or None. high None: "at least"."""
    if not t or not started:
        return None
    s = date.fromisoformat(started)
    if t.get("date"):
        n = (date.fromisoformat(t["date"]) - s).days
        return [n, n]
    if t.get("from") is None or t.get("low") is None:
        return None
    gap = (date.fromisoformat(t["from"]) - s).days
    return [t["low"] + gap, None if t["high"] is None else t["high"] + gap]


# =============================================================================
# the file
# =============================================================================

def read(base) -> list:
    """Every event, in the file's order, each "src" once (the desk and the cloud can both write the same one between two
    pulls: the first stands). [] with no file. RAISES on a malformed row."""
    from .jsonl_log import read_rows
    rows = read_rows(Path(base) / LEDGER_REL, label=LEDGER_REL.name)
    for i, r in enumerate(rows, 1):
        if r.get("schema") != SCHEMA or r.get("event") not in EVENTS or not r.get("ep") or not r.get("src"):
            raise LedgerError(f"{LEDGER_REL.as_posix()} row {i} is not a schema-{SCHEMA} ledger event")
    first = {}
    for r in rows:
        first.setdefault(r["src"], r)
    return list(first.values())


def episodes(rows: list) -> list:
    """The records, oldest first (the docstring's shape)."""
    eps = {}
    for r in rows:
        k, e = r["event"], eps.get(r["ep"])
        if k == "open":
            eps[r["ep"]] = {"id": r["ep"], "season": r["season"], "player": r["player"], "nba_team": r.get("nba_team"),
                            "opened": r["on"], "opened_from": r.get("from"), "known": r.get("known"), "started": None, "started_from": None,
                            **dict.fromkeys(FIELDS), "fields_from": None, "first_timeline": None, "updates": [],
                            "first_return": r.get("return_date"),
                            "entry_return": r.get("return_date"), "entry_notes": r.get("notes"), "entry_open": True,
                            "closed": None, "returned": None, "ended": None}
            continue
        if e is None:
            raise LedgerError(f"{LEDGER_REL.as_posix()}: a {k!r} event for an episode that was never opened")
        if k == "started":
            e["started"], e["started_from"] = r["on"], r["from"]
        elif k == "entry":
            e["entry_return"] = r.get("return_date")
            e["first_return"] = e["first_return"] or r.get("return_date")
            e["updates"].append({"on": r["on"], "from": "entry", "kind": "date" if r.get("return_date") else "season",
                                 "return_date": r.get("return_date"), "said": None, "source": None, "url": None,
                                 "by": r.get("by")})
        elif k == "news":
            got = {f: v for f, v in (r.get("fields") or {}).items() if v is not None and e[f] is None}
            e.update(got)
            if got and e["fields_from"] is None:
                e["fields_from"] = {"said": r.get("fields_said"), "source": r.get("fields_source"), "url": r.get("fields_url")}
            t = r.get("timeline")
            if t is not None:
                t = {**t, "on": r["on"], "source": r.get("source"), "url": r.get("url")}
                if e["first_timeline"] is None:
                    e["first_timeline"] = t
                else:
                    e["updates"].append({"on": r["on"], "from": "news", "kind": t["kind"], "return_date": r.get("return_date"),
                                         "said": t["said"], "source": t["source"], "url": t["url"], "by": None})
        elif k == "close":
            e["entry_open"], e["closed"] = False, r["on"]
        elif k == "reopen":
            e["entry_open"], e["closed"], e["entry_return"] = True, None, r.get("return_date")
        elif k == "returned":
            e["returned"] = r["on"]
        elif k == "end":
            e["ended"] = r["how"]
    for e in eps.values():
        if e["returned"]:
            e["ended"] = "returned"
        e["first_timeline_days"] = timeline_days(e["first_timeline"], e["started"])
        e["days_out"] = ((date.fromisoformat(e["returned"]) - date.fromisoformat(e["started"])).days
                         if e["returned"] and e["started"] else None)
    return list(eps.values())


def load(base) -> list:
    return episodes(read(base))


def time_out(eps: list, by=("body_part", "type")) -> list:
    """[{<by>, "n" (injuries), "back" (with a real return), "median_days"}], most injuries first: how long each kind has
    kept a player out, from the real returns only. An episode missing one of `by` is left out."""
    groups = {}
    for e in eps:
        key = tuple(e.get(f) for f in by)
        if None not in key:
            groups.setdefault(key, []).append(e)
    out = []
    for key, g in groups.items():
        days = [e["days_out"] for e in g if e["days_out"] is not None]
        out.append({**dict(zip(by, key)), "n": len(g), "back": len(days),
                    "median_days": statistics.median(days) if days else None})
    return sorted(out, key=lambda r: (-r["n"], [str(r[f]) for f in by]))


# =============================================================================
# sync: the one writer
# =============================================================================

def _fold(name) -> str:
    from .move_ledger import _fold as f
    return f(str(name))


def games_of(base) -> tuple:
    """({folded name: (sorted days he played, his last logged day)}, the logs' last day or None)."""
    from . import player_actuals as pa
    out, through = {}, None
    for rec in ((pa.load(base, required=False) or {}).get("players") or {}).values():
        days = {date.fromisoformat(d[:10]): v for d, v in (rec.get("days") or {}).items()}
        if not days:
            continue
        last = max(days)
        through = last if through is None or last > through else through
        out[_fold(rec.get("name"))] = (sorted(d for d, v in days.items() if len(v) > 1 and (v[1] or 0) >= 1), last)
    return out, through


def absence(played: list, e: dict, through: Optional[date]) -> tuple:
    """(the last game he played before it, the first one after it), either None: the absence episode e's entry is about.
    An entry with its own day ("entry"): the games around that day; one made the night he was hurt is made on a day he
    played. An entry from before the history began has only its first week out: the longest stretch without a game from
    that week to the first day the history knows the entry ("known")."""
    opened = date.fromisoformat(e["opened"])
    if e["opened_from"] == "entry":
        return (next((d for d in reversed(played) if d <= opened), None), next((d for d in played if d > opened), None))
    known = date.fromisoformat(e["known"])
    best = (None, None)
    size = -1
    for a, b in zip([None, *played], [*played, None]):
        if (b is not None and b <= opened) or (a is not None and a > known):
            continue
        n = ((b or through or known) - (a or opened)).days
        if n > size:
            best, size = (a, b), n
    return best


def back_day(base, name: str, today: date) -> Optional[date]:
    """The first game he played after his latest episode began, by the logs through yesterday, or None."""
    f = _fold(name)
    mine = [e for e in load(base) if _fold(e["player"]) == f]
    games, through = games_of(base)
    b = absence((games.get(f) or ([], None))[0], mine[-1], through)[1] if mine else None
    return b if b is not None and b <= today else None


def _first_out_day(base, entry: dict) -> Optional[date]:
    """An entry from before the history has no day of its own: its first week out."""
    weeks = [int(w) for w in entry.get("out_weeks") or []] or (
        [int(entry["return_week"])] if entry.get("return_week") else [])
    if not weeks:
        return None
    from . import injury_entries as ie
    return ie.week_bounds(json.loads((Path(base) / "config" / "SCHEDULE.json").read_text(encoding="utf-8")), min(weeks))[0]


def events(base, now: datetime) -> list:
    """The events the ledger doesn't have yet, in order. READS ONLY."""
    from . import override_history as oh
    from .data_loader import CURRENT_SEASON
    from .injury_drafts import read_record, season_last
    base = Path(base)
    have = read(base)
    seen = {r["src"] for r in have}
    new = []
    games, through = games_of(base)
    stamp = now.isoformat(timespec="seconds")
    tz = now.tzinfo

    def day(text) -> date:
        t = datetime.fromisoformat(str(text))
        return (t.astimezone(tz) if t.tzinfo is not None and tz is not None else t).date()

    def put(event, ep, src, **kw):
        if src in seen:
            return
        seen.add(src)
        new.append({"schema": SCHEMA, "at": stamp, "event": event, "ep": ep, "src": src, **kw})

    def state() -> dict:
        """{folded player: his episodes, oldest first}, with what this pass has added."""
        out = {}
        for e in episodes(have + new):
            if e["season"] == CURRENT_SEASON:
                out.setdefault(_fold(e["player"]), []).append(e)
        return out
    last_day = season_last(base)

    def open_(entry, on: date, src, frm, known: date = None):
        f = _fold(entry["player_name"])
        ids = {e["id"] for e in state().get(f, [])}
        ep = base_id = f"{CURRENT_SEASON}/{f}/{on.isoformat()}"
        n = 2
        while ep in ids:
            ep, n = f"{base_id}#{n}", n + 1
        put("open", ep, src, season=CURRENT_SEASON, player=str(entry["player_name"]), nba_team=entry.get("nba_team"),
            on=on.isoformat(), return_date=entry.get("return_date"), notes=entry.get("notes") or None,
            known=(known or on).isoformat(), **{"from": frm})
        return ep

    def played_since(f, e) -> Optional[date]:
        return absence((games.get(f) or ([], None))[0], e, through)[1]

    # 1. the entries' changes
    for r in oh.read(base):
        if r["action"] not in ("add", "replace", "set-return", "remove"):
            continue
        src = f"entry {r['at']} {r['action']} {_fold(r['player'])}"
        if src in seen:
            continue
        f, on = _fold(r["player"]), day(r["at"])
        mine = state().get(f, [])
        cur = mine[-1] if mine else None
        if r["action"] != "add" and (cur is None or not cur["entry_open"]):
            b = r["before"]                              # an entry from before the history began
            open_(b, min(_first_out_day(base, b) or on, on), src + " before", "first out week", on)
            cur = state()[f][-1]
        after = r["after"]
        if r["action"] == "remove":
            put("close", cur["id"], src, on=on.isoformat(), by=r["by"])
            continue
        back = None if cur is None else played_since(f, cur)
        back = back if back is not None and back < on else None
        if cur is None or (back is not None and (after.get("return_date") is None
                                                 or date.fromisoformat(after["return_date"][:10]) > on)):
            if cur is not None and cur["entry_open"]:    # he came back and was hurt again on the same entry
                put("close", cur["id"], src + " again", on=on.isoformat(), by=r["by"])
            open_(after, on, src, "entry")
        elif not cur["entry_open"]:
            put("reopen", cur["id"], src, on=on.isoformat(), return_date=after.get("return_date"), by=r["by"])
        elif after.get("return_date") != cur["entry_return"]:
            put("entry", cur["id"], src, on=on.isoformat(), return_date=after.get("return_date"), by=r["by"])
    # 2. entries with no history at all
    blob = json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text(encoding="utf-8"))
    now_open = state()
    for e in blob.get("players") or []:
        f = _fold(e["player_name"])
        if not any(x["entry_open"] for x in now_open.get(f, [])):
            on = _first_out_day(base, e) or now.date()
            open_(e, min(on, now.date()), f"entry file {f} {e.get('updated_at') or e.get('return_date')}", "first out week",
                  now.date())
    # 3. his games: the day it started, the day he came back
    for f, mine in state().items():
        played, logged = games.get(f) or ([], None)
        for e in mine:
            opened = date.fromisoformat(e["opened"])
            if e["started"] is None and through is not None and through >= opened:
                last = absence(played, e, through)[0]
                put("started", e["id"], f"started {e['id']}", on=(last or opened).isoformat(),
                    **{"from": "last game" if last else "entry"})
            if e["returned"] is None and e["ended"] is None:
                later = [x for x in mine if x["opened"] > e["opened"]]
                back = absence(played, e, through)[1]
                if back is not None and (not later or back <= date.fromisoformat(later[0]["opened"])):
                    put("returned", e["id"], f"returned {e['id']}", on=back.isoformat())
                elif now.date() > last_day:
                    put("end", e["id"], f"end {e['id']}", on=last_day.isoformat(), how="out for the season"
                        if not e["entry_return"] or e["entry_return"][:10] >= last_day.isoformat() else "season ended")
                elif not e["entry_open"] and through is not None and (
                        through - max(date.fromisoformat(e["closed"]), logged or date.min)).days >= REACH_DAYS:
                    put("end", e["id"], f"end {e['id']}", on=through.isoformat(), how="out of reach")
    # 4. the news about each
    drafts = {}
    for d in sorted(read_record(base)["drafts"], key=lambda d: d["drafted_at"]):
        if d.get("checked"):
            drafts.setdefault(_fold(d["player"]), []).append(d)
    for f, mine in state().items():
        for i, e in enumerate(mine):
            lo = date.fromisoformat(e["opened"]) - timedelta(days=LEAD_DAYS)
            if i and mine[i - 1]["returned"]:
                lo = max(lo, date.fromisoformat(mine[i - 1]["returned"]))
            elif i:
                lo = max(lo, date.fromisoformat(mine[i - 1]["closed"] or mine[i - 1]["opened"]))
            hi = date.fromisoformat(mine[i + 1]["opened"]) if i + 1 < len(mine) else date.max
            end = e["returned"] or e["closed"]
            hi = min(hi, date.fromisoformat(end) + timedelta(days=1)) if end else hi
            for d in drafts.get(f, []):
                on = day(d["drafted_at"])
                src = f"news {f} {d['drafted_at']}"
                if src in seen or not lo <= on <= hi:
                    continue
                row = news_row(d, on, next(x for x in state()[f] if x["id"] == e["id"]), seen_before(have + new, e["id"], on))
                if row:
                    put("news", e["id"], src, on=on.isoformat(), **row)
    return new


def seen_before(rows: list, ep: str, on: date) -> Optional[dict]:
    """The timeline the news gave last before `on`, as the ledger has it."""
    got = [r for r in rows if r["ep"] == ep and r["event"] == "news" and r.get("timeline") and r["on"] <= on.isoformat()]
    return max(got, key=lambda r: r["on"])["timeline"] if got else None


def news_row(d: dict, on: date, e: dict, last: Optional[dict]) -> Optional[dict]:
    """What one checked answer adds to episode e: fields it doesn't have, a timeline other than the last. None:
    nothing new."""
    ck = d["checked"]
    det = ck.get("details")
    if det is not None:
        fields, said, url, source = {f: det.get(f) for f in FIELDS}, det.get("quote"), det.get("url"), det.get("outlet")
    else:                                                # an answer from before the model was asked: its quote only
        fields, said, url = read_quote(ck.get("quote")), ck.get("quote"), ck.get("cited")
        source = outlet_of(ck, url)
    fields = {f: v for f, v in fields.items() if v is not None and e[f] is None}
    t = timeline(ck, on)
    same = t is not None and last is not None and all(t[k] == last.get(k) for k in ("kind", "low", "high", "from", "date"))
    out = {}
    if fields:
        out.update(fields=fields, fields_said=said, fields_source=source, fields_url=url)
    if t is not None and not same:
        out.update(timeline=t, return_date=ck.get("date"), source=outlet_of(ck, ck.get("cited")), url=ck.get("cited"))
    return out or None


def outlet_of(ck: dict, url) -> Optional[str]:
    return next((s.get("outlet") for s in ck.get("sources") or [] if s.get("url") == url), None)


def sync(base, now: datetime) -> dict:
    """Append what's new. {"open", "news", "returned", ...: counts of the events written}."""
    from .jsonl_log import append_rows
    new = events(base, now)
    append_rows(Path(base) / LEDGER_REL, new)
    out = {}
    for r in new:
        out[r["event"]] = out.get(r["event"], 0) + 1
    return out
