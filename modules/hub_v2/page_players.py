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
  var c=e.target.closest('[data-cq],[data-co],[data-cpin],.pc-cs');if(!c){return;}
  var a=c.classList.contains('pc-cs')?c.closest('.pc-cal'):document.querySelector('[data-cal="'+c.getAttribute('data-cid')+'"]');
  if(!a){return;}var C=calOf(a),r;
  if(c.hasAttribute('data-cpin')){C.pin=C.pin?null:C.sel;C.n=null;calDraw(a);return;}
  if(c.hasAttribute('data-cq')){r=c.getAttribute('data-cq').split('-');C.on=c;calPick(a,+r[0],+r[1]);return;}
  if(c.hasAttribute('data-co')){r=c.getAttribute('data-co').split('-');calOut(a,c,+r[0],+r[1]);return;}
  r=[].indexOf.call(a.querySelectorAll('.pc-cs'),c);if(C.rows[r].n){C.on=null;calPick(a,C.rows[r].a,C.rows[r].a+C.rows[r].n-1);}});
// CC1: the career calendar. Every number is the row's own (data-v); glog.cal_summary makes the career's the same way
function calOf(a){
  if(a._c){return a._c;}
  var C=a._c={g:[],rows:[],sel:null,pin:null,on:null,n:null,hi:a.getAttribute('data-hi')},rs=a.querySelectorAll('.pc-cr');
  for(var i=0;i<rs.length;i++){
    var r=rs[i],v=r.getAttribute('data-v'),n=r.getAttribute('data-d')?r.getAttribute('data-d').split(','):[],m=r.getAttribute('data-m').split(','),
      o=r.getAttribute('data-o'),z=Date.parse(r.getAttribute('data-d0')+'T12:00:00Z'),cs=r.querySelectorAll('.pc-cc>i');
    v=v.split(',');
    C.rows.push({row:r,a:C.g.length,n:n.length,all:cs.length,el:r.querySelector('.pc-cc'),cells:cs,s:r.getAttribute('data-s'),f:r.getAttribute('data-f')});
    for(var j=0;j<n.length;j++){C.g.push({f:v[j]===''?null:+v[j],t:z+n[j]*86400000,o:o.charAt(j)==='-'?null:m[+o.charAt(j)],r:i,el:cs[j]});}
  }
  C.sel=[0,C.g.length-1];C.avg=calSum(C,0,C.g.length-1).avg;return C;
}
function calDay(t,y){return new Date(t).toLocaleDateString('en-US',y===0?{month:'short',day:'numeric',timeZone:'UTC'}:
  {month:'short',day:'numeric',year:'numeric',timeZone:'UTC'});}
function calRow(C,a,b){for(var i=0;i<C.rows.length;i++){if(C.rows[i].n&&C.rows[i].a===a&&C.rows[i].a+C.rows[i].n-1===b){return C.rows[i];}}return null;}
function calSum(C,a,b){
  var s={n:b-a+1,p:0,sum:0,hi:0,best:null,out:0,own:{},avg:null},run=0;
  for(var i=a;i<=b;i++){var g=C.g[i];if(g.f===null){run++;s.out=Math.max(s.out,run);continue;}
    run=0;s.p++;s.sum+=g.f;if(+calF(g.f)>=+C.hi){s.hi++;}if(!s.best||g.f>s.best.f){s.best=g;}
    if(g.o){var w=s.own[g.o]=s.own[g.o]||[0,0];w[0]++;w[1]+=g.f;}}
  if(s.p){s.avg=s.sum/s.p;}
  var y=calRow(C,a,b);s.at=y&&y.f!=='\u2014'?y.f:s.avg===null?'\u2014':calF(s.avg);return s;
}
function calName(C,a,b){
  var p=C.g[a],q=C.g[b],x=C.rows[p.r],y=C.rows[q.r];
  if(a===0&&b===C.g.length-1){return 'Career';}
  if(a===x.a&&b===y.a+y.n-1){return x===y?x.s:x.s+' to '+y.s;}
  return calDay(p.t,new Date(p.t).getUTCFullYear()===new Date(q.t).getUTCFullYear()?0:1)+' to '+calDay(q.t);
}
function calEl(t,c,x){var e=document.createElement(t);if(c){e.className=c;}if(x!==undefined){e.textContent=x;}return e;}
// one decimal as the engine prints it (Python's): an exact half (43.25) goes to the even digit
function calF(x){return (x*4%2===1?2*Math.round(x*5)/10:x).toFixed(1);}
function calRows(C,s,whole){
  var d=s.avg===null?0:s.avg-C.avg,v=calF(Math.abs(d));
  return [['FPPG',s.at,whole||s.avg===null?'':(v==='0.0'?'':d>0?'+':'\u2212')+v+' vs career'],
    ['Played',String(s.p),'of '+s.n+' games'],['Missed',calF(100*(s.n-s.p)/s.n)+'%','of games'],
    ['Best game',s.best?calF(s.best.f):'\u2014',s.best?calDay(s.best.t):''],
    [C.hi+'+ games',s.p?calF(100*s.hi/s.p)+'%':'\u2014','of games played'],
    ['Longest out',String(s.out),s.out===1?'game in a row':'games in a row']];
}
function calOwn(s){
  var k=Object.keys(s.own);if(!k.length){return null;}
  k.sort(function(x,y){return s.own[y][0]-s.own[x][0]||(x<y?-1:1);});
  var w=calEl('div','pc-cow');w.appendChild(calEl('span','lh-label','While on a roster here'));
  k.forEach(function(m){var v=s.own[m],r=calEl('div');r.appendChild(calEl('b','',m));
    r.appendChild(calEl('span','',v[0]+(v[0]===1?' game':' games')+' \u00b7 '+calF(v[1]/v[0])+' FPPG'));w.appendChild(r);});
  return w;
}
function calDraw(a){
  var C=calOf(a),id=a.getAttribute('data-cal'),p=document.querySelector('[data-calp="'+id+'"]'),b=p.querySelector('[data-cb]'),
    A=C.sel[0],B=C.sel[1],whole=A===0&&B===C.g.length-1,P=C.pin,i,g;
  for(i=0;i<C.g.length;i++){g=C.g[i].el;g.classList.toggle('pc-in',i>=A&&i<=B);g.classList.toggle('pc-pn',!!P&&i>=P[0]&&i<=P[1]);}
  a.classList.toggle('pc-rng',!whole);
  var on=a.querySelector('.pc-on');if(on){on.classList.remove('pc-on');}
  var qs=document.querySelectorAll('[data-cid="'+id+'"]:not([data-cpin])');
  for(i=0;i<qs.length;i++){qs[i].setAttribute('aria-pressed',String(qs[i]===C.on));}
  b.textContent='';var pin=p.querySelector('[data-cpin]'),t=p.querySelector('.pc-ct');
  pin.hidden=A===B&&!P;pin.textContent=P?'Clear the comparison':'Pin to compare';pin.setAttribute('aria-pressed',String(!!P));
  var s=calSum(C,A,B);
  var pick=P&&P[0]===A&&P[1]===B;                 // CV1: just pinned: his numbers stay until there's a second stretch
  if(P&&!pick){
    var q=calSum(C,P[0],P[1]),x=calRows(C,q,true),y=calRows(C,s,true),T=calEl('table','lh-table pc-cc2'),h=calEl('tr');
    t.textContent=C.n?C.n[2]:'Two stretches';
    [' ',C.n?C.n[0]:calName(C,P[0],P[1]),C.n?C.n[1]:A===B?C.g[A].el.getAttribute('data-l'):calName(C,A,B)].forEach(function(v){h.appendChild(calEl('th','',v));});
    T.appendChild(calEl('thead')).appendChild(h);var tb=T.appendChild(calEl('tbody'));
    x.forEach(function(v,k){var r=tb.appendChild(calEl('tr'));r.appendChild(calEl('td','',v[0]));
      r.appendChild(calEl('td','',k===1?v[1]+' '+v[2].replace(' games',''):v[1]));r.appendChild(calEl('td','',k===1?y[k][1]+' '+y[k][2].replace(' games',''):y[k][1]));});
    b.appendChild(T);return;
  }
  if(A===B){
    g=C.g[A];t.textContent=C.t||g.el.getAttribute('data-l');g.el.classList.add('pc-on');
    b.appendChild(calEl('span','lh-sub',(C.t?g.el.getAttribute('data-l')+' \u00b7 ':'')+C.rows[g.r].s+(g.o?' \u00b7 on '+g.o+'\u2019s roster':'')));return;
  }
  t.textContent=C.t||calName(C,A,B);if(pick){b.appendChild(calEl('span','lh-sub','Pinned. Now pick another stretch.'));}
  var w=b.appendChild(calEl('div','pc-cts'));
  calRows(C,s,whole).forEach(function(v){var k=w.appendChild(calEl('div','lh-kpi lh-kpi--nested'));
    k.appendChild(calEl('span','lh-label',v[0]));k.appendChild(calEl('span','lh-kpi__value',v[1]));k.appendChild(calEl('span','lh-sub',v[2]));});
  var o=calOwn(s),z=calRow(C,A,B);
  if(z){                                   // one whole season: the old By season table's other facts
    var u=b.appendChild(calEl('div','pc-cow'));
    [['Minutes a game','data-mn'],['NBA rank by FPPG','data-rk'],['In this league','data-lg']].forEach(function(v){
      var x=z.row.getAttribute(v[1]);if(x==='\u2014'){return;}
      var r=u.appendChild(calEl('div'));r.appendChild(calEl('span','',v[0]));r.appendChild(calEl('b','',x));});
  }
  if(o){b.appendChild(o);}
}
function calPick(a,x,y){var C=calOf(a);C.t=null;if(C.n){C.pin=null;C.n=null;}C.sel=[Math.min(x,y),Math.max(x,y)];calDraw(a);}
// the games he played either side of a long absence: the last 15 before it, pinned, and the first 15 after
function calOut(a,b,x,y){
  var C=calOf(a),k=+a.getAttribute('data-side'),i,n=0,m=0,p=x,q=y;
  for(i=x-1;i>=0&&n<k;i--){if(C.g[i].f!==null){n++;p=i;}}
  for(i=y+1;i<C.g.length&&m<k;i++){if(C.g[i].f!==null){m++;q=i;}}
  C.on=b;C.n=null;C.pin=null;C.t=null;
  if(n&&m){C.pin=[p,x-1];C.sel=[y+1,q];
    C.n=[n+(n===1?' game':' games')+' before',m+(m===1?' game':' games')+' after',b.textContent+' missed'];}
  else{C.sel=n?[p,x-1]:[y+1,q];                     // CV1: no game on one side: say so
    C.t=n?'Last '+n+(n===1?' game':' games')+' before it, none since':'First '+m+(m===1?' game':' games')+' after it, none before';}
  calDraw(a);
}
// where a finger is: the nearest season's row, then the square across it
function calAt(C,x,y){
  var best=null,bd=1/0;C.rows.forEach(function(r){var z=r.el.getBoundingClientRect(),d=Math.abs(y-(z.top+z.bottom)/2);if(d<bd){bd=d;best=[r,z];}});
  var r=best[0],k=Math.max(0,Math.min(r.all-1,Math.floor((x-best[1].left)/best[1].width*r.all)));
  return {i:r.a+Math.max(0,Math.min(r.n-1,k)),cell:r.cells[k],to:k>=r.n};
}
var calD=null;
document.addEventListener('pointerdown',function(e){var c=e.target.closest&&e.target.closest('.pc-cc');
  if(!c||e.button){return;}var a=c.closest('.pc-cal'),C=calOf(a);if(!C.g.length){return;}
  calD={a:a,h:calAt(C,e.clientX,e.clientY),x:e.clientX,m:false};});
document.addEventListener('pointermove',function(e){
  if(!calD||!calD.m&&Math.abs(e.clientX-calD.x)<4){return;}
  calD.m=true;var C=calOf(calD.a);C.on=null;calPick(calD.a,calD.h.i,calAt(C,e.clientX,e.clientY).i);});
document.addEventListener('pointerup',function(){
  if(!calD){return;}var d=calD,C=calOf(d.a);calD=null;if(d.m){return;}
  C.on=null;
  calPick(d.a,d.h.i,d.h.i);
  if(d.h.to){d.a.querySelector('.pc-on').classList.remove('pc-on');d.h.cell.classList.add('pc-on');        // a game to come
    document.querySelector('[data-readout="'+d.a.getAttribute('data-cal')+'"]').textContent=d.h.cell.getAttribute('data-l');
    document.querySelector('[data-calp="'+d.a.getAttribute('data-cal')+'"] [data-cb]').textContent='';}
});
document.addEventListener('pointercancel',function(){calD=null;});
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


def head_html(title: str, info: str = "", meta: str = "", pad: bool = False) -> str:
    """R4 (rule A.3): a card's header -- the eyebrow, the InfoTip right after it, at
    most one short meta on the right."""
    return (f'<div class="lh-sechead{" v2-pad" if pad else ""}"><h2 class="lh-eyebrow">{clean(title)}</h2>{info}'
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
    a per-game / totals toggle. Why a dash is a dash is in each column's own
    definition (R4, rule A.6: infotips.columns_flat joins pcols.WHY); a reason that
    is this build's alone (the player cards weren't built) still shows here."""
    from .pcols import WHY
    o = [head_html(f"Players \u00b7 {g['label']}", tip_html(f"tip-pg-{clean(g['key'])}", *tip("players_group")), pad=True)]
    if g["key"] == "box":
        o.append('<div class="v2-fchips v2-pad" role="tablist" aria-label="Box score">'
                 '<button type="button" class="v2-fchip" data-boxv="pg" aria-pressed="true">Per game</button>'
                 '<button type="button" class="v2-fchip" data-boxv="tot" aria-pressed="false">Totals</button></div>'
                 f'<div data-boxpane="pg">{_gtable(g, "cells", "box")}</div>'
                 f'<div data-boxpane="tot" hidden>{_gtable(g, "tot", "boxtot")}</div>')
    else:
        o.append(_gtable(g, "cells", g["key"]))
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


TABS = (("season", "Season"), ("sched", "Schedule"), ("career", "Career"), ("keeper", "Keeper"),
        ("history", "History"))


def _season_html(s: dict, ids, tcls: str) -> str:
    o = ['<div class="v2-pane" data-pane-of="season"><section class="lh-card v2-gap8"><div class="lh-kpis">'
         + _kpi(s["kpis"][0], ids, "fppg") + _kpi(s["kpis"][1], ids) + _kpi(s["kpis"][2], ids)
         + _kpi(s["kpis"][3], ids) + "</div>"
         + (f'<span class="lh-sub">{clean(s["league"])}</span>' if s["league"] else "")
         + (f'<span class="v2-kpi-head"><span class="lh-sub">{clean(s["minutes"])}</span>{_info(ids, "min")}</span>'
            if s.get("minutes") else "") + "</section>"]
    o.append('<section class="lh-card v2-gap8">' + head_html("Attributes", _info(ids, "grades"), "vs rostered players"))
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
    o = ['<div class="v2-pane" data-pane-of="sched" hidden><section class="lh-card v2-gap8">'
         + head_html("Schedule", _info(ids, "card_sched"), "every week left")]
    al = sc.get("all") or {"error": "The schedule couldn't update on this run.", "rows": []}
    if al["error"]:
        o.append(f'<p class="v2-p">{clean(al["error"])}</p></section></div>')
        return "".join(o)
    if sc["error"]:
        o.append(f'<p class="v2-p">{clean(sc["error"])}</p>')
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
            o.append(f'<div class="{cls.strip()}"><span>{clean(c["dow"])}</span><span>{clean(c["d"])}</span>'
                     + (f'<b>{clean(c["opp"])}</b>' if c["opp"] else "") + "</div>")
        o.append("</div></div></div>")
    o.append("</div>")
    if not sc["error"]:                           # the card's last line (rule A.6); the colours are the InfoTip's
        o.append(f'<p class="lh-sub pc-vonly">How he&rsquo;d fit <b>{_vu(sc["fit_for"])}</b> (you).</p>'
                 '<p class="lh-sub pc-noview">Pick &ldquo;I&rsquo;m&hellip;&rdquo; to see how he&rsquo;d fit your team.</p>')
    o.append("</section></div>")
    return "".join(o)


def _cal_tiles(s: dict) -> str:
    """CC1: a stretch's six tiles and whose roster he was on (page_players.JS, calTiles, draws the same)."""
    o = ['<div class="pc-cts">' + "".join(
        f'<div class="lh-kpi lh-kpi--nested"><span class="lh-label">{clean(k)}</span>'
        f'<span class="lh-kpi__value">{clean(v)}</span><span class="lh-sub">{clean(t)}</span></div>'
        for k, v, t in s["tiles"]) + "</div>"]
    if s["owners"]:
        o.append('<div class="pc-cow"><span class="lh-label">While on a roster here</span>'
                 + "".join(f"<div><b>{clean(m)}</b><span>{clean(t)}</span></div>" for m, t in s["owners"]) + "</div>")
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
    cal = c["cal"]
    o.append(f'<div class="pc-cal" data-cal="{cid}" data-side="{clean(cal["side"])}" data-hi="{clean(cal["hi"])}">'
             )
    for r in cal["rows"]:
        o.append(f'<div class="pc-cr" data-s="{clean(r["s"])}" data-f="{clean(r["fppg"])}" data-d0="{clean(r["d0"])}" '
                 f'data-d="{clean(r["d"])}" data-v="{clean(r["v"])}" data-m="{clean(r["m"])}" data-o="{clean(r["o"])}" '
                 f'data-mn="{clean(r["t"]["min"])}" data-rk="{clean(r["t"]["rank"])}" data-lg="{clean(r["t"]["league"])}">'
                 f'<span class="pc-cs"><b>{clean(r["s"])}</b> {clean(r["tm"])}</span>'
                 f'<span class="pc-cn"><b>{clean(r["fppg"])}</b> FPPG &middot; {clean(r["t"]["gp"])} GP &middot; {clean(r["miss"])} missed'
                 + (f' &middot; {clean(r["t"]["rank"])}' if r["t"]["rank"] != "\u2014" else "")
                 + f'</span><span class="pc-cc" role="img" '
                 f'aria-label="{clean(r["aria"])}">'
                 + "".join(f'<i class="{x["c"]}" data-l="{clean(x["label"])}"></i>' for x in r["cells"])
                 + "</span></div>")
    o.append("</div>")
    o.append('<span class="lh-sub">Slide across the games for any stretch, or tap one for its points.</span>')
    # CC1: the shortcuts, then the stretch he picked (the whole career until he does)
    q = [f'<button type="button" class="v2-fchip" data-cq="{a}-{b}" data-cid="{cid}" '
         f'aria-pressed="{"true" if i == 0 else "false"}">{clean(t)}</button>' for i, (t, a, b) in enumerate(cal["quick"])]
    o.append('<div class="v2-fchips" role="group" aria-label="Stretch">' + "".join(q) + "</div>")
    if cal["outs"]:
        o.append('<span class="lh-label">Before and after a long absence</span>'
                 '<div class="v2-fchips" role="group" aria-label="Before and after a long absence">'
                 + "".join(f'<button type="button" class="v2-fchip" data-co="{a}-{b}" data-cid="{cid}" '
                           f'aria-pressed="false">{clean(t)}</button>' for t, a, b in cal["outs"]) + "</div>")
    o.append(f'<div class="pc-cp" data-calp="{cid}"><b class="pc-ct" aria-live="polite" data-readout="{cid}">Career</b>'
             '<div data-cb>' + _cal_tiles(cal["sum"]) + "</div>"
             f'<button type="button" class="v2-fchip" data-cpin data-cid="{cid}" aria-pressed="false">Pin to compare</button>'
             "</div></section>")
    o.append("</div>")
    return "".join(o)


def _keeper_html(k: dict, ids) -> str:
    """PC1 s.1c: the keep chance as a tile (R4, rule A.13: the ring is gone) with
    its line and rank, then the team's keeper race and keepers like him."""
    o = ['<div class="v2-pane" data-pane-of="keeper" hidden><section class="lh-card v2-gap8">'
         + head_html("Keeper outlook", _info(ids, "keep")) + '<div class="pc-keep">']
    if k["keep"] != "\u2014":
        o.append('<div class="lh-kpi lh-kpi--nested"><span class="lh-label">Keep chance</span>'
                 f'<span class="lh-kpi__value">{clean(k["keep"])}</span></div>')
    o.append(f'<div class="pc-kline"><span>{clean(k["keep_ctx"])}</span>')
    if k["rank"] != "\u2014":
        o.append(f'<span class="lh-sub">{clean(k["rank"])} &middot; POT {clean(k["pot"])}'
                 + (f' (<span class="lh-delta lh-delta--{clean(k["pot_dir"])}">{clean(k["pot_d"])}</span>)'
                    if k["pot_d"] else "") + "</span>")
    o.append("</div></div></section>")
    y = k.get("why")
    if y:
        o.append('<section class="lh-card v2-gap8">' + head_html(y["title"], _info(ids, "keep_why"), "")
                 + '<div class="pc-why"><div class="pc-wy"><span><b>A typical player</b><span class="lh-sub">'
                 f'On this roster, in his place.</span></span><b class="pc-wt">{clean(y["start"])}</b></div>')
        for x in y["rows"]:
            o.append(f'<div class="pc-wy"><span><b>{clean(x["label"])}</b><span class="lh-sub">{clean(x["sub"])}</span></span>'
                     f'<span class="lh-delta lh-delta--{clean(x["dir"])}">{clean(x["effect"])}</span></div>')
        o.append(f'<div class="pc-wy"><span><b>His keep chance</b></span><b class="pc-wt">{clean(y["total"])}</b></div>'
                 f'</div><p class="v2-p">{clean(y["level"])}</p>'
                 + (f'<p class="v2-p">{clean(y["race"])}</p>' if y["race"] else "") + "</section>")
    r = k.get("race")
    if r:
        o.append('<section class="lh-card v2-gap8">' + head_html(r["title"], _info(ids, "keep_race"), r["spots"])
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
    """One player's card (PC1, direction A): the hero band (Compare in it: R4,
    rule A.7), the OVR / POT / DUR tiles, then Season / Schedule / Career /
    Keeper / History."""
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
.pc-cmp{position:absolute;z-index:3;top:var(--space-4);right:calc(var(--headshot-feature) * -1 + var(--space-16));display:inline-flex;align-items:center;min-height:var(--tap-min);font-size:var(--type-meta-size);font-weight:800;color:var(--ink-on-dark);text-decoration:none}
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
.pc-tile{padding:var(--space-8) var(--space-10);align-items:center;text-align:center}
.pc-tile .v2-kpi-head{justify-content:center}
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
.pc-wkh{display:flex;justify-content:space-between;align-items:baseline;gap:var(--space-8);margin-top:var(--space-8)}
.pc-wkh b{font-family:var(--font-display);font-size:var(--type-display-sm-size)}
.pc-wkh>span{font-size:var(--type-small-size);font-weight:700;color:var(--ink-2);text-align:right}
.pc-wkh em{font-style:normal;color:var(--up)}
.pc-grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:var(--space-2)}
.pc-d{border-radius:var(--radius-6);min-height:var(--tap-min);display:flex;flex-direction:column;align-items:center;justify-content:center;font-size:var(--type-small-size);line-height:1.15;background:var(--line-soft);color:var(--ink-3);font-weight:700;text-align:center;overflow-wrap:anywhere}
.pc-d b{font-family:var(--font-display);font-size:var(--type-meta-size);color:inherit}
.pc-d.pc-g{background:var(--surface-sunken);color:var(--ink-2)}
.pc-d.pc-past{opacity:0.4}
.pc-d.pc-b2b{box-shadow:inset 0 calc(var(--space-4) * -1) 0 var(--seq-3)}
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
.pc-wkr{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1.15fr) minmax(0,0.45fr) minmax(0,0.5fr) minmax(0,2fr);gap:var(--space-6);align-items:center;width:100%;min-height:var(--tap-min);border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-meta-size);text-align:left}
button.pc-wkr{all:unset;box-sizing:border-box;position:relative;display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1.15fr) minmax(0,0.45fr) minmax(0,0.5fr) minmax(0,2fr);gap:var(--space-6);align-items:center;width:100%;min-height:var(--tap-min);border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-meta-size);cursor:pointer}
button.pc-wkr[aria-expanded="true"]{background:var(--surface-subtle)}
button.pc-wkr:focus-visible{outline:var(--space-2) solid var(--accent);outline-offset:calc(var(--space-2) * -1)}
.pc-wkhd{border-top:0;min-height:0;font-size:var(--type-small-size);font-weight:800;color:var(--ink-3)}
.pc-wkr b{font-family:var(--font-display);white-space:nowrap}
.pc-wkl{font-style:normal;font-size:var(--type-small-size);font-weight:800;color:var(--ink-2);background:var(--surface-sunken);border-radius:var(--radius-pill);padding:0 var(--space-6);margin-left:var(--space-4)}
.pc-wkl.pc-now{background:var(--ink);color:var(--surface)}
.pc-opps{overflow-wrap:anywhere;color:var(--ink-2)}
.pc-wkg{padding:var(--space-6) 0 var(--space-10)}
.pc-cal{display:flex;flex-direction:column;gap:var(--space-4);cursor:pointer}
.pc-cal{gap:var(--space-8)}
.pc-wy{display:flex;justify-content:space-between;align-items:center;gap:var(--space-12);padding:var(--space-8) 0;border-bottom:var(--hairline) solid var(--line-soft)}
.pc-wy>span:first-child{display:flex;flex-direction:column;min-width:0}
.pc-wy>.lh-delta,.pc-wt{flex:none;font-variant-numeric:tabular-nums}
.pc-cr{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:var(--space-2) var(--space-8);align-items:baseline}
.pc-cs,.pc-cn{font-size:var(--type-small-size);color:var(--ink-2);font-variant-numeric:tabular-nums;white-space:nowrap}
.pc-cs{overflow:hidden;text-overflow:ellipsis}
.pc-cs>b,.pc-cn>b{font-weight:800;color:var(--ink)}
.pc-cr>.pc-cc{grid-column:1/-1}
.pc-cc{display:flex;gap:var(--hairline);height:var(--space-16);touch-action:pan-y;user-select:none;-webkit-user-select:none}
.pc-rng .pc-cc>i{opacity:.22}
.pc-rng .pc-cc>i.pc-in,.pc-rng .pc-cc>i.pc-pn,.pc-rng .pc-cc>i.pc-on{opacity:1}
.pc-cp{display:flex;flex-direction:column;gap:var(--space-8);align-items:flex-start;border-top:var(--hairline) solid var(--line);padding-top:var(--space-10)}
.pc-cp>[data-cb]{width:100%;display:flex;flex-direction:column;gap:var(--space-10)}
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
.pc-cc>i.pc-on{outline:var(--space-2) solid var(--ink-strong)}
@media (min-width:{{bp-wide}}){
 .pc-tabs{top:calc(var(--tap-min) + var(--space-8) + var(--hairline))}
}
"""


def card_css(managers) -> str:
    """CARD_CSS plus the viewer's fit colours: manager i's letters are the
    day's classes f<i>s (a start: green), f<i>o (only by benching someone:
    the slate scale's middle; yellow means a light day only, rule A.11); the "I'm..." pick (#hub[data-viewer]) chooses whose."""
    rules = []
    for i, m in enumerate(managers):
        v = f'#hub[data-viewer="{m}"]'
        rules.append(f"{v} .pc-d.f{i}s{{background:var(--grade-a-tint);color:var(--grade-a)}}"
                     f"{v} .pc-d.f{i}o{{background:var(--seq-2);color:var(--ink-strong)}}")
    return CARD_CSS + "".join(rules)
