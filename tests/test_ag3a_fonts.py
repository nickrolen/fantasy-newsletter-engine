"""
tests/test_ag3a_fonts.py -- AG3a Part A (claude/HANDOFF_AG3A_FONTS_AND_NEAR_
WEEKS_2026-11-28.md): the hub's trimmed fonts, the check that every character
the hub shows is drawn, and the first load's target as one config key.

A. The fonts: the embedded files are the ones design/league-hub/fonts/
   coverage.json records; both families draw Basic Latin, Latin-1 and the
   accented names; nothing in a file is outside what is kept or outside its
   face's unicode-range; the four files stay trimmed.
B. The coverage check (hub_v2/fonts.audit; the publish check's step 6d): the
   synthetic publish passes; a new character fails it, named, however it is
   written (text, an entity, a script's escape, a stylesheet's content).
C. hub.first_load_target_bytes: required, a whole number, at most the budget;
   read by the two tests that hold the first load to it; printed by the check.

Made-up league only.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

import hub_ac1_fixture as AC1
import hub_v2_market_fixture as MF
from test_hub_v2 import synth_payload, PASS, TERMS, GEN, _archive
from test_hub_v2_players import synth_cards
from modules.hub_v2 import fonts, tokens, publish as v2pub, publish_check as pc

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- A. the fonts

def test_the_embedded_fonts_are_the_ones_the_record_describes(tmp_path, monkeypatch):
    rec = fonts.record()
    assert set(rec) == {f["file"] for f in fonts.faces()} and len(rec) == 4
    for name, r in rec.items():
        assert (tokens.FONTS / name).stat().st_size == r["bytes"]
    bad = json.loads(fonts.COVERAGE.read_text(encoding="utf-8"))
    first = sorted(bad["files"])[0]
    bad["files"][first]["sha256"] = "0" * 64
    other = tmp_path / "coverage.json"
    other.write_text(json.dumps(bad), encoding="utf-8")
    monkeypatch.setattr(fonts, "COVERAGE", other)
    with pytest.raises(fonts.FontError, match="is not the file"):
        fonts.record()
    del bad["files"][first]
    other.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(fonts.FontError, match="no entry"):
        fonts.record()
    monkeypatch.setattr(fonts, "COVERAGE", tmp_path / "nowhere.json")
    with pytest.raises(fonts.FontError, match="is missing"):
        fonts.record()


def test_both_families_draw_latin_1_and_the_accented_names():
    fam = fonts.by_family()
    assert set(fam) == {"Manrope", "Archivo Narrow"}
    both = fonts.covered()
    latin1 = set(range(0x20, 0x7F)) | set(range(0xA0, 0x100))
    assert latin1 <= both
    for name in ("Don\u010di\u0107", "Joki\u0107", "Valan\u010di\u016bnas", "Nurki\u0107", "\u015eeng\u00fcn",
                 "Porzi\u0146\u0123is", "\u0160ari\u0107", "Vu\u010devi\u0107", "Schr\u00f6der", "Bogdanovi\u0107",
                 "Jovi\u0107", "Mati\u0161i\u0107", "\u017di\u017ei\u0107", "Micha\u0142", "S\u0142awomir"):
        assert set(map(ord, name)) <= both, name
    # the symbols the hub writes that the fonts do have
    assert {0x00B7, 0x00D7, 0x2013, 0x2014, 0x2019, 0x201C, 0x201D, 0x2020, 0x2026, 0x203A, 0x2212} <= both
    # Latin Extended-A: Archivo Narrow has all of it; Manrope all but the 13 its own source lacks
    ext_a = set(range(0x100, 0x180))
    assert ext_a <= fam["Archivo Narrow"]
    assert sorted(ext_a - fam["Manrope"]) == [0x114, 0x115, 0x12C, 0x12D, 0x132, 0x133, 0x138, 0x13F, 0x140, 0x149,
                                              0x14E, 0x14F, 0x17F]


def test_a_file_holds_nothing_outside_what_is_kept_or_outside_its_faces_range():
    rec = fonts.record()
    for f in fonts.faces():
        kind = "latin-ext" if "latin-ext" in f["file"] else "latin"
        cps = set(rec[f["file"]]["codepoints"])
        assert rec[f["file"]]["kind"] == kind
        assert cps <= fonts.KEEP[kind], (f["file"], sorted(cps - fonts.KEEP[kind])[:5])
        assert cps <= f["range"], (f["file"], [hex(c) for c in sorted(cps - f["range"])[:5]])    # no dead glyph


def test_the_fonts_stay_trimmed_and_the_declared_lists_hide_nothing():
    rec = fonts.record()
    total = sum(r["bytes"] for r in rec.values())
    assert total <= 60_000, total                       # 74,920 as downloaded; 57,760 trimmed (11-28)
    assert sum(r["source_bytes"] for r in rec.values()) == 74_920
    drawn = set().union(*fonts.by_family(rec).values())
    assert not set(fonts.SYSTEM_FONT) & drawn           # a character a font draws is not "left to the device"
    assert not set(fonts.NOT_DRAWN) & drawn
    assert not set(fonts.SYSTEM_FONT) & set(fonts.NOT_DRAWN)
    for cp, why in list(fonts.SYSTEM_FONT.items()) + list(fonts.NOT_DRAWN.items()):
        assert isinstance(why, str) and why.strip()
    for f in json.loads(fonts.COVERAGE.read_text(encoding="utf-8"))["features"]:
        assert f in fonts.FEATURES
    assert "tnum" in fonts.FEATURES and "kern" in fonts.FEATURES       # tabular-nums and kerning are what the CSS uses


def test_the_sources_are_kept_and_are_never_embedded():
    assert sorted(p.name for p in fonts.SOURCE.glob("*.woff2")) == sorted(f["file"] for f in fonts.faces())
    css = tokens.css("")
    import base64
    for p in fonts.SOURCE.glob("*.woff2"):
        assert base64.b64encode(p.read_bytes()).decode("ascii")[:400] not in css
    for f in fonts.faces():
        assert base64.b64encode((tokens.FONTS / f["file"]).read_bytes()).decode("ascii") in css


@pytest.mark.slow
def test_the_script_reads_the_files_back_as_the_record_says():
    """python scripts/subset_hub_fonts.py --check: each embedded woff2 opened
    and its code points compared with the record (needs Brotli: the module, or
    node; without either the check cannot open a woff2 and is skipped)."""
    pytest.importorskip("fontTools")
    try:
        import brotli  # noqa: F401
    except ImportError:
        if not shutil.which("node"):
            pytest.skip("no brotli module and no node: a woff2 cannot be opened here")
    import subprocess
    import sys
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "subset_hub_fonts.py"), "--check"],
                       capture_output=True, text=True, cwd=str(ROOT))
    assert r.returncode == 0 and "PASS" in r.stdout, r.stdout + r.stderr


# ------------------------------------------------------- B. the coverage check

def test_a_new_character_is_named_however_it_is_written():
    snow = "U+2603 SNOWMAN"
    for piece in ("<p>\u2603</p>", "<p>&#9731;</p>", "<p>&#x2603;</p>", '<script>var s="\\u2603";</script>',
                  "<style>.x::after{content:'\\2603'}</style>",
                  '<script type="application/json">{"n": "\\u2603"}</script>'):
        a = fonts.audit({"here": piece})
        assert a["uncovered"] == [(snow, "here")], piece
    a = fonts.audit({"here": '<script>var s="\\ud83c\\udfc0";</script><p>\U0001F3C0</p>'})      # a surrogate pair joined
    assert a["uncovered"] == [("U+1F3C0 BASKETBALL AND HOOP", "here")]
    ok = fonts.audit({"a": "<p>Don\u010di\u0107 \u2212 3\u20132 \u00b7 \u2605 \u25b2 \u0394</p>\n\t",
                      "b": "<script>s.replace(/[\u0300-\u036f]/g,'')</script>"})
    assert ok["uncovered"] == [] and ok["system"] == [0x0394, 0x25B2, 0x2605] and ok["not_drawn"] == [0x0300, 0x036F]
    # the first piece a character is in is the one named
    a = fonts.audit({"first": "<p>\u2603</p>", "second": "<p>\u2603</p>"})
    assert a["uncovered"] == [(snow, "first")]
    with pytest.raises(fonts.FontError):
        fonts.parse_ranges("U+00FF, 0100")


def _check(tmp_path, p, name):
    e = _archive(tmp_path)
    p["v2"]["issue"]["file"] = e["enc"]
    p["newsletter"]["current"]["file"] = e["enc"]
    return pc.check(tmp_path, p, synth_cards(p), tmp_path / "_to_delete" / name / "publish", now=GEN, pictures=[],
                    terms=TERMS, echo=lambda *a, **k: None)


def _world():
    p = synth_payload()
    adv = AC1.advice()
    MF.add_market(p, advice=adv)
    AC1.advice_view(p, adv)
    return p


@pytest.mark.slow
def test_the_published_hub_shows_only_characters_the_fonts_draw_or_the_declared_ones(tmp_path):
    rep = _check(tmp_path, _world(), "ok")
    f = rep["text_audit"]["fonts"]
    assert f["uncovered"] == [], f["uncovered"]
    assert f["covered"] > 90 and set(f["system"]) <= set(fonts.SYSTEM_FONT)
    assert not [x for x in rep["problems"] if "no hub font draws" in x]
    line = [x for x in pc.summary(rep) if x.strip().startswith("fonts:")]
    assert line and "0 not covered" in line[0]


@pytest.mark.slow
def test_a_new_character_in_the_published_hub_fails_the_publish_check_by_name(tmp_path):
    p = _world()
    m = p["v2"]["team_order"][0]
    p["v2"]["teams"][m]["team"] = p["v2"]["teams"][m]["team"] + " \u2603"
    rep = _check(tmp_path, p, "snow")
    assert not rep["ok"]
    hit = [x for x in rep["problems"] if "no hub font draws" in x]
    assert hit and "U+2603 SNOWMAN" in hit[0]
    assert rep["text_audit"]["fonts"]["uncovered"][0][0] == "U+2603 SNOWMAN"


# ------------------------------------------------- C. the first load's target

def test_the_first_load_target_is_one_required_key():
    from modules.data_loader import _LEAGUE_CONFIG
    t = v2pub.target_bytes()
    assert t == _LEAGUE_CONFIG["hub"]["first_load_target_bytes"] and 0 < t <= v2pub.budget_bytes()
    hub = {"first_load_budget_kb": 300}
    with pytest.raises(v2pub.V2PublishError, match="first_load_target_bytes is missing"):
        v2pub.target_bytes({"hub": dict(hub)})
    for bad in (True, "245000", 245000.0, 0, -1, None):
        with pytest.raises(v2pub.V2PublishError, match="whole number"):
            v2pub.target_bytes({"hub": dict(hub, first_load_target_bytes=bad)})
    with pytest.raises(v2pub.V2PublishError, match="above the budget"):
        v2pub.target_bytes({"hub": dict(hub, first_load_target_bytes=300_001)})
    assert v2pub.target_bytes({"hub": dict(hub, first_load_target_bytes=300_000)}) == 300_000


def test_the_two_first_load_tests_read_the_key_and_carry_no_number_of_their_own():
    for name in ("test_5b.py", "test_advice_goals_hub.py"):
        src = (ROOT / "tests" / name).read_text(encoding="utf-8")
        assert "target_bytes()" in src, name
        assert not re.search(r"<=\s*24[05]_?000", src), name


@pytest.mark.slow
def test_the_publish_check_prints_the_target_beside_the_budget(tmp_path, monkeypatch):
    rep = _check(tmp_path, _world(), "t")
    assert rep["target"] == v2pub.target_bytes() and rep["over_target"] is False
    lines = pc.summary(rep)
    i = [k for k, x in enumerate(lines) if "first load (index.html as served)" in x][0]
    assert f"first-load target: {rep['target']:,} bytes" in lines[i + 1] and "under" in lines[i + 1]
    over = dict(rep, target=rep["first_load"] - 1, over_target=True)
    assert "OVER THE TARGET by 1" in "\n".join(pc.summary(over))
    # required: without the key the check refuses before it builds anything
    from modules import data_loader
    hub = {k: v for k, v in data_loader._LEAGUE_CONFIG["hub"].items() if k != "first_load_target_bytes"}
    monkeypatch.setitem(data_loader._LEAGUE_CONFIG, "hub", hub)
    with pytest.raises(v2pub.V2PublishError, match="first_load_target_bytes is missing"):
        _check(tmp_path, _world(), "nokey")
