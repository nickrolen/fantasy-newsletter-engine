"""
advice_scorecard.py -- V4: the Advice scorecard (claude/HANDOFF_V4_ADVICE_SCORECARD_2026-12-08.md;
Nick, 12-08: "the scorecard goes on the hub, for everyone").

Each manager's Advice pick each week, whether he followed it, and what it was
worth after the fact in real points; the season line; and the per-pick
numbers the title-weighting re-check reads (scripts/advice_recheck.py,
ADVICE_V2_DESIGN decision 1). It READS state and writes nothing: the history
(output/advice_history.jsonl) is the store, and the scorecard is a function
of it, the logs and the moves.

    compute(base, data=None, actuals=None)  -> Card       every pick, scored
    recount(card, base, ...)                -> [Mismatch] the independent recount
    hub_view(card, team_of)                 -> {"teams": {m: view}, "league": [...]}  strings only
    soft(base, data, actuals, team_of)      -> hub_view, or {"error"} (the hub never stops on it)

WHAT COUNTS AS A PICK (s.1)
  For each fantasy week N whose window the history covers:
  - THE MONDAY PICK: the first error-free history row on week N's window day
    (its first day, the league clock) whose horizon is the Monday move and
    starts at week N. Advice's "top" move is the pick, its "backup" the
    backup. That row is the advice frozen at the window's open (the first
    advice run after 12:01 AM). Scored on the row's horizon weeks (N, N+1)
    from the window day.
  - THE CHAT PICK: the first error-free row after week N's window closed
    (horizon.closes) whose horizon is the chat move on week N's budget
    (horizon.budget_week == N): the advice when the chat window opened,
    mirroring the Monday rule. Scored on its horizon weeks (the claim joins
    the next window: N+1, N+2; week 7 is 14 days, so its chat claims join
    week 8) from its effective Monday.
    (The handoff asked for "the chat move the Monday run carried for the
    next week". No frozen Monday row carries one: the goal chips that hold a
    next-week claim start at 11-30 12:31 AM, after that window's frozen row.
    So the chat pick is taken from the chat window's own first run. Decision
    for Nick in the result.)
  - Only where the history covers the moment: a week whose Monday row is
    missing has no Monday pick; a chat pick needs a history row before that
    week's close (else the history began mid-week and the first chat run is
    unknown).
  - A manager with no move (standing pat, no adds) has no pick that week.
  - ONE MANAGER'S ADVICE FAILED in the frozen row (AF1: his entry's "error",
    the others' published): his pick is taken from the first later run of the
    same window that has his advice (with that run's time); none, no pick.
  - EXCLUDED, per manager: he made a move of his own in that window before
    the frozen row ran (a Monday pick: a Yahoo add that day, not one
    applying a chat claim; a chat pick: a ledger claim on that budget week
    after the close). The row then priced his roster after his move; it was
    not advice he could have followed. Listed (excluded), never scored.

FOLLOWED OR NOT (s.2; names through PlayerIndex, never plain equality)
  The pick's add and drop (the drop: the move's own "drop"; an IL move's
  "to_il" is not checked, Yahoo's log has no IL slot changes) against:
  - a Monday pick: the manager's Yahoo transactions on the window day, after
    the frozen row (not those applying a chat claim -- the ledger's, or a
    claim_week ruling's from before the ledger: that was the week before's
    chat pick);
  - a chat pick: his ledger claims (unvoided moves) on that budget week,
    after the frozen row.
  NETTED (net_change): what the moves left changed. An add dropped again in
  the same window is no add; a drop re-added is no drop (11-23: Nick's test
  moves). Yahoo is the roster's truth: the commissioner's voids are about the
  add budget and the listing, not the roster, so they are not applied here.
  EXCLUDED needs an add of his own before the frozen row (a drop alone, e.g.
  the drop half of a claim applied in its own transaction, doesn't).
  followed   the add made and (if the pick drops someone) that drop made
  partly     the add made with another drop or none, or the drop made with
             another add (or none)
  taken      not followed, and another manager got the add first (a Monday
             pick: his Yahoo add that day; a chat pick: his claim that budget
             week, or his Yahoo add at the next window)
  not        otherwise
  A week counts as followed when the top OR the backup was followed
  ("Followed backup" when it was the backup).

WHAT IT WAS WORTH (s.3; THE ONE DEFINITION, real_points; pinned by tests)
  Every day d of the pick's horizon (from its first day to the last logged
  day, at most the horizon's end), on the manager's REAL active roster that
  day (LINEUPS: every slot but IL/IL+), with the pick's player IN and the
  player it sends OUT of the active roster swapped:
      W = active + IN - OUT      N = active + OUT - IN
      day value = best(W) - best(N)
  best() is team_stats.best_lineup: the day's best lineup by REAL points
  from the players who played (the points-lost rule, lineup_fill.exact_fill).
  So "his real points in games he'd have started, minus the other man's":
  the same days, the same real roster around them, followed or not.
  IN is the add. OUT, by the move's kind:
      add_drop        the drop, both weeks
      add_open        nobody
      il_add/il_swap  the player going to IL (to_il) in the first week; in
                      the second, the follow-up drop if the move had one, else
                      still the IL player (IL slots are fixed for a week, so
                      the plan's next window is the earliest change)
      il_stash        not scored (the stash sits in IL: "Not scored")
  A player's real points on a day: the league's log (PLAYERLOG) when he is on
  a league roster that day; otherwise Yahoo's daily line (data/player_actuals
  .json "days": points, games played). A player who didn't play is in no
  lineup. Positions: his LINEUPS row that day, else PLAYERLIST's.
  A horizon not finished is IN PROGRESS: the points so far.
  For a followed pick, the matchups' results in its finished horizon weeks
  are stated as facts (won, lost, tied), never as caused by the move.

THE INDEPENDENT RECOUNT (recount): every scored pick again by a second path:
the rosters from the LINEUPS frame (not team_stats' rows), every player's
points from his box score categories (player_actuals cat_days x the league's
values, not PLAYERLOG's totals or the daily line's), played from Yahoo's
games-played stat, and the lineup by an exhaustive seat-capacity search (not
the matroid greedy). Any day it cannot recount (no categories cached) is
named, never passed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

MONDAY, CHAT = "monday", "chat"
TOP, BACKUP = "top", "backup"
FOLLOWED, PARTLY, TAKEN, NOT = "followed", "partly", "taken", "not"
SCORED_KINDS = ("add_drop", "add_open", "il_add", "il_swap")
UNSCORED_KINDS = ("il_stash",)
MOVE_KEYS = ("kind", "add", "drop", "to_il", "followup_drop", "score", "flat", "dwp", "wp_base", "dpts",
             "dstarts", "dT_horizon", "dT_later", "dT_rs", "dT_po", "dpts_later", "title_odds",
             "lbar")                 # DS1: the engine's stake scale; None on a row from before DS1
MINUS = "−"
DOT = " · "
EPS = 0.005                          # the recount's tolerance, points (both paths round to the cent)


class ScorecardError(RuntimeError):
    """An input the scorecard needs is missing or contradicts another. Never defaulted."""


# =============================================================================
# names: the project's one matcher (PlayerIndex)
# =============================================================================

@lru_cache(maxsize=None)
def _same(a: str, b: str) -> bool:
    from .data_loader import PlayerIndex
    return PlayerIndex({a: True}).get(b) is not None


def same(a: Optional[str], b: Optional[str]) -> bool:
    """One player? Through PlayerIndex (accents, suffixes, initials), as
    move_ledger._same: the project's one name matcher."""
    if not a or not b:
        return False
    return a == b or _same(str(a), str(b))


def _in(name: str, names) -> bool:
    return any(same(name, n) for n in names)


def _at(text: str) -> datetime:
    t = datetime.fromisoformat(str(text))
    if t.tzinfo is None:
        raise ScorecardError(f"{text!r} has no UTC offset (the league clock is aware)")
    return t


# =============================================================================
# the picks
# =============================================================================

@dataclass
class Pick:
    week: int                        # the budget week (the window's week)
    kind: str                        # MONDAY | CHAT
    role: str                        # TOP | BACKUP
    manager: str
    run_id: str
    as_of: str                       # the frozen row's
    horizon: List[int]               # the weeks it is scored on
    first_day: str                   # its first scored day
    move: dict                       # the history row's move (MOVE_KEYS)
    excluded: Optional[str] = None   # why it is not a pick he could follow (never scored)
    status: str = ""                 # FOLLOWED | PARTLY | TAKEN | NOT
    status_detail: dict = field(default_factory=dict)
    real: Optional[float] = None     # real points over the days so far (None: not scored)
    real_by_week: dict = field(default_factory=dict)
    days_scored: int = 0
    days_total: int = 0
    finished: bool = False
    unscored: Optional[str] = None   # why not scored (shown "Not scored")
    results: dict = field(default_factory=dict)   # {week: "W"|"L"|"T"} finished horizon weeks
    trace: list = field(default_factory=list)     # [(date, value, in, out)] for the recount

    @property
    def key(self) -> tuple:
        return (self.week, self.kind, self.manager, self.role)

    @property
    def predicted_points(self) -> Optional[float]:
        d = self.move.get("dpts")
        return None if d is None else round(sum(float(x) for x in d if x is not None), 2)


def _clean_move(d: dict) -> dict:
    return {k: d.get(k) for k in MOVE_KEYS}


def frozen_rows(history: list, week_start: Dict[int, str]) -> dict:
    """{(week, MONDAY|CHAT): row} -- the frozen row of each window (module
    docstring s.1), and "notes": why a week has none."""
    rows = [r for r in history if not r.get("error") and r.get("horizon") and r.get("managers")]
    if not history:
        return {"rows": {}, "notes": ["the history is empty"]}
    first_seen = min(_at(r["as_of"]) for r in history)
    out, notes = {}, []
    closes = {}
    for w, start in sorted(week_start.items()):
        mon = [r for r in rows if r["horizon"]["kind"] == MONDAY and r.get("league_day") == start
               and int(r["horizon"]["weeks"][0]) == int(w)]
        mon.sort(key=lambda r: _at(r["as_of"]))
        if mon:
            out[(w, MONDAY)] = _with_failed(mon)
            closes[w] = _at(mon[0]["horizon"]["closes"])
        chat = [r for r in rows if r["horizon"]["kind"] == CHAT and int(r["horizon"].get("budget_week", -1)) == int(w)]
        chat.sort(key=lambda r: _at(r["as_of"]))
        if chat:
            close = _at(chat[0]["horizon"]["closes"])
            if first_seen >= close:
                notes.append(f"week {w}: no chat pick (the history begins {first_seen:%m-%d %H:%M}, after the "
                             f"window closed {close:%m-%d %H:%M}: the chat window's first run isn't in it)")
            elif _at(chat[0]["as_of"]) < close:
                raise ScorecardError(f"week {w}: a chat-move row at {chat[0]['as_of']} before the close {close}")
            else:
                out[(w, CHAT)] = _with_failed(chat)
        if (w, MONDAY) not in out and any(r.get("league_day") == start for r in rows):
            notes.append(f"week {w}: no Monday-move row on its window day {start}")
    return {"rows": out, "notes": notes}


def _with_failed(rows: list) -> dict:
    """The frozen row (rows[0], in time order), each manager whose advice
    failed in it (AF1: his entry's "error") taken from the first later row that
    has his, marked "_run" (that row's run_id and as_of); else left out."""
    first = rows[0]
    if not any(e.get("error") for e in first["managers"].values()):
        return first
    mans = {}
    for m, e in first["managers"].items():
        if not e.get("error"):
            mans[m] = e
            continue
        r = next((r for r in rows[1:] if m in r["managers"] and not r["managers"][m].get("error")), None)
        if r is not None:
            mans[m] = {**r["managers"][m], "_run": {"run_id": r["run_id"], "as_of": r["as_of"]}}
    return {**first, "managers": mans}


def picks_from(frozen: dict) -> list:
    """[Pick] from the frozen rows: each manager's top and backup."""
    out = []
    for (w, kind), r in sorted(frozen.items()):
        hz = r["horizon"]
        weeks = [int(x) for x in hz["weeks"] if x is not None]
        first = r["league_day"] if kind == MONDAY else str(hz["effective"])[:10]
        for m, e in sorted(r["managers"].items()):
            src = e.get("_run") or r
            for role in (TOP, BACKUP):
                d = e.get(role)
                if not d:
                    continue
                out.append(Pick(week=int(w), kind=kind, role=role, manager=m, run_id=src["run_id"], as_of=src["as_of"],
                                horizon=weeks, first_day=first, move=_clean_move(d)))
    return out


PICK_PLAYER_FIELDS = ("add", "drop", "to_il", "followup_drop")


def pick_players(history: list, weeks: Dict[int, Tuple[str, str]]) -> List[dict]:
    """DS1 (V4 decision 5): every frozen pick's players -- the add, the drop,
    the IL player and the follow-up drop, of the top AND the backup, every
    manager, excluded or not -- with the days their pick is scored on:
    [{"name", "first_day", "last_day", "picks": [(week, kind, manager, role, field)]}],
    one entry per name (the widest span of his picks), in name order.

    The frozen rows and picks are THIS module's (frozen_rows, picks_from): no
    second rule for what a pick is. weeks: {week: (first day, last day)} ISO,
    the schedule's (SCHEDULE.json, as team_stats' Week). first_day is the
    pick's first scored day, last_day its last horizon week's last day.
    player_actuals.pick_names reads it to keep these players' daily lines
    fetched while their picks are scored (the scorecard's real points need a
    free agent's Yahoo line on every horizon day he isn't on a league roster)."""
    starts = {int(w): v[0] for w, v in weeks.items()}
    fr = frozen_rows(history, starts) if history else {"rows": {}}
    out: Dict[str, dict] = {}
    for p in picks_from(fr["rows"]):
        missing = [w for w in p.horizon if int(w) not in weeks]
        if missing:
            raise ScorecardError(f"{p.manager} week {p.week} {p.kind} pick: horizon week(s) {missing} "
                                 "not in the schedule")
        last = max(weeks[int(w)][1] for w in p.horizon)
        for f in PICK_PLAYER_FIELDS:
            n = p.move.get(f)
            if not n:
                continue
            e = out.setdefault(str(n), {"name": str(n), "first_day": p.first_day, "last_day": last, "picks": []})
            e["first_day"] = min(e["first_day"], p.first_day)
            e["last_day"] = max(e["last_day"], last)
            e["picks"].append((p.week, p.kind, p.manager, p.role, f))
    return [out[k] for k in sorted(out)]


# =============================================================================
# the moves made: Yahoo's log and the ledger
# =============================================================================

@dataclass
class Moves:
    transactions: list               # data/transaction_log.jsonl rows (successful)
    entries: list                    # move_ledger.entries(rows): unvoided moves
    claims: list                     # move_ledger.budget_claims(entries(rows, states))
    claim_rulings: list = field(default_factory=list)   # transaction_rulings' claim_week rulings

    def claim_application(self, t: dict) -> bool:
        """A Yahoo transaction applying a chat claim at its window: an add the
        ledger holds as a claim for that window, or one a claim_week ruling
        names (the claims from before the ledger), or a drop a ledger entry
        for that window names."""
        for p in t["players"]:
            if p["action"] == "add":
                m = (p.get("to") or {}).get("manager")
                if any(c["manager"] == m and c["window"] == t["league_day"] and same(c["player"], p["name"])
                       for c in self.claims):
                    return True
                if any(r.matches(t["league_day"], m, "add", p["name"]) for r in self.claim_rulings):
                    return True
            elif p["action"] == "drop":
                m = (p.get("from") or {}).get("manager")
                for e in self.entries:
                    if e["parsed"]["manager"] == m and e["window"] == t["league_day"] \
                            and _in(p["name"], e["parsed"].get("drop") or []):
                        return True
        return False

    def yahoo(self, manager: str, day: str, *, own: bool = True) -> list:
        """The manager's (own=True) or the others' (own=False) Yahoo
        transactions on `day`, each as (time, adds, drops, by)."""
        out = []
        for t in self.transactions:
            if t.get("league_day") != day or t.get("status", "successful") != "successful":
                continue
            for p in t["players"]:
                who = (p.get("to") if p["action"] == "add" else p.get("from")) or {}
                mg = who.get("manager")
                if mg is None or (mg == manager) != own:
                    continue
                out.append((_at(t["time"]), [p["name"]] if p["action"] == "add" else [],
                            [p["name"]] if p["action"] == "drop" else [], mg, t))
        return out

    def ledger(self, manager: str, claim_week: int, *, own: bool = True) -> list:
        out = []
        for e in self.entries:
            pm = e["parsed"]["manager"]
            if int(e["claim_week"]) != int(claim_week) or (pm == manager) != own:
                continue
            from .move_ledger import entry_adds
            out.append((_at(e["claimed_at"]), list(entry_adds(e["parsed"])), list(e["parsed"].get("drop") or []),
                        pm, e))
        return out


def net_change(made: list) -> Tuple[list, list]:
    """(added, dropped): what a run of moves [(time, adds, drops, ...)] left
    changed, in time order -- an add dropped again later is no add, a drop
    re-added later no drop (11-23: Nick's test moves, made and undone in the
    window). Yahoo is the roster's truth: a commissioner's void is about the
    add budget and the listing, not the roster (TRANSACTION_RULINGS' comment)."""
    added, dropped = [], []
    for x in sorted(made, key=lambda x: x[0]):
        for n in x[2]:
            hit = next((a for a in added if same(a, n)), None)
            if hit is not None:
                added.remove(hit)
            elif not _in(n, dropped):
                dropped.append(n)
        for n in x[1]:
            hit = next((d for d in dropped if same(d, n)), None)
            if hit is not None:
                dropped.remove(hit)
            elif not _in(n, added):
                added.append(n)
    return added, dropped


def load_moves(base) -> Moves:
    from . import move_ledger as ml
    base = Path(base)
    p = base / "data" / "transaction_log.jsonl"
    if not p.is_file():
        raise ScorecardError("data/transaction_log.jsonl is missing")
    tx = []
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("row", "transaction") != "transaction":
            continue
        for k in ("league_day", "players", "time"):
            if k not in r:
                raise ScorecardError(f"data/transaction_log.jsonl line {i} has no {k!r}")
        tx.append(r)
    from . import transaction_rulings as tr
    rows = ml.read_rows(base)
    states = ml.read_states(base)
    ents = [e for e in ml.entries(rows) if not e.get("voided") and e["kind"] == "move"]
    claims = ml.budget_claims(ml.entries(rows, states))
    return Moves(tx, ents, claims, tr.claim_weeks(tr.load_rulings(base)))


def _classify(pick: Pick, made: list) -> Tuple[str, dict]:
    """(status, detail) from the manager's own moves after the frozen row:
    made = [(time, adds, drops, ...)], netted (net_change)."""
    adds, drops = net_change(made)
    a = pick.move["add"]
    d = pick.move.get("drop")
    got_add = _in(a, adds)
    got_drop = d is None or _in(d, drops)
    if got_add and got_drop:
        return FOLLOWED, {}
    if got_add:
        other = [n for n in drops]
        return PARTLY, {"added": a, "dropped_instead": other}
    if d is not None and _in(d, drops):
        return PARTLY, {"dropped": d, "added_instead": adds}
    return NOT, {}


def _taken_by(add: str, others: list) -> Optional[str]:
    """The other manager whose moves (netted per manager) added `add`."""
    by_m: Dict[str, list] = {}
    for x in others:
        by_m.setdefault(x[3], []).append(x)
    hits = sorted((min(x[0] for x in xs), m) for m, xs in by_m.items() if _in(add, net_change(xs)[0]))
    return hits[0][1] if hits else None


def follow(picks: list, moves: Moves, week_start: Dict[int, str]) -> None:
    """Sets each pick's excluded / status (module docstring s.2), in place."""
    for p in picks:
        t0 = _at(p.as_of)
        if p.kind == MONDAY:
            day = week_start[p.week]
            mine = [x for x in moves.yahoo(p.manager, day) if not moves.claim_application(x[4])]
            if any(x[0] < t0 and x[1] for x in mine):          # an add of his own before the row ran
                p.excluded = "moved before the advice ran"
                continue
            p.status, p.status_detail = _classify(p, [x for x in mine if x[0] >= t0])
            if p.status == NOT:
                by = _taken_by(p.move["add"], moves.yahoo(p.manager, day, own=False))
                if by:
                    p.status, p.status_detail = TAKEN, {"by": by}
        else:
            mine = moves.ledger(p.manager, p.week)
            if any(x[0] < t0 for x in mine):
                p.excluded = "claimed before the advice ran"
                continue
            p.status, p.status_detail = _classify(p, [x for x in mine if x[0] >= t0])
            if p.status == NOT:
                by = _taken_by(p.move["add"], moves.ledger(p.manager, p.week, own=False))
                nxt = week_start.get(p.horizon[0]) if p.horizon else None
                if not by and nxt:
                    by = _taken_by(p.move["add"], moves.yahoo(p.manager, nxt, own=False))
                if by:
                    p.status, p.status_detail = TAKEN, {"by": by}


# =============================================================================
# the real points (THE ONE DEFINITION)
# =============================================================================

class DayPoints:
    """A player's real day: (played, points, positions) from the league's log
    when he is on a league roster that day, else Yahoo's daily line; his
    positions from his LINEUPS row that day, else PLAYERLIST's."""

    def __init__(self, rows: list, actuals: dict, playerlist_pos: dict, actual_ids: dict):
        from .data_loader import PlayerIndex
        self.by_day: Dict[str, dict] = {}
        last_pos: Dict[str, tuple] = {}
        for r in rows:
            self.by_day.setdefault(r.date, {})[r.player] = r
            if r.positions and (r.player not in last_pos or r.date >= last_pos[r.player][0]):
                last_pos[r.player] = (r.date, r.positions)
        # his positions when neither that day's LINEUPS nor PLAYERLIST has him (Yahoo dropped an
        # injured player from PLAYERLIST, brief s.10): his last LINEUPS row's
        self.last_pos = PlayerIndex({n: v[1] for n, v in last_pos.items()})
        self._idx: Dict[str, object] = {}
        self.actuals = actuals
        self.pos = PlayerIndex(playerlist_pos)
        self.ids = PlayerIndex(actual_ids)

    def _row(self, name: str, d: str):
        day = self.by_day.get(d) or {}
        if name in day:
            return day[name]
        from .data_loader import PlayerIndex
        idx = self._idx.get(d)
        if idx is None:
            idx = self._idx[d] = PlayerIndex({k: k for k in day})
        k = idx.get(name)
        return day[k] if k is not None else None

    def get(self, name: str, d: str) -> Tuple[bool, float, frozenset, str]:
        """(played, points, positions, source). Raises ScorecardError when
        neither source knows him that day."""
        r = self._row(name, d)
        if r is not None:
            return (r.appeared, float(r.fp or 0.0) if r.appeared else 0.0, r.positions, "log")
        pid = self.ids.get(name)
        if pid is None:
            raise ScorecardError(f"{name}: not on a roster on {d} and not in data/player_actuals.json")
        rec = (self.actuals.get("players") or {}).get(str(pid))
        if rec is None or d not in (rec.get("days") or {}):
            raise ScorecardError(f"{name}: no daily line cached for {d} (data/player_actuals.json)")
        pts, games = rec["days"][d]
        from .blunders import parse_positions
        pos = self.pos.get(name)
        if pos is not None and parse_positions(pos):
            pos = parse_positions(pos)
        else:
            pos = self.last_pos.get(name)
        if not pos:
            raise ScorecardError(f"{name}: no positions (not rostered on {d}, not in PLAYERLIST, no LINEUPS row)")
        return (int(games) >= 1, float(pts) if int(games) >= 1 else 0.0, frozenset(pos), "actuals")


def outgoing(move: dict, week_index: int) -> Optional[str]:
    """The player the move sends OUT of the active roster in its horizon's
    week_index-th week (0 or 1) (module docstring s.3)."""
    k = move["kind"]
    if k == "add_drop":
        return move["drop"]
    if k == "add_open":
        return None
    if k in ("il_add", "il_swap"):
        if week_index == 0:
            return move["to_il"]
        return move.get("followup_drop") or move["to_il"]
    raise ScorecardError(f"move kind {k!r} has no outgoing rule")


def day_value(active: list, inn: Tuple, out: Optional[Tuple]) -> float:
    """best(active + IN - OUT) - best(active + OUT - IN). active: the real
    roster's active players [(name, played, points, positions)]; inn/out:
    (name, played, points, positions) or None. The one definition."""
    from .team_stats import best_lineup
    base = [x for x in active if not same(x[0], inn[0]) and not (out and same(x[0], out[0]))]
    w = base + [inn]
    n = base + ([out] if out else [])
    def total(xs):
        pool = [((i, x[0]), x[3], x[2]) for i, x in enumerate(xs) if x[1]]
        return best_lineup(pool)[0]
    return total(w) - total(n)


def real_points(p: Pick, S, dp: DayPoints, last_day: str) -> None:
    """Scores one pick in place (the module docstring s.3)."""
    k = p.move["kind"]
    if k in UNSCORED_KINDS:
        p.unscored = "a stash: he sits in IL over the horizon"
        return
    if k not in SCORED_KINDS:
        raise ScorecardError(f"{p.manager} week {p.week}: unknown move kind {k!r}")
    by = S.by_day()["by"]
    total, per = 0.0, {}
    scored = n = 0
    trace = []
    end = None
    for wi, w in enumerate(p.horizon):
        wk = S.weeks.get(w)
        if wk is None:
            raise ScorecardError(f"week {w} is not in the schedule")
        d0 = max(date.fromisoformat(wk.start), date.fromisoformat(p.first_day))
        d1 = date.fromisoformat(wk.end)
        end = wk.end
        d = d0
        while d <= d1:
            ds = d.isoformat()
            n += 1
            if ds <= last_day:
                rows = by.get((p.manager, ds))
                if not rows and ds not in dp.by_day:
                    # no league log at all that day (11-26: no NBA games): scored 0 only when
                    # neither player played; else it can't be scored
                    on0 = outgoing(p.move, wi)
                    if any(dp.get(n, ds)[0] for n in (p.move["add"], on0) if n):
                        p.unscored, p.real = f"no lineup logged on {ds}, a day one of them played", None
                        return
                    rows = []
                elif not rows:
                    p.unscored = f"no lineup logged for {p.manager} on {ds}"
                    p.real = None
                    return
                active = [(r.player, r.appeared, float(r.fp or 0.0) if r.appeared else 0.0, r.positions)
                          for r in rows if not r.il]
                ia = dp.get(p.move["add"], ds)
                inn = (p.move["add"], ia[0], ia[1], ia[2])
                on = outgoing(p.move, wi)
                out = None
                if on:
                    oa = dp.get(on, ds)
                    out = (on, oa[0], oa[1], oa[2])
                v = round(day_value(active, inn, out), 2)
                total += v
                per[w] = round(per.get(w, 0.0) + v, 2)
                scored += 1
                trace.append((ds, v, p.move["add"], on))
            d += timedelta(days=1)
    p.real = round(total, 2)
    p.real_by_week = per
    p.days_scored, p.days_total = scored, n
    p.finished = end is not None and end <= last_day
    p.trace = trace


def results_for(p: Pick, S) -> dict:
    """{week: "W"|"L"|"T"} over the pick's finished horizon weeks (facts)."""
    out = {}
    for w in p.horizon:
        wk = S.weeks.get(w)
        if wk is None or not wk.finished or p.manager not in wk.scores:
            continue
        opp = next((b if a == p.manager else a for a, b in wk.pairs if p.manager in (a, b)), None)
        if opp is None or opp not in wk.scores:
            continue
        a, b = wk.scores[p.manager], wk.scores[opp]
        out[w] = "W" if a > b else "L" if a < b else "T"
    return out


# =============================================================================
# the whole card
# =============================================================================

@dataclass
class Card:
    picks: list
    notes: list
    last_day: str
    managers: list
    weeks_covered: list

    def events(self) -> dict:
        """{(week, kind, manager): {"top": Pick, "backup": Pick or None}} for
        the picks not excluded."""
        out = {}
        for p in self.picks:
            if p.excluded:
                continue
            out.setdefault((p.week, p.kind, p.manager), {TOP: None, BACKUP: None})[p.role] = p
        return {k: v for k, v in out.items() if v[TOP] is not None}

    def season(self, manager: str) -> dict:
        """The season line (s.4): picks followed N of M (top or backup
        followed), partly; the real points of the followed picks and of every
        pick (top picks), finished picks only. followed_so_far (AF1, Nick
        12-14): the followed picks' points to date, finished or not, over the
        followed_started picks with a scored day -- shown only until the first
        followed pick finishes."""
        ev = {k: v for k, v in self.events().items() if k[2] == manager}
        n = len(ev)
        f = partly = 0
        fpts = allpts = sofar = 0.0
        fin = ffin = started = 0
        for k, v in ev.items():
            t, b = v[TOP], v[BACKUP]
            hit = t if t.status == FOLLOWED else (b if b is not None and b.status == FOLLOWED else None)
            if hit is not None:
                f += 1
                if hit.real is not None and hit.days_scored:
                    sofar += hit.real
                    started += 1
                if hit.finished and hit.real is not None:
                    fpts += hit.real
                    ffin += 1
            elif t.status == PARTLY or (b is not None and b.status == PARTLY):
                partly += 1
            if t.finished and t.real is not None:
                allpts += t.real
                fin += 1
        return {"picks": n, "followed": f, "partly": partly, "followed_points": round(fpts, 2),
                "every_pick_points": round(allpts, 2), "finished": fin, "followed_finished": ffin,
                "followed_so_far": round(sofar, 2), "followed_started": started}


def _week_starts(S) -> Dict[int, str]:
    return {int(w): wk.start for w, wk in S.weeks.items()}


def _playerlist(data) -> Tuple[dict, dict]:
    """({name: positions string}, {name: yahoo id}) from PLAYERLIST."""
    pl = getattr(data, "playerlist", None)
    if pl is None:
        raise ScorecardError("the data has no PLAYERLIST")
    pos, ids = {}, {}
    for r in pl.to_dict("records"):
        n = str(r["player_name"])
        pos[n] = r.get("player_position(s)")
        if r.get("yahoo_id") is not None and str(r.get("yahoo_id")) not in ("", "nan"):
            ids[n] = int(float(r["yahoo_id"]))
    return pos, ids


def _actual_ids(actuals: dict, pl_ids: dict) -> dict:
    """{name: yahoo id}: the actuals cache's own names first, then PLAYERLIST's."""
    out = dict(pl_ids)
    for pid, rec in (actuals.get("players") or {}).items():
        out[str(rec["name"])] = int(pid)
    for n, pid in (actuals.get("roster_names") or {}).items():
        out[str(n)] = int(pid)
    return out


def compute(base, data=None, actuals=None, history=None, moves: Moves = None) -> Card:
    """Every pick, followed or not, scored (the module docstring)."""
    from . import team_stats as ts
    from . import advice_live as al
    from .data_loader import CURRENT_SEASON
    base = Path(base)
    if data is None:
        from .data_loader import load_all_data
        data = load_all_data(base)
    if actuals is None:
        from . import player_actuals as pa
        actuals = pa.load(base)
    history = al.read_history(base) if history is None else history
    moves = load_moves(base) if moves is None else moves
    S = ts.load_season(CURRENT_SEASON, base, data, values=False)
    played = [r.date for r in S.rows if r.had_game]
    if not played:
        raise ScorecardError("LINEUPS has no game logged yet")
    last = max(played)
    starts = _week_starts(S)
    fr = frozen_rows(history, starts)
    picks = picks_from(fr["rows"])
    follow(picks, moves, starts)
    pos, ids = _playerlist(data)
    dp = DayPoints(S.rows, actuals, pos, _actual_ids(actuals, ids))
    for p in picks:
        if p.excluded:
            continue
        try:
            real_points(p, S, dp, last)
        except ScorecardError as e:
            p.unscored, p.real = str(e), None
        if p.status == FOLLOWED:
            p.results = results_for(p, S)
    weeks = sorted({p.week for p in picks})
    return Card(picks, fr["notes"], last, sorted({p.manager for p in picks} | set(S.managers)), weeks)


# =============================================================================
# the independent recount (a second path from the raw box scores)
# =============================================================================

SEAT_CAPS = (("PG", ("PG",), 1), ("SG", ("SG",), 1), ("SF", ("SF",), 1), ("PF", ("PF",), 1), ("C", ("C",), 2),
             ("G", ("PG", "SG"), 1), ("F", ("SF", "PF"), 1), ("Util", ("PG", "SG", "SF", "PF", "C"), 2))


def search_best(players: list) -> float:
    """The best lineup's points by exhaustive search over seat capacities
    (not lineup_fill's matroid greedy): players [(positions, points)]."""
    pool = sorted([(frozenset(p), float(v)) for p, v in players if v > 0], key=lambda x: -x[1])
    memo = {}

    def go(i, caps):
        if i == len(pool):
            return 0.0
        key = (i, caps)
        if key in memo:
            return memo[key]
        pos, v = pool[i]
        best = go(i + 1, caps)
        for j, (_n, elig, _c) in enumerate(SEAT_CAPS):
            if caps[j] > 0 and pos & set(elig):
                nc = caps[:j] + (caps[j] - 1,) + caps[j + 1:]
                best = max(best, v + go(i + 1, nc))
        memo[key] = best
        return best
    return go(0, tuple(c for _n, _e, c in SEAT_CAPS))


def _pos_set(text) -> frozenset:
    if text is None or (isinstance(text, float) and text != text):
        return frozenset()
    return frozenset(x.strip().upper() for x in str(text).split(",")) & {"PG", "SG", "SF", "PF", "C"}


@dataclass
class Mismatch:
    pick: tuple
    day: str
    primary: Optional[float]
    recount: Optional[float]
    why: str


def recount(card: Card, base, data=None, actuals=None) -> dict:
    """{"checked": picks, "days": n, "mismatches": [Mismatch], "unrecountable": [(pick, day, why)]}:
    every scored pick's every day by the second path (module docstring)."""
    base = Path(base)
    if data is None:
        from .data_loader import load_all_data
        data = load_all_data(base)
    if actuals is None:
        from . import player_actuals as pa
        actuals = pa.load(base)
    cats = actuals.get("cats") or {}
    order, values = cats.get("order"), cats.get("values")
    if not order or not values:
        raise ScorecardError("data/player_actuals.json has no category header")
    worth = [float(values[c]) for c in order] if isinstance(values, dict) else [float(x) for x in values]
    names = {}
    for pid, rec in (actuals.get("players") or {}).items():
        names.setdefault(str(rec["name"]), pid)
    for n, pid in (actuals.get("roster_names") or {}).items():
        names.setdefault(str(n), str(pid))
    for r in data.playerlist.to_dict("records"):
        y = r.get("yahoo_id")
        if y is not None and str(y) not in ("", "nan"):
            names.setdefault(str(r["player_name"]), str(int(float(y))))
    from .data_loader import PlayerIndex
    idx = PlayerIndex(names)
    pl_pos = PlayerIndex({str(r["player_name"]): r.get("player_position(s)") for r in data.playerlist.to_dict("records")})
    lu: Dict[Tuple[str, str], list] = {}
    lu_pos: Dict[Tuple[str, str], str] = {}
    latest: Dict[str, tuple] = {}
    for r in data.lineups.to_dict("records"):
        d, m, n = str(r["date"])[:10], str(r["manager"]).strip(), str(r["player_name"])
        lu.setdefault((m, d), []).append((n, str(r["slot"]).strip().upper(), r.get("positions")))
        lu_pos[(d, n)] = r.get("positions")
        if _pos_set(r.get("positions")) and (n not in latest or d >= latest[n][0]):
            latest[n] = (d, r.get("positions"))
    latest_pos = PlayerIndex({n: v[1] for n, v in latest.items()})
    day_pos = {}
    for (d, n), v in lu_pos.items():
        day_pos.setdefault(d, PlayerIndex({}))[n] = v

    def player(name, d):
        pid = idx.get(name)
        rec = (actuals.get("players") or {}).get(str(pid)) if pid is not None else None
        if rec is None:
            return None, f"{name}: not in data/player_actuals.json"
        dd = rec.get("days") or {}
        if d not in dd:
            return None, f"{name}: no daily line for {d}"
        games = int(dd[d][1])
        if games < 1:
            return 0.0, None
        cd = (rec.get("cat_days") or {}).get(d)
        if cd is None:
            return None, f"{name}: no box-score categories cached for {d}"
        return sum(c * w for c, w in zip(cd, worth)), None

    def pos_of(name, d):
        p = day_pos.get(d)
        v = p.get(name) if p is not None else None
        if v is None or not _pos_set(v):
            v = pl_pos.get(name)
        if v is None or not _pos_set(v):
            v = latest_pos.get(name)
        return _pos_set(v)

    out = {"checked": 0, "days": 0, "mismatches": [], "unrecountable": []}
    for p in card.picks:
        if p.excluded or p.real is None:
            continue
        out["checked"] += 1
        total = 0.0
        ok = True
        for ds, v, inn, on in p.trace:
            rows = lu.get((p.manager, ds)) or []
            active = [n for n, slot, _ in rows if slot not in ("IL", "IL+")]
            base_ = [n for n in active if not same(n, inn) and not (on and same(n, on))]
            vals = {}
            why = None
            for n in base_ + [inn] + ([on] if on else []):
                x, w = player(n, ds)
                if w:
                    why = w
                    break
                vals[n] = x
            if why:
                out["unrecountable"].append((p.key, ds, why))
                ok = False
                continue
            W = [(pos_of(n, ds), vals[n]) for n in base_ + [inn]]
            N = [(pos_of(n, ds), vals[n]) for n in base_ + ([on] if on else [])]
            rv = round(search_best(W) - search_best(N), 2)
            out["days"] += 1
            total += rv
            if abs(rv - v) > EPS:
                out["mismatches"].append(Mismatch(p.key, ds, v, rv, "day value"))
        if ok and abs(round(total, 2) - p.real) > EPS * max(1, len(p.trace)):
            out["mismatches"].append(Mismatch(p.key, "total", p.real, round(total, 2), "pick total"))
    return out


# =============================================================================
# the hub's view (strings only: the page computes nothing)
# =============================================================================

def pts_text(x: Optional[float]) -> str:
    if x is None:
        return ""
    if abs(x) < 0.05:
        return "0.0"
    return (f"+{x:.1f}" if x > 0 else f"{MINUS}{abs(x):.1f}")


def _weeks_label(weeks: list) -> str:
    return f"Wk {weeks[0]}" if len(weeks) == 1 else f"Wks {weeks[0]}–{weeks[-1]}"


STATUS_TEXT = {FOLLOWED: "Followed", PARTLY: "Partly", NOT: "Not followed"}
KIND_TEXT = {MONDAY: "Monday", CHAT: "Chat"}
RESULT_WORD = {"W": "Won", "L": "Lost", "T": "Tied"}


BACKUP_PARTLY = "backup partly"


def _status(t: Pick, b: Optional[Pick]) -> Tuple[str, str, Pick]:
    """(text, tone, the pick the row scores): the top's status, or the
    backup's when he followed the backup. A top not followed (or taken) whose
    backup he followed partly says both (AF1, Nick 12-14: the season line
    counts that week as partly, so its row must say so)."""
    if t.status == FOLLOWED:
        return "Followed", "up", t
    if b is not None and b.status == FOLLOWED:
        return "Followed backup", "up", b
    if t.status == PARTLY:
        return "Partly", "", t
    text = f"Taken by {t.status_detail['by']}" if t.status == TAKEN else "Not followed"
    if b is not None and b.status == PARTLY:
        text += DOT + BACKUP_PARTLY
    return text, "", t


def _move_lines(mv: dict) -> list:
    out = [{"sign": "+", "name": mv["add"], "kind": "add"}]
    if mv.get("drop"):
        out.append({"sign": MINUS, "name": mv["drop"], "kind": "drop"})
    if mv.get("to_il"):
        out.append({"sign": "IL", "name": mv["to_il"], "kind": "il"})
    return out


def row_view(t: Pick, b: Optional[Pick]) -> dict:
    status, tone, s = _status(t, b)
    if s.real is None:
        pts, sub = "Not scored", ""
    elif s.finished:
        pts, sub = pts_text(s.real), ""
    else:
        pts, sub = pts_text(s.real), SO_FAR
    pred = s.predicted_points
    bits = []
    if pred is not None:
        bits.append(f"Pred {pts_text(pred)}")
    if s is not t:
        bits.append(f"Top pick: +{t.move['add']}")
    res = [f"{RESULT_WORD[s.results[w]]} wk {w}" for w in sorted(s.results)]
    if res:
        bits.append(", ".join(res))
    return {"when": f"{_weeks_label(s.horizon)}{DOT}{KIND_TEXT[s.kind]}", "lines": _move_lines(s.move),
            "status": status, "tone": tone, "pts": pts, "pts_sub": sub,
            "pts_dir": "" if s.real is None or abs(s.real) < 0.05 else ("up" if s.real > 0 else "down"),
            "meta": DOT.join(bits), "week": s.week, "kind": s.kind}


NONE_YET = "\u2014"


SO_FAR = "so far"


def _dir(x: float) -> str:
    return "up" if x > 0.05 else "down" if x < -0.05 else ""


def _tile(label: str, x: float, n: int) -> dict:
    """A season tile: the points over n finished picks, or a dash before the first."""
    if not n:
        return {"label": label, "value": NONE_YET, "dir": "", "sub": ""}
    return {"label": label, "value": pts_text(x) + " pts", "dir": _dir(x), "sub": ""}


def followed_value(line: dict) -> dict:
    """"Followed picks" (the tile and the league table's column, one rule): the
    finished followed picks' points; none finished yet, the followed picks'
    points to date, "so far" (AF1, Nick 12-14); nothing to count, a dash.
    {"value", "sub", "dir", "finished"}."""
    if line["followed_finished"]:
        return {"value": pts_text(line["followed_points"]), "sub": "", "dir": _dir(line["followed_points"]),
                "finished": True}
    if line["followed_started"]:
        return {"value": pts_text(line["followed_so_far"]), "sub": SO_FAR, "dir": _dir(line["followed_so_far"]),
                "finished": False}
    return {"value": NONE_YET, "sub": "", "dir": "", "finished": False}


def season_view(line: dict) -> dict:
    head = f"Followed {line['followed']} of {line['picks']}"
    if line["partly"]:
        head += f"{DOT}{line['partly']} partly"
    f = followed_value(line)
    return {"head": head,
            "tiles": [{"label": "Followed picks", "value": f["value"] + (" pts" if f["finished"] else ""),
                       "sub": f["sub"], "dir": f["dir"]},
                      _tile("Every pick", line["every_pick_points"], line["finished"])],
            "finished": line["finished"]}


def hub_view(card: Card, team_of: Dict[str, str], order: list) -> dict:
    """{"teams": {m: {"season", "rows", "empty"}}, "league": [{m, team, followed, pts, pts_sub, every}], "error": None}.
    Rows newest first; strings only."""
    ev = card.events()
    teams, league = {}, []
    for m in order:
        mine = sorted(((k, v) for k, v in ev.items() if k[2] == m), key=lambda kv: (-kv[0][0], kv[0][1] != CHAT))
        line = card.season(m)
        rows = [row_view(v[TOP], v[BACKUP]) for _k, v in mine]
        teams[m] = {"season": season_view(line), "rows": rows,
                    "empty": "" if rows else "No pick to score yet."}
        f = followed_value(line)
        league.append({"m": m, "team": team_of.get(m, m), "followed": f"{line['followed']} of {line['picks']}",
                       "pts": f["value"], "pts_sub": f["sub"],
                       "every": pts_text(line["every_pick_points"]) if line["finished"] else NONE_YET})
    return {"teams": teams, "league": league, "error": None}


ERROR_LINE = "The scorecard couldn't update."


def team_card(view: dict, m: str) -> dict:
    """One team's card for its Advice page: {"season", "rows", "empty",
    "league", "error"} (strings only)."""
    if view.get("error"):
        return {"error": ERROR_LINE, "season": None, "rows": [], "empty": "", "league": []}
    t = view["teams"].get(m) or {"season": None, "rows": [], "empty": "No pick to score yet."}
    return {"error": "", "season": t["season"], "rows": t["rows"], "empty": t["empty"], "league": view["league"]}


def soft(base, data, actuals, team_of: Dict[str, str], order: list, echo=print) -> dict:
    """hub_view, or {"error"} -- the hub never stops on the scorecard."""
    try:
        return hub_view(compute(base, data=data, actuals=actuals), team_of, order)
    except Exception as e:                       # noqa: BLE001 -- the card says it couldn't update
        err = f"{type(e).__name__}: {e}".splitlines()[0][:300]
        echo(f"ADVICE SCORECARD FAILED (the card says so; the hub goes on): {err}")
        return {"error": err, "teams": {}, "league": []}


# =============================================================================
# the re-check's rows (scripts/advice_recheck.py)
# =============================================================================

def recheck_rows(card: Card) -> list:
    """One row per finished, scored pick (top and backup): the predicted
    numbers and the realized points, for the title-weighting re-check."""
    out = []
    for p in card.picks:
        if p.excluded or p.real is None or not p.finished:
            continue
        mv = p.move
        out.append({"week": p.week, "kind": p.kind, "manager": p.manager, "role": p.role, "add": mv["add"],
                    "drop": mv.get("drop"), "dwp": list(mv.get("dwp") or []), "dpts": list(mv.get("dpts") or []),
                    "title_odds": mv.get("title_odds"), "dT_later": mv.get("dT_later"), "lbar": mv.get("lbar"),
                    "score": mv.get("score"),
                    "flat": bool(mv.get("flat")), "real": p.real, "status": p.status})
    return out
