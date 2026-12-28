"""
hub_v2/home.py -- ENGINE SIDE of Home's two 5e cards (claude/HANDOFF_5E_PHONE_
REVIEW_2_2026-11-22.md s.1.2-1.3; Nick's answers on the mocks, 11-22 9:17 AM).
Every string is made here; the page prints them. NO NEW FETCH: everything
comes from the run's own inputs (the league log for last night, the grid's
Day for tonight, the matchup charts' Win % series, the move ledger's view,
the IL slots and tags, the stored tip times).

LAST NIGHT . TONIGHT ("nightly")
- Last night is the previous NBA day on the league clock (Pacific).
  * LN1 (Nick, 12-02: "the top, say 5, games of the previous night, regardless
    of fantasy team, by total FP scored"; free agents and bench games
    included; the whole NBA): the night's TOP_SHOWN best games in the NBA by
    fantasy points, from the run's NBA-wide list (modules/nba_top_night, ctx
    "nba_top": its file, or {"error"}, or None), by points then name. Each:
    his fantasy team that night, or "Free agent" (a grey mark), and his NBA
    team; "Top" on the night's best (a tie at the top marks each); "Bench" on
    a rostered player's game that didn't count (his slot that night was BN,
    IL or IL+). Rostered or not, and his slot, come from the league log's
    rows for that day (data.lineups), matched by name through PlayerIndex
    (nba_top_night.check_log: each rostered player's points must equal the
    log's to the cent).
  * THE FALLBACK: no NBA-wide list for last night (none yet, a failed fetch,
    a bad file, a log mismatch): the same top games among the players the
    run already tracks -- every rostered player's game in the league log
    (bench included) and the free agents the hub names (ctx "actuals",
    player_actuals' cache) -- and the sub-line adds "Free agents not yet in".
    The reason rides in last.fallback for the run row (data.soft_notes).
  * The swings: one line per matchup, this week's win chance from the run
    before last night's first tip to the latest run, on the Win % chart's own
    points (hub_charts.winprob_points): "Jordan v Tyler: Jordan 41% -> 58%",
    the side whose chance rose named first. On a week's FIRST day last night
    was last week's last day: each of last week's matchups the same way, to
    its final ("Jordan v Tyler: Jordan 41% -> won by 22").
- Tonight is today on the league clock: per team, the starters with a game
  (hub_v2.ranges' Day for today, the games grid's own): "5 of 10", or
  "4 + 1 Q of 10" when a Q's game decides it; the day word (light: 4 or
  fewer of his players with a game; overflow: more than 10; nothing else);
  his players out tonight on the NBA's report. Empty slots are never shown
  (they are 10 minus the number). A day with no NBA games says so. After the
  night's last tip the card keeps tonight until the next run (Nick, 11-22).

MOVES WINDOW ("window")
- The window Monday before its close: "Window open: closes today at 7:25 PM Pacific"
  (price_lock.window_close, the stored tip times). Otherwise the next window,
  the first day of the next fantasy week ("Next window: Mon Nov 30 . in 6
  days"): windows follow fantasy weeks, so a 14-day week has one.
- Adds left this fantasy week per team, of the budget (the hub's own count:
  transaction_rulings.add_budget_week and the ledger, hub_state's `adds`).
- Pending chat moves from the ledger (move_ledger.hub_view): claims (who
  claimed whom, joining which Monday, whose adds) and drops (free for the
  coming week). A claim the ledger carried to a later window because its team
  was blocked at its own says "(carried)" beside its Monday (HL1).
- A team whose moves are blocked: an IL slot held by a player whose tag no
  longer makes him IL-eligible (move_ledger.tag_il_eligible, the rule's one
  definition), named. Once he has posted what he'll do about that player, the
  flag says the plan instead (il_plan, Nick 12-26).

FLAGS ("flags", HF1, Nick 12-03): the flags the nightly raised as GitHub
issues that are still unanswered (modules/open_flags.hub_view: the run's
returns block, filtered against INJURY_OVERRIDES as it stands), for the line
at the top of Home that only the commissioner's "I'm..." shows.
ID2 (Nick 12-11): every open flag is also a card in his GM (modules/flag_cards);
"in_gm" says the cards are on (injury_drafts mode and flag_cards both "on"), so
each row can link to his GM beside its Copy buttons (nothing removed). A flag
he kept as is in his GM is left out (open_flags.hub_view with ctx "flag_acks",
the drafts record's acknowledgements, when the build passes them; else the
run's own "kept" marks).

No rule numbers in any string (Nick, 11-22). Both cards build SOFTLY
(data.home_soft): a failure leaves {"error"} and the card says "Couldn't
update".
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

from .text import day_text, chance1, num1, printed1 # R4, DEC1: the hub's formats

DOT = " \u00b7 "
ARROW = " \u2192 "
SEATS = 10
BENCH_SLOTS = ("BN", "IL", "IL+")
TOP_SHOWN = 5                     # LN1: the night's top 5 games
FA_NOTE = "Free agents not yet in"


class HomeError(RuntimeError):
    """A Home card's input is missing or inconsistent; named."""


def clock(dt: datetime) -> str:
    h = dt.strftime("%I").lstrip("0") or "12"
    return f"{h}:{dt.strftime('%M')} {dt.strftime('%p')}"


def _pts(x: float) -> str:
    """A game's points on Home's card: DEC1's one decimal (text.num1)."""
    return num1(x)


def _last(name: str) -> str:
    return name.split(" ", 1)[1] if " " in name else name


# =============================================================================
# the swings
# =============================================================================

def swing(a: str, b: str, pts: list, cutoff: datetime) -> Optional[dict]:
    """One matchup's line: from the last point before `cutoff` (the first
    point when none is) to the last point. pts: [(datetime, pa, pb)]."""
    if not pts:
        return None
    pts = sorted(pts, key=lambda p: p[0])
    before = [p for p in pts if p[0] < cutoff]
    s, e = (before[-1] if before else pts[0]), pts[-1]
    da = float(e[1]) - float(s[1])
    who, w0, w1 = (a, s[1], e[1]) if da >= 0 else (b, s[2], e[2])
    other = b if who == a else a
    return {"who": who, "other": other, "from": chance1(w0), "to": chance1(w1), "delta": abs(da),
            "text": f"{who} v {other}: {who} {chance1(w0)}{ARROW}{chance1(w1)}"}


def final_swing(a: str, b: str, pts: list, cutoff: datetime, fa: float, fb: float) -> dict:
    """Last week's matchup to its final, from the run before its last day's
    first tip: "Jordan v Tyler: Jordan 41% -> won by 22"."""
    pts = sorted(pts, key=lambda p: p[0])
    before = [p for p in pts if p[0] < cutoff] or pts[:1]
    s = before[-1] if before else None
    if printed1(fa) == printed1(fb):                 # DEC1: tied as printed
        w0 = chance1(s[1]) if s else "\u2014"
        return {"who": a, "other": b, "text": f"{a} v {b}: tied ({a} was {w0})", "delta": 0.0}
    who, other = (a, b) if fa > fb else (b, a)
    w0 = (chance1(s[1] if who == a else s[2])) if s else "\u2014"
    return {"who": who, "other": other, "delta": 100.0 - float((s[1] if who == a else s[2]) if s else 0.0),
            "text": f"{who} v {other}: {who} {w0}{ARROW}won by {num1(abs(printed1(fa) - printed1(fb)))}"}


# =============================================================================
# Last night . Tonight
# =============================================================================

def nightly(ctx: dict) -> dict:
    """The card's model (the module docstring). ctx: "now", "today", "week",
    "wk_dates", "nba_schedule", "lineups" (the league log's DataFrame),
    "managers" (the page's team order), "src" (hub_v2.ranges.Source),
    "swing_raw" ({"this": [{"a","b","pts"}], "last": [{"a","b","pts","fa",
    "fb","id"}] or None}), "card_of" (name -> card key or None); LN1:
    "nba_top" (nba_top_night.read: the NBA-wide list, {"error"} or None),
    "actuals" (player_actuals' cache) and "player_info" (name -> {"nba_team"}),
    each optional (missing: the fallback, from the league log alone)."""
    from .. import price_lock
    today, week = ctx["today"], int(ctx["week"])
    wk = {int(w): list(v) for w, v in ctx["wk_dates"].items()}
    sched = ctx["nba_schedule"]
    managers = list(ctx["managers"])
    card_of = ctx["card_of"]
    y = today - timedelta(days=1)
    first_day = week in wk and today == wk[week][0]
    out = {"run": clock(ctx["now"]), "last": {}, "tonight": {}}

    # --- last night (LN1): the night's top games in the NBA
    src = ctx["src"]
    n_games = _games_on(y, sched)
    best, why = last_night(ctx, y, card_of)
    if n_games == 0:
        empty, why = f"No NBA games last night ({day_text(y)}).", ""
    elif not best:
        empty = f"Last night's games ({day_text(y)}) aren't in the league log yet."
    else:
        empty = ""
    sub = (f"{day_text(y)}{DOT}{n_games} NBA game" + ("" if n_games == 1 else "s")) if n_games else day_text(y)
    if why and best:
        sub += f"{DOT}{FA_NOTE}"
    out["last"] = {"day": day_text(y), "games": n_games, "sub": sub,
                   "best": [{k: v for k, v in x.items() if k != "fp"} for x in best], "empty": empty,
                   "fallback": why if best else ""}

    # --- the swings, one line per matchup
    raw = ctx["swing_raw"] or {}
    tip = _first_tip(y, sched)
    cutoff = tip or datetime.combine(y, datetime.min.time(), tzinfo=ctx["now"].tzinfo)
    lines, swing_head = [], ""
    if first_day and raw.get("last"):
        swing_head = f"Week {week - 1}'s finals"
        for x in raw["last"]:
            s = final_swing(x["a"], x["b"], _pts_of(x["pts"]), cutoff, x["fa"], x["fb"])
            lines.append(dict(s, href=f"#/matchups/{x['id']}"))
        out["swing_note"] = ""                        # HC1 H1: the nightly InfoTip says it
    elif not first_day and n_games:
        swing_head = "Win chance, last night"
        for x in raw.get("this") or []:
            s = swing(x["a"], x["b"], _pts_of(x["pts"]), cutoff)
            if s is not None:
                lines.append(dict(s, href="#/matchups"))
        out["swing_note"] = ""                        # HC1 H1: the nightly InfoTip says it
    else:
        out["swing_note"] = ""
    lines.sort(key=lambda s: (-s["delta"], s["text"]))
    out["swings"] = [{k: v for k, v in s.items() if k in ("text", "href", "who", "other")} for s in lines]
    out["swing_head"] = swing_head

    # --- tonight
    n_tonight = _games_on(today, sched)
    t = {"day": day_text(today), "games": n_tonight, "rows": [], "empty": ""}
    if n_tonight == 0:
        nxt = next((today + timedelta(days=k) for k in range(1, 15) if _games_on(today + timedelta(days=k), sched)),
                   None)
        t["empty"] = "No NBA games tonight." + (f" Next games: {day_text(nxt)}." if nxt else "")
        t["sub"] = day_text(today)
    else:
        ft = _first_tip(today, sched)
        t["sub"] = (f"{day_text(today)}{DOT}{n_tonight} NBA game{'' if n_tonight == 1 else 's'}"
                    + (f"{DOT}first tip {clock(ft)}" if ft else ""))
        for m in managers:
            d = src.day(m, today)
            lo, hi = d.starts
            big = str(lo) if lo == hi else f"{lo} + {hi - lo} Q"
            word = "Light day" if d.kind == "light" else "Overflow day" if d.kind == "over" else ""
            t["rows"].append({"m": m, "big": big, "of": f"of {SEATS}", "word": word,
                              "word_kind": d.kind if word else "",
                              "out": [{"name": n, "last": _last(n), "card": card_of(n)} for n in d.nba_out],
                              "starts": [lo, hi]})
    out["tonight"] = t
    out["note"] = ("Last night: the night's 5 best games in the NBA by fantasy points, free agents included. "
                   "Bench: on a team's bench, so it didn't count. Tonight: starters with a game, of the 10 lineup spots (\u201c4 + 1 Q\u201d: a "
                   "fifth if his Q plays). Light day: 4 or fewer of a team's players have a game; overflow: "
                   "more than 10. \u2020 out tonight on the NBA's injury report.")
    return out


def last_night(ctx: dict, y: date, card_of) -> tuple:
    """([row], fallback reason or ""): the night's TOP_SHOWN games (the
    module docstring). A row: {"m" (manager, None for a free agent), "name",
    "card", "nba", "fp", "fp_text", "top", "bench", "fa"}. No league-log rows
    for the night: ([], "")."""
    from .. import nba_top_night as NT
    rows = NT.day_rows(ctx["lineups"], y)
    if len(rows) == 0:
        return [], ""
    actuals = ctx.get("actuals")
    top = ctx.get("nba_top")
    why = ""
    if top is None:
        why = "no NBA-wide list for last night yet"
    elif "error" in top:
        why = f"the NBA-wide list didn't read: {top['error']}"
    elif top.get("day") != y.isoformat():
        why = f"the NBA-wide list is for {top.get('day')}, not {y.isoformat()}"
    cands = []
    if not why:
        try:
            m = NT.check_log(top["top"], rows, y, actuals)
        except NT.NbaTopError as e:
            why = str(e).splitlines()[0][:300]
        else:
            for r in top["top"]:
                lr = m.get(int(r["pid"]))
                if lr is not None:
                    cands.append(_row(lr, str(lr["player_name"]), r["name"], float(r["points"]),
                                      str(lr.get("nba_team") or "") or r["nba"]))
                else:
                    cands.append(_row(None, r["name"], None, float(r["points"]), r["nba"]))
    if why:
        cands = _tracked(ctx, rows, y, actuals)
    cands.sort(key=lambda x: (-x["fp"], x["name"]))
    best = cands[:TOP_SHOWN]
    top_fp = best[0]["fp"] if best else None
    for x in best:
        names = x.pop("_names")
        x["card"] = next((k for k in (card_of(n) for n in names if n) if k), None)
        x["top"] = x["fp"] == top_fp
        x["fp_text"] = _pts(x["fp"])
    return best, why


def _row(lr, name: str, alt, fp: float, nba: str) -> dict:
    """One candidate: lr is his league-log row that night (None: a free agent)."""
    slot = str(lr.get("slot") or "").upper() if lr is not None else ""
    return {"m": str(lr["manager"]) if lr is not None else None, "name": name, "nba": nba, "fp": fp,
            "bench": lr is not None and slot in BENCH_SLOTS, "fa": lr is None, "_names": (name, alt)}


def _tracked(ctx: dict, rows, y: date, actuals) -> list:
    """The fallback's candidates: every league-log game that night with points
    (bench included), and every other player the actuals cache tracks who
    played that night (a free agent; his NBA team from the player info)."""
    from .. import nba_top_night as NT
    out = []
    for n in list(rows):
        lr = rows[n]
        fp = NT._fp(lr)
        if fp is not None:
            out.append(_row(lr, str(lr["player_name"]), None, fp, str(lr.get("nba_team") or "")))
    info = ctx.get("player_info") or {}
    iso = y.isoformat()
    for rec in ((actuals or {}).get("players") or {}).values():
        v = (rec.get("days") or {}).get(iso)
        name = str(rec.get("name") or "")
        if not v or int(v[1]) != 1 or not name or rows.canonical(name) is not None:
            continue
        try:
            nba = str((info.get(name) or {}).get("nba_team") or "")
        except Exception:                        # noqa: BLE001 -- a name the info can't read: no team shown
            nba = ""
        out.append(_row(None, name, None, float(v[0]), nba))
    return out


def _games_on(d: date, sched) -> int:
    """NBA games on the league day d, from the stored schedule."""
    iso = d.isoformat()
    return sum(1 for g in (sched or {}).get("games", []) if str(g.get("date", ""))[:10] == iso)


def _first_tip(d: date, sched) -> Optional[datetime]:
    """The day's first tip, or None (no games, or a game without its time yet)."""
    from .. import price_lock
    try:
        return price_lock.first_tip(d, sched)
    except price_lock.TipTimeMissing:
        return None


def _pts_of(raw: list) -> list:
    return [(datetime.fromisoformat(t), float(a), float(b)) for t, a, b in raw]


# =============================================================================
# Moves window
# =============================================================================

def flags(ctx: dict) -> dict:
    """HF1: the open flags (modules/open_flags.hub_view) and who sees them
    (the commissioner: the issues and the entries are his)."""
    from .. import open_flags
    from ..data_loader import COMMISSIONER
    if not COMMISSIONER:
        raise HomeError("config/league_config.json names no commissioner: nobody to show the flags to")
    from .. import injury_drafts
    try:
        c = injury_drafts.config()
        in_gm = c["mode"] == "on" and c["flag_cards"] == "on"
    except injury_drafts.InjuryDraftsConfigError:
        in_gm = False                                # no cards: the Copy buttons alone, as HF1
    return dict(open_flags.hub_view(ctx.get("returns"), ctx.get("overrides_raw") or {}, ctx["today"],
                                    acks=ctx.get("flag_acks")),
                viewer=str(COMMISSIONER), in_gm=in_gm)


def carried_entries(base) -> set:
    """HL1: the ids of the ledger's entries carried to a later window (the
    ledger's own carry rows: move_ledger.carried). No folder: none."""
    if base is None:
        return set()
    from .. import move_ledger as ml
    return {e["id"] for e in ml.entries(ml.read_rows(base), ml.read_states(base)) if e["carries"]}


def il_plan(lv: dict, m: str, n: str, eligible) -> Optional[dict]:
    """The flag on m's healthy IL player n once m has posted what he'll do about him (Nick, 12-26: it kept
    saying "can only drop a player" after Benton posted the swap): {"text", "planned"}, from the pending
    entries' chips (move_ledger.hub_view). None: no pending entry moves n. planned False (the flag stays
    red): the player going into the slot has no IL tag now, so the text says the plan broke and that he needs a new one."""
    from ..data_loader import PlayerIndex
    chips = (lv.get("chips") or {}).get(m) or {}
    mine = [c for c in PlayerIndex(chips).get(n) or [] if c["kind"] in ("new", "out")]
    if not mine:
        return None
    going = [p for p, cs in chips.items() if any(c["kind"] == "il" for c in cs)]
    when = mine[0]["text"]                                  # "active from Mon 12-28", "leaves Mon 12-28", "traded to ..."
    text = f"{m} has a plan for {n}, who is healthy and in an IL slot: {when}"
    if mine[0]["kind"] == "new" and going:
        text += f", with {' and '.join(going)} going to IL"
    text += "."
    bad = [p for p in going if not eligible(p)] if mine[0]["kind"] == "new" else []
    if bad:                                                 # Nick, 12-27: say the plan broke, and what happens
        one, who = len(bad) == 1, " and ".join(bad)
        day = when.rsplit("from ", 1)[-1]
        waits = [j["player"] for j in (lv.get("joins") or {}).get(m) or [] if "(claimed " in j["text"]]
        text = (f"{m}{chr(8217)}s plan for {n} no longer works: {who} {'has' if one else 'have'} no O, OFS, Q or D tag, so "
                f"{'he' if one else 'they'} can{chr(8217)}t go to IL. Unless that changes by {day}, {m} needs a new plan"
                + (f", or his claims for {' and '.join(waits)} wait for the next window." if len(waits) > 1 else
                   f", or his claim for {waits[0]} waits for the next window." if waits else "."))
    return {"text": text, "planned": not bad}


def window(ctx: dict) -> dict:
    """The card's model (the module docstring). ctx: "now", "today", "week",
    "wk_dates", "nba_schedule", "managers", "team_of", "budget", "adds_left",
    "ledger" (move_ledger.hub_view), "il_slots", "tags", "card_of", and "base"
    (the league folder, for the claims carried to a later window)."""
    from .. import price_lock
    from ..data_loader import PlayerIndex
    from ..move_ledger import il_eligible_tags, tag_il_eligible
    now, today, week = ctx["now"], ctx["today"], int(ctx["week"])
    wk = {int(w): list(v) for w, v in ctx["wk_dates"].items()}
    sched = ctx["nba_schedule"]
    budget = int(ctx["budget"])
    card_of = ctx["card_of"]

    def week_of(d: date) -> Optional[int]:
        return next((w for w, ds in wk.items() if ds[0] <= d <= ds[-1]), None)

    def length_note(w: int, here: bool = False) -> str:
        ds = wk[w]
        if len(ds) <= 7:
            return ""
        # HC1 H7: the five-minute rule is the window InfoTip's
        return (f"Week {w} is {len(ds)} days: " + ("this is its only window" if here else "one window")
                + f", and its {budget} adds cover all {len(ds)}.")
    out = {"open": False, "head": "", "sub": ""}
    close = None
    if week in wk and today == wk[week][0]:
        try:
            close = price_lock.window_close(today, sched)
        except (price_lock.NoGames, price_lock.TipTimeMissing):
            close = None
    if close is not None and now < close:
        out.update(open=True, head=f"Window open: closes today at {clock(close)} Pacific",
                   sub=length_note(week, here=True))
    elif (week + 1) not in wk:
        out.update(head="No window is left this season.")
    else:
        d0 = wk[week + 1][0]
        n = (d0 - today).days
        out["head"] = f"Next window: {day_text(d0)}{DOT}" + ("tomorrow" if n == 1 else f"in {n} days")
        if len(wk[week + 1]) > 7:
            out["sub"] = length_note(week + 1)
        elif len(wk[week]) > 7 and today < wk[week][0] + timedelta(days=7):
            out["sub"] = (f"Week {week} is one {len(wk[week])}-day week, so "
                          f"{day_text(wk[week][0] + timedelta(days=7))} is not a window.")
    # adds left this fantasy week
    out["adds_week"] = week
    out["adds"] = [{"m": m, "left": str(int(ctx["adds_left"][m])), "zero": int(ctx["adds_left"][m]) <= 0}
                   for m in ctx["managers"]]
    out["adds_of"] = f"of {budget}"
    # pending chat moves
    lv = ctx["ledger"]
    moves = []
    carried = carried_entries(ctx.get("base")) if lv.get("live_claims") else set()
    for c in lv.get("live_claims") or []:
        wd = date.fromisoformat(c["window"])
        moves.append({"m": c["manager"], "kind": "claim", "player": c["player"], "card": card_of(c["player"]),
                      "text": f"{c['manager']} claimed {c['player']}",
                      "sub": f"joins {day_text(wd)}{' (carried)' if c.get('entry') in carried else ''}{DOT}used one of Week {int(c['claim_week'])}'s adds"})
    for n, info in sorted((lv.get("dropped") or {}).items(), key=lambda kv: (kv[1]["window"], kv[0])):
        wd = date.fromisoformat(info["window"])
        w = week_of(wd)
        moves.append({"m": info["manager"], "kind": "drop", "player": n, "card": card_of(n),
                      "text": f"{info['manager']} dropped {n}",
                      "sub": (f"free for Week {w} now: anyone may claim him" if w else
                              f"free from {day_text(wd)}")})
    out["moves"] = moves
    out["moves_sub"] = "they apply in the next window" if moves else ""
    # blocked: an IL slot held by a player whose tag no longer allows it
    elig = il_eligible_tags()
    blocked, tags_of = [], PlayerIndex(ctx["tags"])
    for m in ctx["managers"]:
        for n in ctx["il_slots"].get(m) or []:
            if not tag_il_eligible(ctx["tags"].get(n), elig):
                blocked.append({"m": m, "player": n, "card": card_of(n),
                                "text": (f"{m} can only drop a player: {n} is in an IL slot "
                                         "without an O, OFS, Q or D tag. Other moves open once he leaves it.")})   # E18
                plan = il_plan(lv, m, n, lambda x: tag_il_eligible(tags_of.get(x), elig))
                if plan:
                    blocked[-1].update(plan)
    out["blocked"] = blocked
    out["note"] = ("Moves happen once a fantasy week, on its Monday, until five minutes before the last game "
                   "starts. A claim in the group chat uses the week it's posted in and joins the next Monday; "
                   "a drop frees the player for the coming week at once.")
    return out
