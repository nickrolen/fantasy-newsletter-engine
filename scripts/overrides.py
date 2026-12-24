#!/usr/bin/env python3
"""
overrides.py -- write and check config/INJURY_OVERRIDES.json.

THE POLICY (STATUS_2026-10-28, "Overrides policy"): the overrides file
describes INJURIES, not rosters. Every player with a timeline longer than the
three games a Yahoo tag models goes in, rostered or not. An entry for a
player on no roster is inert until he reappears -- which is the point.

    py scripts/overrides.py add "Tyrese Haliburton" --out 2026-10-27 --back 2026-11-17 --notes "hamstring"
    py scripts/overrides.py add "Jalen Williams" --out 2026-10-20 --season --notes "knee"
    py scripts/overrides.py check
    py scripts/overrides.py refresh-reference

add      computes out_weeks, return_week, return_date, return_games and
         total_week_games from his NBA team's schedule and the FANTASY weeks
         (config/SCHEDULE.json; week 7 is 14 days), prints the entry, asks
         y/n (--yes skips), and writes atomically: every other entry and key
         untouched, nba_team stored, last_updated set to today. Refuses a
         name that matches no NBA player, a --back in the past / outside the
         season / not after --out, a team it cannot determine (then --team),
         and an existing entry for him (then --replace).
         --season: out for the rest of the season -- out through the last
         fantasy week, with no return_week or return_date (Nick, 10-28). No
         stated return, so a rostered OFS tag raises no SeasonOutConflict.
         (Jalen Williams and Cason Wallace are expected back for the Cup:
         ordinary returns, --back 2027-03-29.)
check    READ-ONLY. Lists, for a person to judge: (1) players tagged O or OFS
         with no override, rostered first, by projected FPPG; (2) players in
         an IL slot with no override; (3) entries whose return has passed;
         (4) entries whose name matches no NBA player. Exit 1 when 3 or 4 is
         non-empty, 0 otherwise. Lists 1 and 2 are REVIEW lists: a short O is
         what the tag chain is for, and a healthy or short-term player in an
         IL slot is normal (Nick, 10-28) -- a check that failed every
         ordinary week would be ignored.
refresh-reference
         fetches the NBA player-name reference (modules/nba_reference.py).
         add, check and integrity read it and never touch the network.

STEP 3a (HANDOFF_STEP3A s.2.1) -- the edit forms, also behind Nick's phone
entries (scripts/apply_entry.py calls these same functions, never a copy):

    python scripts/overrides.py set-return "Coby White" --back 2026-11-05
    python scripts/overrides.py set-notes "Paolo Banchero" --notes "ankle"
    python scripts/overrides.py remove "Coby White"

set-return  changes ONLY the return date and what is derived from it:
            out_weeks (from the same first out week: the out date is
            untouched), return_week, return_games, total_week_games, and the
            date inside return_notes. Notes, nba_team and every other key are
            untouched. The same date checks as add.
set-notes   changes only notes.
remove      deletes the entry; a name with no entry refuses. A name with only
            a plays entry removes that (IA1); one with both refuses.

IA1 (Nick, 11-28), "plays" entries -- the override the other way:

    python scripts/overrides.py plays "Kyrie Irving" --from 2026-11-30
    python scripts/overrides.py remove-plays "Kyrie Irving"

plays       from that date his Yahoo Q/D/O tag does not apply (the baseline
            rate only); stored in the file's "plays" list with his tag now
            (tag_at_entry), when and by whom. Expires on its own: a new or
            cleared Yahoo tag, the NBA report listing him Out, or
            absence_plays_entry.expires_after_days after its date (the nightly
            drops it and says so). See plays_change for what refuses.

IA2 (Nick, 11-28), rest entries -- Nick decides a rest pattern; the data only flags:

    python scripts/overrides.py rest "Kyrie Irving" --b2b [--review 2026-12-31]
    python scripts/overrides.py rest "Kyrie Irving" --one-in 4 [--review 2026-12-31]
    python scripts/overrides.py rest "Kyrie Irving" --b2b-one-in 2      (IJ2: second nights only)
    python scripts/overrides.py remove-rest "Kyrie Irving"

rest        b2b: he sits the second night of every back-to-back; --one-in N:
            each game he sits with probability 1/N (modules/absence.py REST
            ENTRIES). Stored in the file's "rest" list with a review date (given,
            or absence_rest_entry.review_after_days from today); on it the entry
            keeps applying and the nightly asks (keep, change or remove). A second
            rest entry for him replaces the first. See rest_change for refusals.

HF1 (Nick, 12-03), "no entry" -- a rest flag answered with no rest entry:

    python scripts/overrides.py no-entry "Rudy Gobert"

no-entry    stored in the file's "rest_no_entry" list ({"player_name", "on",
            "set_at", "set_by"}; "on" the league clock's day). The data's rest
            flag (modules/rest_patterns) leaves him out until he sits another
            back-to-back second night, after a played first night, on or after
            that day. A new one replaces the old; a rest entry for him replaces
            it; one while he has a rest entry refuses (`Rest remove:` stops that).

IS1 (Nick, 12-17), how long a rest pattern lasts, and minutes limits:

    python scripts/overrides.py rest "Kyrie Irving" --b2b --term temporary
    python scripts/overrides.py rest-term "Kyrie Irving" permanent
    python scripts/overrides.py minutes "Jalen Duren" --limit 17 --games 3     (or --until; no --limit: no number)
    python scripts/overrides.py remove-minutes "Jalen Duren"

rest-term   "permanent" (a standing pattern) or "temporary" (a comeback or a stated
            plan: the nightly re-checks it), on the rest entry he has ("term");
            nothing else in it changes, and no price does.
minutes     the file's "minutes" list (modules/minutes_limits): the first game it
            covers is his injury entry's return date, else today. A new one
            replaces the old; a new injury entry for him drops it.

NAMES: a full name as PlayerIndex matches it (accents, suffixes, initials),
else a UNIQUE last name ("Tatum"); two or more refuse listing the candidates,
none refuses with the nearest names (modules/move_ledger.resolve_name, the
ledger's resolver). add resolves among every NBA player (the reference) and
stores the resolved full name; the edit forms resolve among the file's
entries. An add for a player who already has an entry refuses, pointing to the
edit forms.

TIMESTAMPS (task 26): every entry written by add, set-return or set-notes gets
updated_at (the league clock, with its offset); last_updated moves with every
change; every change appends its before and after to output/override_history.jsonl
(modules/override_history), which the closing line reads. Entries written
before this have no updated_at, and none is invented for them.

EXIT CODES: 0 ok; 1 check found something in 3 or 4; 2 refused / failed.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from datetime import date, datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(PROJECT_ROOT))

from modules import injury_entries as ie  # noqa: E402
from modules import nba_reference as nr  # noqa: E402
from modules import override_history as oh  # noqa: E402
from modules.data_loader import PlayerIndex, atomic_write_json  # noqa: E402
from modules.league_clock import league_now, league_today  # noqa: E402
from modules.rest_patterns import rest_since  # noqa: E402

OVERRIDES = Path("config") / "INJURY_OVERRIDES.json"
SCHEDULE = Path("config") / "SCHEDULE.json"


def _read(base: Path, rel: Path) -> dict:
    path = base / rel
    if not path.is_file():
        raise ie.EntryRefused(f"{path} is missing")
    return json.loads(path.read_text(encoding="utf-8"))


def _nba_games(base: Path) -> dict:
    """{team: its game dates} from the schedule every reader reads (nba_schedule.schedule_path: the
    refetched copy once there is one; C16, 12-23: October's file misses a game the NBA has moved since)."""
    from modules import nba_schedule
    path = nba_schedule.schedule_path(base)
    if not path.is_file():
        raise ie.EntryRefused(f"{path} is missing")
    return ie.team_games(nba_schedule.read_raw(path))


def _day(text: str, flag: str) -> date:
    try:
        return date.fromisoformat(str(text).strip())
    except ValueError:
        raise ie.EntryRefused(f"{flag} {text!r} is not YYYY-MM-DD") from None


# =============================================================================
# add
# =============================================================================

def _names_by_person(ref) -> list:
    """Every name the reference knows, one spelling per person (a roster's,
    else PLAYERLIST's, else basketball-reference's): so "Jokic" is one player,
    not two spellings of him, when a last name is looked up."""
    from modules.move_ledger import _fold
    seen, out = set(), []
    for src in (ref.rostered, list(ref.playerlist), list(ref.this_season), list(ref.last_season)):
        for n in src:
            k = _fold(n)
            if k and k not in seen:
                seen.add(k)
                out.append(str(n))
    return out


def resolve_player(name: str, reference) -> str:
    """The NBA player `name` means: a full name through the reference
    (PlayerIndex: accents, suffixes, initials), else a unique last name.
    Ambiguous refuses listing the candidates; unknown refuses with the nearest
    names (move_ledger.resolve_name, the ledger's resolver)."""
    from modules import move_ledger as ml
    hit = reference.resolve(name)
    if hit is not None:
        return _names_by_person_pick(reference, hit)
    try:
        return ml.resolve_name(name, _names_by_person(reference), "(an NBA player)")
    except ml.NameAmbiguous as e:
        raise ie.EntryRefused(str(e)) from None
    except ml.NameUnknown:
        raise ie.EntryRefused(reference.unknown_message(name)) from None


def _names_by_person_pick(reference, hit: str) -> str:
    """The spelling resolve_player stores for a full-name hit: the roster's,
    else the reference's own."""
    for n in reference.rostered:
        if PlayerIndex({hit: True}).get(n) is not None:
            return str(n)
    return str(hit)


def resolve_entry(blob: dict, name: str) -> tuple:
    """(index in players, the entry's own name) for the entry `name` means,
    among the file's entries: a full name, else a unique last name. No entry
    refuses; ambiguous refuses listing the entries."""
    from modules import move_ledger as ml
    players = list(blob.get("players") or [])
    names = [str(e.get("player_name")) for e in players]
    try:
        hit = ml.resolve_name(name, names, "(among the injury entries)")
    except ml.NameAmbiguous as e:
        raise ie.EntryRefused(str(e)) from None
    except ml.NameUnknown:
        raise ie.EntryRefused(f"{name!r} has no injury entry (entries: "
                              f"{', '.join(sorted(names)) or 'none'})") from None
    return names.index(hit), hit


def _stamp(entry: dict, now: datetime) -> dict:
    out = dict(entry)
    out["updated_at"] = now.isoformat(timespec="seconds")
    return out


def prepare_add(base: Path, name: str, out: str, back: str = None, season: bool = False,
                team: str = None, notes: str = None, return_notes: str = None,
                replace: bool = False, today: date = None, reference=None,
                now: datetime = None) -> tuple:
    """(new file blob, the entry, lines to show). Raises EntryRefused with what
    to do. Writes nothing. The entry carries updated_at (now, the league clock)."""
    now = now or league_now()
    today = today or now.date()
    ref = reference or nr.Reference(base)
    name = resolve_player(name, ref)
    schedule = _read(base, SCHEDULE)
    games = _nba_games(base)
    out_d = _day(out, "--out")
    back_d = _day(back, "--back") if back else None
    if season and back_d is not None:
        raise ie.EntryRefused("give --back or --season, not both")
    if not season and back_d is None:
        raise ie.EntryRefused("give --back DATE, or --season for the rest of the season")
    ie.check_dates(out_d, back_d, schedule, today)

    found, source = ref.team_for(name)
    shown = []
    if team:
        team = team.upper()
        if team not in games:
            raise ie.EntryRefused(f"--team {team!r} is not a team in the NBA schedule "
                                  f"({', '.join(sorted(games))})")
        if found and found != team:
            shown.append(f"NOTE: --team {team}, but {source} says {found}")
        source = "--team"
    elif found:
        team = found
    else:
        raise ie.EntryRefused(f"cannot determine {name}'s NBA team from PLAYERLIST, ROSTERS.json "
                              "or the reference: pass --team (a code from the NBA schedule)")

    blob = _read(base, OVERRIDES)
    players = list(blob.get("players") or [])
    names = PlayerIndex({str(e.get("player_name")): i for i, e in enumerate(players)})
    hit = names.canonical(name)
    if hit is not None and not replace:
        raise ie.EntryRefused(
            f"{hit} already has an injury entry: change it with "
            f"'Injury: {hit} back MM/DD' or 'Injury: {hit} notes <text>' (overrides.py set-return / "
            f"set-notes), or remove it first ('Injury remove: {hit}'); on the desk, --replace "
            "overwrites it")
    ie.check_out_day(team, out_d, schedule, games, today)
    entry, said = ie.compute(name, team, out_d, back_d, season, schedule, games, notes,
                             return_notes)
    entry = _stamp(ie.ordered(entry), now)
    if hit is not None:
        players[dict.__getitem__(names, hit)] = entry
    else:
        players.append(entry)
    new = dict(blob)
    new["players"] = players
    new["last_updated"] = today.isoformat()
    shown += [f"team: {team} ({source})"] + said
    if hit is not None:
        shown.append(f"REPLACES the entry for {hit}")
    return new, entry, shown


# =============================================================================
# a change: the file and its history row, written together (task 26)
# =============================================================================

def change_row(blob: dict, new: dict, action: str, player: str, before, after, *, now: datetime,
               by: str, issue=None) -> dict:
    return oh.make_row(at=now, action=action, player=player, before=before, after=after,
                       last_updated_before=blob.get("last_updated"),
                       last_updated_after=new.get("last_updated"), by=by, issue=issue)


def write_change(base: Path, new: dict, row: dict, also=()) -> None:
    """Write the file, then append its history row (also: the rows of what else the same entry changed, a minutes
    limit's). The ONLY writer of config/INJURY_OVERRIDES.json (tests/test_phone_entries.py pins it). IS1: then the
    injury ledger takes the change (SOFT: the nightly's own sync makes up one that fails)."""
    atomic_write_json(base / OVERRIDES, new)
    for r in (row, *also):
        oh.append(base, r)
    try:
        from modules import injury_ledger
        injury_ledger.sync(base, datetime.fromisoformat(row["at"]))
    except Exception as e:                               # noqa: BLE001 -- the entry is saved
        print(f"  note: the injury ledger wasn't updated ({type(e).__name__}); the next nightly does it.")


def add_change(base: Path, name: str, *, back: date = None, season: bool = False, notes: str = None,
               now: datetime = None, out_day: date = None, by: str, issue=None,
               reference=None) -> dict:
    """A new entry, out from the day it is made (decision 13a, the league
    clock: out_day, default today). Returns {"action", "player", "before",
    "after", "new", "row", "shown"}; writes nothing (apply() writes)."""
    now = now or league_now()
    blob = _read(base, OVERRIDES)
    new, entry, shown = prepare_add(base, name, (out_day or now.date()).isoformat(),
                                    back.isoformat() if back else None, season, None, notes, None,
                                    False, now.date(), reference, now)
    row = change_row(blob, new, "add", entry["player_name"], None, entry, now=now, by=by, issue=issue)
    return {"action": "add", "player": entry["player_name"], "before": None, "after": entry,
            "new": new, "row": row, "shown": shown}


def _return_notes(text, old: date, new: date):
    """return_notes with the old return date moved to the new one, in the
    same style (MM/DD, M/D, YYYY-MM-DD or MM-DD). Text naming no date is kept
    as it is: it says nothing the new date contradicts."""
    if not text or old is None:
        return text
    styles = (lambda d: d.isoformat(), lambda d: f"{d.month:02d}/{d.day:02d}",
              lambda d: f"{d.month}/{d.day}", lambda d: f"{d.month:02d}-{d.day:02d}")
    import re
    for st in styles:
        pat = r"(?<![0-9/-])" + re.escape(st(old)) + r"(?![0-9/])"
        if re.search(pat, text):
            return re.sub(pat, st(new), text)
    return text


def set_return_change(base: Path, name: str, back: date, *, now: datetime = None, by: str,
                      issue=None, reference=None) -> dict:
    """Only the return date and its derived fields change (set-return)."""
    from modules.absence import parse_return_date
    now = now or league_now()
    today = now.date()
    blob = _read(base, OVERRIDES)
    i, hit = resolve_entry(blob, name)
    old = dict(blob["players"][i])
    schedule = _read(base, SCHEDULE)
    games = _nba_games(base)
    weeks = [int(w) for w in old.get("out_weeks") or []]
    first = min(weeks) if weeks else old.get("return_week")
    if first is None:
        raise ie.EntryRefused(f"{hit}'s entry has neither out_weeks nor a return_week: its out date "
                              "cannot be kept. Remove it and add it again")
    out_d, _ = ie.week_bounds(schedule, int(first))
    ie.check_dates(out_d, back, schedule, today)
    team = old.get("nba_team")
    if not team:
        ref = reference or nr.Reference(base)
        team, _src = ref.team_for(hit)
        if not team:
            raise ie.EntryRefused(f"{hit}'s entry has no nba_team and the reference has none: "
                                  "edit it on the desk (overrides.py add --replace --team)")
    fresh, said = ie.compute(hit, team, out_d, back, False, schedule, games)
    new_entry = dict(old)
    for k in ("out_weeks", "return_week", "return_games", "total_week_games", "return_date"):
        new_entry[k] = fresh[k]
    if "return_notes" in old:
        new_entry["return_notes"] = _return_notes(old.get("return_notes"),
                                                  parse_return_date(old.get("return_date"), hit), back)
    new_entry = _stamp(ie.ordered(new_entry), now)
    players = list(blob["players"])
    players[i] = new_entry
    new = dict(blob, players=players, last_updated=today.isoformat())
    row = change_row(blob, new, "set-return", hit, old, new_entry, now=now, by=by, issue=issue)
    return {"action": "set-return", "player": hit, "before": old, "after": new_entry, "new": new,
            "row": row, "shown": said}


def set_notes_change(base: Path, name: str, notes: str, *, now: datetime = None, by: str,
                     issue=None) -> dict:
    """Only notes change (set-notes)."""
    now = now or league_now()
    if not str(notes or "").strip():
        raise ie.EntryRefused("set-notes needs the notes text")
    blob = _read(base, OVERRIDES)
    i, hit = resolve_entry(blob, name)
    old = dict(blob["players"][i])
    new_entry = _stamp(ie.ordered(dict(old, notes=str(notes).strip())), now)
    players = list(blob["players"])
    players[i] = new_entry
    new = dict(blob, players=players, last_updated=now.date().isoformat())
    row = change_row(blob, new, "set-notes", hit, old, new_entry, now=now, by=by, issue=issue)
    return {"action": "set-notes", "player": hit, "before": old, "after": new_entry, "new": new,
            "row": row, "shown": []}


def remove_change(base: Path, name: str, *, now: datetime = None, by: str, issue=None) -> dict:
    """The entry goes (remove). A name with no entry refuses. IA1: a name with
    no injury entry but a plays entry removes the plays entry; one with both
    refuses, naming the two forms."""
    now = now or league_now()
    blob = _read(base, OVERRIDES)
    try:
        i, hit = resolve_entry(blob, name)
    except ie.EntryRefused:
        if not blob.get("plays"):
            raise
        try:
            resolve_plays_entry(blob, name)
        except ie.EntryRefused:
            raise ie.EntryRefused(f"{name!r} has no injury entry or plays entry") from None
        return remove_plays_change(base, name, now=now, by=by, issue=issue)
    try:
        _j, phit = resolve_plays_entry(blob, name) if blob.get("plays") else (None, None)
    except ie.EntryRefused:
        phit = None
    if phit is not None:
        raise ie.EntryRefused(f"{hit} has an injury entry and a plays entry: `Injury remove: {hit}` "
                              f"is ambiguous. Remove the plays entry with `Injury remove: {hit} plays`, "
                              f"then the injury entry with `Injury remove: {hit}`.")
    old = dict(blob["players"][i])
    players = [e for j, e in enumerate(blob["players"]) if j != i]
    new = dict(blob, players=players, last_updated=now.date().isoformat())
    row = change_row(blob, new, "remove", hit, old, None, now=now, by=by, issue=issue)
    return {"action": "remove", "player": hit, "before": old, "after": None, "new": new, "row": row,
            "shown": []}


# =============================================================================
# IA1: "plays" entries (Nick, 11-28) -- the override the other way
# =============================================================================
#
#     python scripts/overrides.py plays "Kyrie Irving" --from 2026-11-30
#     python scripts/overrides.py remove-plays "Kyrie Irving"
#
# A plays entry turns Yahoo's Q/D/O tag off from its date (modules/absence.py
# DECIDED GAMES). Stored in config/INJURY_OVERRIDES.json's "plays" list:
#     {"player_name", "nba_team", "plays_from", "tag_at_entry", "set_at", "set_by"}
# tag_at_entry is his Yahoo tag in the latest tag record when it is set: the
# entry expires when Yahoo's tag is no longer that one. Refused: a date in the
# past or outside the season; a player with no Q, D or O tag (nothing to turn
# off) or tagged OFS; a player whose injury entry keeps him out on that date
# (change or remove that first). A second plays entry for him replaces the first.

PLAYS_KEYS = ("player_name", "nba_team", "plays_from", "tag_at_entry", "set_at", "set_by")


def latest_tag(base: Path, name: str):
    """(his tag in the latest tag record -- rostered first, then the free
    agents' -- or None, that record's run id)."""
    from modules import tag_records
    row = tag_records.latest(base)
    t = row["tags"]
    for scope in ("rostered", "free_agents"):
        idx = PlayerIndex(dict(t.get(scope) or {}))
        hit = idx.get(name)
        if hit is not None:
            return str(hit), row["run_id"]
    return None, row["run_id"]


def resolve_plays_entry(blob: dict, name: str) -> tuple:
    """(index in plays, the entry's own name), as resolve_entry for "plays"."""
    from modules import move_ledger as ml
    plays = list(blob.get("plays") or [])
    names = [str(e.get("player_name")) for e in plays]
    try:
        hit = ml.resolve_name(name, names, "(among the plays entries)")
    except ml.NameAmbiguous as e:
        raise ie.EntryRefused(str(e)) from None
    except ml.NameUnknown:
        raise ie.EntryRefused(f"{name!r} has no plays entry (plays entries: "
                              f"{', '.join(sorted(names)) or 'none'})") from None
    return names.index(hit), hit


def plays_change(base: Path, name: str, plays_from: date, *, now: datetime = None, by: str,
                 issue=None, reference=None, tag_at_entry: str = None) -> dict:
    """A plays entry: "<player> plays from <date>". Returns the change
    (apply() writes). tag_at_entry: his tag now (default: the latest tag
    record's)."""
    from modules import absence
    from modules.hub_state import override_out_on
    now = now or league_now()
    today = now.date()
    ref = reference or nr.Reference(base)
    name = resolve_player(name, ref)
    schedule = _read(base, SCHEDULE)
    weeks = ie.fantasy_weeks(schedule)
    first, last = weeks[0][1], weeks[-1][2]
    if not (first <= plays_from <= last):
        raise ie.EntryRefused(f"plays from {plays_from} is outside the 2026-27 fantasy season "
                              f"({first} to {last}).")
    if plays_from < today:
        raise ie.EntryRefused(f"plays from {plays_from} is in the past (today is {today}, league clock).")
    if tag_at_entry is None:
        tag_at_entry, run = latest_tag(base, name)
        if tag_at_entry is None:
            raise ie.EntryRefused(f"{name} has no Yahoo tag in the latest tag record ({run}): a plays "
                                  "entry turns his tag off, so it needs to know which tag. Is he in "
                                  "PLAYERLIST? The next run records it.")
    tag = absence.normalised_tag(tag_at_entry)
    if absence.season_out(tag_at_entry):
        raise ie.EntryRefused(f"{name} is tagged {tag} (out for season) in Yahoo: a plays entry can't "
                              "turn that off. If he is back, Yahoo will clear it.")
    if absence.chain_tag(tag_at_entry) is None:
        raise ie.EntryRefused(f"{name} has no Q, D or O tag in Yahoo (he shows {tag}): there is "
                              "nothing for a plays entry to turn off.")
    blob = _read(base, OVERRIDES)
    inj = PlayerIndex({str(e.get("player_name")): e for e in blob.get("players") or []}).get(name)
    if inj is not None:
        w = ie.week_of(schedule, plays_from)
        start, _end = ie.week_bounds(schedule, w)
        if override_out_on(inj, plays_from, w, start) or (
                not inj.get("return_week") and not inj.get("return_date")):
            raise ie.EntryRefused(
                f"{name}'s injury entry keeps him out on {plays_from} (an out entry comes first): "
                f"move his return (`Injury: {name} back MM/DD`) or remove it "
                f"(`Injury remove: {name}`) first.")
    team, _source = ref.team_for(name)
    entry = {"player_name": name, "nba_team": team, "plays_from": plays_from.isoformat(),
             "tag_at_entry": tag, "set_at": now.isoformat(timespec="seconds"), "set_by": str(by)}
    plays = list(blob.get("plays") or [])
    idx = PlayerIndex({str(e.get("player_name")): i for i, e in enumerate(plays)})
    hit = idx.canonical(name)
    before = None
    shown = [f"Yahoo shows {tag} now; from {plays_from:%a %m-%d} that tag does not apply (the "
             f"baseline rate only). It expires when Yahoo's tag changes, when the NBA report lists "
             f"him Out, or {absence.plays_expiry_days()} days after {plays_from:%m-%d}."]
    if hit is not None:
        before = plays[dict.__getitem__(idx, hit)]
        plays[dict.__getitem__(idx, hit)] = entry
        shown.append(f"REPLACES his plays entry from {before.get('plays_from')}")
    else:
        plays.append(entry)
    new = dict(blob, plays=plays, last_updated=today.isoformat())
    row = change_row(blob, new, "plays", name, before, entry, now=now, by=by, issue=issue)
    return {"action": "plays", "player": name, "before": before, "after": entry, "new": new,
            "row": row, "shown": shown}


def remove_plays_change(base: Path, name: str, *, now: datetime = None, by: str, issue=None,
                        why: str = None) -> dict:
    """His plays entry goes (by Nick, or expired: `why`)."""
    now = now or league_now()
    blob = _read(base, OVERRIDES)
    i, hit = resolve_plays_entry(blob, name)
    old = dict(blob["plays"][i])
    plays = [e for j, e in enumerate(blob["plays"]) if j != i]
    new = dict(blob, plays=plays, last_updated=now.date().isoformat())
    row = change_row(blob, new, "plays-remove", hit, old, None, now=now, by=by, issue=issue)
    return {"action": "plays-remove", "player": hit, "before": old, "after": None, "new": new,
            "row": row, "shown": [why] if why else []}


# =============================================================================
# IA2: rest entries (Nick, 11-28) -- "he rests on back-to-backs" / "about 1 in N"
# =============================================================================
#
#     python scripts/overrides.py rest "Kyrie Irving" --b2b [--review 2026-12-31]
#     python scripts/overrides.py rest "Kyrie Irving" --one-in 4
#     python scripts/overrides.py remove-rest "Kyrie Irving"
#
# Stored in config/INJURY_OVERRIDES.json's "rest" list:
#     {"player_name", "nba_team", "kind": "b2b" | "one_in" | "b2b_one_in" (IJ2), ("n": N), "review_on",
#      "set_at", "set_by"}
# review_on: the date given, else absence_rest_entry.review_after_days after
# today (the league clock). Refused: a player who matches no NBA player; one
# Yahoo tags OFS in the latest tag record (the season is over for him); a review
# date in the past or outside the season; N not a whole number >= 2. A second
# rest entry for him replaces the first, and says so.

# IS1: "term" ("permanent" | "temporary"; absent: the GM asks once) and "since" (the day this pattern began: a new review
# date or term keeps it; a new shape starts it again).

REST_KEYS = ("player_name", "nba_team", "kind", "n", "term", "review_on", "since", "set_at", "set_by")
REST_TERMS = ("permanent", "temporary")


def resolve_rest_entry(blob: dict, name: str) -> tuple:
    """(index in rest, the entry's own name), as resolve_entry for "rest"."""
    from modules import move_ledger as ml
    rest = list(blob.get("rest") or [])
    names = [str(e.get("player_name")) for e in rest]
    try:
        hit = ml.resolve_name(name, names, "(among the rest entries)")
    except ml.NameAmbiguous as e:
        raise ie.EntryRefused(str(e)) from None
    except ml.NameUnknown:
        raise ie.EntryRefused(f"{name!r} has no rest entry (rest entries: "
                              f"{', '.join(sorted(names)) or 'none'})") from None
    return names.index(hit), hit


def rest_change(base: Path, name: str, spec: dict, *, review_on: date = None, now: datetime = None,
                by: str, issue=None, reference=None, tag_now: str = None, term: str = None) -> dict:
    """A rest entry: "<player> b2b", "<player> 1 in N" or (IJ2) "<player> b2b 1 in N", reviewed on
    `review_on` (default: absence_rest_entry.review_after_days from today).
    Returns the change (apply() writes). tag_now: his Yahoo tag (default: the
    latest tag record's; unknown is allowed -- only OFS refuses)."""
    from datetime import timedelta
    from modules import absence
    now = now or league_now()
    today = now.date()
    try:
        shape = absence.rest_spec(spec)
    except ValueError as e:
        raise ie.EntryRefused(f"{e}. A rest entry is `Rest: <player> b2b`, `Rest: <player> 1 in N` or "
                              "`Rest: <player> b2b 1 in N` (N 2 or more).") from None
    ref = reference or nr.Reference(base)
    name = resolve_player(name, ref)
    schedule = _read(base, SCHEDULE)
    weeks = ie.fantasy_weeks(schedule)
    first, last = weeks[0][1], weeks[-1][2]
    days = absence.rest_config()["review_after_days"]
    if review_on is None:
        review_on = today + timedelta(days=days)
        how = f"the default, {days} days from today"
    else:
        how = "as given"
        if review_on <= today:
            raise ie.EntryRefused(f"review {review_on} is not after today ({today}, league clock): "
                                  "a review date is a day to come.")
    if not (first <= review_on <= last):
        raise ie.EntryRefused(f"review {review_on} is outside the 2026-27 fantasy season ({first} to {last})"
                              + (": give one inside it (` review MM/DD`)" if how != "as given" else "."))
    if tag_now is None:
        tag_now, _run = latest_tag(base, name)
    if tag_now is not None and absence.season_out(tag_now):
        raise ie.EntryRefused(f"{name} is tagged {absence.normalised_tag(tag_now)} (out for season) in "
                              "Yahoo: there is no game for a rest entry to decide.")
    team, _source = ref.team_for(name)
    entry = {"player_name": name, "nba_team": team, "kind": shape["kind"]}
    if "n" in shape:
        entry["n"] = shape["n"]
    if term is not None and term not in REST_TERMS:
        raise ie.EntryRefused(f"a rest entry is permanent or temporary, not {term!r}")
    blob = _read(base, OVERRIDES)
    rest = list(blob.get("rest") or [])
    idx = PlayerIndex({str(e.get("player_name")): i for i, e in enumerate(rest)})
    hit = idx.canonical(name)
    before = None
    was = rest[dict.__getitem__(idx, hit)] if hit is not None else {}
    same = {k: was[k] for k in ("kind", "n") if k in was} == shape
    term = term or (was.get("term") if same else None)   # IS1: the same pattern keeps its term and its first day
    if term:
        entry["term"] = term
    entry["review_on"] = review_on.isoformat()
    if same and rest_since(was) != today:
        entry["since"] = rest_since(was).isoformat()
    entry.update(set_at=now.isoformat(timespec="seconds"), set_by=str(by))
    what = ("he sits the second night of every back-to-back his team plays" if shape["kind"] == "b2b"
            else f"each back-to-back's second night he sits with probability 1 in {shape['n']}, and no other game"
            if shape["kind"] == "b2b_one_in" else f"each game he sits with probability 1 in {shape['n']}")
    shown = [f"Commissioner's call: {absence.rest_text(shape)} -- {what}, on the games nothing else "
             f"decides (an out entry, the NBA report and Yahoo's Q/D/O come first).",
             f"Review on {review_on:%a %m-%d} ({how}): it keeps applying, and the nightly asks you to "
             "keep, change or remove it."]
    if hit is not None:
        before = rest[dict.__getitem__(idx, hit)]
        rest[dict.__getitem__(idx, hit)] = entry
        old = absence.rest_text({k: before[k] for k in ("kind", "n") if k in before})
        shown.append(f"REPLACES his rest entry ({old}, review {before.get('review_on')})")
    else:
        rest.append(entry)
    new = dict(blob, rest=rest, last_updated=today.isoformat())
    # HF1: a rest entry replaces his "no entry" (the answer changed)
    nope = list(blob.get("rest_no_entry") or [])
    keep = [e for e in nope if PlayerIndex({str(e.get("player_name")): True}).get(name) is None]
    if len(keep) != len(nope):
        new["rest_no_entry"] = keep
        shown.append(f"REPLACES his \"no entry\" ({next(e for e in nope if e not in keep).get('on')})")
    row = change_row(blob, new, "rest", name, before, entry, now=now, by=by, issue=issue)
    return {"action": "rest", "player": name, "before": before, "after": entry, "new": new,
            "row": row, "shown": shown}


def rest_term_change(base: Path, name: str, term: str, *, now: datetime = None, by: str, issue=None) -> dict:
    """IS1: whether his rest entry's pattern lasts (REST_TERMS). Its shape, its review date and everything a price reads
    stay as they are. Recorded as a "rest" change (the history's one action for a rest entry)."""
    now = now or league_now()
    if term not in REST_TERMS:
        raise ie.EntryRefused(f"a rest entry is permanent or temporary, not {term!r}")
    blob = _read(base, OVERRIDES)
    i, hit = resolve_rest_entry(blob, name)
    old = dict(blob["rest"][i])
    entry = {**old, "term": term, "since": rest_since(old).isoformat(), "set_at": now.isoformat(timespec="seconds"),
             "set_by": str(by)}
    entry = {k: entry[k] for k in REST_KEYS if k in entry}
    rest = [entry if j == i else e for j, e in enumerate(blob["rest"])]
    new = dict(blob, rest=rest, last_updated=now.date().isoformat())
    row = change_row(blob, new, "rest", hit, old, entry, now=now, by=by, issue=issue)
    said = ("a standing pattern: nothing re-checks it but the box scores" if term == "permanent"
            else "the nightly checks the news for when he plays both nights again")
    return {"action": "rest", "player": hit, "before": old, "after": entry, "new": new, "row": row,
            "shown": [f"{term}: {said}. No price changes."], "facts_only": True}


NO_ENTRY_KEYS = ("player_name", "on", "set_at", "set_by")


def rest_no_entry_change(base: Path, name: str, *, now: datetime = None, by: str, issue=None,
                         reference=None) -> dict:
    """HF1: "Rest: <player> no entry" -- Nick looked at the rest flag and wants
    no rest entry. Stored in "rest_no_entry" (one per player; a new one
    replaces the old). Refused for a player with a rest entry (that is an
    answer already: `Rest remove:` stops it) or who matches no NBA player.
    Returns the change (apply() writes)."""
    from modules import absence
    now = now or league_now()
    today = now.date()
    ref = reference or nr.Reference(base)
    name = resolve_player(name, ref)
    blob = _read(base, OVERRIDES)
    has = next((e for e in blob.get("rest") or []
                if PlayerIndex({str(e.get("player_name")): True}).get(name) is not None), None)
    if has is not None:
        shape = absence.rest_text({k: has[k] for k in ("kind", "n") if k in has})
        raise ie.EntryRefused(f"{name} has a rest entry ({shape}), so there is no flag to answer. To stop "
                              f"the entry: `Rest remove: {name}`.")
    entry = {"player_name": name, "on": today.isoformat(), "set_at": now.isoformat(timespec="seconds"),
             "set_by": str(by)}
    nope = list(blob.get("rest_no_entry") or [])
    idx = PlayerIndex({str(e.get("player_name")): i for i, e in enumerate(nope)})
    hit = idx.canonical(name)
    shown = [f"No rest entry for {name}: his rest flag closes, and stays closed until he sits another "
             f"back-to-back second night (after playing the first) from {today:%a %m-%d} on. "
             "Nothing is priced differently."]
    before = None
    if hit is not None:
        before = nope[dict.__getitem__(idx, hit)]
        nope[dict.__getitem__(idx, hit)] = entry
        shown.append(f"REPLACES his \"no entry\" of {before.get('on')}")
    else:
        nope.append(entry)
    new = dict(blob, rest_no_entry=nope, last_updated=today.isoformat())
    row = change_row(blob, new, "rest-no-entry", name, before, entry, now=now, by=by, issue=issue)
    return {"action": "rest-no-entry", "player": name, "before": before, "after": entry, "new": new,
            "row": row, "shown": shown}


def remove_rest_change(base: Path, name: str, *, now: datetime = None, by: str, issue=None) -> dict:
    """His rest entry goes."""
    now = now or league_now()
    blob = _read(base, OVERRIDES)
    i, hit = resolve_rest_entry(blob, name)
    old = dict(blob["rest"][i])
    rest = [e for j, e in enumerate(blob["rest"]) if j != i]
    new = dict(blob, rest=rest, last_updated=now.date().isoformat())
    row = change_row(blob, new, "rest-remove", hit, old, None, now=now, by=by, issue=issue)
    return {"action": "rest-remove", "player": hit, "before": old, "after": None, "new": new,
            "row": row, "shown": []}


# =============================================================================
# IS1: minutes limits (modules/minutes_limits)
# =============================================================================

def resolve_minutes_entry(blob: dict, name: str) -> tuple:
    """(index in minutes, the entry's own name), as resolve_entry for "minutes"."""
    from modules import move_ledger as ml
    names = [str(e.get("player_name")) for e in blob.get("minutes") or []]
    try:
        hit = ml.resolve_name(name, names, "(among the minutes limits)")
    except ml.NameAmbiguous as e:
        raise ie.EntryRefused(str(e)) from None
    except ml.NameUnknown:
        raise ie.EntryRefused(f"{name!r} has no minutes limit (limits: {', '.join(sorted(names)) or 'none'})") from None
    return names.index(hit), hit


def minutes_change(base: Path, name: str, limit, *, games: int = None, until: date = None, start: date = None,
                   now: datetime = None, by: str, issue=None, reference=None, blob: dict = None,
                   returned: bool = False) -> dict:
    """A minutes limit: "<player> 17 for 3 games" (limit None: no number). start: the first game it covers, else his
    injury entry's return date when that is still to come, else today; returned: his entry is being removed, so the
    first game he played after it counts. blob: the file as another part of the same entry leaves it. Returns the
    change (apply() writes)."""
    from modules import injury_ledger as il, minutes_limits as mins
    from modules.absence import parse_return_date
    now = now or league_now()
    today = now.date()
    c = mins.config()
    if games is not None and until is not None:
        raise ie.EntryRefused("a minutes limit lasts a number of games or until a day, not both")
    if limit is not None and not 1 <= int(limit) <= mins.MAX_LIMIT:
        raise ie.EntryRefused(f"a minutes limit is 1 to {mins.MAX_LIMIT} minutes, not {limit}")
    ref = reference or nr.Reference(base)
    name = resolve_player(name, ref)
    blob = _read(base, OVERRIDES) if blob is None else blob
    file = _read(base, OVERRIDES)
    inj = PlayerIndex({str(e.get("player_name")): e for e in blob.get("players") or []}).get(name)
    if inj is not None and not inj.get("return_date"):
        raise ie.EntryRefused(f"{name}'s injury entry has no return date, so there is no game for a limit to start on")
    rd = parse_return_date((inj or {}).get("return_date"), name)
    old = PlayerIndex({str(e.get("player_name")): e for e in blob.get("minutes") or []}).get(name)
    if start is None and returned:
        start = il.back_day(base, name, today)
    start = start or (rd if rd is not None and rd > today else today)
    if until is None and games is None:
        games = c["default_games"]
    if until is not None and until < max(start, today):
        raise ie.EntryRefused(f"until {until} is before the first game the limit covers ({max(start, today)})")
    if old is not None and old.get("usual"):             # his minutes before he was hurt: fixed at the first entry
        usual, basis = old["usual"], old.get("usual_from")
    else:
        usual, basis = mins.usual_minutes(base, name, start, c["window_games"])
    team, _source = ref.team_for(name)
    entry = {"player_name": name, "nba_team": team, "limit": None if limit is None else int(limit),
             "from": start.isoformat(), "games": games, "until": until.isoformat() if until else None, "usual": usual,
             "usual_from": basis, "set_at": now.isoformat(timespec="seconds"), "set_by": str(by)}
    rows = [e for e in blob.get("minutes") or [] if e is not old]
    new = dict(blob, minutes=[*rows, entry], last_updated=today.isoformat())
    how = f"{games} game{'' if games == 1 else 's'} from {start:%a %m-%d}" if games else f"{start:%a %m-%d} to {until:%a %m-%d}"
    shown = [f"{mins.text(entry['limit'])}, {how}; his usual minutes: "
             + (f"{usual:g} ({basis})" if usual else f"unknown ({basis})") + ".",
             "His projection for those games is scaled." if c["apply"] == "on"
             else "Recorded and shown; no projection is scaled (minutes_limits.apply is off)."]
    if old is not None:
        shown.append(f"REPLACES his {mins.text(old.get('limit'))} of {old.get('from')}")
    row = change_row(file, new, "minutes", name, old, entry, now=now, by=by, issue=issue)
    return {"action": "minutes", "player": name, "before": old, "after": entry, "new": new, "row": row, "shown": shown,
            "facts_only": c["apply"] != "on"}


def remove_minutes_change(base: Path, name: str, *, now: datetime = None, by: str, issue=None, blob: dict = None) -> dict:
    """His minutes limit goes."""
    from modules import minutes_limits as mins
    now = now or league_now()
    file = _read(base, OVERRIDES)
    blob = file if blob is None else blob
    i, hit = resolve_minutes_entry(blob, name)
    old = dict(blob["minutes"][i])
    new = dict(blob, minutes=[e for j, e in enumerate(blob["minutes"]) if j != i], last_updated=now.date().isoformat())
    row = change_row(file, new, "minutes-remove", hit, old, None, now=now, by=by, issue=issue)
    return {"action": "minutes-remove", "player": hit, "before": old, "after": None, "new": new, "row": row,
            "shown": [], "facts_only": mins.config()["apply"] != "on"}


def with_limit(base: Path, change: dict, limit: dict, *, until: date = None, now: datetime, by: str, issue=None,
               reference=None) -> dict:
    """An injury change and the minutes limit the same entry gives ("Injury remove: X, minutes 17 for 3 games"): one
    write, two history rows."""
    m = minutes_change(base, change["player"], limit["limit"], games=limit["games"], until=until, now=now, by=by,
                       issue=issue, reference=reference, blob=change["new"], returned=change["action"] == "remove")
    return {**change, "new": m["new"], "also": [*change.get("also", ()), m["row"]], "limit": m["after"],
            "shown": [*change["shown"], *m["shown"]]}


def without_limit(base: Path, change: dict, *, now: datetime, by: str, issue=None) -> dict:
    """A new injury entry for a player with a minutes limit: the limit was the last comeback's, so it goes."""
    old = PlayerIndex({str(e.get("player_name")): e for e in change["new"].get("minutes") or []}).get(change["player"])
    if old is None:
        return change
    m = remove_minutes_change(base, old["player_name"], now=now, by=by, issue=issue, blob=change["new"])
    return {**change, "new": m["new"], "also": [*change.get("also", ()), m["row"]],
            "shown": [*change["shown"], "His minutes limit from before it is dropped."]}


def apply(base: Path, change: dict) -> dict:
    """Write a prepared change (the file, then its history row, and any other part's)."""
    write_change(base, change["new"], change["row"], change.get("also", ()))
    return change


def cmd_add(a, base: Path, today: date = None, ask=input, now: datetime = None) -> int:
    now = now or league_now()
    try:
        before_blob = _read(base, OVERRIDES)
        new, entry, shown = prepare_add(base, a.name, a.out, a.back, a.season, a.team, a.notes,
                                        a.return_notes, a.replace, today, now=now)
    except (ie.EntryRefused, nr.ReferenceMissing) as e:
        print(f"REFUSED: {e}")
        return 2
    prior = next((e for e in before_blob.get("players") or []
                  if PlayerIndex({str(e.get("player_name")): True}).get(entry["player_name"]) is not None),
                 None)
    row = change_row(before_blob, new, "add" if prior is None else "replace", entry["player_name"],
                     prior, entry, now=now, by="overrides.py (desk)")
    print("The entry to write to config/INJURY_OVERRIDES.json:\n")
    print(json.dumps(entry, indent=2))
    for line in shown:
        print(f"  {line}")
    if not a.yes:
        try:
            answer = ask("\nWrite it? [y/N] ")
        except EOFError:
            answer = ""
        if str(answer).strip().lower() not in ("y", "yes"):
            print("Not written.")
            return 2
    write_change(base, new, row)
    print(f"Written ({len(new['players'])} entries, last_updated {new['last_updated']}); "
          f"history: {oh.HISTORY_FILE.as_posix()}.")
    return 0


def cmd_edit(a, base: Path, ask=input, now: datetime = None) -> int:
    """set-return / set-notes / remove from the desk."""
    now = now or league_now()
    try:
        if a.cmd == "set-return":
            ch = set_return_change(base, a.name, _day(a.back, "--back"), now=now, by="overrides.py (desk)")
        elif a.cmd == "set-notes":
            ch = set_notes_change(base, a.name, a.notes, now=now, by="overrides.py (desk)")
        elif a.cmd == "plays":
            ch = plays_change(base, a.name, _day(a.plays_from, "--from"), now=now, by="overrides.py (desk)")
        elif a.cmd == "remove-plays":
            ch = remove_plays_change(base, a.name, now=now, by="overrides.py (desk)")
        elif a.cmd == "rest":
            if [bool(a.b2b), a.one_in is not None, a.b2b_one_in is not None].count(True) != 1:
                raise ie.EntryRefused("give one of --b2b and --one-in N (or --b2b-one-in N)")
            spec = ({"kind": "b2b"} if a.b2b else {"kind": "one_in", "n": a.one_in} if a.one_in is not None
                    else {"kind": "b2b_one_in", "n": a.b2b_one_in})
            ch = rest_change(base, a.name, spec, review_on=_day(a.review, "--review") if a.review else None,
                             now=now, by="overrides.py (desk)", term=a.term)
        elif a.cmd == "rest-term":                      # IS1
            ch = rest_term_change(base, a.name, a.term, now=now, by="overrides.py (desk)")
        elif a.cmd == "minutes":
            ch = minutes_change(base, a.name, a.limit, games=a.games, until=_day(a.until, "--until") if a.until else None,
                                now=now, by="overrides.py (desk)")
        elif a.cmd == "remove-minutes":
            ch = remove_minutes_change(base, a.name, now=now, by="overrides.py (desk)")
        elif a.cmd == "remove-rest":
            ch = remove_rest_change(base, a.name, now=now, by="overrides.py (desk)")
        elif a.cmd == "no-entry":                       # HF1
            ch = rest_no_entry_change(base, a.name, now=now, by="overrides.py (desk)")
        else:
            ch = remove_change(base, a.name, now=now, by="overrides.py (desk)")
    except (ie.EntryRefused, nr.ReferenceMissing) as e:
        print(f"REFUSED: {e}")
        return 2
    print(f"{ch['action']} {ch['player']}\n\nbefore:\n{json.dumps(ch['before'], indent=2)}\n\n"
          f"after:\n{json.dumps(ch['after'], indent=2)}")
    for line in ch["shown"]:
        print(f"  {line}")
    if not a.yes:
        try:
            answer = ask("\nWrite it? [y/N] ")
        except EOFError:
            answer = ""
        if str(answer).strip().lower() not in ("y", "yes"):
            print("Not written.")
            return 2
    apply(base, ch)
    print(f"Written ({len(ch['new']['players'])} entries, {len(ch['new'].get('plays') or [])} plays "
          f"entries, {len(ch['new'].get('rest') or [])} rest entries); history: {oh.HISTORY_FILE.as_posix()}.")
    return 0


# =============================================================================
# check
# =============================================================================

def _projected(base: Path) -> dict:
    path = base / "data" / "PLAYERLIST.xlsx"
    if not path.is_file():
        return {}
    import pandas as pd
    frame = pd.read_excel(path)
    return PlayerIndex({str(r["player_name"]): float(r["projectedFPPG"] or 0)
                        for _, r in frame.iterrows()})


def check_lists(base: Path, tags, today: date = None, reference=None) -> dict:
    """{"tagged": [...], "il": [...], "passed": [...], "unknown": [...], "notes": [...]}.
    Reads; never writes."""
    today = today or league_today()
    ref = reference or nr.Reference(base)
    blob = _read(base, OVERRIDES)
    entries = list(blob.get("players") or [])
    covered = PlayerIndex({str(e.get("player_name")): e for e in entries})
    fppg = _projected(base)
    out = {"tagged": [], "il": [], "passed": [], "unknown": [], "notes": []}

    # 1. tagged O / OFS, no override -- rostered first, each by projected FPPG
    for population, src in (("rostered", dict(tags or {})),
                            ("free agent", dict(getattr(tags, "free_agents", None) or {}))):
        rows = [(n, str(t).upper()) for n, t in src.items()
                if str(t).upper() in ("O", "OFS") and covered.canonical(n) is None]
        rows.sort(key=lambda r: (-(fppg.get(r[0]) or 0.0), r[0]))
        out["tagged"] += [f"{n} ({t}, {population}, {fppg.get(n) or 0.0:.1f} FPPG)" for n, t in rows]
    if getattr(tags, "free_agents", None) is None:
        out["notes"].append("free agents' tags were not supplied: list 1 covers rostered players only")

    # 2. in an IL slot, no override
    il_path = base / "data" / "IL_SLOTS.json"
    if not il_path.is_file():
        out["il"].append(f"{il_path} is missing: cannot see who is in an IL slot "
                         "(py scripts/sync_transactions.py --il-only)")
    else:
        il = json.loads(il_path.read_text(encoding="utf-8"))
        for manager, names in sorted((il.get("slots") or {}).items()):
            for n in names:
                if covered.canonical(n) is None:
                    out["il"].append(f"{n} ({manager}'s IL slot, fantasy week {il.get('fantasy_week')})")

    # 3. returns that have passed; 4. names that are nobody
    from modules.absence import parse_return_date
    for e in entries:
        name = str(e.get("player_name"))
        try:
            rd = parse_return_date(e.get("return_date"), name)
        except ValueError as err:
            out["passed"].append(f"{name}: {err}")
            rd = None
        if rd is not None and rd < today:
            out["passed"].append(f"{name} (return_date {rd})")
        if ref.resolve(name) is None:
            out["unknown"].append(ref.unknown_message(name))
    return out


TITLES = (("tagged", "1. Tagged O or OFS with no override (review; a short O is normal)"),
          ("il", "2. In an IL slot with no override (review; a short stay is normal)"),
          ("passed", "3. Return date passed -- candidates to remove"),
          ("unknown", "4. Names that match no NBA player"))


def render_check(lists: dict) -> tuple:
    lines = []
    for key, title in TITLES:
        lines.append(f"{title}: {len(lists[key]) or 'none'}")
        lines += [f"    {x}" for x in lists[key]]
    lines += [f"  note: {n}" for n in lists["notes"]]
    code = 1 if any(lists[k] for k in ("passed", "unknown")) else 0
    return lines, code


def _tags(base: Path, statuses_file: str = None):
    fis = importlib.import_module("modules.fetch_injury_statuses")
    if statuses_file:
        return fis.Tags.from_json(json.loads(Path(statuses_file).read_text(encoding="utf-8")))
    return fis.fetch_injury_statuses(oauth_file=str(base / "oauth2.json"), verbose=False)


def cmd_check(a, base: Path, today: date = None) -> int:
    try:
        lists = check_lists(base, _tags(base, a.statuses), today)
    except Exception as e:
        print(f"FAILED: {type(e).__name__}: {e}")
        return 2
    lines, code = render_check(lists)
    print("\n".join(lines))
    return code


def cmd_refresh(base: Path) -> int:
    try:
        blob = nr.refresh(base)
    except nr.ReferenceFetchError as e:
        print(f"FAILED: {e}")
        return 2
    counts = ", ".join(f"{k} {len(v['players'])}" for k, v in blob["seasons"].items())
    print(f"Wrote {nr.CACHE} ({counts}; fetched {blob['fetched_at']}).")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-path", default=str(PROJECT_ROOT))
    sub = ap.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add", help="add (or --replace) one entry")
    add.add_argument("name")
    add.add_argument("--out", required=True, help="first day out, YYYY-MM-DD")
    add.add_argument("--back", help="expected return day, YYYY-MM-DD")
    add.add_argument("--season", action="store_true", help="out for the rest of the season")
    add.add_argument("--notes")
    add.add_argument("--return-notes")
    add.add_argument("--team", help="NBA team code, when it cannot be determined")
    add.add_argument("--replace", action="store_true")
    add.add_argument("--yes", action="store_true", help="write without asking")
    chk = sub.add_parser("check", help="read-only review lists")
    chk.add_argument("--statuses", help="a tags file (fetch_injury_statuses --output) "
                                        "instead of fetching Yahoo")
    sub.add_parser("refresh-reference", help="fetch the NBA player-name reference")
    sr = sub.add_parser("set-return", help="move one entry's return date (only it and its derived fields)")
    sr.add_argument("name")
    sr.add_argument("--back", required=True, help="the new return day, YYYY-MM-DD")
    sr.add_argument("--yes", action="store_true")
    sn = sub.add_parser("set-notes", help="change one entry's notes")
    sn.add_argument("name")
    sn.add_argument("--notes", required=True)
    sn.add_argument("--yes", action="store_true")
    rm = sub.add_parser("remove", help="remove one entry")
    rm.add_argument("name")
    rm.add_argument("--yes", action="store_true")
    pl = sub.add_parser("plays", help="IA1: a plays entry -- his Yahoo tag does not apply from --from")
    pl.add_argument("name")
    pl.add_argument("--from", dest="plays_from", required=True, help="the first day he plays, YYYY-MM-DD")
    pl.add_argument("--yes", action="store_true")
    rp = sub.add_parser("remove-plays", help="IA1: remove one plays entry")
    rp.add_argument("name")
    rp.add_argument("--yes", action="store_true")
    rs = sub.add_parser("rest", help="IA2: a rest entry -- --b2b (second nights) or --one-in N")
    rs.add_argument("name")
    rs.add_argument("--b2b", action="store_true", help="he sits the second night of every back-to-back")
    rs.add_argument("--one-in", dest="one_in", type=int, help="each game he sits with probability 1/N")
    rs.add_argument("--b2b-one-in", dest="b2b_one_in", type=int,
                    help="IJ2: each back-to-back's second night he sits with probability 1/N, no other game")
    rs.add_argument("--review", help="the review date, YYYY-MM-DD (default: absence_rest_entry.review_after_days)")
    rs.add_argument("--term", choices=REST_TERMS, help="IS1: whether the pattern lasts; a temporary one is re-checked")
    rs.add_argument("--yes", action="store_true")
    rt = sub.add_parser("rest-term", help="IS1: whether his rest entry's pattern lasts")
    rt.add_argument("name")
    rt.add_argument("term", choices=REST_TERMS)
    rt.add_argument("--yes", action="store_true")
    mn = sub.add_parser("minutes", help="IS1: a minutes limit -- --limit N, and --games N or --until")
    mn.add_argument("name")
    mn.add_argument("--limit", type=int, help="minutes a game (leave out for a limit with no number)")
    mn.add_argument("--games", type=int, help="how many games it covers (default: minutes_limits.default_games)")
    mn.add_argument("--until", help="the last day it covers, YYYY-MM-DD")
    mn.add_argument("--yes", action="store_true")
    xm = sub.add_parser("remove-minutes", help="IS1: the limit is lifted")
    xm.add_argument("name")
    xm.add_argument("--yes", action="store_true")
    rr = sub.add_parser("remove-rest", help="IA2: remove one rest entry")
    rr.add_argument("name")
    rr.add_argument("--yes", action="store_true")
    ne = sub.add_parser("no-entry", help="HF1: a rest flag answered with no rest entry")
    ne.add_argument("name")
    ne.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    base = Path(a.base_path)
    if a.cmd == "add":
        return cmd_add(a, base)
    if a.cmd in ("plays", "remove-plays", "rest", "remove-rest", "no-entry", "rest-term", "minutes", "remove-minutes"):
        return cmd_edit(a, base)
    if a.cmd in ("set-return", "set-notes", "remove"):
        return cmd_edit(a, base)
    if a.cmd == "check":
        return cmd_check(a, base)
    return cmd_refresh(base)


if __name__ == "__main__":
    sys.exit(main())
