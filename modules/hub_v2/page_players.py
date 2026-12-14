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
.v2-fchips{display:flex;flex-wrap:wrap;gap:var(--space-8)}
.v2-fchip{position:relative;display:inline-flex;align-items:center;gap:var(--space-4);min-height:var(--tap-min);padding:0 var(--space-12);border-radius:var(--radius-pill);border:var(--hairline) solid var(--line);background:var(--surface);font-size:var(--type-meta-size);font-weight:700;color:var(--ink-2);cursor:pointer}
button.v2-fchip[aria-pressed="true"]{background:var(--dark);border-color:var(--dark);color:var(--ink-on-dark)}
.v2-fchip select{all:unset;cursor:pointer;font-weight:800;color:var(--ink)}
button.lh-back{background:none;border:0;padding:0;cursor:pointer;font-family:inherit}
.v2-pt .v2-sticky{position:sticky;left:0;background:var(--surface);z-index:1;max-width:48vw}
.v2-pt th.v2-sticky{background:var(--surface-subtle)}
.v2-pt .lh-sub{display:flex;align-items:center;gap:var(--space-6);flex-wrap:wrap}
.v2-mini{font-size:var(--type-small-size);padding:var(--space-2) var(--space-8);min-height:0}
.v2-ovrcell{white-space:nowrap}
.v2-riser{display:flex;justify-content:space-between;align-items:center;gap:var(--space-10);min-height:var(--row-min);padding-top:var(--space-6)}
.v2-riser .lh-num{display:flex;align-items:baseline;gap:var(--space-6)}
.v2-ovr-dsp{font-family:var(--font-display);font-size:var(--type-display-row-size);font-weight:700}
.v2-empty{padding:var(--space-12) var(--space-14)}
.v2-btn{min-height:var(--tap-min);display:inline-flex;align-items:center;text-decoration:none}
.v2-tbr{display:flex;align-items:center;gap:var(--space-8)}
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
.v2-ring-sm{width:var(--ring-compare);height:var(--ring-compare)}
.v2-ring-sm .lh-ring__value{font-size:var(--type-title-size)}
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
# PC2 (12-09), the two listeners after plOpen in JS: the card's season picker (data-pcs)
# shows its season's chart; a week's row (data-wkg) opens its day grid, one at a time
# in the card, a second tap closing it; a calendar game (data-l) says what it was in
# the calendar's readout. (Comments here, not in the script: they'd ride in the first load.)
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
document.addEventListener('change',function(e){var t=e.target;if(!t.matches||!t.matches('[data-pcs]')){return;}
  var k=t.getAttribute('data-pcs'),ps=document.querySelectorAll('[data-pcs-of^="'+k+'|"]');
  for(var i=0;i<ps.length;i++){ps[i].hidden=ps[i].getAttribute('data-pcs-of')!==k+'|'+t.value;}});
document.addEventListener('click',function(e){if(!e.target.closest){return;}var w=e.target.closest('[data-wkg]');
  if(w){var on=w.getAttribute('aria-expanded')!=='true',bs=w.closest('.pc-wks').querySelectorAll('[data-wkg]');
    for(var i=0;i<bs.length;i++){var me=bs[i]===w&&on;bs[i].setAttribute('aria-expanded',String(me));
      document.getElementById(bs[i].getAttribute('data-wkg')).hidden=!me;}return;}
  var c=e.target.closest('.pc-cal i[data-l]');
  if(c){var a=c.closest('.pc-cal'),o=a.querySelector('.pc-on');if(o){o.classList.remove('pc-on');}c.classList.add('pc-on');
    document.querySelector('[data-readout="'+a.getAttribute('data-cal')+'"]').textContent=c.getAttribute('data-l');}});
document.addEventListener('click',function(e){
  var t=e.target.closest?e.target.closest('[data-pgrp]'):null;
  if(t){plGroup(t.getAttribute('data-pgrp'));return;}
  t=e.target.closest?e.target.closest('[data-boxv]'):null;
  if(t){var box=t.closest('[data-pgroup]'),v=t.getAttribute('data-boxv');
    var bb=box.querySelectorAll('[data-boxv]');for(var i=0;i<bb.length;i++){bb[i].setAttribute('aria-pressed',String(bb[i]===t));}
    var ps=box.querySelectorAll('[data-boxpane]');for(var j=0;j<ps.length;j++){ps[j].hidden=ps[j].getAttribute('data-boxpane')!==v;}}
});
"""


def _info(ids, key: str, meta: str = "") -> str:
    title, body = tip(key)
    pid = ids.next("tip")
    return (f'<span class="lh-info">' + (f'<span class="lh-meta">{clean(meta)}</span>' if meta else "")
            + f'<button type="button" aria-expanded="false" aria-controls="{pid}" aria-label="What {clean(title)} means">'
            f'{INFO}</button><span class="lh-info__pop" id="{pid}" role="note" hidden><b>{clean(title)}</b>'
            f'{clean(body)}</span></span>')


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
    o.append('<section class="lh-card lh-card--flush" data-section="players" id="pl-simple"><div class="lh-sechead v2-pad">'
             f'<h2 class="lh-eyebrow">Players</h2>{_info(ids, "players", pv["count"])}</div>')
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
    o = [f'<div class="v2-scroll"><table class="lh-table v2-pt" data-ptable="{clean(tid)}" data-pcol="" data-pdir="d" '
         f"data-porders='{clean(g['orders_json'])}'><thead><tr>"
         f'<th class="v2-sticky" data-k="name"><button type="button" class="v2-tap"{colh("players", "name")}>Player'
         '<span class="v2-arrow"></span></button></th>']
    for c in g["cols"]:
        vu = ' class="v2-vu"' if c.get("vu") else ""             # 5e: shown once a team is picked
        o.append(f'<th data-k="{clean(c["k"])}"{vu}><button type="button" class="v2-tap" data-psort="{clean(c["k"])}"'
                 f'{colh("players", c["k"])}>{clean(c["label"])}<span class="v2-arrow"></span></button></th>')
    o.append("</tr></thead><tbody>")
    for tr in g["rows"]:
        r = tr["r"]
        sub = _chip(r["chip"]) + f'<span>{clean(r["meta"])}</span>' + "".join(_status(c) for c in r["chips"])
        o.append(f'<tr {_row_attrs(r)}><td class="v2-sticky">{_name(r)}<span class="lh-sub">{sub}</span></td>')
        for c in tr[cells_key]:
            if "vu" in c:                                        # 5e: each manager's string, the viewer's shown
                o.append('<td class="v2-vu">' + (clean(c["t"]) if c["vu"] is None else "".join(
                    f'<span class="v2-vu-v" data-m="{clean(m)}">{clean(t)}</span>' for m, t in c["vu"].items()))
                    + "</td>")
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
    a per-game / totals toggle; every group's note says why a dash is a dash."""
    o = [f'<div class="lh-sechead v2-pad"><h2 class="lh-eyebrow">Players &middot; {clean(g["label"])}</h2>'
         '<span class="lh-meta">tap a column for its definition and to sort</span></div>']
    if g["key"] == "box":
        o.append('<div class="v2-fchips v2-pad" role="tablist" aria-label="Box score">'
                 '<button type="button" class="v2-fchip" data-boxv="pg" aria-pressed="true">Per game</button>'
                 '<button type="button" class="v2-fchip" data-boxv="tot" aria-pressed="false">Totals</button></div>'
                 f'<div data-boxpane="pg">{_gtable(g, "cells", "box")}</div>'
                 f'<div data-boxpane="tot" hidden>{_gtable(g, "tot", "boxtot")}</div>')
    else:
        o.append(_gtable(g, "cells", g["key"]))
    notes = " ".join(f'<b>{clean(w["label"])}</b>: a dash when: {clean(w["t"])}.' for w in g["why"])
    rng = det.get("ranges") or {}
    if g["key"] in ("schedule", "all") and rng:
        notes += " " + " ".join(f"{clean(k)}: {clean(v)}." for k, v in
                                (("Next 3 wks", rng.get("nx3")), ("Semis", rng.get("semis")),
                                 ("Finals", rng.get("finals")), ("Cup", rng.get("cup"))) if v)
    hid = " ".join(f'Not shown: {clean(h["what"])}, because {clean(h["why"])}.' for h in det["hidden"])
    o.append(f'<div class="lh-table-note">{notes} {hid}</div>')
    return "".join(o)


def card_screen(vm: dict) -> str:
    return ('<section class="v2-screen" data-route="player" data-detail="1" hidden>'
            f'<div class="v2-topbar"><button type="button" class="lh-back" data-back="#/players">{BACK}Back</button>'
            # PC1: Compare moved up to the top bar (the page sets its link when the card opens)
            f'<span class="v2-tbr"><span class="lh-meta"><span class="v2-age">{clean(vm["age"])}</span></span>'
            '<a class="lh-btn v2-btn" id="card-cmp" href="#/players" hidden>Compare</a></span></div>'
            '<div id="card-body"><p class="v2-card-load">Opening the card&hellip;</p></div></section>')


def compare_screens(vm: dict) -> str:
    """The two Compare screens. Inline in the preview: the pick list and Compare's data (#v2-cmp).
    HUB-C5: published, both ride in Compare's lazy parts (publish.compare_files; vm players
    "cmp_parts"): the pick list holds a placeholder (data-cmppick, its data-parts) and the compare
    screen's rows say "Opening..." until the page's cmpReady has them in."""
    pv = vm["players"]
    refs = pv.get("cmp_parts")
    o = ['<section class="v2-screen" data-route="compare-pick" data-detail="1" hidden>'
         f'<div class="v2-topbar"><button type="button" class="lh-back" data-back="#/players">{BACK}Back</button>'
         '<span class="lh-meta">Compare</span></div><div class="v2-stack">'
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
             f'<div class="v2-topbar"><button type="button" class="lh-back" data-back="#/players">{BACK}Back</button>'
             '<span class="lh-meta">Compare</span></div><div class="v2-stack"><section class="lh-hero">'
             '<div class="v2-cmp-hero" id="cmp-hero"></div></section><section class="lh-card" id="cmp-rows">'
             + ('<p class="v2-part-load">Opening&hellip;</p>' if refs is not None else "") + '</section>'
             '<div class="lh-table-note">Bold: the better value in each row.</div></div></section>')   # HC1 P7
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
        f'<span class="lh-sub">{clean(r["chip"]["team"])} &middot; {clean(r["meta"])}</span></span>'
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
    return (f'<div class="lh-kpi">{head}<span class="lh-kpi__value">{clean(k["value"])}</span>'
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
    chip = {"text": h["chip"]["team"] if h["chip"]["slot"] else "Free agent",
            "cls": tcls, "team": h["chip"]["team"], "m": h["m"]}
    status = "".join(_status(c) for c in h["chips"]) or '<span class="lh-status lh-status--ok">Healthy</span>'
    if chip["cls"] and chip["m"]:
        tchip = (f'<a class="pc-tchip v2-tap" href="#/teams/{clean(chip["m"])}" aria-label="{clean(chip["team"])}">'
                 f'{clean(chip["text"])}</a>')
    else:
        tchip = f'<span class="pc-tchip">{clean(chip["text"])}</span>'
    o = [f'<section class="pc-hero" data-band="{clean(h["slot"] or "fa")}"><div class="pc-who">'
         f'<h1 class="pc-name">{clean(h["name"])}</h1><p class="pc-bio">{clean(h["bio"])}</p>'
         f'<div class="pc-chips">{status}{tchip}</div>'
         + "".join(f'<p class="pc-note">{clean(n)}</p>' for n in h["notes"]) + "</div>"]
    if h.get("arch"):
        a = h["arch"]
        o.append('<div class="pc-arch"><span class="v2-chiprow"><span class="v2-arch-h">'
                 f'{clean(a["label"])}</span>' + ('<span class="v2-preview">Preview</span>' if a["preview"] else "")
                 + f'{_info(ids, "archetype")}</span>'
                 + (f'<span class="pc-archk">{clean(a["kw"])}</span>' if a["kw"] else "") + _mtag_html(h, ids)
                 + "</div>")
    elif h.get("mtag"):                          # HUB-B: the minutes chip with no archetype
        o.append('<div class="pc-arch">' + _mtag_html(h, ids) + "</div>")
    o.append(f'<div class="pc-photo v2-hs" data-photo-slot="1" data-photo-kind="{clean(h.get("photo") or "none")}" '
             f'role="img" aria-label="{clean(h["name"])}"><span class="v2-ini" aria-hidden="true">'
             f'{clean(h["ini"])}</span></div></section>')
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


def _tile(label: str, value: str, d: str, ddir: str, ids, tipkey: str, main: bool = False, extra: str = "",
          sub: str = "") -> str:
    cls = {"up": "lh-delta lh-delta--up", "down": "lh-delta lh-delta--down"}.get(ddir, "lh-delta pc-flat")
    return (f'<div class="pc-tile{" pc-main" if main else ""}"><span class="v2-kpi-head">'
            f'<span class="lh-label">{clean(label)}</span>{_info(ids, tipkey)}</span>'
            f'<span class="pc-tv">{clean(value)}</span>'
            + (f'<span class="{cls}">{clean(d)}</span>' if d else "")
            + (f'<span class="lh-sub">{clean(sub)}</span>' if sub else "") + extra + "</div>")


def _tiles_html(cv: dict, ids) -> str:
    """PC1: OVR (the main tile), POT and DUR under the band: each number, its
    weekly change and its InfoTip; the provisional mark and the OVR note in
    OVR's tile, as before."""
    h = cv["hero"]
    prov = (f'<span class="v2-kpi-head"><span class="v2-prov">Prov.</span>{_info(ids, "prov")}</span>'
            if h.get("prov") else "")
    if h["ring"]:
        ovr = _tile("OVR", h["ovr"], h["ovr_d"], h["ovr_dir"], ids, "ovr", True, prov)
    else:
        ovr = _tile("OVR", "\u2014", "", "", ids, "ovr", True, "", h["ovr_note"])
    return ('<div class="pc-tiles">' + ovr + _tile("POT", h["pot"], h["pot_d"], h["pot_dir"], ids, "pot")
            + _tile("DUR", h["dur"], h["dur_d"], h["dur_dir"], ids, "dur") + "</div>")


TABS = (("season", "Season"), ("sched", "Schedule"), ("career", "Career"), ("keeper", "Keeper"),
        ("history", "History"))


def _season_html(s: dict, ids, tcls: str) -> str:
    o = ['<div class="v2-pane" data-pane-of="season"><section class="lh-card v2-gap8"><div class="lh-kpis">'
         + _kpi(s["kpis"][0], ids, "fppg") + _kpi(s["kpis"][1], ids) + _kpi(s["kpis"][2], ids)
         + _kpi(s["kpis"][3], ids) + "</div>"
         + (f'<span class="lh-sub">{clean(s["league"])}</span>' if s["league"] else "")
         + (f'<span class="v2-kpi-head"><span class="lh-sub">{clean(s["minutes"])}</span>{_info(ids, "min")}</span>'
            if s.get("minutes") else "") + "</section>"]
    o.append(f'<section class="lh-card v2-gap8"><div class="lh-sechead"><h2 class="lh-eyebrow">Attributes</h2>'
             f'{_info(ids, "grades", "vs rostered players")}</div>')
    if s["grades"]:
        gid = ids.next("g")
        o.append('<div class="lh-grades v2-g9">' + "".join(_grade(t, gid) for t in s["grades"]) + "</div>"
                 f'<div class="lh-readout" aria-live="polite" data-readout="{gid}">Tap a grade for what it measures.</div>')
    else:
        o.append('<p class="v2-p">No grades yet (see OVR).</p>')                      # HC1 P4
    o.append("</section>")
    o.append(_charts_html(s, ids, tcls))
    o.append(_log_html(s["log"], ids))
    o.append("</div>")
    return "".join(o)


def _bars_html(b: dict, ids, tcls: str) -> str:
    """One BarChart (the engine's scaled bars); a missed game is a short mark."""
    if b.get("line"):                              # 4c2: the old card's line (the fallback's, past 40 games)
        return (_line(b["line"], ids.next("ch")) + '<div class="v2-axis">'
                + "".join(f"<span>{clean(t)}</span>" for t in b["axis"]) + "</div>")
    if not b["bars"]:
        return f'<p class="v2-p">{clean(b["aria"])}</p>'
    cid = ids.next("bars")
    o = [f'<div class="lh-bars v2-bars{" " + tcls if tcls else ""}" role="group" aria-label="{clean(b["aria"])}" '
         f'data-bars="{cid}">']
    for x in b["bars"]:
        miss = x.get("miss") or x.get("inj")
        inner = '<span class="v2-inj"></span>' if miss else f'<span style="height:{clean(x["h"])}"></span>'
        o.append(f'<button type="button" class="v2-bar" aria-pressed="false" aria-label="{clean(x["label"])}" '
                 f'data-label="{clean(x["label"])}">{inner}</button>')
    if b["avg"]:
        o.append(f'<span class="lh-bars__avg" style="--y:{clean(b["avg"]["y"])}"></span>'
                 f'<span class="lh-bars__avglabel" style="--y:{clean(b["avg"]["y"])}">{clean(b["avg"]["t"])}</span>')
    o.append("</div>")
    o.append('<div class="v2-axis">' + "".join(f"<span>{clean(t)}</span>" for t in b["axis"]) + "</div>")
    if b.get("caption"):
        o.append(f'<p class="lh-sub pc-cap">{clean(b["caption"])}</p>')
    o.append(f'<div class="lh-readout" aria-live="polite" data-readout="{cid}">Tap a bar for the game.</div>')
    return "".join(o)


def _charts_html(s: dict, ids, tcls: str) -> str:
    """PC2 s.4: "Fantasy points by game", a season picker over one chart per
    season (this season first shown); with no season on file, this season's
    bars as before."""
    o = ['<section class="lh-card v2-gap8"><div class="lh-sechead"><h2 class="lh-eyebrow">Fantasy points by game'
         '</h2>']
    charts = s.get("charts") or []
    if not charts:
        o.append(f'<span class="lh-meta">this season</span></div>{_bars_html(s["bars"], ids, tcls)}</section>')
        return "".join(o)
    pid = ids.next("pcs")
    o.append(_info(ids, "card_pts"))
    o.append("</div>")
    if len(charts) > 1:
        o.append(f'<label class="v2-fchip v2-spick pc-spick">Season<select data-pcs="{pid}" aria-label="Season">'
                 + "".join(f'<option value="{clean(c["s"])}"{" selected" if c["s"] == s["chart_default"] else ""}>'
                           f'{clean(c["s"])}</option>' for c in reversed(charts)) + "</select></label>")
    for c in charts:
        hid = "" if c["s"] == s["chart_default"] else " hidden"
        o.append(f'<div data-pcs-of="{pid}|{clean(c["s"])}"{hid}>{_bars_html(c, ids, tcls)}</div>')
    o.append("</section>")
    return "".join(o)


LOG_COLS = (("day", "Date"), ("opp", "Opp"), ("fp", "FP"), ("vs", "vs proj"), ("min", "MIN"), ("pts", "PTS"),
            ("reb", "REB"), ("ast", "AST"), ("stl", "STL"), ("blk", "BLK"), ("to", "TO"), ("tpm", "3PM"),
            ("fg", "FG"), ("ft", "FT"), ("st", "Start"))


def _log_html(lg: dict, ids) -> str:
    """PC2 s.2: the game log, newest first, 10 a page (hub_v2/pager), the date
    column sticky; a missed game one row with its reason."""
    from . import pager
    o = ['<section class="lh-card lh-card--flush"><div class="lh-sechead v2-pad"><h2 class="lh-eyebrow">Game log</h2>'
         + _info(ids, "card_log") + "</div>"]
    if not lg["rows"]:
        o.append(f'<p class="v2-p v2-empty v2-pad">{clean(lg["note"])}</p></section>')
        return "".join(o)
    o.append('<div data-pgbox><div class="v2-scroll"><table class="lh-table pc-log" data-pg="10"><thead><tr>'
             + "".join(f'<th class="pc-l-{k}">{clean(lab)}</th>' for k, lab in LOG_COLS) + "</tr></thead><tbody>")
    for i, r in enumerate(lg["rows"]):
        off = pager.off(i)
        st = f'<td class="pc-l-st">{clean(r["start"])}</td>'
        if r["miss"]:
            o.append(f'<tr data-i="{i}"{off} class="pc-miss"><td class="pc-l-day">{clean(r["day"])}</td>'
                     f'<td>{clean(r["opp"])}</td><td colspan="12" class="pc-why">{clean(r["miss"])}</td>{st}</tr>')
            continue
        vcls = {"up": " lh-delta--up", "down": " lh-delta--down"}.get(r["vdir"], "")
        vw = " pc-vw" if r["vw"] else ""
        o.append(f'<tr data-i="{i}"{off}><td class="pc-l-day">{clean(r["day"])}</td><td>{clean(r["opp"])}</td>'
                 f'<td><b>{clean(r["fp"])}</b></td><td class="lh-delta{vcls}{vw}">{clean(r["vs"])}</td>'
                 f'<td>{clean(r["min"])}</td>' + "".join(f"<td>{clean(c)}</td>" for c in r["cats"])
                 + f'<td>{clean(r["fg"])}</td><td>{clean(r["ft"])}</td>{st}</tr>')
    o.append("</tbody></table></div>" + pager.nav_html(len(lg["rows"])) + "</div></section>")
    return "".join(o)


def _vu(texts: dict) -> str:
    """One string per manager, the viewer's shown (5e's .v2-vu-v)."""
    return "".join(f'<span class="v2-vu-v" data-m="{clean(m)}">{clean(t)}</span>' for m, t in texts.items() if t)


def _sched_html(sc: dict, ids) -> str:
    """PC2 s.6: every remaining fantasy week, one row each (Week, Dates,
    Games, B2B, Opponents); a tap on a row opens that week's day grid (PC1's
    grid, one week: each game day carries every manager's fit class where the
    three-week fit reaches; the page colours the viewer's: card_css), a
    second tap closes it, one open at a time."""
    o = ['<div class="v2-pane" data-pane-of="sched" hidden><section class="lh-card v2-gap8"><div class="lh-sechead">'
         f'<h2 class="lh-eyebrow">Schedule</h2>{_info(ids, "card_sched", "every week left")}</div>']
    al = sc.get("all") or {"error": "The schedule couldn't update on this run.", "rows": []}
    if al["error"]:
        o.append(f'<p class="v2-p">{clean(al["error"])}</p></section></div>')
        return "".join(o)
    if sc["error"]:
        o.append(f'<p class="v2-p">{clean(sc["error"])}</p>')
    else:
        o.append(f'<p class="lh-sub pc-vonly">How he&rsquo;d fit <b>{_vu(sc["fit_for"])}</b> (you).</p>'
                 '<p class="lh-sub pc-noview">Pick &ldquo;I&rsquo;m&hellip;&rdquo; to see how he&rsquo;d fit your team.</p>'
                 '<p class="pc-leg pc-vonly"><span><i class="pc-k pc-ks"></i>Starts for you (an open seat)</span>'
                 '<span><i class="pc-k pc-ko"></i>Only if you bench someone</span>'
                 '<span><i class="pc-k"></i>No game</span><span><i class="pc-k pc-kb"></i>back-to-back</span></p>'
                 '<p class="pc-leg pc-noview"><span><i class="pc-k pc-kb"></i>back-to-back</span></p>')
    wid = ids.next("wk")
    o.append('<div class="pc-wks" role="list"><div class="pc-wkr pc-wkhd" aria-hidden="true"><span>Week</span>'
             '<span>Dates</span><span>G</span><span>B2B</span><span>Opponents</span></div>')
    for i, w in enumerate(al["rows"]):
        gid = f"{wid}-{i}"
        lab = (f'<em class="pc-wkl">{clean(w["label"])}</em>' if w["label"] else "") \
            + ('<em class="pc-wkl pc-now">now</em>' if w["now"] else "")
        o.append(f'<div role="listitem"><button type="button" class="pc-wkr v2-tap" aria-expanded="false" '
                 f'aria-controls="{gid}" data-wkg="{gid}"><span><b>{clean(w["w"])}</b>{lab}</span>'
                 f'<span>{clean(w["dates"])}</span><span>{clean(w["games"])}</span><span>{clean(w["b2b"])}</span>'
                 f'<span class="pc-opps">{clean(w["opps"])}</span></button><div class="pc-wkg" id="{gid}" hidden>')
        if any((w.get("plus") or {}).values()):
            o.append(f'<p class="lh-sub pc-vonly">{_vu(w["plus"])}</p>')
        o.append('<div class="pc-grid">')
        for c in w["cells"]:
            cls = "pc-d" + (" pc-g " + c["cls"] if c["opp"] else "") + (" pc-past" if c["past"] else "") \
                + (" pc-b2b" if c["b2b"] else "")
            o.append(f'<div class="{cls.strip()}"><span>{clean(c["day"])}</span>'
                     + (f'<b>{clean(c["opp"])}</b>' if c["opp"] else "") + "</div>")
        o.append("</div></div></div>")
    o.append("</div></section></div>")
    return "".join(o)


def _career_html(c: dict, ids) -> str:
    """PC2 s.5: the career calendar (one row a season, one cell a team game:
    its fantasy points' band, missed in red, this season's games to come in
    grey; a tap shows the game) and the season table."""
    o = ['<div class="v2-pane" data-pane-of="career" hidden><section class="lh-card v2-gap8"><div class="lh-sechead">'
         '<h2 class="lh-eyebrow">Career calendar</h2>' + _info(ids, "card_cal") + "</div>"]
    if c.get("cal") is None:
        o.append(f'<p class="v2-p">{clean(c["note"])}</p></section></div>')
        return "".join(o)
    cid = ids.next("cal")
    o.append(f'<div class="pc-cal" data-cal="{cid}">')
    for r in c["cal"]["rows"]:
        o.append(f'<div class="pc-cr"><span class="pc-cs">{clean(r["s"])}</span><span class="pc-cc" role="img" '
                 f'aria-label="{clean(r["aria"])}">'
                 + "".join(f'<i class="{x["c"]}" data-l="{clean(x["label"])}"></i>' for x in r["cells"])
                 + "</span></div>")
    o.append("</div>")
    o.append('<p class="pc-leg">' + "".join(f'<span><i class="pc-k pc-ck {k}"></i>{clean(t)}</span>'
                                             for k, t in c["cal"]["key"]) + "</p>")
    o.append(f'<div class="lh-readout" aria-live="polite" data-readout="{cid}">Tap a game for its points.</div>'
             "</section>")
    o.append('<section class="lh-card lh-card--flush"><div class="lh-sechead v2-pad"><h2 class="lh-eyebrow">By season'
             '</h2>' + _info(ids, "card_seasons") + '</div><div class="v2-scroll"><table class="lh-table pc-seas">'
             "<thead><tr><th>Season</th><th>Team</th><th>GP</th><th>MIN</th><th>FPPG</th><th>NBA rank</th>"
             "<th>In this league</th></tr></thead><tbody>")
    for r in c["table"]:
        o.append(f'<tr><td>{clean(r["s"])}</td><td>{clean(r["team"])}</td><td>{clean(r["gp"])}</td>'
                 f'<td>{clean(r["min"])}</td><td>{clean(r["fppg"])}</td><td>{clean(r["rank"])}</td>'
                 f'<td class="pc-lg">{clean(r["league"])}</td></tr>')
    o.append("</tbody></table></div></section></div>")
    return "".join(o)


def _keeper_html(k: dict, ids) -> str:
    """PC1 s.1c: the keep chance as a ring with its line and rank, then the
    team's keeper race and keepers like him (no age curve)."""
    o = ['<div class="v2-pane" data-pane-of="keeper" hidden><section class="lh-card v2-gap8"><div class="lh-sechead">'
         f'<h2 class="lh-eyebrow">Keeper outlook</h2>{_info(ids, "keep")}</div><div class="pc-keep">']
    if k["ring"]:
        o.append('<svg class="pc-ring" width="84" height="84" viewBox="0 0 84 84" role="img" '
                 f'aria-label="Keep chance {clean(k["keep"])}"><circle class="lh-ring__track" cx="42" cy="42" r="35" '
                 'fill="none" stroke-width="9"/><circle class="pc-ring-arc" cx="42" cy="42" r="35" fill="none" '
                 f'stroke-width="9" stroke-linecap="round" stroke-dasharray="{clean(k["ring"])}" '
                 f'transform="rotate(-90 42 42)"/><text x="42" y="49" text-anchor="middle">{clean(k["keep"])}</text></svg>')
    o.append(f'<div class="pc-kline"><span>{clean(k["keep_ctx"])}</span>')
    if k["rank"] != "\u2014":
        o.append(f'<span class="lh-sub">{clean(k["rank"])} &middot; POT {clean(k["pot"])}'
                 + (f' <span class="lh-delta lh-delta--{clean(k["pot_dir"])}">{clean(k["pot_d"])}</span>'
                    if k["pot_d"] else "") + "</span>")
    o.append("</div></div></section>")
    r = k.get("race")
    if r:
        o.append(f'<section class="lh-card v2-gap8"><div class="lh-sechead"><h2 class="lh-eyebrow">{clean(r["title"])}'
                 f'</h2>{_info(ids, "keep_race", r["spots"])}</div><div class="pc-race">')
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
        o.append('<section class="lh-card lh-card--flush"><div class="lh-sechead v2-pad"><h2 class="lh-eyebrow">'
                 f'Keepers like him</h2>{_info(ids, "keep_like", lk["band"])}</div><div class="v2-scroll">'
                 '<table class="lh-table pc-like"><thead><tr><th>Player</th><th>Team</th><th>OVR</th><th>POT</th>'
                 '<th>Keep</th></tr></thead><tbody>')
        for z in lk["rows"]:
            me = ' class="pc-me"' if z["me"] else ""
            o.append(f'<tr{me}><td><a class="lh-name v2-tap" href="{clean(z["href"])}">{clean(z["name"])}</a></td>'
                     f'<td>{clean(z["team"])}</td><td>{clean(z["ovr"])}</td><td>{clean(z["pot"])}</td>'
                     f'<td>{clean(z["keep"])}</td></tr>')
        o.append(f'</tbody></table></div><div class="lh-table-note">{clean(lk["text"])}</div></section>')
    o.append("</div>")
    return "".join(o)


def _ev(items: list, empty: str) -> str:
    if not items:
        return f'<p class="v2-p">{clean(empty)}</p>'
    return "".join(f'<div class="pc-ev"><b>{clean(x["season"])}</b><span>{clean(x["text"])}</span></div>'
                   for x in items)


def _history_html(hs: dict) -> str:
    o = ['<div class="v2-pane" data-pane-of="history" hidden>'
         '<section class="lh-card v2-gap8"><h2 class="lh-eyebrow">Ownership</h2>'
         + _ev(hs["own"], "Never on a league roster.") + "</section>"
         '<section class="lh-card v2-gap8"><h2 class="lh-eyebrow">Draft</h2>'
         + _ev(hs["drafts"], "Never drafted in this league.") + "</section>"
         '<section class="lh-card v2-gap8"><h2 class="lh-eyebrow">Trades</h2>'
         + _ev(hs["trades"], "Never traded in this league.") + "</section>"
         '<section class="lh-card v2-gap8"><h2 class="lh-eyebrow">Record book</h2>']
    if hs["records"]:
        o.append("".join(f'<div class="pc-rec"><span class="v2-minw"><b>{clean(r["record"])}</b>'
                         f'<span class="lh-sub">{clean(r["detail"])}</span></span>'
                         f'<span class="pc-rkp">{clean(r["rank"])} &middot; {clean(r["value"])}</span></div>'
                         for r in hs["records"]))
    else:
        o.append('<p class="v2-p">No record-book entries.</p>')
    o.append("</section></div>")
    return "".join(o)


def card_html(cv: dict) -> str:
    """One player's card (PC1, direction A): the hero band, the OVR / POT /
    DUR tiles, then Season / Schedule / Career / Keeper / History. Compare
    sits in the screen's top bar (card_screen; the page sets its link)."""
    key = cv["key"]
    ids = _CardIds(f"c-{key}-")
    h = cv["hero"]
    tcls = f'lh-t-{h["chip"]["slot"]}' if h["chip"]["slot"] else ""
    o = [f'<div class="v2-cardwrap pc{" " + tcls if tcls else ""}" data-card-key="{clean(key)}">',
         _hero_html(cv, ids, tcls), _tiles_html(cv, ids), '<div class="v2-pane-host pc-panes">',
         '<div class="lh-seg pc-tabs" role="tablist" data-seg="card">'
         + "".join(f'<button type="button" role="tab" data-pane="{k}" aria-selected="{"true" if i == 0 else "false"}">'
                   f'{lab}</button>' for i, (k, lab) in enumerate(TABS)) + "</div>",
         _season_html(cv["season"], ids, tcls), _sched_html(cv["sched"], ids), _career_html(cv["career"], ids),
         _keeper_html(cv["keeper"], ids), _history_html(cv["history"]), "</div></div>"]
    return "".join(o)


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
.pc-chips{display:flex;flex-wrap:wrap;gap:var(--space-6);align-items:center}
.pc-hero .lh-status{background:var(--surface);border-radius:var(--radius-pill);padding:var(--space-2) var(--space-10)}
.pc-tchip{display:inline-flex;align-items:center;min-height:var(--tap-min);font-size:var(--type-meta-size);font-weight:800;color:var(--ink-on-dark);text-decoration:none}
.pc-tchip::before{content:"";display:inline-block;width:var(--space-10);height:var(--space-10);border-radius:var(--radius-3);background:var(--team-tint);margin-right:var(--space-6)}
.pc-hero[data-band="fa"] .pc-tchip::before{background:var(--ink-on-dark-3)}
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
.pc-tile{border:var(--hairline) solid var(--line);border-radius:var(--radius-12);padding:var(--space-8) var(--space-10);display:flex;flex-direction:column;align-items:center;gap:var(--space-2);text-align:center;min-width:0}
.pc-tile .v2-kpi-head{justify-content:center}
.pc-tile.pc-main{border-color:var(--team,var(--axis-strong));background:var(--team-tint,var(--surface-subtle))}
.pc-tv{font-family:var(--font-display);font-size:var(--type-display-xl-size);font-weight:700;line-height:1.05;font-variant-numeric:tabular-nums}
.pc-flat{color:var(--ink-3)}
.pc-tile .lh-delta{white-space:normal}
.pc-tabs{position:sticky;top:0;z-index:5;margin:var(--space-14) var(--space-12) 0}
.pc-panes{display:flex;flex-direction:column}
.pc-panes>.v2-pane{padding:var(--space-12);display:flex;flex-direction:column;gap:var(--space-12)}
.pc .lh-grades.v2-g9{grid-template-columns:repeat(3,minmax(0,1fr))}
.pc .v2-last td:first-child{white-space:nowrap}
.pc .v2-cline .lh-c-line{stroke:var(--team,var(--ink-2))}
.pc .v2-cline .v2-dot{fill:var(--team,var(--ink-2))}
.pc-vonly{display:none}
#hub[data-viewer] .pc-vonly{display:block}
#hub[data-viewer] span.pc-vonly{display:inline}
#hub[data-viewer] .pc-noview{display:none}
.pc-leg{display:flex;flex-wrap:wrap;gap:var(--space-4) var(--space-10);margin:0;font-size:var(--type-small-size);font-weight:700;color:var(--ink-3)}
.pc-leg.pc-vonly{display:none}
#hub[data-viewer] .pc-leg.pc-vonly{display:flex}
.pc-leg span{display:inline-flex;align-items:center;gap:var(--space-4)}
.pc-k{display:inline-block;width:var(--space-10);height:var(--space-10);border-radius:var(--radius-3);background:var(--line-soft);border:var(--hairline) solid var(--line)}
.pc-ks{background:var(--grade-a-tint);border-color:var(--grade-a)}
.pc-ko{background:var(--status-q-tint);border-color:var(--status-q)}
.pc-kb{box-shadow:inset 0 calc(var(--space-4) * -1) 0 var(--seq-2)}
.pc-wkh{display:flex;justify-content:space-between;align-items:baseline;gap:var(--space-8);margin-top:var(--space-8)}
.pc-wkh b{font-family:var(--font-display);font-size:var(--type-display-sm-size)}
.pc-wkh>span{font-size:var(--type-small-size);font-weight:700;color:var(--ink-2);text-align:right}
.pc-wkh em{font-style:normal;color:var(--up)}
.pc-grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:var(--space-2)}
.pc-d{border-radius:var(--radius-6);min-height:var(--tap-min);display:flex;flex-direction:column;align-items:center;justify-content:center;font-size:var(--type-small-size);line-height:1.15;background:var(--line-soft);color:var(--ink-3);font-weight:700;text-align:center;overflow-wrap:anywhere}
.pc-d b{font-family:var(--font-display);font-size:var(--type-meta-size);color:inherit}
.pc-d.pc-g{background:var(--surface-sunken);color:var(--ink-2)}
.pc-d.pc-past{opacity:0.4}
.pc-d.pc-b2b{box-shadow:inset 0 calc(var(--space-4) * -1) 0 var(--seq-2)}
.pc-keep{display:grid;grid-template-columns:auto minmax(0,1fr);gap:var(--space-14);align-items:center}
.pc-ring .pc-ring-arc{stroke:var(--team,var(--ink-strong))}
.pc-ring text{font-family:var(--font-display);font-weight:700;font-size:var(--type-display-sm-size);fill:var(--ink)}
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
.pc-rec{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:var(--space-8);padding:var(--space-8) 0;border-top:var(--hairline) solid var(--line-soft)}
.pc-rec .lh-sub{display:block}
.pc-rkp{align-self:start;font-size:var(--type-meta-size);font-weight:700;background:var(--team-tint,var(--surface-sunken));color:var(--team-ink,var(--ink-2));border-radius:var(--radius-pill);padding:var(--space-2) var(--space-8);white-space:nowrap}
.pc .v2-bar>span.v2-inj{background:var(--status-out);height:var(--space-6)}
.pc-cap{margin:0}
.pc-spick{align-self:flex-start}
.pc-log{font-variant-numeric:tabular-nums}
.pc-log th,.pc-log td{white-space:nowrap;text-align:right}
.pc-log th.pc-l-day,.pc-log td.pc-l-day{position:sticky;left:0;z-index:1;background:var(--surface);text-align:left}
.pc-log td:nth-child(2),.pc-log th:nth-child(2){text-align:left}
.pc-log tr.pc-miss td{color:var(--ink-3)}
.pc-log td.pc-why{text-align:left;font-style:italic}
.pc-log td.pc-vw{opacity:0.6}
.pc-log td.pc-l-st,.pc-log th.pc-l-st{text-align:center}
.pc-wks{display:flex;flex-direction:column}
.pc-wkr{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1.15fr) minmax(0,0.45fr) minmax(0,0.5fr) minmax(0,2fr);gap:var(--space-6);align-items:center;width:100%;min-height:var(--tap-min);border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-meta-size);text-align:left}
button.pc-wkr{all:unset;box-sizing:border-box;position:relative;display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1.15fr) minmax(0,0.45fr) minmax(0,0.5fr) minmax(0,2fr);gap:var(--space-6);align-items:center;width:100%;min-height:var(--tap-min);border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-meta-size);cursor:pointer}
button.pc-wkr[aria-expanded="true"]{background:var(--surface-subtle)}
button.pc-wkr:focus-visible{outline:var(--space-2) solid var(--accent);outline-offset:calc(var(--space-2) * -1)}
.pc-wkhd{border-top:0;min-height:0;font-size:var(--type-small-size);font-weight:800;color:var(--ink-3)}
.pc-wkr b{font-family:var(--font-display);white-space:nowrap}
.pc-wkl{font-style:normal;font-size:var(--type-small-size);font-weight:800;color:var(--ink-2);background:var(--surface-sunken);border-radius:var(--radius-pill);padding:0 var(--space-6);margin-left:var(--space-4)}
.pc-wkl.pc-now{background:var(--ink);color:var(--surface)}
.pc-opps{overflow-wrap:anywhere;color:var(--ink-2)}
.pc-wkg{padding:var(--space-6) 0 var(--space-10)}
.pc-cal{display:flex;flex-direction:column;gap:var(--space-4);cursor:pointer}
.pc-cr{display:grid;grid-template-columns:4.6em minmax(0,1fr);gap:var(--space-6);align-items:center}
.pc-cs{font-size:var(--type-small-size);font-weight:800;color:var(--ink-3);font-variant-numeric:tabular-nums}
.pc-cc{display:flex;gap:var(--hairline);height:var(--space-14)}
.pc-cc>i{flex:1 1 0;min-width:0;border-radius:var(--hairline);background:var(--line-soft)}
.pc-cc>i.l,.pc-ck.l{background:var(--seq-2)}
.pc-cc>i.m,.pc-ck.m{background:var(--seq-3)}
.pc-cc>i.h,.pc-ck.h{background:var(--seq-4)}
.pc-cc>i.x,.pc-ck.x{background:var(--status-out)}
.pc-cc>i.f,.pc-ck.f{background:var(--surface);box-shadow:inset 0 0 0 var(--hairline) var(--line)}
.pc-cc>i.pc-on{outline:var(--space-2) solid var(--ink-strong)}
.pc-seas th,.pc-seas td{white-space:nowrap}
.pc-seas th:nth-child(-n+2),.pc-seas td:nth-child(-n+2),.pc-seas td.pc-lg,.pc-seas th:last-child{text-align:left}
.pc-seas td.pc-lg{white-space:normal;min-width:12em}
@media (min-width:{{bp-wide}}){
 .pc-tabs{top:calc(var(--tap-min) + var(--space-8) + var(--hairline))}
}
"""


def card_css(managers) -> str:
    """CARD_CSS plus the viewer's fit colours: manager i's letters are the
    day's classes f<i>s (a start: green), f<i>o (only by benching someone:
    amber); the "I'm..." pick (#hub[data-viewer]) chooses whose."""
    rules = []
    for i, m in enumerate(managers):
        v = f'#hub[data-viewer="{m}"]'
        rules.append(f"{v} .pc-d.f{i}s{{background:var(--grade-a-tint);color:var(--grade-a)}}"
                     f"{v} .pc-d.f{i}o{{background:var(--status-q-tint);color:var(--status-q)}}")
    return CARD_CSS + "".join(rules)
