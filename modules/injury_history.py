"""
injury_history.py -- IJ2 s.3 (claude/HANDOFF_IJ2_INJURIES_2026-12-22.md; Nick 12-19: "the last eight of these averaged 19
days" on the injury card): HOW LONG INJURIES LIKE THIS ONE HAVE LASTED, from the stored NBA injury reports and the box
scores. READ ONLY; no price reads it.

    build(rows, days_of, team_dates, through)   the absences, and what they cover
    load(base)                                  the same, from state (output/nba_injury_reports.jsonl,
                                                data/player_actuals.json, the NBA schedule file)
    how_long(absences, body_part, type)         THE ONE ANSWER to "how long have injuries like this lasted"
    card_text(...)                              "The last 8 ankle sprains: 12.0 days missed (median)."
injury_ledger.time_out() stays the ledger's own read (the league's own entries: too few to answer this).

ONE ABSENCE (made up):
    {"player": "Marcus Webb", "team": "BOS", "body_part": "ankle", "side": "left", "type": "sprain",
     "said": "Injury/Illness - Left Ankle Sprain", "first_missed": "2026-12-01", "back": "2026-12-11", "open": false,
     "games": 5, "days": 10, "began_before": false}
  - It starts at a team game he missed that a report had him Out of for an injury or an illness, and reaches back over the
    missed games just before it that a report also had him Out of (or that no report covers). It ends at the first game he
    played, BY THE BOX SCORES ONLY.
  - days: from the first game missed to the game he came back in (a Monday game missed, back Wednesday: 2.0).
  - OPEN: he hasn't played again by the last logged day. days is then "at least", and how_long counts it as CENSORED
    (days so far, end unknown), never as a short one.
  - BEGAN_BEFORE: he was already out when the reports begin. Those are the long ones that lasted long enough to be seen,
    so how_long leaves them out (counted in the coverage).
  - The body part and type are injury_ledger's own reading (read_quote: one definition, only what the words say); a
    reason naming two injuries names neither. An absence whose every reason is "injury management" is not an injury.

how_long NEVER MIXES KINDS: his body part AND his type; a known type with too few cases is no answer. Only when his own
type isn't known is it every absence with that body part, and the words say "of any kind". Under injury_history.min_cases
(config, required) it is None: nothing is shown. The median counts the open ones as open (Kaplan-Meier).

COVERAGE (coverage()): the days with a report, the absences, and the players whose returns can't be seen: the box scores
follow the rostered players and the hub's extras only, not the whole NBA.
"""

from __future__ import annotations

import json
import re
import statistics
from bisect import bisect_right
from datetime import date
from pathlib import Path
from typing import Callable, Optional

MANAGEMENT = "management"
PLURALS = {"surgery": "surgeries", "illness": "illnesses", "soreness": "soreness cases"}


def config(cfg: dict = None) -> dict:
    """league_config.injury_history {"min_cases"}. Missing or malformed RAISES (never defaulted)."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    n = (cfg.get("injury_history") or {}).get("min_cases")
    if n is None:
        raise KeyError("config/league_config.json has no injury_history.min_cases (IJ2; never defaulted)")
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError(f"injury_history.min_cases must be a whole number >= 1, not {n!r}")
    return {"min_cases": n}


# =============================================================================
# the absences
# =============================================================================

def listings(rows: list) -> dict:
    """{player as the report has him: {game date: {"status", "reason", "team"}}}: the last word before each game."""
    out = {}
    ok = [r for r in rows if r.get("outcome") == "ok" and "entries" in r]
    for r in sorted(ok, key=lambda r: r["filed_at"]):
        for e in r["entries"]:
            out.setdefault(str(e["player"]), {})[str(e["game_date"])] = {
                "status": e["status"], "reason": str(e.get("reason") or "").strip(), "team": e["team"]}
    return out


def words_of(reason) -> str:
    """The report's reason without its heading ("Injury/Illness - Left Ankle Sprain" -> "Left Ankle Sprain"): the
    heading's own "Illness" is no type."""
    return re.sub(r"^\s*injury\s*/\s*illness\s*-?\s*", "", str(reason or ""), flags=re.I).strip()


def _is_injury(x: Optional[dict]) -> bool:
    from .injury_drafts import INJURY_REASON
    return bool(x) and x["status"] == "Out" and bool(INJURY_REASON.match(x["reason"]))


def _shape(said: list) -> dict:
    """The run's body part (the first reason that names one), and the first side and type said of that same part."""
    from .injury_ledger import read_quote
    got = [(s, read_quote(words_of(s))) for s in said]
    first = next(((s, f) for s, f in got if f["body_part"]), None) or next(((s, f) for s, f in got if f["type"] == "illness"), None)
    if first is None:
        return {"body_part": None, "side": None, "type": None, "said": said[0] if said else None}
    part = first[1]["body_part"]
    same = [f for _s, f in got if f["body_part"] == part]
    pick = lambda k: next((f[k] for f in same if f[k]), None)                                   # noqa: E731
    return {"body_part": part, "side": pick("side"), "type": pick("type"), "said": first[0]}


def absences_of(player: str, his: dict, days: dict, team_dates: dict, covered: set, first_report: str,
                through: str) -> list:
    """One player's absences. his: listings()[player]; days: his box scores {day: [points, games]}; team_dates:
    {team code: its game days, ISO}; covered: the game days some report lists."""
    from .nba_injury_report import TEAMS
    told = sorted(his)

    def team_at(d):                                  # a traded player: the team of his latest listing by then
        return TEAMS[his[told[max(0, bisect_right(told, d) - 1)]]["team"]]
    all_days = sorted({d for x in his.values() for d in team_dates.get(TEAMS[x["team"]], ()) if d <= through})
    games = [d for d in all_days if d in team_dates[team_at(d)] and days.get(d) is not None]
    played = {d: int(days[d][1] or 0) >= 1 for d in games}
    out, done = [], ""
    for i, g in enumerate(games):
        if g <= done or played[g] or not _is_injury(his.get(g)):
            continue
        k = i
        while k > 0 and not played[games[k - 1]] and games[k - 1] > done and (
                _is_injury(his.get(games[k - 1])) or games[k - 1] not in covered):
            k -= 1
        back = next((d for d in sorted(days) if d > g and int(days[d][1] or 0) >= 1), None)
        run = [d for d in games[k:] if back is None or d < back]
        done = run[-1]
        said = [his[d]["reason"] for d in run if _is_injury(his.get(d))]
        if all(MANAGEMENT in s.lower() for s in said):
            continue
        a, z = date.fromisoformat(games[k]), date.fromisoformat(back or through)
        out.append({"player": player, "team": team_at(g), **_shape(said), "first_missed": games[k], "back": back,
                    "open": back is None, "games": len(run), "days": (z - a).days + (back is None),
                    "began_before": games[k] < first_report})
    return out


def build(rows: list, days_of: Callable, team_dates: dict, through: date) -> dict:
    """{"absences": [...], "coverage": {...}}. days_of(player) -> his box scores, or None (not followed)."""
    said = listings(rows)
    iso = {str(t).upper(): {d.isoformat() if isinstance(d, date) else str(d)[:10] for d in v} for t, v in team_dates.items()}
    covered = {d for his in said.values() for d in his}
    reads = sorted({str(r["filed_at"])[:10] for r in rows if r.get("outcome") == "ok"})
    out, unseen, hurt = [], [], 0
    first, last = min(covered, default=None), through.isoformat()
    for p in sorted(said):
        if not any(_is_injury(x) and d <= last for d, x in said[p].items()):
            continue
        hurt += 1
        days = days_of(p)
        if days is None:
            unseen.append(p)
            continue
        out += absences_of(p, said[p], days, iso, covered, first, last)
    known = [a for a in out if not a["began_before"]]
    cov = {"from": first, "through": last, "report_days": len(reads), "game_days": len([d for d in covered if d <= last]),
           "players_hurt": hurt, "players_unseen": len(unseen), "absences": len(out), "began_before": len(out) - len(known),
           "counted": len(known), "open": sum(a["open"] for a in known), "back": sum(not a["open"] for a in known),
           "with_part": sum(bool(a["body_part"]) for a in known),
           "with_part_and_type": sum(bool(a["body_part"] and a["type"]) for a in known)}
    return {"absences": out, "coverage": cov, "unseen": unseen}


def load(base) -> dict:
    """build() from state. Reads only."""
    from . import flag_cards as fc, nba_injury_report as nr, player_actuals as pa
    base = Path(base)
    actuals = pa.load(base, required=False)
    recs = list(((actuals or {}).get("players") or {}).values())
    last = max((max(r["days"]) for r in recs if r.get("days")), default=None)
    rows = nr.read_rows(base)
    if last is None or not rows:
        return {"absences": [], "coverage": None, "unseen": []}
    return build(rows, lambda p: pa.find_days(actuals, p), fc.team_dates(base), date.fromisoformat(last[:10]))


# =============================================================================
# how long
# =============================================================================

def median_days(cases: list) -> Optional[float]:
    """The median days missed with the open cases counted as open (Kaplan-Meier): the day by which half are back. None:
    more than half could still be out. With no open case it is the plain median."""
    if not any(a["open"] for a in cases):
        return float(statistics.median(a["days"] for a in cases)) if cases else None
    s, prev = 1.0, None
    for t in sorted({a["days"] for a in cases if not a["open"]}):
        if prev is not None:                             # exactly half back at the day before: midway, as a plain median
            return (prev + t) / 2.0
        at_risk = sum(1 for a in cases if a["days"] >= t)
        s *= 1.0 - sum(1 for a in cases if a["days"] == t and not a["open"]) / at_risk
        if abs(s - 0.5) < 1e-12:
            prev = t
        elif s < 0.5:
            return float(t)
    return float(prev) if prev is not None else None


def how_long(absences: list, body_part: Optional[str], type_: Optional[str], min_cases: int, *, but: str = None) -> Optional[dict]:
    """THE ONE ANSWER: {"n", "open", "median_days" (None: over half still out), "matched" ("type" | "part"),
    "body_part", "type"}, or None: nothing to compare with, or under min_cases. but: a player to leave out (his own)."""
    from .move_ledger import _fold
    if not body_part and type_ != "illness":
        return None
    cases = [a for a in absences if not a["began_before"] and a["body_part"] == body_part
             and (type_ is None or a["type"] == type_) and (but is None or _fold(a["player"]) != _fold(but))]
    if len(cases) < min_cases:
        return None
    return {"n": len(cases), "open": sum(a["open"] for a in cases), "median_days": median_days(cases),
            "matched": "type" if type_ else "part", "body_part": body_part, "type": type_}


def kinds(body_part: Optional[str], type_: Optional[str]) -> str:
    """"ankle sprains", "knee surgeries", "illnesses", "ankle injuries of any kind"."""
    if type_ is None or type_ == "other":
        return f"{body_part} injuries of any kind"
    return " ".join(x for x in (body_part, PLURALS.get(type_, f"{type_}s")) if x)


def text(h: Optional[dict]) -> Optional[str]:
    """The card's words, always with the count."""
    if h is None:
        return None
    head = f"The last {h['n']} {kinds(h['body_part'], h['type'])}"
    if h["median_days"] is None:
        return f"{head}: {h['open']} still out, so no typical length yet"
    return f"{head}: {h['median_days']:.1f} days missed (median)" + (f", {h['open']} still out" if h["open"] else "")


def shape_for(details: Optional[dict], report_line: Optional[dict]) -> tuple:
    """(body part, type) of the injury a card is about: the news's own checked words (injury_drafts "details"), the NBA
    report's line for whatever they leave out (its type only when it is about the same part)."""
    from .injury_ledger import read_quote
    d = details or {}
    r = read_quote(words_of((report_line or {}).get("reason")))
    part = d.get("body_part") or r["body_part"]
    typ = d.get("type") or (r["type"] if r["body_part"] == part else None)
    return part, None if typ in ("other", "rest", "personal") else typ


def card_text(absences: list, player: str, details: Optional[dict], report_line: Optional[dict], cfg: dict = None) -> Optional[str]:
    """The history line for one card, or None. The config is read only when there is an injury to compare."""
    part, typ = shape_for(details, report_line)
    if not absences or not (part or typ == "illness"):
        return None
    return text(how_long(absences, part, typ, config(cfg)["min_cases"], but=player))


def report(h: dict) -> list:
    """load()'s absences as lines: what they cover, then each kind, most cases first (scripts/score_injury_file.py)."""
    c = h["coverage"]
    if c is None:
        return ["No NBA reports or no box scores: nothing to read."]
    out = [f"INJURIES SEEN, {c['from']} to {c['through']}: reports on {c['report_days']} days",
           f"{c['players_hurt']} players listed Out hurt; {c['players_unseen']} of them have no box scores here, so their "
           "returns can't be seen.",
           f"{c['absences']} absences; {c['began_before']} began before the reports and aren't counted. Of the other "
           f"{c['counted']}: {c['back']} back, {c['open']} still out; {c['with_part_and_type']} with a body part and a type."]
    groups = {}
    for a in h["absences"]:
        if not a["began_before"] and (a["body_part"] or a["type"] == "illness"):
            groups.setdefault((a["body_part"], a["type"]), []).append(a)
    for (p, t), g in sorted(groups.items(), key=lambda x: (-len(x[1]), str(x[0]))):
        m = median_days(g)
        out.append(f"{len(g):4} {kinds(p, t) if t else f'{p}, type not said':28} {sum(a['open'] for a in g):2} still out  "
                   + (f"median {m:.1f} days" if m is not None else "over half still out"))
    return out
