"""
move_ledger.py -- group-chat moves, recorded the moment they are posted (step 2).

claude/SELF_RUNNING_DESIGN.md s.6.1-6.4 is the spec; claude/HANDOFF_STEP2_MOVE_LEDGER_
2026-11-05.md the brief; claude/LEAGUE_RULES.md rules 0-15 the rules it enforces.

Nick types one line per group-chat move, as it happens:

    python scripts\\ledger.py add "Benton move: +Bane -Alexander-Walker"
    python scripts\\ledger.py add "Nick move: +Bane IL+Edwards"
    python scripts\\ledger.py add "Nick move: +Chet Holmgren to IL"     (S5: a stash, no drop)
    python scripts\\ledger.py add "Trade: Benton gets Tatum; Hayden gets Barnes"
    python scripts\\ledger.py add "Trade: Nick gets Harden, 2027 4th (Garrett); Garrett gets Young, 2027 3rd (Nick)"
                                                            (TR1: picks, original owner in brackets)

TWO FILES, both private league state (config/STATE_MANIFEST.json):

  config/MOVE_LEDGER.json          the entries. Written ONLY by scripts/ledger.py
                                   (through write_entries below); APPEND-ONLY: an
                                   entry is never edited or deleted (design s.6.3).
                                   {"schema": 1, "_comment": ..., "rows": [...]}
      {"row": "entry", "id": 1, "text": <as typed>, "kind": "move" | "trade",
       "parsed": {"manager", "add": [..], "drop": [..], "il_place": [..],
                  "il_activate": [..]}                         (a move; full names)
               + "add_il": [X] for a stash ("+X to IL", S5); rows without it read as []
               | {"sides": [{"manager", "gets": [..]}, {...}]} (a trade),
                 + each side's "picks": ["2027 4th (Garrett)", ..] when the trade has
                   picks (TR1; "<draft year> <round> (<original owner>)"; rows
                   without it, and every trade without picks, have no "picks" key)
               + each side's "drops": [..] for the drops that RIDE WITH the trade
                   (TR2, "...; Nick drops Jalen Smith": Yahoo attaches them to the
                   trade on a full roster, and dropping one first cancels the trade;
                   no entry or checklist line of their own; a trade without any has
                   no "drops" key)
       "claimed_at": <league clock, ISO>, "claim_week": N,     the budget week (rule 7)
       "window_week": N + 1, "window": "YYYY-MM-DD",           the Monday it takes effect
       "entered_at", "entered_by", "checks": [what was checked]}
               + "gm": <receipt code> for a move made through a manager's hub GM
                 (GM4, LEAGUE_RULES rule 17): binding from its receipt's time, which
                 is its claimed_at; "entered_by" reads "GM #K7Q2 (<manager>)"
               + "replaces": <id> for a new plan in place of an IL plan of his that broke (Nick,
                 12-27; make_entry): entries() reads that entry as voided
      {"row": "queue", "q": n, ...} / {"row": "queue_cancel", "q": n, ...}
          G3c: the COMMISSIONER's queued WINDOW moves, for the bot at the next
          Monday window (rows of their own kind: entries() never returns them,
          so no chat-entry reader sees one). See "G3c" below the re-check.
      {"row": "void", "entry": id, "by", "on", "reason"}
          Nick's ruling on a MISTAKEN ENTRY (he typed what was not posted). The
          entry stays; it does nothing and counts nowhere. This is not a cancel:
          a claim cannot be cancelled (rule 12) -- undoing a real claim is
          another move ("Benton move: -Bane").

  data/move_ledger_states.jsonl    what verification found, APPEND-ONLY
                                   (modules/jsonl_log). Written only by verify(),
                                   from the nightly run's ledger step: the cloud
                                   and the desk never write the same file, so a
                                   `state.py pull` merges them.
      {"row": "state", "entry": id, "state": "applied" | "missing" | "conflict",
       "at", "by", "why", "transactions": [Yahoo keys]}
          ("settled": true on an "applied" row: he set his IL slots another way, settled_himself)
      {"row": "state", "entry": id, "state": "carried", "at", "by", "why",
       "transactions": [], "from_window": "YYYY-MM-DD", "window": "YYYY-MM-DD",
       "window_week": N, "blocked_by": [{"player", "tag"}], "tags_run": <run id>
       [, "waits_on": <entry id>][, "dropped": [<player>]]}
          S6, LEAGUE_RULES rule 16: a claim's window closed with none of it in
          Yahoo while its team was BLOCKED there (rule 3: a player in an IL
          slot without an IL-eligible tag, per the latest tag record a run
          took in that window, against the IL slots kept at the close). The
          entry applies in the next window instead; its claim_week (so its
          add's budget week), and its reservation, are unchanged. It can
          carry again; each carry is its own row.
          "waits_on" (Nick, 12-23; C10): his own team wasn't blocked: the entry
          depends on that carried one (it claims the player that one drops, or
          drops the player it claims), so it waits with it.
          "dropped" (C5): his drop, the one move Yahoo allows a blocked team
          (Nick, 12-21), was made in that window all the same: never made again.
      {"row": "unmatched", "key": <Yahoo key>, "at", "by", "why"}
          a Yahoo transaction outside a Monday window matching no entry (rule 4)
      {"row": "recheck", "entry": id, "ok": bool, "why", "at", "by"}
          TR2 s.4: the nightly re-check of a live entry against the latest tags
          and rosters CHANGED (it stopped holding, "why" says why; or it holds
          again, ok). Written only on a change, so its flag is raised once.
      {"row": "window_add", "key": <Yahoo key>, "at", "by", "why"}
          TR2 s.5: an add made in a Monday window that matches no ledger claim and
          counts in the window's own week: asked about once ("needs a claim-week
          ruling?"), with the ruling ready to paste

  An entry's state is its latest state row, else "pending" ("void" if voided).
  A "carried" row leaves it PENDING AT ITS NEW WINDOW: state_of says
  "pending" (every reader asking "still to apply?" gets yes), shown_state
  says "carried" (the printout, the feed), and carried() -- through which
  every reader of an entry's window goes (entries(rows, states), live,
  adds_used, verify, known_moves, hub_view, the checklist; transaction_
  rulings.ledger_by_mode) -- moves its window and window_week to the carry's.

THE RULES IT ENFORCES (LEAGUE_RULES rules 1-15):
  - a claim reserves the player at once (10): he leaves the coming week's pool;
  - a chat drop frees the player for the coming week at once (11);
  - a claim uses the add budget of the week it is CLAIMED in (7); a Sunday
    claim is that Sunday's week (the league clock, rule 0);
  - <= weekly_add_budget (3) adds per budget week, Yahoo's 6 notwithstanding;
  - the roster after the window is legal (1-3): 15 active, 2 IL, IL only for
    a player TAGGED O or OFS in Yahoo (rule 2; task 47, Nick 11-05: Yahoo
    enforces only its own tag). One function decides it, tag_il_eligible, on
    roster_moves.il_eligible_tags (the hub's stash table reads the same). At
    the window -- the checklist, its re-check, ledger.py check -- the tag alone
    decides. At entry an IL+ for a player with no eligible tag but a live
    injury entry covering the window day is ACCEPTED WITH A WARNING ("not
    tagged O/OFS in Yahoo now: he must be by Monday's window or the move
    fails"); that warning is the only place an injury entry counts here;
  - an add that would put a team over 15 active must name its IL placement or
    a drop (15); an activation needs room the same way;
  - a STASH ("+X to IL", S5; AR3's honest stash): an injured free agent added
    straight into an IL slot, no drop, one part only. Applied after the
    window's IL activations. The slot must be open by the ledger's own facts:
    Yahoo's IL now minus the IL- parts recorded for that window (Nick, 12-01:
    "recorded slots only"); a returner the plan would activate does NOT count
    until his activation is entered (the refusal names him and the entry to
    post first). Rule 2 at entry: a claim's stash must be out for the whole
    joining week under an injury entry (roster_plan.out_all_week, the plan's
    rule, the one advice_v2.stash_eligible uses for a claim); at the window
    (checklist, re-check) his Yahoo tag alone (tag_il_eligible). It uses one
    add like any claim and reserves him like any claim;
  - a claim cannot be cancelled (12); a claimed player may be dropped before
    he joins: the add, then the drop, in the same window, and the add counts;
  - a claim blocked at its window carries to the next window (16, S6): see
    the "carried" state row above. Nobody drops or activates anyone for him.
    Only an entry with an add carries (a claim, with or without drops or IL
    parts, or a stash), and a move that depends on a carried one (Nick, 12-23:
    a claim of the player it drops, a drop of the player it adds); a trade, or
    any other drop / IL-only entry, goes missing as before (a blocked trade side
    is named in the missing row's reason).
  - a chat trade takes effect the following Monday, uses no adds (13), and is
    refused after the trade deadline (yahoo_settings.trade_deadline).
  - TR2 (12-21): a trade may carry the drops that ride with it ("...; Nick drops Jalen
    Smith"): counted in the roster checks, matched to Yahoo's own drop at verify, a drop for
    the plan (known_moves), never an entry or a checklist line of its own. At the window, a
    team blocked by a healthy player in its IL slot (rule 3) whose OWN lines take him out
    (an activation, or a swap) has those lines first ("unblock": its drops, then the
    activation or swap; unblock_plan); else it stops as before, but for its plain drops, the one
    move Yahoo allows it (C4). Every nightly verify
    re-checks each live entry and flags a change once (RECHECK), and asks once about a
    window add that matches no claim (WINDOW ADD, the claim_week ruling to paste).
  - FX2 (12-23; BUG_HUNT_C): window_plan is the one plan of a window, behind the checklist and the
    nightly re-check: an entry that can't be made (its player isn't freed, it depends on a move that
    isn't made, a dropped player's game has started) is held whole, its drop included, and the rest of
    the team goes on. The order is written once (CHECKLIST_ORDER and the note above it).
  - TR1 (12-19): a trade's picks ("Traded draft picks" in LEAGUE_RULES): equal
    in number each way within each draft (Nick, 12-23: trade_picks.uneven_picks;
    none is fine; players may ride along); each pick held
    by the side giving it (config/TRADES.json's ownership, read through
    gm_snapshot.draft_picks, the one reader); live rounds only (a keeper round
    can't be traded); a draft from the next on. A pick for a draft beyond the
    next is agreed in the chat only: Yahoo's trade never carries it. verify
    reads a trade's picks from its config/TRADES.json record (modules/
    trade_record.py: written after the bot's confirmed approval, or by
    `ledger.py record-trade`): Yahoo's transaction log carries no picks, so a
    trade with picks stays pending, flagged, until its record exists.

THE MODE (league_config roster_moves.ledger_mode, required): "shadow" or "on".
  shadow: the ledger records, checks, publishes the checklist and verifies;
          every add count still comes from the TRANSACTION_RULINGS claim_week
          rulings; shadow_compare() reports where the ledger would differ;
          nothing is priced from a pending move.
  on:     the ledger's claim weeks are the add counts (transaction_rulings.
          add_budget_week takes the ledger), and the roster plan treats a
          pending move as a known pickup from its window (roster_plan.build).

Raise, never guess: an unknown or ambiguous name, a missing file the check
needs, a malformed row -- each refuses with the reason.
"""

from __future__ import annotations

import difflib
import json
import re
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Callable, Dict, List, Optional

LEDGER_FILE = Path("config") / "MOVE_LEDGER.json"
# GM4: a hub GM receipt's code (deploy/gm-worker/src/moves.js CODE_ALPHABET: 4 characters, no 0/O or 1/I/L)
GM_CODE_RE = re.compile(r"^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{4}$")
STATES_FILE = Path("data") / "move_ledger_states.jsonl"
CHECKLIST_DIR = Path("output")
SCHEMA = 1
MODES = ("shadow", "on")
STATES = ("applied", "missing", "conflict", "carried")
CARRIED = "carried"
WINDOW_OPENS = time(0, 1)              # rule 4: 12:01 AM (league clock)
LEDGER_COMMENT = ("The move ledger (modules/move_ledger.py): every group-chat claim, drop and "
                  "trade Nick entered with scripts/ledger.py, append-only. Never edit by hand; "
                  "a mistaken entry is voided with `python scripts\\ledger.py void N --reason ...`.")


class LedgerError(ValueError):
    """The ledger's files or inputs are not what they must be."""


class EntryRefused(LedgerError):
    """An entry is refused; the reason says why. Nothing was written."""


class NameUnknown(EntryRefused):
    pass


class NameAmbiguous(EntryRefused):
    pass


# =============================================================================
# config
# =============================================================================

def _cfg(cfg=None) -> dict:
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG
        cfg = _LEAGUE_CONFIG
    return cfg


def _roster_moves(cfg=None) -> dict:
    rm = _cfg(cfg).get("roster_moves")
    if not isinstance(rm, dict):
        raise LedgerError("league_config.json has no roster_moves block")
    return rm


def mode(cfg=None) -> str:
    """roster_moves.ledger_mode: "shadow" or "on". Missing or anything else RAISES."""
    rm = _roster_moves(cfg)
    if "ledger_mode" not in rm:
        raise LedgerError("league_config.json roster_moves.ledger_mode is missing: it must be "
                          "\"shadow\" or \"on\" (step 2 ships \"shadow\")")
    m = rm["ledger_mode"]
    if m not in MODES:
        raise LedgerError(f"roster_moves.ledger_mode is {m!r}: it must be \"shadow\" or \"on\"")
    return m


def verify_from(cfg=None) -> date:
    """roster_moves.ledger_verify_from: Yahoo transactions on or after this
    league day are checked against rule 4 (outside a window, no entry)."""
    rm = _roster_moves(cfg)
    if "ledger_verify_from" not in rm:
        raise LedgerError("league_config.json roster_moves.ledger_verify_from is missing")
    return date.fromisoformat(str(rm["ledger_verify_from"]))


def il_eligible_tags(cfg=None) -> tuple:
    rm = _roster_moves(cfg)
    if "il_eligible_tags" not in rm:
        raise LedgerError("league_config.json roster_moves.il_eligible_tags is missing")
    return tuple(str(t).upper() for t in rm["il_eligible_tags"])


def tag_il_eligible(tag, eligible_tags=None) -> bool:
    """Rule 2, the one definition (task 47): a player may go into an IL slot
    only when his Yahoo tag is one of roster_moves.il_eligible_tags (O, OFS,
    Q and D since 11-16, Yahoo's "Additional IL-eligible statuses"; OFS's
    aliases count as OFS). Nothing else makes him eligible -- not an
    injury entry: Yahoo enforces only its own tag. The ledger (World) and the
    hub's stash table (hub_state.stash_rows) both call this."""
    from . import absence
    if tag is None:
        return False
    eligible = set(eligible_tags if eligible_tags is not None else il_eligible_tags())
    return absence.normalised_tag(tag) in eligible or (absence.season_out(tag) and "OFS" in eligible)


def commissioner(cfg=None) -> str:
    """G3c: league_config.json's commissioner (the only manager whose window moves are
    queued for the bot). Missing RAISES (never a default name)."""
    c = _cfg(cfg).get("commissioner")
    if not isinstance(c, str) or not c.strip():
        raise LedgerError("league_config.json names no commissioner: nobody's window moves can be queued")
    return c


def trade_deadline(cfg=None) -> date:
    ys = _cfg(cfg).get("yahoo_settings") or {}
    if "trade_deadline" not in ys:
        raise LedgerError("league_config.json yahoo_settings.trade_deadline is missing")
    return date.fromisoformat(str(ys["trade_deadline"]))


def roster_shape(cfg=None) -> tuple:
    """(active spots, IL slots, weekly add budget) from league_structure."""
    ls = _cfg(cfg).get("league_structure") or {}
    for k in ("starters", "bench", "il_slots", "weekly_add_budget"):
        if ls.get(k) is None:
            raise LedgerError(f"league_config.json league_structure.{k} is missing")
    return int(ls["starters"]) + int(ls["bench"]), int(ls["il_slots"]), int(ls["weekly_add_budget"])


# =============================================================================
# the grammar (design s.6.2)
# =============================================================================

MOVE_RE = re.compile(r"^\s*(?P<mgr>[A-Za-z][A-Za-z .'-]*?)\s+move\s*:\s*(?P<rest>.*)$", re.IGNORECASE)
TRADE_RE = re.compile(r"^\s*trade\s*:\s*(?P<rest>.*)$", re.IGNORECASE)
SIDE_RE = re.compile(r"^\s*(?P<mgr>[A-Za-z][A-Za-z .'-]*?)\s+gets\s+(?P<players>.+?)\s*$", re.IGNORECASE)
# TR2 (12-21): "<Manager> drops <p1>[, <p2>]" after the two sides: the drops that RIDE WITH the trade
# (on a full roster Yahoo makes the proposer attach his drop to the trade; dropping that player first
# cancels the trade, Nick 12-20). Part of the trade entry: never an entry or a checklist line of its own
DROPS_RE = re.compile(r"^\s*(?P<mgr>[A-Za-z][A-Za-z .'-]*?)\s+drops\s+(?P<players>.+?)\s*$", re.IGNORECASE)
# a part starts at the beginning or after whitespace: IL+ / IL- / + / -, then the name
PART_RE = re.compile(r"(?:(?<=\s)|^)(IL\+|IL-|\+|-)(?=\S)", re.IGNORECASE)
PART_KIND = {"+": "add", "-": "drop", "IL+": "il_place", "IL-": "il_activate"}
PART_LABEL = {"add": "+", "drop": "-", "il_place": "IL+", "il_activate": "IL-", "add_il": "+"}
# S5 (AR3's honest stash): "+X to IL" -- the add straight into an open IL slot, no drop, one part
# only. THE ONE PATTERN: gm_price's Price: grammar imports it.
TO_IL_RE = re.compile(r"^\+\s*(?P<add>\S.*?)\s+to\s+IL$", re.I)
TO_IL_TAIL_RE = re.compile(r"\s+to\s+IL\s*$", re.I)
GRAMMAR = ('"<Manager> move: [+<add>] [-<drop>] [IL+<player>] [IL-<player>]" (at least one part, '
           'each at most once), "<Manager> move: +<add> to IL" (a stash: no drop, no other part) '
           'or "Trade: <Manager> gets <p1>[, <p2>...]; <Manager> gets <p3>[, ...]" (a pick as '
           '"2027 3rd (Nick)", its original owner in brackets; a drop that rides with the trade as a last '
           'part, "; <Manager> drops <player>")')
# TR1: an item that starts with a year is a pick (gm_trade.PICK_RE, the GM's own form, decides
# whether it is a well-formed one); anything else is a player, exactly as before
PICKISH_RE = re.compile(r"^\d{4}\b")


def stash_alone_text(manager: str, name: str) -> str:
    """The refusal of a stash written with other parts (S5)."""
    return (f"+{name} to IL is a stash, one part only: it names no drop and no other IL part. "
            f"Enter the other parts as their own move first (an activation that frees the slot: "
            f"`{manager} move: IL-<player> -<drop>`), then `{manager} move: +{name} to IL`")


def twice_text(name: str, stash_pointer: bool) -> str:
    """'named twice'; when an add is also an IL+ (+X IL+X), the pointer to the stash form."""
    return (f"{name} is named twice in one entry"
            + (f". To put an added free agent straight into an open IL slot (no drop), write "
               f"`+{name} to IL`" if stash_pointer else ""))


def entry_adds(parsed: dict) -> list:
    """Every player a move entry adds: its +adds, then its stash (S5, add_il).
    Rows written before S5 have no add_il: read as []."""
    return list(parsed.get("add") or []) + list(parsed.get("add_il") or [])


def _manager(typed: str, managers) -> str:
    by = {m.lower(): m for m in managers}
    m = by.get(typed.strip().lower())
    if m is None:
        raise EntryRefused(f"{typed.strip()!r} is not a manager ({', '.join(managers)})")
    return m


def _trade_picks(sides: list, managers) -> None:
    """TR1: split each side's items into players ("gets") and picks ("picks"), in place. A pick
    is the GM's form (gm_trade.PICK_RE): "<draft year> <round> [(<original owner>)]"; without an
    owner, the GIVING side's own. Kept as "2027 3rd (Nick)" (the owner always written). Equal
    numbers each way in each draft (trade_picks.uneven_picks): a pick is never added on its own.
    Only called when an item starts with a year, so a trade without picks parses exactly as before (no "picks" key)."""
    from .gm_trade import PICK_RE, ordinal          # lazy: gm_price imports this module
    for i, sd in enumerate(sides):
        giver = sides[1 - i]["manager"]
        players, picks = [], []
        for x in sd["gets"]:
            if not PICKISH_RE.match(x):
                players.append(x)
                continue
            p = PICK_RE.match(x)
            if p is None:
                raise EntryRefused(f"{x!r} is not a pick: write `<draft year> <round> (<original owner>)`, "
                                   "e.g. `2027 3rd (Nick)`")
            r = int(p["r"])
            if r < 1 or ordinal(r)[-2:].lower() != p["suf"].lower():
                raise EntryRefused(f"{x!r}: {p['r']}{p['suf']} is not a round (write {ordinal(max(r, 1))})")
            owner = _manager(p["o"], managers) if p["o"] else giver
            picks.append(f"{int(p['y'])} {ordinal(r)} ({owner})")
        sd["gets"], sd["picks"] = players, picks
    from .trade_picks import uneven_picks               # C12: the one rule, draft by draft
    why = uneven_picks({s["manager"]: [int(k[:4]) for k in s["picks"]] for s in sides})
    if why:
        raise EntryRefused(why)
    allk = [k for s in sides for k in s["picks"]]
    if len(set(allk)) != len(allk):
        raise EntryRefused("the same pick is named twice in the trade")


def _trade_drops(sides: list, drops_txt: list, managers) -> None:
    """TR2 (12-21): the "<Manager> drops <p1>[, <p2>]" parts after a trade's two sides, the drops
    that ride with it, into each side's "drops" key, in place (names as typed). Only called when
    the entry has such a part, so every other trade parses exactly as before (no "drops" key).
    One part per manager, each a player of his (resolve checks the roster), never a pick, never a
    player traded in the same entry, never named twice."""
    by = {s["manager"]: s for s in sides}
    for seg in drops_txt:
        m = DROPS_RE.match(seg)
        who = _manager(m.group("mgr"), managers)
        if who not in by:
            raise EntryRefused(f"`{seg.strip()}`: {who} is not in this trade (a drop that rides with a trade "
                               "is one of its two managers')")
        if "drops" in by[who]:
            raise EntryRefused(f"two drop parts for {who}: name them in one (`{who} drops <p1>, <p2>`)")
        names = [p.strip() for p in m.group("players").split(",")]
        if any(not p for p in names):
            raise EntryRefused(f"an empty player name in {seg.strip()!r}")
        for n in names:
            if PICKISH_RE.match(n):
                raise EntryRefused(f"{n!r}: a drop that rides with a trade is a player, not a pick")
        by[who]["drops"] = names
    dropped = [p for s in sides for p in s.get("drops") or []]
    if any(_same(a, b) for i, a in enumerate(dropped) for b in dropped[i + 1:]):
        raise EntryRefused("the same player is dropped twice in the trade")
    for d in dropped:
        if any(_same(d, p) for s in sides for p in s["gets"]):
            raise EntryRefused(f"{d} is traded in this entry: he can't also be dropped with it")


def trade_drops(parsed: dict) -> list:
    """TR2: [(manager, player)] for the drops that ride with a trade entry ([] for a move, for a
    trade without any, and for every row written before TR2)."""
    if parsed.get("kind", "trade") != "trade" or "sides" not in parsed:
        return []
    return [(s["manager"], n) for s in parsed["sides"] for n in s.get("drops") or []]


def trade_picks(parsed: dict) -> list:
    """TR1: [(getter, giver, pick label)] for a trade entry's picks ([] for a trade without
    picks, and for any row written before TR1)."""
    if parsed.get("kind", "trade") != "trade" or "sides" not in parsed:
        return []
    a, b = parsed["sides"]
    return ([(a["manager"], b["manager"], k) for k in a.get("picks") or []]
            + [(b["manager"], a["manager"], k) for k in b.get("picks") or []])


def parse(text: str, managers) -> dict:
    """The entry's parsed form, names AS TYPED (resolve() makes them full
    names). Anything that does not parse refuses with the reason."""
    if not isinstance(text, str) or not text.strip():
        raise EntryRefused(f"an empty entry: write {GRAMMAR}")
    if "\n" in text.strip():
        raise EntryRefused("one entry per line")
    t = TRADE_RE.match(text)
    if t:
        segs = t.group("rest").split(";")
        drops_txt = [s for s in segs if DROPS_RE.match(s) and not SIDE_RE.match(s)]       # TR2
        sides_txt = [s for s in segs if not (DROPS_RE.match(s) and not SIDE_RE.match(s))]
        if len(sides_txt) != 2:
            raise EntryRefused(f"a trade has exactly two sides separated by ';' ({len(sides_txt)} "
                               f"found): {GRAMMAR}")
        sides = []
        for s in sides_txt:
            m = SIDE_RE.match(s)
            if not m:
                raise EntryRefused(f"{s.strip()!r} is not '<Manager> gets <player>[, ...]'")
            names = [p.strip() for p in m.group("players").split(",")]
            if any(not p for p in names):
                raise EntryRefused(f"an empty player name in {s.strip()!r}")
            sides.append({"manager": _manager(m.group("mgr"), managers), "gets": names})
        if sides[0]["manager"] == sides[1]["manager"]:
            raise EntryRefused(f"a trade needs two different managers, not {sides[0]['manager']} twice")
        if any(PICKISH_RE.match(x) for s in sides for x in s["gets"]):
            _trade_picks(sides, managers)              # TR1: picks ride in the trade
        allp = [p for s in sides for p in s["gets"]]
        if any(_same(a, b) for i, a in enumerate(allp) for b in allp[i + 1:]):
            raise EntryRefused("the same player is named twice in the trade")
        if drops_txt:
            _trade_drops(sides, drops_txt, managers)    # TR2: the drops that ride with the trade
        return {"kind": "trade", "sides": sides}
    m = MOVE_RE.match(text)
    if not m:
        raise EntryRefused(f"not an entry: write {GRAMMAR}")
    manager = _manager(m.group("mgr"), managers)
    rest = m.group("rest")
    st = TO_IL_RE.match(rest.strip())
    if st:                                              # S5: "+X to IL", a stash
        name = st.group("add").strip()
        inner = PART_RE.search(name)
        if inner:
            raise EntryRefused(stash_alone_text(manager, name[:inner.start()].strip() or name))
        return {"kind": "move", "manager": manager, "add": [], "drop": [], "il_place": [], "il_activate": [],
                "add_il": [name]}
    pieces = PART_RE.split(rest)
    if pieces[0].strip():
        raise EntryRefused(f"{pieces[0].strip()!r} before the first part: every part starts with "
                           "+, -, IL+ or IL-")
    out = {"kind": "move", "manager": manager, "add": [], "drop": [], "il_place": [], "il_activate": []}
    seen = []
    for i in range(1, len(pieces), 2):
        kind = PART_KIND[pieces[i].upper()]
        name = pieces[i + 1].strip()
        if not name:
            raise EntryRefused(f"a {PART_LABEL[kind]} with no player")
        tail = TO_IL_TAIL_RE.search(name)
        if tail:                                        # S5: "to IL" beside other parts
            bare = name[:tail.start()].strip()
            if kind != "add":
                raise EntryRefused(f"\"{PART_LABEL[kind]}{name}\": only an add goes straight into an IL "
                                   f"slot (`{manager} move: +<add> to IL`)")
            raise EntryRefused(stash_alone_text(manager, bare))
        if out[kind]:
            raise EntryRefused(f"two {PART_LABEL[kind]} parts in one entry: one of each per entry; "
                               "enter a second move for the other")
        hit = next((k for k, x in seen if _same(name, x)), None)
        if hit is not None:
            raise EntryRefused(twice_text(name, {hit, kind} == {"add", "il_place"}))
        seen.append((kind, name))
        out[kind].append(name)
    if not seen:
        raise EntryRefused(f"a move with no parts: write {GRAMMAR}")
    return out


# =============================================================================
# names (design s.6.2: PlayerIndex and NBA_PLAYER_REFERENCE; ambiguous or
# unknown refuses with the candidates)
# =============================================================================

@lru_cache(maxsize=8192)
def _same(a: str, b: str) -> bool:
    """One player? Through PlayerIndex (accents, suffixes, initials), the
    project's one name matcher (tests/test_name_resolution.py)."""
    from .data_loader import PlayerIndex
    return PlayerIndex({a: True}).get(b) is not None


def _in(name: str, names) -> Optional[str]:
    """The entry of `names` that is `name`, through PlayerIndex, or None."""
    from .data_loader import PlayerIndex
    return PlayerIndex({n: n for n in names}).canonical(name)


def _fold(name: str) -> str:
    """Letters and digits, lower case: for the last-name search and the typo
    hint only (resolve_name), never to join two files' names."""
    return "".join(_words(name))


def _words(name: str) -> list:
    from .data_loader import _GENERATIONAL_SUFFIX
    text = unicodedata.normalize("NFKD", _GENERATIONAL_SUFFIX.sub("", str(name or "").strip()))
    text = text.encode("ascii", "ignore").decode().lower()
    return [re.sub(r"[^a-z0-9]", "", w) for w in text.split() if re.sub(r"[^a-z0-9]", "", w)]


def _surname_hit(q: str, name: str) -> bool:
    w = _words(name)
    if len(w) < 2:
        return False
    return q in {w[-1], "".join(w[1:])}


def resolve_name(typed: str, names, where: str) -> str:
    """The one player `typed` names among `names`: a full name (accents,
    suffixes and initials as PlayerIndex matches them), else a unique last
    name. Two or more matches refuse with the candidates; none refuses with
    the nearest names. Never guesses."""
    from .data_loader import PlayerIndex
    names = list(dict.fromkeys(names))
    idx = PlayerIndex({n: n for n in names})
    hit = idx.canonical(typed)
    if hit is not None:
        return hit
    q = _fold(typed)
    cands = sorted({n for n in names if _surname_hit(q, n)})
    if len(cands) == 1:
        return cands[0]
    if len(cands) > 1:
        raise NameAmbiguous(f"{typed!r} {where} could be {', '.join(cands)}: write the full name")
    by_norm = {}
    for n in names:
        by_norm.setdefault(_fold(n), n)
        w = _words(n)
        if len(w) > 1:
            by_norm.setdefault(w[-1], n)                  # a misspelt last name, too
    near = list(dict.fromkeys(by_norm[k] for k in difflib.get_close_matches(q, list(by_norm), n=6,
                                                                            cutoff=0.7)))[:4]
    raise NameUnknown(f"{typed!r} {where} matches no player"
                      + (f"; nearest: {', '.join(near)}" if near else ""))


# =============================================================================
# the files
# =============================================================================

def _validate_entry_rows(rows: list, where: str) -> None:
    ids = []
    for i, r in enumerate(rows, start=1):
        if not isinstance(r, dict):
            raise LedgerError(f"{where} row {i}: not an object")
        kind = r.get("row")
        if kind == "entry":
            need = ("id", "text", "kind", "parsed", "claimed_at", "claim_week", "window_week", "window",
                    "entered_at", "entered_by", "checks")
            miss = [k for k in need if k not in r]
            if miss:
                raise LedgerError(f"{where} row {i}: entry missing {miss}")
            if r["id"] != len(ids) + 1:
                raise LedgerError(f"{where} row {i}: entry id {r['id']}, expected {len(ids) + 1} "
                                  "(ids run 1, 2, 3 ... with no gaps)")
            if r["kind"] not in ("move", "trade"):
                raise LedgerError(f"{where} row {i}: kind {r['kind']!r}")
            if "gm" in r:                              # GM4: a hub GM receipt's code
                if not (isinstance(r["gm"], str) and GM_CODE_RE.match(r["gm"])) or r["kind"] != "move":
                    raise LedgerError(f"{where} row {i}: gm {r['gm']!r} is not a GM receipt code on a move")
                if sum(1 for x in rows[:i - 1] if x.get("gm") == r["gm"]):
                    raise LedgerError(f"{where} row {i}: GM #{r['gm']} is entered twice")
            if r["kind"] == "move" and "add_il" in (r["parsed"] or {}):
                q = r["parsed"]                        # S5: a stash, one part only
                if not (isinstance(q["add_il"], list) and len(q["add_il"]) == 1
                        and isinstance(q["add_il"][0], str) and q["add_il"][0]):
                    raise LedgerError(f"{where} row {i}: add_il must be one player, not {q['add_il']!r}")
                other = [k for k in ("add", "drop", "il_place", "il_activate") if q.get(k)]
                if other:
                    raise LedgerError(f"{where} row {i}: a stash (add_il) with other parts {other}")
            if "replaces" in r:                        # Nick, 12-27: a new plan in place of one that broke
                old = r["replaces"]
                if old not in ids:
                    raise LedgerError(f"{where} row {i}: replaces entry {old}, not above it")
                if any(x.get("replaces") == old or (x.get("row") == "void" and x.get("entry") == old)
                       for x in rows[:i - 1]):
                    raise LedgerError(f"{where} row {i}: entry {old} is already voided or replaced")
            ids.append(r["id"])
        elif kind == "void":
            for k in ("entry", "by", "on", "reason"):
                if k not in r:
                    raise LedgerError(f"{where} row {i}: void missing {k!r}")
            if r["entry"] not in ids:
                raise LedgerError(f"{where} row {i}: void of entry {r['entry']}, not above it")
            if any((x.get("row") == "void" and x["entry"] == r["entry"]) or x.get("replaces") == r["entry"]
                   for x in rows[:i - 1]):
                raise LedgerError(f"{where} row {i}: entry {r['entry']} is voided twice")
        elif kind in ("queue", "queue_cancel"):         # G3c: the commissioner's queued window moves
            _validate_queue_row(rows, i, r, where)
        else:
            raise LedgerError(f"{where} row {i}: unknown row kind {kind!r}")


def _validate_queue_row(rows: list, i: int, r: dict, where: str) -> None:
    """G3c: a "queue" row (q runs 1, 2, 3 ... with no gaps, its own count) or a "queue_cancel"
    row (of a queue row above it, once)."""
    before = rows[:i - 1]
    qs = [x["q"] for x in before if x.get("row") == "queue"]
    if r["row"] == "queue":
        need = ("q", "text", "parsed", "backup", "queued_at", "window_week", "window", "budget_week",
                "entered_at", "entered_by", "checks")
        miss = [k for k in need if k not in r]
        if miss:
            raise LedgerError(f"{where} row {i}: queue row missing {miss}")
        if r["q"] != len(qs) + 1:
            raise LedgerError(f"{where} row {i}: queue Q{r['q']}, expected Q{len(qs) + 1} "
                              "(queued moves run Q1, Q2, Q3 ... with no gaps)")
        q = r["parsed"]
        if not isinstance(q, dict) or not isinstance(q.get("manager"), str) or any(
                not isinstance(q.get(k), list) for k in ("add", "drop", "il_place", "il_activate")):
            raise LedgerError(f"{where} row {i}: Q{r['q']}'s parsed move is malformed")
        if int(r["window_week"]) != int(r["budget_week"]):
            raise LedgerError(f"{where} row {i}: Q{r['q']} uses week {r['budget_week']}'s adds, not its "
                              f"window week {r['window_week']}'s (rule 6: a window move)")
        if r["backup"] is not None and not (isinstance(r["backup"], str) and r["backup"] and q.get("add")):
            raise LedgerError(f"{where} row {i}: Q{r['q']}'s backup must replace its add")
    else:
        for k in ("q", "by", "on", "text"):
            if k not in r:
                raise LedgerError(f"{where} row {i}: queue_cancel missing {k!r}")
        if r["q"] not in qs:
            raise LedgerError(f"{where} row {i}: a cancel of Q{r['q']}, not above it")
        if sum(1 for x in before if x.get("row") == "queue_cancel" and x["q"] == r["q"]):
            raise LedgerError(f"{where} row {i}: Q{r['q']} is cancelled twice")
    if "gm" in r:
        if not (isinstance(r["gm"], str) and GM_CODE_RE.match(r["gm"])):
            raise LedgerError(f"{where} row {i}: gm {r['gm']!r} is not a GM receipt code")
        if sum(1 for x in before if x.get("gm") == r["gm"]):
            raise LedgerError(f"{where} row {i}: GM #{r['gm']} is entered twice")
    if "issue" in r and not (isinstance(r["issue"], int) and not isinstance(r["issue"], bool)):
        raise LedgerError(f"{where} row {i}: issue {r['issue']!r} is not an issue number")


# GM6: the entry a pricing leaves out ("; without entry 3", gm_price): never anything else's
_WITHOUT: ContextVar = ContextVar("move_ledger_without", default=None)


@contextmanager
def without_entry(entry_id: Optional[int]):
    """GM6, READ ONLY: inside it, read_rows answers as if entry `entry_id` had been voided, so
    every reader (the plan's known moves, the pool, the reservations, the adds) prices the league
    without it. For one question: what would another plan do in place of an entry that no longer
    holds. write_entries refuses while it is on. None: nothing changes."""
    tok = _WITHOUT.set(None if entry_id is None else int(entry_id))
    try:
        yield
    finally:
        _WITHOUT.reset(tok)


def _what_if(rows: list) -> list:
    n = _WITHOUT.get()
    if n is None or not any(r["row"] == "entry" and r["id"] == n for r in rows) \
            or any((r["row"] == "void" and r["entry"] == n) or r.get("replaces") == n for r in rows):
        return rows
    return list(rows) + [{"row": "void", "entry": n, "by": "a what-if pricing", "on": "",
                          "reason": "left out of this pricing only (never written)"}]


def read_rows(base_path=".") -> list:
    """Every row of config/MOVE_LEDGER.json, validated. No file is no rows. (GM6: inside
    without_entry, as if that entry were voided.)"""
    p = Path(base_path) / LEDGER_FILE
    if not p.is_file():
        return []
    blob = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(blob, dict) or blob.get("schema") != SCHEMA or not isinstance(blob.get("rows"), list):
        raise LedgerError(f"{LEDGER_FILE.as_posix()} is not a schema-{SCHEMA} ledger")
    _validate_entry_rows(blob["rows"], LEDGER_FILE.as_posix())
    return _what_if(blob["rows"])


def write_entries(base_path, old_rows: list, new_rows: list) -> Path:
    """Append rows to config/MOVE_LEDGER.json. THE ONLY WRITER of the file
    (scripts/ledger.py calls it; tests/test_move_ledger.py pins that). The
    file on disk must still hold exactly `old_rows` (nobody wrote between the
    read and this write); the result is old + new, validated, written
    atomically. Nothing already there is ever changed."""
    from .data_loader import atomic_write_json
    if _WITHOUT.get() is not None:                      # GM6: a what-if never writes
        raise LedgerError("a pricing that leaves an entry out never writes the ledger")
    base = Path(base_path)
    now_rows = read_rows(base)
    if now_rows != old_rows:
        raise LedgerError(f"{LEDGER_FILE.as_posix()} changed since it was read: nothing written")
    rows = list(old_rows) + list(new_rows)
    _validate_entry_rows(rows, LEDGER_FILE.as_posix())
    p = base / LEDGER_FILE
    atomic_write_json(p, {"schema": SCHEMA, "_comment": LEDGER_COMMENT, "rows": rows}, indent=1)
    return p


def read_states(base_path=".") -> list:
    from .jsonl_log import read_rows as jr
    rows = jr(Path(base_path) / STATES_FILE, STATES_FILE.as_posix())
    for i, r in enumerate(rows, start=1):
        if r.get("row") == "state":
            if r.get("state") not in STATES or not isinstance(r.get("entry"), int):
                raise LedgerError(f"{STATES_FILE.as_posix()} line {i}: bad state row")
            if r["state"] == CARRIED:
                try:
                    ok = (date.fromisoformat(str(r["from_window"])) < date.fromisoformat(str(r["window"]))
                          and isinstance(r["window_week"], int) and not isinstance(r["window_week"], bool))
                except (KeyError, ValueError):
                    ok = False
                if not ok:
                    raise LedgerError(f"{STATES_FILE.as_posix()} line {i}: a carried row needs from_window, "
                                      "a later window and an integer window_week")
        elif r.get("row") == "unmatched":
            if not r.get("key"):
                raise LedgerError(f"{STATES_FILE.as_posix()} line {i}: unmatched row with no key")
        elif r.get("row") == "recheck":                    # TR2 s.4: a live entry's re-check changed
            if not isinstance(r.get("entry"), int) or not isinstance(r.get("ok"), bool) \
                    or not isinstance(r.get("why"), str):
                raise LedgerError(f"{STATES_FILE.as_posix()} line {i}: a recheck row needs entry, ok and why")
        elif r.get("row") == "window_add":                 # TR2 s.5: a window add asked about, once
            if not r.get("key"):
                raise LedgerError(f"{STATES_FILE.as_posix()} line {i}: window_add row with no key")
        else:
            raise LedgerError(f"{STATES_FILE.as_posix()} line {i}: unknown row kind {r.get('row')!r}")
    return rows


def append_states(base_path, rows: list) -> int:
    """Append verification rows (data/move_ledger_states.jsonl). Only verify()'s
    caller (the nightly run's ledger step) writes them."""
    from .jsonl_log import append_rows
    return append_rows(Path(base_path) / STATES_FILE, rows)


def entries(rows: list, states: list = None) -> list:
    """The entry rows, each with "voided" (the void row or None). With
    `states` (S6), each at its current window: carried() below."""
    voids = {r["entry"]: r for r in rows if r["row"] == "void"}
    voids.update({r["replaces"]: {"row": "void", "entry": r["replaces"], "by": r["entered_by"], "on": r["entered_at"],
                                  "reason": f"replaced by entry {r['id']}", "replaced_by": r["id"]}
                  for r in rows if r["row"] == "entry" and r.get("replaces") is not None})
    out = []
    for r in rows:
        if r["row"] == "entry":
            e = dict(r)
            e["voided"] = voids.get(r["id"])
            out.append(e)
    return carried(out, states) if states is not None else out


def carries_of(entry: dict, states: list) -> list:
    """The entry's carry rows (rule 16), oldest first."""
    return [r for r in states if r.get("row") == "state" and r["entry"] == entry["id"]
            and r["state"] == CARRIED]


def carried(ents: list, states: list) -> list:
    """S6, rule 16: each entry at its CURRENT window -- "window" and
    "window_week" are its latest carry's (else the entry row's own) -- with
    "first_window" / "first_window_week" (the window it was claimed for) and
    "carries" (its carry rows, oldest first; [] for most), and "parsed" without
    the drops its carry rows say are already made ("dropped"; "first_parsed" is
    the entry as posted). The one place a
    carry moves a window: every reader of an entry's window goes through it.
    Copies; idempotent (it always starts from the first window)."""
    out = []
    for e in ents:
        e = dict(e)
        e.setdefault("first_window", e["window"])
        e.setdefault("first_window_week", int(e["window_week"]))
        cs = carries_of(e, states or [])
        e["carries"] = cs
        # C5: his drop already made in Yahoo at the window he was blocked in is done: it's never made again
        e.setdefault("first_parsed", e["parsed"])
        made = [n for c in cs for n in c.get("dropped") or []]
        e["parsed"] = (dict(e["first_parsed"], drop=[n for n in e["first_parsed"]["drop"] if _in(n, made) is None])
                       if made else e["first_parsed"])
        if cs:
            e["window"], e["window_week"] = cs[-1]["window"], int(cs[-1]["window_week"])
        else:
            e["window"], e["window_week"] = e["first_window"], int(e["first_window_week"])
        out.append(e)
    return out


def state_of(entry: dict, states: list) -> str:
    """"void", "pending", "applied", "missing" or "conflict". A carried entry
    (rule 16) is "pending": it is still to apply, at its new window (carried();
    shown_state says "carried")."""
    if entry.get("voided"):
        return "void"
    st = [r for r in states if r.get("row") == "state" and r["entry"] == entry["id"]]
    if not st:
        return "pending"
    return "pending" if st[-1]["state"] == CARRIED else st[-1]["state"]


def shown_state(entry: dict, states: list) -> str:
    """The state as people read it: state_of, but "carried" for an entry whose
    latest row is a carry (the printout, the checklist, the feed)."""
    st = state_of(entry, states)
    r = state_row(entry, states)
    return CARRIED if st == "pending" and r is not None and r["state"] == CARRIED else st


def state_row(entry: dict, states: list) -> Optional[dict]:
    st = [r for r in states if r.get("row") == "state" and r["entry"] == entry["id"]]
    return st[-1] if st else None


# =============================================================================
# the world an entry is checked against
# =============================================================================

@dataclass
class World:
    """Everything the checks read, as of `now` (the league clock). from_base()
    reads it from a league folder; tests build one in memory."""
    now: datetime
    weeks: Dict[int, tuple]                   # {week: (first day, last day)}
    window_close: Callable[[date], datetime]
    managers: List[str]
    rosters: Dict[str, List[str]]             # Yahoo's, now (ROSTERS.json)
    il: Dict[str, List[str]]                  # Yahoo's IL slots, now
    il_week: int
    playerlist: List[str]                     # every Yahoo player (PLAYERLIST)
    universe: List[str]                       # PLAYERLIST + NBA reference + rostered
    tags: Dict[str, str]                      # the latest Yahoo tags (rostered + free agents)
    overrides: List[dict]                     # INJURY_OVERRIDES players
    yahoo_adds: Callable[[object], dict]      # ledger_claims -> {budget week: {manager: [players]}}
    transactions: List[dict]                  # the transaction log
    # IL eligibility (roster_moves.il_eligible_tags: O, OFS, Q, D since 11-16). REQUIRED
    # (H52, Nick 11-17): no ("O", "OFS") default a hand-built World could fall back on
    eligible_tags: tuple
    active_spots: int = 15
    il_slots: int = 2
    budget: int = 3
    deadline: date = date(2027, 3, 4)
    verify_from: date = None
    # S6, rule 16 (verify): the latest tag record a run took in week N's window
    # (tag_records.window_record's row, or None), and the IL slots kept at week
    # N's close ({manager: [names]}, or None when no copy was kept). None (a
    # world built without them) reads as no record: nothing is carried.
    window_tags: Optional[Callable[[int], Optional[dict]]] = None
    close_il: Optional[Callable[[int], Optional[dict]]] = None
    yahoo_max_adds: Optional[int] = None      # roster_moves.yahoo_max_adds_setting (the S6 flag)
    # G3c: the league config's commissioner, the only manager whose window moves are queued
    # for the bot. None (a world built in memory) reads data_loader.COMMISSIONER; neither: raises
    commissioner: Optional[str] = None
    # TR1: config/TRADES.json (pick ownership, and the trades TR1 recorded). Read ONLY for a
    # trade entry with picks (pick_holders, trade_record_of): every other entry, and every
    # world built without it (None), never touches it
    trades_file: Optional[Path] = None
    # TR2 s.5: config/TRANSACTION_RULINGS.json's rulings (transaction_rulings.load_all), so a
    # window add is placed by add_budget_week, the one rule. None reads as no rulings
    rulings: Optional[list] = None
    # C11 (rule 4, Nick 12-21): (player, a time) -> his game's tip when it has started by then that
    # league day, else None. None (a world built without it) reads as no game started
    started: Optional[Callable[[str, datetime], Optional[datetime]]] = None
    _tag_idx: object = field(default=None, repr=False)

    # -- TR1: picks
    def pick_holders(self) -> tuple:
        """({(year, round, original owner): holder} for every pick that changed hands, [the
        draft years the tracker holds, the next first]) through gm_snapshot.draft_picks, the
        one reader of config/TRADES.json's ownership. Raises EntryRefused when the file isn't
        known or won't read."""
        if self.trades_file is None or not Path(self.trades_file).is_file():
            raise EntryRefused("a trade with picks is checked against config/TRADES.json (who holds "
                               "each pick), which isn't on file: python scripts\\state.py pull")
        from . import gm_snapshot
        from .data_loader import CURRENT_SEASON
        base = Path(self.trades_file).resolve().parent.parent
        try:
            dp = gm_snapshot.draft_picks(base, self.managers, CURRENT_SEASON)
        except Exception as e:
            raise EntryRefused(f"config/TRADES.json's pick ownership won't read ({type(e).__name__}: "
                               f"{e})") from None
        own = {}
        for y, d in dp["drafts"].items():
            for x in d["changed_hands"]:
                own[(int(y), int(x["round"]), x["from"])] = x["owner"]
        return own, sorted(int(y) for y in dp["drafts"])

    def trade_record_of(self, entry_id: int) -> Optional[dict]:
        """The config/TRADES.json row TR1 wrote for this ledger entry (trade_record.by_entry),
        or None. Raises LedgerError when the file isn't known (a world built without it)."""
        if self.trades_file is None:
            raise LedgerError("config/TRADES.json is not part of this world (trades_file)")
        p = Path(self.trades_file)
        if not p.is_file():
            return None
        from . import trade_record
        return trade_record.by_entry(json.loads(p.read_text(encoding="utf-8"))).get(int(entry_id))

    # -- the calendar
    def week_of(self, d: date) -> Optional[int]:
        for w, (a, b) in self.weeks.items():
            if a <= d <= b:
                return w
        return None

    def window_day(self, week: int) -> date:
        if week not in self.weeks:
            raise EntryRefused(f"fantasy week {week} is not in the schedule: there is no window for it")
        return self.weeks[week][0]

    def window_open(self, week: int) -> datetime:
        from .league_clock import league_tz
        return datetime.combine(self.window_day(week), WINDOW_OPENS, tzinfo=league_tz())

    def current_week(self) -> int:
        w = self.week_of(self.now.date())
        if w is None:
            raise LedgerError(f"{self.now.date()} is in no fantasy week")
        return w

    # -- tags and IL eligibility (rule 2)
    def tag(self, name: str) -> Optional[str]:
        from .data_loader import PlayerIndex
        if self._tag_idx is None:
            self._tag_idx = PlayerIndex(dict(self.tags or {}))
        return self._tag_idx.get(name)

    def il_eligible(self, name: str, day: date) -> tuple:
        """(eligible, why) at the window (`day`): his Yahoo tag alone
        (tag_il_eligible, rule 2). An injury entry does not count."""
        from . import absence
        tag = self.tag(name)
        if tag_il_eligible(tag, self.eligible_tags):
            return True, f"tagged {absence.normalised_tag(tag)}"
        return False, (f"{name} is tagged {absence.normalised_tag(tag) if tag else 'healthy'} in Yahoo: "
                       f"only {' or '.join(self.eligible_tags)} may go into an IL slot ({day:%a %m-%d}; "
                       "rule 2: Yahoo enforces its own tag)")

    def il_entry_check(self, name: str, day: date) -> tuple:
        """(accepted, why, warning) when an entry is MADE, for the window on
        `day`: an eligible tag -> accepted; no eligible tag but a live injury
        entry keeping him out on `day` -> accepted with the warning (he must be
        tagged by then); neither -> refused. The only place an injury entry is
        read for IL eligibility (task 47)."""
        ok, why = self.il_eligible(name, day)
        if ok:
            return True, why, None
        from .data_loader import PlayerIndex
        from .hub_state import override_out_on
        e = PlayerIndex({o["player_name"]: o for o in self.overrides or []}).get(name)
        w = self.week_of(day)
        if e is not None and w is not None and override_out_on(e, day, w, self.weeks[w][0]):
            return True, f"out under an injury entry on {day:%a %m-%d}", (
                f"IL+{name}: not tagged {'/'.join(self.eligible_tags)} in Yahoo now: he must be by "
                f"Monday's window ({day:%a %m-%d}) or the move fails")
        return False, why[:-1] + f"; no injury entry covers {day:%a %m-%d} either)", None

    def entry_projection(self, name: str):
        """His INJURY_OVERRIDES entry as the roster plan reads it (a
        PlayerProjection's out_weeks and return_date, projections.py: the
        return date only with a return week), for roster_plan's rules; None
        without an entry."""
        from types import SimpleNamespace
        from .data_loader import PlayerIndex
        e = PlayerIndex({o["player_name"]: o for o in self.overrides or []}).get(name)
        if e is None:
            return None
        return SimpleNamespace(player_name=e["player_name"], out_weeks=list(e.get("out_weeks") or []),
                               return_date=e.get("return_date") if e.get("return_week") else None)

    def stash_entry_check(self, name: str, week: int) -> tuple:
        """(eligible, why) for a stash CLAIM when it is made (S5, rule 2 on the
        joining Monday): the plan's rule, roster_plan.out_all_week -- an
        injury entry out for the whole of `week` (entry-as-O) -- the rule
        advice_v2.stash_eligible applies to a chat move and chat_il_eligible to
        rostered players. A tag today is not enough: Monday's tag is unknown
        (AR3 decision 4). At the window the tag alone decides (il_eligible)."""
        from . import absence
        from .roster_plan import out_all_week
        if out_all_week(self.entry_projection(name), int(week)):
            return True, f"out all of week {int(week)} under his injury entry"
        tag = self.tag(name)
        now = (f"; his {absence.normalised_tag(tag)} tag now counts only at the window itself"
               if tag_il_eligible(tag, self.eligible_tags) else "")
        return False, (f"{name} can't go straight into an IL slot as a claim: on the joining Monday "
                       f"(week {int(week)}) a claim's stash must be out for that whole week under an "
                       f"injury entry (rule 2, the plan's rule){now}. Enter his injury first, or write "
                       f"`+{name} -<drop>`")

    def stash_full_text(self, manager: str, name: str, team, week: int, day: date) -> str:
        """The refusal when a stash finds the IL full at its window (S5, Nick
        12-01: the ledger counts only RECORDED activations). Names the occupant
        the plan would bring back there (roster_plan's own availability rule)
        and the entry to post first."""
        from .roster_plan import _available_from
        base = (f"{manager}'s IL slots are full at the {day:%m-%d} window ({', '.join(team.il)}): "
                f"+{name} to IL needs an open slot, counted after that window's recorded activations "
                "(IL- parts)")
        back = [x for x in team.il if _available_from(self.entry_projection(x), int(week), day)]
        if back:
            r = back[0]
            drop = " -<drop>" if len(team.active) >= self.active_spots else ""
            return (base + f". {r} is back by then and the plan would activate him there, but the ledger "
                           f"counts only recorded moves: post his activation first, `{manager} move: "
                           f"IL-{r}{drop}`, then this entry")
        return base + f", and nobody in them is back by then. Write `+{name} -<drop>` instead"

    @classmethod
    def from_base(cls, base_path=".", now: datetime = None, data=None) -> "World":
        """The world from a league folder: ROSTERS.json and IL_SLOTS.json (which
        must be this week's: pull or sync first), PLAYERLIST, the NBA reference,
        the latest tag record, INJURY_OVERRIDES, the transaction log, the
        synced adds. Every one is required."""
        from .league_clock import league_now
        from .data_loader import load_all_data, MANAGERS
        from . import price_lock, tag_records, transaction_log as tlog, transaction_rulings as tr
        from .nba_reference import Reference
        from .roster_plan import load_il_slots, check_against_rosters
        base = Path(base_path)
        now = now or league_now()
        if now.tzinfo is None:
            raise LedgerError("the ledger's clock must be the league clock (aware)")
        data = data or load_all_data(base, current_week=None)
        weeks = {int(w["week"]): (date.fromisoformat(str(w["start_date"])[:10]),
                                  date.fromisoformat(str(w["end_date"])[:10]))
                 for w in data.schedule.get("weeks", [])}
        rosters = {m: list(v) for m, v in data.get_current_rosters().items()}
        il_state = load_il_slots(base, data, now.date())
        check_against_rosters(il_state, rosters)
        tag_row = tag_records.latest(base)
        tags = dict((tag_row.get("tags") or {}).get("rostered") or {})
        fa_tags = (tag_row.get("tags") or {}).get("free_agents")
        if fa_tags is None:
            raise LedgerError(f"the latest tag record ({tag_row.get('run_id')}) has no free-agent "
                              "tags: run the nightly (or python scripts\\state.py pull)")
        tags.update(fa_tags)
        pl_names = [str(n) for n in data.playerlist["player_name"]]
        ref = Reference(base)
        universe = list(dict.keys(ref.index)) + pl_names
        if not (base / tlog.LOG_FILE).is_file():
            raise LedgerError(f"{tlog.LOG_FILE.as_posix()} is missing: python scripts\\state.py pull")
        txs = tlog.transactions(base)
        active, il_n, budget = roster_shape()
        sched = data.schedule

        def yahoo_adds(claims, base=base, sched=sched):
            return tr.adds_by_budget_week(base, sched, ledger=claims)

        nba = data.nba_schedule

        def window_tags(week, base=base, weeks=weeks, nba=nba):
            from .league_clock import league_tz
            day = weeks[int(week)][0]
            return tag_records.window_record(base, day, datetime.combine(day, WINDOW_OPENS, tzinfo=league_tz()),
                                             price_lock.window_close(day, nba))

        def close_il(week, base=base, weeks=weeks, nba=nba):
            from . import closing_line
            if not closing_line.il_close_path(base, week).is_file():
                return None
            got = closing_line.il_at_close(base, int(week), price_lock.window_close(weeks[int(week)][0], nba))
            return {m: list(v) for m, v in (got["blob"].get("slots") or {}).items()}

        rm = _roster_moves()
        if "yahoo_max_adds_setting" not in rm:
            raise LedgerError("league_config.json roster_moves.yahoo_max_adds_setting is missing")
        return cls(now=now, weeks=weeks, window_close=lambda d, nba=nba: price_lock.window_close(d, nba),
                   managers=list(MANAGERS), rosters=rosters,
                   il={m: list(v) for m, v in (il_state.get("slots") or {}).items()},
                   il_week=int(il_state["fantasy_week"]), playerlist=pl_names, universe=universe,
                   tags=tags, overrides=list((data.injury_overrides or {}).get("players", [])),
                   yahoo_adds=yahoo_adds, transactions=txs, active_spots=active, il_slots=il_n,
                   budget=budget, deadline=trade_deadline(), eligible_tags=il_eligible_tags(),
                   verify_from=verify_from(), window_tags=window_tags, close_il=close_il,
                   yahoo_max_adds=int(rm["yahoo_max_adds_setting"]), commissioner=commissioner(),
                   trades_file=base / "config" / "TRADES.json", rulings=tr.load_all(base, sched),
                   started=started_games(nba, lambda n: ref.team_for(n)[0]))


def started_games(nba_schedule: dict, nba_team: Callable[[str], Optional[str]]) -> Callable:
    """C11: World.started from the season's NBA schedule: (player, now) -> his team's tip that league
    day when it has passed, else None (no game, not yet, or his NBA team isn't known: Yahoo's own page
    then decides). The tips are price_lock's, the one reader of tip times."""
    from . import price_lock
    from .league_clock import league_tz

    def started(name: str, now: datetime) -> Optional[datetime]:
        team = nba_team(name)
        if not team:
            return None
        now = now.astimezone(league_tz())
        his = [g for g in (nba_schedule or {}).get("games", [])
               if str(team).upper() in (str(g.get("home") or "").upper(), str(g.get("away") or "").upper())]
        first = price_lock.first_tip(now.date(), {"games": his})
        return first if first is not None and now >= first else None
    return started


STARTED_TEXT = "{n}'s game has started: Yahoo can't drop him until tomorrow, after this window has closed (rule 4)"
TRADE_STARTED_TEXT = ("{n}'s game has started: Yahoo can't approve a trade he is in until tomorrow, after this "
                      "window has closed (rule 13)")


# =============================================================================
# the window: an entry's effect, in the checklist's order
# =============================================================================

# THE ORDER OF A WINDOW, WRITTEN ONCE (FX2, 12-23; BUG_HUNT_C C6 and C9). Every reader takes it from
# here: simulate (the ledger's checks), window_plan (the checklist), and the bot (yahoo_bot imports
# CHECKLIST_ORDER and UNBLOCK_ORDER). The roster plan (roster_plan._apply_known) applies the same
# moves team by team and counts the slots only at the end, so any week this order can make, it can.
#   1. the phases, in this order. A drop of a player who sits in an IL slot comes before the IL
#      placements: it opens the slot (C6);
#   2. a line waits for the lines it depends on, whatever their phase (_edges): a claim's drop and its
#      add wait for the drop that frees the player it adds (C1, C9), a drop of a claimed player waits
#      for him to join (rule 12), and an entry's own drops come before its add;
#   3. a team blocked by a healthy player in an IL slot (rule 3) makes the lines that clear the slot
#      first (UNBLOCK_ORDER; unblock_plan).
# "il_swap" is the checklist's own name for a placement and an activation that trade one slot.
CHECKLIST_ORDER = ("drop_from_il", "il_place", "il_swap", "drop", "trade", "add", "drop_after_join",
                   "il_activate", "add_il")
UNBLOCK_ORDER = ("drop_from_il", "drop", "il_swap", "il_activate")
PHASES = tuple(p for p in CHECKLIST_ORDER if p != "il_swap")
DROP_PHASES = ("drop_from_il", "drop", "drop_after_join")
JOIN_PHASES = ("add", "add_il")
OWN_PHASES = DROP_PHASES + ("il_place", "il_activate")          # what a team does to a player it has
PHASE_TEXT = {"drop_from_il": "drops of players in an IL slot", "il_place": "IL placements", "drop": "drops",
              "trade": "trades", "add": "adds",
              "drop_after_join": "drops of players who join in this window (rule 12)",
              "il_activate": "IL activations",
              "add_il": "adds straight into an open IL slot (stashes; after the activations)"}
# A problem of the ENTRY alone, not of its team's order: the entry isn't made and the team goes on
# (C1, C11). Every other code stops the team (Nick orders it).
ENTRY_CODES = ("not_free", "not_joining", "started")


def _team_of(x: dict) -> str:
    return x["manager"] if "manager" in x else x["team"]


def _leaving(x: dict) -> list:
    """The players a part (simulate's) or a checklist line sends to the free agents."""
    if x["phase"] in DROP_PHASES or x["phase"] == "trade_drop":
        return [x["player"]]
    return list(x.get("with_drop") or []) if x["phase"] == "trade" else []


def depends(items: list) -> dict:
    """{index: [index it waits for]} over one window's parts or lines, in entry order: what each add or
    drop needs done first about the SAME player -- an add of a player an earlier entry drops (rule 11),
    a drop of a player an earlier entry adds (rule 12). The last such earlier entry only. Names through
    PlayerIndex (_same)."""
    seq = {}
    for x in items:
        seq.setdefault(x["entry"], len(seq))
    out = {}
    for j, q in enumerate(items):
        if q["phase"] not in JOIN_PHASES + DROP_PHASES:
            continue
        prev = [i for i, p in enumerate(items) if seq[p["entry"]] < seq[q["entry"]]
                and any(_same(n, q["player"]) for n in
                        (_leaving(p) or ([p["player"]] if p["phase"] in JOIN_PHASES else [])))]
        if prev:
            last = max(prev, key=lambda i: (seq[items[i]["entry"]], i))
            if (items[last]["phase"] in JOIN_PHASES) != (q["phase"] in JOIN_PHASES):
                out[j] = [last]
    return out


def _edges(items: list) -> tuple:
    """(needs, room): {index: set(indexes that come first)}. needs: depends(), and a claim's own drops
    wait for what its add waits for (C1: no drop before its add can happen). room: the order alone: the
    same team's parts that open the spot or the slot a later one takes, and an earlier entry's part on the
    same player (activated, then dropped). Every edge runs from an earlier entry to a
    later one, or inside one entry in a fixed order, so without unblock lines there is no circle."""
    seq = {}
    for x in items:
        seq.setdefault(x["entry"], len(seq))
    needs, room = {}, {}
    for j, ps in depends(items).items():
        needs.setdefault(j, set()).update(ps)
        if items[j]["phase"] in JOIN_PHASES:
            for k, r in enumerate(items):
                if r["entry"] == items[j]["entry"] and r["phase"] in DROP_PHASES:
                    needs.setdefault(k, set()).update(ps)
    frees = DROP_PHASES + ("il_place",)
    takes = JOIN_PHASES + ("il_activate",)
    for i, a in enumerate(items):
        for j, b in enumerate(items):
            if i == j or _team_of(a) != _team_of(b) or a.get("swapped") or b.get("swapped"):
                continue
            if a.get("unblock") or b.get("unblock"):          # rule 3: the clearing lines come first
                if a.get("unblock") and (not b.get("unblock") or UNBLOCK_ORDER.index(a["phase"])
                                         < UNBLOCK_ORDER.index(b["phase"])):
                    room.setdefault(j, set()).add(i)
                continue
            if seq[a["entry"]] > seq[b["entry"]]:
                continue
            pa, pb = a["phase"], b["phase"]
            if seq[a["entry"]] < seq[b["entry"]] and pa in OWN_PHASES and pb in OWN_PHASES \
                    and _same(a["player"], b["player"]):
                room.setdefault(j, set()).add(i)
            if (pa in frees and pb in takes and not (pb == "il_activate" and pa == "il_place")) \
                    or (pa == "drop_from_il" and pb == "il_place") or (pa == "il_activate" and pb == "add_il"):
                room.setdefault(j, set()).add(i)
    return needs, room


def in_order(items: list, key) -> tuple:
    """`items` (one window's parts or lines, in entry order) in the order they are made: by `key`, each
    after everything it waits for (_edges). ([index, ...], needs, room, the indexes left in a circle)."""
    needs, room = _edges(items)
    todo = sorted(range(len(items)), key=lambda i: (key(items[i]), i))
    done, out = set(), []
    while todo:
        i = next((i for i in todo if (needs.get(i, set()) | room.get(i, set())) <= done), None)
        if i is None:
            break
        todo.remove(i)
        done.add(i)
        out.append(i)
    return out, needs, room, todo


def is_open(world: World, entry: dict) -> bool:
    """Its window has not closed yet (it can still be applied)."""
    return world.now < world.window_close(date.fromisoformat(entry["window"]))


def live(world: World, ents: list, states: list) -> list:
    """Pending, unvoided entries whose window is still open, in entry order;
    a carried entry (rule 16) at its new window (carried)."""
    return [e for e in carried(ents, states) if state_of(e, states) == "pending" and is_open(world, e)]


def _parts(e: dict) -> list:
    """[(phase, manager, player, other manager)] for one entry (phase "drop"
    is decided later between drop / drop_after_join). TR2: a trade's drops that ride with
    it are phase "trade_drop" (the dropping manager, the player, the other side): applied
    with the trade (simulate), matched to Yahoo's drop (verify), a drop for the plan
    (known_moves), never a checklist line of their own."""
    p = e["parsed"]
    if e["kind"] == "trade":
        a, b = p["sides"]
        return ([("trade", a["manager"], n, b["manager"]) for n in a["gets"]]
                + [("trade", b["manager"], n, a["manager"]) for n in b["gets"]]
                + [("trade_drop", s["manager"], n, o["manager"])
                   for s, o in ((a, b), (b, a)) for n in s.get("drops") or []])
    m = p["manager"]
    return ([("il_place", m, n, None) for n in p["il_place"]] + [("drop", m, n, None) for n in p["drop"]]
            + [("add", m, n, None) for n in p["add"]] + [("il_activate", m, n, None) for n in p["il_activate"]]
            + [("add_il", m, n, None) for n in p.get("add_il") or []])


def _stash_dropped(parts: list) -> None:
    """Rule 12 for a stash: a stash claim whose player the same manager drops
    in the window he joins in never takes the IL slot -- he joins and leaves
    as an ordinary claimed add. Re-labels such "add_il" parts "add", in place
    ([{"phase", "manager", "player"}])."""
    for x in parts:
        if x["phase"] == "add_il" and any(y["phase"] == "drop" and y["manager"] == x["manager"]
                                          and _same(y["player"], x["player"]) for y in parts):
            x["phase"] = "add"


class _Team:
    """One team's active and IL names as a window applies. S3 (11-29's
    "Nickeil" lesson): a ledger name and a roster name may be spelled two ways,
    so every look-up goes through PlayerIndex (_in) and returns the roster's
    own spelling; nothing here compares names with == or `in`."""

    def __init__(self, active, il):
        self.active = list(active)
        self.il = list(il)

    def in_active(self, n):
        """The active list's spelling of n, or None."""
        return _in(n, self.active)

    def in_il(self, n):
        """The IL list's spelling of n, or None."""
        return _in(n, self.il)

    def has(self, n):
        return self.in_active(n) is not None or self.in_il(n) is not None

    def take(self, n):
        """Remove n from whichever list holds him; his spelling there."""
        hit = self.in_il(n)
        if hit is not None:
            self.il.remove(hit)
            return hit
        hit = self.in_active(n)
        self.active.remove(hit)
        return hit


def _start(world: World) -> dict:
    out = {}
    for m in world.managers:
        il = list(world.il.get(m, []))
        out[m] = _Team([n for n in world.rosters.get(m, []) if n not in il], il)
    return out


def simulate(world: World, ents: list, upto_week: int, *, strict: set, check_day=None,
             at_entry: bool = False) -> dict:
    """Apply `ents` (live entries, in entry order) window by window up to
    `upto_week`, each window in the checklist's order (CHECKLIST_ORDER, with a
    part after everything it waits for: in_order). Parts of entries in `strict`
    get every check (IL eligibility on the window day, room, presence); a part of any other entry that is
    already reflected in Yahoo's roster (applied before the sync caught up) is
    skipped, and one that can no longer apply is noted, never raised.

    C1 (12-23): an entry whose added player is still on another team when its
    turn comes (nobody's applied drop frees him) is not applied AT ALL, its drop
    included: strict, a "not_free" problem of the entry alone; else a note. C11:
    the same for a strict entry that drops a player whose game has started
    ("started"), on the window day itself. Neither stops the team (ENTRY_CODES).

    at_entry: an entry being made (make_entry): IL eligibility by
    World.il_entry_check (an injury entry is accepted with a warning), a
    stash's by World.stash_entry_check (out the whole joining week under an
    injury entry); otherwise by the tag alone, World.il_eligible (task 47).

    Returns {"teams": {m: _Team}, "lines": {week: [line]}, "problems":
    [(entry id, manager, reason)], "notes": [...], "warnings": [(entry id,
    manager, warning)], "broken": [each problem's {"entry", "manager", "phase",
    "player", "other", "code"}, in problems' order] (GM6: plain_why's words)}."""
    teams = _start(world)
    lines, problems, notes, warnings = {}, [], [], []
    broken = []                                    # GM6: each problem's part and a code, in problems' order
    windows = sorted({int(e["window_week"]) for e in ents if int(e["window_week"]) <= upto_week})
    for w in windows:
        day = world.window_day(w)
        wk = [e for e in ents if int(e["window_week"]) == w]
        parts = []
        for e in wk:
            for ph, m, n, other in _parts(e):
                parts.append({"phase": ph, "manager": m, "player": n, "other": other, "entry": e["id"],
                              "strict": e["id"] in strict})
        _stash_dropped(parts)
        claimed_here = [(x["manager"], x["player"]) for x in parts if x["phase"] == "add"]
        for x in parts:
            if x["phase"] == "drop" and not teams[x["manager"]].has(x["player"]) \
                    and any(m_ == x["manager"] and _same(n_, x["player"]) for m_, n_ in claimed_here):
                x["phase"] = "drop_after_join"
            elif x["phase"] == "drop" and teams[x["manager"]].in_il(x["player"]) is not None and not any(
                    y["phase"] == "il_activate" and y["manager"] == x["manager"] and _same(y["player"], x["player"])
                    for y in parts):
                x["phase"] = "drop_from_il"           # C6: it opens his slot, before the placements
        waits = {parts[j]["entry"] for j in depends(parts) if parts[j]["phase"] in JOIN_PHASES}
        # an IL swap: placement and activation for one team with no open slot
        out_lines = []
        stopped = {}
        skip, looked = set(), set()                   # C1, C11: entries not made at all; entries looked at

        def problem(x, why, code, player=None):
            problems.append((x["entry"], x["manager"], why))
            broken.append({"entry": x["entry"], "manager": x["manager"], "phase": x["phase"],
                           "player": player or x["player"], "other": x.get("other"), "code": code})
            if code in ENTRY_CODES:
                skip.add(x["entry"])
            else:
                stopped.setdefault(x["manager"], why)

        def not_free(x):
            """C1: (the entry's add part, the team that still has him), or None. Asked once an entry, at
            its first drop or add: every drop it waits for has been applied by then (in_order)."""
            for y in parts:
                if y["entry"] == x["entry"] and y["phase"] in JOIN_PHASES:
                    o = next((o for o in world.managers if o != y["manager"] and teams[o].has(y["player"])), None)
                    if o is not None:
                        return y, o
            return None

        def tipped(x):
            """C11: a player this part's entry drops (or trades) whose game has started today."""
            if world.started is None or world.now.date() != day:
                return None
            names = ([y["player"] for y in parts if y["entry"] == x["entry"]] if x["phase"] in ("trade", "trade_drop")
                     else [x["player"]])
            return next((n_ for n_ in names if world.started(n_, world.now) is not None), None)

        swaps = {}
        for m in world.managers:
            pl = [x for x in parts if x["manager"] == m and x["phase"] == "il_place"]
            ac = [x for x in parts if x["manager"] == m and x["phase"] == "il_activate"]
            # C6: a slot opened by a drop of its occupant is free too; one opened by a drop that itself
            # waits is that entry's own placement's, and no swap
            opens = [x["entry"] for x in parts if x["manager"] == m and x["phase"] == "drop_from_il"]
            free = world.il_slots - len(teams[m].il) + sum(1 for e_ in opens if e_ not in waits)
            pl = [x for x in pl if not (x["entry"] in opens and x["entry"] in waits)]
            for p_, a_ in zip(pl[max(0, free):], ac):
                swaps[id(p_)] = a_
                a_["swapped"] = True
        # TR2: a trade's riding drops are applied in the trade phase, after its players
        rank = {ph: i for i, ph in enumerate(PHASES)}
        rank["trade_drop"] = rank["trade"]
        turn = in_order(parts, lambda x: rank[x["phase"]])[0]
        if len(turn) != len(parts):
            raise LedgerError(f"the {day:%m-%d} window's parts wait on each other in a circle")   # _edges: can't
        for x in [parts[i] for i in turn]:
            ph = "trade" if x["phase"] == "trade_drop" else x["phase"]
            m, n = x["manager"], x["player"]
            t = teams[m]
            if x.get("swapped"):
                continue                                  # done with its placement
            if (m in stopped and x["strict"]) or x["entry"] in skip:
                continue
            if ph in DROP_PHASES + JOIN_PHASES and x["entry"] not in looked:      # C1
                looked.add(x["entry"])
                nf = not_free(x)
                if nf is not None:
                    y, o = nf
                    if x["strict"]:
                        problem(y, f"{y['player']} is on {o}'s roster as of the {day:%m-%d} window: {m} can't add "
                                   "him, so nothing of this entry is made", "not_free")
                        broken[-1]["other"] = o
                    else:
                        skip.add(x["entry"])
                        notes.append(f"entry {x['entry']}: +{y['player']} skipped, still on {o}'s roster")
                    continue
            if x["strict"] and ph in DROP_PHASES + ("trade",) and t.has(n) == (ph != "trade"):      # C11
                who = tipped(x)
                if who is not None:
                    problem(x, (TRADE_STARTED_TEXT if ph == "trade" else STARTED_TEXT).format(n=who), "started", who)
                    continue
            if x["phase"] == "trade_drop":               # TR2: with the trade; no line of its own
                if not t.has(n):
                    if x["strict"]:
                        problem(x, f"{n} is not on {m}'s roster as of the {day:%m-%d} window (his drop "
                                   "rides with the trade)", "not_on_roster")
                    else:
                        notes.append(f"entry {x['entry']}: {m}'s drop of {n} with the trade skipped, "
                                     "not on his roster")
                    continue
                t.take(n)
                continue
            label = {"entry": x["entry"], "team": m, "player": n, "phase": ph}
            if ph == "il_place":
                if t.in_il(n) is not None:
                    if x["strict"] and at_entry:                    # else done already (Nick, 12-28)
                        problem(x, f"{n} is already in an IL slot ({m}'s IL: {', '.join(t.il)})", "in_il")
                    continue
                if t.in_active(n) is None:
                    if x["strict"]:
                        problem(x, f"{n} is not on {m}'s roster as of the {day:%m-%d} window", "not_on_roster")
                    else:
                        notes.append(f"entry {x['entry']}: IL+{n} skipped, not on {m}'s roster")
                    continue
                if x["strict"]:
                    if at_entry:
                        ok, why, warn = world.il_entry_check(n, check_day or day)
                        if ok and warn:
                            warnings.append((x["entry"], m, warn))
                    else:
                        ok, why = world.il_eligible(n, check_day or day)
                    if not ok:
                        problem(x, why, "not_eligible")
                        continue
                sw = swaps.get(id(x))
                if sw is not None and not at_entry and t.in_active(sw["player"]) is not None:
                    sw = None                             # he is active already: his half is done (12-28)
                if sw is None and len(t.il) >= world.il_slots:
                    if x["strict"]:
                        problem(x, f"{m}'s IL slots are full ({', '.join(t.il)}): IL+{n} needs an "
                                   "open slot, or an activation in the same window (a swap)", "il_full")
                    continue
                if sw is not None:
                    back = t.in_il(sw["player"])
                    if back is None:
                        if x["strict"]:
                            problem(x, f"{sw['player']} is not in {m}'s IL slot ({', '.join(t.il)})", "not_in_il",
                                    sw["player"])
                        continue
                    t.il.remove(back)
                    t.active.append(back)
                    label.update(phase="il_swap", player=n, other=sw["player"])
                t.il.append(t.take(n))
            elif ph in DROP_PHASES:
                if not t.has(n):
                    if x["strict"]:
                        problem(x, f"{n} is not on {m}'s roster as of the {day:%m-%d} window", "not_on_roster")
                    else:
                        notes.append(f"entry {x['entry']}: -{n} skipped, not on {m}'s roster")
                    continue
                t.take(n)
            elif ph == "trade":
                giver = teams[x["other"]]
                if t.has(n) and not giver.has(n):
                    notes.append(f"entry {x['entry']}: {n} is already {m}'s")
                    continue
                if giver.in_il(n) is not None:
                    problem(x, f"{n} is in {x['other']}'s IL slot: trading an IL player is not "
                               "modelled -- ask before entering it", "traded_from_il")
                    continue
                if giver.in_active(n) is None:
                    problem(x, f"{n} is not on {x['other']}'s roster as of the {day:%m-%d} window", "not_givers")
                    continue
                t.active.append(giver.take(n))
                label["other"] = x["other"]
                # TR2: the trade line carries the drops riding with it (his first line only)
                dr = [y["player"] for y in parts if y["phase"] == "trade_drop" and y["entry"] == x["entry"]
                      and y["manager"] == m]
                if dr and not any(o.get("entry") == x["entry"] and o.get("team") == m and o.get("with_drop")
                                  for o in out_lines):
                    label["with_drop"] = dr
            elif ph == "add":
                if t.has(n):
                    if x["strict"]:
                        problem(x, f"{n} is already on {m}'s roster", "on_roster")
                    continue
                t.active.append(n)
                if len(t.active) > world.active_spots and x["strict"]:
                    t.active.pop()                      # the add just appended (S3: no name look-up)
                    problem(x, f"{m}'s roster is full ({world.active_spots} active at the "
                               f"{day:%m-%d} window); add a drop (-Player) or an IL placement "
                               "(IL+Player)", "roster_full")
                    continue
            elif ph == "il_activate":
                back = t.in_il(n)
                if back is None:
                    if x["strict"] and (at_entry or t.in_active(n) is None):      # else done already (12-28)
                        problem(x, f"{n} is not in {m}'s IL slot ({', '.join(t.il) or 'empty'})", "not_in_il")
                    continue
                t.il.remove(back)
                t.active.append(back)
                if len(t.active) > world.active_spots and x["strict"]:
                    t.active.remove(back)
                    t.il.append(back)
                    problem(x, f"{m}'s active roster is full at the {day:%m-%d} window: IL-{n} "
                               "needs a drop (-Player)", "roster_full")
                    continue
            elif ph == "add_il":
                # S5: a stash -- straight into an IL slot open AFTER this window's activations
                # (the IL- parts recorded for it; Nick 12-01: recorded slots only), no drop
                if t.has(n):
                    if x["strict"]:
                        problem(x, f"{n} is already on {m}'s roster", "on_roster")
                    continue
                if x["strict"]:
                    if at_entry:
                        ok, why = world.stash_entry_check(n, w)
                    else:
                        ok, why = world.il_eligible(n, check_day or day)
                    if not ok:
                        problem(x, why, "not_eligible")
                        continue
                if len(t.il) >= world.il_slots:
                    if x["strict"]:
                        problem(x, world.stash_full_text(m, n, t, w, day), "il_full")
                    else:
                        notes.append(f"entry {x['entry']}: +{n} to IL skipped, {m}'s IL slots are full "
                                     f"({', '.join(t.il)})")
                    continue
                t.il.append(n)
            out_lines.append(label)
        for m, t in teams.items():
            if len(t.active) > world.active_spots:
                notes.append(f"{m} has {len(t.active)} active after the {day:%m-%d} window")
        lines[w] = {"lines": out_lines, "stopped": stopped}
    return {"teams": teams, "lines": lines, "problems": problems, "notes": notes, "warnings": warnings,
            "broken": broken}


# =============================================================================
# the coming week's free-agent pool (rules 10-11) and the add budget (rule 7)
# =============================================================================

def pool(world: World, ents: list) -> dict:
    """{free agent: None, or the entry id that dropped him}. Yahoo's free
    agents now (PLAYERLIST minus every roster) minus every live claim, plus
    every live chat drop, in entry order."""
    from .data_loader import roster_index
    rostered = roster_index(world.rosters)
    out = {n: None for n in world.playerlist if n not in rostered}
    for e in ents:
        for ph, m, n, _ in _parts(e):
            if ph in ("add", "add_il"):
                out.pop(_in(n, out) or n, None)
            elif ph in ("drop", "trade_drop"):             # TR2: one riding with a trade too
                out.pop(_in(n, out) or n, None)
                out[n] = e["id"]
    return out


def reserved_by(ents: list, name: str) -> Optional[dict]:
    hit = None
    for e in ents:
        for ph, m, n, _ in _parts(e):
            if ph in ("add", "add_il") and _same(n, name):
                hit = e
            elif ph in ("drop", "trade_drop") and _same(n, name):
                hit = None
    return hit


def budget_claims(ents: list) -> list:
    """Every unvoided claim, for transaction_rulings.add_budget_week's
    `ledger` argument: [{"manager", "player", "window", "claim_week", "entry"}].
    A claim is matched to the Yahoo add that applies it by manager, player and
    the Yahoo date = its window day."""
    out = []
    for e in ents:
        if e.get("voided") or e["kind"] != "move":
            continue
        for n in entry_adds(e["parsed"]):                 # S5: a stash is an add like any claim
            out.append({"manager": e["parsed"]["manager"], "player": n, "window": e["window"],
                        "claim_week": int(e["claim_week"]), "entry": e["id"]})
    return out


def _yahoo_added(world: World, claim: dict) -> bool:
    """The Yahoo add applying `claim` is in the log (on its window day, to its team)."""
    return claim_in_log(world.transactions, claim)


def claim_in_log(transactions, claim: dict) -> bool:
    """The Yahoo add applying `claim` ({"manager", "player", "window"}) is in
    `transactions` (the transaction log): made on its window day, to its team.
    A claim applied in Monday's window is pending until the night's
    verification, so a counter that adds pending claims to Yahoo's must skip
    these (adds_used here; the hub's moves by budget week)."""
    for t in transactions:
        if t["league_day"] != claim["window"]:
            continue
        for p in t["players"]:
            if p["action"] == "add" and (p["to"] or {}).get("manager") == claim["manager"] \
                    and _same(p["name"], claim["player"]):
                return True
    return False


def adds_used(world: World, ents: list, states: list, week: int) -> dict:
    """{manager: [players]} counted against budget week `week` by the ledger's
    rule: Yahoo's adds (claims matched to their claim week) plus every claim of
    that week not yet in Yahoo (pending; a claim is used once posted, rule 12).
    A carried claim (rule 16) is matched at its new window: once, in its claim week."""
    ents = carried(ents, states)
    claims = budget_claims(ents)
    counted = world.yahoo_adds(claims).get(week, {})
    out = {m: list(v) for m, v in counted.items()}
    for c in claims:
        e = next(x for x in ents if x["id"] == c["entry"])
        if c["claim_week"] != week or state_of(e, states) != "pending" or _yahoo_added(world, c):
            continue
        out.setdefault(c["manager"], []).append(c["player"])
    return out


# =============================================================================
# an entry
# =============================================================================

def _parse_at(text: str) -> datetime:
    from .league_clock import league_tz
    try:
        dt = datetime.strptime(text.strip(), "%Y-%m-%d %H:%M")
    except ValueError:
        raise EntryRefused(f"--at {text!r}: write 'YYYY-MM-DD HH:MM' (Pacific, the league clock)") from None
    return dt.replace(tzinfo=league_tz())


def resolve(world: World, parsed: dict, coming: dict) -> dict:
    """The parsed entry with full names. Adds resolve among every NBA player;
    drops and IL parts among the manager's roster as of the coming window
    (then, failing that, among every player, to say whose he is); a trade's
    players among the other side's roster."""
    def on_roster(typed, m, what):
        t = coming[m]
        try:
            return resolve_name(typed, t.active + t.il, f"({what}, {m}'s roster)")
        except NameUnknown:
            who = resolve_name(typed, world.universe, f"({what})")
            raise EntryRefused(f"{who} is not on {m}'s roster as of the coming window") from None

    if parsed["kind"] == "trade":
        a, b = parsed["sides"]
        out = {"kind": "trade", "sides": [
            {"manager": a["manager"], "gets": [on_roster(n, b["manager"], f"{a['manager']} gets")
                                               for n in a["gets"]]},
            {"manager": b["manager"], "gets": [on_roster(n, a["manager"], f"{b['manager']} gets")
                                               for n in b["gets"]]}]}
        if "picks" in a:                                # TR1: the picks, as parsed (owner written)
            for s, src in zip(out["sides"], (a, b)):
                s["picks"] = list(src["picks"])
        for s, src in zip(out["sides"], (a, b)):        # TR2: the drops that ride with it, his own players
            if "drops" in src:
                s["drops"] = [on_roster(n, src["manager"], f"{src['manager']} drops, with the trade")
                              for n in src["drops"]]
        return out
    m = parsed["manager"]
    out = {"kind": "move", "manager": m,
           "add": [resolve_name(n, world.universe, "(+add)") for n in parsed["add"]],
           "drop": [], "il_place": [], "il_activate": []}
    if parsed.get("add_il"):                            # S5: a stash
        out["add_il"] = [resolve_name(n, world.universe, "(+add to IL)") for n in parsed["add_il"]]
    for kind in ("drop", "il_place", "il_activate"):
        for n in parsed[kind]:
            # rule 12: a claimed player may be dropped before he joins
            pend = [c for c in coming.get("_claims", {}).get(m, [])]
            try:
                out[kind].append(on_roster(n, m, PART_LABEL[kind]))
            except EntryRefused:
                if kind == "drop" and pend:
                    out[kind].append(resolve_name(n, pend, f"(-drop, {m}'s pending claims)"))
                else:
                    raise
    names = [x for k in ("add", "drop", "il_place", "il_activate", "add_il") for x in out.get(k) or []]
    if any(_same(a, b) for i, a in enumerate(names) for b in names[i + 1:]):
        raise EntryRefused("the same player is named twice in one entry")
    return out


def pool_checks(world: World, lv: list, adds: list) -> list:
    """Each added player is in the coming week's pool (rules 10-11): the checks' lines, or
    EntryRefused (reserved by a chat claim, rostered, not in PLAYERLIST, not a free agent).
    make_entry and a queued window move (G3c) both check through here."""
    from .data_loader import roster_index
    checks = []
    fa = pool(world, lv)
    rostered = roster_index(world.rosters)
    for n in adds:
        hit = _in(n, fa)
        if hit is not None:
            dropped_by = fa[hit]
            checks.append(f"{n} is in the coming week's pool"
                          + (f" (dropped in the chat, entry {dropped_by})" if dropped_by else ""))
            continue
        r = reserved_by(lv, n)
        if r is not None:
            if r.get("gm"):                         # GM4: the receipt that reserved him
                t = datetime.fromisoformat(r["claimed_at"])
                hm = f"{t:%I:%M %p}".lstrip("0")
                raise EntryRefused(f"{n} was claimed by {r['parsed']['manager']} at {hm} on "
                                   f"{t:%a %m-%d} (GM #{r['gm']}; rule 10)")
            raise EntryRefused(f"{n} is reserved: {r['parsed']['manager']} claimed him "
                               f"(entry {r['id']}, {r['claimed_at'][:16].replace('T', ' ')}; rule 10)")
        owner = rostered.get(n)
        if owner is not None:
            raise EntryRefused(f"{n} is on {owner}'s roster")
        if _in(n, world.playerlist) is None:
            raise EntryRefused(f"{n} is not in data/PLAYERLIST.xlsx (Yahoo's player list): the "
                               "engine cannot place or price him; refetch PLAYERLIST or ask")
        raise EntryRefused(f"{n} is not a free agent for the coming week")
    return checks


def after_checks(world: World, sim_ents: list, new: dict, full: dict, ww: int, wday: date, *,
                 at_entry: bool = True, check_day: date = None) -> tuple:
    """The roster after window `ww` with `new` applied (rules 1-3, 15): (the simulation, the
    checks' lines, the warnings), or EntryRefused. make_entry and a queued window move (G3c)
    both check through here."""
    after = simulate(world, sim_ents, ww, strict={new["id"]}, at_entry=at_entry, check_day=check_day)
    mine = [p for p in after["problems"] if p[0] == new["id"]]
    if mine:
        raise EntryRefused(mine[0][2])
    touched_ = [full["manager"]] if full["kind"] == "move" else [s["manager"] for s in full["sides"]]
    for m, t in after["teams"].items():
        if len(t.active) > world.active_spots or len(t.il) > world.il_slots:
            if m in touched_:
                raise EntryRefused(f"{m} would have {len(t.active)} active and {len(t.il)} IL after "
                                   f"the {wday:%m-%d} window ({world.active_spots} and "
                                   f"{world.il_slots} allowed): enter the drop first")
    checks = []
    for m in touched_:
        t = after["teams"][m]
        checks.append(f"{m} after the {wday:%m-%d} window: {len(t.active)} active, {len(t.il)} IL")
    warns = [w_ for eid, _m, w_ in after["warnings"] if eid == new["id"]]
    return after, checks, warns


def pick_checks(world: World, full: dict, lv: list) -> list:
    """TR1: a trade's picks at entry (LEAGUE_RULES "Traded draft picks"): a draft from the next
    on that the pick tracker holds; a live round (a keeper round can't be traded); each pick
    held by the side giving it, per config/TRADES.json AFTER every live trade entry not yet
    recorded there (two pending trades can't send one pick); the receiving side never already
    holds it. Returns the check lines; raises EntryRefused with the rule's words."""
    from . import draft_history as DH
    from .data_loader import CURRENT_SEASON
    from .gm_trade import ordinal
    own, drafts = world.pick_holders()
    nxt = int(str(CURRENT_SEASON)[:4]) + 1
    for e in lv:                                       # earlier live trades, not yet in the file
        if e["kind"] != "trade" or not trade_picks(e["parsed"]):
            continue
        if world.trade_record_of(e["id"]) is not None:
            continue
        for getter, _giver, lab in trade_picks(e["parsed"]):
            y, r, o = _pick_label(lab)
            own[(y, r, o)] = getter
    out, beyond = [], []
    for getter, giver, lab in trade_picks(full):
        y, r, orig = _pick_label(lab)
        if y < nxt:
            raise EntryRefused(f"{lab}: the {y} draft is already made; its picks can't be traded")
        if y not in drafts:
            raise EntryRefused(f"{lab}: the league's pick tracker (config/TRADES.json) holds the "
                               f"{', '.join(map(str, drafts))} drafts, not {y}")
        season = f"{y}-{(y + 1) % 100:02d}"
        live_n = int(DH.live_rounds(season))
        if not 1 <= r <= live_n:
            raise EntryRefused(f"{lab}: keeper rounds can't be traded (LEAGUE_RULES): the {y} draft has "
                               f"{live_n} live rounds, and round {r} holds keepers")
        h = own.get((y, r, orig), orig)
        if h == getter:
            raise EntryRefused(f"{lab}: {getter} already holds {orig}'s {y} {ordinal(r)}, so he can't get "
                               "it in this trade (a pick is sent by the side that holds it)")
        if h != giver:
            raise EntryRefused(f"{lab}: {giver} doesn't hold {orig}'s {y} {ordinal(r)}: {h} does "
                               "(config/TRADES.json, with the pending trade entries)")
        out.append(f"{lab}: held by {giver}, to {getter}")
        if y > nxt:
            beyond.append(lab)
    lines = ["picks: " + "; ".join(out) + " (config/TRADES.json; equal numbers each way in each draft; live rounds)"]
    if beyond:
        lines.append(f"{', '.join(beyond)}: a draft beyond the next ({nxt}): agreed in the chat only, so "
                     "Yahoo's trade won't carry it (recorded in config/TRADES.json with the trade)")
    return lines


def _pick_label(lab: str) -> tuple:
    """(year, round, original owner) of a "2027 3rd (Nick)" label (trade_record's reader)."""
    from .trade_record import parse_label
    return parse_label(lab)


def _stands_in(old: dict, new: dict) -> bool:
    """Does move entry `new` settle everything the broken plan `old` was for, so it can take its place? The same
    manager and window; the same claims, in the same budget week (a claim stands, rule 12: it is never dropped
    or swapped for another this way); every drop he posted; and every player he was bringing up from IL
    brought up or dropped."""
    a, b = old["parsed"], new["parsed"]
    if old["kind"] != "move" or new["kind"] != "move" or a["manager"] != b["manager"] \
            or int(old["window_week"]) != int(new["window_week"]):
        return False
    was, now_ = entry_adds(a), entry_adds(b)
    if len(was) != len(now_) or any(_in(n, now_) is None for n in was) \
            or (was and int(old["claim_week"]) != int(new["claim_week"])):
        return False
    return (bool(was) or bool(a["il_activate"])) and all(_in(n, b["drop"]) is not None for n in a["drop"]) \
        and all(_in(n, b["il_activate"]) is not None or _in(n, b["drop"]) is not None for n in a["il_activate"])


def make_entry(world: World, text: str, rows: list, states: list, **kw) -> dict:
    """_make_entry, the one check, after one question (Nick, 12-27: Benton's swap broke when Davis lost his tag,
    and a new plan beside it didn't clear it until Nick voided the old one): is this the new plan for an IL plan
    of his that no longer works (rechecked)? Then the entry is checked as if the old one were gone, and its row
    says "replaces": <the old entry>, which entries() reads as that entry's void. Only a plan that broke, and
    only one this entry settles in full (_stands_in); anything else is an entry beside it, as before."""
    parsed = parse(text, world.managers)
    if parsed["kind"] == "move":
        mine = [e for e in live(world, entries(rows, states), states)
                if e["kind"] == "move" and e["parsed"]["manager"] == parsed["manager"]
                and (e["parsed"]["il_place"] or e["parsed"]["il_activate"])]
        broken = {e["id"]: why for e, why, _part in rechecked(world, rows, states) if why} if mine else {}
        for old in (e for e in mine if e["id"] in broken):
            gone = list(rows) + [{"row": "void", "entry": old["id"], "by": "a new plan", "on": "", "reason": "replaced"}]
            try:
                new = _make_entry(world, text, gone, states, **kw)
            except EntryRefused:
                continue
            if _stands_in(old, new):
                new["replaces"] = old["id"]
                new["checks"].insert(0, f"replaces entry {old['id']} ({old['text']}), which no longer works: "
                                        f"{broken[old['id']]}")
                return new
    return _make_entry(world, text, rows, states, **kw)


def _make_entry(world: World, text: str, rows: list, states: list, *, claimed_at: datetime = None,
                entered_by: str = "Nick", issue: int = None, gm: str = None) -> dict:
    """The entry row for `text`, every check passed, or EntryRefused. Writes
    nothing (add() writes). issue: the phone entry's issue number (Step 3a,
    design s.6.3), recorded on the row as "issue". gm: a hub GM receipt's code
    (GM4), recorded as "gm"; its claimed_at is the receipt's time. THE ONE
    CHECK: a GM move's dry run (modules/gm_moves.check) and its apply
    (gm_moves.apply_receipt, through add()) both come through here."""
    from .data_loader import roster_index
    parsed = parse(text, world.managers)
    ents = entries(rows)
    lv = live(world, ents, states)
    now = world.now
    at = claimed_at or now
    if at.tzinfo is None:
        raise EntryRefused("the claim time must be on the league clock")
    if at > now:
        raise EntryRefused(f"the claim time {at:%Y-%m-%d %H:%M} is in the future")
    cw = world.week_of(at.date())
    if cw is None:
        first = min(a for a, _ in world.weeks.values())
        if at.date() < first:
            raise EntryRefused("a pre-season move is made in Yahoo and counts nowhere (rule 14): "
                               "nothing to enter")
        raise EntryRefused(f"{at.date()} is after the last fantasy week: no window is left")
    ww = cw + 1
    if ww not in world.weeks:
        raise EntryRefused(f"a claim in week {cw} would take effect in week {ww}, which is not in "
                           "the schedule")
    wday = world.window_day(ww)
    close = world.window_close(wday)
    if now >= close:
        raise EntryRefused(f"its window ({wday:%a %m-%d}) has closed: enter only moves still to be "
                           "applied")
    if parsed["kind"] == "trade" and at.date() > world.deadline:
        raise EntryRefused(f"the trade deadline was {world.deadline:%Y-%m-%d} (rule 13): a trade "
                           f"agreed {at.date():%Y-%m-%d} is refused")
    # the coming roster before this entry: every live entry for windows <= ww
    before = simulate(world, lv, ww, strict=set())
    coming = dict(before["teams"])
    claims = {}
    for e in lv:
        if e["kind"] == "move" and int(e["window_week"]) == ww:
            claims.setdefault(e["parsed"]["manager"], []).extend(entry_adds(e["parsed"]))
    coming["_claims"] = claims
    full = resolve(world, parsed, coming)
    if gm is not None:                                  # GM4: one entry a receipt
        if not (isinstance(gm, str) and GM_CODE_RE.match(gm)):
            raise EntryRefused(f"{gm!r} is not a GM receipt code")
        if parsed["kind"] != "move":
            raise EntryRefused("a GM receipt records a move, never a trade (trades go through G2)")
        dup = next((e for e in ents if e.get("gm") == gm), None)
        if dup is not None:
            raise EntryRefused(f"GM #{gm} is already ledger entry {dup['id']}")
    new = {"row": "entry", "id": len(ents) + 1, "text": text.strip(), "kind": parsed["kind"],
           "parsed": ({k: v for k, v in full.items() if k != "kind"}),
           "claimed_at": at.isoformat(timespec="seconds"), "claim_week": cw, "window_week": ww,
           "window": wday.isoformat(), "entered_at": now.isoformat(timespec="seconds"),
           "entered_by": entered_by, "checks": []}
    if issue is not None:
        if any(e.get("issue") == int(issue) for e in ents):
            raise EntryRefused(f"issue #{issue} is already ledger entry "
                               f"{next(e['id'] for e in ents if e.get('issue') == int(issue))}")
        new["issue"] = int(issue)
    if gm is not None:
        new["gm"] = gm
    checks = []
    # adds: in the coming week's pool (rules 10-11), and the claim week's budget (rule 7)
    adds = entry_adds(full) if full["kind"] == "move" else []
    if adds and world.window_open(cw) <= at < world.window_close(world.window_day(cw)):
        # Nick, 12-21 and 12-22: no group-chat claims while the window is open (rules 7 and 10)
        shut = world.window_close(world.window_day(cw))
        raise EntryRefused(f"the {world.window_day(cw):%a %m-%d} window is open until {shut:%I:%M %p} Pacific: no "
                           "group-chat claims until it closes. Add him in Yahoo now, or post the claim after it closes")
    if adds:
        checks += pool_checks(world, lv, adds)
        # G3c: the commissioner's queued adds for this week's window count in it too (rule 6)
        used = adds_used(world, ents, states, cw).get(full["manager"], []) + [
            f"{n} (queued {queue_label(q)})" for n, q in queue_adds(world, rows, cw).get(full["manager"], [])]
        if len(used) + len(adds) > world.budget:
            raise EntryRefused(f"{full['manager']} has used {len(used)} of {world.budget} adds in week "
                               f"{cw} ({', '.join(used)}): a claim posted now counts in week {cw} "
                               f"(rule 7), and the league's limit is {world.budget} (Yahoo's 6 "
                               "notwithstanding)")
        checks.append(f"week {cw} adds: {len(used)} used before, {len(used) + len(adds)} of "
                      f"{world.budget} with this one")
    if full["kind"] == "trade" and trade_picks(full):  # TR1: who holds each pick, live rounds
        checks += pick_checks(world, full, lv)
    for m_, n_ in trade_drops(full):                    # TR2
        checks.append(f"{m_} drops {n_} with the trade: no entry of its own and no checklist line (Yahoo "
                      "attaches it to the trade; the roster after the window counts it)")
    # the roster after the window: rules 1-3, 15
    _after, more, warns = after_checks(world, lv + [new], new, full, ww, wday, at_entry=True)
    checks += more
    if full["kind"] == "move" and full["il_place"]:
        for n in full["il_place"]:
            checks.append(f"IL+{n}: {world.il_entry_check(n, wday)[1]} now; only his Yahoo tag counts "
                          "at the window")
    if full["kind"] == "move" and full.get("add_il"):
        for n in full["add_il"]:
            checks.append(f"+{n} to IL: {world.stash_entry_check(n, ww)[1]} (rule 2 for a claim); an IL "
                          f"slot is open after the {wday:%m-%d} window's recorded activations; only his "
                          "Yahoo tag counts at the window")
    new["checks"] = checks + [f"WARNING: {w_}" for w_ in warns]
    if warns:
        new["warnings"] = warns
    return new


def add(base_path, text: str, *, now: datetime = None, claimed_at: datetime = None,
        entered_by: str = "Nick", world: World = None, issue: int = None, gm: str = None) -> dict:
    """Check `text` and append it to config/MOVE_LEDGER.json. Returns the row.
    The desk (scripts/ledger.py) and Nick's phone (scripts/apply_entry.py,
    with the issue number) both come through here: the same checks."""
    from .league_clock import league_now
    base = Path(base_path)
    rows = read_rows(base)
    states = read_states(base)
    world = world or World.from_base(base, now=now or league_now())
    row = make_entry(world, text, rows, states, claimed_at=claimed_at, entered_by=entered_by,
                     issue=issue, gm=gm)
    write_entries(base, rows, [row])
    return row


def void(base_path, entry_id: int, reason: str, *, by: str = "Nick", now: datetime = None) -> dict:
    """Nick's ruling on an entry he typed by mistake: it stays in the ledger and
    does nothing. Not a cancel (rule 12): a real claim stands."""
    from .league_clock import league_now
    base = Path(base_path)
    rows = read_rows(base)
    if not str(reason or "").strip():
        raise EntryRefused("a void needs a reason")
    ent = [e for e in entries(rows) if e["id"] == int(entry_id)]
    if not ent:
        raise EntryRefused(f"there is no entry {entry_id}")
    if ent[0]["voided"]:
        raise EntryRefused(f"entry {entry_id} is already voided")
    st = state_of(ent[0], read_states(base))
    if st != "pending":
        raise EntryRefused(f"entry {entry_id} is {st}: only a pending entry can be voided; a "
                           "verified one is settled (ask the reviewing session for a ruling)")
    row = {"row": "void", "entry": int(entry_id), "by": by,
           "on": (now or league_now()).isoformat(timespec="seconds"), "reason": reason.strip()}
    write_entries(base, rows, [row])
    return row


def recheck(world: World, rows: list, states: list) -> list:
    """[(entry id, "ok" | reason)] for every live entry, checked again now
    (IL eligibility with today's tags, presence, room): `ledger.py check`."""
    ents = entries(rows, states)
    lv = live(world, ents, states)
    plans = {}
    return [(e["id"], _why_not(world, lv, e, plans, check_day=world.now.date())[0] or "ok") for e in lv]


def _why_not(world: World, lv: list, e: dict, plans: dict, *, check_day: date) -> tuple:
    """(why live entry `e` can't be made at its window as facts stand, or ""; the part that broke, or
    None): its own problem (simulate, the entry strict), else what the window makes of it (window_plan:
    the player it adds isn't freed, or it depends on a move that isn't made; C1). plans: {week:
    window_plan}, filled as asked."""
    ww = int(e["window_week"])
    sim = simulate(world, lv, ww, strict={e["id"]}, check_day=check_day)
    own = next(((p[2], b) for p, b in zip(sim["problems"], sim["broken"]) if p[0] == e["id"]), ("", None))
    if own[1] is not None and own[1]["code"] not in ENTRY_CODES:
        return own
    if ww not in plans:
        plans[ww] = window_plan(world, lv, ww)
    h = plans[ww]["held"].get(e["id"])
    return (h["reason"], h["part"]) if h is not None and h["part"] is not None else own


# =============================================================================
# G3c: the commissioner's queued window moves (claude/HANDOFF_G3C_NICKS_QUEUED_WINDOW_MOVES_
# 2026-12-07.md). Not a league rule (Nick, 12-08: "We're not breaking any rule, we don't need to
# add a new one"): his own tool as commissioner, for his own window moves.
# G3d (claude/HANDOFF_G3D_QUEUE_AT_1201_2026-12-08.md): the bot makes them from the window's
# 12:01 AM run (modules/nightly.py --window), a few minutes after the window opens, and checks
# a queued move's add (or backup) is still there before it makes the queued drop
# (yahoo_bot.apply_lines).
#
# A QUEUED MOVE is a WINDOW move the commissioner (only he: Nick, 12-07) writes ahead, for
# the bot to make at the next Monday window. It is NOT a chat claim:
#   - it uses the WINDOW week's add budget (rule 6), not the week it was queued in (rule 7);
#   - it reserves nobody (rule 10 is the chat claim's), and it frees nobody (a queued drop
#     is not a chat drop, rule 11): the pool and every other manager's check ignore it;
#   - first come, first served at the window (rule 8): another manager may add the player in
#     Yahoo first. That is a lost race: the line stops, its backup (if any) runs in its place,
#     and nothing is ever retried;
#   - it can be CANCELLED until its window opens (12:01 AM), unlike a claim (rule 12).
#
#   "Nick queue: +<add> -<drop> IL+<p> IL-<p>"      (move_ledger's own move grammar after "queue:")
#   "Nick queue: +<add> to IL"                      a stash: the bot leaves it to a person (G3a d1)
#   "Nick queue: +<add> -<drop>; if gone: +<backup>" one backup, for the add, written out in full
#   "Nick queue cancel: Q3"
#
# Rows in config/MOVE_LEDGER.json, a kind of their own (entries() never returns them, so no
# reader of chat entries -- the hub, the plan, the budget counts, the GM snapshot -- sees one):
#   {"row": "queue", "q": 3, "text": <canonical, full names>, "parsed": {"manager", "add", "drop",
#    "il_place", "il_activate"[, "add_il"]}, "backup": <full name> | null, "queued_at", "window_week",
#    "window", "budget_week" (= window_week), "entered_at", "entered_by", "checks"[, "warnings",
#    "issue", "gm"]}
#   {"row": "queue_cancel", "q": 3, "text", "by", "on"[, "issue", "gm"]}
#
# THE CHECKS, one definition (make_entry's own pieces: resolve, pool_checks, after_checks):
#   at queue time  (make_queue) for the next window: every name resolved; each add (and the
#                  backup) a free agent and NOT RESERVED BY A CHAT CLAIM (pool_checks); not twice
#                  in his queue; the window week's adds left (rule 6), counting his other queued
#                  adds for it; the roster after the window legal with the chat entries and his
#                  other queued moves applied (after_checks; IL eligibility as an entry's: the
#                  window's tags are unknown, so it is checked again there). The backup gets the
#                  same checks, as the move with its add replaced.
#   at the window  (queue_at_window, from checklist() once the window has opened) the same
#                  checks on the window day's state, IL eligibility by the tag alone. A move
#                  refused there is stopped with the ledger's words and its BACKUP is checked
#                  and used in its place; never both.
# =============================================================================

QUEUE_RE = re.compile(r"^\s*(?P<mgr>[A-Za-z][A-Za-z .'-]*?)\s+queue\s*:\s*(?P<rest>.*)$", re.IGNORECASE)
QUEUE_CANCEL_RE = re.compile(r"^\s*(?P<mgr>[A-Za-z][A-Za-z .'-]*?)\s+queue\s+cancel\s*:\s*(?P<rest>.*?)\s*$",
                             re.IGNORECASE)
QUEUE_ID_RE = re.compile(r"^Q(?P<q>[1-9]\d*)$", re.IGNORECASE)
BACKUP_SPLIT_RE = re.compile(r"\s*;\s*if\s+gone\s*:\s*", re.IGNORECASE)
QUEUE_GRAMMAR = ('"<Commissioner> queue: [+<add>] [-<drop>] [IL+<player>] [IL-<player>]" (a window move, '
                 'at least one part), "<Commissioner> queue: +<add> -<drop>; if gone: +<backup>" (one '
                 'backup, for the add), "<Commissioner> queue: +<add> to IL" (a stash: a person makes it) '
                 'or "<Commissioner> queue cancel: Q<n>"')


def is_queue_text(text) -> bool:
    """A queued window move or its cancel ("<Manager> queue: ..." / "... queue cancel: Q3")."""
    return isinstance(text, str) and bool(QUEUE_RE.match(text) or QUEUE_CANCEL_RE.match(text))


def queue_label(q) -> str:
    return f"Q{int(q)}"


def parse_queue(text: str, managers) -> dict:
    """{"kind": "queue", "manager", "move": parse()'s move, "backup": as typed or None} or
    {"kind": "queue_cancel", "manager", "q": n}. Names AS TYPED. Refuses with the reason."""
    if not isinstance(text, str) or not text.strip():
        raise EntryRefused(f"an empty entry: write {QUEUE_GRAMMAR}")
    if "\n" in text.strip():
        raise EntryRefused("one entry per line")
    c = QUEUE_CANCEL_RE.match(text)
    if c:
        mgr = _manager(c.group("mgr"), managers)
        qm = QUEUE_ID_RE.match(c.group("rest").strip())
        if not qm:
            raise EntryRefused(f"{c.group('rest').strip()!r} is not a queued move's id: write "
                               f"`{mgr} queue cancel: Q<n>` (Q1, Q2 ...)")
        return {"kind": "queue_cancel", "manager": mgr, "q": int(qm.group("q"))}
    m = QUEUE_RE.match(text)
    if not m:
        raise EntryRefused(f"not a queued window move: write {QUEUE_GRAMMAR}")
    mgr = _manager(m.group("mgr"), managers)
    bits = BACKUP_SPLIT_RE.split(m.group("rest"))
    if len(bits) > 2:
        raise EntryRefused("one backup per queued move: '; if gone: +<backup>' once")
    if ";" in bits[0]:
        raise EntryRefused("after ';' a queued move takes only its backup: '; if gone: +<backup>'")
    move = parse(f"{mgr} move: {bits[0].strip()}", managers)
    backup = None
    if len(bits) == 2:
        b = bits[1].strip()
        bm = re.fullmatch(r"\+\s*(?P<n>\S.*?)", b)
        if not bm or PART_RE.search(bm.group("n")) or TO_IL_TAIL_RE.search(bm.group("n")) or ";" in b:
            raise EntryRefused(f"{b!r}: a backup is one add, written out in full: '; if gone: +<player>'")
        backup = bm.group("n").strip()
        if move.get("add_il"):
            raise EntryRefused(f"+{move['add_il'][0]} to IL is a stash, which a person makes at the window "
                               "(the bot never does): a queued stash takes no backup")
        if not move["add"]:
            raise EntryRefused("a backup replaces the queued move's add (+<player>), and this move adds nobody")
        named = [n for k in ("add", "drop", "il_place", "il_activate") for n in move[k]]
        if any(_same(backup, n) for n in named):
            raise EntryRefused(f"{backup} is named twice in one queued move")
    return {"kind": "queue", "manager": mgr, "move": move, "backup": backup}


def format_queue(manager: str, parsed: dict, backup: Optional[str]) -> str:
    """The canonical queued move: "Nick queue: +A -B IL+C IL-D[; if gone: +E]" / "+A to IL"."""
    if parsed.get("add_il"):
        return f"{manager} queue: +{parsed['add_il'][0]} to IL"
    parts = [f"{PART_LABEL[k]}{n}" for k in ("add", "drop", "il_place", "il_activate") for n in parsed[k]]
    return f"{manager} queue: {' '.join(parts)}" + (f"; if gone: +{backup}" if backup else "")


def commissioner_of(world: World) -> str:
    """The world's commissioner (from_base: the config's), else the config's. Neither RAISES."""
    c = world.commissioner
    if c is None:
        from .data_loader import COMMISSIONER as c
    if not isinstance(c, str) or not c.strip():
        raise LedgerError("league_config.json names no commissioner: nobody's window moves can be queued")
    if c not in world.managers:
        raise LedgerError(f"the commissioner {c!r} is not one of the league's managers")
    return c


def not_commissioner_text(manager: str, comm: str) -> str:
    return (f"only the commissioner ({comm}) queues window moves for the bot: the queue is his own "
            f"tool as commissioner. {manager}'s window moves are made in Yahoo at the window, and a "
            f"chat claim is `{manager} move: ...`")


def queue_rows(rows: list) -> list:
    """Every queue row (copies), each with "cancelled" (its cancel row or None), in Q order."""
    cancels = {r["q"]: r for r in rows if r.get("row") == "queue_cancel"}
    return [dict(r, cancelled=cancels.get(r["q"])) for r in rows if r.get("row") == "queue"]


def pending_queue(rows: list, week: int = None) -> list:
    """The queued moves not cancelled (for window `week` only, if given), in Q order."""
    return [r for r in queue_rows(rows) if not r["cancelled"]
            and (week is None or int(r["window_week"]) == int(week))]


def queue_status(world: World, r: dict) -> str:
    """"cancelled", "queued" (before its window opens), "at the window" (open), or "window closed"."""
    if r.get("cancelled"):
        return "cancelled"
    wday = date.fromisoformat(r["window"])
    if world.now < world.window_open(int(r["window_week"])):
        return "queued"
    return "at the window" if world.now < world.window_close(wday) else "window closed"


def _made(world: World, r: dict) -> Optional[str]:
    """The add of queue row `r` (its own, or its backup) already in Yahoo's log on its window day,
    or None."""
    m = r["parsed"]["manager"]
    for n in entry_adds(r["parsed"]) + ([r["backup"]] if r.get("backup") else []):
        if claim_in_log(world.transactions, {"manager": m, "player": n, "window": r["window"]}):
            return n
    return None


def queue_view(rows: list, now: datetime) -> list:
    """The commissioner's queue as his own GM reads it (gm_snapshot.journal_payload -> his block only, never
    the snapshot or the hub): each queued move not cancelled whose window day is today or later (league clock),
    in Q order. "Q3: +A -B; if gone: +C (the Mon 12-14 window; queued Sun 12-13 9:05 PM)"."""
    from .league_clock import league_tz
    out = []
    for r in pending_queue(rows):
        wday = date.fromisoformat(r["window"])
        if wday < now.date():
            continue
        t = datetime.fromisoformat(r["queued_at"])
        opened = now >= datetime.combine(wday, WINDOW_OPENS, tzinfo=league_tz())
        out.append(f"{queue_label(r['q'])}: {r['text'].split(':', 1)[1].strip()} (the {wday:%a %m-%d} window"
                   + ("; at the window today: the bot makes it after the nightly run" if opened
                      else f"; queued {t:%a %m-%d} {t:%I:%M %p}".replace(" 0", " ")) + ")")
    return out


def queue_adds(world: World, rows: list, week: int) -> dict:
    """{manager: [(player, q)]}: the queued adds that count against budget week `week` (rule 6:
    a window move uses its window week's adds) and are not yet Yahoo's own adds -- not cancelled,
    their window (week `week`'s) not yet closed, not in the transaction log. One per queued add
    (a backup replaces it). After the window closes only Yahoo's log counts."""
    out = {}
    for r in pending_queue(rows, week):
        if world.now >= world.window_close(date.fromisoformat(r["window"])) or _made(world, r):
            continue
        for n in entry_adds(r["parsed"]):
            out.setdefault(r["parsed"]["manager"], []).append((n, r["q"]))
    return out


def _queue_entry(label: str, full: dict, ww: int, wday: date, at: datetime, q=None) -> dict:
    """A queued move as simulate() reads an entry (id: its label, "Q3"). Never written."""
    return {"row": "entry", "id": label, "kind": "move", "text": label,
            "parsed": {k: v for k, v in full.items() if k != "kind"}, "claimed_at": at.isoformat(timespec="seconds"),
            "claim_week": ww, "window_week": ww, "window": wday.isoformat(), "voided": None, "queue": q}


def _queue_check(world: World, rows: list, states: list, lv: list, prior: list, parsed: dict, ww: int, *,
                 at_window: bool, label: str, at: datetime) -> dict:
    """One queued move's checks for window `ww` (module notes): {"full", "checks", "warnings",
    "entry"} or EntryRefused. `prior`: his other queued moves for that window (as _queue_entry),
    applied first; `lv`: the live chat entries."""
    wday = world.window_day(ww)
    before = simulate(world, lv + prior, ww, strict=set())
    coming = dict(before["teams"])
    claims = {}
    for e in lv:
        if e["kind"] == "move" and int(e["window_week"]) == ww:
            claims.setdefault(e["parsed"]["manager"], []).extend(entry_adds(e["parsed"]))
    coming["_claims"] = claims
    full = resolve(world, dict(parsed, kind="move"), coming)
    m = full["manager"]
    adds = entry_adds(full)
    checks = []
    for n in adds:
        for p in prior:
            if any(_same(n, x) for x in entry_adds(p["parsed"])):
                raise EntryRefused(f"{n} is already in {m}'s queue for the {wday:%a %m-%d} window "
                                   f"({p['id']})")
    if adds:
        checks += pool_checks(world, lv, adds)
        used = adds_used(world, entries(rows), states, ww).get(m, []) + [
            f"{n} (queued {p['id']})" for p in prior for n in entry_adds(p["parsed"])]
        if len(used) + len(adds) > world.budget:
            raise EntryRefused(f"{m} has used {len(used)} of {world.budget} adds in week {ww} "
                               f"({', '.join(used)}): a queued move is a window move, made at the "
                               f"{wday:%a %m-%d} window, so it uses week {ww}'s adds (rule 6), and the "
                               f"league's limit is {world.budget}")
        checks.append(f"week {ww} adds (the window's week, rule 6): {len(used)} used before, "
                      f"{len(used) + len(adds)} of {world.budget} with this one")
    new = _queue_entry(label, full, ww, wday, at)
    _after, more, warns = after_checks(world, lv + prior + [new], new, full, ww, wday,
                                       at_entry=not at_window, check_day=wday if at_window else None)
    checks += more
    if not at_window:
        for n in full["il_place"]:
            checks.append(f"IL+{n}: {world.il_entry_check(n, wday)[1]} now; only his Yahoo tag counts at "
                          "the window, where this move is checked again")
        for n in full.get("add_il") or []:
            checks.append(f"+{n} to IL: {world.stash_entry_check(n, ww)[1]}; a person makes a stash at the "
                          "window (the bot never does)")
    return {"full": full, "checks": checks, "warnings": warns, "entry": new}


def _with_backup(full: dict, backup: str) -> dict:
    return dict(full, add=[backup])


def make_queue(world: World, text: str, rows: list, states: list, *, queued_at: datetime = None,
               entered_by: str = "Nick", issue: int = None, gm: str = None) -> dict:
    """The row for a queued window move or its cancel (module notes), every check passed, or
    EntryRefused. Writes nothing (add_queue writes). queued_at: the issue's or the GM receipt's
    time (it decides the window: the next Monday after it); its window must not have opened by
    `world.now`. THE ONE CHECK: the phone entry, the GM's dry run and its apply all come here."""
    comm = commissioner_of(world)
    q = parse_queue(text, world.managers)
    if q["manager"] != comm:
        raise EntryRefused(not_commissioner_text(q["manager"], comm))
    now = world.now
    at = queued_at or now
    if at.tzinfo is None:
        raise EntryRefused("the queue time must be on the league clock")
    if at > now:
        raise EntryRefused(f"the queue time {at:%Y-%m-%d %H:%M} is in the future")
    qrows = queue_rows(rows)
    if issue is not None and any(r.get("issue") == int(issue) for r in rows if r.get("row") in
                                 ("queue", "queue_cancel", "entry")):
        raise EntryRefused(f"issue #{issue} is already applied in the ledger")
    if gm is not None:
        if not (isinstance(gm, str) and GM_CODE_RE.match(gm)):
            raise EntryRefused(f"{gm!r} is not a GM receipt code")
        if any(r.get("gm") == gm for r in rows):
            raise EntryRefused(f"GM #{gm} is already in the ledger")
    extra = {**({"issue": int(issue)} if issue is not None else {}), **({"gm": gm} if gm is not None else {})}
    if q["kind"] == "queue_cancel":
        hit = next((r for r in qrows if r["q"] == q["q"]), None)
        if hit is None:
            raise EntryRefused(f"there is no queued move {queue_label(q['q'])}")
        if hit["cancelled"]:
            raise EntryRefused(f"{queue_label(q['q'])} is already cancelled")
        wday = date.fromisoformat(hit["window"])
        if now >= world.window_open(int(hit["window_week"])):
            raise EntryRefused(f"{queue_label(q['q'])}'s window (Mon {wday:%m-%d}) opened at 12:01 AM: a queued "
                               "move can be cancelled only before its window opens. The bot makes it, or has "
                               "made it; undo it in Yahoo")
        return {"row": "queue_cancel", "q": q["q"], "text": f"{comm} queue cancel: {queue_label(q['q'])}",
                "by": entered_by, "on": now.isoformat(timespec="seconds"), **extra}
    cw = world.week_of(at.date())
    if cw is None:
        first = min(a for a, _ in world.weeks.values())
        if at.date() < first:
            raise EntryRefused("a pre-season move is made in Yahoo and counts nowhere (rule 14): nothing to queue")
        raise EntryRefused(f"{at.date()} is after the last fantasy week: no window is left")
    ww = cw + 1
    if ww not in world.weeks:
        raise EntryRefused(f"the next window would be week {ww}'s, which is not in the schedule")
    wday = world.window_day(ww)
    if now >= world.window_open(ww):
        raise EntryRefused(f"the Mon {wday:%m-%d} window opened at 12:01 AM: a move is queued only before its "
                           "window opens. Make it in Yahoo yourself")
    ents = entries(rows)
    lv = live(world, ents, states)
    prior = [_queue_entry(queue_label(r["q"]), dict(r["parsed"], kind="move"), ww, wday,
                          datetime.fromisoformat(r["queued_at"]), r["q"]) for r in pending_queue(rows, ww)]
    label = queue_label(len(qrows) + 1)
    res = _queue_check(world, rows, states, lv, prior, q["move"], ww, at_window=False, label=label, at=at)
    backup, bchecks = None, []
    if q["backup"] is not None:
        try:
            bres = _queue_check(world, rows, states, lv, prior, _with_backup(q["move"], q["backup"]), ww,
                                at_window=False, label=label, at=at)
        except EntryRefused as e:
            raise EntryRefused(f"its backup +{q['backup']}: {e}") from None
        backup = bres["full"]["add"][0]
        if _same(backup, res["full"]["add"][0]):
            raise EntryRefused(f"{backup} is both the add and its backup")
        bchecks = [f"backup +{backup}: {c}" for c in bres["checks"]]
    full = res["full"]
    parsed = {k: v for k, v in full.items() if k != "kind"}
    warns = list(res["warnings"])
    row = {"row": "queue", "q": len(qrows) + 1, "text": format_queue(comm, parsed, backup), "parsed": parsed,
           "backup": backup, "queued_at": at.isoformat(timespec="seconds"), "window_week": ww,
           "window": wday.isoformat(), "budget_week": ww, "entered_at": now.isoformat(timespec="seconds"),
           "entered_by": entered_by,
           "checks": res["checks"] + bchecks + [f"WARNING: {w_}" for w_ in warns], **extra}
    if warns:
        row["warnings"] = warns
    return row


def add_queue(base_path, text: str, *, now: datetime = None, queued_at: datetime = None,
              entered_by: str = "Nick", world: World = None, issue: int = None, gm: str = None) -> dict:
    """Check a queued window move (or its cancel) and append its row to config/MOVE_LEDGER.json."""
    from .league_clock import league_now
    base = Path(base_path)
    rows = read_rows(base)
    states = read_states(base)
    world = world or World.from_base(base, now=now or league_now())
    row = make_queue(world, text, rows, states, queued_at=queued_at, entered_by=entered_by, issue=issue, gm=gm)
    write_entries(base, rows, [row])
    return row


def queue_at_window(world: World, rows: list, states: list, week: int) -> dict:
    """The queued moves for week `week`'s window, checked again on the window day's state (the
    module notes), in Q order, each against the chat entries and the queued moves accepted before
    it. {"accepted": [{"q", "label", "text", "entry": as simulate reads it, "used": "primary" |
    "backup", "backup": the backup still to try if the primary's add is lost at Yahoo, or None,
    "primary_refused": the reason the backup is used, or None}], "stopped": [{"q", "label", "team",
    "text", "reason"}], "made": [{"q", "label", "player"}], "notes": [...]}."""
    wday = world.window_day(week)
    ents = entries(rows, states)
    lv = live(world, ents, states)
    out = {"accepted": [], "stopped": [], "made": [], "notes": []}
    for r in pending_queue(rows, week):
        label = queue_label(r["q"])
        m = r["parsed"]["manager"]
        done = _made(world, r)
        if done:
            out["made"].append({"q": r["q"], "label": label, "player": done})
            continue
        prior = [a["entry"] for a in out["accepted"]]
        base_move = dict(r["parsed"], kind="move")

        def attempt(parsed, prior=prior, label=label):
            return _queue_check(world, rows, states, lv, prior, parsed, int(week), at_window=True, label=label,
                                at=world.now)
        primary_why = None
        try:
            res, used = attempt(base_move), "primary"
        except EntryRefused as e1:
            primary_why = str(e1)
            if not r.get("backup"):
                out["stopped"].append({"q": r["q"], "label": label, "team": m, "text": r["text"],
                                       "reason": f"refused at the {wday:%m-%d} window: {e1}"})
                continue
            try:
                res, used = attempt(_with_backup(base_move, r["backup"])), "backup"
            except EntryRefused as e2:
                out["stopped"].append({"q": r["q"], "label": label, "team": m, "text": r["text"],
                                       "reason": f"refused at the {wday:%m-%d} window: {e1}; its backup "
                                                 f"+{r['backup']}: {e2}"})
                continue
        backup = None
        if used == "primary" and r.get("backup"):
            try:
                attempt(_with_backup(base_move, r["backup"]))
                backup = r["backup"]
            except EntryRefused as e3:
                out["notes"].append(f"{label}'s backup +{r['backup']} can't be made at the {wday:%m-%d} window "
                                    f"({e3}): it gets no line")
        res["entry"]["queue"] = r["q"]
        out["accepted"].append({"q": r["q"], "label": label, "text": r["text"], "entry": res["entry"],
                                "used": used, "backup": backup, "primary_refused": primary_why})
    return out


# =============================================================================
# the Monday checklist (design s.6.4)
# =============================================================================

def _line_text(x: dict) -> str:
    m, n = x["team"], x["player"]
    return {"il_place": f"{m}: move {n} into an IL slot",
            "il_swap": f"{m}: swap {n} into the IL slot, {x.get('other')} out of it",
            "drop": f"{m}: drop {n}",
            "drop_from_il": f"{m}: drop {n} (from his IL slot)",
            "trade": f"{m} gets {n} from {x.get('other')} (trade"
                     + (f"; {m} drops {', '.join(x['with_drop'])} with it" if x.get("with_drop") else "") + ")",
            "add": f"{m}: add {n}",
            "drop_after_join": f"{m}: drop {n} (just added; rule 12)",
            "il_activate": f"{m}: activate {n} from the IL slot",
            "add_il": f"{m}: add {n} straight into an open IL slot (no drop)"}[x["phase"]]


line_text = _line_text          # one checklist line in words (the hub's grid note uses it too)


def rosters_after(world: World, rows: list, states: list, upto_week: int) -> dict:
    """The rosters as they will stand once every live entry (pending, unvoided,
    its window still open) up to window `upto_week` is applied, window by
    window in the checklist's order (simulate, every entry non-strict: a part
    already in Yahoo's roster is skipped, one that can no longer apply is
    noted). Facts, in both ledger modes: the hub's next-week grid (task 43a).
    {"rosters": {m: [names]}, "il": {m: [names]}, "lines": [checklist line
    texts, in order], "notes": [parts that could not apply], "entries": [ids]}."""
    ents = [e for e in live(world, entries(rows), states) if int(e["window_week"]) <= int(upto_week)]
    sim = simulate(world, ents, int(upto_week), strict=set())
    lines = [line_text(x) for w in sorted(sim["lines"]) for x in sim["lines"][w]["lines"]]
    return {"rosters": {m: list(t.active) + list(t.il) for m, t in sim["teams"].items()},
            "il": {m: list(t.il) for m, t in sim["teams"].items()},
            "lines": lines, "notes": list(sim["notes"]), "entries": [e["id"] for e in ents]}


def checklist(world: World, rows: list, states: list, week: int, *, run_id: str = None) -> dict:
    """The window's checklist for fantasy week `week` (its Monday): every live
    entry for it, IL eligibility checked again on the window day, in the one
    order (CHECKLIST_ORDER; a line that depends on others carries "after", their
    numbers: it is made only once they are; one that comes after a later phase of
    its team's because it waited carries "late"). window_plan decides what is made: a
    team whose lines cannot be ordered stops with the reason, and an entry that
    can't be made there is held alone (in "stopped" too, with "waits"); Nick
    decides, the engine never substitutes.
    A claim carried here (rule 16) is one of this window's entries.

    G3c: once the window has OPENED (never before: the queue is the commissioner's
    private plan until then), his queued window moves for it are checked again
    (queue_at_window) and join the checklist in the same global order, FIRST
    within each phase (they race; a chat claim's player is reserved), each line
    carrying "queue": n. A queued add with a backup is followed by the backup's
    line ("backup_for": the add's line number), which the bot makes only when
    that add can't be made. A queued move refused at the window is listed under
    "queue"["stopped"] (with the ledger's words), and its backup used instead."""
    lv = live(world, entries(rows, states), states)
    qa = (queue_at_window(world, rows, states, int(week))
          if world.now >= world.window_open(int(week)) else None)
    plan = window_plan(world, lv, int(week), qa)
    qa, held = plan["queue"], plan["held"]
    queued = {a["label"]: a for a in (qa or {}).get("accepted", [])}
    wday = world.window_day(week)
    out_lines, at_n, reached = [], {}, {}
    for k, x in enumerate(plan["lines"]):
        a = queued.get(x["entry"])
        at_n[k] = len(out_lines) + 1
        ln = {"n": len(out_lines) + 1, "phase": x["phase"], "team": x["team"], "player": x["player"],
              "other": x.get("other"), "entry": x["entry"], "text": _line_text(x)}
        if x.get("with_drop"):                                # TR2: the drop riding with the trade
            ln["with_drop"] = list(x["with_drop"])
        if plan["after"].get(k):                              # C1, C9: not made unless these were
            ln["after"] = [at_n[i] for i in plan["after"][k]]
        if not x.get("unblock"):                              # out of his phases' order: it waited (in_order)
            if CHECKLIST_ORDER.index(x["phase"]) < reached.get(x["team"], 0):
                ln["late"] = True
            reached[x["team"]] = CHECKLIST_ORDER.index(x["phase"])
        if x.get("unblock"):                                  # TR2: clears his IL block, first
            ln["unblock"] = True
            ln["text"] += (" (first: allowed while blocked)" if x["phase"] in DROP_PHASES
                           else " (first: it clears the IL slot)")
        if a is not None:
            ln["queue"] = a["q"]
            ln["text"] += f" (queued {a['label']}" + (", its backup" if a["used"] == "backup" else "") + ")"
        out_lines.append(ln)
        if a is not None and a["backup"] and x["phase"] == "add":
            out_lines.append({"n": len(out_lines) + 1, "phase": "add", "team": x["team"], "player": a["backup"],
                              "other": None, "entry": x["entry"], "queue": a["q"], "backup_for": ln["n"],
                              "text": f"{x['team']}: add {a['backup']} (queued {a['label']}'s backup: only if "
                                      f"line {ln['n']}'s add of {x['player']} can't be made)"})
    qblock = None
    if qa is not None:
        qblock = {"accepted": [{"q": a["q"], "label": a["label"], "text": a["text"], "used": a["used"],
                                "backup": a["backup"], "primary_refused": a["primary_refused"]}
                               for a in qa["accepted"] if a["label"] not in held],
                  "stopped": list(qa["stopped"]) + [
                      {"q": a["q"], "label": a["label"], "team": a["entry"]["parsed"]["manager"], "text": a["text"],
                       "reason": held[a["label"]]["reason"]} for a in qa["accepted"] if a["label"] in held],
                  "made": list(qa["made"]), "notes": list(qa["notes"])}
    return {"schema": 1, "week": int(week), "window": wday.isoformat(),
            "closes": world.window_close(wday).isoformat(timespec="minutes"),
            "built_at": world.now.isoformat(timespec="seconds"), "run_id": run_id,
            "lines": out_lines,
            "stopped": plan["stopped"],
            "order": ("First, for a team with a healthy player in an IL slot (rule 3), its own lines "
                      "that clear the slot: its drops, then the activation or the swap. Then drops of players "
                      "in an IL slot, IL placements, drops, trades, adds, then drops of players who join in "
                      "this window (rule 12), then IL activations, then adds straight into an IL slot. A claim "
                      "of a player another team drops waits, its own drop included, until that drop is made."),
            "notes": plan["sim"]["notes"], "queue": qblock}


def _managers_of(e: dict) -> list:
    return [e["parsed"]["manager"]] if e["kind"] == "move" else [s_["manager"] for s_ in e["parsed"]["sides"]]


def _only_drops(e: dict) -> bool:
    """A plain drop: a move entry with a drop and no other part."""
    return e["kind"] == "move" and bool(e["parsed"].get("drop")) and not any(
        e["parsed"].get(k) for k in ("add", "add_il", "il_place", "il_activate"))


def window_plan(world: World, lv: list, week: int, qa: dict = None) -> dict:
    """What week `week`'s window makes of the live entries (and, once it has opened, of the accepted
    queued moves `qa`, queue_at_window's), as facts stand now, IL eligibility by the tag alone: the one
    plan behind the checklist and the re-check (C1: the re-check sees days before what the checklist will
    do). An entry the window can't make is HELD: none of its lines are made, its drop included.
      - a problem of a team's order (simulate; any but an ENTRY_CODES one) stops the team: Nick orders it;
      - a healthy player in an IL slot (rule 3) whom his team's own lines don't clear stops the team, but
        for its plain drops, the one move Yahoo allows it (C4; Nick, 12-21). When its lines do clear him,
        they come first ("unblock"; unblock_plan);
      - an add of a player nobody's drop frees, or a drop of one whose game has started, holds its entry
        alone;
      - an entry that depends on a held one (depends: it adds the player that one drops, or drops the
        player that one adds) is held with it (Nick, 12-23), and so on down;
      - a trade with one side stopped is held whole.
    A queued add that can't be made gives way to its backup, when it has one.
    {"sim", "lines": simulate's lines in the order they are made (unblock lines marked), "after": {line
    index: [the line indexes it depends on]}, "held": {entry id: {"reason", "part": simulate's "broken"
    form, or None when its team stopped}}, "stopped": [{"team", "reason", "entries"[, "waits": True: that
    entry alone is held, the team goes on]}] by team, "queue": qa}."""
    week = int(week)
    wday = world.window_day(week)
    mine = [e for e in lv if int(e["window_week"]) == week]
    qa = None if qa is None else dict(qa, accepted=[dict(a) for a in qa["accepted"]])
    accepted = qa["accepted"] if qa is not None else []
    held, teams_out, alone = {}, {}, []

    def hold(e, reason, part=None, tell=None):
        held[e["id"]] = {"reason": reason, "part": part}
        for m in _managers_of(e) if tell is None else tell:
            alone.append({"team": m, "reason": reason, "entries": [e["id"]], "waits": True})

    def stop(m, reason, ids, keep=()):
        teams_out[m] = {"team": m, "reason": reason, "entries": list(ids)}
        for e in mine + [a["entry"] for a in accepted]:
            if m in _managers_of(e) and e["id"] not in held and e["id"] not in keep:
                hold(e, (f"the trade with {m} isn't made: {reason}" if e["kind"] == "trade" else
                         f"its team stopped in the checklist: {reason}"), tell=[o for o in _managers_of(e) if o != m])

    def give_way(e, reason) -> bool:
        """A queued add that can't be made: its backup in its place, when it has one."""
        a = next((a for a in accepted if a["label"] == e["id"]), None)
        if a is None or not a["backup"]:
            return False
        a.update(entry=dict(a["entry"], parsed=dict(a["entry"]["parsed"], add=[a["backup"]])), used="backup",
                 backup=None, primary_refused=reason)
        return True

    order = {ph: i for i, ph in enumerate(CHECKLIST_ORDER)}
    first = {ph: i for i, ph in enumerate(UNBLOCK_ORDER)}

    def key(x):
        return ((0, first[x["phase"]]) if x.get("unblock") else (1, order[x["phase"]]),
                0 if isinstance(x["entry"], str) else 1,             # G3c: a queued move races, so it goes first
                world.managers.index(x["team"]) if x["team"] in world.managers else 99, _entry_key(x["entry"]))

    def parts_now() -> list:
        return [{"phase": ph, "manager": m, "player": n, "entry": e["id"]}
                for e in mine + [a["entry"] for a in accepted] for ph, m, n, _o in _parts(e)]

    def freed_by_an_entry() -> set:
        """The entries whose added player an earlier entry drops: still on that team only because its
        entry isn't made (its team stopped), never for want of a recorded move."""
        ps = parts_now()
        return {ps[j]["entry"] for j in depends(ps) if ps[j]["phase"] in JOIN_PHASES}

    def depends_on_held() -> bool:
        by = {e["id"]: e for e in mine + [a["entry"] for a in accepted]}
        parts = parts_now()
        for j, (i,) in sorted(depends(parts).items()):
            e, p = by[parts[j]["entry"]], parts[i]["entry"]
            if p not in held or e["id"] in held:
                continue
            n, pm, joins = parts[j]["player"], parts[i]["manager"], parts[j]["phase"] in JOIN_PHASES
            why = (f"{n} can't be added at the {wday:%m-%d} window: {pm}'s move that frees him (entry {p}) isn't made "
                   "there, so this one waits with it, its drop included" if joins else
                   f"{n} doesn't join {pm} at the {wday:%m-%d} window (entry {p} isn't made there), so he isn't dropped "
                   "there")
            if not (joins and give_way(e, why)):
                hold(e, why, {"entry": e["id"], "manager": parts[j]["manager"], "phase": parts[j]["phase"],
                              "player": n, "other": pm, "code": "not_free" if joins else "not_joining"},
                     tell=[m for m in _managers_of(e) if m not in teams_out])
            return True
        return False

    while True:                                        # until nothing more is held
        if depends_on_held():
            continue
        ents = mine + [a["entry"] for a in accepted]
        by = {e["id"]: e for e in ents if e["id"] not in held}
        sim = simulate(world, [e for e in lv if e["id"] not in held] + [a["entry"] for a in accepted
                                                                      if a["label"] not in held],
                       week, strict=set(by), check_day=wday)
        found = [(p[0], p[1], p[2], b) for p, b in zip(sim["problems"], sim["broken"]) if p[0] in by]
        ones = [x for x in found if x[3]["code"] in ENTRY_CODES]
        if len(ones) < len(found):                     # a team stops too: what waits for it is told so (above)
            freed = freed_by_an_entry()
            ones = [x for x in ones if x[3]["code"] != "not_free" or x[0] not in freed]
        for eid, _m, why, b in ones:                   # C1, C11: the entry alone, before any team's order is judged
            if b["code"] == "not_free":
                if give_way(by[eid], why):
                    continue
                why += f" (no recorded move takes him off {b['other']}'s roster)"
            hold(by[eid], why, b)
        if ones:
            continue
        for eid, m, why, _b in [x for x in found if x[3]["code"] not in ENTRY_CODES]:      # a team's order: Nick's
            if m not in teams_out:
                stop(m, why, [])
            if eid not in teams_out[m]["entries"]:
                teams_out[m]["entries"].append(eid)
        if found:
            continue
        lines = sorted(sim["lines"].get(week, {"lines": []})["lines"], key=lambda x: _entry_key(x["entry"]))
        blocked = False
        # rule 3: a healthy player sitting in an IL slot blocks every move of his team in Yahoo, but
        # a drop (Nick, 12-21: "that's the only way to activate an IL player that is healthy")
        for m in sorted({x["team"] for x in lines}):
            bad = [(n, world.il_eligible(n, wday)[1]) for n in world.il.get(m, []) if not world.il_eligible(n, wday)[0]]
            if not bad:
                continue
            his = [x for x in lines if x["team"] == m]
            clears, why = unblock_plan(world, m, [n for n, _w in bad], his)
            if clears is not None:
                for x in clears:
                    x["unblock"] = True
                continue
            keep = {x["entry"] for x in his if x["phase"] in ("drop", "drop_from_il") and _only_drops(by[x["entry"]])}
            ids = sorted({x["entry"] for x in his} - keep, key=_entry_key)
            if ids:                                    # C4: with only plain drops, nothing of his is stopped
                blocked = True
                stop(m, f"{bad[0][0]} sits in an IL slot and is not IL-eligible at the window "
                        f"({bad[0][1]}): Yahoo allows {m} no move but a drop until he leaves it "
                        f"(rule 3), and {why}: Nick orders this team", ids, keep=keep)
        if blocked:
            continue
        turn, needs, _room, circle = in_order(lines, key)
        if circle:                                     # only a blocked team's first lines can close one
            m = next((lines[i]["team"] for i in circle if lines[i].get("unblock")), lines[circle[0]]["team"])
            stop(m, f"{m}'s lines and another team's wait on each other at the {wday:%m-%d} window: Nick orders this "
                    "team", sorted({x["entry"] for x in lines if x["team"] == m}, key=_entry_key))
            continue
        tight = next((m for m in sorted({x["team"] for x in lines if x.get("unblock")})
                      if not _room_all_the_way(world, m, [lines[i] for i in turn])), None)
        if tight is not None:                          # his clearing lines took the spot a later add needs
            stop(tight, f"with the lines that clear {tight}'s IL slot made first, his other lines for the {wday:%m-%d} "
                        f"window run out of active spots: Nick orders this team",
                 sorted({x["entry"] for x in lines if x["team"] == tight}, key=_entry_key))
            continue
        place = {i: k for k, i in enumerate(turn)}
        return {"sim": sim, "lines": [lines[i] for i in turn], "held": held, "queue": qa,
                "after": {place[j]: sorted(place[i] for i in ps) for j, ps in needs.items()},
                "stopped": sorted(list(teams_out.values()) + alone, key=lambda s_: (s_["team"], "waits" in s_))}


def _room_all_the_way(world: World, team: str, lines: list) -> bool:
    """Whether `team` never has more than its active spots as `lines` (the whole window's, in their final
    order) are made one by one. simulate checks this for the phases' own order; a blocked team's clearing
    lines come before it (rule 3), so its lines are walked again."""
    il = list(world.il.get(team, []))
    t = _Team([n for n in world.rosters.get(team, []) if n not in il], il)
    for x in lines:
        ph, n, mine = x["phase"], x["player"], x["team"] == team
        gone = [n] if (mine and ph in DROP_PHASES) or (ph == "trade" and x.get("other") == team) else []
        for g in gone + (list(x.get("with_drop") or []) if mine else []):
            if t.has(g):
                t.take(g)
        if not mine:
            continue
        if ph in ("il_place", "il_swap") and t.in_active(n) is not None:
            t.il.append(t.take(n))
        back = {"il_activate": n, "il_swap": x.get("other")}.get(ph)
        if back is not None and t.in_il(back) is not None:
            t.active.append(t.take(back))
        if ph in ("add", "trade") and not t.has(n):
            t.active.append(n)
        if ph != "trade" and len(t.active) > world.active_spots:      # a trade is one step: its lines, then a look
            return False
    return True


def unblock_plan(world: World, team: str, blockers: list, lines: list) -> tuple:
    """TR2 (12-21, Nick's hypotheticals 1 and 2; BUG_HUNT item 12). `team` has `blockers` in its IL
    slots, players not IL-eligible on the window day (rule 3: Yahoo allows the team no move but a
    drop while one sits there). `lines`: the team's checklist lines for this window (simulate's).
    (the lines to make FIRST, in order, "") when its own lines clear every blocker, or (None, why):
      - each blocker leaves his slot by one of the team's lines: a drop of him (C4; never a queued
        one), an activation of him (IL-X), or a swap whose player brought up is him (phase il_swap, "other"; the player sent down was
        already checked IL-eligible on the window day by simulate, else the team stopped there);
      - the drops first: the activating entries' own drops, then, only if the room is still short,
        the team's other plain drops (not a queued move's: G3d checks its add before its drop), in
        line order. Drops are the one move Yahoo allows while he's there;
      - then the activations and swaps; the room is counted from Yahoo's roster now, as the window
        applies them (an activation needs a free active spot; a swap trades one for one);
      - nothing else moves forward: an IL placement waits for the slots to be valid.
    Never picks a drop or a fix of its own (rule 16): a block its lines don't clear is (None, why)."""
    clear, gone = [], []
    for n in blockers:
        d = next((x for x in lines if x["phase"] == "drop_from_il" and not isinstance(x["entry"], str)
                  and _same(x["player"], n)), None)
        if d is not None:                              # C4: dropping him clears the slot
            gone.append(d)
            continue
        hit = next((x for x in lines if (x["phase"] == "il_activate" and _same(x["player"], n))
                    or (x["phase"] == "il_swap" and _same(x.get("other") or "", n))), None)
        if hit is None:
            return None, f"none of {team}'s lines for this window take {n} out of the slot (an IL-{n} with a drop, or a swap)"
        if hit not in clear:
            clear.append(hit)
    ents = {x["entry"] for x in clear if x["phase"] == "il_activate"}
    drops = gone + [x for x in lines if x["phase"] in ("drop_from_il", "drop") and x["entry"] in ents and x not in gone]
    rest = [x for x in lines if x["phase"] == "drop" and x not in drops and not isinstance(x["entry"], str)]
    il = list(world.il.get(team, []))
    t = _Team([n for n in world.rosters.get(team, []) if n not in il], il)

    def fits(drs):
        u = _Team(t.active, t.il)
        for d in drs:
            if u.has(d["player"]):
                u.take(d["player"])
        for x in clear:
            if x["phase"] == "il_activate":
                back = u.in_il(x["player"])
                if back is None:
                    return False
                u.il.remove(back)
                u.active.append(back)
                if len(u.active) > world.active_spots:
                    return False
            else:                                              # il_swap: one for one
                back, down = u.in_il(x["other"]), u.in_active(x["player"])
                if back is None or down is None:
                    return False
                u.il.remove(back)
                u.active.remove(down)
                u.active.append(back)
                u.il.append(down)
        return not any(u.in_il(n) is not None for n in blockers)

    use = list(drops)
    if not fits(use):
        for d in rest:
            use.append(d)
            if fits(use):
                break
        else:
            return None, (f"{team}'s lines for this window don't leave room for "
                          + ", ".join(f"IL-{x['player']}" for x in clear if x["phase"] == "il_activate")
                          + " (an activation needs an open active spot; its drop goes in the same entry)")
    return sorted(use, key=lambda x: lines.index(x)) + clear, ""


def _entry_key(eid) -> tuple:
    """A line's entry id for sorting: chat entries (ints) by number, then queued moves ("Q3") by Q."""
    if isinstance(eid, str):
        m_ = QUEUE_ID_RE.match(eid)
        return (1, int(m_.group("q")) if m_ else 0, eid)
    return (0, int(eid), "")


def checklist_path(base_path, week: int) -> Path:
    return Path(base_path) / CHECKLIST_DIR / f"move_checklist_week{int(week)}.json"


def format_checklist(cl: dict, states_by_entry: dict = None) -> list:
    out = [f"Week {cl['week']} window, {cl['window']} (closes {cl['closes'][11:16]} Pacific):"]
    if not cl["lines"] and not cl["stopped"]:
        out.append("  no chat moves to apply in this window")
    for x in cl["lines"]:
        st = (states_by_entry or {}).get(x["entry"], "pending")
        out.append(f"  {x['n']:2d}. [{st}] {x['text']}  (entry {x['entry']})")
    for s in cl["stopped"]:
        out.append(f"  {'NOT MADE' if s.get('waits') else 'STOPPED'} {s['team']} (entries {', '.join(map(str, s['entries']))}): {s['reason']}")
    for s in (cl.get("queue") or {}).get("stopped") or []:            # G3c
        out.append(f"  QUEUED {s['label']} NOT MADE ({s['text']}): {s['reason']}")
    return out


# =============================================================================
# verification (design s.6.4)
# =============================================================================

def _tx_time(t: dict) -> datetime:
    return datetime.fromisoformat(t["time"])


def in_window(world: World, t: dict) -> Optional[int]:
    """The fantasy week whose Monday window `t` was made in, or None."""
    d = date.fromisoformat(t["league_day"])
    w = world.week_of(d)
    if w is None or world.weeks[w][0] != d:
        return None
    if world.window_open(w) <= _tx_time(t) < world.window_close(d):
        return w
    return None


def _player_hits(txs, action, manager, name, side):
    hits = []
    for t in txs:
        for p in t["players"]:
            if p["action"] == action and (p[side] or {}).get("manager") == manager \
                    and _same(p["name"], name):
                hits.append(t)
    return hits


def il_shown(world: World, e: dict) -> bool:
    """Whether Yahoo's IL slots now show every IL part of `e` (made by the bot, by hand, or by the manager)."""
    il = list(world.il.get(e["parsed"].get("manager"), []))
    return all((_in(n, il) is None) == (ph == "il_activate") for ph, _m, n, _o in _parts(e)
               if ph in ("il_place", "il_activate", "add_il"))


def settled_himself(world: World, e: dict) -> str:
    """Nick, 12-28 (Benton posted Boozer off IL and Coby White on, then put Naz Reid there himself in Yahoo: the
    plan "could not be made", which stopped his two claims and every hub refresh): the newest thing a manager did
    wins. Why a pending plan of IL moves alone is finished before its window closes, or "":
      - Yahoo's IL slots already show it; or
      - nobody it activates is in an IL slot any more, nobody it places can go in (the slots are full), and every
        player in his slots is IL-eligible by his tag: he settled his slots another way.
    A plan with an add or a drop is never settled here; one whose slots are not valid still stops his team."""
    p = e["parsed"]
    if e["kind"] != "move" or p["add"] or p["drop"] or p.get("add_il") or not (p["il_place"] or p["il_activate"]):
        return ""
    m = p["manager"]
    il = list(world.il.get(m, []))
    if il_shown(world, e):
        return "Yahoo's IL slots already show it"
    if any(_in(n, il) is not None for n in p["il_activate"]) or len(il) < world.il_slots:
        return ""
    wday = date.fromisoformat(e["window"])
    if not all(world.il_eligible(n, wday)[0] for n in il):
        return ""
    return f"{m} set his own IL slots in Yahoo ({', '.join(il)}), so this plan isn't needed"


def verify(world: World, rows: list, states: list, *, run_id: str) -> tuple:
    """Check every pending entry against Yahoo's transaction log and live IL
    slots. Returns (new state rows, report). An entry becomes
      applied   every add, drop and trade part matched by a transaction in its
                window (right team, player, day) and, once the window has
                closed, its IL parts shown by Yahoo's IL slots;
      missing   the window closed without one of them;
      conflict  a player it reserved was taken by another team, or a part
                was applied twice.
    Plus every Yahoo transaction since ledger_verify_from outside a Monday
    window that no entry matches (rule 4), once each. The ledger never edits
    Yahoo or the logs.

    A stash ("+X to IL", S5): Yahoo logs only "add X" -- putting him in the IL
    slot is not a transaction. Its add is matched like any add; once the
    window has closed, Yahoo's IL slots should show him. If they show him
    active instead, the entry is still applied (the claim was honoured: the
    add, its budget week, the reservation) and the report carries a FLAG,
    not a failure; nothing is guessed about why.

    Rule 16 (S6): an entry with an add whose window closed with NOTHING of it
    in Yahoo but its drop (C5: the one move a blocked team may make) is CARRIED to the next window, not missing, when its team was
    blocked at that window (block_at_window: a player in an IL slot without an
    IL-eligible tag, per the latest tag record a run took in the window, on
    the IL slots kept at the close). No tag record in the window: missing, and
    its reason says "not carried". The IL slots at the close not on file yet:
    it stays pending, flagged, until they are. A carried entry is pending at
    its new window, its claim week, add and reservation unchanged; it is
    verified there like any entry, and can carry again. A move that depends on a
    claim carried from the same window is carried with it, whatever its own
    team's slots (Nick, 12-23; C10: _waits_with). Every carry is a
    "CLAIM CARRIED (rule 16)" flag; yahoo_week_flags adds a flag when the
    claims landing in one Yahoo week could pass Yahoo's own allowance."""
    ents = entries(rows, states)                       # S6: a carried entry at its new window
    waiting = {}                                       # C10: entry id -> why rule 16 can't say yet
    stamp = world.now.isoformat(timespec="seconds")
    new, report = [], {"applied": [], "missing": [], "conflict": [], "pending": [], "unmatched": [],
                       "carried": [], "flags": []}
    for e in ents:
        if state_of(e, states) != "pending":
            continue
        wday = date.fromisoformat(e["window"])
        ww = int(e["window_week"])
        close = world.window_close(wday)
        opened = world.window_open(ww)
        win = [t for t in world.transactions if opened <= _tx_time(t) < close]
        keys, unmatched, conflicts, made = [], [], [], []     # made: C5, his own drops made in the window
        for ph, m, n, other in _parts(e):
            if ph in ("add", "drop", "trade", "add_il", "trade_drop"):
                # TR2: a drop riding with a trade is Yahoo's own drop transaction, in the window (12-21:
                # the trade was tr.195 and its attached drop of Jalen Smith tr.196, the same minute)
                action = {"trade": "trade", "add_il": "add", "trade_drop": "drop"}.get(ph, ph)
                side = "from" if ph in ("drop", "trade_drop") else "to"
                hits = _player_hits(win, action, m, n, side)
                # C9: claimed, given up and claimed again is two entries, so two adds
                posted = sum(1 for x in ents if x["window"] == e["window"] and not x.get("voided")
                             for ph2, m2, n2, _o in _parts(x) if ph2 == ph and m2 == m and _same(n2, n))
                if len(hits) > max(1, posted) and ph not in ("drop", "trade_drop"):
                    conflicts.append(f"{m} {PART_LABEL.get(ph, 'gets ')}{n} was applied "
                                     f"{len(hits)} times ({', '.join(t['key'] for t in hits)})")
                if hits:
                    keys += [t["key"] for t in hits]
                    made.append(n if ph == "drop" else None)
                else:
                    unmatched.append(f"{m} drops {n} (with the trade)" if ph == "trade_drop"
                                     else f"{PART_LABEL.get(ph, m + ' gets ')}{n}")
            if ph in ("add", "trade", "add_il"):
                claimed = datetime.fromisoformat(e["claimed_at"])
                for t in world.transactions:
                    if _tx_time(t) <= claimed:
                        continue
                    for p in t["players"]:
                        to = (p["to"] or {}).get("manager")
                        if p["action"] in ("add", "trade") and to and to != m \
                                and _same(p["name"], n) and not _ledgers_own(ents, t, to, n):
                            conflicts.append(f"{n}, reserved by {m} (entry {e['id']}), was added by "
                                             f"{to} at {t['time'][:16].replace('T', ' ')} ({t['key']})")
        il_bad, il_flags = [], []
        il_parts = [(ph, n) for ph, m, n, _ in _parts(e) if ph in ("il_place", "il_activate", "add_il")]
        shown = bool(il_parts) and world.now >= opened and il_shown(world, e)
        own = settled_himself(world, e) if world.now < close else ""
        if il_parts and world.now >= close:
            if world.il_week != ww:
                il_bad.append(f"IL parts not checked: Yahoo's IL file is week {world.il_week}, "
                              f"not week {ww}")
            else:
                m = e["parsed"]["manager"]
                il_now = list(world.il.get(m, []))
                for ph, n in il_parts:
                    if any(x["id"] > e["id"] and not x.get("voided") and x["window"] == e["window"] and any(
                            m2 == m and ph2 in ("drop", "il_place", "il_activate") and _same(n2, n)
                            for ph2, m2, n2, _o in _parts(x)) for x in ents):
                        continue                       # a later move of the same window moved him again (C9)
                    if ph == "il_place" and _in(n, il_now) is None:
                        unmatched.append(f"IL+{n} (not in {m}'s IL slot after the window)")
                    if ph == "il_activate" and _in(n, il_now) is not None:
                        unmatched.append(f"IL-{n} (still in {m}'s IL slot after the window)")
                    if ph == "add_il" and _in(n, il_now) is None:
                        il_flags.append(f"+{n} to IL: Yahoo shows him in {m}'s active roster, not an IL "
                                        "slot, after the window (Yahoo logs only the add: the entry is "
                                        "applied; check his slot)")
        label = f"entry {e['id']} ({e['text']})"
        # TR1: Yahoo's transaction log carries no picks: a trade's picks are matched by the
        # config/TRADES.json row recorded for this entry (trade_record: after the bot's
        # confirmed approval, or `ledger.py record-trade`). Without it the entry stays pending.
        pick_wait, pick_note = "", ""
        if e["kind"] == "trade" and trade_picks(e["parsed"]):
            try:
                rec = world.trade_record_of(e["id"])
            except LedgerError:
                rec, pick_wait = None, "its picks can't be checked (config/TRADES.json is not part of this check)"
            else:
                if rec is None:
                    pick_wait = ("its picks are not recorded in config/TRADES.json yet (Yahoo's log carries no "
                                 "picks): the bot records them when it approves the trade; after an approval by "
                                 f"hand, python scripts\\ledger.py record-trade {e['id']}")
                else:
                    pick_note = f"picks recorded (config/TRADES.json trade {rec.get('trade_id')})"
        if conflicts:
            row = {"row": "state", "entry": e["id"], "state": "conflict", "at": stamp, "by": run_id,
                   "why": "; ".join(conflicts), "transactions": sorted(set(keys))}
            new.append(row)
            report["conflict"].append(f"{label}: {row['why']}")
        elif il_bad:
            report["pending"].append(f"{label}: {il_bad[0]}")
            report["flags"].append(f"{label}: {il_bad[0]}")
        elif not unmatched and pick_wait:                # TR1: players matched (or none); picks not yet
            report["pending"].append(f"{label}: {pick_wait}")
            if world.now >= opened:
                report["flags"].append(f"{label}: {pick_wait}")
        elif own:                                        # Nick, 12-28: his own IL change stands; the plan is moot
            new.append({"row": "state", "entry": e["id"], "state": "applied", "at": stamp, "by": run_id,
                        "why": own, "transactions": [],
                        **({} if il_shown(world, e) else {"settled": True})})
            report["applied"].append(f"{label}: {own}")
        elif not unmatched and (world.now >= close or not il_parts or shown):
            row = {"row": "state", "entry": e["id"], "state": "applied", "at": stamp, "by": run_id,
                   "why": "; ".join(["matched in Yahoo"] + ([pick_note] if pick_note else []) + il_flags),
                   "transactions": sorted(set(keys) | {k for c in e["carries"] for k in c.get("transactions") or []})}
            new.append(row)
            report["applied"].append(label)
            report["flags"] += [f"{label}: {f}" for f in il_flags]
        elif world.now >= close:
            in_yahoo = any(n is None for n in made)    # C5: a drop alone is what a blocked team may make
            r16 = _rule16(world, e, ww, wday, in_yahoo=in_yahoo)
            if r16["do"] == "missing" and not in_yahoo:
                r16 = _waits_with(ents, list(states) + new, waiting, e, wday, r16)        # C10
            if r16["do"] == "carry":
                row = {"row": "state", "entry": e["id"], "state": CARRIED, "at": stamp, "by": run_id,
                       "why": r16["why"], "transactions": sorted(set(keys)), "from_window": wday.isoformat(),
                       "window": r16["window"].isoformat(), "window_week": r16["window_week"],
                       "blocked_by": r16["blocked_by"], "tags_run": r16["tags_run"],
                       **({"waits_on": r16["waits_on"]} if r16.get("waits_on") is not None else {}),
                       **({"dropped": made} if made else {})}
                new.append(row)
                report["carried"].append(f"{label}: {row['why']}")
                report["flags"].append(f"CLAIM CARRIED (rule 16): {label}: {row['why']}")
                continue
            if r16["do"] == "wait":
                waiting[e["id"]] = r16["why"]
                report["pending"].append(f"{label}: {r16['why']}")
                report["flags"].append(f"{label}: {r16['why']}")
                continue
            row = {"row": "state", "entry": e["id"], "state": "missing", "at": stamp, "by": run_id,
                   "why": f"the {wday:%m-%d} window closed {close:%H:%M} without "
                          + ", ".join(unmatched) + (f"; {r16['why']}" if r16["why"] else ""),
                   "transactions": sorted(set(keys))}
            new.append(row)
            report["missing"].append(f"{label}: {row['why']}")
        else:
            report["pending"].append(f"{label}: waiting for {', '.join(unmatched) or 'the window to close'}")
    # rule 4: transactions outside a Monday window that match no entry
    seen = {r["key"] for r in states if r.get("row") == "unmatched"}
    first = world.verify_from
    if first is None:
        raise LedgerError("the world has no verify_from (roster_moves.ledger_verify_from)")
    season_first = min(a for a, _ in world.weeks.values())
    for t in world.transactions:
        d = date.fromisoformat(t["league_day"])
        if d < first or d < season_first or t["key"] in seen:
            continue
        if in_window(world, t) is not None:
            continue
        who = sorted({(p["to"] or {}).get("manager") or (p["from"] or {}).get("manager") or "?"
                      for p in t["players"]})
        what = ", ".join(f"{p['action']} {p['name']}" for p in t["players"])
        why = (f"{t['time'][:16].replace('T', ' ')} {'/'.join(who)}: {what} -- outside a Monday "
               "window, and no ledger entry matches it (rule 4)")
        new.append({"row": "unmatched", "key": t["key"], "at": stamp, "by": run_id, "why": why})
        report["unmatched"].append(why)
    # TR2 s.4: every live entry re-checked against the latest tags and rosters; a change is flagged
    # once (Nick's hypothetical 3: a swap posted Wednesday stops holding Friday: he hears it then)
    rrows, report["recheck"] = recheck_changes(world, rows, list(states) + new, stamp=stamp, run_id=run_id)
    new += rrows
    # TR2 s.5: a window add matching no claim, asked about once, the ruling ready to paste
    wrows, report["window_adds"] = window_add_questions(world, rows, list(states) + new, stamp=stamp, run_id=run_id)
    new += wrows
    report["flags"] += ([f"MISSING {x}" for x in report["missing"]]
                        + [f"CONFLICT {x}" for x in report["conflict"]]
                        + [f"UNMATCHED {x}" for x in report["unmatched"]]
                        + yahoo_week_flags(world, ents, list(states) + new)
                        + report["recheck"] + report["window_adds"])
    return new, report


def rechecked(world: World, rows: list, states: list) -> list:
    """TR2 s.4, GM6: [(live entry, why it no longer holds or "", the part that broke or None)], as at
    each entry's window: the one re-check, behind the RECHECK flag (recheck_changes) and the
    manager's own card (recheck_cards)."""
    lv = live(world, entries(rows, states), states)
    plans = {}
    return [(e, *_why_not(world, lv, e, plans, check_day=world.window_day(int(e["window_week"])))) for e in lv]


# GM6 (claude/HANDOFF_GM6_GM_AND_TRADE_WATCH_2026-12-22.md s.1): the manager's own card for a RECHECK

def plain_why(world: World, part: dict, why: str, wday: date, me: str) -> tuple:
    """(a plain sentence for manager `me`, waiting): why a live entry no longer holds, from the part
    that broke (simulate's "broken"). waiting: it was accepted on an injury entry and only waits for
    Yahoo's tag (il_entry_check's warning), so it never held yet. An unknown code is the ledger's own
    words."""
    n, m = part["player"], part["manager"]
    whose = "your" if m == me else f"{m}'s"
    code = part["code"]
    if code == "not_eligible":
        if part["phase"] == "il_place" and world.il_entry_check(n, wday)[0]:
            return (f"{n} has no injury tag in Yahoo yet, so he can't go into an IL slot. He needs one "
                    f"({', '.join(world.eligible_tags)}) by {_mon(wday)}.", True)
        is_ = ("is only listed as probable" if str(world.tag(n) or "").strip().upper() == "P"   # Yahoo's own tag
               else "is healthy")
        return f"{n} {is_}, so he can't go into an IL slot.", False
    if code in ("not_on_roster", "not_givers"):
        o = part.get("other") if code == "not_givers" else m
        return f"{n} isn't on {'your' if o == me else str(o) + chr(39) + 's'} roster any more.", False
    if code == "in_il":
        return f"{n} is already in an IL slot.", False
    if code == "not_in_il":
        return f"{n} isn't in {whose} IL slot any more.", False
    if code == "il_full":
        return f"{whose} IL slots are full, so {n} has nowhere to go.", False
    if code == "on_roster":
        return f"{n} is already on {whose} roster.", False
    if code == "roster_full":
        return f"{whose} roster has no open spot for {n}: it needs a drop.", False
    if code == "not_free":                              # C1
        o = part.get("other")
        return (f"{n} won't be off {'your' if o == me else str(o) + chr(39) + 's'} roster by then, so he can't be added. "
                "Nothing of the plan is made, so nobody is dropped for him."), False
    if code == "not_joining":
        return f"{n} doesn't join {'you' if m == me else m} at that window, so he can't be dropped then.", False
    if code == "started":                               # C11
        return f"{n}'s game has started, so Yahoo can't move him until tomorrow.", False
    if code == "traded_from_il":
        o = part.get("other")
        return f"{n} is in {'your' if o == me else str(o) + chr(39) + 's'} IL slot, and a player there can't be traded as entered.", False
    return why, False


def alternatives(world: World, rows: list, states: list, e: dict, part: dict) -> list:
    """[{"label", "entry", "price", "when"}]: the plans the ledger can name in place of an entry whose
    IL placement no longer holds. It only uses the players the entry itself names (nobody picks a
    drop for him, rule 16), and keeps a plan only when make_entry, the one check, would accept it
    with the entry gone:
      a claim with an IL placement   the claim, dropping the player who can't go to IL; or the claim
                                     straight into an open IL slot (a stash);
      a swap                         the activation, dropping the player who can't go to IL.
    "entry" is the ledger's text; "price" the pricing's (gm_price: "; without entry N" prices it as if
    the entry weren't there). Only for the next window: once it's open, moves are made in Yahoo."""
    ww = int(e["window_week"])
    if e["kind"] != "move" or part["code"] != "not_eligible" or part["phase"] != "il_place" \
            or ww != world.current_week() + 1:
        return []
    p, x, m = e["parsed"], part["player"], e["parsed"]["manager"]
    wday = world.window_day(ww)
    tail = f"; without entry {e['id']}"
    claim = f"Chat claim \u00b7 joins {_mon(wday)} \u00b7 week {int(e['claim_week'])} add"
    out = []
    for a in p["add"]:
        if not p["drop"] and not p["il_activate"]:
            out.append({"label": f"Add {a}, drop {x}", "entry": f"{m} move: +{a} -{x}",
                        "price": f"{m}: +{a} -{x} claim{tail}", "when": claim})
            out.append({"label": f"Add {a} straight to IL", "entry": f"{m} move: +{a} to IL",
                        "price": f"{m}: +{a} to IL claim{tail}", "when": claim})
    if not p["add"] and not p["drop"] and len(p["il_activate"]) == 1:
        y = p["il_activate"][0]
        out.append({"label": f"Activate {y}, drop {x}", "entry": f"{m} move: IL-{y} -{x}",
                    "price": f"{m}: IL-{y} -{x}{tail}", "when": f"{_mon(wday)} window"})
    gone = list(rows) + [{"row": "void", "entry": e["id"], "by": "a check", "on": "", "reason": "a check"}]
    keep = []
    for c in out:
        try:
            make_entry(world, c["entry"], gone, states)
        except EntryRefused:
            continue
        keep.append(c)
    return keep


def recheck_cards(world: World, rows: list, states: list) -> dict:
    """GM6: {manager: [card]}: each manager's live entries that no longer hold now (rechecked), in
    words for him, for his GM page and his GM only. A trade's are on both sides' cards. An entry that
    holds again, is voided, replaced or applied has no card. A new plan that settles what it was for
    replaces it (make_entry); any other entry beside it doesn't clear it, and the team's lines still stop
    at the window (checklist). A card: {"entry", "text", "window", "day", "head", "why", "reason" (the
    ledger's words), "alternatives"}."""
    out = {m: [] for m in world.managers}
    for e, why, part in rechecked(world, rows, states):
        if not why:
            continue
        wday = world.window_day(int(e["window_week"]))
        sides = [e["parsed"]["manager"]] if e["kind"] == "move" else [s["manager"] for s in e["parsed"]["sides"]]
        for m in sides:
            plain, waiting = plain_why(world, part, why, wday, m)
            what = "trade" if e["kind"] == "trade" else "plan"
            out[m].append({"entry": e["id"], "text": e["text"], "window": wday.isoformat(), "day": _mon(wday),
                           "head": f"Your {what} for {_mon(wday)} " + ("doesn't work yet" if waiting else
                                                                         "no longer works"),
                           "why": plain[:1].upper() + plain[1:], "reason": why,
                           "alternatives": [] if waiting else alternatives(world, rows, states, e, part)})
    return out


def recheck_changes(world: World, rows: list, states: list, *, stamp: str, run_id: str) -> tuple:
    """TR2 s.4 (12-21; BUG_HUNT item 13, Nick's hypothetical 3). Every live entry checked again
    against the latest tags and rosters, as at its window (simulate, the entry strict, IL
    eligibility by the tag alone on its window day: the words name that day, so they hold still
    from night to night). Compared with the entry's last "recheck" row (none: it held): a change
    is a new row and ONE flag ("RECHECK ...": it stopped holding, and why; "RECHECK OK": it holds
    again). Nothing else: the entry stays as it is (a claim stands, rule 12), and the checklist at
    the window decides as before. ([rows], [flags])."""
    last = {}
    for r in states:
        if r.get("row") == "recheck":
            last[r["entry"]] = r
    out, flags = [], []
    for e, why, part in rechecked(world, rows, states):
        wday = world.window_day(int(e["window_week"]))
        prev = last.get(e["id"])
        was = "" if prev is None or prev["ok"] else prev["why"]
        if why == was:
            continue
        out.append({"row": "recheck", "entry": e["id"], "ok": not why, "why": why, "at": stamp, "by": run_id})
        who = (e["parsed"]["manager"] if e["kind"] == "move"
               else " and ".join(s["manager"] for s in e["parsed"]["sides"]))
        label = f"entry {e['id']} ({e['text']})"
        if why:
            only = part is not None and part["code"] in ENTRY_CODES          # C1: the team goes on
            flags.append(f"RECHECK {who}: {label} no longer holds for the {_mon(wday)} window: {why}. As it "
                         "stands, " + ("nothing of it is made at that window" if only else
                                       f"{who}'s lines stop at that window: a new plan before then"))
        else:
            flags.append(f"RECHECK OK {who}: {label} holds again for the {_mon(wday)} window")
    return out, flags


def window_add_questions(world: World, rows: list, states: list, *, stamp: str, run_id: str) -> tuple:
    """TR2 s.5 (12-21; BUG_HUNT item 14; Nick: hand-made window moves must never cost the next
    week's adds). Every add made in THIS fantasy week's Monday window (Yahoo's log) that the one
    rule (transaction_rulings.add_budget_week, the ledger's claims and the rulings) counts in the
    window's own week: no ledger claim matches it and no ruling places it. It may be a group-chat
    claim that never reached the ledger (12-21: Hayden's and Benton's), or the manager's own
    window add; only Nick knows. Each is asked about ONCE ("WINDOW ADD ...: needs a claim-week
    ruling?") with the claim_week ruling ready to paste; never written here. The commissioner's
    queued window moves (G3c: window adds by design) are left out. ([rows], [flags])."""
    from . import transaction_rulings as tr
    try:
        wk = world.current_week()
    except LedgerError:
        return [], []
    seen = {r["key"] for r in states if r.get("row") == "window_add"}
    claims = budget_claims(entries(rows, states))
    sched = {"weeks": [{"week": w, "start_date": a.isoformat(), "end_date": b.isoformat()}
                       for w, (a, b) in sorted(world.weeks.items())]}
    queued = [(r["parsed"]["manager"], n, r["window"]) for r in queue_rows(rows)
              for n in list(r["parsed"].get("add") or []) + list(r["parsed"].get("add_il") or [])
              + ([r["backup"]] if r.get("backup") else [])]
    out, flags = [], []
    for t in world.transactions:
        if t["key"] in seen or in_window(world, t) != wk:
            continue
        asked = []
        for p in t["players"]:
            m = (p["to"] or {}).get("manager")
            if p["action"] != "add" or not m:
                continue
            if any(qm == m and qw == t["league_day"] and _same(qn, p["name"]) for qm, qn, qw in queued):
                continue
            day = date.fromisoformat(t["league_day"])
            try:
                bw = tr.add_budget_week({"date": t["league_day"], "manager": m, "player": p["name"]},
                                        world.rulings or [], sched, ledger=claims)
            except tr.RulingError as err:
                asked.append(f"WINDOW ADD {m}: +{p['name']} in the {_mon(day)} window ({t['key']}) can't be "
                             f"placed in a budget week: {err}")
                continue
            if bw != wk:
                continue
            ruling = {"kind": "claim_week", "manager": m, "player": p["name"], "type": "add",
                      "transaction_date": t["league_day"], "claim_week": wk - 1, "by": commissioner_of(world),
                      "on": world.now.date().isoformat(),
                      "reason": (f"Claimed in the group chat in week {wk - 1}; not entered in the ledger before the "
                                 f"window, so ruled by hand; applied in Yahoo {_mon(day)} in week {wk}'s Monday "
                                 "window (rule 7).")}
            asked.append(f"WINDOW ADD {m}: +{p['name']} at {t['time'][11:16]} in the {_mon(day)} window ({t['key']}) "
                         f"matches no ledger claim, so it counts in week {wk}'s adds. Needs a claim-week ruling? If "
                         f"it was a group-chat claim from week {wk - 1}, add this to config/TRANSACTION_RULINGS.json's "
                         f"\"rulings\": {json.dumps(ruling, ensure_ascii=False)}. If it was his own week-{wk} add, "
                         "nothing to do")
        if asked:
            out.append({"row": "window_add", "key": t["key"], "at": stamp, "by": run_id, "why": "; ".join(asked)})
            flags += asked
    return out, flags


# =============================================================================
# rule 16 (S6): a claim blocked at its window carries to the next one
# =============================================================================

def block_at_window(world: World, manager: str, week: int) -> dict:
    """Was `manager`'s team BLOCKED at week `week`'s window close (rule 3: a
    player in an IL slot without an IL-eligible tag, tag_il_eligible)? Read
    from facts only, never guessed:
      the tags: the latest tag record a run took in the window (12:01 AM to
        the close; World.window_tags -> tag_records.window_record). A player
        the record does not tag is untagged (the record lists tagged players);
      the IL slots: as kept at the close (World.close_il ->
        closing_line.il_at_close), else Yahoo's IL file when it is that week's
        (IL slots are fixed from the close to the next window, rule 5).
    {"state": "blocked" | "clear" | "no_tags" | "no_il_yet" | "no_il",
     "blocked_by": [{"player", "tag"}], "tags_run", "text"}."""
    from .data_loader import PlayerIndex
    day = world.window_day(week)
    rec = world.window_tags(int(week)) if world.window_tags is not None else None
    if rec is None:
        return {"state": "no_tags", "blocked_by": [], "tags_run": None,
                "text": f"no tag record was taken in the {day:%m-%d} window, so a block can't be shown"}
    il = world.close_il(int(week)) if world.close_il is not None else None
    if il is None:
        if int(world.il_week) == int(week):
            il = world.il
        elif int(world.il_week) < int(week):
            return {"state": "no_il_yet", "blocked_by": [], "tags_run": rec["run_id"],
                    "text": f"rule 16 not checked yet: Yahoo's IL file is week {world.il_week}, not week "
                            f"{week} (the sync after the close has not run)"}
        else:
            return {"state": "no_il", "blocked_by": [], "tags_run": rec["run_id"],
                    "text": f"the IL slots at the {day:%m-%d} window are not on file (no copy kept at the "
                            f"close; Yahoo's IL file is week {world.il_week}), so a block can't be shown"}
    tags = PlayerIndex(dict(((rec.get("tags") or {}).get("rostered")) or {}))
    when = f"tags of run {rec['run_id']}, {str(rec.get('taken_at', ''))[11:16]}"
    bad = []
    for n in il.get(manager, []):
        t = tags.get(n)
        if not tag_il_eligible(t, world.eligible_tags):
            bad.append({"player": n, "tag": (str(t).strip() or None) if t else None})   # Yahoo's own tag
    if not bad:
        return {"state": "clear", "blocked_by": [], "tags_run": rec["run_id"],
                "text": f"{manager}'s IL slots were valid at the window ({when})"}
    what = "; ".join(f"{b['player']} in an IL slot, " + (f"tagged {b['tag']}" if b["tag"] else "untagged")
                     for b in bad)
    return {"state": "blocked", "blocked_by": bad, "tags_run": rec["run_id"],
            "text": f"{manager}: blocked at the {day:%m-%d} window: {what} ({when})"}


def _ledgers_own(ents: list, t: dict, manager: str, name: str) -> bool:
    """C9: Yahoo's transaction `t` gives `name` to `manager` by an entry's own part (he was claimed, given
    up in the chat and claimed again): the ledger's own moves, never a conflict."""
    return any(e["window"] == t["league_day"] and not e.get("voided") and any(
        ph in JOIN_PHASES + ("trade",) and m == manager and _same(n, name) for ph, m, n, _o in _parts(e))
        for e in ents)


def _waits_with(ents: list, states: list, waiting: dict, e: dict, wday: date, r16: dict) -> dict:
    """C10 (Nick, 12-23: "A claim that depends on a carried claim carries too"): the answer for a move
    entry rule 16 itself doesn't carry, when an entry it depends on (depends: it adds the player that one
    drops, or drops the player that one adds) was carried from this window: carried to the same window.
    While that one waits for its answer (`waiting`), so does this one. Else `r16`, unchanged."""
    if e["kind"] != "move":
        return r16
    here = [x for x in ents if not x.get("voided") and (x["window"] == wday.isoformat() or any(
        c["from_window"] == wday.isoformat() for c in x["carries"]))]
    parts = [{"phase": ph, "manager": m, "player": n, "entry": x["id"]} for x in here for ph, m, n, _o in _parts(x)]
    for j, (i,) in sorted(depends(parts).items()):
        p = parts[i]["entry"]
        if parts[j]["entry"] != e["id"]:
            continue
        if p in waiting:
            return {"do": "wait", "why": f"it depends on entry {p}: {waiting[p]}"}
        row = next((r for r in reversed(states) if r.get("row") == "state" and r["entry"] == p
                    and r["state"] == CARRIED and r["from_window"] == wday.isoformat()), None)
        if row is None:
            continue
        nday = date.fromisoformat(row["window"])
        n, pm = parts[j]["player"], parts[i]["manager"]
        return {"do": "carry", "window": nday, "window_week": int(row["window_week"]), "blocked_by": [],
                "tags_run": row.get("tags_run"), "waits_on": p,
                "why": ((f"it adds {n}, whom {pm} drops with entry {p}" if parts[j]["phase"] in JOIN_PHASES
                         else f"it drops {n}, who joins {pm} with entry {p}")
                        + f", and that one was carried: carried with it to the {_mon(nday)} window (rule 16)"
                        + (f": the week {e['claim_week']} add stays used and the player(s) stay reserved"
                           if entry_adds(e["parsed"]) else ""))}
    return r16


def _rule16(world: World, e: dict, ww: int, wday: date, *, in_yahoo: bool) -> dict:
    """What rule 16 makes of an entry whose window `ww` closed without all of
    it in Yahoo: {"do": "carry" | "wait" | "missing", "why", and for a carry
    "window", "window_week", "blocked_by", "tags_run"}. "missing" carries the
    not-carried reason in "why" ("" when rule 16 has nothing to say)."""
    if e["kind"] == "trade":
        if in_yahoo:
            return {"do": "missing", "why": ""}
        hit = [b for b in (block_at_window(world, s_["manager"], ww) for s_ in e["parsed"]["sides"])
               if b["state"] == "blocked"]
        return {"do": "missing", "why": (f"not carried: rule 16 covers claims, not trades ({hit[0]['text']})"
                                         if hit else "")}
    if not entry_adds(e["parsed"]):
        return {"do": "missing", "why": ""}           # no claim: rule 16 carries claims only
    if in_yahoo:
        return {"do": "missing", "why": "not carried (rule 16): part of it is in Yahoo, so the team "
                                        "was not blocked"}
    b = block_at_window(world, e["parsed"]["manager"], ww)
    if b["state"] == "no_il_yet":
        return {"do": "wait", "why": b["text"]}
    if b["state"] != "blocked":
        return {"do": "missing", "why": f"not carried (rule 16): {b['text']}"}
    nxt = int(ww) + 1
    if nxt not in world.weeks:
        return {"do": "missing", "why": f"not carried (rule 16): {b['text']}, but week {nxt} has no "
                                        "window in the schedule"}
    nday = world.window_day(nxt)
    return {"do": "carry", "window": nday, "window_week": nxt, "blocked_by": b["blocked_by"],
            "tags_run": b["tags_run"],
            "why": f"{b['text']}; carried to the {_mon(nday)} window (rule 16): the week "
                   f"{e['claim_week']} add stays used and the player(s) stay reserved"}


def yahoo_week_flags(world: World, ents: list, states: list) -> list:
    """S6: a "YAHOO ADDS" flag for each team and window where a CARRIED claim
    lands (rule 16) and Yahoo's own count of that fantasy week's adds could
    pass roster_moves.yahoo_max_adds_setting (6; LEAGUE_RULES "Yahoo's own add
    limit": Nick raises the allowance by hand). Yahoo's week W counts every add
    made in W's window: the adds already made there, the claims still to land
    there (carried or not), and his own week-W adds still in his budget (the
    worst case: he may make them). Without a carry this is at most 3 + 3."""
    lv = live(world, ents, states)
    keys = sorted({(e["parsed"]["manager"], int(e["window_week"])) for e in lv
                   if e["kind"] == "move" and e["carries"] and entry_adds(e["parsed"])},
                  key=lambda k: (k[1], k[0]))
    if not keys:
        return []
    if world.yahoo_max_adds is None:
        raise LedgerError("the world has no yahoo_max_adds (roster_moves.yahoo_max_adds_setting): a "
                          "carried claim's Yahoo week can't be checked")
    out = []
    for m, w in keys:
        day = world.window_day(w)
        landing, n_carried = [], 0
        for e in lv:
            if e["kind"] != "move" or e["parsed"]["manager"] != m or int(e["window_week"]) != w:
                continue
            for n in entry_adds(e["parsed"]):
                if not claim_in_log(world.transactions, {"manager": m, "player": n, "window": e["window"]}):
                    landing.append(n)
                    n_carried += bool(e["carries"])
        opened, close = world.window_open(w), world.window_close(day)
        made = [p["name"] for t in world.transactions if opened <= _tx_time(t) < close
                for p in t["players"] if p["action"] == "add" and (p["to"] or {}).get("manager") == m]
        own = max(0, world.budget - len(adds_used(world, ents, states, w).get(m, [])))
        total = len(made) + len(landing) + own
        if total > world.yahoo_max_adds:
            out.append(f"YAHOO ADDS {m}, week {w}: up to {total} adds in Yahoo's week {w} ({len(landing)} "
                       f"claim(s) to apply in the {_mon(day)} window, {n_carried} of them carried (rule 16); "
                       f"{len(made)} already made there; up to {own} of his own week-{w} adds), over "
                       f"Yahoo's allowance of {world.yahoo_max_adds}: raise his allowance in Yahoo before "
                       "the window")
    return out


# =============================================================================
# shadow mode: the ledger's counts beside the rulings'
# =============================================================================

def shadow_compare(base_path, schedule: dict, ents: list) -> dict:
    """{"differences": [...], "error": str|None}: every (budget week, manager)
    whose add count differs between the TRANSACTION_RULINGS count (what the
    engine prints, in shadow mode) and the ledger's (claims matched to their
    claim week). A ruling that contradicts a ledger claim is reported, not
    raised: shadow mode reports disagreements."""
    from . import transaction_rulings as tr
    base = Path(base_path)
    claims = budget_claims(ents)
    a = tr.adds_by_budget_week(base, schedule, ledger=None)
    try:
        b = tr.adds_by_budget_week(base, schedule, ledger=claims)
    except tr.RulingError as e:
        return {"differences": [], "error": str(e), "rulings": a, "ledger": None}
    diffs = []
    for w in sorted(set(a) | set(b)):
        for m in sorted(set(a.get(w, {})) | set(b.get(w, {}))):
            x, y = sorted(a.get(w, {}).get(m, [])), sorted(b.get(w, {}).get(m, []))
            if x != y:
                diffs.append({"week": w, "manager": m, "rulings": x, "ledger": y,
                              "text": f"week {w} {m}: rulings count {len(x)} ({', '.join(x) or '-'}), "
                                      f"the ledger {len(y)} ({', '.join(y) or '-'})"})
    return {"differences": diffs, "error": None, "rulings": a, "ledger": b}


# =============================================================================
# on mode: pending moves for the roster plan (design s.6.3)
# =============================================================================

def known_moves(base_path=".", now: datetime = None) -> dict:
    """{window week: {manager: {"il_place", "drop", "add", "il_activate"}}}
    (plus "add_il" for a stash, S5: roster_plan._apply_known puts him straight
    into IL after the window's activations, as advice_v2.known_for writes an
    il_stash move) from every pending, unvoided entry whose window is still open: the roster
    plan's KNOWN pickups (roster_plan.build(known=...)). Read only in "on"
    mode (roster_plan.for_run asks mode() first). A trade is a drop for the
    giver and an add for the getter."""
    from .league_clock import league_now
    from . import price_lock
    now = now or league_now()
    rows = read_rows(base_path)
    states = read_states(base_path)
    out, traded = {}, set()
    for e in entries(rows, states):                    # S6: a carried claim at its new window
        if state_of(e, states) != "pending":
            continue
        if now >= price_lock.window_close(date.fromisoformat(e["window"])):
            continue
        w = out.setdefault(int(e["window_week"]), {})
        for ph, m, n, other in _parts(e):
            if ph == "trade_drop":                     # TR2: the drop riding with the trade is a drop
                w.setdefault(m, {"il_place": [], "drop": [], "add": [], "il_activate": []})["drop"].append(n)
                continue
            if ph == "trade":
                traded |= {m, other}
                w.setdefault(other, {"il_place": [], "drop": [], "add": [], "il_activate": []})["drop"].append(n)
                ph = "add"
            if ph == "add_il":                         # S5: roster_plan._apply_known's stash key
                w.setdefault(m, {"il_place": [], "drop": [], "add": [], "il_activate": []}) \
                    .setdefault("add_il", []).append(n)
                continue
            w.setdefault(m, {"il_place": [], "drop": [], "add": [], "il_activate": []})[ph].append(n)
    for w in out.values():                             # rule 12: a stash dropped as he joins is a plain add
        for mv in w.values():
            for n in list(mv.get("add_il") or []):
                if any(_same(n, d) for d in mv["drop"]):
                    mv["add_il"].remove(n)
                    mv["add"].append(n)
            if "add_il" in mv and not mv["add_il"]:
                del mv["add_il"]
            _net(mv)
    _as_yahoo_has_it(base_path, out, traded)
    return out


def _as_yahoo_has_it(base_path, out: dict, traded: set) -> None:
    """Nick, 12-28: one outdated entry must not stop the hub for everyone. For the next window's known moves, on
    ROSTERS.json and IL_SLOTS.json: a part Yahoo already shows is taken out, and a manager whose rest still
    can't be made (his lines stop on the checklist too) is planned without it, with a printed note. A manager
    in a pending trade is left as he is: half a trade would put a player on two teams. Changes `out`."""
    from .roster_plan import IL_FILE
    base = Path(base_path)
    rp, ip = base / "config" / "ROSTERS.json", base / IL_FILE
    if not out or not rp.is_file() or not ip.is_file():
        return
    blob = json.loads(rp.read_text(encoding="utf-8"))
    rosters, slots = blob.get("rosters", blob), json.loads(ip.read_text(encoding="utf-8")).get("slots") or {}
    w = min(out)
    shape = roster_shape()
    for m in list(out[w]):
        if m in traded or not isinstance(rosters.get(m), list):
            continue
        mv, il = out[w][m], list(slots.get(m) or [])
        has = list(rosters[m])
        up = [n for n in has if _in(n, il) is None]
        new = {k: list(v) if isinstance(v, list) else v for k, v in mv.items()}
        new["il_place"] = [n for n in mv["il_place"] if _in(n, il) is None]
        new["il_activate"] = [n for n in mv["il_activate"] if _in(n, up) is None]
        adds = list(mv["add"]) + list(mv.get("add_il") or [])
        new["drop"] = [n for n in mv["drop"] if _in(n, has) is not None or _in(n, adds) is not None]
        new["add"] = [n for n in mv["add"] if _in(n, has) is None]
        why = next((f"{n} isn't in his active roster" for n in new["il_place"] if _in(n, up) is None), "") \
            or next((f"{n} isn't in an IL slot" for n in new["il_activate"] if _in(n, il) is None), "")
        left = [n for n in il if _in(n, new["il_activate"]) is None and _in(n, new["drop"]) is None]
        if not why and len(left) + len(new["il_place"]) + len(new.get("add_il") or []) > shape[1]:
            why = "his IL slots are full"
        if why:
            print(f"  ledger: {m}'s posted moves for week {w} can't be made as Yahoo stands ({why}): "
                  "the plan is priced without them")
            del out[w][m]
        else:
            out[w][m] = new


def _net(mv: dict) -> None:
    """Two entries of one window that undo each other, netted for the roster plan, in place (it reads one
    list of each kind, not the order): a player claimed, given up and claimed again joins once; one
    activated and then dropped is dropped; one placed and activated stays where he was."""
    def out_of(k, n):
        mv[k].remove(_in(n, mv[k]))
    for n in list(mv["add"]):
        if sum(_same(n, x) for x in mv["add"]) > 1 and _in(n, mv["drop"]) is not None:
            out_of("add", n)
            out_of("drop", n)
    for n in list(mv["il_activate"]):
        if _in(n, mv["drop"]) is not None:
            out_of("il_activate", n)
        elif _in(n, mv["il_place"]) is not None:
            out_of("il_activate", n)
            out_of("il_place", n)


# =============================================================================
# the hub (design s.3, s.6.3): facts update as soon as an entry lands
# =============================================================================

def _mon(d: date) -> str:
    return f"{d:%a} {d:%m-%d}"


FEED_STATE = {"pending": "Pending", "applied": "Applied", "missing": "Missing", "conflict": "Conflict",
              "void": "Voided", "carried": "Carried"}


def hub_view(base_path, now: datetime, nba_schedule, *, feed_days: int = 7) -> dict:
    """What the hub shows from the ledger, as of `now`:
      claimed   {player: {"manager", "window", "entry"}}   live claims: off the free agents
      dropped   {player: {"manager", "window", "entry"}}   live chat drops: on them,
                                                           "available from Mon MM-DD"
      joins     {manager: [{"player", "window", "entry", "text"}]}
      chips     {manager: {player: [chip]}}               "leaves Mon MM-DD", "IL from ...",
                                                           "active from ..."
      pending_adds {claim week: {manager: [player]}}      live claims not yet in Yahoo
      live_claims  [{"manager", "player", "window", "claim_week", "entry"}]
                                                           the same claims, one row each
                                                           (the moves by budget week)
      feed      [moves-feed items], the entries claimed in the last `feed_days`
                days or still pending, with their states
    Live = pending, unvoided, its window not yet closed."""
    from . import price_lock
    base = Path(base_path)
    rows, states = read_rows(base), read_states(base)
    ents = entries(rows, states)                       # S6: a carried claim at its new window
    out = {"claimed": {}, "dropped": {}, "joins": {}, "chips": {}, "pending_adds": {}, "live_claims": [],
           "feed": []}
    since = now.date() - timedelta(days=feed_days - 1)
    for e in ents:
        st = state_of(e, states)
        wday = date.fromisoformat(e["window"])
        open_ = now < price_lock.window_close(wday, nba_schedule)
        live_ = st == "pending" and open_
        claimed = datetime.fromisoformat(e["claimed_at"])
        if live_:
            for ph, m, n, other in _parts(e):
                info = {"manager": m, "window": e["window"], "entry": e["id"]}
                chips = out["chips"].setdefault(m, {})
                if ph in ("add", "add_il"):
                    out["dropped"].pop(n, None)
                    out["claimed"][n] = info
                    out["joins"].setdefault(m, []).append(
                        {"player": n, "window": e["window"], "entry": e["id"],
                         "text": f"+ {n} joins {_mon(wday)}{' to IL' if ph == 'add_il' else ''} "
                                 f"(claimed {_mon(claimed.date())})"})
                    out["pending_adds"].setdefault(int(e["claim_week"]), {}).setdefault(m, []).append(n)
                    out["live_claims"].append({"manager": m, "player": n, "window": e["window"],
                                               "claim_week": int(e["claim_week"]), "entry": e["id"]})
                elif ph == "drop":
                    out["claimed"].pop(n, None)
                    out["dropped"][n] = info
                    chips.setdefault(n, []).append({"text": f"leaves {_mon(wday)}", "kind": "out"})
                elif ph == "trade_drop":                 # TR2: rides with the trade
                    out["claimed"].pop(n, None)
                    out["dropped"][n] = info
                    chips.setdefault(n, []).append({"text": f"leaves {_mon(wday)} (with the trade)", "kind": "out"})
                elif ph == "il_place":
                    chips.setdefault(n, []).append({"text": f"IL from {_mon(wday)}", "kind": "il"})
                elif ph == "il_activate":
                    chips.setdefault(n, []).append({"text": f"active from {_mon(wday)}", "kind": "new"})
                elif ph == "trade":
                    out["chips"].setdefault(other, {}).setdefault(n, []).append(
                        {"text": f"traded to {m} {_mon(wday)}", "kind": "out"})
                    out["joins"].setdefault(m, []).append(
                        {"player": n, "window": e["window"], "entry": e["id"],
                         "text": f"\u21c4 {n} joins {_mon(wday)} (trade with {other})"})
        if st == "pending" or claimed.date() >= since:
            sr = state_row(e, states) or {}
            out["feed"].append(feed_item(dict(e, settled=sr["why"]) if st == "applied" and sr.get("settled") else e,
                                         st, claimed, wday))
    return out


def counted_adds_by_week(base_path, schedule: dict, view: dict, *, ledger_mode: str = None) -> dict:
    """{budget week: {manager: [player]}}: the hub's add count and the weekly
    report's (5g s.1), one rule. Yahoo's synced adds placed by
    transaction_rulings.add_budget_week (the ledger's claim weeks in "on"
    mode), plus, in "on" mode, every live claim not yet in Yahoo in its claim
    week (hub_view's pending_adds): a claim is used the moment it is posted
    (rules 10 and 12). `view` is hub_view's."""
    from . import transaction_rulings as tr
    out = {w: {m: list(v) for m, v in by.items()} for w, by in tr.adds_by_budget_week(base_path, schedule).items()}
    if (ledger_mode or mode()) == "on":
        for w, by in (view["pending_adds"] or {}).items():
            for m, v in by.items():
                out.setdefault(int(w), {}).setdefault(m, []).extend(v)
    return out


def counted_adds(base_path, schedule: dict, week: int, view: dict, *, ledger_mode: str = None) -> dict:
    """{manager: [player]} counted against budget week `week`
    (counted_adds_by_week)."""
    return counted_adds_by_week(base_path, schedule, view, ledger_mode=ledger_mode).get(int(week), {})


def coming_pool(view: dict) -> tuple:
    """(reserved, freed) for the coming week's free-agent pool, from hub_view:
    every player a live claim reserves (rule 10) and every player a live chat
    drop frees (rule 11), each a PlayerIndex {name: {"manager", "window",
    "entry"}} so spellings match. data_loader.free_agents applies it."""
    from .data_loader import PlayerIndex
    return PlayerIndex(dict(view["claimed"])), PlayerIndex(dict(view["dropped"]))


def feed_item(e: dict, st: str, claimed: datetime, wday: date) -> dict:
    """One ledger entry as the hub's moves feed shows it, beside Yahoo's
    transactions (transaction_log.feed_item's shape). `e` at its current
    window (carried); a pending entry with a carry reads "Carried" (S6)."""
    from .transaction_log import PART_MARKER
    p = e["parsed"]
    if e["kind"] == "trade":
        parts = [{"kind": "trade", "marker": PART_MARKER["trade"],
                  "text": f"{s['manager']} gets {', '.join(list(s['gets']) + list(s.get('picks') or []))}"}
                 for s in p["sides"]]
        # TR2: a drop riding with the trade, as one more TRADE part (hub_v2.market.is_trade reads a
        # ledger item as a trade only while every part is one), with the drop's marker
        parts += [{"kind": "trade", "marker": PART_MARKER["drop"], "text": f"{s['manager']} drops {', '.join(s['drops'])}"}
                  for s in p["sides"] if s.get("drops")]
        who = "Trade:"
        note = f"agreed in the group chat; takes effect {_mon(wday)}"
    else:
        parts = ([{"kind": "add", "marker": PART_MARKER["add"], "text": f"claimed {n}"} for n in p["add"]]
                 + [{"kind": "drop", "marker": PART_MARKER["drop"], "text": f"dropped {n}"} for n in p["drop"]]
                 + [{"kind": "il", "marker": "IL", "text": f"{n} to IL"} for n in p["il_place"]]
                 + [{"kind": "il", "marker": "IL", "text": f"{n} off IL"} for n in p["il_activate"]]
                 + [{"kind": "add", "marker": PART_MARKER["add"], "text": f"claimed {n} to IL"}
                    for n in p.get("add_il") or []])
        who = p["manager"]
        src = f"GM #{e['gm']}" if e.get("gm") else "group chat"      # GM4: the receipt
        note = (f"{src}; week {e['claim_week']} budget; applied {_mon(wday)}" if entry_adds(p)
                else f"{src}; applied {_mon(wday)}")
    cs = e.get("carries") or []
    if st == "pending" and cs:                         # S6, rule 16: short, per the brief s.3
        st = CARRIED
        bl = ", ".join(b["player"] for b in cs[-1].get("blocked_by") or []) or "a player"
        note = (f"{'GM #' + e['gm'] if e.get('gm') else 'group chat'}; "
                + (f"week {e['claim_week']} budget; " if entry_adds(p) else "") + f"carried to {_mon(wday)}: "
                + ("it waits for another move carried there" if cs[-1].get("waits_on") is not None        # C10
                   else f"blocked at the window ({bl} in an IL slot)"))
    if e.get("settled"):                                  # 12-28: he set his slots another way
        note += f"; not made: {e['settled']}"
    if e.get("voided"):
        note += f"; voided: {e['voided']['reason']}"
    return {"_ts": int(claimed.timestamp()), "day": claimed.strftime("%a"),
            "date": f"{claimed.month}/{claimed.day}", "time": claimed.strftime("%I:%M %p").lstrip("0"),
            "who": who, "what": ", ".join(x["text"] for x in parts), "parts": parts, "note": note,
            "state": FEED_STATE[st], "kind": "ledger"}


YAHOO_ADD_URL = "https://basketball.fantasysports.yahoo.com/nba/{league}/addplayer?apid={pid}"


def yahoo_add_url(league_key: str, yahoo_id) -> str:
    """Yahoo's add page for a player (Nick tested it 11-08: league 16778, Ty
    Jerome 6212). The id is the number after "p." in a player key."""
    m = re.search(r"\.l\.(\d+)", str(league_key or ""))
    if not m:
        raise ValueError(f"no league id in league key {league_key!r}")
    return YAHOO_ADD_URL.format(league=m.group(1), pid=int(yahoo_id))


def yahoo_id_pairs(base_path, transactions: list = None) -> list:
    """Every (source, player name, Yahoo id) on file, in yahoo_ids' order:
    PLAYERLIST's yahoo_id column (written by every fetch since F8), then the
    transaction log's player keys. Duplicates are kept: yahoo_ids builds its
    index from them (the first source wins a name it shares with the log), and
    the Yahoo bot refuses a name with two ids (yahoo_bot.resolve_player_ids, G3b)."""
    import pandas as pd
    out = []
    pl = Path(base_path) / "data" / "PLAYERLIST.xlsx"
    if pl.is_file():
        frame = pd.read_excel(pl)
        if "yahoo_id" in frame.columns:
            for n, y in zip(frame["player_name"], frame["yahoo_id"]):
                if pd.notna(y):
                    out.append(("playerlist", str(n), int(y)))
    for t in transactions or []:
        for pp in t.get("players", []):
            mm = re.search(r"\.p\.(\d+)$", str(pp.get("player_key") or ""))
            if mm:
                out.append(("transactions", str(pp["name"]), int(mm.group(1))))
    return out


def yahoo_ids(base_path, transactions: list = None):
    """PlayerIndex {player name: Yahoo id} from PLAYERLIST's yahoo_id column
    (written by every fetch since F8), then the transaction log's player
    keys. A name in neither has no link; nothing is guessed."""
    from .data_loader import PlayerIndex
    out = {}
    for src, n, y in yahoo_id_pairs(base_path, transactions):
        if src == "playerlist":
            out[n] = y
        else:
            out.setdefault(n, y)
    return PlayerIndex(out)


def checklist_for_nick(cl: dict, rows: list, states: list, *, ids=None,
                       league_key: str = None, managers: list = None) -> list:
    """The checklist as Nick reads it (F6, 11-09: off the hub, his alone):
    per team, teams in the order their first step comes, each step keeping its
    number in the one order across teams; a stopped team with the reason and
    the entries it holds; each add with its Yahoo add link when the player's
    id is known (F8). Lines of text."""
    sts = {e["id"]: shown_state(e, states) for e in entries(rows)}     # S6: "carried" shows
    by_id = {e["id"]: e for e in entries(rows)}
    close = datetime.fromisoformat(cl["closes"])
    wday = date.fromisoformat(cl["window"])
    out = [f"Week {cl['week']} window: {wday:%a %m-%d}, closes "
           f"{close.strftime('%I:%M %p').lstrip('0')} Pacific.",
           f"Do the numbered steps in this order, across teams: {cl['order']}", ""]
    teams = []
    for x in list(cl["lines"]) + list(cl["stopped"]) + list((cl.get("queue") or {}).get("stopped") or []):
        if x["team"] not in teams:
            teams.append(x["team"])
    for t in teams:
        out.append(t)
        for x in [x for x in cl["lines"] if x["team"] == t]:
            out.append(f"  {x['n']:2d}. {x['text']}  [{sts.get(x['entry'], 'pending')}; entry {x['entry']}]")
            if x["phase"] in ("add", "add_il"):
                pid = ids.get(x["player"]) if ids is not None else None
                out.append("      " + (yahoo_add_url(league_key, pid) if pid is not None and league_key
                                       else f"no Yahoo add link: {x['player']} has no Yahoo id on file"))
        for s_ in [s_ for s_ in cl["stopped"] if s_["team"] == t]:
            out.append(f"  {'NOT AT THIS WINDOW' if s_.get('waits') else 'BLOCKED'}: {s_['reason']}")
            for eid in s_["entries"]:
                e = by_id.get(eid)
                out.append(f"      entry {eid}: {e['text'] if e else ('your queued move' if isinstance(eid, str) else '?')}")
        for s_ in [s_ for s_ in ((cl.get("queue") or {}).get("stopped") or []) if s_["team"] == t]:   # G3c
            out.append(f"  QUEUED {s_['label']} NOT MADE: {s_['text']} -- {s_['reason']}")
    idle = [m for m in (managers or []) if m not in teams]
    if idle:
        out.append(f"{', '.join(idle)}: nothing to do.")
    if not cl["lines"] and not cl["stopped"]:
        out.append("No group-chat moves to apply in this window.")
    return out
