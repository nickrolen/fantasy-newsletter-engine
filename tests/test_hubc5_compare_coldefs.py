"""HUB-C5 (12-10): Compare's pick list and data, and the column definitions,
out of the first load -- nothing on any screen changes (Nick, 12-10, 3:50 PM:
"Do it now."; his standing rule, 9:19 AM: "I don't want ANY CONTENT removed
from the hub ... any change you can make that reduces file sizes, but doesnt
actually take anything OFF the hub itslef, do it!").

    1. Compare: published, its pick list and its data (the preview's #v2-cmp)
       ride in lazy parts (publish.compare_files, page_players.
       compare_part_html; split_items keeps each under PLAYERS_PART_BYTES),
       opened on Compare's first show (the page's cmpReady);
    2. the column definitions (the preview's #v2-coldefs, page.coldefs_html):
       one lazy part fetched right after unlock (colLoad); a header popover
       opened before it lands says "Opening..." and fills in when it does.
Synthetic league only (Marcus, Tyler, Dana, Jordan), plus one read-only real
check (slow, real)."""
import collections
import copy
import html as _h
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import test_hub_v2 as TH
from test_hub_v2 import synth_payload, GEN, PASS, TERMS
from test_hub_v2_players import synth_cards

from modules import hub_publish
from modules.hub_v2 import page, page_players as PP, publish as v2pub, publish_check as pc, view
from hub_names import plain                            # NB3: a name's color is tests/test_nb3_names.py's

ROOT = Path(__file__).resolve().parents[1]
HAS_NODE = shutil.which("node") is not None
CMP_BLOCK = re.compile(r'<script type="application/json" data-cmp>(.*?)</script>', re.S)


def _build(tmp_path, p=None, name="x"):
    p = p or synth_payload()
    e = TH._archive(tmp_path)
    p["v2"]["issue"]["file"] = e["enc"]
    out = tmp_path / "_to_delete" / name / "publish"
    rep = v2pub.build(tmp_path, p, PASS, salt=b"\x02" * 16, out_dir=out, iterations=1000, terms=TERMS, now=GEN,
                      strict_issues=False)
    return p, out, rep


@pytest.fixture(scope="module")
def published(tmp_path_factory):
    """One synthetic publish that the read-only tests share (built once: shared_build.timed, so the
    fast tier's limit charges each test for its own work)."""
    import shared_build
    with shared_build.timed():
        return _build(tmp_path_factory.mktemp("hubc5"))


def _page(out):
    sh = (out / "index.html").read_text(encoding="utf-8")
    bundle = json.loads(re.search(r'id="hub-bundle">(.*?)</script>', sh, re.S).group(1))
    return v2pub.open_inner(PASS, bundle)["page"]


def _preview_vm(tmp_path, p):
    return view.build(copy.deepcopy(p), mode="preview", now=GEN, pictures=[], base=tmp_path)


def _cmp_refs(pg):
    return json.loads(_h.unescape(re.search(r"<div data-cmppick data-parts='([^']*)'>", pg).group(1)))


def _coldefs_ref(pg):
    return json.loads(_h.unescape(re.search(r"<div data-coldefs data-part='([^']*)' hidden></div>", pg).group(1)))


def _merge(htmls):
    """What the page's cmpReady does with the joined parts: the data blocks read (in order) and
    lifted out, the buttons left where the placeholder was."""
    joined = "".join(htmls)
    d = {"rows": {}}
    for m in CMP_BLOCK.findall(joined):
        o = json.loads(m.replace("<\\/", "</"))
        if "labels" in o:
            d["labels"], d["keys"] = o["labels"], o["keys"]
        d["rows"].update(o["rows"])
    return CMP_BLOCK.sub("", joined), d


# =============================================================================
# 1. published: the first load carries neither block; the parts are the preview's
# =============================================================================

def test_published_the_first_load_carries_neither_block(published):
    p, out, rep = published
    pg = _page(out)
    assert 'id="v2-cmp"' not in pg and 'id="v2-coldefs"' not in pg and 'class="v2-pick"' not in pg
    assert "data-cmp>" not in pg
    assert pg.count("<div data-cmppick data-parts='") == 1 and pg.count("<div data-coldefs data-part='") == 1
    # the compare screen's rows say Opening... until the data is in; the pick list too
    assert '<div id="cmp-rows"><p class="v2-part-load">Opening&hellip;</p></div>' in pg
    assert re.search(r"<div data-cmppick data-parts='[^']*'><p class=\"v2-part-load\">Opening&hellip;</p></div>", pg)
    assert set(rep["compare_parts"]) == {"compare"} and rep["coldefs_part"] > 0


def test_the_parts_open_to_the_previews_blocks_exactly(published, tmp_path):
    p, out, rep = published
    pg = _page(out)
    vm = _preview_vm(tmp_path, p)
    btns, data = _merge(pc.open_part(out, r)["html"] for r in _cmp_refs(pg))
    assert btns == PP.pick_html(vm["players"]["pick"])                       # every pick, byte for byte
    assert data == json.loads(vm["players"]["cmp_json"])                    # every row, every field
    assert list(data["rows"]) == [r["key"] for r in vm["players"]["pick"]]  # the list's order
    cd = pc.open_part(out, _coldefs_ref(pg))["html"]
    assert cd == page.coldefs_html()
    assert json.loads(re.search(r'id="v2-coldefs">(.*?)</script>', cd, re.S).group(1).replace("<\\/", "</")) \
        == __import__("modules.hub_v2.infotips", fromlist=["x"]).columns_flat()


def test_the_parts_are_sealed_and_reached(published):
    p, out, rep = published
    pg = _page(out)
    files = [r["file"] for r in _cmp_refs(pg)] + [_coldefs_ref(pg)["file"]]
    for f in files:
        b = (out / f).read_bytes()
        assert f in rep["files"] and b[:2] != b"\x1f\x8b"                  # sealed, not a plain gzip
        assert b"v2-pick" not in b and b"v2-coldefs" not in b and b"Marcus" not in b
        assert len(b) <= v2pub.PLAYERS_PART_BYTES <= v2pub.LAZY_CAP_BYTES
    assert hub_publish.scan_dir(out, TERMS)["hits"] == {}


def test_the_preview_keeps_both_inline(tmp_path):
    vm = _preview_vm(tmp_path, synth_payload())
    h = page.render(vm)
    assert "<div data-cmppick" not in h and "<div data-coldefs" not in h
    assert '<script type="application/json" data-cmp>' not in h
    assert h.count('id="v2-cmp"') == 1 and h.count(page.coldefs_html()) == 1
    assert PP.pick_html(vm["players"]["pick"]) in plain(h)
    assert '<div id="cmp-rows"></div>' in h        # no Opening... in the preview
    blob = re.search(r'<script type="application/json" id="v2-cmp">(.*?)</script>', h, re.S).group(1)
    assert json.loads(blob.replace("<\\/", "</")) == json.loads(vm["players"]["cmp_json"])


# =============================================================================
# 2. the split (split_items: split_rows' rule for a list)
# =============================================================================

def _made_up(n):
    """A made-up pick list and Compare data of n players (varied text, so gzip packs it like real)."""
    x = 11
    rows, cmp = [], {"labels": ["OVR", "FPPG"], "keys": ["ovr", "fppg"], "rows": {}}
    for i in range(n):
        x = (x * 1103515245 + 12345) % (1 << 31)
        k = f"made-up-{i}-{x:08x}"
        rows.append({"key": k, "name": f"Made Up {i}", "ovr": str(x % 99), "meta": f"PG {x:08x}",
                     "chip": {"m": "", "team": "Free agent"}, "data": {"q": f"made up {i} {x:x}"}})
        cmp["rows"][k] = {"name": f"Made Up {i}", "cmp": [{"t": f"{x % 97}", "k": x % 97},
                                                          {"t": f"{x:08x}", "k": None}], "ini": "MU"}
    return rows, cmp


def test_a_list_that_fits_is_one_part():
    rows, cmp = _made_up(20)
    got = v2pub.split_items(rows, lambda c, f: PP.compare_part_html(c, cmp, f))
    assert got == [PP.compare_part_html(rows, cmp, True)]


@pytest.mark.parametrize("n", [150, 400, 900])
def test_the_split_keeps_every_part_under_the_limit_and_joins_back(n):
    rows, cmp = _made_up(n)
    limit = 12_000
    got = v2pub.split_items(rows, lambda c, f: PP.compare_part_html(c, cmp, f), limit)
    assert all(v2pub.sealed_bytes(x) <= limit for x in got)
    if v2pub.sealed_bytes(PP.compare_part_html(rows, cmp, True)) > limit:
        assert len(got) > 1
    btns, data = _merge(got)
    assert btns == PP.pick_html(rows) and data == cmp                     # nothing lost, nothing reordered
    counts = [len(re.findall('class="v2-pick"', x)) for x in got]
    assert max(counts) - min(counts) <= 1                                  # equal counts
    assert sum(1 for x in got if '"labels"' in x) == 1 and '"labels"' in got[0]


def test_a_single_item_over_the_limit_refuses():
    rows, cmp = _made_up(3)
    with pytest.raises(v2pub.V2PublishError):
        v2pub.split_items(rows, lambda c, f: PP.compare_part_html(c, cmp, f), 200)


def test_published_split_hard_the_parts_join_to_the_preview(tmp_path, monkeypatch):
    whole = v2pub.split_items
    monkeypatch.setattr(v2pub, "split_items", lambda items, html_of, limit=None: whole(items, html_of, 1_200))
    p, out, rep = _build(tmp_path)
    assert len(rep["compare_parts"]) > 1 and list(rep["compare_parts"])[1] == "compare#2"
    pg = _page(out)
    refs = _cmp_refs(pg)
    assert len(refs) == len(rep["compare_parts"])
    btns, data = _merge(pc.open_part(out, r)["html"] for r in refs)
    vm = _preview_vm(tmp_path, p)
    assert btns == PP.pick_html(vm["players"]["pick"]) and data == json.loads(vm["players"]["cmp_json"])


def test_compare_data_and_pick_list_must_name_the_same_players(tmp_path):
    vm = _preview_vm(tmp_path, synth_payload())
    d = json.loads(vm["players"]["cmp_json"])
    d["rows"] = dict(reversed(list(d["rows"].items())))
    vm["players"]["cmp_json"] = json.dumps(d)
    with pytest.raises(v2pub.V2PublishError, match="different players"):
        v2pub.compare_files(vm, b"k" * 32, ())


def test_the_definitions_part_is_named_by_its_content():
    """Sealed by content: the same definitions publish to the same file, so a phone keeps it
    across publishes (a repeat visit fetches nothing, or a 304)."""
    a = v2pub.coldefs_files(b"k" * 32)
    b = v2pub.coldefs_files(b"k" * 32)
    assert a[1] == b[1] and a[0] == b[0]


# =============================================================================
# 3. moving them changes no word
# =============================================================================

def _open_all(out):
    pg = _page(out)
    pieces = {"page": pg}

    def refs_in(h):
        r = [[json.loads(_h.unescape(x))] for x in re.findall(r"data-part='([^']*)'", h)]
        r += [json.loads(_h.unescape(x)) for x in re.findall(r"data-parts='([^']*)'", h)]
        r += [[json.loads(_h.unescape(x))] for x in re.findall(r"data-screen-part='([^']*)'", h)]
        return r
    todo, seen = refs_in(pg), set()
    while todo:
        rs = todo.pop(0)
        if rs[0]["file"] in seen:
            continue
        seen.update(r["file"] for r in rs)
        objs = [pc.open_part(out, r) for r in rs]
        if "html" not in objs[0]:
            continue
        h = "".join(o["html"] for o in objs)
        pieces["+".join(r["file"] for r in rs)] = h
        todo += refs_in(h)
    return pieces


def test_moving_them_changes_no_word_on_the_hub(tmp_path, monkeypatch):
    """The whole published hub, every part opened: the same visible words with
    the two blocks inline (as at HEAD) and as parts -- but for the two
    Opening... placeholders (the pick list, the compare screen's rows)."""
    def words(pieces):
        c = collections.Counter()
        for h in pieces.values():
            c.update(pc.visible_text(h).split())
        return c
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    _p, out_b, _r = _build(tmp_path / "b")
    with monkeypatch.context() as m:
        m.setattr(v2pub, "compare_files", lambda *a, **k: ({}, None, {}))
        m.setattr(v2pub, "coldefs_files", lambda *a, **k: ({}, None, None))
        _p, out_a, _r = _build(tmp_path / "a")
    a, b = words(_open_all(out_a)), words(_open_all(out_b))
    assert 'id="v2-cmp"' in _page(out_a) and 'id="v2-coldefs"' in _page(out_a)        # inline, as at HEAD
    assert b - a == collections.Counter({"Opening…": 2}) and a - b == collections.Counter()


# =============================================================================
# 4. the page script: Compare and the popovers before and after their parts land
# =============================================================================

def _js_between(src: str, a: str, b: str) -> str:
    return src[src.index(a):src.index(b)]


CMP_RUN = r"""
const SRC = require('fs').readFileSync(0, 'utf8');
global.window = {};
const log = {fetch: 0, ran: []};
let placeholder = null, rowsEl = {innerHTML: ''};
global.document = {
  getElementById: id => id === 'cmp-rows' ? rowsEl : null,     // published: no #v2-cmp in the page
  querySelector: s => s === '[data-cmppick]' ? placeholder : null,
  createElement: t => {                                           // a <template>: its content's data blocks
    const tpl = {_h: '', content: null};
    Object.defineProperty(tpl, 'innerHTML', {set(v){ tpl._h = v; const blocks = [];
      const re = /<script type="application\/json" data-cmp>([\s\S]*?)<\/script>/g; let m;
      while ((m = re.exec(v))) { const b = {textContent: m[1], whole: m[0], remove(){ tpl._h = tpl._h.replace(b.whole, ''); }};
        blocks.push(b); }
      tpl.content = {querySelectorAll: () => blocks, get html(){ return tpl._h; }}; }});
    return tpl; }};
function El(a){ this.a = Object.assign({}, a); this.innerHTML = ''; this.put = null; }
El.prototype.getAttribute = function(k){ return k in this.a ? this.a[k] : null; };
El.prototype.setAttribute = function(k, v){ this.a[k] = String(v); };
El.prototype.replaceWith = function(c){ this.put = c.html; };
eval(SRC);
const blk = o => '<script type="application/json" data-cmp>' + JSON.stringify(o) + '</script>';
const parts = {a: '<b1>' + blk({labels: ['OVR'], keys: ['ovr'], rows: {x: {name: 'X'}}}),
               b: '<b2>' + blk({rows: {y: {name: 'Y'}}}), c: '<b3>' + blk({rows: {z: {name: 'Z'}}})};
const delay = {a: 30, b: 10, c: 0};
const out = {};
// before the parts: nothing runs, Opening... stays; a later call replaces an earlier one's wait
window.HUB = {part: r => { log.fetch++; return new Promise(res => setTimeout(() => res({html: parts[r.file]}), delay[r.file])); }};
placeholder = new El({'data-parts': JSON.stringify([{file: 'a'}, {file: 'b'}, {file: 'c'}])});
cmpReady(() => log.ran.push('first'));
out.pending = placeholder.getAttribute('data-loaded');
cmpReady(() => log.ran.push('second'));              // a second show while it opens: no second fetch
out.ranBefore = log.ran.length;
setTimeout(() => {
  out.fetches = log.fetch; out.ran = log.ran.slice(); out.put = placeholder.put;
  const D = cmpData(); out.labels = D.labels; out.keys = D.keys; out.rows = Object.keys(D.rows);
  cmpReady(() => log.ran.push('now'));               // once in: at once
  out.ranAfter = log.ran.slice();
  // a failed part: the message, in the list and the compare screen's rows
  CMP = null; cmpWait = null;
  window.HUB = {part: r => r.file === 'zz' ? Promise.reject(new Error('gone')) : Promise.resolve({html: 'x'})};
  placeholder = new El({'data-parts': JSON.stringify([{file: 'a'}, {file: 'zz'}])});
  cmpReady(() => log.ran.push('never'));
  setTimeout(() => { out.bad = placeholder.innerHTML; out.badRows = rowsEl.innerHTML;
    out.badLoaded = placeholder.getAttribute('data-loaded'); out.final = log.ran.slice();
    console.log(JSON.stringify(out)); }, 30);
}, 120);
"""


@pytest.mark.skipif(not HAS_NODE, reason="node is not installed")
def test_compares_parts_open_together_join_in_order_and_run_the_latest_show():
    js = page.script()
    src = _js_between(js, "var CMP=null,", "function mk(")
    r = subprocess.run(["node", "-e", CMP_RUN], input=src, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    assert o["pending"] == "p" and o["ranBefore"] == 0                 # opening (the tap sweep waits); nothing drawn
    assert o["fetches"] == 3                                          # one fetch a part, not two
    assert o["ran"] == ["second"]                                     # only the latest show's
    assert o["put"] == "<b1><b2><b3>"                                 # the buttons in order, the data lifted out
    assert o["labels"] == ["OVR"] and o["keys"] == ["ovr"] and o["rows"] == ["x", "y", "z"]
    assert o["ranAfter"] == ["second", "now"]
    assert "could not be opened" in o["bad"] and "could not be opened" in o["badRows"] and o["badLoaded"] == "1"
    assert o["final"] == ["second", "now"]


COL_RUN = r"""
const SRC = require('fs').readFileSync(0, 'utf8');
global.window = {};
const defs = {'roster|min': ['MIN', 'Minutes per game.']};
let placeholder = null, inPage = false;
function E(tag){ this.tag = tag; this.kids = []; this.hidden = false; this.a = {}; this.cls = ''; }
Object.defineProperty(E.prototype, 'textContent', {get(){ return this._t !== undefined ? this._t :
  this.kids.map(k => k.textContent).join('|'); }, set(v){ this._t = v || undefined; this.kids = []; }});
E.prototype.appendChild = function(k){ this.kids.push(k); this._t = undefined; return k; };
E.prototype.setAttribute = function(k, v){ this.a[k] = String(v); };
E.prototype.getAttribute = function(k){ return k in this.a ? this.a[k] : null; };
E.prototype.hasAttribute = function(k){ return k in this.a; };
E.prototype.addEventListener = function(){};
global.hub = new E('div');
global.mk = function(t, c, x){ const e = new E(t); if (x !== undefined) { e.textContent = x; } return e; };
global.placePop = function(){};
global.setTimeout = global.setTimeout;
global.document = {
  getElementById: id => (id === 'v2-coldefs' && inPage) ? {textContent: JSON.stringify(defs)} : null,
  querySelector: s => (s === '[data-coldefs]' && !inPage) ? placeholder : null,
  createElement: t => new E(t)};
let release = null, fetches = 0;
window.HUB = {part: r => { fetches++; return new Promise((res, rej) => { release = ok => ok ? res({html: '<defs>'}) : rej(new Error('x')); }); }};
placeholder = {getAttribute: k => k === 'data-part' ? '{"file":"d"}' : null};
Object.defineProperty(placeholder, 'outerHTML', {set(v){ inPage = (v === '<defs>'); }});
eval(SRC);
const out = {};
const btn = new E('button'); btn.setAttribute('data-colh', 'roster|min');
out.defsBefore = colDefs();
colOpen(btn);                                        // tapped before the part lands
out.opening = COLPOP.textContent; out.shown = !COLPOP.hidden; out.expanded = btn.getAttribute('aria-expanded');
out.fetches = fetches;                               // colLoad already asked (the page's setTimeout(colLoad,0) too)
release(true);
setTimeout(() => {
  out.filled = COLPOP.textContent; out.defsAfter = colDefs() !== null;
  // a failed part: the message, never an empty or a wrong definition
  inPage = false; COLDEFS = null; colWait = false; colFor = null;
  colOpen(btn); out.opening2 = COLPOP.textContent;
  release(false);
  setTimeout(() => { out.failed = COLPOP.textContent; console.log(JSON.stringify(out)); }, 10);
}, 10);
"""


@pytest.mark.skipif(not HAS_NODE, reason="node is not installed")
def test_a_popover_opened_before_the_definitions_land_says_opening_then_fills_in():
    js = page.script()
    src = _js_between(js, "var COLDEFS=null,", "document.addEventListener('click',function(e){\n  var b=e.target")
    r = subprocess.run(["node", "-e", COL_RUN], input=src, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    assert o["defsBefore"] is None                                    # not cached as empty
    assert o["opening"] == "Opening…" and o["shown"] and o["expanded"] == "true"
    assert o["fetches"] == 1                                          # one fetch, however many taps or timers
    assert o["filled"] == "MIN|Minutes per game." and o["defsAfter"]  # the definition, once it lands
    assert o["opening2"] == "Opening…"
    assert o["failed"] == "This part could not be opened. Reload the page."


def test_the_definitions_are_fetched_right_after_unlock_and_compare_reads_through_cmpready():
    js = page.script()
    assert "setTimeout(colLoad,0);" in js                             # the default: background after unlock
    assert "COLDEFS=e?JSON.parse(e.textContent):{}" not in js         # an absent block is never cached as {}
    sc = _js_between(js, "function showCompare(", "function showPick(")
    assert sc.startswith("function showCompare(a,b){cmpReady(function(){") and sc.rstrip().endswith("});}")
    sp = _js_between(js, "function showPick(", "function pickFilter(")
    assert "cmpReady(function(){var A=cmpData().rows[a];" in sp
    assert js.count("function cmpReady(") == 1 and js.count("function colLoad(") == 1
    # route() still calls the same two functions on the compare screens
    rt = _js_between(js, "function route(){", "window.addEventListener('hashchange',function(){depth++;route();});")
    assert "else if(dyn==='compare-pick'){showPick(parts[2]);}" in rt
    assert "else if(dyn==='compare'){showCompare(parts[2],parts[3]);}" in rt


def test_the_lean_published_script_parses(published, tmp_path):
    if not HAS_NODE:
        pytest.skip("node is not installed")
    p, out, rep = published
    pg = _page(out)
    body = re.findall(r"<script>(.*?)</script>", pg, re.S)[-1]
    f = tmp_path / "lean.js"
    f.write_text(body, encoding="utf-8")
    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


# =============================================================================
# 5. the publish check, the tap sweep
# =============================================================================

@pytest.mark.slow
def test_the_publish_check_opens_both_and_passes(tmp_path):
    """Slow: with the synthetic league's cards (Compare needs them), about 9 s on the VM under -n 3."""
    e = TH._archive(tmp_path)
    p = json.loads(json.dumps(synth_payload()).replace("week08-aaaaaaaaaaaa.enc", e["enc"]))   # cards kept
    rep = pc.check(tmp_path, p, synth_cards(p), tmp_path / "_to_delete" / "c" / "publish", now=GEN, pictures=[],
                   terms=TERMS, keep_shown=True, echo=lambda *a, **k: None)
    assert rep["ok"], rep["problems"]
    assert rep["orphans"] == [] and rep["compare_parts"] and rep["coldefs_part"]
    shown = "".join(rep["shown"].values())
    assert 'id="v2-coldefs"' in shown and "data-cmp>" in shown        # both audited, as parts
    assert rep["first_load"] <= v2pub.target_bytes()
    lines = "\n".join(pc.summary(rep))
    assert "Compare parts: compare " in lines and "column definitions part: " in lines


def test_the_tap_sweep_waits_for_the_definitions_and_compares_rows():
    src = (ROOT / "scripts" / "hub_tap_sweep.py").read_text(encoding="utf-8")
    ready = src[src.index("def wait_ready("):src.index("def go(")]
    assert "document.querySelector('[data-coldefs]')" in ready
    assert "s.querySelector('#cmp-rows > .v2-part-load')" in ready


# =============================================================================
# real state (read-only; slow)
# =============================================================================

@pytest.mark.slow
@pytest.mark.real
def test_real_compare_and_the_definitions_are_parts_and_the_hub_passes(tmp_path):
    import league_state
    from modules import hub_cards, hub_state as HS, team_pictures
    from modules.hub_v2 import data as v2data
    needed = [ROOT / "output" / "title_odds_latest.json", ROOT / "config" / "ROSTERS.json"]
    if not all(q.exists() for q in needed):
        pytest.skip("league state not in this checkout")
    league_state.skip_if_actuals_behind()
    try:
        r = league_state.real_hub()
    except HS.HubInputError as e:
        pytest.skip(f"the real hub does not build on this checkout's state: {e}")
    pub = v2data.attach_players(copy.deepcopy(r["payload"]), r["players"])
    cards = hub_cards.build(ROOT, r["payload"], echo=lambda *a, **k: None)
    pics, _n = team_pictures.data_uris(ROOT, list(pub["v2"]["team_order"]))
    rep = pc.check(ROOT, pub, cards, tmp_path / "check" / "publish", pictures=pics)
    assert rep["ok"], rep["problems"]
    assert rep["compare_parts"] and rep["coldefs_part"]
    assert all(n <= v2pub.PLAYERS_PART_BYTES for n in rep["compare_parts"].values())
    assert not rep["over_cap"] and rep["first_load"] <= v2pub.target_bytes()
