"""
hub_v2/page_sched.py -- THE RENDERER for Team > Schedule (5d2 s.1, the mock Nick
approved 11-21 with his changes) and Matchups > Next week (s.2). page.py's
rules carry over: every printed value is an engine string through clean();
no arithmetic; no hex and no px in the CSS; every header opens its
definition (infotips.COLUMNS "sched", "sgrid", "splay").

    schedule_pane(sp, team)   the team page's Schedule pane (R2b, the mock
                              Nick approved 12-13, screens C and D): the week
                              chips, each with its startable games, opening on
                              the week a pickup can still change, and a
                              Playoffs chip; one week card (the big number,
                              the rank badge, the league average, the opponent
                              and the difference, six label-only tiles, the
                              Preview's day bars: tap a day); Fill the gaps
                              (that week only); Who plays when (folded); the
                              Playoffs chip's table, week by week under its
                              stage
    next_week(nw, teams)      Matchups > Next week (between This week and
                              Last week)
    next_page(card, nw, ...)  a next-week matchup's preview: both teams' day
                              strips side by side
"""

from __future__ import annotations

from .text import clean, colh, colh_btn
from .page_stats import _rk                     # R2b (rule A.8): the one rank badge
from . import tones

CSS = """
.v2-sup{color:var(--up)} .v2-sdown{color:var(--down)}
.v2-strip{display:grid;gap:var(--space-2);align-items:end;grid-template-columns:repeat(var(--n),minmax(0,1fr))}
button.v2-sday{all:unset;box-sizing:border-box;display:flex;flex-direction:column;align-items:stretch;cursor:pointer;min-height:var(--tap-min);min-width:0}
.v2-sday[aria-pressed="true"] .v2-slab{background:var(--dark);color:var(--ink-on-dark);border-radius:var(--radius-3)}
.v2-sstack{display:flex;flex-direction:column-reverse;gap:var(--space-2);height:calc(var(--space-6) * 10 + var(--space-2) * 9)}
.v2-sc{height:var(--space-6);border-radius:var(--radius-3);flex:none}
.v2-sc-s{background:var(--team,var(--ink-2))}
.v2-sc-q{background:var(--team-tint,var(--track));box-shadow:inset 0 0 0 var(--hairline) var(--team,var(--ink-2))}
.v2-sc-e{box-shadow:inset 0 0 0 var(--hairline) var(--down);background:var(--status-out-tint)}
.v2-sc-i{background:var(--axis-strong)}
.v2-sline{border-top:var(--space-2) solid var(--ink);margin:var(--space-2) 0}
.v2-sover{display:flex;flex-direction:column-reverse;gap:var(--space-2);min-height:calc(var(--space-6) * 3 + var(--space-2) * 2)}
.v2-slab{font-size:var(--type-small-size);font-weight:700;color:var(--ink-2);text-align:center;line-height:1.2;padding:var(--space-2) 0}
.v2-slab small{display:block;font-size:var(--type-small-size);font-weight:600;color:var(--ink-3)}
.v2-sn{font-size:var(--type-small-size);font-weight:800;text-align:center;color:var(--ink);min-height:var(--space-14)}
.v2-sn-l{color:var(--status-q)} .v2-sn-i{color:var(--ink-3)}
.v2-soff{font-size:var(--type-small-size);color:var(--ink-3);text-align:center;font-weight:700;overflow-wrap:anywhere}
.v2-smark{font-size:var(--type-small-size);font-weight:800;color:var(--ink-3);text-align:center;min-height:var(--space-14)}
.v2-slegend{display:flex;flex-wrap:wrap;gap:var(--space-12);font-size:var(--type-meta-size);color:var(--ink-2)}
.v2-slegend i{display:inline-block;width:var(--space-12);height:var(--space-8);border-radius:var(--radius-3);margin-right:var(--space-4);vertical-align:middle}
.v2-sdd{background:var(--surface-subtle);border-radius:var(--radius-6);padding:var(--space-10);font-size:var(--type-body-size)}
.v2-sdd h4{margin:0 0 var(--space-4);font-size:var(--type-body-size)}
.v2-sdd p{margin:var(--space-2) 0;color:var(--ink-2)}
.v2-sgrid{border-collapse:separate;border-spacing:0;font-variant-numeric:tabular-nums}
.v2-sgrid th{font-size:var(--type-small-size);color:var(--ink-3);font-weight:700;padding:0;text-align:center;min-width:var(--tap-min)}
.v2-sgrid th .v2-colh{min-width:var(--tap-min)}
.v2-sgrid th small{display:block;font-size:var(--type-small-size);font-weight:600}
.v2-sgrid th.v2-sh-light{color:var(--status-q)} .v2-sgrid th.v2-sh-over{color:var(--ink-strong)}
.v2-sgrid th.v2-sh-today{box-shadow:inset 0 calc(-1 * var(--space-2)) 0 var(--ink)}
.v2-sgrid td{text-align:center;padding:0;height:var(--tap-min);border-bottom:var(--hairline) solid var(--line-soft);font-size:var(--type-meta-size);min-width:var(--tap-min);position:relative}
.v2-sgrid .v2-sticky{position:sticky;left:0;background:var(--surface);text-align:left;min-width:calc(var(--tap-min) * 3);max-width:calc(var(--tap-min) * 3);padding-right:var(--space-6);z-index:1}
.v2-sgrid td.v2-sticky .lh-name,.v2-sgrid td.v2-sticky b{display:block;white-space:normal;overflow-wrap:anywhere}
.v2-sgrid td.v2-sticky .lh-sub{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.v2-sgrid tr.v2-sdim td{opacity:.55}
.v2-sgrid tr.v2-sdim td.v2-sticky{opacity:1}
.v2-sgrid tr.v2-sdim td.v2-sticky .lh-sub{color:var(--down)}
.v2-sgrid td.v2-stot{font-weight:800}
.v2-sgrid td.v2-sspan{font-size:var(--type-meta-size);color:var(--ink-3);text-align:left;padding-left:var(--space-6);font-weight:600}
.v2-sgrid td.v2-sest{box-shadow:inset 0 0 0 var(--hairline) var(--axis-strong)}
.v2-sdot{display:inline-block;width:var(--space-12);height:var(--space-12);border-radius:var(--radius-pill);vertical-align:middle}
.v2-sd-s{background:var(--team,var(--ink-2))}
.v2-sd-q{background:linear-gradient(90deg,var(--team,var(--ink-2)) 50%,var(--team-tint,var(--track)) 50%);box-shadow:inset 0 0 0 var(--hairline) var(--team,var(--ink-2))}
.v2-sd-i{box-shadow:inset 0 0 0 var(--space-2) var(--axis-strong)}
.v2-sx{color:var(--down);font-weight:800;font-size:var(--type-small-size)}
.v2-sb2b{position:absolute;left:0;top:50%;width:var(--space-14);margin-left:calc(-1 * var(--space-6));border-top:var(--space-2) solid var(--axis-strong)}
.v2-swpane[hidden]{display:none}
.v2-nwside{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:var(--space-8);align-items:center}
.v2-nwboth{display:grid;grid-template-columns:minmax(0,1fr);gap:var(--space-16)}
@media (min-width:{{bp-mid}}){.v2-nwboth{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}
.v2-nxnote{font-size:var(--type-meta-size);color:var(--ink-2);margin:0;line-height:var(--type-meta-lh)}
.v2-nxcard,.v2-nxcard *{text-decoration:none}
.v2-lcard .lh-mrow__name{white-space:normal;overflow:visible;text-overflow:clip}
.v2-sw,.v2-sw-pane{display:flex;flex-direction:column;gap:var(--space-14);min-width:0}
.v2-sw .lh-sechead{justify-content:flex-start}
.v2-sw .lh-sechead>.lh-meta{margin-left:auto;text-align:right}
.v2-wchips{display:flex;gap:var(--space-8);overflow-x:auto;scrollbar-width:none;padding-right:var(--space-24);-webkit-mask-image:linear-gradient(90deg,black 85%,transparent);mask-image:linear-gradient(90deg,black 85%,transparent)}
button.v2-wchip{all:unset;box-sizing:border-box;flex:none;display:flex;flex-direction:column;align-items:center;justify-content:center;min-height:var(--tap-min);padding:var(--space-6) var(--space-14);border-radius:var(--radius-12);background:var(--surface);border:var(--hairline) solid var(--line);cursor:pointer}
.v2-wchip span{font-size:var(--type-small-size);font-weight:700;color:var(--ink-3);white-space:nowrap}
.v2-wchip b{font-family:var(--font-display);font-size:var(--type-display-sm-size);line-height:var(--type-display-sm-lh);font-weight:700;color:var(--ink);white-space:nowrap}
.v2-wchip[aria-pressed="true"]{background:var(--dark);border-color:var(--dark)}
.v2-wchip[aria-pressed="true"] span,.v2-wchip[aria-pressed="true"] b{color:var(--ink-on-dark)}
.v2-wbig{display:flex;justify-content:space-between;align-items:center;gap:var(--space-12)}
.v2-wbig>span:first-child{display:flex;flex-direction:column}
.v2-wnum{font-size:var(--type-display-hero-size);line-height:var(--type-display-hero-lh);font-weight:700;color:var(--team)}
.v2-wcmp{display:flex;flex-direction:column;align-items:flex-end;gap:var(--space-4);font-size:var(--type-body-size);color:var(--ink-2);text-align:right;min-width:0}
.v2-wcmp .v2-ts-rk{margin-left:0}
.v2-wcmp b{color:var(--ink)}
.v2-wcmp b.v2-sup{color:var(--up)} .v2-wcmp b.v2-sdown{color:var(--down)}
.v2-sw .lh-kpi__value .v2-tone{padding:0 var(--space-4);border-radius:var(--radius-6);white-space:nowrap}
.v2-sw .v2-tone.v2-tone--mid{background:none;color:inherit}
.v2-sw .lh-tiles3+.lh-tiles3{margin-top:calc(-1 * var(--space-2))}
.v2-sday[data-today] .v2-slab{color:var(--ink);font-weight:800}
.v2-gfa{display:flex;justify-content:space-between;align-items:center;gap:var(--space-8);padding:var(--space-8) 0;border-bottom:var(--hairline) solid var(--line-soft)}
.v2-gfa .lh-sub{display:block}
.v2-gfa-n{display:flex;flex-direction:column;align-items:flex-end;text-align:right;white-space:nowrap}
.v2-gfa-n b{font-family:var(--font-display);font-size:var(--type-display-row-size);line-height:var(--type-display-row-lh);font-weight:700}
summary.v2-wpw-s{display:flex;align-items:center;justify-content:space-between;gap:var(--space-8);min-height:var(--tap-min);font-size:var(--type-meta-size);font-weight:700;color:var(--accent);cursor:pointer;list-style:none}
summary.v2-wpw-s::-webkit-details-marker{display:none}
.v2-wpw-chev{transition:transform .15s}
.v2-wpw[open] .v2-wpw-chev{transform:rotate(90deg)}
.v2-po th .v2-colh{flex-direction:column;align-items:flex-end;justify-content:center}
.v2-po th.v2-po-grp .v2-colh{align-items:center}
.v2-po th small{display:block;font-weight:600;text-transform:none;letter-spacing:0;color:var(--ink-2)}
.v2-po th.v2-po-grp{text-align:center;border-bottom:var(--hairline) solid var(--line)}
.v2-po thead tr+tr th:first-child{text-align:right;padding-left:var(--space-6)}
.v2-po .v2-sticky{position:sticky;left:0;background:var(--surface);z-index:1;min-width:calc(var(--tap-min) * 3);max-width:calc(var(--tap-min) * 3)}
.v2-po th.v2-sticky{background:var(--surface-subtle)}
.v2-po tr.lh-inactive .v2-sticky{background:var(--row-inactive)}
.v2-po-nm{display:flex;flex-wrap:wrap;align-items:center;column-gap:var(--space-6);row-gap:var(--space-2)}
.v2-po tr.v2-po-tot td{font-weight:800}
.v2-po td.v2-po-stg{text-align:center;font-weight:800;background:var(--surface-subtle)}
"""

TAP_CLASSES = ("v2-sday", "v2-wchip", "v2-wpw-s")

JS = r"""
// PF1: #/teams/<m>/schedule/<day> (Team > Roster's line): the week holding that
// day, and its day bar's tap open (R2b: the bars replaced the grid here; the tap
// shows the grid's own detail), scrolled into view
window.sdRoute=function(scr,iso){
  if(!iso){return;}var box=scr.querySelector('[data-sched]');if(!box){return;}
  var c=box.querySelector('[data-swpane] .v2-sday[data-sday="'+iso+'"]');if(!c){return;}
  var pn=c.closest('[data-swpane]'),wk=pn.getAttribute('data-swpane');
  var bs=box.querySelectorAll('[data-swk]');for(var i=0;i<bs.length;i++){bs[i].setAttribute('aria-pressed',String(bs[i].getAttribute('data-swk')===wk));}
  var ps=box.querySelectorAll('[data-swpane]');for(var j=0;j<ps.length;j++){ps[j].hidden=ps[j]!==pn;}
  if(c.getAttribute('aria-pressed')!=='true'){c.click();}
  try{c.scrollIntoView({block:'center'});}catch(e){}
};
document.addEventListener('click',function(e){
  var t=e.target.closest?e.target.closest('.lh-seg[data-seg="team"] button[data-pane]'):null;
  if(!t||t.getAttribute('data-pane')==='schedule'||!/^#\/teams\/[^\/?]+\/schedule/.test(location.hash)){return;}
  try{history.replaceState(null,'',location.hash.replace(/\/schedule.*$/,''));}catch(x){}
});
// 5d2 s.1: Team > Schedule -- the week chips and a day's tap (delegated: the
// team page is a lazy screen)
document.addEventListener('click',function(e){
  var c=e.target.closest?e.target.closest('[data-swk]'):null;
  if(c){var box=c.closest('[data-sched]');
    var bs=box.querySelectorAll('[data-swk]');for(var i=0;i<bs.length;i++){bs[i].setAttribute('aria-pressed',String(bs[i]===c));}
    var ps=box.querySelectorAll('[data-swpane]');for(var j=0;j<ps.length;j++){ps[j].hidden=ps[j].getAttribute('data-swpane')!==c.getAttribute('data-swk');}
    return;}
  var d=e.target.closest?e.target.closest('.v2-sday'):null;
  if(d){var pane=d.closest('[data-strip]');var on=d.getAttribute('aria-pressed')!=='true';
    var ds=pane.querySelectorAll('.v2-sday');for(var k=0;k<ds.length;k++){ds[k].setAttribute('aria-pressed','false');}
    var dd=pane.querySelectorAll('[data-sdd]');for(var q=0;q<dd.length;q++){dd[q].hidden=true;}
    if(on){d.setAttribute('aria-pressed','true');var x=pane.querySelector('[data-sdd="'+d.getAttribute('data-sday')+'"]');if(x){x.hidden=false;}}
    return;}
});
"""


def _toned(t, text: str, base: str = "") -> str:
    """A week number with its tone (hub_v2/tones): colour, arrow, aria-label."""
    cls = (base + tones.cls(t)).strip()
    aria = f' aria-label="{clean(t["aria"])}"' if t else ""
    return f'<span class="{cls}"{aria}>{clean(text)}{tones.arrow_html(t)}</span>'


def _strip(days: list, key: str, tcls: str = "", dd: dict = None) -> str:
    """The day bars (the Preview's, R1; Team > Schedule's since R2b): the number over
    each bar counts the day's starts (schedule.strip_day's "lab", amber on a light
    day, a grey "+N" over the idle on an overflow day). Rows of 7 (a 14-day week
    draws two). dd {iso: {"head", "lines"}}: the tap's detail when the page has a
    fuller one (Team > Schedule: the grid's, with who plays and the empty seats)."""
    dd = dd or {}
    o = [f'<div class="{tcls}" data-strip="{clean(key)}">']
    for k in range(0, len(days), 7):
        o.append('<div class="v2-strip" style="--n:7">')
        for x in days[k:k + 7]:
            cells = ("".join('<span class="v2-sc v2-sc-s"></span>' for _ in range(x["s"]))
                     + "".join('<span class="v2-sc v2-sc-q"></span>' for _ in range(x["q"]))
                     + "".join('<span class="v2-sc v2-sc-e"></span>' for _ in range(x["e"])))
            if x["off"]:
                cells = '<span class="v2-soff">no NBA games</span>'
            over = "".join('<span class="v2-sc v2-sc-i"></span>' for _ in range(min(x["i"], 3)))
            lab_cls = {"i": " v2-sn-i", "l": " v2-sn-l"}.get(x["lab_k"], "")       # R1: amber on a light day
            mark = ("~" if x["est"] else "") + ("†" if x["nba"] else "")
            o.append(f'<button type="button" class="v2-sday" data-sday="{clean(x["iso"])}" aria-pressed="false"'
                     + (' data-today="1"' if x.get("today") else "")
                     + f' aria-label="{clean(x["aria"])}"><span class="v2-sn{lab_cls}">{clean(x["lab"])}</span>'
                     f'<span class="v2-sover">{over}</span><span class="v2-sline"></span>'
                     f'<span class="v2-sstack">{cells}</span>'
                     f'<span class="v2-slab">{clean(x["dow"])}<small>{clean(x["d"])}</small></span>'
                     f'<span class="v2-smark">{clean(mark)}</span></button>')
        o.append("</div>")
    for x in days:
        d_ = dd.get(x["iso"]) or x["dd"]
        o.append(f'<div class="v2-sdd" data-sdd="{clean(x["iso"])}" hidden><h4>{clean(d_["head"])}</h4>'
                 + "".join(f'<p><b>{clean(a)}{" (" + clean(n) + ")" if n else ""}:</b> {clean(t)}</p>'
                           for a, n, t in d_["lines"]) + "</div>")
    o.append("</div>")
    return "".join(o)


LEGEND = ('<div class="v2-slegend"><span><i class="v2-sc-s"></i>Starts</span>'
          '<span><i class="v2-sc-q"></i>Starts if the Q plays</span>'
          '<span><i class="v2-sc-e"></i>Empty slot</span>'
          '<span><i class="v2-sc-i"></i>Idle (over the line of 10)</span>'
          '<span><b class="v2-sn-l">3</b> starts on a light day</span>'
          '<span>~ estimated day &middot; &dagger; out tonight (NBA report)</span></div>')


def _grid(p: dict, pl_link) -> str:
    o = ['<div class="v2-scroll"><table class="v2-sgrid"><thead><tr>'
         f'<th class="v2-sticky">{colh_btn("sgrid", "player", "Player")}</th>']
    for h in p["heads"]:
        cls = " ".join(c for c in (("v2-sh-light" if h["kind"] == "light" else "v2-sh-over" if h["kind"] == "over"
                                    else ""), "v2-sh-today" if h["today"] else "") if c)
        mk = ("~" if h["est"] else "") + ("†" if h["nba"] else "")
        o.append(f'<th class="{cls}">' + colh_btn("sgrid", "day", f'{clean(h["dow"])}<small>{clean(h["d"])}'
                                                                f'{clean(mk)}</small>') + "</th>")
    o.append(f'<th>{colh_btn("sgrid", "g", "G")}</th><th>{colh_btn("sgrid", "s", "S")}</th></tr></thead><tbody>')
    il_started = False
    n_days = len(p["heads"])
    for r in p["rows"]:
        if r["il"] and not il_started:
            il_started = True
            o.append(f'<tr><td class="v2-sticky"><b>IL slots</b></td><td class="v2-sspan" colspan="{n_days + 2}">'
                     "don't score while there</td></tr>")
        cells = []
        for c in r["cells"]:
            k = c["c"]
            inner = {"s": '<span class="v2-sdot v2-sd-s" aria-label="starts"></span>',
                     "q": '<span class="v2-sdot v2-sd-q" aria-label="starts if he plays"></span>',
                     "i": '<span class="v2-sdot v2-sd-i" aria-label="idle"></span>',
                     "out": '<span class="v2-sx">OUT</span>', "nba": '<span class="v2-sx">OUT&dagger;</span>',
                     "rest": '<span class="v2-sx">REST</span>',
                     "il": '<span class="v2-sx">IL</span>', "x": "", "": ""}[k]
            b2b = '<span class="v2-sb2b" aria-hidden="true"></span>' if c.get("b2b") else ""
            cells.append(f'<td{" class=" + chr(34) + "v2-sest" + chr(34) if c.get("est") else ""}>{b2b}{inner}</td>')
        o.append(f'<tr{" class=" + chr(34) + "v2-sdim" + chr(34) if r["dim"] else ""}>'
                 f'<td class="v2-sticky">{pl_link(r["name"], r["card"])}<span class="lh-sub">{clean(r["sub"])}</span></td>'
                 + "".join(cells) + f'<td class="v2-stot">{clean(r["g"])}</td><td class="v2-stot">{clean(r["s"])}</td></tr>')
    # R2b (rule A.6): the symbols' legend moved into Who plays when's InfoTip (players_by_day)
    o.append("</tbody></table></div>")
    return "".join(o)


def _kpi(label: str, value_html: str) -> str:
    return (f'<span class="lh-kpi lh-kpi--nested"><span class="lh-label">{label}</span>'
            f'<span class="lh-kpi__value">{value_html}</span></span>')


def _tile_one(x: dict, i: int = 0) -> str:
    """One tile's value, toned when it carries tones (S7): a tile with "parts"
    (Light / overflow) gives part i its own tone."""
    parts = x.get("parts") or [x["v"]]
    ts_ = x.get("tones")
    if not ts_:
        return clean(parts[i])
    return _toned(ts_[i], parts[i])


def _week_card(w: dict, p: dict, r: dict, t: dict, _i) -> str:
    """R2b (screen C): one week. The big number is the week's startable games
    (team colour) with the rank badge, the league average, and the opponent's
    startable games and the difference (schedule.build's "edge", from the two
    shown numbers); six tiles, labels only (their meanings are the InfoTip's);
    the Preview's day bars, the tap showing the grid's detail for that day."""
    op = p["opp"]
    tl = {x["k"]: x for x in p["tiles"]}
    meta = clean(p["sub"]) + (f' &middot; vs {clean(op["text"])}' if op["m"] else "")
    cmp_ = [_rk(r["rk"], r["rk_tone"]), f'<span>League avg {clean(r["avg"])}</span>']
    if op["m"]:
        ed = {"up": ' class="v2-sup"', "down": ' class="v2-sdown"'}.get(r["edge_dir"], "")
        cmp_.append(f'<span><b>{clean(op["text"])}</b> {clean(r["ostarts"])}'
                    + (f' &middot; <b{ed}>{clean(r["edge"])}</b>' if r["edge"] else "") + "</span>")
    else:
        cmp_.append(f'<span>{clean(op["text"])}</span>')
    dd = {c["iso"]: c["dd"] for g in p.get("grid") or [] for c in g["cells"]}
    return ('<section class="lh-card v2-gap8"><div class="lh-sechead">'
            f'<h2 class="lh-eyebrow">{clean(p["label"])}</h2>{_i("startable")}<span class="lh-meta">{meta}</span></div>'
            f'<div class="v2-wbig"><span><b class="lh-dsp v2-wnum">{clean(tl["starts"]["v"])}</b>'
            f'<span class="lh-sub">startable games</span></span><span class="v2-wcmp">{"".join(cmp_)}</span></div>'
            '<span class="lh-tiles3">' + _kpi("Empty slots", _tile_one(tl["empty"]))
            + _kpi("Light days", _tile_one(tl["days"], 0)) + _kpi("Overflow", _tile_one(tl["days"], 1)) + "</span>"
            '<span class="lh-tiles3">' + _kpi("Total games", _tile_one(tl["games"]))
            + _kpi("Idle", _tile_one(tl["idle"])) + _kpi("Proj. points", _tile_one(tl["pts"])) + "</span>"
            '<h3 class="lh-label">Day by day</h3>'
            + _strip(p["strip"], f'{t["slot"]}-{w["w"]}', dd=dd)
            + '<span class="lh-sub">Tap a day for its lineup.</span></section>')     # HC1 T8


def _gaps(pk: dict, pl_link) -> str:
    """R2b: Fill the gaps (was "Where pickups would help"), shorter: the gap days
    as chips (amber on a light day), the adds left and when a claim joins as
    chips, the free agents who play those days, Market in the footer."""
    days = "".join(f'<span class="v2-bchip{" v2-bchip--light" if lt else ""}">{clean(c)}</span>'
                   for c, lt in zip(pk["chips"], pk.get("chip_light") or [False] * len(pk["chips"])))
    more = [pk["adds"], pk["join"]] + ([pk["window"]] if pk.get("now") and pk["window"] else [])
    o = ['<section class="lh-card v2-gap8"><div class="lh-sechead"><h2 class="lh-eyebrow">Fill the gaps</h2>'
         f'<span class="lh-meta">{clean(pk["head"])}</span></div>',
         (f'<div class="v2-bchips">{days}</div>' if days else ""),
         '<div class="v2-bchips">' + "".join(f'<span class="v2-bchip">{clean(x)}</span>' for x in more) + "</div>"]
    for f in pk["fas"]:
        o.append(f'<div class="v2-gfa"><span class="v2-minw">{pl_link(f["name"], f["card"])}'
                 f'<span class="lh-sub">{clean(f["meta"])} &middot; {clean(f["g"])} '
                 f'{"game" if f["g"] == "1" else "games"}</span></span>'
                 f'<span class="v2-gfa-n"><b>{clean(f["n"])}</b><span class="lh-sub">on your gap days</span></span></div>')
    if pk["none"]:
        o.append(f'<p class="v2-p">{clean(pk["none"])}</p>')
    o.append('<div class="lh-divider v2-mfoot"><span class="v2-note">What a pickup is worth: Advice</span>'
             f'<a class="lh-link" href="{clean(pk["href"])}">Market &rsaquo;</a></div></section>')   # HC1 T12; rule A.5
    return "".join(o)


def _who(p: dict, pl_link, _i) -> str:
    """R2b: Who plays when, the players-by-day grid, folded until opened."""
    return ('<section class="lh-card v2-gap8"><div class="lh-sechead"><h2 class="lh-eyebrow">Who plays when</h2>'
            + _i("players_by_day") + f'<span class="lh-meta">{clean(p["nplayers"])} &middot; {clean(p["label"])}</span>'
            '</div><details class="v2-wpw"><summary class="v2-wpw-s"><span>Open the player-by-day grid</span>'
            '<span class="v2-wpw-chev" aria-hidden="true">&rsaquo;</span></summary>'
            + _grid(p, pl_link) + "</details></section>")


def _playoffs(po: dict, pl_link) -> str:
    """R2b (screen D, Nick 12-13): week by week, each week a column under its
    stage (the config's weeks, schedule.build), a long week flagged with its
    days; the names pinned while the table scrolls; an IL slot as its own chip
    (rule A.12); the team's startable per week and per stage."""
    o = ['<section class="lh-card lh-card--flush v2-gap8"><div class="lh-sechead v2-pad"><h2 class="lh-eyebrow">'
         'Playoff and Cup weeks</h2><span class="lh-meta">games he will play</span></div>'
         '<div class="v2-scroll"><table class="lh-table v2-po"><thead><tr>'
         f'<th class="v2-sticky" rowspan="2">{colh_btn("splay", "player", "Player")}</th>']
    for st in po["stages"]:
        o.append(f'<th class="v2-po-grp" colspan="{int(st["n"])}">{colh_btn("splay", st["key"], clean(st["label"]))}</th>')
    o.append("</tr><tr>")
    for c in po["cols"]:
        o.append("<th>" + colh_btn("splay", c["key"], clean(c["label"])
                                   + (f"<small>{clean(c['flag'])}</small>" if c["flag"] else "")) + "</th>")
    o.append("</tr></thead><tbody>")
    for r in po["rows"]:
        o.append(f'<tr{" class=" + chr(34) + "lh-inactive" + chr(34) if r["il"] else ""}><td class="v2-sticky">'
                 f'<span class="v2-po-nm">{pl_link(r["name"], r["card"])}'
                 + ('<span class="lh-status lh-status--il">IL</span>' if r["il"] else "") + "</span></td>"
                 + "".join(f"<td>{clean(c)}</td>" for c in r["cells"]) + "</tr>")
    o.append('<tr class="v2-po-tot"><td class="v2-sticky"><b>Team startable</b></td>'
             + "".join(f"<td>{clean(c)}</td>" for c in po["team"]) + "</tr>"
             '<tr class="v2-po-tot"><td class="v2-sticky"><b>Stage total</b></td>'
             + "".join(f'<td class="v2-po-stg" colspan="{int(st["n"])}">{clean(v)}</td>'
                       for st, v in zip(po["stages"], po["stage_team"]))
             + f'</tr></tbody></table></div><div class="lh-table-note">{clean(po["note"])}</div></section>')
    return "".join(o)


def schedule_pane(sp: dict, t: dict, pl_link, info=None) -> str:
    """The Schedule pane of a team page (vm team page "sched2"; R2b, the mock
    Nick approved 12-13). info(key): the page's InfoTip (startable,
    players_by_day); None draws none."""
    tm = sp["team"]
    po = tm["playoffs"]

    def _i(key: str) -> str:
        return info(key) if info else ""
    o = [f'<div class="{t["cls"]} v2-sw" data-sched="1"><div class="v2-wchips" role="tablist" aria-label="Week">']
    for i, (w, r) in enumerate(zip(sp["weeks"], tm["ov"])):
        o.append(f'<button type="button" class="v2-wchip" data-swk="{w["w"]}" '
                 f'aria-pressed="{"true" if i == sp["open"] else "false"}"><span>{clean(w["chip"])}</span>'
                 f'<b>{clean(r["starts"])}</b></button>')
    if po is not None:
        o.append('<button type="button" class="v2-wchip" data-swk="po" aria-pressed="false"><span>Playoffs</span>'
                 f'<b>{clean(po["chip"])}</b></button>')
    o.append("</div>")
    for i, (w, p, r) in enumerate(zip(sp["weeks"], tm["panes"], tm["ov"])):
        o.append(f'<div class="v2-swpane v2-sw-pane" data-swpane="{w["w"]}"{"" if i == sp["open"] else " hidden"}>'
                 + _week_card(w, p, r, t, _i))
        if tm["pickups"] is not None and tm["pickups"]["w"] == w["w"]:
            o.append(_gaps(tm["pickups"], pl_link))
        o.append(_who(p, pl_link, _i) + "</div>")
    if po is not None:
        o.append(f'<div class="v2-swpane" data-swpane="po" hidden>{_playoffs(po, pl_link)}</div>')
    o.append("</div>")
    return "".join(o)


# =============================================================================
# Matchups > Next week
# =============================================================================

def next_week(nw: dict, teams: dict, mono, info: str = "") -> str:
    """5e (Nick's note 1, the mock as approved 11-22); R1 (rule B.2, the mock
    Nick approved 12-12): each card in the live card's shape -- startable
    games for the big numbers in team colour, the light and overflow days as
    chips under them (light amber, rule A.11), the early look's win chance as
    the bar ("Early look"), the tiles Early spread, Out or IL (the counts; the
    Preview names them) and Moneyline, the footer "Day by day, both teams"
    (Preview). One note under the header; the InfoTip after the title."""
    o = ['<section class="v2-sec" data-section="next"><div class="lh-sechead">'
         f'<h2 class="lh-eyebrow">{clean(nw["label"])}</h2>{info}'
         f'<span class="lh-meta lh-meta--canvas">{clean(nw["sub"])}</span></div>']
    if nw["unknown"] is not None:
        u = nw["unknown"]
        o.append(f'<div class="lh-card v2-gap8"><p class="v2-p"><b>{clean(u["text"])}</b></p>')
        if u["poss"]:
            ps = u["poss"]
            o.append(f'<p class="v2-p">{clean(ps["text"])}</p><table class="lh-table"><thead><tr>'
                     f'<th>{colh_btn("nextwk", "team", "Team")}</th>'
                     + "".join(f'<th>{colh_btn("nextwk", "seed", clean(c))}</th>' for c in ps["cols"])
                     + "</tr></thead><tbody>"
                     + "".join(f'<tr><td>{clean(r["team"])}</td>' + "".join(f"<td>{clean(c)}</td>" for c in r["cells"])
                               + "</tr>" for r in ps["rows"]) + "</tbody></table>")
        o.append(f'<span class="lh-sub">{clean(nw["note"])}</span></div></section>')
        return "".join(o)
    o.append(f'<p class="v2-nxnote">{clean(nw.get("head_note") or nw["early"])}</p>')
    for i, c in enumerate(nw["cards"]):
        o.append(next_mcard(c, teams, mono, i))
    return "".join(o) + "</section>"


def next_mcard(c: dict, teams: dict, mono, i: int = 0) -> str:
    """R1: one next-week matchup in the card family (next_week). Every value
    an engine string (schedule.next_week): the startable games and the day
    counts, the early look's win chance, spread and moneyline, the out
    counts. The S7 tones stay on Team > Schedule; here the numbers are in
    team colour (rule A.11)."""
    a, b = c["a"], c["b"]
    ta, tb = teams[a["m"]], teams[b["m"]]
    o = [f'<div class="lh-card v2-mcard v2-nxcard" data-next="{clean(c["id"])}" data-mgr="{clean(a["m"])}|{clean(b["m"])}" '
         f'data-ord="{i}"><a class="v2-mc-link" href="#/{clean(c["route"])}" '
         f'aria-label="{clean(a["team"])} vs {clean(b["team"])}: next week, day by day"></a><span class="v2-mc-who">']
    for k, s, t in (("a", a, ta), ("b", b, tb)):
        ident = (f'<span class="v2-minw v2-mc-id v2-mc-id--{k}"><span class="lh-mrow__name">{clean(s["team"])}</span>'
                 f'<span class="lh-sub">{clean(s["m"])} &middot; {clean(s["record"])}</span></span>')
        o.append(mono(t) + ident if k == "a" else ident + mono(t))
    o.append('</span><span class="v2-mc-sb">')
    for k, s, t in (("a", a, ta), ("b", b, tb)):
        if k == "b":
            o.append('<span class="v2-mc-vs" aria-hidden="true">VS</span>')
        o.append(f'<span class="v2-mc-t {t["cls"]}"><span class="lh-dsp v2-mc-score">{clean(s["starts"])}</span>'
                 '<span class="lh-sub v2-mc-proj">startable games</span><span class="v2-mc-chips">'
                 f'<span class="v2-bchip{" v2-bchip--light" if s["light"] != "0" else ""}">{clean(s["light"])} light</span>'
                 f'<span class="v2-bchip">{clean(s["over"])} overflow</span></span></span>')
    o.append('</span>')
    lk = c["look"]
    if lk:
        o.append(f'<span class="lh-winbar" role="img" aria-label="Early look: {clean(a["m"])} {clean(lk["win_a"])}, '
                 f'{clean(b["m"])} {clean(lk["win_b"])}"><span class="{ta["cls"]}" style="width:{clean(lk["win_a"])}"></span>'
                 f'<span class="{tb["cls"]}"></span></span>'
                 f'<span class="v2-mc-wlab"><span class="lh-team-text {ta["cls"]}">{clean(a["m"])} {clean(lk["win_a"])}</span>'
                 f'<span class="lh-team-text {tb["cls"]}">{clean(b["m"])} {clean(lk["win_b"])}</span></span>'
                 '<span class="v2-mc-day">Early look</span>')
    else:
        o.append('<span class="v2-mc-day">No early look yet: the simulation has not priced this week.</span>')
    tiles = [("Early spread", lk["spread"] if lk else "\u2014"), ("Out or IL", f'{a["out_n"]} / {b["out_n"]}'),
             ("Moneyline", lk["ml"] if lk else "\u2014")]
    o.append('<span class="lh-tiles3">' + "".join(
        f'<span class="lh-kpi lh-kpi--nested"><span class="lh-label">{clean(lab)}</span>'
        f'<span class="lh-kpi__value">{clean(v)}</span></span>' for lab, v in tiles) + '</span>')
    o.append('<span class="lh-divider v2-mfoot"><span class="v2-note">Day by day, both teams</span>'
             '<span class="v2-details">Preview &rsaquo;</span></span></div>')
    return "".join(o)


def next_page(c: dict, nw: dict, strips: dict, teams: dict, mono, topbar, info: str = "") -> str:
    """A next-week matchup's preview: both teams' day strips side by side.
    R1 (the mock Nick approved 12-12): one eyebrow title with the InfoTip and
    the dates as its meta, the early look as chips (the spread, each
    manager's win chance), the line's one note; the tiles' labels the label
    style; the number over each day's bar counts the starts (amber on a
    light day: schedule.strip_day)."""
    o = [f'<section class="v2-screen" data-route="{clean(c["route"])}" data-detail="1" hidden>', topbar,
         '<div class="v2-stack"><section class="lh-card v2-gap8"><div class="lh-sechead">'
         f'<h2 class="lh-eyebrow">{clean(nw["label"])}</h2>{info}<span class="lh-meta">{clean(nw["sub"])}</span></div>']
    lk = c["look"]
    if lk:
        o.append('<div class="v2-bchips">'
                 f'<span class="v2-bchip">{clean(lk["spread"])} &middot; early look</span>'
                 f'<span class="v2-bchip v2-bchip--team {teams[c["a"]["m"]]["cls"]}">{clean(c["a"]["m"])} {clean(lk["win_a"])}</span>'
                 f'<span class="v2-bchip v2-bchip--team {teams[c["b"]["m"]]["cls"]}">{clean(c["b"]["m"])} {clean(lk["win_b"])}</span>'
                 '</div>')                                                      # HC1 M6
    else:
        o.append('<p class="v2-p">No early look yet: the simulation has not priced this week.</p>')
    o.append(f'<span class="lh-sub">{clean(nw["early"])}</span></section><div class="v2-nwboth">')
    for s in (c["a"], c["b"]):
        t = teams[s["m"]]
        o.append(f'<section class="lh-card v2-gap8 {t["cls"]}"><div class="v2-nwside">{mono(t)}<span class="v2-minw">'
                 f'<a class="lh-mrow__name v2-tap" href="{t["href"]}">{clean(s["team"])}</a>'
                 f'<span class="lh-sub">{clean(s["m"])} &middot; {clean(s["record"])}</span></span></div>'
                 '<span class="lh-tiles3">'
                 f'<span class="lh-kpi lh-kpi--nested"><span class="lh-label">Startable</span><span class="lh-kpi__value">{clean(s["starts"])}</span></span>'
                 f'<span class="lh-kpi lh-kpi--nested"><span class="lh-label">Light days</span><span class="lh-kpi__value">{clean(s["light"])}</span></span>'
                 f'<span class="lh-kpi lh-kpi--nested"><span class="lh-label">Overflow days</span><span class="lh-kpi__value">{clean(s["over"])}</span></span></span>'
                 + (_strip(strips[s["m"]], f'n-{s["m"]}') if strips.get(s["m"]) else "")
                 + (f'<span class="lh-sub">Out or IL: {clean("; ".join(s["injuries"]))}</span>' if s["injuries"] else "")
                 + "</section>")
    o.append(f'</div>{LEGEND}<span class="lh-sub">{clean(nw["note"])}</span></div></section>')
    return "".join(o)
