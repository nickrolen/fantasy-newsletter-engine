"""
hub_v2/view.py -- the view model: the payload (with payload["v2"]) arranged
into the new hub's screens, for page.py to print.

WHAT HAPPENS HERE: joins (a roster index to its row, a manager to his slot),
routes and ids, and chart geometry -- the one arithmetic the brief allows:
scaling a mark to its number (a sparkline point, a line chart's vertices, a
bar's width). No number is made here that the page prints: every printed
number is a payload string, carried through as is (tests/test_hub_v2.py
checks every number in the rendered page against the payload).

Charts are drawn with the design's classes (lh-chart, lh-c-*, lh-t-<slot>),
never a colour: the team colour comes from the slot class (decision: emit
series and draw with the classes, rather than restyle hub_charts' geometry,
whose hex strokes, 340-wide frame and five-tick axes are the current page's).
"""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional

from .text import hub_words

TABS = [("home", "Home"), ("matchups", "Matchups"), ("teams", "My team"), ("players", "Players"),   # R2a: My team
        ("market", "Market"), ("league", "League")]
PLACEHOLDER = "Coming in the new hub."
# preview only: where each placeholder's content lives on the current page
CURRENT_LINKS = {
    "league": [("v-chart", "Title odds over the season"), ("v-main", "The newsletter archive")],
}

# chart frames (viewBox units; the design's 356-wide phone chart)
W, H = 356, 190
X0, X1 = 36, 272            # the plot; end labels ("Marcus 1,612") to the right of X1
Y0, Y1 = 12, 160
SPARK_W, SPARK_H, SPARK_PAD = 64, 24, 3


class ViewError(RuntimeError):
    pass


def team_status_view(payload: dict, m: str) -> dict:
    """V5 (claude/HANDOFF_V5_TEAM_STATUS_2026-12-10.md): a team's status for the page: {"key", "label", "set",
    "chip" ("Rebuild \u00b7 set Dec 10", or "Balanced (not set)"), "tip" (what it does to Advice, the config's
    words)}. A payload without it predates V5: rebuild it."""
    ts = payload.get("team_status")
    if not isinstance(ts, dict) or m not in (ts.get("teams") or {}):
        raise ViewError("the payload predates V5 (no team status): rebuild it with this engine "
                        "(python scripts/build_hub_state.py)")
    t = ts["teams"][m]
    chip = f"{t['label']} \u00b7 " + hub_words(f"set {t['day']}") if t["set"] else t["label"]
    return {"key": t["status"], "label": t["label"], "set": bool(t["set"]), "chip": chip,
            "tip": f"{m} sets it himself in his GM chat; it's shown to everyone. {ts['advice'][t['status']]}"}


def _f(x: float) -> str:
    s = f"{x:.1f}"
    return s[:-2] if s.endswith(".0") else s


def team_cls(slot: str) -> str:
    return f"lh-t-{slot}"


def odds_href(m: str) -> str:
    """5d1 s.4 (Nick, 11-20): a team's title odds open League > Standings'
    title-odds chart with his line highlighted; the highlight is part of the
    route, so the back button and a shared link work."""
    return f"#/league/standings?hl={m}"


# =============================================================================
# geometry
# =============================================================================

def spark(values: List[float], vmax: float) -> dict:
    """A 64x24 sparkline: the polyline's points and its end dot, on the shared
    scale 0..vmax."""
    n = len(values)
    xs = [SPARK_PAD + (SPARK_W - 2 * SPARK_PAD) * (i / (n - 1) if n > 1 else 1.0) for i in range(n)]
    ys = [SPARK_H - SPARK_PAD - (SPARK_H - 2 * SPARK_PAD) * (v / vmax) for v in values]
    return {"points": " ".join(f"{_f(x)},{_f(y)}" for x, y in zip(xs, ys)),
            "cx": _f(xs[-1]), "cy": _f(ys[-1]), "w": str(SPARK_W), "h": str(SPARK_H)}


def week_axis(ticks: List[tuple]) -> List[tuple]:
    """R4 (rule A.10: never "W8"): a chart's week ticks, [(x, week)] -> [(x,
    text)]: "Wk 8" on each when there's room, else "Wk 1" on the first and the
    number alone after it, a tick that would touch the one before left out
    (layout only)."""
    if not ticks:
        return []
    gaps = [b[0] - a[0] for a, b in zip(ticks, ticks[1:])]
    if not gaps or min(gaps) >= 30:
        return [(x, f"Wk {w}") for x, w in ticks]
    out, end = [], -1e9
    for i, (x, w) in enumerate(ticks):
        t = f"Wk {w}" if i == 0 else str(w)
        if x < end:
            continue
        out.append((x, t))
        end = x + 6 * len(t) + 3
    return out


def _strips(xs: List[float]) -> List[tuple]:
    """Tap strips: each point owns the plot from the midpoint with the one
    before to the midpoint with the one after."""
    out = []
    for i, x in enumerate(xs):
        lo = X0 if i == 0 else (xs[i - 1] + x) / 2
        hi = X1 if i == len(xs) - 1 else (x + xs[i + 1]) / 2
        if hi - lo < 1:
            hi = lo + 1
        out.append((lo, hi))
    return out


def _spread(ys: List[float], gap: float = 12.0) -> List[float]:
    """Two end labels moved apart to at least `gap`."""
    if len(ys) == 2 and abs(ys[0] - ys[1]) < gap:
        mid = (ys[0] + ys[1]) / 2
        lo, hi = (0, 1) if ys[0] <= ys[1] else (1, 0)
        out = list(ys)
        out[lo], out[hi] = mid - gap / 2, mid + gap / 2
        return out
    return list(ys)


def final_card(c: dict, teams: dict, *, sub: str, paras: list, issue_attr=None) -> dict:
    """A finished matchup (data.final_cards) for its card and its page: last
    week's (with its Summary) and every earlier week's (BX1: the week picker).
    R1: the card in the live card's shape (data.final_r1's strings), the
    Summary's night chart and timeline (last week's: data.build; MS1: every
    finished week's, data.summary_soft). issue_attr(file): the attribute that
    opens that issue in the issue frame (the timeline's "From issue N")."""
    a, b = c["a"], c["b"]
    if "r1" not in c:
        raise ViewError(f"the finished matchup {c['id']} predates R1 (its card's strings): rebuild the payload "
                        "(python scripts/build_hub_state.py)")
    r1 = c["r1"]
    # HD1 (Nick 12-21): the O/U tile where Covered was. The Lines pane's "Final total" says the same number
    from .week_ahead import final_total, ou_tile
    lines = c.get("lines") or {"rows": [], "note": "The lines aren't in this payload: rebuild it."}
    total = next((r["value"] for r in lines["rows"] if r["label"] == "Total"), None)
    tiles = [t for t in r1["tiles"] if t["label"] in ("Line", "Margin")] + [ou_tile(total, c["score_a"], c["score_b"])]
    lines = dict(lines, rows=[dict(r, ctx=f"Final total {final_total(c['score_a'], c['score_b'])}")
                              if r["label"] == "Total" else r for r in lines["rows"]])
    recs = c.get("recs") or ["", ""]                 # E22: after that week, never today's
    sides = [{"m": m, "team": teams[m], "name": teams[m]["team"], "manager": m, "score": sc,
              "win": w, "won": c["won"] == s, "res": r1["res"][s], "record": recs[0 if s == "a" else 1],
              "vsp": (c.get("vsp") or {}).get(s)}                          # HL1: the week's final vs proj
             for s, m, sc, w in (("a", a, c["score_a"], c["win_a"]), ("b", b, c["score_b"], c["win_b"]))]
    return {"id": c["id"], "route": f"matchups/{c['id']}", "href": f"#/matchups/{c['id']}", "mgrs": f"{a}|{b}",
            "close_bar": r1["close_bar"], "close_cap": r1["close_cap"], "tiles": tiles,
            "nights": c.get("nights") or [],
            "timeline": [dict(it, issue=dict(it["issue"], attr=issue_attr(it["issue"]["file"]))) if it.get("issue")
                         else it for it in c.get("timeline") or []],
            "sides": sides, "result": c["result"], "line": c["line"], "verdict": c["verdict"],
            "bar_a": c["win_a"],
            "bar_aria": f"Final: {a} {c['score_a']}, {b} {c['score_b']}",
            "title": f"{teams[a]['team']} vs {teams[b]['team']}", "sub": sub,
            "paras": paras, "win": win_chart(c["win"], a, b, teams) if c.get("win") is not None else None,
            "win_note": c.get("win_note") or "", "flow": flow_chart(c["flow"], a, b, teams),
            "lines": lines,
            "box_id": c["id"]}


def early_look(timeline: list) -> list:
    """HD1: the preview blurb is headed "Early look" while it is the one-line
    look (hub_matchups.early_look), before the newsletter's preview is out."""
    from ..hub_matchups import is_early_look
    return [dict(it, eyebrow="Early look") if it["kind"] == "preview" and is_early_look(it["texts"]) else it
            for it in timeline]


def ahead_view(x: Optional[dict], teams: dict) -> Optional[dict]:
    """HD1: "The week ahead" (week_ahead.card) with each side's team; None
    when the run made none (every night banked, a payload from before it)."""
    if not x:
        return None
    a, b = x["heads"]
    return dict(x, sides=[teams[a], teams[b]], chips=[dict(c, team=teams[c["m"]]) for c in x["chips"]])


def _week_counts(sched_teams: dict, m: str, w: str) -> dict:
    """R1: a team's startable games and light days in week w, Team >
    Schedule's own strings (v2.sched.teams[m].panes: the Startable tile and
    the Light / overflow tile's parts); a dash when the week isn't shown."""
    from .data import DASH
    for pn in ((sched_teams.get(m) or {}).get("panes") or []):
        if str(pn.get("w")) == str(w):
            tl = {t["k"]: t for t in pn["tiles"]}
            parts = tl["days"].get("parts") or [DASH, DASH]
            return {"starts": tl["starts"]["v"], "light": parts[0], "over": parts[1]}
    return {"starts": DASH, "light": "", "over": ""}


def future_card(x: dict, teams: dict, power: dict, w: str, sched_teams: dict = None) -> dict:
    """BX2: an upcoming week's matchup (data.preview_soft's box["future"]) for
    the week picker's card and its page (the Box score, projected). R1: its
    card in the live card's shape: startable games for the big numbers, light
    days as a chip (Team > Schedule's strings), no bar (no line yet)."""
    sides = [{"m": m, "team": teams[m], "name": teams[m]["team"], "manager": m,
              "record": (power.get(m) or {}).get("record", ""), **_week_counts(sched_teams or {}, m, w)}
             for m in (x["a"], x["b"])]
    return {"id": x["id"], "route": f"matchups/{x['id']}", "href": f"#/matchups/{x['id']}", "sides": sides,
            "mgrs": f"{x['a']}|{x['b']}",
            "title": f"{teams[x['a']]['team']} vs {teams[x['b']]['team']}", "sub": f"Week {w} \u00b7 upcoming",
            "box_id": x["id"]}


def win_chart(win: dict, a: str, b: str, teams: dict) -> dict:
    """Team a's win chance through the week (b's is its mirror), 0-100% with
    the 50% reference, end labels for both, and one tap strip per point (its
    readout gives the moment's cause). No event markers on this chart (Nick,
    12-02: "get rid of the big circles... It makes the line too hard to see")."""
    def Y(v):
        return Y1 - (Y1 - Y0) * v / 100.0
    pts = win["points"]
    xs = [X0 + (X1 - X0) * p["x"] for p in pts]
    ys = [Y(p["a"]) for p in pts]
    grid = [{"cls": "lh-c-grid", "x1": _f(X0), "y1": _f(Y(100)), "x2": _f(X1), "y2": _f(Y(100))},
            {"cls": "lh-c-ref", "x1": _f(X0), "y1": _f(Y(50)), "x2": _f(X1), "y2": _f(Y(50))},
            {"cls": "lh-c-base", "x1": _f(X0), "y1": _f(Y(0)), "x2": _f(X1), "y2": _f(Y(0))}]
    ylab = [{"x": _f(X0 - 4), "y": _f(Y(t["v"]) + 3), "t": t["t"], "anchor": "end"} for t in win["yticks"]]
    xlab = [{"x": _f(X0 + (X1 - X0) * t["x"]), "y": _f(Y1 + 16), "t": t["t"], "anchor": "middle"}
            for t in win["ticks"]]
    out = {"vb": f"0 0 {W} {H}", "aria": win["aria"], "grid": grid, "labels": ylab + xlab, "lines": [],
           "events": [], "ends": [], "hits": [], "empty": win["empty"], "dot": None}
    if not pts:
        return out
    # 5d1 s.7: b's line is drawn too (his chance, the mirror of a's), quieter, so b's end
    # label sits beside a line of its own: every labelled series is drawn
    out["lines"].append({"cls": team_cls(teams[b]["slot"]), "points": " ".join(
        f"{_f(x)},{_f(Y(p['b']))}" for x, p in zip(xs, pts)), "proj": False, "style": "mirror"})
    out["lines"].append({"cls": team_cls(teams[a]["slot"]), "points": " ".join(f"{_f(x)},{_f(y)}"
                                                                               for x, y in zip(xs, ys)),
                         "proj": False})
    # 12-02 (Nick): no event markers here; a point's tap strip already reads
    # "<time> · <cause>" (below), so nothing is lost but the circles
    last = pts[-1]
    ya, yb = _spread([Y(last["a"]), Y(last["b"])])
    out["ends"] = [{"cls": team_cls(teams[a]["slot"]), "x": _f(xs[-1] + 6), "y": _f(ya + 4),
                    "t": f"{a} {last['ta']}"},
                   {"cls": team_cls(teams[b]["slot"]), "x": _f(xs[-1] + 6), "y": _f(yb + 4),
                    "t": f"{b} {last['tb']}"}]
    out["dot"] = {"cls": team_cls(teams[a]["slot"]), "cx": _f(xs[-1]), "cy": _f(ys[-1])}
    for (lo, hi), p, x, y in zip(_strips(xs), pts, xs, ys):
        head = p["when"] + (f" \u00b7 {p['cause']}" if p["cause"] else "")
        body = f"{a} {p['ta']}, {b} {p['tb']}"
        out["hits"].append({"x": _f(lo), "y": _f(Y0 - 6), "w": _f(hi - lo), "h": _f(Y1 - Y0 + 12),
                            "cx": _f(x), "cy": _f(y), "head": head, "body": body,
                            "label": f"{head}: {body}"})
    out["readout0"] = {"head": "Tap a point to see what changed.", "body": ""}
    return out


def flow_chart(flow: dict, a: str, b: str, teams: dict) -> dict:
    """Points added up by day: banked solid, expected dashed (the same pricing
    run), cumulative from 0, three y labels, end labels in the team colours."""
    n = flow["n_days"]

    def X(i):
        return X0 + (X1 - X0) * i / n

    def Y(v):
        return Y1 - (Y1 - Y0) * v / flow["ymax"]
    grid = [{"cls": "lh-c-grid", "x1": _f(X0), "y1": _f(Y(t["v"])), "x2": _f(X1), "y2": _f(Y(t["v"]))}
            for t in flow["yticks"][1:]]
    grid.append({"cls": "lh-c-base", "x1": _f(X0), "y1": _f(Y(0)), "x2": _f(X1), "y2": _f(Y(0))})
    ylab = [{"x": _f(X0 - 4), "y": _f(Y(t["v"]) + 3), "t": t["t"], "anchor": "end"} for t in flow["yticks"]]
    xlab = [{"x": _f(X(t["i"] + 0.5)), "y": _f(Y1 + 16), "t": t["t"], "anchor": "middle"} for t in flow["ticks"]]
    lines, ends_y, ends = [], [], []
    for m in (a, b):
        s = flow["series"][m]
        cls = team_cls(teams[m]["slot"])
        bk = [(X(i), Y(v)) for i, v in enumerate(s["banked"])]
        lines.append({"cls": cls, "points": " ".join(f"{_f(x)},{_f(y)}" for x, y in bk), "proj": False})
        if s["exp"]:
            nb = len(s["banked"]) - 1
            ex = [(X(nb + i), Y(v)) for i, v in enumerate(s["exp"])]
            lines.append({"cls": cls, "points": " ".join(f"{_f(x)},{_f(y)}" for x, y in ex), "proj": True})
            ends_y.append(ex[-1][1])
        else:
            ends_y.append(bk[-1][1])
    ys = _spread(ends_y)
    end_x = X(n)
    for m, y in zip((a, b), ys):
        s = flow["series"][m]
        ends.append({"cls": team_cls(teams[m]["slot"]), "x": _f(end_x + 6), "y": _f(y + 4), "t": s["label"]})          # no "exp.": dashed = projected (the card's meta), and the tap says it
    xs = [X(i + 1) for i in range(n)]
    hits = []
    for i, ((lo, hi), tip) in enumerate(zip(_strips_days(n, X), flow["tips"])):
        hits.append({"x": _f(lo), "y": _f(Y0 - 6), "w": _f(hi - lo), "h": _f(Y1 - Y0 + 12),
                     "cx": _f(xs[i]), "cy": "", "head": tip.split(": ")[0], "body": tip.split(": ", 1)[1]
                     if ": " in tip else "", "label": tip})
    return {"vb": f"0 0 {W} {H}", "aria": flow["aria"], "grid": grid, "labels": ylab + xlab, "lines": lines,
            "events": [], "ends": ends, "hits": hits, "empty": "", "dot": None,
            "readout0": {"head": "Tap a day for its points.", "body": ""}}


def _strips_days(n: int, X) -> List[tuple]:
    return [(X(i), X(i + 1)) for i in range(n)]


# =============================================================================
# the view model
# =============================================================================

def build(payload: dict, *, mode: str, now: datetime, archive_href: str = "hub_archive/",
          pictures: dict = None, player_cards: dict = None, base=None) -> dict:
    from ..hub_page import age_words, STALE_HOURS, STALE_TEXT
    from .data import gm_chat_url
    if mode not in ("preview", "publish"):
        raise ViewError(f"mode {mode!r}")
    v2 = payload.get("v2")
    if v2 is None:
        err = payload.get("v2_error")
        raise ViewError("the payload has no new-hub keys (payload v2): "
                        + (f"the run recorded {err['stage']}: {err['error']}" if err else
                           "it was built before 4b; rebuild it (python scripts/build_hub_state.py)"))
    if "ratings" not in v2:
        raise ViewError("the payload's new-hub keys predate 4c1 (no Players tab): rebuild it with this "
                        "engine (python scripts/build_hub_state.py)")
    if "players" not in v2:
        raise ViewError("the new hub's Players rows are not attached: they live in their own file since 4c2 "
                        "(output/hub_players.json; hub_v2.data.attach_players)")
    if "sched" not in v2 or "next_week" not in v2 or "teams" not in (v2.get("sched") or {}):
        raise ViewError("the payload's new-hub keys predate 5d2 (no Team > Schedule): rebuild it with this "
                        "engine (python scripts/build_hub_state.py)")
    if "roster_cols" not in v2 or "last" not in v2:
        raise ViewError("the payload's new-hub keys predate 4c2 (no roster columns): rebuild it with this "
                        "engine (python scripts/build_hub_state.py)")
    h = payload["header"]
    gen = datetime.fromisoformat(payload["generated_at"])
    words, stale = age_words(gen, now)
    teams_v2 = v2["teams"]
    order = v2["team_order"]
    # 4c3: pictures {manager: data URI} (team_pictures.data_uris, given by the page's builder):
    # a team with one shows it in its TeamMark, over the monogram
    pictures = pictures or {}
    # 5b (the first load): published, the page carries each picture's SMALL
    # copy inline (team_pictures.small_uris) and the full one as a lazy part
    # (publish.picture_files), opened with a team page; the preview, or a
    # build that cannot make the small copies (no Pillow), carries the full
    # pictures inline, as before
    inline_pics, big_pics = pictures, {}
    if mode == "publish" and pictures:
        from .. import team_pictures as _tp
        small = _tp.small_uris(pictures)
        if small is not None:
            inline_pics, big_pics = small, {m: u for m, u in pictures.items() if small.get(m) != u}
    # MC2: a manager's name opens his card when the run built it (else it stays plain)
    mgr = (v2.get("league") or {}).get("managers") or {}
    mcards = mgr.get("cards") or {}
    teams = {m: {"cls": team_cls(t["slot"]), "slot": t["slot"], "mono": t["mono"], "team": t["team"],
                 "manager": m, "href": f"#/teams/{m}", "odds_href": odds_href(m), "pic": m in pictures,
                 "mhref": f"#/manager/{m}" if m in mcards else ""}
             for m, t in teams_v2.items()}
    rosters = payload["rosters"]
    power = {r["manager"]: r for r in payload["power"]["rows"]}
    scale = v2["spark_scale"]

    def player(m, i):
        p = rosters[m]["players"][i]
        return p

    # ------------------------------------------------------------------ matchups
    cards = payload["matchups"]["cards"]
    views = {v["id"]: v for v in payload["matchup_views"]}
    bv2 = v2.get("bets") or {}                       # BT1
    mus = []
    for c, mv in zip(cards, v2["matchups"]):
        a, b = mv["a"], mv["b"]
        sides = []
        for s, m in (("a", a), ("b", b)):
            x = c[s]
            sides.append({"m": m, "team": teams[m], "name": x["team"], "manager": m,
                          "record": power[m]["record"], "now": x["now"], "proj": x["proj"], "win": x["win"],
                          "fav": mv["fav"] == s,
                          # MC1: the small label under the win bar, and vs proj's pill (None: no pill)
                          "wlab": mv["wlab"][s], "vsp": (mv["vsp"] or {}).get(s)})
        missing = [{"team": teams[r["m"]], "name": player(r["m"], r["i"])["name"],
                    "card": player(r["m"], r["i"]).get("card"), "chip": r["chip"], "sub": r["sub"]}
                   for r in mv["missing"]]
        sv = views[mv["views"]["sum"]]
        if "nights" not in mv or "timeline" not in mv:
            raise ViewError("the payload's matchups predate R1 (the Summary's night chart and timeline): rebuild "
                            "it (python scripts/build_hub_state.py)")
        mus.append({
            "id": mv["id"], "route": f"matchups/{mv['id']}", "href": f"#/matchups/{mv['id']}",
            "mgrs": f"{a}|{b}", "nights": mv["nights"], "timeline": early_look(mv["timeline"]),
            "ahead": ahead_view(mv.get("ahead"), teams),               # HD1
            "sides": sides, "bar_a": c["bar_a"],
            "bar_aria": f"Win chance: {mv['wlab']['a']}, {mv['wlab']['b']}",
            "spread": c["spread"], "total": c["total"], "moneyline": c["moneyline"],
            # BT1: the tiles' Bet links and the open-hours strip (v2 bets: None while bets are off)
            "bet": (dict(bv2["by"][mv["id"]], strip=bv2["text"]) if bv2.get("on") and mv["id"] in (bv2.get("by") or {}) else None),
            "note": mv["note"], "note_src": mv["note_src"], "clock": payload["matchups"]["clock"],
            "day": mv["day"],                                 # MC1: "N of M days played" under the win bar
            "title": f"{c['a']['team']} vs {c['b']['team']}", "sub": sv["sub"],
            "paras": sv["paras"],
            "starts": {"days": mv["starts"]["days"], "note": mv["starts"]["note"],
                       "rows": [{"team": teams[r["m"]], "total": r["total"], "cells": r["cells"]}
                                for r in mv["starts"]["rows"]]},
            "missing": missing,
            "win": win_chart(mv["win"], a, b, teams),
            "flow": flow_chart(mv["flow"], a, b, teams),
            "lines": mv["lines"], "box_id": mv["id"]})

    # ------------------------------------------------------------------ teams
    # TS2: Team > Stats -- each team page carries the seasons (and the run's
    # error, if Team > Stats failed); the parts themselves ride in vm["tstats"]
    # (rendered into encrypted parts by publish.stats_files, templates in the preview)
    tsd = v2.get("tstats") or {}
    ts_meta = {"seasons": list(tsd.get("seasons") or []), "current": tsd.get("current"),
               "error": tsd.get("error") if tsd else "the payload predates Team > Stats: rebuild it "
                                                     "(python scripts/build_hub_state.py)"}
    # FO1: Teams > Front office -- each team page says whether its part exists
    # (or the run's error); the models ride in vm["front"] (publish.front_files)
    fod = v2.get("front") or {}
    fo_meta = {"error": fod.get("error") if fod else None, "teams": set((fod.get("teams") or {}).keys())}
    team_pages = []
    for m in order:
        t, tv = teams[m], teams_v2[m]
        rb = rosters[m]
        sp = spark(tv["spark"]["values"], scale["max"])
        ex = tv["roster"]["extra"]
        rows = []
        for i, p in enumerate(rb["players"]):
            chips = [{"text": hub_words(x["text"]), "kind": x["kind"]} for x in p["tags"] if x["kind"] in ("out", "q", "il")]
            notes = [hub_words(x["text"]) for x in p["tags"] if x["kind"] not in ("out", "q", "il")]
            rows.append({"i": i, "name": p["name"], "card": p.get("card"), "meta": f"{p['pos']} \u00b7 {p['nba']}",
                         "chips": chips, "notes": notes, "in_il": p["in_il"],
                         "cells": {"fppg": p["fppg"], "gp": ex[i]["gp"], "proj": p["proj"], "next": ex[i]["next"],
                                   "l14": p["l14"], "gl": p["gl"], "keep": p["keep"]}})
        orders = dict(rb["orders"])
        orders.update(tv["roster"]["orders"])
        default = rb["default_order"]
        det = tv["roster"]["detail"]
        rc = v2["roster_cols"]
        for k in rc["keys"]:
            orders["d_" + k] = det["orders"][k]
        for i, r in enumerate(rows):
            vals = det["rows"][i]
            cells = []
            for k, txt in zip(rc["keys"], vals):
                c = {"k": k, "t": txt}
                if k == "ovr" and det["ovr_d"][i]:
                    c["d"] = det["ovr_d"][i]
                if k == "trend" and det["trend"][i]:
                    c["spark"] = spark(det["trend"][i]["values"], det["trend_max"])
                    c["aria"] = det["trend"][i]["aria"]
                cells.append(c)
            r["dcells"] = cells
        active = [rows[i] for i in orders[default] if not rows[i]["in_il"]]
        il = [rows[i] for i in orders[default] if rows[i]["in_il"]]
        keepers = [{"rank": tv["roster"]["keep_rank"][i], "name": rows[i]["name"], "card": rows[i]["card"],
                    "keep": rows[i]["cells"]["keep"], "w": tv["roster"]["keep_w"][i], "meta": rows[i]["meta"],
                    "out": False, "cut": n == len(tv["roster"]["keepers"])}
                   for n, i in enumerate(tv["roster"]["keepers"], 1)]
        n_keep = int(tv["roster"]["keep_line"])
        keep_all = [{"rank": tv["roster"]["keep_rank"][i], "name": rows[i]["name"], "card": rows[i]["card"],
                     "keep": rows[i]["cells"]["keep"], "w": tv["roster"]["keep_w"][i],
                     "meta": rows[i]["meta"] + (" \u00b7 IL slot" if rows[i]["in_il"] else ""),
                     "out": n > n_keep, "cut": n == n_keep} for n, i in enumerate(orders["keep"], 1)]
        from .market import part_marker, part_segs
        mweeks = {w["key"]: w for w in payload["moves"]["weeks"]}
        moves = []
        for ref in tv["moves"]:
            w = mweeks[ref["w"]]
            it = w["items"][ref["j"]]
            moves.append({"week": w["label"], "when": hub_words(f"{it['day']} {it['date']}"), "time": it["time"],
                          "who": it["who"], "parts": [dict(p, marker=part_marker(p), segs=part_segs(p)) for p in it["parts"]], "state": it["state"],
                          "note": hub_words(it["note"] or "")})
        kpi = tv["kpi"]
        team_pages.append({
            "m": m, "team": t, "route": f"teams/{m}", "sub": tv["sub"], "kpi": kpi, "spark": sp,
            # MC2: the header's manager name opens his card: the line after his name
            "msub": (tv["sub"][len(m) + 3:] if t.get("mhref") and tv["sub"].startswith(m + " \u00b7 ") else None),
            "spark_aria": tv["spark"]["aria"], "record": tv["record"], "odds": tv["odds"],
            "adds_left": tv["adds_left"], "injured": tv["injured"],
            "roster": {"active": active, "il": il, "orders": orders, "default": default,
                       "groups": rc["groups"], "cols": rc["cols"], "keys": rc["keys"],
                       "gs": {k: [g["key"] for g in rc["groups"] if k in g["cols"]] for k in rc["keys"]},
                       "why": rc["why"], "notes": rc["notes"]},
            "keepers": keepers, "keep_line": tv["roster"]["keep_line"],
            "keep_cut": f"{tv['roster']['keep_line']} keep next season", "keep_all": keep_all,
            "moves": moves, "note": rb["note"], "size": rb["size"], "stats": dict(ts_meta),
            "front": {"error": fo_meta["error"], "on": m in fo_meta["teams"]},        # FO1
            "sched2": {"weeks": v2["sched"]["weeks"], "open": v2["sched"]["open"], "note": v2["sched"]["note"],
                       "team": v2["sched"]["teams"][m]},
            "fit": v2["sched"]["teams"][m].get("fit"),                # PF1: Roster's positional-fit line
            "pending": [hub_words(j["text"]) for j in rb["pending"]],
            "status": team_status_view(payload, m)})          # V5: the header's status and its info tip

    # ------------------------------------------------------------------ home extras
    ranking = []
    for m in order:
        r = power[m]
        sp = spark(teams_v2[m]["spark"]["values"], scale["max"])
        ranking.append({"rank": r["rank"], "team": teams[m], "record": r["record"], "pf": r["pf"],
                        # R4: the odds and their change as every screen prints them (data.odds_view)
                        "odds": teams_v2[m]["odds"], "delta": teams_v2[m]["odds_move"]["t"],
                        "dir": teams_v2[m]["odds_move"]["dir"], "spark": sp,
                        "aria": teams_v2[m]["spark"]["aria"],
                        "status": team_status_view(payload, m)})     # V5: shown on Home once he set one
    # 5e (Nick, 11-22): the trade block left Home; Market > Block is its home
    def issue_attr(f):                                # an issue's link: the issue bar's, the timeline's (MS1)
        return (("data-issue", f) if mode == "publish" else
                ("data-href", archive_href + f.replace(".enc", ".html")))
    last = None
    if v2["last"] is not None:
        lw = v2["last"]
        lcards = []
        for c in lw["cards"]:
            sv = views[c["views"]["sum"]]
            lcards.append(final_card(c, teams, sub=sv["sub"], paras=sv["paras"], issue_attr=issue_attr))
        last = {"title": lw["title"], "note": lw["note"], "cards": lcards}
    # BX1: the box score (each matchup's parts, drawn by page_box) and the
    # week picker (this week, last week, and each earlier week's final cards)
    bxd = v2.get("box")
    box = ({"matchups": bxd.get("views") or {}, "grade_rule": bxd.get("grade_rule") or "",
            "error": bxd.get("error"), "refs": {}} if bxd is not None else
           {"matchups": {}, "grade_rule": "", "refs": {},
            "error": "the payload predates the box score: rebuild it (python scripts/build_hub_state.py)"})
    mweeks = None
    if bxd is not None and not bxd.get("error") and bxd.get("weeks"):
        mw_weeks = {}
        if last is not None:
            mw_weeks[str(lw["week"])] = {"list": dict(last, note=lw["note"]), "pages": []}
        for w, blk in (bxd.get("past") or {}).items():
            cards = [final_card(c, teams, sub=f"Week {w} \u00b7 final", paras=[], issue_attr=issue_attr)
                     for c in blk["cards"]]
            mw_weeks[w] = {"list": {"title": blk["title"], "cards": cards,
                                    "note": "How the week ended, and how its closing line did."},   # HC1 M3
                           "pages": cards}
        # BX2: the next two weeks, projected (their matchups; each opens a page whose
        # only pane is its Box score, every night a preview)
        for w, blk in (bxd.get("future") or {}).items():
            fcards = [future_card(x, teams, power, w, v2["sched"]["teams"]) for x in blk["matchups"]]
            mw_weeks[w] = {"kind": "future", "list": {"title": blk["title"], "cards": fcards,
                                                      "note": ""},
                           "pages": fcards}
        cur = next(x for x in bxd["weeks"] if x["state"] == "this week")
        lab = cur["label"].split(" \u00b7 ", 1)
        mweeks = {"current": cur["week"], "label_week": lab[0], "label_dates": lab[1] if len(lab) > 1 else "",
                  "label_state": "this week", "options": list(bxd["weeks"]), "weeks": mw_weeks, "refs": {}}
    grid3 = {"cols": v2["grid3"]["cols"], "note": v2["grid3"]["note"],
             "idle_label": v2["grid3"].get("idle_label"),                      # 5b: the Idle column
             "rows": [{"team": teams[r["m"]], "cells": r["cells"], "total": r.get("idle", "")}
                      for r in v2["grid3"]["rows"]]}

    # ------------------------------------------------------------------ the issue bar
    iss = v2["issue"]
    issue = None
    if iss is not None:
        issue = {"text": iss["text"], "attr": issue_attr(iss["file"])}

    placeholders = []                                 # every tab is built (4c4: League, the last)

    return {
        "mode": mode, "title": h["title"], "epoch": int(payload["generated_epoch_ms"]),
        "stale_hours": STALE_HOURS, "age": words, "stale": stale,
        "stale_text": STALE_TEXT % payload["generated_text"], "generated_text": payload["generated_text"],
        "mismatch": h.get("engine_mismatch"), "engine_note": h.get("engine_note"),
        "closing_note": h.get("closing_note"),
        "nba": h.get("nba") or {"text": "", "flags": [], "ok": True},        # 5a: the current header's NBA-report note
        "week_label": h["week_label"], "lock": h["lock"], "issue": issue,
        "line_text": v2["line_text"], "last": last,
        "tabs": [{"key": k, "label": lab, "href": f"#/{k}"} for k, lab in TABS],
        "matchups": mus, "clock": payload["matchups"]["clock"], "ranking": ranking,
        "rank_meta": f"{payload['power']['label']} \u00b7 by week",
        "teams": [teams[m] for m in order], "team_pages": team_pages, "grid3": grid3,
        "sched_cols": v2["sched_cols"], "sched_note": v2["sched_note"],
        "next_week": v2["next_week"],
        "home": home_view(v2.get("home"), teams, payload),
        "next_strips": {c["id"]: {s["m"]: v2["sched"]["teams"][s["m"]]["panes"][c["pane"]]["strip"]
                                  for s in (c["a"], c["b"])}
                        for c in ((v2["next_week"] or {}).get("cards") or []) if c.get("pane") is not None},
        "placeholders": placeholders, "odds_label": payload["power"]["label"],
        "players": players(payload, teams, cards=player_cards, base=base),
        "market": market(payload, teams),
        "managers": ({"order": [m for m in mgr["order"] if m in mcards],
                      "cards": {m: _with_pic(_known_cards(c, (payload.get("cards") or {}).get("players") or {}), teams)
                                for m, c in mcards.items()}} if mcards else None),
        "tstats": tsd or None,                      # TS2: the parts (side file), drawn by page_stats
        "front": fod or None,                       # FO1: the Front office models (side file), drawn by front_office
        "gm_url": gm_chat_url(),                    # the GM chat page (12-02): Home's row, the Front office's card
        "box": box, "mweeks": mweeks,               # BX1: the box score's parts and the week picker
        "league": dict(league(payload, teams, mode, archive_href),
                       history=league_history(payload, teams) if "league_history" in v2 else None),
        "pictures": [{"slot": teams_v2[m]["slot"], "uri": uri} for m, uri in sorted(inline_pics.items())
                     if m in teams_v2],
        "pictures_big": [{"slot": teams_v2[m]["slot"], "m": m, "uri": uri} for m, uri in sorted(big_pics.items())
                         if m in teams_v2],
        # R4 (rule A.6): shown once, at the bottom of League > Archive
        "engine_line": hub_words(f"Engine {payload['engine']['key']} \u00b7 actual points through "
                                 f"{payload['sources']['actuals_through']}")}


# =============================================================================
# Home: Last night . Tonight and Moves window (5e)
# =============================================================================

# LN1: Home's "Last night" row for a free agent: a grey mark, "Free agent" where
# the fantasy team goes (the page's .v2-hm-fa, tokens only)
FA_TEAM = {"cls": "v2-hm-fa", "mono": "FA", "team": "Free agent", "slot": "", "manager": ""}


def home_view(h: Optional[dict], teams: dict, payload: dict) -> dict:
    """The two cards, joined to teams and card routes. None (a payload from
    before 5e): each card says it couldn't update."""
    reg = (payload.get("cards") or {}).get("players") or {}

    def href(key):
        return f"#/players/{key}" if key and key in reg else ""
    if h is None:
        miss = {"error": "this run's payload predates the card"}
        return {"nightly": miss, "window": miss, "flags": None}
    out = {}
    n = h.get("nightly") or {"error": "not built"}
    if "error" not in n:
        # LN1: a free agent's row has no team: the grey FA mark (FA_TEAM)
        n = dict(n, last=dict(n["last"], best=[dict(x, team=teams[x["m"]] if x.get("m") else FA_TEAM,
                                                    href=href(x["card"]))
                                               for x in n["last"]["best"]]),
                 tonight=dict(n["tonight"], rows=[dict(r, team=teams[r["m"]],
                                                       out=[dict(o, href=href(o["card"])) for o in r["out"]])
                                                  for r in n["tonight"]["rows"]]))
    out["nightly"] = n
    w = h.get("window") or {"error": "not built"}
    if "error" not in w:
        w = dict(w, adds=[dict(x, team=teams[x["m"]]) for x in w["adds"]],
                 moves=[dict(x, team=teams[x["m"]], href=href(x["card"])) for x in w["moves"]],
                 blocked=[dict(x, team=teams[x["m"]], href=href(x["card"])) for x in w["blocked"]])
    out["window"] = w
    fl = h.get("flags")                    # HF1: None (a payload from before HF1): nothing shown
    if fl and "error" in fl:               # a soft failure: still only the commissioner sees it
        from ..data_loader import COMMISSIONER
        fl = dict(fl, viewer=str(COMMISSIONER))
    out["flags"] = fl
    return out


# =============================================================================
# Market (4c3)
# =============================================================================

def market(payload: dict, teams: dict) -> dict:
    """The Market tab from payload v2 market (modules/hub_v2/market.py):
    joins only -- a manager to his team (class, colour slot, route), a card
    key to its route when the card exists. Every printed value is a payload
    string."""
    import json as _json
    mk = payload["v2"].get("market")
    if mk is None:
        raise ViewError("the payload has no v2 market (built before 4c3): rebuild it with this engine "
                        "(python scripts/build_hub_state.py)")
    reg = (payload.get("cards") or {}).get("players") or {}

    def href(key):
        return f"#/players/{key}" if key and key in reg else ""

    def who(p):
        return dict(p, href=href(p.get("card")))
    a = mk["available"]
    av = dict(a, rows=[dict(r, href=href(r["card"])) for r in a["rows"]],
              orders_json=_json.dumps(a["orders"], separators=(",", ":")),
              default_rows=list(a["orders"][a["default"]]))
    # 5d2 s.4: each range's table, joined to Available's rows (card, sub, chips, filters)
    rg = mk.get("ranges")
    if rg is None:
        raise ViewError("the payload's Market predates 5d2 (no ranges): rebuild it with this engine "
                        "(python scripts/build_hub_state.py)")
    base_rows = {r["name"]: r for r in av["rows"]}
    for r in payload["free_agents"].get("range_rows") or []:          # 5e: a range's own best free agents
        if r["name"] not in base_rows:
            pos = [x for x in str(r["pos"]).replace(" ", "").split(",") if x]
            base_rows[r["name"]] = {"name": r["name"], "card": r.get("card") or "", "href": href(r.get("card")),
                                    "sub": f"{r['pos']} \u00b7 {r['nba']}", "chips": [dict(t, text=hub_words(t["text"])) for t in r.get("tags") or []],
                                    "h": "" if r.get("tags") else "1", "pos": " ".join(pos)}
    rtabs = []
    for x in rg["list"]:
        t = rg["avail"][x["key"]]
        rows = [dict(base_rows[r["name"]], cells=r["cells"], games=r["games"], fit=r["fit"],
                     light=r.get("light", ""), vu=r.get("vu")) for r in t["rows"]]
        rtabs.append(dict(x, weeks=t["weeks"], rows=rows, note=t["note"],
                          orders_json=_json.dumps(t["orders"], separators=(",", ":")),
                          default_rows=list(t["orders"]["pts"]),
                          stash={r["name"]: r for r in rg["stash"][x["key"]]}))
    av["ranges"] = {"tabs": rtabs, "default": rg["default"], "sorts": rg["sorts"]}
    st = dict(mk["stash"], rows=[dict(r, href=href(r["card"])) for r in mk["stash"]["rows"]],
              ranges=av["ranges"])
    bl = {"foot": mk["block"]["foot"],
          "cards": [dict(c, team=teams[c["m"]],
                         lists=[{"label": lst["label"], "players": [who(p) for p in lst["players"]]}
                                for lst in c["lists"]]) for c in mk["block"]["cards"]]}
    mv = dict(mk["moves"], teams=[teams[m] for m in mk["moves"]["teams"]],
              items=[dict(it, teams=[teams[m] for m in it["ms"]],
                          parts=[dict(p, segs=[dict(x, href=href(x.get("card"))) for x in p["segs"]])
                                 for p in it["parts"]]) for it in mk["moves"]["items"]])
    adv = None
    if mk["advice"] is not None:
        # AR1: one team per screen (hub_v2/advice_page.py): each team's view joined to its
        # team (class, colour, route), the other teams for its switch, and every name to his card
        a2 = mk["advice"]
        tvs = {}

        def joined(r):
            """A list's row, every name to his card. AP1: under "adds to use" as a cap the "1"
            list holds whole plans too, so either list's row is one move or a plan's "moves"."""
            if "moves" in r:
                return dict(r, moves=[dict(x, add=who(x["add"]), lines=[who(y) for y in x["lines"]])
                                      for x in r["moves"]])
            return dict(r, add=who(r["add"]), lines=[who(x) for x in r["lines"]])

        def named(r):
            return ([y for x in r["moves"] for y in [x["add"]] + list(x["lines"])] if "moves" in r
                    else [r["add"]] + list(r["lines"]))

        for m, tv in (a2.get("teams") or {}).items():
            panes = {}
            for k, p in tv["panes"].items():
                rows = [joined(r) for r in p["rows"]]
                packs = p.get("packs")
                if packs:                                   # AR4: each package's moves, every name to his card
                    packs = dict(packs, lists={kk: [joined(r) for r in rs] for kk, rs in packs["lists"].items()})
                panes[k] = dict(p, rows=rows, packs=packs)
            moves = {}
            for mid, mv_ in tv["moves"].items():
                moves[mid] = dict(mv_)
            # each move's players (the cards line): the rows that open it
            for p in panes.values():
                for r in p["rows"]:
                    moves[r["id"]]["players"] = named(r)
                for rs in ((p.get("packs") or {}).get("lists") or {}).values():
                    for r in rs:
                        moves[r["id"]]["players"] = named(r)
            tvs[m] = dict(tv, panes=panes, moves=moves, teamd=teams[m],
                          others=[{"m": o, "team": teams[o]["team"]} for o in a2["order"] if o != m])
        adv = dict(a2, teams=tvs)
    return {"segs": mk["segs"], "available": av, "stash": st, "advice": adv, "block": bl, "moves": mv}


# =============================================================================
# Players, the player card and Compare (4c1)
# =============================================================================

def player_groups(payload: dict, rows: list, cards: dict = None, base=None) -> dict:
    """5d2 s.3: the Players tab's Detailed groups (payload v2.players.groups,
    hub_v2/pcols.py), with the Career group from the player cards
    (pcols.career_cells: given at the page's build). Joins only: each
    group's columns, every row's cells in the table's default order, the
    orders as JSON, the Trend sparklines on one scale."""
    import json as _json
    from . import pcols
    pl = payload["v2"]["players"]
    g = pl.get("groups")
    if g is None:
        raise ViewError("the payload's Players rows predate 5d2 (no Detailed groups): rebuild it with this "
                        "engine (python scripts/build_hub_state.py)")
    car = pcols.career_cells(base, payload, cards)
    cells = dict(g["cells"])
    cells.update(car["cells"])
    cells["owners"] = car["owners"]
    orders = dict(g["orders"])
    orders.update(car["orders"])
    why = dict(g["why"])
    if cards is None:
        for k in ("seasons", "cfppg", "bestsea", "kept", "drafted", "owners"):
            why[k] = "The player cards are not built with this page (they come from the cards' history)"
    out = []
    order = pl["orders"][pl["default"]]["d"]
    for grp in g["groups"]:
        cols = grp["cols"]
        trs = []
        for i in order:
            r = rows[i]
            cs = []
            for k in cols:
                c = {"t": cells[k][i]}
                if k in pcols.VU_COLS:                  # 5e: one string per manager, the viewer's shown
                    c["vu"] = (g.get("vu") or {}).get(k, [None] * len(rows))[i]
                if k == "trend" and g["trend"][i]:
                    c["spark"] = spark(g["trend"][i]["values"], g["trend_max"])
                    c["aria"] = g["trend"][i]["aria"]
                cs.append(c)
            tr = {"r": r, "cells": cs}
            if grp["key"] == "box":
                tr["tot"] = [{"t": g["tot"][k][i]} if k in g["tot"] else {"t": cells[k][i]} for k in cols]
            trs.append(tr)
        out.append({"key": grp["key"], "label": grp["label"],
                    "cols": [{"k": k, "label": g["cols"][k]["label"], "num": g["cols"][k]["num"],
                              "vu": k in pcols.VU_COLS} for k in cols],
                    "rows": trs, "orders_json": _json.dumps(
                        {**{k: orders[k] for k in cols},
                         **{x: orders[x] for x in orders if x.split("@")[0] in cols and "@" in x}},
                        separators=(",", ":")),
                    "why": [{"label": g["cols"][k]["label"], "t": why[k]} for k in cols if k in why]})
    ranges = {k: v for k, v in (g.get("ranges") or {}).items() if v}
    return {"groups": out, "hidden": g["hidden"], "ranges": ranges}


def players(payload: dict, teams: dict, cards: dict = None, base=None) -> dict:
    """The Players screen, Compare's data and the pick list, from payload v2
    players (modules/hub_v2/players.py). Joins only: a row's team class, its
    card's route, the filters' labels. Every printed value is a payload string;
    Compare's winners are decided in the page from the integer order keys."""
    import json as _json
    v2 = payload["v2"]
    pl = v2["players"]
    rt = v2["ratings"]
    reg = (payload.get("cards") or {}).get("players") or {}
    rows = []
    for i, z in enumerate(pl["rows"]):
        key = z["key"] if z["key"] and z["key"] in reg else None
        slot = z["chip"]["slot"]
        rows.append({"i": i, "key": key, "name": z["name"], "href": f"#/players/{key}" if key else "",
                     "chip": {"text": z["chip"]["text"], "cls": team_cls(slot) if slot else "",
                              "team": z["chip"]["team"], "m": z["m"]},
                     "meta": z["meta"], "ovr": z["ovr"], "ovr_d": z["ovr_d"], "pot": z["pot"], "fppg": z["fppg"],
                     "dur": z.get("dur", "\u2014"), "prov": bool(z.get("prov")),
                     "next": z["next"], "chips": z["chips"], "kind": z["kind"],
                     "arch": (z.get("arch") or {}).get("label") or "",             # 4a4 s.3: only when on
                     "data": {"q": z["q"], "k": z["f"]["k"], "pos": " ".join(z["f"]["pos"]), "nba": z["f"]["nba"],
                              "age": z["f"]["age"], "h": z["f"]["h"]}})
    risers = None
    if pl["risers"] is not None:
        risers = [{"name": rows[r["i"]]["name"], "key": rows[r["i"]]["key"], "reason": r["reason"],
                   "ovr": r["ovr"], "d": r["d"]} for r in pl["risers"]]
    cmp = {"labels": [r["label"] for r in pl["cmp_rows"]], "keys": [r["key"] for r in pl["cmp_rows"]],
           "rows": {}}
    from .infotips import column
    for r in pl["cmp_rows"]:                         # 5d1 s.5: every Compare row has its definition
        column("compare", r["key"])
    for z, r in zip(pl["rows"], rows):
        if r["key"] is None:
            continue
        cmp["rows"][r["key"]] = {"name": z["name"], "team": z["chip"]["team"], "chip": z["chip"]["text"],
                                 "cls": r["chip"]["cls"], "ovr": z["ovr"],
                                 "ini": z["ini"], "cmp": z["cmp"], "fa": z["kind"] == "fa",
                                 "prov": bool(z.get("prov")),
                                 "arch": (z.get("arch") or {}).get("label") or "",
                                 "arch_preview": bool((z.get("arch") or {}).get("preview"))}
    f = pl["filters"]
    return {"rows": rows, "rows_default": [rows[i] for i in pl["orders"][pl["default"]]["d"]],
            "orders": pl["orders"], "orders_json": _json.dumps(pl["orders"], separators=(",", ":")),
            "default": pl["default"], "count": pl["count"], "who": pl["who"], "risers": risers,
            "filters": {"pos": [{"v": x, "t": x} for x in f["pos"]], "nba": [{"v": x, "t": x} for x in f["nba"]],
                        "age": [{"v": a["key"], "t": a["label"]} for a in f["age"]]},
            "error": rt["error"], "as_of": rt["as_of"], "change_note": rt["change_note"],
            "preview_arch": bool(rt.get("preview")),
            "cmp_json": _json.dumps(cmp, separators=(",", ":"), ensure_ascii=True),
            "pick": [r for r in rows if r["key"]],
            "detail": player_groups(payload, rows, cards=cards, base=base)}


# =============================================================================
# League (4c4)
# =============================================================================

def _spread_n(ys: List[float], gap: float = 12.0, lo: float = Y0, hi: float = Y1 - 2) -> List[float]:
    """End labels moved apart to at least `gap`, in their order, kept inside
    [lo, hi] (layout only: the labels' own strings are the engine's)."""
    idx = sorted(range(len(ys)), key=lambda i: ys[i])
    pos = [ys[i] for i in idx]
    for k in range(1, len(pos)):
        if pos[k] - pos[k - 1] < gap:
            pos[k] = pos[k - 1] + gap
    over = pos[-1] - hi if pos else 0
    if over > 0:
        pos = [p - over for p in pos]
        for k in range(len(pos) - 2, -1, -1):
            if pos[k + 1] - pos[k] < gap:
                pos[k] = pos[k + 1] - gap
    if pos and pos[0] < lo - gap:
        pos = [p + (lo - gap - pos[0]) for p in pos]
    out = [0.0] * len(ys)
    for k, i in enumerate(idx):
        out[i] = pos[k]
    return out


def title_chart(c: dict, teams: dict, order: list) -> dict:
    """The title-odds lines (one per manager, his slot class), 0-100% with the
    50% reference, direct end labels, a hollow marker per engine event (its
    words in the tooltip only), and one tap strip per run."""
    def Y(v):
        return Y1 - (Y1 - Y0) * v / 100.0
    pts = c["points"]
    xs = [X0 + (X1 - X0) * p["x"] for p in pts]
    grid = []
    for t in c["yticks"]:
        cls = "lh-c-base" if t["v"] == 0 else "lh-c-ref" if t["v"] == 50 else "lh-c-grid"
        grid.append({"cls": cls, "x1": _f(X0), "y1": _f(Y(t["v"])), "x2": _f(X1), "y2": _f(Y(t["v"]))})
    ylab = [{"x": _f(X0 - 4), "y": _f(Y(t["v"]) + 3), "t": t["t"], "anchor": "end"} for t in c["yticks"]]
    # a week tick too close to the right edge would run into the end labels: left out (layout only)
    xlab = [{"x": _f(x), "y": _f(Y1 + 16), "t": t, "anchor": "start"} for x, t in week_axis(
        [(X0 + (X1 - X0) * t["x"], t["w"]) for t in c["ticks"] if X0 + (X1 - X0) * t["x"] <= X1 - 16])]
    out = {"vb": f"0 0 {W} {H}", "aria": c["aria"], "grid": grid, "labels": ylab + xlab, "lines": [],
           "events": [], "ends": [], "hits": [], "empty": c["empty"], "dot": None,
           "readout0": {"head": "Tap a point for its run.", "body": c.get("begins") or ""}}
    if not pts:
        return out
    for m in order:
        out["lines"].append({"cls": team_cls(teams[m]["slot"]), "m": m,
                             "points": " ".join(f"{_f(x)},{_f(Y(p['vals'][m]))}" for x, p in zip(xs, pts)),
                             "proj": False})
    for e in c["events"]:
        i, m = e["i"], e["m"]
        tip = e["tip"]
        out["events"].append({"cx": _f(xs[i]), "cy": _f(Y(pts[i]["vals"][m])), "dir": e["dir"], "tip": tip, "m": m,
                              "label": " \u00b7 ".join(x for x in (tip["h"], tip["b"], tip.get("f", "")) if x)})
    last = pts[-1]
    ys = _spread_n([Y(last["vals"][m]) for m in order])
    out["ends"] = [{"cls": team_cls(teams[m]["slot"]), "x": _f(xs[-1] + 6), "y": _f(y + 4), "m": m,
                    "t": f"{m} {last['texts'][m]}"} for m, y in zip(order, ys)]
    for (lo, hi), p, x in zip(_strips(xs), pts, xs):
        out["hits"].append({"x": _f(lo), "y": _f(Y0 - 6), "w": _f(hi - lo), "h": _f(Y1 - Y0 + 12),
                            "cx": _f(x), "cy": "", "head": p["head"], "body": p["body"],
                            "label": f"{p['head']}: {p['body']}"})
    return out


STYLES = ("", "dash", "dot")     # 5d1 s.7: a second (third) player of one fantasy team: dashed (dotted)
LEAD_MIN = 3.0                   # an end label moved further than this from its line's end gets a leader line


def race_chart(c: dict, teams: dict, ytitle: str = "") -> dict:
    """An awards race (4c5): today's top 5's running measure by finished week,
    one line per player in his team's colour (a gap where he was outside a
    week's stored top 10), y from the engine's ticks, direct end labels, one
    tap strip per week (the readout: the week and every value). Layout only:
    every printed string is the engine's.
    5d1 s.7 (Nick, 11-20: five labels, three lines): every labelled series is
    drawn and every drawn series is labelled.
      - a run of ONE week (a player picked up last week, or back inside the
        top 10 for a week) is a dot, not an empty polyline;
      - two players of one fantasy team share his colour, so the second is
        dashed and the third dotted ("style"), and the end label carries the
        same style (italic for any but the first);
      - an end label the spacing moved away from its line's end gets a thin
        leader line ("lead") back to it;
      - ytitle names the axis (e.g. "PAR so far": the race's running measure,
        not odds)."""
    n = len(c["weeks"])
    lo, hi = float(c["ymin"]), float(c["ymax"])

    def Y(v):
        return Y1 - (Y1 - Y0) * (float(v) - lo) / ((hi - lo) or 1.0)
    xs = [X0 + (X1 - X0) * t["x"] for t in c["ticks"]]
    grid = [{"cls": "lh-c-base" if t["v"] == lo else "lh-c-grid", "x1": _f(X0), "y1": _f(Y(t["v"])), "x2": _f(X1),
             "y2": _f(Y(t["v"]))} for t in c["yticks"]]
    ylab = [{"x": _f(X0 - 4), "y": _f(Y(t["v"]) + 3), "t": t["t"], "anchor": "end"} for t in c["yticks"]]
    xlab = [{"x": _f(x), "y": _f(Y1 + 16), "t": t, "anchor": "start" if x == xs[0] else "end" if x == xs[-1] else
             "middle"} for x, t in week_axis(list(zip(xs, c["weeks"])))]
    out = {"vb": f"0 0 {W} {H}", "aria": c["aria"], "grid": grid, "labels": ylab + xlab, "lines": [],
           "events": [], "ends": [], "hits": [], "empty": "", "dot": None, "ytitle": ytitle,
           "readout0": {"head": (f"Tap a week for each player's {ytitle}." if ytitle
                                 else "Tap a week for its values."), "body": ""}}
    ends = []
    seen: dict = {}
    for sr in c["series"]:
        cls = team_cls(teams[sr["m"]]["slot"])
        k = seen.get(cls, 0)
        seen[cls] = k + 1
        style = STYLES[min(k, len(STYLES) - 1)]
        run: list = []

        def flush():
            if len(run) == 1:                        # one week: a dot, with its label
                x, y = run[0]
                out["lines"].append({"cls": cls, "points": f"{_f(x)},{_f(y)}", "proj": False, "style": style,
                                     "dot": {"cx": _f(x), "cy": _f(y)}})
            elif run:
                out["lines"].append({"cls": cls, "points": " ".join(f"{_f(x)},{_f(y)}" for x, y in run),
                                     "proj": False, "style": style})
        for x, v in zip(xs, sr["vals"]):
            if v is None:
                flush()
                run = []
                continue
            run.append((x, Y(v)))
        flush()
        last = max(i for i, v in enumerate(sr["vals"]) if v is not None)
        ends.append((cls, xs[last], Y(sr["vals"][last]), sr["end"], style))
    ys = _spread_n([e[2] for e in ends])
    for (cls, x, y0, t, style), y in zip(ends, ys):
        e = {"cls": cls, "x": _f(x + 6), "y": _f(y + 4), "t": t, "style": style}
        if abs(y - y0) > LEAD_MIN:
            e["lead"] = {"x1": _f(x + 1), "y1": _f(y0), "x2": _f(x + 5), "y2": _f(y)}
        out["ends"].append(e)
    for (a, b), pt, x in zip(_strips(xs), c["points"], xs):
        out["hits"].append({"x": _f(a), "y": _f(Y0 - 6), "w": _f(b - a), "h": _f(Y1 - Y0 + 12), "cx": _f(x),
                            "cy": "", "head": pt["head"], "body": pt["body"], "label": f"{pt['head']}: {pt['body']}"})
    return out


def awards_view(aw: dict, teams: dict, href, past: Optional[dict] = None) -> dict:
    """League > Awards (4c5): the races and Player of the Week with their
    joins (a manager to his team mark, a card key to its route) and each
    race chart's geometry. Every printed value is the engine's string.
    past (4c6): the side file's Past winners (v2.league_history.awards_past),
    joined into each award's card."""
    races = []
    for a in aw.get("races") or []:
        rows = [dict(r, team=teams.get(r["m"]), href=href(r["card"]) if r.get("card") else "",
                     sides=[dict(sd, team=teams.get(sd["m"]),
                                 players=[dict(x, href=href(x["card"])) for x in sd["players"]])
                            for sd in r.get("sides") or []])
                for r in a["rows"]]
        odds = a.get("odds")
        if odds:                                     # 4c6: MVP's odds block, its others and its chart
            odds = dict(odds, others=[dict(o, team=teams.get(o["m"]), href=href(o["card"]))
                                      for o in odds.get("others") or []],
                        geom=race_chart(odds["chart"], teams, "MVP chance") if odds.get("chart") else None)
        pa = ((past or {}).get("by_award") or {}).get(a["key"])
        if pa:                                       # 4c6: Past winners, with their team marks
            pa = dict(pa, rows=[dict(r, team=teams.get(r["m"]) if r["m"] else None,
                                     href=href(r["card"]) if r["card"] else "") for r in pa["rows"]])
        races.append(dict(a, rows=rows, odds=odds, past=pa,
                          geom=race_chart(a["chart"], teams, f"{a['unit']} so far") if a.get("chart") else None))
    potw = [dict(s, rows=[dict(r, team=teams.get(r["m"]), href=href(r["card"])) for r in s["rows"]])
            for s in aw["potw"]]
    # 4c7: the manager awards (this season live, with each one's Past winners)
    mpast = (past or {}).get("managers") or {}
    cur = {a["key"]: a for a in aw.get("managers") or []}
    mgr = []
    for k in list(cur) + [k for k in mpast if k not in cur]:
        a = cur.get(k) or {"key": k, "name": mpast[k]["name"], "info": "", "unit": "", "status": "",
                           "none": "", "rows": [], "meta": ""}
        pa = mpast.get(k)
        if pa:
            pa = dict(pa, rows=[dict(r, teams=[teams[m] for m in r["ms"] if m in teams]) for r in pa["rows"]])
        mgr.append(dict(a, rows=[dict(r, team=teams.get(r["m"])) for r in a["rows"]], past=pa))
    ppast = [dict(x, most=[dict(w, href=href(w["card"]), teams=[teams[m] for m in w["ms"] if m in teams])
                           for w in x["most"]],
                  best=None if x["best"] is None else dict(x["best"], href=href(x["best"]["card"]),
                                                          team=teams.get(x["best"]["m"])))
             for x in (past or {}).get("potw") or []]
    return dict(aw, races=races, potw=potw, past=past or {}, managers=mgr, potw_past=ppast)


def _with_pic(card: dict, teams: dict) -> dict:
    """MC2: the card's TeamMark draws the team's picture like every other mark
    (page._mono): its team carries the page's pic flag (reviewer, 11-25)."""
    t = teams.get(card["m"])
    card["team"] = dict(card["team"], pic=bool(t and t["pic"]))
    return card


def _known_cards(x, reg: dict):
    """MC2: a manager card with every player's card key kept only when the
    hub has that player's card (payload cards.players): a name with no card
    is printed plain (as the League tab's href() does)."""
    if isinstance(x, dict):
        return {k: (v if v in reg else None) if k == "card" else _known_cards(v, reg) for k, v in x.items()}
    if isinstance(x, list):
        return [_known_cards(v, reg) for v in x]
    return x


def league(payload: dict, teams: dict, mode: str, archive_href: str) -> dict:
    """The League tab from payload v2.league (modules/hub_v2/league.py): joins
    (a manager to his team mark, a card key to its route, an issue to how it
    opens) and the title chart's geometry. Every printed value is a payload
    string. The History chips' content is league_history(), built from the
    side file (v2.league_history) and, in publish mode, loaded on tap."""
    v2 = payload["v2"]
    lg = v2.get("league")
    if lg is None:
        raise ViewError("the payload has no v2 league (built before 4c4): rebuild it with this engine "
                        "(python scripts/build_hub_state.py)")
    reg = (payload.get("cards") or {}).get("players") or {}
    order = v2["team_order"]

    def href(key):
        return f"#/players/{key}" if key and key in reg else ""
    st = dict(lg["standings"], rows=[dict(r, team=teams[r["m"]]) for r in lg["standings"]["rows"]])
    pw = dict(lg["power"], weeks=[dict(w, rows=[dict(r, team=teams[r["m"]]) for r in w["rows"]])
                                  for w in lg["power"]["weeks"]])
    aw = awards_view(lg["awards"], teams, href, past=(v2.get("league_history") or {}).get("awards_past"))
    issues = []
    for i in lg["archive"]["issues"]:
        attr = ("data-issue", i["file"]) if mode == "publish" else ("data-href", archive_href + i["plain"])
        issues.append(dict(i, attr=attr))
    # HL1: the odds chart's toggle, [{"key", "label", "geom"}], the title's chart first
    from .league import RACES
    if "races" not in lg:
        raise ViewError("the payload's League tab predates HL1 (the odds chart's races): rebuild it "
                        "(python scripts/build_hub_state.py)")
    races = [{"key": k, "label": tab, "geom": title_chart(lg["chart"] if k == "title" else lg["races"][k], teams, order)}
             for k, tab, _w in RACES]
    return {"segs": lg["segs"], "standings": st, "chart": title_chart(lg["chart"], teams, order),
            "chart_note": lg["chart"]["note"], "races": races, "power": pw, "awards": aw,
            "money": money(lg.get("money"), teams),
            "archive": dict(lg["archive"], issues=issues), "chips": lg["chips"], "history": None, "parts": None}


def money(mv: Optional[dict], teams: dict) -> Optional[dict]:
    """MV1: League > Money (modules/hub_v2/money_view.py): each card and finish
    row joined to its manager's team mark. None: a payload built before MV1
    (the segment says so)."""
    if mv is None:
        return None
    fin = mv.get("finish")
    out = dict(mv, cards=[dict(c, team=teams[c["m"]]) for c in mv.get("cards") or []],
               finish=None if fin is None else dict(fin, rows=[dict(r, team=teams[r["m"]]) for r in fin["rows"]]))
    bv = mv.get("bets")                              # BT1: League > Money's bets, each manager joined to his mark
    if bv is not None:
        st = bv.get("settle")
        out["bets"] = dict(bv, nets=[dict(r, team=teams[r["m"]]) for r in bv.get("nets") or []],
                           season=[dict(mk, rows=[dict(r, team=teams[r["m"]]) for r in mk["rows"]]) for mk in bv.get("season") or []],
                           settle=None if not st else dict(st, rows=[dict(r, team=teams[r["m"]]) for r in st["rows"]],
                                                           pays=[dict(p, tfrom=teams[p["from"]], tto=teams[p["to"]]) for p in st["pays"]]))
    return out


def league_history(payload: dict, teams: dict) -> dict:
    """History's six chips from v2.league_history (the side file, put back by
    data.attach_players): joins only."""
    v2 = payload["v2"]
    h = v2.get("league_history")
    if h is None:
        raise ViewError("the new hub's League history is not attached: it lives in the side file "
                        "(output/hub_players.json; hub_v2.data.attach_players)")
    reg = (payload.get("cards") or {}).get("players") or {}

    def href(key):
        return f"#/players/{key}" if key and key in reg else ""
    # 5c: the row's "team" is the season's team NAME (league._season_team: the
    # name that team had that season); it stays a string under "season_team",
    # and "team" becomes the current team's dict (its mark). Printing "team"
    # printed the dict (Nick's phone, 11-20).
    ch = dict(h["champions"], rows=[dict(r, season_team=r["team"], team=teams.get(r["m"]) if r["m"] else None)
                                    for r in h["champions"]["rows"]])
    at = dict(h["alltime"], rows=[dict(r, team=teams[r["m"]]) for r in h["alltime"]["rows"]])
    tr0 = h["alltime"].get("trophy")                 # 4c7: the trophy case
    if tr0:
        at["trophy"] = dict(tr0, rows=[dict(r, team=teams[r["m"]]) for r in tr0["rows"]])
    hh = h["h2h"]
    grid = {ph: [dict(r, team=teams[r["m"]]) for r in rows] for ph, rows in hh["grid"].items()}
    h2 = dict(hh, cols=[teams[m] for m in hh["order"]], grid=grid,
              pairs={k: dict(v, ta=teams[v["a"]], tb=teams[v["b"]]) for k, v in hh["pairs"].items()})
    rc = dict(h["records"], groups=[dict(g, lists=[dict(lst, rows=[dict(r, href=href(r["card"]))
                                                                       for r in lst["rows"]])
                                                   for lst in g["lists"]]) for g in h["records"]["groups"]])
    dr = dict(h["draft"], seasons=[dict(s, rows=[dict(r, team=teams.get(r["m"]), href=href(r["card"]))
                                                 for r in s["rows"]]) for s in h["draft"]["seasons"]])
    tr = dict(h["trades"], items=[dict(it, teams=[teams[m] for m in it["ms"]],
                                       sides=[dict(sd, team=teams[sd["m"]],
                                                   gets=[dict(g, href=href(g["card"])) for g in sd["gets"]])
                                              for sd in it["sides"]]) for it in h["trades"]["items"]])
    return {"chips": h["chips"], "champions": ch, "alltime": at, "h2h": h2, "records": rc, "draft": dr,
            "trades": tr}
