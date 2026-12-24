"""
phone_entries.py -- the one-line entries Nick types as GitHub issue titles on
his phone (Step 3a; claude/HANDOFF_STEP3A_PHONE_ENTRIES_2026-11-10.md s.2;
SELF_RUNNING_DESIGN s.6.2 and s.7).

THE GRAMMAR -- strict; anything else is refused with the reason and the forms:

  Injury: <player> [<notes>], back MM/DD     a new injury entry          (overrides.py add)
  Injury: <player> [<notes>], out for season a new entry, rest of season (add --season)
  Injury: <player> back MM/DD                move his return date         (set-return)
  Injury: <player> notes <text>              replace his notes            (set-notes)
  Injury remove: <player>                    remove his entry             (remove)
  Injury: <player> plays from MM/DD          his Yahoo tag stops applying  (overrides.py plays;
                                             from that day (IA1)            expires on its own)
  Injury remove: <player> plays              remove his plays entry       (remove-plays)

  Rest: <player> b2b [review MM/DD]          he sits every back-to-back's  (overrides.py rest;
                                             second night (IA2)             a review date: given,
  Rest: <player> 1 in N [review MM/DD]       each game he sits with         or absence_rest_entry.
                                             probability 1/N (N >= 2)       review_after_days)
  Rest: <player> b2b 1 in N [review MM/DD]   he sits SOME second nights:   (IJ2: a 1/N chance
                                             a 1/N chance on each back-    on second nights only,
                                             to-back's second night        N >= 2)
  Rest remove: <player>                      remove his rest entry        (remove-rest)
  Rest: <player> b2b permanent | temporary   the same, saying whether it   (rest; IS1: a temporary
        [review MM/DD]                       lasts (also after 1 in N)      one is re-checked)
  Rest: <player> permanent | temporary       says it of the entry he has   (overrides.py rest-term)
  Rest: <player> no entry                    the rest flag answered: no   (overrides.py no-entry;
                                             rest entry; it stays away      HF1)
                                             until he sits another second
                                             night (rest_patterns)

  Minutes: <player> 17 [for N games]         he is back on a minutes       (overrides.py minutes;
  Minutes: <player> 17 until MM/DD           limit (IS1): 17 a game, or     modules/minutes_limits)
  Minutes: <player> limited [...]            no number given
  Minutes remove: <player>                   the limit is lifted          (remove-minutes)
  ..., minutes 17 [for N games | until MM/DD]
  ..., minutes limited [...]                 the same, at the end of an injury entry with a return date
                                             or of "Injury remove:": both in one entry

  <Manager> move: [+<add>] [-<drop>] [IL+<player>] [IL-<player>]
  <Manager> move: +<add> to IL               a stash: the add straight into an open
                                             IL slot, no drop, one part only (S5)
  Trade: <Manager> gets <p1>[, <p2>...]; <Manager> gets <p3>[, ...]
                                             the move ledger (move_ledger's grammar); TR1: a
                                             side may get picks too, "2027 3rd (Nick)" (the
                                             original owner in brackets), equal numbers each way
                                             within each draft
  Trade: ...; ...; <Manager> drops <player>  TR2: a drop that rides with the trade (Yahoo
                                             attaches it on a full roster): part of the
                                             trade, never an entry of its own

  Nick queue: +<add> -<drop> [IL+<p>] [IL-<p>]   G3c: the commissioner's WINDOW move, queued
  Nick queue: +<add> -<drop>; if gone: +<backup>  for the bot at the next Monday window (one
  Nick queue: +<add> to IL                       backup, for the add; a stash is a person's);
  Nick queue cancel: Q<n>                        cancellable until the window opens
                                                 (move_ledger.parse_queue; the commissioner only)

  Block: <Manager> untouchable <p1>[, <p2>...]   add to his untouchables    (the trade block,
  Block: <Manager> on the block <p1>[, <p2>...]  add to his block            modules/trade_block;
  Block: <Manager> remove <p1>[, <p2>...]        off either list             task 49, 11-11)
  Block: <Manager> buying | selling | neutral    set his mode
  Block: <Manager> looking for <text>            what he wants (R2a, 12-14: one line,
                                                 at most trade_block.LOOK_MAX characters)
  Block: <Manager> looking for clear             take that line off
  Block: <Manager> clear                         empty both lists and the line, mode neutral

  Journal: [<tag>] <text>                    a line in the GM agent's strategy  (modules/gm_journal;
                                             journal: tag decision, goal, trade,  G1, 11-30)
                                             watch or note (optional)

- Keywords ("Injury", "Rest", "remove", "back", "notes", "out for season",
  "b2b", "in", "review", "no entry") are matched
  without regard to case; the canonical spelling is the one above, and
  format_title(parse_title(t)) == t for every canonical title (tested).
- MM/DD is the next such day inside the current fantasy season: outside the
  season it refuses, and so does a day already past (resolve_day).
- A new entry's player is the LONGEST leading run of words that names exactly
  one NBA player ("Coby White knee": Coby White, notes "knee"); a run that
  could be two players refuses listing them (overrides.resolve_player).
- The edit forms name a player who has an entry (overrides.resolve_entry).
- "Block:" names one of the league's managers (any case; the canonical
  spelling is the config's), then one keyword (any case; canonical lower
  case) and, for the list forms, players separated by commas. The players
  are kept AS TYPED here; trade_block.apply resolves them on that manager's
  roster (the ledger's resolver) and refuses one on any other roster.
- "Block: <Manager> looking for <text>" (R2a): the text is kept as typed
  (trimmed), at most trade_block.LOOK_MAX (80) characters, longer refuses;
  the hub cleans it when it prints it. "looking for clear" (any case) takes
  the line off.

This module only reads the title. scripts/apply_entry.py applies it through
scripts/overrides.py and modules/move_ledger, whose checks are the gate.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Optional

FORMS = (
    "Injury: <player> <notes>, back MM/DD",
    "Injury: <player> <notes>, out for season",
    "Injury: <player> back MM/DD",
    "Injury: <player> notes <text>",
    "Injury remove: <player>",
    "Injury: <player> plays from MM/DD",
    "Injury remove: <player> plays",
    "Rest: <player> b2b  (optional: review MM/DD)",
    "Rest: <player> 1 in N  (N 2 or more; optional: review MM/DD)",
    "Rest: <player> b2b 1 in N  (sits about 1 in N back-to-back second nights, no other games; N 2 or more)",
    "Rest remove: <player>",
    "Rest: <player> b2b temporary  (or permanent; also after 1 in N; a temporary one is re-checked)",
    "Rest: <player> temporary  (or permanent: for the rest entry he has)",
    "Rest: <player> no entry  (a rest flag answered: no rest entry)",
    "Minutes: <player> 17 for 3 games  (or: until MM/DD; or limited, with no number)",
    "Minutes remove: <player>",
    "Injury: <player> back MM/DD, minutes 17 for 3 games  (the limit at the end of an entry with a date, or a removal)",
    "<Manager> move: +<add> -<drop> IL+<player> IL-<player>  (any of the four, at least one)",
    "<Manager> move: +<add> to IL  (a stash: no drop, into an open IL slot; nothing else in the entry)",
    "Trade: <Manager> gets <player>[, ...]; <Manager> gets <player>[, ...]",
    "Trade: <Manager> gets <player>, 2027 4th (<Manager>); <Manager> gets <player>, 2027 3rd (<Manager>)  "
    "(picks: the original owner in brackets; equal numbers each way within each draft)",
    "Trade: <Manager> gets <player>, <player>; <Manager> gets <player>; <Manager> drops <player>  "
    "(a drop that rides with the trade: Yahoo attaches it on a full roster)",
    "Nick queue: +<add> -<drop> IL+<player> IL-<player>  (the commissioner's window move, for the bot at the next window)",
    "Nick queue: +<add> -<drop>; if gone: +<backup>  (one backup, for the add)",
    "Nick queue cancel: Q<n>  (before its window opens)",
    "Block: <Manager> untouchable <player>[, ...]",
    "Block: <Manager> on the block <player>[, ...]",
    "Block: <Manager> remove <player>[, ...]",
    "Block: <Manager> buying | selling | neutral",
    "Block: <Manager> looking for <text>  (at most 80 characters)",
    "Block: <Manager> looking for clear",
    "Block: <Manager> clear",
    "Journal: [decision|goal|trade|watch|note] <text>  (the tag optional)",
)

_MD = r"(?P<m>\d{1,2})/(?P<d>\d{1,2})"
RE_REMOVE = re.compile(r"^\s*injury\s+remove\s*:\s*(?P<name>\S.*?)\s*$", re.I)
RE_REMOVE_PLAYS = re.compile(r"^\s*injury\s+remove\s*:\s*(?P<name>\S.*?)\s+plays\s*$", re.I)
RE_PLAYS = re.compile(r"^\s*injury\s*:\s*(?P<name>[^,]*?\S)\s+plays\s+from\s+" + _MD + r"\s*$", re.I)
RE_SEASON = re.compile(r"^\s*injury\s*:\s*(?P<subject>\S.*?)\s*,\s*out\s+for\s+season\s*$", re.I)
RE_ADD = re.compile(r"^\s*injury\s*:\s*(?P<subject>\S.*?)\s*,\s*back\s+" + _MD + r"\s*$", re.I)
RE_RETURN = re.compile(r"^\s*injury\s*:\s*(?P<name>[^,]*?\S)\s+back\s+" + _MD + r"\s*$", re.I)
RE_NOTES = re.compile(r"^\s*injury\s*:\s*(?P<name>[^,]*?\S)\s+notes\s+(?P<notes>\S.*?)\s*$", re.I)
RE_INJURY_ANY = re.compile(r"^\s*injury\b", re.I)
# IA2: rest entries
RE_REST_REMOVE = re.compile(r"^\s*rest\s+remove\s*:\s*(?P<name>\S.*?)\s*$", re.I)
RE_REST = re.compile(r"^\s*rest\s*:\s*(?P<name>[^,]*?\S)\s+"
                     r"(?:(?P<b2b>b2b)(?:\s+1\s+in\s+(?P<bn>\d+))?|1\s+in\s+(?P<n>\d+))"
                     r"(?:\s+(?P<term>permanent|temporary))?"
                     r"(?:\s+review\s+(?P<rm>\d{1,2})/(?P<rd>\d{1,2}))?\s*$", re.I)
RE_REST_TERM = re.compile(r"^\s*rest\s*:\s*(?P<name>[^,]*?\S)\s+(?P<term>permanent|temporary)\s*$", re.I)      # IS1
# IS1: a minutes limit, on its own or at the end of an injury entry
_LIMIT = (r"(?:(?P<lim>\d{1,2})|limited)(?:\s+for\s+(?P<lg>\d{1,2})\s+games?|\s+until\s+(?P<lm>\d{1,2})/(?P<ld>\d{1,2}))?")
RE_MINUTES = re.compile(r"^\s*minutes\s*:\s*(?P<name>[^,]*?\S)\s+" + _LIMIT + r"\s*$", re.I)
RE_MINUTES_REMOVE = re.compile(r"^\s*minutes\s+remove\s*:\s*(?P<name>\S.*?)\s*$", re.I)
RE_MINUTES_ANY = re.compile(r"^\s*minutes\b", re.I)
RE_MINUTES_TAIL = re.compile(r"^(?P<head>.*\S)\s*,\s*minutes\s+" + _LIMIT + r"\s*$", re.I)
LIMIT_FORMS = ("add", "set-return", "remove")             # the injury forms a limit may end
RE_REST_NO = re.compile(r"^\s*rest\s*:\s*(?P<name>[^,]*?\S)\s+no\s+entry\s*$", re.I)     # HF1
RE_REST_ANY = re.compile(r"^\s*rest\b", re.I)
RE_BLOCK = re.compile(r"^\s*block\s*:\s*(?P<rest>\S.*?)\s*$", re.I)
RE_BLOCK_ANY = re.compile(r"^\s*block\b", re.I)
# after "Block: <Manager> ": the list forms, the modes, clear
RE_BLOCK_LIST = re.compile(r"^(?P<kw>untouchable|on\s+the\s+block|remove)(?:\s+(?P<players>\S.*))?$", re.I)
RE_BLOCK_MODE = re.compile(r"^(?P<mode>buying|selling|neutral)$", re.I)
RE_BLOCK_CLEAR = re.compile(r"^clear$", re.I)
RE_BLOCK_LOOK = re.compile(r"^looking\s+for(?:\s+(?P<text>\S.*?))?\s*$", re.I)     # R2a
BLOCK_KW = {"untouchable": "untouchable", "on the block": "block", "remove": "remove"}
BLOCK_TEXT = {"untouchable": "untouchable", "block": "on the block", "remove": "remove"}


class TitleRefused(ValueError):
    """The title is not an entry; the message says why and lists the forms."""


def forms_text() -> str:
    return "Accepted forms:\n" + "\n".join(f"- `{f}`" for f in FORMS)


def _refuse(why: str) -> TitleRefused:
    return TitleRefused(f"{why}\n\n{forms_text()}")


def parse_title(title: str, managers=None) -> dict:
    """The title's parsed form, names AS TYPED. {"kind": "injury", "form":
    "add" | "season" | "set-return" | "set-notes" | "remove", ...} or
    {"kind": "ledger", "text": <the title, stripped>, "parsed": move_ledger's}
    or {"kind": "journal", "tag", "text"} (G1, modules/gm_journal)
    or {"kind": "queue", "text", "parsed": move_ledger.parse_queue's} (G3c).
    Raises TitleRefused."""
    if not isinstance(title, str) or not title.strip():
        raise _refuse("An empty title.")
    if "\n" in title.strip():
        raise _refuse("One entry per issue, on one line.")
    t = title.strip()
    m = RE_MINUTES_TAIL.match(t) if RE_INJURY_ANY.match(t) else None            # IS1
    if m:
        p = parse_title(m["head"], managers)
        if p.get("form") not in LIMIT_FORMS or "limit" in p:
            raise _refuse(f"{t!r}: a minutes limit ends an injury entry with a return date, or `Injury remove:`.")
        return {**p, "limit": _limit(m, t)}
    m = RE_REMOVE_PLAYS.match(t)
    if m:
        return {"kind": "injury", "form": "remove-plays", "name": m["name"]}
    m = RE_PLAYS.match(t)
    if m:
        return {"kind": "injury", "form": "plays", "name": m["name"], "md": (int(m["m"]), int(m["d"]))}
    m = RE_REMOVE.match(t)
    if m:
        return {"kind": "injury", "form": "remove", "name": m["name"]}
    m = RE_SEASON.match(t)
    if m:
        return {"kind": "injury", "form": "season", "subject": m["subject"]}
    m = RE_ADD.match(t)
    if m:
        return {"kind": "injury", "form": "add", "subject": m["subject"], "md": (int(m["m"]), int(m["d"]))}
    m = RE_RETURN.match(t)
    if m:
        return {"kind": "injury", "form": "set-return", "name": m["name"],
                "md": (int(m["m"]), int(m["d"]))}
    m = RE_NOTES.match(t)
    if m:
        return {"kind": "injury", "form": "set-notes", "name": m["name"], "notes": m["notes"]}
    if RE_INJURY_ANY.match(t):
        raise _refuse(f"{t!r} starts like an injury entry but matches none of its forms.")
    m = RE_REST_REMOVE.match(t)
    if m:
        return {"kind": "injury", "form": "rest-remove", "name": m["name"]}
    m = RE_REST_NO.match(t)
    if m:
        return {"kind": "injury", "form": "rest-no-entry", "name": m["name"]}
    m = RE_REST_TERM.match(t)
    if m and RE_REST.match(t) is None:
        return {"kind": "injury", "form": "rest-term", "name": m["name"], "term": m["term"].lower()}
    m = RE_MINUTES_REMOVE.match(t)
    if m:
        return {"kind": "injury", "form": "minutes-remove", "name": m["name"]}
    m = RE_MINUTES.match(t)
    if m:
        return {"kind": "injury", "form": "minutes", "name": m["name"], "limit": _limit(m, t)}
    if RE_MINUTES_ANY.match(t):
        raise _refuse(f"{t!r} starts like a minutes limit but matches none of its forms.")
    m = RE_REST.match(t)
    if m:
        if m["b2b"] and not m["bn"]:
            spec = {"kind": "b2b"}
        else:
            n = int(m["bn"] or m["n"])
            if n < 2:
                raise _refuse(f"{t!r}: \"1 in {n}\" is not a rest pattern; N is 2 or more "
                              "(`Rest: <player> b2b` for every back-to-back's second night).")
            spec = {"kind": "b2b_one_in" if m["b2b"] else "one_in", "n": n}
        md = (int(m["rm"]), int(m["rd"])) if m["rm"] else None
        return {"kind": "injury", "form": "rest", "name": m["name"], "spec": spec, "md": md,
                **({"term": m["term"].lower()} if m["term"] else {})}
    if RE_REST_ANY.match(t):
        raise _refuse(f"{t!r} starts like a rest entry but matches none of its forms.")
    from . import gm_journal                             # G1: the GM agent's journal
    if gm_journal.RE_ANY.match(t):
        try:
            return gm_journal.parse(t)
        except gm_journal.JournalRefused as e:
            raise _refuse(str(e).split("\n\nThe form:")[0]) from None
    if RE_BLOCK_ANY.match(t):
        if managers is None:
            from .data_loader import MANAGERS
            managers = list(MANAGERS)
        return parse_block(t, managers)
    from . import move_ledger as ml
    if ml.is_queue_text(t):                              # G3c: the commissioner's queued window move
        if managers is None:
            from .data_loader import MANAGERS
            managers = list(MANAGERS)
        try:
            parsed = ml.parse_queue(t, managers)
        except ml.EntryRefused as e:
            raise _refuse(str(e)) from None
        return {"kind": "queue", "text": t, "parsed": parsed}
    if ml.MOVE_RE.match(t) or ml.TRADE_RE.match(t):
        if managers is None:
            from .data_loader import MANAGERS
            managers = list(MANAGERS)
        try:
            parsed = ml.parse(t, managers)
        except ml.EntryRefused as e:
            raise _refuse(str(e)) from None
        return {"kind": "ledger", "text": t, "parsed": parsed}
    raise _refuse(f"{t!r} is not an entry.")


def _limit(m, t: str) -> dict:
    """IS1: the limit a matched title gives: {"limit": N or None, "games": N or None, "until": (M, D) or None}."""
    from .minutes_limits import MAX_GAMES, MAX_LIMIT
    n, g = (int(m[k]) if m[k] else None for k in ("lim", "lg"))
    if n is not None and not 1 <= n <= MAX_LIMIT:
        raise _refuse(f"{t!r}: a minutes limit is 1 to {MAX_LIMIT} minutes.")
    if g is not None and not 1 <= g <= MAX_GAMES:
        raise _refuse(f"{t!r}: a minutes limit lasts 1 to {MAX_GAMES} games.")
    return {"limit": n, "games": g, "until": (int(m["lm"]), int(m["ld"])) if m["lm"] else None}


def limit_text(x: dict) -> str:
    """The grammar's words for a limit: "17 for 3 games", "limited until 12/20"."""
    out = str(x["limit"]) if x.get("limit") else "limited"
    if x.get("games"):
        out += f" for {x['games']} game{'' if x['games'] == 1 else 's'}"
    elif x.get("until"):
        out += f" until {x['until'][0]:02d}/{x['until'][1]:02d}"
    return out


def parse_block(t: str, managers) -> dict:
    """A "Block:" title -> {"kind": "block", "manager": the config's spelling,
    "action": "untouchable" | "block" | "remove" | "mode" | "looking" | "clear",
    "mode": buying|selling|neutral (mode only), "players": [as typed],
    "text": looking only: the line as typed, or None for "looking for clear"}."""
    m = RE_BLOCK.match(t)
    if not m:
        raise _refuse(f"{t!r} starts like a trade-block entry but names no manager.")
    rest = m["rest"]
    hits = [x for x in managers if rest.casefold() == x.casefold()
            or rest.casefold().startswith(x.casefold() + " ")]
    if not hits:
        raise _refuse(f"{t!r}: a trade-block entry starts with a manager ({', '.join(managers)}).")
    mgr = max(hits, key=len)
    raw = rest[len(mgr):].strip()
    after = re.sub(r"\s+", " ", raw)
    if not after:
        raise _refuse(f"{t!r} says nothing to do for {mgr}.")
    base = {"kind": "block", "manager": mgr, "mode": None, "players": []}
    lk = RE_BLOCK_LOOK.match(raw)                        # R2a: before the list forms
    if lk:
        from .trade_block import LOOK_MAX
        text = lk["text"]
        if not text:
            raise _refuse(f"{t!r} says nothing {mgr} is looking for (or \"looking for clear\").")
        if text.casefold() == "clear":
            return dict(base, action="looking", text=None)
        if len(text) > LOOK_MAX:
            raise _refuse(f"{t!r}: the \"looking for\" line is at most {LOOK_MAX} characters; this one has "
                          f"{len(text)}.")
        return dict(base, action="looking", text=text)
    mm = RE_BLOCK_MODE.match(after)
    if mm:
        return dict(base, action="mode", mode=mm["mode"].lower())
    if RE_BLOCK_CLEAR.match(after):
        return dict(base, action="clear")
    ml_ = RE_BLOCK_LIST.match(after)
    if not ml_:
        raise _refuse(f"{t!r} matches none of the trade-block forms.")
    kw = BLOCK_KW[re.sub(r"\s+", " ", ml_["kw"].lower())]
    if not ml_["players"]:
        raise _refuse(f"{t!r} names no player.")
    players = [x.strip() for x in ml_["players"].split(",")]
    if any(not x for x in players):
        raise _refuse(f"{t!r} has an empty name between commas.")
    folded = [x.casefold() for x in players]
    if len(set(folded)) != len(folded):
        raise _refuse(f"{t!r} names a player twice.")
    return dict(base, action=kw, players=players)


def format_title(p: dict) -> str:
    """The canonical title of a parsed entry (the round trip)."""
    if p["kind"] == "journal":
        from .gm_journal import format_title as journal_title
        return journal_title(p)
    if p["kind"] == "block":
        if p["action"] == "mode":
            return f"Block: {p['manager']} {p['mode']}"
        if p["action"] == "clear":
            return f"Block: {p['manager']} clear"
        if p["action"] == "looking":                     # R2a
            return f"Block: {p['manager']} looking for {p['text'] if p.get('text') else 'clear'}"
        return f"Block: {p['manager']} {BLOCK_TEXT[p['action']]} {', '.join(p['players'])}"
    if p["kind"] == "queue":                             # G3c
        from .move_ledger import format_queue, queue_label
        q = p["parsed"]
        if q["kind"] == "queue_cancel":
            return f"{q['manager']} queue cancel: {queue_label(q['q'])}"
        return format_queue(q["manager"], q["move"], q["backup"])
    if p["kind"] == "ledger":
        q = p["parsed"]
        if q["kind"] == "trade":                             # TR1: a side's picks after its players
            return "Trade: " + "; ".join(
                [f"{s['manager']} gets {', '.join(list(s['gets']) + list(s.get('picks') or []))}" for s in q["sides"]]
                + [f"{s['manager']} drops {', '.join(s['drops'])}" for s in q["sides"] if s.get("drops")])   # TR2
        if q.get("add_il"):                                  # S5: a stash, one part only
            return f"{q['manager']} move: +{q['add_il'][0]} to IL"
        parts = [f"{lbl}{n}" for kind, lbl in (("add", "+"), ("drop", "-"), ("il_place", "IL+"),
                                                ("il_activate", "IL-")) for n in q[kind]]
        return f"{q['manager']} move: " + " ".join(parts)
    f = p["form"]
    if f == "minutes":                                   # IS1
        return f"Minutes: {p['name']} {limit_text(p['limit'])}"
    if f == "minutes-remove":
        return f"Minutes remove: {p['name']}"
    if p.get("limit"):
        return f"{format_title({k: v for k, v in p.items() if k != 'limit'})}, minutes {limit_text(p['limit'])}"
    if f == "rest-term":
        return f"Rest: {p['name']} {p['term']}"
    if f == "rest-remove":
        return f"Rest remove: {p['name']}"
    if f == "rest-no-entry":
        return f"Rest: {p['name']} no entry"
    if f == "rest":
        from .absence import rest_form
        what = rest_form(p["spec"])
        rv = f" review {p['md'][0]:02d}/{p['md'][1]:02d}" if p.get("md") else ""
        return f"Rest: {p['name']} {what}{' ' + p['term'] if p.get('term') else ''}{rv}"
    if f == "remove-plays":
        return f"Injury remove: {p['name']} plays"
    if f == "plays":
        return f"Injury: {p['name']} plays from {p['md'][0]:02d}/{p['md'][1]:02d}"
    if f == "remove":
        return f"Injury remove: {p['name']}"
    if f == "season":
        return f"Injury: {p['subject']}, out for season"
    if f == "add":
        return f"Injury: {p['subject']}, back {p['md'][0]:02d}/{p['md'][1]:02d}"
    if f == "set-return":
        return f"Injury: {p['name']} back {p['md'][0]:02d}/{p['md'][1]:02d}"
    if f == "set-notes":
        return f"Injury: {p['name']} notes {p['notes']}"
    raise ValueError(f"unknown form {f!r}")


def season_bounds(schedule: dict) -> tuple:
    from .injury_entries import fantasy_weeks
    w = fantasy_weeks(schedule)
    return w[0][1], w[-1][2]


def resolve_day(md: tuple, today: date, schedule: dict) -> date:
    """MM/DD -> the next such day inside the current fantasy season. Refuses a
    day that does not exist, one outside the season, and one already past."""
    first, last = season_bounds(schedule)
    m, d = md
    cands = []
    for y in sorted({first.year, last.year}):
        try:
            cands.append(date(y, m, d))
        except ValueError:
            raise _refuse(f"{m:02d}/{d:02d} is not a day.") from None
    inside = [c for c in cands if first <= c <= last]
    if not inside:
        raise _refuse(f"{m:02d}/{d:02d} is outside the season ({first:%m/%d/%Y} to {last:%m/%d/%Y}). "
                      "For a player out for the rest of it: `Injury: <player> <notes>, out for season`.")
    ahead = [c for c in inside if c >= today]
    if not ahead:
        raise _refuse(f"{m:02d}/{d:02d} ({inside[-1].isoformat()}) is in the past (today is "
                      f"{today.isoformat()}, league clock). If he is back, remove the entry: "
                      "`Injury remove: <player>`.")
    return min(ahead)


def split_subject(subject: str, resolve) -> tuple:
    """(player, notes or None) for a new entry's "<player> [<notes>]": the
    longest leading run of words that `resolve` (overrides.resolve_player)
    maps to exactly one player. A run that could be two players refuses with
    them; nothing at all refuses with the nearest names."""
    from . import injury_entries as ie
    words = subject.split()
    ambiguous, unknown = None, []
    for k in range(len(words), 0, -1):
        head = " ".join(words[:k])
        try:
            name = resolve(head)
        except ie.EntryRefused as e:
            msg = str(e)
            if "could be" in msg and ambiguous is None:
                ambiguous = msg
            else:
                unknown.append(msg)
            continue
        notes = " ".join(words[k:]) or None
        return name, notes
    if ambiguous:
        raise _refuse(ambiguous)
    hinted = [u for u in unknown if "did you mean" in u]
    raise _refuse((hinted[0] if hinted else unknown[-1] if unknown else f"{subject!r} names no player")
                  + " Write the player's name first, then the notes.")


def md_text(d: date) -> str:
    return f"{d.month:02d}-{d.day:02d}"


def cause_of(action: str, player: str, after: Optional[dict]) -> str:
    """The refresh's --cause for an applied injury change: one short line,
    built from the change itself (never guessed)."""
    if action == "add":
        rd = (after or {}).get("return_date")
        return (f"injury update: {player} out, back {md_text(date.fromisoformat(rd))}" if rd
                else f"injury update: {player} out for the season")
    if action == "set-return":
        return f"injury update: {player} back {md_text(date.fromisoformat(after['return_date']))}"
    if action == "set-notes":
        return f"injury notes: {player}"
    if action == "remove":
        return f"injury removed: {player}"
    if action == "plays":
        return (f"commissioner's call: {player} plays from "
                f"{md_text(date.fromisoformat(after['plays_from']))}")
    if action == "plays-remove":
        return f"plays entry removed: {player}"
    if action == "rest":
        from .absence import rest_text
        shape = {k: after[k] for k in ("kind", "n") if k in after}
        return f"commissioner's call: {player} {rest_text(shape)}"
    if action == "rest-remove":
        return f"rest entry removed: {player}"
    if action == "minutes":                              # IS1
        from .minutes_limits import text
        return f"{text(after['limit'])}: {player}"
    if action == "minutes-remove":
        return f"minutes limit lifted: {player}"
    if action == "rest-no-entry":
        return f"rest flag answered: {player}, no rest entry"
    raise ValueError(f"unknown action {action!r}")
