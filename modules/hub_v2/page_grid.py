"""
hub_v2/page_grid.py -- AR1 s.3: THE RENDERER of the grid (hub_v2/grid.py's
data), one component in two places: Market > Advice (all three weeks, a move
redrawing it) and Team > Schedule's "Day by day" (one week's pane). page.py's
rules carry over: every printed value is an engine string through clean();
no arithmetic; no hex and no px in the CSS.

    grid_html(weeks, key, *, move)    the weeks, their cells (a tap opens the
                                      day's detail under the grid). R4 (rule A.6): its legend is the
                                      card's InfoTip (infotips "advice_grid"), not standing text
    states_html(mv, key)              GG1: a move's grid with every choice of who goes when a player comes back from IL:
                                      the default drawn, a card of choices per player under it; a tap puts that
                                      choice's days, week lines and cards in place (page_advice: its tiles too)
"""

from __future__ import annotations

import html as _html
import json

from .text import clean

TAP_CLASSES = ("gd-c", "gd-ch")

CSS = """
.gd{display:flex;flex-direction:column;gap:var(--space-4)}
.gd-wk{display:flex;justify-content:space-between;align-items:baseline;gap:var(--space-8);margin-top:var(--space-6);font-size:var(--type-meta-size);font-weight:700;color:var(--ink-2)}
.gd-wk span{font-weight:600;color:var(--ink-3);text-align:right}
.gd-wk .gd-up{color:var(--up)} .gd-wk .gd-down{color:var(--down)}
.gd-w2{display:flex;justify-content:space-between;align-items:baseline;gap:var(--space-8);font-size:var(--type-meta-size);color:var(--ink-2)}
.gd-w2 span:first-child{min-width:0;overflow-wrap:anywhere}
.gd-w2 span:last-child{white-space:nowrap;text-align:right;font-weight:600}
.gd-cards{display:flex;flex-direction:column;gap:var(--space-10);margin-top:var(--space-10)}
.gd-card{border:var(--hairline) solid var(--line);border-radius:var(--radius-9);padding:var(--space-10);display:flex;flex-direction:column;gap:var(--space-6)}
.gd-card p{margin:0;font-size:var(--type-meta-size);color:var(--ink-2)}
.gd-card .gd-ct{font-size:var(--type-body-size);font-weight:800;color:var(--ink)}
button.gd-ch{all:unset;box-sizing:border-box;display:flex;flex-direction:column;justify-content:center;width:100%;min-height:var(--tap-min);cursor:pointer;border:var(--hairline) solid var(--line);border-radius:var(--radius-9);padding:var(--space-6) var(--space-10);background:var(--surface)}
.gd-ch{min-height:var(--tap-min)}
.gd-ch b{font-size:var(--type-body-size);font-weight:700;color:var(--ink);overflow-wrap:anywhere}
.gd-ch em{font-style:normal;font-size:var(--type-small-size);color:var(--ink-2)}
button.gd-ch[aria-pressed="true"]{border-color:var(--ink);box-shadow:inset 0 0 0 var(--hairline) var(--ink);background:var(--surface-sunken)}
.gd-g{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:var(--space-4)}
.gd-dh{font-size:var(--type-small-size);color:var(--ink-3);text-align:center;font-weight:700}
button.gd-c{all:unset;box-sizing:border-box;display:flex;flex-direction:column;align-items:center;justify-content:flex-start;cursor:pointer;min-width:0;min-height:var(--tap-min);border:var(--hairline) solid var(--line);border-radius:var(--radius-6);background:var(--surface);padding:var(--space-2) 0 var(--space-4);text-align:center}
.gd-c{min-height:var(--tap-min)}
.gd-c i{font-style:normal;font-size:var(--type-small-size);color:var(--ink-3);line-height:1.1}
.gd-c b{font-size:var(--type-heading-size);font-weight:800;line-height:1.15;color:var(--ink);white-space:nowrap}
.gd-c em{font-style:normal;font-size:var(--type-small-size);font-weight:700;color:var(--ink-3);line-height:1.15;overflow-wrap:anywhere;padding:0 var(--space-2)}
.gd-c.gd-light{background:var(--status-q-tint)}
.gd-c.gd-over{background:var(--surface-sunken)}
.gd-c.gd-off{background:transparent;border-style:dashed}
.gd-c.gd-hole{border-color:var(--ink-2);box-shadow:inset 0 0 0 var(--hairline) var(--ink-2)}
.gd-c.gd-hole em{color:var(--ink-2)}
.gd-c.gd-mup{border-color:var(--up);box-shadow:inset 0 0 0 var(--hairline) var(--up)}
.gd-c.gd-mdn{border-color:var(--down);box-shadow:inset 0 0 0 var(--hairline) var(--down)}
.gd-c.gd-mbn{border-color:var(--accent);box-shadow:inset 0 0 0 var(--hairline) var(--accent)}
.gd-c.gd-today i{color:var(--ink);font-weight:800}
.gd-c[aria-pressed="true"]{outline:var(--space-2) solid var(--ink);outline-offset:calc(-1 * var(--space-2))}
.gd-c .gd-b{display:inline-block;min-width:var(--space-12);border-radius:var(--radius-3);background:var(--accent);color:var(--ink-on-dark);font-size:var(--type-small-size);font-weight:800;line-height:1.3;margin-top:var(--space-2)}
.gd-c .gd-b[hidden]{display:none}
.gd-dd{background:var(--surface-subtle);border-radius:var(--radius-6);padding:var(--space-10);font-size:var(--type-body-size);margin-top:var(--space-6)}
.gd-dd h4{margin:0 0 var(--space-4);font-size:var(--type-body-size)}
.gd-dd p{margin:var(--space-2) 0;color:var(--ink-2)}
.gd-dd[hidden]{display:none}
"""

JS = r"""
// AR1: the grid (one component: Market > Advice and Team > Schedule). A tap
// on a day opens its detail under the grid; a second tap closes it.
document.addEventListener('click',function(e){
  var c=e.target.closest?e.target.closest('.gd-c'):null;if(!c){return;}
  var g=c.closest('[data-gd]');if(!g){return;}
  var on=c.getAttribute('aria-pressed')!=='true';
  var cs=g.querySelectorAll('.gd-c');for(var i=0;i<cs.length;i++){cs[i].setAttribute('aria-pressed','false');}
  var ds=g.querySelectorAll('[data-gdd],[data-gdd-x]');for(var j=0;j<ds.length;j++){ds[j].hidden=true;}
  if(on){c.setAttribute('aria-pressed','true');var iso=c.getAttribute('data-gday');
    var x=g.querySelector('[data-gdd="'+iso+'"]');if(x){x.hidden=false;return;}
    var at=c.getAttribute('data-gdx'),A=at?gdAlts(g):null;if(A){gdDetail(g.querySelector('[data-gdd-x]'),A.D[at]);return;}
    // a day whose detail is the base grid's own (BN1: the same players either way): one copy in the page
    var t=g.closest('[data-ar-team]'),b=t?t.querySelector('[data-ar-g="base"] [data-gdd="'+iso+'"]'):null,
      y=g.querySelector('[data-gdd-x]');if(b&&y){y.innerHTML=b.innerHTML;y.hidden=false;}}
});
// GG1: a choice of who goes when a player comes back from IL. The page holds the default; the other choices' days and
// cards (the engine's strings) are in the team's data-gd-alts and are put in its place.
function gdEl(t,c,x){var e=document.createElement(t);if(c){e.className=c;}if(x){e.textContent=x;}return e;}
function gdAlts(x){var t=x.closest('[data-ar-team]'),b=t?t.querySelector('[data-gd-alts]'):null;if(!b){return null;}
  if(!b.gdData){b.gdData=JSON.parse(b.textContent);}return b.gdData;}
function gdDetail(box,D){
  box.textContent='';box.appendChild(gdEl('h4','',D[0]));
  D[1].forEach(function(l){var q=gdEl('p');q.appendChild(gdEl('b','',l[0]+(l[1]?' ('+l[1]+')':'')+':'));
    q.appendChild(document.createTextNode(' '+l[2]));box.appendChild(q);});
  box.hidden=false;
}
function gdState(g,k){
  var A=gdAlts(g),M=A&&A.M[g.getAttribute('data-gd-mv')];if(!M){return;}
  if(!g.gdHome){                                            // the default as the page came, with no day open
    var o=g.querySelector('.gd-c[aria-pressed="true"]');if(o){o.click();}g.gdHome=g.innerHTML;}
  g.innerHTML=g.gdHome;
  var s=M.S[k],W=M.W,heads=g.querySelectorAll('.gd-wk'),twos=g.querySelectorAll('.gd-w2'),n=heads.length;
  s[0].forEach(function(p,i){if(p<n){return;}
    var w=W[p-n],t=heads[i].querySelector('span');
    t.textContent=w[1]+' \u00b7 ';t.appendChild(gdEl('b',w[3],w[2]));
    twos[i].children[0].textContent=w[4];twos[i].children[1].textContent=w[5];
    w[6].forEach(function(c){
      var b=g.querySelector('.gd-c[data-gday="'+c[0]+'"]');
      b.className=c[1];b.setAttribute('aria-label',c[4]);b.setAttribute('data-gk',c[2]+'|'+c[3]);
      b.querySelector('b').textContent=c[2]||'\u00a0';b.querySelector('em').textContent=c[3];
      if(c[5]>=0){b.setAttribute('data-gdx',c[5]);}else{b.removeAttribute('data-gdx');}
    });});
  var box=g.querySelector('.gd-cards');box.textContent='';
  s[1].forEach(function(c,i){var e=gdEl('div','gd-card');e.setAttribute('role','group');e.setAttribute('aria-label',c[0]);
    e.appendChild(gdEl('p','gd-ct',c[0]));if(c[1]){e.appendChild(gdEl('p','',c[1]));}
    c[3].forEach(function(x){var b=gdEl('button','gd-ch');b.type='button';b.setAttribute('data-gd-i',i);
      b.setAttribute('data-gd-to',x[2]);b.setAttribute('aria-pressed',x[3]?'true':'false');
      b.appendChild(gdEl('b','',x[0]));if(x[1]){b.appendChild(gdEl('em','',x[1]));}e.appendChild(b);});
    if(c[2]){e.appendChild(gdEl('p','',c[2]));}box.appendChild(e);});
}
document.addEventListener('click',function(e){
  var t=e.target.closest?e.target.closest('[data-gd-to]'):null;if(!t){return;}
  var g=t.closest('[data-gd]');if(!g){return;}
  var i=t.getAttribute('data-gd-i'),k=Number(t.getAttribute('data-gd-to'));
  gdState(g,k);
  var f=g.querySelector('[data-gd-i="'+i+'"][aria-pressed="true"]');if(f){f.focus({preventScroll:true});}
  g.dispatchEvent(new CustomEvent('gd:state',{bubbles:true,detail:k}));
});
"""

DOW1 = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")        # over each day's number (rule A.10)


def _cls(c: dict) -> str:
    k = ["gd-c"]
    if c.get("off"):
        k.append("gd-off")
    elif c.get("kind") == "light":
        k.append("gd-light")
    elif c.get("kind") == "over":
        k.append("gd-over")
    if c.get("hole") and not c.get("mv"):
        k.append("gd-hole")
    if c.get("mv") == "up":
        k.append("gd-mup")
    elif c.get("mv") == "dn":
        k.append("gd-mdn")
    elif c.get("mv") == "bn":
        k.append("gd-mbn")
    if c.get("today"):
        k.append("gd-today")
    return " ".join(k)


class Details:
    """GG1: one team's day details, each once: many moves and choices leave a day's players the same."""

    def __init__(self):
        self.rows, self._at = [], {}

    def place(self, c: dict) -> int:
        """The cell's detail's place, or -1: the base grid's own (one copy in the page)."""
        dd = c.get("dd")
        if not dd:
            return -1
        x = [dd["head"], [list(ln) for ln in dd["lines"]]]
        k = json.dumps(x, ensure_ascii=False)
        if k not in self._at:
            self._at[k] = len(self.rows)
            self.rows.append(x)
        return self._at[k]


def _cell(c: dict, details: Details = None) -> str:
    at = -1 if details is None else details.place(c)
    gdx = f' data-gdx="{at}"' if at >= 0 else ""
    return (f'<button type="button" class="{_cls(c)}" data-gday="{clean(c["iso"])}" aria-pressed="false" '
            f'aria-label="{clean(c["aria"])}" data-gk="{clean(c["n"] + "|" + c["em"])}"{gdx}><i>{clean(c["d"])}</i>'
            f'<b>{clean(c["n"]) or "&nbsp;"}</b><em>{clean(c["em"])}</em>'
            '<span class="gd-b" hidden>B</span></button>')


def _dd(c: dict) -> str:
    dd = c.get("dd")
    if not dd:
        return ""
    return (f'<div class="gd-dd" data-gdd="{clean(c["iso"])}" hidden><h4>{clean(dd["head"])}</h4>'
            + "".join(f'<p><b>{clean(a)}{" (" + clean(n) + ")" if n else ""}:</b> {clean(t)}</p>'
                      for a, n, t in dd["lines"]) + "</div>")


def _week(w: dict, details: Details = None) -> str:
    """One week: its label, starts and change; GG1's second line (who comes and goes, the win chance); its days."""
    tot = clean(w["total"])
    if w.get("change"):
        cls = {"up": "gd-up", "down": "gd-down"}.get(w.get("dir") or "", "")
        tot += f' &middot; <b class="{cls}">{clean(w["change"])}</b>'
    return (f'<div class="gd-wk"><b>{clean(w["label"])}</b><span>{tot}</span></div>'
            + (f'<div class="gd-w2"><span>{clean(w["who"])}</span><span>{clean(w["win"])}</span></div>'
               if "win" in w else "")
            + '<div class="gd-g">' + "".join(f'<span class="gd-dh">{d}</span>' for d in DOW1)
            + '<span aria-hidden="true"></span>' * int(w.get("lead") or 0)
            + "".join(_cell(c, details) for c in w["cells"]) + "</div>")


def _cards(cards: list) -> str:
    o = []
    for i, c in enumerate(cards):
        o.append(f'<div class="gd-card" role="group" aria-label="{clean(c["title"])}"><p class="gd-ct">'
                 f'{clean(c["title"])}</p>' + (f'<p>{clean(c["why"])}</p>' if c["why"] else "")
                 + "".join(f'<button type="button" class="gd-ch" data-gd-i="{i}" data-gd-to="{int(x["to"])}" '
                           f'aria-pressed="{"true" if x["on"] else "false"}"><b>{clean(x["t"])}</b>'
                           + (f'<em>{clean(x["s"])}</em>' if x["s"] else "") + "</button>" for x in c["choices"])
                 + (f'<p>{clean(c["note"])}</p>' if c["note"] else "") + "</div>")
    return "".join(o)


def alt_data(mv: dict, details: Details) -> dict:
    """The choices' data for the script, strings only: {"W": [[place, total, change, class, who, win, [[day, class,
    starts, mark, aria, its detail's place in `details` or -1]]]], "S": [[the weeks' places], [[title, why, note,
    [[line, small line, state, picked]]]]]}: the redrawn days and each state's cards. details: the team's. The script
    puts them in place; it computes nothing."""
    def cell(c):
        return [c["iso"], _cls(c), c["n"], c["em"], c["aria"], details.place(c)]
    return {"W": [[w["of"], w["total"], w["change"], {"up": "gd-up", "down": "gd-down"}.get(w["dir"], ""), w["who"],
                   w["win"], [cell(c) for c in w["cells"].values()]] for w in mv["more"]],
            "S": [[s["w"], [[c["title"], c["why"], c["note"],
                             [[x["t"], x["s"], x["to"], int(x["on"])] for x in c["choices"]]]
                            for c in s["cards"]]] for s in mv["states"]]}


def alts_html(store: dict) -> str:
    """One team's choices, once per part (page_advice): {"D": the day details, "M": {move: alt_data and its tiles}}."""
    if not store["M"] and not store["D"]:
        return ""
    # JSON in an inert script element (never run; no quote escapes: a third smaller): "<" and "&" as JSON escapes
    text = json.dumps(_tidy(store), ensure_ascii=False, separators=(",", ":"))
    for a, b in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026")):
        text = text.replace(a, b)
    return f'<script type="application/json" data-gd-alts>{text}</script>'


def _tidy(x):
    """Every string through the hub's clean rule (a lore tag never reaches a page), unescaped: the script sets text."""
    if isinstance(x, str):
        return _html.unescape(clean(x))
    if isinstance(x, list):
        return [_tidy(v) for v in x]
    return {k: _tidy(v) for k, v in x.items()} if isinstance(x, dict) else x


def states_html(mv: dict, key: str, mid: str, details: Details) -> str:
    """GG1: a move's grid with its choices (advice_page's move: "grid", "more", "states"): the default drawn; the other
    choices' days and cards, and every day's detail, are the team's alts_html, which the script reads on a tap."""
    cards = mv["states"][0]["cards"]
    return grid_html(mv["grid"], key, move=True, details=details, attrs=f' data-gd-mv="{clean(mid)}"' if cards else "",
                     foot=f'<div class="gd-cards">{_cards(cards)}</div>' if cards else "")


def grid_html(weeks: list, key: str, *, move: bool = False, attrs: str = "", foot: str = "",
              details: Details = None) -> str:
    """The weeks (grid.week_view's, or moved_view's "weeks"), one block of
    seven columns per week (a 14-day week is two rows), each day a button;
    every day's detail after the grid (one open at a time)."""
    o = [f'<div class="gd" data-gd="{clean(key)}"{attrs}>']
    for w in weeks:
        o.append(_week(w, details))
    for w in weeks if details is None else ():
        for c in w["cells"]:
            o.append(_dd(c))
    if move:                                      # a day whose detail is the base grid's own opens here
        o.append('<div class="gd-dd" data-gdd-x hidden></div>')
    o.append(foot + "</div>")
    return "".join(o)
