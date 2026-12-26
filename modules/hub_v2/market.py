"""
hub_v2/market.py -- payload["v2"]["market"], the new hub's Market tab (4c3,
claude/HANDOFF_4C3_MARKET_ADVICE_2026-11-18.md s.1-s.2; the approved mockups
design/league-hub/mockups/Market.html and Advice.html v5).

Segments, in the Advice mockup's order: Available . Stash . Advice . Block .
Moves. Advice is there only while league_config advice.hub is "on".

THE ENGINE COMPUTES. Every string the tab prints is made here (or is already
in the payload, or in output/advice_latest.json's strings); the page prints
them and reorders rows by the integer orders carried here. Built inside
hub_state.build after the Players rows (each name's card key and FPPG/L14 come
from v2.players, the one place they live), from the same run's inputs: the
free-agent rows the current page lists (hub_state.rank_free_agents), their
availability (the grid's own Availability.for_free_agents: each game cell's
tooltip lists the days its count counts), the stash rows, the trade block
view, the season's moves (hub_moves) and the advice file.

    market = {
      "segs": [[key, label]],                        the segments, in order
      "available": {"title", "meta", "note", "aside", "cols": [label],
                    "rows": [{"name", "card", "sub", "chips", "fppg", "l14", "proj", "pts",
                              "games": [{"n", "b", "tip"}], "h": "1"|"", "pos": "SF PF"}],
                    "orders": {"l14" | "fppg" | "pts": [row index, best first]},
                    "default": "l14", "pos": [position], "empty"},
      "stash":     {"rows": [{"name", "card", "sub", "proj", "chips"}], "aside", "open_il", "note", "empty"},
      "advice":    None (switched off) | advice_page.build's view (one team per screen),
      "block":     {"cards": [{"m", "stance", "since", "lists": [{"label", "players": [{name, card}]}],
                               "empty", "looking", "looking_since"}], "foot"},
      "moves":     {"items": [{"ms": [manager], "when", "time", "week", "marker", "mkind",
                               "head", "parts": [{"marker", "kind", "segs"}], "note", "state"}],
                    "teams": [manager], "empty"},
    }

"What they want" is not shown anywhere (4b decision 6): the trade block's
two lists are On the block and Untouchable, with the team's stance.

THE SCORECARD (V4, 12-08): ctx "scorecard" (advice_scorecard.soft's view, or
None when Advice is off) gives each team's Advice view its card,
tv["scorecard"] (advice_scorecard.team_card): it rides in the team's lazy part.

THE ADVICE VIEW (AR1, 11-30): hub_v2/advice_page.py builds it -- one team at a
time around the 3-week grid (the approved mock a1-a4); AC1's per-card strips,
the per-goal card stack and Advice.html v5's cards are gone.

FAILS SOFTLY like the rest of v2 (data.market_soft): a failure leaves v2 out
and says why; nothing is defaulted.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from .text import day_text, hub_words, num1

MINUS = "\u2212"
DASH = "\u2014"
SWAP = "\u21c4"
DOT = " \u00b7 "
POSITIONS = ("PG", "SG", "SF", "PF", "C")


class MarketError(RuntimeError):
    pass


def _num(s: str) -> Optional[float]:
    try:
        return float(str(s).replace(",", "").replace(MINUS, "-"))
    except (TypeError, ValueError):
        return None


def _words(tags) -> list:
    """The status chips with the engine's dates in the hub's form (R4, rule A.10)."""
    return [dict(t, text=hub_words(t["text"])) for t in (tags or [])]


def order_desc(values: list, names: list) -> list:
    """Row indexes, highest value first, a missing value last, ties by name."""
    return sorted(range(len(values)), key=lambda i: (values[i] is None, -(values[i] or 0.0), names[i]))


# =============================================================================
# Available
# =============================================================================

def available(free: dict, fa_av, col_specs: list, prow: dict) -> dict:
    """The free-agent table: the payload's own rows (hub_state: the top
    free_agents_top_n by projected points over the three columns, plus every
    player dropped in the chat), each a player the hub has a card for.
    col_specs: per column {"w", "label", "sub", "days", "long"}; prow: {name:
    the Players row} (FPPG, L14, card key)."""
    from .data import player_week_tip, bucket, WEEK_GAME_EDGES
    rows = []
    for r in free["rows"]:
        z = prow.get(r["name"])
        if z is None:
            raise MarketError(f"free agent {r['name']} has no Players row")
        games = []
        for i, c in enumerate(col_specs):
            n = r[f"g{i + 1}"]
            if c["w"] is None or n == DASH:
                games.append({"n": DASH, "b": 0, "tip": None})
                continue
            cnt, tip = player_week_tip(fa_av, r["name"], c["w"], c["sub"], c["days"], c["long"])
            if str(cnt) != str(n):
                raise MarketError(f"{r['name']}: {n} games in the free-agent table, {cnt} in its tooltip's days")
            games.append({"n": str(n), "b": bucket(int(n), WEEK_GAME_EDGES), "tip": tip})
        pos = [p for p in str(r["pos"]).replace(" ", "").split(",") if p]
        rows.append({"name": r["name"], "card": r.get("card") or z.get("key") or "", "sub": f"{r['pos']}{DOT}{r['nba']}",
                     "chips": _words(r.get("tags")), "fppg": z["fppg"], "l14": z["l14"], "proj": r["proj"],
                     "pts": r["pts"], "games": games, "h": "" if r.get("tags") else "1", "pos": " ".join(pos)})
    names = [r["name"] for r in rows]
    orders = {"l14": order_desc([_num(r["l14"]) for r in rows], names),
              "fppg": order_desc([_num(r["fppg"]) for r in rows], names),
              "pts": list(range(len(rows)))}                      # the ranking itself
    weeks = [c["label"] for c in col_specs]
    return {"title": "Best available", "meta": "games: " + DOT.join(weeks),
            "aside": hub_words(free["aside"]),
            "cols": weeks, "rows": rows, "orders": orders, "default": "l14", "pos": list(POSITIONS),
            "note": "",                                   # HC1 K3: column definitions and the best_available InfoTip
            "empty": free["empty"] if not rows else ""}


# =============================================================================
# 5d2 s.4: the ranges (item 14)
# =============================================================================

# the sorts beside Pts and Games, each a column too (item 14), from the
# Players groups' cells (one string everywhere: hub_v2/pcols.py); LOW: lower
# is better
RANGE_SORTS = (("pts", "Proj pts"), ("pfppg", "Proj FPPG"), ("total", "Games"), ("fppg", "FPPG"), ("l14", "L14"), ("l7", "L7"),
               ("l30", "L30"), ("ovr", "OVR"), ("pot", "POT"), ("dur", "DUR"), ("mind", "MIN \u0394"),
               ("avail", "Avail %"), ("age", "Age"))
RANGE_TEXT = (("status", "Status"),)
LOW_SORTS = {"age"}
ROS_GAME_EDGES = (15, 25, 35)                 # 5e: Rest of season's one total column, bucketed for its shade
DEFAULT_RANGE = "ros"                          # Nick, 12-25: one range everywhere, starting on Rest of season


def range_tables(payload: dict, ctx: dict) -> dict:
    """{"list": [{"key", "label", "sub"}], "default", "avail": {key: table},
    "stash": {key: [row]}}: the free agents of Available (the same list for
    every range: the range re-sorts it and counts its games) and the Stash,
    over each of the seven ranges still ahead (hub_v2.ranges: the same days
    as Players and Team > Schedule). Each range's games are counted per
    fantasy week (week 7's column says 14 days), then summed; Proj pts =
    Yahoo's projected FPPG x those games (rank_free_agents' rule)."""
    from .data import player_week_tip, bucket, WEEK_GAME_EDGES
    from .pcols import _orders
    rl = ctx.get("range_list") or []
    if not rl:                                    # the season's last window has closed: no range is ahead
        return {"list": [], "default": None, "avail": {}, "stash": {},
                "sorts": [{"k": k, "label": lab} for k, lab in RANGE_SORTS]}
    fa_av, proj, src = ctx["fa_av"], ctx["proj"], ctx.get("ranges")
    wk = {int(w): list(v) for w, v in ctx["wk_dates"].items()}
    pl = payload["v2"]["players"]
    names_all = [z["name"] for z in pl["rows"]]
    pos_of = {n: i for i, n in enumerate(names_all)}
    gcells = (pl.get("groups") or {}).get("cells")
    if gcells is None:
        raise MarketError("the Players groups are missing: Market's sorts read their cells (one source)")
    fa_all = {r["name"]: r for r in payload["free_agents"]["rows"] + (payload["free_agents"].get("range_rows") or [])}
    own = payload["free_agents"].get("ranges")
    if own is None:
        raise MarketError("the free agents carry no per-range lists (hub_state.range_free_agents): a payload "
                          "from before 5e")
    out_av, out_st = {}, {}
    for r_ in rl:
        if r_.key not in own:
            raise MarketError(f"the free agents have no list for the range {r_.key}")
        free = [fa_all[n] for n in own[r_.key]]          # 5e: this range's own best (decision 2)
        weeks = []
        for w in r_.weeks:
            ds = [d for d in wk[w] if d in set(r_.days)]
            weeks.append({"w": w, "days": ds, "long": len(wk[w]) > 7,
                          "label": f"Wk {w}" + (f" \u00b7 {len(wk[w])} days" if len(wk[w]) > 7 else "")
                          + (" rest" if ds and ds[0] != wk[w][0] else "")})
        rows, keys = [], {k: [] for k, _l in RANGE_SORTS}
        # Team > Schedule's pickups link (fit=<manager>): his games on that team's empty-slot days
        fit_days = ({m: src.empty_days(m, list(r_.days)) for m in payload["v2"]["team_order"]}
                    if (r_.key == "next" and src is not None) else {})
        # 5e: "Plays on my light days" (the I'm... picker): his games on the days that team has 4 or
        # fewer players with a game (the day word, hub_v2.ranges' kind), every range; not the
        # empty-slot days fit= uses
        light_days = ({m: [d for d in r_.days if src.day(m, d).kind == "light"]
                       for m in payload["v2"]["team_order"]} if src is not None else {})
        # VTY1, VTY2: Value to you follows the range: v2["worth"]'s one string (hub_v2/worth.py), here
        # with the drop it pairs with; a range it has no number for is a dash
        wv = (payload["v2"].get("worth") or {}).get("values") or {}
        for r in free:
            n = r["name"]
            pj = proj.get(n)
            pjv = None if pj is None else pj.get("projectedFPPG")
            if pjv is None:
                raise MarketError(f"free agent {n} has no projectedFPPG")
            games, tot = [], 0
            for x in weeks:
                cnt, tip = player_week_tip(fa_av, n, x["w"], "rest" if x["label"].endswith("rest") else "",
                                           x["days"], x["long"])
                tot += cnt
                games.append({"n": str(cnt), "b": bucket(int(cnt), WEEK_GAME_EDGES), "tip": tip})
            pts = float(pjv) * tot
            i = pos_of.get(n)
            if i is None:
                raise MarketError(f"free agent {n} has no Players row")
            cells = {k: gcells[k][i] for k in ("fppg", "l14", "l7", "l30", "ovr", "pot", "dur", "mind", "avail",
                                                 "status")}
            cells["age"] = pl["rows"][i]["age"]
            cells["total"], cells["pts"] = str(tot), num1(pts)            # DEC1: one decimal
            cells["pfppg"] = num1(float(pjv))         # Nick 11-30: the rate beside the total
            cells["w"] = str(i)                       # VTY2: his row in the range's worth table (not a column)
            fit = [m for m, ds in fit_days.items() if fa_av.playable(n, ds)]
            light = [m for m, ds in light_days.items() if ds and fa_av.playable(n, ds)]
            vals = (wv.get(n) or {}).get(r_.key)    # VTY1: a manager the record can't stand behind: a dash
            order = payload["v2"]["team_order"]
            row = {"name": n, "cells": cells, "games": games, "fit": " ".join(fit), "light": " ".join(light),
                   "vu": {m: vals[m]["v"] if m in vals else DASH for m in order} if vals else None,
                   "vt": {m: vals[m]["t"] if m in vals else DASH for m in order} if vals else None,      # Title delta
                   "vd": {m: x["vs"] for m, x in vals.items() if x["kind"] == "fa"} if vals else None}   # the drop (GM)
            if r_.key == "ros":                          # 5e (5D2 decision 8): totals, the weeks in a tap
                row["games"] = [{"n": str(tot), "b": bucket(int(tot), ROS_GAME_EDGES),
                                 "tip": {"h": f"{n}: {r_.label}", "b": DOT.join(
                                     f"{x['label']} {g['n']}" for x, g in zip(weeks, games)),
                                         "f": f"{tot} games {DOT.strip()} {num1(pts)} proj pts"}}]
            rows.append(row)
            keys["pts"].append(pts)
            keys["pfppg"].append(float(pjv))
            keys["total"].append(tot)
            for k in ("fppg", "l14", "l7", "l30", "ovr", "pot", "dur", "mind", "avail", "age"):
                keys[k].append(_num(str(cells[k]).replace("%", "").replace("Prov.", "").strip()))
        nm = [x["name"] for x in rows]
        orders = {k: _orders(keys[k], nm, k in LOW_SORTS)["d"] for k in keys}
        ros = r_.key == "ros"
        out_av[r_.key] = {"weeks": ([{"label": f"Games {DOT.strip()} {len(weeks)} wks"}] if ros else
                                    [{"label": x["label"]} for x in weeks]), "rows": rows, "orders": orders,
                          "note": f"{r_.label}: {hub_words(r_.sub)}.",         # HC1 K2: the rest is the best_available InfoTip
                          "vu_note": vu_note(payload["v2"].get("fa_value"), r_.key, payload["v2"]["team_order"],
                                             payload["v2"].get("worth"))}
        out_av[r_.key]["worth"] = worth_table(payload["v2"], r_, src, fa_av, out_av[r_.key]["vu_note"])
        st = []
        for r in payload["stash"]["rows"]:
            n = r["name"]
            pj = proj.get(n)
            pjv = float((pj or {}).get("projectedFPPG") or 0.0)
            g = sum(len(fa_av.playable(n, x["days"])) for x in weeks) if n in fa_av.info else None
            st.append({"name": n, "games": DASH if g is None else str(g),
                       "pts": DASH if g is None else num1(pjv * g)})
        out_st[r_.key] = st
    keys_l = [r.key for r in rl]
    default = DEFAULT_RANGE if DEFAULT_RANGE in keys_l else (keys_l[0] if keys_l else None)
    # VTY1: the dash's line rides on the range's list entry (view.market joins it into the tab)
    return {"list": [dict({"key": r.key, "label": r.label, "sub": hub_words(r.sub)},
                          **({"vu_note": out_av[r.key]["vu_note"]} if out_av[r.key].get("vu_note") else {}),
                          worth=out_av[r.key].pop("worth"))       # VTY2: the range's one table of numbers, the same way
                     for r in rl], "default": default,
            "avail": out_av, "stash": out_st,
            "sorts": [{"k": k, "label": lab} for k, lab in RANGE_SORTS]}


# VTY1: the one line a dash needs (the hub text rule: short, plain, only when it applies)
VU_NOTE_ALL = "Value to you isn't priced today yet. Tonight's run prices it."
VU_NOTE_MANAGER = "Value to you: your roster changed since last night's pricing. Tonight's run reprices it."
VU_NOTE_RANGE = "Value to you: this range's weeks moved since last night's pricing. Tonight's run prices them."


def worth_table(v2: dict, r_, src, fa_av, note) -> dict:
    """VTY2: this range's numbers for every player the hub lists (worth.page_table), games over the range from
    the one source each table counts with (a free agent's: Market's own count)."""
    from .worth import page_table
    days, games = list(r_.days), []
    for z in v2["players"]["rows"]:
        n = z["name"]
        if z["kind"] == "rostered":
            games.append(None if src is None else src.player_games(n, days))
        else:
            games.append(len(fa_av.playable(n, days)) if n in fa_av.info else None)
    w = v2.get("worth") or {}
    return page_table({k: w.get(k) or {} for k in ("values", "owner", "noise")}, r_.key, v2["players"]["rows"], games,
                      note, v2["team_order"], r_.label, hub_words(r_.sub))


def vu_note(fv: dict, key: str, managers: list, worth: Optional[dict] = None) -> Optional[dict]:
    """VTY1, VTY2: why this range's Value to you is a dash, when the reused
    record can't stand behind it: {"all": text} (every viewer) or {manager:
    text} (that viewer only); None when every number is there. fv: v2's
    fa_value (what the record can't stand behind); worth: v2's (its own)."""
    fv, w = fv or {}, worth or {}
    st = fv.get("stale") or {}
    if fv.get("error"):
        return None                                  # the run's own failure: the soft note names it
    if st.get("all") or w.get("error"):
        return {"all": VU_NOTE_ALL}
    if key in ((st.get("ranges") if worth is None else w.get("stale")) or {}):
        return {"all": VU_NOTE_RANGE}
    ms = {m: VU_NOTE_MANAGER for m in managers if m in (st.get("managers") or {})}
    return ms or None


# =============================================================================
# Stash, Block, Moves
# =============================================================================

def stash(st: dict) -> dict:
    rows = [{"name": r["name"], "card": r.get("card") or "", "sub": f"{r['pos']}{DOT}{r['nba']}",
             "proj": r["proj"], "chips": _words(r.get("tags")),
             "note": r.get("season_note") or ""} for r in st["rows"]]
    return {"rows": rows, "aside": st["aside"], "open_il": st["open_il"], "note": st["note"],
            "empty": st["empty"] if not rows else ""}


def block(tb: dict, order: list) -> dict:
    by = {c["manager"]: c for c in tb["cards"]}
    if set(by) != set(order):
        raise MarketError(f"the trade block's teams {sorted(by)} are not the league's {sorted(order)}")
    cards = []
    for m in order:
        c = by[m]
        lists = []
        for lst in c["lists"]:
            if lst.get("key") not in ("block", "untouchable"):
                raise MarketError(f"{m}'s trade block has a list {lst.get('key')!r}: only On the block and "
                                  "Untouchable are shown (4b decision 6)")
            lists.append({"label": lst["label"],
                          "players": [{"name": r["name"], "card": r.get("card") or "",
                                       "sub": f"{r['pos']}{DOT}{r['nba']}{DOT}{r['since_day']}"} for r in lst["rows"]]})
        cards.append({"m": m, "stance": c["mode"]["text"], "kind": c["mode"]["kind"], "since": hub_words(c["mode_since"]),
                      "lists": lists, "empty": c["empty"],
                      # R4: the "looking for" line, as the Trade Center shows it (R2a)
                      "looking": c.get("looking") or "", "looking_since": c.get("looking_since") or ""})
    return {"cards": cards, "foot": tb["foot"]}


def _season_date(md: str, first: date) -> date:
    """"11/30" in the season that starts at `first` (Oct-Apr)."""
    mo, d = (int(x) for x in md.split("/"))
    y = first.year if mo >= first.month - 3 else first.year + 1
    return date(y, mo, d)


def _minutes(t: str) -> int:
    if not t:
        return -1                                                 # HL1: an IL step has a day, no time
    hm, ap = t.split(" ")
    h, mi = (int(x) for x in hm.split(":"))
    return (h % 12 + (12 if ap.upper() == "PM" else 0)) * 60 + mi


ARROW = "\u2192"


def part_segs(p: dict) -> list:
    """One move part's pieces as the hub prints them (Market > Moves and Team >
    Moves): its dates in the hub's form; an IL step in the hub's words (HL1:
    "X \u2192 IL", "X IL \u2192 active"; the feed's own, chat entries included,
    are "X to IL" and "X off IL")."""
    segs = [dict(s, t=hub_words(s["t"])) for s in p.get("segs") or [{"t": p["text"]}]]
    if p["kind"] == "il":
        t = segs[-1]["t"]
        for old, new in ((" to IL", f" {ARROW} IL"), (" off IL", f" IL {ARROW} active")):
            if t.endswith(old):
                segs[-1]["t"] = t[:-len(old)] + new
                return segs
        raise MarketError(f"an IL step in words Moves cannot read: {p['text']!r}")
    return segs


def part_marker(p: dict) -> str:
    """The mark before a move part's words; an IL step's words say IL themselves."""
    return "" if p["kind"] == "il" else p["marker"]


def is_trade(it: dict) -> bool:
    """A feed item that is a trade: Yahoo's (kind "trade") or a chat trade entry from the
    ledger (kind "ledger", who "Trade:", every part a trade side; TR1's 12-20 entry broke
    the hub when Moves read it as one manager's move)."""
    return it.get("kind") == "trade" or bool(it.get("parts")) and all(
        p.get("kind") == "trade" for p in it["parts"])


def moves(mv: dict, managers: list, first: date) -> dict:
    """Every move of the season (hub_moves), newest first, each with the
    managers it involves (a trade: both sides) for the team chips."""
    items, weeks = [], []
    for w in mv["weeks"]:
        # 5b (5a decision 7): each budget week's adds used, over the budget marked (the old hub's line)
        weeks.append({"key": str(w["key"]), "label": w["label"],
                      "used": None if w.get("used") is None else
                      [{"m": u["manager"], "text": u["text"], "over": bool(u["over"])} for u in w["used"]],
                      "note": w.get("used_note") or ""})
        for it in w["items"]:
            if is_trade(it):
                ms = [m for m in managers if any(p["text"].startswith(f"{m} gets ") for p in it["parts"])]
                head, marker, mk = "Trade", SWAP, "trade"
            else:
                ms = [it["who"]] if it["who"] in managers else []
                kinds = {p["kind"] for p in it["parts"]}
                marker, mk = (("+", "add") if "add" in kinds else (MINUS, "drop") if kinds == {"drop"}
                              else ("IL", "il"))
                head = it["who"]
            if not ms:
                raise MarketError(f"a move on {it['date']} ({it.get('what')}) names no manager of the league")
            d = _season_date(it["date"], first)
            items.append({"_k": (d, _minutes(it["time"])), "ms": ms, "when": day_text(d),
                          "time": it["time"], "week": w["label"], "wk": str(w["key"]), "marker": marker, "mkind": mk, "head": head,
                          "parts": [{"marker": part_marker(p), "kind": p["kind"], "segs": part_segs(p)} for p in it["parts"]],
                          "note": hub_words(it.get("note") or ""), "state": it.get("state") or ""})
    items.sort(key=lambda x: x["_k"], reverse=True)               # stable: the feed's own order breaks ties
    for x in items:
        del x["_k"]
    weeks.reverse()                                              # newest first, as the items
    return {"items": items, "teams": list(managers), "weeks": weeks,
            "empty": "No moves yet this season." if not items else "",
            "note": "Every move this season, newest first."}           # HC1 K20


# =============================================================================
# Advice
# =============================================================================

def _keep_fn(prow: dict):
    """AC1: the dropped player's keep chance, as his Players row shows it
    (rostered rows only; a dash is none)."""
    def keep(name):
        z = prow.get(name)
        if not z or z.get("kind") != "rostered" or not z.get("keep") or z["keep"] == DASH:
            return None
        return z["keep"]
    return keep


def build(payload: dict, ctx: dict) -> dict:
    """v2["market"]. ctx: "fa_av", "col_specs",
    "advice" (advice_latest.json, or None when advice.hub is off),
    "show_title", "first_day" (the season's first fantasy day)."""
    v2 = payload["v2"]
    order = list(v2["team_order"])
    team_of = {m: v2["teams"][m]["team"] for m in order}
    prow = {}
    for z in v2["players"]["rows"]:
        prow.setdefault(z["name"], z)

    def key_of(name):
        z = prow.get(name)
        return (z.get("key") or "") if z else ""

    def tags_of(name):                       # AC1: the move's tags (his Players row's status chips)
        z = prow.get(name)
        return [str(c["text"]) for c in (z.get("chips") or []) if c.get("kind") in ("out", "q", "il")] if z else []
    key_of.tags = tags_of
    segs = [["available", "Available"], ["stash", "Stash"]]
    adv = None
    if ctx["advice_on"]:
        # AR1: one team around the 3-week grid (hub_v2/advice_page.py, the approved mock a1-a4)
        from . import advice_page
        # beside a move's change ("title odds 24.0%. The closest move adds +0.1%"): the engine's one decimal
        odds = {r["manager"]: r.get("odds") for r in (payload.get("power") or {}).get("rows") or []}
        segs.append(["advice", "Advice"])
        adv = advice_page.build(ctx["advice"], ctx, order, team_of, key_of, _keep_fn(prow),
                                show_title=ctx["show_title"], odds_of=lambda m: odds.get(m))
        if ctx.get("scorecard") is not None:          # V4: the scorecard, under each team's Advice
            from ..advice_scorecard import team_card
            for m, tv in (adv.get("teams") or {}).items():
                tv["scorecard"] = team_card(ctx["scorecard"], m)
    segs += [["block", "Block"], ["moves", "Moves"]]
    return {"segs": segs,
            "available": available(payload["free_agents"], ctx["fa_av"], ctx["col_specs"], prow),
            "stash": stash(payload["stash"]),
            "advice": adv,
            "block": block(payload["trade_block"], order),
            "moves": moves(payload["moves"], order, ctx["first_day"]),
            "ranges": range_tables(payload, ctx)}                      # 5d2 s.4
