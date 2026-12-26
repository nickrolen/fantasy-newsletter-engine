"""HUB-C (12-10): smaller files, nothing removed (Nick, 12-10: "I don't want
ANY CONTENT removed from the hub ... any change you can make that reduces file
sizes, but doesnt actually take anything OFF the hub itslef, do it!").

    1. the Players tables cut into parts under PLAYERS_PART_BYTES, between
       rows, joined back into the one table exactly (publish.split_rows,
       players_files; the page's plParts);
    2. the Simple table a lazy part too, opened on the Players screen's first
       show; search and the filters before and after it opens;
    3. the fonts as their own files beside index.html (fonts.served,
       serve_from_files; the shell preloads them), the licence beside them;
    4. the page script without its comment lines and indents.
Synthetic league only (Marcus, Tyler, Dana, Jordan), plus one read-only real
check (slow, real)."""
import base64
import copy
import gzip
import hashlib
import json
import re
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest

import test_hub_v2 as TH
from test_hub_v2 import synth_payload, GEN, PASS, TERMS

from modules import hub_page, hub_publish
from modules.hub_v2 import (fonts, page, page_players as PP, publish as v2pub, publish_check as pc, tokens,
                            view)
from hub_names import plain                            # NB3: a name's color is tests/test_nb3_names.py's

ROOT = Path(__file__).resolve().parents[1]
HAS_NODE = shutil.which("node") is not None


SMALL = 4_000            # a Players part limit that splits the synthetic league's "All" table (about 5.9 KB)


def _table(n: int, cell: int = 60, seed: int = 7) -> str:
    """A made-up Players-like table: a head row and n body rows of varied text
    (a fixed pseudo-random stream, so gzip packs it like real rows)."""
    x = seed
    rows = []
    for i in range(n):
        cells = []
        for _c in range(8):
            t = []
            for _w in range(max(1, cell // 8)):
                x = (x * 1103515245 + 12345) % (1 << 31)
                t.append(format(x, "08x"))
            cells.append(f"<td>{''.join(t)}</td>")
        rows.append(f'<tr data-i="{i}" data-q="made up {i}"><td class="v2-sticky">Made Up {i}</td>{"".join(cells)}</tr>')
    return ('<div class="lh-sechead"><h2>Players</h2></div><div class="v2-scroll"><table class="lh-table v2-pt" '
            'data-ptable="t"><thead><tr><th data-k="name">Player</th></tr></thead><tbody>'
            + "".join(rows) + '</tbody></table></div><div class="lh-table-note">a note</div>')


def _build(tmp_path, p=None, name="x"):
    p = p or synth_payload()
    e = TH._archive(tmp_path)
    p["v2"]["issue"]["file"] = e["enc"]
    out = tmp_path / "_to_delete" / name / "publish"
    rep = v2pub.build(tmp_path, p, PASS, salt=b"\x02" * 16, out_dir=out, iterations=1000, terms=TERMS, now=GEN,
                      strict_issues=False)
    return p, out, rep


def _page(out):
    sh = (out / "index.html").read_text(encoding="utf-8")
    bundle = json.loads(re.search(r'id="hub-bundle">(.*?)</script>', sh, re.S).group(1))
    return sh, v2pub.open_inner(PASS, bundle)["page"]


def _open_list(out, raw: str) -> list:
    import html as _h
    refs = json.loads(_h.unescape(raw))
    return [pc.open_part(out, r)["html"] for r in refs]


def _preview_vm(tmp_path, p):
    return view.build(copy.deepcopy(p), mode="preview", now=GEN, pictures=[], base=tmp_path)


# =============================================================================
# 1. the split
# =============================================================================

def test_a_table_that_fits_stays_one_piece():
    h = _table(20)
    assert v2pub.sealed_bytes(h) < v2pub.PLAYERS_PART_BYTES
    assert v2pub.split_rows(h) == [h]


def test_the_split_cuts_only_between_rows_and_joins_back_exactly():
    h = _table(400)
    whole = v2pub.sealed_bytes(h)
    assert whole > 2 * v2pub.PLAYERS_PART_BYTES                       # three parts at least
    pieces = v2pub.split_rows(h)
    assert len(pieces) >= 3 and "".join(pieces) == h
    assert all(v2pub.sealed_bytes(x) <= v2pub.PLAYERS_PART_BYTES for x in pieces)
    for x in pieces[:-1]:
        assert x.endswith("</tr>")                                      # cut after a row ...
    for x in pieces[1:]:
        assert x.startswith("<tr ")                                     # ... before the next one
    # each body row whole in one piece, in the table's order
    got = [int(i) for x in pieces for i in re.findall(r'<tr data-i="(\d+)"', x)]
    assert got == list(range(400))


def test_the_sealed_size_is_exact():
    from modules import hub_crypto, hub_cards
    h = _table(30)
    _k, blob = hub_crypto.seal_by_content(b"\x01" * 32, hub_cards._gz({"html": h}))
    assert len(blob) == v2pub.sealed_bytes(h)


@pytest.mark.parametrize("n", [150, 300, 600])
def test_every_part_stays_under_its_limit_at_twice_todays_rows_and_more(n):
    """Today's Players list is ~150 rows; the split holds at any length: more
    rows make more parts, never a bigger one."""
    pieces = v2pub.split_rows(_table(n, cell=72))
    assert all(v2pub.sealed_bytes(x) <= v2pub.PLAYERS_PART_BYTES < v2pub.LAZY_CAP_BYTES for x in pieces)
    assert "".join(pieces) == _table(n, cell=72)


def test_a_single_row_over_the_limit_refuses():
    h = _table(4, cell=2000)
    with pytest.raises(v2pub.V2PublishError, match="no cut"):
        v2pub.split_rows(h, limit=2_000)


def test_published_every_players_table_is_lazy_and_joins_to_the_previews_table(tmp_path, monkeypatch):
    """Split hard (a tiny limit) so every group and the Simple table come in
    several parts: each table's parts, opened and joined, are the preview's
    table byte for byte (the same rows, columns, order and sort data)."""
    monkeypatch.setattr(v2pub, "PLAYERS_PART_BYTES", SMALL)
    p, out, rep = _build(tmp_path)
    sh, pg = _page(out)
    vm = _preview_vm(tmp_path, p)
    det = vm["players"]["detail"]
    want = {g["key"]: PP.group_html(g, det) for g in det["groups"]}
    want["simple"] = PP.simple_table_html(vm["players"])
    got = {}
    for key, raw in re.findall(r'data-pgroup="([^"]+)" hidden data-parts=\'([^\']*)\'', pg):
        got[key] = _open_list(out, raw)
    m = re.search(r"<div data-plsimple data-parts='([^']*)'>", pg)
    assert m, "the Simple table's placeholder"
    got["simple"] = _open_list(out, m.group(1))
    assert set(got) == set(want)
    assert any(len(v) > 1 for v in got.values())                     # really split
    for k in want:
        assert "".join(got[k]) == want[k], k
    # the report names every part; the first load carries no Players row
    n_files = sum(len(v) for v in got.values())
    assert len(rep["players_parts"]) == n_files
    assert 'id="pl-table"' not in pg and 'data-ptable=' not in pg
    assert pg.count("Opening&hellip;") >= len(got)


def test_splitting_changes_no_word_on_the_hub(tmp_path, monkeypatch):
    """The whole published hub, every part opened: the same visible words
    and the same Players tables whether a table rides in one part or many."""
    def words(limit, name):
        monkeypatch.setattr(v2pub, "PLAYERS_PART_BYTES", limit)
        d = tmp_path / name
        d.mkdir()
        p = json.loads(json.dumps(synth_payload()))
        rep = pc.check(d, _with_issue(d, p), None, d / "_to_delete" / "c" / "publish",
                       now=GEN + timedelta(hours=1), pictures=[], terms=TERMS, keep_shown=True)
        assert rep["ok"], rep["problems"]
        from collections import Counter
        c = Counter()
        for h in rep["shown"].values():
            c.update(pc.visible_text(h).split())
        return c, rep
    a, ra = words(v2pub.PLAYERS_PART_BYTES, "one")
    b, rb = words(SMALL, "many")
    assert len(rb["build"]["players_parts"]) > len(ra["build"]["players_parts"])
    assert a == b


def _with_issue(d, p):
    """test_hub_switch._v2_world's: a real archived issue, and no player cards."""
    e = TH._archive(d)
    p = json.loads(json.dumps(p).replace("week08-aaaaaaaaaaaa.enc", e["enc"]))
    p["cards"] = None
    return p


def test_the_preview_keeps_every_players_table_inline(tmp_path):
    vm = _preview_vm(tmp_path, synth_payload())
    h = page.render(vm)
    assert 'id="pl-table"' in h and "data-parts='" not in h and "<div data-plsimple" not in h
    assert PP.simple_table_html(vm["players"]) in h
    for g in vm["players"]["detail"]["groups"]:
        assert PP.group_html(g, vm["players"]["detail"]) in plain(h)


def test_the_renderers_do_no_arithmetic():
    import inspect
    for fn in (PP.simple_table_html, PP._refs_attr, PP._risers_and_end):
        src = inspect.getsource(fn)
        assert not re.search(r"\b(round|float|sum|sorted|max|min|int)\(", src), fn.__name__


# =============================================================================
# 2. the page script: a table's parts joined in order; search before and after
# =============================================================================

def _js_between(src: str, a: str, b: str) -> str:
    return src[src.index(a):src.index(b)]


PARTS_RUN = r"""
const SRC = require('fs').readFileSync(0, 'utf8');
global.window = {addEventListener(){}};
global.location = {hash: '#/players'};
const log = [];
global.plFilter = function(){ log.push('filter'); };
let placeholder = null;
global.document = {querySelector: s => s === '[data-plsimple]' ? placeholder : null, addEventListener(){}};
function El(a){ this.a = Object.assign({}, a); this.innerHTML = ''; }
El.prototype.getAttribute = function(k){ return k in this.a ? this.a[k] : null; };
El.prototype.setAttribute = function(k, v){ this.a[k] = String(v); };
eval(SRC);
// parts that arrive out of order (the last first) still join in the table's order
const delay = {a: 30, b: 10, c: 0};
window.HUB = {part: r => new Promise(res => setTimeout(() => res({html: '<' + r.file + '>'}), delay[r.file]))};
const out = {};
const g = new El({'data-parts': JSON.stringify([{file: 'a'}, {file: 'b'}, {file: 'c'}])});
plParts(g, false); out.pending = g.getAttribute('data-loaded');
plParts(g, false);                                    // a second tap while it opens: no second fetch
placeholder = new El({'data-parts': JSON.stringify([{file: 'c'}, {file: 'a'}])});
let swapped = null;
Object.defineProperty(placeholder, 'outerHTML', {set(v){ swapped = v; }});
plRoute();
const bad = new El({'data-parts': JSON.stringify([{file: 'a'}, {file: 'zz'}])});
setTimeout(() => {
  window.HUB = {part: r => r.file === 'zz' ? Promise.reject(new Error('gone')) : Promise.resolve({html: 'x'})};
  plParts(bad, false);
}, 50);
setTimeout(() => {
  out.joined = g.innerHTML; out.loaded = g.getAttribute('data-loaded'); out.swapped = swapped;
  out.bad = bad.innerHTML; out.badLoaded = bad.getAttribute('data-loaded'); out.filters = log.length;
  console.log(JSON.stringify(out));
}, 120);
"""


@pytest.mark.skipif(not HAS_NODE, reason="node is not installed")
def test_a_tables_parts_open_together_and_join_in_the_tables_order():
    js = _js_between(PP.JS, "function plParts(", "window.addEventListener('hashchange',plRoute);")
    r = subprocess.run(["node", "-e", PARTS_RUN], input=js, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    assert o["pending"] == "p"                                         # opening: the tap sweep waits
    assert o["joined"] == "<a><b><c>" and o["loaded"] == "1"           # in order, whatever arrived first
    assert o["swapped"] == "<c><a>"                                    # the Simple placeholder REPLACED by the table
    assert "could not be opened" in o["bad"] and o["badLoaded"] == "1"
    assert o["filters"] == 2                                           # the search and filters re-applied on arrival


SEARCH_RUN = r"""
const SRC = require('fs').readFileSync(0, 'utf8');
function Row(q){ this.a = {'data-q': q, 'data-k': 'r', 'data-pos': 'PG', 'data-nba': 'AAA', 'data-age': '25',
  'data-h': '1'}; this.hidden = false; }
Row.prototype.getAttribute = function(k){ return this.a[k]; };
Row.prototype.closest = function(s){ return s === '#pl-table' ? {} : null; };
let tableIn = false;
const rows = [new Row('marcus guard'), new Row('tyler wing'), new Row('nikola jokic')];
const els = {'pl-search': {value: 'Jokić'}, 'pl-none': {hidden: false}};
global.document = {getElementById: id => id === 'pl-table' ? (tableIn ? {} : null) : els[id],
  querySelectorAll: () => tableIn ? rows : [], addEventListener(){}};
global.wFill = () => {};                                                // VTY2: the value columns' own script
eval(SRC);
const out = {};
plFilter(); out.beforeNone = els['pl-none'].hidden;                  // typed before the table is in
tableIn = true; plFilter();                                           // the part opened: plParts runs plFilter
out.afterShown = rows.filter(r => !r.hidden).map(r => r.a['data-q']); out.afterNone = els['pl-none'].hidden;
els['pl-search'].value = 'nobody'; plFilter(); out.noMatch = els['pl-none'].hidden;
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(not HAS_NODE, reason="node is not installed")
def test_search_before_and_after_the_simple_table_opens():
    """The rule, pinned: a query typed while the table opens is applied the
    moment it is in (plParts runs plFilter); before that, the screen says
    "Opening..." and never "No player matches"."""
    js = page.script()
    src = _js_between(js, "var FOLD=", "function plSort(")
    r = subprocess.run(["node", "-e", SEARCH_RUN], input=src, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    assert o["beforeNone"] is True                                    # "No player matches" stays hidden
    assert o["afterShown"] == ["nikola jokic"] and o["afterNone"] is True
    assert o["noMatch"] is False


def test_the_players_screen_opens_the_simple_table_on_its_first_show():
    js = PP.JS
    assert "function plRoute(){" in js and "window.addEventListener('hashchange',plRoute);" in js
    route = _js_between(js, "function plRoute(){", "window.addEventListener('hashchange',plRoute);")
    assert "!=='players'" in route and "plParts(el,true)" in route
    assert "setTimeout(plRoute,0);" in js                             # a load straight onto #/players
    assert page.script().count("function plParts(") == 1


def test_the_tap_sweep_waits_for_a_tables_parts():
    src = (ROOT / "scripts" / "hub_tap_sweep.py").read_text(encoding="utf-8")
    ready = src[src.index("def wait_ready("):src.index("def go(")]
    assert "querySelectorAll('[data-parts]')" in ready and "q.length===0" in ready


# =============================================================================
# 3. the fonts, their own files
# =============================================================================

def test_the_font_files_are_todays_faces_named_by_their_bytes():
    s = fonts.served()
    rec = fonts.record()
    woff = {k: v for k, v in s["files"].items() if k.endswith(".woff2")}
    assert len(woff) == 4 and sorted(woff) == sorted(s["fonts"])
    for name, rel in s["hrefs"].items():
        b = (tokens.FONTS / name).read_bytes()
        assert woff[rel] == b and hashlib.sha256(b).hexdigest() == rec[name]["sha256"]
        assert rel == f"fonts/{hashlib.sha256(b).hexdigest()[:16]}.woff2"
    assert {f["file"] for f in fonts.faces()} == set(s["hrefs"])


def test_the_licence_is_published_beside_them():
    lic = fonts.served()["files"][fonts.LICENCE_PATH].decode("ascii")
    assert lic.count("SIL OPEN FONT LICENSE Version 1.1") == 2
    assert "The Manrope Project Authors" in lic and "The Archivo Narrow Project Authors" in lic
    assert "Reserved Font Name" not in lic.split("PREAMBLE")[0]       # no RFN on either family
    assert "\r" not in lic


def test_the_page_loads_the_files_and_nothing_else_changes():
    css = tokens.css("")
    h = f"<style>{css}</style><p>text</p>"
    s = fonts.served()
    out = fonts.serve_from_files(h, s["hrefs"])
    assert "data:font/woff2" not in out
    assert sorted(re.findall(r"url\((fonts/[0-9a-f]{16}\.woff2)\)", out)) == sorted(s["fonts"])
    faces = re.findall(r"@font-face\s*\{[^}]*\}", out)
    assert len(faces) == 4 and all(re.search(r"font-display:\s*block", f) for f in faces)
    strip = lambda x: re.sub(r"@font-face\s*\{[^}]*\}", "", x)        # noqa: E731
    assert strip(out) == strip(h)                                      # every other byte as it was
    assert len(out) < len(h) - 70_000


def test_a_font_that_is_not_the_hubs_refuses():
    s = fonts.served()
    fake = "@font-face{font-family:'X';src:url(data:font/woff2;base64,AAAA) format('woff2');}"
    with pytest.raises(fonts.FontError):
        fonts.serve_from_files(f"<style>{tokens.css('')}{fake}</style>", s["hrefs"])
    with pytest.raises(fonts.FontError):
        fonts.serve_from_files("<p>data:font/woff2;base64,AAAA</p>", s["hrefs"])


def test_the_shell_preloads_the_fonts_and_lets_them_load():
    hrefs = fonts.served()["fonts"]
    sh = hub_page.shell_html("{}", "v2", hrefs)
    assert "font-src data: 'self'" in sh
    for f in hrefs:
        assert f'<link rel="preload" href="{f}" as="font" type="font/woff2" crossorigin>' in sh
    assert sh.index("<link rel=\"preload\"") < sh.index("<title>")
    # no fonts: the shells as before (v1 pinned elsewhere, byte for byte)
    plain = hub_page.shell_html("{}", "v2")
    assert "<link" not in plain and "font-src data:\">" in plain
    with pytest.raises(ValueError):
        hub_page.shell_html("{}", "v1", hrefs)
    with pytest.raises(ValueError):
        hub_page.shell_html("{}", "v2", ["fonts/x.woff2"])


def test_published_the_fonts_are_files_the_first_visit_and_a_repeat(tmp_path):
    p, out, rep = _build(tmp_path)
    sh, pg = _page(out)
    s = fonts.served()
    for rel, b in s["files"].items():
        assert (out / rel).read_bytes() == b
    assert "data:font/woff2" not in pg and "data:font/woff2" not in sh
    woff = sum(len(s["files"][f]) for f in s["fonts"])
    assert rep["first_visit_bytes"] == rep["served_bytes"] + woff and rep["repeat_visit_bytes"] == rep["served_bytes"]
    assert hub_publish.scan_dir(out, TERMS)["hits"] == {}             # the plaintext scan reads the font files too
    assert set(s["files"]) <= set(rep["files"])
    chk = pc.font_files_check(out, sh, pg)
    assert chk["problems"] == [] and chk["faces"] == 4 and chk["bytes"] == woff


def test_the_fonts_check_catches_a_changed_file(tmp_path):
    p, out, rep = _build(tmp_path)
    sh, pg = _page(out)
    f = out / fonts.served()["fonts"][0]
    f.write_bytes(b"\x01" + f.read_bytes()[1:] if f.read_bytes()[:1] != b"\x01" else b"\x02" + f.read_bytes()[1:])
    probs = pc.font_files_check(out, sh, pg)["problems"]
    assert any("not named by its bytes" in x for x in probs)
    assert any("not one of the hub's" in x for x in probs)


def test_the_publish_check_passes_and_the_first_load_is_under_its_target(tmp_path):
    d = tmp_path
    rep = pc.check(d, _with_issue(d, synth_payload()), None, d / "_to_delete" / "c" / "publish",
                   now=GEN + timedelta(hours=1), pictures=[], terms=TERMS)
    assert rep["ok"], rep["problems"]
    assert rep["first_load"] <= v2pub.target_bytes() and not rep["over_cap"]
    assert rep["font_files"]["faces"] == 4 and rep["first_visit"] > rep["repeat_visit"] == rep["first_load"]
    assert not rep["orphans"]
    lines = "\n".join(pc.summary(rep))
    assert "first visit (index.html + 4 font files)" in lines and "repeat visit (fonts cached)" in lines
    assert "Players parts: " in lines and "simple" in lines


def test_the_deploy_takes_the_font_files_and_only_them(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import hub_deploy as hd
    good = ["fonts/0123456789abcdef.woff2", "fonts/OFL.txt"]
    for bad in ("fonts/Manrope-latin.woff2", "fonts/notes.txt", "fonts/0123456789abcdef.woff", "fonts/a/b.woff2"):
        base, target = tmp_path / bad.replace("/", "_") / "base", tmp_path / bad.replace("/", "_") / "hub"
        files = {"index.html": b"<html>ciphertext</html>", bad: b"x"}
        for f, b in files.items():
            q = base / "output" / "hub_publish" / f
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_bytes(b)
        (target / ".git").mkdir(parents=True)
        with pytest.raises(hd.DeployRefused, match="never publishes"):
            hd.stage(base, target, terms=TERMS, out=lambda *a: None)
    base, target = tmp_path / "ok" / "base", tmp_path / "ok" / "hub"
    for f in ["index.html"] + good:
        q = base / "output" / "hub_publish" / f
        q.parent.mkdir(parents=True, exist_ok=True)
        q.write_bytes(b"made up")
    (target / ".git").mkdir(parents=True)
    r = hd.stage(base, target, terms=TERMS, out=lambda *a: None)
    assert set(good) <= set(r["files"])


def test_a_desk_build_clears_its_earlier_fonts(tmp_path):
    p, out, rep = _build(tmp_path)
    (out / "fonts" / "OFL.txt").write_bytes(b"an old licence")
    gone = v2pub.clear_superseded(out)
    assert sorted(g for g in gone if g.startswith("fonts/")) == sorted(fonts.served()["files"])


# =============================================================================
# 4. the page script, lean
# =============================================================================

def test_the_published_script_drops_only_comment_lines_and_indents(tmp_path):
    js = page.script()
    h = f"<p>x</p><script>{js}</script>"
    lean = page.strip_script_comments(h)
    body = lean[len("<p>x</p><script>"):-len("</script>")]
    assert len(body) < len(js) - 5_000
    want = [ln.strip(" \t") for ln in js.split("\n") if not ln.strip(" \t").startswith("//")]
    assert body.split("\n") == want                                 # every code line, in order, its text unchanged
    assert pc.visible_text(lean) == pc.visible_text(h)
    if HAS_NODE:
        f = tmp_path / "lean.js"
        f.write_text(body, encoding="utf-8")
        r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr


def test_a_script_with_a_multiline_string_is_left_whole(monkeypatch):
    monkeypatch.setattr(page, "script", lambda: "var a=`x\n// not a comment`;\n  // a comment\nb();")
    h = f"<script>{page.script()}</script>"
    assert page.strip_script_comments(h) == h
    monkeypatch.setattr(page, "script", lambda: "var a='x\\\n// still the string';\n// c\nb();")
    h = f"<script>{page.script()}</script>"
    assert page.strip_script_comments(h) == h


def test_published_the_page_carries_the_lean_script_the_preview_the_whole(tmp_path):
    p, out, rep = _build(tmp_path)
    _sh, pg = _page(out)
    assert page.strip_script_comments(f"<script>{page.script()}</script>")[8:-9] in pg
    assert "\n// " not in pg.split("<script>")[-1]
    vm = _preview_vm(tmp_path, p)
    assert page.script() in page.render(vm)


# =============================================================================
# real state (read-only; slow)
# =============================================================================

@pytest.mark.slow
@pytest.mark.real
def test_real_the_published_hub_is_whole_with_its_parts_under_the_cap(tmp_path):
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
    assert not rep["over_cap"] and rep["first_load"] <= v2pub.target_bytes()
    assert all(n <= v2pub.PLAYERS_PART_BYTES for n in rep["players_parts"].values())
    assert "simple" in rep["players_parts"] and rep["font_files"]["faces"] == 4
    assert rep["text_audit"]["fonts"]["uncovered"] == []
