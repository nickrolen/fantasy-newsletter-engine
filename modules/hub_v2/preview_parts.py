"""
hub_v2/preview_parts.py -- BX2 (12-02): a night that hasn't happened yet on the
Box score, the day preview (claude/HANDOFF_BX2_DAY_PREVIEW_2026-12-02.md; the
mock Nick approved 12-02). Every value is a string made here; the page
(hub_v2/page_box.py) prints them. Nothing is counted here that has a home
elsewhere:

    the night's lineups   hub_v2/ranges.Source.day -- day_fill, THE daily
                          lineup of Team > Schedule, Matchups > Next week and
                          the Advice grid (lineup_fill.exact_fill on each
                          player's projected FPPG). "Projected" here means
                          that range source: the hi fill (every Q plays) is
                          the lineup shown; a Q's game makes a number a range
                          "lo-hi", as on Team > Schedule. The slots are
                          ranges.fill_slots, the same exact_fill's seating.
    a player's projection his projected FPPG (Availability.info proj_fppg, the
                          number the fill ranks by and Team > Roster's Proj
                          shows), one decimal
    his form and minutes  the Players tab's own strings (v2.players rows:
                          l14_ctx / l14_dir, MIN and MIN delta)
    who's out, Q or D     Availability.grid_status / out (the grid's rules)
    rest risk             absence.b2b_second_nights (the one definition), the
                          rest entries (Availability.rest_of) and IA2's flag
                          (rest_patterns.scan, rest_patterns.flagged)
    tip times             price_lock.tips' source (the NBA schedule's
                          tip_utc), on the league clock
    the swing             the live line's own "swing" (refresh_lines.
                          swing_payload -> simulator_betting.night_swing)

A NIGHT PART {"v", "kind": "preview", "id", "view" (ISO date), "a", "b",
"head", "today", "swing", "cmp", "watch", "lineups" {manager: lineup}, "foot"}.
A FUTURE WEEK'S VIEW {"v", "kind": "preview_week", "id", "view": "week", "a",
"b", "head", "cmp", "note"}.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Callable, Dict, List, Optional

from .ranges import rng, SEATS
from .text import share1, day_text, chance1 # R4: the hub's formats

V = 1
DOT = " · "
NDASH = "–"
DASH = "—"
TIMES = "×"
# the league's slot order as Yahoo shows a lineup (simulator_betting: "PG SG G
# SF PF F C C UTIL UTIL"); a test pins it to lineup_fill.SEATS' slots
SLOT_ORDER = ("PG", "SG", "G", "SF", "PF", "F", "C", "C", "Util", "Util")
SWING_ABSENT = "Shows when the week’s line is priced."


class PreviewError(RuntimeError):
    """A preview input is missing or inconsistent; named."""


def day_label(d: date) -> str:
    return day_text(d)


def clock(dt: datetime) -> str:
    """Home's clock (hub_v2/home.clock): "4:00 PM"."""
    from .home import clock as _c
    return _c(dt)


def _p1(x: float) -> str:
    return f"{x:,.1f}"


def _rng1(lo: float, hi: float) -> str:
    a, b = _p1(lo), _p1(hi)
    return a if a == b else f"{a}{NDASH}{b}"


def possessive(name: str) -> str:
    """"Night Shift\u2019s", "Glass Cannons\u2019"."""
    return name + ("\u2019" if name.endswith("s") else "\u2019s")


def late_tip(cfg: dict) -> time:
    """config hub.preview.late_tip ("HH:MM", the league clock): required."""
    raw = ((cfg or {}).get("preview") or {}).get("late_tip")
    if not isinstance(raw, str):
        raise PreviewError("config hub.preview.late_tip is missing: the day preview's late games need it "
                           "(\"HH:MM\", Pacific)")
    try:
        h, m = (int(x) for x in raw.split(":"))
        return time(h, m)
    except ValueError:
        raise PreviewError(f"config hub.preview.late_tip must be \"HH:MM\", got {raw!r}") from None


# =============================================================================
# the inputs, gathered once per build
# =============================================================================

@dataclass
class Inputs:
    src: object                                # ranges.Source
    today: date
    team_of: Dict[str, str]
    card_of: Callable
    games: Dict[date, List[dict]]              # {day: the schedule's games}
    tz: object                                 # the league clock
    late: time
    prow: Dict[str, dict]                      # {name: the Players tab's row}
    rest_counts: Dict[str, dict]               # rest_patterns.scan players
    rest_cfg: dict                             # config absence_rest_entry.flag
    line: Optional[dict] = None                # the live line (this week's), or None
    mono: Dict[str, str] = field(default_factory=dict)


def gather(src, *, today: date, team_of: dict, card_of: Callable, nba_schedule: dict, tz, hub_cfg: dict,
           players_rows: List[dict], rest_scan: dict, rest_cfg: dict, line: Optional[dict],
           mono: dict) -> Inputs:
    games: Dict[date, List[dict]] = {}
    for g in (nba_schedule or {}).get("games", []):
        games.setdefault(date.fromisoformat(str(g.get("date", ""))[:10]), []).append(g)
    return Inputs(src=src, today=today, team_of=dict(team_of), card_of=card_of, games=games, tz=tz,
                  late=late_tip(hub_cfg), prow={r["name"]: r for r in players_rows or []},
                  rest_counts=dict((rest_scan or {}).get("players") or {}), rest_cfg=dict(rest_cfg or {}),
                  line=line, mono=dict(mono))


def _tip(g: dict, tz) -> Optional[datetime]:
    if g.get("tbd") or not g.get("tip_utc"):
        return None
    t = datetime.strptime(str(g["tip_utc"]), "%Y-%m-%dT%H:%M:%SZ")
    from datetime import timezone
    return t.replace(tzinfo=timezone.utc).astimezone(tz)


def game_of(I: Inputs, team: str, d: date) -> Optional[dict]:
    """His NBA team's game on d: {"text": "vs BOS · 4:00 PM", "tip", "late"}."""
    for g in I.games.get(d, []):
        if team in (g.get("home"), g.get("away")):
            home = g.get("home") == team
            opp = g.get("away") if home else g.get("home")
            tip = _tip(g, I.tz)
            if g.get("tbd"):
                return {"text": "game not scheduled yet", "tip": None, "late": False}
            return {"text": ("vs " if home else "@ ") + str(opp) + (DOT + clock(tip) if tip else ""),
                    "tip": tip, "late": bool(tip and tip.timetz().replace(tzinfo=None) >= I.late)}
    return None


# =============================================================================
# one player's line
# =============================================================================

def _proj(av, n: str) -> float:
    return float(av.info[n].get("proj_fppg", 0.0))


def _form(I: Inputs, n: str) -> dict:
    """The Players tab's L14 against his season ("▲ 3.1"), and its minutes:
    MIN (season) and MIN delta (L14 minus season). L14 minutes are MIN + MIN
    delta, exact to one decimal by minutes_cells' rounding."""
    r = I.prow.get(n) or {}
    ctx = str(r.get("l14_ctx") or "")
    form = ctx.replace(" vs season", " form") if ctx.startswith(("▲", "▼")) else (
        "level" if ctx.startswith("Level") else "")
    mins = ""
    try:
        m, dm = float(r.get("min")), float(str(r.get("mind")).replace("−", "-"))
        mins = f"{m + dm:.1f} min ({'+' if dm > 0 else '' if dm == 0 else chr(0x2212)}{abs(dm):.1f})"
    except (TypeError, ValueError):
        try:
            mins = f"{float(r.get('min')):.1f} min"
        except (TypeError, ValueError):
            mins = ""
    return {"form": form, "dir": str(r.get("l14_dir") or ""), "min": mins}


def rest_risk(I: Inputs, av, n: str, d: date) -> Optional[dict]:
    """A back-to-back second night for a player with a rest pattern: his rest
    entry (IA2) or the data's flag (rest_patterns.flagged). {"kind": "entry"|
    "flag", "text"} or None. A b2b entry's night is out (grid_status
    "rest"); a flag or a 1-in-N entry plays and carries the risk."""
    from .. import absence, rest_patterns as rp
    team = av.info[n]["nba_team"]
    if not av.has_game(n, d) or d not in absence.b2b_second_nights(av.team_dates.get(team, ())):
        return None
    spec = av.rest_of(n)
    if spec:
        if spec.get("kind") == "b2b":
            return {"kind": "entry", "out": True, "text": "rests tonight: the commissioner’s call "
                                                          "(back-to-backs)."}
        return {"kind": "entry", "out": False,
                "text": f"the commissioner’s call: {absence.rest_text(spec)}."}
    c = I.rest_counts.get(n)
    if not c or not I.rest_cfg:
        return None
    counts = rp.Counts(after_played=int(c["after_played"]), sat=int(c["sat"]),
                       recent=[(date.fromisoformat(x), bool(s)) for x, s in c.get("recent") or []])
    if not rp.flagged(counts, I.rest_cfg):
        return None
    return {"kind": "flag", "out": False,
            "text": f"He sat {counts.sat} of his {counts.after_played} second nights this season."}


def d_tag_out(av, n: str, d: date) -> bool:
    """Out on d because of a D: the report's D on the game it covers, or a
    Yahoo D's next game (Availability.out's own D rule)."""
    if av.out_firm(n, d):
        return False
    v = av.verdict(n, d)
    if v is not None:
        return v == "D"
    if av.nba_outs.get(n) == d:
        return False
    tag = av.tag_on(n, d)
    return tag is not None and av.absence.normalised_tag(tag) == "D" and d == av.next_game(n)


def _row(I: Inputs, av, n: str, d: date, slot: str, chips: List[dict]) -> dict:
    g = game_of(I, av.info[n]["nba_team"], d) or {"text": ""}
    f = _form(I, n)
    return {"slot": slot, "name": n, "card": I.card_of(n), "game": g["text"], "proj": _p1(_proj(av, n)),
            "form": f["form"], "dir": f["dir"], "min": f["min"], "chips": chips}


# =============================================================================
# one night
# =============================================================================

def lineup(I: Inputs, m: str, d: date) -> dict:
    """One team's projected lineup that night: the starters by slot (the hi
    fill, every Q plays), the bench with a game (overflow), the total."""
    from .ranges import fill_slots
    av = I.src.av_on(d)
    x = I.src.day(m, d)
    seating = fill_slots(av, list(x.sure) + list(x.maybe))
    if sorted(n for _s, n in seating if n) != sorted(x.started):
        raise PreviewError(f"{m} {d}: the seating's starters differ from the range source's fill")
    by_slot: Dict[str, List[Optional[str]]] = {}
    for s, n in seating:
        by_slot.setdefault(s, []).append(n)
    rows = []
    for s in SLOT_ORDER:
        n = by_slot[s].pop(0)
        if n is None:
            rows.append({"slot": s, "empty": True,
                         "sub": "no one plays tonight" if not x.sitting else "no one who can play it"})
            continue
        chips = []
        if n in x.maybe:
            chips.append({"t": "Q", "k": "q", "full": "Questionable: the lineup counts him in"})
        rr = rest_risk(I, av, n, d)
        if rr and not rr["out"]:
            chips.append({"t": "B2B", "k": "q", "full": "The second night of a back-to-back: a rest risk"})
        rows.append(_row(I, av, n, d, s, chips))
    bench = [_row(I, av, n, d, "BN", [{"t": "Q", "k": "q", "full": "Questionable"}] if n in x.maybe else [])
             for n in sorted(x.sitting, key=lambda n: (-_proj(av, n), n))]
    return {"m": m, "team": I.team_of[m], "rows": rows, "bench": bench, "total": _rng1(*x.pts)}


def cmp_rows(I: Inputs, a: str, b: str, days: List[date]) -> List[dict]:
    """Projected comparison, the range source's numbers (one night, or a
    week): fantasy points, starts, points per start, empty seats, overflow.
    The better side by the stat's direction, on the lineup as shown (the hi
    end); the bars share that end."""
    def nums(m):
        t = I.src.team(m, days)
        pps = [(t.pts[i] / t.starts[i]) if t.starts[i] else None for i in (0, 1)]
        return t, pps
    (ta, pa_), (tb, pb_) = nums(a), nums(b)

    def pps_text(p):
        have = [v for v in p if v is not None]
        return _rng1(min(have), max(have)) if have else DASH
    rows = [("fpts", "Fantasy points", ta.pts, tb.pts, _rng1(*ta.pts), _rng1(*tb.pts), 1, "bx_pv_fpts"),
            ("starts", "Starts", ta.starts, tb.starts, rng(*ta.starts), rng(*tb.starts), 1, "bx_pv_starts"),
            ("pps", "Points per start", (pa_[0] or 0.0, pa_[1] or 0.0), (pb_[0] or 0.0, pb_[1] or 0.0),
             pps_text(pa_), pps_text(pb_), 1, "bx_pv_pps"),
            ("empty", "Empty seats", ta.empty, tb.empty, rng(*ta.empty), rng(*tb.empty), -1, "bx_pv_empty"),
            ("over", "Overflow", ta.idle, tb.idle, rng(*ta.idle), rng(*tb.idle), -1, "bx_pv_over")]
    out = []
    for key, label, va, vb, sa, sb, direction, tip in rows:
        # the lineup as shown: the hi fill (every Q plays) -- for empty seats
        # that is the low end, for everything else the high end
        ea = va[0] if key == "empty" else va[1]
        eb = vb[0] if key == "empty" else vb[1]
        hi = "" if ea == eb else ("a" if (ea > eb) == (direction > 0) else "b")
        tot = float(ea) + float(eb)
        wa = 50.0 if tot <= 0 else 100.0 * float(ea) / tot
        out.append({"key": key, "label": label, "tip": tip, "a": sa, "b": sb, "hi": hi,
                    "wa": f"{wa:.1f}%", "wb": f"{100.0 - wa:.1f}%"})
    return out


def swing(I: Inputs, a: str, d: date) -> dict:
    """The swing card: team a's week win chance after a bad night, now, after
    a good night (the live line's own "swing"), or the absent card."""
    ln = next((x for x in (I.line or {}).get("lines") or [] if a in (x["manager_a"], x["manager_b"])), None)
    sw = (ln or {}).get("swing")
    side = None if ln is None else ("a" if ln["manager_a"] == a else "b")
    v = ((sw or {}).get(side) or {}).get(d.isoformat()) if side else None
    if v is None:
        return {"absent": SWING_ABSENT}
    bad, now, good = v
    flat = bad == now == good
    return {"absent": "", "m": a, "bad": chance1(bad), "now": chance1(now), "good": chance1(good),
            "tag": (sw.get("night_" + side) == d.isoformat()),
            "note": (f"No one on {possessive(a)} team plays this night: it can’t move the week." if flat else
                     f"A good or bad night: {possessive(a)} top or bottom quarter of the night’s "
                     "simulated outcomes.")}


def watch(I: Inputs, a: str, b: str, d: date) -> List[dict]:
    """What to watch: only what applies that night, one line each (a short
    second line where it helps). Kinds: q, d, rest, empty, over, late."""
    from .ranges import fill
    out = []
    late_games, late_players = [], 0
    for m in (a, b):
        av = I.src.av_on(d)
        x = I.src.day(m, d)
        il = av.il.get(m) or {}
        # Q: a projected starter whose game is a range (the grid's maybe)
        for n in x.started:
            if n not in x.maybe:
                continue
            rest = [p for p in list(x.sure) + list(x.maybe) if p != n]
            st, _pts = fill(av, rest)
            ins = [p for p in st if p not in x.started]
            sub = (f"If he sits, {ins[0]} moves in ({_p1(_proj(av, ins[0]))})." if ins else
                   "If he sits, his seat goes empty.")
            out.append({"kind": "q", "tag": "Q", "m": m, "name": n, "card": I.card_of(n),
                        "text": f"({m}) is questionable. He’s projected for {_p1(_proj(av, n))}.",
                        "sub": sub, "link": None})
        # D: counted out by a D (his next game, or the report's D)
        for n in av.rosters.get(m, []):
            if n in il or not av.has_game(n, d) or not d_tag_out(av, n, d):
                continue
            out.append({"kind": "d", "tag": "D", "m": m, "name": n, "card": I.card_of(n),
                        "text": f"({m}) is doubtful: the lineup counts him out.",
                        "sub": f"He’d be projected for {_p1(_proj(av, n))}.", "link": None})
        # rest risk: a back-to-back second night, a rest entry or the data's flag
        for n in av.rosters.get(m, []):
            if n in il:
                continue
            rr = rest_risk(I, av, n, d)
            if rr is None:
                continue
            st = av.grid_status(n, d)
            if rr["out"] and st != "rest":
                continue                                 # something else decides that game
            if not rr["out"] and st not in ("plays", "maybe"):
                continue
            out.append({"kind": "rest", "tag": "Rest risk", "m": m, "name": n, "card": I.card_of(n),
                        "text": (f"({m}) " + rr["text"] if rr["out"] else
                                 f"({m}) plays the second night of a back-to-back."),
                        "sub": "" if rr["out"] else rr["text"], "link": None})
        # empty seats (the lineup as shown: the hi fill's open seats)
        if x.nba and x.empty[0] > 0:
            seats = list(x.open_s[1])
            counts: Dict[str, int] = {}
            for s in seats:
                counts[s] = counts.get(s, 0) + 1
            which = ", ".join(s + (f" {TIMES}{k}" if k > 1 else "") for s, k in counts.items())
            n_txt = rng(*x.empty)
            out.append({"kind": "empty", "tag": "Empty", "m": m, "name": m, "card": None,
                        "text": f"has {n_txt} empty seat{'' if n_txt == '1' else 's'}: {which}.",
                        "sub": "", "link": {"href": f"#/market/advice/{m}", "text": "Free agents who play: "
                                                                                   "Market › Advice"}})
        # overflow: a projected bench player with a game
        for n in sorted(x.sitting, key=lambda n: (-_proj(av, n), n)):
            out.append({"kind": "over", "tag": "Overflow", "m": m, "name": n, "card": I.card_of(n),
                        "text": f"({m}) sits on the bench with a game, projected {_p1(_proj(av, n))}.",
                        "sub": "", "link": None})
        # late games: the two teams' players in games at or after the config time
        for n in list(x.sure) + list(x.maybe):
            g = game_of(I, av.info[n]["nba_team"], d)
            if g and g["late"]:
                late_players += 1
    games = sorted((g for g in I.games.get(d, []) if (t := _tip(g, I.tz)) and
                    t.timetz().replace(tzinfo=None) >= I.late), key=lambda g: (str(g["tip_utc"]), g["away"]))
    if games and late_players:
        late_games = [f"{g['away']} @ {g['home']} {clock(_tip(g, I.tz))}" for g in games]
        k = len(games)
        out.append({"kind": "late", "tag": "Late", "m": None, "name": "", "card": None,
                    "text": (f"{'One game tips' if k == 1 else f'{k} games tip'} at {clock(datetime.combine(d, I.late))} "
                             f"or later ({', '.join(late_games)}): {late_players} player{'' if late_players == 1 else 's'} "
                             "from these two teams."),
                    "sub": "", "link": None})
    return out


def head(I: Inputs, d: date) -> str:
    """"Thu Dec 3 · 9 NBA games · first tip 4:00 PM"."""
    n = I.src.nba(d)
    tips = [t for t in (_tip(g, I.tz) for g in I.games.get(d, [])) if t]
    if not n:
        return day_label(d) + DOT + "no NBA games"
    return (day_label(d) + DOT + f"{n} NBA game{'' if n == 1 else 's'}"
            + (DOT + "first tip " + clock(min(tips)) if tips else ""))


def night(I: Inputs, mid: str, a: str, b: str, d: date, *, priced: bool) -> dict:
    """One night's preview part. priced: this week (the live line's swing
    applies); a later week shows the absent card."""
    return {"v": V, "kind": "preview", "id": f"{mid}:{d.isoformat()}", "view": d.isoformat(), "a": a, "b": b,
            "head": head(I, d), "today": d == I.today,
            "swing": swing(I, a, d) if priced else {"absent": SWING_ABSENT},
            "cmp": cmp_rows(I, a, b, [d]), "watch": watch(I, a, b, d),
            "lineups": {m: lineup(I, m, d) for m in (a, b)},
            "foot": "Form: his last 14 days against his season, per game. Minutes: his last 14 days."}


def week_view(I: Inputs, mid: str, a: str, b: str, days: List[date], label: str) -> dict:
    """A future week's Week view: the projected comparison over the week."""
    return {"v": V, "kind": "preview_week", "id": f"{mid}:week", "view": "week", "a": a, "b": b,
            "head": label, "cmp": cmp_rows(I, a, b, days),
            "note": ("As if everyone plays, with IL slots as they are now; the early look counts missed games and "
                     "IL returns. Tap a day for its lineups.")}


def attach(mp: dict, previews: Dict[str, dict], today: str) -> dict:
    """Put a week's night previews into its matchup parts (box_parts.matchup_
    parts' frame): each previewed day's chip turns tappable and dashed
    ("fut"), today's carries the dot ("now"); its view is the preview."""
    for c in mp["chips"]:
        k = c["key"]
        if k in previews and not c["on"] and not c.get("off"):
            c["fut"] = True
            c["now"] = k == today
            c["aria"] = day_label(date.fromisoformat(k)) + DOT + "projected"
            mp["views"][k] = previews[k]
    return mp


def _no_games(I: Inputs, d: date) -> bool:
    """No NBA game on d, by the same count the Advice grid grays a day with
    (ranges.Source.nba: the schedule's team dates, stand-ins included). A
    count that can't be read is False (the chip as before)."""
    try:
        return I.src.nba(d) == 0
    except Exception:                           # noqa: BLE001 -- soft
        return False


def future_parts(I: Inputs, mid: str, a: str, b: str, days: List[date], label: str) -> dict:
    """A future week's matchup: the frame's chips (every day projected) and
    its views (the week, and each night)."""
    chips = [{"key": "week", "label": "Week", "sub": "", "on": True}]
    views = {"week": week_view(I, mid, a, b, days, label)}
    for d in days:
        iso = d.isoformat()
        if _no_games(I, d):                     # Nick 12-12: no NBA game, no night to open
            chips.append({"key": iso, "label": f"{d:%a}", "sub": str(d.day), "on": False, "off": True,
                          "aria": day_label(d) + DOT + "no NBA games"})
            continue
        chips.append({"key": iso, "label": f"{d:%a}", "sub": str(d.day), "on": False, "fut": True,
                      "now": d == I.today, "aria": day_label(d) + DOT + "projected"})
        views[iso] = night(I, mid, a, b, d, priced=False)
    return {"id": mid, "a": a, "b": b, "final": False, "future": True, "chips": chips, "views": views}


def add_to_box(box: dict, I: Inputs, week: int, upcoming: List[tuple]) -> int:
    """THE ASSEMBLY (data.preview_soft calls it; the synthetic fixture too):
    this week's matchups (box["views"] ids "w<week>-<i>") get a preview for
    each day not banked yet from today; each upcoming week (week, title,
    [(a, b)] in the schedule's order) gets a matchup "w<w>-<i>" of
    future_parts, box["future"] and a picker entry ("upcoming", newest first,
    above this week). Returns the nights previewed."""
    views = box["views"]
    wk = I.src.wk_dates
    nights = 0
    for mid, mp in list(views.items()):
        if not mid.startswith(f"w{week}-") or mp.get("future"):
            continue
        banked = {c["key"] for c in mp["chips"] if c["key"] != "week" and (c["on"] or c.get("off"))}
        prev = {d.isoformat(): night(I, mid, mp["a"], mp["b"], d, priced=True)
                for d in wk[week] if d >= I.today and d.isoformat() not in banked}
        attach(mp, prev, I.today.isoformat())
        nights += len(prev)
    future, entries = {}, []
    for w, title, pairs in upcoming:
        future[str(w)] = {"title": title, "matchups": []}
        for i, (a, b) in enumerate(pairs):
            mid = f"w{w}-{i}"
            views[mid] = future_parts(I, mid, a, b, list(wk[w]), title)
            future[str(w)]["matchups"].append({"id": mid, "a": a, "b": b})
            nights += len(wk[w])
        entries.append({"week": str(w), "label": title, "state": "upcoming"})
    box["future"] = future
    box["weeks"] = list(reversed(entries)) + [x for x in box["weeks"] if x.get("state") != "upcoming"]
    return nights
