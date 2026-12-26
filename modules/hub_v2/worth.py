"""
hub_v2/worth.py -- VALUE TO YOU FOR EVERY PLAYER (VTY2, Nick 12-25; claude/
HANDOFF_VTY2_VALUE_TO_YOU_EVERYWHERE_2026-12-25.md): one number, one range, on
Market, Players and My team > Roster, off team_value.span_price's one pricing.

THE NUMBERS. T(roster) is the points of a roster's best daily lineups over the
range (team_value's total), R the viewer's active roster as it will stand:

    his own P          T(R) - max_F T(R - P + F)
    anyone else's X    p = the drop that maximises T(R - p + X);
                       T(R - p + X) - max_F T(R - p + F), the same p on both sides
                       (his own IL-slot players too: activating one drops p)
    a free agent F     max_p T(R - p + F) - T(R): VTY1's number, unchanged

  F runs over every free agent the night priced. Own players and everybody
  else's are on ONE scale (against the best free agent); free agents are on
  another (against the player he'd miss least): the page says so.
  AN INJURED PLAYER counts from his return (his entry's date, else the first
  game he has any chance to play), and so does the free agent he's compared
  with: only the days from then are summed, on both sides. No game he can play
  in the range: no number (the page's dash).
  Edge             value to the viewer minus value to his team, AS PRINTED, only
                   when the value to the viewer is above the range's noise.
  Worth more to    the other team with the biggest edge over his own, only when
                   he helps that team, both beyond the noise.
  Title delta      each week's points at that week's own price: the League
                   Champion race through week 15, the Playoff Champion race in
                   weeks 16-21. The Cup, or a range over both races: a dash.
  The noise        95% of numbers would move by less than this if the night were
                   priced again: BOOT resamples of the run's own simulations, each
                   picking its own drop and its own free agent, compared in pairs.
                   (Two real seeds on 12-25: 27 a value and 4 an edge over the
                   Rest of season; this gives 26 and 6.)

THE RECORD holds the PIECES, not the differences (rec["worth"], names by their
index in "names"):

    "g"  {manager: {set: {x: [T(R-p+x) - T(R), p, [by week]]}}}
    "r"  {manager: {set: {p: [T(R) - T(R-p), [[F, T(R-p+F) - T(R), [by week]], ...TOP best]]}}}

so a claim or a trade needs no new pricing for the managers it didn't touch:
who is a free agent and whose he is are read when the hub is built (derive),
and a claimed replacement gives way to the next best. A "set" is a range's days;
"<range>@<date>" the same days from a return on; "<range>+" (a window Monday's
night) the range as it will be after the close, when the join week moves on.
"""

from __future__ import annotations

from datetime import date
from typing import Dict, List, Optional, Sequence

TOP = 6              # replacements kept a drop: that many claims in a day before one is a dash
BOOT = 40            # resamples behind the noise
DP = 2               # the record's points; the by-week parts (Title delta only) one decimal
MINUS = "\u2212"
DASH = "\u2014"
DEFAULT = "ros"      # Nick, 12-25: every page starts on Rest of season


class WorthError(RuntimeError):
    """An input is missing or inconsistent; named."""


# =============================================================================
# the pricing (inside span_price)
# =============================================================================

def returns(ctx, names: Sequence[str]) -> dict:
    """{name: (index of the first ctx day he can play, the index his count starts at)} for a player sure
    to miss his team's first game(s) of the span; (None, None) when he never plays in it; nobody else."""
    from .. import marginal_value as mv
    out = {}
    pos = {d: i for i, (d, _w, _t) in enumerate(ctx.days)}
    for n in names:
        p = ctx.player(ctx.players.canonical(n))
        missed, first = False, None
        for i, (d, w, teams) in enumerate(ctx.days):
            if p.team not in teams:
                continue
            if mv._draws(ctx, p, d, w).any():
                first = i
                break
            missed = True
        if first is None:
            out[n] = (None, None)
        elif missed:
            back = pos.get(p.return_date) if p.return_date else None
            out[n] = (first, back if back is not None and back <= first else first)
    return out


class Pricer:
    """span_price's collector: every (drop, player) pair's day totals, kept as sums over the span's
    segments (cut at every week, range and return), per manager; pack() turns them into the record."""

    def __init__(self, ctx, sets: Dict[str, List[int]], fa: Sequence[str], rostered: Sequence[str]):
        import numpy as np
        self.np, self.ctx, self.fa, self.rostered = np, ctx, list(fa), [n for n in rostered if n not in set(fa)]
        gone = [n for n in self.rostered if n not in ctx.players]
        if gone:
            raise WorthError(f"no projection for {', '.join(gone)}: no value for a rostered player")
        self.names = self.fa + self.rostered
        self.ix = {n: i for i, n in enumerate(self.names)}
        self.sets = {k: list(v) for k, v in sets.items() if v}
        for k, v in self.sets.items():
            if v != list(range(v[0], v[-1] + 1)):
                raise WorthError(f"the range {k} is not one run of days")
        self.ret = returns(ctx, self.rostered)
        cuts = {0} | {i for i in range(1, len(ctx.days)) if ctx.days[i][1] != ctx.days[i - 1][1]}
        for v in self.sets.values():
            cuts |= {v[0], v[-1] + 1}
        cuts |= {b for _a, b in self.ret.values() if b is not None}
        self.cuts = sorted(c for c in cuts if c < len(ctx.days))
        self.seg_week = [ctx.days[c][1] for c in self.cuts]
        self.main = {k: self._mask(v[0], v[-1]) for k, v in self.sets.items()}
        self.M = np.stack([self.main[k] for k in self.sets]).astype(np.float32)
        self.g: dict = {}
        self.r: dict = {}
        self.boot: dict = {}
        self.new(None)

    def _mask(self, a: int, b: int):
        return self.np.array([1.0 if a <= c <= b else 0.0 for c in self.cuts])

    def new(self, m):
        self.m, self.mean, self.sims = m, {}, {}

    def add(self, p, x, arrs):
        """The (drop p, player x) pair's day arrays; x None: R - p alone; p and x None: R itself."""
        np = self.np
        seg = np.add.reduceat(np.asarray(arrs), self.cuts, axis=0)
        key = ("base",) if (p is None and x is None) else ("rest", p) if x is None else (p, x)
        self.mean[key] = seg.mean(axis=1)
        if key[0] != "rest":
            self.sims[key] = self.M @ seg.astype(np.float32)

    def rest_open(self):
        """An open spot: nobody leaves, so R - p is R."""
        self.mean[("rest", None)] = self.mean[("base",)]

    def where(self, x: str, sid: str):
        """(the set's id for him, its mask) -- the days from his return -- or None: he never plays in it."""
        v = self.sets[sid]
        teams = [i for i in v if self.ctx.player(self.ctx.players.canonical(x)).team in self.ctx.days[i][2]]
        if not teams:
            return None
        first, back = self.ret.get(x, (0, 0))
        if first is None or first > teams[-1]:
            return None
        if back <= v[0] or teams[0] >= first:
            return sid, self.main[sid]
        return f"{sid}@{self.ctx.days[back][0].isoformat()}", self._mask(back, v[-1])

    def _weeks(self, seg, mask, sid) -> list:
        """By the set's weeks (a week before his return is 0); [] for a one-week set: the points are the week's."""
        by = {self.ctx.days[i][1]: 0.0 for i in self.sets[sid]}
        for s, k, w in zip(seg.tolist(), mask.tolist(), self.seg_week):
            if k:
                by[w] += s * k
        return [round(x, 1) for x in by.values()] if len(by) > 1 else []

    def done(self, m: str, drops: list, own: Sequence[str], exact: dict):
        """Manager m is priced: his pieces. own: his active players (either week's roster); exact: {set:
        {free agent: the drop span_price itself chose}} (one drop on every page)."""
        np, base = self.np, self.mean[("base",)]
        key = lambda n: str(n)
        G = {k: v - base for k, v in self.mean.items() if k[0] not in ("base", "rest")}
        cost = {k[1]: base - v for k, v in self.mean.items() if k[0] == "rest"}
        num = lambda seg, mask: float((seg * mask).sum())
        pi = lambda p: -1 if p is None else self.ix[p]
        g, r = {}, {}

        def repl(sid, mask, p):
            row = r.setdefault(sid, {})
            if pi(p) not in row:
                fs = sorted(self.fa, key=lambda f: (-round(num(G[p, f], mask), 6), f))[:TOP]
                row[pi(p)] = [round(num(cost[p], mask), DP),
                              [[self.ix[f], round(num(G[p, f], mask), DP), self._weeks(G[p, f], mask, sid.split("@")[0])] for f in fs]]
        mine = set(own)
        for sid in self.sets:
            for p in drops:
                repl(sid, self.main[sid], p)
            for n in self.names:
                if n in mine:
                    at = self.where(n, sid)
                    if at is not None:
                        repl(at[0], at[1], n)
                    continue
                free = n in self.ix and self.ix[n] < len(self.fa)
                at = (sid, self.main[sid]) if free else self.where(n, sid)
                if at is None:
                    continue
                p = exact[sid][n] if free and sid in exact else min(
                    drops, key=lambda p: (-round(num(G[p, n], at[1]), 6), key(p)))
                if at[0] != sid:
                    repl(at[0], at[1], p)
                g.setdefault(at[0], {})[self.ix[n]] = [round(num(G[p, n], at[1]), DP), pi(p),
                                                       self._weeks(G[p, n], at[1], sid)]
        self.g[m], self.r[m] = g, r
        self._boot(m, drops, own)
        self.new(None)

    def _boot(self, m, drops, own):
        """BOOT resamples of the simulations: each one's own best drop and best free agent."""
        np, S = self.np, self.ctx.sims
        if not hasattr(self, "W"):
            rg = np.random.default_rng([int(self.ctx.seed), BOOT])
            self.W = np.stack([np.bincount(rg.integers(0, S, S), minlength=S) for _ in range(BOOT)]).astype(np.float32) / S
        mix = lambda a: np.tensordot(a, self.W, axes=([-1], [1]))             # ... x BOOT
        B = mix(self.sims[("base",)])
        xs = [n for n in self.rostered if n not in set(own)]
        F = mix(np.stack([np.stack([self.sims[p, f] for f in self.fa]) for p in drops])).max(axis=1)   # p, set, boot
        out = {p: B - F[i] for i, p in enumerate(drops) if p is not None}
        if xs:
            X = mix(np.stack([np.stack([self.sims[p, x] for x in xs]) for p in drops]))                # p, x, set, boot
            pick = X.argmax(axis=0)
            si, bi = np.arange(X.shape[2])[:, None], np.arange(BOOT)[None]
            for j, x in enumerate(xs):
                out[x] = X[pick[j], j, si, bi] - F[pick[j], si, bi]
        self.boot[m] = out

    def noise(self, owner: Dict[str, str]) -> dict:
        """{set: [a value's noise, an edge's]} (the module docstring); None where nothing was compared."""
        np, out = self.np, {}
        whole = [n for n in self.rostered if n not in self.ret]
        vals = [self.boot[m][x] for m in self.boot for x in whole if x in self.boot[m]]
        edges = [self.boot[m][x] - self.boot[owner[x]][x] for m in self.boot for x in whole
                 if x in self.boot[m] and owner.get(x) not in (None, m) and x in self.boot.get(owner.get(x), {})]

        def q(a, i):
            if not a:
                return None
            z = np.stack([v[i] for v in a])
            return round(float(np.quantile(np.abs(z[:, 0::2] - z[:, 1::2]), 0.95)), 1)
        for i, k in enumerate(self.sets):
            out[k] = [q(vals, i), q(edges, i)]
        return out

    def pack(self, owner: Dict[str, str]) -> dict:
        days = self.ctx.days
        ret = {}
        for n in self.rostered:
            at = {sid: self.where(n, sid) for sid in self.sets}
            row = {sid: "" if x is None else x[0].split("@")[1] for sid, x in at.items() if x is None or x[0] != sid}
            if row:
                ret[self.ix[n]] = row
        return {"names": self.names, "fa": len(self.fa), "ret": ret, "noise": self.noise(owner),
                "sets": {k: {"days": [days[v[0]][0].isoformat(), days[v[-1]][0].isoformat(), len(v)],
                             "weeks": list(dict.fromkeys(days[i][1] for i in v))} for k, v in self.sets.items()},
                "g": self.g, "r": self.r}


# =============================================================================
# the record read back: who is whose NOW, and the difference
# =============================================================================

def _derive_one(w: dict, managers: Sequence[str], owner, days_of: Dict[str, list]) -> tuple:
    """({range: {manager: {name: x}}}, {range: why}) from one record's pieces. owner: a PlayerIndex {name:
    manager} of everyone rostered now; days_of {range: [first, last, n]}. x = {"pts", "wk" {week: pts},
    "gross", "cost", "vs", "kind" "own" | "roster" | "fa", "from" a date or None}."""
    names, out, stale = w["names"], {}, {}
    held = [n in owner for n in names]
    by_days = {tuple(s["days"]): k for k, s in w["sets"].items()}
    for key, days in days_of.items():
        sid = key if (w["sets"].get(key) or {}).get("days") == days else by_days.get(tuple(days))
        if sid is None:
            stale[key] = "its weeks moved since the pricing"
            continue
        weeks = w["sets"][sid]["weeks"]
        split = lambda pts, wk: dict(zip(weeks, wk if wk else [pts]))
        out[key] = {}
        for m in managers:
            got, G, R = {}, w["g"].get(m) or {}, w["r"].get(m) or {}

            def free(s, p, but):
                for f, pts, wk in R[s][p][1]:
                    if f != but and not held[f]:
                        return f, pts, wk
                return None
            for i, n in enumerate(names):
                back = (w["ret"].get(str(i)) or {}).get(sid)
                if back == "":
                    continue
                s, si = f"{sid}@{back}" if back else sid, str(i)
                x = (G.get(s) or {}).get(si)
                if x is None:
                    if si not in (R.get(s) or {}) or owner.get(n) != m:
                        continue                              # not priced for him
                    f = free(s, si, i)
                    if f is None:
                        continue
                    got[n] = {"pts": -f[1], "wk": {k: -v for k, v in split(f[1], f[2]).items()},
                              "gross": R[s][si][0], "vs": names[f[0]], "kind": "own", "from": back}
                    continue
                pts, p, wk = x
                cost = R[s][str(p)][0]
                if not held[i]:
                    got[n] = {"pts": pts, "wk": split(pts, wk), "gross": pts + cost,
                              "vs": None if p < 0 else names[p], "kind": "fa", "from": None}
                    continue
                f = free(s, str(p), i)
                if f is None:
                    continue
                a, b = split(pts, wk), split(f[1], f[2])
                got[n] = {"pts": pts - f[1], "wk": {k: a[k] - b[k] for k in a}, "gross": pts + cost,
                          "vs": names[f[0]], "kind": "roster", "from": back}
            out[key][m] = got
    return out, stale


def derive(rec: dict, managers: Sequence[str], owner: Dict[str, str], ranges: Sequence) -> dict:
    """{"ranges": {key: {manager: {name: x}}}, "noise": {key: [value, edge]}, "stale": {key: why}} for the
    managers given (the ones team_value.reuse stands behind), each from his own repriced record when he
    has one (WR1), on the rosters as they are now."""
    from ..data_loader import PlayerIndex
    from .team_value import _days_sig
    own = {m: r for m, r in (rec.get("repriced") or {}).items() if r["league_day"] == rec["league_day"]}
    days = {r.key: _days_sig(list(r.days)) for r in ranges}
    held = PlayerIndex(dict(owner))
    out = {"ranges": {r.key: {} for r in ranges}, "noise": {}, "stale": {}}
    for src, ms in [(rec, [m for m in managers if m not in own])] + [(own[m], [m]) for m in managers if m in own]:
        if not ms:
            continue
        got, stale = _derive_one(src["worth"], ms, held, days)
        for k, by in got.items():
            out["ranges"][k].update(by)
        out["stale"].update(stale)
    w = rec["worth"]                                          # the night's: it compared every team
    by_days = {tuple(s["days"]): k for k, s in w["sets"].items()}
    for k, d in days.items():
        n = w["noise"].get(by_days.get(tuple(d)))
        if n and n[0] is not None:
            out["noise"][k] = {"value": n[0], "edge": n[0] if n[1] is None else n[1]}
    return out


# =============================================================================
# payload["v2"]["worth"]: the strings, one copy for every page
# =============================================================================

def whole(x: float) -> str:
    """A value as printed: a signed whole number ("+178", "\u221212", "0")."""
    n = int(round(float(x)))
    return "0" if n == 0 else ("+" if n > 0 else MINUS) + f"{abs(n):,}"


def printed(t: str) -> int:
    """The number a value's string says: every difference shown is of these."""
    return int(t.replace(MINUS, "-").replace(",", ""))


def title_of(wk: Dict[int, float], prices: Optional[Dict[int, tuple]]) -> Optional[float]:
    """Title delta: each week's points at that week's price. prices {week: (race, title points per point)}.
    None (a dash): a week with no race (the Cup), or weeks of two races."""
    if not prices or not wk or any(w not in prices for w in wk) or len({prices[w][0] for w in wk}) != 1:
        return None
    return sum(v * prices[w][1] for w, v in wk.items())


def block(tv: dict, prices: tuple, ranges: Optional[Sequence], managers: Sequence[str], names: Sequence[str] = ()) -> dict:
    """payload["v2"]["worth"] (NB1 writes it; the player card, Players, Market, the rosters and the GM's pack read
    it): {"error": None or why, "ranges": [{"key", "label", "sub"}] (Market's, in its order), "default",
    "values": {player: {range key: {manager: cell}}}, "owner": {rostered player: manager}, "noise": {range key:
    {"value", "edge"}}, "price_note"}. No entry where there is no number.

    cell = {"v": the value as printed, "k": the number, "t": Title delta as printed or a dash, "tk", and the
    tap's math, "a" minus "b" = "v" as printed: "a" what he adds to that team's best lineups in the spot, "b"
    what "vs" would (the best free agent; for a free agent, the player that team would miss least, "" an open
    spot), "kind" "own" | "roster" | "fa", "from" an injured player's return (ISO) or None}. team_value.compute's
    "worth"; prices: team_value.week_prices; names: the hub's own spellings (the ledger may spell one another way)."""
    from ..data_loader import PlayerIndex
    from .text import hub_words, signed1
    hub = PlayerIndex({n: n for n in names})
    say = lambda n: hub[n] if n in hub else n
    w = tv.get("worth")
    rl = list(ranges or [])
    keys = [r.key for r in rl]
    out = {"error": None, "ranges": [{"key": r.key, "label": r.label, "sub": hub_words(r.sub)} for r in rl],
           "default": DEFAULT if DEFAULT in keys else (keys[0] if keys else None),
           "values": {}, "owner": {}, "noise": {}, "stale": {}, "price_note": prices[1] if prices else None}
    out["error"] = tv.get("fa_error") or ("no window left this season" if tv.get("weeks") == [] else None) or ("no value for rostered players on this build" if w is None else w["error"])
    if out["error"]:
        return out
    out["owner"] = {say(n): m for n, m in w["owner"].items()}
    out["noise"], out["stale"] = dict(w["noise"]), dict(w["stale"])
    pr = prices[0] if prices else {}
    for k in keys:
        for m in managers:
            for n, x in (w["ranges"][k].get(m) or {}).items():
                v, t = whole(x["pts"]), title_of(x["wk"], pr.get(m))
                a = int(round(x["gross"]))
                out["values"].setdefault(say(n), {}).setdefault(k, {})[m] = {
                    "v": v, "k": round(x["pts"], 1), "t": DASH if t is None else signed1(t),
                    "tk": None if t is None else round(t, 4), "a": whole(a).lstrip("+"),
                    "b": whole(a - printed(v)).lstrip("+"), "vs": say(x["vs"]) if x["vs"] else "", "kind": x["kind"], "from": x["from"]}
    return out


def edges(worth: dict, name: str, key: str) -> dict:
    """One player over one range: {"edge": {manager: (points as printed, inside the noise)}, "more": (manager,
    points as printed) or None} (the module docstring's Edge and Worth more to)."""
    out = {"edge": {}, "more": None}
    o, by = worth["owner"].get(name), (worth["values"].get(name) or {}).get(key) or {}
    nz = worth["noise"].get(key)
    if o is None or o not in by or nz is None:
        return out
    for m, x in by.items():
        if m == o or x["k"] <= nz["value"]:
            continue
        d = printed(x["v"]) - printed(by[o]["v"])
        out["edge"][m] = (d, abs(d) <= nz["edge"])
        if d > nz["edge"] and (out["more"] is None or d > out["more"][1]):
            out["more"] = (m, d)
    return out


COLS = ("v", "e", "h", "t", "b", "g")
# the tap's words (page.WORTH_JS wOpen; for another team "you" reads "they"): a free agent added, his own player
# lost, a player traded for; both sides counted from a return; an edge too close, up, down; who he's measured against
SAY = {"a": "What you\u2019d gain by adding him.", "w": "What you\u2019d lose without him.",
       "x": "What you\u2019d gain by trading for him, before counting who you give up.",
       "f": " Both count from his return, ", "q": "Too close to call.", "p": "He\u2019s worth more to you than to his team.",
       "n": "He\u2019s worth more to his team than to you.", "b": " (best free agent)", "l": " (you\u2019d miss him least)",
       "s": "An open spot"}


def page_table(worth: dict, key: str, rows: Sequence[dict], games: Sequence[Optional[int]], notes: Optional[dict],
               managers: Sequence[str], label: str = "", sub: str = "") -> dict:
    """One range's numbers as the page reads them (page_market prints it once, in the range's own part, as JSON;
    page.WORTH_JS writes every table's cells from it, so one viewer, player and range is one string everywhere).
    rows: v2.players.rows; games: each one's over the range.

    {"k", "l": the range's label, "w": its weeks, "m": [manager], "s": the dash's line ({"all": text} or {manager: text}) or None,
     "t": SAY,
     "r": {row index: {"n": name, "o": his team ("": none), "f": "Jan 4" or "", "g": games, "h": value to his team,
           "b": [manager, "+12"] or None, "c": {manager index: [value, Title delta, edge or "", 1 when the edge is
           too close to call, "a", "b", "vs"]}}},
     "o": {"v0" (column, manager index) | "h" | "b" | "g": [row index, best first; the rows with none left out]}}"""
    from .text import md_text
    out, sort = {}, {}
    ms = list(managers)
    for i, z in enumerate(rows):
        n = z["name"]
        by = (worth["values"].get(n) or {}).get(key) or {}
        o, e = worth["owner"].get(n), edges(worth, n, key)
        r = {"n": n, "o": o or "", "f": "", "g": DASH if games[i] is None else str(games[i]), "h": DASH, "b": None, "c": {}}
        if games[i] is not None:
            sort.setdefault("g", []).append((games[i], i))
        if o in by:
            r["h"] = by[o]["v"]
            sort.setdefault("h", []).append((by[o]["k"], i))
        if e["more"]:
            r["b"] = [e["more"][0], whole(e["more"][1])]
            sort.setdefault("b", []).append((e["more"][1], i))
        for j, m in enumerate(ms):
            x = by.get(m)
            if x is None:
                continue
            ed = e["edge"].get(m)
            r["c"][str(j)] = [x["v"], x["t"], "" if ed is None else whole(ed[0]), 1 if ed and ed[1] else 0,
                              x["a"], x["b"], x["vs"]]
            if x["from"]:
                r["f"] = md_text(date.fromisoformat(x["from"]))
            for c, k in (("v", x["k"]), ("t", x["tk"]), ("e", None if ed is None else ed[0])):
                if k is not None:
                    sort.setdefault(f"{c}{j}", []).append((k, i))
        out[str(i)] = r
    name = lambda i: rows[i]["name"].lower()
    return {"k": key, "l": label, "w": sub, "m": ms, "s": notes, "t": SAY, "r": out,
            "o": {c: [i for _k, i in sorted(v, key=lambda t: (-t[0], name(t[1])))] for c, v in sort.items()}}


# =============================================================================
# the columns' words, the same on every page (Nick, 12-25: "I'd love to get all 3 of these tables to agree")
# =============================================================================

_VALUE = ("Value to you", "The points he puts in YOUR team's best daily lineups over the range, against the best free "
          "agent in the same spot. (A free agent is measured against the player you'd miss least, so compare free "
          "agents only with each other.) Below zero: the best free agent would do more in his place. You can only "
          "add him once. Injured: both count from his return. Tap a number for its math.")
_TITLE = ("Title \u0394", "Value to you in points of title odds: League Champion through Week 15, Playoff Champion in "
          "Weeks 16 to 21. The Cup pays a keeper, so it has none.")
_GAMES = ("Games", "The games he'll play over the range.")
WORDS = {
    "players": {"vtv": _VALUE, "vtd": _TITLE, "wg": _GAMES,
                "edge": ("Edge", "Value to you minus Value to his team, only for players who'd help you. Above zero: "
                                 "he's worth more to you than to them. Gray: too close to call."),
                "vht": ("Value to his team", "What he's worth to the team he's on, measured the same way.")},
    "roster": {"tv": _VALUE, "tdelta": _TITLE, "wg": _GAMES,
               "wmore": ("Worth more to", "The team he'd help most, when that's clearly more than he helps the team "
                                          "he's on, and by how much.")},
    "market": {"vtv": _VALUE, "vtd": _TITLE},
}


def _register():
    """Every header's definition is infotips.COLUMNS' (R4a): these are put there, once, from here."""
    from . import infotips
    for table, cols in WORDS.items():
        infotips.COLUMNS[table].update(cols)


_register()
