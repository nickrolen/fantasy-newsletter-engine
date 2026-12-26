"""4b: the new hub's shell (modules/hub_v2; claude/HANDOFF_4B_HUB_SHELL_2026-11-14.md
s.6-7). Synthetic where the rule is logic -- a made-up league (the design
system's placeholder teams) -- and one real, unstubbed test that builds the
v2 preview from today's inputs (state-dependent like tests/test_hub.py's
`real`: it skips, with the reason, when they are not current)."""

import html as _html
import inspect
import json
import pickle
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

import league_state                                    # noqa: E402

from modules.hub_v2 import data as v2data, view, page, tokens, publish as v2pub, infotips

ROOT = Path(__file__).resolve().parents[1]
TZ = timezone(timedelta(hours=-8))
GEN = datetime(2026, 12, 2, 0, 5, tzinfo=TZ)
PASS = "fake test passphrase only, not real"
MGRS = ["Marcus", "Tyler", "Dana", "Jordan"]
TEAMS = {"Marcus": "Glass Cannons", "Tyler": "Zone Defense", "Dana": "Pick & Roll Call", "Jordan": "Fast Break Bros"}
SLOTS = {"Marcus": "blue", "Tyler": "teal", "Dana": "orange", "Jordan": "plum"}
DASH = "\u2014"


# =============================================================================
# a synthetic payload: every number a string, the v2 block as data.build makes it
# =============================================================================

def _players(m):
    names = [f"{m} Guard", f"{m} Wing", f"{m} Big", f"{m} Bench", f"{m} Hurt"]
    out = []
    for j, n in enumerate(names):
        hurt = j == 4
        q = j == 1
        tags = ([{"text": "IL slot", "kind": "il"}, {"text": "back 12-14", "kind": "il"}] if hurt else
                [{"text": "Q", "kind": "q"}] if q else [{"text": "since 11-09", "kind": "new"}] if j == 3 else [])
        out.append({"name": n, "pos": "PG,SG", "nba": "AAA", "fppg": f"{45 - j * 5}.{j}", "gp": 10 + j,
                    "proj": f"{44 - j * 4}.{j}", "l14": f"{43 - j * 3}.{j}", "gl": DASH if hurt else str(3 - j % 2),
                    "keep": f"{90 - j * 17}.0%", "keep_strong": j < 2, "in_il": hurt, "tags": tags,
                    "status": ({"source": "il_slot", "why": "IL slot"} if hurt else
                               {"source": "tag", "why": "Q tag, expected to miss ~0.6 of 3 games"} if q else
                               {"source": "healthy", "why": ""}),
                    "card": n.lower().replace(" ", "-")})
    return out


def _win():
    pts = []
    for i, (a, cause, ev) in enumerate([(55.0, "nightly", ""), (57.2, "Monday pre-tip", ""),
                                        (48.1, "tag update: Marcus Wing healthy\u2192Q", "Marcus Wing healthy\u2192Q"),
                                        (61.4, "nightly", ""), (64.0, "nightly", "")]):
        pts.append({"x": 0.05 + i * 0.12, "a": a, "b": 100 - a, "ta": v2data.chance1(a), "tb": v2data.chance1(100 - a),
                    "when": f"Tue Dec {i + 1}, 12:06 AM", "cause": cause, "event": ev})
    return {"points": pts, "ticks": [{"x": (i + 0.5) / 7, "t": d} for i, d in
                                     enumerate(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])],
            "yticks": [{"v": 0.0, "t": "0.0%"}, {"v": 50.0, "t": "50.0%"}, {"v": 100.0, "t": "100.0%"}],
            "aria": "Marcus's chance to beat Tyler through the week: 64.0% now.", "empty": ""}


def _flow(a, b):
    return {"n_days": 7, "nb": 3, "ticks": [{"i": i, "t": d} for i, d in
                                            enumerate(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])],
            "ymax": 2000.0, "yticks": [{"v": 0.0, "t": "0.0"}, {"v": 1000.0, "t": "1,000.0"}, {"v": 2000.0, "t": "2,000.0"}],
            "series": {a: {"banked": [0, 250, 500, 760], "exp": [760, 1000, 1200, 1400, 1612], "end": 1612,
                           "label": f"{a} 1,612", "kind": "exp."},
                       b: {"banked": [0, 240, 470, 700], "exp": [700, 950, 1150, 1350, 1548], "end": 1548,
                           "label": f"{b} 1,548", "kind": "exp."}},
            "tips": [f"Through Mon Nov {i + 23}: {a} 250, {b} 240" for i in range(7)],
            "aria": f"Points added up by day: {a} 760, {b} 700 banked."}


# S3 (11-30): the payload is built once per test process and every call gets
# its own copy (unpickled from the bytes of the first build), so a test may
# change its copy freely and no other test sees it: the master is bytes, which
# nothing can mutate. Building it took about 4 s (4-7 s on the VM) and over
# 100 tests build it; the fast tier's 8 s limit failed several on that alone.
_SYNTH = {}


def _il_step(m: str, player: str, to: str, day) -> dict:
    """HL1: one IL step in the moves feed, by the engine's own path
    (hub_moves.il_item, hub_cards' name cut)."""
    from modules import hub_cards, hub_moves
    it = {k: v for k, v in hub_moves.il_item({"day": day, "manager": m, "player": player, "to": to}).items() if k != "_ts"}
    for x in it["parts"]:
        x["segs"] = hub_cards.segments(x["text"], [(n, n.lower().replace(" ", "-")) for n in hub_cards.part_names(x)])
    return it


def synth_payload() -> dict:
    """The 4b synthetic payload, plus (4c1) its Players block by the real engine
    path, plus (4c2) the roster table's Detailed columns by the real engine path
    (roster.build), the grids' tooltips and last week, plus (4c3) the Market
    tab by the real engine path (market.build: tests/hub_v2_market_fixture.py).
    A fresh copy each call (S3: built once, _SYNTH)."""
    b = _SYNTH.get("payload")
    if b is None:
        import shared_build                     # the fast tier's limit does not charge the build
        with shared_build.timed():
            b = _SYNTH["payload"] = pickle.dumps(build_synth_payload(), protocol=pickle.HIGHEST_PROTOCOL)
    return pickle.loads(b)


def build_synth_payload() -> dict:
    """synth_payload(), built now (no cache): the real engine paths, every time."""
    import hub_v2_market_fixture as MF
    import hub_v2_league_fixture as LF
    import hub_v2_sched_fixture as SF
    import hub_v2_tstats_fixture as TF                  # TS2: Team > Stats, the made-up league's
    import hub_v2_box_fixture as BF                     # BX1: the box score and the week picker
    import hub_v2_preview_fixture as PF                 # BX2: the day preview, the upcoming weeks
    import hub_v2_pcard_fixture as CF                   # PC1: the player card's Schedule tab
    import hub_v2_glog_fixture as GF                    # PC2: the card's game log, seasons and every week
    return GF.add_card_log(CF.add_card_sched(PF.add_previews(BF.add_box(TF.add_tstats(SF.add_sched(LF.add_league(
        MF.add_market(add_synth_teams(add_synth_players(_synth_payload_4b()))))))))))


# R1: week 9's nights (Mon Nov 30 to Wed Dec 2 banked, Thu to Sun to come); each card's banked
# nights add up to its score (760-700, 690-720)
SYN_NIGHTS = {0: ([250.4, 240.1, 269.5], [230.2, 259.9, 209.9], [231.5, 244.0, 236.2, 198.7], [221.0, 251.3, 228.4, 207.5]),
              1: ([240.2, 209.9, 239.9], [279.7, 185.2, 255.1], [226.4, 248.8, 210.1, 199.3], [219.9, 233.0, 241.5, 188.0])}
# DEC1: the banked nights add up to the cards' one-decimal scores exactly (760.0-700.0, 690.0-720.0)
SYN_W9 = [date(2026, 11, 30) + timedelta(days=k) for k in range(7)]


def synth_r1_week(i: int, a: str, b: str, paras: list) -> dict:
    """R1: a this-week card's "nights" and "timeline" as data.build makes them
    (night_cells, timeline over the stored history, timeline_view)."""
    ba, bb, pa, pb = SYN_NIGHTS[i]
    left = (["8", "9", "", ""], ["5", "6", "", ""])
    nights = [{"iso": d.isoformat(), "k": "b", "a": ba[k], "b": bb[k]} for k, d in enumerate(SYN_W9[:3])]
    nights += [{"iso": d.isoformat(), "k": "p", "a": pa[k], "b": pb[k], "sa": left[0][k], "sb": left[1][k]}
               for k, d in enumerate(SYN_W9[3:])]
    hist = [{"head": "Tonight's update \u00b7 Tue 12-01", "night": "2026-11-30", "framing": "close",
             "text": f"{a} and {b} opened the week close: {a} won Monday by 20.0.",
             "f": {"ba": ba[0], "bb": bb[0], "wa": 58.0, "wb": 42.0, "pa": None, "pb": None}}]
    now = dict(paras[0], night="2026-12-01",
               f={"ba": ba[0] + ba[1], "bb": bb[0] + bb[1], "wa": 64.0 if i == 0 else 48.0,
                  "wb": 36.0 if i == 0 else 52.0, "pa": 58.0 if i == 0 else 49.0, "pb": 42.0 if i == 0 else 51.0})
    tl = v2data.timeline([now] + paras[1:], hist, "2026-12-02")
    return {"nights": v2data.night_cells(nights, a, b),
            "timeline": v2data.timeline_view(tl, a, b, ("17", "11") if i == 0 else ("11", "17"))}


def synth_r1_final(a: str, b: str, won: str, margin: str, close_win, close_spread: str, covered: str,
                   nights: list = None, paras: list = None) -> dict:
    """R1: a finished card's strings as data.final_cards makes them (final_r1,
    night_cells) and its timeline (last week's: data.build)."""
    out = {"margin": margin, "close_win": close_win, "close_spread": close_spread, "covered": covered,
           "r1": v2data.final_r1(a, b, won, margin, close_win, close_spread, covered),
           "nights": v2data.night_cells(list(nights or []), a, b)}
    if paras is not None:
        out["timeline"] = v2data.timeline_view(v2data.timeline(paras, [], ""), a, b, None)
    return out


def _synth_payload_4b() -> dict:
    rosters = {}
    for m in MGRS:
        ps = _players(m)
        n = len(ps)
        rosters[m] = {"manager": m, "team": TEAMS[m], "subtitle": f"{m} \u00b7 2-1 \u00b7 #1", "odds": "38.0%",
                      "odds_label": "Title odds", "adds": "1 of 3", "starts": "40 starts",
                      "size": "Active 4/15 \u00b7 IL 1/2", "players": ps,
                      "orders": {k: list(range(n)) for k in ("name", "fppg", "proj", "l14", "gl", "keep")},
                      "default_order": "proj", "pending": [],
                      "note": "FPPG and L14 are actual points per game. Keep is the chance he is one of your 5 keepers."}
    power_rows = [{"rank": str(i + 1), "manager": m, "team": TEAMS[m], "record": f"{3 - i % 3}-{i % 3}",
                   "odds": f"{40 - i * 8}.0%", "delta": ["\u25b2 6.0", "\u25bc 2.0", "\u2013 0.0", DASH][i],
                   "delta_dir": ["up", "down", "flat", "none"][i], "adds": "1 / 3", "adds_over": False,
                   "pf": f"7,{412 - i * 100}.0", "seed": "seed 1"} for i, m in enumerate(MGRS)]
    side = lambda m, now, proj, win: {"team": TEAMS[m], "manager": m, "now": now, "proj": proj, "win": win}
    cards = [{"a": side("Marcus", "760.0", "1,612.0", "64.0%"), "b": side("Tyler", "700.0", "1,548.0", "36.0%"),
              "bar_a": "64.0%", "spread": "Marcus \u221264.0", "total": "3,160.0", "moneyline": "\u2212178 / +178",
              "views": {"sum": "v-mu9-0-sum", "win": "v-mu9-0-win", "flow": "v-mu9-0-flow"}},
             {"a": side("Dana", "690.0", "1,500.0", "48.0%"), "b": side("Jordan", "720.0", "1,520.0", "52.0%"),
              "bar_a": "48.0%", "spread": "Jordan \u221220.0", "total": "3,020.0", "moneyline": "+110 / \u2212110",
              "views": {"sum": "v-mu9-1-sum", "win": "v-mu9-1-win", "flow": "v-mu9-1-flow"}}]
    views = []
    for i, c in enumerate(cards):
        views.append({"id": c["views"]["sum"], "back": "v-main", "back_label": "Hub",
                      "title": f"{c['a']['team']} vs {c['b']['team']}", "sub": "Week 9 \u00b7 Summary \u00b7 3 of 7 days banked",
                      "kind": "summary", "paras": [
                          {"head": "Tonight's update \u00b7 Wed 12-02",
                           "text": f"{c['a']['manager']} leads by 60.0, 760.0 to 700.0. The line gives 64.0%."},
                          {"head": "Monday's preview", "text": "A close one on paper."}]})
    teams = {}
    for i, m in enumerate(MGRS):
        ps = rosters[m]["players"]
        teams[m] = {
            "slot": SLOTS[m], "mono": v2data.monogram(TEAMS[m]), "team": TEAMS[m], "manager": m,
            "sub": f"{m} \u00b7 {power_rows[i]['record']} \u00b7 Power #{i + 1} \u00b7 {power_rows[i]['pf']} PF",
            "record": power_rows[i]["record"], "odds": f"{40 - i * 8}.0%",
            "odds_move": {"t": ["\u25b2 6.0", "\u25bc 2.0", "\u2013", DASH][i], "dir": power_rows[i]["delta_dir"]}, "injured": "2", "adds_left": "2",
            "kpi": {"odds": {"label": "Title odds", "value": f"{40 - i * 8}.0%", "ctx": "\u25b2 6.0 pts since the last run",
                             "dir": "up"},
                    "win": {"label": "This week", "value": "64.0%", "ctx": "to beat Tyler", "dir": ""},
                    "pf": {"label": "Points for", "value": power_rows[i]["pf"], "ctx": "1st of 4 \u00b7 +276.0 vs league avg",
                           "dir": ""},
                    "adds": {"label": "Adds left", "value": "2", "ctx": "of 3 \u00b7 resets Mon Dec 7", "dir": ""}},
            "spark": {"values": [22.0, 27.0, 32.0, 40.0 - i * 8], "texts": ["22.0%", "27.0%", "32.0%", f"{40 - i * 8}.0%"],
                      "labels": ["Wk 6", "Wk 7", "Wk 8", "Wk 9"],
                      "aria": "Title odds at the end of each week: Week 6 22.0%, Week 7 27.0%, Week 8 32.0%"},
            "roster": {"extra": [{"gp": str(p["gp"]), "next": DASH if p["in_il"] else "3"} for p in ps],
                       "orders": {"gp": list(range(len(ps))), "next": list(range(len(ps)))},
                       "keepers": [0, 1, 2], "keep_line": "3", "keep_rank": [f"#{j + 1}" for j in range(len(ps))],
                       "keep_w": [p["keep"] for p in ps]},
            "schedule": {"rows": [{"i": j, "cells": [{"n": "2", "b": 2}, {"n": "4", "b": 4}, {"n": "3", "b": 3}]}
                                  for j in range(len(ps))]},
            "moves": [{"w": "9", "j": 0}, {"w": "9", "j": 1}] if m == "Marcus" else
                     [{"w": "8", "j": 0}, {"w": "8", "j": 1}] if m == "Tyler" else []}
    mus = []
    for i, c in enumerate(cards):
        a, b = c["a"]["manager"], c["b"]["manager"]
        mus.append({"id": f"w9-{i}", "a": a, "b": b, "fav": "a" if i == 0 else "b",
                    "note": f"Starts left: {a} 17, {b} 11", "note_src": "starts", "views": c["views"],
                    "win": _win(), "flow": _flow(a, b),
                    "starts": {"days": [{"dow": "Thu", "day": "3"}, {"dow": "Fri", "day": "4"}],
                               "rows": [{"m": a, "total": "17", "cells": [{"n": "8", "b": 4}, {"n": "9", "b": 4}]},
                                        {"m": b, "total": "11", "cells": [{"n": "5", "b": 2}, {"n": "6", "b": 3}]}],
                               "note": "Darker = more starts. Tap a day for who starts."},     # HC1 M12
                    "missing": [{"m": a, "i": 4, "chip": {"text": "IL \u00b7 back Dec 14", "kind": "il"},
                                 "sub": f"{a} \u00b7 IL slot"},
                                {"m": a, "i": 1, "chip": {"text": "Q", "kind": "q"},
                                 "sub": f"{a} \u00b7 Q tag, expected to miss ~0.6 of 3 games"}],
                    "lines": {"rows": [{"label": "Spread", "value": c["spread"], "ctx": "Was Marcus \u221250.0 at the close",
                                        "close": "Marcus \u221250.0"},
                                       {"label": "Total", "value": c["total"], "ctx": "\u25b2 40.0 since the close",
                                        "close": "3,120.0"}],
                              "note": "The close is the official line."},
                    # MC1: the card's day line and win labels (data.day_line, data.win_labels's
                    # shape); "vsp" is the box score fixture's (data.vsp_soft, the real path)
                    "day": "3 of 7 days played",
                    "wlab": v2data.win_labels(c, {"win_prob_a": float(c["a"]["win"][:-1]),
                                                  "win_prob_b": float(c["b"]["win"][:-1])}, False),
                    "vsp": None,
                    # R1: the Summary's night chart and timeline (data.night_cells / timeline_view, the real
                    # formatters, on made-up nights that add up to the card's scores)
                    **synth_r1_week(i, a, b, views[i]["paras"])})
    v2 = {"schema": 1, "teams": teams, "team_order": MGRS,
          "spark_scale": {"max": 50.0, "top": "50.0%", "note": "Title odds at the end of each week, and now; 0\u201350%."},
          "grid3": {"cols": [{"label": "Wk 9", "sub": "rest"}, {"label": "Wk 10", "sub": ""}, {"label": "Wk 11", "sub": ""}],
                    "rows": [{"m": m, "cells": [{"n": "15" + ("\u2020" if j == 1 else ""), "b": 4 - j}, {"n": "45", "b": 2},
                                                {"n": "44", "b": 3}], "idle": str(j)}
                             for j, m in enumerate(MGRS)], "note": "Starts: games that fit a starting lineup.",
                    "idle_label": {"label": "Idle", "sub": "rest"}},
          "sched_cols": [{"label": "Wk 9", "sub": "rest"}, {"label": "Wk 10", "sub": ""}, {"label": "Wk 11", "sub": ""}],
          "sched_note": "Games he will play each week.", "matchups": mus,
          "issue": {"text": "Week 8 issue", "week": "8", "file": "week08-aaaaaaaaaaaa.enc"}}
    return {
        "schema": 1, "generated_at": GEN.isoformat(), "generated_epoch_ms": int(GEN.timestamp() * 1000),
        "generated_text": "Wed Dec 2, 12:05 AM Pacific", "league_day": "2026-12-02", "week": 9,
        "engine": {"commit": "abc1234", "dirty": False, "key": "abc1234"},
        "header": {"title": "League Hub", "week_label": "Week 9 \u00b7 Wed Dec 2",
                   "lock": {"locked": False, "text": "Lines lock at today's first tip, 4:00 PM Pacific.",
                            "short": "Lines lock 4:00 PM", "tip": True},
                   "line_text": "Line priced Wed Dec 2, 12:03 AM Pacific", "engine_mismatch": None, "engine_note": None},
        "matchups": {"clock": "3 of 7 game days played", "cards": cards,
                     "buttons": {"sum": "Summary", "win": "Win %", "flow": "Game flow"}, "last": None},
        "matchup_views": views,
        "power": {"kind": "title", "label": "Title odds", "rows": power_rows, "as_of": "x", "note": "n"},
        "rosters": rosters,
        "moves": {"weeks": [{"key": "8", "label": "Week 8 \u00b7 Nov 23\u201329", "used_note": "Adds used.",
                             "used": [{"manager": m, "text": f"{m} {4 if m == 'Tyler' else 1} of 3",
                                       "over": m == "Tyler"} for m in MGRS],
                             "items": [{"day": "Tue", "date": "11/24", "time": "9:00 AM", "who": "Tyler",
                                        "what": "added Tyler Guard", "note": "", "state": "Applied", "kind": "add",
                                        "parts": [{"kind": "add", "marker": "+", "text": "added Tyler Guard",
                                                   "segs": [{"t": "added "}, {"t": "Tyler Guard"}]}]},
                                       _il_step("Tyler", "Tyler Bench", "active", date(2026, 11, 23))]},
                            {"key": "9", "label": "Week 9 \u00b7 Nov 30\u2013Dec 6", "used_note": "Adds used.",
                             "used": [{"manager": m, "text": f"{m} {1 if m == 'Marcus' else 0} of 3", "over": False}
                                      for m in MGRS],
                             "items": [{"day": "Mon", "date": "11/30", "time": "6:11 AM", "who": "Marcus",
                                        "what": "added Free Guy", "note": "", "state": "Applied", "kind": "add",
                                        "parts": [{"kind": "add", "marker": "+", "text": "added Free Guy",
                                                   "segs": [{"t": "added "}, {"t": "Free Guy", "card": "free-guy"}]}]},
                                       _il_step("Marcus", "Marcus Hurt", "il", date(2026, 11, 30))]}],
                  "default": "9", "empty": "", "note": ""},
        # V5: every team's status (nobody set one here: tests/test_v5_team_status.py sets them)
        "team_status": {"teams": {m: {"status": "balanced", "label": "Balanced (not set)", "set": False, "since": None,
                                      "day": None} for m in MGRS},
                        "advice": {"win_now": "Advice weighs this week and next, plus the rest of this season's weeks "
                                              "and his title odds; only his top 4 by keep chance are protected from drops.",
                                   "balanced": "Advice as standard: this week and next, with a check that a move "
                                               "doesn't hurt his title odds.",
                                   "rebuild": "Advice weighs this week and next, with a check that a move doesn't hurt "
                                              "his title odds; his top 6 by keep chance (his keeper candidates) are "
                                              "never dropped."}},
        "trade_block": {"title": "Trade block", "link": "Trade block", "foot": "Text Nick to change your block.",
                        "cards": [{"manager": m, "team": TEAMS[m], "mode": {"text": "Selling" if m == "Jordan" else "Neutral",
                                                                         "kind": "neu"}, "mode_since": "",
                                   "lists": ([{"label": "On the block", "key": "block",
                                               "rows": [{"name": "Jordan Bench", "pos": "C", "nba": "BBB",
                                                         "since": "since 11-30", "since_day": "since Nov 30",
                                                         "card": "jordan-bench"}]}]
                                             if m == "Jordan" else []),
                                   "empty": "" if m == "Jordan" else "Nothing listed.",
                                   # R2a: the "looking for" line (hub_state.trade_block_view)
                                   "looking": "a guard who plays Mondays" if m == "Jordan" else "",
                                   "looking_since": "since Dec 1" if m == "Jordan" else ""} for m in MGRS]},
        "newsletter": {"current": {"week": "8", "label": "Week 8", "file": "week08-aaaaaaaaaaaa.enc", "size": "2.4 MB"},
                       "archive": [], "empty": "", "note": ""},
        "sources": {"actuals_through": "2026-12-01"},
        "v2": v2, "v2_error": None,
    }


# =============================================================================
# 4c1: the synthetic league's Players block, made by the REAL engine path
# (modules/hub_v2/players.build) on made-up inputs: a cache of daily lines
# that gives each roster row its own FPPG and L14, a ratings result, and a
# stand-in for the free agents' availability
# =============================================================================

SYN_YESTERDAY = (GEN - timedelta(days=1)).date()
SYN_FIRST = SYN_YESTERDAY - timedelta(days=29)
FA_NAME, FA_KEY = "Free Guy", "free-guy"
GRADE_KEYS = ["scoring", "shooting", "playmaking", "rebounding", "steals", "blocks", "efficiency", "consistency",
              "schedule"]                                   # 4a4 s.4: nine tiles
LETTERS = ["A+", "A", "B+", "B", "C+", "C", "D+", "D"]


def _syn_days(fppg: str, l14: str, gp: int) -> dict:
    """Every day from SYN_FIRST to SYN_YESTERDAY: 5 games in the last 14 days
    averaging l14, the rest before them, so the season averages fppg."""
    F, L = float(fppg), float(l14)
    days = [SYN_FIRST + timedelta(days=i) for i in range((SYN_YESTERDAY - SYN_FIRST).days + 1)]
    recent = [d for d in days if d > SYN_YESTERDAY - timedelta(days=14)]
    old = [d for d in days if d not in recent]
    out = {d.isoformat(): [0.0, 0] for d in days}
    for d in recent[:5]:
        out[d.isoformat()] = [round(L, 4), 1]
    per_old = (F * gp - 5 * L) / (gp - 5)
    for d in old[:gp - 5]:
        out[d.isoformat()] = [round(per_old, 4), 1]
    return out


class _FakeAv:
    team_dates = {"AAA": [SYN_FIRST + timedelta(days=i) for i in range(0, 40, 2)]}

    def playable(self, name, days):
        return list(days)[:3]


def synth_ratings(rosters: dict, previous: bool) -> dict:
    """A ratings result for the synthetic rostered players (ratings.rate's shape)."""
    players = {}
    k = 0
    for m in MGRS:
        for j, p in enumerate(rosters[m]["players"]):
            k += 1
            ovr = 95 - k * 2
            grades = {}
            for gi, g in enumerate(GRADE_KEYS):
                if j == 3 and g in GRADE_KEYS[:7]:
                    grades[g] = {"letter": None, "percentile": None, "value": None, "reason": "stats still loading"}
                else:
                    li = (k + gi) % 8
                    pct = [97.0, 88.0, 75.0, 55.0, 35.0, 20.0, 8.0, 2.0][li]
                    grades[g] = {"letter": LETTERS[li], "percentile": pct, "value": 9.0 if g == "schedule" else 1.0,
                                 "reason": None}
            players[p["name"]] = {
                "player": p["name"], "manager": m, "nba_team": "AAA", "ovr": ovr,
                "ovr_change": ({1: 3, 2: 2, 3: -1}.get(k, 0) if previous else None), "ovr_reason": None,
                "ovr_composite": 1000.0 - k, "pot": ovr + 1, "pot_reason": None, "pot_value": 80.0 - k,
                "components": {"level": 40.0 - k, "availability": 0.9 - k / 100.0, "games_remaining": 60 - k,
                               "game_sd": 10.0, "games": 10, "team_games": 12, "fppg": 40.0, "age": 25 + j},
                "grades": grades, "archetype_enabled": False, "dur": 70 + k, "dur_value": 0.7 + k / 100.0,
                # 4a4 s.3: ratings computes the archetype whatever the switch (a rookie under 5 games: none)
                "archetype": (None if j == 3 else {"key": "engine", "label": "Engine", "standouts": ["scoring", "playmaking"],
                                                   "tags": ["Efficient"], "skills": {}, "basis": "blend"}),
                "archetype_reason": ("2 games: labelled after 5 (no NBA history)" if j == 3 else None)}
    # 5b: the free agent is rated too (ratings.rate_free_agents' shape)
    fa_grades = {g: ({"letter": "B", "percentile": 60.0, "value": 9.0 if g == "schedule" else 1.0, "reason": None}
                     if gi % 2 == 0 else {"letter": None, "percentile": None, "value": None,
                                          "reason": "9 games: shows after 10"})
                 for gi, g in enumerate(GRADE_KEYS)}
    fas = {FA_NAME: {"player": FA_NAME, "manager": "", "nba_team": "AAA", "free_agent": True, "ovr": 71,
                     "ovr_change": 1 if previous else None, "ovr_reason": None, "ovr_composite": 400.0, "pot": 72,
                     "pot_reason": None, "pot_value": 60.0,
                     "components": {"level": 29.0, "availability": 0.9, "games_remaining": 55, "game_sd": 9.0,
                                    "games": 9, "team_games": 10, "fppg": 31.5, "age": 24, "unproven": True},
                     "grades": fa_grades, "archetype_enabled": False, "dur": 64, "dur_value": 0.6,
                     "archetype": {"key": "hawk", "label": "Ball Hawk", "standouts": ["steals"], "tags": [],
                                   "skills": {}, "basis": "blend"}, "archetype_reason": None}}
    return {"as_of": SYN_YESTERDAY.isoformat(), "season": "2026-27", "players": players, "free_agents": fas,
            "schedule_horizon": [GEN.date().isoformat(), (GEN.date() + timedelta(days=20)).isoformat()]}


def add_synth_players(p: dict, previous: bool = True) -> dict:
    """payload["v2"]["players"] and ["ratings"], by players.build on made-up inputs."""
    from modules.hub_v2 import players as v2players
    reg = {}
    for m in MGRS:
        for pl in p["rosters"][m]["players"]:
            reg[pl["card"]] = {"name": pl["name"], "kind": "rostered", "manager": m,
                               "status": [{"text": f"{TEAMS[m]} \u00b7 {m}", "kind": "own"}] + list(pl["tags"])}
    reg[FA_KEY] = {"name": FA_NAME, "kind": "free_agent", "manager": "",
                   "status": [{"text": "Free agent", "kind": "fa"}]}
    p["cards"] = {"players": dict(sorted(reg.items()))}
    blob = {"first_day": SYN_FIRST.isoformat(), "roster_names": {}, "players": {}}
    pid = 0
    for m in MGRS:
        for pl in p["rosters"][m]["players"]:
            pid += 1
            blob["roster_names"][pl["name"]] = pid
            blob["players"][str(pid)] = {"name": pl["name"], "days": _syn_days(pl["fppg"], pl["l14"], pl["gp"])}
    blob["players"]["999"] = {"name": FA_NAME, "days": _syn_days("31.5", "33.0", 9)}
    res = synth_ratings(p["rosters"], previous)
    prev = None
    if previous:
        both = {**res["players"], **res["free_agents"]}
        prev = {"as_of": (SYN_YESTERDAY - timedelta(days=7)).isoformat(), "season": "2026-27",
                "ovr": {n: r["ovr"] - (r["ovr_change"] or 0) for n, r in both.items()},
                "pot": {n: r["pot"] - 1 for n, r in both.items()},
                "versions": {"ovr": 2, "pot": 2, "dur": 1},       # 4a4: a line written after the switch
                "dur": {n: r["dur"] + (1 if i % 2 else 0) for i, (n, r) in enumerate(both.items())},
                "terms": {n: [r["components"]["level"] - (2.0 if i % 3 == 0 else 0.0),
                              r["components"]["availability"] - (0.1 if i % 3 == 1 else 0.0),
                              r["components"]["games_remaining"] + 3]
                          for i, (n, r) in enumerate(sorted(both.items()))},
                "fa": [FA_NAME]}
    av = _FakeAv()
    ctx = {"ratings": {"result": res, "error": None, "previous_line": prev},
           "actuals": blob, "yesterday": SYN_YESTERDAY, "av": av,
           "info": {FA_NAME: {"nba_team": "AAA"}},
           "next_days": [GEN.date() + timedelta(days=5 + i) for i in range(7)],
           "proj": {FA_NAME: {"player_position(s)": "SF,PF", "player_nba_team": "AAA", "age": 24}},
           "keeper_watch": {"players": [{"manager": m, "player_name": pl["name"], "age": 25 + j}
                                        for m in MGRS for j, pl in enumerate(p["rosters"][m]["players"])]},
           "tag_row": {}, "no_id": [], "fa_av": lambda names: av}
    p["v2"]["players"], p["v2"]["ratings"] = v2players.build(ROOT, p, ctx)
    return p


def render(p=None, mode="preview", now=None):
    """The page for p (default: synth_payload()). S3: the default page (no p,
    preview, the default now) is rendered once per test process; it is a
    string, so no test can change it for another."""
    if p is None and mode == "preview" and now is None:
        h = _SYNTH.get("preview")
        if h is None:
            p = synth_payload()
            import shared_build
            with shared_build.timed():
                h = _SYNTH["preview"] = _render(p, mode, now)
        return h
    return _render(p, mode, now)


def _render(p=None, mode="preview", now=None):
    p = p or synth_payload()
    if p.get("v2") is not None and "roster_cols" not in p["v2"] and "players" in p["v2"]:
        add_synth_teams(p)                  # a 4c1 test's own payload: the 4c2 keys by the same path
    if p.get("v2") is not None and "sched" not in p["v2"] and "teams" in p["v2"]:
        import hub_v2_sched_fixture as SF   # 5d2: Team > Schedule, Next week, by the real engine
        SF.add_sched(p)
    return page.render(view.build(p, mode=mode, now=now or GEN + timedelta(hours=2)))


def dyn_route(href: str) -> str:
    """The screen a hash opens (4c1: the player card and Compare are one screen
    each, filled by the script): the page script's own mapping. 5d1: a
    route's query (?hl=...) is not part of its screen."""
    href = href.split("?")[0]
    parts = href.split("/")
    if parts[0] == "league" and len(parts) > 1 and parts[1]:
        return "league"
    if parts[0] == "players" and len(parts) > 1 and parts[1]:
        if parts[1] == "compare":
            return "compare" if len(parts) > 3 and parts[3] else "compare-pick"
        return "player"
    if parts[0] == "manager" and len(parts) > 2:          # MC2: #/manager/<name>/<tab> is his card's screen
        return "/".join(parts[:2])
    if parts[0] == "teams" and len(parts) > 2 and parts[2] in ("stats", "front", "schedule", "roster", "keepers",
                                                                 "moves"):   # R2a: the page's own tabs; TS2's Stats tab,
        # FO1's Front office, PF1's Schedule on a day (Team > Roster's positional-fit line)
        return "/".join(parts[:2])
    if parts[0] == "matchups" and len(parts) > 1 and parts[1] == "week":  # BX1: the week picker
        return "matchups"
    if parts[0] == "market" and len(parts) > 1 and parts[1] == "advice":   # AR1: #/market/advice/<team>[/<goal>]
        return "market"                                   # (FO1's links; BX2's empty-seat link)
    if parts[0] == "matchups" and len(parts) > 2 and re.fullmatch(r"w\d+-\d+", parts[1]):   # BX1: a segment
        return "/".join(parts[:2])
    return href


ALL_CSS = page.LAYOUT_CSS + page.pp.CSS + page.pm.CSS + page.pl.CSS   # the renderer's own CSS (4c1: Players, the card, Compare; 4c3: Market; 4c4: League)
ALL_CSS += page.pmg.MGR_LINK_CSS + page.pmg.CSS   # MC2: the manager card (its CSS rides in each card's lazy part)
ALL_CSS += page.pm.WORTH_CSS                      # VTY2: a value's button and its math (rides in each range's part)
ALL_CSS += page.pbx.CSS                           # BX1: the box score and the week picker
ALL_CSS += page.pbx.PV_CSS                        # BX2: the day preview (rides in the box frames)
ALL_CSS += page.pl.page_money.MONEY_CSS           # MV1: League > Money (its CSS rides in its lazy part)
ALL_CSS += page.pst.CSS                           # TS2: Team > Stats
ALL_CSS += page.pfo.CSS + page.pfo.PAGE_CSS       # FO1: Teams > Front office (its CSS rides in each team's part)
ALL_CSS += page.pp.card_css(MGRS)                  # PC1: the player card (its CSS rides in the card index)


def visible_text(h: str) -> str:
    h = re.sub(r"<script.*?</script>", " ", h, flags=re.S)
    h = re.sub(r"<style.*?</style>", " ", h, flags=re.S)
    h = re.sub(r"<[^>]+>", " ", h)
    return _html.unescape(h)


def strings(o):
    if isinstance(o, dict):
        for v in o.values():
            yield from strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from strings(v)
    elif isinstance(o, str):
        yield o


# =============================================================================
# 7. structure
# =============================================================================

# ---- S3: the synthetic payload is built once and copied (synth_payload)

def test_each_synth_payload_is_its_own_copy():
    """A test may change its payload: the next caller gets the build untouched."""
    p = synth_payload()
    p["v2"]["s3_marker"] = "changed by a test"
    p["rosters"].clear()
    q = synth_payload()
    assert "s3_marker" not in q["v2"] and q["rosters"]
    assert q is not p and q == pickle.loads(_SYNTH["payload"])


@pytest.mark.slow   # two builds of the payload and of the page when it runs first (about 14 s on the VM)
def test_the_cached_synth_payload_is_a_fresh_build():
    """The guard against a build made under a test's patch landing in the cache
    (such a test must call build_synth_payload): the cached payload, and the
    cached page, equal ones built now."""
    synth_payload()
    fresh = build_synth_payload()
    assert fresh == pickle.loads(_SYNTH["payload"]), \
        "the cached synth_payload differs from a fresh build: a test built it under a patch"
    assert render() == _render(None)


def test_six_tabs_in_order_and_every_route_resolves():
    h = render()
    nav = re.search(r'<nav class="lh-tabbar".*?</nav>', h, re.S).group(0)
    assert re.findall(r'data-tab="(\w+)"', nav) == ["home", "matchups", "teams", "players", "market", "league"]
    routes = set(re.findall(r'data-route="([^"]+)"', h))
    for href in set(re.findall(r'href="#/([^"]*)"', h)):
        assert dyn_route(href) in routes, f"#/{href} has no screen"
    for m in MGRS:
        assert f"teams/{m}" in routes
    assert {"matchups/w9-0", "matchups/w9-1", "home", "matchups", "teams"} <= routes


def test_home_sections_are_in_page_map_order():
    h = render()
    home = re.search(r'data-route="home">(.*?)<section class="v2-screen"', h, re.S).group(1)
    # HD1 (Nick, 12-21): power rankings second, then Last night . Tonight; Moves window where the trade block was
    # R1 (Nick 12-11/12-12): Home's Teams card is gone
    assert re.findall(r'data-section="(\w+)"', home) == ["matchups", "power", "nightly", "window"]
    assert home.index("lh-issuebar") < home.index('data-section="matchups"')
    assert "Week 8 issue" in home                      # until 4d's headline


def test_no_placeholder_is_left():
    # 4c4: League, the last placeholder, is built: no tab says "Coming", and
    # nothing links the current page any more
    pv, pb = render(), render(mode="publish")
    for h in (pv, pb):
        assert view.PLACEHOLDER not in h and "hub_preview.html#" not in h


def test_player_names_carry_the_card_key_and_open_the_new_card():
    h = render()
    assert 'data-card="marcus-guard"' in h and 'data-card="jordan-bench"' in h and 'data-card="free-guy"' in h
    js = page.PAGE_JS
    # 4c1: a name opens the NEW card (#/players/<key>), never the old modal
    assert "function openCard(key){location.hash='#/players/'+key;}" in js
    assert "window.pcShow" not in js and "The hub has been updated: reload the page to open player cards." in js


def test_team_pages_are_my_teams_tab_roots():
    """R2a: a team page is My team's page (a tab root): the hub's header shows over it (the "I'm..." pick, the
    freshness line), so it carries no back bar and no data-detail; detail pages keep both."""
    h = render()
    for m in MGRS:
        sec = re.search(rf'data-route="teams/{m}" hidden>(.*?)</section>\s*(?:<section|</main>)', h, re.S)
        assert sec and "v2-topbar" not in sec.group(1)
    assert 'data-route="teams/Marcus" data-detail' not in h and 'data-detail="1"' in h


# =============================================================================
# the page displays; the engine computes
# =============================================================================

def test_every_number_on_the_page_is_a_payload_string():
    p = synth_payload()
    now = GEN + timedelta(hours=2)
    text = visible_text(page.render(view.build(p, mode="preview", now=now)))
    known = " ".join(strings(p)) + " " + " ".join(" ".join(infotips.TIPS[k]) for k in infotips.TIPS)
    from modules.hub_page import age_words, STALE_HOURS
    static = {str(STALE_HOURS), "10", "130"} | set(re.findall(r"\d+", age_words(GEN, now)[0]))
    for n in re.findall(r"\d+(?:[.,]\d+)*", text):
        assert n in known or n in static, f"{n!r} on the page is in no payload string"


def test_a_payload_string_is_printed_as_is():
    p = synth_payload()
    p["matchups"]["cards"][0]["total"] = "987,654.3"
    h = render(p)
    assert "987,654.3" in h


def test_roster_is_the_roster_alone():
    """Nick, 12-24: no tiles and no Likely keepers above the table; the Keepers tab keeps its full list."""
    h = render(synth_payload())
    panes = re.findall(r'<div class="v2-pane" data-pane-of="roster" hidden>(.*?)<div class="v2-pane" data-pane-of="schedule"',
                       h, re.S)
    assert len(panes) == 4
    for x in panes:
        assert x.startswith('<section class="lh-card lh-card--flush v2-rtwrap" data-section="roster"')
        assert x.count("<section") == 1 and "lh-kpis" not in x and "v2-keep" not in x
    assert "Likely keepers" not in h and h.count('data-section="keep-all"') == 4


def test_the_renderer_does_no_arithmetic():
    src = "".join(inspect.getsource(f) for f in (page.render, page._matchup_card, page._team_card, page._ranking,
                                                 page._nightly, page._window, page._roster, page._keep_bars, page._team_page,
                                                 page._matchup_page, page._chart, page._heat, page._spark))
    for banned in ("round", "float", "sum", "sorted", "max", "min", "int"):
        assert not re.search(rf"\b{banned}\(", src), f"the renderer calls {banned}("
    # the page's script reorders by the payload's orders and never compares values
    assert ".sort(" not in page.PAGE_JS


def test_a_payload_without_v2_raises_with_the_runs_error():
    p = synth_payload()
    p["v2"], p["v2_error"] = None, {"stage": "v2", "error": "V2Error: boom"}
    with pytest.raises(view.ViewError, match="boom"):
        view.build(p, mode="preview", now=GEN)
    p.pop("v2"), p.pop("v2_error")
    with pytest.raises(view.ViewError, match="rebuild"):
        view.build(p, mode="preview", now=GEN)


def test_freshness_and_the_stale_banner():
    h = render(now=GEN + timedelta(hours=35))
    assert 'id="stale" role="status" hidden' in h and "35 hours ago" in h
    h = render(now=GEN + timedelta(hours=37))
    assert 'id="stale" role="status">' in h and "not run since Wed Dec 2, 12:05 AM Pacific" in h


# =============================================================================
# lore never reaches it
# =============================================================================

def test_a_lore_tag_in_a_payload_string_never_reaches_the_page():
    p = synth_payload()
    p["v2"]["matchups"][0]["note"] = "A note <!-- lore:phase-x --> here."
    p["matchup_views"][0]["paras"][0]["text"] = "Text <!-- lore:phase-y -->."
    h = render(p)
    assert "lore:" not in h and "phase-x" not in h and "phase-y" not in h


TERMS = ["Marcus", "Tyler", "Glass Cannons", "Zone Defense", "Marcus Guard", "Jordan Bench", "<!-- lore:", "phase-x"]


def _archive(tmp_path):
    from modules import hub_archive
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "STATE_MANIFEST.json").write_bytes((ROOT / "config" / "STATE_MANIFEST.json").read_bytes())
    (tmp_path / "output").mkdir(exist_ok=True)
    (tmp_path / "output" / "WEEK8_NEWSLETTER.html").write_bytes(b"<html>Glass Cannons won</html>")
    return hub_archive.archive_issue(tmp_path, 8, avoid=TERMS, now=GEN)["entry"]


def test_the_publish_mode_file_holds_only_ciphertext_and_round_trips(tmp_path):
    e = _archive(tmp_path)
    p = synth_payload()
    p["v2"]["issue"]["file"] = e["enc"]
    out = tmp_path / "_to_delete" / "4b" / "publish"
    rep = v2pub.build(tmp_path, p, PASS, salt=b"\x01" * 16, out_dir=out, iterations=1000, terms=TERMS, now=GEN)
    # 4c4: beside index.html, only League's History chips, each an encrypted part file (4c5: + Awards);
    # 5a: and the archive's issues, byte for byte, as the current hub publishes them; 5b: + the
    # title-odds chart, Moves' older weeks, and the lazy screens (team pages, last week's matchups)
    n_screens = len(p["v2"]["teams"]) + len((p["v2"].get("last") or {}).get("cards") or []) \
        + len(p["v2"]["matchups"]) \
        + len((p["v2"].get("next_week") or {}).get("cards") or []) \
        + len(((p["v2"]["league"].get("managers") or {}).get("cards")) or {})   # 5d2: next week's previews; MC2: the cards
    assert len(rep["screen_parts"]) == n_screens and "odds" in rep["league_parts"]["bytes"]
    n_seasons = sum(1 for k in rep["league_parts"]["bytes"] if ":" in k)     # 5d1 s.8: past seasons' parts
    fonts = [f for f in rep["files"] if f.startswith("fonts/")]          # HUB-C: the font files and their licence
    assert len(fonts) == 5 and "fonts/OFL.txt" in fonts
    rep["files"] = [f for f in rep["files"] if not f.startswith("fonts/")]
    assert rep["files"][0] == "index.html" and len(rep["files"]) == (
        9 + 1 + 1 + 2 + n_screens + len(rep["market_parts"]) + len(rep["picture_parts"]) + n_seasons   # MV1: + Money; HL1: + the Playoffs and Cup odds charts
        + ("finish" in rep["league_parts"]["bytes"])                    # 12-08: the finish card under the chart
        + len(rep["players_parts"]) + len(rep["market_range_parts"])    # 5d2: Players groups, Market ranges
        + len(rep["advice_team_parts"])                                 # AR1: each team's Advice page
        + rep["stats_parts"]["files"]                                   # TS2: Team > Stats' frames and chips
        + rep["box_parts"]["files"]                                     # BX1: the box score and the past weeks
        + len(rep["compare_parts"]) + 1)                                # HUB-C5: Compare's parts, the definitions
    assert rep["compare_parts"] and rep["coldefs_part"]
    assert rep["files"][1] == f"issues/{e['enc']}"
    assert (out / "issues" / e["enc"]).read_bytes() == (tmp_path / "output" / "hub_archive" / e["enc"]).read_bytes()
    assert all(re.fullmatch(r"parts/[0-9a-f]{16}\.enc", f) for f in rep["files"][2:])
    sh = (out / "index.html").read_text(encoding="utf-8")
    from modules import hub_publish
    assert hub_publish.scan_dir(out, TERMS)["hits"] == {}
    assert "font-src data:" in sh and "DecompressionStream('gzip')" in sh
    bundle = json.loads(re.search(r'id="hub-bundle">(.*?)</script>', sh, re.S).group(1))
    assert bundle["z"] == "gzip"
    inner = v2pub.open_inner(PASS, bundle)
    assert "Glass Cannons" in inner["page"] and f'data-issue="{e["enc"]}"' in inner["page"]
    assert e["enc"] in inner["issues"]
    assert hub_publish.hits(inner["page"].encode(), TERMS)          # the negative control


def test_publish_refuses_the_live_publish_directory(tmp_path):
    with pytest.raises(v2pub.V2PublishError, match="hub_publish"):
        v2pub.build(tmp_path, synth_payload(), PASS, salt=b"\x01" * 16, out_dir=tmp_path / "output" / "hub_publish",
                    iterations=1000, terms=TERMS, now=GEN)


def test_the_current_shell_is_untouched():
    # 5a: the v2 shell is built in hub_page (SHELL_JS_V2), not patched; the
    # current one is byte for byte as before (tests/test_hub_switch.py pins its hash)
    from modules import hub_page
    s = hub_page.shell_html('{"v":1}')
    assert "font-src" not in s and "B.z!=='gzip'" not in s and hub_page.OLD_BROWSER_TEXT not in s
    s2 = hub_page.shell_html('{"v":1}', "v2")
    assert "font-src data:" in s2 and "B.z!=='gzip'" in s2 and hub_page.OLD_BROWSER_TEXT in s2


# =============================================================================
# one source for every value: the token check
# =============================================================================

def test_the_renderers_own_css_has_no_hex_and_no_px():
    css = ALL_CSS
    assert not re.search(r"#[0-9A-Fa-f]{3,8}\b", css), "a hex colour in the renderer's CSS"
    assert not re.search(r"\d(?:\.\d+)?px", css), "a px literal in the renderer's CSS"
    assert not re.search(r"\d(?:\.\d+)?px", page.render.__doc__ or "")


def test_every_var_resolves_to_a_token_and_media_queries_come_from_tokens():
    vals = tokens.values()
    whole = tokens.css(ALL_CSS)
    for name in set(re.findall(r"var\(--([a-z0-9-]+)", ALL_CSS + tokens.BUNDLE.read_text(encoding="utf-8"))):
        assert name in vals or name in ("team", "team-tint", "team-ink", "g", "g-tint", "s", "n", "y"), name
    assert "{{" not in whole
    assert f"@media (min-width:{vals['bp-wide']})" in whole and f"@media (min-width:{vals['bp-mid']})" in whole
    with pytest.raises(tokens.TokenError):
        tokens.fill("@media (min-width:{{no-such-token}}){}")


def test_bundle_css_is_appended_unchanged_but_its_fonts():
    whole = tokens.css("")
    raw = tokens.BUNDLE.read_text(encoding="utf-8")
    stripped = re.sub(r"url\(\.\./fonts/[^)]+\)", "URL", raw)
    got = re.sub(r"url\(data:font/woff2;base64,[^)]+\)", "URL", whole)
    assert stripped in got
    assert "../fonts/" not in whole


def test_the_page_is_offline():
    from modules.hub_v2.data import gm_chat_url
    gm = gm_chat_url()
    for h in (render(), render(mode="publish")):
        if gm:   # the one web address: Home's link to the GM chat's own page (12-02), a link, never a load
            assert h.count(f'href="{gm}"') == 1
            h = h.replace(f'href="{gm}"', 'href=""')
        # WR1: the one read off the page: when the hub was last checked (a time in a release's notes)
        live = "fetch('https://api.github.com/repos/nickrolen/newsletter-hub/releases/tags/live-check'"
        assert h.count(live) == 1
        h = h.replace(live, "fetch(''")
        assert "http://" not in h and "https://" not in h
        assert not [u for u in re.findall(r"url\(([^)]*)\)", h) if not u.startswith("data:")]
        assert not re.search(r"\bsrc=\"(?!data:)", h)


# =============================================================================
# accessibility
# =============================================================================

INTERACTIVE = re.compile(r"<(a|button)\b([^>]*)>|<(rect|span|div)\b([^>]*\b(?:role=\"button\"|tabindex=)[^>]*)>")


def _classes(attrs: str) -> set:
    m = re.search(r'class="([^"]*)"', attrs)
    return set(m.group(1).split()) if m else set()


def tap_violations(h: str) -> list:
    """Interactive elements with neither a tap class nor a tap parent."""
    body = re.search(r"<body>(.*)</body>", h, re.S).group(1)
    body = re.sub(r"<script.*?</script>", "", body, flags=re.S)
    # every interactive element: a tap class of its own, or a tap parent
    stack, bad = [], []
    for m in re.finditer(r"<(/?)([a-z0-9]+)\b([^>]*?)(/?)>", body):
        close, tag, attrs, selfclose = m.groups()
        if close:
            while stack and stack[-1][0] != tag:
                stack.pop()
            if stack:
                stack.pop()
            continue
        cls = _classes(attrs)
        inter = tag in ("a", "button") or 'role="button"' in attrs or "tabindex=" in attrs
        if inter and not (cls & set(page.TAP_CLASSES)) and not any(c & set(page.TAP_PARENTS) for _t, c in stack):
            bad.append((tag, sorted(cls)))
        if not selfclose and tag not in ("input", "br", "img", "meta", "line", "circle", "polyline", "path", "rect"):
            stack.append((tag, cls))
    return bad


def test_every_tap_target_is_at_least_44px():
    bad = tap_violations(render())
    assert not bad, f"interactive elements without a 44px tap class: {bad[:5]}"
    # and each tap class's CSS gives the height
    css = tokens.css(ALL_CSS)
    for c in page.TAP_CLASSES:
        if c == "lh-c-hit":
            continue                      # the design's chart strips: full plot height (README LineChart)
        if c == "v2-ev-hit":              # 4c2: a chart marker's tap circle, 44 across (r 22); since 12-02
            rs = set(re.findall(r'<circle class="v2-ev-hit"[^>]*\br="(\d+)"', render()))   # no chart draws one
            assert rs <= {"22"}
            continue
        rules = re.findall(rf"\.{re.escape(c)}(?:[\w:\-\[\]=\"]*)\s*\{{([^}}]*)\}}", css)
        ok = any(re.search(r"(min-)?height:\s*var\(--(tap-min|row-min)\)", r) for r in rules) or c == "lh-card"
        assert ok, f".{c} sets no tap-min height"
    for parent in page.TAP_PARENTS:
        assert re.search(rf"\.{parent}[^{{]*(?:a|button)[^{{]*\{{[^}}]*(min-(?:height|width):\s*var\(--tap-min\)|inset)", css), parent


def test_no_text_under_10px():
    css = tokens.css(ALL_CSS)
    vals = tokens.values()
    for m in re.findall(r"font-size:\s*([^;}]+)", css):
        m = m.strip()
        if m.endswith("px"):
            assert float(m[:-2]) >= 10, m
        elif m.startswith("var(--"):
            v = vals[m[6:-1]]
            assert float(v.replace("px", "")) >= 10, (m, v)
        elif m.startswith("calc(var(--s)"):
            pass                                        # the monogram: 0.36 x its size (>= 28px)
        elif re.fullmatch(r"calc\(var\(--[a-z0-9-]+\) \* [0-9.]+\)", m):     # FO2: a token scaled (the hero number)
            t, k = re.fullmatch(r"calc\(var\(--([a-z0-9-]+)\) \* ([0-9.]+)\)", m).groups()
            assert float(vals[t].replace("px", "")) * float(k) >= 10, (m, vals[t])
        elif re.fullmatch(r"max\(var\(--[a-z0-9-]+\),min\(var\(--[a-z0-9-]+\),[0-9.]+vw\)\)", m):   # FX6 (E26): a floor
            assert float(vals[re.match(r"max\(var\(--([a-z0-9-]+)\)", m).group(1)].replace("px", "")) >= 10, m
        else:
            assert m in ("inherit",), m


def test_every_chart_has_an_aria_label_and_nothing_is_hover_only():
    h = render()
    svgs = re.findall(r"<svg\b([^>]*)>", h)
    charts = [a for a in svgs if re.search(r'class="lh-(chart|spark)', a)]
    assert len(charts) >= 4
    for a in charts:
        assert re.search(r'aria-label="[^"]{10,}"', a), a
    css = tokens.css(ALL_CSS)
    assert ":hover" not in css
    assert not re.search(r"mouseover|mouseenter|mouseleave", page.PAGE_JS)


def test_charts_use_the_design_classes_and_no_colour():
    h = render()
    ch = re.findall(r"<svg class=\"lh-chart.*?</svg>", h, re.S)
    assert ch
    for c in ch:
        assert not re.search(r"#[0-9A-Fa-f]{6}\b", c)
        if re.search(r'data-chart="mc-\w+-(ppw|picks)"', c):      # MC2: the manager card's BarCharts (no line)
            assert 'class="mc-bar-' in c
            continue
        assert "lh-c-line" in c and re.search(r'class="lh-t-(blue|teal|orange|plum)"', c)
    # 12-02: the matchup Win % chart has no event markers; the cause is on the point's tap strip
    assert re.search(r'class="lh-c-hit"[^>]*data-head="[^"]*Marcus Wing healthy', h)


def test_desktop_two_columns_and_top_bar():
    css = tokens.css(ALL_CSS)
    wide = css[css.index(f"@media (min-width:{tokens.values()['bp-wide']})"):]
    assert ".v2-cols{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))" in wide
    assert ".lh-tabbar{order:-1;position:sticky;top:0" in wide


# =============================================================================
# the size budget
# =============================================================================

def budget_bytes():
    cfg = json.loads((ROOT / "config" / "league_config.json").read_text(encoding="utf-8"))
    kb = cfg["hub"]["first_load_budget_kb"]
    assert isinstance(kb, int) and kb > 0
    return kb * 1000


def test_the_synthetic_publish_page_is_within_the_budget(tmp_path):
    e = _archive(tmp_path)
    p = synth_payload()
    p["v2"]["issue"]["file"] = e["enc"]
    rep = v2pub.build(tmp_path, p, PASS, salt=b"\x01" * 16, out_dir=tmp_path / "pub", iterations=1000, terms=TERMS,
                      now=GEN)
    assert rep["served_bytes"] <= budget_bytes()
    # HUB-C: the fonts are their own files beside index.html (none in it); a first visit fetches them too
    woff = {f: n for f, n in rep["font_files"].items() if f.endswith(".woff2")}
    assert rep["fonts_served_bytes"] == 0 and len(woff) == 4 and sum(woff.values()) > 50_000
    assert rep["first_visit_bytes"] == rep["served_bytes"] + sum(woff.values())
    assert rep["repeat_visit_bytes"] == rep["served_bytes"]


# =============================================================================
# team slots and monograms
# =============================================================================

def test_monogram_rule():
    assert v2data.monogram("Glass Cannons") == "GC"
    assert v2data.monogram("Pick & Roll Call") == "PR"
    assert v2data.monogram("Blink-183") == "BL"
    assert v2data.monogram("big nik energy") == "BN"
    assert v2data.monogram("Jokic\u0301 Fans") == "JF"
    for bad in ("", "123", "!!", "X"):
        with pytest.raises(v2data.V2Error):
            v2data.monogram(bad)
    with pytest.raises(v2data.V2Error, match="both give the monogram"):
        v2data.monograms({"a": "Glass Cannons", "b": "Green Cats"})


def _cfg(ts):
    return {"hub": {"team_slots": ts}}


def test_team_slots_are_required_and_complete():
    good = {"_c": "x", "Marcus": "blue", "Tyler": "teal", "Dana": "orange", "Jordan": "plum"}
    assert v2data.team_slots(_cfg(good), MGRS) == SLOTS
    with pytest.raises(v2data.V2Error, match="team_slots"):
        v2data.team_slots({"hub": {}}, MGRS)
    with pytest.raises(v2data.V2Error, match="missing"):
        v2data.team_slots(_cfg({k: v for k, v in good.items() if k != "Dana"}), MGRS)
    with pytest.raises(v2data.V2Error, match="one of"):
        v2data.team_slots(_cfg(dict(good, Dana="green")), MGRS)
    with pytest.raises(v2data.V2Error, match="two managers"):
        v2data.team_slots(_cfg(dict(good, Dana="blue")), MGRS)


def test_the_leagues_slots_are_nicks_decision():
    from modules.data_loader import _LEAGUE_CONFIG, MANAGERS
    assert v2data.team_slots(_LEAGUE_CONFIG, MANAGERS) == {"Nick": "blue", "Hayden": "teal", "Benton": "plum",
                                                          "Garrett": "orange"}


# =============================================================================
# the engine's helpers
# =============================================================================

def test_first_sentence_and_buckets():
    assert v2data.first_sentence("Benton's chance has climbed to 88.9%, from 38.9%. Benton leads by 39.6.") == \
        "Benton's chance has climbed to 88.9%, from 38.9%."
    assert v2data.first_sentence("One sentence only") == "One sentence only"
    assert [v2data.bucket(n, v2data.DAY_EDGES) for n in (0, 3, 4, 6, 8, 10)] == [1, 1, 2, 3, 4, 4]


def test_win_series_marks_only_a_moving_non_routine_cause():
    entry = {"start_date": "2026-11-30", "end_date": "2026-12-06"}
    t = lambda d, h: datetime(2026, 11, 30, h, tzinfo=TZ) + timedelta(days=d)
    pts = [(t(0, 0), 55.0, 45.0, "nightly"), (t(0, 15), 55.0, 45.0, "tag update: X healthy\u2192Q, Y Q\u2192O"),
           (t(1, 0), 50.0, 50.0, "tag update: X healthy\u2192Q, Y Q\u2192O"), (t(2, 0), 60.0, 40.0, "nightly run"),
           (t(3, 0), 64.0, 36.0, "injury entries changed (desktop); also moved: tags")]
    ws = v2data.win_series(entry, "A", "B", pts, TZ, {"A": "Team A", "B": "Team B"})
    ev = [p["event"] for p in ws["points"]]
    assert ev == ["", "", "X healthy\u2192Q", "", "injury entries changed (desktop)"]
    assert all(0.0 <= p["x"] <= 1.0 for p in ws["points"])


def test_flow_series_ends_at_banked_plus_expected():
    entry = {"start_date": "2026-11-30", "end_date": "2026-12-06", "week": 9}
    days = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06"]
    banked = {"A": {d: 100.0 for d in days[:3]}, "B": {d: 90.0 for d in days[:3]}}
    exp = {"A": {d: 50.0 for d in days[3:]}, "B": {d: 60.0 for d in days[3:]}}
    fs = v2data.flow_series(entry, "A", "B", banked, exp, {"A": "Team A", "B": "Team B"}, {"A": "TA", "B": "TB"})
    assert fs["series"]["A"]["end"] == 500.0 and fs["series"]["B"]["end"] == 510.0
    assert fs["series"]["A"]["label"] == "A 500.0" and fs["nb"] == 3
    with pytest.raises(v2data.V2Error):
        v2data.flow_series(entry, "A", "B", banked, {"A": {}, "B": {}}, {"A": "a", "B": "b"}, {"A": "a", "B": "b"})


def test_v2_fails_softly_in_the_run():
    def boom(base, ctx):
        raise v2data.V2Error("a test failure")
    orig = v2data.build
    v2data.build = boom
    said = []
    try:
        v2, err = v2data.build_soft(ROOT, {}, echo=said.append)
    finally:
        v2data.build = orig
    assert v2 is None and err == {"stage": "v2", "error": "V2Error: a test failure"}
    assert said and "NEW HUB KEYS FAILED" in said[0]


def test_hub_state_builds_v2_softly_and_only_adds_keys():
    src = (ROOT / "modules" / "hub_state.py").read_text(encoding="utf-8")
    assert 'payload["v2"], payload["v2_error"] = v2data.build_soft(' in src


def test_the_preview_path_is_classified_and_ignored():
    m = json.loads((ROOT / "config" / "STATE_MANIFEST.json").read_text(encoding="utf-8"))
    assert "output/hub_v2_preview.html" in {e["path"] for e in m["excluded"]}
    assert "output/hub_v2_preview.html" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()


def test_every_infotip_is_written_once():
    h = render()
    for k in ("title_odds", "win", "keep_all", "proj", "lines"):
        title, body = infotips.tip(k)
        assert _html.escape(body) in h, k
    with pytest.raises(KeyError):
        infotips.tip("nope")


# =============================================================================
# the one real, unstubbed test: today's inputs, the v2 preview and its size
# =============================================================================

@pytest.fixture(scope="module")
def real_payload():
    from modules import hub_state as hs, player_actuals
    from modules.league_clock import league_now
    needed = [ROOT / "data" / "player_actuals.json", ROOT / "output" / "title_odds_history.jsonl",
              ROOT / "output" / "title_odds_latest.json", ROOT / "output" / "tag_records.jsonl",
              ROOT / "config" / "ROSTERS.json"]
    if not all(p.exists() for p in needed):
        pytest.skip("no league state on this machine")
    league_state.skip_if_actuals_behind()   # H51: a cache a day behind is normal
    try:
        r = league_state.real_hub()                    # HB1: the shared real build, once per worker
        p, po = r["payload"], r["players"]
        if p.get("v2") is not None:
            v2data.attach_players(p, po)    # 4c2: the Players rows live in their own file
        return p
    except (hs.HubInputError, player_actuals.ActualsError) as e:
        pytest.skip(f"the hub's real inputs are not current today ({e})")


def final_totals(obj) -> set:
    """Every finished card's Final total as the page prints it: its two printed scores added up."""
    from modules.hub_v2.week_ahead import final_total
    if isinstance(obj, list):
        return set().union(*map(final_totals, obj)) if obj else set()
    if not isinstance(obj, dict):
        return set()
    out = set().union(*map(final_totals, obj.values())) if obj else set()
    a, b = obj.get("score_a"), obj.get("score_b")
    return out | ({final_total(a, b)} if isinstance(a, str) and isinstance(b, str) and a and b else set())


@pytest.mark.slow
@pytest.mark.real
def test_real_v2_preview_from_todays_inputs(real_payload, tmp_path):
    from modules.data_loader import MANAGERS
    from modules import hub_publish
    p = real_payload
    assert p.get("v2_error") is None, p.get("v2_error")
    v2 = p["v2"]
    assert set(v2["teams"]) == set(MANAGERS)
    assert {m: t["slot"] for m, t in v2["teams"].items()} == {"Nick": "blue", "Hayden": "teal", "Benton": "plum",
                                                               "Garrett": "orange"}
    assert len({t["mono"] for t in v2["teams"].values()}) == 4
    assert v2["team_order"] == [r["manager"] for r in p["power"]["rows"]]
    assert len(v2["matchups"]) == len(p["matchups"]["cards"])
    for m, t in v2["teams"].items():
        assert t["spark"]["texts"][-1] == next(r["odds"] for r in p["power"]["rows"] if r["manager"] == m)
        assert len(t["roster"]["extra"]) == len(p["rosters"][m]["players"])
    now = datetime.fromisoformat(p["generated_at"]) + timedelta(minutes=5)
    h = page.render(view.build(p, mode="preview", now=now))
    text = visible_text(h)
    known = " ".join(strings(p)) + " " + " ".join(" ".join(v) for v in infotips.TIPS.values())
    from modules.hub_page import age_words, STALE_HOURS
    static = {str(STALE_HOURS), "10", "130"} | set(re.findall(r"\d+", age_words(datetime.fromisoformat(
        p["generated_at"]), now)[0]))
    static |= final_totals(p)                          # HD1: the page adds a finished card's two printed scores
    for n in re.findall(r"\d+(?:[.,]\d+)*", text):
        assert n in known or n in static, f"{n!r} on the page is in no payload string"
    routes = set(re.findall(r'data-route="([^"]+)"', h))
    for m in MANAGERS:
        assert f"teams/{m}" in routes
    for href in set(re.findall(r'href="#/([^"]*)"', h)):
        assert dyn_route(href) in routes
    gm = v2data.gm_chat_url()                      # 12-02: the GM chat's own address, the one external link
    # the GM's own address, bare or with its #ask= question (R2a's "Price it in your GM" links)
    ext = re.sub(r'href="' + re.escape(gm) + r'(?:#ask=[^"]*)?"', "", h) if gm else h
    from modules.open_flags import NEW_ISSUE_URL   # HF1: the flags' "New issue" link, the other known one
    ext = ext.replace(f'href="{NEW_ISSUE_URL}"', "")
    ext = ext.replace('xmlns="http://www.w3.org/2000/svg"', "")      # an inline SVG's namespace, not a link
    ext = re.sub(r"https://api\.github\.com/repos/[\w.-]+/[\w.-]+/releases/tags/live-check", "", ext)   # WR1: the hub's own check
    left = sorted({m.group(0)[:90] for m in re.finditer(r'.{0,30}https?://[^"\s<]*', ext)})
    assert not left and "lore:" not in h, left[:5]
    assert not tap_violations(h)
    for a in [a for a in re.findall(r"<svg\b([^>]*)>", h) if re.search(r'class="lh-(chart|spark)', a)]:
        assert re.search(r'aria-label="[^"]{10,}"', a), a
    # publish mode, a throwaway key, to a scratch folder: the budget and the scan
    rep = v2pub.build(ROOT, p, PASS, salt=b"\x02" * 16, out_dir=tmp_path / "pub", iterations=1000,
                      now=now)
    assert rep["served_bytes"] <= budget_bytes(), rep
    assert hub_publish.scan_dir(tmp_path / "pub", hub_publish.scan_terms(ROOT))["hits"] == {}


# =============================================================================
# 4c2: the roster table's Detailed columns (modules/hub_v2/roster.build, the
# REAL engine path on made-up inputs), the grids' tooltips and last week
# =============================================================================

import tempfile as _tempfile
from types import SimpleNamespace as _NS

SYN_BASE = Path(_tempfile.mkdtemp(prefix="hub_v2_syn_"))
SYN_PRICE = 0.02                       # title-odds points per point
SYN_TV = {0: 52.4, 1: -18.6, 2: 7.2, 3: -3.4}        # by roster index (4 = the IL row)


def _syn_files(base: Path) -> None:
    """config/DRAFT_PICKS_CURRENT.json and data/transaction_log.jsonl for the
    made-up league: each team's Guard kept, Wing drafted in round 2, Big added
    as a free agent 11-09, Bench traded for 10-30, Hurt drafted in round 5."""
    (base / "config").mkdir(parents=True, exist_ok=True)
    (base / "data").mkdir(parents=True, exist_ok=True)
    picks = []
    for k, m in enumerate(MGRS):
        picks += [{"season": "2026-27", "pick_number": 40 + k, "round": 10, "manager": m, "player_name": f"{m} Guard",
                   "is_keeper": True},
                  {"season": "2026-27", "pick_number": 5 + k, "round": 2, "manager": m, "player_name": f"{m} Wing",
                   "is_keeper": False},
                  {"season": "2026-27", "pick_number": 17 + k, "round": 5, "manager": m, "player_name": f"{m} Hurt",
                   "is_keeper": False}]
    (base / "config" / "DRAFT_PICKS_CURRENT.json").write_text(json.dumps({"season": "2026-27", "picks": picks}),
                                                             encoding="utf-8")
    rows = []
    for m in MGRS:
        rows.append({"row": "transaction", "status": "successful", "type": "add", "league_day": "2026-11-09",
                     "players": [{"action": "add", "name": f"{m} Big", "to": {"manager": m}}]})
        rows.append({"row": "transaction", "status": "successful", "type": "trade", "league_day": "2026-10-30",
                     "players": [{"action": "trade", "name": f"{m} Bench", "to": {"manager": m}}]})
    (base / "data" / "transaction_log.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n",
                                                         encoding="utf-8")


def syn_world(p: dict) -> dict:
    """The made-up inputs roster.build reads: the actuals cache (the same days
    4c1's Players rows were built from), the NBA schedule (team AAA plays every
    other day, against BBB at home), the daily lineups log, the projections."""
    import pandas as pd
    from modules.hub_v2 import data as _d
    blob = {"first_day": SYN_FIRST.isoformat(), "roster_names": {}, "players": {}}
    games, lu, proj = [], [], {}
    pid = 0
    tdates = [SYN_FIRST + timedelta(days=i) for i in range(0, 60, 1)]
    for d in tdates:
        games.append({"date": f"{d.isoformat()}T19:00:00Z", "home": "AAA", "away": "BBB"})
    for m in MGRS:
        for j, pl in enumerate(p["rosters"][m]["players"]):
            pid += 1
            days = _syn_days(pl["fppg"], pl["l14"], pl["gp"])
            blob["roster_names"][pl["name"]] = pid
            blob["players"][str(pid)] = {"name": pl["name"], "days": days}
            proj[pl["name"]] = {"projectedFPPG": float(pl["proj"])}
            for iso, (pts, g) in sorted(days.items()):
                # on this team from the first day, except the Bench, traded for 11-21
                if j == 3 and iso < "2026-11-21":
                    continue
                slot = "BN" if (j == 2 and g and iso.endswith(("1", "3", "5"))) else "PG"
                lu.append({"date": iso, "manager": m, "player_name": pl["name"], "slot": slot,
                           "fantasy_points": pts if g and slot != "BN" else float("nan")})
    return {"blob": blob, "games": games, "lineups": pd.DataFrame(lu), "proj": proj, "tdates": tdates}


class _SynAv:
    """The Availability roster.build and data.py read: team AAA's dates, who
    will play (every rostered non-IL player on a team date), positions."""

    def __init__(self, p, tdates):
        self.team_dates = {"AAA": list(tdates)}
        self.rosters = {m: [x["name"] for x in p["rosters"][m]["players"] if not x["in_il"]] for m in MGRS}
        self.info = {x["name"]: {"positions": ["PG"], "proj_fppg": 30.0, "nba_team": "AAA"}
                     for m in MGRS for x in p["rosters"][m]["players"]}

    def players(self, m, d):
        return list(self.rosters[m]) if d in self.team_dates["AAA"] else []

    def grid_players(self, m, d):
        """5d2: the one day fill (hub_v2.ranges.day_fill) reads this."""
        return self.players(m, d), [], []

    def plays(self, name, d):
        return d in self.team_dates["AAA"] and not name.endswith("Wing")

    def playable(self, name, days):
        return [d for d in days if d in self.team_dates["AAA"] and not name.endswith("Wing")]

    def has_game(self, name, d):
        return d in self.team_dates["AAA"]


def syn_home_ctx(p: dict, w: dict, src) -> dict:
    """5e: Home's two cards on the made-up league, by the REAL engine
    (hub_v2.home through data.home_soft): last night's log, the swings'
    points, tonight's Day, the ledger's moves, one blocked team."""
    y = GEN.date() - timedelta(days=1)
    t0 = datetime.combine(y, datetime.min.time(), tzinfo=TZ)

    def pts(a0, a1):
        return [((t0 - timedelta(hours=2)).isoformat(), a0, 100.0 - a0), ((t0 + timedelta(days=1, minutes=6)).isoformat(),
                                                                          a1, 100.0 - a1)]
    raw = {"this": [{"a": "Marcus", "b": "Tyler", "pts": pts(55.0, 64.0)},
                    {"a": "Dana", "b": "Jordan", "pts": pts(52.0, 41.0)}], "last": None}
    p["v2"]["_swing"] = raw
    import pandas as pd
    lu = w["lineups"]
    lu = pd.concat([lu[lu["date"].astype(str) != y.isoformat()], pd.DataFrame(
        [{"date": y.isoformat(), "manager": m, "player_name": x["name"], "slot": "BN" if j == 3 else "PG",
          "fantasy_points": 30.0 + 6 * i + 4 * j + (25.0 if j == 3 else 0.0), "nba_team": "AAA"}
         for i, m in enumerate(MGRS) for j, x in enumerate(p["rosters"][m]["players"][:4])])], ignore_index=True)
    wk = {9: [GEN.date() - timedelta(days=2) + timedelta(days=i) for i in range(7)],
          10: [GEN.date() + timedelta(days=5 + i) for i in range(7)]}
    return {"now": GEN, "today": GEN.date(), "week": 9, "wk_dates": wk, "nba_schedule": {"games": w["games"]},
            "lineups": lu, "managers": list(p["v2"]["team_order"]), "src": src,
            "team_of": dict(TEAMS), "budget": 3, "adds_left": {"Marcus": 2, "Tyler": 3, "Dana": 0, "Jordan": 1},
            "ledger": {"live_claims": [{"manager": "Dana", "player": "Free Guy", "window": wk[10][0].isoformat(),
                                        "claim_week": 9, "entry": "e1"}],
                       "dropped": {"Dana Bench": {"manager": "Dana", "window": wk[10][0].isoformat(), "entry": "e1"}}},
            "il_slots": {"Tyler": ["Tyler Hurt"]}, "tags": {"Tyler Hurt": None},
            "nba_top": syn_nba_top(y)}


def syn_nba_top(y) -> dict:
    """LN1: the made-up night's NBA-wide list (modules/nba_top_night's file
    shape): two made-up free agents (Free Guy has a card, Deep Bench Guy has
    none) around the made-up league's bench games, whose points are the
    league log's above (Jordan Bench 85 = 30 + 6*3 + 4*3 + 25, ...)."""
    top = [(901, "Free Guy", "CCC", 90.0), (4, "Jordan Bench", "AAA", 85.0), (3, "Dana Bench", "AAA", 79.0),
           (902, "Deep Bench Guy", "DDD", 76.5), (2, "Tyler Bench", "AAA", 73.0), (1, "Marcus Bench", "AAA", 67.0),
           (5, "Jordan Big", "AAA", 56.0)]
    return {"version": 1, "day": y.isoformat(), "route": "sort", "calls": 2, "seconds": 0.4,
            "top": [{"pid": i, "name": n, "nba": t, "points": f, "minutes": 30} for i, n, t, f in top]}


def add_synth_home(p: dict, w: dict, src) -> dict:
    from modules.hub_v2 import data as _d
    _d.home_soft(SYN_BASE, p, syn_home_ctx(p, w, src), echo=lambda *a: None)
    return p


def add_synth_teams(p: dict) -> dict:
    """v2's 4c2 keys on the made-up league: roster_cols and every team's
    roster.detail by the REAL roster.build; the grids' tooltips; the win
    chart's event tooltip; last week; the header's line string."""
    from modules.hub_v2 import roster as R, data as _d
    _syn_files(SYN_BASE)
    w = syn_world(p)
    av = _SynAv(p, w["tdates"])
    data = _NS(lineups=w["lineups"], nba_schedule={"games": w["games"]}, injury_overrides={"players": []})
    tv = {"weeks": [10, 11], "kind": "chat", "sims": 48, "seconds": 0.1,
          "values": {m: {x["name"]: {"pts": SYN_TV[j], "by_week": {}, "repl": "Free Guy"}
                         for j, x in enumerate(p["rosters"][m]["players"]) if not x["in_il"]} for m in MGRS}}
    joined = {(m, x["name"]): ("2026-11-21" if j == 3 else "2026-11-09" if j == 2 else None)
              for m in MGRS for j, x in enumerate(p["rosters"][m]["players"])}
    nxt = [GEN.date() + timedelta(days=5 + i) for i in range(7)]
    ctx = {"players_block": p["v2"]["players"], "actuals": w["blob"], "yesterday": SYN_YESTERDAY,
           "today": GEN.date(), "av": av, "next_av": av, "data": data, "joined": joined, "proj": w["proj"],
           "next_days": nxt, "team_value": tv, "title_prices": ({m: SYN_PRICE for m in MGRS}, "title", None),
           "sched_days": [[GEN.date() + timedelta(days=i) for i in range(5)], nxt,
                          [GEN.date() + timedelta(days=12 + i) for i in range(7)]]}
    from modules.hub_v2 import ranges as _rg
    ctx["ranges"] = _rg.Source(av, av, 9, {9: [GEN.date() + timedelta(days=i) for i in range(5)], 10: nxt,
                                           11: [GEN.date() + timedelta(days=12 + i) for i in range(7)]}, 4)
    import hub_v2_worth_fixture as WF                       # VTY2: every player's value to every manager
    p["v2"]["worth"] = WF.block(p["rosters"], MGRS, [z["name"] for z in p["v2"]["players"]["rows"]])
    ctx["range_list"] = WF.ranges()
    shared, detail = R.build(SYN_BASE, p, ctx)
    v2 = p["v2"]
    v2["roster_cols"] = shared
    for m in MGRS:
        v2["teams"][m]["roster"]["detail"] = detail[m]
    # 5e: Value to you, the free agent priced for every roster (team_value's fa_values shape)
    tv.update(fa_values={m: {"Free Guy": {"pts": 40.0 - 9.0 * i, "by_week": {}, "drop": f"{m} Bench"}}
                         for i, m in enumerate(MGRS)}, fa_error=None, fa_seconds=0.1)
    p["v2"]["fa_value"] = _d.fa_value_view(tv, ({m: SYN_PRICE for m in MGRS}, "title", None), MGRS, ["Free Guy"])
    # 5d2 s.3: the Players tab's Detailed groups, by the real engine (pcols.build)
    from modules.hub_v2 import pcols as _pc
    g = _pc.build(SYN_BASE, p, dict(ctx, range_list=[], fa_av=av, fa_ok=[], par={"Marcus Guard": 41.5},
                                    potw_wins={"Marcus Guard": 1}, sched_days=ctx["sched_days"]))
    g.update(_pc.shared(False))
    v2["players"]["groups"] = g
    add_synth_home(p, w, ctx["ranges"])
    for r in v2["grid3"]["rows"]:
        for k, c in enumerate(r["cells"]):
            c["tip"] = {"h": f"Wk {9 + k}", "b": "Mon 8 \u00b7 Tue 7", "f": f"{c['n']} starts \u00b7 {r['idle']} idle"
                        + (" \u00b7 \u2020 out tonight on the NBA's injury report: Tyler Guard" if c["n"].endswith("\u2020") else "")}
    for mu in v2["matchups"]:
        for r in mu["starts"]["rows"]:
            for k, c in enumerate(r["cells"]):
                c["tip"] = {"h": f"Thu 12-0{3 + k} \u00b7 {TEAMS[r['m']]}", "b": f"{r['m']} Guard, {r['m']} Big",
                            "f": f"{c['n']} starts"}
        for pt in mu["win"]["points"]:
            if pt["event"]:
                pt["dir"], pt["tip"] = "down", {"h": pt["when"], "b": pt["event"], "f": "GC \u22129.1%"}
    lw = {"week": 8, "title": "Week 8 \u00b7 Nov 23\u201329",
          "note": "How last week ended, and how Monday's closing line did.", "cards": []}
    p["matchups"]["last"] = {"cards": []}
    w8 = [date(2026, 11, 23) + timedelta(days=k) for k in range(7)]
    for i, (a, b, sa, sb, line, verdict) in enumerate([
            ("Marcus", "Tyler", "1,702.0", "1,544.0", "Marcus \u221264.0 \u00b7 61.0% at the close",
             "Marcus covered: won by 158.0"),
            ("Dana", "Jordan", "1,480.0", "1,512.0", "No closing line that week", "")]):
        ids = {k: f"v-mu8-{i}-{k}" for k in ("sum", "win", "flow")}
        fparas = [{"head": "Final", "text": f"{a} and {b} are done.", "night": "2026-11-29",
                   "f": {"ba": 1702.0 if i == 0 else 1480.0, "bb": 1544.0 if i == 0 else 1512.0,
                         "wa": None, "wb": None, "pa": None, "pb": None}},
                  {"head": "Monday's preview (newsletter line: " + ("Marcus \u221264.0)" if i == 0 else "Jordan \u221220.0)"),
                   "text": "A close one on paper.", "line": "Marcus \u221264.0" if i == 0 else "Jordan \u221220.0"}]
        p["matchup_views"].append({"id": ids["sum"], "title": "x", "sub": "Week 8 \u00b7 Summary \u00b7 final",
                                   "kind": "summary", "paras": fparas})
        pts_a = [243.1, 250.0, 240.4, 239.6, 250.2, 228.7, 250.0] if i == 0 else [210.0, 211.5, 212.0, 208.5, 211.0, 213.0, 214.0]
        pts_b = [220.6, 221.0, 220.4, 220.0, 221.0, 220.0, 221.0] if i == 0 else [216.0, 216.5, 216.0, 216.0, 215.5, 216.0, 216.0]
        r1x = synth_r1_final(a, b, "a" if i == 0 else "b", "Marcus +158.0" if i == 0 else "Jordan +32.0",
                             [61.0, 39.0] if i == 0 else None, "Marcus \u221264.0" if i == 0 else "",
                             "Marcus" if i == 0 else "",
                             [{"iso": d.isoformat(), "k": "b", "a": pts_a[k], "b": pts_b[k]} for k, d in enumerate(w8)],
                             fparas)
        lw["cards"].append({"id": f"w8-{i}", "a": a, "b": b, "score_a": sa, "score_b": sb,
                            "result": f"Final: {a if sa > sb else b} by {'158.0' if i == 0 else '32.0'}", "line": line,
                            "verdict": verdict, "views": ids, "win_a": "100.0%" if i == 0 else "0.0%",
                            "win_b": "0.0%" if i == 0 else "100.0%", "won": "a" if i == 0 else "b",
                            "win": _win(), "flow": _flow(a, b), **r1x})
    v2["last"] = lw
    v2["line_text"] = p["header"]["line_text"]
    return p


def test_the_header_is_one_line_with_its_times_in_the_tip():
    """Nick, 12-22: four status lines made the header too tall on the hub's first page."""
    p = synth_payload()
    h = render(p)
    hd = h[h.index('id="app-header"'):h.index("</header>")]
    line = hd[hd.index('class="lh-fresh"'):hd.index('<span class="lh-info">')]
    assert '<span id="fresh-t">Updated Wed Dec 2, 12:05 AM</span> &middot; Lines lock 4:00 PM Pacific</span>' in line
    assert line.count("Pacific") == 1 and "v2-lock" not in hd
    tip = hd[hd.index('role="note"'):]                                    # every time is still a tap away
    assert "Line priced Wed Dec 2, 12:03 AM." in tip and tip.count("Pacific") == 1 and "Lines lock at today's first tip" in _html.unescape(tip)
    assert 'id="v2-checked" hidden' in tip


def test_a_bad_nba_report_still_shows_on_the_header_itself():
    p = synth_payload()
    p["header"]["nba"] = {"text": "NBA injury report filed Tue 1:00 PM Pacific.", "flags": [], "ok": True}
    h = render(p)
    hd = h[h.index('id="app-header"'):h.index("</header>")]
    assert "v2-lock" not in hd and hd.count("NBA injury report filed") == 1
    p["header"]["nba"] = {"text": "NBA report unavailable (x)", "flags": [], "ok": False}
    p["header"]["lock"] = {"locked": True, "text": "Lines locked while games are on.", "short": "Lines locked", "tip": False}
    h = render(p)
    hd = h[h.index('id="app-header"'):h.index("</header>")]
    assert '<span class="v2-lock">NBA report unavailable (x)</span></header>' in h
    assert "12:05 AM</span> Pacific &middot; Lines locked</span>" in hd
