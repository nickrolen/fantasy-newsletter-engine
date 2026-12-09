"""
hub_v2/pager.py -- page buttons under a long table (HUB-B, 12-09; Nick, 12-08:
"It should be like 50 rows, shown by 10s" ... "It should be Page buttons
(1 2 3 4 5) under the table").

ONE COMPONENT, any table: Market > Available's range tables use it, and the
player card's game log is meant to (PC1). The engine side gives the table
two attributes and puts the buttons under it; the page script does the
rest. Nothing is computed in the browser but which rows are on the page.

    <div data-pgbox>                       the table and its buttons
      <table data-pg="10" ...>             10 rows a page
        <tr data-i="..."> ...              a row on another page carries data-pgoff
      </table>
      <nav class="v2-pager" data-pgnav aria-label="Pages"> 1 2 3 4 5 </nav>
    </div>

THE RULES (pgShow):
  - a page is PER rows of the rows a filter leaves (a row with the hidden
    attribute is not counted), in the table's current order (the DOM order:
    sortTable re-appends the rows);
  - the buttons: one a page, at least one; the current page marked
    (aria-current="page"); with one page the button shows disabled;
  - a sort (sortTable) or a filter change goes back to page 1;
  - the page carries rows past the first page with data-pgoff already, so
    the first paint shows page 1.
To use it elsewhere: wrap the table and nav_html() in a data-pgbox element,
give the table data-pg (PER) and its rows data-i, mark rows past page 1 with
off(), and call pgShow(table, 1) after anything that re-orders or filters
rows (sortTable and Market's mkFilter already do).

CSS: tokens only (no hex, no px literal), like the rest of the page.
"""

from __future__ import annotations

import math

PER = 10
TAP_CLASSES = ("v2-pgb",)

CSS = """
.v2-pager{display:flex;flex-wrap:wrap;justify-content:center;gap:var(--space-6);padding:var(--space-8) var(--space-12)}
.v2-pgb{all:unset;box-sizing:border-box;cursor:pointer;min-width:var(--tap-min);min-height:var(--tap-min);display:inline-flex;align-items:center;justify-content:center;border:var(--hairline) solid var(--line);border-radius:var(--radius-9);background:var(--surface);color:var(--ink);font-size:var(--type-meta-size);font-weight:800;font-variant-numeric:tabular-nums}
.v2-pgb[aria-current="page"]{background:var(--ink);border-color:var(--ink);color:var(--surface)}
.v2-pgb:disabled{cursor:default;opacity:0.45}
.v2-pgb:focus-visible{outline:var(--space-2) solid var(--accent);outline-offset:var(--space-2)}
tr[data-pgoff]{display:none}
"""

JS = r"""
// HUB-B (hub_v2/pager.py): page buttons under a long table (data-pg="10"): one page of
// the rows a filter leaves, in the table's current order; a sort or a filter goes back
// to page 1. Nothing computed but which rows are on the page.
function pgShow(tb,p){
  if(!tb||!tb.hasAttribute('data-pg')){return;}
  var per=Number(tb.getAttribute('data-pg'))||10,all=tb.querySelectorAll('tbody tr[data-i]'),rs=[];
  for(var i=0;i<all.length;i++){all[i].removeAttribute('data-pgoff');if(!all[i].hidden){rs.push(all[i]);}}
  var n=Math.max(1,Math.ceil(rs.length/per));p=Math.min(Math.max(1,Number(p)||1),n);
  for(var j=0;j<rs.length;j++){if(j<(p-1)*per||j>=p*per){rs[j].setAttribute('data-pgoff','');}}
  tb.setAttribute('data-pgp',String(p));
  var box=tb.closest('[data-pgbox]'),nav=box?box.querySelector('[data-pgnav]'):null;if(!nav){return;}
  var h='';
  for(var k=1;k<=n;k++){h+='<button type="button" class="v2-pgb" data-pgb="'+k+'" aria-label="Page '+k+' of '+n+'"'
    +(k===p?' aria-current="page"':'')+(n===1?' disabled':'')+'>'+k+'</button>';}
  nav.innerHTML=h;
}
function pgAll(root){var ts=(root||document).querySelectorAll('table[data-pg]');for(var i=0;i<ts.length;i++){pgShow(ts[i],1);}}
document.addEventListener('click',function(e){
  var b=e.target.closest('[data-pgb]');if(!b||b.disabled){return;}
  var box=b.closest('[data-pgbox]'),tb=box?box.querySelector('table[data-pg]'):null;if(!tb){return;}
  if(typeof hideTip==='function'){hideTip();}
  pgShow(tb,b.getAttribute('data-pgb'));
  var nb=box.querySelector('[data-pgb="'+b.getAttribute('data-pgb')+'"]');if(nb){nb.focus();}
});
"""


def pages(n_rows: int, per: int = PER) -> int:
    """How many buttons: one a page, at least one."""
    return max(1, math.ceil(int(n_rows) / int(per)))


def nav_html(n_rows: int, per: int = PER) -> str:
    """The buttons as the page first shows them: page 1 of n_rows' pages
    (the script redraws them on a filter, a sort or a tap)."""
    n = pages(n_rows, per)
    return ('<nav class="v2-pager" data-pgnav aria-label="Pages">'
            + "".join(f'<button type="button" class="v2-pgb" data-pgb="{k}" aria-label="Page {k} of {n}"'
                      f'{" aria-current=" + chr(34) + "page" + chr(34) if k == 1 else ""}'
                      f'{" disabled" if n == 1 else ""}>{k}</button>' for k in range(1, n + 1))
            + "</nav>")


def off(position: int, per: int = PER) -> str:
    """' data-pgoff' for a row past the first page (position: 0-based, in the
    order the table first shows), else ''."""
    return " data-pgoff" if int(position) >= int(per) else ""
