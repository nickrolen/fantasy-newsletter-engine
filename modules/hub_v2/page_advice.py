"""
hub_v2/page_advice.py -- AR1: THE RENDERER of Market > Advice, redesigned
around the 3-week grid (the approved mock a1-a4; hub_v2/advice_page.py is
the engine side). page.py's rules carry over: every printed value is an
engine string through clean(); no arithmetic; no hex and no px in the CSS.

    shell_html(av, mark_of, parts)   the segment in the first load: one box
                                     per team (its lazy part when published,
                                     inline in the preview); the script shows
                                     the "I'm..." pick's (or the first team's)
    team_html(tv, mark_of)           one team's page: the header, the grid,
                                     the goal chips, each goal's list, each
                                     move's grid, tiles and cost, compare

WHAT THE SCRIPT DOES (no number is computed): shows a team; a chip shows its
goal's list and opens its first move; opening a move shows that move's grid
(drawn by the engine) and its tiles; Pin keeps a move (A); opening another
(B) shows A's grid with B's tag on the days whose engine strings differ, and
the side-by-side table (each row's better value bold, by the engine's numbers
and the stat's direction; R4: none where the two print the same) -- or, for two moves priced from different rosters,
the line "Priced from a different roster" (MN1: every move is made now, on the
roster as it is, so today none). The route carries the team and the goal:
#/market/advice/<team>[/<goal>].

V4 (12-08): the team's Advice scorecard closes its page (scorecard_html,
advice_scorecard.team_card's strings): it rides in the same lazy part.

AR4 (12-08): the "adds to use" selector (1 / 2 / 3, starting on 1) on the
chips with packages: 1 shows the single moves, 2 and 3 the engine's packages
(advice_page's pack rows: one line per move, the IL lines, the weak last add);
a count past the adds left is a disabled button and its line. Opening a
package shows its one grid. The plan's "Then" row is gone.

GG1 (12-30): with no move tapped the grid is "do nothing"; with one tapped it is only that move, under the move's name
and "1 add · joins Mon Jan 4 · compared with making no moves". Under it, a card per player who can come back from IL
in those weeks; a tap on a choice (page_grid's gdState) shows its weeks, its tiles and its compare numbers, all drawn
by the engine. No view buttons (Nick: "I don't like the 'do nothing' and 'only this move' buttons").
"""

from __future__ import annotations

import gzip
import json

from . import names
from .text import clean
from .infotips import tip
from .page_grid import Details, alt_data, alts_html, grid_html, states_html
from .page_players import head_html, tip_html

TAP_CLASSES = ("ar-mv", "ar-pin", "ar-kb")

CSS = """
.ar{display:flex;flex-direction:column;gap:var(--space-10)}
.ar-top{display:flex;align-items:center;justify-content:space-between;gap:var(--space-10)}
.ar-who{display:flex;align-items:center;gap:var(--space-8);min-width:0}
.ar-who b{font-size:var(--type-heading-size);font-weight:800}
.ar-who .lh-sub{display:block}
.ar-sw{position:relative}
.ar-sw select{font:inherit;font-size:var(--type-meta-size);font-weight:700;color:var(--accent);background:transparent;border:0;min-height:var(--tap-min);cursor:pointer}
.ar-pills{display:flex;flex-wrap:wrap;gap:var(--space-6)}
.ar-pill{font-size:var(--type-meta-size);font-weight:700;background:var(--surface-sunken);border-radius:var(--radius-pill);padding:var(--space-4) var(--space-10);color:var(--ink-2)}
.ar-pickline{font-size:var(--type-meta-size);color:var(--ink-2);margin:0}
.ar-list{display:flex;flex-direction:column;gap:var(--space-6)}
.ar-row{display:flex;flex-direction:column;gap:var(--space-2)}
button.ar-mv{all:unset;box-sizing:border-box;display:grid;grid-template-columns:var(--space-24) minmax(0,1fr) auto;column-gap:var(--space-8);align-items:center;cursor:pointer;min-height:var(--row-min);border:var(--hairline) solid var(--line);border-radius:var(--radius-9);padding:var(--space-8) var(--space-10);background:var(--surface)}
button.ar-mv[aria-expanded="true"]{box-shadow:inset 0 0 0 var(--space-2) var(--ink)}
.ar-k{width:var(--space-20);height:var(--space-20);border-radius:var(--radius-pill);box-shadow:inset 0 0 0 var(--hairline) var(--ink-3);display:grid;place-items:center;font-size:var(--type-small-size);font-weight:800;color:var(--ink-2)}
.ar-p{display:flex;flex-direction:column;gap:var(--space-2);min-width:0;font-size:var(--type-body-size)}
.ar-p .ar-ad{color:var(--up);font-weight:800}
.ar-p .ar-dr{color:var(--down)}
.ar-p .ar-il{color:var(--status-il)}
.ar-p em{font-style:normal;font-size:var(--type-small-size);color:var(--ink-3);overflow-wrap:anywhere}
.ar-v{display:flex;flex-direction:column;align-items:flex-end;font-weight:800;font-size:var(--type-row-size);white-space:nowrap}
.ar-v em{font-style:normal;font-size:var(--type-small-size);font-weight:600;color:var(--ink-3)}
.ar-tools{display:flex;justify-content:flex-end;gap:var(--space-6)}
button.ar-pin{all:unset;box-sizing:border-box;cursor:pointer;min-height:var(--tap-min);display:inline-flex;align-items:center;font-size:var(--type-meta-size);font-weight:700;color:var(--accent);padding:0 var(--space-6)}
.ar-ks{display:flex;flex-wrap:wrap;align-items:center;gap:var(--space-6)}
.ar-ks .lh-label{margin-right:var(--space-4)}
button.ar-kb{all:unset;box-sizing:border-box;cursor:pointer;min-width:var(--tap-min);min-height:var(--tap-min);display:inline-grid;place-items:center;border:var(--hairline) solid var(--line);border-radius:var(--radius-9);font-size:var(--type-body-size);font-weight:800;color:var(--ink)}
button.ar-kb[aria-pressed="true"]{background:var(--ink);color:var(--ink-on-dark);border-color:var(--ink)}
button.ar-kb:disabled{cursor:default;color:var(--ink-3);border-style:dashed}
.ar-p .ar-pl{display:block}
.ar-p em.ar-weak{color:var(--ink);font-weight:700}
.ar-p em.ar-iline{color:var(--status-il);font-weight:700}
button.ar-pin[aria-pressed="true"]{color:var(--ink-on-dark);background:var(--accent);border-radius:var(--radius-6)}
.ar-tagc{display:inline-flex;font-size:var(--type-label-size);font-weight:800;color:var(--ink-2);background:var(--surface-sunken);border-radius:var(--radius-pill);padding:0 var(--space-4);white-space:nowrap}
.ar-tagc--out{color:var(--status-out);background:var(--status-out-tint)}
.ar-tagc--q{color:var(--status-q);background:var(--status-q-tint)}
.ar-line{font-size:var(--type-meta-size);color:var(--ink-2);margin:0;line-height:var(--type-meta-lh)}
.ar-stop{font-size:var(--type-body-size);color:var(--ink);margin:0}
.ar-mini{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--space-8);margin-top:var(--space-10)}
.ar-tile b{font-size:var(--type-display-row-size);font-weight:800}
.ar-tile .ar-up{color:var(--up)} .ar-tile .ar-down{color:var(--down)}
.ar-tile span{font-size:var(--type-meta-size);color:var(--ink-2)}
.ar-tile>.lh-label{font-size:var(--type-label-size);color:var(--ink-3)}
.ar-tw{display:grid;grid-template-columns:auto auto;justify-content:start;column-gap:var(--space-8)}
.ar-tw b{font-size:var(--type-body-size)}
.ar-notes{font-size:var(--type-meta-size);color:var(--ink-2);margin:var(--space-8) 0 0}
.ar-cards{font-size:var(--type-meta-size);color:var(--ink-2)}
.ar-tag{display:inline-block;min-width:var(--space-14);border-radius:var(--radius-3);font-size:var(--type-small-size);font-weight:800;text-align:center;color:var(--ink-on-dark);background:var(--ink)}
.ar-tag.ar-tb{background:var(--accent)}
.ar-cmp{width:100%;border-collapse:collapse;font-size:var(--type-meta-size);font-variant-numeric:tabular-nums}
.ar-cmp th{font-size:var(--type-small-size);color:var(--ink-3);text-align:right;padding:var(--space-4);border-bottom:var(--hairline) solid var(--line)}
.ar-cmp td{text-align:right;padding:var(--space-6) var(--space-4);border-bottom:var(--hairline) solid var(--line-soft)}
.ar-cmp th:first-child,.ar-cmp td:first-child{text-align:left}
.ar-cmp td.ar-best{font-weight:800}
.ar-mv{min-height:var(--tap-min)} .ar-pin{min-height:var(--tap-min)} .ar-kb{min-height:var(--tap-min)}
.ar-p .ar-pick{align-self:flex-start;font-size:var(--type-small-size);font-weight:800;color:var(--ink-2);background:var(--surface-sunken);border-radius:var(--radius-pill);padding:0 var(--space-6)}
.ar[hidden],[data-ar-pane][hidden],[data-ar-g][hidden],[data-ar-d][hidden],[data-ar-kl][hidden]{display:none}
.ar-sc-rows{display:flex;flex-direction:column}
.ar-sc-row{display:grid;grid-template-columns:minmax(0,1fr) auto;column-gap:var(--space-8);align-items:center;padding:var(--space-8) 0;border-bottom:var(--hairline) solid var(--line-soft)}
.ar-sc-row:last-child{border-bottom:0}
.ar-sc-l{display:flex;flex-direction:column;gap:var(--space-2);min-width:0;font-size:var(--type-body-size)}
.ar-sc-l .ar-sc-when{font-size:var(--type-small-size);font-weight:700;color:var(--ink-3)}
.ar-sc-l .ar-ad{color:var(--up);font-weight:800}
.ar-sc-l .ar-dr{color:var(--down)}
.ar-sc-l .ar-il{color:var(--status-il)}
.ar-sc-l em{font-style:normal;font-size:var(--type-small-size);color:var(--ink-3);overflow-wrap:anywhere}
.ar-sc-l b.ar-up{color:var(--up)}
.ar-sc-l b{font-size:var(--type-meta-size);font-weight:800}
.ar-v .ar-up{color:var(--up)} .ar-v .ar-down{color:var(--down)}
.ar-sf{font-style:normal;font-size:var(--type-small-size);font-weight:600;color:var(--ink-3)}
"""
# R2a: the Trade ideas card's rules left with the card (hub_v2/ideas_card.CSS rides in the Front office part)
IDEAS_LINK = "Trade ideas are in your Trade Center"      # R2a (Nick 12-13): the card's place on Advice

JS = r"""
// AR1: Market > Advice around the 3-week grid. One team shown (the "I'm..."
// pick, or the first); a chip shows its goal's list and opens its first move;
// a move shows its grid and tiles; Pin + another move compares them.
var AR={team:'',goal:'',open:'',pin:'',k:'1'};
function arBox(){return document.querySelector('[data-route="market"] [data-ar-shell]');}
function arTeamEl(m){var b=arBox();return b?b.querySelector('[data-ar-team="'+m+'"]'):null;}
function arShow(m,goal,push){
  var b=arBox();if(!b){return;}
  var ts=b.querySelectorAll('[data-ar-team]');if(!ts.length){return;}
  var el=m?arTeamEl(m):null;if(!el){el=ts[0];}
  m=el.getAttribute('data-ar-team');
  for(var i=0;i<ts.length;i++){ts[i].hidden=(ts[i]!==el);}
  var pl=b.querySelector('[data-ar-pickline]');if(pl){pl.hidden=!!(window.HUBVIEW&&window.HUBVIEW.get());}
  if(AR.team!==m){AR.pin='';}
  AR.team=m;
  var go=function(){arGoal(el,goal||AR.goal||'',push);};
  if(el.getAttribute('data-part')&&!el.getAttribute('data-loaded')&&window.HUB&&window.HUB.part){
    el.setAttribute('data-loaded','1');el.innerHTML='<p class="v2-card-load v2-pad">Opening…</p>';
    window.HUB.part(JSON.parse(el.getAttribute('data-part'))).then(function(p){el.innerHTML=p.html;
      if(window.nameFit){window.nameFit(el);}go();},
      function(){el.innerHTML='<p class="v2-card-load v2-pad">This team’s advice could not be opened. Reload the page.</p>';});
    return;}
  go();
}
function arGoal(el,key,push){
  var ps=el.querySelectorAll('[data-ar-pane]');if(!ps.length){return;}
  var has=false;for(var i=0;i<ps.length;i++){if(ps[i].getAttribute('data-ar-pane')===key){has=true;}}
  if(!has){key=el.getAttribute('data-ar-default')||ps[0].getAttribute('data-ar-pane');}
  AR.goal=key;
  for(var j=0;j<ps.length;j++){ps[j].hidden=ps[j].getAttribute('data-ar-pane')!==key;}
  var cs=el.querySelectorAll('[data-ar-chip]');
  for(var k=0;k<cs.length;k++){cs[k].setAttribute('aria-pressed',String(cs[k].getAttribute('data-ar-chip')===key));}
  var pane=el.querySelector('[data-ar-pane="'+key+'"]');
  if(pane&&pane.querySelector('[data-ar-kl]')){arK(pane,AR.k,false);}
  var first=pane?arFirst(pane):null;
  arOpen(el,first?first.getAttribute('data-ar-mv'):'');
  try{sessionStorage.setItem('hub.goal',key);}catch(e){}
  if(push){try{history.replaceState(null,'','#/market/advice/'+encodeURIComponent(AR.team)+'/'+encodeURIComponent(key));}catch(e){}}
}
// AR4: the "adds to use" selector -- shows that count's list (1: the single moves)
function arFirst(pane){var ls=pane.querySelectorAll('[data-ar-kl]');
  for(var i=0;i<ls.length;i++){if(!ls[i].hidden){return ls[i].querySelector('[data-ar-mv]');}}
  return ls.length?null:pane.querySelector('[data-ar-mv]');}
function arK(pane,k,open){
  var b=pane.querySelector('[data-ar-k="'+k+'"]');if(!b||b.disabled){k='1';}
  var bs=pane.querySelectorAll('[data-ar-k]');
  for(var i=0;i<bs.length;i++){bs[i].setAttribute('aria-pressed',String(bs[i].getAttribute('data-ar-k')===k));}
  var ls=pane.querySelectorAll('[data-ar-kl]');
  for(var j=0;j<ls.length;j++){ls[j].hidden=ls[j].getAttribute('data-ar-kl')!==k;}
  if(open){AR.k=k;var el=pane.closest('[data-ar-team]');var f=arFirst(pane);arOpen(el,f?f.getAttribute('data-ar-mv'):'');}
}
function arOpen(el,id){
  AR.open=id;
  var ms=el.querySelectorAll('[data-ar-mv]');
  for(var i=0;i<ms.length;i++){ms[i].setAttribute('aria-expanded',String(ms[i].getAttribute('data-ar-mv')===id));}
  var pins=el.querySelectorAll('[data-ar-pin]');
  for(var p=0;p<pins.length;p++){var pk=pins[p].getAttribute('data-ar-pin');
    pins[p].hidden=!(pk===id||(AR.pin&&pk===AR.pin));pins[p].setAttribute('aria-pressed',String(!!AR.pin&&pk===AR.pin));
    pins[p].textContent=(AR.pin&&pk===AR.pin)?'Pinned (A) \u00b7 unpin':'Pin to compare';}
  var A=(AR.pin&&AR.pin!==id&&id)?AR.pin:'';
  var show=A||id||'base';
  var gs=el.querySelectorAll('[data-ar-g]');
  for(var j=0;j<gs.length;j++){gs[j].hidden=gs[j].getAttribute('data-ar-g')!==(el.querySelector('[data-ar-g="'+show+'"]')?show:'base');}
  var ds=el.querySelectorAll('[data-ar-d]');
  for(var k=0;k<ds.length;k++){ds[k].hidden=A?true:(ds[k].getAttribute('data-ar-d')!==id);}
  var bs=el.querySelectorAll('.gd-b');for(var b=0;b<bs.length;b++){bs[b].hidden=true;}
  var cmp=el.querySelector('[data-ar-cmp]');if(cmp){cmp.hidden=!A;cmp.innerHTML='';}
  var gt=el.querySelector('[data-ar-gt]');
  if(gt){gt.textContent=A?gt.getAttribute('data-cmp-t'):(id?gt.getAttribute('data-mv-t'):gt.getAttribute('data-base-t'));}
  if(A){arCompare(el,A,id,cmp);}
}
function arData(el,id){var d=el.querySelector('[data-ar-d="'+id+'"]');
  try{var c=d?JSON.parse(d.getAttribute('data-cmp')):null,o=d&&d.arOver;
    if(o){c.rows.forEach(function(r){if(o[r.k]){r.text=o[r.k][0];r.v=o[r.k][2];}});}      // GG1: the choice shown
    return c;}catch(e){return null;}}
// GG1: another choice of who goes: the move's tiles, notes and compare numbers follow its grid (the engine's strings)
document.addEventListener('gd:state',function(e){
  var g=e.target.closest('[data-ar-g]'),el=e.target.closest('[data-ar-team]');if(!g||!el){return;}
  var d=el.querySelector('[data-ar-d="'+g.getAttribute('data-ar-g')+'"]');if(!d){return;}
  var s=gdAlts(g).M[g.getAttribute('data-ar-g')].T[e.detail],t=d.querySelectorAll('[data-ar-t]');
  if(!d.arHome){d.arHome=Array.prototype.map.call(t,function(x){return [x.textContent,x.className];});}
  for(var i=0;i<t.length;i++){var v=s[0][t[i].getAttribute('data-ar-t')]||d.arHome[i];t[i].textContent=v[0];t[i].className=v[1];}
  var n=d.querySelector('[data-ar-n]');n.textContent='';
  s[1].forEach(function(x){var p=document.createElement('p');p.className='ar-notes';p.textContent=x;n.appendChild(p);});
  d.arOver=s[0];
  if(AR.pin){arOpen(el,AR.open);}
});
function arCompare(el,a,b,box){
  var ga=el.querySelector('[data-ar-g="'+a+'"]'),gb=el.querySelector('[data-ar-g="'+b+'"]')||el.querySelector('[data-ar-g="base"]');
  var A=arData(el,a),B=arData(el,b);if(!A||!B||!box){return;}
  if(A.roster!==B.roster){box.innerHTML='<p class="ar-line">'+box.getAttribute('data-diff')+'</p>';return;}
  if(ga&&gb){var ca=ga.querySelectorAll('.gd-c');for(var i=0;i<ca.length;i++){
    var cb=gb.querySelector('.gd-c[data-gday="'+ca[i].getAttribute('data-gday')+'"]');
    if(cb&&cb.getAttribute('data-gk')!==ca[i].getAttribute('data-gk')){var t=ca[i].querySelector('.gd-b');if(t){t.hidden=false;}}}}
  var h=document.createElement('table');h.className='ar-cmp';
  var hd=h.insertRow();var th0=document.createElement('th');hd.appendChild(th0);
  [['A',A.name],['B',B.name]].forEach(function(x,ix){var th=document.createElement('th');
    var s=document.createElement('span');s.className='ar-tag'+(ix?' ar-tb':'');s.textContent=x[0];th.appendChild(s);
    th.appendChild(document.createTextNode(' '+x[1]));hd.appendChild(th);});
  for(var r=0;r<A.rows.length;r++){var ra=A.rows[r],rb=B.rows[r];if(!rb||rb.k!==ra.k){continue;}
    var tr=h.insertRow();var c0=tr.insertCell();c0.textContent=ra.label;
    var c1=tr.insertCell(),c2=tr.insertCell();c1.textContent=ra.text;c2.textContent=rb.text;
    if(ra.better&&ra.v!==null&&rb.v!==null&&ra.v!==rb.v&&ra.text!==rb.text){((ra.v>rb.v)===(ra.better==='high')?c1:c2).className='ar-best';}}
  box.appendChild(h);
}
document.addEventListener('click',function(e){
  var t=e.target.closest?e.target.closest('[data-ar-chip]'):null;
  if(t){arGoal(t.closest('[data-ar-team]'),t.getAttribute('data-ar-chip'),true);return;}
  t=e.target.closest?e.target.closest('[data-ar-k]'):null;
  if(t){if(!t.disabled){arK(t.closest('[data-ar-pane]'),t.getAttribute('data-ar-k'),true);}return;}
  t=e.target.closest?e.target.closest('[data-ar-mv]'):null;
  if(t){var el=t.closest('[data-ar-team]'),id=t.getAttribute('data-ar-mv');
    arOpen(el,(AR.open===id&&!AR.pin)?'':id);return;}
  t=e.target.closest?e.target.closest('[data-ar-pin]'):null;
  if(t){var el2=t.closest('[data-ar-team]'),pid=t.getAttribute('data-ar-pin');
    AR.pin=(AR.pin===pid)?'':pid;arOpen(el2,AR.open);return;}
});
document.addEventListener('change',function(e){
  var s=e.target.closest?e.target.closest('[data-ar-other]'):null;
  if(s&&s.value){var v=s.value;s.value='';arShow(v,AR.goal,true);}
});
function arRoute(){
  var h=location.hash;if(h.indexOf('#/market')!==0){return;}
  var m=/^#\/market\/advice(?:\/([^\/?]+))?(?:\/([^\/?]+))?/.exec(h);
  var team=m&&m[1]?decodeURIComponent(m[1]):((window.HUBVIEW&&window.HUBVIEW.get())||'');
  var goal=m&&m[2]?decodeURIComponent(m[2]):'';
  if(!goal){var q=/[?&]goal=([^&]+)/.exec(h);if(q){goal=decodeURIComponent(q[1]);}}
  if(!goal){try{goal=sessionStorage.getItem('hub.goal')||'';}catch(e){goal='';}}
  arShow(team,goal,false);
}
window.arRoute=arRoute;
window.addEventListener('hashchange',arRoute);
document.addEventListener('hub:viewer',function(){if(location.hash.indexOf('#/market')===0){arShow((window.HUBVIEW&&window.HUBVIEW.get())||'',AR.goal,false);}});
setTimeout(arRoute,0);
"""

DIFF_LINE = "Priced from a different roster: these two don’t compare."
GRID_T = "Your next 3 weeks"
NO_ROOM = "Players back from IL are left there; ask your GM to price who goes."
RANKED_ON = "The ranking assumes your injured players come back and are activated."       # GG1


def _name(p: dict, cls: str = "") -> str:
    inner = clean(p["name"])
    if p.get("href"):
        return f'<a class="v2-pl v2-tap{" " + cls if cls else ""}" href="{clean(p["href"])}">{inner}</a>'
    return f'<span class="{cls}">{inner}</span>'


MID = " \u00b7 "


def _tagc(p: dict) -> str:
    """A move's tags (his status chips, the Players row's text): the short
    form shown, the full text its title (BX1: names over chips)."""
    out = []
    for t in p.get("tags") or []:
        k = " ar-tagc--out" if t.startswith(("O", "OFS")) and not t.startswith("OVR") else \
            " ar-tagc--q" if t.startswith(("Q", "D")) else ""
        short = t.split(MID)[0]
        out.append(f' <span class="ar-tagc{k}" data-short="{clean(short)}" title="{clean(t)}">{clean(t)}</span>')
    return "".join(out)


def _move_text(r: dict) -> str:
    o = [f'<span><span class="ar-ad">+ {clean(r["add"]["name"])}</span>{_tagc(r["add"])}']
    for x in r["lines"]:
        k = "ar-il" if x["kind"] == "il" else "ar-dr"
        o.append(f' <span class="{k}">{clean(x["sign"])} {clean(x["name"])}</span>')
    o.append("</span>")
    return "".join(o)


TILE = "lh-kpi lh-kpi--nested ar-tile"                                 # rule A.4: the nested tile


def _tag(r: dict) -> str:
    """GG1: "2-week pickup": the realistic plan cuts the new player inside the grid."""
    return f'<span class="ar-pick">{clean(r["tag"])}</span>' if r.get("tag") else ""


_DIR = {"up": "ar-up", "down": "ar-down"}


def _tile_keys(tiles: list) -> list:
    """[(compare's key, the value printed)] for each number the tiles print: "pts", "win12", "title"."""
    out = []
    for t in tiles:
        out += [("win" + x["label"].split(" ")[1], x) for x in t["rows"]] if t.get("rows") else \
            [({"Proj points": "pts", "Title odds": "title"}[t["label"]], t)]
    return out


def _tiles(tiles: list, cost: list, key: str = "") -> str:
    o = ['<div class="ar-mini">']
    for t in tiles:
        d = {"up": "ar-up", "down": "ar-down"}.get(t.get("dir"), "")
        if t.get("rows"):
            val = ('<span class="ar-tw">' + "".join(
                f'<span>{clean(r["label"])}</span><b data-ar-t="win{clean(r["label"].split(" ")[-1])}" class="{ {"up": "ar-up", "down": "ar-down"}.get(r["dir"], "")}">'
                f'{clean(r["value"])}</b>' for r in t["rows"]) + "</span>")
        else:
            val = f'<b data-ar-t="pts" class="{d}">{clean(t["value"])}</b>' if t["label"] == "Proj points" else \
                f'<b class="{d}">{clean(t["value"])}</b>'
        o.append(f'<div class="{TILE}"><span class="lh-label">{clean(t["label"])}'
                 + (tip_html(f"ar-tile-{clean(key)}", *tip(t["tip"])) if t.get("tip") else "") + f"</span>{val}</div>")
    o.append(f'<div class="{TILE}"><span class="lh-label">The cost</span>'
             + "".join(f"<span>{clean(c)}</span>" for c in cost) + "</div></div>")
    return "".join(o)


def _row(r: dict, show_pin: bool = True) -> str:
    o = [f'<div class="ar-row"><button type="button" class="ar-mv" data-ar-mv="{clean(r["id"])}" aria-expanded="false">'
         f'<span class="ar-k">{clean(r["rank"])}</span><span class="ar-p">{_move_text(r)}{_tag(r)}'
         + "".join(f'<em class="ar-iline">{clean(x)}</em>' for x in r.get("il") or [])     # AP1: the plan in words
         + f'<em>{clean(r["why"])}</em>'
         + (f'<em>{clean(r["risk"])}</em>' if r.get("risk") else "")
         + f'</span><span class="ar-v">{clean(r["value"])}<em>{clean(r["label"])}</em></span></button>']
    if show_pin:
        o.append('<div class="ar-tools">'
                 f'<button type="button" class="ar-pin" data-ar-pin="{clean(r["id"])}" aria-pressed="false" hidden>'
                 "Pin to compare</button></div>")
    o.append("</div>")
    return "".join(o)


def _pack_row(r: dict) -> str:
    """AR4: a package -- one line per move, its IL lines, the why line and
    the weak last add; the value right. Opens the package's one grid."""
    o = [f'<div class="ar-row"><button type="button" class="ar-mv" data-ar-mv="{clean(r["id"])}" aria-expanded="false">'
         f'<span class="ar-k">{clean(r["rank"])}</span><span class="ar-p">']
    for x in r["moves"]:
        o.append(f'<span class="ar-pl">{_move_text(x)}</span>')
    o.append(_tag(r))
    for line in r.get("il") or []:
        o.append(f'<em class="ar-iline">{clean(line)}</em>')
    o.append(f'<em>{clean(r["why"])}</em>' + (f'<em class="ar-weak">{clean(r["weak"])}</em>' if r.get("weak") else "")
             + f'</span><span class="ar-v">{clean(r["value"])}<em>{clean(r["label"])}</em></span></button>'
             '<div class="ar-tools">'
             f'<button type="button" class="ar-pin" data-ar-pin="{clean(r["id"])}" aria-pressed="false" hidden>'
             "Pin to compare</button></div></div>")
    return "".join(o)


def _packs_html(p: dict, m: str) -> str:
    """AR4: the selector, its line for a count past the adds left, and each
    count's list (1: the single moves, rendered by the caller)."""
    pk = p["packs"]
    o = ['<div class="ar-ks" role="group" aria-label="Adds to use"><span class="lh-label">Adds to use</span>'
         + tip_html(f"ar-k-tip-{clean(m)}-{clean(p['key'])}", *tip("advice_packages"))]
    for b in pk["buttons"]:
        o.append(f'<button type="button" class="ar-kb" data-ar-k="{int(b["k"])}" aria-pressed="{"true" if b["k"] == 1 else "false"}"'
                 + ("" if b["on"] else f' disabled aria-label="{clean(b["off"])}"') + f'>{int(b["k"])}</button>')
    o.append("</div>")
    off = next((b["off"] for b in pk["buttons"] if not b["on"]), "")
    if off:
        o.append(f'<p class="ar-line">{clean(off)}</p>')
    return "".join(o)


def _cmp_json(cmp: dict, roster: str) -> str:
    return clean(json.dumps(dict(cmp, roster=roster), separators=(",", ":")))


def _states_data(mv: dict) -> list:
    """GG1: per choice, [{what: [its text, its class, its number]}, the notes]: the tiles' values ("pts", "win12") and
    compare's rows, where they differ from the default's."""
    def values(s):
        out = {r["k"]: [r["text"], "", r["v"]] for r in s["cmp"]["rows"]}
        for k, x in _tile_keys(s["tiles"]):
            if k not in out or out[k][0] != x["value"]:
                raise ValueError(f"a tile and compare print two numbers for {k}")
            out[k][1] = _DIR.get(x.get("dir"), "")
        return out
    first = values(mv["states"][0])
    return [[{k: v for k, v in values(s).items() if v != first[k]}, s["notes"]] for s in mv["states"]]


def _card_links(mv: dict) -> str:
    return (f'<p class="ar-cards">Cards: {" &middot; ".join(_name(p) for p in mv["players"])}</p>'
            if mv.get("players") else "")


PART_ROOM = 56_000              # a lazy part is capped at 60,000 bytes as served (publish.LAZY_CAP_BYTES): past it no hub


def team_html(tv: dict, mark_of) -> str:
    """One team's Advice page (lazy part when published), the managers' names in their colors (NB3). GG1: with too many
    choices to fit the part (do_nothing.TEAM_STATES keeps it well under), the moves keep their default grid and the
    page says the choices are not shown, rather than the hub failing to publish."""
    html = names.paint(_team_html(tv, mark_of), tv.get("mgrs") or {})
    if len(gzip.compress(html.encode("utf-8"), 9)) <= PART_ROOM:
        return html
    moves = {k: dict(mv, states=[dict(mv["states"][0], cards=[])], sub=f"{mv['sub']}. {NO_ROOM}") if mv.get("states")
             and mv["states"][0]["cards"] else mv for k, mv in tv["moves"].items()}
    return names.paint(_team_html(dict(tv, moves=moves), mark_of), tv.get("mgrs") or {})


def _team_html(tv: dict, mark_of) -> str:
    t = tv["teamd"]
    o = ['<div class="ar-top"><span class="ar-who">' + mark_of(t) + f'<span class="v2-minw"><b>{clean(t["team"])}</b><span class="lh-sub">'
         f'{clean(t["manager"])}</span></span></span>'
         '<label class="ar-sw"><select data-ar-other aria-label="Other teams"><option value="" selected>Other teams '
         '▾</option>' + "".join(f'<option value="{clean(x["m"])}">{clean(x["m"])}</option>'
                                     for x in tv["others"]) + "</select></label></div>",
         '<div class="ar-pills">' + "".join(f'<span class="ar-pill">{clean(x)}</span>'
                                            for x in (tv["head"]["adds"], tv["head"]["window"],
                                                      tv["head"].get("priced")) if x) + "</div>"]       # V5
    # the chips and each goal's list first: the answer is the first thing a manager sees (Nick, 11-30)
    o.append('<div class="v2-fchips" role="group" aria-label="Play for">'
             + "".join(f'<button type="button" class="v2-fchip" data-ar-chip="{clean(c["key"])}" '
                       f'aria-pressed="false">{clean(c["chip"])}</button>' for c in tv["chips"]) + "</div>")
    for c in tv["chips"]:
        p = tv["panes"][c["key"]]
        # R4 (rules A.3, A.6): the eyebrow, and how the list is ranked in its InfoTip
        o.append(f'<section class="lh-card v2-gap8" data-ar-pane="{clean(c["key"])}" hidden>'
                 + head_html(p["title"], tip_html(f"ar-t-{clean(tv['m'])}-{clean(c['key'])}", p["title"], p["sub"] + ". " + RANKED_ON)
                             if p["sub"] else "")
                 + (f'<p class="ar-line"><b>{clean(p["vs"])}</b></p>' if p["vs"] else "")
                 + (f'<p class="ar-line">{clean(p["adds"])}</p>' if p.get("adds") else "")
                 + (f'<p class="ar-line"><b>{clean(p["pre"])}</b></p>' if p.get("pre") else ""))
        pk = p.get("packs")
        if pk:
            o.append(_packs_html(p, tv["m"]) + '<div data-ar-kl="1">')
        if p["rows"]:
            # AP1: under "adds to use" as a cap, "1" lists whole plans too
            o.append('<div class="ar-list">' + "".join(_pack_row(r) if "moves" in r else _row(r) for r in p["rows"])
                     + "</div>")
        if p["stop"]:
            o.append(f'<p class="ar-stop">{clean(p["stop"])}</p>')
        if pk:
            o.append("</div>")
            for k, rows in sorted(pk["lists"].items(), key=lambda kv: int(kv[0])):
                note = (pk.get("notes") or {}).get(k)              # Nick 12-25: a smaller plan ranks higher
                o.append(f'<div data-ar-kl="{int(k)}" hidden>'
                         + (f'<p class="ar-line">{clean(note)}</p>' if note else "")
                         + ('<div class="ar-list">' + "".join(_pack_row(r) for r in rows) + "</div>" if rows else
                            f'<p class="ar-stop">{clean(pk["empty"].get(k, ""))}</p>') + "</div>")
        if p["asof"]:
            o.append(f'<span class="lh-sub">{clean(p["asof"])}</span>')
        o.append("</section>")
    # then the grid card: the base grid, each move's grid, its tiles, compare
    # (its legend and how to read A and B on it: the InfoTip, "advice_grid"; rule A.6)
    o.append(f'<section class="lh-card v2-gap8"><div class="lh-sechead"><h2 class="lh-eyebrow" data-ar-gt '
             f'data-base-t="{GRID_T}" data-mv-t="{GRID_T} \u00b7 with the move" data-cmp-t="{GRID_T} \u00b7 A and B">{GRID_T}</h2>'
             + tip_html(f"ar-g-tip-{clean(tv['m'])}", *tip("advice_grid")) + "</div>"
             f'<div data-ar-g="base">{grid_html(tv["grid"], tv["m"] + "-base")}</div>')
    details, alts = Details(), {}
    for mid, mv in tv["moves"].items():
        if mv.get("states"):                       # GG1: only this move, and its choices
            o.append(f'<div data-ar-g="{clean(mid)}" hidden><p class="ar-line"><b>{clean(mv["name"])}</b></p>'
                     f'<p class="ar-line">{clean(mv["sub"])}</p>{states_html(mv, tv["m"] + "-" + mid, mid, details)}</div>')
            if mv["states"][0]["cards"]:
                alts[mid] = dict(alt_data(mv, details), T=_states_data(mv))
        elif mv["grid"]:
            o.append(f'<div data-ar-g="{clean(mid)}" hidden>{grid_html(mv["grid"], tv["m"] + "-" + mid, move=True)}'
                     "</div>")
    for mid, mv in tv["moves"].items():
        if mv.get("states"):
            o.append(f'<div data-ar-d="{clean(mid)}" hidden data-cmp=\'{_cmp_json(mv["cmp"], mv["roster"])}\''
                     + ">"
                     + _tiles(mv["tiles"], mv["cost"], f"{tv['m']}-{mid}") + "<div data-ar-n>"
                     + "".join(f'<p class="ar-notes">{clean(n)}</p>' for n in mv["notes"]) + "</div>"
                     + _card_links(mv) + "</div>")
            continue
        cmp = dict(mv["cmp"], roster=mv["roster"])
        o.append(f'<div data-ar-d="{clean(mid)}" hidden data-cmp=\'{clean(json.dumps(cmp, separators=(",", ":")))}\'>'
                 f'<p class="ar-line"><b>{clean(mv["head"])}</b></p>'
                 + (f'<p class="ar-line">{clean(mv["missing"])}</p>' if mv["missing"] else "")
                 + _tiles(mv["tiles"], mv["cost"])
                 + "".join(f'<p class="ar-notes">{clean(n)}</p>' for n in mv["notes"])
                 + _card_links(mv) + "</div>")
    o.append(f'{alts_html({"D": details.rows, "M": alts})}<div data-ar-cmp hidden data-diff="{clean(DIFF_LINE)}"></div></section>')
    if tv.get("ideas") is not None:               # R2a: the ideas moved to the Trade Center; one line links there
        from urllib.parse import quote as _q
        o.append(f'<section class="lh-card" data-ti-link><a class="lh-link v2-tap" '
                 f'href="#/teams/{clean(_q(tv["m"], safe=""))}/front/trade">{clean(IDEAS_LINK)}&nbsp;&rsaquo;</a>'
                 "</section>")
    if tv.get("scorecard"):                       # V4: under the grid, in the team's lazy part
        o.append(scorecard_html(tv["scorecard"], tv["m"]))
    return "".join(o)


SC_TITLE = "Scorecard"
SC_LEAGUE_HEAD = ("Manager", "Followed", "Followed pts", "Every pick")


def _so_far(sub) -> str:
    """AF1: the small "so far" after a season number still in progress."""
    return f' <em class="ar-sf">{clean(sub)}</em>' if sub else ""


def scorecard_html(sc: dict, m: str) -> str:
    """V4: the team's Advice scorecard (advice_scorecard.team_card's strings):
    the season line, each week's pick (newest first), and the league's four
    season lines. Labels and numbers; the method is in the InfoTip."""
    o = ['<section class="lh-card v2-gap8" data-ar-sc>'
         + head_html(SC_TITLE, tip_html(f"ar-sc-tip-{clean(m)}", *tip("advice_scorecard")))]
    if sc.get("error"):
        o.append(f'<p class="ar-line">{clean(sc["error"])}</p></section>')
        return "".join(o)
    s = sc.get("season")
    if s:
        o.append(f'<p class="ar-line"><b>{clean(s["head"])}</b></p><div class="ar-mini">'
                 + "".join(f'<div class="{TILE}"><span class="lh-label">{clean(t["label"])}</span>'
                           f'<b class="{ {"up": "ar-up", "down": "ar-down"}.get(t["dir"], "")}">{clean(t["value"])}'
                           + _so_far(t.get("sub")) + "</b></div>" for t in s["tiles"]) + "</div>")
    if sc.get("rows"):
        o.append('<div class="ar-sc-rows">')
        for r in sc["rows"]:
            mv = "".join(f' <span class="{ {"add": "ar-ad", "drop": "ar-dr", "il": "ar-il"}[x["kind"]]}">'
                         f'{clean(x["sign"])} {clean(x["name"])}</span>' for x in r["lines"])
            st = f'<b class="{"ar-up" if r["tone"] == "up" else ""}">{clean(r["status"])}</b>'
            pts = {"up": "ar-up", "down": "ar-down"}.get(r["pts_dir"], "")
            o.append(f'<div class="ar-sc-row"><span class="ar-sc-l"><span class="ar-sc-when">{clean(r["when"])}</span>'
                     f'<span>{mv.strip()}</span>{st}' + (f'<em>{clean(r["meta"])}</em>' if r["meta"] else "")
                     + f'</span><span class="ar-v"><span class="{pts}">{clean(r["pts"])}</span>'
                     + (f'<em>{clean(r["pts_sub"])}</em>' if r["pts_sub"] else "") + "</span></div>")
        o.append("</div>")
    elif sc.get("empty"):
        o.append(f'<p class="ar-line">{clean(sc["empty"])}</p>')
    if sc.get("league"):
        o.append('<table class="ar-cmp"><tr>' + "".join(f"<th>{clean(h)}</th>" for h in SC_LEAGUE_HEAD) + "</tr>"
                 + "".join(f'<tr><td>{clean(x["m"])}</td><td>{clean(x["followed"])}</td>'
                           f'<td>{clean(x["pts"])}{_so_far(x.get("pts_sub"))}</td>'
                           f'<td>{clean(x["every"])}</td></tr>' for x in sc["league"]) + "</table>")
    o.append("</section>")
    return "".join(o)


def shell_html(av: dict, mark_of, parts: dict = None) -> str:
    """The Advice segment: the pick line, then one box per team (a lazy part
    when published; inline in the preview). The script shows one."""
    o = ['<div class="ar" data-ar-shell>']
    if av.get("error") or av.get("empty"):
        o.append(f'<section class="lh-card"><p class="ar-stop">{clean(av["error"] or av["empty"])}</p></section></div>')
        return "".join(o)
    o.append(f'<p class="ar-pickline" data-ar-pickline>{clean(av["pick_line"])}</p>')
    for i, m in enumerate(av["order"]):
        tv = av["teams"][m]
        ref = (parts or {}).get(m)
        attrs = f' data-ar-team="{clean(m)}" data-ar-default="{clean(tv["default"])}"' + ("" if i == 0 else " hidden")
        if ref:
            o.append(f'<div class="ar"{attrs} data-part=\'{clean(json.dumps(ref, separators=(",", ":")))}\'></div>')
        else:
            o.append(f'<div class="ar"{attrs}>{team_html(tv, mark_of)}</div>')
    # no page foot: each goal's list carries its own priced-at line (the foot repeated it; Nick, 11-30)
    o.append("</div>")
    return "".join(o)
