"""
hub_v2/ideas_card.py -- V3 (claude/HANDOFF_V3_ADVICE_TRADE_IDEAS_2026-12-11.md s.2c): the "Trade ideas" card
on each team's Advice page. ONE self-contained component (a hub redesign review is coming): its strings come
from modules/trade_ideas.team_view (each idea's card is G2's own gm_trade.card, from his side: both teams'
lines, each traded player's keep chance, the picks' slot odds with "Picks aren't in the odds above.", the
date it takes effect), its CSS is CSS below (page_advice adds it to the page's), its tip is
infotips.TIPS["trade_ideas"]. It rides in the team's lazy Advice part (publish: advice_team_parts).

    html(iv, m) -> str      iv: trade_ideas.team_view's {"ideas", "note", "error"}

Hub text rule (brief s.3): labels, numbers and one short line each (why it helps each side; "Priced for
Rebuild" when his status steered it); the method is in the tip.
"""

from __future__ import annotations

from .text import clean

TITLE = "Trade ideas"
ERROR_TEXT = "Trade ideas couldn't be made tonight."

CSS = """
.ti-idea{display:flex;flex-direction:column;gap:var(--space-6);padding:var(--space-10) 0;border-top:var(--hairline) solid var(--line-soft)}
.ti-idea:first-of-type{border-top:0}
.ti-why{font-size:var(--type-meta-size);color:var(--ink-2);margin:0;line-height:var(--type-meta-lh)}
.ti-side{font-size:var(--type-body-size);font-weight:800;margin:0}
.ti-mv{font-size:var(--type-small-size);color:var(--ink-3);margin:0;overflow-wrap:anywhere}
.ti-cmp td em{display:block;font-style:normal;font-size:var(--type-small-size);color:var(--ink-3)}
.ti-cmp td .ar-up{color:var(--up)} .ti-cmp td .ar-down{color:var(--down)}
.ti-pk{display:flex;flex-direction:column;gap:var(--space-4)}
.ti-pk p{margin:0;font-size:var(--type-meta-size)}
.ti-bar{display:grid;grid-template-columns:4.5em minmax(0,1fr) 3em;column-gap:var(--space-6);align-items:center;font-size:var(--type-small-size)}
.ti-b{height:var(--space-6);background:var(--surface-sunken);border-radius:var(--radius-pill);overflow:hidden}
.ti-b span{display:block;height:100%;background:var(--accent)}
.ti-bar b{text-align:right}
.ti-h{grid-column:1/-1;font-size:var(--type-small-size);color:var(--ink-3);overflow-wrap:anywhere}
.ti-foot{font-size:var(--type-small-size);color:var(--ink-3);margin:0}
"""


def _tip(m: str) -> str:
    from .infotips import tip
    from .page import INFO
    title, body = tip("trade_ideas")
    pid = f"ti-tip-{clean(m)}"
    return (f'<span class="lh-info"><button type="button" aria-expanded="false" aria-controls="{pid}" '
            f'aria-label="What {clean(title)} means">{INFO}</button><span class="lh-info__pop" id="{pid}" '
            f'role="note" hidden><b>{clean(title)}</b>{clean(body)}</span></span>')


def _cell(x: dict) -> str:
    cls = {"up": "ar-up", "down": "ar-down"}.get(x.get("dir") or "", "")
    d = x.get("d") or ""
    return ("<td>" + clean(x.get("v") or "")
            + (f' <span class="{cls}">{clean(d)}</span>' if d else "")
            + (" ~" if x.get("noise") else "")
            + (f'<em>{clean(x["sub"])}</em>' if x.get("sub") else "") + "</td>")


def card_html(c: dict) -> str:
    """G2's trade card (gm_trade.card's strings) as hub HTML: the window, the sides, the engine's drops and
    adds, the two-column table, the picks' bars with each slot's history, the footer."""
    o = [f'<p class="ar-line"><b>{clean(c["from"])}</b></p>']
    o += [f'<p class="ti-side">{clean(s)}</p>' for s in c["sides"]]
    o += [f'<p class="ti-mv">{clean(s)}</p>' for s in c.get("drops") or []]
    o.append('<table class="ar-cmp ti-cmp"><tr><th></th>' + "".join(f"<th>{clean(x)}</th>" for x in c["cols"])
             + "</tr>" + "".join("<tr><td>" + clean(r["label"]) + "</td>" + "".join(_cell(x) for x in r["cells"])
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
    o += [f'<p class="ti-foot">{clean(s)}</p>' for s in c.get("foot") or []]
    return "".join(o)


def html(iv: dict, m: str) -> str:
    """The team's Trade ideas card (lh-card), under his Advice grid."""
    o = ['<section class="lh-card v2-gap8" data-ti>'
         f'<div class="ar-sc-top"><h3 class="ar-h3">{clean(TITLE)}</h3>{_tip(m)}</div>']
    if iv.get("error"):
        o.append(f'<p class="ar-line">{clean(ERROR_TEXT)}</p></section>')
        return "".join(o)
    if iv.get("note"):
        o.append(f'<p class="ar-line">{clean(iv["note"])}</p>')
    for x in iv.get("ideas") or []:
        pills = [p for p in (x.get("steer"), x.get("fit")) if p]
        o.append('<div class="ti-idea" data-ti-idea>'
                 + ('<div class="ar-pills">' + "".join(f'<span class="ar-pill">{clean(p)}</span>' for p in pills)
                    + "</div>" if pills else "")
                 + "".join(f'<p class="ti-why">{clean(w)}</p>' for w in x["why"])
                 + card_html(x["card"]) + "</div>")
    o.append("</section>")
    return "".join(o)
