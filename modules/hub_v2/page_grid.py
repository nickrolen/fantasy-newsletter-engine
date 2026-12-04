"""
hub_v2/page_grid.py -- AR1 s.3: THE RENDERER of the grid (hub_v2/grid.py's
data), one component in two places: Market > Advice (all three weeks, a move
redrawing it) and Team > Schedule's "Day by day" (one week's pane). page.py's
rules carry over: every printed value is an engine string through clean();
no arithmetic; no hex and no px in the CSS.

    grid_html(weeks, key, *, legend)  the weeks, their cells (a tap opens the
                                      day's detail under the grid) and the legend
"""

from __future__ import annotations

from .text import clean

TAP_CLASSES = ("gd-c",)

CSS = """
.gd{display:flex;flex-direction:column;gap:var(--space-4)}
.gd-wk{display:flex;justify-content:space-between;align-items:baseline;gap:var(--space-8);margin-top:var(--space-6);font-size:var(--type-meta-size);font-weight:700;color:var(--ink-2)}
.gd-wk span{font-weight:600;color:var(--ink-3);text-align:right}
.gd-wk .gd-up{color:var(--up)} .gd-wk .gd-down{color:var(--down)}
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
.gd-c.gd-hole{border-color:var(--status-q);box-shadow:inset 0 0 0 var(--hairline) var(--status-q)}
.gd-c.gd-hole em{color:var(--status-q)}
.gd-c.gd-mup{border-color:var(--up);box-shadow:inset 0 0 0 var(--hairline) var(--up)}
.gd-c.gd-mdn{border-color:var(--down);box-shadow:inset 0 0 0 var(--hairline) var(--down)}
.gd-c.gd-mbn{border-color:var(--accent);box-shadow:inset 0 0 0 var(--hairline) var(--accent)}
.gd-c.gd-today i{color:var(--ink);font-weight:800}
.gd-c[aria-pressed="true"]{outline:var(--space-2) solid var(--ink);outline-offset:calc(-1 * var(--space-2))}
.gd-c .gd-b{display:inline-block;min-width:var(--space-12);border-radius:var(--radius-3);background:var(--accent);color:var(--ink-on-dark);font-size:var(--type-small-size);font-weight:800;line-height:1.3;margin-top:var(--space-2)}
.gd-c .gd-b[hidden]{display:none}
.gd-leg{display:flex;flex-wrap:wrap;gap:var(--space-10);font-size:var(--type-small-size);color:var(--ink-2);margin-top:var(--space-6)}
.gd-leg i{display:inline-block;width:var(--space-10);height:var(--space-10);border-radius:var(--radius-3);margin-right:var(--space-4);vertical-align:middle;border:var(--hairline) solid var(--line)}
.gd-leg .gd-k-light{background:var(--status-q-tint)} .gd-leg .gd-k-over{background:var(--surface-sunken)}
.gd-leg .gd-k-hole{border-color:var(--status-q);box-shadow:inset 0 0 0 var(--hairline) var(--status-q)}
.gd-leg .gd-k-up{border-color:var(--up);box-shadow:inset 0 0 0 var(--hairline) var(--up)}
.gd-leg .gd-k-dn{border-color:var(--down);box-shadow:inset 0 0 0 var(--hairline) var(--down)}
.gd-leg .gd-k-bn{border-color:var(--accent);box-shadow:inset 0 0 0 var(--hairline) var(--accent)}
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
    // a day whose detail is the base grid's own (BN1: the same players either way): one copy in the page
    var t=g.closest('[data-ar-team]'),b=t?t.querySelector('[data-ar-g="base"] [data-gdd="'+iso+'"]'):null,
      y=g.querySelector('[data-gdd-x]');if(b&&y){y.innerHTML=b.innerHTML;y.hidden=false;}}
});
"""

LEGEND_BASE = ('<div class="gd-leg"><span><i class="gd-k-light"></i>light (4 or fewer play)</span>'
               '<span><i class="gd-k-over"></i>+2: two more with a game, on the bench</span>'
               '<span><i class="gd-k-hole"></i>a seat empty (positions)</span></div>')
# BN1 (Nick, 12-04; mock v4): the with-the-move grid's one line, the three borders
LEGEND_MOVE = ('<div class="gd-leg"><span><i class="gd-k-up"></i>start gained</span>'
               '<span><i class="gd-k-dn"></i>start lost</span>'
               '<span><i class="gd-k-bn"></i>bench changed</span></div>')
DOW1 = ("M", "T", "W", "T", "F", "S", "S")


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


def _cell(c: dict) -> str:
    return (f'<button type="button" class="{_cls(c)}" data-gday="{clean(c["iso"])}" aria-pressed="false" '
            f'aria-label="{clean(c["aria"])}" data-gk="{clean(c["n"] + "|" + c["em"])}"><i>{clean(c["d"])}</i>'
            f'<b>{clean(c["n"]) or "&nbsp;"}</b><em>{clean(c["em"])}</em>'
            '<span class="gd-b" hidden>B</span></button>')


def _dd(c: dict) -> str:
    dd = c.get("dd")
    if not dd:
        return ""
    return (f'<div class="gd-dd" data-gdd="{clean(c["iso"])}" hidden><h4>{clean(dd["head"])}</h4>'
            + "".join(f'<p><b>{clean(a)}{" (" + clean(n) + ")" if n else ""}:</b> {clean(t)}</p>'
                      for a, n, t in dd["lines"]) + "</div>")


def grid_html(weeks: list, key: str, *, legend: str = "base", attrs: str = "") -> str:
    """The weeks (grid.week_view's, or moved_view's "weeks"), one block of
    seven columns per week (a 14-day week is two rows), each day a button;
    every day's detail after the grid (one open at a time)."""
    o = [f'<div class="gd" data-gd="{clean(key)}"{attrs}>']
    for w in weeks:
        tot = clean(w["total"])
        if w.get("change"):
            cls = {"up": "gd-up", "down": "gd-down"}.get(w.get("dir") or "", "")
            tot += f' &middot; <b class="{cls}">{clean(w["change"])}</b>'
        o.append(f'<div class="gd-wk"><b>{clean(w["label"])}</b><span>{tot}</span></div><div class="gd-g">'
                 + "".join(f'<span class="gd-dh">{d}</span>' for d in DOW1)
                 + '<span aria-hidden="true"></span>' * int(w.get("lead") or 0)
                 + "".join(_cell(c) for c in w["cells"]) + "</div>")
    o.append({"base": LEGEND_BASE, "move": LEGEND_MOVE}.get(legend, ""))
    for w in weeks:
        for c in w["cells"]:
            o.append(_dd(c))
    if legend == "move":
        o.append('<div class="gd-dd" data-gdd-x hidden></div>')
    o.append("</div>")
    return "".join(o)
