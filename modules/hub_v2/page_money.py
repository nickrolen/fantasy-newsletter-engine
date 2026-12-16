"""
hub_v2/page_money.py -- League > Money (MV1), printed from the view model
(view.money), which carries payload strings only (modules/hub_v2/money_view.py
made them). THE PAGE DISPLAYS: every number is a payload string through
clean(); the bars' heights are the engine's own strings.

The whole segment is ONE lazy part (as Awards is): money_html is rendered at
build time, a <template> in the preview and an encrypted part when published,
opened on the segment's first show. Its CSS rides inside the part (MONEY_CSS,
a <style> at its top), so the first load carries only the segment's button
and its empty pane.

Each card's bars are one tap control: a <details> whose <summary> holds the
eight bars; open, it lists every outcome with its dollars, its words and its
chance. No script.

THE LANGUAGE RULE: each line with a dollar figure is marked data-mline; the
publish check holds every one to the pot and window words (publish_check.
money_audit). CSS rules: tokens only (var(--...)); no hex colour, no px literal.
"""

from __future__ import annotations

from .text import clean

TAP_CLASSES = ("v2-mny-sum",)

MONEY_CSS = """
.v2-mny{display:flex;flex-direction:column;gap:var(--space-20)}
.v2-mny-prize{margin-top:var(--space-6)}
.v2-mny-head{display:flex;align-items:center;justify-content:space-between;gap:var(--space-10)}
.v2-mny-head>:first-child{flex:1 1 auto;min-width:0}
.v2-mny-net{flex:none;display:flex;flex-direction:column;align-items:flex-end;text-align:right;gap:var(--space-2)}
.v2-mny-net b{font-family:var(--font-display);font-size:var(--type-display-sm-size);font-weight:700;font-variant-numeric:tabular-nums}
.v2-mny-det{display:flex;flex-direction:column;gap:var(--space-8)}
.v2-mny-sum{cursor:pointer;list-style:none;display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:var(--space-4);min-height:var(--tap-min);padding:var(--space-4) 0;border-radius:var(--radius-6)}
.v2-mny-sum::-webkit-details-marker{display:none}
.v2-mny-sum:focus-visible{outline:var(--hairline) solid var(--accent)}
.v2-mny-bar{display:flex;flex-direction:column;align-items:center;gap:var(--space-2);min-width:0;font-variant-numeric:tabular-nums}
.v2-mny-p{font-size:var(--type-small-size);font-weight:800;color:var(--ink-2);white-space:nowrap}
.v2-mny-col{display:flex;flex-direction:column;justify-content:flex-end;width:100%;height:calc(var(--space-32) * 2);border-bottom:var(--hairline) solid var(--line)}
.v2-mny-col i{display:block;width:100%;height:var(--y);min-height:var(--space-2);background:var(--team-tint);border-radius:var(--radius-6) var(--radius-6) 0 0}
.v2-mny-top i{background:var(--team)}
.v2-mny-top .v2-mny-p{color:var(--ink)}
.v2-mny-zero i{min-height:0;height:0}
.v2-mny-v{font-size:var(--type-small-size);font-weight:700;color:var(--ink-3);white-space:nowrap}
.v2-mny .lh-sechead.v2-mny-cards{margin-bottom:calc(-1 * var(--space-10))}
.v2-mny-rows{display:flex;flex-direction:column}
.v2-mny-row{display:grid;grid-template-columns:calc(var(--space-32) * 2) minmax(0,1fr) auto;column-gap:var(--space-10);align-items:center;min-height:var(--row-min);border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-body-size)}
.v2-mny-row b{font-weight:800;font-variant-numeric:tabular-nums;white-space:nowrap}
.v2-mny-row span:last-child{font-weight:800;font-variant-numeric:tabular-nums;text-align:right}
.v2-mny-row:first-of-type{border-top:0}
.v2-mny-likely{margin:0;font-size:var(--type-body-size);color:var(--ink-body)}
.v2-mny-tiles{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:var(--space-8)}
.v2-mny-tile{padding:var(--space-8);gap:var(--space-4)}
.v2-mny-tile span{font-size:var(--type-meta-size);font-weight:700;color:var(--ink-body)}
.v2-mny-tile .lh-label{font-size:var(--type-small-size);font-weight:800;color:var(--ink-3)}
.v2-mny-tile .v2-mny-w{font-size:var(--type-small-size);font-weight:700;color:var(--ink-3)}
.v2-mny-set{background:var(--surface-sunken)}
.v2-mny-set span:not(.lh-label):not(.v2-mny-w){color:var(--ink)}
.v2-mny-err{margin:0;font-size:var(--type-body-size);color:var(--ink-2)}
"""


def _bars(c: dict) -> str:
    o = [f'<summary class="v2-mny-sum" aria-label="{clean(c["bars_label"])}">']
    for b in c["bars"]:
        cls = "v2-mny-bar" + (" v2-mny-top" if b["top"] else "") + (" v2-mny-zero" if b["z"] else "")
        o.append(f'<span class="{cls}"><span class="v2-mny-p">{clean(b["p"])}</span>'
                 f'<span class="v2-mny-col"><i style="--y:{clean(b["h"])}"></i></span>'
                 f'<span class="v2-mny-v">{clean(b["v"])}</span></span>')
    o.append("</summary>")
    return "".join(o)


def _card(c: dict, mgr) -> str:
    t = c["team"]
    o = [f'<section class="lh-card {t["cls"]}" data-section="money-card" data-m="{clean(c["m"])}">'
         f'<div class="v2-mny-head">{mgr(t)}<div class="v2-mny-net" data-mline><b>{clean(c["net"])}</b>'
         f'<span class="lh-sub">{clean(c["net_sub"])}</span></div></div>',
         '<details class="v2-mny-det">', _bars(c),
         f'<div class="v2-mny-rows"><p class="lh-sub">{clean(c["rows_head"])}</p>']
    for r in c["rows"]:
        o.append(f'<div class="v2-mny-row"><b>{clean(r["v"])}</b><span>{clean(r["t"])}</span>'
                 f'<span>{clean(r["p"])}</span></div>')
    o.append(f'<p class="lh-sub" data-mline>{clean(c["rows_note"])}</p></div></details>')
    o.append(f'<p class="v2-mny-likely" data-mline>{clean(c["likely"])}</p><div class="v2-mny-tiles">')
    for tl in c["tiles"]:
        o.append(f'<div class="lh-kpi lh-kpi--nested v2-mny-tile{" v2-mny-set" if tl["settled"] else ""}" data-mline>'
                 f'<span class="lh-label">{clean(tl["h"])}</span><span class="v2-mny-w">{clean(tl["w"])}</span>'
                 + "".join(f"<span>{clean(x)}</span>" for x in tl["lines"]) + "</div>")
    o.append("</div></section>")
    return "".join(o)


# The finish table's cells (12-08, Nick): the card also rides in League >
# Standings, under the title-odds chart, as its own part (page_league.finish_html)
FINISH_CSS = (".v2-mny-cell{height:var(--space-32);border-radius:var(--radius-6);font-size:var(--type-meta-size);"
              "font-weight:800;display:flex;align-items:center;justify-content:center;font-variant-numeric:tabular-nums}"
              ".v2-heat-lab .v2-lg-team{gap:var(--space-6)}.v2-heat-lab .v2-lg-team b{font-size:var(--type-body-size)}")


def _finish(f: dict, mgr, section: str = "money-finish", cls: str = "lh-card") -> str:
    n = len(f["head"])
    o = [f'<section class="{cls}" data-section="{section}"><div class="lh-sechead">'
         '<h2 class="lh-eyebrow">Regular-season finish</h2></div><div class="v2-heat-rows">'
         f'<div class="lh-heat v2-heat--tot v2-heat-h" style="--n:{n}"><span></span>'
         + "".join(f"<span>{clean(h)}</span>" for h in f["head"])
         + f'<span>{clean(f["wins_head"])}</span></div>']
    for r in f["rows"]:
        o.append(f'<div class="lh-heat v2-heat--tot {r["team"]["cls"]}" style="--n:{n}">'
                 f'<span class="v2-heat-lab">{mgr(r["team"])}</span>')
        o += [f'<span class="v2-mny-cell {"lh-s" + c["b"] if c["b"] != "0" else "v2-s0"}">{clean(c["t"])}</span>'
              for c in r["cells"]]
        o.append(f'<span class="v2-heat-tot">{clean(r["wins"])}</span></div>')
    o.append(f'</div><span class="lh-sub">{clean(f["note"])}</span></section>')
    return "".join(o)


def _cards_head(mv: dict) -> str:
    """R4 (rules A.3, A.6): the label over the managers' cards. Its InfoTip
    carries the three prizes (each still a data-mline the publish check holds
    to the pot and window words) and what a tap on the bars opens; the meta
    says when the numbers were priced."""
    from .page import INFO
    return ('<div class="lh-sechead v2-mny-cards" data-section="money-prizes"><h2 class="lh-eyebrow">Money this season</h2>'
            '<div class="lh-info"><button type="button" aria-expanded="false" aria-controls="mny-tip" '
            f'aria-label="What the prizes are">{INFO}</button>'
            '<div class="lh-info__pop" id="mny-tip" role="note" hidden><b>The prizes</b>'
            + "".join(f'<div class="v2-mny-prize" data-mline><b>{clean(p["h"])}</b>{clean(p["t"])}</div>' for p in mv["prizes"])
            + '<div class="v2-mny-prize">Tap a card’s bars for every way his season can end.</div></div></div>'
            f'<span class="lh-meta">{clean(mv["as_of"])}</span></div>')


def money_html(mv: dict, mgr) -> str:
    """League > Money: the finish table (first, 12-08, Nick), then a card per
    manager under their label and its InfoTip (the prizes). mv: view.money's model; mgr: page_league._mgr bound to
    the page's monogram."""
    o = [f"<style>{MONEY_CSS}{FINISH_CSS}</style>", '<div class="v2-mny" data-section="money">']
    if mv.get("error"):
        o.append(f'<section class="lh-card"><h2 class="lh-eyebrow">Money</h2><p class="v2-mny-err">'
                 f'The Money view couldn’t update: {clean(mv["error"])}</p></section></div>')
        return "".join(o)
    if mv.get("finish"):
        o.append(_finish(mv["finish"], mgr))
    if mv.get("why"):
        o.append(f'<section class="lh-card"><h2 class="lh-eyebrow">Money</h2><p class="v2-mny-err">'
                 f'{clean(mv["why"])}</p><span class="lh-sub">{clean(mv["as_of"])}</span></section>')
    if mv["cards"]:
        o.append(_cards_head(mv))
    o += [_card(c, mgr) for c in mv["cards"]]
    o.append("</div>")
    return "".join(o)


def money_pane(lg: dict, mode: str) -> str:
    """The Money segment's lazy pane: its encrypted part's ref (publish) or the
    preview's template, opened on the segment's first show."""
    import json
    ref = (lg.get("parts") or {}).get("money")
    have = bool(ref) if mode == "publish" else bool(lg.get("money_html"))
    msg = "Loading the money&hellip;" if have else "The Money view is not in this build."
    attr = f" data-part='{clean(json.dumps(ref, separators=(',', ':')))}'" if (mode == "publish" and ref) else ""
    return f'<div class="v2-lg-hist" data-lhpart-of="money"{attr}><p class="v2-lg-load">{msg}</p></div>'
