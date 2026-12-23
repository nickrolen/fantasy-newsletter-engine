"""
flag_cards.py -- ID2 (claude/HANDOFF_ID2_EVERY_FLAG_A_GM_CARD_2026-12-11.md; Nick 12-11, 6:55 AM: "the guys who get
flagged in the hub like this, just ALSO get injury cards for the GM as well, then I don't have to do anything but
review cards in the morning"): EVERY OPEN FLAG ON THE HUB'S HOME LINE IS ALSO A CARD IN NICK'S GM.

THE LIST: modules/open_flags.open_now -- the run's returns block with the answered flags and the kept ones left out:
the same list the hub's line shows. Each nightly (modules/injury_drafts.run, after ID1's drafting), plan() gives every
open flag a card, or keeps its open one (renewed: its valid_until moves on, so an open flag's card never lapses), and
closes the card of a flag that closed ("No longer needed: ..."). The card carries the flag's key (open_flags.flag_key),
which is how the card and the hub's row are the same flag.

THE CARDS. Each choice is ONE PHONE-ENTRY LINE -- the flag's own entries (open_flags.entries, the Copy buttons' text)
with the MM/DD filled -- or "Keep it as is". One Save each.
  return-passed, rostered or a fetched free agent: ID1's news check (one call, inside the night's cap; the free agents
      below the stash threshold are added to the pool for it). The card says what the news said: a date, or "No new
      date in the news" with the sources it read, or that the news wasn't checked yet (the cap, a failed call).
        Push to <the news date> (<how it was made>) | Push to his next game (<day>)         Injury: X back MM/DD
        Remove the entry                                                                  Injury remove: X
        Keep it as is                                                                     (no change; quiet)
      THE FIRST CHOICE NEVER CONTRADICTS THE CARD'S OWN NEWS (AF1 Part 4, Nick 12-16: CJ McCollum's card said "a
      re-evaluation window and not a return date" and led with "Push to his next game"; return_choices):
        the news has a date to come (a stated one, a range's, a re-evaluation's)    that date, then his next game
                                                                                     when it comes before it
        the NBA report lists him Available or Probable for a coming game             his next game
        no date to come and Yahoo still has him O or OFS                             "Keep it as is", then his next
                                                                                     game (the drafter looks again on
                                                                                     its schedule: check_due)
        a date to come that can't be saved                                           "Keep it as is"; no next game
        the news has him out for the season (AF3)                                    "Out for the season" (his return on
                                                                                     the season's last day), then Keep
        he's back (AF3: injury_drafts.is_back)                                       "Remove the entry", then Keep
      first_choice_problem is the guard: a card that would break it isn't made (the step's notes say so).
  return-passed, inert (on no roster and not in the fetched free agents: his entry moves no number): no news call.
      "His entry affects nothing now (not on a roster)", plus a game the engine knows he played since (the NBA
      report's Available/Probable, or a box score in the actuals). Choices: Remove it (first) | Keep it.
  rest-flag: no call (the pattern is the data's own count). The flag's three: Every second night (Rest: X b2b) | Now
      and then (Rest: X 1 in 4) | Not a pattern: stop asking (Rest: X no entry). IJ2 (Nick 12-22: an entry only when the
      pattern is "obvious and clear"; rest_choices): the card says the season's count ("He sat 4 of 8 second nights"), and
        fewer than absence_rest_entry.b2b_one_in_min_nights of them seen    no entry first, and it says why
        enough, and he sat only some of them                                "Sits some second nights" first (Rest: X b2b
                                                                            1 in N, N from the count), for good or for
                                                                            now; "1 in 4" of every game gives way to it
        he sat every one, at least the flag's own last_second_nights        "Every second night" first, as before
  rest-review: Keep it (Rest: X <its shape> review MM/DD: the default review period from today) | Change it | Stop it.
  rest-ofs: Remove it (Rest remove: X) | Keep it.
An open card whose choices have moved (his next game was played) is drawn again. A check whose news is what the card
already says (the draft's status "same") leaves the card as it is.
"His next game" is his team's first game AFTER today in the NBA schedule file (real games only, no stand-ins): the
flag fires because Yahoo still has him out today. Every line is pre-checked through the phone path's own checks
(injury_drafts.precheck: writes nothing); a choice refused tonight is left off the card, and the record says why. When every one is refused the card says why too,
and "Keep it as is" is on it whatever the flag (AF3: every flag's card settles in one tap).

QUESTIONS (IS1, Nick 12-17): cards that are no flag on the hub's line -- what a rest entry or a minutes limit asks. One at
a time a player (questions: the box scores' or the news's first, then a flag on the hub, then the term):
  rest-term    a rest entry that doesn't say whether it lasts: Permanent (Rest: X permanent) | Temporary (Rest: X temporary).
               Once: the answer is in the entry.
  rest-end     a TEMPORARY one he has outgrown: he played both nights of a back-to-back (the box scores, no call), or a
               trusted outlet says he's cleared for both: End his rest pattern (Rest remove: X) | Keep it as is.
  rest-keep    a PERMANENT one, and he played both nights of the last injury_drafts.rest_played_row in a row: Keep it as is
               | End his rest pattern | Make it temporary.
  limit-check  the games his minutes limit covers are over: Lifted (Minutes remove: X) | Keep it 3 more games | and, when he
               played past it in his last game, Change it to that many minutes.
They keep, quiet, renew and close as the flags do, by their own signature (question_key).
A REST PATTERN'S CARD (rest-flag) says whether it lasts in the same tap: "Every second night, for good" | "... for now".
A MINUTES LIMIT in a passed date's news ends the choice that takes the news's word (its date, or the removal).

KEEP IT AS IS writes no entry. Its receipt's text is KEEP_PREFIX + the player; gm_moves.apply_injury records an
acknowledgement (injury_drafts.record_ack: the flag's key, the code, the time) in output/injury_drafts.json. A kept
flag is QUIET -- no hub row (open_flags.hub_view with the acknowledgements), no card, and with the nightly patch no
GitHub issue -- until its signature changes (a new return date, a new tag, another sat second night, ...). The
acknowledgement is dropped the night its flag closes.

THE CARD'S FIELDS (the record's; card_payload() is what the Worker stores): key (this card), card "flag", flag_kind,
flag_key, subject ("injury" or "rest": a newer card supersedes an open one of the same player and subject), player,
scope, owner, title, why (open_flags.why), news ({status, return_text, quote, reason, sources, confidence} or None),
note, choices ([{label, line}] or [{label, keep: true}]), drafted_at, valid_until.

IW2 (claude/HANDOFF_IW2_IL_ALERTS_HUB_AND_GM_2026-12-19.md; Nick 12-19, the mock's screens C and D): A MID-WEEK IL
CHANGE (open_flags kind "il-midweek", modules/il_watch's issue) IS A CARD TOO, subject "il" (it never supersedes an
injury or rest card): title "Mid-week IL change"; why "Dana took Ned Hale off IL."; "lines" ([{text, hot}], il_lines):
the day, week and "not a window day"; the moves; the rule in words; the starts ("Started again: ... (you marked him
benched Fri 02-01)" once he starts after a Benched); his starting slot tonight (hot); where to bench him in Yahoo.
Two choices, no entry line (one tap settles it):
  "Benched, Dana told"   a Keep: the existing acknowledgement on the flag's key (gm_moves.apply_injury ->
                         injury_drafts.record_ack). Quiet until he starts again (open_flags.kept / il_covers: a new
                         start, or a starting slot on a day the card didn't warn of, is a new card). "Done, Dana told"
                         when there is nothing to bench (a change that only sent players down, or a week that's over).
  "Keep it open"         {"open": true}: nothing is saved (the page only marks it); the card waits, renewed nightly.
The flag closes itself the night after the next window ("No longer needed: the next window has passed.").
THE AFTERNOON (post_il, scripts/il_cards.py, Nick's answer 4: "warns before tip"): after the afternoon run's IL check,
its new IL cards only (a change made today, or a starting slot tonight), pushed with no model call; nothing else on his
page is touched (the nightly renews and closes).
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

KEEP_PREFIX = "Keep as is: "                 # a Keep receipt's text (not a phone entry: gm_moves.apply_injury)
IL = "il-midweek"                            # IW2: open_flags.IL
SUBJECTS = {"return-passed": "injury", "rest-flag": "rest", "rest-review": "rest", "rest-ofs": "rest",
            "rest-term": "rest", "rest-end": "rest", "rest-keep": "rest", "limit-check": "minutes", IL: "il"}
TITLES = {"return-passed": "Return date passed", "rest-flag": "Rest pattern", "rest-review": "Rest entry to review",
          "rest-ofs": "Rest entry, out for season", "rest-term": "Rest pattern: for good or for now?",
          "rest-end": "End his rest pattern?", "rest-keep": "Keep his rest pattern?", "limit-check": "Is his limit lifted?",
          IL: "Mid-week IL change"}
# IW2: where Nick benches him (Yahoo's commissioner tools; the card's foot line)
YAHOO_BENCH = "Bench him in Yahoo: Commissioner Tools \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK} Manage Other Teams \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK} Edit Rosters \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK} Edit Roster for {manager}'s team"   # Nick 12-19: Yahoo's menu words
QUESTIONS = ("rest-term", "rest-end", "rest-keep", "limit-check")       # IS1: cards that are no flag of open_flags
DOW = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
OPEN_STATES = ("checked", "confirmed")      # the Worker's: waiting, or being saved
PLAYS = ("Available", "Probable")
NO_LONGER = "No longer needed: "


class FlagCardError(ValueError):
    """A flag that can't become a card (named in the step's notes; never stops the other cards)."""


# =============================================================================
# small pieces
# =============================================================================

def keep_text(player: str) -> str:
    return f"{KEEP_PREFIX}{player}"


def keep_player(text) -> Optional[str]:
    """The player of a Keep receipt's text, or None for any other text."""
    t = str(text or "")
    if not t.startswith(KEEP_PREFIX):
        return None
    return t[len(KEEP_PREFIX):].strip() or None


def _fold(name) -> str:
    from .move_ledger import _fold as f
    return f(str(name))


def day_text(d: date) -> str:
    """"Sat 12-13"."""
    return f"{DOW[d.weekday()]} {d.month:02d}-{d.day:02d}"


def fill(line: str, d: date) -> str:
    """The flag's entry with its MM/DD filled (the phone grammar's MM/DD)."""
    if "MM/DD" not in line:
        raise FlagCardError(f"no MM/DD to fill in {line!r}")
    return line.replace("MM/DD", f"{d.month:02d}/{d.day:02d}")


def team_dates(base) -> dict:
    """{NBA team: sorted game dates}: the NBA schedule file's REAL games (no stand-ins)."""
    from . import injury_entries as ie, nba_schedule as ns
    return ie.team_games(ns.read_raw(ns.schedule_path(base)))


def next_game(dates, today: date) -> Optional[date]:
    """His team's first game after today, or None."""
    later = sorted(d for d in (dates or ()) if d > today)
    return later[0] if later else None


def last_played(base, name: str, since: date, today: date) -> Optional[date]:
    """The last game he played on or after `since` (before today) by the game logs (data/player_actuals.json, the
    engine's box scores), or None. SOFT: never raises."""
    try:
        from . import player_actuals as pa
        f, best = _fold(name), None
        for rec in ((pa.load(base, required=False) or {}).get("players") or {}).values():
            if _fold(rec.get("name")) != f:
                continue
            for d, v in (rec.get("days") or {}).items():
                dd = date.fromisoformat(d[:10])
                if since <= dd < today and isinstance(v, list) and len(v) > 1 and (v[1] or 0) >= 1:
                    best = max(best, dd) if best else dd
        return best
    except Exception:                                    # noqa: BLE001 -- what it doesn't know, it doesn't say
        return None


def played_since(base, name: str, since: date, today: date) -> Optional[str]:
    """What the engine knows of a game he played on or after `since` (before today): a box score (last_played), else
    the NBA report's Available/Probable for a game. None when it knows of none. SOFT: never raises."""
    try:
        f = _fold(name)
        best = last_played(base, name, since, today)
        if best:
            return f"He played {day_text(best)} (box score)."
        from . import nba_injury_report as nr
        seen = None
        for r in nr.read_rows(base):
            for e in r.get("entries") or []:
                if _fold(e.get("player")) != f or str(e.get("status")) not in PLAYS:
                    continue
                g = date.fromisoformat(str(e.get("game_date"))[:10])
                if since <= g < today and (seen is None or g > seen[0]):
                    seen = (g, str(e.get("status")))
        if seen:
            return f"The NBA report listed him {seen[1]} for {day_text(seen[0])}."
    except Exception:                                    # noqa: BLE001 -- a note only
        return None
    return None


def card_key(flag_key: str, news_key, at: datetime) -> str:
    return hashlib.sha256(json.dumps(["flag", flag_key, news_key, at.isoformat()]).encode()).hexdigest()[:12]


def is_open(c: dict, now: datetime) -> bool:
    """A card waiting (or being saved) on the Worker, as far as the record knows."""
    st = c.get("worker_state")
    live = bool(c.get("valid_until")) and datetime.fromisoformat(c["valid_until"]) > now
    return st in OPEN_STATES or (st is None and bool(c.get("pushed")) and live)


# =============================================================================
# the news (ID1's draft about this very entry)
# =============================================================================

def news_for(rec: dict, player: str, entry_return, but: Optional[dict] = None) -> Optional[dict]:
    """The newest ID1 draft for him about his entry as it stands (its signature's entry_return), with an answer
    (checked), or None. but: a draft to leave out (tonight's own). A re-check that found the same news ("same", AF1) is left out: the card keeps the one
    it was made from."""
    f, want = _fold(player), str(entry_return or "")[:10]
    hits = [d for d in rec.get("drafts") or [] if _fold(d.get("player")) == f and d.get("checked")
            and d.get("status") != "same" and d is not but
            and str((d.get("signature") or {}).get("entry_return") or "")[:10] == want]
    return max(hits, key=lambda d: d["drafted_at"]) if hits else None


def news_view(d: Optional[dict], checked_tonight: bool) -> dict:
    """The card's news block: {"status": "date" | "no-date" | "not-checked", "return_text", "quote", "reason",
    "sources", "confidence", "date"}. "date": ISO, only when the news gave a saveable date."""
    if d is None:
        return {"status": "not-checked", "return_text": None, "quote": None, "sources": [], "confidence": None,
                "reason": ("The news wasn't checked tonight: it's checked on the next one." if checked_tonight else "The news wasn't checked for him."),
                "date": None}
    from .injury_drafts import with_fresh            # IF1: the freshness words ("newest news: ...", or stale)
    ck = d.get("checked") or {}
    base = {"return_text": with_fresh(d.get("return_text"), d), "quote": ck.get("quote"), "sources": ck.get("sources") or [],
            "confidence": ck.get("confidence"), "reason": ck.get("reason")}
    if d.get("back"):                                    # AF3: "He's back: <quote>. Remove his entry?"
        return {**base, "status": "no-date", "date": None, "quote": None}
    if d.get("status") == "card" and d.get("line") and ck.get("date"):
        return {**base, "status": "date", "date": ck["date"]}
    season = ck.get("kind") == "season" and not d.get("line")
    return {**base, "status": "no-date", "date": None,
            "return_text": with_fresh("Out for the season (the news)" if season else "No new date in the news", d),
            "reason": " ".join(x for x in (ck.get("reason"), d.get("why_not")) if x) or None}


# =============================================================================
# one card
# =============================================================================

def push_why(ck: dict) -> str:
    """How the news made the date a "Push to <date>" choice names: "the news" for a stated one, else the engine's
    own words for a range or a re-evaluation (injury_drafts.mark_text)."""
    from .injury_drafts import mark_text
    return mark_text(ck) if ck.get("estimate") else "the news"


def return_choices(*, today: date, tag, news_date: Optional[date], news_ok: bool, why: str = "the news",
                   season: bool = False, plays: bool = False, next_day: Optional[date] = None,
                   back: bool = False) -> dict:
    """AF1: a passed return date's pushes and whether Keep comes first (the docstring's THE FIRST CHOICE):
    {"pushes": [(label, day)], "keep_first"}. news_date: the news's date, saveable (news_ok) or not; plays: the NBA
    report has him Available or Probable for a coming game; tag: his Yahoo tag tonight (None: unknown)."""
    if back:                                             # AF3: he's back: the removal first, no push
        return {"pushes": [], "keep_first": False}
    nxt = [] if next_day is None else [(f"Push to his next game ({day_text(next_day)})", next_day)]
    ahead = news_date is not None and news_date > today
    if ahead and news_ok:
        if news_date == next_day:
            return {"pushes": [(f"Push to his next game ({day_text(next_day)}, {why})", next_day)], "keep_first": False}
        before = nxt if next_day is not None and next_day < news_date else []
        return {"pushes": [(f"Push to {day_text(news_date)} ({why})", news_date)] + before, "keep_first": False}
    if ahead or season:
        return {"pushes": [], "keep_first": True}
    out = str(tag or "O").upper() in ("O", "OFS")        # an unknown tag is read as out: never a push by default
    return {"pushes": nxt, "keep_first": not nxt or (out and not plays)}


def first_choice_problem(card: dict, news_date: Optional[date], today: date) -> Optional[str]:
    """THE GUARD (AF1 Part 4, rule 3): why the card's first choice contradicts its own news, or None. The news has a
    date to come: a first choice that pushes is on or after it."""
    first = (card.get("choices") or [{}])[0]
    if news_date is None or news_date <= today or "push_day" not in first:
        return None
    d = date.fromisoformat(first["push_day"])
    return None if d >= news_date else f"its first choice ({day_text(d)}) is before the news's date ({day_text(news_date)})"


def rest_count(issue: dict) -> Optional[tuple]:
    """IJ2: (second nights he sat, second nights seen after a played first night) this season, from the flag's own
    nights ("recent": rest_patterns.Counts), or None (a block from before HF1)."""
    r = issue.get("recent")
    return (sum(1 for _d, s in r if s), len(r)) if r else None


def rest_choices(issue: dict, min_nights: int, all_nights: int) -> dict:
    """IJ2: a rest flag's card: {"choices", "note"} (the docstring's rest-flag). min_nights: absence.b2b_one_in_min_nights;
    all_nights: absence_rest_entry.flag.last_second_nights (sitting every one of that many is the pattern itself)."""
    base, p = choices(issue), str(issue["player"])
    got = rest_count(issue)
    if got is None:
        return {"choices": base, "note": None}
    sat, seen = got
    note = f"He sat {sat} of {seen} second nights this season after playing the first."
    none = [c for c in base if c["line"].endswith(" no entry")]
    rest = [c for c in base if c not in none]
    if sat == seen and seen >= all_nights:
        return {"choices": base, "note": note}
    if seen < min_nights or not sat:
        return {"choices": none + rest, "note": f"{note} Under {min_nights} is too few to call a pattern, so no entry comes first."}
    spec = {"kind": "b2b_one_in", "n": max(2, round(seen / sat))}
    some = [{"label": f"Sits about 1 in {spec['n']} second nights, for {w}", "line": _line("rest", p, spec=spec, term=t)}
            for w, t in (("good", "permanent"), ("now", "temporary"))]
    return {"choices": some + [c for c in rest if c["line"].endswith("b2b permanent")] + none, "note": note}


def choices(issue: dict, *, pushes=(), keep_first: bool = False, inert: bool = False,
            review_day: Optional[date] = None, season: Optional[dict] = None) -> list:
    """The card's choices, best first: [{"label", "line"}] or [{"label", "keep": True}]. Lines from
    open_flags.entries (the one definition), MM/DD filled. pushes: [(label, day)]; a push carries its "push_day"
    (the guard's; not sent to the Worker). season (AF3): injury_drafts.season_choice's, first when the news says so."""
    from . import open_flags as of
    k, p = of.kind_of(issue), str(issue["player"])
    ent = of.entries(issue)
    keep = {"label": "Keep it as is", "keep": True}
    if k == "return-passed":
        remove = ent[1][1]
        if inert:
            return [{"label": "Remove it", "line": remove}, {"label": "Keep it", "keep": True}]
        out = [{"label": lab, "line": fill(ent[0][1], d), "push_day": d.isoformat()} for lab, d in pushes]
        remove = {"label": "Remove the entry", "line": remove}
        out = [keep] + out + [remove] if keep_first else out + [remove, keep]
        return [season] + out if season else out
    if k == "rest-flag":                                 # IS1: the pattern, and whether it lasts, in one tap
        (night, b2b), (some, one_in), *rest = ent
        return [{"label": f"{night}, for good", "line": f"{b2b} permanent"},
                {"label": f"{night}, for now", "line": f"{b2b} temporary"},
                {"label": f"{some}, for good", "line": f"{one_in} permanent"}] + [{"label": lab, "line": e} for lab, e in rest]
    if k == "rest-review":
        out = []
        for lab, e in ent:
            if "MM/DD" in e:
                if review_day is None:
                    continue
                out.append({"label": f"Keep it (review {day_text(review_day)})", "line": fill(e, review_day)})
            else:
                out.append({"label": lab, "line": e})
        return out
    return [{"label": ent[0][0], "line": ent[0][1]}, {"label": "Keep it", "keep": True}]      # rest-ofs


def il_benched_on(issue: dict, acks) -> Optional[dict]:
    """IW2: his latest "Benched" on this very change (an ack with its card's signature: open_flags.with_signatures),
    as {"at": the tap's time, "starts": the starts that card had}, or None."""
    from . import open_flags as of
    now = of.signature(issue)
    hits = [a for a in acks or () if isinstance(a, dict) and isinstance(a.get("signature"), dict)
            and a.get("kind") == IL and of._change(a["signature"]) == of._change(now)]
    if not hits:
        return None
    a = max(hits, key=lambda a: str(a.get("at") or ""))
    return {"at": a.get("at"), "starts": list(a["signature"].get("starts") or [])}


def il_lines(issue: dict, benched: Optional[dict] = None) -> list:
    """IW2: the IL card's lines, [{"text", "hot"}] (the mock's screens C, D and E), from il_watch's issue."""
    m, p, w = str(issue["manager"]), str(issue["player"]), issue["week"]
    d = date.fromisoformat(str(issue["day"])[:10])
    nxt = date.fromisoformat(issue["next_window"]) if issue.get("next_window") else None
    end = date.fromisoformat(issue["week_end"]) if issue.get("week_end") else None
    up = bool(issue.get("brought_up"))
    down = [x for x in issue.get("sent_down") or [] if x != p] if up else []
    until = f"the next window ({day_text(nxt)})" if nxt else "the end of the season"
    out = [{"text": f"{day_text(d)} \N{MIDDLE DOT} week {w} \N{MIDDLE DOT} not a window day", "hot": False}]
    if issue.get("again"):
        out.append({"text": "The same change again on " + ", ".join(day_text(date.fromisoformat(x)) for x in issue["again"])
                    + ".", "hot": True})
    out.append({"text": (f"{p} up from IL" + "".join(f" \N{MIDDLE DOT} {x} to IL" for x in down)) if up
                else f"{p} to IL", "hot": False})
    out.append({"text": ("The rule: IL slots change only in the Monday window. The player brought up sits on the "
                         f"bench, scoring nothing, until {until}.") if up else
                ("The rule: IL slots change only in the Monday window. The player sent down stays where he is: "
                 f"nothing to bench until {until}."), "hot": False})
    if up:
        starts = [x for x in issue.get("starts") or []]
        if starts:
            new = [x for x in starts if benched and x["day"] not in benched["starts"]]
            out.append({"text": issue.get("starts_line") or "", "hot": True})
            if new:
                when = datetime.fromisoformat(str(benched["at"])) if benched.get("at") else None
                out.append({"text": "Started again: " + ", ".join(f"{day_text(date.fromisoformat(x['day']))} ({x['slot']})"
                                                               for x in new)
                            + (f" (you marked him benched {day_text(when.date())})" if when else "") + ".", "hot": True})
        else:
            out.append({"text": "Not in a starting slot since the change." if issue.get("logged_through")
                        else "No lineup logged since the change yet.", "hot": False})
        if issue.get("tonight_line"):
            out.append({"text": issue["tonight_line"], "hot": True})
    return out


def il_card(issue: dict, ctx: dict) -> dict:
    """IW2: a mid-week IL change's card (the record's row; not yet keyed or pushed). ctx: "acks" (with signatures:
    open_flags.with_signatures), "today"."""
    from . import open_flags as of
    m, p = str(issue["manager"]), str(issue["player"])
    up = bool(issue.get("brought_up"))
    end = date.fromisoformat(issue["week_end"]) if issue.get("week_end") else None
    benchable = up and end is not None and end >= ctx["today"]
    lines = il_lines(issue, il_benched_on(issue, ctx.get("acks")))
    # Nick 12-19: the commissioner's Edit Roster changes only TODAY's lineup, so the bench is a game-day job
    foot = (YAHOO_BENCH.format(manager=m) + f": BN on each day he has a game, before tip, through {day_text(end)} "
            "(it changes only that day's lineup).") if benchable else None
    return {"card": "flag", "flag_kind": IL, "flag_key": of.flag_key(issue), "subject": SUBJECTS[IL], "player": p,
            "scope": "rostered", "owner": m, "title": TITLES[IL],
            "why": f"{m} took {p} off IL." if up else f"{m} put {p} on IL.", "news": None, "note": foot,
            "lines": lines, "news_key": None, "signature": of.signature(issue), "refused_choices": [],
            "choices": [{"label": f"{'Benched' if benchable else 'Done'}, {m} told"[:80], "keep": True},
                        {"label": "Keep it open", "open": True}]}


def build(issue: dict, ctx: dict) -> dict:
    """One flag's card (the record's row; not yet keyed or pushed). ctx: today, now, base, fx (injury_drafts.facts),
    rec, team_dates, review_days, precheck (line -> refusal or None), checked_tonight (set of folded names). IW2: a
    mid-week IL change is il_card's (ctx "acks")."""
    from . import open_flags as of
    from .data_loader import PlayerIndex
    if issue.get("kind") == IL:
        return il_card(issue, ctx)
    k, p = kind_of(issue), str(issue["player"])
    today, fx = ctx["today"], ctx["fx"]
    pool = PlayerIndex(dict(fx["pool"]))
    hit = pool.get(p)
    rost = PlayerIndex({n: True for n in fx.get("raw_rostered") or ()})
    fa_list = fx.get("raw_free_agents")
    fas = PlayerIndex({n: True for n in fa_list or ()})
    if hit is not None:
        scope, owner = hit["scope"], hit.get("owner")
    elif rost.get(p) is not None:
        scope, owner = "rostered", None
    elif fas.get(p) is not None:
        scope, owner = "free agent", None
    else:
        scope, owner = "not rostered", None
    ask = k in QUESTIONS                                 # IS1
    card = {"card": "flag", "flag_kind": k, "flag_key": key_of(issue), "subject": SUBJECTS[k], "player": p,
            "scope": scope, "owner": owner, "title": TITLES[k], "why": issue["why"] if ask else of.why(issue),
            "news": issue.get("news"), "note": issue.get("note"), "news_key": None,
            "signature": signature_of(issue), "refused_choices": []}
    opts, asked = {}, None
    news_date = None
    if k == "return-passed":
        inert = scope == "not rostered" and fa_list is not None
        rd = date.fromisoformat(str(issue["return_date"])[:10])
        if inert:
            card["note"] = " ".join(x for x in ("His entry affects nothing now (not on a roster).",
                                                played_since(ctx["base"], p, rd, today)) if x)
            opts["inert"] = True
        else:
            if scope == "not rostered":
                card["note"] = "His Yahoo tag is unknown tonight (the free agents weren't fetched)."
            d = news_for(ctx["rec"], p, issue.get("return_date"))
            nv = news_view(d, _fold(p) in ctx.get("checked_tonight", ()))
            card["news"], card["news_key"] = nv, (d or {}).get("key")
            ck = (d or {}).get("checked") or {}
            ok = False
            if ck.get("date") and not ck.get("no_source"):
                news_date = date.fromisoformat(ck["date"])
            if nv["status"] == "date":
                line = fill(of.entries(issue)[0][1], news_date)
                why = ctx["precheck"](line)
                ok = why is None
                if not ok:
                    card["refused_choices"].append({"line": line, "why": why})
                    nv.update(status="no-date", reason=f"The news date ({day_text(news_date)}) can't be saved: {why}")
            team = (hit or {}).get("nba_team")
            ng = next_game(ctx["team_dates"].get(str(team or "").upper()), today) if team else None
            if ng is None:
                card["refused_choices"].append({"line": of.entries(issue)[0][1],
                                                "why": "no next game found in his team's schedule"})
            plays = any(r.get("status") in PLAYS and date.fromisoformat(str(r["game_date"])[:10]) > today
                        for r in (hit or {}).get("report") or ())
            opts.update(return_choices(today=today, tag=(hit or {}).get("tag") or issue.get("tag"), news_date=news_date,
                                       news_ok=ok, why=push_why(ck), season=ck.get("kind") == "season", plays=plays,
                                       next_day=ng, back=bool((d or {}).get("back"))))
            if ck.get("kind") == "season":
                from .injury_drafts import season_choice
                opts["season"] = season_choice(ctx["base"], p)
    elif k == "rest-flag" and rest_count(issue):         # IJ2: the count, and what it is enough for
        from .absence import b2b_one_in_min_nights, rest_config
        asked = rest_choices(issue, b2b_one_in_min_nights(), rest_config()["flag"]["last_second_nights"])
        card["note"] = asked["note"]
    elif k == "rest-review":
        opts["review_day"] = today + timedelta(days=int(ctx["review_days"]))
    out = []
    tail = limit_tail(hit, d, today) if k == "return-passed" and not opts.get("inert") else None
    for c in (issue["choices"] if ask else asked["choices"] if asked else choices(issue, **opts)):
        if tail and c.get("line") and (c.get("push_day") == (news_date.isoformat() if news_date else None)
                                       if c.get("push_day") else opts.get("back")):
            full = f"{c['line']}, minutes {tail[0]}"     # IS1: the limit the news gives, in the same tap
            if ctx["precheck"](full) is None:
                c = {**c, "line": full, "label": f"{c['label']} \N{MIDDLE DOT} {tail[1]}"[:80]}
        if c.get("keep"):
            out.append(c)
            continue
        why = ctx["precheck"](c["line"])
        if why is None:
            out.append(c)
        else:
            card["refused_choices"].append({"line": c["line"], "why": why})
    if card["refused_choices"] and not any(x.get("line") for x in out):
        # AF3: nothing can be saved tonight: the card says why, and "Keep it as is" still settles it
        card["note"] = " ".join(x for x in (card["note"], "Nothing else can be saved tonight: "
                                            + str(card["refused_choices"][-1]["why"]).rstrip(".") + ".") if x)[:300]
        if not any(x.get("keep") for x in out):
            out.append({"label": "Keep it as is", "keep": True})
    card["choices"] = out
    bad = first_choice_problem(card, news_date, today)
    if bad:
        raise FlagCardError(bad)
    return card


def limit_tail(hit: Optional[dict], d: Optional[dict], today: date) -> Optional[tuple]:
    """IS1: the minutes limit in a flag's news (injury_drafts.limit_of), when it is one he hasn't on file."""
    from .injury_drafts import limit_news, limit_of
    ck = (d or {}).get("checked") or {}
    return limit_of(ck, today) if ck.get("minutes") and limit_news(hit or {}, ck) else None


# =============================================================================
# IS1: the questions a rest entry or a minutes limit asks
# =============================================================================

def kind_of(issue: dict) -> str:
    from . import open_flags as of
    return issue["kind"] if issue.get("kind") in QUESTIONS else of.kind_of(issue)


def signature_of(issue: dict) -> dict:
    """What the question rests on: its kind, the player and its "about" (the night he played, the news, the limit)."""
    from . import open_flags as of
    if issue.get("kind") in QUESTIONS:
        return {"kind": issue["kind"], "player": _fold(issue["player"]), "about": issue["about"]}
    return of.signature(issue)


def question_key(issue: dict) -> str:
    return hashlib.sha256(json.dumps(signature_of(issue), sort_keys=True).encode()).hexdigest()[:12]


def key_of(issue: dict) -> str:
    from . import open_flags as of
    return question_key(issue) if issue.get("kind") in QUESTIONS else of.flag_key(issue)


def _line(form: str, player: str, **kw) -> str:
    from .phone_entries import format_title
    return format_title({"kind": "injury", "form": form, "name": player, **kw})


def _q(kind: str, player: str, about, why: str, choices_: list, note: Optional[str] = None, news: Optional[dict] = None) -> dict:
    return {"kind": kind, "player": player, "about": about, "why": why, "note": note, "news": news, "choices": choices_}


def _end(player: str) -> dict:
    return {"label": "End his rest pattern", "line": _line("rest-remove", player)}


def cleared_question(e: dict, check: dict) -> dict:
    """A temporary rest entry whose news check found him cleared for both nights."""
    p = str(e["player_name"])
    return _q("rest-end", p, ["news", check["at"]], "The news says he's cleared to play both nights of a back-to-back.",
              [_end(p), {"label": "Keep it as is", "keep": True}],
              news={"status": "no-date", "return_text": "Cleared for both nights", "quote": check.get("quote"),
                    "reason": check.get("reason"), "sources": check.get("sources") or [],
                    "confidence": check.get("confidence"), "date": None})


def limit_question(e: dict, days: list, minutes: list, default_games: int) -> dict:
    """A minutes limit whose games are over. days: the games it covered; minutes: [(day, minutes)] he played since it
    began."""
    from . import minutes_limits as ml
    p, lim = str(e["player_name"]), e.get("limit")
    span = {"games": e.get("games") or default_games, "until": None}
    n = span["games"]
    cs = [{"label": "Lifted", "line": _line("minutes-remove", p)},
          {"label": f"Keep it {n} more game{'' if n == 1 else 's'}", "line": _line("minutes", p, limit=ml.spec(lim, span))}]
    if minutes and lim and lim < minutes[-1][1] <= ml.MAX_LIMIT:
        m = int(minutes[-1][1])
        cs.append({"label": f"Change it to {m} minutes, {n} more game{'' if n == 1 else 's'}",
                   "line": _line("minutes", p, limit=ml.spec(m, span))})
    why = (f"The {len(days)} game{'' if len(days) == 1 else 's'} his {ml.text(lim)} covered {'is' if len(days) == 1 else 'are'} over."
           if days else f"The days his {ml.text(lim)} covered are over.")
    note = ("He played " + ", ".join(f"{m} minutes {day_text(d)}" for d, m in minutes[-3:]) + " (box score)."
            if minutes else "No box score has him playing since it began.")
    return _q("limit-check", p, [e.get("from"), lim, e.get("games"), e.get("until"), e.get("set_at")], why, cs, note=note)


def questions(base, now: datetime, blob: dict, rec: dict, fx: dict, cfg: dict) -> list:
    """Tonight's questions (the docstring's QUESTIONS), a player's first only. A rest entry on a player Yahoo has out for
    the season is the hub's own flag (rest-ofs)."""
    from . import absence, minutes_limits as ml, player_actuals as pa, rest_patterns as rp
    from .data_loader import PlayerIndex
    from .injury_drafts import rest_checks_of
    today, out = now.date(), []
    rests, limits = blob.get("rest") or [], blob.get("minutes") or []
    if not rests and not limits:
        return out
    dates, actuals = team_dates(base), pa.load(base, required=False)
    yesterday = today - timedelta(days=1)

    def team(e):
        return dates.get(str(e.get("nba_team") or "").upper()) or []
    for e in rests:
        p = str(e["player_name"])
        if absence.season_out(fx["tags"].get(p) or "HEALTHY"):
            continue
        days = pa.find_days(actuals, p) if actuals else None
        hit = rp.entry_question(e, days, team(e), yesterday, cfg["rest_played_row"])
        keep = {"label": "Keep it as is", "keep": True}
        if hit and hit[0] == "rest-end":
            out.append(_q("rest-end", p, ["played", hit[1].isoformat()],
                          f"He played both nights of his last back-to-back ({day_text(hit[1] - timedelta(days=1))} and "
                          f"{day_text(hit[1])}).", [_end(p), keep]))
        elif hit:
            n = cfg["rest_played_row"]
            out.append(_q("rest-keep", p, ["played", hit[1].isoformat()],
                          f"A permanent rest pattern, but he played both nights of his last {n} back-to-backs.",
                          [keep, _end(p), {"label": "Make it temporary", "line": _line("rest-term", p, term="temporary")}]))
        elif e.get("term") == "temporary":
            checks = rest_checks_of(rec, e)
            if checks and checks[-1]["status"] == "cleared":
                out.append(cleared_question(e, checks[-1]))
        elif not e.get("term"):
            c = rp.season_counts(days or {}, team(e), yesterday)
            note = f"This season he sat {c.text()} second nights after playing the first." if c.after_played else None
            out.append(_q("rest-term", p, ["term"], f"Your entry: he {absence.rest_text({k: e[k] for k in ('kind', 'n') if k in e})}. "
                          "Does it last? A temporary one is checked in the news until he plays both nights.",
                          [{"label": "Permanent", "line": _line("rest-term", p, term="permanent")},
                           {"label": "Temporary", "line": _line("rest-term", p, term="temporary")}], note=note))
    inj = PlayerIndex({str(x.get("player_name")): x for x in blob.get("players") or []})
    for e in limits:
        if str(fx["tags"].get(str(e["player_name"])) or "HEALTHY").upper() in ("O", "OFS"):
            continue                                 # out today: his limit isn't being used, so it can't be over
        mine = inj.get(str(e["player_name"])) or {}
        rd = absence.parse_return_date(mine.get("return_date"), e["player_name"])
        days = ml.limited_days(e, team(e), rd)
        played, tracked = [], False
        for r in ((actuals or {}).get("players") or {}).values():
            if _fold(r.get("name")) == _fold(e["player_name"]):
                tracked = True
                mins = r.get("min_days") or {}
                played = sorted((date.fromisoformat(d), mins[d]) for d, v in (r.get("days") or {}).items()
                                if d >= e["from"] and v[1] and mins.get(d))
        if e.get("until"):
            over = date.fromisoformat(e["until"]) < today
        elif tracked:
            # Reviewer 12-19: a limit covers games HE plays. Counting his team's games from a return date that was
            # pushed back (an unsaved card, a setback) asked "Is his limit lifted?" while he was still out.
            over = len(played) >= (e.get("games") or ml.config()["default_games"])
        else:                                        # no box scores for him: the schedule's games, as before
            over = days[-1] < today if days else False
        if over:
            out.append(limit_question(e, days, played, ml.config()["default_games"]))
    return out


def card_payload(c: dict) -> dict:
    """What the Worker stores for a flag card. IW2: an IL card's "lines" too."""
    out = {k: c.get(k) for k in ("key", "card", "flag_kind", "flag_key", "subject", "player", "scope", "owner",
                                 "title", "why", "news", "note", "choices", "drafted_at", "valid_until")}
    out["choices"] = [{k: v for k, v in x.items() if k != "push_day"} for x in c.get("choices") or []]
    if c.get("lines"):
        out["lines"] = [{"text": str(x["text"]), "hot": bool(x.get("hot"))} for x in c["lines"]]
    return out


# =============================================================================
# the night's plan
# =============================================================================

def _gone_why(kind: str, answered: bool) -> str:
    if kind == IL:                                       # IW2: it closes itself the night after the next window
        return NO_LONGER + "the next window has passed."
    if answered or kind in QUESTIONS:
        return NO_LONGER + ("his entry was changed." if kind == "return-passed" else "his minutes limit was changed."
                            if kind == "limit-check" else "his rest entry was changed.")
    return NO_LONGER + {"return-passed": "the nightly no longer flags his return date.",
                        "rest-flag": "the data no longer flags a pattern.",
                        "rest-review": "his rest entry isn't due for review now.",
                        "rest-ofs": "the flag cleared (his tag, or the entry)."}.get(kind, "the flag closed.")


def plan(base, now: datetime, rec: dict, block, blob: dict, *, fx: dict, cfg: dict, precheck, review_days: int,
         checked_tonight=(), questions=()) -> dict:
    """The night's flag cards, and the questions' (IS1): {"new": [cards to push], "renew": [keys], "closed": [{key, why}], "notes": [...],
    "open": n open flags, "no_card": [players whose flag got no card], "acks_dropped": n}. Updates rec in place (rec["flag_cards"], rec["acks"])."""
    from . import open_flags as of
    today = now.date()
    cards, acks = rec.setdefault("flag_cards", []), rec.setdefault("acks", [])
    acks_v = of.with_signatures(acks, cards)             # IW2: an IL ack carries its card's signature (kept)
    issues = of.open_now(block, blob, today, acks_v)
    still = [i for i in of.flags(block) if of.still_open(i, blob, today)]
    all_open = {of.flag_key(i) for i in still} | {question_key(q) for q in questions}
    il_open = {of._change(of.signature(i)) for i in still if of.kind_of(i) == IL}
    # IS1: one rest card a player: an end or a keep stands in for his review (it can end the entry too); a review or an
    # OFS flag comes before the term
    asked = [q for q in questions if not any(a.get("flag_key") == question_key(q) for a in acks)]
    first = {_fold(q["player"]) for q in asked if q["kind"] in ("rest-end", "rest-keep")}
    issues = [i for i in issues if not (of.kind_of(i) == "rest-review" and _fold(i["player"]) in first)]
    flagged = {_fold(i["player"]) for i in issues if SUBJECTS[of.kind_of(i)] == "rest"}
    issues += [q for q in asked if SUBJECTS[q["kind"]] != "rest" or _fold(q["player"]) not in flagged]
    before = len(acks)
    if block is not None:                                # IW2: an IL ack stays while its change is open (il_covers)
        rec["acks"] = acks = [a for a, v in zip(acks, acks_v) if a.get("flag_key") in all_open
                              or (isinstance(v.get("signature"), dict) and of._change(v["signature"]) in il_open)]
    out = {"new": [], "renew": [], "closed": [], "notes": [], "open": len(issues), "no_card": [],
           "acks_dropped": before - len(acks)}
    ctx = {"today": today, "now": now, "base": Path(base), "fx": fx, "rec": rec, "precheck": precheck,
           "review_days": review_days, "checked_tonight": set(checked_tonight), "acks": acks_v}
    try:
        ctx["team_dates"] = team_dates(base)
    except Exception as e:                               # noqa: BLE001 -- the push-to-next-game choice is left off
        ctx["team_dates"] = {}
        out["notes"].append(f"the NBA schedule couldn't be read ({type(e).__name__}): no next-game choices")
    latest = {}
    for c in sorted(cards, key=lambda c: c["drafted_at"]):
        latest[c["flag_key"]] = c
    until = (now + timedelta(days=cfg["valid_days"])).isoformat(timespec="seconds")
    wanted = set()
    for i in issues:
        fk = key_of(i)
        wanted.add(fk)
        try:
            new = build(i, ctx)
        except Exception as e:                           # noqa: BLE001 -- one flag never stops the others
            out["notes"].append(f"{i.get('player')} ({kind_of(i)}): no card ({type(e).__name__}: {e})")
            out["no_card"].append(str(i.get("player")))
            continue
        cur = latest.get(fk)
        # AF1: his next game was played, or the report changed: the card's choices moved, so it is drawn again
        moved = (cur is not None and new["flag_kind"] == "return-passed" and cur.get("worker_state") != "confirmed"
                 and card_payload(cur)["choices"] != card_payload(new)["choices"])
        if cur is not None and is_open(cur, now) and cur.get("news_key") == new["news_key"] and not moved:
            if cur.get("worker_state") == "checked" or (cur.get("worker_state") is None and cur.get("pushed")):
                cur["valid_until"] = until
                out["renew"].append(cur["key"])
            continue                                     # being saved: it keeps its card
        if cur is not None and not cur.get("pushed") and cur.get("worker_state") is None \
                and cur.get("news_key") == new["news_key"] and cur.get("choices") == new["choices"]:
            cur["valid_until"] = until                   # never reached the Worker: send it again
            out["new"].append(cur)
            continue
        new.update(key=card_key(fk, new["news_key"], now), drafted_at=now.isoformat(timespec="seconds"),
                   valid_until=until, pushed=False, worker_state=None, code=None, worker_reason=None, choice=None)
        cards.append(new)
        out["new"].append(new)
    fresh = {(_fold(c["player"]), c["subject"]) for c in out["new"]}
    in_block = {of.flag_key(i): i for i in of.flags(block)}
    for fk, c in latest.items():
        if fk in wanted or not is_open(c, now) or c.get("worker_state") == "confirmed" or not c.get("pushed"):
            continue
        if (_fold(c["player"]), c["subject"]) in fresh:
            why = NO_LONGER + "a newer card replaced it."
        else:
            i = in_block.get(fk)
            why = _gone_why(c["flag_kind"], i is not None and not of.still_open(i, blob, today))
        out["closed"].append({"key": c["key"], "why": why})
        c["closing"] = why
    return out


# =============================================================================
# IW2: the afternoon's IL cards
# =============================================================================

def il_new(rec: dict, issues: list, now: datetime, valid_days: int, acks=()) -> list:
    """IW2: the IL cards to push this afternoon: an open IL flag whose card isn't on his page yet (no card for its key,
    or the last one ended without an answer). Added to rec["flag_cards"]; nothing else in the record changes."""
    from . import open_flags as of
    cards = rec.setdefault("flag_cards", [])
    latest = {}
    for c in sorted(cards, key=lambda c: c["drafted_at"]):
        latest[c["flag_key"]] = c
    until = (now + timedelta(days=valid_days)).isoformat(timespec="seconds")
    out = []
    for i in issues:
        if of.kind_of(i) != IL:
            continue
        fk = of.flag_key(i)
        cur = latest.get(fk)
        if cur is not None and (is_open(cur, now) or cur.get("worker_state") in ("confirmed", "applied")):
            continue
        new = il_card(i, {"today": now.date(), "acks": acks})
        new.update(key=card_key(fk, None, now), drafted_at=now.isoformat(timespec="seconds"), valid_until=until,
                   pushed=False, worker_state=None, code=None, worker_reason=None, choice=None)
        cards.append(new)
        out.append(new)
    return out


def post_il(base, now: datetime, *, env=None, cfg_full: dict = None, clock=None) -> dict:
    """IW2: the afternoon run's IL cards (scripts/il_cards.py, after the run's IL check): the open IL flags of the
    latest block (open_flags.latest_block: the afternoon's check stands in for the nightly's), kept ones left out,
    pushed if new. No model call, no other card touched, no summary line. {"open", "new", "seconds", "detail"}.
    SOFT on the Worker (named in "detail"); raises only on a config error or a broken record."""
    import time
    from . import injury_drafts as idr, open_flags as of
    from .data_loader import COMMISSIONER
    clock = clock or time.monotonic
    t0 = clock()
    base = Path(base)
    cfg = idr.config(cfg_full)
    out = {"open": 0, "new": 0, "seconds": 0.0}
    if cfg["mode"] != "on" or cfg["flag_cards"] != "on":
        out["detail"] = "off (injury_drafts.mode / flag_cards)"
        return out
    url, token = idr.worker_env(env)
    if not url or not token:
        out["detail"] = "no cards: the GM Worker isn't configured (GM_WORKER_URL, GM_UPLOAD_TOKEN)"
        return out
    if not COMMISSIONER:
        raise idr.InjuryDraftsConfigError("the league config names no commissioner: the cards have no reader")
    rec = idr.read_record(base)
    try:
        idr.merge_states(rec, idr.fetch_states(url, token))
    except idr.WorkerUnavailable as e:
        out["detail"] = f"no cards: the GM Worker's card states couldn't be read ({e})"
        return out
    block = of.latest_block(base)
    acks = of.with_signatures(rec.get("acks") or [], rec.get("flag_cards") or [])
    issues = [i for i in of.open_now(block, {}, now.date(), acks) if of.kind_of(i) == IL]
    out["open"] = len(issues)
    new = il_new(rec, issues, now, cfg["valid_days"], acks)
    if new:
        try:
            idr.push(url, token, COMMISSIONER, new, now.isoformat(timespec="seconds"))
            for c in new:
                c["pushed"] = True
        except idr.WorkerUnavailable as e:
            out["detail"] = f"{len(new)} IL card(s) not sent ({e}): the nightly sends them"
    out["new"] = len(new)
    idr.write_record(base, rec, now, cfg["keep_days"])
    out["seconds"] = round(clock() - t0, 2)
    out.setdefault("detail", f"IL cards: {out['open']} open, {out['new']} sent ({out['seconds']:.1f} s)"
                   + (": " + ", ".join(f"{c['player']} ({c['owner']})" for c in new) if new else ""))
    return out
