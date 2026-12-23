"""
hub_v2/bets_view.py -- BT1's hub (claude/HANDOFF_BT1_BETS_2026-12-17.md s.2.3; the mock's screens A, D, E, F).

ENGINE SIDE: every string is made here, from modules/bets.py (the one definition), the ledger the
nightly's settle step writes (output/bets_ledger.json), the lines' record
(modules/lines_calibration.summary) and the latest title-odds run. The page prints.

    strip_soft(base, now, mus) -> v2["bets"]   first load, small: the matchup cards' Bet links
        {"on", "text", "by": {matchup card id: {"href": {spread, total, moneyline}, "matched": [line]}},
         "error"}. Off (league_config bets.live false, or no GM page): {"on": False, "by": {}}.
    build_soft(inp) -> League > Money's "bets"  (inside the Money part, lazy)
        {"on", "off", "meta", "nets", "open", "settled", "settled_n", "record", "season", "custom",
         "settle", "error"}

THE SWITCH. The hub shows Bet links (A's tiles, E's buttons) when league_config bets.live is on for
anyone (bets.hub_live): the published page can't know its viewer, and the GM Worker's BETS_LIVE says
no to anyone not on. Off, D shows one line ("Bets start when the commissioner turns them on.") and
the lines' record; E is left out; F shows only when the season's pots are decided.

THE TEXT RULE (PROJECT_BRIEF s.3): short lines; what a manager might ask goes in the cards' i.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from .text import chance1, md_text

OFF_TEXT = "Bets start when the commissioner turns them on."
MATCHED_ON_CARD = 3
SETTLED_SHOWN = 5


def _clock(dt: datetime) -> str:
    h = dt.strftime("%I").lstrip("0") or "12"
    return f"{h}:{dt:%M} {dt:%p}"


def _href(gm: str, key: str) -> str:
    """The GM page with the bet slip open on a market: <gm_url>#bet=<key> (its page reads it, never sends; the
    trade ideas' #ask= link's rule, ideas_card.gm_href)."""
    from urllib.parse import quote
    return f"{gm.split('#', 1)[0]}#bet={quote(key, safe='')}"


def _short(b: dict) -> str:
    """A bet in one short line: "Dana to beat Marcus \u00b7 +120 \u00b7 $10" (bets.describe's words)."""
    from .. import bets
    mk = b["market"]
    kind = bets.kind_of(mk)
    words = bets.describe(mk, b["side"], b.get("line"))
    if kind == "custom" and len(words) > 48:
        words = words[:47].rstrip() + "\u2026"
    odds = "" if kind in ("spread", "total") and not b.get("custom_odds") else f" \u00b7 {bets.odds_text(int(b['odds']))}"
    return f"{words}{odds} \u00b7 ${int(b['stake_cents']) // 100}"


def _wk(b: dict) -> str:
    mk = b["market"]
    return f"Wk {mk['week']} \u00b7 " if mk.get("k") == "m" else ""


# =============================================================================
# A: the matchup cards' Bet links (first load)
# =============================================================================

def strip(base, now: datetime, mus: list) -> dict:
    from .. import bets, price_lock
    from ..simulator_betting import matchup_id
    from .data import gm_chat_url
    r = bets.rules()
    gm = gm_chat_url()
    if not bets.hub_live(r) or not gm:
        return {"on": False, "text": "", "by": {}, "error": None}
    tip = price_lock.first_tip(now.date())
    if tip is None:
        text = "Bets open all day \u00b7 no games today"
    elif now < tip:
        text = f"Bets open until the first tip \u00b7 {_clock(tip)}"
    else:
        text = "Bets reopen after 12:01 AM"
    led = bets.read_ledger(base) or {}
    by = {}
    for mu in mus:
        a, b = mu["a"], mu["b"]
        mid = matchup_id(a, b)
        week = int(str(mu["id"]).split("-")[0].lstrip("w"))
        matched = [x for x in led.get("bets") or [] if x.get("market", {}).get("k") == "m"
                   and int(x["market"]["week"]) == week and x["market"]["id"] == mid
                   and x.get("state") in ("matched", "settled")]
        by[mu["id"]] = {"href": {k: _href(gm, f"m:{week}:{mid}:{k}") for k in ("spread", "total", "moneyline")},
                        "matched": [f"{x['proposer']} v {x['accepter']}: {_short(x)}" for x in matched[-MATCHED_ON_CARD:]]}
    return {"on": True, "text": text, "by": by, "error": None}


def strip_soft(base, now: datetime, mus: list, echo=print) -> dict:
    try:
        return strip(base, now, mus)
    except Exception as e:                       # noqa: BLE001 -- the cards keep their plain tiles
        err = f"{type(e).__name__}: {e}".splitlines()[0][:300]
        echo(f"THE MATCHUP CARDS' BET LINKS FAILED (the hub goes on, plain tiles): {err}")
        return {"on": False, "text": "", "by": {}, "error": err}


# =============================================================================
# D, E, F: League > Money's bets
# =============================================================================

def build(inp: dict) -> dict:
    from .. import bets, lines_calibration
    from .data import gm_chat_url
    base = inp.get("base") or "."                 # reviewer 12-18: the made-up league has none (league.py's readers do the same)
    managers = list(inp["managers"])
    r = bets.rules()
    gm = gm_chat_url()
    on = bets.hub_live(r) and bool(gm)
    led = bets.read_ledger(base) or {}
    rows = led.get("bets") or []
    settled = [b for b in rows if b.get("state") == "settled"]
    matched = [b for b in rows if b.get("state") == "matched"]
    openp = [b for b in rows if b.get("state") in ("open", "confirming") and b.get("receiver") is None]
    nets = bets.bet_nets(rows, managers)
    out = {"on": on, "off": "" if on else OFF_TEXT, "error": None,
           "meta": f"{len(settled)} settled \u00b7 {len(matched) + len(openp)} open" if rows else "",
           "nets": [], "open": [], "settled": [], "settled_n": str(len(settled)), "record": None,
           "season": [], "custom": None, "settle": None, "as_of": ""}
    if settled or matched:
        for m in sorted(managers, key=lambda x: (-nets[x], x)):
            out["nets"].append({"m": m, "v": bets.usd(nets[m], sign=True),
                                "dir": "up" if nets[m] > 0 else "down" if nets[m] < 0 else "flat"})
    for b in matched + openp:
        st = b["state"]
        who = (f"{b['proposer']} v {b['accepter']}" if st != "open" else b["proposer"])
        out["open"].append({"t": f"{_wk(b)}{who}: {_short(b)}",
                            "chip": {"matched": "Matched", "confirming": "Confirming", "open": "Open to all"}[st]})
    for b in sorted(settled, key=lambda x: str(x.get("settled_at") or ""), reverse=True)[:SETTLED_SHOWN]:
        res = b.get("result")
        if res in ("push", "void"):
            rt, d = res.capitalize(), "flat"
        else:
            winner = b["proposer"] if res == "proposer" else b["accepter"]
            amt = abs(int(b.get("net_cents") or bets.net_of(b, res)[b["proposer"]]))
            rt, d = f"{winner} +{bets.usd(amt)}", "up"
        out["settled"].append({"t": f"{_wk(b)}{_short(b)}", "r": rt, "dir": d})
    rec = lines_calibration.summary(base)
    if rec.get("n"):
        def row(label, r):                           # CV1: the season, then the current engine's weeks
            return {"t": label, "n": f"{r['n']} matchup{'' if r['n'] == 1 else 's'}", "fav": r["fav"], "cover": r["cover"],
                    "over": r["over"]}
        out["record"] = [row("Season", rec)] + (
            [row(f"Since Wk {rec['since']['week']}", rec["since"])] if rec["since"] else [])
    if on:
        latest = inp.get("latest")
        if latest:
            for mk in bets.season_markets(latest, {}):
                out["season"].append({"id": mk["id"], "label": mk["label"],
                                      "rows": [{"m": s["m"], "t": f"{chance1(s['chance'])} \u00b7 {bets.odds_text(s['yes'])}",
                                                "href": _href(gm, f"s:{mk['id']}:{s['m']}")}
                                               for s in mk["sides"] if s["open"]]})
            if latest.get("as_of"):
                out["as_of"] = f"Priced {md_text(datetime.fromisoformat(latest['as_of']).date())}"
        out["custom"] = _href(gm, "c")
    pots = bets.pots_cents(inp["season"], {"weekly_scores": inp.get("weekly_scores") or {}},
                           {"weeks": inp.get("weeks") or []}, managers)
    if pots is not None or settled:
        sm = bets.season_money(managers, nets, pots)
        out["settle"] = {"final": sm["final"],
                         "rows": [{"m": m, "pots": None if x["pots"] is None else bets.usd(x["pots"], sign=True),
                                   "bets": bets.usd(x["bets"], sign=True), "net": bets.usd(x["net"], sign=True),
                                   "dir": "up" if x["net"] > 0 else "down" if x["net"] < 0 else "flat"}
                                  for m, x in sorted(sm["rows"].items(), key=lambda kv: (-kv[1]["net"], kv[0]))],
                         "pays": [{"from": p["from"], "to": p["to"], "v": bets.usd(p["cents"])} for p in sm["payments"]],
                         "head": "The season's money" if sm["final"] else "Bets so far"}
    return out


def build_soft(inp: dict) -> dict:
    try:
        return build(inp)
    except Exception as e:                       # noqa: BLE001 -- the Money view goes on
        err = f"{type(e).__name__}: {e}".splitlines()[0][:300]
        print(f"LEAGUE > MONEY > BETS FAILED (the hub goes on): {err}")
        return {"on": False, "off": OFF_TEXT, "error": err, "meta": "", "nets": [], "open": [], "settled": [],
                "settled_n": "0", "record": None, "season": [], "custom": None, "settle": None, "as_of": ""}
