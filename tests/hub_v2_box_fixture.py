"""BX1: a synthetic matchup box score for the made-up league (Marcus, Tyler,
Dana, Jordan; tests/test_hub_v2.py's teams). No real name anywhere.

season() -> a team_stats.Season of three weeks (7 and 8 finished, 9 in
    progress through Wed 12-02: the synthetic payload's "3 of 7 days
    banked"), every rostered player every day: ten starters at PG SG SF PF
    C C G F Util Util, two on the bench and one in an IL slot. Each player's
    team plays on a fixed pattern of days, so starters sit idle some nights
    (open seats: blunders when a bench player played) and a few miss games
    (is_injured: dead starts, starts lost, points lost).
inputs() -> box_score.Inputs over it: player_actuals' category lines that
    score exactly each game's points (but one corrected game in week 8),
    minutes, a projection per player and a reason for some missed games.
add_box(p) -> p with v2.box as data.box_soft makes it (the real
    box_score.week_views and box_parts.matchup_parts), week 7 in the week
    picker's past (final cards in data.final_cards' shape) and last week's
    cards given their Lines pane.
"""
from __future__ import annotations

from datetime import date, timedelta

MGRS = ["Marcus", "Tyler", "Dana", "Jordan"]
TEAMS = {"Marcus": "Glass Cannons", "Tyler": "Zone Defense", "Dana": "Pick & Roll Call", "Jordan": "Fast Break Bros"}
SEATS = (("PG", "PG"), ("SG", "SG"), ("SF", "SF"), ("PF", "PF"), ("C", "C"), ("C", "C"), ("G", "PG,SG"),
         ("F", "SF,PF"), ("Util", "SF"), ("Util", "C"))
ROLES = ("Guard", "Wing", "Big", "Point", "Shooter", "Forward", "Center", "Slasher", "Stretch", "Anchor")
BENCH = (("Bench", "PG,SG"), ("Sixth", "C"))
WEEKS = {7: (date(2026, 11, 16), 7), 8: (date(2026, 11, 23), 7), 9: (date(2026, 11, 30), 7)}
PAIRS = {7: [("Marcus", "Tyler"), ("Dana", "Jordan")], 8: [("Marcus", "Tyler"), ("Dana", "Jordan")],
         9: [("Marcus", "Tyler"), ("Dana", "Jordan")]}
LAST = "2026-12-02"
ORDER = ["FGM", "FGA", "FTM", "FTA", "3PTM", "PTS", "REB", "AST", "ST", "BLK", "TO"]
VALUES = [1.0, -0.45, 1.0, -0.75, 3.0, 0.5, 1.5, 2.0, 3.0, 3.0, -2.0]
CORRECTED = ("Tyler Guard", "2026-11-25", 2.0)        # (player, day, the logs' points over the line's)


def _roster(m):
    out = []
    for j, (slot, pos) in enumerate(SEATS):
        out.append((f"{m} {ROLES[j]}", slot, pos))
    for name, pos in BENCH:
        out.append((f"{m} {name}", "BN", pos))
    out.append((f"{m} Hurt", "IL", "PF"))
    return out


def _cats(seed: int) -> list:
    a = 4 + seed % 7
    t = min(a, seed % 4)
    c = 1 + seed % 5
    return [a, a + 3 + seed % 6, c, c + 1, t, 2 * a + t + c, 3 + seed % 9, 1 + seed % 6, seed % 3, (seed // 3) % 3,
            1 + seed % 4]


def _pts(cats: list) -> float:
    return round(sum(x * v for x, v in zip(cats, VALUES)), 2)


def plays(j: int, k: int, m_i: int) -> bool:
    """Whether player j's team plays on day k of the season's synthetic days."""
    return (j + k + m_i) % 4 != 0


def missed(name: str, d: str) -> bool:
    return (name, d) in {("Marcus Guard", "2026-11-17"), ("Marcus Guard", "2026-11-18"),
                         ("Tyler Center", "2026-11-24"), ("Dana Wing", "2026-12-01"),
                         ("Jordan Bench", "2026-11-26"), ("Marcus Big", "2026-12-02")}


def season():
    from modules import team_stats as ts, blunders as bl
    rows, cat_days, min_days = [], {}, {}
    weeks = {}
    k = 0
    for w, (d0, n) in WEEKS.items():
        dates = [(d0 + timedelta(days=i)).isoformat() for i in range(n)]
        sc = {}
        for d in dates:
            k += 1
            if d > LAST:
                continue
            for mi, m in enumerate(MGRS):
                for j, (name, slot, pos) in enumerate(_roster(m)):
                    had = plays(j, k, mi)
                    inj = had and missed(name, d)
                    fp = None
                    if had and not inj:
                        cats = _cats(j * 13 + k * 7 + mi * 5)
                        fp = _pts(cats)
                        cat_days.setdefault(name, {})[d] = cats
                        min_days.setdefault(name, {})[d] = 20 + (j * 3 + k) % 18
                        if (name, d) == CORRECTED[:2]:
                            fp = round(fp + CORRECTED[2], 2)
                    elif had:
                        fp = 0.0
                        cat_days.setdefault(name, {})[d] = [0] * 11
                        min_days.setdefault(name, {})[d] = 0
                    rows.append(ts.Row(season="2026-27", week=w, date=d, manager=m, player=name,
                                       positions=bl.parse_positions(pos), pos_str=pos, slot=bl.norm_slot(slot),
                                       had_game=had, is_injured=inj, fp=fp))
                    if had and not inj and slot not in ("BN", "IL"):
                        sc[m] = sc.get(m, 0.0) + fp
        fin = dates[-1] <= LAST
        weeks[w] = ts.Week(w, dates[0], dates[-1], PAIRS[w], {m: round(v, 2) for m, v in sc.items()} if fin else {},
                           fin, True)
    rows.sort(key=lambda r: (r.date, r.manager))
    S = ts.Season("2026-27", True, rows, weeks, 15, list(MGRS))
    S.value_of = lambda p, d: (30.0, "test value")
    return S, cat_days, min_days


def inputs():
    from modules import box_score as bx
    S, cat_days, min_days = season()
    players = {str(i): {"name": n, "days": {}, "cat_days": cat_days[n], "min_days": min_days.get(n, {})}
               for i, n in enumerate(sorted(cat_days))}
    by = {rec["name"]: rec for rec in players.values()}
    blob = {"cats": {"order": ORDER, "values": VALUES}, "players": players}
    proj = {n: 24.0 + (len(n) % 9) for n in by}
    reasons = {("Marcus Guard", "2026-11-17"): "Q", ("Marcus Guard", "2026-11-18"): "O",
               ("Dana Wing", "2026-12-01"): "rest"}
    return bx.Inputs(S=S, blob=blob, rec_of=by.get, projection=proj.get, cfg=bx.config(), last=LAST,
                     reasons=lambda p, d: reasons.get((p, d)),
                     # HL1: weeks 8 and 9 have first-tip projections on file; week 7 doesn't
                     week_projection=lambda w: ({"of": proj.get, "tip": True, "why": ""} if w >= 8 else
                                                {"of": proj.get, "tip": False, "why": "no pre-tip copy"}))


def lines_pane(i: int) -> dict:
    if i == 1:
        return {"rows": [], "note": "No closing line that week."}
    return {"rows": [{"label": "Spread", "value": "Marcus −64.0", "ctx": "Marcus covered: won by 158.0",
                      "close": "Marcus −64.0"},
                     {"label": "Total", "value": "3,160.0", "ctx": "Final total 3,246.0", "close": "3,160.0"},
                     {"label": "Moneyline", "value": "−178 / +178", "ctx": "At the close",
                      "close": "−178 / +178"},
                     {"label": "Win %", "value": "61.0%", "ctx": "Marcus at the close", "close": "61.0%"}],
            "note": "The close is the official line."}                      # HC1 M14: the engine's own


_BUILT: dict = {}


def _views(key_of: dict) -> tuple:
    """(views, grade rule, dist), built once per card registry (the synthetic
    payload is rebuilt by many tests: the box's own build is deterministic)."""
    import copy
    from modules import box_score as bx
    from modules.hub_v2 import box_parts as bp
    k = tuple(sorted(key_of.items()))
    if k not in _BUILT:
        I = inputs()
        views, raw = {}, {}
        for w in (7, 8, 9):
            for i, x in enumerate(bx.week_views(I, w)):
                mid = f"w{w}-{i}"
                raw[mid] = x                            # MC1, HL1: vs proj reads the box's own week views
                views[mid] = bp.matchup_parts(x, mid, team_of=TEAMS, card_of=key_of.get,
                                              values=dict(zip(ORDER, VALUES)), today="2026-12-03" if w == 9 else None)
        _BUILT[k] = (views, bp.grade_rule(I.cfg, [7]), bp.distribution({0: list(views.values())}), raw)
    return copy.deepcopy(_BUILT[k][:3]) + _BUILT[k][3:]


def projection():
    """The synthetic league's per-game projections (inputs()'s): MC1's
    stand-in for the first-tip PLAYERLIST."""
    return inputs().projection


def add_box(p: dict) -> dict:
    import test_hub_v2 as H
    reg = (p.get("cards") or {}).get("players") or {}
    key_of = {v["name"]: k for k, v in reg.items()}
    from modules.hub_v2 import data as v2data
    views, rule, dist, raw = _views(key_of)
    # MS1: last week's issue (week 8) is published: its own matchup summary, read from a made-up issue the
    # newsletter's renderer wrote; week 7's never was, so its Final paragraph stays
    import ms1_issue_fixture as IF
    from modules import hub_matchups as hm
    s8 = dict(hm.issue_summaries(IF.issue(8), IF.matchups(), TEAMS, 8), issue="8",
              file=p["newsletter"]["current"]["file"])
    for c in (p["v2"].get("last") or {}).get("cards") or []:
        c["timeline"] = [v2data.issue_item(s8, s8["by"][(c["a"], c["b"])], it["chips"]) if it["kind"] == "final"
                         else it for it in c["timeline"]]
    past_cards = []
    for i, (a, b) in enumerate(PAIRS[7]):
        past_cards.append({"id": f"w7-{i}", "a": a, "b": b, "score_a": "1,650.0", "score_b": "1,601.0",
                           "result": f"Final: {a} by 49.0", "line": "No closing line that week", "verdict": "",
                           "win_a": "100.0%", "win_b": "0.0%", "won": "a", "win": None,
                           "win_note": "No Win % chart that week (they start in Week 4).",     # HC1 M15
                           "vsp": v2data.week_pills(raw[f"w7-{i}"]),                  # HL1: None, as box_soft finds it
                           "flow": H._flow(a, b), "lines": {"rows": [], "note": "No closing line that week."},
                           # R1: the card family's strings (data.final_r1, the real path)
                           **H.synth_r1_final(a, b, "a", f"{a} +49.0", None, "", "", [
                               {"iso": (WEEKS[7][0] + timedelta(days=k)).isoformat(), "k": "b",
                                "a": 236.0 + k, "b": 229.0 + k} for k in range(7)], [
                               {"head": "Final", "text": f"{a} finished 49.0 ahead of {b}, 1,650.0 to 1,601.0.",
                                "night": "2026-11-22", "f": {"ba": 1650.0, "bb": 1601.0}},
                               {"head": "Monday's preview (newsletter line: x)", "text": "Too close to call.",
                                "line": f"{a} −20.0"}])})
    for i, c in enumerate((p["v2"].get("last") or {}).get("cards") or []):
        c["lines"] = lines_pane(i)
        c["vsp"] = next(v2data.week_pills(x) for x in raw.values() if x["week"]["week"] == 8 and x["a"] == c["a"])
        c["win_note"] = ""
    p["v2"]["box"] = {"error": None, "week": "9", "grade_rule": rule, "dist": dist, "views": views,
                      "past": {"7": {"title": "Week 7 · Nov 16–22", "cards": past_cards}},
                      "weeks": [{"week": "9", "label": "Week 9 · Nov 30–Dec 6", "state": "this week"},
                                {"week": "8", "label": "Week 8 · Nov 23–29", "state": "final"},
                                {"week": "7", "label": "Week 7 · Nov 16–22", "state": "final"}],
                      "seconds": 0.1}
    # MC1: vs proj's pills on this week's cards, by the real path (data.vsp_soft)
    v2data.vsp_soft(None, p["v2"], raw, {"team_of": TEAMS, "week": 9}, echo=lambda *_: None)
    return p
