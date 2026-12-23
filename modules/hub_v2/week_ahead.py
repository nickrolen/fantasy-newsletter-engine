"""
hub_v2/week_ahead.py -- HD1: ENGINE SIDE of Matchups > a matchup > Summary's
first card, "The week ahead" (claude/HANDOFF_HD1_HOME_AND_MATCHUPS_2026-12-21.md
s.3; the design: claude/DESIGN_DECISIONS_2026-12-21.md s.3 and its addendum).
Every string is made here; the page prints them. No new model:

  starts, games, overflow   hub_v2.ranges.Source.team over the week's days from
      today: the numbers Team > Schedule prints for this week (its Startable,
      Total games and Idle tiles) and the night chart's starts add up to.
      starts + overflow = games.
  projected points left     the header's "proj" minus the score, both AS
      PRINTED (the week's line, locked while games are on as the page is).
  projected per start       that, divided by starts left. A Q's next game makes
      starts a range ("40-41"): divided by the range's middle.
  was                       what this card showed at Monday's close: its record
      (write_monday, below). No record, no "was": never rebuilt from a later
      roster.
  what could swing it       swing_chips(); players to watch: watch().

    attach(payload, ctx)    v2.matchups[i]["ahead"] for each of this week's
                            matchups: the model below, or None (every night is
                            banked); soft: a failure leaves "ahead" None and
                            says why in v2["ahead_error"].
    write_monday(...)       the record: once a week, by the first hub built
                            after the Monday window closes, that same day.

The model: {"title", "sub", "heads" [a, b], "rows" [{"k", "label", "a", "b",
"was_a", "was_b", "best" ("a" | "b" | "")}], "chips" [...], "more" ("+2 more"
or ""), "watch" {"a": [...], "b": [...]}}.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional

from .text import num1, printed1

DOT = " \u00b7 "
CHIP_CAP = 6                      # "What could swing it": the most chips (Nick's default to confirm)
WATCH_N = 3                       # players to watch, a side
COUNTS = ("starts", "games", "over")
LABELS = {"starts": "Starts left", "games": "Games left", "over": "Overflow",
          "per": "Projected per start", "left": "Projected points left"}
FEWER = ("over",)                 # fewer is better; more is, for every other row
RECORD = Path("output") / "week_ahead_monday.json"
RECORD_SCHEMA = 1


class AheadError(RuntimeError):
    """The card's inputs are missing or don't agree with the page; named."""


def _val(text) -> float:
    """A printed number's value: "1,512.7" -> 1512.7."""
    return float(str(text).replace(",", "").replace("\u2212", "-"))


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _short(name: str) -> str:
    return name.split(" ", 1)[1] if " " in name else name


def shorts(names) -> dict:
    """{name: its short form}: the last name, or the whole name when two of them share it."""
    seen = {}
    for n in names:
        seen.setdefault(_short(n), []).append(n)
    return {n: (_short(n) if len(seen[_short(n)]) == 1 else n) for n in names}


# =============================================================================
# the table
# =============================================================================

def numbers(src, m: str, days: List[date], now_text: str, proj_text: str) -> dict:
    """One team's rows: {"text": {row: str}, "val": {row: float or None}}."""
    t = src.team(m, days)
    tx = t.texts()
    left = printed1(_val(proj_text) - _val(now_text))
    mid = sum(t.starts) / 2.0
    per = printed1(left / mid) if mid else None
    return {"text": {"starts": tx["starts"], "games": tx["games"], "over": tx["idle"],
                     "per": "\u2014" if per is None else num1(per), "left": num1(left)},
            "val": {"starts": mid, "games": sum(t.games) / 2.0, "over": sum(t.idle) / 2.0, "per": per, "left": left}}


def better(k: str, a: dict, b: dict) -> str:
    """"a", "b" or "" (equal as printed, a range around the other's number, or nothing to compare)."""
    x, y = a["val"][k], b["val"][k]
    if a["text"][k] == b["text"][k] or x is None or y is None or x == y:
        return ""
    return "a" if (x < y) == (k in FEWER) else "b"


def night_sum(nights: list, side: str) -> tuple:
    """(lo, hi) of the night chart's starts left, added up: what "Starts left" must equal."""
    lo = hi = 0
    for n in nights:
        t = str(n.get("s" + side) or "") if n["k"] == "p" else ""
        if t:
            p = t.split("\u2013")
            lo, hi = lo + int(p[0]), hi + int(p[-1])
    return lo, hi


# =============================================================================
# what could swing it
# =============================================================================

def _status(av, n: str, first: date) -> str:
    """"O", "Q", "D" or "" for his next game: the report's verdict on it, then the commissioner's "plays", then
    Yahoo's tag (the absence model's own order). Available on the report: "" (his tag is answered)."""
    v = av.verdict(n, first)
    if v is not None:
        return "" if v == "plays" else v
    if av.nba_outs.get(n) == first:
        return "O"
    tag = av.tag_on(n, first)
    t = av.absence.normalised_tag(tag) if tag is not None else ""
    return t if t in ("O", "Q", "D") else ""


def _limits(overrides: dict):
    from ..data_loader import PlayerIndex
    return PlayerIndex({str(e["player_name"]): e for e in (overrides or {}).get("minutes") or []})


def swing_chips(av, managers, days: List[date], unconfirmed=()) -> list:
    """Every player on either roster whose status could change the week, the most projected points at stake first:
    [{"m", "name", "tag" ("O" / "Q" / "D" / "O?" or ""), "kind" ("out" / "q" / ""), "text", "_pts"}].
      O, Q, D    his team's games left this week ("4 games"). An O with one game left misses it: out for the week.
      minutes    the limited games of those left ("17-minute limit . 2 of 3"); at stake: the share the limit takes.
      rest       the games he sits of those left ("sits back-to-backs . 1 of 3"), or "sits 1 in 4 . 3 games".
    One chip a player, his tag before a limit or a rest entry. Left out, for Who's missing: an IL slot, out for the
    season, an injury entry covering every game he has left. unconfirmed: names Yahoo's O isn't confirmed for."""
    from .. import minutes_limits as ml
    from ..absence import parse_return_date
    limits = _limits(av.overrides)
    out = []
    for m in managers:
        il = av.il.get(m) or {}
        for n in av.rosters.get(m, []):
            tag = av.tags.get(n)
            if n in il or (tag is not None and av.absence.season_out(tag)):
                continue
            left = [d for d in days if av.has_game(n, d)]
            entry = av.override_covers(n, left)
            if entry is not None:                                # his return date is known: only games after it
                from ..hub_state import override_out_on
                left = [d for d in left if not override_out_on(entry, d, av.week_of(d), av.weeks[av.week_of(d)][0])]
            if not left:
                continue
            fp = float(av.info[n].get("proj_fppg") or 0.0)
            st = "" if entry is not None else "O?" if n in unconfirmed else _status(av, n, left[0])
            if st == "O" and len(left) == 1:
                continue
            c = None
            if st:
                c = {"tag": st, "kind": "out" if st == "O" else "q", "text": _plural(len(left), "game"),
                     "_pts": fp * len(left)}
                if st == "O" and av.rest_night(n) == left[0]:                    # IJ2: that game only
                    c.update(text=f"out for rest{DOT}1 of {len(left)}", _pts=fp)
            else:
                found = []
                e = limits.get(n)
                if e is not None:
                    rd = parse_return_date((av.over.get(n) or {}).get("return_date"), n)
                    team = av.team_dates.get(av.info[n]["nba_team"], ())
                    k = [d for d in ml.limited_days(e, team, rd) if d in left]
                    if k:
                        found.append({"tag": "", "kind": "", "text": f"{ml.text(e.get('limit'))}{DOT}{len(k)} of {len(left)}",
                                      "_pts": fp * len(k) * (1.0 - ml.factor(e, ml.config()))})
                spec = av.rest_of(n)
                if spec and spec.get("kind") == "b2b":
                    k = [d for d in left if av.rests(n, d)]
                    if k:
                        found.append({"tag": "", "kind": "", "text": f"sits back-to-backs{DOT}{len(k)} of {len(left)}",
                                      "_pts": fp * len(k)})
                elif spec and spec.get("kind") == "b2b_one_in":                  # IJ2: a chance, second nights only
                    k = [d for d in left if d in av.absence.b2b_second_nights(av.team_dates.get(av.info[n]["nba_team"], ()))]
                    if k:
                        found.append({"tag": "", "kind": "", "text": f"sits 1 in {spec['n']} second nights{DOT}{len(k)} of {len(left)}",
                                      "_pts": fp * len(k) / float(spec["n"])})
                elif spec:
                    found.append({"tag": "", "kind": "", "text": f"sits 1 in {spec['n']}{DOT}{_plural(len(left), 'game')}",
                                  "_pts": fp * len(left) / float(spec["n"])})
                c = max(found, key=lambda x: x["_pts"]) if found else None
            if c is not None:
                out.append(dict(c, m=m, name=n))
    return sorted(out, key=lambda x: (-x["_pts"], x["name"]))


# =============================================================================
# players to watch
# =============================================================================

def watch(src, m: str, days: List[date], card_of=lambda n: None) -> list:
    """The team's WATCH_N players with the most projected points to come: the games the daily fill starts him in
    (ranges.player_starts, the grid's own) times his Proj. A player who won't start isn't listed."""
    rows = []
    for n, g in src.player_starts(m, days).items():
        fp = printed1(float(src.av.info[n].get("proj_fppg") or 0.0))
        rows.append((-g * fp, n, g, fp))
    return [{"name": n, "card": card_of(n), "text": f"{_plural(g, 'game')}{DOT}{num1(fp)} a night"}
            for _p, n, g, fp in sorted(rows)[:WATCH_N]]


# =============================================================================
# the card
# =============================================================================

def tipped(ctx: dict, days_of_week: List[date], nights: list) -> bool:
    """The week's first game has started: a night is banked, or the run's clock is past the first tip."""
    if any(n["k"] == "b" and (n["a"] or n["b"]) for n in nights):
        return True
    now, sched = ctx.get("now"), getattr(ctx.get("data"), "nba_schedule", None)
    if now is None or not sched:
        return False
    from .. import price_lock
    for d in days_of_week:
        try:
            t = price_lock.first_tip(d, sched)
        except price_lock.TipTimeMissing:
            return False
        if t is not None:
            return now >= t
    return False


def card(mu: dict, sides: dict, ctx: dict, monday: Optional[dict] = None, card_of=lambda n: None,
         unconfirmed=()) -> Optional[dict]:
    """One matchup's model (the module docstring), or None when no night is left. mu: v2.matchups' entry (its nights);
    sides: its payload card's {"a", "b"}, each with the printed "now" and "proj". monday: the record's {manager:
    {row: text}}. RAISES AheadError when the starts don't add up to the night chart's."""
    src, week, today = ctx["ranges"], int(ctx["week"]), ctx["today"]
    a, b = mu["a"], mu["b"]
    wk = list(src.wk_dates[week])
    days = [d for d in wk if d >= today]
    nights_left = sum(1 for d in days if src.nba(d))
    if not nights_left or not any(n["k"] == "p" for n in mu["nights"]):
        return None
    num = {}
    for s, m in (("a", a), ("b", b)):
        num[s] = numbers(src, m, days, sides[s]["now"], sides[s]["proj"])
        got, want = tuple(src.team(m, days).starts), night_sum(mu["nights"], s)
        if got != want:
            raise AheadError(f"{m}: {num[s]['text']['starts']} starts left here, the night chart's add up to {want}")
    banked = any(n["k"] == "b" and (n["a"] or n["b"]) for n in mu["nights"])
    sub = _plural(nights_left, "night") + " left"
    if banked:
        na, nb = _val(sides["a"]["now"]), _val(sides["b"]["now"])
        sub += DOT + (f"tied at {num1(na)}" if na == nb else f"{a if na > nb else b} leads by {num1(abs(na - nb))}")
    was = monday if banked and monday else {}
    rows = []
    for k in ("starts", "games", "over", "per", "left"):
        w = {s: (was.get(m) or {}).get(k) if k != "per" else None for s, m in (("a", a), ("b", b))}
        rows.append({"k": k, "label": LABELS[k], "a": num["a"]["text"][k], "b": num["b"]["text"][k],
                     "was_a": f"was {w['a']}" if w["a"] else "", "was_b": f"was {w['b']}" if w["b"] else "",
                     "best": better(k, num["a"], num["b"])})
    chips = swing_chips(src.av, (a, b), days, unconfirmed)
    short = shorts([n for m in (a, b) for n in src.av.rosters.get(m, [])])      # a name two of the players share: in full
    shown = [{"m": c["m"], "name": short.get(c["name"], c["name"]), "tag": c["tag"], "kind": c["kind"], "text": c["text"]}
             for c in chips[:CHIP_CAP]]
    more = len(chips) - len(shown)
    return {"title": "The rest of the week" if tipped(ctx, wk, mu["nights"]) else "The week ahead", "sub": sub,
            "heads": [a, b], "rows": rows, "chips": shown, "more": f"+{more} more" if more else "",
            "watch": {"a": watch(src, a, days, card_of), "b": watch(src, b, days, card_of)}}


def attach(payload: dict, ctx: dict, base=None, echo=print) -> None:
    """v2.matchups[i]["ahead"] on every one of this week's matchups, in place. ctx: hub_state.sched_ctx's (ranges,
    week, today, now, data). base: the league folder, for Monday's record. SOFT: a failure leaves every card out."""
    v2 = payload["v2"]
    mus = v2.get("matchups") or []
    for mu in mus:
        mu["ahead"] = None
    v2.pop("ahead_error", None)
    try:
        cards = payload["matchups"]["cards"]
        if len(cards) != len(mus):
            raise AheadError(f"{len(cards)} matchup cards, {len(mus)} matchups")
        players = [p for r in (payload.get("rosters") or {}).values() for p in r["players"]]
        key = {p["name"]: p.get("card") for p in players}
        from ..hub_state import UNCONFIRMED_MARK
        unc = {p["name"] for p in players if any(t.get("text") == UNCONFIRMED_MARK for t in p.get("tags") or [])}
        monday = read_monday(base, int(ctx["week"])) if base is not None else None
        made = []
        for mu, c in zip(mus, cards):
            if (c["a"]["manager"], c["b"]["manager"]) != (mu["a"], mu["b"]):
                raise AheadError(f"the card is {c['a']['manager']} v {c['b']['manager']}, the matchup {mu['a']} v {mu['b']}")
            made.append(card(mu, c, ctx, monday, key.get, unc))
        for mu, x in zip(mus, made):
            mu["ahead"] = x
    except Exception as e:                                 # noqa: BLE001 -- soft: the Summary goes on without it
        v2["ahead_error"] = f"{type(e).__name__}: {e}".splitlines()[0][:300]
        echo(f"THE WEEK AHEAD couldn't be built (left out; the hub goes on): {v2['ahead_error']}")


# =============================================================================
# Monday's record: what the card showed at the close
# =============================================================================

def read_monday(base, week: int) -> Optional[dict]:
    """{manager: {"starts", "games", "over", "left"}} as the card printed them at week `week`'s Monday close, or None
    (no record of that week). A file that isn't one RAISES."""
    p = Path(base) / RECORD
    if not p.is_file():
        return None
    blob = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(blob, dict) or blob.get("schema") != RECORD_SCHEMA or not isinstance(blob.get("teams"), dict):
        raise AheadError(f"{RECORD.as_posix()} is not a schema-{RECORD_SCHEMA} record")
    return blob["teams"] if int(blob["week"]) == int(week) else None


def write_monday(base, payload: dict, matchups: list, nba_schedule, now: datetime, run_id: str) -> str:
    """Store this week's record when it is due, and say what happened ("" when it isn't). Due: the week's first day,
    once its window has closed, and no record of this week yet (the first hub after the close; never overwritten).
    matchups: v2.matchups with "ahead" (hub_state.build moves them to the side file: players_out["moved"]).
    LEAGUE STATE: only a pipeline run calls it."""
    from .. import price_lock
    from ..data_loader import atomic_write_json
    week, today = int(payload["week"]), now.date()
    if not matchups or matchups[0]["nights"][0]["iso"] != today.isoformat():
        return ""
    try:
        close = price_lock.window_close(today, nba_schedule)
    except (price_lock.NoGames, price_lock.TipTimeMissing):
        return ""
    if now < close or read_monday(base, week) is not None:
        return ""
    teams = {}
    for mu in matchups:
        ah = mu.get("ahead")
        if ah is None:
            return f"the week-ahead record for week {week} not written: no card for {mu['a']} v {mu['b']}"
        for s, m in (("a", mu["a"]), ("b", mu["b"])):
            teams[m] = {r["k"]: r[s] for r in ah["rows"] if r["k"] != "per"}
    atomic_write_json(Path(base) / RECORD, {"schema": RECORD_SCHEMA, "week": week, "at": now.isoformat(timespec="seconds"),
                                            "run_id": run_id, "teams": teams}, indent=1)
    return f"the week-ahead card's Monday numbers kept (week {week})"


# =============================================================================
# the final card's O/U tile (s.2)
# =============================================================================

def final_total(score_a: str, score_b: str) -> str:
    """The two printed finals added up: "3,155.8"."""
    return num1(_val(score_a) + _val(score_b))


def ou_tile(total: Optional[str], score_a: str, score_b: str) -> dict:
    """The final card's third tile: the closing total and how the printed finals did against it. total: the closing
    line's Total as printed, or None (no closing line that week: "No line" and nothing else, as the Line tile)."""
    ft = final_total(score_a, score_b)
    ctx = f"Final total {ft}"
    if not total:
        return {"label": "O/U", "value": "No line", "ctx": ""}
    f, t = _val(ft), _val(total)
    return {"label": f"O/U {total}", "value": "Over" if f > t else "Under" if f < t else "Push", "ctx": ctx}
