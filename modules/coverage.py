"""
coverage.py -- CV1 (claude/HANDOFF_CV1_COVERAGE_AND_FIXES_2026-12-22.md s.1):
every player we name has a Players row, a card and this season's stats.

Nick, 12-19: "I dont think we NEED to have a full row and card for every NBA
player, sounds like overkill to me. I just want everyone who SHOULD be
involved to be involved."

    named(base, payload, ...) -> {"players": {name: [source]}, "errors": {source: why}}
                                  THE ONE LIST of who is named, and where
    extra(payload, nm) -> [{"name", "where"}]     named, and on none of the hub's own lists
    check(payload, side, ...) -> dict             who lacks a row, a card or stats
    lines(rec) -> [str]                           the check in words, for the run's record
    python -m modules.coverage [--state PATH]     the check on a built hub (reads only)

HOW A MISSING PLAYER GETS IN: hub_state.build asks named() before
hub_cards.annotate and puts extra() in payload["also_named"]; annotate gives
each a card key, so he is in the hub's card list (cards.players). Everything
else already follows that list: the Players rows (hub_v2.players.universe),
the card, and the next actuals run's daily lines
(player_actuals.hub_names, under the same cap). One night's lag, as for a new
free agent.

WHO IS NAMED (SOURCES, in order): the hub's own lists (rosters, free agents,
stash, trade block, moves); every Advice option; the kept trade ideas; this
season's trades; the move ledger's entries and queue; injury and rest entries;
the open injury and flag cards; the open flags; everyone a league team used,
drafted or kept this season; the record book's rows from this season; last
night's top games; the newest newsletter; the free agents the GM is given.

THE LINE: HISTORY IS NOT COVERAGE. A player named only for something from an
earlier season (the record book, a past draft, trade, award or Team > Stats
season, a manager card's history, a past trade in the GM's snapshot) needs no
card. A closed or expired card and "rest_no_entry" (an answer to a flag, not an
entry: PL1 decision 2) don't name anyone either.

READING TEXT: a source that is prose (the newsletter) or a deep tree (Advice)
is searched for the full names of the players of THIS season (vocabulary:
PLAYERLIST, the rosters, the actuals cache, basketball-reference's this-season
list), longest first, whole words, accents and curly quotes folded. A last name
alone is never read: it can't say who.

SOFT: a source that can't be read is in "errors", by name, and the check says
so; the rest are still read. Nothing here stops a hub or a run. READ-ONLY.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional

LABELS = {"rosters": "rosters", "free_agents": "free agents", "stash": "stash", "trade_block": "trade block",
          "moves": "moves", "advice": "Advice", "trade_ideas": "trade ideas", "trades": "this season's trades",
          "ledger": "the move ledger", "injuries": "injury and rest entries", "injury_cards": "injury cards",
          "flags": "flags", "season": "this season's teams and draft", "records": "the record book, this season",
          "last_night": "last night's top games", "newsletter": "the newest newsletter",
          "gm_free_agents": "the GM's free agents", "page": "the page"}
HUB_LISTS = ("rosters", "free_agents", "stash", "trade_block", "moves")
# the parts of the payload and its side file that are history (the docstring's line): page_names skips them
HISTORY = (("league_history",), ("v2", "league_history"), ("moved", "league.managers"), ("moved", "tstats.parts"),
           ("v2", "tstats"), ("v2", "league", "managers"))


class CoverageError(RuntimeError):
    """A source that is there and can't be read; named."""


# =============================================================================
# names in text
# =============================================================================

_SUFFIX = re.compile(r"\s+(?:Jr\.?|Sr\.?|II|III|IV|V)$")
_QUOTES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u02bc": "'"})


def _plain(text) -> str:
    """Accents and curly quotes folded: a name's spelling here and in the text compare the same."""
    s = unicodedata.normalize("NFKD", str(text).translate(_QUOTES))
    return "".join(c for c in s if not unicodedata.combining(c))


class Vocabulary:
    """The full names to look for: find(text) -> {name as given}. A name also answers to itself without its
    generational suffix ("Jimmy Butler"), unless that is another player's whole name."""

    def __init__(self, names: Iterable[str]):
        self.of: Dict[str, str] = {}
        full = {}
        for n in names:
            n = str(n).strip()
            if len(n.split()) >= 2:
                full.setdefault(_plain(n), n)
        self.of.update(full)
        for p, n in full.items():
            self.of.setdefault(_SUFFIX.sub("", p), n)
        words = sorted(self.of, key=lambda x: (-len(x), x))
        self.pat = re.compile(r"(?<![\w'-])(?:" + "|".join(re.escape(w) for w in words) + r")(?![\w-])") if words else None

    def find(self, text) -> set:
        return set() if self.pat is None else {self.of[m] for m in self.pat.findall(_plain(text))}


def vocabulary(base, extra: Iterable[str] = ()) -> Vocabulary:
    """This season's players (the docstring's READING TEXT). A missing file of the four RAISES CoverageError."""
    import pandas as pd
    from . import nba_reference, player_actuals as pa
    base = Path(base)
    names = list(extra)
    try:
        names += [str(n) for n in pd.read_excel(base / "data" / "PLAYERLIST.xlsx")["player_name"].dropna()]
        names += [n for v in _json(base, "config/ROSTERS.json")["rosters"].values() for n in v]
        blob = pa.load(base)
        names += [r["name"] for r in blob["players"].values()]
        seasons = nba_reference.load_cache(base).get("seasons") or {}
        names += list((seasons.get("this_season") or {})["players"])
    except Exception as e:                           # noqa: BLE001 -- named by the caller, per source
        raise CoverageError(f"this season's player names can't be read: {type(e).__name__}: {e}") from None
    return Vocabulary(names)


def _json(base, rel: str):
    p = Path(base) / rel
    if not p.is_file():
        raise CoverageError(f"{rel} is missing")
    return json.loads(p.read_text(encoding="utf-8"))


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)
    elif isinstance(x, dict):
        for k, v in x.items():
            yield str(k)
            yield from _strings(v)


def _in(x, vocab: Vocabulary) -> set:
    return vocab.find("\n".join(_strings(x)))


# =============================================================================
# the sources
# =============================================================================

class _Ctx:
    """What the sources read, each file once."""

    def __init__(self, base, payload, now, fa_records, season_names, vocab):
        self.base, self.payload, self.now = Path(base), payload, now
        self.fa_records, self.season_names, self._vocab = fa_records, season_names, vocab

    @property
    def vocab(self) -> Vocabulary:
        if self._vocab is None:
            self._vocab = vocabulary(self.base)
        return self._vocab

    @property
    def season(self) -> str:
        from .data_loader import CURRENT_SEASON
        return CURRENT_SEASON


def hub_lists(payload: dict) -> Dict[str, List[str]]:
    """{list: [name]}: the hub's own tables and lists, the walk hub_cards.annotate makes."""
    from .hub_cards import part_names
    fa = payload["free_agents"]
    return {
        "rosters": [p["name"] for rb in payload["rosters"].values() for p in rb["players"]],
        "free_agents": [r["name"] for r in fa["rows"] + (fa.get("range_rows") or [])],
        "stash": [r["name"] for r in payload["stash"]["rows"]],
        "trade_block": [r["name"] for c in payload["trade_block"]["cards"] for ls in c["lists"] for r in ls["rows"]],
        "moves": [n for w in payload["moves"]["weeks"] for it in w["items"] for x in it["parts"] for n in part_names(x)]}


def _advice(c: _Ctx):
    """Every option of every goal, not only the card's: the Advice page and the GM list them all. No file: Advice
    is off or has never run."""
    if not (c.base / "output" / "advice_latest.json").is_file():
        return []
    blob = _json(c.base, "output/advice_latest.json")
    return _in({k: blob.get(k) for k in ("managers", "goals")}, c.vocab)


def _trade_ideas(c: _Ctx):
    from . import trade_ideas as ti
    blob = ti.read(c.base) or {}
    return [n for t in (blob.get("trades") or {}).values() for k in ("gives", "drops", "adds")
            for v in (t.get(k) or {}).values() for n in v]


def _trades(c: _Ctx):
    return [p["player_name"] for t in _json(c.base, "config/TRADES.json").get("trades") or []
            if str(t.get("season")) == c.season for p in t.get("players") or []]


def _ledger(c: _Ctx):
    from . import move_ledger as ml
    return _in([r.get("parsed") for r in ml.read_rows(c.base)], c.vocab)


def _injuries(c: _Ctx):
    from .data_loader import load_injury_overrides
    blob = load_injury_overrides(c.base / "config" / "INJURY_OVERRIDES.json")
    return [str(e["player_name"]) for k in ("players", "rest", "plays") for e in blob.get(k) or []]


def _injury_cards(c: _Ctx):
    """The drafts that still stand (their valid_until) and the open flag cards (flag_cards.is_open)."""
    if not (c.base / "output" / "injury_drafts.json").is_file():
        return []
    from . import flag_cards
    blob = _json(c.base, "output/injury_drafts.json")
    out = [d["player"] for d in blob.get("drafts") or [] if d.get("pushed") and d.get("valid_until")
           and datetime.fromisoformat(d["valid_until"]) > c.now]
    return out + [f["player"] for f in blob.get("flag_cards") or [] if f.get("player") and flag_cards.is_open(f, c.now)]


def _flags(c: _Ctx):
    from . import open_flags
    if not (c.base / "output" / "nightly_runs.jsonl").is_file():
        return []
    out = []
    for f in open_flags.flags(open_flags.latest_block(c.base)):
        out += [f.get("player")] + list(f.get("sent_down") or [])
    return [n for n in out if n]


def _season(c: _Ctx):
    """Everyone a league team used this season (the lineups the caller loaded) and this season's draft and keepers."""
    picks = _json(c.base, "config/DRAFT_PICKS_CURRENT.json").get("picks") or []
    return list(c.season_names or []) + [p["player_name"] for p in picks if p.get("player_name")]


def _records(c: _Ctx):
    """The record book's rows from THIS season (a row says its season)."""
    out = set()

    def walk(x):
        if isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, dict):
            if str(x.get("season")) == c.season:
                out.update(_in(x, c.vocab))
            else:
                for v in x.values():
                    walk(v)
    walk(_json(c.base, "config/RECORDS.json"))
    return out


def _last_night(c: _Ctx):
    from . import nba_top_night as nt
    from .hub_v2.home import TOP_SHOWN
    blob = nt.read(c.base)
    if blob is None:
        return []
    if "error" in blob:
        raise CoverageError(blob["error"])
    top = sorted(blob["top"], key=lambda r: (-float(r["points"]), r["name"]))
    return [r["name"] for r in top[:TOP_SHOWN]]


def _newsletter(c: _Ctx):
    """The newest issue as published: the archive's file the payload names (its .enc's plaintext twin)."""
    from .gm_pack import ISSUE_FILE, issue_lines
    cur = (c.payload.get("newsletter") or {}).get("current")
    if not cur:
        return []
    name = re.sub(r"\.enc$", ".html", str(cur["file"]))
    if not ISSUE_FILE.match(name):
        raise CoverageError(f"the newest issue's file {cur['file']!r} is not a published issue's")
    p = c.base / "output" / "hub_archive" / name
    if not p.is_file():
        raise CoverageError(f"output/hub_archive/{name} is missing")
    return c.vocab.find("\n".join(issue_lines(p.read_text(encoding="utf-8"))))


def _gm_free_agents(c: _Ctx):
    """The free agents the GM's snapshot lists: the best gm_snapshot.FA_N by Yahoo's projection. fa_records are
    PLAYERLIST's free agents with claimed players out, as Advice's pool is."""
    from .gm_snapshot import FA_N
    if c.fa_records is None:
        return []
    rows = sorted(c.fa_records, key=lambda r: (-float(r["projectedFPPG"]), r["player_name"]))
    return [r["player_name"] for r in rows[:FA_N]]


SOURCES = (("advice", _advice), ("trade_ideas", _trade_ideas), ("trades", _trades), ("ledger", _ledger),
           ("injuries", _injuries), ("injury_cards", _injury_cards), ("flags", _flags), ("season", _season),
           ("records", _records), ("last_night", _last_night), ("newsletter", _newsletter),
           ("gm_free_agents", _gm_free_agents))


# =============================================================================
# the one list
# =============================================================================

def named(base, payload: dict, *, now: datetime = None, fa_records: Optional[list] = None,
          season_names: Optional[Iterable[str]] = None, vocab: Vocabulary = None) -> dict:
    """{"players": {name: [source, ...]}, "errors": {source: why}}: everyone named now, one entry a player (his
    first source's spelling; PlayerIndex rules), each with every source that names him. fa_records: PLAYERLIST's
    free agents (hub_state's); season_names: every player in this season's lineups."""
    from .data_loader import PlayerIndex
    from .league_clock import league_now
    c = _Ctx(base, payload, now or league_now(), fa_records, season_names, vocab)
    idx, out, errors = PlayerIndex(), {}, {}

    def add(src: str, names):
        for n in names:
            n = str(n)
            canon = idx.canonical(n)
            if canon is None:
                idx[n] = n
                out[n] = []
                canon = n
            if src not in out[canon]:
                out[canon].append(src)
    for src, names in hub_lists(payload).items():
        add(src, names)
    for src, fn in SOURCES:
        try:
            add(src, sorted(set(fn(c))))
        except Exception as e:                       # noqa: BLE001 -- soft, and said: errors[src]
            errors[src] = f"{type(e).__name__}: {e}".splitlines()[0][:300]
    return {"players": out, "errors": errors}


def extra(nm: dict) -> List[dict]:
    """[{"name", "where"}]: the players named that none of the hub's own lists has, so no card would be made."""
    return [{"name": n, "where": list(w)} for n, w in sorted(nm["players"].items()) if not set(w) & set(HUB_LISTS)]


# =============================================================================
# the check
# =============================================================================

def page_names(payload: dict, side: Optional[dict], vocab: Vocabulary) -> set:
    """Every full name in the built hub's own words, history left out (HISTORY): the check that the list above
    misses nobody the page shows."""
    out = set()

    def walk(x, path):
        if path in HISTORY:
            return
        if isinstance(x, dict) and len(path) < 3:
            for k, v in x.items():
                walk(v, path + (str(k),))
        else:
            out.update(_in(x, vocab))
    walk({k: v for k, v in payload.items() if k not in ("also_named", "coverage", "cards")}, ())
    walk(dict(side or {}), ())
    return out


def check(payload: dict, side: Optional[dict], nm: dict, *, vocab: Vocabulary = None, cards: Optional[dict] = None) -> dict:
    """Who is named and lacks a card, a Players row or this season's stats. side: the Players file
    (hub_v2.data.players_file). vocab: also read the built page's own words (page_names). cards: the built cards
    (hub_cards.build), to count a card as there only when it was built.
    {"named", "with_all", "no_card": [{"name", "where"}], "no_row": [...], "no_stats": [{"name", "where", "why"}],
     "added": n, "by_source": {source: n}, "errors": {source: why}}."""
    from .data_loader import PlayerIndex
    players = {n: list(w) for n, w in nm["players"].items()}
    errors = dict(nm["errors"])
    if vocab is not None:
        try:
            idx = PlayerIndex({n: n for n in players})
            for n in sorted(page_names(payload, side, vocab)):
                if idx.canonical(n) is None:
                    players[n] = ["page"]
        except Exception as e:                       # noqa: BLE001 -- soft, and said
            errors["page"] = f"{type(e).__name__}: {e}".splitlines()[0][:300]
    reg = (payload.get("cards") or {}).get("players") or {}
    built = set(reg) if cards is None else set(cards["cards"])
    key_of = PlayerIndex({v["name"]: k for k, v in reg.items()})
    rows = ((side or {}).get("players") or ((payload.get("v2") or {}).get("players")) or {}).get("rows") or []
    row_of = PlayerIndex({r["name"]: r for r in rows})
    out = {"named": len(players), "with_all": 0, "no_card": [], "no_row": [], "no_stats": [],
           "added": len(payload.get("also_named") or []), "by_source": {}, "errors": errors}
    for n, w in sorted(players.items()):
        for s in w:
            out["by_source"][s] = out["by_source"].get(s, 0) + 1
        k, r = key_of.get(n), row_of.get(n)
        ok = True
        if k is None or k not in built:
            out["no_card"].append({"name": n, "where": w})
            ok = False
        if r is None:
            out["no_row"].append({"name": n, "where": w})
            ok = False
        elif r.get("season_note"):
            out["no_stats"].append({"name": n, "where": w, "why": r["season_note"]})
            ok = False
        out["with_all"] += ok
    return out


def lines(rec: Optional[dict]) -> List[str]:
    """The check for the run's record: nothing when everyone is covered and every source was read."""
    if not rec:
        return []
    if rec.get("error"):
        return [f"Coverage check FAILED: {rec['error']}"]
    out = []

    def who(xs):
        return "; ".join(f"{x['name']} ({', '.join(LABELS[s] for s in x['where'])})" for x in xs)
    if rec["no_card"]:
        out.append(f"Named with no card: {len(rec['no_card'])}: {who(rec['no_card'])}")
    only = [x for x in rec["no_row"] if x["name"] not in {y["name"] for y in rec["no_card"]}]
    if only:
        out.append(f"Named with no Players row: {len(only)}: {who(only)}")
    if rec["no_stats"]:
        out.append(f"Named with no stats this season yet: {len(rec['no_stats'])}: {who(rec['no_stats'])}")
    for s, why in sorted(rec["errors"].items()):
        out.append(f"Coverage couldn't read {LABELS[s]}: {why}")
    return out


def main(argv=None) -> int:
    """The check on a built hub, printed; exit 1 when somebody lacks something or a source couldn't be read."""
    import argparse
    ap = argparse.ArgumentParser(description="CV1: who is named and has no card, Players row or stats (reads only)")
    ap.add_argument("--base-path", default=".")
    ap.add_argument("--state", default=None, help="a scratch payload (default: output/hub_state.json)")
    a = ap.parse_args(argv)
    p = Path(a.state) if a.state else Path(a.base_path) / "output" / "hub_state.json"
    rec = json.loads(p.read_text(encoding="utf-8")).get("coverage")
    if rec is None:
        print(f"{p.name} has no coverage check: it was built before CV1")
        return 1
    if not rec.get("error"):
        print(f"{rec['named']} players named; {rec['with_all']} have a card, a row and stats; "
              f"{rec['added']} are here only because something other than the hub's lists names them.")
        print("  " + ", ".join(f"{LABELS[s]} {n}" for s, n in sorted(rec["by_source"].items(), key=lambda t: -t[1])))
    got = lines(rec)
    print("\n".join(got) if got else "Nobody is missing anything.")
    return 1 if got else 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
