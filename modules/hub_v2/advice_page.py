"""
hub_v2/advice_page.py -- AR1 (claude/HANDOFF_AR1_ADVICE_REDESIGN_2026-11-29.md
s.2; the approved mock a1-a4): THE ENGINE SIDE of Market > Advice, redesigned
around the 3-week grid. Nick, 11-29: "regardless of what time frame I'm
picking ... I as a manager will always want to see the game grid over, say,
the next 3 weeks, and how my game grid will change if I make the move being
suggested." The grid is constant and the goal is a lens: the goal chips
re-rank one list of moves; they never change the grid.

ONE TEAM PER SCREEN: the "I'm..." pick's (none picked: the first team in page
order, and a line saying how to pick); "Other teams" switches without
changing the pick. Each team's view is its own lazy part when published.

    advice = {"intro", "foot", "error", "empty", "order": [manager],
              "teams": {manager: team view}}
    team view = {"m", "head": {"adds", "window"}, "grid": [week],
                 "chips": [{"key", "chip"}], "panes": {chip key: pane},
                 "moves": {move id: move}, "default": chip key}
    pane = {"title", "sub", "vs", "rows": [row], "stop", "asof", "adds"}
    row  = {"id", "rank", "add", "lines", "why", "value", "label", "then": row or None,
            "pending": bool}
    move = {"id", "head", "grid": moved weeks, "notes", "tiles", "cost",
            "cmp": {...}, "roster": "now" | "claim:K"}

THE NUMBERS ARE THE ENGINE'S: each option and step is advice_latest.json's
(options, dwp_grid, title_odds, also_wanted_by: advice_goals.entry and
balanced_entry); the grid and each move's days are ranges' (day_fill,
move_days: Team > Schedule's own fill), memoised across chips so a move shown
under several goals is filled once per day. Strings are made here (and in
grid.py); the page prints.
"""

from __future__ import annotations

from datetime import date
from typing import Callable, Dict, List, Optional

from . import grid as gd

DOT = " · "
MINUS = "−"
DASH = "—"
# AR2 s.4: an option whose goal number is within the noise of option 1's (advice_goals.near_top)
def updated_short(text) -> str:
    """HC1 K13: advice_live's "Updated 12:31 PM after the nightly run." as
    "Updated 12:31 PM." (what ran it is ours); any other text as it is."""
    t = str(text or "")
    if t.startswith("Updated ") and " after " in t:
        return t.split(" after ", 1)[0] + "."
    return t


def priced_text(as_of) -> str:
    """HC1 K13: a far goal's "As of 1:12 AM." as "Priced 1:12 AM" (no "in the nightly")."""
    t = str(as_of or "").strip().rstrip(".")
    return ("Priced " + t[len("As of "):]) if t.startswith("As of ") else (f"Priced{DOT}{t}" if t else "Priced")


NEAR_TOP = "≈ #1"
# AB1: a postseason goal's number (its race's chance) and its list's sub line
BRACKET_LABELS = {"semifinal": "semifinal win %", "playoff_title": "Playoff Champion %", "cup": "Cup %"}
BRACKET_RANKED = {"semifinal": "your semifinal win chance", "playoff_title": "your Playoff Champion chance",
                  "cup": "your Cup chance"}
NDASH = "–"

PICK_LINE = "Pick your team with I’m… at the top."
GOAL_UNPRICED = "This goal could not be priced for this team this run. Balanced’s advice stands."
VS_TEXT = {"same": "Same top move as Balanced",
           "noise": "Not clearly better than Balanced’s move for this goal"}
VS_CLAIM = {"noise": "Not clearly better than making no claim"}
HIDDEN_TEXT = "No matchup in these weeks."
HOLD_TEXT = "Balanced keeps a returner in IL this week, which blocks every move."
# Nick, 11-30: after the window closes, the hub (the closing run's) reuses the
# 4 PM pricing until the nightly; its Monday moves can't be made any more
CLOSED_TEXT = "This week’s window closed. New advice after the 12:05 AM update."


class AdvicePageError(RuntimeError):
    pass


def keep_line(k: dict) -> str:
    """H55, the fourth option's line: "keep Hurt in IL · moves still open
    (tagged Q)." -- short (the hub text rule); the numbers are advice_show's
    and the ⓘ's."""
    back = list(k.get("back") or [])
    if not back:
        raise AdvicePageError("the keep option names no returner")
    who = back[0] if len(back) == 1 else " and ".join(back)
    tags = sorted({str(t) for t in (k.get("tags") or {}).values()})
    return f"keep {who} in IL{DOT}moves still open" + (f" (tagged {'/'.join(tags)})." if tags else ".")


def early_line(d: dict) -> str:
    """H55, a recommended early activation: "activate Paolo Banchero now (no
    add), dropping Pascal Siakam." """
    s = f"activate {d['player']} now (no add)"
    if d.get("drops"):
        s += ", dropping " + " and ".join(d["drops"])
    return s + "."


def _pct(x) -> str:
    from .. import advice_live as al
    return DASH if x is None else al._pct(float(x))


def _who(name: str, key_of) -> dict:
    out = {"name": name, "card": key_of(name) if key_of else ""}
    tags = getattr(key_of, "tags", None)
    if tags is not None:
        out["tags"] = tags(name)                 # his status chips (the Players row's), names over chips
    return out


def _mv(d: dict) -> dict:
    # AR3: a stash's add goes straight into an IL slot (ranges.Moved: in, then IL; scores nothing)
    to_il = d.get("add") if d.get("kind") == "il_stash" else d.get("to_il")
    return {"add": d.get("add"), "drop": d.get("drop"), "to_il": to_il}


def stash_note(d: dict) -> str:
    """AR3 (Nick 12-01): what a stash really is, on its row. "+X to IL" (no
    drop): "to IL · no drop · back week N". A drop-paired stash, whose add the
    plan itself puts in IL: the plan fills the dropped player's spot with a
    replacement-level pickup, which uses an add -- said, since the move names
    no such player. "" for any other move."""
    if d.get("kind") == "il_stash":
        bw = d.get("back_week")
        return "to IL" + DOT + "no drop" + (f"{DOT}back week {bw}" if bw else "")
    sw = d.get("standin_week")
    if sw and d.get("drop"):
        return f"drops {d['drop']}; a free agent fills his spot (week {sw}, uses an add)"   # HC1 s.7 (Nick 12-01)
    return ""


def _sig(earlier: list, mv) -> tuple:
    f = lambda x: (x.get("add"), x.get("drop"), x.get("to_il"), tuple(x.get("activate") or ()))  # noqa: E731
    mvs = mv if isinstance(mv, list) else [mv]
    return (tuple(f(x) for x in earlier), tuple(f(x) for x in mvs))


def _lines(d: dict, key_of) -> list:
    """The move's other lines (the drop, an IL placement), as a step reads."""
    out = []
    if d.get("to_il"):
        out.append({"sign": "IL", "kind": "il", **_who(d["to_il"], key_of)})
    if d.get("drop"):
        out.append({"sign": MINUS, "kind": "down", **_who(d["drop"], key_of)})
    return out


def _pts3(d: dict, weeks, xs_all: list) -> float:
    """The Proj points tile (and compare's row): the engine's points change over
    the grid's weeks (dpts_grid: the same draws as the Win % rows), so the tile
    can't contradict them (Nick, 11-30: -25 beside +1.0/+0.3/+2.7%, from
    Yahoo's projections); an advice file from before it carries none: the
    fill's projected points, as before (advice_live.proj_points)."""
    from .. import advice_live as al
    g = d.get("dpts_grid")
    if g:
        v = [g.get(str(w["w"])) for w in weeks]
        if all(x is not None for x in v):
            return round(sum(float(x) for x in v), 3)
    return al.proj_points(xs_all)


def _engine_pts(d: dict, goal: dict, gw) -> Optional[float]:
    """The engine's points change over a row's weeks: a wins goal's own
    target_pts (its weeks), else the grid weeks' dpts_grid; None if absent."""
    if goal.get("target") == "wins" and d.get("target_pts") is not None:
        return float(d["target_pts"])
    g = d.get("dpts_grid") or {}
    v = [g.get(str(w)) for w in gw]
    return round(sum(float(x) for x in v), 3) if v and all(x is not None for x in v) else None


def _value(goal: dict, d: dict, show_title: bool) -> tuple:
    """(value, label) of a row: the goal's own number."""
    if goal["key"] == "balanced":
        if show_title and d.get("title_odds") is not None:
            return _pct(d["title_odds"]), "title odds"
        g = d.get("dwp_grid") or {}
        w = next(iter(g), None)
        return (_pct(g.get(w)), f"win % Wk {w}") if w else (DASH, "")
    t = d.get("target")
    if goal["target"] in BRACKET_LABELS:                 # AB1: the postseason goals' own number
        return _pct(t), BRACKET_LABELS[goal["target"]]
    if goal["target"] == "rs_title":
        if show_title:
            return _pct(t), "title odds"
        pts = d.get("target_pts")
        return (DASH if pts is None else f"{pts:+.0f}".replace("-", MINUS)), "proj points"
    ws = [int(w) for w in goal["weeks"]]
    if len(ws) > 1:
        return (DASH if t is None else f"{t:+.2f} wins".replace("-", MINUS)), f"Wks {ws[0]}{NDASH}{ws[-1]}"
    return _pct(t), f"win % Wk {ws[0]}"


class Builder:
    """One build's state: the range source, the free agents' Availability,
    the grid's weeks and one move_days memo for every chip and team."""

    def __init__(self, latest: dict, ctx: dict, order: list, team_of: dict, key_of, keep, *, show_title: bool,
                 odds_of: Callable = None):
        from . import schedule as sc
        self.latest, self.ctx = latest, ctx
        self.src, self.fa_av = ctx.get("ranges"), ctx.get("fa_av")
        self.order, self.team_of, self.key_of, self.keep = order, team_of, key_of, keep
        self.show_title = show_title
        self.odds_of = odds_of or (lambda m: None)
        wk = {int(w): list(v) for w, v in (ctx.get("wk_dates") or {}).items()}
        self.wk = wk
        self.today = ctx.get("today")
        self.week = int(ctx["week"]) if ctx.get("week") is not None else None
        if self.src is None or self.today is None or self.week is None or not wk:
            raise AdvicePageError("the Advice grid needs the range source, today and the week (ctx ranges, "
                                  "today, week, wk_dates)")
        self.weeks = gd.days_of(sc.shown_weeks(self.week, wk, self.today))
        self.memo = {}
        self.hz = latest["horizon"]
        self.eff = date.fromisoformat(str(self.hz["effective"])[:10])
        self.now = ctx.get("now")
        self.closed = self._closed()
        info = getattr(self.src.av, "info", {}) or {}
        fa_info = getattr(self.fa_av, "info", {}) if self.fa_av is not None else {}
        self.positions = lambda n: list(((info.get(n) or fa_info.get(n) or {}).get("positions")) or [])

    # ---- the grid ------------------------------------------------------------
    def base(self, m: str) -> list:
        k = ("base", m)
        if k not in self.memo:
            self.memo[k] = gd.week_view(self.src, m, self.weeks, self.today)
        return self.memo[k]

    def days(self, m: str, earlier: list, mv, from_day: date) -> Optional[Dict[int, list]]:
        """move_days over the grid's days, a zero row for each day before the
        move joins (from_day): the same roster both ways -- the earlier steps
        applied from their own day (self.eff, BN1 decision 2: a claim's grid
        shows the plan's activation on the days before the claim joins), the
        roster as it is before that. None when his games can't be counted (an
        add not in the free agents' schedule)."""
        from . import ranges
        out = {}
        try:
            for wk in self.weeks:
                live = [d for d in wk["days"] if d >= from_day]
                xs = ranges.move_days(self.src, self.fa_av, m, earlier, mv, live, self.memo) if live else []
                pre = [d for d in wk["days"] if self.eff <= d < from_day] if earlier else []
                ys = ranges.move_days(self.src, self.fa_av, m, [], list(earlier), pre, self.memo) if pre else []
                early = {y["d"]: y["day_after"] for y in ys}
                rows = []
                it = iter(xs)
                for d in wk["days"]:
                    if d >= from_day:
                        rows.append(next(it))
                    else:
                        x = early.get(d) or self.src.day(m, d)
                        rows.append({"d": d, "nba": x.nba, "n": x.count[0], "s": x.starts[0], "delta": 0,
                                     "pts": 0.0, "ins": [], "outs": [], "lost": x.lost, "seats": list(x.seats),
                                     "lost_after": x.lost, "seats_after": list(x.seats), "plays": list(x.sure),
                                     "day_before": x, "day_after": x})          # BN1: no change from this move
                out[int(wk["w"])] = rows
        except ranges.RangeError:
            return None
        return out

    # ---- a move --------------------------------------------------------------
    def move(self, m: str, d: dict, earlier: list, *, roster: str, joins: date, adds_text: str,
             goal_weeks: List[int] = ()) -> dict:
        """The move's entry (its grid, tiles, cost and compare numbers) -- one
        per (roster, earlier steps, move), shared by every chip that lists it."""
        from .. import advice_live as al
        sig = (m, roster, _sig(earlier, _mv(d)))
        hit = self.memo.get(("move", sig))
        if hit is not None:
            return hit
        n_ = self.memo["_n"] = self.memo.get("_n", 0) + 1
        mid = f"mv{n_}"
        by = self.days(m, earlier, _mv(d), joins)
        g = d.get("dwp_grid") or {}
        out = {"id": mid, "roster": roster, "grid": None, "notes": [], "missing": "", "tiles": [], "cost": [],
               "head": "", "cmp": None}
        base = self.base(m)
        mv_head = f"+ {d['add']}" + (f" {MINUS} {d['drop']}" if d.get("drop") else "") \
            + (f" (IL: {d['to_il']})" if d.get("to_il") else "") \
            + (" (to IL)" if d.get("kind") == "il_stash" else "")
        out["head"] = mv_head + (f"{DOT}joins {gd.dmd(joins)}" if joins > self.today else "")
        win = [(f"Wk {w['w']}", g.get(str(w["w"]))) for w in self.weeks]
        title = ({"label": "Title odds", "value": _pct(d.get("title_odds")),
                  "dir": "flat" if d.get("title_odds") is None else ("up" if d["title_odds"] > 0 else
                                                                      "down" if d["title_odds"] < 0 else "flat")}
                 if self.show_title else None)
        if by is None:
            out["missing"] = al.DAYS_MISSING
            out["tiles"] = al.day_tiles(None, win, title)
            xs_all, delta = [], {}
        else:
            mvw = gd.moved_view(base, by, self.positions, lambda d: self.src.day(m, d))
            out["grid"], out["notes"] = mvw["weeks"], mvw["notes"]
            xs_all = [x for w in self.weeks for x in by[int(w["w"])]]
            out["tiles"] = al.day_tiles(_pts3(d, self.weeks, xs_all), win, title)
            delta = mvw["delta"]
        cost = [adds_text]
        if d.get("drop"):
            k = self.keep(d["drop"]) if self.keep else None
            if k:
                cost.append(al.keep_text(d["drop"], k))
        also = list(d.get("also_wanted_by") or [])
        cost.append("Also wanted by " + ", ".join(also) if also else "Nobody else’s advice adds him")
        out["cost"] = cost
        pts = _pts3(d, self.weeks, xs_all) if by is not None else None
        out["cmp"] = {
            "name": d["add"],
            "rows": [
                {"k": "starts", "label": "Starts " + " / ".join(f"Wk {w['w']}" for w in self.weeks),
                 "text": " / ".join(gd._signed(int(delta.get(int(w["w"]), 0))) for w in self.weeks) if by else DASH,
                 "v": sum(delta.values()) if by else None, "better": "high"},
                {"k": "pts", "label": "Proj points (3 wks)",
                 "text": DASH if pts is None else (f"{pts:+.0f}".replace("-", MINUS) if round(pts) else "0"),
                 "v": pts, "better": "high"}]
            + [{"k": f"win{w['w']}", "label": f"Win % Wk {w['w']}", "text": _pct(g.get(str(w["w"]))),
                "v": g.get(str(w["w"])), "better": "high"} for w in self.weeks]
            + ([{"k": "title", "label": "Title odds", "text": _pct(d.get("title_odds")), "v": d.get("title_odds"),
                 "better": "high"}] if self.show_title else [])
            + [{"k": "drop", "label": "Drops", "v": None, "better": "",
                "text": (d["drop"] + (f" (keep {self.keep(d['drop'])})" if self.keep and self.keep(d["drop"]) else ""))
                if d.get("drop") else "nobody"},
               {"k": "also", "label": "Also wanted by", "v": None, "better": "",
                "text": ", ".join(also) if also else "nobody"}]}
        out["_by"] = by                         # the why line reads the goal's weeks off it (_xs)
        self.memo[("move", sig)] = out
        return out

    def _xs(self, mvd: dict, goal_weeks: List[int]) -> list:
        gw = {int(w) for w in goal_weeks}
        return [x for w in self.weeks if int(w["w"]) in gw for x in (mvd.get("_by") or {}).get(int(w["w"]), [])]

    # ---- a chip ----------------------------------------------------------------
    def team(self, m: str) -> dict:
        from .. import advice_live as al
        latest = self.latest
        e = latest["managers"].get(m)
        if e is None:
            raise AdvicePageError(f"advice_latest.json has no advice for {m}")
        g = latest.get("goals") or {}
        bw = int(self.hz["budget_week"])
        left = int(e["adds_left"])
        head = {"adds": f"{left} add{'s' if left != 1 else ''} left{DOT}week {bw}", "window": self.window_text()}
        view = {"m": m, "head": head, "grid": self.base(m), "chips": [], "panes": {}, "moves": {},
                "default": "balanced", "team": self.team_of.get(m, m)}
        picker = [x for x in (g.get("goals") or []) if x.get("public")] if (g and not g.get("error")) else []
        if not picker or picker[0]["key"] != "balanced":
            picker = [{"key": "balanced", "chip": "Balanced", "weeks": list(self.hz["weeks"]), "target": "balanced",
                       "near": True, "claim": False}] + [x for x in picker if x["key"] != "balanced"]
        chips = self._chip_order(picker)
        view["chips"] = [{"key": x["key"], "chip": x["chip"]} for x in chips]
        act = e.get("activation")
        held = (e.get("il_choice") or {}).get("choice") == "hold"
        kept = (e.get("il_choice") or {}).get("choice") == "keep"       # H55: in IL, moves still open
        earlier0 = []
        if act and not held and not kept:
            earlier0.append({"activate": list(act.get("back") or []), "drop": None})
            earlier0 += [{"drop": n} for n in act.get("drops") or []]
        for x in chips:
            if self.closed and not x.get("claim"):
                # this week's moves can't be made now: one line; the chat-claim chips stay
                view["panes"][x["key"]] = {
                    "key": x["key"], "title": f"Best moves for {x['chip']}" if x["key"] != "balanced"
                    else "Best moves (Balanced)", "sub": "", "vs": "", "rows": [], "stop": CLOSED_TEXT,
                    "asof": updated_short(self.latest.get("updated_text")), "adds": "", "near": bool(x.get("near", True)),
                    "pre": ""}
                continue
            view["panes"][x["key"]] = self.pane(m, x, e, g, earlier0, held, view["moves"])
        return view

    def _chip_order(self, picker: list) -> list:
        """Balanced, this week, the claim weeks, the other ranges, Rest of season
        (AG3a's order); a later single week (far_public) after them."""
        claims = [x for x in picker if x.get("claim")]
        out = []
        for x in picker:
            if x.get("claim"):
                continue
            out.append(x)
            if x["key"] == "next":
                out += claims
        if claims and not any(x["key"] == "next" for x in picker):
            out = [x for x in out if x["key"] == "balanced"] + claims + [x for x in out if x["key"] != "balanced"]
        return out

    def _closed(self) -> bool:
        """A window Monday's advice (priced before the close) shown after the
        close: the build's clock is past the horizon's close (Nick, 11-30)."""
        from datetime import datetime
        first = self.wk.get(self.week, [None])[0]
        if self.hz.get("kind") == "chat" or first != self.today or self.now is None:
            return False
        try:
            return self.now >= datetime.fromisoformat(str(self.hz["closes"]))
        except (KeyError, ValueError, TypeError):
            return False

    def window_text(self) -> str:
        """The next window (Home's Moves window, in a word): today's close on a
        window Monday before it closes, else the next fantasy week's Monday."""
        from datetime import datetime
        wk = self.wk
        if self.closed:
            nxt = wk.get(self.week + 1)
            return f"Window closed{DOT}next window {gd.dmd(nxt[0])}" if nxt else "Window closed"
        first = wk.get(self.week, [None])[0]
        if self.hz.get("kind") != "chat" and first == self.today:
            try:
                t = datetime.fromisoformat(str(self.hz["closes"]))
                h = t.strftime("%I").lstrip("0") or "12"
                return f"Window open{DOT}closes {h}:{t.strftime('%M')} {t.strftime('%p')}"
            except (KeyError, ValueError):
                return "Window open today"
        nxt = wk.get(self.week + 1)
        return f"Next window {gd.dmd(nxt[0])}" if nxt else "No window is left this season"

    def pane(self, m: str, x: dict, e: dict, g: dict, earlier0: list, held: bool, moves: dict) -> dict:
        from .. import advice_live as al
        key = x["key"]
        hz = self.hz
        p = {"key": key, "title": f"Best moves for {x['chip']}" if key != "balanced" else "Best moves (Balanced)",
             "sub": "", "vs": "", "rows": [], "stop": "", "asof": "", "adds": "", "near": bool(x.get("near", True)),
             "pre": ""}
        act = e.get("activation")
        kept = (e.get("il_choice") or {}).get("choice") == "keep"
        firsts = []
        if kept and not x.get("claim"):
            # H55: the fourth option -- he stays in IL (still IL-eligible today) and the moves stay open
            firsts.append(keep_line(e.get("keep") or {}))
        elif act and not held and act.get("text") and not x.get("claim"):
            # 4c3: the plan's activation comes first; every move here is priced after it (44a)
            firsts.append(act["text"])
        if not held and not x.get("claim"):
            # H55: a mid-week returner worth activating now rather than at the next window
            firsts += [early_line(d) for d in e.get("early") or [] if d.get("recommended")]
        if firsts:
            p["pre"] = "First: " + " ".join(firsts)
        if key == "balanced":
            src = ((g.get("balanced") or {}).get(m)) if g else None
            opts = (src or {}).get("options") or []
            closest = (src or {}).get("closest")
            p["sub"] = "Ranked on this week and next, and League Championship odds"
            plan = e.get("plan") or []
            stop_code = ("adds" if int(e["adds_left"]) <= 0 else
                         "bar" if (e.get("note") or "").startswith("nothing clears") else "pat")
            p["asof"] = updated_short(self.latest.get("updated_text"))            # HC1 K13
            if held:
                h = e.get("hold") or {}
                nums = ((h.get("texts") or {}).get("numbers") or "")
                p["stop"] = (al.hold_text(h) if h else HOLD_TEXT) + (f" {nums}" if nums else "")
                return p
            if not opts and plan and not src:
                # the goals block failed: Balanced's own plan steps still list
                opts = [dict(d, rank=i) for i, d in enumerate(plan[:1], 1)]
            step2 = plan[1] if len(plan) > 1 else None
            goal = {"key": "balanced", "target": "balanced", "weeks": list(hz["weeks"])}
            self._rows(p, m, goal, opts, step2, earlier0, joins=self.eff, roster="now", moves=moves,
                       budget=int(hz["budget_week"]), left=int(e["adds_left"]))
            if not p["rows"]:
                p["stop"] = self._stop(m, goal, closest, e.get("v2_empty") or al.EMPTY_V2[stop_code])
            return p
        ge = ((g.get("managers") or {}).get(m) or {}).get(key) or {}
        p["sub"] = self._sub(x)
        if not x.get("near") and ge.get("texts"):
            p["asof"] = priced_text(ge["texts"].get("as_of"))         # HC1 K13
        else:
            p["asof"] = updated_short(self.latest.get("updated_text"))
        if ge.get("pending"):
            p["stop"] = ge["pending"]
            return p
        if ge.get("error") or ge.get("not_priced") or "vs_balanced" not in ge:
            p["stop"] = GOAL_UNPRICED
            return p
        vs = ge["vs_balanced"]
        if vs == "hold":
            p["stop"] = HOLD_TEXT
            return p
        if vs == "no_adds":
            p["stop"] = al.EMPTY_V2["adds"]
            return p
        if vs == "hidden":
            p["stop"] = HIDDEN_TEXT
            return p
        cl = ge.get("claim") if x.get("claim") else None
        p["vs"] = (VS_CLAIM if cl else VS_TEXT).get(vs, "")
        goal = {"key": key, "target": x["target"], "weeks": list(x["weeks"])}
        opts = ge.get("options") or []
        plan = ge.get("plan") or []
        step2 = plan[1] if len(plan) > 1 and opts and plan[0].get("add") == opts[0].get("add") else None
        if cl:
            K = int(cl["week"])
            left = max(0, int(cl["adds_left"]))
            p["adds"] = f"{left} week-{K - 1} add{'s' if left != 1 else ''} left"
            earlier = list(earlier0) + [_mv(d) for d in (self.latest["managers"][m].get("plan") or [])] \
                if not cl.get("balanced_adds") == [] else list(earlier0)
            joins = date.fromisoformat(str(cl.get("joins") or self.wk[K][0].isoformat())[:10])
            self._rows(p, m, goal, opts, step2, earlier, joins=joins, roster=f"claim:{K}", moves=moves,
                       budget=K - 1, left=left, claim=cl)
        else:
            self._rows(p, m, goal, opts, step2, earlier0, joins=self.eff, roster="now", moves=moves,
                       budget=int(hz["budget_week"]), left=int(e["adds_left"]))
        if not p["rows"]:
            p["stop"] = self._stop(m, goal, ge.get("closest"), al.EMPTY_V2["pat"])
        return p

    def _sub(self, x: dict) -> str:
        if x["target"] == "rs_title":
            return "Ranked by League Championship odds"
        ws = list(x["weeks"])
        if x["target"] in BRACKET_RANKED:                # AB1: a plan for the stage's first week
            how = f"Chat claims for week {ws[0]}" if x.get("claim") else f"Moves for week {ws[0]}"
            return f"{how}, ranked by {BRACKET_RANKED[x['target']]}"
        if x.get("claim"):
            return f"Chat claims for week {ws[0]}, ranked by week {ws[0]} win chance"
        if len(ws) == 1:
            return f"Ranked by week {ws[0]} win chance"
        return f"Ranked by matchups won, weeks {ws[0]}{NDASH}{ws[-1]}"

    def _stop(self, m: str, goal: dict, closest: Optional[dict], fallback: str) -> str:
        """No move beats standing pat: the roster as it is and the closest move."""
        if not closest:
            return fallback
        odds = self.odds_of(m)
        val, lab = _value(goal, closest, self.show_title)
        mv = f"+ {closest['add']}" + (f" {MINUS} {closest['drop']}" if closest.get("drop") else "")
        lead = f"Your roster as it is: title odds {odds}. " if (odds and self.show_title) else "Your roster as it is. "
        return f"{lead}The closest move ({mv}) {('adds ' + val) if not val.startswith(MINUS) else 'changes it ' + val}" \
               f" ({lab}), within the noise."

    def _rows(self, p: dict, m: str, goal: dict, opts: list, step2: Optional[dict], earlier: list, *,
              joins: date, roster: str, moves: dict, budget: int, left: int, claim: dict = None):
        from .. import advice_live as al
        gw = [int(w) for w in goal["weeks"]] if goal["target"] == "wins" else [w["w"] for w in self.weeks]
        for i, d in enumerate(opts, 1):
            if claim:
                adds = al.claim_adds_text(left, int(claim["week"]))
                lead = f"chat claim{DOT}joins {gd.dmd(joins)}{DOT}a week-{budget} add"
            else:
                adds = al.adds_text(left) if left > 0 else "No add left"
                lead = f"1 add{DOT}week {budget}"
            mvd = self.move(m, d, earlier, roster=roster, joins=joins, adds_text=adds, goal_weeks=gw)
            moves[mvd["id"]] = mvd
            why = gd.why_line(self._xs(mvd, gw), noise=bool(d.get("noise")), pts=_engine_pts(d, goal, gw))
            val, lab = _value(goal, d, self.show_title)
            if d.get("near_top") and not d.get("noise"):
                lab += DOT + NEAR_TOP          # AR2 s.4: within the noise of option 1's number
            sn = stash_note(d)                 # AR3: a stash says what it is
            row = {"id": mvd["id"], "rank": str(d.get("rank", i)), "add": _who(d["add"], self.key_of),
                   "lines": _lines(d, self.key_of),
                   "why": lead + (DOT + sn if sn else "") + (DOT + why if why else ""),
                   "value": val, "label": lab, "then": None,
                   "risk": ((d.get("claim_risk") or {}).get("text") or "") if claim else ""}
            if i == 1 and step2 and left > 1:
                adds2 = (al.claim_adds_text(left - 1, int(claim["week"])) if claim else al.adds_text(left - 1))
                m2 = self.move(m, step2, earlier + [_mv(d)], roster=roster, joins=joins, adds_text=adds2,
                               goal_weeks=gw)
                moves[m2["id"]] = m2
                v2, l2 = _value(goal, step2, self.show_title)
                sn2 = stash_note(step2)
                w2 = gd.why_line(self._xs(m2, gw), noise=bool(step2.get("noise")), pts=_engine_pts(step2, goal, gw))
                row["then"] = {"id": m2["id"], "add": _who(step2["add"], self.key_of),
                               "lines": _lines(step2, self.key_of), "value": v2, "label": l2,
                               "why": (sn2 + (DOT + w2 if w2 else "")) if sn2 else w2}
            p["rows"].append(row)


def build(latest: Optional[dict], ctx: dict, order: list, team_of: dict, key_of, keep, *, show_title: bool,
          odds_of: Callable = None) -> dict:
    """v2["market"]["advice"] (the module docstring)."""
    view = {"intro": "", "foot": "", "error": "", "empty": "", "order": list(order), "teams": {},
            "pick_line": PICK_LINE, "team_of": {m: team_of.get(m, m) for m in order}}
    if latest is None:
        view["empty"] = "Advice is being rebuilt; it returns here once it is ready."
        return view
    view["foot"] = updated_short(latest.get("updated_text"))        # HC1 K13
    if latest.get("error"):
        view["error"] = "Advice could not be updated. The last pick is not shown: it may no longer stand."
        return view
    if latest.get("season_over"):
        view["empty"] = latest["season_over"]
        return view
    b = Builder(latest, ctx, order, team_of, key_of, keep, show_title=show_title, odds_of=odds_of)
    for m in order:
        t = b.team(m)
        for mv in t["moves"].values():
            mv.pop("_by", None)
        view["teams"][m] = t
    return view
