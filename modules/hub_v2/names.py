"""
hub_v2/names.py -- a manager's name in his color (Nick, 12-25: "Anytime a
manager's name is listed... have it be in his color"; claude/
MANAGER_NAMES_EVERYWHERE_2026-12-25.md). The one place that prints it.

    one(m, cls)          the name alone, colored
    line(text, teams)    a plain sentence, escaped, each manager's name in it colored
    paint(html, teams)   a finished piece of page: every name in its visible text colored

COLOR ONLY, never a link: a link is the caller's, and only where the name
stands on its own once. cls is the team's class ("lh-t-<slot>"); teams is the
page's {manager: {"cls": ...}} (of(teams) makes it from the view's list). The
color is #hub .v2-mgr's (page.LAYOUT_CSS): an id in the selector, so a list's
own b / span rule can't turn it grey; CSS (below) is its readable shade where
the background is dark.

WHOLE WORDS, and never a name that is part of a longer one: "Nickeil" is safe,
a player who shares a manager's first name ("Nick Smith Jr.") is left alone --
a name followed by another capitalised word is not a manager standing there,
unless the word is a date's or a week's.

paint() reads HTML the renderers finished (every payload string in it already
escaped by clean()), so it only ever adds its own <span>s, and only in text:
never in a tag's attributes, a <script>, a <style>, a <title>, an <option> or
an <svg> (its labels are drawn in the team's color already). A name already in
his color (KEPT) stays as it is, so painting twice changes nothing. JS (below)
does the same to what the page's script writes.
"""
from __future__ import annotations

import re
from html import escape

# not a manager standing there: "Nick Smith Jr.", "Nick van Exel". A date or a week after him is no surname
# ("Dropped by Nick Dec 21"). One rule, the script's too (JS)
NOT_HIM = (r"(?!\s+(?!(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|Mon|Tue|Wed|Thu|Fri|Sat|Sun|Week|Wks?)\b)"
           r"(?:[A-Z][a-z]|van\s|von\s|de\s))")

# elements whose names are his color already (their class), or that hold no HTML
KEPT = re.compile(r"(?:^|\s)(?:v2-mgr|lh-team-text|v2-bchip--team|lh-mono)(?:\s|$)")
_CHIP = re.compile(r"(?:^|\s)lh-chip(?:\s|$)")
_FA = re.compile(r"(?:^|\s)lh-chip--fa(?:\s|$)")
_TEAM = re.compile(r"(?:^|\s)lh-t-\w")
RAW = ("script", "style", "title", "option", "textarea", "svg")

# on a dark background (an info tip, the tooltip, the page's header, a picked chip, a black pill) the ink shade can't
# be read: the team's color mixed into its tint, or the tint alone where the browser can't mix
DARK = (".lh-info__pop", ".lh-tip", ".lh-on-dark", '.v2-fchip[aria-pressed="true"]', '.v2-ts-swb[aria-pressed="true"]',
        ".v2-fo-pill--rank", ".mc-chip--lc")
# all:unset: only the color and the weight are the name's own (a list's "span" rule can't make it a block, a label or
# another size); .v2-mgr alone comes first, the dark shade after it
CSS = ("\n#hub .v2-mgr{all:unset;font-weight:800;color:var(--team-ink)}\n"
       + ",".join(f"#hub {d} .v2-mgr" for d in DARK) + "{color:var(--team-tint);"
       "color:color-mix(in srgb,var(--team) 45%,var(--team-tint))}\n")

# classes whose text is laid out as one item of a row (display:flex): a name split out of it would drop the spaces
# round it ("Marcus64.0%"), so the whole text gets a plain <span> first. The script asks the browser instead.
ROWS = re.compile(r"(?:^|\s)(?:v2-bchip|v2-hm-swing)(?:\s|$)")

# the same for text the page's script writes (a chart's readout, the tooltip, Advice's comparison, a card's log): it
# is written as text (textContent), so a name in it has no <span> until it is on the page. One observer on the hub
# colors the names in whatever is added, before it is drawn, as elements (never innerHTML). Its names and colors are
# the "I'm..." sheet's rows. A part that arrives painted has nothing left to color. The back button's label is a
# text node the script rewrites in place, so it stays the button's own color. MGQ is the quick look at a whole piece,
# where a name can run into the next element's text ("DanaAll teams"); MGP is the rule, on each text by itself. Only a text
# MGP matches is ever replaced: one it doesn't ("Nickeil") would come back to the observer as new, forever (12-26).
SKIP = ".v2-mgr,.lh-team-text,.v2-bchip--team,.lh-mono,svg,option,script,style,.lh-chip[class*=lh-t-]:not(.lh-chip--fa)"
JS = r"""
var MGC={},MGP=null,MGQ=null;
(function(){var bs=document.querySelectorAll('.v2-me-pick[data-cls]'),n=[];
  for(var i=0;i<bs.length;i++){var m=bs[i].getAttribute('data-me-pick');MGC[m]=bs[i].getAttribute('data-cls');
    n.push(m.replace(/[^\w\s]/g,'\\$&'));}
  if(!n.length||!window.MutationObserver){return;}
  MGQ=new RegExp(n.join('|'));MGP=new RegExp('\\b('+n.join('|')+')\\b@NOT@');
  new MutationObserver(function(rs){for(var i=0;i<rs.length;i++){var a=rs[i].addedNodes;
    for(var k=0;k<a.length;k++){mgrPaint(a[k]);}}}).observe(hub,{childList:true,subtree:true});
})();
function mgrPaint(root){
  if(!MGQ||!MGQ.test(root.textContent)){return;}
  var ts=[],t=root,w;
  if(root.nodeType===3){if(MGP.test(root.nodeValue)){ts.push(root);}}
  else if(root.nodeType===1){w=document.createTreeWalker(root,4);while((t=w.nextNode())){if(MGP.test(t.nodeValue)){ts.push(t);}}}
  ts.forEach(function(x){var p=x.parentElement;if(!p||p.closest('@SKIP@')){return;}
    var f=document.createDocumentFragment(),
      g=/flex|grid/.test(getComputedStyle(p).display)?f.appendChild(document.createElement('span')):f;
    x.nodeValue.split(MGP).forEach(function(s,i){if(i%2){g.appendChild(mk('span','v2-mgr '+MGC[s],s));}
      else if(s){g.appendChild(document.createTextNode(s));}});
    p.replaceChild(f,x);});
}
""".replace("@NOT@", NOT_HIM.replace("\\", "\\\\")).replace("@SKIP@", SKIP)

_TOK = re.compile(r"<!--.*?-->|<(/?)([a-zA-Z][\w-]*)((?:[^>\"']|\"[^\"]*\"|'[^']*')*)>|[^<]+|<", re.S)
_CLASS = re.compile(r"\sclass=(?:\"([^\"]*)\"|'([^']*)')")


def of(teams) -> dict:
    """{manager: {"cls"}} from the view's teams (a list, or a dict by manager)."""
    return {t["manager"]: {"cls": t["cls"]} for t in (teams.values() if isinstance(teams, dict) else teams)}


def pattern(teams: dict):
    names = sorted((escape(n) for n in teams), key=len, reverse=True)
    return re.compile(r"\b(" + "|".join(re.escape(n) for n in names) + r")\b" + NOT_HIM) if names else None


def one(m: str, cls: str, text: str = None) -> str:
    return f'<span class="v2-mgr {escape(cls, quote=True)}">{escape(m if text is None else text)}</span>'


def _text(t: str, pat, by: dict) -> str:
    """Escaped text with its names wrapped."""
    return pat.sub(lambda x: f'<span class="v2-mgr {by[x.group(1)]}">{x.group(1)}</span>', t)


def _by(teams: dict) -> dict:
    return {escape(m): escape(t["cls"], quote=True) for m, t in teams.items()}


def line(text: str, teams: dict) -> str:
    """Escaped; every whole-word manager name colored."""
    pat = pattern(teams)
    return _text(escape(text), pat, _by(teams)) if pat else escape(text)


def _keeps(cls: str) -> bool:
    """A tag's names are in his color already (a team's chip is his ink on his tint; a free agent's is not)."""
    return bool(KEPT.search(cls) or (_CHIP.search(cls) and _TEAM.search(cls) and not _FA.search(cls)))


def paint(html: str, teams: dict) -> str:
    """Every manager's name in the page's visible text, in his color (module doc)."""
    pat = pattern(teams)
    if pat is None or not pat.search(html):
        return html
    by = _by(teams)
    out, held, depth, row = [], None, 0, False     # held: the open element whose inside is left as it is
    for x in _TOK.finditer(html):
        s, tag = x.group(0), x.group(2)
        if tag:
            tag = tag.lower()
            if held:
                if tag == held:
                    depth += -1 if x.group(1) else 0 if x.group(3).endswith("/") else 1
                    if depth == 0:
                        held = None
            elif not x.group(1) and not x.group(3).endswith("/"):
                c = _CLASS.search(x.group(3)) if tag not in RAW else None
                cls = (c.group(1) or c.group(2) or "") if c else ""
                if tag in RAW or _keeps(cls):
                    held, depth = tag, 1
                row = bool(ROWS.search(cls))
        elif not held and s[0] != "<":
            t = _text(s, pat, by)
            s = f"<span>{t}</span>" if row and t != s else t
            row = False
        out.append(s)
    return "".join(out)
