"""
hub_v2/page_players.py -- THE RENDERER for the Players tab, the new player
card and Compare (4c1). page.py's rules carry over: every printed number is a
payload (or card view) string through clean(); no arithmetic (tests pin it:
no round/float/sum/sorted/max/min/int in these functions); no hex and no px
in the CSS.

    players_screen(vm, ids)   #/players: search, All/Rostered/Free agents,
                              the filter chips, the sortable table, Risers
    simple_table_html(pv)     the Simple table (HUB-C: inline in the preview,
                              a lazy part when published)
    card_screen(vm)           #/players/<key>: the shell the card loads into
    compare_screens(vm)       #/players/compare/<a> (pick the second player)
                              and #/players/compare/<a>/<b>
    card_html(cv)             one player's card, rendered by the ENGINE side
                              at build time and shipped in his encrypted card
                              file (publish) or inline (preview): the page
                              only inserts it

Bars and percentile bars are scaled by the engine (percentage strings); the
OVR ring's arc is the engine's dash string.
"""

from __future__ import annotations

import html as _html

from . import names
from .text import clean, colh, colh_btn
from .infotips import tip

SEARCH = ('<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
          'aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>')
INFO = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        'aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/></svg>')
BACK = ('<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        'aria-hidden="true"><path d="M15 6l-6 6 6 6"/></svg>')

PLAYER_COLS = [("name", "Player"), ("ovr", "OVR"), ("pot", "POT"), ("dur", "DUR"), ("fppg", "FPPG"), ("next", "Next")]

CSS = """
.v2-search{display:flex;align-items:center;gap:var(--space-8);background:var(--surface);border:var(--hairline) solid var(--line);border-radius:var(--radius-12);padding:0 var(--space-12);min-height:var(--tap-min);color:var(--ink-3)}
.v2-search input{all:unset;flex:1;min-width:0;min-height:var(--tap-min);font-size:var(--type-row-size);color:var(--ink)}
.v2-fchips{display:flex;gap:var(--space-8);overflow-x:auto;scrollbar-width:none;-webkit-mask-image:linear-gradient(90deg,var(--ink) 88%,transparent);mask-image:linear-gradient(90deg,var(--ink) 88%,transparent)}
.v2-fchips>*{flex:none}
.v2-fchips::after{content:"";flex:none;width:var(--space-32)}
.v2-fchip{position:relative;display:inline-flex;align-items:center;gap:var(--space-4);min-height:var(--tap-min);padding:0 var(--space-12);border-radius:var(--radius-pill);border:var(--hairline) solid var(--line);background:var(--surface);font-size:var(--type-meta-size);font-weight:700;color:var(--ink-2);cursor:pointer}
button.v2-fchip[aria-pressed="true"]{background:var(--dark);border-color:var(--dark);color:var(--ink-on-dark)}
.v2-fchip select{all:unset;cursor:pointer;font-weight:800;color:var(--ink)}
button.lh-back{background:none;border:0;padding:0;cursor:pointer;font-family:inherit}
.v2-pt .v2-sticky{position:sticky;left:0;background:var(--surface);z-index:1;max-width:48vw}
.v2-pt .lh-name,.v2-mk-fa .lh-name{white-space:normal;overflow-wrap:anywhere}
.v2-pt td.v2-sticky{min-width:34vw}
.v2-mk-fa td:first-child{min-width:24vw}
.v2-pt th.v2-sticky{background:var(--surface-subtle)}
.v2-pt .lh-sub{display:flex;align-items:center;gap:var(--space-6);flex-wrap:wrap}
.v2-mini{font-size:var(--type-small-size);padding:var(--space-2) var(--space-8);min-height:0}
.v2-ovrcell{white-space:nowrap}
.v2-riser{display:flex;justify-content:space-between;align-items:center;gap:var(--space-10);min-height:var(--row-min);padding-top:var(--space-6)}
.v2-riser .lh-num{display:flex;align-items:baseline;gap:var(--space-6)}
.v2-ovr-dsp{font-family:var(--font-display);font-size:var(--type-display-row-size);font-weight:700}
.v2-empty{padding:var(--space-12) var(--space-14)}
.v2-btn{min-height:var(--tap-min);display:inline-flex;align-items:center;text-decoration:none}
.v2-hs{position:relative;align-items:center}
.v2-ini{font-family:var(--font-display);font-size:var(--type-display-xl-size);font-weight:700;color:var(--ink-3)}
.v2-hs img{position:absolute;inset:0}
.v2-chiprow{display:flex;flex-wrap:wrap;gap:var(--space-6);align-items:center}
.v2-arch-k{font-size:var(--type-meta-size);color:var(--ink-2)}
.v2-prov{font-size:var(--type-small-size);font-weight:700;color:var(--ink-3);margin-left:var(--space-4)}
.v2-kpi-head>.v2-prov{margin-left:0}
.v2-arch-h{font-size:var(--type-heading-size);font-weight:800}
.v2-preview{font-size:var(--type-label-size);font-weight:800;letter-spacing:var(--type-label-ls);text-transform:uppercase;color:var(--status-q);background:var(--status-q-tint);border-radius:var(--radius-pill);padding:var(--space-2) var(--space-8)}
.v2-gnote{font-size:var(--type-small-size);color:var(--ink-3);text-align:center}
.v2-bars>button.v2-bar{all:unset;flex:1;display:flex;align-items:flex-end;align-self:stretch;min-height:var(--tap-min);cursor:pointer}
.v2-bar>span{display:block;width:100%;background:var(--team,var(--ink-2));border-radius:var(--radius-3) var(--radius-3) 0 0}
.v2-bar[aria-pressed="true"]>span{background:var(--ink-strong)}
.v2-bar>span.v2-inj{background:var(--axis);height:var(--space-4)}
.v2-bars.v2-dense{gap:calc(var(--space-2) / 2);touch-action:pan-y}
.v2-dense .v2-bar>span{border-radius:calc(var(--space-2) / 2) calc(var(--space-2) / 2) 0 0}
.v2-bars .lh-bars__avg{bottom:var(--y)}
.v2-bars .lh-bars__avglabel{bottom:var(--y)}
.v2-axis{display:flex;justify-content:space-between;gap:var(--space-8);font-size:var(--type-small-size);color:var(--ink-3)}
.v2-list{display:flex;flex-direction:column}
.v2-cmp-hero{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:var(--space-12)}
.v2-cmp-side{display:flex;flex-direction:column;gap:var(--space-8);align-items:flex-start;min-width:0}
.v2-cmp-side.v2-right{align-items:flex-end;text-align:right}
.v2-hs-cmp{width:var(--headshot-compare);height:var(--headshot-compare)}
.v2-hs-cmp .v2-ini{font-size:var(--type-display-lg-size)}
.v2-cmp-name{font-family:var(--font-display);font-size:var(--type-title-size);font-weight:700;line-height:1;min-height:var(--tap-min);display:flex;align-items:flex-end;overflow-wrap:anywhere}
.v2-cmp-ovr{min-width:var(--headshot-compare)}
.lh-kpi--nested.v2-cmp-ovr .lh-kpi__value{font-size:var(--type-display-lg-size)}
.v2-cmp-row{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.2fr) minmax(0,1fr);align-items:center;min-height:var(--row-min);border-top:var(--hairline) solid var(--line-soft);font-variant-numeric:tabular-nums}
.v2-cmp-row>span:first-child{text-align:left}
.v2-cmp-row>span:last-child{text-align:right}
.v2-cmp-lab{text-align:center;font-size:var(--type-label-size);font-weight:800;letter-spacing:var(--type-label-ls);text-transform:uppercase;color:var(--ink-3)}
.v2-cmp-v{font-family:var(--font-display);font-size:var(--type-display-sm-size);font-weight:600;color:var(--ink-2)}
.v2-cmp-v.v2-win{font-weight:800;color:var(--ink-strong)}
.v2-pick{display:grid;grid-template-columns:minmax(0,1fr) auto;column-gap:var(--space-10);align-items:center;min-height:var(--row-min);border-top:var(--hairline) solid var(--line-soft);text-decoration:none;color:var(--ink);cursor:pointer;background:transparent;width:100%;text-align:left;font:inherit;border-left:0;border-right:0;border-bottom:0;padding:0}
.v2-pick .lh-sub{display:block}
button.v2-gtile{all:unset;box-sizing:border-box;cursor:pointer;min-height:var(--tap-min);background:var(--surface);border:var(--hairline) solid var(--line);border-radius:var(--radius-12);display:flex;flex-direction:column;align-items:center;gap:var(--space-4);padding:var(--space-8)}
button.v2-gtile[aria-pressed="true"]{border-color:var(--ink-strong)}
.v2-card-load,.v2-part-load{padding:var(--space-16);color:var(--ink-2);font-size:var(--type-body-size)}
"""


# =============================================================================
# small pieces
# =============================================================================

# HUB-C (12-10): a lazy Players table rides in one or more parts (data-parts, a list in the
# table's order: publish.split_rows keeps each under PLAYERS_PART_BYTES); plParts opens them
# together and joins their HTML into the one table, exactly as written. The Detailed groups
# open on their chip's first tap (into the section); the Simple table on the Players screen's
# first show (plRoute; the placeholder is REPLACED by the table, so the published DOM is the
# preview's). data-loaded: "p" while opening, "1" once in (the tap sweep waits for it).
# NB2 (12-25): the player card's own script is CARD_JS (below): it rides in the card index with the
# card's stylesheet, as a comment at its end (card_css), and the observer after plRoute in JS runs it
# when the page puts that stylesheet in, on the first card opened. So the first load carries none of it.
JS = r"""
// 5d2 s.3: the Players tab's Detailed groups. A chip shows its group's table
// (published: a lazy part, opened on the chip's first tap); the search and
// the filters apply to every table; the Box score toggles per game / totals.
function plGroup(key){
  var bs=document.querySelectorAll('#pl-grps [data-pgrp]');
  for(var i=0;i<bs.length;i++){bs[i].setAttribute('aria-selected',String(bs[i].getAttribute('data-pgrp')===key));}
  var sp=document.getElementById('pl-simple');if(sp){sp.hidden=(key!=='simple');}
  var gs=document.querySelectorAll('[data-pgroup]');
  for(var j=0;j<gs.length;j++){plOpen(gs[j],gs[j].getAttribute('data-pgroup')===key);}
  plFilter();
}
function plOpen(g,on){
  g.hidden=!on;
  if(on){plParts(g,false);}
}
function plParts(el,swap){
  if(!el.getAttribute('data-parts')||el.getAttribute('data-loaded')||!window.HUB||!window.HUB.part){return;}
  el.setAttribute('data-loaded','p');
  Promise.all(JSON.parse(el.getAttribute('data-parts')).map(function(r){return window.HUB.part(r);})).then(function(ps){
    var h=ps.map(function(p){return p.html;}).join('');
    if(swap){el.outerHTML=h;}else{el.innerHTML=h;el.setAttribute('data-loaded','1');}plFilter();},
    function(){el.innerHTML='<p class="v2-card-load">This part could not be opened. Reload the page.</p>';el.setAttribute('data-loaded','1');});
}
function plRoute(){
  if(location.hash.replace(/^#\/?/,'').split('?')[0]!=='players'){return;}
  var el=document.querySelector('[data-plsimple]');if(el){plParts(el,true);}
}
window.addEventListener('hashchange',plRoute);
setTimeout(plRoute,0);
new MutationObserver(function(){var s=document.getElementById('v2-card-css'),m=s&&!s.v2R&&/\/\*js([\s\S]*)\*\//.exec(s.textContent);
  if(m){s.v2R=1;var e=document.createElement('script');e.textContent=m[1];document.body.appendChild(e);}}).observe(document.head,{childList:true});
document.addEventListener('click',function(e){
  var t=e.target.closest?e.target.closest('[data-pgrp]'):null;
  if(t){plGroup(t.getAttribute('data-pgrp'));return;}
  t=e.target.closest?e.target.closest('[data-boxv]'):null;
  if(t){var box=t.closest('[data-pgroup]'),v=t.getAttribute('data-boxv');
    var bb=box.querySelectorAll('[data-boxv]');for(var i=0;i<bb.length;i++){bb[i].setAttribute('aria-pressed',String(bb[i]===t));}
    var ps=box.querySelectorAll('[data-boxpane]');for(var j=0;j<ps.length;j++){ps[j].hidden=ps[j].getAttribute('data-boxpane')!==v;}}
});
"""


def tip_html(pid: str, title: str, body: str) -> str:
    """An InfoTip with its id and words given."""
    return (f'<span class="lh-info"><button type="button" aria-expanded="false" aria-controls="{pid}" '
            f'aria-label="What {clean(title)} means">{INFO}</button><span class="lh-info__pop" id="{pid}" role="note" '
            f'hidden><b>{clean(title)}</b>{clean(body)}</span></span>')


def _info(ids, key: str) -> str:
    return tip_html(ids.next("tip"), *tip(key))


def _nm(text: str, teams: dict) -> str:
    """clean(), with every manager's name in it in his colour (names.line: colour only, never a link)."""
    return names.line(_html.unescape(clean(text)), {m: {"cls": c} for m, c in teams.items()}) if teams else clean(text)


def head_html(title: str, info: str = "", meta: str = "", pad: bool = False, teams: dict = None) -> str:
    """R4 (rule A.3): a card's header -- the eyebrow, the InfoTip right after it, at
    most one short meta on the right. teams: its managers' names are coloured (_nm)."""
    return (f'<div class="lh-sechead{" v2-pad" if pad else ""}"><h2 class="lh-eyebrow">{_nm(title, teams or {})}</h2>{info}'
            + (f'<span class="lh-meta">{clean(meta)}</span>' if meta else "") + "</div>")


def back_html(age: str) -> str:
    """R4 (rule A.7): the detail pages' bar, as page._topbar's: back to where you
    came from (the page's cameFrom names it), and how old the hub is."""
    return (f'<div class="v2-topbar"><button type="button" class="lh-back" data-back="#/players">{BACK}Players</button>'
            f'<span class="lh-meta">Updated <span class="v2-age">{clean(age)}</span></span></div>')


def _status(c: dict) -> str:
    kind = {"out": "out", "q": "q", "il": "il"}.get(c["kind"], "neutral")
    return f'<span class="lh-status lh-status--{kind}">{clean(c["text"])}</span>'


def _chip(chip: dict, small: bool = True, link: bool = False) -> str:
    cls = " v2-mini" if small else ""
    if not chip["cls"]:
        return f'<span class="lh-chip lh-chip--fa{cls}">{clean(chip["text"])}</span>'
    inner = f'<span class="lh-swatch"></span>{clean(chip["text"])}'
    if link and chip.get("m"):
        return (f'<a class="lh-chip {chip["cls"]}{cls} v2-tap" href="#/teams/{clean(chip["m"])}" '
                f'aria-label="{clean(chip["team"])}">{inner}</a>')
    return f'<span class="lh-chip {chip["cls"]}{cls}" title="{clean(chip["team"])}">{inner}</span>'


def _delta(d) -> str:
    if not d:
        return ""
    return f' <span class="lh-delta lh-delta--{clean(d["dir"])}">{clean(d["t"])}</span>'


def _name(r: dict) -> str:
    if r["key"]:
        return f'<a class="lh-name v2-tap" href="{clean(r["href"])}">{clean(r["name"])}</a>'
    return f'<span class="lh-name">{clean(r["name"])}</span>'


# =============================================================================
# the Players screen
# =============================================================================

def players_screen(vm: dict, ids) -> str:
    pv = vm["players"]
    o = ['<section class="v2-screen" data-route="players" hidden><div class="v2-stack">']
    if pv["error"]:
        o.append(f'<div class="v2-banner" role="status">The ratings failed on this run: no OVR or POT. '
                 f'{clean(pv["error"])}</div>')
    if pv["preview_arch"]:
        o.append('<div class="v2-calm">Archetype preview: the labels are shown for review only (local preview; '
                 'the archetype is off in the hub).</div>')
    o.append(f'<label class="v2-search">{SEARCH}<input type="search" id="pl-search" autocomplete="off" '
             f'placeholder="Search {clean(pv["count"])}" aria-label="Search players"></label>')
    o.append('<div class="lh-seg" role="tablist" data-filter="k" aria-label="Which players">'
             '<button type="button" role="tab" data-v="" aria-selected="true">All</button>'
             '<button type="button" role="tab" data-v="r" aria-selected="false">Rostered</button>'
             '<button type="button" role="tab" data-v="fa" aria-selected="false">Free agents</button></div>')
    o.append('<div class="v2-fchips">')
    for key, label in (("pos", "Position"), ("nba", "Team"), ("age", "Age")):
        o.append(f'<label class="v2-fchip">{clean(label)}<select data-filter="{key}" aria-label="{clean(label)}">'
                 '<option value="">Any</option>'
                 + "".join(f'<option value="{clean(x["v"])}">{clean(x["t"])}</option>' for x in pv["filters"][key])
                 + "</select></label>")
    o.append('<button type="button" class="v2-fchip" data-filter="h" aria-pressed="false">Healthy only</button></div>')
    det = pv["detail"]
    o.append('<div class="v2-dchips" role="tablist" aria-label="Columns" id="pl-grps">'
             '<button type="button" class="v2-dchip" role="tab" data-pgrp="simple" aria-selected="true">Simple</button>'
             + "".join(f'<button type="button" class="v2-dchip" role="tab" data-pgrp="{clean(g["key"])}" aria-selected="false">'
                       f'{clean(g["label"])}</button>' for g in det["groups"]) + "</div>")
    parts = pv.get("parts") or {}
    for g in det["groups"]:
        refs = parts.get(g["key"])
        if refs is not None:                      # published: the group is lazy, its parts opened on its chip
            o.append(f'<section class="lh-card lh-card--flush" data-pgroup="{clean(g["key"])}" hidden '
                     f"data-parts='{_refs_attr(refs)}'>"
                     '<p class="v2-part-load">Opening&hellip;</p></section>')
        else:
            o.append(f'<section class="lh-card lh-card--flush" data-pgroup="{clean(g["key"])}" hidden>'
                     + group_html(g, det) + "</section>")
    o.append('<section class="lh-card lh-card--flush" data-section="players" id="pl-simple">'
             + head_html("Players", _info(ids, "players"), pv["count"], pad=True))
    srefs = parts.get("simple")
    if srefs is not None:                         # HUB-C: published, the table is lazy (plRoute opens it)
        o.append(f"<div data-plsimple data-parts='{_refs_attr(srefs)}'>"
                 '<p class="v2-part-load">Opening&hellip;</p></div>')
    else:
        o.append(simple_table_html(pv))
    o.append('<p class="v2-p v2-empty" id="pl-none" hidden>No player matches.</p>'
             # HC1 P1/P3: the ratings' date and the change's; who is listed is the players InfoTip's
             f'<div class="lh-table-note">Ratings as of {clean(pv["as_of"])}'
             + (f'; {clean(pv["change_note"])}.' if pv["change_note"] else ". No weekly change yet.")
             + '</div></section>')
    o.append(_risers_and_end(pv))
    return "".join(o)


def simple_table_html(pv: dict) -> str:
    """The Players screen's Simple table (its scroll box): inline in the
    preview; published, its own lazy part (HUB-C: publish.players_files,
    opened on the screen's first show). Byte for byte the same either way."""
    o = [f'<div class="v2-scroll"><table class="lh-table v2-pt" id="pl-table" data-pcol="{clean(pv["default"])}" '
         f'data-pdir="d" data-porders=\'{clean(pv["orders_json"])}\'><thead><tr>']
    for k, lab in PLAYER_COLS:
        sort = ' aria-sort="descending"' if k == pv["default"] else ""
        cls = ' class="v2-sticky"' if k == "name" else ""
        o.append(f'<th{cls}{sort} data-k="{k}"><button type="button" class="v2-tap" data-psort="{k}"'
                 f'{colh("players", k)}>{clean(lab)}'
                 f'<span class="v2-arrow">{" &#9662;" if k == pv["default"] else ""}</span></button></th>')
    o.append('</tr></thead><tbody>')
    for r in pv["rows_default"]:                 # the engine's default order (OVR, best first)
        d = r["data"]
        sub = (_chip(r["chip"]) + f'<span>{clean(r["meta"])}</span>'
               + (f'<span class="v2-arch-k">{clean(r["arch"])}</span>' if r.get("arch") else "")
               + "".join(_status(c) for c in r["chips"]))
        o.append(f'<tr data-i="{r["i"]}" data-q="{clean(d["q"])}" data-k="{clean(d["k"])}" data-pos="{clean(d["pos"])}" '
                 f'data-nba="{clean(d["nba"])}" data-age="{clean(d["age"])}" data-h="{clean(d["h"])}">'
                 f'<td class="v2-sticky">{_name(r)}<span class="lh-sub">{sub}</span></td>'
                 f'<td class="v2-ovrcell"><span class="lh-ovr">{clean(r["ovr"])}</span>'
                 + ('<span class="v2-prov">Prov.</span>' if r.get("prov") else "") + f'{_delta(r["ovr_d"])}</td>'
                 f'<td><span class="lh-pot">{clean(r["pot"])}</span></td><td>{clean(r["dur"])}</td>'
                 f'<td>{clean(r["fppg"])}</td>'
                 f'<td>{clean(r["next"])}</td></tr>')
    o.append('</tbody></table></div>')
    return "".join(o)


def _refs_attr(refs: list) -> str:
    """HUB-C: a lazy table's parts, in the table's order, as its data-parts."""
    import json as _json
    return clean(_json.dumps(list(refs), separators=(",", ":")))


def _risers_and_end(pv: dict) -> str:
    o = []
    if pv["risers"] is not None:
        o.append('<section class="lh-card v2-gap8" data-section="risers"><div class="lh-sechead">'
                 '<h2 class="lh-eyebrow">Risers this week</h2><span class="lh-meta">OVR change</span></div>')
        if not pv["risers"]:
            o.append('<p class="v2-p">No player\'s OVR rose this week.</p>')
        for r in pv["risers"]:
            nm = (f'<a class="lh-name v2-tap" href="#/players/{clean(r["key"])}">{clean(r["name"])}</a>'
                  if r["key"] else f'<b>{clean(r["name"])}</b>')
            o.append(f'<div class="lh-divider v2-riser"><span class="v2-minw">{nm}'
                     f'<span class="lh-sub">{clean(r["reason"])}</span></span><span class="lh-num">'
                     f'<span class="v2-ovr-dsp">{clean(r["ovr"])}</span>'
                     f'<span class="lh-delta lh-delta--up">{clean(r["d"])}</span></span></div>')
        o.append("</section>")
    o.append("</div></section>")
    return "".join(o)


def _row_attrs(r: dict) -> str:
    d = r["data"]
    return (f'data-i="{r["i"]}" data-q="{clean(d["q"])}" data-k="{clean(d["k"])}" data-pos="{clean(d["pos"])}" '
            f'data-nba="{clean(d["nba"])}" data-age="{clean(d["age"])}" data-h="{clean(d["h"])}"')


def _gtable(g: dict, cells_key: str, tid: str) -> str:
    from .page import _spark
    from .pcols import WORTH_COLS
    wt = ' data-wt="vtv"' if tid == "value" else ' data-wt=""' if tid == "all" else ""
    o = [f'<div class="v2-scroll"><table class="lh-table v2-pt"{wt} data-ptable="{clean(tid)}" data-pcol="" data-pdir="d" '
         f"data-porders='{clean(g['orders_json'])}'><thead><tr>"
         f'<th class="v2-sticky" data-k="name"><button type="button" class="v2-tap"{colh("players", "name")}>Player'
         '<span class="v2-arrow"></span></button></th>']
    for c in g["cols"]:
        vu = ' class="v2-vu"' if c.get("vu") else ""             # 5e: shown once a team is picked
        if c["k"] in WORTH_COLS:                                 # VTY2: page.WORTH_JS writes these cells
            vu += f' data-wc="{WORTH_COLS[c["k"]]}"'
        o.append(f'<th data-k="{clean(c["k"])}"{vu}><button type="button" class="v2-tap" data-psort="{clean(c["k"])}"'
                 f'{colh("players", c["k"])}>{clean(c["label"])}<span class="v2-arrow"></span></button></th>')
    o.append("</tr></thead><tbody>")
    for tr in g["rows"]:
        r = tr["r"]
        sub = _chip(r["chip"]) + f'<span>{clean(r["meta"])}</span>' + "".join(_status(c) for c in r["chips"])
        dw = f'data-w="{r["i"]}" ' if wt else ""                 # his row in the range's numbers (worth.page_table)
        o.append(f'<tr {dw}{_row_attrs(r)}><td class="v2-sticky">{_name(r)}<span class="lh-sub">{sub}</span></td>')
        for col, c in zip(g["cols"], tr[cells_key]):
            if col["k"] in WORTH_COLS:
                cls = ' class="v2-vu"' if col.get("vu") else ""
                o.append(f'<td{cls} data-wc="{WORTH_COLS[col["k"]]}">{clean(c["t"])}</td>')
            elif c.get("spark"):
                o.append(f'<td>{_spark(c["spark"], c["aria"])}</td>')
            else:
                o.append(f'<td>{clean(c["t"])}</td>')
        o.append("</tr>")
    o.append("</tbody></table></div>")
    return "".join(o)


def group_html(g: dict, det: dict) -> str:
    """One Detailed group's table (5d2 s.3): the published page carries it as
    a lazy part (publish.players_files), the preview inline. The Box score has
    a per-game / totals toggle. Why a dash is a dash is in each column's own
    definition (R4, rule A.6: infotips.columns_flat joins pcols.WHY); a reason that
    is this build's alone (the player cards weren't built) still shows here."""
    from .pcols import WHY
    o = [head_html(f"Players \u00b7 {g['label']}", tip_html(f"tip-pg-{clean(g['key'])}", *tip("players_group")), pad=True)]
    wr = (det.get("ranges") or {}).get("worth")
    if wr and g["key"] in ("value", "all"):                      # VTY2: the one range, Market's and the rosters' too
        from .page_market import range_chip
        o.append(f'<div class="v2-fchips v2-pad v2-wrg">{range_chip(wr["tabs"], wr["default"])}<span class="lh-sub" data-wsub></span>'
                 '</div>')
    if g["key"] == "box":
        o.append('<div class="v2-fchips v2-pad" role="tablist" aria-label="Box score">'
                 '<button type="button" class="v2-fchip" data-boxv="pg" aria-pressed="true">Per game</button>'
                 '<button type="button" class="v2-fchip" data-boxv="tot" aria-pressed="false">Totals</button></div>'
                 f'<div data-boxpane="pg">{_gtable(g, "cells", "box")}</div>'
                 f'<div data-boxpane="tot" hidden>{_gtable(g, "tot", "boxtot")}</div>')
    else:
        o.append(_gtable(g, "cells", g["key"]))
    if g["key"] in ("value", "all"):
        o.append('<div class="lh-table-note" data-wnote hidden></div>')        # why your Value to you is a dash, when it is
    known = set(WHY.values())
    notes = " ".join(f'<b>{clean(w["label"])}</b>: a dash when: {clean(w["t"])}.' for w in g["why"] if w["t"] not in known)
    rng = det.get("ranges") or {}
    if g["key"] in ("schedule", "all") and rng:
        notes += " " + " ".join(f"{clean(k)}: {clean(v)}." for k, v in
                                (("Next 3 wks", rng.get("nx3")), ("Semis", rng.get("semis")),
                                 ("Finals", rng.get("finals")), ("Cup", rng.get("cup"))) if v)
    hid = " ".join(f'Not shown: {clean(h["what"])}, because {clean(h["why"])}.' for h in det["hidden"])
    if notes.strip() or hid:
        o.append(f'<div class="lh-table-note">{notes.strip()} {hid}</div>')
    return "".join(o)


def card_screen(vm: dict) -> str:
    return ('<section class="v2-screen" data-route="player" data-detail="1" hidden>'
            + back_html(vm["age"])                  # R4 (rule A.7): Compare is in the card's own header
            + '<div id="card-body"><p class="v2-card-load">Opening the card&hellip;</p></div></section>')


def compare_screens(vm: dict) -> str:
    """The two Compare screens. Inline in the preview: the pick list and Compare's data (#v2-cmp).
    HUB-C5: published, both ride in Compare's lazy parts (publish.compare_files; vm players
    "cmp_parts"): the pick list holds a placeholder (data-cmppick, its data-parts) and the compare
    screen's rows say "Opening..." until the page's cmpReady has them in."""
    pv = vm["players"]
    refs = pv.get("cmp_parts")
    o = ['<section class="v2-screen" data-route="compare-pick" data-detail="1" hidden>'
         + back_html(vm["age"]) + '<div class="v2-stack">'
         '<h2 class="lh-eyebrow">Compare <span id="cmp-a-name"></span> with</h2>'
         f'<label class="v2-search">{SEARCH}<input type="search" id="cmp-search" autocomplete="off" '
         'placeholder="Search for a player" aria-label="Search for the second player"></label>'
         '<section class="lh-card v2-list" id="cmp-pick">']
    if refs is not None:                          # HUB-C5: published, the list is lazy (cmpReady opens it)
        o.append(f"<div data-cmppick data-parts='{_refs_attr(refs)}'>"
                 '<p class="v2-part-load">Opening&hellip;</p></div>')
    else:
        o.append(pick_html(pv["pick"]))
    o.append('</section></div></section>')
    o.append('<section class="v2-screen" data-route="compare" data-detail="1" hidden>'
             + back_html(vm["age"]) + '<div class="v2-stack"><section class="lh-hero"><h2 class="lh-eyebrow">Compare</h2>'
             '<div class="v2-cmp-hero" id="cmp-hero"></div></section><section class="lh-card"><div id="cmp-rows">'
             + ('<p class="v2-part-load">Opening&hellip;</p>' if refs is not None else "") + '</div>'
             '<div class="lh-table-note">Bold: the better value in each row.</div></section></div></section>')   # HC1 P7
    if refs is None:
        blob = pv["cmp_json"].replace("</", "<\\/")
        o.append(f'<script type="application/json" id="v2-cmp">{blob}</script>')
    return "".join(o)


def pick_html(rows: list) -> str:
    """Compare's pick list: one button a player (vm players "pick", in its order). Inline in the
    preview; published (HUB-C5), in Compare's lazy parts, byte for byte the same buttons."""
    return "".join(
        f'<button type="button" class="v2-pick" data-pick="{clean(r["key"])}" data-q="{clean(r["data"]["q"])}">'
        f'<span class="v2-minw"><span class="lh-name">{clean(r["name"])}</span>'
        f'<span class="lh-sub">{clean(r["chip"]["m"] or r["chip"]["team"])} &middot; {clean(r["meta"])}</span></span>'
        f'<span class="lh-ovr">{clean(r["ovr"])}</span></button>' for r in rows)


def compare_part_html(rows: list, cmp: dict, first: bool) -> str:
    """HUB-C5: one of Compare's lazy parts -- the pick buttons of rows (pick_html), then their
    Compare data as a JSON data block (data-cmp: {"rows"}, the first part also "labels" and "keys";
    cmp is the preview's #v2-cmp object). The page reads the blocks and lifts them out, so the
    pick list's DOM is the preview's. Only joins: every value is the view model's."""
    import json as _json
    obj = {"labels": cmp["labels"], "keys": cmp["keys"]} if first else {}
    obj["rows"] = {r["key"]: cmp["rows"][r["key"]] for r in rows}
    blob = _json.dumps(obj, separators=(",", ":"), ensure_ascii=True).replace("</", "<\\/")
    return pick_html(rows) + f'<script type="application/json" data-cmp>{blob}</script>'


# =============================================================================
# one player's card (rendered at build time; the page only inserts it)
# =============================================================================

class _CardIds:
    def __init__(self, prefix: str):
        self.prefix = prefix
        self.n = 0

    def next(self, p: str) -> str:
        self.n += 1
        return f"{self.prefix}{p}{self.n}"


def _kpi(k: dict, ids, tipkey: str = "") -> str:
    cls = {"up": "lh-delta lh-delta--up", "down": "lh-delta lh-delta--down"}.get(k["dir"], "lh-kpi__ctx")
    head = f'<span class="lh-label">{clean(k["label"])}</span>'
    if tipkey:
        head = f'<span class="v2-kpi-head">{head}{_info(ids, tipkey)}</span>'
    return (f'<div class="lh-kpi lh-kpi--nested">{head}<span class="lh-kpi__value">{clean(k["value"])}</span>'
            f'<span class="{cls}">{clean(k["ctx"])}</span></div>')


def _grade(t: dict, gid: str) -> str:
    """A GradeTile; a tap shows its explanation under the grid (one InfoTip
    per section, so the nine tiles carry their words on the tap)."""
    title, body = tip("grade_" + t["key"])
    head = (f'<button type="button" class="lh-grade v2-gtile {t["cls"]}" aria-pressed="false" data-grid="{gid}" '
            f'data-tip="{clean(title)}: {clean(body)}" ')
    if t["letter"] == "\u2014" or not t["cls"]:
        return (head + f'aria-label="{clean(t["name"])}: no grade, {clean(t["reason"])}">'
                '<span class="lh-grade__letter">&mdash;</span>'
                f'<span class="lh-grade__name">{clean(t["name"])}</span>'
                f'<span class="lh-grade__pct">{clean(t["reason"])}</span></button>')
    extra = f' &middot; {clean(t["count"])}' if t["count"] else ""
    return (head + f'aria-label="{clean(t["name"])}: {clean(t["letter"])}, {clean(t["pct"])}">'
            f'<span class="lh-grade__letter">{clean(t["letter"])}</span>'
            f'<span class="lh-grade__name">{clean(t["name"])}</span><span class="lh-grade__bar" aria-hidden="true">'
            f'<span style="width:{clean(t["w"])}"></span></span>'
            f'<span class="lh-grade__pct">{clean(t["pct"])}{extra}</span></button>')


def _line(ch: dict, cid: str) -> str:
    o = [f'<svg class="lh-chart v2-cline" width="100%" viewBox="{ch["vb"]}" role="group" '
         f'aria-label="{clean(ch["aria"])}" data-chart="{cid}">']
    o += [f'<line class="{g["cls"]}" x1="{g["x1"]}" y1="{g["y1"]}" x2="{g["x2"]}" y2="{g["y2"]}"/>' for g in ch["grid"]]
    o += [f'<text x="{t["x"]}" y="{t["y"]}" text-anchor="{t["anchor"]}">{clean(t["t"])}</text>' for t in ch["labels"]]
    if ch["points"]:
        o.append(f'<polyline class="lh-c-line" points="{ch["points"]}"/>')
    if ch["dot"]:
        o.append(f'<circle class="v2-dot" cx="{ch["dot"]["cx"]}" cy="{ch["dot"]["cy"]}" r="4"/>')
    o.append('<circle class="v2-sel" r="6" cx="-20" cy="-20"/>')
    for h in ch["hits"]:
        o.append(f'<rect class="lh-c-hit" x="{h["x"]}" y="{h["y"]}" width="{h["w"]}" height="{h["h"]}" tabindex="0" '
                 f'role="button" aria-label="{clean(h["label"])}" data-cx="{h["cx"]}" data-cy="{h["cy"]}" '
                 f'data-head="{clean(h["head"])}" data-body="{clean(h["body"])}"/>')
    o.append("</svg>")
    o.append(f'<div class="lh-readout" aria-live="polite" data-readout="{cid}"><span class="v2-readout-h">'
             'Tap a point for its value.</span> <span></span></div>')
    if ch["empty"]:
        o.append(f'<p class="v2-p">{clean(ch["empty"])}</p>')
    return "".join(o)


def _rows(items: list, head_key: str, body_key: str, empty: str) -> str:
    if not items:
        return f'<p class="v2-p">{clean(empty)}</p>'
    return "".join(f'<div class="v2-li"><span class="v2-minw"><b>{clean(x[head_key])}</b>'
                   f'<span class="lh-sub">{clean(x[body_key])}</span></span><span></span></div>' for x in items)


def _hero_html(cv: dict, ids, tcls: str) -> str:
    """PC1: the hero band in his fantasy team's colour (free agents grey):
    name, bio, chips and notes top left, the archetype bottom left, the
    headshot (cut-out, or the framed original, or the initials) bottom right."""
    h = cv["hero"]
    chip = {"text": h["m"] if h["chip"]["slot"] else "Free agent",                # R4 (rule A.2)
            "cls": tcls, "team": h["chip"]["team"], "m": h["m"]}
    status = "".join(_status(c) for c in h["chips"]) or '<span class="lh-status lh-status--ok">Healthy</span>'
    if chip["cls"] and chip["m"]:
        tchip = (f'<a class="pc-tchip v2-tap" href="#/teams/{clean(chip["m"])}" aria-label="{clean(chip["team"])}">'
                 f'{clean(chip["text"])}</a>')
    else:
        tchip = f'<span class="pc-tchip">{clean(chip["text"])}</span>'
    o = [f'<section class="pc-hero" data-band="{clean(h["slot"] or "fa")}"><div class="pc-who">'
         # R4 (rule A.7): Compare, in the card's own header
         f'<a class="pc-cmp v2-tap" href="#/players/compare/{clean(cv["key"])}">Compare&nbsp;&rsaquo;</a>'
         f'<h1 class="pc-name">{clean(h["name"])}</h1><p class="pc-bio">{clean(h["bio"])}</p>'
         f'<div class="pc-chips">{status}{tchip}</div>'
         + "".join(f'<p class="pc-note">{clean(n)}</p>' for n in h["notes"]) + "</div>"]
    if h.get("arch"):
        a = h["arch"]
        o.append('<div class="pc-arch"><span class="v2-chiprow">' + _type_html(a["label"], h["type"], ids)
                 + ('<span class="v2-preview">Preview</span>' if a["preview"] else "") + "</span>"
                 + (f'<span class="pc-archk">{clean(a["kw"])}</span>' if a["kw"] else "") + _mtag_html(h, ids)
                 + "</div>")
    elif h.get("mtag"):                          # HUB-B: the minutes chip with no archetype
        o.append('<div class="pc-arch">' + _mtag_html(h, ids) + "</div>")
    o.append(f'<div class="pc-photo v2-hs" data-photo-slot="1" data-photo-kind="{clean(h.get("photo") or "none")}" '
             f'role="img" aria-label="{clean(h["name"])}"><span class="v2-ini" aria-hidden="true">'
             f'{clean(h["ini"])}</span></div></section>')
    return "".join(o)


def _type_html(label: str, t: dict, ids) -> str:
    """NB2: the player type and its info mark, one button; tapped, what the type means, the numbers behind his own label,
    and his tags in words (card.type_view). An InfoTip like any other: the page lifts it above every bar."""
    pid = ids.next("tip")
    o = [f'<span class="lh-info pc-type"><button type="button" class="v2-arch-h" aria-expanded="false" aria-controls="{pid}" '
         f'aria-label="{clean(label)}: what it means">{clean(label)}{INFO}</button><span class="lh-info__pop pc-tpop" id="{pid}" '
         f'role="note" hidden><b>{clean(label)}</b><span>{clean(t["about"])}</span>']
    o += [f'<span class="pc-tn"><span>{clean(k)}</span><span>{clean(w)}' + (f"<strong>{clean(b)}</strong>" if b else "")
          + "</span></span>" for k, w, b in t["nums"]]
    if t["tags"]:
        o.append('<span class="pc-tt">' + " ".join(f"<strong>{clean(k)}</strong>{clean(w)}" for k, w in t["tags"]) + "</span>")
    o.append(f'<small>{clean(t["foot"])}</small></span></span>')
    return "".join(o)


def _mtag_html(h: dict, ids) -> str:
    """HUB-B (4a5 s.8): the minutes-trend chip beside the archetype's tags
    ("Minutes up", "Role breakout", "Minutes down"), its numbers (last 5
    games' minutes per game vs his earlier games') and its InfoTip. "" when
    he has none (or ratings.minutes_tags is off)."""
    m = h.get("mtag")
    if not m:
        return ""
    return (f'<span class="v2-chiprow pc-mtagrow"><span class="pc-mtag" data-mtag="{clean(m["kind"])}">'
            f'{clean(m["text"])}</span><span class="pc-mtagn">{clean(m["n"])}</span>'
            f'{_info(ids, "minutes_tag")}</span>')


def _tile(label: str, value: str, d: str, ddir: str, ids, tipkey: str, extra: str = "", sub: str = "") -> str:
    cls = {"up": "lh-delta lh-delta--up", "down": "lh-delta lh-delta--down"}.get(ddir, "lh-delta pc-flat")
    return (f'<div class="lh-kpi pc-tile"><span class="v2-kpi-head">'
            f'<span class="lh-label">{clean(label)}</span>{_info(ids, tipkey)}</span>'
            f'<span class="pc-tv">{clean(value)}</span>'
            + (f'<span class="{cls}">{clean(d)}</span>' if d else "")
            + (f'<span class="lh-sub">{clean(sub)}</span>' if sub else "") + extra + "</div>")


def _tiles_html(cv: dict, ids) -> str:
    """PC1: OVR, POT and DUR under the band: each number, its
    weekly change and its InfoTip; the provisional mark and the OVR note in
    OVR's tile, as before."""
    h = cv["hero"]
    prov = (f'<span class="v2-kpi-head"><span class="v2-prov">Prov.</span>{_info(ids, "prov")}</span>'
            if h.get("prov") else "")
    if h["ring"]:
        ovr = _tile("OVR", h["ovr"], h["ovr_d"], h["ovr_dir"], ids, "ovr", prov)
    else:
        ovr = _tile("OVR", "\u2014", "", "", ids, "ovr", "", h["ovr_note"])
    return ('<div class="pc-tiles">' + ovr + _tile("POT", h["pot"], h["pot_d"], h["pot_dir"], ids, "pot")
            + _tile("DUR", h["dur"], h["dur_d"], h["dur_dir"], ids, "dur") + "</div>")


TABS = (("stats", "Stats"), ("sched", "Schedule"), ("career", "Career"), ("keeper", "Keeper"))


def _why_html(y: dict, ids) -> str:
    """NB2: why he's up / down (glog.why_view): the change, one sentence, and four parts that add to it."""
    cls = f" lh-delta--{clean(y['dir'])}" if y["dir"] else ""
    o = ['<section class="lh-card v2-gap8" data-section="why">' + head_html(y["title"], _info(ids, "card_why"), "last 14 days vs season")
         + '<div class="pc-ut">' + (f'<b class="lh-delta{cls}">{clean(y["total"])}</b>' if y["total"] else "")
         + f'<span>{clean(y["say"])}<span class="lh-sub">{clean(y["games"])}</span></span></div>']
    for r in y["rows"]:
        d = f" lh-delta--{clean(r['dir'])}" if r["dir"] else ""
        o.append(f'<div class="pc-ur"><span><b>{clean(r["name"])}</b><span class="lh-sub">{clean(r["sub"])}</span></span>'
                 f'<span class="pc-ub" aria-hidden="true"><i class="{clean(r["dir"])}" style="width:{clean(r["w"])}"></i></span>'
                 f'<span class="lh-delta{d}">{clean(r["v"])}</span></div>')
    return "".join(o) + "</section>"


def _worth_html(w: dict, teams: dict, ids) -> str:
    """NB2: what he's worth to each team (card.worth_view): the range's chip and, drawn by the card's script from
    the engine's own strings, a line a team and how his number compares with his own team's."""
    blob = _json_script("pc-wdata", dict(w, cls=teams))
    return ('<section class="lh-card v2-gap8" data-section="worth">' + head_html("What he's worth to each team", _info(ids, "card_worth"))
            + '<label class="v2-fchip pc-spick">Range<select data-pwr aria-label="Range">'
            + "".join(f'<option value="{clean(k)}"{" selected" if k == w["default"] else ""}>{clean(t)}</option>' for k, t in w["ranges"])
            + '</select></label><div data-p="worth"></div>'
            '<p class="lh-sub">' + ("Points he adds to each team&rsquo;s best lineups, against the best free agent." if w["own"] else
                                    "Points he&rsquo;d add to each team&rsquo;s best lineups, in place of the player it would miss least.")
            + " This season only: keeper value isn&rsquo;t in it.</p>" + blob + "</section>")


def _json_script(cls: str, obj: dict) -> str:
    import json as _json
    return (f'<script type="application/json" class="{cls}">'
            + _json.dumps(obj, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/") + "</script>")


def _season_html(s: dict, ids, tcls: str, data: dict = None, worth: dict = None, teams: dict = None) -> str:
    """The Stats tab (NB2's order): the four tiles, why he's up / down, his attributes, what he's worth to each
    team, then the chart, the game log and the NBA averages, which follow the season picked (_stats_html)."""
    o = ['<div class="v2-pane" data-pane-of="stats"><section class="lh-card v2-gap8"><div class="lh-kpis">'
         + _kpi(s["kpis"][0], ids, "fppg") + _kpi(s["kpis"][1], ids) + _kpi(s["kpis"][2], ids)
         + _kpi(s["kpis"][3], ids) + "</div>"
         + (f'<span class="lh-sub">{clean(s["league"])}</span>' if s["league"] else "")
         + (f'<span class="v2-kpi-head"><span class="lh-sub">{clean(s["minutes"])}</span>{_info(ids, "min")}</span>'
            if s.get("minutes") else "") + "</section>"]
    if s.get("why"):
        o.append(_why_html(s["why"], ids))
    o.append('<section class="lh-card v2-gap8">' + head_html("Attributes", _info(ids, "grades"), "vs rostered players"))
    if s["grades"]:
        gid = ids.next("g")
        o.append('<div class="lh-grades v2-g9">' + "".join(_grade(t, gid) for t in s["grades"]) + "</div>"
                 f'<div class="lh-readout" aria-live="polite" data-readout="{gid}">Tap a grade for what it measures.</div>')
    else:
        o.append('<p class="v2-p">No grades yet (see OVR).</p>')                      # HC1 P4
    o.append("</section>")
    if worth:
        o.append(_worth_html(worth, teams or {}, ids))
    o.append(_stats_html(s, data, ids, tcls))
    o.append("</div>")
    return "".join(o)


DENSE_BARS = 40          # past this many bars the 4 px gaps leave the bars no width on a phone (Nick, 12-22: 82 games)


def _bars_html(b: dict, ids, tcls: str) -> str:
    """One BarChart (the engine's scaled bars); a missed game is a short mark."""
    if b.get("line"):                              # 4c2: the old card's line (the fallback's, past 40 games)
        return (_line(b["line"], ids.next("ch")) + '<div class="v2-axis">'
                + "".join(f"<span>{clean(t)}</span>" for t in b["axis"]) + "</div>")
    if not b["bars"]:
        return f'<p class="v2-p">{clean(b["aria"])}</p>'
    cid = ids.next("bars")
    dense = len(b["bars"]) > DENSE_BARS
    o = [f'<div class="lh-bars v2-bars{" v2-dense" if dense else ""}{" " + tcls if tcls else ""}" role="group" aria-label="{clean(b["aria"])}" '
         f'data-bars="{cid}">']
    for x in b["bars"]:
        miss = x.get("miss") or x.get("inj")
        inner = '<span class="v2-inj"></span>' if miss else f'<span style="height:{clean(x["h"])}"></span>'
        o.append(f'<button type="button" class="v2-bar" aria-pressed="false" aria-label="{clean(x["label"])}" '
                 f'data-label="{clean(x["label"])}">{inner}</button>')
    if b["avg"]:
        o.append(f'<span class="lh-bars__avg" style="--y:{clean(b["avg"]["y"])}"></span>'
                 # its box hides a dense chart's last bars: left out where the caption says the average
                 + ("" if dense and b["avg"]["t"] in (b.get("caption") or "") else
                    f'<span class="lh-bars__avglabel" style="--y:{clean(b["avg"]["y"])}">{clean(b["avg"]["t"])}</span>'))
    o.append("</div>")
    o.append('<div class="v2-axis">' + "".join(f"<span>{clean(t)}</span>" for t in b["axis"]) + "</div>")
    if b.get("caption"):
        o.append(f'<p class="lh-sub pc-cap">{clean(b["caption"])}</p>')
    o.append(f'<div class="lh-readout" aria-live="polite" data-readout="{cid}">{"Tap or slide across the bars for a game." if dense else "Tap a bar for the game."}</div>')
    return "".join(o)


def _stats_html(s: dict, data: dict, ids, tcls: str) -> str:
    """NB2: the season picker with the chart, the game log and the NBA averages that follow it. All three are the
    card's script's (CARD_JS), drawn from the card's one list of games (glog.card_blob) when the card opens: a tap
    on a bar or a row, or a drag across the chart, redraws them. A player with no log says why; with no season on
    file at all, this season's bars as before."""
    played = [x for x in s["seasons"]]
    if not played or data is None:
        o = ('<section class="lh-card v2-gap8">' + head_html("Fantasy points by game", _info(ids, "card_pts"), "this season")
             + _bars_html(s["bars"], ids, tcls) + "</section>")
        return o + ('<section class="lh-card v2-gap8">' + head_html("Game log", _info(ids, "card_log"))
                    + f'<p class="v2-p">{clean(s["log"]["note"])}</p></section>')
    opts = "".join(f'<option value="{len(played) - 1 - i}"{" selected" if i == 0 else ""}>{clean(x)}</option>'
                   for i, x in enumerate(reversed(played)))
    many = len(played) > 1 or s["totals"]
    o = ['<section class="lh-card v2-gap8" data-section="points"><div class="lh-sechead"><h2 class="lh-eyebrow" data-p="cht">'
         'Fantasy points by game</h2>' + _info(ids, "card_pts") + "</div>"]
    if many:
        o.append('<label class="v2-fchip pc-spick">Season<select data-pss aria-label="Season"><option value="all">All seasons'
                 f'</option>{opts}</select></label>')
    o.append('<div class="pc-gb" data-p="gb" role="img"></div><div class="pc-gx" data-p="gx"></div><div class="pc-gr">'
             '<span data-p="gt" role="status"></span><button type="button" class="v2-fchip" data-p="gc" hidden>Clear</button></div>'
             + _json_script("pc-data", data) + "</section>"
             '<section class="lh-card lh-card--flush" data-section="log"><div class="lh-sechead v2-pad"><h2 class="lh-eyebrow" data-p="lt">'
             'Game log</h2>' + _info(ids, "card_log") + '<span class="lh-meta" data-p="lm" aria-live="polite"></span></div>'
             + (f'<p class="v2-p v2-pad">{clean(s["log"]["note"])}</p>' if s["log"]["note"] else "")
             + '<div data-p="lg"></div></section><section class="lh-card v2-gap8" data-section="averages" data-p="avs"></section>')
    return "".join(o)


def _vu(texts: dict, teams: dict = None) -> str:
    """One string per manager, the viewer's shown (5e's .v2-vu-v). teams: the names in it coloured (_nm)."""
    return "".join(f'<span class="v2-vu-v" data-m="{clean(m)}">{_nm(t, teams or {})}</span>' for m, t in texts.items() if t)


# the Schedule tab's key (Nick, 12-26): (the swatch's class, its words)
SCHED_KEY = (("g", "He starts"), ("o", "Plays, but sits"), ("x", "Out"), ("", "Has a game"), ("b", "Back-to-back"))


def _sched_html(sc: dict, ids, teams: dict = None) -> str:
    """NB2 (Nick, 12-25): every remaining fantasy week with its seven days always open, the opponent on his game
    days, a line under both nights of a back-to-back (a 14-day week has two rows of days). Over the next three
    weeks each game day carries every manager's fit class (PC1); the page colours the viewer's (card_css)."""
    o = ['<div class="v2-pane" data-pane-of="sched" hidden><section class="lh-card v2-gap8">'
         + head_html("Schedule", _info(ids, "card_sched"), "every week left")]
    al = sc.get("all") or {"error": "The schedule couldn't update on this run.", "rows": []}
    if al["error"]:
        o.append(f'<p class="v2-p">{clean(al["error"])}</p></section></div>')
        return "".join(o)
    if sc["error"]:
        o.append(f'<p class="v2-p">{clean(sc["error"])}</p>')
    if not sc["error"]:                           # Nick, 12-26 ("What do the green ones mean?"): the key, first
        o.append(f'<div class="pc-key pc-vonly"><span class="lh-sub">How he&rsquo;d fit <b>{_vu(sc["fit_for"], teams)}</b> '
                 '(you), next three weeks</span><span class="pc-kks">'
                 + "".join(f'<span><i class="pc-kk{k}"></i>{t}</span>' for k, t in SCHED_KEY) + "</span></div>")
    o.append('<div class="pc-wks" role="list">')
    for w in al["rows"]:
        lab = ('<em class="pc-wkl pc-now">now</em>' if w["now"] else "") \
            + (f'<em class="pc-wkl">{clean(w["label"])}</em>' if w["label"] else "")
        b2b = f' &middot; {clean(w["b2b"])} B2B' if w["b2b"] != "0" else ""
        o.append(f'<section class="pc-wk" role="listitem"><div class="pc-wh"><b>{clean(w["w"])}</b>{lab}<span>{clean(w["dates"])}</span>'
                 f'<span class="pc-wg"><b>{clean(w["games"])}</b> game{"" if w["games"] == "1" else "s"}'
                 f'{" left" if w["now"] else ""}{b2b}</span></div>')
        if any((w.get("plus") or {}).values()):
            o.append(f'<p class="lh-sub pc-vonly">{_vu(w["plus"])}</p>')
        o.append('<div class="pc-grid">')
        for c in w["cells"]:
            cls = "pc-d" + (" pc-g " + c["cls"] if c["opp"] else "") + (" pc-past" if c["past"] else "") \
                + (" pc-b2b" if c["bb"] else "")
            o.append(f'<div class="{cls.strip()}"><span>{clean(c["dow"][:1])}</span><b>{clean(c["opp"])}</b></div>')
        o.append("</div></section>")
    o.append("</div>")
    if not sc["error"]:                           # the card's last line (rule A.6)
        o.append('<p class="lh-sub pc-noview">Pick &ldquo;I&rsquo;m&hellip;&rdquo; to see how he&rsquo;d fit your team.</p>')
    o.append("</section></div>")
    return "".join(o)


def _cal_tiles(s: dict, teams: dict) -> str:
    """A stretch's six cards and whose roster he was on (CARD_JS, cardsHtml, draws the same for any stretch)."""
    o = ['<div class="pc-cts">' + "".join(
        f'<div class="lh-kpi lh-kpi--nested"><span class="lh-label">{clean(k)}</span>'
        f'<span class="lh-kpi__value">{clean(v)}</span><span class="lh-sub">{clean(t)}</span></div>'
        for k, v, t in s["tiles"]) + "</div>"]
    if s["owners"]:
        o.append('<div class="pc-cow"><span class="lh-label">While on a roster here</span>'
                 + "".join(f"<div>{names.one(m, teams.get(m, ''))}<span>{clean(t)}</span></div>" for m, t in s["owners"]) + "</div>")
    return "".join(o)


def _career_html(c: dict, hs: dict, ids, teams: dict) -> str:
    """The career calendar (one row a season, one cell a team game: its fantasy points' band, missed in red, this
    season's games to come in grey), a line in his manager's colour under the games, the managers' chips (the
    key: a tap picks his games with that one), the shortcuts, the six cards for what's picked; then "In this
    league" and the record book (_league_html: what the History tab had)."""
    o = ['<div class="v2-pane" data-pane-of="career" hidden><section class="lh-card v2-gap8"><div class="lh-sechead">'
         '<h2 class="lh-eyebrow">Career calendar</h2>' + _info(ids, "card_cal") + "</div>"]
    if c.get("cal") is None:
        o.append(f'<p class="v2-p">{clean(c["note"])}</p></section>{_league_html(hs, ids, teams)}</div>')
        return "".join(o)
    cal = c["cal"]
    o.append('<div class="pc-cal">')
    for i, r in enumerate(cal["rows"]):
        o.append(f'<div class="pc-cr"><button type="button" class="pc-cs v2-tap" data-si="{i}"><b>{clean(r["s"])}</b> {clean(r["team"])}'
                 '</button><span class="pc-rk2">' + (f'{clean(r["rank"])} in the NBA' if r["rank"] else "")
                 + f'</span><span class="pc-cn"><b>{clean(r["fppg"])}</b> FPPG &middot; <b>{clean(r["gp"])}</b> GP &middot; '
                 f'<b>{clean(r["mpg"])}</b> MPG &middot; <b>{clean(r["miss"])}</b> missed</span>'
                 f'<span class="pc-cc" data-si="{i}" role="img" aria-label="{clean(r["aria"])}">'
                 + "".join(f'<i class="{x}"></i>' for x in r["cells"]) + "</span>")
        if r["line"]:
            o.append('<span class="pc-ob" aria-hidden="true">' + "".join(
                f'<i class="{clean(teams.get(m, ""))}" style="left:{a};width:{w}"></i>' for m, a, w in r["line"]) + "</span>")
        o.append("</div>")
    o.append('</div><span class="lh-sub">Slide across the games for any stretch, or tap one for its points.</span>')
    if cal["mgrs"]:
        o.append('<div class="pc-ck" role="group" aria-label="Whose roster">' + "".join(
            f'<button type="button" class="lh-chip {clean(teams.get(m, ""))} v2-tap" data-cm="{clean(m)}" aria-pressed="false">'
            f'<span class="lh-swatch"></span>{clean(m)}</button>' for m in cal["mgrs"]) + "</div>")
    o.append('<div class="v2-fchips" role="group" aria-label="Stretch">' + "".join(
        f'<button type="button" class="v2-fchip" data-cq="{a}-{b}" aria-pressed="{"true" if i == 0 else "false"}">{clean(t)}</button>'
        for i, (t, a, b) in enumerate(cal["quick"])) + "</div>")
    if cal["outs"]:
        o.append('<span class="lh-label">Before and after a long absence</span>'
                 '<div class="v2-fchips" role="group" aria-label="Before and after a long absence">'
                 + "".join(f'<button type="button" class="v2-fchip" data-co="{a}-{b}" aria-pressed="false">{clean(t)}</button>'
                           for t, a, b in cal["outs"]) + "</div>")
    o.append('<div class="pc-cp"><b class="pc-ct" data-p="ct" aria-live="polite">Career</b><div data-p="cb">'
             + _cal_tiles(cal["sum"], teams) + '</div><div class="pc-ck"><button type="button" class="v2-fchip" data-p="cpin" '
             'aria-pressed="false">Pin to compare</button><button type="button" class="v2-fchip" data-p="cclr" hidden>Clear</button>'
             "</div></div></section>")
    o.append(_league_html(hs, ids, teams) + "</div>")
    return "".join(o)


def _league_html(hs: dict, ids, teams: dict) -> str:
    """NB2: "In this league" (glog.league_events: kept, drafted, traded, added, dropped, oldest at the top), then
    his record-book lines when he has any."""
    o = ['<section class="lh-card v2-gap8" data-section="inleague">' + head_html("In this league", _info(ids, "card_league"))]
    if hs["events"]:
        o += [f'<div class="pc-ev"><b>{clean(x["season"])}</b><span>{_nm(x["text"], teams)}</span></div>' for x in hs["events"]]
    else:
        o.append('<p class="v2-p">He&rsquo;s never been on a roster here.</p>')
    if hs["records"]:
        o.append('<h2 class="lh-eyebrow pc-rb2">Record book</h2>')
        rs = [f'<a class="pc-rec v2-tap" href="#/league/history/records/{clean(r["go"])}"><span class="v2-minw"><b>{clean(r["record"])}</b>'
              f'<span class="lh-sub">{_nm(r["detail"], teams)}</span></span>'
              f'<span class="pc-rkp">{clean(r["rank"])} &middot; {clean(r["value"])}</span></a>' for r in hs["records"]]
        o += rs[:hs["show"]]
        if hs["more"]:
            o += [f'<details class="pc-more"><summary>{clean(hs["more"])}</summary>', *rs[hs["show"]:], "</details>"]
    return "".join(o) + "</section>"


def _keeper_html(k: dict, ids, teams: dict) -> str:
    """PC1 s.1c: the keep chance as a tile (R4, rule A.13: the ring is gone) with
    its line and rank, then the team's keeper race and keepers like him."""
    o = ['<div class="v2-pane" data-pane-of="keeper" hidden><section class="lh-card v2-gap8">'
         + head_html("Keeper outlook", _info(ids, "keep")) + '<div class="pc-keep">']
    if k["keep"] != "\u2014":
        o.append('<div class="lh-kpi lh-kpi--nested"><span class="lh-label">Keep chance</span>'
                 f'<span class="lh-kpi__value">{clean(k["keep"])}</span></div>')
    o.append(f'<div class="pc-kline"><span>{_nm(k["keep_ctx"], teams)}</span>')
    if k["rank"] != "\u2014":
        o.append(f'<span class="lh-sub">{_nm(k["rank"], teams)} &middot; POT {clean(k["pot"])}'
                 + (f' (<span class="lh-delta lh-delta--{clean(k["pot_dir"])}">{clean(k["pot_d"])}</span>)'
                    if k["pot_d"] else "") + "</span>")
    o.append("</div></div></section>")
    y = k.get("why")
    if y:
        o.append('<section class="lh-card v2-gap8">' + head_html(y["title"], _info(ids, "keep_why"), "")
                 + '<div class="pc-why"><div class="pc-wy"><span><b>A typical player</b><span class="lh-sub">'
                 f'On this roster, in his place.</span></span><b class="pc-wt">{clean(y["start"])}</b></div>')
        for x in y["rows"]:
            sub = f'<span class="lh-sub">{clean(x["sub"])}</span>' if x["sub"] else ""
            o.append(f'<div class="pc-wy"><span><b>{clean(x["label"])}</b>{sub}</span>'
                     f'<span class="lh-delta lh-delta--{clean(x["dir"])}">{clean(x["effect"])}</span></div>')
        o.append(f'<div class="pc-wy"><span><b>His keep chance</b></span><b class="pc-wt">{clean(y["total"])}</b></div>'
                 f'</div><p class="v2-p">{clean(y["level"])}</p>'
                 + (f'<p class="v2-p">{_nm(y["race"], teams)}</p>' if y["race"] else "") + "</section>")
    r = k.get("race")
    if r:
        o.append('<section class="lh-card v2-gap8">' + head_html(r["title"], _info(ids, "keep_race"), r["spots"], teams=teams)
                 + '<div class="pc-race">')
        for x in r["rows"]:
            nm = (f'<a class="lh-name v2-tap" href="{clean(x["href"])}">{clean(x["name"])}</a>' if x["href"]
                  else f'<span>{clean(x["name"])}</span>')
            o.append(f'<div class="pc-rr{" pc-me" if x["me"] else ""}"><span class="pc-rn"><span class="pc-rk">'
                     f'{clean(x["rank"])}</span>{nm}</span><span class="pc-bar"><span style="width:{clean(x["w"])}">'
                     f'</span></span><b>{clean(x["keep"])}</b></div>')
            if x["cut"]:
                o.append(f'<div class="pc-cut">{clean(r["line"])}</div>')
        o.append("</div>" + (f'<p class="lh-sub">{clean(r["more"])}</p>' if r["more"] else "")
                 + (f'<p class="v2-p">{clean(r["text"])}</p>' if r["text"] else "") + "</section>")
    lk = k.get("likes")
    if lk:
        o.append('<section class="lh-card lh-card--flush">'
                 + head_html("Keepers like him", _info(ids, "keep_like"), lk["band"], pad=True) + '<div class="v2-scroll">'
                 '<table class="lh-table pc-like"><thead><tr><th>Player</th><th>Manager</th><th>OVR</th><th>POT</th>'
                 '<th>Keep</th></tr></thead><tbody>')
        for z in lk["rows"]:
            me = ' class="pc-me"' if z["me"] else ""
            o.append(f'<tr{me}><td><a class="lh-name v2-tap" href="{clean(z["href"])}">{clean(z["name"])}</a></td>'
                     f'<td>{names.one(z["team"], teams[z["team"]]) if z["team"] in teams else clean(z["team"])}</td><td>{clean(z["ovr"])}</td><td>{clean(z["pot"])}</td>'
                     f'<td>{clean(z["keep"])}</td></tr>')
        o.append(f'</tbody></table></div><div class="lh-table-note">{clean(lk["text"])}</div></section>')
    o.append("</div>")
    return "".join(o)


def card_html(cv: dict) -> str:
    """One player's card (PC1, direction A): the hero band (Compare in it: R4,
    rule A.7), the OVR / POT / DUR tiles, then Stats / Schedule / Career / Keeper
    (NB2, 12-25: History is Career's last card, "In this league")."""
    key = cv["key"]
    ids = _CardIds(f"c-{key}-")
    h, teams = cv["hero"], cv["teams"]
    tcls = f'lh-t-{h["chip"]["slot"]}' if h["chip"]["slot"] else ""
    o = [f'<div class="v2-cardwrap pc{" " + tcls if tcls else ""}" data-card-key="{clean(key)}">',
         _hero_html(cv, ids, tcls), _tiles_html(cv, ids), '<div class="v2-pane-host pc-panes">',
         '<div class="lh-seg pc-tabs" role="tablist" data-seg="card">'
         + "".join(f'<button type="button" role="tab" data-pane="{k}" aria-selected="{"true" if i == 0 else "false"}">'
                   f'{lab}</button>' for i, (k, lab) in enumerate(TABS)) + "</div>",
         _season_html(cv["season"], ids, tcls, cv["data"], cv["worth"], teams), _sched_html(cv["sched"], ids, teams),
         _career_html(cv["career"], cv["history"], ids, teams), _keeper_html(cv["keeper"], ids, teams), "</div></div>"]
    return "".join(o)


# NB2 (12-25): the player card's script. It rides in the card index at the end of the card's stylesheet
# (card_css: one CSS comment, so no reader of the index changes), and page_players.JS runs it once, when the
# page puts the stylesheet in. WHAT IT DRAWS: the Stats tab's chart, log and averages, the calendar's picks and
# six cards, and What he's worth to each team; all from the card's own data blocks (glog.card_blob,
# card.worth_view), whose strings are escaped already. Every average comes from totals; the sums are in whole
# hundredths of a point, so they divide the same integers glog.cal_summary does. tests/test_nb2_card.py runs it
# in node against an independent recount, and against the server's own six cards.
# TOUCH: .pc-gb and .pc-cc have touch-action pan-y: a sideways drag is the card's, an up-and-down swipe is the
# page's scroll, which arrives here as a pointercancel and puts back what was picked before it.
# It must not hold the two characters that end a CSS comment, nor two braces in a row (tokens.fill's mark).
CARD_JS = r"""
(function(){
if(window.PCARD){window.PCARD.watch();return;}
var DS='\u2014',MN='\u2212',ND='\u2013',DOT=' \u00b7 ',WD='Sun,Mon,Tue,Wed,Thu,Fri,Sat'.split(','),
  MO='Jan,Feb,Mar,Apr,May,Jun,Jul,Aug,Sep,Oct,Nov,Dec'.split(','),
  COL=[['MIN'],['PTS','PTS'],['REB','REB'],['AST','AST'],['STL','ST'],['BLK','BLK'],['TO','TO'],['3PM','3PTM'],
    ['FG%','FGM','FGA'],['3P%'],['FT%','FTM','FTA']];
// ---- numbers and days, as the engine prints them
// k decimals, Python's rounding: an exact half goes to the even digit
function F(x,k){
  if(x===null){return DS;}
  k=k||1;var q=k===2?8:4,s=Math.abs(x),t=(s*q%2===1?2*Math.round(s*(k===2?50:5))/(k===2?100:10):s).toFixed(k);
  return (x<0&&+t?MN:'')+t;
}
function vs(a,b,k){
  if(a===DS||b===DS){return '';}
  k=k||1;var e=Math.pow(10,k),n=function(t){return Math.round(+t.replace(MN,'-')*e);},d=n(a)-n(b);
  return d?(d>0?'+':MN)+(Math.abs(d)/e).toFixed(k)+' vs career':'';
}
function md(t){var d=new Date(t);return MO[d.getUTCMonth()]+' '+d.getUTCDate();}
function wd(t){return WD[new Date(t).getUTCDay()]+' '+md(t);}
function yr(t){return new Date(t).getUTCFullYear();}
function mdy(t){return md(t)+', '+yr(t);}
function span(a,b){var p=new Date(a),q=new Date(b);
  return a===b?md(a):md(a)+ND+(p.getUTCMonth()===q.getUTCMonth()&&yr(a)===yr(b)?q.getUTCDate():md(b));}
function at(g){return g.op?(g.op.charAt(0)==='@'?' at '+g.op.slice(1):' vs '+g.op):'';}
function games(n){return n+(n===1?' game':' games');}
function band(f){var v=+F(f/100).replace(MN,'-');return v<20?'l':v<35?'m':'h';}
// ---- the card's one list of games (glog.card_blob): R.S the seasons, R.F every game in order
function load(D){
  var R={D:D,S:[],F:[],K:{}};
  D.k.forEach(function(x,i){R.K[x]=i;});
  D.S.forEach(function(s,si){
    var z=Date.parse(s.d0+'T12:00:00Z'),d=s.d?s.d.split(','):[],op=s.op.split(','),v=s.v.split(','),mn=s.mn.split(','),
      c=s.c.split(','),w={},x=(s.vs||'').split(','),r,
      q={s:s.s,tm:s.tm,si:si,now:s.s===D.now,f:s.f||'',mp:s.mp||'',a:R.F.length,g:[],fut:[]};
    for(r in s.w){s.w[r].split(',').forEach(function(i){w[i]=r;});}
    d.forEach(function(k,i){
      var g={i:i,x:R.F.length,si:si,t:z+k*864e5,op:op[i],f:v[i]===''?null:Math.round(v[i]*100),m:mn[i]===''?null:+mn[i],
        c:c[i]?c[i].split('.').map(Number):null,w:w[i]||'',o:s.o.charAt(i)==='-'?null:s.m[+s.o.charAt(i)],
        vs:x[i]||'',vw:(s.vw||'').charAt(i)==='1',st:(s.st||'').charAt(i)};
      q.g.push(g);R.F.push(g);});
    if(s.fd){r=s.fo.split(',');s.fd.split(',').forEach(function(k,i){q.fut.push({t:z+k*864e5,op:r[i]});});}
    R.S.push(q);});
  R.A=D.T.map(function(t){return {s:t.s,tm:'',f:'',mp:'',T:{gp:t.gp,f:t.f,m:0,mn:0,fm:0,c:t.c,cg:t.gp}};})
    .concat(R.S.filter(function(q){return q.g.some(function(g){return g.f!==null;});}).map(function(q){return {s:q.s,tm:q.tm,f:q.f,mp:q.mp,T:sum(q.g)};}))
    .sort(function(a,b){return a.s<b.s?-1:1;});
  return R;
}
// totals: gp games, f points (hundredths), m minutes over mn games (fm: those games' points), c counts over cg games
function sum(gs){
  var T={gp:0,f:0,m:0,mn:0,fm:0,c:[],cg:0};
  gs.forEach(function(g){if(g.f===null){return;}T.gp++;T.f+=g.f;
    if(g.m!==null){T.mn++;T.m+=g.m;T.fm+=g.f;}
    if(g.c){T.cg++;g.c.forEach(function(v,i){T.c[i]=(T.c[i]||0)+v;});}});
  return T;
}
function add(Ts){
  var T={gp:0,f:0,m:0,mn:0,fm:0,c:[],cg:0};
  Ts.forEach(function(t){['gp','f','m','mn','fm','cg'].forEach(function(k){T[k]+=t[k];});
    t.c.forEach(function(v,i){T.c[i]=(T.c[i]||0)+v;});});
  return T;
}
function fppg(T){return T.gp?T.f/(100*T.gp):null;}
// a column's average from the totals: a percentage from makes and attempts, never an average of averages
function avg(R,T,c){
  if(c[0]==='MIN'){return T.mn?T.m/T.mn:null;}
  if(!c[1]||!T.cg){return null;}                                 // 3P%: no attempts on file
  if(c[2]){var n=T.c[R.K[c[2]]];return n?100*T.c[R.K[c[1]]]/n:null;}
  return T.c[R.K[c[1]]]/T.cg;
}
// ---- the Stats tab: the chart, the log, the averages
function barsHtml(R,V){
  var all=V.s==='all',rows=all?R.A:R.S[V.s].g,own=all?null:R.S[V.s],T=all?null:sum(rows),
    v=function(r){return all?fppg(r.T):r.f===null?null:r.f/100;},
    top=Math.max.apply(0,rows.map(function(r){return v(r)||0;}).concat(1)),a=all?null:fppg(T),
    h=function(x,k){return Math.max(x/top*k,1.5).toFixed(1)+'%';};
  if(all){return rows.map(function(r){var x=v(r);
    return '<i style="height:'+h(x,86)+'"><span>'+(r.f||F(x))+'</span></i>';}).join('');}
  var t=a===null?'':own.now&&own.f?own.f:F(a);
  return rows.map(function(g){return g.f===null?'<i class="x"></i>':'<i style="height:'+h(g.f/100,100)+'"></i>';}).join('')+
    (a!==null&&a>0?'<u style="bottom:'+h(a,100)+'"></u><b style="bottom:'+h(a,100)+'"><em>avg</em>'+t+'</b>':'');
}
function axisHtml(R,V){
  if(V.s==='all'){return R.A.map(function(r){return '<span>\u2019'+r.s.slice(5)+'</span>';}).join('');}
  var g=R.S[V.s].g;return '<span>'+wd(g[0].t)+'</span>'+(g.length>1?'<span>'+wd(g[g.length-1].t)+'</span>':'');
}
function picked(R,V){var g=R.S[V.s].g;return V.sel?g.slice(V.sel[0],V.sel[1]+1):g;}
function sayHtml(R,V){
  if(V.s==='all'){return 'His average each season.';}
  var g=R.S[V.s].g;
  if(V.one!==null){var o=g[V.one];return '<b>'+wd(o.t)+at(o)+': '+(o.f===null?'missed':F(o.f/100))+'</b>';}
  return V.sel?'<b>'+span(g[V.sel[0]].t,g[V.sel[1]].t)+'</b>':'Tap a bar for its game, or slide across for a stretch.';
}
function pager(n,p){
  if(n<2){return '';}
  var h='<nav class="v2-pager" aria-label="Pages">';
  for(var k=0;k<n;k++){h+='<button type="button" class="v2-pgb" data-pp="'+k+'" aria-label="Page '+(k+1)+' of '+n+'"'+(k===p?' aria-current="page"':'')+'>'+(k+1)+'</button>';}
  return h+'</nav>';
}
function th(x,c){return '<th'+(c?' class="'+c+'"':'')+'>'+x+'</th>';}
function td(x,c){return '<td'+(c?' class="'+c+'"':'')+'>'+x+'</td>';}
function logHtml(R,V){
  var h,rows,n;
  if(V.s==='all'){
    return '<div class="v2-scroll"><table class="lh-table pc-log"><thead><tr>'+th('Season','pc-l-day')+th('GP')+th('FP')+
      COL.map(function(c){return th(c[0]);}).join('')+'</tr></thead><tbody>'+R.A.slice().reverse().map(function(r){
        return '<tr>'+td('<b>'+r.s+'</b>'+(r.tm?' <span class="lh-sub">'+r.tm+'</span>':''),'pc-l-day')+td(r.T.gp)+td('<b>'+(r.f||F(fppg(r.T)))+'</b>')+
          COL.map(function(c){return td(c[0]==='MIN'&&r.mp?r.mp:F(avg(R,r.T,c)));}).join('')+'</tr>';}).join('')+'</tbody></table></div>';}
  var now=R.S[V.s].now;
  rows=picked(R,V).slice().reverse();n=Math.ceil(rows.length/10);V.pg=Math.max(0,Math.min(V.pg,n-1));
  h='<div class="v2-scroll"><table class="lh-table pc-log"><thead><tr>'+th('Date','pc-l-day')+th('Opp')+th('FP')+(now?th('vs proj'):'')+
    ['MIN','PTS','REB','AST','STL','BLK','TO','3PM','FG','FT'].map(function(x){return th(x);}).join('')+(now?th('Start','pc-l-st'):'')+'</tr></thead><tbody>';
  rows.slice(V.pg*10,V.pg*10+10).forEach(function(g){
    var on=V.one===g.i,c=function(k){return g.c?g.c[R.K[k]]:DS;},pr=function(a,b){return g.c?c(a)+'-'+c(b):DS;},
      st=now?td(g.st==='s'?'\u2713':g.st==='b'?ND:'','pc-l-st'):'',
      d='<tr data-row="'+g.i+'"'+(on?' class="pc-lon"':'')+'>'+td('<button type="button" class="pc-rb"'+(on?' aria-pressed="true"':'')+'>'+wd(g.t)+'</button>','pc-l-day')+td(g.op||DS);
    h+=g.f===null?d+'<td colspan="'+(now?12:11)+'" class="pc-lm">'+(g.w||'Missed')+'</td>'+st+'</tr>':
      d+td('<b>'+F(g.f/100)+'</b>')+(now?td(g.vs,'lh-delta'+(g.vs.charAt(0)==='+'?' lh-delta--up':g.vs.charAt(0)===MN?' lh-delta--down':'')+(g.vw?' pc-vw':'')):'')+
      td(g.m===null?DS:g.m)+COL.slice(1,8).map(function(x){return td(c(x[1]));}).join('')+td(pr('FGM','FGA'))+td(pr('FTM','FTA'))+st+'</tr>';});
  return h+'</tbody></table></div>'+pager(n,V.pg);
}
function metaText(R,V){return V.s==='all'?'per game':V.sel?games(picked(R,V).length)+' picked':R.S[V.s].s;}
function avgHtml(R,V){
  var all=V.s==='all',T=all?add(R.A.map(function(r){return r.T;})):sum(picked(R,V)),q=all||V.sel?null:R.S[V.s];
  return '<div class="lh-sechead"><h2 class="lh-eyebrow">NBA averages</h2><span class="lh-meta">'+(all?'since '+R.A[0].s:V.sel?'the games you picked':q.s)+
    '</span></div><div class="pc-ag"><div><em>GP</em><b>'+T.gp+'</b></div>'+COL.map(function(c){
      return '<div><em>'+c[0]+'</em><b>'+(c[0]==='MIN'&&q&&q.mp?q.mp:F(avg(R,T,c)))+'</b></div>';}).join('')+'</div>'+
    (all&&T.mn&&T.mn<T.gp?'<p class="lh-sub">Minutes since '+R.S.filter(function(x){return x.g.some(function(g){return g.m!==null;});})[0].s+'.</p>':'');
}
function q1(R,k){return R.el.querySelector('[data-p="'+k+'"]');}
function mark(R){                                            // which bars are lit: classes only, so a drag stays smooth
  var V=R.V,b=q1(R,'gb').children,any=V.one!==null||V.sel;
  if(V.s!=='all'){for(var i=0;i<R.S[V.s].g.length;i++){var inn=V.sel&&i>=V.sel[0]&&i<=V.sel[1],on=V.one!==null?V.one===i:inn;
    b[i].classList.toggle('on',!!on);b[i].classList.toggle('dim',!!any&&!on&&!inn);}}
  q1(R,'gt').innerHTML=sayHtml(R,V);q1(R,'gc').hidden=!any;
}
function rows(R){
  var V=R.V,box=q1(R,'lg'),s=box.querySelector('.v2-scroll'),x=s?s.scrollLeft:0;
  q1(R,'lt').textContent=V.s==='all'?'Season by season':'Game log';q1(R,'lm').textContent=metaText(R,V);
  box.innerHTML=logHtml(R,V);if(x){box.querySelector('.v2-scroll').scrollLeft=x;}
  q1(R,'avs').innerHTML=avgHtml(R,V);
}
function stats(R){
  var V=R.V,all=V.s==='all',gb=q1(R,'gb'),gx=q1(R,'gx');
  q1(R,'cht').textContent='Fantasy points by '+(all?'season':'game');
  gb.className='pc-gb'+(all?' pc-al':'');gx.className='pc-gx'+(all?' pc-al':'');
  gb.innerHTML=barsHtml(R,V);gx.innerHTML=axisHtml(R,V);
  gb.setAttribute('aria-label',all?'His fantasy points a game, each season: the table below has them':
    'His fantasy points, game by game, '+R.S[V.s].s+': the game log below has each one');
  mark(R);rows(R);
}
// a game's light: from its bar (jump: the log turns to its page) or from its row
function one(R,i,jump){
  var V=R.V;if(jump){V.sel=null;}
  V.one=V.one===i?null:i;
  if(jump&&V.one!==null){V.pg=Math.floor((R.S[V.s].g.length-1-i)/10);}
  mark(R);rows(R);
}
function barAt(R,x){
  var b=q1(R,'gb').children,n=R.S[R.V.s].g.length,a=b[0].getBoundingClientRect().left,z=b[n-1].getBoundingClientRect().right;
  return Math.max(0,Math.min(n-1,Math.floor((x-a)/(z-a)*n)));
}
// ---- the career calendar
function stretch(R,U){
  var gs=R.F.slice(U.a,U.b+1);return U.own?gs.filter(function(g){return g.o===U.own;}):gs;
}
function whole(R,U){return !U.own&&U.a===0&&U.b===R.F.length-1;}
function seasonOf(R,U){return U.own?null:R.S.filter(function(q){return q.g.length&&q.a===U.a&&q.a+q.g.length-1===U.b;})[0]||null;}
// the six cards (glog.cal_summary prints the career's)
function tiles(R,U){
  var gs=stretch(R,U),T=sum(gs),z=whole(R,U),q=seasonOf(R,U),C=sum(R.F),run=0,out=0,best=null,miss=gs.length-T.gp,
    n=function(t){return [F(fppg(t)),F(t.mn?t.m/t.mn:null),t.m?F(t.fm/(100*t.m),2):DS];},a=n(T),c=n(C);
  if(q){a[0]=q.f||a[0];a[1]=q.mp||a[1];}
  gs.forEach(function(g){run=g.f===null?run+1:0;out=Math.max(out,run);if(g.f!==null&&(!best||g.f>best.f)){best=g;}});
  return [['FPPG',a[0],z?'':vs(a[0],c[0])],['MPG',a[1],z?'':vs(a[1],c[1])],['FP per min',a[2],z?'':vs(a[2],c[2],2)],
    ['Played',T.gp+' of '+gs.length,gs.length?F(100*miss/gs.length)+'% missed':''],
    ['Best game',best?F(best.f/100):DS,best?mdy(best.t):''],
    ['Longest out',''+out,out===1?'game in a row':'games in a row']];
}
function mgr(R,m){return '<span class="v2-mgr '+(R.D.cls[m]||'')+'">'+m+'</span>';}
function cardsHtml(R,U){
  var P=U.pin,own={},k,h='',same=P&&P.a===U.a&&P.b===U.b&&P.own===U.own;
  if(P&&!same){                                  // CV1: just pinned, his numbers stay until there's a second stretch
    var x=tiles(R,P),y=tiles(R,U);
    return '<table class="lh-table pc-cc2"><thead><tr><th></th>'+th(U.n?U.n[0]:P.name)+th(U.n?U.n[1]:U.name)+'</tr></thead><tbody>'+
      x.map(function(v,i){return '<tr>'+td(v[0])+td(v[1])+td('<b>'+y[i][1]+'</b>')+'</tr>';}).join('')+'</tbody></table>';}
  if(same){h='<span class="lh-sub">Pinned. Now pick another stretch.</span>';}
  if(U.a===U.b&&!U.own){var g=R.F[U.a];h+='<span class="lh-sub">'+R.S[g.si].s+DOT+(g.o?'on '+mgr(R,g.o)+'\u2019s roster':'on no roster here')+'</span>';}
  h+='<div class="pc-cts">'+tiles(R,U).map(function(v){return '<div class="lh-kpi lh-kpi--nested"><span class="lh-label">'+v[0]+
    '</span><span class="lh-kpi__value">'+v[1]+'</span><span class="lh-sub">'+v[2]+'</span></div>';}).join('')+'</div>';
  stretch(R,U).forEach(function(g){if(g.f!==null&&g.o){var w=own[g.o]=own[g.o]||[0,0];w[0]++;w[1]+=g.f;}});
  k=Object.keys(own).sort(function(a,b){return own[b][0]-own[a][0]||(a<b?-1:1);});
  if(k.length){h+='<div class="pc-cow"><span class="lh-label">While on a roster here</span>'+k.map(function(m){
    return '<div>'+mgr(R,m)+'<span>'+games(own[m][0])+DOT+F(own[m][1]/(100*own[m][0]))+' FPPG</span></div>';}).join('')+'</div>';}
  return h;
}
function nameOf(R,a,b){
  var p=R.F[a],q=R.F[b],x=R.S[p.si],y=R.S[q.si];
  if(a===0&&b===R.F.length-1){return 'Career';}
  if(a===b){return wd(p.t)+(', '+yr(p.t))+at(p)+': '+(p.f===null?'missed'+(p.w?' ('+p.w+')':''):F(p.f/100));}
  if(p.i===0&&q.i===y.g.length-1){return x===y?x.s:x.s+' to '+y.s;}
  return (yr(p.t)===yr(q.t)?md(p.t):mdy(p.t))+' to '+mdy(q.t);
}
function draw(R){
  var U=R.U,z=whole(R,U),cal=R.el.querySelector('.pc-cal'),bs,i;
  R.cells.forEach(function(c,x){var g=R.F[x];
    c.classList.toggle('pc-in',x>=U.a&&x<=U.b&&(!U.own||g.o===U.own));
    c.classList.toggle('pc-pn',!!U.pin&&x>=U.pin.a&&x<=U.pin.b&&(!U.pin.own||g.o===U.pin.own));
    c.classList.toggle('pc-on',U.a===U.b&&x===U.a);});
  if(R.fon){R.fon.classList.remove('pc-on');R.fon=null;}
  cal.classList.toggle('pc-rng',!z);
  bs=R.el.querySelectorAll('[data-cq],[data-co],[data-cm]');
  for(i=0;i<bs.length;i++){bs[i].setAttribute('aria-pressed',String(bs[i]===U.on||z&&!U.on&&bs[i].getAttribute('data-cq')==='0-'+U.b));}
  q1(R,'ct').innerHTML=U.pin&&U.n?U.n[2]:U.name;q1(R,'cb').innerHTML=cardsHtml(R,U);
  var p=q1(R,'cpin');p.textContent=U.pin?'Unpin':'Pin to compare';p.setAttribute('aria-pressed',String(!!U.pin));
  p.hidden=U.a===U.b&&!U.pin;q1(R,'cclr').hidden=z&&!U.pin;
}
function pick(R,a,b,o){
  var U=R.U;o=o||{};
  R.U={a:Math.min(a,b),b:Math.max(a,b),own:o.own||null,on:o.on||null,pin:o.pin||(U.n?null:U.pin),n:o.n||null};
  R.U.name=o.name||nameOf(R,R.U.a,R.U.b);draw(R);
}
function career(R){R.U={a:0,b:R.F.length-1,own:null,on:null,pin:null,n:null,name:'Career'};}
// the games he played either side of a long absence: the last 15 before it, pinned, and the first 15 after
function around(R,b,x,y){
  var k=R.D.side,i,n=0,m=0,p=x,q=y,t=b.textContent;
  for(i=x-1;i>=0&&n<k;i--){if(R.F[i].f!==null){n++;p=i;}}
  for(i=y+1;i<R.F.length&&m<k;i++){if(R.F[i].f!==null){m++;q=i;}}
  if(n&&m){pick(R,y+1,q,{on:b,pin:{a:p,b:x-1,own:null},n:[games(n)+' before',games(m)+' after',t+' missed']});return;}
  R.U.pin=null;                                               // CV1: no game on one side: say so
  if(n){pick(R,p,x-1,{on:b,name:'Last '+games(n)+' before it, none since'});}
  else{pick(R,y+1,q,{on:b,name:'First '+games(m)+' after it, none before'});}
}
// where a finger is: the nearest season's row, then the square across it (g: a game to come has none)
function cellAt(R,x,y){
  var best=null,bd=1/0;R.rows.forEach(function(r){var z=r.el.getBoundingClientRect(),d=y<z.top?z.top-y:y>z.bottom?y-z.bottom:0;if(d<bd){bd=d;best=[r,z];}});
  var r=best[0],n=r.q.g.length+r.q.fut.length,k=Math.max(0,Math.min(n-1,Math.floor((x-best[1].left)/best[1].width*n)));
  return {x:r.q.a+Math.min(k,r.q.g.length-1),fut:k>=r.q.g.length?r.q.fut[k-r.q.g.length]:null,el:r.el.children[k]};
}
// ---- what he's worth to each team (card.worth_view: the engine's own strings)
function worth(R){
  var W=R.W,el=R.el.querySelector('[data-p="worth"]');if(!el){return;}
  var r=range(R),rows=W.v[r],me=window.HUBVIEW?window.HUBVIEW.get():'',num=function(m){for(var i=0;i<rows.length;i++){if(rows[i][0]===m){return +rows[i][1].replace(MN,'-').replace(/,/g,'');}}return null;},
    h=rows.map(function(x){return '<div class="pc-wo"><a class="lh-chip '+(R.D.cls[x[0]]||'')+' v2-mini v2-tap" href="#/manager/'+encodeURIComponent(x[0])+'"><span class="lh-swatch"></span>'+x[0]+
      '</a><span class="pc-wl '+(R.D.cls[x[0]]||'')+'"><i style="width:'+x[2]+'"></i></span><b>'+x[1]+'</b><em>'+(x[0]===me?'you':x[0]===W.own?'has him':'')+'</em></div>';}).join('');
  if(W.own&&num(W.own)!==null){                          // a free agent's number has another baseline: no comparison
    var a=me&&num(me)!==null?me:'',o=W.own;
    if(!a||a===o){var rest=rows.filter(function(x){return x[0]!==W.own;});if(a){o=rest.length?rest[0][0]:'';}else{a=rest.length?rest[0][0]:'';}}
    if(a&&o){var d=num(a)-num(o),you=function(m,s){return m===me?(s||'you'):mgr(R,m);};
      var nz=W.noise[r];                                      // the tables' own rule: a gap inside the noise is none, nor is one between two that he doesn't help
      h+='<p class="v2-p">'+(Math.max(num(a),num(o))<=nz[0]?'The best free agent would do as much or more for '+you(a)+' or '+you(o)+'.':Math.abs(d)<=nz[1]?'He\u2019s worth about the same to '+you(a)+' and '+you(o)+'.':
        d>0?'He\u2019s worth <b>'+d+' more</b> to '+you(a)+' than to '+you(o)+'.':'He\u2019s worth <b>'+(-d)+' more</b> to '+you(o)+' than to '+you(a)+'.')+'</p>';}}
  el.innerHTML=h;
}
function range(R){
  var W=R.W,k='';try{k=(window.HUBRANGE?window.HUBRANGE.get():'')||'';}catch(e){k='';}
  if(R.rg){k=R.rg;}
  return W.v[k]?k:W.default;
}
// ---- one card, when it opens
function init(el){
  if(!el||el._p){return el?el._p:null;}
  var d=el.querySelector('script.pc-data'),w=el.querySelector('script.pc-wdata'),R=d?load(JSON.parse(d.textContent)):{D:{cls:{}},S:[],F:[]};
  R.el=el;el._p=R;
  if(w){R.W=JSON.parse(w.textContent);R.D.cls=R.W.cls;var s=el.querySelector('[data-pwr]');if(s){s.value=range(R);}worth(R);}
  if(d&&q1(R,'gb')){
    var i=R.S.length-1;while(i>0&&!R.S[i].g.length){i--;}
    R.V={s:i,sel:null,one:null,pg:0};
    if(R.S[i].g.length){stats(R);}}
  if(el.querySelector('.pc-cal')){
    R.rows=[];R.cells=[];
    var rs=el.querySelectorAll('.pc-cc');for(var j=0;j<rs.length;j++){var q=R.S[+rs[j].getAttribute('data-si')];
      R.rows.push({el:rs[j],q:q});for(var k=0;k<q.g.length;k++){R.cells[q.a+k]=rs[j].children[k];}}
    career(R);}
  // an old link's tab: "history" is in Career now, "season" is Stats
  var p=location.hash.split('?')[0].split('/')[3],t={season:'stats',history:'career',schedule:'sched'}[p]||p;
  if(t){var b=el.querySelector('.pc-tabs [data-pane="'+t.replace(/\W/g,'')+'"]');if(b&&b.getAttribute('aria-selected')!=='true'){b.click();}}
  return R;
}
function of(t){return init(t.closest('.pc'));}
var G=null;                                                    // a finger down: on the chart or the calendar
document.addEventListener('pointerdown',function(e){
  var t=e.target.closest&&e.target.closest('.pc-gb,.pc-cc'),R=t&&!e.button?of(t):null;if(!R||G){return;}
  if(t.classList.contains('pc-gb')){
    if(R.V.s==='all'){return;}
    var V=R.V;G={R:R,id:e.pointerId,x:e.clientX,a:barAt(R,e.clientX),was:[V.sel,V.one,V.pg]};
    var pane=t.closest('.v2-pane');pane.style.minHeight=pane.offsetHeight+'px';                // the log shrinks: the chart must not move
  }else{G={R:R,id:e.pointerId,x:e.clientX,cal:cellAt(R,e.clientX,e.clientY),was:R.U};}
});
document.addEventListener('pointermove',function(e){
  if(!G||e.pointerId!==G.id||!G.mv&&Math.abs(e.clientX-G.x)<6){return;}
  G.mv=true;var R=G.R,b;
  if(G.cal){b=cellAt(R,e.clientX,e.clientY).x;if(b!==G.b){G.b=b;R.U=G.was;pick(R,G.cal.x,b);}return;}
  b=barAt(R,e.clientX);if(b===G.b){return;}G.b=b;
  R.V.one=null;R.V.sel=[Math.min(G.a,b),Math.max(G.a,b)];R.V.pg=0;mark(R);rows(R);
});
function lift(){if(G&&!G.cal){q1(G.R,'gb').closest('.v2-pane').style.minHeight='';}}
document.addEventListener('pointerup',function(e){
  if(!G||e.pointerId!==G.id){return;}var g=G,R=g.R;lift();G=null;if(g.mv){return;}
  if(!g.cal){one(R,g.a,true);return;}
  pick(R,g.cal.x,g.cal.x);
  if(g.cal.fut){                                              // a game to come: its day, and no numbers
    career(R);draw(R);g.cal.el.classList.add('pc-on');R.fon=g.cal.el;
    q1(R,'ct').textContent=wd(g.cal.fut.t)+at(g.cal.fut)+': to come';q1(R,'cb').innerHTML='';q1(R,'cpin').hidden=true;q1(R,'cclr').hidden=false;}
});
// the page took the finger to scroll: what was picked before it stays
document.addEventListener('pointercancel',function(e){
  if(!G||e.pointerId!==G.id){return;}var g=G,R=g.R;lift();G=null;if(!g.mv){return;}
  if(g.cal){R.U=g.was;draw(R);return;}
  R.V.sel=g.was[0];R.V.one=g.was[1];R.V.pg=g.was[2];mark(R);rows(R);
});
document.addEventListener('change',function(e){
  var t=e.target;if(!t.matches){return;}
  if(t.matches('[data-pss]')){var R=of(t);R.V={s:t.value==='all'?'all':+t.value,sel:null,one:null,pg:0};stats(R);}
  if(t.matches('[data-pwr]')){var Q=of(t);Q.rg=t.value;try{if(window.HUBRANGE){window.HUBRANGE.set(t.value);Q.rg='';}}catch(x){}worth(Q);}
});
document.addEventListener('click',function(e){
  var t=e.target.closest&&e.target.closest('[data-pp],[data-p="gc"],tr[data-row],[data-cq],[data-co],[data-cm],[data-p="cpin"],[data-p="cclr"],button.pc-cs'),R,r,U;
  if(!t||!t.closest('.pc')){return;}R=of(t);U=R.U;
  if(t.hasAttribute('data-pp')){R.V.pg=+t.getAttribute('data-pp');rows(R);return;}
  if(t.hasAttribute('data-row')){one(R,+t.getAttribute('data-row'),false);return;}
  if(t.hasAttribute('data-cq')){r=t.getAttribute('data-cq').split('-');pick(R,+r[0],+r[1],{on:t,name:t.textContent});return;}
  if(t.hasAttribute('data-co')){r=t.getAttribute('data-co').split('-');around(R,t,+r[0],+r[1]);return;}
  if(t.hasAttribute('data-cm')){r=t.getAttribute('data-cm');
    if(U.own===r){career(R);draw(R);}else{pick(R,0,R.F.length-1,{on:t,own:r,name:'With '+mgr(R,r)});}return;}
  if(t.classList.contains('pc-cs')){r=R.S[+t.getAttribute('data-si')];if(r.g.length){pick(R,r.a,r.a+r.g.length-1);}return;}
  r=t.getAttribute('data-p');
  if(r==='gc'){R.V.sel=R.V.one=null;R.V.pg=0;mark(R);rows(R);return;}
  if(r==='cpin'){if(U.pin){U.pin=null;U.n=null;}else{U.pin={a:U.a,b:U.b,own:U.own,name:U.name};}draw(R);return;}
  career(R);draw(R);
});
function again(){var el=document.querySelector('#card-body .pc');if(el&&init(el).W){el._p.rg='';var s=el.querySelector('[data-pwr]');if(s){s.value=range(el._p);}worth(el._p);}}
document.addEventListener('hub:viewer',again);document.addEventListener('hub:range',again);
window.PCARD={load:load,sum:sum,add:add,avg:avg,F:F,vs:vs,tiles:tiles,cardsHtml:cardsHtml,barsHtml:barsHtml,axisHtml:axisHtml,logHtml:logHtml,
  avgHtml:avgHtml,metaText:metaText,sayHtml:sayHtml,nameOf:nameOf,band:band,COL:COL,init:init,watch:watch};
function watch(){                                             // each card, when the page puts it in
  var body=document.getElementById('card-body');if(!body||body._w){return;}body._w=1;
  var open=function(){init(body.querySelector('.pc'));};new MutationObserver(open).observe(body,{childList:true});open();
}
watch();
})();
"""

# A manager's name on the hero's band stays the band's white: his ink shade is the band itself (12-25).
# PC1: the card's own stylesheet. It rides ONCE in the card index (publish:
# the index part; preview: #v2-cards), inserted by the page on the first card
# it opens, so the first load does not carry it (card_css adds the viewer's
# fit colours, one rule per manager). Tokens only: no hex, no px.
CARD_CSS = """
.pc{display:flex;flex-direction:column}
.pc-hero{position:relative;overflow:hidden;min-height:calc(var(--headshot-hero) + var(--headshot-feature) - var(--space-24));padding:var(--space-16);padding-right:var(--headshot-feature);display:flex;flex-direction:column;gap:var(--space-10);color:var(--ink-on-dark);background:radial-gradient(120% 90% at 85% 100%,var(--team) 0,var(--team-ink) 75%)}
.pc-hero[data-band="fa"]{background:radial-gradient(120% 90% at 85% 100%,var(--seq-3) 0,var(--dark-raised) 75%)}
.pc-hero::after{content:"";position:absolute;inset:0;pointer-events:none;background-image:repeating-linear-gradient(115deg,color-mix(in srgb,var(--surface) 7%,transparent) 0 0.12em,transparent 0.12em 0.9em)}
.pc-who{position:relative;z-index:2;display:flex;flex-direction:column;gap:var(--space-6);min-width:0}
.pc-name{margin:0;font-family:var(--font-display);font-size:var(--type-display-xl-size);font-weight:700;line-height:1;letter-spacing:var(--type-display-xl-ls);text-wrap:balance;overflow-wrap:anywhere}
.pc-bio{margin:0;font-size:var(--type-meta-size);font-weight:700;color:var(--ink-on-dark)}
.pc-cmp{position:absolute;z-index:3;top:var(--space-4);right:calc(var(--headshot-feature) * -1 + var(--space-16));display:inline-flex;align-items:center;min-height:var(--tap-min);font-size:var(--type-meta-size);font-weight:800;color:var(--ink-on-dark);text-decoration:none}
.pc-chips{display:flex;flex-wrap:wrap;gap:var(--space-6);align-items:center}
.pc-hero .lh-status{background:var(--surface);border-radius:var(--radius-pill);padding:var(--space-2) var(--space-10)}
.pc-tchip{display:inline-flex;align-items:center;min-height:var(--tap-min);font-size:var(--type-meta-size);font-weight:800;color:var(--ink-on-dark);text-decoration:none}
.pc-tchip::before{content:"";display:inline-block;width:var(--space-10);height:var(--space-10);border-radius:var(--radius-3);background:var(--team-tint);margin-right:var(--space-6)}
.pc-hero[data-band="fa"] .pc-tchip::before{background:var(--ink-on-dark-3)}
#hub .pc-hero .v2-mgr{color:inherit}
.pc-note{margin:0;font-size:var(--type-small-size);color:var(--ink-on-dark)}
.pc-arch{position:relative;z-index:2;margin-top:auto;display:flex;flex-direction:column;gap:var(--space-2)}
.pc-arch .v2-arch-h{color:var(--ink-on-dark)}
.pc-archk{font-size:var(--type-small-size);font-weight:700;color:var(--ink-on-dark-2)}
.pc-arch .lh-info button{color:var(--ink-on-dark)}
.pc-mtag{display:inline-flex;align-items:center;background:var(--surface);color:var(--ink);border-radius:var(--radius-pill);padding:var(--space-2) var(--space-10);font-size:var(--type-small-size);font-weight:800}
.pc-mtagn{font-size:var(--type-small-size);font-weight:700;color:var(--ink-on-dark-2);font-variant-numeric:tabular-nums}
.pc-photo{position:absolute;right:0;bottom:0;z-index:1;width:calc(var(--headshot-hero) + var(--space-24) * 2);height:calc(var(--headshot-hero) + var(--space-24) * 2);display:flex;align-items:flex-end;justify-content:center}
.pc-photo img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;object-position:center bottom}
.pc-photo[data-photo-kind="framed"],.pc-photo[data-photo-kind="none"]{right:var(--space-16);bottom:var(--space-16);width:var(--headshot-feature);height:var(--headshot-feature);border-radius:var(--radius-14);overflow:hidden;background:var(--team-tint);box-shadow:0 0 0 var(--space-2) var(--team-tint);align-items:center}
.pc-hero[data-band="fa"] .pc-photo[data-photo-kind="framed"],.pc-hero[data-band="fa"] .pc-photo[data-photo-kind="none"]{background:var(--surface-sunken);box-shadow:0 0 0 var(--space-2) var(--ink-on-dark-3)}
.pc-photo[data-photo-kind="framed"] img{object-fit:cover;object-position:center}
.pc-photo[data-photo-kind="cut"] .v2-ini{display:none}
.pc-photo .v2-ini{color:var(--team-ink,var(--ink-3))}
.pc-tiles{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:var(--space-8);padding:var(--space-12) var(--space-16);background:var(--surface);border-bottom:var(--hairline) solid var(--line)}
.pc-tile{padding:var(--space-8) var(--space-10);align-items:center;text-align:center}
.pc-tile .v2-kpi-head{justify-content:center}
.pc-tv{font-family:var(--font-display);font-size:var(--type-display-xl-size);font-weight:700;line-height:1.05;font-variant-numeric:tabular-nums}
.pc-flat{color:var(--ink-3)}
.pc-tile .lh-delta{white-space:normal}
.pc-tabs{position:sticky;top:0;z-index:5;margin:var(--space-14) var(--space-12) 0}
.pc-panes{display:flex;flex-direction:column}
.pc-panes>.v2-pane{padding:var(--space-12);display:flex;flex-direction:column;gap:var(--space-12)}
.pc .lh-grades.v2-g9{grid-template-columns:repeat(3,minmax(0,1fr))}
.pc .v2-cline .lh-c-line{stroke:var(--team,var(--ink-2))}
.pc .v2-cline .v2-dot{fill:var(--team,var(--ink-2))}
.pc-vonly{display:none}
#hub[data-viewer] .pc-vonly{display:block}
#hub[data-viewer] span.pc-vonly{display:inline}
#hub[data-viewer] .pc-noview{display:none}
.pc-keep{display:grid;grid-template-columns:auto minmax(0,1fr);gap:var(--space-14);align-items:center}
.lh-table.pc-like .lh-name{white-space:normal}
.pc-kline{display:flex;flex-direction:column;gap:var(--space-4);font-size:var(--type-body-size);font-weight:700;min-width:0}
.pc-race{display:flex;flex-direction:column}
.pc-rr{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr) auto;gap:var(--space-8);align-items:center;min-height:var(--tap-min);font-size:var(--type-meta-size)}
.pc-rn{display:flex;align-items:center;gap:var(--space-4);min-width:0}
.pc-rk{color:var(--ink-3);font-variant-numeric:tabular-nums}
.pc-rr b{text-align:right;font-variant-numeric:tabular-nums}
.pc-bar{display:block;height:var(--space-8);border-radius:var(--radius-pill);background:var(--seq-1);overflow:hidden}
.pc-bar>span{display:block;height:100%;background:var(--seq-2);background:color-mix(in srgb,var(--team,var(--seq-3)) 40%,var(--surface))}
.pc-rr.pc-me{font-weight:800}
.pc-rr.pc-me .pc-bar>span{background:var(--team,var(--seq-3))}
.pc-cut{border-top:var(--space-2) dashed var(--seq-2);margin:var(--space-4) 0;padding-top:var(--space-2);font-size:var(--type-small-size);font-weight:800;color:var(--ink-3);text-align:right}
.pc-like tr.pc-me td{background:var(--team-tint,var(--surface-subtle));font-weight:800}
.pc-ev{display:grid;grid-template-columns:minmax(0,4.6em) minmax(0,1fr);gap:var(--space-10);padding:var(--space-8) 0;border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-body-size)}
.pc-ev b{font-family:var(--font-display);color:var(--ink-2)}
.pc-rec{color:inherit;text-decoration:none;min-height:var(--tap-min);display:grid;grid-template-columns:minmax(0,1fr) auto;gap:var(--space-8);padding:var(--space-8) 0;border-top:var(--hairline) solid var(--line-soft)}
.pc-rec .lh-sub{display:block}
.pc-rkp{align-self:start;font-size:var(--type-meta-size);font-weight:700;background:var(--team-tint,var(--surface-sunken));color:var(--team-ink,var(--ink-2));border-radius:var(--radius-pill);padding:var(--space-2) var(--space-8);white-space:nowrap}
.pc .v2-bar>span.v2-inj{background:var(--status-out);height:var(--space-6)}
.pc-cap{margin:0}
.pc-spick{align-self:flex-start}
.pc-log{font-variant-numeric:tabular-nums}
.pc-log th,.pc-log td{white-space:nowrap;text-align:right}
.pc-log th.pc-l-day,.pc-log td.pc-l-day{position:sticky;left:0;z-index:1;background:var(--surface);text-align:left}
.pc-log td.pc-vw{opacity:0.6}
.pc-log td.pc-l-st,.pc-log th.pc-l-st{text-align:center}
.pc-wkl{font-style:normal;font-size:var(--type-small-size);font-weight:800;color:var(--ink-2);background:var(--surface-sunken);border-radius:var(--radius-pill);padding:0 var(--space-6);margin-left:var(--space-4)}
.pc-wkl.pc-now{background:var(--ink);color:var(--surface)}
.pc-cal{display:flex;flex-direction:column;gap:var(--space-4);cursor:pointer}
.pc-wy{display:flex;justify-content:space-between;align-items:center;gap:var(--space-12);padding:var(--space-8) 0;border-bottom:var(--hairline) solid var(--line-soft)}
.pc-wy>span:first-child{display:flex;flex-direction:column;min-width:0}
.pc-wy>.lh-delta,.pc-wt{flex:none;font-variant-numeric:tabular-nums}
.pc-cc{display:flex;gap:var(--hairline);height:var(--space-16);touch-action:pan-y;user-select:none;-webkit-user-select:none}
.pc-rng .pc-cc>i{opacity:.22}
.pc-rng .pc-cc>i.pc-in,.pc-rng .pc-cc>i.pc-pn,.pc-rng .pc-cc>i.pc-on{opacity:1}
.pc-cp{display:flex;flex-direction:column;gap:var(--space-8);align-items:flex-start;border-top:var(--hairline) solid var(--line);padding-top:var(--space-10)}
.pc-cp>[data-p="cb"]{width:100%;display:flex;flex-direction:column;gap:var(--space-10)}
.pc-cts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:var(--space-6)}
.pc-cow{display:flex;flex-direction:column;gap:var(--space-4)}
.pc-cow>div{display:flex;justify-content:space-between;gap:var(--space-8);font-size:var(--type-small-size)}
.pc-cow>div>b:last-child{text-align:right}
.pc-cow>div>span{color:var(--ink-2);font-variant-numeric:tabular-nums}
.lh-table.pc-cc2 td{height:auto;padding-top:var(--space-6);padding-bottom:var(--space-6)}
.pc-cc2 th{white-space:normal;text-transform:none;letter-spacing:0}
.pc-cc>i{flex:1 1 0;min-width:0;border-radius:var(--hairline);background:var(--line-soft)}
.pc-cc>i.l{background:var(--seq-2)}
.pc-cc>i.m{background:var(--seq-3)}
.pc-cc>i.h{background:var(--seq-4)}
.pc-cc>i.x{background:var(--status-out)}
.pc-cc>i.f{background:var(--surface);box-shadow:inset 0 0 0 var(--hairline) var(--line)}
.pc-wks{display:flex;flex-direction:column}
.pc-wk{padding:var(--space-12) 0;border-top:var(--hairline) solid var(--line)}
.pc-wk:first-child{border-top:0;padding-top:0}
.pc-wh{display:flex;flex-wrap:wrap;gap:var(--space-2) var(--space-8);align-items:baseline;font-size:var(--type-meta-size);color:var(--ink-2)}
.pc-wh>b{font-family:var(--font-display);font-size:var(--type-reading-size);color:var(--ink)}
.pc-wh .pc-wkl{margin-left:0}
.pc-wg{margin-left:auto}
.pc-wg b{color:var(--ink)}
.pc-wk>p{margin:var(--space-2) 0 0}
.pc-grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:var(--space-4);margin-top:var(--space-8)}
.pc-d{height:var(--tap-min);border-radius:var(--space-8);background:var(--surface-subtle);display:flex;flex-direction:column;align-items:center;justify-content:center;color:var(--ink-3);min-width:0}
.pc-d span{font-size:var(--type-small-size);font-weight:700;line-height:1.3}
.pc-d b{font-size:var(--type-meta-size);line-height:1.2;min-height:1.2em}
.pc-d.pc-g{background:var(--seq-4);color:var(--surface)}
.pc-d.pc-past{opacity:0.35}
.pc-key{display:flex;flex-direction:column;gap:var(--space-6)}
.pc-kks{display:flex;flex-wrap:wrap;gap:var(--space-4) var(--space-12);font-size:var(--type-meta-size);font-weight:600;color:var(--ink-2)}
.pc-kks span{display:inline-flex;align-items:center;gap:var(--space-6)}
.pc-kks i{width:var(--space-16);height:var(--space-16);border-radius:var(--space-4);background:var(--seq-4)}
.pc-kks i.pc-kkg{background:var(--grade-a-tint);box-shadow:inset 0 0 0 var(--hairline) var(--grade-a)}
.pc-kks i.pc-kko{background:var(--seq-2)}
.pc-kks i.pc-kkx{background:var(--surface);box-shadow:inset 0 0 0 var(--hairline) var(--status-out)}
.pc-kks i.pc-kkb{background:linear-gradient(var(--surface-sunken) 65%,color-mix(in srgb,var(--status-q) 62%,var(--surface)) 65%)}
.pc-d.pc-b2b{box-shadow:inset 0 calc(var(--space-4) * -1) 0 color-mix(in srgb,var(--status-q) 62%,var(--surface))}
.pc-ut{display:flex;gap:var(--space-14);align-items:center;font-size:var(--type-row-size);line-height:1.35}
.pc-ut>b{font-family:var(--font-display);font-size:var(--type-display-xl-size);line-height:1;flex:none}
.pc-ut .lh-sub,.pc-ur .lh-sub{display:block}
.pc-ur{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,5.6em) 3em;gap:var(--space-10);align-items:center;padding:var(--space-8) 0;border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-row-size)}
.pc-ur>.lh-delta{text-align:right;font-variant-numeric:tabular-nums;font-size:var(--type-row-size)}
.pc-ub{position:relative;height:var(--space-12);background:linear-gradient(90deg,transparent calc(50% - var(--hairline)),var(--ink-3) calc(50% - var(--hairline)) 50%,transparent 50%)}
.pc-ub i{position:absolute;top:0;bottom:0;border-radius:var(--space-2);left:50%;background:var(--up)}
.pc-ub i.down{left:auto;right:50%;background:var(--down)}
[data-p="worth"]{display:flex;flex-direction:column;gap:var(--space-6)}
.pc-wo{display:grid;grid-template-columns:minmax(0,6.6em) minmax(0,1fr) 3.4em 3.8em;gap:var(--space-8);align-items:center;min-height:var(--space-32);font-size:var(--type-row-size)}
.pc-wo>a{justify-self:start;text-decoration:none}
.pc-wo>b{text-align:right;font-variant-numeric:tabular-nums}
.pc-wo em{font-style:normal;font-size:var(--type-meta-size);color:var(--ink-3)}
.pc-wl{height:var(--space-12);background:var(--surface-sunken);border-radius:var(--radius-3);overflow:hidden}
.pc-wl i{display:block;height:100%;background:var(--team,var(--ink-3))}
.pc-gb{position:relative;height:calc(var(--tap-min) * 3.4);display:flex;align-items:flex-end;gap:var(--hairline);padding-right:var(--tap-min);touch-action:pan-y;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none;-webkit-tap-highlight-color:transparent;cursor:pointer;border-bottom:var(--hairline) solid var(--line)}
.pc-gb>i{flex:1 1 0;min-width:0;background:var(--team,var(--ink-2));border-radius:var(--space-2) var(--space-2) 0 0;position:relative}
.pc-gb>i.x{background:var(--status-out);height:var(--space-6)}
.pc-gb>i.dim{opacity:.22}
.pc-gb>i.on{background:var(--ink-strong)}
.pc-gb>i.x.on{background:var(--status-out)}
.pc-gb>u{position:absolute;left:0;right:calc(var(--tap-min) - var(--space-4));border-top:var(--space-2) dashed var(--ink)}
.pc-gb>b{position:absolute;right:0;transform:translateY(50%);font-size:var(--type-body-size);line-height:1.05;text-align:right;font-variant-numeric:tabular-nums}
.pc-gb>b em{display:block;font-style:normal;font-size:var(--type-label-size);font-weight:700;line-height:1.35;color:var(--ink-3)}
.pc-gb.pc-al{padding-right:0;gap:var(--space-4);cursor:default;touch-action:auto}
.pc-al>i>span{position:absolute;bottom:100%;left:calc(var(--space-4) * -1);right:calc(var(--space-4) * -1);text-align:center;font-style:normal;font-size:var(--type-small-size);font-weight:700;line-height:1.5}
.pc-gx{display:flex;justify-content:space-between;font-size:var(--type-meta-size);color:var(--ink-3);padding-right:var(--tap-min)}
.pc-gx.pc-al{padding-right:0;gap:var(--space-4)}
.pc-gx.pc-al span{flex:1 1 0;text-align:center}
.pc-gr{display:flex;justify-content:space-between;align-items:center;gap:var(--space-8);min-height:var(--tap-min);font-size:var(--type-row-size);color:var(--ink-2)}
.pc-gr b{color:var(--ink)}
.pc-gr .v2-fchip{flex:none}
.pc-log td{cursor:pointer}
.pc-log td:first-child:not(:has(button)){cursor:default}
.pc-rb{all:unset;cursor:pointer;display:inline-flex;align-items:center;min-height:var(--tap-min)}
.pc-rb:focus-visible{outline:var(--space-2) solid var(--accent)}
.pc-log tr.pc-lon td{background:var(--team-tint,var(--surface-sunken))}
.pc-log th.pc-l-day{background:var(--surface-subtle)}
.pc-log td.pc-lm{text-align:left;color:var(--status-out)}
.pc-log .lh-sub{font-weight:400}
.pc-ag{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:var(--space-6)}
.pc-ag>div{background:var(--surface-subtle);border-radius:var(--radius-9);padding:var(--space-8) var(--space-4);text-align:center}
.pc-ag em{display:block;font-style:normal;font-size:var(--type-small-size);font-weight:700;color:var(--ink-3)}
.pc-ag b{font-family:var(--font-display);font-size:var(--type-display-row-size);font-variant-numeric:tabular-nums}
.pc-cal{gap:var(--space-10);cursor:default}
.pc-cr{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:var(--space-2) var(--space-8);align-items:baseline;font-variant-numeric:tabular-nums}
.pc-cs{all:unset;position:relative;cursor:pointer;font-size:var(--type-meta-size);color:var(--ink-2);min-height:var(--space-24);display:inline-block;line-height:var(--space-24)}
.pc-cs:focus-visible{outline:var(--space-2) solid var(--accent)}
.pc-cs>b,.pc-cn>b{font-weight:800;color:var(--ink)}
.pc-rk2{font-size:var(--type-meta-size);color:var(--ink-3);text-align:right}
.pc-cn{grid-column:1/-1;font-size:var(--type-body-size);color:var(--ink-2)}
.pc-cr>.pc-cc,.pc-cr>.pc-ob{grid-column:1/-1}
.pc-cc{cursor:pointer;-webkit-tap-highlight-color:transparent;-webkit-touch-callout:none}
.pc-ob{position:relative;height:var(--space-4)}
.pc-ob i{position:absolute;top:0;bottom:0;background:var(--team);border-radius:var(--space-2)}
.pc-cc>i.pc-on{outline:var(--space-2) solid var(--ink-strong);position:relative;z-index:1}
.pc-ck{display:flex;flex-wrap:wrap;gap:var(--space-6)}
.pc-ck>.lh-chip{border:0;font-family:inherit;font-size:var(--type-body-size);min-height:var(--tap-min);cursor:pointer}
.pc-ck>.lh-chip[aria-pressed="true"]{outline:var(--space-2) solid var(--ink)}
.pc-rb2{margin-top:var(--space-10)}
.pc-more>summary{min-height:var(--tap-min);display:flex;align-items:center;cursor:pointer;font-size:var(--type-body-size);font-weight:800;color:var(--accent);list-style:none}
.pc-more>summary::-webkit-details-marker{display:none}
.pc-more[open]>summary{display:none}
.pc-type>button{margin:0;padding:0;gap:var(--space-6);color:var(--ink-on-dark);font-family:inherit}
.pc-tpop{width:calc(var(--tip-max) + var(--space-32) * 2 + var(--space-16));padding:var(--space-14) var(--space-16)}
.pc-tpop>b{font-size:var(--type-heading-size);margin-bottom:var(--space-4)}
.pc-tpop>span{display:block;font-size:var(--type-row-size);line-height:1.45}
.pc-tpop>.pc-tn{display:flex;justify-content:space-between;align-items:baseline;gap:var(--space-12);padding:var(--space-6) 0;font-size:var(--type-body-size);border-top:var(--hairline) solid var(--dark-line)}
.pc-tpop>span+.pc-tn{margin-top:var(--space-8)}
.pc-tpop>.pc-tn+.pc-tn,.pc-tpop>.pc-tn+.pc-tt{margin-top:0}
.pc-tpop>.pc-tt{border-top:var(--hairline) solid var(--dark-line);margin-top:var(--space-8);padding-top:var(--space-8);font-size:var(--type-body-size)}
.pc-tn>span:last-child{text-align:right}
.pc-tpop strong{font-weight:800}
.pc-tpop>small{display:block;margin-top:var(--space-8);font-size:var(--type-small-size);color:var(--ink-on-dark-2)}
@media (min-width:{{bp-wide}}){
 .pc-tabs{top:calc(var(--tap-min) + var(--space-8) + var(--hairline))}
}
"""


def card_css(managers) -> str:
    """CARD_CSS, the card's script in a comment at its end (CARD_JS), plus the viewer's fit colours: manager i's letters are the
    day's classes f<i>s (a start: green), f<i>o (only by benching someone:
    the slate scale's middle; yellow means a light day only, rule A.11); the "I'm..." pick (#hub[data-viewer]) chooses whose."""
    rules = []
    for i, m in enumerate(managers):
        v = f'#hub[data-viewer="{m}"]'
        rules.append(f"{v} .pc-d.f{i}s{{background:var(--grade-a-tint);color:var(--grade-a)}}"
                     f"{v} .pc-d.f{i}o{{background:var(--seq-2);color:var(--ink-strong)}}"
                     f"{v} .pc-d:is(.f{i}x,.f{i}i){{background:var(--surface);color:var(--status-out);"
                     "border:var(--hairline) solid var(--status-out)}")
    return CARD_CSS + "".join(rules) + "\n/*js" + CARD_JS + "*/"
