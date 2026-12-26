"""NB3 (12-25): a manager's name in his color, everywhere in the hub (claude/MANAGER_NAMES_EVERYWHERE_2026-12-25.md).
The one printer is hub_v2/names.py. These read the finished HTML: a visible name outside a colored element fails,
with the screen it is on. No browser here: the color a name gets is worked out from the page's own rules and tokens."""
import inspect
import json
import re
import shutil
import subprocess
from html.parser import HTMLParser

import pytest

import hub_ag3a_fixture as AG3A
import hub_v2_front_fixture as FF
import hub_v2_market_fixture as MF
import test_hub_v2 as T2
from modules.hub_v2 import (front_office, ideas_card, names, page, page_advice, page_box, page_league, page_manager,
                            page_stats, tokens, trade_center, view)
from hub_names import plain

MGRS = T2.MGRS
T = {m: {"cls": f"lh-t-{T2.SLOTS[m]}"} for m in MGRS}
PATCHED = "names.paint(" in inspect.getsource(page.render)     # NB3's page.py patch: Home, Matchups, My team, Market's own
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

# WHERE A NAME MAY STAND PLAIN, and why:
#   option   the browser draws a picker's list itself: no color inside it
#   svg      a chart's labels are drawn in the team's color (lh-c-label: fill var(--team))
#   script, style, title   not text on the page
ALLOWED = {"option", "svg", "script", "style", "title"}
# and the classes that are his color already: names.KEPT, and a team's chip (his ink on his tint)


class _Plain(HTMLParser):
    """Every visible manager's name whose element isn't his color: [(screen, element, text)]."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.open, self.hits, self.seen = [], [], 0
        self.pat = re.compile(r"\b(?:" + "|".join(MGRS) + r")\b" + names.NOT_HIM)

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.open.append((tag, dict(attrs)))

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        for i in range(len(self.open) - 1, -1, -1):
            if self.open[i][0] == tag:
                del self.open[i:]
                return

    def handle_data(self, d):
        found = self.pat.findall(d)
        if not found:
            return
        self.seen += len(found)
        if any(t in ALLOWED or names._keeps(a.get("class") or "") for t, a in self.open):
            return
        where = next((a.get("data-route") or a.get("id") for t, a in reversed(self.open)
                      if a.get("data-route") or t == "template"), "")
        t, a = self.open[-1] if self.open else ("", {})
        self.hits.append((where, f'{t}.{a.get("class") or ""}', d.strip()[:80]))


def plain_names(h: str) -> list:
    p = _Plain()
    p.feed(h)
    p.close()
    return p.hits, p.seen


@pytest.fixture(scope="module")
def syn():
    """The made-up league, every part of it: Advice, Front office and the trade ideas too."""
    p = T2.synth_payload()
    adv = AG3A.advice()
    MF.add_market(p, advice=adv)
    AG3A.advice_view(p, adv)
    FF.add_front(p)
    vm = view.build(p, mode="preview", now=T2.GEN)
    return p, vm, page.render(vm)


# ---------------------------------------------------------------- the rule

@pytest.mark.parametrize("text, want", [
    ("Marcus", ["Marcus"]), ("Marcus 3-0", ["Marcus"]), ("v Dana 39-24", ["Dana"]), ("Marcus and Tyler", ["Marcus", "Tyler"]),
    ("Dana's Dimes", ["Dana"]), ("Marcus\u2019s 2027 2nd", ["Marcus"]), ("Dropped by Marcus Dec 21", ["Marcus"]),
    ("Marcus Week 9", ["Marcus"]), ("Dana Wks 7\u20138", ["Dana"]), ("Marcus IL", ["Marcus"]),
    ("Marcus Smart", []), ("Marcus Decker", []), ("Marcus van Dam", []), ("Marcuson", []), ("Jordanian", []),
    ("Tyler Smith Jr. joins Tyler", ["Tyler"]), ("", [])])
def test_whole_words_and_never_a_player_who_shares_his_name(text, want):
    h = names.line(text, T)
    assert re.findall(r'<span class="v2-mgr lh-t-\w+">(\w+)</span>', h) == want
    assert plain(h) == names.escape(text)
    assert names.paint(names.escape(text), T) == h


def test_a_line_is_escaped_first_and_each_name_has_his_own_class():
    h = names.line('<b>Marcus</b> & "Dana"', T)
    assert h == ('&lt;b&gt;<span class="v2-mgr lh-t-blue">Marcus</span>&lt;/b&gt; &amp; &quot;'
                 '<span class="v2-mgr lh-t-orange">Dana</span>&quot;')
    assert names.one("Dana", "lh-t-orange") == '<span class="v2-mgr lh-t-orange">Dana</span>'
    assert names.line("Marcus", {}) == "Marcus" and names.paint("<b>Marcus</b>", {}) == "<b>Marcus</b>"


def test_paint_touches_text_only_and_twice_is_once():
    h = ('<a href="#/teams/Marcus" aria-label="Marcus: \'details\'" data-tip-b="Dana > Tyler">Marcus</a>'
         "<div data-x='{\"m\":\"Dana\"}'>Dana<br>Tyler</div><script>var a='Marcus';</script><style>.Marcus{}</style>"
         '<select><option value="Dana">Dana</option></select><svg><text>Marcus 40.0%</text><path d="M0 0"/></svg>Jordan')
    g = names.paint(h, T)
    assert plain(g) == h                                                        # nothing else moved
    assert re.findall(r'v2-mgr lh-t-(\w+)">(\w+)<', g) == [("blue", "Marcus"), ("orange", "Dana"), ("teal", "Tyler"),
                                                          ("plum", "Jordan")]
    assert names.paint(g, T) == g


def test_a_name_in_his_color_already_is_left_and_a_free_agents_chip_is_not():
    for kept in ('<span class="lh-chip lh-t-blue v2-tap"><i></i>Marcus</span>', '<b class="lh-team-text lh-t-blue">Marcus 64.0%</b>',
                 '<span class="v2-bchip v2-bchip--team lh-t-blue">Marcus +2.0</span>', names.one("Marcus", "lh-t-blue")):
        assert names.paint(kept, T) == kept
        assert "v2-mgr lh-t-orange" in names.paint(kept + "Dana", T)              # and what follows it is colored
    assert "v2-mgr" in names.paint('<span class="lh-chip lh-chip--fa lh-t-blue">Marcus</span>', T)
    assert "v2-mgr" in names.paint('<span class="lh-chip">Marcus</span>', T)       # a chip with no team's color


def test_a_row_keeps_the_spaces_round_the_name():
    """A flex row lays out each piece of text on its own and trims it ("Marcus64.0%", seen at 390 px): there the whole
    text stays one piece."""
    h = names.paint('<span class="v2-bchip v2-bchip--up">Marcus 64.0%</span>', T)
    assert h == ('<span class="v2-bchip v2-bchip--up"><span><span class="v2-mgr lh-t-blue">Marcus</span> 64.0%</span></span>')
    assert plain(h) == '<span class="v2-bchip v2-bchip--up">Marcus 64.0%</span>'


class _Rows(HTMLParser):
    """Each name printed straight into an element the CSS lays out as a row or a grid, with other text beside it."""

    def __init__(self, css):
        super().__init__(convert_charrefs=True)
        self.open, self.bad = [], []
        self.cls, self.child = set(), set()                                       # ".x" and ".x>tag"
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", css, flags=re.S)):
            if not re.search(r"(?:^|;)\s*display:\s*(?:inline-)?(?:flex|grid)\b", body):
                continue
            for one in sel.split(","):
                one = one.strip()
                m = re.search(r"\.([\w-]+)\s*>\s*(\w+)$", one)
                if m:
                    self.child.add(m.groups())
                elif re.search(r"^\w*\.[\w-]+$", one):
                    self.cls.add(one.rsplit(".", 1)[1])

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            cls = (dict(attrs).get("class") or "").split()
            if "v2-mgr" in cls and self.open:
                self.open[-1]["name"] = True
            up = self.open[-1]["cls"] if self.open else []
            row = bool(self.cls & set(cls)) or any((u, tag) in self.child for u in up)
            self.open.append({"tag": tag, "cls": cls, "row": row, "name": False, "text": ""})

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_data(self, d):
        if self.open:
            self.open[-1]["text"] += d

    def handle_endtag(self, tag):
        while self.open:
            e = self.open.pop()
            if e["row"] and e["name"] and e["text"].strip():
                self.bad.append((e["tag"], " ".join(e["cls"]), e["text"].strip()[:60]))
            if e["tag"] == tag:
                return


def rows_split(h: str) -> list:
    p = _Rows(T2.ALL_CSS + "".join(m.CSS for m in (trade_center, ideas_card, page_manager, page_box, page_advice)))
    p.feed(h)
    return p.bad


def test_no_row_on_any_screen_splits_a_name_from_its_text(syn):
    p, vm, h = syn
    assert rows_split('<span class="v2-bchip">x <span class="v2-mgr lh-t-blue">Marcus</span></span>')      # it can fail
    assert rows_split('<div class="tc-grid"><span>1st <i class="v2-mgr">Dana</i></span></div>')
    assert rows_split(h) == []
    fo = "".join(front_office.parts_html(vm).values())
    assert "v2-mgr" in fo[fo.index("Top picks"):fo.index("Top picks") + 2_000] and rows_split(fo) == []


# ---------------------------------------------------------------- every screen

def _need(cond):
    return pytest.mark.skipif(not cond, reason="page.py doesn't color the page yet (NB3's patch 01_page_names.patch)")


@_need(PATCHED)
def test_no_name_on_the_page_is_plain(syn):
    """Home, Matchups, My team, Players, Market, League, the manager cards and every part the preview carries."""
    hits, seen = plain_names(syn[2])
    assert seen > 2_000 and hits == []


@_need(PATCHED)
def test_a_lazy_screen_leaves_the_page_colored(syn):
    p = syn[0]
    vm = view.build(p, mode="preview", now=T2.GEN)
    vm["lazy_screens"] = {tp["route"] for tp in vm["team_pages"]} | {mu["route"] for mu in vm["matchups"]}
    page.render(vm)
    assert len(vm["_screen_html"]) == len(vm["lazy_screens"])
    for sc in vm["_screen_html"]:
        hits, seen = plain_names(sc["html"])
        assert seen and hits == [], sc["route"]


def test_no_name_in_a_part_is_plain(syn):
    """Each screen's own HTML as publish seals it: drawn without the page round it, so it colors its own names."""
    p, vm, _h = syn
    lg, hist = vm["league"], vm["league"]["history"]
    ref = lambda *a: {"file": "x", "key": "y"}
    parts = {"finish": page_league.finish_html(lg, page._mono),
             "awards": page_league.awards_html(lg["awards"], page._mono, page._chart, page.INFO),
             "money": page_league.money_html(lg["money"], page._mono),
             "league": page_league.league_screen(vm, page._Ids(), page._info, page._mono, page._chart, "", ""),
             "managers": page_manager.screens(vm, "", page._chart, page._tip_attrs, lambda h, _vm: h)}
    for chip, _lab in hist["chips"]:
        parts[f"history {chip}"] = page_league.chip_html(hist, chip, page._mono)
    for model, which in ((hist["draft"], "draft"), (hist["trades"], "trades"), (lg["awards"], "potw")):
        for se, h in page_league.past_seasons(model, which).items():
            parts[f"{which} {se}"] = h
    put = lambda pid, h: parts.__setitem__(f"box {pid}", h) or ref()
    page_box.build_parts(vm, put)
    if PATCHED:                                                                   # its cards are page.py's
        page_box.build_weeks(vm, put)
    parts.update({f"stats {k}": h for k, h in page_stats.parts_html(vm).items()})
    parts.update({f"stats frame {tp['m']}": page_stats.frame_html(tp["m"], tp["team"], vm["tstats"], ref)
                  for tp in vm["team_pages"]})
    parts.update({f"front {m}": h for m, h in front_office.parts_html(vm).items()})
    for m, tv in vm["market"]["advice"]["teams"].items():
        parts[f"advice {m}"] = page_advice.team_html(tv, page._mono)
    bad = {k: hits for k, hits in ((k, plain_names(h)[0]) for k, h in parts.items()) if hits}
    assert bad == {} and len(parts) > 60
    for k in ("awards", "money", "finish", "league", "managers", "history h2h", "history trades", "front Dana", "advice Dana"):
        assert "v2-mgr" in parts[k], k


# the published parts whose names the page's script colors when they open: their HTML is NB1's and NB2's
SCRIPTED = {"market_files", "players_files", "card_files", "compare_files"}


@pytest.mark.slow
@_need(PATCHED)
def test_no_name_in_the_published_files_is_plain(tmp_path, monkeypatch):
    """The first load and every encrypted part, as publish seals them: each {"html"} on its way into a file. The
    preview can't show a miss here (render colors the parts it embeds): Team > Stats' switch was one."""
    import sys
    from modules import hub_cards
    from modules.hub_v2 import publish as v2pub
    from test_hub_v2_players import synth_cards
    got, gz, opened = [], hub_cards._gz, []

    def spy(o):
        f, who = sys._getframe(1), ""
        while f and not who:
            who = f.f_code.co_name if f.f_code.co_name.endswith("_files") else ""
            f = f.f_back
        if isinstance(o, dict) and "html" in o:
            got.append((who, o["html"]))
        return gz(o)
    monkeypatch.setattr(hub_cards, "_gz", spy)
    render = page.render
    monkeypatch.setattr(page, "render", lambda vm, **k: opened.append(render(vm, **k)) or opened[-1])
    e = T2._archive(tmp_path)
    p = T2.synth_payload()
    p["v2"]["issue"]["file"] = e["enc"]
    v2pub.build(tmp_path, p, T2.PASS, salt=b"\x01" * 16, out_dir=tmp_path / "pub", iterations=1000, terms=T2.TERMS,
                now=T2.GEN, pictures=[], cards=synth_cards(p))
    assert plain_names(opened[0])[0] == [] and len(got) > 100
    assert {"league_files", "stats_files", "box_files", "screen_files"} <= {w for w, _h in got}
    bad = [(w, hits[:2]) for w, hits in ((w, plain_names(h)[0]) for w, h in got if w not in SCRIPTED) if hits]
    assert bad == []


def test_the_check_itself_fails_on_a_plain_name():
    assert plain_names('<p class="lh-sub">Marcus leads</p>')[0] == [("", "p.lh-sub", "Marcus leads")]
    assert plain_names('<p class="v2-mgr lh-t-blue">Marcus</p>')[0] == []


def test_the_newsletter_is_not_touched():
    from pathlib import Path
    root = Path(page.__file__).resolve().parents[1]
    assert [f.name for f in root.glob("*.py") if "hub_v2 import names" in f.read_text(encoding="utf-8")
            or "hub_v2.names" in f.read_text(encoding="utf-8")] == []


# ---------------------------------------------------------------- the color it really gets

def _lum(c):
    f = [(v / 255 / 12.92 if v / 255 <= .03928 else ((v / 255 + .055) / 1.055) ** 2.4) for v in c]
    return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]


def _ratio(a, b):
    a, b = sorted((_lum(a), _lum(b)), reverse=True)
    return (a + .05) / (b + .05)


def _tok():
    css = tokens.css("")
    v = dict(re.findall(r"--([\w-]+)\s*:\s*(#[0-9A-Fa-f]{6})\b", css))
    return lambda n: tuple(int(v[n][i:i + 2], 16) for i in (1, 3, 5))


def test_the_ink_reads_on_every_light_background_and_the_mix_on_the_dark_one():
    c = _tok()
    for slot in ("blue", "orange", "teal", "plum"):
        ink, team, tint = c(f"team-{slot}-ink"), c(f"team-{slot}"), c(f"team-{slot}-tint")
        for bg in ("surface", "surface-subtle", "surface-sunken", "canvas"):
            assert _ratio(ink, c(bg)) >= 4.5, (slot, bg)
        assert _ratio(ink, tint) >= 4.5 and _ratio(tint, c("dark")) >= 4.5
        mix = tuple(.45 * a + .55 * b for a, b in zip(team, tint))
        assert _ratio(mix, c("dark")) >= 4.5, slot
        assert _ratio(ink, c("dark")) < 4.5                                      # why there is a dark shade at all


def test_nothing_on_the_page_outranks_his_color():
    """#hub .v2-mgr is an id and a class: only a rule with an id could beat it, and none reaches into the text."""
    css = re.sub(r"/\*.*?\*/", "", T2.ALL_CSS, flags=re.S)
    rules = [(s.strip(), b) for sel, b in re.findall(r"([^{}]+)\{([^{}]*)\}", css) for s in sel.split(",")]
    mine = [(s, b) for s, b in rules if "v2-mgr" in s]
    own = [b for s, b in mine if s == "#hub .v2-mgr"]
    assert own and all("color:var(--team-ink)" in b and "font-weight:800" in b for b in own) and "all:unset" in own[-1]
    assert {f"#hub {d} .v2-mgr" for d in names.DARK} <= {s for s, b in mine}
    for s, b in rules:
        if "#" in s and "color" in b and "v2-mgr" not in s and re.search(r"(?:^|[;{\s])color\s*:", b):
            assert not re.search(r"(?:\s|>)(?:span|\*)(?::[\w-]+(?:\([^)]*\))?)?$", s), s
    # a faded row fades his color below 4.5:1: the manager card's "Worst" trade is grey instead
    assert ".mc-muted{opacity" not in page_manager.CSS and ".mc-muted,.mc-muted b,.mc-muted span{color:var(--ink-3)}" in page_manager.CSS
    # each dark background is in the list: a picked chip and a picked Stats switch hold a name
    assert 'button.v2-fchip[aria-pressed="true"]{background:var(--dark)' in css
    assert '.v2-ts-swb[aria-pressed="true"]{background:var(--dark)' in css


# ---------------------------------------------------------------- the script

HAS_NODE = shutil.which("node") is not None
DOM = r"""
class N{constructor(){this.childNodes=[];this.parentElement=null;}
  appendChild(c){if(c.frag){c.childNodes.slice().forEach(x=>this.appendChild(x));return c;}
    if(c.parentElement){c.parentElement.childNodes=c.parentElement.childNodes.filter(x=>x!==c);}
    c.parentElement=this;this.childNodes.push(c);return c;}
  replaceChild(n,o){const i=this.childNodes.indexOf(o),k=n.frag?n.childNodes:[n];k.forEach(x=>x.parentElement=this);
    this.childNodes.splice(i,1,...k);o.parentElement=null;return o;}
  get textContent(){return this.nodeType===3?this.nodeValue:this.childNodes.map(c=>c.textContent).join('');}
  set textContent(t){this.childNodes=[];this.appendChild(T(t));}}
const T=t=>{const n=new N();n.nodeType=3;n.nodeValue=t;return n;};
const E=(tag,cls)=>{const n=new N();n.nodeType=1;n.tag=tag;n.className=cls||'';
  n.closest=sel=>{for(let x=n;x;x=x.parentElement){if(sel.split(',').some(s=>s[0]==='.'?(' '+x.className+' ').includes(' '+s.slice(1).split('[')[0]+' ')
    &&(!s.includes('[')||(/lh-t-/.test(x.className)&&!/lh-chip--fa/.test(x.className))):x.tag===s)){return x;}}return null;};return n;};
const html=n=>n.nodeType===3?n.nodeValue:'<'+n.tag+(n.className?' class="'+n.className+'"':'')+'>'+n.childNodes.map(html).join('')+'</'+n.tag+'>';
const mk=(t,c,x)=>{const e=E(t,c);if(x!==undefined){e.textContent=x;}return e;};
let watch=null;const hub=E('div');
const inp=JSON.parse(require('fs').readFileSync(0,'utf8'));
const document={querySelectorAll:()=>inp.mgrs.map(m=>({getAttribute:a=>a==='data-cls'?m[1]:m[0]})),
  createElement:t=>E(t),createTextNode:T,createDocumentFragment:()=>{const f=new N();f.frag=true;return f;},
  createTreeWalker:(r)=>{const a=[];(function w(n){n.childNodes.forEach(c=>{if(c.nodeType===3){a.push(c);}else{w(c);}});})(r);return {nextNode:()=>a.shift()||null};}};
const window={MutationObserver:1},getComputedStyle=e=>({display:/flex/.test(e.className)?'flex':'block'});
class MutationObserver{constructor(f){watch=f;}observe(t,o){if(t!==hub||!o.childList||!o.subtree){throw new Error('observe');}}}
"""
RUN = r"""
const out=inp.cases.map(c=>{const box=E(c[0],c[1]);const t=T(c[2]);box.appendChild(t);
  if(c[4]){box.appendChild(mk('b','',c[4]));}watch([{addedNodes:[c[3]?t:box]}]);
  const once=html(box);watch([{addedNodes:[box]}]);return [once,html(box)===once];});
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(not HAS_NODE, reason="node is not installed")
def test_the_script_colors_what_it_writes_as_elements_by_the_same_rule():
    texts = ["Marcus 64.0%, Tyler 36.0%", "Dropped by Dana Dec 21", "Marcus Smart", "Dana\u2019s longest", "Jordanian",
             "<img src=x> Dana", "Nobody"]
    cases = [["span", "lh-sub", t, False] for t in texts] + [["div", "lh-readout", "Marcus 250", True],
             ["span", "lh-chip lh-t-blue", "Marcus", False], ["span", "lh-chip lh-chip--fa lh-t-blue", "Marcus", False],
             ["span", "x-flex", "Marcus 64.0%", False], ["option", "", "Marcus", False],
             ["span", "v2-ts-sw", "Dana", False, "All teams"]]          # two elements' texts run together: "DanaAll teams"
    src = json.dumps({"mgrs": [[m, T[m]["cls"]] for m in MGRS], "cases": cases})
    r = subprocess.run(["node", "-e", DOM + names.JS + RUN], input=src, capture_output=True, text=True, encoding="utf-8",
                       timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    got = json.loads(r.stdout)
    assert all(same for _h, same in got)                                          # its own spans don't set it off again
    for t, (h, _s) in zip(texts, got):                                            # as names.line has it, text as text
        assert h == f'<span class="lh-sub">{re.sub(r"&lt;", "<", names.line(t, T)).replace("&gt;", ">")}</span>', t
    rest = [h for h, _s in got[len(texts):]]
    assert rest[0] == '<div class="lh-readout"><span class="v2-mgr lh-t-blue">Marcus</span> 250</div>'
    assert "v2-mgr" not in rest[1] and "v2-mgr" in rest[2] and "v2-mgr" not in rest[4]
    assert rest[3] == '<span class="x-flex"><span><span class="v2-mgr lh-t-blue">Marcus</span> 64.0%</span></span>'
    assert rest[5] == '<span class="v2-ts-sw"><span class="v2-mgr lh-t-orange">Dana</span><b>All teams</b></span>'


@pytest.mark.skipif(not HAS_NODE, reason="node is not installed")
def test_the_script_stops_on_a_player_whose_name_starts_with_a_managers():
    """12-26, the tap sweep: a text written alone ("Marcusson Alexander", "Marcus Smart") was replaced by a copy of
    itself, which the observer saw as new, forever: the page froze. What the script adds goes back to it here, as the
    browser does, until nothing is added."""
    run = r"""
const rep=N.prototype.replaceChild;let q=[];
N.prototype.replaceChild=function(n,o){const k=n.frag?n.childNodes.slice():[n];q.push({addedNodes:k});return rep.call(this,n,o);};
console.log(JSON.stringify(inp.texts.map(t=>{const b=E('td','');b.textContent=t;q=[{addedNodes:[b.childNodes[0]]}];
  let i=0;while(q.length&&i<50){const r=q;q=[];watch(r);i++;}return [i,b.textContent===t,html(b)];})));
"""
    texts = ["Marcusson Alexander", "Marcus Smart", "Marcus Smart, Dana 12", "Dana Marcus", "Marcus"]
    src = json.dumps({"mgrs": [[m, T[m]["cls"]] for m in MGRS], "texts": texts})
    r = subprocess.run(["node", "-e", DOM + names.JS + run], input=src, capture_output=True, text=True, encoding="utf-8",
                       timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    got = json.loads(r.stdout)
    assert all(n <= 5 and same for n, same, _h in got), got
    assert [h.count("v2-mgr") for _n, _s, h in got][:3] == [0, 0, 1] and "v2-mgr" in got[4][2]


def test_the_script_never_writes_html_and_is_in_the_page_once():
    assert "innerHTML" not in names.JS and "outerHTML" not in names.JS and "insertAdjacentHTML" not in names.JS
    assert page.script().count("function mgrPaint(") == 1
    assert "(?<" not in names.JS                                                  # an older iPhone can't read a look-behind
    assert "`" not in names.JS and names.JS.isascii()


# ---------------------------------------------------------------- the bytes

@pytest.mark.slow
def test_the_first_load_grows_by_at_most_2_kb(tmp_path, monkeypatch):
    from modules.hub_v2 import publish as v2pub

    def served(d):
        base = tmp_path / d
        base.mkdir()
        e = T2._archive(base)
        p = T2.synth_payload()
        p["v2"]["issue"]["file"] = e["enc"]
        return v2pub.build(base, p, T2.PASS, salt=b"\x01" * 16, out_dir=base / "pub", iterations=1000, terms=T2.TERMS,
                           now=T2.GEN, pictures=[])
    now = served("now")
    css, js = page_league.CSS, page_league.JS
    monkeypatch.setattr(page_league, "CSS", css.replace(names.CSS, "\n"))
    monkeypatch.setattr(page_league, "JS", js.replace(names.JS, "\n"))
    monkeypatch.setattr(names, "paint", lambda h, teams: h)
    was = served("was")
    grew = now["served_bytes"] - was["served_bytes"]
    print("NB3 first load", was["served_bytes"], now["served_bytes"], grew)
    assert 0 < grew <= 2_000 and now["over_cap"] == []
