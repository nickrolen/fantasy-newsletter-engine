"""
nl_svg.py -- the newsletter's figures as static inline SVG (NL1, s.4.5).

Server-side, no script: each figure is an <svg viewBox> that scales with the
reading column, drawn from the pick's own data (report["figures"]["picks"],
modules/nl_figures). Nothing here computes a number the report doesn't carry:
positions, and the printed labels formatted from the same values.

Colours are the hub's team tokens: a series sits in a <g class="lh-t-<slot>">
and the bundle's .lh-chart rules (lh-c-line, lh-c-label) and the page's own
(.nl-bar) paint it var(--team). Day labels come twice, "Day 1 / Day 8 /
Day 14" (.nl-ax-n) and weekdays (.nl-ax-w); the page's CSS shows one by width
(under 520 px the first).
"""

from __future__ import annotations

from .hub_v2.text import num1            # DEC1: one decimal on the figures' labels
import html
from datetime import datetime
from typing import Dict, List

from .nl_figures import pts, p1, MINUS

W = 340


def _e(s) -> str:
    return html.escape(str(s), quote=True)


def n(x: float) -> str:
    s = f"{x:.1f}"
    return s[:-2] if s.endswith(".0") else s


def nice_max(v: float) -> float:
    """A round top for an axis at or above v."""
    if v <= 0:
        return 1.0
    for step in (1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000):
        top = step * 4
        if top >= v:
            return float(top)
    return float(int(v * 1.1) + 1)


def spread(ys: List[float], gap: float, lo: float, hi: float) -> List[float]:
    """Label positions near ys, at least `gap` apart, inside [lo, hi]."""
    order = sorted(range(len(ys)), key=lambda i: ys[i])
    out = [0.0] * len(ys)
    prev = None
    for i in order:
        y = max(ys[i], lo)
        if prev is not None and y < prev + gap:
            y = prev + gap
        out[i] = y
        prev = y
    over = (prev or lo) - hi
    if over > 0:
        for i in order:
            out[i] -= over
    return out


def _svg(h: int, aria: str, body: str, cls: str = "") -> str:
    return (f'<svg class="lh-chart nl-svg{(" " + cls) if cls else ""}" viewBox="0 0 {W} {h}" role="img" '
            f'aria-label="{_e(aria)}" preserveAspectRatio="xMidYMid meet">{body}</svg>')


def _axis_days(axis: dict, X, y: float) -> str:
    out = ['<g class="nl-ax-n">']
    for i, t in axis["narrow"]:
        out.append(f'<text x="{n(X(i))}" y="{n(y)}" text-anchor="middle">{_e(t)}</text>')
    out.append('</g><g class="nl-ax-w">')
    for i, t in axis["wide"]:
        out.append(f'<text x="{n(X(i))}" y="{n(y)}" text-anchor="middle">{_e(t)}</text>')
    out.append('</g>')
    return "".join(out)


# =============================================================================
# line charts
# =============================================================================

def game_flow(pick: dict, slot: Dict[str, str], mono: Dict[str, str]) -> str:
    d = pick["data"]
    a, b = d["managers"]
    nd = len(d["days"])
    H = 176
    x0, x1, y0, y1 = 6.0, 262.0, 10.0, 150.0
    top = nice_max(max(d["cum"][a][-1], d["cum"][b][-1]))

    def X(i):                       # day boundaries: 0 = the start, i = after day i
        return x0 + (x1 - x0) * i / nd

    def Y(v):
        return y1 - (y1 - y0) * v / top
    body = [f'<line class="lh-c-base" x1="{n(x0)}" y1="{n(y1)}" x2="{n(x1)}" y2="{n(y1)}"/>']
    for v in (top / 2, top):
        body.append(f'<line class="lh-c-grid" x1="{n(x0)}" y1="{n(Y(v))}" x2="{n(x1)}" y2="{n(Y(v))}"/>'
                    f'<text x="{n(x0 + 2)}" y="{n(Y(v) - 4)}">{_e(num1(v))}</text>')
    ends = [Y(d["cum"][a][-1]), Y(d["cum"][b][-1])]
    ly = spread(ends, 13, y0 + 4, y1)
    for j, m in enumerate((a, b)):
        ps = [(X(0), Y(0))] + [(X(i + 1), Y(v)) for i, v in enumerate(d["cum"][m])]
        body.append(f'<g class="lh-t-{slot[m]}"><polyline class="lh-c-line" points="'
                    + " ".join(f"{n(x)},{n(y)}" for x, y in ps) + '"/>'
                    f'<text class="lh-c-label" x="{n(x1 + 5)}" y="{n(ly[j] + 4)}">'
                    f'{_e(mono[m])} {_e(pts(d["cum"][m][-1]))}</text></g>')
    body.append(_axis_days(d["axis"], lambda i: X(i + 0.5), H - 6))
    return _svg(H, pick["aria"], "".join(body))


def win_pct_path(pick: dict, slot: Dict[str, str], mono: Dict[str, str]) -> str:
    d = pick["data"]
    m = d["manager"]
    H = 176
    x0, x1, y0, y1 = 30.0, 280.0, 10.0, 150.0
    t0, t1 = datetime.fromisoformat(d["t0"]), datetime.fromisoformat(d["t1"])
    span = (t1 - t0).total_seconds()
    nd = len(d["days"])

    def X(t):
        s = (datetime.fromisoformat(t) - t0).total_seconds() if isinstance(t, str) else t
        return x0 + (x1 - x0) * min(max(s, 0.0), span) / span

    def Xd(i):
        return x0 + (x1 - x0) * (i + 0.5) / nd

    def Y(v):
        return y1 - (y1 - y0) * v / 100.0
    body = []
    for v in (0, 50, 100):
        cls = "lh-c-ref" if v == 50 else ("lh-c-base" if v == 0 else "lh-c-grid")
        body.append(f'<line class="{cls}" x1="{n(x0)}" y1="{n(Y(v))}" x2="{n(x1)}" y2="{n(Y(v))}"/>'
                    f'<text x="{n(x0 - 4)}" y="{n(Y(v) + 3)}" text-anchor="end">{v}%</text>')
    ps = [(X(t), Y(v)) for t, v in d["points"]]
    last = d["points"][-1][1]
    body.append(f'<g class="lh-t-{slot[m]}"><polyline class="lh-c-line" points="'
                + " ".join(f"{n(x)},{n(y)}" for x, y in ps) + '"/>'
                + "".join(f'<circle class="nl-dot" cx="{n(x)}" cy="{n(y)}" r="2.2"/>' for x, y in ps)
                + f'<text class="lh-c-label" x="{n(ps[-1][0] + 6)}" y="{n(ps[-1][1] + 4)}">'
                f'{_e(mono[m])} {_e(p1(last))}%</text></g>')
    body.append(_axis_days(d["axis"], Xd, H - 6))
    return _svg(H, pick["aria"], "".join(body))


def title_odds_path(pick: dict, slot: Dict[str, str], mono: Dict[str, str]) -> str:
    d = pick["data"]
    weeks = d["weeks"]
    H = 176
    x0, x1, y0, y1 = 30.0, 262.0, 10.0, 150.0
    vals = [v for s in d["series"].values() for v in s if v is not None]
    top = 100.0 if max(vals) > 50 else 50.0

    def X(i):
        return x0 + (x1 - x0) * (i / (len(weeks) - 1) if len(weeks) > 1 else 0.5)

    def Y(v):
        return y1 - (y1 - y0) * v / top
    body = []
    for v in (0, top / 2, top):
        cls = "lh-c-base" if v == 0 else "lh-c-grid"
        body.append(f'<line class="{cls}" x1="{n(x0)}" y1="{n(Y(v))}" x2="{n(x1)}" y2="{n(Y(v))}"/>'
                    f'<text x="{n(x0 - 4)}" y="{n(Y(v) + 3)}" text-anchor="end">{v:.1f}%</text>')
    ms = sorted(d["series"], key=lambda m: -(d["series"][m][-1] or 0))
    ends = [Y(d["series"][m][-1] or 0) for m in ms]
    ly = spread(ends, 12, y0 + 2, y1)
    for j, m in enumerate(ms):
        s = d["series"][m]
        ps = [(X(i), Y(v)) for i, v in enumerate(s) if v is not None]
        body.append(f'<g class="lh-t-{slot[m]}"><polyline class="lh-c-line" points="'
                    + " ".join(f"{n(x)},{n(y)}" for x, y in ps) + '"/>'
                    + "".join(f'<circle class="nl-dot" cx="{n(x)}" cy="{n(y)}" r="2.2"/>' for x, y in ps)
                    + f'<text class="lh-c-label" x="{n(x1 + 6)}" y="{n(ly[j] + 4)}">{_e(mono[m])} '
                    f'{_e(p1(s[-1] or 0))}%</text></g>')
    step = 1 if len(weeks) <= 8 else 2
    last = len(weeks) - 1
    for i, w in enumerate(weeks):
        # reviewer 12-07: the last week always gets its label, and a stepped label too close
        # to it is skipped ("Wk 10Wk 12" collided at 390 px)
        if i == last or (i % step == 0 and last - i >= step):
            body.append(f'<text x="{n(X(i))}" y="{H - 6}" text-anchor="middle">Wk {w}</text>')
    return _svg(H, pick["aria"], "".join(body))


# =============================================================================
# bars
# =============================================================================

def daily_margins(pick: dict, slot: Dict[str, str], mono: Dict[str, str]) -> str:
    d = pick["data"]
    a, b = d["managers"]
    nd = len(d["days"])
    H = 190
    x0, x1, ymid, half = 6.0, 334.0, 92.0, 66.0
    top = nice_max(max([abs(v) for v in d["margins"]] + [1.0]))
    bw = (x1 - x0) / nd

    def Y(v):
        return ymid - half * v / top
    body = [f'<text x="{n(x0)}" y="12" class="nl-leg lh-t-{slot[a]}">▲ {_e(mono[a])} won the day</text>',
            f'<text x="{n(x1)}" y="12" text-anchor="end" class="nl-leg lh-t-{slot[b]}">▼ {_e(mono[b])} won the day</text>',
            f'<line class="lh-c-base" x1="{n(x0)}" y1="{n(ymid)}" x2="{n(x1)}" y2="{n(ymid)}"/>']
    for i, v in enumerate(d["margins"]):
        if abs(v) < 1e-9:
            continue
        who = a if v > 0 else b
        x = x0 + i * bw + bw * 0.15
        y = min(Y(v), ymid)
        h = abs(Y(v) - ymid)
        ty = Y(v) - 4 if v > 0 else Y(v) + 11
        body.append(f'<g class="lh-t-{slot[who]}"><rect class="nl-bar" x="{n(x)}" y="{n(y)}" '
                    f'width="{n(bw * 0.7)}" height="{n(max(h, 0.8))}" rx="2"/>'
                    f'<text class="nl-val" x="{n(x + bw * 0.35)}" y="{n(ty)}" text-anchor="middle">'
                    f'{_e(num1(abs(v)))}</text></g>')
    body.append(_axis_days(d["axis"], lambda i: x0 + bw * (i + 0.5), H - 6))
    return _svg(H, pick["aria"], "".join(body))


def _hbars(rows: list, aria: str, *, ref: float = None, ref_label: str = "") -> str:
    """rows: [(label, value, slot, value text, note)] -- horizontal bars."""
    rh = 30
    H = 14 + rh * len(rows) + (14 if ref is not None else 0)
    lx, x0, x1 = 6.0, 112.0, 280.0
    top = nice_max(max([r[1] for r in rows] + ([ref] if ref is not None else []) + [1.0]))

    def X(v):
        return x0 + (x1 - x0) * max(v, 0.0) / top
    body = []
    for i, (lab, v, sl, vt, note) in enumerate(rows):
        y = 10 + i * rh
        body.append(f'<g class="lh-t-{sl}"><text class="nl-rowlab" x="{n(lx)}" y="{n(y + 12)}">{_e(lab)}</text>'
                    f'<rect class="nl-track" x="{n(x0)}" y="{n(y + 4)}" width="{n(x1 - x0)}" height="10" rx="5"/>'
                    f'<rect class="nl-bar" x="{n(x0)}" y="{n(y + 4)}" width="{n(max(X(v) - x0, 1.0))}" '
                    f'height="10" rx="5"/><text class="nl-val" x="{n(x1 + 6)}" y="{n(y + 13)}">{_e(vt)}</text>'
                    + (f'<text class="nl-note" x="{n(x0)}" y="{n(y + 25)}">{_e(note)}</text>' if note else "")
                    + '</g>')
    if ref is not None:
        xr = X(ref)
        body.append(f'<line class="lh-c-ref" x1="{n(xr)}" y1="6" x2="{n(xr)}" y2="{n(H - 16)}"/>'
                    f'<text x="{n(xr)}" y="{n(H - 4)}" text-anchor="middle">{_e(ref_label)}</text>')
    return _svg(H, aria, "".join(body))


def starts_vs_rate(pick: dict, slot: Dict[str, str], mono: Dict[str, str], team: Dict[str, str]) -> str:
    d = pick["data"]
    a, b = d["managers"]
    st, pp = d["starts"], d["points_per_start"]
    rh = 22
    H = 2 * (18 + 2 * rh) + 4
    lx, x0, x1 = 6.0, 112.0, 280.0
    body = []
    y = 4.0
    for title, vals, fmt in (("Starts", st, lambda v: str(int(v))), ("Points per start", pp, pts)):
        body.append(f'<text class="nl-grp" x="{n(lx)}" y="{n(y + 11)}">{_e(title)}</text>')
        y += 16
        top = nice_max(max(vals.values()))
        for m in (a, b):
            w = (x1 - x0) * vals[m] / top
            body.append(f'<g class="lh-t-{slot[m]}"><text class="nl-rowlab" x="{n(lx)}" y="{n(y + 11)}">'
                        f'{_e(team[m])}</text><rect class="nl-track" x="{n(x0)}" y="{n(y + 3)}" '
                        f'width="{n(x1 - x0)}" height="10" rx="5"/><rect class="nl-bar" x="{n(x0)}" '
                        f'y="{n(y + 3)}" width="{n(max(w, 1.0))}" height="10" rx="5"/>'
                        f'<text class="nl-val" x="{n(x1 + 6)}" y="{n(y + 12)}">{_e(fmt(vals[m]))}</text></g>')
            y += rh
        y += 6
    return _svg(int(H), pick["aria"], "".join(body))


def injury_cost(pick: dict, slot: Dict[str, str], mono: Dict[str, str], team: Dict[str, str]) -> str:
    d = pick["data"]
    rows = []
    for m in d["managers"]:
        p = d["per"][m]
        rows.append((team[m], p["total"], slot[m], pts(p["total"]),
                     f"{p['games']} start{'s' if p['games'] != 1 else ''} lost"))
    return _hbars(rows, pick["aria"], ref=d["margin"], ref_label=f"the margin, {pts(d['margin'])}")


def bench_points(pick: dict, slot: Dict[str, str], mono: Dict[str, str], team: Dict[str, str]) -> str:
    rows = []
    for r in pick["data"]["rows"]:
        note = f"would have won (lost by {pts(r['margin'])})" if r["flips"] else ""
        rows.append((team[r["manager"]], r["gain"], slot[r["manager"]], pts(r["gain"]), note))
    return _hbars(rows, pick["aria"])


DRAW = {"game_flow": game_flow, "daily_margins": daily_margins, "win_pct_path": win_pct_path,
        "title_odds_path": title_odds_path}
DRAW_T = {"starts_vs_rate": starts_vs_rate, "injury_cost": injury_cost, "bench_points": bench_points}


def record_html(pick: dict) -> str:
    """record_falls: the new mark, big, with the old one under it (HTML: one
    number needs no chart)."""
    from .nl_figures import _num_text
    r = pick["data"]["records"][0]
    more = len(pick["data"]["records"]) - 1
    return (f'<div class="nl-rec" role="img" aria-label="{_e(pick["aria"])}">'
            f'<span class="nl-rec__name">{_e(r["record"])}</span>'
            f'<span class="nl-rec__new">{_e(_num_text(r["new"]["value"]))}</span>'
            f'<span class="nl-rec__who">{_e(r["new"]["holder"])}, this week</span>'
            f'<span class="nl-rec__old">Old record: {_e(_num_text(r["old"]["value"]))} by '
            f'{_e(r["old"]["holder"])} ({_e(r["old"]["season"])})</span>'
            + (f'<span class="nl-rec__more">and {more} more all-time record{"s" if more != 1 else ""} '
               'fell this week</span>' if more > 0 else "")
            + '</div>')


def figure(pick: dict, slot: Dict[str, str], mono: Dict[str, str], team: Dict[str, str]) -> str:
    """The whole <figure> for a pick: data-figure, the drawing, the caption."""
    fid = pick["id"]
    if fid == "record_falls":
        body = record_html(pick)
    elif fid in DRAW:
        body = DRAW[fid](pick, slot, mono)
    elif fid in DRAW_T:
        body = DRAW_T[fid](pick, slot, mono, team)
    else:
        raise KeyError(f"no drawing for figure {fid!r}")
    return (f'<figure class="lh-figure nl-fig" data-figure="{_e(fid)}">{body}'
            f'<figcaption>{_e(pick["caption"])}</figcaption></figure>')
