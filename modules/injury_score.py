"""
injury_score.py -- IJ2 s.4 (claude/HANDOFF_IJ2_INJURIES_2026-12-22.md; Nick 12-19: "the injury file scored monthly (return
dates against real returns; which outlets run optimistic)"): HOW OUR RETURN DATES HAVE DONE. No price reads it.

    score(eps, team_dates, season, today)     the numbers, from injury_ledger's episodes
    render(s)                                 the report's lines (scripts/score_injury_file.py)
    line(s)                                   one sentence, for the note under Nick's injury summary
    monthly(base, now)                        once a month: score and write output/injury_score.json

WHAT IS COMPARED
  THE FILE     the FIRST return date an entry gave, against the first game he really played (the box scores). An entry from
               before the change log began (11-11) has no first date on record, only a later one: not scored, counted.
  THE OUTLETS  the first dated timeline the news gave (a stated day, or the later end of a range, as the engine dates it),
               by the page's own site. A re-evaluation is not a return date, and "at least" is not one either: not scored.
  DAYS LATE    real return minus the game the date promised: his team's first game on or after it (a date on an off day
               isn't wrong by the days until the next game). Positive: he came back LATER than we said.
  STILL OUT    the promised game has passed and he hasn't played: late by at least that much. Counted as late, never
               left out: leaving them out would make the dates look better than they are.

SMALL SAMPLES READ AS SMALL (Nick 12-19): under MIN_VERDICT settled dates the counts are printed and no verdict; the
outlets are ranked only among those with MIN_OUTLET or more each, the others by name with their counts.
"""

from __future__ import annotations

import json
import statistics
from datetime import date, datetime
from pathlib import Path
from typing import Optional

SCORE_REL = Path("output") / "injury_score.json"
SCHEMA = 1
MIN_VERDICT = 10                  # the handoff's: under 10 returns, counts and no verdict
MIN_OUTLET = 5                    # and no ranking of outlets under 5 each


def _day(text) -> Optional[date]:
    return date.fromisoformat(str(text)[:10]) if text else None


def days_late(said: date, returned: Optional[date], games: list, today: date) -> Optional[tuple]:
    """(days late, settled) for one date, or None: its game hasn't come yet and he isn't back. games: his team's, sorted
    (none known: the date itself is the promised game)."""
    promised = next((g for g in games if g >= said), said)
    if returned is not None:
        return (returned - promised).days, True
    return ((today - promised).days, False) if promised < today else None


def outlet_date(t: Optional[dict]) -> Optional[tuple]:
    """(the site, the return date its timeline gives), or None (no dated timeline, or no page)."""
    from datetime import timedelta
    from .injury_drafts import url_host
    if not t or t.get("kind") not in ("date", "range"):
        return None
    host = url_host(t.get("url")).removeprefix("www.")
    d = _day(t.get("date")) or (_day(t["from"]) + timedelta(days=int(t["high"])) if t.get("from") and t.get("high") is not None
                                else None)
    return (host, d) if host and d else None


def tally(rows: list) -> dict:
    """rows: [(days late, settled)]. {"n", "back", "still_out", "later", "sooner", "on_day", "median"}."""
    late = [d for d, _s in rows]
    back = sum(1 for _d, s in rows if s)
    return {"n": len(rows), "back": back, "still_out": len(rows) - back,
            "later": sum(1 for d, s in rows if d > 0 or not s), "sooner": sum(1 for d, s in rows if s and d < 0),
            "on_day": sum(1 for d, s in rows if s and d == 0),
            "median": float(statistics.median(late)) if late else None}


def score(eps: list, team_dates: dict, season: str, today: date) -> dict:
    """{"season", "through", "file": tally, "rows": [...], "no_first_date": n, "not_due": n, "outlets": [{"outlet",
    **tally}]}: the ranked outlets first (most late first), then the rest by name; "ranked" says which."""
    rows, by, early, soon = [], {}, 0, 0
    for e in eps:
        if e["season"] != season:
            continue
        games = sorted(d if isinstance(d, date) else date.fromisoformat(str(d)[:10])
                       for d in team_dates.get(str(e.get("nba_team") or "").upper()) or ())
        back = _day(e["returned"])
        o = outlet_date(e.get("first_timeline"))
        if o:
            got = days_late(o[1], back, games, today)
            if got:
                by.setdefault(o[0], []).append(got)
        if e["opened_from"] != "entry":
            early += 1
            continue
        said = _day(e.get("first_return"))
        got = days_late(said, back, games, today) if said else None
        if got is None:
            soon += 1
            continue
        rows.append({"player": e["player"], "said": said.isoformat(), "returned": e["returned"], "late": got[0],
                     "settled": got[1]})
    outs = [{"outlet": h, "ranked": len(v) >= MIN_OUTLET, **tally(v)} for h, v in by.items()]
    outs.sort(key=lambda x: (not x["ranked"], -x["median"] if x["ranked"] else 0, x["outlet"]))
    if sum(x["ranked"] for x in outs) < 2:                  # one outlet alone is no ranking
        outs = sorted(({**x, "ranked": False} for x in outs), key=lambda x: x["outlet"])
    return {"season": season, "through": today.isoformat(), "file": tally([(r["late"], r["settled"]) for r in rows]),
            "rows": rows, "no_first_date": early, "not_due": soon, "outlets": outs}


def _d(x: float) -> str:
    return "on the day" if x == 0 else f"{abs(x):.1f} days {'late' if x > 0 else 'early'}"


def _counts(t: dict) -> str:
    return (f"{t['later']} later than said" + (f" ({t['still_out']} still out)" if t["still_out"] else "")
            + f", {t['sooner']} sooner, {t['on_day']} on the day")


def verdict(t: dict) -> str:
    """The one place a small sample is called small."""
    if t["back"] < MIN_VERDICT:
        return f"Only {t['back']} back: too few to judge."
    return f"Typically {_d(t['median'])} (median)."


def line(s: dict) -> str:
    """The note under Nick's injury summary: "Our first return dates, through 01-01: 14 checked, 6 later than said (2
    still out), ..."."""
    t, at = s["file"], s["through"][5:]
    if not t["n"]:
        return f"Our first return dates, through {at}: none to check yet."
    return f"Our first return dates, through {at}: {t['n']} checked, {_counts(t)}. {verdict(t)}"


def render(s: dict) -> list:
    t = s["file"]
    out = [f"THE INJURY FILE'S RETURN DATES, {s['season']}, through {s['through']}", line(s),
           f"Not scored: {s['no_first_date']} from before the change log (no first date on record), {s['not_due']} whose "
           "day hasn't come, or out for the season."]
    for r in sorted(s["rows"], key=lambda r: -r["late"]):
        out.append(f"  {r['player']:26} said {r['said']}  " + (f"back {r['returned']}  {_d(r['late'])}" if r["settled"] else
                                                             f"still out         at least {_d(r['late'])}"))
    out.append("BY OUTLET, the first dated timeline each gave" + ("" if any(x["ranked"] for x in s["outlets"]) else
               f" (no ranking: under {MIN_OUTLET} each, or only one with {MIN_OUTLET})"))
    for x in s["outlets"]:
        out.append(f"  {x['outlet']:26} {x['n']} checked: {_counts(x)}" + (f"; {_d(x['median'])} (median)" if x["ranked"] else ""))
    return out if s["outlets"] else out + ["  none yet"]


def of_state(base, today: date) -> dict:
    """score() from state. Reads only."""
    from . import flag_cards as fc, injury_ledger as il
    from .data_loader import CURRENT_SEASON
    return score(il.load(base), fc.team_dates(base), CURRENT_SEASON, today)


def read(base) -> dict:
    """{"schema", "months": {"YYYY-MM": {"at", "line", **score}}}; none yet: empty."""
    p = Path(base) / SCORE_REL
    if not p.is_file():
        return {"schema": SCHEMA, "months": {}}
    blob = json.loads(p.read_text(encoding="utf-8"))
    if blob.get("schema") != SCHEMA or not isinstance(blob.get("months"), dict):
        raise ValueError(f"{SCORE_REL.as_posix()} is not a schema-{SCHEMA} score file")
    return blob


def monthly(base, now: datetime) -> dict:
    """The month's score: the first run of a month writes it, the others read it. {"month", "wrote", "line"}."""
    from .data_loader import atomic_write_json
    blob, month = read(base), f"{now:%Y-%m}"
    have = blob["months"].get(month)
    if have is None:
        s = of_state(base, now.date())
        have = {"at": now.isoformat(timespec="seconds"), "line": line(s), **s}
        blob["months"][month] = have
        atomic_write_json(Path(base) / SCORE_REL, blob)
        return {"month": month, "wrote": True, "line": have["line"]}
    return {"month": month, "wrote": False, "line": have["line"]}
