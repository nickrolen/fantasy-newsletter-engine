"""
hub_v2/page_market.py -- the new hub's Market tab (4c3): Available . Stash .
Advice . Block . Moves, printed from the view model (view.market), which
carries payload strings only (modules/hub_v2/market.py made them).

THE PAGE DISPLAYS. Every number is a payload string through clean(). The
script reorders the free-agent rows by the payload's integer orders, hides
rows a filter leaves out, opens and closes an advice row, and opens the one
tooltip (4c2) on a game cell. It computes nothing.

THE ADVICE VIEW is Advice.html v5 as approved (Nick, 11-18), built with the
mockup's own classes (adv-*; the Advice component README): every row starts
closed; a tap opens the reason, the tiles and "Also wanted by". The
activation row is shaded status-il-tint with the status-il bar on its left,
a filled circle-arrow in place of the number, and "Activate from IL . no add".

CSS rules: tokens only (var(--...)); no hex colour, no px literal (the page's
rule for LAYOUT_CSS holds here too).
"""

from __future__ import annotations

import json

from .text import clean, colh, colh_btn
from . import page_advice, page_grid, pager
from . import worth as _worth                # noqa: F401  VTY2: its import gives the value columns their definitions
from .page_players import head_html
_tagc = page_advice._tagc                     # (BX1's names-over-chips test reads it here)

TAP_CLASSES = ("v2-wx", "v2-mkcell", "v2-mvchip") + page_advice.TAP_CLASSES + page_grid.TAP_CLASSES + pager.TAP_CLASSES
DOT = " \u00b7 "

CSS = """
.v2-mk-cells{display:flex;justify-content:flex-end}
.v2-mk-s0{background:var(--surface-sunken);color:var(--ink-3)}
.v2-mkcell{all:unset;box-sizing:border-box;cursor:pointer;width:var(--tap-min);min-height:var(--tap-min);display:inline-flex;align-items:center;justify-content:center}
.v2-mkbox{min-width:calc(var(--space-24) + var(--space-2));min-height:calc(var(--space-20) + var(--space-2));border-radius:var(--radius-6);display:inline-flex;align-items:center;justify-content:center;font-size:var(--type-small-size);font-weight:800}
.v2-mkcell[aria-expanded="true"]>.v2-mkbox{box-shadow:0 0 0 var(--hairline) var(--ink)}
.v2-mk-fa td{vertical-align:middle}
.v2-mk-fa .lh-sub{display:block}
.v2-mk-fa th:last-child,.v2-mk-fa td:last-child{text-align:right}
#hub[data-viewer] .v2-mk-vun{display:block}
.v2-mk-list{display:flex;flex-direction:column}
.v2-mk-item{display:grid;grid-template-columns:minmax(0,1fr) auto;column-gap:var(--space-10);align-items:center;min-height:var(--row-min);border-top:var(--hairline) solid var(--line-soft);padding:var(--space-6) 0}
.v2-mk-item:first-child{border-top:0}
.v2-mk-right{display:flex;flex-direction:column;align-items:flex-end;gap:var(--space-2);text-align:right}
.v2-mv{display:grid;grid-template-columns:var(--space-24) minmax(0,1fr) auto;column-gap:var(--space-10);align-items:center;min-height:var(--row-min);border-top:var(--hairline) solid var(--line-soft);padding:var(--space-6) 0}
.v2-mv:first-child{border-top:0}
.v2-mv-mark{font-family:var(--font-display);font-size:var(--type-display-sm-size);font-weight:700;text-align:center}
.v2-mv-body{display:flex;flex-direction:column;gap:var(--space-2);min-width:0}
.v2-mv-part{font-size:var(--type-body-size);overflow-wrap:anywhere}
.v2-mv-part b{font-size:var(--type-row-size)}
.v2-mv-add{color:var(--up)}
.v2-mv-wk{display:flex;flex-direction:column;gap:var(--space-2);padding:var(--space-8) 0 var(--space-4);border-top:var(--hairline) solid var(--line)}
.v2-mv-wk:first-child{border-top:0}
.v2-mv-used{display:flex;flex-wrap:wrap;gap:var(--space-2) var(--space-10);font-size:var(--type-meta-size);font-weight:600;color:var(--ink-2)}
.v2-mv-over{color:var(--down);font-weight:800}
.v2-mv-older{padding-top:var(--space-8)}
.v2-mv-drop{color:var(--down)}
.v2-mv-il{color:var(--status-il)}
.v2-mv-trade{color:var(--ink-2)}
.v2-mvchip{min-height:var(--tap-min)}
.v2-mk-block{display:flex;flex-direction:column;gap:var(--space-6);padding-top:var(--space-10)}
.v2-mk-block:first-of-type{padding-top:0}
.v2-mk-tbl{font-size:var(--type-body-size);color:var(--ink-2);overflow-wrap:anywhere}
.v2-mk-tbl b{color:var(--ink);font-weight:800}
.v2-mk-tbl .lh-label{display:block}
.v2-mk-sub{font-size:var(--type-small-size);color:var(--ink-3)}
"""

# VTY2: a value's button and its tap's math. It rides in each range's part (worth_json), with the numbers it styles
WORTH_CSS = """
.v2-wrg{align-items:center;padding-bottom:var(--space-8)}
#hub .v2-colpop .v2-mgr{color:var(--team-tint)}
.v2-colpop .lh-sub{color:inherit}
.v2-wx{all:unset;box-sizing:border-box;cursor:pointer;min-height:var(--tap-min);min-width:var(--space-32);display:inline-flex;align-items:center;justify-content:flex-end;font-weight:800;font-variant-numeric:tabular-nums}
.v2-wx:focus-visible{outline:var(--space-2) solid var(--accent)}
.v2-wx.v2-wq{color:var(--ink-3);font-weight:600}
.v2-wx.v2-wneg{color:var(--down)}
.v2-wmath{display:grid;grid-template-columns:minmax(0,1fr) auto;row-gap:var(--space-4);padding:var(--space-6) 0;font-variant-numeric:tabular-nums}
.v2-wmath>:nth-child(even){text-align:right;padding-left:var(--space-12)}
.v2-wmath>:nth-last-child(-n+2){font-weight:800;border-top:var(--hairline) solid var(--line);padding-top:var(--space-4)}
"""

CSS += page_grid.CSS + page_advice.CSS          # AR1: the grid, the Advice page
CSS += pager.CSS                                # HUB-B: the page buttons under Available's tables

JS = r"""
// 4c3: the Market tab -- the free agents' filters and sort, the moves' team
// chips, the advice rows (closed at first; a tap opens and closes). Nothing
// computed: the orders are the payload's.
var MK={pos:'',h:'',mv:''};
// 5b: Market > Moves' older budget weeks: an encrypted part when published
// (a template in the preview), opened on "Show older weeks"
function mvOlder(btn){
  var box=btn.closest('[data-mvolder-of]');if(!box||box.getAttribute('data-loaded')){return;}
  var put=function(html){box.innerHTML=html;box.setAttribute('data-loaded','1');mvFilter(MK.mv);};
  var tpl=document.getElementById('v2-mk-older');
  if(tpl){put(tpl.innerHTML);return;}
  var ref=box.getAttribute('data-part');
  if(!ref||!window.HUB||!window.HUB.part){return;}
  btn.disabled=true;btn.textContent='Opening\u2026';
  window.HUB.part(JSON.parse(ref)).then(function(p){put(p.html);},function(err){
    if(err&&err.message==='gone'){movedBox();}
    btn.disabled=false;btn.textContent='The older weeks could not be opened. Try again';});
}
// 5d2 s.4: the range picker (the route carries it: #/market?r=next) and
// Team > Schedule's link (?fit=<manager>: his games on that team's empty-slot days).
// VTY2 (Nick, 12-25): ONE range for Market, Players and the rosters (every [data-mkr]), remembered
// in this browser; until one is picked it is the page's default, Rest of season
MK.r='';MK.fit='';
(function(){var s=document.querySelector('[data-mkr]');if(!s){return;}
  var d=s.value;try{s.value=localStorage.getItem('hub.range')||d;}catch(e){}MK.r=s.value=s.value||d;})();
function mkTable(){var b=document.querySelector('[data-section="available"] [data-mkrange]:not([hidden]) table');return b;}
function mkFilter(){
  var tbs=document.querySelectorAll('[data-section="available"] table[data-mkt]'),any=false;
  for(var b=0;b<tbs.length;b++){var vis=!tbs[b].closest('[data-mkrange]').hidden;
    var trs=tbs[b].querySelectorAll('tbody tr[data-i]');
    for(var i=0;i<trs.length;i++){var t=trs[i],ok=true;
      if(MK.pos&&!MK.pos.split(',').some(function(p){return (' '+t.getAttribute('data-pos')+' ').indexOf(' '+p+' ')>=0;})){ok=false;}
      if(MK.h&&t.getAttribute('data-h')!=='1'){ok=false;}
      if(MK.fit&&(' '+t.getAttribute('data-fit')+' ').indexOf(' '+MK.fit+' ')<0){ok=false;}
      if(MK.light&&VIEWER&&(' '+(t.getAttribute('data-light')||'')+' ').indexOf(' '+VIEWER+' ')<0){ok=false;}
      t.hidden=!ok;if(ok&&vis){any=true;}}
    pgShow(tbs[b],1);}                            // HUB-B: a filter goes back to page 1
  var n=document.getElementById('mk-fa-none');if(n){n.hidden=any;}
  var f=document.querySelector('[data-mkfit]');if(f){f.hidden=!MK.fit;}
}
function mkRange(key,push){
  if(!key){return;}MK.r=key;
  var here=location.hash.indexOf('#/market')===0,bs=document.querySelectorAll('[data-route="market"] [data-mkrange]');
  for(var j=0;j<bs.length;j++){var b=bs[j],on=b.getAttribute('data-mkrange')===key;b.hidden=!on;
    if(on&&here&&b.getAttribute('data-part')){mkLoad(b);}}
  mkFilter();wFill();
  // the player card follows it
  document.dispatchEvent(new CustomEvent('hub:range',{detail:key}));
  if(push){try{localStorage.setItem('hub.range',key);
    if(here){history.replaceState(null,'','#/market?r='+key+(MK.fit?'&fit='+MK.fit:''));}}catch(e){}}
}
window.HUBRANGE={get:function(){return MK.r;},set:function(k){mkRange(k,true);}};
// a range's table and its numbers (VTY2: every page's), fetched once
function mkLoad(b){
  var ref=b.getAttribute('data-part');
  if(!b.mkP){b.mkP=!ref?Promise.resolve():!window.HUB||!window.HUB.part?Promise.reject():
    window.HUB.part(JSON.parse(ref)).then(function(p){b.innerHTML=p.html;b.setAttribute('data-loaded','1');mkFilter();wFill();});
    b.mkP.catch(function(){b.innerHTML='<p class="v2-card-load v2-pad">This range could not be opened. Reload the page.</p>';});}
  return b.mkP;}
function mkRoute(){
  var h=location.hash;if(h.indexOf('#/market')!==0){return;}
  var qi=h.indexOf('?'),q={};
  if(qi>=0){h.slice(qi+1).split('&').forEach(function(kv){var p=kv.split('=');q[p[0]]=decodeURIComponent(p[1]||'');});}
  MK.fit=q.fit||'';
  if(q.pos!==undefined){mkPos(q.pos);}
  // HUB-B: the shown range (the default's too) is a part when published: opened here
  if(q.r||MK.r){mkRange(q.r||MK.r,false);}else{mkFilter();}
}
// PF1: ?pos=C (Team > Roster's "what would fix it"): the Position filter set from the route;
// "PG,SG" (a tie) is one choice, "PG or SG", added to the select
function mkPos(v){MK.pos=v||'';
  var ss=document.querySelectorAll('[data-mkpos]');
  for(var i=0;i<ss.length;i++){var s=ss[i],has=false;
    for(var k=0;k<s.options.length;k++){if(s.options[k].value===MK.pos){has=true;}}
    if(MK.pos&&!has){var o=document.createElement('option');o.value=MK.pos;o.textContent=MK.pos.split(',').join(' or ');s.appendChild(o);}
    s.value=MK.pos;}}
window.addEventListener('hashchange',mkRoute);
document.addEventListener('hub:viewer',function(){mkFilter();wFill();});
setTimeout(mkRoute,0);
function mvFilter(m){
  MK.mv=m;
  var bs=document.querySelectorAll('[data-mvf]');
  for(var i=0;i<bs.length;i++){bs[i].setAttribute('aria-pressed',String(bs[i].getAttribute('data-mvf')===m));}
  var it=document.querySelectorAll('#mk-moves [data-ms]');
  for(var j=0;j<it.length;j++){it[j].hidden=!!m&&(' '+it[j].getAttribute('data-ms')+' ').indexOf(' '+m+' ')<0;}
}
document.addEventListener('click',function(e){
  var t=e.target.closest('[data-mkh]');
  if(t){var on=t.getAttribute('aria-pressed')!=='true';t.setAttribute('aria-pressed',String(on));MK.h=on?'1':'';mkFilter();return;}
  t=e.target.closest('[data-mklight]');
  if(t){var on2=t.getAttribute('aria-pressed')!=='true';t.setAttribute('aria-pressed',String(on2));
    MK.light=on2?'1':'';mkFilter();return;}
  t=e.target.closest('[data-mkfit]');
  if(t){MK.fit='';mkRange(MK.r||(document.querySelector('[data-mkr]')||{}).value,true);mkFilter();return;}
  t=e.target.closest('[data-mvf]');
  if(t){mvFilter(t.getAttribute('data-mvf'));return;}
  t=e.target.closest('[data-mvolder]');
  if(t){mvOlder(t);return;}
});
document.addEventListener('change',function(e){
  var t=e.target;
  if(t.matches&&t.matches('[data-mkpos]')){MK.pos=t.value;mkFilter();return;}
  if(t.matches&&t.matches('[data-mksort]')){var tb=mkTable();if(!tb){return;}
    tb.setAttribute('data-sort','');sortTable(tb,t.value);return;}
  if(t.matches&&t.matches('[data-mkr]')){mkRange(t.value,true);return;}
});
"""
JS += page_grid.JS + page_advice.JS             # AR1
JS += pager.JS                                  # HUB-B: the page buttons


def _team_link(t: dict) -> str:
    """A team in a list (R4, rule A.2): its manager's first name in his colour; a tap opens the team."""
    return (f'<a class="lh-chip {t["cls"]} v2-tap" href="{t["href"]}" aria-label="{clean(t["manager"])}, '
            f'{clean(t["team"])}"><span class="lh-swatch"></span>{clean(t["manager"])}</a>')


def _name(p: dict, bold: bool = False) -> str:
    inner = f"<b>{clean(p['name'])}</b>" if bold else clean(p["name"])
    if p.get("href"):
        return f'<a class="v2-pl v2-tap" href="{clean(p["href"])}">{inner}</a>'
    return f"<span>{inner}</span>"


def _chips(chips: list) -> str:
    out = []
    for c in chips:
        kind = {"out": "out", "q": "q", "il": "il"}.get(c.get("kind"), "neutral")
        out.append(f'<span class="lh-status lh-status--{kind}">{clean(c["text"])}</span>')
    return "".join(out)


def _cell(c: dict, name: str) -> str:
    cls = ("lh-s" + str(c["b"])) if c["b"] else "v2-mk-s0"
    if not c.get("tip"):
        return f'<span class="v2-mkcell v2-mkcell--off"><span class="v2-mkbox {cls}">{clean(c["n"])}</span></span>'
    tip = c["tip"]
    attrs = (f' data-tip-h="{clean(tip["h"])}" data-tip-b="{clean(tip["b"])}"'
             + (f' data-tip-f="{clean(tip["f"])}"' if tip.get("f") else "") + ' aria-expanded="false"')
    label = clean(" \u00b7 ".join(x for x in (name, tip["h"], c["n"] + " games", tip["b"], tip.get("f", "")) if x))
    return (f'<button type="button" class="v2-mkcell"{attrs} aria-label="{label}">'
            f'<span class="v2-mkbox {cls}">{clean(c["n"])}</span></button>')


# =============================================================================
# the segments
# =============================================================================

DASH_HTML = "&mdash;"
WORTH_COLS = (("vtv", "v", "Value to you"), ("vtd", "t", "Title \u0394"))      # (key, worth.COLS' number, header)
RANGE_COLS = (("pts", "Proj pts"), ("pfppg", "Proj FPPG"), ("total", "Games"), ("fppg", "FPPG"), ("l14", "L14"), ("l7", "L7"),
              ("l30", "L30"), ("ovr", "OVR"), ("pot", "POT"), ("dur", "DUR"), ("mind", "MIN \u0394"),
              ("avail", "Avail %"), ("status", "Status"), ("age", "Age"))


def range_chip(tabs: list, default: str) -> str:
    """The one range picker (VTY2): Market's, the Stash's, Players' Value columns' and a roster's. Picking on
    one moves them all (JS mkRange); data-wsub, where a caller prints it, says the range's weeks."""
    return ('<label class="v2-fchip">Range<select data-mkr aria-label="Range">'
            + "".join(f'<option value="{clean(t["key"])}"{" selected" if t["key"] == default else ""}>'
                      f'{clean(t["label"])}</option>' for t in tabs) + "</select></label>")


def worth_json(w: dict) -> str:
    """VTY2: one range's numbers for every player (hub_v2/worth.page_table), once, in the range's own part: every
    table's Value to you, Edge, Value to his team, Title delta and Worth more to are written from it (page.WORTH_JS)."""
    blob = json.dumps(w, separators=(",", ":"), ensure_ascii=True).replace("</", "<\\/")
    return f'<style>{WORTH_CSS}</style><script type="application/json" data-worth="{clean(w["k"])}">{blob}</script>'


def range_table(t: dict, default: bool) -> str:
    """5d2 s.4: one range's Available table: Proj pts and Games over the range,
    the games per fantasy week (tap a count for its days), and the sorts as
    columns. The default range's table is the page's #mk-fa; the others are
    lazy parts (publish.market_range_files). HUB-B (Nick, 12-08): every row
    the range lists (50), PER (10) a page, the page buttons under the table
    (hub_v2/pager.py); rows past page 1 carry data-pgoff."""
    tid = ' id="mk-fa"' if default else ""
    o = [f'<div data-pgbox><div class="v2-scroll"><table class="lh-table v2-mk-fa"{tid} data-wt="" data-mkt="{clean(t["key"])}" '
         f'data-pg="{pager.PER}" data-sort="pts" '
         f'data-dir="1" data-orders=\'{clean(t["orders_json"])}\'><thead><tr><th>{colh_btn("market", "name", "Player")}</th>']
    for k, c, lab in WORTH_COLS:                             # 5e, VTY2: the viewer's own, once a team is picked
        o.append(f'<th data-k="{k}" data-wc="{c}" class="v2-vu"><button type="button" class="v2-tap" data-sort="{k}"'
                 f'{colh("market", k)}>{clean(lab)}<span class="v2-arrow"></span></button></th>')
    for k, lab in RANGE_COLS[:3]:
        on = k == "pts"
        o.append(f'<th data-k="{k}"{" aria-sort=" + chr(34) + "descending" + chr(34) if on else ""}>'
                 f'<button type="button" class="v2-tap" data-sort="{k}"{colh("market", k)}>{clean(lab)}'
                 f'<span class="v2-arrow">{" &#9662;" if on else ""}</span></button></th>')
    o.append(f'<th>{colh_btn("market", "games", "By week")}<span class="lh-sub">'
             f'{clean(DOT.join(w["label"] for w in t["weeks"]))}</span></th>')
    for k, lab in RANGE_COLS[3:]:
        if k == "status":
            o.append(f'<th>{colh_btn("market", k, clean(lab))}</th>')
            continue
        o.append(f'<th data-k="{k}"><button type="button" class="v2-tap" data-sort="{k}"{colh("market", k)}>'
                 f'{clean(lab)}<span class="v2-arrow"></span></button></th>')
    o.append("</tr></thead><tbody>")
    for pos, i in enumerate(t["default_rows"]):
        r = t["rows"][i]
        c = r["cells"]
        o.append(f'<tr data-i="{i}"{pager.off(pos)} data-w="{clean(c.get("w", ""))}" data-h="{r["h"]}" data-pos="{clean(r["pos"])}" data-fit="{clean(r["fit"])}" '
                 f'data-light="{clean(r.get("light") or "")}">'
                 f'<td>{_name(r)}<span class="lh-sub">{clean(r["sub"])} {_chips(r["chips"])}</span></td>'
                 + "".join(f'<td class="lh-num v2-vu" data-wc="{c_}">{DASH_HTML}</td>' for _k, c_, _l in WORTH_COLS)
                 + "".join(f'<td class="lh-num">{clean(c[k])}</td>' for k, _l in RANGE_COLS[:3])
                 + '<td><span class="v2-mk-cells">' + "".join(_cell(g, r["name"]) for g in r["games"]) + "</span></td>"
                 + "".join(f'<td class="lh-num">{clean(c[k])}</td>' for k, _l in RANGE_COLS[3:]) + "</tr>")
    o.append(f'</tbody></table></div>{pager.nav_html(len(t["default_rows"]))}</div>'
             f'<div class="lh-table-note">{clean(t["note"])}</div>')
    o.append(_vu_note(t.get("vu_note")))
    if t.get("worth"):
        o.append(worth_json(t["worth"]))
    return "".join(o)


def _vu_note(vn) -> str:
    """VTY1: the one line under a range's table when its Value to you is a
    dash (market.vu_note): every viewer's, or only that manager's (.v2-vu-v),
    shown once a team is picked (.v2-vu, made a block by .v2-mk-vun), like
    the column."""
    if not vn:
        return ""
    if "all" in vn:
        return f'<div class="lh-table-note v2-vu v2-mk-vun">{clean(vn["all"])}</div>'
    return ('<div class="lh-table-note v2-vu v2-mk-vun">' + "".join(
        f'<span class="v2-vu-v" data-m="{clean(m)}">{clean(t)}</span>' for m, t in vn.items()) + "</div>")


def _available(a: dict, ids, info, parts: dict = None) -> str:
    rg = a["ranges"]
    parts = parts or {}
    o = ['<div class="v2-fchips">',
         range_chip(rg["tabs"], rg["default"]),
         '<button type="button" class="v2-fchip" data-mkh="1" aria-pressed="false">Healthy</button>',
         '<label class="v2-fchip">Position<select data-mkpos aria-label="Position"><option value="">Any</option>'
         + "".join(f'<option value="{clean(p)}">{clean(p)}</option>' for p in a["pos"]) + "</select></label>",
         '<label class="v2-fchip">Sort<select data-mksort aria-label="Sort">'
         + "".join(f'<option value="{clean(x["k"])}"{" selected" if x["k"] == "pts" else ""}>{clean(x["label"])}</option>'
                   for x in rg["sorts"]) + "</select></label>",
         '<button type="button" class="v2-fchip" data-mkfit="" aria-pressed="true" hidden>Games on your empty-slot '
         'days &times;</button>',
         # 5e: the viewer's light days (4 or fewer of his players with a game), not the empty-slot days above
         '<button type="button" class="v2-fchip v2-vu-chip" data-mklight aria-pressed="false">Plays on my light '
         'days</button>' + colh_btn("market", "light", "&#9432;").replace('class="v2-tap v2-colh"',
                                                                         'class="v2-tap v2-colh v2-vu-chip"')
         + '</div>']
    o.append('<section class="lh-card lh-card--flush" data-section="available"><div class="lh-sechead v2-pad">'
             f'<h2 class="lh-eyebrow">{clean(a["title"])}</h2>{info(ids, "best_available")}'      # HC1 K2: the range notes' method
             '<span class="lh-meta" data-mkr-sub>' + "".join(f'<span data-mkrange="{clean(t["key"])}"{"" if t["key"] == rg["default"] else " hidden"}>'
                       f'{clean(t["sub"])}</span>' for t in rg["tabs"]) + "</span></div>")
    if not a["rows"] or not rg["tabs"]:
        o.append(f'<p class="v2-p v2-pad">{clean(a["empty"] or "No pickup joins a roster again this season.")}</p></section>')
        return "".join(o)
    for t in rg["tabs"]:
        on = t["key"] == rg["default"]
        ref = parts.get(t["key"])
        if ref is not None:                       # HUB-B: the default range is a part too (mkRoute opens it)
            o.append(f'<div data-mkrange="{clean(t["key"])}"{"" if on else " hidden"} '
                     f'data-part=\'{clean(json.dumps(ref, separators=(",", ":")))}\'>'
                     '<p class="v2-part-load v2-pad">Opening&hellip;</p></div>')
        else:
            o.append(f'<div data-mkrange="{clean(t["key"])}"{"" if on else " hidden"}>{range_table(t, on)}</div>')
    o.append('<p class="v2-p v2-pad" id="mk-fa-none" hidden>No free agent on this list matches.</p>'
             + (f'<div class="lh-table-note">{clean(a["note"])}</div>' if a.get("note") else "")                    # HC1 K3
             # R4 (rule A.6): the card's last line (it stood under the card)
             + (f'<div class="lh-table-note">Best available {clean(a["aside"])}.</div>' if a["aside"] else "") + "</section>")
    return "".join(o)


def _stash(s: dict) -> str:
    o = ['<section class="lh-card" data-section="stash">' + head_html("Stash")]
    if not s["rows"]:
        o.append(f'<p class="v2-p">{clean(s["empty"])}</p>')
    o.append('<div class="v2-mk-list">')
    rg = s.get("ranges") or {"tabs": [], "default": None}
    if rg["tabs"]:
        o.append(f'<div class="v2-fchips">{range_chip(rg["tabs"], rg["default"])}</div>')
    for r in s["rows"]:
        rr = "".join(f'<span class="lh-sub" data-mkrange="{clean(t["key"])}"{"" if t["key"] == rg["default"] else " hidden"}>'
                     f'{clean(t["stash"][r["name"]]["games"])} games &middot; {clean(t["stash"][r["name"]]["pts"])} pts '
                     f'({clean(t["label"])})</span>' for t in rg["tabs"] if r["name"] in t["stash"])
        o.append(f'<div class="v2-mk-item"><span class="v2-minw">{_name(r)}<span class="lh-sub">{clean(r["sub"])}'
                 f'{" &middot; " + clean(r["note"]) if r["note"] else ""}</span></span>'
                 f'<span class="v2-mk-right">{_chips(r["chips"])}<span class="lh-sub">Proj {clean(r["proj"])}</span>'
                 f"{rr}</span></div>")
    # R4 (rule A.6): who is listed is the card's last lines, not its header
    o.append(f'</div><span class="lh-sub">{clean(s["open_il"])}</span>'
             f'<span class="lh-sub">{clean(s["note"])} {clean(s["aside"])}.</span></section>')
    return "".join(o)


def _block(b: dict) -> str:
    o = ['<section class="lh-card" data-section="block">' + head_html("Trade block")]
    for c in b["cards"]:
        o.append(f'<div class="lh-divider v2-mk-block"><div class="v2-tb-head">{_team_link(c["team"])}'
                 f'<span class="lh-status lh-status--neutral">{clean(c["stance"])}'
                 f'{" &middot; " + clean(c["since"]) if c["since"] else ""}</span></div>')
        for lst in c["lists"]:
            o.append(f'<span class="v2-mk-tbl"><b>{clean(lst["label"])}:</b> '
                     + ", ".join(_name(p) + f' <span class="v2-mk-sub">{clean(p["sub"])}</span>'
                                 for p in lst["players"]) + "</span>")
        if c["empty"]:
            o.append(f'<span class="v2-mk-tbl">{clean(c["empty"])}</span>')
        if c["looking"]:                          # R4: as the Trade Center shows it (R2a)
            o.append(f'<div class="v2-mk-tbl" data-mk-look><span class="lh-label">Looking for</span>{clean(c["looking"])}'
                     + (f' <span class="v2-mk-sub">{clean(c["looking_since"])}</span>' if c["looking_since"] else "") + "</div>")
        o.append("</div>")
    o.append(f'<span class="lh-sub">{clean(b["foot"])}</span></section>')
    return "".join(o)


def _week_head(w: dict) -> str:
    """5b (5a decision 7): a budget week's label and its adds used, each
    manager's (data-ms: the team chips filter it), over the budget in red."""
    if w["used"] is None:
        used = f'<span class="lh-sub">{clean(w["note"])}</span>' if w["note"] else ""
    else:
        used = ('<span class="v2-mv-used"><span>Adds used:</span>' + "".join(
            f'<span data-ms="{clean(u["m"])}"{" class=" + chr(34) + "v2-mv-over" + chr(34) if u["over"] else ""}>'
            f'{clean(u["text"])}{" (over)" if u["over"] else ""}</span>' for u in w["used"]) + "</span>")
    return f'<div class="v2-mv-wk"><b class="v2-name14">{clean(w["label"])}</b>{used}</div>'


def _week_items(mv: dict, weeks: list) -> str:
    o = []
    for w in weeks:
        mine = [it for it in mv["items"] if it.get("wk") == w["key"]]
        if not mine and w["used"] is None:
            continue
        o.append(_week_head(w))
        o.extend(_move_row(it) for it in mine)
    return "".join(o)


def moves_older_html(mv: dict) -> str:
    """Every budget week but the latest (5b: Market > Moves' lazy part), or
    "" when there is none."""
    weeks = mv.get("weeks") or []
    return _week_items(mv, weeks[1:]) if len(weeks) > 1 else ""


def _moves(mv: dict, parts: dict = None, mode: str = "preview") -> str:
    o = ['<div class="v2-fchips" role="group" aria-label="Team">'
         '<button type="button" class="v2-fchip v2-mvchip" data-mvf="" aria-pressed="true">All teams</button>']
    for t in mv["teams"]:
        o.append(f'<button type="button" class="v2-fchip v2-mvchip {t["cls"]}" data-mvf="{clean(t["manager"])}" '
                 f'aria-pressed="false"><span class="lh-swatch"></span>{clean(t["manager"])}</button>')
    o.append('</div><section class="lh-card" data-section="moves" id="mk-moves">' + head_html("Moves"))
    if not mv["items"]:
        o.append(f'<p class="v2-p">{clean(mv["empty"])}</p>')
    weeks = mv.get("weeks") or []
    o.append('<div class="v2-mk-list">')
    o.append(_week_items(mv, weeks[:1]))
    older = moves_older_html(mv)
    if older:
        # published: an encrypted part (publish.market_files); the preview: a template. A page
        # rendered in publish mode without the part (a test's) carries them inline.
        ref = (parts or {}).get("moves_older")
        if ref or mode != "publish":
            attr = f" data-part='{clean(json.dumps(ref, separators=(',', ':')))}'" if ref else ""
            o.append(f'<div class="v2-mv-older" data-mvolder-of="1"{attr}><button type="button" class="lh-btn v2-btn" '
                     'data-mvolder="1">Show older weeks</button></div>')
            if not ref:
                o.append(f'<template id="v2-mk-older">{older}</template>')
        else:
            o.append(older)
    o.append(f'</div><span class="lh-sub">{clean(mv["note"])}</span></section>')
    return "".join(o)


def _move_row(it: dict) -> str:
    head = " &middot; ".join(_team_link(t) for t in it["teams"]) if it["mkind"] != "trade" else (
        "Trade &middot; " + f" {chr(8644)} ".join(_team_link(t) for t in it["teams"]))
    parts = "".join(f'<span class="v2-mv-part">' + (f'<span class="v2-mv-{clean(p["kind"])}">{clean(p["marker"])}</span> ' if p["marker"] else "")
                    + "".join(_seg(x) for x in p["segs"]) + "</span>" for p in it["parts"])
    meta = " &middot; ".join(clean(x) for x in (it["note"], it["state"] if it["state"] != "Applied" else "") if x)
    return (f'<div class="v2-mv" data-ms="{clean(" ".join(it["ms"]))}"><span class="v2-mv-mark v2-mv-{it["mkind"]}" '
            f'aria-hidden="true">{clean(it["marker"])}</span><span class="v2-mv-body"><span class="lh-sub">{head}</span>'
            f'{parts}{"<span class=" + chr(34) + "lh-sub" + chr(34) + ">" + meta + "</span>" if meta else ""}</span>'
            f'<span class="v2-mk-right"><span class="lh-sub">{clean(it["when"])}</span>'
            f'<span class="lh-sub">{clean(it["time"])}</span></span></div>')


def _seg(x: dict) -> str:
    if x.get("href"):
        return f'<a class="v2-pl v2-tap" href="{clean(x["href"])}"><b>{clean(x["t"])}</b></a>'
    t = x["t"]
    lead, trail = t[:len(t) - len(t.lstrip())], t[len(t.rstrip()):]
    return (lead + clean(t) + trail) if t.strip() else t.replace("<", "").replace(">", "")


# =============================================================================
# the Advice view (Advice.html v5)
# =============================================================================

def market_screen(vm: dict, ids, info_of, mark_of) -> str:
    """The Market tab (#/market): the segments over their panes; the first is
    selected (a later visit keeps the session's choice: the page's `seen`)."""
    mk = vm["market"]
    o = ['<section class="v2-screen" data-route="market" hidden><div class="v2-stack">',
         '<div class="lh-seg" role="tablist" data-seg="market">'
         + "".join(f'<button type="button" role="tab" data-pane="{k}" aria-selected="{"true" if i == 0 else "false"}">'
                   f'{clean(lab)}</button>' for i, (k, lab) in enumerate(mk["segs"])) + "</div>"]
    for i, (k, _lab) in enumerate(mk["segs"]):
        o.append(f'<div class="v2-sec" data-pane-of="{k}"{"" if i == 0 else " hidden"}>')
        if k == "available":
            o.append(_available(mk["available"], ids, info_of, (mk.get("parts") or {}).get("ranges")))
        elif k == "stash":
            o.append(_stash(mk["stash"]))
        elif k == "advice":                       # AR1: one team around the 3-week grid (page_advice)
            o.append(page_advice.shell_html(mk["advice"], mark_of, (mk.get("parts") or {}).get("advice")))
        elif k == "block":
            o.append(_block(mk["block"]))
        elif k == "moves":
            o.append(_moves(mk["moves"], mk.get("parts"), vm.get("mode", "preview")))
        o.append("</div>")
    o.append("</div></section>")
    return "".join(o)
