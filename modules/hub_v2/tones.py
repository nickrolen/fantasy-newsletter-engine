"""
hub_v2/tones.py -- the one definition of a week number's colour (S7, Nick
12-02; claude/HANDOFF_S7_SMALL_JOBS_2026-12-02.md s.1, the mock he approved).

Each week row's starts, light days, overflow and empty seats are judged
against THAT WEEK'S LEAGUE AVERAGE: the mean of the four teams' own numbers
for the same week (his included), the numbers the screen already shows for
every team. Nothing is recounted here: the callers hand in each team's shown
number, and tone_week() refuses a week that lacks a team.

    good  better than the league average, outside the band   (green)
    mid   within the band ("about average")                  (yellow)
    bad   worse than the league average, outside the band    (red)

BETTER IS: more starts; fewer light days; less overflow; fewer empty seats.

THE BANDS (config hub.week_tones, every key required; Nick: "seem fair"):
    starts     within starts_abs starts or starts_pct of the average,
               whichever is bigger
    light      within `light` days          overflow  within `overflow`
    empty      within `empty` seats (the week's total; the seats stay listed)
A number exactly on the band's edge is "about average" (within, inclusive).

A RANGE ("48-52": a Q's games) is judged at its middle, the four teams'
middles averaged: the same rule for every team, and the average of the
screen's own "League avg" range.

NOT COLOUR ALONE: outside the band the number carries an arrow, the number's
direction against the average (above: up, below: down; not good or bad), and
every toned number an aria-label: "N starts, better than the league average
of M". The legend (LEGEND) is printed once per screen.
"""

from __future__ import annotations

from typing import Dict, Iterable, Optional

KINDS = ("starts", "light", "over", "empty")
BETTER = {"starts": 1, "light": -1, "over": -1, "empty": -1}       # +1: more is better
WORD = {"starts": "starts", "light": "light days", "over": "overflow days", "empty": "empty seats"}
CONFIG_KEYS = ("_comment", "starts_abs", "starts_pct", "light", "overflow", "empty")
UP, DOWN = "▲", "▼"
DOT = " · "
LEGEND = ("Green: better than the league this week" + DOT + "Yellow: about average" + DOT + "Red: worse"
          + DOT + UP + DOWN + " above or below average")
EPS = 1e-9


class ToneError(ValueError):
    """A missing band, or a week without every team's number. Never defaulted."""


def config(cfg: Optional[dict] = None) -> dict:
    """league_config.json hub.week_tones, every key checked (a missing one raises)."""
    if cfg is None:
        from ..data_loader import _LEAGUE_CONFIG as full
        cfg = (full.get("hub") or {}).get("week_tones")
    if not isinstance(cfg, dict):
        raise ToneError("league_config.json hub.week_tones is missing: the week colours' bands are not guessed")
    miss = [k for k in CONFIG_KEYS if k not in cfg]
    if miss:
        raise ToneError(f"league_config.json hub.week_tones lacks {miss}")
    for k in CONFIG_KEYS[1:]:
        v = cfg[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            raise ToneError(f"hub.week_tones.{k} must be a number 0 or above, not {v!r}")
    return cfg


def point(v) -> float:
    """The number judged: a count, or a (lo, hi) range's middle."""
    if isinstance(v, (tuple, list)):
        lo, hi = v
        return (float(lo) + float(hi)) / 2.0
    return float(v)


def band(kind: str, avg: float, c: dict) -> float:
    if kind == "starts":
        return max(float(c["starts_abs"]), float(c["starts_pct"]) * abs(avg))
    return float(c[{"light": "light", "over": "overflow", "empty": "empty"}[kind]])


def num(x: float) -> str:
    """An average as the aria-label says it: 50.5, 24 (no ".0")."""
    r = round(float(x), 1)
    return f"{int(r)}" if r == int(r) else f"{r:.1f}"


def tone(kind: str, value, avg: float, c: dict, shown: str = "") -> dict:
    """{"tone": good|mid|bad, "arrow": "" or the direction, "avg", "aria"} for
    one team's number against the week's league average."""
    if kind not in BETTER:
        raise ToneError(f"no tone for {kind!r}")
    v = point(value)
    d = v - float(avg)
    if abs(d) <= band(kind, avg, c) + EPS:
        t, arrow = "mid", ""
    else:
        t = "good" if d * BETTER[kind] > 0 else "bad"
        arrow = UP if d > 0 else DOWN
    word = {"good": "better than", "mid": "about", "bad": "worse than"}[t]
    shown = shown or num(v)
    return {"tone": t, "arrow": arrow, "avg": num(avg),
            "aria": f"{shown} {WORD[kind][:-1] if shown == '1' else WORD[kind]}, {word} the league average of {num(avg)}"}


def tone_week(kind: str, values: Dict[str, object], managers: Iterable[str], c: dict,
              shown: Optional[Dict[str, str]] = None) -> Dict[str, dict]:
    """{manager: tone()} for one week: the average is the mean of EVERY
    team's number for that week (a missing team raises)."""
    ms = list(managers)
    gone = [m for m in ms if values.get(m) is None]
    if gone or not ms:
        raise ToneError(f"week {kind}: no number for {gone or 'any team'}: the league average needs all of them")
    avg = sum(point(values[m]) for m in ms) / len(ms)
    return {m: tone(kind, values[m], avg, c, (shown or {}).get(m, "")) for m in ms}


def cls(t: Optional[dict]) -> str:
    """The chip's classes for a tone (empty: no tone)."""
    return f" v2-tone v2-tone--{t['tone']}" if t else ""


def arrow_html(t: Optional[dict]) -> str:
    return f'<i class="v2-tone-ar" aria-hidden="true">{t["arrow"]}</i>' if (t and t["arrow"]) else ""


def legend_html() -> str:
    return f'<p class="v2-tone-legend" data-tone-legend="1">{LEGEND}</p>'


# the hub's status tokens and tints only (the CSS-tokens audit): green is "up"
# on the A grade's tint, yellow the Q chip's pair, red "down" on the Out tint.
# Two classes, so a chip's own background (one class, later in a part) yields
CSS = """
.v2-tone.v2-tone--good{background:var(--grade-a-tint);color:var(--up)}
.v2-tone.v2-tone--mid{background:var(--status-q-tint);color:var(--status-q)}
.v2-tone.v2-tone--bad{background:var(--status-out-tint);color:var(--down)}
.v2-tone-ar{font-style:normal;font-size:var(--type-label-size);margin-left:var(--space-2)}
.v2-tone-legend{margin:0;font-size:var(--type-label-size);font-weight:600;color:var(--ink-3);line-height:var(--type-meta-lh)}
"""
