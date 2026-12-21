"""
hub_v2/ideas_card.py -- a trade idea (V3, claude/HANDOFF_V3_ADVICE_TRADE_IDEAS_2026-12-11.md s.2c), redone
by R2a (claude/HANDOFF_R2A_MY_TEAM_TRADE_CENTER_2026-12-14.md s.2.4; the mock's screen B, approved 12-13).
Ideas live ONLY in the Trade Center now (My team > Front office; hub_v2/trade_center): Market > Advice keeps
one line that links there (Nick 12-13: "ideas living only here and advice just linking here is fine").

Its strings come from modules/trade_ideas.team_view: each idea's card is G2's own gm_trade.card, from his
side; the numbers are V3's own. The idea, top to bottom:
  - a short row (the Trade Center's list): the swap (the card's own side lines) and the two "Helps" lines;
    a tap opens the rest (a <details>: static HTML, no script);
  - the pills ("Schedule fit", "Priced for Rebuild") and the day it takes effect;
  - the swap first: each side's items in its team's colour ("Dana gets"), split from the card's own line
    (trade_ideas.side_items);
  - one "Helps" line per side (V3's why lines);
  - the numbers behind a tap (G2's table, the engine's drops and adds, the picks' bars, the footer);
  - the footer "Price it in your GM ›": the GM page with the trade written into its box (#ask=, the trade's
    own request after trade_ideas.ASK_HEAD). It never sends: pricing uses one of the day's 3 only when the
    manager taps Send. Shown to a viewer on either side of the trade (viewer_css), never to anyone else.

    idea_html(x, m, cls_of, gm_url) -> str     x: one of team_view's ideas, m the team page's manager
    card_html(c, head=True) -> str             G2's card (head=False: without its "from" and side lines)
                                               R4 (Nick 12-16): each chance before and after, and its change, at one
                                               decimal, each rounded once from the cell's "raw" (the engine's
                                               before, after and change: gm_trade.card); the engine's dates and
                                               weeks in the hub's words. A card priced before "raw" keeps its own
                                               strings: a printed "43.5%" can't be rounded again honestly.
    viewer_css(managers) -> str                the GM link's rule, per manager
    CSS                                        rides in the Front office part (the Trade Center)

Hub text rule (brief s.3): labels, numbers and one short line each; the method is in the tip
(infotips.TIPS["trade_ideas"], the Trade Center's ⓘ).
"""

from __future__ import annotations

from urllib.parse import quote

from .text import clean, hub_words, pct1, pct_move1

TITLE = "Trade ideas"
DOT = " · "
ERROR_TEXT = "Trade ideas couldn't be made tonight."

CSS = """
.ti-idea{display:flex;flex-direction:column;gap:var(--space-6);padding:var(--space-10) 0;border-top:var(--hairline) solid var(--line-soft)}
.ti-idea:first-of-type{border-top:0}
.ti-why{font-size:var(--type-meta-size);color:var(--ink-2);margin:0;line-height:var(--type-meta-lh)}
.ti-side{font-size:var(--type-body-size);font-weight:800;margin:0}
.ti-mv{font-size:var(--type-small-size);color:var(--ink-3);margin:0;overflow-wrap:anywhere}
.ti-cmp td em{display:block;font-style:normal;font-size:var(--type-small-size);color:var(--ink-3)}
.ti-cmp td .ar-up{color:var(--up)} .ti-cmp td .ar-down{color:var(--down)}
.ti-cmp td span{white-space:nowrap}
.ti-pk{display:flex;flex-direction:column;gap:var(--space-4)}
.ti-pk p{margin:0;font-size:var(--type-meta-size)}
.ti-bar{display:grid;grid-template-columns:4.5em minmax(0,1fr) 3em;column-gap:var(--space-6);align-items:center;font-size:var(--type-small-size)}
.ti-b{height:var(--space-6);background:var(--surface-sunken);border-radius:var(--radius-pill);overflow:hidden}
.ti-b span{display:block;height:100%;background:var(--accent)}
.ti-bar b{text-align:right}
.ti-h{grid-column:1/-1;font-size:var(--type-small-size);color:var(--ink-3);overflow-wrap:anywhere}
.ti-foot{font-size:var(--type-small-size);color:var(--ink-3);margin:0}
.ti-card{display:flex;flex-direction:column;gap:var(--space-8);padding:0 0 var(--space-10)}
.ti-top{display:flex;justify-content:space-between;align-items:center;gap:var(--space-8);flex-wrap:wrap}
.ti-swap{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--space-8)}
.ti-sd{display:flex;flex-direction:column;gap:var(--space-2);min-width:0;padding:var(--space-8) var(--space-10);border-radius:var(--radius-9);background:var(--team-tint,var(--surface-sunken))}
.ti-sd .lh-label{color:var(--team-ink,var(--ink-3))}
.ti-sd b{font-size:var(--type-body-size);font-weight:700;color:var(--ink);overflow-wrap:anywhere}
.ti-help{margin:0;font-size:var(--type-body-size);font-weight:700;color:var(--team,var(--ink-2))}
.ti-nums>summary{list-style:none;display:inline-flex;align-items:center;min-height:var(--tap-min);font-size:var(--type-meta-size);font-weight:700;color:var(--accent);cursor:pointer}
.ti-nums>summary::-webkit-details-marker{display:none}
.ti-nums[open]>summary{margin-bottom:var(--space-4)}
.ti-gm{display:none}
"""


def _pair(x: dict) -> tuple:
    """(value, change, dir) of a cell: a chance's from its raw numbers (0-1), all three at
    one decimal (Nick 12-16: a move's or trade's effect on a chance; the change is after minus before as printed), any
    other (money, a keep chance) as the engine wrote it."""
    raw = x.get("raw")
    if not raw:
        return x.get("v") or "", x.get("d") or "", x.get("dir") or ""
    b, a, _c = (100.0 * float(v) for v in raw)
    # the change is the two PRINTED numbers' difference (Nick 12-16, "(b)": before, after and
    # change agree on the card), so it can be up to 0.05 off the engine's own change
    d, dr = pct_move1(round(a, 1) - round(b, 1))
    return f"{pct1(b)} → {pct1(a)}", f"{d}%" if d else "0.0%", dr


def _cell(x: dict) -> str:
    v, d, dr = _pair(x)
    cls = {"up": "ar-up", "down": "ar-down"}.get(dr, "")
    return ("<td>" + clean(v)
            + (f' <span class="{cls}">{clean(d)}</span>' if d else "")
            + ("&nbsp;~" if x.get("noise") else "")
            + (f'<em>{clean(x["sub"])}</em>' if x.get("sub") else "") + "</td>")


def card_html(c: dict, head: bool = True) -> str:
    """G2's trade card (gm_trade.card's strings) as hub HTML: the window, the sides, the engine's drops and
    adds, the two-column table, the picks' bars with each slot's history, the footer. head=False (R2a: the
    idea's numbers, under its own swap): without the window and the side lines."""
    o = []
    if head:
        o.append(f'<p class="ar-line"><b>{clean(hub_words(c["from"]))}</b></p>')
        o += [f'<p class="ti-side">{clean(s)}</p>' for s in c["sides"]]
    o += [f'<p class="ti-mv">{clean(hub_words(s))}</p>' for s in c.get("drops") or []]
    o.append('<table class="ar-cmp ti-cmp"><tr><th></th>' + "".join(f"<th>{clean(x)}</th>" for x in c["cols"])
             + "</tr>" + "".join("<tr><td>" + clean(hub_words(r["label"])) + "</td>" + "".join(_cell(x) for x in r["cells"])
                                 + "</tr>" for r in c["rows"]) + "</table>")
    for p in c.get("picks") or []:
        o.append(f'<div class="ti-pk"><p><b>{clean(p["h"])}</b> · {clean(p["sub"])}</p>')
        for b in p["bars"]:
            if b.get("p"):
                o.append(f'<div class="ti-bar"><span>{clean(b["k"])}</span><span class="ti-b"><span '
                         f'style="width:{clean(b["w"])}"></span></span><b>{clean(b["p"])}</b>'
                         f'<span class="ti-h">{clean(b["h"])}</span></div>')
            else:
                o.append(f'<div class="ti-bar"><span>{clean(b["k"])}</span><span class="ti-h">{clean(b["h"])}</span></div>')
        o.append("</div>")
    o += [f'<p class="ti-foot">{clean(hub_words(s))}</p>' for s in c.get("foot") or []]
    return "".join(o)


def viewer_css(managers) -> str:
    """The GM link shows to a viewer on either side of the idea (#hub[data-viewer], the "I'm..." pick):
    his GM prices trades of his own team only (gm_trade.seen_by)."""
    import re
    out = []
    for m in managers:
        if not re.fullmatch(r"[A-Za-z0-9 _.\-]+", m or ""):
            raise ValueError(f"{m!r}: not a manager name the viewer rule can quote")
        out.append(f'#hub[data-viewer="{m}"] .ti-gm[data-ti-of*="|{m}|"]{{display:inline-flex}}')
    return "".join(out)


def gm_href(gm_url: str, ask: str) -> str:
    """The GM page with the trade in its box: <gm_url>#ask=<the text, URI-encoded> (its page reads it, never sends)."""
    return f"{gm_url.split('#', 1)[0]}#ask={quote(ask, safe='')}"


def idea_html(x: dict, m: str, cls_of: dict, gm_url: str = None) -> str:
    """One idea in the Trade Center: the short row, and behind it the redone card (screen B)."""
    c = x["card"]
    why = [hub_words(w) for w in x["why"]]
    tcls = lambda who: clean((cls_of.get(who) or {}).get("cls", ""))
    o = [f'<details class="tc-idea" data-ti-idea="{clean(x["id"])}"><summary><span class="tc-irt">'
         f'<span>{clean(DOT.join(c["sides"]))}</span>'
         + "".join(f"<small>{clean(w)}</small>" for w in why)
         + '</span><span class="tc-go" aria-hidden="true">&rsaquo;</span></summary><div class="ti-card">']
    pills = [p for p in (x.get("fit"), x.get("steer")) if p]
    o.append('<div class="ti-top"><span class="ar-pills">'
             + "".join(f'<span class="ar-pill">{clean(p)}</span>' for p in pills)
             + f'</span><span class="lh-meta">{clean(hub_words(c["from"]))}</span></div><div class="ti-swap">')
    for sd in x["sides"]:
        o.append(f'<div class="ti-sd {tcls(sd["m"])}"><span class="lh-label">{clean(sd["m"])} gets</span>'
                 + ("".join(f"<b>{clean(it)}</b>" for it in sd["items"]) or "<b>nothing</b>") + "</div>")
    o.append("</div>")
    for who, w in zip([sd["m"] for sd in x["sides"]], why):
        o.append(f'<p class="ti-help {tcls(who)}">{clean(w)}</p>')
    if x.get("value"):                       # SG1: each side's value, his first (trade_ideas.value_line)
        o.append(f'<p class="ti-mv">{clean("Value: " + DOT.join(x["value"]))}</p>')
    o.append(f'<details class="ti-nums"><summary>The numbers</summary>{card_html(c, head=False)}</details>')
    if gm_url:
        of = "|" + "|".join(sd["m"] for sd in x["sides"]) + "|"
        o.append(f'<div class="lh-divider v2-mfoot"><span class="v2-note"></span>'
                 f'<a class="lh-link v2-tap ti-gm" data-ti-of="{clean(of)}" href="{clean(gm_href(gm_url, x["ask"]))}">'
                 'Price it in your GM&nbsp;&rsaquo;</a></div>')
    o.append("</div></details>")
    return "".join(o)
