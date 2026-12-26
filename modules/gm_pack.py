"""
gm_pack.py -- the GM's data pack: what the GM chat can look up beyond its
always-on core (claude/GM_TOOLS_DESIGN_2026-12-02.md s.3;
claude/HANDOFF_GT1_GM_TOOLS_2026-12-02.md s.2).

    load_hub(base, state=None) -> (payload, side)    the hub's payload with its side file
    build(base, run=None, state=None, cards=None) -> pack
    push(pack, url, token) -> dict                   POST the changed records to the Worker's /pack

THE PRINCIPLE (Nick, 12-02): only what the hub already shows the four
managers, plus the newsletters. Nothing is recomputed here: every record is
a view model the hub's own builders made, re-shaped and trimmed of what is
only there to draw it (chart geometry, CSS classes, tooltips, card slugs).

THE INPUT LIST (INPUTS) is explicit, and every read goes through Inputs, which
refuses any other path (and any path with "lore" in it):
  payload   output/hub_state.json           the hub's payload (build_hub_state)
  side      output/hub_players.json         its side file: the Players rows, League >
                                            History, and hub_v2.data.SIDE_KEYS (Team >
                                            Stats, Team > Schedule, the box scores,
                                            Market, the manager cards); checked against
                                            the payload by hub_v2.data.attach_players
  cards     output/hub_cards.json           the player cards (hub_cards.build), turned
                                            into the card's own strings by
                                            hub_v2.card.views (what the card shows)
  issue     output/hub_archive/weekNN-<sha12>.html
                                            the published issues, exactly as archived:
                                            the files the payload's newsletter archive
                                            lists (.enc -> .html of the same stem; the
                                            name's sha12 is checked). Never index.json
                                            (it holds the issues' keys), never a draft.
Never read: config/LEAGUE_LORE.json, group chat text, config/GM_JOURNAL.md,
any GM chat, tokens, keys, the hub's passphrase or salt, Yahoo credentials.
(GM5: the journal reaches the commissioner's GM only through its own push,
gm_snapshot.journal_payload / push_journal; no pack ever reads it.)

THE RECORDS: {"key", "section", "json", "search", "hash"}. json is the
record's text (at most CAP characters: a bigger one is split into parts,
key, key~2, ...; each part says "part i of n"); search is a few short lines
the Worker puts in its full-text index (players, trades, moves, newsletter
lines), each with where to look next; hash covers json and search, so an
unchanged record is not sent again (push asks the Worker for its hashes).
The run id (gm_snapshot.run_id, the snapshot's) goes with every upload and
is stored on every record the upload writes.

  players      player:<slug>             one per Players-tab player: his row, every
                                         Players column, his card (every game this
                                         season, the last 5 with minutes, career,
                                         keeper, history), his moves this season,
                                         and his games by week ahead (Team > Schedule)
  teams        team:<m>:stats            Team > Stats, this season (every row, rank)
               team:<m>:stats:<season>   ... each earlier season the hub shows
               team:league:stats:<s>     the four teams side by side, by season
               team:<m>:schedule         Team > Schedule: the next 3 weeks by day
               team:<m>:history          the manager card (seasons, rivals, trophies)
               team:<m>:moves            his moves this season (Market's feed)
  box          box:<w>:<a>-<b>           a matchup's box score (the whole week)
               box:<w>:summary           the week picker's cards (score, line, result)
  history      history:<kind>[:<x>]      champions, alltime, h2h, records[:group],
                                         trades, awards[:current], draft:<season>,
                                         standings:<season>
  newsletters  newsletter:<w>            an issue's text (split in parts)
  market       market:pool               the free agents the hub shows, with games
               market:range:<key>        Market's lists by range
               market:stash              the stash lists
               market:moves:<wk>         the moves feed, by week
  index        index:players             names and the hub's search keys
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional

SCHEMA = 1
CAP = 24_000                       # characters per record (the handoff's ~24,000)
CHUNK_BYTES = 500_000              # per POST: under the handoff's 1 MB, and the Worker's CPU (JSON.parse)
CHUNK_RECORDS = 400                # per POST: the Worker takes 500 (LIMITS.packRecords)
CHUNK_LINES = 3_500                # search lines per POST: the Worker takes 4,000 (LIMITS.searchLines)
SEARCH_CHARS = 300
LAST_GAMES = 15
SECTIONS = ("players", "teams", "box", "history", "newsletters", "market", "index")

STATE = Path("output") / "hub_state.json"
CARDS = Path("output") / "hub_cards.json"
ARCHIVE = Path("output") / "hub_archive"
ISSUE_FILE = re.compile(r"^week(\d{2})-([0-9a-f]{12})\.html$")
# The explicit input list (the module docstring). A role not here can't be read.
INPUTS = {"payload": "output/hub_state.json",
          "side": "output/hub_players.json",
          "cards": "output/hub_cards.json",
          "issue": "output/hub_archive/weekNN-<sha12>.html"}

# only there to draw a thing, never a fact: dropped from every record
DROP = frozenset({"tip", "tone", "h", "avg_h", "cls", "gcls", "ini", "ring", "spark", "cx", "cy", "dim", "wa", "wb",
                  "route", "href", "slot", "mono", "anchor", "on", "card", "style", "lab_k", "est", "photo"})


class PackError(RuntimeError):
    """An input the pack needs is missing, stale or not on the list; named."""


# =============================================================================
# the inputs
# =============================================================================

class Inputs:
    """Every file the pack reads, and nothing else (INPUTS). state / cards: a
    scratch payload and cards file (a local build); the side file is always the
    payload's own (hub_state.players_path_for)."""

    def __init__(self, base, state=None, cards=None):
        from .hub_state import players_path_for
        self.base = Path(base)
        self.state = Path(state) if state else self.base / STATE
        self.side = players_path_for(self.state)
        self.cards = Path(cards) if cards else self.base / CARDS
        self.read = []

    def path(self, role: str, name: str = None) -> Path:
        if role == "payload":
            p = self.state
        elif role == "side":
            p = self.side
        elif role == "cards":
            p = self.cards
        elif role == "issue":
            if not name or not ISSUE_FILE.match(name):
                raise PackError(f"not a published issue's file: {name!r}")
            p = self.base / ARCHIVE / name
        else:
            raise PackError(f"{role!r} is not on the pack's input list ({', '.join(INPUTS)})")
        # the file's own name, not the whole path: a folder named for something
        # else (pytest's tmp dir "test_a_lore_like...", a user folder) mustn't trip it
        if "lore" in p.name.lower():
            raise PackError(f"{p}: never a lore path")
        return p

    def text(self, role: str, name: str = None) -> str:
        p = self.path(role, name)
        if not p.is_file():
            raise PackError(f"{p.as_posix()} is missing")
        self.read.append(p.as_posix())
        return p.read_text(encoding="utf-8")

    def bytes(self, role: str, name: str = None) -> bytes:
        p = self.path(role, name)
        if not p.is_file():
            raise PackError(f"{p.as_posix()} is missing")
        self.read.append(p.as_posix())
        return p.read_bytes()

    def json(self, role: str, name: str = None):
        return json.loads(self.text(role, name))


def load_hub(base, state=None, inputs: Inputs = None):
    """(payload, side): the hub's payload with v2.players and League's History
    put back from its side file (hub_v2.data.attach_players, which RAISES when
    the side file was built for another payload: a stale pair is never used)."""
    from .hub_v2 import data
    ins = inputs or Inputs(base, state)
    payload = ins.json("payload")
    side = ins.json("side")
    if payload.get("v2") is None:
        raise PackError("the hub payload has no v2 view model (hub.version is not v2)")
    try:
        data.attach_players(payload, side)
    except data.V2Error as e:
        raise PackError(str(e)) from None
    return payload, side


# =============================================================================
# shaping
# =============================================================================

def lean(x, drop=DROP):
    """The record's form of a view model: drawing-only keys dropped, empty
    values dropped from dicts (lists keep their positions: they are columns),
    and an SVG chart's model (a dict with "vb") reduced to its words (aria)."""
    if isinstance(x, dict):
        if "vb" in x:
            return x.get("aria") or None
        out = {}
        for k, v in x.items():
            if k in drop or (isinstance(k, str) and k.startswith("_")):
                continue
            v = lean(v, drop)
            if v is None or v == "" or v == [] or v == {}:
                continue
            out[k] = v
        return out
    if isinstance(x, list):
        return [lean(v, drop) for v in x]
    return x


def dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), default=str)


def _search(text: str, nxt: str) -> list:
    t = re.sub(r"\s+", " ", str(text)).strip()
    return [t[:SEARCH_CHARS], nxt] if t else None


def split(key: str, obj, cap: int = CAP) -> list:
    """[(key, obj)]: obj itself when it fits, else parts key, key~2, ... each
    under cap, marked {"part": "i of n", "next": the next part's key}. A dict
    is split between its items, a list between its elements; a single item
    too big for a part is split the same way, one level down, and a string
    is cut (said in the part)."""
    if len(dumps(obj)) <= cap:
        return [(key, obj)]
    budget = cap - 200

    def pieces(x):
        if isinstance(x, dict):
            items = list(x.items())
            make = dict
        elif isinstance(x, list):
            items = list(enumerate(x))
            make = None
        else:
            return _cut(str(x), budget)
        out, cur = [], []
        for k, v in items:
            one = [(k, v)]
            if len(dumps(_mk(one, make))) > budget:          # one item alone is too big: split it too
                if cur:
                    out.append(_mk(cur, make))
                    cur = []
                for sub in pieces(v):
                    out.append(_mk([(k, sub)], make))
                continue
            if cur and len(dumps(_mk(cur + one, make))) > budget:
                out.append(_mk(cur, make))
                cur = []
            cur += one
        if cur:
            out.append(_mk(cur, make))
        return out
    parts = pieces(obj)
    n = len(parts)
    keys = [key] + [f"{key}~{i}" for i in range(2, n + 1)]
    out = []
    for i, p in enumerate(parts):
        body = {"part": f"{i + 1} of {n}", **({"next": keys[i + 1]} if i + 1 < n else {})}
        body["data"] = p
        out.append((keys[i], body))
    return out


def _cut(s: str, budget: int) -> list:
    """s in pieces whose JSON form (escapes included) fits budget."""
    out = []
    while s:
        n = min(len(s), budget)
        while n > 1 and len(dumps(s[:n])) > budget:
            n = int(n * 0.9)
        out.append(s[:n])
        s = s[n:]
    return out


def _mk(pairs, make):
    return dict(pairs) if make is dict else [v for _k, v in pairs]


class Pack:
    def __init__(self, run: str):
        self.run = run
        self.records = {}
        self.missing = {}

    def add(self, section: str, key: str, obj, search=None):
        if section not in SECTIONS:
            raise PackError(f"no section {section!r}")
        parts = split(key, obj)
        for i, (k, o) in enumerate(parts):
            text = dumps(o)
            srch = [s for s in (search or []) if s] if i == 0 else []
            h = hashlib.sha256((section + "\n" + text + "\n" + dumps(srch)).encode("utf-8")).hexdigest()[:32]
            self.records[k] = {"key": k, "section": section, "json": text, "search": srch, "hash": h}

    def soft(self, name: str, fn):
        """One section's builder; a failure is named in missing, never a gap."""
        try:
            fn()
        except Exception as e:                       # noqa: BLE001 -- named, never silent
            self.missing[name] = f"{type(e).__name__}: {str(e)[:300]}"


# =============================================================================
# the sections
# =============================================================================

def _moves_text(item: dict) -> str:
    """A moves-feed item, as the feed reads: "Mon 11-30 3:58 PM · Benton:
    added Coby White; dropped Jonathan Kuminga (Applied)"."""
    parts = []
    for p in item.get("parts") or []:
        parts.append("".join(str(s.get("t", "")) for s in p.get("segs") or []))
    when = " ".join(x for x in (item.get("when"), item.get("time")) if x)
    head = item.get("head") or ", ".join(item.get("ms") or [])
    tail = []
    if item.get("note"):
        tail.append(str(item["note"]))
    if item.get("state"):
        tail.append(str(item["state"]))
    return f"{when} · {head}: " + "; ".join(parts) + (f" ({'; '.join(tail)})" if tail else "")


def _moves_names(item: dict) -> set:
    return {str(s.get("t")) for p in item.get("parts") or [] for s in p.get("segs") or [] if s.get("card")} | \
           {str(s.get("card")) for p in item.get("parts") or [] for s in p.get("segs") or [] if s.get("card")}


def value_by_range(v2: dict, name: str) -> dict:
    """VTY2: {range label: his Value to you for each manager, its Title delta, and the team he's worth more to than
    his own}: v2["worth"], the numbers Players, Market and the rosters print. {} when nothing is priced."""
    from .hub_v2.worth import edges, whole
    w = v2.get("worth") or {}
    by = (w.get("values") or {}).get(name) or {}
    out = {}
    for r in w.get("ranges") or []:
        x = by.get(r["key"])
        if x:
            more = edges(w, name, r["key"])["more"]
            out[r["label"]] = lean({"to": {m: c["v"] for m, c in x.items()},
                                    "title_odds": {m: c["t"] for m, c in x.items() if c["tk"] is not None},
                                    "worth_more_to": f"{more[0]} {whole(more[1])}" if more else None,
                                    "counted_from_his_return": next((c["from"] for c in x.values() if c["from"]), None)})
    return out


def players(pack: Pack, v2: dict, moved: dict, views: Optional[dict]):
    """player:<slug> for every Players-tab row, and index:players."""
    P = v2["players"]
    rows = P["rows"]
    g = P.get("groups") or {}
    cells, cols = g.get("cells") or {}, g.get("cols") or {}
    feed = (moved.get("market.moves") or {}).get("items") or []
    ahead = {}                                       # rostered players' games and starts by week shown
    for m, t in (moved.get("sched.teams") or {}).items():
        for pane in t.get("panes") or []:
            for r in pane.get("rows") or []:
                ahead.setdefault(r.get("name"), {})[pane.get("label")] = {"games": r.get("g"), "starts": r.get("s")}
    index = []
    for i, r in enumerate(rows):
        key = r["key"]
        col = {}
        for ck, vals in cells.items():
            if i < len(vals) and vals[i] not in (None, "", "—"):
                col[(cols.get(ck) or {}).get("label", ck)] = vals[i]
        rec = {"name": r["name"], "kind": "free agent" if r.get("kind") == "fa" else r.get("kind"),
               "manager": r.get("m") or None, "team": (r.get("chip") or {}).get("team"),
               "nba": r.get("nba"), "positions": r.get("pos"), "age": r.get("age"),
               "ovr": r.get("ovr"), "ovr_change": (r.get("ovr_d") or {}).get("long"),
               "pot": r.get("pot"), "pot_change": (r.get("pot_d") or {}).get("long"),
               "dur": r.get("dur"), "dur_change": (r.get("dur_d") or {}).get("long"),
               "provisional": bool(r.get("prov")) or None, "ovr_note": r.get("ovr_note"),
               "keep": r.get("keep"), "keep_rank": r.get("keep_rank"),
               "status": [c.get("text") for c in r.get("chips") or [] if c.get("text")],
               "fppg": r.get("fppg"), "last_14": r.get("l14"), "last_14_vs_season": r.get("l14_ctx"),
               "games": r.get("gp"), "team_games": r.get("team_gp"), "total": r.get("total"),
               "total_rank": r.get("total_rank"), "availability": r.get("avail"),
               "grades": [f"{x.get('key')} {x.get('letter')} ({x.get('pct')})" + (f", {x['count']}" if x.get("count") else "")
                          for x in r.get("grades") or [] if x.get("letter")],
               "columns": col}
        if r["name"] in ahead:
            rec["weeks_ahead"] = ahead[r["name"]]
        rec["value_to_you"] = value_by_range(v2, r["name"])
        v = (views or {}).get(key)
        if v is not None:
            s = v.get("season") or {}
            bars = ((s.get("bars") or {}).get("bars") or [])
            rec["player_card"] = lean({
                "season": [f"{k.get('label')}: {k.get('value')} ({k.get('ctx')})" for k in s.get("kpis") or []],
                "league_note": s.get("league"), "minutes": s.get("minutes"),
                "last_games": [b.get("label") for b in bars][-LAST_GAMES:],
                "last_5": s.get("last"), "keep": (s.get("keep") or {}).get("text"),
                "career": {k: (v.get("career") or {}).get(k) for k in ("rows", "total", "note")},
                "keeper": {k: (v.get("keeper") or {}).get(k) for k in ("keep", "keep_ctx", "rank", "pot", "pot_d")},
                "history": v.get("history"),
                "notes": (v.get("hero") or {}).get("notes")})
        mv = [_moves_text(it) for it in feed if r["name"] in _moves_names(it) or key in _moves_names(it)]
        if mv:
            rec["moves_this_season"] = mv
        who = f"{rec['team']} ({rec['manager']})" if rec["manager"] else "free agent"
        pack.add("players", f"player:{key}", lean(rec),
                 [_search(f"{r['name']} · {r.get('pos') or ''} · {r.get('nba') or ''} · {who}",
                          f'player("{r["name"]}")')])
        index.append({"n": r["name"], "k": key, "q": r.get("q") or "", "t": rec["team"] or "free agent"})
    pack.add("index", "index:players", index)


def teams(pack: Pack, v2: dict, moved: dict, managers: list, season: str):
    parts = (moved.get("tstats.parts") or {})
    for k, t in (parts.get("teams") or {}).items():
        s, m = k.split("|", 1)
        body = lean({"season": s, "manager": m, "status": t.get("status"), "rows": t.get("chips"),
                     "detail": t.get("detail"), "by_week": [b.get("label") for b in (t.get("bars") or {}).get("bars") or []]})
        pack.add("teams", f"team:{m}:stats" if s == season else f"team:{m}:stats:{s}", body)
    by_season = {}
    for k, t in (parts.get("all") or {}).items():
        s, chip = k.split("|", 1)
        order = t.get("teams") or []
        rows = [{"stat": r.get("label"), **{order[j]: v for j, v in enumerate(r.get("values") or []) if j < len(order)},
                 "leader": [order[j] for j in r.get("lead") or [] if j < len(order)]}
                for r in t.get("rows") or []]
        by_season.setdefault(s, {"season": s, "status": t.get("status"), "groups": {}})["groups"][chip] = lean(rows)
    for s, body in by_season.items():
        pack.add("teams", f"team:league:stats:{s}", body)
    for m, t in (moved.get("sched.teams") or {}).items():
        panes = []
        for p in t.get("panes") or []:
            heads = p.get("heads") or []
            days = [f"{h.get('dow')} {h.get('d')}" for h in heads]
            code = {"s": "start", "q": "start if a Q plays", "i": "idle (bench)", "il": "IL slot"}
            players_ = []
            for r in p.get("rows") or []:
                d = [f"{days[j]} {code.get(c.get('c'), c.get('c'))}" for j, c in enumerate(r.get("cells") or [])
                     if c.get("c") and j < len(days)]
                players_.append({"player": r.get("name"), "sub": r.get("sub"), "games": r.get("g"),
                                 "starts": r.get("s"), "days": d, **({"il": True} if r.get("il") else {})})
            panes.append(lean({"week": p.get("label"), "dates": p.get("sub"), "opponent": (p.get("opp") or {}).get("text"),
                               "opponent_manager": (p.get("opp") or {}).get("m"),
                               "numbers": [f"{x.get('label')}: {x.get('v')} ({x.get('ctx')})" for x in p.get("tiles") or []],
                               "by_day": [x.get("dd") for x in p.get("strip") or []], "players": players_}))
        pack.add("teams", f"team:{m}:schedule", lean({"manager": m, "weeks": lean(t.get("ov")), "panes": panes,
                                                         "playoffs": t.get("playoffs")}))
    cards = ((moved.get("league.managers") or {}).get("cards") or {})
    for m, c in cards.items():
        pack.add("teams", f"team:{m}:history", lean({k: c.get(k) for k in ("team", "hero", "overview", "career", "rivals",
                                                                          "players", "trophies")}))
    feed = (moved.get("market.moves") or {}).get("items") or []
    for m in managers:
        mine = [_moves_text(it) for it in feed if m in (it.get("ms") or [])]
        pack.add("teams", f"team:{m}:moves", {"manager": m, "moves_this_season": mine},
                 [_search(x, f'team("{m}", "moves")') for x in mine])


def box(pack: Pack, moved: dict):
    from .hub_v2.page_box import COLS
    labels = [lab for _k, lab in COLS]
    for mid, mv in (moved.get("box.views") or {}).items():
        w = (mv.get("views") or {}).get("week")
        if not w:
            continue
        wk = re.match(r"w(\d+)-", mid)
        week = wk.group(1) if wk else mid
        boxes = {}
        for side_, b in (w.get("boxes") or {}).items():
            rows, sec = [], None
            for r in b.get("rows") or []:
                if "sec" in r:
                    sec = r["sec"]
                    continue
                vals = [c.get("t") for c in r.get("cells") or []]
                rows.append({"section": sec, "player": r.get("name"),
                             **{labels[j]: v for j, v in enumerate(vals) if j < len(labels) and v not in (None, "")},
                             **({"also": r["also"]} if r.get("also") else {}), **({"note": r["note"]} if r.get("note") else {})})
            boxes[side_] = {"team": b.get("team"), "rows": rows}
        body = lean({"week": week, "status": w.get("head"), "a": w.get("a"), "b": w.get("b"),
                     "by_day": w.get("lines"), "mvp": w.get("mvp"), "player_of_the_game": w.get("pog"),
                     "compare": w.get("cmp"), "won": w.get("won"), "absences": w.get("abs"),
                     "lineups": w.get("lineups"), "boxes": boxes})
        pack.add("box", f"box:{week}:{w.get('a')}-{w.get('b')}", body)
    for wk, p in (moved.get("box.past") or {}).items():
        cards_ = []
        for c in p.get("cards") or []:
            cards_.append(lean({k: c.get(k) for k in c if k != "win"}))
        pack.add("box", f"box:{wk}:summary", {"week": wk, "title": p.get("title"), "matchups": cards_})


def history(pack: Pack, v2: dict, moved: dict):
    lh = v2.get("league_history") or {}
    for k in ("champions", "alltime", "h2h"):
        if lh.get(k):
            pack.add("history", f"history:{k}", lean(lh[k]))
    rec = lh.get("records") or {}
    if rec:
        pack.add("history", "history:records", lean({k: rec.get(k) for k in ("tiles", "award_tiles", "award_note", "note")}
                                                    | {"groups": [g.get("label") for g in rec.get("groups") or []]}))
        for g in rec.get("groups") or []:
            slug = re.sub(r"[^a-z0-9]+", "-", str(g.get("label")).lower()).strip("-")
            pack.add("history", f"history:records:{slug}", lean(g))
    tr = (lh.get("trades") or {}).get("items") or []
    if tr:
        def ttext(t):
            sides = "; ".join(f"{s.get('m')} gets " + ", ".join(str(x.get("t")) for x in s.get("gets") or [])
                              for s in t.get("sides") or [])
            return f"{t.get('season')} {t.get('date')}: {sides}"
        pack.add("history", "history:trades", {"trades": [ttext(t) for t in tr]},
                 [_search(ttext(t), 'history("trades")') for t in tr])
    if lh.get("awards_past"):
        pack.add("history", "history:awards", lean(lh["awards_past"]))
    if moved.get("league.awards"):
        pack.add("history", "history:awards:current", lean(moved["league.awards"]))
    for s in (lh.get("draft") or {}).get("seasons") or []:
        pack.add("history", f"history:draft:{s.get('season')}", lean(s))
    cards = ((moved.get("league.managers") or {}).get("cards") or {})
    seasons = {}
    for m, c in cards.items():
        for r in ((c.get("career") or {}).get("rows") or []):
            seasons.setdefault(r.get("s"), []).append(lean({"manager": m, "team": r.get("team"), "finish": r.get("fin"),
                                                            "record": r.get("wl"), "points_a_week": r.get("ppw"),
                                                            "vs_league_avg": r.get("gap"), "playoffs": r.get("po")}))
    for s, rows in seasons.items():
        rows.sort(key=lambda x: (re.sub(r"\D", "", str(x.get("finish") or "9")) or "9", x["manager"]))
        pack.add("history", f"history:standings:{s}", {"season": s, "standings": rows,
                                                       "from": "each manager's card (League > Managers)"})


class _Text(HTMLParser):
    """An issue's visible text: block elements become lines, a table row one
    line with its cells joined by " | "; scripts, styles, SVG, templates and
    comments never come through."""
    SKIP = {"script", "style", "svg", "template", "head", "noscript", "title"}
    BLOCK = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "br", "section", "table", "ul", "ol",
             "blockquote", "header", "footer", "article", "figcaption"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.out = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" | ")

    def handle_startendtag(self, tag, attrs):
        if tag == "br":
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)


def issue_lines(html_text: str) -> list:
    p = _Text()
    p.feed(html_text)
    out = []
    for line in "".join(p.out).splitlines():
        line = " ".join(line.replace("\u200b", "").split()).strip(" |")
        if line:
            out.append(line)
    return out


def newsletters(pack: Pack, payload: dict, ins: Inputs) -> list:
    """newsletter:<week>: the text of every issue the hub's archive lists.
    Returns [(week, file)] read."""
    nl = payload.get("newsletter") or {}
    issues = ([nl["current"]] if nl.get("current") else []) + list(nl.get("archive") or [])
    done = []
    for it in issues:
        enc = str(it.get("file") or "")
        name = enc[:-4] + ".html" if enc.endswith(".enc") else enc
        m = ISSUE_FILE.match(name)
        if not m:
            raise PackError(f"the archive lists {enc!r}, not a published issue's file")
        raw = ins.bytes("issue", name)
        if hashlib.sha256(raw).hexdigest()[:12] != m.group(2):
            raise PackError(f"{name}: its bytes don't match its name (the archive's sha256)")
        raw = raw.decode("utf-8")
        week = str(int(m.group(1)))
        lines = issue_lines(raw)
        parts, cur, size = [], [], 0
        room = CAP - 600                             # the part's own fields; the text's escapes are counted
        pieces = [x for ln in lines for x in (_cut(ln, room // 2) if len(dumps(ln)) > room // 2 else [ln])]
        for ln in pieces:                            # a very long line goes in pieces, never cut short
            n = len(dumps(ln))                       # its escaped length less the quotes, plus a newline (\n)
            if cur and size + n > room:
                parts.append(cur)
                cur, size = [], 0
            cur.append(ln)
            size += n
        if cur:
            parts.append(cur)
        n = len(parts)
        for i, ls in enumerate(parts):
            key = f"newsletter:{week}" + ("" if i == 0 else f"~{i + 1}")
            body = {"week": week, "label": it.get("label"), "part": f"{i + 1} of {n}",
                    **({"next": f"newsletter:{week}~{i + 2}"} if i + 1 < n else {}), "text": "\n".join(ls)}
            srch = [_search(x, f"newsletter({week}, part {i + 1})") for x in ls if len(x) >= 20]
            pack.add("newsletters", key, body, srch)
        done.append((week, name))
    return done


def market(pack: Pack, v2: dict, moved: dict):
    P = v2["players"]
    g = P.get("groups") or {}
    cells, cols = g.get("cells") or {}, g.get("cols") or {}
    want = ("proj", "l7", "l30", "next", "nx3", "semis", "finals", "cup", "b2b", "status", "back", "avail", "missed",
            "adds", "drops", "owners")
    w = v2.get("worth") or {}                        # VTY2: the pages' numbers, on the range they open on
    vu = {n: x[w["default"]] for n, x in (w.get("values") or {}).items() if w.get("default") in x}
    rest = next((r for r in w.get("ranges") or [] if r["key"] == w.get("default")), None)
    pool = []
    for i, r in enumerate(P["rows"]):
        if r.get("kind") != "fa":
            continue
        row = {"player": r["name"], "positions": r.get("pos"), "nba": r.get("nba"), "age": r.get("age"),
               "fppg": r.get("fppg"), "last_14": r.get("l14"), "ovr": r.get("ovr"), "pot": r.get("pot"),
               "dur": r.get("dur"), "status": [c.get("text") for c in r.get("chips") or [] if c.get("text")]}
        for k in want:
            if k in cells and i < len(cells[k]) and cells[k][i] not in (None, "", "—"):
                row[(cols.get(k) or {}).get("label", k)] = cells[k][i]
        if r["name"] in vu:
            row["value_to_you"] = {m: x["v"] for m, x in vu[r["name"]].items()}
            row["value_to_you_title_odds"] = {m: x["t"] for m, x in vu[r["name"]].items() if x["tk"] is not None}
            row["value_to_you_drop"] = {m: x["vs"] for m, x in vu[r["name"]].items() if x["kind"] == "fa"}
        pool.append(lean(row))
    over = f"{rest['label']} ({rest['sub']})" if rest else "no range (nothing priced on this run)"
    pack.add("market", "market:pool", {"free_agents": pool,
                                       "value_to_you": f"Value to you over {over}, the number Players, Market and the "
                                                       "rosters print: points, title odds in points, and the drop it "
                                                       "pairs with. Each Market range has its own "
                                                       "(market:range:<key>); a rostered player's are in his "
                                                       "player record"})
    if w.get("values"):
        pack.add("market", "market:value", lean({
            "what": "Value to you, for every player and every manager, by range (each player's record has his numbers)",
            "rostered_players": "points he puts in that team's best daily lineups, against the best free agent in the "
                                "same spot",
            "free_agents": "points against the player that team would miss least: compare free agents only with each other",
            "below_zero": "the best free agent would do more in his place; he can only be added once, so below zero "
                          "doesn't make each of them a drop",
            "worth_more_to": "the team he would help most, when that beats his own team's by more than the noise",
            "ranges": [{"range": r["label"], "weeks": r["sub"],
                        "too_close_to_call_under": (w.get("noise") or {}).get(r["key"])} for r in w.get("ranges") or []]}))
    rg = moved.get("market.ranges") or {}
    labels = {x.get("key"): f"{x.get('label')} ({x.get('sub')})" for x in rg.get("list") or []}
    for k, t in (rg.get("avail") or {}).items():
        # VTY1: each range's own Value to you (its weeks' sum) and its own best drop, by name
        rows = [dict({x: y for x, y in r.items() if x not in ("vu", "vd", "vt", "cells")},
                     cells={x: y for x, y in (r.get("cells") or {}).items() if x != "w"},
                     **({"value_to_you": r["vu"]} if r.get("vu") else {}),
                     **({"value_to_you_title_odds": r["vt"]} if r.get("vt") else {}),
                     **({"value_to_you_drop": r["vd"]} if r.get("vd") else {})) for r in t.get("rows") or []]
        pack.add("market", f"market:range:{k}", lean({"range": labels.get(k, k), "weeks": t.get("weeks"),
                                                      "value_to_you": "points over this range's weeks, with the "
                                                                      "drop that costs least over them",
                                                      "free_agents": rows}))
    if rg.get("stash"):
        pack.add("market", "market:stash", lean({"by_range": {labels.get(k, k): v for k, v in rg["stash"].items()}}))
    by_wk = {}
    for it in (moved.get("market.moves") or {}).get("items") or []:
        by_wk.setdefault(str(it.get("wk") or "?"), []).append(_moves_text(it))
    for wk, items in by_wk.items():
        pack.add("market", f"market:moves:{wk}", {"week": wk, "moves": items},
                 [_search(x, f'history("moves", week {wk})') for x in items])


# =============================================================================
# build and push
# =============================================================================

def build(base=".", run: str = None, state=None, cards=None, label: str = None) -> dict:
    """The pack (the module docstring): {"schema", "run", "label", "built_at",
    "records": [...], "missing", "inputs", "seconds", "bytes"}. RAISES
    PackError when the hub payload or its side file can't be read (no pack
    without them); any one section that fails is named in missing."""
    from datetime import datetime
    from . import gm_snapshot
    from .data_loader import CURRENT_SEASON, MANAGERS
    t0 = time.perf_counter()
    ins = Inputs(base, state, cards)
    payload, side = load_hub(base, state, ins)
    v2 = payload["v2"]
    moved = side.get("moved") or {}
    pack = Pack(run or gm_snapshot.run_id(base))
    views = None
    try:
        from .hub_v2 import card as card_v
        cobj = ins.json("cards")
        if cobj.get("generated_at") != payload.get("generated_at"):
            raise PackError(f"the cards were built for {cobj.get('generated_at')}, the hub for "
                            f"{payload.get('generated_at')}")
        views = card_v.views(payload, cobj)
    except Exception as e:                           # noqa: BLE001 -- the rows still go; the cards are named
        pack.missing["cards"] = f"{type(e).__name__}: {str(e)[:300]}"
    read = []
    pack.soft("players", lambda: players(pack, v2, moved, views))
    pack.soft("teams", lambda: teams(pack, v2, moved, list(MANAGERS), CURRENT_SEASON))
    pack.soft("box", lambda: box(pack, moved))
    pack.soft("history", lambda: history(pack, v2, moved))
    pack.soft("newsletters", lambda: read.extend(newsletters(pack, payload, ins)))
    pack.soft("market", lambda: market(pack, v2, moved))
    recs = list(pack.records.values())
    return {"schema": SCHEMA, "run": pack.run,
            "label": label or f"the hub built {payload.get('generated_at')}",
            "hub_built": payload.get("generated_at"), "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "records": recs, "missing": pack.missing, "inputs": list(ins.read), "issues": read,
            "seconds": round(time.perf_counter() - t0, 2),
            "chars": sum(len(r["json"]) for r in recs)}


def summary(pack: dict) -> dict:
    by = {}
    for r in pack["records"]:
        s = by.setdefault(r["section"], {"records": 0, "chars": 0, "largest": 0, "search": 0})
        s["records"] += 1
        s["chars"] += len(r["json"])
        s["largest"] = max(s["largest"], len(r["json"]))
        s["search"] += len(r["search"])
    return by


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _post(url: str, token: str, body: dict, timeout: float = 60.0) -> dict:
    from .gm_snapshot import USER_AGENT
    data = dumps(body).encode("utf-8")
    req = urllib.request.Request(url.rstrip("/") + "/pack", data=data, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": USER_AGENT,
                                          "Authorization": f"Bearer {token}"})
    opener = urllib.request.build_opener(_NoRedirect)  # never follow a redirect with the token
    try:
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        said = e.read().decode("utf-8", "replace")[:300]
        raise PackError(f"the Worker answered {e.code}: {said}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise PackError(f"could not reach the Worker: {e}") from None


def chunks(records: list, limit: int = None) -> list:
    """The records in POST bodies of at most `limit` bytes each (CHUNK_BYTES), CHUNK_RECORDS
    records and CHUNK_LINES search lines (the Worker's limits, with room)."""
    limit = CHUNK_BYTES if limit is None else limit
    out, cur, size, lines = [], [], 0, 0
    for r in records:
        n = len(dumps(r).encode("utf-8")) + 1
        k = len(r.get("search") or [])
        if cur and (size + n > limit or len(cur) >= CHUNK_RECORDS or lines + k > CHUNK_LINES):
            out.append(cur)
            cur, size, lines = [], 0, 0
        cur.append(r)
        size += n
        lines += k
    if cur:
        out.append(cur)
    return out


def push(pack: dict, url: str, token: str) -> dict:
    """Upload the pack: ask the Worker which hashes it has, send the records
    that changed (chunks of at most CHUNK_BYTES), then "done" with every key,
    so the Worker drops records no longer in the pack and marks the run.
    RAISES PackError on any failure, with the Worker's own words."""
    if not url or not token:
        raise PackError("no Worker URL or upload token")
    if not url.startswith("https://"):
        raise PackError("the Worker URL must start with https:// (the token would go out unencrypted)")
    t0 = time.perf_counter()
    have = (_post(url, token, {"op": "hashes"}).get("hashes") or {})
    changed = [r for r in pack["records"] if have.get(r["key"]) != r["hash"]]
    sent = 0
    for c in chunks(changed):
        res = _post(url, token, {"op": "put", "run": pack["run"], "records": c})
        sent += int(res.get("stored") or 0)
    done = _post(url, token, {"op": "done", "run": pack["run"], "label": pack["label"], "built_at": pack["built_at"],
                              "keys": [r["key"] for r in pack["records"]]})
    return {"records": len(pack["records"]), "sent": sent, "unchanged": len(pack["records"]) - len(changed),
            "deleted": done.get("deleted", 0), "seconds": round(time.perf_counter() - t0, 2)}
