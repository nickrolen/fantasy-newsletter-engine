#!/usr/bin/env python3
"""
subset_hub_fonts.py -- cut the hub's embedded fonts to what the hub can show
(AG3a, 2026-11-28; modules/hub_v2/fonts.py holds what is kept and why).

    python scripts/subset_hub_fonts.py            write the fonts and the record
    python scripts/subset_hub_fonts.py --check    change nothing: re-read every
                                                  embedded file and compare it
                                                  with the record

Reads   design/league-hub/fonts/source/*.woff2   the files as downloaded (the
        originals; never embedded, kept so this can be run again), each
        checked against its SHA-256 below;
writes  design/league-hub/fonts/<same name>      the subset: fonts.KEEP's code
        points, fonts.FEATURES' layout features, every weight (the variable
        axis untouched), no glyph names;
        design/league-hub/fonts/coverage.json    each written file's SHA-256,
        size and code points, which modules/hub_v2/fonts.py reads (the
        publish check's coverage of every character the hub shows).

Needs fontTools, and Brotli for woff2: the `brotli` module when it is
installed, otherwise Node's own zlib (node on the PATH). Neither: it says so
and stops. No network. Run it only when fonts.KEEP or fonts.FEATURES change;
then compare screenshots (the hub must look the same) and commit the four
fonts with coverage.json.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import subprocess
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# the files as downloaded (Google Fonts' latin and latin-ext subsets), by SHA-256
SOURCES = {
    "Manrope-latin.woff2": ("latin", "8c2def024c1bf31aacf3624ae3c4d701269b4ec3dc765c04830839f0d36b2d9e"),
    "Manrope-latin-ext.woff2": ("latin-ext", "2f7335119075b2079f1d882530bbc18728461612bf90743203d73a74a48f4d9b"),
    "ArchivoNarrow-latin.woff2": ("latin", "e1097881272dd16039ffb9f8b5108332926750842d1fea1dd059d5396bb83ef2"),
    "ArchivoNarrow-latin-ext.woff2": ("latin-ext", "2eaf4bd71b5467c7423838b3e255c3736f6af0203bb81c0ff4b655608a59c209"),
}

_NODE_JS = ("const z=require('zlib');const c=[];process.stdin.on('data',d=>c.push(d));"
            "process.stdin.on('end',()=>{const b=Buffer.concat(c);let o;"
            "if(process.argv[1]==='d'){o=z.brotliDecompressSync(b)}else{"
            "o=z.brotliCompressSync(b,{params:{[z.constants.BROTLI_PARAM_MODE]:+process.argv[2],"
            "[z.constants.BROTLI_PARAM_QUALITY]:+process.argv[3],[z.constants.BROTLI_PARAM_LGWIN]:+process.argv[4],"
            "[z.constants.BROTLI_PARAM_SIZE_HINT]:b.length}})}process.stdout.write(o)})")


def brotli_ready() -> str:
    """Make `import brotli` work for fontTools: the real module, or a stand-in
    over Node's zlib. Returns which; neither RAISES."""
    try:
        import brotli  # noqa: F401
        return "the brotli module"
    except ImportError:
        pass
    node = shutil.which("node")
    if not node:
        raise SystemExit("NOT AVAILABLE: woff2 needs Brotli -- neither the brotli module nor node is here. Nothing was written.")

    def run(args, data):
        return subprocess.run([node, "-e", _NODE_JS] + [str(a) for a in args], input=bytes(data),
                              stdout=subprocess.PIPE, check=True).stdout
    m = types.ModuleType("brotli")
    m.MODE_GENERIC, m.MODE_TEXT, m.MODE_FONT = 0, 1, 2
    m.__version__ = "node-zlib"
    m.decompress = lambda data: run(["d"], data)

    class Decompressor:
        """fontTools 4.6x opens a woff2 through this, not decompress() (12-24). It passes the whole stream once
        with output_buffer_limit; the caller itself refuses a result over the size the font declares."""
        def __init__(self):
            self._done = False

        def process(self, data, output_buffer_limit=None):
            out = run(["d"], data)
            self._done = True
            return out

        def is_finished(self):
            return self._done

        def can_accept_more_data(self):
            return not self._done
    m.Decompressor = Decompressor
    m.compress = lambda data, mode=0, quality=11, lgwin=22, lgblock=0: run(["c", mode, quality, lgwin], data)
    sys.modules["brotli"] = m
    return "Node's zlib (no brotli module)"


def cut(src: Path, kind: str) -> bytes:
    """The subset of one source file, as woff2 bytes."""
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from modules.hub_v2 import fonts
    f = TTFont(src)
    o = subset.Options()
    o.flavor = "woff2"
    o.layout_features = list(fonts.FEATURES)
    o.layout_scripts = ["*"]
    o.glyph_names = False
    o.notdef_outline = True
    o.recalc_timestamp = False
    s = subset.Subsetter(o)
    s.populate(unicodes=sorted(fonts.KEEP[kind] & set(f.getBestCmap())))
    s.subset(f)
    f.flavor = "woff2"
    b = io.BytesIO()
    f.save(b)
    return b.getvalue()


def codepoints(data: bytes) -> list:
    from fontTools.ttLib import TTFont
    return sorted(TTFont(io.BytesIO(data)).getBestCmap())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="write nothing; compare the embedded files with the record")
    a = ap.parse_args(argv)
    from modules.hub_v2 import fonts, tokens
    how = brotli_ready()
    if a.check:
        rec = fonts.record()                                    # raises on a file the record does not describe
        bad = []
        for name, (kind, _sha) in SOURCES.items():
            cps = codepoints((tokens.FONTS / name).read_bytes())
            if cps != rec[name]["codepoints"]:
                bad.append(f"{name}: the file's code points are not the record's")
            extra = sorted(set(cps) - fonts.KEEP[kind])
            if extra:
                bad.append(f"{name}: holds {len(extra)} code point(s) outside fonts.KEEP")
        print(f"woff2 read with {how}; {len(SOURCES)} files; "
              f"{len(fonts.covered(rec))} code points drawn by every family")
        print("PASS: the fonts are the record's." if not bad else "FAIL:\n  - " + "\n  - ".join(bad))
        return 1 if bad else 0
    files, before, after = {}, 0, 0
    made = {}
    for name, (kind, sha) in SOURCES.items():
        src = fonts.SOURCE / name
        if not src.is_file():
            raise SystemExit(f"{src} is missing: the files as downloaded live in design/league-hub/fonts/source/")
        raw = src.read_bytes()
        if hashlib.sha256(raw).hexdigest() != sha:
            raise SystemExit(f"{src} is not the file this script was written for (SHA-256 differs). Nothing was written.")
        made[name] = cut(src, kind)
        files[name] = {"kind": kind, "sha256": hashlib.sha256(made[name]).hexdigest(), "bytes": len(made[name]),
                       "source_bytes": len(raw), "codepoints": codepoints(made[name])}
        before += len(raw)
        after += len(made[name])
        print(f"  {name:32s} {len(raw):6,} -> {len(made[name]):6,} B   {len(files[name]['codepoints'])} code points")
    for name, data in made.items():                              # every file cut before any is written
        (tokens.FONTS / name).write_bytes(data)
    fonts.COVERAGE.write_text(json.dumps(
        {"_comment": "Written by scripts/subset_hub_fonts.py with the font files; read by modules/hub_v2/fonts.py. "
                     "Do not edit by hand.",
         "features": list(fonts.FEATURES), "files": files}, indent=1) + "\n", encoding="utf-8")
    fonts.record()
    print(f"  total {before:,} -> {after:,} B ({before - after:,} less); woff2 written with {how}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
