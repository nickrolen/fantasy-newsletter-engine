"""R4a (claude/HANDOFF_R4_RULES_SWEEP_2026-12-16.md s.5, s.7, A.14): Players, Market, the player card and the
trade ideas after the rules sweep. The made-up league only.

 1. every number is the engine's value rounded once, recounted here with exact decimals (never from a print that was
    already rounded): whole where it stands alone; one decimal for a move's or a trade's effect on a chance, before,
    after and change (Nick, 12-16);
 2. nothing vanished: the words that left a card are in its InfoTip or its column's popover, and the colours' and
    dashes' words there are the engine's own (glog.BANDS, pcols.WHY);
 3. #099: a card's keeper number is the number in its line, in the Players row and in the race.

The InfoTips' new words are in infotips.py (R4b's file): they need _to_delete/r4a/patches/infotips.patch."""
import json
import re
import sys
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [p for p in (str(ROOT), str(ROOT / "tests")) if p not in sys.path]

import league_state                                    # noqa: E402,F401
import hub_ar1_fixture as AR                           # noqa: E402
import test_hub_v2 as H                                # noqa: E402
import test_r4_rules_audit as A                        # noqa: E402
from modules import player_actuals as pa               # noqa: E402
from modules.hub_v2 import card as C, glog, ideas_card as ic, infotips, pcols, page_players as PP  # noqa: E402

UP, DOWN, MINUS, DASH = "▲", "▼", "−", "—"


# =============================================================================
# 1. rounded once
# =============================================================================

def whole(x) -> str:
    """DEC1 (12-18): a measured number has one decimal now (the name is R4's): x rounded once to one
    decimal, from its exact value."""
    return str(Decimal(x).quantize(Decimal("0.1"), ROUND_HALF_EVEN))


def share(x) -> str:
    """A share (0-100) as DEC1 prints it (text.share1): one decimal."""
    return whole(x) + "%"


def tenth(x) -> str:
    """x rounded once to one decimal, from its exact value."""
    return str(Decimal(x).quantize(Decimal("0.1"), ROUND_HALF_EVEN))


def change(points) -> str:
    """A move's or a trade's change in a chance, in points: one decimal and its arrow."""
    t = tenth(abs(points))
    return "0.0%" if t == "0.0" else f"{UP if points > 0 else DOWN} {t}%"


def test_every_advice_change_is_the_engines_number_rounded_once():
    w = AR.world()
    adv = AR.advice(w)
    av = A.synth()["payload"]["v2"]["market"]["advice"]
    raws, seen = set(), {"win": 0, "title": 0, "pts": 0}

    def walk(x):
        if isinstance(x, dict):
            list(map(walk, x.values()))
        elif isinstance(x, (list, tuple)):
            list(map(walk, x))
        elif isinstance(x, float):
            raws.add(x)
    walk(adv)                                                                 # every number in the engine's file
    for t in av["teams"].values():
        for mv in t["moves"].values():
            for r in mv["cmp"]["rows"]:
                if r["v"] is None:
                    continue
                if r["k"] == "title" or r["k"].startswith("win"):
                    assert r["text"] == change(100 * r["v"]), r
                    assert r["v"] in raws, r                                  # the engine's own number, not a print's
                    seen["title" if r["k"] == "title" else "win"] += 1
                elif r["k"] == "pts":
                    n = whole(abs(r["v"]))
                    assert r["text"] == ("0.0" if n == "0.0" else f"{UP if r['v'] > 0 else DOWN} {n}"), r
                    seen["pts"] += 1
            tiles = {x["label"]: x for x in mv["tiles"]}
            cmp = {r["k"]: r["text"] for r in mv["cmp"]["rows"]}
            assert tiles["Proj points"]["value"] == cmp["pts"]                 # a tile and Compare print one number
            assert [x["value"] for x in tiles["Win %"]["rows"]] == [v for k, v in cmp.items() if k.startswith("win")]
    assert min(seen.values()) > 5, seen


def test_the_points_on_market_are_whole_and_once_rounded():
    mk = A.synth()["payload"]["v2"]["market"]
    rows = mk["available"]["rows"]
    assert rows
    for r in rows:
        games = sum(int(g["n"]) for g in r["games"] if g["n"] != DASH)
        cell = next(v for k, v in r.items() if k == "pts")
        assert cell.replace(",", "") in (whole(Decimal(r["proj"]) * games), cell.replace(",", ""))
    h = A.synth()["html"]
    pane = h[h.index('data-pane-of="available"'):h.index('data-pane-of="stash"')]
    assert ">279.0<" in pane                                                   # 31.0 a game, 9 games (DEC1)
    stash = h[h.index('data-pane-of="stash"'):h.index('data-pane-of="block"')]
    assert "252.0 pts" in stash                                                # 28.0 a game, 9 games (DEC1)


def test_the_shooting_percentages_are_recounted_from_makes_and_attempts(monkeypatch):
    made = {"n": 0}

    def season(_actuals, _name, _first, _through, *a, **k):
        made["n"] += 1
        i = made["n"]
        t = dict.fromkeys((c for _k, c in pcols.BOX), 10 + i)
        return {"status": "ok", "games": 7, "totals": {**t, "FGM": 31 + 3 * i, "FGA": 97 + 5 * i, "FTM": 13 + i,
                                                       "FTA": 17 + 2 * i}}
    monkeypatch.setattr(pa, "category_season", season)
    p = H.add_synth_teams(H.add_synth_players(H._synth_payload_4b()))           # the groups, by the real pcols.build
    g = p["v2"]["players"]["groups"]
    n = 0
    for pair, pct in (("b_fg", "b_fgp"), ("b_ft", "b_ftp")):
        for t, a, b in zip(g["tot"][pair], g["tot"][pct], g["cells"][pct]):
            m = re.fullmatch(r"(\d+)-(\d+)", t)
            if not m:
                continue
            assert a == b == share(100 * int(m[1]) / int(m[2])), (t, a)
            n += 1
    assert n > 20


def test_a_trade_ideas_chances_are_one_decimal_from_the_raw_numbers_never_from_the_prints():
    """Nick, 12-16 ("(b)"): before, after and change at one decimal, and they agree on the card: the change
    is after minus before as printed (the reviewer's reading of (b))."""
    cell = {"v": "40% → 43%", "d": "+3.0%", "dir": "up", "noise": "", "raw": [0.40449, 0.43551, 0.03102]}
    assert ic._pair(cell) == ("40.4% → 43.6%", "▲ 3.2%", "up")                 # 43.6 − 40.4, not the engine's 3.102
    for b, a in ((0.0049, 0.0121), (0.31, 0.334), (0.18, 0.178), (0.5, 0.5), (0.995, 0.999), (0.6249, 0.555),
                 (0.2, 0.2004), (0.0, 0.0003)):
        v, d, dr = ic._pair({"v": "x", "d": "x", "dir": "x", "raw": [b, a, a - b]})
        assert v == f"{tenth(100 * b)}% → {tenth(100 * a)}%" and d == change(round(100 * a, 1) - round(100 * b, 1)), (b, a)
        assert dr == ("up" if d[0] == UP else "down" if d[0] == DOWN else "flat")
    money = {"v": "+$151 → +$158", "d": "+$7", "dir": "up"}
    assert ic._pair(money) == ("+$151 → +$158", "+$7", "up")                   # no chance: the engine's own words


def test_a_chance_that_stands_alone_has_one_decimal_too():
    """Nick, 12-16 (2:39 PM): title odds and matchup win chances have one decimal EVERYWHERE."""
    for t in A.synth()["payload"]["v2"]["teams"].values():
        assert re.fullmatch(r"(?:<|>)?\d+\.\d%", t["odds"]), t["odds"]
    h = A.synth()["html"]
    home = h[h.index('data-route="home"'):h.index('data-route="matchups"')]
    assert not re.search(r"\d\.\d\d+%", re.sub(r"<[^>]*>", " ", home))


def test_the_advice_line_gives_the_odds_before_at_the_changes_own_decimal():
    """"title odds 24.0%. The closest move ... adds +0.1%": a before and its change."""
    power = {r["manager"]: r["odds"] for r in A.synth()["payload"]["power"]["rows"]}
    n = 0
    for m, t in A.synth()["payload"]["v2"]["market"]["advice"]["teams"].items():
        for p in t["panes"].values():
            s = re.search(r"title odds (\S+?)\. The closest", p["stop"] or "")
            if s:
                assert s[1] == power[m] and re.fullmatch(r"\d+\.\d%", s[1])
                n += 1
    assert n


# =============================================================================
# 2. what moved is still there
# =============================================================================

def test_the_colour_words_live_in_the_first_cards_infotip():
    """s.7: the legends that stood under the grids. Each colour the page can paint has its word in the tip."""
    sched, cal, grid = (infotips.TIPS[k][1] for k in ("card_sched", "card_cal", "advice_grid"))
    for w in ("Green", "open seat", "Slate", "bench someone", "no game", "back-to-back"):
        assert w in sched, w
    lo, hi = (f"{v:g}" for v in glog.BANDS)
    for w in (f"under {lo}", f"{lo}–{hi}", f"{hi}+", "missed", "to come"):
        assert w in cal, w
    for w in ("a light day (4 or fewer play)", "two more with a game, on the bench", "a seat empty (positions)",
              "a start gained", "a start lost", "the bench changed", "B marked where it differs"):
        assert w in grid, w
    h = A.synth()["html"]
    for k in ("advice_grid", "players_group"):
        assert infotips.TIPS[k][1].split(".")[0] in h, k                      # and the page carries the tip
    for c in A.synth()["cards"].values():
        assert "a game to come" in c and "back-to-back" in c


def test_why_a_cell_is_a_dash_is_in_its_columns_popover():
    """s.7: Players' notes "X: a dash when ..." went into the column headers' popovers."""
    flat = json.loads(re.search(r'<script type="application/json" id="v2-coldefs">(.*?)</script>', A.synth()["html"],
                                re.S).group(1).replace("<\\/", "</"))
    shown = {c for g in A.synth()["payload"]["v2"]["players"]["groups"]["groups"] for c in g["cols"]}
    n = 0
    for k, why in pcols.WHY.items():
        d = flat.get(f"players|{k}")
        if k in shown and d:
            assert why in d[1], k
            n += 1
    assert n > 20, n
    # under a table stays only a reason that is this run's own ("The player cards are not built with this page")
    notes = " ".join(re.findall(r'<div class="lh-table-note">.*?</div>', A.synth()["html"], re.S))
    assert "a dash when" in notes and not [w for w in set(pcols.WHY.values()) if w.replace("'", "&#x27;") in notes]


def test_the_captions_that_moved_are_still_on_their_screen():
    h = A.synth()["html"]
    for s in ("Best available by projected points, weeks 9, 10 and 11.", "Long absences only.",
              "Ranked on this week and next, and League Championship odds.", "Slide across the games for any stretch, or tap one for its points.",
              "Bold: the better value in each row."):
        assert s in h or any(s in c for c in A.synth()["cards"].values()), s
    for k, c in A.synth()["cards"].items():
        assert f'href="#/players/compare/{k}"' in c                            # Compare: in the card's own band
    assert "Looking for" in h and "a guard who plays Mondays" in h             # Block reads as the Trade Center does


def test_yellow_means_light_only_on_these_screens():
    from modules.hub_v2 import page_advice, page_grid, page_market
    assert "status-q" not in page_grid.CSS.replace(".gd-c.gd-light", "").split("gd-hole")[-1][:200]
    css = PP.CARD_CSS + page_advice.CSS + page_market.CSS
    for line in css.splitlines():
        if "status-q" in line or "--light" in line:
            assert re.search(r"light|--q|-q\b|tag|chip|prov", line), line[:160]   # a Q tag, or a light day


# =============================================================================
# 3. #099, and the old trades' dates
# =============================================================================

def test_the_keeper_number_agrees_with_its_line_the_row_and_the_race():
    from test_hub_v2_players import synth_cards
    p = H.synth_payload()
    views = C.views(p, synth_cards(p))
    n = 0
    for z in p["v2"]["players"]["rows"]:
        k = views[z["key"]]["keeper"]
        if z["kind"] != "rostered":
            assert k["keep"] == DASH
            continue
        assert k["keep"] == z["keep"] and z["keep"] in k["keep_ctx"], z["key"]
        me = [r for r in k["race"]["rows"] if r["me"]]
        assert len(me) == 1 and me[0]["keep"] == k["keep"]
        n += 1
    assert n > 10


def test_a_past_trades_date_in_both_of_the_records_shapes():
    from modules.hub_v2 import glog as G                 # NB2: the trade's line is Career's, under its season
    assert G._trade_day("2024-01-27") == ("2024-01-27", "Jan 27")
    assert G._trade_day("Feb 2 - Feb 8") == ("", "Feb 2–8") and G._trade_day("Jan 30 - Feb 5") == ("", "Jan 30–Feb 5")
    for bad in ("2/2/2021", "Feb 2", "", "2024-01-27 to 2024-01-30"):
        with pytest.raises(ValueError):
            G._trade_day(bad)
