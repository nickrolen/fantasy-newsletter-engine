"""
hub_v2/fonts.py -- what the hub's fonts draw, and the check that every
character the hub shows is drawn by them (AG3a, 2026-11-28).

THE FONTS: Manrope and Archivo Narrow, each a "latin" and a "latin-ext" woff2
in design/league-hub/fonts/, embedded in the page as base64 (tokens.css). They
are SUBSETS, cut by scripts/subset_hub_fonts.py from the files as downloaded
(design/league-hub/fonts/source/, never embedded) to KEEP below; every weight
is kept (the files are variable fonts, smaller than the static weights the
hub uses). design/league-hub/fonts/coverage.json records each embedded file's
SHA-256, size and code points; a font file that is not the one recorded
RAISES (the record and the file are written together, by the script).

    KEEP            the code points kept, per file kind
    FEATURES        the OpenType features kept (what the CSS can turn on)
    SYSTEM_FONT     characters the hub shows that neither font has a glyph
                    for: the device's own font draws them (it always has)
    NOT_DRAWN       characters in the page's script that are never drawn
    covered()       the code points BOTH families draw (a heading in Archivo
                    Narrow may hold any name the body text holds)
    audit(pieces)   every character of {where: html} that is not covered,
                    not in SYSTEM_FONT and not in NOT_DRAWN: the publish check
                    refuses it by name (publish_check, step 6d)
"""

from __future__ import annotations

import hashlib
import html as _html
import json
import re
import unicodedata
from pathlib import Path

from . import tokens

COVERAGE = tokens.FONTS / "coverage.json"
SOURCE = tokens.FONTS / "source"


class FontError(RuntimeError):
    pass


def _span(*parts) -> frozenset:
    out = set()
    for p in parts:
        out.update(range(p[0], p[1] + 1) if isinstance(p, tuple) else (p,))
    return frozenset(out)


# What each file keeps of its source (a code point the source lacks is not kept).
#   latin:      Basic Latin and the whole of Latin-1, the dotless i and OE
#               ligatures the source's latin file carries, and its punctuation:
#               en and em dashes, curly quotes, the bullet, the ellipsis, the
#               single guillemets, two spaces, the primes, the euro, the trade
#               mark, the up and down arrows and the minus.
#   latin-ext:  the whole of Latin Extended-A (every accented name: Doncic's
#               c-caron and c-acute, Sengun's S-cedilla, Valanciunas's
#               u-macron), the Romanian comma-below letters, the capital sharp
#               s and the dagger (the hub's footnote mark).
KEEP = {
    "latin": _span((0x0020, 0x007E), (0x00A0, 0x00FF), 0x0131, (0x0152, 0x0153), 0x2002, 0x2009,
                   (0x2013, 0x2014), (0x2018, 0x201A), (0x201C, 0x201E), 0x2022, 0x2026, (0x2032, 0x2033),
                   (0x2039, 0x203A), 0x20AC, 0x2122, 0x2191, 0x2193, 0x2212),
    "latin-ext": _span((0x0100, 0x017F), (0x0218, 0x021B), 0x1E9E, 0x2020),
}

# The layout features kept: the ones a browser applies by default, and tnum
# (the CSS's font-variant-numeric: tabular-nums). Dropped, with their extra
# glyphs: frac, numr, dnom, pnum -- nothing in the hub's CSS turns them on.
FEATURES = ("kern", "liga", "clig", "calt", "rlig", "locl", "ccmp", "mark", "mkmk", "tnum")

# Shown by the hub, in neither font (not in the sources either): the device's
# own font draws them, as it has since 4b. Adding one here is a decision that
# it may look different from phone to phone.
SYSTEM_FONT = {
    0x0394: "Greek capital delta: Title delta, the change columns",
    0x2192: "rightwards arrow: before -> after",
    0x2248: "almost equal to: Advice's \"within the noise of #1\" mark (AR2)",
    0x21BA: "anticlockwise open circle arrow: Market's reset",
    0x21C4: "right arrow over left arrow: a trade",
    0x24D8: "circled small i: the InfoTip mark",
    0x25B2: "up triangle: a rise",
    0x25B4: "small up triangle: an open picker",
    0x25BC: "down triangle: a fall",
    0x25BE: "small down triangle: a picker",
    0x25C6: "diamond: a playoff title on the manager card",
    0x2605: "star: a League Championship on the manager card",
    0x2691: "flag: Advice's flag",
    0x2713: "check mark: the player card's game log, a game his manager started him (PC2)",
}

# In the page's own script and never drawn: the two ends of the combining-mark
# range the search strips after NFD ("jokic" finds Jokic with his accent).
NOT_DRAWN = {0x0300: "the search's accent range, first", 0x036F: "the search's accent range, last"}

WHITESPACE = frozenset((0x09, 0x0A, 0x0D))


def parse_ranges(text: str) -> frozenset:
    """A CSS unicode-range ("U+0000-00FF, U+0131") as code points."""
    out = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"U\+([0-9A-Fa-f]{1,6})(?:-([0-9A-Fa-f]{1,6}))?", part)
        if not m:
            raise FontError(f"unicode-range {part!r} is not U+XXXX or U+XXXX-YYYY")
        a = int(m.group(1), 16)
        b = int(m.group(2), 16) if m.group(2) else a
        out.update(range(a, b + 1))
    return frozenset(out)


def faces() -> list:
    """[{"family", "file", "range"}] for every @font-face the page carries:
    the latin files from tokens.json (type.fonts), the latin-ext files from
    bundle.css. A face with no file or no unicode-range RAISES."""
    out = []
    for f in tokens.load()["type"]["fonts"]:
        if not f.get("unicodeRange"):
            raise FontError(f"tokens.json type.fonts {f.get('family')}: no unicodeRange")
        out.append({"family": f["family"], "file": Path(f["file"]).name, "range": parse_ranges(f["unicodeRange"])})
    css = tokens.BUNDLE.read_text(encoding="utf-8")
    for block in re.findall(r"@font-face\s*\{(.*?)\}", css, re.S):
        fam = re.search(r"font-family:\s*'([^']+)'", block)
        url = re.search(r"url\(\.\./fonts/([A-Za-z0-9_.-]+\.woff2)\)", block)
        rng = re.search(r"unicode-range:\s*([^;]+);", block)
        if not (fam and url and rng):
            raise FontError(f"bundle.css: an @font-face without a family, a fonts/ file or a unicode-range: {block[:80]!r}")
        out.append({"family": fam.group(1), "file": url.group(1), "range": parse_ranges(rng.group(1))})
    if not out:
        raise FontError("the page carries no @font-face")
    return out


def record() -> dict:
    """coverage.json, checked against the files: {file: {"sha256", "bytes",
    "codepoints": [int]}}. A missing record, a face's file with no entry, or a
    file that is not the one recorded RAISES."""
    if not COVERAGE.is_file():
        raise FontError(f"{COVERAGE} is missing: run python scripts/subset_hub_fonts.py")
    rec = json.loads(COVERAGE.read_text(encoding="utf-8"))["files"]
    for f in faces():
        name = f["file"]
        if name not in rec:
            raise FontError(f"{COVERAGE.name} has no entry for {name}: run python scripts/subset_hub_fonts.py")
        p = tokens.FONTS / name
        if not p.is_file():
            raise FontError(f"font file {p} is missing")
        b = p.read_bytes()
        if hashlib.sha256(b).hexdigest() != rec[name]["sha256"] or len(b) != rec[name]["bytes"]:
            raise FontError(f"{name} is not the file {COVERAGE.name} records ({len(b):,} bytes): the font and its "
                            "coverage record are written together by python scripts/subset_hub_fonts.py")
    return rec


def by_family(rec: dict = None) -> dict:
    """{family: the code points it draws}: over its faces, what the file has
    AND the face's unicode-range lets the browser use."""
    rec = rec or record()
    out = {}
    for f in faces():
        out.setdefault(f["family"], set()).update(set(rec[f["file"]]["codepoints"]) & f["range"])
    return {k: frozenset(v) for k, v in out.items()}


def covered(rec: dict = None) -> frozenset:
    """The code points every family draws."""
    fams = list(by_family(rec).values())
    out = set(fams[0])
    for s in fams[1:]:
        out &= s
    return frozenset(out)


_ESC = re.compile(r"\\u([0-9a-fA-F]{4})")
_CSS_ESC = re.compile(r"content:\s*[\"'][^\"']*[\"']")


def chars_in(piece: str) -> set:
    """Every code point a published piece could draw: its text with entities
    unescaped (markup, scripts and styles included: a script's strings are
    drawn too), a script's or a data block's \\uXXXX escapes (surrogate pairs
    joined) and a stylesheet's content: escapes."""
    out = set(map(ord, _html.unescape(piece)))
    units = [int(m.group(1), 16) for m in _ESC.finditer(piece)]
    i = 0
    while i < len(units):
        u = units[i]
        if 0xD800 <= u < 0xDC00 and i + 1 < len(units) and 0xDC00 <= units[i + 1] < 0xE000:
            out.add(0x10000 + ((u - 0xD800) << 10) + (units[i + 1] - 0xDC00))
            i += 2
            continue
        out.add(u)
        i += 1
    for m in _CSS_ESC.finditer(piece):
        for e in re.findall(r"\\([0-9a-fA-F]{2,6})", m.group(0)):
            out.add(int(e, 16))
    return out


def describe(cp: int) -> str:
    name = unicodedata.name(chr(cp), "unnamed")
    return f"U+{cp:04X} {name}"


def audit(pieces: dict, rec: dict = None) -> dict:
    """{"distinct", "covered", "system", "not_drawn", "uncovered"} over
    {where: html}. uncovered: [(U+XXXX NAME, the first piece it is in)], every
    character no hub font draws and no list declares."""
    ok = covered(rec)
    seen = {}
    for where, piece in pieces.items():
        for cp in chars_in(piece):
            seen.setdefault(cp, where)
    bad = sorted(cp for cp in seen if cp not in ok and cp not in SYSTEM_FONT and cp not in NOT_DRAWN
                 and cp not in WHITESPACE)
    return {"distinct": len(seen), "covered": sum(1 for cp in seen if cp in ok),
            "system": sorted(cp for cp in seen if cp in SYSTEM_FONT and cp not in ok),
            "not_drawn": sorted(cp for cp in seen if cp in NOT_DRAWN and cp not in ok),
            "uncovered": [(describe(cp), seen[cp]) for cp in bad]}
