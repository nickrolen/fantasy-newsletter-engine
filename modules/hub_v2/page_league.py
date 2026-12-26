"""
hub_v2/page_league.py -- the new hub's League tab (4c4): Standings . Money (MV1) .
History . Awards . Archive, printed from the view model (view.league, view.league_
history), which carries payload strings only (modules/hub_v2/league.py made
them).

THE PAGE DISPLAYS. Every number is a payload string through clean(). The
script switches segments, chips and the draft's season, opens a head-to-head
cell's seasons, and (publish mode) loads a History chip's encrypted file the
first time it opens. It computes nothing.

HISTORY IS LAZY (4c4 s.2): each chip's HTML is rendered at build time
(chip_html). The plaintext preview embeds it (a <template> per chip); the
published page carries only each chip's encrypted file and key (in the
encrypted page), and HUB.part fetches and opens it on the chip's first tap.
AWARDS ARE LAZY TOO (4c5): the whole segment (the races and Player of the
Week, awards_html) is one more part, opened on the segment's first show.
MONEY TOO (MV1): League > Money (page_money.money_html) is one more part.

CSS rules: tokens only (var(--...)); no hex colour, no px literal.
"""

from __future__ import annotations

import json

from . import names, page_money
from .page_stats import _rk                          # rule A.8: the hub's one rank badge
from .text import clean, colh_btn

TAP_CLASSES = ("v2-lg-cell", "v2-lg-why", "v2-lg-game", "v2-lg-issue", "v2-lg-sum", "v2-lg-tile",
               "v2-gr-sum", "v2-gr-nums", "v2-rb-go", "v2-rb-more") \
    + page_money.TAP_CLASSES
PARTS = ("awards", "money")             # League's lazy segments beside History's chips (4c5; MV1)
DOT = " &middot; "

CSS = """
.v2-lg-pane{display:flex;flex-direction:column;gap:var(--space-20)}
.lh-seg[data-seg="league"]{grid-auto-columns:auto;overflow-x:auto;scrollbar-width:none}
.lh-seg[data-seg="league"] button{padding:0 var(--space-4)}
.v2-lg-team{display:flex;align-items:center;gap:var(--space-8);min-width:0;text-decoration:none;color:var(--ink)}
.v2-lg-team b{font-size:var(--type-row-size);font-weight:800;display:block;overflow-wrap:break-word}
.v2-lg-rank{position:relative;flex:none;min-width:var(--space-32);white-space:nowrap}
.v2-lg-rank .v2-ts-rk{margin-left:0}
.v2-lg-tie{position:absolute;right:calc(-1 * var(--space-2));top:calc(-1 * var(--space-6));font-size:var(--type-small-size);font-weight:800;color:var(--ink-3)}
.v2-lg-st td{vertical-align:middle;white-space:nowrap}
.v2-lg-st td:first-child{text-align:left;white-space:normal}
.v2-lg-st th:first-child,.v2-lg-st td:first-child{padding-left:var(--space-10)}
.v2-lg-st .v2-lg-team{gap:var(--space-6)}
.v2-lg-st .lh-sub{font-size:var(--type-small-size)}
.v2-lg-blk{display:block}
.v2-lg-odds{display:flex;flex-direction:column;align-items:flex-end;gap:var(--space-2)}
.v2-lg-odds b{font-weight:800}
.v2-lg-wk{display:flex;flex-direction:column;gap:var(--space-4);padding-top:var(--space-10)}
.v2-lg-wk:first-of-type{padding-top:0}
.v2-lg-wk[hidden]{display:none}
.v2-lg-tbd{background:var(--surface-sunken);color:var(--ink-3)}
.v2-lg-wkh{display:flex;align-items:baseline;justify-content:space-between;gap:var(--space-8)}
.v2-lg-row{display:grid;grid-template-columns:var(--space-24) minmax(0,1fr) auto;column-gap:var(--space-10);align-items:center;min-height:var(--row-min);border-top:var(--hairline) solid var(--line-soft);padding:var(--space-6) 0}
.v2-lg-row:first-child{border-top:0}
.v2-lg-right{display:flex;flex-direction:column;align-items:flex-end;gap:var(--space-2);text-align:right;white-space:nowrap}
.v2-lg-val{font-family:var(--font-display);font-size:var(--type-display-sm-size);font-weight:700;font-variant-numeric:tabular-nums}
.v2-lg-wkn{font-size:var(--type-small-size);font-weight:800;color:var(--ink-3);text-transform:uppercase;letter-spacing:var(--type-label-ls)}
.v2-lg-soon{font-size:var(--type-body-size);color:var(--ink-2)}
.v2-lg-issue{all:unset;box-sizing:border-box;cursor:pointer;width:100%;display:grid;grid-template-columns:var(--space-32) minmax(0,1fr) auto;column-gap:var(--space-10);align-items:center;min-height:var(--row-min);border-top:var(--hairline) solid var(--line-soft);padding:var(--space-6) 0}
.v2-lg-issue:first-child{border-top:0}
.v2-lg-issue:focus-visible{outline:var(--hairline) solid var(--accent)}
.v2-lg-issue:disabled{opacity:.6}
.v2-lg-iwk{font-family:var(--font-display);font-size:var(--type-display-sm-size);font-weight:700;text-align:center}
.v2-lg-chips{display:flex;gap:var(--space-6);overflow-x:auto;scrollbar-width:none}
.v2-lg-chips .v2-fchip{flex:none}
.v2-lg-hist{display:flex;flex-direction:column;gap:var(--space-20)}
.v2-lg-champ{display:grid;grid-template-columns:var(--space-32) minmax(0,1fr);column-gap:var(--space-10);align-items:start;min-height:var(--row-min);border-top:var(--hairline) solid var(--line-soft);padding:var(--space-8) 0}
.v2-lg-champ:first-child{border-top:0}
.v2-lg-season{font-family:var(--font-display);font-size:var(--type-display-row-size);font-weight:700;font-variant-numeric:tabular-nums}
.v2-lg-line{font-size:var(--type-meta-size);color:var(--ink-2);overflow-wrap:anywhere}
.v2-lg-line b{color:var(--ink);font-weight:800}
.v2-lg-h2h{display:grid;grid-template-columns:var(--tap-min) repeat(var(--n),minmax(0,1fr));gap:var(--space-4);align-items:center}
.v2-lg-hh{font-size:var(--type-small-size);font-weight:800;color:var(--ink-3);text-align:center;display:flex;justify-content:center}
.v2-lg-cell{all:unset;box-sizing:border-box;cursor:pointer;min-height:var(--tap-min);display:flex;align-items:center;justify-content:center;border-radius:var(--radius-6);background:var(--surface-subtle);font-size:var(--type-meta-size);font-weight:800;color:var(--ink);font-variant-numeric:tabular-nums}
.v2-lg-cell[aria-expanded="true"]{box-shadow:0 0 0 var(--hairline) var(--ink-strong)}
.v2-lg-cell:focus-visible{outline:var(--hairline) solid var(--accent)}
.v2-lg-diag{min-height:var(--tap-min);display:flex;align-items:center;justify-content:center;color:var(--ink-3);font-size:var(--type-meta-size)}
.v2-lg-pair{display:flex;flex-direction:column;gap:var(--space-4);padding-top:var(--space-10);border-top:var(--hairline) solid var(--line-soft)}
.v2-lg-pl{display:grid;grid-template-columns:var(--space-32) minmax(0,1fr);column-gap:var(--space-10);font-size:var(--type-meta-size);color:var(--ink-2)}
.v2-lg-pl span:first-child{font-weight:800;color:var(--ink);white-space:nowrap}
.v2-lg-tiles .lh-kpi{text-align:left}
.v2-lg-tile{all:unset;box-sizing:border-box;cursor:pointer;display:flex;flex-direction:column;gap:var(--space-2);min-height:var(--tap-min)}
.v2-lg-group{display:flex;flex-direction:column;gap:var(--space-6)}
.v2-lg-group details{border-top:var(--hairline) solid var(--line-soft)}
.v2-lg-group details:first-of-type{border-top:0}
.v2-lg-sum{cursor:pointer;min-height:var(--tap-min);display:flex;align-items:center;justify-content:space-between;gap:var(--space-8);font-size:var(--type-row-size);font-weight:800;color:var(--ink);list-style:none}
.v2-lg-sum::-webkit-details-marker{display:none}
.v2-lg-sum span:last-child{font-size:var(--type-meta-size);font-weight:700;color:var(--ink-2);white-space:nowrap}
.v2-lg-rec{display:grid;grid-template-columns:var(--space-20) minmax(0,1fr) auto;column-gap:var(--space-8);align-items:center;min-height:var(--row-min);border-top:var(--hairline) solid var(--line-soft)}
.v2-lg-rec .v2-lg-who{display:flex;flex-direction:column;min-width:0;font-size:var(--type-body-size);overflow-wrap:anywhere}
.v2-rb{display:flex;flex-direction:column;gap:var(--space-20);min-width:0}
.lh-seg[data-seg="records"]{grid-auto-columns:auto;overflow-x:auto;scrollbar-width:none}
.lh-seg[data-seg="records"]::-webkit-scrollbar{display:none}
.v2-rb-hit{background:var(--surface-sunken);box-shadow:inset var(--space-4) 0 0 var(--accent)}
.lh-seg[data-seg="records"] button{padding:0 var(--space-4)}
.v2-rb-sum{cursor:pointer;min-height:var(--tap-min);display:grid;grid-template-columns:minmax(0,1fr) auto;column-gap:var(--space-10);align-items:center;padding:var(--space-8) 0;list-style:none}
.v2-rb-sum::-webkit-details-marker{display:none}
.v2-rb-sum:focus-visible{outline:var(--hairline) solid var(--accent)}
.v2-rb-main{display:flex;flex-direction:column;gap:var(--space-2);min-width:0;overflow-wrap:anywhere}
.v2-rb-main b{font-size:var(--type-row-size);font-weight:800;color:var(--ink)}
.v2-rb-new{display:inline-block;margin-left:var(--space-6);padding:0 var(--space-6);border-radius:var(--radius-pill);background:var(--accent);color:var(--surface);font-size:var(--type-small-size);font-weight:800;text-transform:uppercase;white-space:nowrap}
.v2-rb-go{all:unset;box-sizing:border-box;cursor:pointer;width:100%;min-height:var(--tap-min);display:grid;grid-template-columns:calc(var(--space-32) * 2) minmax(0,1fr) auto;column-gap:var(--space-10);align-items:center;padding:var(--space-8) 0;border-top:var(--hairline) solid var(--line-soft)}
.v2-rb-go:first-child{border-top:0}
[data-rbrest] .v2-rb-go:first-child{border-top:var(--hairline) solid var(--line-soft)}
.v2-rb-go:focus-visible{outline:var(--hairline) solid var(--accent)}
.v2-rb-badge{justify-self:start;padding:var(--space-2) var(--space-6);border-radius:var(--radius-6);background:var(--surface-sunken);color:var(--ink-2);font-size:var(--type-small-size);font-weight:800;text-align:center}
.v2-rb-badge--first{background:var(--accent);color:var(--surface)}
.v2-rb-more{all:unset;box-sizing:border-box;cursor:pointer;min-height:var(--tap-min);display:flex;align-items:center;justify-content:center;font-size:var(--type-meta-size);font-weight:800;color:var(--accent)}
.v2-rb-more[hidden]{display:none}
.v2-rb-more:focus-visible{outline:var(--hairline) solid var(--accent)}
.v2-lg-n{font-size:var(--type-small-size);font-weight:800;color:var(--ink-3);text-align:center}
.v2-lg-game{all:unset;box-sizing:border-box;cursor:pointer;min-height:var(--tap-min);min-width:var(--tap-min);display:inline-flex;align-items:center;justify-content:flex-end;gap:var(--space-4)}
.v2-lg-game[aria-expanded="true"] .v2-lg-val{text-decoration:underline}
.v2-lg-dsel{display:flex;flex-wrap:wrap;gap:var(--space-8);align-items:center}
.v2-lg-dr td{vertical-align:middle}
.v2-lg-dr td:nth-child(2),.v2-lg-dr th:nth-child(2){text-align:left;max-width:44vw}
.v2-lg-k{font-size:var(--type-small-size);font-weight:800;color:var(--ink-3);margin-left:var(--space-4)}
.v2-lg-dr--team td:first-child{text-align:left;max-width:52vw}
.v2-lg-dr--team td:nth-child(2),.v2-lg-dr--team th:nth-child(2){text-align:right;max-width:none}
.v2-lg-dr--team th:first-child{text-align:left}
.v2-lg-dteam th{text-align:left;padding-top:var(--space-8)}
.v2-lg-why{all:unset;box-sizing:border-box;cursor:pointer;min-height:var(--tap-min);min-width:var(--tap-min);display:inline-flex;align-items:center;justify-content:flex-end;color:var(--ink-3);text-decoration:underline dotted var(--axis-strong)}
.v2-lg-why[aria-expanded="true"]{color:var(--ink)}
.v2-lg-chg{font-size:var(--type-small-size);font-weight:700;margin-left:var(--space-2)}
.v2-lg-chg--up{color:var(--up)}.v2-lg-chg--down{color:var(--down)}.v2-lg-chg--flat{color:var(--ink-3)}
.v2-lg-ti{display:inline-flex;align-items:center;gap:var(--space-4);min-width:0}
.v2-lg-dg .v2-sticky{position:sticky;left:0;z-index:1;background:var(--surface);text-align:left;white-space:normal;min-width:calc(var(--tap-min) * 3);max-width:calc(var(--tap-min) * 3.5);overflow-wrap:break-word}
.v2-lg-dg th.v2-sticky{background:var(--surface-subtle)}
.v2-lg-dg td,.v2-lg-dg th{padding-left:var(--space-8);padding-right:var(--space-8);white-space:nowrap}
.v2-lg-dg .v2-sticky{padding-left:var(--space-14)}
.v2-lg-dg td{vertical-align:middle}
.v2-lg-dg th small{display:block;font-weight:600;letter-spacing:0;text-transform:none}
.v2-lg-pk{display:block;font-size:var(--type-small-size);font-weight:800;color:var(--ink-3)}
.v2-lg-dg .v2-sticky .lh-chip{margin-top:var(--space-2)}
.v2-bx-gr.v2-gr{min-width:var(--space-32);padding:var(--space-4) var(--space-6);font-size:var(--type-body-size)}
.v2-bx-gr.v2-gr--big{min-width:var(--tap-min);padding:var(--space-8) var(--space-6);font-size:var(--type-display-sm-size);line-height:1.1}
.v2-gr-row{border-top:var(--hairline) solid var(--line-soft)}
.v2-gr-sum{list-style:none;cursor:pointer;display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:var(--space-10);align-items:center;min-height:var(--tap-min);padding:var(--space-8) 0}
.v2-gr-sum::-webkit-details-marker,.v2-gr-nums::-webkit-details-marker{display:none}
.v2-gr-who{display:flex;flex-direction:column;align-items:flex-start;gap:var(--space-4);min-width:0}
.v2-gr-go{font-size:var(--type-display-sm-size);color:var(--accent)}
[open]>.v2-gr-sum .v2-gr-go{transform:rotate(90deg)}
.v2-gr-why{margin:0;font-size:var(--type-body-size);color:var(--ink-2);line-height:var(--type-body-lh);overflow-wrap:anywhere}
.v2-gr-chips{display:flex;flex-wrap:wrap;gap:var(--space-6);padding-bottom:var(--space-10)}
.v2-gr-chip{background:var(--surface-sunken);border-radius:var(--radius-pill);padding:var(--space-4) var(--space-10);font-size:var(--type-meta-size);font-weight:700;color:var(--ink-2);overflow-wrap:anywhere}
.v2-gr-nums{list-style:none;display:inline-flex;align-items:center;min-height:var(--tap-min);font-size:var(--type-meta-size);font-weight:700;color:var(--accent);cursor:pointer}
.v2-lg-side{display:flex;flex-direction:column;gap:var(--space-6);border-top:var(--hairline) solid var(--line-soft);padding-top:var(--space-10)}
.v2-lg-sideh{display:flex;align-items:center;gap:var(--space-10)}
.v2-lg-got{font-size:var(--type-row-size);font-weight:700;color:var(--ink);overflow-wrap:anywhere}
.v2-lg-trades{display:flex;flex-direction:column;gap:var(--space-14)}
.v2-lg-eng{margin:0;text-align:center}
.v2-lg-load{font-size:var(--type-body-size);color:var(--ink-2)}
.v2-aw-status{margin:0}
.v2-aw-lead{font-size:var(--type-body-size);font-weight:800;color:var(--ink)}
.v2-aw-shown{font-size:var(--type-meta-size);color:var(--ink-2);overflow-wrap:anywhere}
.v2-aw-side{font-size:var(--type-meta-size);color:var(--ink-2);overflow-wrap:anywhere}
.v2-aw-side b{color:var(--ink);font-weight:800}
.v2-aw-err{font-size:var(--type-body-size);color:var(--ink-2)}
.v2-aw-odds{font-size:var(--type-meta-size);font-weight:800;color:var(--ink)}
.v2-aw-oddsh{border-top:var(--hairline) solid var(--line-soft);padding-top:var(--space-8)}
.v2-aw-oth{display:flex;flex-wrap:wrap;align-items:center;gap:var(--space-6);font-size:var(--type-meta-size);color:var(--ink-2)}
.v2-aw-oth b{color:var(--ink);font-weight:800}
.v2-aw-past{display:grid;grid-template-columns:max-content minmax(0,1fr) auto;column-gap:var(--space-10);align-items:center;min-height:var(--row-min);border-top:var(--hairline) solid var(--line-soft);padding:var(--space-6) 0}
.v2-aw-past:first-of-type{border-top:0}
.v2-tro{font-variant-numeric:tabular-nums}
.v2-tro td,.v2-tro th{text-align:center}
.v2-tro td:first-child,.v2-tro th:first-child{text-align:left}
.v2-tro .v2-tro-apart{color:var(--ink-3)}
.v2-tro-n{all:unset;position:relative;box-sizing:border-box;cursor:pointer;min-width:var(--tap-min);min-height:var(--tap-min);display:inline-flex;align-items:center;justify-content:center;font-weight:800;color:var(--ink)}
.v2-tro-apart .v2-tro-n{font-weight:400;color:var(--ink-3)}
.v2-tro-z{color:var(--ink-3)}
.v2-mg-past{display:grid;grid-template-columns:max-content minmax(0,1fr) auto;column-gap:var(--space-10);align-items:center;min-height:var(--row-min);border-top:var(--hairline) solid var(--line-soft);padding:var(--space-6) 0}
""" + names.CSS                                     # NB3: a manager's name on a dark background, for the whole page

JS = r"""
// 4c4: the League tab -- the History chips (a chip's encrypted file is
// fetched and opened on its first tap in publish mode), head-to-head's phase
// and a cell's seasons, the draft's season. Nothing computed.
var LG={chip:'champions'};
function lgPart(pane){
  if(pane.getAttribute('data-loaded')==='1'){return Promise.resolve();}
  var key=pane.getAttribute('data-lhchip-of')||pane.getAttribute('data-lhpart-of');
  var tpl=document.getElementById('v2-lg-'+key);
  if(tpl){pane.innerHTML=tpl.innerHTML;pane.setAttribute('data-loaded','1');return Promise.resolve();}
  var ref=pane.getAttribute('data-part');
  if(!ref||!window.HUB||!window.HUB.part){return Promise.resolve();}
  if(pane._lgp){return pane._lgp;}               // 5d1: one fetch per part, however many ask
  return pane._lgp=window.HUB.part(JSON.parse(ref)).then(function(p){pane.innerHTML=p.html;pane.setAttribute('data-loaded','1');},
    function(err){if(err&&err.message==='gone'){movedBox();}
      pane._lgp=null;var e=pane.querySelector('.v2-lg-load');if(e){e.textContent='This part of the League could not be opened.';}});
}
function lgChip(key){
  LG.chip=key;
  var bs=document.querySelectorAll('[data-lhchip]');
  for(var i=0;i<bs.length;i++){var sel=bs[i].getAttribute('data-lhchip')===key;bs[i].setAttribute('aria-pressed',String(sel));if(sel){mid(bs[i]);}}
  var ps=document.querySelectorAll('[data-lhchip-of]'),want=null;
  for(var j=0;j<ps.length;j++){var on=ps[j].getAttribute('data-lhchip-of')===key;ps[j].hidden=!on;if(on){want=ps[j];}}
  return want?lgPart(want):Promise.resolve();
}
function lgPhase(ph){
  var bs=document.querySelectorAll('[data-lhphase]');
  for(var i=0;i<bs.length;i++){bs[i].setAttribute('aria-pressed',String(bs[i].getAttribute('data-lhphase')===ph));}
  var gs=document.querySelectorAll('[data-lhphase-of]');
  for(var j=0;j<gs.length;j++){gs[j].hidden=gs[j].getAttribute('data-lhphase-of')!==ph;}
}
function lgPair(key){
  var cs=document.querySelectorAll('[data-lhpair]');
  for(var i=0;i<cs.length;i++){cs[i].setAttribute('aria-expanded',String(cs[i].getAttribute('data-lhpair')===key));}
  var ps=document.querySelectorAll('[data-lhpair-of]');
  for(var j=0;j<ps.length;j++){ps[j].hidden=ps[j].getAttribute('data-lhpair-of')!==key;}
}
function lgAwView(key,v){
  var bs=document.querySelectorAll('[data-awview^="'+key+'|"]');
  for(var i=0;i<bs.length;i++){bs[i].setAttribute('aria-pressed',String(bs[i].getAttribute('data-awview')===key+'|'+v));}
  var gs=document.querySelectorAll('[data-awview-of^="'+key+'|"]');
  for(var j=0;j<gs.length;j++){gs[j].hidden=gs[j].getAttribute('data-awview-of')!==key+'|'+v;}
}
// 5d1 s.8: a season picker (data-spick) over its panes (data-spick-of); a
// published past season is a part, opened when picked
function spick(key,season){
  var sel=document.querySelector('[data-spick="'+key+'"]');if(!sel){return;}
  var ok=false;for(var i=0;i<sel.options.length;i++){if(sel.options[i].value===season){ok=true;}}
  if(!season||!ok){season=sel.options[sel.selectedIndex>=0?sel.selectedIndex:0].value;
    for(var d=0;d<sel.options.length;d++){if(sel.options[d].defaultSelected){season=sel.options[d].value;}}}
  sel.value=season;
  var ps=document.querySelectorAll('[data-spick-of^="'+key+'|"]');
  for(var j=0;j<ps.length;j++){var on=ps[j].getAttribute('data-spick-of')===key+'|'+season;ps[j].hidden=!on;
    if(on&&ps[j].getAttribute('data-part')){lgPart(ps[j]);}}
}
// RK1: the record book's sections; the one showing is kept in the route (#/league/history/records/<section>)
function rbSec(key){
  var seg=document.querySelector('.lh-seg[data-seg="records"]');if(!seg||!key){return;}
  if(!seg.querySelector('button[data-pane="'+key+'"]')){return;}
  seen['records']=key;pick(seg,key);
}
// one record's top ten, opened and in view; n: a row to mark (a player card's record, Nick 12-26)
function rbOpen(key,n){
  var d=[].filter.call(document.querySelectorAll('details[data-rblist]'),function(x){return x.getAttribute('data-rblist')===key;})[0];
  if(!d){return;}d.open=true;
  document.querySelectorAll('.v2-rb-hit').forEach(function(x){x.classList.remove('v2-rb-hit');});
  var r=n&&d.querySelectorAll('.v2-lg-rec')[n-1];if(r){r.classList.add('v2-rb-hit');}
  if(d.scrollIntoView){(r||d).scrollIntoView({block:'center'});}
}
function rbRoute(key){try{history.replaceState(history.state,'','#/league/history/records/'+key);}catch(x){}}
document.addEventListener('click',function(e){
  if(!e.target.closest){return;}
  var t=e.target.closest('.lh-seg[data-seg="records"] button[data-pane]');
  if(t){rbRoute(t.getAttribute('data-pane'));return;}
  t=e.target.closest('[data-rbmore]');
  if(t){var rest=t.parentNode.querySelector('[data-rbrest]');if(rest){rest.hidden=false;}t.hidden=true;return;}
  t=e.target.closest('[data-rbgo]');
  if(t){var go=t.getAttribute('data-rbgo').split('|');rbSec(go[0]);rbRoute(go[0]);rbOpen(go[1]);}
});
function lgDraft(season){spick('draft',season);}
// 5b: the title-odds chart (an encrypted part when published), opened when
// League > Standings is on screen
// HL1: its Title / Playoffs / Cup toggle: each race a part of its own, opened when its pane shows
function lgOdds(){
  var ps=document.querySelectorAll('[data-lhpart-of^="odds"]');
  for(var i=0;i<ps.length;i++){if(!ps[i].closest('[hidden]')){lgPart(ps[i]).then(lgHlApply);}}
  var f=document.querySelector('[data-lhpart-of="finish"]');   // 12-08: the finish card under it
  if(f&&!f.closest('[hidden]')){lgPart(f);}
}
window.lgOdds=lgOdds;
// 5d1 s.4: #/league/standings?hl=<manager> -- the chart opens with his line
// highlighted and the others dimmed; a tap on the chart (or another line)
// clears it, and the route with it, so the back button works
var LGHL='';
function lgHlApply(){
  var ss=document.querySelectorAll('[data-section="title-odds"] svg.lh-chart');
  for(var s=0;s<ss.length;s++){
    ss[s].classList.toggle('v2-hl',!!LGHL);
    var gs=ss[s].querySelectorAll('[data-m]');
    for(var i=0;i<gs.length;i++){gs[i].classList.toggle('v2-hl-on',!!LGHL&&gs[i].getAttribute('data-m')===LGHL);}
  }
}
window.lgHl=function(m){
  LGHL=m||'';
  var sg=document.querySelector('.lh-seg[data-seg="odds"]');
  if(LGHL&&sg){seen['odds']='title';pick(sg,'title');}        // a team's title odds open the title's chart
  var p=document.querySelector('[data-lhpart-of="odds"]');
  var go=function(){lgHlApply();if(LGHL){var sec=document.querySelector('[data-section="title-odds"]');
    if(sec&&sec.scrollIntoView){sec.scrollIntoView({block:'start'});}}};
  if(p&&!p.closest('[hidden]')){lgPart(p).then(go);}else{go();}
};
document.addEventListener('click',function(e){
  if(!LGHL||!e.target.closest){return;}
  if(e.target.closest('[data-section="title-odds"] svg.lh-chart')){
    LGHL='';lgHlApply();
    try{history.replaceState(null,'','#/league/standings');}catch(x){}
  }
});
// #/league/<segment>[/<chip>[/<a>/<b> | /<season>]]
window.lgRoute=function(parts){
  var seg=document.querySelector('.lh-seg[data-seg="league"]');
  var s=parts[0]||'standings';seen['league']=s;if(seg){pick(seg,s);}
  var q=window.routeQ||{};
  if(s==='awards'){var ap=document.querySelector('[data-lhpart-of="awards"]');
    if(ap){lgPart(ap).then(function(){spick('potw',parts[1]==='potw'?(q.s||''):'');
      if(parts[1]){var sec=document.querySelector('[data-award="'+parts[1]+'"]')||
        document.querySelector('[data-section="'+parts[1]+'"]');
      if(sec&&sec.scrollIntoView){sec.scrollIntoView();}}});}return;}
  if(s!=='history'){var lp=document.querySelector('[data-lhpart-of="'+s+'"]');if(lp){lgPart(lp);}return;}
  var c=parts[1]||LG.chip;
  lgChip(c).then(function(){
    if(c==='h2h'&&parts.length>3){lgPair(decodeURIComponent(parts[2])+'|'+decodeURIComponent(parts[3]));}
    if(c==='draft'){spick('draft',parts[2]?decodeURIComponent(parts[2]):(q.s||''));}
    if(c==='trades'){spick('trades',q.s||'');}
    if(c==='records'){rbSec(parts[2]?decodeURIComponent(parts[2]):(seen['records']||''));if(parts[3]){rbOpen(parts[3],parts[4]);}}
  });
};
document.addEventListener('click',function(e){
  var t=e.target.closest('.lh-seg[data-seg="league"] button[data-pane="history"]');
  if(t){setTimeout(function(){lgChip(LG.chip);},0);}
  t=e.target.closest('.lh-seg[data-seg="league"] button[data-pane="standings"],.lh-seg[data-seg="odds"] button');
  if(t){setTimeout(lgOdds,0);}
  t=e.target.closest('.lh-seg[data-seg="league"] button[data-pane]');
  if(t){var pn=t.getAttribute('data-pane');setTimeout(function(){var ap=document.querySelector('[data-lhpart-of="'+pn+'"]');if(ap){lgPart(ap);}},0);}
  t=e.target.closest('[data-lhchip]');
  if(t){lgChip(t.getAttribute('data-lhchip'));return;}
  t=e.target.closest('[data-lhphase]');
  if(t){lgPhase(t.getAttribute('data-lhphase'));return;}
  t=e.target.closest('[data-awview]');
  if(t){var av=t.getAttribute('data-awview').split('|');lgAwView(av[0],av[1]);return;}
  t=e.target.closest('[data-lhpair]');
  if(t){var k=t.getAttribute('data-lhpair');lgPair(t.getAttribute('aria-expanded')==='true'?'':k);return;}
});
document.addEventListener('change',function(e){
  var t=e.target;
  if(t.matches&&t.matches('[data-pwk]')){                   // 12-02: Power rankings, one week at a time
    var ws=document.querySelectorAll('[data-pwk-of]');
    for(var i=0;i<ws.length;i++){ws[i].hidden=ws[i].getAttribute('data-pwk-of')!==t.value;}
    return;}
  if(t.matches&&t.matches('[data-spick]')){                 // 5d1 s.8: the season goes in the route
    var k=t.getAttribute('data-spick'),to=(k==='potw')?'#/league/awards/potw?s=':'#/league/history/'+k+'?s=';
    location.hash=to+encodeURIComponent(t.value);}
});
""" + names.JS                                      # NB3: the names in what the script writes, on every screen


def _mgr(t: dict, mono, sub: str = "") -> str:
    """A table's team cell where width is short: the monogram and the manager's
    first name (the README's rule for people), the team's name in its label.
    MC2 (Nick, 11-23): with his card built, the mark opens the team and the
    name opens his card."""
    if t.get("mhref"):
        return (f'<span class="v2-lg-team"><a class="v2-tap" href="{t["href"]}" aria-label="{clean(t["team"])}">'
                f'{mono(t, "24")}</a><span class="v2-minw"><b><a class="v2-mn v2-tap" href="{t["mhref"]}">'
                f'{clean(t["manager"])}</a></b>' + (f'<span class="lh-sub">{clean(sub)}</span>' if sub else "")
                + "</span></span>")
    return (f'<a class="v2-lg-team v2-tap" href="{t["href"]}" aria-label="{clean(t["team"])}, {clean(t["manager"])}">'
            f'{mono(t, "24")}<span class="v2-minw"><b>{clean(t["manager"])}</b>'
            + (f'<span class="lh-sub">{clean(sub)}</span>' if sub else "") + "</span></a>")


def _chip(t: dict, then: str = "") -> str:
    """A manager in a list (rule A.2: his first name, never his team's); then =
    the name his team had that season, kept in the label when it differs."""
    return _mgr_chip(t, t["manager"], then)


def _name(p: str, href: str, bold: bool = False) -> str:
    inner = f"<b>{clean(p)}</b>" if bold else clean(p)
    if href:
        return f'<a class="v2-pl v2-tap" href="{clean(href)}">{inner}</a>'
    return f"<span>{inner}</span>"


def _mgr_chip(t, m: str, then: str = "") -> str:
    """R3: a manager by his first name in his team's colour (rule A.2), opening his team."""
    if not t:
        return f'<span class="lh-chip lh-chip--fa">{clean(m)}</span>'
    return f'<a class="lh-chip {t["cls"]} v2-tap" href="{t["href"]}" aria-label="{clean(m)}, {clean(then or t["team"])}">{clean(m)}</a>'


def _head(title: str, info: str = "", meta: str = "", pad: bool = False) -> str:
    """A card's header (rule A.3): the title, its InfoTip right after it, one short meta at the right."""
    return (f'<div class="lh-sechead{" v2-pad" if pad else ""}"><span class="v2-lg-ti"><h2 class="lh-eyebrow">'
            f'{clean(title)}</h2>{info}</span>' + (f'<span class="lh-meta">{clean(meta)}</span>' if meta else "") + "</div>")


def _grade(g: dict, big: bool = False) -> str:
    """A letter, in the box score's letter badge (one badge, one colour rule: box_parts.grade_cls)."""
    return f'<span class="v2-bx-gr {clean(g["cls"])} v2-gr{" v2-gr--big" if big else ""}">{clean(g["letter"])}</span>'


def _chips(chips: list) -> str:
    return '<div class="v2-gr-chips">' + "".join(f'<span class="v2-gr-chip">{clean(c)}</span>' for c in chips) + "</div>"


def _tip(tip: dict) -> str:
    return (f' data-tip-h="{clean(tip["h"])}" data-tip-b="{clean(tip["b"])}"'
            + (f' data-tip-f="{clean(tip["f"])}"' if tip.get("f") else "") + ' aria-expanded="false"')


def _why(text: str, who: str, reason: str) -> str:
    """A "\u2014" with its reason one tap away (the shared tooltip)."""
    if not reason:
        return clean(text)
    return (f'<button type="button" class="v2-lg-why"{_tip({"h": who, "b": reason})} '
            f'aria-label="{clean(who)}: {clean(reason)}">{clean(text)}</button>')


# =============================================================================
# Standings
# =============================================================================

def other_races(lg: dict) -> list:
    """HL1: the odds chart's races after the title's ([] without them)."""
    return [r for r in lg.get("races") or [] if r["key"] != "title"]


def odds_html(lg: dict, chart, race: str = "title") -> str:
    """One race's odds chart (5b: an encrypted part when published, opened when
    Standings shows; inline in the preview; HL1: Playoffs' and the Cup's are
    parts of their own, opened when picked), the title's with its note."""
    if race != "title":
        return chart(next(r["geom"] for r in other_races(lg) if r["key"] == race), f"lg-odds-{race}")
    return chart(lg["chart"], "lg-odds") + f'<span class="lh-sub">{clean(lg["chart_note"])}</span>'


def _odds_pane(lg: dict, race: str, chart) -> str:
    """A race's chart or, published, the holder its part opens in."""
    key = "odds" if race == "title" else f"odds-{race}"
    ref = (lg.get("parts") or {}).get(key)          # 5b: published, the chart is a lazy part
    if not ref:
        return odds_html(lg, chart, race)
    return (f'<div class="v2-lg-hist" data-lhpart-of="{key}" data-part=\'{clean(json.dumps(ref, separators=(",", ":")))}\'>'
            '<p class="v2-lg-load">Loading the chart&hellip;</p></div>')


def _painted(html: str, model: dict) -> str:
    """NB3 (Nick, 12-25): the managers' names in a finished part, in their colors: the model's own map
    (view: names.of), since a published part is drawn without the page round it."""
    return names.paint(html, model.get("mgrs") or {})


def finish_html(lg: dict, mono) -> str:
    """12-08 (Nick): the Regular-season finish card under the title-odds chart,
    the same card as League > Money's (page_money._finish, the same model), an
    encrypted part of its own when published (the money view stays out of the
    first load), inline in the preview. "" when the money view has none."""
    f = (lg.get("money") or {}).get("finish")
    if not f or (lg.get("money") or {}).get("error"):
        return ""
    return _painted(f"<style>{page_money.FINISH_CSS}</style>"
                    + page_money._finish(f, lambda t: _mgr(t, mono), "standings-finish", "lh-card v2-gap8"), lg["money"])


def _standings(lg: dict, ids, info, mono, chart) -> str:
    st = lg["standings"]
    o = ['<section class="lh-card lh-card--flush" data-section="standings"><div class="lh-sechead v2-pad">'
         f'<h2 class="lh-eyebrow">{clean(st["title"])}</h2><span class="lh-meta">{clean(st["meta"])}</span></div>'
         '<div class="v2-scroll"><table class="lh-table v2-lg-st"><thead><tr>'
         + "".join(f'<th>{colh_btn("standings", k, clean(lab))}</th>' for k, lab in (
             ("team", "Team"), ("wl", "W-L"), ("pf", "PF"), ("strk", "Strk"), ("title", st["odds_label"].split(" ")[0])))
         + '</tr></thead><tbody>']
    for r in st["rows"]:
        t = r["team"]
        d = r["dir"] if r["dir"] in ("up", "down") else "flat"
        tie = ('<span class="v2-lg-tie" aria-label="tie broken: see the note">*</span>' if r["tie"] else "")
        o.append(f'<tr><td><span class="v2-lg-team"><span class="v2-lg-rank">{_rk(r["place"], r["tone"])}{tie}</span>'
                 + _mgr(t, mono) + "</span></td>"
                 f'<td class="lh-num">{clean(r["record"])}</td><td class="lh-num">{clean(r["pf"])}</td>'
                 f'<td class="lh-num">{clean(r["streak"])}</td><td class="lh-num"><a class="v2-lg-odds v2-oddslink" '
                 f'href="{t["odds_href"]}" aria-label="{clean(t["manager"])}: title odds {clean(r["odds"])}, on the chart">'
                 f'<b>{clean(r["odds"])}</b>'
                 f'<span class="lh-delta lh-delta--{d}">{clean(r["delta"])}</span></a></td></tr>')
    o.append("</tbody></table></div>")
    note = st["note"] + ("".join(" * " + x for x in st["ties"]) if st["ties"] else "")
    o.append(f'<div class="lh-table-note">{clean(note)}</div></section>')
    # HL1: Title / Playoffs / Cup, one chart at a time (the hub's one segmented control: page.pick)
    from .page import _seg
    tabs = [(r["key"], r["label"]) for r in lg["races"]]
    o.append('<section class="lh-card v2-gap8" data-section="title-odds"><div class="lh-sechead">'
             '<h2 class="lh-eyebrow">Odds over the season</h2>'
             f'{info(ids, "title_odds", "tap a point")}</div>' + _seg("odds", tabs)
             + "".join(f'<div data-pane-of="{clean(k)}"{"" if i == 0 else " hidden"}>{_odds_pane(lg, k, chart)}</div>'
                       for i, (k, _lab) in enumerate(tabs)) + '</section>')
    fref = (lg.get("parts") or {}).get("finish")    # 12-08: the finish card, a lazy part when published
    if fref:
        o.append(f'<div data-lhpart-of="finish" data-part=\'{clean(json.dumps(fref, separators=(",", ":")))}\'></div>')
    else:
        o.append(finish_html(lg, mono))
    pw = lg["power"]
    o.append('<section class="lh-card v2-gap8" data-section="power-history"><div class="lh-sechead">'
             '<h2 class="lh-eyebrow">Power rankings by week</h2></div>')
    if pw.get("pending"):                            # 5f: a finished week not published yet
        o.append(f'<p class="lh-sub" data-power-pending>{clean(pw["pending"])}</p>')
    if not pw["weeks"]:
        o.append(f'<p class="v2-p">{clean(pw["empty"])}</p>')
    else:                                            # 12-02 (Nick): one week at a time, picked, newest first
        o.append('<div class="v2-lg-dsel"><label class="v2-fchip v2-spick"><select data-pwk '
                 'aria-label="Power rankings: pick a week">'
                 + "".join(f'<option value="{i}"{" selected" if i == 0 else ""}>{clean(w["label"])}</option>'
                           for i, w in enumerate(pw["weeks"])) + "</select></label></div>")
    for i, w in enumerate(pw["weeks"]):
        o.append(f'<div class="v2-lg-wk" data-pwk-of="{i}"{"" if i == 0 else " hidden"}><div class="v2-lg-wkh">'
                 f'<span class="lh-label">{clean(w["label"])}</span>'
                 f'<span class="lh-meta">{clean(w["sub"])}</span></div>')
        for r in w["rows"]:
            t = r["team"]
            d = r["dir"] if r["dir"] in ("up", "down") else "flat"
            o.append(f'<div class="v2-lg-row {t["cls"]}"><span class="lh-rank__n">{clean(r["rank"])}</span>'
                     + _mgr(t, mono, r["record"])
                     + f'<a class="v2-lg-right v2-oddslink" href="{t["odds_href"]}" '
                       f'aria-label="{clean(t["manager"])}: title odds {clean(r["odds"])} that week, on the chart">'
                       f'<span class="lh-dsp v2-dsp-sm lh-num">{clean(r["odds"])}</span>'
                       f'<span class="lh-delta lh-delta--{d}">{clean(r["move"])}</span></a></div>')
        o.append("</div>")
    o.append(f'<span class="lh-sub">{clean(pw["note"])}</span></section>')
    return "".join(o)


# =============================================================================
# Awards and Archive
# =============================================================================

def part_info(key: str, icon: str = "", uid: str = "") -> str:
    """HC1 (12-01): an InfoTip from infotips.TIPS inside a History or Awards
    part, the page's own pattern (_aw_info's); its id is unique in the part
    (key, and uid where a part repeats the heading, e.g. a draft per season)."""
    from .infotips import tip
    if not icon:
        from .page import INFO as icon
    title, body = tip(key)
    pid = "hctip-" + "-".join(clean(x) for x in (key, uid) if x)
    return (f'<span class="lh-info"><button type="button" aria-expanded="false" aria-controls="{pid}" '
            f'aria-label="What {clean(title)} means">{icon}</button><span class="lh-info__pop" id="{pid}" '
            f'role="note" hidden><b>{clean(title)}</b>{clean(body)}</span></span>')


def _aw_line(a: dict) -> str:
    """"Live \u00b7 through Week 5 (in progress)": an award card's status."""
    return " \u00b7 ".join(x for x in (a.get("status") or "", a.get("meta") or "") if x)


def _aw_common(aw: dict) -> str:
    """The status most award cards share, said once at the top (rule A.6); ""
    with no card. A card that differs says its own."""
    lines = [_aw_line(a) for a in (aw.get("races") or []) + (aw.get("managers") or [])]
    lines = [x for x in lines if x]
    return max(dict.fromkeys(lines), key=lines.count) if lines else ""


def _aw_info(a: dict, icon: str, common: str = "") -> str:
    """The award's InfoTip (its one-line definition), ids unique in the part."""
    pid = f"awtip-{clean(a['key'])}"
    own = "" if _aw_line(a) == common else _aw_line(a)
    return ('<span class="lh-info">' + (f'<span class="lh-meta v2-info-meta">{clean(own)}</span>' if own else "")
            + f'<button type="button" aria-expanded="false" aria-controls="{pid}" aria-label="What {clean(a["name"])} means">'
            f'{icon}</button><span class="lh-info__pop" id="{pid}" role="note" hidden><b>{clean(a["name"])}</b>'
            f'{clean(a["info"])}</span></span>')


def _odds_block(a: dict, icon: str) -> str:
    """4c6: MVP's odds under its rows -- "Odds to win" with its InfoTip and
    day, anyone else at 1% or more, everyone else, the odds' history note
    (no backfill), or why there are none. Engine strings only."""
    od = a.get("odds")
    if not od:
        return ""
    pid = f"awtip-{clean(a['key'])}-odds"
    o = [f'<div class="lh-sechead v2-aw-oddsh"><span class="lh-label">Odds to win</span><span class="lh-info">'
         f'<span class="lh-meta v2-info-meta">{clean(od["as_of"])}</span>'
         f'<button type="button" aria-expanded="false" aria-controls="{pid}" aria-label="What the MVP odds mean">'
         f'{icon}</button><span class="lh-info__pop" id="{pid}" role="note" hidden><b>MVP odds</b>'
         f'{clean(od["info"])}</span></span></div>']
    if od["error"]:
        o.append(f'<p class="v2-aw-err">{clean(od["error"])}</p>')
    else:
        if od["others"]:
            o.append('<span class="v2-aw-oth"><span>Also in the running:</span>'
                     + DOT.join(f'{_name(x["label"], x["href"])} <b>{clean(x["odds"])}</b>' for x in od["others"])
                     + "</span>")
        o.append(f'<span class="lh-sub">{clean(od["field"])}</span>')
    if od.get("history"):                            # HC1 L23: only the "none yet" line
        o.append(f'<span class="lh-sub">{clean(od["history"])}</span>')
    return "".join(o)


def _charts(a: dict, chart) -> str:
    """The race chart; for MVP with two weeks of odds (4c6), a PAR / Odds
    toggle over the race chart and the odds-over-weeks chart."""
    og = (a.get("odds") or {}).get("geom")
    if not a.get("geom") and not og:
        return ""
    if not og:
        return chart(a["geom"], "aw-" + a["key"])
    if not a.get("geom"):
        return chart(og, "aw-" + a["key"] + "-odds")
    k = clean(a["key"])
    return (f'<div class="v2-fchips" role="group" aria-label="{clean(a["name"])} chart">'
            f'<button type="button" class="v2-fchip" data-awview="{k}|par" aria-pressed="true">{clean(a["unit"])}</button>'
            f'<button type="button" class="v2-fchip" data-awview="{k}|odds" aria-pressed="false">Odds</button></div>'
            f'<div data-awview-of="{k}|par">' + chart(a["geom"], "aw-" + a["key"]) + "</div>"
            f'<div data-awview-of="{k}|odds" hidden>' + chart(og, "aw-" + a["key"] + "-odds") + "</div>")


def _seasons_back(rows: list) -> str:
    """"2025-26 back to 2017-18"; one season alone is itself (E28)."""
    a, b = rows[0]["season"], rows[-1]["season"]
    return clean(a) if a == b else f"{clean(a)} back to {clean(b)}"


def _unit(r: dict) -> str:
    """A row's unit, singular beside a 1: "1 loss" (E28)."""
    one = {"losses": "loss", "wins": "win"}
    return clean(one.get(r["unit"], r["unit"]) if str(r["value"]) == "1" else r["unit"])


def _past(a: dict) -> str:
    """4c6: the award's Past winners, collapsed (a <details>): season,
    winner (his card), the manager and his team that season, the value and
    the shown-with figure; a season without one says why."""
    p = a.get("past")
    if not p or not p.get("rows"):
        return ""
    o = [f'<details class="v2-lg-group"><summary class="v2-lg-sum"><span>Past winners</span>'
         f'<span>{_seasons_back(p["rows"])}</span></summary>']
    for r in p["rows"]:
        if r["none"]:
            o.append(f'<div class="v2-aw-past"><span class="v2-lg-wkn">{clean(r["season"])}</span>'
                     f'<span class="lh-sub">{clean(r["none"])}</span><span></span></div>')
            continue
        who = _name(r["label"], r["href"], True) if r["player"] else f'<b class="v2-name14">{clean(r["label"])}</b>'
        t = r["team"]
        o.append(f'<div class="v2-aw-past"><span class="v2-lg-wkn">{clean(r["season"])}</span>'
                 f'<span class="v2-minw">{who}<span class="lh-sub">{_chip(t, r["team_name"]) if t else ""}</span>'
                 f'<span class="v2-aw-shown">{clean(r["shown"])}</span>'
                 + (f'<span class="lh-sub">{clean(r["sub"])}</span>' if r["sub"] else "") + "</span>"
                 f'<span class="v2-lg-right"><span class="v2-lg-val">{clean(r["value"])}</span>'
                 f'<span class="lh-sub">{_unit(r)}</span></span></div>')
    o.append("</details>")
    return "".join(o)


def _race(a: dict, mono, chart, icon: str, common: str = "") -> str:
    o = [f'<section class="lh-card v2-gap8" data-section="award" data-award="{clean(a["key"])}">'
         f'<div class="lh-sechead v2-aw-head"><h2 class="lh-eyebrow">{clean(a["name"])}</h2>{_aw_info(a, icon, common)}</div>']
    if a["error"]:
        o.append(f'<p class="v2-aw-err">{clean(a["error"])}</p></section>')
        return "".join(o)
    if a["leader"]:
        o.append(f'<p class="v2-aw-lead">{clean(a["leader"])}</p>')
    if a["empty"]:                       # 5e: Rookie of the Year can list only rookies under the minimum
        o.append(f'<p class="v2-p">{clean(a["empty"])}</p>')
    for r in a["rows"]:
        t = r["team"]
        d = r["dir"] if r["dir"] in ("up", "down", "flat") else "flat"
        cls = f' {t["cls"]}' if t else ""
        if r["player"]:
            who = _name(r["label"], r["href"], True)
        else:
            who = f'<b class="v2-name14">{clean(r["label"])}</b>'
        sides = "".join(f'<span class="v2-aw-side">{_chip(sd["team"]) if sd["team"] else clean(sd["m"])} '
                        f'<b>{clean(sd["par"])}:</b> '
                        + (", ".join(_name(x["name"], x["href"]) for x in sd["players"]) or "no player")
                        + (f" + {clean(sd['picks'])}" if sd["picks"] else "") + "</span>" for sd in r["sides"])
        move = (f'<span class="lh-delta lh-delta--{d}">{clean(r["move"])}</span>' if r["move"] else "")
        o.append(f'<div class="v2-lg-row{cls}"><span class="lh-rank__n">{clean(r["rank"])}</span>'
                 f'<span class="v2-minw">{who}<span class="lh-sub">{_chip(t) if t and r["player"] else ""}</span>'
                 f'<span class="v2-aw-shown">{clean(r["shown"])}</span>'
                 + (f'<span class="v2-aw-odds">{clean(r["odds"])}</span>' if r.get("odds") else "")
                 + f'{sides}'
                 + (f'<span class="lh-sub">{clean(r["sub"])}</span>' if r["sub"] else "") + '</span>'
                 f'<span class="v2-lg-right"><span class="v2-lg-val">{clean(r["value"])}</span>'
                 f'<span class="lh-sub">{_unit(r)}</span>{move}</span></div>')
    o.append(_odds_block(a, icon))
    o.append(_charts(a, chart))
    o.append(_past(a))
    for x in (a["excluded"], a["source"]):
        if x:
            o.append(f'<span class="lh-sub">{clean(x)}</span>')
    o.append("</section>")
    return "".join(o)


def _mgr_award(a: dict, icon: str, common: str = "") -> str:
    """4c7 C: one manager award: every manager this season (rank, team mark,
    the measure, what it's shown with), then its Past winners, collapsed."""
    o = [f'<section class="lh-card v2-gap8" data-section="mgr-award" data-mgr-award="{clean(a["key"])}">'
         f'<div class="lh-sechead v2-aw-head"><h2 class="lh-eyebrow">{clean(a["name"])}</h2>'
         + f'{_aw_info(a, icon, common) if a.get("info") else ""}</div>']
    if a["none"] and not a["rows"]:
        o.append(f'<p class="v2-p">{clean(a["none"])}</p>')
    for r in a["rows"]:
        t = r["team"]
        cls = f' {t["cls"]}' if t else ""
        who = _chip(t) if t else f'<b class="v2-name14">{clean(r["m"])}</b>'
        o.append(f'<div class="v2-lg-row{cls}"><span class="lh-rank__n">{clean(r["rank"])}</span>'
                 f'<span class="v2-minw">{who}<span class="v2-aw-shown">{clean(r["shown"])}</span>'
                 + (f'<span class="lh-sub">{clean(r["sub"])}</span>' if r["sub"] else "") + '</span>'
                 f'<span class="v2-lg-right"><span class="v2-lg-val">{clean(r["value"])}</span>'
                 f'<span class="lh-sub">{clean(a["unit"])}</span></span></div>')
    p = a.get("past")
    if p and p.get("rows"):
        o.append(f'<details class="v2-lg-group"><summary class="v2-lg-sum"><span>Past winners</span>'
                 f'<span>{_seasons_back(p["rows"])}</span></summary>')
        for r in p["rows"]:
            if r["none"]:
                o.append(f'<div class="v2-mg-past"><span class="v2-lg-wkn">{clean(r["season"])}</span>'
                         f'<span class="lh-sub">{clean(r["none"])}</span><span></span></div>')
                continue
            who = " ".join(_chip(t) for t in r["teams"]) or clean(", ".join(r["ms"]))
            o.append(f'<div class="v2-mg-past"><span class="v2-lg-wkn">{clean(r["season"])}</span>'
                     f'<span class="v2-minw">{who}<span class="v2-aw-shown">{clean(r["shown"])}</span>'
                     + (f'<span class="lh-sub">{clean(r["sub"])}</span>' if r["sub"] else "") + '</span>'
                     f'<span class="v2-lg-right"><span class="v2-lg-val">{clean(r["value"])}</span>'
                     f'<span class="lh-sub">{_unit(r)}</span></span></div>')
        o.append("</details>")
    o.append("</section>")
    return "".join(o)


def _potw_past(rows: list) -> str:
    """4c7: Player of the Week by past season (most wins, best winning week)."""
    if not rows:
        return ""
    o = [f'<details class="v2-lg-group"><summary class="v2-lg-sum"><span>Past seasons</span>'
         f'<span>{_seasons_back(rows)}</span></summary>']
    for x in rows:
        most = ", ".join(_name(w["player"], w["href"], True) + " " + " ".join(_chip(t) for t in w["teams"])
                         for w in x["most"])
        wins = x["most"][0]["wins"] if x["most"] else ""
        o.append(f'<div class="v2-mg-past"><span class="v2-lg-wkn">{clean(x["season"])}</span>'
                 f'<span class="v2-minw"><span class="lh-sub">Most wins</span>{most}</span>'
                 f'<span class="v2-lg-right"><span class="v2-lg-val">{clean(wins)}</span>'
                 f'<span class="lh-sub">of {clean(x["weeks"])} weeks</span></span></div>')
        b = x["best"]
        if b:
            o.append(f'<div class="v2-mg-past"><span class="v2-lg-wkn"></span>'
                     f'<span class="v2-minw"><span class="lh-sub">Best week</span>{_name(b["player"], b["href"], True)}'
                     f'<span class="lh-sub">{(_chip(b["team"]) + " ") if b["team"] else ""}{clean(b["sub"])}</span></span>'
                     f'<span class="v2-lg-right"><span class="v2-lg-val">{clean(b["pts"])}</span>'
                     f'<span class="lh-sub">pts</span></span></div>')
    o.append("</details>")
    return "".join(o)


def awards_html(aw: dict, mono, chart, icon: str, season_refs: dict = None) -> str:
    """League > Awards' part, the managers' names in their colors."""
    return _painted(_awards_html(aw, mono, chart, icon, season_refs), aw)


def _awards_html(aw: dict, mono, chart, icon: str, season_refs: dict = None) -> str:
    """League > Awards (4c5): one section per award (name, Live/Final, its
    InfoTip; the top rows with the shown-with figures and the move; "new
    leader"; the race chart), then Player of the Week by season. Rendered at
    build time: a <template> in the preview, an encrypted part when published."""
    common = _aw_common(aw)
    o = [f'<p class="lh-meta v2-aw-status" data-aw-status>{clean(common)}</p>'] if common else []
    if aw.get("races_error"):
        o.append(f'<section class="lh-card"><h2 class="lh-eyebrow">Awards</h2>'
                 f'<p class="v2-aw-err">{clean(aw["races_error"])}</p></section>')
    for a in aw.get("races") or []:
        o.append(_race(a, mono, chart, icon, common))
    if aw.get("races") and (aw.get("par_note") or aw.get("races_note")):     # HC1 L24: none on the hub
        o.append(f'<span class="lh-sub">{clean(aw["par_note"])} {clean(aw["races_note"])}</span>')
    past = aw.get("past") or {}
    if past.get("note") or past.get("error"):
        o.append(f'<span class="lh-sub">{clean(past.get("error") or past["note"])}</span>')
    if aw.get("managers") or aw.get("managers_error"):       # 4c7 C: the manager awards
        o.append('<h2 class="lh-eyebrow v2-pad" data-section="mgr-awards">Manager awards</h2>')
        if aw.get("managers_error"):
            o.append(f'<section class="lh-card"><p class="v2-aw-err">{clean(aw["managers_error"])}</p></section>')
        for a in aw.get("managers") or []:
            o.append(_mgr_award(a, icon, common))
        o.append(f'<span class="lh-sub">{clean(aw.get("managers_note") or "")}</span>')
    o.append('<section class="lh-card v2-gap8" data-section="potw"><div class="lh-sechead">'
             '<h2 class="lh-eyebrow">Player of the Week</h2>' + part_info("potw", icon) + '</div>')   # HC1 L31
    with_rows = [x for x in aw["potw"] if x["rows"]]
    seasons = [x["season"] for x in with_rows]
    default, note = spick_default(seasons, aw.get("potw_current") or "", "Player of the week")
    if seasons:                                      # 5d1 s.8: one season at a time
        o.append(_spick("potw", seasons, default, note, "Player of the week season"))
    for x in with_rows:
        o.append(_spane("potw", x["season"], default, (season_refs or {}).get(x["season"]),
                        lambda x=x: potw_season_html(x)))
    o.append(_potw_past(aw.get("potw_past") or []))
    o.append((f'<span class="lh-sub">{clean(aw["potw_note"])}</span>' if aw.get("potw_note") else "")
             + '</section>')
    return "".join(o)


def potw_season_html(s: dict) -> str:
    """One season's Players of the week, newest week first."""
    o = [f'<div class="v2-lg-wk"><span class="lh-label">{clean(s["season"])}</span>']
    for r in s["rows"]:
        t = r["team"]
        sub = (_chip(t) if t else "")
        o.append(f'<div class="v2-lg-row"><span class="v2-lg-wkn">{clean(r["week"])}</span>'
                 f'<span class="v2-minw">{_name(r["player"], r["href"], True)}'
                 f'<span class="lh-sub">{sub}</span></span><span class="v2-lg-right">'
                 f'<span class="v2-lg-val">{clean(r["pts"])}</span><span class="lh-sub">{clean(r["sub"])}</span>'
                 "</span></div>")
    o.append("</div>")
    return "".join(o)


def _awards_pane(lg: dict, mode: str) -> str:
    """The Awards segment's lazy pane: its encrypted part's ref (publish) or
    the preview's template, loaded on the segment's first show."""
    ref = (lg.get("parts") or {}).get("awards")
    have = bool(ref) if mode == "publish" else bool(lg.get("awards_html"))
    msg = "Loading the awards&hellip;" if have else "The awards are not in this build."
    attr = f" data-part='{clean(json.dumps(ref, separators=(',', ':')))}'" if (mode == "publish" and ref) else ""
    return f'<div class="v2-lg-hist" data-lhpart-of="awards"{attr}><p class="v2-lg-load">{msg}</p></div>'


def _archive(ar: dict, doc: str, chev: str, engine_line: str) -> str:
    """The issues, then (rule A.6) the engine's line, the one place it shows."""
    o = ['<section class="lh-card v2-gap8" data-section="archive"><div class="lh-sechead">'
         '<h2 class="lh-eyebrow">Newsletter archive</h2></div>']
    if not ar["issues"]:
        o.append(f'<p class="v2-p">{clean(ar["empty"])}</p>')
    o.append('<div class="v2-mk-list">')
    for i in ar["issues"]:
        k, v = i["attr"]
        head = f'<span class="lh-sub">{clean(i["headline"])}</span>' if i["headline"] else ""
        o.append(f'<button type="button" class="v2-lg-issue" {k}="{clean(v)}" '
                 f'aria-label="Open the Week {clean(i["week"])} issue"><span class="v2-lg-iwk">{clean(i["week"])}</span>'
                 f'<span class="v2-minw"><b class="v2-name14">{clean(i["label"])}</b>{head}'
                 f'<span class="lh-sub">{clean(i["size"])}</span></span>{chev}</button>')
    o.append(f'</div><span class="lh-sub">{clean(ar["note"])}</span></section>'
             f'<p class="lh-meta v2-lg-eng" data-engine-line>{clean(engine_line)}</p>')
    return "".join(o)


# =============================================================================
# History: one chip's HTML (inline in preview, an encrypted file when published)
# =============================================================================

def _champions(c: dict, mono) -> str:
    o = ['<section class="lh-card v2-gap8"><div class="lh-sechead"><h2 class="lh-eyebrow">Champions</h2>'
         f'<span class="lh-meta">{clean(c["meta"])}</span></div><div class="v2-mk-list">']
    for r in c["rows"]:
        t = r["team"]
        head = (f'{mono(t, "28")}' if t else                    # 12-02 (Nick): a season still to be won
                '<span class="lh-mono v2-mono-28 v2-lg-tbd" aria-hidden="true">?</span>')
        # 5c: the season's team name (a string); since 5f the two seasons before
        # the Yahoo data carry theirs too (config pre_data_era, Nick 11-23)
        who = (f'<a class="v2-mn v2-tap" href="{t["mhref"]}">{clean(r["who"])}</a>' if t and t.get("mhref")
               and r["who"] == t.get("manager") else clean(r["who"]))          # MC2: the name opens his card
        title = ("" if not t else
                 f'<b class="v2-name14">{clean(r["season_team"])}</b><span class="lh-sub">{who}</span>'
                 if r["season_team"] else f'<b class="v2-name14">{who}</b>')
        lines = "".join(f'<span class="v2-lg-line"><b>{clean(x["k"])}:</b> {clean(x["t"])}</span>' for x in r["lines"])
        o.append(f'<div class="v2-lg-champ">{head}<span class="v2-minw"><span class="v2-lg-season">'
                 f'{clean(r["season"])}</span>{title}{lines}</span></div>')
    o.append(f'</div><span class="lh-sub">{clean(c["note"])}</span></section>')
    return "".join(o)


def _alltime(a: dict, mono) -> str:
    o = ['<section class="lh-card lh-card--flush"><div class="lh-sechead v2-pad"><h2 class="lh-eyebrow">All-time standings'
         f'</h2>{part_info("alltime")}<span class="lh-meta">{clean(a["meta"])}</span></div>'      # HC1 L15
         '<div class="v2-scroll"><table class="lh-table v2-lg-st">'
         "<thead><tr>" + "".join(f'<th>{colh_btn("alltime", k, lab)}</th>' for k, lab in (
             ("team", "Team"), ("wl", "W-L"), ("pf", "PF"), ("titles", "Titles"), ("playoff", "Playoff")))
         + "</tr></thead><tbody>"]
    for r in a["rows"]:
        o.append(f'<tr><td><span class="v2-lg-team"><span class="v2-lg-rank">{_rk(r["place"], r["tone"])}</span>'
                 + _mgr(r["team"], mono, "Playoffs " + r["post"]) + "</span></td>"
                 f'<td class="lh-num">{clean(r["record"])}<span class="lh-sub v2-lg-blk">{clean(r["pct"])}</span></td>'
                 f'<td class="lh-num">{clean(r["pf"])}</td><td class="lh-num">{clean(r["titles"])}</td>'
                 f'<td class="lh-num">{clean(r["playoff_titles"])}</td></tr>')
    o.append(f'</tbody></table></div><div class="lh-table-note">{clean(a["note"])}</div></section>')
    o.append(_trophy(a.get("trophy")))
    return "".join(o)


def _trophy(tc) -> str:
    """4c7 B: the trophy case, one row per manager (trophy_case.build); a
    count taps open its seasons; Bust and Unluckiest are muted, apart."""
    if not tc:
        return ""
    o = ['<section class="lh-card lh-card--flush" data-section="trophy"><div class="lh-sechead v2-pad">'
         '<h2 class="lh-eyebrow">Trophy case</h2>' + part_info("trophy_case") + '</div>']        # HC1 L16
    if tc.get("error") and not tc.get("rows"):
        o.append(f'<p class="v2-p v2-pad">{clean(tc["error"])}</p></section>')
        return "".join(o)
    o.append('<div class="v2-scroll"><table class="lh-table v2-tro"><thead><tr>'
             f'<th>{colh_btn("trophy", "team", "Manager")}</th>'
             + "".join(('<th class="v2-tro-apart">' if k in ("bust", "unlucky") else "<th>")
                       + colh_btn("trophy", k, clean(lab)) + "</th>" for k, lab in tc["cols"])
             + "</tr></thead><tbody>")
    for r in tc["rows"]:
        o.append(f'<tr><td>{_chip(r["team"])}</td>')
        for c in r["cells"]:
            cls = ' class="v2-tro-apart"' if c["apart"] else ""
            if c["tip"]:
                o.append(f'<td{cls}><button type="button" class="v2-tro-n v2-tap"{_tip(c["tip"])} '
                         f'aria-label="{clean(c["tip"]["h"])}: {clean(c["n"])}. Tap for the seasons.">'
                         f'{clean(c["n"])}</button></td>')
            else:
                o.append(f'<td{cls}><span class="v2-tro-z">{clean(c["n"])}</span></td>')
        o.append("</tr>")
    o.append(f'</tbody></table></div><div class="lh-table-note">{clean(tc["note"])}'
             + (f' {clean(tc["error"])}' if tc.get("error") else "") + "</div></section>")
    return "".join(o)


def _h2h(h: dict, mono) -> str:
    n = str(len(h["cols"]))
    o = ['<section class="lh-card v2-gap8"><div class="lh-sechead"><h2 class="lh-eyebrow">Head to head</h2></div>'
         '<div class="v2-fchips" role="group" aria-label="Phase">']
    for i, (k, lab) in enumerate(h["phases"]):
        o.append(f'<button type="button" class="v2-fchip" data-lhphase="{k}" aria-pressed="{"true" if i == 0 else "false"}">'
                 f'{clean(lab)}</button>')
    o.append("</div>")
    for i, (k, lab) in enumerate(h["phases"]):
        o.append(f'<div class="v2-lg-h2h" data-lhphase-of="{k}" style="--n:{n}" role="table" '
                 f'aria-label="{clean(lab)}: each row against each column"{"" if i == 0 else " hidden"}>'
                 '<span role="columnheader"></span>'
                 + "".join(f'<span class="v2-lg-hh" role="columnheader" aria-label="{clean(t["manager"])}">'
                           f'{mono(t, "28")}</span>' for t in h["cols"]))
        for r in h["grid"][k]:
            o.append(f'<a class="v2-lg-team v2-tap" href="{r["team"].get("mhref") or r["team"]["href"]}" role="rowheader" '
                     f'aria-label="{clean(r["team"]["manager"])}">{mono(r["team"], "28")}</a>')
            for c, t in zip(r["cells"], h["cols"]):
                if c is None:
                    o.append('<span class="v2-lg-diag" aria-hidden="true">&mdash;</span>')
                    continue
                o.append(f'<button type="button" class="v2-lg-cell" data-lhpair="{clean(c["key"])}" aria-expanded="false" '
                         f'aria-label="{clean(r["team"]["manager"])} against {clean(t["manager"])}, {clean(lab)}: '
                         f'{clean(c["t"])}. Tap for each season.">{clean(c["t"])}</button>')
        o.append("</div>")
    for key, p in h["pairs"].items():
        o.append(f'<div class="v2-lg-pair" data-lhpair-of="{clean(key)}" hidden><b class="v2-name14">{clean(p["title"])}</b>'
                 f'<span class="lh-sub">{clean(p["total"])}</span>'
                 + "".join(f'<span class="v2-lg-pl"><span>{clean(x["season"])}</span><span>{clean(x["t"])}</span></span>'
                           for x in p["lines"]) + "</div>")
    o.append(f'<span class="lh-sub">{clean(h["note"])}</span></section>')
    return "".join(o)


def _tiles(tiles: list) -> str:
    o = ['<div class="lh-kpis v2-lg-tiles">']
    for t in tiles:
        inner = (f'<span class="lh-label">{clean(t["label"])}</span><span class="lh-kpi__value">{clean(t["value"])}</span>'
                 f'<span class="lh-kpi__ctx">{clean(t["who"])} &middot; {clean(t["ctx"])}</span>')
        o.append(f'<div class="lh-kpi"><button type="button" class="v2-lg-tile"{_tip(t["tip"])} '
                 f'aria-label="{clean(t["label"])}: {clean(t["value"])}, {clean(t["who"])}, {clean(t["ctx"])}. '
                 f'Tap for more.">{inner}</button></div>')
    o.append("</div>")
    return "".join(o)


def _rb_info(g: dict) -> str:
    """A record-book card's InfoTip (the engine's words, league.RECORD_INFOS)."""
    if not g.get("info"):
        return ""
    from .page import INFO as icon
    pid = "rbtip-" + clean(g["label"]).lower().replace(" ", "-").replace(":", "")
    return (f'<span class="lh-info"><button type="button" aria-expanded="false" aria-controls="{pid}" '
            f'aria-label="How {clean(g["label"])} is measured">{icon}</button><span class="lh-info__pop" id="{pid}" '
            f'role="note" hidden><b>{clean(g["title"])}</b>{clean(g["info"])}</span></span>')


NEW_BADGE = '<span class="v2-rb-new">New</span>'


def _rb_new(n: dict) -> str:
    """RK1: "New in the record book": five, then the rest behind "Show all"."""
    if not n:
        return ""

    def row(x):
        return (f'<button type="button" class="v2-rb-go" data-rbgo="{clean(x["go"])}" '
                f'aria-label="{clean(x["badge"])}, {clean(x["label"])}: {clean(x["who"])}, {clean(x["value"])}. '
                f'Tap for the top ten."><span class="v2-rb-badge{" v2-rb-badge--first" if x["first"] else ""}">'
                f'{clean(x["badge"])}</span><span class="v2-rb-main"><span class="lh-label">{clean(x["label"])}</span>'
                f'<b>{clean(x["who"])}</b><span class="lh-sub">{clean(x["ctx"])}</span></span>'
                f'<span class="v2-lg-val">{clean(x["value"])}</span></button>')
    o = ['<section class="lh-card v2-gap8" data-section="records-new">' + _head(n["title"]) + "<div>"]
    o += [row(x) for x in n["rows"][:5]]
    o.append("</div>")
    if n["rows"][5:]:
        o.append('<div data-rbrest hidden>' + "".join(row(x) for x in n["rows"][5:]) + "</div>"
                 f'<button type="button" class="v2-rb-more" data-rbmore aria-expanded="false">{clean(n["more"])}</button>')
    return "".join(o) + "</section>"


def _rb_list(lst: dict) -> str:
    """One record: the holder shows; a tap opens its top ten (the game's tip
    and the player's link are on those rows)."""
    top = lst["rows"][0]
    o = [f'<details data-rblist="{clean(lst["key"])}"><summary class="v2-rb-sum"><span class="v2-rb-main">'
         f'<span class="lh-label">{clean(lst["label"])}</span><b>{clean(top["who"])}'
         f'{NEW_BADGE if top["new"] else ""}</b><span class="lh-sub">{clean(top["ctx"])}</span></span>'
         f'<span class="v2-lg-val">{clean(top["value"])}</span></summary>']
    for x in lst["rows"]:
        val = f'<span class="v2-lg-val">{clean(x["value"])}</span>'
        if x["tip"]:
            val = (f'<button type="button" class="v2-lg-game"{_tip(x["tip"])} '
                   f'aria-label="{clean(lst["name"])} #{clean(x["rank"])}: {clean(x["value"])}. Tap for the game.">'
                   f"{val}</button>")
        who = _name(x["who"], x["href"], True) if x["player"] and x["href"] else f"<b>{clean(x['who'])}</b>"
        o.append(f'<div class="v2-lg-rec"><span class="v2-lg-n">{clean(x["rank"])}</span><span class="v2-lg-who">'
                 f'<span>{who}{NEW_BADGE if x["new"] else ""}</span><span class="lh-sub">{clean(x["ctx"])}</span></span>'
                 f'{val}</div>')
    return "".join(o) + "</details>"


def _records(r: dict) -> str:
    """RK1: the "New" card, then six sections (a segmented control), each its
    cards; Awards holds the awards' best seasons."""
    o = [_rb_new(r.get("new")), '<div class="v2-rb"><div class="lh-seg" role="tablist" data-seg="records">']
    for i, (k, lab) in enumerate(r["sections"]):
        o.append(f'<button type="button" role="tab" data-pane="{clean(k)}" aria-selected="{"true" if i == 0 else "false"}">'
                 f"{clean(lab)}</button>")
    o.append("</div>")
    for i, (k, _lab) in enumerate(r["sections"]):
        o.append(f'<div class="v2-lg-pane" data-pane-of="{clean(k)}"{"" if i == 0 else " hidden"}>')
        if k == "awards":
            o.append('<section class="lh-card v2-gap8" data-section="award-records"><h2 class="lh-eyebrow">Awards</h2>'
                     + (_tiles(r["award_tiles"]) if r.get("award_tiles") else "")
                     + f'<span class="lh-sub">{clean(r.get("award_note") or "")}</span></section>')
        else:
            cards = [g for g in r["groups"] if g["section"] == k]
            for g in cards:
                o.append('<section class="lh-card v2-lg-group">' + _head(g["title"], _rb_info(g)) + "<div>"
                         + "".join(_rb_list(lst) for lst in g["lists"]) + "</div></section>")
            if not cards:
                o.append('<section class="lh-card"><p class="v2-p">These records couldn&#x27;t update on this run.</p></section>')
        o.append("</div>")
    o.append(f'</div><span class="lh-sub">{clean(r["note"])}</span>')
    return "".join(o)


def _draft(d: dict, refs: dict = None) -> str:
    """History > Draft: the season picker (5d1 s.8) over one pane per draft;
    refs {season: part ref}: published, a past season is its own part."""
    by = {x["season"]: x for x in d["seasons"]}
    o = [_spick("draft", list(by), d["default"], "", "Draft season")]
    if d["grades_error"]:
        o.append(f'<p class="v2-aw-err" data-grades-error>{clean(d["grades_error"])}</p>')
    for x in d["seasons"]:
        o.append(_spane("draft", x["season"], d["default"], (refs or {}).get(x["season"]),
                        lambda x=x: draft_season_html(x)))
    return "".join(o)


def _drafted(s: dict) -> str:
    """The draft card's last line (rule A.6: no caption outside a card)."""
    return clean(s["drafted"]) + (f"{DOT}K = a keeper" if any(r["keeper"] for r in s["rows"]) else "")


def draft_cards_html(s: dict) -> str:
    """R3: a graded draft's card: each manager's letter and line, best first;
    a tap opens the chips the letter is made of. Stored strings only."""
    team = {r["m"]: r["team"] for r in s["rows"]}
    o = ['<section class="lh-card v2-gap8" data-section="draft-grades">'
         + _head(f'Draft grades \u00b7 {s["season"]}', part_info("grades_draft", uid=s["season"])) + "<div>"]
    for c in s["cards"]:
        t = team.get(c["m"])
        o.append(f'<details class="v2-gr-row" data-grade-m="{clean(c["m"])}"><summary class="v2-gr-sum">{_grade(c, True)}'
                 f'<span class="v2-gr-who"><span class="lh-chip {t["cls"] if t else "lh-chip--fa"}">{clean(c["m"])}</span>'
                 f'<span class="v2-gr-why">{clean(c["line"])}</span></span>'
                 f'<span class="v2-gr-go" aria-hidden="true">&rsaquo;</span></summary>{_chips(c["chips"])}</details>')
    o.append('</div><span class="lh-sub">Each pick against what its slot usually gives, plus credit for keepers.</span>'
             "</section>")
    return "".join(o)


def _wide_draft_table(s: dict) -> str:
    """R3: a numbered draft with grades or Vs projection: pick and player
    pinned, the rest scrolls sideways. A keeper has no grade."""
    graded, proj = s["graded"], s["proj"]
    later = s["later_label"]
    th = [f'<th class="v2-sticky">{colh_btn("draft", "pick_player", "Pick &middot; Player")}</th>']
    if graded:
        th.append(f'<th>{colh_btn("draft", "grade", "Grade")}</th>')
    th += [f'<th>{colh_btn("draft", "then", "Then")}</th>', f'<th>{colh_btn("draft", later.lower(), clean(later))}</th>']
    if graded:
        th += [f'<th>{colh_btn("draft", k, lab)}</th>' for k, lab in
               (("points", "Points"), ("games", "Games"), ("vs_slot", "Vs slot"))]
    if proj is not None:
        sub = f"<small>{clean(proj)}</small>" if proj else ""
        th.append(f'<th>{colh_btn("draft", "proj", "Vs projection")}{sub}</th>')
    if graded:
        th.append(f'<th>{colh_btn("draft", "kept", "Kept next season")}</th>')
    o = ['<div class="v2-scroll"><table class="lh-table v2-lg-dg"><thead><tr>' + "".join(th) + "</tr></thead><tbody>"]

    def pct(x):
        return f'<td class="lh-num"><span class="v2-lg-chg--{clean(x["dir"] or "flat")}">{clean(x["t"])}</span></td>'
    for r in s["rows"]:
        g = r.get("g")
        k = '<span class="v2-lg-k">K</span>' if r["keeper"] else ""
        chg = (f'<span class="v2-lg-chg v2-lg-chg--{r["dir"]}">{clean(r["chg"])}</span>' if r["chg"] else "")
        td = [f'<td class="v2-sticky"><span class="v2-lg-pk lh-num">{clean(r["pick"])}{k}</span>'
              f'{_name(r["player"], r["href"], True)}<div>{_mgr_chip(r["team"], r["m"])}</div></td>']
        dash = '<td class="lh-num">&mdash;</td>'
        if graded:
            td.append(f"<td>{_grade(g)}</td>" if g else dash)
        td += [f'<td class="lh-num">{_why(r["then"], r["player"], r["then_why"])}</td>',
               f'<td class="lh-num">{_why(r["later"], r["player"], r["later_why"])}{chg}</td>']
        if graded:
            td += ([f'<td class="lh-num">{clean(g["points"])}</td>', f'<td class="lh-num">{clean(g["games"])}</td>',
                    pct(g["vs_slot"])] if g else [dash] * 3)
        if proj is not None:
            td.append(pct(r["proj"]))
        if graded:
            td.append(f'<td>{clean(g["kept"])}</td>' if g else dash)
        o.append("<tr>" + "".join(td) + "</tr>")
    o.append("</tbody></table></div>")
    return "".join(o)


def draft_season_html(s: dict) -> str:
    """One draft's section (H56: numbered, by team, or dropped); R3: a graded
    draft's grade card above it."""
    mode = s.get("mode", "order")
    o = []
    if s.get("graded"):
        o.append('<div class="v2-lg-trades">' + draft_cards_html(s))
    o.append('<section class="lh-card lh-card--flush">'
             + _head(f'{s["season"]} draft', part_info("draft", uid=s["season"]), s["meta"], pad=True))     # HC1 L19
    if mode == "dropped":                         # H56: 2018-19's list doesn't match the rosters
        o.append(f'<p class="v2-p v2-pad">{clean(s["order_note"])}</p></section>')
        return "".join(o)
    if mode == "by_team":                         # H56: the order is punted; each team's class
        o.append(f'<p class="lh-sub v2-pad">{clean(s["order_note"])}</p>'
                 '<div class="v2-scroll"><table class="lh-table v2-lg-dr v2-lg-dr--team"><thead><tr>'
                 f'<th>{colh_btn("draft", "player", "Player")}</th><th>{colh_btn("draft", "then", "Then")}</th>'
                 f'<th>{colh_btn("draft", s["later_label"].lower(), clean(s["later_label"]))}</th></tr></thead><tbody>')
        last = None
        for r in s["rows"]:
            if r["m"] != last:
                t = r["team"]
                o.append(f'<tr class="v2-lg-dteam"><th colspan="3" scope="colgroup">'
                         f'{_chip(t) if t else clean(r["m"])}</th></tr>')
                last = r["m"]
            k = '<span class="v2-lg-k">K</span>' if r["keeper"] else ""
            chg = (f'<span class="v2-lg-chg v2-lg-chg--{r["dir"]}">{clean(r["chg"])}</span>' if r["chg"] else "")
            o.append(f'<tr><td>{_name(r["player"], r["href"], True)}{k}</td>'
                     f'<td class="lh-num">{_why(r["then"], r["player"], r["then_why"])}</td>'
                     f'<td class="lh-num">{_why(r["later"], r["player"], r["later_why"])}{chg}</td></tr>')
        o.append(f'</tbody></table></div><div class="lh-table-note">{_drafted(s)}</div></section>')
        return "".join(o)
    if s.get("graded") or s.get("proj") is not None:
        o.append(_wide_draft_table(s) + f'<div class="lh-table-note">{_drafted(s)}</div></section>'
                 + ("</div>" if s.get("graded") else ""))
        return "".join(o)
    o.append('<div class="v2-scroll"><table class="lh-table v2-lg-dr"><thead><tr>'
             f'<th>{colh_btn("draft", "pick", "Pick")}</th>'
             f'<th>{colh_btn("draft", "player", "Player")}</th><th>{colh_btn("draft", "then", "Then")}</th>'
             f'<th>{colh_btn("draft", s["later_label"].lower(), clean(s["later_label"]))}</th></tr></thead><tbody>')
    for r in s["rows"]:
        t = r["team"]
        team = _chip(t) if t else clean(r["m"])
        k = '<span class="v2-lg-k">K</span>' if r["keeper"] else ""
        chg = (f'<span class="v2-lg-chg v2-lg-chg--{r["dir"]}">{clean(r["chg"])}</span>' if r["chg"] else "")
        o.append(f'<tr><td class="lh-num">{clean(r["pick"])}{k}</td><td>{_name(r["player"], r["href"], True)}'
                 f'<span class="lh-sub">{team}</span></td>'
                 f'<td class="lh-num">{_why(r["then"], r["player"], r["then_why"])}</td>'
                 f'<td class="lh-num">{_why(r["later"], r["player"], r["later_why"])}{chg}</td></tr>')
    o.append(f'</tbody></table></div><div class="lh-table-note">{_drafted(s)}</div></section>')
    return "".join(o)


def _trades(tr: dict, refs: dict = None) -> str:
    """History > Trades: the season picker (5d1 s.8) over one pane per season
    with trades, newest first; refs {season: part ref}: published, a past
    season is its own part, opened when picked."""
    seasons = []
    for it in tr["items"]:                           # newest first already
        if it["season"] not in seasons:
            seasons.append(it["season"])
    o = ['<section class="lh-card v2-gap8">'
         + _head("Trades", part_info("grades_trades") if tr["graded"] else "", tr["count"])]
    if not tr["items"]:
        o.append(f'<p class="v2-p">{clean(tr["empty"])}</p>')
    else:
        default, note = spick_default(seasons, tr.get("current") or "", "trade")
        o.append(_spick("trades", seasons, default, note, "Trades season"))
    if tr["grades_error"]:
        o.append(f'<p class="v2-aw-err" data-grades-error>{clean(tr["grades_error"])}</p>')
    o.append(f'<span class="lh-sub">{clean(tr["note"])}</span></section>')
    for se in seasons:
        o.append(_spane("trades", se, default, (refs or {}).get(se), lambda se=se: trades_season_html(tr, se)))
    return "".join(o)


def _side_html(sd: dict) -> str:
    """One side of a trade: who, what he got, and (R3, past seasons) his
    letter, its line, and its chips behind a tap."""
    g = sd["grade"]
    gets = " + ".join(_name(x["t"], x["href"]) for x in sd["gets"]) or "nothing recorded"
    o = [f'<div class="v2-lg-side" data-side="{clean(sd["m"])}"><div class="v2-lg-sideh">'
         + (_grade(g, True) if g else "")
         + f'<div class="v2-gr-who">{_mgr_chip(sd["team"], sd["m"])}<span class="v2-lg-got">got {gets}</span></div></div>']
    if g:
        o.append(f'<p class="v2-gr-why">{clean(g["line"])}</p><details><summary class="v2-gr-nums">The numbers</summary>'
                 f'{_chips(g["chips"])}</details>')
    o.append("</div>")
    return "".join(o)


def trades_season_html(tr: dict, season: str) -> str:
    """One season's trades, newest first, a card each."""
    o = ['<div class="v2-lg-trades">']
    for it in tr["items"]:
        if it["season"] != season:
            continue
        o.append(f'<section class="lh-card v2-lg-trade">{_head(it["date"], meta=it["status"])}'
                 + "".join(_side_html(sd) for sd in it["sides"]))
        if it.get("ruling"):
            o.append(f'<span class="lh-sub">{clean(it["ruling"])}</span>')
        o.append("</section>")
    o.append("</div>")
    return "".join(o)


# =============================================================================
# 5d1 s.8 (Nick, 11-20): a season picker on the lists that grow every season
# (Player of the week, History > Trades, History > Draft). The current season
# shows by default; before it has an entry (week 1), the latest season with
# entries, and the picker says so. The season is in the route (?s=, and the
# draft's /<season>), so the back button and a shared link work. Published,
# each past season is its own encrypted part, opened only when picked
# (past_seasons), so the first load doesn't grow with the years.
# =============================================================================

SEASONAL = ("draft", "trades")                       # History chips with a season picker (and Awards' potw)


def spick_default(seasons: list, current: str, what: str) -> tuple:
    """(the season shown first, the picker's note): the current season when
    it has an entry, else the newest that has, saying so."""
    if not seasons:
        return "", ""
    if current in seasons:
        return current, ""
    return seasons[0], f"No {what} in {current} yet: showing {seasons[0]}."


def _spick(key: str, seasons: list, default: str, note: str, aria: str) -> str:
    o = [f'<div class="v2-lg-dsel"><label class="v2-fchip v2-spick">Season<select data-spick="{clean(key)}" '
         f'aria-label="{clean(aria)}">']
    for se in seasons:
        o.append(f'<option value="{clean(se)}"{" selected" if se == default else ""}>{clean(se)}</option>')
    o.append("</select></label>")
    if note:
        o.append(f'<span class="lh-sub v2-spick-note">{clean(note)}</span>')
    o.append("</div>")
    return "".join(o)


def _spane(key: str, season: str, default: str, ref, html_fn) -> str:
    """One season's pane: inline, or (a published past season) its part's ref
    and a loading line, filled when it is picked."""
    hid = "" if season == default else " hidden"
    attr = f'data-spick-of="{clean(key)}|{clean(season)}"'
    if ref is not None and season != default:
        return (f'<div {attr} data-part=\'{clean(json.dumps(ref, separators=(",", ":")))}\'{hid}>'
                '<p class="v2-lg-load">Loading the season&hellip;</p></div>')
    return f'<div {attr}{hid}>{html_fn()}</div>'


def past_seasons(model: dict, which: str) -> dict:
    """_past_seasons, the managers' names in their colors."""
    return {se: _painted(h, model) for se, h in _past_seasons(model, which).items()}


def _past_seasons(model: dict, which: str) -> dict:
    """{season: its pane's HTML} for every season but the default one, of
    "draft", "trades" (History) or "potw" (Awards): publish seals each."""
    if which == "draft":
        return {x["season"]: draft_season_html(x) for x in model["seasons"] if x["season"] != model["default"]}
    if which == "trades":
        seasons = list(dict.fromkeys(it["season"] for it in model["items"]))
        default, _n = spick_default(seasons, model.get("current") or "", "trade")
        return {se: trades_season_html(model, se) for se in seasons if se != default}
    if which == "potw":
        seasons = [x["season"] for x in model["potw"] if x["rows"]]
        default, _n = spick_default(seasons, model.get("potw_current") or "", "Player of the week")
        return {x["season"]: potw_season_html(x) for x in model["potw"] if x["rows"] and x["season"] != default}
    raise ValueError(f"no season picker {which!r}")


def chip_html(h: dict, chip: str, mono, season_refs: dict = None) -> str:
    """_chip_html, the managers' names in their colors."""
    return _painted(_chip_html(h, chip, mono, season_refs), h.get(chip) or {})


def _chip_html(h: dict, chip: str, mono, season_refs: dict = None) -> str:
    """One History chip's HTML, from view.league_history's model. 5d1:
    season_refs {season: part ref} for a SEASONAL chip, published."""
    if chip == "champions":
        return _champions(h["champions"], mono)
    if chip == "alltime":
        return _alltime(h["alltime"], mono)
    if chip == "h2h":
        return _h2h(h["h2h"], mono)
    if chip == "records":
        return _records(h["records"])
    if chip == "draft":
        return _draft(h["draft"], season_refs)
    if chip == "trades":
        return _trades(h["trades"], season_refs)
    raise ValueError(f"no History chip {chip!r}")


def _history(lg: dict, mode: str) -> str:
    chips = lg["chips"]
    o = ['<div class="v2-lg-chips" role="group" aria-label="History">']
    for i, (k, lab) in enumerate(chips):
        o.append(f'<button type="button" class="v2-fchip" data-lhchip="{k}" aria-pressed="{"true" if i == 0 else "false"}">'
                 f"{clean(lab)}</button>")
    o.append("</div>")
    parts = lg.get("parts") or {}
    have = bool(parts) if mode == "publish" else bool(lg.get("history"))
    msg = ("Loading this part of the history&hellip;" if have else
           "The history is not in this build: its file was not built with this page.")
    for i, (k, _lab) in enumerate(chips):
        ref = parts.get(k)
        attr = f" data-part='{clean(json.dumps(ref, separators=(',', ':')))}'" if (mode == "publish" and ref) else ""
        o.append(f'<div class="v2-lg-hist" data-lhchip-of="{k}"{attr}{"" if i == 0 else " hidden"}>'
                 f'<p class="v2-lg-load">{msg}</p></div>')
    return "".join(o)


def templates(lg: dict, mono) -> str:
    """The preview's History, every chip's HTML in a <template>, and the
    Awards segment's (plaintext, this machine only); the published page never
    carries them."""
    out = ""
    if lg.get("awards_html"):
        out += f'<template id="v2-lg-awards">{lg["awards_html"]}</template>'
    if lg.get("money_html"):                                     # MV1
        out += f'<template id="v2-lg-money">{lg["money_html"]}</template>'
    h = lg.get("history")
    if not h:
        return out
    return out + "".join(f'<template id="v2-lg-{k}">{chip_html(h, k, mono)}</template>' for k, _lab in h["chips"])


def league_screen(vm: dict, ids, info, mono, chart, doc: str, chev: str) -> str:
    lg = vm["league"]
    o = ['<section class="v2-screen" data-route="league" hidden><div class="v2-stack"><div class="v2-sec">',
         '<div class="lh-seg" role="tablist" data-seg="league">']
    for i, (k, lab) in enumerate(lg["segs"]):
        o.append(f'<button type="button" role="tab" data-pane="{k}" aria-selected="{"true" if i == 0 else "false"}">'
                 f"{clean(lab)}</button>")
    o.append("</div>")
    o.append('<div class="v2-lg-pane" data-pane-of="standings">' + _standings(lg, ids, info, mono, chart) + "</div>")
    o.append('<div class="v2-lg-pane" data-pane-of="money" hidden>' + page_money.money_pane(lg, vm["mode"]) + "</div>")
    o.append('<div class="v2-lg-pane" data-pane-of="history" hidden>' + _history(lg, vm["mode"]) + "</div>")
    o.append('<div class="v2-lg-pane" data-pane-of="awards" hidden>' + _awards_pane(lg, vm["mode"]) + "</div>")
    o.append('<div class="v2-lg-pane" data-pane-of="archive" hidden>' + _archive(lg["archive"], doc, chev, vm["engine_line"]) + "</div>")
    o.append("</div></div></section>")
    return names.paint("".join(o), names.of(vm["teams"]))


def money_html(mv: dict, mono) -> str:
    """MV1: League > Money's part (page_money.money_html), the team cells as
    every League table prints them (_mgr)."""
    return _painted(page_money.money_html(mv, lambda t: _mgr(t, mono)), mv)
