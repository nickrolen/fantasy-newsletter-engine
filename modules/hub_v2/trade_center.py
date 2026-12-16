"""
hub_v2/trade_center.py -- R2a: the Trade Center, a card on My team > Front office
(claude/HANDOFF_R2A_MY_TEAM_TRADE_CENTER_2026-12-14.md s.2.3; the mock Nick approved
12-13, claude/REDESIGN_MOCK_BATCH2_2026-12-12.md screen A). Nick, 12-13: "the trade
center should be like everything trades - trade block (could even have some basic
scouting info on the other 3 teams here) should have a bigger visual slice of the pie
(trade history as a sidenote at the bottom is a-ok tho)... ideas living only here".

    gather(base, payload, inp) -> inp["tc"]     the inputs (front_office.gather calls it)
    compose(inp, m) -> model                    PURE: strings only
    html(model, cls_of, gm_url, slot) -> str    the card (front_office.part_html places it)
    CSS                                          rides in the Front office part

EVERY NUMBER IS THE ENGINE'S (s.3; nothing is recounted here, only printed):
  header      the trade deadline (move_ledger.trade_deadline, the ledger's and the
              block's own date) and its days left (the dates' difference). The
              offers chip waits for T2 (TRADES_LIVE, a Worker setting: its offers
              live in the Worker's D1, which no hub build reads): no chip, no text.
  the block   hub_state.trade_block_view (trade_block.current: the file less a
              player no longer on that roster): each team's stance, its listed
              players (Untouchable / On the block, position, NBA team, "since
              Dec 3"), its "looking for" line (R2a), "Nothing listed." Every team.
  scouting    the other three teams, each from its own source:
                status      V5's team status (payload team_status: the label)
                standing    League > Standings' row (rank, record)
                title odds  gm_scout._odds' League Champion (the races' number), whole %
                strong at   Team > Stats' rows ranked 1st (tone "top"), the Front
                            office's own stat set (front_office.RANK_KEYS), in its order
                short at    PF1's positional-fit seats (hub_v2/fit.team_fit, Team >
                            Roster's line: the next 3 weeks' starts lost)
                top picks   the pick tracker (gm_snapshot.draft_picks: changed hands;
                            every other pick its original team's), rounds up to
                            trade_ideas.premium_rounds (V3's "premium" picks), every
                            draft the tracker holds
                adds left   the team page's own count (v2.teams[m].adds_left)
  ideas       trade_ideas.team_view (V3's strings; each card is G2's gm_trade.card):
              one short row each (the swap and the two "Helps" lines); a tap opens
              the full card (ideas_card.idea_html, screen B).
  history     front_office.trades (gm_scout._trades: per partner and the last month)
"""

from __future__ import annotations

from datetime import date
from urllib.parse import quote

from .text import clean, chance1

DOT = " · "
DASH = "—"
ORD = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}
TITLE = "Trade Center"
EMPTY_IDEAS = "No trade idea for this team today."
STRONG_MAX = 2                          # "strong at": at most two stats (Team > Stats has them all)


class TradeCenterError(RuntimeError):
    """A Trade Center input is missing or inconsistent (the Front office fails softly)."""


def _ord(n: int) -> str:
    return ORD.get(int(n), f"{int(n)}th")


# =============================================================================
# gather: the inputs
# =============================================================================

def gather(base, payload: dict, inp: dict) -> dict:
    """The Trade Center's own inputs (front_office.gather's inp carries the
    standings, the odds, Team > Stats, Market > Advice and the trades)."""
    from .. import gm_snapshot, move_ledger as ml, trade_ideas as ti
    from ..data_loader import CURRENT_SEASON
    order = list(inp["managers"])
    v2 = payload["v2"]
    tb = payload.get("trade_block")
    if not tb or not tb.get("cards"):
        raise TradeCenterError("the trade block wasn't built on this run")
    ts = (payload.get("team_status") or {}).get("teams") or {}
    if set(ts) != set(order):
        raise TradeCenterError("the payload predates V5 (no team status for every team)")
    sched = (v2.get("sched") or {}).get("teams") or {}
    dp = gm_snapshot.draft_picks(base, order, CURRENT_SEASON)
    return {"block": tb, "deadline": ml.trade_deadline(),
            "status": {m: ts[m]["label"] for m in order},
            "fit": {m: (sched.get(m) or {}).get("fit") for m in order},
            "picks": dp, "premium": ti.Rules.from_config().premium_rounds,
            "adds_left": {m: str(v2["teams"][m]["adds_left"]) for m in order}}


# =============================================================================
# compose: the strings
# =============================================================================

def compose(inp: dict, m: str, trades_model: dict) -> dict:
    """One team's Trade Center (strings only). trades_model: front_office.trades(inp, m)."""
    tc = inp["tc"]
    today = inp["today"]
    dl = tc["deadline"]
    left = (dl - today).days
    if left < 0:
        chips = ["The trade deadline has passed"]
    elif left == 0:
        chips = ["Last day to trade"]
    else:
        chips = [f"{left} day{'s' if left != 1 else ''} left"]
    return {"m": m, "deadline": f"Deadline {dl:%a} {dl:%b} {dl.day}", "chips": chips,
            "block": block(tc["block"], inp["managers"]), "foot": tc["block"].get("foot") or "",
            "scout": [scout(inp, o) for o in inp["managers"] if o != m],
            "ideas": ideas(inp, m), "history": history(trades_model)}


def block(tb: dict, order: list) -> list:
    """Every team's block, in the view's order (the power rankings'): the
    stance, the listed players with their list, the "looking for" line."""
    by = {c["manager"]: c for c in tb["cards"]}
    if set(by) != set(order):
        raise TradeCenterError(f"the trade block's teams {sorted(by)} are not the league's {sorted(order)}")
    out = []
    for c in tb["cards"]:
        rows = []
        for lst in c["lists"]:
            if lst.get("key") not in ("block", "untouchable"):
                raise TradeCenterError(f"{c['manager']}'s trade block has a list {lst.get('key')!r}")
            for r in lst["rows"]:
                rows.append({"name": r["name"], "card": r.get("card") or "", "list": lst["label"], "key": lst["key"],
                             "sub": f"{r['pos']}{DOT}{r['nba']}{DOT}{r['since_day']}"})
        out.append({"m": c["manager"], "stance": c["mode"]["text"], "kind": c["mode"]["kind"],
                    "rows": rows, "empty": c["empty"], "looking": c.get("looking") or "",
                    "looking_since": c.get("looking_since") or ""})
    return out


def _strong(inp: dict, o: str) -> str:
    from .front_office import RANK_KEYS
    if inp.get("tstats") is None:
        return DASH
    have = inp["tstats"].get(o) or {}
    tops = [have[k]["label"] for k in RANK_KEYS if k in have and have[k].get("tone") == "top"]
    if not tops:
        return DASH
    return ", ".join(tops[:STRONG_MAX]) + (f" +{len(tops) - STRONG_MAX}" if len(tops) > STRONG_MAX else "")


def _short(fit) -> str:
    if not fit:
        return "Nothing lost"
    pos = [s for s, _n in fit["seats"]]
    n = int(fit["lost"])
    return f"{', '.join(pos)} ({n} start{'s' if n != 1 else ''})"


def picks_held(dp: dict, managers: list, premium: int) -> dict:
    """{manager: [(year, round, original owner)]} for rounds 1..premium of
    every draft the tracker holds: a changed-hands pick its owner's, every
    other its original team's (gm_snapshot.draft_picks' own rule)."""
    out = {m: [] for m in managers}
    for y in sorted(dp["drafts"], key=int):
        moved = {(int(x["round"]), x["from"]): x["owner"] for x in dp["drafts"][y]["changed_hands"]}
        for r in range(1, int(premium) + 1):
            for o in managers:
                out[moved.get((r, o), o)].append((int(y), r, o))
    return out


def _picks(inp: dict, o: str) -> str:
    tc = inp["tc"]
    held = picks_held(tc["picks"], list(inp["managers"]), tc["premium"])[o]
    if not held:
        return "None"
    by = {}
    for y, r, frm in held:
        by.setdefault(y, []).append(_ord(r) + ("" if frm == o else f" ({frm}'s)"))
    return DOT.join(f"{y} {', '.join(v)}" for y, v in sorted(by.items()))


def scout(inp: dict, o: str) -> dict:
    from .data import pct0
    row = next((r for r in inp["standings"] if r["m"] == o), None)
    if row is None:
        raise TradeCenterError(f"League > Standings has no row for {o}")
    t = inp["odds"][o].get("title")
    tc = inp["tc"]
    return {"m": o, "status": tc["status"][o], "standing": f"{_ord(int(row['rank']))}{DOT}{row['record']}",
            "odds": DASH if t is None else chance1(t), "strong": _strong(inp, o), "short": _short(tc["fit"][o]),
            "picks": _picks(inp, o), "adds": tc["adds_left"][o]}


def ideas(inp: dict, m: str) -> dict:
    """V3's ideas for this team (Market > Advice's team view carries them:
    trade_ideas.team_view): the rows, the note, or the error."""
    adv = inp.get("advice") or {}
    tv = (adv.get("teams") or {}).get(m) or {}
    iv = tv.get("ideas")
    if iv is None:
        return {"rows": [], "note": "", "error": False, "off": True}
    return {"rows": list(iv.get("ideas") or []), "note": iv.get("note") or "", "error": bool(iv.get("error")),
            "off": False}


def history(tr: dict) -> str:
    if not tr["rows"]:
        return tr["note"]
    return tr["line"] + (f"{DOT}last one {tr['last']}" if tr["last"] else "")


# =============================================================================
# the card
# =============================================================================

CSS = """
.tc-chips{display:flex;flex-wrap:wrap;gap:var(--space-6)}
.tc-sub{margin:var(--space-4) 0 0;font-size:var(--type-label-size);font-weight:800;letter-spacing:var(--type-label-ls);text-transform:uppercase;color:var(--ink-3)}
.tc-blocks{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--space-8)}
.tc-team{display:flex;flex-direction:column;gap:var(--space-6);min-width:0;padding:var(--space-10);border:var(--hairline) solid var(--line);border-radius:var(--radius-12);background:var(--surface)}
.tc-hd{display:flex;flex-wrap:wrap;align-items:center;gap:var(--space-4) var(--space-6);min-width:0}
.tc-hd>b{font-size:var(--type-row-size);font-weight:800;min-width:0}
.tc-hd .lh-mono{--s:var(--mono-28)}
.tc-st{margin-left:auto;flex:none;font-size:var(--type-small-size);font-weight:800;border-radius:var(--radius-pill);padding:var(--space-2) var(--space-8);background:var(--surface-sunken);color:var(--ink-2)}
.tc-st--buy{background:var(--grade-a-tint);color:var(--up)}
.tc-st--sell{background:var(--status-out-tint);color:var(--down)}
.tc-row{display:flex;flex-direction:column;min-width:0}
.tc-row .v2-pl,.tc-row>span:first-child{font-size:var(--type-body-size);font-weight:700;text-align:left;overflow-wrap:anywhere}
.tc-row .lh-sub{overflow-wrap:anywhere}
.tc-none{font-size:var(--type-meta-size);color:var(--ink-3)}
.tc-look{font-size:var(--type-meta-size);font-weight:600;color:var(--ink-2);overflow-wrap:anywhere}
.tc-look .lh-label{display:block}
.tc-scouts{display:flex;flex-direction:column;gap:var(--space-8)}
.tc-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:var(--space-6) var(--space-10)}
.tc-grid>span{display:flex;flex-direction:column;min-width:0;font-size:var(--type-meta-size);font-weight:700;color:var(--ink);overflow-wrap:anywhere}
.tc-ideas{display:flex;flex-direction:column}
.tc-idea{border-top:var(--hairline) solid var(--line-soft)}
.tc-idea>summary{list-style:none;display:flex;justify-content:space-between;align-items:center;gap:var(--space-8);min-height:var(--tap-min);padding:var(--space-8) 0;cursor:pointer}
.tc-idea>summary::-webkit-details-marker{display:none}
.tc-irt{display:flex;flex-direction:column;gap:var(--space-2);min-width:0;font-size:var(--type-body-size);font-weight:600;color:var(--ink);overflow-wrap:anywhere}
.tc-irt small{font-size:var(--type-meta-size);font-weight:600;color:var(--ink-3)}
.tc-go{flex:none;color:var(--accent);font-size:var(--type-display-sm-size);transition:transform .15s}
.tc-idea[open]>summary .tc-go{transform:rotate(90deg)}
.tc-idea[open]>summary small{display:none}
.tc-hist{margin:0;padding-top:var(--space-8);border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-meta-size);color:var(--ink-3)}
.tc-hist b{color:var(--ink-2)}
"""


def _team_cls(cls_of: dict, m: str) -> str:
    return (cls_of.get(m) or {}).get("cls", "")


def _mono(cls_of: dict, m: str) -> str:
    t = cls_of.get(m) or {}
    if not t:
        return ""
    return f'<span class="lh-mono {clean(t.get("cls", ""))}" aria-hidden="true">{clean(t.get("mono", ""))}</span>'


def _pl(name: str, card: str) -> str:
    from .page import _pl as pl
    return pl(name, card, "v2-pl v2-tap")


def html(model: dict, cls_of: dict, gm_url: str = None, slot: str = "", info: str = "") -> str:
    """The Trade Center card (data-fo-card="trade"). cls_of: {manager: the
    view's team dict (cls, mono)}; info: the card's InfoTip (front_office's)."""
    from . import ideas_card as ic
    m = model["m"]
    o = ['<section class="lh-card v2-fo-tc" data-fo-card="trade">'
         '<div class="v2-fo-head"><span class="v2-fo-ti"><h2 class="lh-eyebrow">' + clean(TITLE) + "</h2>" + info
         + f'</span><span class="lh-meta">{clean(model["deadline"])}</span></div>'
         '<div class="tc-chips">' + "".join(f'<span class="v2-fo-chip">{clean(c)}</span>' for c in model["chips"])
         + "</div>"]
    # the block: the biggest part (Nick 12-13)
    o.append('<p class="tc-sub">The block</p><div class="tc-blocks" data-tc="block">')
    for b in model["block"]:
        kind = {"buy": " tc-st--buy", "sell": " tc-st--sell"}.get(b["kind"], "")
        o.append(f'<div class="tc-team {clean(_team_cls(cls_of, b["m"]))}" data-tc-team="{clean(b["m"])}">'
                 f'<div class="tc-hd">{_mono(cls_of, b["m"])}<b>{clean(b["m"])}</b>'
                 f'<span class="tc-st{kind}">{clean(b["stance"])}</span></div>')
        for r in b["rows"]:
            o.append(f'<div class="tc-row" data-tc-row="{clean(r["key"])}">{_pl(r["name"], r["card"])}'
                     f'<span class="lh-sub">{clean(r["list"])}{DOT}{clean(r["sub"])}</span></div>')
        if not b["rows"]:
            o.append(f'<span class="tc-none">{clean(b["empty"])}</span>')
        if b["looking"]:
            o.append(f'<div class="tc-look" data-tc-look><span class="lh-label">Looking for</span>'
                     f'{clean(b["looking"])}' + (f' <span class="lh-sub">{clean(b["looking_since"])}</span>'
                                                 if b["looking_since"] else "") + "</div>")
        o.append("</div>")
    o.append("</div>")
    if model["foot"]:
        o.append(f'<p class="lh-sub">{clean(model["foot"])}</p>')
    # scouting: the other three teams
    o.append('<p class="tc-sub">Scouting</p><div class="tc-scouts" data-tc="scout">')
    for s in model["scout"]:
        cells = (("Standing", s["standing"]), ("Title odds", s["odds"]), ("Adds left", s["adds"]),
                 ("Strong at", s["strong"]), ("Short at", s["short"]), ("Top picks", s["picks"]))
        o.append(f'<div class="tc-team {clean(_team_cls(cls_of, s["m"]))}" data-tc-scout="{clean(s["m"])}">'
                 f'<div class="tc-hd">{_mono(cls_of, s["m"])}<b>{clean(s["m"])}</b>'
                 f'<span class="tc-st">{clean(s["status"])}</span></div><div class="tc-grid">'
                 + "".join(f'<span><span class="lh-label">{clean(k)}</span>{clean(v)}</span>' for k, v in cells)
                 + "</div></div>")
    o.append("</div>")
    # the ideas: short rows, each opening its full card
    iv = model["ideas"]
    if not iv.get("off"):
        o.append('<p class="tc-sub">Ideas from the engine</p><div class="tc-ideas" data-tc="ideas">')
        if iv["error"]:
            o.append(f'<p class="v2-p">{clean(ic.ERROR_TEXT)}</p>')
        else:
            if iv["note"]:
                o.append(f'<p class="lh-sub">{clean(iv["note"])}</p>')
            if not iv["rows"] and not iv["note"]:
                o.append(f'<p class="lh-sub">{clean(EMPTY_IDEAS)}</p>')
            for x in iv["rows"]:
                o.append(ic.idea_html(x, m, cls_of, gm_url))
        o.append("</div>")
    o.append(f'<div class="lh-divider v2-mfoot v2-fo-foot2"><p class="tc-hist" data-fo-card-part="history">'
             f'<b>Trades</b>{DOT}{clean(model["history"])}</p>'
             f'<span class="v2-fo-links"><a class="lh-link v2-tap" href="#/league/history/trades">History &rsaquo;</a>'
             "</span></div></section>")
    return "".join(o)
