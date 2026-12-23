"""
trade_watch.py -- GM6 (claude/HANDOFF_GM6_GM_AND_TRADE_WATCH_2026-12-22.md s.5): the watch on Yahoo's
pending trades. Every nightly, after the ledger step:

    read(lg, team_keys) -> {"ids", "raw"}      the read-only API's pending trades (yahoo_bot.
                                               make_pending_trade_ids does the reading; its raw rows are
                                               kept as it goes)
    watch(world, rows, states, got, ...)       PURE: what to say, and what the run's record keeps
    run(base, now, lg, ...)                    the files -> watch (modules/nightly.step_trade_watch)

WHAT IT SAYS, each once, in one issue (scripts/trade_watch_issue.py; the workflow opens it, comments on it
and closes it when nothing is left):
  no-entry     Yahoo holds an accepted trade that no ledger entry matches: the exact `Trade: ...` line to
               post, when the API gives the players; else the trade's number and its page.
  no-trade     a trade entry whose window is lead_days away or less and Yahoo holds no such trade.
  runs-out     Yahoo's review (review_days) of a pending trade ends before the next window opens. What
               Yahoo does then isn't known (LEAGUE_RULES addendum 12-22), so Nick decides before it.

IT NEVER approves, denies or writes an entry, and it opens no browser: it reads the API and the ledger.

NOT VERIFIED AGAINST A REAL PENDING TRADE (this read has never run on one). So:
  - the players are read from the fields yahoo-fantasy-api's proposed_trades() is documented to give
    ("trader_players" / "tradee_players", with the two team keys); WHO GIVES WHOM is then taken from our own
    rosters, never from those names' order. Anything else (no players, a player on neither roster) is
    reported by its number alone, and the run's record keeps the field names and statuses Yahoo sent;
  - a trade Yahoo calls "proposed" is an offer nobody has accepted: it is counted in the record and never
    named in the issue (it can be private between two managers). An entry is not "missing" for it: it says
    the trade isn't accepted yet;
  - Yahoo shows this read only the signed-in manager's own trades (12-23: "You are not a manager of this
    team", the commissioner included). A trade between two other teams is never seen pending; its entry, near
    its window, asks Nick to check it on the site.

WHEN A REVIEW ENDS: from the time Yahoo gives for the acceptance, else from the last read before the one that
first saw the trade (the earliest it can have been accepted), kept in the run record's "trade_watch" block.
No earlier read: from the read that first saw it.

THE CONFIG (required, never defaulted): roster_moves.trade_watch = {"review_days": 7, "lead_days": 2}.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional

RUN_KEY = "trade_watch"
PROPOSED = ("proposed",)
TIME_KEYS = ("trade_accepted_time", "accepted_time")


class TradeWatchError(RuntimeError):
    """The watch can't run; the message says why (recorded, never a failed night)."""


def config(cfg: dict = None) -> dict:
    """roster_moves.trade_watch, checked. A missing or bad key raises."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    c = (cfg.get("roster_moves") or {}).get("trade_watch")
    if not isinstance(c, dict):
        raise TradeWatchError("league_config.json roster_moves.trade_watch is missing (review_days, lead_days)")
    out = {}
    for k in ("review_days", "lead_days"):
        v = c.get(k)
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 14:
            raise TradeWatchError(f"league_config.json roster_moves.trade_watch.{k} must be a whole number of days, "
                                  f"1-14, not {v!r}")
        out[k] = v
    return out


# =============================================================================
# reading
# =============================================================================

class _Keep:
    """The API's league, keeping every pending-trade row its caller reads: make_pending_trade_ids stays the
    one reader (each team asked once, the key's shape checked), and its rows are here afterwards."""

    def __init__(self, lg):
        self._lg, self.rows = lg, []

    def to_team(self, key):
        team, rows = self._lg.to_team(key), self.rows

        class T:
            def proposed_trades(self):
                got = list(team.proposed_trades() or [])
                rows.extend(got)
                return got
        return T()


def read(lg, team_keys: dict) -> dict:
    """{"ids": [pending trade id], "raw": {id: Yahoo's row}, "unseen": [the managers whose trades Yahoo
    doesn't show this sign-in]}, READ ONLY."""
    from . import yahoo_bot as yb
    keep, no = _Keep(lg), []
    ids = yb.make_pending_trade_ids(keep, team_keys, refused=no)()
    raw = {}
    for t in keep.rows:
        m = yb.PENDING_TRADE_KEY_RE.match(str((t or {}).get("transaction_key") or ""))
        raw.setdefault(m.group("id"), t)
    return {"ids": ids, "raw": raw, "unseen": sorted(m for m, k in team_keys.items() if k in no)}


@dataclass(frozen=True)
class Pending:
    """One of Yahoo's pending trades as read. sides: {manager: (the players he gets)} by OUR rosters, or None
    with "why" (only its number is known)."""
    id: str
    status: str
    sides: Optional[dict]
    why: str
    accepted_at: Optional[datetime]
    fields: tuple

    @property
    def proposed(self) -> bool:
        return self.status in PROPOSED


def _names(v) -> list:
    out = []
    for p in v if isinstance(v, (list, tuple)) else []:
        n = p.get("name") if isinstance(p, dict) else None
        n = n.get("full") if isinstance(n, dict) else n
        if not isinstance(n, str) or not n.strip():
            raise ValueError("a player with no name")
        out.append(n.strip())
    return out


def pending(tid: str, row: dict, team_keys: dict, rosters: dict, tz) -> Pending:
    """Yahoo's row -> Pending. Never raises: what it can't read is the number alone, with the reason."""
    from .data_loader import roster_index, PlayerIndex
    row = row if isinstance(row, dict) else {}
    status = str(row.get("status") or "").strip().lower()
    at = None
    for k in TIME_KEYS:
        try:
            at = datetime.fromtimestamp(int(row[k]), tz)
            break
        except (KeyError, TypeError, ValueError, OSError, OverflowError):
            continue
    done = lambda sides, why="": Pending(str(tid), status, sides, why, at, tuple(sorted(str(k) for k in row)))
    who = {k: m for m, k in team_keys.items()}
    two = [who.get(str(row.get(k) or "")) for k in ("trader_team_key", "tradee_team_key")]
    try:
        names = _names(row.get("trader_players")) + _names(row.get("tradee_players"))
    except ValueError as e:
        return done(None, f"Yahoo's list has {e}")
    if not names:
        return done(None, "Yahoo gave no players for it")
    if None in two or two[0] == two[1]:
        return done(None, "Yahoo didn't name its two teams")
    owner = roster_index({m: rosters[m] for m in two})
    sides = {m: [] for m in two}
    for n in names:
        m = owner.get(n)
        if m is None:
            return done(None, f"{n} is on neither team's roster here")
        full = PlayerIndex({x: x for x in rosters[m]}).get(n) or n
        sides[two[1] if m == two[0] else two[0]].append(full)
    return done({m: tuple(v) for m, v in sides.items()})


# =============================================================================
# matching and the words
# =============================================================================

def in_yahoo(e: dict, next_draft: int) -> bool:
    """A trade entry Yahoo would hold: it moves a player, or a pick of the next draft (a later one is agreed
    in the chat only)."""
    from .trade_record import parse_label
    sides = e["parsed"]["sides"]
    return any(s["gets"] for s in sides) or any(int(parse_label(p)[0]) == int(next_draft)
                                                for s in sides for p in s.get("picks") or [])


def matches(e: dict, p: Pending) -> bool:
    """The same two managers getting the same players (names through PlayerIndex). Picks and a riding drop
    aren't compared: this read doesn't carry them."""
    from .data_loader import PlayerIndex
    if p.sides is None:
        return False
    for s in e["parsed"]["sides"]:
        got = p.sides.get(s["manager"])
        if got is None or len(got) != len(s["gets"]):
            return False
        idx = PlayerIndex({n: n for n in got})
        if any(idx.get(n) is None for n in s["gets"]):
            return False
    return True


def entry_line(p: Pending, managers) -> str:
    """The `Trade: ...` line for it, checked by the ledger's own grammar. The side listed first in the
    league's order comes first."""
    from . import move_ledger as ml
    ms = sorted(p.sides, key=list(managers).index)
    line = "Trade: " + "; ".join(f"{m} gets {', '.join(p.sides[m])}" for m in ms)
    ml.parse(line, managers)
    return line


def _refusal(world, rows: list, states: list, line: str) -> str:
    """Why the ledger wouldn't take that line now ("" when it would): a dry run of the one check."""
    from . import move_ledger as ml
    try:
        ml.make_entry(world, line, rows, states)
        return ""
    except ml.EntryRefused as e:
        return str(e)


def next_window(world) -> Optional[tuple]:
    """(the week, its window's opening) of the next window: today's while it's open, else the next Monday's."""
    for w in sorted(world.weeks):
        if world.now < world.window_close(world.window_day(w)):
            return w, world.window_open(w)
    return None


def _day(d) -> str:
    return f"{d:%a %m-%d}"


def watch(world, rows: list, states: list, got: dict, cfg: dict, *, team_keys: dict, prior: dict = None,
          commissioner: str = None, next_draft: int, page=None) -> dict:
    """The night's block: {"read_at", "ids", "seen": {id: {"first", "after"}}, "items": [{"key", "text"}],
    "proposed": n, "statuses", "fields" (only for a trade it couldn't read), "error": None}. prior: the last
    good block (its "read_at" and "seen"). page: id -> the View Trade page's address."""
    from . import move_ledger as ml
    now, prior = world.now, prior or {}
    old = prior.get("seen") or {}
    seen = {i: old.get(i) or {"first": now.isoformat(timespec="seconds"), "after": prior.get("read_at")}
            for i in got["ids"]}
    ps = [pending(i, got["raw"].get(i), team_keys, world.rosters, now.tzinfo) for i in got["ids"]]
    real = [p for p in ps if not p.proposed]
    ents = [e for e in ml.live(world, ml.entries(rows, states), states)
            if e["kind"] == "trade" and in_yahoo(e, next_draft)]
    taken, items = {}, []
    for p in ps:
        hit = next((e for e in ents if e["id"] not in taken and matches(e, p)), None)
        if hit is not None:
            taken[hit["id"]] = p
    known = {p.id for p in taken.values()}
    left = [e for e in ents if e["id"] not in taken]
    blind = [p for p in real if p.sides is None]
    where = lambda p: f" Its page: {page(p.id)}" if page else ""
    for p in real:
        if p.id in known:
            continue
        if p.sides is None:
            maybe = (f" It may be entry {', '.join(str(e['id']) for e in left)}." if left else "")
            items.append({"key": f"no-entry {p.id}", "text": (
                f"**Trade {p.id} is pending in Yahoo and couldn't be matched to an entry:** {p.why}, so there is "
                f"only its number.{maybe}{where(p)}. If it has no entry, post it as `Trade: ...`.")})
            continue
        line = entry_line(p, world.managers)
        why = _refusal(world, rows, states, line)
        items.append({"key": f"no-entry {p.id}", "text": (
            f"**Trade {p.id} is pending in Yahoo with no entry.** Post this as an issue title: `{line}`. If the page "
            "shows draft picks or a drop, add them first (this read doesn't carry them)."
            + (f" As it is, the ledger would refuse it: {why}." if why else "") + where(p))})
    for e in ents:
        wday = date.fromisoformat(e["window"])
        p = taken.get(e["id"])
        if (p is not None and not p.proposed) or (wday - now.date()).days > cfg["lead_days"]:
            continue
        ms = [s["manager"] for s in e["parsed"]["sides"]]
        if p is not None:
            text = (f"**Entry {e['id']} isn't accepted in Yahoo yet** (`{e['text']}`, for the {_day(wday)} window): "
                    "Yahoo still shows it as proposed.")
        else:
            text = (f"**Entry {e['id']} has no pending trade in Yahoo** (`{e['text']}`, for the {_day(wday)} window). "
                    f"{' and '.join(ms)} need to send and accept it in Yahoo before then.")
            if blind:
                text += f" Trade {', '.join(p_.id for p_ in blind)} is pending and couldn't be read: it may be this one."
            elif set(ms) <= set(got.get("unseen") or []):
                text = (f"**Check entry {e['id']} in Yahoo** (`{e['text']}`, for the {_day(wday)} window): has it been "
                        f"sent and accepted there? Yahoo doesn't show this read a trade between {' and '.join(ms)}.")
        items.append({"key": f"no-trade {e['id']}", "text": text})
    nw = next_window(world)
    for p in real:
        s = seen[p.id]
        start = p.accepted_at or datetime.fromisoformat(s["after"] or s["first"])
        ends = start.date() + timedelta(days=cfg["review_days"])
        if nw is None or ends >= nw[1].date():
            continue
        e = next((x for x in ents if taken.get(x["id"]) is p), None)
        items.append({"key": f"runs-out {p.id}", "text": (
            f"**Trade {p.id}'s review runs out before the next window**"
            + (f" (entry {e['id']}: `{e['text']}`)" if e else "") + f": Yahoo's {cfg['review_days']} days end "
            + (f"{_day(ends)}" if p.accepted_at else f"about {_day(ends)}") + f", and the next window opens "
            f"{_day(nw[1])}. What Yahoo does with it then isn't known: decide before {_day(ends)}.{where(p)}")})
    return {"read_at": now.isoformat(timespec="seconds"), "ids": list(got["ids"]), "seen": seen, "items": items,
            "proposed": len(ps) - len(real), "statuses": {p.id: p.status for p in ps},
            "fields": {p.id: list(p.fields) for p in ps if p.sides is None},
            "unseen": list(got.get("unseen") or []), "error": None}


def last_block(base) -> Optional[dict]:
    """The last run record's trade_watch block that read Yahoo (no error), or None."""
    from pathlib import Path
    from .jsonl_log import read_rows
    from .nightly import RUNS_FILE
    p = Path(base) / RUNS_FILE
    if not p.is_file():
        return None
    return next((r[RUN_KEY] for r in reversed(read_rows(p)) if r.get(RUN_KEY) and not r[RUN_KEY].get("error")), None)


def run(base, now: datetime, lg, *, data=None, cfg: dict = None) -> dict:
    """The night's block on the league's files. Raises; the nightly's step records it."""
    from . import move_ledger as ml, yahoo_bot as yb
    from .data_loader import CURRENT_SEASON, team_key_managers
    c = config(cfg)
    keys = yb.team_keys_from(team_key_managers(base_path=base))
    comm = ml.commissioner(cfg)
    f = yb.team_fields(keys[comm])
    got = read(lg() if callable(lg) else lg, keys)
    world = ml.World.from_base(base, now=now, data=data)
    return watch(world, ml.read_rows(base), ml.read_states(base), got, c, team_keys=keys, prior=last_block(base),
                 commissioner=comm, next_draft=int(str(CURRENT_SEASON)[:4]) + 1,
                 page=lambda i: yb._fill(yb.TRADE_PAGES["pending_page"], {**f, "trade_id": i}))


def _rest(b: dict) -> str:
    return "the signed-in manager (not seen: " + ", ".join(b["unseen"]) + ")"


def detail(b: dict) -> str:
    """The step's line in the run record."""
    if b.get("error"):
        return f"TRADE WATCH FAILED (recorded, the run goes on): {b['error']}"
    n, k = len(b["ids"]), len(b["items"])
    return (f"{n} pending in Yahoo" + (f" ({b['proposed']} only proposed)" if b["proposed"] else "")
            + (f"; {k} to look at: " + ", ".join(x["key"] for x in b["items"]) if k else "; nothing to say")
            + (f"; couldn't read trade {', '.join(b['fields'])}" if b["fields"] else "")
            + (f"; Yahoo doesn't show trades without {_rest(b)}" if b.get("unseen") else ""))
